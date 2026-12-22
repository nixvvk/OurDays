// Sort imports: the videos that the check of their pictures holds. Each one shows why it is held and at which times,
// plays from just before such a time, and is allowed or set aside.
// Loaded before admin.js, whose $, api, esc, fmt, senderLabel, toast, askAdmin and heldRun it uses once the page runs.
const HeldVideos=(()=>{
 const FIRST=6,LEAD=2;
 let list=null,offset=0,asked=0;
 const box=()=>$('#held-videos');
 const clock=at=>{const s=Math.floor(at),two=n=>String(n).padStart(2,'0');return (s>=3600?Math.floor(s/3600)+':'+two(Math.floor(s/60)%60):Math.floor(s/60))+':'+two(s%60)};
 const reasons={private:'May be private',document:'Looks like a document',screenshot:'Looks like a screenshot',unavailable:'Could not be checked'};
 const why=item=>item.why.map(key=>reasons[key]||key).join(', ');
 function moments(video){
  const rows=video.found.map((item,n)=>`<li${n<FIRST?'':' hidden'}><button type="button" class="text-button" data-video-frame="${n}">${clock(item.at)} · ${why(item)}</button></li>`);
  return rows.length?`<small>Times to look at. Open one to see the picture and play from just before it.</small><ul class="held-moments">${rows.join('')}</ul>${
   rows.length>FIRST?`<button type="button" class="text-button" data-video-more>Show all times (${rows.length})</button>`:''}<img data-video-picture hidden alt="The picture at this time">`:'';
 }
 function card(video){
  return `<article class="admin-photo held-video" data-video="${esc(video.id)}">
   <video controls playsinline preload="none" poster="${esc(video.preview)}" src="${esc(video.play)}"></video>
   <div class="admin-photo-body"><small>${esc(fmt(video.date))||'No capture date'} · ${clock(video.seconds)}</small>
   <small class="held-sender">${esc(senderLabel(video.sender))}</small>
   ${video.likeHidden?'<strong class="paper-alert">Looks the same as a hidden video</strong>':''}${video.document?'<strong class="paper-alert">May show a document or a screen</strong>':''}${video.private?'<strong class="paper-alert">May be private</strong>':''}
   ${moments(video)}
   ${video.date?'':'<label>Day when it was made<input type="date" data-video-date></label>'}
   ${video.private?'<label class="held-video-check"><input type="checkbox" data-video-checked><span>I watched the video. The family may see all of it.</span></label>':''}
   <button type="button" class="admin-restore" data-video-allow>Allow this video</button><button type="button" class="admin-delete" data-video-dismiss>Set aside</button></div></article>`;
 }
 function draw(){
  const node=box(),{total,page,videos,last}=list;
  node.hidden=!total&&!last;
  if(node.hidden)return node.replaceChildren();
  $('#admin-held').hidden=false;           // renderHeld hides it when no photo waits
  const pages=total>page?`<p class="held-pages"><button type="button" class="text-button" data-video-page="${offset-page}" ${offset?'':'disabled'}>Previous videos</button> ${offset+1}–${offset+videos.length} of ${total} <button type="button" class="text-button" data-video-page="${offset+page}" ${offset+page<total?'':'disabled'}>More videos</button></p>`:'';
  node.innerHTML=`<h3>Videos to check (${total})</h3><p class="muted">The album checks pictures of each video, not its sound. Watch a video before you allow it. The files of a video that you set aside are deleted after 30 days. Until then you can undo the step.</p>${
   last?`<p><small>${last.allowed?'Last step: allowed.':'Last step: set aside.'}</small> <button type="button" class="text-button" data-video-undo="${esc(last.step)}">Undo</button></p>`:''}
   <div class="admin-grid held-video-grid">${videos.map(card).join('')}</div>${pages}`;
 }
 async function load(){
  const turn=++asked;
  let answer;
  try{answer=await api('/api/admin/videos/held?offset='+offset)}catch(err){if(err.status===404)return;throw err}
  if(turn!==asked)return;
  list=answer;offset=answer.offset;draw();
  box().onclick=click;
 }
 async function open(article,video,n){
  const item=video.found[n],image=article.querySelector('[data-video-picture]'),player=article.querySelector('video');
  image.onload=()=>{image.hidden=false};
  image.onerror=()=>{image.hidden=true;toast('This picture cannot be shown now. Play the video instead.')};
  image.src=`/api/admin/videos/${video.id}/frame?at=${item.at}`;
  const start=Math.max(0,item.at-LEAD);
  // Before the first bytes are here a player forgets the time it was given.
  if(player.readyState)player.currentTime=start;
  else{player.onloadedmetadata=()=>{player.onloadedmetadata=null;player.currentTime=start};player.preload='metadata';player.load()}
 }
 async function decide(article,video,action){
  const checked=article.querySelector('[data-video-checked]')?.checked===true,date=article.querySelector('[data-video-date]')?.value||'';
  if(action==='allow'){
   if(video.private&&!checked)return toast('Watch the video and tick the box first.');
   if(!video.date&&!date)return toast('Enter the day when this video was made.');
  }
  await heldRun(async()=>{
   await api('/api/admin/videos/decide',{video:video.id,action,...(action==='allow'?{privacyChecked:checked,...(date?{date}:{})}:{})});
   toast(action==='allow'?'Allowed. The album adds the video with its import.':'Set aside. It stays out of the album, and its files are deleted after 30 days.');
   await load();
  });
 }
 async function click(ev){
  const button=ev.target.closest('button');
  if(!button)return;
  const data=button.dataset;
  if(data.videoUndo)return heldRun(async()=>{await api('/api/admin/held/undo',{batch:data.videoUndo});toast('Step undone. The video waits again.');await load()});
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
