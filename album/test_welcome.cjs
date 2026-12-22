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
  assert.match(w.node('#welcome-rows').innerHTML,uk?/Українська|необов’язково/:/\(optional\)/);
  const row=(kind,en,ukName)=>({dataset:{kind},querySelectorAll:()=>[{dataset:{language:'en'},value:en},{dataset:{language:'uk'},value:ukName}]});
  let rows=[row('person','','Лія')];
  w.node('#welcome-rows').querySelectorAll=()=>rows;
  await w.submit('people');
  assert.match(w.node('#welcome-error').textContent,uk?/основною мовою/:/main language/);assert.equal(w.sent.length,0);
  rows=[row('person','Lia','Лія'),row('person',' ',''),row('pet','Rex','')];
  await w.submit('people');
  const [url,body]=w.sent.pop();
  assert.equal(url,'/api/admin/members');assert.equal(body.revision,'r1');
  assert.deepEqual(body.members.map(({id,...m})=>m),[{name:{en:'Lia',uk:'Лія'},aliases:[],group:'family'},{name:{en:'Rex'},aliases:[],kind:'pet',group:'pets'}]);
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
