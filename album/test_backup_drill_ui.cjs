const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

function loadAdmin(lang){
 const uk=lang==='uk';
 const stub=()=>{const el={textContent:'',innerHTML:'',value:'',href:'',hidden:false,open:false,disabled:false,dataset:{},style:{},
  classList:{add(){},remove(){},toggle(){},contains(){return false}},
  addEventListener(){},removeEventListener(){},setAttribute(){},getAttribute(){return ''},removeAttribute(){},
  replaceChildren(){},append(){},prepend(){},focus(){},blur(){},click(){},close(){},showModal(){},
  closest(){return null},querySelector:()=>stub(),querySelectorAll:()=>[],elements:{}};return el};
 const ctx={
  console,URL,URLSearchParams,Intl,Date,Math,Number,String,Boolean,Array,Object,JSON,Map,Set,RegExp,Error,Promise,
  setTimeout:()=>1,clearTimeout(){},setInterval:()=>1,clearInterval(){},
  fetch:async()=>({ok:false,status:401,json:async()=>({})}),
  location:{pathname:uk?'/admin-uk.html':'/admin.html',search:'',hash:'',origin:'http://localhost:8770',assign(){}},
  document:{documentElement:{lang},body:stub(),querySelector:()=>stub(),querySelectorAll:()=>[],createElement:()=>stub(),addEventListener(){}},
  history:{replaceState(){}},
  localStorage:{getItem(){return null},setItem(){},removeItem(){}},
  sessionStorage:{getItem(){return null},setItem(){},removeItem(){}},
  addEventListener(){},
 };
 ctx.window=ctx;ctx.globalThis=ctx;
 vm.createContext(ctx);
 for(const f of ['locale-data.js','locale.js',uk?'admin.uk.js':'admin.js'])
  vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);
 return ctx;
}

for(const lang of ['en','uk']){
 test(lang+' drillSummary trusts server fresh flag for 90-day and new-folder checks',()=>{
  const {drillSummary}=loadAdmin(lang);
  const pending=drillSummary({});
  const freshCheck={at:'2026-12-10T10:00:00Z',current:false,fresh:true,state:'passed',checks:[]};
  assert.match(drillSummary({drill:freshCheck}),/2026/);
  assert.ok(!drillSummary({drill:freshCheck}).includes(pending));
  const staleOrNewFolder={at:'2026-12-10T10:00:00Z',current:false,fresh:false,state:'passed',checks:[]};
  assert.ok(drillSummary({drill:staleOrNewFolder}).startsWith(pending));
 });
}
