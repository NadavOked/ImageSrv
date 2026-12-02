// #2234 (מוקאפ 02, נדב 01/12): "מצב רשת" בכרטיס המכונה — שבע בדיקות בסדר שבו הקשר נשבר ושורה אחת שאומרת איפה.
// הנתונים מה-hello (probe.nic + probe.netprobe.{cable,lldp,report}). שלושה מצבים לכל בדיקה (עיקרון 5): נמדד, null = "לא נבדק", {error}.
// UDP לא נבדק מעולם מהמכונה: תמיד "לא נבדק", גם כשכל השאר ירוק.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {consoleJs}=require('./console_src.cjs');
const root=path.join(path.resolve(__dirname,'..'),'server/static');

function setup() {
  const nodes=new Map();
  const node=(key)=>{
    if(!nodes.has(key)) nodes.set(key,{value:'',textContent:'',innerHTML:'',hidden:false,dataset:{},style:{},classList:{add(){},remove(){},toggle(){},contains:()=>false},
      setAttribute(){},removeAttribute(){},addEventListener(){},removeEventListener(){},querySelector:()=>null,querySelectorAll:()=>[],closest:()=>null,focus(){}});
    return nodes.get(key);
  };
  const doc={querySelector:()=>node('?'),querySelectorAll:()=>[],getElementById:(id)=>node('#'+id),
    createElement:()=>node('new'),documentElement:{setAttribute(){},getAttribute:()=>'rtl'},addEventListener(){},body:{appendChild(){}}};
  const ctx=vm.createContext({console,URLSearchParams,URL,Date,Set,Map,Number,Math,JSON,Promise,String,Array,Object,RegExp,Error,encodeURIComponent,decodeURIComponent,
    document:doc,window:{addEventListener(){},matchMedia:()=>({matches:false}),open(){}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({}),text:async()=>'{}'})});
  vm.runInContext(fs.readFileSync(path.join(root,'progress.js'),'utf8'),ctx); vm.runInContext(consoleJs(),ctx);
  const run=(code)=>vm.runInContext(code,ctx);
  run(`ME={username:"admin",role:"admin",server_name:"srv",version:"v0",capabilities:{}}; current="deploy"; renderCurrent=()=>{};`);
  return {run};
}

const GOOD={
  nic:[{name:'eth0',speed_mbps:1000,duplex:'full',stats:{rx_crc_errors:0,rx_dropped:0},ip_conflict:{duplicate:false}}],
  netprobe:{cable:{skipped:'link up'},lldp:{switch:'SW-48',port:'17'},
    report:{dhcp:{server_id:'10.55.0.31'},gateway:{addr:'10.55.0.1',reachable:true},dns:{servers:['10.55.0.2'],resolves:true},
      tcp:[{host:'srv',port:8443,ok:true,curl_rc:0},{host:'srv',port:8080,ok:true,curl_rc:0}]}},
};
const clone=(o)=>JSON.parse(JSON.stringify(o));
const rows=(run,p)=>Array.from(run(`netStateRows(${JSON.stringify(p)})`)).map(r=>({name:r.name,st:r.st,label:r.label,detail:r.detail}));

test('seven rows in the order the link can break, UDP always "לא נבדק"', () => {
  const {run}=setup();
  const r=rows(run,GOOD);
  assert.deepEqual(r.map(x=>x.name),["קישור","כבל וסוויץ'","כתובת","שער","DNS","שרת, TCP","שרת, UDP"]);
  assert.deepEqual(r.map(x=>x.st),['ok','ok','ok','ok','ok','ok','unk']);
  assert.equal(r[0].detail,'1Gb/s · 0 שגיאות CRC');
  assert.equal(r[1].detail,'LLDP: SW-48, פורט 17');
  assert.equal(r[2].detail,'DHCP · 10.55.0.31 · אין כפילות');
  assert.equal(r[5].detail,'פורטים 8443, 8080');
  assert.equal(r[6].label,'לא נבדק'); assert.equal(r[6].detail,'נבדק רק בזמן סבב');
});

test('DNS that does not answer: the line says where it broke and what is fine', () => {
  const {run}=setup();
  const p=clone(GOOD); p.netprobe.report.dns.resolves=false;
  const r=rows(run,p);
  assert.equal(r[4].st,'err'); assert.equal(r[4].label,'לא עונה');
  const html=run(`netStateVerdict(netStateRows(${JSON.stringify(p)}))`);
  assert.ok(html.includes('הקשר נשבר בשלב <b>DNS</b>.'),html);
  assert.ok(html.includes('תקינים: קישור, כבל וסוויץ\', כתובת, שער, שרת, TCP.') || html.includes('תקינים: קישור, כבל וסוויץ&#39;, כתובת, שער, שרת, TCP.'),html);
});

test('the first broken layer wins, in order', () => {
  const {run}=setup();
  const p=clone(GOOD); p.netprobe.report.gateway.reachable=false; p.netprobe.report.dns.resolves=false;
  assert.ok(run(`netStateVerdict(netStateRows(${JSON.stringify(p)}))`).includes('בשלב <b>שער</b>'));
});

test('a layer that was not read is "לא נבדק", never "תקין"; an error is "לא הצלחנו לבדוק"', () => {
  const {run}=setup();
  const p=clone(GOOD); p.netprobe.report=null;
  const r=rows(run,p);
  assert.deepEqual(r.slice(2,6).map(x=>x.st),['unk','unk','unk','unk']);
  assert.ok(r.slice(2,6).every(x=>x.label==='לא נבדק'));
  const q=clone(GOOD); q.netprobe.report.gateway={error:'ip route rc 2'};
  const g=rows(run,q)[3];
  assert.equal(g.st,'warn'); assert.ok(g.detail.includes('לא הצלחנו לבדוק: ip route rc 2'),g.detail);
  assert.ok(!run(`netStateVerdict(netStateRows(${JSON.stringify(q)}))`).includes('נשבר'),'an unreadable layer is not a broken one');
});

test('all green: "כל מה שנבדק תקין" and UDP named as not checked, not as fine', () => {
  const {run}=setup();
  const html=run(`netStateVerdict(netStateRows(${JSON.stringify(GOOD)}))`);
  assert.ok(html.includes('כל מה שנבדק תקין. לא נבדקו: שרת, UDP.'),html);
});

test('CRC errors and a duplicate IP are flagged; an open cable pair is red', () => {
  const {run}=setup();
  let p=clone(GOOD); p.nic[0].stats.rx_crc_errors=7;
  assert.equal(rows(run,p)[0].st,'warn');
  p=clone(GOOD); p.nic[0].ip_conflict={duplicate:true};
  assert.equal(rows(run,p)[2].st,'err');
  p=clone(GOOD); p.netprobe.cable={status:'open',pairs:[{pair:'B',code:'Open',length_m:12}]};
  assert.equal(rows(run,p)[1].st,'err');
});

test('the drawer section: no probe, a pending first sample, and the grid', () => {
  const {run}=setup();
  assert.ok(run(`machineNetStateHtml({probe:null})`).includes('מעולם לא דיווחה'));
  assert.ok(run(`machineNetStateHtml({probe:{netprobe:{pending:true}}})`).includes('עוד רצה'));
  const html=run(`machineNetStateHtml({probe:${JSON.stringify(GOOD)}})`);
  assert.ok(html.includes('<span class="pill ok">תקין</span>') && html.includes('<span class="pill unk">לא נבדק</span>'),html);
});
