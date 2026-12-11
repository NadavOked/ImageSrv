// #5177: remote-monitor.js -- the compact RFB client of "remote mode". remote_monitor_3066.test.cjs pins the handshake, one Raw
// rectangle and the mouse basics; this file pins the rest on the wire: how the canvas is created and cleared, the screen ceiling,
// which server messages are skipped and which end the loop, the exact pointer bytes and their clamp, what close and a server-side
// close do to the state, and that a page callback that throws cannot stop the stream.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const u16 = (n) => [(n >> 8) & 255, n & 255];
const u32 = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };

function setup({onstate = null, noSend = false} = {}) {
  const sockets = [], states = [], fills = [], contexts = [];
  class FakeWebSocket {
    constructor(url) { this.url = url; this.sent = []; this.readyState = 1; this.closes = 0; sockets.push(this); }
    send(b) { this.sent.push(Array.from(b)); }
    close() { this.closes += 1; }
  }
  const g = {fillStyle: '', fillRect: (...a) => fills.push([g.fillStyle, ...a]), drawImage() {},
    createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}), putImageData() {}};
  const canvas = {width: 0, height: 0, getContext: (kind, opts) => { contexts.push([kind, opts]); return g; }};
  const window = {};
  const ctx = vm.createContext({console, window, WebSocket: FakeWebSocket, Uint8Array, Uint8ClampedArray, TextEncoder, TextDecoder,
    Promise, Math, Error, Array, Number});
  vm.runInContext(fs.readFileSync(path.join(root, 'rfb-core.js'), 'utf8'), ctx);
  vm.runInContext(fs.readFileSync(path.join(root, 'remote-monitor.js'), 'utf8'), ctx);
  const handle = window.RemoteMonitor.open({url: 'wss://srv/x', canvas, onstate: onstate ? (s) => { states.push(s); onstate(s); } : (s) => states.push(s)});
  const sock = sockets[0];
  const feed = async (bytes) => { sock.onmessage({data: new Uint8Array(bytes).buffer}); await tick(); };
  const handshake = async (w, h) => {
    sock.onopen();
    await feed(Array.from(Buffer.from('RFB 003.008\n')));
    await feed([1, 1]);
    await feed([0, 0, 0, 0]);
    await feed([...u16(w), ...u16(h), ...new Array(16).fill(0), ...u32(0)]);
  };
  return {handle, sock, canvas, states, fills, contexts, feed, handshake};
}
const J = (x) => JSON.parse(JSON.stringify(x));

test('the canvas context is 2d without alpha, and the first state is "connecting" before anything is received', () => {
  const {contexts, states} = setup();
  assert.deepEqual(J(contexts), [['2d', {alpha: false}]]);
  assert.deepEqual(J(states), [{s: 'connecting'}]);
});

test('a ready screen sets the canvas to the remote size and clears it to black exactly over that size', async () => {
  const {canvas, fills, handshake, states} = setup();
  await handshake(640, 480);
  assert.deepEqual([canvas.width, canvas.height], [640, 480]);
  assert.deepEqual(fills, [['#000', 0, 0, 640, 480]]);
  assert.deepEqual(J(states[1]), {s: 'ready', w: 640, h: 480});
});

test('a screen over the 32 MB ceiling stops the stream with the size in the message', async () => {
  const {sock, states, handshake} = setup();
  await handshake(8000, 8000);
  assert.equal(sock.closes, 1);
  sock.onclose({code: 1006, reason: ''});
  const closed = states.find((s) => s.s === 'closed');
  assert.equal(closed.reason, 'שגיאה: גודל מסך לא סביר: 8000×8000');
  assert.equal(states.some((s) => s.s === 'ready'), false);
});

test('a DesktopSize rectangle resizes and clears the canvas and tells the page the new size', async () => {
  const {canvas, fills, handshake, feed, states} = setup();
  await handshake(640, 480);
  await feed([0, 0, 0, 1, 0, 0, 0, 0, ...u16(800), ...u16(600), ...u32(-223 >>> 0)]);
  assert.deepEqual([canvas.width, canvas.height], [800, 600]);
  assert.deepEqual(fills[1], ['#000', 0, 0, 800, 600]);
  assert.deepEqual(J(states.slice(-2)), [{s: 'resize', w: 800, h: 600}, {s: 'frame'}]);
});

test('each finished update asks for the next one, incrementally, with the current size', async () => {
  const {sock, handshake, feed} = setup();
  await handshake(640, 480);
  const before = sock.sent.length;
  await feed([0, 0, 0, 0]);
  assert.deepEqual(sock.sent.slice(before), [[3, 1, 0, 0, 0, 0, 2, 128, 1, 224]]);
});

test('a Bell and a ServerCutText are skipped and the loop keeps reading; an unknown message type ends it', async () => {
  const {sock, states, handshake, feed} = setup();
  await handshake(640, 480);
  await feed([2]);                                               // Bell
  await feed([3, 0, 0, 0, ...u32(2), 65, 66]);                   // ServerCutText "AB"
  await feed([0, 0, 0, 0]);                                      // an update still arrives
  assert.equal(states.filter((s) => s.s === 'frame').length, 1);
  assert.equal(sock.closes, 0);
  await feed([9]);                                               // type 9: nothing is known about it
  await feed([0, 0, 0, 0]);
  assert.equal(states.filter((s) => s.s === 'frame').length, 1, 'the loop stopped; no more frames');
});

test('the pointer is encoded as a 6-byte PointerEvent: button mask, then x and y as 16-bit numbers, rounded', async () => {
  const {handle, sock, handshake} = setup();
  await handshake(1920, 1080);
  const base = sock.sent.length;
  handle.pointer(1000.4, 700.6, 1);
  handle.pointer(300, 5, 0);
  handle.pointer(1, 256, 257);
  assert.deepEqual(sock.sent.slice(base), [[5, 1, 3, 232, 2, 189], [5, 0, 1, 44, 0, 5], [5, 1, 0, 1, 1, 0]]);
});

test('the pointer is clamped to the screen: negative to 0, past the edge to the last pixel, and the edge itself is kept', async () => {
  const {handle, sock, handshake} = setup();
  await handshake(1920, 1080);
  const base = sock.sent.length;
  handle.pointer(-50, -3, 0);
  handle.pointer(5000, 9000, 0);
  handle.pointer(1919, 1079, 0);
  handle.pointer(1920, 1080, 0);
  assert.deepEqual(sock.sent.slice(base), [[5, 0, 0, 0, 0, 0], [5, 0, 7, 127, 4, 55], [5, 0, 7, 127, 4, 55], [5, 0, 7, 127, 4, 55]]);
});

test('the clamp follows a resized screen, not the first one', async () => {
  const {handle, sock, handshake, feed} = setup();
  await handshake(640, 480);
  await feed([0, 0, 0, 1, 0, 0, 0, 0, ...u16(100), ...u16(50), ...u32(-223 >>> 0)]);
  const base = sock.sent.length;
  handle.pointer(5000, 5000, 0);
  assert.deepEqual(sock.sent.slice(base), [[5, 0, 0, 99, 0, 49]]);
  assert.deepEqual(J(handle.size()), {w: 100, h: 50});
});

test('nothing is sent while the socket is not open, even when the pointer is valid', async () => {
  const {handle, sock, handshake} = setup();
  await handshake(640, 480);
  const base = sock.sent.length;
  sock.readyState = 3;
  handle.pointer(10, 10, 1);
  assert.equal(sock.sent.length, base);
});

test('a server-side close: the state carries code and reason, the pointer goes quiet, and the socket is not closed again', async () => {
  const {handle, sock, states, handshake} = setup();
  await handshake(640, 480);
  const base = sock.sent.length;
  sock.onclose({code: 1001, reason: 'going away'});
  assert.deepEqual(J(states[states.length - 1]), {s: 'closed', code: 1001, reason: 'going away'});
  handle.pointer(10, 10, 1);
  assert.equal(sock.sent.length, base, 'ready is false after a close');
  await tick();
  assert.equal(sock.closes, 0, 'a pump that ends because the stream closed does not close the socket a second time');
});

test('a close during the handshake is not reported as an error and does not close the socket again', async () => {
  const {sock, states, feed} = setup();
  sock.onopen();
  await feed(Array.from(Buffer.from('RFB 003.008\n')));
  sock.onclose({code: 1006, reason: ''});
  await tick();
  assert.equal(sock.closes, 0);
  assert.deepEqual(J(states[states.length - 1]), {s: 'closed', code: 1006, reason: ''});
});

test('a named failure wins over the close reason, and an empty reason stays empty', async () => {
  const {sock, states, feed} = setup();
  sock.onopen();
  await feed(Array.from(Buffer.from('RFB 003.008\n')));
  await feed([2, 5, 6]);                                          // only types 5 and 6: nothing we can do
  sock.onclose({code: 1000, reason: 'bye'});
  assert.equal(states[states.length - 1].reason, 'שגיאה: השרת דורש אימות שאינו נתמך');
  assert.equal(sock.closes, 1);
});

test('closing from the page closes the socket, and a failure that lands afterwards is not reported', async () => {
  const {handle, sock, states, feed} = setup();
  sock.onopen();
  handle.close();
  assert.equal(sock.closes, 1);
  await feed(Array.from(Buffer.from('RFB 003.008\n')));
  await feed([0, ...u32(3), 98, 97, 100]);                         // the server refuses
  assert.equal(sock.closes, 1, 'no second close from the error path');
  sock.onclose({code: 1000, reason: ''});
  assert.equal(states[states.length - 1].reason, '', 'and no error text');
});

test('closing a socket that throws on close is harmless', () => {
  const {handle, sock} = setup();
  sock.close = () => { throw new Error('already closed'); };
  handle.close();
});

test('a page callback that throws does not stop the stream', async () => {
  const {sock, handshake, states} = setup({onstate: (s) => { if (s.s === 'ready') throw new Error('page bug'); }});
  await handshake(640, 480);
  assert.equal(states.some((s) => s.s === 'ready'), true);
  assert.equal(sock.sent.length, 6, 'the pixel format, encodings and first request were still sent');
  assert.equal(sock.closes, 0);
});

test('before the screen is announced: no size, the pointer is dropped; the first request after it is a full (not incremental) one', async () => {
  const {handle, sock, handshake} = setup();
  assert.deepEqual(J(handle.size()), {w: 0, h: 0}, 'no screen yet: size 0 x 0');
  handle.pointer(5, 5, 1);
  assert.deepEqual(sock.sent, [], 'a pointer before ServerInit is thrown away');
  await handshake(640, 480);
  assert.deepEqual(J(handle.size()), {w: 640, h: 480});
  const last = sock.sent[sock.sent.length - 1];
  assert.deepEqual(last, [3, 0, 0, 0, 0, 0, 2, 128, 1, 224], 'FramebufferUpdateRequest, incremental=0, the whole 640 x 480');
  sock.onclose({code: 1006, reason: ''});
  handle.pointer(5, 5, 1);
  assert.equal(sock.sent[sock.sent.length - 1], last, 'and after the close the pointer is quiet again');
});
