/* Sort imports: photos the album added by itself, because it was sure of somebody in the family on them. The list is open to look
   through, and each photo has a way back. ?own=ben#admin-held opens it for one person, ?own=-#admin-held for all. The
   overview says once whom the album has learned (the first time, nothing moves before that is read), and Automatic naming how far each person is. Loaded before admin.js, whose $,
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
 async function news(version){
  let answer=null;
  try{answer=await api(url+'added',undefined,tabSignal())}catch{/* No uploads, a lock after a restore or no connection: nothing to tell. */}
  if(version!==navigation)return;
  const b=newsBox(),who=answer?.news||[];
  b.hidden=!who.length;b.onclick=ev=>{const button=ev.target.closest('[data-own-seen]');if(button)return seen(button)};
  b.innerHTML=!who.length?'':`<p><strong>${'The album has learned these people from the names in your photo library'} · ${who.map(id=>esc(Locale.member(id))).join(', ')}</strong></p>
   <p>${answer.started?'A waiting photo now goes into the album by itself when the album is sure of one of these people on it, also when somebody it does not know is beside them. You can send each one back.':'After you press “Got it”, waiting photos go into the album by themselves when the album is sure of one of these people on them, also when somebody it does not know is beside them. You can send each one back. Until then nothing moves.'}</p>
   ${answer.total?`<div class="task-links"><a href="?own=-#admin-held">${'Photos the album added by itself'} · ${Number(answer.total)}</a></div>`:''}<div class="training-card-actions"><button type="button" class="text-button" data-own-seen="${esc(who.join(' '))}">Got it</button></div>`;
 }
 async function seen(button){
  button.disabled=true;
  try{await api(url+'seen',{members:button.dataset.ownSeen.split(' ')});newsBox().hidden=true;newsBox().replaceChildren()}
  catch(err){button.disabled=false;toast(err.message)}
 }
 /* How far the test on the names of the photo library is. The numbers are those of recognition/library_exam.py. */
 function exam(p){
  const e=p.library?.exam,state=p.library?.state,known=state==='passed'&&p.library.allowed;
  if(!e||!e.checked&&!known||['paused','off'].includes(state))return '';
  const born=p.birthday===false?`<p>${'No birthday is saved for this person, so the album only compares photos taken within one year of each other.'}</p><div class="task-links"><a href="#admin-members">${'Add the birthday in Family'}</a></div>`:'';
  if(known)return born;
  if(e.enough)return `<p>${'The album tested itself on the names in your photo library and made too many mistakes with this person. Some of those names may be wrong. New photos keep waiting for you.'}</p>${born}`;
  return `<p>${'The album is still learning this person from the names in your photo library. That needs photos from many different events, so more photos help.'}</p>
   <ul class="muted">
   <li>${'Events in which the album recognised this person'} · ${Number(e.checked)} (${'about 150 needed'})</li>
   <li>${'Events with other people to compare'} · ${Number(e.others)} (${'about 600 needed'})</li>
   <li>${'Other people with at least 20 such events'} · ${Number(e.otherPeople)} (${'3 needed'})</li></ul>${born}`;
 }
 return {
  load:read,told,news,exam,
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
