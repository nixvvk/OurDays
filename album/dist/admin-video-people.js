// Private video tracks in People. The photo queue owns its own requests and state.
globalThis.VideoPeople=(()=>{
 const path='/api/admin/people/videos';
 let revision=0;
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
  return `<img width="96" height="96" alt="Face in video" src="data:image/jpeg;base64,${esc(f.crop)}">
   <button type="button" class="text-button" data-play="${f.at}">Play from here · ${Math.floor(time/60)}:${String(time%60).padStart(2,'0')}</button>
   <video controls playsinline preload="none" hidden src="/api/admin/upload-media/${esc(f.video)}/play"></video>`;
 }
 function card(f,members){
  const options=members.map(id=>`<option value="${esc(id)}"${id===f.member?' selected':''}>${esc(Locale.member(id))}</option>`).join('');
  return `<article class="admin-photo held-video" data-face="${f.id}" data-video="${esc(f.video)}" data-names="${esc(JSON.stringify(f.names))}">
   <div class="admin-photo-body">${picture(f)}
   ${f.automatic?`<strong>Automatic video name · ${esc(Locale.member(f.automatic))}</strong>`:''}
   ${f.needsTwo?'<strong>Saving a second distinct name adds this video to the album.</strong>':''}
   <label>Who is this? <select><option value="">No name</option>${options}</select></label>
   <button type="button" data-choice="teach">${f.published?'Save name in album':'Save video name'}</button>
   <button type="button" data-choice="place"${f.published||f.needsTwo?' hidden':''}${f.names.length?'':' disabled'}>Add this video to the album</button></div></article>`;
 }
 function check(row,question){
  const name=esc(Locale.member(row.member));
  const banner=`<strong>${name}</strong> · ${row.taught} teaching videos`;
  let body='';
  if(row.state==='passed'){
   body=`<p>Video check passed · ${row.done} / ${row.planned}</p>
   <button type="button" data-choice="toggle" data-on="${!row.enabled}">${row.enabled?'Turn off video names':'Turn on video names'}</button>`;
  }else if(row.state==='running'){
   body=`<p>Video check · ${row.done} / ${row.planned}</p>`+(question?
    `<div class="held-video" data-face="${question.id}">${picture(question)}<p>Is this the right person? · ${name}</p>
    <button type="button" data-choice="yes">Yes</button>
    <button type="button" data-choice="no">No</button>
    <button type="button" data-choice="unsure">Not sure</button></div>`:
    '<button type="button" data-choice="resume">Continue video check</button>');
  }else{
   body=(row.state==='failed'?'<p>Video check did not pass.</p>':'')+
    `<p>New matching videos · ${row.available} / ${row.planned}</p>`+
    (row.available>=row.planned?'<button type="button" data-choice="start">Start video check</button>':'');
  }
  return `<article class="admin-photo-body" data-member="${esc(row.member)}">${banner}${body}</article>`;
 }
 function render(box,d,results,member){
  if(!d.waiting){box.hidden=true;box.replaceChildren();return}
  box.hidden=false;
  const end=d.offset+d.faces.length;
  const teach=`<p>Videos for review · ${d.waiting} · Unchecked videos · ${d.unread}</p>
   ${d.unread?(d.reader?'':'<p>Set up face recognition in Album settings.</p>'):''}
   ${(d.failed||[]).map(id=>`<details class="held-video"><summary>This video could not be read.</summary>
    <video controls playsinline preload="none" src="/api/admin/upload-media/${esc(id)}/play"></video></details>`).join('')}
   <p>Save names before adding a video. Changing the teaching examples resets video checks.</p>
   <div class="admin-grid held-video-grid">${d.faces.map(f=>card(f,d.members)).join('')}</div>
   ${d.offset?'<button type="button" data-choice="previous">Previous</button>':''}
   ${end<d.total?'<button type="button" data-choice="next">Next</button>':''}`;
  box.innerHTML=`<h3>Faces in videos</h3>${results?
   '<p>Video names need a separate check for each person. Use at least two teaching videos per person.</p>'+
    d.checks.map(row=>check(row,row.member===member?d.question:null)).join(''):teach}`;
 }
 async function open(results,standalone=false){
  clear();
  const box=panel();
  if(!box)return;
  const tabs=$('#people-recognition');
  const host=standalone?$('#people-work'):$('#people-report');
  if(tabs&&host)host.before(box);
  const current=revision;
  let offset=0,busy=false;
  async function load(body){
   if(busy)return;
   busy=true;
   box.setAttribute('aria-busy','true');
   try{
    const d=await api(path,results?{...body,results:true}:body,tabSignal());
    if(current===revision){offset=d.offset;render(box,d,results,body?.member);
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
   if(action==='switch')return open(!results,true);
   if(action==='previous'||action==='next'){
    offset=Math.max(0,offset+(action==='next'?8:-8));
    return load({action:'list',offset});
   }
   if(action==='place'){
    const names=JSON.parse(item.dataset.names);
    if(!confirm('Add this video with its saved names to the family album?'+'\n'+names.map(id=>Locale.member(id)).join(', ')))return;
    offset=0;
    return load({action,video:item.dataset.video,names});
   }
   if(action==='teach')return load({action,face,member:item.querySelector('select').value,offset});
   if(['yes','no','unsure'].includes(action))return load({action:'answer',member,face,answer:action});
   return load({action:action==='resume'?'list':action,member,on:b.dataset.on==='true',offset});
  };
  await load();
 }
 return {open,clear};
})();
