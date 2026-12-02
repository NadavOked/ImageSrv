// #2974 (על בסיס הפאנל של #1505) — פאנל "פירוט קליטה" בקונסולה: מחיצות, קצב, שלב, דחיסה, זמן שעבר ושנותר.
// עיקרון 5: מה שלא נמדד נאמר במילים ("עוד לא נמדד", "לא נמדד") ולא נראה כאפס. בלי דפדפן:
// progress.js + console.js + capture_detail.js ב-vm מול DOM מזערי.
const {consoleFiles} = require('./console_src.cjs');
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../server/static');
const GB=1024**3, MAC='c8:d9:d2:0b:fe:32';

function setup() {
  const nodes=new Map();
  function node(key) {
    if(!nodes.has(key)) nodes.set(key,{value:'',innerHTML:'',textContent:'',hidden:false,dataset:{},style:{removeProperty(){}},
      classList:{add(){},remove(){},toggle(){},contains(){return false}},addEventListener(){},removeEventListener(){},
      querySelector(){return null;},querySelectorAll(){return [];},setAttribute(){},removeAttribute(){},getAttribute(){return null;},focus(){}});
    return nodes.get(key);
  }
  const ctx=vm.createContext({console,URLSearchParams,URL,Date,Set,Map,Number,Math,JSON,Promise,String,Array,Object,encodeURIComponent,decodeURIComponent,
    document:{hidden:false,querySelector:node,querySelectorAll:()=>[],getElementById:id=>node('#'+id),
      createElement:()=>{let text='';return {set textContent(v){text=String(v)},get innerHTML(){return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')}}},
      documentElement:{setAttribute(){}},addEventListener(){},removeEventListener(){}},
    window:{addEventListener(){},matchMedia:()=>({matches:false}),open(){}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({})})});
  for(const f of ['progress.js',...consoleFiles(),'net.js','capture_detail.js']) vm.runInContext(fs.readFileSync(path.join(root,f),'utf8'),ctx);
  const run=s=>vm.runInContext(s,ctx);
  run('ME={username:"admin",role:"admin",server_name:"srv",idle_seconds:600,version:"v0.74.2",capabilities:{}}; globalThis.toasts=[]; toast=(m)=>{ toasts.push(m); }; globalThis.drawers=[]; openDrawer=(t,b)=>{ drawers.push(t+"|"+b); };');
  run(`MACHINES=[{mac:"${MAC}",suffix:"בנייה 1",group_id:"grp_BUILD",disks:[]}]; GROUPS=[{id:"grp_BUILD",label:"מחשבי בנייה",role:"build"}]; NET=[]; DISK_FAILURES=[]; SHRINK_RECORDS=[]; MONITOR_ROWS=[]; CAPTURE_TASKS_READ=true;`);
  return {run,node};
}
const part=(index,state,used,over={})=>({index,role:'windows',fs:'ntfs',state,size_bytes:used==null?200*GB:used*2,used_bytes:used,done_bytes:state==='done'?used:0,...over});
function detail(over={}) {
  return {partitions:[part(1,'done',90*1024**2,{role:'esp',fs:'vfat',size_bytes:100*1024**2}),
    part(3,'reading',100*GB,{done_bytes:40*GB}),part(4,'waiting',20*GB,{role:'data'})],
    compression:'zstd-3',read_bytes:40*GB+90*1024**2,total_used_bytes:120*GB+90*1024**2,rate_bps:90*1024**2,eta_s:900,elapsed_s:1500,...over};
}
function task(over={}) {
  return {id:'tsk_1',type:'capture',name:'Office 2025',machine:'בנייה 1',mac:MAC,disk:'sda',state:'running',bytes_written:18*GB,bytes_total:null,
    source_progress:{partition:3,blocks_read:400,blocks_total:1000},stage:'stream',stage_started_at:'2026-10-16T10:00:00Z',
    created_at:'2026-10-16T09:50:00Z',updated_at:'2026-10-16T10:25:00Z',created_by:'admin',capture_detail:detail(),...over};
}
const html=(t)=>{const s=setup(); return s.run(`captureDetailHtml(${JSON.stringify(t)})`);};


test('#2974: while the partition map is read the card says so — no percent, no bare dash, no "total unknown"',()=>{
  const h=html(task({bytes_written:0,source_progress:null,capture_detail:detail({phase:'map',estimate:true,pct:null,read_bytes:null,
    rate_bps:null,eta_s:null,elapsed_s:38,partition_seq:2,partitions_total:3})}));
  assert.match(h,/קורא את מפת המחיצה…/); assert.match(h,/יופיע עם הבית הראשון/); assert.match(h,/יוצג אחרי קריאת המפה/);
  assert.doesNotMatch(h,/הסך לא ידוע/); assert.doesNotMatch(h,/0%/);
});

test('#2974: the percent and the time left are marked as an estimate, and the current partition is named',()=>{
  const h=html(task({capture_detail:detail({estimate:true,pct:33,phase:'read',partition_seq:2,partitions_total:3})}));
  assert.match(h,/33% · משוער/); assert.match(h,/הסך משוער/); assert.match(h,/כ-15 דק&#39; · משוער/);
  assert.match(h,/מחיצה 2 מתוך 3/); assert.match(h,/נוכחית/);
});

test('#2974: the finish clock is shown only when the server clock was proven',()=>{
  const d=detail({estimate:true,pct:33,phase:'read',partition_seq:2,partitions_total:3});
  assert.doesNotMatch(html(task({capture_detail:d})),/יסתיים ב-/,'no proof of the clock: a duration only');
  assert.match(html(task({capture_detail:d,forecast:{seconds:900,clock:true}})),/יסתיים ב-/);
});

test('#2974: the images list row shows the capture-wide estimated percent, not the single partition\'s',()=>{
  const s=setup();
  const t=task({capture_detail:detail({estimate:true,pct:33,phase:'read',partition_seq:2,partitions_total:3})});
  const v=JSON.parse(s.run(`JSON.stringify(Progress.view(${JSON.stringify(t)}))`));
  assert.equal(v.percent,33); assert.match(v.label,/33% · משוער · מחיצה 2 מתוך 3/);
  const m=task({bytes_written:0,source_progress:null,capture_detail:detail({estimate:true,phase:'map',read_bytes:null,pct:null})});
  assert.match(JSON.parse(s.run(`JSON.stringify(Progress.view(${JSON.stringify(m)}))`)).label,/קורא את מפת המחיצה…/);
  assert.match(s.run(`captureProgressCell(${JSON.stringify(m)})`),/קורא את מפת המחיצה…/);
  const old=task({capture_detail:null});
  assert.match(JSON.parse(s.run(`JSON.stringify(Progress.view(${JSON.stringify(old)}))`)).label,/^40% · מחיצה 3 מתוך|^40%/);
});

// #2974: "נוכחית" הרחיבה את עמודת התפקיד, טבלת המחיצות (432px במגירה של 480) גלשה שמאלה והאחוז נחתך ("100%" נראה "0%").
// הסכום הקבוע של העמודות חייב להישאר בתוך הרוחב: פס ואחוז צרים בלי רוחב קבוע של 42px, ועמודת התפקיד רשאית לשבור שורה.
test('#2974: the partition table in the drawer fits: narrow bar+pct, wrapping role column, long map text under the bar',()=>{
  const css=fs.readFileSync(path.join(root,'console.css'),'utf8');
  const rule=sel=>{const m=css.split('\n').map(l=>l.trim()).find(l=>l.startsWith(sel+'{')); assert.ok(m,'missing rule '+sel); return m;};
  const px=(r,prop)=>{const m=r.match(new RegExp(prop+':(\d+)px')); return m?+m[1]:null;};
  assert.ok(px(rule('.page.cap-detail .dg .bar'),'min-width')<=48,'bar min-width must stay <= 48px');
  const row=rule('.page.cap-detail .dg .bar-row');
  assert.ok((px(row,'min-width')||0)<=48,'bar-row must not force 80px'); assert.match(row,/flex-wrap:wrap/);
  const pct=rule('.page.cap-detail .dg .bar-row .pct'); assert.match(pct,/width:auto/); assert.ok(px(pct,'min-width')<=36);
  assert.match(rule('.page.cap-detail .dg td:nth-child(2)'),/white-space:normal/);
});
