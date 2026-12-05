// #2948 (נדב 01/12, מוקאפ ב' פריט 6): בלשונית הדיסקים של המחשב, דיסק כתום עם `ssd_worn` אומר את המשפט עם האחוז שהסוכן שלח.
//  - האחוז נמדד: "שחיקה 93% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר." מתחת לתג SMART.
//  - לא נמדד (אין שדה, 0, מחוץ ל-1..100, לא מספר שלם): אין משפט -- לעולם לא "0%" (עיקרון 5).
//  - סיבה אחרת, או דיסק ירוק: אין משפט, גם אם יש שדה.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {consoleJs}=require('./console_src.cjs');
const root=path.resolve(__dirname,'../server/static');
function setup() {
  const node=()=>({value:'',innerHTML:'',textContent:'',hidden:false,dataset:{},style:{},classList:{add(){},remove(){},toggle(){},contains:()=>false},
    setAttribute(){},getAttribute(){return null;},removeAttribute(){},addEventListener(){},removeEventListener(){},querySelector:()=>null,querySelectorAll:()=>[],focus(){}});
  const ctx=vm.createContext({console,URLSearchParams,URL,Date,Set,Map,Number,Math,JSON,Promise,String,Array,Object,RegExp,Error,encodeURIComponent,decodeURIComponent,
    document:{hidden:false,querySelector:()=>node(),querySelectorAll:()=>[],getElementById:()=>node(),
      createElement:()=>node(),documentElement:{setAttribute(){},getAttribute:()=>'rtl'},addEventListener(){},removeEventListener(){},body:{appendChild(){}}},
    window:{addEventListener(){},matchMedia:()=>({matches:false}),open(){}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({ok:true})})});
  vm.runInContext(fs.readFileSync(path.join(root,'progress.js'),'utf8'),ctx); vm.runInContext(consoleJs(),ctx);
  return (code)=>vm.runInContext(code,ctx);
}
const SENTENCE=(n)=>`שחיקה ${n}% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר.`;
const J=JSON.stringify;
const M={mac:'aa:bb:cc:00:00:01',drawer_count:3};
const tab=(run,d)=>run(`diskMapHtml(${J({...M,disks:[{port:2,serial:'S2',model:'Crucial MX500',size_bytes:512e9,...d}]})},false)`);

test('smartWearHe: a whole percentage 1..100 is the sentence, anything else is nothing', () => {
  const run=setup();
  assert.equal(run('smartWearHe(93)'),SENTENCE(93));
  assert.equal(run('smartWearHe(100)'),SENTENCE(100));
  for (const bad of ['null','undefined','0','101','-1','93.5','"93"','true','NaN']) assert.equal(run(`smartWearHe(${bad})`),'',bad);
});

test('the disks tab of the machine says the sentence under the orange pill of a measured ssd_worn disk', () => {
  const run=setup(), html=tab(run,{smart:'warn',smart_reason:'ssd_worn',smart_wear_pct:93});
  assert.match(html,/SMART חצי תקין/);
  assert.match(html,new RegExp(`<span class="wear">${SENTENCE(93).replace(/[%]/g,'%')}</span>`));
});

test('not measured is no sentence, and never a 0%', () => {
  const run=setup();
  for (const d of [{}, {smart_wear_pct:null}, {smart_wear_pct:0}, {smart_wear_pct:'93'}]) {
    const html=tab(run,{smart:'warn',smart_reason:'ssd_worn',...d});
    assert.doesNotMatch(html,/שחיקה/); assert.doesNotMatch(html,/class="wear"/);
    assert.match(html,/SMART חצי תקין/);
  }
});

test('another orange reason, or a green disk, never gets the sentence even with the field', () => {
  const run=setup();
  assert.doesNotMatch(tab(run,{smart:'warn',smart_reason:'hot_now',smart_wear_pct:93}),/שחיקה/);
  assert.doesNotMatch(tab(run,{smart:'ok',smart_reason:'',smart_wear_pct:93}),/שחיקה/);
});
