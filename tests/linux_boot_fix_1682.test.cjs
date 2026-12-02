// #1682 (מוקאפ 18, נדב 01/12): מתג "תקן אתחול לינוקס לכל סוגי הדיסקים" בלשונית הסקירה של אימג' לינוקס. כבוי כברירת מחדל;
// הערך מגיע מ-/api/console/images (`fix_linux_boot`) ונשמר ב-PUT /images/{id}. לא מוצג לאימג' שאינו לינוקס, ומנוטרל ללא מנהל.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {consoleJs}=require('./console_src.cjs');
const root=path.join(path.resolve(__dirname,'..'),'server/static');

function setup(role='admin') {
  const calls=[], state={fail:false};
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
    fetch:async(url,opt)=>{calls.push([url,opt&&opt.method,opt&&opt.body]);if(state.fail&&opt&&opt.method==='PUT') return {status:400,ok:false,headers:{get:()=>null},json:async()=>({detail:'boom'}),text:async()=>'{"detail":"boom"}'};return {status:200,ok:true,headers:{get:()=>null},json:async()=>({}),text:async()=>'{}'};}});
  vm.runInContext(fs.readFileSync(path.join(root,'progress.js'),'utf8'),ctx); vm.runInContext(consoleJs(),ctx);
  const run=(code)=>vm.runInContext(code,ctx);
  run(`ME={username:"u",role:"${role}",server_name:"srv",version:"v0",capabilities:{}}; current="deploy"; renderCurrent=()=>{};`);
  run(`IMAGES=${JSON.stringify(IMAGES)}`);
  return {run,calls,state};
}

const base={folder:'Labs',total_compressed_bytes:27e3,min_target_bytes:238e9,partitions:2,created:'2026-11-12T08:00:00Z',source_disk_bytes:256060514304};
const IMAGES=[
  {...base,id:'img_lx_off',name:'Debian 13',os:'linux',fix_linux_boot:false},
  {...base,id:'img_lx_on',name:'Ubuntu',os:'linux',fix_linux_boot:true},
  {...base,id:'img_win',name:'Win11',os:'windows',fix_linux_boot:false},
  {...base,id:'img_lx_old',name:'ישן',os:'linux'},   // שרת ישן: אין שדה
];
const TITLE='תקן אתחול לינוקס לכל סוגי הדיסקים';

test('a Linux image shows the switch, off unless the manifest says true, with the mockup captions', () => {
  const {run}=setup();
  const off=run(`imageDrawerHtml(IMAGES[0])`);
  assert.ok(off.includes('<div class="grp">אתחול לינוקס</div>'),'group');
  assert.ok(off.includes(`aria-label="${TITLE}" onchange="setLinuxBootFix('img_lx_off',this)"`),off);
  assert.ok(off.includes('בלי המתג, הסבב לא נוגע בדיסק מעבר לשיכפול.'),'caption');
  assert.ok(off.includes('דלוק: הסבב יארך כ-40 שניות יותר לכל דיסק לינוקס.'),'orange note');
  assert.ok(!/role="switch" aria-label="[^"]*" checked/.test(off),'off');
  assert.ok(/role="switch" aria-label="[^"]*" checked/.test(run(`imageDrawerHtml(IMAGES[1])`)),'on');
  assert.ok(!/role="switch" aria-label="[^"]*" checked/.test(run(`imageDrawerHtml(IMAGES[3])`)),'a missing field is off, not on');
});

test('a Windows image has no Linux switch', () => {
  const {run}=setup();
  assert.ok(!run(`imageDrawerHtml(IMAGES[2])`).includes('אתחול לינוקס'));
});

test('a viewer sees the switch disabled', () => {
  const {run}=setup('deploy');
  assert.ok(/role="switch"[^>]* disabled/.test(run(`imageDrawerHtml(IMAGES[0])`)));
});

test('flipping it writes {fix_linux_boot: bool} with PUT, and a failed save puts the switch back', async () => {
  const {run,calls,state}=setup();
  run(`loadImages=async()=>{}; openImageDetail=()=>{}; toast=()=>{};`);
  await run(`setLinuxBootFix('img_lx_off',{checked:true,disabled:false})`);
  const put=calls.find(c=>c[1]==='PUT');
  assert.ok(put && put[0].endsWith('/images/img_lx_off') && JSON.parse(put[2]).fix_linux_boot===true,JSON.stringify(calls));
  state.fail=true;
  const b=await run(`(async()=>{const b={checked:true,disabled:false}; await setLinuxBootFix('img_lx_off',b); return b;})()`);
  assert.equal(b.checked,false,'a refused save puts the switch back');
  assert.equal(b.disabled,false);
});
