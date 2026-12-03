// #4546 (continues #3879; mockup 10 of package B, 01/12): the network-senses table (N4/N6/N8 per cloner) inside the "מצב הרשת" card.
// The console shows what `GET /network-senses` returns: a word, a colour and the reason. It does not judge. null (not read) is not "no cloners".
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
  for (const f of ['net.js','netsenses.js']) vm.runInContext(fs.readFileSync(path.join(root,f),'utf8'),ctx);
  return (code)=>vm.runInContext(code,ctx);
}
const J=JSON.stringify;
const WHAT=['שאילת IGMP מגיעה למשכפל','הצפת מולטיקאסט לפורט שלא ביקש','תעבורה אחרת ברשת ההפצה'];
const PENDING_WHY='חלון ההאזנה הראשון עוד לא הסתיים. התוצאה תופיע בעוד כדקה.';
const senses=(state,state_he,tone,why,extra={})=>['N4','N6','N8'].map((id,i)=>({id,what:WHAT[i],state,state_he,tone,why,same_as_n4:false,...extra}));
const pending={mac:'a',name:'משכפל-1',since_s:40,seen_s:5,senses:senses('pending','עוד לא נמדד','info',PENDING_WHY)};
const unchecked={mac:'b',name:'משכפל-2',since_s:720,seen_s:5,senses:[
  {id:'N4',what:WHAT[0],state:'not_checked',state_he:'לא נבדק',tone:'muted',why:'הסוכן במשכפל לא שולח האזנה. לעדכן סוכן, או לבדוק שהשירות imagesrv-netwatch רץ.',same_as_n4:false},
  {id:'N6',what:WHAT[1],state:'not_checked',state_he:'לא נבדק',tone:'muted',why:'כמו N4',same_as_n4:true},
  {id:'N8',what:WHAT[2],state:'not_checked',state_he:'לא נבדק',tone:'muted',why:'כמו N4',same_as_n4:true}]};
const render=(run,v)=>run(`netSensesHtml(${J(v)})`);

test('a cloner in its first listen window: three rows, "עוד לא נמדד" in blue, and the window sentence', () => {
  const html=render(setup(),{machines:[pending]});
  assert.equal(html.split(PENDING_WHY).length-1,3,'the same sentence on N4, N6 and N8');
  assert.equal(html.split('pill info">עוד לא נמדד<').length-1,3);
  for (const w of WHAT) assert.ok(html.includes(w),w);
  assert.match(html,/משכפל-1, המצב נרשם לפני 40 שנ'/);
  assert.ok(!html.includes('לא נבדק'),'a cloner that is only waiting is not "not checked"');
});

test('a cloner that sends no listen: grey "לא נבדק", the reason once and "כמו N4" on the other two', () => {
  const html=render(setup(),{machines:[unchecked]});
  assert.equal(html.split('pill ">לא נבדק<').length-1,3,'grey pill, three times');
  assert.equal(html.split('כמו N4').length-1,2);
  assert.equal(html.split('imagesrv-netwatch').length-1,1);
  assert.match(html,/משכפל-2, המצב נרשם לפני 12 דק'/);
});

test('both cloners in one card, in the order the server sent them; the tones map to the pill colours', () => {
  const run=setup(), html=render(run,{machines:[pending,unchecked]});
  assert.ok(html.indexOf('משכפל-1')<html.indexOf('משכפל-2'));
  const tones=['info','ok','warn','muted'].map(t=>run(`UI.pill(NETSENSE_PILL[${J(t)}] || "", "x")`));
  assert.deepEqual(tones,['<span class="pill info">x</span>','<span class="pill ok">x</span>','<span class="pill warn">x</span>','<span class="pill ">x</span>']);
});

test('"not read" is said, and "read, no cloner" shows nothing (principle 5: the two are not the same)', () => {
  const run=setup();
  assert.match(render(run,null),/חושי הרשת לא נקראו מהשרת/);
  assert.equal(render(run,{machines:[]}),'');
});

test('the text the server sends is escaped, not injected', () => {
  const evil={...pending,name:'<img src=x onerror=1>',senses:senses('pending','עוד לא נמדד','info','<b>x</b>')};
  const html=render(setup(),{machines:[evil]});
  assert.ok(!html.includes('<img')&&!html.includes('<b>x</b>'));
});

test('the room card carries the table in every one of its states, and the live refresh re-renders only on a real change', () => {
  const run=setup();
  run(`NETSENSES=${J({machines:[pending]})}`);
  for (const r of ['{}','{network:{measuring:true}}','{network:null}'])
    assert.match(run(`roomNetCard(${r})`),/משכפל-1, המצב נרשם/,r);
  const k1=run('JSON.stringify(netSensesKey())');
  run(`NETSENSES=${J({machines:[{...pending,since_s:41}]})}`);
  assert.equal(run('JSON.stringify(netSensesKey())'),k1,'one second later is the same picture');
  run(`NETSENSES=${J({machines:[{...pending,since_s:75}]})}`);
  assert.notEqual(run('JSON.stringify(netSensesKey())'),k1,'half a minute later the sentence changes');
  run('NETSENSES=null'); assert.equal(run('netSensesKey()'),null);
});

test('index.html loads netsenses.js after net.js (it uses sinceSeconds)', () => {
  const html=fs.readFileSync(path.join(root,'index.html'),'utf8');
  assert.ok(html.indexOf('netsenses.js')>html.indexOf('"net.js'));
});
