// #4619: the console monitor (monitor.js) and the remote mode (remote-monitor.js) speak RFB through ONE core (rfb-core.js).
// What this pins is what two copies could drift on: the bytes the two clients send after the same ServerInit, and the named
// error each gives the same hostile server (a rectangle outside the screen, a ServerCutText over the ceiling). Both clients
// run in a vm against a fake WebSocket and canvas, like monitor_client.test.cjs and remote_monitor_3066.test.cjs.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');
const src = (name) => fs.readFileSync(path.join(root, name), 'utf8');

const u16 = (n) => [(n >> 8) & 255, n & 255];
const u32 = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const rect = (x, y, w, h, enc) => [...u16(x), ...u16(y), ...u16(w), ...u16(h), ...u32(enc >>> 0)];
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
const SERVER_BYTES = (w, h) => [
  [...Buffer.from('RFB 003.008\n')],            // version
  [1, 1],                                        // one security type: None
  [0, 0, 0, 0],                                  // SecurityResult OK
  [...u16(w), ...u16(h), ...new Array(16).fill(0), ...u32(0)],   // ServerInit, no name
];

function fakeCanvas() {
  const g = {fillStyle: '', fillRect() {}, drawImage() {}, putImageData() {},
    createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)})};
  return {width: 0, height: 0, getContext: () => g};
}

/* The remote-mode client: the handshake is driven through `open()` and the fake socket. */
function remote() {
  const sockets = [], states = [];
  class FakeWebSocket {
    constructor(url) { this.url = url; this.sent = []; this.readyState = 1; this.closed = false; sockets.push(this); }
    send(b) { this.sent.push(Array.from(b)); }
    close() { this.closed = true; }
  }
  const window = {};
  const ctx = vm.createContext({console, window, WebSocket: FakeWebSocket, Uint8Array, Uint8ClampedArray, TextEncoder, TextDecoder,
    Promise, Math, Error, Array, Number});
  vm.runInContext(src('rfb-core.js'), ctx);
  vm.runInContext(src('remote-monitor.js'), ctx);
  window.RemoteMonitor.open({url: 'wss://srv/x', canvas: fakeCanvas(), onstate: (s) => states.push(s)});
  const sock = sockets[0];
  const feed = async (bytes) => { sock.onmessage({data: new Uint8Array(bytes).buffer}); await tick(); };
  const closing = () => { sock.onclose({code: 1006, reason: ''}); return states.find((s) => s.s === 'closed'); };   // what the page sees after the client closed it
  return {sock, states, feed, closing, handshake: async (w, h) => { sock.onopen(); for (const part of SERVER_BYTES(w, h)) await feed(part); }};
}

/* The console monitor page: the globals of monitor.js live in the vm, and `connect()` opens the socket. */
function monitorPage() {
  const sockets = [];
  const node = () => ({textContent: '', className: '', value: '', style: {}, disabled: false, title: '', onclick: null,
    classList: {add() {}, remove() {}, contains: () => false}, addEventListener() {}, focus() {},
    getBoundingClientRect: () => ({left: 0, top: 0, width: 1, height: 1}), getContext: () => fakeCanvas().getContext()});
  const nodes = {};
  class FakeWebSocket {
    constructor(url) { this.url = url; this.sent = []; this.readyState = 1; this.closed = false; sockets.push(this); }
    send(b) { this.sent.push(Array.from(b)); }
    close() { this.closed = true; }
  }
  FakeWebSocket.OPEN = 1;
  const ctx = vm.createContext({console, URLSearchParams, Uint8Array, Uint8ClampedArray, TextEncoder, TextDecoder, Promise, Math,
    Error, Array, JSON, Number, encodeURIComponent, location: {search: '?mac=aa:bb:cc:dd:ee:ff&name=C1', protocol: 'http:', host: 'srv'},
    document: {getElementById: (id) => (nodes[id] ||= node()), title: '', addEventListener() {}, removeEventListener() {},
      documentElement: {classList: {add() {}, remove() {}, contains: () => false}}},
    WebSocket: FakeWebSocket, setTimeout: () => 1, clearTimeout() {}, fetch: async () => ({ok: true, json: async () => ({})}), Date});
  vm.runInContext(src('rfb-core.js'), ctx);
  vm.runInContext(src('monitor.js'), ctx);
  const sock = sockets[0];
  const feed = async (bytes) => { sock.onmessage({data: new Uint8Array(bytes).buffer}); await tick(); };
  return {sock, ctx, run: (s) => vm.runInContext(s, ctx), feed,
    handshake: async (w, h) => { sock.onopen(); for (const part of SERVER_BYTES(w, h)) await feed(part); }};
}

test('after the same ServerInit both clients send the same pixel format, encodings and first request', async () => {
  const r = remote(), m = monitorPage();
  await r.handshake(16, 8);
  await m.handshake(16, 8);
  const tail = (sent) => sent.slice(3).slice(0, 3);          // after version, security type, ClientInit
  assert.equal(r.sock.sent.length >= 6 && m.sock.sent.length >= 6, true, `${r.sock.sent.length} / ${m.sock.sent.length} messages`);
  assert.deepEqual(tail(m.sock.sent), tail(r.sock.sent));
  assert.deepEqual(r.sock.sent[5], [3, 0, 0, 0, 0, 0, 0, 16, 0, 8], 'a full, non-incremental request of the 16x8 screen');
});

test('both clients are refused by the same name: a rectangle outside the screen, with its place and the screen size', async () => {
  const r = remote(), m = monitorPage();
  for (const c of [r, m]) {
    await c.handshake(1024, 768);
    await c.feed([0, 0, 0, 1, ...rect(1000, 0, 100, 10, 0)]);    // a Raw rectangle that sticks out of 1024x768
  }
  const want = 'מלבן Raw מחוץ למסך: 1000,0 100×10 במסך 1024×768';
  const closed = r.closing();
  assert.ok(closed && closed.reason.includes(want), `remote-monitor.js said: ${closed && closed.reason}`);
  assert.equal(r.sock.closed, true);
  assert.equal(m.sock.closed, true, 'monitor.js closes the socket on the same rectangle');
  assert.ok(m.run('statusEl.textContent').includes(want), `monitor.js said: ${m.run('statusEl.textContent')}`);
});

test('both clients refuse a ServerCutText above 64KB by name, with its length', async () => {
  const r = remote(), m = monitorPage();
  for (const c of [r, m]) {
    await c.handshake(16, 8);
    await c.feed([3, 0, 0, 0, ...u32(64 * 1024 + 1)]);
  }
  const closed = r.closing();
  assert.ok(closed && closed.reason.includes('ServerCutText ארוך מדי: 65537 בייט'), `remote-monitor.js said: ${closed && closed.reason}`);
  assert.equal(r.sock.closed, true);
  assert.equal(m.sock.closed, true);
  assert.ok(m.run('statusEl.textContent').includes('ServerCutText ארוך מדי: 65537 בייט'), `monitor.js said: ${m.run('statusEl.textContent')}`);
});

test('both clients take their ByteStream from the core, and the core is what the pages ship', () => {
  const m = monitorPage();
  assert.equal(m.run('ByteStream === RfbCore.ByteStream'), true);
  assert.equal(m.run('typeof RfbCore.MAX_STREAM_BYTES'), 'number');
  for (const name of ['monitor.js', 'remote-monitor.js']) {
    assert.ok(!/class\s+ByteStream\b|function\s+ByteStream\b/.test(src(name)), `${name} brings its own ByteStream`);
  }
});
