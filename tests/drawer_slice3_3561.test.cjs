// ‏#3561 גל 3 (נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA") -- הקונסולה שולחת דרייברים ושמות מחשב גם למגירת NVMe/SAS.
// ‏גל 2 סירב להם בשם; עכשיו פריט נושא `key` (מפתח החיבור) במקום `port`, והשרת מסרב רק למה שאינו יעד. הסדר בתצוגה המקדימה של
// השמות: משכפל, SATA לפי הפורט, ואחריו NVMe ו-SAS. פס ייצור (יותר דיסקים ממגירות) סופר גם מגירות NVMe/SAS שבמיפוי.
// ‏"הצעת השרת" ממלאת גם `keys`. בלי vm מול דפדפן: console.js ב-vm מול DOM מזערי ו-fetch מזויף.
// בקרה שלילית: server/static/{console,console-prodline,console-roundsuggest}.js חזרו לבסיס (הטסט נופל: הקונסולה עדיין מסרבת, ושולחת `port` בלבד).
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


const DRV = "DRIVER_MODELS=[{vendor:'HP',model:'HP EliteDesk 800 G6',packages:['g6-all']}]; roomFormSet('image','img_1'); ";

test('drivers for a SATA, an NVMe and a SAS drawer are posted by port or by key, and nothing is refused', async () => {
  const {run, requests} = setup();
  run(DRV + "roomFormSet('drv',true); roomFormSet('target','3'); roomPickAll(); roomDrvAll('0')");
  await run('openRoomRoundSubmit()');
  const body = posted(requests);
  assert.deepEqual(body.driver_models, [
    {mac: C1, port: 1, vendor: 'HP', model: 'HP EliteDesk 800 G6'},
    {mac: C1, key: NVME, vendor: 'HP', model: 'HP EliteDesk 800 G6'},
    {mac: C1, key: SCSI, vendor: 'HP', model: 'HP EliteDesk 800 G6'}]);
  assert.equal(run('DEPLOY.err'), '', 'no refusal text any more');
});

test('the model of one NVMe drawer is chosen apart from the SATA one, and the drawer is named as the rest of the console names it', () => {
  const {run} = setup();
  run(DRV + "roomFormSet('drv',true); roomPickAll(); roomDrvSet('" + C1 + "@" + NVME + "', '0')");
  const labels = JSON.parse(run('JSON.stringify(roomDriverSlots(roomMachines()).map((s) => [s.slot, !!DEPLOY.form.drvMap[s.key]]))'));
  assert.deepEqual(labels, [[1, false], [NVME, true], [SCSI, false]]);
  assert.deepEqual(JSON.parse(run('JSON.stringify(roomDriverChoice(roomMachines()).models)')), [{mac: C1, key: NVME, vendor: 'HP', model: 'HP EliteDesk 800 G6'}], 'only the drawer that got a model');
});

test('a computer name per drawer: SATA by port, NVMe and SAS by key, in the order SATA, NVMe, SAS', async () => {
  const {run, requests} = setup();
  run("roomFormSet('image','img_1'); roomFormSet('target','3'); roomPickAll(); nmSet('on', true); nmSet('prefix', 'LAB'); nmSet('mode', 'tmpl')");
  await run('openRoomRoundSubmit()');
  assert.equal(run('DEPLOY.err'), '');
  assert.deepEqual(posted(requests).hostnames, {names: [
    {mac: C1, port: 1, name: 'LAB-01'}, {mac: C1, key: NVME, name: 'LAB-02'}, {mac: C1, key: SCSI, name: 'LAB-03'}]});
});

test('the name preview writes the connection of an NVMe/SAS drawer where a SATA one has its number', () => {
  const {run} = setup();
  run("roomFormSet('image','img_1'); roomFormSet('target','3'); roomPickAll(); nmSet('on', true); nmSet('prefix', 'LAB')");
  const html = run('nmRowsHtml(roomMachines())');
  assert.match(html, /<b>0<\/b>/, 'SATA 0');
  assert.match(html, /<b>NVMe 03:00\.0<\/b>/);
  assert.match(html, /<b>SAS 04:00\.0:0:5<\/b>/);
  assert.ok(!html.includes('NaN'), 'no port number is invented for a drawer that has none');
});

test('more disks than drawers is a production line, and the drawers are the SATA, the NVMe and the SAS ones', () => {
  const {run} = setup();
  run("roomFormSet('image','img_1'); roomFormSet('target','3'); roomPick('" + C1 + "@" + NVME + "')");
  assert.equal(run('plDrawers(roomMachines())'), 3, 'sata:1, the NVMe and the SAS drawer are all of the drawers of the machine');
  assert.equal(run('plIsLine(roomMachines())'), false);
  run("roomFormSet('target','4')");
  assert.equal(run('plIsLine(roomMachines())'), true);
});

test('a line row of an NVMe drawer finds the drawer by its key', () => {
  const {run} = setup();
  const pl = {disks: [{seq: 0, mac: C1, port: NVME, serial: null, state: 'reserved', name: 'LAB-03'}, {seq: 1, mac: C1, port: 1, serial: 'S1', state: 'writing', name: 'LAB-01'}]};
  const row = run(`JSON.stringify(plDiskOf(${JSON.stringify(pl)}, MACHINES[0], {disk: null, key: '${NVME}'}))`);
  assert.equal(JSON.parse(row).name, 'LAB-03', 'an empty NVMe drawer keeps the name saved for it');
});

test('the server proposal fills the tick of an NVMe/SAS drawer by its key, and a click on its tile toggles it', async () => {
  const {run} = setup();
  run("roomFormSet('image','img_1'); DEPLOY.form.target='3'; DEPLOY.form.sug=null;");
  run(`api = async () => ({ target_drives: 3, selected: [{mac: '${C1}', ports: [1], keys: ['${NVME}', '${SCSI}']}], machines: [], selected_count: 3, shortfall: 0, line: false, waves: 1 }); rsRender = () => {};`);
  await run('rsFetch()');
  assert.deepEqual(JSON.parse(run('JSON.stringify(Object.keys(DEPLOY.form.sel).sort())')), [`${C1}@1`, `${C1}@${NVME}`, `${C1}@${SCSI}`].sort());
  const tile = run(`rsTileHtml('${C1}', {state: 'selected', drawer: 2, port: null, key: '${NVME}'})`);
  assert.ok(tile.includes(encodeURIComponent(`${C1}@${NVME}`)) && !tile.includes('null'), tile);
});

test('the question about a cut cloner names an NVMe drawer by its connection, not "דיסק NaN"', () => {
  const {run} = setup();
  const q = {text_he: 'x', buttons_he: {}, answer: null, machines: [{mac: C1, name: 'm1', disks: [{serial: 'N1', was_port: NVME, port: SCSI}]}]};
  const html = run(`roomInterruptHtml({interrupt: ${JSON.stringify(q)}})`);
  assert.ok(html.includes('SAS 04:00.0:0:5') && html.includes('NVMe 03:00.0') && !html.includes('NaN'), html);
});
