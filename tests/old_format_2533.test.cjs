// #2533 (הכרעת נדב 12/11): אימג' שהשרת אינו מפיץ בגלל הפורמט — `format_problem` ב-GET /images
// (`legacy_format` / `index_mismatch`), והנוסח ב-`format_reason`. שניהם מתנהגים אותו דבר בקונסולה:
// תג ליד השם, התראה עם פעולה ("קלוט מחדש", #3032: אייקון, משפט וכפתור), והפצה כבויה עם הסיבה.
// בלי השדה — אין תג, אין התראה ואין חסימה (חסר ≠ ישן).
const {consoleFiles} = require('./console_src.cjs');
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.join(path.resolve(__dirname,'..'),'server/static');

function setup(role='admin') {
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
  for(const f of ['progress.js',...consoleFiles()]) vm.runInContext(fs.readFileSync(path.join(root,f),'utf8'),ctx);
  const run=(code)=>vm.runInContext(code,ctx);
  run(`ME={username:"u",role:${JSON.stringify(role)},server_name:"srv",version:"v0",capabilities:{}}; current="images"; renderCurrent=()=>{};`);
  run(`IMAGES=${JSON.stringify(IMAGES)}; FOLDERS=[{name:'Office',images:5}]; IMAGES_FOLDER=null;`);
  return {run,node};
}

const LEGACY='פורמט ישן — יש לקלוט מחדש';
const MISMATCH='מחיצה 3: האינדקס שנגזר מהקובץ אינו תואם למניפסט';
const base={os:'windows',folder:'Office',total_compressed_bytes:41.8e9,min_target_bytes:238e9,partitions:3,created:'2026-11-03T08:00:00Z',source_disk_bytes:256060514304};
const IMAGES=[
  {...base,id:'img_old',name:'Office 2021',description:'מעבדה 3',format_problem:'legacy_format',format_reason:LEGACY},
  {...base,id:'img_bad',name:'Windows 11 בסיס',format_problem:'index_mismatch',format_reason:MISMATCH},
  {...base,id:'img_new',name:'Office 2024',format_problem:null,format_reason:null},
  {...base,id:'img_nofield',name:'Office 2019'},                              // שרת שעוד לא חושף את השדה
  {...base,id:'img_reason_only',name:'Office 2016',format_reason:LEGACY},     // נוסח בלי קוד אינו סימון
];
const unesc=(s)=>s.replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
const menuOf=(cell)=>JSON.parse(unesc(/data-menu="([^"]*)"/.exec(cell)[1]));
const rowOf=(run,i)=>run(`imageRow(IMAGES[${i}]).cells`);

test('the list: a tag beside the name -- orange "פורמט ישן", red for a mismatched index -- with the server\'s sentence on hover', () => {
  const {run}=setup();
  assert.ok(rowOf(run,0)[1].includes(`<span title="${LEGACY}"><span class="pill warn">פורמט ישן</span></span>`),rowOf(run,0)[1]);
  assert.ok(rowOf(run,1)[1].includes(`<span title="${MISMATCH}"><span class="pill err">אימג&#39; פגום</span></span>`),rowOf(run,1)[1]);
});

test('the list: no field, a null field, or a sentence without a code -- no tag, and the row is as before', () => {
  const {run}=setup();
  for(const i of [2,3,4]) {
    const cells=rowOf(run,i);
    assert.doesNotMatch(cells[1],/pill|פורמט ישן|פגום/,`image ${i}`);
    const menu=menuOf(cells[8]);
    assert.deepEqual(menu[1],['הפץ',`deployImage('${IMAGES[i].id}')`],`image ${i}: deploy stays live`);
    assert.ok(!menu.some((m)=>/קלוט מחדש/.test(m[0])),`image ${i}: no recapture`);
  }
});

test('the row menu: deploy is switched off and says why; an admin gets "קלוט מחדש…"', () => {
  const {run}=setup();
  const old=menuOf(rowOf(run,0)[8]), bad=menuOf(rowOf(run,1)[8]);
  assert.deepEqual(old[1],['הפץ — לא זמין: פורמט ישן','','disabled']);
  assert.deepEqual(bad[1],["הפץ — לא זמין: אימג' פגום",'','disabled']);
  assert.deepEqual(old[2],['קלוט מחדש…',"recaptureImage('img_old')"]);
  assert.deepEqual(bad[2],['קלוט מחדש…',"recaptureImage('img_bad')"]);
  assert.ok(!old.some((m)=>/deployImage/.test(m[1])),'no live route to a round');
});

test('the row menu, deploy role: deploy is off, and there is no recapture (capture is admin-only)', () => {
  const {run}=setup('deploy');
  const old=menuOf(rowOf(run,0)[8]);
  assert.deepEqual(old[1],['הפץ — לא זמין: פורמט ישן','','disabled']);
  assert.ok(!old.some((m)=>/קלוט מחדש/.test(m[0])));
});

test('the drawer: tag in the chip row, an alert with icon + sentence + "קלוט מחדש", and the round button off with the reason', () => {
  const {run}=setup();
  const html=run(`imageDrawerHtml(IMAGES[0])`);
  assert.ok(html.includes(`<span class="n-chip w" title="${LEGACY}">פורמט ישן</span>`),'chip');
  const alert=/<div class="bar-warn fmt-alert warn" role="status">(.*?)<\/div>/.exec(html);
  assert.ok(alert,'the alert');
  assert.match(alert[1],/^<svg class="ui-icon"/,'icon first');
  assert.ok(alert[1].includes(`<b>${LEGACY}.</b>`),'the server\'s sentence, word for word');
  assert.match(alert[1],/השרת אינו מפיץ אותו\. קלטו אותו מחדש מאותו מחשב בנייה, ומחקו את זה אחרי שהחדש נכנס לספרייה\./);
  assert.ok(alert[1].includes(`<button class="btn sm" onclick="recaptureImage('img_old')">קלוט מחדש</button>`),'the action');
  assert.ok(html.includes(`<button class="btn primary" disabled title="${LEGACY}">פתח סבב עם אימג&#39; זה</button>`)
    || html.includes(`<button class="btn primary" disabled title="${LEGACY}">פתח סבב עם אימג' זה</button>`),'the round button is off, with the reason');
  assert.doesNotMatch(html,/openRoundWithImage/,'no live route to a round from the drawer');
  assert.ok(html.indexOf('fmt-alert')<html.indexOf('class="acts"'),'the alert sits above the actions');
});

test('the drawer: a mismatched index is the same pattern in red, with its own sentence', () => {
  const {run}=setup();
  const html=run(`imageDrawerHtml(IMAGES[1])`);
  assert.ok(html.includes(`<span class="n-chip d" title="${MISMATCH}">אימג&#39; פגום</span>`),'chip');
  assert.ok(html.includes('<div class="bar-warn fmt-alert err" role="status">'));
  assert.ok(html.includes(`<b>${MISMATCH}.</b>`));
  assert.ok(html.includes(`onclick="recaptureImage('img_bad')">קלוט מחדש</button>`));
  assert.doesNotMatch(html,/openRoundWithImage/);
});

test('the drawer, deploy role: the alert explains, without a button the user cannot use', () => {
  const {run}=setup('deploy');
  const html=run(`imageDrawerHtml(IMAGES[0])`);
  assert.ok(html.includes('fmt-alert warn'));
  assert.match(html,/קליטה מחדש נעשית בידי מנהל המערכת\./);
  assert.doesNotMatch(html,/recaptureImage|openRoundWithImage/);
});

test('the drawer: an image without the field has no chip, no alert, and a live round button', () => {
  const {run}=setup();
  for(const i of [2,3,4]) {
    const html=run(`imageDrawerHtml(IMAGES[${i}])`);
    assert.doesNotMatch(html,/fmt-alert|פורמט ישן|recaptureImage/,`image ${i}`);
    assert.ok(html.includes(`onclick="openRoundWithImage('${IMAGES[i].id}')"`),`image ${i}`);
  }
});

test('above the table: one image -- its name, the sentence and the button; several -- a count, and the way to the row menu', () => {
  const {run}=setup();
  const one=run(`imagesFormatBanner([IMAGES[0],IMAGES[2]])`);
  assert.ok(one.includes('<div class="bar-warn fmt-alert warn" role="status">'),one);
  assert.ok(one.includes(`<b><bdi dir="rtl">Office 2021</bdi></b>: ${LEGACY}.`),one);   // isolated, RTL like the table: the colon stays after the name
  assert.ok(one.includes(`onclick="recaptureImage('img_old')">קלוט מחדש</button>`),one);
  const many=run(`imagesFormatBanner(IMAGES)`);
  assert.ok(many.includes('fmt-alert err'),'a damaged image makes the bar red');
  assert.ok(many.includes(`<b>2 אימג'ים אינם מופצים</b> עד שייקלטו מחדש.`),many);
  assert.doesNotMatch(many,/<button/,'which image the button would capture is not a guess');
  assert.equal(run(`imagesFormatBanner([IMAGES[2],IMAGES[3],IMAGES[4]])`),'','nothing to say');
  assert.ok(run(`imagesFilesCard()`).includes('fmt-alert'),'the bar is on the page');
});

test('the round window: the image is in the list, disabled, with the reason', () => {
  const {run}=setup();
  run(`ROOM={round:null,machines:[],disk_floor:null}; MACHINES=[]; DEPLOY.form.folder='Office';`);
  const html=run('roomNewWindow(roomMachines())');
  assert.match(html,new RegExp(`<option value="img_old" disabled>Office 2021[^<]* — לא ניתן לפרוס: ${LEGACY}</option>`));
  assert.match(html,new RegExp(`<option value="img_bad" disabled>[^<]* — לא ניתן לפרוס: ${MISMATCH}</option>`));
  assert.match(html,/<option value="img_new">Office 2024 · נכנס לדיסק מ-\u2066238 GB\u2069<\/option>/);
  assert.match(html,/<option value="img_nofield">Office 2019 · נכנס לדיסק מ-\u2066238 GB\u2069<\/option>/,'no field → not blocked');
});

test('the overview: the server says how many images it will not deploy; an unread list says nothing', () => {
  const {run}=setup();
  run(`HOME={net:[],nodes:[],err:{}}; HEALTH=[]; MACHINES=[]; SHRINK_RECORDS=[];`);
  let html=run('homeAttention()');
  assert.ok(html.includes(`<b>אימג' אחד בפורמט ישן</b> — אינו מופץ עד שייקלט מחדש.`),html);
  assert.ok(html.includes(`<b>אימג' אחד פגום</b> — אינו מופץ; יש לקלוט אותו מחדש.`),html);
  assert.ok(html.includes(`onclick="selectPageById('images')">לאימג&#39;ים</button>`)||html.includes(`onclick="selectPageById('images')">לאימג'ים</button>`),html);
  run(`IMAGES=IMAGES.concat([{id:'img_old2',name:'x',format_problem:'legacy_format'}])`);
  assert.ok(run('homeAttention()').includes(`<b>2 אימג'ים בפורמט ישן</b> — אינם מופצים עד שייקלטו מחדש.`));
  run(`IMAGES=null`);
  assert.doesNotMatch(run('homeAttention()'),/פורמט ישן|פגום/);
});

test('the server\'s sentence is what is shown; without one the code has a fallback, and an unknown code is still blocked', () => {
  const {run}=setup();
  assert.equal(run(`imageFormatReason({format_problem:'legacy_format'})`),LEGACY);
  assert.equal(run(`imageFormatReason({format_problem:'legacy_format',format_reason:'נוסח אחר'})`),'נוסח אחר');
  assert.equal(run(`imageDeployBlock({format_problem:'something_new'})`),"האימג' אינו ניתן להפצה");
  assert.equal(run(`imageFormatTag({format_problem:'something_new'})[2]`),'לא ניתן להפצה');
  assert.equal(run(`imageFormatProblem({format_problem:''})`),null);
  assert.equal(run(`imageFormatProblem(null)`),null);
  assert.equal(run(`imageDeployBlock({})`),null);
});

test('"קלוט מחדש" opens the ordinary capture window with the old image\'s name, description and folder, from the same builder', () => {
  const {run}=setup();
  run(`var REC=null; openCapture=(mac,pre)=>{REC={mac,pre};return Promise.resolve();}; closeDrawer=()=>{};
       CAPTURE_TASKS=[{id:'t1',type:'capture',state:'done',image_id:'img_old',mac:'aa:bb:cc:00:00:01'}];`);
  run(`recaptureImage('img_old')`);
  assert.deepEqual(JSON.parse(run('JSON.stringify(REC)')),{mac:'aa%3Abb%3Acc%3A00%3A00%3A01',pre:{name:'Office 2021',description:'מעבדה 3',folder:'Office'}});
  run(`REC=null; recaptureImage('img_bad')`);
  assert.equal(run('REC.mac'),'','no capture task on record → the builder is not guessed');
});

test('"קלוט מחדש" is admin-only', () => {
  const {run}=setup('deploy');
  run(`var REC=null; openCapture=(mac,pre)=>{REC={mac,pre};return Promise.resolve();}; closeDrawer=()=>{};`);
  run(`recaptureImage('img_old')`);
  assert.equal(run('REC'),null);
});
