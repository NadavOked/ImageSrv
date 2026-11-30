// #3168: "זריקות בגלים" במגירת המכונה מראה גם מה שהמקלט איבד בגל חתיכות -- נטישות, תור הקלט של המעבד והכרטיס -- ליד מונה הקרנל.
// עיקרון 5: ערך שלא נמדד כתוב "לא נמדד", ו-0 כתוב 0. השרת שולח null או 0, והמסך חייב להבדיל ביניהם.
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
      createElement:()=>{let text='';return {set textContent(v){text=String(v)},get innerHTML(){return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}}},
      documentElement:{setAttribute(){},getAttribute:()=>'rtl'},addEventListener(){},removeEventListener(){},body:{appendChild(){}}},
    window:{addEventListener(){},matchMedia:()=>({matches:false}),open(){}},localStorage:{getItem:()=>null,setItem(){}},CSS:{escape:x=>x},
    setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){},
    fetch:async()=>({status:200,ok:true,headers:{get:()=>null},json:async()=>({ok:true})})});
  vm.runInContext(fs.readFileSync(path.join(root,'progress.js'),'utf8'),ctx); vm.runInContext(consoleJs(),ctx);
  return (code)=>vm.runInContext(code,ctx);
}
const J=JSON.stringify;
const AT='2026-11-23T21:37:00Z';
const html=(run,rows)=>run(`waveDropsHtml(${J(rows)})`);

test('a chunk wave shows the abandoned chunks, the CPU queue and the card beside the kernel counter', () => {
  const out=html(setup(),[{at:AT,rcvbuf:731715,inerrors:731715,abandoned:512,softnet:7,nic:3}]);
  assert.match(out,/rcvbuf 731715/);
  assert.match(out,/חתיכות נטושות 512/);
  assert.match(out,/תור המעבד 7/);
  assert.match(out,/הכרטיס 3/);
});

test('0 is said as 0 and a counter that was not read is "לא נמדד" -- never 0', () => {
  const run=setup();
  const quiet=html(run,[{at:AT,rcvbuf:0,inerrors:0,abandoned:0,softnet:0,nic:0}]);
  assert.match(quiet,/חתיכות נטושות 0/); assert.match(quiet,/הכרטיס 0/);
  assert.ok(!quiet.includes('לא נמדד'),'a quiet receiver is not "not measured"');
  const unread=html(run,[{at:AT,rcvbuf:0,inerrors:0,abandoned:0,softnet:0,nic:null}]);
  assert.match(unread,/הכרטיס לא נמדד/); assert.match(unread,/תור המעבד 0/);
  const nothing=html(run,[{at:AT,rcvbuf:null,inerrors:null,abandoned:null,softnet:null,nic:null}]);
  assert.equal(nothing.match(/לא נמדד/g).length,5,'all five counters say it');
  // a wave from before the chunk fields: absent is not 0 either
  const old=html(run,[{at:AT,rcvbuf:5,inerrors:5}]);
  assert.match(old,/rcvbuf 5/); assert.match(old,/חתיכות נטושות לא נמדד/);
});

test('no row and a list that was not read keep their own words', () => {
  const run=setup();
  assert.match(html(run,[]),/לא היה בגל/);
  assert.match(run('waveDropsHtml(null)'),/לא נקרא/);
});
