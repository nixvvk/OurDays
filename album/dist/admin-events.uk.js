'use strict';
// "Homes and trips": private home places and trip grouping rules, with preview counts before apply and undo.
let homesState=null,homesPreview=null,homesSeq=0,homesRevision=0;
function clearHomesPreview(){
 homesRevision++;
 homesPreview=null;
 tripRows=[];tripPicks={};tripPage=0;
 $('#trip-review').replaceChildren();
 $('#trip-review').hidden=true;
 $('#homes-error').textContent='';
 $('#homes-preview-btn').hidden=false;
 $('#homes-preview').hidden=true;
 $('#homes-preview-title').textContent='';
 $('#homes-preview-detail').textContent='';
}
function nextHomeId(){
 const used=new Set((homesState?.homes||[]).map(h=>h.id).filter(Boolean));
 for(const row of ($('#homes-list').querySelectorAll?.('.home-row')||[]))if(row.dataset?.homeId)used.add(row.dataset.homeId);
 let id;
 do{id='home-'+(++homesSeq)}while(used.has(id));
 return id;
}
function homeRowMarkup(h){
 const id=h.id||nextHomeId();
 return `<fieldset class="home-row" data-home-id="${esc(id)}">
  <legend>Дім</legend>
  <div class="home-find"><label>Знайти місце за назвою<input name="homeFind" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="find-${esc(id)}" placeholder="Місто, регіон чи острів"></label>
   <ul class="home-find-options" id="find-${esc(id)}" role="listbox" hidden></ul></div>
  <div class="home-row-grid">
   <label>Назва дому<input name="homeName" maxlength="80" required value="${esc(h.name||'')}"></label>
   <label>Місце (необов’язково)<input name="homePlace" maxlength="120" value="${esc(h.place||'')}"></label>
   <label>З дати<input type="date" name="homeFrom" value="${esc(h.from||'')}"></label>
   <label>До дати<input type="date" name="homeUntil" value="${esc(h.until||'')}"></label>
   <label>Широта<input name="homeLat" type="text" spellcheck="false" required aria-describedby="hint-${esc(id)}" value="${esc(h.lat??'')}"></label>
   <label>Довгота<input name="homeLon" type="text" spellcheck="false" required aria-describedby="hint-${esc(id)}" value="${esc(h.lon??'')}"></label>
   <small id="hint-${esc(id)}">Виберіть місце за назвою вище або вставте обидві координати з Google Maps у будь-яке поле. Спершу широта.</small>
  </div>
  <div class="home-row-footer"><small>Якщо період не має початку чи кінця, залиште відповідну дату порожньою.</small>
   <button type="button" class="text-button" data-home-remove>Прибрати дім</button>
  </div>
 </fieldset>`;
}
function homeCoordinate(text){
 const raw=text.trim().replace('−','-').replace(',','.');
 // Very small coordinates already saved on the server can come back as e.g. 1e-7.
 return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e-\d{1,3})?$/.test(raw)?Number(raw):NaN;
}
function pasteHomeCoordinates(ev){
 const field=ev.target;
 if(field.name!=='homeLat'&&field.name!=='homeLon')return;
 const text=ev.clipboardData?.getData('text/plain')?.trim();
 if(!text)return;
 // A single decimal comma is ambiguous. Split at a bare comma only for dot-decimal pairs.
 const parts=text.includes(';')?text.split(';'):
  /,\s/.test(text)?text.split(/,\s+/):
  text.includes('.')&&text.includes(',')?text.split(','):
  /\s/.test(text)?text.split(/\s+/):
  [];
 if(parts.length!==2)return;
 const [lat,lon]=parts.map(homeCoordinate);
 if(!Number.isFinite(lat)||!Number.isFinite(lon))return;
 ev.preventDefault();
 const row=field.closest('.home-row');
 row.querySelector('[name="homeLat"]').value=String(lat);
 row.querySelector('[name="homeLon"]').value=String(lon);
 clearHomesPreview();
}
function renderHomes(){
 const form=$('#homes-form');
 if(!homesState||homesState.available===false){$('#admin-homes').hidden=true;return}
 $('#admin-homes').hidden=false;
 $('#homes-list').innerHTML=(homesState.homes||[]).map(homeRowMarkup).join('');
 const g=homesState.grouping||{};
 if(form.elements){
  if(form.elements.awayKm)form.elements.awayKm.value=g.awayKm??'';
  if(form.elements.weeklyHomeGroups)form.elements.weeklyHomeGroups.checked=!!g.weeklyHomeGroups;
 }
 $('#homes-undo').hidden=!homesState.undo;
 $('#homes-error').textContent='';
 clearHomesPreview();
}
function readHomesPayload(){
 const form=$('#homes-form');
 const rows=[...($('#homes-list').querySelectorAll?.('.home-row')||[])];
 const homes=[];
 for(let i=0;i<rows.length;i++){
  const row=rows[i],get=name=>row.querySelector(`[name="${name}"]`)?.value?.trim()??'';
  const name=get('homeName'),place=get('homePlace'),lat=homeCoordinate(get('homeLat')),lon=homeCoordinate(get('homeLon'));
  const from=get('homeFrom')||null,until=get('homeUntil')||null;
  if(!name)throw Error('Введіть назву для кожного дому.');
  if(!Number.isFinite(lat)||lat<-90||lat>90||!Number.isFinite(lon)||lon<-180||lon>180){
   row.querySelector(!Number.isFinite(lat)||Math.abs(lat)>90?'[name="homeLat"]':'[name="homeLon"]')?.focus?.();
   throw Error('Введіть широту від −90 до 90 і довготу від −180 до 180.');
  }
  if(from&&until&&from>until)throw Error('Дата початку не може бути пізнішою за дату завершення.');
  if(homes.some(h=>(!h.until||!from||from<=h.until)&&(!until||!h.from||h.from<=until))){
   row.querySelector('[name="homeFrom"]')?.focus?.();
   throw Error('Періоди проживання перетинаються. Наступний період має починатися після завершення попереднього.');
  }
  homes.push({id:row.dataset.homeId||('home-'+(i+1)),name,place,lat,lon,from,until});
 }
 const awayKm=Number(form.elements?.awayKm?.value);
 if(!Number.isInteger(awayKm)||awayKm<1||awayKm>2000)throw Error('Введіть відстань від 1 до 2000 км.');
 const grouping={awayKm,weeklyHomeGroups:!!form.elements?.weeklyHomeGroups?.checked};
 if(homesState?.grouping&&homesState.grouping.bridgeKm!==undefined)grouping.bridgeKm=homesState.grouping.bridgeKm;
 return {homes,grouping};
}
// A text-only index loads on demand. The album owns all event editing.
let eventSearch=null;
function resetEventSearch(){
 eventSearch=null;
 $('#event-index').open=false;
 $('#event-query').value='';
 $('#event-period').replaceChildren();$('#event-links').replaceChildren();
 $('#event-status').textContent='';$('#event-more').hidden=true;
}
// Match the album's generated day span against the actual event. A custom
// title can mention a different day. Always keep the full date searchable.
const indexMonth=new Intl.DateTimeFormat('en-GB',{month:'long',timeZone:'UTC'});
function titleHasDates(title,event,date){
 const suffix=title.split(' · ').pop().trim();
 if(suffix===date)return true;
 const {start:a,end:b=a}=event;
 if(!a||['unknown','year'].includes(event.datePrecision)||!/^\d{4}-\d{2}-\d{2}$/.test(a)||!b)return false;
 const end=b.slice(0,10),last=new Date(end),first=new Date(a);
 if(!Number.isFinite(+first)||!Number.isFinite(+last))return false;
 const single=a===end,iso=single?a:a+' — '+end;
 if(suffix===iso)return true;
 const day=d=>d.getUTCDate()+' '+indexMonth.format(d);
 const full=d=>day(d)+' '+d.getUTCFullYear();
 const span=single?full(first):
  a.slice(0,7)===end.slice(0,7)?first.getUTCDate()+'–'+full(last):
  (a.slice(0,4)===end.slice(0,4)?day(first):full(first))+' — '+full(last);
 return suffix===span||suffix===Locale.content(span);
}
function indexEvents(events){
 const rows=[];
 for(const event of events){
  if(event.deleted)continue;
  const hidden=new Set(event.hiddenPhotos||[]);
  const count=event.photos?.filter(photo=>!hidden.has(photo.id)&&!photo.hidden).length;
  if(!count)continue;
  const title=Locale.eventTitle(event)||'Без назви';
  const date=fmtPhotoDate(event)+(event.end&&event.end!==event.start&&event.datePrecision!=='year'?' – '+fmt(event.end):'');
  rows.push({id:event.id,title,kind:event.separate?'Фотосесія':event.shortTrip?'Коротка подорож':event.kind==='trip'?'Поїздка':'Подія',
   count,start:event.start||'',date,subtitle:titleHasDates(title,event,date)?'':date});
 }
 return rows.sort((a,b)=>b.start.localeCompare(a.start));
}
function drawEventSearch(more=false){
 if(!eventSearch?.rows)return;
 const q=$('#event-query').value.trim().toLocaleLowerCase(Locale.locale);
 const rows=eventSearch.rows.filter(e=>[e.title,e.kind,e.date,e.start].some(v=>v.toLocaleLowerCase(Locale.locale).includes(q)));
 const start=more?eventSearch.shown:0,end=Math.min(start+24,rows.length);
 const box=$('#event-links');
 if(!more)box.replaceChildren();
 const links=rows.slice(start,end).map(e=>`<a href="${esc(eventReturnLink(eventSearch.year,e.id))}"><span><strong>${esc(e.title)}</strong><small>${e.subtitle?esc(e.subtitle)+' · ':''}${photoWord(e.count)}</small></span><span>${esc(e.kind)} ›</span></a>`).join('');
 box.insertAdjacentHTML('beforeend',links);
 if(more)box.children[start]?.focus();
 eventSearch.shown=end;
 $('#event-status').textContent=rows.length?eventWord(rows.length)+' · '+end+' / '+rows.length:'Відповідних подій немає.';
 $('#event-more').hidden=end>=rows.length;
}
async function loadEventSearch(year){
 const picker=$('#event-period'),status=$('#event-status'),signal=tabSignal();
 const state={years:eventSearch?.years};
 eventSearch=state;
 $('#event-links').replaceChildren();$('#event-more').hidden=true;
 status.textContent='Відкриваємо…';
 try{
  if(!state.years){
   const library=await api('/api/library',undefined,signal);
   if(state!==eventSearch)return;
   state.years=(library.years||[]).filter(y=>y.photos>0).sort((a,b)=>String(a.year)==='unknown'?1:String(b.year)==='unknown'?-1:String(b.year).localeCompare(String(a.year)));
   picker.innerHTML=state.years.map(y=>`<option value="${esc(y.year)}">${esc(datesYearLabel(y.year))}</option>`).join('');
  }
  const entry=state.years.find(y=>String(y.year)===year)||state.years[0];
  if(!entry){status.textContent='Відповідних подій немає.';return}
  state.year=picker.value=String(entry.year);
  const page=await api(entry.url||'/api/library/year/'+encodeURIComponent(entry.year),undefined,signal);
  if(state!==eventSearch)return;
  state.rows=indexEvents(page.events||[]);
  drawEventSearch();
 }catch(err){
  if(state===eventSearch&&!isAbortError(err))status.textContent=err.message;
 }
}
$('#event-index').addEventListener('toggle',event=>{
 if(event.target.open&&activeTool==='homes')loadEventSearch($('#event-period').value);
 else eventSearch=null;
});
$('#event-period').onchange=event=>loadEventSearch(event.target.value);
$('#event-query').oninput=()=>drawEventSearch();
$('#event-more').onclick=()=>drawEventSearch(true);
$('#event-refresh').onclick=()=>{
 const year=$('#event-period').value;eventSearch=null;loadEventSearch(year);
};
// This list reflects saved settings. Editing the form never changes the list.
const tripQueuePath='/api/admin/homes/questions';
let tripQueue=null,tripLoading=0;
function resetTripQueue(){
 tripLoading++;
 tripQueue=null;
 const box=$('#trip-decisions');
 box.hidden=true;box.replaceChildren();
 for(const id of ['guide-trips','held-trips']){
  const link=$('#'+id);if(link){link.hidden=true;link.textContent=''}
 }
}
function tripCountLink(id,count){
 const link=$('#'+id);
 if(!link)return;
 link.hidden=!count;
 if(id==='guide-trips'&&$('#trip-guide-item'))$('#trip-guide-item').hidden=!count;
 link.textContent=count?'Фото для розгляду · '+count:'';
}
async function tripGuide(id,version){
 tripCountLink(id,0);
 try{
  const result=await api(tripQueuePath+'?count=1',undefined,tabSignal());
  if(version===navigation)tripCountLink(id,result.total);
 }catch(err){if(!isAbortError(err)&&version===navigation)tripCountLink(id,0)}
}
function tripCard(row){
 const why=row.reason||[],names=(row.people||[]).join(', ');
 const notes=[];
 if(why.includes('no_location'))notes.push('Немає GPS-координат');
 if(why.includes('trip_dates')&&row.trip)notes.push('Близько до дат подорожі '+row.trip);
 if(why.includes('near_trip'))notes.push('Місце й час зйомки близькі до цієї подорожі');
 if(row.protected)notes.push('Подія змінилася. Щоб перемістити це фото, відкрийте його подію в альбомі.');
 if(why.includes('travellers'))notes.push('На фото є учасники подорожі');
 if(names)notes.push('На фото · '+names);
 const pick=row.later?'later':row.suggested||'later';
 const option=(key,text)=>'<option value="'+esc(key)+'"'+(key===pick?' selected':'')+'>'+esc(text)+'</option>';
 const trips=row.options.map(o=>option(o.key,'Додати до подорожі “'+(o.title||o.place||fmt(o.date))+'”'+(o.date&&(o.title||o.place)?' · '+fmt(o.date):''))).join('');
 return '<article class="trip-decision" data-question="'+esc(row.photo)+'">'+
  '<img class="review-thumb" tabindex="0" role="button" loading="lazy" src="'+esc(row.thumb)+'" data-full="'+esc(row.full)+'" alt="Відкрити ціле фото">'+
  '<div class="trip-reasons"><strong>'+esc(fmt(row.date))+'</strong><p>'+esc(notes.join(' · ')||'Перевірте, до якої події належить фото.')+'</p>'+
  (row.event&&row.year?'<a href="'+esc(eventReturnLink(row.year,row.event))+'">Відкрити цю подію</a>':'')+'</div>'+
  '<div class="trip-place"><label>Куди додати це фото?'+
  '<select data-initial="'+esc(pick)+'">'+trips+(row.protected||row.home===false?'':option('home','Удома того тижня'))+(row.protected?'':option('own','Окрема подія'))+option('later','Вирішити пізніше')+'</select></label>'+
  '<button class="secondary" type="button" data-place>Застосувати вибір</button></div></article>';
}
function drawTripQueue(list){
 const box=$('#trip-decisions');
 const {total,rows,offset,suggestedCount,undo}=list;
 tripQueue=list;
 box.hidden=false;
 const button=(label,action)=>'<button type="button" class="text-button" '+action+'>'+label+'</button>';
 box.innerHTML='<div class="trip-actions"><h3>Фото для розгляду · '+total+'</h3>'+
  (undo?button('Скасувати останній вибір','data-trip-undo'):'')+'</div>'+
  (total?'<p class="muted">«Окрема подія» залишає одне фото поза подорожжю та домашнім тижнем. «Вирішити пізніше» залишає фото тут і пропускає його під час масового додавання.</p>':'<p class="muted">Усі фото з подорожей розглянуто.</p>')+
  (suggestedCount?'<button type="button" class="primary" data-trip-all>Додати всі до запропонованих подорожей · '+suggestedCount+'</button>':'')+
  '<p role="alert"></p>'+rows.map(tripCard).join('')+
  (total>rows.length?'<div class="trip-actions">'+
   (offset?button('Попередня сторінка','data-queue-offset="'+Math.max(0,offset-list.limit)+'"'):'')+
   '<span>'+(offset+1)+'–'+(offset+rows.length)+' / '+total+'</span>'+
   (offset+rows.length<total?button('Наступна сторінка','data-queue-offset="'+(offset+list.limit)+'"'):'')+'</div>':'');
}
async function loadTripQueue(offset=0,focus=false){
 const version=navigation,id=++tripLoading;
 const box=$('#trip-decisions');
 if(box.hidden){
  box.hidden=false;
  box.innerHTML='<p role="status">Перевіряємо фото з подорожей…</p>';
 }
 try{
  const list=await api(tripQueuePath+'?offset='+offset,undefined,tabSignal());
  if(version!==navigation||id!==tripLoading)return;
  if(!Array.isArray(list.rows)){box.hidden=true;return}
  drawTripQueue(list);
  if(focus)box.focus();
 }catch(err){
  if(isAbortError(err)||version!==navigation||id!==tripLoading)return;
  tripQueue=null;
  box.hidden=err.status===404;
  box.innerHTML='<p role="alert">'+esc(err.message)+'</p><button class="text-button" type="button" data-queue-offset="0">Спробувати ще раз</button>';
 }
}
function tripStillOpen(body){
 // After a refused answer the list is fresh. Try one single answer once more if the same choice is still offered
 // there. Add all is never repeated: the fresh list may suggest other trips, so it needs a new click.
 const list=tripQueue;
 if(!list||!body.photo)return false;
 const row=list.rows.find(r=>r.photo===body.photo);
 return !!row&&!row.protected&&(body.choice==='own'||(body.choice==='home'&&row.home)||row.options.some(o=>o.key===body.choice));
}
async function answerTrip(body,undo=false,again=false){
 const version=navigation,box=$('#trip-decisions'),list=tripQueue;
 if(!list||box.inert)return;
 box.inert=true;
 const status=box.querySelector('[role=alert]');
 status.textContent=undo?'Відновлюємо фото з подорожей…':'Зберігаємо ваш вибір…';
 const id=++tripLoading;
 try{
  const result=await api(tripQueuePath+(undo?'/undo':'/apply'),undo?{undo:list.undo}:{...body,version:list.version});
  if(version!==navigation||id!==tripLoading)return;
  clearHomesPreview();
  if(!undo&&body.choice!=='later'&&homesState){
   homesState.undo=null;
   $('#homes-undo').hidden=true;
  }
  if($('#event-index').open)$('#event-refresh').click();
  toast(undo?'Вибір події скасовано.':body.choice==='later'?'Відкладено.':
   'Фото розподілено · '+result.changed+(result.skipped?' · Ще вирішити · '+result.skipped:''));
  await loadTripQueue(list.offset);
  // The days of the photos that stayed, with the reason of each.
  const left=new Map(),alert=box.querySelector('[role=alert]');
  for(const p of result.problems||[])left.set(p.error,(left.get(p.error)||new Set()).add(p.date?fmt(p.date):'?'));
  if(left.size&&alert)alert.textContent=[...left].map(([why,days])=>[...days].join(', ')+': '+Locale.error(why)).join(' ');
 }catch(err){
  if(version!==navigation||id!==tripLoading)return;
  if(err.status===409){
   await loadTripQueue(list.offset);
   if(!undo&&!again&&body.choice!=='later'&&version===navigation&&tripStillOpen(body)){
    box.inert=false;
    // Await it, so this call's finally does not unlock the list while the retry is still saving.
    return await answerTrip(body,false,true);
   }
   toast('Альбом змінився. Показано актуальний список.');
  }else{
   status.textContent=err.message;
   status.scrollIntoView({block:'nearest'});
  }
 }finally{box.inert=false}
}
$('#trip-decisions').addEventListener('change',ev=>{
 const box=ev.currentTarget,bulk=box.querySelector('[data-trip-all]');
 if(!bulk)return;
 const changed=Array.from(box.querySelectorAll('select')).some(s=>s.value!==s.dataset.initial);
 bulk.disabled=changed;
 box.querySelector('[role=alert]').textContent=changed?'Перш ніж додати всі фото, застосуйте змінений вибір.':'';
});
$('#trip-decisions').addEventListener('click',ev=>{
 const btn=ev.target.closest('button');
 if(!btn)return;
 if(btn.hasAttribute('data-queue-offset'))return loadTripQueue(Number(btn.dataset.queueOffset),true);
 if(btn.hasAttribute('data-trip-undo'))return answerTrip({},true);
 if(btn.hasAttribute('data-trip-all'))return answerTrip({all:true});
 if(btn.hasAttribute('data-place')){
  const card=btn.closest('[data-question]');
  return answerTrip({photo:card.dataset.question,choice:card.querySelector('select').value});
 }
});
async function loadHomes(){
 resetTripQueue();
 const version=navigation;
 let next;
 try{next=await api('/api/admin/homes',undefined,tabSignal())}
 catch(err){if(isAbortError(err)||version!==navigation)return;if(err.status!==404)throw err;next={available:false}}
 if(version!==navigation)return;
 homesState=next;
 renderHomes();rememberForm('homes');
 if(next.available!==false)await loadTripQueue();
 if(version===navigation)$('#home-rules').open=!tripQueue?.total;
}
let tripPicks={},tripPage=0,tripRows=[];
function showTripPage(){
 const area=$('#trip-review');
 area.hidden=!tripRows.length;
 if(!tripRows.length){area.replaceChildren();return}
 const size=12, pages=Math.ceil(tripRows.length/size);
 tripPage=Math.min(tripPage,pages-1);
 const items=tripRows.slice(tripPage*size,(tripPage+1)*size).map(item=>{
  const selected=tripPicks[item.photo]||'';
  const option=(value,label)=>`<option value="${esc(value)}" ${selected===value?'selected':''}>${esc(label)}</option>`;
  const options=option('','Лише в «Подорожах»')+option('confirm','Підтвердити коротку подорож');
  return `<label class="trip-question"><img loading="lazy" alt="" src="${esc(item.thumb)}" data-full="${esc(item.full||`/api/admin/media/${encodeURIComponent(item.photo)}/full`)}" tabindex="0">
   <strong>Коротка подорож</strong>
   <span>${esc(item.date.replace('T',' '))}</span><select data-trip-choice="${esc(item.photo)}">${options}</select></label>`;
 }).join('');
 area.innerHTML=`<h3>Перевірити фото з подорожей · ${tripRows.length}</h3>
 <p>Спірні фото залишаються окремо. Короткі подорожі до підтвердження видно лише в розділі «Подорожі».</p>
 <div class="trip-questions">${items}</div><div class="settings-actions">
 <button type="button" class="quiet" data-trip-offset="-1" ${!tripPage?'disabled':''}>Попередня сторінка</button>
 <span>${tripPage+1} / ${pages}</span>
 <button type="button" class="quiet" data-trip-offset="1" ${tripPage+1>=pages?'disabled':''}>Наступна сторінка</button>
 <button type="button" class="secondary" data-trip-recalc>Оновити попередній перегляд</button></div>`;
}
function editHomes(ev){
 const field=ev.target;
 if(!field.matches?.('[data-trip-choice]')){clearHomesPreview();return}
 if(field.value)tripPicks[field.dataset.tripChoice]=field.value;
 else delete tripPicks[field.dataset.tripChoice];
 homesPreview=null;
 $('#homes-apply').disabled=true;
 $('#homes-error').textContent='Оновіть попередній перегляд перед застосуванням змін.';
}
$('#trip-review').addEventListener('click',ev=>{
 const btn=ev.target.closest('button');
 if(!btn)return;
 if(btn.hasAttribute('data-trip-recalc'))return previewHomes({...tripPicks},tripPage);
 if(btn.dataset.tripOffset){
  tripPage+=Number(btn.dataset.tripOffset);
  showTripPage();
  $('#trip-review').focus();
 }
});
async function previewHomes(choices={},page=0){
 clearHomesPreview();
 const revision=homesRevision;
 const btn=$('#homes-preview-btn');
 let payload;
 try{payload=readHomesPayload()}catch(err){$('#homes-error').textContent=err.message;return false}
 btn.disabled=true;
 btn.textContent='Обчислюємо зміни…';
 try{
  if(Object.keys(choices).length)payload.choices=choices;
  const result=await api('/api/admin/homes/preview',payload);
  if(revision!==homesRevision)return false;
  tripRows=result.short||[];
  tripPage=page;tripPicks={...choices};
  showTripPage();
  $('#homes-apply').disabled=false;
  homesPreview={...payload,ticket:result.ticket,before:result.before,after:result.after,moved:result.moved};
  $('#homes-preview-title').textContent=`Фото, що перейдуть до іншої події · ${result.moved}`;
  const trips=Number.isInteger(result.tripsAfter)?` · Поїздки ${result.tripsBefore} → ${result.tripsAfter}`:'';
  $('#homes-preview-detail').textContent=`Події ${result.before} → ${result.after}`+trips+
   (result.typeOnly?` · Лише тип ${result.typeOnly}`:'')+(result.kept?.length?` · Залишено без змін ${result.kept.length}`:'');
  if(result.pending?.length)$('#homes-preview-detail').textContent+=' · Фото для розгляду після застосування · '+result.pending.length;
  if(result.kept?.length){
   const list=document.createElement('ul');
   for(const g of result.kept){
    const row=document.createElement('li');
    const days=g.start===g.end?g.start:`${g.start} – ${g.end}`;
    row.textContent=g.reason==='noHome'?`${g.title} — для дат ${days} не вказано дім. Додайте дім для цих дат і перегляньте ще раз.`:
     g.reason==='tooFew'?`${g.title} — місце відоме лише для одного фото, тому тип не змінено.`:
     `${g.title} — Змішана подія, потрібен поділ · Вдома ${g.home} · У подорожі ${g.away} · Без даних про місце ${g.unknown}`;
    list.append(row);
   }
   $('#homes-preview-detail').append(list);
  }
  if(typeof ShortHome!=='undefined')ShortHome.preview(result,$('#homes-preview-detail'));
  btn.hidden=true;
  $('#homes-preview').hidden=false;
  $('#homes-preview').focus();
  $('#homes-preview').scrollIntoView({block:'nearest'});
  return true;
 }catch(err){if(revision===homesRevision)$('#homes-error').textContent=err.message;return false}
 finally{btn.disabled=false;btn.textContent='Переглянути зміни'}
}
async function applyHomes(){
 if(!homesPreview)return false;
 const preview=homesPreview;
 $('#homes-error').textContent='';
 const btn=$('#homes-apply');
 if(btn)btn.disabled=true;
 try{
  const result=await api('/api/admin/homes/apply',{homes:preview.homes,grouping:preview.grouping,ticket:preview.ticket,...(preview.choices?{choices:preview.choices}:{})});
  if(!homesState)return false;
  homesState={...homesState,homes:preview.homes,grouping:preview.grouping,undo:result.undo||null};
  clearHomesPreview();
  $('#homes-undo').hidden=!homesState.undo;
  if(typeof ShortHome!=='undefined')ShortHome.clear();
  rememberForm('homes');
  toast(`Групування оновлено. Подій тепер: ${result.after}.`);
  await loadTripQueue();
  if($('#event-index').open)$('#event-refresh').click();
  return true;
 }catch(err){
  if(err.status===409){clearHomesPreview();$('#homes-error').textContent='Події змінилися під час перегляду. Натисніть «Переглянути зміни» ще раз.'}
  else $('#homes-error').textContent=err.message;
  return false;
 }finally{if(btn)btn.disabled=false}
}
async function undoHomes(){
 if(!homesState?.undo)return false;
 $('#homes-error').textContent='';
 const btn=$('#homes-undo');
 if(btn)btn.disabled=true;
 try{
  await api('/api/admin/homes/undo',{undo:homesState.undo});
  toast('Зміну групування скасовано.');
  await loadHomes();
  if($('#event-index').open)$('#event-refresh').click();
  return true;
 }catch(err){$('#homes-error').textContent=err.message;return false}
 finally{if(btn)btn.disabled=false}
}
$('#home-add').onclick=()=>{
 $('#homes-list').insertAdjacentHTML('beforeend',homeRowMarkup({}));
 clearHomesPreview();
 $('#homes-list').querySelector('.home-row:last-child [name="homeName"]')?.focus();
};
$('#homes-list').addEventListener('paste',pasteHomeCoordinates);
// Find a home by name: the album's own place list fills the place name and both coordinates.
let homeFindTimer=0,homeFindAsked=0;
function homePlaceLabel(p){const uk=(typeof Locale!=='undefined'?Locale.lang:document.documentElement?.lang)==='uk',country=typeof Locale!=='undefined'?Locale.content(p.country):p.country;return [uk&&p.nameUk||p.name,p.kind==='city'?(uk&&p.regionUk||p.region):'',country].filter((v,i,a)=>v&&a.indexOf(v)===i).join(', ')}
async function homeFind(input){
 const row=input.closest('.home-row'),box=row?.querySelector('.home-find-options'),asked=++homeFindAsked,text=input.value.trim();
 if(!box)return;
 const show=list=>{row._places=list;box.innerHTML=list.map((p,i)=>`<li role="option" tabindex="-1" data-home-place="${i}">${esc(homePlaceLabel(p))}</li>`).join('');box.hidden=!list.length;input.setAttribute('aria-expanded',String(!!list.length))};
 if(text.length<2)return show([]);
 try{const r=await fetch('/api/admin/places?q='+encodeURIComponent(text),{cache:'no-store',credentials:'same-origin'});const d=r.ok?await r.json():{places:[]};if(asked===homeFindAsked)show(Array.isArray(d.places)?d.places:[])}
 catch{if(asked===homeFindAsked)show([])}
}
function homePick(row,i){
 const p=row._places?.[i];if(!p)return;
 const place=row.querySelector('[name="homePlace"]'),label=homePlaceLabel(p);
 if(!place.value.trim()||place.value===row.dataset.foundPlace)place.value=label;
 row.dataset.foundPlace=label;
 row.querySelector('[name="homeLat"]').value=String(p.lat);
 row.querySelector('[name="homeLon"]').value=String(p.lon);
 const find=row.querySelector('[name="homeFind"]');find.value=label;find.setAttribute('aria-expanded','false');
 row.querySelector('.home-find-options').hidden=true;
 clearHomesPreview();
}
$('#homes-list').addEventListener('input',ev=>{if(ev.target.name==='homeFind'){clearTimeout(homeFindTimer);homeFindTimer=setTimeout(()=>homeFind(ev.target),200)}});
$('#homes-list').addEventListener('keydown',ev=>{
 const li=ev.target.closest?.('[data-home-place]'),row=ev.target.closest?.('.home-row');if(!row)return;
 const box=row.querySelector('.home-find-options');
 if(ev.target.name==='homeFind'&&!box.hidden&&ev.key==='ArrowDown'){ev.preventDefault();box.firstElementChild?.focus()}
 else if(ev.target.name==='homeFind'&&ev.key==='Enter'){ev.preventDefault();if(row._places?.length===1)homePick(row,0)}
 else if(li&&(ev.key==='Enter'||ev.key===' ')){ev.preventDefault();homePick(row,+li.dataset.homePlace)}
 else if(li&&ev.key==='ArrowDown'){ev.preventDefault();(li.nextElementSibling||li).focus()}
 else if(li&&ev.key==='ArrowUp'){ev.preventDefault();(li.previousElementSibling||row.querySelector('[name="homeFind"]')).focus()}
 else if(ev.key==='Escape'&&!box.hidden){ev.preventDefault();box.hidden=true;row.querySelector('[name="homeFind"]').focus()}
});
$('#homes-list').addEventListener('click',ev=>{
 const found=ev.target.closest('[data-home-place]');
 if(found){homePick(found.closest('.home-row'),+found.dataset.homePlace);return}
 const rem=ev.target.closest('[data-home-remove]');
 if(rem){rem.closest('.home-row').remove();clearHomesPreview()}
});
$('#homes-form').addEventListener('input',editHomes);
$('#homes-form').addEventListener('change',editHomes);
$('#homes-form').onsubmit=ev=>{ev.preventDefault();previewHomes()};
$('#homes-apply').onclick=()=>applyHomes();
$('#homes-undo').onclick=()=>undoHomes();
// Trip names: rename automatic trips from the offline place list. Photos never move.
// The preview's ticket and the latest rename's undo token are kept apart, so a new preview keeps Undo working.
var tripNames=null,tripNamesUndo=null;
function resetTripNames(){
 tripNames=null;
 $('#trip-names-result').hidden=true;$('#trip-names-list').replaceChildren();$('#trip-names-error').textContent='';
}
async function previewTripNames(){
 const version=navigation,btn=$('#trip-names-preview');
 resetTripNames();btn.disabled=true;
 try{
  const p=await api('/api/admin/homes/names/preview',{});
  if(version!==navigation)return;
  tripNames={ticket:p.ticket};
  const skipped=[p.manual?'Змінені вами назви, залишено ·'+' '+p.manual:'',p.familyPlace?'Названі за вашими місцями, залишено ·'+' '+p.familyPlace:''].filter(Boolean).join(' · ');
  $('#trip-names-status').textContent=(p.renamed?'Поїздок для перейменування ·'+' '+p.renamed:'Усі назви поїздок актуальні.')+(skipped?' · '+skipped:'');
  $('#trip-names-list').innerHTML=p.changes.map(c=>`<li>${esc(Locale.content(c.before))} → <strong>${esc(Locale.lang==='uk'?c.titleUk:c.title)}</strong></li>`).join('')+
   (p.renamed>p.changes.length?`<li>…</li>`:'');
  $('#trip-names-apply').hidden=!p.renamed;
  $('#trip-names-result').hidden=false;$('#trip-names-result').focus();
 }catch(err){if(version===navigation)$('#trip-names-error').textContent=err.message}
 finally{btn.disabled=false}
}
async function applyTripNames(){
 const version=navigation,btn=$('#trip-names-apply');
 if(!tripNames?.ticket)return;
 btn.disabled=true;
 try{
  const r=await api('/api/admin/homes/names/apply',{ticket:tripNames.ticket});
  if(version!==navigation)return;
  resetTripNames();tripNamesUndo=r.undo||tripNamesUndo;
  $('#trip-names-undo').hidden=!tripNamesUndo;
  toast('Перейменовано поїздок ·'+' '+r.renamed);
 }catch(err){
  if(version!==navigation)return;
  $('#trip-names-error').textContent=err.status===409?'Альбом змінився. Перегляньте нові назви ще раз.':err.message;
  $('#trip-names-apply').hidden=err.status===409;
 }finally{btn.disabled=false}
}
async function undoTripNames(){
 const version=navigation,btn=$('#trip-names-undo');
 if(!tripNamesUndo)return;
 btn.disabled=true;
 try{
  await api('/api/admin/homes/names/undo',{undo:tripNamesUndo});
  if(version!==navigation)return;
  tripNamesUndo=null;resetTripNames();btn.hidden=true;toast('Назви поїздок відновлено.');
 }catch(err){
  if(version!==navigation)return;
  // Keep the token for another try unless the server says the rename can no longer be undone.
  if(err.status===409){tripNamesUndo=null;btn.hidden=true}
  $('#trip-names-error').textContent=err.status===409?'Ці поїздки змінилися після перейменування, тож скасувати його вже не можна.':err.message;
 }finally{btn.disabled=false}
}
$('#trip-names-preview').onclick=()=>previewTripNames();
$('#trip-names-apply').onclick=()=>applyTripNames();
$('#trip-names-undo').onclick=()=>undoTripNames();
