// Private video tracks in People. The photo queue owns its own requests and state.
globalThis.VideoPeople=(()=>{
 const path='/api/admin/people/videos';
 let revision=0,view='todo',only='',last=null;       // last: the face of the last answer and its name before, for Undo; only: one video, from its card in "Videos to check"
 const panel=()=>$('#video-people');
 function clear(){
  revision++;
  const box=panel();
  if(!box)return;
  box.onclick=null;
  box.hidden=true;
  box.replaceChildren();
 }
 function picture(f){
  const time=Math.floor(f.at);
  return `<img class="video-face" alt="Face in video" src="data:image/jpeg;base64,${esc(f.crop)}">
   <button type="button" class="text-button" data-play="${f.at}">Play from here · ${Math.floor(time/60)}:${String(time%60).padStart(2,'0')}</button>
   <video controls playsinline preload="none" hidden src="/api/admin/upload-media/${esc(f.video)}/play"></video>`;
 }
 function card(f,members){
  const options=members.map(id=>`<option value="${esc(id)}"${id===f.member?' selected':''}>${esc(Locale.member(id))}</option>`).join('');
  const aside=view==='aside';
  return `<article class="admin-photo held-video" data-face="${f.id}">
   <div class="admin-photo-body">${picture(f)}
   ${f.automatic?`<strong>Automatic video name · ${esc(Locale.member(f.automatic))}</strong>`:''}
   ${f.needsTwo?'<strong>Saving a second distinct name adds this video to the album.</strong>':''}
   ${f.suggested&&!f.member?`<p>Is this the right person? · ${esc(Locale.member(f.suggested))}</p><button type="button" class="admin-restore" data-choice="suggested" data-suggested="${esc(f.suggested)}">Yes</button>`:''}
   <label>Who is this? <select><option value="">${f.member?'No name':'Choose a person'}</option>${options}</select></label>
   <button type="button" class="admin-restore" data-choice="teach">${f.published?'Save name in album':'Save video name'}</button>
   <button type="button" class="text-button" data-choice="${aside?'reopen':'aside'}">${aside?'Return to review':'Not a family member'}</button></div></article>`;
 }
 // A video with names that waits for the administrator. Its faces left the list with their names.
 function waiting(v){
  return `<article class="admin-photo held-video" data-video="${esc(v.id)}" data-names="${esc(JSON.stringify(v.names))}">
   <video controls playsinline preload="none" poster="${esc(v.preview)}" src="/api/admin/upload-media/${esc(v.id)}/play"></video>
   <div class="admin-photo-body"><strong>${v.names.map(id=>esc(Locale.member(id))).join(', ')}</strong>
   ${v.left?`<small>Faces without a name in this video: ${v.left}</small>`:''}
   <button type="button" class="admin-restore" data-choice="place">Add this video to the album</button></div></article>`;
 }
 function check(row,question){
  const name=esc(Locale.member(row.member));
  const banner=`<strong>${name}</strong><small>${row.taught} teaching videos</small>`;
  let body='';
  if(row.state==='running'){
   body=`<p>Accuracy test · ${row.done} / ${row.planned}</p>`+(question?
    `<div class="held-video" data-face="${question.id}">${picture(question)}<p>Is this the right person? · ${name}</p>
    <button type="button" data-choice="yes">Yes</button>
    <button type="button" data-choice="no">No</button>
    <button type="button" data-choice="unsure">Not sure</button></div>`:
    '<button type="button" data-choice="resume">Continue accuracy test</button>');
  }else{
   body={passed:`<p>Accuracy test passed · ${row.done} / ${row.planned}</p>`,failed:'<p>Accuracy test not passed.</p>',paused:'<p>Automatic names paused</p>'}[row.state]||'';
   if(row.available||row.state!=='passed')body+=`<p>New matching videos · ${row.available} / ${row.needed}</p>`+
    (row.state==='passed'?'<p>The last test does not cover these. A new test adds them, and the names it gave stay.</p>':'')+
    (row.available>=row.needed?'<button type="button" data-choice="start">Start accuracy test</button>':'');
  }
  if(row.covered)body+=`<p>Videos covered by a test: ${row.covered}</p>
   <button type="button" data-choice="toggle" data-on="${!row.enabled}">${row.enabled?'Turn off video names':'Turn on video names'}</button>`;
  return `<article class="admin-photo-body" data-member="${esc(row.member)}">${banner}${body}</article>`;
 }
 const about={todo:'After a name is saved, the face leaves this list. You find it again under “With a name”.',
  named:'Another person or “No name” corrects a mistake. Taking back a name ends the accuracy tests that learned from it.',
  aside:'These faces teach the album nothing. You can return them to the review.',
  ready:'These videos have a name and are not in the album yet. Name the other faces first if you want to.'};
 const empty={todo:'No face waits for a name. A new video comes here after the check of its pictures. If it waits in “Videos to check”, allow it there first.',
  named:'No face has a name yet.',aside:'Nobody was put aside.',ready:'No video waits to be added.'};
 function render(box,d,results,member){
  if(!d.waiting){box.hidden=true;box.replaceChildren();return}
  box.hidden=false;
  const end=d.offset+(d.videos||d.faces).length;
  const tabs=results?[]:[['todo','Waiting to be named'],['named','With a name'],['aside','Not a family member'],['ready','Videos to add']];
  const cards=results?[]:view==='ready'?(d.videos||[]).map(waiting):d.faces.map(f=>card(f,d.members));
  const teach=results?'':`<div class="people-tabs" role="group" aria-label="Faces in videos">${tabs.map(([key,title])=>`<button type="button" data-view="${key}" aria-pressed="${key===view}">${title} <b>${d.counts[key]}</b></button>`).join('')}</div>
   ${last?`<p role="status">${last.add?'Saved. You can add the video under “Videos to add”.':'Saved.'} <button type="button" class="text-button" data-choice="undo">Undo</button></p>`:''}
   ${d.unread&&!only?`<p>Videos the album still has to read: ${d.unread}</p>`+(d.reader?'':'<p>Set up face recognition in Album settings.</p>'):''}
   ${(d.failed||[]).map(id=>`<details class="held-video"><summary>This video could not be read.</summary>
    <video controls playsinline preload="none" src="/api/admin/upload-media/${esc(id)}/play"></video></details>`).join('')}
   ${cards.length?`<p>${about[view]}</p><div class="admin-grid held-video-grid">${cards.join('')}</div>`:`<p>${empty[view]}</p>${view==='todo'?'<p><a href="#admin-held">Open Videos to check</a></p>':''}`}
   ${d.offset?'<button type="button" data-choice="previous">Previous</button>':''}
   ${end<d.total?'<button type="button" data-choice="next">Next</button>':''}`;
  const one=only&&!results?'<p>Only the faces of one video. <button type="button" class="text-button" data-choice="every">Show all videos</button> · <a href="#admin-held">Back to Videos to check</a></p>':'';
  box.innerHTML=`<h3>Faces in videos</h3>${one}${results?
   '<p>The album can name a person in videos by itself after you have checked its answers for that person. This accuracy test starts when two videos have the name and enough new videos look like the person. Until then, name faces under Teach.</p>'+
    d.checks.map(row=>check(row,row.member===member?d.question:null)).join(''):teach}`;
 }
 // Another answer than the automatic name pauses all of that person's, as with photos.
 const correct=(f,name)=>!f?.automatic||f.automatic===name||confirm(pauseWarning);
 async function open(results,standalone=false){
  clear();
  const box=panel();
  if(!box)return;
  const tabs=$('#people-recognition');
  const host=standalone?$('#people-work'):$('#people-report');
  // The results of the people come first: the checks for videos are for later.
  if(tabs&&host)results&&!standalone?host.after(box):host.before(box);
  const current=revision;
  last=null;
  const address=globalThis.location?.search;
  only=results||!address?'':new URLSearchParams(address).get('video')||'';
  if(only)view='todo';
  let offset=0,busy=false,faces=[],counts=null;
  async function load(body,done){
   if(busy)return;
   busy=true;
   box.setAttribute('aria-busy','true');
   try{
    const d=await api(path,results?{...body,results:true}:{...body,view,...(only?{only}:{})},tabSignal());
    if(current===revision){offset=d.offset;faces=d.faces||[];counts=d.counts;last=done||null;if(d.paused?.length||d.ownPaused?.length)toast('Name removed. Automatic naming paused for this person.'+(d.sentBack?' '+'The video waits in “Videos to check” again.':''));render(box,d,results,body?.member);
     if(standalone&&!box.hidden)box.insertAdjacentHTML('afterbegin','<button type="button" data-choice="switch">'+(results?'Teach':'Results')+'</button>')}
   }catch(error){
    if(current===revision&&!isAbortError(error)&&error.status!==404)toast(error.message);
   }finally{
    busy=false;
    if(current===revision)box.removeAttribute('aria-busy');
   }
  }
  box.onclick=async event=>{
   event.stopPropagation();
   const b=event.target.closest('button');
   if(!b||busy||current!==revision)return;
   if(b.dataset.play!==undefined){
    const player=b.nextElementSibling;
    player.hidden=false;
    player.currentTime=Number(b.dataset.play);
    try{await player.play()}catch{}
    return;
   }
   const item=b.closest('[data-face]'),face=Number(item?.dataset.face);
   const member=b.closest('[data-member]')?.dataset.member;
   const action=b.dataset.choice;
   if(action==='every'){only='';return load({action:'list',offset:0})}
   if(b.dataset.view){view=b.dataset.view;return load({action:'list',offset:0})}
   if(action==='switch')return open(!results,true);
   if(action==='previous'||action==='next'){
    offset=Math.max(0,offset+(action==='next'?8:-8));
    return load({action:'list',offset});
   }
   if(action==='place'){
    const film=b.closest('[data-video]').dataset,names=JSON.parse(film.names);
    if(!confirm('Add this video with its saved names to the family album?'+'\n'+names.map(id=>Locale.member(id)).join(', ')))return;
    offset=0;
    return load({action,video:film.video,names});
   }
   const shown=faces.find(f=>f.id===face);
   // The second name of an import that asks for two adds the video. Its faces are then no longer here to be changed.
   const before={face,member:shown?.member||'',aside:view==='aside'};
   if(action==='teach'||action==='suggested'){
    const name=action==='teach'?item.querySelector('select').value:b.dataset.suggested;
    if(!name&&!shown?.member)return toast('Choose a person');
    if(!correct(shown,name))return;
    return load({action:'teach',face,member:name,offset},shown?.needsTwo?null:{...before,add:name&&!shown?.published});
   }
   if(action==='aside'&&!correct(shown,''))return;
   if(action==='aside')return load({action,face,offset},before);
   if(action==='reopen')return load({action:'teach',face,member:'',offset},before);
   if(action==='undo'){
    const {face,member,aside}=last;
    return load(aside?{action:'aside',face,offset}:{action:'teach',face,member,offset});
   }
   if(['yes','no','unsure'].includes(action))return load({action:'answer',member,face,answer:action});
   return load({action:action==='resume'?'list':action,member,on:b.dataset.on==='true',offset});
  };
  await load();
  // Every face of this video has its answer: show the names, to be corrected.
  if(only&&current===revision&&counts&&!counts.todo&&counts.named){view='named';await load()}
 }
 // For the task "People" on the Overview.
 const waits=inbox=>inbox?.videoFaces>0?`Faces in videos · ${inbox.videoFaces.toLocaleString(Locale.locale)}`:'';
 return {open,clear,waits};
})();
