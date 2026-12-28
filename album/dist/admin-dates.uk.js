'use strict';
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
  const labels={idle:'Можна починати перевірку',running:'Перевіряємо фото',stopping:'Завершуємо цю групу',stopped:'Перевірку зупинено',done:'Перевірку завершено',failed:'Не вдалося завершити перевірку'};
  $('#turn-status').textContent=result.available?labels[result.state]+(result.total?' · '+result.checked+' / '+result.total:''):'Автоматична перевірка недоступна';
  $('#turn-detail').textContent=result.available?
    'Збережено поворотів ·'+' '+result.changed+(result.errors?' · '+'Не вдалося прочитати ·'+' '+result.errors:''):
    'Щоб повернути фото вручну, відкрийте «За роками». Для автоматичної перевірки потрібен локальний зчитувач облич.';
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
  (items.length?'Перегляньте запропоновані повороти. «Зберегти зміни» застосовує лише ваші ручні повороти з усіх сторінок.':'Щоб знайти пропущені фото, зокрема пейзажі, відкрийте «За роками».'):
  (items.length?'Поверніть фото як слід і збережіть.':'Поки без фото.');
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
   <div class="turn-actions"><button type="button" data-delta="-1"><span class="turn-arrow" aria-hidden="true">↶</span> Ліворуч</button>
    <button type="button" data-delta="1"><span class="turn-arrow" aria-hidden="true">↷</span> Праворуч</button></div>
   <div class="turn-actions"><button type="button" class="admin-restore" data-turn-save>Зберегти поворот</button>
   ${hints?'<button type="button" class="text-button" data-keep-turn>Залишити оригінал</button>':q?'<button type="button" class="text-button" data-turn-reset>Повернути початкове положення</button>':''}</div></div>`;
  const image=card.querySelector('img');
  image.onload=()=>previewTurn(card,Number(card.dataset.delta));
  image.onerror=()=>{card.querySelectorAll('button').forEach(b=>b.disabled=true);card.querySelector('small').textContent='Не вдалося прочитати це фото.'};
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
 $('#turn-unsaved').textContent=count?'Незбережені зміни ·'+' '+count:view.message||'';
 $('#turn-discard').hidden=!count;
 $('#turn-undo').hidden=!view.last||!!count;
}
function stageTurn(view,card,delta){
 const photo=card.dataset.turnId,before=Number(card.dataset.before);
 if(!view.drafts.has(photo)&&view.drafts.size>=2000)return toast('Збережіть поточні зміни, перш ніж редагувати інші фото.');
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
 card.querySelector('[data-turn-note]').textContent=pending?'Ще не збережено':view.manual?'':'Запропонований вигляд';
}
function hasTurnDrafts(){
 return !!(turnView?.drafts?.size||turnView?.busy);
}
window.addEventListener('beforeunload',event=>{
 if(hasTurnDrafts()||formDraft()||highlightDraft()||(activeTool==='members'&&editingFamily)){event.preventDefault();event.returnValue=''}
});
async function discardTurns(){
 if(turnView?.busy)return false;
 return !hasTurnDrafts()||await askAdmin('turns','Відкинути незбережені повороти?','Відкинути зміни',
  'Натисніть «Скасувати», щоб залишитися й зберегти зміни. Якщо відкинути їх, ви втратите правки на всіх сторінках.',{danger:true});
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
  const text=undo?'Зміни поворотів скасовано':single?(reverse.length?'Поворот збережено':'Залишено оригінал'):'Збережено змін ·'+' '+changes.length;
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
   'Нічого не збережено. Фото змінилося або його більше не видно. Відкиньте зміни й перевірте ще раз.':err.message;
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
  return text||'Старі фото';
 }
 return String(year||'');
}
function fmtPhotoDate(item){
 const raw=String(item?.date??item?.start??'').trim();
 const prec=item?.datePrecision||(!raw?'unknown':/^\d{4}$/.test(raw)?'year':'exact');
 if(prec==='unknown'||!raw)return 'Рік невідомий';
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
 $('#dates-picked-count').textContent=whole&&ev?`Уся подія · ${photoWord(ev.photos.length)}`:`Вибрано: ${photoWord(datesPicked.size)}`;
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
 if(!await askAdmin('dates','Додати ім’я','Додати ім’я',name+' · '+photoWord(photos.length)))return;
 try{
  $('#old-add-name').disabled=true;
  const r=await api('/api/admin/held/name-old',{photos,member});
  toast('Додано імен · '+r.changed);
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
 return `<article class="admin-photo" data-date-event="${esc(ev.id)}" data-photo="${esc(p.id)}"><label class="admin-pick"><input type="checkbox" data-date-pick aria-label="Вибрати це фото"></label><img loading="lazy" decoding="async" src="${esc(p.thumb||p.preview||p.src)}" alt=""><div class="admin-photo-body"><small>${esc(fmtPhotoDate(p))}</small>${datesState.year==='unknown'&&p.people?.length?`<small>${esc(p.people.join(', '))}</small>`:''}</div></article>`;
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
  if(!names.hidden)$('#old-member').innerHTML='<option value="">Виберіть людину</option>'+[...heldLabels()].map(([id,name])=>`<option value="${esc(id)}">${esc(name)}</option>`).join('');
 }
 $('#dates-photos').innerHTML=rows.map(({ev,photos})=>{
  const head=missing?`<div class="dates-group"><strong>${esc(datesGroupTitle(ev))}</strong><button class="text-button" type="button" data-date-group="${esc(ev.id)}">Вибрати всі показані</button></div>`:'';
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
 $('#dates-waiting').innerHTML='<span>Є ще фото на перевірці?</span> <a href="#admin-held">Розібрати імпорт</a>';
 await showDatesMode(missing,page);
 if(version!==navigation)return;
 const owner=datesState;
 const request=heldRequest=typeof AbortController==='function'?new AbortController():null;
 api('/api/admin/held?category=all&limit=24',undefined,request?.signal).then(r=>{
  if(version!==navigation||owner!==datesState||!r.totals)return;
  const labels={prints:'Старі фото',undated:'Інші фото без дати'};
  const links=Object.entries(labels).filter(([id])=>r.totals[id]>0).map(([id,label])=>
   `<a href="#admin-held" data-date-list="${id}">${label} · ${esc(r.totals[id])}</a>`);
  if(links.length)$('#dates-waiting').innerHTML='<strong>Розібрати імпорт</strong>'+links.join('');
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
 if(datesState?.missing&&(!datesState.eventId||!datesPicked.size))throw Error('Виберіть хоча б одне фото без дати.');
 if(!datesState?.eventId)throw Error('Спочатку виберіть подію.');
 const whole=!datesState.missing&&!!$('#dates-whole-event').checked;
 const photos=[...datesPicked];
 if(!whole&&!photos.length)throw Error('Виберіть принаймні одне фото або застосуйте до всієї події.');
 const kind=$('#dates-kind').value||'exact';
 let date='';
 if(kind==='exact'){
  date=String($('#dates-exact').value||'').trim();
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date))throw Error('Виберіть точну дату.');
 }else if(kind==='year'){
  const y=String($('#dates-year-only').value||'').trim();
  if(!/^\d{4}$/.test(y)||Number(y)<1800||Number(y)>2100)throw Error('Введіть чотиризначний рік.');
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
  $('#dates-preview-title').textContent=`Попередній перегляд: ${photoWord(r.count)} → ${dest}`;
  $('#dates-preview-detail').textContent=r.extra?`Включає ${photoWord(r.extra)} з тієї самої серії, щоб повні стоси переносилися разом. Оригінальні файли не змінюються.`:'Оригінальні файли не змінюються. Цю зміну можна скасувати.';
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
  toast(`Дату оновлено для ${photoWord(r.count)}`);
  await loadDates(datesState.missing,datesState.page);
  return true;
 }catch(err){
  if(err.status===409){clearDatesPreview();$('#dates-error').textContent='Ця подія змінилася під час перегляду. Натисніть «Переглянути зміну дати» ще раз.'}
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
  toast('Зміну дати скасовано.');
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
    $('#dates-error').textContent='Вибирайте фото з однієї події за раз. Щоб перейти до іншої події, зніміть вибір.';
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
