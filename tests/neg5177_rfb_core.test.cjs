// #5177: rfb-core.js -- the shared RFB client core. Every number of the protocol and of the hostile-server ceilings (#1129) is
// pinned on its boundary: the byte reader and its accumulation, the handshake and each way it can be refused, the messages the
// client sends, the screen/rect checks (the limit itself is allowed, one pixel more is not), and the three update encodings.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const src = fs.readFileSync(path.resolve(__dirname, '../server/static/rfb-core.js'), 'utf8');
const ctx = vm.createContext({Uint8Array, TextEncoder, TextDecoder, Promise, Error, Array, Math, Number});
vm.runInContext(src, ctx);
const R = ctx.RfbCore;
const MB = 1024 * 1024;
const be16b = (n) => [(n >> 8) & 255, n & 255];
const be32b = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const stream = (...parts) => { const s = new R.ByteStream(); for (const p of parts) s.push(Uint8Array.from(p).buffer); return s; };
const arr = (u) => Array.from(u);
const J = (x) => JSON.parse(JSON.stringify(x));
const settle = () => new Promise((r) => setImmediate(r));

test('the ceilings are 32 MB per rectangle, 64 KB of text and 64 MB of buffered input', () => {
  assert.equal(R.MAX_RECT_BYTES, 32 * MB);
  assert.equal(R.MAX_CUT_TEXT, 64 * 1024);
  assert.equal(R.MAX_STREAM_BYTES, 64 * MB);
});

test('be16 and be32 are big-endian, unsigned, and read at an offset', () => {
  assert.equal(R.be16([0x12, 0x34], 0), 0x1234);
  assert.equal(R.be16([9, 0xff, 0xff], 1), 65535);
  assert.equal(R.be16([0x80, 0], 0), 32768);
  assert.equal(R.be16([0, 1], 0), 1);
  assert.equal(R.be32([0x12, 0x34, 0x56, 0x78], 0), 0x12345678);
  assert.equal(R.be32([0xff, 0xff, 0xff, 0xff], 0), 4294967295, 'never negative');
  assert.equal(R.be32([0x80, 0, 0, 0], 0), 2147483648);
  assert.equal(R.be32([0, 0, 1, 0], 0), 256);
  assert.equal(R.be32([0, 0, 0, 1], 0), 1);
  assert.equal(R.be32([0, 1, 0, 0], 0), 65536);
  assert.equal(R.be32([7, 0, 0, 0, 2], 1), 2);
});

test('a read that is already buffered returns exactly n bytes and keeps the rest, across chunk boundaries', async () => {
  const s = stream([1, 2, 3], [4, 5], [6, 7, 8, 9]);
  assert.equal(s.length, 9);
  assert.deepEqual(arr(await s.read(4)), [1, 2, 3, 4]);
  assert.equal(s.length, 5);
  assert.deepEqual(arr(await s.read(1)), [5]);
  assert.deepEqual(arr(await s.read(4)), [6, 7, 8, 9]);
  assert.equal(s.length, 0);
});

test('a read waits until the bytes arrive, even when they trickle in, and wakes exactly at n', async () => {
  const s = new R.ByteStream();
  let got = null;
  const p = s.read(4).then((v) => { got = arr(v); });
  s.push(Uint8Array.from([1, 2]).buffer); await settle();
  assert.equal(got, null);
  s.push(Uint8Array.from([3]).buffer); await settle();
  assert.equal(got, null, '3 of 4 is not enough');
  s.push(Uint8Array.from([4, 5]).buffer); await p;
  assert.deepEqual(got, [1, 2, 3, 4]);
  assert.equal(s.length, 1, 'the extra byte stays buffered');
  assert.deepEqual(arr(await s.read(1)), [5]);
});

test('closing without an error wakes the waiting reader with null and every later read is null', async () => {
  const s = new R.ByteStream();
  const waiting = s.read(3);
  s.fail(null);
  assert.equal(await waiting, null);
  assert.equal(s.closed, true);
  assert.equal(s.error, null);
  assert.equal(await s.read(1), null);
});

test('closing with an error rejects the waiting reader with that error, and every later read as well', async () => {
  const s = new R.ByteStream();
  const waiting = s.read(3);
  const err = new Error('boom');
  s.fail(err);
  await assert.rejects(waiting, (e) => e === err);
  await assert.rejects(s.read(1), (e) => e === err);
  assert.equal(s.error, err);
});

test('failing with nobody waiting just closes it; data pushed after closing is ignored', async () => {
  const s = new R.ByteStream();
  s.fail(null);
  s.push(Uint8Array.from([1]).buffer);
  assert.equal(s.length, 0);
  assert.equal(await s.read(1), null);
});

test('a closed stream answers null even while bytes are still buffered', async () => {
  const s = stream([1, 2]);
  s.fail(null);
  assert.equal(await s.read(1), null, 'closed streams answer null');
});

test('the input buffer may hold exactly 64 MB; one byte more fails the stream by name', async () => {
  const s = new R.ByteStream();
  s.push(Uint8Array.from([1]).buffer);
  s.push({byteLength: 64 * MB - 1});               // 1 + (64MB - 1) = exactly the limit: accepted
  assert.equal(s.closed, false);
  assert.equal(s.length, 64 * MB);
  s.push({byteLength: 1});                         // one over
  assert.equal(s.closed, true);
  assert.match(s.error.message, /חוצץ הקלט עבר 64MB/);
  await assert.rejects(s.read(1), /חוצץ הקלט עבר 64MB/);
});

test('a reader that is waiting when the buffer overflows is rejected, not left hanging', async () => {
  const s = new R.ByteStream();
  const waiting = s.read(10);
  s.push({byteLength: 64 * MB + 1});
  await assert.rejects(waiting, /חוצץ הקלט עבר/);
});

const serverHello = ({version = 'RFB 003.008\n', types = [1], result = 0, w = 1280, h = 800, name = 'imagesrv', nameLen = null} = {}) => {
  const nm = Array.from(new TextEncoder().encode(name));
  return [Array.from(new TextEncoder().encode(version)), [types.length], types, be32b(result),
    [...be16b(w), ...be16b(h), 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0, 0, 0, 0, 0].slice(0, 20),
    be32b(nameLen === null ? nm.length : nameLen), nm].filter((x) => x.length);
};

test('handshake: answers the version, picks None authentication, asks for a shared session and returns the screen size', async () => {
  const sent = [];
  const parts = serverHello({w: 1280, h: 800, name: 'abc'});
  // 12 version + 1 count + types + 4 result + 24 init (w,h,16 bytes of pixel format, nameLen) + name
  const s = stream(...parts);
  const size = await R.handshake(s, (b) => sent.push(arr(b)));
  assert.deepEqual({...size}, {w: 1280, h: 800});
  assert.deepEqual(sent, [arr(new TextEncoder().encode('RFB 003.008\n')), [1], [1]]);
  assert.equal(s.length, 0, 'the whole server name was consumed');
});

test('handshake: the screen size is read from the first two big-endian shorts of ServerInit', async () => {
  const size = await R.handshake(stream(...serverHello({w: 0x0102, h: 0x0304})), () => {});
  assert.deepEqual({...size}, {w: 0x0102, h: 0x0304});
});

test('handshake: the connection closing before the version is a named error', async () => {
  const s = new R.ByteStream(); s.fail(null);
  await assert.rejects(R.handshake(s, () => {}), /החיבור נסגר לפני לחיצת היד/);
});

test('handshake: the server refusing (zero security types) gives its reason', async () => {
  const reason = 'too many';
  const s = stream(Array.from(new TextEncoder().encode('RFB 003.008\n')), [0], be32b(reason.length), Array.from(new TextEncoder().encode(reason)));
  await assert.rejects(R.handshake(s, () => {}), (e) => e.message === 'השרת דחה: too many');
});

test('handshake: a refusal reason of exactly 64 KB is read; one byte more is refused as too long without reading it', async () => {
  const limit = new Uint8Array(65536).fill(65);
  const ok = stream(Array.from(new TextEncoder().encode('RFB 003.008\n')), [0], be32b(65536), Array.from(limit));
  await assert.rejects(R.handshake(ok, () => {}), (e) => e.message === 'השרת דחה: ' + 'A'.repeat(65536));
  const over = stream(Array.from(new TextEncoder().encode('RFB 003.008\n')), [0], be32b(65537));
  await assert.rejects(R.handshake(over, () => {}), (e) => e.message === 'השרת דחה (סיבה ארוכה מדי: 65537 בייט)');
});

test('handshake: only security type None (1) is accepted, wherever it sits in the list', async () => {
  await assert.rejects(R.handshake(stream(...serverHello({types: [2]})), () => {}), /השרת דורש אימות שאינו נתמך/);
  await assert.rejects(R.handshake(stream(...serverHello({types: [0, 2, 16]})), () => {}), /השרת דורש אימות שאינו נתמך/);
  const sent = [];
  const size = await R.handshake(stream(...serverHello({types: [2, 1, 16]})), (b) => sent.push(arr(b)));
  assert.equal(size.w, 1280);
  assert.deepEqual(sent[1], [1]);
});

test('handshake: any non-zero security result is an authentication failure', async () => {
  await assert.rejects(R.handshake(stream(...serverHello({result: 1})), () => {}), /אימות ה-RFB נכשל/);
  await assert.rejects(R.handshake(stream(...serverHello({result: 0x01000000})), () => {}), /אימות ה-RFB נכשל/);
});

test('handshake: the screen name may be up to 64 KB; longer is refused by length, and an empty name is not read', async () => {
  const sizeOk = await R.handshake(stream(...serverHello({name: 'N'.repeat(65536)})), () => {});
  assert.equal(sizeOk.w, 1280);
  await assert.rejects(R.handshake(stream(...serverHello({name: '', nameLen: 65537})), () => {}), (e) => e.message === 'שם המסך ארוך מדי: 65537 בייט');
  const s = stream(...serverHello({name: ''}), [99]);
  await R.handshake(s, () => {});
  assert.equal(s.length, 1, 'with an empty name the next byte is left alone');
});

test('the messages after the handshake: a fixed 32-bit BGRX pixel format, three encodings (CopyRect, Raw, DesktopSize)', () => {
  const m = R.setupMessages();
  assert.deepEqual(J(m.pixelFormat), [0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0]);
  assert.deepEqual(J(m.encodings), [2, 0, 0, 3, 0, 0, 0, 1, 0, 0, 0, 0, 255, 255, 255, 33]);
  assert.equal(m.pixelFormat.length, 20);
});

test('an update request carries the incremental flag and the screen size as big-endian shorts', () => {
  assert.deepEqual(J(R.updateRequest(true, 1280, 800)), [3, 1, 0, 0, 0, 0, 5, 0, 3, 32]);
  assert.deepEqual(J(R.updateRequest(false, 1280, 800)), [3, 0, 0, 0, 0, 0, 5, 0, 3, 32]);
  assert.deepEqual(J(R.updateRequest(1, 0x1234, 0x0567)), [3, 1, 0, 0, 0, 0, 0x12, 0x34, 0x05, 0x67]);
  assert.deepEqual(J(R.updateRequest(0, 255, 256)), [3, 0, 0, 0, 0, 0, 0, 255, 1, 0]);
});

test('a screen of exactly 32 MB of pixels is allowed; one pixel more is refused with its size', () => {
  R.checkScreen(4096, 2048);                       // 4096*2048*4 = 32 MB
  R.checkScreen(1, 1);
  assert.throws(() => R.checkScreen(4097, 2048), (e) => e.message === 'גודל מסך לא סביר: 4097×2048');
  assert.throws(() => R.checkScreen(4096, 2049), /גודל מסך לא סביר: 4096×2049/);
  assert.throws(() => R.checkScreen(65535, 65535), /גודל מסך לא סביר/);
});

test('a rectangle must be small enough and entirely inside the screen; touching the edge is inside', () => {
  R.checkRect(0, 0, 1280, 800, 'x', 1280, 800);
  R.checkRect(1279, 799, 1, 1, 'x', 1280, 800);
  R.checkRect(1000, 0, 280, 10, 'x', 1280, 800);
  R.checkRect(0, 790, 10, 10, 'x', 1280, 800);
  assert.throws(() => R.checkRect(1000, 0, 281, 10, 'מלבן', 1280, 800), (e) => e.message === 'מלבן מחוץ למסך: 1000,0 281×10 במסך 1280×800');
  assert.throws(() => R.checkRect(0, 790, 10, 11, 'מלבן', 1280, 800), /מחוץ למסך: 0,790 10×11/);
  assert.throws(() => R.checkRect(0, 0, 4097, 2048, 'מלבן', 9999, 9999), (e) => e.message === 'מלבן גדול מדי: 4097×2048');
  R.checkRect(0, 0, 4096, 2048, 'מלבן', 9999, 9999);
});

const rect = (x, y, w, h, enc, body = []) => [...be16b(x), ...be16b(y), ...be16b(w), ...be16b(h), ...be32b(enc >>> 0), ...body];
function io({w = 100, h = 50} = {}) {
  const log = {put: [], draw: [], resize: []};
  return {log, canvas: {id: 'canvas'},
    g: {createImageData: (cw, ch) => ({data: new Uint8ClampedArray(cw * ch * 4), cw, ch}),
      putImageData: (img, x, y) => log.put.push({data: arr(img.data), cw: img.cw, ch: img.ch, x, y}),
      drawImage: (...a) => log.draw.push(a)},
    size: () => [w, h], resize: (rw, rh) => log.resize.push([rw, rh])};
}

test('an update with no rectangles reads nothing more and draws nothing', async () => {
  const o = io(); const s = stream([0, 0, 0], [77]);
  await R.readUpdate(s, o);
  assert.equal(s.length, 1);
  assert.deepEqual([o.log.put, o.log.draw, o.log.resize], [[], [], []]);
});

test('a Raw rectangle turns B,G,R,X into R,G,B,255 and is placed at its x,y', async () => {
  const o = io();
  const s = stream([0, ...be16b(2)], rect(10, 20, 2, 1, 0, [1, 2, 3, 9, 10, 20, 30, 99]), rect(0, 0, 1, 1, 0, [5, 6, 7, 0]));
  await R.readUpdate(s, o);
  assert.deepEqual(o.log.put, [
    {data: [3, 2, 1, 255, 30, 20, 10, 255], cw: 2, ch: 1, x: 10, y: 20},
    {data: [7, 6, 5, 255], cw: 1, ch: 1, x: 0, y: 0}]);
  assert.equal(s.length, 0);
});

test('a Raw rectangle that sticks out of the screen, or is too big, stops the update by name', async () => {
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(90, 0, 11, 1, 0)), io()), /מלבן Raw מחוץ למסך: 90,0 11×1 במסך 100×50/);
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 49, 1, 2, 0)), io()), /מלבן Raw מחוץ למסך/);
  const o = io({w: 100, h: 50});
  await R.readUpdate(stream([0, 0, 1], rect(99, 49, 1, 1, 0, [1, 1, 1, 1])), o);
  assert.equal(o.log.put.length, 1, 'the last pixel is inside');
});

test('a CopyRect copies a source area of the canvas onto the target; both must be inside the screen', async () => {
  const o = io();
  await R.readUpdate(stream([0, 0, 1], rect(30, 10, 20, 5, 1, [...be16b(40), ...be16b(30)])), o);
  assert.deepEqual(o.log.draw, [[o.canvas, 40, 30, 20, 5, 30, 10, 20, 5]]);
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(90, 0, 20, 5, 1, [0, 0, 0, 0])), io()), /מלבן CopyRect מחוץ למסך: 90,0 20×5/);
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 0, 20, 5, 1, [...be16b(90), ...be16b(0)])), io()), /מקור CopyRect מחוץ למסך: 90,0 20×5/);
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 0, 20, 5, 1, [...be16b(0), ...be16b(46)])), io()), /מקור CopyRect מחוץ למסך: 0,46/);
  const edge = io();
  await R.readUpdate(stream([0, 0, 1], rect(80, 45, 20, 5, 1, [...be16b(80), ...be16b(45)])), edge);
  assert.equal(edge.log.draw.length, 1, 'a source that touches the edge is fine');
});

test('DesktopSize (-223) hands the new size to the page; the rectangle position is ignored', async () => {
  const o = io();
  await R.readUpdate(stream([0, 0, 1], rect(0, 0, 1920, 1080, -223)), o);
  assert.deepEqual(o.log.resize, [[1920, 1080]]);
  assert.deepEqual([o.log.put, o.log.draw], [[], []]);
});

test('an unknown encoding is refused by number, including negative ones', async () => {
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 0, 1, 1, 5)), io()), (e) => e.message === 'קידוד לא נתמך: 5');
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 0, 1, 1, -224)), io()), (e) => e.message === 'קידוד לא נתמך: -224');
  await assert.rejects(R.readUpdate(stream([0, 0, 1], rect(0, 0, 1, 1, 2)), io()), /קידוד לא נתמך: 2/);
});

test('several rectangles are applied in order, each against the screen size at that moment', async () => {
  const o = io();
  let w = 100;
  o.size = () => [w, 50];
  o.resize = (rw, rh) => { o.log.resize.push([rw, rh]); w = rw; };
  await R.readUpdate(stream([0, ...be16b(2)], rect(0, 0, 200, 50, -223), rect(150, 0, 1, 1, 0, [1, 2, 3, 0])), o);
  assert.deepEqual(o.log.resize, [[200, 50]]);
  assert.equal(o.log.put.length, 1, 'after the resize the pixel at x=150 is inside');
});

test('skipping a cut-text message eats the 7-byte header and its text, and nothing else', async () => {
  const s = stream([0, 0, 0], be32b(3), [65, 66, 67], [99]);
  await R.skipCutText(s);
  assert.equal(s.length, 1);
  const empty = stream([0, 0, 0], be32b(0), [98]);
  await R.skipCutText(empty);
  assert.equal(empty.length, 1, 'a zero-length text is not read');
});

test('cut text of exactly 64 KB is skipped; one byte more is refused by length', async () => {
  const s = stream([0, 0, 0], be32b(65536), Array.from(new Uint8Array(65536)), [1]);
  await R.skipCutText(s);
  assert.equal(s.length, 1);
  await assert.rejects(R.skipCutText(stream([0, 0, 0], be32b(65537))), (e) => e.message === 'ServerCutText ארוך מדי: 65537 בייט');
});

test('a waiting reader is woken when exactly the missing bytes arrive, not only when more than enough do', async () => {
  const s = new R.ByteStream();
  let got = null;
  const p = s.read(3).then((v) => { got = arr(v); });
  s.push(Uint8Array.from([1, 2]).buffer); await settle();
  assert.equal(got, null);
  s.push(Uint8Array.from([3]).buffer); await p;
  assert.deepEqual(got, [1, 2, 3]);
  assert.equal(s.length, 0);
});
