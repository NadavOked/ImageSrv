// #5177: reorder.js -- the drag-to-reorder state machine, driven through its own pointer handlers on a fake list.
// The existing reorder_long_press.test.cjs only pins the long-press delays; nothing ran the press -> drag -> drop
// sequence. Here a controllable clock decides when a long press elapses, and the list is a real (fake) array of rows
// with boxes, so "where does the dragged row land" is read from the order, not from the code.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.resolve(__dirname, '../server/static/reorder.js'), 'utf8');

// three rows of height 40 stacked from y=0: a = 0..40, b = 40..80, c = 80..120
function rig({ids = ['a', 'b', 'c']} = {}) {
  const timers = [];
  const cleared = [];
  const handlers = {};
  const added = [];
  const drops = [];
  const body = {style: {userSelect: ''}};
  const classes = () => { const s = new Set(); return {add: (c) => s.add(c), remove: (c) => s.delete(c), has: (c) => s.has(c)}; };
  const list = {children: []};
  list.insertBefore = (node, ref) => {
    if (ref === node) return;                     // the DOM: inserting a node before itself changes nothing
    list.children.splice(list.children.indexOf(node), 1);
    if (ref === null) list.children.push(node);
    else list.children.splice(list.children.indexOf(ref), 0, node);
  };
  const rows = ids.map((id) => {
    const row = {
      dataset: {reorderId: id}, classList: classes(), parentNode: list,
      get nextSibling() { return list.children[list.children.indexOf(row) + 1] || null; },
      getBoundingClientRect: () => { const top = list.children.indexOf(row) * 40; return {top, bottom: top + 40, height: 40}; },
      closest: (sel) => (sel === '.item' ? row : null),
      handle: null,
    };
    row.handle = {closest: (sel) => (sel === '.item' ? row : null)};
    return row;
  });
  list.children = rows.slice();
  const container = {
    classList: classes(),
    addEventListener: (type, fn, capture) => { handlers[type] = fn; added.push([type, capture]); },
    querySelectorAll: () => list.children.slice(),
  };
  const ctx = vm.createContext({
    setTimeout: (fn, ms) => { const t = {fn, ms, id: timers.length + 1, cancelled: false}; timers.push(t); return t.id; },
    clearTimeout: (id) => { cleared.push(id); const t = timers.find((x) => x.id === id); if (t) t.cancelled = true; },
    document: {body}, Math,
  });
  vm.runInContext(source, ctx);
  ctx.enableLongPressReorder({container, itemSelector: '.item', handleSelector: '.h', onDrop: async (order) => { drops.push(Array.from(order)); }});
  const press = (row, {x = 0, y = 0, type = 'mouse', interactive = false, noHandle = false} = {}) => handlers.pointerdown({
    pointerType: type, clientX: x, clientY: y,
    target: {closest: (sel) => (sel === '.h' ? (noHandle ? null : row.handle) : (interactive ? {} : null))},
  });
  const fire = (t) => { if (!t.cancelled) t.fn(); };
  const move = (x, y) => { const e = {clientX: x, clientY: y, prevented: 0, preventDefault() { this.prevented += 1; }}; handlers.pointermove(e); return e; };
  const order = () => list.children.map((r) => r.dataset.reorderId);
  return {rows, container, body, timers, cleared, handlers, added, drops, press, fire, move, order, list, ctx};
}

// press a row with the mouse and let the long press elapse -> dragging
function startDrag(r, row = r.rows[0]) { r.press(row); r.fire(r.timers[r.timers.length - 1]); }

test('a long press that elapses starts the drag: list and row are marked and text selection is off', () => {
  const r = rig();
  r.press(r.rows[0]);
  assert.equal(r.container.classList.has('reordering'), false, 'not before the press elapses');
  r.fire(r.timers[0]);
  assert.equal(r.container.classList.has('reordering'), true);
  assert.equal(r.rows[0].classList.has('dragging'), true);
  assert.equal(r.rows[1].classList.has('dragging'), false);
  assert.equal(r.body.style.userSelect, 'none');
});

test('dragging: pointermove is swallowed, and a row lands before or after the row under the pointer by its midpoint', () => {
  const r = rig();
  startDrag(r);                                   // a is being dragged
  const e = r.move(5, 55);                        // over b (40..80), below its midpoint 60?  55 < 60 -> before b
  assert.equal(e.prevented, 1, 'the browser must not scroll or select while dragging');
  assert.deepEqual(r.order(), ['a', 'b', 'c'], 'a was already before b');
  r.move(5, 65);                                  // 65 >= 60 -> after b
  assert.deepEqual(r.order(), ['b', 'a', 'c']);
  r.move(5, 100);                                 // over c (80..120) lower half
  assert.deepEqual(r.order(), ['b', 'c', 'a']);
});

test('the midpoint itself counts as the lower half; just above it is the upper half', () => {
  const r = rig();
  startDrag(r);
  r.move(5, 60);                                  // exactly b's midpoint -> after b
  assert.deepEqual(r.order(), ['b', 'a', 'c']);
  const q = rig();
  startDrag(q, q.rows[2]);                        // c dragged up over b
  q.move(5, 59);                                  // 59 < 60 -> before b
  assert.deepEqual(q.order(), ['a', 'c', 'b']);
  q.move(5, 45);                                  // still the upper half of its own slot: no change needed
  assert.deepEqual(q.order(), ['a', 'c', 'b']);
});

test('the half is height/2: a quarter of the way down is above it, three quarters is below it', () => {
  const r = rig();
  startDrag(r, r.rows[2]);                        // c dragged over b (40..80)
  r.move(5, 50);                                  // 25% -> before b
  assert.deepEqual(r.order(), ['a', 'c', 'b']);
  const q = rig();
  startDrag(q);                                   // a dragged over b
  q.move(5, 70);                                  // 75% -> after b
  assert.deepEqual(q.order(), ['b', 'a', 'c']);
});

test('the top and bottom edges of a row belong to the row; a pointer outside every other row moves nothing', () => {
  const r = rig();
  startDrag(r);                                   // a dragged to the very bottom edge of c (y = 120)
  r.move(5, 120);
  assert.deepEqual(r.order(), ['b', 'c', 'a']);
  const t = rig();
  startDrag(t, t.rows[2]);                        // c dragged to the very top edge of a (y = 0)
  t.move(5, 0);
  assert.deepEqual(t.order(), ['c', 'a', 'b']);
  const q = rig();
  startDrag(q, q.rows[1]);                        // b dragged
  q.move(5, 200);                                 // below everything
  q.move(5, -10);                                 // above everything
  assert.deepEqual(q.order(), ['a', 'b', 'c']);
});

test('releasing after a drag hands the new order to onDrop once, and puts everything back', async () => {
  const r = rig();
  startDrag(r);
  r.move(5, 100);
  const result = r.handlers.pointerup();
  await result;
  assert.deepEqual(r.drops, [['b', 'c', 'a']]);
  assert.equal(r.container.classList.has('reordering'), false);
  assert.equal(r.rows[0].classList.has('dragging'), false);
  assert.equal(r.body.style.userSelect, '');
  await r.handlers.pointerleave();                // the pointer leaving afterwards must not drop again
  await r.handlers.pointercancel();
  assert.equal(r.drops.length, 1);
});

test('after the drop the pointer is no longer dragging: a move neither scrolls nor reorders', async () => {
  const r = rig();
  startDrag(r);
  await r.handlers.pointerup();
  const e = r.move(5, 100);
  assert.equal(e.prevented, 0);
  assert.deepEqual(r.order(), ['a', 'b', 'c']);
});

test('the row that was dragged swallows the click that follows, for one tick only', async () => {
  const r = rig();
  startDrag(r);
  await r.handlers.pointerup();
  assert.equal(r.rows[0].dataset.justDragged, '1');
  const zero = r.timers.filter((t) => t.ms === 0);
  assert.equal(zero.length, 1, 'cleared on the next tick (0 ms), not later');
  const click = (row) => { const e = {target: {closest: (s) => (s === '.item' ? row : null)}, prevented: false, preventDefault() { this.prevented = true; }}; r.handlers.click(e); return e.prevented; };
  assert.equal(click(r.rows[0]), true);
  assert.equal(click(r.rows[1]), false, 'another row is not affected');
  r.fire(zero[0]);
  assert.equal(r.rows[0].dataset.justDragged, undefined);
  assert.equal(click(r.rows[0]), false, 'a real click afterwards opens the row');
  assert.equal(r.handlers.click({target: {closest: () => null}, preventDefault() { throw new Error('no item'); }}), undefined,
    'a click outside any row is ignored');
});

test('the click guard listens in the capture phase and every release path is wired to finish', () => {
  const r = rig();
  assert.deepEqual(r.added.find(([t]) => t === 'click'), ['click', true]);
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'pointerleave', 'click']) {
    assert.equal(typeof r.handlers[type], 'function', type);
  }
  assert.equal(r.handlers.pointerup, r.handlers.pointercancel);
  assert.equal(r.handlers.pointerup, r.handlers.pointerleave);
});

test('each of pointerup, pointercancel and pointerleave ends a drag and drops', async () => {
  for (const type of ['pointerup', 'pointercancel', 'pointerleave']) {
    const r = rig();
    startDrag(r);
    r.move(5, 100);
    await r.handlers[type]();
    assert.deepEqual(r.drops, [['b', 'c', 'a']], type);
  }
});

test('releasing before the press elapsed cancels it: nothing drops, and the late timer does nothing', async () => {
  const r = rig();
  r.press(r.rows[0]);
  const t = r.timers[0];
  await r.handlers.pointerup();
  assert.deepEqual(r.cleared, [t.id], 'the pending long press is cleared');
  r.fire(t);
  assert.equal(r.container.classList.has('reordering'), false);
  assert.deepEqual(r.drops, []);
  assert.equal(r.rows[0].dataset.justDragged, undefined);
  assert.equal(r.timers.filter((x) => x.ms === 0).length, 0);
});

test('a press that was never started has no drag state: moving the pointer changes nothing', () => {
  const r = rig();
  const e = r.move(500, 500);
  assert.equal(e.prevented, 0);
  assert.deepEqual(r.order(), ['a', 'b', 'c']);
});

test('pointerdown on a button, a link or an input inside the handle, or outside any handle, starts nothing', () => {
  const r = rig();
  r.press(r.rows[0], {interactive: true});
  r.press(r.rows[0], {noHandle: true});
  assert.equal(r.timers.length, 0);
  const q = rig();
  q.rows[0].handle.closest = () => null;          // a handle that is not inside any row
  q.press(q.rows[0]);
  assert.equal(q.timers.length, 0);
});

test('moving up to 8 px before the press elapses is still a press; 9 px is a scroll and cancels it', () => {
  const r = rig();
  r.press(r.rows[0], {x: 100, y: 100});
  const t = r.timers[0];
  r.move(108, 100);                               // exactly 8 px away
  r.move(100, 92);                                // 8 px the other way
  r.move(103, 106);                               // hypot(3,6) < 8
  assert.deepEqual(r.cleared, []);
  r.fire(t);
  assert.equal(r.rows[0].classList.has('dragging'), true, 'a small wobble does not cancel the long press');
  const q = rig();
  q.press(q.rows[0], {x: 100, y: 100});
  q.move(109, 100);                               // 9 px: scroll
  assert.deepEqual(q.cleared, [q.timers[0].id]);
  q.fire(q.timers[0]);
  assert.equal(q.container.classList.has('reordering'), false);
});

test('the distance is measured from where the press started, on both axes', () => {
  const r = rig();
  r.press(r.rows[0], {x: 50, y: 70});
  r.move(50, 70);                                 // no distance at all
  r.move(54, 77);                                 // hypot(4,7) = 8.06 > 8
  assert.deepEqual(r.cleared, [r.timers[0].id]);
  const q = rig();
  q.press(q.rows[0], {x: 50, y: 70});
  q.move(56, 76);                                 // hypot(6,6) = 8.49 > 8 only if both axes count from (50,70)
  assert.deepEqual(q.cleared, [q.timers[0].id]);
  const s = rig();
  s.press(s.rows[0], {x: 50, y: 70});
  s.move(57, 70);                                 // 7 px on x only
  s.move(50, 63);                                 // 7 px on y only
  assert.deepEqual(s.cleared, []);
});

test('a cancelled press forgets its row: a later release drops nothing', async () => {
  const r = rig();
  r.press(r.rows[0], {x: 0, y: 0});
  r.move(50, 0);                                  // scroll: cancelled
  await r.handlers.pointerup();
  assert.deepEqual(r.drops, []);
  assert.equal(r.rows[0].dataset.justDragged, undefined);
});

test('the long-press delay: 150 ms for a mouse, 400 ms for touch, pen and an unknown pointer, and the helper says the same', () => {
  for (const [type, ms] of [['mouse', 150], ['touch', 400], ['pen', 400], [null, 400]]) {
    const r = rig();
    r.press(r.rows[0], {type});
    assert.equal(r.timers[0].ms, ms, String(type));
    assert.equal(vm.runInContext(`longPressDelay(${JSON.stringify(type)})`, r.ctx), ms);
  }
});
