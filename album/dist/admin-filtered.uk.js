'use strict';
// Logout and session expiry: forget the list, its ticks and any photo that was shown, and drop late replies.
function resetTrainingHidden(){
 const box=$('#training-hidden');if(box)box.hidden=true;
 const list=$('#training-hidden-list');if(list)list.replaceChildren();
 trainingHidden=null;trainingHiddenPicked.clear();trainingHiddenFilter='all';trainingHiddenLoad++;trainingHiddenReturning=false;
}
function hiddenFilterKindLabel(item){
 if(item.kind==='screenshot')return 'Знімок екрана';
 if(item.kind==='document'||item.module==='documents')return 'Документ';
 return 'Приватний вміст';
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
 if(status)status.textContent=items.length?`Приховано фільтром: ${trainingHidden.total||items.length}. Повернення знімає лише приховування цим фільтром, доповнює правило й призупиняє автоприховування для цього фільтра, доки його не перевірять знову.`:'Немає фото, прихованих автоматичними фільтрами.';
 if(bulkBtn)bulkBtn.hidden=trainingHiddenPicked.size===0;
 list.innerHTML=items.map(it=>{
  const key=it.module+' '+it.photo,picked=trainingHiddenPicked.has(key);
  const url=`/api/admin/training/photo/${encodeURIComponent(it.photo)}/preview`;
  const returnLabel=it.module==='documents'?'Це звичайне фото':'Повернути до сімейного альбому';
  const blurred='';
  return `<article class="admin-photo training-hidden-card${picked?' picked':''}${blurred}" data-hidden-photo="${esc(it.photo)}" data-hidden-module="${esc(it.module)}">
   <label class="admin-pick"><input type="checkbox" data-hidden-pick ${picked?'checked':''} aria-label="Вибрати це фото"></label>
   <img class="training-hidden-img" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(it.photo)}/full`)}" tabindex="0" alt="Фото для перевірки">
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
  ?`Повернуто з фільтра: ${returned}. Досі приховано з іншої причини: ${stillHidden}. Щоб повернути всюди, відкрийте «Приховані фото й відео».`
  :`Повернуто з фільтра: ${returned}`)+(filters>1?' Автоприховування для цих фільтрів призупинено, доки їх не перевірять знову.':' Автоприховування для цього фільтра призупинено, доки його не перевірять знову.');
}
// Returns {returned, stillHidden}, or null when nothing was returned. With quiet, the caller asks, reloads and reports,
// and errors are thrown to it.
async function returnHiddenFilter(module,photos,{ask=true,quiet=false}={}){
 if(!photos.length)return null;
 const version=navigation;
 if(!quiet&&trainingHiddenReturning)return null;
 if(ask&&photos.length>1&&!await askAdmin('training',`Повернути вибрані фото (${photos.length})?`,'Повернути вибрані',
  'Знімає лише приховування цим фільтром і вчить його більше не приховувати ці фото. Фото, приховані з іншої причини, залишаться прихованими.'))return null;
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
   if(version===navigation){await loadTraining();toast(err.message||'Альбом змінився. Показано актуальний список.')}
  }else $('#training-error').textContent=err.message;
  return null;
 }finally{if(!quiet&&trainingHiddenReturning===mine)trainingHiddenReturning=false}
}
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
 if(!await askAdmin('training',`Повернути вибрані фото (${total})?`,'Повернути вибрані',
  'Знімає лише власне приховування кожного фільтра й учить його більше не приховувати ці фото. Фото, приховані з іншої причини, залишаться прихованими.'))return;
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
  const text=`Не повернуто: ${failed}. ${problem}`.trim();
  $('#training-error').textContent=text;
  if(!returned)toast(text);
 }
}
$('#training-hidden-return-many')?.addEventListener('click',()=>returnHiddenSelection());
$('#training-hidden-more')?.addEventListener('click',()=>{
 if(trainingHidden?.items)loadTrainingHidden(trainingHidden.module||'all',trainingHidden.items.length);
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
  $('#documents-waiting-text').textContent=n?`Чекають на рішення (${n}). Вони не потрапляють до альбому, доки ви не вирішите.`:
   'Нічого не чекає. Нові фото, схожі на документи чи знімки екрана, чекатимуть тут на ваше рішення.';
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
 $('#documents-hidden-status').textContent=!documentsHidden?'Перевірка документів недоступна в цій версії сервера.':
  items.length?`Приховано як документи (${documentsHidden.total||items.length}). Коли ви показуєте фото в альбомі, перевірка теж навчається.`:
  'Немає фото, прихованих як документи.';
 documentsSelection(items.length);
 list.innerHTML=items.map(it=>{
  const on=documentsPicked.has(it.photo);
  return `<article class="admin-photo${on?' picked':''}" data-document-photo="${esc(it.photo)}">
   <label class="admin-pick"><input type="checkbox" data-document-pick ${on?'checked':''} aria-label="Вибрати це фото"></label>
   <img loading="lazy" decoding="async" src="${esc(`/api/admin/training/photo/${encodeURIComponent(it.photo)}/preview`)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(it.photo)}/full`)}" tabindex="0" alt="Прихований документ">
   <div class="admin-photo-body"><small>${esc(hiddenFilterKindLabel(it))}</small>
    <small>${esc(typeof it.date==='string'?fmt(it.date):'')}${it.eventTitle?` · ${esc(Locale.content(it.eventTitle))}`:''}</small>
    <button type="button" class="admin-restore" data-document-return>Показати в альбомі</button></div>
  </article>`;
 }).join('');
 $('#documents-hidden-more').hidden=!(items.length<(documentsHidden?.total||0));
}
// Select all and Clear are shown only when there is something to pick; the count follows the ticks.
function documentsSelection(shown=documentsHidden?.items?.length||0){
 const n=documentsPicked.size,many=$('#documents-return-many');
 many.hidden=!n;many.textContent=n?`Показати вибрані в альбомі (${n})`:'Показати вибрані в альбомі';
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
 const labels={idle:'Можна починати перевірку',running:'Перевіряємо фото',stopping:'Завершуємо перевірку фото',stopped:'Перевірку зупинено',failed:'Не вдалося завершити перевірку',done:'Перевірку завершено'};
 const tried=result.checked+result.errors;
 const progress=$('#documents-scan-progress');
 progress.hidden=!busy||!result.total;progress.max=result.total||1;progress.value=tried;
 const label=result.state==='done'&&(result.errors||result.skipped)?'Перевірку завершено з пропусками':labels[result.state];
 $('#documents-scan-status').textContent=label+(result.state==='idle'?'':' · '+tried+' / '+result.total);
 $('#documents-scan-detail').textContent=result.state==='idle'?'':[
  'Приховано як документи під час цієї перевірки ·'+' '+result.found,'Немає впевненості, залишено в альбомі ·'+' '+result.unsure,
  'Пропущено після змін ·'+' '+result.skipped,'Не вдалося перевірити ·'+' '+result.errors].join('  ·  ');
 $('#documents-scan-error').textContent=!result.available?'Локальна перевірка документів недоступна.':
  (result.errors||result.state==='failed'?'Деякі фото не вдалося перевірити. Вони залишаються в альбомі. Перевірте читач і запустіть знову.':'');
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
  $('#documents-scan-error').textContent=err.status===409?'Інша перевірка вже триває. Показуємо її хід.':err.message;
  // Never replay a start or stop. Read the current state again, with a short backoff, so the page cannot stay stuck.
  if(body!==undefined&&err.status!==409&&err.status<500){$('#documents-scan-start').disabled=false;return}
  if(tries<5)documentScanTimer=setTimeout(()=>refreshDocumentScan(undefined,false,tries+1),err.status===409?0:Math.min(30000,2000*2**tries));
  else{const start=$('#documents-scan-start');start.hidden=start.disabled=false;$('#documents-scan-stop').hidden=true;$('#documents-scan-progress').hidden=true;$('#documents-scan-status').textContent=$('#documents-scan-detail').textContent='';$('#documents-scan-error').textContent='Не вдалося отримати стан перевірки. Відкрийте «Документи» ще раз, щоб оновити.'}
 }
}
const documentsSection=$('#admin-documents');
if(documentsSection&&!documentsSection.firstElementChild&&!documentsSection.innerHTML){
 documentsSection.innerHTML=`<h2>Документи й знімки екрана</h2>
<p class="muted">Фото, схожі на документи чи знімки екрана, не потрапляють до альбому, доки ви не вирішите. Тут нічого не видаляється, і будь-яке з них можна знову показати в альбомі.</p>
<div class="documents-block"><h3>Чекають на рішення</h3><p id="documents-waiting-text" class="muted" role="status"></p><button type="button" class="primary" id="documents-waiting-open" hidden>Переглянути документи, що чекають</button></div>
<div class="documents-block" id="documents-scan-panel"><h3>Перевірити всі фото знову</h3>
<p class="muted" id="documents-scan-help">Ще раз перевірити всі фото в альбомі на документи й знімки екрана з урахуванням того, чого перевірка вже навчилася. Знайдене приховується як документи, доки ви не переглянете його нижче. Фото, щодо яких ви вже вирішили, не змінюються.</p>
<div class="settings-actions"><button type="button" class="primary" id="documents-scan-start" disabled>Перевірити всі фото знову</button><button type="button" class="text-button" id="documents-scan-stop" hidden>Зупинити перевірку</button></div>
<p id="documents-scan-status" role="status"></p><progress id="documents-scan-progress" hidden aria-labelledby="documents-scan-status"></progress>
<p id="documents-scan-detail" class="muted"></p><p id="documents-scan-error" role="alert"></p></div>
<div class="documents-block"><h3>Приховані як документи</h3><p id="documents-hidden-status" class="muted" role="status"></p><div class="admin-event-head"><button type="button" class="text-button" id="documents-select-all" hidden>Вибрати всі показані</button><button type="button" class="text-button" id="documents-clear" hidden>Зняти вибір</button><button type="button" class="admin-restore" id="documents-return-many" hidden>Показати вибрані в альбомі</button></div><p id="documents-error" class="error" role="alert"></p><div id="documents-hidden-list" class="admin-grid"></div><button type="button" class="text-button" id="documents-hidden-more" hidden>Показати ще</button></div>`;
}
$('#documents-scan-start')?.addEventListener('click',async()=>{
 const ok=await askAdmin('documents','Перевірити всі фото знову?','Перевірити всі фото',
  'Кожне фото, схоже на документ або знімок екрана, приховується з альбому й телевізора, доки ви не переглянете його тут. Фото, які ви вже залишили або показали в альбомі, не змінюються.',{danger:true});
 if(ok)await refreshDocumentScan({action:'start',confirmed:true});
});
$('#documents-scan-stop')?.addEventListener('click',()=>refreshDocumentScan({action:'stop'}));
// The service takes at most 96 photos per request and needs a retry key, so a lost reply can be sent again safely.
async function returnDocuments(photos){
 const version=navigation;
 if(!photos.length)return;
 if(photos.length>1&&!await askAdmin('hidden',`Показати вибрані фото в альбомі (${photos.length})?`,'Показати в альбомі',
  'Вони повернуться до своїх подій, а перевірка документів запам’ятає, що це звичайні фото. Фото, приховані з іншої причини, залишаться прихованими.'))return;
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
  error.textContent=problem.status===409?(returned?'Альбом змінився. Частину фото показано, перевірте решту ще раз.':'Альбом змінився. Показано актуальний список. Виберіть фото ще раз.'):problem.message;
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
