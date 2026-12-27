'use strict';
const $=s=>document.querySelector(s);
const readOnly=document.documentElement.dataset.readOnly==='true';
let canEdit=!readOnly,canRemovePhotos=!readOnly,canRemoveEvents=false,editDeleted=false,editHidden=new Set(),savedHidden=new Set(),sharedEdits={},sharedEditError='';
const months=['Січень','Лютий','Березень','Квітень','Травень','Червень','Липень','Серпень','Вересень','Жовтень','Листопад','Грудень'];
let storageRef=null;try{storageRef=localStorage}catch{}
const initialPrefs=FamilyFilter.readPrefs(storageRef);
const groupLabels={family:'Сім’я',relatives:'Родичі',friends:'Друзі',pets:'Тварини'};
const state={eventRedirects:{},events:[],years:[],year:'2026',kind:'all',fav:false,query:'',mode:'album',place:'all',current:null,lightPhotos:[],lightIndex:0,world:null,prefs:initialPrefs,family:FamilyFilter.selectedFromPrefs(initialPrefs),match:'groups',fromLink:false,expandedGroups:new Set(),loading:false};
const esc=x=>String(x??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'),cssAttr=x=>String(x??'').replace(/["\\]/g,'\\$&');
const txt=x=>esc(Locale.content(x));
const editValue=(e,k)=>k==='title'?Locale.eventTitle(e):Locale.content(e[k]||'');
const yearLabel=y=>AlbumCore.yearLabel(y,window.AlbumSettings,Locale.lang);
const fmt=(d,prec)=>AlbumCore.formatDate(d,prec,Locale.locale);
const photoDayKey=p=>{const prec=AlbumCore.datePrecision(p);if(prec==='unknown')return '';if(prec==='year')return String(p.date||'').slice(0,4);return String(p.date||'').slice(0,10)};
const photoDateLabel=p=>fmt(p.date,AlbumCore.datePrecision(p));
const photoFullDate=p=>{const prec=AlbumCore.datePrecision(p);if(prec==='unknown')return '';if(prec==='year')return String(p.date||'').slice(0,4);const d=fmt(p.date,'exact');return d?`${d} ${String(p.date||'').slice(0,4)}`:''};
const range=e=>AlbumCore.formatRange(e,Locale.locale);
const heroDate=e=>{const d=range(e);if(!d)return '';if(AlbumCore.datePrecision(e)!=='exact')return d;const sy=String(e.start||'').slice(0,4),ey=String(e.end||e.start||'').slice(0,4);return sy&&sy===ey?`${d} · ${sy}`:d};
// Hearts the family set: photo id -> year of its event. null until the home server answers; the heart and the filter stay off then.
let favourites=null,hearts=null,favouritesChanged=false,canDownload=false;
const heart='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.6a4.3 4.3 0 0 1 7.5 2.7c0 5.6-7.5 10.2-7.5 10.2z"/></svg>';
const favMark=p=>favourites?.has(p.id)?`<span class="fav-mark" title="В улюблених">${heart}</span>`:'';
const activePrefs=()=>state.match==='groups'&&!state.fromLink?state.prefs:null;
const visible=e=>{const p=AlbumCore.visible(e,state.family,state.place,state.match,activePrefs());return state.fav&&favourites?p.filter(x=>favourites.has(x.id)):p};
const cover=e=>{const p=visible(e);return p.find(p=>p.id===e.cover)||p.find(p=>!AlbumVideo.is(p))||p[0]};
const familyIsAll=()=>state.family.length===FamilyFilter.members.length;
const plural=(n,a,b,c)=>n%10===1&&n%100!==11?a:n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?b:c;
const itemCount=items=>AlbumCore.itemWords(items,Locale.lang);
const eventCount=n=>Locale.count(n,'event');
const mobileLayout=matchMedia('(max-width:580px)');$('#filters-panel').open=!mobileLayout.matches;mobileLayout.addEventListener('change',()=>$('#filters-panel').open=!mobileLayout.matches);
let toastTimer,loadVersion=0,worldPromise=null,searchTimer,suppressGroupClickUntil=0;
const yearCache=new Map(),eventPositions=new Map();
function toast(msg){$('#toast').textContent=msg;$('#toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),3500)}
function syncURL(push=false){const url=location.pathname+AlbumCore.searchState(state);if(location.search!==AlbumCore.searchState(state)||location.hash)history[push?'pushState':'replaceState'](null,'',url)}
function matchesNonPeople(e){const q=state.query.toLocaleLowerCase(Locale.locale);const pics=FamilyFilter.unhidden(e).filter(p=>(state.place==='all'||AlbumCore.photoCountry(p,e)===state.place)&&(!state.fav||!favourites||favourites.has(p.id)));return pics.length>0&&((state.kind==='all'&&!e.shortTrip)||e.kind===state.kind)&&`${Locale.eventTitle(e)} ${Locale.content(e.place)} ${Locale.content(e.notes)} ${e.photos.flatMap(p=>[p.place||'',p.country||'',...(p.people||[]),...(p.selections||[])]).join(' ')}`.toLocaleLowerCase(Locale.locale).includes(q)}
function filtered(){const q=state.query.toLocaleLowerCase(Locale.locale);return state.events.filter(e=>visible(e).length&&((state.kind==='all'&&!e.shortTrip)||e.kind===state.kind)&&`${Locale.eventTitle(e)} ${Locale.content(e.place)} ${Locale.content(e.notes)} ${e.photos.flatMap(p=>[p.place||'',p.country||'',...(p.people||[]),...(p.selections||[])]).join(' ')}`.toLocaleLowerCase(Locale.locale).includes(q))}
// Only attach network URLs when a picture is visible or close to the viewport.
let imageObserver;
const placeholder='data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=';
function imageHTML(photo,alt,kind='card'){
 const thumb=photo.thumb||photo.src,preview=photo.preview||photo.src;
 const source=kind==='tile'?thumb:preview;
 const width=Number(photo.width)||1280,height=Number(photo.height)||960,longest=Math.max(width,height);
 // 'whole' shows the uncropped preview only: thumbnails are square crops, so they are left out of its choices.
 const candidates=kind!=='whole'&&photo.preview&&photo.thumb?[...new Map([[Math.round(width*Math.min(1,400/longest)),thumb],[Math.round(width*Math.min(1,800/longest)),preview],[width,photo.src]]).entries()].map(([w,url])=>`${url} ${w}w`).join(', '):'';
 const sizes=kind==='tile'?'(max-width:580px) 46vw, (max-width:850px) 44vw, 320px':'(max-width:580px) 90vw, (max-width:1000px) 75vw, 1000px';
 return `<img class="deferred-image" src="${placeholder}" data-src="${esc(source)}" ${candidates?`data-srcset="${esc(candidates)}" sizes="${sizes}"`:''} width="${width}" height="${height}"${Array.isArray(photo.focus)?` data-focus="${Number(photo.focus[0])||0},${Number(photo.focus[1])||0}"`:''} loading="lazy" decoding="async" alt="${esc(alt)}">`;
}
// A photo cropped to its card or tile keeps its faces: the crop is held where the photo's focus is (see AlbumCore.cropPosition).
function placeCrop(img){
 if(getComputedStyle(img).objectFit!=='cover')return;
 const box=img.getBoundingClientRect(),w=Number(img.getAttribute('width')),h=Number(img.getAttribute('height'));
 if(!box.width||!box.height||!w||!h)return;
 const cover=img.closest('.cover-wrap,.event-hero');
 const focus=img.dataset.focus?img.dataset.focus.split(',').map(Number):cover&&!img.dataset.src?AlbumCore.coverFocus(img):null;
 const [x,y]=AlbumCore.cropPosition(w/h,box.width/box.height,focus);
 img.style.objectPosition=`${(x*100).toFixed(1)}% ${(y*100).toFixed(1)}%`;
}
function observeImages(){
 if(!imageObserver)imageObserver=new IntersectionObserver(entries=>{for(const entry of entries){if(!entry.isIntersecting)continue;const img=entry.target;imageObserver.unobserve(img);placeCrop(img);if(img.dataset.srcset){img.srcset=img.dataset.srcset;delete img.dataset.srcset}img.onload=()=>{if(!img.dataset.focus&&img.closest('.cover-wrap,.event-hero'))placeCrop(img);img.classList.add('loaded')};img.onerror=()=>{img.classList.add('image-error');img.alt='Не вдалося завантажити фото. Відкрийте його ще раз.'};img.src=img.dataset.src;delete img.dataset.src;}},{rootMargin:'220px 0px',threshold:.01});
 document.querySelectorAll('img[data-src]').forEach(img=>imageObserver.observe(img));
}
function yearEdges(){
 const bar=$('#year-nav');
 bar.classList.toggle('more-left',bar.scrollLeft>1);
 bar.classList.toggle('more-right',bar.scrollLeft+bar.clientWidth<bar.scrollWidth-1);
}
$('#year-nav').onscroll=yearEdges;
window.addEventListener('resize',yearEdges);
function renderNavigation(){
 const years=AlbumCore.navigationYears(state.years);
 $('#year').innerHTML=years.map(y=>`<option value="${esc(y.year)}">${esc(yearLabel(y.year))}</option>`).join('');
 $('#year').value=state.year;
 $('#year-nav').innerHTML=years.map(y=>{const {count:n,words}=AlbumCore.yearWords(y,[state.family,state.place,state.match,activePrefs()],state.fav&&hearts,Locale.lang);return `<button data-year="${esc(y.year)}" aria-current="${y.year===state.year?'date':'false'}" ${!n?'class="year-empty"':''}>${esc(yearLabel(y.year))}<small>${words}</small></button>`}).join('');
 const active=$('#year-nav [aria-current="date"]'),nav=$('#year-nav');if(active)nav.scrollLeft=Math.max(0,active.offsetLeft-nav.offsetLeft-(nav.clientWidth-active.offsetWidth)/2);
 yearEdges();
 const index=state.years.findIndex(y=>y.year===state.year);$('#newer-year').disabled=index<=0;$('#older-year').disabled=index>=state.years.length-1;
 document.querySelectorAll('[data-year]').forEach(b=>b.onclick=()=>changeYear(b.dataset.year));
 const places=new Map();for(const y of state.years)for(const name of Object.keys(y.places||{}))places.set(name,(places.get(name)||0)+AlbumCore.countYear(y,state.family,name,state.match,activePrefs()));
 if(state.place!=='all'&&!places.has(state.place))places.set(state.place,0);
 $('#place-select').innerHTML='<option value="all">Усі місця</option>'+[...places].sort((a,b)=>Locale.content(a[0]).localeCompare(Locale.content(b[0]),Locale.locale)).map(([name,n])=>`<option value="${esc(name)}">${txt(name)} · ${n}</option>`).join('');$('#place-select').value=state.place;$('#clear-place').hidden=state.place==='all';
}
function render(){
 imageObserver?.disconnect();
 const list=filtered();
 $('#year-stats').textContent=`${eventCount(list.length)} · ${itemCount(list.flatMap(visible))}`;
 renderNavigation();renderFamily(list);
 const groups=new Map();for(const e of list){const m=AlbumCore.groupKey(e);if(!groups.has(m))groups.set(m,[]);groups.get(m).push(e)}
 const groupLinkLabel=m=>m==='unknown'?esc(yearLabel(AlbumCore.UNKNOWN_YEAR)):m==='year'?esc(state.year):months[m];
 const groupHeading=m=>m==='unknown'?esc(yearLabel(AlbumCore.UNKNOWN_YEAR)):m==='year'?esc(state.year):`${months[m]} <small>${esc(state.year)}</small>`;
 $('#months').innerHTML=[...groups].map(([m])=>`<a href="#month-${esc(m)}">${groupLinkLabel(m)}</a>`).join('');
 $('#months').querySelectorAll('a').forEach(link=>link.onclick=e=>{e.preventDefault();document.querySelector(link.getAttribute('href'))?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'})});
 const hiddenByPeople=!list.length&&!state.fav&&state.events.some(matchesNonPeople);
 $('#timeline').innerHTML=list.length?(state.fav&&canDownload?'<p class="fav-download"><button class="text-button download-button" id="download-favourites"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 19.5h14"/></svg><span>Завантажити улюблене</span></button></p>':'')+[...groups].map(([m,events],gi)=>`<section class="month-section" id="month-${esc(m)}"><div class="month-heading"><h2>${groupHeading(m)}</h2><span>${eventCount(events.length)}</span></div><div class="event-grid">${events.map((e,i)=>card(e,gi===0&&i===0||events.length===1)).join('')}</div></section>`).join(''):`<div class="empty"><p class="eyebrow">НАШ АЛЬБОМ · ${esc(yearLabel(state.year))}</p><h2>${state.fav?'Тут ще немає улюблених':'Поки немає відповідних знімків'}</h2><p class="muted">${state.fav?'Відкрийте фото й натисніть сердечко, щоб додати його.':hiddenByPeople?'Деякі фото цього року приховані поточним фільтром людей.':state.family.length?'Змініть рік, місце або вибір членів родини.':'Виберіть хоча б одного члена родини.'}</p><div class="empty-actions">${hiddenByPeople?'<button class="primary first-photos" id="show-added-photos">Показати додані фото</button>':''}<button class="text-button" id="reset-filters">Скинути фільтри</button></div></div>`;
 $('#show-added-photos')?.addEventListener('click',()=>{state.family=FamilyFilter.all();state.fromLink=true;syncURL(true);render()});
 $('#reset-filters')?.addEventListener('click',resetFilters);
 $('#download-favourites')?.addEventListener('click',e=>AlbumDownload.start(list.flatMap(shownPhotos),`Улюблені ${yearLabel(state.year)}`,e.currentTarget,toast));
 document.querySelectorAll('[data-event]').forEach(b=>b.onclick=()=>openEvent(b.dataset.event));
 window.OnThisDay?.render();applyMode();observeImages();
}
function groupSummaryText(chosen){
 const groups=FamilyFilter.nonEmptyGroups();
 const parts=[];
 let allOn=true;
 for(const g of groups){
  const list=FamilyFilter.groupMembers(g),on=list.filter(m=>chosen.has(m.id)).length;
  if(on<list.length)allOn=false;
  if(on===list.length)parts.push(groupLabels[g]);
  else if(on>0)parts.push(`${groupLabels[g]} (${on} із ${list.length})`);
 }
 if(allOn)return 'Усі';
 return parts.length?parts.join(', '):'Жодної групи людей';
}
function renderFamily(list){
 document.querySelectorAll('[data-match]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.match===state.match)));
 const chosen=new Set(state.family),named=Object.fromEntries(FamilyFilter.members.map(m=>[m.id,[]]));
 for(const e of state.events)for(const p of FamilyFilter.unhidden(e))for(const id of FamilyFilter.people(p))named[id].push(p);
 const peopleSummary=state.match==='groups'?groupSummaryText(chosen):(familyIsAll()?(state.match==='all'?'Уся родина разом':'Уся родина'):FamilyFilter.members.filter(m=>chosen.has(m.id)).map(m=>m.label).join(' + ')||'Нікого не вибрано');
 $('#filters-summary').textContent='Фільтри · '+peopleSummary+(state.place==='all'?'':' · '+Locale.content(state.place))+(state.query?' · Пошук':'');
 const groupsEl=$('#family-groups'),nonEmpty=FamilyFilter.nonEmptyGroups();
 if(groupsEl){
  groupsEl.innerHTML=nonEmpty.map(g=>{
   const members=FamilyFilter.groupMembers(g),on=members.filter(m=>chosen.has(m.id)).length;
   const st=on===0?'off':on===members.length?'on':'partial';
   const pressed=st==='on'?'true':st==='partial'?'mixed':'false';
   const expanded=state.expandedGroups.has(g);
   const mark=st==='on'?'✓':st==='partial'?'◐':'+';
   const part=st==='partial'?` <span class="group-partial">${on} із ${members.length}</span>`:'';
   return `<span class="family-group is-${st}"><button type="button" class="family-group-toggle" data-group="${esc(g)}" aria-pressed="${pressed}"><span class="member-check" aria-hidden="true">${mark}</span>${groupLabels[g]}${part}</button><button type="button" class="family-group-expand" data-group-expand="${esc(g)}" aria-expanded="${expanded}" aria-label="Вибрати людей у групі ${groupLabels[g]}" title="Вибрати людей у групі ${groupLabels[g]}">${expanded?'▴':'▾'}</button></span>`;
  }).join('')+(state.fromLink?'<button type="button" class="text-button saved-filter-reset" id="return-saved-filter">Повернути мій фільтр</button>':'');
  groupsEl.hidden=!nonEmpty.length;
 }
 const shownGroups=state.expandedGroups.size?nonEmpty.filter(g=>state.expandedGroups.has(g)):(state.match==='groups'?[]:nonEmpty);
 const shownMembers=shownGroups.flatMap(g=>FamilyFilter.groupMembers(g));
 const membersEl=$('#family-members');
 membersEl.innerHTML=shownMembers.map(m=>`<button class="family-member" data-member="${esc(m.id)}" aria-pressed="${chosen.has(m.id)}" aria-label="${esc(m.label)}" title="${esc(m.label)} · ${esc(yearLabel(state.year))}: ${itemCount(named[m.id])}"><span class="member-check" aria-hidden="true">${chosen.has(m.id)?'✓':'+'}</span>${esc(m.label)}<span class="member-count" aria-hidden="true">${named[m.id].length}</span></button>`).join('');
 membersEl.hidden=!shownMembers.length;
 $('#family-hint').textContent=state.match==='groups'?(state.family.length?'Фото приховується, лише коли всі позначені на ньому люди вимкнені. Фото без позначок людей залишаються видимими.':'Усі групи людей вимкнено. Показано лише фото без позначок людей.'):(!state.family.length?'Виберіть тих, кого хочете бачити в кадрі.':state.match==='all'?'Усі вибрані разом, без інших позначених членів родини. За позначками з медіатеки.':'Лише фото хоча б з однією вибраною людиною. Інші люди теж можуть бути в кадрі.');
 const modeLabel=state.match==='groups'?'За групами':state.match==='all'?'Усі разом':'Лише вибрані';
 $('#filter-results').textContent=`${modeLabel} · ${eventCount(list.length)} · ${itemCount(list.flatMap(visible))}`;
 $('#select-family').disabled=familyIsAll()&&!state.fromLink;
 document.querySelectorAll('[data-group]').forEach(b=>{
  let holdTimer=0,held=false;
  b.addEventListener('pointerdown',()=>{held=false;clearTimeout(holdTimer);holdTimer=setTimeout(()=>{held=true;suppressGroupClickUntil=Date.now()+400;const g=b.dataset.group;state.expandedGroups.has(g)?state.expandedGroups.delete(g):state.expandedGroups.add(g);render();document.querySelector(`[data-group="${cssAttr(g)}"]`)?.focus({preventScroll:true})},500)});
  const stopHold=()=>clearTimeout(holdTimer);
  b.addEventListener('pointerup',stopHold);b.addEventListener('pointercancel',stopHold);b.addEventListener('pointerleave',stopHold);
  b.onclick=()=>{
   if(held||Date.now()<suppressGroupClickUntil){held=false;return}
   const g=b.dataset.group;
   if(state.match==='groups'){
    const base=state.fromLink?FamilyFilter.prefsFromSelection(state.family):state.prefs;
    state.fromLink=false;
    state.prefs=FamilyFilter.toggleGroup(g,base);
    FamilyFilter.writePrefs(state.prefs,storageRef);
    state.family=FamilyFilter.selectedFromPrefs(state.prefs);
   }else{
    const members=FamilyFilter.groupMembers(g),next=new Set(state.family);
    const allOn=members.every(m=>next.has(m.id));
    for(const m of members)allOn?next.delete(m.id):next.add(m.id);
    state.family=[...next];
   }
   syncURL(true);render();document.querySelector(`[data-group="${cssAttr(g)}"]`)?.focus({preventScroll:true});
  };
 });
 document.querySelectorAll('[data-group-expand]').forEach(b=>b.onclick=()=>{
  const g=b.dataset.groupExpand;
  state.expandedGroups.has(g)?state.expandedGroups.delete(g):state.expandedGroups.add(g);
  render();document.querySelector(`[data-group-expand="${cssAttr(g)}"]`)?.focus({preventScroll:true});
 });
 $('#return-saved-filter')?.addEventListener('click',()=>{
  state.fromLink=false;state.match='groups';state.prefs=FamilyFilter.readPrefs(storageRef);state.family=FamilyFilter.selectedFromPrefs(state.prefs);
  syncURL(true);render();
 });
 document.querySelectorAll('[data-member]').forEach(b=>b.onclick=()=>{
  const id=b.dataset.member;
  if(state.match==='groups'){
   const base=state.fromLink?FamilyFilter.prefsFromSelection(state.family):state.prefs;
   state.fromLink=false;
   state.prefs=FamilyFilter.toggleMember(id,base);
   FamilyFilter.writePrefs(state.prefs,storageRef);
   state.family=FamilyFilter.selectedFromPrefs(state.prefs);
  }else{
   const next=new Set(state.family);next.has(id)?next.delete(id):next.add(id);state.family=[...next];
  }
  syncURL(true);render();document.querySelector(`[data-member="${cssAttr(id)}"]`)?.focus({preventScroll:true});
 });
}
function resetFilters(){
 let prefs=FamilyFilter.readPrefs(storageRef);
 if(!FamilyFilter.selectedFromPrefs(prefs).length){prefs=FamilyFilter.defaultPrefs();FamilyFilter.writePrefs(prefs,storageRef)}
 Object.assign(state,{query:'',place:'all',prefs,family:FamilyFilter.selectedFromPrefs(prefs),match:'groups',fromLink:false,expandedGroups:new Set(),kind:'all',fav:false});
 $('#search').value='';syncURL(true);render();updateKindButtons();
}
const monthNames=()=>Array.from({length:12},(_,m)=>(new Intl.DateTimeFormat(Locale.locale,{day:'numeric',month:'long'}).formatToParts(new Date(2024,m,15)).find(x=>x.type==='month')||{}).value);
function card(e,featured){const p=cover(e),d=range(e),shown=e.titleSource==='person'||e.titleUk?{title:Locale.eventTitle(e),dated:false}:AlbumCore.cardTitle(Locale.eventTitle(e),state.year,monthNames());return `<button class="event-card ${featured?'featured':''}" data-event="${esc(e.id)}" aria-label="${esc(Locale.eventTitle(e))}${d?', '+esc(d):''}"><div class="cover-wrap">${imageHTML(p,Locale.eventTitle(e))}<span class="photo-count">${itemCount(visible(e))}</span></div><div class="card-body"><div class="card-meta"><span>${shown.dated?'':esc(d)}</span><span class="card-tag">${e.separate?'Фотосесія':e.shortTrip?'Коротка подорож':e.kind==='trip'?'Подорож':'Мить із життя'}</span></div><h3 class="card-title">${esc(shown.title)}</h3><p class="card-place">${txt(e.place)}</p></div></button>`}
function updateKindButtons(){document.querySelectorAll('[data-kind]').forEach(b=>{b.classList.toggle('active',b.dataset.kind===state.kind);b.setAttribute('aria-pressed',String(b.dataset.kind===state.kind))});const f=$('#fav-filter');f.classList.toggle('active',state.fav);f.setAttribute('aria-pressed',String(state.fav))}
function applyMode(){const mode=state.mode;$('.album-layout').hidden=mode!=='album';$('#places-view').hidden=mode!=='places';for(const name of ['album','places']){$('#'+name+'-tab').classList.toggle('active',mode===name);$('#'+name+'-tab').setAttribute('aria-pressed',String(mode===name))}if(mode==='places')renderPlaces()}
function setMode(mode){state.mode=mode;syncURL(true);applyMode();observeImages()}
async function changeYear(year,push=true){
 if(!state.years.some(y=>y.year===year))return;
 const version=++loadVersion;state.year=year;state.loading=true;$('#album-loading').hidden=false;$('#album-loading').textContent=`Відкриваємо ${yearLabel(year)} рік…`;$('#timeline').setAttribute('aria-busy','true');$('#timeline').innerHTML='';$('#months').innerHTML='';$('#place-list').innerHTML='';$('#world-map').innerHTML='';state.events=[];renderNavigation();
 if(push)syncURL(true);
 try{
  if(!yearCache.has(year)){const url=state.years.find(y=>y.year===year).url;const res=await fetch(url);if(!res.ok)throw Error('Не вдалося завантажити цей рік');const data=await res.json();yearCache.set(year,data.events)}
  if(version!==loadVersion)return;state.events=yearCache.get(year);applySharedEdits();state.loading=false;$('#album-loading').hidden=true;$('#timeline').setAttribute('aria-busy','false');render();
 }catch(err){if(version!==loadVersion)return;state.loading=false;$('#album-loading').textContent='Не вдалося відкрити цей рік. Перевірте домашню мережу.';$('#timeline').setAttribute('aria-busy','false');$('#timeline').innerHTML='<button id="retry-year" class="primary">Спробувати ще раз</button>';$('#retry-year').onclick=()=>changeYear(year,false)}
}
function openEvent(id,push=true){id=state.eventRedirects[id]?.id||id;const e=state.events.find(e=>e.id===id);if(!e||!FamilyFilter.unhidden(e).length)return;state.current=e;eventPositions.set(e.id,window.scrollY);renderEvent();if(!$('#event-dialog').open)$('#event-dialog').showModal();$('#event-dialog').scrollTop=0;observeImages();if(push)history.pushState(null,'',location.pathname+AlbumCore.searchState(state)+'#event='+encodeURIComponent(id))}
function closeEvent(back=true){$('#lightbox').close();$('#stack-dialog').close();$('#event-dialog').close();if(back)history.replaceState(null,'',location.pathname+AlbumCore.searchState(state));observeImages()}
// A photo that stands for a series of similar photos carries a sign with their number; the sign opens the whole series in its own window.
const seriesIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="8" width="13" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M8 4h11a2 2 0 0 1 2 2v11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
const seriesLabel=(n,video)=>video?(n>2?`Показати всі ${n} схожі відео`:'Показати обидва відео'):n>2?`Показати всі ${n} схожі фото`:'Показати обидва фото';
function eventTile({photo,others,stack},e,p,day){
 const sign=others?`<button type="button" class="stack-badge" data-stack="${esc(stack)}" aria-label="${seriesLabel(others.length+1,AlbumVideo.is(photo))}" title="${seriesLabel(others.length+1,AlbumVideo.is(photo))}">${seriesIcon}${others.length+1}</button>`:'';
 const dl=fmt(day),alt=Locale.eventTitle(e)+(dl?', '+dl:''),label=AlbumVideo.is(photo)?esc(AlbumVideo.label(photo,dl)):dl?`Відкрити фотографію, ${esc(dl)}`:esc(Locale.eventTitle(e));
 return `<div class="photo-tile"><button class="photo-open" data-photo="${esc(photo.id)}" aria-label="${label}">${imageHTML(photo,alt,'tile')}${AlbumVideo.badge(photo)}</button>${sign}${favMark(photo)}${readOnly?'':`<div class="photo-tools"><button data-cover="${esc(photo.id)}">${photo.id===p.id?'✓ Обкладинка':'Зробити обкладинкою'}</button><button data-hide="${esc(photo.id)}">Прибрати з події</button></div>`}</div>`;
}
function openStack(id){
 const e=state.current,tile=AlbumCore.stackTiles(visible(e),e.stacks).find(t=>t.stack===id);if(!tile)return;
 const photos=[tile.photo,...tile.others],day=photo=>photoDateLabel(photo),link=$('#stack-review');
 const film=AlbumVideo.is(tile.photo);
 $('#stack-title').textContent=(film?'Схожі відео · ':'Схожі фото · ')+itemCount(photos);
 link.textContent=film?'Вибрати відео для показу':'Вибрати фото для показу';
 $('.stack-note').textContent=film?'Альбом показує одне відео з цієї серії. Решта залишається тут.':'Альбом показує одне фото з цієї серії. Решта залишається тут.';
 link.hidden=!readOnly||!canEdit;link.href=(Locale.lang==='uk'?'/admin-uk.html':'/admin.html')+'?stack='+encodeURIComponent(id);
 $('#stack-photos').innerHTML=photos.map((photo,i)=>{const dl=day(photo),alt=Locale.eventTitle(e)+(dl?', '+dl:''),label=AlbumVideo.is(photo)?esc(AlbumVideo.label(photo,dl)):dl?`Відкрити фотографію, ${esc(dl)}`:esc(Locale.eventTitle(e));return `<div class="photo-tile"><button class="photo-open" data-series-photo="${esc(photo.id)}" aria-label="${label}">${imageHTML(photo,alt,'whole')}${AlbumVideo.badge(photo)}</button>${i?'':'<span class="stack-shown">Показано в альбомі</span>'}${favMark(photo)}</div>`}).join('');
 // Inside the series window the full-size viewer walks through this series only.
 $('#stack-photos').querySelectorAll('[data-series-photo]').forEach(b=>b.onclick=()=>openLight(b.dataset.seriesPhoto,photos));
 $('#stack-dialog').showModal();observeImages();
}
// The photos an event shows as tiles right now: the current filters applied, one photo per series.
function shownPhotos(e){const days=new Map();for(const p of visible(e)){const day=photoDayKey(p);if(!days.has(day))days.set(day,[]);days.get(day).push(p)}return [...days.values()].flatMap(photos=>AlbumCore.stackTiles(photos,e.stacks).map(t=>t.photo.id))}
function renderEvent(){
 $('#download-event').hidden=!canDownload||!visible(state.current).length;
 const reviewLink = $('#review-event-series');
 reviewLink.hidden = !readOnly || !canEdit || state.current.deleted;
 const adminPage = Locale.lang === 'uk' ? '/admin-uk.html' : '/admin.html';
 reviewLink.href = adminPage + '?event=' + encodeURIComponent(state.current.id) + '&year=' + state.year;

 const e=state.current,pics=visible(e),allUnhidden=FamilyFilter.unhidden(e),nonPeoplePics=allUnhidden.filter(p=>(state.place==='all'||AlbumCore.photoCountry(p,e)===state.place)&&(!state.fav||!favourites||favourites.has(p.id))),p=cover(e),days=new Map();if(!pics.length){$('#lightbox').close();$('#event-content').innerHTML=nonPeoplePics.length?`<div class="empty"><h2 id="event-title">${esc(Locale.eventTitle(e))}</h2><p>Ці фото приховані поточним фільтром людей.</p><p><button type="button" class="primary first-photos" id="show-event-photos">Показати додані фото</button></p></div>`:allUnhidden.length?`<div class="empty"><h2 id="event-title">${esc(Locale.eventTitle(e))}</h2><p>У цій події немає фото за поточними фільтрами.</p></div>`:`<div class="empty"><h2 id="event-title">${esc(Locale.eventTitle(e))}</h2><p>Тут нічого показати. Приховані фото й відео повертає адміністратор на сторінці «Приховані фото й відео».</p></div>`;$('#show-event-photos')?.addEventListener('click',()=>{const needed=new Set(state.family);for(const photo of nonPeoplePics){for(const id of FamilyFilter.people(photo))needed.add(id);if(photo.pet===true)for(const m of FamilyFilter.groupMembers('pets'))needed.add(m.id)}state.family=[...needed];if(state.match==='all')state.match='any';state.fromLink=true;syncURL(true);render();renderEvent()});return}
 for(const photo of pics){const day=photoDayKey(photo);if(!days.has(day))days.set(day,[]);days.get(day).push(photo)}
 const gps=pics.filter(p=>Number.isFinite(p.lat)&&Number.isFinite(p.lon));
 const hd=heroDate(e),exactDays=[...days.keys()].filter(d=>d.length===10).length;
 $('#event-content').innerHTML=`<div class="event-hero">${imageHTML(p,Locale.eventTitle(e))}<div class="hero-shade"></div><div class="event-hero-text">${e.separate?'<span class="event-shoot-tag">Фотосесія</span>':''}${hd?`<p>${esc(hd)}</p>`:''}<h2 id="event-title">${esc(Locale.eventTitle(e))}</h2><p>${txt(e.place)}</p></div></div><div class="event-body"><section>${pics.length===allUnhidden.length&&state.place==='all'?'':`<p class="event-filter-note">Показано ${pics.length} із ${allUnhidden.length} ${allUnhidden.some(AlbumVideo.is)?'фото й відео події за вибраними фільтрами':'фото події за вибраними фільтрами'}</p>`}<h3>Як це було</h3>${e.notes?`<p class="event-notes">${txt(e.notes)}</p>`:`<div class="notes-empty">Фотографії зберегли цю мить.${canEdit?' <button id="add-notes">Додати спогад</button>':''}</div>`}<div class="chronicle">${[...days].map(([day,photos])=>{const dl=fmt(day);return `<div class="day-heading">${dl?`${esc(dl)} · `:''}${itemCount(photos)}</div><div class="photo-grid">${AlbumCore.stackTiles(photos,e.stacks).map(tile=>eventTile(tile,e,p,day,reviewLink.href)).join('')}</div>`}).join('')}</div>${!readOnly&&e.hiddenPhotos?.length?`<a class="restore-button" href="/admin.html">Приховане (${e.hiddenPhotos.length}) — на сторінці адміністратора</a>`:''}</section><aside class="event-aside"><h3>Наші місця</h3><div class="event-map" id="event-map"></div><div class="event-facts"><p>${txt(e.place)}</p>${e.route?.length>1?`<p class="event-route">Маршрут: ${e.route.map(txt).join(' → ')}</p>`:''}${pics.some(p=>p.locationInferred)?'<p class="location-note">Фото без геопозначок згруповані за близькими датами й позначками родини. На карті лише початкові GPS-координати.</p>':''}${e.locationEvidence==='dates-only'?'<p class="location-note">Подію згруповано за датами. Місце поки не визначене.</p>':''}<p>${itemCount(pics)}${exactDays?` · ${Locale.count(exactDays,'day')}`:''}</p><p>${gps.length?'Місця за GPS-координатами фотографій.':'Ці фотографії не мають GPS-координат.'}</p></div></aside></div>`;
 $('#add-notes')?.addEventListener('click',openEdit);
 document.querySelectorAll('[data-photo]').forEach(b=>b.onclick=()=>openLight(b.dataset.photo));
 document.querySelectorAll('#event-content [data-stack]').forEach(b=>b.onclick=()=>openStack(b.dataset.stack));
 document.querySelectorAll('[data-cover]').forEach(b=>b.onclick=async()=>{if(await updateEvent({cover:b.dataset.cover}))toast('Обкладинку оновлено')});
 document.querySelectorAll('[data-hide]').forEach(b=>b.onclick=async()=>{if(FamilyFilter.unhidden(state.current).length<2){toast('Залиште хоча б одну фотографію');return}if(await updateEvent({hiddenPhotos:[...(state.current.hiddenPhotos||[]),b.dataset.hide]}))toast('Фото видалено. Його можна відновити в події.')});
 paintMap($('#event-map'),gps.map(p=>({lat:p.lat,lon:p.lon,label:AlbumCore.photoPlace(p,e),id:e.id})),false);observeImages();
}
function applySharedEdits(){
 for(const [year,events] of yearCache){
  for(const e of events){const edit=sharedEdits[e.id];if(edit)Object.assign(e,edit)}
  const entry=state.years.find(y=>y.year===year);if(!entry)continue;
  Object.assign(entry,AlbumCore.yearCounts(events));
 }
}
async function refreshCatalogCounts(){if(!readOnly||!canRemovePhotos)return;try{const r=await fetch('/api/library',{cache:'no-store'});if(r.ok){const d=await r.json();if(d.years)state.years=AlbumCore.sortYears(d.years)}}catch{}applySharedEdits()}

// Visitors only look. Editing needs a signed-in administrator; the admin cookie is sent only to /api/admin/.
async function adminSignedIn(){try{const r=await fetch('/api/admin/session',{cache:'no-store',credentials:'same-origin'});return r.ok&&(await r.json()).authenticated===true}catch{return false}}
async function refreshSharedEdits(repaint=false){
 if(!readOnly||$('#edit-dialog').open)return;
 try{const response=await fetch('/api/album-edits',{cache:'no-store'});if(!response.ok)throw Error();const data=await response.json();if(!data.edits||typeof data.edits!=='object')throw Error();const changed=JSON.stringify(sharedEdits)!==JSON.stringify(data.edits);sharedEdits=data.edits;canDownload=data.downloads===true;const admin=await adminSignedIn();canEdit=admin;canRemovePhotos=admin&&data.photoRemoval===true;canRemoveEvents=admin&&data.eventRemoval===true;if(admin)document.documentElement.dataset.editable='true';else delete document.documentElement.dataset.editable;$('#edit-availability').textContent=admin?'Назву, місце й опис можна змінювати всередині події. Зміни спільні для родини.':'';applySharedEdits();if(changed)await refreshCatalogCounts();if(changed&&repaint&&state.events.length){const opened=$('#event-dialog').open;render();if(opened&&state.current)renderEvent()}}
 catch{}
}
async function updateEvent(payload){
 if(!canEdit)return false;sharedEditError='';
 try{if(readOnly)payload.revision=state.current.revision||0;const r=await fetch('/api/admin/events/'+encodeURIComponent(state.current.id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json();if(!r.ok){if(r.status===409){const res=await fetch('/api/album-edits',{cache:'no-store'});if(res.ok){sharedEdits=(await res.json()).edits}}if(r.status===401){canEdit=false;delete document.documentElement.dataset.editable;throw Error('Увійдіть на сторінці адміністратора, щоб редагувати події.')}throw Error(Locale.error(d.error)||'Не вдалося зберегти')}if(readOnly)sharedEdits[state.current.id]=d;Object.assign(state.current,d);applySharedEdits();await refreshCatalogCounts();render();if($('#lightbox').open){lightVersion++;$('#lightbox').close()}renderEvent();return true}catch(err){sharedEditError=err.message;toast(err.message);return false}
}
function updatePhotoChoice(button){const removed=editHidden.has(button.dataset.removePhoto),locked=savedHidden.has(button.dataset.removePhoto);button.disabled=locked;button.textContent=locked?'Приховано · повернути може адміністратор':removed?'Повернути до альбому':'Видалити з альбому';button.setAttribute('aria-pressed',String(removed));button.closest('.edit-photo').classList.toggle('is-removed',removed)}
function updatePhotoChoiceCount(){$('#edit-photo-count').textContent=editDeleted?`Подію видалено цілком · ${state.current.photos.length} фото. Зміни застосуються після збереження.`:`В альбомі: ${state.current.photos.filter(p=>!editHidden.has(p.id)).length} · Приховано: ${editHidden.size}. Зміни застосуються після збереження.`}
function renderPhotoEditor(){
 $('#edit-photo-help').textContent=canRemovePhotos?'Тут усі видимі фото події, незалежно від фільтрів. Видалені знімки зникнуть з альбому на всіх пристроях; повернути їх може лише адміністратор на сторінці «Приховані фото й відео». Оригінали залишаються у вашій медіатеці.':'Видалення фото стане доступним після оновлення сервісу. Назву, місце й опис уже можна змінювати.';
 $('#edit-photo-grid').innerHTML=canRemovePhotos?state.current.photos.map((p,i)=>{const dl=photoDateLabel(p);return `<div class="edit-photo">${AlbumVideo.badge(p)}<img src="${esc(p.thumb||p.preview||p.src)}" loading="lazy" decoding="async" alt="${AlbumVideo.is(p)?'Video':'Фото'} ${i+1}${dl?', '+esc(dl):''}"><small>${esc(dl)}</small><button type="button" data-remove-photo="${esc(p.id)}"></button></div>`}).join(''):'';
 $('#edit-photo-count').hidden=!canRemovePhotos;
 for(const b of document.querySelectorAll('[data-remove-photo]')){updatePhotoChoice(b);b.onclick=()=>{const id=b.dataset.removePhoto;if(editHidden.has(id))editHidden.delete(id);else editHidden.add(id);updatePhotoChoice(b);updatePhotoChoiceCount()}}
 updatePhotoChoiceCount();
}
function renderEventRemoval(){
 $('#edit-event-removal').hidden=!canRemoveEvents;
 $('#delete-event').textContent=editDeleted?(state.current.deleted?'Відновити всю подію':'Скасувати видалення події'):'Видалити всю подію';
 $('#delete-event').setAttribute('aria-pressed',String(editDeleted));
 $('#delete-event-hint').textContent=editDeleted?'Після збереження подію буде прибрано зі стрічки, карти й пошуку на всіх пристроях. Повернути її може адміністратор на своїй сторінці.':state.current.deleted?'Після збереження подія повернеться до альбому. Раніше видалені окремі фото залишаться видаленими.':'Видалення застосовується після збереження. Фото й нотатки залишаються для відновлення.';
 updatePhotoChoiceCount();
}
$('#delete-event').onclick=()=>{editDeleted=!editDeleted;renderEventRemoval()};
// Place by name: the admin service searches the place list that ships with the album; nothing leaves the home.
// placeChoice: undefined = unchanged, {lat,lon} = picked from the list, null = typed by hand (no point).
let placeChoice,placeTimer=0,placeAsked=0,placeFound=[];
function placeLabel(p){const uk=Locale.lang==='uk';return [uk&&p.nameUk||p.name,p.kind==='city'?(uk&&p.regionUk||p.region):'',Locale.content(p.country)].filter((v,i,a)=>v&&a.indexOf(v)===i).join(', ')}
function placeOptions(list){const box=$('#place-options'),input=placeInput();placeFound=list;box.innerHTML=list.map((p,i)=>`<li role="option" id="place-option-${i}" data-place-index="${i}" tabindex="-1">${esc(placeLabel(p))}</li>`).join('');box.hidden=!list.length;input?.setAttribute('aria-expanded',String(!!list.length))}
function placePick(i){const p=placeFound[i];if(!p)return;const input=placeInput();input.value=placeLabel(p);placeChoice={lat:p.lat,lon:p.lon};placeOptions([]);placeHint();input.focus()}
function placeHint(){const at=placeChoice===undefined?state.current?.placeAt:placeChoice;$('#place-hint').textContent=at?'Фото цієї події без місця показуються тут.':'Введіть місто, регіон чи острів і виберіть його зі списку. Фото без місця тоді показуватимуться там.'}
async function placeSearch(text){const asked=++placeAsked;if(text.trim().length<2)return placeOptions([]);try{const r=await fetch('/api/admin/places?q='+encodeURIComponent(text.trim()),{cache:'no-store'});const d=r.ok?await r.json():{places:[]};if(asked===placeAsked)placeOptions(Array.isArray(d.places)?d.places:[])}catch{if(asked===placeAsked)placeOptions([])}}
const placeInput=()=>$('#edit-form').elements?.place;
placeInput()?.addEventListener('input',e=>{placeChoice=null;placeHint();clearTimeout(placeTimer);placeTimer=setTimeout(()=>placeSearch(e.target.value),200)});
placeInput()?.addEventListener('keydown',e=>{const box=$('#place-options');if(box.hidden)return;const items=[...box.children],at=items.indexOf(document.activeElement);if(e.key==='ArrowDown'){e.preventDefault();(items[at+1]||items[0]).focus()}else if(e.key==='Escape'){e.preventDefault();placeOptions([])}else if(e.key==='Enter'&&items.length===1){e.preventDefault();placePick(0)}});
$('#place-options').addEventListener('click',e=>{const li=e.target.closest('[data-place-index]');if(li)placePick(+li.dataset.placeIndex)});
$('#place-options').addEventListener('keydown',e=>{const li=e.target.closest('[data-place-index]');if(!li)return;if(e.key==='Enter'||e.key===' '){e.preventDefault();placePick(+li.dataset.placeIndex)}else if(e.key==='ArrowDown'){e.preventDefault();(li.nextElementSibling||li).focus()}else if(e.key==='ArrowUp'){e.preventDefault();(li.previousElementSibling||placeInput()).focus()}else if(e.key==='Escape'){e.preventDefault();placeOptions([]);placeInput()?.focus()}});
// Merge with another event: the service lists the events closest in date; Undo ("Separate") puts both back.
async function loadMergeOptions(){
 const box=$('#edit-merge'),list=$('#merge-options');box.hidden=true;$('#merge-status').textContent='';
 if(!readOnly||!canEdit||!state.current)return;
 try{const r=await fetch('/api/admin/events/'+encodeURIComponent(state.current.id)+'/nearby',{cache:'no-store'});if(!r.ok)return;const d=await r.json();if(!Array.isArray(d.events))return;
  list.innerHTML=d.events.map(e=>`<li><span class="merge-title">${esc(Locale.eventTitle(e))}</span> <span class="muted">${esc([AlbumCore.formatRange(e,Locale.locale,{day:'numeric',month:'short',year:'numeric'}),AlbumCore.countWords(e.photos-(e.videos||0),e.videos||0,Locale.lang)].filter(Boolean).join(' · '))}</span> <button type="button" class="text-button" data-merge-with="${esc(e.id)}" data-merge-title="${esc(Locale.eventTitle(e))}">Об’єднати</button></li>`).join('');
  $('#merge-separate').hidden=!d.canSeparate;box.hidden=!d.events.length&&!d.canSeparate}catch{}
}
function openMerged(id,start){const year=String(start||'').slice(0,4)||state.year;history.replaceState(null,'',location.pathname+'?year='+encodeURIComponent(year)+'#event='+encodeURIComponent(id));location.reload()}
async function mergeAction(path,body,done){
 $('#merge-status').textContent='Зачекайте…';
 try{const r=await fetch('/api/admin/events/'+encodeURIComponent(state.current.id)+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(Locale.error(d.error)||'Не вдалося зберегти');done(d)}
 catch(err){$('#merge-status').textContent=err.message}
}
$('#merge-options')?.addEventListener?.('click',e=>{const b=e.target.closest('[data-merge-with]');if(!b||!state.current)return;
 if(!confirm(`Об’єднати «${b.dataset.mergeTitle}» з «${Locale.eventTitle(state.current)}»? Її фото й опис приєднаються до цієї події. Розділити їх знову можна тут.`))return;
 mergeAction('/merge',{with:b.dataset.mergeWith},d=>{toast('Події об’єднано');openMerged(d.id,d.start)})});
$('#separate-event')?.addEventListener?.('click',()=>{if(!state.current||!confirm('Знову розділити об’єднані події, як було до об’єднання?'))return;
 mergeAction('/separate',{},d=>{toast('Події розділено');openMerged(d.ids?.[0]||'',state.current.start)})});
async function openEdit(){if(!canEdit||!state.current)return;loadMergeOptions();await refreshSharedEdits();for(const k of ['title','place','notes'])$('#edit-form').elements[k].value=editValue(state.current,k);placeChoice=undefined;placeOptions([]);placeHint();editHidden=new Set(state.current.hiddenPhotos||[]);savedHidden=new Set(state.current.hiddenPhotos||[]);editDeleted=state.current.deleted===true;if(typeof EventShoot!=='undefined'){EventShoot.bind({getEvent:()=>state.current,onMoved:()=>{toast('Фото винесено');openMerged(state.current.id,state.current.start)}});EventShoot.open(state.current,{readOnly,canEdit})}renderPhotoEditor();renderEventRemoval();$('#save-error').textContent='';$('#edit-dialog').showModal()}

// A full-size request can fail while the service is changing releases.
// Retry only the current read, and only while health also looks transient.
async function retryFullPhoto(current,reload,failed,attempt){
 if(!current())return;
 if(!readOnly||attempt>=40)return failed();
 let seconds=10;
 try{
  const health=await fetch('/api/health',{cache:'no-store'});
  if(!current())return;
  if(health.ok&&attempt===0)seconds=1;
  else if(![502,503,504].includes(health.status))return failed();
  else{
   const hint=Number(health.headers.get('Retry-After'));
   if(Number.isInteger(hint)&&hint>0)seconds=Math.min(hint,120);
  }
 }catch{}
 if(!current())return;
 $('#light-status').textContent='Чекаємо на відновлення зв’язку з альбомом…';
 setTimeout(()=>{if(current())reload()},seconds*1000);
}
let lightVersion=0;
function openLight(id,series){const all=visible(state.current),tucked=AlbumCore.tucked(all,state.current.stacks);state.lightPhotos=series||(tucked.has(id)?all:all.filter(p=>!tucked.has(p.id)));state.lightIndex=state.lightPhotos.findIndex(p=>p.id===id);$('#lightbox').showModal();renderLight()}
function renderLight(){
 const p=state.lightPhotos[state.lightIndex],version=++lightVersion,img=$('#light-image'),dl=photoDateLabel(p),fullDate=photoFullDate(p);img.alt=Locale.eventTitle(state.current)+(dl?', '+dl:'');
 if(!AlbumVideo.show(p,img.alt)){img.src=p.preview||p.thumb||p.src;$('#light-status').textContent='Завантажуємо фото…';
 const full=new Image();full.decoding='async';full.onload=()=>{if(version!==lightVersion||!$('#lightbox').open)return;img.src=p.src;$('#light-status').textContent='';for(const offset of [-1,1]){const next=state.lightPhotos[state.lightIndex+offset];if(next){const preload=new Image();preload.src=next.src}}};let attempts=0;
 const current=()=>version===lightVersion&&$('#lightbox').open;
 full.onerror=()=>retryFullPhoto(current,()=>{full.src=p.src},()=>{
  $('#light-status').textContent='Повне фото не завантажилося. Перевірте з’єднання.';
 },attempts++);
 full.src=p.src}
 $('.light-caption').textContent=`${state.lightIndex+1} / ${state.lightPhotos.length}${fullDate?' · '+fullDate:''}`;
 const save=$('.light-download');save.hidden=!canDownload;AlbumVideo.save(save,p);
 $('.light-fav').hidden=!favourites;renderLightHeart();
}
// A heart on a photo is the whole family's: it is saved on the home server and shows on every device.
function takeHearts(d){hearts={photos:d.photos||{},videos:d.videos};favourites=new Map(Object.entries(hearts.photos))}
async function loadFavourites(repaint=false){
 try{const r=await fetch('/api/favourites',{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json(),next=new Map(Object.entries(d.photos||{})),changed=!favourites||JSON.stringify([...favourites])!==JSON.stringify([...next]);takeHearts(d);$('#fav-filter').hidden=false;
  if(changed&&repaint&&state.events.length&&!$('#lightbox').open&&!$('#edit-dialog').open){render();if($('#event-dialog').open&&visible(state.current).length)renderEvent()}}
 catch{if(!favourites)$('#fav-filter').hidden=true}
}
async function toggleFavourite(){
 const p=state.lightPhotos[state.lightIndex],button=$('.light-fav');if(!p||!favourites||button.disabled)return;button.disabled=true;
 try{const r=await fetch('/api/favourites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({photo:p.id,on:!favourites.has(p.id)})}),d=await r.json();if(!r.ok)throw Error(Locale.error(d.error)||'Не вдалося зберегти');takeHearts(d);favouritesChanged=true;render()}
 catch(err){toast(err.message)}
 button.disabled=false;if($('#lightbox').open&&state.lightPhotos[state.lightIndex]===p)renderLightHeart()
}
function renderLightHeart(){const p=state.lightPhotos[state.lightIndex],b=$('.light-fav'),on=!!favourites?.has(p.id),label=on?'Прибрати з улюблених':'Додати до улюблених';b.setAttribute('aria-pressed',String(on));b.setAttribute('aria-label',label);b.title=label}
// The event behind the viewer is redrawn when the viewer closes, so a photo that lost its heart stays in view until then.
function afterLight(){if(!favouritesChanged)return;favouritesChanged=false;if(!$('#event-dialog').open||!state.current)return;if(visible(state.current).length){renderEvent();if($('#stack-dialog').open)$('#stack-dialog').close()}else closeEvent()}
$('#lightbox').addEventListener('close',afterLight);   // Esc and the Back gesture; the close button calls it at once
function stepLight(n){if(state.lightPhotos.length){state.lightIndex=(state.lightIndex+n+state.lightPhotos.length)%state.lightPhotos.length;renderLight()}}
function renderPlaces(){
 const list=filtered(),points=[],groups=new Map();
 for(const e of list)for(const p of visible(e)){const place=AlbumCore.photoCountry(p,e);if(!groups.has(place))groups.set(place,{items:[],events:new Set()});groups.get(place).items.push(p);groups.get(place).events.add(e.id);if(Number.isFinite(p.lat)&&Number.isFinite(p.lon))points.push({lat:p.lat,lon:p.lon,label:AlbumCore.photoPlace(p,e),id:e.id})}
 $('#place-groups').innerHTML=[...groups].sort((a,b)=>b[1].items.length-a[1].items.length).map(([name,g])=>`<button class="place-group" data-place="${esc(name)}"><strong>${txt(name)}</strong><span>${itemCount(g.items)} · ${eventCount(g.events.size)}</span></button>`).join('');
 $('#place-groups').querySelectorAll('[data-place]').forEach(b=>b.onclick=()=>choosePlace(b.dataset.place));
 $('#place-list').innerHTML=list.map(e=>{const d=range(e),suffix=d?(AlbumCore.datePrecision(e)==='year'?d:`${d} ${state.year}`):'';return `<button class="place-button" data-place-event="${esc(e.id)}"><strong>${esc(Locale.eventTitle(e))}</strong><span>${txt(e.place)}${suffix?' · '+esc(suffix):''}</span></button>`}).join('');document.querySelectorAll('[data-place-event]').forEach(b=>b.onclick=()=>openEvent(b.dataset.placeEvent));
 paintMap($('#world-map'),points,true);
}
function choosePlace(place){state.place=place;syncURL(true);render()}
async function paintMap(el,points,clickable){
 if(!points.length){el.innerHTML='<div class="empty muted">Ці фотографії не мають GPS-координат.</div>';return}
 el.innerHTML='<p class="map-loading">Завантажуємо карту…</p>';
 try{if(!worldPromise)worldPromise=fetch('/world.json').then(r=>{if(!r.ok)throw Error();return r.json()}).then(data=>state.world=data).catch(err=>{worldPromise=null;throw err});await worldPromise;if(el.isConnected)drawMap(el,points,clickable)}catch(err){if(el.isConnected)el.innerHTML='<p class="map-loading">Не вдалося завантажити карту. Місця є у списку нижче.</p>'}
}
function mapLabelPosition(px,py,width,height,occupied,W,H){
 const gap=12;
 for(const x of [px+gap,px-gap-width,px-width/2]){
  for(const y of [py-gap-height,py+gap]){
   if(x<4||x+width>W-4||y<4||y+height>H-4)continue;
   if(!occupied.some(b=>x<b.x+b.width+4&&x+width+4>b.x&&y<b.y+b.height+4&&y+height+4>b.y))return {x,y,width,height};
  }
 }
 return null;
}
function drawMap(el,raw,clickable){
 if(!raw.length){el.innerHTML='<div class="empty muted">Ці події поки не мають GPS-координат.</div>';return}
 const unique=new Map();raw.forEach(p=>{const key=`${Math.round(p.lat*10)}:${Math.round(p.lon*10)}`;if(!unique.has(key))unique.set(key,p)});const points=[...unique.values()];
 const W=800,H=420;let zoom=1;
 function paint(){
 const lons=points.map(p=>p.lon),lats=points.map(p=>p.lat);const minLon=Math.min(...lons),maxLon=Math.max(...lons),minLat=Math.min(...lats),maxLat=Math.max(...lats);const cx=(minLon+maxLon)/2,cy=(minLat+maxLat)/2;
 let dx=Math.max(maxLon-minLon,clickable?5:3.5)*1.5/zoom,dy=Math.max(maxLat-minLat,clickable?3:2.2)*1.5/zoom;
 const ratio=W/H/Math.cos(cy*Math.PI/180);if(dx/dy<ratio)dx=dy*ratio;else dy=dx/ratio;
 const x=v=>(v-(cx-dx/2))/dx*W,y=v=>H-(v-(cy-dy/2))/dy*H;
 let shapes='';for(const f of state.world?.features||[]){const polygons=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;for(const polygon of polygons){const outer=polygon[0];if(!outer.some(([lon,lat])=>lon>cx-dx&&lon<cx+dx&&lat>cy-dy&&lat<cy+dy))continue;const d=polygon.map(ring=>ring.map(([lon,lat],i)=>`${i?'L':'M'}${x(lon).toFixed(2)},${y(lat).toFixed(2)}`).join(' ')+'Z').join(' ');shapes+=`<path class="map-land" d="${d}"/>`}}
 const labels=new Map(),pins=[];
 for(const point of points){
  const px=x(point.lon),py=y(point.lat);
  if(px<0||py<0||px>W||py>H)continue;
  pins.push({x:px-7,y:py-7,width:14,height:14});
  const name=point.label.split(',')[0].split(' · ')[0];
  if(name&&!['Location not yet set','No location','Location on the map'].includes(name)&&!labels.has(name))labels.set(name,point);
 }
 el.innerHTML=`<svg class="map-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Карта місць на фотографіях"><defs><pattern id="grid-${clickable?'all':'event'}" width="80" height="70" patternUnits="userSpaceOnUse"><path d="M80 0H0V70" class="map-grid"/></pattern></defs><rect width="800" height="420" fill="url(#grid-${clickable?'all':'event'})"/>${shapes}${points.map(p=>`<circle class="map-pin" cx="${x(p.lon)}" cy="${y(p.lat)}" r="${clickable?5:6}" ${clickable?`data-pin="${esc(p.id)}" tabindex="0" role="button" aria-label="${txt(p.label)}"`:''}><title>${txt(p.label)} · ${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}</title></circle>`).join('')}${[...labels.keys()].slice(0,8).map(name=>`<text class="map-label">${txt(name)}</text>`).join('')}</svg><div class="map-toolbar"><button data-zoom="in" aria-label="Наблизити карту">+</button><button data-zoom="out" aria-label="Віддалити карту">−</button></div><div class="map-credit">Офлайн-карта · Natural Earth · GPS фотографій</div>`;
 // Measure translated labels in viewBox units. Pins keep their own titles
 // and actions even when the map is too crowded to print every name.
 const anchors=[...labels.values()];
 const measured=[...el.querySelectorAll('.map-label')].map(node=>({node,box:node.getBBox()}));
 measured.forEach(({node,box},index)=>{
  const point=anchors[index],px=x(point.lon),py=y(point.lat);
  const position=mapLabelPosition(px,py,box.width,box.height,pins,W,H);
  if(!position){node.remove();return}
  node.setAttribute('x',position.x-box.x);
  node.setAttribute('y',position.y-box.y);
  pins.push(position);
 });
 el.querySelector('[data-zoom="in"]').onclick=()=>{zoom=Math.min(zoom*1.5,4);paint()};el.querySelector('[data-zoom="out"]').onclick=()=>{zoom=Math.max(zoom/1.5,.4);paint()};el.querySelectorAll('[data-pin]').forEach(pin=>{pin.onclick=()=>openEvent(pin.dataset.pin);pin.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openEvent(pin.dataset.pin)}}});
 }paint();
}
$('#search').oninput=e=>{state.query=e.target.value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>{syncURL();render()},180)};
$('#year').onchange=e=>changeYear(e.target.value);
$('#newer-year').onclick=()=>{const i=state.years.findIndex(y=>y.year===state.year);if(i>0)changeYear(state.years[i-1].year)};
$('#older-year').onclick=()=>{const i=state.years.findIndex(y=>y.year===state.year);if(i<state.years.length-1)changeYear(state.years[i+1].year)};
$('#place-select').onchange=e=>choosePlace(e.target.value);$('#clear-place').onclick=()=>choosePlace('all');
document.querySelectorAll('[data-match]').forEach(b=>b.onclick=()=>{
 const next=b.dataset.match;
 state.match=next;
 if(next==='groups'){
  state.fromLink=false;
  state.prefs=FamilyFilter.readPrefs(storageRef);
  state.family=FamilyFilter.selectedFromPrefs(state.prefs);
 }else{
  state.fromLink=false;
 }
 syncURL(true);render();document.querySelector(`[data-match="${state.match}"]`).focus({preventScroll:true});
});
$('#select-family').onclick=()=>{
 if(state.match==='groups'){
  state.fromLink=false;
  state.prefs={excludedGroups:[],members:{}};
  FamilyFilter.writePrefs(state.prefs,storageRef);
  state.family=FamilyFilter.all();
 }else{
  state.family=FamilyFilter.all();
 }
 syncURL(true);render();
};
for(const b of document.querySelectorAll('[data-kind]'))b.onclick=()=>{state.kind=b.dataset.kind;if(state.kind==='all')state.fav=false;syncURL(true);updateKindButtons();render()};
$('#album-tab').onclick=()=>setMode('album');$('#places-tab').onclick=()=>setMode('places');
$('.brand').onclick=e=>{e.preventDefault();resetFilters();setMode('album');window.scrollTo({top:0,behavior:'smooth'})};
$('#close-event').onclick=()=>closeEvent();$('#close-stack').onclick=()=>$('#stack-dialog').close();$('#event-dialog').addEventListener('cancel',()=>{history.replaceState(null,'',location.pathname+AlbumCore.searchState(state));observeImages()});

$('#edit-event').onclick=openEdit;$('#close-edit').onclick=()=>$('#edit-dialog').close();
$('.light-close').onclick=()=>{lightVersion++;$('#lightbox').close();afterLight()};$('.light-prev').onclick=()=>stepLight(-1);$('.light-next').onclick=()=>stepLight(1);$('.light-fav').onclick=toggleFavourite;$('#download-event').onclick=e=>AlbumDownload.start(shownPhotos(state.current),Locale.eventTitle(state.current),e.currentTarget,toast);$('#fav-filter').onclick=()=>{state.fav=!state.fav;syncURL(true);updateKindButtons();render()};
$('#lightbox').onkeydown=e=>{if(AlbumVideo.owns(e))return;if(e.key==='ArrowRight')stepLight(1);if(e.key==='ArrowLeft')stepLight(-1);if(e.key==='f'||e.key==='F')toggleFavourite()};
let touchStart=null;$('#lightbox').addEventListener('touchstart',e=>{touchStart=e.touches.length===1&&!AlbumVideo.owns(e)?{x:e.touches[0].clientX,y:e.touches[0].clientY}:null},{passive:true});$('#lightbox').addEventListener('touchend',e=>{if(!touchStart||!e.changedTouches.length)return;const dx=e.changedTouches[0].clientX-touchStart.x,dy=e.changedTouches[0].clientY-touchStart.y;touchStart=null;if(Math.abs(dx)>60&&Math.abs(dx)>Math.abs(dy)*1.5)stepLight(dx<0?1:-1)},{passive:true});
$('#edit-form').onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;const payload=Object.fromEntries(new FormData(e.target));for(const key of ['title','place','notes'])if(payload[key]===editValue(state.current,key))delete payload[key];if(placeChoice!==undefined&&(placeChoice||state.current.placeAt))payload.placeAt=placeChoice;if(canRemovePhotos)payload.hiddenPhotos=[...editHidden];if(canRemoveEvents)payload.deleted=editDeleted;if(typeof EventShoot!=='undefined')EventShoot.editPayload(state.current,payload);const ok=await updateEvent(payload);button.disabled=false;if(ok){$('#edit-dialog').close();if(state.current.deleted){closeEvent();toast('Подію видалено. Повернути її може адміністратор.')}else toast('Спогад збережено')}else $('#save-error').textContent=sharedEditError||'Не вдалося зберегти. Перевірте з’єднання.'};
function applyEventRedirect(){if(!location.hash.startsWith('#event='))return;const redirect=state.eventRedirects[decodeURIComponent(location.hash.slice(7))];if(redirect)state.year=redirect.year}
async function restoreLocation(){
 closeEvent(false);const previous=state.year;state.prefs=FamilyFilter.readPrefs(storageRef);Object.assign(state,AlbumCore.urlState(location.search,state.years,state.prefs));applyEventRedirect();$('#search').value=state.query;updateKindButtons();if(previous!==state.year||!state.events.length)await changeYear(state.year,false);else render();
 if(location.hash.startsWith('#event='))openEvent(decodeURIComponent(location.hash.slice(7)),false);
}
window.addEventListener('popstate',restoreLocation);
window.addEventListener('focus',()=>{refreshSharedEdits(true);loadFavourites(true)});setInterval(()=>{if(document.visibilityState==='visible'){refreshSharedEdits(true);loadFavourites(true)}},30000);
const sessionReady=fetch('/api/admin/session',{cache:'no-store',credentials:'same-origin'}).then(r=>r.ok?r.json():null).catch(()=>null);
(async()=>{try{
 let res=readOnly?await fetch('/api/library',{cache:'no-store'}):await fetch('/api/album');if(readOnly&&res.status===404)res=await fetch(document.documentElement.dataset.albumUrl);if(!res.ok)throw Error('Не вдалося завантажити альбом');const data=await res.json();
 state.eventRedirects=data.eventRedirects||{};await refreshSharedEdits();await loadFavourites();
 if(data.years){state.years=AlbumCore.sortYears(data.years)}else{
  const groups=new Map();for(const e of data.events){const year=AlbumCore.datePrecision(e)==='unknown'?AlbumCore.UNKNOWN_YEAR:String(e.start||'').slice(0,4)||AlbumCore.UNKNOWN_YEAR;if(!groups.has(year))groups.set(year,[]);groups.get(year).push(e)}
  state.years=AlbumCore.sortYears([...groups].map(([year,events])=>{yearCache.set(year,events);return {year,...AlbumCore.yearCounts(events)}}));
 }
 // An album with no photos yet: before setup, invite the owner to finish setup without revealing anything else; otherwise point to adding photos.
 if(!state.years.length){
  document.documentElement.classList.add('album-empty');
  const s=await sessionReady,setup=s?.configured===false;
  const uploadLink=document.querySelector('header .upload-link');
  if(uploadLink)uploadLink.hidden=setup;
  const link=setup?(document.querySelector('header a.private')?.getAttribute('href')||'/admin.html'):(document.querySelector('header a[href*="upload"]')?.getAttribute('href')||'/upload.html');
  $('#year-stats').textContent=setup?'Ще не налаштовано':'Фото ще немає';
  $('#timeline').innerHTML=setup
   ?`<div class="empty"><h2>Завершіть налаштування цього альбому</h2><p><a class="primary first-photos" href="${esc(link)}">Налаштувати альбом</a></p></div>`
   :`<div class="empty"><h2>Альбом порожній</h2><p class="muted">Додайте перші фото програмою Our Days на комп’ютері або на сторінці «Додати фото».</p><p><a class="primary first-photos" href="${esc(link)}">Додати фото</a></p></div>`;
  return;
 }
 $('#year').innerHTML=state.years.map(y=>`<option value="${esc(y.year)}">${esc(yearLabel(y.year))}</option>`).join('');$('#selection-info').textContent=Locale.lang==='uk'?'Сімейні спогади. Позначки людей походять із медіатеки.':'Сім’я memories. People tags come from the photo library.';state.prefs=FamilyFilter.readPrefs(storageRef);Object.assign(state,AlbumCore.urlState(location.search,state.years,state.prefs));applyEventRedirect();$('#search').value=state.query;updateKindButtons();await changeYear(state.year,false);const id=location.hash.startsWith('#event=')?decodeURIComponent(location.hash.slice(7)):null;if(id)openEvent(id,false);
}catch(err){$('#timeline').innerHTML=`<div class="empty"><h2>Альбом недоступний</h2><p>${esc(err.message)}</p><p>Перевірте з’єднання та оновіть сторінку.</p></div>`}})();
// The family view never reads the admin library. Reload a show when it is opened.
const familyHighlights=$('#family-highlights');
let highlightsRequest=0,highlightOpen=0,lastHighlights='',playingHighlight='';
async function loadFamilyHighlights(){
 if(!familyHighlights)return;
 const request=++highlightsRequest;
 try{
  const result=await fetch('/api/highlights?watch=1',{cache:'no-store'});
  if(!result.ok)throw Error();
  const {highlights,watch}=await result.json();
  if(request!==highlightsRequest)return;
  window.HighlightPlayer?.watch?.(watch,loadFamilyHighlights);
  if(playingHighlight&&!highlights.some(h=>h.id===playingHighlight&&h.itemCount)){
   highlightOpen++;playingHighlight='';$('#family-show-status').textContent='';
   HighlightPlayer.close();
  }
  const cards=highlights.filter(h=>h.itemCount).map(h=>{
   const title=(Locale.lang==='uk'&&h.titleUk)||h.title||h.titleUk||'Добірки';
   const seconds=Math.round(h.seconds);
   return `<article>
    <button type="button" class="family-show" data-watch="${esc(h.id)}">
     ${h.coverThumb?`<img loading="lazy" src="${esc(h.coverThumb)}" alt="">`:''}
     <span><strong>${esc(title)}</strong>
     <small>${AlbumCore.countWords(h.itemCount-(h.videos||0),h.videos||0,Locale.lang)} · ${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}</small>
     <b>Дивитися</b></span>
    </button>
    ${h.video?`<a href="/api/highlights/${encodeURIComponent(h.id)}/video" download>Завантажити відео</a>`:''}</article>`;
  }).join('');
  if(cards!==lastHighlights){
   $('#family-shows').innerHTML=cards;lastHighlights=cards;
  }
  familyHighlights.hidden=!cards;
 }catch{
  if(request===highlightsRequest){familyHighlights.hidden=true;lastHighlights='';$('#family-shows').innerHTML=''}
 }
}
if(familyHighlights){
 familyHighlights.addEventListener('click',async event=>{
  const button=event.target.closest('[data-watch]');
  if(!button)return;
  const session=++highlightOpen;playingHighlight=button.dataset.watch;
  $('#family-show-status').textContent='Відкриваємо добірку…';
  try{
   const response=await fetch('/api/highlights/'+encodeURIComponent(button.dataset.watch),{cache:'no-store'});
   if(!response.ok)throw Error();
   const show=await response.json();
   if(session!==highlightOpen)return;
   if(document.hidden){$('#family-show-status').textContent='';return}
   if(!show.items?.length)throw Error();
   $('#family-show-status').textContent='';
   HighlightPlayer.open(show,{onClose:()=>{playingHighlight='';loadFamilyHighlights()}});
  }catch{
   if(session===highlightOpen){
    $('#family-show-status').textContent='Добірка недоступна. Спробуйте пізніше.';
    loadFamilyHighlights();
   }
  }
 });
 window.addEventListener('pageshow',e=>{if(e.persisted)loadFamilyHighlights()});
 window.addEventListener('focus',loadFamilyHighlights);
 loadFamilyHighlights();
}
// Earlier years on this day. A card opens its event in the event's own year, at that day.
window.OnThisDay?.start({visible:e=>AlbumCore.visible(e,state.family,'all',state.match,activePrefs()),title:e=>e.titleSource==='person'||e.titleUk?Locale.eventTitle(e):AlbumCore.cardTitle(Locale.eventTitle(e),String(e.start||'').slice(0,4),monthNames()).title,lang:Locale.lang,image:imageHTML,observe:observeImages,open:async(e,photo)=>{
 Object.assign(state,{place:'all',query:'',kind:'all',fav:false,mode:'album'});$('#search').value='';updateKindButtons();
 const year=String(e.start||'').slice(0,4);if(state.year!==year||!state.events.length)await changeYear(year);else render();
 openEvent(e.id);$('#event-content').querySelector(`[data-photo="${cssAttr(photo)}"]`)?.scrollIntoView({block:'center'});
}});
// A signed-in administrator sees on the admin link how much waits there. Everyone else gets no mark.
sessionReady.then(s=>{
 AlbumVideo.admin=s?.authenticated===true;const link=document.querySelector('.private');if(!s||!s.authenticated||!s.waiting||!link)return;
 const mark=document.createElement('span');mark.className='waiting';mark.textContent=s.waiting>999?'999+':s.waiting;link.append(mark);link.title=`Сторінка адміністратора. Чекає на вас: ${s.waiting}`;
}).catch(()=>{});
let cropTimer=0;addEventListener('resize',()=>{clearTimeout(cropTimer);cropTimer=setTimeout(()=>document.querySelectorAll('img.deferred-image:not([data-src])').forEach(placeCrop),150)});
