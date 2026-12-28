'use strict';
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

