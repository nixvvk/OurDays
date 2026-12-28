'use strict';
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
  if(module==='faces')return 'Confirm matching faces. Automatic naming has its own accuracy test.';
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
// Why auto-hide is still on after the limits changed, or why it went off without a click (filter_audit.why).
const AUTO_HIDE_WHY={
 kept:'Auto-hide stays on: the filter has learned since its verification and still finds all checked photos.',
 limits:'Auto-hide was switched off: the limits changed, and the verification no longer covers them.',
 answer:'Auto-hide was switched off: an administrator brought one of its photos back, called it safe or was not sure.',
 earlier:'Auto-hide was switched off: an earlier rule was restored, and it needs a verification of its own.',
 reader:'Auto-hide is paused: the private content reader is not available or has changed.',
 backup:'Auto-hide is off since the album was restored from a backup.'
};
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
  btn.textContent=waiting?`Open Sort imports (${waiting})`:`Open training (${optionalPending})`;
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
  const why=AUTO_HIDE_WHY[m.audit?.why];
  const whyNote=why?`<p class="muted training-audit" data-auto-hide-why>${esc(why)}</p>`:'';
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
   ${whyNote}${autoHideReadyNote}${readerNote}${sensNote}${missNote}${seriesFallbackNote}${faceRetryNote}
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

