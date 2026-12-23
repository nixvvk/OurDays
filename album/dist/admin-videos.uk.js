// Sort imports: the videos that wait for an administrator. One that the check of its pictures holds shows why and at which
// times, plays from just before such a time, and is allowed or set aside. Those that only have no names can be added together.
// Those whose import asked for two family members are only counted, until somebody asks to see them (`two`).
// Loaded before admin.js, whose $, api, esc, fmt, senderLabel, toast, askAdmin and heldRun it uses once the page runs.
const HeldVideos=(()=>{
 const FIRST=6,LEAD=2;
 let list=null,offset=0,asked=0,two=false,together=[];      // the steps of the last "Add all", so that one Undo takes all of them back
 const box=()=>$('#held-videos');
 const clock=at=>{const s=Math.floor(at),two=n=>String(n).padStart(2,'0');return (s>=3600?Math.floor(s/3600)+':'+two(Math.floor(s/60)%60):Math.floor(s/60))+':'+two(s%60)};
 const reasons={private:'Може бути приватним',document:'Схоже на документ',screenshot:'Схоже на знімок екрана',unavailable:'Не вдалося перевірити'};
 const tiny=item=>item.why.includes('small');
 const why=item=>item.why.map(key=>reasons[key]||key).join(', ');
 function moments(video){
  // The check looks every two seconds, in a long video at 300 times (hosting/video_frames.py). Neighbours with the same
  // reason are one line, which opens at its first picture.
  const spans=[],step=Math.max(2,video.seconds/300)+.05;
  video.found.forEach((item,n)=>{
   if(tiny(item))return;                 // the whole video, so the card says it
   const last=spans.at(-1),reason=why(item);
   if(last&&last.reason===reason&&item.at-last.to<=step)last.to=item.at;
   else spans.push({n,at:item.at,to:item.at,reason});
  });
  const rows=spans.map((s,i)=>`<li${i<FIRST?'':' hidden'}><button type="button" class="text-button" data-video-frame="${s.n}">${clock(s.at)}${s.to>s.at?`–${clock(s.to)}`:''} · ${s.reason}</button></li>`);
  return rows.length?`<small>Моменти, які варто переглянути. Відкрийте будь-який, щоб побачити кадр і почати відтворення трохи раніше.</small><ul class="held-moments">${rows.join('')}</ul>${
   rows.length>FIRST?`<button type="button" class="text-button" data-video-more>Показати всі моменти (${rows.length})</button>`:''}<img data-video-picture hidden alt="Кадр у цей момент">`:'';
 }
 function card(video){
  return `<article class="admin-photo held-video" data-video="${esc(video.id)}">
   <video controls playsinline preload="none" poster="${esc(video.preview)}" src="${esc(video.play)}"></video>
   <div class="admin-photo-body"><small>${esc(fmt(video.date))||'Без дати зйомки'} · ${clock(video.seconds)}</small>
   <small class="held-sender">${esc(senderLabel(video.sender))}</small>
   ${video.likeHidden?'<strong class="paper-alert">Виглядає так само, як приховане відео</strong>':''}${video.document?'<strong class="paper-alert">Може показувати документ або екран</strong>':''}${video.found.some(tiny)?'<strong class="paper-alert">Зображення дуже мале, тому перевірка на приватність менш надійна. Перегляньте відео повністю.</strong>':''}${video.private&&!(video.found.some(tiny)&&!video.found.some(item=>/private|unavailable/.test(item.why)))?'<strong class="paper-alert">Може бути приватним</strong>':''}${video.few?'<strong>Чекає на двох членів родини. Якщо дозволити, це правило не перевіряється.</strong>':video.unnamed?'<strong>На цьому відео ще нікого не названо</strong>':''}
   ${moments(video)}
   ${video.date?'':`${video.guess?'<strong class="paper-alert">Цей день — лише припущення. Перевірте його.</strong>':''}<label>День, коли його знято<input type="date" data-video-date value="${esc(String(video.guess||'').slice(0,10))}"></label>`}
   ${video.private?'<label class="held-video-check"><input type="checkbox" data-video-checked><span>Відео переглянуто. Родина може бачити його повністю.</span></label>':''}
   <button type="button" class="admin-restore" data-video-allow>Дозволити це відео</button><button type="button" class="admin-delete" data-video-dismiss>Відкласти</button></div></article>`;
 }
 function draw(){
  const node=box(),{total,page,videos,last,few=0}=list,unnamed=videos.filter(video=>video.unnamed&&!video.few).length,pairs=videos.filter(video=>video.unnamed&&video.few).length,all=total+(two?few:0);
  node.hidden=!total&&!last&&!few;
  if(node.hidden)return node.replaceChildren();
  $('#admin-held').hidden=false;           // renderHeld hides it when no photo waits
  const pages=all>page?`<p class="held-pages"><button type="button" class="text-button" data-video-page="${offset-page}" ${offset?'':'disabled'}>Попередні відео</button> ${offset+1}–${offset+videos.length} з ${all} <button type="button" class="text-button" data-video-page="${offset+page}" ${offset+page<all?'':'disabled'}>Наступні відео</button></p>`:'';
  node.innerHTML=`<h3>Відео для перевірки (${total})</h3><p class="muted">Альбом перевіряє кадри кожного відео, але не звук. Перегляньте відео, перш ніж дозволити його. Файли відкладеного відео буде видалено через 30 днів. До того крок можна скасувати.</p>${
   last?`<p><small>${last.allowed?'Останній крок: дозволено.':'Останній крок: відкладено.'}</small> <button type="button" class="text-button" data-video-undo="${esc(last.step)}">${steps(last.step).length>1?`Скасувати всі (${together.length})`:'Скасувати'}</button></p>`:''}${
   unnamed?`<p>На деяких відео ще нікого не названо. Перевірка їхніх кадрів нічого не знайшла. Їх можна додати без імен або спершу назвати людей у розділі <a href="?people=1">Обличчя у відео</a>.</p><p><button type="button" class="primary" data-video-all>Додати відео без імен (${unnamed})</button></p>`:''}${
   few?`<p>Відео, які чекають, доки на них назвуть двох членів родини: ${few}. Так вибрано під час їхнього імпорту. ${two?'Вони йдуть після всіх інших. Їх можна додати, але тоді альбом не перевіряє для них правило двох.':'Назвіть їх у розділі «Люди й тварини», «Обличчя у відео».'}</p><p>${pairs?`<button type="button" class="held-pairs" data-video-pairs>Додати ті на цій сторінці, що чекають на двох (${pairs})</button> `:''}<button type="button" class="text-button" data-video-two>${two?'Не показувати їх':'Показати їх'}</button></p>`:''}
   <div class="admin-grid held-video-grid">${videos.map(card).join('')}</div>${pages}`;
 }
 const steps=last=>together.at(-1)===last?together:[last];
 async function load(){
  const turn=++asked;
  let answer;
  try{answer=await api('/api/admin/videos/held?offset='+offset+(two?'&few=1':''))}catch(err){if(err.status===404)return;throw err}
  if(turn!==asked)return;
  list=answer;offset=answer.offset;if(!answer.few)two=false;draw();
  box().onclick=click;
 }
 async function open(article,video,n){
  const item=video.found[n],image=article.querySelector('[data-video-picture]'),player=article.querySelector('video');
  image.onload=()=>{image.hidden=false};
  image.onerror=()=>{image.hidden=true;toast('Зараз цей кадр не можна показати. Відтворіть відео.')};
  image.src=`/api/admin/videos/${video.id}/frame?at=${item.at}`;
  const start=Math.max(0,item.at-LEAD);
  // Before the first bytes are here a player forgets the time it was given.
  if(player.readyState)player.currentTime=start;
  else{player.onloadedmetadata=()=>{player.onloadedmetadata=null;player.currentTime=start};player.preload='metadata';player.load()}
 }
 async function decide(article,video,action){
  const checked=article.querySelector('[data-video-checked]')?.checked===true,date=article.querySelector('[data-video-date]')?.value||'';
  if(action==='allow'){
   if(video.private&&!checked)return toast('Спершу перегляньте відео й поставте позначку.');
   if(!video.date&&!date)return toast('Вкажіть день, коли знято це відео.');
  }
  await heldRun(async()=>{
   await api('/api/admin/videos/decide',{video:video.id,action,...(action==='allow'?{privacyChecked:checked,...(date?{date}:{})}:{})});
   toast(action==='allow'?'Дозволено. Альбом додасть відео разом з його імпортом.':'Відкладено. До альбому не потрапить, а його файли буде видалено через 30 днів.');
   await load();
  });
 }
 async function click(ev){
  const button=ev.target.closest('button');
  if(!button)return;
  const data=button.dataset;
  if(data.videoUndo)return heldRun(async()=>{
   const back=[...steps(data.videoUndo)];
   try{for(const batch of back.reverse()){await api('/api/admin/held/undo',{batch});together=together.filter(step=>step!==batch)}toast(back.length>1?'Кроки скасовано. Відео знову чекають.':'Крок скасовано. Відео знову чекає.')}
   finally{await load()}
  });
  // The first page with them: they come after all others.
  if(data.videoTwo!==undefined)return heldRun(async()=>{two=!two;offset=two?Math.floor(list.total/list.page)*list.page:0;await load()});
  const pairs=data.videoPairs!==undefined;
  if(pairs||data.videoAll!==undefined)return heldRun(async()=>{
   together=[];
   // One after another: each is a decision of its own, and one that fails leaves the rest waiting.
   try{for(const {id} of list.videos.filter(video=>video.unnamed&&Boolean(video.few)===pairs))together.push((await api('/api/admin/videos/decide',{video:id,action:'allow'})).batch);toast('Додано. Відео з’являться у своїх подіях за мить.')}
   finally{await load()}
  });
  if(data.videoPage!==undefined)return heldRun(async()=>{offset=Number(data.videoPage);await load();box().scrollIntoView({block:'start'})});
  const article=button.closest('[data-video]'),video=list.videos.find(v=>v.id===article?.dataset.video);
  if(!video)return;
  if(data.videoFrame!==undefined)return open(article,video,Number(data.videoFrame));
  if(data.videoMore!==undefined){for(const row of article.querySelectorAll('.held-moments li'))row.hidden=false;button.hidden=true;return}
  if(data.videoAllow!==undefined)return decide(article,video,'allow');
  if(data.videoDismiss!==undefined)return decide(article,video,'dismiss');
 }
 return {load};
})();
// A video among the results of a person, with its label already escaped. It plays there and loads nothing before that.
function videoResult(p,label){
 return `<video class="result-photo" controls playsinline preload="none" poster="${esc(p.thumb)}" src="${esc(p.play)}" aria-label="${'Відео'}, ${AlbumVideo.spoken(p.seconds)}, ${label}"></video><small>${'Відео'} ${AlbumVideo.clock(p.seconds)} · ${label}</small>${p.fixIn==='videos'?`<small>${'Виправте це ім’я в розділі «Навчити» → «Обличчя у відео».'}</small>`:''}`;
}
// Hidden photos: one hidden photo or video, how many there are, and how the album asks before it returns or deletes a video.
const hiddenWords=events=>{const all=events.flatMap(e=>e.photos),videos=all.filter(p=>p.play).length;return AdminCounts.words(all.length-videos,videos)};
function hiddenCard(e,p){
 return `<article class="admin-photo${p.play?' held-video':''}${picked.has(p.id)?' picked':''}" data-photo="${esc(p.id)}" data-event="${esc(e.id)}"><label class="admin-pick"><input type="checkbox" data-pick ${picked.has(p.id)?'checked':''} aria-label="${p.play?'Вибрати це відео,':'Вибрати фото,'} ${esc(fmt(p.date))}"></label>
  ${p.play?`<video controls playsinline preload="none" poster="${esc(p.preview)}" src="${esc(p.play)}" aria-label="Приховане відео, ${esc(fmt(p.date))}"></video>`:`<img loading="lazy" decoding="async" src="${esc(p.thumb)}" alt="Приховане фото, ${esc(fmt(p.date))}">`}
  <div class="admin-photo-body"><small>${esc(fmt(p.date))} · ${p.play?'Відео'+' '+AlbumVideo.clock(p.seconds):p.kind==='upload'?'завантажено':'архів'}</small>${reasonLine(p)}
  <button type="button" class="admin-restore" data-act="restore">Повернути</button><button type="button" class="admin-delete" data-act="delete">${p.kind==='upload'?'Видалити назавжди':'Приховати назавжди'}</button></div></article>`;
}
const HiddenVideo={
 done:act=>act==='restore'?'Відео повернуто до альбому':'Відео видалено назавжди',
 back:'Повернути відео до альбому?',
 gone:{title:'Видалити відео назавжди?',
  text:'Відео та його копію для перегляду буде видалено з домашнього сервера. Скасувати це неможливо. Оригінал залишиться лише в того, хто його надіслав. Це відео не можна буде надіслати до альбому знову.'}
};
// The line about videos in "Is everything ready?". Off is a choice, so it has one next step and is no task.
const VideoReady={
 facts:raw=>({...(raw.paleHdr===true?{paleHdr:true}:{}),...(typeof raw.reason==='string'?{reason:raw.reason}:{})}),
 words:point=>({title:'Відео',href:'#admin-backup',action:'Відкрити «Резервна копія»',
  done:point.paleHdr?'Активно. Відео HDR матимуть блідіші кольори, бо цей FFmpeg не вміє їх перетворювати.':'Активно. Перевіряє нові відео й створює копію для перегляду.',
  needs:'Для нових відео немає місця. Звільніть місце на диску альбому.',
  off:`${point.reason?Locale.error(point.reason):'Зараз альбом не приймає відео.'} На фото це не впливає.`,
  offHref:'https://github.com/nixvvk/OurDays/blob/main/docs/guides/videos.md#2-what-you-need',offAction:'Відкрити інструкцію про відео',
  unknown:'Зараз не вдалося перевірити.'})
};
