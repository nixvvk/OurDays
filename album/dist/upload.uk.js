'use strict';
const U=s=>document.querySelector(s),esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const STORAGE_LIST='family-upload-batches',STORAGE_LAST='family-upload-batch',VALID_ID=/^[A-Za-z0-9_-]{1,80}$/;
let batch=null,shownBatch=null,batchStates=new Map(),savedBatches=[],refreshVersion=0,pending=[],sending=false,poll=null,limits=null;
// tripDoubt (per batch): photos the server refused for a trip ({id: 'home' | 'nobody' | 'unknown'}); each gets a box to confirm it.
const EDITABLE=new Set(['ready','similar','document','undated']);
function stateFor(id){if(!batchStates.has(id))batchStates.set(id,{choices:new Map(),tripDoubt:{},members:[],date:'',shootDate:'',shootTitle:'',shootDateCustom:false,shootTitleCustom:false,shootDateFinal:false});return batchStates.get(id)}
function readStore(key){try{return localStorage.getItem(key)}catch{return null}}
function writeStore(key,value){try{localStorage.setItem(key,value)}catch{}}
function removeStore(key){try{localStorage.removeItem(key)}catch{}}
function readSavedList(includeLegacy=false){
 let raw;try{raw=localStorage.getItem(STORAGE_LIST)}catch{return null}
 const seen=new Set(),out=[];
 const add=item=>{if(!item||typeof item.id!=='string'||!VALID_ID.test(item.id)||seen.has(item.id))return;seen.add(item.id);out.push({id:item.id,title:typeof item.title==='string'?item.title:'',created:typeof item.created==='string'?item.created:''})};
 try{if(raw){const parsed=JSON.parse(raw);if(Array.isArray(parsed))for(const item of parsed)add(item)}}catch{}
 if(includeLegacy){const legacy=readStore(STORAGE_LAST);if(legacy)add({id:legacy,title:'',created:''})}
 return out.slice(0,50);
}
function loadSaved(){const stored=readSavedList(true);if(stored!==null)savedBatches=stored}
function persistSaved(){
 writeStore(STORAGE_LIST,JSON.stringify(savedBatches));
 const last=readStore(STORAGE_LAST);
 if(last&&!savedBatches.some(b=>b.id===last))removeStore(STORAGE_LAST);
}
function rememberBatch(info,keepOrder=false){
 if(!info||typeof info.id!=='string'||!VALID_ID.test(info.id))return;
 const list=readSavedList()??[...savedBatches];
 const idx=list.findIndex(b=>b.id===info.id);
 const entry={id:info.id,title:typeof info.title==='string'?info.title:(idx>=0?list[idx].title:''),created:typeof info.created==='string'&&info.created?info.created:(idx>=0?list[idx].created:new Date().toISOString())};
 if(keepOrder&&idx>=0)list[idx]=entry;
 else{if(idx>=0)list.splice(idx,1);list.unshift(entry);if(list.length>50)list.length=50}
 savedBatches=list;
 persistSaved();renderHistory();
}
function forgetBatch(id){
 const stored=readSavedList(),base=stored??savedBatches;
 const next=base.filter(b=>b.id!==id);
 const changed=next.length!==base.length||next.length!==savedBatches.length;
 savedBatches=next;
 if(changed){persistSaved();renderHistory()}
 else if(readStore(STORAGE_LAST)===id)removeStore(STORAGE_LAST);
}
function renderHistory(){
 U('#upload-history').innerHTML='<option value="">Виберіть добірку</option>'+savedBatches.map(b=>{
  const date=b.created&&!Number.isNaN(Date.parse(b.created))?' · '+esc(new Date(b.created).toLocaleDateString(Locale.locale)):'';
  return `<option value="${esc(b.id)}">${esc(Locale.content(b.title||'Доповнення події'))}${date}</option>`;
 }).join('');
 U('#upload-history').value=batch&&savedBatches.some(b=>b.id===batch.id)?batch.id:'';
}
async function api(path,options={}){const r=await fetch(path,{cache:'no-store',...options});let d;try{d=await r.json()}catch{throw Object.assign(Error(r.status===413?'Файл перевищує допустимий розмір.':'Сервіс завантаження поки недоступний.'),{status:r.status})}if(!r.ok)throw Object.assign(Error(Locale.error(d.error)||'Не вдалося виконати запит'),{status:r.status,tripDoubt:d.tripDoubt});return d}
const post=(path,value)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
function memberInputs(selected=[],prefix=''){return FamilyFilter.members.map(m=>`<label><input type="checkbox" value="${esc(m.id)}" ${selected.includes(m.id)?'checked':''} ${prefix?`aria-label="${esc(prefix)}: ${esc(m.label)}"`:''}>${esc(m.label)}</label>`).join('')}
function captureChoices(){
 if(!shownBatch)return;
 const s=stateFor(shownBatch);
 s.members=[...U('#batch-members').querySelectorAll('input:checked')].map(e=>e.value);
 s.date=U('#batch-date').value||'';
 for(const el of document.querySelectorAll('.upload-photo')){
  if(!el.querySelector('[data-select]'))continue;
  s.choices.set(el.dataset.id,{selected:!!el.querySelector('[data-select]')?.checked,members:[...el.querySelectorAll('.upload-members input:checked')].map(e=>e.value),date:el.querySelector('[data-date]')?.value||'',notDocument:!!el.querySelector('[data-document]')?.checked,differentPhoto:!!el.querySelector('[data-similar]')?.checked,onTrip:!!el.querySelector('[data-trip]')?.checked});
 }
}
function hideDiscardConfirm(){const box=U('#discard-confirm');if(box)box.hidden=true;const btn=U('#discard-confirm-btn');if(btn)btn.disabled=false;const keep=U('#discard-keep');if(keep)keep.disabled=false}
function resetView(){clearTimeout(poll);refreshVersion++;shownBatch=null;U('#review-photos').innerHTML='';U('#upload-review').hidden=true;U('#publish-error').textContent='';U('#publish-result').textContent='';hideDiscardConfirm()}
function renderReview(force=false){
 const s=stateFor(batch.id),tripDoubt=s.tripDoubt,switching=shownBatch!==batch.id;
 shownBatch=batch.id;
 if(switching){U('#batch-members .upload-members').innerHTML=memberInputs(s.members);U('#batch-date').value=s.date}
 U('#upload-review').hidden=false;const counts={};for(const p of batch.files)counts[p.status]=(counts[p.status]||0)+1;
 U('#review-counts').textContent=`Файли: ${batch.files.length}. Готові: ${counts.ready||0}. Очікують: ${(counts.similar||0)+(counts.private||0)+(counts.undated||0)}. Документи й знімки екрана: ${counts.document||0}. Дублікати: ${counts.duplicate||0}. Помилки: ${counts.error||0}. Перевіряються: ${(counts.queued||0)+(counts.processing||0)}.`;
 const doubt={home:'Зроблено вдома, а не в цій подорожі.',nobody:'На фото немає нікого, хто був у цій подорожі.',unknown:'Місце невідоме. Підтвердьте, що це фото з подорожі.'};
 const names={queued:'У черзі',processing:'Перевіряємо',ready:'Готово',document:'Документ або знімок екрана',private:'Приватна перевірка',undated:'Потрібна дата',similar:'Схожий знімок',duplicate:'Дублікат — пропущено',error:'Помилка',published:'В альбомі',deleted:'Видалено назавжди',removed:'Видалено раніше — не додається',dismissed:'Відкладено адміністратором'};
 const isShoot=typeof UploadShoot!=='undefined'&&UploadShoot.isShoot(batch);
 if(typeof UploadShoot!=='undefined')UploadShoot.renderReview(batch,s,U);
 const stateKey=p=>`${p.status}|${batch.published?1:0}|${isShoot?1:0}|${tripDoubt[p.id]||''}|${p.reason||''}|${p.waitingBatch||''}|${p.similar?.length||0}`;
 const cardHTML=p=>{const edit=EDITABLE.has(p.status)&&!batch.published;let c=s.choices.get(p.id);if(!c){c={selected:p.status==='ready'||(isShoot&&p.status==='undated'),members:[...FamilyFilter.people(p)],date:p.date?.slice(0,10)||'',notDocument:false,differentPhoto:false,onTrip:false};if(edit)s.choices.set(p.id,c)}const statusLabel=esc(p.status==='duplicate'&&p.waitingBatch?'Чекає в іншому завантаженні':(names[p.status]||p.status));return `<article class="upload-photo ${esc(p.status)}" data-id="${esc(p.id)}" data-state="${esc(stateKey(p))}">${p.thumb?`<a href="${esc(p.preview)}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(p.thumb)}" alt="${esc(p.name)}"></a>`:'<div class="upload-placeholder">'+statusLabel+'</div>'}<div class="upload-photo-body"><span class="upload-badge">${statusLabel}</span><p class="upload-filename">${esc(p.name)}</p>${p.reason?`<p>${esc(Locale.error(p.reason))}</p>`:''}${p.similar?.length?`<div class="upload-similar"><p>Уже є схожі фото:</p>${p.similar.map(x=>`<a href="${esc(x.src)}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(x.src)}" alt="Схожий знімок"></a>`).join('')}</div>`:''}${edit?`<label class="upload-choose"><input type="checkbox" data-select ${c.selected?'checked':''}>Додати цей знімок</label>${isShoot?'':`<label>Дата знімання<input type="date" data-date value="${esc(c.date)}"></label>`}<div class="upload-members">${memberInputs(c.members,p.name)}</div>${p.document?.suspected?`<label class="upload-confirm"><input data-document type="checkbox" ${c.notDocument?'checked':''}>Я перевірив(-ла) і хочу поділитися цим фото</label>`:''}${p.similar?.length?`<label class="upload-confirm"><input data-similar type="checkbox" ${c.differentPhoto?'checked':''}>Це інший кадр, його теж варто зберегти</label>`:''}${doubt[tripDoubt[p.id]]?`<p>${doubt[tripDoubt[p.id]]}</p><label class="upload-confirm"><input data-trip type="checkbox" ${c.onTrip?'checked':''}>Я перевірив(-ла): це фото зроблено в подорожі</label>`:''}`:''}</div></article>`};
 const container=U('#review-photos');
 if(switching||force||!container.children?.length){
  container.innerHTML=batch.files.map(cardHTML).join('');
 }else{
  const existing=new Map([...document.querySelectorAll('.upload-photo')].map(el=>[el.dataset.id,el])),present=new Set();
  for(const p of batch.files){
   present.add(p.id);
   const cur=existing.get(p.id),key=stateKey(p);
   if(cur&&(cur.dataset.state===key||cur.contains?.(document.activeElement)))continue;
   const box=document.createElement('div');box.innerHTML=cardHTML(p);const fresh=box.firstElementChild;
   if(fresh){if(cur)cur.replaceWith(fresh);else container.append(fresh)}
  }
  for(const [id,el] of existing)if(!present.has(id))el.remove();
 }
 const busy=batch.published||sending||!!(counts.queued||counts.processing);U('#publish-upload').disabled=busy;const discardBtn=U('#discard-upload');if(discardBtn){discardBtn.hidden=!!batch.published;discardBtn.disabled=busy}if(busy)hideDiscardConfirm();if(batch.published&&!U('#publish-result').textContent)U('#publish-result').textContent='Цю добірку вже додано. Відкрийте альбом або завантажте наступну.';
}
async function refreshBatch(){
 if(!batch)return;
 if(shownBatch===batch.id)captureChoices();
 const id=batch.id,version=++refreshVersion;
 let next;
 try{next=await api('/api/uploads/batches/'+id)}
 catch(e){
  if(e.status===404){
   forgetBatch(id);
   if(version===refreshVersion&&batch?.id===id){
    batch=null;resetView();
    throw Object.assign(Error('Це завантаження більше не можна продовжити тут.'),{status:404});
   }
  }
  throw e;
 }
 if(version!==refreshVersion||batch?.id!==id)return;
 batch=next;
 if(batch.published)forgetBatch(id);else rememberBatch(batch,true);
 renderReview();
 if(batch.files.some(p=>['queued','processing'].includes(p.status))&&!batch.published){clearTimeout(poll);poll=setTimeout(()=>refreshBatch().catch(e=>{if(batch?.id===id)U(U('#upload-review').hidden?'#transfer-status':'#publish-error').textContent=e.message}),2500)}
}
async function syncHistory(){
 const last=readStore(STORAGE_LAST);
 await Promise.all([...savedBatches].map(async entry=>{
  try{
   const d=await api('/api/uploads/batches/'+entry.id);
   if(d.published)forgetBatch(entry.id);
   else rememberBatch(d,true);
  }catch(e){
   if(e.status===404)forgetBatch(entry.id);
  }
 }));
 renderHistory();
 return last;
}
async function transfer(){sending=true;U('#language').disabled=true;U('#upload-send').disabled=true;U('#retry-upload').hidden=true;U('#upload-progress').hidden=false;let failed=false;try{for(let i=0;i<pending.length;i++){const f=pending[i];if(f.done)continue;U('#transfer-status').textContent=`Передаємо ${i+1} із ${pending.length}: ${f.file.name}`;await api('/api/uploads/batches/'+batch.id+'/files',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Upload-Id':f.id,'X-File-Name':encodeURIComponent(f.file.name)},body:f.file});f.done=true;U('#upload-progress').value=Math.round((i+1)/pending.length*100)}U('#transfer-status').textContent='Передавання завершено. Сервер перевіряє фотографії.'}catch(e){failed=true;U('#transfer-status').textContent=e.message;U('#retry-upload').hidden=false}finally{sending=false;U('#language').disabled=false;U('#upload-send').disabled=false;await refreshBatch();renderHistory();if(!failed)pending=[]}}
U('#new-upload').onsubmit=async e=>{e.preventDefault();U('#publish-error').textContent='';try{const files=[...U('#upload-files').files];if(!files.length||files.length>limits.maxBatch)throw Error('Виберіть від 1 до 300 фотографій');if(files.some(f=>f.size>limits.maxFileBytes))throw Error('Один із файлів перевищує 40 МБ. Зменште його або приберіть із добірки.');if(sending||pending.some(f=>!f.done))throw Error('Спочатку завершіть поточне передавання.');const body=typeof UploadShoot!=='undefined'?UploadShoot.formPayload(e.target):Object.fromEntries(new FormData(e.target));const created=await post('/api/uploads/batches',body);captureChoices();resetView();batch=created;batchStates.delete(batch.id);rememberBatch(created);writeStore(STORAGE_LAST,batch.id);pending=files.map((file,i)=>({file,id:Date.now().toString(36)+'-'+i,done:false}));await transfer()}catch(err){U('#transfer-status').textContent=err.message}};
U('#retry-upload').onclick=()=>transfer().catch(e=>U('#transfer-status').textContent=e.message);
U('#upload-target').onchange=()=>{U('#new-event-fields').hidden=!!U('#upload-target').value;if(typeof UploadShoot!=='undefined')UploadShoot.syncForm(U('#new-upload'))};
if(U('#new-upload')?.elements?.kind)U('#new-upload').elements.kind.onchange=()=>{if(typeof UploadShoot!=='undefined')UploadShoot.syncForm(U('#new-upload'))};
if(typeof UploadShoot!=='undefined')UploadShoot.bindReview(()=>batch,stateFor,U);
U('#batch-members .upload-members').innerHTML=memberInputs();
U('#apply-members').onclick=()=>{if(!batch)return;captureChoices();const s=stateFor(batch.id);for(const c of s.choices.values())if(c.selected)c.members=[...s.members];renderReview(true)};
U('#apply-date').onclick=()=>{if(!batch)return;captureChoices();const s=stateFor(batch.id);for(const c of s.choices.values())if(c.selected&&!c.date)c.date=s.date;renderReview(true)};
U('#upload-history').onchange=async()=>{if(sending||pending.some(f=>!f.done)){U('#transfer-status').textContent='Спочатку завершіть поточне передавання.';return}const id=U('#upload-history').value;if(!id)return;captureChoices();resetView();U('#transfer-status').textContent='';batch={id};writeStore(STORAGE_LAST,id);try{await refreshBatch()}catch(e){if(!batch||batch.id===id)U('#transfer-status').textContent=e.message}};
U('#publish-upload').onclick=async()=>{if(!batch)return;captureChoices();const activeId=batch.id,s=stateFor(activeId),editable=new Set(batch.files.filter(p=>EDITABLE.has(p.status)).map(p=>p.id));U('#publish-error').textContent='';const photos=[...s.choices].filter(([id,c])=>editable.has(id)&&c.selected).map(([id,c])=>({id,members:c.members,date:c.date,notDocument:c.notDocument,differentPhoto:c.differentPhoto,onTrip:c.onTrip}));try{U('#publish-upload').disabled=true;const extra=typeof UploadShoot!=='undefined'?UploadShoot.publishFields(batch,s,U):{};const d=await post('/api/uploads/batches/'+activeId+'/publish',{photos,...extra});forgetBatch(activeId);if(batch?.id===activeId){const targetYear=d.year||photos[0]?.date.slice(0,4)||'2026',eventHash='#event='+esc(encodeURIComponent(d.eventId||''));const batchById=new Map((batch.files||[]).map(f=>[f.id,f]));let storeRef=null;try{storeRef=localStorage}catch{}const savedPrefs=FamilyFilter.readPrefs(storeRef),savedFamily=FamilyFilter.selectedFromPrefs(savedPrefs);const byId=new Map(FamilyFilter.members.map(m=>[m.id,m]));const toPhoto=p=>({people:(p.members||[]).map(id=>byId.get(id)?.aliases?.[0]||byId.get(id)?.label||id),pet:batchById.get(p.id)?.pet===true});const hiddenByFilter=photos.some(p=>!FamilyFilter.matches(toPhoto(p),savedFamily,'groups',savedPrefs));const linkIds=new Set([...savedFamily,...photos.flatMap(p=>p.members||[]).filter(Boolean)]);if(photos.some(p=>batchById.get(p.id)?.pet===true))for(const m of FamilyFilter.groupMembers('pets'))linkIds.add(m.id);const showLink=hiddenByFilter?` Деякі додані фото приховані поточним фільтром людей. <a class="show-added-link" href="/uk.html?year=${esc(targetYear)}&people=${esc(encodeURIComponent([...linkIds].join(',')))}&match=groups${eventHash}">Показати додані фото</a>`:'';U('#publish-result').innerHTML=`Додано ${esc(d.photos||photos.length)} фото. <a href="/uk.html?year=${esc(targetYear)}${eventHash}">Відкрити в альбомі</a>${showLink}`;await refreshBatch();refreshTargets().catch(()=>{})}renderHistory()}catch(e){if(e.tripDoubt)s.tripDoubt=e.tripDoubt;if(batch?.id!==activeId)return;U('#publish-error').textContent=e.message;U('#publish-upload').disabled=false;if(e.tripDoubt)renderReview(true)}};
const discardUploadBtn=U('#discard-upload'),discardConfirmBox=U('#discard-confirm'),discardConfirmText=U('#discard-confirm-text'),discardKeepBtn=U('#discard-keep'),discardConfirmBtn=U('#discard-confirm-btn');
if(discardUploadBtn)discardUploadBtn.onclick=()=>{if(!batch||batch.published||sending)return;U('#publish-error').textContent='';const count=(batch.files||[]).length;if(discardConfirmText)discardConfirmText.textContent=`Скасувати це завантаження? ${Locale.count(count,'photo')} не буде додано до альбому. Тут це не можна повернути.`;if(discardConfirmBox)discardConfirmBox.hidden=false;if(discardKeepBtn){discardKeepBtn.disabled=false;discardKeepBtn.focus?.()}if(discardConfirmBtn)discardConfirmBtn.disabled=false};
if(discardKeepBtn)discardKeepBtn.onclick=()=>{hideDiscardConfirm();discardUploadBtn?.focus?.()};
if(discardConfirmBox&&discardConfirmBox.addEventListener)discardConfirmBox.addEventListener('keydown',e=>{if(e.key==='Escape'){hideDiscardConfirm();discardUploadBtn?.focus?.()}});
if(discardConfirmBtn)discardConfirmBtn.onclick=async()=>{if(!batch||batch.published||sending)return;const activeId=batch.id;U('#publish-error').textContent='';discardConfirmBtn.disabled=true;if(discardKeepBtn)discardKeepBtn.disabled=true;if(discardUploadBtn)discardUploadBtn.disabled=true;U('#publish-upload').disabled=true;try{await post('/api/uploads/batches/'+activeId+'/discard',{});batchStates.delete(activeId);forgetBatch(activeId);if(batch?.id===activeId){batch=null;resetView();U('#transfer-status').textContent='Завантаження скасовано.'}renderHistory()}catch(e){if(batch?.id!==activeId)return;hideDiscardConfirm();U('#publish-error').textContent=e.message;renderReview(true)}};
if(typeof window!=='undefined'&&window.addEventListener)window.addEventListener('storage',e=>{if(e.key===STORAGE_LIST){loadSaved();renderHistory()}});
async function refreshTargets(){const cur=U('#upload-target').value;const d=await api('/api/uploads/events');U('#upload-target').innerHTML='<option value="">Нова подія</option>'+d.events.map(e=>`<option value="${esc(e.id)}">${esc(Locale.content(e.title))} · ${esc(e.start)}${e.separate?' · Фотосесія':''}</option>`).join('');if(cur)U('#upload-target').value=cur}
(async()=>{const noPeople=U('#upload-no-people');if(noPeople)noPeople.hidden=FamilyFilter.members.length>0;try{limits=await api('/api/uploads/status');const docNotice=U('#upload-document-notice');if(docNotice)docNotice.hidden=limits.documentCheck!==false;if(!limits.enabled)throw Error('Завантаження недоступне. Попросіть адміністратора перевірити службу альбому.');U('#upload-status').textContent=limits.indexReady?'Можна завантажувати фото до домашнього альбому.':'Сервер індексує наявні фото. Можна завантажувати; перевірка почнеться після підготовки індексу.';U('#upload-workspace').hidden=false;await refreshTargets();loadSaved();renderHistory();const last=await syncHistory();if(!batch&&last&&savedBatches.some(b=>b.id===last)){batch={id:last};try{await refreshBatch();U('#upload-history').value=last}catch(e){if(!batch||batch.id===last)U('#transfer-status').textContent=e.message}}}catch(e){U('#upload-status').textContent=e.message==='Не знайдено'?'Завантаження стане доступним після оновлення сервісу на домашньому сервері.':e.message}})();
