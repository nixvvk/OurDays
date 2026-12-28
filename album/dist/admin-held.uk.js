'use strict';
// "Held at upload": uploads that were held back when they were checked and that nobody has decided since.
let heldKind='all',held=null,heldOffset=0,heldLimit=48;const heldSelected=new Set(),heldChecked=new Map();const heldPeople=new Map();  // held photo -> the family members ticked on its card
// The page can predate an import or a rename. Read names and choices together.
function heldLabels(){
 const settings=window.AlbumSettings||{};
 const source=held?.sourceLanguage||settings.site?.sourceLanguage;
 const labels=new Map();
 for(const m of held?.members??settings.members??[]){
  const n=m.name;
  const name=typeof n==='string'?n:[n?.[Locale.lang],n?.[source],n?.en,n?.uk].find(v=>typeof v==='string'&&v.trim());
  if(m.id&&name?.trim()&&name.trim()!==m.id)labels.set(m.id,name.trim());
 }
 return labels;
}
function archiveChoice(p){return !p.private&&(p.document?p.documentPrintProof:p.archiveProof)}
// A picture with a recorded date is seldom an old print. It needs no button of its own: tick it and use the one above.
function archiveButton(p){return archiveChoice(p)&&(p.document||!p.date)}
function heldEligible(p){return !p.private||heldChecked.has(p.id)}
function privateTab(kind){return ['sensitive','recheck','flagged','unverified'].includes(kind)}
function resumeTab(kind){return kind==='sensitive'||kind==='recheck'}
function renderHeld(){
 heldChecked.clear();
 const c=held.available?held.counts:null;$('#admin-held').hidden=!c||!(held.total||held.last||held.exact);
 if(!c)return;
 const categories={all:'Усі на перевірці',...(held.totals?.sensitive!=null?{sensitive:'Приватна перевірка',unmatched:'Потрібні дані'}:{}),document:'Документи й знімки екрана',...(held.totals?.ordinary>0?{ordinary:'Імовірно звичайні фото'}:{})};
 const sortingPrints=heldKind==='prints'||heldKind==='undated';
 if(held.totals?.prints||heldKind==='prints')categories.prints='Старі фото';
 if(held.totals?.undated||heldKind==='undated')categories.undated='Інші фото без дати';
 const guide=$('#held-guidance');
 if(guide){
  guide.hidden=heldKind!=='document'&&!privateTab(heldKind);
  guide.innerHTML=guide.hidden?'':heldKind==='document'?
   'Вирішіть, які відкладені знімки додати до альбому. <a href="?sort=sensitive#admin-held">Далі · Приватна перевірка</a>':
   'Позначка є підказкою. Незавершена перевірка означає, що альбом не зміг перевірити цей знімок. <a href="#admin-review">Перевірити приватність фото</a>';
  if(held.arriving){guide.hidden=false;guide.innerHTML+=' Імпорт ще триває. Його фото поки немає в цьому списку.'}
 }
 $('#held-tabs').hidden=!c.unsure;
 $('#held-tabs').innerHTML=Object.entries(categories).map(([id,label])=>
  `<button type="button" data-import="${esc(id)}" aria-pressed="${id===heldKind}">${label} · ${esc(id==='all'?c.unsure:held.totals[id])}</button>`).join('');
 const more=c.unsure&&!held.totals?.sensitive&&heldKind==='all'? `<button type="button" class="admin-delete held-all" data-held-step="dismiss-unsure">Відкласти всі фото на перевірці (${c.unsure})</button>`:'';
 $('#held-groups').innerHTML=heldRecheckPanel()+`<div class="held-group" ${held.exact?'':'hidden'}><p><strong>Пропущено точних дублікатів · ${held.exact||0}</strong><small>За весь час імпорту. Нічого робити не потрібно.</small></p></div>
<div class="held-group" ${c.copy?'':'hidden'}><p><strong>Те саме зображення вже є в альбомі: ${c.copy}</strong><small>Збережено або надіслано двічі. Якщо їх відкласти, в альбомі нічого не зміниться.</small></p><button type="button" class="admin-restore" data-held-step="dismiss-copies" ${c.copy?'':'disabled'}>Відкласти їх</button></div>
<div class="held-group" ${c.frame?'':'hidden'}><p><strong>Інший кадр моменту, який уже є в альбомі: ${c.frame}</strong><small>Зроблено в межах хвилини від фото, яке є в альбомі. Кожен кадр додається за цим фото, з його людьми й місцем. Альбом і далі показує те саме фото, а додані кадри відкриваються зі значка серії на ньому.</small></p><button type="button" class="admin-restore" data-held-step="add-frames" ${c.frame?'':'disabled'}>Додати їх за їхніми фото</button></div>
<div class="held-group" ${c.unsure?'':'hidden'}><p>${sortingPrints?'<strong>Старі фото</strong><small>Перевірте знімки перед публікацією. Додайте лише старі родинні фото. Імена й дати можна вказати пізніше в розділі «Виправити дати».</small>':'<strong>Перш ніж додати фото</strong><small>Перевірте людей, дату й приватність кожного фото. Схожі фото групуються після імпорту.</small>'}</p>${more}</div>`;
 const last=held.last;$('#held-last').hidden=!last;
 if(last){const what=last.manual?`додано до альбому · ${esc(last.added)}`:last.added?`додано за їхніми фото: ${esc(last.added)}`:`відкладено: ${esc(last.photos)}`;$('#held-last').innerHTML=`Останній крок, ${esc(new Date(last.at).toLocaleString(Locale.locale))}: ${what}. <button type="button" class="text-button" data-held-undo="${esc(last.batch)}">Скасувати цей крок</button>`}
 const archiveLink=$('#name-old-photos');
 if(archiveLink)archiveLink.hidden=!held.last?.added&&!data?.years?.some(y=>String(y.year)==='unknown');
 const labels=heldLabels();
 for(const selected of heldPeople.values())for(const id of selected)if(!labels.has(id))selected.delete(id);
 const grid=$('#held-unsure');
 if(!held.unsure.length){grid.textContent=c.unsure?'У цій категорії нічого немає.':'';return}

 HeldNames.fill(labels);
 grid.innerHTML=heldToolbar(labels)+'<div class="admin-grid held-grid">'+
  held.unsure.map(p=>heldCard(p,p.privacyResult||heldKind)).join('')+'</div>';
 // The mixed private view has one category per photo. Only the chosen tab
 // controls whether the browser loads previews.
 function heldCard(p,heldKind){
  const suggested=(p.suggested||[]).filter(id=>labels.has(id));
  // The admin page shows every photo directly. Only an administrator can open it.
  const covered=false;
  return `<article class="admin-photo held-card" data-held="${esc(p.id)}">
   <label class="admin-pick" ${p.private?'hidden':''}><input type="checkbox" data-held-pick ${p.private?'disabled':''} aria-label="Вибрати фото на перевірці"></label>
   ${covered?'<button type="button" class="private-reveal" data-reveal>Показати приватне фото</button>':''}
   <a href="${esc(p.full)}" target="_blank" rel="noopener" ${covered?'hidden':''}><img loading="${p.printProof?'eager':'lazy'}" decoding="async" ${covered?'data-src':'src'}="${esc(p.thumb)}" data-full="${esc(p.full)}" alt="Приватне фото"></a>
   <div class="admin-photo-body"><small>Приватне фото · ${esc(fmt(p.date))||'Без дати зйомки'}</small>
   ${'sender' in p?`<small class="held-sender">${esc(senderLabel(p.sender))}</small>`:''}
   ${p.printKind?`<strong>${p.printKind==='mono'?'Можливо, старе фото · обличчя на чорно-білому знімку':p.printKind==='sepia'?'Можливо, старе фото · обличчя на знімку в тонах сепії':'Фото без дати'}</strong>${p.printProof?'':'<small>Старі фото можна додати без дати та імен.</small>'}`:p.awaitPeople&&!p.private&&!p.document?'<strong>Імпортовано без імен</strong><small>Виберіть, хто тут є, або перегляньте пропозиції в розділі підтвердження людей. До підтвердження або перевірки імені фото залишиться приватним.</small>':''}
   ${p.petLabel?`<small>Тварина · ${esc(labels.get(p.petLabel)||'')}</small>`:''}
   ${p.petFound?'<strong class="paper-alert">Програма знайшла тварину</strong>':''}
   ${p.needPeople?'<small>Відправник просив фото, де є щонайменше двоє членів родини</small>':''}
   ${p.screenshot?'<strong class="paper-alert">Схоже на знімок екрана</strong>':p.document?'<strong class="paper-alert">Схоже на документ</strong>':''}${p.private?`<strong class="paper-alert">${held.recheck&&heldKind==='recheck'?'Оголеності не виявлено':held.recheck&&heldKind==='unverified'?'Потрібна ручна перевірка':p.unavailable?'Перевірку приватності не завершено':'Можливо інтимне'}</strong><small data-private-note>${heldKind==='recheck'?'Перегляньте тут або відновіть імпорт перевірених фото вище.':'Перевірте окремо, перш ніж показати іншим.'}</small><button type="button" class="held-confirm" data-held-confirm hidden>Можна показати всім · вибрати</button>`:''}
   ${archiveButton(p)?'<button type="button" class="admin-restore" data-print-document disabled>Додати до старих фото</button><small>Це перезняте старе фото? Рік та імена можна не вказувати.</small>':''}
   ${HeldDates.field(p)}
   ${p.unmapped||suggested.length<(p.suggested||[]).length?'<strong class="paper-alert">Перевірте імена з фототеки</strong>':''}
   ${suggested.length?`<small>Імена з імпорту · ${suggested.map(id=>esc(labels.get(id))).join(', ')}</small>`:''}
   ${HeldNames.note(p,labels)}
   ${p.printProof?'<details><summary>Позначити людей (необов’язково)</summary>':'<small>Кого позначити під час додавання?</small>'}
   <div class="held-people" role="group" aria-label="Хто на фото">${[...labels].map(([id,name])=>
    `<button type="button" class="held-person" data-person="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
   ${p.printProof?'</details>':''}<button type="button" class="admin-restore" data-held-add disabled>${p.printProof?'Додати до старих фото':'Додати до альбому'}</button><button type="button" class="admin-delete" data-held-dismiss>Відкласти</button></div></article>`;
 }
}
function heldRecheckPanel(){
 const cleared=held.totals?.cleared;
 if(!held.totals?.sensitive&&!cleared)return '';
 const counts=held.recheck;
 if(!counts&&cleared)return `<div class="held-group"><p><strong>Більше не позначені як приватні · ${cleared}</strong><small>Альбом навчився з ваших відповідей. Ці фото й далі чекають тут. Нічого не опубліковано.</small></p><button class="admin-restore" type="button" data-import="recheck">Переглянути їх</button></div>`;
 if(!counts)return `<div class="held-group"><p><strong>Приватна перевірка</strong><small>Повторно перевірте відкладені фото на оголеність за збереженими результатами. Нічого не буде опубліковано.</small></p><button class="admin-restore" type="button" data-import="recheck">Повторно перевірити приватні фото</button></div>`;
 const count=resumeTab(heldKind)?(held.resumeParts||[]).reduce((n,p)=>n+p.photos.length,0):0;
 const tabs={recheck:'Оголеності не виявлено',flagged:'Можлива оголеність',unverified:'Потрібна ручна перевірка'};
 return `<div class="held-group"><div><strong>Повторна перевірка приватності</strong>
 <small>Перевірка нічого не змінює. Позначені фото, знімки без результатів і попередні рішення залишаються приватними.</small>
 <div class="people-tabs">${Object.entries(tabs).map(([id,label])=>
  `<button type="button" data-import="${id}" aria-pressed="${id===heldKind}">${label} · ${Number(counts[id])}</button>`).join('')}</div>
 ${count?'<div class="resume-imports"><button type="button" class="primary" data-resume-cleared>Відновити імпорт перевірених фото ('+count+')</button><small>Поверніть до імпорту всі придатні фото без ознак оголеності з усіх сторінок. Вибирати їх окремо не потрібно. Готові фото побачить родина.</small></div><small role="status" id="resume-progress"></small>':
   resumeTab(heldKind)&&counts.recheck?'<small>Разом можна відновити лише завершені імпорти. Решту фото перевірте окремо.</small>':''}
 </div></div>`;
}
async function resumeCleared(){
 const snapshot=held,parts=snapshot?.resumeParts||[];
 const total=parts.reduce((n,p)=>n+p.photos.length,0);
 if(!total||!resumeTab(heldKind))return;
 if(!await askAdmin('held','Відновити імпорт перевірених фото ('+total+')?','Відновити імпорт',
   'Це стосується всіх сторінок завершених імпортів. Родина побачить готові фото. Фільтр може пропустити оголеність. Документи, відсутні дані та непідтверджені імена потребують окремої перевірки.'))return;
 if(snapshot!==held||!resumeTab(heldKind))return;
 await heldRun(async()=>{
  let done=0,added=0;
  const summary=()=>'Повернуто до імпорту · '+done+' / '+total+' · '+'Додано до альбому · '+added;
  const progress=$('#resume-progress');
  try{
   for(const part of parts){
    if(snapshot!==held||!resumeTab(heldKind))return;
    if(progress)progress.textContent=summary();
    const result=await api('/api/admin/held/resume-cleared',{...part,confirmed:true});
    done+=result.resumed;added+=result.added;
    for(const id of part.photos){heldPeople.delete(id);heldSelected.delete(id);heldChecked.delete(id)}
   }
   toast(summary());
  }catch(err){
   if(snapshot===held)toast('Імпорт призупинено. Оновіть сторінку й перевірте решту фото. '+summary());
  }finally{
   if(snapshot===held){
    heldOffset=0;
    await load();
   }
  }
 });
}
function updateHeld(){
 HeldNames.update();HeldDates.update();
 const chosen=held.unsure.filter(p=>heldSelected.has(p.id));
 const prints=chosen.length>0&&chosen.every(p=>p.printProof);
 const n=chosen.length,missing=chosen.filter(p=>!p.printProof&&!heldPeople.get(p.id)?.size).length;
 $('#held-count').textContent=n;$('.held-selection').hidden=!n;
 $('[data-held-clear]').disabled=!n;const eligible=held.unsure.filter(heldEligible).length;
 $('[data-held-select]').disabled=n===eligible;
 $('#held-explain').textContent=eligible<held.unsure.length?`Відкрийте кожне приватне фото й підтвердьте, що його можна показати всім. Ще заблоковано`+' · '+(held.unsure.length-eligible):'';
 const archive=n>0&&chosen.every(archiveChoice);
 const asPrints=$('[data-print-documents]');
 if(asPrints)asPrints.disabled=!archive||chosen.some(p=>!printLoaded(p));
 const waiting=(prints||archive)&&chosen.some(p=>!printLoaded(p));
 $('[data-held-many]').disabled=!n||!!missing||waiting||chosen.some(HeldDates.missing);
 $('#held-missing').textContent=heldMissing(chosen,waiting,archive,missing);
 for(const b of document.querySelectorAll('[data-held-tag]')){
  const count=chosen.filter(p=>heldPeople.get(p.id)?.has(b.dataset.heldTag)).length;
  b.classList.toggle('on',n>0&&count===n);b.setAttribute('aria-pressed',!count?'false':count===n?'true':'mixed');
 }
 for(const card of document.querySelectorAll('.held-card')){
  const id=card.dataset.held,check=heldSelected.has(id),who=heldPeople.get(id);
  card.classList.toggle('picked',check);card.querySelector('[data-held-pick]').checked=check;
  for(const b of card.querySelectorAll('[data-person]')){
   const on=!!who?.has(b.dataset.person);b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);
  }
  const photo=held.unsure.find(p=>p.id===id);
  if(photo&&(photo.printProof||archiveChoice(photo))){
   const image=card.querySelector('img');
   if(!image.complete)image.onload=image.onerror=()=>{if(card.isConnected)updateHeld()};
   // A selected print below the viewport must finish loading even if
   // the administrator stays at the bulk controls.
   if(check&&image.loading==='lazy')image.loading='eager';
   if(archiveButton(photo))card.querySelector('[data-print-document]').disabled=!image.naturalWidth;
   if(!archiveChoice(photo)){
    card.querySelector('[data-held-add]').disabled=!image.naturalWidth;
    continue;
   }
  }
  if(photo?.private){
   const confirmed=heldChecked.has(id),pick=card.querySelector('[data-held-pick]');
   pick.disabled=!confirmed;pick.parentElement.hidden=!confirmed;
   const img=card.querySelector('img'),shown=!card.querySelector('[data-reveal]');
   if(shown&&!img.complete)img.onload=img.onerror=()=>{if(card.isConnected&&held)updateHeld()};
   const loaded=shown&&img.complete&&img.naturalWidth>0;
   card.querySelector('[data-held-confirm]').hidden=confirmed||!loaded;
   card.querySelector('[data-private-note]').textContent=confirmed?'Ви перевірили фото. Тепер його можна вибрати.':
    shown&&!loaded?'Дочекайтеся завантаження фото. Якщо воно не з’явиться, оновіть сторінку.':
    resumeTab(heldKind)&&held.resumeParts?.some(part=>part.photos.includes(id))?'Перегляньте тут або відновіть імпорт перевірених фото вище.':'Перевірте окремо, перш ніж показати іншим.';
  }
  card.querySelector('[data-held-add]').disabled=!who?.size||!HeldDates.of(photo)||!!card.querySelector('[data-reveal]')||(photo?.private&&!card.querySelector('img').naturalWidth);
 }
}
let heldDrafts=[];
function renderHeldDrafts(){
 const section=$('#held-drafts'),list=$('#held-drafts-list');
 if(!section||!list)return;
 list.replaceChildren();
 const open=(heldDrafts||[]).filter(b=>b&&!b.published);
 if(!open.length){section.hidden=true;return}
 for(const b of open){
  const row=document.createElement('div');
  row.className='held-group';
  const info=document.createElement('div');
  const title=document.createElement('p');
  title.textContent=Locale.content(b.title||'Додаткові фото події');
  const meta=document.createElement('small');
  const parts=[];
  if(b.place)parts.push(Locale.content(b.place));
  if(b.created&&!Number.isNaN(Date.parse(b.created)))parts.push(new Date(b.created).toLocaleString(Locale.locale,{dateStyle:'medium',timeStyle:'short'}));
  meta.textContent=parts.join(' · ');
  info.append(title,meta);
  const btn=document.createElement('button');
  btn.type='button';
  btn.className='text-button held-discard-btn';
  btn.dataset.discardBatch=b.id;
  btn.textContent='Скасувати завантаження';
  row.append(info,btn);
  list.append(row);
 }
 section.hidden=false;
}
let heldRequest=null;
async function loadHeld(){
 heldRequest?.abort();
 const request=heldRequest=typeof AbortController==='function'?new AbortController():null;
 const version=navigation,kind=heldKind;
 const loadDrafts=async()=>{try{const r=await api('/api/admin/uploads/batches',undefined,request?.signal);return Array.isArray(r?.batches)?r.batches:[]}catch(err){if(err.status===404)return [];return []}};
 let result;
 try{result=await Promise.all([api('/api/admin/held?offset='+heldOffset+'&limit='+heldLimit+'&category='+kind,undefined,request?.signal),loadDrafts()])}
 catch(err){
  if(isAbortError(err)||request?.signal.aborted||version!==navigation||kind!==heldKind||request!==heldRequest)return;
  // Albums without upload screening have no private intake queue.
  if(err.status===400&&kind==='sensitive'&&reviewParams.get('sort')==='sensitive'){
   location.replace(location.pathname+'#admin-review');return;
  }
  if(err.status!==404)throw err;
  result=[{available:false},await loadDrafts()];
 }
 if(version!==navigation||kind!==heldKind||request!==heldRequest)return;
 [held,heldDrafts]=result;
 tripGuide('held-trips',version);
 heldOffset=held.offset||0;
 const visible=new Set((held.unsure||[]).filter(p=>!p.private).map(p=>p.id));
 for(const id of heldSelected)if(!visible.has(id))heldSelected.delete(id);
 renderHeld();
 renderHeldDrafts();
 if(held.unsure?.length)updateHeld();
 await OwnAdds.load().catch(err=>toast(err.message));
 await HeldVideos.load().catch(err=>toast(err.message));
 if(version===navigation)window.AdminOverview?.refreshNewBadge?.();
}
async function heldRun(fn){
 const panel=$('#admin-held');if(panel.inert)return;
 panel.inert=true;panel.setAttribute('aria-busy','true');
 try{await fn()}catch(err){toast(await heldRefused(err))}finally{panel.inert=false;panel.removeAttribute('aria-busy')}
}
async function heldPage(offset,limit,category=heldKind){
 if(heldSelected.size&&!await askAdmin('held','Зняти вибір?','Зняти вибір',
  'Після зміни сторінки чи фільтра вибір фото буде скинуто.')){
  const limit=$('[data-held-limit]');if(limit)limit.value=held.page;
  return;
 }
 await heldRun(async()=>{
  heldSelected.clear();heldKind=category;heldOffset=offset;heldLimit=limit;
  const entering=held?.category!==category;
  if(entering&&privateTab(held?.category))$('#held-unsure').replaceChildren();
  await loadHeld();
  if(activeTool==='held'&&category===heldKind){
   const target=entering&&privateTab(category)?'#held-groups':'#held-unsure';
   $(target).scrollIntoView({block:'start'});
  }
 });
}
async function heldStep(action,photos){
 const all=action==='dismiss-unsure';
 if(action==='add-frames'){photos=held.frames?.slice();if(!photos?.length)return}
 const n=action==='dismiss-copies'?held.counts.copy:action==='add-frames'?photos.length:all?held.counts.unsure:photos.length;
 if(action==='add-frames'){
  if(!await askAdmin('held',`Додати до стосів схожі фото (${n})?`,'Додати до стосів',
   'Кожне фото опиниться за схожим знімком. Обкладинки залишаться без змін. Цей крок можна скасувати.'))return;
 }else if(all||n>1||heldSelected.size){
  const title=all?`Відкласти всі фото на перевірці (${n})?`:`Відкласти ці фото (${n})?`;
  const text=all?'Це стосується всіх сторінок. Копії та інші кадри залишаться на місці. Цей крок можна скасувати.':
   'Фото залишаться на сервері. Цей крок можна скасувати.';
  if(!await askAdmin('held',title,'Відкласти',text))return;
 }
 const dismissIdx=action==='dismiss'&&Array.isArray(photos)&&photos.length?held.unsure.findIndex(p=>photos.includes(p.id)):-1;
 const removed=action==='dismiss'&&Array.isArray(photos)?new Set(photos):null;
 const nextAfter=dismissIdx>=0?held.unsure.slice(dismissIdx+1).find(p=>!removed.has(p.id))?.id||'':'';
 let done=false;
 await heldRun(async()=>{
  const r=await api('/api/admin/held/decide',photos?{action,photos}:all?{action,ticket:held.ticket}:{action});
  if(all){heldSelected.clear();heldPeople.clear();heldOffset=0}
  for(const id of photos||[]){heldPeople.delete(id);heldSelected.delete(id)}
  toast(action==='add-frames'?`Додано за їхніми фото: ${r.added}`:`Відкладено: ${r.dismissed}`);await load();
  done=true;
 });
 if(done&&(action==='dismiss'||all)){
  const cards=[...document.querySelectorAll('#held-unsure .held-card')];
  const targetCard=(nextAfter&&cards.find(c=>c.dataset.held===nextAfter))||(dismissIdx>=0&&cards[dismissIdx])||null;
  const focusTarget=targetCard?.querySelector('a:not([hidden]), [data-held-pick]:not(:disabled), button')||$('#admin-held h2');
  if(focusTarget){
   if(focusTarget.tagName==='H2'&&!focusTarget.hasAttribute?.('tabindex'))focusTarget.tabIndex=-1;
   focusTarget.focus?.();
  }
 }
}
function printLoaded(p){
 return !!document.querySelector(`[data-held="${String(p.id).replace(/["\\]/g,'\\$&')}"] img`)?.naturalWidth;
}
async function addOldPhotos(chosen,fromQueue=false){
 const page=held;
 if(!chosen.length||chosen.some(p=>p.private||!printLoaded(p)||
     (fromQueue?!archiveChoice(p):p.document||!p.printProof)))return;
 const documents=chosen.some(p=>p.document);
 const dated=chosen.filter(p=>p.date).length;
 const photos=chosen.map(p=>({photo:p.id,members:[...(heldPeople.get(p.id)||[])],...HeldNames.sent(p.id),differentPhoto:true,
  ...(p.document?{printProof:p.documentPrintProof,notDocument:true}:{printProof:fromQueue?p.archiveProof:p.printProof}),
  ...(p.document||p.date?{ignoreCaptureDate:!!p.date}:{})}));
 const note=documents?'Усі вибрані зображення перевірено. Це старі фото без документів чи знімків екрана. Додати їх до сімейного альбому лише з вибраними іменами.':
  'Я перевірив ці старі фото. Показати їх родині без дати. Додати лише вибрані імена.';
 const warning=dated?'\n\n'+'Знімки із записаною датою'+' · '+dated+'\n'+'В альбомі буде вказано «Рік невідомий». Дати в оригінальних файлах збережуться.':'';
 if(!await askAdmin('held','Додати до старих фото'+' · '+photos.length+'?','Додати до старих фото',note+warning))return;
 if(held!==page)return;
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos,oldPhotos:true,...(documents?{documentPrints:true}:{})});
  for(const p of chosen){heldPeople.delete(p.id);heldSelected.delete(p.id)}
  toast(heldAddResult(r,'Додано до старих фото · '+r.added));
  await load();
 });
}
$('#admin-held').addEventListener('change',ev=>{
 const el=ev.target;
 if(el.matches('[data-held-limit]'))return heldPage(0,Number(el.value));
 if(HeldDates.change(el))return updateHeld();
 if(!el.matches('[data-held-pick]')||el.disabled)return;
 const id=el.closest('.held-card').dataset.held;
 const item=held.unsure.find(p=>p.id===id);
 if(!item||!heldEligible(item)){el.checked=false;return}
 if(el.checked)heldSelected.add(id);else heldSelected.delete(id);
 updateHeld();
});
$('#admin-held').addEventListener('click',async ev=>{
 const discard=ev.target.closest('[data-discard-batch]');
 if(discard){
  const batchId=discard.dataset.discardBatch;
  if(!await askAdmin('held','Скасувати це незавершене завантаження?','Скасувати завантаження',
   'Його фото буде приватно відкладено, а файли, що очікують із цього завантаження, видалено.',
   {danger:true,submit:()=>api('/api/admin/uploads/batches/'+encodeURIComponent(batchId)+'/discard',{})})){return}
  toast('Завантаження скасовано');await load();return;
 }
 if(ev.target.closest('[data-resume-cleared]'))return resumeCleared();
 if(ev.target.closest('#held-own'))return OwnAdds.click(ev);
 const category=ev.target.closest('[data-import]');
 if(category)return heldPage(0,heldLimit,category.dataset.import);
 const step=ev.target.closest('[data-held-step]');if(step)return heldStep(step.dataset.heldStep);
 const undo=ev.target.closest('[data-held-undo]');
 if(undo)return heldRun(async()=>{const r=await api('/api/admin/held/undo',{batch:undo.dataset.heldUndo});toast(`Крок скасовано. Знову чекають фото: ${r.returned+r.taken}`);await load()});
 const page=ev.target.closest('[data-held-page]');
 if(page)return heldPage(held.offset+Number(page.dataset.heldPage)*held.page,held.page);
 if(ev.target.closest('[data-held-select]')){held.unsure.filter(heldEligible).forEach(p=>heldSelected.add(p.id));return updateHeld()}
 if(ev.target.closest('[data-held-own]'))return HeldNames.pick();
 if(ev.target.closest('[data-held-accept-guessed]'))return acceptGuessedDates();
 if(ev.target.closest('[data-held-clear]')){heldSelected.clear();return updateHeld()}
 if(ev.target.closest('[data-print-documents]'))return addOldPhotos(held.unsure.filter(p=>heldSelected.has(p.id)),true);
 if(ev.target.closest('[data-held-many]'))return addHeldSelection();
 if(ev.target.closest('[data-held-aside]'))return heldStep('dismiss',[...heldSelected]);
 const tag=ev.target.closest('[data-held-tag]');
 if(tag){
  const m=tag.dataset.heldTag,remove=tag.getAttribute('aria-pressed')==='true';
  for(const id of heldSelected){
   const who=heldPeople.get(id)||new Set();if(remove)who.delete(m);else who.add(m);heldPeople.set(id,who);
  }
  return updateHeld();
 }
 const card=ev.target.closest('.held-card');if(!card)return;
 if(ev.target.closest('[data-reveal]')){
  revealPhoto(card);return updateHeld();
 }
 if(ev.target.closest('[data-held-confirm]')){
  const id=card.dataset.held,img=card.querySelector('img'),page=held;
  if(card.querySelector('[data-reveal]')||!img.complete||!img.naturalWidth||!page.unsure.some(p=>p.id===id&&p.private))return;
  return heldRun(async()=>{
   const r=await api('/api/admin/held/confirm',{photo:id,privacyChecked:true});
   if(!card.isConnected||held!==page||!r.confirmation)return;
   heldChecked.set(id,r.confirmation);heldSelected.add(id);updateHeld();
   card.querySelector('[data-held-pick]').focus({preventScroll:true});
  });
 }
 const id=card.dataset.held,person=ev.target.closest('[data-person]');
 if(person){const who=heldPeople.get(id)||new Set(),m=person.dataset.person;if(who.has(m))who.delete(m);else who.add(m);heldPeople.set(id,who);return updateHeld()}
 if(ev.target.closest('[data-held-dismiss]'))return heldStep('dismiss',[id]);
 const item=held.unsure.find(p=>p.id===id);
 if(item&&archiveChoice(item)&&ev.target.closest('[data-print-document]'))return addOldPhotos([item],true);
 if(item?.printProof&&ev.target.closest('[data-held-add]'))return addOldPhotos([item]);
 const privatePhoto=item?.private===true;
 if(ev.target.closest('[data-held-add]')&&!await askAdmin('held','Додати це фото до альбому?','Додати до альбому',
  privatePhoto?'Фото відкладено для перевірки приватності. Підтвердьте, що перевірили його й воно безпечне для всіх, хто має доступ до альбому.':'Усі побачать це фото з вибраними іменами. Перевірте, чи можна ним ділитися.',
  {preview:card.querySelector('img').src}))return;
 if(ev.target.closest('[data-held-add]'))return heldRun(async()=>{const r=await api('/api/admin/held/add',{photo:id,members:[...(heldPeople.get(id)||[])],...HeldNames.sent(id),privacyChecked:privatePhoto,date:HeldDates.typed(id)});heldPeople.delete(id);heldSelected.delete(id);toast(`Додано до альбому: ${Locale.content(r.eventTitle)||'Без назви'}`);await load()});
});
