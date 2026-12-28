// Sort imports: dates typed for photos without one stay, and the selected photos are added together with them.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
function page(lang='en',photos){
 const fields={},selectBtn={focused:false,focus(){this.focused=true}},ctx={esc:String,heldKind:'all',privateTab:()=>false,archiveChoice:()=>false,heldEligible:()=>true,
  heldSelected:new Set(),heldPeople:new Map(),heldChecked:new Map(),calls:[],toast(){},load:async()=>{},heldRun:work=>work(),
  askAdmin:async()=>true,held:{offset:0,filtered:3,page:48,unsure:photos||[{id:'a',date:''},{id:'b',date:''},{id:'c',date:'2020-05-01T10:00:00'}]},
  document:{querySelector:key=>{const m=key.match(/data-held="(\w+)"/);if(m)return fields[m[1]]||=({value:''});return key==='[data-held-select]'?selectBtn:null}}};
 ctx.api=async(path,payload)=>{ctx.calls.push({path,payload:JSON.parse(JSON.stringify(payload))});return {added:payload.photos.length}};
 const script=name=>fs.readFileSync(`dist/${name}${lang==='uk'?'.uk':''}.js`,'utf8');
 vm.runInNewContext(script('admin-held-names')+script('admin-held-dates')+';this.Dates=HeldDates;this.Names=HeldNames',ctx);
 const field=(value,id)=>({value,matches:key=>key===(id?'[data-held-date]':'[data-held-date-all]'),closest:()=>({dataset:{held:id}})});
 return {ctx,fields,selectBtn,type:(value,id)=>ctx.Dates.change(field(value,id))};
}
test('a typed date stays when the list is drawn again',()=>{
 const {ctx,type}=page(),[a,b,c]=ctx.held.unsure;
 assert.equal(type('2024-06-02','a'),true);type('2024-06-03','b');
 // One photo is added: the others come back from the server as new objects without a date.
 ctx.held={...ctx.held,unsure:[{id:'b',date:''},c]};
 assert.match(ctx.Dates.field(ctx.held.unsure[0]),/value="2024-06-03"/);
 assert.equal(ctx.Dates.of(ctx.held.unsure[0]),'2024-06-03');
 assert.equal(ctx.Dates.field(c),'');
 assert.equal(ctx.Dates.of(undefined),'');
 type('','b');assert.equal(ctx.Dates.missing({id:'b',date:''}),true);
 ctx.Dates.clear();assert.equal(ctx.Dates.of(a),'');
});
test('one date goes to the selected photos without a date only',()=>{
 const {ctx,fields,type}=page();
 ctx.heldSelected.add('a');ctx.heldSelected.add('c');
 type('2024-06-02');
 assert.deepEqual(['a','b','c'].map(id=>ctx.Dates.typed(id)),['2024-06-02',undefined,undefined]);
 assert.equal(fields.a.value,'2024-06-02');
 // While a year is being typed the field is empty or far away. Dates already given stay.
 for(const half of ['','0002-06-02','2999-01-01']){type(half);assert.equal(ctx.Dates.typed('a'),'2024-06-02')}
 assert.equal(ctx.Dates.change({matches:()=>false}),false);
});
test('the selected photos are added together with the typed dates',async()=>{
 const {ctx,type}=page();
 for(const id of ['a','b','c']){ctx.heldSelected.add(id);ctx.heldPeople.set(id,new Set(['ben']))}
 type('2024-06-02','a');
 await ctx.addHeldSelection();assert.equal(ctx.calls.length,0,'a photo without a date holds the group back');
 type('2024-06-02');await ctx.addHeldSelection();
 assert.equal(ctx.calls[0].path,'/api/admin/held/add-many');
 assert.deepEqual(ctx.calls[0].payload.photos.map(p=>[p.photo,p.date,p.members]),
  [['a','2024-06-02',['ben']],['b','2024-06-02',['ben']],['c',undefined,['ben']]]);
});
test('the text beside the button names what is missing',()=>{
 const {ctx,type}=page(),all=ctx.held.unsure;for(const p of all)ctx.heldSelected.add(p.id);
 const says=(people,archive=false,waiting=false)=>ctx.heldMissing(all,waiting,archive,people);
 assert.equal(says(3),'Still need a date · 2. Still need people · 3.');
 assert.match(says(0,true),/^“Add to Old photos” is ready: it needs no date and no names\. Still need a date · 2\.$/);
 type('2024-06-02');
 assert.equal(says(1),'Still need people · 1.');assert.equal(says(0),'');assert.equal(says(0,true),'');
 assert.match(says(0,false,true),/^Wait/);
});
for(const lang of ['en','uk'])test(lang+' the field for all appears only when a photo needs a date',()=>{
 const words=lang==='uk'?'Дата знімання для всіх вибраних фото без дати':'Capture date for every selected photo without one';
 assert.ok(page(lang).ctx.heldToolbar(new Map()).includes(words));
 assert.ok(!page(lang,[{id:'c',date:'2020-05-01'},{id:'d',date:'',printProof:'x'}]).ctx.heldToolbar(new Map()).includes(words));
});
test('private photos can be ticked to set them aside, and hold back adding until each is confirmed',async()=>{
 const {ctx}=page('en',[{id:'a',date:'2020-05-01',private:true},{id:'b',date:'2020-05-01',private:true},{id:'c',date:'2020-05-01'}]);
 ctx.heldEligible=p=>!p.private||ctx.heldChecked.has(p.id);
 for(const id of ['a','b','c']){ctx.heldSelected.add(id);ctx.heldPeople.set(id,new Set(['ben']))}
 const says=()=>ctx.heldMissing(ctx.held.unsure,false,false,0);
 assert.match(says(),/^Not confirmed as safe · 2\. You can set the selection aside\./);
 await ctx.addHeldSelection();assert.equal(ctx.calls.length,0,'nothing is added while a private photo is not confirmed');
 ctx.heldChecked.set('a','proof');assert.match(says(),/^Not confirmed as safe · 1\./);
 ctx.heldChecked.set('b','proof');assert.equal(says(),'');
});
for(const lang of ['en','uk'])test(lang+' the selection has a button for the private photos of the page',()=>{
 assert.ok(page(lang).ctx.heldToolbar(new Map()).includes('data-held-private hidden>'+(lang==='uk'?'Вибрати приватні фото':'Select private photos')));
 const src=fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8');
 assert.match(src,/\[data-held-private\]'\)\)\{held\.unsure\.filter\(p=>!heldEligible\(p\)\)/);
 assert.match(src,/\[data-held-many\]'\)\.disabled=[^;]*!heldEligible\(p\)/);
});
for(const [lang,label,btnLabel] of [
 ['en','Date is a guess: saved on 3 May 2026','Accept guessed dates (2)'],
 ['uk','Дата приблизна: збережено 3 травня 2026','Прийняти приблизні дати (2)'],
])test(lang+' guessed-date cards show saved date, pre-fill input, allow edits, and accept group in one click',async()=>{
 const photos=[
  {id:'g1',date:'',guess:'2026-05-03T14:25:00',names:{confirmed:[],sure:['ben'],maybe:[],others:0}},
  {id:'g2',date:'',guess:'2026-05-03T15:00:00',names:{confirmed:['ben'],sure:[],maybe:[],others:0}},
  {id:'g3',date:'',guess:'2026-05-03T16:00:00'},
  // A look-alike needs its own decision: one click for the whole group must not take it.
  {id:'g4',date:'',guess:'2026-05-03T17:00:00',twin:{photo:'x'},names:{confirmed:['ben'],sure:[],maybe:[],others:0}},
 ];
 const {ctx,selectBtn,type}=page(lang,photos);
 ctx.Locale={locale:lang==='uk'?'uk-UA':'en-GB'};
 ctx.Names.fill(new Map([['ben','Ben']]));
 const html=ctx.Dates.field(photos[0]);
 assert.ok(html.includes(label),html);
 assert.ok(html.includes('value="2026-05-03"'),html);
 assert.equal(ctx.Dates.missing(photos[0]),false);
 assert.equal(ctx.Dates.of(photos[0]),'2026-05-03');
 assert.ok(ctx.heldToolbar(new Map([['ben','Ben']])).includes(btnLabel));
 // Editing g2 to another day keeps g1's guessed day and submits both in one click.
 type('2026-04-28','g2');
 await ctx.acceptGuessedDates();
 assert.equal(ctx.calls.length,1);
 assert.equal(ctx.calls[0].path,'/api/admin/held/add-many');
 assert.deepEqual(ctx.calls[0].payload.photos.map(p=>[p.photo,p.date,p.members]),[
  ['g1','2026-05-03',['ben']],
  ['g2','2026-04-28',['ben']],
 ]);
 assert.equal(selectBtn.focused,true);
});

for(const lang of ['en','uk'])test(lang+' Sort imports keeps one focus stop per picture, allows Cmd/Ctrl-click, and moves focus after Set aside',()=>{
 const src=fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8');
 // Single focus stop: the <a> around a held thumbnail has no duplicate tabindex="0" on its <img>.
 const linkLine=src.match(/<a href="\$\{esc\(p\.full\)\}"[^>]*><img [^>]*data-full="\$\{esc\(p\.full\)\}"[^>]*><\/a>/);
 assert.ok(linkLine,'held card thumbnail link exists');
 assert.ok(!linkLine[0].includes('tabindex='),'held thumbnail img has no duplicate focus stop');
 // Click handler lets Cmd/Ctrl-click open the file; keydown Enter on <a> opens the viewer.
 assert.match(src,/if\(ev\.metaKey\|\|ev\.ctrlKey\|\|ev\.shiftKey\|\|ev\.altKey\|\|ev\.button\)return;/);
 assert.match(src,/const link=ev\.target\?\.matches\?\.\('a'\)\?ev\.target:null;/);
 // Set aside moves focus to the next card or to #admin-held h2 after heldRun clears panel.inert.
 assert.match(src,/await heldRun\(async\(\)=>\{[\s\S]*?done=true;\n \}\);\n if\(done&&\(action==='dismiss'\|\|all\)\)\{[\s\S]*?const focusTarget=targetCard\?\.querySelector\('a:not\(\[hidden\]\), \[data-held-pick\]:not\(:disabled\), button'\)\|\|\$\('#admin-held h2'\);/);
});

test('a partial addition reports the count left for review in both languages',()=>{
 for(const lang of ['en','uk']){
  const {ctx}=page(lang);
  assert.equal(ctx.heldAddResult({},'OK'),'OK');
  assert.match(ctx.heldAddResult({stayed:2},'OK'),lang==='uk'?/Ще чекають · 2/:/Still waiting · 2/);
 }
});
