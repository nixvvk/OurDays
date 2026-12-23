// Sort imports: names the album suggests are filled in once, marked, and named to the server as its own.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
const labels=new Map([['anna','Anna'],['ben','Ben'],['leo','<Leo>']]);
const photo=(id,names,more={})=>({id,date:'2020-05-01T10:00:00',suggested:[],...(names?{names:{confirmed:[],sure:[],maybe:[],others:0,...names}}:{}),...more});
function page(unsure,lang='en'){
 const ctx={esc:v=>String(v).replace(/</g,'&lt;'),heldKind:'all',privateTab:()=>false,archiveChoice:()=>false,heldEligible:p=>!p.private,drawn:0,calls:[],asked:[],
  heldSelected:new Set(),heldPeople:new Map(),heldChecked:new Map(),toast(){},load:async()=>{},heldRun:work=>work(),
  askAdmin:async(...words)=>{ctx.asked.push(words[3]);return true},held:{offset:0,filtered:3,page:48,unsure},document:{querySelectorAll:()=>[]},updateHeld(){ctx.drawn++}};
 ctx.api=async(path,payload)=>{ctx.calls.push(JSON.parse(JSON.stringify(payload)));return {added:payload.photos.length}};
 const script=name=>fs.readFileSync(`dist/${name}${lang==='uk'?'.uk':''}.js`,'utf8');
 vm.runInNewContext(script('admin-held-names')+script('admin-held-dates')+';this.Names=HeldNames',ctx);
 ctx.who=id=>[...(ctx.heldPeople.get(id)||[])];
 ctx.sent=id=>JSON.parse(JSON.stringify(ctx.Names.sent(id)));
 ctx.Names.fill(labels);
 return ctx;
}
test('sure and confirmed names are filled in, unsure ones are only shown',()=>{
 const p=photo('a',{confirmed:['anna'],sure:['ben'],maybe:['leo'],others:1}),ctx=page([p,photo('b'),photo('c',{maybe:['ben'],others:1})]);
 assert.deepEqual(ctx.who('a'),['anna','ben']);
 assert.deepEqual(ctx.sent('a'),{suggested:['ben']},'a name confirmed by a person is not a suggestion');
 assert.equal(ctx.heldPeople.has('b')||ctx.heldPeople.has('c'),false);
 const note=ctx.Names.note(p,labels);
 for(const words of ['Named in Confirm people · Anna','Suggested by the album, please check · Ben','Perhaps also, not filled in · &lt;Leo>','Faces without a sure name · 1'])assert.ok(note.includes(words),words);
 assert.equal(ctx.Names.note(photo('b'),labels),'');
});
test('names that came with the photo are kept beside the suggestion',()=>{
 const ctx=page([photo('a',{sure:['ben','anna']},{suggested:['anna','gone']})]);
 assert.deepEqual(ctx.who('a').sort(),['anna','ben']);
 assert.deepEqual(ctx.sent('a'),{suggested:['ben']});
});
test('a name taken out stays out, and given again it is the choice of a person',()=>{
 const ctx=page([photo('a',{sure:['ben']})]),who=ctx.heldPeople.get('a');
 who.delete('ben');ctx.Names.update();
 ctx.held={...ctx.held,unsure:[photo('a',{sure:['ben']})]};ctx.Names.fill(labels);   // the list was loaded again
 assert.deepEqual(ctx.who('a'),[]);
 who.add('ben');ctx.Names.update();
 assert.deepEqual(ctx.sent('a'),{});
});
test('a photo that was named by hand is left alone, an unknown name is not filled in',()=>{
 const ctx=page([photo('a',{sure:['gone']}),photo('b')]);
 assert.equal(ctx.heldPeople.has('a'),false);
 ctx.heldPeople.set('b',new Set(['anna']));
 ctx.held.unsure[1]=photo('b',{sure:['ben']});ctx.Names.fill(labels);   // read in the meantime
 assert.deepEqual(ctx.who('b'),['anna']);assert.deepEqual(ctx.sent('b'),{});
});
test('one button selects the photos with suggested names, one adds them, and only then is anything sent',async()=>{
 const ctx=page([photo('a',{sure:['ben']}),photo('b'),photo('c',{sure:['anna','ben']})]);
 assert.ok(ctx.heldToolbar(labels).includes('Select photos with suggested names (2)'));
 ctx.Names.pick();assert.deepEqual([...ctx.heldSelected],['a','c']);assert.equal(ctx.calls.length,0);assert.equal(ctx.drawn,1);
 ctx.heldPeople.get('c').delete('ben');ctx.Names.update();
 await ctx.addHeldSelection();
 assert.match(ctx.asked[0],/Photos with names suggested by the album · 2\nCheck these names/);
 assert.deepEqual(ctx.calls[0].photos.map(p=>[p.photo,p.members,p.suggested]),[['a',['ben'],['ben']],['c',['anna'],['anna']]]);
 ctx.Names.update();assert.deepEqual(ctx.sent('a'),{},'an added photo is forgotten');
});
test('without a suggestion nothing is said and nothing new is sent',async()=>{
 const ctx=page([photo('a')]);
 assert.ok(!ctx.heldToolbar(labels).includes('data-held-own'));
 ctx.heldSelected.add('a');ctx.heldPeople.set('a',new Set(['ben']));
 await ctx.addHeldSelection();
 assert.equal('suggested' in ctx.calls[0].photos[0],false);assert.ok(!ctx.asked[0].includes('suggested by the album'));
});
test('the Ukrainian page has every sentence',async()=>{
 const p=photo('a',{confirmed:['anna'],sure:['ben'],maybe:['leo'],others:1}),ctx=page([p],'uk');
 ctx.Names.pick();await ctx.addHeldSelection();
 const said=ctx.Names.note(p,labels)+ctx.heldToolbar(labels)+ctx.asked[0];
 for(const words of ['Suggested','Perhaps','Faces','Named in','Select photos','Photos with','Check these'])assert.ok(!said.includes(words),words);
});
