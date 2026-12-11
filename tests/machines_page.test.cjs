// ‏#954 גל 3: דף המחשבים. הטבלה — לפי console-full.html P.machines (נדב 18/10: שטוחה, לא מקובצת);
// המגירה והכיתה — לפי docs/design/console-redesign (machine-drawer.md, class.md). סינון, בחירה→פס פעולות, מגירת מחשב, הכיתה
// כאובייקט, לשוניות "נראו ברשת"/"דיסקים אדומים". בלי דפדפן: console.js + net.js
// רצים ב-vm מול DOM מזערי ו-fetch מזויף, והפלט נבדק כטקסט.
// עיקרון 5: disks null/[]/רשימה הם שלושה מצבים; "לא נקרא" ≠ ריק; "לא נבדק" לא ירוק.
const {consoleFiles} = require('./console_src.cjs');
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../server/static');
const today=new Date().toISOString().slice(0,10);
const minutesAgo=(n)=>new Date(Date.now()-n*60000).toISOString();

function setup() {
  const nodes=new Map(), requests=[], opened=[];
  function node(key) {
    if(!nodes.has(key)) nodes.set(key,{value:'',innerHTML:'',textContent:'',hidden:false,dataset:{},style:{removeProperty(){}},
      classList:{add(){},remove(){},toggle(){}},addEventListener(){},removeEventListener(){},
      querySelector(){return null;},querySelectorAll(){return [];},insertAdjacentHTML(_p,html){this.innerHTML+=html;},setAttribute(){},removeAttribute(){},focus(){}});
    return nodes.get(key);
  }
  const fixtures={
    '/groups':[
      {id:'grp_BUILD',label:'מחשבי בנייה',role:'build',sort:1,machines:2},
      {id:'grp_CLONERS',label:'מחשבי שיכפול',role:'cloner',sort:2,machines:2},
      {id:'grp_LAB303',label:'כיתה 303 — סייבר',role:'classroom',sort:3,machines:3},
      {id:'grp_LAB305',label:'כיתה 305 — משרד',role:'classroom',sort:4,machines:1}],
    '/machines':[
      {mac:'c8:d9:d2:0b:fe:32',suffix:'בנייה 1',group_id:'grp_BUILD',note:null,drawer_count:null,prompt:'menu',disks:[{dev:'sda',size_bytes:256060514304,model:'870 EVO',serial:'S5Y30',port:1,smart:'ok'}],disks_reported_at:minutesAgo(180),
        inventory:{dmi:{sys_vendor:'LENOVO',product_name:'10SQS0AK00',product_version:'ThinkCentre M720q',board_name:'3132'},pci:['8086:15bc:020000','8086:a352:010601'],tpm:{present:true,version:'2.0'}},inventory_seen_at:minutesAgo(180)},
      {mac:'c8:d9:d2:0b:fe:34',suffix:'בנייה 3',group_id:'grp_BUILD',note:null,drawer_count:null,prompt:null,disks:null,disks_reported_at:null,inventory:null,inventory_seen_at:null},
      {mac:'a0:48:1c:8a:18:40',suffix:'מחשב 1',group_id:'grp_CLONERS',note:null,drawer_count:2,prompt:null,disks:[],disks_reported_at:minutesAgo(9),inventory:null,inventory_seen_at:null},
      {mac:'78:ac:c0:9b:11:c2',suffix:'מחשב 2',group_id:'grp_CLONERS',note:'ליד הדלת',drawer_count:3,prompt:null,disks_reported_at:minutesAgo(9),inventory:{dmi:{sys_vendor:'LENOVO',product_name:'M720q'},pci:[],tpm:null},inventory_seen_at:minutesAgo(9),
        disks:[{dev:'sda',size_bytes:256060514304,model:'870 EVO',serial:'S5Y30',port:1,smart:'ok'},{dev:'sdb',size_bytes:256060514304,model:'870 EVO',serial:'S5Y31',port:2},{dev:'sdc',size_bytes:256060514304,model:'870 EVO',serial:'S5Y2NX0R12345',port:3,smart:'ok'}]},
      {mac:'b4:2e:99:07:1a:c1',suffix:'01',group_id:'grp_LAB303',note:null,drawer_count:null,prompt:null,disks:[{dev:'sda',size_bytes:256060514304,model:'870 EVO',serial:'L1'}],disks_reported_at:minutesAgo(1),inventory:null,inventory_seen_at:null},
      {mac:'b4:2e:99:07:1a:c2',suffix:'02',group_id:'grp_LAB303',note:null,drawer_count:null,prompt:null,disks:[{dev:'sda',size_bytes:256060514304,model:'870 EVO',serial:'L2'}],disks_reported_at:minutesAgo(1),inventory:null,inventory_seen_at:null},
      {mac:'b4:2e:99:07:1a:c3',suffix:'03',group_id:'grp_LAB303',note:null,drawer_count:null,prompt:null,disks:null,disks_reported_at:null,inventory:null,inventory_seen_at:null},
      {mac:'b4:2e:99:07:1b:c1',suffix:'INS',group_id:'grp_LAB305',note:null,drawer_count:null,prompt:null,disks:null,disks_reported_at:null,inventory:null,inventory_seen_at:null}],
    '/net':[
      {mac:'c8:d9:d2:0b:fe:32',ip:'10.44.12.20',description:'',first_seen:'2026-09-01T08:00:00Z',last_seen:minutesAgo(180),registered:true,name:'בנייה 1',group_id:'grp_BUILD',group_label:'מחשבי בנייה',role:'build',boot:{step:'agent-hello',label:'לפני ה-hello הראשון',index:9,total:9,seconds:10800,next_step:null,next_label:'hello לשרת',stalled:false}},
      {mac:'a0:48:1c:8a:18:40',ip:'10.44.12.118',description:'',first_seen:'2026-09-01T08:00:00Z',last_seen:minutesAgo(9),registered:true,name:'מחשב 1',group_id:'grp_CLONERS',group_label:'מחשבי שיכפול',role:'cloner',boot:null},
      {mac:'78:ac:c0:9b:11:c2',ip:'10.44.12.59',description:'',first_seen:'2026-09-01T08:00:00Z',last_seen:minutesAgo(9),registered:true,name:'מחשב 2',group_id:'grp_CLONERS',group_label:'מחשבי שיכפול',role:'cloner',boot:{step:'entry',label:'GRUB נכנס לערך ImageSrv',index:2,total:9,seconds:540,next_step:'http-ok',next_label:'מודול ה-HTTP נטען',stalled:true}},
      {mac:'b4:2e:99:07:1a:c1',ip:'10.44.12.101',description:'',first_seen:'2026-09-01T08:00:00Z',last_seen:minutesAgo(1),registered:true,name:'01',group_id:'grp_LAB303',group_label:'כיתה 303 — סייבר',role:'classroom',boot:null},
      {mac:'b4:2e:99:07:1a:c2',ip:'10.44.12.102',description:'',first_seen:'2026-09-01T08:00:00Z',last_seen:minutesAgo(1),registered:true,name:'02',group_id:'grp_LAB303',group_label:'כיתה 303 — סייבר',role:'classroom',boot:null},
      {mac:'de:ad:be:ef:00:01',ip:'10.44.12.187',description:'מדפסת?',first_seen:today+'T07:00:00Z',last_seen:minutesAgo(30),registered:false,name:null,group_id:null,group_label:null,role:null,boot:{step:'menu',label:'תפריט האתחול נמסר',index:1,total:9,seconds:1800,next_step:'entry',next_label:'GRUB נכנס לערך ImageSrv',stalled:true}}],
    '/disk-failures':[{id:7,session_id:'r15',mac:'78:ac:c0:9b:11:c2',dev:'sdc',serial:'S5Y2NX0R12345',port:3,disk_number:3,ata_port:'ata3',at:'2026-09-15T10:00:00Z',cause:'write_error',error:'ATA timeout',ata_log:['ata3.00: exception Emask','ata3: hard resetting link','ata3.00: failed command: WRITE FPDMA QUEUED']}],
    '/shrink-records':[],
    '/monitor/machines':[
      {mac:'c8:d9:d2:0b:fe:32',name:'בנייה 1',role:'build',ip:'10.44.12.20',online:false,prompt:'menu'},
      {mac:'c8:d9:d2:0b:fe:34',name:'בנייה 3',role:'build',ip:null,online:false,prompt:null},
      {mac:'a0:48:1c:8a:18:40',name:'מחשב 1',role:'cloner',ip:'10.44.12.118',online:true,prompt:null},
      {mac:'78:ac:c0:9b:11:c2',name:'מחשב 2',role:'cloner',ip:'10.44.12.59',online:true,prompt:null}],
    '/overview':{images:4,machines:8,storage:null,pulls:[],room:null,
      session:{id:'s1',state:'open',kind:'multicast',roster:null,group_id:'grp_LAB303',group_label:'כיתה 303 — סייבר',group_role:'classroom',image_id:'img_7f3a91',image_name:'Office 2024 — סטנדרט',prefix:'LAB303',expected_clients:3,single:false,joined:2,stuck:{},starts_in_seconds:0,
        members:[{mac:'b4:2e:99:07:1a:c1',name:'01',hostname:'LAB303-01',state:'waiting',done:false,bytes_written:0,bytes_total:null,error:null,disks:[]},
                 {mac:'b4:2e:99:07:1a:c2',name:'02',hostname:'LAB303-02',state:'waiting',done:false,bytes_written:0,bytes_total:null,error:null,disks:[]}]}},
    '/journal':[{ts:'2026-09-15T10:00:00Z',user:'סוכן',event:'disk_failure',label:'דיסק נכשל בכתיבה',text:'מחשב 2 — דיסק 3 (S5Y2NX0R12345)',severity:'err'},
                {ts:'2026-09-12T09:00:00Z',user:'nadav',event:'machine_add',label:'מכונה נוספה',text:'מחשב 2',severity:'info'}],
    '/machines/import':{preview:[{raw:'b4:2e:99:07:1a:c4 04',mac:'b4:2e:99:07:1a:c4',suffix:'04',error:null},{raw:'zz 05',mac:null,suffix:null,error:'MAC לא תקין'}],saved:1,rejected:[],network:{applied:true}},
    '/room/wake':{sent:2,failed:0,reasons:[]},
  };
  const ctx=vm.createContext({console,URLSearchParams,URL,Date,Set,Map,Number,Math,JSON,Promise,String,Array,encodeURIComponent,decodeURIComponent,
    document:{hidden:false,querySelector:node,querySelectorAll:()=>[],getElementById:id=>node('#'+id),
      createElement:()=>{let text='';return {set textContent(v){text=String(v)},get innerHTML(){return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')}}},
      documentElement:{setAttribute(){}},addEventListener(){},removeEventListener(){}},
    window:{addEventListener(){},matchMedia:()=>({matches:false}),open(...a){opened.push(a);}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async(url,options={})=>{
      const key=url.replace('/api/console','').split('?')[0]; requests.push({url,options});
      if(fixtures[key] instanceof Error) throw fixtures[key];
      if(fixtures[key]===403) return {status:403,ok:false,json:async()=>({detail:'admin only'})};
      return {status:200,ok:true,headers:{get:()=>null},json:async()=>fixtures[key] ?? {ok:true}};
    }});
  for(const f of ['progress.js',...consoleFiles(),'net.js']) vm.runInContext(fs.readFileSync(path.join(root,f),'utf8'),ctx);
  const run=s=>vm.runInContext(s,ctx);
  run('ME={username:"admin",role:"admin",server_name:"srv",version:"v0.31.1",capabilities:{classrooms:true}}; current="machines"; sheet = o => { globalThis.formOptions=o; }; confirmSheet=(t,s,l,fn)=>{ globalThis.confirmFn=fn; }; selectPageById=(id)=>{ globalThis.selected=id; current=id; };');
  for(const [name,key] of [['OVERVIEW','/overview'],['MACHINES','/machines'],['GROUPS','/groups'],['DISK_FAILURES','/disk-failures'],['SHRINK_RECORDS','/shrink-records'],['NET','/net'],['MONITOR_ROWS','/monitor/machines']]) run(name+'='+JSON.stringify(fixtures[key]));
  return {run,node,requests,fixtures,ctx,opened};
}
function balanced(html) {
  const stack=[]; const voids=new Set(['input','br','hr','img','meta','link','source','wbr','path','rect','circle']);
  for(const m of html.matchAll(/<\/?([a-z][\w-]*)\b[^>]*>/gi)) {
    const tag=m[1].toLowerCase();
    if(m[0].endsWith('/>') || voids.has(tag)) continue;
    if(m[0].startsWith('</')) assert.equal(stack.pop(),tag,'Unbalanced '+m[0]); else stack.push(tag);
  }
  assert.deepEqual(stack,[],'Unclosed tags');
}
const between=(html,a,b)=>html.slice(html.indexOf(a),b?html.indexOf(b,html.indexOf(a)):undefined);

// ‏נדב 18/10: "גם מחשבים לא לפי המוקאפ" — הדף נבנה מחדש אחד-לאחד לפי docs/design/apple-mockups/console-full.html
// (P.machines): כותרת "N רשומים · N מחוברים · N דיסק אדום", שלוש לשוניות עם מונה, "+ מחשב" / "התקן ידנית" / "רענן",
// וטבלה **שטוחה**: ☐ · שם · תפקיד · קבוצה · כתובת · דיסקים · מצב · ⋯. כל מספר ותגית מה-API.
test('console-full.html P.machines: header counts from the API, three tabs with counts, the mockup actions, one flat table with the mockup columns', () => {
  const {run}=setup(); const html=run('machines(0)'); balanced(html);
  assert.match(html,/class="page"/); assert.match(html,/obj-name">מחשבים</);
  // ‏8 רשומים; מחוברים = online ב-/monitor/machines (שני המשכפלים); דיסק אדום = /disk-failures (אחד)
  assert.match(html,/obj-sub" title="8 רשומים · 2 מחוברים · 1 דיסק אדום">8 רשומים · 2 מחוברים · 1 דיסק אדום</);
  assert.doesNotMatch(html,/obj-name">מחשבים<span class="pill/,'the mockup header has no pills');
  for(const [t,n] of [['כל המחשבים','8'],['נראו ברשת','1'],['דיסקים אדומים','1']]) assert.match(html,new RegExp('role="tab"[^>]*>'+t+'<small>'+n+'</small><'));
  const acts=between(html,'class="obj-actions"','</div>');
  assert.deepEqual([...acts.matchAll(/<button class="btn( primary)?" onclick="([^"(]+)/g)].map(m=>m[2]),['openAddMachine','addGroupSheet','netDeviceAdd','refreshPage'],'+ מחשב (primary), + כיתה (classrooms on), התקן ידנית, רענון');
  assert.match(acts,/netDeviceAdd\(\)">התקן ידנית</); assert.doesNotMatch(acts,/ייבוא בהדבקה|ייצוא CSV/,'paste import lives inside "+ מחשב"; not in the mockup header');
  assert.match(html,/card-h"><span>כל המחשבים<\/span><\/div>/,'card title without a subtitle');
  assert.match(html,/placeholder="חיפוש מחשב"/); assert.match(html,/<select aria-label="תפקיד"[^>]*><option value="" selected>כל התפקידים<\/option><option value="build">בנייה<\/option><option value="cloner">שיכפול<\/option>/);
  assert.doesNotMatch(html,/aria-label="קבוצה"|aria-label="מצב"|id="mch-count"/,'the mockup bar is search + role only');
  assert.equal((html.match(/<table class="dg kebab-col"/g)||[]).length,1);
  assert.equal((html.match(/<tr class="group"/g)||[]).length,0,'flat, not grouped');
  const head=between(html,'<thead>','</thead>');
  assert.deepEqual([...head.matchAll(/<th(?:\s[^>]*)?>(.*?)<\/th>/g)].map(m=>m[1].replace(/<[^>]+>/g,'')),['בחירה','שם','תפקיד','קבוצה','כתובת','נפח','באתחול הבא','מצב','פעולות']);
  assert.deepEqual([...html.matchAll(/<tr data-mac="([^"]+)"/g)].map(m=>m[1]),
    ['c8:d9:d2:0b:fe:32','c8:d9:d2:0b:fe:34','a0:48:1c:8a:18:40','78:ac:c0:9b:11:c2','b4:2e:99:07:1a:c1','b4:2e:99:07:1a:c2','b4:2e:99:07:1a:c3','b4:2e:99:07:1b:c1'],'build → cloners → each class in group order, by name inside each');
  const b1=between(html,'data-mac="c8:d9:d2:0b:fe:32"','data-mac="c8:d9:d2:0b:fe:34"');
  assert.match(b1,/class="clk" onclick="mchRowClick\(event,'c8%3Ad9%3Ad2%3A0b%3Afe%3A32'\)"/,'the row opens the machine');
  assert.match(b1,/openMachineDetail\('c8%3Ad9%3Ad2%3A0b%3Afe%3A32'\)">בנייה 1<\/a><\/td><td>בנייה<\/td><td class="c-opt c-opt-lg">מחשבי בנייה<\/td><td class="c-opt"><bdi dir="ltr">10.44.12.20<\/bdi><\/td><td><bdi dir="ltr">256GB<\/bdi><\/td>/,'#1375: capacity, not the count');
  assert.doesNotMatch(b1,/c8:d9:d2:0b:fe:32<\/span>|<span class="sub">/,'no MAC column and no model sub-line');
  assert.match(b1,/pill warn">ממתין למפעיל</,'prompt beats everything');
  const menu=JSON.parse(b1.match(/data-menu="([^"]*)"/)[1].replaceAll('&quot;','"').replaceAll('&#39;',"'"));
  assert.ok(menu.map(i=>i[0]).includes('פרטים')&&menu.at(-1)[2]==='danger'&&/removeMachine/.test(menu.at(-1)[1]),'one ⋯ menu per row; removal last, in danger');
  const c1=between(html,'data-mac="a0:48:1c:8a:18:40"','data-mac="78:ac:c0:9b:11:c2"');
  assert.match(c1,/<td>שיכפול<\/td>/); assert.match(c1,/pill ok">מחובר</);
  const c2=between(html,'data-mac="78:ac:c0:9b:11:c2"','data-mac="b4:2e:99:07:1a:c1"');
  assert.match(c2,/<td><bdi dir="ltr">3 × 256GB<\/bdi><\/td>/,'#1375: capacity, identical drives grouped'); assert.doesNotMatch(c2,/<td>3<\/td>/); assert.match(c2,/pill warn">נכשל בשיכפול הקודם</,'#1580: a write failure is orange'); assert.doesNotMatch(c2,/sd[abc]/);
  const l1=between(html,'data-mac="b4:2e:99:07:1a:c1"','data-mac="b4:2e:99:07:1a:c2"');
  assert.match(l1,/<td>כיתה<\/td><td class="c-opt c-opt-lg">כיתה 303 — סייבר<\/td>/); assert.match(l1,/pill info">בסבב · ממתין להתחלה</);
});

test('red is red only on evidence: SMART fail or a read-only disk → "דיסק אדום"; the three disk states stay three; offline is grey; unread is never zero', () => {
  const {run}=setup();
  run("MACHINES.find(m=>m.mac==='78:ac:c0:9b:11:c2').disks[1].smart='fail'");
  let html=run('machines(0)');
  assert.match(between(html,'data-mac="78:ac:c0:9b:11:c2"','data-mac="b4:2e:99:07:1a:c1"'),/pill err">דיסק אדום</);
  assert.match(html,/2 דיסקים אדומים/,'a SMART-failed disk with no write failure is a red disk too');
  assert.match(html,/role="tab"[^>]*>דיסקים אדומים<small>2<\/small>/);
  run("MACHINES.find(m=>m.mac==='78:ac:c0:9b:11:c2').disks[1].smart=undefined; DISK_FAILURES[0].cause='readonly'");
  assert.match(between(run('machines(0)'),'data-mac="78:ac:c0:9b:11:c2"','data-mac="b4:2e:99:07:1a:c1"'),/pill err">דיסק אדום</,'#1742: read-only is red');
  run("DISK_FAILURES[0].cause='cable'");
  html=run('machines(0)');
  // #4057 (Nadav 12/11, 23/11): a cable record belongs to the slot -- it is not a red disk, in the header, the tab or the row
  assert.doesNotMatch(html,/דיסק אדום|דיסקים אדומים<small>[1-9]/,'a cable record is never counted as a red disk');
  assert.match(html,/obj-sub" title="8 רשומים · 2 מחוברים">/);
  const b3=between(html,'data-mac="c8:d9:d2:0b:fe:34"','data-mac="a0:48:1c:8a:18:40"');
  assert.match(b3,/muted">לא דיווח</); assert.match(b3,/pill ">לא נראה</); assert.doesNotMatch(b3.split('</tr>')[0],/pill ok/,'never seen is grey');
  assert.match(between(html,'data-mac="a0:48:1c:8a:18:40"','data-mac="78:ac:c0:9b:11:c2"'),/st warn">דיווח 0 דיסקים</,'zero disks is a finding, not "no data"');
  run('MONITOR_ROWS=null'); html=run('machines(0)');
  assert.match(between(html,'data-mac="c8:d9:d2:0b:fe:34"','data-mac="a0:48:1c:8a:18:40"'),/pill ">לא נקרא</,'monitor unread ≠ offline');
  assert.doesNotMatch(html,/מחוברים/,'no connected count without /monitor/machines');
  run('NET=null'); html=run('machines(0)');
  assert.match(html,/role="tab"[^>]*>נראו ברשת<\/button>/,'no counter when /net was not read');
  assert.match(between(html,'data-mac="b4:2e:99:07:1b:c1"'),/<td class="c-opt"><span class="muted">—<\/span><\/td>/,'no address without /net');
  run('DISK_FAILURES=null'); html=run('machines(0)');
  assert.doesNotMatch(html,/דיסק אדום|דיסקים אדומים<small>/,'failures unread: no red count at all (not 0)');
  run('DISK_FAILURES=[]'); assert.match(run('machines(0)'),/obj-sub" title="8 רשומים">/,'zero red disks: nothing to say');
});

test('the filter bar narrows the table in place: search by name/MAC/IP, role select', () => {
  const {run,node}=setup(); run('machines(0)');
  run("mchFilter('q','10.44.12.59')"); assert.deepEqual([...node('#mch-table').innerHTML.matchAll(/data-mac="([^"]+)"/g)].map(m=>m[1]),['78:ac:c0:9b:11:c2'],'search by IP via /net');
  run("mchFilter('q','fe:34')"); assert.deepEqual([...node('#mch-table').innerHTML.matchAll(/data-mac="([^"]+)"/g)].map(m=>m[1]),['c8:d9:d2:0b:fe:34'],'by MAC (not a column, still searchable)');
  run("mchFilter('q',''); mchFilter('role','classroom')"); assert.equal((node('#mch-table').innerHTML.match(/<tr data-mac=/g)||[]).length,4);
  run("mchFilter('role','build')"); assert.equal((node('#mch-table').innerHTML.match(/<tr data-mac=/g)||[]).length,2);
  run("mchFilter('q','nothing-here')"); assert.match(node('#mch-table').innerHTML,/אין מחשבים שתואמים לסינון/);
  run("mchFilter('q',''); mchFilter('role','')"); assert.equal((node('#mch-table').innerHTML.match(/<tr data-mac=/g)||[]).length,8);
});

test('selection → "העבר לקבוצה…" / "הסר מהרישום…" at the end of the filter bar; move PUTs group_id per machine; removal is one confirm sheet (#1270)', async () => {
  const {run,node,requests}=setup(); run('loadMachines=async()=>{}');
  assert.match(run('machines(0)'),/<span class="bulk" id="mch-bulk"><\/span>/);
  run("toggleMchSel('78%3Aac%3Ac0%3A9b%3A11%3Ac2',true); toggleMchSel('a0:48:1c:8a:18:40',true)");
  const bulk=node('#mch-bulk').innerHTML;
  assert.match(bulk,/נבחרו 2/); assert.match(bulk,/bulkMoveMachines\(\)">העבר לקבוצה…/); assert.match(bulk,/bulkRemoveMachines\(\)">הסר מהרישום…/);
  assert.equal((node('#mch-table').innerHTML.match(/<tr data-mac="[^"]*" class="clk sel"/g)||[]).length,2);
  run('bulkMoveMachines()'); assert.equal(run('formOptions.fields[0].type'),'select');
  await run('formOptions.onSubmit({group_id:"grp_BUILD"})');
  const puts=requests.filter(r=>r.options.method==='PUT');
  assert.deepEqual(puts.map(r=>[r.url,JSON.parse(r.options.body).group_id]).sort(),[['/api/console/machines/78%3Aac%3Ac0%3A9b%3A11%3Ac2','grp_BUILD'],['/api/console/machines/a0%3A48%3A1c%3A8a%3A18%3A40','grp_BUILD']]);
  assert.equal(run('MCH.sel.size'),0);
  run("toggleMchSel('78:ac:c0:9b:11:c2',true); toggleMchSel('b4:2e:99:07:1a:c3',true); bulkRemoveMachines()");
  assert.equal(run('formOptions.fields'),undefined,'#1270: no typed fields'); assert.equal(run('formOptions.danger'),true);
  assert.match(run('formOptions.note'),/מחשב 2/); assert.match(run('formOptions.note'),/03/);
  assert.ok(!requests.some(r=>r.options.method==='DELETE'),'nothing deleted before the sheet is confirmed');
  await run('formOptions.onSubmit({})');
  assert.deepEqual(requests.filter(r=>r.options.method==='DELETE').map(r=>r.url),['/api/console/machines/78%3Aac%3Ac0%3A9b%3A11%3Ac2','/api/console/machines/b4%3A2e%3A99%3A07%3A1a%3Ac3']);
  run("toggleMchSel('78:ac:c0:9b:11:c2',false); toggleMchSel('b4:2e:99:07:1a:c3',false)"); assert.equal(node('#mch-bulk').innerHTML,'');
  // ‏לחיצה על השורה פותחת את המחשב; תיבת הסימון וה-⋯ לא
  run("globalThis.opened=[]; openMachineDetail=(m)=>opened.push(m)");
  run("mchRowClick({target:{closest:()=>null}},'78%3Aac%3Ac0%3A9b%3A11%3Ac2')"); run("mchRowClick({target:{closest:()=>({})}},'x')");
  assert.equal(run('JSON.stringify(opened)'),JSON.stringify(['78%3Aac%3Ac0%3A9b%3A11%3Ac2']));
});

test('the machine drawer: header line, actions (monitor, WoL for the room, "requires API" for reboot/MAC), red-disk note with clear + kernel lines, disks by slot, hardware, journal history', async () => {
  const {run,node,requests}=setup();
  run("openMachineDetail('78%3Aac%3Ac0%3A9b%3A11%3Ac2')");
  assert.equal(node('#drawerTitle').textContent,'מחשב 2');
  let html=node('#drawerBody').innerHTML; balanced(html);
  // ‏#1300 (console-full.html W.machDrawer): משנה קצרה (תפקיד · IP · MAC) ותגיות — מצב, דיסקים, אדום
  assert.match(html,/class="page drw"/); assert.match(html,/<div class="obj-sub">מחשב שיכפול · <span class="mono">10.44.12.59<\/span> · <span class="mono">78:ac:c0:9b:11:c2<\/span><span class="n-meta"><span class="n-chip ">מחובר<\/span><span class="n-chip n">3 דיסקים<\/span><span class="n-chip w">דיסק נכשל בשיכפול הקודם<\/span><\/span><\/div>/);
  // הפרטים מקובצים (לא רשימה אחת): מצב עכשיו · זיהוי ורשת · מערכת וחומרה · בריאות המכונה
  for(const g of ['זיהוי ורשת','מערכת וחומרה','בריאות המכונה']) assert.match(html,new RegExp('<div class="mgrp"><div class="grp">'+g));
  assert.match(html,/<span class="k">קבוצה<\/span><span class="v">מחשבי שיכפול <a[^>]*moveMachineSheet\(/); assert.match(html,/<span class="k">נראה לאחרונה<\/span><span class="v">לפני 9 דק&#39;/);
  assert.match(html,/class="btn primary" (onclick="monitorMachine\('78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)"|disabled title="[^"]+")>פתח במוניטור</,'#1300 (Nadav 12/10): the primary opens the machine viewer, or says why it cannot');
  assert.match(html,/<div class="grp-acts"><button class="btn sm" onclick="wakeMachine\('78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)">WoL</,'#984: per-machine WoL in the cloner drawer, next to its state'); assert.doesNotMatch(html,/wakeRoom/);
  assert.match(html,/renameMachine\(/); assert.match(html,/rebootMachine\('78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)">אתחל מרחוק</,'#977 §4'); assert.match(html,/editMachineMac\('78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)">ערוך</,'#977 §5 — next to the MAC');
  assert.doesNotMatch(html,/בקרוב/,'#977: nothing in the drawer is "soon" any more');
  assert.match(html,/<div class="grp">קושחה וחיבורים/,'#2080 (mockup 06): "קושחה וחיבורים" above "מערכת וחומרה", in place of the old firmware row'); assert.doesNotMatch(html,/<span class="k">קושחה<\/span>/);
  assert.match(html,/<span class="k">סוכן<\/span><span class="v"><span class="muted">לא דווח<\/span>/);
  assert.match(html,/note err"[^]*<b>דיסק 3 אדום<\/b> — <span class="mono">S5Y2NX0R12345<\/span> נכשל בכתיבה .*סיבה: שגיאת כתיבה לדיסק \(ATA timeout\)/);
  assert.match(html,/clearDiskFailure\(7\)">נקה אחרי החלפה</); assert.match(html,/<summary>3 שורות קרנל<\/summary><pre class="ata-log">ata3.00: exception Emask/);
  assert.match(html,/<span class="k">מה המכונה עושה<\/span><span class="v"><span class="st ok">מחובר</);
  assert.match(html,/שלב אתחול אחרון<\/span><span class="v"><span class="st warn">GRUB נכנס לערך ImageSrv \(2\/9\) · לפני 9 דק&#39;<\/span><span class="sub">נעצר לפני: מודול ה-HTTP נטען/);
  assert.match(html,/<span class="k">הערה<\/span><span class="v">ליד הדלת/);
  assert.doesNotMatch(html,/SSH|SHA256:/,'#1266: no SSH host-key row in the drawer');
  assert.match(html,/<div class="sec" data-cnt="3">דיסקים<\/div>/,'#1300: the disks tab carries its count');
  assert.doesNotMatch(html,/דיווח אחרון/,'the compact disk list omits the report caption');
  assert.match(html,/<table class="n-tbl disk-map"><thead><tr><th>דיסק<\/th><th>חיבור<\/th><th>גודל<\/th><th>SMART<\/th>/,'#1485: the mockup table (W.machDrawer) + the connection column');
  assert.match(html,/<tr class="" data-slot="1"><td><b>דיסק 1<\/b><\/td><td><span class="mono" title="SATA 0">דיסק 1<\/span><\/td><td><span class="mono"><bdi dir="ltr">256GB<\/bdi><\/span> <span class="cap">870<\/span><\/td>/);
  assert.doesNotMatch(html,/S5Y30|SMART תקין|SMART לא נבדק/,'serials are absent from the disk list; SMART is a chip in its own column');
  assert.doesNotMatch(html,/sd[abc]/,'never sd*');
  assert.match(html,/openSlotMap\('78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)">מיפוי חיבורים…</,'#2001: the mapping window opens from the disks tab — the separate dialog is gone'); assert.doesNotMatch(html,/editDrawerCount/);
  assert.match(html,/<span class="k">דגם<\/span><span class="v">LENOVO M720q</); assert.match(html,/<span class="k">TPM<\/span><span class="v">לא נבדק</); assert.match(html,/דף הדרייברים לא נטען/);
  assert.match(html,/טוען את היומן…/);
  const j=requests.find(r=>r.url.startsWith('/api/console/journal?'));
  assert.equal(new URL(j.url,'http://x').searchParams.get('machine'),'78:ac:c0:9b:11:c2','#2944: history is filtered by the MAC — the structural target, not a substring of the name');
  await new Promise(r=>setImmediate(r)); await new Promise(r=>setImmediate(r));
  html=node('#drawerBody').innerHTML;
  assert.match(html,/<span class="d err"><\/span><span>דיסק נכשל בכתיבה — מחשב 2 — דיסק 3/); assert.match(html,/15\/09\/2026/); assert.match(html,/מכונה נוספה — מחשב 2/);
  assert.match(html,/moveMachineSheet\(/); assert.match(html,/removeMachine\(/);
  run('removeMachine("78:ac:c0:9b:11:c2")'); assert.equal(run('formOptions.verify'),undefined,'#1270: no typed name'); assert.equal(run('formOptions.danger'),true);

  run("openMachineDetail('c8%3Ad9%3Ad2%3A0b%3Afe%3A34')"); html=node('#drawerBody').innerHTML; balanced(html);
  assert.match(html,/המכונה מעולם לא דיווחה על חומרה/); assert.match(html,/המכונה מעולם לא דיווחה על כוננים/,'no slots declared and nothing reported is said, not drawn');
  run("openMachineDetail('a0:48:1c:8a:18:40')"); html=node('#drawerBody').innerHTML;
  assert.match(html,/<div class="sec" data-cnt="2">דיסקים/);
  assert.match(html,/data-slot="1"[^]*title="SATA 0">דיסק 1[^]*ריק[^]*data-slot="2"[^]*title="SATA 1">דיסק 2[^]*ריק/,'reported-empty cloner renders its configured slots as empty rows');
  run("openMachineDetail('b4:2e:99:07:1a:c3')"); html=node('#drawerBody').innerHTML;
  assert.match(html,/title="v2">WoL ואתחול מרחוק — לתחנות כיתה ב-v2</,'classroom: WoL (#984) and reboot are v2, not buttons'); assert.doesNotMatch(html,/monitorMachine|openMachineMonitor/); assert.match(html,/st warn">חסר בסבב</);
  assert.doesNotMatch(html,/rebootMachine\(|wakeMachine\(/);
});

test('#977 §7 + #2080: boot mode / Secure Boot come from the firmware image; the agent version from /machines — reported, not reported and unknown are different texts', () => {
  const {run,node}=setup();
  const mac='c8:d9:d2:0b:fe:32';
  const cell=(k)=>{ const h=node('#drawerBody').innerHTML; const m=h.match(new RegExp(`<span class="k">${k}<\/span><span class="v">(.*?)<\/span>(?=<span class="k">|<\/div>)`)); return m&&m[1]; };
  const fw=(cur)=>run(`FIRMWARE['${mac}']=${JSON.stringify({current:cur,changes:[],slots:[],peers:[]})}; openMachineDetail('${mac}')`);
  const set=(f)=>run(`Object.assign(MACHINES.find(m=>m.mac==='${mac}'),${JSON.stringify(f)}); openMachineDetail('${mac}')`);
  fw({boot:'uefi',secure_boot:true,sata_mode:'ahci',model:'HP',bios_version:'v1'});
  assert.match(cell('אתחול'),/UEFI · Secure Boot דלוק/); assert.match(cell('בקר הדיסקים'),/AHCI/);
  fw({boot:'uefi',secure_boot:false}); assert.match(cell('אתחול'),/UEFI · Secure Boot כבוי/);
  fw({boot:'uefi',secure_boot:null}); assert.match(cell('אתחול'),/^UEFI$/,'null Secure Boot is not shown as off');
  fw({boot:null,secure_boot:null,sata_mode:null}); assert.match(cell('אתחול'),/לא דווח/); assert.match(cell('בקר הדיסקים'),/לא דווח/,'not reported is not a mode');
  set({agent_version:'v0.66.0'}); assert.match(cell('סוכן'),/<span class="mono">v0.66.0<\/span>/);
  set({agent_version:'unknown'}); assert.match(cell('סוכן'),/לא ידוע — סוכן ישן/,'the server stores "unknown" for a missing/invalid version');
});

test('Nadav 15/10: the NIC speed in the drawer and on the cloner card — reported, set by hand, or assumed (said as an assumption); admin edit PUTs nic_speed_mbps', async () => {
  const {run,node,requests}=setup();
  const mac='78:ac:c0:9b:11:c2';
  const cell=()=>{ const h=node('#drawerBody').innerHTML; const m=h.match(/<span class="k">כרטיס רשת<\/span><span class="v">(.*?)<\/span>(?=<span class="k">|<\/div>)/); return m&&m[1]; };
  const set=(f)=>run(`Object.assign(MACHINES.find(m=>m.mac==='${mac}'),${JSON.stringify(f)}); openMachineDetail('${mac}')`);
  set({nic_speed:{speed_mbps:1000,source:'reported',why:null}}); assert.match(cell(),/^1Gb\/s \(מדווח\) <a[^>]*editNicSpeed\(/);
  set({nic_speed:{speed_mbps:2500,source:'manual',why:null}}); assert.match(cell(),/^2.5Gb\/s \(הוגדר ידנית\)/);
  set({nic_speed:{speed_mbps:1000,source:'assumed',why:'no_probe'}}); assert.match(cell(),/^לא ידוע — הונח 1Gb\/s/,'an assumption is never shown as a measurement');
  assert.doesNotMatch(cell(),/מדווח/);
  set({nic_speed:undefined}); assert.match(cell(),/^לא ידוע/,'old server: no field = unknown');
  assert.equal(run(`machineSub(Object.assign({},MACHINES.find(m=>m.mac==='${mac}'),{nic_speed:{speed_mbps:10000,source:'reported'}}))`).includes('כרטיס רשת: 10Gb/s (מדווח)'),true);
  set({nic_speed:{speed_mbps:2500,source:'manual',why:null}});
  run(`editNicSpeed('${encodeURIComponent(mac)}')`);
  assert.equal(run('formOptions.fields[0].value'),'2500');
  assert.deepEqual(JSON.parse(run('JSON.stringify(formOptions.fields[0].options.map(o=>o.label))')),['אוטומטי','1Gb/s','2.5Gb/s','10Gb/s']);
  await run('formOptions.onSubmit({nic_speed:"auto"})');
  const put=requests.filter(r=>r.options.method==='PUT').pop();
  assert.equal(put.url,'/api/console/machines/78%3Aac%3Ac0%3A9b%3A11%3Ac2'); assert.deepEqual(JSON.parse(put.options.body),{nic_speed_mbps:null});
  await run('formOptions.onSubmit({nic_speed:"10000"})');
  assert.deepEqual(JSON.parse(requests.filter(r=>r.options.method==='PUT').pop().options.body),{nic_speed_mbps:10000});
});

test('#977 §4: reboot from the drawer — a confirm window with the consequences and a red button (#1270), the machine name rides along, the answer is "requested"', async () => {
  const {run,requests,fixtures}=setup();
  fixtures['/machines/78%3Aac%3Ac0%3A9b%3A11%3Ac2/reboot']={requested:1,ttl_s:120};
  run('rebootMachine("78%3Aac%3Ac0%3A9b%3A11%3Ac2")');
  assert.equal(run('formOptions.danger'),true); assert.equal(run('formOptions.fields'),undefined,'#1270: nothing to type');
  assert.match(run('formOptions.title'),/לאתחל את מחשב 2\?/);
  const note=run('formOptions.note'); assert.match(note,/כשידווח שוב לשרת/); assert.match(note,/השרת מסרב/);
  assert.ok(!requests.some(r=>r.url.includes('/reboot')),'nothing sent before the window is confirmed');
  await run('formOptions.onSubmit({})');
  const r=requests.find(x=>x.url.includes('/reboot'));
  assert.equal(r.url,'/api/console/machines/78%3Aac%3Ac0%3A9b%3A11%3Ac2/reboot'); assert.equal(r.options.method,'POST');
  assert.deepEqual(JSON.parse(r.options.body),{confirm_name:'מחשב 2'});
});

test('#977 §5: MAC edit — one LTR field, the answer moves the drawer to the new MAC and a DHCP failure is said', async () => {
  const {run,requests,fixtures}=setup();
  fixtures['/machines/c8%3Ad9%3Ad2%3A0b%3Afe%3A34']={ok:true,mac:'c8:d9:d2:0b:fe:99',network:{applied:false,error:'dnsmasq לא הגיב'}};
  run('editMachineMac("c8%3Ad9%3Ad2%3A0b%3Afe%3A34")');
  assert.equal(run('formOptions.fields.length'),1); assert.equal(run('formOptions.fields[0].dir'),'ltr'); assert.equal(run('formOptions.fields[0].value'),'c8:d9:d2:0b:fe:34');
  assert.match(run('formOptions.fields[0].help'),/ההיסטוריה .* נשארת על הכתובת הקודמת/);
  run('globalThis.toasts=[]; toast=(t)=>toasts.push(t); loadMachines=async()=>{ MACHINES.find(m=>m.mac==="c8:d9:d2:0b:fe:34").mac="c8:d9:d2:0b:fe:99"; }; openMachineDetail=(m)=>{ globalThis.reopened=m; }');
  await run('formOptions.onSubmit({mac:"C8-D9-D2-0B-FE-99"})');
  const r=requests.find(x=>x.options.method==='PUT');
  assert.equal(r.url,'/api/console/machines/c8%3Ad9%3Ad2%3A0b%3Afe%3A34'); assert.deepEqual(JSON.parse(r.options.body),{mac:'C8-D9-D2-0B-FE-99'});
  assert.equal(run('reopened'),'c8:d9:d2:0b:fe:99','the drawer follows the canonical MAC the server answered');
  assert.match(run('toasts.join("|")'),/ה-DHCP לא עודכן/);
});

test('the class as an object: crumbs, header, KPIs with meaning only, the same table filtered, rounds tab says "requires API"', () => {
  const {run,node}=setup();
  run("openClass('grp_LAB303')"); assert.equal(run('selected'),'machines'); assert.equal(run('MACHINES_CLASS'),'grp_LAB303');
  let html=run('machines(0)'); balanced(html);
  assert.match(html,/crumbs"><a[^>]*>srv<\/a><span class="sep" aria-hidden="true">›<\/span><span>מלאי<\/span><span class="sep" aria-hidden="true">›<\/span><a[^>]*openMachinesPage\(\)">מחשבים<\/a><span class="sep" aria-hidden="true">›<\/span><span>כיתות<\/span><span class="sep" aria-hidden="true">›<\/span><span>כיתה 303 — סייבר<\/span>/);
  assert.match(html,/obj-name">כיתה 303 — סייבר</); assert.match(html,/קבוצת כיתה · קידומת LAB303 · 3 מחשבים · 2 נראו היום/); assert.match(html,/pill info">סבב פתוח</);
  assert.match(html,/deployToGroup\('grp_LAB303'\)">הפץ לכיתה…</); assert.match(html,/openAddMachine\(\{group:'grp_LAB303'\}\)">\+ מחשב לכיתה</); assert.match(html,/renameGroup\(/); assert.match(html,/deleteGroup\(/);
  for(const t of ['סיכום','מחשבים','סבבים']) assert.match(html,new RegExp('role="tab"[^>]*>'+t+'<'));
  assert.match(html,/<div class="kpi info"><div class="l">סבב פעיל<\/div><div class="v"><bdi dir="auto">2<\/bdi> <small>\/ 3<\/small>/);
  assert.match(html,/<div class="kpi ok"><div class="l">דיסקים<\/div><div class="v"><bdi dir="auto">אין אדומים<\/bdi><\/div><div class="s">2 מתוך 3 דיווחו על דיסקים/);
  assert.match(html,/<div class="kpi "><div class="l">דורש טיפול<\/div><div class="v"><bdi dir="auto">0</);
  assert.doesNotMatch(html,/אימג' אחרון שהופץ/,'no KPI without data behind it');
  assert.equal((html.match(/<tr class="group"/g)||[]).length,0,'flat table inside the class');
  assert.deepEqual([...html.matchAll(/<tr data-mac="([^"]+)"/g)].map(m=>m[1]),['b4:2e:99:07:1a:c1','b4:2e:99:07:1a:c2','b4:2e:99:07:1a:c3']);
  assert.doesNotMatch(html,/aria-label="תפקיד"|aria-label="קבוצה"/,'scope selects hidden inside a group');
  assert.match(html,/הוספה: מספר 01–99 או INS · ייבוא בהדבקה/); assert.match(html,/openAddMachine\(\{group:'grp_LAB303',tab:1\}\)">ייבא בהדבקה</);
  assert.match(html,/סבבים של הכיתה/); assert.match(html,/Office 2024 — סטנדרט · פתוח, 2\/3 הצטרפו/); assert.match(html,/היסטוריית סבבים לכיתה — <b[^>]*>עדיין לא זמין<\/b>/);
  html=run('machines(2)'); assert.match(html,/עדיין לא זמין/); assert.doesNotMatch(html,/דורש API/); assert.doesNotMatch(html,/<table class="dg"/);
  html=run('machines(1)'); assert.equal((html.match(/<table class="dg kebab-col"/g)||[]).length,1); assert.doesNotMatch(html,/class="kpi/);
  // #1016: class with machines is not deleted - no window promising otherwise; an empty class: red window, no typed word.
  run('globalThis.formOptions=undefined'); run("deleteGroup('grp_LAB303')"); assert.equal(run('formOptions'),undefined,'#1016: a class with machines opens no delete window');
  run("GROUPS.push({id:'grp_EMPTY',label:'empty'})"); run("deleteGroup('grp_EMPTY')"); assert.equal(run('formOptions.verify'),undefined,'#1270: no typed name'); assert.equal(run('formOptions.danger'),true);
  run('OVERVIEW.session=null; DISK_FAILURES=null'); html=run('machines(0)');
  assert.doesNotMatch(html,/קידומת/,'prefix comes only from a session'); assert.match(html,/<div class="kpi "><div class="l">סבב פעיל<\/div><div class="v"><bdi dir="auto">אין/);
  assert.match(html,/<div class="kpi "><div class="l">דיסקים<\/div><div class="v"><bdi dir="auto">לא נקרא/,'failures unread ≠ none');
  run("openClass('grp_CLONERS')"); html=run('machines(0)');
  assert.match(html,/poweroffRoom\('grp_CLONERS'\)">כבה את כל המשכפלים…</); assert.doesNotMatch(html,/הפץ לכיתה|renameGroup|role="tab"/,'#1485: the cloners page of the mockup — no tabs');
  assert.match(html,/crumbs">[^]*openMachinesPage\(\)">מחשבים<\/a><span class="sep" aria-hidden="true">›<\/span><span>מחשבי שיכפול<\/span><\/div>/,'the fixed group is the "מחשבי שיכפול" page of the mockup');
});

test('tree clicks: every group opens its object (wave 3a: build/cloner too); an unknown group id filters the table with a visible, clearable strip', () => {
  const {run}=setup();
  run("selectMachinesGroup('grp_LAB305')"); assert.equal(run('MACHINES_CLASS'),'grp_LAB305'); assert.equal(run('MACHINES_FILTER'),null);
  run("selectMachinesGroup('grp_BUILD')"); assert.equal(run('MACHINES_CLASS'),'grp_BUILD'); assert.equal(run('MACHINES_FILTER'),null);
  run("MACHINES_CLASS=null; MACHINES_FILTER='grp_BUILD'");
  let html=run('machines(0)');
  assert.match(html,/role="status"><div class="note info">[^]*מוצגת קבוצה: <b>מחשבי בנייה<\/b> · <a[^>]*clearMachinesFilter\(\)">הצג את כל המחשבים/);
  assert.equal((html.match(/<tr data-mac=/g)||[]).length,2); assert.equal((html.match(/<tr class="group"/g)||[]).length,0);
  run('renderCurrent=()=>{globalThis.rendered=true}; clearMachinesFilter()'); assert.equal(run('MACHINES_FILTER'),null); assert.equal(run('rendered'),true);
  run("MACHINES_FILTER='grp_LAB305'; MACHINES=MACHINES.filter(m=>m.group_id!=='grp_LAB305')"); assert.match(run('machines(0)'),/אין מחשבים בקבוצה כיתה 305 — משרד \(7 רשומים בסך הכול\)/);
  run('openMachinesPage()'); assert.equal(run('MACHINES_FILTER'),null); assert.equal(run('selected'),'machines');
});

test('"נראו ברשת" (P.machines seen): only the unregistered, MAC · IP · seen · "הוסף"; "דיסקים אדומים" (P.machines red): machine · disk · cause · SMART · ⋯', async () => {
  const {run}=setup();
  let html=run('machines(1)'); balanced(html);
  assert.match(html,/card-h"><span>נראו ברשת, לא רשומים<\/span><\/div>/);
  assert.match(html,/note info">[^]*מחשבים שביקשו PXE ועדיין לא נרשמו. הוספה מעתיקה את כתובת ה-MAC לטופס./);
  const head=between(html,'<thead>','</thead>');
  assert.deepEqual([...head.matchAll(/<th(?:\s[^>]*)?>(.*?)<\/th>/g)].map(m=>m[1]),['כתובת MAC','IP','נראה לאחרונה','פעולה']);
  assert.deepEqual([...html.matchAll(/<tr data-mac="([^"]+)"/g)].map(m=>m[1]),['de:ad:be:ef:00:01'],'registered machines are on the first tab, not here');
  const unreg=between(html,'data-mac="de:ad:be:ef:00:01"');
  assert.match(unreg,/<td><span class="mono">de:ad:be:ef:00:01<\/span><\/td><td><bdi dir="ltr">10.44.12.187<\/bdi><\/td><td>לפני 30 דק&#39;<\/td>/);
  assert.match(unreg,/btn sm primary" onclick="openAddMachine\(\{mac:'de%3Aad%3Abe%3Aef%3A00%3A01'\}\)">הוסף</);
  assert.doesNotMatch(html,/netDeviceDescribe|netDeviceForget|שלב האתחול/,'not in the mockup');
  run('NET=null; NET_ERR="timeout"'); assert.match(run('machines(1)'),/note warn">[^]*רשימת ההתקנים לא נקראה: timeout/);
  run('NET=[]'); assert.match(run('machines(1)'),/אין מחשבים שנראו ברשת ולא נרשמו/);

  html=run('machines(2)'); balanced(html);
  assert.match(html,/card-h"><span>דיסקים אדומים<\/span><\/div>/);
  assert.deepEqual([...between(html,'<thead>','</thead>').matchAll(/<th(?:\s[^>]*)?>(.*?)<\/th>/g)].map(m=>m[1].replace(/<[^>]+>/g,'')),['מחשב','דיסק','סיבה','SMART','פעולות']);
  assert.match(html,/<tr class="clk" onclick="mchRowClick\(event,'78%3Aac%3Ac0%3A9b%3A11%3Ac2'\)"><td><b>מחשב 2<\/b><\/td><td>דיסק 3 · <bdi dir="ltr">256GB<\/bdi><\/td><td>שגיאת כתיבה לדיסק · ATA timeout<\/td><td><span class="pill ok">תקין<\/span><\/td>/);
  const menu=JSON.parse(html.match(/data-menu="([^"]*)"/)[1].replaceAll('&quot;','"').replaceAll('&#39;',"'"));
  assert.deepEqual(menu.map(i=>i[1]),["openMachineDetail('78%3Aac%3Ac0%3A9b%3A11%3Ac2')",'clearDiskFailure(7)'],'details + clear in the ⋯ (the kernel lines are in the drawer)');
  assert.doesNotMatch(html,/דיסקים מכווצים/,'#926 card only when there is something to show');
  run("SHRINK_RECORDS=[{id:1,mac:'78:ac:c0:9b:11:c2',port:1,serial:'X',opened_at:'2026-10-01T00:00:00Z',partitions:[{idx:3,size_sectors:1000}]}]");
  assert.match(run('machines(2)'),/דיסקים מכווצים/);
  run('SHRINK_RECORDS=null'); assert.match(run('machines(2)'),/רשימת הדיסקים המכווצים לא נטענה/,'unread is said, not hidden');
  run("MACHINES.find(m=>m.mac==='78:ac:c0:9b:11:c2').disks[1].smart='fail'; MACHINES.find(m=>m.mac==='78:ac:c0:9b:11:c2').disks[1].smart_reason='pending_sectors'");
  html=run('machines(2)');
  assert.match(html,/<td><b>מחשב 2<\/b><\/td><td>דיסק 2 · <bdi dir="ltr">256GB<\/bdi><\/td><td>ה-BIOS יעצור ב-F1 — SMART: סקטורים ממתינים \(197\)<\/td><td><span class="pill err">נכשל<\/span><\/td>/,'a SMART-failed disk is a row too');
  assert.equal((html.match(/clearDiskFailure/g)||[]).length,1,'no "clear" without a failure record');
  run('DISK_FAILURES=null'); assert.match(run('machines(2)'),/רשימת הכשלים לא נטענה/);
});

test('"+ machine": one modal, two tabs — single (POST /machines) and paste with a dry_run preview before saving', async () => {
  const {run,node,requests}=setup(); run('loadMachines=async()=>{}');
  run("openAddMachine({group:'grp_LAB303',mac:'de%3Aad%3Abe%3Aef%3A00%3A01'})");
  assert.equal(node('#modalTitle').textContent,'+ מחשב');
  const html=node('#modalBody').innerHTML; balanced(html);
  assert.match(html,/role="tab"[^>]*>מחשב אחד</); assert.match(html,/role="tab"[^>]*>הדבקה — הרבה בבת אחת</);
  assert.match(html,/<select id="am-group"><option value="grp_BUILD">[^]*<option value="grp_LAB303" selected>/,'fixed groups come first, the class is preselected');
  assert.match(html,/<input id="am-mac" dir="ltr" value="de:ad:be:ef:00:01"/); assert.match(html,/<label for="am-name">/,'labels, not placeholders only');
  assert.match(html,/id="am-paste" class="form" hidden/); assert.match(html,/previewMachineImport\(\)">תצוגה מקדימה</);
  node('#am-name').value='04'; node('#am-mac').value='de:ad:be:ef:00:01'; node('#am-group').value='grp_LAB303';
  await run('submitAddMachine()');
  let post=requests.find(r=>r.url==='/api/console/machines'); assert.deepEqual(JSON.parse(post.options.body),{mac:'de:ad:be:ef:00:01',name:'04',group_id:'grp_LAB303'});
  run("openAddMachine({tab:1})"); assert.match(node('#modalBody').innerHTML,/id="am-one" class="form" hidden/);
  node('#am-pgroup').value='grp_LAB303'; node('#am-text').value='b4:2e:99:07:1a:c4 04\nzz 05';
  await run('previewMachineImport()');
  const dry=requests.find(r=>r.url==='/api/console/machines/import'); assert.equal(JSON.parse(dry.options.body).dry_run,true);
  assert.match(node('#am-preview').innerHTML,/st ok">b4:2e:99:07:1a:c4 04</); assert.match(node('#am-preview').innerHTML,/st err">zz 05 ← MAC לא תקין</);
  requests.length=0; await run('submitAddMachine()');
  post=requests.find(r=>r.url==='/api/console/machines/import'); assert.equal(JSON.parse(post.options.body).dry_run,undefined); assert.equal(JSON.parse(post.options.body).group_id,'grp_LAB303');
  run('addGroupSheet()'); assert.equal(run('formOptions.title'),'כיתה חדשה');
  await run('formOptions.onSubmit({label:"כיתה 307",id:""})'); assert.deepEqual(JSON.parse(requests.find(r=>r.url==='/api/console/groups').options.body),{id:'',label:'כיתה 307',role:'classroom'});
});

test('build/cloner role pages fix the add dialog group; the generic machines page keeps the group dropdown', () => {
  const {run,node}=setup();
  run("openAddMachine({role:'cloner'})");
  assert.equal(node('#modalTitle').textContent,'+ מחשב שיכפול');
  assert.equal(node('#modalSub').textContent,'יירשם בקבוצת מחשבי שיכפול');
  assert.doesNotMatch(node('#modalBody').innerHTML,/<select id="am-(?:p)?group"/);
  assert.match(node('#modalBody').innerHTML,/<input type="hidden" id="am-group" value="grp_CLONERS">/);

  run("openAddMachine({role:'build',tab:1})");
  assert.equal(node('#modalTitle').textContent,'+ מחשב בנייה');
  assert.equal(node('#modalSub').textContent,'יירשם בקבוצת מחשבי בנייה');
  assert.doesNotMatch(node('#modalBody').innerHTML,/<select id="am-(?:p)?group"/);
  assert.match(node('#modalBody').innerHTML,/<input type="hidden" id="am-pgroup" value="grp_BUILD">/);

  run('openAddMachine({})');
  assert.equal(node('#modalTitle').textContent,'+ מחשב');
  assert.equal(node('#modalSub').textContent,'רישום מחשב ברשת ההפצה');
  assert.match(node('#modalBody').innerHTML,/<select id="am-group"><option value="grp_BUILD">/,'generic page retains the existing first-option behaviour');
});

test('empty and unread states, and the old page is gone (machines.js, sub-tabs, per-group forms)', () => {
  const {run}=setup();
  run('MACHINES=[]'); let html=run('machines(0)'); assert.match(html,/אין מחשבים רשומים — הוסיפו את הראשון/); assert.match(html,/openAddMachine\(\{\}\)/);
  run('MACHINES=null'); html=run('machines(0)'); assert.match(html,/טוען נתונים/); assert.doesNotMatch(html,/אין מחשבים/);
  assert.equal(run('pages.machines.own'),true); assert.match(run('layout(pages.machines,0)'),/class="page"/);
  assert.equal(run('typeof machineAdminPage'),'undefined'); assert.equal(run('typeof loadMachinesTab'),'undefined'); assert.equal(run('typeof renderSeenDevices'),'undefined');
  assert.ok(!fs.existsSync(path.join(root,'machines.js')));
  const page=fs.readFileSync(path.join(root,'index.html'),'utf8');
  assert.doesNotMatch(page,/machines\.js/); assert.match(page,/onclick="treeNavToggle\(this,'machineTree',function\(\)\{MACHINES_FILTER=null;MACHINES_CLASS=null;MACHINES_ROLE=null;selectPageById\('machines'\)\}\)"/,'the tree node resets the filter, the open class and the role (#1300: from "מחשבי בנייה" a click on מחשבים shows all machines)');
});

test('deploy role: the page is not allowed at all, and the tree node is admin-only', () => {
  const {run}=setup(); run('ME.role="deploy"');
  assert.equal(run('pageAllowed("machines")'),false);
  const page=fs.readFileSync(path.join(root,'index.html'),'utf8');
  assert.match(page,/data-page="machines"[^>]*>[^]*?<span data-admin/);
  assert.match(page,/id="machineTree" class="inventory-children" role="group" data-admin>/,'#1300: open by default, like console-full.html (S.open[id] !== false)');
  // ‏#1300: "מחשבי בנייה" / "מחשבי שיכפול" הם עלים — בלי חץ ובלי תת-עץ, לחיצה = הדף המסונן, והעלה עצמו מודגש
  for (const role of ['build','cloner']) assert.match(page,new RegExp(`data-role="${role}" onclick="selectMachinesRole\\('${role}',this\\)" role="treeitem" tabindex="0"><span class="tree-arrow-sp"></span>`),role);
  assert.doesNotMatch(page,/id="(buildTree|clonerTree|classesTree|imagesTree|nicTree)"/,'no sub-trees under leaves');
});

// --- נדב 17/09: צומת-אב בעץ = דף המחשבים ממוקד לתפקיד, בלי "נראו ברשת" ---------
test('#1485: the tree leaves "מחשבי בנייה" / "מחשבי שיכפול" open the mockup pages of the fixed groups; "כיתות" stays the focused table', () => {
  const {run}=setup();
  run("selectMachinesRole('build')");
  assert.equal(run('MACHINES_ROLE'),'build'); assert.equal(run('MACHINES_CLASS'),null); assert.equal(run('MACHINES_FILTER'),null);
  let html=run('machines(0)'); balanced(html);
  assert.match(html,/obj-name">מחשבי בנייה</,'the page is named after the role');
  assert.doesNotMatch(html,/role="tab"/,'P.build has no tabs');
  assert.match(html,/openAddMachine\(\{group:'grp_BUILD'\}\)">\+ מחשב בנייה/);
  assert.doesNotMatch(html,/ייבוא בהדבקה|ייצוא CSV/,'role pages use cards instead of filtered-table controls');
  assert.match(html,/class="c12 grid2"/);
  assert.doesNotMatch(html,/data-mac="78:ac:c0:9b:11:c2"/,'cloners are not in the build page');
  assert.match(html,/data-mac="c8:d9:d2:0b:fe:32"/,'the build machine is');
  run('MACHINES=[]'); html=run('machines(0)');
  assert.match(html,/אין מחשב בנייה רשום/); assert.match(html,/openAddMachine\(\{group:'grp_BUILD'\}\)">\+ מחשב בנייה/,'the zero-machine page keeps the fixed build group');
  run("selectMachinesRole('cloner')"); html=run('machines(0)');
  assert.match(html,/openAddMachine\(\{group:'grp_CLONERS'\}\)">\+ מחשב שיכפול/);
  assert.doesNotMatch(html,/ייבוא בהדבקה|ייצוא CSV|wakeRoom/); assert.match(html,/poweroffRoom\('grp_CLONERS'\)">כבה את כל המשכפלים…/);
  run("selectMachinesRole('classroom')"); html=run('machines(0)');
  assert.match(html,/obj-name">כיתות</); assert.match(html,/2 כיתות/);
  assert.doesNotMatch(html,/data-mac="c8:d9:d2:0b:fe:32"/);
  run('openMachinesPage()'); assert.equal(run('MACHINES_ROLE'),null);
  assert.match(run('machines(0)'),/obj-name">מחשבים</);
});

// --- #1081: v1 hides classrooms; the tests above keep proving v2 with the flag on ---
test('#1081 v1: classrooms flag off hides classes from the machines page', () => {
  const {run}=setup();
  run('ME.capabilities.classrooms=false');
  const html=run('machines(0)'); balanced(html);
  assert.match(html,/obj-name">מחשבים</);
  assert.doesNotMatch(html,/כיתות/);
  assert.doesNotMatch(html,/כיתה/);
  assert.doesNotMatch(html,/classroom/i);
  assert.doesNotMatch(html,/\+ כיתה/);
  assert.doesNotMatch(html,/addGroupSheet/);
  assert.doesNotMatch(html,/grp_LAB303|grp_LAB305/);
  assert.match(html,/<option value="build">בנייה<\/option><option value="cloner">שיכפול<\/option><\/select>/,'the role select has no classroom');
  assert.match(html,/data-mac="c8:d9:d2:0b:fe:32"/);
  assert.doesNotMatch(html,/data-mac="b4:2e:99:07:1a:c1"/);
  run("selectMachinesRole('classroom')");
  assert.equal(run('MACHINES_ROLE'),null,'selecting classroom is a no-op when the flag is off');
  run('addGroupSheet()');
  assert.equal(run('typeof formOptions'),'undefined','+ class sheet does not open');
});

// ‏#3123 (נדב 14/11): המפעיל נותן מספר, והשרת קובע את השם. הקונסולה מציגה "משכפל-N" / "בנייה-N" (display_name)
// ושולחת לשרת את השם הטכני (suffix) כ-confirm_name; בטופס — "מספר" במשכפל ובבנייה, "סיומת" בכיתה.
test('#3123: machineName shows the display name, the suffix stays the technical one, and "משכפל-2" sorts before "משכפל-10"', () => {
  const {run}=setup();
  assert.equal(run('machineName({suffix:"cloner-3",display_name:"משכפל-3"})'),'משכפל-3');
  assert.equal(run('machineName({suffix:"shich-1",display_name:"shich-1"})'),'shich-1');
  assert.equal(run('machineName({suffix:"01"})'),'01','a record without the field (an older server) is shown as it was');
  const order=run(`sortMachinesBySuffix([{suffix:"cloner-10",display_name:"משכפל-10"},{suffix:"cloner-2",display_name:"משכפל-2"},{suffix:"cloner-1",display_name:"משכפל-1"}]).map(m=>m.suffix).join()`);
  assert.equal(order,'cloner-1,cloner-2,cloner-10');
});
test('#3123: the room machines keep the technical suffix (the confirm_name the server compares) and carry the display name', () => {
  const {run}=setup();
  run('ROOM={machines:[{mac:"aa:bb:cc:00:00:23",name:"cloner-3",display_name:"משכפל-3",drawer_count:3,drawer_list:[]}]}; MACHINES=[]');
  const m=JSON.parse(run('JSON.stringify(roomMachines()[0])'));
  assert.equal(m.suffix,'cloner-3'); assert.equal(m.display_name,'משכפל-3');
  assert.equal(run('machineName(roomMachines()[0])'),'משכפל-3');
});
test('#3123: the add dialog of a fixed cloner/build page asks for a NUMBER and says which name the server will set', () => {
  const {run,node}=setup();
  run("openAddMachine({role:'cloner'})");
  const html=node('#modalBody').innerHTML; balanced(html);
  assert.match(html,/<label for="am-name">מספר<\/label>/); assert.match(html,/השם ייקבע לבד: משכפל-N/);
  assert.doesNotMatch(html,/שם מחשב — באנגלית/,'the free-hostname rule is not offered where a number is');
  node('#am-name').value='7'; node('#am-group').value='grp_CLONERS'; run('amNameHint()');
  assert.equal(node('#am-name-note').textContent,'יירשם בשם: משכפל-7');
  node('#am-name').value='100'; run('amNameHint()');
  assert.match(node('#am-name-note').textContent,/השם ייקבע לבד/,'out of range: the rule, not a name');
  run("openAddMachine({role:'build'})"); assert.match(node('#modalBody').innerHTML,/בנייה-N/);
  run("openAddMachine({role:'build',tab:1})"); assert.match(node('#modalBody').innerHTML,/MAC ואז מספר/);
});
test('#3123: the generic add dialog follows the chosen group (number for a cloner/build group, suffix for a class)', () => {
  const {run,node}=setup();
  run('openAddMachine({})');
  node('#am-name').value='4'; node('#am-group').value='grp_BUILD'; run('amNameHint()');
  assert.equal(node('#am-name-note').textContent,'יירשם בשם: בנייה-4');
  node('#am-group').value='grp_LAB303'; run('amNameHint()');
  assert.equal(node('#am-name-note').textContent,'סיומת: 01–99 או INS');
});
test('#3123: renaming a numbered machine edits the NUMBER; an old name is offered as it is, and can be replaced by a number', () => {
  const {run}=setup();
  run('MACHINES=MACHINES.concat([{mac:"aa:bb:cc:00:00:23",suffix:"cloner-3",number:3,display_name:"משכפל-3",group_id:"grp_CLONERS"}])');
  run('renameMachine("aa%3Abb%3Acc%3A00%3A00%3A23")');
  let f=run('formOptions').fields[0]; assert.equal(f.label,'מספר'); assert.equal(f.value,'3'); assert.match(f.help,/משכפל-N/);
  run('renameMachine("a0%3A48%3A1c%3A8a%3A18%3A40")');   // an old name ("מחשב 1")
  f=run('formOptions').fields[0]; assert.equal(f.label,'מספר'); assert.equal(f.value,'מחשב 1'); assert.match(f.help,/היום: מחשב 1/);
  run('renameMachine("b4%3A2e%3A99%3A07%3A1a%3Ac1")');   // a class: the suffix, as before
  f=run('formOptions').fields[0]; assert.match(f.label,/סיומת/); assert.equal(f.value,'01');
});
test('#3123: the paste preview shows the name the machine will have', () => {
  const {run}=setup();
  assert.equal(run('importedName("cloner-3")'),'משכפל-3'); assert.equal(run('importedName("build-12")'),'בנייה-12');
  assert.equal(run('importedName("05")'),'05'); assert.equal(run('importedName("HP-cloner-1")'),'HP-cloner-1');
});

// ‏#2903 (11/12, main 6ebced556): "קבוצה" ("מחשב בניית אימג'ים") נשברה לשלוש שורות ב-1280 ולארבע ב-1024, ו"מצב" נחתך.
// עמודת הקבוצה היא המשנית הראשונה שנעלמת (c-opt-lg, CSS: כרטיס צר מ-840px) ולא עוברת שורה; הכתובת נשארת עד 640px.
test('#2903: only the group column carries c-opt-lg (in th and td); the address stays a plain c-opt', () => {
  const {run}=setup(); const html=run('machines(0)'); balanced(html);
  const head=between(html,'<thead>','</thead>'); const ths=[...head.matchAll(/<th([^>]*)>(.*?)<\/th>/g)];
  const group=ths.find(m=>/^קבוצה$/.test(m[2])), addr=ths.find(m=>/^כתובת$/.test(m[2]));
  assert.ok(group&&addr);
  assert.match(group[1],/class="c-opt c-opt-lg"/); assert.match(addr[1],/class="c-opt"/); assert.doesNotMatch(addr[1],/c-opt-lg/);
  assert.equal((html.match(/<th[^>]*c-opt-lg/g)||[]).length,1);
  const firstRow=between(html,'<tbody>','</tr>'); assert.equal((firstRow.match(/<td class="c-opt c-opt-lg"/g)||[]).length,1,'the group cell of every row');
});
