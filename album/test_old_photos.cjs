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
for(const lang of ['en','uk'])test(lang+' a list that is out of date is shown anew and the ticks stay',async()=>{
 const page=fs.readFileSync(`dist/admin${lang==='uk'?'.uk':''}.js`,'utf8'),said=[];let loads=0;
 const a=page.indexOf('async function heldRun('),panel={inert:false,setAttribute(){},removeAttribute(){}};
 const ctx={$:()=>panel,toast:text=>said.push(text),load:async()=>{loads++},heldSelected:new Set(['p'])};
 const more=fs.readFileSync(`dist/admin-held-dates${lang==='uk'?'.uk':''}.js`,'utf8');
 vm.runInNewContext(page.slice(a,page.indexOf('\n}\n',a)+3)+more.slice(more.indexOf('async function heldRefused(')),ctx);
 const fail=status=>()=>{throw Object.assign(Error('told by the album'),{status})};
 await ctx.heldRun(fail(409));assert.equal(loads,1);assert.match(said[0],lang==='uk'?/Вибране збережено/:/selection is kept/);
 await ctx.heldRun(fail(400));assert.equal(loads,1);assert.equal(said[1],'told by the album');
 ctx.load=async()=>{throw Error('offline')};await ctx.heldRun(fail(409));assert.equal(said[2],'told by the album');
 assert.deepEqual([[...ctx.heldSelected],panel.inert],[['p'],false]);
});
test('a suggested name that the album has taken back leaves the card, the choice of a person stays',()=>{
 const code=fs.readFileSync('dist/admin-held-names.js','utf8'),labels=new Map([['anna','Anna'],['ben','Ben'],['eva','Eva']]);
 const card=(id,sure)=>({id,names:{confirmed:[],sure,maybe:[],others:0}});
 const ctx={held:{unsure:[card('a',['anna']),card('b',['anna']),card('c',['anna'])]},heldPeople:new Map(),heldEligible:()=>true,document:{querySelectorAll:()=>[]}};
 vm.runInNewContext(code+';this.names=HeldNames',ctx);ctx.names.fill(labels);
 ctx.heldPeople.get('b').add('ben');
 ctx.held={unsure:[card('a',['eva']),card('b',['eva']),card('c',['anna'])]};ctx.names.fill(labels);
 assert.deepEqual(['a','b','c'].map(id=>[...ctx.heldPeople.get(id)]),[['eva'],['ben'],['anna']]);
 assert.deepEqual(JSON.parse(JSON.stringify(['a','b','c'].map(id=>ctx.names.sent(id)))),[{suggested:['eva']},{},{suggested:['anna']}]);
});
