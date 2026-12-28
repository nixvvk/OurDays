'use strict';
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
  :(people.length?'Each person needs a passed random check, or the test that the album makes on the names in your photo library. One confirmed error pauses automatic naming.':'No people ready for automatic naming yet.');
 const recoveryBanner=recovering
  ?`<div class="training-ocr-note autoname-recovery"><p>${esc(`People forgotten after this backup was made: ${recCount}. Recognition is paused until you either apply those later Forgets again (removing restored prints, examples, confirmations, and automatic names for those people) or clear all recognition data from this backup. Photos themselves stay untouched.`)}</p><div class="training-card-actions"><button type="button" class="primary" data-autoname-recover="reapply">Apply the later Forgets again</button><button type="button" class="text-button" data-autoname-recover="clear">Clear recognition data</button></div></div>`
  :missingNote?`<div class="training-ocr-note autoname-recovery"><p>${esc(missingNote)}</p></div>`:'';
 list.innerHTML=recoveryBanner+people.map(p=>{
  const canEnable=p.canTurnOn??(p.audit?.state==='passed'&&!p.paused);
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
   ${!p.enabled&&!p.paused&&p.library?.state==='off'?`<p>${'Automatic naming is off. Somebody turned it off, or it ended when the album read the faces again.'}</p>`:''}
   ${OwnAdds.exam(p)}${OwnAdds.doubts(p)}${OwnAdds.button(p)}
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
  toast(OwnAdds.after(r&&r.paused?'Name removed. Automatic naming paused for this person.':'Name removed',r));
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
 await autoNameWrite(`autoname-check:${member}:${autoNameCheckState.revision}`,'/api/admin/people/auto-name/check',{member,revision:autoNameCheckState.revision,answers},async r=>{
  closeAutoNameCheck();
  const previous=navigation;
  toast('Saved'+(r?.sentBack?' '+'Photos that wait in Sort imports again'+' · '+r.sentBack:''));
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
 const says=ev.target.closest('[data-name-says]'),rec=ev.target.closest('[data-autoname-recover]');if(says)return OwnAdds.answer(says);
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
