// Optional, dependency-free browser store regression: node webui/tests/test_trash.mjs
import assert from 'node:assert/strict';
globalThis.matchMedia = () => ({ matches: false });
globalThis.document = { visibilityState: 'visible', addEventListener() {}, documentElement: {} };
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.setTimeout = () => 0;
const { discard, restore, undo, pictures, toasts } = await import('../static/js/store.js');
const { setLanguage } = await import('../static/js/core.js');

const rows = new Map([['a',null], ['b',null], ['c',null]]);
let rev = 1, fail = 'b', pending = null;
const reply = (obj) => ({ ok: true, json: async () => obj });
globalThis.fetch = async (path, opt) => {
  if (path.startsWith('/api/images?') || path === '/api/images') {
    return reply({ since: 0, rev, columns: ['uid', 'trashed'], shared: {}, rows: [...rows], albums: [], gone: [] });
  }
  const { uids } = JSON.parse(opt.body);
  pending = uids;
  const done = uids.filter(u => u !== fail && (path.endsWith('trash') ? !rows.get(u) : rows.get(u)));
  for (const u of done) rows.set(u, path.endsWith('trash') ? 1 : null);
  rev++;
  return reply({ done });
};

async function reset() {
  for (const u of rows.keys()) rows.set(u, null);
  pictures.rev = 0; toasts.v = [];
  const store = await import('../static/js/store.js');
  await store.sync();
}
await reset();
await discard(['a','b']);
assert.equal(pictures.byId.get('a').trashed, 1);
assert.equal(pictures.byId.get('b').trashed, null);
assert.ok(toasts.peek().some(x => x.kind === 'bad' && x.text === '2枚中1枚を処理できませんでした'));
let undoOld = toasts.peek().find(x => !!x.action).action;
await discard(['c']);
await undoOld();
assert.deepEqual(pending, ['a']);
assert.equal(pictures.byId.get('a').trashed, null);
assert.equal(pictures.byId.get('c').trashed, 1);
await undo();
assert.equal(pictures.byId.get('c').trashed, null);
await reset();
await discard(['b']);
assert.equal(pictures.byId.get('b').trashed, null);
assert.equal(toasts.peek().filter(x => !!x.action).length, 0);
fail = null;
await discard(['a','b']);
fail = 'b';
await restore(['a','b']);
assert.equal(pictures.byId.get('a').trashed, null);
assert.equal(pictures.byId.get('b').trashed, 1);
await setLanguage('en');
await restore(['b']);
assert.ok(toasts.peek().some(x => x.text === 'Could not process 1 of 1 pictures'));
await setLanguage('zh');
await restore(['b']);
assert.ok(toasts.peek().some(x => x.text === '1 张图片中有 1 张处理失败'));
console.log('Trash/restore store checks passed.');
