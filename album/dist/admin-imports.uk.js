'use strict';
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
