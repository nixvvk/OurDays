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
 $('#admin-status').textContent=message||'Sign in to organize photos and manage your family album.';
 login.elements[byName&&!login.elements.name.value?'name':'password'].focus();
}
function activityLink(action){
 const target={'highlight-unpublish':'highlights','highlight-undo':'highlights','highlight-approve':'highlights',
  'homes-place':'homes','trip-later':'homes','homes-edit':'homes','dates-apply':'dates',
  'event-cover':'covers','stack-auto':'stacks','stack-cover':'stacks','series-different':'series',
  'person-confirm':'people','person-reject':'people','person-later':'people','held-add':'held','held-many':'held',
  'backup-run':'backup','backup-folder':'backup',settings:'settings',members:'members','members-main-name':'members'}[action];
 if(typeof target!=='string'||!tools.has(target)||tools.get(target).hidden)return '';
 return ' <a class="log-link" href="'+(target==='people'?'?people=1':'#admin-'+target)+'">Open tool</a>';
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
 $('#admin-summary').textContent=data.total?`Hidden now: ${hiddenWords([...events.values()])}. Events with hidden photos or videos: ${events.size}.`:'There are no hidden photos or videos.';
 $('#admin-pending').hidden=!data.albumDeletionsPending;
 $('#admin-pending').innerHTML=`Hidden for good from the original archive: ${photoWord(data.albumDeletionsPending)}. They are not in the album and cannot be returned, but their files are still on the server: deleting archive files is not set up yet. <a href="/api/admin/album-deletions" download>List of these photo IDs</a>`;
 const {counts,shown}=hiddenView(data.years,hiddenReason);
 $('#hidden-filters').innerHTML=['all',...Object.keys(reasonNames)].filter(key=>counts.has(key)||key===hiddenReason).map(key=>`<button type="button" aria-pressed="${hiddenReason===key}" data-reason="${key}">${esc(key==='all'?'All':reasonNames[key])} <b>${counts.get(key)||0}</b></button>`).join('');
 $('#hidden-options').hidden=!data.total;
 if(!shown.length&&data.total)$('#admin-summary').textContent='No photos match this reason.';
 const listed=new Set(shown.flatMap(y=>y.events.flatMap(e=>e.photos.map(p=>p.id))));for(const id of [...picked])if(!listed.has(id))picked.delete(id);
 // Keep the years the admin has open, and the place on the page, across the reload that follows every action.
 const seen=$('#admin-years').children.length>0,open=new Set([...document.querySelectorAll('.admin-year[open]')].map(d=>d.dataset.year)),top=scrollY;
 $('#admin-years').innerHTML=shown.map((y,i)=>`<details class="admin-year" data-year="${esc(y.year)}" ${(seen?open.has(String(y.year)):i===0)?'open':''}><summary>${esc(y.year)}<small>${hiddenWords(y.events)} · ${eventWord(y.events.length)}</small></summary>${y.events.map(e=>`<section class="admin-event" data-event="${esc(e.id)}"><div class="admin-event-head"><h3>${esc(Locale.content(e.title)||'Untitled')}</h3>${e.photos.length>1?`<button type="button" class="text-button" data-pick-event>Select all photos</button>${hiddenReason==='all'?`<button type="button" class="admin-restore" data-act="restore-event">Return all (${e.photos.length})</button>`:''}`:''}</div><p>${esc(fmt(e.start))}${e.end&&e.end!==e.start?' — '+esc(fmt(e.end)):''}${e.place?' · '+esc(Locale.content(e.place)):''}${e.deleted?' · the whole event was removed':''}</p><div class="admin-grid">${e.photos.map(p=>hiddenCard(e,p)).join('')}</div></section>`).join('')}</details>`).join('');
 if(seen)scrollTo(0,top);
 showPicked();
 }else if(activeTool==='removed'){
 const removed=data.removedEvents||[];$('#admin-removed').hidden=!removed.length;
 $('#admin-removed-list').innerHTML=removed.map(e=>`<section class="admin-event" data-removed="${esc(e.id)}"><div class="admin-event-head"><h3>${esc(Locale.content(e.title)||'Untitled')}</h3><button type="button" class="admin-restore" data-restore-removed>Restore event</button></div><p>${esc(removedDetail(e))}</p></section>`).join('');
 }else if(activeTool==='history'){
 $('#admin-log').innerHTML=(data?.log||[]).map(l=>`<tr data-entry><td>${esc(new Date(l.at).toLocaleString(Locale.locale))}</td><td>${esc(l.admin||'')}</td><td>${esc(actionName(l))}${activityLink(l.action)}</td><td>${esc(Locale.content(l.eventTitle||events.get(l.event)?.title||l.event))}</td><td>${esc(l.action==='scene-auto'?'Photos stacked · '+l.photo:l.action==='members'?l.photo.replace(/added: /g,logWords[0]).replace(/removed: /g,logWords[1]).replace(/changed: /g,logWords[2]).replace('order',logWords[3]):l.action==='settings'?l.photo.split(', ').map(k=>settingNames[k]||k).join(', '):l.photo)}</td></tr>`).join('')||'<tr><td colspan="5">No records yet.</td></tr>';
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
 if(sender&&sender.removed)return 'Sent by a removed member';
 if(sender&&sender.name){
  const name=String(sender.name[Locale.lang]||sender.name.en||sender.name.uk||(sender.id?Locale.member(sender.id):'')).trim();
  if(name)return `Sent by ${name}`;
 }
 return 'Sender not recorded';
}
const IMPORTS_PAGE_SIZE=20;
let importsData=null,importsShown=IMPORTS_PAGE_SIZE,importsMoreBusy=false,importPoll,importSession=0;
const FAILURE_MODULES={
 documents:'Document check',
 privacy:'Privacy check',
 nudity:'Privacy check',
 faces:'Face index',
 series:'Similar photo grouping',
 covers:'Event covers',
 import_dispatch:'Import placement'
};
const FAILURE_REASONS={
 timeout:'Helper timed out',
 lease_expired:'Background task stalled before finishing',
 database_locked:'Album database was busy',
 database_error:'Album database error',
 missing_file:'Photo file missing on disk',
 permission_denied:'File access permission denied',
 storage_io:'Disk read or write error',
 worker_unavailable:'Local check helper unavailable',
 worker_failed:'Local check helper stopped unexpectedly',
 memory_limit:'Ran out of memory during check',
 invalid_data:'Unreadable or damaged photo data',
 input_conflict:'Photos changed while check was running',
 member_changed:'Family member changed before placement',
 trip_conflict:'Trip or event changed before placement',
 unexpected_error:'Unexpected background check error',
 unknown:'Background check failed for an unknown reason'
};
let processingFailures=[];
function normalizeFailures(list){
 return Array.isArray(list)?list.filter(f=>f&&typeof f==='object'):[];
}
function formatFailureEntry(f){
 const mod=typeof f.module==='string'&&f.module.trim()?(FAILURE_MODULES[f.module]||f.module.trim()):'Background check';
 const known=typeof f.code==='string'?FAILURE_REASONS[f.code]:'';
 const extra=!known&&typeof f.errorType==='string'&&f.errorType.trim()?` (${f.errorType.trim()})`:'';
 const reason=(known||FAILURE_REASONS.unknown)+extra;
 const meta=[];
 const total=Number(f.total),cursor=Number(f.cursor),attempts=Number(f.attempts);
 if(Number.isFinite(total)&&total>0)meta.push(`${Number.isFinite(cursor)&&cursor>=0?Math.min(cursor,total):0} / ${total}`);
 if(Number.isFinite(attempts)&&attempts>0)meta.push('Attempts: '+attempts);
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
 const heading={receiving:'Receiving an import',processing:'Checking imported files',complete:'File checks complete',attention:'Import needs attention'}[run.state];
 if(!heading)return '';
 const counts=run.state==='complete'||run.state==='attention';
 const detail=counts?
  `Added ${Number(run.added)} · Already here ${Number(run.alreadyInAlbum)} · Awaiting review ${Number(run.waiting)} · Failed ${Number(run.failed)}`:
  `Files checked ${Number(run.checked)} / ${Number(run.total)}`;
 const eta=run.state==='processing'&&Number(run.secondsRemaining)>0?
  ` · Estimated checks remaining (min) ${Math.max(1,Math.ceil(run.secondsRemaining/60))}`:'';
 const warning=run.state==='attention'?` · Unfinished ${Number(run.blocked)}`:'';
 const reasons=run.state==='attention'&&Array.isArray(run.failureCodes)&&run.failureCodes.length?
  ' · '+run.failureCodes.map(c=>FAILURE_REASONS[c]||FAILURE_REASONS.unknown).join(', '):'';
 const dispatchId=run.state==='attention'&&typeof run.dispatchId==='string'&&/^[a-f0-9]{24}$/.test(run.dispatchId)?run.dispatchId:'';
 const dispatchTicket=dispatchId&&typeof run.dispatchTicket==='string'&&/^[a-f0-9]{24}$/.test(run.dispatchTicket)?run.dispatchTicket:'';
 const blockedCount=Math.max(0,Number(run.blocked)||0);
 const dismissHtml=dispatchTicket&&blockedCount?
  `<button type="button" class="admin-delete" data-dispatch-dismiss="${esc(dispatchId)}" data-dispatch-ticket="${esc(dispatchTicket)}" data-dispatch-count="${blockedCount}">Dismiss blocked import</button>`:'';
 const actionsHtml=dispatchId?
  `<div class="import-actions"><button type="button" class="text-button" data-dispatch-retry="${esc(dispatchId)}">Retry placement</button>${dismissHtml}</div>`:'';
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
 if(p.state==='attention')return 'Processing needs attention';
 if(p.state==='complete')return 'Album processing complete';
 if(p.receiving)return 'Receiving photos and videos';
 if(p.checking||p.placing)return 'Checking and adding photos and videos';
 return 'Organizing the album';
}
function processingNote(p){
 if(p.state==='attention')return 'Check failed jobs in Training or open Activity log.';
 if(p.state==='complete')return p.waitingReview===0?'Nothing is waiting in Sort imports.':'Photos and videos waiting for a decision stay private. You can review them now.';
 if(p.receiving)return 'Waiting for the sender to finish. Resume any interrupted import.';
 if(p.checking||p.placing)return `Files to check ${Number(p.checking)} · Batches to place ${Number(p.placing)}`;
 return p.secondsRemaining>0?
  `Estimated time left (min) ${Math.max(1,Math.ceil(p.secondsRemaining/60))}`:
  'Estimating time as each stage runs…';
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
 const labels={video:'Preparing and checking videos',documents:'Checking for documents and screenshots',nudity:'Checking photo privacy',privacy:'Checking photo privacy',faces:'Checking for faces',series:'Comparing similar photos',covers:'Checking photos for event covers'};
 const stageHtml=(p.state==='complete'?[]:stageList).map(s=>{
  const label=labels[s.module];
  if(!label||!(s.total>0)||(!s.failed&&s.done>=s.total))return '';
  return `<label class="processing-row"><span>${esc(label)}${s.failed?' · Check failed':''}</span><progress max="${Number(s.total)}" value="${Number(s.done)}"></progress><span>${Number(s.done)} / ${Number(s.total)}</span></label>`;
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
 button.textContent=denied?'Notifications blocked in this browser':notifyProcessing?'Cancel notification':'Notify me when done · keep this tab open';
 button.onclick=async()=>{
  if(notifyProcessing){notifyProcessing=false;button.textContent='Notify me when done · keep this tab open';return}
  const session=importSession;
  try{
   const permission=await Notification.requestPermission();
   if(session!==importSession||lastProcessing!=='processing')return;
   if(permission==='granted'){notifyProcessing=true;button.textContent='Cancel notification';return}
  }catch{}
  toast('Notifications unavailable. Check this tab for progress.');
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
  if(note)note.textContent=maintenance?'Album temporarily unavailable. Checking again shortly…':'Progress unavailable. Checking again…';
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
  return `<div class="held-group import-row" data-import-batch="${esc(imp.batch)}"><p><strong>${esc(who)}</strong><small>${when?esc(when)+' · ':''}${AdminOverview.importResult(imp)}</small></p><div class="import-actions">${imp.undo?`<button type="button" class="text-button" data-import-undo="${esc(imp.undo)}">Undo hiding this import</button>`:(count?`<button type="button" class="admin-delete" data-import-hide="${esc(imp.batch)}">Hide everything from this import</button>`:'')}</div></div>`;
 });
 const more=hasMoreImports()?`<button type="button" id="admin-imports-more" class="text-button" data-imports-more${importsMoreBusy?' disabled':''}>Show older imports</button>`:'';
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
   toast(shared?`No photos to hide. Photos also in another import stay visible (${shared}).`:'There are no visible photos left to hide from this import.');
   return false;
  }
  const details=[`To hide: ${count}. You can undo this step or restore them later from Hidden photos and videos.`,preview.waiting?`Still waiting · ${Number(preview.waiting)}. These will stay in review until you add them yourself or undo hiding this import.`:'',shared?`Photos also sent in another import will stay visible: ${shared}.`:''].filter(Boolean).join('\n\n');
  const result=await askAdmin('history',`Hide this import (${count})?`,'Hide everything from this import',details,{danger:true,submit:()=>api('/api/admin/imports/hide',{batch,ticket:preview.ticket})});
  if(result){
   toast(`Photos hidden: ${result.count}`);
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
  toast(`Photos returned: ${result.count}`);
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
   const details=photoWord(count)+' · '+'Unplaced photos in this blocked transfer will be set aside without publishing. Future imports from the same library will skip them, and re-uploading the exact file will count as a duplicate until you undo this step in Sort imports. The files of its videos are deleted after 30 days.';
   const result=await askAdmin('history','Dismiss blocked import ('+count+')?','Dismiss blocked import',details,{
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
   toast('Blocked import dismissed.');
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
  toast('Import placement queued again.');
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
  <legend>Home place</legend>
  <div class="home-find"><label>Find the place by name<input name="homeFind" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="find-${esc(id)}" placeholder="City, region or island"></label>
   <ul class="home-find-options" id="find-${esc(id)}" role="listbox" hidden></ul></div>
  <div class="home-row-grid">
   <label>Home label<input name="homeName" maxlength="80" required value="${esc(h.name||'')}"></label>
   <label>Place name (optional)<input name="homePlace" maxlength="120" value="${esc(h.place||'')}"></label>
   <label>From date<input type="date" name="homeFrom" value="${esc(h.from||'')}"></label>
   <label>Until date<input type="date" name="homeUntil" value="${esc(h.until||'')}"></label>
   <label>Latitude<input name="homeLat" type="text" spellcheck="false" required aria-describedby="hint-${esc(id)}" value="${esc(h.lat??'')}"></label>
   <label>Longitude<input name="homeLon" type="text" spellcheck="false" required aria-describedby="hint-${esc(id)}" value="${esc(h.lon??'')}"></label>
   <small id="hint-${esc(id)}">Pick the place by name above, or paste both coordinates from Google Maps into either field. Put latitude first.</small>
  </div>
  <div class="home-row-footer"><small>Leave dates blank for an open start or end.</small>
   <button type="button" class="text-button" data-home-remove>Remove home place</button>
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
  if(!name)throw Error('Enter a label for each home place.');
  if(!Number.isFinite(lat)||lat<-90||lat>90||!Number.isFinite(lon)||lon<-180||lon>180){
   row.querySelector(!Number.isFinite(lat)||Math.abs(lat)>90?'[name="homeLat"]':'[name="homeLon"]')?.focus?.();
   throw Error('Enter latitude from −90 to 90 and longitude from −180 to 180.');
  }
  if(from&&until&&from>until)throw Error('The start date must be on or before the end date.');
  if(homes.some(h=>(!h.until||!from||from<=h.until)&&(!until||!h.from||h.from<=until))){
   row.querySelector('[name="homeFrom"]')?.focus?.();
   throw Error('Home dates overlap. Start the next home after the previous end date.');
  }
  homes.push({id:row.dataset.homeId||('home-'+(i+1)),name,place,lat,lon,from,until});
 }
 const awayKm=Number(form.elements?.awayKm?.value);
 if(!Number.isInteger(awayKm)||awayKm<1||awayKm>2000)throw Error('Enter a distance between 1 and 2000 km.');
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
  const title=Locale.eventTitle(event)||'Untitled';
  const date=fmtPhotoDate(event)+(event.end&&event.end!==event.start&&event.datePrecision!=='year'?' – '+fmt(event.end):'');
  rows.push({id:event.id,title,kind:event.separate?'Photo shoot':event.shortTrip?'Short trip':event.kind==='trip'?'Trip':'Event',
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
 $('#event-status').textContent=rows.length?eventWord(rows.length)+' · '+end+' / '+rows.length:'No matching events.';
 $('#event-more').hidden=end>=rows.length;
}
async function loadEventSearch(year){
 const picker=$('#event-period'),status=$('#event-status'),signal=tabSignal();
 const state={years:eventSearch?.years};
 eventSearch=state;
 $('#event-links').replaceChildren();$('#event-more').hidden=true;
 status.textContent='Opening…';
 try{
  if(!state.years){
   const library=await api('/api/library',undefined,signal);
   if(state!==eventSearch)return;
   state.years=(library.years||[]).filter(y=>y.photos>0).sort((a,b)=>String(a.year)==='unknown'?1:String(b.year)==='unknown'?-1:String(b.year).localeCompare(String(a.year)));
   picker.innerHTML=state.years.map(y=>`<option value="${esc(y.year)}">${esc(datesYearLabel(y.year))}</option>`).join('');
  }
  const entry=state.years.find(y=>String(y.year)===year)||state.years[0];
  if(!entry){status.textContent='No matching events.';return}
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
 link.textContent=count?'Photos to decide · '+count:'';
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
 if(why.includes('no_location'))notes.push('No GPS coordinates');
 if(why.includes('trip_dates')&&row.trip)notes.push('Near the dates of the trip to '+row.trip);
 if(why.includes('near_trip'))notes.push('Close to the trip on the map and in time');
 if(row.protected)notes.push('This event changed. To move this photo, open its event in the album.');
 if(why.includes('travellers'))notes.push('People from the trip appear here');
 if(names)notes.push('In this photo · '+names);
 const pick=row.later?'later':row.suggested||'later';
 const option=(key,text)=>'<option value="'+esc(key)+'"'+(key===pick?' selected':'')+'>'+esc(text)+'</option>';
 const trips=row.options.map(o=>option(o.key,'Add to trip “'+(o.title||o.place||fmt(o.date))+'”'+(o.date&&(o.title||o.place)?' · '+fmt(o.date):''))).join('');
 return '<article class="trip-decision" data-question="'+esc(row.photo)+'">'+
  '<img class="review-thumb" tabindex="0" role="button" loading="lazy" src="'+esc(row.thumb)+'" data-full="'+esc(row.full)+'" alt="View full photo">'+
  '<div class="trip-reasons"><strong>'+esc(fmt(row.date))+'</strong><p>'+esc(notes.join(' · ')||'Check where this photo belongs.')+'</p>'+
  (row.event&&row.year?'<a href="'+esc(eventReturnLink(row.year,row.event))+'">Open this event</a>':'')+'</div>'+
  '<div class="trip-place"><label>Where does this belong?'+
  '<select data-initial="'+esc(pick)+'">'+trips+(row.protected||row.home===false?'':option('home','At home that week'))+(row.protected?'':option('own','Its own event'))+option('later','Decide later')+'</select></label>'+
  '<button class="secondary" type="button" data-place>Apply choice</button></div></article>';
}
function drawTripQueue(list){
 const box=$('#trip-decisions');
 const {total,rows,offset,suggestedCount,undo}=list;
 tripQueue=list;
 box.hidden=false;
 const button=(label,action)=>'<button type="button" class="text-button" '+action+'>'+label+'</button>';
 box.innerHTML='<div class="trip-actions"><h3>Photos to decide · '+total+'</h3>'+
  (undo?button('Undo last choice','data-trip-undo'):'')+'</div>'+
  (total?'<p class="muted">Its own event keeps one photo outside the trip and home week. Decide later keeps it here and skips it when adding all.</p>':'<p class="muted">No trip photos waiting.</p>')+
  (suggestedCount?'<button type="button" class="primary" data-trip-all>Add all to suggested trips · '+suggestedCount+'</button>':'')+
  '<p role="alert"></p>'+rows.map(tripCard).join('')+
  (total>rows.length?'<div class="trip-actions">'+
   (offset?button('Previous page','data-queue-offset="'+Math.max(0,offset-list.limit)+'"'):'')+
   '<span>'+(offset+1)+'–'+(offset+rows.length)+' / '+total+'</span>'+
   (offset+rows.length<total?button('Next page','data-queue-offset="'+(offset+list.limit)+'"'):'')+'</div>':'');
}
async function loadTripQueue(offset=0,focus=false){
 const version=navigation,id=++tripLoading;
 const box=$('#trip-decisions');
 if(box.hidden){
  box.hidden=false;
  box.innerHTML='<p role="status">Checking trip photos…</p>';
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
  box.innerHTML='<p role="alert">'+esc(err.message)+'</p><button class="text-button" type="button" data-queue-offset="0">Try again</button>';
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
 status.textContent=undo?'Restoring trip photos…':'Saving your choice…';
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
  toast(undo?'Trip choice undone.':body.choice==='later'?'Saved for later.':
   'Photos placed · '+result.changed+(result.skipped?' · Still to decide · '+result.skipped:''));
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
   toast('The album changed. Showing the latest list.');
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
 box.querySelector('[role=alert]').textContent=changed?'Apply the changed choice before adding all.':'';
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
  const options=option('','Only in Trips')+option('confirm','Confirm short trip');
  return `<label class="trip-question"><img loading="lazy" alt="" src="${esc(item.thumb)}" data-full="${esc(item.full||`/api/admin/media/${encodeURIComponent(item.photo)}/full`)}" tabindex="0">
   <strong>Short trip</strong>
   <span>${esc(item.date.replace('T',' '))}</span><select data-trip-choice="${esc(item.photo)}">${options}</select></label>`;
 }).join('');
 area.innerHTML=`<h3>Check trip photos · ${tripRows.length}</h3>
 <p>Uncertain photos stay separate. Short trips appear only in Trips until you confirm them.</p>
 <div class="trip-questions">${items}</div><div class="settings-actions">
 <button type="button" class="quiet" data-trip-offset="-1" ${!tripPage?'disabled':''}>Previous page</button>
 <span>${tripPage+1} / ${pages}</span>
 <button type="button" class="quiet" data-trip-offset="1" ${tripPage+1>=pages?'disabled':''}>Next page</button>
 <button type="button" class="secondary" data-trip-recalc>Update preview</button></div>`;
}
function editHomes(ev){
 const field=ev.target;
 if(!field.matches?.('[data-trip-choice]')){clearHomesPreview();return}
 if(field.value)tripPicks[field.dataset.tripChoice]=field.value;
 else delete tripPicks[field.dataset.tripChoice];
 homesPreview=null;
 $('#homes-apply').disabled=true;
 $('#homes-error').textContent='Update the preview before applying these choices.';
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
 btn.textContent='Calculating changes…';
 try{
  if(Object.keys(choices).length)payload.choices=choices;
  const result=await api('/api/admin/homes/preview',payload);
  if(revision!==homesRevision)return false;
  tripRows=result.short||[];
  tripPage=page;tripPicks={...choices};
  showTripPage();
  $('#homes-apply').disabled=false;
  homesPreview={...payload,ticket:result.ticket,before:result.before,after:result.after,moved:result.moved};
  $('#homes-preview-title').textContent=`Photos moving to another event · ${result.moved}`;
  const trips=Number.isInteger(result.tripsAfter)?` · Trips ${result.tripsBefore} → ${result.tripsAfter}`:'';
  $('#homes-preview-detail').textContent=`Events ${result.before} → ${result.after}`+trips+
   (result.typeOnly?` · Type only ${result.typeOnly}`:'')+(result.kept?.length?` · Left as they are ${result.kept.length}`:'');
  if(result.pending?.length)$('#homes-preview-detail').textContent+=' · Photos to decide after applying · '+result.pending.length;
  if(result.kept?.length){
   const list=document.createElement('ul');
   for(const g of result.kept){
    const row=document.createElement('li');
    const days=g.start===g.end?g.start:`${g.start} – ${g.end}`;
    row.textContent=g.reason==='noHome'?`${g.title} — no home is set for ${days}. Add a home for these dates, then preview again.`:
     g.reason==='tooFew'?`${g.title} — only one photo has a location, so the kind stays as it is.`:
     `${g.title} — Mixed: needs split · Home ${g.home} · Away ${g.away} · No location data ${g.unknown}`;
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
 finally{btn.disabled=false;btn.textContent='Preview changes'}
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
  toast(`Grouping updated. Events now: ${result.after}.`);
  await loadTripQueue();
  if($('#event-index').open)$('#event-refresh').click();
  return true;
 }catch(err){
  if(err.status===409){clearHomesPreview();$('#homes-error').textContent='Events changed while previewing. Run Preview changes again.'}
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
  toast('Grouping change undone.');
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
  const skipped=[p.manual?'Titles you changed, kept ·'+' '+p.manual:'',p.familyPlace?'Named after your places, kept ·'+' '+p.familyPlace:''].filter(Boolean).join(' · ');
  $('#trip-names-status').textContent=(p.renamed?'Trips to rename ·'+' '+p.renamed:'All trip names are up to date.')+(skipped?' · '+skipped:'');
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
  toast('Trips renamed ·'+' '+r.renamed);
 }catch(err){
  if(version!==navigation)return;
  $('#trip-names-error').textContent=err.status===409?'The album changed. Preview the new names again.':err.message;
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
  tripNamesUndo=null;resetTripNames();btn.hidden=true;toast('Trip names restored.');
 }catch(err){
  if(version!==navigation)return;
  // Keep the token for another try unless the server says the rename can no longer be undone.
  if(err.status===409){tripNamesUndo=null;btn.hidden=true}
  $('#trip-names-error').textContent=err.status===409?'These trips changed since the rename, so it can no longer be undone.':err.message;
 }finally{btn.disabled=false}
}
$('#trip-names-preview').onclick=()=>previewTripNames();
$('#trip-names-apply').onclick=()=>applyTripNames();
$('#trip-names-undo').onclick=()=>undoTripNames();
// Corrections are quarter turns relative to the unchanged imported image.
const turnApi='/api/admin/turns',turnLimit=24;
let turnView=null,turnTimer=0;
function clearTurns(){
 clearTimeout(turnTimer);turnView=null;
 for(const id of ['turn-grid','turn-year','turn-event','turn-error','turn-status','turn-detail','turn-count','turn-guide']){
  const node=$('#'+id);if(node)node.textContent='';
 }
}
async function loadTurns(){
 clearTurns();
 const view=turnView={manual:false,page:0,hintPage:0,drafts:new Map(),years:[],events:[],items:[],last:null,query:0,poll:0};
 turnBar(view,'');
 $('#admin-turns').hidden=false;
 $('#turn-undo').hidden=true;
 $('#turn-filters').hidden=true;
 $('#turn-hints').setAttribute('aria-pressed','true');
 $('#turn-manual').setAttribute('aria-pressed','false');
 await refreshTurns(view);
}
async function refreshTurns(view,action){
 if(!view||view!==turnView)return;
 clearTimeout(turnTimer);
 const version=navigation,seq=++view.poll;
 if(action)$('#turn-start').disabled=$('#turn-stop').disabled=true;
 try{
  const path=action||!view.hintPage?turnApi:turnApi+'?offset='+view.hintPage*turnLimit;
  const result=await api(path,action?{action}:undefined,action?undefined:tabSignal());
  if(version!==navigation||view!==turnView||seq!==view.poll)return;
  view.result=result;view.hintPage=Math.floor((result.offset||0)/turnLimit);
  const busy=['running','stopping'].includes(result.state);
  $('#turn-count').textContent=result.remaining;
  const labels={idle:'Ready to check',running:'Checking photos',stopping:'Finishing this batch',stopped:'Check stopped',done:'Check complete',failed:'Could not finish the check'};
  $('#turn-status').textContent=result.available?labels[result.state]+(result.total?' · '+result.checked+' / '+result.total:''):'Automatic check unavailable';
  $('#turn-detail').textContent=result.available?
    'Saved rotations ·'+' '+result.changed+(result.errors?' · '+'Could not read ·'+' '+result.errors:''):
    'Use Browse by year to turn photos manually. The automatic check needs the local face reader.';
  $('#turn-start').hidden=!result.available||busy;
  $('#turn-stop').hidden=!busy;
  $('#turn-start').disabled=false;
  $('#turn-stop').disabled=result.state==='stopping';
  if(!view.manual)renderTurns(view);
  if(busy)turnTimer=setTimeout(()=>refreshTurns(view),3500);
 }catch(err){
  if(isAbortError(err)||version!==navigation||view!==turnView||seq!==view.poll)return;
  $('#turn-error').textContent=err.message;
  $('#turn-start').disabled=$('#turn-stop').disabled=false;
 }
}
function renderTurns(view){
 const hints=!view.manual;
 const items=hints?view.result.suggestions:view.events.find(e=>e.id===$('#turn-event').value)?.photos||[];
 const total=hints?view.result.remaining:items.length;
 if(!hints)view.page=Math.min(view.page,Math.max(0,Math.ceil(total/turnLimit)-1));
 const start=hints?(view.result.offset||0):view.page*turnLimit;
 view.items=hints?items:items.slice(start,start+turnLimit);
 for(const suffix of ['','-bottom']){
  $('#turn-pages'+suffix).hidden=total<=turnLimit;
  $('#turn-prev'+suffix).disabled=!start;
  $('#turn-next'+suffix).disabled=start+turnLimit>=total;
  $('#turn-range'+suffix).textContent=(total?start+1:0)+'–'+(start+view.items.length)+' / '+total;
 }
 $('#turn-guide').textContent=hints?
  (items.length?'Review the suggested view on each card. Save changes applies only the photos you turn by hand, across all pages.':'For photos the check misses, including landscapes, use Browse by year.'):
  (items.length?'Turn the photo until it looks right, then save.':'No photos yet.');
 const grid=$('#turn-grid');
 // Progress updates must not reset a preview that is being adjusted.
 const old=new Map([...grid.querySelectorAll('[data-turn-id]')].map(node=>[node.dataset.turnId,node]));
 const list=view.items.map(p=>{
  const q=p.turn||0;
  const previous=old.get(p.id);
  if(previous&&Number(previous.dataset.before)===q&&previous.dataset.source===(p.preview||p.src))return previous;
  const card=document.createElement('article');
  card.className='admin-photo';
  card.dataset.turnId=p.id;
  card.dataset.before=q;
  card.dataset.source=p.preview||p.src;
  card.innerHTML=`<img loading="lazy" decoding="async" src="${esc(p.preview||p.src)}" alt="">
   <div class="admin-photo-body"><small>${esc(fmtPhotoDate(p))}</small><small data-turn-note></small>
   <div class="turn-actions"><button type="button" data-delta="-1"><span class="turn-arrow" aria-hidden="true">↶</span> Rotate left</button>
    <button type="button" data-delta="1"><span class="turn-arrow" aria-hidden="true">↷</span> Rotate right</button></div>
   <div class="turn-actions"><button type="button" class="admin-restore" data-turn-save>Save rotation</button>
   ${hints?'<button type="button" class="text-button" data-keep-turn>Keep original</button>':q?'<button type="button" class="text-button" data-turn-reset>Restore original view</button>':''}</div></div>`;
  const image=card.querySelector('img');
  image.onload=()=>previewTurn(card,Number(card.dataset.delta));
  image.onerror=()=>{card.querySelectorAll('button').forEach(b=>b.disabled=true);card.querySelector('small').textContent='Could not read this photo.'};
  const draft=view.drafts.get(p.id);
  previewTurn(card,draft?draft.turn-q:p.suggested||0);
  markTurn(view,card);
  return card;
 });
 if(list.some((node,i)=>grid.children[i]!==node)||list.length!==grid.children.length)grid.replaceChildren(...list);
 turnBar(view);
}
function previewTurn(card,delta){
 const n=(delta+4)%4;
 card.dataset.delta=n;
 const img=card.querySelector('img');
 img.style.transform='rotate('+(90*n)+'deg)';
 card.querySelector('[data-turn-save]').disabled=!n||!img.naturalWidth;
 card.querySelectorAll('[data-keep-turn],[data-turn-reset]').forEach(b=>b.disabled=!img.naturalWidth);
}
async function browseTurns(view,year){
 if(!view||view!==turnView)return;
 const version=navigation,signal=tabSignal(),seq=++view.query;
 view.manual=true;view.page=0;
 $('#turn-hints').setAttribute('aria-pressed','false');$('#turn-manual').setAttribute('aria-pressed','true');
 $('#turn-filters').hidden=false;
 $('#turn-grid').replaceChildren();$('#turn-event').replaceChildren();
 $('#turn-pages').hidden=$('#turn-pages-bottom').hidden=true;
 try{
  if(!year){
   const library=await api('/api/library',undefined,signal);
   if(version!==navigation||turnView!==view||seq!==view.query)return;
   view.years=library.years.filter(y=>y.photos>0);
   $('#turn-year').innerHTML=view.years.map(y=>`<option value="${esc(y.year)}">${esc(datesYearLabel(y.year))}</option>`).join('');
   year=$('#turn-year').value;
  }
  const entry=view.years.find(y=>String(y.year)===year);
  const result=entry?await api(entry.url||'/api/library/year/'+encodeURIComponent(year),undefined,signal):{events:[]};
  if(version!==navigation||turnView!==view||seq!==view.query)return;
  view.events=result.events.filter(e=>!e.deleted&&e.photos.length);
  $('#turn-event').innerHTML=view.events.map(e=>`<option value="${esc(e.id)}">${esc(Locale.eventTitle(e))} · ${esc(fmtPhotoDate(e))}</option>`).join('');
  renderTurns(view);
 }catch(err){if(!isAbortError(err)&&version===navigation&&turnView===view)$('#turn-error').textContent=err.message}
}
function turnBar(view,message){
 const count=view.drafts?.size||0;
 if(message!==undefined)view.message=message;
 const bar=$('#turn-save-bar');
 if(bar)bar.hidden=!count&&!view.last&&!view.message&&!view.items?.length;
 $('#turn-save-all').disabled=!count||!!view.busy;
 $('#turn-save-count').textContent=count?' ('+count+')':'';
 $('#turn-unsaved').textContent=count?'Unsaved changes ·'+' '+count:view.message||'';
 $('#turn-discard').hidden=!count;
 $('#turn-undo').hidden=!view.last||!!count;
}
function stageTurn(view,card,delta){
 const photo=card.dataset.turnId,before=Number(card.dataset.before);
 if(!view.drafts.has(photo)&&view.drafts.size>=2000)return toast('Save your current changes before editing more photos.');
 previewTurn(card,delta);
 const turn=(before+Number(card.dataset.delta))%4;
 if(view.manual&&turn===before)view.drafts.delete(photo);
 else view.drafts.set(photo,{photo,before,turn});
 markTurn(view,card);
 turnBar(view,'');
}
function markTurn(view,card){
 const pending=view.drafts.has(card.dataset.turnId);
 card.classList.toggle('turn-pending',pending);
 card.querySelector('[data-turn-note]').textContent=pending?'Not saved yet':view.manual?'':'Suggested preview';
}
function hasTurnDrafts(){
 return !!(turnView?.drafts?.size||turnView?.busy);
}
window.addEventListener('beforeunload',event=>{
 if(hasTurnDrafts()||formDraft()||highlightDraft()||(activeTool==='members'&&editingFamily)){event.preventDefault();event.returnValue=''}
});
async function discardTurns(){
 if(turnView?.busy)return false;
 return !hasTurnDrafts()||await askAdmin('turns','Discard unsaved rotations?','Discard changes',
  'Cancel to stay here and save your changes. Discarding loses the previews you adjusted on all pages.',{danger:true});
}
async function turnPage(amount){
 const view=turnView;
 if(!view||view.busy)return;
 if(view.manual){
  view.page=Math.max(0,view.page+amount);renderTurns(view);
 }else{
  view.hintPage=Math.max(0,view.hintPage+amount);
  await refreshTurns(view);
 }
 if(view===turnView)$('#turn-pages').scrollIntoView({block:'start'});
}
async function saveTurn(view,photo,before,turn,undo=false){
 return saveTurnChanges(view,[{photo,before,turn}],undo,true);
}
async function saveTurnChanges(view,changes,undo=false,single=false){
 if(!view||view!==turnView||view.busy||!changes.length)return;
 view.busy=true;
 const panel=$('#admin-turns');
 panel.inert=true;
 $('#turn-error').textContent='';
 try{
  await api(turnApi,single?{action:'save',...changes[0]}:{action:'save-many',changes});
  if(view!==turnView)return;
  for(const item of changes)view.drafts?.delete(item.photo);
  const reverse=changes.filter(c=>c.before!==c.turn).map(c=>({photo:c.photo,before:c.turn,turn:c.before}));
  view.last=undo||!reverse.length?null:single?reverse[0]:{changes:reverse};
  const text=undo?'Rotation changes undone':single?(reverse.length?'Rotation saved':'Original kept'):'Changes saved ·'+' '+changes.length;
  turnBar(view,text);toast(text);
  const event=$('#turn-event').value,page=view.page;
  await refreshTurns(view);
  if(view===turnView&&view.manual){
   await browseTurns(view,$('#turn-year').value);
   if(view===turnView&&view.events.some(e=>e.id===event)){
    $('#turn-event').value=event;view.page=page;renderTurns(view);
   }
  }
 }catch(err){
  if(view===turnView)$('#turn-error').textContent=[404,409].includes(err.status)?
   'Nothing saved. A photo changed or is no longer visible. Discard changes and check again.':err.message;
 }finally{
  panel.inert=false;view.busy=false;
  if(view===turnView)turnBar(view);
 }
}
$('#turn-save-all').onclick=()=>saveTurnChanges(turnView,[...turnView.drafts.values()]);
$('#turn-discard').onclick=async()=>{
 const view=turnView;
 if(!await discardTurns()||!view||view!==turnView)return;
 view.drafts.clear();turnBar(view,'');$('#turn-error').textContent='';
 $('#turn-grid').replaceChildren();renderTurns(view);
};
$('#turn-start').onclick=()=>{
 if(!turnView)return;
 turnView.hintPage=0;refreshTurns(turnView,'start');
};
$('#turn-stop').onclick=()=>refreshTurns(turnView,'stop');
$('#turn-manual').onclick=()=>browseTurns(turnView);
$('#turn-hints').onclick=()=>{
 const view=turnView;if(!view?.result)return;
 view.query++;view.manual=false;
 $('#turn-filters').hidden=true;
 $('#turn-manual').setAttribute('aria-pressed','false');$('#turn-hints').setAttribute('aria-pressed','true');
 $('#turn-grid').replaceChildren();renderTurns(view);
};
$('#turn-year').onchange=ev=>browseTurns(turnView,ev.target.value);
$('#turn-event').onchange=()=>{turnView.page=0;renderTurns(turnView)};
for(const suffix of ['','-bottom']){
 $('#turn-prev'+suffix).onclick=()=>turnPage(-1);
 $('#turn-next'+suffix).onclick=()=>turnPage(1);
}
$('#turn-undo').onclick=()=>{
 const last=turnView?.last;
 if(last?.changes)return saveTurnChanges(turnView,last.changes,true);
 if(last)saveTurn(turnView,last.photo,last.before,last.turn,true);
};
$('#turn-grid').addEventListener('click',ev=>{
 const btn=ev.target.closest('button'),card=btn?.closest('[data-turn-id]');if(!card||btn.disabled)return;
 const delta=Number(card.dataset.delta),before=Number(card.dataset.before);
 if(btn.hasAttribute('data-delta'))return stageTurn(turnView,card,delta+Number(btn.dataset.delta));
 const turn=btn.hasAttribute('data-turn-save')?(before+delta)%4:0;
 saveTurn(turnView,card.dataset.turnId,before,turn);
});
// "Fix dates": set an exact date, a year alone, or unknown date for one photo, several, or an entire event, with preview counts and undo.
let datesState=null,datesPreview=null;const datesPicked=new Set();
function datesYearLabel(year){
 if(String(year)==='unknown'){
  const titles=(window.AlbumSettings||{}).site?.oldPhotosTitle;
  const text=titles&&typeof titles==='object'?String(titles[Locale.lang]||titles.en||'').trim():'';
  return text||'Old photos';
 }
 return String(year||'');
}
function fmtPhotoDate(item){
 const raw=String(item?.date??item?.start??'').trim();
 const prec=item?.datePrecision||(!raw?'unknown':/^\d{4}$/.test(raw)?'year':'exact');
 if(prec==='unknown'||!raw)return 'Year unknown';
 if(prec==='year'||/^\d{4}$/.test(raw))return raw.slice(0,4);
 return fmt(raw);
}
function clearDatesPreview(){
 datesPreview=null;
 $('#dates-preview').hidden=true;
 $('#dates-preview-title').textContent='';
 $('#dates-preview-detail').textContent='';
}
function syncDateKindFields(){
 const kind=$('#dates-kind').value||'exact';
 $('#dates-exact-field').hidden=kind!=='exact';
 $('#dates-year-field').hidden=kind!=='year';
 clearDatesPreview();
}
function updateDatesSelectionUi(){
 const whole=!!$('#dates-whole-event').checked;
 const ev=datesState?.events?.find(e=>e.id===datesState.eventId);
 $('#dates-picked-count').textContent=whole&&ev?`Entire event · ${photoWord(ev.photos.length)}`:`Selected now: ${photoWord(datesPicked.size)}`;
 if(datesState?.missing){
  if(!datesPicked.size)datesState.eventId='';
  $('#dates-preview-btn').disabled=!datesPicked.size;
  $('#dates-prev').disabled=!!datesPicked.size||datesState.page===0;
  $('#dates-next').disabled=!!datesPicked.size||(datesState.page+1)*datesPageSize>=Number($('#dates-total').textContent);
  for(const btn of ($('#dates-photos').querySelectorAll?.('[data-date-group]')||[])){
   btn.disabled=!!datesPicked.size&&btn.dataset.dateGroup!==datesState.eventId;
  }
 }else $('#dates-preview-btn').disabled=false;
 const add=$('#old-add-name');
 if(add)add.disabled=whole||!$('#old-member')?.value||!datesPicked.size||datesPicked.size>96||
   [...datesPicked].some(id=>!id.startsWith('upload-'));
 for(const card of ($('#dates-photos').querySelectorAll?.('.admin-photo')||[])){
  const on=!whole&&datesPicked.has(card.dataset.photo);
  card.classList.toggle('picked',on);
  const box=card.querySelector?.('[data-date-pick]');
  if(box){
   box.checked=on;
   box.disabled=!!datesState?.missing&&!!datesPicked.size&&card.dataset.dateEvent!==datesState.eventId;
  }
 }
}
async function addOldName(){
 const member=$('#old-member').value,photos=[...datesPicked];
 if(!member||!photos.length||photos.length>96||datesState?.year!=='unknown'||$('#dates-whole-event').checked)return;
 const name=$('#old-member').selectedOptions[0].textContent;
 if(!await askAdmin('dates','Add name','Add name',name+' · '+photoWord(photos.length)))return;
 try{
  $('#old-add-name').disabled=true;
  const r=await api('/api/admin/held/name-old',{photos,member});
  toast('Names added · '+r.changed);
  const event=datesState.eventId;
  await selectDatesYear('unknown');
  if(!datesState.missing&&datesState.events.some(e=>e.id===event)){
   datesState.eventId=event;$('#dates-event').value=event;renderDatesEvent();
  }
 }catch(err){$('#dates-error').textContent=err.message;updateDatesSelectionUi()}
}
$('#old-add-name').onclick=addOldName;
$('#old-member').onchange=updateDatesSelectionUi;
const datesPageSize=24;
function dateCard(ev,p){
 return `<article class="admin-photo" data-date-event="${esc(ev.id)}" data-photo="${esc(p.id)}"><label class="admin-pick"><input type="checkbox" data-date-pick aria-label="Select this photo"></label><img loading="lazy" decoding="async" src="${esc(p.thumb||p.preview||p.src)}" alt=""><div class="admin-photo-body"><small>${esc(fmtPhotoDate(p))}</small>${datesState.year==='unknown'&&p.people?.length?`<small>${esc(p.people.join(', '))}</small>`:''}</div></article>`;
}
function datesGroupTitle(ev){
 // Undated folder events store the original fallback title as a literal.
 if(!ev.start&&/^Old photos$/.test(ev.title)&&String(ev.id).startsWith('uploaded-event-folder-'))return datesYearLabel('unknown');
 return Locale.eventTitle(ev);
}
function renderDatesEvent(){
 const d=datesState,missing=d.missing;
 datesPicked.clear();clearDatesPreview();
 $('#dates-whole-event').checked=false;
 $('#dates-error').textContent='';
 const group=d.events.find(e=>e.id===d.eventId);
 let rows=[];
 if(missing){
  const count=d.events.reduce((n,e)=>n+e.photos.length,0);
  d.page=Math.min(d.page,Math.max(0,Math.ceil(count/datesPageSize)-1));
  const start=d.page*datesPageSize;
  let at=0;
  for(const ev of d.events){
   const photos=ev.photos.slice(Math.max(0,start-at),Math.max(0,start+datesPageSize-at));
   if(photos.length)rows.push({ev,photos});
   at+=ev.photos.length;
   if(at>=start+datesPageSize)break;
  }
  d.eventId='';
  $('#dates-total').textContent=count;
  $('#dates-empty').hidden=!!count;
  $('#dates-instructions').hidden=!count;
  $('#dates-range').textContent=(start+1)+'–'+Math.min(count,start+datesPageSize)+' / '+count;
  $('#dates-prev').disabled=!start;
  $('#dates-next').disabled=start+datesPageSize>=count;
  $('#dates-pager').hidden=count<=datesPageSize;
 }else{
  if(group)rows=[{ev:group,photos:group.photos}];
  $('#dates-pager').hidden=true;
 }
 $('#dates-whole-label').hidden=$('#dates-select-all').hidden=!!missing;
 $('#dates-scope').hidden=$('#dates-target').hidden=$('#dates-preview-btn').hidden=!rows.length;
 const names=$('#old-names');
 if(names){
  names.hidden=!rows.length||d.year!=='unknown';
  if(!names.hidden)$('#old-member').innerHTML='<option value="">Choose a person</option>'+[...heldLabels()].map(([id,name])=>`<option value="${esc(id)}">${esc(name)}</option>`).join('');
 }
 $('#dates-photos').innerHTML=rows.map(({ev,photos})=>{
  const head=missing?`<div class="dates-group"><strong>${esc(datesGroupTitle(ev))}</strong><button class="text-button" type="button" data-date-group="${esc(ev.id)}">Select all shown</button></div>`:'';
  return head+photos.map(p=>dateCard(ev,p)).join('');
 }).join('');
 updateDatesSelectionUi();
}
async function selectDatesYear(year){
 const d=datesState,version=navigation,signal=tabSignal();
 if(!d)return;
 const entry=d.years.find(y=>String(y.year)===String(year));
 d.year=entry?String(entry.year):'';
 d.events=[];d.eventId='';
 $('#dates-event').innerHTML='';
 if(!entry){renderDatesEvent();return}
 datesPicked.clear();clearDatesPreview();
 $('#dates-photos').innerHTML='';
 $('#old-names').hidden=$('#dates-scope').hidden=$('#dates-target').hidden=$('#dates-preview-btn').hidden=true;
 $('#dates-pager').hidden=$('#dates-empty').hidden=true;
 $('#dates-error').textContent='';
 const response=await api(entry.url||('/api/library/year/'+encodeURIComponent(entry.year)),undefined,signal);
 if(version!==navigation||d!==datesState||d.year!==String(entry.year))return;
 d.events=(response.events||[]).filter(e=>!e.deleted&&e.photos?.length);
 if(d.missing){
  d.events=d.events.map(e=>({...e,photos:e.photos.filter(p=>!p.date&&!e.hiddenPhotos?.includes(p.id))})).filter(e=>e.photos.length);
 }else{
  $('#dates-event').innerHTML=d.events.map(e=>`<option value="${esc(e.id)}">${esc(Locale.eventTitle(e))} · ${esc(fmtPhotoDate(e))}</option>`).join('');
  d.eventId=d.events[0]?.id||'';
  $('#dates-event').value=d.eventId;
 }
 renderDatesEvent();
}
async function showDatesMode(missing,page=0){
 if(!datesState?.available)return;
 const d=datesState={...datesState,missing,page};
 $('#dates-missing').setAttribute('aria-pressed',String(missing));
 $('#dates-browse').setAttribute('aria-pressed',String(!missing));
 $('#dates-guide').hidden=!missing;
 $('#dates-exact').value='';$('#dates-year-only').value='';
 $('#dates-choose-event').hidden=$('#dates-browse-guide').hidden=missing;
 $('#dates-unknown-choice').disabled=missing;
 if(missing&&$('#dates-kind').value==='unknown')$('#dates-kind').value='year';
 const year=missing?'unknown':String(d.years[0]?.year||'');
 $('#dates-year').value=year;
 syncDateKindFields();
 await selectDatesYear(year);
}
async function loadDates(missing=true,page=0){
 const version=navigation,signal=tabSignal();
 let info;
 try{info=await api('/api/admin/dates',undefined,signal)}
 catch(err){if(isAbortError(err)||version!==navigation)return;if(err.status!==404)throw err;datesState={available:false};$('#admin-dates').hidden=true;return}
 if(version!==navigation)return;
 const library=await api('/api/library',undefined,signal);
 if(version!==navigation)return;
 const years=[...(library.years||[])].filter(y=>y.photos>0).sort((a,b)=>{
  const ay=String(a.year),by=String(b.year);
  if(ay==='unknown'&&by==='unknown')return 0;
  if(ay==='unknown')return 1;
  if(by==='unknown')return -1;
  return by.localeCompare(ay);
 });
 datesState={available:true,undo:info.undo||null,years};
 $('#admin-dates').hidden=false;
 $('#dates-year').innerHTML=years.map(y=>`<option value="${esc(y.year)}">${esc(datesYearLabel(y.year))}</option>`).join('');
 $('#dates-total').textContent=years.find(y=>String(y.year)==='unknown')?.photos||0;
 $('#dates-undo').hidden=!datesState.undo;
 $('#dates-waiting').innerHTML='<span>Still waiting for approval?</span> <a href="#admin-held">Sort imports</a>';
 await showDatesMode(missing,page);
 if(version!==navigation)return;
 const owner=datesState;
 const request=heldRequest=typeof AbortController==='function'?new AbortController():null;
 api('/api/admin/held?category=all&limit=24',undefined,request?.signal).then(r=>{
  if(version!==navigation||owner!==datesState||!r.totals)return;
  const labels={prints:'Old photos',undated:'Other undated photos'};
  const links=Object.entries(labels).filter(([id])=>r.totals[id]>0).map(([id,label])=>
   `<a href="#admin-held" data-date-list="${id}">${label} · ${esc(r.totals[id])}</a>`);
  if(links.length)$('#dates-waiting').innerHTML='<strong>Sort imports</strong>'+links.join('');
 }).catch(()=>{});
}
$('#dates-waiting').addEventListener('click',ev=>{
 const link=ev.target.closest('a');
 if(link){heldKind=link.dataset.dateList||'all';heldOffset=0;heldSelected.clear()}
});
$('#dates-missing').onclick=()=>showDatesMode(true).catch(err=>{if(!isAbortError(err))$('#dates-error').textContent=err.message});
$('#dates-browse').onclick=()=>showDatesMode(false).catch(err=>{if(!isAbortError(err))$('#dates-error').textContent=err.message});
function datesPage(delta){
 if(!datesState?.missing||datesPicked.size)return;
 datesState.page=Math.max(0,datesState.page+delta);
 renderDatesEvent();
 $('#dates-pager').scrollIntoView?.({block:'center'});
}
$('#dates-prev').onclick=()=>datesPage(-1);
$('#dates-next').onclick=()=>datesPage(1);
function readDatesPayload(){
 if(datesState?.missing&&(!datesState.eventId||!datesPicked.size))throw Error('Select at least one undated photo.');
 if(!datesState?.eventId)throw Error('Choose an event first.');
 const whole=!datesState.missing&&!!$('#dates-whole-event').checked;
 const photos=[...datesPicked];
 if(!whole&&!photos.length)throw Error('Select at least one photo, or apply to the entire event.');
 const kind=$('#dates-kind').value||'exact';
 let date='';
 if(kind==='exact'){
  date=String($('#dates-exact').value||'').trim();
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date))throw Error('Choose an exact date.');
 }else if(kind==='year'){
  const y=String($('#dates-year-only').value||'').trim();
  if(!/^\d{4}$/.test(y)||Number(y)<1800||Number(y)>2100)throw Error('Enter a four-digit year.');
  date=y;
 }
 const payload={event:datesState.eventId,date};
 if(datesState.missing)payload.onlyUndated=true;
 if(!whole)payload.photos=photos;
 return payload;
}
async function previewDates(){
 $('#dates-error').textContent='';
 const btn=$('#dates-preview-btn');
 let payload;
 try{payload=readDatesPayload()}catch(err){$('#dates-error').textContent=err.message;return false}
 if(btn)btn.disabled=true;
 try{
  const request=datesState;
  const r=await api('/api/admin/dates/preview',payload);
  if(datesState!==request||JSON.stringify(readDatesPayload())!==JSON.stringify(payload))return false;
  datesPreview={payload,ticket:r.ticket,count:r.count,extra:r.extra||0,year:r.year,event:r.event};
  const dest=datesYearLabel(r.year);
  $('#dates-preview-title').textContent=`Preview: ${photoWord(r.count)} → ${dest}`;
  $('#dates-preview-detail').textContent=r.extra?`Includes ${photoWord(r.extra)} from the same series so complete stacks stay together. Original files are not changed.`:'Original files are not changed. You can undo this change.';
  $('#dates-preview').hidden=false;
  return true;
 }catch(err){clearDatesPreview();$('#dates-error').textContent=err.message;return false}
 finally{if(btn)btn.disabled=false}
}
async function applyDates(){
 if(!datesPreview)return false;
 $('#dates-error').textContent='';
 const btn=$('#dates-apply');
 if(btn)btn.disabled=true;
 try{
  const r=await api('/api/admin/dates/apply',{...datesPreview.payload,ticket:datesPreview.ticket});
  datesState.undo=r.undo||null;
  clearDatesPreview();
  $('#dates-undo').hidden=!datesState.undo;
  toast(`Date updated for ${photoWord(r.count)}`);
  await loadDates(datesState.missing,datesState.page);
  return true;
 }catch(err){
  if(err.status===409){clearDatesPreview();$('#dates-error').textContent='This event changed while previewing. Run Preview date change again.'}
  else $('#dates-error').textContent=err.message;
  return false;
 }finally{if(btn)btn.disabled=false}
}
async function undoDates(){
 if(!datesState?.undo)return false;
 $('#dates-error').textContent='';
 const btn=$('#dates-undo');
 if(btn)btn.disabled=true;
 try{
  await api('/api/admin/dates/undo',{undo:datesState.undo});
  toast('Date change undone.');
  await loadDates(datesState.missing,datesState.page);
  return true;
 }catch(err){$('#dates-error').textContent=err.message;return false}
 finally{if(btn)btn.disabled=false}
}
function selectAllDatesPhotos(){
 const ev=datesState?.events?.find(e=>e.id===datesState.eventId);
 if(!ev||datesState.missing)return;
 $('#dates-whole-event').checked=false;
 ev.photos.forEach(p=>datesPicked.add(p.id));
 updateDatesSelectionUi();clearDatesPreview();
}
function toggleWholeEventDates(){
 if($('#dates-whole-event').checked)datesPicked.clear();
 updateDatesSelectionUi();clearDatesPreview();
}
$('#dates-year').onchange=ev=>selectDatesYear(ev.target.value).catch(err=>{if(!isAbortError(err))$('#dates-error').textContent=err.message});
$('#dates-event').onchange=ev=>{if(datesState){datesState.eventId=ev.target.value;renderDatesEvent()}};
$('#dates-kind').onchange=syncDateKindFields;
$('#dates-exact').oninput=clearDatesPreview;
$('#dates-year-only').oninput=clearDatesPreview;
$('#dates-whole-event').onchange=toggleWholeEventDates;
$('#dates-select-all').onclick=selectAllDatesPhotos;
$('#dates-clear-selection').onclick=()=>{$('#dates-error').textContent='';datesPicked.clear();$('#dates-whole-event').checked=false;updateDatesSelectionUi();clearDatesPreview()};
$('#dates-photos').addEventListener('click',ev=>{
 const group=ev.target.closest('[data-date-group]');
 if(group&&datesState?.missing){
  const id=group.dataset.dateGroup;
  if(datesPicked.size&&id!==datesState.eventId)return;
  datesState.eventId=id;
  for(const card of $('#dates-photos').querySelectorAll('.admin-photo')){
   if(card.dataset.dateEvent===id)datesPicked.add(card.dataset.photo);
  }
  updateDatesSelectionUi();clearDatesPreview();return;
 }
 const card=ev.target.closest('.admin-photo');if(!card)return;
 if(ev.target.matches('[data-date-pick]')||ev.target.tagName==='IMG'){
  $('#dates-whole-event').checked=false;
  if(datesState?.missing){
   if(datesPicked.size&&card.dataset.dateEvent!==datesState.eventId){
    $('#dates-error').textContent='Select photos from one event at a time. Clear your selection to switch events.';
    updateDatesSelectionUi();return;
   }
   datesState.eventId=card.dataset.dateEvent;
   $('#dates-error').textContent='';
  }
  const id=card.dataset.photo,on=ev.target.matches('[data-date-pick]')?ev.target.checked:!datesPicked.has(id);
  if(on)datesPicked.add(id);else datesPicked.delete(id);
  updateDatesSelectionUi();clearDatesPreview();
 }
});
$('#dates-form').onsubmit=ev=>{ev.preventDefault();previewDates()};
$('#dates-apply').onclick=()=>applyDates();
$('#dates-undo').onclick=()=>undoDates();
// "Similar frames": one series at a time. The administrator chooses the frames to keep; the rest are hidden on confirm.
let seriesContinue=0,series=null,seriesShown='';const seriesKeep=new Set();
let reviewParams = new URLSearchParams(location.search);
if(location.hash==='#admin-held'&&['document','sensitive'].includes(reviewParams.get('sort')))heldKind=reviewParams.get('sort');
const eventReview = reviewParams.has('event');
const widerReview = !eventReview || reviewParams.get('match') !== 'standard';
const reviewEventId = reviewParams.get('event') || '';
const eventSeriesPath = '/api/admin/event-series/' + encodeURIComponent(reviewEventId);
const albumSeriesPath = '/api/admin/series/wider';
function eventReviewUrl(action='', focus='') {
 const url = new URL(eventSeriesPath + action, location.origin);
 if (widerReview) url.searchParams.set('match', 'wider');
 if (focus) url.searchParams.set('focus', focus);
 return url.pathname + url.search;
}
function eventReturnLink(year,id=reviewEventId) {
 const base = Locale.lang === 'uk' ? '/uk.html' : '/';
 return base + '?year=' + encodeURIComponent(year) + '#event=' + encodeURIComponent(id);
}
if (eventReview) {
 document.body.classList.add('event-review');
 $('#admin-workspace').append($('#admin-series'));
 document.querySelector('.admin-main h1').textContent = 'Review similar photos';
 const back = document.querySelector('header a.private');
 back.textContent = 'Back to event';
 back.href = eventReturnLink(reviewParams.get('year') || '');
 const modeLink = $('#series-switch-mode');
 const target = new URL(location.href);
 if (widerReview) target.searchParams.set('match','standard');
 else target.searchParams.set('match', 'wider');
 modeLink.href = target.pathname + target.search;
 modeLink.textContent = widerReview ? 'Back to standard review' : 'Look for more similar photos';
}
function renderSeries(){
 $('#admin-series').hidden=!series.available;const s=series.series[0],box=$('#series-current');
 $('#series-undo').hidden = !series.undo;
 $('#series-status').textContent = series.open
  ? `Groups to review across all years: ${series.open}`
  : 'All years reviewed.';
 $('#series-compact').hidden=eventReview||!('compact' in series);
 $('#series-intro').hidden=eventReview;$('#scene-help').hidden=eventReview;
 if (eventReview) {
  $('#series-switch-mode').hidden = !widerReview && series.open > 0;
  document.querySelector('header a.private').href = eventReturnLink(series.year);
  document.querySelector('.admin-main h1').textContent = Locale.content(series.title);
  $('#series-status').textContent = series.open
   ? `Groups to review in this event: ${series.open}`
   : widerReview ? 'Wider review complete.' : 'Standard review complete.';
 }
 if(!eventReview&&'compact' in series){
  const c=series.compact;
  $('#series-summary').textContent=c?`Fewer covers · ${c.tucked} · Answers used · ${c.answers} · New answers · ${c.newAnswers}`:'';
  $('#series-status').textContent=!c?'Run automatic grouping first to find the uncertain scenes.':series.open?`Groups to check · ${series.open}`:'No uncertain groups left in this pass.';
  const extend=$('#series-continue');
  extend.hidden=true;
  if(series.progress?.busy&&!compactBusy)compactScenes(true);
  if(c&&series.open){
   const rounds=c.rounds||0;
   const paused=rounds>0&&seriesContinue!==rounds&&!c.newAnswers;
   const optional=rounds>=3;
   $('#series-status').textContent=paused?(optional?'You’re all set. Keep the current stacks or check another ten groups.':'Round complete. The album checked the remaining groups again.'):
    (optional?'Optional round ':'Round ')+(rounds+1)+(optional?'':' / 3')+' · '+(c.newAnswers||0)+' / 10';
   if((c.newAnswers||0)>=10){
    $('#series-status').textContent='Round complete. Run grouping again to apply your answers.';
    box.replaceChildren();seriesShown='';return;
   }
   if(paused){
    extend.hidden=false;extend.textContent=optional?'Review ten more':'Start next round';
    extend.onclick=()=>{seriesContinue=rounds;renderSeries()};
    box.replaceChildren();seriesShown='';return;
   }
  }
  if(!c){box.innerHTML='';seriesShown='';return}
 }
 if(!s){box.innerHTML='';seriesShown='';return}
 if(s.id!==seriesShown){seriesShown=s.id;seriesKeep.clear();for(const p of s.photos)if(p.keep)seriesKeep.add(p.id)}
 const top=Math.max(...s.photos.map(p=>p.sharp)),kept=s.photos.filter(p=>seriesKeep.has(p.id)).length,extra=s.photos.length-kept,canCollapse=seriesCanCollapse(),back=s.photos.filter(p=>seriesKeep.has(p.id)&&p.hidden).length;
 box.innerHTML=`<h3>${esc(Locale.content(s.eventTitle)||'Untitled')}</h3><p class="muted">${esc(fmt(s.date))} · ${photoWord(s.photos.length)}</p><div class="series-grid">${s.photos.map(p=>{const on=seriesKeep.has(p.id);return `<article class="admin-photo series-frame${on?' kept':' dropped'}" data-frame="${esc(p.id)}"><img decoding="async" src="${esc(p.preview)}" alt="Frame of the series, ${esc(new Date(p.date).toLocaleTimeString(Locale.locale))}"><div class="admin-photo-body"><button type="button" aria-pressed="${on}">${on?'Shown in stack':'Tucked in stack'}</button><small>${esc(new Date(p.date).toLocaleTimeString(Locale.locale))}${p.sharp===top?' · Sharpest':''}${p.cover?' · Event cover':''}${p.hidden?' · Hidden now':''}</small><small><a href="${esc(p.full)}" target="_blank" rel="noopener">Open full size</a></small></div></article>`}).join('')}</div><p id="series-error" role="alert"></p><div class="settings-actions">${canCollapse||!extra?`<button type="button" class="primary" data-series="collapse"${kept?'':' disabled'}>${kept===s.photos.length?'Keep all separately':`Collapse into stack (${kept} shown, ${extra} tucked)`}</button>`:''}${extra?`<button type="button" class="admin-delete" data-series="hide">${kept?`Hide extra frames (${extra})`:`Hide all ${s.photos.length} frames`}</button>`:''}<button type="button" class="text-button" data-series="none">Mark none to keep</button><button type="button" class="text-button" data-series="all">Different moments</button><button type="button" class="text-button" data-series="skip">Review later</button></div>${back?`<p class="muted">Frames that are hidden now and marked to stay (${back}) will appear in the album again.</p>`:''}`;
 box.querySelector('[data-series="skip"]').disabled = series.open < 2;
}
async function loadSeries(focus='', refresh=false) {
 const version = navigation, signal = tabSignal();
 let nextSeries;
 if (eventReview) {
  nextSeries = await api(eventReviewUrl('', focus), undefined, signal);
 } else {
  const query = new URLSearchParams();
  if (focus) query.set('focus',focus);
  if (refresh) query.set('refresh','1');
  try { nextSeries = await api(albumSeriesPath + '?' + query, undefined, signal); }
  catch (err) {
   if (isAbortError(err) || version !== navigation) return;
   if (err.status !== 503) throw err;
   series = {available:true,open:0,series:[],undo:null};
   renderSeries();
   $('#series-status').textContent = err.message;
   return;
  }
 }
 if (version !== navigation) return;
 series = nextSeries;
 renderSeries();
}
let seriesBusy=false;
// Older album services do not know "collapse" and hide every unticked frame instead,
// so the page offers Collapse only when the service says it can stack without hiding.
function seriesCanCollapse(){return series?.collapse===true}
async function decideSeries(how){
 const s=series&&series.series[0];if(!s||seriesBusy||compactBusy||!seriesShown)return;const keep=how==='all'?s.photos.map(p=>p.id):s.photos.filter(p=>seriesKeep.has(p.id)).map(p=>p.id);
 if (how === 'skip') {
  const next = eventReview ? series.groups[(series.groups.indexOf(s.id)+1) % series.groups.length] : series.next;
  if (series.open < 2 || !next) return;
  seriesBusy = true;
  try { await loadSeries(next); }
  catch (err) { toast(err.message); }
  finally { seriesBusy = false; }
  return;
 }
 const wantsHide = how === 'hide';
 if (how === 'collapse' && (!keep.length || (keep.length < s.photos.length && !seriesCanCollapse()))) return;
 if (wantsHide) {
  const extra = s.photos.length - keep.length;
  if (!extra) return;
  const title = keep.length ? `Hide extra frames (${extra})?` : `Hide every frame (${s.photos.length})?`;
  const text = keep.length
   ? 'Unchecked frames will be hidden from the album. You can restore them later from Hidden photos and videos.'
   : 'No frames from this group will stay visible. You can restore them later from Hidden photos and videos.';
  if (!await askAdmin('series', title, keep.length ? 'Hide extra frames' : 'Hide from the album', text, {danger:true})) return;
 }
 seriesBusy=true;
 try {
  const path = eventReview ? eventReviewUrl('/decide') : albumSeriesPath+'/decide';
  const r = await api(path,{event:s.event,series:s.id,keep,different:how==='all',collapse:!wantsHide&&how!=='all',hide:wantsHide});
  toast(wantsHide ? `Frames hidden: ${r.hidden||0}. Returned: ${r.returned||0}.` : how==='all' ? 'Marked as different moments' : keep.length===s.photos.length ? 'All frames kept separately' : 'Series collapsed into a stack');
  await loadSeries();
  if (!eventReview) {
   if(series.compact&&(series.compact.newAnswers>=10||!series.open))await compactScenes(false,true);
  }
 } catch(err) {
  if(err.status===409)await loadSeries();
  const e=$('#series-error');if(e)e.textContent=err.message;else toast(err.message)
 } finally {seriesBusy=false}

}
$('#series-current').addEventListener('click',ev=>{
 const b=ev.target.closest('[data-series]');if(b&&b.dataset.series==='none'){seriesKeep.clear();return renderSeries()}
 if(b)return decideSeries(b.dataset.series);
 if(ev.target.closest('a'))return;const card=ev.target.closest('[data-frame]');if(!card)return;
 const id=card.dataset.frame;if(seriesKeep.has(id))seriesKeep.delete(id);else seriesKeep.add(id);renderSeries();
 boxFocusFrame(id);
});
function boxFocusFrame(id) {
 for (const frame of $('#series-current').querySelectorAll('[data-frame]')) {
  if (frame.dataset.frame === id) frame.querySelector('button').focus({preventScroll:true});
 }
}
$('#series-undo').onclick = async () => {
 if (seriesBusy || !series.undo) return;
 seriesBusy = true;
 try {
  if (eventReview) await api(eventReviewUrl('/undo'), {choice:series.undo});
  else await api(albumSeriesPath+'/undo',series.undo);
  await loadSeries();
  toast('Decision undone');
 } catch (err) {
  toast(err.message);
  if (err.status === 409) await loadSeries();
 } finally { seriesBusy = false; }
};
$('#series-scan').onclick = async ev => {
 const button=ev.target;
 button.disabled=true;
 $('#series-status').textContent='Looking through the album…';
 try {await loadSeries('',true)} catch(err) {toast(err.message);if(series)renderSeries()}
 finally {button.disabled=false}
};
document.addEventListener('keydown',ev=>{
 if((!eventReview && (activeTool!=='series'||view.hidden))||ev.ctrlKey||ev.metaKey||ev.altKey||/^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(ev.target.tagName)||document.querySelector('dialog[open]')||$('#admin-workspace').hidden||!series||!series.series.length)return;
 const box=$('#series-current').getBoundingClientRect();if(!box.height||box.bottom<0||box.top>innerHeight)return;
 const how={Enter:'collapse',a:'all',A:'all',s:'skip',S:'skip'}[ev.key];if(how){ev.preventDefault();decideSeries(how)}
});
let settings=null,chosenDesign='light';
const designCards={
 light:{name:'Light',note:'Warm paper and forest ink'},
 dark:{name:'Dark',note:'Deep night surface, untinted photos'},
 christmas:{name:'Christmas',note:'Fir branch, gold accents and warm lights'}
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
 $('#settings-languages').innerHTML=langs.map(l=>`<fieldset class="settings-language"><legend>${esc(languageNames[l]||l)}${l===site.sourceLanguage?' · main language':''}</legend>${field(l,'title','Album name',60)}${field(l,'caption','Caption under the name',80)}${field(l,'uploadNote','Note on the upload page (may be left empty)',300)}</fieldset>`).join('');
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
 try{const r=await api('/api/admin/settings',body);rememberForm('settings');toast(r.changed.length?'Settings saved':'Nothing changed');await load()}catch(err){$('#settings-error').textContent=err.message}
};
$('#settings-reset').onclick=async()=>{
 if(!await askAdmin('settings','Reset album settings?','Reset to original',
  'The album name, captions and decoration will return to their original settings.',{danger:true}))return;
 try{await api('/api/admin/settings/reset',{});rememberForm('settings');toast('Settings reset to the original');await load()}catch(err){$('#settings-error').textContent=err.message}};
let family=null;
const MEMBER_GROUPS=['family','relatives','friends','pets'];
const MEMBER_GROUP_LABELS={family:'Family',relatives:'Relatives',friends:'Friends',pets:'Pets'};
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
  to.innerHTML='<option value="">Choose a person</option>'+people.filter(m=>m!==person).map(option).join('');
  tag.innerHTML='<option value="">Choose a name</option>'+
   person.aliases.filter(t=>t.toLowerCase()!==called(person,lang).toLowerCase()).map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join('')+
   '<option value="all">All of them: this is one person, listed twice</option>';
 }
 from.innerHTML=people.map(option).join('');fill();
 from.onchange=fill;to.onchange=tag.onchange=cancel.onclick=reset;
 function ready(){
  if(!editingFamily)return true;
  err.textContent='Save your other Family edits before making a correction.';
  return false;
 }
 review.onclick=()=>{
  reset();
  if(!ready())return;
  if(!tag.value||!to.value){err.textContent='Choose a name and the person who gets it.';return}
  const choice=tag.value==='all'?null:tag.selectedOptions[0].textContent;
  pending=correctedMembers(family.members,lang,from.value,to.value,choice);
  if(!pending){err.textContent='Check the two profiles and their birthdays first.';return}
  const {a,b,moved,combine}=pending;
  const note=combine?'The first profile will be removed. The second keeps its name, code and group.':'Both profiles will stay in Family.';
  summary.innerHTML=`<p><strong>${esc(called(a))} → ${esc(called(b))}</strong></p><ul>${moved.map(t=>`<li>${esc(t)} · ${photoWord(a.use[t]||0)}</li>`).join('')}</ul><p>${note}</p><p>Original library tags stay on the photos. You can undo here before leaving or making another change.</p>`;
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
   summary.textContent=restore?'Correction undone':'Family saved';
   toast(summary.textContent);
  }catch(e){
   err.textContent=e.status===409?'Family or photo tags changed. Reload and check again.':e.message;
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
 $('#members-list').innerHTML=MEMBER_GROUPS.map(g=>`<section class="member-group" data-group="${g}"><h3>${MEMBER_GROUP_LABELS[g]}</h3><p class="muted member-group-empty"${buckets[g].length?' hidden':''}>No one in this group yet.</p><div class="member-group-items">${buckets[g].map(m=>memberBlock(m,false)).join('')}</div></section>`).join('');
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
 try{const r=await api('/api/admin/members',{members,revision:family.revision});toast(r.changed.length?'Family saved':'Nothing changed');if(window.AlbumSettings)window.AlbumSettings.members=r.members.map(({use,birthday,...m})=>m);familyChecked=true;editingFamily=false;window.AdminFamily?.setDirty?.(false);await load();if(activeTool==='members'){ImportPeople.load();window.AdminGrownUp?.load?.();$('#care-saved').hidden=false;$('#care-saved').scrollIntoView({block:'nearest'})}}catch(err){$('#members-error').textContent=err.status===409?'Family or photo tags changed. Reload and check again.':err.message}
};
let accounts=null;
function renderAccounts(){
 const shared=accounts.shared,day=d=>new Date(d).toLocaleDateString(Locale.locale);
 $('#accounts-note').textContent=shared?'You are signed in with the shared password that was set when the album was installed. Create your own account with a name: the log will then show who did what, and you can change the password here. Once it is created the shared password stops working, and you sign in again by name.':'Each administrator signs in with their own name and password. A forgotten password can only be set again with a command on the server (see hosting/README.md).';
 $('#accounts-list').innerHTML=accounts.accounts.map(a=>`<div class="account" data-account="${esc(a.name)}"><strong>${esc(a.name)}</strong>${a.name===accounts.me?' <span class="muted">(this is you)</span>':''}<span class="muted">added on ${esc(day(a.created))}${a.updated!==a.created?', password changed on '+esc(day(a.updated)):''}</span>${accounts.accounts.length>1?'<button type="button" class="text-button" data-account-remove>Remove administrator</button>':''}</div>`).join('');
 $('#password-form').hidden=shared;$('#account-form-title').textContent=shared?'Create your own account':'Add an administrator';
 $('#account-current-label').firstChild.textContent=shared?'The shared password you signed in with':'Your current password';
 $('#admin-status').textContent=accounts.me?`Signed in as ${accounts.me}.`:'Signed in as an administrator.';
}
let backup=null;
const size=b=>b>=1e9?(b/1e9).toFixed(1)+' GB':Math.max(1,Math.round(b/1e6))+' MB';
function stalledBackup(copy){
 const started=new Date(copy.startedAt).toLocaleString(Locale.locale);
 const saved=copy.last?.ok?copy.last.at:copy.last?.lastSuccess;
 const previous=saved?'Last successful backup' + ': ' + new Date(saved).toLocaleString(Locale.locale):'No backup has ever completed in this folder.';
 return 'No backup progress for 15 minutes. Check the drive or network connection.'+' '+'Started at'+' '+started+'. '+previous;
}
function originalGaps(last){
 return last?.ok&&Number.isInteger(last.missingOriginals)?'Photos without a saved original'+' · '+last.missingOriginals:'';
}
function pendingTransfers(last){
 return last?.ok&&Number.isInteger(last.pendingUploads)?'Files to resend after restoring'+' · '+last.pendingUploads:'';
}
function backupFailure(last){
 const failed=new Date(last.at).toLocaleString(Locale.locale);
 const previous=last.lastSuccess? 'Last successful backup' + ': ' + new Date(last.lastSuccess).toLocaleString(Locale.locale):'No backup has ever completed in this folder.';
 return `The last backup failed, ${failed}: ${Locale.error(last.error)} ${previous}`;
}
function missingVideos(last){
 const v=last?.videosMissing;
 return !v?'':(v.count?`Videos not in this backup: ${v.count}, together ${size(v.bytes)}. The photos are saved. The backup disk needs this much more space: ${size(v.space)}.`:'')+(v.lost?' '+'Videos that a restore could not bring back: '+v.lost:'');
}
function drillFailed(b){return b?.drill?.current && b.drill.state==='failed'}
function drillSummary(b){
 const report=b.drill;
 const pending='No restore check yet for the latest backup.';
 if(!report)return pending;
 const labels={totalPhotos:'Photo count',totalEvents:'Event count',stacks:'Stack count',answers:'People answers',
  administrators:'Administrators',birthdays:'Birthdays','visible photos':'Visible photos','hidden photos':'Hidden photos'};
 const state=report.state==='incomplete'?'The check did not finish. Run it again.':
  report.state==='passed'?'Passed':report.state==='failed'?'Failed':'Unverified';
 const details=report.checks.map(key=>labels[key]).filter(Boolean).join(', ');
 const last='Last restore check'+' · '+new Date(report.at).toLocaleString(Locale.locale)+' · '+state+(details?' · '+details:'')+(report.state==='incomplete'?'':'.');
 return report.current?last:pending+' '+last;
}
function renderBackup(){
 const f=$('#backup-form'),b=backup,last=b.last,at=last?new Date(last.at).toLocaleString(Locale.locale):'';
 if(document.activeElement!==f.elements.folder)f.elements.folder.value=b.folder;
 $('#backup-run').hidden=!b.folder;$('#backup-run').disabled=b.running;
 let text;
 if(b.stalled)text=stalledBackup(b);
 else if(b.running)text=b.progress&&b.progress.step==='photos'?`Copying files: ${b.progress.done} of ${b.progress.of}`+(b.progress.ofBytes>=1e9?` · ${size(b.progress.bytes)} / ${size(b.progress.ofBytes)}`:''):'Backing up…';
 else if(!b.folder)text='The album has no backup folder set here. If someone else manages backups, check with them first.';
 else if(!last)text='No backup has ever completed in this folder. The first one starts automatically within a few minutes.';
 else if(last.ok)text=`Last backup: ${at}. Files in the backup: ${last.files} (${size(last.bytes)}), checked against the album. Copied this time: ${last.copied}.`;
 else text=backupFailure(last);
 if(b.folder&&!b.running&&last?.ok)text+=' '+drillSummary(b);
 if(b.folder&&!b.running&&last?.videosMissing)text+=' '+missingVideos(last);
 if(!b.running&&drillFailed(b))text+=' '+'Keep the original album. Check the backup before restoring.';
 if(b.firstVideos&&!b.running)text+=' '+`The next backup copies the videos for the first time. Videos: ${b.firstVideos.count}, together ${size(b.firstVideos.bytes)}. Check that the backup disk has this much free space. The copy can take hours.`;
 const recNote=forgetRecoveryNote(b.recovery);
 if(recNote)text+=' '+recNote;
 const s=$('#backup-status');s.textContent=text;s.classList.toggle('backup-failed',!!b.stalled||(!b.running&&!!b.folder&&!!last&&(!last.ok||!!last.videosMissing?.count||!!drillFailed(b))));
 const w=$('#backup-warning'),unknown=b.folder&&b.sameDisk==null;w.hidden=!b.sameDisk&&!unknown;w.textContent=unknown&&b.container?CONTAINER_DISK:unknown?'Save the backup folder again to check which disk it uses.':b.sameDisk?'This folder is on the same disk as the album. If that disk fails, both are lost. Choose a folder on another disk or on another computer.':'';
 const held=$('#backup-held'),n=last&&!b.running?last.heldRemovals:0;held.hidden=!n;
 if(n)held.querySelector('p').textContent=`Files in the backup that are no longer in the album: ${n}. That is more than usual, so they were kept.`;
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
 try{backup=await api('/api/admin/backup',{folder:ev.target.elements.folder.value.trim()});ev.target.elements.folder.blur();toast(backup.folder?'Backup folder saved':'Backups switched off');await load()}catch(err){$('#backup-error').textContent=err.message}
};
async function startBackup(removals){$('#backup-error').textContent='';try{backup=await api('/api/admin/backup/run',{removals});renderBackup();loadBackup()}catch(err){$('#backup-error').textContent=err.message}}
$('#backup-run').onclick=()=>startBackup(false);
$('#backup-removals').onclick=async()=>{
 if(await askAdmin('backup','Remove files from the backup?','Remove files',
  'Files that are no longer in the album will also be removed from the backup. Continue only if you deleted them on purpose.',{danger:true}))startBackup(true);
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
 if(v('password')!==v('repeat'))return formError(f,'The two new passwords do not match');
 try{await api('/api/admin/accounts/password',{current:v('current'),password:v('password')});f.reset();toast('Password changed');await load()}catch(err){formError(f,err.message)}
};
$('#account-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target,v=n=>f.elements[n].value;formError(f,'');
 if(v('password')!==v('repeat'))return formError(f,'The two passwords do not match');
 try{const r=await api('/api/admin/accounts/add',{name:v('name'),password:v('password'),current:v('current')});const name=v('name').trim();f.reset();
  if(r.signedOut){byName=true;$('#admin-login').elements.name.value=name;return showLogin('Your account is created. Sign in with your name and new password.')}
  toast('Administrator added');await load()}catch(err){formError(f,err.message)}
};
$('#accounts-list').addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-account-remove]');if(!b)return;
 const name=b.closest('.account').dataset.account;
 const result=await askAdmin('accounts',`Remove the administrator “${name}”?`,'Remove administrator',
  'This person will no longer be able to sign in to the admin page. To confirm, enter your current password.',
  {danger:true,password:true,submit:current=>api('/api/admin/accounts/remove',{name,current})});
 if(!result)return;
 if(result.signedOut)return showLogin('You removed your own account.');
 toast('Administrator removed');await load();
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
  ['Check and correct',['training','turns','dates']],
  ['Manage the album',['settings','accounts','history','limits']],
  ['Restore and protect',['removed','backup','hidden']]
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
 const review={key:'review',title:'Check photo privacy',description:'Decide whether flagged photos should be visible in the album.',amount:privacy,action:'Check photos'};
 const heldTask={key:'held',title:'Sort imports',description:'Check names, dates, documents, screenshots, private photos and videos.',amount:uploads,action:'Review uploads'};
 const add={key:'upload',title:'Add your first photos',description:'Start with a few photos from one day or trip.',action:'Add photos'};
 const setup={key:'members',title:'Check your family list',description:'Add the people you want to find in photos. Then try a small upload.',action:'Check names'};
 const grouping={key:'series',label:'Start',title:'Group similar photos',description:'Stack repeated shots together. You can always open a stack to see every photo.',action:'See how it works'};
 const questions={key:'series',title:'Review similar photos',description:'Review uncertain groups and choose the photo shown for each stack.',action:'Review groups',amount:groups?.open};
 const busy={key:'series',title:'Grouping photos',description:'You can leave this page while the album compares your photos.',action:'View progress',label:'In progress'};
 const people={key:'people',title:'Quick setup',description:'Start with names from your library. Review a person in up to five short rounds.',action:'View suggestions',label:inbox?.peopleReady?'Setup complete':'Optional'};
 if(inbox?.peopleChecks)Object.assign(people,{title:'Face checks',description:'Check ten faces at a time. Only you can add a name.',action:'Start checking',amount:inbox.peopleChecks,label:''});
 const covers={key:'covers',title:'Choose event covers',description:'Compare a few possible covers per event. Your picks improve the next suggestions.',label:'5 at a time'};
 const discover={key:'discover',title:'People',description:'Browse suggestions, unnamed faces and groups saved for later.',label:globalThis.VideoPeople?.waits(inbox)||'Optional'};
 const backupTask={key:'backup',title:'Back up the album',description:'Keep a second copy of the album on a separate drive.',action:'Check backup'};
 if(!copy)backupTask.label='Not available';
 else if(copy.stalled){backupTask.label='Backup stalled';backupTask.description=stalledBackup(copy)}
 else if(copy.running)backupTask.label='In progress';
 else if(!copy.folder)backupTask.label='Set up';
 else if(copy.last && !copy.last.ok){backupTask.label='Backup failed';backupTask.description=backupFailure(copy.last)}
 else if(drillFailed(copy)){backupTask.label='Restore check failed';backupTask.description=drillSummary(copy)}
 else if(copy.drill?.current&&copy.drill.state==='incomplete'){backupTask.label='Restore check incomplete';backupTask.description=drillSummary(copy)}
 else if(copy.last?.videosMissing?.count){backupTask.label='Videos missing';backupTask.description=missingVideos(copy.last)}
 else if(copy.sameDisk==null&&!copy.container)backupTask.label='Status unavailable';
 else if(copy.sameDisk)backupTask.label='Same drive';
 else if(copy.last?.heldRemovals)backupTask.label='Check files';
 else if(!copy.last)backupTask.label='Waiting';
 else backupTask.label='Last copy saved';
 backupTask.done=!!copy?.folder&&!!copy.last?.ok&&(copy.sameDisk===false||(copy.sameDisk==null&&!!copy.container))&&!copy.running&&!copy.last.heldRemovals&&!copy.last.videosMissing?.count&&!drillFailed(copy)&&!(copy.drill?.current&&copy.drill.state==='incomplete');
 const stack=groups?.progress?.busy?busy:groups?.compact?questions:grouping;
 if(groups?.compact){
  const n=groups.compact.rounds||0;
  const due=groups.compact.newAnswers>=10;
  questions.amount=n>=3?0:Math.min(groups.open,Math.max(0,10-(groups.compact.newAnswers||0)));
  if(due&&n<3)questions.label='Check again';
  if(n>=3)questions.label='Setup complete';
  questions.description=due?'Round complete. Run grouping again to apply your answers.':'Check uncertain groups in three short rounds. Your choices guide the next pass.';
 }
 if(!groups?.available)stack.label='Not available';
 const rows=[];
 if(empty){if(checked){setup.done=true;setup.label='Checked'}rows.push(setup,add)}
 if(!empty && inbox?.people!=null)rows.push(people);
 if(uploads||!empty||!inbox)rows.push(heldTask);
 if(privacy||!inbox)rows.push(review);
 const trips={key:'homes',title:'Photos to decide',description:'Choose where uncertain trip photos belong.',action:'Review trip photos',amount:inbox?.tripQuestions};
 if(inbox?.tripQuestions)rows.push(trips);
 if(!empty && groups?.available!==false)rows.push(stack);
 if(!empty)rows.push(covers);
 if(!empty&&inbox?.people!=null)rows.push(discover);
 rows.push(backupTask);
 const viewAlbum={key:'album',title:'Enjoy your album',description:'There are no waiting uploads or privacy checks. You can come back to organizing whenever you like.',action:'Open album'};
 const missing={key:'refresh',title:'Some counts are missing',description:'Check the connection to your album and try again.',action:'Try again'};
 let next=viewAlbum;
 if(library&&!empty&&inbox?.people>0&&inbox.peopleReady===false)next=people;
 else if(uploads>0)next=heldTask;
 else if(privacy>0)next=review;
 else if(inbox?.tripQuestions>0)next=trips;
 else if(!inbox||!library||inbox.tripQuestionsUnavailable)next=missing;
 else if(empty)next=checked?add:setup;
 else if(inbox.people>0&&inbox.peopleReady!==true)next=people;
 else if(groups?.available && (stack!==questions||questions.amount>0||questions.label==='Check again'))next=stack;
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
  ['Published uploads',c.published],
  ['Permanently removed',-c.purged],
  ['Hidden from the album',-c.hidden],
  ['Only in removed events',-c.removed],
  ['No event found',-c.unlinked],
  ['Other visible photos',c.other],
  ['Distinct visible photos',c.distinct],
  ['Extra appearances in events',c.repeated],
  ['Album total',c.totalPhotos]
 ];
}
$('#photo-counts').addEventListener('toggle',async()=>{
 const panel=$('#photo-counts'),list=$('#photo-count-list'),status=$('#photo-count-status');
 if(!panel.open)return resetPhotoCounts();
 const request=++countRequest;
 status.textContent='Checking photo counts…';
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
  status.textContent=[c.unlinked?'Some published uploads have no event. Check the album before making changes.':'',AdminCounts.videos(summaryLibrary)?'Videos count as photos in this list.':''].filter(Boolean).join(' ');
 }catch(e){
  if(request===countRequest&&panel.open)status.textContent='Could not check the counts. Close and reopen to retry.';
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
 $('#care-totals').textContent=library ? AdminCounts.total(library)+' · '+eventWord(library.totalEvents).replace(String(library.totalEvents),n(library.totalEvents)) : 'Album totals unavailable';
}
function drawOverview(library,inbox,groups,copy){
 summaryPrivacy=inbox?.review??null;
 if(!indexReadyForReview && inbox)inbox={...inbox,people:null,peopleChecks:0};
 const {next,rows,empty}=carePlan(library,inbox,groups,copy,familyChecked||!!window.AlbumSettings?.members?.length);
 if(typeof ShortHome!=='undefined')ShortHome.offer(inbox);
 const n=value=>value.toLocaleString(Locale.locale);
 showAlbumTotals(library);
 $('#care-kicker').textContent=next.key==='album'?'All caught up':empty?'Getting started':'Next step';
 $('#care-action').textContent=next.title;
 $('#care-explain').textContent=next.key==='held'?'These photos and videos are still private. Add the ones you want everyone to see, or set them aside.':next.key==='review'?'Some photos may be private. Check which ones your family can see.':next.description;
 if(next.amount>0)$('#care-kicker').textContent+=' · '+n(next.amount);
 if(next.label==='Optional')$('#care-kicker').textContent=next.label;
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
  const done=task.done||(task.amount===0&&task.label!=='Check again');
  let label=task.label;
  if(task.amount>0)label=task.key==='series'?'Groups · '+n(task.amount):task.key==='held'?'Waiting · '+n(task.amount):photoWord(task.amount).replace(String(task.amount),n(task.amount));
  else if(done&&!label)label=task.key==='series'?'No groups waiting':'Up to date';
  else if('amount' in task&&task.amount==null)label='Not available';
  const urgent=task.amount>0||task===next||task.key==='backup'&&(copy?.stalled||copy?.last?.ok===false);
  row.classList.toggle('done',!!done);
  row.classList.toggle('attention',!!urgent);
  row.innerHTML='<span class="care-symbol"></span><span class="care-description"><strong></strong><small></small></span><span class="care-count"></span><span class="care-chevron" aria-hidden="true"></span>';
  if(icon)row.firstElementChild.append(icon.cloneNode(true));
  row.querySelector('strong').textContent=task.title;
  row.querySelector('small').textContent=task.description;
  row.querySelector('.care-count').textContent=label||'Open';
  list.append(row);
 }
}
const READY_ORDER=['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy'];
const READY_KNOWN=new Set([...READY_ORDER,'callers','archive','faces','videos']);
const CONTAINER_DISK='In Docker the album cannot see which disk this folder is on. Make sure that it is not the disk of the album.';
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
  signIn:{title:'Administrator sign-in',href:'#admin-accounts',action:'Open Administrators',done:'Protected by an administrator password.',needs:'Set up an administrator password.',off:'Off',unknown:'Could not check right now.'},
  secure:{title:'Secure connection',href:'/https-guide.txt',external:true,action:'Open HTTPS guide',done:'Encrypted HTTPS is in use.',needs:point.expires?`Renew the HTTPS certificate by ${fmtDate(point.expires)}. Restart the album after renewal.`:'Open the album over HTTPS to keep passwords private.',off:'Not using HTTPS on this connection.',unknown:'Could not check right now.'},
  callers:{title:'Only callers from home',done:'Could not check right now.',needs:'Could not check right now.',off:'Off',unknown:'In Docker the album cannot be sure that a caller is at home. Never forward its port on the router.'},
  space:{title:'Free disk space',href:'#admin-backup',action:'Open Backup',done:'Enough free space for photos and backups.',needs:'Disk space is running low.',off:'Off',unknown:'Could not check right now.',...(point.id==='space'&&window.AdminSpace?.words(point))},
  backupDisk:{title:'Backup on another disk',href:'#admin-backup',action:'Open Backup',offHref:'#admin-backup',offAction:'Open Backup',done:'Backups are stored on a separate disk.',needs:point.missingVideos?`Videos that do not fit on the backup disk: ${n(point.missingVideos)}. Space missing: ${size(point.missingSpace)}. Choose a larger disk.`:'Choose a backup folder on another disk.',off:'Backups are switched off.',unknown:point.container?CONTAINER_DISK:'Could not check right now.'},
  restoreCheck:{title:'Last restore check',href:'#admin-backup',action:'Open Backup',done:point.at?`Last checked: ${fmtDate(point.at)}`:'The latest backup passed its restore check.',needs:point.at?`Check needed. Last checked: ${fmtDate(point.at)}`:'Run a restore check on the latest backup.',off:'No backup to check yet.',unknown:'Could not check right now.'},
  waiting:{title:'Files still waiting',href:'#admin-held',action:'Open Sort imports',done:'No uploaded files are waiting to finish.',needs:typeof point.count==='number'?`Files not safely in the album yet: ${n(point.count)}`:'Some uploaded files have not finished yet.',off:'Off',unknown:'Could not check right now.'},
  originals:{title:'Missing originals',href:'#admin-backup',action:'Open Backup',done:'Every published upload has its original stored.',needs:typeof point.count==='number'?`Published uploads missing an original: ${n(point.count)}`:'Some published uploads are missing their original file.',off:'Off',unknown:'Could not check right now.'},
  archive:{title:'Unreadable archive pictures',href:'#admin-backup',action:'Open Backup',done:'Every archive picture can be compared with new uploads.',needs:point.waiting?`New uploads are waiting. Archive pictures that cannot be read: ${n(point.count||0)}. The picture folder may be missing: connect its disk or restore the folder. The album looks again every minute.`:typeof point.count==='number'?`Pictures skipped: ${n(point.count)}. New copies of them cannot be recognised. Restore the picture files from a backup, then restart the album.`:'Some archive pictures could not be read, so new copies of them cannot be recognised.',off:'Off',unknown:'Could not check right now.'},
  documents:{title:'Document and screenshot check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for documents and screenshots.',needs:'Unavailable. Check that Tesseract with English data runs on this computer, then restart the album.',off:'Missing. Install Tesseract with English data and restart the album.',unknown:'Not verified yet. Check uploads for private papers yourself until verified.'},
  privacy:{title:'Private content check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for private content.',needs:'Unavailable. Run setup_readers.py to repair the private content reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Run setup_readers.py or check uploads yourself until verified.'},
  faces:{title:'Face recognition',href:'#admin-training',action:'Open Training',done:'Active. Reads faces locally and suggests family members.',needs:'Unavailable. Run setup_readers.py to repair the face reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Check the face reader setup and restart the album.'}
 };
 return point.id==='videos'?VideoReady.words(point):entries[point.id];
}
function drawReady(payload){
 const section=$('#care-ready'),list=$('#care-ready-list');
 if(!section||!list)return;
 const points=normalizeReady(payload);
 list.replaceChildren();
 if(!points){section.hidden=true;return}
 const badges={done:'Done',needs:'Needs you',off:'Off',unknown:'Unknown'};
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
  `<a href="${i?'#admin-pets':'?people=results'}">${i?'Pets':'People'} · ${scanSummary(s)}</a>`:'').join('');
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
 review:'No photos are waiting for a privacy check.',
 held:'No uploads are waiting for review.',
 removed:'There are no removed events.',
 series:'Similar photo review is unavailable.',
 stacks:'Stacks are unavailable.',
 homes:'Homes and trips settings are unavailable on this server version.',
 dates:'Date editing is unavailable on this server version.',
 training:'Training is unavailable on this server version.'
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
   <div><button class="text-button" data-rename>Edit track</button><button class="text-button" data-remove>Delete track</button></div>
  </div>
  <form class="track-fields" hidden>
   <label>Track title<input name="title" type="text" maxlength="120" value="${esc(t.title)}" required></label>
   <label>Artist (optional)<input name="artist" type="text" maxlength="120" value="${esc(t.artist)}"></label>
   <button class="primary">Save changes</button>
   <button type="button" class="text-button" data-cancel>Cancel</button>
  </form>
  <p class="track-error" role="alert" hidden></p>
 </article>`;
}
async function loadMusic(version){
 const {tracks}=await api('/api/admin/music',undefined,tabSignal());
 if(navigation!==version)return;
 $('#music-list').innerHTML=tracks.map(trackRow).join('')||'<p class="muted">No tracks yet. Add one above to use in highlights.</p>';
}
function trackLabels(form){
 return {title:form.elements.title.value.trim(),artist:form.elements.artist.value.trim()};
}
async function musicWrite(path,body,notice,row){
 const version=navigation,scope=row||$('#music-add'),note=row?row.querySelector('.track-error'):$('#music-status');
 if(scope.getAttribute('aria-busy')==='true')return;
 scope.setAttribute('aria-busy','true');
 scope.querySelectorAll('button,input').forEach(el=>el.disabled=true);
 note.hidden=false;note.textContent=row?'':'Checking audio…';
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
  if(!$('#music-list').children.length)$('#music-list').innerHTML='<p class="muted">No tracks yet. Add one above to use in highlights.</p>';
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
 if(!file||!file.size||file.size>50*1024*1024){$('#music-status').textContent='Choose an audio file up to 50 MB';return}
 const data=new FormData();
 data.append('file',file,'audio');
 for(const [key,value] of Object.entries(trackLabels(form)))data.append(key,value);
 musicWrite('',data,'Track added');
};
$('#music-list').addEventListener('play',event=>{
 for(const audio of $('#music-list').querySelectorAll('audio'))if(audio!==event.target)audio.pause();
},true);
$('#music-list').addEventListener('error',event=>{
 const note=event.target.closest('[data-track]')?.querySelector('.track-error');
 if(note){note.hidden=false;note.textContent='Audio failed to play. Try a different format.'}
},true);
$('#music-list').onsubmit=event=>{
 event.preventDefault();
 const row=event.target.closest('[data-track]');
 musicWrite('/'+row.dataset.track,trackLabels(event.target),'Track saved',row);
};
$('#music-list').onclick=async event=>{
 const button=event.target.closest('button'),row=button?.closest('[data-track]');
 if(!row)return;
 const form=row.querySelector('form');
 if(button.hasAttribute('data-rename')){form.hidden=false;form.elements.title.focus()}
 if(button.hasAttribute('data-cancel')){form.reset();form.hidden=true;row.querySelector('[data-rename]').focus()}
 if(button.hasAttribute('data-remove')&&await askAdmin('music','Delete track?','Delete track',
  row.querySelector('h3').textContent+' · '+'Draft highlights will lose this track. This cannot be undone.',{danger:true})){
  if(row.isConnected)musicWrite('/'+row.dataset.track+'/delete',{},'Track deleted',row);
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
 extra.innerHTML='<summary>Dates, music, playback and titles</summary>';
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
 const text=activeTool==='music'?'Leaving clears the selected audio file and unsaved track details.':
  activeTool==='homes'?'Leaving discards changes to home places and grouping rules. Only applied changes are saved.':
  'Leaving discards unsaved album text and theme changes.';
 return askAdmin(activeTool,'Discard unsaved changes?','Discard changes',text,{danger:true});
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
 return askAdmin('highlights','Discard unsaved highlight settings?','Discard changes',
  'Cancel to finish the draft first. Leaving discards your unsaved selection and playlist.',{danger:true});
}
async function leaveProfiles(){
 if(activeTool!=='members'||!editingFamily)return true;
 const discard=await askAdmin('members','Discard unsaved profile changes?','Discard changes','Cancel to stay here and save the family list.',{danger:true});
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
  if(key==='overview'){view.hidden=false;message('')}else{view.hidden=true;message('Opening…')}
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
 $('#people-capability').textContent=indexReadyForReview?'Index installed':face==='ready'?'Active':face==='off'?'Off':face==='empty'?'No faces indexed':'Status unavailable';
 $('#screen-capability').textContent=gate==='configured'?'Active':gate==='incomplete'?'Setup incomplete. Uploads stay in private review.':gate==='off'?'Off':'Status unavailable';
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
  if(focus && series?.series[0]?.id!==focus)toast('This pair has already changed.');
  $('#sign-in-hint').hidden = true;
  $('#admin-login').hidden = true;
  $('#admin-workspace').hidden = false;
  $('#admin-logout').hidden = false;
  $('#admin-status').textContent = widerReview
   ? 'Wider review. All frames start selected. Unselect any you want to hide, then confirm.'
   : 'Select the frames to keep, then confirm.';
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
// "Stacks of similar photos": the album shows one photo of a stack. A click on another photo shows that one instead.
let stacks=null;
const stackMark='<strong>Shown in the album</strong>';
function stackLink(stack){
 if(!stack.event)return '';
 const source=document.referrer?new URL(document.referrer):null;
 const fromAlbum=source&&source.origin===location.origin&&['/','/index.html','/uk.html'].includes(source.pathname)&&reviewParams.get('stack')===stack.id;
 const year=String(stack.year||(fromAlbum&&source.searchParams.get('year'))||stack.date||'').slice(0,4);
 return '<a class="stack-event" href="'+esc(eventReturnLink(/^\d{4}$/.test(year)?year:'unknown',stack.event))+'">Open this event</a>';
}
function stackCard(s){return `<div class="stack-row" data-stack="${esc(s.id)}"><p class="muted">${esc(fmt(s.date))} · ${esc(Locale.content(s.eventTitle)||'Untitled')} ${stackLink(s)}</p><div class="stack-frames">${s.photos.map(p=>`<button type="button" class="stack-frame${p.shown?' shown':''}" data-photo="${esc(p.id)}"><img loading="lazy" decoding="async" src="${esc(p.preview)}" alt="">${p.seconds===undefined?'':AlbumVideo.badge({media:'video',seconds:p.seconds},true)}${p.shown?stackMark:''}</button>`).join('')}</div><div class="stack-acts"><button type="button" class="text-button" data-stack-act="separate">Show all separately</button><button type="button" class="text-button" data-stack-act="hide">Hide the others</button></div></div>`}
function renderStacks(append){
 $('#admin-stacks').hidden=!stacks.available;$('#stacks-undo').hidden=!stacks.last;
 $('#stacks-status').textContent=stacks.total?`Stacks now: ${stacks.total}. Photos behind a shown one: ${stacks.tucked}.`:'No stacks yet.';
 const html=stacks.stacks.map(stackCard).join('');if(append)$('#stacks-list').insertAdjacentHTML('beforeend',html);else $('#stacks-list').innerHTML=html;
 $('#stacks-more').hidden=stacks.offset+stacks.stacks.length>=stacks.total;
}
async function loadStacks(offset=0){
 const version=navigation;
 let next;
 const stackFocus=reviewParams.get('stack')||'';
 try{next=await api('/api/admin/stacks?offset='+offset+(stackFocus?'&focus='+encodeURIComponent(stackFocus):''),undefined,tabSignal())}
 catch(err){if(isAbortError(err)||version!==navigation)return;if(err.status!==404)throw err;next={available:false,total:0,tucked:0,offset:0,stacks:[]}}
 if(version!==navigation)return;
 stacks=next;
 renderStacks(offset>0);
}
$('#stacks-more').onclick=()=>loadStacks(stacks.offset+stacks.stacks.length).catch(err=>toast(err.message));
let compactBusy=false;
async function compactScenes(resume=false,learn=false){
 if(compactBusy||eventReview)return;
 if(!learn&&!resume&&!await askAdmin('series','Group similar photos across all years?','Group similar photos',
  'Originals stay in expandable stacks. After ten answers or the last group, the album learns and checks again.'))return;
 compactBusy=true;
 const run=$('#series-compact'),now=$('#stacks-run'),box=$('#series-current');
 run.disabled=now.disabled=true;box.inert=true;
 try{
  let r=await api('/api/admin/stacks/compact',resume?undefined:{});
  while(r.busy){
   $('#series-status').textContent=`Comparing scenes · ${r.events} / ${r.total||'…'}`;
   await new Promise(resolve=>setTimeout(resolve,1500));
   r=await api('/api/admin/stacks/compact');
  }
  if(!r.ok)throw Error(r.stale?'The album changed. Run again to include the latest edits.':'Could not finish comparing scenes. Try again.');
  if(activeTool==='series')await loadSeries();else if(activeTool==='stacks')await loadStacks();
  const msg=Number.isInteger(r.collapsed)?`Collapsed ${r.collapsed}, separated ${r.separated||0}, unchanged ${r.unchanged||0}`:`Fewer covers · ${r.tucked}`;
  toast(msg);
 }catch(err){$('#series-status').textContent=err.message;toast(err.message)}
 finally{compactBusy=false;box.inert=false;run.disabled=now.disabled=false}
}
$('#series-training-link')?.addEventListener('click',()=>{
 pendingTrainingModule='series';
 if(location.hash==='#admin-training')loadTraining();
 else location.hash='#admin-training';
});
$('#series-compact').onclick=()=>compactScenes();
$('#stacks-run').onclick=()=>compactScenes();
function stacksUndoText(r){
 const parts=[`Stacks opened: ${r.removed||0}`];
 if(Number.isInteger(r?.restored)&&r.restored>0)parts.push(`Earlier stacks restored: ${r.restored}`);
 const skipped=Array.isArray(r?.skipped)?r.skipped:[];
 if(skipped.length){
  const count=reason=>skipped.filter(x=>x&&x.reason===reason).length;
  const reasons=[];
  const later=count('laterEdit'),undone=count('laterUndo'),changed=skipped.length-later-undone;
  if(later)reasons.push(`changed later by a person: ${later}`);
  if(undone)reasons.push(`already changed back when a newer run was undone: ${undone}`);
  if(changed)reasons.push(`changed since this run: ${changed}`);
  parts.push(`Left as they are: ${skipped.length} (${reasons.join(' · ')})`);
 }
 return parts.join(' · ');
}
async function undoLastStacksRun(){
 if(!stacks.last||!await askAdmin('stacks','Undo the last automatic run?','Undo grouping',
  `Stacks from this run (${stacks.last.stacks}) will be undone. Earlier stacks come back as they were, and photos that were separate show separately again. Groups changed later stay as they are. Nothing will be hidden or deleted.`))return;
 try{const r=await api('/api/admin/stacks/undo',{batch:stacks.last.batch});toast(stacksUndoText(r));await loadStacks()}catch(err){toast(err.message)}
}
$('#stacks-undo').onclick=undoLastStacksRun;
$('#stacks-list').addEventListener('click',async ev=>{
 const row=ev.target.closest('.stack-row');if(!row)return;const frame=ev.target.closest('.stack-frame'),act=ev.target.closest('[data-stack-act]');
 try{
  if(act){
   const hide=act.dataset.stackAct==='hide';
   if(hide&&!await askAdmin('stacks','Hide the other photos in this stack?','Hide the others',
    'Only the cover will stay visible. You can restore the other photos later from Hidden photos and videos.'))return;
   await api('/api/admin/stacks/decide',{stack:row.dataset.stack,action:act.dataset.stackAct});row.remove();
   toast(hide?'The other photos are hidden.':'These photos now show separately.');await loadStacks();
  }else if(frame&&!frame.classList.contains('shown')){
   await api('/api/admin/stacks/cover',{stack:row.dataset.stack,photo:frame.dataset.photo});
   for(const f of row.querySelectorAll('.stack-frame')){f.classList.toggle('shown',f===frame);f.querySelector('strong')?.remove()}
   frame.insertAdjacentHTML('beforeend',stackMark);
  }
 }catch(err){toast(err.message)}
});
$('#admin-login').onsubmit=async ev=>{ev.preventDefault();const f=ev.target;$('#login-error').textContent='';try{await api('/api/admin/login',byName?{name:f.elements.name.value,password:f.elements.password.value}:{password:f.elements.password.value});f.elements.password.value='';await load()}catch(err){$('#login-error').textContent=err.message}};
$('#admin-logout').onclick=async()=>{
 if(!await discardTurns()||!await leaveProfiles()||!await leaveHighlight()||!await leaveForm())return;
 try{await api('/api/admin/logout',{});showLogin('You are signed out.')}
 catch{showLogin('Could not confirm sign-out. Reconnect and try signing out again.')}
};
api('/api/health').then(data=>{
 const label=$('#album-version');
 if(label && typeof data.version==='string' && Number.isInteger(data.schema)){
  label.textContent='Our Days · '+data.version+' · '+'Database version'+' '+data.schema;
  label.hidden=false;
 }
}).catch(()=>{});
(async()=>{try{const s=await api('/api/admin/session');byName=s.accounts;if(s.setup){showSetup();return}if(!s.configured){$('#admin-status').textContent='Administrator sign-in is not set up yet. Ask the person who installed the album to create an administrator.';return}if(s.authenticated)await load();else showLogin()}catch(err){$('#admin-status').textContent=err.status===404?'This page will work once the service on the home server is updated.':err.message}})();
$('#admin-removed-list').addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-restore-removed]');if(!b)return;
 const s=b.closest('[data-removed]'),id=s.dataset.removed;
 if(!await askAdmin('removed',`Restore “${s.querySelector('h3').textContent}”?`,'Restore event',
  'Everyone will see this event again. Hidden photos and videos inside it stay hidden.'))return;
 b.disabled=true;try{await api('/api/admin/restore-removed-event',{event:id,confirm:id});toast('Event returned to the album');await load()}catch(err){toast(err.message);b.disabled=false}});

