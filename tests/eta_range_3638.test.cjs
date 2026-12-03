// #3638/#3667 (נדב 01/12, מוקאפ ב' פריט 4): בחדר, זמן הסיום כטווח ולא כמספר חד; בתחילת הגל "עוד לא נמדד, יחושב אחרי כדקה וחצי";
// ושלוש שורות ההתראה של המוח מתחת לחדר. הקונסולה רק מציירת מה שהשרת שלח (`round.eta_range_s`, `round.eta_min_sample_s`,
// `/room.brain_notes[]`) -- בלי חשבון משלה.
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
const J=JSON.stringify;
const RUN={wave_state:'running',elapsed_s:401,rate_bps:49600000,eta_s:520,eta_range_s:{low_s:405,high_s:853},eta_min_sample_s:90};
const wave=(run,o)=>run(`roomWaveRunning(${J({...RUN,...o})})`);

test('the time left is a range, in whole minutes rounded outward', () => {
  const run=setup();
  assert.match(wave(run,{}),/נותרו בערך 6 עד 15 דקות\./);                                        // 405 s -> 6, 853 s -> 15
  assert.match(wave(run,{eta_range_s:{low_s:360,high_s:660}}),/נותרו בערך 6 עד 11 דקות\./);        // the mock-up's own numbers
  assert.match(wave(run,{eta_range_s:{low_s:130,high_s:170}}),/נותרו בערך 2 עד 3 דקות\./);
  assert.match(wave(run,{eta_range_s:{low_s:65,high_s:100}}),/נותרו בערך 1 עד 2 דקות\./);
  assert.match(wave(run,{eta_range_s:{low_s:61,high_s:80}}),/נותרו בערך 1 עד 2 דקות\./);           // floor 1, ceil 2: outward
  assert.match(wave(run,{eta_range_s:{low_s:120,high_s:120}}),/נותרו בערך 2 דקות\./);                // the same minute both ways: one number
});

test('one minute and under a minute are said in words', () => {
  const run=setup();
  assert.match(wave(run,{eta_range_s:{low_s:20,high_s:45}}),/נותרו פחות מדקה\./);
  assert.match(wave(run,{eta_range_s:{low_s:60,high_s:60}}),/נותרו בערך דקה\./);
});

test('no range from an older server is the old exact figure -- the console has no arithmetic of its own', () => {
  const run=setup();
  assert.match(wave(run,{eta_range_s:undefined}),/נותרו ~8:40\./);
});

test('at the start of the wave: not measured yet, and when -- from the server, not a constant of the console', () => {
  const run=setup();
  const early={elapsed_s:48,eta_s:null,eta_range_s:null};
  assert.match(wave(run,early),/עבר 0:48 · .*זמן הסיום עוד לא נמדד, יחושב אחרי כדקה וחצי של שידור\./);
  assert.match(wave(run,{...early,eta_min_sample_s:120}),/יחושב אחרי כשתי דקות של שידור/);
  assert.match(wave(run,{...early,eta_min_sample_s:60}),/יחושב אחרי כדקה של שידור/);
  assert.match(wave(run,{...early,elapsed_s:10,eta_min_sample_s:30}),/יחושב אחרי כחצי דקה של שידור/);
});

test('later than the first sample, "not measured" does not promise a time', () => {
  const run=setup();
  const html=wave(run,{elapsed_s:300,eta_s:null,eta_range_s:null});
  assert.match(html,/זמן הסיום עוד לא נמדד\./); assert.doesNotMatch(html,/יחושב אחרי/);
  assert.doesNotMatch(wave(run,{elapsed_s:20,eta_s:null,eta_range_s:null,eta_min_sample_s:undefined}),/יחושב אחרי/,'an older server: no first-sample time, none invented');
});

// --- the three lines under the room ---------------------------------------------------------------

const NOTES=[
  {kind:'wol_no_wake',level:'warn',lead_he:'משכפל-3 לא מתעורר.',text_he:'ההפעלה מרחוק נשלחה שוב ושוב ואין תשובה (3 פעמים ברצף). בדקו חשמל וכבל רשת, או הדליקו אותו ביד.'},
  {kind:'net_loss_jump',level:'warn',lead_he:'איבוד חבילות ברשת קפץ פי 3',text_he:'לעומת הגלים הקודמים (6 גלים באותם תנאים). בדקו כבל וסוויץ\'.'},
  {kind:'wiring',level:'info',lead_he:'המלצה:',text_he:'הדגם HP 8000 Elite: המגירה הראשונה מחוברת היום ל-SATA 3. מומלץ להעביר אותה ל-SATA 0.'},
];
const notes=(run,list)=>{run(`ROOM = ${J({machines:[],brain_notes:list})}`);return run('roomBrainNotes()');};

test('three lines, in the colours of the existing notes: two orange, one blue "המלצה"', () => {
  const html=notes(setup(),NOTES);
  assert.equal((html.match(/class="note[^"]*"/g)||[]).length,3,html);
  assert.match(html,/<b>משכפל-3 לא מתעורר\.<\/b> ההפעלה מרחוק נשלחה שוב ושוב/);
  assert.match(html,/<b>איבוד חבילות ברשת קפץ פי 3<\/b> לעומת הגלים הקודמים/);
  assert.match(html,/<b>המלצה:<\/b> הדגם HP 8000 Elite/);
  const warn=(html.match(/note warn/g)||[]).length, info=(html.match(/note info/g)||[]).length;
  assert.deepEqual([warn,info],[2,1],html);
});

test('no finding, no field, a malformed line: no lines (and never "all well")', () => {
  const run=setup();
  assert.equal(notes(run,[]),'');
  run('ROOM = {machines:[]}'); assert.equal(run('roomBrainNotes()'),'');
  run('ROOM = null'); assert.equal(run('roomBrainNotes()'),'');
  const html=notes(run,[{level:'err',text_he:'x'},{level:'warn'},null,{level:'warn',text_he:'<script>x</script>',lead_he:'a<b>'}]);
  assert.equal((html.match(/class="note[^"]*"/g)||[]).length,1,html);       // only the well-formed one, and escaped
  assert.doesNotMatch(html,/<script>/); assert.match(html,/a&lt;b&gt;/);
});
