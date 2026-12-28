'use strict';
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
 if(version===navigation)window.AdminOverview?.refreshNewBadge?.();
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
async function decideReview(kind,photos,action){
 const back=photos.filter(id=>review.kinds[kind].items.find(p=>p.photo===id)?.hidden).length;
 if(action==='keep'&&back&&!await askAdmin('review',`Keep for this check (${back})?`,'Keep for this check',
  'Clears only this check. Photos hidden for another reason stay hidden; use Hidden photos and videos to restore them everywhere.'))return;
 if(action==='hide'&&photos.length>1&&!await askAdmin('review',`Hide the selected photos (${photos.length})?`,
  'Hide selected','You can restore them later from Hidden photos and videos.'))return;
 const scans=Object.fromEntries(review.kinds[kind].items.filter(p=>p.scan&&photos.includes(p.photo)).map(p=>[p.photo,p.scan]));
 try{const r=await api('/api/admin/review/decide',{kind,photos,action,scans});for(const id of photos)reviewPicked.delete(kind+' '+id);toast(action==='hide'?`Photos hidden: ${r.decided}`:r.stillHidden>0?`Kept for this check: ${r.decided}. Still hidden for another reason: ${r.stillHidden}. Use Hidden photos and videos to restore everywhere.`:`Kept for this check: ${r.decided}`);await load()}catch(err){toast(err.message)}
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
function photoOf(id){for(const y of data.years)for(const e of y.events){const p=e.photos.find(p=>p.id===id);if(p)return {e,p}}}
async function confirmAction(act,id){
 let e,p,body,done,title,text,action;
 if(act==='restore-event'){
  e=events.get(id);p=e.photos[0];body={event:id,confirm:id};
  done=`Photos returned: ${e.photos.length}`;
 }else{
  ({e,p}=photoOf(id));body=act==='delete'?{photo:id,confirm:id}:{photo:id};
  done=p.play?HiddenVideo.done(act):act==='restore'?'Photo returned to the album':p.kind==='upload'?'Photo deleted for good':'Photo hidden for good';
 }
 if(act==='restore-event'){
  title=`Return all hidden photos of the event (${e.photos.length})?`;
  text=`These photos (${e.photos.length}) will appear again in the event “${Locale.content(e.title)||'Untitled'}”, and everyone who opens the album will see them. The picture shows the first of them. You can hide photos again in the event editor.`;
  action='Return all';
 }else if(act==='restore'){
  title=p.play?HiddenVideo.back:'Return the photo to the album?';
  text=`It will appear again in the event “${Locale.content(e.title)||'Untitled'}”, and everyone who opens the album will see it. You can hide it again in the event editor.`;
  action='Return to album';
 }else if(p.play){
  ({title,text}=HiddenVideo.gone);
  action='Delete for good';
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
 if(ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey||ev.button)return;
 const opener=ev.target?.closest?.('[data-open-full]');
 const img=opener?opener.closest('label,article,div')?.querySelector('img[data-full]'):ev.target?.closest?.('img[data-full]')||ev.target?.closest?.('a')?.querySelector?.('img[data-full]');
 if(!img||img.closest('#photo-viewer')||(!opener&&img.closest('label.pet-tile')))return;
 ev.preventDefault();ev.stopPropagation();openViewer(img);
},true);
document.addEventListener('keydown',ev=>{
 const link=ev.target?.matches?.('a')?ev.target:null;
 const img=ev.target?.matches?.('img[data-full]')?ev.target:link?.querySelector?.('img[data-full]')||null;
 if(img&&!img.closest('#photo-viewer')&&(ev.key==='Enter'||ev.key===' ')){ev.preventDefault();openViewer(img);return}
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

