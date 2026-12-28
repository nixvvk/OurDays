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
  if(held.arriving){guide.hidden=false;guide.innerHTML+=' An import is still running. Its photos are not in this list yet.'}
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
   <label class="admin-pick" ${p.private?'hidden':''}><input type="checkbox" data-held-pick ${p.private?'disabled':''} aria-label="Select waiting photo"></label>
   ${covered?'<button type="button" class="private-reveal" data-reveal>Show private photo</button>':''}
   <a href="${esc(p.full)}" target="_blank" rel="noopener" ${covered?'hidden':''}><img loading="${p.printProof?'eager':'lazy'}" decoding="async" ${covered?'data-src':'src'}="${esc(p.thumb)}" data-full="${esc(p.full)}" alt="Private upload"></a>
   <div class="admin-photo-body"><small>Private upload · ${esc(fmt(p.date))||'No capture date'}</small>
   ${'sender' in p?`<small class="held-sender">${esc(senderLabel(p.sender))}</small>`:''}
   ${p.printKind?`<strong>${p.printKind==='mono'?'Possible old print · face and black-and-white tones':p.printKind==='sepia'?'Possible old print · face and sepia tones':'Undated photo'}</strong>${p.printProof?'':'<small>Old photos can be shared without a date or names.</small>'}`:p.awaitPeople&&!p.private&&!p.document?'<strong>Imported without names</strong><small>Choose who is here or check suggestions in Confirm people. Until a name is confirmed or verified, this photo stays private.</small>':''}
   ${p.petLabel?`<small>Pet label · ${esc(labels.get(p.petLabel)||'')}</small>`:''}
   ${p.petFound?'<strong class="paper-alert">Pet found by the app</strong>':''}
   ${p.needPeople?'<small>The sender asked for photos with at least two family members</small>':''}
   ${p.screenshot?'<strong class="paper-alert">Looks like a screenshot</strong>':p.document?'<strong class="paper-alert">Looks like a document</strong>':''}${p.private?`<strong class="paper-alert">${held.recheck&&heldKind==='recheck'?'No exposure flagged':held.recheck&&heldKind==='unverified'?'Needs a manual check':p.unavailable?'Privacy check incomplete':'May be intimate'}</strong><small data-private-note>${heldKind==='recheck'?'Review here or resume cleared imports above.':'Review individually before sharing.'}</small><button type="button" class="held-confirm" data-held-confirm hidden>Safe to share · select</button>`:''}
   ${archiveButton(p)?'<button type="button" class="admin-restore" data-print-document disabled>Add to Old photos</button><small>Rephotographed print? You can leave the year and names unknown.</small>':''}
   ${HeldDates.field(p)}
   ${p.unmapped||suggested.length<(p.suggested||[]).length?'<strong class="paper-alert">Check the library names</strong>':''}
   ${suggested.length?`<small>Names from import · ${suggested.map(id=>esc(labels.get(id))).join(', ')}</small>`:''}
   ${HeldNames.note(p,labels)}
   ${p.printProof?'<details><summary>Tag people (optional)</summary>':'<small>Who should be tagged if you add this?</small>'}
   <div class="held-people" role="group" aria-label="Who is in the photo">${[...labels].map(([id,name])=>
    `<button type="button" class="held-person" data-person="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
   ${p.printProof?'</details>':''}<button type="button" class="admin-restore" data-held-add disabled>${p.printProof?'Add to Old photos':'Add to the album'}</button><button type="button" class="admin-delete" data-held-dismiss>Set aside</button></div></article>`;
 }
}
function heldRecheckPanel(){
 const cleared=held.totals?.cleared;
 if(!held.totals?.sensitive&&!cleared)return '';
 const counts=held.recheck;
 if(!counts&&cleared)return `<div class="held-group"><p><strong>No longer marked as private · ${cleared}</strong><small>The album learned from your answers. These photos still wait here. Nothing was shared.</small></p><button class="admin-restore" type="button" data-import="recheck">Look at them</button></div>`;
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
function updateHeld(){
 HeldNames.update();HeldDates.update();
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
   card.querySelector('[data-private-note]').textContent=confirmed?'Checked by you. You can now select this photo.':
    shown&&!loaded?'Wait for the photo to load. If it fails, refresh this page.':
    resumeTab(heldKind)&&held.resumeParts?.some(part=>part.photos.includes(id))?'Review here or resume cleared imports above.':'Review individually before sharing.';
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
 if(action==='add-frames'){photos=held.frames?.slice();if(!photos?.length)return}
 const n=action==='dismiss-copies'?held.counts.copy:action==='add-frames'?photos.length:all?held.counts.unsure:photos.length;
 if(action==='add-frames'){
  if(!await askAdmin('held',`Stack matching photos (${n})?`,'Add to stacks',
   'Each photo will go behind its match. The same covers will stay visible. You can undo this step.'))return;
 }else if(all||n>1||heldSelected.size){
  const title=all?`Set aside all waiting photos (${n})?`:`Set aside these photos (${n})?`;
  const text=all?'This applies to all pages. Copies and other frames stay where they are. You can undo this step.':
   'These photos will stay on the server. You can undo this step.';
  if(!await askAdmin('held',title,'Set aside',text))return;
 }
 const dismissIdx=action==='dismiss'&&Array.isArray(photos)&&photos.length?held.unsure.findIndex(p=>photos.includes(p.id)):-1;
 const removed=action==='dismiss'&&Array.isArray(photos)?new Set(photos):null;
 const nextAfter=dismissIdx>=0?held.unsure.slice(dismissIdx+1).find(p=>!removed.has(p.id))?.id||'':'';
 let done=false;
 await heldRun(async()=>{
  const r=await api('/api/admin/held/decide',photos?{action,photos}:all?{action,ticket:held.ticket}:{action});
  if(all){heldSelected.clear();heldPeople.clear();heldOffset=0}
  for(const id of photos||[]){heldPeople.delete(id);heldSelected.delete(id)}
  toast(action==='add-frames'?`Added behind their photos: ${r.added}`:`Set aside: ${r.dismissed}`);await load();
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
 const note=documents?'I checked every selected picture. These are old photos and contain no documents or screenshots. Share them with the family. Only the names I selected will be added.':
  'I checked these old photos. Share them with the family without a date. Only the names I selected will be added.';
 const warning=dated?'\n\n'+'Pictures with a recorded date'+' · '+dated+'\n'+'The album will show Year unknown. Original dates are preserved in the files.':'';
 if(!await askAdmin('held','Add to Old photos'+' · '+photos.length+'?','Add to Old photos',note+warning))return;
 if(held!==page)return;
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos,oldPhotos:true,...(documents?{documentPrints:true}:{})});
  for(const p of chosen){heldPeople.delete(p.id);heldSelected.delete(p.id)}
  toast(heldAddResult(r,'Added to Old photos · '+r.added));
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
  if(!await askAdmin('held','Discard this unfinished upload?','Discard upload',
   'Its pictures are set aside privately and any waiting files from this upload are removed.',
   {danger:true,submit:()=>api('/api/admin/uploads/batches/'+encodeURIComponent(batchId)+'/discard',{})})){return}
  toast('Upload discarded');await load();return;
 }
 if(ev.target.closest('[data-resume-cleared]'))return resumeCleared();
 if(ev.target.closest('#held-own'))return OwnAdds.click(ev);
 const category=ev.target.closest('[data-import]');
 if(category)return heldPage(0,heldLimit,category.dataset.import);
 const step=ev.target.closest('[data-held-step]');if(step)return heldStep(step.dataset.heldStep);
 const undo=ev.target.closest('[data-held-undo]');
 if(undo)return heldRun(async()=>{const r=await api('/api/admin/held/undo',{batch:undo.dataset.heldUndo});toast(`Step undone. Photos waiting again: ${r.returned+r.taken}`);await load()});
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
 if(ev.target.closest('[data-held-add]')&&!await askAdmin('held','Add this photo to the album?','Add to the album',
  privatePhoto?'This photo was held for privacy. Confirm you have checked it and it is safe for everyone in the album.':'Everyone will see this photo with the selected names. Check that it is safe to share.',
  {preview:card.querySelector('img').src}))return;
 if(ev.target.closest('[data-held-add]'))return heldRun(async()=>{const r=await api('/api/admin/held/add',{photo:id,members:[...(heldPeople.get(id)||[])],...HeldNames.sent(id),privacyChecked:privatePhoto,date:HeldDates.typed(id)});heldPeople.delete(id);heldSelected.delete(id);toast(`Added to the album: ${Locale.content(r.eventTitle)||'Untitled'}`);await load()});
});
