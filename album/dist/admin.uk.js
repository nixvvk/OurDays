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
// Format the private sender of an import for administrators only.
function senderLabel(sender){
 if(sender&&sender.removed)return 'Надіслано видаленим учасником';
 if(sender&&sender.name){
  const name=String(sender.name[Locale.lang]||sender.name.en||sender.name.uk||(sender.id?Locale.member(sender.id):'')).trim();
  if(name)return `Надіслано: ${name}`;
 }
 return 'Відправника не вказано';
}
const IMPORTS_PAGE_SIZE=20;
let importsData=null,importsShown=IMPORTS_PAGE_SIZE,importsMoreBusy=false,importPoll,importSession=0;
const FAILURE_MODULES={
 documents:'Перевірка документів',
 privacy:'Перевірка приватності',
 nudity:'Перевірка приватності',
 faces:'Індекс облич',
 series:'Групування схожих фото',
 covers:'Обкладинки подій',
 import_dispatch:'Розміщення імпорту'
};
const FAILURE_REASONS={
 timeout:'Перевищено час очікування помічника',
 lease_expired:'Фонове завдання зупинилося до завершення',
 database_locked:'База даних альбому була зайнята',
 database_error:'Помилка бази даних альбому',
 missing_file:'Файл фото відсутній на диску',
 permission_denied:'Немає доступу до файлу на диску',
 storage_io:'Помилка читання або запису на диск',
 worker_unavailable:'Локальний помічник перевірки недоступний',
 worker_failed:'Локальний помічник перевірки несподівано зупинився',
 memory_limit:'Не вистачило пам’яті під час перевірки',
 invalid_data:'Нечитабельні або пошкоджені дані фото',
 input_conflict:'Фото змінилися під час перевірки',
 member_changed:'Склад родини змінився перед розміщенням',
 trip_conflict:'Поїздка або подія змінилася перед розміщенням',
 unexpected_error:'Неочікувана помилка фонової перевірки',
 unknown:'Фонова перевірка зупинилася з невідомої причини'
};
let processingFailures=[];
function normalizeFailures(list){
 return Array.isArray(list)?list.filter(f=>f&&typeof f==='object'):[];
}
function formatFailureEntry(f){
 const mod=typeof f.module==='string'&&f.module.trim()?(FAILURE_MODULES[f.module]||f.module.trim()):'Фонова перевірка';
 const known=typeof f.code==='string'?FAILURE_REASONS[f.code]:'';
 const extra=!known&&typeof f.errorType==='string'&&f.errorType.trim()?` (${f.errorType.trim()})`:'';
 const reason=(known||FAILURE_REASONS.unknown)+extra;
 const meta=[];
 const total=Number(f.total),cursor=Number(f.cursor),attempts=Number(f.attempts);
 if(Number.isFinite(total)&&total>0)meta.push(`${Number.isFinite(cursor)&&cursor>=0?Math.min(cursor,total):0} / ${total}`);
 if(Number.isFinite(attempts)&&attempts>0)meta.push('Спроб: '+attempts);
 return {module:mod,reason,meta:meta.join(' · ')};
}
function renderFailureItems(list){
 return normalizeFailures(list).map(f=>{
  const {module,reason,meta}=formatFailureEntry(f);
  return `<li class="processing-failure-item"><span class="processing-failure-main"><strong>${esc(module)}</strong> — ${esc(reason)}</span>${meta?` <small class="processing-failure-meta">${esc(meta)}</small>`:''}</li>`;
 }).join('');
}
function renderFailuresList(list){
 const html=renderFailureItems(list);
 return html?`<ul class="processing-failures">${html}</ul>`:'';
}
async function attachProcessingFailures(target,version,signal){
 const jobs=target?.jobs;
 if(!jobs||!((jobs.failedJobs??jobs.failed)>0)||Array.isArray(jobs.failures)||Array.isArray(target.failures))return target;
 try{
  const proc=await api('/api/admin/processing',undefined,signal);
  if(version!==navigation)return target;
  if(Array.isArray(proc?.failures)){
   processingFailures=normalizeFailures(proc.failures);
   return {...target,jobs:{...jobs,failures:proc.failures}};
  }
 }catch(err){if(isAbortError(err))throw err}
 return target;
}
function importStatus(run){
 const heading={receiving:'Отримуємо фото',processing:'Перевіряємо імпортовані файли',complete:'Перевірку файлів завершено',attention:'Імпорт потребує уваги'}[run.state];
 if(!heading)return '';
 const counts=run.state==='complete'||run.state==='attention';
 const detail=counts?
  `Додано ${Number(run.added)} · Уже в альбомі ${Number(run.alreadyInAlbum)} · На перегляді ${Number(run.waiting)} · Помилка ${Number(run.failed)}`:
  `Перевірено файлів ${Number(run.checked)} / ${Number(run.total)}`;
 const eta=run.state==='processing'&&Number(run.secondsRemaining)>0?
  ` · Орієнтовно залишилося хвилин ${Math.max(1,Math.ceil(run.secondsRemaining/60))}`:'';
 const warning=run.state==='attention'?` · Незавершено ${Number(run.blocked)}`:'';
 const reasons=run.state==='attention'&&Array.isArray(run.failureCodes)&&run.failureCodes.length?
  ' · '+run.failureCodes.map(c=>FAILURE_REASONS[c]||FAILURE_REASONS.unknown).join(', '):'';
 const dispatchId=run.state==='attention'&&typeof run.dispatchId==='string'&&/^[a-f0-9]{24}$/.test(run.dispatchId)?run.dispatchId:'';
 const dispatchTicket=dispatchId&&typeof run.dispatchTicket==='string'&&/^[a-f0-9]{24}$/.test(run.dispatchTicket)?run.dispatchTicket:'';
 const blockedCount=Math.max(0,Number(run.blocked)||0);
 const dismissHtml=dispatchTicket&&blockedCount?
  `<button type="button" class="admin-delete" data-dispatch-dismiss="${esc(dispatchId)}" data-dispatch-ticket="${esc(dispatchTicket)}" data-dispatch-count="${blockedCount}">Відхилити заблокований імпорт</button>`:'';
 const actionsHtml=dispatchId?
  `<div class="import-actions"><button type="button" class="text-button" data-dispatch-retry="${esc(dispatchId)}">Повторити розміщення</button>${dismissHtml}</div>`:'';
 const when=new Date(Number(run.started)*1000).toLocaleString(Locale.locale);
 return `<div class="held-group"><p><strong>${esc(heading)}</strong><small>${esc(when)} · ${esc(detail+eta+warning+reasons)}</small></p>${actionsHtml}</div>`;
}
function renderRunProgress(runs){
 const live=$('#import-progress');
 if(!live)return;
 const recent=runs.filter(r=>r.state==='complete'?Date.now()/1000-r.finished<3600:
  r.state!=='receiving'||Date.now()/1000-r.started<86400);
 const html=recent.slice(0,3).map(importStatus).join('');
 if(live.innerHTML!==html)live.innerHTML=html;
 live.hidden=!html;
}
let lastProcessing=null,notifyProcessing=false;
function processingText(p){
 if(p.state==='attention')return 'Обробка потребує уваги';
 if(p.state==='complete')return 'Обробку альбому завершено';
 if(p.receiving)return 'Отримуємо фото й відео';
 if(p.checking||p.placing)return 'Перевіряємо й додаємо фото та відео';
 return 'Упорядковуємо альбом';
}
function processingNote(p){
 if(p.state==='attention')return 'Перевірте невдалі завдання в розділі навчання або відкрийте журнал дій.';
 if(p.state==='complete')return p.waitingReview===0?'Нічого не чекає на розбір імпорту.':'Фото й відео, що очікують на рішення, залишаються приватними. Їх уже можна переглянути.';
 if(p.receiving)return 'Чекаємо на завершення надсилання. Відновіть перерваний імпорт.';
 if(p.checking||p.placing)return `Файлів для перевірки ${Number(p.checking)} · Пакетів для додавання ${Number(p.placing)}`;
 return p.secondsRemaining>0?
  `Орієнтовно залишилося (хв) ${Math.max(1,Math.ceil(p.secondsRemaining/60))}`:
  'Оцінюємо час під час роботи кожного етапу…';
}
function renderProcessing(p){
 const box=$('#album-processing');
 if(!box)return;
 if(!p){
  box.hidden=true;lastProcessing=null;notifyProcessing=false;processingFailures=[];
  $('#processing-stages').replaceChildren();
  $('#processing-outcome').replaceChildren();$('#processing-outcome').hidden=true;
  $('#processing-scope').hidden=true;return;
 }
 const failures=normalizeFailures(p.failures);
 processingFailures=failures;
 const finished=lastProcessing==='processing'&&p.state==='complete';
 const settled=lastProcessing&&lastProcessing!=='complete'&&p.state==='complete';
 lastProcessing=p.state;
 const stageList=Array.isArray(p.stages)?p.stages:[];
 box.hidden=p.state==='complete'&&!stageList.length&&!failures.length;
 window.AdminOverview?.syncCalm?.();
 $('#processing-title').textContent=processingText(p);
 $('#processing-note').textContent=processingNote(p);
 const outcome=$('#processing-outcome');
 outcome.replaceChildren();
 outcome.hidden=true;
 const stages=$('#processing-stages');
 const labels={video:'Готуємо й перевіряємо відео',documents:'Перевіряємо, чи є документи та знімки екрана',nudity:'Перевіряємо приватність фото',privacy:'Перевіряємо приватність фото',faces:'Шукаємо обличчя',series:'Порівнюємо схожі фото',covers:'Перевіряємо фото для обкладинок подій'};
 const stageHtml=(p.state==='complete'?[]:stageList).map(s=>{
  const label=labels[s.module];
  if(!label||!(s.total>0)||(!s.failed&&s.done>=s.total))return '';
  return `<label class="processing-row"><span>${esc(label)}${s.failed?' · Перевірка не вдалася':''}</span><progress max="${Number(s.total)}" value="${Number(s.done)}"></progress><span>${Number(s.done)} / ${Number(s.total)}</span></label>`;
 }).join('');
 const failureHtml=renderFailuresList(failures);
 const html=stageHtml+failureHtml;
 if(stages.innerHTML!==html)stages.innerHTML=html;
 $('#processing-scope').hidden=!stageHtml;
 if(failures.length&&activeTool==='training'&&summaryData&&((summaryData.jobs?.failedJobs??summaryData.jobs?.failed)>0)&&!Array.isArray(summaryData.jobs?.failures)){
  drawTrainingSummary(summaryData);
 }
 if(settled&&activeTool==='overview'){
  const session=importSession,version=navigation;
  api('/api/library').then(album=>{
   if(session===importSession&&version===navigation&&activeTool==='overview'&&lastProcessing==='complete'&&
      Number.isInteger(album.totalPhotos)&&Number.isInteger(album.totalEvents))showAlbumTotals(album);
  }).catch(()=>{});
 }
 const button=$('#processing-notify');
 button.hidden=p.state!=='processing'||!window.Notification||!window.isSecureContext;
 const denied=window.Notification?.permission==='denied';
 button.disabled=denied;
 button.textContent=denied?'Сповіщення в цьому браузері заблоковано':notifyProcessing?'Скасувати сповіщення':'Сповістити про завершення · залиште вкладку відкритою';
 button.onclick=async()=>{
  if(notifyProcessing){notifyProcessing=false;button.textContent='Сповістити про завершення · залиште вкладку відкритою';return}
  const session=importSession;
  try{
   const permission=await Notification.requestPermission();
   if(session!==importSession||lastProcessing!=='processing')return;
   if(permission==='granted'){notifyProcessing=true;button.textContent='Скасувати сповіщення';return}
  }catch{}
  toast('Сповіщення недоступні. Стежте за обробкою в цій вкладці.');
 };
 if(finished){
  const message=processingText(p);
  toast(message);
  if(notifyProcessing&&window.Notification?.permission==='granted'){
   try{new Notification('Our Days',{body:message})}catch{}
  }
  notifyProcessing=false;
  const session=importSession;
  api('/api/admin/training').then(data=>{
   if(session===importSession&&!workspace.hidden)drawTrainingSummary(data);
  }).catch(()=>{});
 }
}
function retryDelay(value){
 const seconds=Number(value);
 return Number.isInteger(seconds)&&seconds>0?Math.min(seconds,120)*1000:10000;
}
async function watchImports(session){
 if(session!==importSession||workspace.hidden)return;
 clearTimeout(importPoll);
 let active=false,delay=10000;
 try{
  const result=await api('/api/admin/imports/progress');
  if(session!==importSession||workspace.hidden)return;
  const rows=result.background||[];
  active=result.processing?.state==='processing'||rows.some(r=>r.state==='processing'||r.state==='receiving');
  TellUs.progress(active);window.AdminGrownUp?.progress?.(active);
  renderRunProgress(rows);
  renderProcessing(result.processing);
  if(activeTool==='history'&&importsData&&JSON.stringify(importsData.background||[])!==JSON.stringify(rows)){
   importsData.background=rows;
   if(!document.querySelector('dialog[open]'))renderImports();
  }
 }catch(err){
  if(err.status===404||session!==importSession||workspace.hidden)return;
  const note=$('#processing-note');
  const maintenance=[502,503,504].includes(err.status);
  if(maintenance)delay=retryDelay(err.retryAfter);
  if(note)note.textContent=maintenance?'Альбом тимчасово недоступний. Незабаром повторимо спробу…':'Перебіг обробки невідомий. Перевіряємо знову…';
  active=true;
 }
 if(session===importSession&&!workspace.hidden)importPoll=setTimeout(()=>watchImports(session),active?delay:60000);
}
function normalizeImportsPayload(raw){
 if(Array.isArray(raw))return {imports:raw,background:[],hasMore:false,nextOffset:null};
 if(!raw||typeof raw!=='object')return {imports:[],background:[],hasMore:false,nextOffset:null};
 const imports=Array.isArray(raw.imports)?raw.imports:[];
 const background=Array.isArray(raw.background)?raw.background:[];
 const nextOffset=Number.isInteger(raw.nextOffset)&&raw.nextOffset>=0?raw.nextOffset:null;
 const hasMore=typeof raw.hasMore==='boolean'?raw.hasMore:(nextOffset!==null&&nextOffset>=imports.length&&imports.length>0);
 return {imports,background,hasMore,nextOffset};
}
function hasMoreImports(){
 const rows=importsData?.imports||[];
 return rows.length>importsShown||Boolean(importsData?.hasMore);
}
function renderImports(){
 const box=$('#admin-imports'),list=$('#admin-imports-list');
 const rows=importsData?.imports||[];
 const runs=importsData?.background||[];
 box.hidden=!rows.length&&!runs.length;
 if(box.hidden){list.replaceChildren();return}
 const cards=rows.slice(0,importsShown).map(imp=>{
  const when=imp.created?new Date(imp.created).toLocaleString(Locale.locale):'';
  const who=senderLabel(imp.sender);
  const videos=Number(imp.videos)||0,count=(Number(imp.photos)||0)+videos;   // an import has photos or videos, never both
  return `<div class="held-group import-row" data-import-batch="${esc(imp.batch)}"><p><strong>${esc(who)}</strong><small>${when?esc(when)+' · ':''}${AdminOverview.importResult(imp)}</small></p><div class="import-actions">${imp.undo?`<button type="button" class="text-button" data-import-undo="${esc(imp.undo)}">Скасувати приховування цього імпорту</button>`:(count?`<button type="button" class="admin-delete" data-import-hide="${esc(imp.batch)}">Приховати все з цього імпорту</button>`:'')}</div></div>`;
 });
 const more=hasMoreImports()?`<button type="button" id="admin-imports-more" class="text-button" data-imports-more${importsMoreBusy?' disabled':''}>Показати старіші імпорти</button>`:'';
 list.innerHTML=runs.map(importStatus).join('')+cards.join('')+more;
}
async function loadImports(preserveShown=false,version=navigation,signal=tabSignal()){
 if(!preserveShown)importsShown=IMPORTS_PAGE_SIZE;
 let next;
 try{next=normalizeImportsPayload(await api('/api/admin/imports',undefined,signal))}
 catch(err){
  if(isAbortError(err)||version!==navigation)return;
  if(err.status!==404)throw err;
  next=normalizeImportsPayload({imports:[]});
 }
 if(version!==navigation)return;
 importsData=next;
 renderImports();
}
async function loadMoreImports(){
 if(importsMoreBusy||!importsData)return;
 const rows=importsData.imports||[];
 if(rows.length>importsShown){
  importsShown+=IMPORTS_PAGE_SIZE;
  renderImports();
  return;
 }
 if(!importsData.hasMore)return;
 const version=navigation,signal=tabSignal();
 const offset=Number.isInteger(importsData.nextOffset)?importsData.nextOffset:rows.length;
 importsMoreBusy=true;
 renderImports();
 try{
  const page=normalizeImportsPayload(await api(`/api/admin/imports?offset=${encodeURIComponent(offset)}&limit=${IMPORTS_PAGE_SIZE}`,undefined,signal));
  if(version!==navigation||!importsData)return;
  const seen=new Set(rows.map(r=>r?.batch));
  const merged=[...rows,...page.imports.filter(r=>!r?.batch||!seen.has(r.batch))];
  importsData={
   ...importsData,
   imports:merged,
   background:page.background.length?page.background:importsData.background,
   hasMore:page.hasMore,
   nextOffset:page.nextOffset
  };
  importsShown=Math.max(importsShown+IMPORTS_PAGE_SIZE,merged.length);
 }catch(err){
  if(!isAbortError(err)&&version===navigation)toast(err.message);
 }finally{
  importsMoreBusy=false;
  if(version===navigation&&importsData)renderImports();
 }
}
async function loadActivityLog(version=navigation,signal=tabSignal()){
 const full=await api('/api/admin/hidden',undefined,signal);
 if(version!==navigation)return;
 data=full;
 if(activeTool==='history')render();
}
async function loadHistory(version=navigation){
 const signal=tabSignal();
 await Promise.all([loadImports(false,version,signal),loadActivityLog(version,signal)]);
}
async function hideImport(batch,button){
 if(button)button.disabled=true;
 try{
  const preview=await api('/api/admin/imports/preview',{batch});
  const count=Number(preview.count)||0,shared=Number(preview.shared)||0;
  if(!count){
   toast(shared?`Немає фото для приховування. Фото, які також є в іншому імпорті, залишаться видимими (${shared}).`:'У цьому імпорті не залишилося видимих фото для приховування.');
   return false;
  }
  const details=[`Буде приховано: ${count}. Цей крок можна скасувати або повернути фото пізніше на сторінці «Приховані фото й відео».`,preview.waiting?`Ще чекають · ${Number(preview.waiting)}. Вони чекатимуть на перевірку, доки ви самі не додасте їх або не скасуєте приховування імпорту.`:'',shared?`Фото, які також надіслані в іншому імпорті, залишаться видимими: ${shared}.`:''].filter(Boolean).join('\n\n');
  const result=await askAdmin('history',`Приховати цей імпорт (${count})?`,'Приховати все з цього імпорту',details,{danger:true,submit:()=>api('/api/admin/imports/hide',{batch,ticket:preview.ticket})});
  if(result){
   toast(`Приховано фото: ${result.count}`);
   data=null;
   await Promise.all([loadImports(true),activeTool==='history'?loadActivityLog():Promise.resolve()]);
   return true;
  }
  return false;
 }catch(err){toast(err.message);return false}
 finally{if(button&&button.isConnected)button.disabled=false}
}
async function undoImport(batch,undo,button){
 if(button)button.disabled=true;
 try{
  const result=await api('/api/admin/imports/undo',{batch,undo});
  toast(`Повернуто фото: ${result.count}`);
  data=null;
  await Promise.all([loadImports(true),activeTool==='history'?loadActivityLog():Promise.resolve()]);
  return true;
 }catch(err){toast(err.message);return false}
 finally{if(button&&button.isConnected)button.disabled=false}
}
async function resolveBlockedDispatch(action,rawDispatchId,button,rawTicket='',rawCount=0){
 const dispatchId=String(rawDispatchId||'').trim();
 if(!/^[a-f0-9]{24}$/.test(dispatchId))return false;
 if(action==='dismiss'){
  const ticket=String(rawTicket||'').trim(),count=Math.max(0,Number(rawCount)||0);
  if(!/^[a-f0-9]{24}$/.test(ticket)||!count)return false;
  if(button)button.disabled=true;
  try{
   const details=photoWord(count)+' · '+'Нерозміщені фото в цьому заблокованому імпорті буде відкладено без публікації. Наступні імпорти з тієї самої медіатеки пропустять їх, а повторне завантаження того самого файлу вважатиметься дублікатом, доки ви не скасуєте цей крок у розділі «Розібрати імпорт». Файли його відео буде видалено через 30 днів.';
   const result=await askAdmin('history','Відхилити заблокований імпорт ('+count+')?','Відхилити заблокований імпорт',details,{
    danger:true,
    submit:async()=>{
     try{return await api('/api/admin/imports/dispatch',{action:'dismiss',dispatchId,ticket,confirmed:true})}
     catch(err){
      if(err.status===409||err.status===404){
       watchImports(importSession);
       if(activeTool==='history')loadImports(true);
      }
      throw err;
     }
    }
   });
   if(!result)return false;
   toast('Заблокований імпорт відхилено.');
   data=null;
   await Promise.all([
    watchImports(importSession),
    activeTool==='history'?loadImports(true):Promise.resolve(),
    activeTool==='history'?loadActivityLog():Promise.resolve()
   ]);
   return true;
  }catch(err){toast(err.message);return false}
  finally{if(button&&button.isConnected)button.disabled=false}
 }
 if(button)button.disabled=true;
 try{
  await api('/api/admin/imports/dispatch',{action,dispatchId});
  toast('Розміщення імпорту знову поставлено в чергу.');
  data=null;
  await Promise.all([
   watchImports(importSession),
   activeTool==='history'?loadImports(true):Promise.resolve(),
   activeTool==='history'?loadActivityLog():Promise.resolve()
  ]);
  return true;
 }catch(err){toast(err.message);return false}
 finally{if(button&&button.isConnected)button.disabled=false}
}
function handleDispatchActionClick(ev){
 const retryBtn=ev.target.closest('[data-dispatch-retry]');
 if(retryBtn)return resolveBlockedDispatch('retry',retryBtn.dataset.dispatchRetry,retryBtn);
 const dismissBtn=ev.target.closest('[data-dispatch-dismiss]');
 if(dismissBtn)return resolveBlockedDispatch('dismiss',dismissBtn.dataset.dispatchDismiss,dismissBtn,dismissBtn.dataset.dispatchTicket,dismissBtn.dataset.dispatchCount);
 return undefined;
}
$('#import-progress')?.addEventListener('click',handleDispatchActionClick);
$('#admin-imports-list').addEventListener('click',ev=>{
 if(handleDispatchActionClick(ev)!==undefined)return;
 if(ev.target.closest('[data-imports-more]'))return loadMoreImports();
 const hideBtn=ev.target.closest('[data-import-hide]');
 if(hideBtn)return hideImport(hideBtn.dataset.importHide,hideBtn);
 const undoBtn=ev.target.closest('[data-import-undo]');
 if(undoBtn)return undoImport(undoBtn.closest('[data-import-batch]').dataset.importBatch,undoBtn.dataset.importUndo,undoBtn);
});
let settings=null,chosenDesign='light';
const designCards={
 light:{name:'Світле',note:'Теплий папір і темно-зелений текст'},
 dark:{name:'Темне',note:'Глибоке темне тло, фото без затемнення'},
 christmas:{name:'Різдвяне',note:'Хвойна гілка, золоті акценти й теплі вогники'}
};
function designList(){return window.SiteSettings?.DESIGNS||['light','dark','christmas']}
function resolveSiteDesign(site){
 if(window.SiteSettings?.resolveDesign)return window.SiteSettings.resolveDesign(site);
 if(site&&typeof site.design==='string'&&designList().includes(site.design))return site.design;
 return site&&site.festive?'christmas':'light';
}
function applyPreviewDesign(design){
 const valid=designList().includes(design)?design:'light';
 chosenDesign=valid;
 if(window.SiteSettings?.applyDesign)window.SiteSettings.applyDesign(document,valid);
 else{
  document.documentElement.dataset.design=valid;
  if(valid==='christmas')document.documentElement.dataset.festive='christmas';
  else delete document.documentElement.dataset.festive;
 }
 const box=$('#settings-designs');
 if(box)for(const card of box.querySelectorAll('.design-card'))card.classList.toggle('is-selected',card.dataset.designCard===valid);
}
function restoreSavedDesign(){
 const saved=settings?.site||window.AlbumSettings?.site;
 if(saved)applyPreviewDesign(resolveSiteDesign(saved));
}
function renderSettings(){
 const site=settings.site,langs=[...site.languages].sort((a,b)=>(b===Locale.lang)-(a===Locale.lang)),field=(lang,key,label,max)=>`<label>${label}<input name="${key}.${esc(lang)}" maxlength="${max}" value="${esc(site[key][lang]||'')}"></label>`;
 $('#settings-languages').innerHTML=langs.map(l=>`<fieldset class="settings-language"><legend>${esc(languageNames[l]||l)}${l===site.sourceLanguage?' · основна мова':''}</legend>${field(l,'title','Назва альбому',60)}${field(l,'caption','Підпис під назвою',80)}${field(l,'uploadNote','Пояснення на сторінці завантаження (можна залишити порожнім)',300)}</fieldset>`).join('');
 const active=resolveSiteDesign(site);
 chosenDesign=active;
 const designsBox=$('#settings-designs');
 if(designsBox){
  designsBox.innerHTML=designList().map(id=>{
   const info=designCards[id]||{name:id,note:''};
   return `<label class="design-card${id===active?' is-selected':''}" data-design-card="${esc(id)}"><input type="radio" name="design" value="${esc(id)}"${id===active?' checked':''}><span class="design-swatch design-swatch-${esc(id)}" aria-hidden="true"><span class="swatch-bar"><i></i></span><span class="swatch-grid"><span></span><span></span></span></span><strong>${esc(info.name)}</strong><small>${esc(info.note)}</small></label>`;
  }).join('');
  designsBox.onchange=ev=>{
   const input=ev.target?.closest?.('input[name="design"]')||(ev.target?.name==='design'?ev.target:null);
   if(input)applyPreviewDesign(input.value);
  };
 }
 $('#settings-error').textContent='';
 // Show the new name and design on this page too, without a reload.
 if(window.AlbumSettings&&window.SiteSettings){Object.assign(window.AlbumSettings.site,site);window.SiteSettings.apply(document,window.AlbumSettings)}
 else applyPreviewDesign(active);
}
async function loadSettings(){
 const version=navigation;
 const [next,ready]=await Promise.all([api('/api/admin/settings',undefined,tabSignal()),api('/api/admin/ready',undefined,tabSignal()).catch(()=>null)]);
 if(version!==navigation)return;
 settings=next;renderSettings();rememberForm('settings');drawReady(ready);
}
$('#settings-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target;
 const pickedDesign=f.elements.design?.value||chosenDesign||'light';
 const validDesign=designList().includes(pickedDesign)?pickedDesign:'light';
 const body={design:validDesign,festive:validDesign==='christmas'};
 for(const key of ['title','caption','uploadNote']){body[key]={};for(const l of settings.site.languages)body[key][l]=f.elements[key+'.'+l].value}
 try{const r=await api('/api/admin/settings',body);rememberForm('settings');toast(r.changed.length?'Налаштування збережено':'Змін немає');await load()}catch(err){$('#settings-error').textContent=err.message}
};
$('#settings-reset').onclick=async()=>{
 if(!await askAdmin('settings','Скинути налаштування альбому?','Повернути початкові',
  'Назва альбому, підписи й оформлення повернуться до початкових налаштувань.',{danger:true}))return;
 try{await api('/api/admin/settings/reset',{});rememberForm('settings');toast('Налаштування повернуто до початкових');await load()}catch(err){$('#settings-error').textContent=err.message}};
let family=null;
const MEMBER_GROUPS=['family','relatives','friends','pets'];
const MEMBER_GROUP_LABELS={family:'Родина',relatives:'Родичі',friends:'Друзі',pets:'Тварини'};
function resolveMemberGroup(m){
 if(m&&m.kind==='pet')return 'pets';
 if(m&&['family','relatives','friends'].includes(m.group))return m.group;
 return 'family';
}
// Keep existing import keys stable. Offer a readable, unique suggestion
// when a new name is entered, including a fallback for non-Latin names.
function suggestedCode(name, taken){
 const stem=name.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
  .replace(/[^a-z0-9]+/g,'-').replace(/^[^a-z]+/,'').slice(0,26).replace(/-$/,'') || 'person';
 let code=stem;
 for(let i=2;taken.has(code);i++)code=stem+'-'+i;
 return code;
}
function memberBlock(m,isNew){return AdminFamily.card(m,isNew)}
function syncMemberGroups(){AdminFamily.syncGroups()}
function fillCodes(){
 const taken=new Set(family.members.map(m=>m.id));
 const fresh=[...document.querySelectorAll('#members-list [data-member=""]')];
 for(const row of fresh){
  const field=row.querySelector('[name=id]');
  if(field.dataset.custom && field.value.trim())taken.add(field.value.trim());
 }
 for(const row of fresh){
  const field=row.querySelector('[name=id]');
  if(field.dataset.custom && field.value.trim())continue;
  field.value=suggestedCode(row.querySelector('[data-main-name]')?.value.trim()||[...row.querySelectorAll('[name^="name."]')].map(i=>i.value.trim()).find(Boolean)||'',taken);
  taken.add(field.value);
 }
}
// A library name represents a set of tags. Never rewrite a photo or silently transfer face decisions.
function correctedMembers(list,source,from,to,tag){
 const a=list.find(m=>m.id===from),b=list.find(m=>m.id===to);
 if(!a||!b||a===b||a.kind==='pet'||b.kind==='pet')return null;
 const combine=tag===null;
 const primary=a.name[source]||Object.values(a.name).find(Boolean)||'';
 if(!combine&&(!a.aliases.includes(tag)||tag.toLowerCase()===primary.toLowerCase()))return null;
 if(combine&&a.birthday&&b.birthday&&a.birthday!==b.birthday)return null;
 const moved=combine?a.aliases:[tag];
 const members=list.filter(m=>m!==a||!combine).map(m=>{
  if(m===a)return {...m,aliases:m.aliases.filter(t=>t!==tag)};
  if(m===b)return {...m,aliases:[...m.aliases,...moved],birthday:m.birthday||(combine?a.birthday:'')};
  return m;
 });
 return {members,moved,combine,a,b};
}
function familyEntries(list){
 return list.map(({use,...entry})=>entry);
}
let correctionUndo=null,editingFamily=false;
function prepareCorrection(){
 const area=$('#family-correction');
 if(!area||!family?.revision)return;
 const people=family.members.filter(m=>m.kind!=='pet'),lang=family.sourceLanguage;
 const from=$('#correction-from'),to=$('#correction-to'),tag=$('#correction-tag');
 const apply=$('#correction-apply'),cancel=$('#correction-cancel'),undo=$('#correction-undo'),review=$('#correction-review');
 const summary=$('#correction-preview'),err=$('#correction-error');
 const called=(m,first=Locale.lang)=>m.name[first]||m.name[lang]||Object.values(m.name).find(Boolean)||m.id;
 const option=m=>`<option value="${esc(m.id)}">${esc(called(m))}</option>`;
 let pending=null;
 editingFamily=false;
 area.hidden=people.length<2&&!correctionUndo;
 function reset(){
  pending=null;
  summary.replaceChildren();err.textContent='';
  apply.hidden=cancel.hidden=true;
  review.hidden=people.length<2;
  undo.hidden=!correctionUndo;
  from.disabled=to.disabled=tag.disabled=people.length<2;
 }
 function fill(){
  reset();
  const person=people.find(m=>m.id===from.value);
  if(!person)return;
  to.innerHTML='<option value="">Виберіть людину</option>'+people.filter(m=>m!==person).map(option).join('');
  tag.innerHTML='<option value="">Виберіть ім’я</option>'+
   person.aliases.filter(t=>t.toLowerCase()!==called(person,lang).toLowerCase()).map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join('')+
   '<option value="all">Усі: це одна людина, записана двічі</option>';
 }
 from.innerHTML=people.map(option).join('');fill();
 from.onchange=fill;to.onchange=tag.onchange=cancel.onclick=reset;
 function ready(){
  if(!editingFamily)return true;
  err.textContent='Спочатку збережіть інші зміни в розділі «Родина».';
  return false;
 }
 review.onclick=()=>{
  reset();
  if(!ready())return;
  if(!tag.value||!to.value){err.textContent='Виберіть ім’я та людину, якій його передати.';return}
  const choice=tag.value==='all'?null:tag.selectedOptions[0].textContent;
  pending=correctedMembers(family.members,lang,from.value,to.value,choice);
  if(!pending){err.textContent='Спочатку перевірте обидва профілі та дати народження.';return}
  const {a,b,moved,combine}=pending;
  const note=combine?'Перший профіль буде видалено. Другий збереже своє ім’я, код і групу.':'Обидва профілі залишаться в розділі «Родина».';
  summary.innerHTML=`<p><strong>${esc(called(a))} → ${esc(called(b))}</strong></p><ul>${moved.map(t=>`<li>${esc(t)} · ${photoWord(a.use[t]||0)}</li>`).join('')}</ul><p>${note}</p><p>Початкові позначки з бібліотеки залишаться на фото. Зміну можна скасувати тут до виходу або наступного редагування.</p>`;
  apply.hidden=cancel.hidden=false;
  from.disabled=to.disabled=tag.disabled=true;
  review.hidden=undo.hidden=true;
  apply.focus();
 };
 async function save(list,restore){
  if(!list||!ready()||area.inert)return;
  const previous=family,form=$('#members-form');
  area.inert=form.inert=true;
  try{
   const next=await api('/api/admin/members',{members:familyEntries(list),revision:previous.revision});
   if(family!==previous||activeTool!=='members')return;
   correctionUndo=restore?null:previous.members;
   family=next;
   if(window.AlbumSettings)window.AlbumSettings.members=next.members.map(({use,birthday,...m})=>m);
   renderMembers();
   summary.textContent=restore?'Виправлення скасовано':'Склад родини збережено';
   toast(summary.textContent);
  }catch(e){
   err.textContent=e.status===409?'Склад родини або позначки на фото змінилися. Оновіть сторінку й перевірте ще раз.':e.message;
  }finally{area.inert=form.inert=false}
 }
 apply.onclick=()=>save(pending?.members,false);
 undo.onclick=()=>save(correctionUndo,true);
}
// Leave the fields and their order intact, including native validation of a closed row.
function setupProfiles(){AdminFamily.setup()}
function renderMembers(){
 prepareCorrection();
 const buckets=Object.fromEntries(MEMBER_GROUPS.map(g=>[g,[]]));
 for(const m of family.members)buckets[resolveMemberGroup(m)].push(m);
 $('#members-list').innerHTML=MEMBER_GROUPS.map(g=>`<section class="member-group" data-group="${g}"><h3>${MEMBER_GROUP_LABELS[g]}</h3><p class="muted member-group-empty"${buckets[g].length?' hidden':''}>У цій групі поки нікого немає.</p><div class="member-group-items">${buckets[g].map(m=>memberBlock(m,false)).join('')}</div></section>`).join('');
 syncMemberGroups();setupProfiles();
 window.AdminFamily?.setDirty?.(false);
 if(typeof ImportPeople!=='undefined')ImportPeople.render?.();
 $('#members-error').textContent='';
}
async function loadMembers(){
 const version=navigation;
 const next=await api('/api/admin/members',undefined,tabSignal());
 if(version!==navigation)return;
 family=next;correctionUndo=null;renderMembers();
}
$('#members-form').addEventListener('input',()=>{editingFamily=true;window.AdminFamily?.setDirty?.(true)});
$('#members-form').addEventListener('change',()=>{editingFamily=true;window.AdminFamily?.setDirty?.(true)});
$('#members-form').addEventListener('click',e=>{
 if(e.target.closest('#member-add,#pet-add,[data-member-move],[data-member-remove]')){editingFamily=true;window.AdminFamily?.setDirty?.(true)}
});
function addMemberRow(kind){
 const isPet=kind==='pet';
 const group=isPet?'pets':'relatives';
 const container=$(`#members-list .member-group[data-group="${group}"] .member-group-items`);
 if(!container)return;
 container.insertAdjacentHTML('beforeend',memberBlock({id:'',name:{},aliases:[],use:{},kind:isPet?'pet':'person',group},true));
 fillCodes();
 syncMemberGroups();
 setupProfiles();
 editingFamily=true;window.AdminFamily?.setDirty?.(true);
 container.lastElementChild?.querySelector('[data-main-name]')?.focus();
}
$('#member-add').onclick=()=>addMemberRow('person');
$('#pet-add')?.addEventListener('click',()=>addMemberRow('pet'));
$('#members-cancel')?.addEventListener('click',()=>{
 editingFamily=false;window.AdminFamily?.setDirty?.(false);
 if(family)renderMembers();
});
$('#members-list').addEventListener('input',ev=>{
 if(ev.target.name==='id')ev.target.dataset.custom='1';
 if(ev.target.hasAttribute('data-main-name'))fillCodes();
});
$('#members-list').addEventListener('change',ev=>{
 if(ev.target.name!=='group')return;
 const card=ev.target.closest('.member');
 if(!card||card.dataset.memberKind==='pet')return;
 const nextGroup=['family','relatives','friends'].includes(ev.target.value)?ev.target.value:'family';
 card.dataset.memberGroup=nextGroup;
 for(const el of card.querySelectorAll('.member-album-field,.member-album-hint'))el.hidden=nextGroup==='family';
 const dest=$(`#members-list .member-group[data-group="${nextGroup}"] .member-group-items`);
 if(dest&&card.parentElement!==dest)dest.append(card);
 syncMemberGroups();
 ev.target.focus();
});
$('#members-list').addEventListener('click',ev=>{
 const move=ev.target.closest('[data-member-move]');
 if(move){
  const card=move.closest('.member'),dir=Number(move.dataset.memberMove);
  const sibling=dir<0?card?.previousElementSibling:card?.nextElementSibling;
  if(card&&sibling&&sibling.classList.contains('member')){
   if(dir<0)sibling.before(card);else sibling.after(card);
   syncMemberGroups();
   move.focus();
  }
  return;
 }
 const b=ev.target.closest('[data-member-remove]');
 if(b){b.closest('.member').remove();syncMemberGroups()}
});
$('#members-form').onsubmit=async ev=>{
 ev.preventDefault();
 fillCodes();
 const members=[...document.querySelectorAll('#members-list .member')].map(f=>{
  const isPet=f.dataset.memberKind==='pet';
  const groupSel=f.querySelector('[name=group]');
  const group=isPet?'pets':(['family','relatives','friends'].includes(groupSel?.value)?groupSel.value:'family');
  const birth=f.querySelector('[name=birthday]');
  return {id:f.querySelector('[name=id]').value.trim(),
   name:Object.fromEntries(family.languages.map(l=>[l,f.querySelector(`[name="name.${l}"]`).value])),
   aliases:f.querySelector('[name=aliases]').value.split(',').map(s=>s.trim()).filter(Boolean),
   group,
   ...(isPet?{kind:'pet'}:{album:f.querySelector('[name=album]')?.checked!==false}),
   ...(birth&&birth.value!==birth.defaultValue?{birthday:birth.value.trim()}:{})};
 });
 try{const r=await api('/api/admin/members',{members,revision:family.revision});toast(r.changed.length?'Склад родини збережено':'Змін немає');if(window.AlbumSettings)window.AlbumSettings.members=r.members.map(({use,birthday,...m})=>m);familyChecked=true;editingFamily=false;window.AdminFamily?.setDirty?.(false);await load();if(activeTool==='members'){ImportPeople.load();window.AdminGrownUp?.load?.();$('#care-saved').hidden=false;$('#care-saved').scrollIntoView({block:'nearest'})}}catch(err){$('#members-error').textContent=err.status===409?'Склад родини або позначки на фото змінилися. Оновіть сторінку й перевірте ще раз.':err.message}
};
let accounts=null;
function renderAccounts(){
 const shared=accounts.shared,day=d=>new Date(d).toLocaleDateString(Locale.locale);
 $('#accounts-note').textContent=shared?'Зараз вхід за спільним паролем, який задали під час встановлення альбому. Створіть власний обліковий запис з іменем: тоді в журналі буде видно, хто що зробив, а пароль можна буде змінювати тут. Після створення спільний пароль перестане діяти, і потрібно буде увійти знову вже за іменем.':'Кожен адміністратор входить під своїм іменем і паролем. Забутий пароль можна задати знову лише командою на сервері (див. hosting/README.md).';
 $('#accounts-list').innerHTML=accounts.accounts.map(a=>`<div class="account" data-account="${esc(a.name)}"><strong>${esc(a.name)}</strong>${a.name===accounts.me?' <span class="muted">(це ви)</span>':''}<span class="muted">додано ${esc(day(a.created))}${a.updated!==a.created?', пароль змінено '+esc(day(a.updated)):''}</span>${accounts.accounts.length>1?'<button type="button" class="text-button" data-account-remove>Прибрати</button>':''}</div>`).join('');
 $('#password-form').hidden=shared;$('#account-form-title').textContent=shared?'Створити власний обліковий запис':'Додати адміністратора';
 $('#account-current-label').firstChild.textContent=shared?'Спільний пароль, яким ви увійшли':'Ваш поточний пароль';
 $('#admin-status').textContent=accounts.me?`Ви увійшли як ${accounts.me}.`:'Ви увійшли як адміністратор.';
}
let backup=null;
const size=b=>b>=1e9?(b/1e9).toFixed(1)+' ГБ':Math.max(1,Math.round(b/1e6))+' МБ';
function stalledBackup(copy){
 const started=new Date(copy.startedAt).toLocaleString(Locale.locale);
 const saved=copy.last?.ok?copy.last.at:copy.last?.lastSuccess;
 const previous=saved?'Остання успішна резервна копія' + ': ' + new Date(saved).toLocaleString(Locale.locale):'У цій теці ще не було жодної успішної резервної копії.';
 return 'Копіювання не просувається вже 15 хвилин. Перевірте диск або з’єднання з мережею.'+' '+'Початок копіювання'+' '+started+'. '+previous;
}
function originalGaps(last){
 return last?.ok&&Number.isInteger(last.missingOriginals)?'Фото без збереженого оригіналу'+' · '+last.missingOriginals:'';
}
function pendingTransfers(last){
 return last?.ok&&Number.isInteger(last.pendingUploads)?'Файлів для повторного надсилання після відновлення'+' · '+last.pendingUploads:'';
}
function backupFailure(last){
 const failed=new Date(last.at).toLocaleString(Locale.locale);
 const previous=last.lastSuccess? 'Остання успішна резервна копія' + ': ' + new Date(last.lastSuccess).toLocaleString(Locale.locale):'У цій теці ще не було жодної успішної резервної копії.';
 return `Остання резервна копія не вдалася, ${failed}: ${Locale.error(last.error)} ${previous}`;
}
function missingVideos(last){
 const v=last?.videosMissing;
 return !v?'':(v.count?`Відео, яких немає в цій копії: ${v.count}, разом ${size(v.bytes)}. Фото збережено. На диску для копії бракує місця: ${size(v.space)}.`:'')+(v.lost?' '+'Відео, які не вдалося повернути під час відновлення: '+v.lost:'');
}
function drillFailed(b){return b?.drill?.current && b.drill.state==='failed'}
function drillSummary(b){
 const report=b.drill;
 const pending='Відновлення з останньої копії ще не перевіряли.';
 if(!report)return pending;
 const labels={totalPhotos:'Кількість фото',totalEvents:'Кількість подій',stacks:'Кількість серій',answers:'Підтвердження людей',
  administrators:'Адміністратори',birthdays:'Дні народження','visible photos':'Видимі фото','hidden photos':'Приховані фото'};
 const state=report.state==='incomplete'?'Перевірку не завершено. Запустіть її ще раз.':
  report.state==='passed'?'Успішно':report.state==='failed'?'Помилка':'Не перевірено';
 const details=report.checks.map(key=>labels[key]).filter(Boolean).join(', ');
 const last='Остання перевірка відновлення'+' · '+new Date(report.at).toLocaleString(Locale.locale)+' · '+state+(details?' · '+details:'')+(report.state==='incomplete'?'':'.');
 return report.current?last:pending+' '+last;
}
function renderBackup(){
 const f=$('#backup-form'),b=backup,last=b.last,at=last?new Date(last.at).toLocaleString(Locale.locale):'';
 if(document.activeElement!==f.elements.folder)f.elements.folder.value=b.folder;
 $('#backup-run').hidden=!b.folder;$('#backup-run').disabled=b.running;
 let text;
 if(b.stalled)text=stalledBackup(b);
 else if(b.running)text=b.progress&&b.progress.step==='photos'?`Копіюю файли: ${b.progress.done} з ${b.progress.of}`+(b.progress.ofBytes>=1e9?` · ${size(b.progress.bytes)} / ${size(b.progress.ofBytes)}`:''):'Роблю резервну копію…';
 else if(!b.folder)text='Тут ще не вказано папку для резервних копій. Якщо копіями опікується хтось інший, спершу уточніть у цієї людини.';
 else if(!last)text='Резервної копії ще не було. Перша почнеться сама за кілька хвилин.';
 else if(last.ok)text=`Остання резервна копія: ${at}. Файлів у копії: ${last.files} (${size(last.bytes)}), звірено з альбомом. Скопійовано цього разу: ${last.copied}.`;
 else text=backupFailure(last);
 if(b.folder&&!b.running&&last?.ok)text+=' '+drillSummary(b);
 if(b.folder&&!b.running&&last?.videosMissing)text+=' '+missingVideos(last);
 if(!b.running&&drillFailed(b))text+=' '+'Збережіть оригінал альбому. Перевірте резервну копію перед відновленням.';
 if(b.firstVideos&&!b.running)text+=' '+`Наступна резервна копія вперше міститиме відео. Відео: ${b.firstVideos.count}, разом ${size(b.firstVideos.bytes)}. Перевірте, чи є на диску для копії стільки вільного місця. Копіювання може тривати кілька годин.`;
 const recNote=forgetRecoveryNote(b.recovery);
 if(recNote)text+=' '+recNote;
 const s=$('#backup-status');s.textContent=text;s.classList.toggle('backup-failed',!!b.stalled||(!b.running&&!!b.folder&&!!last&&(!last.ok||!!last.videosMissing?.count||!!drillFailed(b))));
 const w=$('#backup-warning'),unknown=b.folder&&b.sameDisk==null;w.hidden=!b.sameDisk&&!unknown;w.textContent=unknown&&b.container?CONTAINER_DISK:unknown?'Збережіть теку резервних копій ще раз, щоб перевірити, на якому вона диску.':b.sameDisk?'Ця тека на тому самому диску, що й альбом. Якщо диск вийде з ладу, пропаде і альбом, і копія. Виберіть теку на іншому диску або на іншому комп’ютері.':'';
 const held=$('#backup-held'),n=last&&!b.running?last.heldRemovals:0;held.hidden=!n;
 if(n)held.querySelector('p').textContent=`Файлів у копії, яких уже немає в альбомі: ${n}. Це більше, ніж зазвичай, тому їх залишено.`;
 const pending=$('#backup-pending');pending.textContent=b.folder&&!b.running?pendingTransfers(last):'';pending.hidden=!pending.textContent;
 const gaps=$('#backup-originals');gaps.textContent=b.folder&&!b.running?originalGaps(last):'';gaps.hidden=!gaps.textContent;
 window.AdminOverview?.drawBackupOtherCopy?.(b);
 clearTimeout(renderBackup.timer);if(b.running&&activeTool==='backup')renderBackup.timer=setTimeout(loadBackup,2000);
}
async function loadBackup(){
 const version=navigation;
 try{
  const next=await api('/api/admin/backup',undefined,tabSignal());
  if(version!==navigation)return;
  backup=next;renderBackup();
 }catch(err){if(isAbortError(err)||version!==navigation)return;$('#backup-status').textContent=err.message}
}
$('#backup-form').onsubmit=async ev=>{
 ev.preventDefault();$('#backup-error').textContent='';
 try{backup=await api('/api/admin/backup',{folder:ev.target.elements.folder.value.trim()});ev.target.elements.folder.blur();toast(backup.folder?'Теку резервної копії збережено':'Резервне копіювання вимкнено');await load()}catch(err){$('#backup-error').textContent=err.message}
};
async function startBackup(removals){$('#backup-error').textContent='';try{backup=await api('/api/admin/backup/run',{removals});renderBackup();loadBackup()}catch(err){$('#backup-error').textContent=err.message}}
$('#backup-run').onclick=()=>startBackup(false);
$('#backup-removals').onclick=async()=>{
 if(await askAdmin('backup','Вилучити файли з резервної копії?','Вилучити файли',
  'Файли, яких більше немає в альбомі, буде вилучено і з резервної копії. Продовжуйте, лише якщо видалили їх навмисно.',{danger:true}))startBackup(true);
};
async function loadAccounts(){
 const version=navigation;
 const next=await api('/api/admin/accounts',undefined,tabSignal());
 if(version!==navigation)return;
 accounts=next;byName=!accounts.shared;renderAccounts();
}
const formError=(f,text)=>{f.querySelector('.account-error').textContent=text};
$('#password-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target,v=n=>f.elements[n].value;formError(f,'');
 if(v('password')!==v('repeat'))return formError(f,'Новий пароль введено по-різному');
 try{await api('/api/admin/accounts/password',{current:v('current'),password:v('password')});f.reset();toast('Пароль змінено');await load()}catch(err){formError(f,err.message)}
};
$('#account-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target,v=n=>f.elements[n].value;formError(f,'');
 if(v('password')!==v('repeat'))return formError(f,'Пароль введено по-різному');
 try{const r=await api('/api/admin/accounts/add',{name:v('name'),password:v('password'),current:v('current')});const name=v('name').trim();f.reset();
  if(r.signedOut){byName=true;$('#admin-login').elements.name.value=name;return showLogin('Обліковий запис створено. Увійдіть під своїм іменем і новим паролем.')}
  toast('Адміністратора додано');await load()}catch(err){formError(f,err.message)}
};
$('#accounts-list').addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-account-remove]');if(!b)return;
 const name=b.closest('.account').dataset.account;
 const result=await askAdmin('accounts',`Прибрати адміністратора «${name}»?`,'Прибрати',
  'Ця людина більше не зможе увійти на сторінку адміністратора. Для підтвердження введіть свій поточний пароль.',
  {danger:true,password:true,submit:current=>api('/api/admin/accounts/remove',{name,current})});
 if(!result)return;
 if(result.signedOut)return showLogin('Ви прибрали свій обліковий запис.');
 toast('Адміністратора прибрано');await load();
});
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

// Decide the next useful step from the server's actual state. The People
// queue is optional. A large recognition backlog never blocks the album.
function carePlan(library, inbox, groups, copy, checked=false){
 const empty=library?.totalPhotos===0;
 const privacy=inbox?.review, waiting=inbox?.held;
 const uploads=waiting ? waiting.copy+waiting.frame+waiting.unsure+(waiting.video||0) : null;
 const review={key:'review',title:'Перевірити приватність фото',description:'Вирішіть, чи варто показувати позначені фото в альбомі.',amount:privacy,action:'Перевірити фото'};
 const heldTask={key:'held',title:'Розібрати імпорт',description:'Перевірте імена, дати, документи, знімки екрана, приватні фото й відео.',amount:uploads,action:'Переглянути фото'};
 const add={key:'upload',title:'Додати перші фото',description:'Почніть із кількох фото за один день чи з однієї подорожі.',action:'Додати фото'};
 const setup={key:'members',title:'Перевірити список родини',description:'Додайте тих, кого хочете знаходити на фото. Потім завантажте кілька знімків.',action:'Перевірити імена'};
 const grouping={key:'series',label:'Почати',title:'Згрупувати схожі фото',description:'Об’єднайте схожі кадри в серії. Ви завжди можете відкрити серію й побачити всі фото.',action:'Як це працює'};
 const questions={key:'series',title:'Переглянути схожі фото',description:'Перевірте сумнівні групи й виберіть головне фото для кожної серії.',action:'Переглянути групи',amount:groups?.open};
 const busy={key:'series',title:'Групування фото',description:'Поки альбом порівнює фото, можна закрити цю сторінку.',action:'Переглянути перебіг',label:'Триває'};
 const people={key:'people',title:'Швидке налаштування',description:'Почніть з імен із фототеки. Для кожної людини можна пройти до п’яти коротких раундів.',action:'Переглянути пропозиції',label:inbox?.peopleReady?'Налаштування завершено':'За бажанням'};
 if(inbox?.peopleChecks)Object.assign(people,{title:'Перевірка облич',description:'Перевіряйте по десять облич за раз. Лише ви можете додати ім’я.',action:'Почати перевірку',amount:inbox.peopleChecks,label:''});
 const covers={key:'covers',title:'Вибрати обкладинки подій',description:'Порівняйте кілька варіантів для кожної події. Ваш вибір допоможе уточнити наступні пропозиції.',label:'По 5 за раз'};
 const discover={key:'discover',title:'Люди',description:'Переглядайте пропозиції, обличчя без імен та відкладені групи.',label:globalThis.VideoPeople?.waits(inbox)||'За бажанням'};
 const backupTask={key:'backup',title:'Зберегти резервну копію',description:'Зберігайте другу копію альбому на окремому диску.',action:'Перевірити копію'};
 if(!copy)backupTask.label='Недоступно';
 else if(copy.stalled){backupTask.label='Копіювання зупинилося';backupTask.description=stalledBackup(copy)}
 else if(copy.running)backupTask.label='Триває';
 else if(!copy.folder)backupTask.label='Налаштувати';
 else if(copy.last && !copy.last.ok){backupTask.label='Не вдалося створити копію';backupTask.description=backupFailure(copy.last)}
 else if(drillFailed(copy)){backupTask.label='Помилка перевірки відновлення';backupTask.description=drillSummary(copy)}
 else if(copy.drill?.current&&copy.drill.state==='incomplete'){backupTask.label='Перевірку не завершено';backupTask.description=drillSummary(copy)}
 else if(copy.last?.videosMissing?.count){backupTask.label='Бракує відео';backupTask.description=missingVideos(copy.last)}
 else if(copy.sameDisk==null&&!copy.container)backupTask.label='Стан невідомий';
 else if(copy.sameDisk)backupTask.label='Той самий диск';
 else if(copy.last?.heldRemovals)backupTask.label='Перевірити файли';
 else if(!copy.last)backupTask.label='Очікування';
 else backupTask.label='Копію збережено';
 backupTask.done=!!copy?.folder&&!!copy.last?.ok&&(copy.sameDisk===false||(copy.sameDisk==null&&!!copy.container))&&!copy.running&&!copy.last.heldRemovals&&!copy.last.videosMissing?.count&&!drillFailed(copy)&&!(copy.drill?.current&&copy.drill.state==='incomplete');
 const stack=groups?.progress?.busy?busy:groups?.compact?questions:grouping;
 if(groups?.compact){
  const n=groups.compact.rounds||0;
  const due=groups.compact.newAnswers>=10;
  questions.amount=n>=3?0:Math.min(groups.open,Math.max(0,10-(groups.compact.newAnswers||0)));
  if(due&&n<3)questions.label='Перевірити ще раз';
  if(n>=3)questions.label='Налаштування завершено';
  questions.description=due?'Раунд завершено. Запустіть групування ще раз, щоб врахувати ваші відповіді.':'Перевірте сумнівні групи за три короткі раунди. Альбом врахує ваш вибір під час наступної перевірки.';
 }
 if(!groups?.available)stack.label='Недоступно';
 const rows=[];
 if(empty){if(checked){setup.done=true;setup.label='Перевірено'}rows.push(setup,add)}
 if(!empty && inbox?.people!=null)rows.push(people);
 if(uploads||!empty||!inbox)rows.push(heldTask);
 if(privacy||!inbox)rows.push(review);
 const trips={key:'homes',title:'Фото для розгляду',description:'Виберіть, куди додати фото, які можуть належати до подорожі.',action:'Перевірити фото з подорожей',amount:inbox?.tripQuestions};
 if(inbox?.tripQuestions)rows.push(trips);
 if(!empty && groups?.available!==false)rows.push(stack);
 if(!empty)rows.push(covers);
 if(!empty&&inbox?.people!=null)rows.push(discover);
 rows.push(backupTask);
 const viewAlbum={key:'album',title:'Час переглянути альбом',description:'Нових фото й перевірок приватності немає. До впорядкування можна повернутися будь-коли.',action:'Відкрити альбом'};
 const missing={key:'refresh',title:'Не всі дані доступні',description:'Перевірте з’єднання з альбомом і спробуйте ще раз.',action:'Спробувати ще раз'};
 let next=viewAlbum;
 if(library&&!empty&&inbox?.people>0&&inbox.peopleReady===false)next=people;
 else if(uploads>0)next=heldTask;
 else if(privacy>0)next=review;
 else if(inbox?.tripQuestions>0)next=trips;
 else if(!inbox||!library||inbox.tripQuestionsUnavailable)next=missing;
 else if(empty)next=checked?add:setup;
 else if(inbox.people>0&&inbox.peopleReady!==true)next=people;
 else if(groups?.available && (stack!==questions||questions.amount>0||questions.label==='Перевірити ще раз'))next=stack;
 else if(!groups||!copy)next=missing;
 else if(copy.stalled||(!backupTask.done&&!copy.running))next=backupTask;
 return {next,rows,empty};
}
function careLink(key){
 if(key==='album')return $('.brand').getAttribute('href');
 if(key==='upload')return $('.care-add').getAttribute('href');
 if(key==='refresh')return '#admin-overview';
 return tools.get(key).getAttribute('href');
}
let countRequest=0;
function resetPhotoCounts(){
 countRequest++;
 $('#photo-counts').open=false;
 $('#photo-count-status').textContent='';
 $('#photo-count-list').hidden=true;
 $('#photo-count-list').textContent='';
}
function countBreakdown(c){
 return [
  ['Опубліковані завантаження',c.published],
  ['Видалені назавжди',-c.purged],
  ['Приховані в альбомі',-c.hidden],
  ['Лише у видалених подіях',-c.removed],
  ['Без події',-c.unlinked],
  ['Інші видимі фото',c.other],
  ['Унікальні видимі фото',c.distinct],
  ['Додаткові появи в подіях',c.repeated],
  ['Усього в альбомі',c.totalPhotos]
 ];
}
$('#photo-counts').addEventListener('toggle',async()=>{
 const panel=$('#photo-counts'),list=$('#photo-count-list'),status=$('#photo-count-status');
 if(!panel.open)return resetPhotoCounts();
 const request=++countRequest;
 status.textContent='Підраховуємо фото…';
 try{
  const c=await api('/api/admin/photo-counts');
  if(request!==countRequest||!panel.open)return;
  list.replaceChildren();
  for(const [label,value] of countBreakdown(c)){
   const key=document.createElement('dt'),amount=document.createElement('dd');
   key.textContent=label;amount.textContent=(value||0).toLocaleString(Locale.locale);
   list.append(key,amount);
  }
  list.hidden=false;
  status.textContent=[c.unlinked?'Деякі опубліковані фото не мають події. Перевірте альбом, перш ніж вносити зміни.':'',AdminCounts.videos(summaryLibrary)?'У цьому списку відео враховано як фото.':''].filter(Boolean).join(' ');
 }catch(e){
  if(request===countRequest&&panel.open)status.textContent='Не вдалося підрахувати фото. Закрийте й відкрийте знову.';
 }
});
let summaryLibrary=null,summaryPrivacy=null,summaryData=null;
function showAlbumTotals(library){
 summaryLibrary=library;
 if(summaryData)drawTrainingSummary(summaryData);
 // Refreshes while work is running must not close a breakdown being read.
 if($('#photo-counts').open&&$('#photo-counts').dataset?.total!==String(library?.totalPhotos))resetPhotoCounts();
 if($('#photo-counts').dataset)$('#photo-counts').dataset.total=String(library?.totalPhotos);
 const n=value=>value.toLocaleString(Locale.locale);
 $('#care-totals').textContent=library ? AdminCounts.total(library)+' · '+eventWord(library.totalEvents).replace(String(library.totalEvents),n(library.totalEvents)) : 'Дані про кількість фото недоступні';
}
function drawOverview(library,inbox,groups,copy){
 summaryPrivacy=inbox?.review??null;
 if(!indexReadyForReview && inbox)inbox={...inbox,people:null,peopleChecks:0};
 const {next,rows,empty}=carePlan(library,inbox,groups,copy,familyChecked||!!window.AlbumSettings?.members?.length);
 if(typeof ShortHome!=='undefined')ShortHome.offer(inbox);
 const n=value=>value.toLocaleString(Locale.locale);
 showAlbumTotals(library);
 $('#care-kicker').textContent=next.key==='album'?'Усе готово':empty?'Перші кроки':'Наступний крок';
 $('#care-action').textContent=next.title;
 $('#care-explain').textContent=next.key==='held'?'Ці фото й відео ще не видно в альбомі. Додайте ті, які хочете показати всім, або відкладіть їх.':next.key==='review'?'Деякі фото можуть бути особистими. Перевірте, які з них бачить родина.':next.description;
 if(next.amount>0)$('#care-kicker').textContent+=' · '+n(next.amount);
 if(next.label==='За бажанням')$('#care-kicker').textContent=next.label;
 const go=$('#care-go');go.href=careLink(next.key);go.querySelector('span').textContent=next.action;
 go.onclick=next.key==='refresh'?ev=>{ev.preventDefault();openTool(true)}:null;
 tools.get('people').hidden=!indexReadyForReview;
 const list=$('#care-tasks');
 list.replaceChildren();
 for(const task of rows){
  if(task===next)continue;
  if(empty&&task.key==='backup'&&window.AdminOverview)continue;
  const row=document.createElement('a');
  row.className='care-task';
  row.href=careLink(task.key);
  const sec=tools.get(task.key);
  const icon=task.key==='upload'?$('#care-upload-icon').content.firstElementChild:(sec?.querySelector('svg')||$(`#care-tools a[data-area="${sec?.closest?.('[data-topics]')?.dataset.topics}"] svg`));
  const done=task.done||(task.amount===0&&task.label!=='Перевірити ще раз');
  let label=task.label;
  if(task.amount>0)label=task.key==='series'?'Групи · '+n(task.amount):task.key==='held'?'Очікування · '+n(task.amount):photoWord(task.amount).replace(String(task.amount),n(task.amount));
  else if(done&&!label)label=task.key==='series'?'Немає груп для перевірки':'Готово';
  else if('amount' in task&&task.amount==null)label='Недоступно';
  const urgent=task.amount>0||task===next||task.key==='backup'&&(copy?.stalled||copy?.last?.ok===false);
  row.classList.toggle('done',!!done);
  row.classList.toggle('attention',!!urgent);
  row.innerHTML='<span class="care-symbol"></span><span class="care-description"><strong></strong><small></small></span><span class="care-count"></span><span class="care-chevron" aria-hidden="true"></span>';
  if(icon)row.firstElementChild.append(icon.cloneNode(true));
  row.querySelector('strong').textContent=task.title;
  row.querySelector('small').textContent=task.description;
  row.querySelector('.care-count').textContent=label||'Відкрити';
  list.append(row);
 }
}
const READY_ORDER=['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy'];
const READY_KNOWN=new Set([...READY_ORDER,'callers','archive','faces','videos']);
const CONTAINER_DISK='У Docker альбом не бачить, на якому диску ця тека. Переконайтеся, що це не диск альбому.';
const READY_STATES=new Set(['done','needs','off','unknown']);
function normalizeReady(payload){
 if(!payload||typeof payload!=='object'||!Array.isArray(payload.points))return null;
 const byId=new Map();
 for(const raw of payload.points){
  if(!raw||typeof raw!=='object'||typeof raw.id!=='string'||!READY_KNOWN.has(raw.id))continue;
  const state=typeof raw.state==='string'&&READY_STATES.has(raw.state)?raw.state:'unknown';
  const item={id:raw.id,state};
  if((raw.id==='waiting'||raw.id==='originals'||raw.id==='archive')&&Number.isInteger(raw.count)&&raw.count>=0)item.count=raw.count;
  if(raw.id==='archive'&&raw.waiting===true)item.waiting=true;
  if(raw.id==='space')Object.assign(item,window.AdminSpace?.facts(raw));
  if(raw.id==='backupDisk'&&raw.container===true)item.container=true;
  if(raw.id==='backupDisk'&&Number.isInteger(raw.missingVideos)&&Number.isFinite(raw.missingSpace))Object.assign(item,{missingVideos:raw.missingVideos,missingSpace:raw.missingSpace});
  if(raw.id==='secure'&&state==='needs'&&typeof raw.expires==='string'&&Number.isFinite(Date.parse(raw.expires)))item.expires=raw.expires;
  if(raw.id==='videos')Object.assign(item,VideoReady.facts(raw));
  if(raw.id==='restoreCheck'&&typeof raw.at==='string'&&raw.at.trim())item.at=raw.at.trim();
  byId.set(raw.id,item);
 }
 const list=READY_ORDER.map(id=>byId.get(id)||{id,state:'unknown'});
 // Sent only by an album in Docker behind a published port.
 if(byId.has('callers'))list.splice(READY_ORDER.indexOf('secure')+1,0,byId.get('callers'));
 // Sent only when pictures of the first archive could not be read.
 if(byId.has('archive'))list.splice(list.findIndex(p=>p.id==='originals')+1,0,byId.get('archive'));
 for(const id of ['faces','videos'])if(byId.has(id))list.push(byId.get(id));
 return list;
}
function readyInfo(point){
 const n=value=>value.toLocaleString(Locale.locale);
 const fmtDate=iso=>{const ms=Date.parse(iso);return Number.isNaN(ms)?iso:new Date(ms).toLocaleString(Locale.locale,{dateStyle:'medium',timeStyle:'short'})};
 const entries={
  signIn:{title:'Вхід адміністратора',href:'#admin-accounts',action:'Відкрити «Адміністратори»',done:'Захищено паролем адміністратора.',needs:'Встановіть пароль адміністратора.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  secure:{title:'Захищене з’єднання',href:'/https-guide.txt',external:true,action:'Відкрити інструкцію HTTPS',done:'Використовується зашифроване з’єднання HTTPS.',needs:point.expires?`Оновіть сертифікат HTTPS до ${fmtDate(point.expires)}. Після оновлення перезапустіть альбом.`:'Відкрийте альбом через HTTPS, щоб паролі залишалися приватними.',off:'На цьому з’єднанні HTTPS не використовується.',unknown:'Зараз не вдалося перевірити.'},
  callers:{title:'Лише пристрої з дому',done:'Зараз не вдалося перевірити.',needs:'Зараз не вдалося перевірити.',off:'Вимкнено',unknown:'У Docker альбом не може бути певен, що пристрій справді вдома. Ніколи не відкривайте його порт на роутері.'},
  space:{title:'Вільне місце на диску',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Достатньо вільного місця для фото й резервних копій.',needs:'На диску закінчується вільне місце.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.',...(point.id==='space'&&window.AdminSpace?.words(point))},
  backupDisk:{title:'Резервна копія на іншому диску',href:'#admin-backup',action:'Відкрити «Резервна копія»',offHref:'#admin-backup',offAction:'Відкрити «Резервна копія»',done:'Резервні копії зберігаються на окремому диску.',needs:point.missingVideos?`Відео, які не вміщаються на диск для копії: ${n(point.missingVideos)}. Бракує місця: ${size(point.missingSpace)}. Виберіть більший диск.`:'Виберіть теку резервних копій на іншому диску.',off:'Резервне копіювання вимкнено.',unknown:point.container?CONTAINER_DISK:'Зараз не вдалося перевірити.'},
  restoreCheck:{title:'Остання перевірка відновлення',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:point.at?`Остання перевірка: ${fmtDate(point.at)}`:'Остання резервна копія пройшла перевірку відновлення.',needs:point.at?`Потрібна перевірка. Остання перевірка: ${fmtDate(point.at)}`:'Запустіть перевірку відновлення останньої резервної копії.',off:'Ще немає резервної копії для перевірки.',unknown:'Зараз не вдалося перевірити.'},
  waiting:{title:'Файли ще очікують',href:'#admin-held',action:'Відкрити «Розібрати імпорт»',done:'Немає завантажених файлів, що очікують завершення.',needs:typeof point.count==='number'?`Файлів ще не збережено в альбомі: ${n(point.count)}`:'Деякі завантажені файли ще не завершили обробку.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  originals:{title:'Відсутні оригінали',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Кожне додане фото має збережений оригінал.',needs:typeof point.count==='number'?`Доданих фото без збереженого оригіналу: ${n(point.count)}`:'У деяких доданих фото відсутній файл оригіналу.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  archive:{title:'Архівні фото, які не вдалося прочитати',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Кожне архівне фото можна порівняти з новими.',needs:point.waiting?`Нові фото чекають. Архівних фото, які не вдається прочитати: ${n(point.count||0)}. Можливо, папки з фото немає: під’єднайте її диск або відновіть папку. Альбом перевіряє знову щохвилини.`:typeof point.count==='number'?`Пропущено фото: ${n(point.count)}. Альбом не впізнає їхніх нових копій. Відновіть файли цих фото з резервної копії та перезапустіть альбом.`:'Деякі архівні фото не вдалося прочитати, тому альбом не впізнає їхніх нових копій.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  documents:{title:'Перевірка документів і знімків екрана',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Перевіряє нові завантаження на документи й знімки екрана.',needs:'Недоступно. Перевірте, що Tesseract з англійською мовою працює на цьому комп’ютері, і перезапустіть альбом.',off:'Не встановлено. Встановіть Tesseract з англійською мовою й перезапустіть альбом.',unknown:'Ще не перевірено. Перевіряйте завантаження на документи самостійно, доки не перевірите роботу.'},
  privacy:{title:'Перевірка приватного вмісту',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Перевіряє нові завантаження на приватний вміст.',needs:'Недоступно. Запустіть setup_readers.py, щоб відновити зчитувач приватного вмісту, і перезапустіть альбом.',off:'Не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',unknown:'Ще не перевірено. Запустіть setup_readers.py або перевіряйте завантаження самостійно, доки не перевірите роботу.'},
  faces:{title:'Розпізнавання облич',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Локально розпізнає обличчя й пропонує рідних.',needs:'Недоступно. Запустіть setup_readers.py, щоб відновити зчитувач облич, і перезапустіть альбом.',off:'Не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',unknown:'Ще не перевірено. Перевірте налаштування зчитувача облич і перезапустіть альбом.'}
 };
 return point.id==='videos'?VideoReady.words(point):entries[point.id];
}
function drawReady(payload){
 const section=$('#care-ready'),list=$('#care-ready-list');
 if(!section||!list)return;
 const points=normalizeReady(payload);
 list.replaceChildren();
 if(!points){section.hidden=true;return}
 const badges={done:'Готово',needs:'Потрібна дія',off:'Вимкнено',unknown:'Невідомо'};
 for(const point of points){
  const info=readyInfo(point);
  const li=document.createElement('li');
  li.className='ready-item ready-'+point.state;
  li.dataset.readyId=point.id;
  li.dataset.readyState=point.state;
  const text=document.createElement('div');
  text.className='ready-text';
  const title=document.createElement('strong');
  title.textContent=info.title;
  const detail=document.createElement('small');
  detail.textContent=info[point.state];
  text.append(title,detail);
  const meta=document.createElement('div');
  meta.className='ready-meta';
  const badge=document.createElement('span');
  badge.className='ready-badge';
  badge.textContent=badges[point.state];
  meta.append(badge);
  const off=point.state==='off'&&info.offHref;
  if(off||point.state==='needs'&&info.href){
   const link=document.createElement('a');
   link.className='ready-link';
   link.href=off||info.href;
   link.textContent=off?info.offAction:info.action;
   if((off&&!off.startsWith('#'))||info.external){link.target='_blank';link.rel='noopener noreferrer'}
   meta.append(link);
  }
  li.append(text,meta);
  list.append(li);
 }
 section.hidden=false;
}
let overviewScanTimer,overviewScanRequest=0;
async function overviewScans(version){
 const box=$('#care-scans');
 if(!box)return;
 clearTimeout(overviewScanTimer);
 const request=++overviewScanRequest;
 const states=await Promise.all(['people','pets'].map(async kind=>{
  try{return (await api(resultPath+'?kind='+kind,undefined,tabSignal())).scan}catch{return null}
 }));
 if(version!==navigation||activeTool!=='people'||request!==overviewScanRequest)return;
 box.innerHTML=states.map((s,i)=>s&&['running','queued','paused','failed'].includes(s.state)?
  `<a href="${i?'#admin-pets':'?people=results'}">${i?'Тварини':'Люди'} · ${scanSummary(s)}</a>`:'').join('');
 box.hidden=!box.innerHTML;
 if(states.some(s=>['queued','running'].includes(s?.state)))overviewScanTimer=setTimeout(()=>overviewScans(version),5000);
}
async function overview(version){
 OwnAdds.news(version);TellUs.load(version);window.AdminGrownUp?.load?.(version);
 const signal=tabSignal();
 if(window.AdminOverview)return AdminOverview.load(version,{
  signal,current:()=>version===navigation,
  drawEmpty:(l,i,g,c)=>drawOverview(l,i,g,c),
  onLibrary:l=>showAlbumTotals(l),
  onInbox:i=>{summaryPrivacy=i?.review??null;if(typeof ShortHome!=='undefined'&&i)ShortHome.offer(i)},
  onDone:(l,i,g,c)=>{if(c?.running)refreshTimer=setTimeout(()=>overview(version),5000)}
 });
 const optional=async path=>{try{return await api(path,undefined,signal)}catch{return null}};
 const [album,inbox,groups,copy,ready]=await Promise.all([optional('/api/library'),optional('/api/admin/inbox'),optional(albumSeriesPath),optional('/api/admin/backup'),optional('/api/admin/ready')]);
 if(version!==navigation)return;
 const library=Number.isInteger(album?.totalPhotos)&&Number.isInteger(album?.totalEvents)?album:null;
 drawOverview(library,[inbox?.review,inbox?.held?.copy,inbox?.held?.frame,inbox?.held?.unsure].every(Number.isInteger)?inbox:null,groups?.available===false||(groups?.available===true&&Number.isInteger(groups.open))?groups:null,typeof copy?.running==='boolean'?copy:null);
 drawReady(ready);
}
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
// The audio picker and the list live only in the signed-in music panel.
function trackTime(seconds){
 const t=Math.round(seconds);
 return Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
}
function resetMusic(){
 $('#music-list').querySelectorAll('audio').forEach(audio=>audio.pause());
 $('#music-list').replaceChildren();
 $('#music-add').reset();
 $('#music-status').textContent='';
}
function trackRow(t){
 return `<article class="track-panel" data-track="${esc(t.id)}">
  <div class="track-info">
   <div><h3>${esc(t.title)}</h3><span class="muted">${esc(t.artist)}${t.artist?' · ':''}${trackTime(t.seconds)} · ${esc(t.format.toUpperCase())}</span></div>
   <audio controls preload="none" aria-label="${esc(t.title)}" src="/api/admin/music/${encodeURIComponent(t.id)}/audio"></audio>
   <div><button class="text-button" data-rename>Редагувати</button><button class="text-button" data-remove>Видалити композицію</button></div>
  </div>
  <form class="track-fields" hidden>
   <label>Назва композиції<input name="title" type="text" maxlength="120" value="${esc(t.title)}" required></label>
   <label>Виконавець (необов’язково)<input name="artist" type="text" maxlength="120" value="${esc(t.artist)}"></label>
   <button class="primary">Зберегти зміни</button>
   <button type="button" class="text-button" data-cancel>Скасувати</button>
  </form>
  <p class="track-error" role="alert" hidden></p>
 </article>`;
}
async function loadMusic(version){
 const {tracks}=await api('/api/admin/music',undefined,tabSignal());
 if(navigation!==version)return;
 $('#music-list').innerHTML=tracks.map(trackRow).join('')||'<p class="muted">Композицій ще немає. Додайте музику для добірок у формі вище.</p>';
}
function trackLabels(form){
 return {title:form.elements.title.value.trim(),artist:form.elements.artist.value.trim()};
}
async function musicWrite(path,body,notice,row){
 const version=navigation,scope=row||$('#music-add'),note=row?row.querySelector('.track-error'):$('#music-status');
 if(scope.getAttribute('aria-busy')==='true')return;
 scope.setAttribute('aria-busy','true');
 scope.querySelectorAll('button,input').forEach(el=>el.disabled=true);
 note.hidden=false;note.textContent=row?'':'Перевіряємо аудіо…';
 try{
  const result=await api('/api/admin/music'+path,body);
  if(version!==navigation)return;
  if(row){
   row.querySelector('audio').pause();
   if(result.track)row.outerHTML=trackRow(result.track);
   else row.remove();
  }else{
   scope.reset();
   $('#music-list > p')?.remove();
   $('#music-list').insertAdjacentHTML('afterbegin',trackRow(result.track));
  }
  if(!$('#music-list').children.length)$('#music-list').innerHTML='<p class="muted">Композицій ще немає. Додайте музику для добірок у формі вище.</p>';
  $('#music-status').textContent=notice;
  toast(notice);
 }catch(e){
  if(version===navigation)note.textContent=e.message;
 }finally{
  scope.removeAttribute('aria-busy');
  scope.querySelectorAll('button,input').forEach(el=>el.disabled=false);
 }
}
// Most music files are already named after the track: offer that name, without the extension, as the title.
function trackTitleFromFile(name){return String(name||'').replace(/\.[A-Za-z0-9]{1,5}$/,'').replace(/[_]+/g,' ').replace(/\s+/g,' ').trim().slice(0,120)}
$('#music-file').addEventListener('change',event=>{
 const title=$('#music-add').elements.title,file=event.currentTarget.files[0];
 if(file&&(!title.value.trim()||title.dataset.fromFile===title.value)){title.value=trackTitleFromFile(file.name);title.dataset.fromFile=title.value}
});
$('#music-add').onsubmit=event=>{
 event.preventDefault();
 const form=event.currentTarget,file=$('#music-file').files[0];
 if(!file||!file.size||file.size>50*1024*1024){$('#music-status').textContent='Виберіть аудіофайл до 50 МБ';return}
 const data=new FormData();
 data.append('file',file,'audio');
 for(const [key,value] of Object.entries(trackLabels(form)))data.append(key,value);
 musicWrite('',data,'Композицію додано');
};
$('#music-list').addEventListener('play',event=>{
 for(const audio of $('#music-list').querySelectorAll('audio'))if(audio!==event.target)audio.pause();
},true);
$('#music-list').addEventListener('error',event=>{
 const note=event.target.closest('[data-track]')?.querySelector('.track-error');
 if(note){note.hidden=false;note.textContent='Не вдалося відтворити аудіо. Спробуйте інший формат.'}
},true);
$('#music-list').onsubmit=event=>{
 event.preventDefault();
 const row=event.target.closest('[data-track]');
 musicWrite('/'+row.dataset.track,trackLabels(event.target),'Композицію збережено',row);
};
$('#music-list').onclick=async event=>{
 const button=event.target.closest('button'),row=button?.closest('[data-track]');
 if(!row)return;
 const form=row.querySelector('form');
 if(button.hasAttribute('data-rename')){form.hidden=false;form.elements.title.focus()}
 if(button.hasAttribute('data-cancel')){form.reset();form.hidden=true;row.querySelector('[data-rename]').focus()}
 if(button.hasAttribute('data-remove')&&await askAdmin('music','Видалити композицію?','Видалити композицію',
  row.querySelector('h3').textContent+' · '+'Композиція зникне з чернеток добірок. Скасувати цю дію неможливо.',{danger:true})){
  if(row.isConnected)musicWrite('/'+row.dataset.track+'/delete',{},'Композицію видалено',row);
 }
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

