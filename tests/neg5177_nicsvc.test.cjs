// #5177: nicsvc.js -- "services per network card". nic_services_page.test.cjs walks the approved mockup states end to end;
// this file pins the values around them: how each helper picks its source of truth (and says "unread" instead of guessing),
// the card kind that decides the orange warnings, every status sentence, the drawer's messages and lock, what Save and the
// self-lockout confirm send, the handoff screen, the countdown with its fake clock, and the banner on every page.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const NOW = Date.UTC(2026, 11, 11, 12, 0, 0);
const J = (x) => JSON.parse(JSON.stringify(x));
const L = (o = {}) => ({console: null, monitor: null, multicast: null, netboot: null, interserver: null, ...o});
const svc = (name, services, extra = {}) => ({name, present: true, address: null, services, source: 'default', configured: services.length > 0, unreadable: false, listening: L(), ...extra});
const nic = (name, extra = {}) => ({name, state: 'up', present: true, enabled: false, description: '', speed_mbps: null, ...extra});
const STATE = (over = {}) => ({services: [], edited: false, window_seconds: 60, pending: null, last: null,
  you: {interface: 'ens33', address: '10.10.10.8', peer: '10.10.10.51'},
  nics: [svc('ens33', ['console', 'monitor'], {address: '10.10.10.8'}), svc('ens34', ['multicast'], {address: '10.44.0.1'}), svc('ens35', [])], ...over});

function setup({fixtures = {}, now = NOW, missing = []} = {}) {
  const nodes = new Map(), requests = [], intervals = new Map(), timeouts = [], cleared = [];
  let nextId = 1;
  function node(key) {
    if (!nodes.has(key)) {
      const attrs = {}, props = {}, cls = new Set();
      nodes.set(key, {key, value: '', innerHTML: '', textContent: '', hidden: false, dataset: {}, className: '', scrollTop: 0, attrs, props, cls, focused: [], inserted: [],
        style: {setProperty(k, v) { props[k] = v; }, removeProperty() {}}, onsubmit: null,
        classList: {add: (c) => cls.add(c), remove: (c) => cls.delete(c), toggle() {}, contains: (c) => cls.has(c)},
        addEventListener() {}, removeEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; }, insertAdjacentHTML() {},
        setAttribute(k, v) { attrs[k] = v; }, removeAttribute() {}, getAttribute: (k) => attrs[k] ?? null, closest() { return null; },
        focus(o) { this.focused.push(o ?? null); }, scrollIntoView() {}, remove() { this.removed = true; },
        insertBefore(el, ref) { this.inserted.push([el, ref]); }, firstChild: {tag: 'first'}});
    }
    return nodes.get(key);
  }
  class FixedDate extends Date {
    constructor(...a) { if (a.length === 0) super(now); else super(...a); }
    static now() { return now; }
  }
  const store = {};
  const qsa = {};
  const ctx = vm.createContext({console, URLSearchParams, URL, Date: FixedDate, Set, Map, Number, Math, JSON, Promise, String, Array, Object, Error,
    encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelector: node, querySelectorAll: (s) => qsa[s] || [], getElementById: (id) => (missing.includes(id) ? null : node('#' + id)),
      createElement: () => { let text = ''; return {className: '', set textContent(v) { text = String(v); }, get textContent() { return text; },
        get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
    location: {protocol: 'https:'}, sessionStorage: {getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }}, navigator: {},
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}}, localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: (fn, ms) => { const id = nextId++; intervals.set(id, {fn, ms}); return id; },
    clearInterval: (id) => { cleared.push(id); intervals.delete(id); },
    setTimeout: (fn, ms) => { timeouts.push({fn, ms}); return nextId++; }, clearTimeout() {},
    fetch: async (url, options = {}) => {
      const key = url.replace('/api/console', '').split('?')[0], method = options.method || 'GET';
      requests.push({url: key, method, body: options.body ? JSON.parse(options.body) : null});
      let f = fixtures[method + ' ' + key] !== undefined ? fixtures[method + ' ' + key] : fixtures[key];
      if (f instanceof Error) return {status: 500, ok: false, headers: {get: () => null}, json: async () => ({detail: f.message})};
      return {status: 200, ok: true, headers: {get: () => null}, json: async () => f ?? {ok: true}};
    }});
  for (const f of ['progress.js', ...consoleFiles(), 'net.js', 'netcfg.js', 'nicsvc.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  const run = (s) => vm.runInContext(s, ctx);
  run('ME=' + JSON.stringify({username: 'nadav', role: 'admin', version: 'v0.78.0', capabilities: {}})
    + '; globalThis.sheets=[]; globalThis.toasts=[]; globalThis.drawers=[]; globalThis.bodies=[]; globalThis.closed=0; globalThis.modal=0; globalThis.modalClosed=0;'
    + 'sheet=o=>{sheets.push(o);}; toast=(m)=>{toasts.push(m);}; renderCurrent=()=>{globalThis.rendered=(globalThis.rendered||0)+1;};'
    + 'openDrawer=(t,b,o)=>{drawers.push({t,b,o});}; setDrawerBody=(b)=>{bodies.push(b);}; closeDrawer=()=>{closed+=1;};'
    + 'openModalFrame=(m,c)=>{modal+=1;}; closeModal=()=>{modalClosed+=1;};');
  return {run, requests, node, intervals, timeouts, cleared, qsa, store, ctx};
}
const plain = (html) => html.replace(/<[^>]*>/g, '');
const withState = (t, state, nics = null) => { t.run('NICSVC=' + JSON.stringify(state)); if (nics) t.run('NICS=' + JSON.stringify(nics)); };

test('loading: a good answer is kept and the banner drawn; a bad shape is an error that clears the state and is rethrown', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  const v = await t.run('nicsvcLoad()');
  assert.equal(v.nics.length, 3);
  assert.equal(t.run('NICSVC_ERR'), '');
  const bad = setup({fixtures: {'/net/services': {nics: 'x'}}});
  withState(bad, STATE());
  await assert.rejects(bad.run('nicsvcLoad()'), /תשובה שאינה מצב שירותים/);
  assert.equal(bad.run('NICSVC'), null);
  assert.equal(bad.run('NICSVC_ERR'), 'תשובה שאינה מצב שירותים');
  const none = setup({fixtures: {'/net/services': null}});
  await assert.rejects(none.run('nicsvcLoad()'), /תשובה שאינה מצב שירותים/);
  assert.equal(await none.run('nicsvcBoot()'), null, 'the boot call never throws');
  assert.equal(none.run('NICSVC_ERR'), 'תשובה שאינה מצב שירותים', 'but the error stays for the network page');
});

test('a card row is found by name; no state or no such card is null', () => {
  const t = setup();
  assert.equal(t.run('nicsvcRow("ens33")'), null);
  withState(t, STATE());
  assert.equal(t.run('nicsvcRow("ens34").address'), '10.44.0.1');
  assert.equal(t.run('nicsvcRow("nope")'), null);
});

test('the card list comes from the network page, else the ports page (unless its last read failed), else the shared list, else unread', () => {
  const t = setup();
  assert.equal(t.run('typeof NETW'), 'undefined' === t.run('typeof NETW') ? 'undefined' : t.run('typeof NETW'));
  t.run('NICS=[{name:"shared"}]');
  assert.deepEqual(J(t.run('nicsvcNics()')), [{name: 'shared'}]);
  t.run('PORTS_NICS=[{name:"ports"}]');
  assert.deepEqual(J(t.run('nicsvcNics()')), [{name: 'ports'}]);
  t.run('portsNicsError="boom"');
  assert.equal(t.run('nicsvcNics()'), null, 'a failed read is "unread", not the old list');
  t.run('portsNicsError=""');
  t.run('NETW={nics:[{name:"netw"}]}');
  assert.deepEqual(J(t.run('nicsvcNics()')), [{name: 'netw'}]);
  t.run('NETW={}; PORTS_NICS=null');
  assert.deepEqual(J(t.run('nicsvcNics()')), [{name: 'shared'}]);
  t.run('NICS=null');
  assert.equal(t.run('nicsvcNics()'), null);
  t.run('NICS="x"');
  assert.equal(t.run('nicsvcNics()'), null, 'a non-list is unread');
  t.run('NICS=[{name:"a"},{name:"b"}]');
  assert.equal(t.run('nicsvcNic("b").name'), 'b');
  assert.equal(t.run('nicsvcNic("zz")'), null);
});

test('ports: the live port of a service, else the fallback; the listed port text of each service', () => {
  const t = setup();
  assert.equal(t.run('nicsvcPort("http_console","443/tcp")'), '443/tcp');
  t.run('NETW={ports:[{id:"http_console",port:"18443"},{id:"interserver",port:0},{id:"other",port:"1"}]}');
  assert.equal(t.run('nicsvcPort("http_console","443/tcp")'), '18443/tcp');
  assert.equal(t.run('nicsvcPort("interserver","7700/tcp")'), '7700/tcp', 'a row without a port uses the fallback');
  assert.equal(t.run('nicsvcPort("missing","x")'), 'x');
  const pt = (k) => t.run(`nicsvcPt(NICSVC_DEF.find((s) => s.k === "${k}"))`);
  assert.deepEqual(['console', 'monitor', 'multicast', 'netboot', 'interserver', 'ntp'].map(pt),
    ['18443/tcp', '', 'multicast UDP', 'DHCP 67 · TFTP 69', '7700/tcp', '123/udp']);
});

test('the kind of a card: management, distribution (deploy NIC, DHCP on, or a bond member), office (has an address), or none', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('a', [], {address: '1.1.1.1'}), svc('b', []), svc('c', []), svc('d', []), svc('e', []), svc('f', [])]}));
  t.run('isMgmtNic=(n)=>n==="f"; NET_DEPLOY={interface:"b"}; netBondMember=(n)=>n==="d"?"bond0":null;'
    + 'NICS=[{name:"c",enabled:true},{name:"e",enabled:false}]');
  assert.deepEqual(['a', 'b', 'c', 'd', 'e', 'f'].map((n) => t.run(`nicsvcKind("${n}")`)), ['office', 'dist', 'dist', 'dist', 'none', 'mgmt']);
  assert.equal(t.run('nicsvcKind("unknown")'), 'none');
  t.run('NET_DEPLOY=null');
  assert.equal(t.run('nicsvcKind("b")'), 'none');
});

test('an odd combination is the warning text of its card kind and service, empty otherwise', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('m', []), svc('d', []), svc('o', [], {address: '2.2.2.2'}), svc('n', [])]}));
  t.run('isMgmtNic=(n)=>n==="m"; NICS=[{name:"d",enabled:true}]');
  assert.match(t.run('nicsvcOdd("m","netboot")'), /^ברשת השרתים כבר יש DHCP של המכללה/);
  assert.match(t.run('nicsvcOdd("m","multicast")'), /^שידור מציף את הרשת בתעבורה כבדה\. ברשת השרתים/);
  assert.match(t.run('nicsvcOdd("d","console")'), /^הקונסולה המלאה לא אמורה להיות זמינה ברשת ההפצה/);
  assert.match(t.run('nicsvcOdd("d","interserver")'), /^הקו בין השרתים לא עובר ברשת ההפצה/);
  assert.match(t.run('nicsvcOdd("o","netboot")'), /^ברשת המשרדים יש DHCP/);
  assert.match(t.run('nicsvcOdd("o","multicast")'), /^שידור מציף את הרשת בתעבורה כבדה\. ברשת המשרדים/);
  assert.equal(t.run('nicsvcOdd("m","console")'), '');
  assert.equal(t.run('nicsvcOdd("n","netboot")'), '');
});

test('"you" and the other consoles: unknown interface means you are probably on this one; only present other cards count', () => {
  const t = setup();
  assert.deepEqual(J(t.run('nicsvcYou()')), {});
  assert.equal(t.run('nicsvcIsYou("a")'), false, 'nothing loaded');
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console']), svc('c', ['console'], {present: false}), svc('d', ['monitor'])]}));
  assert.equal(t.run('nicsvcIsYou("a")'), true);
  assert.equal(t.run('nicsvcIsYou("b")'), false);
  assert.deepEqual(J(t.run('nicsvcOtherConsole("a")').map((r) => r.name)), ['b']);
  assert.deepEqual(J(t.run('nicsvcOtherConsole("b")').map((r) => r.name)), ['a']);
  assert.equal(t.run('nicsvcOtherConsole("x").length'), 2, 'for an unrelated card both present console cards are "others"');
  withState(t, STATE({you: {interface: null}}));
  assert.equal(t.run('nicsvcIsYou("anything")'), true);
  withState(t, STATE({you: {interface: 'a'}}));
  assert.equal(t.run('nicsvcIsYou("zzz")'), false);
});

test('the console address leaves out the default port of its scheme and keeps any other port', () => {
  const t = setup();
  t.run('NETW={ports:[{id:"http_console",port:"443"}]}; ME.tls=true');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'https://10.0.0.5');
  t.run('NETW={ports:[{id:"http_console",port:"18443"}]}');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'https://10.0.0.5:18443');
  t.run('NETW={ports:[{id:"http_console",port:"80"}]}; ME.tls=false; location.protocol="http:"');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'http://10.0.0.5');
  t.run('NETW={ports:[{id:"http_console",port:"443"}]}');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'http://10.0.0.5:443', 'port 443 is not implied for http');
  t.run('location.protocol="https:"; ME.tls=false; NETW={ports:[{id:"http_console",port:"80"}]}');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'https://10.0.0.5:80', 'port 80 is not implied for https');
  t.run('ME.tls=true; location.protocol="http:"; NETW={ports:[{id:"http_console",port:"443"}]}');
  assert.equal(t.run('nicsvcConsoleUrl({address:"10.0.0.5"})'), 'https://10.0.0.5', 'the server TLS flag wins over the page protocol');
});

test('the services cell: unread, via a bond, not configured, no service, chips in the fixed order, odd chips orange, pending chip first', () => {
  const t = setup();
  assert.match(t.run('nicsvcCell({name:"a"})'), /<span class="muted" title="">לא נקרא<\/span>/);
  t.run('NICSVC_ERR="נפל <1>"');
  assert.match(t.run('nicsvcCell({name:"a"})'), /title="נפל &lt;1&gt;"/);
  withState(t, STATE({nics: [svc('a', ['ntp', 'monitor', 'console']), svc('b', [], {configured: true}), svc('c', []), svc('m', ['netboot'])]}));
  t.run('isMgmtNic=(n)=>n==="m"; netBondMember=(n)=>n==="slave"?"a":null; NICS=[]');
  assert.equal(t.run('nicsvcCell({name:"zzz"})'), '<span class="muted">לא נקרא</span>');
  assert.equal(t.run('nicsvcCell({name:"slave"})'), '<span class="ns-sc none">דרך a</span>');
  assert.equal(t.run('nicsvcCell({name:"c"})'), '<span class="ns-sc unset">לא הוגדר · הכול כבוי</span>');
  assert.equal(t.run('nicsvcCell({name:"b"})'), '<span class="ns-sc none">אף שירות</span>');
  const chips = [...t.run('nicsvcCell({name:"a"})').matchAll(/<span class="ns-sc">.*?<\/svg>([^<]+)<\/span>/g)].map((m) => m[1]);
  assert.deepEqual(chips, ['קונסולה', 'מוניטור', 'שרת זמן (NTP)']);
  const odd = t.run('nicsvcCell({name:"m"})');
  assert.match(odd, /<span class="ns-sc w" title="ברשת השרתים כבר יש DHCP[^"]*">.*אתחול מהרשת<span class="sr"> — צירוף חריג<\/span><\/span>/);
  withState(t, STATE({nics: [svc('a', ['console']), svc('b', ['monitor'])], pending: {interface: 'a', previous: ['console', 'monitor'], applied: ['monitor'], seconds_left: 42, window_seconds: 60}}));
  assert.match(t.run('nicsvcCell({name:"a"})'), /^<div class="ns-svcs"><span class="ns-sc w">.*קונסולה כובתה · <span data-ns-cd>42<\/span> שנ׳<\/span><span class="ns-sc">/);
  t.run('NICSVC_LEFT=17');
  assert.match(t.run('nicsvcCell({name:"a"})'), /<span data-ns-cd>17<\/span>/, 'the running countdown wins over the server value');
  withState(t, STATE({nics: [svc('a', ['console']), svc('b', ['monitor'])], pending: {interface: 'a', previous: ['console'], applied: ['console', 'monitor'], seconds_left: 5, window_seconds: 60}}));
  t.run('NICSVC_LEFT=0');
  assert.match(t.run('nicsvcCell({name:"a"})'), /שינוי ממתין · <span data-ns-cd>5<\/span> שנ׳/);
  assert.doesNotMatch(t.run('nicsvcCell({name:"b"})'), /ממתין/, 'only the pending card gets the chip');
  withState(t, STATE({nics: [svc('a', [], {configured: true})], pending: {interface: 'a', previous: [], applied: [], seconds_left: 9, window_seconds: 60}}));
  assert.doesNotMatch(t.run('nicsvcCell({name:"a"})'), /אף שירות/, 'a pending chip is a chip');
});

test('the name cell marks "your connection" except while a change on it is pending', () => {
  const t = setup();
  assert.equal(t.run('nicsvcNameCell({name:"ens33"})'), '<div class="ns-nm"><b>ens33</b></div>');
  withState(t, STATE());
  assert.equal(t.run('nicsvcNameCell({name:"ens33"})'), '<div class="ns-nm"><b>ens33</b><small><i></i>החיבור שלך</small></div>');
  assert.equal(t.run('nicsvcNameCell({name:"ens34"})'), '<div class="ns-nm"><b>ens34</b></div>');
  withState(t, STATE({pending: {interface: 'ens33', previous: [], applied: [], seconds_left: 3, window_seconds: 60}}));
  assert.equal(t.run('nicsvcNameCell({name:"ens33"})'), '<div class="ns-nm"><b>ens33</b></div>');
  withState(t, STATE({pending: {interface: 'ens34', previous: [], applied: [], seconds_left: 3, window_seconds: 60}}));
  assert.match(t.run('nicsvcNameCell({name:"ens33"})'), /החיבור שלך/, 'a pending change on another card changes nothing here');
});

test('row attributes: a connected card that was never set is tinted; the click handler carries the encoded name', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('a b', []), svc('up', ['console']), svc('down', [])]}));
  assert.equal(t.run('nicsvcRowAttrs({name:"a b",present:true,state:"up"})'),
    ` tabindex="0" class="ns-new" onclick="nicsvcRowClick(event,'a%20b')" onkeydown="if(event.key==='Enter')nicsvcRowClick(event,'a%20b')"`);
  assert.match(t.run('nicsvcRowAttrs({name:"up",present:true,state:"up"})'), /class=""/, 'already configured');
  assert.match(t.run('nicsvcRowAttrs({name:"down",present:true,state:"down"})'), /class=""/, 'not up');
  assert.match(t.run('nicsvcRowAttrs({name:"down",present:false,state:"up"})'), /class=""/, 'not present');
  assert.match(t.run('nicsvcRowAttrs({name:"zz",present:true,state:"up"})'), /class=""/, 'no row');
});

test('a click on a row opens the drawer, but not when it lands on a button, link, input or menu', () => {
  const t = setup();
  t.run('globalThis.opened=[]; nicsvcOpen=(e)=>opened.push(e);');
  t.run('nicsvcRowClick({target:{closest:()=>null}},"x")');
  t.run('nicsvcRowClick({target:{closest:(s)=>s==="button,a,input,.kebab"?{}:null}},"y")');
  t.run('nicsvcRowClick({},"z")');
  t.run('nicsvcRowClick(null,"w")');
  assert.deepEqual(J(t.run('opened')), ['x', 'z', 'w']);
});

test('the ports card: unread cards say so; an empty list says there is nothing to give services to; a table otherwise', () => {
  const t = setup();
  t.run('NICS=null');
  assert.match(t.run('nicsvcPortsCard()'), /כרטיסי הרשת לא נקראו — השירותים לכל כרטיס אינם ידועים.*\/net\/interfaces/s);
  withState(t, STATE(), []);
  assert.match(t.run('nicsvcPortsCard()'), /לא נמצאו כרטיסי רשת — אין לאיזה כרטיס לתת שירותים/);
  assert.doesNotMatch(t.run('nicsvcPortsCard()'), /card-b flush/);
  withState(t, STATE(), [nic('ens33'), nic('ens34')]);
  const html = t.run('nicsvcPortsCard()');
  assert.match(html, /card-b flush/);
  assert.match(html, /<th>כרטיס<\/th><th>שירותים שרצים עליו <span class="ns-help">· מה השרת נותן דרכו<\/span><\/th><th><span class="sr">פעולות<\/span><\/th>/);
  assert.match(html, /data-nic="ens34"/);
  assert.match(html, /onclick="nicsvcOpen\('ens34'\)">ערוך…<\/button>/);
});

test('table notes: an unread state, a connected unset card, a saved odd combination and an unreadable saved setting', () => {
  const t = setup();
  assert.equal(t.run('nicsvcTableNotes()'), '');
  t.run('NICSVC_ERR="נפל"');
  assert.match(t.run('nicsvcTableNotes()'), /<div class="c12">.*שירותי הכרטיסים לא נקראו.*\/net\/services: נפל.*<\/div>/s);
  t.run('NICSVC_ERR=""');
  t.run('isMgmtNic=(n)=>n==="mg"; netBondMember=(n)=>n==="bonded"?"b0":null');
  withState(t, STATE({nics: [svc('newone', []), svc('bonded', []), svc('mg', ['netboot'], {source: 'saved'}), svc('bad', [], {unreadable: true}), svc('gone', [])]}),
    [nic('newone', {speed_mbps: 1000}), nic('bonded'), nic('mg'), nic('bad')]);
  const html = t.run('nicsvcTableNotes()');
  assert.match(html, /<b>כרטיס מחובר שלא הוגדר: newone<\/b> — קישור [^.]*1[^.]*\. השרת לא מאזין עליו לשום דבר/);
  assert.equal((html.match(/כרטיס מחובר שלא הוגדר/g) || []).length, 2, 'newone and bad; a bond member is not announced');
  assert.doesNotMatch(html, /bonded/);
  assert.match(html, /<b>mg נותן אתחול מהרשת ברשת השרתים\.<\/b> ברשת השרתים כבר יש DHCP/);
  assert.match(html, /onclick="nicsvcOpen\('mg'\)">פתח את השירותים…<\/button>/);
  assert.match(html, /ההגדרה השמורה של bad לא נקראה — מוצגת ברירת המחדל של היום/);
  assert.equal((html.match(/<div class="c12">/g) || []).length, 4, 'newone, mg, bad and nothing for gone (no such card) or bonded');
  withState(t, STATE({nics: [svc('x', ['console'], {source: 'default'})]}), [nic('x')]);
  t.run('isMgmtNic=()=>false');
  assert.doesNotMatch(t.run('nicsvcTableNotes()'), /נותן/, 'only a SAVED odd combination is flagged');
  withState(t, STATE({nics: [svc('o', ['console'], {source: 'saved', address: '1.1.1.1'})]}), [nic('o')]);
  assert.doesNotMatch(t.run('nicsvcTableNotes()'), /נותן/, 'an office card may serve the console');
  withState(t, STATE({nics: [svc('d', ['console'], {source: 'saved'})]}), [nic('d', {enabled: true})]);
  assert.match(t.run('nicsvcTableNotes()'), /<b>d נותן קונסולה\.<\/b> הקונסולה המלאה/, 'no "on the servers network" suffix outside management');
});

test('opening the drawer: needs the state and a known card, follows a bond, and names the card with address and role', () => {
  const t = setup();
  t.run('nicsvcOpen("x")');
  assert.deepEqual(J(t.run('toasts')), ['שירותי הכרטיסים לא נקראו']);
  t.run('NICSVC_ERR="נפל"; nicsvcOpen("x")');
  assert.equal(t.run('toasts[1]'), 'שירותי הכרטיסים לא נקראו: נפל');
  withState(t, STATE({nics: [svc('a', ['console'], {address: '1.1.1.1'}), svc('b', ['monitor']), svc('bond0', ['ntp'], {configured: true})]}),
    [nic('a', {description: 'כיתה'}), nic('b')]);
  t.run('netBondMember=(n)=>n==="b"?"bond0":null; netRolePill=(n)=>"<i>תפקיד</i>"');
  t.run('nicsvcOpen("nope")');
  assert.equal(t.run('toasts[2]'), 'אין כרטיס nope במצב השירותים');
  t.run('nicsvcOpen("a")');
  assert.equal(t.run('drawers[0].t'), 'שירותים — a');
  assert.equal(t.run('drawers[0].o.sub'), 'כיתה · 1.1.1.1 · תפקיד');
  assert.deepEqual(J([...t.run('NICSVC_DRAFT.base')]), ['console']);
  assert.equal(t.run('NICSVC_DRAFT.tried'), false);
  t.run('nicsvcOpen("b")');
  assert.equal(t.run('NICSVC_DRAFT.name'), 'b', 'a member that has its own configuration keeps it');
  withState(t, STATE({nics: [svc('b', [], {configured: false}), svc('bond0', ['ntp'], {configured: true})]}), [nic('b')]);
  t.run('nicsvcOpen("b")');
  assert.equal(t.run('NICSVC_DRAFT.name'), 'bond0', 'an unconfigured bond member opens its bond');
  assert.equal(t.run('drawers[drawers.length-1].t'), 'שירותים — bond0');
  assert.equal(t.run('drawers[drawers.length-1].o.sub'), 'בלי כתובת');
  t.run('nicsvcOpen("b%20c")');
  assert.equal(t.run('toasts[toasts.length-1]'), 'אין כרטיס b c במצב השירותים', 'the name is decoded');
});

test('status sentences: pending change, not listening, still listening, running, multicast, off', () => {
  const t = setup();
  const s = (k) => `NICSVC_DEF.find((x) => x.k === "${k}")`;
  const st = (k, on, was, heard) => plain(t.run(`nicsvcStatus(${s(k)}, ${on}, ${was}, {listening:{${k}:${heard}}})`));
  assert.equal(st('ntp', true, false, null), 'יופעל בשמירה');
  assert.equal(st('ntp', false, true, null), 'יכובה בשמירה');
  assert.equal(st('ntp', true, true, false), 'מוגדר פעיל — אבל השרת לא מאזין כאן כרגע (ראו "פורטים")');
  assert.equal(st('ntp', false, false, true), 'כבוי בהגדרה — אבל השרת עדיין מאזין כאן');
  assert.equal(st('ntp', true, true, true), 'פעיל — השרת מאזין כאן');
  assert.equal(st('ntp', true, true, null), 'פעיל');
  assert.equal(st('multicast', true, true, true), 'פעיל — השרת משדר כאן');
  assert.equal(st('multicast', true, true, null), 'פעיל — השרת משדר כאן');
  assert.equal(st('ntp', false, false, false), 'כבוי — השרת לא מאזין כאן');
  assert.equal(st('multicast', false, false, null), 'כבוי — השרת לא משדר כאן');
  assert.equal(plain(t.run(`nicsvcStatus(${s('ntp')}, false, false, {})`)), 'כבוי — השרת לא מאזין כאן', 'no listening map at all');
  assert.match(t.run(`nicsvcStatus(${s('ntp')}, true, true, {listening:{ntp:false}})`), /^<span class="ns-st w">/);
  assert.match(t.run(`nicsvcStatus(${s('ntp')}, true, true, {listening:{ntp:true}})`), /^<span class="ns-st on">/);
  assert.match(t.run(`nicsvcStatus(${s('ntp')}, false, false, {})`), /^<span class="ns-st off">/);
});

function drawerOf(t, name, mutate = '') {
  t.run(`NICSVC_DRAFT={name:${JSON.stringify(name)},base:new Set(nicsvcRow(${JSON.stringify(name)}).services),draft:new Set(nicsvcRow(${JSON.stringify(name)}).services),tried:false};${mutate}`);
  return t.run('nicsvcDrawerHtml()');
}
const item = (html, k) => { const i = html.indexOf(`data-k="${k}"`); return html.slice(html.lastIndexOf('<li', i), html.indexOf('</li>', i) + 5); };

test('drawer: the last console card is locked (an info line, a red line once you tried), others are not', () => {
  const t = setup();
  withState(t, STATE(), [nic('ens33'), nic('ens34'), nic('ens35')]);
  t.run('isMgmtNic=()=>false');
  let html = drawerOf(t, 'ens33');
  assert.match(item(html, 'console'), /aria-disabled="true"/);
  assert.match(item(html, 'console'), /<div class="ns-msg info">.*זה הכרטיס היחיד עם קונסולה, ולכן היא נעולה כאן/s);
  assert.doesNotMatch(item(html, 'monitor'), /aria-disabled/);
  html = drawerOf(t, 'ens33', 'NICSVC_DRAFT.tried=true;');
  assert.match(item(html, 'console'), /<div class="ns-msg bad" role="alert">.*אי אפשר לכבות כאן\./s);
  withState(t, STATE({nics: [svc('ens33', ['console']), svc('ens34', ['console'], {address: '10.44.0.1'})]}), [nic('ens33'), nic('ens34')]);
  html = drawerOf(t, 'ens33');
  assert.doesNotMatch(item(html, 'console'), /aria-disabled/, 'another card has the console too');
  assert.doesNotMatch(item(html, 'console'), /ns-msg/);
  html = drawerOf(t, 'ens33', 'NICSVC_DRAFT.draft.delete("console");');
  assert.match(item(html, 'console'), /<div class="ns-msg"><svg.*<b>אתה מחובר דרך הכרטיס הזה\.<\/b> אחרי השמירה תתנתק, ותצטרך לאשר תוך 60 שניות מ-<span class="ns-addr">10\.44\.0\.1<\/span> — אחרת השינוי חוזר לבד\./s);
});

test('drawer: an odd combination warns only while it is on; netboot without DHCP says what the server will not do', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'other'}, nics: [svc('mg', ['netboot']), svc('plain', ['netboot'])]}), [nic('mg'), nic('plain', {enabled: false})]);
  t.run('isMgmtNic=(n)=>n==="mg"; netBondMember=(n)=>n==="plain"?null:null');
  let html = drawerOf(t, 'mg');
  assert.match(item(html, 'netboot'), /<div class="ns-msg" role="status">.*<b>צירוף חריג\.<\/b> ברשת השרתים כבר יש DHCP.* אפשר לשמור — רק שתדע\./s);
  html = drawerOf(t, 'mg', 'NICSVC_DRAFT.draft.delete("netboot");');
  assert.doesNotMatch(item(html, 'netboot'), /צירוף חריג/);
  html = drawerOf(t, 'plain');
  assert.match(item(html, 'netboot'), /<div class="ns-msg info">.*אין DHCP מוגדר בכרטיס הזה — השרת יגיש בו TFTP וערוץ סוכן \(7712\), אבל לא יחלק כתובות\./s);
  html = drawerOf(t, 'plain', 'NICSVC_DRAFT.draft.delete("netboot");');
  assert.doesNotMatch(item(html, 'netboot'), /אין DHCP/);
  withState(t, STATE({you: {interface: 'other'}, nics: [svc('plain', ['netboot'])]}), [nic('plain', {enabled: true})]);
  assert.doesNotMatch(item(drawerOf(t, 'plain'), 'netboot'), /אין DHCP/, 'DHCP is on');
  withState(t, STATE({you: {interface: 'other'}, nics: [svc('plain', ['netboot'])]}), [nic('plain', {enabled: false})]);
  t.run('netBondMember=(n)=>"bond0"');
  assert.doesNotMatch(item(drawerOf(t, 'plain'), 'netboot'), /אין DHCP/, 'a bond member does not hand out addresses itself');
});

test('drawer: each service has its name, port text, description, switch state; the change list and the save button follow the draft', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'other'}, nics: [svc('ens34', ['multicast', 'ntp'])]}), [nic('ens34')]);
  t.run('NETW={ports:[{id:"http_console",port:"18443"}]}');
  let html = drawerOf(t, 'ens34');
  assert.match(item(html, 'multicast'), /class="ns-svr on" data-k="multicast"/);
  assert.match(item(html, 'monitor'), /class="ns-svr" data-k="monitor"/);
  assert.match(item(html, 'ntp'), /<label for="ns-ntp">שרת זמן \(NTP\)<span class="pt">123\/udp<\/span><\/label><p id="ns-d-ntp">השרת מספק שעה למחשבים ברשת של הכרטיס\./);
  assert.match(item(html, 'console'), /<label for="ns-console">קונסולה<span class="pt">18443\/tcp<\/span>/);
  assert.doesNotMatch(item(html, 'monitor'), /class="pt"/, 'monitor has no port text');
  assert.match(item(html, 'ntp'), /id="ns-ntp" type="checkbox" role="switch" checked aria-describedby="ns-d-ntp" onchange="nicsvcToggle\('ntp',this\)"/);
  assert.doesNotMatch(item(html, 'monitor'), /checked/);
  assert.match(html, /id="nsSave" onclick="nicsvcSave\(\)" disabled>שמור והחל<\/button>/, 'no change, no save');
  assert.doesNotMatch(html, /ישתנה בשמירה/);
  html = drawerOf(t, 'ens34', 'NICSVC_DRAFT.draft.add("monitor"); NICSVC_DRAFT.draft.delete("ntp");');
  assert.match(html, /<div class="ns-chg" aria-live="polite"><b>ישתנה בשמירה:<\/b><ul><li>מוניטור — יופעל<\/li><li>שרת זמן \(NTP\) — יכובה<\/li><\/ul><\/div>/);
  assert.match(html, /id="nsSave" onclick="nicsvcSave\(\)" >שמור והחל<\/button>/);
  assert.match(item(html, 'monitor'), /יופעל בשמירה/);
});

test('drawer top note: never set, you are on it (with peer and address), unknown connection, or nothing', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'a', peer: '9.9.9.9', address: '8.8.8.8'}, nics: [svc('a', ['console'], {address: '1.1.1.1'}), svc('b', ['console']), svc('c', [])]}), [nic('a'), nic('b'), nic('c')]);
  assert.match(drawerOf(t, 'c'), /<div class="ns-note">.*<b>כרטיס שלא הוגדר — הכול כבוי\.<\/b> זו ברירת המחדל הבטוחה/s);
  let html = drawerOf(t, 'a');
  assert.match(html, /<b>אתה מחובר דרך הכרטיס הזה<\/b> — מהמחשב <span class="ns-addr">9\.9\.9\.9<\/span> לכתובת <span class="ns-addr">1\.1\.1\.1<\/span>/);
  withState(t, STATE({you: {interface: 'a', address: '8.8.8.8'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  html = drawerOf(t, 'a');
  assert.doesNotMatch(html, /מהמחשב/, 'no peer, no "from computer"');
  assert.match(html, /לכתובת <span class="ns-addr">8\.8\.8\.8<\/span>/, 'the card has no address: the connection address is used');
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  assert.match(drawerOf(t, 'a'), /לכתובת <span class="ns-addr"><\/span>/);
  withState(t, STATE({you: {interface: null, address: '7.7.7.7'}, nics: [svc('a', ['console']), svc('b', ['console'])]}), [nic('a'), nic('b')]);
  assert.match(drawerOf(t, 'a'), /<b>לא ידוע דרך איזה כרטיס אתה מחובר<\/b> \(7\.7\.7\.7\) — כיבוי קונסולה בכל כרטיס יטופל כאילו הוא החיבור שלך\./);
  withState(t, STATE({you: {interface: null}, nics: [svc('a', ['console'])]}), [nic('a')]);
  assert.match(drawerOf(t, 'a'), /\(\?\)/, 'no address at all');
  withState(t, STATE({you: {interface: 'zzz'}, nics: [svc('a', ['console']), svc('b', ['console'])]}), [nic('a'), nic('b')]);
  assert.doesNotMatch(drawerOf(t, 'a'), /ns-note/, 'connected through another card: no note');
});

test('drawer save label: turning off the console you are on asks to "save and apply…"', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'])]}), [nic('a'), nic('b')]);
  assert.match(drawerOf(t, 'a', 'NICSVC_DRAFT.draft.delete("console");'), />שמור והחל…<\/button>/);
  assert.match(drawerOf(t, 'a', 'NICSVC_DRAFT.draft.add("monitor");'), />שמור והחל<\/button>/);
  assert.match(drawerOf(t, 'b', 'NICSVC_DRAFT.draft.delete("console");'), />שמור והחל<\/button>/, 'not the card you are on');
});

test('the footer hint counts the changes; the old hint is removed; no footer or no draft is a no-op', () => {
  const t = setup();
  const foot = t.node('#drawerFoot');
  foot.querySelector = () => foot.oldHint;
  foot.oldHint = {remove() { foot.oldRemoved = true; }};
  t.run('nicsvcFoot()');
  assert.equal(foot.inserted.length, 0, 'no draft yet');
  const hint = (mutate) => { foot.inserted.length = 0; t.run(`NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(["console"]),tried:false};${mutate};nicsvcFoot()`); return foot.inserted[0][0]; };
  assert.equal(hint('').textContent, 'אין שינויים');
  assert.equal(hint('NICSVC_DRAFT.draft.add("ntp")').textContent, 'שינוי אחד · חל מיד');
  const two = hint('NICSVC_DRAFT.draft.add("ntp");NICSVC_DRAFT.draft.add("monitor")');
  assert.equal(two.textContent, '2 שינויים · חל מיד');
  assert.equal(two.className, 'n-hint');
  assert.equal(foot.inserted[0][1].tag, 'first');
  assert.equal(foot.oldRemoved, true);
});

test('a redraw replaces the body, keeps the scroll position and puts the focus back on the switch', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'x'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(["console"]),tried:false}');
  const body = t.node('#drawerBody'); body.scrollTop = 120;
  const input = t.node('#ns-ntp');
  t.run('nicsvcRedraw("ntp")');
  assert.equal(t.run('bodies.length'), 1);
  assert.equal(body.scrollTop, 120);
  assert.deepEqual(J(input.focused), [{preventScroll: true}]);
});

test('toggling: a locked switch is switched back on and explains itself; a normal one follows its checkbox', () => {
  const t = setup();
  t.run('nicsvcToggle("ntp",{checked:true})');
  assert.equal(t.run('bodies.length'), 0, 'no draft: nothing happens');
  withState(t, STATE({you: {interface: 'x'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(["console"]),tried:false}');
  t.run('nicsvcToggle("ntp",{checked:true,getAttribute:()=>null})');
  assert.deepEqual(J([...t.run('NICSVC_DRAFT.draft')].sort()), ['console', 'ntp']);
  t.run('nicsvcToggle("ntp",{checked:false,getAttribute:()=>null})');
  assert.deepEqual(J([...t.run('NICSVC_DRAFT.draft')]), ['console']);
  const locked = {checked: false, getAttribute: (k) => (k === 'aria-disabled' ? 'true' : null)};
  t.run('globalThis.lockedInput=null');
  vm.runInContext('globalThis.setLocked=(i)=>{lockedInput=i;}', t.ctx);
  t.ctx.setLocked(locked);
  t.run('nicsvcToggle("console",lockedInput)');
  assert.equal(locked.checked, true);
  assert.equal(t.run('NICSVC_DRAFT.tried'), true);
  assert.deepEqual(J([...t.run('NICSVC_DRAFT.draft')]), ['console'], 'the locked service stays on');
  const other = {checked: false, getAttribute: (k) => (k === 'aria-disabled' ? 'false' : null)};
  t.ctx.setLocked(other);
  t.run('nicsvcToggle("console",lockedInput)');
  assert.deepEqual(J([...t.run('NICSVC_DRAFT.draft')]), [], 'aria-disabled="false" is not locked');
  assert.equal(t.run('bodies.length'), 4);
});

test('the wanted list follows the fixed service order, not the order of switching', () => {
  const t = setup();
  t.run('NICSVC_DRAFT={name:"a",base:new Set(),draft:new Set(["ntp","console","netboot"]),tried:false}');
  assert.deepEqual(J(t.run('nicsvcWanted()')), ['console', 'netboot', 'ntp']);
});

test('save: a PUT with the wanted services, a toast naming them, the drawer closed and the state re-read', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  await t.run('nicsvcSave()');
  assert.equal(t.requests.length, 0, 'no draft, no request');
  withState(t, STATE({you: {interface: 'other'}, nics: [svc('a b', ['console'])]}), [nic('a b')]);
  t.run('NICSVC_DRAFT={name:"a b",base:new Set(["console"]),draft:new Set(["console","ntp","monitor"]),tried:false}');
  await t.run('nicsvcSave()');
  assert.deepEqual(t.requests.map((r) => [r.method, r.url, r.body]), [['PUT', '/net/services/a%20b', {services: ['console', 'monitor', 'ntp']}], ['GET', '/net/services', null]]);
  assert.equal(t.run('closed'), 1);
  assert.equal(t.run('toasts[0]'), 'נשמר — a b נותן עכשיו: קונסולה · מוניטור · שרת זמן (NTP)');
  t.run('NICSVC_DRAFT={name:"a b",base:new Set(["console"]),draft:new Set(),tried:false}');
  await t.run('nicsvcSave()');
  assert.equal(t.run('toasts[1]'), 'נשמר — a b נותן עכשיו: אף שירות');
  const failing = setup({fixtures: {'PUT /net/services/a': new Error('סירב')}});
  withState(failing, STATE({you: {interface: 'other'}}));
  failing.run('NICSVC_DRAFT={name:"a",base:new Set(),draft:new Set(["ntp"]),tried:false}');
  await failing.run('nicsvcSave()');
  assert.deepEqual(J(failing.run('toasts')), ['סירב']);
  assert.equal(failing.run('closed'), 0, 'a refusal keeps the drawer open');
});

test('saving the console off on the card you are on goes to the confirmation, not to the server', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'], {address: '10.0.0.9'})]}), [nic('a'), nic('b', {description: 'ההפצה'})]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(),tried:false}');
  await t.run('nicsvcSave()');
  assert.equal(t.requests.length, 0);
  assert.equal(t.run('sheets.length'), 1);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(["console"]),tried:false}');
  assert.equal(t.run('nicsvcIsYou("a") && NICSVC_DRAFT.base.has("console") && !NICSVC_DRAFT.draft.has("console")'), false);
});

test('refresh: a failed read is a toast with its message; the page is redrawn only on the network and ports pages', async () => {
  const bad = setup({fixtures: {'/net/services': {nics: 1}}});
  await bad.run('nicsvcRefresh()');
  assert.equal(bad.run('toasts[0]'), 'מצב השירותים לא נקרא: תשובה שאינה מצב שירותים');
  const t = setup({fixtures: {'/net/services': STATE()}});
  t.run('current="settings"');
  await t.run('nicsvcRefresh()');
  assert.equal(t.run('globalThis.rendered||0'), 0);
  t.run('current="network"'); await t.run('nicsvcRefresh()');
  t.run('current="ports"'); await t.run('nicsvcRefresh()');
  assert.equal(t.run('rendered'), 2);
});

test('the lockout confirmation: red button, the three consequences with the other address and the window, and extra changes', () => {
  const t = setup();
  withState(t, STATE({window_seconds: 45, you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'], {address: '10.0.0.9'}), svc('c', [], {address: '9.9.9.9'})]}),
    [nic('a'), nic('b', {description: 'ההפצה'}), nic('c')]);
  t.run('NETW={ports:[{id:"http_console",port:"18443"}]}; ME.tls=true');
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console","monitor"]),draft:new Set(["ntp"]),tried:false}; nicsvcConfirm()');
  const s = t.run('sheets[0]');
  assert.equal(s.title, 'לכבות את הקונסולה ב-a?');
  assert.equal(s.sub, 'אתה מחובר לשרת דרך הכרטיס הזה.');
  assert.equal(s.submitLabel, 'כבה והתנתק');
  assert.equal(s.danger, true);
  const lis = [...s.note.matchAll(/<li class="([^"]*)">.*?<span>(.*?)<\/span><\/li>/g)].map((m) => [m[1], plain(m[2])]);
  assert.deepEqual(lis, [['bad', 'תתנתק ברגע ההחלה. הדף הזה יפסיק לענות.'],
    ['clk', 'יש לך 45 שניות להיכנס מההפצה, בכתובת https://10.0.0.9:18443, ולאשר שם.'],
    ['und', 'לא אישרת בזמן? אין מה לעשות. השרת מחזיר לבד את ההגדרה הקודמת, והקונסולה חוזרת ל-a.'],
    ['', 'באותה שמירה: מוניטור יכובה, שרת זמן (NTP) יופעל.']]);
  assert.match(s.note, /^<ul class="n-impact">/);
});

test('the lockout confirmation without another console: a generic name and no address; no extra line when only the console changes', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(),tried:false}; nicsvcConfirm()');
  const note = t.run('sheets[0].note');
  assert.match(plain(note), /להיכנס מכרטיס אחר, בכתובת , ולאשר שם\./);
  assert.doesNotMatch(note, /באותה שמירה/);
  const named = setup();
  withState(named, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'])]}), [nic('a'), nic('b')]);
  named.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(),tried:false}; nicsvcConfirm()');
  assert.match(plain(named.run('sheets[0].note')), /להיכנס מb, בכתובת , ולאשר שם\./);
});

test('confirming the lockout sends handoff with the wanted services and returns the handoff screen as the closer', async () => {
  const out = {pending: {window_seconds: 30}, go: ['https://10.0.0.9']};
  const t = setup({fixtures: {'PUT /net/services/a': out}});
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'], {address: '10.0.0.9'})]}), [nic('a'), nic('b')]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console","monitor"]),draft:new Set(["monitor"]),tried:false}; nicsvcConfirm(); globalThis.handed=[]; nicsvcHandoff=(n,o)=>handed.push([n,o]);');
  const closer = await t.run('sheets[0]').onSubmit();
  assert.deepEqual(t.requests.map((r) => [r.method, r.url, r.body]), [['PUT', '/net/services/a', {services: ['monitor'], handoff: true}]]);
  closer();
  assert.deepEqual(J(t.run('handed')), [['a', out]]);
  assert.equal(t.timeouts.length, 1, 'the focus goes to the cancel button after 40ms');
  assert.equal(t.timeouts[0].ms, 40);
});

test('the countdown ring: the share left, the seconds, an optional big label, and no division by zero', () => {
  const t = setup();
  assert.equal(t.run('nicsvcRing(30,60,false)'),
    '<div class="ns-ring" style="--p:0.5" role="timer" aria-label="נשארו 30 שניות"><svg viewBox="0 0 36 36"><circle class="bg" cx="18" cy="18" r="16"/><circle class="fg" cx="18" cy="18" r="16" pathLength="100.5"/></svg><b data-ns-cd>30</b></div>');
  assert.match(t.run('nicsvcRing(60,60,true)'), /^<div class="ns-ring big" style="--p:1".*<b data-ns-cd>60<\/b><span class="lbl2">שניות<\/span><\/div>$/);
  assert.match(t.run('nicsvcRing(5,0,false)'), /style="--p:0"/);
});

test('the handoff screen: the new address with a copy button, the old address to come back to, and a countdown to a reload', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('a b', ['console'], {address: '10.0.0.5'})]}));
  const form = t.node('#sheet'), go = t.node('#nsGo');
  t.run('nicsvcHandoff("a b",{pending:{window_seconds:30},go:["https://10.0.0.9/x"]})');
  assert.equal(t.run('closed'), 1);
  assert.equal(form.className, 'sheet win n-narrow');
  assert.equal(form.cls.has('hidden'), false);
  assert.equal(t.run('modal'), 1);
  assert.match(form.innerHTML, /<h3 id="nsHandH">השינוי הוחל\. החיבור הזה מתנתק\.<\/h3>/);
  assert.match(form.innerHTML, /<b data-ns-cd>30<\/b>/);
  assert.match(form.innerHTML, /<a class="btn primary" id="nsGo" href="https:\/\/10\.0\.0\.9\/x">.*<span class="mono" dir="ltr">https:\/\/10\.0\.0\.9\/x<\/span><\/a>/);
  assert.match(form.innerHTML, /onclick="nicsvcCopy\('https%3A%2F%2F10\.0\.0\.9%2Fx'\)"/);
  assert.match(form.innerHTML, /והקונסולה חוזרת ל-a b, בכתובת <span class="ns-addr">10\.0\.0\.5<\/span>/);
  let prevented = 0; form.onsubmit({preventDefault() { prevented += 1; }});
  assert.equal(prevented, 1);
  assert.equal(t.timeouts[0].ms, 40, 'focus on the link');
  assert.equal(t.run('NICSVC_LEFT'), 30);
  const tick = [...t.intervals.values()][0];
  assert.equal(tick.ms, 1000);
});

test('the handoff screen without an answer: 60 seconds, no link, and no old address when the card has none', () => {
  const t = setup({missing: ['nsGo']});
  withState(t, STATE({nics: [svc('a', ['console'])]}));
  const form = t.node('#sheet');
  t.run('nicsvcHandoff("a",null)');
  assert.match(form.innerHTML, /<b data-ns-cd>60<\/b>/);
  assert.match(form.innerHTML, /<span class="muted">לא נמצאה כתובת אחרת שהקונסולה פתוחה בה<\/span>/);
  assert.doesNotMatch(form.innerHTML, /nsGo/);
  assert.doesNotMatch(form.innerHTML, /, בכתובת/);
  assert.equal(t.timeouts.length, 0, 'no link, no focus');
  t.run('nicsvcHandoff("zz",{pending:{},go:[]})');
  assert.match(form.innerHTML, /<b data-ns-cd>60<\/b>/);
});

test('when the handoff countdown ends: the modal closes, the state is re-read and the page redrawn', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  withState(t, STATE({nics: [svc('a', ['console'])]}));
  t.run('nicsvcHandoff("a",{pending:{window_seconds:1},go:["g"]})');
  const tick = [...t.intervals.values()][0];
  tick.fn();
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(t.run('modalClosed'), 1);
  assert.equal(t.run('rendered'), 1);
  assert.deepEqual(t.requests.map((r) => r.url), ['/net/services']);
});

test('copying the address: the decoded text goes to the clipboard and a toast says so; a failure shows the text itself', async () => {
  const t = setup();
  t.run('globalThis.copied=[]; navigator.clipboard={writeText:(x)=>{copied.push(x);return Promise.resolve();}}');
  t.run('nicsvcCopy("https%3A%2F%2Fa%2Fb")');
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(J(t.run('copied')), ['https://a/b']);
  assert.deepEqual(J(t.run('toasts')), ['הכתובת הועתקה']);
  t.run('navigator.clipboard={writeText:()=>Promise.reject(new Error("no"))}');
  t.run('nicsvcCopy("x%20y")');
  await new Promise((r) => setImmediate(r));
  assert.equal(t.run('toasts[1]'), 'x y');
  t.run('navigator.clipboard=null');
  t.run('nicsvcCopy("%E0%A4%A")');
  assert.equal(t.run('toasts[2]'), '%E0%A4%A', 'a bad escape is shown as it is');
});

test('the countdown ticks every second, updates every counter and ring, announces 30 and 10, and calls done at zero', () => {
  const t = setup();
  let done = 0;
  const cds = [{textContent: ''}, {textContent: ''}], rings = [{style: {setProperty(k, v) { this.v = [k, v]; }}, setAttribute(k, v) { this.a = [k, v]; }}];
  t.qsa['[data-ns-cd]'] = cds; t.qsa['.ns-ring'] = rings;
  const live = t.node('#nsLive');
  vm.runInContext('globalThis.done=()=>{doneCalls+=1;}; globalThis.doneCalls=0;', t.ctx);
  t.run('nicsvcCountdown(31,60,()=>{doneCalls+=1;})');
  const id = t.run('NICSVC_TICK');
  assert.equal(t.run('NICSVC_LEFT'), 31);
  const tick = t.intervals.get(id);
  assert.equal(tick.ms, 1000);
  tick.fn();
  assert.equal(t.run('NICSVC_LEFT'), 30);
  assert.deepEqual(cds.map((c) => c.textContent), [30, 30]);
  assert.deepEqual(rings[0].style.v, ['--p', 0.5]);
  assert.deepEqual(rings[0].a, ['aria-label', 'נשארו 30 שניות']);
  assert.equal(live.textContent, 'נשארו 30 שניות לאישור השינוי ברשת');
  live.textContent = '';
  tick.fn();
  assert.equal(live.textContent, '', '29 is not announced');
  t.run('NICSVC_LEFT=11'); tick.fn();
  assert.equal(live.textContent, 'נשארו 10 שניות לאישור השינוי ברשת');
  t.run('NICSVC_LEFT=2'); tick.fn();
  assert.equal(t.run('doneCalls'), 0);
  tick.fn();
  assert.equal(t.run('NICSVC_LEFT'), 0);
  assert.equal(t.run('doneCalls'), 1);
  assert.equal(t.run('NICSVC_TICK'), null);
  assert.ok(t.cleared.includes(id));
  tick.fn();
  assert.equal(t.run('NICSVC_LEFT'), 0, 'never below zero');
  assert.equal(rings.length, 1);
  t.run('nicsvcCountdown(3,0,null)');
  const tick2 = t.intervals.get(t.run('NICSVC_TICK'));
  tick2.fn(); assert.deepEqual(rings[0].style.v, ['--p', 0]);
  t.run('NICSVC_LEFT=1'); tick2.fn();
  assert.equal(t.run('NICSVC_TICK'), null, 'no callback is fine');
});

test('starting a new countdown clears the previous one', () => {
  const t = setup();
  t.run('nicsvcCountdown(10,10,null)');
  const first = t.run('NICSVC_TICK');
  t.run('nicsvcCountdown(10,10,null)');
  assert.ok(t.cleared.includes(first));
  assert.equal(t.intervals.has(first), false);
});

test('dismissing a "reverted" banner remembers the event time (decoded) for this tab and redraws; storage trouble is tolerated', () => {
  const t = setup();
  assert.equal(t.run('nicsvcDismissed("2026-12-11T11:50:00+00:00")'), false);
  t.run('nicsvcDismiss("2026-12-11T11%3A50%3A00%2B00%3A00")');
  assert.equal(t.store['imagesrv-nicsvc-dismissed'], '2026-12-11T11:50:00+00:00');
  assert.equal(t.run('nicsvcDismissed("2026-12-11T11:50:00+00:00")'), true);
  assert.equal(t.run('nicsvcDismissed("other")'), false);
  t.run('nicsvcDismiss("%E0%A4%A")');
  assert.equal(t.store['imagesrv-nicsvc-dismissed'], '%E0%A4%A');
  t.run('sessionStorage={getItem(){throw new Error("x")},setItem(){throw new Error("x")}}');
  assert.equal(t.run('nicsvcDismissed("a")'), false);
  t.run('nicsvcDismiss("a")');
});

const LAST = (o = {}) => ({event: 'reverted', at: '2026-12-11T11:50:00+00:00', interface: 'a', reason: 'expired', errors: [], ...o});
const banner = (t, over, nics = [nic('a')]) => { withState(t, STATE({nics: [svc('a', ['console'], {address: '10.0.0.5'})], ...over}), nics); t.run('NICSVC_LEFT=0'); return t.run('nicsvcBannerHtml()'); };

test('banner: nothing without a state; a corrupt marker offers undo', () => {
  const t = setup();
  assert.equal(t.run('nicsvcBannerHtml()'), '');
  const html = banner(t, {pending: {corrupt: true}});
  assert.match(html, /^<div class="ns-pend bad" role="alert">.*<b>סמן ההמתנה של שינוי ברשת פגום<\/b><p>השרת יחזיר את ההגדרה הקודמת\. אפשר להחזיר עכשיו\.<\/p>.*onclick="nicsvcUndo\(\)">החזר עכשיו<\/button>/s);
});

test('banner: a pending change says what was turned off and on, where, how long is left, with keep and undo', () => {
  const t = setup();
  let html = banner(t, {pending: {interface: 'a', previous: ['console', 'monitor'], applied: ['monitor', 'ntp'], seconds_left: 42, window_seconds: 60}}, [nic('a', {description: 'כיתה'})]);
  assert.match(html, /^<div class="ns-pend" role="region" aria-label="שינוי ברשת ממתין לאישור">/);
  assert.match(html, /חוזר בעוד <span data-ns-cd>42<\/span> שנ׳<\/b><p>קונסולה כובתה · שרת זמן \(NTP\) הופעלה ב-a \(כיתה\)\. אם לא תאשר, ההגדרה הקודמת תחזור לבד\.<\/p>/);
  assert.match(html, /style="--p:0.7"/);
  assert.match(html, /onclick="nicsvcKeep\(\)">השאר את השינוי<\/button><button class="btn" type="button" onclick="nicsvcUndo\(\)">החזר עכשיו/);
  html = banner(t, {pending: {interface: 'a', previous: ['console'], applied: ['console'], seconds_left: 5, window_seconds: 60}});
  assert.match(html, /<p>השירותים שונו ב-a\. /, 'no visible difference, no card description');
  html = banner(t, {pending: {interface: 'a', applied: ['ntp'], seconds_left: 5, window_seconds: 60}});
  assert.match(html, /<p>שרת זמן \(NTP\) הופעלה ב-a\./, 'no previous list');
  t.run('NICSVC_LEFT=9');
  assert.match(t.run('nicsvcBannerHtml()'), /חוזר בעוד <span data-ns-cd>9<\/span>/, 'the running countdown wins');
});

test('banner: a revert in the last 15 minutes says why; older, dismissed or other events show nothing', () => {
  const t = setup();
  const why = (reason, extra = {}) => plain(banner(t, {last: LAST({reason, ...extra})}));
  assert.match(why('expired'), /השינוי ברשת חזר לבד.*לא אושר תוך 60 שניות, ולכן השרת החזיר את ההגדרה הקודמת: הקונסולה פעילה שוב ב-a, בכתובת 10\.0\.0\.5\./);
  assert.match(why('operator'), /השינוי ברשת חזר.*הוחזר לבקשתך: הקונסולה/);
  assert.doesNotMatch(why('operator'), /חזר לבד/);
  assert.match(why('boot'), /השרת אותחל לפני שהשינוי אושר, ולכן ההגדרה הקודמת חזרה/);
  assert.match(why('apply_failed'), /ההחלה נכשלה, ולכן ההגדרה הקודמת חזרה/);
  assert.match(why('other', {reason_he: 'סיבה אחרת'}), /סיבה אחרת/);
  assert.match(why('other'), /ההגדרה הקודמת חזרה/);
  const html = banner(t, {last: LAST({errors: ['e1', 'e2']})});
  assert.match(html, /^<div class="ns-pend bad" role="status">/);
  assert.match(plain(html), /שגיאה: e1 · e2/);
  assert.match(banner(t, {last: LAST()}), /^<div class="ns-pend info" role="status">/);
  assert.match(banner(t, {last: LAST()}), /nicsvcDismiss\('2026-12-11T11%3A50%3A00%2B00%3A00'\)">/);
  assert.equal(banner(t, {last: LAST({at: '2026-12-11T11:44:59+00:00'})}), '', 'older than 15 minutes');
  assert.notEqual(banner(t, {last: LAST({at: '2026-12-11T11:45:01+00:00'})}), '', 'just inside the 15 minutes');
  assert.equal(banner(t, {last: LAST({event: 'kept'})}), '');
  assert.equal(banner(t, {last: LAST({at: ''})}), '');
  assert.equal(banner(t, {last: null}), '');
  t.store['imagesrv-nicsvc-dismissed'] = '2026-12-11T11:50:00+00:00';
  assert.equal(banner(t, {last: LAST()}), '', 'dismissed');
  withState(t, STATE({nics: [svc('a', [], {address: '10.0.0.5'})], last: LAST({at: '2026-12-11T11:55:00+00:00'})}), [nic('a')]);
  assert.doesNotMatch(t.run('nicsvcBannerHtml()'), /הקונסולה פעילה שוב/, 'the console is not back on that card');
  withState(t, STATE({nics: [svc('a', ['console'])], last: LAST({at: '2026-12-11T11:55:00+00:00'})}), [nic('a')]);
  assert.match(t.run('nicsvcBannerHtml()'), /הקונסולה פעילה שוב ב-a\./);
  assert.doesNotMatch(t.run('nicsvcBannerHtml()'), /בכתובת/, 'no address, no address text');
});

test('the banner slot, the countdown and the poll: started only for a live pending change, stopped when it is over', () => {
  const t = setup();
  const slot = t.node('#nicPend');
  withState(t, STATE({pending: {interface: 'a', previous: ['console'], applied: [], seconds_left: 25, window_seconds: 60}, nics: [svc('a', [])]}));
  t.run('nicsvcBanner()');
  assert.match(slot.innerHTML, /ns-pend/);
  assert.equal(t.run('NICSVC_LEFT'), 25);
  assert.equal([...t.intervals.values()].filter((i) => i.ms === 5000).length, 1, 'the 5s poll');
  assert.equal([...t.intervals.values()].filter((i) => i.ms === 1000).length, 1, 'the 1s countdown');
  t.run('nicsvcBanner()');
  assert.equal(t.intervals.size, 2, 'running timers are not doubled');
  const poll = [...t.intervals.values()].find((i) => i.ms === 5000);
  t.run('globalThis.refreshes=0; nicsvcRefresh=()=>{refreshes+=1;}');
  poll.fn();
  assert.equal(t.run('refreshes'), 1);
  t.run('document.hidden=true'); poll.fn();
  assert.equal(t.run('refreshes'), 1, 'a hidden page does not poll');
  const count = [...t.intervals.values()].find((i) => i.ms === 1000);
  t.run('NICSVC_LEFT=1'); count.fn();
  assert.equal(t.run('refreshes'), 2, 'the countdown ending re-reads the state');
  withState(t, STATE({pending: null}));
  t.run('nicsvcBanner()');
  assert.equal([...t.intervals.values()].filter((i) => i.ms === 5000).length, 0, 'the poll stops');
  assert.equal(t.run('NICSVC_POLL'), null);
  withState(t, STATE({pending: {corrupt: true}}));
  t.run('nicsvcBanner()');
  assert.equal(t.run('NICSVC_POLL'), null, 'a corrupt marker has nothing to poll for');
});

test('keeping the change: POST confirm, a toast that says what stayed, the countdown stopped; a failure toasts and re-reads', async () => {
  const state = (p) => STATE({pending: p, you: {interface: 'a', address: '10.0.0.9'}, nics: [svc('a', [])]});
  const t = setup({fixtures: {'/net/services': STATE()}});
  withState(t, state({interface: 'a', previous: ['console'], applied: ['monitor'], seconds_left: 5, window_seconds: 60}));
  t.run('nicsvcCountdown(5,60,null)');
  const id = t.run('NICSVC_TICK');
  await t.run('nicsvcKeep()');
  assert.deepEqual(t.requests.map((r) => [r.method, r.url]), [['POST', '/net/services/confirm'], ['GET', '/net/services']]);
  assert.equal(t.run('toasts[0]'), 'השינוי נשמר — הקונסולה כבויה ב-a. נכנסים מ-10.0.0.9.');
  assert.ok(t.cleared.includes(id));
  assert.equal(t.run('NICSVC_TICK'), null);
  const other = setup({fixtures: {'/net/services': STATE()}});
  withState(other, state({interface: 'a', previous: ['monitor'], applied: ['monitor', 'console'], seconds_left: 5, window_seconds: 60}));
  other.run('NICSVC.you={}');
  await other.run('nicsvcKeep()');
  assert.equal(other.run('toasts[0]'), 'השינוי נשמר — a עודכן.');
  const none = setup({fixtures: {'/net/services': STATE()}});
  withState(none, STATE({pending: null}));
  await none.run('nicsvcKeep()');
  assert.equal(none.run('toasts[0]'), 'השינוי נשמר');
  const bad = setup({fixtures: {'POST /net/services/confirm': new Error('לא אושר'), '/net/services': STATE()}});
  withState(bad, state({interface: 'a', previous: [], applied: [], seconds_left: 5, window_seconds: 60}));
  bad.run('nicsvcCountdown(5,60,null)');
  const keep = bad.run('NICSVC_TICK');
  await bad.run('nicsvcKeep()');
  assert.deepEqual(J(bad.run('toasts')), ['לא אושר']);
  assert.deepEqual(bad.requests.map((r) => r.url), ['/net/services/confirm', '/net/services']);
  assert.equal(bad.run('NICSVC_TICK'), keep, 'the countdown keeps running after a failed confirm');
});

test('undoing the change: POST revert, the countdown stopped and the state re-read even when the server refuses', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  withState(t, STATE());
  t.run('nicsvcCountdown(5,60,null)');
  const id = t.run('NICSVC_TICK');
  await t.run('nicsvcUndo()');
  assert.deepEqual(t.requests.map((r) => [r.method, r.url]), [['POST', '/net/services/revert'], ['GET', '/net/services']]);
  assert.ok(t.cleared.includes(id));
  const bad = setup({fixtures: {'POST /net/services/revert': new Error('אי אפשר'), '/net/services': STATE()}});
  withState(bad, STATE());
  await bad.run('nicsvcUndo()');
  assert.deepEqual(J(bad.run('toasts')), ['אי אפשר']);
  assert.deepEqual(bad.requests.map((r) => r.url), ['/net/services/revert', '/net/services']);
});

test('an icon is its own drawing; an unknown name is an empty box, never "undefined"', () => {
  const t = setup();
  assert.match(t.run('nsIc("ok")'), /^<svg class="n-ic " viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"\/><path d="m8 12\.5/);
  assert.equal(t.run('nsIc("zzz", "big")'), '<svg class="n-ic big" viewBox="0 0 24 24" aria-hidden="true"></svg>');
});

test('the ports card with exactly one card is still a flush table', () => {
  const t = setup();
  withState(t, STATE(), [nic('only')]);
  assert.match(t.run('nicsvcPortsCard()'), /card-b flush/);
});

test('opening the drawer and every redraw refresh the footer hint', () => {
  const t = setup();
  withState(t, STATE({you: {interface: 'x'}, nics: [svc('a', ['console'])]}), [nic('a')]);
  const foot = t.node('#drawerFoot');
  t.run('nicsvcOpen("a")');
  assert.equal(foot.inserted.length, 1, 'the hint is drawn when the drawer opens');
  assert.equal(foot.inserted[0][0].textContent, 'אין שינויים');
  t.run('NICSVC_DRAFT.draft.add("ntp"); nicsvcRedraw("ntp")');
  assert.equal(foot.inserted.length, 2, 'and again after each redraw');
  assert.equal(foot.inserted[1][0].textContent, 'שינוי אחד · חל מיד');
});

test('a redraw and the lockout confirmation tolerate a missing switch or cancel button', () => {
  const t = setup({missing: ['ns-ntp', 'sf-cancel', 'drawerBody']});
  withState(t, STATE({you: {interface: 'a'}, nics: [svc('a', ['console']), svc('b', ['console'], {address: '1.1.1.1'})]}), [nic('a'), nic('b')]);
  t.run('NICSVC_DRAFT={name:"a",base:new Set(["console"]),draft:new Set(["console"]),tried:false}');
  t.run('nicsvcRedraw("ntp")');
  t.run('NICSVC_DRAFT.draft.delete("console"); nicsvcConfirm()');
  assert.equal(t.timeouts.length, 0, 'no cancel button, nothing to focus');
});

test('the handoff screen un-hides the sheet even when it was hidden', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('a', ['console'])]}));
  const form = t.node('#sheet');
  form.cls.add('hidden');
  t.run('nicsvcHandoff("a",{pending:{window_seconds:30},go:["g"]})');
  assert.equal(form.cls.has('hidden'), false);
});

test('dismissing the "reverted" banner clears it from the page at once', () => {
  const t = setup();
  const slot = t.node('#nicPend');
  withState(t, STATE({nics: [svc('a', ['console'])], last: LAST({at: '2026-12-11T11:55:00+00:00'})}), [nic('a')]);
  t.run('nicsvcBanner()');
  assert.match(slot.innerHTML, /השינוי ברשת חזר/);
  t.run('nicsvcDismiss("2026-12-11T11%3A55%3A00%2B00%3A00")');
  assert.equal(slot.innerHTML, '');
});

test('a revert is shown for 15 minutes exactly: a second inside is shown, the boundary itself and a second past it are not', () => {
  const t = setup();
  const ago = (ms) => new Date(NOW - ms).toISOString();
  assert.notEqual(banner(t, {last: LAST({at: ago(899500)})}), '');
  assert.equal(banner(t, {last: LAST({at: ago(900000)})}), '');
  assert.equal(banner(t, {last: LAST({at: ago(900500)})}), '');
});

test('keeping a change: a card that still has the console after the change is "updated", not "console off"', async () => {
  const t = setup({fixtures: {'/net/services': STATE()}});
  withState(t, STATE({pending: {interface: 'a', previous: ['console'], applied: ['console', 'ntp'], seconds_left: 5, window_seconds: 60}, you: {interface: 'x'}, nics: [svc('a', [])]}));
  await t.run('nicsvcKeep()');
  assert.equal(t.run('toasts[0]'), 'השינוי נשמר — a עודכן.');
});

test('loading redraws the page banner both ways: a fresh answer shows it, and a failed read clears what was there', async () => {
  const ok = setup({fixtures: {'/net/services': STATE({nics: [svc('a', ['console'])], last: LAST({at: new Date(NOW - 60000).toISOString()})})}});
  ok.run('NICS=' + JSON.stringify([nic('a')]));
  const slot = ok.node('#nicPend');
  assert.equal(slot.innerHTML === undefined || slot.innerHTML === '', true);
  await ok.run('nicsvcLoad()');
  assert.match(slot.innerHTML, /השינוי ברשת חזר/, 'the banner follows the new state');
  const bad = setup({fixtures: {'/net/services': {nics: 'x'}}});
  const old = bad.node('#nicPend');
  old.innerHTML = 'STALE BANNER';
  await assert.rejects(bad.run('nicsvcLoad()'), /תשובה שאינה/);
  assert.equal(old.innerHTML, '', 'a failed read does not leave the old banner on the page');
});

test('the handoff window draws the big countdown ring, full at the start', () => {
  const t = setup();
  withState(t, STATE({nics: [svc('a', ['console'])]}));
  t.run('nicsvcHandoff("a",{pending:{window_seconds:45},go:["g"]})');
  const html = t.node('#sheet').innerHTML;
  assert.match(html, /<div class="ns-ring big" style="--p:1"/);
  assert.match(html, /<b data-ns-cd>45<\/b>/);
});
