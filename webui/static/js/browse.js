// The library: a wall of pictures in their own shapes. Only the rows in sight exist on the page.
import { h, effect, signal, icon, t, clamp, dayKey, dayName, stored, later, typing, locale } from './core.js';
import { pictures, changedAt, albums, view, favourite, discard, restore, albumAct, scanning } from './store.js';
import { query, place, shape, made, span, sort, took, found, facets, totals, filtered, clearFilters } from './search.js';
import { button, iconButton, menu, ask } from './controls.js';
import { get, pictureMenu, albumMenu, download, purge, again, reuse } from './actions.js';
import { openViewer, viewing } from './viewer.js';
import { openCompare } from './compare.js';

export const tall = signal(stored('tall') || 230);   // the height rows aim for
effect(() => stored('tall', tall.v));
export const selected = signal(new Set());
const GAP = 6;
const HEAD = 42;
const SPLIT = 26;                         // between two days in one line

export function browse() {
  return h('div.browse', rail(), h('main.wall', topbar(), grid(), selectionBar()));
}

// --- the side: where to look ---
function rail() {
  const item = (name, text, value, n, extra) => h('div.item-line', h('button.item', { type: 'button', 'aria-current': () => (place.v === value ? 'true' : 'false'), onclick: () => { place.v = value; } }, icon(name), h('span', text), h('em', n)), extra);
  const choice = (sig, value, text, n) => h('button.item.sub', { type: 'button', 'aria-pressed': () => (sig.v === value ? 'true' : 'false'), onclick: () => { sig.v = sig.peek() === value ? null : value; } }, h('span', text), h('em', n));
  const names = { tall: t('縦長'), square: t('正方形'), wide: t('横長') };
  return h('aside.rail', { 'aria-label': t('絞り込み') },
    h('nav',
      item('image', t('すべて'), 'all', () => totals.v.all.toLocaleString()),
      item('heart', t('お気に入り'), 'fav', () => totals.v.fav.toLocaleString()),
      item('trash', t('ゴミ箱'), 'trash', () => totals.v.trash.toLocaleString())),
    h('section', h('div.sec', h('h3', t('アルバム')), iconButton('plus', t('新しいアルバム'), async () => { const name = await ask(t('新しいアルバム'), { value: '', ok: t('つくる') }); if (name) albumAct('create', [], null, name); }, { class: 'ib tiny' })),
      () => (albums.v.length ? albums.v.map((a) => item('folder', a.name, a.id, () => (totals.v.albums.get(a.id) || 0).toLocaleString(), iconButton('more', t('アルバムの操作'), (e) => menu(e.currentTarget, [
        { icon: 'pencil', text: t('名前を変える'), act: async () => { const name = await ask(t('名前を変える'), { value: a.name, ok: t('変える') }); if (name) albumAct('rename', [], a.id, name); } },
        { icon: 'trash', text: t('アルバムを消す(絵は残ります)'), danger: true, act: async () => { if (await ask(t('「{x}」を消しますか?', { x: a.name }), { text: t('アルバムだけを消します。中の絵は残ります。'), ok: t('消す'), danger: true })) { if (place.peek() === a.id) place.v = 'all'; albumAct('delete', [], a.id); } } }]), { class: 'ib tiny' }))) : h('p.none', t('選んだ絵をまとめておけます')))),
    h('section', h('div.sec', h('h3', t('時期')), () => (span.v ? h('button.clear', { type: 'button', onclick: () => { span.v = null; } }, t('解除')) : null)), timeline),
    h('section', h('div.sec', h('h3', t('形'))), () => ['tall', 'square', 'wide'].map((s) => choice(shape, s, names[s], (facets.v.shapes.get(s) || 0).toLocaleString()))),
    () => {
      const ways = [...facets.v.ways].sort((a, b) => b[1] - a[1]);
      if (made.v && !facets.v.ways.has(made.v)) ways.unshift([made.v, 0]);
      const label = (k) => (k === 'ref' ? t('参照画像から') : k === 'init' ? t('下絵から') : k.startsWith('batch:') ? t('この比較表') : k.replace(/^(lora|model):/, ''));
      const group = (test) => ways.filter(([k]) => test(k)).slice(0, 14).map(([k, n]) => choice(made, k, label(k), n.toLocaleString()));
      const models = ways.filter(([k]) => k.startsWith('model:'));
      const lorasUsed = group((k) => k.startsWith('lora:'));
      if (!ways.some(([k]) => !k.startsWith('model:')) && models.length < 2) return null;
      return h('section', h('div.sec', h('h3', t('作り方'))), group((k) => !/^(lora|model):/.test(k)), lorasUsed.length ? [h('h4', 'LoRA'), lorasUsed] : null, models.length > 1 ? [h('h4', t('モデル')), group((k) => k.startsWith('model:'))] : null);
    });
}

function timeline() {
  const all = facets.v.bars;
  if (all.length < 2) return h('p.none', t('日付がたまると、ここから時期を選べます'));
  const most = Math.max(...all.map((b) => b.n));
  const name = (b) => new Date(b.from).toLocaleDateString(locale(), b.unit === 'month' ? { year: 'numeric', month: 'long' } : { month: 'short', day: 'numeric' }) + (b.unit === 'week' ? t(' からの週') : '');
  return h('div.bars', { role: 'group', 'aria-label': t('時期') }, all.slice(-60).map((b) => h('button', { type: 'button', title: `${name(b)}: ${t('{n}枚', { n: b.n })}`, disabled: !b.n,
    'aria-pressed': () => (span.v && span.v[0] === b.from ? 'true' : 'false'), onclick: () => { span.v = span.peek()?.[0] === b.from ? null : [b.from, b.to]; } }, h('i', { style: { height: `${b.n ? 8 + 92 * b.n / most : 0}%` } }))));
}

// --- above the wall ---
function topbar() {
  const input = h('input', { type: 'search', id: 'search', placeholder: t('言葉で探す(例: 夕焼け -制服 lora:名前)'), 'aria-label': t('絵を探す'), autocomplete: 'off', spellcheck: false, oninput: () => { query.v = input.value; },
    onkeydown: (e) => { if (e.key === 'Escape') { if (input.value) { e.stopPropagation(); query.v = ''; } else input.blur(); } if (e.key === 'ArrowDown') { input.blur(); document.querySelector('.grid').focus(); } } });
  effect(() => { if (input.value !== query.v) input.value = query.v; });
  const names = { new: t('新しい順'), old: t('古い順'), mix: t('ばらばら'), big: t('大きい順') };
  return h('header.topbar',
    iconButton('sliders', t('絞り込み'), () => document.body.classList.toggle('rail-open'), { class: () => (filtered.v ? 'ib rail-toggle on' : 'ib rail-toggle') }),
    h('div.search', icon('search'), input, h('kbd', '/')),
    h('span.count', { 'aria-live': 'polite' }, () => t('{n}枚', { n: found.v.length.toLocaleString() }), h('small', () => (query.v.trim() ? `${took.v < 1 ? took.v.toFixed(1) : Math.round(took.v)} ms` : ''))),
    () => (filtered.v ? button('x', t('絞り込みを解除'), clearFilters, { class: 'btn quiet' }) : null),
    () => (scanning.v ? h('span.count', t('読み込み中 {a}/{b}', { a: scanning.v.done, b: scanning.v.total })) : null),
    h('span.fill'),
    () => (place.v === 'trash' && totals.v.trash ? button('trash', t('ゴミ箱を空にする'), () => purge(pictures.all.filter((p) => p.trashed).map((p) => p.uid)), { class: 'btn' }) : null),
    h('button.btn.quiet', { type: 'button', onclick: (e) => menu(e.currentTarget, Object.entries(names).map(([k, text]) => ({ icon: sort.peek() === k ? 'check' : '', text, act: () => { sort.v = k; } })), { align: 'end' }) }, icon('sort'), () => names[sort.v]),
    h('input.zoom', { type: 'range', min: 110, max: 480, step: 10, value: tall.peek(), 'aria-label': t('絵の大きさ'), title: t('絵の大きさ'), oninput: (e) => { tall.v = Number(e.target.value); } }));
}

// --- the wall ---
let scrollToPicture = null;
function grid() {
  const field = h('div.field');
  const box = h('div.grid', { tabIndex: 0, role: 'listbox', 'aria-multiselectable': 'true', 'aria-label': t('絵の一覧') }, field);
  const width = signal(0);
  const cursor = signal(null);
  const tiles = new Map();
  let rows = [];
  let height = 0;
  let anchor = null;
  let fast = false;
  let lastTop = 0;
  let lastTime = 0;

  const ratio = (p) => clamp(p.w / p.h, 0.4, 3);
  function lay(list, wide, aim, dated) {
    rows = [];
    let y = 0;
    let i = 0;
    const n = list.length;
    const sumOf = (a, b) => { let s = 0; for (let k = a; k < b; k++) s += ratio(list[k]); return s; };
    const dayFrom = (a) => { const day = dayKey(list[a].created); let b = a; while (b < n && dayKey(list[b].created) === day) b++; return { day, a, b, sum: sumOf(a, b) }; };
    while (i < n) {
      let end = n;
      if (dated) {
        const days = [dayFrom(i)];
        end = days[0].b;
        const widthOf = (d) => d.sum * aim + (d.b - d.a - 1) * GAP;
        let used = widthOf(days[0]);
        while (used < wide && end < n) { // days with few pictures share a line
          const next = dayFrom(end);
          if (used + SPLIT + widthOf(next) > wide) break;
          days.push(next);
          used += SPLIT + widthOf(next);
          end = next.b;
        }
        if (days.length > 1) {
          const gaps = (end - i - days.length) * GAP + (days.length - 1) * SPLIT;
          const hgt = Math.min((wide - gaps) / sumOf(i, end), aim * 1.15);
          let x = 0;
          for (const d of days) { d.x = x; d.w = d.sum * hgt + (d.b - d.a - 1) * GAP; x += d.w + SPLIT; }
          rows.push({ y, h: HEAD, head: days, a: i, b: end }, { y: y + HEAD, h: hgt, a: i, b: end, cuts: new Set(days.slice(1).map((d) => d.a)) });
          y += HEAD + hgt + GAP + 10;
          i = end;
          continue;
        }
        rows.push({ y, h: HEAD, head: [{ ...days[0], x: 0, w: wide }], a: i, b: end });
        y += HEAD;
      }
      // as many lines as come closest to the wanted height, all filled to the edge: no picture is left over at the end
      const total = sumOf(i, end);
      const lines = Math.max(1, Math.round((total * aim + (end - i) * GAP) / (wide + GAP)));
      let sum = 0;
      let line = 1;
      let from = i;
      let done = 0;
      for (; i < end; i++) {
        sum += ratio(list[i]);
        const last = i === end - 1;
        if (!last && (line >= lines || done + sum + ratio(list[i + 1]) / 2 < total * line / lines)) continue;
        const full = (wide - (i - from) * GAP) / sum;
        const hgt = lines === 1 && full > aim * 1.2 ? aim : Math.min(full, aim * 2);
        rows.push({ y, h: hgt, a: from, b: i + 1 });
        y += hgt + GAP;
        done += sum;
        sum = 0;
        from = i + 1;
        line++;
      }
      y += dated ? 10 : 0;
    }
    height = y + 90;
    field.style.height = `${height}px`;
  }

  const first = (top) => { let a = 0; let b = rows.length; while (a < b) { const m = (a + b) >> 1; if (rows[m].y + rows[m].h < top) a = m + 1; else b = m; } return a; };
  function paint() {
    const list = found.peek();
    const top = box.scrollTop;
    const seen = box.clientHeight;
    const margin = fast ? 100 : 500;
    const wanted = new Set();
    for (let r = first(top - margin); r < rows.length && rows[r].y < top + seen + margin; r++) {
      const row = rows[r];
      if (row.head) {
        for (const d of row.head) {
          const id = `d${d.day}`;
          wanted.add(id);
          let el = tiles.get(id);
          if (!el) { tiles.set(id, el = h('div.day', h('b', dayName(d.day)), h('span'), h('button', { type: 'button', 'data-day': d.day }, t('選ぶ')))); field.append(el); }
          el.children[1].textContent = d.w > 120 ? t('{n}枚', { n: d.b - d.a }) : '';
          el.style.cssText = `transform:translate(${d.x.toFixed(1)}px,${row.y}px);width:${d.w.toFixed(1)}px`;
        }
        continue;
      }
      let x = 0;
      for (let i = row.a; i < row.b; i++) {
        const p = list[i];
        const w = ratio(p) * row.h;
        if (row.cuts?.has(i)) x += SPLIT - GAP;
        wanted.add(p.uid);
        let el = tiles.get(p.uid);
        if (!el) { tiles.set(p.uid, el = tile(p)); field.append(el); }
        if (el.at !== `${x},${row.y},${w}`) {
          el.at = `${x},${row.y},${w}`;
          el.style.cssText = `transform:translate(${x.toFixed(1)}px,${row.y.toFixed(1)}px);width:${w.toFixed(1)}px;height:${row.h.toFixed(1)}px;background:#${p.color || '2a2e33'}`;
        }
        if (!fast && !el.img.src) el.img.src = `/thumb/${p.uid}`;
        mark(el, p);
        x += w + GAP;
      }
    }
    for (const [id, el] of tiles) if (!wanted.has(id)) { el.remove(); tiles.delete(id); }
  }
  function tile(p) {
    const img = h('img', { alt: p.prompt.slice(0, 100), decoding: 'async', draggable: false, onload: () => img.classList.add('in'), onerror: () => img.classList.add('in') });
    const el = h('div.tile', { role: 'option', 'data-uid': p.uid }, img, h('span.shade'), h('button.sel', { type: 'button', tabIndex: -1, 'aria-label': t('選ぶ') }, icon('check', 15)), h('button.hrt', { type: 'button', tabIndex: -1, 'aria-label': t('お気に入り') }, icon('heart', 17)));
    el.img = img;
    if (img.complete && img.naturalWidth) img.classList.add('in');
    return el;
  }
  function mark(el, p) {
    const state = `${selected.peek().has(p.uid) ? 's' : ''}${p.fav ? 'f' : ''}${cursor.peek() === p.uid ? 'c' : ''}`;
    if (el.state === state) return;
    el.state = state;
    el.classList.toggle('on', state.includes('s'));
    el.classList.toggle('fav', state.includes('f'));
    el.classList.toggle('cursor', state.includes('c'));
    el.setAttribute('aria-selected', state.includes('s') ? 'true' : 'false');
  }

  let asked = false;
  const soon = () => { if (!asked) { asked = true; requestAnimationFrame(() => { asked = false; paint(); }); } };
  const settle = later(() => { fast = false; paint(); }, 90);
  box.addEventListener('scroll', () => {
    const now = performance.now();
    const v = Math.abs(box.scrollTop - lastTop) / Math.max(1, now - lastTime);
    lastTop = box.scrollTop; lastTime = now;
    fast = v > 5;            // flying past: colours only, the pictures when it slows down
    soon();
    settle();
  }, { passive: true });

  new ResizeObserver(() => { const w = field.clientWidth; if (w && w !== width.peek()) width.v = w; else soon(); }).observe(box);
  let shown = null;
  effect(() => {
    const list = found.v;
    if (!width.v) return;
    const same = shown === `${query.v}|${place.v}|${shape.v}|${made.v}|${span.v}|${sort.v}`;
    // keep what is in the middle of the screen where it is when the size of the pictures changes
    const keep = same && box.scrollTop > 200 ? rows[first(box.scrollTop + 40)] : null;
    const kept = keep && !keep.head && before[keep.a];
    lay(list, width.v, tall.v, sort.v === 'new' || sort.v === 'old');
    if (!same) box.scrollTop = 0;
    else if (kept) { const i = list.indexOf(kept); const r = rows.find((x) => !x.head && x.a <= i && i < x.b); if (r) box.scrollTop = r.y - 40; }
    shown = `${query.v}|${place.v}|${shape.v}|${made.v}|${span.v}|${sort.v}`;
    before = list;
    paint();
  });
  effect(() => { box.classList.toggle('picking', selected.v.size > 0); cursor.v; changedAt.v; soon(); });
  effect(() => { const live = selected.peek(); found.v; if (live.size) { const next = new Set([...live].filter((u) => pictures.byId.has(u))); if (next.size !== live.size) selected.v = next; } });

  const toggle = (uid) => { const s = new Set(selected.peek()); if (!s.delete(uid)) s.add(uid); selected.v = s; anchor = uid; };
  function reach(uid) {
    const list = found.peek();
    const a = list.findIndex((p) => p.uid === anchor);
    const b = list.findIndex((p) => p.uid === uid);
    if (a < 0 || b < 0) return toggle(uid);
    selected.v = new Set([...selected.peek(), ...list.slice(Math.min(a, b), Math.max(a, b) + 1).map((p) => p.uid)]);
    return null;
  }
  scrollToPicture = (uid) => {
    const i = found.peek().findIndex((p) => p.uid === uid);
    const r = rows.find((x) => !x.head && x.a <= i && i < x.b);
    if (r && (r.y < box.scrollTop + 10 || r.y + r.h > box.scrollTop + box.clientHeight - 10)) box.scrollTop = r.y - (box.clientHeight - r.h) / 2;
    paint();
    return tiles.get(uid);
  };
  box.addEventListener('click', (e) => {
    const day = e.target.closest('[data-day]');
    if (day) { const list = found.peek().filter((p) => dayKey(p.created) === Number(day.dataset.day)).map((p) => p.uid); const s = new Set(selected.peek()); const all = list.every((u) => s.has(u)); for (const u of list) { if (all) s.delete(u); else s.add(u); } selected.v = s; return; }
    const el = e.target.closest('.tile');
    if (!el) { if (e.target === box || e.target === field) selected.v = new Set(); return; }
    const { uid } = el.dataset;
    cursor.v = uid;
    if (e.target.closest('.hrt')) { const p = get(uid); favourite([uid], !p.fav); } else if (e.shiftKey) reach(uid); else if (e.target.closest('.sel') || e.ctrlKey || e.metaKey || selected.peek().size) toggle(uid); else openViewer(found.peek(), uid, el);
  });
  box.addEventListener('contextmenu', (e) => { const el = e.target.closest('.tile'); if (el) { e.preventDefault(); cursor.v = el.dataset.uid; pictureMenu(el, get(el.dataset.uid), { pick: () => toggle(el.dataset.uid) }); } });
  box.addEventListener('keydown', (e) => {
    if (typing(e.target)) return;
    const list = found.peek();
    const i = list.findIndex((p) => p.uid === cursor.peek());
    const row = rows.findIndex((r) => !r.head && r.a <= i && i < r.b);
    let next = null;
    if (e.key === 'ArrowRight') next = i + 1;
    else if (e.key === 'ArrowLeft') next = i - 1;
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (i < 0) next = 0;
      else {
        let r = row + (e.key === 'ArrowDown' ? 1 : -1);
        while (rows[r]?.head) r += e.key === 'ArrowDown' ? 1 : -1;
        if (rows[r]) next = clamp(rows[r].a + Math.round((i - rows[row].a) / Math.max(1, rows[row].b - rows[row].a) * (rows[r].b - rows[r].a)), rows[r].a, rows[r].b - 1);
      }
    } else if (e.key === 'Enter' && i >= 0) { openViewer(list, list[i].uid, tiles.get(list[i].uid)); return; } else if (e.key === ' ' && i >= 0) { e.preventDefault(); toggle(list[i].uid); return; } else return;
    e.preventDefault();
    if (next !== null && list[next]) { cursor.v = list[next].uid; scrollToPicture(list[next].uid); if (e.shiftKey) { anchor ??= list[i]?.uid; reach(list[next].uid); } }
  });
  // coming back from the viewer: at the picture seen last
  effect(() => { const uid = viewing.v; if (uid) { cursor.v = uid; } });
  return h('div.gridbox', box, () => (found.v.length ? null : h('div.empty', icon('image', 40), h('p', () => (place.v === 'trash' ? t('ゴミ箱は空です') : filtered.v ? t('当てはまる絵がありません') : place.v === 'fav' ? t('ハートを付けた絵がここに並びます') : place.v !== 'all' ? t('このアルバムはまだ空です') : t('まだ絵がありません。描くとここに並びます'))),
    () => (filtered.v ? button('x', t('絞り込みを解除'), clearFilters) : place.v === 'all' ? button('pencil', t('描いてみる'), () => { view.v = 'draw'; }, { class: 'btn primary' }) : null))));
}
let before = [];
export const reveal = (uid) => scrollToPicture?.(uid);

// --- what to do with the chosen ones ---
function selectionBar() {
  const uids = () => [...selected.peek()];
  const none = () => { selected.v = new Set(); };
  return h('div.selbar', { on: () => ({ open: selected.v.size > 0 }) },
    h('b', () => t('{n}枚を選択中', { n: selected.v.size })),
    () => (place.v === 'trash' ? [button('undo', t('元に戻す'), () => { restore(uids()); none(); }), button('trash', t('完全に消す…'), () => purge(uids()).then(none), { class: 'btn danger' })] : [
      iconButton('heart', t('お気に入り (F)'), () => { const all = uids().every((u) => get(u)?.fav); favourite(uids(), !all); }),
      iconButton('folder', t('アルバムに入れる'), (e) => albumMenu(e.currentTarget, uids(), { side: 'above' })),
      () => (selected.v.size === 2 ? button('compare', t('比べる'), () => { const [a, b] = uids(); openCompare(get(a), get(b)); }) : null),
      iconButton('down', t('まとめて保存(ZIP)'), (e) => menu(e.currentTarget, [{ icon: 'down', text: t('そのまま保存'), act: () => download(uids()) }, { icon: 'down', text: t('設定情報を外して保存'), act: () => download(uids(), true) }], { side: 'above' })),
      iconButton('trash', t('ゴミ箱へ (Del)'), () => { discard(uids()); none(); })]),
    button(null, t('すべて選ぶ'), () => { selected.v = new Set(found.peek().map((p) => p.uid)); }, { class: 'btn quiet' }), iconButton('x', t('選択をやめる (Esc)'), none));
}

// keys that work on the chosen pictures, or on the one under the cursor
export function browseKey(e) {
  const at = document.querySelector('.tile.cursor')?.dataset.uid;
  const uids = selected.peek().size ? [...selected.peek()] : at ? [at] : [];
  const k = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && k === 'a') { selected.v = new Set(found.peek().map((p) => p.uid)); return true; }
  if (e.key === 'Escape' && selected.peek().size) { selected.v = new Set(); return true; }
  if (e.ctrlKey || e.metaKey || e.altKey || !uids.length) return false;
  if (k === 'f') favourite(uids, !uids.every((u) => get(u)?.fav));
  else if ((e.key === 'Delete' || e.key === 'Backspace') && place.peek() !== 'trash') { discard(uids); selected.v = new Set(); } else if (k === 'c' && uids.length === 2) openCompare(get(uids[0]), get(uids[1]));
  else if (k === 's') download(uids);
  else if (k === 'r' && uids.length === 1) reuse(get(uids[0]));
  else if (k === 'g' && uids.length === 1) again(get(uids[0]));
  else return false;
  return true;
}
