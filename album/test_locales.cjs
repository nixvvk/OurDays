const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
function load(lang,saved=null,path='/',query='?year=2004',hash='#event=example'){
 const calls=[],picker={};const ctx={window:{},document:{documentElement:{lang},querySelector:()=>picker},location:{pathname:path,search:query,hash,replace:u=>calls.push(u),assign:u=>calls.push(u)},localStorage:{getItem:()=>saved,setItem:(k,v)=>calls.push([k,v])},Intl};
 vm.createContext(ctx);for(const name of ['locale-data.js','locale.js'])vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),ctx);return {L:ctx.window.Locale,picker,calls};
}
test('English default and Ukrainian plural rules',()=>{const en=load('en').L,uk=load('uk').L;assert.equal(en.count(1,'photo'),'1 photo');assert.equal(en.count(21,'event'),'21 events');assert.equal(uk.count(21,'event'),'21 подія');assert.equal(uk.count(12,'event'),'12 подій');assert.equal(en.member('anna'),'Anna');assert.equal(uk.member('anna'),'Анна');});
test('Switch and saved preference preserve deep link and year',()=>{const a=load('en');assert.equal(a.calls.length,0);a.picker.value='uk';a.picker.onchange();assert.equal(a.calls[1],'/uk.html?year=2004#event=example');const b=load('en','uk','/upload.html');assert.equal(b.calls[0],'/upload-uk.html?year=2004#event=example');const c=load('uk');c.picker.value='en';c.picker.onchange();assert.equal(c.calls[1],'/?year=2004#event=example');});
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
function adminPage(lang,search=''){
 const html=fs.readFileSync(lang==='uk'?'dist/admin-uk.html':'dist/admin.html','utf8');
 const links=Array.from(html.matchAll(/href="([^"]+)" data-tool="([^"]+)"/g),
  ([,href,tool])=>({dataset:{tool},href}));
 const document={
  addEventListener(){},querySelector(){return {addEventListener(){}}},
  querySelectorAll(selector){return selector==='[data-tool]'?links:[]}
 };
 const ctx={document,Locale:load(lang).L,window:{addEventListener(){}},location:{hash:'',search},URLSearchParams,
  fetch:async()=>({ok:true,json:async()=>({configured:false})})};
 vm.runInNewContext(fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8'),ctx);
 return {ctx,html,links};
}
for(const lang of ['en','uk']){
 test(lang+' confirmations cancel safely and resist duplicate submits',async()=>{
  const {ctx,links,html}=adminPage(lang);
  assert.match(html,/id="admin-confirm" aria-labelledby="confirm-title" aria-describedby="confirm-text"/);
  assert.match(html,/id="confirm-cancel" type="button" autofocus/);
  assert.doesNotMatch(fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8'),/\bconfirm\s*\(/);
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
 test(lang+' admin prioritizes privacy and unpublished photos before routine tasks',()=>{
  const {carePlan}=adminPage(lang).ctx;
  const library={totalPhotos:4}, inbox={review:1,held:{copy:0,frame:1,unsure:2},people:9000};
  const groups={available:true,compact:{},open:3};
  const copy={folder:'test',last:{ok:true},running:false};
  const plan=()=>carePlan(library,inbox,groups,copy);
  assert.equal(plan().next.key,'held');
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
  inputs[0].checked=false;
  ctx.updatePeopleSelection();
  assert.equal(field('#people-ruleout').hidden,true);
  inputs[1].checked=false;
  ctx.updatePeopleSelection();
  assert.equal(field('#people-ruleout').hidden,false);
  assert.equal(reject.disabled,false);
  assert.equal(confirm.disabled,true);
  assert.equal(field('#people-all').hidden,false);
  photos[0].ready='no';
  ctx.updatePeopleSelection();
  assert.equal(reject.disabled,true);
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
  assert.match(html,/data-queue="next"/);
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
  assert.equal(field('#round-title').textContent,lang==='uk'?'Усе готово':'You’re all set');
  assert.equal(field('#round-open').className,'primary');
  assert.equal(field('#round-advance').hidden,false);
  assert.match(field('#round-advance').textContent,/4$/);
  Object.assign(guided,{number:5,more:false});
  ctx.drawRound(state);
  assert.equal(field('#round-advance').hidden,true);
  state.view='next';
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
  const plan=()=>ctx.carePlan({totalPhotos:20},inbox,groups,{folder:'test',last:{ok:true}});
  assert.deepEqual(Array.from(plan().rows,r=>r.key).slice(0,5),['held','people','series','covers','discover']);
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
}
