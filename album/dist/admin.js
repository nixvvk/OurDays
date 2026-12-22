'use strict';
/* Admin page: photos that need review, hidden photos, removed events, settings, family and administrators. Written in English; build_locales.py writes the Ukrainian copy (admin.uk.js) with locales/uk-admin.tsv. Stored titles and places go through Locale.content. */
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const fmt=d=>d?new Date(d.slice(0,10)+'T12:00:00').toLocaleDateString(Locale.locale,{day:'numeric',month:'long',year:'numeric'}):'';
const actions={'highlight-unpublish':'Hid a highlight from the family','highlight-undo':'Undid a highlight change',
 'highlight-approve':'Approved a highlight for the family','homes-place':'Placed trip photos','trip-later':'Deferred a trip photo','trip-later-undo':'Undid a trip choice','hide-import':'Hid photos from an import','undo-import':'Returned photos from a hidden import','import-retry':'Retried blocked import placement','import-dismiss':'Dismissed blocked import','homes-apply':'Updated homes and grouping rules','homes-undo':'Undid grouping change','dates-apply':'Changed photo dates','dates-undo':'Undid photo date change','event-cover':'Chose an event cover','event-cover-undo':'Undid an event cover choice','scene-auto':'Automatic scene grouping','scene-undo':'Undid scene grouping','held-many':'Held photos added to the album','person-advance':'Started the next round of face review','person-reject':'Ruled out a suggested name','person-confirm':'Confirmed selected faces','person-dismiss':'Set aside selected faces','person-later':'Postponed a group of faces','person-reopen':'Reopened selected faces','person-undo':'Undid a people decision','stack-auto':'Stacked similar photos automatically','stack-relink':'Put stacks back with their moved photos','backup-folder':'Backup folder changed','backup-run':'Backup started by hand','held-dismiss':'Held uploads set aside','video-allow':'Allowed a held video','video-dismiss':'Set a held video aside','held-stack':'Held frames added behind their photos','held-add':'Held photo added to the album','held-undo':'Undid a step on held uploads','stack-cover':'Chose the photo a stack shows','stack-undo':'Undid an automatic stacking run','series-undo':'Undid series decision','series-different':'Different moments',login:'Signed in',logout:'Signed out','login-failed':'Wrong password',restore:'Returned to the album',delete:'Deleted for good','restore-removed-event':'Event restored',settings:'Settings changed',members:'Family changed','admin-added':'Administrator added','admin-removed':'Administrator removed','password-changed':'Password changed','settings-reset':'Settings reset to the original','review-hide':'Reviewed: hidden','review-keep':'Reviewed: kept in the album','series-scan':'Looked for series, new found','series-hide':'Series: frame hidden','series-return':'Series: frame returned','series-keep':'Series: all frames kept','series-skip':'Series skipped'};
const settingNames={title:'Album name',caption:'Caption under the name',uploadNote:'Upload page note',festive:'Festive decoration',design:'Album design'},languageNames={ru:'Russian',en:'English',uk:'Українська'};
const actionName=l=>l.action==='delete'&&l.kind==='album'?'Hidden for good (archive)':actions[l.action]||l.action;
// How the service's log wording for family changes is shown (the Ukrainian copy translates these).
const logWords=['Added: ','Removed: ','Changed: ','Order of people'];
let data=null,events=new Map(),tabRequest=null;const picked=new Set();
const isAbortError=err=>!!(err&&(err.name==='AbortError'||err.code===20));
function tabSignal(){return tabRequest?.signal}
async function api(path,body,signal){
 if(body&&typeof body==='object'&&!Array.isArray(body)&&Object.keys(body).length===1&&body.signal&&typeof body.signal.aborted==='boolean'){
  signal=body.signal;body=undefined;
 }
 const r=await fetch(path,body===undefined?{cache:'no-store',credentials:'same-origin',signal}:{method:'POST',cache:'no-store',credentials:'same-origin',...(typeof FormData!=='undefined'&&body instanceof FormData?{body}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 let d={};try{d=await r.json()}catch{}
 if(r.status===401&&!path.endsWith('/login')){showLogin('Your session has ended. Please sign in again.');throw Error('Sign-in needed')}
 if(!r.ok)throw Object.assign(Error(Locale.error(d.error)||'The request failed'),{status:r.status,body:d,retryAfter:r.headers?.get?.('Retry-After')});return d;
}
function clearUndoToast(){
 const action=$('#toast button');
 if(action?.remove){action.remove();$('#toast').classList.remove('show')}
}
function toast(text,label,undo){
 const t=$('#toast');t.textContent=text;t.classList.add('show');clearTimeout(toast.timer);
 if(undo){
  const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=undo;t.append(b);
 }
 toast.timer=setTimeout(()=>{t.classList.remove('show');if(undo)t.replaceChildren()},undo?8500:3500);
}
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
 family=null;correctionUndo=null;editingFamily=false;
 const correction=$('#family-correction');
 if(correction){
  correction.hidden=true;correction.open=false;
  for(const field of correction.querySelectorAll('select,button,#correction-preview,#correction-error')){
   field.onchange=field.onclick=null;
   if(field.tagName!=='BUTTON')field.replaceChildren();
  }
 }
 clearTimeout(importPoll);importSession++;processingFailures=[];renderRunProgress([]);renderProcessing(null);
 clearTimeout(refreshTimer);clearTimeout(renderBackup.timer);clearTimeout(overviewScanTimer);
 savedForm=null;peopleResume=null;resetPeople();seatPeople(false);heldChecked.clear();heldSelected.clear();heldPeople.clear();reviewPicked.clear();picked.clear();hiddenReason='all';$('#hidden-filters').replaceChildren();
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
 resetTripQueue();homesState=null;clearHomesPreview();$('#homes-undo').hidden=true;resetTripNames();tripNamesUndo=null;$('#trip-names-undo').hidden=true;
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
const photoWord=n=>Locale.count(n,'photo'),eventWord=n=>Locale.count(n,'event');
// Date and place under a photo in People and Pets, so an admin can tell similar photos apart.
const photoMeta=(date,place,datePrecision)=>fmtPhotoDate({date,datePrecision})+' · '+(place?Locale.content(place):'Place unknown');
// A close, a navigation or an expired session always cancels the question.
// Only an explicit submit can run an action. Keep sensitive errors in the dialog.
function askAdmin(tool,title,action,text,{danger=false,preview='',password=false,submit}={}){
 const dialog=$('#admin-confirm'),section=tools.get(tool==='stacks'?'series':tool);
 if(dialog.open||dialog.onclose)return Promise.resolve(false);
 const epoch=navigation,form=dialog.querySelector('form'),input=form.elements.current;
 const ok=$('#confirm-ok'),cancel=$('#confirm-cancel'),close=$('#confirm-close');
 const image=$('#confirm-image'),error=$('#confirm-error');
 dialog.dataset.tool=tool;
 dialog.classList.toggle('destructive',danger);
 dialog.querySelector('.care-symbol').replaceChildren(section.querySelector('svg').cloneNode(true));
 $('#confirm-section').textContent=(section.querySelector('span')||section).textContent.trim();
 $('#confirm-title').textContent=title;
 $('#confirm-text').textContent=text;
 ok.textContent=action;
 input.disabled=$('#confirm-password').hidden=!password;
 image.hidden=!preview;
 if(preview)image.src=preview;
 let result=false;
 function busy(on){
  ok.disabled=cancel.disabled=close.disabled=on;
  input.readOnly=on;
  form.setAttribute('aria-busy',String(on));
 }
 return new Promise(resolve=>{
  close.onclick=cancel.onclick=()=>dialog.close();
  dialog.oncancel=ev=>{if(ok.disabled)ev.preventDefault()};
  dialog.onclose=()=>{
   dialog.onclose=dialog.oncancel=form.onsubmit=close.onclick=cancel.onclick=null;
   busy(false);
   input.value='';input.disabled=true;
   image.removeAttribute('src');
   $('#confirm-title').textContent=$('#confirm-text').textContent=error.textContent='';
   resolve(epoch===navigation?result:false);
  };
  form.onsubmit=async ev=>{
   ev.preventDefault();
   if(ev.submitter!==ok||ok.disabled||!dialog.open)return;
   if(epoch!==navigation)return dialog.close();
   busy(true);
   error.textContent='';
   try{
    result=submit?await submit(input.value):true;
    if(dialog.open)dialog.close();
   }catch(err){
    if(!dialog.open)return;
    busy(false);
    error.textContent=err.message;
    if(password){input.value='';input.focus()}else ok.focus();
    error.scrollIntoView?.({block:'nearest'});
   }
  };
  dialog.showModal();
  dialog.querySelector('.confirm-content').scrollTop=0;
 });
}
let hiddenReason='all';
const reasonNames={manual:'Hidden by hand',documents:'Documents',nudity:'Privacy check',series:'Similar photos',import:'Import',unknown:'Reason not recorded'};
const restoreScope='Returning a photo here clears all reasons for hiding it. Everyone with album access can see it again.';
function reasonsOf(photo){
 const known=(photo.reasons||[]).filter(key=>Object.hasOwn(reasonNames,key));
 return known.length?[...new Set(known)]:['unknown'];
}
function hiddenView(years,filter){
 const counts=new Map([['all',0]]),seen=new Set(),shown=[];
 for(const year of years){
  const events=[];
  let total=0;
  for(const event of year.events){
   const photos=event.photos.filter(photo=>{
    if(seen.has(photo.id))return false;
    seen.add(photo.id);
    const reasons=reasonsOf(photo);
    for(const key of ['all',...reasons])counts.set(key,(counts.get(key)||0)+1);
    return filter==='all'||reasons.includes(filter);
   });
   if(photos.length)events.push({...event,photos});
   total+=photos.length;
  }
  if(total)shown.push({...year,photos:total,events});
 }
 return {counts,shown};
}
function reasonLine(photo){
 const reasons=reasonsOf(photo).map(key=>reasonNames[key]).join(' · ');
 const details=(photo.holds||[]).map(hold=>[reasonNames[hold.reason],hold.source,hold.at&&fmt(hold.at)].filter(Boolean).map(esc).join(' · '));
 return details.length?'<details class="hold-details"><summary>'+esc(reasons)+'</summary>'+details.join('<br>')+'</details>':'<small>'+esc(reasons)+'</small>';
}
$('#hidden-filters').addEventListener('click',event=>{
 const key=event.target.closest('[data-reason]')?.dataset.reason;
 if(!key||key===hiddenReason)return;
 hiddenReason=key;picked.clear();$('#admin-years').replaceChildren();render();
 $('#hidden-filters [aria-pressed="true"]')?.focus({preventScroll:true});
});
function activityLink(action){
 const target={'highlight-unpublish':'highlights','highlight-undo':'highlights','highlight-approve':'highlights',
  'homes-place':'homes','trip-later':'homes','homes-edit':'homes','dates-apply':'dates',
  'event-cover':'covers','stack-auto':'stacks','stack-cover':'stacks','series-different':'series',
  'person-confirm':'people','person-reject':'people','person-later':'people','held-add':'held','held-many':'held',
  'backup-run':'backup','backup-folder':'backup',settings:'settings',members:'members'}[action];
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
 $('#admin-summary').textContent=data.total?`Hidden now: ${photoWord(data.total)}. Events with hidden photos: ${events.size}.`:'There are no hidden photos.';
 $('#admin-pending').hidden=!data.albumDeletionsPending;
 $('#admin-pending').innerHTML=`Hidden for good from the original archive: ${photoWord(data.albumDeletionsPending)}. They are not in the album and cannot be returned, but their files are still on the server: deleting archive files is not set up yet. <a href="/api/admin/album-deletions" download>List of these photo IDs</a>`;
 const {counts,shown}=hiddenView(data.years,hiddenReason);
 $('#hidden-filters').innerHTML=['all',...Object.keys(reasonNames)].filter(key=>counts.has(key)||key===hiddenReason).map(key=>`<button type="button" aria-pressed="${hiddenReason===key}" data-reason="${key}">${esc(key==='all'?'All':reasonNames[key])} <b>${counts.get(key)||0}</b></button>`).join('');
 $('#hidden-options').hidden=!data.total;
 if(!shown.length&&data.total)$('#admin-summary').textContent='No photos match this reason.';
 const listed=new Set(shown.flatMap(y=>y.events.flatMap(e=>e.photos.map(p=>p.id))));for(const id of [...picked])if(!listed.has(id))picked.delete(id);
 // Keep the years the admin has open, and the place on the page, across the reload that follows every action.
 const seen=$('#admin-years').children.length>0,open=new Set([...document.querySelectorAll('.admin-year[open]')].map(d=>d.dataset.year)),top=scrollY;
 $('#admin-years').innerHTML=shown.map((y,i)=>`<details class="admin-year" data-year="${esc(y.year)}" ${(seen?open.has(String(y.year)):i===0)?'open':''}><summary>${esc(y.year)}<small>${photoWord(y.photos)} · ${eventWord(y.events.length)}</small></summary>${y.events.map(e=>`<section class="admin-event" data-event="${esc(e.id)}"><div class="admin-event-head"><h3>${esc(Locale.content(e.title)||'Untitled')}</h3>${e.photos.length>1?`<button type="button" class="text-button" data-pick-event>Select all photos</button>${hiddenReason==='all'?`<button type="button" class="admin-restore" data-act="restore-event">Return all (${e.photos.length})</button>`:''}`:''}</div><p>${esc(fmt(e.start))}${e.end&&e.end!==e.start?' — '+esc(fmt(e.end)):''}${e.place?' · '+esc(Locale.content(e.place)):''}${e.deleted?' · the whole event was removed':''}</p><div class="admin-grid">${e.photos.map(p=>`<article class="admin-photo${picked.has(p.id)?' picked':''}" data-photo="${esc(p.id)}" data-event="${esc(e.id)}"><label class="admin-pick"><input type="checkbox" data-pick ${picked.has(p.id)?'checked':''} aria-label="Select this photo, ${esc(fmt(p.date))}"></label><img loading="lazy" decoding="async" src="${esc(p.thumb)}" alt="Hidden photo, ${esc(fmt(p.date))}"><div class="admin-photo-body"><small>${esc(fmt(p.date))} · ${p.kind==='upload'?'Uploaded photo':'Archive photo'}</small>${reasonLine(p)}<button type="button" class="admin-restore" data-act="restore">Return to album</button><button type="button" class="admin-delete" data-act="delete">${p.kind==='upload'?'Delete for good':'Hide for good'}</button></div></article>`).join('')}</div></section>`).join('')}</details>`).join('');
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
 const heading={receiving:'Receiving an import',processing:'Checking imported photos',complete:'File checks complete',attention:'Import needs attention'}[run.state];
 if(!heading)return '';
 const counts=run.state==='complete'||run.state==='attention';
 const detail=counts?
  `Added ${Number(run.added)} · Already here ${Number(run.alreadyInAlbum)} · Awaiting review ${Number(run.waiting)} · Failed ${Number(run.failed)}`:
  `Photos checked ${Number(run.checked)} / ${Number(run.total)}`;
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
 if(p.receiving)return 'Receiving photos';
 if(p.checking||p.placing)return 'Checking and placing photos';
 return 'Organizing the album';
}
function processingNote(p){
 if(p.state==='attention')return 'Check failed jobs in Training or open Activity log.';
 if(p.state==='complete')return p.waitingReview===0?'No photos waiting in Sort imports.':'Photos waiting for a decision stay private. You can review them now.';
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
 box.hidden=!p.received&&!p.waitingReview&&!p.fileErrors&&!stageList.length&&!failures.length&&p.state==='complete';
 $('#processing-title').textContent=processingText(p);
 $('#processing-note').textContent=processingNote(p);
 const outcome=$('#processing-outcome');
 const links=[];
 if(p.waitingReview>0)links.push(`<a href="#admin-held">Sort imports · ${Number(p.waitingReview).toLocaleString(Locale.locale)}</a>`);
 if(p.fileErrors>0)links.push(`<a href="#admin-history">Files with errors across all imports · ${Number(p.fileErrors).toLocaleString(Locale.locale)}</a>`);
 outcome.hidden=!links.length;
 if(outcome.innerHTML!==links.join(''))outcome.innerHTML=links.join('');
 outcome.onclick=ev=>{
  if(ev.target.closest('a')?.getAttribute('href')==='#admin-held'){heldKind='all';heldOffset=0;heldSelected.clear()}
 };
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
 if(failures.length&&activeTool==='overview'&&summaryData&&((summaryData.jobs?.failedJobs??summaryData.jobs?.failed)>0)&&!Array.isArray(summaryData.jobs?.failures)){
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
  return `<div class="held-group import-row" data-import-batch="${esc(imp.batch)}"><p><strong>${esc(who)}</strong><small>${when?esc(when)+' · ':''}${videos?Locale.count(videos,'video'):photoWord(count)}</small></p><div class="import-actions">${imp.undo?`<button type="button" class="text-button" data-import-undo="${esc(imp.undo)}">Undo hiding this import</button>`:(count?`<button type="button" class="admin-delete" data-import-hide="${esc(imp.batch)}">Hide everything from this import</button>`:'')}</div></div>`;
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
  const details=[`To hide: ${count}. You can undo this step or restore them later from Hidden photos.`,shared?`Photos also sent in another import will stay visible: ${shared}.`:''].filter(Boolean).join('\n\n');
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
  rows.push({id:event.id,title,kind:event.shortTrip?'Short trip':event.kind==='trip'?'Trip':'Event',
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
   status.textContent=err.body?.error?.startsWith('Other photos would move too')?
    'Other photos would move too. Preview the grouping changes first.':err.message;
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
function homePlaceLabel(p){const uk=document.documentElement.lang==='uk';return [uk&&p.nameUk||p.name,p.kind==='city'?(uk&&p.regionUk||p.region):'',p.country].filter((v,i,a)=>v&&a.indexOf(v)===i).join(', ')}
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
// "Needs review": proposals from the checks on the home server. Deciding one closes it for good.
const reviewKinds={document:['Possible documents','Looks like a document'],sensitive:['Possibly intimate photos','May be intimate']};
let review=null;const reviewPicked=new Set();
function revealPhoto(card){
 const img=card.querySelector('img[data-src]');if(!img)return;
 img.src=img.dataset.src;img.removeAttribute('data-src');img.hidden=false;
 if(img.parentElement.tagName==='A')img.parentElement.hidden=false;
 card.querySelector('[data-reveal]')?.remove();
}
function renderReview(){
 const kinds=Object.keys(reviewKinds).filter(k=>review.kinds[k]&&review.kinds[k].total);$('#admin-review').hidden=false;$('#review-empty').hidden=!!kinds.length;
 const shown=new Set(kinds.flatMap(k=>review.kinds[k].items.map(p=>k+' '+p.photo)));for(const key of [...reviewPicked])if(!shown.has(key))reviewPicked.delete(key);
 const open=new Set([...document.querySelectorAll('.admin-review-kind[open]')].map(d=>d.dataset.kind)),seen=$('#admin-review-list').children.length>0;
 $('#admin-review-list').innerHTML=kinds.map((k,i)=>{const r=review.kinds[k];return `<details class="admin-year admin-review-kind" data-kind="${k}" ${(seen?open.has(k):i===0)?'open':''}><summary>${reviewKinds[k][0]}<small>${photoWord(r.total)}</small></summary><div class="admin-event-head"><button type="button" class="text-button" data-review-all>Select all shown</button><button type="button" class="admin-delete" data-review-many="hide">Hide selected</button><button type="button" class="admin-restore" data-review-many="keep">Keep selected</button></div>${r.total>r.items.length?`<p class="muted">Shown: ${r.items.length}. More will appear as you review these.</p>`:''}<div class="admin-grid">${r.items.map(p=>{const key=k+' '+p.photo,on=reviewPicked.has(key);return `<article class="admin-photo${on?' picked':''}" data-review="${esc(p.photo)}"><label class="admin-pick"><input type="checkbox" data-pick ${on?'checked':''} aria-label="Select this photo, ${esc(fmt(p.date))}"></label><img loading="lazy" decoding="async" src="${esc(p.thumb)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(p.photo)}/full`)}" tabindex="0" alt="Photo for review, ${esc(fmt(p.date))}"><div class="admin-photo-body"><small>${reviewKinds[k][1]}${p.score==null?'':`: ${Math.round(p.score*100)}%`}</small><small>${esc(fmt(p.date))} · ${esc(Locale.content(p.eventTitle)||'Untitled')}</small><small>${p.hidden?'Hidden now':'In the album now'} · <a href="${esc(p.preview)}" target="_blank" rel="noopener">Open larger</a></small><button type="button" class="admin-delete" data-review-act="hide">${p.hidden?'Keep it hidden':'Hide from the album'}</button><button type="button" class="admin-restore" data-review-act="keep">Keep for this check</button></div></article>`}).join('')}</div></details>`}).join('');
}
const scanApi='/api/admin/privacy-scan';
let scanTimer,scanQuery=0;
function renderScan(result){
 const busy=['running','stopping'].includes(result.state);
 const start=$('#exposure-start'),stop=$('#exposure-stop'),input=$('#exposure-threshold');
 start.hidden=busy;
 start.disabled=!result.available;
 input.disabled=busy||!result.available;
 if(busy)input.value=result.threshold.toFixed(2);
 stop.hidden=!busy;
 stop.disabled=result.state==='stopping';
 const labels={idle:'Ready to check',running:'Checking photos',stopping:'Finishing this photo',stopped:'Check stopped',failed:'Could not finish the check',done:'Check complete'};
 const tried=result.checked+result.errors+result.skipped;
 const progress=$('#exposure-progress');
 progress.hidden=!busy||!result.total;
 progress.max=result.total||1;progress.value=tried;
 const label=result.state==='done'&&(result.errors||result.skipped)?'Check finished with gaps':labels[result.state];
 $('#exposure-status').textContent=label+(result.state==='idle'?'':' · '+tried+' / '+result.total+' · '+'Threshold used ·'+' '+result.threshold.toFixed(2));
 $('#exposure-detail').textContent=result.state==='idle'?'This threshold applies only to this check.':[
  'Checked successfully ·'+' '+result.checked,'Hidden during this check ·'+' '+result.hidden,
  'Skipped after changes ·'+' '+result.skipped,'Could not check ·'+' '+result.errors
 ].join('  ·  ');
 $('#exposure-error').textContent=!result.available?'The local privacy reader is unavailable.':
  (result.errors||result.state==='failed'?'Some photos could not be checked. They may still be visible. Check the reader and run again.':'');
 return busy;
}
async function refreshScan(body,first=false){
 const version=navigation,query=++scanQuery;
 const current=()=>navigation===version&&activeTool==='review'&&query===scanQuery;
 clearTimeout(scanTimer);
 $('#exposure-start').disabled=$('#exposure-stop').disabled=true;
 try{
  const result=await api(scanApi,body,body===undefined?tabSignal():undefined);
  if(!current())return;
  const busy=renderScan(result);
  if(busy)scanTimer=setTimeout(()=>refreshScan(),3000);
  else if(!first)await loadReviewList(version);
 }catch(err){
  if(!isAbortError(err)&&current())$('#exposure-error').textContent=err.message;
 }
}
async function loadReviewList(version){
 let fresh;
 try{fresh=await api('/api/admin/review',undefined,tabSignal())}catch(err){if(isAbortError(err)||version!==navigation)return;if(err.status!==404)throw err;fresh={kinds:{}}}
 if(version!==navigation||activeTool!=='review')return;
 for(const p of fresh.kinds.sensitive?.items||[]){
  if(p.scan&&review?.kinds.sensitive?.items.find(i=>i.photo===p.photo)?.scan!==p.scan)reviewPicked.delete('sensitive '+p.photo);
 }
 review=fresh;renderReview();
}
async function loadReview(){
 const version=navigation;
 await refreshScan(undefined,true);
 if(version===navigation)await loadReviewList(version);
}
$('#exposure-form').onsubmit=async ev=>{
 ev.preventDefault();
 const threshold=Number($('#exposure-threshold').value);
 const ok=await askAdmin('review','Check all visible photos?','Check entire album',
  'Threshold used ·'+' '+threshold.toFixed(2)+'. '+'Each match will disappear from the album and TV until reviewed. Existing hidden photos and import settings stay unchanged.',{danger:true});
 if(ok)await refreshScan({action:'start',confirmed:true,threshold});
};
$('#exposure-stop').onclick=()=>refreshScan({action:'stop'});
$('#exposure-refresh').onclick=()=>loadReview().catch(err=>toast(err.message));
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
function heldEligible(p){return !p.private||heldChecked.has(p.id)}
function privateTab(kind){return ['sensitive','recheck','flagged','unverified'].includes(kind)}
function resumeTab(kind){return kind==='sensitive'||kind==='recheck'}
function renderHeld(){
 heldChecked.clear();
 const c=held.available?held.counts:null;$('#admin-held').hidden=!c||!(held.total||held.last||held.exact);
 if(!c)return;
 const categories={all:'All waiting',...(held.totals?.sensitive!=null?{sensitive:'Private review',unmatched:'Needs details'}:{}),document:'Documents and screenshots',...(held.totals?.ordinary>0?{ordinary:'Likely ordinary photos'}:{})};
 const sortingPrints=heldKind==='prints'||heldKind==='undated';
 if(held.totals?.prints||heldKind==='prints')categories.prints='Old photos';
 if(held.totals?.undated||heldKind==='undated')categories.undated='Other undated photos';
 const guide=$('#held-guidance');
 if(guide){
  guide.hidden=heldKind!=='document'&&!privateTab(heldKind);
  guide.innerHTML=guide.hidden?'':heldKind==='document'?
   'Decide which withheld items belong in the album. <a href="?sort=sensitive#admin-held">Next · Private review</a>':
   'A flag is a suggestion. An incomplete scan means the album could not check that photo. <a href="#admin-review">Check photo privacy</a>';
 }
 $('#held-tabs').hidden=!c.unsure;
 $('#held-tabs').innerHTML=Object.entries(categories).map(([id,label])=>
  `<button type="button" data-import="${esc(id)}" aria-pressed="${id===heldKind}">${label} · ${esc(id==='all'?c.unsure:held.totals[id])}</button>`).join('');
 const more=c.unsure&&!held.totals?.sensitive&&heldKind==='all'? `<button type="button" class="admin-delete held-all" data-held-step="dismiss-unsure">Set aside all waiting photos (${c.unsure})</button>`:'';
 $('#held-groups').innerHTML=heldRecheckPanel()+`<div class="held-group" ${held.exact?'':'hidden'}><p><strong>Exact duplicates skipped · ${held.exact||0}</strong><small>Across all imports. Nothing to decide.</small></p></div>
<div class="held-group" ${c.copy?'':'hidden'}><p><strong>The same picture is already in the album: ${c.copy}</strong><small>Saved or sent twice. Setting them aside changes nothing in the album.</small></p><button type="button" class="admin-restore" data-held-step="dismiss-copies" ${c.copy?'':'disabled'}>Set them aside</button></div>
<div class="held-group" ${c.frame?'':'hidden'}><p><strong>Another frame of a moment the album shows: ${c.frame}</strong><small>Taken within a minute of a photo that is in the album. Each is added behind that photo, with its people and place. The album keeps showing the same photo, and the added frames open from the series sign on it.</small></p><button type="button" class="admin-restore" data-held-step="add-frames" ${c.frame?'':'disabled'}>Add them behind their photos</button></div>
<div class="held-group" ${c.unsure?'':'hidden'}><p>${sortingPrints?'<strong>Old photos</strong><small>Check the pictures before sharing. Only add old family photos. Names and dates are optional. You can add them later in Fix dates.</small>':'<strong>Before adding a photo</strong><small>Check the people, date and privacy of each photo. Similar photos are grouped after import.</small>'}</p>${more}</div>`;
 const last=held.last;$('#held-last').hidden=!last;
 if(last){const what=last.manual?`added to the album · ${esc(last.added)}`:last.added?`added behind their photos: ${esc(last.added)}`:`set aside: ${esc(last.photos)}`;$('#held-last').innerHTML=`Last step, ${esc(new Date(last.at).toLocaleString(Locale.locale))}: ${what}. <button type="button" class="text-button" data-held-undo="${esc(last.batch)}">Undo this step</button>`}
 const archiveLink=$('#name-old-photos');
 if(archiveLink)archiveLink.hidden=!held.last?.added&&!data?.years?.some(y=>String(y.year)==='unknown');
 const labels=heldLabels();
 for(const selected of heldPeople.values())for(const id of selected)if(!labels.has(id))selected.delete(id);
 const grid=$('#held-unsure');
 if(!held.unsure.length){grid.textContent=c.unsure?'Nothing in this category.':'';return}

 grid.innerHTML=heldToolbar(labels)+'<div class="admin-grid held-grid">'+
  held.unsure.map(p=>heldCard(p,p.privacyResult||heldKind)).join('')+'</div>';
 // The mixed private view has one category per photo. Only the chosen tab
 // controls whether the browser loads previews.
 function heldCard(p,heldKind){
  const suggested=(p.suggested||[]).filter(id=>labels.has(id));
  // The admin page shows every photo directly. Only an administrator can open it.
  const covered=false;
  return `<article class="admin-photo held-card" data-held="${esc(p.id)}">
   <label class="admin-pick" ${p.private?'hidden':''}><input type="checkbox" data-held-pick ${p.private?'disabled':''} aria-label="Select waiting photo"></label>
   ${covered?'<button type="button" class="private-reveal" data-reveal>Show private photo</button>':''}
   <a href="${esc(p.full)}" target="_blank" rel="noopener" ${covered?'hidden':''}><img loading="${p.printProof?'eager':'lazy'}" decoding="async" ${covered?'data-src':'src'}="${esc(p.thumb)}" data-full="${esc(p.full)}" tabindex="0" alt="Private upload"></a>
   <div class="admin-photo-body"><small>Private upload · ${esc(fmt(p.date))||'No capture date'}</small>
   ${'sender' in p?`<small class="held-sender">${esc(senderLabel(p.sender))}</small>`:''}
   ${p.printKind?`<strong>${p.printKind==='mono'?'Possible old print · face and black-and-white tones':p.printKind==='sepia'?'Possible old print · face and sepia tones':'Undated photo'}</strong>${p.printProof?'':'<small>Old photos can be shared without a date or names.</small>'}`:p.awaitPeople&&!p.private&&!p.document?'<strong>Imported without names</strong><small>Choose who is here or check suggestions in Confirm people. Until a name is confirmed or verified, this photo stays private.</small>':''}
   ${p.petLabel?`<small>Pet label · ${esc(labels.get(p.petLabel)||'')}</small>`:''}
   ${p.petFound?'<strong class="paper-alert">Pet found by the app</strong>':''}
   ${p.needPeople?'<small>The sender asked for photos with at least two family members</small>':''}
   ${p.screenshot?'<strong class="paper-alert">Looks like a screenshot</strong>':p.document?'<strong class="paper-alert">Looks like a document</strong>':''}${p.private?`<strong class="paper-alert">${held.recheck&&heldKind==='recheck'?'No exposure flagged':held.recheck&&heldKind==='unverified'?'Needs a manual check':p.unavailable?'Privacy check incomplete':'May be intimate'}</strong><small data-private-note>${heldKind==='recheck'?'Review here or resume cleared imports above.':'Review individually before sharing.'}</small><button type="button" class="held-confirm" data-held-confirm hidden>Safe to share · select</button>`:''}
   ${archiveChoice(p)?'<button type="button" class="admin-restore" data-print-document disabled>Add to Old photos</button><small>Rephotographed print? You can leave the year and names unknown.</small>':''}
   ${!p.date&&!p.printProof?'<label>Capture date<input type="date" data-held-date></label>':''}
   ${p.unmapped||suggested.length<(p.suggested||[]).length?'<strong class="paper-alert">Check the library names</strong>':''}
   ${suggested.length?`<small>Names from import · ${suggested.map(id=>esc(labels.get(id))).join(', ')}</small>`:''}
   ${p.printProof?'<details><summary>Tag people (optional)</summary>':'<small>Who should be tagged if you add this?</small>'}
   <div class="held-people" role="group" aria-label="Who is in the photo">${[...labels].map(([id,name])=>
    `<button type="button" class="held-person" data-person="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
   ${p.printProof?'</details>':''}<button type="button" class="admin-restore" data-held-add disabled>${p.printProof?'Add to Old photos':'Add to the album'}</button><button type="button" class="admin-delete" data-held-dismiss>Set aside</button></div></article>`;
 }
}
function heldRecheckPanel(){
 if(!held.totals?.sensitive)return '';
 const counts=held.recheck;
 if(!counts)return `<div class="held-group"><p><strong>Private review</strong><small>Check earlier holds for visible exposure using saved results. Nothing will be shared.</small></p><button class="admin-restore" type="button" data-import="recheck">Recheck private photos</button></div>`;
 const count=resumeTab(heldKind)?(held.resumeParts||[]).reduce((n,p)=>n+p.photos.length,0):0;
 const tabs={recheck:'No exposure flagged',flagged:'Exposure flagged',unverified:'Needs a manual check'};
 return `<div class="held-group"><div><strong>Privacy recheck</strong>
 <small>This check changes nothing. Flagged photos, missing results and previous decisions stay private.</small>
 <div class="people-tabs">${Object.entries(tabs).map(([id,label])=>
  `<button type="button" data-import="${id}" aria-pressed="${id===heldKind}">${label} · ${Number(counts[id])}</button>`).join('')}</div>
 ${count?'<div class="resume-imports"><button type="button" class="primary" data-resume-cleared>Resume cleared imports ('+count+')</button><small>Return all eligible photos with no exposure flagged across all pages. No selection needed. Ready photos will be visible to the family.</small></div><small role="status" id="resume-progress"></small>':
   resumeTab(heldKind)&&counts.recheck?'<small>Only finished imports can resume together. Check the remaining photos individually.</small>':''}
 </div></div>`;
}
async function resumeCleared(){
 const snapshot=held,parts=snapshot?.resumeParts||[];
 const total=parts.reduce((n,p)=>n+p.photos.length,0);
 if(!total||!resumeTab(heldKind))return;
 if(!await askAdmin('held','Resume cleared imports ('+total+')?','Resume import',
   'This includes all pages of finished imports. Ready photos will be visible to the family. The filter can miss exposure. Documents, missing information and unconfirmed names still need review.'))return;
 if(snapshot!==held||!resumeTab(heldKind))return;
 await heldRun(async()=>{
  let done=0,added=0;
  const summary=()=>'Returned to import · '+done+' / '+total+' · '+'Added to album · '+added;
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
   if(snapshot===held)toast('Import paused. Refresh and check the remaining photos. '+summary());
  }finally{
   if(snapshot===held){
    heldOffset=0;
    await load();
   }
  }
 });
}
function heldToolbar(labels){
 const end=held.offset+held.unsure.length,more=held.filtered>end;
 return `<div class="held-pages">
 <button type="button" class="text-button" data-held-page="-1" ${held.offset?'':'disabled'}>Previous page</button>
 <b>${held.offset+1}–${end} / ${held.filtered}</b>
 <button type="button" class="text-button" data-held-page="1" ${more?'':'disabled'}>Next page</button>
 <label>Per page <select data-held-limit>${[24,48,96].map(n=>`<option ${n===held.page?'selected':''}>${n}</option>`).join('')}</select></label></div>
 <div class="held-tools">
 <div><strong aria-live="polite">Selected now: <span id="held-count">0</span></strong>
 <button type="button" class="text-button" data-held-select>Select all eligible</button>
 <button type="button" class="text-button" data-held-clear>Clear selection</button></div>
 <small id="held-explain" aria-live="polite" ${privateTab(heldKind)?'hidden':''}></small>
 ${privateTab(heldKind)?'<small>To select a photo individually, confirm it is safe to share.</small>':''}
 <div class="held-selection" hidden><div class="held-people"><span>In every selected photo</span>
 ${[...labels].map(([id,name])=>`<button type="button" class="held-person" data-held-tag="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
 <div><button type="button" class="admin-restore" data-held-many disabled>${heldKind==='prints'||heldKind==='undated'?'Add to Old photos':'Add selected'}</button>
 ${held.unsure.some(archiveChoice)?'<button type="button" class="admin-restore" data-print-documents disabled>Add to Old photos</button>':''}
 <button type="button" class="admin-delete" data-held-aside>Set aside selected</button>
 <small id="held-missing"></small></div></div></div>`;
}
function updateHeld(){
 const chosen=held.unsure.filter(p=>heldSelected.has(p.id));
 const prints=chosen.length>0&&chosen.every(p=>p.printProof);
 const n=chosen.length,missing=chosen.filter(p=>!p.printProof&&!heldPeople.get(p.id)?.size).length;
 $('#held-count').textContent=n;$('.held-selection').hidden=!n;
 $('[data-held-clear]').disabled=!n;const eligible=held.unsure.filter(heldEligible).length;
 $('[data-held-select]').disabled=n===eligible;
 $('#held-explain').textContent=eligible<held.unsure.length?`Open each private photo and confirm it is safe before selecting it. Still locked`+' · '+(held.unsure.length-eligible):'';
 const archive=n>0&&chosen.every(archiveChoice);
 const asPrints=$('[data-print-documents]');
 if(asPrints)asPrints.disabled=!archive||chosen.some(p=>!printLoaded(p));
 const waiting=(prints||archive)&&chosen.some(p=>!printLoaded(p));
 $('[data-held-many]').disabled=!n||!!missing||waiting||chosen.some(p=>!p.date&&!p.printProof);
 $('#held-missing').textContent=waiting?'Wait for the selected previews to load.':archive?'Old photos can be shared without a date or names.':chosen.some(archiveChoice)?'For Old photos, select only pictures with the Add to Old photos button.':chosen.some(p=>!p.date&&!p.printProof)?'Add dates on the upload page first.':missing?`Still need people · ${missing}`:'';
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
   if(archiveChoice(photo))card.querySelector('[data-print-document]').disabled=!image.naturalWidth;
   else{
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
   card.querySelector('[data-private-note]').textContent=confirmed?'Checked by you. You can now select this photo.':
    shown&&!loaded?'Wait for the photo to load. If it fails, refresh this page.':
    resumeTab(heldKind)&&held.resumeParts?.some(part=>part.photos.includes(id))?'Review here or resume cleared imports above.':'Review individually before sharing.';
  }
  card.querySelector('[data-held-add]').disabled=!who?.size||!(photo?.date||card.querySelector('[data-held-date]')?.value)||!!card.querySelector('[data-reveal]')||(photo?.private&&!card.querySelector('img').naturalWidth);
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
  title.textContent=Locale.content(b.title||'Additional event photos');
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
  btn.textContent='Discard upload';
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
 await HeldVideos.load().catch(err=>toast(err.message));
}
async function heldRun(fn){
 const panel=$('#admin-held');if(panel.inert)return;
 panel.inert=true;panel.setAttribute('aria-busy','true');
 try{await fn()}catch(err){toast(err.message)}finally{panel.inert=false;panel.removeAttribute('aria-busy')}
}
async function heldPage(offset,limit,category=heldKind){
 if(heldSelected.size&&!await askAdmin('held','Clear your selection?','Clear selection',
  'Changing the page or filter clears the photos you selected.')){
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
 const n=action==='dismiss-copies'?held.counts.copy:action==='add-frames'?held.counts.frame:all?held.counts.unsure:photos.length;
 if(action==='add-frames'){
  if(!await askAdmin('held',`Stack matching photos (${n})?`,'Add to stacks',
   'Each photo will go behind its match. The same covers will stay visible. You can undo this step.'))return;
 }else if(all||n>1||heldSelected.size){
  const title=all?`Set aside all waiting photos (${n})?`:`Set aside these photos (${n})?`;
  const text=all?'This applies to all pages. Copies and other frames stay where they are. You can undo this step.':
   'These photos will stay on the server. You can undo this step.';
  if(!await askAdmin('held',title,'Set aside',text))return;
 }
 return heldRun(async()=>{
  const r=await api('/api/admin/held/decide',photos?{action,photos}:all?{action,ticket:held.ticket}:{action});
  if(all){heldSelected.clear();heldPeople.clear();heldOffset=0}
  for(const id of photos||[]){heldPeople.delete(id);heldSelected.delete(id)}
  toast(action==='add-frames'?`Added behind their photos: ${r.added}`:`Set aside: ${r.dismissed}`);await load();
 });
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
 const photos=chosen.map(p=>({photo:p.id,members:[...(heldPeople.get(p.id)||[])],differentPhoto:true,
  ...(p.document?{printProof:p.documentPrintProof,notDocument:true,ignoreCaptureDate:!!p.date}:{printProof:fromQueue?p.archiveProof:p.printProof})}));
 const note=documents?'I checked every selected picture. These are old photos and contain no documents or screenshots. Share them with the family. Only the names I selected will be added.':
  'I checked these old photos. Share them with the family without a date. Only the names I selected will be added.';
 const warning=dated?'\n\n'+'Pictures with a recorded date'+' · '+dated+'\n'+'The album will show Year unknown. Original dates are preserved in the files.':'';
 if(!await askAdmin('held','Add to Old photos'+' · '+photos.length+'?','Add to Old photos',note+warning))return;
 if(held!==page)return;
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos,oldPhotos:true,...(documents?{documentPrints:true}:{})});
  for(const p of chosen){heldPeople.delete(p.id);heldSelected.delete(p.id)}
  toast('Added to Old photos · '+r.added);
  await load();
 });
}
async function addHeldSelection(){
 const chosen=held.unsure.filter(p=>heldSelected.has(p.id));
 if(chosen.some(p=>p.printProof))return addOldPhotos(chosen);
 if(!chosen.length||chosen.some(p=>!heldEligible(p)||!p.date||!heldPeople.get(p.id)?.size))return;
 const papers=chosen.filter(p=>p.document).length,privateCount=chosen.filter(p=>p.private).length;
 if(!await askAdmin('held',`Add selected photos (${chosen.length})?`,'Add selected',
  `Everyone will see the photos with the names you marked. You can undo this step.\n\nDocuments and screenshots · ${papers}\nConfirm you checked every photo for documents and screenshots.`+
  (privateCount?'\n\n'+'Private photos you confirmed for everyone'+' · '+privateCount:'')))return;
 const photos=chosen.map(p=>({photo:p.id,members:[...heldPeople.get(p.id)],notDocument:true,differentPhoto:true,...(p.private?{confirmation:heldChecked.get(p.id)}:{})}));
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos});
  for(const p of chosen)heldPeople.delete(p.id);
  heldSelected.clear();toast(`Added to the album: ${r.added}`);await load();
 });
}
$('#admin-held').addEventListener('change',ev=>{
 const el=ev.target;
 if(el.matches('[data-held-limit]'))return heldPage(0,Number(el.value));
 if(el.matches('[data-held-date]'))return updateHeld();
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
  if(!await askAdmin('held','Discard this unfinished upload?','Discard upload',
   'Its pictures are set aside privately and any waiting files from this upload are removed.',
   {danger:true,submit:()=>api('/api/admin/uploads/batches/'+encodeURIComponent(batchId)+'/discard',{})})){return}
  toast('Upload discarded');await load();return;
 }
 if(ev.target.closest('[data-resume-cleared]'))return resumeCleared();
 const category=ev.target.closest('[data-import]');
 if(category)return heldPage(0,heldLimit,category.dataset.import);
 const step=ev.target.closest('[data-held-step]');if(step)return heldStep(step.dataset.heldStep);
 const undo=ev.target.closest('[data-held-undo]');
 if(undo)return heldRun(async()=>{const r=await api('/api/admin/held/undo',{batch:undo.dataset.heldUndo});toast(`Step undone. Photos waiting again: ${r.returned+r.taken}`);await load()});
 const page=ev.target.closest('[data-held-page]');
 if(page)return heldPage(held.offset+Number(page.dataset.heldPage)*held.page,held.page);
 if(ev.target.closest('[data-held-select]')){held.unsure.filter(heldEligible).forEach(p=>heldSelected.add(p.id));return updateHeld()}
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
 if(ev.target.closest('[data-held-add]')&&!await askAdmin('held','Add this photo to the album?','Add to the album',
  privatePhoto?'This photo was held for privacy. Confirm you have checked it and it is safe for everyone in the album.':'Everyone will see this photo with the selected names. Check that it is safe to share.',
  {preview:card.querySelector('img').src}))return;
 if(ev.target.closest('[data-held-add]'))return heldRun(async()=>{const r=await api('/api/admin/held/add',{photo:id,members:[...(heldPeople.get(id)||[])],privacyChecked:privatePhoto,date:card.querySelector('[data-held-date]')?.value});heldPeople.delete(id);heldSelected.delete(id);toast(`Added to the album: ${Locale.content(r.eventTitle)||'Untitled'}`);await load()});
});
async function decideReview(kind,photos,action){
 const back=photos.filter(id=>review.kinds[kind].items.find(p=>p.photo===id)?.hidden).length;
 if(action==='keep'&&back&&!await askAdmin('review',`Keep for this check (${back})?`,'Keep for this check',
  'Clears only this check. Photos hidden for another reason stay hidden; use Hidden photos to restore them everywhere.'))return;
 if(action==='hide'&&photos.length>1&&!await askAdmin('review',`Hide the selected photos (${photos.length})?`,
  'Hide selected','You can restore them later from Hidden photos.'))return;
 const scans=Object.fromEntries(review.kinds[kind].items.filter(p=>p.scan&&photos.includes(p.photo)).map(p=>[p.photo,p.scan]));
 try{const r=await api('/api/admin/review/decide',{kind,photos,action,scans});for(const id of photos)reviewPicked.delete(kind+' '+id);toast(action==='hide'?`Photos hidden: ${r.decided}`:r.stillHidden>0?`Kept for this check: ${r.decided}. Still hidden for another reason: ${r.stillHidden}. Use Hidden photos to restore everywhere.`:`Kept for this check: ${r.decided}`);await load()}catch(err){toast(err.message)}
}
$('#admin-review-list').addEventListener('click',ev=>{
 const block=ev.target.closest('.admin-review-kind');if(!block)return;const kind=block.dataset.kind,cards=[...block.querySelectorAll('.admin-photo')],key=c=>kind+' '+c.dataset.review;
 const pick=(c,on)=>{c.classList.toggle('picked',on);c.querySelector('[data-pick]').checked=on;if(on)reviewPicked.add(key(c));else reviewPicked.delete(key(c))};
 if(ev.target.closest('[data-reveal-page]')){cards.forEach(revealPhoto);ev.target.closest('[data-reveal-page]').hidden=true;return}
 if(ev.target.closest('[data-review-all]')){const on=!cards.every(c=>reviewPicked.has(key(c)));for(const c of cards)pick(c,on);return}
 const many=ev.target.closest('[data-review-many]');
 if(many){const ids=cards.filter(c=>reviewPicked.has(key(c))).map(c=>c.dataset.review);return ids.length?decideReview(kind,ids,many.dataset.reviewMany):toast('Tick the photos first, or click them.')}
 const card=ev.target.closest('.admin-photo');if(!card)return;
 if(ev.target.closest('[data-reveal]'))return revealPhoto(card);
 const act=ev.target.closest('[data-review-act]');if(act)return decideReview(kind,[card.dataset.review],act.dataset.reviewAct);
 if(ev.target.matches('[data-pick]')||ev.target.tagName==='IMG')pick(card,ev.target.matches('[data-pick]')?ev.target.checked:!reviewPicked.has(key(card)));
});
// "Similar frames": one series at a time. The administrator chooses the frames to keep; the rest are hidden on confirm.
let seriesContinue=0,series=null,seriesShown='';const seriesKeep=new Set();
// One active admin page. Every async response belongs to a tab, a member
// and a page. An old response must never repaint a newer selection.
let recognition=null;
const pauseWarning='Correcting an automatic name can pause all automatic names for this person until another accuracy check. Other photos stay in the album.';
const resultPath='/api/admin/recognition/results';
const resultLabels={confirmed:'Confirmed by you',found:'Found by the album',waiting:'Awaiting review',tagged:'Library tags'};
function resetRecognition(){
 globalThis.VideoPeople?.clear();
 const r=recognition;
 if(!r)return;
 recognition=null;
 r.shell.onclick=null;
 r.report.inert=false;
 clearTimeout(r.timer);
 r.shell.hidden=true;
 r.teach.hidden=false;
 r.matches.replaceChildren();
 r.answer.replaceChildren();
 r.summary.replaceChildren();
}
function startRecognition(kind,results){
 resetRecognition();
 const shell=$('#'+kind+'-recognition');
 const r=recognition={kind,shell,teach:$('#'+kind+'-teach'),report:$('#'+kind+'-report'),
  summary:$('#'+kind+'-scan-summary'),answer:$('#'+kind+'-answer'),matches:$('#'+kind+'-matches'),
  reportVersion:0,pageVersion:0,busy:false};
 shell.hidden=false;
 shell.onclick=e=>{
  const b=e.target.closest('button');
  if(!b||r!==recognition||r.busy||b.disabled)return;
  recognitionClick(r,b.dataset);
 };
 selectRecognitionTab(r,results);
}
function selectRecognitionTab(r,results){
 closeViewer();
 if(r.kind==='people')resetFacesTraining();
 if(r.kind==='people')globalThis.VideoPeople?.open(results);
 r.pageVersion++;
 r.results=results;r.detail=null;r.auditMember='';
 r.teach.hidden=results;r.report.hidden=!results;
 for(const b of r.shell.querySelectorAll('[data-rec-tab]')){
  b.setAttribute('aria-pressed',String((b.dataset.recTab==='results')===results));
 }
 if(results){
  if(r.kind==='people')stopPeopleTimer();
  r.matches.textContent='Opening…';
 }else if(r.reload){
  r.reload=false;
  if(r.kind==='people')loadPeople(peopleState.view,peopleState.person,peopleState.offset);
  else loadPets().catch(err=>{if(r===recognition&&!isAbortError(err))toast(err.message)});
 }else if(r.kind==='people'&&peopleState?.refreshing)waitForPeople(peopleState,0);
 refreshRecognition(r);
}
function resultName(m){
 return typeof m.name==='string'?m.name:m.name?.[Locale.lang]||m.name?.en||m.name?.uk||Locale.member(m.id);
}
function scanSummary(scan){
 if(!scan)return '';
 if(scan.state==='queued')return 'Waiting to check photos';
 if(scan.state==='running'){
  const total=Number(scan.total),done=Math.max(0,Number(scan.done)||0);
  return 'Checking photos…'+(total>0?` <span>${Math.min(done,total)} / ${total}</span> <progress max="${total}" value="${Math.min(done,total)}" aria-label="Checking photos"></progress>`:'');
 }
 if(scan.state==='paused')return 'Checking paused';
 if(scan.state==='failed')return 'Photo check failed';
 if(scan.state==='done'&&scan.job!=null&&scan.job!==''&&scan.finished){
  if(scan.finished===true)return 'Check complete';
  const time=new Date(scan.finished);
  return 'Last check'+(Number.isFinite(time.getTime())?' · '+esc(time.toLocaleString(Locale.locale)):'');
 }
 return '';
}
function memberStatus(m,scan){
 const audit=m.audit?.state;
 if(m.audit?.paused==='correction')return 'Paused after your correction. Check accuracy again.';
 if(audit==='failed')return 'Accuracy check failed';
 if(audit==='paused'||m.paused)return 'Automatic names paused';
 if(audit==='running'||(['none','insufficient'].includes(audit)&&m.audit.remaining<m.audit.required))return '';
 if(audit==='needed'||m.waiting>0)return 'Check these suggestions';
 if(audit==='passed'&&m.audit.enabled===false)return 'Automatic naming is off';
 if(m.needed>0)return 'More examples needed'+' · '+Number(m.needed);
 if(m.checked===true&&scan?.state==='done'&&scan.finished&&scan.job!=null&&scan.job!=='')return 'All photos checked';
 return '';
}
function accuracyStep(m){
 const a=m.audit||{};
 const checked=Number(a.checked)||0,required=Number(a.required)||0;
 const target=Math.max(required,Number(a.planned)||0);
 const left=Math.max(0,target-checked);
 const progress=target&&a.state==='running'?
  `<small class="accuracy-meter">${'Accuracy check'} · ${checked} / ${target}<progress max="${target}" value="${checked}" aria-label="Accuracy check"></progress>${'Still to check'} ${left}</small>`:'';
 // The last sample size can be larger than the pool needed for a new check.
 const minimum=Number(a.minimum)||100;
 const missing=['none','insufficient'].includes(a.state)&&a.remaining!=null?
  Math.max(0,(a.state==='none'?required:minimum)-Number(a.remaining)):0;
 const fresh=['paused','failed'].includes(a.state)&&Number.isInteger(a.remaining)&&a.remaining<minimum?
  `<small>${'Independent matches needed for a new check ·'} ${a.remaining} / ${minimum}</small>`:'';
 if(missing)return progress+`<small>${'More examples needed'} · ${missing}</small>`;
 const action=m.waiting||m.paused||['needed','paused','running','failed','passed','insufficient'].includes(a.state)||
  (a.state==='none'&&required>0&&a.remaining>=required);
 const title=a.state==='running'?'Continue verification':'Check accuracy and automatic naming';
 return progress+fresh+(action?`<button type="button" class="text-button" data-accuracy="${esc(m.id)}">${title}</button>`:'');
}
function resultCards(data,kind,pending){
 const people=kind==='people';
 const headings=people?{family:'Family',relatives:'Relatives',friends:'Friends'}:{pets:'Pets'};
 const cards=Object.entries(headings).map(([group,title])=>{
  const members=data.members.filter(m=>(people&&Object.hasOwn(headings,m.group)?m.group:people?'family':'pets')===group);
  if(!members.length)return '';
  return members.map(m=>{
   const id=esc(m.id),name=esc(resultName(m)),status=memberStatus(m,data.scan);
   const views=Object.keys(resultLabels);
   const first=views.find(view=>m[view]>0);
   const count=views.filter(view=>m[view]>0||['confirmed','found'].includes(view)).map(view=>{
    const row=`${resultLabels[view]} <b>${Number(m[view])||0}</b>`;
    return m[view]>0?`<button type="button" data-member-results="${id}" data-result-view="${view}">${row}</button>`:`<span>${row}</span>`;
   }).join('');
   const label=first?`<button type="button" class="result-name" data-member-results="${id}" data-result-view="${first}">${name}</button>`:`<strong>${name}</strong>`;
   const audit=people?accuracyStep(m):'';
   const scan=!m.checked&&data.scan?.state==='running'?`<div class="scan-summary">${scanSummary(data.scan)}</div>`:'';
   return `<article class="result-person"><div class="result-heading">${label}${people?`<small>${title}</small>`:''}</div><div class="result-counts">${count}</div>${status?`<small>${esc(status)}</small>`:''}${scan}${audit}</article>`;
  }).join('');
 }).join('');
 const folds=people?{notFamily:'Not family',later:'Later'}:{notOurs:'Not our pets',later:'Later'};
 const links=Object.entries(folds).map(([id,title])=>{
  const fold=data.folds?.[id];
  const count=Number(fold?.groups??fold?.photos)||0;
  if(!count)return '';
  const extra=fold.groups&&fold.photos?' · '+photoWord(fold.photos):fold.faces?' · '+'Faces'+' '+Number(fold.faces):'';
  return `<button type="button" class="text-button" data-fold="${id}">${title} · ${count}${esc(extra)} ›</button>`;
 }).join('');
 return (cards?`<div class="recognition-grid">${cards}</div>`:'<p class="muted">No names yet. Start with a short round.</p>')+
  `<div class="result-links"><button type="button" class="text-button" data-fold="open">${people?'All groups':'Review pet groups'}${Number.isInteger(pending)&&pending>0?' · '+pending:''} ›</button>${links}</div>`;
}
function resultFailure(r,err){
 r.matches.innerHTML=`<p role="alert">${esc(err.message)}</p><button type="button" class="text-button" data-report-refresh>Try again</button>`;
}
async function refreshRecognition(r){
 clearTimeout(r.timer);
 const version=++r.reportVersion;
 try{
  const data=await api(resultPath+'?kind='+r.kind,undefined,tabSignal());
  if(recognition!==r||version!==r.reportVersion)return;
  if(!Array.isArray(data.members))throw Error('Results unavailable');
  r.data=data;
  const retry=['failed','paused'].includes(data.scan?.state)?' <button type="button" class="text-button" data-scan-refresh>Refresh</button>':'';
  r.summary.innerHTML=scanSummary(data.scan)+retry;
  if(r.results&&!r.detail){
   const focused=document.activeElement;
   const member=focused?.dataset?.memberResults;
   const pending=r.kind==='people'?peopleState?.counts?.people:petPanel?.groups?.length;
   r.matches.innerHTML=resultCards(data,r.kind,data.folds?.open?.groups??pending);
   if(member)Array.from(r.matches.querySelectorAll('[data-member-results]')).find(b=>b.dataset.memberResults===member&&b.dataset.resultView===focused.dataset.resultView&&b.className===focused.className)?.focus({preventScroll:true});
  }
  if(['queued','running'].includes(data.scan?.state)){
   r.timer=setTimeout(()=>{if(r===recognition)refreshRecognition(r)},3500);
  }
 }catch(err){
  if(recognition!==r||version!==r.reportVersion||isAbortError(err))return;
  r.summary.textContent='Results unavailable';
  if(r.results&&!r.detail)resultFailure(r,err);
 }
}
function resultPhotoLabel(p){
 return fmtPhotoDate(p)+' · '+(p.place?Locale.content(p.place):'Place unknown');
}
function canCorrectResult(p,view){
 return !!p&&!p.hidden&&view!=='tagged'&&p.canRemove!==false&&(p.face!=null||p.canRemove===true);
}
function resultAction(p,i,view,name){
 if(canCorrectResult(p,view))return `<button type="button" class="text-button" data-not-result="${i}">${'This isn’t '}${name}</button>`;
 if(p.fixIn==='pets')return `<button type="button" class="text-button" data-edit-pet="${i}">${'Correct a pet label'}</button>`;
 if(p.fixIn==='names')return `<small>${'Review this name in the import app under Check for changes → History.'}</small>`;
 if(p.fixIn==='library'||view==='tagged')return `<small>${'Correct this tag in the original photo library.'}</small>`;
 return '';
}
function resultPage(m,view,offset,page){
 const name=esc(resultName(m));
 const tabs=Object.entries(resultLabels).map(([key,title])=>
  `<button type="button" data-member-results="${esc(m.id)}" data-result-view="${key}" aria-pressed="${key===view}">${title} <b>${Number(key===view?page.total:m[key])||0}</b></button>`).join('');
 const cards=page.photos.map((p,i)=>{
  if(p.hidden)return '';
  const label=esc(resultPhotoLabel(p));
  const image=`<button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(p.crop||p.thumb)}" data-full="${esc(p.full)}" loading="lazy" alt="${label}"></button>`;
  const correct=resultAction(p,i,view,name);
  if(p.media==='video')return `<article>${videoResult(p,label)}${correct}</article>`;
  return `<article>${image}<small>${label}</small>${correct}</article>`;
 }).join('');
 const end=offset+page.photos.length;
 const pager=page.total>24?`<div class="result-links"><button type="button" class="text-button" data-result-page="${offset-24}" ${offset?'':'disabled'}>Previous page</button><span>${offset+1}–${end} / ${page.total}</span><button type="button" class="text-button" data-result-page="${end}" ${end<page.total?'':'disabled'}>Next page</button></div>`:'';
 return `<button type="button" class="text-button" data-report-refresh>‹ Results</button><h3 tabindex="-1">${name}</h3>
  <div class="people-tabs" role="group" aria-label="${name}">${tabs}</div>
  ${cards?`<div class="result-photos">${cards}</div>`:'<p class="muted">No photos in this list.</p>'}${pager}`;
}
async function loadResultPage(r,id,view,offset=0){
 const m=r.data?.members.find(m=>m.id===id);
 if(!Object.hasOwn(resultLabels,view))return;
 if(!m){selectRecognitionTab(r,true);return}
 const version=++r.pageVersion;
 if(r.kind==='people')resetFacesTraining();
 const path=resultPath+'/'+encodeURIComponent(id);
 r.detail={id,view,offset,path};
 r.matches.textContent='Opening…';
 try{
  const page=await api(path+'?'+new URLSearchParams({view,offset,limit:24}),undefined,tabSignal());
  if(r!==recognition||version!==r.pageVersion)return;
  if(!page.photos.length&&offset>0)return loadResultPage(r,id,view,Math.max(0,Math.ceil(page.total/24)-1)*24);
  r.detail.page=page;
  r.matches.innerHTML=resultPage(m,view,offset,page);
  r.matches.querySelector('h3')?.focus();
 }catch(err){
  if(r===recognition&&version===r.pageVersion&&!isAbortError(err))resultFailure(r,err);
 }
}
async function correctResult(r,index,undo=false){
 const d=r.detail;
 const p=d?.page?.photos[index];
 const previous=r.undo;
 if(undo?!previous:!canCorrectResult(p,d?.view))return;
 const {id,path,view,offset}=undo?previous:d;
 const member=r.data.members.find(m=>m.id===id);
 if(!undo&&!member){selectRecognitionTab(r,true);return}
 r.busy=true;
 try{
  closeViewer();
  const mayPause=r.kind==='people'&&(view==='found'||view==='waiting'||member?.audit?.enabled===true);
  if(!undo){
   const text=mayPause?pauseWarning:'Only this name will be removed. The photo stays in the album.';
   if(!await askAdmin(r.kind,'Remove name'+' · '+resultName(member)+'?','Remove name',text,{preview:p.thumb})||recognition!==r)return;
  }
  r.report.inert=true;
  const answer=await api(undo?resultPath+'/undo':path+'/not',undo?{batch:previous.batch}:{view,photo:p.photo,face:p.face??null,revision:d.page.revision});
  if(r!==recognition)return;
  r.reload=true;
  r.undo=undo||answer.batch==null?null:{id,path,view,offset,batch:answer.batch};
  r.answer.textContent=undo?'Decision undone':answer.paused?'Name removed. Automatic naming paused for this person.':'Name removed';
  if(!undo&&answer.batch!=null)r.answer.insertAdjacentHTML('beforeend',' <button type="button" class="text-button" data-undo-name>Undo</button>');
  await refreshRecognition(r);
  if(r===recognition)await loadResultPage(r,id,view,offset);
 }catch(err){
  if(r!==recognition||isAbortError(err))return;
  if(err.status===409){
   await refreshRecognition(r);
   if(r===recognition)await loadResultPage(r,id,view,offset);
  }
  if(r===recognition)toast(err.message);
 }finally{if(r===recognition)r.report.inert=false;r.busy=false}
}
async function recognitionClick(r,action){
 if(action.scanRefresh!==undefined){
  await refreshRecognition(r);
 }else if(action.recTab){
  selectRecognitionTab(r,action.recTab==='results');
 }else if(action.reportRefresh!==undefined){
  selectRecognitionTab(r,true);
 }else if(action.memberResults){
  await loadResultPage(r,action.memberResults,action.resultView);
 }else if(action.resultPage!==undefined){
  await loadResultPage(r,r.detail.id,r.detail.view,Number(action.resultPage));
 }else if(action.editPet!==undefined&&r.kind==='pets'){
  const detail=r.detail,p=detail?.page?.photos[Number(action.editPet)];
  if(!p||p.hidden||p.fixIn!=='pets')return;
  if(r.reload||petPanel?.photos?.[p.photo]?.manual!==detail.id){
   try{await loadPets()}catch(err){if(!isAbortError(err)&&r===recognition)toast(err.message);return}
   if(r!==recognition||r.detail!==detail)return;
   r.reload=false;
  }
  const button=Array.from($('#pet-assigned').querySelectorAll('[data-pet-remove]')).find(b=>b.dataset.petRemove===p.photo);
  if(!button||petPanel?.photos?.[p.photo]?.manual!==detail.id){
   toast('This label has changed. Open Results again.');
   selectRecognitionTab(r,true);
   return;
  }
  selectRecognitionTab(r,false);
  $('#pet-edits').open=true;
  focusTrainingPanel(button.closest('article'));
 }else if(action.notResult!==undefined||action.undoName!==undefined){
  await correctResult(r,Number(action.notResult),action.undoName!==undefined);
 }else if(action.accuracy){
  resetFacesTraining();
  const page=++r.pageVersion;
  r.auditMember=action.accuracy;
  await loadAutoName(action.accuracy);
  if(r!==recognition||!r.results||page!==r.pageVersion)return;
  const person=autoNameState?.people?.find(p=>p.member===action.accuracy);
  if(person?.audit?.state==='running')await loadAutoNameCheck(action.accuracy);
  if(r!==recognition||!r.results||page!==r.pageVersion)return;
  const panel=$('#autoname-check').hidden?$('#training-autoname'):$('#autoname-check');
  if(panel.hidden&&!$('#training-error').textContent)$('#training-error').textContent='Results unavailable';
  focusTrainingPanel($('#training-error').textContent?$('#training-error'):panel);
 }else if(action.fold){
  if(r.kind==='people'&&action.fold!=='open'){
   r.pageVersion++;
   resetFacesTraining();
   await loadOtherFaces(action.fold==='later'?'later':'not_relative');
   if(r===recognition&&r.results)focusTrainingPanel($('#training-error').textContent?$('#training-error'):$('#training-other-faces'));
   return;
  }
  if(r.kind==='people'){
   r.reload=false;
   selectRecognitionTab(r,false);
   await loadPeople('people');
   return;
  }
  if(r.reload){
   try{await loadPets()}catch(err){if(!isAbortError(err)&&r===recognition)toast(err.message);return}
   if(r!==recognition||!r.results)return;
   r.reload=false;
  }
  selectRecognitionTab(r,false);
  if(action.fold==='open')$('#pet-queue').focus();
  else{
   const list=$(action.fold==='later'?'#pet-skipped-list':'#pet-strangers-list');
   list.open=true;list.scrollIntoView({block:'start'});
   list.querySelector('summary').focus({preventScroll:true});
  }
 }
}

let reviewParams = new URLSearchParams(location.search);
if(location.hash==='#admin-held'&&['document','sensitive'].includes(reviewParams.get('sort')))heldKind=reviewParams.get('sort');
const eventReview = reviewParams.has('event');
// People review is a focused part of the signed-in admin page.
let peopleMode=false,peopleResume=null;
const peopleWork = $('#people-work');
const peoplePath = '/api/admin/people';
let peopleState = null, peopleBusy = false, peopleSession = 0;
const peoplePicture = $('#people-picture');

let peopleTimer=null;
function stopPeopleTimer(){
 if(peopleTimer!==null)clearTimeout(peopleTimer);
 peopleTimer=null;
}
function resetPeople(){
 resetComparison();
 stopPeopleTimer();
 peopleSession++;
 peopleState=null;
 peopleBusy=false;
 peopleWork.inert=false;
 peopleWork.removeAttribute('aria-busy');
 relativeNames.clear();
 $('#people-index').textContent='';$('#people-index').hidden=true;
 $('#people-update').hidden=true;$('#people-update span').textContent='';
 $('#people-retry').textContent=$('#people-saved').textContent=$('#people-position').textContent=$('#people-conflict').textContent='';
 $('#people-progress').textContent='';$('#relative-page').value='';$('#relative-page-count').textContent='';
 $('#check-name').replaceChildren();
 $('#check-report').replaceChildren();
 $('#check-choices').hidden=true;
 $('#round-title').textContent=$('#people-question').textContent=$('#round-facts').textContent='';
 $('#pet-links').replaceChildren();$('#pet-groups').hidden=true;$('#relative-count').textContent=$('#relative-range').textContent='';
 $('#relative-grid').replaceChildren();$('#relative-pick').replaceChildren();$('#relative-add').reset();
 $('#people-name').replaceChildren();$('#people-filter').replaceChildren();$('#guided-person').replaceChildren();
 peoplePicture.close();
 peopleWork.hidden=true;
 $('#people-grid').replaceChildren();
 $('#people-note').textContent='';
}

// Move the three shared panels, preserving their listeners and their exact Training positions.
const panelSlots=new Map();
function seatPeople(open){
 if(open===peopleMode)return;
 peopleMode=open;
 resetFacesTraining();
 $('#training-error').textContent='';
 if(open){
  for(const id of ['training-error','training-autoname','training-other-faces']){
   const panel=$('#'+id),slot=document.createComment(id);
   panel.before(slot);panelSlots.set(panel,slot);peopleWork.append(panel);
  }
 }else{
  for(const [panel,slot] of panelSlots)slot.replaceWith(panel);
  panelSlots.clear();
 }
}
function rememberPeople(){
 const state=peopleState;
 if(state&&!peopleBusy){
  const {view,person,offset,card}=state;
  peopleResume={view,person,offset,card,scroll:window.scrollY,results:!!recognition?.results,
   name:$('#people-name').value,choice:[...document.querySelectorAll('#people-grid input:checked')].map(b=>b.value)};
 }else peopleResume=null;
 resetRecognition();resetPeople();seatPeople(false);
}
function resumeCard(saved,state){
 return saved.view===state.view&&saved.person===state.person&&saved.offset===state.offset&&
  JSON.stringify(saved.card)===JSON.stringify(state.card);
}
async function openPeople(version){
 const request=reviewParams.get('people')||'1';
 const saved=request==='1'?peopleResume:null;
 const unavailable=$('#people-unavailable');
 unavailable.hidden=true;
 seatPeople(true);
 if(indexReadyForReview){
  const initial=request==='discover'?'people':['checks','guided'].includes(request)?request:'start';
  await loadPeople(saved?.view||initial,saved?.person||'',saved?.offset||0);
 }
 if(version!==navigation)return;
 const state=peopleState;
 if(!state){
  unavailable.querySelector('span').textContent=$('#admin-status').textContent||
   'Check face recognition in Album settings. You can still review pets and edit profiles.';
  unavailable.hidden=false;
  globalThis.VideoPeople?.open(request==='results',true);
  return;
 }
 const same=saved&&resumeCard(saved,state);
 if(saved&&state.card&&state.view!=='checks'){
  for(const box of document.querySelectorAll('#people-grid input'))box.checked=same&&saved.choice.includes(box.value);
  if(same)$('#people-name').value=saved.name;
  else $('#people-retry').textContent='The group changed. Check the faces before confirming.';
  updatePeopleSelection();
 }
 const ready=state.guided?.ready&&!state.refreshing&&state.view==='guided';
 startRecognition('people',saved?saved.results:request==='results'||(request==='1'&&ready));
 if(same)return saved.scroll;
}

const relativeNames=new Map();
const displayRelative=id=>{
 const n=peopleState?.pets?.[id]?.name;
 return n?.[Locale.lang]||n?.en||n?.uk||relativeNames.get(id)||Locale.member(id);
};
function petGroups(state){
 const pets=Object.entries(state.pets||{});
 const box=$('#pet-groups'),links=$('#pet-links'),note=$('#pet-empty');
 // A pet filtered in the legacy face queue may still have face examples.
 box.hidden=!pets.length||!state.pets[state.person]||state.view==='checks';
 links.replaceChildren();
 if(box.hidden)return;
 for(const [id,pet] of pets){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.petFilter=id;
  button.textContent=displayRelative(id)+' · '+pet.examples;
  button.setAttribute('aria-pressed',String(['next','people'].includes(state.view)&&state.person===id));
  links.append(button);
 }
 const current=state.pets[state.person];
 note.hidden=!['next','people'].includes(state.view)||!current||!!state.card||state.refreshing;
 if(!note.hidden)note.querySelector('span').textContent=current.examples?
  'No suggestions for this pet right now. Confirm more examples in unnamed groups when you see this pet.':
  'No confirmed examples yet. Find a picture of your pet in an unnamed group, choose the pet below the pictures and confirm. Photo tags alone do not teach pet recognition.';
}
const relativePageSize=12;
function relativePage(state){
 const start=state.groups[0]?.offset||0;
 return {number:1+Math.floor(start/relativePageSize),pages:Math.ceil(state.total/relativePageSize),
  first:start+1,last:start+state.groups.length};
}
function browseRelatives(number){
 if(!['people','discover'].includes(peopleState?.view)||!Number.isInteger(number)||number<1||number>relativePage(peopleState).pages)return;
 return loadPeople(peopleState.view,peopleState.person||'',(number-1)*relativePageSize,'',0,true);
}
$('#relative-pages').onsubmit=ev=>{
 ev.preventDefault();
 browseRelatives($('#relative-page').valueAsNumber);
};
function relativeGroups(state){
 const box=$('#find-relative'),grid=$('#relative-grid');
 const browsing=['discover','people'].includes(state.view);
 box.hidden=!browsing;
 $('#relative-add').hidden=!browsing||!state.card;
 grid.replaceChildren();
 if(!browsing)return;
 const {number,pages,first,last}=relativePage(state);
 $('#relative-range').textContent=state.total?'Groups · '+first+'–'+last+' / '+state.total:'';
 $('#relative-pages').hidden=pages<2;
 $('#relative-prev').disabled=number<=1;
 $('#relative-next').disabled=number>=pages;
 $('#relative-page').max=pages;
 $('#relative-page').value=number;
 $('#relative-page-count').textContent=pages;
 const selected=state.groups.find(g=>g.offset===state.offset);
 const summary=$('#relative-count');
 summary.hidden=!selected;
 summary.textContent=selected?photoWord(selected.count)+' · '+eventWord(selected.events)+' · '+'Examples shown'+' '+state.card.faces.length:'';
 const pick=$('#relative-pick'),previous=pick.value;
 pick.innerHTML=personOptions(Object.keys(state.examples),'Choose a person');
 pick.value=previous;
 $('#relative-start').disabled=!pick.value;
 for(const g of state.groups){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.recurring=g.offset;
  button.setAttribute('aria-pressed',String(g.offset===state.offset));
  button.innerHTML='<img width="128" height="128" loading="lazy" decoding="async" alt=""><span></span>';
  const img=button.querySelector('img');
  img.onload=()=>{img.classList?.remove('crop-missing');button.classList?.remove('crop-missing')};
  img.onerror=()=>{img.classList?.add('crop-missing');button.classList?.add('crop-missing')};
  img.src=peoplePath+'/'+encodeURIComponent(g.face)+'/crop';
  button.querySelector('span').textContent=(state.view==='people'?(g.member?displayRelative(g.member):'No name yet')+' · ':'')+photoWord(g.count)+' · '+eventWord(g.events);
  grid.append(button);
 }
 if(!state.groups.length&&!state.refreshing)grid.textContent=state.view==='people'?'No groups here':'No unnamed groups to review.';
}
$('#relative-pick').onchange=ev=>{$('#relative-start').disabled=!ev.target.value};
$('#relative-start').onclick=()=>loadPeople('focus',$('#relative-pick').value);
$('#relative-add').onsubmit=async ev=>{
 ev.preventDefault();
 const form=ev.target,name=form.elements.relative.value.trim(),before=peopleState;
 const rawGroup=form.elements.group?form.elements.group.value:'relatives';
 const group=['family','relatives','friends'].includes(rawGroup)?rawGroup:'relatives';
 if(!name||peopleBusy||!['people','discover'].includes(before.view))return;
 if(!await askAdmin('discover',`Add “${name}” to the family?`,'Add to family',
  'This name will appear on all devices. You will check the faces separately.'))return;
 const session=peopleSession;
 const selected=new Set([...document.querySelectorAll('#people-grid input:checked')].map(b=>b.value));
 peopleBusy=true;peopleWork.inert=true;
 try{
  const result=await api(peoplePath+'/relative',{name,group});
  if(peopleSession!==session)return;
  relativeNames.set(result.id,result.name);
  form.reset();
  const next=await api(peoplePath+'?'+new URLSearchParams({view:before.view,person:before.person||'',offset:before.offset}));
  if(peopleSession!==session)return;
  drawPeople(next);
  if(recognition?.kind==='people')refreshRecognition(recognition);
  const same=next.card&&JSON.stringify(next.card.faces.map(f=>f.id))===JSON.stringify(before.card.faces.map(f=>f.id));
  if(same){
   for(const box of document.querySelectorAll('#people-grid input'))box.checked=selected.has(box.value);
   $('#people-name').value=result.id;
   updatePeopleSelection();
  }
  $('#people-note').textContent=same?'Name added. Check the faces, then confirm.':'Family saved. This group changed. Check the new faces before naming them.';
 }catch(err){if(peopleSession===session)$('#people-note').textContent=err.message}
 finally{if(peopleSession===session){peopleBusy=false;peopleWork.inert=false}}
};

function personOptions(keys,empty,pets={},groups){
 const count=id=>groups?' · '+(groups[id]||0):'';
 const options=ids=>ids.map(id=>
  '<option value="'+esc(id)+'">'+esc(displayRelative(id))+count(id)+'</option>').join('');
 const ids=Object.keys(pets);
 return '<option value="">'+esc(empty)+'</option>'+options(keys)+
  (ids.length?'<optgroup label="'+esc('Pets')+'">'+options(ids)+'</optgroup>':'');
}
function peoplePosition(state){
 if(!state.card||['guided','focus','checks'].includes(state.view))return '';
 const group=state.groups?.find(g=>g.offset===state.offset);
 const position='Group '+(state.offset+1)+' of '+state.total;
 return group?position+'   ·   '+'Photos shown · '+state.card.faces.length+' of '+group.count:position;
}
function peopleReceipt(action,selected,shown){
 if(!['confirm','dismiss','later','reject','reopen'].includes(action))return '';
 const saved=action==='confirm'?'Faces confirmed · ':action==='dismiss'?'Faces set aside · ':
  action==='reopen'?'Faces returned to review · ':action==='reject'?'Name ruled out for faces · ':'Faces moved to Later · ';
 return saved+selected+(shown>selected?'   ·   '+'Left unchanged · '+(shown-selected):'');
}
function updatePeopleSelection(){
 if(!peopleState?.card)return;
 const chosen=[...document.querySelectorAll('#people-grid input:checked')];
 const name=$('#people-name');
 const assigned=new Set(peopleState.card.faces.filter(f=>chosen.some(box=>box.value===f.id)).flatMap(f=>f.assigned));
 for(const option of name.options)option.disabled=assigned.has(option.value);
 if(assigned.has(name.value))name.value='';
 const pet=peopleState.pets?.[name.value];
 const help=$('#people-pet-help');
 help.hidden=!pet||peopleState.view==='done'||!chosen.length;
 help.textContent=pet?'Pet suggestions use only confirmed pets. You choose every name. Examples · '+pet.examples:'';
 const status=input=>input.closest('article').querySelector('img').dataset.ready;
 const ready=input=>status(input)==='yes';
 const loaded=chosen.every(ready);
 const pending=chosen.some(input=>!status(input));
 const {card,view}=peopleState;
 const all=chosen.length===card.faces.length;
 const none=chosen.length===0;
 const selected=new Set(chosen.map(box=>box.value));
 const first=new Map(),conflicts=new Set();
 if(view!=='done')card.faces.forEach((f,i)=>{
  if(!selected.has(f.id))return;
  const photo=f.samePhotoAs||i+1;
  if(first.has(photo))conflicts.add(first.get(photo)).add(i+1);
  else first.set(photo,i+1);
 });
 $('#people-conflict').textContent=conflicts.size?'Select one face per photo to confirm a name. Check faces · '+[...conflicts].join(', '):'';
 $('#people-picked').textContent='Selected faces · '+chosen.length+' of '+card.faces.length;
 $('#people-all').hidden=all;
 $('.people-confirm').hidden=view==='done'||none;
 // This action refers to the question, never to the dropdown or to a subset.
 const canReject=view!=='done'&&!!card.member&&(all||none);
 $('#people-ruleout').hidden=!canReject;
 $('[data-people-action="reject"]').disabled=!canReject||![...document.querySelectorAll('#people-grid input')].every(ready);
 for(const btn of peopleWork.querySelectorAll('.people-secondary [data-people-action]')){
  // Setting faces aside or returning them to review assigns no name.
  btn.disabled=none||pending;
 }
 $('[data-people-action="confirm"]').disabled=none||!loaded||!name.value||conflicts.size>0;
}
function drawChecks(state){
 const g=state.checks,active=!!state.card;
 $('#round-number').textContent='Round '+g.number+' / '+g.rounds;
 $('#round-title').textContent=active?'Face '+(g.used+1)+' / '+g.size:g.more?'Round complete':'Face checks complete';
 const meter=$('#round-meter');
 meter.hidden=!active;meter.max=Math.max(g.size,1);meter.value=g.used;
 $('#round-description').textContent=active?'A mix of uncertain suggestions and random checks. Automatic naming is off.':
  'Only random checks count toward the 1% error target for each person. Automatic naming stays off.';
 $('#round-facts').textContent='Answers saved · '+g.done+' / '+g.total;
 const advance=$('#round-advance');
 advance.hidden=!g.more;
 advance.textContent='Start round '+(g.number+1);
 $('#round-open').hidden=active;
 $('#round-open').className='text-button';
 const report=$('#check-report');
 report.hidden=active;
 if(!active){
  const summary=document.createElement('strong');
  summary.textContent='Verification by person';
  report.append(summary);
  for(const [id,v] of Object.entries(g.verification)){
   const row=document.createElement('div');
   const name=document.createElement('span');
   name.textContent=displayRelative(id);
   const detail=document.createElement('span');
   detail.textContent='Correct · '+v.right+'   /   '+'Wrong · '+v.wrong+'   /   '+'Uncertain · '+v.unsure;
   row.append(name,detail);report.append(row);
  }
  const note=document.createElement('small');
  note.textContent='These results are preliminary. An uncertain answer cannot count as a correct match.';
  report.append(note);
 }
}
function drawCheckCard(state){
 const f=state.card.faces[0],choices=$('#check-choices'),pick=$('#check-name');
 $('#check-correct').open=false;
 pick.innerHTML=personOptions(Object.keys(state.examples).filter(m=>m!==state.card.member&&!f.assigned.includes(m)),'Choose a person');
 pick.value='';
 const grid=$('#people-grid'),box=document.createElement('article');
 const date=f.awaitPeople&&!f.date?'Undated import · approve sharing in Sort imports':f.needPeople?'Private import · two named family members add this photo to the album':f.awaitPeople?'Private import · confirming a name adds this photo to the album':photoMeta(f.date,f.place,f.datePrecision)+(f.event&&f.event!==f.place?' · '+Locale.content(f.event):'');
 const path=peoplePath+'/'+f.id;
 const full=document.createElement('button');
 full.type='button';full.className='text-button';full.textContent='View full photo';
 const img=document.createElement('img');img.alt=date;
 const label=document.createElement('span');label.textContent=date;
 const show=()=>{
  const picture=peoplePicture.querySelector('img');
  picture.alt=date;picture.src=path+'/picture';
  peoplePicture.querySelector('p').textContent=date;peoplePicture.showModal();
 };
 full.onclick=show;
 const buttons=choices.querySelectorAll('button');
 const ready=()=>{
  for(const btn of buttons){
   const action=btn.dataset.check;
   btn.disabled=action==='unsure'?!img.dataset.ready:img.dataset.ready!=='yes'||(action==='correct'&&!pick.value);
  }
 };
 pick.onchange=ready;
 ready();
 img.onload=()=>{if(peopleState===state){img.dataset.ready='yes';ready()}};
 img.onerror=()=>{if(peopleState===state){img.dataset.ready='no';ready();$('#people-note').textContent='This face is unavailable. Choose “Not sure” or refresh groups.'}};
 box.append(img,label,full);grid.append(box);
 img.src=path+'/crop';
}
function updateTitle(state){
 if(!state.update||state.update==='working')return 'Updating suggestions…';
 return ['failed','off','paused'].includes(state.update)?'Suggestions unavailable':'Waiting for suggestions';
}
function updateMessage(state){
 const status={
  failed:'The last face job failed. Check Training and retry failed jobs.',
  blocked:'Another job must finish first. Check for failed jobs in Training.',
  queued:'The face check is in the queue. This page will refresh automatically.',
  retrying:'Processing encountered a problem. The server will try again.',
  off:'The face reader is off. Check the reader in Training.',
  paused:'Face processing is paused. Check recovery in the admin page.',
  waiting:'Waiting for the latest suggestions. This page will refresh automatically.',
  working:'The server is updating matches. This page will refresh automatically.'
 };
 return status[state.update]||status.waiting;
}
function drawRound(state){
 const guided=['guided','focus','checks'].includes(state.view);
 const docs=$('#round-documents');
 if(docs)docs.hidden=!guided||!!state.card||!!state.refreshing;
 const g=state.guided;
 $('#people-round').hidden=!guided;
 $('#round-verify').hidden=!state.canVerify;
 $('#round-find').hidden=state.view!=='focus';
 const petEmpty=state.view==='next'&&state.pets?.[state.person]&&!state.refreshing;
 $('.people-panel').hidden=!state.card&&(guided||petEmpty||['discover','people'].includes(state.view)||state.refreshing);
 $('#people-filter').hidden=guided||state.view==='discover';
 $('#people-progress').hidden=guided||state.view==='discover';
 $('#people-paging').hidden=guided||!state.card;
 $('#people-guidance').hidden=state.view==='checks'||(guided&&!state.card);
 $('#check-report').replaceChildren();$('#check-report').hidden=true;
 if(state.view==='checks')return drawChecks(state);
 if(!guided)return;
 const active=!!state.card;
 const count=state.view==='focus'?state.examples[state.person]||0:Object.values(state.examples).reduce((a,b)=>a+b,0);
 const number=Math.min(g.max||5,g.number+(g.prior||0));
 $('#round-number').textContent=(number>g.normal?'Optional round ':'Round ')+number+(number>g.normal?'':' / '+g.normal);
 $('#round-title').textContent=state.refreshing?updateTitle(state):active?'Groups answered · '+g.used+' / '+g.size:
  g.more?'Round complete':g.ready?'No more training groups right now':'Round complete';
 if(!active&&!g.more)$('#round-number').textContent='';
 if(state.view==='focus')$('#round-title').textContent=displayRelative(state.person)+' · '+$('#round-title').textContent;
 const progress=$('#round-meter');
 progress.hidden=!active;progress.max=g.size;progress.value=g.used;
 const explanations={
  seed:'Start with clear examples of relatives who have fewer confirmations. A round has up to ten groups.',
  era:'This fills a gap in the family’s timeline. Check how this person looked at another age.',
  missing:'These photos may be missing a name. Check the faces before adding it.',
  unknown:'These faces look alike. Choose a name only if you recognize them.'
 };
 $('#round-description').textContent=state.refreshing?updateMessage(state):active?explanations[g.why]:
  g.ready?(g.more?'You can stop here. A short extra round is available if you want to improve suggestions.':state.canVerify?'Your examples are saved. Check accuracy separately before applying names across the album.':'Your answers are saved. You can always review more faces in People.'):
  'Your answers have updated the suggestions. Start the next round when you’re ready.';
 const facts=['Confirmed faces · '+count];
 if(g.used)facts.push('Names added this round · '+g.newNames,'Examples from new events · '+g.events);
 $('#round-facts').replaceChildren(...facts.map(text=>{
  const item=document.createElement('span');item.textContent=text;return item;
 }));
 const advance=$('#round-advance');
 advance.hidden=!g.more;
 advance.textContent=(g.ready?'Try optional round ':'Start round ')+(number+1);
 $('#round-open').hidden=active||state.refreshing||state.view==='focus';
 $('#round-open').className=g.ready?'primary':'text-button';
}

// The results endpoint only serves visible photos. Compare on request, never prefetch.
function comparisonPhoto(page,card){
 if(!card?.member||page.member!==card.member||page.view!=='confirmed')return null;
 const candidates=new Set(card.faces.map(face=>String(face.id)));
 return page.photos.find(p=>!p.hidden&&p.crop&&p.face!=null&&!candidates.has(String(p.face)))||null;
}
let exampleVersion=0;
function resetComparison(){
 exampleVersion++;
 $('#people-compare').open=false;
 $('#people-compare').hidden=true;
 $('#people-example').replaceChildren();
}
$('#people-compare').addEventListener('toggle',async event=>{
 const version=++exampleVersion,box=$('#people-example'),card=peopleState?.card;
 box.replaceChildren();
 if(!event.target.open||event.target.hidden||!card?.member)return;
 box.textContent='Opening…';
 try{
  const path=resultPath+'/'+encodeURIComponent(card.member)+'?view=confirmed&offset=0&limit=24';
  const page=await api(path,undefined,tabSignal());
  if(version!==exampleVersion||card!==peopleState?.card)return;
  const photo=comparisonPhoto(page,card);
  if(!photo){box.textContent='No recent confirmed face to compare.';return}
  const img=document.createElement('img');
  img.alt=displayRelative(card.member);
  img.onerror=()=>{if(version===exampleVersion)box.textContent='This example is unavailable.'};
  img.src=photo.crop;
  box.replaceChildren(img,displayRelative(card.member)+' · '+resultPhotoLabel(photo));
 }catch(err){
  if(version===exampleVersion&&!isAbortError(err))box.textContent='This example is unavailable.';
 }
});
function drawPeople(state){
 resetComparison();
 $('#people-compare').hidden=!state.card?.member||!state.examples?.[state.card.member]||state.view==='done'||state.view==='checks';
 $('#round-info').open=!state.card||state.refreshing||state.view==='checks';
 if(peopleMode){
  resetFacesTraining();
  $('#training-error').textContent='';
 }
 peopleState=state;
 const {counts,view,card,offset,total,examples}=state;
 const done=view==='done',checking=view==='checks';
 peopleWork.classList.toggle('checking',checking);
 $('[data-queue="checks"]').hidden=!state.checks;
 $('#check-choices').hidden=!checking||!card;
 for(const btn of peopleWork.querySelectorAll('[data-queue]')){
  btn.setAttribute('aria-pressed',String(btn.dataset.queue===view));
  const badge=btn.querySelector('b');
  if(badge)badge.textContent=btn.dataset.queue==='people'&&state.directory?state.directory['@named']+state.directory['@unknown']:counts[btn.dataset.queue]??'';
 }
 const indexNote=$('#people-index');
 indexNote.hidden=!state.waitingIndex;
 indexNote.textContent=state.waitingIndex?'Imported photos outside the current face index · '+state.waitingIndex:'';
 const update=$('#people-update');
 update.hidden=!state.refreshing;
 update.querySelector('span').textContent=state.refreshing?
  (['guided','focus'].includes(view)?'':updateMessage(state)):'';
 update.querySelector('a').href=location.pathname+'#admin-training';
 const quick=$('#guided-person');
 $('#guided-person-field').hidden=!['guided','focus'].includes(view);
 quick.innerHTML=personOptions(Object.keys(examples),'Whole family');
 quick.value=view==='focus'?state.person:'';
 const filter=$('#people-filter');
 filter.innerHTML=personOptions(Object.keys(examples),'All suggestions',state.pets,state.byMember);
 if(state.directory){
  const n=state.directory;
  const labels=[['','All pending',n['@named']+n['@unknown']],['@named','Suggested name',n['@named']],['@unknown','No name yet',n['@unknown']],['@later','Later',n['@later']]];
  filter.firstElementChild.remove();
  filter.insertAdjacentHTML('afterbegin',labels.map(([value,label,count])=>'<option value="'+value+'">'+esc(label)+' · '+count+'</option>').join(''));
 }
 filter.value=state.person;
 drawRound(state);
 relativeGroups(state);
 petGroups(state);
 const instructions=$('#people-manual');
 instructions.hidden=false;
 instructions.textContent=checking?'Check suggestions before turning on automatic naming.':
  done?'Review a past decision or return selected faces for another look.':
  state.person==='@later'?'These groups are undecided. Name them now or return them for review.':
  ['guided','focus'].includes(view)?'Start here to teach the album names in short rounds. You can stop after any round.':
  'Optional review. One person can appear in several groups. You can finish Quick setup without reviewing them all.';
 const progress=[];
 if(!state.pets?.[state.person]){
  const confirmed=state.person&&!state.person.startsWith('@')?examples[state.person]||0:Object.values(examples).reduce((a,b)=>a+b,0);
  progress.push('Confirmed faces · '+confirmed);
 }
 $('#people-position').textContent=peoplePosition(state);
 if(state.directory)progress.push('All pending'+' · '+(state.directory['@named']+state.directory['@unknown']),'Later'+' · '+state.directory['@later'],'Reviewed'+' · '+counts.done);
 else if(!state.person&&state.byMember)progress.push('Groups without a suggested name · '+(state.byMember['']||0));
 $('#people-progress').textContent=progress.join('   ·   ');
 $('#people-prev').disabled=!offset;
 $('#people-next').disabled=offset+1>=total;
 $('[data-people-action="undo"]').hidden=!state.undo;
 $('#people-help').hidden=$('#people-actions').hidden=!card;
 const grid=$('#people-grid');
 grid.replaceChildren();
 const title=$('#people-question'),source=$('#people-source');
 source.textContent='';
 if(!card){
  title.textContent=state.refreshing?updateTitle(state):view==='next'&&state.person?'No suggestions for this name right now.':'No groups here';
  return;
 }
 if(checking){
  $('#people-help').hidden=$('#people-actions').hidden=true;
  title.textContent='Is this '+displayRelative(card.member)+'?';
  drawCheckCard(state);
  return;
 }
 const name=card.member?displayRelative(card.member):'';
 source.textContent=done?'Your decision':state.pets?.[card.member]?'Suggested from confirmed pets':card.learned?'Based on your confirmations':name?'Suggested from library tags':'Similar faces';
 title.textContent=done?(name||'Not a family member'):name?'Is this '+name+'?':'Who is this?';
 for(const f of card.faces){
  const tile=document.createElement('article');
  const label=f.awaitPeople&&!f.date?'Undated import · approve sharing in Sort imports':f.needPeople?'Private import · two named family members add this photo to the album':f.awaitPeople?'Private import · confirming a name adds this photo to the album':photoMeta(f.date,f.place,f.datePrecision)+(f.event&&f.event!==f.place?' · '+Locale.content(f.event):'');
  tile.innerHTML='<label><img alt=""><input type="checkbox" checked><span></span></label><button type="button" class="text-button">View full photo</button>';
  const input=tile.querySelector('input'),img=tile.querySelector('img');
  input.value=f.id;
  tile.querySelector('span').textContent=label;
  input.onchange=updatePeopleSelection;
  img.onload=()=>{if(peopleState===state){img.dataset.ready='yes';updatePeopleSelection()}};
  img.onerror=()=>{if(peopleState===state){img.dataset.ready='no';$('#people-note').textContent='A photo is unavailable. Uncheck it or set it aside.';updatePeopleSelection()}};
  const path=peoplePath+'/'+f.id;
  img.src=path+'/crop';
  tile.querySelector('button').onclick=()=>{
   const picture=peoplePicture.querySelector('img');
   picture.alt=label;
   picture.src=path+'/picture';
   peoplePicture.querySelector('p').textContent=label;
   peoplePicture.showModal();
  };
  grid.append(tile);
 }
 const member=$('#people-name');
 const pets=view==='focus'?undefined:state.pets;
 member.innerHTML=personOptions(Object.keys(examples),pets?'Choose a person or pet':'Choose a person',pets);
 member.value=card.member;
 member.disabled=view==='focus';
 $('[data-people-action="reject"]').textContent=(card.faces.length===1?'This isn’t ':'None of these are ')+name;
 $('[data-people-action="later"]').hidden=state.person==='@later'||!['people','next','guided','discover','focus'].includes(view);
 $('[data-people-action="dismiss"]').hidden=done;
 $('[data-people-action="reopen"]').hidden=state.person!=='@later'&&!['later','done'].includes(view);
 updatePeopleSelection();
}
function waitForPeople(state,attempt){
 stopPeopleTimer();
 if(!state.refreshing||state.card)return;
 if(attempt>=30)$('#people-note').textContent='Still waiting. You can leave this page and return later.';
 const session=peopleSession;
 peopleTimer=setTimeout(()=>{
  peopleTimer=null;
  if(session!==peopleSession||peopleState!==state||peopleWork.hidden||peopleBusy)return;
  // Only retry the read. Never replay a decision or replace an active card.
  loadPeople(state.view,state.person,state.offset,'',attempt+1);
 },attempt>=30?30000:Math.min(8000,2000+attempt*500));
}
async function refreshAfterConflict(before,session,version){
 // The index may have changed between viewing and saving. Only retry the read.
 const {view,person,offset}=before;
 const chosen=new Set([...document.querySelectorAll('#people-grid input:checked')].map(box=>box.value));
 const name=$('#people-name').value;
 const retry=$('#people-retry');
 let current;
 try{
  current=await api(peoplePath+'?'+new URLSearchParams({view,person,offset}),undefined,tabSignal());
 }catch(err){
  if(isAbortError(err))return;
 }
 if(session!==peopleSession||version!==navigation)return;
 if(!current?.available){
  retry.textContent='Nothing was saved. Refresh groups to try again.';
  $('#people-actions').hidden=$('#check-choices').hidden=$('#round-advance').hidden=true;
 }else{
  drawPeople(current);
  const same=current.card&&current.view===view&&current.person===person&&JSON.stringify(current.card)===JSON.stringify(before.card);
  if(current.card&&view!=='checks'){
   for(const box of document.querySelectorAll('#people-grid input'))box.checked=!!same&&chosen.has(box.value);
   if(same)$('#people-name').value=name;
   updatePeopleSelection();
  }
  retry.textContent=same?'Nothing was saved. Check your selection and confirm again.':
   'Nothing was saved. The list changed. Review the latest suggestions before answering.';
  waitForPeople(current,0);
 }
 retry.scrollIntoView({block:'nearest'});
}
async function loadPeople(view='guided',person='',offset=0,action='',attempt=0,pageChange=false){
 if(peopleBusy)return;
 stopPeopleTimer();
 const session=peopleSession,version=navigation;
 const note=$('#people-note'),saved=$('#people-saved');
 // Keep the receipt across read-only polling, never across a new action or navigation.
 if(!attempt)saved.textContent=$('#people-retry').textContent='';
 let receipt='';
 peopleBusy=true;
 peopleWork.inert=true;
 peopleWork.setAttribute('aria-busy','true');
 note.textContent='';
 try{
  let next;
  if(action){
   const {revision,view,person,offset,undo}=peopleState;
   const {card}=peopleState;
   const check=view==='checks';
   const faces=check?(card?.faces.map(f=>f.id)||[]):action==='reject'?card.faces.map(f=>f.id):
    [...document.querySelectorAll('#people-grid input:checked')].map(input=>input.value);
   const member=check?(action==='correct'?$('#check-name').value:card?.member||''):action==='reject'?card.member:$('#people-name').value;
   if(action==='correct')action='confirm';
   next=await api(peoplePath+'/decide',{action,faces,member,revision,view,person,offset,batch:undo});
   if(!check)receipt=peopleReceipt(action,faces.length,card?.faces.length||0);
   if(view==='discover'&&action==='confirm'&&!peopleState.pets?.[member]&&session===peopleSession&&version===navigation){
    // The decision already succeeded. A failed follow-up cannot undo it.
    try{next=await api(peoplePath+'?'+new URLSearchParams({view:'focus',person:member}),undefined,tabSignal())}
    catch(e){if(!isAbortError(e)&&session===peopleSession&&version===navigation)note.textContent='Answer saved. Refresh groups to see the latest suggestions.'}
   }
  }else next=await api(peoplePath+'?'+new URLSearchParams({view,person,offset}),undefined,tabSignal());
  if(session!==peopleSession||version!==navigation)return;
  if(!next.available){resetPeople();$('#admin-status').textContent='People review is not enabled on this server.';return}
  peopleWork.hidden=false;
  if(receipt)saved.textContent=receipt;
  drawPeople(next);
  if(action&&recognition?.kind==='people')refreshRecognition(recognition);
  peopleWork.inert=false;
  waitForPeople(next,attempt);
  if(['people','discover'].includes(next.view)&&pageChange===true){
   const range=$('#relative-range');
   range.focus({preventScroll:true});
   range.scrollIntoView({block:'start'});
   return;
  }
  if(pageChange==='open'&&next.card){
   $('#people-question').focus({preventScroll:true});
   $('.people-panel').scrollIntoView({block:'start'});
   return;
  }
  if(action==='advance')$('#round-title').focus({preventScroll:true});
  else if(action==='reject')toast('Name ruled out. Find these faces in People under Later.');
  else if(action)toast(action==='undo'?'Decision undone':action==='confirm'?(next.refreshing?'Answer saved.':'Confirmed. Suggestions updated.'):'Review updated');
  const heading=['guided','focus','checks'].includes(next.view)?$('#round-title'):$('#people-question');
  if(receipt&&next.view==='people')saved.scrollIntoView({block:'nearest'});
  else if(!attempt&&heading.getBoundingClientRect().top<0)peopleWork.scrollIntoView({block:'start'});
 }catch(err){
  if(isAbortError(err)||session!==peopleSession||version!==navigation)return;
  if(attempt&&peopleState?.refreshing&&(!err.status||err.status>=500)){
   waitForPeople(peopleState,attempt+1);
  }
  const failed=peopleState?.card?.faces.findIndex(f=>f.id===err.body?.unavailableFace)??-1;
  if(err.status===409&&failed>=0){
   const input=document.querySelectorAll('#people-grid input')[failed];
   note.textContent=input?'Nothing was saved. Uncheck this face or set it aside. Face · '+(failed+1):
    'Nothing was saved. Choose “Not sure” or refresh groups.';
   if(input){
    const tile=input.closest('article');
    tile.querySelector('img').dataset.ready='no';
    input.setAttribute('aria-invalid','true');
    input.setAttribute('aria-describedby','people-note');
    updatePeopleSelection();
   }else if(peopleState.view==='checks'){
    $('#people-grid img').dataset.ready='no';
    $('#check-name').onchange();
   }
   note.scrollIntoView({block:'nearest'});
  }else if(err.status===409&&action&&peopleState){
   return await refreshAfterConflict(peopleState,session,version);
  }else if(err.status===409){
   note.textContent='This group changed. Refresh groups before confirming.';
   $('#people-actions').hidden=$('#check-choices').hidden=true;$('#round-advance').hidden=true;
  }else note.textContent=err.message;
  if(peopleWork.hidden)$('#admin-status').textContent=note.textContent;
 }finally{
  if(session===peopleSession){peopleBusy=false;peopleWork.inert=false;peopleWork.removeAttribute('aria-busy')}
 }
}
peoplePicture.onclose=()=>peoplePicture.querySelector('img').removeAttribute('src');
$('#people-name').onchange=updatePeopleSelection;
$('#guided-person').onchange=ev=>loadPeople(ev.target.value?'focus':'guided',ev.target.value);
$('#people-filter').onchange=ev=>loadPeople(peopleState.view,ev.target.value);
peopleWork.onclick=ev=>{
 const btn=ev.target.closest('button');
 if(!btn||peopleBusy||!peopleState)return;
 const {view,person,offset}=peopleState;
 if(btn.id==='people-all'){
  for(const input of document.querySelectorAll('#people-grid input'))input.checked=true;
  updatePeopleSelection();
  return;
 }
 if(btn.dataset.petFilter)return loadPeople('people',btn.dataset.petFilter);
 if(btn.id==='pet-browse')return loadPeople('people','@unknown');
 if(['people','discover'].includes(view)&&btn.id==='relative-prev')return browseRelatives(relativePage(peopleState).number-1);
 if(['people','discover'].includes(view)&&btn.id==='relative-next')return browseRelatives(relativePage(peopleState).number+1);
 if(btn.dataset.recurring!==undefined)return loadPeople(view,person,Number(btn.dataset.recurring),'',0,'open');
 if(btn.dataset.check&&view==='checks')return loadPeople(view,'',0,({yes:'confirm',no:'reject',unsure:'later',correct:'correct'})[btn.dataset.check]);
 if(btn.dataset.queue)loadPeople(btn.dataset.queue);
 if(btn.dataset.peopleAction)loadPeople(view,person,offset,btn.dataset.peopleAction);
 if(btn.id==='people-next')loadPeople(view,person,offset+1);
 if(btn.id==='people-prev')loadPeople(view,person,offset-1);
 if(btn.id==='people-refresh')loadPeople(view,person,offset);
 if(btn.id==='round-find')loadPeople('people','@unknown');
 if(btn.id==='round-verify'&&peopleState.canVerify){
  const before=peopleState;
  loadAutoName().then(()=>{
   if(before===peopleState)$('#training-autoname').scrollIntoView({block:'start'});
  });
 }
};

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
   ? 'Unchecked frames will be hidden from the album. You can restore them later from Hidden photos.'
   : 'No frames from this group will stay visible. You can restore them later from Hidden photos.';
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
 const site=settings.site,field=(lang,key,label,max)=>`<label>${label}<input name="${key}.${esc(lang)}" maxlength="${max}" value="${esc(site[key][lang]||'')}"></label>`;
 $('#settings-languages').innerHTML=site.languages.map(l=>`<fieldset class="settings-language"><legend>${esc(languageNames[l]||l)}${l===site.sourceLanguage?' · main language':''}</legend>${field(l,'title','Album name',60)}${field(l,'caption','Caption under the name',80)}${field(l,'uploadNote','Note on the upload page (may be left empty)',300)}</fieldset>`).join('');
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
 const next=await api('/api/admin/settings',undefined,tabSignal());
 if(version!==navigation)return;
 settings=next;renderSettings();rememberForm('settings');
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
function memberBlock(m,isNew){
 const isPet=m.kind==='pet';
 const group=resolveMemberGroup(m);
 const used=Object.values(m.use||{}).reduce((a,b)=>a+b,0),c=m.counts||{tagged:used};
 // Every route that puts this person on a photo counts: library names, confirmed faces and names found by the album.
 const counts=[c.tagged&&'Tagged in photo libraries · '+c.tagged,c.confirmed&&(isPet?'Named by you · ':'Confirmed by you · ')+c.confirmed,
  c.found&&'Found by the album · '+c.found,c.waiting&&'Waiting for an accuracy check · '+c.waiting].filter(Boolean);
 const onPhotos=counts.length>0,kept=onPhotos||m.linked;
 const names=family.languages.map(l=>`<label>Person’s name · ${esc(languageNames[l]||l)}${l===family.sourceLanguage?' (main language)':''}<input name="name.${esc(l)}" maxlength="40" ${l===family.sourceLanguage?'required data-main-name':''} value="${esc(m.name[l]||'')}"></label>`).join('');
 const groupField=isPet
  ?`<label class="member-group-field">Group<select name="group" disabled><option value="pets" selected>Pets</option></select></label>`
  :`<label class="member-group-field">Group<select name="group">${['family','relatives','friends'].map(g=>`<option value="${g}"${g===group?' selected':''}>${MEMBER_GROUP_LABELS[g]}</option>`).join('')}</select></label>`;
 return `<fieldset class="settings-language member" data-member="${esc(m.id)}" data-member-kind="${isPet?'pet':'person'}" data-member-group="${group}">
 <legend>${isNew?(isPet?'New pet':'New person'):esc(m.name[family.sourceLanguage]||m.id)}</legend>
 <div class="member-top-row">${groupField}<div class="member-order-controls"><button type="button" class="text-button" data-member-move="-1" aria-label="Move up">↑</button><button type="button" class="text-button" data-member-move="1" aria-label="Move down">↓</button></div></div>
 ${names}
 <label class="care-alias">Names in the photo library, separated by commas<input name="aliases" maxlength="900" value="${esc(m.aliases.join(', '))}"></label>
 ${isPet?'':`<label class="member-album-field"${group==='family'?' hidden':''}><input type="checkbox" name="album"${m.album===false?'':' checked'}> Show in the album and on TV</label><p class="muted member-album-hint"${group==='family'?' hidden':''}>Off: the album still recognises this person and you can use them in highlights, but they are not in the album’s people filter or on TV.</p>`}
 ${isPet?'':`<label class="birth-field">Birthday · optional<input name="birthday" autocomplete="off" placeholder="YYYY or YYYY-MM-DD" maxlength="10" pattern="[0-9]{4}(-[0-9]{2}-[0-9]{2})?" value="${esc(m.birthday||'')}"></label>`}
 <details><summary>Advanced options</summary>
 <label>Person’s code<input name="id" maxlength="31" value="${esc(m.id)}" ${isNew?'':'readonly'}></label>
 <p>This code links imports to the right person. It stays the same after saving.</p></details>
 <p class="muted member-use">${isNew?'No photos yet.':onPhotos?counts.join(' · '):m.linked?'Kept by earlier decisions on hidden photos or in a paused check.':'No photos with this person yet.'} ${kept?'':'<button type="button" class="text-button" data-member-remove>Remove from the family</button>'}</p></fieldset>`;
}
function syncMemberGroups(){
 for(const section of document.querySelectorAll('#members-list .member-group')){
  const items=[...section.querySelectorAll('.member-group-items > .member')];
  const empty=section.querySelector('.member-group-empty');
  if(empty)empty.hidden=items.length>0;
  items.forEach((card,i)=>{
   const up=card.querySelector('[data-member-move="-1"]'),down=card.querySelector('[data-member-move="1"]');
   if(up)up.disabled=i===0;
   if(down)down.disabled=i===items.length-1;
  });
 }
}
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
  field.value=suggestedCode(row.querySelector('[data-main-name]').value,taken);
  taken.add(field.value);
 }
}
// A library name represents a set of tags. Never rewrite a photo or silently transfer face decisions.
function correctedMembers(list,source,from,to,tag){
 const a=list.find(m=>m.id===from),b=list.find(m=>m.id===to);
 if(!a||!b||a===b||a.kind==='pet'||b.kind==='pet')return null;
 const combine=tag===null;
 if(!combine&&(!a.aliases.includes(tag)||tag.toLowerCase()===a.name[source].toLowerCase()))return null;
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
 const option=m=>`<option value="${esc(m.id)}">${esc(m.name[lang])}</option>`;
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
  tag.innerHTML='<option value="">Choose a library name</option>'+
   person.aliases.filter(t=>t.toLowerCase()!==person.name[lang].toLowerCase()).map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join('')+
   '<option value="all">All names · combine duplicate profiles</option>';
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
  if(!tag.value||!to.value){err.textContent='Choose a library name and another person.';return}
  const choice=tag.value==='all'?null:tag.selectedOptions[0].textContent;
  pending=correctedMembers(family.members,lang,from.value,to.value,choice);
  if(!pending){err.textContent='Check the two profiles and their birthdays first.';return}
  const {a,b,moved,combine}=pending;
  const note=combine?'The first profile will be removed. The second keeps its name, code and group.':'Both profiles will stay in Family.';
  summary.innerHTML=`<p><strong>${esc(a.name[lang])} → ${esc(b.name[lang])}</strong></p><ul>${moved.map(t=>`<li>${esc(t)} · ${photoWord(a.use[t]||0)}</li>`).join('')}</ul><p>${note}</p><p>Original library tags stay on the photos. You can undo here before leaving or making another change.</p>`;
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
function setupProfiles(){
 for(const card of document.querySelectorAll('#members-list .member')){
  const legend=card.querySelector('legend'),toggle=document.createElement('button');
  toggle.type='button';toggle.textContent=legend.textContent;
  toggle.className='profile-toggle';
  legend.replaceChildren(toggle);
  const expand=open=>{
   card.classList.toggle('folded',!open);
   toggle.setAttribute('aria-expanded',String(open));
  };
  expand(false);
  toggle.onclick=()=>expand(card.classList.contains('folded'));
  card.addEventListener('invalid',ev=>{
   expand(true);
   const detail=ev.target.closest('details');
   if(detail)detail.open=true;
  },true);
 }
}
function renderMembers(){
 prepareCorrection();
 const buckets=Object.fromEntries(MEMBER_GROUPS.map(g=>[g,[]]));
 for(const m of family.members)buckets[resolveMemberGroup(m)].push(m);
 $('#members-list').innerHTML=MEMBER_GROUPS.map(g=>`<section class="member-group" data-group="${g}"><h3>${MEMBER_GROUP_LABELS[g]}</h3><p class="muted member-group-empty"${buckets[g].length?' hidden':''}>No one in this group yet.</p><div class="member-group-items">${buckets[g].map(m=>memberBlock(m,false)).join('')}</div></section>`).join('');
 syncMemberGroups();setupProfiles();
 $('#members-error').textContent='';
}
let petPanel=null,petOffset=0,petBusy=false;
const petSelection=new Set();
function petName(k){
 const n=petPanel.pets.find(m=>m.id===k)?.name;
 return n?.[Locale.lang]||n?.en||n?.uk||Object.values(n||{})[0]||'';
}
function updatePetCount(){
 const count=petSelection.size;
 $('#pet-scan-refresh').disabled=petBusy||count>0;
 $('#pet-count').textContent='Selected photos · '+count;
 $('#pet-save').disabled=petBusy||!count||count>200||!($('#pet-choice').value||$('#pet-new').value.trim());
 $('#pet-form').hidden=!count;
 $('#pet-skip').hidden=!count||![...petSelection].every(k=>petPanel?.photos[k]?.suggested);
 $('#pet-skip').disabled=petBusy||count>200;
 $('#pet-not-ours').disabled=petBusy||!count||count>200;
}
function renderPetPage(){
 const {photos,groups}=petPanel;
 const tile=k=>{
  const p=photos[k];
  return `<label class="pet-tile"><input type="checkbox" data-pet-photo="${esc(k)}" ${petSelection.has(k)?'checked':''}><img loading="lazy" src="${esc(p.thumb)}" data-full="${esc(p.full||p.thumb)}" alt="Pet photo"><button type="button" class="pet-zoom" data-open-full aria-label="Open full size">⤢</button><small class="pet-meta">${esc(p.waiting&&!p.date?'Waiting for review':photoMeta(p.date,p.place,p.datePrecision))}</small></label>`;
 };
 $('#pet-queue').innerHTML=groups.slice(petOffset,petOffset+8).map((g,i)=>
  `<article><div class="pet-line"><strong>Photos in group · ${g.ids.length}</strong>
  ${g.hint?`<span>Possible match · ${esc(petName(g.hint))}</span>`:''}
  <button type="button" class="text-button" data-pet-group="${petOffset+i}">Toggle group</button></div>
  <div class="pet-tiles">${g.ids.map(tile).join('')}</div></article>`).join('')||
  '<p>No unnamed pets to review. The local reader can suggest pets on new imports.</p>';
 $('#pet-range').textContent=groups.length?(petOffset+1)+'–'+Math.min(petOffset+8,groups.length)+' / '+groups.length:'';
 $('#pet-prev').disabled=!petOffset;
 $('#pet-next').disabled=petOffset+8>=groups.length;
 $('#pet-pages').hidden=groups.length<=8;
 updatePetCount();
}
let petScanTimer,petScanSequence=0;
function resetPetScan(){
 clearTimeout(petScanTimer);
 petScanSequence++;
 $('#pet-scan').hidden=true;
 $('#pet-results').hidden=false;
 $('#pet-scan-status').textContent='';
}
async function petScan(body){
 clearTimeout(petScanTimer);
 const seq=++petScanSequence,epoch=navigation;
 const live=()=>seq===petScanSequence&&epoch===navigation&&activeTool==='pets';
 const start=$('#pet-scan-start'),stop=$('#pet-scan-stop'),note=$('#pet-scan-status');
 start.disabled=stop.disabled=true;
 try{
  const result=await api('/api/admin/pets/scan',body);
  if(!live())return;
  const {state,checked,total,saved,candidates,errors,available}=result;
  const running=state==='running'||state==='stopping';
  const labels={running:'Looking for pets…',stopping:'Stopping…',stopped:'Stopped',failed:'Check interrupted. Try again.',done:'Check complete',updateReader:'Update the local readers first.'};
  $('#pet-scan').hidden=false;
  // A new comparison can invalidate the whole group's revision. Never let a user
  // select photos from an old result while new groups are being built.
  const results=$('#pet-results');
  results.hidden=running||Boolean(results.hidden&&saved);
  start.hidden=running||results.hidden;
  start.disabled=!available||state==='updateReader';
  stop.hidden=!running;
  stop.disabled=state!=='running';
  $('#pet-scan-refresh').hidden=running||!saved;
  const counts=state==='idle'?'':' · '+checked+' / '+total+' · Possible pets '+candidates+(errors?' · Errors '+errors:'');
  note.textContent=(!available?'Set up the local readers to check earlier photos.':labels[state]||'')+counts;
  if(state==='done'&&!total)note.textContent='No earlier photos need checking.';
  if(running)note.textContent+=' · Stop or wait until the check finishes to review groups.';
  if(running)petScanTimer=setTimeout(()=>{if(live())petScan()},2500);
 }catch(e){
  if(!live())return;
  if(e.status===404){resetPetScan();return}
  $('#pet-scan').hidden=false;
  note.textContent=e.message;
  petScanTimer=setTimeout(()=>{if(live())petScan()},8000);
 }
}
$('#pet-scan-start').onclick=async()=>{
 if(petSelection.size||petBusy){toast('Save or clear the selected photos first.');return}
 if(await askAdmin('pets','Check earlier photos','Start check','Check visible uploads missing pet comparisons on this computer? This can take a while. It does not change names or visibility.')){
  $('#pet-results').hidden=true;
  await petScan({action:'start',confirmed:true});
 }
};
$('#pet-scan-stop').onclick=()=>petScan({action:'stop'});
$('#pet-scan-refresh').onclick=async()=>{
 if(petBusy||petSelection.size)return;
 try{
  await loadPets();
  if(activeTool!=='pets')return;
  $('#pet-results').hidden=false;
  $('#pet-scan-start').hidden=false;
  $('#pet-scan-refresh').hidden=true;
  $('#pet-queue').focus();
 }catch(e){toast(e.message)}
};
function petReviewTile(p,action){
 const label=esc(resultPhotoLabel(p));
 return `<article><button type="button" class="result-photo" data-open-full aria-label="${label}"><img loading="lazy" src="${esc(p.thumb)}" data-full="${esc(p.full||p.thumb)}" alt="${label}"></button><small>${label}</small>${action}</article>`;
}
async function loadPets(){
 const version=navigation;
 const panel=await api('/api/admin/pets',undefined,tabSignal());
 if(version!==navigation||activeTool!=='pets')return;
 petPanel=panel;petSelection.clear();petOffset=0;
 $('#pet-choice').innerHTML='<option value="">Choose a pet</option>'+panel.pets.map(m=>`<option value="${esc(m.id)}">${esc(petName(m.id))}</option>`).join('');
 $('#pet-new').value='';
 $('#pet-examples').innerHTML=panel.imports.map(r=>`<li>Import ${r.number} ${esc(r.date)} · Named examples ${r.learned} · Unnamed ${r.unnamed} · Pending ${r.waiting}</li>`).join('')||'<li>No pet examples yet.</li>';
 $('#pet-assigned').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.manual).map(([k,p])=>
  petReviewTile(p,`<strong>${esc(petName(p.manual))}</strong><button type="button" class="text-button" data-pet-remove="${esc(k)}">Remove label</button>`)).join('');
 for(const [member,count] of Object.entries(panel.unavailable||{})){
  $('#pet-assigned').insertAdjacentHTML('beforeend',`<div><strong>${esc(petName(member))}</strong><span>Unavailable photos · ${count}</span><button type="button" class="text-button" data-pet-clear="${esc(member)}">Remove unavailable labels</button></div>`);
 }
 $('#pet-edits').hidden=!$('#pet-assigned').childElementCount;
 $('#pet-skipped').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.skipped).map(([k,p])=>
  petReviewTile(p,`<button type="button" class="text-button" data-pet-restore="${esc(k)}">Review again</button>`)).join('');
 $('#pet-skipped-list').hidden=!$('#pet-skipped').childElementCount;
 $('#pet-strangers').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.notOurs).map(([k,p])=>
  petReviewTile(p,`<button type="button" class="text-button" data-pet-ours="${esc(k)}">Our pet after all</button>`)).join('');
 $('#pet-strangers-list').hidden=!$('#pet-strangers').childElementCount;
 renderPetPage();
}
async function savePets(removed,correction=''){
 if(!petPanel||petBusy)return;
 const payload=correction==='clearUnavailable'?{action:correction,member:removed}:correction?{action:correction,photos:removed?[removed]:[...petSelection]}:removed?{action:'remove',photos:[removed]}:{action:'name',photos:[...petSelection],member:$('#pet-choice').value,name:$('#pet-new').value};
 petBusy=true;updatePetCount();
 try{
  await api('/api/admin/pets',{...payload,revision:petPanel.revision});
  toast(correction==='notOurs'?'Marked as not our pet':correction==='ours'?'Back in the list to name':correction?'Pet suggestions updated':removed?'Pet label removed':'Pet labels saved');
  await loadPets();
  if(recognition?.kind==='pets')refreshRecognition(recognition);
 }catch(e){toast(e.message);if(e.status===409)await loadPets()}
 finally{petBusy=false;updatePetCount()}
}
$('#admin-pets').addEventListener('change',e=>{
 const k=e.target.dataset.petPhoto;
 if(k){if(e.target.checked)petSelection.add(k);else petSelection.delete(k)}
 if(e.target.id==='pet-choice'&&e.target.value)$('#pet-new').value='';
 updatePetCount();
});
$('#pet-new').oninput=()=>{if($('#pet-new').value.trim())$('#pet-choice').value='';updatePetCount()};
$('#pet-form').onsubmit=e=>{e.preventDefault();savePets()};
$('#admin-pets').addEventListener('click',async e=>{
 const b=e.target.closest('button');
 if(!b||!petPanel||petBusy)return;
 if(b.dataset.petClear){
  const member=b.dataset.petClear,panel=petPanel;
  const proceed=await askAdmin('pets',petName(member)+' · '+photoWord(panel.unavailable[member]),'Remove unavailable labels','Remove this pet’s labels from all hidden, removed or set-aside photos? Restoring a photo will not restore its label.',{danger:true});
  if(proceed&&panel===petPanel)savePets(member,'clearUnavailable');
  return;
 }
 if(b.dataset.petRemove)return savePets(b.dataset.petRemove);
 if(b.dataset.petRestore)return savePets(b.dataset.petRestore,'restore');
 if(b.id==='pet-skip')return savePets(null,'skip');
 if(b.id==='pet-not-ours')return savePets(null,'notOurs');
 if(b.dataset.petOurs)return savePets(b.dataset.petOurs,'ours');
 if(b.hasAttribute('data-pet-group')){
  const ids=petPanel.groups[Number(b.dataset.petGroup)].ids;
  const all=ids.every(k=>petSelection.has(k));
  for(const k of ids)if(all)petSelection.delete(k);else petSelection.add(k);
  return renderPetPage();
 }
 if(b.id==='pet-clear'){petSelection.clear();return renderPetPage()}
 if(b.id==='pet-prev'||b.id==='pet-next'){
  petOffset+=b.id==='pet-next'?8:-8;renderPetPage();
  $('#pet-queue').focus();
 }
});

async function loadMembers(){
 const version=navigation;
 const next=await api('/api/admin/members',undefined,tabSignal());
 if(version!==navigation)return;
 family=next;correctionUndo=null;renderMembers();
}
$('#members-form').addEventListener('input',()=>{editingFamily=true});
$('#members-form').addEventListener('click',e=>{
 if(e.target.closest('#member-add,#pet-add,[data-member-move],[data-member-remove]'))editingFamily=true;
});
function addMemberRow(kind){
 const isPet=kind==='pet';
 const group=isPet?'pets':'relatives';
 const container=$(`#members-list .member-group[data-group="${group}"] .member-group-items`);
 if(!container)return;
 container.insertAdjacentHTML('beforeend',memberBlock({id:'',name:{},aliases:[],use:{},kind:isPet?'pet':'person',group},true));
 fillCodes();
 syncMemberGroups();
 container.lastElementChild?.querySelector('[data-main-name]')?.focus();
}
$('#member-add').onclick=()=>addMemberRow('person');
$('#pet-add')?.addEventListener('click',()=>addMemberRow('pet'));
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
 try{const r=await api('/api/admin/members',{members,revision:family.revision});toast(r.changed.length?'Family saved':'Nothing changed');if(window.AlbumSettings)window.AlbumSettings.members=r.members.map(({use,birthday,...m})=>m);familyChecked=true;editingFamily=false;await load();if(activeTool==='members'){$('#care-saved').hidden=false;$('#care-saved').scrollIntoView({block:'nearest'})}}catch(err){$('#members-error').textContent=err.status===409?'Family or photo tags changed. Reload and check again.':err.message}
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
 return !location.hash && reviewParams.has('stack') ? 'stacks' : 'overview';
}
function toggleTools(open){
 menu.setAttribute('aria-expanded',String(open));
 $('#care-rail').classList.toggle('expanded',open);
}
menu.onclick=()=>toggleTools(menu.getAttribute('aria-expanded')!=='true');
function updateMenus(key){
 const section=key==='stacks'?'series':key;
 const group=tools.get(section)?.closest('[data-topics]')?.dataset.topics||'more';
 for(const link of document.querySelectorAll('#care-tools [data-area]')){
  if(link.dataset.area===group)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 for(const nav of document.querySelectorAll('[data-topics]')){
  nav.hidden=nav.dataset.topics!==group||['tools','hidden','history'].includes(key);
 }
}
function directory(){
 const list=$('#tool-directory');
 list.replaceChildren();
 for(const [label,keys] of [
  ['Check and correct',['training','turns','dates']],
  ['Manage the album',['settings','accounts','limits']],
  ['Restore and protect',['removed','backup']]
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
 const heldTask={key:'held',title:'Sort imports',description:'Check names, dates, documents, screenshots and private photos.',amount:uploads,action:'Review uploads'};
 const add={key:'upload',title:'Add your first photos',description:'Start with a few photos from one day or trip.',action:'Add photos'};
 const setup={key:'members',title:'Check your family list',description:'Add the people you want to find in photos. Then try a small upload.',action:'Check names'};
 const grouping={key:'series',label:'Start',title:'Group similar photos',description:'Stack repeated shots together. You can always open a stack to see every photo.',action:'See how it works'};
 const questions={key:'series',title:'Review similar photos',description:'Review uncertain groups and choose the photo shown for each stack.',action:'Review groups',amount:groups?.open};
 const busy={key:'series',title:'Grouping photos',description:'You can leave this page while the album compares your photos.',action:'View progress',label:'In progress'};
 const people={key:'people',title:'Quick setup',description:'Start with names from your library. Review a person in up to five short rounds.',action:'View suggestions',label:inbox?.peopleReady?'Setup complete':'Optional'};
 if(inbox?.peopleChecks)Object.assign(people,{title:'Face checks',description:'Check ten faces at a time. Only you can add a name.',action:'Start checking',amount:inbox.peopleChecks,label:''});
 const covers={key:'covers',title:'Choose event covers',description:'Compare a few possible covers per event. Your picks improve the next suggestions.',label:'5 at a time'};
 const discover={key:'discover',title:'People',description:'Browse suggestions, unnamed faces and groups saved for later.',label:'Optional'};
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
 const {next,rows,empty}=carePlan(library,inbox,groups,copy,familyChecked);
 const n=value=>value.toLocaleString(Locale.locale);
 showAlbumTotals(library);
 $('#care-kicker').textContent=next.key==='album'?'All caught up':empty?'Getting started':'Next step';
 $('#care-action').textContent=next.title;
 $('#care-explain').textContent=next.key==='held'?'These photos are still private. Add the ones you want everyone to see, or set them aside.':next.key==='review'?'Some photos may be private. Check which ones your family can see.':next.description;
 if(next.amount>0)$('#care-kicker').textContent+=' · '+n(next.amount);
 if(next.label==='Optional')$('#care-kicker').textContent=next.label;
 const go=$('#care-go');go.href=careLink(next.key);go.querySelector('span').textContent=next.action;
 go.onclick=next.key==='refresh'?ev=>{ev.preventDefault();openTool(true)}:null;
 tools.get('people').hidden=!indexReadyForReview;
 const list=$('#care-tasks');
 list.replaceChildren();
 for(const task of rows){
  if(task===next)continue;
  const row=document.createElement('a');
  row.className='care-task';
  row.href=careLink(task.key);
  const icon=task.key==='upload'?$('#care-upload-icon').content.firstElementChild:tools.get(task.key).querySelector('svg');
  const done=task.done||(task.amount===0&&task.label!=='Check again');
  let label=task.label;
  if(task.amount>0)label=task.key==='series'?'Groups · '+n(task.amount):photoWord(task.amount).replace(String(task.amount),n(task.amount));
  else if(done&&!label)label=task.key==='series'?'No groups waiting':'Up to date';
  else if('amount' in task&&task.amount==null)label='Not available';
  const urgent=task.amount>0||task===next||task.key==='backup'&&(copy?.stalled||copy?.last?.ok===false);
  row.classList.toggle('done',!!done);
  row.classList.toggle('attention',!!urgent);
  row.innerHTML='<span class="care-symbol"></span><span class="care-description"><strong></strong><small></small></span><span class="care-count"></span><span class="care-chevron" aria-hidden="true"></span>';
  row.firstElementChild.append(icon.cloneNode(true));
  row.querySelector('strong').textContent=task.title;
  row.querySelector('small').textContent=task.description;
  row.querySelector('.care-count').textContent=label||'Open';
  list.append(row);
 }
}
const READY_ORDER=['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy'];
const READY_KNOWN=new Set([...READY_ORDER,'callers','archive','faces']);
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
  if(raw.id==='restoreCheck'&&typeof raw.at==='string'&&raw.at.trim())item.at=raw.at.trim();
  byId.set(raw.id,item);
 }
 const list=READY_ORDER.map(id=>byId.get(id)||{id,state:'unknown'});
 // Sent only by an album in Docker behind a published port.
 if(byId.has('callers'))list.splice(READY_ORDER.indexOf('secure')+1,0,byId.get('callers'));
 // Sent only when pictures of the first archive could not be read.
 if(byId.has('archive'))list.splice(list.findIndex(p=>p.id==='originals')+1,0,byId.get('archive'));
 if(byId.has('faces'))list.push(byId.get('faces'));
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
  backupDisk:{title:'Backup on another disk',href:'#admin-backup',action:'Open Backup',done:'Backups are stored on a separate disk.',needs:point.missingVideos?`Videos that do not fit on the backup disk: ${n(point.missingVideos)}. Space missing: ${size(point.missingSpace)}. Choose a larger disk.`:'Choose a backup folder on another disk.',off:'Backups are switched off.',unknown:point.container?CONTAINER_DISK:'Could not check right now.'},
  restoreCheck:{title:'Last restore check',href:'#admin-backup',action:'Open Backup',done:point.at?`Last checked: ${fmtDate(point.at)}`:'The latest backup passed its restore check.',needs:point.at?`Check needed. Last checked: ${fmtDate(point.at)}`:'Run a restore check on the latest backup.',off:'No backup to check yet.',unknown:'Could not check right now.'},
  waiting:{title:'Files still waiting',href:'#admin-held',action:'Open Sort imports',done:'No uploaded files are waiting to finish.',needs:typeof point.count==='number'?`Files not safely in the album yet: ${n(point.count)}`:'Some uploaded files have not finished yet.',off:'Off',unknown:'Could not check right now.'},
  originals:{title:'Missing originals',href:'#admin-backup',action:'Open Backup',done:'Every published upload has its original stored.',needs:typeof point.count==='number'?`Published uploads missing an original: ${n(point.count)}`:'Some published uploads are missing their original file.',off:'Off',unknown:'Could not check right now.'},
  archive:{title:'Unreadable archive pictures',href:'#admin-backup',action:'Open Backup',done:'Every archive picture can be compared with new uploads.',needs:point.waiting?`New uploads are waiting. Archive pictures that cannot be read: ${n(point.count||0)}. The picture folder may be missing: connect its disk or restore the folder. The album looks again every minute.`:typeof point.count==='number'?`Pictures skipped: ${n(point.count)}. New copies of them cannot be recognised. Restore the picture files from a backup, then restart the album.`:'Some archive pictures could not be read, so new copies of them cannot be recognised.',off:'Off',unknown:'Could not check right now.'},
  documents:{title:'Document and screenshot check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for documents and screenshots.',needs:'Unavailable. Check that Tesseract with English data runs on this computer, then restart the album.',off:'Missing. Install Tesseract with English data and restart the album.',unknown:'Not verified yet. Check uploads for private papers yourself until verified.'},
  privacy:{title:'Private content check',href:'#admin-training',action:'Open Training',done:'Active. Checks new uploads for private content.',needs:'Unavailable. Run setup_readers.py to repair the private content reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Run setup_readers.py or check uploads yourself until verified.'},
  faces:{title:'Face recognition',href:'#admin-training',action:'Open Training',done:'Active. Reads faces locally and suggests family members.',needs:'Unavailable. Run setup_readers.py to repair the face reader, then restart the album.',off:'Missing. Run setup_readers.py in the album environment and restart the album.',unknown:'Not verified yet. Check the face reader setup and restart the album.'}
 };
 return entries[point.id];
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
  if(point.state==='needs'&&info.href){
   const link=document.createElement('a');
   link.className='ready-link';
   link.href=info.href;
   link.textContent=info.action;
   if(info.external){link.target='_blank';link.rel='noopener noreferrer'}
   meta.append(link);
  }
  li.append(text,meta);
  list.append(li);
 }
 section.hidden=false;
}
const TRAINING_MODULES=['faces','documents','nudity','series','covers'];
const TRAINING_LABELS={
 documents:'Documents and screenshots',
 nudity:'Private content',
 series:'Similar photos',
 faces:'People',
 covers:'Event covers'
};
const TRAINING_CHOICE_LABELS={
 document:'Document',
 screenshot:'Screenshot',
 ordinary:'This is an ordinary photo',
 return:'Return to the family album',
 hide:'Hide',
 keep:'Keep',
 collapse:'Collapse into one',
 compact:'Collapse into one',
 keep_all:'Keep all',
 all:'Keep all',
 different:'Different moments',
 confirm:'Confirm',
 yes:'Confirm',
 other:'Someone else',
 not_family:'Not a family member',
 outside:'Not a family member',
 keep_current:'Keep current cover',
 current:'Keep current cover',
 first:'Use cover 1',
 second:'Use cover 2',
 third:'Use cover 3',
 unsure:'Not sure'
};
let trainingState=null,trainingRound=null,trainingBusy=false,pendingTrainingModule='',trainingHidden=null,trainingHiddenFilter='all',trainingSeriesCover='',otherFacesState=null,otherFacesTab='open',autoNameState=null,autoNameCheckState=null;
const autoNameCheckAnswers=new Map();
const trainingLastQuestions=new Map();
const trainingHiddenPicked=new Set();
let trainingHiddenLoad=0,trainingHiddenReturning=false;
let otherFacesLoad=0,autoNameLoad=0,autoNameCheckLoad=0;
// Logout and session expiry: forget the list, its ticks and any photo that was shown, and drop late replies.
function resetTrainingHidden(){
 const box=$('#training-hidden');if(box)box.hidden=true;
 const list=$('#training-hidden-list');if(list)list.replaceChildren();
 trainingHidden=null;trainingHiddenPicked.clear();trainingHiddenFilter='all';trainingHiddenLoad++;trainingHiddenReturning=false;
}
const trainingRetryKeys=new Map();
let trainingRetrySeq=0;
function trainingRetryFor(slot){
 if(!trainingRetryKeys.has(slot))trainingRetryKeys.set(slot,`tr-${Date.now().toString(36)}-${(++trainingRetrySeq).toString(36)}-${Math.random().toString(36).slice(2,6)}`);
 return trainingRetryKeys.get(slot);
}
function clearTrainingRetry(slot){trainingRetryKeys.delete(slot)}
function isNetworkError(err){return !err||typeof err.status!=='number'}
// A new check needs enough fresh candidates to reach audit.minimum (when set) and no sample already drawn.
function canStartTrainingAudit(audit){
 const min=Number.isInteger(audit?.minimum)&&audit.minimum>0?audit.minimum:1;
 return (audit?.candidates||0)>=min&&!audit?.planned;
}
function trainingAuditLine(audit,module){
 if(!audit||audit.state==='none'){
  if(module==='faces')return 'Confirm matching faces. Automatic naming has its own accuracy check.';
  if(module==='series')return 'Pick the pictures to keep together. You can open a stack to see every photo.';
  if(module==='covers')return 'Choose a cover for each event to improve future suggestions.';
 }
 const min=Number.isInteger(audit?.minimum)&&audit.minimum>0?audit.minimum:0;
 if(!audit||audit.state==='none'){
  if(min>0&&(audit?.candidates||0)<min)return `Too few photos to check yet (${audit?.candidates||0} of ${min}). Until then the album only suggests and hides nothing by itself.`;
  return 'Suggestions only: the album hides nothing by itself. Check its accuracy to turn on auto-hide.';
 }
 const total=audit.planned??audit.candidates??0;
 if(min>0&&audit.state!=='running'&&audit.state!=='paused'&&total<min){
  const errSuffix=(audit.errors||0)>0?`, errors: ${audit.errors}`:'';
  return `Too few photos to check yet (${audit.checked||0} of ${min}${errSuffix}). Until then the album only suggests and hides nothing by itself.`;
 }
 // A drawn sample is spent until a learning round changes the rule; with nothing drawn and nothing fresh, only new photos help.
 const exhausted=!['insufficient','paused'].includes(audit.state)||canStartTrainingAudit(audit)?'':(audit.planned||0)>0?' Another learning round is needed before a new check.':min>0&&(audit.candidates||0)<min?` Too few photos to check yet (${audit.candidates||0} of ${min}).`:' No new photos to check yet.';
 if(audit.state==='running'||audit.state==='insufficient')return `Checked ${audit.checked||0} of ${total} — not enough data yet.`+exhausted;
 if(audit.state==='paused')return ((audit.errors||0)>0?`Paused after a confirmed error (${audit.errors}). The album only suggests and hides nothing by itself.`:'Verification paused. The album only suggests and hides nothing by itself until it is checked again.')+exhausted;
 const pct=v=>Number.isFinite(v)?`${(v<=1?v*100:v).toFixed(1)}%`:'—';
 const errPart=(audit.errors||0)===0?'no errors':`errors: ${audit.errors}`;
 return `Checked ${audit.checked||0} of ${total}, ${errPart} · upper bound ${pct(audit.bound)} (target ${pct(audit.target)}).`+exhausted;
}
function nuditySensitivityLine(m){
 const s=m&&m.sensitivity;
 if(!s||typeof s!=='object')return '';
 const level=v=>v==='high'?'High sensitivity':v==='low'?'Low sensitivity':'Medium sensitivity';
 const parts=[];
 if(s.female)parts.push(`Female zone: ${level(s.female)}`);
 if(s.male)parts.push(`Male zone: ${level(s.male)}`);
 if(s.breast)parts.push(`Breast zone: ${level(s.breast)}`);
 return parts.length?parts.join(' · '):'';
}
// A member's name as this page shows it: the family list read from the service first (it has people added today),
// then the names the page was built with.
function memberDisplayName(id){
 const m=(family&&Array.isArray(family.members)?family.members:[]).find(x=>x&&x.id===id);
 const n=m&&m.name&&typeof m.name==='object'?m.name:{};
 return n[Locale.lang]||n[family?.sourceLanguage]||Object.values(n).find(v=>typeof v==='string'&&v)||Locale.member(id)||id;
}
function facesAgreementBlock(m){
 const rows=m&&Array.isArray(m.agreement)?m.agreement:[];
 if(!rows.length)return '';
 const policyLabel=p=>p==='person'?'Personal rule':p==='family'?'Family rule':'Starter rule';
 const items=rows.map(r=>{
  const who=memberDisplayName(r.member||''),pol=policyLabel(r.policy);
  const stats=r.per100==null?'no holdout checks yet':`checked ${r.checked||0}, mismatches ${r.wrong||0} (${Number(r.per100).toFixed(1)} per 100)`;
  return `<li>${esc(`${who}: ${stats} · ${pol}`)}</li>`;
 }).join('');
 return `<details class="faces-agreement"><summary class="muted training-audit">Agreement with library labels (not an auto-name audit):</summary><ul>${items}</ul></details>`;
}
function trainingChoiceText(code){
 return TRAINING_CHOICE_LABELS[code]||code;
}
const COVER_POSITIONS=['first','second','third'];
// Cover cards come from the service's own choice codes, in its order: first, second and third show photos[0..2],
// current keeps the event's cover. Each card sends exactly its code; unsure is a separate button.
function coverOptions(q){
 const choices=Array.isArray(q?.choices)?q.choices:[],photos=Array.isArray(q?.photos)?q.photos:[];
 const current=q&&q.current!=null&&q.current!==''?String(q.current):'';
 const out=[];
 for(const code of choices){
  if(code==='unsure')continue;
  const k=COVER_POSITIONS.indexOf(code);
  if(k>=0&&photos[k]==null)continue;
  // The event's current cover is offered once, as Keep current cover, even when it is also one of the candidates.
  if(k>=0&&current&&String(photos[k])===current&&choices.includes('current'))continue;
  const photo=k>=0?String(photos[k]):code==='current'?current:'';
  const url=photo?`/api/admin/training/photo/${encodeURIComponent(photo)}/preview`:'';
  const number=out.length+1;
  const label=trainingChoiceText(k>=0?COVER_POSITIONS[number-1]:code);
  out.push({code,photo,url,label,number});
 }
 return out;
}
// One card per cover option, numbered like its key. A private question keeps every photo closed until Show.
// On the Training page the buttons below the cards answer; on Event covers each card has its own button.
function coverCardsHTML(q,page){
 const closed=false,training=page==='training';
 const cards=coverOptions(q).map(o=>{
  const media=!o.url?'':closed
   ?`<button type="button" class="private-reveal" ${training?'data-training-reveal':'data-cover-reveal'}>Show photo</button><img class="training-photo" hidden data-src="${esc(o.url)}" alt="${esc(o.label)}">`
   :`<a href="${esc(o.url)}" target="_blank" rel="noopener"><img class="training-photo" src="${esc(o.url)}" alt="${esc(o.label)}"></a>`;
  const text=`<span class="hotkey-hint" aria-hidden="true">${o.number}</span>${esc(o.label)}`;
  const foot=training?`<p class="cover-option-label">${text}</p>`
   :`<button type="button" class="training-choice${o.number===1?' primary':''}" data-cover-answer="${esc(o.code)}" data-hotkey="${o.number}"${closed?' disabled':''}>${text}</button>`;
  return `<article class="cover-option${closed&&o.url?' is-closed':''}${o.code==='current'?' is-current':''}">${media}${foot}</article>`;
 }).join('');
 return `<div class="cover-grid">${cards}</div>`;
}
// The order of the choice buttons and keys 1–4: the cards as shown, then Not sure.
function coverChoiceOrder(q){
 const choices=Array.isArray(q?.choices)?q.choices:[];
 return [...coverOptions(q).map(o=>o.code),...(choices.includes('unsure')?['unsure']:[])];
}
function trainingRunReportText(module,run){
 const rep=run&&run.report;
 if(!rep||typeof rep!=='object')return '';
 const parts=[];
 if(module==='covers'&&typeof rep.changed==='number')parts.push(`Covers changed: ${rep.changed}`);
 if(typeof rep.collapsed==='number')parts.push(`Collapsed: ${rep.collapsed}`);
 if(typeof rep.hidden==='number')parts.push(`Hidden: ${rep.hidden}`);
 if(typeof rep.named==='number')parts.push(`Named: ${rep.named}`);
 if(typeof rep.unchanged==='number'&&parts.length)parts.push(`Unchanged: ${rep.unchanged}`);
 return parts.join(' · ');
}
function faceRevisionRetryCounts(jobs){
 return Array.isArray(jobs?.faceRevisionRetries)?jobs.faceRevisionRetries.filter(n=>Number.isInteger(n)&&n>0):[];
}
function faceRevisionRetryText(counts){
 return counts.length?`Faces paused while new photos were arriving: ${counts.join(', ')} times. They continue on their own.`:'';
}
function drawTrainingSummary(data){
 summaryData=data;
 const box=$('#training-summary');
 if(!box)return;
 const jobs=data&&data.jobs;
 const blockedMods=Array.isArray(jobs?.blockedModules)?jobs.blockedModules:[];
 const faceRetries=faceRevisionRetryCounts(jobs);
 const failures=normalizeFailures(jobs?.failures||data?.failures||(((jobs?.failedJobs??jobs?.failed)>0)?processingFailures:null));
 const trainingJobsRetry=$('#training-jobs-retry');
 if(!jobs||(!['ready','waiting','background','failed','blocked'].some(k=>Number.isInteger(jobs[k])&&jobs[k]>0)&&!blockedMods.length&&!faceRetries.length&&!failures.length)){
  box.hidden=true;if(trainingJobsRetry)trainingJobsRetry.hidden=true;
  const oldFail=$('#training-summary-failures');if(oldFail){oldFail.innerHTML='';oldFail.hidden=true}
  return;
 }
 const ready=jobs.ready||0,waiting=jobs.waiting||0,bg=jobs.background||0,failed=jobs.failed||0,blocked=jobs.blocked||0;
 const total=summaryLibrary?.totalPhotos;
 const visible=Number.isInteger(total)?AdminCounts.total(summaryLibrary):'';
 const lead=[visible?`Ready to view: ${visible}.`:activeTool==='overview'?'Album totals unavailable':`Published uploads · ${ready.toLocaleString(Locale.locale)}`];
 if(waiting)lead.push(`${waiting} waiting for your decision.`);
 if(summaryPrivacy>0)lead.push(`Privacy check · ${photoWord(summaryPrivacy)}`);
 if(bg)lead.push(`Checking the rest in the background (${bg}).`);
 $('#training-summary-lead').textContent=lead.join(' ');
 const parts=[];
 if(waiting)parts.push(`Held files: ${waiting}`);
 const optionalPending=(data.modules||[]).reduce((n,m)=>n+(m.pending||0),0);
 if(optionalPending)parts.push(`Optional improvements: ${optionalPending}`);
 if(Number.isInteger(jobs.failedJobs)){
  if(jobs.fileErrors)parts.push(`Files with errors across all imports · ${jobs.fileErrors}`);
  if(jobs.failedJobs)parts.push(`Failed background jobs · ${jobs.failedJobs}`);
 }else if(failed)parts.push(`Technical failures: ${failed}`);
 if(blocked||blockedMods.length){
  const names=blockedMods.map(id=>TRAINING_LABELS[id]||id).join(', ');
  parts.push(names?`Blocked stages (${blocked||blockedMods.length}): ${names}`:`Blocked stages: ${blocked}`);
 }
 if(faceRetries.length)parts.push(faceRevisionRetryText(faceRetries));
 $('#training-summary-detail').textContent=parts.join(' · ');
 let failList=$('#training-summary-failures');
 const detailEl=$('#training-summary-detail');
 if(!failList&&failures.length&&typeof document.createElement==='function'&&(detailEl?.after||box.append)){
  const created=document.createElement('ul');
  if(created){
   created.id='training-summary-failures';
   created.className='processing-failures';
   if(detailEl?.after)detailEl.after(created);
   else box.append(created);
   failList=created;
  }
 }
 if(failList){
  const fHtml=renderFailureItems(failures);
  failList.innerHTML=fHtml;
  failList.hidden=!fHtml;
 }
 const btn=$('#training-summary-review');
 if(btn){
  btn.hidden=!waiting&&!optionalPending;
  btn.textContent=waiting?`Review ${photoWord(waiting)}`:`Open training (${optionalPending})`;
  btn.onclick=()=>{
   if(waiting>0){
    if(location.hash==='#admin-held')openTool(true);
    else location.hash='#admin-held';
    return;
   }
   const target=(data.modules||[]).find(m=>(m.pending||0)>0);
   pendingTrainingModule=target?target.module:'';
   if(location.hash==='#admin-training')loadTraining();
   else location.hash='#admin-training';
  };
 }
 const retryBtn=$('#training-summary-retry');
 const canRetry=(jobs.failedJobs??failed)>0&&jobs.revision!==undefined&&jobs.revision!==null;
 if(retryBtn){retryBtn.hidden=!canRetry;retryBtn.onclick=()=>retryProcessingJobs(jobs.revision)}
 if(trainingJobsRetry){trainingJobsRetry.hidden=!canRetry;trainingJobsRetry.onclick=()=>retryProcessingJobs(jobs.revision)}
 box.hidden=false;
}
async function retryProcessingJobs(revision){
 if(trainingBusy||revision===undefined||revision===null)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`proc-retry:${revision}`;
 const retry=trainingRetryFor(slot);
 try{
  const res=await api('/api/admin/processing/retry',{revision,retry});
  clearTrainingRetry(slot);
  const n=Number(res&&res.retried)||0;
  toast(n>0?`Failed jobs queued again: ${n}`:'No failed jobs left to retry.');
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   toast('The album changed. Showing the latest processing status.');
   await loadTraining();
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
function trainingReaderNote(id,m){
 const rs=typeof m.readerState==='string'&&READY_STATES.has(m.readerState)?m.readerState:'';
 if(rs){
  const copy={
   documents:{
    done:'Document reader: active.',
    off:'Document reader missing. Install Tesseract with English data and restart the album.',
    needs:'Document reader unavailable. Check that Tesseract with English data runs on this computer, then restart the album.',
    unknown:'Document reader not verified yet. Check uploads for private papers yourself until verified.'
   },
   nudity:{
    done:'Private content reader: active.',
    off:'Private content reader missing. Run setup_readers.py in the album environment and restart the album.',
    needs:'Private content reader unavailable. Run setup_readers.py to repair it, then restart the album.',
    unknown:'Private content reader not verified yet. Run setup_readers.py or check uploads yourself until verified.'
   },
   faces:{
    done:'Face reader: active.',
    off:'Face reader missing. Run setup_readers.py in the album environment and restart the album.',
    needs:'Face reader unavailable. Run setup_readers.py to repair it, then restart the album.',
    unknown:'Face reader not verified yet. Check the face reader setup and restart the album.'
   }
  }[id];
  if(!copy)return '';
  const cls=rs==='off'||rs==='needs'?'training-ocr-note':'muted training-audit';
  return `<p class="${cls}">${esc(copy[rs])}</p>`;
 }
 if(id==='documents'&&m.ocr===false)return '<p class="training-ocr-note">Text recognition is not installed — documents are found less reliably.</p>';
 if(id==='nudity'&&m.enabled===false)return '<p class="training-ocr-note">Private screening is turned off on this computer.</p>';
 if(id==='faces'&&m.readerConfigured===false)return '<p class="training-ocr-note">No face reader set up.</p>';
 return '';
}
function trainingStartingNote(m){
 if(m.startingParameters!==true)return '';
 return (m.answers>0||m.rounds>0)
  ?'<p class="muted training-audit">Built-in starting parameters are fine-tuned by your family’s answers.</p>'
  :'<p class="muted training-audit">Starts from built-in starting parameters. Your answers fine-tune it for your family.</p>';
}
function questionsWaiting(n){
 const category=new Intl.PluralRules(Locale.locale).select(n);
 const words=category==='one'?'question waiting':category==='few'?'questions waiting (few)':'questions waiting';
 return n.toLocaleString(Locale.locale)+' '+words;
}
function drawTrainingCards(){
 const container=$('#training-cards');
 if(!container)return;
 if(!trainingState||!Array.isArray(trainingState.modules)){container.replaceChildren();return}
 const lead=$('#training-lead');
 const seenNotes=new Set();
 const isFilterAutoActive=m=>m.audit?.state==='passed'&&m.enabled!==false&&(typeof m.audit?.enabled!=='boolean'||m.audit.enabled===true);
 const anyPassed=trainingState.modules.some(isFilterAutoActive);
 if(lead)lead.textContent=anyPassed?'Short rounds of up to 10 questions teach the album your family’s rules. Every automatic pass can be undone.':'Short rounds of up to 10 questions teach the album your family’s rules.';
 const byId=new Map(trainingState.modules.map(m=>[m.module,m]));
 const faceRetries=faceRevisionRetryCounts(trainingState.jobs);
 const failures=normalizeFailures(trainingState.jobs?.failures||trainingState.failures||(((trainingState.jobs?.failedJobs??trainingState.jobs?.failed)>0)?processingFailures:null));
 const failuresBlock=failures.length?`<div class="training-failures" role="status"><p class="training-failures-heading">Failed background checks</p>${renderFailuresList(failures)}</div>`:'';
 container.innerHTML=failuresBlock+TRAINING_MODULES.filter(id=>byId.has(id)).map(id=>{
  const m=byId.get(id);
  const progressText=m.running&&m.progress&&Number.isInteger(m.progress.total)&&m.progress.total>0?`Scoring in the background (${m.progress.done||0} of ${m.progress.total})…`:'Scoring in the background…';
  const coverVotes=id==='covers'&&m.answers>0?Locale.count(m.answers,'choice'):'';
  const status=m.running?progressText:m.pending>0?questionsWaiting(m.pending)+(coverVotes?` · ${coverVotes}`:''):m.audit?.state==='passed'?(coverVotes?`Configured · ${m.rounds||0} rounds · ${coverVotes}`:`Configured · ${m.rounds||0} rounds`):coverVotes||(m.answers>0||m.rounds>0?`Learning: ${m.answers||0} answers`:m.startingParameters===true?'Starting parameters':'Not configured yet');
  // A second round is rejected while a question is open. Face training
  // has its own guided queue instead of a generic "more" provider.
  const primary=m.pending>0
   ?`<button type="button" class="primary" data-training-act="round" data-module="${esc(id)}">Start round</button>`
   :id==='faces'?(indexReadyForReview?
    '<a class="primary" href="?people=guided">Quick setup</a>':'<a class="text-button" href="#admin-settings">Album settings</a>'):
   m.running?'':`<button type="button" class="primary" data-training-act="more" data-module="${esc(id)}">Another round</button>`;
  const isFilterMod=id==='documents'||id==='nudity';
  const canToggleAutoHide=isFilterMod&&m.audit?.state==='passed'&&typeof m.audit?.enabled==='boolean';
  const autoTag=isFilterMod?`<span class="training-mode-tag">${isFilterAutoActive(m)?'Auto-hide active':'Suggestions only'}</span>`:'';
  const autoHideReadyNote=canToggleAutoHide&&!m.audit.enabled?'<p class="muted training-audit">Verification passed — auto-hide stays off until you turn it on.</p>':'';
  const readerNote=trainingReaderNote(id,m);
  const note=trainingStartingNote(m);
  const startingNote=seenNotes.has(note)?'':note;
  seenNotes.add(note);
  const sensText=id==='nudity'?nuditySensitivityLine(m):'';
  const sensNote=sensText?`<p class="muted training-audit">${esc(sensText)}</p>`:'';
  const missNote=id==='nudity'&&m.modelMisses>0?'<p class="training-ocr-note">Some photos could not be checked by the model.</p>':'';
  const seriesFallbackNote=id==='series'&&m.fallback===true?'<p class="muted training-audit">Using the default series rule — the learned rule did not beat it on checked examples.</p>':'';
  const agreementBlock=id==='faces'?facesAgreementBlock(m):'';
  const destinations={faces:indexReadyForReview?'?people=1':'#admin-settings',documents:'#admin-documents',nudity:'#admin-review',series:'#admin-series',covers:'#admin-covers'};
  const more=startingNote+agreementBlock;
  const faceRetryNote=id==='faces'&&faceRetries.length?`<p class="muted training-audit">${esc(faceRevisionRetryText(faceRetries))}</p>`:'';
  const hasAuditCandidates=canStartTrainingAudit(m.audit);
  const auditBtn=isFilterMod&&!m.running&&!(m.pending>0)&&hasAuditCandidates&&m.audit?.state!=='passed'&&m.audit?.state!=='running'?`<button type="button" class="text-button" data-training-act="audit" data-module="${esc(id)}">Start verification</button>`:'';
  const autoHideToggleBtn=canToggleAutoHide
   ?(m.audit.enabled
    ?`<button type="button" class="text-button" data-training-act="toggle-auto" data-module="${esc(id)}" data-next="off">Turn off auto-hide</button>`
    :`<button type="button" class="text-button" data-training-act="toggle-auto" data-module="${esc(id)}" data-next="on">Turn on auto-hide</button>`)
   :'';
  const hiddenBtn=isFilterMod?`<button type="button" class="text-button" data-training-act="hidden" data-module="${esc(id)}">Hidden by filter${m.hiddenCount>0?` (${m.hiddenCount})`:''}</button>`:'';
  const faceBtns=id==='faces'?'<button type="button" class="text-button" data-training-act="other-faces" data-module="faces">Other faces</button><button type="button" class="text-button" data-training-act="autoname" data-module="faces">Automatic naming</button>':'';
  return `<article class="training-card" data-training-module="${esc(id)}">
   <div class="training-card-head"><h3><a href="${destinations[id]}">${esc(TRAINING_LABELS[id]||id)}</a></h3><span class="training-badge">${esc(status)}</span></div>
   ${autoTag}
   <p class="muted training-audit">${esc(trainingAuditLine(m.audit,id))}</p>
   ${autoHideReadyNote}${readerNote}${sensNote}${missNote}${seriesFallbackNote}${faceRetryNote}
   <div class="training-card-actions">
    ${primary}
    ${auditBtn}${autoHideToggleBtn}${hiddenBtn}${faceBtns}
    <button type="button" class="text-button" data-training-act="runs" data-module="${esc(id)}">Run history</button>
   </div>
   ${more?`<details class="task-help"><summary>How suggestions are made</summary>${more}</details>`:''}
  </article>`;
 }).join('');
}
function canStepBackTraining(r){
 if(!r)return false;
 const stack=trainingLastQuestions.get(r.module),target=!!(r.lastQuestion||(Array.isArray(stack)&&stack.length>0));
 if(typeof r.canBack==='boolean')return r.canBack&&target;
 if(r.question)return target;
 const lastStack=trainingLastQuestions.get(r.module);
 return !!(r.lastQuestion||(Array.isArray(lastStack)&&lastStack.length>0));
}
function trainingNext(mod){
 if(mod==='faces')return '<a href="?sort=document#admin-held">Next · Check documents</a>';
 if(mod==='documents')return '<a href="?sort=sensitive#admin-held">Next · Private review</a>';
 if(mod==='nudity')return '<a href="#admin-review">Check photo privacy</a>';
 return '<a href="#admin-overview">Back to admin</a>';
}
function showTrainingResult(module,message,waiting=false){
 const result=$('#training-result');
 if(!result)return;
 result.hidden=false;
 result.dataset.waiting=waiting?module:'';
 result.innerHTML='<strong>'+esc(TRAINING_LABELS[module]||module)+'</strong><p>'+esc(message)+'</p>'+trainingNext(module);
}
function pauseTrainingRound(){
 if(!trainingRound)return;
 const module=trainingRound.module;
 trainingRound=null;drawTrainingRound();
 showTrainingResult(module,'Saved for now. You can continue any time.');
 if($('#training-result'))focusTrainingPanel($('#training-result'));
}
function drawTrainingRound(conflictNote=''){
 const previous=$('#training-result');
 if(previous)previous.hidden=true;
 const box=$('#training-round'),stage=$('#training-stage'),choicesBox=$('#training-choices'),conflict=$('#training-conflict');
 if(!box||!stage||!choicesBox)return;
 if(!trainingRound){
  trainingSeriesCover='';
  box.hidden=true;stage.replaceChildren();choicesBox.replaceChildren();
  if(conflict){conflict.textContent='';conflict.hidden=true}
  return;
 }
 const r=trainingRound;
 if(!r.question){
  if(r.answered>0){
   box.hidden=false;
   $('#training-round-title').textContent=TRAINING_LABELS[r.module]||r.module;
   $('#training-round-progress').textContent='Round finished';
   const backBtn=$('#training-round-back');
   if(backBtn)backBtn.hidden=!canStepBackTraining(r);
   if(conflict){conflict.textContent=conflictNote;conflict.hidden=!conflictNote}
   stage.innerHTML='<div><p>'+'Answers saved · '+esc(r.answered)+'</p><p class="muted">Round finished. You can step back to your last answer or start another round.</p>'+trainingNext(r.module)+'</div>';
   choicesBox.innerHTML=r.module==='faces'?
    '<a class="primary" href="?people=guided">Quick setup</a>':
    `<button type="button" class="primary" data-training-more="${esc(r.module)}">Another round</button>`;
   return;
  }
  box.hidden=true;stage.replaceChildren();choicesBox.replaceChildren();
  if(conflict){conflict.textContent='';conflict.hidden=true}
  return;
 }
 // The admin page shows every photo directly, private questions included.
 const q=r.question,isPrivate=false;
 box.hidden=false;
 const modLabel=TRAINING_LABELS[r.module]||r.module;
 $('#training-round-title').textContent=q.kind==='audit'?`${modLabel} · Verification`:modLabel;
 $('#training-round-progress').textContent=`Question ${q.position||((r.answered||0)+1)} of ${r.total||10}`;
 const backBtn=$('#training-round-back');
 if(backBtn)backBtn.hidden=!canStepBackTraining(r);
 if(conflict){
  conflict.textContent=conflictNote;
  conflict.hidden=!conflictNote;
 }
 const photos=Array.isArray(q.photos)?q.photos:[];
 if(r.module!=='series'||!photos.includes(trainingSeriesCover))trainingSeriesCover='';
 const faceCrop=q.subject&&q.subject.face?`/api/admin/people/${encodeURIComponent(q.subject.face)}/crop`:'';
 if(faceCrop){
  if(isPrivate){
   stage.innerHTML=`<div class="training-media-item is-closed"><button type="button" class="private-reveal" data-training-reveal>Show photo</button><img class="training-photo" hidden data-src="${esc(faceCrop)}" alt="Face for review"></div>`;
  }else{
   stage.innerHTML=`<div class="training-media-item"><img class="training-photo" src="${esc(faceCrop)}" alt="Face for review"></div>`;
  }
 }else if(r.module==='covers'){
  stage.innerHTML=coverCardsHTML(q,'training');
 }else{
  stage.innerHTML=photos.map(id=>{
   const url=`/api/admin/training/photo/${encodeURIComponent(id)}/preview`;
   if(isPrivate){
    return `<div class="training-media-item is-closed"><button type="button" class="private-reveal" data-training-reveal>Show photo</button><img class="training-photo" hidden data-src="${esc(url)}" alt="Photo for review"></div>`;
   }
   if(r.module==='series'&&photos.length>1){
    const picked=trainingSeriesCover===id;
    return `<div class="training-media-item${picked?' is-cover':''}"><img class="training-photo" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(id)}/full`)}" tabindex="0" alt="Photo for review"><button type="button" class="text-button training-cover-pick" data-series-cover="${esc(id)}">${picked?'Selected as cover':'Use as cover'}</button></div>`;
   }
   return `<div class="training-media-item"><img class="training-photo" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(id)}/full`)}" tabindex="0" alt="Photo for review"></div>`;
  }).join('');
 }
 const choices=r.module==='covers'?coverChoiceOrder(q):Array.isArray(q.choices)?q.choices:[];
 const reasonPicker=r.module==='nudity'&&q.kind!=='audit'
  ?'<label class="nudity-reason-field">Reason when hiding (optional)<select id="nudity-hide-reason"><option value="">No specific reason</option><option value="female">Female zone</option><option value="male">Male zone</option><option value="breast">Breast zone</option></select></label>'
  :'';
 choicesBox.innerHTML=reasonPicker+choices.map((code,i)=>{
  const label=r.module==='covers'?coverOptions(q).find(o=>o.code===code)?.label:null;
  const disabled=isPrivate&&code!=='unsure'?' disabled':'';
  return `<button type="button" class="training-choice${i===0?' primary':''}" data-training-answer="${esc(code)}" data-hotkey="${i+1}"${disabled}><span class="hotkey-hint" aria-hidden="true">${i+1}</span>${esc(label||trainingChoiceText(code))}</button>`;
 }).join('');
}
function revealTrainingPhotos(){
 const stage=$('#training-stage');
 if(!stage)return;
 for(const img of stage.querySelectorAll('img[data-src]')){
  img.src=img.dataset.src;
  img.removeAttribute('data-src');
  img.hidden=false;
 }
 for(const btn of stage.querySelectorAll('[data-training-reveal]'))btn.remove();
 for(const item of stage.querySelectorAll('.is-closed'))item.classList.remove('is-closed');
 for(const btn of document.querySelectorAll('#training-choices [data-training-answer]'))btn.disabled=false;
}
function scheduleTrainingPoll(version){
 clearTimeout(refreshTimer);
 if(activeTool==='training'&&trainingState?.modules?.some(m=>m.running)){
  refreshTimer=setTimeout(()=>{if(activeTool==='training'&&version===navigation)loadTraining()},20000);
 }
}
async function loadTraining(fromOpenTool=false){
 const version=navigation,signal=tabSignal();
 $('#training-error').textContent='';
 if($('#training-retry'))$('#training-retry').hidden=true;
 try{
  let nextState=await api('/api/admin/training',undefined,signal);
  if(version!==navigation)return;
  nextState=await attachProcessingFailures(nextState,version,signal);
  if(version!==navigation)return;
  trainingState=nextState;
  drawTrainingSummary(trainingState);
  drawTrainingCards();
  tripGuide('guide-trips',version);
  const first=$('#guide-people');
  if(first?.parentElement)first.parentElement.hidden=!indexReadyForReview;
  const notice=$('#training-result');
  if(notice&&!notice.hidden&&notice.dataset?.waiting){
   const item=trainingState.modules?.find(m=>m.module===notice.dataset.waiting);
   if(item&&!item.running){
    showTrainingResult(item.module,item.pending>0?questionsWaiting(item.pending):'No open questions in this round right now.');
    if(item.pending>0)notice.insertAdjacentHTML('beforeend',' <button type="button" class="primary">Start round</button>');
    if(item.pending>0)notice.querySelector('button').onclick=()=>openTrainingPanel({dataset:{trainingAct:'round',module:item.module}});
   }
  }
  $('#admin-training').hidden=false;
  // Redraw any open card closed when returning to the Training tab.
  if(fromOpenTool&&trainingRound)drawTrainingRound();
  if(fromOpenTool&&trainingHidden)drawTrainingHidden();
  scheduleTrainingPoll(version);
  if(pendingTrainingModule){
   const mod=pendingTrainingModule;pendingTrainingModule='';
   await openTrainingRound(mod,false);
  }
 }catch(err){
  if(isAbortError(err)||version!==navigation)return;
  if(err.status===404){trainingState=null;$('#admin-training').hidden=true;return}
  if(fromOpenTool)throw err;
  $('#admin-training').hidden=false;
  $('#training-error').textContent=err.message;
  if($('#training-retry'))$('#training-retry').hidden=false;
 }
}
async function reloadTrainingAndRound(mod,note=''){
 try{
  const next=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  trainingRound=next;
  drawTrainingRound(note);
 }catch{
  trainingRound=null;drawTrainingRound();
 }
 await loadTraining();
}
async function openTrainingRound(module,createMore=false){
 if(trainingBusy)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`more:${module}`;
 try{
  let data;
  if(createMore){
   const mod=trainingState?.modules?.find(m=>m.module===module);
   const retry=trainingRetryFor(slot);
   const moreRes=await api(`/api/admin/training/${encodeURIComponent(module)}/more`,{revision:mod?.revision??0,retry});
   clearTrainingRetry(slot);
   if(moreRes&&moreRes.running===true&&!moreRes.round){
    trainingRound=null;drawTrainingRound();
    showTrainingResult(module,'Scoring in the background…',true);
    await loadTraining();
    scheduleTrainingPoll(navigation);
    return;
   }
   data=await api(`/api/admin/training/${encodeURIComponent(module)}/round`);
  }else{
   // GET only reads; never creates a new round as a side effect.
   data=await api(`/api/admin/training/${encodeURIComponent(module)}/round`);
  }
  if(!(data.answered>0))trainingLastQuestions.delete(module);
  trainingRound=data;
  if(!data.question){
   drawTrainingRound();
   if(!(data.answered>0))showTrainingResult(module,'No open questions in this round right now.');
  }else{
   drawTrainingRound();
  }
  if(createMore)await loadTraining();
 }catch(err){
  if(createMore&&!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   await reloadTrainingAndRound(module,err.message||'The album changed. Showing the latest round.');
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function submitTrainingAnswer(answer){
 if(trainingBusy||!trainingRound||!trainingRound.question)return;
 const mod=trainingRound.module,q=trainingRound.question;
 const answered=(trainingRound.answered||0)+1;
 const version=navigation;
 const isPrivate=q.private===true||mod==='documents'||mod==='nudity';
 if(isPrivate&&answer!=='unsure'&&$('#training-stage')?.querySelector('[data-training-reveal]'))return;
 trainingBusy=true;$('#training-error').textContent='';
 const reason=mod==='nudity'&&answer==='hide'?($('#nudity-hide-reason')?.value||''):'';
 const validReason=reason==='female'||reason==='male'||reason==='breast'?reason:'';
 const cover=mod==='series'&&answer==='compact'&&trainingSeriesCover&&Array.isArray(q.photos)&&q.photos.includes(trainingSeriesCover)?trainingSeriesCover:'';
 const slot=`answer:${mod}:${q.id}:${answer}:${validReason}:${cover}`;
 const retry=trainingRetryFor(slot);
 const payload={revision:trainingRound.revision,retry,question:q.id,answer};
 if(validReason)payload.reason=validReason;
 if(cover)payload.cover=cover;
 try{
  await api(`/api/admin/training/${encodeURIComponent(mod)}/answer`,payload);
  clearTrainingRetry(slot);
  const stack=trainingLastQuestions.get(mod)||[];
  if(!stack.length||stack[stack.length-1]!==q.id)stack.push(q.id);
  trainingLastQuestions.set(mod,stack);
  const next=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  if(version!==navigation)return;
  if(!next||!(next.answered>0))trainingLastQuestions.delete(mod);
  // A closed round can already have disappeared from the active-round endpoint.
  const closed=!next?.question&&!(next?.answered>0);
  trainingRound=closed?null:next;
  drawTrainingRound();
  if(closed){
   showTrainingResult(mod,'Round finished'+' · '+'Answers saved · '+answered);
   if($('#training-result'))focusTrainingPanel($('#training-result'));
  }
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   const note=err.body&&err.body.answeredBy
    ?`Already answered by ${err.body.answeredBy}: ${trainingChoiceText(err.body.answer||'')}.`
    :(err.message||'The album changed. Showing the latest round.');
   await reloadTrainingAndRound(mod,note);
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function undoTrainingBack(){
 if(trainingBusy||!trainingRound||!canStepBackTraining(trainingRound))return;
 const mod=trainingRound.module;
 const stack=trainingLastQuestions.get(mod)||[];
 const qid=trainingRound.lastQuestion||(stack.length?stack[stack.length-1]:null)||null;
 if(!qid)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`back:${mod}:${qid}`;
 const retry=trainingRetryFor(slot);
 try{
  await api(`/api/admin/training/${encodeURIComponent(mod)}/back`,{revision:trainingRound.revision,retry,question:qid});
  clearTrainingRetry(slot);
  if(stack.length&&stack[stack.length-1]===qid)stack.pop();
  if(!stack.length)trainingLastQuestions.delete(mod);
  trainingRound=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  drawTrainingRound();
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   await reloadTrainingAndRound(mod,err.message||'The album changed. Showing the latest round.');
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function openTrainingRuns(module,targetSelector='#training-runs'){
 const box=$(targetSelector),epoch=navigation;
 if(!box)return;
 if(targetSelector==='#training-runs')$('#training-error').textContent='';
 try{
  const d=await api(`/api/admin/training/${encodeURIComponent(module)}/runs`,undefined,tabSignal());
  if(epoch!==navigation)return;
  const runs=Array.isArray(d.runs)?d.runs:[],versions=Array.isArray(d.versions)?d.versions:[];
  const runsHTML=runs.length?runs.map(run=>{
   const report=trainingRunReportText(module,run);
   return `<div class="training-run-row" data-run="${esc(run.id)}"><strong>Run #${esc(run.id)}</strong> <span class="muted">Rule v${esc(run.version)} · ${esc(run.state)}${report?` · ${esc(report)}`:''}</span> ${run.state==='done'?`<button type="button" class="text-button" data-training-undo="${esc(run.id)}" data-module="${esc(module)}" data-rev="${esc(d.revision)}">Undo this run</button>`:''}</div>`;
  }).join(''):'<p class="muted">No automatic runs yet.</p>';
  const restoreHTML=versions.length>1?`<div class="training-restore-row"><label>Restore previous rule <select data-training-restore-ver>${versions.slice(0,-1).map(v=>`<option value="${esc(v)}">Rule v${esc(v)}</option>`).join('')}</select></label><button type="button" class="text-button" data-training-restore="${esc(module)}" data-rev="${esc(d.revision)}">Restore previous rule</button></div>`:'';
  box.innerHTML=`<h3>${esc(TRAINING_LABELS[module]||module)} · Run history</h3>${runsHTML}${restoreHTML}`;
  box.hidden=false;
 }catch(err){if(isAbortError(err)||epoch!==navigation)return;if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;else toast(err.message)}
}
function hiddenFilterKindLabel(item){
 if(item.kind==='screenshot')return 'Screenshot';
 if(item.kind==='document'||item.module==='documents')return 'Document';
 return 'Private content';
}
function drawTrainingHidden(){
 const box=$('#training-hidden'),list=$('#training-hidden-list'),status=$('#training-hidden-status'),bulkBtn=$('#training-hidden-return-many');
 if(!box||!list)return;
 for(const btn of document.querySelectorAll('[data-hidden-tab]'))
  btn.setAttribute('aria-pressed',String(btn.dataset.hiddenTab===trainingHiddenFilter));
 if(!trainingHidden||!Array.isArray(trainingHidden.items)){
  box.hidden=true;list.replaceChildren();return;
 }
 const items=trainingHidden.items;
 const validKeys=new Set(items.map(it=>it.module+' '+it.photo));
 // Every redraw closes the photos again, so private content must be shown again before it can be picked.
 for(const k of [...trainingHiddenPicked])if(!validKeys.has(k)||!k.startsWith('documents '))trainingHiddenPicked.delete(k);
 if(status)status.textContent=items.length?`Hidden by filter: ${trainingHidden.total||items.length}. Returning removes only this filter’s hold, feeds the rule, and pauses auto-hide for this filter until it is verified again.`:'No photos are hidden by automatic filters.';
 if(bulkBtn)bulkBtn.hidden=trainingHiddenPicked.size===0;
 list.innerHTML=items.map(it=>{
  const key=it.module+' '+it.photo,picked=trainingHiddenPicked.has(key);
  const url=`/api/admin/training/photo/${encodeURIComponent(it.photo)}/preview`;
  const returnLabel=it.module==='documents'?'This is an ordinary photo':'Return to the family album';
  const blurred='';
  return `<article class="admin-photo training-hidden-card${picked?' picked':''}${blurred}" data-hidden-photo="${esc(it.photo)}" data-hidden-module="${esc(it.module)}">
   <label class="admin-pick"><input type="checkbox" data-hidden-pick ${picked?'checked':''} aria-label="Select this photo"></label>
   <img class="training-hidden-img" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(it.photo)}/full`)}" tabindex="0" alt="Photo for review">
   <div class="admin-photo-body">
    <small>${esc(hiddenFilterKindLabel(it))}</small>
    <small>${esc(typeof it.date==='string'?fmt(it.date):'')}${it.eventTitle?` · ${esc(Locale.content(it.eventTitle))}`:''}</small>
    <button type="button" class="admin-restore" data-hidden-return>${returnLabel}</button>
   </div>
  </article>`;
 }).join('');
 const more=$('#training-hidden-more');
 if(more)more.hidden=!(items.length<(trainingHidden.total||0));
 box.hidden=false;
}
async function loadTrainingHidden(module='all',offset=0){
 const version=navigation,load=++trainingHiddenLoad;
 $('#training-error').textContent='';
 try{
  const page=await api(`/api/admin/training/hidden?module=${encodeURIComponent(module)}&offset=${offset}&limit=48`,undefined,tabSignal());
  // A reply after logout, or after a quicker tab click, is dropped.
  if(version!==navigation||load!==trainingHiddenLoad)return;
  trainingHiddenFilter=module;
  if(offset>0&&trainingHidden&&trainingHidden.module===module&&Array.isArray(page.items))
   trainingHidden=Object.assign({},page,{module,items:trainingHidden.items.concat(page.items)});
  else trainingHidden=Object.assign({},page,{module});
  drawTrainingHidden();
 }catch(err){
  if(isAbortError(err)||version!==navigation||load!==trainingHiddenLoad)return;
  if(err.status===404){trainingHidden=null;$('#training-hidden').hidden=true;return}
  $('#training-error').textContent=err.message;
 }
}
function hiddenReturnToast(returned,stillHidden,filters=1){
 return (stillHidden>0
  ?`Returned from filter: ${returned}. Still hidden for another reason: ${stillHidden}. Use Hidden photos to restore everywhere.`
  :`Returned from filter: ${returned}`)+(filters>1?' Auto-hide for these filters is paused until they are verified again.':' Auto-hide for this filter is paused until it is verified again.');
}
// Returns {returned, stillHidden}, or null when nothing was returned. With quiet, the caller asks, reloads and reports,
// and errors are thrown to it.
async function returnHiddenFilter(module,photos,{ask=true,quiet=false}={}){
 if(!photos.length)return null;
 const version=navigation;
 if(!quiet&&trainingHiddenReturning)return null;
 if(ask&&photos.length>1&&!await askAdmin('training',`Return selected photos (${photos.length})?`,'Return selected',
  'Removes only this filter’s hold and teaches the filter not to hide them again. Photos hidden for another reason stay hidden.'))return null;
 if(version!==navigation)return null;
 const mine={};
 if(!quiet){trainingHiddenReturning=mine;$('#training-error').textContent=''}
 const slot=`return:${module}:${photos.join(',')}`;
 const retry=trainingRetryFor(slot);
 try{
  const r=await api('/api/admin/training/hidden/return',{module,photos,revision:trainingHidden?.revision??0,retry});
  clearTrainingRetry(slot);
  if(version!==navigation)return null;
  for(const id of photos)trainingHiddenPicked.delete(module+' '+id);
  const result={returned:r.returned??photos.length,stillHidden:r.stillHidden||0};
  if(trainingHidden&&typeof r.revision==='number')trainingHidden.revision=r.revision;
  if(!quiet){
   toast(hiddenReturnToast(result.returned,result.stillHidden));
   await loadTrainingHidden(trainingHiddenFilter);
   if(version===navigation)await loadTraining();
  }
  return result;
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(quiet)throw err;
  if(version!==navigation)return null;
  if(err.status===409){
   await loadTrainingHidden(trainingHiddenFilter);
   if(version===navigation){await loadTraining();toast(err.message||'The album changed. Showing the latest list.')}
  }else $('#training-error').textContent=err.message;
  return null;
 }finally{if(!quiet&&trainingHiddenReturning===mine)trainingHiddenReturning=false}
}
async function startTrainingAudit(module){
 if(trainingBusy)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`audit:${module}`;
 try{
  const mod=trainingState?.modules?.find(m=>m.module===module);
  const retry=trainingRetryFor(slot);
  await api(`/api/admin/training/${encodeURIComponent(module)}/audit`,{revision:mod?.revision??0,retry});
  clearTrainingRetry(slot);
  trainingBusy=false;
  await loadTraining();
  await openTrainingRound(module,false);
  return;
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){await loadTraining();toast(err.message||'The album changed. Showing the latest round.')}
  else $('#training-error').textContent=err.message;
 }finally{trainingBusy=false}
}
async function toggleFilterAutoHide(module,enabled){
 if(trainingBusy||(module!=='documents'&&module!=='nudity'))return;
 const mod=trainingState?.modules?.find(m=>m.module===module);
 if(!mod||mod.audit?.state!=='passed'||typeof mod.audit?.enabled!=='boolean')return;
 const version=navigation;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`filter-toggle:${module}:${mod.revision??0}:${enabled?'on':'off'}`;
 const retry=trainingRetryFor(slot);
 try{
  const res=await api(`/api/admin/training/${encodeURIComponent(module)}/toggle`,{enabled,revision:mod.revision??0,retry});
  clearTrainingRetry(slot);
  if(version!==navigation)return;
  toast(enabled
   ?(res&&res.run!=null?'Auto-hide turned on. Background pass started.':'Auto-hide turned on')
   :'Auto-hide turned off. Existing holds stay in Hidden by filter until you return them.');
  trainingBusy=false;
  await loadTraining();
  return;
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(version!==navigation)return;
  if(err.status===409){
   trainingBusy=false;
   await loadTraining();
   if(version===navigation)toast(err.message||'The album changed. Showing the latest status.');
   return;
  }
  $('#training-error').textContent=err.message;
 }finally{trainingBusy=false}
}
// Logout and session expiry: close Other faces, Automatic naming and the check batch, forget every shown face, and drop late replies.
function resetFacesTraining(){
 for(const id of ['training-other-faces','training-autoname','autoname-check']){const box=$('#'+id);if(box)box.hidden=true}
 for(const id of ['other-faces-list','autoname-list','autoname-check'])$('#'+id)?.replaceChildren();
 otherFacesState=null;otherFacesTab='open';autoNameState=null;autoNameCheckState=null;autoNameCheckAnswers.clear();
 otherFacesLoad++;autoNameLoad++;autoNameCheckLoad++;
}
// The family list lives in the Members tool. Other faces needs it for "This is…", so it is read here when it is missing.
async function loadFacesFamily(force=false){
 if(family&&!force)return true;
 const version=navigation;
 try{
  const list=await api('/api/admin/members',undefined,tabSignal());
  if(version!==navigation)return false;
  family=list;return true;
 }catch(err){
  if(!isAbortError(err)&&version===navigation&&err.status!==404)$('#training-error').textContent=err.message;
  return false;
 }
}
function drawOtherFaces(){
 const box=$('#training-other-faces'),list=$('#other-faces-list'),status=$('#other-faces-status');
 if(!box||!list)return;
 if(!otherFacesState||!Array.isArray(otherFacesState.items)){box.hidden=true;list.replaceChildren();return}
 for(const btn of document.querySelectorAll('[data-other-tab]'))btn.setAttribute('aria-pressed',btn.dataset.otherTab===otherFacesTab?'true':'false');
 const items=[...otherFacesState.items].sort((a,b)=>(b.photos||0)-(a.photos||0));
 const isSetAside=otherFacesTab==='later'||otherFacesTab==='not_relative';
 if(status)status.textContent=items.length
  ?(isSetAside?`Set-aside face groups: ${otherFacesState.total||items.length}. You can return any group to Other faces at any time.`:`Unnamed people groups: ${otherFacesState.total||items.length}. No face is ticked for you: tick only the faces you have looked at. Only ticked faces are named; the rest go to short rounds.`)
  :(isSetAside?'No set-aside face groups in this list.':'No unnamed face groups waiting right now.');
 const knownMembers=(family?.members||[]).filter(m=>m&&m.kind!=='pet');
 // A blank first choice, so a stray Confirm cannot name anyone.
 const memberOpts='<option value="" selected>Choose a person</option>'+knownMembers.map(m=>`<option value="${esc(m.id)}">${esc(memberDisplayName(m.id))}</option>`).join('');
 let content=items.map(g=>{
  const years=Array.isArray(g.years)&&g.years.length?(g.years.length>1?`${Math.min(...g.years)}–${Math.max(...g.years)}`:String(g.years[0])):'';
  const withNames=(g.oftenWith||[]).map(id=>memberDisplayName(id)).join(', ');
  const faces=(g.faces||[]).slice(0,6);
  const maybe=g.maybeSameAs?`<p class="muted">Possibly the same person: ${esc(g.maybeSameAs.name||g.maybeSameAs.member)}</p>`:'';
  const count=g.photos||faces.length||0;
  const actions=isSetAside
   ?'<button type="button" class="primary" data-other-act="return">Return to Other faces</button>'
   :`${knownMembers.length?`<label>This is… <select data-other-member>${memberOpts}</select></label><button type="button" class="primary" data-other-act="assign" disabled>Confirm</button>`:''}
    <label>New person <input type="text" data-other-new-name maxlength="40" placeholder="Name"></label>
    <label>Group <select data-other-new-group><option value="relatives" selected>Relatives</option><option value="family">Family</option><option value="friends">Friends</option></select></label>
    <button type="button" class="text-button" data-other-act="new">Add to family</button>
    <button type="button" class="text-button" data-other-act="not_relative">Not a relative</button>
    <button type="button" class="text-button" data-other-act="later">Later</button>`;
  // Admin crops are visible immediately. Tag only the faces explicitly selected.
  return `<article class="other-face-card" data-other-group="${esc(g.id)}" data-other-photos="${esc(count)}">
   <div class="training-card-head"><strong>${esc(photoWord(count))} · ${esc(eventWord(g.events||0))}</strong><span class="muted">${esc(years)}</span></div>
   ${withNames?`<p class="muted">Often with: ${esc(withNames)}</p>`:''}
   ${maybe}
   <div class="other-face-grid">${faces.map(f=>{const cropUrl=`/api/admin/people/${encodeURIComponent(f.face)}/crop`;return `<label class="other-face-tile">${isSetAside?'':`<input type="checkbox" data-other-face="${esc(f.face)}">`}<img src="${esc(cropUrl)}" alt="Face for review"><small>${esc(photoMeta(f.date,f.place,f.datePrecision))}${f.uncertain?' · Uncertain':''}</small></label>`}).join('')}</div>
   ${isSetAside?'':'<strong data-other-picked>Selected faces · 0</strong>'}
   <div class="other-face-actions">${actions}</div>
   <p role="alert" data-other-error tabindex="-1" hidden></p>
  </article>`;
 }).join('');
 const first=otherFacesState.offset||0,total=otherFacesState.total||0;
 if(total>items.length&&items.length){
  const pager=`<div class="other-face-pages"><button type="button" class="text-button" data-other-page="${first-24}"${first?'':' disabled'}>Previous page</button><span>${first+1}–${first+items.length} / ${total}</span><button type="button" class="text-button" data-other-page="${first+24}"${first+items.length<total?'':' disabled'}>Next page</button></div>`;
  content=pager+content+pager;
 }
 list.innerHTML=content;
 box.hidden=false;
}
async function loadOtherFaces(stateOrOffset=0,offsetArg=0){
 const state=typeof stateOrOffset==='string'?stateOrOffset:otherFacesTab;
 const offset=typeof stateOrOffset==='number'?stateOrOffset:offsetArg;
 const tab=(state==='later'||state==='not_relative')?state:'open';
 const version=navigation,load=++otherFacesLoad;
 const stale=()=>version!==navigation||load!==otherFacesLoad;
 $('#training-error').textContent='';
 try{
  if(tab==='open')await loadFacesFamily();
  if(stale())return;
  const q=tab==='open'?`offset=${offset}&limit=24`:`offset=${offset}&limit=24&state=${encodeURIComponent(tab)}`;
  const page=await api(`/api/admin/people/other-faces?${q}`,undefined,tabSignal());
  // A reply after logout, or after a quicker tab click, is dropped.
  if(stale())return;
  if(offset>0&&!page.items?.length&&Number.isInteger(page.total)&&offset>=page.total)
   return loadOtherFaces(tab,Math.max(0,Math.floor((page.total-1)/24)*24));
  otherFacesTab=tab;otherFacesState=page;
  drawOtherFaces();
  return page;
 }catch(err){
  if(isAbortError(err)||stale())return;
  if(err.status===404){otherFacesState=null;$('#training-other-faces').hidden=true;return}
  $('#training-error').textContent=err.message;
 }
}
async function decideOtherFace(card,action){
 const id=card.dataset.otherGroup;
 const error=card.querySelector('[data-other-error]')||$('#training-error');
 const warn=message=>{
  error.hidden=false;error.textContent=message;
  error.focus?.({preventScroll:true});error.scrollIntoView?.({block:'nearest'});
 };
 error.textContent='';
 if(card.inert)return;
 const faces=[...card.querySelectorAll('[data-other-face]:checked')].filter(el=>!el.disabled).map(el=>el.dataset.otherFace);
 const version=navigation,load=otherFacesLoad;
 const stale=()=>version!==navigation||load!==otherFacesLoad;
 const slot=`other-faces:${id}:${action}`;
 const payload={id,action,revision:otherFacesState?.revision??0};
 if(action==='assign'||action==='new')payload.faces=faces;
 if(action==='assign'){
  const member=card.querySelector('[data-other-member]')?.value;
  if(!member)return;
  if(!faces.length)return warn('Tick the faces you have looked at first.');
  payload.member=member;
 }else if(action==='new'){
  const name=(card.querySelector('[data-other-new-name]')?.value||'').trim();
  const group=card.querySelector('[data-other-new-group]')?.value||'relatives';
  if(!name)return warn('Enter a name for the new person.');
  if(!faces.length)return warn('Tick the faces you have looked at first.');
  payload.name=name;payload.group=group;
 }else if(action==='not_relative'){
  const item=(otherFacesState?.items||[]).find(x=>x.id===id);
  const count=item?.photos||Number(card.dataset.otherPhotos)||faces.length||0;
  if(!await askAdmin('training','Set this group aside as not a relative?','Not a relative',
   `Photos in this group: ${count}. The group will be set aside from Other faces. You can return it at any time from the Not a relative list.`))return;
  if(stale())return;
 }
 payload.retry=trainingRetryFor(slot);
 $('#training-error').textContent='';
 try{
  card.inert=true;
  const saved=await api('/api/admin/people/other-faces/decide',payload);
  clearTrainingRetry(slot);
  if(stale())return;
  toast(action==='new'?payload.name+' · '+'Confirmed faces · '+saved.confirmed:action==='return'?'Returned to Other faces':'Saved');
  // The new person goes into the family list, so the "This is…" choices are read again.
  if(action==='new'){await loadFacesFamily(true);if(stale())return}
  if(recognition?.kind==='people'){recognition.reload=true;refreshRecognition(recognition)}
  await loadOtherFaces(otherFacesTab,otherFacesState?.offset||0);
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(stale())return;
  if(err.status===409){
   const page=await loadOtherFaces(otherFacesTab,otherFacesState?.offset||0);
   if(version!==navigation)return;
   if(page&&page===otherFacesState){
    const status=$('#other-faces-status');
    status.textContent='Nothing was saved. The list changed. Review the latest suggestions before answering.'+' '+status.textContent;
    status.scrollIntoView?.({block:'nearest'});
   }
   toast(err.message||'The album changed. Showing the latest list.');
  }else{card.inert=false;warn(err.message)}
 }finally{card.inert=false}
}
function forgetRecoveryNote(rec){
 if(!rec||!rec.missing)return '';
 const when=rec.at?fmt(rec.at):'';
 return when?`Requests to forget a person made after ${when} are not in this backup. Check People.`:'Requests to forget a person made after this backup are not in this backup. Check People.';
}
// A check is finished when the service sends its errors (passed, not passed, or paused after it finished).
// Before that, only the progress is shown: no bound can be given yet.
function autoNameAuditText(person){
 const name=person.name||person.member,a=person.audit;
 const pct=v=>Number.isFinite(v)?`${(v<=1?v*100:v).toFixed(1)}%`:'—';
 const finished=!!a&&a.errors!=null;
 const progress=!a?'':a.planned
  ?`checked ${a.checked||0} of ${a.planned} needed (candidates: ${a.candidates||0})`
  :`checked ${a.checked||0} of ${a.candidates||0}`;
 const result=finished?`${progress}, ${(a.errors||0)===0?'no errors':`errors: ${a.errors}`}, upper bound ${pct(a.bound)} (target ${pct(a.target)})`:'';
 const fresh=a&&Number.isInteger(a.remaining)?` Faces not used in any check yet: ${a.remaining}.`:'';
 if(person.paused||a?.state==='paused')return `${name}: paused after a confirmed error — new automatic names are off.`+(finished?` ${result}.`:'')+fresh+(fresh&&a.remaining>=100?' A new check can turn it on again.':'');
 if(!a||a.state==='none')return `${name}: suggestions only, nothing is hidden by itself yet.`+(a?.planned&&a.remaining>=100?' '+progress:'');
 if(a.state==='insufficient'&&a.remaining<100&&!finished)return `${name} · `+'Independent matches needed for a new check · '+a.remaining+' / 100';
 if(!finished)return `${name}: ${progress} — not enough data yet.`+(a.state==='insufficient'?' Automatic naming stays off.':'')+fresh;
 if(a.state==='passed')return `${name}: ${result}. The check passed.`+fresh;
 return `${name}: ${result}. This check did not pass; automatic naming stays off.`+fresh;
}
function drawAutoName(){
 const box=$('#training-autoname'),list=$('#autoname-list'),status=$('#autoname-status');
 if(!box||!list)return;
 if(!autoNameState||!Array.isArray(autoNameState.people)){box.hidden=true;list.replaceChildren();return}
 const people=autoNameState.people;
 const recCount=autoNameState.recovery&&Number.isInteger(autoNameState.recovery.count)&&autoNameState.recovery.count>0?autoNameState.recovery.count:0;
 const missingNote=autoNameState.recovery&&autoNameState.recovery.missing===true&&!recCount?forgetRecoveryNote(autoNameState.recovery):'';
 const recovering=recCount>0;
 const disAttr=recovering?' disabled':'';
 if(status)status.textContent=recovering
  ?`People forgotten after this backup was made: ${recCount}. Recognition is paused. Choose a recovery action below before using automatic naming.`
  :(people.length?'A separate random check must pass for each person. One confirmed error pauses automatic naming.':'No people ready for automatic naming yet.');
 const recoveryBanner=recovering
  ?`<div class="training-ocr-note autoname-recovery"><p>${esc(`People forgotten after this backup was made: ${recCount}. Recognition is paused until you either apply those later Forgets again (removing restored prints, examples, confirmations, and automatic names for those people) or clear all recognition data from this backup. Photos themselves stay untouched.`)}</p><div class="training-card-actions"><button type="button" class="primary" data-autoname-recover="reapply">Apply the later Forgets again</button><button type="button" class="text-button" data-autoname-recover="clear">Clear recognition data</button></div></div>`
  :missingNote?`<div class="training-ocr-note autoname-recovery"><p>${esc(missingNote)}</p></div>`:'';
 list.innerHTML=recoveryBanner+people.map(p=>{
  const canEnable=p.audit?.state==='passed'&&!p.paused;
  const recent=Array.isArray(p.recent)?p.recent:[];
  // Turn on is not shown at all until this person's check has passed.
  const toggleBtn=p.enabled
   ?`<button type="button" class="text-button" data-autoname-toggle="${esc(p.member)}" data-next="off"${disAttr}>Turn off automatic naming</button>`
   :canEnable
    ?`<button type="button" class="primary" data-autoname-toggle="${esc(p.member)}" data-next="on"${disAttr}>Turn on automatic naming: ${esc(p.name||p.member)}</button>`
    :'';
  const again=!p.enabled&&(p.paused||['insufficient','paused','failed'].includes(p.audit?.state))&&Number.isInteger(p.audit?.remaining)&&p.audit.remaining>=100;
  const auditBtn=!p.enabled&&p.audit?.state==='none'?`<button type="button" class="text-button" data-autoname-audit="${esc(p.member)}"${disAttr}>Start verification</button>`
   :again?`<button type="button" class="text-button" data-autoname-audit="${esc(p.member)}"${disAttr}>Start a new check</button>`:'';
  const consent=p.audit?.applyAfter
   ?`<button type="button" class="text-button" data-autoname-toggle="${esc(p.member)}" data-next="off">Cancel automatic application</button>`
   :auditBtn&&p.audit?.remaining>=100
    ?`<label><input type="checkbox" data-apply-after> Apply this name automatically if the check passes (1% error limit). Eligible waiting photos may become visible to the family.</label>`:'';
  const checkBtn=p.audit?.state==='running'
   ?`<button type="button" class="primary" data-autoname-check="${esc(p.member)}"${disAttr}>Continue verification</button>`
   :(p.controls||0)>0
    ?`<button type="button" class="text-button" data-autoname-check="${esc(p.member)}"${disAttr}>Check system names (${esc(p.controls)})</button>`
    :'';
  const forgetBtn=`<button type="button" class="text-button" data-autoname-forget="${esc(p.member)}" data-name="${esc(p.name||p.member)}"${disAttr}>Forget this person</button>`;
  const recentHTML=recent.length?`<div class="autoname-recent">${recent.map(r=>{const cropUrl=`/api/admin/people/${encodeURIComponent(r.face)}/crop`;return `<div class="autoname-face" data-auto-face="${esc(r.face)}" data-auto-photo="${esc(r.photo)}" data-auto-member="${esc(p.member)}"><img src="${esc(cropUrl)}" alt="Face for review"><div><span class="system-name-badge">Set by the system</span><small>${esc(resultPhotoLabel(r))}${r.eventTitle?` · ${esc(Locale.content(r.eventTitle))}`:''}</small><button type="button" class="text-button" data-autoname-remove${disAttr}>Remove name</button></div></div>`}).join('')}</div>`:'';
  return `<article class="autoname-card" data-autoname-member="${esc(p.member)}">
   <div class="training-card-head"><strong>${esc(p.name||p.member)}</strong><span class="training-badge">${p.enabled?'Automatic naming on':p.paused?'Paused':'Suggestions only'}</span></div>
   <p class="muted">${esc(autoNameAuditText(p))}</p>
   ${consent}
   <div class="training-card-actions">${toggleBtn}${auditBtn}${checkBtn}${forgetBtn}</div>
   ${Number.isInteger(p.total)&&p.total>0?`<p class="muted">${esc(`Names set by the system: ${p.total}. Shown: ${recent.length}.`)}</p>`:''}
   ${recentHTML}
   ${p.nextOffset!=null&&Number.isInteger(p.nextOffset)?`<button type="button" class="text-button" data-autoname-more="${esc(p.member)}" data-offset="${esc(p.nextOffset)}"${disAttr}>Show more system names</button>`:''}
  </article>`;
 }).join('');
 box.hidden=false;
}
// The next page of one person's system names (GET …?member=&offset=, until nextOffset is null). A newer list read
// or a sign-out drops the reply; after a removal the list starts again from the first page.
let autoNameMoreBusy=0;
async function loadMoreAutoNames(member,offset){
 if(!autoNameState||autoNameState.recovery?.count>0)return;
 const version=navigation,load=autoNameLoad;
 // One page at a time per list read; a newer list read frees the button at once.
 if(autoNameMoreBusy===load)return;
 autoNameMoreBusy=load;
 $('#training-error').textContent='';
 try{
  const page=await api(`/api/admin/people/auto-name?member=${encodeURIComponent(member)}&offset=${encodeURIComponent(offset)}`,undefined,tabSignal());
  if(version!==navigation||load!==autoNameLoad||!autoNameState)return;
  const fresh=(Array.isArray(page?.people)?page.people:[]).find(x=>x&&x.member===member);
  const person=autoNameState.people.find(x=>x&&x.member===member);
  // The list changed since its first page (a removal, a new automatic name, a forgotten person): start again.
  if(!fresh||!person||page.revision!==autoNameState.revision){
   await loadAutoName();
   if(version===navigation)toast('The album changed. Showing the latest list.');
   return;
  }
  const seen=new Set((person.recent||[]).map(r=>r.face));
  person.recent=[...(person.recent||[]),...(Array.isArray(fresh.recent)?fresh.recent:[]).filter(r=>r&&!seen.has(r.face))];
  person.nextOffset=fresh.nextOffset??null;
  if(Number.isInteger(fresh.total))person.total=fresh.total;
  drawAutoName();
 }catch(err){
  if(isAbortError(err)||version!==navigation||load!==autoNameLoad)return;
  if(err.status===409){await loadAutoName();if(version===navigation)toast(err.message||'The album changed. Showing the latest list.')}
  else $('#training-error').textContent=err.message;
 }finally{if(autoNameMoreBusy===load)autoNameMoreBusy=0}
}
async function loadAutoName(member=''){
 const version=navigation,load=++autoNameLoad;
 $('#training-error').textContent='';
 try{
  const who=member||(recognition?.results&&recognition.auditMember)||(peopleMode&&peopleState?.view==='focus'?peopleState.person:'');
  const state=await api('/api/admin/people/auto-name'+(who?'?member='+encodeURIComponent(who):''),undefined,tabSignal());
  if(version!==navigation||load!==autoNameLoad)return;
  autoNameState=state;
  drawAutoName();
 }catch(err){
  if(isAbortError(err)||version!==navigation||load!==autoNameLoad)return;
  if(err.status===404){autoNameState=null;$('#training-autoname').hidden=true;return}
  $('#training-error').textContent=err.message;
 }
}
// Every Automatic naming write: its reply is dropped after logout or once a newer list was asked for.
// On 409 the list is read again and the service's reason is shown.
async function autoNameWrite(slot,url,body,done,{check=false,member=''}={}){
 const version=navigation,load=autoNameLoad,checkLoad=autoNameCheckLoad;
 const stale=()=>version!==navigation||load!==autoNameLoad||(check&&checkLoad!==autoNameCheckLoad);
 $('#training-error').textContent='';
 const retry=trainingRetryFor(slot);
 try{
  const r=await api(url,Object.assign({},body,{retry}));
  clearTrainingRetry(slot);
  if(stale())return;
  await done(r);
  if(version===navigation&&recognition?.kind==='people'){recognition.reload=true;refreshRecognition(recognition)}
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(stale())return;
  if(err.status===409){
   await loadAutoName();
   if(check&&member&&version===navigation)await loadAutoNameCheck(member);
   if(version===navigation)toast(err.message||'The album changed. Showing the latest list.');
  }else $('#training-error').textContent=err.message;
 }
}
async function toggleAutoName(member,enabled){
 if(autoNameState?.recovery?.count>0)return;
 await autoNameWrite(`autoname:${member}`,'/api/admin/people/auto-name/toggle',{member,enabled,revision:autoNameState?.revision??0},async()=>{
  toast(enabled?'Automatic naming turned on':'Automatic naming turned off');
  await loadAutoName();
 });
}
async function removeAutoName(face,photo,member){
 if(autoNameState?.recovery?.count>0)return;
 await autoNameWrite(`autoname-remove:${member}:${face}`,'/api/admin/people/auto-name/remove',{face,photo,member,revision:autoNameState?.revision??0},async r=>{
  toast(r&&r.paused?'Name removed. Automatic naming paused for this person.':'Name removed');
  await loadAutoName();
 });
}
function drawAutoNameCheck(){
 const box=$('#autoname-check');
 if(!box)return;
 if(!autoNameCheckState||!Array.isArray(autoNameCheckState.items)||!autoNameCheckState.items.length){
  box.hidden=true;box.replaceChildren();return;
 }
 const items=autoNameCheckState.items;
 const ready=items.every(it=>['yes','no','unsure'].includes(autoNameCheckAnswers.get(String(it.face))));
 const person=autoNameState?.people?.find(p=>p.member===autoNameCheckState.member);
 const audit=autoNameCheckState.audit;
 const caption=person?.name||displayRelative(autoNameCheckState.member);
 const progress=audit?.state==='running'?' · '+audit.checked+' / '+audit.planned:'';
 const rows=items.map(it=>{
  const fid=String(it.face),cur=autoNameCheckAnswers.get(fid)||'';
  // Always the admin crop route for this face; the page does not follow addresses sent with the batch.
  const url=`/api/admin/people/${encodeURIComponent(fid)}/crop`;
  const media=`<img src="${esc(url)}" alt="Face for review">`;
  return `<div class="autoname-face" data-check-face="${esc(fid)}">${media}<div><small>${esc(resultPhotoLabel(it))}</small><div class="training-card-actions"><button type="button" class="text-button${cur==='yes'?' primary':''}" data-check-ans="yes">Yes, this person</button><button type="button" class="text-button${cur==='no'?' primary':''}" data-check-ans="no">Not this person</button><button type="button" class="text-button${cur==='unsure'?' primary':''}" data-check-ans="unsure">Not sure</button></div></div></div>`;
 }).join('');
 // In a running check, a Not sure answer means the check can no longer pass: the service then needs a new check later.
 const hint=autoNameCheckState.audit?.state==='running'
  ?'“Not sure” does not count as checked. If you answer “Not sure”, this check cannot pass, and a new check will be needed later. One wrong match pauses automatic naming.'
  :'One wrong match pauses automatic naming.';
 box.innerHTML=`<div class="training-round-bar"><strong>Verification batch · ${esc(caption)}${esc(progress)}</strong><span class="muted">${esc(hint)}</span><div class="training-round-nav"><button type="button" class="text-button" data-check-close>Close</button></div></div><div class="autoname-recent">${rows}</div><div class="training-card-actions"><button type="button" class="primary" data-check-submit${ready?'':' disabled'}>Save batch</button></div>`;
 box.hidden=false;
}
function closeAutoNameCheck(){
 autoNameCheckLoad++;autoNameCheckState=null;autoNameCheckAnswers.clear();drawAutoNameCheck();
}
async function startAutoNameAudit(member,applyAfter=false){
 if(autoNameState?.recovery?.count>0)return;
 await autoNameWrite(`autoname-audit:${member}:${applyAfter}`,'/api/admin/people/auto-name/audit',{member,applyAfter,revision:autoNameState?.revision??0},async()=>{
  const version=navigation;
  await loadAutoName();
  if(version===navigation)await loadAutoNameCheck(member);
 });
}
async function loadAutoNameCheck(member){
 if(autoNameState?.recovery?.count>0)return;
 const version=navigation,load=++autoNameCheckLoad;
 $('#training-error').textContent='';
 try{
  const batch=await api(`/api/admin/people/auto-name/check?member=${encodeURIComponent(member)}`,undefined,tabSignal());
  if(version!==navigation||load!==autoNameCheckLoad)return;
  autoNameCheckState=batch;
  autoNameCheckAnswers.clear();
  drawAutoNameCheck();
  if(!autoNameCheckState?.items?.length)toast('No verification faces waiting right now.');
 }catch(err){
  if(isAbortError(err)||version!==navigation||load!==autoNameCheckLoad)return;
  if(err.status===404){autoNameCheckState=null;drawAutoNameCheck();return}
  $('#training-error').textContent=err.message;
 }
}
async function submitAutoNameCheck(){
 if(!autoNameCheckState||!Array.isArray(autoNameCheckState.items)||!autoNameCheckState.items.length)return;
 const member=autoNameCheckState.member,items=autoNameCheckState.items;
 const answers=items.map(it=>({face:it.face,answer:autoNameCheckAnswers.get(String(it.face))}));
 if(answers.some(a=>!['yes','no','unsure'].includes(a.answer)))return;
 await autoNameWrite(`autoname-check:${member}:${autoNameCheckState.revision}`,'/api/admin/people/auto-name/check',{member,revision:autoNameCheckState.revision,answers},async()=>{
  closeAutoNameCheck();
  const previous=navigation;
  toast('Saved');
  await loadAutoName();
  if(previous===navigation&&autoNameState?.people?.some(p=>p.member===member&&p.audit?.state==='running')){
   await loadAutoNameCheck(member);
  }
 },{check:true,member});
}
async function forgetAutoNamePerson(member,label){
 if(autoNameState?.recovery?.count>0)return;
 const version=navigation,load=autoNameLoad;
 const stale=()=>version!==navigation||load!==autoNameLoad;
 $('#training-error').textContent='';
 let info;
 try{
  info=await api(`/api/admin/people/auto-name/forget?member=${encodeURIComponent(member)}`);
 }catch(err){
  if(!stale())$('#training-error').textContent=err.message;
  return;
 }
 if(stale())return;
 const who=label||member;
 const detail=`Person: ${who}. Recognition data to be removed: examples: ${info.examples||0}, face prints: ${info.prints||0}, confirmations: ${info.confirmations||0}, automatic names: ${info.automatic||0}. The photos themselves stay untouched in the album.`;
 if(!await askAdmin('training','Forget this person?','Forget this person',detail,{danger:true}))return;
 if(stale())return;
 await autoNameWrite(`autoname-forget:${member}:${info.revision}`,'/api/admin/people/auto-name/forget',{member,revision:info.revision,confirm:true},async()=>{
  closeAutoNameCheck();
  toast('Recognition data removed for this person.');
  await loadAutoName();
 });
}
async function recoverAutoName(action){
 if(action!=='reapply'&&action!=='clear')return;
 const version=navigation,load=autoNameLoad;
 const count=autoNameState?.recovery?.count||0;
 const title=action==='reapply'?'Apply the later Forgets again?':'Clear recognition data?';
 const confirmLabel=action==='reapply'?'Apply the later Forgets again':'Clear recognition data';
 const detail=action==='reapply'
  ?`People forgotten after this backup: ${count}. This removes their restored face prints, examples, confirmations, and automatic names before recognition can resume. The photos themselves stay untouched.`
  :'This clears all face prints, examples, confirmations, and automatic names restored from this backup before recognition can resume. The photos themselves stay untouched.';
 if(!await askAdmin('training',title,confirmLabel,detail,{danger:true}))return;
 if(version!==navigation||load!==autoNameLoad)return;
 await autoNameWrite(`autoname-recover:${action}:${autoNameState?.revision??0}`,'/api/admin/people/auto-name/recover',{action,revision:autoNameState?.revision??0,confirm:true},async()=>{
  closeAutoNameCheck();
  toast(action==='reapply'?'Later Forgets applied again.':'Recognition data cleared.');
  await loadAutoName();
 });
}
$('#training-retry')?.addEventListener('click',()=>loadTraining());
async function openTrainingPanel(button){
 const {trainingAct:act,module:mod}=button.dataset;
 const cards=$('#training-cards'),epoch=navigation;
 if(cards.inert||trainingBusy)return;
 const panels={round:'round',more:'round',audit:'round',hidden:'hidden','other-faces':'other-faces',autoname:'autoname',runs:'runs'};
 const panel=panels[act];
 if(!panel&&act!=='toggle-auto')return;
 const label=button.textContent;
 cards.inert=true;
 cards.setAttribute('aria-busy','true');
 button.textContent='Opening…';
 try{
  if(act==='round'||act==='more')await openTrainingRound(mod,act==='more');
  else if(act==='audit')await startTrainingAudit(mod);
  else if(act==='toggle-auto')await toggleFilterAutoHide(mod,button.dataset.next==='on');
  else if(act==='hidden')await loadTrainingHidden(mod);
  else if(act==='other-faces')await loadOtherFaces('open');
  else if(act==='autoname')await loadAutoName();
  else if(act==='runs')await openTrainingRuns(mod);
 }finally{
  cards.inert=false;
  cards.removeAttribute('aria-busy');
  button.textContent=label;
 }
 if(epoch!==navigation)return;
 const error=$('#training-error');
 const notice=$('#training-result');
 const target=error.textContent?error:panel==='round'&&notice&&!notice.hidden&&$('#training-round').hidden?notice:panel?$('#training-'+panel):null;
 if(!target)return;
 if(target.hidden){
  if(panel!=='round')toast('Training is unavailable on this server version.');
  return;
 }
 // The result is below every module, sometimes several screens away.
 focusTrainingPanel(target);
}
function focusTrainingPanel(target){
 target.tabIndex=-1;
 target.focus({preventScroll:true});
 target.scrollIntoView({block:'start',behavior:'instant'});
}
$('#training-cards')?.addEventListener('click',ev=>{
 const button=ev.target.closest('[data-training-act]');
 if(button)openTrainingPanel(button);
});
$('#other-faces-tabs')?.addEventListener('click',ev=>{
 const tab=ev.target.closest('[data-other-tab]');
 if(tab)loadOtherFaces(tab.dataset.otherTab);
});
$('#other-faces-list')?.addEventListener('click',async ev=>{
 const page=ev.target.closest('[data-other-page]');
 if(page&&!page.disabled){
  const epoch=navigation;
  await loadOtherFaces(otherFacesTab,Number(page.dataset.otherPage));
  if(epoch===navigation)focusTrainingPanel($('#training-error').textContent?$('#training-error'):$('#training-other-faces'));
  return;
 }
 const b=ev.target.closest('[data-other-act]');if(!b||b.disabled)return;
 const card=b.closest('.other-face-card');if(card)decideOtherFace(card,b.dataset.otherAct);
});
// Confirm stays disabled until a person is chosen.
$('#other-faces-list')?.addEventListener('change',ev=>{
 const card=ev.target.closest('.other-face-card');
 if(card&&ev.target.matches('[data-other-face]')){
  card.querySelector('[data-other-picked]').textContent='Selected faces · '+card.querySelectorAll('[data-other-face]:checked:not(:disabled)').length;
  card.querySelector('[data-other-error]').hidden=true;
 }
 const sel=ev.target.closest?.('[data-other-member]');if(!sel)return;
 const btn=sel.closest('.other-face-card')?.querySelector('[data-other-act="assign"]');if(btn)btn.disabled=!sel.value;
});
$('#autoname-list')?.addEventListener('click',ev=>{
 const rec=ev.target.closest('[data-autoname-recover]');
 if(rec&&!rec.disabled)return recoverAutoName(rec.dataset.autonameRecover);
 const toggle=ev.target.closest('[data-autoname-toggle]');
 if(toggle&&!toggle.disabled)return toggleAutoName(toggle.dataset.autonameToggle,toggle.dataset.next==='on');
 const aud=ev.target.closest('[data-autoname-audit]');
 if(aud&&!aud.disabled)return startAutoNameAudit(aud.dataset.autonameAudit,
  !!aud.closest('[data-autoname-member]')?.querySelector('[data-apply-after]')?.checked);
 const more=ev.target.closest('[data-autoname-more]');
 if(more&&!more.disabled)return loadMoreAutoNames(more.dataset.autonameMore,Number(more.dataset.offset));
 const chk=ev.target.closest('[data-autoname-check]');
 if(chk&&!chk.disabled)return loadAutoNameCheck(chk.dataset.autonameCheck);
 const fgt=ev.target.closest('[data-autoname-forget]');
 if(fgt&&!fgt.disabled)return forgetAutoNamePerson(fgt.dataset.autonameForget,fgt.dataset.name);
 const rem=ev.target.closest('[data-autoname-remove]');
 if(rem&&!rem.disabled){
  const row=rem.closest('.autoname-face');
  if(row){
   const state=autoNameState;
   const {autoFace,autoPhoto,autoMember}=row.dataset;
   askAdmin(peopleMode?'people':'training','Remove name','Remove name',pauseWarning).then(ok=>{
    if(ok&&autoNameState===state)removeAutoName(autoFace,autoPhoto,autoMember);
   });
  }
 }
});
$('#autoname-check')?.addEventListener('click',ev=>{
 if(ev.target.closest('[data-check-close]')){closeAutoNameCheck();return}
 const ans=ev.target.closest('[data-check-ans]');
 if(ans&&!ans.disabled){
  const row=ans.closest('[data-check-face]');
  if(row){
   autoNameCheckAnswers.set(row.dataset.checkFace,ans.dataset.checkAns);
   for(const b of row.querySelectorAll('[data-check-ans]'))b.classList.toggle('primary',b===ans);
   const items=autoNameCheckState?.items||[];
   const submit=$('#autoname-check [data-check-submit]');
   if(submit)submit.disabled=!items.every(it=>['yes','no','unsure'].includes(autoNameCheckAnswers.get(String(it.face))));
  }
  return;
 }
 const sub=ev.target.closest('[data-check-submit]');
 if(sub&&!sub.disabled)submitAutoNameCheck();
});
$('#training-hidden-tabs')?.addEventListener('click',ev=>{
 const b=ev.target.closest('[data-hidden-tab]');if(!b)return;
 loadTrainingHidden(b.dataset.hiddenTab);
});
$('#training-hidden-list')?.addEventListener('click',ev=>{
 const card=ev.target.closest('.training-hidden-card');if(!card)return;
 if(ev.target.closest('[data-hidden-reveal]')){
  const img=card.querySelector('img[data-src]');
  if(img){img.src=img.dataset.src;img.removeAttribute('data-src');img.hidden=false}
  card.querySelector('[data-hidden-reveal]')?.remove();
  card.classList.remove('is-blurred');
  const cb=card.querySelector('[data-hidden-pick]');if(cb)cb.disabled=false;
  const back=card.querySelector('[data-hidden-return]');if(back)back.disabled=false;
  return;
 }
 const returnBtn=ev.target.closest('[data-hidden-return]');
 if(returnBtn){
  if(returnBtn.disabled)return;
  returnHiddenFilter(card.dataset.hiddenModule,[card.dataset.hiddenPhoto]);
  return;
 }
 const cb=ev.target.closest('[data-hidden-pick]');
 if(cb&&!cb.disabled){
  const key=card.dataset.hiddenModule+' '+card.dataset.hiddenPhoto;
  if(cb.checked)trainingHiddenPicked.add(key);else trainingHiddenPicked.delete(key);
  card.classList.toggle('picked',cb.checked);
  const bulkBtn=$('#training-hidden-return-many');if(bulkBtn)bulkBtn.hidden=trainingHiddenPicked.size===0;
 }
});
async function returnHiddenSelection(){
 if(trainingHiddenReturning)return;
 const version=navigation;
 const byMod=new Map();
 for(const key of trainingHiddenPicked){
  const sp=key.indexOf(' ');
  const mod=key.slice(0,sp),id=key.slice(sp+1);
  if(!byMod.has(mod))byMod.set(mod,[]);
  byMod.get(mod).push(id);
 }
 const total=[...byMod.values()].reduce((n,ids)=>n+ids.length,0);
 if(!total)return;
 // One question for the whole selection, whatever filters it spans.
 if(!await askAdmin('training',`Return selected photos (${total})?`,'Return selected',
  'Removes only each filter’s own hold and teaches it not to hide them again. Photos hidden for another reason stay hidden.'))return;
 if(version!==navigation)return;
 const mine={};trainingHiddenReturning=mine;
 let returned=0,stillHidden=0,failed=0,problem='';
 try{
  // Every filter is tried; one that fails does not stop the others.
  for(const [mod,ids] of byMod){
   try{
    const r=await returnHiddenFilter(mod,ids,{ask:false,quiet:true});
    if(version!==navigation)return;
    if(r){returned+=r.returned;stillHidden+=r.stillHidden}
   }catch(err){
    if(version!==navigation)return;
    failed+=ids.length;problem=err.message||problem;
   }
  }
 }finally{if(trainingHiddenReturning===mine)trainingHiddenReturning=false}
 if(returned)toast(hiddenReturnToast(returned,stillHidden,byMod.size));
 await loadTrainingHidden(trainingHiddenFilter);
 if(version!==navigation)return;
 await loadTraining();
 if(version!==navigation)return;
 // Said after the reloads, which clear the error line.
 if(failed){
  const text=`Not returned: ${failed}. ${problem}`.trim();
  $('#training-error').textContent=text;
  if(!returned)toast(text);
 }
}
$('#training-hidden-return-many')?.addEventListener('click',()=>returnHiddenSelection());
$('#training-hidden-more')?.addEventListener('click',()=>{
 if(trainingHidden?.items)loadTrainingHidden(trainingHidden.module||'all',trainingHidden.items.length);
});
$('#training-stage')?.addEventListener('click',ev=>{
 if(ev.target.closest('[data-training-reveal]')){revealTrainingPhotos();return}
 const pick=ev.target.closest('[data-series-cover]');
 if(pick&&trainingRound?.module==='series'){
  const id=pick.dataset.seriesCover||'';
  trainingSeriesCover=trainingSeriesCover===id?'':id;
  drawTrainingRound();
 }
});
$('#training-choices')?.addEventListener('click',ev=>{
 const more=ev.target.closest('[data-training-more]');
 if(more&&!more.disabled){openTrainingPanel({dataset:{trainingAct:'more',module:more.dataset.trainingMore}});return}
 const b=ev.target.closest('[data-training-answer]');
 if(b&&!b.disabled)submitTrainingAnswer(b.dataset.trainingAnswer);
});
$('#training-round-back')?.addEventListener('click',undoTrainingBack);
$('#training-round-later')?.addEventListener('click',pauseTrainingRound);
$('#training-round-done')?.addEventListener('click',pauseTrainingRound);
// What an undo restored, and why anything was left as it is.
function trainingUndoText(r){
 const skipped=Array.isArray(r?.skipped)?r.skipped:[];
 const count=reason=>skipped.filter(x=>x&&x.reason===reason).length;
 const parts=[];
 const later=count('laterEdit'),undone=count('laterUndo'),changed=skipped.length-later-undone;
 if(later)parts.push(`changed later by a person: ${later}`);
 if(undone)parts.push(`already changed back when a newer run was undone: ${undone}`);
 if(changed)parts.push(`changed since this run: ${changed}`);
 const restored=Number.isInteger(r?.restored)?r.restored:null;
 return (restored==null?'Run undone.':`Run undone. Restored: ${restored}.`)+(parts.length?` Left as they are · ${parts.join(' · ')}.`:'');
}
async function handleTrainingRunsClick(ev,targetSelector='#training-runs'){
 const tool=targetSelector==='#cover-runs'?'covers':'training';
 const epoch=navigation;
 const undo=ev.target.closest('[data-training-undo]');
 if(undo){
  if(trainingBusy)return;
  if(!await askAdmin(tool,'Undo this run?','Undo this run','Reverses this automatic run without overwriting newer decisions.'))return;
  if(epoch!==navigation)return;
  trainingBusy=true;undo.disabled=true;
  const mod=undo.dataset.module,runId=undo.dataset.trainingUndo,slot=`undo:${mod}:${runId}`;
  try{
   const retry=trainingRetryFor(slot);
   const r=await api(`/api/admin/training/${encodeURIComponent(mod)}/runs/${encodeURIComponent(runId)}/undo`,{revision:Number(undo.dataset.rev)||0,retry});
   clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   toast(trainingUndoText(r));
   await openTrainingRuns(mod,targetSelector);
   if(targetSelector==='#training-runs')await loadTraining();
   else await loadCoversTraining();
  }catch(err){
   if(!isNetworkError(err))clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   if(err.status===409){
    await openTrainingRuns(mod,targetSelector);
    if(targetSelector==='#training-runs')await loadTraining();
    else await loadCoversTraining();
    toast(err.message||'The album changed. Check run history again.');
   }else if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;
   else toast(err.message);
  }finally{trainingBusy=false;undo.disabled=false}
  return;
 }
 const restore=ev.target.closest('[data-training-restore]');
 if(restore){
  if(trainingBusy)return;
  const box=$(targetSelector);
  const ver=Number((box?.querySelector('[data-training-restore-ver]')||$('#training-restore-ver'))?.value);
  if(!Number.isInteger(ver))return;
  if(!await askAdmin(tool,'Restore previous rule?','Restore previous rule',`Switches this module back to Rule v${ver}.`))return;
  if(epoch!==navigation)return;
  trainingBusy=true;restore.disabled=true;
  const mod=restore.dataset.trainingRestore,slot=`restore:${mod}`;
  try{
   const retry=trainingRetryFor(slot);
   await api(`/api/admin/training/${encodeURIComponent(mod)}/restore`,{revision:Number(restore.dataset.rev)||0,retry,version:ver});
   clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   toast('Previous rule restored');
   await openTrainingRuns(mod,targetSelector);
   if(targetSelector==='#training-runs')await loadTraining();
   else await loadCoversTraining();
  }catch(err){
   if(!isNetworkError(err))clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   if(err.status===409){
    await openTrainingRuns(mod,targetSelector);
    if(targetSelector==='#training-runs')await loadTraining();
    else await loadCoversTraining();
    toast(err.message||'The album changed. Check run history again.');
   }else if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;
   else toast(err.message);
  }finally{trainingBusy=false;restore.disabled=false}
 }
}
$('#training-runs')?.addEventListener('click',ev=>handleTrainingRunsClick(ev,'#training-runs'));
$('#cover-runs')?.addEventListener('click',ev=>handleTrainingRunsClick(ev,'#cover-runs'));
document.addEventListener('keydown',ev=>{
 if(ev.ctrlKey||ev.metaKey||ev.altKey||ev.repeat)return;
 if(document.querySelector('dialog[open]'))return;
 if(ev.target&&(['INPUT','TEXTAREA','SELECT'].includes(ev.target.tagName)||ev.target.isContentEditable))return;
 if(ev.key<'1'||ev.key>'4')return;
 if(activeTool==='training'&&trainingRound&&trainingRound.question){
  const btn=$(`#training-choices [data-hotkey="${ev.key}"]`);
  if(btn&&!btn.disabled){ev.preventDefault();btn.click()}
 }else if(activeTool==='covers'&&coverMode==='training'&&!coverTrainingPaused&&coverTrainingRound&&coverTrainingRound.question){
  const btn=$(`#cover-candidates [data-hotkey="${ev.key}"]`);
  if(btn&&!btn.disabled){ev.preventDefault();btn.click()}
 }
});

let overviewScanTimer,overviewScanRequest=0;
async function overviewScans(version){
 const box=$('#care-scans');
 if(!box)return;
 clearTimeout(overviewScanTimer);
 const request=++overviewScanRequest;
 const states=await Promise.all(['people','pets'].map(async kind=>{
  try{return (await api(resultPath+'?kind='+kind,undefined,tabSignal())).scan}catch{return null}
 }));
 if(version!==navigation||activeTool!=='overview'||request!==overviewScanRequest)return;
 box.innerHTML=states.map((s,i)=>s&&['running','queued','paused','failed'].includes(s.state)?
  `<a href="${i?'#admin-pets':'?people=results'}">${i?'Pets':'People'} · ${scanSummary(s)}</a>`:'').join('');
 box.hidden=!box.innerHTML;
 if(states.some(s=>['queued','running'].includes(s?.state)))overviewScanTimer=setTimeout(()=>overviewScans(version),5000);
}
async function overview(version){
 overviewScans(version);
 const signal=tabSignal();
 const optional=async path=>{try{return await api(path,undefined,signal)}catch{return null}};
 const [album,inbox,groups,copy,ready,rawTraining]=await Promise.all([
  optional('/api/library'),optional('/api/admin/inbox'),optional(albumSeriesPath),optional('/api/admin/backup'),optional('/api/admin/ready'),optional('/api/admin/training')
 ]);
 if(version!==navigation)return;
 const training=rawTraining?await attachProcessingFailures(rawTraining,version,signal):null;
 if(version!==navigation)return;
 const library=Number.isInteger(album?.totalPhotos)&&Number.isInteger(album?.totalEvents)?album:null;
 const readyInbox=[inbox?.review,inbox?.held?.copy,inbox?.held?.frame,inbox?.held?.unsure].every(Number.isInteger);
 const readyGroups=groups?.available===false || (groups?.available===true && Number.isInteger(groups.open));
 drawOverview(library,readyInbox?inbox:null,readyGroups?groups:null,typeof copy?.running==='boolean'?copy:null);
 drawTrainingSummary(training);
 drawReady(ready);
 if(groups?.progress?.busy||copy?.running)refreshTimer=setTimeout(()=>overview(version),5000);
}
let coverPollTimer=0,coverState=null,coverOpen=0,coverMode='legacy',coverTrainingMod=null,coverTrainingRound=null,coverTrainingBusy=false,coverTrainingPaused=false;
// This administrator's own answered questions in the open cover round, newest last: Back's target when the service gives none.
const coverLastQuestions=[];
const coverPath='/api/admin/event-covers';
const COVER_LEAD_LEGACY='Choose the photo that introduces each event. We show close calls and possible improvements. Your choices guide future suggestions. Only the event you choose changes.';
const COVER_LEAD_TRAINING='Choose the photo that introduces each event. Your choices train the cover rule for events without a manual cover, and every automatic run can be undone. Earlier choices are kept.';
// Cover rounds run through Training only when the service says so: the covers module in GET /api/admin/training has questions:true.
// Any other answer (older or current services) keeps the event-covers screen.
function coverRoundsModule(summary){
 const m=Array.isArray(summary?.modules)?summary.modules.find(x=>x&&x.module==='covers'):null;
 return m&&m.questions===true?m:null;
}
// Logout and session expiry: forget the round, its Back targets and the run history, and show the event-covers wording again.
function resetCoversTraining(){
 coverMode='legacy';coverTrainingRound=null;coverTrainingMod=null;coverTrainingBusy=false;coverTrainingPaused=false;
 coverLastQuestions.length=0;stopCoverPoll();
 const lead=$('#cover-lead');if(lead)lead.textContent=COVER_LEAD_LEGACY;
 for(const id of ['#cover-runs-btn','#cover-training-link']){const el=$(id);if(el)el.hidden=true}
 const runs=$('#cover-runs');if(runs){runs.hidden=true;runs.replaceChildren()}
 const conflict=$('#cover-conflict');if(conflict){conflict.textContent='';conflict.hidden=true}
}
function coverCanBack(r){
 if(!r)return false;
 const target=!!(r.lastQuestion||coverLastQuestions.length);
 if(typeof r.canBack==='boolean')return r.canBack&&target;
 return target;
}
// While cover questions are scored in the background, ask again every few seconds, only while Event covers is open.
function stopCoverPoll(){clearTimeout(coverPollTimer);coverPollTimer=0}
function scheduleCoverPoll(){
 stopCoverPoll();
 const epoch=navigation;
 coverPollTimer=setTimeout(async()=>{
  coverPollTimer=0;
  if(epoch!==navigation||activeTool!=='covers'||coverMode!=='training')return;
  if(coverTrainingBusy){scheduleCoverPoll();return}
  try{if(!await loadCoversTraining()&&epoch===navigation)await loadCovers(0,'','',true)}
  catch(err){if(epoch===navigation&&!isNetworkError(err))toast(err.message);else if(epoch===navigation)scheduleCoverPoll()}
 },3000);
}
function drawCoversTraining(conflictNote=''){
 stopCoverPoll();
 const box=$('#cover-candidates'),progress=$('#cover-progress'),conflict=$('#cover-conflict'),lead=$('#cover-lead');
 if(lead)lead.textContent=COVER_LEAD_TRAINING;
 $('#cover-next').hidden=true;
 $('#cover-undo').hidden=true;
 if($('#cover-runs-btn'))$('#cover-runs-btn').hidden=false;
 if($('#cover-training-link'))$('#cover-training-link').hidden=false;
 if(conflict){conflict.textContent=conflictNote;conflict.hidden=!conflictNote}
 const m=coverTrainingMod,r=coverTrainingRound;
 const saved=m&&m.answers>0?Locale.count(m.answers,'choice')+' · ':'';
 const back=coverCanBack(r)?'<button type="button" class="text-button" data-cover-back>Back</button>':'';
 if(m&&m.running&&!(r&&r.question)){
  const prog=m.progress&&m.progress.total?` (${m.progress.done||0} / ${m.progress.total})`:'';
  progress.textContent=saved+`Scoring in the background…${prog}`;
  box.innerHTML='';
  scheduleCoverPoll();
  return;
 }
 if(!r||!r.question){
  progress.textContent=saved+'No open questions in this round right now.';
  box.innerHTML=`<button type="button" class="primary" data-cover-more>${m&&m.rounds>0?'Another round':'Start next round'}</button>${back?`<div class="training-round-foot">${back}</div>`:''}`;
  return;
 }
 const q=r.question;
 if(coverTrainingPaused){
  progress.textContent=saved+'Round paused. Your answers are saved.';
  box.innerHTML='<button type="button" class="primary" data-cover-resume>Continue round</button>';
  return;
 }
 progress.textContent=saved+`Question ${q.position||((r.answered||0)+1)} of ${r.total||5}`;
 const unsure=Array.isArray(q.choices)&&q.choices.includes('unsure')?`<div class="training-choices"><button type="button" class="training-choice" data-cover-answer="unsure">${esc(trainingChoiceText('unsure'))}</button></div>`:'';
 box.innerHTML=coverCardsHTML(q,'covers')+unsure+`<div class="training-round-foot">${back}<button type="button" class="text-button" data-cover-later>Later</button><button type="button" class="text-button" data-cover-finish>Finish for today</button></div>`;
}
function revealCoverPhotos(){
 const box=$('#cover-candidates');
 if(!box)return;
 for(const img of box.querySelectorAll('img[data-src]')){
  img.src=img.dataset.src;
  img.removeAttribute('data-src');
  img.hidden=false;
 }
 for(const btn of box.querySelectorAll('[data-cover-reveal]'))btn.remove();
 for(const item of box.querySelectorAll('.is-closed'))item.classList.remove('is-closed');
 for(const btn of box.querySelectorAll('[data-cover-answer]'))btn.disabled=false;
}
// Reads the covers module and its round. Returns false when the service offers no cover questions, so the caller shows
// the event-covers screen. A reply that arrives after a navigation or a logout changes nothing.
async function loadCoversTraining(conflictNote='',first=false){
 const epoch=navigation,signal=tabSignal();
 let summary;
 try{summary=await api('/api/admin/training',undefined,signal)}
 catch(err){if(isAbortError(err))return false;if(first||err.status===404)return false;throw err}
 if(epoch!==navigation)return false;
 const mod=coverRoundsModule(summary);
 if(!mod)return false;
 let round;
 try{round=await api('/api/admin/training/covers/round',undefined,signal)}
 catch(err){if(isAbortError(err))return false;throw err}
 if(epoch!==navigation)return false;
 coverTrainingMod=mod;
 coverTrainingRound=round;
 if(!(round&&round.answered>0))coverLastQuestions.length=0;
 coverMode='training';
 drawCoversTraining(conflictNote);
 return true;
}
// After a write: show the latest round, or the event-covers screen if the service no longer offers cover questions.
async function refreshCoversTraining(epoch,note=''){
 if(epoch!==navigation)return;
 try{
  if(await loadCoversTraining(note)||epoch!==navigation)return;
 }catch(err){
  if(epoch!==navigation)return;
  if(err.status!==404){toast(err.message);return}
 }
 await loadCovers(0,'','',true);
}
async function startCoversTrainingMore(){
 if(coverTrainingBusy)return;
 const epoch=navigation;
 const mine={};coverTrainingBusy=mine;coverTrainingPaused=false;
 const rev=coverTrainingMod?.revision??coverTrainingRound?.revision??0;
 const slot=`covers:more:${rev}`;
 try{
  const retry=trainingRetryFor(slot);
  const res=await api('/api/admin/training/covers/more',{revision:rev,retry});
  clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(res&&res.running===true&&!res.round){
   coverTrainingRound=null;
   if(coverTrainingMod)coverTrainingMod.running=true;
   drawCoversTraining();
   toast('Scoring in the background…');
   return;
  }
  await refreshCoversTraining(epoch);
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(err.status===409)await refreshCoversTraining(epoch,err.message||'The album changed. Showing the latest round.');
  else toast(err.message);
 }finally{if(coverTrainingBusy===mine)coverTrainingBusy=false}
}
async function answerCoversTraining(answer){
 if(coverTrainingBusy||coverTrainingPaused||!coverTrainingRound||!coverTrainingRound.question)return;
 const q=coverTrainingRound.question;
 // Only a code this question offers is ever sent; a private question needs Show first, except for Not sure.
 if(!Array.isArray(q.choices)||!q.choices.includes(answer))return;
 if(q.private===true&&answer!=='unsure'&&$('#cover-candidates')?.querySelector('[data-cover-reveal]'))return;
 const epoch=navigation;
 const mine={};coverTrainingBusy=mine;
 const slot=`covers:answer:${q.id}:${answer}`;
 const retry=trainingRetryFor(slot);
 try{
  await api('/api/admin/training/covers/answer',{revision:coverTrainingRound.revision,retry,question:q.id,answer});
  clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(coverLastQuestions[coverLastQuestions.length-1]!==q.id)coverLastQuestions.push(q.id);
  await refreshCoversTraining(epoch);
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(err.status===409){
   const note=err.body&&err.body.answeredBy
    ?`Already answered by ${err.body.answeredBy}: ${trainingChoiceText(err.body.answer||'')}.`
    :(err.message||'The album changed. Showing the latest round.');
   await refreshCoversTraining(epoch,note);
  }else toast(err.message);
 }finally{if(coverTrainingBusy===mine)coverTrainingBusy=false}
}
// Back retracts this administrator's latest answer: the service's lastQuestion, else the newest one answered here.
async function backCoversTraining(){
 const r=coverTrainingRound;
 if(coverTrainingBusy||!coverCanBack(r))return;
 const target=r.lastQuestion||coverLastQuestions[coverLastQuestions.length-1]||null;
 if(!target)return;
 const epoch=navigation;
 const mine={};coverTrainingBusy=mine;coverTrainingPaused=false;
 const slot=`covers:back:${target}`;
 const retry=trainingRetryFor(slot);
 try{
  await api('/api/admin/training/covers/back',{revision:r.revision,retry,question:target});
  clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(coverLastQuestions[coverLastQuestions.length-1]===target)coverLastQuestions.pop();
  await refreshCoversTraining(epoch);
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(epoch!==navigation)return;
  if(err.status===409)await refreshCoversTraining(epoch,err.message||'The album changed. Showing the latest round.');
  else toast(err.message);
 }finally{if(coverTrainingBusy===mine)coverTrainingBusy=false}
}
$('#cover-candidates')?.addEventListener('click',ev=>{
 if(coverMode!=='training')return;
 const el=ev.target.closest('[data-cover-answer],[data-cover-reveal],[data-cover-back],[data-cover-more],[data-cover-later],[data-cover-finish],[data-cover-resume]');
 if(!el||el.disabled)return;
 const d=el.dataset;
 if('coverAnswer' in d)answerCoversTraining(d.coverAnswer);
 else if('coverReveal' in d)revealCoverPhotos();
 else if('coverBack' in d)backCoversTraining();
 else if('coverMore' in d)startCoversTrainingMore();
 else if('coverResume' in d){coverTrainingPaused=false;drawCoversTraining()}
 else{
  // Later and Finish for today pause the round; its questions stay open for any administrator.
  coverTrainingPaused=true;drawCoversTraining();
  if('coverFinish' in d)toast('Saved for now. You can continue any time.');
 }
});
function drawCovers(){
 const {card,answered,more,undo}=coverState;
 const box=$('#cover-candidates'),progress=$('#cover-progress');
 resetCoversTraining();
 const paused=card&&answered>0&&answered%5===0&&coverOpen!==answered;
 $('#cover-next').hidden=!card||!more||paused;
 $('#cover-undo').hidden=!undo;
 box.replaceChildren();
 if(!card){
  progress.textContent='No more close calls. Your event covers are ready.';
  return;
 }
 if(paused){
  progress.textContent=answered>=15?'You’re all set. Keep the remaining covers as they are or compare more.':'Round complete. Your choices guide the next five events.';
  const b=document.createElement('button');
  b.type='button';b.className=answered>=15?'text-button':'primary';
  b.textContent=answered>=15?'Review five more':'Start next round';
  b.onclick=()=>{coverOpen=answered;drawCovers()};
  box.append(b);
  return;
 }
 const round=Math.floor(answered/5)+1;
 progress.textContent=(round>3?'Optional round ':'Round ')+round+(round>3?'':' / 3')+' · '+(answered%5+1)+' / 5';
 const heading=document.createElement('h3');
 heading.textContent=(Locale.content(card.title)||'Untitled')+' · '+fmt(card.date);
 const list=document.createElement('div');list.className='cover-grid';
 card.photos.forEach((p,k)=>{
  const item=document.createElement('article');
  const img=document.createElement('img'),button=document.createElement('button');
  const link=document.createElement('a');
  link.href=p.url;link.target='_blank';link.rel='noopener';
  img.alt=k?'Alternative cover':'Current cover';
  button.disabled=true;button.type='button';button.className=k?'text-button':'primary';
  button.textContent=k?'Use this cover':'Keep current cover';
  button.onclick=()=>loadCovers(coverState.offset,'pick',p.id);
  img.onload=()=>{button.disabled=false};
  img.src=p.url;
  link.append(img);item.append(link,button);list.append(item);
 });
 box.append(heading,list);
}
async function loadCovers(offset=0,action='',photo='',legacyOnly=false){
 const section=$('#admin-covers'),epoch=navigation;
 if(!action&&!offset&&!legacyOnly){
  section.inert=true;
  try{
   if(await loadCoversTraining('',true)||epoch!==navigation)return;
  }catch(err){
   if(epoch!==navigation)return;
   if(err.status!==404)throw err;
  }finally{section.inert=false}
 }
 if(action==='pick'){
  const picked=coverState.card?.photos.find(p=>p.id===photo);
  if(!picked||!await askAdmin('covers','Use this event cover?','Use this cover',
   'Everyone will see this cover. You can undo your last choice.',{preview:picked.url}))return;
 }
 section.inert=true;
 try{
  const result=await api(coverPath+'?offset='+offset,action?{action,offset,photo,
   event:coverState.card?.event,revision:coverState.revision,undo:coverState.undo}:undefined,action?undefined:tabSignal());
  if(epoch!==navigation||workspace.hidden)return;
  coverState=result;
  drawCovers();
 }catch(err){
  if(isAbortError(err)||epoch!==navigation)return;
  if(err.status===409){toast('The album changed. Check the current choices again.');return openTool(true)}
  if(action||offset)toast(err.message);else throw err;
 }finally{section.inert=false}
}
$('#cover-next').onclick=()=>loadCovers(coverState.offset+1);
$('#cover-undo').onclick=()=>loadCovers(coverState.offset,'undo');
$('#cover-runs-btn')?.addEventListener('click',()=>openTrainingRuns('covers','#cover-runs'));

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
 if(discard)editingFamily=false;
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
  view.hidden=true;
  message('Opening…');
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
   case 'members':await loadMembers();break;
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
 $('#people-capability').textContent=indexReadyForReview?'Index installed':face==='off'?'Off':face==='empty'?'No faces indexed':'Status unavailable';
 $('#screen-capability').textContent=gate==='configured'?'Configured':gate==='incomplete'?'Setup incomplete. Uploads stay in private review.':gate==='off'?'Off':'Status unavailable';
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
    'Only the cover will stay visible. You can restore the other photos later from Hidden photos.'))return;
   await api('/api/admin/stacks/decide',{stack:row.dataset.stack,action:act.dataset.stackAct});row.remove();
   toast(hide?'The other photos are hidden.':'These photos now show separately.');await loadStacks();
  }else if(frame&&!frame.classList.contains('shown')){
   await api('/api/admin/stacks/cover',{stack:row.dataset.stack,photo:frame.dataset.photo});
   for(const f of row.querySelectorAll('.stack-frame')){f.classList.toggle('shown',f===frame);f.querySelector('strong')?.remove()}
   frame.insertAdjacentHTML('beforeend',stackMark);
  }
 }catch(err){toast(err.message)}
});
function photoOf(id){for(const y of data.years)for(const e of y.events){const p=e.photos.find(p=>p.id===id);if(p)return {e,p}}}
async function confirmAction(act,id){
 let e,p,body,done,title,text,action;
 if(act==='restore-event'){
  e=events.get(id);p=e.photos[0];body={event:id,confirm:id};
  done=`Photos returned: ${e.photos.length}`;
 }else{
  ({e,p}=photoOf(id));body=act==='delete'?{photo:id,confirm:id}:{photo:id};
  done=act==='restore'?'Photo returned to the album':p.kind==='upload'?'Photo deleted for good':'Photo hidden for good';
 }
 if(act==='restore-event'){
  title=`Return all hidden photos of the event (${e.photos.length})?`;
  text=`These photos (${e.photos.length}) will appear again in the event “${Locale.content(e.title)||'Untitled'}”, and everyone who opens the album will see them. The picture shows the first of them. You can hide photos again in the event editor.`;
  action='Return all';
 }else if(act==='restore'){
  title='Return the photo to the album?';
  text=`The photo will appear again in the event “${Locale.content(e.title)||'Untitled'}”, and everyone who opens the album will see it. You can hide it again in the event editor.`;
  action='Return to album';
 }else if(p.kind==='upload'){
  title='Delete the photo for good?';
  text='The photo file will be deleted from the home server. This cannot be undone. The original stays only in the photo library of the person who uploaded it. This photo cannot be uploaded to the album again.';
  action='Delete for good';
 }else{
  title='Hide the archive photo for good?';
  text='The file stays on the server. You cannot restore this photo from here or upload it again.';
  action='Hide for good';
 }
 if(await askAdmin('hidden',title,action,act==='delete'?text:restoreScope+'\n\n'+text,{preview:p.preview,danger:act==='delete',
  submit:()=>api('/api/admin/'+act,body)})){
  toast(done);await load();
 }
}
function showPicked(){const n=picked.size,kinds=[...picked].map(id=>photoOf(id)?.p.kind);$('#admin-bar').hidden=!n||activeTool!=='hidden'||workspace.hidden;$('#admin-bar-count').textContent=`Selected now: ${photoWord(n)}`;$('#bar-delete').textContent=kinds.every(k=>k==='album')?'Hide for good':'Delete for good'}
function setPicked(card,on){card.classList.toggle('picked',on);card.querySelector('[data-pick]').checked=on;if(on)picked.add(card.dataset.photo);else picked.delete(card.dataset.photo)}
async function confirmMany(act){
 const ids=[...picked],n=ids.length;if(!n)return;
 const uploads=ids.filter(id=>photoOf(id)?.p.kind==='upload').length,archive=n-uploads;
 const restore=act==='restore-many';
 const title=restore?`Return the selected photos (${n})?`:uploads?
  `Delete the selected photos (${n}) for good?`:`Hide the selected photos permanently (${n})?`;
 const action=restore?'Return selected':uploads?'Delete for good':'Hide for good';
 const text=restore?`The selected photos (${n}) will appear again in their events, and everyone who opens the album will see them. The picture shows the first of them.`:
  [uploads?`Uploaded photos (${uploads}) will be deleted from the home server. This cannot be undone, and they cannot be uploaded again.`:'',
   archive?`Archive photos (${archive}) will stay hidden permanently. Their files stay on the server.`:'',
   'The picture shows the first of the selected photos.'].filter(Boolean).join('\n\n');
 const r=await askAdmin('hidden',title,action,restore?restoreScope+'\n\n'+text:text,{preview:photoOf(ids[0]).p.preview,danger:!restore,
  submit:()=>api('/api/admin/'+act,restore?{photos:ids}:{photos:ids,confirm:n})});
 if(!r)return;
 picked.clear();
 toast(restore?`Photos returned: ${r.restored}`:uploads?`Photos deleted: ${r.deleted}`:`Photos hidden: ${r.deleted}`);
 await load();
}
$('#admin-years').addEventListener('click',ev=>{
 const all=ev.target.closest('[data-pick-event]');
 if(all){const cards=[...all.closest('.admin-event').querySelectorAll('.admin-photo')],on=!cards.every(c=>picked.has(c.dataset.photo));for(const c of cards)setPicked(c,on);return showPicked()}
 const card=ev.target.closest('.admin-photo');
 if(card&&(ev.target.matches('[data-pick]')||ev.target.tagName==='IMG')){setPicked(card,ev.target.matches('[data-pick]')?ev.target.checked:!picked.has(card.dataset.photo));return showPicked()}
});
$('#bar-restore').onclick=()=>confirmMany('restore-many');$('#bar-delete').onclick=()=>confirmMany('delete-many');
$('#bar-clear').onclick=()=>{for(const c of document.querySelectorAll('#admin-years .admin-photo.picked'))setPicked(c,false);picked.clear();showPicked()};
$('#admin-years').addEventListener('click',ev=>{const b=ev.target.closest('[data-act]');if(b)confirmAction(b.dataset.act,b.dataset.act==='restore-event'?b.closest('[data-event]').dataset.event:b.closest('[data-photo]').dataset.photo)});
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
  'Everyone will see this event again. Hidden photos inside it stay hidden.'))return;
 b.disabled=true;try{await api('/api/admin/restore-removed-event',{event:id,confirm:id});toast('Event returned to the album');await load()}catch(err){toast(err.message);b.disabled=false}});

// Full-size view: any admin image with data-full opens here, with the decisions of its card.
// Lists redraw after a decision, so the viewer follows photos by their full-size address, not by element.
const viewer={urls:[],at:0};
function viewerCard(img){return img.closest('article,.trip-question,.training-media-item,.pet-tile')}
function viewerImages(){
 const found=new Map();
 for(const n of document.querySelectorAll('img[data-full]'))if(!n.hidden&&!n.closest('[hidden]')&&!n.closest('#photo-viewer')&&!found.has(n.dataset.full))found.set(n.dataset.full,n);
 return found;
}
function viewerShow(i){
 const box=$('#photo-viewer');if(!box)return;
 const shown=viewerImages();
 viewer.urls=viewer.urls.filter(u=>shown.has(u));
 if(!viewer.urls.length){closeViewer();return}
 viewer.at=Math.max(0,Math.min(i,viewer.urls.length-1));
 const img=shown.get(viewer.urls[viewer.at]),card=viewerCard(img);
 const big=$('#viewer-image');big.src=img.dataset.full;big.alt=img.alt||'';
 $('#viewer-caption').textContent=card?[...card.querySelectorAll('small,strong')].map(n=>n.textContent.trim()).filter(Boolean).join(' · '):'';
 $('#viewer-count').textContent=`${viewer.at+1} / ${viewer.urls.length}`;
 box.querySelector('[data-viewer="prev"]').disabled=viewer.at===0;
 box.querySelector('[data-viewer="next"]').disabled=viewer.at>=viewer.urls.length-1;
 const actions=$('#viewer-actions');actions.replaceChildren();
 if(!card)return;
 const after=()=>setTimeout(()=>{if($('#photo-viewer')?.open)viewerShow(viewer.at)},0);
 for(const control of card.querySelectorAll('button,select,input[type="checkbox"]')){
  if(control.hidden||control.closest('[hidden]')||control.hasAttribute('data-open-full'))continue;
  if(control.matches('input[type="checkbox"]')){
   const b=document.createElement('button');b.type='button';b.className='text-button';
   b.textContent=control.checked?'Selected':'Select';b.setAttribute('aria-pressed',String(control.checked));b.disabled=control.disabled;
   b.addEventListener('click',()=>{control.click();after()});
   actions.append(b);
  }else if(control.matches('select')){
   const copy=control.cloneNode(true);copy.value=control.value;copy.removeAttribute('id');
   copy.addEventListener('change',()=>{control.value=copy.value;control.dispatchEvent(new Event('change',{bubbles:true}));control.dispatchEvent(new Event('input',{bubbles:true}));after()});
   actions.append(copy);
  }else{
   const b=document.createElement('button');b.type='button';b.className=control.className;b.textContent=control.textContent;b.disabled=control.disabled;
   b.addEventListener('click',()=>{closeViewer();control.click()});
   actions.append(b);
  }
 }
}
function openViewer(img){
 const box=$('#photo-viewer');if(!box)return;
 const scope=img.closest('.admin-grid,.trip-questions,.training-media,#held-groups,#held-unsure,section')||document;
 viewer.urls=[...new Set([...scope.querySelectorAll('img[data-full]')].filter(n=>!n.hidden&&!n.closest('[hidden]')).map(n=>n.dataset.full))];
 if(!viewer.urls.includes(img.dataset.full))viewer.urls=[img.dataset.full];
 box.classList.remove('zoomed');box.querySelector('[data-viewer="zoom"]').setAttribute('aria-pressed','false');
 if(!box.open){if(box.showModal)box.showModal();else box.setAttribute('open','')}
 viewerShow(viewer.urls.indexOf(img.dataset.full));
}
function closeViewer(){
 const box=$('#photo-viewer');if(!box)return;
 if(box.open){if(box.close)box.close();else box.removeAttribute('open')}
 const big=$('#viewer-image');if(big){big.removeAttribute?.('src');big.src='';big.alt=''}
 $('#viewer-actions')?.replaceChildren();viewer.urls=[];viewer.at=0;
}
function viewerZoom(){
 const box=$('#photo-viewer'),on=!box.classList.contains('zoomed');
 box.classList.toggle('zoomed',on);box.querySelector('[data-viewer="zoom"]').setAttribute('aria-pressed',String(on));
}
document.addEventListener('click',ev=>{
 const opener=ev.target?.closest?.('[data-open-full]');
 const img=opener?opener.closest('label,article,div')?.querySelector('img[data-full]'):ev.target?.closest?.('img[data-full]');
 if(!img||img.closest('#photo-viewer')||(!opener&&img.closest('label.pet-tile')))return;
 ev.preventDefault();ev.stopPropagation();openViewer(img);
},true);
document.addEventListener('keydown',ev=>{
 const img=ev.target?.matches?.('img[data-full]')?ev.target:null;
 if(img&&(ev.key==='Enter'||ev.key===' ')){ev.preventDefault();openViewer(img);return}
 if(!$('#photo-viewer')?.open||ev.target?.matches?.('select,input,textarea'))return;
 if(ev.key==='ArrowLeft'){ev.preventDefault();viewerShow(viewer.at-1)}
 else if(ev.key==='ArrowRight'){ev.preventDefault();viewerShow(viewer.at+1)}
 else if(ev.key==='z'||ev.key==='+'){ev.preventDefault();viewerZoom()}
});
$('#photo-viewer')?.addEventListener('click',ev=>{
 if(ev.target.id==='viewer-image'){viewerZoom();return}
 const btn=ev.target.closest('[data-viewer]');
 if(!btn)return;
 const a=btn.dataset.viewer;
 if(a==='close')closeViewer();else if(a==='zoom')viewerZoom();else viewerShow(viewer.at+(a==='next'?1:-1));
});

// Documents: what waits for a decision and what is hidden as a document, in one place that is always there.
let documentsHidden=null;const documentsPicked=new Set();
async function loadDocuments(version=navigation,offset=0){
 $('#documents-error').textContent='';
 const quiet=e=>e.status===404?null:Promise.reject(e);
 const [waiting,page]=await Promise.all([
  offset?Promise.resolve(undefined):api('/api/admin/held?category=document&limit=24',undefined,tabSignal()).catch(quiet),
  api(`/api/admin/training/hidden?module=documents&offset=${offset}&limit=48`,undefined,tabSignal()).catch(quiet)]);
 if(version!==navigation)return;
 if(waiting!==undefined){
  const n=waiting?.totals?.document||0;
  $('#documents-waiting-text').textContent=n?`Waiting for a decision (${n}). They stay out of the album until you decide.`:
   'Nothing is waiting. New photos that look like documents or screenshots will wait here for your decision.';
  $('#documents-waiting-open').hidden=!n;
 }
 if(offset&&documentsHidden&&page)documentsHidden={...page,items:documentsHidden.items.concat(page.items||[])};
 else documentsHidden=page;
 drawDocuments();
}
function drawDocuments(){
 const list=$('#documents-hidden-list'),items=documentsHidden?.items||[];
 const keys=new Set(items.map(it=>it.photo));
 for(const k of [...documentsPicked])if(!keys.has(k))documentsPicked.delete(k);
 $('#documents-hidden-status').textContent=!documentsHidden?'Document checks are unavailable on this server version.':
  items.length?`Hidden as documents (${documentsHidden.total||items.length}). Showing one in the album also teaches the check.`:
  'No photos are hidden as documents.';
 documentsSelection(items.length);
 list.innerHTML=items.map(it=>{
  const on=documentsPicked.has(it.photo);
  return `<article class="admin-photo${on?' picked':''}" data-document-photo="${esc(it.photo)}">
   <label class="admin-pick"><input type="checkbox" data-document-pick ${on?'checked':''} aria-label="Select this photo"></label>
   <img loading="lazy" decoding="async" src="${esc(`/api/admin/training/photo/${encodeURIComponent(it.photo)}/preview`)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(it.photo)}/full`)}" tabindex="0" alt="Hidden document">
   <div class="admin-photo-body"><small>${esc(hiddenFilterKindLabel(it))}</small>
    <small>${esc(typeof it.date==='string'?fmt(it.date):'')}${it.eventTitle?` · ${esc(Locale.content(it.eventTitle))}`:''}</small>
    <button type="button" class="admin-restore" data-document-return>Show in the album</button></div>
  </article>`;
 }).join('');
 $('#documents-hidden-more').hidden=!(items.length<(documentsHidden?.total||0));
}
// Select all and Clear are shown only when there is something to pick; the count follows the ticks.
function documentsSelection(shown=documentsHidden?.items?.length||0){
 const n=documentsPicked.size,many=$('#documents-return-many');
 many.hidden=!n;many.textContent=n?`Show selected in the album (${n})`:'Show selected in the album';
 $('#documents-select-all').hidden=shown<2||n===shown;
 $('#documents-clear').hidden=!n;
}
const documentScanApi='/api/admin/document-scan';
let documentScanTimer,documentScanQuery=0;
function renderDocumentScan(result){
 const busy=['running','stopping'].includes(result.state);
 const start=$('#documents-scan-start'),stop=$('#documents-scan-stop');
 start.hidden=busy;start.disabled=!result.available;
 stop.hidden=!busy;stop.disabled=result.state==='stopping';
 const labels={idle:'Ready to check',running:'Checking photos',stopping:'Finishing this photo',stopped:'Check stopped',failed:'Could not finish the check',done:'Check complete'};
 const tried=result.checked+result.errors;
 const progress=$('#documents-scan-progress');
 progress.hidden=!busy||!result.total;progress.max=result.total||1;progress.value=tried;
 const label=result.state==='done'&&(result.errors||result.skipped)?'Check finished with gaps':labels[result.state];
 $('#documents-scan-status').textContent=label+(result.state==='idle'?'':' · '+tried+' / '+result.total);
 $('#documents-scan-detail').textContent=result.state==='idle'?'':[
  'Hidden as documents during this check ·'+' '+result.found,'Not sure, left in the album ·'+' '+result.unsure,
  'Skipped after changes ·'+' '+result.skipped,'Could not check ·'+' '+result.errors].join('  ·  ');
 $('#documents-scan-error').textContent=!result.available?'The local document reader is unavailable.':
  (result.errors||result.state==='failed'?'Some photos could not be checked. They stay in the album. Check the reader and run again.':'');
 return busy;
}
async function refreshDocumentScan(body,first=false,tries=0){
 const version=navigation,query=++documentScanQuery;
 const current=()=>navigation===version&&activeTool==='documents'&&query===documentScanQuery;
 clearTimeout(documentScanTimer);
 $('#documents-scan-start').disabled=$('#documents-scan-stop').disabled=true;
 try{
  const result=await api(documentScanApi,body,body===undefined?tabSignal():undefined);
  if(!current())return;
  const busy=renderDocumentScan(result);
  if(busy)documentScanTimer=setTimeout(()=>refreshDocumentScan(),3000);
  else if(!first)await loadDocuments(version);
 }catch(err){
  if(isAbortError(err)||!current())return;
  if(err.status===404){$('#documents-scan-panel').hidden=true;return}
  $('#documents-scan-error').textContent=err.status===409?'Another check is already running. Showing its progress.':err.message;
  // Never replay a start or stop. Read the current state again, with a short backoff, so the page cannot stay stuck.
  if(body!==undefined&&err.status!==409&&err.status<500){$('#documents-scan-start').disabled=false;return}
  if(tries<5)documentScanTimer=setTimeout(()=>refreshDocumentScan(undefined,false,tries+1),err.status===409?0:Math.min(30000,2000*2**tries));
  else{const start=$('#documents-scan-start');start.hidden=start.disabled=false;$('#documents-scan-stop').hidden=true;$('#documents-scan-progress').hidden=true;$('#documents-scan-status').textContent=$('#documents-scan-detail').textContent='';$('#documents-scan-error').textContent='Could not read the check status. Open Documents again to refresh.'}
 }
}
$('#documents-scan-start')?.addEventListener('click',async()=>{
 const ok=await askAdmin('documents','Check all photos again?','Check all photos',
  'Each photo that looks like a document or screenshot is hidden from the album and TV until you look at it here. Photos you already kept or showed in the album stay as they are.',{danger:true});
 if(ok)await refreshDocumentScan({action:'start',confirmed:true});
});
$('#documents-scan-stop')?.addEventListener('click',()=>refreshDocumentScan({action:'stop'}));
// The service takes at most 96 photos per request and needs a retry key, so a lost reply can be sent again safely.
async function returnDocuments(photos){
 const version=navigation;
 if(!photos.length)return;
 if(photos.length>1&&!await askAdmin('hidden',`Show selected photos in the album (${photos.length})?`,'Show in the album',
  'They join their events again, and the document check learns that they are ordinary photos. Photos hidden for another reason stay hidden.'))return;
 if(version!==navigation)return;
 const error=$('#documents-error');error.textContent='';
 let returned=0,still=0,problem=null;
 for(let i=0;i<photos.length;i+=96){
  const part=photos.slice(i,i+96),slot=`return:documents:${part.join(',')}`,retry=trainingRetryFor(slot);
  try{
   const r=await api('/api/admin/training/hidden/return',{module:'documents',photos:part,revision:documentsHidden?.revision??0,retry});
   clearTrainingRetry(slot);
   if(version!==navigation)return;
   returned+=r.returned??part.length;still+=r.stillHidden||0;
   for(const id of part)documentsPicked.delete(id);
   if(documentsHidden&&typeof r.revision==='number')documentsHidden.revision=r.revision;
  }catch(err){
   if(!isNetworkError(err))clearTrainingRetry(slot);
   if(version!==navigation)return;
   problem=err;break;
  }
 }
 if(returned||still)toast(hiddenReturnToast(returned,still));
 // Reload first: loading the list clears the error line.
 await loadDocuments(version);
 if(problem&&version===navigation){
  error.textContent=problem.status===409?(returned?'The album changed. Some photos were shown; check the rest again.':'The album changed. Showing the latest list. Select the photos again.'):problem.message;
  error.scrollIntoView?.({block:'nearest'});
 }
}
$('#admin-documents')?.addEventListener('click',ev=>{
 const card=ev.target.closest('[data-document-photo]');
 if(ev.target.closest('[data-document-return]'))return returnDocuments([card.dataset.documentPhoto]);
 if(ev.target.closest('#documents-return-many'))return returnDocuments([...documentsPicked]);
 if(ev.target.closest('#documents-select-all')){for(const it of documentsHidden?.items||[])documentsPicked.add(it.photo);return drawDocuments()}
 if(ev.target.closest('#documents-clear')){documentsPicked.clear();return drawDocuments()}
 if(ev.target.closest('#documents-hidden-more'))return loadDocuments(navigation,documentsHidden?.items?.length||0);
 if(ev.target.closest('#documents-waiting-open')){heldKind='document';heldOffset=0;heldSelected.clear();location.hash='#admin-held';return}
});
$('#admin-documents')?.addEventListener('change',ev=>{
 const box=ev.target.closest('[data-document-pick]');if(!box)return;
 const id=box.closest('[data-document-photo]').dataset.documentPhoto;
 if(box.checked)documentsPicked.add(id);else documentsPicked.delete(id);
 box.closest('article').classList.toggle('picked',box.checked);
 documentsSelection();
});
