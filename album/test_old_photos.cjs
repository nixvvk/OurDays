// Sort imports: which pictures an administrator can move to Old photos, and what the page sends for them.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
for(const lang of ['en','uk'])test(lang+' a print that kept the day of its second photograph goes to Old photos with the others',async()=>{
 const page=fs.readFileSync(`dist/admin${lang==='uk'?'.uk':''}.js`,'utf8'),calls=[],asked=[];
 const take=(from,to)=>{const a=page.indexOf(from);assert.ok(a>=0,from);return page.slice(a,page.indexOf(to,a)+to.length)};
 const ctx={held:{},heldPeople:new Map([['g',new Set(['ben'])]]),heldSelected:new Set(),HeldNames:{sent:()=>({})},printLoaded:()=>true,
  askAdmin:async(...said)=>asked.push(said[3]),heldRun:work=>work(),heldAddResult:()=>'',toast(){},load:async()=>{},
  api:async(path,sent)=>{calls.push(JSON.parse(JSON.stringify(sent)));return {added:sent.photos.length}}};
 vm.runInNewContext(take('function archiveChoice(','}\n')+take('function archiveButton(','}\n')+take('async function addOldPhotos(','\n}\n'),ctx);
 const guessed={id:'g',date:'',guess:'2025-08-26T10:00:00',archiveProof:'one'},dated={id:'d',date:'2019-12-21',archiveProof:'two'};
 assert.deepEqual([guessed,dated,{...guessed,private:true},{id:'x',date:''}].map(p=>[!!ctx.archiveChoice(p),!!ctx.archiveButton(p)]),
  [[true,true],[true,false],[false,false],[false,false]]);
 await ctx.addOldPhotos([guessed,dated],true);
 assert.deepEqual(calls,[{oldPhotos:true,photos:[{photo:'g',members:['ben'],differentPhoto:true,printProof:'one'},
  {photo:'d',members:[],differentPhoto:true,printProof:'two',ignoreCaptureDate:true}]}]);
 assert.match(asked[0],lang==='uk'?/Рік невідомий/:/Year unknown/);
 await ctx.addOldPhotos([guessed,{...dated,private:true}],true);assert.equal(calls.length,1);
});
