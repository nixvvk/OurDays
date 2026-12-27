const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const script=(name,lang)=>fs.readFileSync(`dist/${name}${lang==='uk'?'.uk':''}.js`,'utf8');
function load(lang,saved=null,path='/',query='?year=2004',hash='#event=example'){
 const calls=[],picker={};const ctx={window:{},document:{documentElement:{lang},querySelector:()=>picker},location:{pathname:path,search:query,hash,replace:u=>calls.push(u),assign:u=>calls.push(u)},localStorage:{getItem:()=>saved,setItem:(k,v)=>calls.push([k,v])},Intl};
 vm.createContext(ctx);for(const name of ['locale-data.js','locale.js'])vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),ctx);return {L:ctx.window.Locale,picker,calls};
}
test('English default and Ukrainian plural rules',()=>{const en=load('en').L,uk=load('uk').L;assert.equal(en.count(1,'photo'),'1 photo');assert.equal(en.count(21,'event'),'21 events');assert.equal(uk.count(21,'event'),'21 подія');assert.equal(uk.count(12,'event'),'12 подій');assert.equal(en.member('anna'),'Anna');assert.equal(uk.member('anna'),'Анна');});
test('Explicit language links override old preferences and switching preserves the whole deep link',()=>{
 for(const [en,uk] of [['/','/uk.html'],['/admin.html','/admin-uk.html'],['/upload.html','/upload-uk.html']]){
  for(const [lang,here,next,there] of [['en',en,'uk',uk],['uk',uk,'en',en]]){
   const hash=en==='/admin.html'?'#admin-covers':'#event=example';
   const page=load(lang,next,here,'?year=2004',hash);
   assert.deepEqual(page.calls,[]);
   assert.equal(page.picker.value,lang);
   page.picker.value=next;
   page.picker.onchange();
   assert.deepEqual(page.calls,[there+'?year=2004'+hash]);
  }
 }
});
test('Map labels avoid pins, one another and the edge at every zoom',()=>{
 for(const file of ['dist/app.js','dist/app.uk.js']){
  const code=fs.readFileSync(file,'utf8');
  const place=vm.runInNewContext(code.slice(code.indexOf('function mapLabelPosition'),code.indexOf('function drawMap'))+';mapLabelPosition');
  const taken=[{x:390,y:200,width:14,height:14}];
  for(let i=0;i<6;i++){
   const box=place(397,207,75,14,taken,800,420);
   if(!box)break;
   assert.ok(!taken.some(b=>box.x<b.x+b.width&&box.x+box.width>b.x&&box.y<b.y+b.height&&box.y+box.height>b.y));
   taken.push(box);
  }
  assert.ok(taken.length>=3);
  assert.equal(place(397,207,75,14,taken,800,420),null);
  assert.equal(place(12,9,800,16,[],800,420),null);
 }
});
test('Service messages pass through in English and unknown text is left alone',()=>{const en=load('en').L,uk=load('uk').L;assert.equal(en.error('Not found'),'Not found');assert.equal(uk.error('Not found'),'Не знайдено');assert.equal(uk.error('Не знайдено'),'Не знайдено');});
test('Published language pages have only English and Ukrainian choices',()=>{for(const [page,lang] of [['index.html','en'],['uk.html','uk'],['upload.html','en'],['upload-uk.html','uk']]){const html=fs.readFileSync('dist/'+page,'utf8');assert.match(html,new RegExp('lang="'+lang+'"'));assert.doesNotMatch(html,/value="ru"/);assert.match(html,/value="en"/);assert.match(html,/value="uk"/);}});
test('Service messages are English and shown in Ukrainian on Ukrainian pages',()=>{const en=load('en').L,uk=load('uk').L;assert.equal(en.error('Photo not found'),'Photo not found');assert.equal(uk.error('Photo not found'),'Фото не знайдено');assert.equal(uk.error('Wrong name or password'),'Неправильне ім’я або пароль');assert.equal(uk.error('The name “Anna” is on 12 photos: it and this family member cannot be removed while such photos exist'),'Ім’я «Anna» стоїть на 12 фото: прибрати його або цього члена родини не можна, поки є такі фото');assert.equal(uk.error('The text is too long (up to 60 characters) or contains < >'),'Текст задовгий (до 60 знаків) або містить знаки < >');assert.equal(uk.error('Фото не знайдено'),'Фото не знайдено');assert.equal(uk.error('Some new English message'),'Some new English message');});
test('Stored English album text is shown as is in English and translated on Ukrainian pages',()=>{const en=load('en').L,uk=load('uk').L;
 assert.equal(en.content('Porto and surroundings · 1–3 April 2024'),'Porto and surroundings · 1–3 April 2024');assert.equal(uk.content('Porto and surroundings · 1–3 April 2024'),'Порту та околиці · 1–3 квітня 2024');
 assert.equal(uk.content('Kraków · 29 September — 7 October 2025'),'Краків · 29 вересня — 7 жовтня 2025');assert.equal(uk.content('Italy and France · 4–8 August 2025'),'Італія і Франція · 4–8 серпня 2025');
 assert.equal(uk.content('April in Horley'),'Квітень in Horley');assert.equal(uk.content('Steventon'),'Steventon');assert.equal(uk.content('No location'),'Без геопозначки');assert.equal(uk.content('Zimbabwe'),'Зімбабве');});

test('event naming keeps literal family titles and uses prepared translations',()=>{
 const en=load('en').L,uk=load('uk').L;
 const event={title:'April in Porto',titleSource:'auto',titleUk:'Квітень · Порту'};
 assert.equal(uk.eventTitle(event),event.titleUk);
 assert.equal(en.eventTitle(event),event.title);
 assert.equal(uk.eventTitle({...event,titleSource:'person'}),event.title);
 assert.equal(uk.eventTitle({title:'April'}),'Квітень');
 const app=fs.readFileSync('dist/app.uk.js','utf8');
 assert.match(app,/Locale\.eventTitle\(e\)/);
 assert.match(app,/payload\[key\]===editValue\(state.current,key\)/);
});

// Exercise the same recommendations and links in both generated pages.
// An unconfigured session keeps this unit test offline and signed out.
test('the admin count breakdown separates adjustments and visible totals in both languages',()=>{
 for(const lang of ['en','uk']){
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="photo-counts"/);
  const rows=ctx.countBreakdown({published:8,purged:1,hidden:2,removed:1,unlinked:1,other:2,distinct:5,repeated:1,totalPhotos:6});
  assert.deepEqual(Array.from(rows,r=>r[1]),[8,-1,-2,-1,-1,2,5,1,6]);
  assert.equal(rows[8][0],lang==='uk'?'Усього в альбомі':'Album total');
 }
});
function adminPage(lang,search=''){
 const html=fs.readFileSync(lang==='uk'?'dist/admin-uk.html':'dist/admin.html','utf8');
 const links=Array.from(html.matchAll(/href="([^"]+)" data-tool="([^"]+)"/g),
  ([,href,tool])=>({dataset:{tool},href,closest(){return null}}));
 const docListeners={};
 const document={
  addEventListener(type,fn){(docListeners[type] ||= []).push(fn)},querySelector(){return {addEventListener(){}}},
  querySelectorAll(selector){return selector==='[data-tool]'?links:[]}
 };
 const L=load(lang).L,ctx={document,Locale:L,AdminCounts:vm.runInNewContext(fs.readFileSync('dist/admin-counts.js','utf8')+'AdminCounts',{Locale:L}),window:{addEventListener(){}},location:{hash:'',search},URLSearchParams,
  fetch:async()=>({ok:true,json:async()=>({configured:false})})};
 ctx.AdminOverview=vm.runInNewContext(script('admin-overview',lang)+'AdminOverview',{Locale:L,AdminCounts:ctx.AdminCounts,esc:String,window:{}});
 vm.runInNewContext(script('admin-family',lang)+script('admin-held-names',lang)+script('admin-own-adds',lang)+script('admin-tell-us',lang)+script('admin-short-home',lang)+script('admin-held-dates',lang)+script('admin',lang),ctx);
 return {ctx,html,links,docListeners};
}
for(const lang of ['en','uk']){
 test(lang+' music labels are escaped and multipart audio keeps its browser boundary',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/data-tool="music"/);
  assert.match(html,lang==='uk'?/Додати композицію/:/Add a track/);
  const row=ctx.trackRow({id:'abc',title:'<b>"',artist:'Singer & group',format:'mp3',seconds:125});
  assert.ok(row.includes('&lt;b&gt;&quot;')&&row.includes('Singer &amp; group'));
  assert.ok(row.includes('2:05')&&row.includes('/api/admin/music/abc/audio'));
  assert.ok(row.includes(lang==='uk'?'Видалити композицію':'Delete track'));
  ctx.FormData=class {};
  let post;
  ctx.fetch=async (url,options)=>{post=options;return {ok:true,json:async()=>({})}};
  const file=new ctx.FormData();
  await ctx.api('/api/admin/music',file);
  assert.equal(post.body,file);
  assert.equal(post.headers,undefined);
  await ctx.api('/api/admin/music/abc',{title:'New'});
  assert.equal(post.headers['Content-Type'],'application/json');
  assert.equal(post.body,'{"title":"New"}');
  assert.equal(ctx.trackTitleFromFile('Jingle_Bells - Choir.mp3'),'Jingle Bells - Choir');
  assert.equal(ctx.trackTitleFromFile('Song.v2.flac'),'Song.v2');
  assert.equal(ctx.trackTitleFromFile('no extension'),'no extension');
 });
 test(lang+' recognition routes, scan completion, distinct counts, groups and the server audit size',()=>{
  const {ctx,html}=adminPage(lang);
  const recNav=html.match(/data-topics="recognition"[\s\S]*?<\/nav>/)?.[0]||'';
  assert.ok(recNav.includes('data-tool="training"'));
  for(const kind of ['people','pets']){
   assert.match(html,new RegExp('id="'+kind+'-recognition"'));
   assert.ok(recNav.includes('data-tool="'+kind+'"'));
  }
  assert.equal((html.match(/data-rec-tab="results"/g)||[]).length,2);
  const m={id:'a',name:'A <name>',group:'family',confirmed:4,waiting:0,found:3,tagged:2,checked:true};
  const scan={state:'done',job:71,finished:'2024-01-03T08:00:00Z'};
  for(const state of ['running','queued','paused','failed','idle']){
   assert.equal(ctx.memberStatus(m,{...scan,state}),'');
  }
  assert.equal(ctx.memberStatus({...m,checked:false},scan),'');
  assert.equal(ctx.memberStatus(m,{state:'done'}),'');
  assert.equal(ctx.memberStatus(m,{...scan,finished:false}),'');
  assert.equal(ctx.memberStatus(m,{...scan,job:''}),'');
  assert.equal(ctx.scanSummary({...scan,finished:true}),lang==='uk'?'Перевірку завершено':'Check complete');
  assert.match(ctx.memberStatus({...m,audit:{state:'passed',enabled:false}},scan),lang==='uk'?/вимкнено/:/is off/);
  assert.match(ctx.accuracyStep({...m,audit:{state:'insufficient',required:100,remaining:12}}),/88/);
  assert.match(ctx.accuracyStep({...m,audit:{state:'none',required:100,remaining:110}}),/data-accuracy/);
  assert.equal(ctx.memberStatus(m,scan),lang==='uk'?'Усі фото перевірено':'All photos checked');
  assert.match(ctx.scanSummary({state:'running',done:91,total:240}),/91 \/ 240.*<progress/);
  assert.doesNotMatch(ctx.scanSummary({state:'failed'}),/<progress/);
  const retry={state:'paused',planned:165,required:165,checked:165,remaining:21};
  assert.match(ctx.accuracyStep({...m,audit:retry}),/21 \/ 100/);
  assert.doesNotMatch(ctx.accuracyStep({...m,audit:retry}),/<progress/);
  const audit={state:'running',checked:22,planned:128,required:120};
  const person={...m,waiting:61,audit};
  const data={members:[person],scan,folds:{notFamily:{groups:5,faces:15},later:{groups:2}}};
  const cards=ctx.resultCards(data,'people',8);
  assert.match(cards,/A &lt;name&gt;/);
  assert.match(cards,/22 \/ 128.*106/);
  assert.match(cards,/data-accuracy="a"/);
  assert.match(cards,/data-result-view="waiting"[^>]*>[^<]+<b>61/);
  assert.match(cards,/data-fold="notFamily".*5.*15/);
  assert.match(cards,/data-fold="later".*2/);
  assert.match(cards,/data-fold="open".*8/);
  assert.doesNotMatch(ctx.accuracyStep({...person,audit:{...audit,state:'none',remaining:2}}),/data-accuracy/);
  assert.match(ctx.memberStatus({...person,audit:{paused:'correction'}},scan),lang==='uk'?/після виправлення/i:/after your correction/);
  const pets=ctx.resultCards({...data,folds:{notOurs:{groups:1,photos:17}}},'pets');
  assert.match(pets,/data-fold="notOurs".*17/);
  assert.doesNotMatch(pets,/data-accuracy|data-fold="notFamily"/);
  const petFolds=ctx.resultCards({...data,folds:{notOurs:{photos:3},later:{photos:9}}},'pets');
  assert.match(petFolds,/data-fold="notOurs"[^>]*>[^<]*3/);
  assert.match(petFolds,/data-fold="later"[^>]*>[^<]*9/);
  const photo={date:'2003-01-01',datePrecision:'year',place:'Hill <b>',thumb:'/a',full:'/b',face:'21'};
  const page=ctx.resultPage(m,'found',24,{photos:[photo],total:50});
  assert.match(page,/2003 · Hill &lt;b&gt;/);
  assert.match(page,/data-not-result="0"/);
  assert.match(page,/data-result-page="0".*25–25 \/ 50.*data-result-page="25"/);
  assert.doesNotMatch(ctx.resultPage(m,'tagged',0,{photos:[photo],total:1}),/data-not-result/);
  assert.doesNotMatch(ctx.resultPage(m,'tagged',0,{photos:[{...photo,canRemove:true}],total:1}),/data-not-result/);
  assert.doesNotMatch(ctx.resultPage(m,'found',0,{photos:[{...photo,hidden:true}],total:1}),/data-not-result|<img|Hill/);
  assert.doesNotMatch(ctx.resultPage(m,'confirmed',0,{photos:[{...photo,face:null}],total:1}),/data-not-result/);
  assert.match(ctx.resultPage(m,'confirmed',0,{photos:[{...photo,face:null,canRemove:true}],total:1}),/data-not-result/);
  assert.doesNotMatch(ctx.resultPage(m,'confirmed',0,{photos:[{...photo,canRemove:false}],total:1}),/data-not-result/);
  const external=fixIn=>ctx.resultPage(m,'confirmed',0,{photos:[{...photo,face:null,canRemove:false,fixIn}],total:1});
  assert.match(external('pets'),/data-edit-pet="0"/);
  assert.match(external('library'),lang==='uk'?/фототеці/:/original photo library/);
  assert.match(external('names'),lang==='uk'?/Історія/:/History/);
  assert.doesNotMatch(external('pets'),/data-not-result/);
  assert.match(ctx.petReviewTile(photo,'<button>Return</button>'),/data-full="\/b".*<small>2003 · Hill &lt;b&gt;<\/small>/);
 });
 test(lang+' results keep the latest page, ask before a correction, undo the exact batch and ignore late reads',async()=>{
  const {ctx}=adminPage(lang);
  const fields=new Map();
  const field=s=>{
   if(!fields.has(s))fields.set(s,{innerHTML:'',textContent:'',querySelectorAll:()=>[],querySelector:()=>null,
    replaceChildren(){this.innerHTML=this.textContent=''},insertAdjacentHTML(where,value){this.innerHTML+=value}});
   return fields.get(s);
  };
  ctx.document.querySelector=field;
  Object.assign(ctx,{clearTimeout(){},closeViewer(){},resetFacesTraining(){},stopPeopleTimer(){}});
  const data={members:[{id:'m 1',name:'Sample',confirmed:2,found:1}],scan:{state:'done',job:5}};
  const page={revision:9,total:1,photos:[{photo:'p',face:'f',full:'/f',thumb:'/t',place:'Bay'}]};
  const reads=[],writes=[];
  let release,slow=false,allow=false,warning='';
  ctx.askAdmin=async(kind,title,action,text)=>{warning=text;return allow};
  ctx.api=async(path,body)=>{
   if(body){writes.push([path,JSON.parse(JSON.stringify(body))]);return {removed:true,paused:true,batch:41}}
   reads.push(path);
   if(slow)return new Promise(resolve=>{release=resolve});
   return path.includes('?kind=')?data:page;
  };
  ctx.startRecognition('people',false);
  const r=vm.runInContext('recognition',ctx);
  assert.equal(r.teach.hidden,false);
  await ctx.recognitionClick(r,{recTab:'results'});
  assert.equal(r.teach.hidden,true);
  assert.match(r.matches.innerHTML,/Sample/);
  slow=true;
  const old=ctx.loadResultPage(r,'m 1','confirmed');
  slow=false;
  await ctx.loadResultPage(r,'m 1','found');
  release({...page,photos:[]});await old;
  assert.equal(r.detail.view,'found');
  assert.match(r.matches.innerHTML,/Bay/);
  assert.match(reads.at(-1),/m%201\?view=found&offset=0&limit=24/);
  await ctx.correctResult(r,0);
  assert.match(warning,lang==='uk'?/тесту/:/accuracy test/);
  assert.equal(writes.length,0);
  allow=true;
  await ctx.correctResult(r,0);
  assert.deepEqual(writes[0],['/api/admin/recognition/results/m%201/not',{view:'found',photo:'p',face:'f',revision:9}]);
  assert.match(r.answer.innerHTML,/data-undo-name/);
  await ctx.recognitionClick(r,{reportRefresh:''});
  await ctx.recognitionClick(r,{undoName:''});
  assert.deepEqual(writes[1],['/api/admin/recognition/results/undo',{batch:41}]);
  assert.equal(r.undo,null);
  await ctx.recognitionClick(r,{reportRefresh:''});
  const visits=[];
  Object.assign(ctx,{loadOtherFaces:async state=>visits.push(state),focusTrainingPanel(){}});
  for(const fold of ['later','notFamily'])await ctx.recognitionClick(r,{fold});
  assert.deepEqual(visits,['later','not_relative']);
  slow=true;
  const late=ctx.loadResultPage(r,'m 1','found');
  ctx.resetRecognition();
  release(page);await late;
  assert.equal(r.matches.innerHTML,'');
  assert.equal(r.shell.hidden,true);
  // A manual pet belongs in the existing label editor. Locate its exact tile without removing anything.
  slow=false;
  vm.runInContext("petPanel={photos:{chosen:{manual:'m 1'}}}",ctx);
  ctx.startRecognition('pets',true);
  const pets=vm.runInContext('recognition',ctx);
  pets.detail={id:'m 1',page:{photos:[{photo:'chosen',fixIn:'pets',face:null,canRemove:false}]}};
  let focused;
  ctx.focusTrainingPanel=tile=>{focused=tile};
  field('#pet-assigned').querySelectorAll=()=>['other','chosen'].map(key=>({dataset:{petRemove:key},closest:()=>key}));
  await ctx.recognitionClick(pets,{editPet:'0'});
  assert.equal(field('#pet-edits').open,true);
  assert.equal(pets.teach.hidden,false);
  assert.equal(focused,'chosen');
  assert.equal(writes.length,2);
  ctx.resetRecognition();
 });
}

test('temporary outages retry the current photo and polling without replaying writes',async()=>{
 for(const lang of ['en','uk']){
  const {ctx}=adminPage(lang);
  assert.equal(ctx.retryDelay('17'),17000);
  assert.equal(ctx.retryDelay('-2'),10000);
  assert.equal(ctx.retryDelay('99999'),120000);
  const app=script('app',lang);
  const source=app.slice(app.indexOf('async function retryFullPhoto'),app.indexOf('let lightVersion='));
  let timer,active=true,reloads=0,failures=0;
  Object.assign(ctx,{readOnly:true,$:()=>({}),setTimeout:(fn,delay)=>{timer={fn,delay}},
   fetch:async path=>{assert.equal(path,'/api/health');return {status:503,headers:{get:()=> '14'}}}});
  vm.runInContext(source,ctx);
  const run=i=>ctx.retryFullPhoto(()=>active,()=>reloads++,()=>failures++,i);
  await run(0);assert.equal(timer.delay,14000);timer.fn();assert.equal(reloads,1);
  await run(1);active=false;timer.fn();assert.equal(reloads,1);
  active=true;await run(40);assert.equal(failures,1);
  ctx.fetch=async()=>({status:403});await run(3);assert.equal(failures,2);
 }
});

test('visitors see no event editing; a signed-in administrator does',async()=>{
 for(const lang of ['en','uk']){
  const app=script('app',lang);
  const source=app.slice(app.indexOf('async function adminSignedIn'),app.indexOf('async function updateEvent'));
  let signedIn=false;const asked=[];const availability={textContent:'x'},root={dataset:{}};
  const ctx={readOnly:true,sharedEdits:{},canEdit:true,canRemovePhotos:true,canDownload:false,canRemoveEvents:true,
   state:{events:[]},document:{documentElement:root},$:s=>s==='#edit-availability'?availability:{open:false},
   applySharedEdits(){},refreshCatalogCounts:async()=>{},render(){},renderEvent(){},JSON,
   fetch:async(path,options)=>{asked.push(path);if(path==='/api/admin/session')return {ok:true,json:async()=>({authenticated:signedIn})};
    return {ok:true,json:async()=>({edits:{},photoRemoval:true,eventRemoval:true,downloads:true})}}};
  vm.createContext(ctx);vm.runInContext(source+';this.refresh=refreshSharedEdits;this.flags=()=>({canEdit,canRemovePhotos,canRemoveEvents,canDownload});',ctx);
  vm.runInContext('var canEdit=true,canRemovePhotos=true,canRemoveEvents=true,canDownload=false,sharedEdits={};',ctx);
  await ctx.refresh();
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.flags())),{canEdit:false,canRemovePhotos:false,canRemoveEvents:false,canDownload:true});
  assert.equal(root.dataset.editable,undefined);assert.equal(availability.textContent,'');
  assert.deepEqual(asked,['/api/album-edits','/api/admin/session']);
  signedIn=true;await ctx.refresh();
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.flags())),{canEdit:true,canRemovePhotos:true,canRemoveEvents:true,canDownload:true});
  assert.equal(root.dataset.editable,'true');assert.notEqual(availability.textContent,'');
  assert.match(app,/fetch\('\/api\/admin\/events\/'\+encodeURIComponent/);assert.ok(!app.includes("fetch('/api/events/'"));
 }
});

for(const lang of ['en','uk']){
 test(lang+' pending transfers belong to the completed backup',()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="backup-pending"/);
  assert.match(html,/id="backup-originals"/);
  assert.equal(ctx.originalGaps({ok:false,missingOriginals:2}),'');
  assert.equal(ctx.originalGaps({ok:true}),'');
  for(const n of [0,2])assert.equal(ctx.originalGaps({ok:true,missingOriginals:n}),
   (lang==='uk'?'Фото без збереженого оригіналу':'Photos without a saved original')+' · '+n);
  assert.equal(ctx.pendingTransfers({ok:false,pendingUploads:2}),'');
  assert.equal(ctx.pendingTransfers({ok:true}),'');
  for(const n of [0,2])assert.equal(ctx.pendingTransfers({ok:true,pendingUploads:n}),
   (lang==='uk'?'Файлів для повторного надсилання після відновлення':'Files to resend after restoring')+' · '+n);
 });
 test(lang+' confirmations cancel safely and resist duplicate submits',async()=>{
  const {ctx,links,html}=adminPage(lang);
  assert.match(html,/id="admin-confirm" aria-labelledby="confirm-title" aria-describedby="confirm-text"/);
  assert.match(html,/id="confirm-cancel" type="button" autofocus/);
  assert.doesNotMatch(script('admin',lang),/\bconfirm\s*\(/);
  const fields=new Map();
  function node(key){
   if(!fields.has(key))fields.set(key,{dataset:{},classList:{toggle(){}},querySelector:node,
    setAttribute(){},removeAttribute(k){delete this[k]},scrollIntoView(){},focus(){}});
   return fields.get(key);
  }
  ctx.document.querySelector=node;
  for(const link of links)link.querySelector=selector=>({textContent:link.dataset.tool,cloneNode(){return selector}});
  node('.care-symbol').replaceChildren=()=>{};
  const form=node('form'),dialog=node('#admin-confirm'),ok=node('#confirm-ok');
  form.elements={current:node('input')};
  dialog.showModal=()=>{dialog.open=true};
  dialog.close=()=>{dialog.open=false;dialog.onclose()};
  let calls=0;
  const ask=()=>ctx.askAdmin('accounts','Question','Remove','Details',{password:true,submit:async()=>{
   if(++calls===1)throw Error('Try again');
   return true;
  }});
  const cancel=ask();
  form.elements.current.value='example';
  node('#confirm-cancel').onclick();
  assert.equal(await cancel,false);
  assert.equal(calls,0);
  assert.equal(form.elements.current.value,'');
  const result=ask(),event={preventDefault(){},submitter:ok};
  assert.equal(await ask(),false);
  await form.onsubmit(event);
  assert.equal(node('#confirm-error').textContent,'Try again');
  assert.ok(dialog.open);
  const first=form.onsubmit(event);
  await form.onsubmit(event);await first;
  assert.equal(await result,true);
  assert.equal(calls,2);
  assert.equal(node('#confirm-error').textContent,'');
 });
 test(lang+' the first backup with videos names its size before it starts',()=>{
  const {ctx}=adminPage(lang),fields=new Map();
  function node(key){
   if(!fields.has(key))fields.set(key,{elements:{folder:{}},classList:{toggle(){}},querySelector:node});
   return fields.get(key);
  }
  ctx.document.querySelector=node;ctx.clearTimeout=ctx.setTimeout=()=>{};
  const uk=lang==='uk',shown=status=>{ctx.showBackup({folder:'/disk',sameDisk:false,last:null,...status});return node('#backup-status').textContent};
  vm.runInContext('showBackup=value=>{backup=value;renderBackup()}',ctx);
  const firstVideos={count:12,bytes:34.5e9};
  assert.match(shown({firstVideos}),uk?/Відео: 12, разом 34\.5 ГБ\. Перевірте.*кілька годин\.$/:/Videos: 12, together 34\.5 GB\. Check.*take hours\.$/);
  assert.doesNotMatch(shown({}),uk?/відео/i:/video/i);
  const last={at:'2026-07-04T10:00:00Z',ok:true,files:9,bytes:5e9,copied:9,videosMissing:{count:3,bytes:12e9,space:8.1e9,lost:0}};
  assert.match(shown({last}),uk?/Відео, яких немає в цій копії: 3, разом 12\.0 ГБ\. Фото збережено\. На диску для копії бракує місця: 8\.1 ГБ\./:/Videos not in this backup: 3, together 12\.0 GB\. The photos are saved\. .* more space: 8\.1 GB\./);
  const lost=shown({last:{...last,videosMissing:{count:0,bytes:0,space:0,lost:2}}});
  assert.match(lost,uk?/під час відновлення: 2/:/could not bring back: 2/);assert.doesNotMatch(lost,/12\.0/);
  const point=ctx.normalizeReady({points:[{id:'backupDisk',state:'needs',missingVideos:3,missingSpace:8.1e9}]}).find(p=>p.id==='backupDisk');
  assert.equal(ctx.readyInfo(point).needs,uk?'Відео, які не вміщаються на диск для копії: 3. Бракує місця: 8.1 ГБ. Виберіть більший диск.':'Videos that do not fit on the backup disk: 3. Space missing: 8.1 GB. Choose a larger disk.');
  const copying=shown({firstVideos,running:true,progress:{step:'photos',done:3,of:40,bytes:1.25e9,ofBytes:34.5e9}});
  assert.equal(copying,uk?'Копіюю файли: 3 з 40 · 1.3 ГБ / 34.5 ГБ':'Copying files: 3 of 40 · 1.3 GB / 34.5 GB');
  assert.equal(shown({running:true,progress:{step:'photos',done:3,of:40,bytes:5,ofBytes:9e6}}),uk?'Копіюю файли: 3 з 40':'Copying files: 3 of 40');
 });
 test(lang+' the latest backup requires its own completed drill',()=>{
  const {drillSummary}=adminPage(lang).ctx;
  const drill={at:'2025-03-01T10:00:00Z',current:true,state:'passed',checks:[]};
  const pending=drillSummary({});
  assert.match(pending,lang==='uk'?/ще не перевіряли/:/restore check yet/);
  assert.match(drillSummary({drill}),/2025/);
  assert.ok(!drillSummary({drill}).includes(pending));
  drill.state='incomplete';
  assert.match(drillSummary({drill}),lang==='uk'?/не завершено.*ще раз/:/did not finish.*again/);
  drill.current=false;
  assert.ok(drillSummary({drill}).startsWith(pending));
  drill.current=true;drill.state='failed';drill.checks=['totalEvents','hidden photos'];
  assert.match(drillSummary({drill}),lang==='uk'?/Кількість подій, Приховані фото/:/Event count, Hidden photos/);
 });
 test(lang+' admin prioritizes privacy and unpublished photos before routine tasks',()=>{
  const {carePlan}=adminPage(lang).ctx;
  const library={totalPhotos:4}, inbox={review:1,held:{copy:0,frame:1,unsure:2},people:9000};
  const groups={available:true,compact:{},open:3};
  const copy={folder:'test',sameDisk:false,last:{ok:true},running:false};
  const plan=()=>carePlan(library,inbox,groups,copy);
  assert.equal(plan().next.key,'held');
  inbox.peopleReady=false;
  assert.equal(plan().next.key,'people');
  delete inbox.peopleReady;
  inbox.held={copy:0,frame:0,unsure:0};
  assert.equal(plan().next.key,'review');
  inbox.held={copy:0,frame:1,unsure:2};
  inbox.review=0;
  assert.equal(plan().next.key,'held');
  assert.equal(plan().next.amount,3);
  inbox.held={copy:0,frame:0,unsure:0};
  assert.equal(plan().next.key,'people');
  inbox.peopleReady=true;
  assert.equal(plan().next.key,'series');
  groups.open=0;
  assert.equal(plan().next.key,'album');
  assert.ok(plan().rows.some(row=>row.key==='people'));
  delete inbox.people;
  assert.ok(!plan().rows.some(row=>row.key==='people'));
  assert.equal(carePlan(library,inbox,groups,null).next.key,'refresh');
  assert.equal(carePlan(library,inbox,null,copy).next.key,'refresh');
  assert.equal(carePlan(library,null,groups,copy).next.key,'refresh');
  assert.equal(carePlan(null,inbox,groups,copy).next.key,'refresh');
  copy.drill={at:'2025-03-01T10:00:00Z',current:true,state:'failed',checks:['totalEvents']};
  assert.equal(plan().next.key,'backup');
  assert.equal(plan().next.label,lang==='uk'?'Помилка перевірки відновлення':'Restore check failed');
  copy.drill.state='incomplete';
  assert.equal(plan().next.label,lang==='uk'?'Перевірку не завершено':'Restore check incomplete');
  copy.drill.current=false;
  assert.equal(plan().next.key,'album');
  delete copy.drill;
  copy.sameDisk=true;
  assert.equal(plan().next.key,'backup');
  assert.equal(plan().next.label,lang==='uk'?'Той самий диск':'Same drive');
  copy.sameDisk=null;
  assert.equal(plan().next.key,'backup');
  assert.equal(plan().next.label,lang==='uk'?'Стан невідомий':'Status unavailable');
  copy.sameDisk=false;
  copy.running=true;
  copy.startedAt='2026-02-01T10:00:00Z';
  copy.last={ok:true,at:'2025-03-01T10:00:00Z'};
  copy.stalled=true;
  assert.equal(plan().next.key,'backup');
  assert.match(plan().next.description,lang==='uk'?/15 хвилин/:/15 minutes/);
  assert.match(plan().next.description,/2026/);
  assert.match(plan().next.description,/2025/);
  copy.stalled=false;
  assert.equal(plan().next.key,'album');
  copy.running=false;
  copy.last={ok:true,at:'2025-03-01T10:00:00Z',videosMissing:{count:3,bytes:2e9,space:1e9,lost:0}};
  assert.equal(plan().next.key,'backup');
  assert.equal(plan().next.label,lang==='uk'?'Бракує відео':'Videos missing');
  copy.last.videosMissing={count:0,bytes:0,space:0,lost:3};
  assert.equal(plan().next.key,'album');
  copy.last={ok:false,at:'2026-03-01T10:00:00Z',error:'The backup was stopped'};
  assert.equal(plan().next.key,'backup');
  assert.match(plan().next.description,lang==='uk'?/жодної успішної/:/No backup has ever completed/);
  copy.last.lastSuccess='2025-03-01T10:00:00Z';
  assert.match(plan().next.description,/2025/);
  groups.compact=null;
  assert.equal(plan().next.key,'series');
  library.totalPhotos=0;
  assert.equal(plan().next.key,'members');
  assert.equal(carePlan(library,inbox,groups,copy,true).next.key,'upload');
 });
 test(lang+' family names suggest distinct import codes within the server limit',()=>{
  const {suggestedCode}=adminPage(lang).ctx;
  assert.equal(suggestedCode('Élodie',new Set(['elodie','elodie-2'])),'elodie-3');
  assert.equal(suggestedCode('Μαρία',new Set(['person'])),'person-2');
  assert.match(suggestedCode('123'+ 'Ab'.repeat(30),new Set()),/^[a-z][a-z0-9-]{0,30}$/);
 });
 test(lang+' administration links open their own section and preserve older bookmarks',()=>{
  const {ctx,html,links}=adminPage(lang);
  assert.equal(ctx.destination(),'overview');
  for(const key of ['overview','review','held','series','stacks','removed','hidden','members','settings','backup','accounts','history']){
   const {href}=links.find(a=>a.dataset.tool===key);
   assert.ok(html.includes('id="admin-'+key+'"'));
   ctx.location.hash=href;
   assert.equal(ctx.destination(),key);
  }
  assert.equal(links.find(a=>a.dataset.tool==='people').href,'?people=1');
  ctx.location.hash='#admin-years';
  assert.equal(ctx.destination(),'hidden');
  ctx.location.hash='#admin-log';
  assert.equal(ctx.destination(),'history');
  ctx.location.hash='#unknown';
  assert.equal(ctx.destination(),'overview');
  assert.equal(adminPage(lang,'?stack=example').ctx.destination(),'stacks');
 });
}

for(const lang of ['en','uk']){
 test(lang+' long face refreshes keep the filter and offset and only repeat reads',()=>{
  const {ctx}=adminPage(lang);
  const timers=[],calls=[];
  ctx.setTimeout=(fn,delay)=>{timers.push({fn,delay});return timers.length};
  ctx.clearTimeout=()=>{};
  ctx.loadPeople=(...args)=>calls.push(args);
  ctx.state={refreshing:true,view:'next',person:'anna',offset:7,card:null};
  vm.runInContext('peopleState=state;peopleWork.hidden=false',ctx);
  ctx.waitForPeople(ctx.state,30);
  assert.equal(timers[0].delay,30000);
  timers[0].fn();
  assert.deepEqual(calls,[['next','anna',7,'',31]]);
  ctx.waitForPeople(ctx.state,31);
  vm.runInContext('peopleState=null',ctx);
  timers[1].fn();
  assert.equal(calls.length,1);
 });
 test(lang+' unnamed groups use absolute page offsets and pet filters keep example counts distinct',()=>{
  const {ctx}=adminPage(lang);
  const state={view:'discover',total:26,groups:[{offset:12},{offset:13}],pets:{p:{name:{uk:'Листок',en:'Leaf'},examples:3}}};
  ctx.fixture=state;
  vm.runInContext('peopleState=fixture',ctx);
  assert.deepEqual({...ctx.relativePage(state)},{number:2,pages:3,first:13,last:14});
  const requests=[];
  ctx.loadPeople=(...args)=>requests.push(args);
  for(const n of [0,2.1,3,4])ctx.browseRelatives(n);
  assert.deepEqual(requests,[['discover','',24,'',0,true]]);
  Object.assign(state,{view:'people',person:'@later'});
  ctx.browseRelatives(1);
  assert.deepEqual(requests[1],['people','@later',0,'',0,true]);
  const fields=new Map(),buttons=[];
  ctx.document.querySelector=s=>{
   if(!fields.has(s))fields.set(s,{replaceChildren(){buttons.length=0},append(b){buttons.push(b)},querySelector:()=>({})});
   return fields.get(s);
  };
  ctx.document.createElement=()=>({dataset:{},setAttribute(){}});
  Object.assign(state,{view:'next',person:'p',refreshing:true,update:'failed'});
  ctx.petGroups(state);
  assert.equal(fields.get('#pet-empty').hidden,true);
  assert.match(buttons[0].textContent,/ · 3$/);
  assert.match(ctx.personOptions([], '',state.pets,{p:0}),/ · 0<\/option>/);
  assert.match(ctx.updateMessage(state),lang==='uk'?/невдалі/:/retry failed/);
  assert.match(ctx.updateTitle(state),lang==='uk'?/недоступні/:/unavailable/);
  state.refreshing=false;
  ctx.petGroups(state);
  assert.equal(fields.get('#pet-empty').hidden,false);
 });
 test(lang+' pets are grouped separately and excluded from human-only pickers',()=>{
  const {ctx,html}=adminPage(lang);
  vm.runInContext("peopleState={pets:{p:{name:{uk:'Ферн',en:'Fern <test>'},examples:2}}}",ctx);
  const choices=vm.runInContext("personOptions([], '',peopleState.pets)",ctx);
  assert.ok(choices.includes(lang==='uk'?'Тварини':'Pets'));
  assert.ok(choices.includes(lang==='uk'?'Ферн':'Fern &lt;test&gt;'));
  assert.ok(!ctx.personOptions([], '').includes('optgroup'));
  assert.ok(html.includes('id="people-pet-help"'));
 });
 test(lang+' People shows position, photo coverage and the last confirmed selection separately',()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="people-saved" role="status"/);
  const state={view:'people',card:{faces:Array(10)},offset:13,total:27,groups:[{offset:12,count:36},{offset:13,count:25}]};
  const position=ctx.peoplePosition(state);
  assert.match(position,lang==='uk'?/Група 14 з 27.+Показано фото · 10 з 25/:/Group 14 of 27.+Photos shown · 10 of 25/);
  assert.equal(ctx.peoplePosition({...state,card:null}),'');
  assert.equal(ctx.peoplePosition({...state,view:'guided'}),'');
  assert.match(ctx.peopleReceipt('confirm',7,10),lang==='uk'?/Підтверджено облич · 7.+Без змін · 3/:/Faces confirmed · 7.+Left unchanged · 3/);
  assert.equal(ctx.peopleReceipt('undo',0,10),'');
  assert.equal(ctx.peopleReceipt('advance',0,0),'');
 });
 test(lang+' conflict reads once, retains only identical questions and never submits a second answer',async()=>{
  const {ctx}=adminPage(lang);
  const fields=new Map(),inputs=[{value:'71',checked:true},{value:'72',checked:false}];
  const field=s=>{
   if(!fields.has(s))fields.set(s,{scrollIntoView(){}});
   return fields.get(s);
  };
  ctx.document.querySelector=field;
  ctx.document.querySelectorAll=s=>s.endsWith(':checked')?inputs.filter(i=>i.checked):inputs;
  const before={available:true,view:'people',person:'@named',offset:1,card:{member:'anna',faces:[{id:'71'},{id:'72'}]}};
  ctx.drawPeople=()=>{inputs.forEach(i=>i.checked=true);field('#people-name').value='anna'};
  ctx.updatePeopleSelection=()=>{};
  ctx.waitForPeople=()=>{};
  const session=vm.runInContext('peopleSession',ctx),version=vm.runInContext('navigation',ctx);
  let page=before;
  const reads=[];
  ctx.api=async(path,body)=>{reads.push([path,body]);return page};
  field('#people-name').value='sky';
  await ctx.refreshAfterConflict(before,session,version);
  assert.deepEqual(reads,[['/api/admin/people?view=people&person=%40named&offset=1',undefined]]);
  assert.equal(field('#people-name').value,'sky');
  assert.deepEqual(inputs.map(i=>i.checked),[true,false]);
  assert.match(field('#people-retry').textContent,lang==='uk'?/Нічого не збережено/:/Nothing was saved/);
  page={...before,card:{...before.card,faces:[{id:'71'},{id:'73'}]}};
  await ctx.refreshAfterConflict(before,session,version);
  assert.deepEqual(inputs.map(i=>i.checked),[false,false]);
  assert.equal(field('#people-name').value,'anna');
  ctx.api=async()=>{throw Error('offline')};
  await ctx.refreshAfterConflict(before,session,version);
  assert.equal(field('#people-actions').hidden,true);
  assert.match(field('#people-retry').textContent,lang==='uk'?/Оновіть групи/:/Refresh groups/);
 });
 test(lang+' reject a named group even when all faces are unchecked, without confirming anyone',()=>{
  const {ctx}=adminPage(lang);
  const fields=new Map();
  const field=selector=>{
   if(!fields.has(selector))fields.set(selector,{});
   return fields.get(selector);
  };
  const photos=[{ready:'yes'},{ready:'yes'}];
  const inputs=photos.map((dataset,i)=>({value:String(i+1),checked:true,
   closest:()=>({querySelector:()=>({dataset})})}));
  const card={member:'anna',faces:inputs.map(input=>({id:input.value,assigned:[]}))};
  ctx.card=card;
  vm.runInContext("peopleState={card,view:'next'};peopleWork.querySelectorAll=()=>[]",ctx);
  ctx.document.querySelector=field;
  ctx.document.querySelectorAll=selector=>selector.endsWith(':checked')?inputs.filter(el=>el.checked):inputs;
  Object.assign(field('#people-name'),{value:'anna',options:[]});
  const reject=field('[data-people-action="reject"]');
  const confirm=field('[data-people-action="confirm"]');
  ctx.updatePeopleSelection();
  assert.equal(reject.disabled,false);
  card.faces[1].samePhotoAs=1;
  ctx.updatePeopleSelection();
  assert.equal(confirm.disabled,true);
  assert.match(field('#people-conflict').textContent,lang==='uk'?/по одному обличчю.+1, 2/:/one face per photo.+1, 2/);
  assert.equal(reject.disabled,false);
  inputs[0].checked=false;
  ctx.updatePeopleSelection();
  assert.equal(confirm.disabled,false);
  assert.equal(field('#people-conflict').textContent,'');
  assert.equal(field('#people-ruleout').hidden,true);
  inputs[1].checked=false;
  ctx.updatePeopleSelection();
  assert.equal(field('#people-ruleout').hidden,false);
  assert.equal(reject.disabled,false);
  assert.equal(confirm.disabled,true);
  assert.equal(field('#people-all').hidden,false);
  ctx.secondary=['later','dismiss','reopen'].map(peopleAction=>({dataset:{peopleAction}}));
  vm.runInContext('peopleWork.querySelectorAll=()=>secondary',ctx);
  photos[0].ready='no';
  ctx.updatePeopleSelection();
  assert.equal(reject.disabled,true);
  assert.ok(ctx.secondary.every(b=>b.disabled));
  inputs[0].checked=true;
  ctx.updatePeopleSelection();
  assert.equal(confirm.disabled,true);
  assert.ok(ctx.secondary.every(b=>!b.disabled));
  delete photos[0].ready;
  ctx.updatePeopleSelection();
  assert.ok(ctx.secondary.every(b=>b.disabled));
  inputs[0].checked=false;
  photos[0].ready='yes';
  card.member='';
  ctx.updatePeopleSelection();
  assert.equal(field('#people-ruleout').hidden,true);
  card.member='anna';
  vm.runInContext("peopleState.view='done'",ctx);
  ctx.updatePeopleSelection();
  assert.equal(field('#people-ruleout').hidden,true);
 });
}

for(const lang of ['en','uk']){
 test(lang+' guided setup has a stopping point and a separate full queue',()=>{
  const {ctx,html}=adminPage(lang);
  const fields=new Map();
  const field=s=>{
   if(!fields.has(s))fields.set(s,{replaceChildren(...children){this.items=children}});
   return fields.get(s);
  };
  ctx.document.querySelector=field;
  ctx.document.createElement=()=>({});
  assert.match(html,/data-queue="guided"/);
  assert.match(html,/data-queue="people"/);
  assert.doesNotMatch(html,/data-queue="(?:discover|next|later)"/);
  const guided={number:1,normal:3,size:10,used:1,newNames:1,events:1,ready:false,more:false,why:'seed'};
  const state={view:'guided',guided,card:{},examples:{anna:48,ben:1}};
  ctx.drawRound(state);
  assert.equal(field('#people-progress').hidden,true);
  assert.equal(field('#round-meter').value,1);
  assert.match(field('#round-facts').items[0].textContent,/49$/);
  assert.equal(field('#round-advance').hidden,true);
  state.card=null;
  Object.assign(guided,{used:10,number:3,ready:true,more:true});
  ctx.drawRound(state);
  assert.equal(field('#round-title').textContent,lang==='uk'?'Раунд завершено':'Round complete');
  assert.equal(field('#round-open').className,'primary');
  assert.equal(field('#round-advance').hidden,false);
  assert.match(field('#round-advance').textContent,/4$/);
  Object.assign(guided,{number:5,more:false});
  ctx.drawRound(state);
  assert.equal(field('#round-advance').hidden,true);
  assert.equal(field('#round-number').textContent,'');
  assert.equal(field('#round-title').textContent,lang==='uk'?'Зараз немає інших груп для навчання':'No more training groups right now');
  state.view='focus';state.person='anna';state.refreshing=true;
  ctx.drawRound(state);
  assert.equal(field('#round-open').hidden,true);
  assert.equal(field('#round-verify').hidden,true);
  assert.equal(field('#round-number').textContent,'');
  const timers=[];
  ctx.setTimeout=fn=>{timers.push(fn);return timers.length};
  ctx.clearTimeout=()=>{};
  ctx.waitForPeople(state,0);
  assert.equal(timers.length,1);
  ctx.waitForPeople({...state,card:{}},1);
  ctx.waitForPeople(state,30);
  assert.equal(timers.length,2);
  assert.equal(ctx.updateTitle({...state,update:'queued'}),lang==='uk'?'Очікуємо на підказки':'Waiting for suggestions');
  assert.ok(field('#people-note').textContent);
  ctx.loadPeople=()=>assert.fail('stale selection must not refresh');
  timers[0]();timers[1]();
  state.refreshing=false;state.canVerify=true;
  ctx.drawRound(state);
  assert.equal(field('#round-verify').hidden,false);
  assert.equal(field('#round-find').hidden,false);
  state.view='next';
  ctx.drawRound(state);
  assert.equal(field('#people-paging').hidden,true);
  state.card={};
  ctx.drawRound(state);
  assert.equal(field('#people-round').hidden,true);
  assert.equal(field('#people-filter').hidden,false);
  assert.equal(field('#people-paging').hidden,false);
 });
}

for(const lang of ['en','uk']){
 test(lang+' the five tasks separate imports, group decisions, names, event covers and finding a relative',()=>{
  const {ctx,links,html}=adminPage(lang);
  const inbox={review:0,held:{copy:0,frame:0,unsure:2},people:10};
  const groups={available:true,compact:{rounds:1,newAnswers:7},open:1200};
  const plan=()=>ctx.carePlan({totalPhotos:20},inbox,groups,{folder:'test',sameDisk:false,last:{ok:true}});
  assert.deepEqual(Array.from(plan().rows,r=>r.key).slice(0,5),['people','held','series','covers','discover']);
  assert.equal(links.find(a=>a.dataset.tool==='discover').href,'?people=discover');
  assert.match(html,/id="relative-grid"/);
  assert.match(html,/id="held-tabs"/);
  assert.match(html,/id="admin-covers"/);
  assert.match(html,/id="guided-person"/);
  assert.doesNotMatch(html.split('id="care-tools"')[1].split('</nav>')[0],/data-tool="stacks"/);
  assert.match(html,/class="group-tabs".*href="#admin-stacks"/);
  inbox.held.unsure=0;
  assert.equal(plan().next.key,'people');
  inbox.people=0;
  assert.equal(plan().next.amount,3);
  groups.compact.newAnswers=10;
  assert.equal(plan().next.key,'series');
  groups.compact.rounds=3;
  assert.equal(plan().next.key,'album');
  delete inbox.people;
  assert(!plan().rows.some(t=>t.key==='discover'));
 });
 test(lang+' a reveal alone cannot select a held private upload',()=>{
  const {ctx}=adminPage(lang);
  const a={id:'a',private:true},b={id:'b',private:true},c={id:'c'};
  assert.equal(ctx.heldEligible(a),false);
  assert.equal(ctx.heldEligible(c),true);
  vm.runInContext("heldChecked.set('a','approved')",ctx);
  assert.deepEqual([a,b,c].filter(ctx.heldEligible),[a,c]);
  vm.runInContext('heldChecked.clear()',ctx);
  assert.equal(ctx.heldEligible(a),false);
 });
 test(lang+' reviewed document prints have a separate confirmation and can ignore a recorded date',async()=>{
  const {ctx}=adminPage(lang),nodes=new Map(),calls=[];
  ctx.document.querySelector=k=>{if(!nodes.has(k))nodes.set(k,{});return nodes.get(k)};
  ctx.page={available:true,members:[],counts:{unsure:2},totals:{unmatched:0,document:2},
    filtered:2,total:2,offset:0,page:48,unsure:[{id:'p',date:'2020-06-02',document:true,documentPrintProof:'proof',thumb:'/thumb',full:'/full'},
     {id:'q',document:true,date:'',thumb:'/thumb2',full:'/full2'}]};
  vm.runInContext("heldKind='all';held=page;renderHeld();heldSelected.add('p');updateHeld()",ctx);
  const grid=nodes.get('#held-unsure').innerHTML;
  assert.ok(grid.includes(lang==='uk'?'Додати до старих фото':'Add to Old photos'));
  assert.equal(nodes.get('[data-print-documents]').disabled,true);
  const preview=ctx.document.querySelector('[data-held="p"] img');
  preview.loading='lazy';
  const card={dataset:{held:'p'},classList:{toggle(){}},querySelectorAll:()=>[],
   querySelector:k=>k==='img'?preview:{}};
  ctx.document.querySelectorAll=k=>k==='.held-card'?[card]:[];
  ctx.updateHeld();
  assert.equal(preview.loading,'eager');
  assert.equal(nodes.get('[data-print-documents]').disabled,true);
  preview.naturalWidth=100;
  ctx.updateHeld();
  assert.equal(nodes.get('[data-print-documents]').disabled,false);
  assert.equal(nodes.get('[data-held-many]').disabled,true);
  vm.runInContext("heldSelected.add('q');updateHeld()",ctx);
  assert.equal(nodes.get('[data-print-documents]').disabled,true);
  ctx.heldRun=work=>work();ctx.api=async(path,payload)=>{calls.push(payload);return {added:1}};
  ctx.load=async()=>{};ctx.toast=()=>{};
  let note;
  ctx.askAdmin=async(...args)=>{note=args[3];return false};
  await ctx.addOldPhotos(ctx.page.unsure.slice(0,1),true);
  assert.match(note,lang==='uk'?/Рік невідомий/:/Year unknown/);
  assert.equal(calls.length,0);
  ctx.askAdmin=async()=>true;
  await ctx.addOldPhotos(ctx.page.unsure,true);assert.equal(calls.length,0);
  await ctx.addOldPhotos(ctx.page.unsure.slice(0,1),true);
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{oldPhotos:true,documentPrints:true,
    photos:[{photo:'p',members:[],printProof:'proof',differentPhoto:true,notDocument:true,ignoreCaptureDate:true}]}]);
  const mixed=[ctx.page.unsure[0],{id:'q',date:'',archiveProof:'plain'}];
  ctx.document.querySelector('[data-held="q"] img').naturalWidth=100;
  await ctx.addOldPhotos(mixed,true);
  assert.equal(calls[1].photos[1].printProof,'plain');
  assert.equal(calls[1].documentPrints,true);
  mixed[1].private=true;
  await ctx.addOldPhotos(mixed,true);assert.equal(calls.length,2);
 });
 test(lang+' Old photos requires loaded previews and explicit approval but no names or dates',async()=>{
  const {ctx,html}=adminPage(lang),nodes=new Map(),calls=[];
  ctx.document.querySelector=k=>{
   if(!nodes.has(k))nodes.set(k,{});
   return nodes.get(k);
  };
  assert.match(html,/id="old-member"/);
  ctx.page={available:true,members:[],counts:{unsure:1},totals:{unmatched:1,prints:1,undated:0,document:0},
     filtered:1,total:1,offset:0,page:48,unsure:[{id:'p',date:'',printKind:'mono',printProof:'one',thumb:'/thumb',full:'/full'}]};
  vm.runInContext("heldKind='prints';held=page;renderHeld();heldSelected.add('p');updateHeld()",ctx);
  assert.match(nodes.get('#held-tabs').innerHTML,/data-import="prints"/);
  const grid=nodes.get('#held-unsure').innerHTML;
  assert.ok(grid.includes(lang==='uk'?'Додати до старих фото':'Add to Old photos'));
  assert.doesNotMatch(grid,/data-held-date/);
  assert.equal(nodes.get('[data-held-many]').disabled,true);
  ctx.document.querySelector('[data-held="p"] img').naturalWidth=100;
  ctx.updateHeld();
  assert.equal(nodes.get('[data-held-many]').disabled,false);
  ctx.heldRun=work=>work();ctx.api=async(path,payload)=>{calls.push({path,payload});return {added:1}};
  ctx.load=async()=>{};ctx.toast=()=>{};
  ctx.askAdmin=async()=>false;await ctx.addHeldSelection();assert.equal(calls.length,0);
  ctx.askAdmin=async()=>true;await ctx.addHeldSelection();
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{path:'/api/admin/held/add-many',payload:{oldPhotos:true,
    photos:[{photo:'p',members:[],printProof:'one',differentPhoto:true}]}}]);
 });
 test(lang+' Sort imports shows current names on bulk and individual buttons and suggestions',()=>{
  const {ctx}=adminPage(lang), nodes=new Map();
  ctx.document.querySelector=key=>{
   if(!nodes.has(key))nodes.set(key,{});
   return nodes.get(key);
  };
  const id='member-'+'a'.repeat(24),pet='member-'+'b'.repeat(24);
  ctx.window.AlbumSettings={site:{sourceLanguage:'en'},members:[{id,name:{en:'Earlier'}}]};
  const data={available:true,sourceLanguage:'en',members:[{id,name:{en:'June & May',uk:'Юна'}},{id:pet,name:{en:'Pip'}}],
   counts:{copy:0,frame:0,unsure:1},totals:{document:0},filtered:1,offset:0,page:48,total:1,
   unsure:[{id:'p1',suggested:[id,pet],date:'2020-05-01',thumb:'/thumb',full:'/full'}]};
  ctx.page=data;
  const show=()=>{
   vm.runInContext('held=page;renderHeld()',ctx);
   const html=nodes.get('#held-unsure').innerHTML;
   assert.doesNotMatch(html.replace(/<[^>]*>/g,''),/member-/);
   return html;
  };
  const html=show(),name=lang==='uk'?'Юна':'June &amp; May';
  for(const attr of ['data-held-tag','data-person']){
   assert.ok(html.includes(`${attr}="${id}" aria-pressed="false">${name}</button>`));
   assert.ok(html.includes(`${attr}="${pet}" aria-pressed="false">Pip</button>`));
  }
  assert.ok(html.includes(`${name}, Pip</small>`));
  assert.doesNotMatch(html,/Earlier/);
  vm.runInContext("heldPeople.set('p1',new Set([page.members[0].id,page.members[1].id]))",ctx);
  data.members=[{id,name:{en:'New name'}}];
  assert.match(show(),/>New name<\/button>/);
  assert.deepEqual(Array.from(vm.runInContext("heldPeople.get('p1')",ctx)),[id]);
  delete data.members; // Older albums can still supply names in settings after the page opened.
  assert.match(show(),/>Earlier<\/button>/);
  ctx.window.AlbumSettings.members=[];
  assert.doesNotMatch(show(),/data-held-tag=|data-person=/);
 });
 test(lang+' private review shows previews directly in every tab and preserves confirmation',async()=>{
  const {ctx}=adminPage(lang),nodes=new Map();
  ctx.document.querySelector=k=>{if(!nodes.has(k))nodes.set(k,{});return nodes.get(k)};
  ctx.page={available:true,members:[],counts:{unsure:1},totals:{unmatched:0,document:0,sensitive:1},
    filtered:1,total:1,offset:0,page:48,recheck:{recheck:1,flagged:0,unverified:0},
    resumeParts:[{photos:['p']}],unsure:[{id:'p',date:'',private:true,privacyResult:'recheck',thumb:'/thumb',full:'/full'}]};
  const render=key=>{
   ctx.mode=key;
   vm.runInContext('heldKind=mode;held=page;renderHeld()',ctx);
   return nodes.get('#held-unsure').innerHTML;
  };
  for(const key of ['sensitive','recheck','flagged','unverified']){
   const grid=render(key);
   assert.doesNotMatch(grid,/data-reveal|data-src=/);
   assert.match(grid,/ src="\/thumb"/);
   assert.match(grid,/data-held-pick disabled/);
   assert.match(grid,/data-held-confirm hidden/);
   assert.equal(ctx.heldRecheckPanel().includes('data-resume-cleared'),['sensitive','recheck'].includes(key));
  }
  assert.match(render('sensitive'),lang==='uk'?/Оголеності не виявлено/:/No exposure flagged/);
  const versions=['all','document','unmatched'];
  for(const key of versions){
   const grid=render(key);
   assert.doesNotMatch(grid,/data-reveal|data-src=/);assert.match(grid,/ src="\/thumb"/);
   assert.doesNotMatch(ctx.heldRecheckPanel(),/data-resume-cleared/);
  }
  ctx.page.resumeParts=[];
  render('sensitive');
  assert.doesNotMatch(ctx.heldRecheckPanel(),/data-resume-cleared/);
 });
 test(lang+' one confirmation covers cleared import pages only',async()=>{
  const {ctx}=adminPage(lang);
  ctx.document.querySelector=()=>({setAttribute(){},removeAttribute(){}});
  vm.runInContext("heldKind='recheck';held={resumeParts:[{photos:['a']},{photos:['b']}]}",ctx);
  const calls=[];
  ctx.askAdmin=async()=>false;
  ctx.api=async(path,payload)=>{calls.push({path,payload});return {resumed:1,added:0}};
  ctx.load=async()=>{};ctx.toast=()=>{};
  await ctx.resumeCleared();
  assert.equal(calls.length,0);
  ctx.askAdmin=async()=>true;
  vm.runInContext("heldKind='sensitive'",ctx);
  await ctx.resumeCleared();
  assert.deepEqual(calls.map(c=>c.payload.photos[0]),['a','b']);
  assert.ok(calls.every(c=>c.path==='/api/admin/held/resume-cleared'&&c.payload.confirmed));
 });
 test(lang+' admin shows import senders and hides an import with count preview and undo',async()=>{
  const {ctx,links,html}=adminPage(lang);
  assert.match(html,/id="admin-imports"/);
  assert.match(html,/id="admin-imports-list"/);
  const fields=new Map();
  function node(key){
   if(!fields.has(key))fields.set(key,{dataset:{},classList:{add(){},remove(){},toggle(){}},querySelector:node,
    replaceChildren(){this.innerHTML=''},setAttribute(){},removeAttribute(k){delete this[k]},scrollIntoView(){},focus(){},textContent:'',innerHTML:'',hidden:false});
   return fields.get(key);
  }
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>node(sel)||prevQuery(sel);
  for(const link of links)link.querySelector=selector=>({textContent:link.dataset.tool,cloneNode(){return selector}});
  const form=node('form'),dialog=node('#admin-confirm'),ok=node('#confirm-ok');
  form.elements={current:node('input')};
  dialog.showModal=()=>{dialog.open=true};
  dialog.close=()=>{dialog.open=false;dialog.onclose()};
  vm.runInContext("held={totals:{sensitive:5}}",ctx);
  assert.match(ctx.heldRecheckPanel(),lang==='uk'?/Повторно перевірити приватні фото/:/Recheck private photos/);
  vm.runInContext("heldKind='recheck';held.recheck={recheck:2,flagged:1,unverified:2}",ctx);
  assert.doesNotMatch(ctx.heldRecheckPanel(),/data-resume-cleared/);
  vm.runInContext("held.resumeParts=[{photos:['a']},{photos:['b']}]",ctx);
  const reviewPanel=ctx.heldRecheckPanel();
  assert.match(reviewPanel,lang==='uk'?/Відновити імпорт перевірених фото \(2\)/:/Resume cleared imports \(2\)/);
  vm.runInContext("heldKind='flagged'",ctx);
  assert.doesNotMatch(ctx.heldRecheckPanel(),/data-resume-cleared/);
  vm.runInContext("heldKind='recheck'",ctx);
  assert.match(reviewPanel,/data-import="recheck" aria-pressed="true"/);
  assert.match(reviewPanel,lang==='uk'?/Оголеності не виявлено · 2/:/No exposure flagged · 2/);
  assert.match(reviewPanel,/data-import="unverified"/);
  vm.runInContext("heldKind='all';held=null",ctx);
  // Check senderLabel for named member, removed member, and missing sender.
  assert.equal(ctx.senderLabel({id:'anna',name:{en:'Anna',uk:'Анна'}}),lang==='uk'?'Надіслано: Анна':'Sent by Anna');
  assert.equal(ctx.senderLabel({removed:true}),lang==='uk'?'Надіслано видаленим учасником':'Sent by a removed member');
  assert.equal(ctx.senderLabel(null),lang==='uk'?'Відправника не вказано':'Sender not recorded');
  // Sort imports cards show sender when present (including null) and omit when absent.
  const heldResponse={available:true,total:3,filtered:3,offset:0,page:48,counts:{copy:0,frame:0,unsure:3},totals:{document:0},unsure:[
   {id:'p1',date:'2026-06-01',thumb:'/t1',full:'/f1',batch:'b1',sender:{id:'anna',name:{en:'Anna',uk:'Анна'}}},
   {id:'p2',date:'2026-06-02',thumb:'/t2',full:'/f2',batch:'b2',sender:null},
   {id:'p3',date:'2026-06-03',thumb:'/t3',full:'/f3'}
  ]};
  // Activity log imports list: preview count first, then hide, then undo, plus shared-only zero-count and 404 fallback.
  const importRows=[
   {batch:'b1',created:'2026-06-01T10:00:00Z',sender:{id:'anna',name:{en:'Anna',uk:'Анна'}},photos:4,undo:null},
   {batch:'b2',created:'2026-06-02T10:00:00Z',sender:null,photos:2,undo:null},
   {batch:'b3',created:'2026-06-03T10:00:00Z',sender:null,photos:0,waiting:7,undo:null}
  ];
  const calls=[];
  let status404=false;
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   calls.push({url,body});
   if(url.startsWith('/api/admin/held'))return {ok:true,status:200,json:async()=>heldResponse};
   if(url==='/api/admin/imports')return status404?{ok:false,status:404,json:async()=>({error:'Not found'})}:{ok:true,status:200,json:async()=>({imports:importRows})};
   if(url==='/api/admin/imports/preview'&&body.batch==='b1')return {ok:true,status:200,json:async()=>({count:3,shared:1,ticket:'tk-1'})};
   if(url==='/api/admin/imports/preview'&&body.batch==='b2')return {ok:true,status:200,json:async()=>({count:0,shared:2,ticket:'tk-2'})};
   if(url==='/api/admin/imports/hide'){
    importRows[0]={...importRows[0],photos:0,undo:'undo-1'};
    return {ok:true,status:200,json:async()=>({count:3,undo:'undo-1'})};
   }
   if(url==='/api/admin/imports/undo'){
    importRows[0]={...importRows[0],photos:4,undo:null};
    return {ok:true,status:200,json:async()=>({count:3})};
   }
   if(url==='/api/admin/hidden')return {ok:true,status:200,json:async()=>({years:[],total:0,removedEvents:[],log:[]})};
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.setTimeout=fn=>1;ctx.clearTimeout=()=>{};ctx.HeldVideos={load:async()=>{}};
  await ctx.loadHeld();
  const heldHtml=node('#held-unsure').innerHTML;
  assert.match(heldHtml,lang==='uk'?/Надіслано: Анна/:/Sent by Anna/);
  assert.match(heldHtml,lang==='uk'?/Відправника не вказано/:/Sender not recorded/);
  assert.equal((heldHtml.match(/class="held-sender"/g)||[]).length,2);
  await ctx.loadImports();
  assert.equal(node('#admin-imports').hidden,false);
  const listHtml=node('#admin-imports-list').innerHTML;
  assert.match(listHtml,lang==='uk'?/Надіслано: Анна/:/Sent by Anna/);
  assert.match(listHtml,lang==='uk'?/Відправника не вказано/:/Sender not recorded/);
  assert.match(listHtml,/data-import-hide="b1"/);
  // Nothing of the third import is in the album yet: the list says what waits, and there is nothing to hide.
  assert.match(listHtml,lang==='uk'?/<a href="#admin-held">Чекають на розбір: 7<\/a>/:/<a href="#admin-held">Waiting in Sort imports: 7<\/a>/);
  assert.doesNotMatch(listHtml,/data-import-hide="b3"/);
  // Zero-count (all shared) preview stops before /hide.
  assert.equal(await ctx.hideImport('b2'),false);
  assert.ok(!calls.some(c=>c.url==='/api/admin/imports/hide'));
  assert.match(node('#toast').textContent,/2/);
  // Non-zero preview shows count & shared count in confirm dialog, then hides and shows Undo.
  const hidePromise=ctx.hideImport('b1');
  await new Promise(r=>setImmediate(r));
  assert.equal(dialog.open,true);
  assert.match(node('#confirm-title').textContent,/3/);
  assert.match(node('#confirm-text').textContent,/3/);
  assert.match(node('#confirm-text').textContent,/1/);
  await form.onsubmit({preventDefault(){},submitter:ok});
  assert.equal(await hidePromise,true);
  assert.deepEqual(calls.find(c=>c.url==='/api/admin/imports/hide').body,{batch:'b1',ticket:'tk-1'});
  assert.match(node('#admin-imports-list').innerHTML,/data-import-undo="undo-1"/);
  assert.doesNotMatch(node('#admin-imports-list').innerHTML,/data-import-hide="b1"/);
  assert.equal(vm.runInContext("actionName({action:'hide-import'})",ctx),lang==='uk'?'Приховано фото з імпорту':'Hid photos from an import');
  assert.equal(vm.runInContext("actionName({action:'undo-import'})",ctx),lang==='uk'?'Повернуто фото з прихованого імпорту':'Returned photos from a hidden import');
  // Clicking Undo restores the hidden import.
  assert.equal(await ctx.undoImport('b1','undo-1'),true);
  assert.deepEqual(calls.find(c=>c.url==='/api/admin/imports/undo').body,{batch:'b1',undo:'undo-1'});
  assert.doesNotMatch(node('#admin-imports-list').innerHTML,/data-import-undo/);
  assert.match(node('#admin-imports-list').innerHTML,/data-import-hide="b1"/);
  const run={state:'processing',total:33,checked:11,secondsRemaining:130,started:10};
  ctx.renderRunProgress([run]);
  assert.match(node('#import-progress').innerHTML,/11 \/ 33/);
  assert.match(node('#import-progress').innerHTML,lang==='uk'?/Перевірено файлів/:/Files checked/);
  ctx.renderRunProgress([{...run,state:'complete',finished:Date.now()/1000,added:31,waiting:2,alreadyInAlbum:0,failed:0}]);
  assert.match(node('#import-progress').innerHTML,lang==='uk'?/На перегляді 2/:/Awaiting review 2/);
  ctx.renderRunProgress([]);
  assert.ok(node('#import-progress').hidden);
  const stage={module:'faces',total:11,done:7};
  const album={state:'processing',stages:[stage],received:11,secondsRemaining:61};
  ctx.renderProcessing(album);
  assert.match(node('#processing-note').textContent,lang==='uk'?/залишилося .*2/:/time left .*2/);
  assert.match(node('#processing-stages').innerHTML,/7 \/ 11/);
  assert.match(node('#processing-stages').innerHTML,lang==='uk'?/Шукаємо обличчя/:/Checking for faces/);
  ctx.renderProcessing({...album,stages:[stage,{module:'covers',total:44,done:44},{module:'nudity',done:2,total:9}]});
  assert.doesNotMatch(node('#processing-stages').innerHTML,/44 \/ 44/);
  assert.match(node('#processing-stages').innerHTML,lang==='uk'?/Перевіряємо приватність фото/:/Checking photo privacy/);
  ctx.renderProcessing({...album,state:'attention'});
  assert.match(node('#processing-title').textContent,lang==='uk'?/уваги/:/attention/);
  const notices=[];
  ctx.window.Notification=ctx.Notification=class {
   static permission='granted';
   static async requestPermission(){return 'granted'}
   constructor(title,options){notices.push(options.body)}
  };
  ctx.window.isSecureContext=true;
  ctx.renderProcessing(album);
  await node('#processing-notify').onclick();
  for(let i=0;i<2;i++)ctx.renderProcessing({...album,state:'complete'});
  ctx.renderProcessing({...album,state:'complete',stages:[],fileErrors:2,waitingReview:4});
  assert.ok(node('#album-processing').hidden&&node('#processing-outcome').hidden);
  assert.equal(node('#processing-stages').innerHTML,'');
  assert.equal(node('#processing-scope').hidden,true);
  assert.equal(notices.length,1);
  assert.match(notices[0],lang==='uk'?/Обробку альбому завершено/:/Album processing complete/);
  ctx.renderProcessing(null);
  assert.ok(node('#album-processing').hidden);
  // Older server returning 404 hides the imports block cleanly.
  status404=true;
  await ctx.loadImports();
  assert.equal(node('#admin-imports').hidden,true);
 });

 test(lang+' the trip inbox uses saved rules, individual answers, pages, all suggestions and undo',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="trip-decisions"[^>]*hidden/);
  for(const id of ['guide-trips','held-trips'])assert.ok(html.includes('id="'+id+'" href="#admin-homes"'));
  const fields=new Map(),calls=[];
  function field(key){
   if(!fields.has(key))fields.set(key,{classList:{add(){},remove(){}},querySelector:field,
    replaceChildren(){this.innerHTML=''},focus(){this.focused=true},innerHTML:'',hidden:true});
   return fields.get(key);
  }
  ctx.document.querySelector=field;
  ctx.setTimeout=()=>1;ctx.clearTimeout=()=>{};
  const box=field('#trip-decisions'),base='/api/admin/homes/questions';
  const row={photo:'p',date:'2020-05-01',thumb:'/small',full:'/large',people:['A & B'],
   options:[{key:'kept:trip',title:'Coast <west>',kept:true,date:'2020-04-30'}],
   reason:['no_location','trip_dates','travellers'],trip:'Coast <west>',suggested:'kept:trip'};
  const data={offset:0,limit:12,total:13,suggestedCount:10,version:'v',rows:[row],undo:'u'};
  ctx.fetch=async(url,options)=>{
   calls.push([url,options.body&&JSON.parse(options.body)]);
   return {ok:true,json:async()=>url.endsWith('apply')?{changed:1}:data};
  };
  await ctx.loadTripQueue();
  assert.equal(calls[0][0],base+'?offset=0');
  assert.equal(box.hidden,false);
  assert.match(box.innerHTML,/class="review-thumb".*data-full="\/large"/);
  assert.match(box.innerHTML,/value="kept:trip" selected/);
  assert.match(box.innerHTML,/Coast &lt;west&gt;/);
  assert.match(box.innerHTML,/A &amp; B/);
  assert.match(box.innerHTML,lang==='uk'?/Немає GPS-координат/:/No GPS coordinates/);
  assert.match(box.innerHTML,lang==='uk'?/Удома того тижня.*Окрема подія.*Вирішити пізніше/:/At home that week.*Its own event.*Decide later/);
  assert.match(box.innerHTML,/data-trip-all>[^<]+10</);
  assert.match(box.innerHTML,/data-queue-offset="12"/);
  assert.match(ctx.tripCard({...row,later:true}),/value="later" selected/);
  assert.doesNotMatch(ctx.tripCard({...row,home:false}),/value="home"/);
  const locked=ctx.tripCard({...row,protected:true,event:'a & b',year:'2020',options:[],suggested:''});
  assert.match(locked,/\?year=2020#event=a%20%26%20b/);
  assert.doesNotMatch(locked,/value="(home|own)"/);
  await ctx.tripGuide('guide-trips',0);
  assert.match(field('#guide-trips').textContent,/13/);
  assert.equal(field('#trip-guide-item').hidden,false);
  assert.equal(ctx.carePlan({totalPhotos:20},{tripQuestions:13}).next.key,'homes');
  await ctx.answerTrip({photo:'p',choice:'home'});
  await ctx.answerTrip({all:true});
  await ctx.answerTrip({},true);
  assert.deepEqual(calls.filter(([,body])=>body),[
   [base+'/apply',{photo:'p',choice:'home',version:'v'}],
   [base+'/apply',{all:true,version:'v'}],[base+'/undo',{undo:'u'}]]);
  assert.ok(calls.every(([url])=>url.startsWith(base)));
  const loading=ctx.loadTripQueue(12,true);
  ctx.resetTripQueue();
  await loading;
  assert.equal(box.hidden,true);
  assert.equal(box.innerHTML,'');
  assert.equal(field('#guide-trips').textContent,'');
 });
 test(lang+' a refused trip answer is retried once on the fresh list, never Add all',async()=>{
  const {ctx}=adminPage(lang);
  const fields=new Map(),calls=[];
  function field(key){
   if(!fields.has(key))fields.set(key,{classList:{add(){},remove(){}},querySelector:field,scrollIntoView(){},
    replaceChildren(){this.innerHTML=''},focus(){},innerHTML:'',textContent:'',hidden:true});
   return fields.get(key);
  }
  ctx.document.querySelector=field;
  ctx.setTimeout=()=>1;ctx.clearTimeout=()=>{};
  const box=field('#trip-decisions'),base='/api/admin/homes/questions';
  const row=(photo,key)=>({photo,date:'2020-05-01',thumb:'/s',full:'/l',people:[],reason:[],trip:'Coast',suggested:key,
   options:[{key,title:'Coast',kept:true,date:'2020-04-30'}]});
  let version='v1',lists={v1:[row('a','kept:one'),row('b','kept:two')],v2:[row('a','kept:one')]},refuse=0,release;
  ctx.fetch=async(url,options)=>{
   const body=options.body&&JSON.parse(options.body);
   calls.push([url,body]);
   if(url.endsWith('/apply')){
    if(refuse>0){refuse--;version='v2';return {ok:false,status:409,json:async()=>({error:'The event has just been changed. Refresh the page and try again.'})}}
    if(release)await new Promise(r=>{release=r});
    return {ok:true,json:async()=>({changed:1,skipped:0})};
   }
   return {ok:true,json:async()=>({offset:0,limit:12,total:lists[version].length,suggestedCount:lists[version].length,version,rows:lists[version]})};
  };
  await ctx.loadTripQueue();
  // One single answer refused: the fresh list still offers the same choice, so it is sent once more with v2.
  refuse=1;
  await ctx.answerTrip({photo:'a',choice:'kept:one'});
  assert.deepEqual(calls.filter(([u])=>u.endsWith('/apply')).map(([,b])=>b),
   [{photo:'a',choice:'kept:one',version:'v1'},{photo:'a',choice:'kept:one',version:'v2'}]);
  assert.match(field('#toast').textContent,lang==='uk'?/Фото розподілено · 1/:/Photos placed · 1/);
  // A second refusal is not repeated again.
  calls.length=0;version='v1';refuse=2;
  await ctx.loadTripQueue();
  await ctx.answerTrip({photo:'a',choice:'kept:one'});
  assert.equal(calls.filter(([u])=>u.endsWith('/apply')).length,2);
  assert.match(field('#toast').textContent,lang==='uk'?/Альбом змінився/:/The album changed/);
  // Add all is never sent again on its own: the fresh list may suggest other trips.
  calls.length=0;version='v1';refuse=1;
  await ctx.loadTripQueue();
  await ctx.answerTrip({all:true});
  assert.deepEqual(calls.filter(([u])=>u.endsWith('/apply')).map(([,b])=>b),[{all:true,version:'v1'}]);
  // A choice the fresh list no longer offers is not retried.
  calls.length=0;version='v1';refuse=1;
  await ctx.loadTripQueue();
  await ctx.answerTrip({photo:'b',choice:'kept:two'});
  assert.equal(calls.filter(([u])=>u.endsWith('/apply')).length,1);
  // The list stays locked until the retry has finished saving.
  calls.length=0;version='v1';refuse=1;release=()=>{};
  await ctx.loadTripQueue();
  const pending=ctx.answerTrip({photo:'a',choice:'kept:one'});
  for(let i=0;i<20&&calls.filter(([u])=>u.endsWith('/apply')).length<2;i++)await new Promise(r=>setImmediate(r));
  assert.equal(calls.filter(([u])=>u.endsWith('/apply')).length,2);
  assert.equal(box.inert,true);
  const done=release;release=null;done();
  await pending;
  assert.equal(box.inert,false);
  // Placed photos and those still to decide are both counted.
  ctx.fetch=async(url)=>url.endsWith('/apply')?{ok:true,json:async()=>({changed:3,skipped:2})}:
   {ok:true,json:async()=>({offset:0,limit:12,total:1,suggestedCount:1,version:'v9',rows:[row('a','kept:one')]})};
  await ctx.loadTripQueue();
  await ctx.answerTrip({all:true});
  assert.match(field('#toast').textContent,lang==='uk'?/Фото розподілено · 3 · Ще вирішити · 2/:/Photos placed · 3 · Still to decide · 2/);
 });
 test(lang+' homes and trips previews counts before apply, preserves bridgeKm, handles 409, and supports undo',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/data-tool="homes"/);
  assert.match(html,/id="admin-homes"/);
  const fields=new Map();
  let homeRows=[];
  function node(key){
   if(!fields.has(key))fields.set(key,{dataset:{},classList:{add(){},remove(){},toggle(){}},querySelector:node,
    querySelectorAll:s=>s==='.home-row'?homeRows:[],replaceChildren(){this.innerHTML=''},setAttribute(){},removeAttribute(k){delete this[k]},
    scrollIntoView(){},focus(){},textContent:'',innerHTML:'',hidden:false,disabled:false});
   return fields.get(key);
  }
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>node(sel)||prevQuery(sel);
  const awayInput={value:'60'},weeklyInput={checked:true};
  node('#homes-form').elements={awayKm:awayInput,weeklyHomeGroups:weeklyInput};
  function makeRow(h){
   const vals={homeName:h.name,homePlace:h.place,homeLat:String(h.lat),homeLon:String(h.lon),homeFrom:h.from||'',homeUntil:h.until||''};
   return {dataset:{homeId:h.id},querySelector:s=>{const m=s.match(/name="([^"]+)"/);return m?{value:vals[m[1]]}:null}};
  }
  const calls=[];
  let conflictOnApply=false,status404=false,undoKey=null;
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   calls.push({url,body});
   if(url==='/api/admin/homes')return status404
    ?{ok:false,status:404,json:async()=>({error:'Not found'})}
    :{ok:true,status:200,json:async()=>({homes:[{id:'h1',name:'Base',place:'Harbour Town',lat:10.5,lon:20.5,from:'2023-01-01',until:null}],grouping:{awayKm:50,bridgeKm:25,weeklyHomeGroups:true},undo:undoKey})};
   if(url==='/api/admin/homes/preview')return {ok:true,status:200,json:async()=>({before:42,after:39,tripsBefore:0,tripsAfter:2,moved:11,ticket:'tk-h1',kept:[{id:'e1',title:'Coast',reason:'noHome',start:'2017-06-01',end:'2017-06-03',home:0,away:0,unknown:2},{id:'e2',title:'Lake',reason:'mixed',start:'2019-01-01',end:'2019-01-01',home:1,away:1,unknown:0}]})};
   if(url==='/api/admin/homes/apply'){
    if(conflictOnApply)return {ok:false,status:409,json:async()=>({error:'Changed'})};
    undoKey='u-h1';
    return {ok:true,status:200,json:async()=>({before:42,after:39,moved:11,undo:undoKey})};
   }
   if(url==='/api/admin/homes/undo'){undoKey=null;return {ok:true,status:200,json:async()=>({ok:true})}}
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.setTimeout=fn=>1;ctx.clearTimeout=()=>{};
  ctx.document.createElement=()=>({textContent:'',items:[],append(...c){this.items.push(...c)}});
  node('#homes-preview-detail').append=function(list){this.textContent+=' '+list.items.map(i=>i.textContent).join(' ')};
  await ctx.loadHomes();
  assert.equal(node('#admin-homes').hidden,false);
  assert.equal(awayInput.value,50);
  assert.equal(weeklyInput.checked,true);
  assert.equal(node('#homes-undo').hidden,true);
  const pair={homeLat:{value:''},homeLon:{value:''}};
  const row={dataset:{homeId:'h1'},querySelector:s=>pair[s.match(/name="([^"]+)"/)[1]]||{value:s.includes('homeName')?'Nest':''}};
  const paste=(name,text)=>{
   let prevented=false;
   ctx.pasteHomeCoordinates({target:{name,closest:()=>row},clipboardData:{getData:()=>text},preventDefault(){prevented=true}});
   return prevented;
  };
  homeRows=[row];
  assert.equal(paste('homePlace','10.5, 15.4'),false);
  assert.equal(paste('homeLat','10,125'),false);
  assert.equal(paste('homeLat','10.6, 12.4, 8'),false);
  for(const [name,text] of [['homeLat',' 12.3456789, -34.456789 '],['homeLon','12,3456789; −34,456789'],['homeLat','12.3456789,-34.456789'],['homeLon','12,3456789 -34,456789']]){
   pair.homeLat.value=pair.homeLon.value='';
   assert.equal(paste(name,text),true);
   const home=ctx.readHomesPayload().homes[0];
   assert.equal(home.lat,12.3456789);
   assert.equal(home.lon,-34.456789);
  }
  for(const bad of ['',' ','90.01','-91','9e1','0xff','20°','1,2.3']){
   pair.homeLat.value=bad;
   assert.equal(await ctx.previewHomes(),false);
  }
  pair.homeLat.value='0';
  pair.homeLon.value='-180,01';
  assert.equal(await ctx.previewHomes(),false);
  pair.homeLon.value='-179,5';
  assert.equal(ctx.readHomesPayload().homes[0].lon,-179.5);
  homeRows.push(makeRow({id:'h2',name:'Port',lat:10,lon:20,from:'2020-01-02'}));
  assert.equal(await ctx.previewHomes(),false);
  homeRows=[makeRow({id:'h1',name:'Base',place:'Harbour Town',lat:10.5,lon:20.5,from:'2023-01-01',until:''})];
  // Invalid awayKm stops before /preview.
  awayInput.value='5000';
  assert.equal(await ctx.previewHomes(),false);
  assert.ok(!calls.some(c=>c.url==='/api/admin/homes/preview'));
  assert.ok(node('#homes-error').textContent.length>0);
  // Valid preview preserves bridgeKm and shows counts before Apply.
  awayInput.value='80';
  weeklyInput.checked=false;
  assert.equal(await ctx.previewHomes(),true);
  const previewCall=calls.find(c=>c.url==='/api/admin/homes/preview');
  assert.deepEqual(previewCall.body.grouping,{awayKm:80,bridgeKm:25,weeklyHomeGroups:false});
  assert.equal(node('#homes-preview').hidden,false);
  assert.match(node('#homes-preview-title').textContent,/11/);
  assert.match(node('#homes-preview-detail').textContent,/42.*39/);
  assert.match(node('#homes-preview-detail').textContent,lang==='uk'?/Поїздки 0 → 2/:/Trips 0 → 2/);
  assert.match(node('#homes-preview-detail').textContent,lang==='uk'?/Залишено без змін 2.*Coast — для дат 2017-06-01 – 2017-06-03 не вказано дім/:/Left as they are 2.*Coast — no home is set for 2017-06-01 – 2017-06-03/);
  assert.equal(paste('homeLon','10.02, 11.03'),true);
  assert.equal(node('#homes-preview').hidden,true);
  assert.equal(await ctx.applyHomes(),false);
  const stale=ctx.previewHomes();
  ctx.clearHomesPreview();
  assert.equal(await stale,false);
  assert.equal(node('#homes-preview').hidden,true);
  assert.equal(await ctx.previewHomes(),true);
  // 409 on apply clears stale preview and asks to preview again.
  conflictOnApply=true;
  assert.equal(await ctx.applyHomes(),false);
  assert.equal(node('#homes-preview').hidden,true);
  assert.match(node('#homes-error').textContent,lang==='uk'?/Переглянути зміни/:/Preview changes/);
  // Preview again, then apply succeeds and shows Undo.
  conflictOnApply=false;
  assert.equal(await ctx.previewHomes(),true);
  assert.equal(await ctx.applyHomes(),true);
  assert.equal(calls.filter(c=>c.url==='/api/admin/homes/apply').at(-1).body.ticket,'tk-h1');
  assert.equal(node('#homes-undo').hidden,false);
  // Undo restores previous grouping.
  assert.equal(await ctx.undoHomes(),true);
  assert.deepEqual(calls.find(c=>c.url==='/api/admin/homes/undo').body,{undo:'u-h1'});
  assert.equal(node('#homes-undo').hidden,true);
  // 404 hides section gracefully on older servers.
  status404=true;
  await ctx.loadHomes();
  assert.equal(node('#admin-homes').hidden,true);
 });

 test(lang+' rotation drafts span pages and only edited pictures are saved',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/turn-next-bottom/);
  assert.match(html,/turn-prev-bottom/);
  assert.ok(html.includes(lang==='uk'?'Зберегти зміни':'Save changes'));
  const nodes=new Map();
  const field=k=>{if(!nodes.has(k))nodes.set(k,{});return nodes.get(k)};
  ctx.document.querySelector=field;
  ctx.toast=()=>{};
  ctx.refreshTurns=async()=>{};
  const view=vm.runInContext('turnView={manual:false,drafts:new Map()}',ctx);
  const card=id=>({dataset:{turnId:id,before:'0'},classList:{toggle(){}},querySelector:k=>{
   if(k==='img')return {style:{},naturalWidth:80};
   return field(id+k);
  },querySelectorAll:()=>[]});
  ctx.previewTurn(card('sample-a'),1);
  assert.equal(ctx.hasTurnDrafts(),false);
  ctx.stageTurn(view,card('sample-b'),2);
  ctx.stageTurn(view,card('sample-c'),3);
  assert.equal(field('#turn-save-count').textContent,' (2)');
  ctx.askAdmin=async()=>false;
  assert.equal(await ctx.discardTurns(),false);
  const calls=[];
  ctx.api=async(url,data)=>{calls.push(data);throw {status:409}};
  await ctx.saveTurnChanges(view,[...view.drafts.values()]);
  assert.equal(ctx.hasTurnDrafts(),true);
  assert.equal(view.drafts.size,2);
  assert.equal(calls[0].action,'save-many');
  assert.deepEqual(calls[0].changes.map(c=>c.photo),['sample-b','sample-c']);
  ctx.api=async()=>({ok:true,saved:2});
  await ctx.saveTurnChanges(view,[...view.drafts.values()]);
  assert.equal(ctx.hasTurnDrafts(),false);
  assert.equal(field('#turn-save-all').disabled,true);
  assert.equal(view.last.changes.length,2);
  assert.equal(view.last.changes[1].before,3);
  assert.equal(view.last.changes[1].turn,0);
 });
 test(lang+' a turn is a preview until saved and undo compares with the saved angle',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/data-tool="turns"/);
  assert.match(html,lang==='uk'?/Запропоновані повороти/:/Suggested rotations/);
  const fields=new Map(),calls=[];
  ctx.document.querySelector=k=>{
   if(!fields.has(k))fields.set(k,{hidden:false,disabled:false,textContent:'',value:''});
   return fields.get(k);
  };
  const img={style:{},naturalWidth:80},save={};
  const card={dataset:{},querySelector:k=>k==='img'?img:save,querySelectorAll:()=>[]};
  ctx.api=async(url,data)=>calls.push({url,data});
  ctx.toast=()=>{};
  ctx.refreshTurns=async()=>{};
  ctx.previewTurn(card,-1);
  assert.equal(img.style.transform,'rotate(270deg)');
  assert.equal(save.disabled,false);
  assert.equal(calls.length,0);
  ctx.previewTurn(card,0);
  assert.equal(save.disabled,true);
  img.naturalWidth=0;
  ctx.previewTurn(card,1);
  assert.equal(save.disabled,true);
  const view=vm.runInContext('turnView={manual:false}',ctx);
  await ctx.saveTurn(view,'photo-a',0,3);
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{url:'/api/admin/turns',data:{action:'save',photo:'photo-a',before:0,turn:3}}]);
  assert.equal(fields.get('#turn-undo').hidden,false);
  const undo=view.last;
  await ctx.saveTurn(view,undo.photo,undo.before,undo.turn,true);
  assert.equal(calls[1].data.before,3);
  assert.equal(calls[1].data.turn,0);
  assert.equal(fields.get('#turn-undo').hidden,true);
 });
 test(lang+' fix dates previews stack counts before apply, supports year-only and unknown, and undoes',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/data-tool="dates"/);
  assert.match(html,/id="admin-dates"/);
  const fields=new Map();
  function node(key){
   if(!fields.has(key))fields.set(key,{dataset:{},classList:{add(){},remove(){},toggle(){}},querySelector:node,
    querySelectorAll:()=>[],replaceChildren(){this.innerHTML=''},setAttribute(){},removeAttribute(k){delete this[k]},
    scrollIntoView(){},focus(){},textContent:'',innerHTML:'',value:'',checked:false,hidden:false,disabled:false});
   return fields.get(key);
  }
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>node(sel)||prevQuery(sel);
  // Year-only never shows 1 January; unknown shows Year unknown.
  assert.equal(ctx.fmtPhotoDate({date:'1975',datePrecision:'year'}),'1975');
  assert.equal(ctx.fmtPhotoDate({date:'1975-01-01',datePrecision:'year'}),'1975');
  assert.equal(ctx.fmtPhotoDate({date:'',datePrecision:'unknown'}),lang==='uk'?'Рік невідомий':'Year unknown');
  const calls=[];
  let status404=false,undoKey=null,conflict=false,noMissing=false;
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   calls.push({url,body});
   if(url==='/api/admin/dates')return status404?{ok:false,status:404,json:async()=>({error:'Not found'})}:{ok:true,status:200,json:async()=>({undo:undoKey})};
   if(url==='/api/library')return {ok:true,status:200,json:async()=>({years:[{year:'unknown',url:'/api/library/year/unknown',photos:noMissing?0:26},{year:'2026',url:'/api/library/year/2026',photos:2}]})};
   if(url==='/api/library/year/2026')return {ok:true,status:200,json:async()=>({events:[{id:'ev1',title:'Box',start:'2026-05-01',end:'2026-05-01',photos:[{id:'p1',date:'2026-05-01',thumb:'/t1'},{id:'p2',date:'1975',datePrecision:'year',thumb:'/t2'}]}]})};
   if(url==='/api/library/year/unknown')return {ok:true,status:200,json:async()=>({events:[
    {id:'box1',title:'Box',photos:[{id:'print1',date:'',thumb:'/a'},{id:'year',date:'1980',thumb:'/b'},{id:'hidden',thumb:'/c'}],hiddenPhotos:['hidden']},
    {id:'box2',title:'Summer',photos:Array.from({length:25},(_,i)=>({id:'scan'+i,date:'',thumb:'/t'}))},
    {id:'trash',deleted:true,photos:[{id:'gone',date:''}]}]})};
   if(url==='/api/admin/dates/preview'){
    const dest=body.date===''?'unknown':body.date.slice(0,4);
    return {ok:true,status:200,json:async()=>({count:3,extra:1,year:dest,event:'ev-dest',ticket:'tk-d1'})};
   }
   if(url==='/api/admin/dates/apply'){
    if(conflict)return {ok:false,status:409,json:async()=>({error:'Changed'})};
    undoKey='u-d1';
    return {ok:true,status:200,json:async()=>({count:3,extra:1,year:'1975',event:'ev-dest',undo:undoKey})};
   }
   if(url==='/api/admin/dates/undo'){undoKey=null;return {ok:true,status:200,json:async()=>({ok:true})}}
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.setTimeout=fn=>1;ctx.clearTimeout=()=>{};
  await ctx.loadDates();
  assert.equal(node('#admin-dates').hidden,false);
  assert.match(node('#dates-year').innerHTML,lang==='uk'?/2026[\s\S]*Старі фото/:/2026[\s\S]*Old photos/);
  assert.match(html,lang==='uk'?/Без дати[\s\S]*За роками/:/Without a date[\s\S]*Browse by year/);
  assert.equal(node('#dates-year').value,'unknown');
  assert.equal(Number(node('#dates-total').textContent),26);
  assert.equal(node('#dates-choose-event').hidden,true);
  assert.equal(node('#dates-whole-label').hidden,true);
  assert.match(node('#dates-photos').innerHTML,/print1[\s\S]*scan0/);
  assert.doesNotMatch(node('#dates-photos').innerHTML,/data-photo="(year|hidden|gone|scan23)"/);
  assert.equal(calls.some(c=>c.url==='/api/library/year/2026'),false);
  ctx.datesPage(1);
  assert.match(node('#dates-photos').innerHTML,/scan23[\s\S]*scan24/);
  assert.doesNotMatch(node('#dates-photos').innerHTML,/print1/);
  noMissing=true;
  await ctx.loadDates();
  assert.equal(node('#dates-empty').hidden,false);
  assert.equal(node('#dates-photos').innerHTML,'');
  assert.equal(node('#dates-preview-btn').hidden,true);
  assert.equal(calls.some(c=>c.url==='/api/library/year/2026'),false);
  await ctx.showDatesMode(false);
  assert.equal(node('#dates-choose-event').hidden,false);
  assert.match(node('#dates-photos').innerHTML,/1975/);
  // Select photos and preview year-only 1975.
  ctx.selectAllDatesPhotos();
  node('#dates-kind').value='year';
  ctx.syncDateKindFields();
  assert.equal(node('#dates-year-field').hidden,false);
  assert.equal(node('#dates-exact-field').hidden,true);
  node('#dates-year-only').value='1975';
  assert.equal(await ctx.previewDates(),true);
  const pCall=calls.find(c=>c.url==='/api/admin/dates/preview');
  assert.deepEqual(pCall.body,{event:'ev1',photos:['p1','p2'],date:'1975'});
  assert.equal(node('#dates-preview').hidden,false);
  assert.match(node('#dates-preview-title').textContent,/3.*1975/);
  assert.match(node('#dates-preview-detail').textContent,/1/);
  // 409 clears stale preview.
  conflict=true;
  assert.equal(await ctx.applyDates(),false);
  assert.equal(node('#dates-preview').hidden,true);
  // Whole-event unknown date omits photos and labels destination Old photos.
  conflict=false;
  node('#dates-whole-event').checked=true;
  ctx.toggleWholeEventDates();
  node('#dates-kind').value='unknown';
  ctx.syncDateKindFields();
  assert.equal(await ctx.previewDates(),true);
  const wholeCall=calls.filter(c=>c.url==='/api/admin/dates/preview').at(-1);
  assert.deepEqual(wholeCall.body,{event:'ev1',date:''});
  assert.match(node('#dates-preview-title').textContent,lang==='uk'?/Старі фото/:/Old photos/);
  // Apply + Undo.
  assert.equal(await ctx.applyDates(),true);
  assert.equal(node('#dates-undo').hidden,false);
  assert.equal(await ctx.undoDates(),true);
  assert.deepEqual(calls.find(c=>c.url==='/api/admin/dates/undo').body,{undo:'u-d1'});
  assert.equal(node('#dates-undo').hidden,true);
  // 404 fallback hides section cleanly.
  status404=true;
  await ctx.loadDates();
  assert.equal(node('#admin-dates').hidden,true);
 });
}

// Exercise the upload page with a minimal DOM model for review cards and batch controls.
function uploadPage(lang,handlers,opts={}){
 const fields=new Map(),storage=opts.storageMap||new Map(Object.entries(opts.storage||{}));
 const flush=()=>new Promise(r=>setImmediate(r));
 function parseInputs(html){
  const inputs=[];
  for(const m of html.matchAll(/<input\b([^>]*)>/g)){
   const attrs=m[1],val=attrs.match(/\bvalue="([^"]*)"/),el={checked:/\bchecked\b/.test(attrs),value:val?val[1]:''};
   inputs.push({attrs,el});
  }
  return inputs;
 }
 function parseCards(html){
  const cards=[];
  for(const m of html.matchAll(/<article class="upload-photo [^"]*" data-id="([^"]+)"(?: data-state="([^"]*)")?>([\s\S]*?)<\/article>/g)){
   const [,id,state='',body]=m;
   const membersMatch=body.match(/<div class="upload-members">([\s\S]*?)<\/div>/);
   const memberInputs=membersMatch?parseInputs(membersMatch[1]).map(x=>x.el):[];
   const attrInput=name=>{const hit=body.match(new RegExp(`<input\\b[^>]*\\b${name}\\b[^>]*>`));if(!hit)return null;const val=hit[0].match(/\bvalue="([^"]*)"/);return {checked:/\bchecked\b/.test(hit[0]),value:val?val[1]:''}};
   const byAttr={'[data-select]':attrInput('data-select'),'[data-date]':attrInput('data-date'),'[data-document]':attrInput('data-document'),'[data-similar]':attrInput('data-similar'),'[data-trip]':attrInput('data-trip')};
   const card={dataset:{id,state},querySelector:s=>byAttr[s]||null,querySelectorAll:s=>s==='.upload-members input:checked'?memberInputs.filter(i=>i.checked):s==='.upload-members input'?memberInputs:[],contains:el=>el===card||Object.values(byAttr).includes(el)||memberInputs.includes(el)};
   card.replaceWith=next=>{const list=node('#review-photos')._cards,i=list.indexOf(card);if(i>=0)list[i]=next};
   card.remove=()=>{const list=node('#review-photos')._cards,i=list.indexOf(card);if(i>=0)list.splice(i,1)};
   cards.push(card);
  }
  return cards;
 }
 function node(key){
  if(!fields.has(key)){
   const el={value:'',textContent:'',hidden:false,disabled:false,files:[],_html:'',_cards:[],_inputs:[],_listeners:{}};
   el.focus=()=>{document.activeElement=el};
   el.addEventListener=(ev,fn)=>{(el._listeners[ev]||=[]).push(fn)};
   Object.defineProperty(el,'children',{get(){return el._cards}});
   el.append=child=>{if(child)el._cards.push(child)};
   Object.defineProperty(el,'innerHTML',{configurable:true,get(){return el._html},set(v){el._html=String(v);el.textContent=el._html.replace(/<[^>]+>/g,'');if(key==='#review-photos')el._cards=parseCards(el._html);if(key==='#batch-members .upload-members')el._inputs=parseInputs(el._html).map(x=>x.el)}});
   el.querySelectorAll=s=>{const list=key==='#batch-members'?node('#batch-members .upload-members')._inputs:el._inputs;return s.endsWith(':checked')?list.filter(i=>i.checked):list};
   fields.set(key,el);
  }
  return fields.get(key);
 }
 const document={activeElement:null,querySelector:node,querySelectorAll:s=>s==='.upload-photo'?node('#review-photos')._cards:[],createElement(){const box={_html:''};Object.defineProperty(box,'innerHTML',{set(v){box._html=String(v);box.firstElementChild=parseCards(box._html)[0]||null}});return box}};
 const filterCtx={window:{}};vm.createContext(filterCtx);
 vm.runInContext(fs.readFileSync('dist/family-filter.js','utf8'),filterCtx);
 const timers=[],listeners={};
 const store=opts.brokenStorage?{getItem(){throw Error('blocked')},setItem(){throw Error('blocked')},removeItem(){throw Error('blocked')}}:{getItem:k=>storage.has(k)?storage.get(k):null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)};
 const ctx={document,window:{addEventListener:(ev,fn)=>{(listeners[ev]||=[]).push(fn)}},Locale:load(lang).L,FamilyFilter:filterCtx.window.FamilyFilter,FormData:class{constructor(){this._=[]}[Symbol.iterator](){return this._[Symbol.iterator]()}},localStorage:store,setTimeout:(fn)=>{timers.push(fn);return timers.length},clearTimeout(){timers.length=0},Date,fetch:async(path,opts={})=>{const res=await handlers(path,opts);return {ok:res.status<400,status:res.status,json:async()=>res.body}}};
 vm.createContext(ctx);
 vm.runInContext(script('upload',lang),ctx);
 return {node,document,cards:()=>node('#review-photos')._cards,storage,flush,tick:async()=>{const fn=timers.shift();if(fn){await fn();await flush()}}};
}

for(const lang of ['en','uk']){
 test(lang+' upload page keeps review choices separate across batches and restores them on return',async()=>{
  const batches={
   batchA:{id:'batchA',title:'Trip A',created:'2026-06-01T10:00:00Z',published:false,files:[
    {id:'a1',name:'a1.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']},
    {id:'a2',name:'a2.jpg',status:'document',date:'2026-06-01T11:00:00Z',people:[],document:{suspected:true}}
   ]},
   batchB:{id:'batchB',title:'Day B',created:'2026-06-02T10:00:00Z',published:false,files:[
    {id:'b1',name:'b1.jpg',status:'ready',date:'2026-06-02T10:00:00Z',people:['Ben']}
   ]}
  };
  const published=[];
  let created=0;
  const {node,cards,flush}=uploadPage(lang,(path,opts)=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches'&&opts.method==='POST'){
    const id='batchNew'+(++created);
    batches[id]={id,title:'New upload',created:'2026-06-03T10:00:00Z',published:false,files:[]};
    return {status:201,body:batches[id]};
   }
   if(path==='/api/uploads/batches')return {status:200,body:{batches:Object.values(batches)}};
   const fileMatch=path.match(/^\/api\/uploads\/batches\/([^/]+)\/files$/);
   if(fileMatch){
    batches[fileMatch[1]].files.push({id:'c1',name:'c1.jpg',status:'ready',date:'2026-06-03T10:00:00Z',people:[]});
    return {status:202,body:{ok:true}};
   }
   const pubMatch=path.match(/^\/api\/uploads\/batches\/([^/]+)\/publish$/);
   if(pubMatch){
    const target=batches[pubMatch[1]],body=JSON.parse(opts.body),known=new Set(target.files.map(f=>f.id));
    if(body.photos.some(p=>!known.has(p.id)))return {status:400,body:{error:'This photo is unchecked or an exact duplicate'}};
    published.push({batch:target.id,photos:body.photos});
    target.published=true;
    return {status:200,body:{photos:body.photos.length,year:'2026',eventId:'ev-'+target.id}};
   }
   const getMatch=path.match(/^\/api\/uploads\/batches\/([^/]+)$/);
   if(getMatch)return {status:200,body:batches[getMatch[1]]};
   return {status:404,body:{error:'Not found'}};
  });
  await flush();
  // Open unfinished upload A and edit per-photo and batch-level choices.
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  const cardA1=cards().find(c=>c.dataset.id==='a1'),cardA2=cards().find(c=>c.dataset.id==='a2');
  cardA1.querySelector('[data-date]').value='2026-06-10';
  cardA2.querySelector('[data-select]').checked=true;
  cardA2.querySelector('[data-document]').checked=true;
  node('#batch-members .upload-members')._inputs[0].checked=true;
  node('#batch-date').value='2026-06-15';
  // Switch to unfinished upload B: it starts with its own choices and publishes cleanly.
  node('#upload-history').value='batchB';
  await node('#upload-history').onchange();
  assert.equal(node('#batch-date').value,'');
  assert.equal(node('#batch-members').querySelectorAll('input:checked').length,0);
  await node('#publish-upload').onclick();
  assert.equal(node('#publish-error').textContent,'');
  assert.deepEqual(published.map(p=>[p.batch,p.photos.map(x=>x.id)]),[['batchB',['b1']]]);
  // Coming back to upload A restores all earlier choices.
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  const backA1=cards().find(c=>c.dataset.id==='a1'),backA2=cards().find(c=>c.dataset.id==='a2');
  assert.equal(backA1.querySelector('[data-date]').value,'2026-06-10');
  assert.equal(backA2.querySelector('[data-select]').checked,true);
  assert.equal(backA2.querySelector('[data-document]').checked,true);
  assert.equal(node('#batch-date').value,'2026-06-15');
  assert.deepEqual(node('#batch-members').querySelectorAll('input:checked').map(i=>i.value),['anna']);
  // Starting a brand-new upload while A is open begins with its own choices and publishes only its own photo.
  node('#upload-files').files=[{name:'c1.jpg',size:1024}];
  await node('#new-upload').onsubmit({preventDefault(){}});
  assert.equal(node('#batch-date').value,'');
  assert.equal(node('#batch-members').querySelectorAll('input:checked').length,0);
  await node('#publish-upload').onclick();
  assert.equal(node('#publish-error').textContent,'');
  assert.deepEqual(published.map(p=>[p.batch,p.photos.map(x=>x.id)]),[['batchB',['b1']],['batchNew1',['c1']]]);
  // Returning to A once more still keeps A's earlier choices.
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  assert.equal(cards().find(c=>c.dataset.id==='a2').querySelector('[data-select]').checked,true);
 });

 test(lang+' same-batch refresh leaves batch date and member inputs untouched',async()=>{
  let polls=0;
  const {node,flush,tick}=uploadPage(lang,path=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches')return {status:200,body:{batches:[{id:'batchA',title:'Checking',created:'2026-06-01T10:00:00Z',published:false}]}};
   if(path==='/api/uploads/batches/batchA'){
    polls++;
    return {status:200,body:{id:'batchA',title:'Checking',created:'2026-06-01T10:00:00Z',published:false,files:[
     {id:'a1',name:'a1.jpg',status:polls===1?'processing':'ready',date:'2026-06-01T10:00:00Z',people:[]}
    ]}};
   }
   return {status:404,body:{error:'Not found'}};
  });
  await flush();
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  const dateEl=node('#batch-date'),membersEl=node('#batch-members .upload-members'),firstCheckbox=membersEl._inputs[0];
  // Simulate a half-typed date (value reads '' in the browser while partial text is typed) and track any writes.
  let dateWrites=0,memberWrites=0,draft='14/06';
  Object.defineProperty(dateEl,'value',{get(){return ''},set(v){dateWrites++;draft=v}});
  const origInner=Object.getOwnPropertyDescriptor(membersEl,'innerHTML');
  Object.defineProperty(membersEl,'innerHTML',{get(){return origInner.get.call(this)},set(v){memberWrites++;origInner.set.call(this,v)}});
  await tick();
  assert.equal(polls,2);
  assert.equal(dateWrites,0);
  assert.equal(draft,'14/06');
  assert.equal(memberWrites,0);
  assert.equal(membersEl._inputs[0],firstCheckbox);
 });

 test(lang+' opening a batch that fails shows the error outside the hidden review section',async()=>{
  const {node,flush}=uploadPage(lang,path=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches')return {status:200,body:{batches:[
    {id:'batchA',title:'Trip A',created:'2026-06-01T10:00:00Z',published:false},
    {id:'batchBad',title:'Broken',created:'2026-06-02T10:00:00Z',published:false}
   ]}};
   if(path==='/api/uploads/batches/batchA')return {status:200,body:{id:'batchA',title:'Trip A',created:'2026-06-01T10:00:00Z',published:false,files:[{id:'a1',name:'a1.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']}]}};
   if(path==='/api/uploads/batches/batchBad')return {status:503,body:{error:'The album is temporarily unavailable. Please try again.'}};
   return {status:404,body:{error:'Not found'}};
  });
  await flush();
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  assert.equal(node('#upload-review').hidden,false);
  node('#upload-history').value='batchBad';
  await node('#upload-history').onchange();
  assert.equal(node('#upload-review').hidden,true);
  assert.equal(node('#transfer-status').textContent,lang==='uk'?'Альбом тимчасово недоступний. Спробуйте ще раз.':'The album is temporarily unavailable. Please try again.');
  // Opening a working batch afterwards clears the error message.
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  assert.equal(node('#transfer-status').textContent,'');
 });

 test(lang+' upload page remembers only this browser uploads, never requests household list, and handles 404/network/late replies',async()=>{
  const batches={
   batchA:{id:'batchA',title:'Browser One A',created:'2026-06-01T10:00:00Z',published:false,files:[
    {id:'a1',name:'a1.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna'],
     thumb:'/api/upload-media/a1/thumb?batch=batchA&v=1',preview:'/api/upload-media/a1/preview?batch=batchA&v=1'}
   ]},
   batchB:{id:'batchB',title:'Browser One B',created:'2026-06-02T10:00:00Z',published:false,files:[
    {id:'b1',name:'b1.jpg',status:'ready',date:'2026-06-02T10:00:00Z',people:['Ben'],
     thumb:'/api/upload-media/b1/thumb?batch=batchB',preview:'/api/upload-media/b1/preview?batch=batchB'}
   ]},
   batchDone:{id:'batchDone',title:'Already Added',created:'2026-05-30T10:00:00Z',published:true,files:[]}
  };
  let listCalls=0,failB=false,resolveSlowA=null;
  const server=(path,opts={})=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches'&&opts.method==='POST'){
    const id='createdBatch1';
    batches[id]={id,title:'Fresh Upload',created:'2026-06-05T10:00:00Z',published:false,files:[]};
    return {status:201,body:batches[id]};
   }
   if(path==='/api/uploads/batches'){listCalls++;return {status:403,body:{error:'Sign in required'}}}
   if(path==='/api/uploads/batches/batchSlowA')return new Promise(r=>{resolveSlowA=()=>r({status:200,body:batches.batchA})});
   if(path==='/api/uploads/batches/batchB'&&failB)return Promise.reject(Error('Network down'));
   const m=path.match(/^\/api\/uploads\/batches\/([^/]+)$/);
   if(m)return batches[m[1]]?{status:200,body:batches[m[1]]}:{status:404,body:{error:'Not found'}};
   const fm=path.match(/^\/api\/uploads\/batches\/([^/]+)\/files$/);
   if(fm){batches[fm[1]].files.push({id:'f1',name:'f1.jpg',status:'ready',date:'2026-06-05T10:00:00Z',people:['Anna']});return {status:202,body:{ok:true}}}
   const pm=path.match(/^\/api\/uploads\/batches\/([^/]+)\/publish$/);
   if(pm){batches[pm[1]].published=true;return {status:200,body:{photos:1,year:'2026',eventId:'ev1'}}}
   return {status:404,body:{error:'Not found'}};
  };
  // Profile 1 has unfinished A, B, a completed batch, and a missing (404) batch in storage.
  const seed=JSON.stringify([
   {id:'batchA',title:'Browser One A',created:'2026-06-01T10:00:00Z'},
   {id:'batchB',title:'Browser One B',created:'2026-06-02T10:00:00Z'},
   {id:'batchDone',title:'Already Added',created:'2026-05-30T10:00:00Z'},
   {id:'batchGone',title:'Removed Draft',created:'2026-05-29T10:00:00Z'}
  ]);
  const p1=uploadPage(lang,server,{storage:{'family-upload-batches':seed}});
  await p1.flush();
  assert.equal(listCalls,0,'must never call GET /api/uploads/batches');
  const saved1=JSON.parse(p1.storage.get('family-upload-batches')).map(x=>x.id);
  assert.deepEqual(saved1,['batchA','batchB']);
  assert.doesNotMatch(p1.node('#upload-history').innerHTML,/batchDone|batchGone/);
  // Isolated Profile 2 sees none of Profile 1's drafts and never calls the household list.
  const p2=uploadPage(lang,server);
  await p2.flush();
  assert.equal(listCalls,0);
  assert.doesNotMatch(p2.node('#upload-history').innerHTML,/batchA|batchB/);
  // Opening A preserves supplied picture URLs verbatim including query string.
  p1.node('#upload-history').value='batchA';
  await p1.node('#upload-history').onchange();
  assert.match(p1.node('#review-photos').innerHTML,/\/api\/upload-media\/a1\/thumb\?batch=batchA&amp;v=1/);
  assert.match(p1.node('#review-photos').innerHTML,/\/api\/upload-media\/a1\/preview\?batch=batchA&amp;v=1/);
  // Network failure on B keeps B remembered.
  failB=true;
  p1.node('#upload-history').value='batchB';
  await p1.node('#upload-history').onchange();
  assert.ok(JSON.parse(p1.storage.get('family-upload-batches')).some(x=>x.id==='batchB'));
  assert.equal(p1.node('#transfer-status').textContent,'Network down');
  failB=false;
  // Definite 404 forgets the batch and shows a clear message without promising an admin list yet.
  delete batches.batchB;
  p1.node('#upload-history').value='batchB';
  await p1.node('#upload-history').onchange();
  assert.ok(!JSON.parse(p1.storage.get('family-upload-batches')).some(x=>x.id==='batchB'));
  assert.equal(p1.node('#transfer-status').textContent,lang==='uk'?'Це завантаження більше не можна продовжити тут.':'This upload is no longer available to continue here.');
  assert.doesNotMatch(p1.node('#transfer-status').textContent,lang==='uk'?/адміністратор/i:/administrator/i);
  // Opening the page when the last remembered batch no longer exists forgets it quietly without a message.
  const stale=uploadPage(lang,server,{storage:{
   'family-upload-batches':JSON.stringify([{id:'batchMissing',title:'Old',created:'2026-05-01T10:00:00Z'}]),
   'family-upload-batch':'batchMissing'
  }});
  await stale.flush();
  assert.deepEqual(JSON.parse(stale.storage.get('family-upload-batches')),[]);
  assert.equal(stale.node('#transfer-status').textContent,'');
  // Late reply after switching batches is ignored.
  batches.batchB={id:'batchB',title:'Browser One B',created:'2026-06-02T10:00:00Z',published:false,files:[{id:'b1',name:'b1.jpg',status:'ready',date:'2026-06-02T10:00:00Z',people:['Ben']}]};
  p1.node('#upload-history').value='batchSlowA';
  const slow=p1.node('#upload-history').onchange();
  p1.node('#upload-history').value='batchB';
  await p1.node('#upload-history').onchange();
  resolveSlowA();
  await slow;
  await p1.flush();
  assert.deepEqual(p1.cards().map(c=>c.dataset.id),['b1']);
  // Publishing forgets the batch from storage.
  await p1.node('#publish-upload').onclick();
  assert.ok(!JSON.parse(p1.storage.get('family-upload-batches')).some(x=>x.id==='batchB'));
  // Corrupt or unavailable storage still lets the open tab upload and publish cleanly.
  const broken=uploadPage(lang,server,{brokenStorage:true});
  await broken.flush();
  assert.equal(listCalls,0);
  broken.node('#upload-files').files=[{name:'f1.jpg',size:512}];
  await broken.node('#new-upload').onsubmit({preventDefault(){}});
  assert.deepEqual(broken.cards().map(c=>c.dataset.id),['f1']);
  await broken.node('#publish-upload').onclick();
  assert.equal(broken.node('#publish-error').textContent,'');
  const corrupt=uploadPage(lang,server,{storage:{'family-upload-batches':'{not json'}});
  await corrupt.flush();
  assert.equal(listCalls,0);
  assert.equal(corrupt.node('#upload-workspace').hidden,false);
 });

 test(lang+' two open tabs sharing storage do not erase each other when one finishes',async()=>{
  const batches={
   batchA:{id:'batchA',title:'Tab One A',created:'2026-06-01T10:00:00Z',published:false,files:[
    {id:'a1',name:'a1.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']}
   ]}
  };
  const server=(path,opts={})=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches'&&opts.method==='POST'){
    batches.batchB={id:'batchB',title:'Tab Two B',created:'2026-06-02T10:00:00Z',published:false,files:[]};
    return {status:201,body:batches.batchB};
   }
   const fm=path.match(/^\/api\/uploads\/batches\/([^/]+)\/files$/);
   if(fm){batches[fm[1]].files.push({id:'b1',name:'b1.jpg',status:'ready',date:'2026-06-02T10:00:00Z',people:['Ben']});return {status:202,body:{ok:true}}}
   const pm=path.match(/^\/api\/uploads\/batches\/([^/]+)\/publish$/);
   if(pm){batches[pm[1]].published=true;return {status:200,body:{photos:1,year:'2026',eventId:'ev1'}}}
   const m=path.match(/^\/api\/uploads\/batches\/([^/]+)$/);
   if(m&&batches[m[1]])return {status:200,body:batches[m[1]]};
   return {status:404,body:{error:'Not found'}};
  };
  const shared=new Map([['family-upload-batches',JSON.stringify([{id:'batchA',title:'Tab One A',created:'2026-06-01T10:00:00Z'}])]]);
  const tab1=uploadPage(lang,server,{storageMap:shared});
  const tab2=uploadPage(lang,server,{storageMap:shared});
  await tab1.flush();await tab2.flush();
  // 1. Tab 1 opens upload A.
  tab1.node('#upload-history').value='batchA';
  await tab1.node('#upload-history').onchange();
  // 2. Tab 2 starts upload B; storage now holds B and A.
  tab2.node('#upload-files').files=[{name:'b1.jpg',size:512}];
  await tab2.node('#new-upload').onsubmit({preventDefault(){}});
  assert.deepEqual(JSON.parse(shared.get('family-upload-batches')).map(x=>x.id),['batchB','batchA']);
  // 3. Tab 1 publishes A; B must stay in storage and appear after reload.
  await tab1.node('#publish-upload').onclick();
  assert.deepEqual(JSON.parse(shared.get('family-upload-batches')).map(x=>x.id),['batchB']);
  const reloaded=uploadPage(lang,server,{storageMap:shared});
  await reloaded.flush();
  assert.match(reloaded.node('#upload-history').innerHTML,/batchB/);
 });

 test(lang+' background check updates other cards without replacing a card the person is typing in',async()=>{
  let polls=0;
  const {node,document,cards,flush,tick}=uploadPage(lang,path=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches/batchA'){
    polls++;
    return {status:200,body:{id:'batchA',title:'Mixed',created:'2026-06-01T10:00:00Z',published:false,files:[
     {id:'a1',name:'a1.jpg',status:'ready',date:'',people:['Anna']},
     {id:'a2',name:'a2.jpg',status:polls===1?'processing':'ready',date:'2026-06-01T10:00:00Z',people:['Ben']}
    ]}};
   }
   return {status:404,body:{error:'Not found'}};
  });
  await flush();
  node('#upload-history').value='batchA';
  await node('#upload-history').onchange();
  const cardA1=cards().find(c=>c.dataset.id==='a1'),dateInput=cardA1.querySelector('[data-date]');
  let dateWrites=0,draft='14/06';
  Object.defineProperty(dateInput,'value',{get(){return ''},set(v){dateWrites++;draft=v}});
  document.activeElement=dateInput;
  await tick();
  assert.equal(polls,2);
  assert.strictEqual(cards().find(c=>c.dataset.id==='a1'),cardA1);
  assert.equal(dateWrites,0);
  assert.equal(draft,'14/06');
  assert.ok(cards().find(c=>c.dataset.id==='a2').querySelector('[data-select]'));
 });

 test(lang+' upload page asks before discarding an unfinished upload, defaults to Keep, and stays disabled while checking',async()=>{
  const discarded=[];
  let batchState={id:'batchD',title:'Old Draft',created:'2026-06-01T10:00:00Z',published:false,files:[
   {id:'d1',name:'d1.jpg',status:'processing',date:'2026-06-01T10:00:00Z',people:['Anna']},
   {id:'d2',name:'d2.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']}
  ]};
  const shared=new Map([['family-upload-batches',JSON.stringify([{id:'batchD',title:'Old Draft',created:'2026-06-01T10:00:00Z'}])]]);
  const page=uploadPage(lang,(path,opts)=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches/batchD')return {status:200,body:batchState};
   if(path==='/api/uploads/batches/batchD/discard'){
    discarded.push(JSON.parse(opts.body));
    return {status:200,body:{ok:true}};
   }
   return {status:404,body:{error:'Not found'}};
  },{storageMap:shared});
  await page.flush();
  page.node('#upload-history').value='batchD';
  await page.node('#upload-history').onchange();
  // While processing, Discard must be disabled.
  assert.equal(page.node('#discard-upload').disabled,true);
  // Once settled, one click asks first without sending anything, focusing Keep as default.
  batchState={...batchState,files:[
   {id:'d1',name:'d1.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']},
   {id:'d2',name:'d2.jpg',status:'ready',date:'2026-06-01T10:00:00Z',people:['Anna']}
  ]};
  await page.tick();
  assert.equal(page.node('#discard-upload').disabled,false);
  page.node('#discard-upload').onclick();
  assert.deepEqual(discarded,[]);
  assert.equal(page.node('#discard-confirm').hidden,false);
  assert.strictEqual(page.document.activeElement,page.node('#discard-keep'));
  assert.match(page.node('#discard-confirm-text').textContent,lang==='uk'?/Скасувати це завантаження\?.*2 фото.*не буде додано/:/Discard this upload\?.*2 photos.*will not be added/);
  // Clicking Keep cancels without sending anything.
  page.node('#discard-keep').onclick();
  assert.equal(page.node('#discard-confirm').hidden,true);
  assert.deepEqual(discarded,[]);
  // Confirming Discard sends POST {} to /discard and clears the batch.
  page.node('#discard-upload').onclick();
  await page.node('#discard-confirm-btn').onclick();
  assert.deepEqual(discarded,[{}]);
  assert.equal(page.node('#discard-confirm').hidden,true);
  assert.equal(page.node('#upload-review').hidden,true);
  assert.deepEqual(JSON.parse(shared.get('family-upload-batches')),[]);
  assert.match(page.node('#transfer-status').textContent,lang==='uk'?/скасовано/i:/discarded/i);
 });

 test(lang+' admin page lists unfinished browser uploads and hides the section when empty',()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="held-drafts"/);
  assert.match(html,/id="held-drafts-list"/);
  const makeEl=tag=>({
   tagName:tag.toUpperCase(),className:'',dataset:{},children:[],textContent:'',hidden:false,type:'',
   append(...items){this.children.push(...items)},
   replaceChildren(...items){this.children=[...items]}
  });
  const section=makeEl('section'),list=makeEl('div');
  section.hidden=true;
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>sel==='#held-drafts'?section:sel==='#held-drafts-list'?list:prevQuery(sel);
  ctx.document.createElement=makeEl;

  vm.runInContext('heldDrafts=[]',ctx);
  ctx.renderHeldDrafts();
  assert.equal(section.hidden,true);
  assert.equal(list.children.length,0);

  vm.runInContext(`heldDrafts=[
   {id:'b1',title:'Porto weekend',place:'Porto',created:'2026-06-01T10:00:00Z',published:false},
   {id:'b2',title:'Already done',created:'2026-06-01T11:00:00Z',published:true}
  ]`,ctx);
  ctx.renderHeldDrafts();
  assert.equal(section.hidden,false);
  assert.equal(list.children.length,1);
  const btn=list.children[0].children[1];
  assert.equal(btn.dataset.discardBatch,'b1');
  assert.equal(btn.textContent,lang==='uk'?'Скасувати завантаження':'Discard upload');
 });

 test(lang+' upload page shows document-check notice only when documentCheck is false',async()=>{
  const run=async statusBody=>{
   const page=uploadPage(lang,path=>{
    if(path==='/api/uploads/status')return {status:200,body:statusBody};
    if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
    return {status:404,body:{error:'Not found'}};
   });
   await page.flush();
   return page;
  };
  const off=await run({enabled:true,indexReady:true,documentCheck:false,maxBatch:300,maxFileBytes:40*1024*1024});
  assert.equal(off.node('#upload-document-notice').hidden,false);
  const on=await run({enabled:true,indexReady:true,documentCheck:true,maxBatch:300,maxFileBytes:40*1024*1024});
  assert.equal(on.node('#upload-document-notice').hidden,true);
  const missing=await run({enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024});
  assert.equal(missing.node('#upload-document-notice').hidden,true);
 });

 test(lang+' admin ready checklist renders all 9 points in order, handles off/unknown/missing, and hides on missing route',()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="care-ready"/);
  assert.match(html,/id="care-ready-list"/);
  const makeEl=tag=>({
   tagName:tag.toUpperCase(),className:'',dataset:{},children:[],textContent:'',hidden:false,href:'',target:'',rel:'',
   append(...items){this.children.push(...items)},
   replaceChildren(...items){this.children=[...items]}
  });
  const section=makeEl('section'),list=makeEl('ul');
  section.hidden=true;
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>sel==='#care-ready'?section:sel==='#care-ready-list'?list:prevQuery(sel);
  ctx.document.createElement=makeEl;

  // Missing/404 route -> shows nothing.
  ctx.drawReady(null);
  assert.equal(section.hidden,true);
  assert.equal(list.children.length,0);

  // Full response out of order, with unknown ID, missing point (originals), count, date, and off checks.
  ctx.drawReady({points:[
   {id:'unknownExtra',state:'done'},
   {id:'privacy',state:'off'},
   {id:'documents',state:'off'},
   {id:'waiting',state:'needs',count:4},
   {id:'restoreCheck',state:'needs',at:'2026-12-14T22:10:10+00:00'},
   {id:'backupDisk',state:'done'},
   {id:'space',state:'done'},
   {id:'secure',state:'needs'},
   {id:'signIn',state:'done'}
  ]});
  assert.equal(section.hidden,false);
  assert.deepEqual(list.children.map(li=>li.dataset.readyId),
   ['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy']);
  assert.deepEqual(list.children.map(li=>li.dataset.readyState),
   ['done','needs','done','done','needs','needs','unknown','off','off']);

  // Off checks must never be shown as passed/done.
  for(const id of ['documents','privacy']){
   const row=list.children.find(li=>li.dataset.readyId===id);
   assert.ok(row.className.includes('ready-off'));
   assert.ok(!row.className.includes('ready-done'));
   const badge=row.children[1].children[0].textContent;
   assert.equal(badge,lang==='uk'?'Вимкнено':'Off');
   assert.equal(row.children[1].children.length,1); // no action link when off
  }
  // Needs points include count/date and link to their section.
  const waitingRow=list.children.find(li=>li.dataset.readyId==='waiting');
  assert.match(waitingRow.children[0].children[1].textContent,/4/);
  assert.equal(waitingRow.children[1].children[1].href,'#admin-held');
  const restoreRow=list.children.find(li=>li.dataset.readyId==='restoreCheck');
  assert.match(restoreRow.children[0].children[1].textContent,/2026/);
  assert.equal(restoreRow.children[1].children[1].href,'#admin-backup');
  const secureRow=list.children.find(li=>li.dataset.readyId==='secure');
  assert.equal(secureRow.children[1].children[1].href,'/https-guide.txt');
  assert.equal(secureRow.children[1].children[1].target,'_blank');
  const renew=ctx.normalizeReady({points:[{id:'secure',state:'needs',expires:'2030-07-14T12:00:00+00:00'}]})[1];
  assert.match(ctx.readyInfo(renew).needs,lang==='uk'?/^Оновіть сертифікат HTTPS до .*2030/:/^Renew the HTTPS certificate by .*2030/);
  assert.equal(ctx.normalizeReady({points:[{id:'secure',state:'needs',expires:'soon'}]})[1].expires,undefined);
  // Docker: one more point after the connection, and an honest answer about the backup disk.
  const docker=ctx.normalizeReady({points:[{id:'callers',state:'unknown'},{id:'archive',state:'needs',count:1},{id:'backupDisk',state:'unknown',container:true}]});
  assert.deepEqual([...docker].map(p=>p.id),['signIn','secure','callers','space','backupDisk','restoreCheck','waiting','originals','archive','documents','privacy']);
  assert.match(ctx.readyInfo(docker[2]).unknown,lang==='uk'?/не може бути певен.*роутері/:/cannot be sure.*router/);
  assert.match(ctx.readyInfo(docker[4]).unknown,lang==='uk'?/не бачить, на якому диску/:/cannot see which disk/);
  // Missing point (originals) renders as unknown, not done.
  const origRow=list.children.find(li=>li.dataset.readyId==='originals');
  assert.equal(origRow.dataset.readyState,'unknown');
  assert.equal(origRow.children[1].children[0].textContent,lang==='uk'?'Невідомо':'Unknown');
 });

 test(lang+' design template resolver falls back to festive, ignores unknown names, and admin picker live-previews and saves',()=>{
  const SiteSettings=require('./dist/site-settings.js');
  assert.deepEqual(SiteSettings.DESIGNS,['light','dark','christmas']);
  assert.equal(SiteSettings.resolveDesign({festive:true}),'christmas');
  assert.equal(SiteSettings.resolveDesign({festive:false}),'light');
  assert.equal(SiteSettings.resolveDesign({design:'dark',festive:false}),'dark');
  assert.equal(SiteSettings.resolveDesign({design:'unknown-name',festive:true}),'light');
  assert.equal(SiteSettings.resolveDesign(null),'light');

  const meta={attrs:{},setAttribute(k,v){this.attrs[k]=v}};
  const fakeDoc={documentElement:{lang,dataset:{}},querySelector:s=>s==='meta[name="theme-color"]'?meta:null,querySelectorAll:()=>[]};
  SiteSettings.applyDesign(fakeDoc,'dark');
  assert.equal(fakeDoc.documentElement.dataset.design,'dark');
  assert.equal(fakeDoc.documentElement.dataset.festive,undefined);
  assert.equal(meta.attrs.content,'#101614');
  SiteSettings.applyDesign(fakeDoc,'christmas');
  assert.equal(fakeDoc.documentElement.dataset.design,'christmas');
  assert.equal(fakeDoc.documentElement.dataset.festive,'christmas');

  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="settings-designs"/);
  assert.doesNotMatch(html,/name="festive"/);
  const designsBox={innerHTML:'',onchange:null,querySelectorAll:()=>[]};
  const langsBox={innerHTML:''},errBox={textContent:''};
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>sel==='#settings-designs'?designsBox:sel==='#settings-languages'?langsBox:sel==='#settings-error'?errBox:prevQuery(sel);
  ctx.document.documentElement={lang,dataset:{}};
  ctx.SiteSettings=SiteSettings;
  ctx.window.SiteSettings=SiteSettings;
  vm.runInContext(`settings={site:{languages:['en'],sourceLanguage:'en',title:{en:'Our Days'},caption:{en:'Family'},uploadNote:{en:''},festive:true}}`,ctx);
  ctx.renderSettings();
  assert.match(designsBox.innerHTML,/value="light"/);
  assert.match(designsBox.innerHTML,/value="dark"/);
  assert.match(designsBox.innerHTML,/value="christmas"/);
  assert.equal(ctx.document.documentElement.dataset.design,'christmas');
  // Clicking Dark live-previews immediately on the admin page.
  designsBox.onchange({target:{name:'design',value:'dark'}});
  assert.equal(ctx.document.documentElement.dataset.design,'dark');
  assert.equal(ctx.document.documentElement.dataset.festive,undefined);
  // Restoring saved design reverts back to christmas when leaving without saving.
  ctx.restoreSavedDesign();
  assert.equal(ctx.document.documentElement.dataset.design,'christmas');
 });

 test(lang+' admin family groups lay out all four groups, default new people to relatives, and lock pets to Pets',()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="relative-add"[\s\S]*name="group"[\s\S]*value="relatives" selected/);
  assert.doesNotMatch(html,/id="relative-add"[\s\S]*value="pets"[\s\S]*<\/form>/);
  assert.match(html,/id="pet-add"/);
  const listEl={innerHTML:'',querySelectorAll:()=>[]},errEl={textContent:''};
  const prevQuery=ctx.document.querySelector;
  const prevQueryAll=ctx.document.querySelectorAll;
  ctx.document.querySelector=sel=>sel==='#members-list'?listEl:sel==='#members-error'?errEl:prevQuery(sel);
  ctx.document.querySelectorAll=sel=>sel==='#members-list .member-group'?[]:prevQueryAll(sel);
  vm.runInContext(`family={languages:['en'],sourceLanguage:'en',members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],use:{}},
   {id:'nana',name:{en:'Nana'},aliases:['Nana'],group:'relatives',use:{}},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends',use:{}},
   {id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet',use:{}}
  ]}`,ctx);
  ctx.renderMembers();
  for(const g of ['family','relatives','friends','pets'])
   assert.ok(listEl.innerHTML.includes(`data-group="${g}"`),`missing group section ${g}`);
  const profiles=vm.runInContext('family.members',ctx);
  profiles[0].aliases.push('Annie');
  profiles[0].birthday='1990';
  const correct=(name,to='nana')=>ctx.correctedMembers(profiles,'en','anna',to,name);
  assert.equal(correct('Anna'),null);
  assert.equal(correct(null,'rex'),null);
  assert.equal(correct(null,'anna'),null);
  assert.equal(correct('Annie').members.length,4);
  assert.equal(correct('Annie').members[1].aliases.join(','),'Nana,Annie');
  const combined=correct(null);
  assert.equal(combined.members.length,3);
  assert.equal(combined.members[0].aliases.join(','),'Nana,Anna,Annie');
  assert.equal(combined.members[0].birthday,'1990');
  assert.equal(combined.members[0].group,'relatives');
  profiles[1].birthday='1980';
  assert.equal(correct(null),null);
  assert.equal(profiles[0].aliases.length,2);
  // Human cards have family/relatives/friends choices and move buttons, never pets.
  const humanCard=ctx.memberBlock({id:'anna',name:{en:'Anna'},aliases:['Anna'],use:{}},false);
  assert.match(humanCard,/data-member-group="family"/);
  assert.match(humanCard,/value="relatives"/);
  assert.match(humanCard,/value="friends"/);
  assert.doesNotMatch(humanCard,/value="pets"/);
  assert.match(humanCard,/data-member-move="-1"/);
  // Pet cards are locked to Pets (disabled select) and omit birthday.
  const petCard=ctx.memberBlock({id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet',use:{}},false);
  assert.match(petCard,/data-member-kind="pet"/);
  assert.match(petCard,/data-member-group="pets"/);
  assert.match(petCard,/<select name="group" disabled><option value="pets" selected>/);
  assert.doesNotMatch(petCard,/name="birthday"/);
  // New person defaults to relatives; new pet is locked to pets.
  const newPet=ctx.memberBlock({id:'',name:{},aliases:[],use:{},kind:'pet',group:'pets'},true);
  assert.ok(newPet.includes(lang==='uk'?'Новий улюбленець':'New pet'));
  assert.equal(ctx.resolveMemberGroup({kind:'pet',group:'family'}),'pets');
  assert.equal(ctx.resolveMemberGroup({kind:'person'}),'family');
  assert.equal(ctx.resolveMemberGroup({kind:'person',group:'friends'}),'friends');
 });

 test(lang+' upload page shows Show added photos link when published photos are hidden by default group filter',async()=>{
  const batches={
   batchF:{id:'batchF',title:'Friends picnic',created:'2026-07-01T10:00:00Z',published:false,files:[
    {id:'f1',name:'picnic.jpg',status:'ready',date:'2026-07-01T10:00:00Z',people:['Anna']}
   ]},
   batchPet:{id:'batchPet',title:'Park walk',created:'2026-07-02T10:00:00Z',published:false,files:[
    {id:'f2',name:'dog.jpg',status:'ready',date:'2026-07-02T10:00:00Z',people:[],pet:true}
   ]}
  };
  const server=(path,opts={})=>{
   if(path==='/api/uploads/status')return {status:200,body:{enabled:true,indexReady:true,maxBatch:300,maxFileBytes:40*1024*1024}};
   if(path==='/api/uploads/events')return {status:200,body:{events:[]}};
   if(path==='/api/uploads/batches/batchF'&&!opts.method)return {status:200,body:batches.batchF};
   if(path==='/api/uploads/batches/batchF/publish'){batches.batchF.published=true;return {status:200,body:{photos:1,year:'2026',eventId:'ev-friends'}}}
   if(path==='/api/uploads/batches/batchPet'&&!opts.method)return {status:200,body:batches.batchPet};
   if(path==='/api/uploads/batches/batchPet/publish'){batches.batchPet.published=true;return {status:200,body:{photos:1,year:'2026',eventId:'ev-pet'}}}
   return {status:404,body:{error:'Not found'}};
  };
  // Saved filter excludes the family group so Anna is hidden by the active group filter.
  const page=uploadPage(lang,server,{storage:{'family-upload-batches':JSON.stringify([{id:'batchF',title:'Friends picnic',created:'2026-07-01T10:00:00Z'}]),'ourdays-people-filter':JSON.stringify({excludedGroups:['family','friends'],members:{}})}});
  await page.flush();
  page.node('#upload-history').value='batchF';
  await page.node('#upload-history').onchange();
  await page.node('#publish-upload').onclick();
  const out=page.node('#publish-result').innerHTML;
  const expectedText=lang==='uk'?'Показати додані фото':'Show added photos';
  const expectedNote=lang==='uk'?'Деякі додані фото приховані поточним фільтром людей.':'Some added photos are hidden by your current people filter.';
  const expectedPath=lang==='uk'?'/uk.html?year=2026&people=anna&match=groups#event=ev-friends':'/?year=2026&people=anna&match=groups#event=ev-friends';
  assert.ok(out.includes(expectedNote),`missing "${expectedNote}" in ${out}`);
  assert.ok(out.includes(expectedText),`missing "${expectedText}" in ${out}`);
  assert.ok(out.includes(expectedPath),`missing "${expectedPath}" in ${out}`);

  // Unnamed-pet photo when Pets is excluded also triggers the "Show added photos" link.
  const petPage=uploadPage(lang,server,{storage:{'family-upload-batches':JSON.stringify([{id:'batchPet',title:'Park walk',created:'2026-07-02T10:00:00Z'}]),'ourdays-people-filter':JSON.stringify({excludedGroups:['friends','pets'],members:{}})}});
  await petPage.flush();
  petPage.node('#upload-history').value='batchPet';
  await petPage.node('#upload-history').onchange();
  await petPage.node('#publish-upload').onclick();
  const petOut=petPage.node('#publish-result').innerHTML;
  assert.ok(petOut.includes(expectedNote),`missing pet note in ${petOut}`);
  assert.ok(petOut.includes(expectedText),`missing pet link in ${petOut}`);
 });

 test(lang+' the last saved answer remains visible when the active round is already closed',async()=>{
  const {ctx}=adminPage(lang),nodes={},focused=[];
  ctx.document.querySelector=s=>nodes[s]??={hidden:false,textContent:'',dataset:{},replaceChildren(){},
   querySelector(){return null},focus(){focused.push(s)},scrollIntoView(){}};
  const calls=[];
  ctx.loadTraining=async()=>{};
  ctx.api=async url=>{
   calls.push(url);
   if(url.endsWith('/answer'))return {ok:true,revision:8};
   return {module:'documents',revision:8,question:null,answered:0,round:null};
  };
  vm.runInContext("trainingRound={module:'documents',revision:7,answered:9,question:{id:99,position:10}}",ctx);
  await ctx.submitTrainingAnswer('ordinary');
  assert.equal(calls.length,2);
  assert.equal(nodes['#training-round'].hidden,true);
  assert.equal(nodes['#training-result'].hidden,false);
  assert.ok(nodes['#training-result'].innerHTML.includes(lang==='uk'?'Раунд завершено':'Round finished'));
  assert.match(nodes['#training-result'].innerHTML,/10.*sort=sensitive/);
  assert.equal(focused.at(-1),'#training-result');
  assert.equal(vm.runInContext('trainingRound',ctx),null);
 });

 test(lang+' training cards focus the requested panel and do not request two rounds at once',async()=>{
  const {ctx}=adminPage(lang),nodes={},focused=[],scrolled=[];
  ctx.document.querySelector=s=>nodes[s]??={hidden:false,textContent:'',setAttribute(){},removeAttribute(){},
   focus(){focused.push(s)},scrollIntoView(){scrolled.push(s)}};
  vm.runInContext("indexReadyForReview=true;trainingState={modules:[{module:'documents',pending:1},{module:'faces'},{module:'series'}]};drawTrainingCards()",ctx);
  const html=nodes['#training-cards'].innerHTML;
  assert.match(html,/data-training-act="round" data-module="documents"/);
  assert.doesNotMatch(html,/data-training-act="more" data-module="(documents|faces)"/);
  assert.match(html,/href="\?people=guided"/);
  assert.match(html,/data-training-act="more" data-module="series"/);
  const open=act=>ctx.openTrainingPanel({dataset:{trainingAct:act,module:'documents'},textContent:'test'});
  ctx.openTrainingRound=async()=>{};
  ctx.loadTrainingHidden=async()=>{};
  ctx.loadOtherFaces=async()=>{};
  ctx.openTrainingRuns=async()=>{};
  for(const act of ['round','more','hidden','other-faces','runs'])await open(act);
  assert.deepEqual(scrolled,['#training-round','#training-round','#training-hidden','#training-other-faces','#training-runs']);
  assert.deepEqual(scrolled,focused);
  nodes['#training-result']={hidden:true,dataset:{},focus(){focused.push('result')},scrollIntoView(){}};
  ctx.showTrainingResult('documents','done');
  assert.match(nodes['#training-result'].innerHTML,/sort=sensitive/);
  assert.match(ctx.trainingNext('faces'),/sort=document/);
  assert.match(ctx.trainingNext('nudity'),/admin-review/);
  ctx.openTrainingRuns=async()=>{nodes['#training-error'].textContent='offline'};
  await open('runs');
  assert.equal(focused.at(-1),'#training-error');
  ctx.openTrainingRuns=async()=>{vm.runInContext('navigation++',ctx)};
  await open('runs');
  assert.equal(focused.length,6);
  assert.equal(nodes['#training-cards'].inert,false);
 });
 test(lang+' admin training tab shows private images directly, handles 409 conflicts, read-only rounds, back and undo',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/data-tool="training"/);
  assert.match(html,/id="training-summary"/);
  assert.match(html,/id="admin-training"/);
  assert.match(html,/id="training-round"/);
  assert.match(html,/id="training-runs"/);

  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',value:'',disabled:false,onclick:null,
   replaceChildren(){this.innerHTML='';this.textContent=''},
   querySelector(){return null},
   querySelectorAll(){return []}
  });
  const nodes={
   '#training-summary':el(),'#training-summary-lead':el(),'#training-summary-detail':el(),'#training-summary-review':el(),
   '#admin-training':el(),'#training-cards':el(),'#training-round':el(),'#training-stage':el(),
   '#training-choices':el(),'#training-conflict':el(),'#training-round-title':el(),
   '#training-round-progress':el(),'#training-round-back':el(),'#training-runs':el(),'#training-error':el(),
   '#admin-toast':el(),'#training-restore-ver':el()
  };
  const prevQuery=ctx.document.querySelector;
  const prevQueryAll=ctx.document.querySelectorAll;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.document.querySelectorAll=sel=>prevQueryAll(sel);

  // 1. First-screen upload summary (Design 4.10) hides when empty, renders counts when active.
  ctx.drawTrainingSummary({modules:[],jobs:{ready:0,waiting:0,background:0,failed:0}});
  assert.equal(nodes['#training-summary'].hidden,true);
  ctx.drawTrainingSummary({
   modules:[{module:'documents',pending:4}],
   jobs:{ready:120,waiting:3,background:80,failed:1}
  });
  assert.equal(nodes['#training-summary'].hidden,false);
  assert.match(nodes['#training-summary-lead'].textContent,/120/);
  assert.match(nodes['#training-summary-lead'].textContent,/3/);
  assert.match(nodes['#training-summary-detail'].textContent,/4/);
  assert.match(nodes['#training-summary-detail'].textContent,/1/);
  vm.runInContext('summaryLibrary={totalPhotos:12347,years:[{videoFacets:{a:{b:2}}}]};summaryPrivacy=2',ctx);
  ctx.drawTrainingSummary({modules:[],jobs:{ready:12349,waiting:0,fileErrors:4,failedJobs:1,failed:5}});
  const lead=nodes['#training-summary-lead'].textContent;
  assert.match(lead,/12\D345.*, 2 /);
  assert.match(lead,lang==='uk'?/приватності.*2/iu:/Privacy check.*2/);
  assert.doesNotMatch(lead,/12349|Nothing waiting|Нічого не чекає/);
  assert.match(nodes['#training-summary-detail'].textContent,/4.*1/);
  vm.runInContext('summaryLibrary=null;summaryPrivacy=null',ctx);
  assert.equal(ctx.datesGroupTitle({id:'uploaded-event-folder-demo',title:'Old photos',start:'',titleSource:'person'}),lang==='uk'?'Старі фото':'Old photos');
  assert.equal(ctx.datesGroupTitle({id:'custom',title:'Old photos',titleSource:'person'}),'Old photos');
  assert.equal(ctx.questionsWaiting(1),lang==='uk'?'1 запитання чекає':'1 question waiting');
  assert.equal(ctx.questionsWaiting(2),lang==='uk'?'2 запитання чекають':'2 questions waiting');
  assert.equal(ctx.questionsWaiting(11),lang==='uk'?'11 запитань чекають':'11 questions waiting');

  // 2. Honest audit lines across all states.
  // The owner could not tell what "suggestions only" meant: say that nothing is hidden and how to turn auto-hide on.
  assert.match(ctx.trainingAuditLine({state:'none'}),lang==='uk'?/нічого не приховує сам.*автоприховування/:/hides nothing by itself.*turn on auto-hide/);
  assert.match(ctx.trainingAuditLine({state:'insufficient',checked:12,candidates:100}),/12.*100/);
  assert.match(ctx.trainingAuditLine({state:'passed',checked:100,candidates:1000,errors:0,bound:2.8,target:3.0}),/100.*1000.*2\.8%.*3\.0%/);
  assert.match(ctx.trainingAuditLine({state:'paused',errors:1}),lang==='uk'?/Призупинено/:/Paused/);

  // 3. Stub fetch for read-only GET /round, POST /more, private card shown directly, 409 conflict, POST /back, and runs/undo.
  const calls=[];
  let roundStep=0;
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET';
   const body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/training'){
    return res(200,{
     modules:[
      {module:'documents',revision:2,version:1,rounds:1,answers:10,pending:2,state:'ready',audit:{state:'passed',checked:100,candidates:500,errors:0,bound:2.8,target:5.0},running:false},
      {module:'nudity',revision:5,version:1,rounds:1,answers:8,pending:2,state:'ready',audit:{state:'none',checked:0,candidates:0,errors:0,bound:null,target:5.0},running:false},
      {module:'faces',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',audit:{state:'none'},running:false},
      {module:'series',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',fallback:true,audit:{state:'none'},running:false},
      {module:'covers',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',audit:{state:'none'},running:false}
     ],
     jobs:{ready:50,waiting:2,background:0,failed:0}
    });
   }
   if(url==='/api/admin/training/nudity/round'){
    roundStep++;
    if(roundStep===1){
     return res(200,{module:'nudity',revision:5,round:'r1',total:10,answered:0,
      question:{id:'q1',position:1,kind:'nudity',photos:['p-secret-1'],choices:['hide','ordinary','unsure'],private:true}});
    }
    return res(200,{module:'nudity',revision:6,round:'r1',total:10,answered:1,
     question:{id:'q2',position:2,kind:'nudity',photos:['p-secret-2'],choices:['hide','ordinary','unsure'],private:true}});
   }
   if(url==='/api/admin/training/nudity/more'){
    return res(200,{ok:true,revision:6,round:'r2'});
   }
   if(url==='/api/admin/training/nudity/answer'){
    if(body.question==='q1')return res(409,{error:'Already answered',answeredBy:'Alex',answer:'hide'});
    return res(200,{ok:true,revision:7});
   }
   if(url==='/api/admin/training/nudity/back'){
    return res(200,{ok:true,revision:7});
   }
   if(url==='/api/admin/training/nudity/runs'){
    return res(200,{revision:7,runs:[{id:'run-9',version:2,state:'done',report:{}}],versions:[1,2]});
   }
   return res(404,{error:'Not found'});
  };

  await ctx.loadTraining();
  assert.equal(nodes['#admin-training'].hidden,false);
  assert.match(nodes['#training-cards'].innerHTML,/data-training-module="documents"/);
  assert.match(nodes['#training-cards'].innerHTML,/data-training-module="nudity"/);
  // The series fallback note covers a tie too: the learned rule did not beat the default.
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'навчене правило не перевершило його на перевірених прикладах':'the learned rule did not beat it on checked examples'));

  // GET /round is strictly read-only (no POST /more).
  calls.length=0;
  await ctx.openTrainingRound('nudity',false);
  assert.deepEqual(calls.map(c=>`${c.method} ${c.url}`),['GET /api/admin/training/nudity/round']);
  // The private card is shown directly: img src, no data-src, no Show button, answers enabled at once.
  assert.match(nodes['#training-stage'].innerHTML,/ src="\/api\/admin\/training\/photo\/p-secret-1\/preview"/);
  assert.doesNotMatch(nodes['#training-stage'].innerHTML,/data-src=|data-training-reveal|private-reveal|is-closed/);
  assert.doesNotMatch(nodes['#training-choices'].innerHTML,/disabled/);

  // Submit -> receives 409 {answeredBy:'Alex', answer:'hide'}, displays note, advances to q2 shown directly.
  nodes['#training-stage'].querySelector=()=>null;
  calls.length=0;
  await ctx.submitTrainingAnswer('hide');
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/nudity/answer');
  assert.equal(calls[0].body.question,'q1');
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);
  // Two-admin conflict message shown, and next card q2 is shown directly too.
  assert.equal(nodes['#training-conflict'].hidden,false);
  assert.match(nodes['#training-conflict'].textContent,/Alex/);
  assert.match(nodes['#training-stage'].innerHTML,/ src="\/api\/admin\/training\/photo\/p-secret-2\/preview"/);
  assert.doesNotMatch(nodes['#training-stage'].innerHTML,/data-src=|data-training-reveal/);

  // Explicit POST /more opens a new round; POST /back undoes the last answer.
  calls.length=0;
  await ctx.openTrainingRound('nudity',true);
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/nudity/more');

  // A fresh round with no answer of ours yet: Back never sends the unanswered card.
  calls.length=0;
  await ctx.undoTrainingBack();
  assert.equal(calls.length,0,'no Back without lastQuestion or an own answer');
  // With the server's lastQuestion, Back sends exactly that question.
  vm.runInContext(`trainingRound=Object.assign({},trainingRound,{canBack:true,lastQuestion:'q1'})`,ctx);
  await ctx.undoTrainingBack();
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/nudity/back');
  assert.equal(calls[0].body.question,'q1');

  // Run history lists runs with Undo + Restore previous rule.
  await ctx.openTrainingRuns('nudity');
  assert.equal(nodes['#training-runs'].hidden,false);
  assert.match(nodes['#training-runs'].innerHTML,/data-training-undo="run-9"/);
  assert.match(nodes['#training-runs'].innerHTML,/data-training-restore="nudity"/);
 });

 test(lang+' admin training N4 covers 404 vs 500, held-button target, Learning label, retry key freshness, stale 409 recovery, round finished, and hotkey guards',async()=>{
  const {ctx,docListeners}=adminPage(lang);
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''},
   querySelector(){return null},querySelectorAll(){return []},onclick:null
  });
  const nodes={
   '#admin-training':el(),'#training-lead':el(),'#training-cards':el(),'#training-round':el(),
   '#training-stage':el(),'#training-choices':el(),'#training-conflict':el(),'#training-runs':el(),
   '#training-error':el(),'#training-retry':el(),'#training-round-title':el(),'#training-round-progress':el(),
   '#training-round-back':el(),'#training-summary':el(),'#training-summary-lead':el(),
   '#training-summary-detail':el(),'#training-summary-review':el(),'#toast':el()
  };
  const keyListeners=[];
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};

  // 1. Held-uploads summary button (waiting > 0) navigates to #admin-held (Sort imports), NOT #admin-training.
  ctx.location.hash='#admin-overview';
  ctx.drawTrainingSummary({jobs:{ready:40,waiting:3,background:0,failed:0},modules:[{module:'documents',pending:2}]});
  nodes['#training-summary-review'].onclick();
  assert.equal(ctx.location.hash,'#admin-held');

  // 2. 404 hides #admin-training; 500 throws on fromOpenTool=true and shows #training-retry on direct call.
  ctx.fetch=async()=>({ok:false,status:404,json:async()=>({error:'Not found'})});
  await ctx.loadTraining(true);
  assert.equal(nodes['#admin-training'].hidden,true);

  ctx.fetch=async()=>({ok:false,status:500,json:async()=>({error:'Internal server error'})});
  await assert.rejects(()=>ctx.loadTraining(true),/Internal server error/);
  await ctx.loadTraining(false);
  assert.equal(nodes['#admin-training'].hidden,false);
  assert.equal(nodes['#training-retry'].hidden,false);

  // 3. Learning label when audit.state !== 'passed', and lead text drops "Every automatic pass can be undone".
  let rev=10, staleOnce=true, failNetOnce=false;
  const seenBackKeys=[], seenAnswerRevs=[];
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/training'){
    return res(200,{modules:[
     {module:'documents',revision:rev,version:1,rounds:2,answers:14,pending:0,state:'ready',audit:{state:'insufficient',checked:10,candidates:100,errors:0,bound:null,target:5.0},running:false}
    ],jobs:{}});
   }
   if(url==='/api/admin/training/documents/round'){
    if(rev===12)return res(200,{module:'documents',revision:12,round:'r1',total:10,answered:10,question:null,lastQuestion:'q10'});
    return res(200,{module:'documents',revision:rev,round:'r1',total:10,answered:2,question:{id:'q3',position:3,kind:'documents',photos:['p3'],choices:['document','ordinary','unsure'],private:true}});
   }
   if(url==='/api/admin/training/documents/answer'){
    seenAnswerRevs.push(body.revision);
    if(staleOnce){staleOnce=false;rev=11;return res(409,{error:'Stale revision'})}
    rev=12;
    return res(200,{ok:true,revision:12});
   }
   if(url==='/api/admin/training/documents/back'){
    seenBackKeys.push(body.retry);
    if(failNetOnce){failNetOnce=false;throw new TypeError('Network failed')}
    rev=11;
    return res(200,{ok:true,revision:11});
   }
   return res(404,{error:'Not found'});
  };
  await ctx.loadTraining();
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'Навчання: 14 відповідей':'Learning: 14 answers'));
  assert.ok(!nodes['#training-lead'].textContent.includes(lang==='uk'?'автоматичний прогін':'Every automatic pass'));

  // 4. Stale 409 WITHOUT answeredBy reloads revision (10 -> 11) so next submit succeeds (11 -> 12) and shows Round finished with Back visible!
  await ctx.openTrainingRound('documents',false);
  nodes['#training-stage'].querySelector=()=>null;
  await ctx.submitTrainingAnswer('document');
  assert.deepEqual(seenAnswerRevs,[10]);
  assert.equal(nodes['#training-conflict'].hidden,false);
  await ctx.submitTrainingAnswer('document');
  assert.deepEqual(seenAnswerRevs,[10,11]);
  assert.equal(nodes['#training-round'].hidden,false);
  assert.ok(nodes['#training-round-progress'].textContent.includes(lang==='uk'?'Раунд завершено':'Round finished'));
  assert.equal(nodes['#training-round-back'].hidden,false);

  // 5. Retry key reuses SAME key on network error, clears on HTTP reply, and mints FRESH key on next Back!
  failNetOnce=true;
  await ctx.undoTrainingBack(); // network error -> key kept
  await ctx.undoTrainingBack(); // retries with SAME key -> succeeds -> key cleared
  await ctx.undoTrainingBack(); // fresh Back -> MUST mint a NEW key
  assert.equal(seenBackKeys.length,3);
  assert.equal(seenBackKeys[0],seenBackKeys[1],'network retry must reuse same retry key');
  assert.notEqual(seenBackKeys[1],seenBackKeys[2],'new Back action must mint a fresh retry key');

  // 6. Re-opening the Training tab (fromOpenTool=true) redraws any open private card, shown directly (src, no data-src, no Show button).
  nodes['#training-stage'].innerHTML='<p>stale</p>';
  await ctx.loadTraining(true);
  assert.match(nodes['#training-stage'].innerHTML,/<img class="training-photo" src="\/api\/admin\/training\/photo\/p3\/preview"/);
  assert.doesNotMatch(nodes['#training-stage'].innerHTML,/stale|data-src=|data-training-reveal|is-closed/);

  // 7. Hotkeys 1-4: live keydown dispatch ignores ctrlKey/metaKey/altKey/repeat/open dialog/contentEditable, triggers on plain '1'.
  vm.runInContext(`activeTool='training'`,ctx);
  let clicked=0,dialogOpen=false;
  const hotkeyBtn={disabled:false,click(){clicked++}};
  const prevQ=ctx.document.querySelector;
  ctx.document.querySelector=sel=>{
   if(sel==='dialog[open]')return dialogOpen?{}:null;
   if(sel==='#training-choices [data-hotkey="1"]')return hotkeyBtn;
   return prevQ(sel);
  };
  const fire=ev=>{for(const fn of docListeners.keydown||[])fn({preventDefault(){},...ev})};
  fire({key:'1',ctrlKey:true});
  fire({key:'1',metaKey:true});
  fire({key:'1',altKey:true});
  fire({key:'1',repeat:true});
  fire({key:'1',target:{tagName:'DIV',isContentEditable:true}});
  dialogOpen=true;fire({key:'1'});dialogOpen=false;
  assert.equal(clicked,0,'guarded keydowns must never trigger hotkey answer');
  fire({key:'1'});
  assert.equal(clicked,1,'plain key 1 triggers hotkey answer');

  // 8. Undo this run & Restore previous rule confirm through askAdmin('training', ...), send POST, and re-enable button on network error.
  const dialogFields=new Map();
  const makeDialogNode=key=>{
   if(!dialogFields.has(key))dialogFields.set(key,{dataset:{},classList:{toggle(){}},querySelector:makeDialogNode,setAttribute(){},removeAttribute(k){delete this[k]},replaceChildren(){},append(){},scrollIntoView(){},focus(){}});
   return dialogFields.get(key);
  };
  const dlg=makeDialogNode('#admin-confirm');
  const confirmForm=makeDialogNode('form');
  confirmForm.elements={current:makeDialogNode('input')};
  const confirmOk=makeDialogNode('#confirm-ok');
  dlg.close=()=>{dlg.open=false;dlg.onclose?.()};
  dlg.showModal=()=>{dlg.open=true;setImmediate(()=>confirmForm.onsubmit({preventDefault(){},submitter:confirmOk}))};
  const {ctx:ctx2,links:links2}=adminPage(lang);
  for(const link of links2)link.querySelector=selector=>({textContent:link.dataset.tool,cloneNode(){return selector}});
  ctx2.clearTimeout=()=>{};ctx2.setTimeout=()=>{};
  const nodes2={
   '#admin-confirm':dlg,'#confirm-ok':confirmOk,'#confirm-cancel':makeDialogNode('#confirm-cancel'),
   '#confirm-title':makeDialogNode('#confirm-title'),'#confirm-text':makeDialogNode('#confirm-text'),
   '#confirm-preview':makeDialogNode('#confirm-preview'),'#confirm-error':makeDialogNode('#confirm-error'),
   '#confirm-section':makeDialogNode('#confirm-section'),'.care-symbol':makeDialogNode('.care-symbol'),
   '#training-restore-ver':{value:'1'},'#training-runs':el(),'#training-cards':el(),'#training-error':el(),
   '#training-lead':el(),'#training-retry':el(),'#admin-training':el(),'#toast':el()
  };
  ctx2.document.querySelector=sel=>nodes2[sel]||makeDialogNode(sel);
  const runPosts=[];
  let failUndoNet=true;
  ctx2.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   if(method==='POST')runPosts.push({url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/training/documents/runs/run-9/undo'){
    if(failUndoNet){failUndoNet=false;throw new TypeError('Offline')}
    return res(200,{ok:true});
   }
   if(url==='/api/admin/training/documents/restore')return res(200,{ok:true});
   if(url==='/api/admin/training/documents/runs')return res(200,{revision:8,runs:[],versions:[1,2]});
   if(url==='/api/admin/training')return res(200,{modules:[],jobs:{}});
   return res(404,{error:'Not found'});
  };
  const undoBtn={disabled:false,dataset:{module:'documents',trainingUndo:'run-9',rev:'7'},closest(s){return s==='[data-training-undo]'?this:null}};
  await ctx2.handleTrainingRunsClick({target:undoBtn});
  assert.equal(undoBtn.disabled,false,'undo button re-enabled after network error');
  await ctx2.handleTrainingRunsClick({target:undoBtn});
  assert.equal(runPosts.length,2);
  assert.equal(runPosts[0].url,'/api/admin/training/documents/runs/run-9/undo');
  assert.equal(runPosts[0].body.retry,runPosts[1].body.retry,'retry key reused across network error');
  const restoreBtn={disabled:false,dataset:{trainingRestore:'documents',rev:'8'},closest(s){return s==='[data-training-restore]'?this:null}};
  await ctx2.handleTrainingRunsClick({target:restoreBtn});
  assert.equal(runPosts[2].url,'/api/admin/training/documents/restore');
  assert.equal(runPosts[2].body.version,1);
  assert.equal(restoreBtn.disabled,false);
 });

 test(lang+' exposure check is available with no proposals and distinguishes errors from clean results',async()=>{
  const {ctx,html}=adminPage(lang),nodes=new Map();
  ctx.document.querySelector=k=>{
   if(!nodes.has(k))nodes.set(k,{children:[]});
   return nodes.get(k);
  };
  const get=ctx.document.querySelector;
  vm.runInContext("review={kinds:{}}",ctx);
  ctx.renderReview();
  assert.equal(get('#admin-review').hidden,false);
  assert.equal(get('#review-empty').hidden,false);
  assert.match(html,/id="exposure-form"/);
  assert.ok(html.includes(lang==='uk'?'Перевірити весь альбом':'Check entire album'));
  const r={available:true,state:'running',threshold:.3,total:63,checked:33,hidden:5,errors:1,skipped:2};
  assert.ok(ctx.renderScan(r));
  assert.equal(get('#exposure-progress').value,36);
  assert.equal(get('#exposure-threshold').value,'0.30');
  assert.equal(get('#exposure-stop').hidden,false);
  assert.equal(get('#exposure-start').hidden,true);
  assert.ok(!ctx.renderScan({...r,state:'done',checked:60}));
  assert.ok(get('#exposure-status').textContent.includes(lang==='uk'?'з пропусками':'with gaps'));
  assert.ok(get('#exposure-error').textContent.length);
  assert.ok(!get('#exposure-start').disabled);
  ctx.renderScan({...r,state:'idle',available:false});
  assert.ok(get('#exposure-start').disabled);
  vm.runInContext("review={kinds:{sensitive:{total:1,items:[{photo:'item',scan:45,hidden:true}]}}}",ctx);
  ctx.askAdmin=async()=>true;
  ctx.load=async()=>{};
  ctx.toast=()=>{};
  let call;
  ctx.api=async(path,body)=>{call=body;return {decided:1}};
  await ctx.decideReview('sensitive',['item'],'keep');
  assert.equal(call.scans.item,45);
 });

 test(lang+' admin privacy check uses Keep for this check and reports stillHidden directing to Hidden photos',async()=>{
  const {ctx}=adminPage(lang);
  const reviewSec={hidden:true},listEl={innerHTML:'',children:[]},toastEl={textContent:'',classList:{add(){},remove(){}}};
  const prevQuery=ctx.document.querySelector,prevQueryAll=ctx.document.querySelectorAll;
  ctx.document.querySelector=sel=>sel==='#admin-review'?reviewSec:sel==='#admin-review-list'?listEl:sel==='#toast'?toastEl:prevQuery(sel);
  ctx.document.querySelectorAll=sel=>sel==='.admin-review-kind[open]'?[]:prevQueryAll(sel);
  vm.runInContext(`review={kinds:{document:{total:2,items:[
   {photo:'p1',date:'2026-07-01',eventTitle:'Trip',thumb:'/t1',preview:'/p1',hidden:true,score:0.9},
   {photo:'p2',date:'2026-07-01',eventTitle:'Trip',thumb:'/t2',preview:'/p2',hidden:false,score:0.7}
  ]}}}`,ctx);
  ctx.renderReview();
  const keepLabel=lang==='uk'?'Залишити за цією перевіркою':'Keep for this check';
  assert.ok(listEl.innerHTML.includes(keepLabel),`missing "${keepLabel}"`);
  assert.ok(!listEl.innerHTML.includes(lang==='uk'?'Повернути в альбом':'Put back in the album'));

  let reply={decided:2,stillHidden:1};
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  ctx.askAdmin=async()=>true;
  ctx.load=async()=>{};
  ctx.fetch=async()=>({ok:true,status:200,json:async()=>reply});
  await ctx.decideReview('document',['p1','p2'],'keep');
  assert.match(toastEl.textContent,/2/);
  assert.match(toastEl.textContent,/1/);
  assert.ok(toastEl.textContent.includes(lang==='uk'?'Приховані фото':'Hidden photos'),toastEl.textContent);

  reply={decided:1,stillHidden:0};
  await ctx.decideReview('document',['p2'],'keep');
  assert.match(toastEl.textContent,/1/);
  assert.ok(!toastEl.textContent.includes(lang==='uk'?'Приховані фото':'Hidden photos'),toastEl.textContent);
 });

 test(lang+' admin Hidden by filter closes on logout, shows private content directly with Return enabled, asks once for a mixed selection and pages',async()=>{
  const {ctx}=adminPage(lang);
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',value:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''},
   querySelector(){return null},querySelectorAll(){return []}
  });
  const nodes={
   '#admin-training':el(),'#training-cards':el(),'#training-round':el(),'#training-stage':el(),
   '#training-choices':el(),'#training-conflict':el(),'#training-round-title':el(),
   '#training-round-progress':el(),'#training-round-back':el(),'#training-error':el(),
   '#training-hidden':el(),'#training-hidden-list':el(),'#training-hidden-status':el(),
   '#training-hidden-return-many':el(),'#training-hidden-more':el(),'#toast':el()
  };
  const prevQuery=ctx.document.querySelector,prevQueryAll=ctx.document.querySelectorAll;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.document.querySelectorAll=sel=>sel==='[data-hidden-tab]'?[]:prevQueryAll(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  const calls=[];let asked=0;
  ctx.askAdmin=async()=>{asked++;return true};
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url.startsWith('/api/admin/training/hidden?')){
    const offset=+new URL('http://x'+url).searchParams.get('offset');
    return res(200,offset?{total:3,offset,limit:48,revision:9,items:[{photo:'p-doc-3',module:'documents',kind:'document'}]}
     :{total:3,offset:0,limit:48,revision:9,items:[{photo:'p-doc-1',module:'documents',kind:'document'},{photo:'p-nud-1',module:'nudity',kind:'nudity'}]});
   }
   if(url==='/api/admin/training/hidden/return')return res(200,{ok:true,returned:body.photos.length,stillHidden:body.module==='documents'?1:0,revision:10});
   if(url==='/api/admin/training')return res(200,{modules:[],jobs:{}});
   return res(404,{error:'Not found'});
  };
  await ctx.loadTrainingHidden('all');
  let list=nodes['#training-hidden-list'].innerHTML;
  // Every photo is shown directly: src set, no Show button, no blur, checkbox and Return enabled.
  assert.match(list,/ src="\/api\/admin\/training\/photo\/p-doc-1\/preview"/);
  assert.match(list,/ src="\/api\/admin\/training\/photo\/p-nud-1\/preview"/);
  assert.doesNotMatch(list,/data-src=|data-hidden-reveal|private-reveal|is-blurred|disabled/);
  // Paging: 2 of 3 shown, so Show more appears and appends the next page.
  assert.equal(nodes['#training-hidden-more'].hidden,false);
  await ctx.loadTrainingHidden('all',2);
  assert.match(nodes['#training-hidden-list'].innerHTML,/p-doc-3/);
  assert.match(nodes['#training-hidden-list'].innerHTML,/p-doc-1/);
  assert.equal(nodes['#training-hidden-more'].hidden,true);
  // A mixed selection across two filters: one question, one combined message.
  vm.runInContext(`trainingHiddenPicked.add('documents p-doc-1');trainingHiddenPicked.add('nudity p-nud-1')`,ctx);
  calls.length=0;
  await ctx.returnHiddenSelection();
  assert.equal(asked,1,'one confirmation for the whole selection');
  assert.equal(calls.filter(c=>c.url==='/api/admin/training/hidden/return').length,2);
  assert.match(nodes['#toast'].textContent,/2/);
  assert.ok(nodes['#toast'].textContent.includes(lang==='uk'?'Приховані фото':'Hidden photos'),nodes['#toast'].textContent);
  assert.ok(nodes['#toast'].textContent.includes(lang==='uk'?'перевірять знову':'verified again'),nodes['#toast'].textContent);
  // One filter failing does not stop the other, and the failure stays on screen after the reloads.
  const okFetch=ctx.fetch;
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   if(url==='/api/admin/training/hidden/return'&&body.module==='documents'){calls.push({method:'POST',url,body});return {ok:false,status:500,json:async()=>({error:'Disk is busy'})}}
   return okFetch(url,opts);
  };
  vm.runInContext(`trainingHiddenPicked.clear();trainingHiddenPicked.add('documents p-doc-1');trainingHiddenPicked.add('nudity p-nud-1')`,ctx);
  calls.length=0;
  await ctx.returnHiddenSelection();
  assert.equal(calls.filter(c=>c.url==='/api/admin/training/hidden/return').length,2,'the second filter is still tried');
  assert.match(nodes['#training-error'].textContent,/1/);
  assert.ok(nodes['#training-error'].textContent.includes(lang==='uk'?'Не повернуто':'Not returned'),nodes['#training-error'].textContent);
  // Switching tools while a return is in flight drops its reply but never blocks the next return.
  let releaseReturn;
  ctx.fetch=async(url,opts={})=>{
   if(url==='/api/admin/training/hidden/return'){calls.push({method:'POST',url,body:JSON.parse(opts.body)});return new Promise(r=>{releaseReturn=()=>r({ok:true,status:200,json:async()=>({returned:1,stillHidden:0,revision:11})})})}
   return okFetch(url,opts);
  };
  vm.runInContext(`trainingHiddenPicked.clear();trainingHiddenPicked.add('documents p-doc-1')`,ctx);
  calls.length=0;
  const pending=ctx.returnHiddenSelection();
  for(let i=0;i<50&&calls.length<1;i++)await new Promise(r=>setImmediate(r));
  vm.runInContext('navigation++',ctx);
  releaseReturn();await pending;
  vm.runInContext(`trainingHiddenPicked.clear();trainingHiddenPicked.add('documents p-doc-1')`,ctx);
  const again=ctx.returnHiddenSelection();
  for(let i=0;i<50&&calls.length<2;i++)await new Promise(r=>setImmediate(r));
  assert.equal(calls.length,2,'a new return is sent after the tool switch');
  releaseReturn();await again;
  // A tab whose list fails to load does not change which filter the list belongs to.
  ctx.fetch=async(url,opts={})=>url.startsWith('/api/admin/training/hidden?module=nudity')?{ok:false,status:500,json:async()=>({error:'x'})}:okFetch(url,opts);
  await ctx.loadTrainingHidden('nudity');
  assert.equal(vm.runInContext('trainingHiddenFilter',ctx),'all');
  ctx.fetch=okFetch;
  // Logout: the list is emptied and hidden, nothing stays shown for the next administrator.
  await ctx.loadTrainingHidden('all');
  // showLogin resets the list (checked in the source); the reset itself is checked here.
  assert.match(String(ctx.showLogin),/resetTrainingHidden\(\)/);
  const logout=()=>ctx.resetTrainingHidden();
  logout();
  assert.equal(nodes['#training-hidden'].hidden,true);
  assert.equal(nodes['#training-hidden-list'].innerHTML,'');
  assert.equal(vm.runInContext('trainingHidden',ctx),null);
  assert.equal(vm.runInContext('trainingHiddenPicked.size',ctx),0);
  // Undo of a run says what it restored and why anything was left as it is.
  const undoText=ctx.trainingUndoText({restored:3,skipped:[{type:'stack',id:'s1',reason:'laterEdit'},{type:'stack',id:'s2',reason:'laterUndo'}]});
  assert.match(undoText,/3/);
  assert.ok(undoText.includes(lang==='uk'?'пізніше змінила людина':'changed later by a person'),undoText);
  assert.ok(undoText.includes(lang==='uk'?'скасування новішого прогону':'newer run was undone'),undoText);
  // A reply that arrives after logout is dropped.
  let release;ctx.fetch=async()=>new Promise(r=>{release=()=>r({ok:true,status:200,json:async()=>({total:1,items:[{photo:'late',module:'documents'}]})})});
  const late=ctx.loadTrainingHidden('all');logout();release();await late;
  assert.equal(vm.runInContext('trainingHidden',ctx),null);
 });

 test(lang+' admin training N5 shows OCR notice, shows document/nudity rounds and Hidden by filter directly, and returns with stillHidden',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="training-hidden"/);
  assert.match(html,/id="training-hidden-list"/);
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',value:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''},
   querySelector(){return null},
   querySelectorAll(){return []}
  });
  const nodes={
   '#admin-training':el(),'#training-cards':el(),'#training-round':el(),'#training-stage':el(),
   '#training-choices':el(),'#training-conflict':el(),'#training-round-title':el(),
   '#training-round-progress':el(),'#training-round-back':el(),'#training-error':el(),
   '#training-hidden':el(),'#training-hidden-list':el(),'#training-hidden-status':el(),
   '#training-hidden-return-many':el(),'#toast':el()
  };
  const prevQuery=ctx.document.querySelector,prevQueryAll=ctx.document.querySelectorAll;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.document.querySelectorAll=sel=>sel==='[data-hidden-tab]'?[]:prevQueryAll(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};

  const calls=[];
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/training'){
    return res(200,{
     modules:[
      {module:'documents',revision:3,version:1,rounds:1,answers:10,pending:1,state:'ready',ocr:false,hiddenCount:2,audit:{state:'passed',checked:60,candidates:200,errors:0,bound:4.8,target:5.0},running:false},
      {module:'nudity',revision:2,version:1,rounds:1,answers:10,pending:0,state:'idle',hiddenCount:1,audit:{state:'none',candidates:80},running:false}
     ],
     jobs:{}
    });
   }
   if(url==='/api/admin/training/documents/round'){
    // The private flag is omitted here: the round is shown directly either way.
    return res(200,{module:'documents',revision:3,round:'r1',total:10,answered:0,
     question:{id:'qd1',position:1,kind:'documents',photos:['p-doc-1'],choices:['document','screenshot','ordinary','unsure']}});
   }
   if(url.startsWith('/api/admin/training/hidden?')){
    return res(200,{total:2,offset:0,limit:48,revision:9,items:[
     {photo:'p-doc-9',module:'documents',source:'filter-documents',kind:'screenshot',date:'2026-07-01',eventTitle:'Trip',run:'r1',private:true},
     {photo:'p-nud-9',module:'nudity',source:'filter-nudity',kind:'nudity',date:'2026-07-02',eventTitle:'Beach',run:'r2',private:true}
    ]});
   }
   if(url==='/api/admin/training/hidden/return'){
    return res(200,{ok:true,returned:1,stillHidden:1,revision:10});
   }
   return res(404,{error:'Not found'});
  };

  await ctx.loadTraining();
  // OCR-missing notice shown on Documents card + Auto-hide active vs Suggestions only.
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'Розпізнавання тексту не встановлено':'Text recognition is not installed'));
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'Автоприховування активне':'Auto-hide active'));
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'Лише підказки':'Suggestions only'));

  // Documents round shows the photo directly, with answers enabled at once.
  await ctx.openTrainingRound('documents',false);
  assert.match(nodes['#training-stage'].innerHTML,/ src="\/api\/admin\/training\/photo\/p-doc-1\/preview"/);
  assert.doesNotMatch(nodes['#training-stage'].innerHTML,/data-src=|data-training-reveal|private-reveal|is-closed/);
  assert.doesNotMatch(nodes['#training-choices'].innerHTML,/disabled/);

  // Hidden by filter list shows images directly (src, no Show button, no blur) and uses Design 4.10 button labels.
  await ctx.loadTrainingHidden('all');
  assert.equal(nodes['#training-hidden'].hidden,false);
  assert.ok(nodes['#training-hidden-status'].textContent.includes(lang==='uk'?'призупиняє автоприховування':'pauses auto-hide'));
  const listHtml=nodes['#training-hidden-list'].innerHTML;
  assert.match(listHtml,/ src="\/api\/admin\/training\/photo\/p-doc-9\/preview"/);
  assert.match(listHtml,/ src="\/api\/admin\/training\/photo\/p-nud-9\/preview"/);
  assert.doesNotMatch(listHtml,/data-src=|data-hidden-reveal|private-reveal|is-blurred|disabled/);
  assert.ok(listHtml.includes(lang==='uk'?'Це звичайне фото':'This is an ordinary photo'));
  assert.ok(listHtml.includes(lang==='uk'?'Повернути до сімейного альбому':'Return to the family album'));

  // Returning from filter sends POST /hidden/return with retry key and surfaces stillHidden > 0 directing to Hidden photos.
  calls.length=0;
  await ctx.returnHiddenFilter('documents',['p-doc-9']);
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/hidden/return');
  assert.deepEqual(calls[0].body.photos,['p-doc-9']);
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);
  assert.ok(nodes['#toast'].textContent.includes(lang==='uk'?'Приховані фото':'Hidden photos'),nodes['#toast'].textContent);

  // A10 audit fraction bound (0.047 -> 4.7%) + Start verification shown only when candidates > 0 and not already passed/running.
  assert.match(ctx.trainingAuditLine({state:'passed',planned:60,checked:60,errors:0,bound:0.047,target:0.05}),/60.*60.*4\.7%.*5\.0%/);
  assert.match(nodes['#training-cards'].innerHTML,/data-training-act="audit" data-module="nudity"/);
  assert.doesNotMatch(nodes['#training-cards'].innerHTML,/data-training-act="audit" data-module="documents"/);
  calls.length=0;
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/training/documents/audit')return res(200,{ok:true,revision:4});
   if(url==='/api/admin/training')return res(200,{modules:[{module:'documents',revision:4,version:1,rounds:1,answers:10,pending:10,state:'ready',ocr:true,hiddenCount:0,audit:{state:'running',planned:60,checked:0,errors:0,bound:null,target:0.05},running:false},{module:'nudity',revision:5,version:1,rounds:1,answers:8,pending:1,state:'ready',sensitivity:{female:'medium',male:'low',breast:'high'},modelMisses:2,hiddenCount:0,audit:{state:'none'},running:false}],jobs:{}});
   if(url==='/api/admin/training/documents/round')return res(200,{module:'documents',revision:4,round:'audit-1',total:10,answered:0,question:{id:'aq-1',position:1,kind:'audit',photos:['p-a1'],choices:['document','ordinary','unsure'],private:true}});
   if(url==='/api/admin/training/nudity/round'){
    const answered=calls.some(c=>c.url==='/api/admin/training/nudity/answer');
    return res(200,answered
     ?{module:'nudity',revision:6,round:'n-1',total:10,answered:1,question:{id:102,position:2,kind:'nudity',photos:['p-n2'],choices:['hide','keep','unsure'],private:true}}
     :{module:'nudity',revision:5,round:'n-1',total:10,answered:0,question:{id:101,position:1,kind:'nudity',photos:['p-n1'],choices:['hide','keep','unsure'],private:true}});
   }
   if(url==='/api/admin/training/nudity/answer')return res(200,{ok:true,revision:6});
   if(url==='/api/admin/training/nudity/back')return res(200,{ok:true,revision:7});
   return res(404,{error:'Not found'});
  };
  await ctx.startTrainingAudit('documents');
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/documents/audit');
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);
  assert.ok(nodes['#training-round-title'].textContent.includes(lang==='uk'?'Перевірка':'Verification'));

  // Neutral paused line when paused by a new version or return (errors: 0).
  assert.ok(ctx.trainingAuditLine({state:'paused',errors:0}).includes(lang==='uk'?'Перевірку призупинено':'Verification paused'));
  // Start verification stays hidden while a round is already pending.
  // A sample already drawn, or no fresh candidates, means the service would refuse a new check (409): no button, and say why.
  assert.equal(ctx.canStartTrainingAudit({state:'none',candidates:80}),true);
  assert.equal(ctx.canStartTrainingAudit({state:'insufficient',planned:1,checked:1,candidates:0}),false);
  assert.equal(ctx.canStartTrainingAudit({state:'paused',planned:60,candidates:40}),false);
  assert.equal(ctx.canStartTrainingAudit({state:'insufficient',candidates:0}),false);
  const roundNeeded=lang==='uk'?'потрібен ще один навчальний раунд':'Another learning round is needed';
  assert.ok(ctx.trainingAuditLine({state:'insufficient',planned:1,checked:1,candidates:0}).includes(roundNeeded));
  assert.ok(ctx.trainingAuditLine({state:'paused',errors:0,planned:60,candidates:40}).includes(roundNeeded));
  // Nothing drawn and nothing fresh: another learning round cannot help, only new photos can.
  const noFresh=ctx.trainingAuditLine({state:'paused',errors:0,planned:0,candidates:0});
  assert.ok(!noFresh.includes(roundNeeded),noFresh);
  assert.ok(noFresh.includes(lang==='uk'?'Нових фото для перевірки поки немає':'No new photos to check yet'),noFresh);
  assert.ok(!ctx.trainingAuditLine({state:'insufficient',checked:12,candidates:100}).includes(roundNeeded));
  assert.doesNotMatch(nodes['#training-cards'].innerHTML,/data-training-act="audit" data-module="nudity"/);

  // A9 nudity card shows plain-language sensitivity (no numeric scores) and optional hide reason.
  assert.ok(nodes['#training-cards'].innerHTML.includes(lang==='uk'?'Висока чутливість':'High sensitivity'));
  await ctx.openTrainingRound('nudity',false);
  assert.match(nodes['#training-choices'].innerHTML,/id="nudity-hide-reason"/);
  // The reason list does not promise how a reasonless hide is learned from.
  assert.ok(nodes['#training-choices'].innerHTML.includes(lang==='uk'?'>Без конкретної причини<':'>No specific reason<'));
  assert.ok(!nodes['#training-choices'].innerHTML.includes(lang==='uk'?'лише це фото':'this photo only'));
  nodes['#training-stage'].querySelector=()=>null;
  nodes['#nudity-hide-reason']={value:'breast'};
  calls.length=0;
  await ctx.submitTrainingAnswer('hide');
  assert.equal(calls[0].body.reason,'breast');

  // Back sends the previously answered question ID (101), not the next unanswered question (102).
  calls.length=0;
  await ctx.undoTrainingBack();
  assert.equal(calls[0].method,'POST');
  assert.equal(calls[0].url,'/api/admin/training/nudity/back');
  assert.equal(calls[0].body.question,101);

  // Processing summary shows failed count and blocked stages by module name (A3), plus Retry failed jobs when jobs.revision is present.
  nodes['#training-summary']=el();
  nodes['#training-summary-lead']=el();
  nodes['#training-summary-detail']=el();
  nodes['#training-summary-review']=el();
  nodes['#training-summary-retry']=el();
  nodes['#training-jobs-retry']=el();
  ctx.drawTrainingSummary({modules:[],jobs:{ready:5,waiting:0,background:0,failed:2,blocked:1,blockedModules:['documents','series']}});
  assert.equal(nodes['#training-summary'].hidden,false);
  assert.equal(nodes['#training-summary-retry'].hidden,true,'Retry stays hidden when jobs.revision is absent');
  assert.equal(nodes['#training-jobs-retry'].hidden,true);
  assert.ok(nodes['#training-summary-detail'].textContent.includes(lang==='uk'?'Технічні збої: 2':'Technical failures: 2'));
  assert.ok(nodes['#training-summary-detail'].textContent.includes(lang==='uk'?'Заблоковані етапи':'Blocked stages'));
  assert.ok(nodes['#training-summary-detail'].textContent.includes(lang==='uk'?'Схожі фото':'Similar photos'));
  ctx.drawTrainingSummary({modules:[],jobs:{ready:5,waiting:0,background:0,failed:2,revision:14}});
  assert.equal(nodes['#training-summary-retry'].hidden,false);
  assert.equal(nodes['#training-jobs-retry'].hidden,false);
  const prevFetch=ctx.fetch;
  let retryConflict=true;
  calls.length=0;
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url==='/api/admin/processing/retry'){
    if(retryConflict){retryConflict=false;return res(409,{error:'stale'})}
    return res(200,{ok:true,retried:2});
   }
   if(url==='/api/admin/training')return res(200,{modules:[],jobs:{ready:5,waiting:0,background:0,failed:0}});
   return res(404,{error:'Not found'});
  };
  await ctx.retryProcessingJobs(14);
  assert.equal(calls[0].url,'/api/admin/processing/retry');
  assert.equal(calls[0].body.revision,14);
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);
  assert.equal(calls[1].url,'/api/admin/training','409 reloads training status');
  calls.length=0;
  await ctx.retryProcessingJobs(15);
  assert.equal(calls[0].url,'/api/admin/processing/retry');
  assert.equal(calls[0].body.revision,15);
  assert.ok(nodes['#toast'].textContent.includes('2'));
  ctx.fetch=prevFetch;

  // canBack from server controls Back button visibility across reload and second administrator (#188).
  vm.runInContext(`trainingLastQuestions.clear();trainingRound={module:'nudity',revision:8,round:'n-1',total:10,answered:1,canBack:false,question:{id:103,position:2,kind:'nudity',photos:['p-n3'],choices:['hide','keep','unsure'],private:true}};drawTrainingRound();`,ctx);
  assert.equal(nodes['#training-round-back'].hidden,true,'canBack=false hides Back for a second administrator');
  calls.length=0;
  await ctx.undoTrainingBack();
  assert.equal(calls.length,0,'canBack=false prevents Back POST');
  vm.runInContext(`trainingRound={module:'nudity',revision:8,round:'n-1',total:10,answered:1,canBack:true,lastQuestion:102,question:{id:103,position:2,kind:'nudity',photos:['p-n3'],choices:['hide','keep','unsure'],private:true}};drawTrainingRound();`,ctx);
  assert.equal(nodes['#training-round-back'].hidden,false,'canBack=true shows Back after reload even with empty stack');
  await ctx.undoTrainingBack();
  assert.equal(calls[0].url,'/api/admin/training/nudity/back');
  assert.equal(calls[0].body.question,102);
 });

 test(lang+' admin series N6 collapses into a stack by default and requires explicit confirmation to Hide extra frames',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="series-training-link"/);
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''},
   querySelector(){return {disabled:false}}
  });
  const nodes={
   '#admin-series':el(),'#series-current':el(),'#series-undo':el(),'#series-status':el(),
   '#series-compact':el(),'#series-intro':el(),'#scene-help':el(),'#series-summary':el(),
   '#series-continue':el(),'#series-error':el(),'#toast':el()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};

  const sampleSeries={
   available:true,collapse:true,open:2,next:'s2',undo:null,compact:{tucked:4,answers:2,newAnswers:2,rounds:0},
   series:[{
    id:'s1',event:'ev1',eventTitle:'Coast',date:'2026-07-01',
    photos:[
     {id:'p1',date:'2026-07-01T10:00:00Z',preview:'/p1',full:'/f1',sharp:0.9,keep:true},
     {id:'p2',date:'2026-07-01T10:00:02Z',preview:'/p2',full:'/f2',sharp:0.5,keep:false}
    ]
   }]
  };
  vm.runInContext(`series=${JSON.stringify(sampleSeries)};`,ctx);
  ctx.renderSeries();
  // Primary button collapses into a stack; Hide extra frames is a separate explicit button.
  assert.match(nodes['#series-current'].innerHTML,/data-series="collapse"/);
  assert.match(nodes['#series-current'].innerHTML,/data-series="hide"/);
  assert.ok(nodes['#series-current'].innerHTML.includes(lang==='uk'?'Згорнути в стос':'Collapse into stack'));
  assert.ok(nodes['#series-current'].innerHTML.includes(lang==='uk'?'Приховати зайві кадри':'Hide extra frames'));

  const calls=[];
  ctx.fetch=async(url,opts={})=>{
   calls.push({url,body:opts.body?JSON.parse(opts.body):null});
   return {ok:true,status:200,json:async()=>({hidden:0,returned:0,...sampleSeries})};
  };
  let confirmCalls=0,confirmAnswer=false;
  ctx.askAdmin=async()=>{confirmCalls++;return confirmAnswer};

  // Default collapse sends collapse:true, hide:false without asking to hide anything.
  await ctx.decideSeries('collapse');
  assert.equal(confirmCalls,0);
  assert.equal(calls[0].body.collapse,true);
  assert.equal(calls[0].body.hide,false);

  // A service without collapse support hides unticked frames, so the page offers no Collapse then.
  calls.length=0;confirmCalls=0;
  const oldService=Object.assign({},sampleSeries);delete oldService.collapse;
  vm.runInContext(`series=${JSON.stringify(oldService)};seriesShown='s1';seriesKeep.clear();seriesKeep.add('p1');`,ctx);
  ctx.renderSeries();
  assert.doesNotMatch(nodes['#series-current'].innerHTML,/data-series="collapse"/);
  assert.match(nodes['#series-current'].innerHTML,/data-series="hide"/);
  await ctx.decideSeries('collapse');
  assert.equal(calls.length,0,'no request that an older service would turn into hiding');
  assert.equal(confirmCalls,0);

  // Explicit "Hide extra frames" asks first; cancelling sends ZERO requests.
  calls.length=0;confirmCalls=0;confirmAnswer=false;
  vm.runInContext(`series=${JSON.stringify(sampleSeries)};seriesShown='s1';seriesKeep.clear();seriesKeep.add('p1');`,ctx);
  await ctx.decideSeries('hide');
  assert.equal(confirmCalls,1);
  assert.equal(calls.length,0);

  // Confirming "Hide extra frames" sends hide:true, collapse:false.
  confirmAnswer=true;
  await ctx.decideSeries('hide');
  assert.equal(confirmCalls,2);
  assert.equal(calls[0].body.hide,true);
  assert.equal(calls[0].body.collapse,false);
  assert.equal(ctx.trainingChoiceText('compact'),lang==='uk'?'Згорнути в одне':'Collapse into one');
  assert.equal(ctx.trainingChoiceText('all'),lang==='uk'?'Залишити всі':'Keep all');

  // Series training card lets admin optionally pick a cover sent only with 'compact', omitted on 'all'.
  const trNodes={
   '#training-round':{hidden:true},'#training-round-title':{textContent:''},
   '#training-round-progress':{textContent:''},'#training-round-back':{hidden:true},
   '#training-conflict':{hidden:true,textContent:''},'#training-stage':{innerHTML:'',replaceChildren(){this.innerHTML=''}},
   '#training-choices':{innerHTML:'',replaceChildren(){this.innerHTML=''}},'#training-error':{textContent:''},
   '#training-cards':{innerHTML:'',replaceChildren(){this.innerHTML=''}},'#training-summary':{hidden:true},
   '#admin-training':{hidden:true}
  };
  const prevQ2=ctx.document.querySelector;
  ctx.document.querySelector=sel=>trNodes[sel]||prevQ2(sel);
  calls.length=0;
  ctx.fetch=async(url,opts={})=>{
   calls.push({url,body:opts.body?JSON.parse(opts.body):null});
   if(url==='/api/admin/training')return {ok:true,status:200,json:async()=>({modules:[],jobs:{}})};
   if(url==='/api/admin/training/series/round')return {ok:true,status:200,json:async()=>({module:'series',revision:4,round:'sr-1',total:10,answered:0,question:{id:301,position:1,kind:'width-2',photos:['ps1','ps2'],choices:['compact','all','different','unsure'],private:false}})};
   return {ok:true,status:200,json:async()=>({ok:true,revision:5})};
  };
  await ctx.openTrainingRound('series',false);
  assert.match(trNodes['#training-stage'].innerHTML,/data-series-cover="ps2"/);
  vm.runInContext(`trainingSeriesCover='ps2'`,ctx);
  calls.length=0;
  await ctx.submitTrainingAnswer('compact');
  assert.equal(calls[0].body.answer,'compact');
  assert.equal(calls[0].body.cover,'ps2');
  vm.runInContext(`trainingSeriesCover='ps2'`,ctx);
  calls.length=0;
  await ctx.submitTrainingAnswer('all');
  assert.equal(calls[0].body.answer,'all');
  assert.equal(calls[0].body.cover,undefined);
 });

 test(lang+' admin training N7 renders Other faces sorted by count, honest auto-name bounds, disabled switch until passed, and Set by the system removal',async()=>{
  const {ctx,html}=adminPage(lang);
  assert.match(html,/id="training-other-faces"/);
  assert.match(html,/id="training-autoname"/);
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''}
  });
  const nodes={
   '#admin-training':el(),'#training-cards':el(),'#training-error':el(),'#toast':el(),
   '#training-other-faces':el(),'#other-faces-list':el(),'#other-faces-status':el(),
   '#training-autoname':el(),'#autoname-list':el(),'#autoname-status':el()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  vm.runInContext(`family={sourceLanguage:'en',members:[{id:'anna',name:{en:'Anna'},kind:'person'}]}`,ctx);

  const calls=[];
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
   if(url.startsWith('/api/admin/people/other-faces?')){
    return res(200,{revision:4,total:2,items:[
     {id:'g-small',photos:12,events:3,years:[2025],oftenWith:['anna'],faces:[{face:'f-s1',photo:'p1',date:'2025-05-01'}]},
     {id:'g-big',photos:40,events:9,years:[2023,2026],oftenWith:['anna'],faces:[{face:'f-b1',photo:'p2',date:'2026-01-01'},{face:'f-b2',photo:'p3',date:'2023-08-02',uncertain:true}]}
    ]});
   }
   if(url==='/api/admin/people/auto-name'){
    return res(200,{revision:7,people:[
     {member:'anna',name:'Anna',enabled:false,paused:false,audit:{state:'passed',checked:100,candidates:1000,errors:0,bound:2.8,target:3.0},recent:[{face:'face-sys-1',photo:'p-99',date:'2026-07-01',eventTitle:'Porto',source:'system'}]},
     {member:'ben',name:'Ben',enabled:false,paused:false,audit:{state:'insufficient',checked:15,candidates:400,errors:0,bound:null,target:3.0},recent:[]},
     {member:'mia',name:'Mia',enabled:false,paused:true,audit:{state:'paused',checked:100,candidates:500,errors:1,bound:4.7,target:3.0},recent:[]}
    ]});
   }
   if(url==='/api/admin/people/auto-name/toggle'){
    return res(200,{ok:true,revision:8});
   }
   if(url==='/api/admin/people/auto-name/remove'){
    return res(200,{ok:true,paused:true,revision:8});
   }
   return res(404,{error:'Not found'});
  };

  // 1. Other faces sorts 40-photo group before 12-photo group and defaults New person group to relatives.
  await ctx.loadOtherFaces();
  assert.equal(nodes['#training-other-faces'].hidden,false);
  const ofHtml=nodes['#other-faces-list'].innerHTML;
  assert.ok(ofHtml.indexOf('data-other-group="g-big"') < ofHtml.indexOf('data-other-group="g-small"'),'40-photo group must come first');
  assert.match(ofHtml,/<option value="relatives" selected>/);

  // 2. Auto-name renders honest audit bounds, omits switch for insufficient & paused (shows audit progress only), shows switch for passed, shows Set by the system.
  await ctx.loadAutoName();
  assert.equal(nodes['#training-autoname'].hidden,false);
  const anHtml=nodes['#autoname-list'].innerHTML;
  assert.match(anHtml,/Anna.*100.*1000.*2\.8%.*3\.0%/);
  assert.match(anHtml,/data-autoname-toggle="anna"/);
  assert.doesNotMatch(anHtml,/data-autoname-toggle="ben"/);
  assert.doesNotMatch(anHtml,/data-autoname-toggle="mia"/);
  assert.ok(anHtml.includes(lang==='uk'?'Поставила система':'Set by the system'));

  // 3. Explicit toggle & one-click removal send idempotent retry keys; removal reports pause.
  calls.length=0;
  await ctx.toggleAutoName('anna',true);
  assert.equal(calls[0].url,'/api/admin/people/auto-name/toggle');
  assert.equal(calls[0].body.member,'anna');
  assert.equal(calls[0].body.enabled,true);
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);

  calls.length=0;
  await ctx.removeAutoName('face-sys-1','p-99','anna');
  assert.equal(calls[0].url,'/api/admin/people/auto-name/remove');
  assert.equal(calls[0].body.face,'face-sys-1');
  assert.equal(calls[0].body.member,'anna');
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);
  assert.ok(nodes['#toast'].textContent.includes(lang==='uk'?'призупинено':'paused'));

  // 4. A13 agreement renders clearly as agreement with library labels (never an auto-name audit) and handles per100: null.
  const agrHtml=ctx.facesAgreementBlock({agreement:[
   {member:'anna',checked:50,wrong:1,per100:2.0,policy:'person'},
   {member:'ben',checked:0,wrong:0,per100:null,policy:'starter'}
  ]});
  assert.ok(agrHtml.includes(lang==='uk'?'Збіг із підписами бібліотеки':'Agreement with library labels'));
  assert.ok(agrHtml.includes('2.0'));
  assert.ok(agrHtml.includes(lang==='uk'?'Особисте правило':'Personal rule'));
  assert.ok(agrHtml.includes(lang==='uk'?'ще немає контрольних перевірок':'no holdout checks yet'));
  assert.ok(agrHtml.includes(lang==='uk'?'Початкове правило':'Starter rule'));

  // 5. A14 Other faces supports state=later / state=not_relative with action=return, and Not a relative confirms with actual count.
  let askedDetail='';
  ctx.askAdmin=async(_sec,_title,_btn,detail)=>{askedDetail=detail;return true};
  calls.length=0;
  await ctx.decideOtherFace({dataset:{otherGroup:'g-big',otherPhotos:'40'},querySelectorAll:()=>[],querySelector:()=>null},'not_relative');
  assert.match(askedDetail,/40/);
  assert.equal(calls[0].url,'/api/admin/people/other-faces/decide');
  assert.equal(calls[0].body.action,'not_relative');

  calls.length=0;
  await ctx.loadOtherFaces('later');
  assert.match(calls[0].url,/\/api\/admin\/people\/other-faces\?offset=0&limit=24&state=later$/);
  assert.match(nodes['#other-faces-list'].innerHTML,/data-other-act="return"/);

  calls.length=0;
  await ctx.loadOtherFaces('not_relative');
  assert.match(calls[0].url,/\/api\/admin\/people\/other-faces\?offset=0&limit=24&state=not_relative$/);
  calls.length=0;
  await ctx.decideOtherFace({dataset:{otherGroup:'g-big',otherPhotos:'40'},querySelectorAll:()=>[],querySelector:()=>null},'return');
  assert.equal(calls[0].url,'/api/admin/people/other-faces/decide');
  assert.equal(calls[0].body.id,'g-big');
  assert.equal(calls[0].body.action,'return');
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);

  // 6. A15 auto-name audit, check batch (private kept closed), and Forget this person preview + confirm.
  nodes['#autoname-check']=el();
  const prevFetch=ctx.fetch;
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(s,p)=>({ok:s>=200&&s<300,status:s,json:async()=>p});
   if(url==='/api/admin/people/auto-name/audit')return res(200,{ok:true,revision:10});
   if(url.startsWith('/api/admin/people/auto-name/check')&&method==='GET')return res(200,{
    revision:10,member:'anna',audit:{state:'running',checked:0,planned:100},
    items:[
     {face:501,photo:'p-a1',crop:'/api/admin/people/501/crop',date:'2026-06-01',private:true},
     {face:502,photo:'p-a2',crop:'/api/admin/people/502/crop',date:'2026-06-02',private:false}
    ]
   });
   if(url==='/api/admin/people/auto-name/check'&&method==='POST')return res(200,{ok:true,revision:11});
   if(url.startsWith('/api/admin/people/auto-name/forget')&&method==='GET')return res(200,{
    revision:11,member:'anna',examples:12,prints:34,confirmations:8,automatic:5
   });
   if(url==='/api/admin/people/auto-name/forget'&&method==='POST')return res(200,{ok:true,revision:12});
   return prevFetch(url,opts);
  };
  calls.length=0;
  await ctx.startAutoNameAudit('anna');
  assert.equal(calls[0].body.applyAfter,false);
  calls.length=0;
  await ctx.startAutoNameAudit('anna',true);
  assert.equal(calls[0].body.applyAfter,true);
  assert.equal(calls[0].url,'/api/admin/people/auto-name/audit');
  assert.equal(calls[0].body.member,'anna');
  assert.equal(nodes['#autoname-check'].hidden,false);
  assert.doesNotMatch(nodes['#autoname-check'].innerHTML,/data-check-reveal|data-src=/);
  assert.match(nodes['#autoname-check'].innerHTML,/\ssrc="\/api\/admin\/people\/501\/crop"/);

  vm.runInContext(`autoNameCheckAnswers.set('501','yes');autoNameCheckAnswers.set('502','unsure');`,ctx);
  calls.length=0;
  await ctx.submitAutoNameCheck();
  assert.equal(calls[0].url,'/api/admin/people/auto-name/check');
  assert.deepEqual(calls[0].body.answers,[{face:501,answer:'yes'},{face:502,answer:'unsure'}]);

  let forgetDetail='';
  ctx.askAdmin=async(_s,_t,_b,d)=>{forgetDetail=d;return true};
  calls.length=0;
  await ctx.forgetAutoNamePerson('anna','Anna');
  assert.match(forgetDetail,/12.*34.*8.*5/);
  const postForget=calls.find(c=>c.method==='POST'&&c.url==='/api/admin/people/auto-name/forget');
  assert.ok(postForget);
  assert.equal(postForget.body.member,'anna');
  assert.equal(postForget.body.confirm,true);
  assert.ok(typeof postForget.body.retry==='string'&&postForget.body.retry.length>0);

  // 7. A15 controls>0 shows 'Check system names' even on pause; recovery:{count:N} disables naming controls and confirms POST /recover.
  vm.runInContext(`autoNameState={revision:12,recovery:null,people:[{member:'mia',name:'Mia',enabled:false,paused:true,controls:4,audit:{state:'paused',checked:100,candidates:400,errors:1,bound:0.047,target:0.03},recent:[]}]}`,ctx);
  ctx.drawAutoName();
  assert.ok(nodes['#autoname-list'].innerHTML.includes(lang==='uk'?'Перевірити системні імена (4)':'Check system names (4)'));

  vm.runInContext(`autoNameState={revision:13,recovery:{count:2},people:[{member:'anna',name:'Anna',enabled:false,paused:false,controls:3,audit:{state:'passed',checked:100,candidates:500,errors:0,bound:0.028,target:0.03},recent:[{face:'f1',photo:'p1',date:'2026-06-01',private:false}]}]}`,ctx);
  ctx.drawAutoName();
  const recHtml=nodes['#autoname-list'].innerHTML;
  assert.match(recHtml,/data-autoname-recover="reapply"/);
  assert.match(recHtml,/data-autoname-recover="clear"/);
  assert.match(recHtml,/data-autoname-toggle="anna"[^>]*disabled/);
  assert.match(recHtml,/data-autoname-forget="anna"[^>]*disabled/);
  assert.match(recHtml,/data-autoname-remove disabled/);

  calls.length=0;
  await ctx.toggleAutoName('anna',true);
  assert.equal(calls.length,0,'naming controls must not fire during recovery');

  let recoverDetail='';
  ctx.askAdmin=async(_s,_t,_b,d)=>{recoverDetail=d;return true};
  ctx.fetch=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   const res=(s,p)=>({ok:s>=200&&s<300,status:s,json:async()=>p});
   if(url==='/api/admin/people/auto-name/recover')return res(200,{ok:true,revision:14});
   return prevFetch(url,opts);
  };
  calls.length=0;
  await ctx.recoverAutoName('reapply');
  assert.match(recoverDetail,/2/);
  assert.equal(calls[0].url,'/api/admin/people/auto-name/recover');
  assert.equal(calls[0].body.action,'reapply');
  assert.equal(calls[0].body.confirm,true);
  assert.ok(typeof calls[0].body.retry==='string'&&calls[0].body.retry.length>0);

  // 8. recovery.missing=true shows plain-language backup note without Reapply and keeps recognition controls enabled.
  const missNote=ctx.forgetRecoveryNote({missing:true,at:'2026-08-15'});
  assert.ok(missNote.includes(lang==='uk'?'Запити забути людину':'Requests to forget a person'));
  assert.ok(missNote.includes('2026'));
  vm.runInContext(`autoNameState={revision:14,recovery:{missing:true,at:'2026-08-15'},people:[{member:'anna',name:'Anna',enabled:false,paused:false,controls:0,audit:{state:'passed',checked:100,candidates:500,errors:0,bound:0.028,target:0.03},recent:[]}]}`,ctx);
  ctx.drawAutoName();
  const missHtml=nodes['#autoname-list'].innerHTML;
  assert.ok(missHtml.includes(lang==='uk'?'Запити забути людину':'Requests to forget a person'));
  assert.doesNotMatch(missHtml,/data-autoname-recover="reapply"/);
  assert.doesNotMatch(missHtml,/data-autoname-toggle="anna"[^>]*disabled/);
 });

 test(lang+' admin automatic naming pages system names, shows fresh faces and offers a new check',async()=>{
  const {ctx}=adminPage(lang);
  const el=()=>({hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},replaceChildren(){this.innerHTML='';this.textContent=''}});
  const nodes={'#training-autoname':el(),'#autoname-list':el(),'#autoname-status':el(),'#autoname-check':el(),'#training-error':el(),'#toast':el()};
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
  const face=n=>({face:'700000000000000000'+n,photo:'paper-'+n,date:'2020-05-01',source:'system',private:false,eventTitle:'Kite day'});
  const person=(recent,nextOffset,extra={})=>({member:'sky',name:'Sky',controls:1,total:3,nextOffset,enabled:false,paused:false,
   audit:{state:'insufficient',checked:40,candidates:101,planned:100,errors:1,bound:0.07,target:0.03,remaining:12},recent,...extra});
  const calls=[];
  ctx.fetch=async(url)=>{
   calls.push(url);
   if(url==='/api/admin/people/auto-name')return res(200,{revision:'r1',people:[person([face(1),face(2)],2)]});
   if(url==='/api/admin/people/auto-name?member=sky&offset=2')return res(200,{revision:'r1',people:[person([face(3)],null)]});
   return res(404,{error:'Not found'});
  };
  await ctx.loadAutoName();
  let html=nodes['#autoname-list'].innerHTML;
  assert.match(html,/data-autoname-more="sky" data-offset="2"/);
  assert.ok(html.includes(lang==='uk'?'Облич, ще не використаних у жодній перевірці: 12':'Faces not used in any check yet: 12'),html);
  assert.doesNotMatch(html,/data-autoname-audit="sky"|data-apply-after/,'too few fresh candidates');
  vm.runInContext('autoNameState.people[0].audit.remaining=150',ctx);
  ctx.drawAutoName();
  html=nodes['#autoname-list'].innerHTML;
  assert.match(html,/data-autoname-audit="sky"/);
  assert.match(html,/<input type="checkbox" data-apply-after>/);
  vm.runInContext("Object.assign(autoNameState.people[0].audit,{state:'running',applyAfter:true})",ctx);
  ctx.drawAutoName();
  assert.match(nodes['#autoname-list'].innerHTML,/data-autoname-toggle="sky" data-next="off"/);
  assert.doesNotMatch(nodes['#autoname-list'].innerHTML,/data-apply-after/);
  assert.doesNotMatch(html,/data-autoname-toggle="sky" data-next="on"/);
  await ctx.loadMoreAutoNames('sky',2);
  assert.equal(calls[calls.length-1],'/api/admin/people/auto-name?member=sky&offset=2');
  html=nodes['#autoname-list'].innerHTML;
  assert.equal((html.match(/data-auto-face=/g)||[]).length,3,'the next page is added below the first');
  assert.doesNotMatch(html,/data-autoname-more/,'no more pages after nextOffset null');
  // A page from a newer version of the list starts again from the first page.
  await ctx.loadAutoName();
  const before=ctx.fetch;
  ctx.fetch=async url=>url.includes('offset=')?res(200,{revision:'r2',people:[person([face(3)],null)]}):before(url);
  calls.length=0;
  await ctx.loadMoreAutoNames('sky',2);
  assert.equal((nodes['#autoname-list'].innerHTML.match(/data-auto-face=/g)||[]).length,2,'pages of different versions are never mixed');
  assert.ok(nodes['#toast'].textContent.length>0);
  ctx.fetch=before;
  // A page that arrives after a newer list read is dropped.
  await ctx.loadAutoName();
  let release;const slow=new Promise(r=>{release=r});
  const fast=ctx.fetch;
  ctx.fetch=async url=>url.includes('offset=')?(await slow,res(200,{revision:'r1',people:[person([face(3)],null)]})):fast(url);
  const late=ctx.loadMoreAutoNames('sky',2);
  await ctx.loadAutoName();release();await late;
  assert.equal((nodes['#autoname-list'].innerHTML.match(/data-auto-face=/g)||[]).length,2);
 });

 test(lang+' admin N7 review fixes: logout closes the face screens, nothing is pre-ticked, a person must be chosen, 409 is shown and finished checks are honest',async()=>{
  const {ctx,html}=adminPage(lang);
  const uk=lang==='uk';
  const el=()=>({
   hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},
   replaceChildren(){this.innerHTML='';this.textContent=''}
  });
  const nodes={
   '#admin-training':el(),'#training-cards':el(),'#training-error':el(),'#toast':el(),
   '#training-other-faces':el(),'#other-faces-list':el(),'#other-faces-status':el(),
   '#training-autoname':el(),'#autoname-list':el(),'#autoname-status':el(),'#autoname-check':el()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
  const calls=[];let added=false,conflict='';
  const members=()=>({sourceLanguage:'en',languages:['en','uk'],members:[
   {id:'anna',name:{en:'Anna',uk:'Анна'},kind:'person',group:'family'},
   {id:'rex',name:{en:'Rex',uk:'Рекс'},kind:'pet'},
   ...(added?[{id:'person-0a1b2c',name:{en:'Dana'},group:'relatives'}]:[])
  ]});
  const server=async(url,opts={})=>{
   const method=opts.method||'GET',body=opts.body?JSON.parse(opts.body):null;
   calls.push({method,url,body});
   if(method==='POST'&&conflict)return res(409,{error:conflict});
   if(url==='/api/admin/members')return res(200,members());
   if(url.startsWith('/api/admin/people/other-faces?'))return res(200,{revision:'r1',total:1,items:[
    {id:'g1',photos:1,events:2,years:[2024],oftenWith:['anna'],faces:[
     {face:'701',photo:'p1',date:'2024-04-01',crop:'/api/admin/people/701/crop'},
     {face:'702',photo:'p2',date:'2024-05-01',crop:'/api/admin/people/702/crop',private:true}]}]});
   if(url==='/api/admin/people/other-faces/decide'){if(body.action==='new')added=true;return res(200,{ok:true,member:'person-0a1b2c',confirmed:body.faces.length,remaining:1})}
   if(url==='/api/admin/people/auto-name')return res(200,{revision:'a1',people:[
    {member:'anna',name:'Anna',enabled:false,paused:false,controls:0,audit:{state:'running',checked:40,candidates:400,planned:100,errors:null,bound:null,target:0.03},recent:[]}]});
   if(url.startsWith('/api/admin/people/auto-name/check?'))return res(200,{revision:'a1',member:'anna',audit:{state:'running',checked:40,candidates:400,planned:100,errors:null,bound:null,target:0.03},items:[
    {face:'801',photo:'p8',date:'2026-02-01',crop:'https://elsewhere.example/steal.jpg',private:false}]});
   if(method==='POST'&&url.startsWith('/api/admin/people/auto-name/'))return res(200,{ok:true,paused:false});
   return res(404,{error:'Not found'});
  };
  ctx.fetch=server;

  // 3. Other faces reads the family list when the Members tool was never opened, and starts at a blank choice.
  assert.equal(vm.runInContext('family',ctx),null);
  await ctx.loadOtherFaces('open');
  assert.equal(calls[0].url,'/api/admin/members');
  let list=nodes['#other-faces-list'].innerHTML;
  assert.ok(list.includes(`<option value="" selected>${uk?'Виберіть людину':'Choose a person'}</option>`),list);
  assert.ok(list.includes(`<option value="anna">${uk?'Анна':'Anna'}</option>`),list);
  assert.doesNotMatch(list,/value="rex"/,'pets are never offered');
  assert.match(list,/data-other-act="assign" disabled/);
  const agreement=ctx.facesAgreementBlock({agreement:[{member:'anna',checked:20,wrong:0,per100:0,policy:'person'}]});
  assert.ok(agreement.includes(uk?'Анна':'Anna'),agreement);
  assert.doesNotMatch(agreement,/object Object/);

  // 2. All admin previews open directly, and none is selected by default.
  assert.doesNotMatch(list,/\schecked/);
  assert.doesNotMatch(list,/data-other-face="702" disabled|data-face-reveal/);
  assert.doesNotMatch(list,/data-other-face="701" disabled/);
  assert.match(list,/\ssrc="[^"]*702/);
  const card=(member,boxes)=>({dataset:{otherGroup:'g1',otherPhotos:'1'},
   querySelectorAll:()=>boxes.map(([face,disabled])=>({dataset:{otherFace:face},disabled})),
   querySelector:sel=>sel==='[data-other-member]'?{value:member}:sel==='[data-other-new-name]'?{value:'Dana'}:sel==='[data-other-new-group]'?{value:'relatives'}:null});
  calls.length=0;
  await ctx.decideOtherFace(card('',[['701',false]]),'assign');
  assert.equal(calls.length,0,'no person chosen: nothing is sent');
  await ctx.decideOtherFace(card('anna',[]),'assign');
  assert.equal(calls.length,0,'no face ticked: nothing is sent');
  assert.notEqual(nodes['#training-error'].textContent,'');
  await ctx.decideOtherFace(card('anna',[['701',false],['702',true]]),'assign');
  assert.deepEqual(calls[0].body.faces,['701'],'only ticked faces that could be seen are sent');
  assert.equal(calls[0].body.member,'anna');

  // After New person the family list is read again, so the new person can be chosen at once.
  calls.length=0;
  const local={hidden:true,focus(){this.focused=true}};
  const draft=card('',[]);
  const lookup=draft.querySelector;
  draft.querySelector=sel=>sel==='[data-other-error]'?local:lookup(sel);
  await ctx.decideOtherFace(draft,'new');
  assert.equal(calls.length,0);
  assert.ok(local.textContent&&local.focused&&!local.hidden);
  await ctx.decideOtherFace(card('',[['701',false]]),'new');
  assert.equal(calls[0].url,'/api/admin/people/other-faces/decide');
  assert.ok(calls.some(c=>c.url==='/api/admin/members'),'members are reloaded');
  assert.ok(nodes['#other-faces-list'].innerHTML.includes('<option value="person-0a1b2c">Dana</option>'));

  // Card counts go through esc().
  assert.match(String(ctx.drawOtherFaces),/\$\{esc\(photoWord\(count\)\)\} · \$\{esc\(eventWord\(/);

  // 4. Every N7 write that meets 409 reloads and shows the service's reason.
  const reason='Someone else changed this list';
  for(const [name,run,reload] of [
   ['decide',()=>ctx.decideOtherFace(card('anna',[['701',false]]),'assign'),'/api/admin/people/other-faces?'],
   ['toggle',()=>ctx.toggleAutoName('anna',true),'/api/admin/people/auto-name'],
   ['audit',()=>ctx.startAutoNameAudit('anna'),'/api/admin/people/auto-name'],
   ['remove',()=>ctx.removeAutoName('901','p9','anna'),'/api/admin/people/auto-name']
  ]){
   await ctx.loadAutoName();
   conflict=reason;nodes['#toast'].textContent='';calls.length=0;
   await run();
   conflict='';
   assert.equal(nodes['#toast'].textContent,reason,name);
   assert.ok(calls.some(c=>c.method==='GET'&&c.url.startsWith(reload)),name+' reloads');
  }
  await ctx.loadAutoNameCheck('anna');
  vm.runInContext(`autoNameCheckAnswers.set('801','yes')`,ctx);
  conflict=reason;nodes['#toast'].textContent='';calls.length=0;
  await ctx.submitAutoNameCheck();
  conflict='';
  assert.equal(nodes['#toast'].textContent,reason);
  assert.ok(calls.some(c=>c.method==='GET'&&c.url.startsWith('/api/admin/people/auto-name/check?')),'the batch is read again');

  // 6. The check batch uses the admin crop route for the face, and says plainly what Not sure does.
  await ctx.loadAutoNameCheck('anna');
  const batch=nodes['#autoname-check'].innerHTML;
  assert.doesNotMatch(batch,/elsewhere|data-check-reveal|data-src=/);
  assert.match(batch,/src="\/api\/admin\/people\/801\/crop"/);
  const notSure=uk?'Не знаю':'Not sure';
  assert.ok(batch.includes(`data-check-ans="unsure">${notSure}<`));
  assert.ok(batch.includes(uk?'«Не знаю»':'“Not sure”'),batch);
  assert.ok(batch.includes(uk?'ця перевірка вже не зможе пройти':'this check cannot pass'),batch);
  assert.ok(batch.includes(uk?'Набір для перевірки':'Verification batch'));
  assert.ok(batch.includes(uk?'Зберегти набір':'Save batch'));

  // 5. A finished check shows its numbers, also when it did not pass; "not enough data" only before it finishes.
  const text=audit=>ctx.autoNameAuditText({member:'anna',name:'Anna',audit});
  const failed=text({state:'insufficient',checked:99,candidates:400,planned:100,errors:0,bound:0.05,target:0.03});
  assert.ok(failed.includes('99')&&failed.includes('100')&&failed.includes('400'),failed);
  assert.ok(failed.includes('5.0%')&&failed.includes('3.0%'),failed);
  assert.ok(!failed.includes(uk?'даних ще недостатньо':'not enough data yet'),failed);
  assert.ok(failed.includes(uk?'не пройдена':'did not pass'),failed);
  const few=text({state:'insufficient',checked:0,candidates:15,planned:100,errors:null,bound:null,target:0.03});
  assert.ok(few.includes(uk?'даних ще недостатньо':'not enough data yet')&&few.includes('100')&&few.includes('15'),few);
  assert.doesNotMatch(few,/%/);
  const running=text({state:'running',checked:40,candidates:400,planned:100,errors:null,bound:null,target:0.03});
  assert.ok(running.includes('40')&&running.includes('100'),running);
  assert.doesNotMatch(running,/%/);
  const passed=text({state:'passed',checked:100,candidates:400,planned:100,errors:0,bound:0.028,target:0.03});
  assert.ok(passed.includes('2.8%')&&passed.includes(uk?'Перевірку пройдено':'The check passed'),passed);

  // Plural-free wording: no "1 people", no declined names after "для".
  vm.runInContext(`autoNameState={revision:'a2',recovery:{count:1},people:[{member:'anna',name:'Anna',enabled:false,paused:false,controls:0,audit:{state:'passed',checked:100,candidates:400,planned:100,errors:0,bound:0.028,target:0.03},recent:[]}]}`,ctx);
  ctx.drawAutoName();
  assert.doesNotMatch(nodes['#autoname-status'].textContent+nodes['#autoname-list'].innerHTML,/1 people|1 людей|для Anna/);
  assert.ok(nodes['#autoname-list'].innerHTML.includes(uk?'Увімкнути автоназивання: Anna':'Turn on automatic naming: Anna'));
  ctx.fetch=async(url,opts={})=>url.startsWith('/api/admin/people/auto-name/forget?')?res(200,{revision:'f1',examples:1,prints:1,confirmations:1,automatic:1}):server(url,opts);
  vm.runInContext(`autoNameState.recovery=null`,ctx);
  let forgetText='';ctx.askAdmin=async(_s,title,_b,d)=>{forgetText=title+' '+d;return false};
  await ctx.forgetAutoNamePerson('anna','Anna');
  assert.doesNotMatch(forgetText,/1 прикладів|1 examples|для Anna|Забути Anna/);
  assert.ok(forgetText.includes('Anna'));
  ctx.fetch=server;
  assert.ok(html.includes(uk?'>Очікують<':'>Waiting to be named<'));
  assert.ok(nodes['#other-faces-list'].innerHTML.includes(`placeholder="${uk?'Ім’я':'Name'}"`));

  // 1. Logout closes Other faces, Automatic naming and the check batch, and forgets them.
  assert.match(String(ctx.showLogin),/resetFacesTraining\(\)/);
  await ctx.loadOtherFaces('open');await ctx.loadAutoName();await ctx.loadAutoNameCheck('anna');
  ctx.resetFacesTraining();
  for(const id of ['#training-other-faces','#training-autoname','#autoname-check'])assert.equal(nodes[id].hidden,true,id);
  for(const id of ['#other-faces-list','#autoname-list','#autoname-check'])assert.equal(nodes[id].innerHTML,'',id);
  for(const name of ['otherFacesState','autoNameState','autoNameCheckState'])assert.equal(vm.runInContext(name,ctx),null,name);
  // Late replies after logout are dropped: loads and writes.
  const hold=()=>{let release;ctx.fetch=(url,opts)=>new Promise(r=>{release=()=>r(server(url,opts))});return ()=>release()};
  for(const start of [()=>ctx.loadOtherFaces('later'),()=>ctx.loadAutoName(),()=>ctx.loadAutoNameCheck('anna')]){
   const release=hold();const late=start();ctx.resetFacesTraining();release();await late;
  }
  for(const id of ['#other-faces-list','#autoname-list','#autoname-check'])assert.equal(nodes[id].innerHTML,'',id);
  for(const name of ['otherFacesState','autoNameState','autoNameCheckState'])assert.equal(vm.runInContext(name,ctx),null,name);
  vm.runInContext(`autoNameState={revision:'a1',people:[]}`,ctx);
  nodes['#toast'].textContent='';calls.length=0;
  {const release=hold();const late=ctx.toggleAutoName('anna',false);ctx.resetFacesTraining();release();await late}
  assert.equal(nodes['#toast'].textContent,'','a write reply after logout shows nothing');
  assert.equal(calls.filter(c=>c.method==='GET').length,0,'and reads nothing again');
  // A slower reply for an older tab does not replace a newer one.
  ctx.fetch=server;await ctx.loadOtherFaces('open');
  {const release=hold();const old=ctx.loadOtherFaces('later');ctx.fetch=server;await ctx.loadOtherFaces('open');release();await old}
  assert.equal(vm.runInContext('otherFacesTab',ctx),'open');
 });

 // Event covers (N8). Fixtures follow the service: GET /api/admin/training modules are keyed by `module`, `rounds` is a count,
 // and a covers question offers first/second/third/current/unsure for photo identifiers.
 function coversPage(lang){
  const {ctx,html}=adminPage(lang);
  const makeNode=()=>({
   hidden:true,inert:false,innerHTML:'',textContent:'',disabled:false,dataset:{},children:[],
   classList:{add(){},remove(){}},
   replaceChildren(...kids){this.children=[...kids];this.innerHTML='';this.textContent=''},
   append(...kids){this.children.push(...kids)},
   querySelector(sel){return sel==='[data-cover-reveal]'&&this.innerHTML.includes('data-cover-reveal')?{}:null},
   querySelectorAll(){return []}
  });
  const nodes={};
  for(const id of ['admin-covers','cover-lead','cover-progress','cover-conflict','cover-candidates','cover-runs','cover-next','cover-undo',
   'cover-runs-btn','cover-training-link','training-cards','training-round','training-stage','training-choices','training-conflict',
   'training-round-title','training-round-progress','training-round-back','training-error','toast'])nodes['#'+id]=makeNode();
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.document.createElement=tag=>({tagName:tag.toUpperCase(),className:'',type:'',textContent:'',innerHTML:'',href:'',target:'',rel:'',alt:'',src:'',disabled:false,dataset:{},children:[],append(...k){this.children.push(...k)},onclick:null});
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  vm.runInContext(`workspace.hidden=false`,ctx);
  const legacyLead=html.match(/id="cover-lead">([^<]+)</)[1];
  return {ctx,html,nodes,legacyLead};
 }
 const res=(status,payload)=>({ok:status>=200&&status<300,status,json:async()=>payload});
 const coversModule=extra=>({module:'covers',revision:5,version:2,rounds:2,answers:3,pending:4,state:'review',running:false,
  audit:{state:'none',checked:0,candidates:0,errors:0,bound:null,target:null},...extra});
 const coverRound=(question,extra={})=>({module:'covers',revision:5,round:3,total:5,answered:question?question.position-1:0,question,...extra});
 const coverQuestion=(id,position,extra={})=>({id,position,kind:'border',photos:['ph-lake','ph-pier','ph-boat'],
  choices:['first','second','third','current','unsure'],private:false,...extra});
 const legacyCard={offset:0,answered:1,more:false,undo:null,revision:3,card:{event:'ev-1',title:'Picnic',date:'2025-06-01',photos:[{id:'ph-lake',url:'/ph-lake.jpg'},{id:'ph-pier',url:'/ph-pier.jpg'}]}};

 test(lang+' admin event covers use Training rounds only when the covers module offers questions',async()=>{
  const {ctx,html,nodes,legacyLead}=coversPage(lang);
  assert.match(html,/id="cover-runs"/);
  assert.match(html,/id="cover-runs-btn"/);
  const calls=[];let summary,roundStatus=200;
  ctx.fetch=async(url,opts={})=>{
   calls.push({method:opts.method||'GET',url});
   if(url==='/api/admin/training')return summary?res(200,summary):res(404,{error:'Not found'});
   if(url==='/api/admin/training/covers/round')return roundStatus===200?res(200,coverRound(null,{canBack:false,lastQuestion:null})):res(roundStatus,{error:'Not found'});
   if(url.startsWith('/api/admin/event-covers'))return res(200,legacyCard);
   return res(404,{error:'Not found'});
  };
  // Today's service lists covers (rounds is a count) and answers the round with 200 and round:null: the event-covers screen stays.
  summary={modules:[coversModule()],jobs:{}};
  await ctx.loadCovers();
  assert.ok(calls.some(c=>c.url.startsWith('/api/admin/event-covers')));
  assert.ok(!calls.some(c=>c.url==='/api/admin/training/covers/round'),'no cover round is read without the capability');
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  assert.equal(nodes['#cover-lead'].textContent,legacyLead);
  assert.equal(nodes['#cover-runs-btn'].hidden,true);
  // rounds:true is not the capability either.
  calls.length=0;summary={modules:[coversModule({rounds:true})],jobs:{}};
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  // questions:true on covers: Training rounds, read with GETs only.
  calls.length=0;summary={modules:[coversModule({questions:true})],jobs:{}};
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'training');
  assert.ok(calls.every(c=>c.method==='GET'));
  assert.ok(!calls.some(c=>c.url.startsWith('/api/admin/event-covers')));
  assert.notEqual(nodes['#cover-lead'].textContent,legacyLead);
  assert.equal(nodes['#cover-runs-btn'].hidden,false);
  // The round answering 404 still falls back, and the lead text is the event-covers one again.
  calls.length=0;roundStatus=404;
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  assert.ok(calls.some(c=>c.url.startsWith('/api/admin/event-covers')));
  assert.equal(nodes['#cover-lead'].textContent,legacyLead);
  assert.equal(nodes['#cover-runs-btn'].hidden,true);
  assert.equal(nodes['#cover-training-link'].hidden,true);
  // An older service without Training at all.
  calls.length=0;summary=null;
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  assert.ok(calls.some(c=>c.url.startsWith('/api/admin/event-covers')));
 });

 test(lang+' admin event covers ask again while scoring, only on Event covers, and show the current cover once',async()=>{
  const {ctx,nodes}=coversPage(lang);
  const calls=[];let running=true,round=coverRound(null);
  ctx.fetch=async(url,opts={})=>{
   calls.push({method:opts.method||'GET',url});
   if(url==='/api/admin/training')return res(200,{modules:[coversModule({questions:true,running})],jobs:{}});
   if(url==='/api/admin/training/covers/round')return res(200,round);
   return res(404,{error:'Not found'});
  };
  let timers=[];
  ctx.setTimeout=(fn,ms)=>{timers.push({fn,ms});return timers.length};
  ctx.clearTimeout=id=>{if(id&&timers[id-1])timers[id-1].fn=null};
  const fire=async()=>{const due=timers.filter(x=>x.fn);timers=[];for(const x of due)await x.fn()};
  vm.runInContext(`activeTool='covers'`,ctx);
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'training');
  assert.ok(nodes['#cover-progress'].textContent.includes(lang==='uk'?'':'Scoring in the background'),nodes['#cover-progress'].textContent);
  assert.equal(timers.filter(x=>x.fn).length,1,'one poll is scheduled while scoring');
  // Questions arrived while the module still says running: the question is shown, polling stops.
  round=coverRound(coverQuestion(70,1,{current:'ph-lake'}));
  calls.length=0;await fire();
  assert.ok(calls.some(c=>c.url==='/api/admin/training/covers/round'));
  const html=nodes['#cover-candidates'].innerHTML;
  assert.match(html,/data-cover-answer="current"/);
  assert.doesNotMatch(html,/data-cover-answer="first"/,'the current cover is not offered twice');
  assert.match(html,/is-current[\s\S]*ph-lake\/preview/);
  assert.equal(timers.filter(x=>x.fn).length,0);
  // Back to scoring, then the admin leaves Event covers: the poll asks nothing.
  round=coverRound(null);
  await ctx.loadCovers();
  assert.equal(timers.filter(x=>x.fn).length,1);
  vm.runInContext(`activeTool='training';navigation++`,ctx);
  calls.length=0;await fire();
  assert.equal(calls.length,0,'no request after leaving Event covers');
  // Sign-out stops a pending poll.
  vm.runInContext(`activeTool='covers'`,ctx);
  await ctx.loadCovers();
  ctx.resetCoversTraining();
  assert.equal(timers.filter(x=>x.fn).length,0);
 });

 test(lang+' admin event cover cards use the service choice codes, keys, retry slots and Back target',async()=>{
  const {ctx,nodes}=coversPage(lang);
  const calls=[];let round=coverRound(coverQuestion(42,2),{canBack:true,lastQuestion:41}),answerReply=null,moduleExtra={};
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;
   calls.push({method:opts.method||'GET',url,body});
   if(url==='/api/admin/training')return res(200,{modules:[coversModule({questions:true,...moduleExtra})],jobs:{}});
   if(url==='/api/admin/training/covers/round')return res(200,round);
   if(url==='/api/admin/training/covers/answer'||url==='/api/admin/training/covers/back'||url==='/api/admin/training/covers/more'){
    if(answerReply){const r=answerReply;answerReply=null;return r()}
    return res(200,{ok:true,revision:6});
   }
   return res(404,{error:'Not found'});
  };
  await ctx.loadCovers();
  const box=nodes['#cover-candidates'].innerHTML;
  // One card per offered code, in the service's order, numbered like its key, labelled from its own code.
  const cards=[...box.matchAll(/data-cover-answer="([^"]+)" data-hotkey="(\d)"><span class="hotkey-hint" aria-hidden="true">(\d)<\/span>([^<]+)</g)].map(m=>m.slice(1));
  const L=lang==='uk'?['Вибрати обкладинку 1','Вибрати обкладинку 2','Вибрати обкладинку 3','Залишити поточну']:['Use cover 1','Use cover 2','Use cover 3','Keep current cover'];
  assert.deepEqual(cards,[['first','1','1',L[0]],['second','2','2',L[1]],['third','3','3',L[2]],['current','4','4',L[3]]]);
  const reduced=ctx.coverOptions({photos:['a','b','c'],current:'a',choices:['first','second','third','current']});
  assert.deepEqual(Array.from(reduced,o=>[o.code,o.number,o.label]),[['second',1,L[0]],['third',2,L[1]],['current',3,L[3]]]);
  assert.match(box,/src="\/api\/admin\/training\/photo\/ph-pier\/preview"/);
  assert.match(box,/data-cover-answer="unsure">/);
  const sent=[...box.matchAll(/data-cover-answer="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(sent,['first','second','third','current','unsure']);
  // Saved choices use the plural rules.
  assert.ok(nodes['#cover-progress'].textContent.startsWith(lang==='uk'?'3 збережені вибори':'3 saved choices'));
  // A code the question does not offer is never sent.
  calls.length=0;
  await ctx.answerCoversTraining('ph-pier');
  await ctx.answerCoversTraining('keep_current');
  assert.equal(calls.length,0);
  // A network error keeps the key for the same answer; a different answer gets a new key.
  answerReply=()=>{throw TypeError('Failed to fetch')};
  await ctx.answerCoversTraining('second');
  const k1=calls[0].body.retry;
  assert.equal(calls[0].body.answer,'second');assert.equal(calls[0].body.question,42);
  answerReply=()=>{throw TypeError('Failed to fetch')};
  await ctx.answerCoversTraining('second');
  assert.equal(calls[1].body.retry,k1);
  calls.length=0;
  await ctx.answerCoversTraining('current');
  assert.equal(calls[0].body.answer,'current');
  assert.notEqual(calls[0].body.retry,k1);
  assert.ok(vm.runInContext(`trainingRetryKeys.has('covers:answer:42:second')`,ctx));
  // Back sends the service's lastQuestion, never the open question, under its own slot.
  calls.length=0;answerReply=()=>{throw TypeError('Failed to fetch')};
  await ctx.backCoversTraining();
  assert.equal(calls[0].url,'/api/admin/training/covers/back');
  assert.equal(calls[0].body.question,41);
  assert.ok(vm.runInContext(`trainingRetryKeys.has('covers:back:41')`,ctx));
  // canBack false: no Back button and nothing is sent.
  round=coverRound(coverQuestion(42,2),{canBack:false,lastQuestion:null});
  await ctx.loadCovers();
  assert.doesNotMatch(nodes['#cover-candidates'].innerHTML,/data-cover-back/);
  calls.length=0;
  await ctx.backCoversTraining();
  assert.equal(calls.length,0);
  // Without canBack, the admin's own last answered question is the target.
  round=coverRound(coverQuestion(42,1));
  await ctx.loadCovers();
  assert.doesNotMatch(nodes['#cover-candidates'].innerHTML,/data-cover-back/);
  round=coverRound(coverQuestion(43,2));
  await ctx.answerCoversTraining('first');
  assert.match(nodes['#cover-candidates'].innerHTML,/data-cover-back/);
  calls.length=0;
  await ctx.backCoversTraining();
  assert.equal(calls[0].body.question,42);
  // Another administrator answered first: the note names the choice by its label.
  round=coverRound(coverQuestion(43,2),{canBack:false,lastQuestion:null});
  await ctx.loadCovers();
  answerReply=()=>res(409,{answeredBy:'Sam',answer:'second',revision:5});
  await ctx.answerCoversTraining('third');
  assert.equal(nodes['#cover-conflict'].hidden,false);
  assert.match(nodes['#cover-conflict'].textContent,/Sam/);
  assert.ok(nodes['#cover-conflict'].textContent.includes(L[1]));
  // Another round: its retry slot carries the revision.
  round=coverRound(null,{canBack:false,lastQuestion:null});
  await ctx.loadCovers();
  calls.length=0;answerReply=()=>{throw TypeError('Failed to fetch')};
  await ctx.startCoversTrainingMore();
  assert.equal(calls[0].url,'/api/admin/training/covers/more');
  assert.ok(vm.runInContext(`trainingRetryKeys.has('covers:more:5')`,ctx));
  // One saved choice reads in the singular.
  moduleExtra={answers:1};
  await ctx.loadCovers();
  assert.ok(nodes['#cover-progress'].textContent.startsWith(lang==='uk'?'1 збережений вибір':'1 saved choice ·'));
  // The Training page numbers the cover cards like its keys and labels them the same way.
  vm.runInContext(`trainingRound=${JSON.stringify(coverRound(coverQuestion(44,3)))}`,ctx);
  ctx.drawTrainingRound();
  const bar=[...nodes['#training-choices'].innerHTML.matchAll(/data-training-answer="([^"]+)" data-hotkey="(\d)"/g)].map(m=>m[1]+m[2]);
  assert.deepEqual(bar,['first1','second2','third3','current4','unsure5']);
  const stage=[...nodes['#training-stage'].innerHTML.matchAll(/aria-hidden="true">(\d)<\/span>([^<]+)</g)].map(m=>m[1]+' '+m[2]);
  assert.deepEqual(stage,L.map((l,i)=>`${i+1} ${l}`));
 });

 test(lang+' admin event covers show private photos directly, pause honestly and forget everything at logout',async()=>{
  const {ctx,nodes,legacyLead}=coversPage(lang);
  const calls=[];let round=coverRound(coverQuestion(51,1,{private:true})),hold=null;
  ctx.fetch=async(url,opts={})=>{
   calls.push({method:opts.method||'GET',url,body:opts.body?JSON.parse(opts.body):null});
   if(hold){const h=hold;hold=null;return h}
   if(url==='/api/admin/training')return res(200,{modules:[coversModule({questions:true})],jobs:{}});
   if(url==='/api/admin/training/covers/round')return res(200,round);
   if(url==='/api/admin/training/covers/runs')return res(200,{revision:6,versions:[1,2],runs:[{id:7,version:2,state:'done',report:{changed:12,unchanged:40}}]});
   if(url.startsWith('/api/admin/training/covers/'))return res(200,{ok:true,revision:6});
   return res(404,{error:'Not found'});
  };
  await ctx.loadCovers();
  // A private question is shown directly: img src, no Show button, and every answer can be sent at once.
  const box=nodes['#cover-candidates'].innerHTML;
  assert.match(box,/<img class="training-photo" src="\/api\/admin\/training\/photo\/ph-lake\/preview"/);
  assert.doesNotMatch(box,/data-cover-reveal|data-src=|private-reveal|is-closed/);
  assert.match(box,/data-cover-answer="first" data-hotkey="1">/);
  assert.doesNotMatch(box,/data-cover-answer="[^"]*"[^>]*disabled/);
  calls.length=0;
  await ctx.answerCoversTraining('first');
  assert.equal(calls[0].url,'/api/admin/training/covers/answer');
  assert.equal(calls[0].body.answer,'first');
  calls.length=0;
  await ctx.answerCoversTraining('unsure');
  assert.equal(calls[0].body.answer,'unsure');
  // Later and Finish for today pause the round without claiming it is empty.
  round=coverRound(coverQuestion(52,2));
  await ctx.loadCovers();
  vm.runInContext(`coverTrainingPaused=true;drawCoversTraining()`,ctx);
  const paused=nodes['#cover-progress'].textContent;
  assert.ok(!paused.includes(lang==='uk'?'немає відкритих запитань':'No open questions'),paused);
  assert.ok(paused.includes(lang==='uk'?'Раунд призупинено':'Round paused'),paused);
  assert.match(nodes['#cover-candidates'].innerHTML,/data-cover-resume/);
  calls.length=0;
  await ctx.answerCoversTraining('first');
  assert.equal(calls.length,0,'a paused round sends nothing');
  vm.runInContext(`coverTrainingPaused=false`,ctx);
  // Run history: Covers changed, and Undo asks under the Covers header.
  await ctx.openTrainingRuns('covers','#cover-runs');
  assert.ok(nodes['#cover-runs'].innerHTML.includes(lang==='uk'?'Змінено обкладинок: 12':'Covers changed: 12'));
  const asked=[];ctx.askAdmin=async tool=>{asked.push(tool);return false};
  const target=sel=>sel==='[data-training-undo]'?{dataset:{module:'covers',trainingUndo:'7',rev:'6'}}:null;
  await ctx.handleTrainingRunsClick({target:{closest:target}},'#cover-runs');
  assert.deepEqual(asked,['covers']);
  // Logout: showLogin resets the covers round (checked in the source); the reset itself is checked here.
  assert.match(String(ctx.showLogin),/resetCoversTraining\(\)/);
  nodes['#cover-conflict'].textContent='Already answered by Sam';nodes['#cover-conflict'].hidden=false;
  vm.runInContext(`coverTrainingBusy=true;coverLastQuestions.push(52)`,ctx);
  ctx.resetCoversTraining();
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  assert.equal(vm.runInContext('coverTrainingRound',ctx),null);
  assert.equal(vm.runInContext('coverTrainingMod',ctx),null);
  assert.equal(vm.runInContext('coverTrainingBusy',ctx),false);
  assert.equal(vm.runInContext('coverLastQuestions.length',ctx),0);
  assert.equal(nodes['#cover-lead'].textContent,legacyLead);
  assert.equal(nodes['#cover-runs-btn'].hidden,true);
  assert.equal(nodes['#cover-training-link'].hidden,true);
  assert.equal(nodes['#cover-runs'].hidden,true);
  assert.equal(nodes['#cover-runs'].innerHTML,'');
  assert.equal(nodes['#cover-conflict'].textContent,'');
  // Late replies after a navigation change are dropped: a round read and an answer.
  let release;hold=new Promise(r=>{release=()=>r(res(200,{modules:[coversModule({questions:true})],jobs:{}}))});
  const late=ctx.loadCovers();
  vm.runInContext(`navigation++`,ctx);ctx.resetCoversTraining();release();await late;
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  assert.equal(vm.runInContext('coverTrainingRound',ctx),null);
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'training');
  hold=new Promise(r=>{release=()=>r(res(200,{ok:true,revision:6}))});
  const lateAnswer=ctx.answerCoversTraining('first');
  vm.runInContext(`navigation++`,ctx);ctx.resetCoversTraining();
  calls.length=0;release();await lateAnswer;
  assert.equal(calls.length,0,'no reload after a late answer');
  assert.equal(vm.runInContext('coverLastQuestions.length',ctx),0);
  assert.equal(vm.runInContext('coverMode',ctx),'legacy');
  // Leaving the screen while an answer is in flight never leaves the round locked.
  await ctx.loadCovers();
  assert.equal(vm.runInContext('coverMode',ctx),'training');
  hold=new Promise(r=>{release=()=>r(res(200,{ok:true,revision:6}))});
  const leftAnswer=ctx.answerCoversTraining('first');
  vm.runInContext(`navigation++`,ctx);
  release();await leftAnswer;
  assert.equal(vm.runInContext('coverTrainingBusy',ctx),false,'the in-flight flag is released after a tool switch');
  hold=null;
  await ctx.loadCovers();
  calls.length=0;
  await ctx.answerCoversTraining('first');
  assert.ok(calls.some(c=>c.url==='/api/admin/training/covers/answer'),'a new answer is sent after coming back');
 });

 test(lang+' admin stacks undo explains restored earlier stacks with skipped groups and filter cards show too few photos below audit.minimum',async()=>{
  const uk=lang==='uk';
  const {ctx}=adminPage(lang);
  const el=()=>({hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},replaceChildren(){this.innerHTML='';this.textContent=''}});
  const nodes={
   '#training-cards':el(),'#training-lead':el(),'#toast':el()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};

  // (a) Stacks undo confirmation says earlier stacks come back (fails on old "will show separately again" copy)
  // and toast surfaces restored earlier stacks and skipped group reasons.
  let dialogDetail='';
  ctx.askAdmin=async(_s,_title,_btn,detail)=>{dialogDetail=detail;return true};
  ctx.loadStacks=async()=>{};
  ctx.fetch=async(url)=>url==='/api/admin/stacks/undo'
   ?res(200,{ok:true,removed:4,restored:2,skipped:[
    {type:'partition',id:'g1',reason:'laterEdit'},
    {type:'partition',id:'g2',reason:'laterUndo'},
    {type:'partition',id:'g3',reason:'changed'}
   ]})
   :res(404,{error:'Not found'});
  vm.runInContext(`stacks={last:{batch:'scene-0123456789abcdef01234567',stacks:4}};`,ctx);
  await ctx.undoLastStacksRun();
  assert.ok(dialogDetail.includes(uk?'Раніші стоси повернуться':'Earlier stacks come back'),dialogDetail);
  assert.ok(!dialogDetail.includes(uk?'Усі фото з цих стосів':'Every photo in these stacks'),dialogDetail);
  const toastText=nodes['#toast'].textContent;
  assert.ok(toastText.includes(uk?'Розкрито стосів: 4':'Stacks opened: 4'),toastText);
  assert.ok(toastText.includes(uk?'Відновлено раніших стосів: 2':'Earlier stacks restored: 2'),toastText);
  assert.ok(toastText.includes(uk?'Залишено як є: 3':'Left as they are: 3'),toastText);
  assert.ok(toastText.includes(uk?'пізніше змінила людина: 1':'changed later by a person: 1'),toastText);
  assert.ok(toastText.includes(uk?'вже повернуто під час скасування новішого прогону: 1':'already changed back when a newer run was undone: 1'),toastText);
  assert.ok(toastText.includes(uk?'змінено після цього прогону: 1':'changed since this run: 1'),toastText);

  // (b) Filter-holds card below audit.minimum says "Too few photos to check yet" (never pass/fail) and hides Start verification.
  const tooFewPhrase=uk?'Замало фото для перевірки':'Too few photos to check yet';
  const noneFew=ctx.trainingAuditLine({state:'none',candidates:12,planned:0,minimum:60});
  assert.ok(noneFew.includes(tooFewPhrase)&&noneFew.includes('12')&&noneFew.includes('60'),noneFew);
  assert.equal(ctx.canStartTrainingAudit({state:'none',candidates:12,planned:0,minimum:60}),false);
  assert.equal(ctx.canStartTrainingAudit({state:'none',candidates:60,planned:0,minimum:60}),true);

  const insuffFew=ctx.trainingAuditLine({state:'insufficient',checked:15,planned:15,candidates:15,errors:0,bound:0.18,target:0.05,minimum:60});
  assert.ok(insuffFew.includes(tooFewPhrase)&&insuffFew.includes('15')&&insuffFew.includes('60'),insuffFew);
  assert.doesNotMatch(insuffFew,/%/);
  const insuffFewErr=ctx.trainingAuditLine({state:'insufficient',checked:15,planned:15,candidates:15,errors:2,bound:0.30,target:0.05,minimum:60});
  assert.ok(insuffFewErr.includes(tooFewPhrase)&&insuffFewErr.includes(uk?'помилок: 2':'errors: 2'),insuffFewErr);

  const pausedFew=ctx.trainingAuditLine({state:'paused',errors:0,planned:0,candidates:20,minimum:60});
  assert.ok(pausedFew.includes(tooFewPhrase)&&pausedFew.includes('20')&&pausedFew.includes('60'),pausedFew);

  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:2,version:1,rounds:1,answers:10,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'none',checked:0,planned:0,candidates:12,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'nudity',revision:2,version:1,rounds:1,answers:10,pending:0,state:'idle',hiddenCount:0,running:false,
    audit:{state:'none',checked:0,planned:0,candidates:60,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'faces',revision:1,version:0,rounds:0,answers:0,pending:0,state:'idle',running:false,readerConfigured:false,
    audit:{state:'none',checked:0,planned:0,candidates:0}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  const cardsHtml=nodes['#training-cards'].innerHTML;
  assert.ok(cardsHtml.includes(tooFewPhrase),cardsHtml);
  assert.doesNotMatch(cardsHtml,/data-training-act="audit" data-module="documents"/);
  assert.match(cardsHtml,/data-training-act="audit" data-module="nudity"/);
  const noReaderPhrase=uk?'Зчитувач облич не налаштовано.':'No face reader set up.';
  assert.ok(cardsHtml.includes(noReaderPhrase),cardsHtml);
  // Note only appears when readerConfigured === false (never when true or absent).
  vm.runInContext(`trainingState={modules:[
   {module:'faces',revision:1,version:0,rounds:0,answers:0,pending:0,state:'idle',running:false,readerConfigured:true,
    audit:{state:'none',checked:0,planned:0,candidates:0}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  assert.ok(!nodes['#training-cards'].innerHTML.includes(noReaderPhrase));
  vm.runInContext(`trainingState={modules:[
   {module:'faces',revision:1,version:0,rounds:0,answers:0,pending:0,state:'idle',running:false,
    audit:{state:'none',checked:0,planned:0,candidates:0}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  assert.ok(!nodes['#training-cards'].innerHTML.includes(noReaderPhrase));

  // (c) Other faces omits faces on all non-naming actions (later, not_relative, return) even when boxes are ticked.
  const otherCalls=[];
  nodes['#training-error']=el();
  ctx.fetch=async(url,opts={})=>{
   otherCalls.push({url,body:opts.body?JSON.parse(opts.body):null});
   if(url==='/api/admin/people/other-faces/decide')return res(200,{ok:true});
   return res(200,{revision:'rev-1',total:0,offset:0,items:[]});
  };
  const tickedCard={dataset:{otherGroup:'g-1',otherPhotos:'4'},
   querySelectorAll:()=>[{dataset:{otherFace:'101'},disabled:false}],
   querySelector:sel=>sel==='[data-other-member]'?{value:'anna'}:null};
  for(const act of ['later','not_relative','return']){
   otherCalls.length=0;
   await ctx.decideOtherFace(tickedCard,act);
   assert.equal(otherCalls[0].url,'/api/admin/people/other-faces/decide');
   assert.equal(otherCalls[0].body.action,act);
   assert.equal('faces' in otherCalls[0].body,false,act);
  }
  otherCalls.length=0;
  await ctx.decideOtherFace(tickedCard,'assign');
  assert.deepEqual(otherCalls[0].body.faces,['101']);
 });

 test(lang+' filter auto-hide opt-in switch',async()=>{
  const uk=lang==='uk';
  const calls=[];
  const {ctx}=adminPage(lang);
  const el=()=>({hidden:true,innerHTML:'',textContent:'',disabled:false,classList:{add(){},remove(){}},replaceChildren(){this.innerHTML='';this.textContent=''}});
  const nodes={
   '#training-cards':el(),'#training-lead':el(),'#training-error':el(),'#training-retry':el(),
   '#admin-training':el(),'#training-summary':el(),'#training-summary-lead':el(),'#training-summary-detail':el(),
   '#training-summary-review':el(),'#training-summary-retry':el(),'#training-jobs-retry':el(),'#toast':el()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>{};
  ctx.fetch=async(url,opts)=>{
   const body=opts&&opts.body?JSON.parse(opts.body):undefined;
   calls.push({url,body});
   if(url==='/api/admin/training/documents/toggle'){
    if(body.revision===99)return res(409,{error:'Stale revision'});
    if(body.revision===88)throw new Error('offline');
    return res(200,{ok:true,revision:body.revision+1,enabled:body.enabled,run:body.enabled?9:null});
   }
   if(url==='/api/admin/training/nudity/toggle'){
    return res(200,{ok:true,revision:body.revision+1,enabled:body.enabled,run:null});
   }
   if(url==='/api/admin/training'){
    return res(200,{modules:[
     {module:'documents',revision:6,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:1,ocr:true,running:false,
      audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:true}}
    ],jobs:{}});
   }
   return res(404,{error:'Not found'});
  };

  // 1. Passed filter with audit.enabled === false stays Suggestions only and shows Turn on auto-hide.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:5,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:false}},
   {module:'nudity',revision:7,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:2,enabled:true,running:false,
    audit:{state:'none',checked:0,planned:0,candidates:60,minimum:60,errors:0,bound:null,target:0.05,enabled:false}},
   {module:'series',revision:3,version:1,rounds:1,answers:5,pending:0,state:'idle',running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,errors:0,bound:0.02,target:0.05,enabled:false}},
   {module:'covers',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,errors:0,bound:0.02,target:0.05,enabled:false}}
  ],jobs:{}};drawTrainingCards();`,ctx);

  let html=nodes['#training-cards'].innerHTML;
  assert.ok(!html.includes(uk?'Автоприховування активне':'Auto-hide active'),html);
  assert.ok(html.includes(uk?'Лише підказки':'Suggestions only'),html);
  assert.ok(html.includes(uk?'автоприховування залишається вимкненим':'auto-hide stays off until you turn it on'),html);
  assert.ok(!nodes['#training-lead'].textContent.includes(uk?'автоматичний прогін':'Every automatic pass'));
  assert.match(html,/data-training-act="toggle-auto" data-module="documents" data-next="on"/);
  assert.ok(html.includes(uk?'Увімкнути автоприховування':'Turn on auto-hide'),html);
  // Switch is never offered for unpassed filters or non-filter modules.
  assert.doesNotMatch(html,/data-training-act="toggle-auto" data-module="nudity"/);
  assert.doesNotMatch(html,/data-training-act="toggle-auto" data-module="series"/);
  assert.doesNotMatch(html,/data-training-act="toggle-auto" data-module="covers"/);

  // 2. Passed filter without boolean audit.enabled offers no switch (backward compatible).
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:5,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  assert.doesNotMatch(nodes['#training-cards'].innerHTML,/data-training-act="toggle-auto"/);

  // 3. Turning on sends {enabled:true, revision, retry}, refreshes training, and shows active state + Turn off button.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:5,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:false}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  calls.length=0;nodes['#toast'].textContent='';
  await ctx.toggleFilterAutoHide('documents',true);
  assert.equal(calls[0].url,'/api/admin/training/documents/toggle');
  assert.equal(calls[0].body.enabled,true);
  assert.equal(calls[0].body.revision,5);
  assert.equal(typeof calls[0].body.retry,'string');
  assert.ok(calls[0].body.retry.length>4);
  assert.equal(calls[1].url,'/api/admin/training');
  assert.ok(nodes['#toast'].textContent.includes(uk?'Запущено фоновий прогін':'Background pass started'),nodes['#toast'].textContent);
  html=nodes['#training-cards'].innerHTML;
  assert.ok(html.includes(uk?'Автоприховування активне':'Auto-hide active'),html);
  assert.match(html,/data-training-act="toggle-auto" data-module="documents" data-next="off"/);
  assert.ok(html.includes(uk?'Вимкнути автоприховування':'Turn off auto-hide'),html);

  // 4. Turning off on nudity sends {enabled:false, revision, retry}, refreshes, and explains existing holds stay.
  vm.runInContext(`trainingState={modules:[
   {module:'nudity',revision:7,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:2,enabled:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:true}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  calls.length=0;nodes['#toast'].textContent='';
  await ctx.toggleFilterAutoHide('nudity',false);
  assert.equal(calls[0].url,'/api/admin/training/nudity/toggle');
  assert.equal(calls[0].body.enabled,false);
  assert.equal(calls[0].body.revision,7);
  assert.equal(calls[1].url,'/api/admin/training');
  assert.ok(nodes['#toast'].textContent.includes(uk?'Приховано фільтром':'Hidden by filter'),nodes['#toast'].textContent);

  // 5. 409 Conflict refreshes training and shows conflict toast.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:99,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:false}}
  ],jobs:{}};`,ctx);
  calls.length=0;nodes['#toast'].textContent='';
  await ctx.toggleFilterAutoHide('documents',true);
  assert.equal(calls[0].url,'/api/admin/training/documents/toggle');
  assert.equal(calls[1].url,'/api/admin/training');
  assert.ok(nodes['#toast'].textContent.includes('Stale revision'),nodes['#toast'].textContent);

  // 6. Network failure preserves the idempotent retry key on repeat click.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:88,version:2,rounds:2,answers:12,pending:0,state:'idle',hiddenCount:0,ocr:true,running:false,
    audit:{state:'passed',checked:60,planned:60,candidates:60,minimum:60,errors:0,bound:0.049,target:0.05,enabled:false}}
  ],jobs:{}};`,ctx);
  calls.length=0;
  await ctx.toggleFilterAutoHide('documents',true);
  await ctx.toggleFilterAutoHide('documents',true);
  assert.equal(calls.length,2);
  assert.equal(calls[0].body.retry,calls[1].body.retry);
 });

 test(lang+' N-M readiness and training show real reader states (done/off/needs/unknown) and startingParameters',()=>{
  const uk=lang==='uk';
  const {ctx}=adminPage(lang);
  const makeEl=tag=>({
   tagName:tag.toUpperCase(),className:'',dataset:{},children:[],textContent:'',innerHTML:'',hidden:true,href:'',target:'',rel:'',
   append(...items){this.children.push(...items)},
   replaceChildren(...items){this.children=[...items];this.innerHTML='';this.textContent=''}
  });
  const section=makeEl('section'),list=makeEl('ul'),cards=makeEl('div'),lead=makeEl('p');
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>sel==='#care-ready'?section:sel==='#care-ready-list'?list:sel==='#training-cards'?cards:sel==='#training-lead'?lead:prevQuery(sel);
  ctx.document.createElement=makeEl;

  // 1. Readiness with faces point included (10 points in order), all 4 reader states, plain next steps, no paths.
  ctx.drawReady({points:[
   {id:'signIn',state:'done'},{id:'secure',state:'done'},{id:'space',state:'done'},
   {id:'backupDisk',state:'done'},{id:'restoreCheck',state:'done'},{id:'waiting',state:'done',count:0},
   {id:'originals',state:'done',count:0},
   {id:'documents',state:'done'},
   {id:'privacy',state:'off'},
   {id:'faces',state:'needs'}
  ]});
  assert.deepEqual(list.children.map(li=>li.dataset.readyId),
   ['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy','faces']);
  const docRow=list.children.find(li=>li.dataset.readyId==='documents');
  const privRow=list.children.find(li=>li.dataset.readyId==='privacy');
  const faceRow=list.children.find(li=>li.dataset.readyId==='faces');
  assert.ok(docRow.children[0].children[1].textContent.includes(uk?'Активно':'Active'));
  assert.ok(privRow.children[0].children[1].textContent.includes('setup_readers.py'));
  assert.ok(faceRow.children[0].children[1].textContent.includes('setup_readers.py'));
  assert.equal(faceRow.children[1].children[1].href,'#admin-training');
  assert.ok(!faceRow.children[0].children[1].textContent.includes('/var/'));

  // 1b. Skipped archive pictures are a row of their own, only when the service reports them.
  ctx.drawReady({points:[{id:'originals',state:'done',count:0},{id:'archive',state:'needs',count:2}]});
  const ids=list.children.map(li=>li.dataset.readyId);
  assert.equal(ids[ids.indexOf('originals')+1],'archive');
  const archiveRow=list.children[ids.indexOf('archive')];
  assert.ok(archiveRow.children[0].children[1].textContent.startsWith(uk?'Пропущено фото: 2. ':'Pictures skipped: 2. '),archiveRow.children[0].children[1].textContent);
  assert.equal(archiveRow.children[1].children[1].href,'#admin-backup');
  ctx.drawReady({points:[{id:'archive',state:'needs',count:8,waiting:true}]});
  const held=list.children.find(li=>li.dataset.readyId==='archive').children[0].children[1].textContent;
  assert.ok(held.startsWith(uk?'Нові фото чекають. Архівних фото, які не вдається прочитати: 8. ':'New uploads are waiting. Archive pictures that cannot be read: 8. '),held);

  // 2. Training cards show readerState (done/off/needs/unknown) + startingParameters (fresh vs fine-tuned), and omit when absent.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',hiddenCount:0,running:false,
    readerState:'done',startingParameters:true,audit:{state:'none',checked:0,planned:0,candidates:10,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'nudity',revision:1,version:1,rounds:1,answers:5,pending:0,state:'idle',hiddenCount:0,running:false,
    readerState:'off',startingParameters:true,audit:{state:'none',checked:0,planned:0,candidates:0,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'series',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,
    startingParameters:true,audit:{state:'none',checked:0,planned:0,candidates:0,errors:0,bound:null,target:0.05}},
   {module:'faces',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,
    readerState:'needs',audit:{state:'none',checked:0,planned:0,candidates:0,errors:0,bound:null,target:0.03}},
   {module:'covers',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,
    audit:{state:'none',checked:0,planned:0,candidates:0,errors:0,bound:null,target:0.05}}
  ],jobs:{}};drawTrainingCards();`,ctx);

  const html=cards.innerHTML;
  assert.ok(html.includes(uk?'Зчитувач документів: активний.':'Document reader: active.'),html);
  assert.ok(html.includes(uk?'Зчитувач приватного вмісту не встановлено.':'Private content reader missing.'),html);
  assert.ok(html.includes(uk?'Зчитувач облич недоступний.':'Face reader unavailable.'),html);
  assert.ok(html.includes(uk?'Стартові параметри':'Starting parameters'),html);
  assert.ok(html.includes(uk?'Починає з вбудованих стартових параметрів.':'Starts from built-in starting parameters.'),html);
  assert.ok(html.includes(uk?'Вбудовані стартові параметри донавчаються':'Built-in starting parameters are fine-tuned'),html);
  assert.ok(!html.includes('/var/'));

  // 3. Unknown readerState + legacy fallback without readerState.
  vm.runInContext(`trainingState={modules:[
   {module:'documents',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',hiddenCount:0,running:false,
    readerState:'unknown',audit:{state:'none',checked:0,planned:0,candidates:0,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'faces',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,
    readerConfigured:false,audit:{state:'none',checked:0,planned:0,candidates:0,errors:0,bound:null,target:0.03}}
  ],jobs:{}};drawTrainingCards();`,ctx);
  const html2=cards.innerHTML;
  assert.ok(html2.includes(uk?'Зчитувач документів ще не перевірено.':'Document reader not verified yet.'),html2);
  assert.ok(html2.includes(uk?'Зчитувач облич не налаштовано.':'No face reader set up.'),html2);
  assert.ok(!html2.includes(uk?'Стартові параметри':'Starting parameters'),html2);
 });

 test(lang+' training shows jobs.faceRevisionRetries counts in summary and on faces card only when present',()=>{
  const {ctx}=adminPage(lang);
  const uk=lang==='uk';
  const makeEl=()=>({hidden:true,textContent:'',innerHTML:'',onclick:null,replaceChildren(){this.innerHTML='';this.textContent=''}});
  const nodes={
   '#training-summary':makeEl(),'#training-summary-lead':makeEl(),'#training-summary-detail':makeEl(),
   '#training-summary-review':makeEl(),'#training-summary-retry':makeEl(),'#training-jobs-retry':makeEl(),
   '#training-cards':makeEl(),'#training-lead':makeEl()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  const expected=counts=>uk
   ?`Розпізнавання облич чекало, поки надходили нові фото: ${counts} раз(и). Воно продовжиться саме.`
   :`Faces paused while new photos were arriving: ${counts} times. They continue on their own.`;
  const baseModules=[
   {module:'documents',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',hiddenCount:0,running:false,
    readerState:'done',audit:{state:'none',checked:0,planned:0,candidates:0,minimum:60,errors:0,bound:null,target:0.05}},
   {module:'faces',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',hiddenCount:0,running:true,
    readerState:'done',audit:{state:'none',checked:0,planned:0,candidates:0,errors:0,bound:null,target:0.03}}
  ];

  // Absent, empty, or non-positive values stay hidden / omitted.
  ctx.drawTrainingSummary({modules:baseModules,jobs:{ready:0,waiting:0,background:0,failed:0,faceRevisionRetries:[0,-2,'3']}});
  assert.equal(nodes['#training-summary'].hidden,true);
  vm.runInContext(`trainingState=${JSON.stringify({modules:baseModules,jobs:{faceRevisionRetries:[]}})};drawTrainingCards();`,ctx);
  assert.ok(!nodes['#training-cards'].innerHTML.includes(uk?'Розпізнавання облич чекало':'Faces paused while new photos were arriving'));

  // Single job shows just the number.
  const single={modules:baseModules,jobs:{ready:0,waiting:0,background:0,failed:0,faceRevisionRetries:[2]}};
  ctx.drawTrainingSummary(single);
  assert.equal(nodes['#training-summary'].hidden,false);
  assert.ok(nodes['#training-summary-detail'].textContent.includes(expected('2')),nodes['#training-summary-detail'].textContent);

  // Multiple jobs show per-job counts in job order in both summary and the People card, never on Documents.
  const active={modules:baseModules,jobs:{ready:0,waiting:0,background:0,failed:0,faceRevisionRetries:[3,1]}};
  ctx.drawTrainingSummary(active);
  assert.equal(nodes['#training-summary'].hidden,false);
  assert.ok(nodes['#training-summary-detail'].textContent.includes(expected('3, 1')),nodes['#training-summary-detail'].textContent);
  vm.runInContext(`trainingState=${JSON.stringify(active)};drawTrainingCards();`,ctx);
  const rendered=nodes['#training-cards'].innerHTML;
  const docSplit=rendered.split('data-training-module="faces"');
  assert.equal(docSplit.length,2);
  assert.ok(!docSplit[0].includes(uk?'Розпізнавання облич чекало':'Faces paused while new photos were arriving'),'documents card must not show face pause counts');
  assert.ok(docSplit[1].includes(expected('3, 1')),docSplit[1]);
 });
}

test('year display type stays scoped to the timeline, with ordinary family controls',()=>{
 const shared=fs.readFileSync('dist/style.css','utf8'),admin=fs.readFileSync('dist/admin.css','utf8');
 for(const match of shared.matchAll(/([^{}]+)\{([^{}]*)\}/g)){
  if(match[1].trim().split(',').some(s=>s.trim()==='select'))assert.doesNotMatch(match[2],/var\(--serif\)|[4-9]\dpx\//);
 }
 assert.match(admin,/\.settings-language input,\.member-group-field select\{[^}]*font-size:1rem/);
 assert.match(admin,/\.member-top-row\{[^}]*grid-column:1\/-1/);
 assert.match(admin,/\.member-order-controls button\{[^}]*min-width:44px;min-height:44px/);
});

for(const lang of ['en','uk']){
 test(lang+' stored DOM XSS: esc escapes quotes and tags across app, upload, and admin pages',async()=>{
  const raw=`A & B <img src=x onerror=1> "double" 'single'`;
  const expected='A &amp; B &lt;img src=x onerror=1&gt; &quot;double&quot; &#39;single&#39;';
  const {ctx:adminCtx}=adminPage(lang);
  assert.equal(vm.runInContext(`esc(${JSON.stringify(raw)})`,adminCtx),expected);

  // Test upload.js / upload.uk.js with malicious member label + batch file attributes
  const maliciousName=`Anna "Admin" O'Neil <svg onload=1>`;
  const xssSettings={
   site:{sourceLanguage:'en',languages:['en','uk'],title:{en:'Our Days',uk:'Наші дні'},caption:{en:'Family',uk:'Родина'}},
   members:[{id:'anna',group:'family',name:{en:maliciousName,uk:maliciousName},aliases:['Anna']}]
  };
  const filterCtx={window:{AlbumSettings:xssSettings}};
  vm.createContext(filterCtx);
  for(const name of ['locale-data.js','locale.js','family-filter.js']){
   filterCtx.document={documentElement:{lang},querySelector:()=>({})};
   filterCtx.location={pathname:'/',search:'',hash:''};
   filterCtx.localStorage={getItem:()=>null,setItem(){}};
   filterCtx.Intl=Intl;
   vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),filterCtx);
  }
  Object.defineProperty(filterCtx.window.FamilyFilter.members[0],'label',{get:()=>maliciousName});

  const upFields=new Map();
  const upNode=k=>{
   if(!upFields.has(k))upFields.set(k,{value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,files:[],addEventListener(){},querySelectorAll:()=>[]});
   return upFields.get(k);
  };
  const upCtx={
   document:{activeElement:null,querySelector:upNode,querySelectorAll:()=>[],createElement:()=>({innerHTML:''})},
   window:{addEventListener(){}},
   Locale:load(lang).L,
   FamilyFilter:filterCtx.window.FamilyFilter,
   FormData:class{},
   localStorage:{getItem:()=>null,setItem(){},removeItem(){}},
   setTimeout:()=>1,clearTimeout(){},Date,
   fetch:async()=>({ok:false,status:404,json:async()=>({error:'Not found'})})
  };
  vm.createContext(upCtx);
  vm.runInContext(script('upload',lang),upCtx);
  const memberHtml=upCtx.memberInputs(['anna'],`pic" onfocus="1.jpg`);
  assert.ok(!memberHtml.includes('<svg onload=1>'),memberHtml);
  assert.match(memberHtml,/&quot;Admin&quot;/);
  assert.match(memberHtml,/O&#39;Neil/);
  assert.match(memberHtml,/pic&quot; onfocus=&quot;1\.jpg/);
  vm.runInContext(`batch={id:'b1',published:false,files:[{id:'p1" onclick="alert(1)',status:'ready" data-evil="1',name:'bad" onerror="1.jpg',date:'2026-06-01',people:[]}]};renderReview(true)`,upCtx);
  const reviewHtml=upNode('#review-photos').innerHTML;
  assert.ok(!reviewHtml.includes('onclick="alert(1)"'),reviewHtml);
  assert.ok(!reviewHtml.includes('data-evil="1"'),reviewHtml);
  assert.match(reviewHtml,/data-id="p1&quot; onclick=&quot;alert\(1\)"/);

  // Test app.js / app.uk.js member buttons, photo tiles, stack dialog, places list, and map pins
  const appFields=new Map();
  const appNode=k=>{
   if(!appFields.has(k)){
    appFields.set(k,{
     value:'',textContent:'',innerHTML:'',hidden:false,open:false,disabled:false,scrollLeft:0,clientWidth:100,scrollWidth:100,
     dataset:{readOnly:'false'},classList:{add(){},remove(){},toggle(){}},
     setAttribute(){},getAttribute:()=>'/upload.html',addEventListener(){},close(){},showModal(){},
     querySelector:()=>({onclick:null,addEventListener(){},scrollIntoView(){}}),
     querySelectorAll:()=>[]
    });
   }
   return appFields.get(k);
  };
  const appCtx={
   document:{documentElement:{lang,dataset:{readOnly:'false'},classList:{add(){}}},body:{append(){}},visibilityState:'hidden',querySelector:appNode,querySelectorAll:()=>[],createElement:()=>({className:'',append(){},click(){},remove(){}})},
   window:{AlbumSettings:xssSettings,scrollY:0,addEventListener(){},scrollTo(){}},
   location:{pathname:'/',search:'',hash:''},
   history:{pushState(){},replaceState(){}},
   localStorage:{getItem:()=>null,setItem(){}},
   matchMedia:()=>({matches:false,addEventListener(){}}),
   IntersectionObserver:class{observe(){}unobserve(){}disconnect(){}},
   Image:class{},
   Locale:load(lang).L,
   AlbumCore:require('./dist/album-core'),
   FamilyFilter:filterCtx.window.FamilyFilter,
   Intl,setTimeout:()=>1,clearTimeout(){},setInterval:()=>1,addEventListener(){},
   fetch:async()=>({ok:true,status:200,json:async()=>({years:[]})})
  };
  vm.createContext(appCtx);
  vm.runInContext(script('app',lang),appCtx);
  // Place by name: labels in the page language, and the suggestion list escapes names.
  const found={kind:'city',name:'Seaside <b>',nameUk:'Морське',region:'Coastland',regionUk:'Узбережжя',country:'Oceania',lat:10,lon:-30};
  assert.equal(appCtx.placeLabel(found),lang==='uk'?'Морське, Узбережжя, Oceania':'Seaside <b>, Coastland, Oceania');
  assert.equal(appCtx.placeLabel({kind:'island',name:'Fern Isle',nameUk:'',region:'',country:'Oceania'}),'Fern Isle, Oceania');
  appCtx.placeOptions([found]);
  assert.ok(!appNode('#place-options').innerHTML.includes('<b>')&&appNode('#place-options').hidden===false);
  appCtx.placeOptions([]);assert.equal(appNode('#place-options').hidden,true);
  const evilPhoto={id:`ph" onclick="alert(1) 'x'`,date:'2026-06-01',src:'/s.jpg',thumb:'/t.jpg',preview:'/p.jpg',width:'800" onload="1',height:600,lat:41.15,lon:-8.61,place:'Porto'};
  const evilEvent={id:`ev" onmouseover="alert(1) 'y'`,title:'Trip',start:'2026-06-01',end:'2026-06-01',place:'Porto',kind:'trip',photos:[evilPhoto,{...evilPhoto,id:`ph2" onfocus="1`}],stacks:[{id:'st1',cover:evilPhoto.id,photos:[evilPhoto.id,`ph2" onfocus="1`]}]};
  vm.runInContext(`state.years=[{year:'2026',photos:2,events:1,places:{Portugal:2},facets:{Portugal:{'':2}}}];state.year='2026';state.events=[${JSON.stringify(evilEvent)}];state.expandedGroups.add('family');state.current=state.events[0];state.world={features:[]};`,appCtx);
  appCtx.renderFamily(vm.runInContext('state.events',appCtx));
  const famHtml=appNode('#family-members').innerHTML;
  assert.ok(!famHtml.includes('<svg onload=1>'),famHtml);
  assert.match(famHtml,/aria-label="Anna &quot;Admin&quot; O&#39;Neil &lt;svg onload=1&gt;"/);
  assert.match(famHtml,/title="Anna &quot;Admin&quot; O&#39;Neil &lt;svg onload=1&gt; · 2026: 0 /);
  appCtx.AlbumVideo=require('./dist/album-video.js');
  const tileHtml=appCtx.eventTile({photo:evilPhoto,others:[evilPhoto],stack:'st"1'},evilEvent,evilPhoto,'2026-06-01');
  assert.ok(!tileHtml.includes('onclick="alert(1)"'),tileHtml);
  assert.ok(!tileHtml.includes('onload="1"'),tileHtml);
  assert.match(tileHtml,/data-photo="ph&quot; onclick=&quot;alert\(1\) &#39;x&#39;"/);
  assert.match(tileHtml,/data-cover="ph&quot; onclick=&quot;alert\(1\) &#39;x&#39;"/);
  assert.match(tileHtml,/data-hide="ph&quot; onclick=&quot;alert\(1\) &#39;x&#39;"/);
  appCtx.openStack('st1');
  assert.match(appNode('#stack-photos').innerHTML,/data-series-photo="ph&quot; onclick=&quot;alert\(1\) &#39;x&#39;"/);
  appCtx.renderPlaces();
  assert.match(appNode('#place-list').innerHTML,/data-place-event="ev&quot; onmouseover=&quot;alert\(1\) &#39;y&#39;"/);
  const mapEl={innerHTML:'',querySelector:()=>({onclick:null}),querySelectorAll:()=>[]};
  appCtx.drawMap(mapEl,[{lat:41.15,lon:-8.61,label:'Porto',id:evilEvent.id}],true);
  assert.match(mapEl.innerHTML,/data-pin="ev&quot; onmouseover=&quot;alert\(1\) &#39;y&#39;"/);
 });

 test(lang+' admin displays human-readable background failure reasons in Overview and Training',async()=>{
  const {ctx}=adminPage(lang);
  const uk=lang==='uk';
  const makeEl=()=>({hidden:true,textContent:'',innerHTML:'',disabled:false,onclick:null,replaceChildren(){this.innerHTML='';this.textContent=''}});
  const nodes={
   '#album-processing':makeEl(),'#processing-title':makeEl(),'#processing-note':makeEl(),
   '#processing-scope':makeEl(),'#processing-stages':makeEl(),'#processing-outcome':makeEl(),
   '#processing-notify':makeEl(),'#training-summary':makeEl(),'#training-summary-lead':makeEl(),
   '#training-summary-detail':makeEl(),'#training-summary-failures':makeEl(),
   '#training-summary-review':makeEl(),'#training-summary-retry':makeEl(),'#training-jobs-retry':makeEl(),
   '#admin-training':makeEl(),'#training-cards':makeEl(),'#training-lead':makeEl(),
   '#training-error':makeEl(),'#training-retry':makeEl()
  };
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>nodes[sel]||prevQuery(sel);
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>1;

  const sampleFailures=[
   {module:'covers',kind:'rescore-all',code:'timeout',errorType:'TimeoutError',cursor:12,total:40,attempts:3},
   {module:'faces',kind:'index-new',code:'missing_file',errorType:'FileNotFoundError',cursor:0,total:0,attempts:2},
   {module:'import_dispatch',kind:'place',code:'member_changed',errorType:'ValueError',attempts:5},
   {module:'<img src=x onerror=1>',code:'"custom"',errorType:'<RuntimeError>'}
  ];
  ctx.renderProcessing({state:'attention',received:10,stages:[],failures:sampleFailures});
  assert.equal(nodes['#album-processing'].hidden,false);
  assert.equal(nodes['#processing-scope'].hidden,true);
  const procHtml=nodes['#processing-stages'].innerHTML;
  assert.ok(procHtml.includes(uk?'<strong>Обкладинки подій</strong> — Перевищено час очікування помічника':'<strong>Event covers</strong> — Helper timed out'),procHtml);
  assert.ok(procHtml.includes(uk?'12 / 40 · Спроб: 3':'12 / 40 · Attempts: 3'),procHtml);
  assert.ok(procHtml.includes(uk?'<strong>Індекс облич</strong> — Файл фото відсутній на диску':'<strong>Face index</strong> — Photo file missing on disk'),procHtml);
  assert.ok(procHtml.includes(uk?'<strong>Розміщення імпорту</strong> — Склад родини змінився перед розміщенням':'<strong>Import placement</strong> — Family member changed before placement'),procHtml);
  assert.ok(!procHtml.includes('<img src=x'),procHtml);
  assert.ok(procHtml.includes('&lt;img src=x onerror=1&gt;'),procHtml);
  assert.ok(procHtml.includes('(&lt;RuntimeError&gt;)'),procHtml);

  // Backward compatibility when failures is absent or empty
  ctx.renderProcessing({state:'complete',received:10,stages:[],waitingReview:0,fileErrors:0});
  assert.equal(nodes['#processing-stages'].innerHTML,'');

  // Overview #training-summary renders failure items and clears them when resolved
  ctx.drawTrainingSummary({modules:[],jobs:{ready:8,waiting:0,background:0,failed:2,failedJobs:2,revision:5,failures:sampleFailures.slice(0,2)}});
  assert.equal(nodes['#training-summary'].hidden,false);
  assert.equal(nodes['#training-summary-failures'].hidden,false);
  assert.ok(nodes['#training-summary-failures'].innerHTML.includes(uk?'Перевищено час очікування помічника':'Helper timed out'));
  ctx.drawTrainingSummary({modules:[],jobs:{ready:8,waiting:0,background:0,failed:0,failedJobs:0}});
  assert.equal(nodes['#training-summary-failures'].hidden,true);
  assert.equal(nodes['#training-summary-failures'].innerHTML,'');

  // Training tab fetches GET /api/admin/processing when failedJobs > 0 and failures not embedded on /api/admin/training
  const seenUrls=[];
  ctx.fetch=async url=>{
   seenUrls.push(url);
   if(url==='/api/admin/training'){
    return {ok:true,status:200,json:async()=>({
     modules:[{module:'covers',revision:1,version:1,rounds:0,answers:0,pending:0,state:'idle',running:false,audit:{state:'none'}}],
     jobs:{ready:8,waiting:0,background:0,failed:1,failedJobs:1,revision:9}
    })};
   }
   if(url==='/api/admin/processing'){
    return {ok:true,status:200,json:async()=>({failed:1,revision:9,failures:[sampleFailures[0]]})};
   }
   return {ok:false,status:404,json:async()=>({error:'Not found'})};
  };
  await ctx.loadTraining(true);
  assert.deepEqual(seenUrls,['/api/admin/training','/api/admin/processing','/api/admin/homes/questions?count=1']);
  const cardsHtml=nodes['#training-cards'].innerHTML;
  assert.ok(cardsHtml.includes(uk?'Невдалі фонові перевірки':'Failed background checks'),cardsHtml);
  assert.ok(cardsHtml.includes(uk?'Перевищено час очікування помічника':'Helper timed out'),cardsHtml);
 });

 test(lang+' Find a relative cluster thumbnails reserve 128x128 intrinsic box and handle broken crops',()=>{
  const adminCss=fs.readFileSync('dist/admin.css','utf8');
  assert.match(adminCss,/#relative-grid button\{[^}]*width:100%[^}]*grid-template-columns:minmax\(0,1fr\)/);
  assert.match(adminCss,/#relative-grid img\{[^}]*display:block;width:100%[^}]*aspect-ratio:1 \/ 1;object-fit:cover;background:var\(--surface-media-soft\)/);
  assert.match(adminCss,/#relative-grid img\.crop-missing\{/);

  const {ctx}=adminPage(lang);
  const fields=new Map(),createdButtons=[];
  const field=s=>{
   if(!fields.has(s))fields.set(s,{value:'',innerHTML:'',textContent:'',hidden:false,disabled:false,children:[],replaceChildren(){this.children=[]},append(c){this.children.push(c)}});
   return fields.get(s);
  };
  ctx.document.querySelector=field;
  ctx.document.createElement=tag=>{
   assert.equal(tag,'button');
   const classes=new Set(),imgClasses=new Set();
   const img={src:'',onload:null,onerror:null,classList:{add:c=>imgClasses.add(c),remove:c=>imgClasses.delete(c),has:c=>imgClasses.has(c)}};
   const span={textContent:''};
   const btn={
    type:'',innerHTML:'',dataset:{},attrs:{},img,span,
    classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),has:c=>classes.has(c)},
    setAttribute(k,v){this.attrs[k]=v},
    querySelector:s=>s==='img'?img:s==='span'?span:null
   };
   createdButtons.push(btn);
   return btn;
  };
  ctx.relativeGroups({
   view:'discover',offset:0,total:2,examples:{anna:3},
   card:{faces:[{id:'f1'}]},
   groups:[{offset:0,face:'face-1',count:5,events:2},{offset:1,face:'face 2',count:3,events:1}]
  });
  assert.equal(createdButtons.length,2);
  for(const btn of createdButtons){
   assert.match(btn.innerHTML,/width="128" height="128" loading="lazy"/);
  }
  assert.equal(createdButtons[1].img.src,'/api/admin/people/face%202/crop');
  createdButtons[0].img.onerror();
  assert.equal(createdButtons[0].img.classList.has('crop-missing'),true);
  assert.equal(createdButtons[0].classList.has('crop-missing'),true);
  createdButtons[0].img.onload();
  assert.equal(createdButtons[0].img.classList.has('crop-missing'),false);
  assert.equal(createdButtons[0].classList.has('crop-missing'),false);
 });

 test(lang+' Activity log decouples from /api/admin/hidden, paginates imports by 20, and aborts stale tab GETs without aborting POSTs',async()=>{
  const {ctx,links}=adminPage(lang);
  ctx.AbortController=AbortController;
  const uk=lang==='uk';
  const fields=new Map();
  function node(key){
   if(!fields.has(key)){
    fields.set(key,{
     dataset:{},classList:{add(){},remove(){},toggle(){}},
     querySelector:()=>({tabIndex:0,focus(){}}),
     querySelectorAll:()=>[],
     replaceChildren(){this.innerHTML='';this.textContent=''},
     setAttribute(){},removeAttribute(){},scrollIntoView(){},focus(){},
     firstChild:{textContent:''},
     textContent:'',innerHTML:'',hidden:false,disabled:false,open:false
    });
   }
   return fields.get(key);
  }
  const prevQuery=ctx.document.querySelector;
  ctx.document.querySelector=sel=>node(sel)||prevQuery(sel);
  ctx.window.scrollTo=()=>{};
  ctx.clearTimeout=()=>{};ctx.setTimeout=()=>1;
  for(const link of links){
   link.setAttribute=()=>{};
   link.removeAttribute=()=>{};
  }
  vm.runInContext('menu.setAttribute=()=>{};view.querySelectorAll=()=>[]',ctx);

  // 1. Client-side pagination of 45 imports in pages of 20
  const all45=Array.from({length:45},(_,i)=>({
   batch:'b'+String(i+1).padStart(2,'0'),
   created:'2026-06-01T10:00:00Z',
   sender:{id:'anna',name:{en:'Anna',uk:'Анна'}},
   photos:3,undo:null
  }));
  const urls=[];
  ctx.fetch=async url=>{
   urls.push(url);
   if(url==='/api/admin/imports')return {ok:true,status:200,json:async()=>({imports:all45})};
   if(url==='/api/admin/hidden')return {ok:true,status:200,json:async()=>({years:[],total:0,removedEvents:[],log:[{at:'2026-06-01T10:00:00Z',admin:'anna',action:'login',event:'',eventTitle:'',photo:''}]})};
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.location.hash='#admin-history';
  await ctx.openTool(true);
  assert.ok(!urls.includes('/api/admin/log'),'Activity log calls /api/admin/hidden directly without a 404 probe');
  assert.match(node('#admin-log').innerHTML,/anna/);
  assert.equal((node('#admin-imports-list').innerHTML.match(/class="held-group import-row"/g)||[]).length,20);
  assert.ok(node('#admin-imports-list').innerHTML.includes(uk?'Показати старіші імпорти':'Show older imports'));
  await ctx.loadMoreImports();
  assert.equal((node('#admin-imports-list').innerHTML.match(/class="held-group import-row"/g)||[]).length,40);
  assert.match(node('#admin-imports-list').innerHTML,/id="admin-imports-more"/);
  await ctx.loadMoreImports();
  assert.equal((node('#admin-imports-list').innerHTML.match(/class="held-group import-row"/g)||[]).length,45);
  assert.doesNotMatch(node('#admin-imports-list').innerHTML,/id="admin-imports-more"/);

  // 2. Server-paginated {imports, hasMore, nextOffset} shape + parallel imports render while /api/admin/hidden is still loading
  let releaseHidden;
  const page1=all45.slice(0,20),page2=all45.slice(20,25);
  urls.length=0;
  ctx.fetch=async url=>{
   urls.push(url);
   if(url==='/api/admin/imports')return {ok:true,status:200,json:async()=>({imports:page1,hasMore:true,nextOffset:20})};
   if(url==='/api/admin/imports?offset=20&limit=20')return {ok:true,status:200,json:async()=>({imports:page2,hasMore:false,nextOffset:null})};
   if(url==='/api/admin/hidden')return new Promise(r=>{releaseHidden=()=>r({ok:true,status:200,json:async()=>({years:[],total:0,removedEvents:[],log:[]})})});
   return {ok:true,status:200,json:async()=>({})};
  };
  const pendingHistory=ctx.loadHistory();
  await new Promise(r=>setImmediate(r));
  await new Promise(r=>setImmediate(r));
  // Imports rendered 20 items immediately BEFORE /api/admin/hidden finished!
  assert.equal((node('#admin-imports-list').innerHTML.match(/class="held-group import-row"/g)||[]).length,20);
  assert.match(node('#admin-imports-list').innerHTML,/id="admin-imports-more"/);
  releaseHidden();
  await pendingHistory;
  await ctx.loadMoreImports();
  assert.ok(urls.includes('/api/admin/imports?offset=20&limit=20'));
  assert.equal((node('#admin-imports-list').innerHTML.match(/class="held-group import-row"/g)||[]).length,25);
  assert.doesNotMatch(node('#admin-imports-list').innerHTML,/id="admin-imports-more"/);

  // 3. AbortController aborts in-flight tab GET on tab switch, ignores AbortError, drops stale replies, and never attaches tab signal to POST
  let settingsSignal=null,rejectSettings=null,postSignal='unset';
  ctx.fetch=async(url,opts={})=>{
   if(opts.method==='POST'){
    postSignal=opts.signal;
    return {ok:true,status:200,json:async()=>({changed:['design']})};
   }
   if(url==='/api/admin/settings'){
    settingsSignal=opts.signal;
    return new Promise((_,rej)=>{rejectSettings=rej});
   }
   if(url==='/api/admin/accounts'){
    return {ok:true,status:200,json:async()=>({shared:false,me:'anna',accounts:[{name:'anna',created:'2026-01-01',updated:'2026-01-01'}]})};
   }
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.location.hash='#admin-settings';
  const firstTab=ctx.openTool(true);
  await new Promise(r=>setImmediate(r));
  assert.ok(settingsSignal,'GET /api/admin/settings received an AbortSignal');
  assert.equal(settingsSignal.aborted,false);
  await ctx.api('/api/admin/settings',{design:'dark'});
  assert.equal(postSignal,undefined,'POST mutations must never receive the tab AbortSignal');

  ctx.location.hash='#admin-accounts';
  const secondTab=ctx.openTool(true);
  assert.equal(settingsSignal.aborted,true,'Switching tabs aborted the in-flight GET signal');
  rejectSettings(Object.assign(new Error('The operation was aborted.'),{name:'AbortError'}));
  await Promise.all([firstTab,secondTab]);
  assert.equal(node('#care-state').hidden,true,'AbortError must not trigger an error banner');
  assert.equal(vm.runInContext('settings',ctx),null,'Aborted settings load did not mutate settings');
  assert.match(node('#accounts-list').innerHTML,/anna/);

  // Also verify late-resolving stale GET (if a custom fetch ignores signal) is dropped by version !== navigation
  let resolveStaleDates;
  ctx.fetch=async url=>{
   if(url==='/api/admin/dates')return new Promise(r=>{resolveStaleDates=r});
   if(url==='/api/admin/accounts')return {ok:true,status:200,json:async()=>({shared:false,me:'ben',accounts:[{name:'ben',created:'2026-01-01',updated:'2026-01-01'}]})};
   return {ok:true,status:200,json:async()=>({years:[]})};
  };
  ctx.location.hash='#admin-dates';
  const staleDatesPromise=ctx.openTool(true);
  await new Promise(r=>setImmediate(r));
  ctx.location.hash='#admin-accounts';
  await ctx.openTool(true);
  resolveStaleDates({ok:true,status:200,json:async()=>({undo:'u1'})});
  await staleDatesPromise;
  assert.equal(vm.runInContext('datesState',ctx),null,'Late stale loadDates response must not mutate datesState');

  // 4. Blocked background import dispatch renders reason + Retry/Dismiss actions in EN & UK,
  //    requires confirmation showing affected count & consequence, and rejects stale blocked sets (409).
  for(const link of links)link.querySelector=selector=>({textContent:link.dataset.tool,cloneNode(){return selector}});
  node('.care-symbol').replaceChildren=()=>{};
  const form=node('form'),dialog=node('#admin-confirm'),ok=node('#confirm-ok'),cancel=node('#confirm-cancel');
  dialog.querySelector=node;
  form.elements={current:node('input')};
  dialog.showModal=()=>{dialog.open=true};
  dialog.close=()=>{dialog.open=false;dialog.onclose()};

  const dId='a'.repeat(24),t1='b'.repeat(24),t2='c'.repeat(24);
  ctx.renderRunProgress([{
   state:'attention',started:1760000000,finished:0,total:2,checked:2,
   added:0,alreadyInAlbum:0,waiting:0,failed:0,blocked:2,
   failureCodes:['member_changed'],dispatchId:dId,dispatchTicket:t1
  }]);
  const bannerHtml=node('#import-progress').innerHTML;
  assert.ok(bannerHtml.includes(uk?'Склад родини змінився перед розміщенням':'Family member changed before placement'),bannerHtml);
  assert.ok(bannerHtml.includes(uk?'Повторити розміщення':'Retry placement'),bannerHtml);
  assert.ok(bannerHtml.includes(uk?'Відхилити заблокований імпорт':'Dismiss blocked import'),bannerHtml);
  assert.ok(bannerHtml.includes(`data-dispatch-ticket="${t1}"`),bannerHtml);
  assert.ok(bannerHtml.includes('data-dispatch-count="2"'),bannerHtml);

  const posted=[];
  let staleConflict=false;
  ctx.fetch=async(url,opts={})=>{
   if(opts.method==='POST'){
    const body=JSON.parse(opts.body);
    posted.push([url,body]);
    if(staleConflict&&body.action==='dismiss'){
     return {ok:false,status:409,json:async()=>({error:uk?'Заблоковані імпорти змінилися. Оновіть сторінку та спробуйте ще раз.':'The blocked imports changed. Refresh the page and try again.'})};
    }
    return {ok:true,status:200,json:async()=>({ok:true,batches:1,files:body.ticket===t2?5:2})};
   }
   if(url==='/api/admin/imports/progress'){
    return {ok:true,status:200,json:async()=>({background:staleConflict?[{
     state:'attention',started:1760000000,finished:0,total:5,checked:5,
     added:0,alreadyInAlbum:0,waiting:0,failed:0,blocked:5,
     failureCodes:['member_changed'],dispatchId:dId,dispatchTicket:t2
    }]:[]})};
   }
   return {ok:true,status:200,json:async()=>({ok:true,imports:[],years:[],log:[]})};
  };

  // 4a. Cancel confirmation -> sends zero POST requests.
  const cancelled=ctx.resolveBlockedDispatch('dismiss',dId,null,t1,2);
  assert.equal(dialog.open,true);
  assert.equal(node('#confirm-title').textContent,uk?'Відхилити заблокований імпорт (2)?':'Dismiss blocked import (2)?');
  assert.ok(node('#confirm-text').textContent.includes(uk?'дублікатом':'duplicate'),node('#confirm-text').textContent);
  assert.ok(node('#confirm-text').textContent.includes(uk?'Розібрати імпорт':'Sort imports'),node('#confirm-text').textContent);
  cancel.onclick();
  assert.equal(await cancelled,false);
  assert.equal(posted.length,0);

  // 4b. One more batch blocks before confirmation -> 409 conflict shown in dialog, progress banner updates to count 5 & t2.
  staleConflict=true;
  const staleAttempt=ctx.resolveBlockedDispatch('dismiss',dId,null,t1,2);
  await form.onsubmit({preventDefault(){},submitter:ok});
  assert.equal(dialog.open,true);
  assert.match(node('#confirm-error').textContent,uk?/Заблоковані імпорти змінилися/:/blocked imports changed/);
  await new Promise(r=>setImmediate(r));
  assert.ok(node('#import-progress').innerHTML.includes(`data-dispatch-ticket="${t2}"`));
  assert.ok(node('#import-progress').innerHTML.includes('data-dispatch-count="5"'));
  cancel.onclick();
  assert.equal(await staleAttempt,false);

  // 4c. Confirm with updated ticket t2 and count 5 -> succeeds and closes dialog.
  staleConflict=false;
  posted.length=0;
  const confirmed=ctx.resolveBlockedDispatch('dismiss',dId,null,t2,5);
  assert.equal(node('#confirm-title').textContent,uk?'Відхилити заблокований імпорт (5)?':'Dismiss blocked import (5)?');
  await form.onsubmit({preventDefault(){},submitter:ok});
  assert.equal(await confirmed,true);
  assert.equal( await ctx.resolveBlockedDispatch('retry',dId,null), true );
  assert.deepEqual(posted,[
   ['/api/admin/imports/dispatch',{action:'dismiss',dispatchId:dId,ticket:t2,confirmed:true}],
   ['/api/admin/imports/dispatch',{action:'retry',dispatchId:dId}]
  ]);
 });
}
for(const lang of ['en','uk']){
 test(lang+' review photos open full size with their own decisions, and Documents lists waiting and hidden documents',async()=>{
  const {ctx,html,links,docListeners}=adminPage(lang);
  assert.ok(links.some(l=>l.dataset.tool==='documents'));
  assert.match(html,/<dialog id="photo-viewer"/);
  assert.match(html,/id="admin-documents"/);
  const nodes=new Map();
  function node(key){
   if(!nodes.has(key))nodes.set(key,{key,dataset:{},hidden:false,disabled:false,textContent:'',innerHTML:'',src:'',alt:'',open:false,items:[],
    classList:{remove(){},toggle(){},contains(){return false}},setAttribute(k,v){this[k]=v},
    replaceChildren(){this.items=[]},append(...c){this.items.push(...c)},addEventListener(){},
    querySelector:sel=>node(key+' '+sel),showModal(){this.open=true},close(){this.open=false}});
   return nodes.get(key);
  }
  let clicked=0;
  const decision={hidden:false,disabled:false,className:'admin-restore',textContent:'Show in the album',closest:()=>null,matches:()=>false,hasAttribute:()=>false,click(){clicked++}};
  const card={querySelectorAll:sel=>sel==='small,strong'?[{textContent:'Document'},{textContent:'2019'}]:[decision]};
  const scope={querySelectorAll:()=>imgs};
  const img=(n)=>({dataset:{full:'/full/'+n},alt:'Photo '+n,hidden:false,matches:s=>s==='img[data-full]',
   closest:s=>s==='img[data-full]'?imgs[n]:['#photo-viewer','[hidden]','[data-open-full]','label.pet-tile'].includes(s)?null:s.startsWith('article')?card:scope});
  const imgs=[img(0),img(1)];
  ctx.document.querySelector=sel=>node(sel);
  ctx.document.querySelectorAll=sel=>sel==='img[data-full]'?imgs:sel==='[data-tool]'?links:[];
  ctx.document.createElement=()=>({className:'',textContent:'',setAttribute(){},addEventListener(t,fn){this.onclick=fn}});
  ctx.setTimeout=fn=>fn();
  let stopped=false;
  for(const fn of docListeners.click)fn({target:imgs[0],preventDefault(){},stopPropagation(){stopped=true}});
  assert.ok(stopped);
  assert.equal(node('#photo-viewer').open,true);
  assert.equal(node('#viewer-image').src,'/full/0');
  assert.equal(node('#viewer-count').textContent,'1 / 2');
  assert.equal(node('#viewer-caption').textContent,'Document · 2019');
  assert.equal(node('#viewer-actions').items.length,1);
  node('#viewer-actions').items[0].onclick();
  assert.equal(clicked,1);
  assert.equal(node('#photo-viewer').open,false);
  for(const fn of docListeners.click)fn({target:imgs[0],preventDefault(){},stopPropagation(){}});
  for(const fn of docListeners.keydown)fn({key:'ArrowRight',target:{},preventDefault(){}});
  assert.equal(node('#viewer-image').src,'/full/1');
  assert.equal(node('#photo-viewer [data-viewer="next"]').disabled,true);
  ctx.closeViewer();
  assert.equal(node('#photo-viewer').open,false);
  // A pet tile keeps a click on its photo for selection; its full-size button opens the viewer.
  const petImg={dataset:{full:'/full/pet'},alt:'Pet photo',hidden:false,matches:()=>false,closest:s=>s==='label.pet-tile'?{}:s==='img[data-full]'?petImg:null};
  const zoom={closest:s=>s==='[data-open-full]'?zoom:s==='label,article,div'?{querySelector:()=>petImg}:null};
  for(const fn of docListeners.click)fn({target:petImg,preventDefault(){},stopPropagation(){}});
  assert.equal(node('#photo-viewer').open,false);
  imgs.push(petImg);
  for(const fn of docListeners.click)fn({target:zoom,preventDefault(){},stopPropagation(){}});
  assert.equal(node('#viewer-image').src,'/full/pet');
  imgs.pop();ctx.closeViewer();
  // Documents: always there, with the waiting count and the hidden list in full size.
  const calls=[];
  ctx.fetch=async(url,opts={})=>{
   calls.push({url,body:opts.body?JSON.parse(opts.body):null});
   if(url.startsWith('/api/admin/held'))return {ok:true,status:200,json:async()=>({totals:{document:3}})};
   if(url.startsWith('/api/admin/training/hidden?'))return {ok:true,status:200,json:async()=>({items:[{module:'documents',photo:'upload-d1',kind:'document',date:'2019-05-01'}],total:1,revision:4})};
   if(url==='/api/admin/training/hidden/return')return {ok:true,status:200,json:async()=>({returned:1,stillHidden:0})};
   return {ok:true,status:200,json:async()=>({})};
  };
  ctx.toast=()=>{};
  await ctx.loadDocuments();
  assert.match(node('#documents-waiting-text').textContent,lang==='uk'?/Чекають на рішення \(3\)/:/Waiting for a decision \(3\)/);
  assert.equal(node('#documents-waiting-open').hidden,false);
  assert.match(node('#documents-hidden-list').innerHTML,/data-full="\/api\/admin\/media\/upload-d1\/full"/);
  assert.match(node('#documents-hidden-list').innerHTML,lang==='uk'?/Показати в альбомі/:/Show in the album/);
  await ctx.returnDocuments(['upload-d1']);
  // The service refuses a return without a retry key (400 Invalid request), so the page must always send one.
  const one=calls.find(c=>c.url==='/api/admin/training/hidden/return').body;
  assert.deepEqual({...one,retry:undefined},{module:'documents',photos:['upload-d1'],revision:4,retry:undefined});
  assert.match(one.retry,/^[a-zA-Z0-9._:-]{1,128}$/);
  // Select all, then show 130 photos: two requests of at most 96, each with its own key, and one confirmation.
  const many=Array.from({length:130},(_,i)=>({module:'documents',photo:'upload-m'+i,kind:'document',date:'2019-05-01'}));
  calls.length=0;
  ctx.fetch=async(url,opts={})=>{
   const body=opts.body?JSON.parse(opts.body):null;calls.push({url,body});
   if(url.startsWith('/api/admin/held'))return {ok:true,status:200,json:async()=>({totals:{document:0}})};
   if(url.startsWith('/api/admin/training/hidden?'))return {ok:true,status:200,json:async()=>({items:many,total:130,revision:7})};
   if(url==='/api/admin/training/hidden/return')return {ok:true,status:200,json:async()=>({returned:body.photos.length,stillHidden:0,revision:8})};
   return {ok:true,status:200,json:async()=>({})};
  };
  await ctx.loadDocuments();
  assert.equal(node('#documents-select-all').hidden,false);
  assert.equal(node('#documents-clear').hidden,true);
  // The page's click handler adds every shown photo and redraws; do the same here.
  vm.runInContext("for(const it of documentsHidden.items)documentsPicked.add(it.photo);drawDocuments()",ctx);
  assert.equal(node('#documents-clear').hidden,false);
  assert.equal(node('#documents-select-all').hidden,true);
  assert.match(node('#documents-return-many').textContent,/\(130\)/);
  let asked=0;ctx.askAdmin=async()=>{asked++;return true};
  await ctx.returnDocuments(vm.runInContext('[...documentsPicked]',ctx));
  const sent=calls.filter(c=>c.url==='/api/admin/training/hidden/return').map(c=>c.body);
  assert.equal(asked,1);
  assert.deepEqual(sent.map(b=>b.photos.length),[96,34]);
  assert.deepEqual(sent.map(b=>b.revision),[7,8]);
  assert.notEqual(sent[0].retry,sent[1].retry);
  // A refusal is shown above the list, not lost at the bottom of a long page.
  ctx.fetch=async(url,opts={})=>url==='/api/admin/training/hidden/return'?{ok:false,status:400,json:async()=>({error:'Invalid request'})}:
   url.startsWith('/api/admin/training/hidden?')?{ok:true,status:200,json:async()=>({items:many,total:130,revision:8})}:{ok:true,status:200,json:async()=>({totals:{document:0}})};
  await ctx.returnDocuments(['upload-m1']);
  assert.notEqual(node('#documents-error').textContent,'');
 });
}

for(const lang of ['en','uk']){
 test(lang+' the family card counts every route to a photo and keeps people who are on photos',()=>{
  const {ctx}=adminPage(lang);
  vm.runInContext("family={languages:['en'],sourceLanguage:'en'}",ctx);
  const card=(counts,use={})=>ctx.memberBlock({id:'grandma',name:{en:'Grandma'},aliases:[],use,counts},false);
  const none=card({tagged:0,confirmed:0,found:0,waiting:0});
  assert.match(none,/data-member-remove/);
  // Relatives and friends can be kept out of the album and the TV; for family the choice is not offered.
  const friend=ctx.memberBlock({id:'kim',name:{en:'Kim'},aliases:[],use:{},group:'friends',album:false},false);
  assert.match(friend,/<label class="member-album-field"><input type="checkbox" name="album">/);
  assert.match(friend,lang==='uk'?/Показувати в альбомі та на ТБ/:/Show in the album and on TV/);
  const close=ctx.memberBlock({id:'mum',name:{en:'Mum'},aliases:[],use:{},group:'family'},false);
  assert.match(close,/<label class="member-album-field" hidden><input type="checkbox" name="album" checked>/);
  const confirmed=card({tagged:0,confirmed:52,found:340,waiting:12});
  assert.doesNotMatch(confirmed,/data-member-remove/);
  for(const text of lang==='uk'?['Підтвердили ви · 52','Знайшов альбом · 340','Чекають тесту точності · 12']:['Confirmed by you · 52','Found by the album · 340','Waiting for an accuracy test · 12'])assert.ok(confirmed.includes(text),text);
  assert.doesNotMatch(confirmed,lang==='uk'?/Позначено в медіатеках/:/Tagged in photo libraries/);
  // An older server sends only library names: they still keep the person.
  const old=ctx.memberBlock({id:'grandma',name:{en:'Grandma'},aliases:['Nan'],use:{Nan:3}},false);
  assert.doesNotMatch(old,/data-member-remove/);
  assert.ok(old.includes(lang==='uk'?'Позначено в медіатеках · 3':'Tagged in photo libraries · 3'));
  // Decisions on hidden photos or a paused check keep the person without showing what they are.
  const kept=ctx.memberBlock({id:'grandma',name:{en:'Grandma'},aliases:[],use:{},counts:{tagged:0,confirmed:0,found:0,waiting:0},linked:true},false);
  assert.doesNotMatch(kept,/data-member-remove/);
  assert.ok(kept.includes(lang==='uk'?'Людину тримають попередні рішення':'Kept by earlier decisions'));
 });
 test(lang+' photos in People and Pets show their date and place',()=>{
  const {ctx}=adminPage(lang);
  const uk=lang==='uk';
  ctx.photoMeta=(d,p,precision)=>vm.runInContext('photoMeta('+JSON.stringify(d)+','+JSON.stringify(p)+','+JSON.stringify(precision)+')',ctx);
  assert.equal(ctx.photoMeta('',''),uk?'Рік невідомий · Місце невідоме':'Year unknown · Place unknown');
  assert.equal(ctx.photoMeta('1998',''),uk?'1998 · Місце невідоме':'1998 · Place unknown');
  assert.match(ctx.photoMeta('2019-07-12T10:00:00','Seaside'),/2019( р\.)? · Seaside$/);
  const admin=fs.readFileSync(uk?'dist/admin.uk.js':'dist/admin.js','utf8');
  assert.match(admin,/<small class="pet-meta">/);
  // A photo known only by its year never shows 1 January: as stored and as the album shows it.
  assert.equal(ctx.photoMeta('1998-01-01','Seaside','year'),uk?'1998 · Seaside':'1998 · Seaside');
  assert.match(admin,/photoMeta\(f\.date,f\.place,f\.datePrecision\)\)\}\$\{f\.uncertain/);
  // The quick round and its full-size view use the same caption, and keep the private import warning.
  const card=admin.slice(admin.indexOf('function drawCheckCard'),admin.indexOf('function drawCheckCard')+900);
  assert.match(card,/photoMeta\(f\.date,f\.place,f\.datePrecision\)/);
  assert.doesNotMatch(card,/fmt\(f\.date\)/);
  assert.ok(card.includes(uk?'Приватний імпорт':'Private import'));
 });
}
test('Highlights count one card per year and include each transition in the frame time',()=>{
 const player=require('./dist/highlight-player.js');
 const show={yearCards:true,timing:{title:3,year:2,end:3,crossfade:.8,photo:5},items:[{year:'2020'},{year:'2021'},{year:'2020'}]};
 const result=player.timeline(show);
 assert.equal(result.length,25);
 assert.deepEqual(result.frames.map(f=>f.start),[0,3,5,10,12,17,22]);
 assert.deepEqual(result.frames.map(f=>f.kind),['title','year','photo','year','photo','photo','end']);
 assert.equal(player.timeline({...show,yearCards:false}).length,21);
});
test('Highlights music loops the ordered playlist or ends in silence',()=>{
 const player=require('./dist/highlight-player.js');
 const show={tracks:[{id:'one',seconds:2},{id:'two',seconds:3}],musicEnd:'loop'};
 assert.deepEqual(player.soundtrack(show,7.5),{id:'two',index:1,offset:.5});
 assert.deepEqual(player.soundtrack(show,5),{id:'one',index:0,offset:0});
 assert.equal(player.soundtrack({...show,musicEnd:'once'},5),null);
 assert.equal(player.soundtrack({tracks:[]},1),null);
 assert.equal(player.age({years:0},'Mia',true),'Mia · До року');
 assert.equal(player.age({years:2},'Mia',false),'Mia · 2 years old');
 assert.equal(player.age({years:11},'Mia',true),'Mia · 11 років');
 assert.equal(player.age({years:22},'Mia',true),'Mia · 22 роки');
 assert.equal(player.age({years:31},'Mia',true),'Mia · 31 рік');
});
for(const lang of ['en','uk'])test(lang+' highlight editor loads its localized list and keeps draft titles as text',async()=>{
 const {ctx,html}=adminPage(lang);
 const editor=lang==='uk'?'highlight-editor.uk.js':'highlight-editor.js';
 assert.ok(html.includes('src="/'+editor+'"'));
 const nodes={};
 ctx.document.querySelector=sel=>nodes[sel]??={addEventListener(){},replaceChildren(){},removeAttribute(){},classList:{toggle(){}}};
 ctx.clearTimeout=clearTimeout;
 ctx.fetch=async path=>({ok:true,json:async()=>path.endsWith('/music')?{tracks:[]}:
   {highlights:[{id:'abc',title:'<fake>',titleUk:'<test>',tracks:[],state:'draft',itemCount:2,summary:{seconds:18}}]}});
 vm.runInNewContext(fs.readFileSync('dist/'+editor,'utf8'),ctx);
 await vm.runInNewContext('HighlightEditor.load()',ctx);
 const panel=nodes['#highlight-screen'].innerHTML;
 assert.match(panel,lang==='uk'?/Нова добірка/:/New highlight/);
 assert.ok(panel.includes(lang==='uk'?'&lt;test&gt;':'&lt;fake&gt;'));
 assert.ok(panel.includes('0:18'));
});
for(const lang of ['en','uk'])test(lang+' highlight video progress names the stage, counts photos and estimates the time left',()=>{
 const src=fs.readFileSync('dist/'+(lang==='uk'?'highlight-editor.uk.js':'highlight-editor.js'),'utf8');
 const part=src.slice(src.indexOf(' let pace=null;'),src.indexOf(' function exportSection('));
 const ctx={esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),Date:{now:()=>ctx.now},now:0};
 vm.runInNewContext(part+';this.stageText=stageText;this.timeLeft=timeLeft;this.exportProgress=exportProgress;',ctx);
 const uk=lang==='uk';
 assert.equal(ctx.stageText({state:'running',stage:'photos',step:12,steps:150}),uk?'Готуємо фото · 12/150':'Preparing photos · 12/150');
 assert.equal(ctx.stageText({state:'queued'}),uk?'Очікує початку':'Waiting to start');
 assert.equal(ctx.stageText({state:'running',stage:'video'}),uk?'Створюємо відео':'Making the video');
 assert.equal(ctx.stageText({state:'running',stage:'music'}),uk?'Додаємо музику':'Adding music');
 // No estimate until the bar has moved for a while; then from the pace seen on this page.
 const r={state:'running',stage:'video',started:100,progress:.1};
 ctx.now=0;assert.equal(ctx.timeLeft(r),'');
 ctx.now=30000;assert.equal(ctx.timeLeft({...r,progress:.11}),'');
 ctx.now=60000;assert.equal(ctx.timeLeft({...r,progress:.3}),uk?'Приблизно 4 хв залишилося':'About 4 min left');
 ctx.now=70000;assert.equal(ctx.timeLeft({...r,progress:.95}),uk?'Залишилося менше хвилини':'Less than a minute left');
 // A new video starts a new estimate.
 ctx.now=80000;assert.equal(ctx.timeLeft({...r,started:200,progress:.01}),'');
 assert.match(ctx.exportProgress({state:'running',stage:'photos',step:1,steps:2,progress:.125}),/<progress max="1" value="0.125"><\/progress>[\s\S]*13%/);
});

for(const lang of ['en','uk']){
 test(lang+' the seven admin destinations keep direct links and contextual tools',()=>{
  const {ctx,html,links}=adminPage(lang);
  assert.deepEqual(Array.from(html.matchAll(/data-area="(\w+)"/g),m=>m[1]),
   ['overview','family','recognition','events','photos','shows','settings']);
  assert.equal(links.length,23);
  assert.equal(new Set(links.map(l=>l.dataset.tool)).size,23);
  for(const {dataset,href} of links){
   const url=new URL(href,'https://example.invalid/admin.html');
   ctx.location.hash=url.hash;
   vm.runInContext('reviewParams=new URLSearchParams('+JSON.stringify(url.search)+')',ctx);
   assert.equal(ctx.destination(),dataset.tool==='discover'?'people':dataset.tool);
  }
  for(const [hash,tool] of Object.entries({'#admin-old-photos':'dates','#admin-places':'homes','#admin-log':'history','#admin-years':'hidden','#admin-ready':'settings','#admin-tools':'tools','#unknown':'overview','#admin-pets':'pets'})){
   ctx.location.hash=hash;
   assert.equal(ctx.destination(),tool);
  }
  assert.equal(adminPage(lang,'?stack=s1').ctx.destination(),'stacks');
  assert.equal(adminPage(lang,'?people=guided').ctx.destination(),'people');
 });
 test(lang+' a saved face choice belongs to the exact group, filter and page',()=>{
  const {ctx}=adminPage(lang);
  const state={view:'focus',person:'anna',offset:1,card:{faces:[{id:'a'},{id:'b'}]}};
  assert.ok(ctx.resumeCard(state,JSON.parse(JSON.stringify(state))));
  for(const change of [{view:'later'},{offset:0},{person:'ben'},{card:{faces:[{id:'b'}]}},{card:null}]){
   assert.equal(ctx.resumeCard(state,{...state,...change}),false);
  }
 });
}

for(const lang of ['en','uk']){
 test(lang+' hidden reason filters count distinct photos and preserve event membership',()=>{
  const {ctx}=adminPage(lang);
  const event={id:'a',photos:[{id:'p',reasons:['manual','documents','manual']},{id:'q',reasons:['documents']}]};
  const years=[{year:'2024',events:[event,{id:'b',photos:[{id:'r'},{id:'s',reasons:[]}]}]}];
  const {shown,counts}=ctx.hiddenView(years,'manual');
  assert.equal(counts.get('manual'),1);
  assert.equal(counts.get('documents'),2);
  assert.equal(counts.get('all'),4);
  assert.equal(counts.get('unknown'),2);
  assert.equal(shown[0].events.length,1);
  assert.equal(shown[0].photos,1);
  assert.equal(shown[0].events[0].photos[0].id,'p');
  assert.equal(event.photos.length,2);
  assert.equal(ctx.hiddenView(years,'nudity').shown.length,0);
  assert.equal(ctx.hiddenView(years,'all').shown[0].photos,4);
 });
}

for(const lang of ['en','uk']){
 test(lang+' deferring a pet suggestion is not a negative label',()=>{
  const {html}=adminPage(lang);
  const label=html.match(/id="pet-skip"[^>]+title="([^"]+)">([^<]+)<\/button>/);
  assert.equal(label[1],lang==='uk'?'Відкласти без вибору імені':'Set aside without assigning a name');
  assert.ok(html.includes('id="pet-skipped-list" hidden><summary>'+label[2]+'</summary>'));
 });
 test(lang+' comparison needs an independent visible confirmed crop for the proposed name',()=>{
  const {ctx}=adminPage(lang);
  const card={member:'alex',faces:[{id:'4'}]};
  const page={view:'confirmed',member:'alex',photos:[{face:3,crop:'a',hidden:true},{face:4,crop:'b'},{thumb:'c'},{face:5,crop:'d'}]};
  assert.equal(ctx.comparisonPhoto(page,card).crop,'d');
  assert.equal(ctx.comparisonPhoto({...page,view:'found'},card),null);
  assert.equal(ctx.comparisonPhoto({...page,member:'other'},card),null);
  assert.equal(ctx.comparisonPhoto({...page,photos:page.photos.slice(0,3)},card),null);
 });
}

for(const lang of ['en','uk']){
 test(lang+' event links show the actual date once and keep it searchable',()=>{
  const {ctx}=adminPage(lang);
  const event={id:'a',titleSource:'auto',start:'2025-03-01',photos:[{id:'p'}]};
  const row=fields=>ctx.indexEvents([{...event,...fields}])[0];
  for(const [title,end] of [['1 March 2025','2025-03-01'],['1–3 March 2025','2025-03-03'],
   ['1 March — 2 April 2025','2025-04-02'],['1 March 2025 — 2 January 2026','2026-01-02']]){
   const item=row({title:'Hill · '+title,end});
   assert.equal(item.subtitle,'');
   assert.match(item.date,/2025/);
   assert.ok(item.title.endsWith('2025')||item.title.endsWith('2026'));
  }
  const changed=row({title:'Hill · 2 March 2025',titleSource:'person'});
  assert.equal(changed.title,'Hill · 2 March 2025');
  assert.equal(changed.subtitle,changed.date);
  assert.ok(row({title:'Hill'}).subtitle);
 });
 test(lang+' event lookup keeps simultaneous cards separate and excludes hidden items',()=>{
  const {ctx}=adminPage(lang);
  const event={id:'a',title:'Spring',start:'2025-03-01',photos:[{id:'p'},{id:'q'}],hiddenPhotos:['p']};
  const rows=ctx.indexEvents([event,{...event,id:'b',kind:'trip',shortTrip:true},
   {...event,id:'c',deleted:true},{...event,id:'d',hiddenPhotos:['p','q']}]);
  assert.equal(rows.length,2);
  assert.equal(rows[0].count,1);
  assert.equal(rows[1].kind,lang==='uk'?'Коротка подорож':'Short trip');
  assert.match(ctx.stackLink({event:'a b',date:event.start}),/year=2025#event=a%20b/);
  assert.match(ctx.stackLink({event:'a b',date:''}),/year=unknown#event=a%20b/);
 });
}

for(const lang of ['en','uk']){
 test(lang+' the activity log links to tools without inventing an undo',()=>{
  const {ctx}=adminPage(lang);
  assert.match(ctx.activityLink('dates-apply'),/href="#admin-dates"/);
  assert.match(ctx.activityLink('person-confirm'),/href="\?people=1"/);
  assert.equal(ctx.activityLink('delete'),'');
  assert.equal(ctx.activityLink('login'),'');
 });
}

for(const lang of ['en','uk'])test(lang+' leaving an edited form protects only unsaved changes',()=>{
 const {ctx}=adminPage(lang);
 const rows=[{name:'homeLat',type:'text',value:'12.75'},{name:'weeklyHomeGroups',type:'checkbox',checked:true}];
 ctx.document.querySelectorAll=()=>rows;
 vm.runInContext("activeTool='homes'",ctx);
 ctx.rememberForm('homes');
 assert.equal(ctx.formDraft(),false);
 rows[0].value='-2.25';
 assert.equal(ctx.formDraft(),true);
 ctx.rememberForm('homes');
 assert.equal(ctx.formDraft(),false);
 rows[1].checked=false;
 assert.equal(ctx.formDraft(),true);
 vm.runInContext("activeTool='music'",ctx);
 const track={type:'text',value:'New track',defaultValue:''},file={type:'file',files:[]};
 ctx.document.querySelectorAll=()=>[track,file];
 assert.equal(ctx.formDraft(),true);
 track.value='';
 assert.equal(ctx.formDraft(),false);
 file.files=[{}];
 assert.equal(ctx.formDraft(),true);
 vm.runInContext("activeTool='history'",ctx);
 assert.equal(ctx.formDraft(),false);
});

for(const lang of ['en','uk'])test(lang+' highlight visibility and single undo explain who can see the edit',()=>{
 const {ctx}=adminPage(lang),uk=lang==='uk';
 const src=fs.readFileSync('dist/'+(uk?'highlight-editor.uk.js':'highlight-editor.js'),'utf8');
 const block=src.slice(src.indexOf(' const audience='),src.indexOf(' const field='));
 vm.runInNewContext(block+';this.audience=audience;this.undoLabel=undoLabel',ctx);
 assert.match(ctx.audience(null),uk?/лише адміністратори/:/Only administrators/);
 assert.match(ctx.audience({state:'approved'}),uk?/Родина бачить/:/family sees/);
 assert.match(ctx.audience({state:'approved',pending:true}),uk?/останню затверджену/:/last approved/);
 assert.match(ctx.undoLabel({undo:'remove'}),uk?/вилучено фото/:/photo removed/);
 assert.match(ctx.undoLabel({undo:'unpublish'}),uk?/приховано від родини/:/hidden from the family/);
 assert.ok(src.includes(uk?'Приховати від родини':'Hide from the family'));
 assert.ok(src.includes(uk?'Затвердити для альбому й телевізора':'Approve for the album and TV'));
});
