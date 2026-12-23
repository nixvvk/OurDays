// Sort imports: the videos that wait for an administrator. One that the check of its pictures holds shows why and at which
// times, plays from just before such a time, and is allowed or set aside. Those that only have no names can be added together.
// Those whose import asked for two family members are only counted, until somebody asks to see them (`two`).
// Loaded before admin.js, whose $, api, esc, fmt, senderLabel, toast, askAdmin and heldRun it uses once the page runs.
const HeldVideos=(()=>{
 const FIRST=6,LEAD=2;
 let list=null,offset=0,asked=0,two=false,together=[];      // the steps of the last "Add all", so that one Undo takes all of them back
 const box=()=>$('#held-videos');
 const clock=at=>{const s=Math.floor(at),two=n=>String(n).padStart(2,'0');return (s>=3600?Math.floor(s/3600)+':'+two(Math.floor(s/60)%60):Math.floor(s/60))+':'+two(s%60)};
 const reasons={private:'May be private',document:'Looks like a document',screenshot:'Looks like a screenshot',unavailable:'Could not be checked'};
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
  return rows.length?`<small>Times to look at. Open one to see the picture and play from just before it.</small><ul class="held-moments">${rows.join('')}</ul>${
   rows.length>FIRST?`<button type="button" class="text-button" data-video-more>Show all times (${rows.length})</button>`:''}<img data-video-picture hidden alt="The picture at this time">`:'';
 }
 function card(video){
  return `<article class="admin-photo held-video" data-video="${esc(video.id)}">
   <video controls playsinline preload="none" poster="${esc(video.preview)}" src="${esc(video.play)}"></video>
   <div class="admin-photo-body"><small>${esc(fmt(video.date))||'No capture date'} · ${clock(video.seconds)}</small>
   <small class="held-sender">${esc(senderLabel(video.sender))}</small>
   ${video.likeHidden?'<strong class="paper-alert">Looks the same as a hidden video</strong>':''}${video.document?'<strong class="paper-alert">May show a document or a screen</strong>':''}${video.found.some(tiny)?'<strong class="paper-alert">The picture is very small, so the private check is less sure. Please watch the whole video.</strong>':''}${video.private&&!(video.found.some(tiny)&&!video.found.some(item=>/private|unavailable/.test(item.why)))?'<strong class="paper-alert">May be private</strong>':''}${video.few?'<strong>Waits for two names. If you allow it, this rule is not checked.</strong>':video.unnamed?'<strong>Nobody is named in this video yet</strong>':''}
   ${moments(video)}
   ${video.date?'':`${video.guess?'<strong class="paper-alert">This day is a guess. Please check it.</strong>':''}<label>Day when it was made<input type="date" data-video-date value="${esc(String(video.guess||'').slice(0,10))}"></label>`}
   ${video.private?'<label class="held-video-check"><input type="checkbox" data-video-checked><span>I watched the video. The family may see all of it.</span></label>':''}
   <button type="button" class="admin-restore" data-video-allow>Allow this video</button><button type="button" class="admin-delete" data-video-dismiss>Set aside</button></div></article>`;
 }
 function draw(){
  const node=box(),{total,page,videos,last,few=0}=list,unnamed=videos.filter(video=>video.unnamed&&!video.few).length,pairs=videos.filter(video=>video.unnamed&&video.few).length,all=total+(two?few:0);
  node.hidden=!total&&!last&&!few;
  if(node.hidden)return node.replaceChildren();
  $('#admin-held').hidden=false;           // renderHeld hides it when no photo waits
  const pages=all>page?`<p class="held-pages"><button type="button" class="text-button" data-video-page="${offset-page}" ${offset?'':'disabled'}>Previous videos</button> ${offset+1}–${offset+videos.length} of ${all} <button type="button" class="text-button" data-video-page="${offset+page}" ${offset+page<all?'':'disabled'}>More videos</button></p>`:'';
  node.innerHTML=`<h3>Videos to check (${total})</h3><p class="muted">The album checks pictures of each video, not its sound. Watch a video before you allow it. The files of a video that you set aside are deleted after 30 days. Until then you can undo the step.</p>${
   last?`<p><small>${last.allowed?'Last step: allowed.':'Last step: set aside.'}</small> <button type="button" class="text-button" data-video-undo="${esc(last.step)}">${steps(last.step).length>1?`Undo all (${together.length})`:'Undo'}</button></p>`:''}${
   unnamed?`<p>In some videos nobody is named yet. The checks of their pictures found nothing. You can add them without names, or name people first in <a href="?people=1">Faces in videos</a>.</p><p><button type="button" class="primary" data-video-all>Add videos without names (${unnamed})</button></p>`:''}${
   few?`<p>Videos that wait until two family members are named in them: ${few}. Their import asked for this. ${two?'They come after all others. You can add them, but then the album does not check the rule of two for them.':'Name them in People & pets, under “Faces in videos”.'}</p><p>${pairs?`<button type="button" class="held-pairs" data-video-pairs>Add those on this page that wait for two names (${pairs})</button> `:''}<button type="button" class="text-button" data-video-two>${two?'Do not show them':'Show them'}</button></p>`:''}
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
  if(data.videoUndo)return heldRun(async()=>{
   const back=[...steps(data.videoUndo)];
   try{for(const batch of back.reverse()){await api('/api/admin/held/undo',{batch});together=together.filter(step=>step!==batch)}toast(back.length>1?'Steps undone. The videos wait again.':'Step undone. The video waits again.')}
   finally{await load()}
  });
  // The first page with them: they come after all others.
  if(data.videoTwo!==undefined)return heldRun(async()=>{two=!two;offset=two?Math.floor(list.total/list.page)*list.page:0;await load()});
  const pairs=data.videoPairs!==undefined;
  if(pairs||data.videoAll!==undefined)return heldRun(async()=>{
   together=[];
   // One after another: each is a decision of its own, and one that fails leaves the rest waiting.
   try{for(const {id} of list.videos.filter(video=>video.unnamed&&Boolean(video.few)===pairs))together.push((await api('/api/admin/videos/decide',{video:id,action:'allow'})).batch);toast('Added. The videos appear in their events in a moment.')}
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
 return `<video class="result-photo" controls playsinline preload="none" poster="${esc(p.thumb)}" src="${esc(p.play)}" aria-label="${'Video'}, ${AlbumVideo.spoken(p.seconds)}, ${label}"></video><small>${'Video'} ${AlbumVideo.clock(p.seconds)} · ${label}</small>${p.fixIn==='videos'?`<small>${'Correct this name under Teach → Faces in videos.'}</small>`:''}`;
}
// Hidden photos: one hidden photo or video, how many there are, and how the album asks before it returns or deletes a video.
const hiddenWords=events=>{const all=events.flatMap(e=>e.photos),videos=all.filter(p=>p.play).length;return AdminCounts.words(all.length-videos,videos)};
function hiddenCard(e,p){
 return `<article class="admin-photo${p.play?' held-video':''}${picked.has(p.id)?' picked':''}" data-photo="${esc(p.id)}" data-event="${esc(e.id)}"><label class="admin-pick"><input type="checkbox" data-pick ${picked.has(p.id)?'checked':''} aria-label="${p.play?'Select this video,':'Select this photo,'} ${esc(fmt(p.date))}"></label>
  ${p.play?`<video controls playsinline preload="none" poster="${esc(p.preview)}" src="${esc(p.play)}" aria-label="Hidden video, ${esc(fmt(p.date))}"></video>`:`<img loading="lazy" decoding="async" src="${esc(p.thumb)}" alt="Hidden photo, ${esc(fmt(p.date))}">`}
  <div class="admin-photo-body"><small>${esc(fmt(p.date))} · ${p.play?'Video'+' '+AlbumVideo.clock(p.seconds):p.kind==='upload'?'Uploaded photo':'Archive photo'}</small>${reasonLine(p)}
  <button type="button" class="admin-restore" data-act="restore">Return to album</button><button type="button" class="admin-delete" data-act="delete">${p.kind==='upload'?'Delete for good':'Hide for good'}</button></div></article>`;
}
const HiddenVideo={
 done:act=>act==='restore'?'Video returned to the album':'Video deleted for good',
 back:'Return the video to the album?',
 gone:{title:'Delete the video for good?',
  text:'The video and its copy for watching will be deleted from the home server. This cannot be undone. The original stays only with the person who sent it. This video cannot be sent to the album again.'}
};
// The line about videos in "Is everything ready?". Off is a choice, so it has one next step and is no task.
const VideoReady={
 facts:raw=>({...(raw.paleHdr===true?{paleHdr:true}:{}),...(typeof raw.reason==='string'?{reason:raw.reason}:{})}),
 words:point=>({title:'Videos',href:'#admin-backup',action:'Open Backup',
  done:point.paleHdr?'Active. HDR videos play with paler colours, because this FFmpeg cannot convert them.':'Active. Checks new videos and makes a copy for watching.',
  needs:'No room for new videos. Free some space on the album disk.',
  off:`${point.reason?Locale.error(point.reason):'This album does not take videos now.'} Photos are not affected.`,
  offHref:'https://github.com/nixvvk/OurDays/blob/main/docs/guides/videos.md#2-what-you-need',offAction:'Open the video guide',
  unknown:'Could not check right now.'})
};
