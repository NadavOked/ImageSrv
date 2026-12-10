// #2527 (נדב 02/12, "כמו Clonezilla/FOG"): אימג' חלקי מדיסק גוסס נכנס לספרייה — `partial` ב-/api/console/images
// (`[{index, ranges, unread_bytes}]`). תג כתום "חלקי" בשורת האימג' בלבד, עם הפירוט בטקסט הריחוף; לא חוסם ולא שואל.
// המגירה ובחירת האימג' לסבב **לא** נוגעות בזה (אין להן מוקאפ מאושר) — והבדיקה האחרונה נועלת את זה, כדי שמי שיוסיף שם משהו יראה שזה מכוון.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {consoleJs}=require('./console_src.cjs');   // #2594: the console's files in load order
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
    fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({})})});
  vm.runInContext(fs.readFileSync(path.join(root,'progress.js'),'utf8'),ctx); vm.runInContext(consoleJs(),ctx);
  const run=(code)=>vm.runInContext(code,ctx);
  run(`ME={username:"admin",role:"admin",server_name:"srv",version:"v0",capabilities:{}}; current="deploy"; renderCurrent=()=>{};`);
  run(`IMAGES=${JSON.stringify(IMAGES)}`);
  return {run,node};
}

const base={os:'unknown',folder:'Office',total_compressed_bytes:41.8e9,min_target_bytes:238e9,partitions:3,created:'2026-12-02T08:00:00Z',source_disk_bytes:256060514304,ntfs_inconsistent:[],bitlocker:[]};
const IMAGES=[
  {...base,id:'img_part',name:'דיסק גוסס',partial:[{index:3,ranges:2,unread_bytes:1052672}]},
  {...base,id:'img_two',name:'שתי מחיצות',partial:[{index:2,ranges:1,unread_bytes:4096},{index:3,ranges:5,unread_bytes:8192}]},
  {...base,id:'img_whole',name:'Office 2024 — סטנדרט',partial:[]},
  {...base,id:'img_old',name:'אימג׳ ישן'},   // שרת ישן — אין שדה
];
const TAG='חלקי';
const H=(s)=>s.replace(/'/g,'&#39;');   // the console escapes an apostrophe in an attribute
const NOTE1="אימג' חלקי — טווחים שלא נקראו מהדיסק נכתבו כאפסים (מחיצה 3: 2 טווחים, 1052672 בייט)";
const NOTE2="אימג' חלקי — טווחים שלא נקראו מהדיסק נכתבו כאפסים (מחיצה 2: 1 טווחים, 4096 בייט; מחיצה 3: 5 טווחים, 8192 בייט)";

test('the list: an orange "חלקי" pill, the map summary as its hover text; none on a whole or an old image', () => {
  const {run}=setup();
  const cell=(i)=>run(`imageRow(IMAGES[${i}]).cells[1]`);
  assert.ok(cell(0).includes(`<span title="${H(NOTE1)}"><span class="pill warn">${TAG}</span></span>`),cell(0));
  assert.ok(cell(1).includes(`<span title="${H(NOTE2)}"><span class="pill warn">${TAG}</span></span>`),cell(1));
  for(const i of [2,3]) assert.ok(!cell(i).includes(TAG),cell(i));
});

test('it is only a tag: the image is not blocked from a round, and the drawer and the round window say nothing new', () => {
  const {run}=setup();
  run(`ROOM={round:null,machines:[],disk_floor:null}; MACHINES=[]; DEPLOY.form.image='img_part';`);
  const html=run('roomNewWindow(roomMachines())');
  assert.doesNotMatch(html,/<option value="img_part"[^>]*disabled/,'a partial image is not blocked');
  assert.ok(!html.includes(NOTE1),'no note in the round window -- it waits for a mockup');
  assert.ok(!run(`imageDrawerHtml(IMAGES[0])`).includes("אימג' חלקי"),'no note in the drawer -- it waits for a mockup');
});
