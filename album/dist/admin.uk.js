'use strict';
/* Admin page: photos that need review, hidden photos, removed events, settings, family and administrators. Written in English; build_locales.py writes the Ukrainian copy (admin.uk.js) with locales/uk-admin.tsv. Stored titles and places go through Locale.content. */
let byName=false;
function warnUnprotected(){
 const unprotected=location.protocol==='http:' && !['127.0.0.1','localhost','[::1]'].includes(location.hostname);
 $('#insecure-login').hidden=!unprotected;
}
function showLogin(message=''){
 if(activeTool==='highlights')HighlightEditor.reset();
 if(activeTool==='music')resetMusic();
 resetRecognition();
 resetPetScan();
 petPanel=null;petSelection.clear();$('#pet-new').value='';$('#pet-form').hidden=true;
 for(const id of ['pet-queue','pet-assigned','pet-skipped','pet-strangers','pet-examples','pet-choice'])$('#'+id).replaceChildren();
 closeViewer();documentsHidden=null;documentsPicked.clear();$('#documents-hidden-list')?.replaceChildren();
 resetPhotoCounts();resetEventSearch();$('#activity-query').value='';$('#activity-count').textContent='';
 navigation++;activeTool='';familyChecked=false;clearTurns();summaryLibrary=null;summaryPrivacy=null;summaryData=null;
 tabRequest?.abort();tabRequest=null;
 heldRequest?.abort();
 family=null;correctionUndo=null;editingFamily=false;window.AdminFamily?.setDirty?.(false);
 const correction=$('#family-correction');
 if(correction){
  correction.hidden=true;correction.open=false;
  for(const field of correction.querySelectorAll('select,button,#correction-preview,#correction-error')){
   field.onchange=field.onclick=null;
   if(field.tagName!=='BUTTON')field.replaceChildren();
  }
 }
 clearTimeout(importPoll);importSession++;processingFailures=[];renderRunProgress([]);renderProcessing(null);window.AdminOverview?.clear?.();
 clearTimeout(refreshTimer);clearTimeout(renderBackup.timer);clearTimeout(overviewScanTimer);
 savedForm=null;peopleResume=null;resetPeople();seatPeople(false);heldChecked.clear();heldSelected.clear();heldPeople.clear();HeldNames.clear();HeldDates.clear();OwnAdds.clear();TellUs.clear();ImportPeople.clear();window.AdminGrownUp?.clear?.();reviewPicked.clear();picked.clear();hiddenReason='all';$('#hidden-filters').replaceChildren();
 resetCoversTraining();
 heldOffset=0;heldKind='all';coverState=null;coverOpen=0;seriesContinue=0;seriesShown='';seriesKeep.clear();held=null;review=null;data=null;
 for(const d of document.querySelectorAll('dialog[open]'))d.close();
 $('#admin-bar').hidden=true;
 $('#toast').classList.remove('show');
 for(const id of ['cover-candidates','cover-progress','held-tabs','held-unsure','held-groups','held-drafts-list','admin-years','admin-review-list','series-current','stacks-list','care-tasks','care-ready-list','admin-removed-list','admin-imports-list','admin-log','homes-list','dates-photos','members-list','accounts-list','settings-languages','settings-designs','training-cards','training-stage','training-choices','training-runs'])$('#'+id)?.replaceChildren();
 const trainingSummary=$('#training-summary');if(trainingSummary)trainingSummary.hidden=true;
 const trainingSummaryFailures=$('#training-summary-failures');if(trainingSummaryFailures){trainingSummaryFailures.innerHTML='';trainingSummaryFailures.hidden=true}
 const trainingJobsRetry=$('#training-jobs-retry');if(trainingJobsRetry)trainingJobsRetry.hidden=true;
 const resultBox=$('#training-result');if(resultBox){resultBox.hidden=true;resultBox.replaceChildren()}
 const trainingRoundBox=$('#training-round');if(trainingRoundBox)trainingRoundBox.hidden=true;
 const trainingRunsBox=$('#training-runs');if(trainingRunsBox)trainingRunsBox.hidden=true;
 resetTrainingHidden();
 resetFacesTraining();
 trainingState=null;trainingRound=null;trainingBusy=false;trainingSeriesCover='';trainingRetryKeys.clear();trainingLastQuestions.clear();
 const draftsSection=$('#held-drafts');if(draftsSection)draftsSection.hidden=true;
 const readySection=$('#care-ready');if(readySection)readySection.hidden=true;
 const importsSection=$('#admin-imports');if(importsSection)importsSection.hidden=true;
 importsData=null;importsShown=IMPORTS_PAGE_SIZE;importsMoreBusy=false;
 resetTripQueue();homesState=null;clearHomesPreview();$('#homes-undo').hidden=true;resetTripNames();tripNamesUndo=null;$('#trip-names-undo').hidden=true;if(typeof ShortHome!=='undefined')ShortHome.clear();
 datesState=null;datesPreview=null;datesPicked.clear();$('#dates-preview').hidden=true;$('#dates-undo').hidden=true;$('#dates-error').textContent='';
 restoreSavedDesign();
 for(const f of document.querySelectorAll('#admin-workspace form'))f.reset();
 $('#sign-in-hint').hidden=false;
 $('#sign-in-hint').open=false;
 $('#login-name').hidden=!byName;
 const login=$('#admin-login');
 login.elements.name.required=byName;
 warnUnprotected();
 $('#admin-workspace').hidden=true;$('#admin-logout').hidden=true;
 document.body.classList.remove('signed-in');
 login.hidden=false;
 $('#admin-status').textContent=message||'Увійдіть, щоб упорядкувати фото й керувати сімейним альбомом.';
 login.elements[byName&&!login.elements.name.value?'name':'password'].focus();
}
function activityLink(action){
 const target={'highlight-unpublish':'highlights','highlight-undo':'highlights','highlight-approve':'highlights',
  'homes-place':'homes','trip-later':'homes','homes-edit':'homes','dates-apply':'dates',
  'event-cover':'covers','stack-auto':'stacks','stack-cover':'stacks','series-different':'series',
  'person-confirm':'people','person-reject':'people','person-later':'people','held-add':'held','held-many':'held',
  'backup-run':'backup','backup-folder':'backup',settings:'settings',members:'members','members-main-name':'members'}[action];
 if(typeof target!=='string'||!tools.has(target)||tools.get(target).hidden)return '';
 return ' <a class="log-link" href="'+(target==='people'?'?people=1':'#admin-'+target)+'">Відкрити інструмент</a>';
}
function filterActivity(){
 const q=$('#activity-query').value?.trim().toLocaleLowerCase(Locale.locale)||'';
 const rows=document.querySelectorAll('#admin-log tr[data-entry]');
 let count=0;
 for(const row of rows){
  row.hidden=!!q&&![...row.cells].some(cell=>cell.textContent.toLocaleLowerCase(Locale.locale).includes(q));
  if(!row.hidden)count++;
 }
 $('#activity-count').textContent=q?count+' / '+rows.length:'';
}
$('#activity-query').addEventListener('input',filterActivity);
function render(){
 events=new Map();for(const y of data?.years||[])for(const e of y.events)events.set(e.id,e);
 // The service returns a shared snapshot. Only build the requested panel.
 if(activeTool==='hidden'){
 $('#admin-summary').textContent=data.total?`Зараз приховано: ${hiddenWords([...events.values()])}. Подій із прихованими фото чи відео: ${events.size}.`:'Прихованих фото й відео немає.';
 $('#admin-pending').hidden=!data.albumDeletionsPending;
 $('#admin-pending').innerHTML=`Приховано назавжди з основного архіву: ${photoWord(data.albumDeletionsPending)}. В альбомі їх немає й повернути їх не можна, але файли поки що залишаються на сервері: видалення файлів архіву ще не налаштовано. <a href="/api/admin/album-deletions" download>Список номерів цих фото</a>`;
 const {counts,shown}=hiddenView(data.years,hiddenReason);
 $('#hidden-filters').innerHTML=['all',...Object.keys(reasonNames)].filter(key=>counts.has(key)||key===hiddenReason).map(key=>`<button type="button" aria-pressed="${hiddenReason===key}" data-reason="${key}">${esc(key==='all'?'Усі':reasonNames[key])} <b>${counts.get(key)||0}</b></button>`).join('');
 $('#hidden-options').hidden=!data.total;
 if(!shown.length&&data.total)$('#admin-summary').textContent='З цією причиною немає фото.';
 const listed=new Set(shown.flatMap(y=>y.events.flatMap(e=>e.photos.map(p=>p.id))));for(const id of [...picked])if(!listed.has(id))picked.delete(id);
 // Keep the years the admin has open, and the place on the page, across the reload that follows every action.
 const seen=$('#admin-years').children.length>0,open=new Set([...document.querySelectorAll('.admin-year[open]')].map(d=>d.dataset.year)),top=scrollY;
 $('#admin-years').innerHTML=shown.map((y,i)=>`<details class="admin-year" data-year="${esc(y.year)}" ${(seen?open.has(String(y.year)):i===0)?'open':''}><summary>${esc(y.year)}<small>${hiddenWords(y.events)} · ${eventWord(y.events.length)}</small></summary>${y.events.map(e=>`<section class="admin-event" data-event="${esc(e.id)}"><div class="admin-event-head"><h3>${esc(Locale.content(e.title)||'Без назви')}</h3>${e.photos.length>1?`<button type="button" class="text-button" data-pick-event>Вибрати всі</button>${hiddenReason==='all'?`<button type="button" class="admin-restore" data-act="restore-event">Повернути всі (${e.photos.length})</button>`:''}`:''}</div><p>${esc(fmt(e.start))}${e.end&&e.end!==e.start?' — '+esc(fmt(e.end)):''}${e.place?' · '+esc(Locale.content(e.place)):''}${e.deleted?' · подію видалено повністю':''}</p><div class="admin-grid">${e.photos.map(p=>hiddenCard(e,p)).join('')}</div></section>`).join('')}</details>`).join('');
 if(seen)scrollTo(0,top);
 showPicked();
 }else if(activeTool==='removed'){
 const removed=data.removedEvents||[];$('#admin-removed').hidden=!removed.length;
 $('#admin-removed-list').innerHTML=removed.map(e=>`<section class="admin-event" data-removed="${esc(e.id)}"><div class="admin-event-head"><h3>${esc(Locale.content(e.title)||'Без назви')}</h3><button type="button" class="admin-restore" data-restore-removed>Повернути подію</button></div><p>${esc(removedDetail(e))}</p></section>`).join('');
 }else if(activeTool==='history'){
 $('#admin-log').innerHTML=(data?.log||[]).map(l=>`<tr data-entry><td>${esc(new Date(l.at).toLocaleString(Locale.locale))}</td><td>${esc(l.admin||'')}</td><td>${esc(actionName(l))}${activityLink(l.action)}</td><td>${esc(Locale.content(l.eventTitle||events.get(l.event)?.title||l.event))}</td><td>${esc(l.action==='scene-auto'?'Фото у стосах · '+l.photo:l.action==='members'?l.photo.replace(/added: /g,logWords[0]).replace(/removed: /g,logWords[1]).replace(/changed: /g,logWords[2]).replace('order',logWords[3]):l.action==='settings'?l.photo.split(', ').map(k=>settingNames[k]||k).join(', '):l.photo)}</td></tr>`).join('')||'<tr><td colspan="5">Записів поки немає.</td></tr>';
 filterActivity();
 }
}
function removedDetail(e){
 const title=Locale.content(e.title);
 const date=fmt(e.start)+(e.end&&e.end!==e.start?' — '+fmt(e.end):'');
 return [date,Locale.content(e.place)].filter(value=>value&&!title.includes(value)).concat(photoWord(e.photos)).join(' · ');
}
// The overview uses counts only. No private thumbnail is placed in the
// document until an administrator opens that particular tool.
const tools = new Map([...document.querySelectorAll('[data-tool]')].map(a=>[a.dataset.tool,a]));
const workspace = $('#admin-workspace'), view = $('#care-view'), menu = $('#care-menu');
let activeTool = '', navigation = 0, refreshTimer, familyChecked=false;
function destination(){
 const key = location.hash.slice(1).replace(/^admin-/,'');
 if(key==='tools')return key;
 if(!key&&reviewParams.has('people'))return 'people';
 if(tools.has(key) && key!=='people' && key!=='discover')return key;
 if(key==='old-photos')return 'dates';
 if(key==='places')return 'homes';
 if(key==='years')return 'hidden';
 if(key==='log')return 'history';
 if(key==='ready')return 'settings';
 return !location.hash && reviewParams.has('stack') ? 'stacks' : 'overview';
}
function toggleTools(open){
 menu.setAttribute('aria-expanded',String(open));
 $('#care-rail').classList.toggle('expanded',open);
}
menu.onclick=()=>toggleTools(menu.getAttribute('aria-expanded')!=='true');
function updateMenus(key){
 const section=key==='stacks'?'series':key;
 const group=tools.get(section)?.closest('[data-topics]')?.dataset.topics||'settings';
 for(const link of document.querySelectorAll('#care-tools [data-area]')){
  if(link.dataset.area===group)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 for(const nav of document.querySelectorAll('[data-topics]')){
  nav.hidden=nav.dataset.topics!==group||['tools','overview','members'].includes(key);
 }
}
function directory(){
 const list=$('#tool-directory');
 list.replaceChildren();
 for(const [label,keys] of [
  ['Перевірити й виправити',['training','turns','dates']],
  ['Керувати альбомом',['settings','accounts','history','limits']],
  ['Відновити й захистити',['removed','backup','hidden']]
 ]){
  const group=document.createElement('section'),title=document.createElement('h3');
  title.textContent=label;group.append(title);
  for(const key of keys){
   const link=(tools.get(key)||$('[href="/known-limits.txt"]')).cloneNode(true);
   link.removeAttribute('data-tool');link.removeAttribute('aria-current');group.append(link);
  }
  list.append(group);
 }
}
// Handle only ordinary clicks inside this admin document. Leave modifiers, downloads,
// language changes, the album and the event-specific review to the browser.
let displayedAddress='';
function followAddress(){
 if(workspace.hidden||eventReview||displayedAddress===location.href)return;
 openTool(true);
}
workspace.addEventListener('click',ev=>{
 if(eventReview||ev.defaultPrevented||ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey)return;
 const a=ev.target.closest('a[href]');
 if(!a||a.target||a.hasAttribute('download'))return;
 const url=new URL(a.getAttribute('href'),location.origin+location.pathname);
 if(url.origin!==location.origin||url.pathname!==location.pathname||url.searchParams.has('event'))return;
 if(!url.hash.startsWith('#admin-')&&!url.searchParams.has('people'))return;
 ev.preventDefault();toggleTools(false);
 if(url.href===location.href){focusTool();return}
 history.pushState(null,'',url.href);
 followAddress();
});
document.addEventListener('keydown',ev=>{
 if(ev.key==='Escape' && !document.querySelector('dialog[open]') && menu.getAttribute('aria-expanded')==='true'){
  toggleTools(false);menu.focus();
 }
});
function focusTool(){
 const heading=$('#care-view > .current > h2') || $('#care-view > .current h2');
 if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true})}
 window.scrollTo({top:0,behavior:'instant'});
}
// Retry a visible preview once after a transient failure. Never reveal a private question.
document.addEventListener('error',ev=>{
 const img=ev.target;
 if(!img.matches?.('#relative-grid img[src],.cover-grid img[src]')||img.hidden||img.dataset.retried)return;
 img.dataset.retried='1';
 const url=img.src;
 setTimeout(()=>{
  if(img.isConnected&&!workspace.hidden&&!img.hidden&&img.src===url&&!img.naturalWidth)img.src=url;
 },650);
},true);
function message(text,retry=false){
 $('#care-state').hidden=!text;
 $('#care-state span').textContent=text;
 $('#care-state button').hidden=!retry;
}
$('#care-state button').onclick=()=>openTool(true);
$('#care-refresh').onclick=()=>openTool(true);
// A cached document can outlive an admin session in another tab.
// Keep it out of view until the normal session check has run again.
window.addEventListener('pagehide',event=>{
 if(event.persisted){closeViewer();workspace.hidden=true;$('#admin-bar').hidden=true}
});
window.addEventListener('pageshow',event=>{
 if(event.persisted){showLogin();location.reload()}
});
window.addEventListener('popstate',followAddress);
window.addEventListener('hashchange',followAddress);

const emptyMessages={
 review:'Немає фото для перевірки приватності.',
 held:'Немає нових фото на розгляді.',
 removed:'Вилучених подій немає.',
 series:'Перегляд схожих фото недоступний.',
 stacks:'Серії недоступні.',
 homes:'Налаштування домів і поїздок недоступні в цій версії сервера.',
 dates:'Редагування дат недоступне в цій версії сервера.',
 training:'Навчання недоступне в цій версії сервісу.'
};
// The same editor submits both the short and detailed versions. Keep all
// settings inside the form so keyboard validation and playlist controls work.
function prepareHighlightForm(){
 const form=$('#hl-form');
 if(!form||form.dataset.prepared)return;
 form.dataset.prepared='yes';
 const fields=[...form.querySelectorAll(':scope > .hl-box')];
 if(fields.length<2)return;
 const extra=document.createElement('details');
 extra.className='highlight-options';
 extra.innerHTML='<summary>Дати, музика, відтворення й назви</summary>';
 extra.open=!!form.elements.from?.value||!!form.elements.to?.value||!!form.querySelector('[name=person]:checked');
 fields[0].after(extra);
 extra.append(...fields.slice(1));
 form.addEventListener('invalid',ev=>{if(extra.contains(ev.target))extra.open=true},true);
}
if(typeof MutationObserver!=='undefined'){
 new MutationObserver(prepareHighlightForm).observe($('#highlight-screen'),{childList:true});
}
// Only compare the visible editor's fields, in memory. A search term or
// a proposed match is not a change to the saved grouping rules.
let savedForm=null;
function formValues(tool){
 const selector=tool==='settings'?'#settings-form input':
  '#homes-list input:not([name=homeFind]),#homes-form .homes-rules input';
 return JSON.stringify([...document.querySelectorAll(selector)].map(field=>[
  field.name,field.type==='checkbox'||field.type==='radio'?field.checked:field.value
 ]));
}
function rememberForm(tool){
 if(activeTool===tool)savedForm=formValues(tool);
}
function formDraft(){
 if(activeTool==='music'){
  return [...document.querySelectorAll('#music-add input,#music-list form:not([hidden]) input')].some(input=>
   input.type==='file'?input.files?.length:input.value!==input.defaultValue);
 }
 return savedForm!==null&&['homes','settings'].includes(activeTool)&&formValues(activeTool)!==savedForm;
}
function leaveForm(){
 if(!formDraft())return true;
 const text=activeTool==='music'?'Після виходу потрібно буде знову вибрати аудіофайл і ввести незбережені дані про композицію.':
  activeTool==='homes'?'Ви втратите незбережені зміни місць проживання та правил групування. Збережуться лише застосовані зміни.':
  'Ви втратите незбережені зміни тексту й оформлення альбому.';
 return askAdmin(activeTool,'Відкинути незбережені зміни?','Відкинути зміни',text,{danger:true});
}
function highlightDraft(){
 return activeTool==='highlights'&&$('#hl-form')?.dataset?.changed==='yes';
}
function markHighlightChange(ev){
 if(!ev.target.closest('#hl-form')||ev.target.name==='search')return;
 $('#hl-form').dataset.changed='yes';
}
$('#highlight-screen').addEventListener('input',markHighlightChange);
$('#highlight-screen').addEventListener('click',ev=>{
 if(ev.target.closest('[data-hl="add-track"],[data-hl="drop"],[data-hl="earlier"],[data-hl="later"]'))markHighlightChange(ev);
},true);
async function leaveHighlight(){
 if(!highlightDraft())return true;
 return askAdmin('highlights','Відкинути незбережені налаштування добірки?','Відкинути зміни',
  'Натисніть «Скасувати», щоб спочатку завершити чернетку. Якщо вийдете, незбережений вибір і список відтворення буде втрачено.',{danger:true});
}
async function leaveProfiles(){
 if(activeTool!=='members'||!editingFamily)return true;
 const discard=await askAdmin('members','Відкинути незбережені зміни профілів?','Відкинути зміни','Натисніть «Скасувати», щоб залишитися тут і зберегти список родини.',{danger:true});
 if(discard){editingFamily=false;window.AdminFamily?.setDirty?.(false)}
 return !!discard;
}
// A history traversal may dispatch both popstate and hashchange while the
// confirmation is open. Only one handler may decide to leave this draft.
let confirmingNavigation=false;
async function openTool(move=false){
 if(confirmingNavigation)return;
 closeViewer();
 const rotations=activeTool==='turns'&&hasTurnDrafts();
 if(rotations||formDraft()||highlightDraft()||(activeTool==='members'&&editingFamily)){
  const here=activeTool;
  confirmingNavigation=true;
  try{
   const leave=await (rotations?discardTurns():here==='highlights'?leaveHighlight():here==='members'?leaveProfiles():leaveForm());
   if(activeTool!==here)return;
   if(!leave){history.replaceState(null,'',displayedAddress||'#admin-'+here);return}
   if(rotations)turnView?.drafts.clear();
  }finally{confirmingNavigation=false}
 }
 if($('#admin-confirm').open)$('#admin-confirm').close();
 const version=++navigation;
 tabRequest?.abort();
 tabRequest=typeof AbortController==='function'?new AbortController():null;
 clearTimeout(refreshTimer);clearTimeout(renderBackup.timer);clearTimeout(overviewScanTimer);
 displayedAddress=location.href;
 reviewParams=new URLSearchParams(location.search);
 const key=destination(),panel=$('#admin-'+key);
 if(activeTool==='people')rememberPeople();
 let scroll;
 const changed=key!==activeTool;
 if(changed)heldRequest?.abort();
 if((changed||reviewParams.get('sort')==='document')&&activeTool==='held'&&privateTab(heldKind)){
  heldKind='all';heldOffset=0;held=null;heldChecked.clear();heldSelected.clear();
  $('#held-unsure').replaceChildren();$('#held-groups').replaceChildren();
 }
 if(key==='held'&&['document','sensitive'].includes(reviewParams.get('sort'))){
  heldKind=reviewParams.get('sort');heldOffset=0;heldChecked.clear();heldSelected.clear();
 }
 savedForm=null;
 if(activeTool==='homes')resetEventSearch();
 if(changed&&activeTool==='hidden'){
  hiddenReason='all';picked.clear();$('#admin-years').replaceChildren();$('#hidden-filters').replaceChildren();
 }
 if(changed&&activeTool==='accounts'){
  for(const form of document.querySelectorAll('#admin-accounts form'))form.reset();
 }
 if(changed&&activeTool==='review'){
  review=null;reviewPicked.clear();$('#admin-review-list').replaceChildren();
 }
 if(changed&&activeTool==='documents'){
  documentsHidden=null;documentsPicked.clear();$('#documents-hidden-list').replaceChildren();
 }
 if(changed&&activeTool==='pets'){resetPetScan();resetRecognition()}
 if(activeTool==='highlights')HighlightEditor.reset();
 if(activeTool==='music')resetMusic();
 if(changed&&activeTool==='turns')clearTurns();
 if(changed&&activeTool==='settings')restoreSavedDesign();
 $('#care-saved').hidden=true;
 activeTool=key;
 toggleTools(false);updateMenus(key);
 for(const [id,link] of tools){
  if(id===key||(id==='series'&&key==='stacks'))link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 for(const item of view.querySelectorAll(':scope > section'))item.classList.toggle('current',item===panel);
 if(changed||move){
  if(key==='overview'){view.hidden=false;message('')}else{view.hidden=true;message('Відкриваємо…')}
  $('#admin-bar').hidden=true;
 }
 $('#care-empty').hidden=true;
 if(changed)window.scrollTo({top:0,behavior:'instant'});
 try{
  switch(key){
   case 'tools':directory();break;
   case 'people':scroll=await openPeople(version);break;
   case 'overview':await overview(version);break;
   case 'training':await loadTraining(true);break;
   case 'review':await loadReview();break;
   case 'documents':await Promise.all([loadDocuments(version),refreshDocumentScan(undefined,true)]);break;
   case 'held':await loadHeld();break;
   case 'covers':await loadCovers();break;
   case 'turns':await loadTurns();break;
   case 'dates':await loadDates();break;
   case 'series':await loadSeries();break;
   case 'stacks':await loadStacks();break;
   case 'settings':await loadSettings();break;
   case 'highlights':await HighlightEditor.load();break;
   case 'music':await loadMusic(version);break;
   case 'homes':await loadHomes();break;
   case 'pets':
    await loadPets();
    if(version===navigation&&activeTool==='pets'){
     startRecognition('pets',!petPanel.groups.length);
     petScan();
    }
    break;
   case 'members':await loadMembers();await ImportPeople.load();await window.AdminGrownUp?.load?.();break;
   case 'backup':await loadBackup();break;
   case 'accounts':await loadAccounts();break;
   case 'history':await loadHistory(version);break;
   default:{const hidden=await api('/api/admin/hidden',undefined,tabSignal());if(version===navigation){data=hidden;render()}}
  }
  if(version!==navigation)return;
  const empty=emptyMessages[key] && panel.hidden;
  $('#care-empty').hidden=!empty;
  if(empty){
   const note=$('#care-empty p');
   note.textContent=emptyMessages[key];
   if(key==='held'&&(heldKind==='document'||privateTab(heldKind)))note.insertAdjacentHTML('beforeend',' '+trainingNext(heldKind==='document'?'documents':'nudity'));
  }
  panel.hidden=false;
  panel.classList.toggle('empty-panel',!!empty);
  view.hidden=false;
  message('');
  if(changed||move)focusTool();
  if(scroll)window.scrollTo({top:scroll,behavior:'instant'});
 }catch(err){
  if(isAbortError(err)||version!==navigation)return;
  view.hidden=true;
  message(err.message,true);
 }
}

let indexReadyForReview=false;
async function optionalTools(){
 let toolsState;
 try{toolsState=await api('/api/admin/optional-tools')}catch{toolsState={}}
 const face=toolsState.people,gate=toolsState.screening;
 indexReadyForReview=face==='indexed';
 tools.get('people').hidden=!indexReadyForReview;
 $('#people-capability').textContent=indexReadyForReview?'Індекс установлено':face==='ready'?'Увімкнено':face==='off'?'Вимкнено':face==='empty'?'В індексі немає облич':'Стан невідомий';
 $('#screen-capability').textContent=gate==='configured'?'Увімкнено':gate==='incomplete'?'Налаштування не завершено. Завантажені фото чекають приватної перевірки.':gate==='off'?'Вимкнено':'Стан невідомий';
}
async function load(){
 $('#insecure-login').hidden=true;
 const entering=navigation;
 await optionalTools();
 if(entering!==navigation)return;
 document.body.classList.add('signed-in');
 if (eventReview) {
  const focus=reviewParams.get('focus')||'';
  await loadSeries(focus);
  if(focus && series?.series[0]?.id!==focus)toast('Ця пара вже змінилася.');
  $('#sign-in-hint').hidden = true;
  $('#admin-login').hidden = true;
  $('#admin-workspace').hidden = false;
  $('#admin-logout').hidden = false;
  $('#admin-status').textContent = widerReview
   ? 'Розширений перегляд. Спочатку вибрано всі кадри. Зніміть позначки з тих, які хочете приховати, і підтвердьте вибір.'
   : 'Виберіть кадри, які хочете залишити, і підтвердьте вибір.';
  return;
 }
 $('#sign-in-hint').hidden=true;
 $('#admin-login').hidden=true;
 workspace.hidden=false;
 watchImports(++importSession);
 $('#admin-logout').hidden=false;
 $('#admin-status').textContent='';
 if(await Welcome.open())return;
 await openTool();
 if(activeTool!=='overview')window.AdminOverview?.refreshNewBadge?.();
}
$('#admin-login').onsubmit=async ev=>{ev.preventDefault();const f=ev.target;$('#login-error').textContent='';try{await api('/api/admin/login',byName?{name:f.elements.name.value,password:f.elements.password.value}:{password:f.elements.password.value});f.elements.password.value='';await load()}catch(err){$('#login-error').textContent=err.message}};
$('#admin-logout').onclick=async()=>{
 if(!await discardTurns()||!await leaveProfiles()||!await leaveHighlight()||!await leaveForm())return;
 try{await api('/api/admin/logout',{});showLogin('Ви вийшли.')}
 catch{showLogin('Не вдалося підтвердити вихід. Перевірте з’єднання й повторіть спробу.')}
};
api('/api/health').then(data=>{
 const label=$('#album-version');
 if(label && typeof data.version==='string' && Number.isInteger(data.schema)){
  label.textContent='Our Days · '+data.version+' · '+'Версія бази даних'+' '+data.schema;
  label.hidden=false;
 }
}).catch(()=>{});
(async()=>{try{const s=await api('/api/admin/session');byName=s.accounts;if(s.setup){showSetup();return}if(!s.configured){$('#admin-status').textContent='Вхід для адміністратора ще не налаштовано. Попросіть того, хто встановлював альбом, створити адміністратора.';return}if(s.authenticated)await load();else showLogin()}catch(err){$('#admin-status').textContent=err.status===404?'Сторінка запрацює після оновлення сервісу на домашньому сервері.':err.message}})();
$('#admin-removed-list').addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-restore-removed]');if(!b)return;
 const s=b.closest('[data-removed]'),id=s.dataset.removed;
 if(!await askAdmin('removed',`Повернути «${s.querySelector('h3').textContent}»?`,'Повернути подію',
  'Усі знову побачать цю подію. Приховані фото й відео в ній залишаться прихованими.'))return;
 b.disabled=true;try{await api('/api/admin/restore-removed-event',{event:id,confirm:id});toast('Подію повернуто до альбому');await load()}catch(err){toast(err.message);b.disabled=false}});

