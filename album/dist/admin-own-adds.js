/* Sort imports: photos the album added by itself, because it was sure of somebody in the family on them. The list is open to look
   through, and each photo has a way back. ?own=ben#admin-held opens it for one person, ?own=-#admin-held for all. The
   overview says once whom the album has learned (the first time, nothing moves before that is read), and Automatic naming how far each person is and
   which names of the photo library look like a mistake. Loaded before admin.js, whose $,
   api, esc, toast, heldRun, load and resultPhotoLabel it uses once the page runs. */
const OwnAdds=(()=>{
 'use strict';
 const url='/api/admin/people/auto-name/';
 let list=null,open=false,member='',asked=null,offset=0,run=0;
 const box=()=>$('#held-own');
 const link=(id,n)=>`<a href="?own=${encodeURIComponent(id)}#admin-held">${'Photos the album added because of this name'} · ${Number(n)}</a>`;
 function card(p){
  const label=esc(resultPhotoLabel(p));
  return `<article data-own-photo="${esc(p.photo)}"><button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(p.thumb)}" data-full="${esc(p.full)}" loading="lazy" alt="${label}"></button>
   <small>${label}</small>${p.eventTitle?`<small>${esc(Locale.content(p.eventTitle))}</small>`:''}<small>${p.names.map(id=>esc(Locale.member(id))).join(', ')||'No name left'}</small>
   ${p.canReturn?'<button type="button" class="text-button" data-own-back>Back to Sort imports</button>':'<small>Somebody has worked on this photo since. It stays in the album.</small>'}</article>`;
 }
 function draw(){
  const b=box();
  b.hidden=!list||!list.total&&!member;
  if(b.hidden){b.replaceChildren();return}
  const end=list.offset+list.photos.length,who=member?` · ${esc(Locale.member(member))}`:'';
  const pager=list.total>list.limit?`<div class="result-links"><button type="button" class="text-button" data-own-page="${list.offset-list.limit}" ${list.offset?'':'disabled'}>Previous page</button><span>${list.offset+1}–${end} / ${list.total}</span><button type="button" class="text-button" data-own-page="${end}" ${end<list.total?'':'disabled'}>Next page</button></div>`:'';
  b.innerHTML=`<div class="held-group"><p><strong>Photos the album added by itself${who} · ${list.total}</strong><small>The album was sure of somebody in the family on each of them. Other people can be on them too. If one does not belong in the album, send it back.</small></p>
   <div class="task-links">${member?'<button type="button" class="text-button" data-own-all>Show all people</button>':''}<button type="button" class="text-button" data-own-open aria-expanded="${open}">${open?'Close the list':'Show the photos'}</button></div></div>
   ${open?(list.photos.length?`<div class="result-photos">${list.photos.map(card).join('')}</div>${pager}`:'<p class="muted">No photos in this list.</p>'):''}`;
 }
 async function read(){
  const wanted=new URLSearchParams(location.search).get('own')||'',mine=++run;
  if(wanted!==asked){asked=wanted;member=wanted==='-'?'':wanted;open=!!wanted;offset=0}
  let answer=null;
  try{answer=await api(`${url}added?member=${encodeURIComponent(member)}&offset=${offset}`)}
  catch(err){
   // An album without uploads has no such list. A name from an old link may be gone.
   if(![400,404,409].includes(err.status))throw err;
   if(member&&err.status===404){member='';open=false;return read()}
  }
  if(mine!==run)return;
  if(answer&&!answer.photos.length&&answer.total&&offset){offset=Math.floor((answer.total-1)/answer.limit)*answer.limit;return read()}
  list=answer;draw();
 }
 /* What happened to the photo after "This isn't Ben", as sentences. */
 const told=r=>(r?.sentBack?' '+'The photo waits in Sort imports again.':'')+(r?.stayed?' '+'Somebody has worked on this photo, so it stays in the album.':'');
 /* The first line after the album has passed its own test on a person. It stays until an administrator has read it. */
 const newsBox=()=>$('#own-news');
 let asking=false;    // the questions about names are open on the overview
 async function news(version,ask=false){
  let answer=null;
  try{answer=await api(url+'added',undefined,tabSignal())}catch{/* No uploads, a lock after a restore or no connection: nothing to tell. */}
  if(version!==navigation)return;
  const b=newsBox(),who=answer?.news||[],unsure=Number(answer?.doubts)||0;
  asking=ask&&unsure>0;b.hidden=!who.length&&!unsure;
  b.onclick=ev=>{
   const button=ev.target.closest('[data-own-seen],[data-own-ask],[data-name-says]');
   if(button)return button.dataset.ownSeen!==undefined?seen(button):button.dataset.ownAsk!==undefined?questions(button):reply(button);
  };
  b.innerHTML=(!unsure?'':heading(unsure)+(asking?note+`<div class="autoname-recent doubtful-names">${(autoNameState?.people||[]).map(cards).join('')}</div>`
   :`<p>${'Your answers help the album learn your family.'}</p><div class="training-card-actions"><button type="button" class="text-button" data-own-ask>Answer the questions</button></div>`))+(!who.length?'':`<p><strong>${'The album has learned these people from the names in your photo library'} · ${who.map(id=>esc(Locale.member(id))).join(', ')}</strong></p>
   <p>${answer.started?'A waiting photo now goes into the album by itself when the album is sure of one of these people on it, also when somebody it does not know is beside them. You can send each one back.':'After you press “Got it”, waiting photos go into the album by themselves when the album is sure of one of these people on them, also when somebody it does not know is beside them. You can send each one back. Until then nothing moves.'}</p>
   ${answer.total?`<div class="task-links"><a href="?own=-#admin-held">${'Photos the album added by itself'} · ${Number(answer.total)}</a></div>`:''}<div class="training-card-actions"><button type="button" class="text-button" data-own-seen="${esc(who.join(' '))}">Got it</button></div>`);
 }
 async function questions(button){
  button.disabled=true;await loadAutoName();
  if(autoNameState?.people?.some(p=>p.doubts?.total))return news(navigation,true);
  button.disabled=false;toast($('#training-error').textContent||'The album changed. Showing the latest list.');
 }
 /* An answer on the overview. The error of the other page is not visible here. */
 async function reply(button){
  await answer(button);
  const error=$('#training-error').textContent;if(error)return toast(error);
  if(asking)await news(navigation,true);
  newsBox().querySelector('[data-name-says]')?.focus();
 }
 async function seen(button){
  button.disabled=true;
  try{await api(url+'seen',{members:button.dataset.ownSeen.split(' ')});await news(navigation,asking)}
  catch(err){button.disabled=false;toast(err.message)}
 }
 /* Why somebody still waits, when the family is tested together (recognition/shared_exam.py). Not used before that exam is. */
 function reason(e,member){
  const count=(n,needed)=>` ${Number(n)} / ${Number(needed)}.`;
  if(e.why==='few')return 'The album still needs more photos of this person, from different events. Events in which it recognised them so far:'+count(e.checked,e.own);
  if(e.why==='confused')return e.mixed?.length?'The album still mixes up these people, so it keeps asking you about them:'+` ${[member,...e.mixed].map(id=>esc(Locale.member(id))).join(', ')}.`
   :'The album still mixes up this person with somebody else, so it keeps asking you.';
  if(e.why==='alone')return 'The album needs photos of at least two more people in the family. Only then can it see whether it mixes people up.';
  return 'The album already knows this person quite well. It needs more photos of the whole family before it adds photos by itself. Events in which it recognised somebody so far:'+count(e.family,e.familyNeeds);
 }
 /* "Is this really Ben?": a name of the photo library that looks like a mistake. The names stay in the form in which they were
    written, because the album cannot inflect them. */
 const heading=n=>`<p><strong>${'Names in your photo library that may be wrong'} · ${Number(n)}</strong></p>`;
 const note=`<p class="muted">${'If you are not sure, leave the question open. After “No” the album no longer learns from this photo. The name in your photo library stays: change it there and import the photo again.'}</p>`;
 const doubts=p=>p.doubts?.photos?.length?`<section>${heading(p.doubts.total)}${note}<div class="autoname-recent doubtful-names">${cards(p)}</div></section>`:'';
 function cards(p){
  const who=esc(Locale.member(p.member));
  return (p.doubts?.photos||[]).map(d=>{
    const label=esc(resultPhotoLabel(d)),say=(answer,text)=>`<button type="button" class="text-button" data-name-says="${answer}" data-face="${esc(d.face)}" data-photo="${esc(d.photo)}" data-member="${esc(p.member)}">${text} ${who}</button>`;
    return `<div class="autoname-face doubtful-name"><button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(d.crop)}" data-full="/api/admin/media/${esc(d.photo)}/full" alt="${'Face for review'}"></button>
     <div><strong>${'Is this really'} ${who}?</strong><p>${'Your photo library says:'} ${who}. ${'To the album it looks like:'} ${esc(Locale.member(d.looksLike))}.</p><small>${label}${d.eventTitle?` · ${esc(Locale.content(d.eventTitle))}`:''}</small>
     <div class="training-card-actions">${say('yes','Yes, this is')}${say('no','No, this isn’t')}</div></div></div>`}).join('');
 }
 async function answer(button){
  const {nameSays:says,face,photo,member}=button.dataset;
  if(button.disabled)return;
  for(const b of button.parentElement.children)b.disabled=true;
  try{
   await autoNameWrite(`name-label:${member}:${face}`,url+'label',{member,face,photo,answer:says,revision:autoNameState?.revision??''},async()=>{
    toast(says==='yes'?'Thank you. The name stays, and the album keeps learning from this photo.':'The album no longer learns from this photo.');
    await loadAutoName();
   });
  }finally{for(const b of button.parentElement?.children||[])b.disabled=false}
 }
 /* How far the test on the names of the photo library is. The numbers are those of recognition/library_exam.py. */
 function exam(p){
  const e=p.library?.exam,state=p.library?.state,known=state==='passed'&&p.library.allowed;
  if(!e||!e.checked&&!known||['paused','off'].includes(state))return '';
  const born=p.birthday===false?`<p>${'No birthday is saved for this person, so the album only compares photos taken within one year of each other.'}</p><div class="task-links"><a href="#admin-members">${'Add the birthday in Family'}</a></div>`:'';
  if(known)return born;
  if(e.why)return `<p>${reason(e,p.member)}</p>${born}`;
  if(e.enough)return `<p>${'The album tested itself on the names in your photo library and made too many mistakes with this person. Some of those names may be wrong. New photos keep waiting for you.'}</p>${born}`;
  return `<p>${'The album is still learning this person from the names in your photo library. That needs photos from many different events, so more photos help.'}</p>
   <ul class="muted">
   <li>${'Events in which the album recognised this person'} · ${Number(e.checked)} (${'about 150 needed'})</li>
   <li>${'Events with other people to compare'} · ${Number(e.others)} (${'about 600 needed'})</li>
   <li>${'Other people with at least 20 such events'} · ${Number(e.otherPeople)} (${'3 needed'})</li></ul>${born}`;
 }
 return {
  load:read,told,news,exam,doubts,answer,
  after:(text,r)=>told(r)?text.replace(/\.?$/,'.')+told(r):text,
  others:(r,id)=>r?.others?' '+link(id,r.others):'',
  button:p=>p.added?`<div class="task-links">${link(p.member,p.added)}</div>`:'',
  clear(){run++;const n=newsBox();if(n){n.hidden=true;n.replaceChildren()}list=null;open=false;member='';asked=null;offset=0;box()?.replaceChildren()},
  async click(ev){
   if(ev.target.closest('[data-own-open]')){open=!open;return draw()}
   if(ev.target.closest('[data-own-all]')){member='';offset=0;return heldRun(read)}
   const page=ev.target.closest('[data-own-page]'),back=ev.target.closest('[data-own-back]');
   if(page){offset=Math.max(0,Number(page.dataset.ownPage));return heldRun(read)}
   if(back)return heldRun(async()=>{
    const r=await api(url+'back',{photo:back.closest('[data-own-photo]').dataset.ownPhoto});
    toast(told(r).trim());await load();
   });
  }
 };
})();
