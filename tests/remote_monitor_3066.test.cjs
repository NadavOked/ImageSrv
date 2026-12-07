// #3066 (פרוסה 3): לקוח ה-RFB של מצב שלט (remote-monitor.js). מריצים אותו ב-vm מול WebSocket ו-canvas מזויפים ומזרימים
// בייטים: לחיצת היד, פענוח מלבן Raw, עכבר (נזרק לפני ServerInit, ומקודד כ-PointerEvent אחרי), תקרות, וסגירה עם קוד וסיבה.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const u16 = (n) => [(n >> 8) & 255, n & 255];
const u32 = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };

function setup() {
  const sockets = [], puts = [], states = [];
  class FakeWebSocket {
    constructor(url) { this.url = url; this.sent = []; this.readyState = 1; this.closed = false; sockets.push(this); }
    send(b) { this.sent.push(Array.from(b)); }
    close() { this.closed = true; }
  }
  const canvas = {width: 0, height: 0, getContext: () => ({
    fillStyle: '', fillRect() {}, drawImage() {},
    createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}),
    putImageData: (img, x, y) => puts.push({data: Array.from(img.data), x, y})})};
  const window = {};
  const ctx = vm.createContext({console, window, WebSocket: FakeWebSocket, Uint8Array, Uint8ClampedArray, TextEncoder, TextDecoder,
    Promise, Math, Error, Array, Number});
  vm.runInContext(fs.readFileSync(path.join(root, 'rfb-core.js'), 'utf8'), ctx);   // #4619: the shared RFB core, loaded before the client like in remote.html
  vm.runInContext(fs.readFileSync(path.join(root, 'remote-monitor.js'), 'utf8'), ctx);
  const handle = window.RemoteMonitor.open({url: 'wss://srv/api/console/remote/monitor/aa', canvas, onstate: (s) => states.push(s)});
  const sock = sockets[0];
  const feed = async (bytes) => { sock.onmessage({data: new Uint8Array(bytes).buffer}); await tick(); };
  const handshake = async (w, h) => {
    sock.onopen();
    await feed(Array.from(Buffer.from('RFB 003.008\n')));
    await feed([1, 1]);
    await feed([0, 0, 0, 0]);
    await feed([...u16(w), ...u16(h), ...new Array(16).fill(0), ...u32(0)]);
  };
  return {handle, sock, canvas, puts, states, feed, handshake};
}

test('the handshake: version, None, ClientInit, then pixel format, encodings and the first request', async () => {
  const {sock, states, handshake, canvas} = setup();
  await handshake(16, 8);
  assert.deepEqual(sock.sent[0], Array.from(Buffer.from('RFB 003.008\n')));
  assert.deepEqual(sock.sent[1], [1]);                      // None
  assert.deepEqual(sock.sent[2], [1]);                      // ClientInit: shared
  assert.equal(sock.sent[3][0], 0); assert.equal(sock.sent[3].length, 20);             // SetPixelFormat
  assert.equal(sock.sent[4][0], 2);                                                    // SetEncodings: CopyRect, Raw, DesktopSize
  assert.deepEqual(sock.sent[5], [3, 0, 0, 0, 0, 0, 0, 16, 0, 8]);                      // a full, non-incremental request
  assert.deepEqual(states.map((s) => s.s), ['connecting', 'ready']);
  assert.deepEqual([canvas.width, canvas.height, states[1].w, states[1].h], [16, 8, 16, 8]);
});

test('a refused or unsupported security type is a named error, and the stream closes', async () => {
  const {sock, states, feed} = setup();
  sock.onopen();
  await feed(Array.from(Buffer.from('RFB 003.008\n')));
  await feed([0, ...u32(3), ...Array.from(Buffer.from('bad'))]);
  assert.equal(sock.closed, true);
  sock.onclose({code: 1000, reason: ''});
  const closed = states.find((s) => s.s === 'closed');
  assert.ok(closed.reason.startsWith('שגיאה: השרת דחה: bad'), closed.reason);
});

test('the mouse is dropped before ServerInit and encoded as a PointerEvent after it, clamped to the screen', async () => {
  const {handle, sock, handshake} = setup();
  sock.onopen();
  handle.pointer(5, 5, 1);
  assert.equal(sock.sent.length, 0);
  await handshake(16, 8);
  const before = sock.sent.length;
  handle.pointer(5, 6, 1);
  handle.pointer(100, -4, 0);
  assert.deepEqual(sock.sent.slice(before), [[5, 1, 0, 5, 0, 6], [5, 0, 0, 15, 0, 0]]);
});

test('a Raw rectangle is B,G,R,X on the wire and R,G,B,A on the canvas, and the next update is asked for', async () => {
  const {sock, puts, states, feed, handshake} = setup();
  await handshake(2, 1);
  const before = sock.sent.length;
  await feed([0, 0, ...u16(1), ...u16(0), ...u16(0), ...u16(2), ...u16(1), ...u32(0), 10, 20, 30, 0, 40, 50, 60, 0]);
  assert.deepEqual(puts[0].data, [30, 20, 10, 255, 60, 50, 40, 255]);
  assert.ok(states.some((s) => s.s === 'frame'));
  assert.deepEqual(sock.sent[before], [3, 1, 0, 0, 0, 0, 0, 2, 0, 1]);      // incremental
});

test('a rectangle outside the screen, or a huge one, ends the stream with a named error', async () => {
  for (const rect of [[...u16(1), ...u16(0), ...u16(2), ...u16(1), ...u32(0)], [...u16(0), ...u16(0), ...u16(65535), ...u16(65535), ...u32(0)]]) {
    const {sock, states, feed, handshake} = setup();
    await handshake(2, 1);
    await feed([0, 0, ...u16(1), ...rect]);
    assert.equal(sock.closed, true);
    sock.onclose({code: 1000, reason: ''});
    assert.ok(states.find((s) => s.s === 'closed').reason.startsWith('שגיאה: '));
  }
});

test('the close carries the code and the server reason (the page decides whether to retry)', async () => {
  const {sock, states, handshake} = setup();
  await handshake(2, 1);
  sock.onclose({code: 4409, reason: 'המכונה בצפייה של noc'});
  const closed = states[states.length - 1];
  assert.deepEqual([closed.s, closed.code, closed.reason], ['closed', 4409, 'המכונה בצפייה של noc']);
});
