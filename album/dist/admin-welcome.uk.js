// The welcome page: after the first sign-in to a new album it asks for the album's name, the people and pets,
// and the home town. Every step saves at once and can be skipped. It uses the same routes as Album settings,
// Family and Events & trips, where everything can be changed later.
// Loaded before admin.js, whose $, api, esc, load and other helpers it uses once the page runs.
const Welcome=(()=>{
 const KEY='ourdays-welcome',STEPS=['name','people','home'];
 let over=false,step='',site=null,place=null,asked=0,timer=0;
 // This browser remembers where the person was, so a restart in the middle continues at the same step.
 const recall=()=>{try{return localStorage.getItem(KEY)||''}catch{return ''}};
 const remember=value=>{try{if(value)localStorage.setItem(KEY,value);else localStorage.removeItem(KEY)}catch{}};
 const box=()=>$('#admin-welcome');
 const form=name=>$('#welcome-'+name);
 function restart(){over=false;remember('')}
 // Nobody has set this album up: no people, no homes, and the name it started with.
 async function untouched(){
  const live=window.AlbumSettings;
  if(!live||live.members?.length)return false;
  const names=await api('/api/admin/settings');
  if(JSON.stringify(names.site.title)!==JSON.stringify(names.base.title))return false;
  const homes=await api('/api/admin/homes');
  return homes.available!==false&&!homes.homes?.length;
 }
 // True while the welcome page is shown instead of the administrator's tools.
 async function open(){
  if(over)return false;
  if(step)return true;
  const saved=recall();
  if(saved==='done'){over=true;return false}
  try{
   if(!STEPS.includes(saved)&&!await untouched()){over=true;return false}
   site=(await api('/api/admin/settings')).site;
  }catch{return false}
  $('#admin-workspace').classList.add('welcoming');
  box().hidden=false;
  for(const name of STEPS)form(name).onsubmit=ev=>{ev.preventDefault();submit(name)};
  for(const button of box().querySelectorAll('[data-welcome-skip]'))button.onclick=()=>next();
  $('#welcome-add-person').onclick=()=>addRow('person');
  $('#welcome-add-pet').onclick=()=>addRow('pet');
  $('#welcome-rows').onclick=ev=>{const btn=ev.target?.closest?.('[data-welcome-remove]');if(btn)btn.closest('fieldset')?.remove()};
  $('#welcome-town').oninput=()=>{place=null;clearTimeout(timer);timer=setTimeout(find,200)};
  show(STEPS.includes(saved)?saved:'name');
  return true;
 }
 function show(name){
  step=name;remember(name);
  $('#welcome-step').textContent=`Крок ${STEPS.indexOf(name)+1} з ${STEPS.length}`;
  for(const other of STEPS)form(other).hidden=other!==name;
  $('#welcome-error').textContent='';
  if(name==='name'){
   const langs=[...site.languages].sort((a,b)=>(b===Locale.lang)-(a===Locale.lang));
   $('#welcome-names').innerHTML=langs.map(l=>`<label>${esc(languageNames[l]||l)}<input name="${esc(l)}" lang="${esc(l)}" maxlength="60" value="${esc(site.title[l]||'')}"${langs.length===1?' required':''}></label>`).join('');
  }
  if(name==='people'&&!$('#welcome-rows').children.length)addRow('person');
  form(name).querySelector('input')?.focus();
 }
 async function next(){
  const name=STEPS[STEPS.indexOf(step)+1];
  if(name)return show(name);
  over=true;step='';remember('done');
  box().hidden=true;$('#admin-workspace').classList.remove('welcoming');
  await load();
 }
 function addRow(kind){
  const pet=kind==='pet';
  const langs=[...site.languages].sort((a,b)=>(b===Locale.lang)-(a===Locale.lang));
  const label=l=>l==='en'?'Ім’я англійською':l==='uk'?'Ім’я українською':'Ім’я · '+(languageNames[l]||l);
  const canRemove=$('#welcome-rows').children.length>0;
  $('#welcome-rows').insertAdjacentHTML('beforeend',`<fieldset data-kind="${kind}"><legend>${pet?'Улюбленець':'Людина'}</legend>`+
   (canRemove?'<button type="button" class="text-button welcome-remove" data-welcome-remove>Вилучити</button>':'')+
   langs.map((l,i)=>`<label>${esc(label(l))}${i?' (необов’язково)':''}<input data-language="${esc(l)}" lang="${esc(l)}" maxlength="40" autocomplete="off"></label>`).join('')+'</fieldset>');
  $('#welcome-rows').lastElementChild?.querySelector('input')?.focus();
 }
 async function submit(name){
  const error=$('#welcome-error'),button=form(name).querySelector('[type=submit]');
  error.textContent='';button.disabled=true;
  try{await {name:saveName,people:savePeople,home:saveHome}[name]();await next()}
  catch(err){error.textContent=err.message}
  finally{button.disabled=false}
 }
 async function saveName(){
  const title=Object.fromEntries(site.languages.map(l=>[l,form('name').elements[l].value]));
  site=(await api('/api/admin/settings',{title})).site;
  if(window.AlbumSettings&&window.SiteSettings){Object.assign(window.AlbumSettings.site,site);window.SiteSettings.apply(document,window.AlbumSettings)}
 }
 async function savePeople(){
  const main=site.sourceLanguage,added=[];
  for(const row of $('#welcome-rows').querySelectorAll('fieldset')){
   const name=Object.fromEntries([...row.querySelectorAll('input')].map(i=>[i.dataset.language,i.value.trim()]).filter(([,v])=>v));
   if(!Object.keys(name).length)continue;
   added.push({name,pet:row.dataset.kind==='pet'});
  }
  if(!added.length)return;
  const family=await api('/api/admin/members'),taken=new Set(family.members.map(m=>m.id));
  const members=family.members.map(({use,counts,linked,...m})=>m);
  for(const {name,pet} of added){
   const id=suggestedCode(name[main]||Object.values(name)[0],taken);taken.add(id);
   members.push({id,name,aliases:[],...(pet?{kind:'pet',group:'pets'}:{group:'family'})});
  }
  const saved=await api('/api/admin/members',{members,revision:family.revision});
  if(window.AlbumSettings)window.AlbumSettings.members=saved.members.map(({use,birthday,...m})=>m);
  $('#welcome-rows').replaceChildren();
 }
 async function find(){
  const text=$('#welcome-town').value.trim(),mine=++asked,list=$('#welcome-places');
  let places=[];
  if(text.length>1)try{places=(await api('/api/admin/places?q='+encodeURIComponent(text))).places||[]}catch{}
  if(mine!==asked)return;
  list.innerHTML=places.map((p,i)=>`<li><button type="button" data-place="${i}">${esc(homePlaceLabel(p))}</button></li>`).join('');
  $('#welcome-found').textContent=text.length>1&&!places.length?'Такого місця немає у списку альбому. Спробуйте більше місто поруч.':'';
  for(const button of list.querySelectorAll('button'))button.onclick=()=>{
   place=places[+button.dataset.place];asked++;
   $('#welcome-town').value=homePlaceLabel(place);list.replaceChildren();
   form('home').querySelector('[type=submit]').focus();
  };
 }
 async function saveHome(){
  if(!$('#welcome-town').value.trim())return;
  if(!place)throw Error('Виберіть своє місто зі списку.');
  const now=await api('/api/admin/homes');
  if(now.homes?.length)return;
  const {awayKm,bridgeKm,weeklyHomeGroups}=now.grouping,grouping={awayKm,bridgeKm,weeklyHomeGroups};
  const homes=[{id:'home-1',name:'Дім',place:homePlaceLabel(place),lat:place.lat,lon:place.lon,from:null,until:null}];
  const plan=await api('/api/admin/homes/preview',{homes,grouping});
  // Photos are here already and would change events: that needs the preview of Events & trips, not a welcome page.
  if(plan.moved||plan.pending?.length)throw Error('Через це місце фото перейшли б до інших подій. Пропустіть цей крок і вкажіть дім у розділі «Події та поїздки», де спершу видно зміни.');
  await api('/api/admin/homes/apply',{homes,grouping,ticket:plan.ticket});
 }
 return {open,restart};
})();
