// The welcome page of a new album: when it is shown, what each step sends, and that every step can be skipped.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
function adminPage(lang){
 const uk=lang==='uk',html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
 const scripts=['admin-setup','admin-welcome','admin-videos','admin'].map(name=>name+(uk?'.uk.js':'.js'));
 const at=scripts.map(name=>html.indexOf(`src="/${name}"`));
 assert.ok(at.every((n,i)=>n>(at[i-1]||0)),'the form scripts are loaded before the admin page script');
 const ctx={window:{addEventListener(){}},location:{hash:'',search:'',pathname:'/',replace(){},assign(){}},URLSearchParams,
  localStorage:{getItem(){return null},setItem(){}},
  document:{documentElement:{lang},addEventListener(){},querySelector(){return {addEventListener(){}}},querySelectorAll(){return []}},
  fetch:async()=>({ok:true,json:async()=>({configured:false})})};
 vm.createContext(ctx);
 const run=name=>vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),ctx);
 run('locale-data.js');run('locale.js');ctx.Locale=ctx.window.Locale;scripts.forEach(run);
 return {ctx,html};
}
const site={title:{en:'Our Days',uk:'Наші дні'},languages:['en','uk'],sourceLanguage:'en'};
const grouping={awayKm:60,bridgeKm:300,weeklyHomeGroups:true};
// A small stand-in for the page: every element exists once, and rows hold the names a person typed.
function welcome(lang,{stored='',members=[],homes=[],title=site.title,plan={moved:0,ticket:'t'}}={}){
 const {ctx}=adminPage(lang),nodes=new Map(),sent=[],asked=[],skips=[{},{},{}],store={'ourdays-welcome':stored};
 const node=key=>{
  if(!nodes.has(key))nodes.set(key,{hidden:true,textContent:'',innerHTML:'',value:'',children:[],elements:{},classes:new Set(),
   classList:{add(c){node(key).classes.add(c)},remove(c){node(key).classes.delete(c)}},focus(){},setAttribute(){},removeAttribute(){},
   querySelector:()=>({focus(){},disabled:false}),querySelectorAll:selector=>selector==='[data-welcome-skip]'?skips:[],
   insertAdjacentHTML(_,html){this.innerHTML+=html;this.children.push(html)},replaceChildren(){this.children=[];this.innerHTML=''}});
  return nodes.get(key);
 };
 ctx.document.querySelector=node;
 ctx.localStorage={getItem:k=>store[k]||null,setItem(k,v){store[k]=v},removeItem(k){delete store[k]}};
 ctx.setTimeout=fn=>{fn();return 1};ctx.clearTimeout=()=>{};
 ctx.window.AlbumSettings={site:{...site},members};
 ctx.fetch=async(url,options)=>{
  asked.push(url);
  const body=options.body&&JSON.parse(options.body);if(body)sent.push([url,body]);
  const answer=url==='/api/admin/settings'?{site:{...site,title:body?.title||title},base:{title:site.title}}:
   url==='/api/admin/homes'?{homes,grouping,undo:null}:url==='/api/admin/homes/preview'?plan:
   url==='/api/admin/members'?{members:body?.members||members,revision:'r1',languages:site.languages}:
   url.startsWith('/api/admin/places')?{places:[{kind:'city',name:'Seaside',nameUk:'Приморське',region:'Coastland',regionUk:'Узбережжя',country:'',lat:10,lon:20}]}:{ok:true};
  return {ok:true,status:200,json:async()=>answer};
 };
 let loads=0;ctx.load=async()=>{loads++};
 const Welcome=vm.runInContext('Welcome',ctx);
 const submit=name=>node('#welcome-'+name).onsubmit({preventDefault(){}});
 const settle=()=>new Promise(resolve=>setImmediate(resolve));
 return {Welcome,node,sent,asked,skips,store,settle,submit:async name=>{submit(name);await settle();await settle()},loads:()=>loads};
}
for(const lang of ['en','uk']){
 const uk=lang==='uk';
 test(lang+' the welcome page saves the name, the people and the home through the usual routes',async()=>{
  const w=welcome(lang);
  assert.equal(await w.Welcome.open(),true);
  assert.equal(w.node('#admin-workspace').classes.has('welcoming'),true);
  assert.equal(w.node('#admin-welcome').hidden,false);
  assert.equal(w.node('#welcome-step').textContent,uk?'Крок 1 з 3':'Step 1 of 3');
  assert.match(w.node('#welcome-names').innerHTML,/name="en"[^>]*value="Our Days" required>/);
  assert.match(w.node('#welcome-names').innerHTML,/name="uk"[^>]*value="Наші дні">/);
  w.node('#welcome-name').elements={en:{value:'Seaside days'},uk:{value:'Дні біля моря'}};
  await w.submit('name');
  assert.deepEqual(w.sent.pop(),['/api/admin/settings',{title:{en:'Seaside days',uk:'Дні біля моря'}}]);
  assert.equal(w.node('#welcome-people').hidden,false);assert.equal(w.node('#welcome-name').hidden,true);
  assert.match(w.node('#welcome-rows').innerHTML,uk?/Ім’я українською.*Ім’я англійською \(необов’язково\)/:/Name in English.*Name in Ukrainian \(optional\)/);
  const row=(kind,en,ukName)=>({dataset:{kind},querySelectorAll:()=>[{dataset:{language:'en'},value:en},{dataset:{language:'uk'},value:ukName}]});
  let rows=[row('person','','Лія'),row('person',' ',''),row('pet','Rex','')];
  w.node('#welcome-rows').querySelectorAll=()=>rows;
  await w.submit('people');
  const [url,body]=w.sent.pop();
  assert.equal(url,'/api/admin/members');assert.equal(body.revision,'r1');
  assert.deepEqual(body.members.map(({id,...m})=>m),[{name:{uk:'Лія'},aliases:[],group:'family'},{name:{en:'Rex'},aliases:[],kind:'pet',group:'pets'}]);
  assert.equal(new Set(body.members.map(m=>m.id)).size,2);for(const m of body.members)assert.match(m.id,/^[a-z][a-z0-9-]{0,30}$/);
  // The home needs a place from the list, not only typed text.
  w.node('#welcome-town').value='Seas';
  await w.submit('home');
  assert.match(w.node('#welcome-error').textContent,uk?/зі списку/:/from the list/);
  const button={dataset:{place:'0'}};w.node('#welcome-places').querySelectorAll=()=>[button];
  w.node('#welcome-town').oninput();await w.settle();await w.settle();
  assert.match(w.node('#welcome-places').innerHTML,uk?/Приморське/:/Seaside/);
  button.onclick();await w.submit('home');
  const home={homes:[{id:'home-1',name:uk?'Дім':'Home',place:uk?'Приморське, Узбережжя':'Seaside, Coastland',lat:10,lon:20,from:null,until:null}],grouping};
  assert.deepEqual(w.sent,[['/api/admin/homes/preview',home],['/api/admin/homes/apply',{...home,ticket:'t'}]]);
  assert.equal(w.loads(),1);assert.equal(w.store['ourdays-welcome'],'done');
  assert.equal(w.node('#admin-welcome').hidden,true);assert.equal(w.node('#admin-workspace').classes.has('welcoming'),false);
  assert.equal(await w.Welcome.open(),false);
 });
 test(lang+' every welcome step can be skipped and changes nothing',async()=>{
  const w=welcome(lang);await w.Welcome.open();
  for(const skip of w.skips){await skip.onclick()}
  assert.equal(w.sent.length,0);assert.equal(w.loads(),1);assert.equal(w.store['ourdays-welcome'],'done');
 });
 test(lang+' a home that would move photos is left to Events & trips',async()=>{
  const w=welcome(lang,{stored:'home',plan:{moved:3,ticket:'t'}});await w.Welcome.open();
  const button={dataset:{place:'0'}};w.node('#welcome-places').querySelectorAll=()=>[button];
  w.node('#welcome-town').value='Seaside';w.node('#welcome-town').oninput();await w.settle();await w.settle();button.onclick();
  await w.submit('home');
  assert.deepEqual(w.sent.map(s=>s[0]),['/api/admin/homes/preview']);
  assert.match(w.node('#welcome-error').textContent,uk?/Події та поїздки/:/Events & trips/);assert.equal(w.loads(),0);
 });
}
test('the welcome page appears only in an album nobody has set up',async()=>{
 const person={id:'lia',name:{en:'Lia'},aliases:['Lia'],group:'family'};
 const set=welcome('en',{members:[person]});
 assert.equal(await set.Welcome.open(),false);assert.deepEqual(set.asked.filter(u=>!u.endsWith('/session')&&!u.endsWith('/health')),[],'an album with people is asked nothing');
 assert.equal(await welcome('en',{homes:[{id:'nest'}]}).Welcome.open(),false);
 assert.equal(await welcome('en',{title:{en:'Seaside days'}}).Welcome.open(),false);
 assert.equal(await welcome('en',{stored:'done'}).Welcome.open(),false);
});
test('a restart in the middle continues at the same step and keeps the people already saved',async()=>{
 const w=welcome('en',{stored:'people',members:[{id:'lia',name:{en:'Lia'},aliases:['Lia'],group:'family',use:{},counts:{},linked:false}]});
 assert.equal(await w.Welcome.open(),true);assert.equal(w.node('#welcome-people').hidden,false);assert.equal(w.node('#welcome-name').hidden,true);
 w.node('#welcome-rows').querySelectorAll=()=>[{dataset:{kind:'person'},querySelectorAll:()=>[{dataset:{language:'en'},value:'Maya'}]}];
 await w.submit('people');
 assert.deepEqual(w.sent[0][1].members.map(m=>[m.name.en,'use' in m]),[['Lia',false],['Maya',false]]);
});

for(const lang of ['en','uk']){
 const uk=lang==='uk';
 test(lang+' empty album before setup shows only one setup prompt without leaking setup instructions',async()=>{
  for(const configured of [false,true]){
   const nodes=new Map(),classes=new Set();
   const node=k=>{if(!nodes.has(k))nodes.set(k,{textContent:'',innerHTML:'',value:'',hidden:false,open:false,disabled:false,children:[],style:{},dataset:{},
    addEventListener(){},setAttribute(){},getAttribute(a){return a==='href'?(k.includes('private')?(uk?'/admin-uk.html':'/admin.html'):(uk?'/upload-uk.html':'/upload.html')):''},
    querySelector:()=>node(k+' child'),querySelectorAll:()=>[]});return nodes.get(k)};
   const ctx={addEventListener(){},location:{hash:'',search:'',pathname:uk?'/uk.html':'/',replace(){},assign(){}},
    history:{replaceState(){},pushState(){}},URLSearchParams,localStorage:{getItem(){return null},setItem(){}},
    matchMedia:()=>({matches:false,addEventListener(){}}),setInterval(){},setTimeout,clearTimeout,
    AlbumVideo:{owns:()=>false,is:()=>false},AlbumDownload:{},
    document:{visibilityState:'visible',documentElement:{lang,dataset:{readOnly:'true'},classList:{add(c){classes.add(c)}}},
     querySelector:node,querySelectorAll:()=>[],addEventListener(){},createElement:()=>node('el')},
    fetch:async url=>({ok:true,status:200,json:async()=>url==='/api/admin/session'?{configured,authenticated:false}:url==='/api/library'?{years:[]}:{}})};
   ctx.window=ctx;
   vm.createContext(ctx);
   for(const f of ['family-filter.js','album-core.js','locale-data.js','locale.js',uk?'app.uk.js':'app.js'])
    vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);
   await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
   const timeline=node('#timeline').innerHTML;
   if(!configured){
    assert.match(timeline,uk?/Завершіть налаштування цього альбому/:/Finish setting up this album/);
    assert.ok(timeline.includes(uk?'href="/admin-uk.html"':'href="/admin.html"'));
    assert.doesNotMatch(timeline,/setup code|terminal|log|docker|password|код налаштування|термінал|журнал|пароль/i);
    assert.equal(node('#year-stats').textContent,uk?'Ще не налаштовано':'Not set up yet');
   }else{
    assert.match(timeline,uk?/Альбом порожній/:/The album is empty/);
    assert.ok(timeline.includes(uk?'href="/upload-uk.html"':'href="/upload.html"'));
   }
  }
 });
 test(lang+' upload page warns when no people exist, puts local assistant at bottom, and points unfinished-batch duplicates to Continue upload',async()=>{
  const html=fs.readFileSync(uk?'dist/upload-uk.html':'dist/upload.html','utf8');
  assert.ok(html.indexOf('id="upload-review"')<html.indexOf('class="upload-help"'),'local assistant sits below step 3');
  assert.ok(html.includes(uk?'href="/admin-uk.html"':'href="/admin.html"'));
  const runUpload=async members=>{
   const nodes=new Map();
   const node=k=>{if(!nodes.has(k))nodes.set(k,{textContent:'',innerHTML:'',value:'',hidden:true,disabled:false,children:[],elements:{},
    addEventListener(){},querySelector:()=>node(k+' child'),querySelectorAll:()=>[]});return nodes.get(k)};
   const ctx={window:{addEventListener(){}},location:{hash:'',search:'',pathname:uk?'/upload-uk.html':'/upload.html',assign(){}},
    localStorage:{getItem(){return null},setItem(){},removeItem(){}},setTimeout,clearTimeout,
    document:{documentElement:{lang},querySelector:node,querySelectorAll:()=>[],createElement:()=>node('el')},
    fetch:async url=>({ok:true,status:200,json:async()=>url==='/api/uploads/status'?{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40e6}:url==='/api/uploads/events'?{events:[]}:{}})};
   ctx.window=ctx;ctx.AlbumSettings={site,members};
   vm.createContext(ctx);
   for(const f of ['family-filter.js','locale-data.js','locale.js',uk?'upload.uk.js':'upload.js'])
    vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);
   await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
   return {ctx,node};
  };
  const empty=await runUpload([]);
  assert.equal(empty.node('#upload-no-people').hidden,false);
  const ready=await runUpload([{id:'maya',name:{uk:'Майя'},aliases:['Майя'],group:'family'}]);
  assert.equal(ready.node('#upload-no-people').hidden,true);
  // Render a duplicate waiting in another unfinished batch vs an ordinary duplicate.
  vm.runInContext("batch={id:'b2',published:false,files:[{id:'f1',name:'a.jpg',status:'duplicate',waitingBatch:'b1',reason:'Already waiting in an unfinished upload — open it under Continue an upload'},{id:'f2',name:'b.jpg',status:'duplicate',reason:'This file has already been uploaded'}]};renderReview(true);",ready.ctx);
  const cards=ready.node('#review-photos').innerHTML;
  assert.match(cards,uk?/Чекає в іншому завантаженні/:/Waiting in another upload/);
  assert.match(cards,uk?/Продовжити завантаження/:/Continue an upload/);
  assert.match(cards,uk?/Дублікат — пропущено/:/Duplicate — skipped/);
 });
 test(lang+' admin overview after welcome points to Add your first photos and omits scanning line on 0 photos',async()=>{
  const {ctx}=adminPage(lang);
  const nodes=new Map();
  const node=k=>{if(!nodes.has(k))nodes.set(k,{textContent:'',innerHTML:'',value:'',href:'',hidden:false,open:false,disabled:false,dataset:{},
   classList:{add(){},remove(){},toggle(){}},replaceChildren(){this.children=[]},append(){},firstElementChild:{append(){}},content:{firstElementChild:{cloneNode:()=>({})}},
   querySelector:()=>({textContent:'',append(){},cloneNode:()=>({})}),querySelectorAll:()=>[],getAttribute:a=>a==='href'?(k==='.care-add'?(uk?'/upload-uk.html':'/upload.html'):'#admin-'+k):'',addEventListener(){}});return nodes.get(k)};
  ctx.document.querySelector=node;
  ctx.document.createElement=tag=>node('el-'+tag);
  ctx.clearTimeout=()=>{};ctx.setTimeout=fn=>{fn();return 1};
  ctx.window.AlbumSettings={site,members:[{id:'maya',name:{uk:'Майя'},aliases:['Майя'],group:'family'}]};
  ctx.OwnAdds={news(){}};ctx.AdminCounts={total:()=>'0 photos',videos:()=>0};
  ctx.drawTrainingSummary=()=>{};ctx.drawReady=()=>{};
  const toolMap=vm.runInContext('tools',ctx);
  for(const k of ['people','members','backup','held','review','series','covers','discover','homes'])toolMap.set(k,node(k));
  let scanCalls=0;
  ctx.fetch=async url=>{
   if(url.includes('results?kind=')){scanCalls++;return {ok:true,status:200,json:async()=>({scan:{state:'queued'}})}}
   const body=url==='/api/library'?{totalPhotos:0,totalEvents:0}:url==='/api/admin/inbox'?{review:0,held:{copy:0,frame:0,unsure:0}}:
    url.includes('series')?{available:true,open:0}:url==='/api/admin/backup'?{running:false}:{};
   return {ok:true,status:200,json:async()=>body};
  };
  await vm.runInContext('activeTool="overview";navigation=1;overview(1);',ctx);
  assert.equal(node('#care-action').textContent,uk?'Додати перші фото':'Add your first photos');
  assert.equal(node('#care-go').href,uk?'/upload-uk.html':'/upload.html');
  assert.equal(node('#care-scans').hidden,true);
  assert.equal(node('#care-scans').innerHTML,'');
  assert.equal(scanCalls,0);
 });
 test(lang+' Ukrainian-only member name never renders empty in Locale, FamilyFilter, TV or Admin',()=>{
  const members=[{id:'maya',name:{uk:'Майя'},aliases:['Майя'],group:'family'},{id:'anna',name:{en:'Anna',uk:'Анна'},aliases:['Anna'],group:'family'}];
  const ctx={window:{addEventListener(){}},location:{pathname:uk?'/uk.html':'/',search:'',hash:'',assign(){}},
   document:{documentElement:{lang},querySelector:()=>null}};
  ctx.window=ctx;ctx.AlbumSettings={site,members};
  vm.createContext(ctx);
  for(const f of ['family-filter.js','locale-data.js','locale.js'])vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);
  assert.equal(ctx.Locale.member('maya'),'Майя');
  assert.equal(ctx.Locale.member('anna'),uk?'Анна':'Anna');
  assert.equal(ctx.FamilyFilter.members.find(m=>m.id==='maya').label,'Майя');
  assert.equal(ctx.FamilyFilter.fromSettings({site,members}).members.find(m=>m.id==='maya').label,'Майя');
  assert.deepEqual([...ctx.FamilyFilter.people({people:['Майя']})],['maya']);
  // Admin member editor omits required on name.en and renders non-empty legend and suggested code.
  const adm=adminPage(lang).ctx;
  vm.runInContext('family={languages:["en","uk"],sourceLanguage:"en",members:[{id:"maya",name:{uk:"Майя"},aliases:["Майя"],group:"family"}]};',adm);
  const block=vm.runInContext('memberBlock(family.members[0],false)',adm);
  assert.doesNotMatch(block,/required/);
  assert.match(block,/<legend>Майя<\/legend>/);
  assert.equal(vm.runInContext('correctedMembers([{id:"maya",name:{uk:"Майя"},aliases:["Майя","M"],group:"family"},{id:"anna",name:{en:"Anna",uk:"Анна"},aliases:["Anna"],group:"family"}],"en","maya","anna","Майя")',adm),null);
 });
 test(lang+' C2 eight-entry menu keeps every old address working and moves Is everything ready? into Settings',()=>{
  const html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
  // Exact 8-entry menu order.
  assert.deepEqual(Array.from(html.matchAll(/data-area="(\w+)"/g),m=>m[1]),
   ['overview','new','family','recognition','events','photos','shows','settings']);
  const areaLabels=Array.from(html.matchAll(/data-area="\w+"[^>]*>[\s\S]*?<span>([^<]+)<\/span>/g),m=>m[1]);
  assert.deepEqual(areaLabels,uk
   ?['Огляд','Нові фото','Родина','Розпізнавання','Події та поїздки','Інструменти для фото','Добірки','Налаштування']
   :['Overview','New photos','Family','Recognition','Events & trips','Photo tools','Highlights','Settings']);
  // "Is everything ready?" lives in Settings (#admin-settings), not Overview.
  assert.match(html,/id="admin-settings"[\s\S]*id="care-ready"/);
  assert.doesNotMatch(html,/id="admin-overview"[\s\S]*id="care-ready"[\s\S]*id="admin-training"/);
  // Every direct and legacy address resolves to its expected tool.
  const {ctx}=adminPage(lang);
  const toolsMap=vm.runInContext('tools',ctx);
  for(const [,href,tool] of html.matchAll(/href="([^"]+)" data-tool="([^"]+)"/g))toolsMap.set(tool,{dataset:{tool},href});
  for(const [hash,tool] of Object.entries({
   '#admin-overview':'overview','#admin-held':'held','#admin-review':'review','#admin-documents':'documents',
   '#admin-members':'members','#admin-pets':'pets','#admin-training':'training',
   '#admin-homes':'homes','#admin-places':'homes','#admin-covers':'covers','#admin-removed':'removed',
   '#admin-series':'series','#admin-turns':'turns','#admin-dates':'dates','#admin-old-photos':'dates',
   '#admin-hidden':'hidden','#admin-years':'hidden','#admin-highlights':'highlights','#admin-music':'music',
   '#admin-settings':'settings','#admin-ready':'settings','#admin-backup':'backup','#admin-accounts':'accounts',
   '#admin-history':'history','#admin-log':'history','#admin-tools':'tools','#unknown':'overview'
  })){
   ctx.location.hash=hash;
   vm.runInContext('reviewParams=new URLSearchParams("")',ctx);
   assert.equal(vm.runInContext('destination()',ctx),tool,hash);
  }
  for(const [search,tool] of [['?people=1','people'],['?people=guided','people'],['?people=discover','people'],['?stack=s1','stacks']]){
   ctx.location.hash='';
   vm.runInContext('reviewParams=new URLSearchParams('+JSON.stringify(search)+')',ctx);
   assert.equal(vm.runInContext('destination()',ctx),tool,search);
  }
 });
}
