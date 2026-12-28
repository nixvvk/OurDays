// The welcome page of a new album: when it is shown, what each step sends, and that every step can be skipped.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const {coreAdminScripts}=require('./admin_scripts.cjs');
function adminPage(lang){
 const uk=lang==='uk',html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
 const core=coreAdminScripts(lang);
 const scripts=[core[0],...['admin-setup','admin-welcome','admin-videos','admin-family'].map(name=>name+(uk?'.uk.js':'.js')),...core.slice(1)];
 const at=scripts.map(name=>html.indexOf(`src="/${name}"`));
 assert.ok(at.every((n,i)=>n>(at[i-1]||0)),'the form scripts are loaded before the admin page script');
 const qNodes=new Map();
 const qNode=s=>{if(!qNodes.has(s))qNodes.set(s,{listeners:{},addEventListener(e,fn){(this.listeners[e]??=[]).push(fn)}});return qNodes.get(s)};
 const ctx={window:{addEventListener(){}},location:{hash:'',search:'',pathname:'/',replace(){},assign(){}},URLSearchParams,
  localStorage:{getItem(){return null},setItem(){}},
  document:{documentElement:{lang},addEventListener(){},querySelector:qNode,querySelectorAll(){return []}},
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
   url.startsWith('/api/admin/places')?{places:[{kind:'city',name:'Seaside',nameUk:'Приморське',region:'Coastland',regionUk:'Узбережжя',country:'Ukraine',lat:10,lon:20}]}:{ok:true};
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
  const namesHtml=w.node('#welcome-names').innerHTML;
  assert.match(namesHtml,/name="en"[^>]*value="Our Days">/);
  assert.match(namesHtml,/name="uk"[^>]*value="Наші дні">/);
  assert.ok(!/required/.test(namesHtml),'neither language field forces English when both are offered');
  assert.equal(namesHtml.indexOf('name="uk"')<namesHtml.indexOf('name="en"'),uk,'Ukrainian field comes first on /admin-uk.html');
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
  assert.match(w.node('#welcome-places').innerHTML,uk?/Приморське, Узбережжя, Україна/:/Seaside, Coastland, Ukraine/);
  button.onclick();await w.submit('home');
  const home={homes:[{id:'home-1',name:uk?'Дім':'Home',place:uk?'Приморське, Узбережжя, Україна':'Seaside, Coastland, Ukraine',lat:10,lon:20,from:null,until:null}],grouping};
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
    assert.equal(node('header .upload-link').hidden,true,'Add photos stays hidden before setup');
    assert.match(timeline,uk?/Завершіть налаштування цього альбому/:/Finish setting up this album/);
    assert.ok(timeline.includes(uk?'href="/admin-uk.html"':'href="/admin.html"'));
    assert.doesNotMatch(timeline,/setup code|terminal|log|docker|password|код налаштування|термінал|журнал|пароль/i);
    assert.equal(node('#year-stats').textContent,uk?'Ще не налаштовано':'Not set up yet');
   }else{
    assert.equal(node('header .upload-link').hidden,false,'Add photos is shown once setup is done');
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
  ctx.OwnAdds={news(){}};ctx.TellUs={load(){},progress(){},clear(){}};ctx.AdminCounts={total:()=>'0 photos',videos:()=>0};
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
 test(lang+' C1 overview fills progressively, lists unreadable files with Done, and shows backup/HTTPS only when needed',async()=>{
  const html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
  assert.ok(html.includes(uk?'src="/admin-overview.uk.js"':'src="/admin-overview.js"'));
  assert.ok(html.includes('href="/admin-overview.css"'));
  // Overview does not hold training-summary, care-scans, or photo-counts; each lives in its own section.
  const overviewChunk=html.slice(html.indexOf('id="admin-overview"'),html.indexOf('id="admin-training"'));
  assert.doesNotMatch(overviewChunk,/id="training-summary"|id="care-scans"|id="photo-counts"/);
  assert.match(html,/id="admin-training"[\s\S]*id="training-summary"/);
  assert.match(html,/id="admin-people"[\s\S]*id="care-scans"[\s\S]*id="admin-overview"/);
  assert.match(html,/id="admin-settings"[\s\S]*id="photo-counts"[\s\S]*id="care-ready"/);
  // Overview menu badge starts hidden in HTML (New photos merged into Overview).
  assert.match(html,/data-area="overview"[\s\S]*id="nav-new-count"[^>]*hidden/);
  assert.doesNotMatch(html,/data-area="new"/);
  // "Open album" appears once inside #admin-overview (not duplicated in #care-calm).
  const openMatches=overviewChunk.match(/class="ov-open"/g)||[];
  assert.equal(openMatches.length,1);
  // #admin-held has a visible way back to Overview.
  const heldChunk=html.slice(html.indexOf('id="admin-held"'),html.indexOf('id="admin-series"'));
  assert.match(heldChunk,/href="#admin-overview"/);
  const nodes=new Map(),sent=[];
  const makeNode=k=>({textContent:'',innerHTML:'',value:'',href:'',hidden:true,open:false,disabled:false,dataset:{},children:[],
   classList:{add(){},remove(){},toggle(){}},replaceChildren(){this.children=[];this.innerHTML=''},append(x){this.children.push(x)},
   addEventListener(ev,fn){this['on_'+ev]=fn},querySelector:()=>makeNode(k+'-child'),querySelectorAll:()=>[],
   getAttribute:a=>a==='href'?(k==='.care-add'?(uk?'/upload-uk.html':'/upload.html'):'#admin-'+k):''});
  const node=k=>{if(!nodes.has(k))nodes.set(k,makeNode(k));return nodes.get(k)};
  const ctx={addEventListener(){},location:{hash:'',search:'',pathname:uk?'/admin-uk.html':'/admin.html',replace(){},assign(){}},URLSearchParams,
   localStorage:{getItem(){return null},setItem(){}},setTimeout:fn=>{fn();return 1},clearTimeout(){},
   document:{documentElement:{lang},addEventListener(){},querySelector:node,querySelectorAll:()=>[],createElement:tag=>makeNode(tag)},
   fetch:async()=>({ok:true,json:async()=>({configured:true})})};
  ctx.window=ctx;
  vm.createContext(ctx);
  const core=coreAdminScripts(lang);
  for(const f of ['locale-data.js','locale.js',core[0],uk?'admin-overview.uk.js':'admin-overview.js','admin-setup'+(uk?'.uk.js':'.js'),'admin-welcome'+(uk?'.uk.js':'.js'),'admin-videos'+(uk?'.uk.js':'.js'),...core.slice(1)])
   vm.runInContext(fs.readFileSync('dist/'+f,'utf8'),ctx);
  await new Promise(r=>setImmediate(r));
  ctx.AlbumSettings={members:[
   {id:'anna',name:{en:'Anna',uk:'Анна'},group:'family'},
   {id:'ben',name:{en:'Ben',uk:'Бен'},group:'family'},
   {id:'gran',name:{en:'Gran',uk:'Бабуся'},group:'relatives'},
   {id:'rex',name:{en:'Rex',uk:'Рекс'},kind:'pet',group:'pets'},
  ]};
  ctx.OwnAdds={news(){}};ctx.TellUs={load(){},progress(){},clear(){}};ctx.AdminCounts={total:l=>`${l.totalPhotos} photos`,videos:()=>2,words:(p,v)=>[p?`${p} photos`:'',v?`${v} videos`:''].filter(Boolean).join(', ')};
  ctx.drawTrainingSummary=()=>{};
  const toolMap=vm.runInContext('tools',ctx);
  for(const k of ['people','members','backup','held','review','series','covers','discover','homes'])toolMap.set(k,node(k));
  // A question before leaving or deleting opens for a tool that has no icon of its own.
  const dialog=node('#admin-confirm'),form=makeNode('confirm-form');
  Object.assign(form,{elements:{current:makeNode('current')},setAttribute(){}});
  Object.assign(dialog,{classList:{toggle(){}},querySelector:s=>s==='form'?form:makeNode(s),showModal(){this.open=true},close(){this.open=false;this.onclose?.()}});
  toolMap.set('members',{textContent:'Family',querySelector:()=>null,closest:()=>({dataset:{topics:'family'}})});
  node('#care-tools a[data-area="family"] svg').cloneNode=()=>'icon';node('#confirm-image').removeAttribute=()=>{};
  const question=vm.runInContext("askAdmin('members','Discard?','Discard','Cancel to stay.')",ctx);
  assert.equal(dialog.open,true);dialog.close();assert.equal(await question,false);
  toolMap.set('members',node('members'));
  // Delay inbox deliberately so library resolves first (proves non-blocking progressive fill).
  let releaseInbox;
  const inboxGate=new Promise(r=>{releaseInbox=r});
  const responses={
   '/api/library':{totalPhotos:120,totalEvents:10,totalTrips:3,years:[{year:'2026',photos:70,events:6,trips:2},{year:'2021',photos:50,events:4,trips:1}]},
   '/api/admin/unreadable':{items:[{id:'p1',kind:'photo',name:'IMG_1.HEIC',day:'2026-07-14',reason:'Could not read this file',advice:'Export this picture as JPEG in Photos and upload again, or press Done if you do not need it.'}],total:1},
   '/api/admin/backup':{folder:'/mnt/bk',running:false,sameDisk:true,last:{ok:true,at:new Date().toISOString()}},
   '/api/admin/ready?point=secure':{points:[{id:'secure',state:'done'}]},
   '/api/admin/imports?limit=3':{imports:[
    {batch:'b1',created:'2026-07-14T10:00:00Z',sender:{id:'anna',name:{en:'Anna',uk:'Анна'}},photos:12},
    {batch:'b2',created:'2026-07-10T09:00:00Z',sender:null,photos:0,videos:2},
    {batch:'b3',created:'2026-07-01T08:00:00Z',sender:{removed:true},photos:5,videos:1},
   ],total:5,hasMore:true,nextOffset:3},
   '/api/admin/training':{modules:[],jobs:{ready:120,waiting:0,background:0,failed:0,fileErrors:1}},
  };
  ctx.fetch=async(url,opts)=>{
   if(opts?.body){
    const body=JSON.parse(opts.body);sent.push([url,body]);
    if(url==='/api/admin/unreadable/done')return {ok:true,status:200,json:async()=>({items:[],total:0})};
    if(url==='/api/admin/backup/other-copy')return {ok:true,status:200,json:async()=>({...responses['/api/admin/backup'],otherCopy:body.accepted})};
   }
   if(url==='/api/admin/inbox'){await inboxGate;return {ok:true,status:200,json:async()=>({review:0,held:{copy:0,frame:0,unsure:0},total:0})}}
   if(url.includes('series'))throw new Error('Overview must not fetch unused series/wider');
   return {ok:true,status:200,json:async()=>responses[url]||{}};
  };
  const run=vm.runInContext('activeTool="overview";navigation++;overview(navigation);',ctx);
  await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
  // Library already filled totals and album numbers BEFORE inbox even resolved!
  assert.match(node('#care-totals').textContent,/120/);
  assert.equal(node('#care-numbers').hidden,false);
  assert.match(node('#ov-stats').innerHTML,/118/);
  assert.match(node('#ov-stats').innerHTML,/kind=trip/);
  assert.match(node('#ov-stats').innerHTML,/2021–2026/);
  // People by group: family (2), relatives (1), pets (1) shown; empty friends group omitted.
  assert.equal(node('#ov-people').hidden,false);
  assert.match(node('#ov-people').innerHTML,uk?/Родина/:/Family/);
  assert.match(node('#ov-people').innerHTML,uk?/Родичі/:/Relatives/);
  assert.match(node('#ov-people').innerHTML,uk?/Тварини/:/Pets/);
  assert.doesNotMatch(node('#ov-people').innerHTML,uk?/Друзі/:/Friends/);
  // Last 3 imports rendered with known name and "Not named" fallback.
  assert.equal(node('#care-imports').hidden,false);
  assert.match(node('#ov-imports-list').innerHTML,uk?/Анна/:/Anna/);
  assert.match(node('#ov-imports-list').innerHTML,uk?/Не вказано/:/Not named/);
  // An import whose photos all wait says so, with the way to them, and never only "0 photos".
  const result=imp=>vm.runInContext('AdminOverview.importResult('+JSON.stringify(imp)+')',ctx);
  assert.equal(result({photos:0,waiting:1283}).replace(/\s/g,' '),uk?'<a href="#admin-held">Чекають на розбір: 1 283</a>':'<a href="#admin-held">Waiting in Sort imports: 1,283</a>');
  assert.equal(result({photos:4,repeated:2,aside:1,failed:3}),uk?'4 photos · Уже в альбомі: 2 · Відкладено або вилучено: 1 · Не вдалося прочитати: 3':'4 photos · Already in the album: 2 · Set aside or removed: 1 · Could not be read: 3');
  assert.equal(result({photos:0,videos:2}),'2 videos');
  assert.equal(node('#care-unreadable').hidden,false);
  assert.match(node('#unreadable-list').innerHTML,/IMG_1\.HEIC/);
  // Date is localized (not raw YYYY-MM-DD).
  assert.doesNotMatch(node('#unreadable-list').innerHTML,/2026-07-14/);
  assert.match(node('#unreadable-list').innerHTML,/2026/);
  assert.equal(node('#care-notices').hidden,false);
  assert.match(node('#care-notices').innerHTML,uk?/Резервна копія на тому ж диску/:/Backup is on the same disk/);
  // HTTPS is 'done', so no secure-connection notice appears on Overview.
  assert.doesNotMatch(node('#care-notices').innerHTML,/data-notice="secure"/);
  releaseInbox();
  await run;
  assert.equal(node('#care-calm').hidden,true);
  // No flicker on periodic reload: existing files & notices stay visible while new requests are still pending!
  let releaseReload;
  const reloadGate=new Promise(r=>{releaseReload=r});
  const origFetch=ctx.fetch;
  ctx.fetch=async(url,opts)=>{
   if(!opts?.body&&(url==='/api/admin/unreadable'||url==='/api/admin/backup')){await reloadGate}
   return origFetch(url,opts);
  };
  const reloadRun=vm.runInContext('navigation++;overview(navigation);',ctx);
  await new Promise(r=>setImmediate(r));
  assert.equal(node('#care-unreadable').hidden,false);
  assert.equal(node('#care-notices').hidden,false);
  assert.match(node('#unreadable-list').innerHTML,/IMG_1\.HEIC/);
  releaseReload();
  await reloadRun;
  ctx.fetch=origFetch;
  // Backup problems: no backup yet + sameDisk + failed/stalled/old; "I keep another copy" stops none and sameDisk only.
  const ov=ctx.window.AdminOverview;
  const noBk=ov.backupProblem({folder:'',running:false});
  assert.equal(noBk?.kind,'none');
  assert.match(noBk?.title||'',uk?/Резервної копії ще немає/:/There is no backup yet/);
  assert.match(noBk?.action||'',uk?/Вибрати теку/:/Choose a folder/);
  assert.equal(ov.backupProblem({folder:'',running:false,otherCopy:true}),null);
  assert.ok(ov.backupProblem({folder:'/b',running:false,sameDisk:true,otherCopy:true,last:{ok:false,at:new Date().toISOString(),error:'fail'}}));
  assert.ok(ov.backupProblem({folder:'/b',running:false,sameDisk:true,otherCopy:true,stalled:true,startedAt:new Date().toISOString()}));
  assert.ok(ov.backupProblem({folder:'/b',running:false,sameDisk:true,otherCopy:true,last:{ok:true,at:'2020-01-01T00:00:00Z'}}));
  assert.equal(ov.backupProblem({folder:'/b',running:false,sameDisk:true,otherCopy:true,last:{ok:true,at:new Date().toISOString()}}),null);
  // Overview menu badge shows waiting imports count (>0) and hides when 0 or cleared.
  ov.setNewBadge({held:{copy:2,frame:1,unsure:4,video:1},review:3});
  assert.equal(node('#nav-new-count').hidden,false);
  assert.equal(node('#nav-new-count').textContent,'8');
  ov.setNewBadge({held:{copy:0,frame:0,unsure:0,video:0},review:3});
  assert.equal(node('#nav-new-count').hidden,true);
  assert.equal(node('#nav-new-count').textContent,'');
  // Point 1: #album-processing hides when state==='complete' with no running stages/failures (even if waitingReview/fileErrors > 0).
  ctx.renderProcessing({state:'complete',stages:[],waitingReview:5,fileErrors:2,failures:[]});
  assert.equal(node('#album-processing').hidden,true);
  assert.equal(node('#processing-outcome').hidden,true);
  ctx.renderProcessing({state:'processing',stages:[{module:'faces',done:2,total:10}],received:10});
  assert.equal(node('#album-processing').hidden,false);
  ctx.renderProcessing({state:'complete',stages:[],waitingReview:0,fileErrors:0,failures:[{stage:'faces',code:'timeout',count:1}]});
  assert.equal(node('#album-processing').hidden,false);
  ctx.renderProcessing({state:'complete',stages:[],failures:[]});
  // Clear unreadable & accept otherCopy -> calm state appears, zero empty boxes!
  node('#care-unreadable').on_click({target:{closest:s=>s==='#unreadable-done-all'?{disabled:false}:null}});
  node('#care-notices').on_click({target:{closest:s=>s==='[data-backup-other-copy]'?{disabled:false}:null}});
  await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
  assert.equal(node('#care-unreadable').hidden,true);
  assert.equal(node('#care-notices').hidden,true);
  assert.equal(node('#care-calm').hidden,false);
  // Healthy backup shows the quiet last-backup line linking to #admin-backup.
  assert.equal(node('#care-backup-line').hidden,false);
  assert.match(node('#care-backup-line').innerHTML,/href="#admin-backup"/);
  assert.match(node('#care-backup-line').innerHTML,uk?/Остання резервна копія:/:/Last backup:/);
  assert.equal(node('#backup-other-copy').hidden,false);
  // Failed or running work stands in its own box, so nothing says "up to date" beside it.
  ctx.renderProcessing({state:'complete',stages:[],failures:[{module:'faces',photo:'p1',error:'boom'}]});
  assert.deepEqual([node('#album-processing').hidden,node('#care-calm').hidden],[false,true]);
  ctx.renderProcessing({state:'complete',stages:[],failures:[]});
  assert.deepEqual([node('#album-processing').hidden,node('#care-calm').hidden],[true,false]);
  assert.deepEqual(sent,[['/api/admin/unreadable/done',{all:true}],['/api/admin/backup/other-copy',{accepted:true}]]);
  // A failed request must NEVER look like "Everything is up to date" — shows error line instead.
  ctx.fetch=async url=>{
   if(url==='/api/admin/inbox'||url==='/api/admin/backup')return {ok:false,status:500,json:async()=>({error:'boom'})};
   if(url==='/api/admin/unreadable')return {ok:true,status:200,json:async()=>({items:[],total:0})};
   if(url==='/api/admin/ready?point=secure')return {ok:true,status:200,json:async()=>({points:[{id:'secure',state:'done'}]})};
   if(url==='/api/library')return {ok:true,status:200,json:async()=>({totalPhotos:120,totalEvents:10,totalTrips:2,years:[{year:'2026',photos:120,events:10,trips:2}]})};
   if(url==='/api/admin/imports?limit=3')return {ok:true,status:200,json:async()=>({imports:[]})};
   return {ok:true,status:200,json:async()=>({})};
  };
  await vm.runInContext('navigation++;overview(navigation);',ctx);
  assert.equal(node('#care-calm').hidden,true);
  const failMsg=uk?/Не вдалося перевірити\. Оновіть сторінку, щоб спробувати ще раз\./:/Could not check this\. Refresh to try again\./;
  assert.equal(node('#care-tasks').hidden,false);
  assert.match(node('#care-tasks').children.map(c=>c.innerHTML).join(''),failMsg);
  assert.equal(node('#care-notices').hidden,false);
  assert.match(node('#care-notices').innerHTML,failMsg);
  // No backup configured on live Overview shows "There is no backup yet" + "Choose a folder" + "I keep another copy" (never calm).
  ctx.fetch=async url=>{
   if(url==='/api/admin/backup')return {ok:true,status:200,json:async()=>({folder:'',running:false})};
   if(url==='/api/admin/inbox')return {ok:true,status:200,json:async()=>({review:0,held:{copy:0,frame:0,unsure:0},total:0})};
   if(url==='/api/admin/unreadable')return {ok:true,status:200,json:async()=>({items:[],total:0})};
   if(url==='/api/admin/ready?point=secure')return {ok:true,status:200,json:async()=>({points:[{id:'secure',state:'done'}]})};
   if(url==='/api/library')return {ok:true,status:200,json:async()=>({totalPhotos:120,totalEvents:10,totalTrips:2,years:[{year:'2026',photos:120,events:10,trips:2}]})};
   if(url==='/api/admin/imports?limit=3')return {ok:true,status:200,json:async()=>({imports:[]})};
   return {ok:true,status:200,json:async()=>({})};
  };
  await vm.runInContext('navigation++;overview(navigation);',ctx);
  assert.equal(node('#care-calm').hidden,true);
  assert.equal(node('#care-notices').hidden,false);
  assert.equal(node('#care-backup-line').hidden,true);
  assert.match(node('#care-notices').innerHTML,uk?/Резервної копії ще немає/:/There is no backup yet/);
  assert.match(node('#care-notices').innerHTML,uk?/Вибрати теку/:/Choose a folder/);
  assert.match(node('#care-notices').innerHTML,/data-backup-other-copy/);
 });
 test(lang+' C3 family page puts people first with inline Edit, conditional Save changes, and no future-friends note',()=>{
  const html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
  assert.ok(html.includes('href="/admin-family.css"'));
  assert.ok(html.includes(uk?'src="/admin-family.uk.js"':'src="/admin-family.js"'));
  // Fixed bottom Save/Cancel bar starts hidden until something changes.
  assert.match(html,/id="members-save-bar"[^>]*hidden/);
  assert.match(html,/id="members-save-bar"[\s\S]*id="members-cancel"[\s\S]*id="members-save"/);
  // No placeholder note about future sender-only friends, and no bottom-of-page birth-help paragraph.
  assert.doesNotMatch(html,/sender-only|without being searched for in pictures|з’являться тут пізніше/i);
  assert.doesNotMatch(html,/class="birth-help muted"/);
  const {ctx}=adminPage(lang);
  vm.runInContext(`family={languages:['en','uk'],sourceLanguage:'en',members:[
   {id:'maya',name:{en:'Maya',uk:'Майя'},aliases:['Maya','May'],birthday:'1988-04-12',group:'family',counts:{tagged:40,confirmed:12,found:0,waiting:0}},
   {id:'rex',name:{en:'Rex',uk:'Рекс'},aliases:['Rex'],kind:'pet',group:'pets',counts:{tagged:0,confirmed:5,found:0,waiting:0}}
  ]};`,ctx);
  const mayaCard=vm.runInContext('memberBlock(family.members[0],false)',ctx);
  assert.match(mayaCard,/data-member-edit/);
  assert.match(mayaCard,/data-import-slot="maya"/);
  assert.match(mayaCard,/class="fam-fields" hidden/);
  assert.match(mayaCard,/Maya/);assert.match(mayaCard,/Майя/);
  assert.match(mayaCard,uk?/Імена у фототеках:/:/Names in photo libraries:/);
  // Point 4: read-only card shows Birthday: without (optional).
  assert.match(mayaCard,uk?/День народження: <strong>/:/Birthday: <strong>/);
  assert.doesNotMatch(mayaCard,uk?/День народження \(необов’язково\):/:/Birthday \(optional\):/);
  // Point 6: birth-year help sentence sits directly under Birthday field inside .fam-fields.
  assert.match(mayaCard,/name="birthday"[\s\S]*class="birth-help muted"/);
  // Pet cards have Edit button, no birthday, and no computer slot.
  const rexCard=vm.runInContext('memberBlock(family.members[1],false)',ctx);
  assert.match(rexCard,/data-member-edit/);
  assert.doesNotMatch(rexCard,/data-import-slot/);
  assert.doesNotMatch(rexCard,/name="birthday"/);
  // Inline Edit opens fields and toggles button label; setDirty toggles bottom Save/Cancel bar; Cancel restores saved values.
  const fields={hidden:true},sum={hidden:false};
  const editBtn={textContent:uk?'Редагувати':'Edit',attrs:{'aria-expanded':'false'},getAttribute(k){return this.attrs[k]},setAttribute(k,v){this.attrs[k]=v}};
  const card={dataset:{memberKind:'person'},querySelector:s=>s==='.fam-fields'?fields:s==='.fam-summary'?sum:s==='[data-member-edit]'?editBtn:null,querySelectorAll:()=>[],addEventListener(){}};
  const prevQsa=ctx.document.querySelectorAll,prevQs=ctx.document.querySelector;
  const saveBar={hidden:true},sectionEl={dirty:false,classList:{toggle(cls,on){if(cls==='is-dirty')sectionEl.dirty=!!on}}};
  ctx.document.querySelectorAll=s=>s==='#members-list .member'?[card]:prevQsa(s);
  ctx.document.querySelector=s=>s==='#members-save-bar'?saveBar:s==='#admin-members'?sectionEl:prevQs(s);
  ctx.window.AdminFamily.setup();
  assert.equal(fields.hidden,true);assert.equal(sum.hidden,false);
  editBtn.onclick();
  assert.equal(fields.hidden,false);assert.equal(sum.hidden,true);
  assert.equal(editBtn.textContent,uk?'Закрити':'Close');
  editBtn.onclick();
  assert.equal(fields.hidden,true);assert.equal(sum.hidden,false);
  assert.equal(editBtn.textContent,uk?'Редагувати':'Edit');
  ctx.window.AdminFamily.setDirty(false);assert.equal(saveBar.hidden,true);assert.equal(sectionEl.dirty,false);
  ctx.window.AdminFamily.setDirty(true);assert.equal(saveBar.hidden,false);assert.equal(sectionEl.dirty,true);
  // Clicking Cancel restores saved member list and hides the bar.
  const listNode=prevQs('#members-list');
  const cancelBtn=prevQs('#members-cancel');
  listNode.innerHTML='unsaved-edit';
  vm.runInContext('editingFamily=true;',ctx);
  cancelBtn.listeners?.click?.forEach(fn=>fn());
  assert.equal(vm.runInContext('editingFamily',ctx),false);
  assert.equal(saveBar.hidden,true);
  assert.equal(sectionEl.dirty,false);
  assert.match(listNode.innerHTML,/Maya/);
 });
 test(lang+' C2 seven-entry menu merges New photos into Overview, moves Privacy check and Documents to Recognition, and keeps every old address working',()=>{
  const html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
  // Exact 7-entry menu order ("New photos" removed).
  assert.deepEqual(Array.from(html.matchAll(/data-area="(\w+)"/g),m=>m[1]),
   ['overview','family','recognition','events','photos','shows','settings']);
  const areaLabels=Array.from(html.matchAll(/data-area="\w+"[^>]*>[\s\S]*?<span>([^<]+)<\/span>/g),m=>m[1]);
  assert.deepEqual(areaLabels,uk
   ?['Огляд','Родина','Розпізнавання','Події та поїздки','Інструменти для фото','Добірки','Налаштування']
   :['Overview','Family','Recognition','Events & trips','Photo tools','Highlights','Settings']);
  // Sort imports lives under overview; Privacy check and Documents live under recognition after Training.
  assert.match(html,/data-topics="overview"[\s\S]*?data-tool="held"[\s\S]*?<\/nav>/);
  assert.match(html,/data-topics="recognition"[\s\S]*?data-tool="training"[\s\S]*?data-tool="review"[\s\S]*?data-tool="documents"[\s\S]*?<\/nav>/);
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
 test(lang+' empty Overview avoids duplicate backup prompt and Settings collapses Experimental tools with Backup link on Off',()=>{
  const html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
  assert.match(html,/<details class="experimental-tools">/);
  assert.doesNotMatch(html,/<details class="experimental-tools"[^>]*\bopen\b/);
  const {ctx}=adminPage(lang);
  const makeEl=tag=>({tag,textContent:'',innerHTML:'',href:'',className:'',hidden:false,dataset:{},children:[],
   classList:{add(){},remove(){},toggle(){}},replaceChildren(){this.children=[]},append(...kids){this.children.push(...kids)},
   firstElementChild:{append(){}},content:{firstElementChild:{cloneNode:()=>({})}},
   querySelector:()=>({textContent:'',append(){},cloneNode:()=>({})}),querySelectorAll:()=>[],
   getAttribute:a=>a==='href'?'#admin-x':''});
  const nodes=new Map();
  const node=k=>{if(!nodes.has(k)){const el=makeEl(k);el.getAttribute=a=>a==='href'?(k==='.care-add'?(uk?'/upload-uk.html':'/upload.html'):'#admin-'+k):'';nodes.set(k,el)}return nodes.get(k)};
  ctx.document.querySelector=node;
  ctx.document.createElement=tag=>makeEl(tag);
  ctx.AdminCounts={total:()=>'0 photos',videos:()=>0};
  const toolsMap=vm.runInContext('tools',ctx);
  for(const k of ['people','members','backup','held','review','series','covers','discover','homes'])toolsMap.set(k,node(k));
  // Empty album with AdminOverview active: #care-tasks must not repeat Back up the album (notices card covers it).
  ctx.window.AdminOverview={};
  vm.runInContext('drawOverview({totalPhotos:0,totalEvents:0},{review:0,held:{copy:0,frame:0,unsure:0}},null,{folder:"",running:false})',ctx);
  const taskHrefs=node('#care-tasks').children.map(el=>el.href);
  assert.ok(!taskHrefs.includes('#admin-backup'),'empty Overview omits duplicate backup task row');
  // Settings "Is everything ready?": Backup on another disk (Off) links directly to #admin-backup in the same tab.
  vm.runInContext('drawReady({points:[{id:"backupDisk",state:"off"}]})',ctx);
  const bk=node('#care-ready-list').children.find(li=>li.dataset.readyId==='backupDisk');
  assert.ok(bk);
  const meta=bk.children[1];
  const link=meta.children.find(el=>el.className==='ready-link');
  assert.ok(link,'Backup on another disk Off includes Open Backup link');
  assert.equal(link.href,'#admin-backup');
  assert.equal(link.target,undefined);
 });
}
