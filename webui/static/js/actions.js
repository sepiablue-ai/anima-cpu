// What can be done with a picture, wherever it is shown.
import { t, duration } from './core.js';
import { api, failed, toast, form, fill, pictures, view, discard, restore, albums, albumAct, server, draw, values, replaced } from './store.js';
import { menu, ask } from './controls.js';
import { usePicture } from './pickers.js';
import { openTable, isTable } from './table.js';

export const get = (uid) => pictures.byId.get(uid);
const details = new Map();
export async function detailsOf(uid) {
  if (!details.has(uid)) {
    details.set(uid, await api(`/api/image/${uid}`));
    if (details.size > 200) details.delete(details.keys().next().value);
  }
  return details.get(uid);
}

// the settings of a picture in the form's own words, also for pictures that sd-cli or other tools made
export async function settingsOf(p) {
  const { params, negative } = await detailsOf(p.uid);
  const known = server.peek().fields;
  const out = { prompt: params.template || p.prompt, width: p.w, height: p.h, loras: [] };
  for (const [k, v] of Object.entries(params)) if (k in known && !['prompt', 'column', 'line'].includes(k) && v !== null) out[k] = v;
  if (negative) out.negative = negative;
  for (const [k, spec] of Object.entries(known)) if (Array.isArray(spec[1]) && !spec[1].includes(out[k])) delete out[k];
  if (out.ref === '?') delete out.ref;
  out.width = Math.round(p.w / 16) * 16;
  out.height = Math.round(p.h / 16) * 16;
  out.loras = (params.loras || []).map((l) => ({ id: l.id || l.name, name: l.name, weight: l.weight ?? 1 }));
  for (const k of ['steps', 'seed', 'cfg']) if (typeof out[k] !== 'number') delete out[k];
  if (out.steps) out.steps = Math.min(60, Math.max(1, out.steps));
  if (!params.own && !('prefix' in params)) out.prefix = '';
  return out;
}
export async function reuse(p, { seed = true } = {}) {
  try {
    const s = await settingsOf(p);
    const was = values();
    fill(s, { seed });
    if (!seed) form.seed.v = -1;
    view.v = 'draw';
    document.dispatchEvent(new CustomEvent('reused'));
    replaced(was, seed ? t('設定を読み込みました(シードも同じです)') : t('設定を読み込みました'));
  } catch (e) { failed(e); }
}
export async function again(p, count = 1) {
  try {
    const s = await settingsOf(p);
    const jobs = await draw({ params: { ...s, seed: -1 }, count, repeat: false });
    if (jobs) toast(t('同じ設定で、もう{n}枚描きます', { n: count }));
  } catch (e) { failed(e); }
}
export async function redraw(p, { strength, scale = 1, steps, done }) {
  try {
    const s = await settingsOf(p);
    const { name } = await api('/api/use', { uid: p.uid, as: 'init' });
    const fit = (n) => Math.min(2048, Math.round(n * scale / 32) * 32);
    const jobs = await draw({ params: { ...s, init: name, mask: '', init_strength: strength, steps, sigmas: '', width: fit(p.w), height: fit(p.h), seed: scale > 1 && p.seed !== null ? p.seed : -1 }, count: 1, repeat: false });
    if (jobs) toast(done);
  } catch (e) { failed(e); }
}
export const upscaled = (p) => [Math.min(2048, Math.round(p.w * 1.5 / 32) * 32), Math.min(2048, Math.round(p.h * 1.5 / 32) * 32)];
export const canUpscale = (p) => { const [w, h] = upscaled(p); return w * h <= 4200000 && w > p.w; };
export const upscale = (p) => redraw(p, { strength: 0.35, scale: 1.5, steps: 2, done: t('1.5倍の大きさで描き込みます') });
export const vary = (p) => redraw(p, { strength: 0.6, steps: 4, done: t('この絵を少し変えて描きます') });

export async function copyText(text, note) {
  try { await navigator.clipboard.writeText(text); } catch { // pages opened by address (http) have no clipboard access
    const a = document.createElement('textarea');
    a.value = text;
    (document.querySelector('dialog[open]') || document.body).append(a);
    a.select();
    document.execCommand('copy');
    a.remove();
  }
  toast(note || t('コピーしました'), { ms: 1800 });
}
export async function copyImage(p) {
  try {
    const blob = await (await fetch(`/img/${p.uid}`)).blob();
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob.type === 'image/png' ? blob : await toPng(blob) })]);
    toast(t('画像をコピーしました'), { ms: 1800 });
  } catch { failed(new Error(t('この開き方では画像をコピーできません。保存を使ってください'))); }
}
async function toPng(blob) {
  const bmp = await createImageBitmap(blob);
  const c = new OffscreenCanvas(bmp.width, bmp.height);
  c.getContext('2d').drawImage(bmp, 0, 0);
  return c.convertToBlob({ type: 'image/png' });
}
export function download(uids, clean = false) {
  const go = (href) => { const a = document.createElement('a'); a.href = href; a.download = ''; document.body.append(a); a.click(); a.remove(); };
  if (uids.length === 1) go(`/img/${uids[0]}?dl=1${clean ? '&clean=1' : ''}`);
  else api('/api/zip', { uids, clean }).then((r) => go(`/zip/${r.id}`)).catch(failed);
}
export function albumMenu(anchor, uids, options) {
  const all = uids.map(get).filter(Boolean);
  menu(anchor, [
    ...albums.peek().map((a) => {
      const inside = all.every((p) => p.albums.includes(a.id));
      return { icon: inside ? 'check' : 'folder', text: a.name, act: () => albumAct(inside ? 'remove' : 'add', uids, a.id).then(() => toast(inside ? t('「{x}」から外しました', { x: a.name }) : t('「{x}」に入れました', { x: a.name }))) };
    }),
    albums.peek().length ? '-' : null,
    { icon: 'plus', text: t('新しいアルバム…'), act: async () => { const name = await ask(t('新しいアルバム'), { value: '', ok: t('つくる') }); if (name) { await albumAct('create', uids, null, name); toast(t('「{x}」に入れました', { x: name })); } } }], options);
}

// the menu of one picture (right click, or the ... button)
export function pictureMenu(anchor, p, { after, pick } = {}) {
  const act = (fn) => () => { fn(); after?.(); };
  if (p.trashed) {
    return menu(anchor, [{ icon: 'undo', text: t('元に戻す'), act: act(() => restore([p.uid])) }, { icon: 'trash', text: t('完全に消す…'), danger: true, act: () => purge([p.uid]) }]);
  }
  return menu(anchor, [
    pick ? { icon: 'check', text: t('選ぶ'), act: pick } : null,
    { icon: 'sliders', text: t('この設定を読み込む'), key: 'R', act: act(() => reuse(p)) },
    { icon: 'dice', text: t('同じ設定でもう1枚'), key: 'G', act: act(() => again(p)) },
    { icon: 'wand', text: t('少し変えて描く'), act: act(() => vary(p)) },
    isTable(p) ? { icon: 'table', text: t('比較表で見る'), act: () => openTable(p.batch) } : null,
    canUpscale(p) ? { icon: 'upscale', text: t('高精細化({x})', { x: upscaled(p).join('×') }), act: act(() => upscale(p)) } : null,
    '-',
    server.peek().snapref ? { icon: 'person', text: t('この子を別の場面で描く'), act: act(() => usePicture(p, 'ref')) } : null,
    { icon: 'pencil', text: t('下絵にする・一部を直す'), act: act(() => usePicture(p, 'init')) },
    '-',
    { icon: 'folder', text: t('アルバムに入れる…'), act: () => albumMenu(anchor, [p.uid]) },
    { icon: 'copy', text: t('プロンプトをコピー'), act: () => copyText(p.prompt) },
    { icon: 'image', text: t('画像をコピー'), act: () => copyImage(p) },
    { icon: 'down', text: t('保存'), key: 'S', act: () => download([p.uid]) },
    { icon: 'down', text: t('設定情報を外して保存'), act: () => download([p.uid], true) },
    '-',
    { icon: 'trash', text: t('ゴミ箱へ'), key: 'Del', danger: true, act: act(() => discard([p.uid])) }]);
}
export async function purge(uids) {
  if (!await ask(t('完全に消しますか?'), { text: t('{n}枚の画像ファイルを消します。元に戻せません。', { n: uids.length }), ok: t('消す'), danger: true })) return;
  try { const r = await api('/api/images/purge', { uids }); toast(t('{n}枚を消しました', { n: r.done })); } catch (e) { failed(e); }
}
export const facts = (p) => [`${p.w} × ${p.h}`, p.steps && t('{n}ステップ', { n: p.steps }), p.seconds && duration(p.seconds)].filter(Boolean).join(' ・ ');
