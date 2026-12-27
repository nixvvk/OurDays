/* Sort imports: photos and videos the album added by itself, because it was sure of somebody in the family on them. The list is open to look
   through, and each photo has a way back. ?own=ben#admin-held opens it for one person, ?own=-#admin-held for all. The
   overview says once whom the album has learned (the first time, nothing moves before that is read), Automatic naming how far each person is, and
   both ask about names of the photo library that look like a mistake. Loaded before admin.js, whose $,
   api, esc, toast, heldRun, load and resultPhotoLabel it uses once the page runs. For "Videos to check" (admin-videos.js) it says how
   far the album is with the videos (`films`) and asks once for each import whether somebody has to stay out of them. */
const OwnAdds=(()=>{
 'use strict';
 const url='/api/admin/people/auto-name/';
 let list=null,open=false,member='',asked=null,offset=0,run=0;
 const box=()=>$('#held-own');
 const link=(id,n)=>`<a href="?own=${encodeURIComponent(id)}#admin-held">${'Photos the album added because of this name'} · ${Number(n)}</a>`;
 function card(p){
  const label=esc(resultPhotoLabel(p)),film=p.media==='video';
  return `<article data-own-photo="${esc(p.photo)}"${film?' data-own-film':''}>${film?`<video class="result-photo" controls playsinline preload="none" poster="${esc(p.thumb)}" src="${esc(p.play)}" aria-label="${'Video'}, ${label}"></video>`:`<button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(p.thumb)}" data-full="${esc(p.full)}" loading="lazy" alt="${label}"></button>`}
   <small>${label}</small>${p.eventTitle?`<small>${esc(Locale.content(p.eventTitle))}</small>`:''}<small>${p.names.map(id=>esc(Locale.member(id))).join(', ')||'No name left'}</small>
   ${p.canReturn?'<button type="button" class="text-button" data-own-back>Back to Sort imports</button>':film?'<small>Somebody has worked on this video since. It stays in the album.</small>':'<small>Somebody has worked on this photo since. It stays in the album.</small>'}</article>`;
 }
 function draw(){
  const b=box();
  b.hidden=!list||!list.total&&!member;
  if(b.hidden){b.replaceChildren();return}
  const end=list.offset+list.photos.length,who=member?` · ${esc(Locale.member(member))}`:'';
  const pager=list.total>list.limit?`<div class="result-links"><button type="button" class="text-button" data-own-page="${list.offset-list.limit}" ${list.offset?'':'disabled'}>Previous page</button><span>${list.offset+1}–${end} / ${list.total}</span><button type="button" class="text-button" data-own-page="${end}" ${end<list.total?'':'disabled'}>Next page</button></div>`:'';
  b.innerHTML=`<div class="held-group"><p><strong>Photos and videos the album added by itself${who} · ${list.total}</strong><small>The album was sure of somebody in the family on each of them. Other people can be on them too. If one does not belong in the album, send it back.</small></p>
   <div class="task-links">${member?'<button type="button" class="text-button" data-own-all>Show all people</button>':''}<button type="button" class="text-button" data-own-open aria-expanded="${open}">${open?'Close the list':'Show them'}</button></div></div>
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
 const toldFilm=r=>r?.sentBack?'The video waits in “Videos to check” again.':r?.stayed?'Somebody has worked on this video, so it stays in the album.':'';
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
   <p>${answer.started?'A waiting photo or video now goes into the album by itself when the album is sure of one of these people on it, also when somebody it does not know is beside them. You can send each one back.':'After you press “Got it”, waiting photos and videos go into the album by themselves when the album is sure of one of these people on them, also when somebody it does not know is beside them. You can send each one back. Until then nothing moves.'}</p>
   ${answer.total?`<div class="task-links"><a href="?own=-#admin-held">${'Photos and videos the album added by itself'} · ${Number(answer.total)}</a></div>`:''}<div class="training-card-actions"><button type="button" class="text-button" data-own-seen="${esc(who.join(' '))}">Got it</button></div>`);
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
 /* Why somebody still waits: the family is tested together (recognition/shared_exam.py). */
 function reason(e,member){
  const count=(n,needed)=>` ${Number(n)} / ${Number(needed)}.`;
  if(e.why==='few')return 'The album still needs more photos of this person, from different events. Events in which it recognised them so far:'+count(e.checked,e.own);
  if(e.why==='confused')return e.mixed?.length?'The album still mixes up these people, so it keeps asking you about them:'+` ${[member,...e.mixed].map(id=>esc(Locale.member(id))).join(', ')}.`
   :'The album still mixes up this person with somebody else, so it keeps asking you.';
  if(e.why==='alone')return 'The album needs photos of at least two more people in the family. Only then can it see whether it mixes people up.';
  return 'The album already knows this person quite well. It needs more photos of the whole family before it adds photos by itself. Events in which it recognised somebody so far:'+count(e.family,e.familyNeeds);
 }
 /* A child whom the album does not name by itself, because it hardly knows somebody who may look the same (shared_exam.unsettled).
    The names stay in the form in which they were written. Also shown under Family. */
 const unknown=(member,e)=>(e?.unknown||[]).map(other=>`<p>${'The album still asks about'} ${esc(Locale.member(member))}${', because it does not know'} ${esc(Locale.member(other))}${' well enough yet.'} ${'It needs clear photos with that name in your photo library from 10 events.'}${e.unknownAge?.includes(other)?` ${'If this other person is grown-up, say so under “Who is grown-up?” in Family.'}`:''}</p>`).join('');
 /* Two faces of one photo both look like this person, in several events (shared_exam.twice). */
 const twice=(member,e)=>e?.twice?`<p>${'The album still asks about'} ${esc(Locale.member(member))}${', because it found this person twice on one photo at several events. Somebody else may look very much like them.'} ${'If somebody like that is missing in Family, add them there, and give them their name in your photo library.'}</p>`:'';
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
 /* How far the test on the names of the photo library is. An index from before this exam has no reason yet. */
 function exam(p){
  const e=p.library?.exam,state=p.library?.state,known=state==='passed'&&p.library.allowed;
  if(!e?.why||!e.checked&&!known||['paused','off'].includes(state))return '';
  const born=p.birthday===false?`<p>${'No birthday is saved for this person, so the album only compares photos taken within one year of each other.'}</p><div class="task-links"><a href="#admin-members">${'Add the birthday in Family'}</a></div>`:'';
  const others=unknown(p.member,e)+twice(p.member,e);
  if(known)return others+born;
  return `<p>${reason(e,p.member)}</p>${others}${born}`;
 }
 /* Why videos wait, in the order in which a person can do something about it. The words are those of hosting/video_own.py. */
 const waits=[['named','Has a name, and one click adds it'],['date','No date that is sure'],['seen','Waits until you press “Got it” in the overview'],['nobody','Nobody is surely recognised'],
  ['exam','The album is still learning the person in it'],['two','Two family members are not surely recognised'],['twice','The same person seems to be in two places at once'],['birth','Somebody seems to be in it before their birth'],
  ['back','Somebody sent it back'],['private','May be private'],['small','Too small for the private check, or it could not be checked'],['document','May show a document or a screen'],['hidden','Looks the same as a hidden video'],
  ['empty','No face found'],['failed','The album could not look for faces'],['forgotten','Its faces were deleted when a person was forgotten']];
 function question(ask){
  const from=[senderLabel(ask.sender),fmt(ask.since.slice(0,10))+(ask.until.slice(0,10)===ask.since.slice(0,10)?'':' – '+fmt(ask.until.slice(0,10)))].filter(Boolean).map(esc).join(' · ');
  return ask.answered?`<div class="held-group"><p><strong>${'Videos that wait because you said that somebody must stay out'} · ${Number(ask.videos)}</strong><small>${from}</small></p>
   <button type="button" class="text-button" data-keep-out="nobody" data-imports="${esc(ask.batches.join(' '))}">Nobody must stay out, add them</button></div>`:
   `<div class="held-group"><p><strong>${'Is there anybody who must stay out of these videos?'}</strong><small>${from}</small>
   <small>${'The album is sure of somebody in your family in this many of them'}: ${Number(ask.videos)}. ${'The app that sent them did not say whom you keep out. Until you answer, they wait.'}</small></p>
   <div class="task-links"><button type="button" class="held-pairs" data-keep-out="nobody" data-imports="${esc(ask.batches.join(' '))}">Nobody, add the ones you are sure about</button> <button type="button" class="text-button" data-keep-out="somebody" data-imports="${esc(ask.batches.join(' '))}">Somebody must stay out, let them wait</button></div></div>`;
 }
 function films(own){
  if(!own)return '';
  const n=key=>Number(own.waits[key]||0),busy=n('reading')+n('comparing')+n('go'),rows=waits.filter(([key])=>n(key));
  return own.asks.map(question).join('')+(!own.reader?'':(own.comparisonFailed?`<p role="alert">${'The album could not compare video faces after several tries. Videos will wait until the next successful comparison. It will try again automatically.'}</p>`:busy?`<p>${'Videos the album still looks at by itself'}: ${busy}</p>`:'')+
   (n('kept')?`<p>${'Videos that wait because somebody you keep out may be in them'}: ${n('kept')}. ${'The album cannot see very small or turned faces, so watch each video before you add it.'}</p>`:'')+
   (rows.length?`<details><summary>Why the other videos wait</summary><ul class="muted">${rows.map(([key,words])=>`<li>${words}: ${n(key)}</li>`).join('')}</ul></details>`:''));
 }
 const answered=data=>heldRun(async()=>{
  try{await api('/api/admin/videos/keep-out',{imports:data.imports.split(' '),answer:data.keepOut});toast(data.keepOut==='nobody'?'The album adds the videos it is sure about in a moment.':'These videos wait for you.')}
  finally{await load()}
 });
 return {
  load:read,told,news,exam,films,answered,doubts,answer,unknown,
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
    const item=back.closest('[data-own-photo]').dataset,r=await api(url+'back',{photo:item.ownPhoto});
    toast(item.ownFilm===undefined?told(r).trim():toldFilm(r));await load();
   });
  }
 };
})();
