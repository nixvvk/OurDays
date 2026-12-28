'use strict';
// "Photos to decide" on the admin page: a photo that stays says why. The answers themselves: test_trip_answers.py.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const dist=name=>fs.readFileSync(path.join(__dirname,'dist',name),'utf8');

function page(lang,answer){
 const alert={textContent:'',scrollIntoView(){}},toasts=[];
 const box={hidden:false,inert:false,innerHTML:'',addEventListener(){},replaceChildren(){},focus(){},querySelector:()=>alert,querySelectorAll:()=>[]};
 const other={hidden:true,textContent:'',open:false};
 const ctx={navigation:0,homesState:null,clearHomesPreview(){},tabSignal(){},esc:String,fmt:d=>d.slice(0,10),toast:t=>toasts.push(t),isAbortError:()=>false,
  $:s=>s==='#trip-decisions'?box:other,window:{},document:{documentElement:{lang},querySelector:()=>({}),addEventListener(){},querySelectorAll:()=>[]},
  Intl,location:{pathname:'/admin',search:'',hash:''},localStorage:{getItem:()=>null,setItem(){}},navigator:{language:lang}};
 ctx.api=async url=>{
  if(!url.endsWith('/apply'))return {offset:0,limit:12,total:0,suggestedCount:0,version:'v',rows:[]};
  if(answer.error)throw Object.assign(Error(ctx.Locale.error(answer.error)),{status:400,body:answer});
  return answer;
 };
 vm.createContext(ctx);
 const code=require('./admin_scripts.cjs').readAdminSource(lang),from=code.indexOf('const tripQueuePath'),to=code.indexOf('async function loadHomes()');
 assert.ok(from>0&&to>from);
 vm.runInContext(dist('locale-data.js')+dist('locale.js')+';var Locale=window.Locale;'+code.slice(from,to),ctx);
 return {ctx,alert,toasts};
}
const MIXED='This trip is not an event of its own yet: its photos are still together with photos from home. Open Homes and trips and preview the changes first.';
for(const lang of ['en','uk']){
 test(lang+' Add all names the days that stayed and the reason once',async()=>{
  const row=date=>({photo:'upload-'+date,date,error:MIXED});
  const {ctx,alert,toasts}=page(lang,{changed:3,skipped:3,problems:[row('2018-03-01T12:00:00'),row('2018-03-01T13:00:00'),row('2018-03-04T09:00:00')]});
  await ctx.loadTripQueue();
  await ctx.answerTrip({all:true});
  assert.match(toasts[0],/3.*3/);
  assert.match(alert.textContent,lang==='uk'?/^2018-03-01, 2018-03-04: Ця поїздка ще не є окремою подією/:/^2018-03-01, 2018-03-04: This trip is not an event of its own yet/);
 });
 test(lang+' one refused answer shows its reason',async()=>{
  const {ctx,alert}=page(lang,{error:MIXED,problems:[{photo:'upload-q',date:'2018-03-01',error:MIXED}]});
  await ctx.loadTripQueue();
  await ctx.answerTrip({photo:'upload-q',choice:'m1'});
  assert.match(alert.textContent,lang==='uk'?/разом із фото з дому/:/together with photos from home/);
 });
}
