'use strict';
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
