// ‏#3561 גל 2 (נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA") -- הקונסולה בוחרת אותם כיעד סבב.
// ‏SATA נבחר לפי ה-`port` (מספר ה-ataN) כמו תמיד; NVMe ו-SAS/SCSI לפי מפתח החיבור שלהם (`nvme:<PCI>`, `scsi:<PCI>:<C>:<T>`),
// בשדה `keys` בצד `ports` -- לא ממציאים מספר פורט. בלי vm מול דפדפן: console.js ב-vm מול DOM מזערי ו-fetch מזויף.
// בקרה שלילית: server/static/console.js חזר לבסיס (הטסט נופל: אין `keys`, `connKey` לא מכיר scsi, וכו').
const {consoleFiles} = require('./console_src.cjs');
const {decorate} = require('./disk_rule_fixture.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');
const minutesAgo = (n) => new Date(Date.now() - n * 60000).toISOString();
const GB256 = 256060514304;
const C1 = 'a0:48:1c:8a:18:40';
const NVME = 'nvme:0000:03:00.0', SCSI = 'scsi:0000:04:00.0:0:5';
const served = (fixtures, key) => { const v = fixtures[key]; return v && typeof v === 'object' && !v.__status ? decorate(JSON.parse(JSON.stringify(v)), fixtures['/disk-failures']) : v; };

const DISKS = [
  {dev: 'sda', size_bytes: GB256, model: 'SATA SSD', serial: 'S1', port: 1, pci: null, scsi: null, smart: 'ok'},
  {dev: 'nvme0n1', size_bytes: GB256, model: 'NVMe SSD', serial: 'N1', port: null, pci: '0000:03:00.0', scsi: null, smart: 'ok'},
  {dev: 'sdb', size_bytes: GB256, model: 'SAS HDD', serial: 'Z1', port: null, pci: null, scsi: '0000:04:00.0:0:5', smart: 'ok'},
];
const drawer = (d, extra = {}) => ({...d, fresh: true, selected: false, state: null, error: null, bytes_written: 0, bytes_total: 0, stalled_s: null, crc_delta: null, ...extra});

function setup({mapping = ['sata:1', NVME, SCSI], disks = DISKS} = {}) {
  const requests = [], nodes = new Map();
  const node = (key) => {
    if (!nodes.has(key)) nodes.set(key, {value: '', innerHTML: '', textContent: '', hidden: false, dataset: {}, style: {removeProperty() {}},
      classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}, removeEventListener() {}, querySelector() { return null; },
      querySelectorAll() { return []; }, insertAdjacentHTML() {}, setAttribute() {}, removeAttribute() {}, focus() {}, appendChild(c) { return c; }});
    return nodes.get(key);
  };
  const fixtures = {
    '/groups': [{id: 'grp_CLONERS', label: 'מחשבי שיכפול', role: 'cloner', sort: 1, machines: 1}],
    '/machines': [{mac: C1, suffix: 'מחשב 1', group_id: 'grp_CLONERS', note: null, drawer_count: mapping.length, drawer_slots: mapping, prompt: null,
      disks, disks_reported_at: minutesAgo(1), inventory: null, inventory_seen_at: null}],
    '/net': [{mac: C1, ip: '10.44.12.118', description: '', first_seen: '2026-09-01T08:00:00Z', last_seen: minutesAgo(1), registered: true,
      name: 'מחשב 1', group_id: 'grp_CLONERS', group_label: 'מחשבי שיכפול', role: 'cloner', boot: null}],
    '/disk-failures': [],
    '/images': [{id: 'img_1', name: 'office365', description: '', folder: '', sort: 1, family: 'windows', os: 'windows', created: '2026-09-12T10:00:00Z',
      source_disk_bytes: GB256, total_compressed_bytes: 20e9, partitions: 4, min_target_bytes: 53005516800}],
    '/overview': {images: 1, machines: 1, storage: null, pulls: [], room: null, session: null},
    '/room': {round: null, stream_stalled: false, disk_floor: null, machines: [{mac: C1, name: 'מחשב 1', drawer_count: mapping.length, drawer_slots: mapping,
      awake: true, drawers: 3, fresh_drawers: 3, joined: false, state: null, bytes_written: 0, bytes_total: 0, error: null, drawer_list: disks.map((d) => drawer(d))}]},
    '/room/driver-models': [{vendor: 'HP', model: 'HP EliteDesk 800 G6', packages: ['g6-all']}],
  };
  const ctx = vm.createContext({console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, String, Array, Error, encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelector: node, querySelectorAll: () => [], getElementById: (id) => node('#' + id),
      createElement: (t) => { if (t === 'small' || t === 'br') return {tag: t, textContent: ''}; let text = ''; return {set textContent(v) { text = String(v); }, get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}}, localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async (url, options = {}) => {
      const key = url.replace('/api/console', '').split('?')[0]; requests.push({url, options});
      const v = fixtures[key];
      return {status: 200, ok: true, headers: {get: () => null}, json: async () => served(fixtures, key) ?? {ok: true}};
    }});
  for (const f of ['progress.js', ...consoleFiles(), 'net.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  vm.runInContext(fs.readFileSync(path.join(root, 'netsenses.js'), 'utf8'), ctx);   // #4546: console.js calls loadNetSenses()
  const run = (s) => vm.runInContext(s, ctx);
  run('ME={username:"admin",role:"admin",server_name:"srv",version:"v0.32.1",capabilities:{classrooms:true}}; current="deploy"; sheet = o => { globalThis.formOptions=o; }; selectPageById=(id)=>{ current=id; }; toast=(m)=>{ globalThis.toasted=m; }; renderCurrent=()=>{}; activateTab=()=>{}; monitorMachine=()=>{};');
  for (const [name, key] of [['OVERVIEW', '/overview'], ['MACHINES', '/machines'], ['GROUPS', '/groups'], ['DISK_FAILURES', '/disk-failures'], ['NET', '/net'], ['ROOM', '/room'], ['IMAGES', '/images']]) run(name + '=' + JSON.stringify(served(fixtures, key)));
  run('ROOM_KEY=JSON.stringify([ROOM,MACHINES.map(m=>[m.mac,m.prompt])]);');
  return {run, requests};
}
const posted = (requests) => JSON.parse(requests.find((x) => x.url === '/api/console/room' && x.options.method === 'POST').options.body);

test('the connection of a SAS/SCSI disk is `scsi:<HBA>:<C>:<T>`, written "SAS ..." like "NVMe ...", and ordered after the NVMe ones', () => {
  const {run} = setup();
  assert.equal(run(`connKey(${JSON.stringify(DISKS[2])})`), SCSI);
  assert.equal(run(`connKey({port:null,pci:null,scsi:null})`), null, 'no connection we can name is none, not a guess');
  assert.equal(run(`connKey({port:3,scsi:'0000:04:00.0:0:5'})`), 'sata:3', 'a SATA port still wins');
  assert.equal(run(`connText('${SCSI}')`), 'SAS 04:00.0:0:5');
  assert.equal(run(`connText('${NVME}')`), 'NVMe 03:00.0');
  assert.deepEqual(JSON.parse(run(`JSON.stringify(['${SCSI}','nvme#1','${NVME}','sata:2'].sort(smapCmp))`)), ['sata:2', NVME, 'nvme#1', SCSI], 'as drawer_slots.order');
  assert.equal(run(`smapConnName('${SCSI}', ['${NVME}'])`), 'SAS 04:00.0:0:5', 'not "NVMe 0"');
});

test('a round chosen on a machine with a SATA, an NVMe and a SAS drawer sends `ports` for SATA and `keys` for the others, each drawn as it is chosen', async () => {
  const {run, requests} = setup();
  run("roomFormSet('image','img_1'); roomFormSet('target','3'); roomPickAll()");
  await run('openRoomRoundSubmit()');
  assert.deepEqual(posted(requests), {image_id: 'img_1', target_drives: 3, target_slots: [{mac: C1, ports: [1], keys: [NVME, SCSI], displayed: [
    {port: 1, serial: 'S1', size_bytes: GB256}, {key: NVME, serial: 'N1', size_bytes: GB256}, {key: SCSI, serial: 'Z1', size_bytes: GB256}]}]});
  assert.equal(run('DEPLOY.err'), '');
});

test('an NVMe drawer can be ticked on its own, and a round of SATA only still has no `keys` field at all', async () => {
  const a = setup();
  a.run("roomFormSet('image','img_1'); roomPick('" + C1 + "@" + NVME + "')");
  await a.run('openRoomRoundSubmit()');
  assert.deepEqual(posted(a.requests).target_slots, [{mac: C1, ports: [], keys: [NVME], displayed: [{key: NVME, serial: 'N1', size_bytes: GB256}]}]);
  const b = setup();
  b.run("roomFormSet('image','img_1'); roomPick('" + C1 + "@1')");
  await b.run('openRoomRoundSubmit()');
  assert.deepEqual(posted(b.requests).target_slots, [{mac: C1, ports: [1], displayed: [{port: 1, serial: 'S1', size_bytes: GB256}]}], 'the body of before');
});

test('an NVMe/SAS drive that the machine mapping does not hold is not a target (the server takes only a mapped connection)', () => {
  const {run} = setup({mapping: ['sata:1']});
  const ok = JSON.parse(run('JSON.stringify(roomPickSlots(roomMachines()).filter(x=>x.d).map(x=>[x.d.dev,x.ok]))'));
  assert.deepEqual(ok, [['sda', true], ['nvme0n1', false], ['sdb', false]]);
});

test('the live round card keeps the NVMe/SAS drawers the round chose (`target_slots[].keys`) and drops the ones it did not', () => {
  const {run} = setup();
  const round = {target_slots: [{mac: C1, ports: [1], keys: [NVME]}]};
  const got = JSON.parse(run(`JSON.stringify(roundSlots(MACHINES[0], ${JSON.stringify(round)}).map(s=>s.disk.dev))`));
  assert.deepEqual(got, ['sda', 'nvme0n1']);
  const old = JSON.parse(run(`JSON.stringify(roundSlots(MACHINES[0], ${JSON.stringify({target_slots: [{mac: C1, ports: [1]}]})}).map(s=>s.disk.dev))`));
  assert.deepEqual(old, ['sda'], 'a round from before: ports only');
});
