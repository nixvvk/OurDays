// Sort imports: the videos that wait for an administrator. One that the check of its pictures holds shows why and at which
// times, plays from just before such a time, and is allowed or set aside. Those that only have no names can be added together.
// Those whose import asked for two family members are only counted, until somebody asks to see them (`two`).
// Videos without a face, those with only strangers, and those with faces where nobody is sure are three groups in small pictures,
// to add or set aside many at once (`group`).
// Each card names the people in the video, with or without a found face, and says how far the search for faces is.
// A video that is in the album already gets its names here too (`editor`): from a list of those without any,
// from a list of those named by hand, and from the results of a person.
// Loaded before admin.js, whose $, api, esc, fmt, senderLabel, toast, askAdmin and heldRun it uses once the page runs.
const HeldVideos=(()=>{
 const FIRST=6,LEAD=2,NAMES=12,AGAIN=20000;
 let list=null,offset=0,asked=0,two=false,together=[];      // the steps of the last "Add all", so that one Undo takes all of them back
 const chosen=new Map();                                   // {video: Set of ids} for the cards on which somebody changed the names
 let group=null,ticked=new Set();                         // the group that is open instead of the cards, and what is ticked in it
 let looking=0;                                           // the timer that asks whether the faces have been read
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
 const known=video=>video.who||{state:'',faces:0,aside:0,named:[],automatic:[],suggested:[]};
 // Whom "Add to album" names: the suggestions, until somebody changes them. A name that is sure needs no choice.
 // In the album (`who.chosen`) it is what somebody chose before, and a suggestion is only marked.
 const names=video=>{const who=known(video),sure=[...who.named,...who.automatic];return [...(chosen.get(video.id)||who.chosen||who.suggested)].filter(id=>!sure.includes(id))};
 // "Add all" adds without names, so it leaves out a card on which somebody chose a name.
 const plain=video=>video.unnamed&&!(chosen.has(video.id)&&names(video).length);
 function search(video){
  const {state,faces,aside,named,automatic}=known(video);
  if(state==='looking')return 'Looking for faces, not ready yet';
  if(state==='off')return 'Face recognition is not set up, so the album does not look for faces.';
  if(state==='forgotten')return 'The faces found here were deleted when a person was forgotten.';
  if(state==='failed')return 'The album could not look for faces in this video.';
  if(state!=='read')return '';
  if(faces)return `<a href="?people=1&amp;video=${esc(video.id)}">${faces===1?'1 face to name':`Faces to name: ${faces}`}</a>`;
  if(named.length||automatic.length)return `<a href="?people=1&amp;video=${esc(video.id)}">Check the names of the faces</a>`;
  return aside?'Only people outside the family':'No face found';
 }
 function people(video){
  const who=known(video),picked=names(video),all=video.members||list.members||[],sure=id=>who.named.includes(id)||who.automatic.includes(id),state=search(video);
  const note=id=>who.automatic.includes(id)?' · '+'named by the album':!sure(id)&&who.suggested.includes(id)?' · '+'suggested name':'';
  // A large family: relatives and friends come after one more press, but nobody who is already chosen.
  const near=all.length>NAMES&&!video.everybody?all.filter(m=>m.close||sure(m.id)||picked.includes(m.id)||who.suggested.includes(m.id)):all;
  const buttons=near.map(m=>`<button type="button" class="held-video-name" data-video-name="${esc(m.id)}" aria-pressed="${sure(m.id)||picked.includes(m.id)}" ${sure(m.id)?'disabled':''}>${esc(Locale.member(m.id))}${note(m.id)}</button>`).join('');
  const two=new Set([...who.named,...picked].filter(id=>!(all.find(m=>m.id===id)||{}).pet)).size>1;
  return `<div class="held-video-people" data-video-people>${video.few&&!two?'<strong>Waits for two names. If you add it with fewer, this rule is not checked.</strong>':video.unnamed&&!picked.length?'<strong>Nobody is named in this video yet</strong>':''}${
   state?`<small>${state}</small>`:''}${all.length?`<div role="group" aria-label="Who is in this video?"><small>Who is in this video?</small>${buttons}${near.length<all.length?`<button type="button" class="text-button" data-video-everybody>More names</button>`:''}</div>`:''}</div>`;
 }
 function card(video){
  const held=video.private||video.document||video.likeHidden;
  return `<article class="admin-photo held-video" data-video="${esc(video.id)}">
   <video controls playsinline preload="none" poster="${esc(video.preview)}" src="${esc(video.play)}"></video>
   <div class="admin-photo-body"><small>${esc(fmt(video.date))||'No capture date'} · ${clock(video.seconds)}</small>
   <small class="held-sender">${esc(senderLabel(video.sender))}</small>
   ${video.likeHidden?'<strong class="paper-alert">Looks the same as a hidden video</strong>':''}${video.document?'<strong class="paper-alert">May show a document or a screen</strong>':''}${video.found.some(tiny)?'<strong class="paper-alert">The picture is very small, so the private check is less sure. Please watch the whole video.</strong>':''}${video.private&&!(video.found.some(tiny)&&!video.found.some(item=>/private|unavailable/.test(item.why)))?'<strong class="paper-alert">May be private</strong>':''}
   ${moments(video)}
   ${people(video)}
   ${video.date?'':`${video.guess?'<strong class="paper-alert">This day is a guess. Please check it.</strong>':''}<label>Day when it was made<input type="date" data-video-date value="${esc(String(video.guess||'').slice(0,10))}"></label>`}
   ${video.private?'<label class="held-video-check"><input type="checkbox" data-video-checked><span>I watched the video. The family may see all of it.</span></label>':''}
   <button type="button" class="admin-restore" data-video-allow>${held?'Allow this video':'Add to album'}</button><button type="button" class="admin-delete" data-video-dismiss>Set aside</button></div></article>`;
 }
 const groups={none:'No face found',outside:'Only people outside the family',faces:'Faces, but nobody the album is sure of',album:'In the album without names',hand:'In the album with names chosen by hand'};
 const groupAbout={
  none:'The album found no face in these videos. Somebody seen from behind or far away can still be in them, so look at the pictures first.',
  outside:'All faces in these videos were put aside as people outside the family. Somebody seen from behind can still be in them.',
  faces:'The album found faces in these videos, but it is not sure who is in them. Look at the pictures first, or name the faces in Faces in videos.'
 };
 const addLabel=n=>'Add {n} to the album'.replace('{n}',n),asideLabel=n=>'Set {n} aside'.replace('{n}',n);
 const skipReasons={date:'no capture date',removed:'deleted for good',private:'needs a privacy check',document:'looks like a document',gone:'no longer waiting'};
 const skippedText=reasons=>Object.entries(reasons||{}).filter(([,n])=>n>0).map(([key,n])=>`${skipReasons[key]||key}: ${n}`).join(', ');
 // The names of a video in the album. Only the ones that somebody chose here can be taken out.
 const album=new Map(),inAlbum=name=>name==='album'||name==='hand';
 const changed=video=>JSON.stringify(names(video).sort())!==JSON.stringify([...(known(video).chosen||[])].sort());
 function editor(video){
  return `<div class="held-video-edit" data-video-edit="${esc(video.id)}">${people(video)}${known(video).named.length?'<small>A name that cannot be pressed comes from the import or from a face. Correct it there.</small>':''}
   <button type="button" class="admin-restore" data-video-save ${changed(video)?'':'disabled'}>Save names</button></div>`;
 }
 const keep=answer=>answer.videos.forEach(video=>{video.members=answer.members;album.set(video.id,video)});
 async function edit(ev){
  const button=ev.target.closest?.('button'),place=button?.closest('[data-video-edit]');
  if(!button)return;
  if(button.dataset.videoCorrect!==undefined)return heldRun(async()=>{
   const id=button.dataset.videoCorrect,answer=await api('/api/admin/videos/names?video='+id);
   keep(answer);chosen.delete(id);
   button.outerHTML=editor(album.get(id));
  });
  const video=place&&album.get(place.dataset.videoEdit);
  if(!video)return;
  const {videoName,videoEverybody,videoSave}=button.dataset;
  if(videoSave!==undefined)return heldRun(async()=>{
   await api('/api/admin/videos/names',{video:video.id,members:names(video)});
   chosen.delete(video.id);album.delete(video.id);
   toast('Names saved.');
   if(box().contains(place))return load();
   const {id,view,offset:from}=recognition.detail;
   await loadResultPage(recognition,id,view,from);
  });
  if(videoName!==undefined){const now=new Set(names(video));if(!now.delete(videoName))now.add(videoName);chosen.set(video.id,now)}
  else if(videoEverybody!==undefined)video.everybody=true;
  else return;
  place.outerHTML=editor(video);
  const again=document.querySelector(`[data-video-edit="${video.id}"]`);
  if(videoName!==undefined)[...again.querySelectorAll('[data-video-name]')].find(other=>other.dataset.videoName===videoName)?.focus();
 }
 document.addEventListener('click',edit);
 function albumCard(video){
  return `<article class="admin-photo held-video" data-video="${esc(video.id)}">
   <video controls playsinline preload="none" poster="${esc(video.preview)}" src="${esc(video.play)}"></video>
   <div class="admin-photo-body"><small>${esc(fmt(video.date))} · ${clock(video.seconds)}</small><small>${esc(video.event)}</small>${editor(video)}</div></article>`;
 }
 function small(video){
  return `<article class="held-small${ticked.has(video.id)?' picked':''}" data-video="${esc(video.id)}"><label><input type="checkbox" data-group-tick ${ticked.has(video.id)?'checked':''} aria-label="${'Select this video,'} ${esc(fmt(video.date))}"><img loading="lazy" decoding="async" src="${esc(video.thumb)}" alt=""></label>
   <button type="button" class="text-button" data-group-play>Play · ${clock(video.seconds)}</button><small>${esc(fmt(video.date))||'No capture date'}</small></article>`;
 }
 function drawGroup(){
  const node=box(),{total,page,videos,offset:from}=group,all=videos.length>0&&videos.every(video=>ticked.has(video.id));
  const pages=total>page?`<p class="held-pages"><button type="button" class="text-button" data-group-page="${from-page}" ${from?'':'disabled'}>Previous videos</button> ${from+1}–${from+videos.length} of ${total} <button type="button" class="text-button" data-group-page="${from+page}" ${from+page<total?'':'disabled'}>More videos</button></p>`:'';
  if(inAlbum(group.group)){
   node.innerHTML=`<h3>${groups[group.group]} (${total})</h3><p><button type="button" class="text-button" data-group="">Back to all videos</button></p>
    <p>${group.group==='hand'?'You or another administrator chose names for these videos. A correction changes only the names: the video stays in its event.':'The family sees these videos, but nobody is named in them. A name changes nothing else: the video stays in its event.'}</p>${
    videos.length?`<div class="admin-grid held-video-grid">${videos.map(albumCard).join('')}</div>${pages}`:'<p>No video is left here.</p>'}`;
   return;
  }
  node.innerHTML=`<h3>${groups[group.group]} (${total})</h3><p><button type="button" class="text-button" data-group="">Back to all videos</button></p>
   <p>${groupAbout[group.group]} ${'Undo works for 30 days, the newest step first. After that the files of a video that was set aside are deleted.'}</p>
   ${undo()}${videos.length?`<div class="held-group-tools"><button type="button" class="text-button" data-group-all>${all?'Untick all':'Tick all on this page'}</button><button type="button" class="admin-restore" data-group-allow ${ticked.size?'':'disabled'}>${addLabel(ticked.size)}</button><button type="button" class="admin-delete" data-group-aside ${ticked.size?'':'disabled'}>${asideLabel(ticked.size)}</button></div>
   <div class="held-small-grid">${videos.map(small).join('')}</div>${pages}`:'<p>No video is left here.</p>'}`;
 }
 // After a tick only the numbers change: a video that plays goes on.
 function count(){
  const all=group.videos.every(video=>ticked.has(video.id)),allow=box().querySelector('[data-group-allow]'),aside=box().querySelector('[data-group-aside]');
  box().querySelector('[data-group-all]').textContent=all?'Untick all':'Tick all on this page';
  if(allow){allow.textContent=addLabel(ticked.size);allow.disabled=!ticked.size}
  if(aside){aside.textContent=asideLabel(ticked.size);aside.disabled=!ticked.size}
  for(const card of box().querySelectorAll('.held-small')){const on=ticked.has(card.dataset.video);card.classList.toggle('picked',on);card.querySelector('[data-group-tick]').checked=on}
 }
 async function openGroup(name,from=0){
  const turn=++asked,answer=await api(inAlbum(name)?'/api/admin/videos/names?group='+name+'&offset='+from:'/api/admin/videos/group?name='+name+'&offset='+from);
  if(turn!==asked)return;
  if(inAlbum(name)){keep(answer);for(const video of answer.videos)chosen.delete(video.id)}
  clearTimeout(looking);
  group=answer;ticked=new Set();drawGroup();
 }
 const undo=()=>{const last=list.last;return last?`<p><small>${last.allowed?'Last step: allowed.':'Last step: set aside.'}${last.videos>1?' '+`Videos: ${last.videos}.`:''}</small> <button type="button" class="text-button" data-video-undo="${esc(last.step)}">${steps(last.step).length>1?`Undo all (${together.length})`:'Undo'}</button></p>`:''};
 function draw(){
  const node=box(),{total,page,videos,last,few=0}=list,unnamed=videos.filter(video=>plain(video)&&!video.few).length,pairs=videos.filter(video=>plain(video)&&video.few).length,all=total+(two?few:0);
  const lines=Object.entries(groups).filter(([key])=>list.groups?.[key]).map(([key,title])=>`<p>${title}: ${list.groups[key]} <button type="button" class="held-pairs" data-group="${key}">Look through them</button></p>`).join(''),own=OwnAdds.films(list.own);
  node.hidden=!total&&!last&&!few&&!lines&&!list.own?.asks.length;
  if(node.hidden)return node.replaceChildren();
  $('#admin-held').hidden=false;           // renderHeld hides it when no photo waits
  const pages=all>page?`<p class="held-pages"><button type="button" class="text-button" data-video-page="${offset-page}" ${offset?'':'disabled'}>Previous videos</button> ${offset+1}–${offset+videos.length} of ${all} <button type="button" class="text-button" data-video-page="${offset+page}" ${offset+page<all?'':'disabled'}>More videos</button></p>`:'';
  node.innerHTML=`<h3>Videos to check (${total})</h3><p class="muted">The album checks pictures of each video, not its sound. Watch a video before you allow it. The files of a video that you set aside are deleted after 30 days. Until then you can undo the step. <a href="#admin-hidden">Free their space sooner</a>.</p>${undo()}${own}${
   unnamed?`<p>In some videos nobody is named yet. The checks of their pictures found nothing. Choose who is in a video on its card, or add these without names. You can also name the faces first in <a href="?people=1">Faces in videos</a>.</p><p><button type="button" class="primary" data-video-all>Add videos without names (${unnamed})</button></p>`:''}${
   few?`<p>Videos that wait until two family members are named in them: ${few}. Their import asked for this. ${two?'They come after all others. Choose two people on each card. If you add them with fewer, the album does not check the rule of two for them.':'Show them to choose the people on their cards, or name the faces in Recognition → People, under “Faces in videos”.'}</p><p>${pairs?`<button type="button" class="held-pairs" data-video-pairs>Add those on this page that wait for two names (${pairs})</button> `:''}<button type="button" class="text-button" data-video-two>${two?'Do not show them':'Show them'}</button></p>`:''}
   ${lines}
   <div class="admin-grid held-video-grid">${videos.map(card).join('')}</div>${pages}`;
 }
 const steps=last=>together.at(-1)===last?together:[last];
 async function load(){
  const turn=++asked;
  let answer;
  try{answer=await api('/api/admin/videos/held?offset='+offset+(two?'&few=1':''))}catch(err){if(err.status===404)return;throw err}
  if(turn!==asked)return;
  list=answer;offset=answer.offset;if(!answer.few)two=false;
  box().onclick=click;box().onchange=tick;
  if(group)return openGroup(group.group,group.offset);
  draw();
  wait();
 }
 // While the album looks for faces, ask again now and then. Only the names on a card change, so a video goes on playing.
 function wait(){
  clearTimeout(looking);
  if(!list.videos.some(video=>known(video).state==='looking'))return;
  looking=setTimeout(async()=>{
   const node=box(),turn=asked;
   if(!node?.isConnected||node.hidden)return;
   if(!document.hidden&&node.offsetParent)try{
    const answer=await api('/api/admin/videos/held?again=1&offset='+offset+(two?'&few=1':''));
    if(turn!==asked)return;
    for(const video of list.videos){
     const now=answer.videos.find(other=>other.id===video.id);
     if(now&&JSON.stringify(now.who)!==JSON.stringify(video.who)){video.who=now.who;video.unnamed=now.unnamed;again(video)}
    }
   }catch{}
   if(turn===asked)wait();
  },AGAIN);
 }
 // Draw the names of one card again, and how many videos have none.
 function again(video){
  const node=[...box().querySelectorAll('[data-video]')].find(article=>article.dataset.video===video.id)?.querySelector('[data-video-people]');
  if(!node)return;
  const at=node.contains(document.activeElement)?document.activeElement.dataset.videoName:'';
  node.outerHTML=people(video);
  if(at)[...box().querySelectorAll('[data-video-name]')].find(button=>button.dataset.videoName===at&&button.closest('[data-video]').dataset.video===video.id)?.focus();
  for(const [key,few,text] of [['[data-video-all]',false,n=>`Add videos without names (${n})`],['[data-video-pairs]',true,n=>`Add those on this page that wait for two names (${n})`]]){
   const button=box().querySelector(key),count=list.videos.filter(other=>plain(other)&&Boolean(other.few)===few).length;
   if(button){button.textContent=text(count);button.disabled=!count}
  }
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
  const members=action==='allow'?names(video):[];
  await heldRun(async()=>{
   await api('/api/admin/videos/decide',{video:video.id,action,...(action==='allow'?{privacyChecked:checked,...(date?{date}:{}),...(members.length?{members}:{})}:{})});
   chosen.delete(video.id);
   toast(action==='allow'?'Allowed. The album adds the video with its import.':'Set aside. It stays out of the album, and its files are deleted after 30 days.');
   await load();
  });
 }
 async function grouped(button,data){
  if(data.group!==undefined)return heldRun(async()=>{
   if(data.group)await openGroup(data.group);
   else{group=null;await load()}
   box().scrollIntoView({block:'start'});
  });
  if(data.groupPage!==undefined)return heldRun(async()=>{await openGroup(group.group,Number(data.groupPage));box().scrollIntoView({block:'start'})});
  if(data.groupAll!==undefined){const all=group.videos.every(video=>ticked.has(video.id));ticked=new Set(all?[]:group.videos.map(video=>video.id));return count()}
  if(data.groupAllow!==undefined||data.groupAside!==undefined)return heldRun(async()=>{
   const action=data.groupAllow!==undefined?'allow':'dismiss';
   try{
    const done=await api('/api/admin/videos/group',{name:group.group,action,videos:[...ticked]});
    if(action==='allow'){
     const why=skippedText(done.reasons);
     toast(done.videos?done.skipped?'Added to the album: {n}. Stayed out ({skipped}): {why}.'.replace('{n}',done.videos).replace('{skipped}',done.skipped).replace('{why}',why):'Added to the album: {n}. They appear in their events in a moment.'.replace('{n}',done.videos):'None added. Stayed out ({skipped}): {why}.'.replace('{skipped}',done.skipped).replace('{why}',why));
    }else toast(`Set aside: ${done.videos}. The files are deleted after 30 days.`);
   }finally{await load()}
  });
  if(data.groupPlay!==undefined){
   const card=button.closest('[data-video]'),video=group.videos.find(v=>v.id===card.dataset.video),player=document.createElement('video');
   Object.assign(player,{controls:true,playsInline:true,autoplay:true,src:video.play});
   card.classList.add('playing');button.replaceWith(player);
  }
 }
 function tick(ev){
  if(ev.target.dataset.groupTick===undefined)return;
  const id=ev.target.closest('[data-video]').dataset.video;
  if(!ticked.delete(id))ticked.add(id);
  count();
 }
 async function click(ev){
  const button=ev.target.closest('button');
  if(!button)return;
  const data=button.dataset;
  if(data.videoUndo)return heldRun(async()=>{
   const back=[...steps(data.videoUndo)],wasAllowed=Boolean(list.last?.allowed),many=(list.last?.videos||0)>1;
   try{for(const batch of back.reverse()){await api('/api/admin/held/undo',{batch});together=together.filter(step=>step!==batch)}toast(group&&!wasAllowed?'Step undone. The album looks for faces in these videos again first. Then they come back here.':back.length>1?'Steps undone. The videos wait again.':many?'Step undone. The videos wait again.':'Step undone. The video waits again.')}
   finally{await load()}
  });
  if(data.keepOut)return OwnAdds.answered(data);
  if(group||data.group)return grouped(button,data);
  // The first page with them: they come after all others.
  if(data.videoTwo!==undefined)return heldRun(async()=>{two=!two;offset=two?Math.floor(list.total/list.page)*list.page:0;await load()});
  const pairs=data.videoPairs!==undefined;
  if(pairs||data.videoAll!==undefined)return heldRun(async()=>{
   together=[];
   // One after another: each is a decision of its own, and one that fails leaves the rest waiting.
   try{for(const {id} of list.videos.filter(video=>plain(video)&&Boolean(video.few)===pairs))together.push((await api('/api/admin/videos/decide',{video:id,action:'allow'})).batch);toast('Added. The videos appear in their events in a moment.')}
   finally{await load()}
  });
  if(data.videoPage!==undefined)return heldRun(async()=>{offset=Number(data.videoPage);await load();box().scrollIntoView({block:'start'})});
  const article=button.closest('[data-video]'),video=list.videos.find(v=>v.id===article?.dataset.video);
  if(!video)return;
  if(data.videoName!==undefined){
   const now=new Set(names(video));
   if(!now.delete(data.videoName))now.add(data.videoName);
   chosen.set(video.id,now);
   return again(video);
  }
  if(data.videoEverybody!==undefined){video.everybody=true;return again(video)}
  if(data.videoFrame!==undefined)return open(article,video,Number(data.videoFrame));
  if(data.videoMore!==undefined){for(const row of article.querySelectorAll('.held-moments li'))row.hidden=false;button.hidden=true;return}
  if(data.videoAllow!==undefined)return decide(article,video,'allow');
  if(data.videoDismiss!==undefined)return decide(article,video,'dismiss');
 }
 return {load};
})();
// A video among the results of a person, with its label already escaped. It plays there and loads nothing before that.
function videoResult(p,label){
 return `<video class="result-photo" controls playsinline preload="none" poster="${esc(p.thumb)}" src="${esc(p.play)}" aria-label="${'Video'}, ${AlbumVideo.spoken(p.seconds)}, ${label}"></video><small>${'Video'} ${AlbumVideo.clock(p.seconds)} · ${label}</small>${p.fixIn==='videos'?`<small>${'Correct this name under Recognition → People → Faces in videos.'}</small>`:p.fixIn==='card'?`<small>${'You chose this name by hand.'}</small>`:''}<button type="button" class="text-button" data-video-correct="${esc(p.photo.replace(/^upload-/,''))}">${'Correct names'}</button>`;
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
