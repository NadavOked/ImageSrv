// #4654: a disk failure recorded "לא סווג" (cause=unclassified: the agent reported a failed target and the kernel
// said nothing the server can name) is shown with the next step, never as the bare words -- in the drawer tooltip,
// the machine drawer's red note and the red-disks table. Known causes keep their words.
// so a new one with no Hebrew fails by name. The maps themselves: tests/test_reasons_he_1861.py.
const {consoleFiles} = require('./console_src.cjs');
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const repo=path.resolve(__dirname,'..');
const root=path.join(repo,'server/static');

function setup() {
  const el=()=>({value:'',textContent:'',innerHTML:'',hidden:false,dataset:{},style:{},classList:{add(){},remove(){},toggle(){},contains:()=>false},
    setAttribute(){},removeAttribute(){},addEventListener(){},removeEventListener(){},querySelector:()=>null,querySelectorAll:()=>[],closest:()=>null,focus(){}});
  const doc={querySelector:()=>el(),querySelectorAll:()=>[],getElementById:()=>el(),
    createElement:()=>el(),documentElement:{setAttribute(){},getAttribute:()=>'rtl'},addEventListener(){},body:{appendChild(){}}};
  const ctx=vm.createContext({console,URLSearchParams,URL,Date,Set,Map,Number,Math,JSON,Promise,String,Array,Object,RegExp,encodeURIComponent,decodeURIComponent,
    document:doc,window:{addEventListener(){},matchMedia:()=>({matches:false}),open(){}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({})})});
  for(const f of ['progress.js',...consoleFiles(),'branches.js']) vm.runInContext(fs.readFileSync(path.join(root,f),'utf8'),ctx);
  return (code)=>vm.runInContext(code,ctx);
}
const run=setup();

const fail=(cause,extra={})=>({id:9,session_id:'r1',mac:'aa:bb:cc:dd:ee:01',dev:'sdb',serial:'S1',port:2,disk_number:2,ata_port:3,at:'2026-12-02T16:59:00Z',cause,error:null,ata_log:[],...extra});

test('an unclassified failure says what to do and how the mark goes away', () => {
  const t=run(`failureCauseText(${JSON.stringify(fail('unclassified'))})`);
  assert.match(t,/בדוק SMART/);
  assert.match(t,/מתנקה בכתיבה מוצלחת/);
  assert.match(t,/"נקה"/);
  assert.notEqual(t.trim(),'לא סווג');
});

test('known causes keep their words', () => {
  assert.equal(run(`failureCauseText(${JSON.stringify(fail('disk'))})`),'הדיסק');
  assert.equal(run(`failureCauseText(${JSON.stringify(fail('cable',{port:3}))})`),'כבל/חריץ SATA 2');
  assert.equal(run(`failureCauseText(${JSON.stringify(fail('removed'))})`),'המגירה נשלפה');
});
