/* The signed-in Highlights panel. State belongs to this visit and to the revision we actually displayed. */
'use strict';
const HighlightEditor=(()=>{
 const base='/api/admin/highlights';
 const root=$('#admin-highlights'),screen=$('#highlight-screen'),notice=$('#highlight-note');
 const get=path=>api(base+path,undefined,tabSignal());
 const title=h=>(Locale.lang==='uk'&&h.titleUk)||h.title||h.titleUk||'Highlights';
 const audioLabel=t=>[t.title,t.artist,trackTime(t.seconds)].filter(Boolean).join(' · ');
 const labels={draft:'Draft',approved:'Approved',pending:'Unpublished changes',queued:'Video queued',running:'Making video',
  done:'Video ready',failed:'Video failed',stale:'Video out of date'};
 const tag=h=>[h.pending?labels.pending:labels[h.state],labels[h.render?.state]].filter(Boolean).join(' · ');
 const audience=h=>h?.pending?'The family and TV still show the last approved version.':
  h?.state==='approved'?'The family sees this highlight in the album and on TV.':
  'Only administrators see this draft. It is not in the album or on TV.';
 const previous={settings:'settings changed',build:'selection refreshed',remove:'photo removed',replace:'photo replaced',
  pin:'photo pinned',unpin:'photo unpinned',cover:'cover changed',move:'photo moved',restore:'photo allowed again',
  approve:'highlight approved',reapprove:'new version approved',discard:'edits discarded',unpublish:'hidden from the family'};
 const undoLabel=h=>['Undo last change',previous[h.undo]].filter(Boolean).join(' · ');
 const field=(name,label,value,extra='')=>`<label>${label}<input name="${name}" value="${esc(value)}" ${extra}></label>`;
 const option=(value,label,current)=>`<option value="${esc(value)}"${value===current?' selected':''}>${esc(label)}</option>`;
 const tick=(name,label,on,value='1')=>`<label class="hl-check"><input type="checkbox" name="${name}" value="${esc(value)}"${on?' checked':''}>${esc(label)}</label>`;
 const button=(action,label,primary=false,attrs='')=>`<button type="button" class="${primary?'primary':'text-button'}" data-hl="${action}" ${attrs}>${esc(label)}</button>`;
 const back=()=>button('list','All highlights');
 const heading=text=>`<h3 tabindex="-1">${esc(text)}</h3>`;
 // An item of a show is a photo, or a video with the seconds it plays.
 const mark=i=>i.media==='video'?`<span class="hl-film-mark">${'Video'+' · '+trackTime(i.seconds)}</span>`:'';
 const strip=(items,cls='hl-picks')=>`<div class="${cls}">${items.map(i=>`<figure><img src="${esc(i.thumb)}" loading="lazy" alt="${esc(fmt(i.date))}">${mark(i)}</figure>`).join('')}</div>`;
 const itemWords=(photos,videos)=>[photos||!videos?photoWord(photos):'',videos?Locale.count(videos,'video'):''].filter(Boolean).join(', ');
 let visit=0,working=false,current=null,preview=null,library=[],options=null,playlist=[],eventIds=new Set(),timer,drag;
 function message(text='',problem=false){
  notice.hidden=!text;notice.textContent=text;notice.classList.toggle('hl-error',problem);
  if(problem)notice.scrollIntoView({block:'nearest'});
 }
 function reset(){
  clearUndoToast();
  visit++;clearTimeout(timer);working=false;current=preview=options=drag=null;library=[];playlist=[];eventIds.clear();
  screen.replaceChildren();screen.removeAttribute('inert');screen.removeAttribute('aria-busy');message();
  window.HighlightPlayer?.close();
 }
 async function run(fn){
  if(working||activeTool!=='highlights')return;
  clearUndoToast();
  const session=visit;
  working=true;screen.setAttribute('aria-busy','true');screen.setAttribute('inert','');
  message();
  try{await fn(session)}
  catch(e){
   if(session!==visit||isAbortError(e))return;
   if(e.status===409&&e.body?.highlight)show(e.body.highlight);
   message(e.message,true);
  }finally{
   if(session===visit){
    working=false;screen.removeAttribute('inert');screen.removeAttribute('aria-busy');
   }
  }
 }
 function top(){
  const target=screen.querySelector('h3');
  requestAnimationFrame(()=>{if(target?.isConnected){target.focus({preventScroll:true});root.scrollIntoView({block:'start'})}});
 }
 async function load(){
  reset();
  const id=visit;
  const [list,songs]=await Promise.all([get(''),api('/api/admin/music',undefined,tabSignal())]);
  if(id!==visit)return;
  library=songs.tracks;
  listView(list.highlights);
 }
 function listView(shows){
  clearTimeout(timer);current=preview=null;
  screen.innerHTML=`<div class="hl-bar">${button('new','New highlight',true)}<a href="#admin-music">Music</a></div>
   <div class="hl-list">${shows.map(h=>`<article class="hl-box">
    ${h.coverThumb?`<img class="hl-cover" src="${esc(h.coverThumb)}" loading="lazy" alt="">`:''}
    ${heading(title(h))}<p>${esc(tag(h))}</p><p>${esc(audience(h))}</p>
    <p class="muted">${itemWords(h.itemCount-(h.videos||0),h.videos)} · ${trackTime(h.summary?.seconds||0)}</p>
    <p class="muted">${esc(h.tracks.map(id=>library.find(t=>t.id===id)?.title).filter(Boolean).join(' · ')||'No music')}</p>
    ${button('open','Open highlight',false,'data-id="'+esc(h.id)+'"')}</article>`).join('')}</div>
    ${shows.length?'':'<p>Choose people or pets, dates and music. Only approved highlights appear in the album and on TV.</p>'}`;
 }
 function fitLength(form){
  const {minutes,fitMusic}=form.elements;
  if(fitMusic.checked&&!minutes.validity.valid)minutes.value=minutes.defaultValue;
  minutes.disabled=fitMusic.checked;
 }
 function trackSelection(){
  const box=$('#hl-tracks');
  box.innerHTML=playlist.map((id,i)=>`<li><span>${esc(audioLabel(library.find(t=>t.id===id)))}</span>
   ${button('earlier','Move up',false,'data-index="'+i+'"'+(!i?' disabled':''))}
   ${button('later','Move down',false,'data-index="'+i+'"'+(i===playlist.length-1?' disabled':''))}
   ${button('drop','Remove track',false,'data-index="'+i+'"')}</li>`).join('');
  const input=$('#hl-form').elements.fitMusic;
  if(!playlist.length)input.checked=false;
  input.disabled=!playlist.length;
  fitLength(input.form);
  $('#hl-total').textContent=playlist.length?'Music length'+' · '+trackTime(playlist.reduce((a,id)=>a+library.find(t=>t.id===id).seconds,0)):'';
  if(library.length)$('#hl-add-track').disabled=playlist.length>=10;
 }
 const occasions=[['','Any occasion'],['newyear','New Year'],['christmas','Christmas'],['holidays','New Year and Christmas'],
  ['birthday','Birthday'],['trips','Trips'],['events','Selected events only']];
 function events(){
  const form=$('#hl-form'),q=form.elements.search.value.toLocaleLowerCase().trim();
  const rows=options.events.filter(e=>eventIds.has(e.id)||((!form.elements.from.value||e.end>=form.elements.from.value)&&
   (!form.elements.to.value||e.start<=form.elements.to.value)&&[e.title,e.titleUk,e.start].join(' ').toLocaleLowerCase().includes(q)));
  $('#hl-event-count').textContent=String(eventIds.size);
  $('#hl-events').innerHTML=rows.map(e=>tick('event',[fmt(e.start),title(e),itemWords(e.photos,e.videos)].filter(Boolean).join(' · '),eventIds.has(e.id),e.id)).join('')||'<p>No matching events</p>';
 }
 function editor(h){
  clearTimeout(timer);
  const x=h||{people:[],minutes:3,secondsPerPhoto:5,ageCaptions:true,zoom:true,yearCards:true,tracks:[],events:[]};
  eventIds=new Set(x.events.filter(id=>options.events.some(e=>e.id===id)));
  playlist=x.tracks.filter(id=>library.some(t=>t.id===id));
  screen.innerHTML=`<div class="hl-bar">${heading(h?'Edit highlight':'New highlight')}${button('cancel-edit','Cancel')}</div>
   <p class="hl-audience">${esc(audience(h))}</p>
   <form id="hl-form">
    <fieldset class="hl-box"><legend>People and pets</legend>
     <div class="hl-choices">${options.people.map(m=>tick('person',m.name,x.people.includes(m.id),m.id)).join('')}</div>
     <label>In each photo<select name="together">${option('any','Any of them',x.together?'all':'any')}${option('all','All together',x.together?'all':'any')}</select></label>
    </fieldset>
    <fieldset class="hl-box"><legend>Dates and occasions</legend>
     <div class="hl-grid">${field('from','From date',x.from||'','type="date"')}${field('to','Until date',x.to||'','type="date"')}
     <label>Occasion<select name="occasion">${occasions.map(([v,l])=>option(v,l,x.occasion)).join('')}</select></label></div>
     <p class="muted">Leave dates empty to use the whole album. A birthday needs one person with a birthday in Family.</p>
     <details id="hl-include" ${x.events.length||x.occasion==='events'?'open':''}><summary>Include events · <span id="hl-event-count"></span></summary>
      <label>Find events<input type="search" name="search"></label><div id="hl-events"></div></details>
    </fieldset>
    <fieldset class="hl-box"><legend>Music</legend>
     ${library.length?`<div class="hl-bar"><label>Choose a track<select name="song">${library.map(t=>option(t.id,audioLabel(t))).join('')}</select></label>
      ${button('add-track','Add to playlist',false,'id="hl-add-track"')}</div>`:'<p class="muted">Add tracks in Music, then edit this highlight to choose them.</p>'}
     <ol id="hl-tracks"></ol><p id="hl-total"></p>
     <label>When music ends<select name="musicEnd">${option('loop','Repeat music',x.musicEnd)}${option('once','Play once, then silence',x.musicEnd)}</select></label>
    </fieldset>
    <fieldset class="hl-box"><legend>Length and playback</legend>
     <div class="hl-grid">${field('minutes','Minutes',x.minutes,'type="number" min="0.5" max="60" step="any" required')}
      ${field('secondsPerPhoto','Seconds per photo',x.secondsPerPhoto,'type="number" min="2" max="20" required')}</div>
     <div class="hl-choices">${tick('fitMusic','Fit to music',x.fitMusic)}${tick('ageCaptions','Show age',x.ageCaptions)}
      ${tick('zoom','Slow zoom',x.zoom)}${tick('yearCards','Year cards',x.yearCards)}</div>
     <p class="muted">A video plays for up to 10 seconds, without its sound when the highlight has music.</p>
    </fieldset>
    <div class="hl-box hl-grid">${field('title','Title in English',x.title||'','maxlength="120"')}
     ${field('titleUk','Title in Ukrainian',x.titleUk||'','maxlength="120"')}</div>
    <div class="hl-bar"><button class="primary" type="submit">${h?'Save changes':'Build highlight'}</button>${button('cancel-edit','Cancel')}</div>
   </form>`;
  trackSelection();events();top();
 }
 function settings(form){
  const f=form.elements,values=new FormData(form);
  return {people:values.getAll('person'),together:f.together.value==='all',from:f.from.value,to:f.to.value,
   occasion:f.occasion.value,events:Array.from(eventIds),title:f.title.value.trim(),titleUk:f.titleUk.value.trim(),
   tracks:playlist,minutes:Number(f.minutes.value),secondsPerPhoto:Number(f.secondsPerPhoto.value),fitMusic:f.fitMusic.checked,
   musicEnd:f.musicEnd.value,zoom:f.zoom.checked,ageCaptions:f.ageCaptions.checked,yearCards:f.yearCards.checked};
 }

 function summary(h){
  const s=h.summary;
  if(h.fitMusic&&s.found&&!s.used&&s.musicSeconds<h.timing.title+h.timing.end+(h.yearCards?h.timing.year:0)+h.timing.photo){
   return `<div class="hl-box hl-result">
    <strong>Music is too short for the first photo</strong>
    <p>Music length · ${trackTime(s.musicSeconds)}</p>
    <p>Add a longer track or turn off Fit to music in the editor.</p></div>`;
  }
  const verdict={none:'No matching photos',few:'Fewer photos than planned',many:'Best photos selected',ok:'Enough photos'};
  return `<div class="hl-box hl-result">
   <strong>${verdict[s.verdict]}</strong>
   <p>Found · ${s.found} · Selected · ${s.used} / ${s.needed} · Show length · ${trackTime(s.seconds)}</p>
   ${s.verdict==='few'||s.verdict==='none'?'<p>Try a shorter show, longer photo times, a wider date range or fewer conditions.</p>':''}
   ${s.musicSeconds?`<p>Music length · ${trackTime(s.musicSeconds)} · ${h.musicEnd==='loop'?'Repeat music':'Play once, then silence'}</p>
   ${Math.abs(s.musicSeconds-s.seconds)>=1?'<p>Lengths differ. Edit the highlight to repeat the music, play it once, fit to music or change tracks.</p>':''}`:''}
   </div>`;
 }
 function itemCard(item,i,coverId,count){
  const cover=coverId===item.photo;
  return `<article class="hl-box hl-item" data-pos="${i}" draggable="true">
   <button class="hl-image" type="button" data-hl="play-item" aria-label="${item.media?'Watch from this video':'Watch from this photo'}"><img src="${esc(item.thumb)}" draggable="false" loading="lazy" alt="">${mark(item)}</button>
   <p class="muted">${i+1} · ${esc([fmt(item.date),Locale.content(item.place||'')].filter(Boolean).join(' · '))}</p>
   <div class="hl-controls">
    ${button('choices','Replace')}${button(item.pinned?'unpin':'pin',item.pinned?'Unpin':'Pin')}
    ${button('cover',cover?'Cover':'Set cover',false,cover?'disabled':'')}
    ${button('remove','Remove')}</div>
   <div class="hl-controls">${button('left','←',false,'aria-label="Move earlier"'+(!i?' disabled':''))}
    ${button('right','→',false,'aria-label="Move later"'+(i===count-1?' disabled':''))}</div>
   <div class="hl-other" hidden></div></article>`;
 }
 // While a video is made: which stage, how far, and about how long is left (from the progress seen on this page,
 // so the album computer's clock does not matter).
 let pace=null;
 function stageText(r){
  if(r.state==='queued')return 'Waiting to start';
  if(r.stage==='photos')return r.steps?`Preparing photos · ${Number(r.step)||0}/${Number(r.steps)}`:'Preparing photos';
  return {waiting:'Waiting for new photos and videos',video:'Making the video',music:'Adding music',finish:'Finishing the file'}[r.stage]||'';
 }
 function timeLeft(r){
  const p=Number(r.progress)||0,now=Date.now();
  if(!pace||pace.started!==r.started||p<pace.p)pace={started:r.started,t:now,p};
  const gained=p-pace.p,spent=(now-pace.t)/1000;
  if(gained<0.02||spent<5)return '';
  const left=spent*(1-p)/gained;
  return left<60?'Less than a minute left':'About '+Math.max(1,Math.round(left/60))+' min left';
 }
 function exportProgress(r){
  return `<span class="hl-stage">${esc(stageText(r))}</span><progress max="1" value="${Number(r.progress)||0}"></progress>
     <span class="hl-percent">${Math.round((r.progress||0)*100)}%</span><span class="hl-left muted">${esc(timeLeft(r))}</span>`;
 }
 function exportSection(h){
  const render=h.render||{},busy=['running','queued'].includes(render.state);
  const eligible=h.state==='approved'&&!h.pending&&!h.rebuild&&h.items.length;
  return `<section class="hl-box" id="hl-export"><h4>Video</h4>
   ${!busy&&!eligible?'<p class="muted">Approve the current selection to make a video.</p>':''}
   ${render.state==='failed'&&render.error?`<p class="hl-error" role="status">${esc(Locale.error(render.error))}</p>`:''}
   ${render.state==='stale'?'<p class="hl-error" role="status">The photos of this highlight changed while or after the video was made, for example a photo was hidden or the selection was approved again. Make the video again.</p>':''}
   ${render.state==='done'&&render.skipped?`<p class="muted" role="status">${Number(render.skipped)===1?'1 photo could not be read and was left out of the video.':Number(render.skipped)+' photos could not be read and were left out of the video.'}</p>`:''}
   <div class="hl-bar">${labels[render.state]?`<strong>${labels[render.state]}</strong>`:''}
    ${busy?`${exportProgress(render)}${button('stop','Stop export')}`:
     `<label>Resolution<select id="hl-resolution">${option('1080p','1080p',render.quality)}${option('4k','4K',render.quality)}</select></label>
     ${button('render','Make video',false,eligible?'':'disabled')}
     ${render.download?`<a href="${base}/${encodeURIComponent(h.id)}/video" download>Download video</a>`:''}
     ${render.state==='done'&&render.download&&h.state==='approved'?'<p class="muted hl-ready">The video is ready: download it, or watch the highlight on the TV.</p>':''}
     ${render.bytes||render.state==='done'||render.state==='stale'?button('delete-video','Delete video'):''}`}
   </div>${busy?'':'<p class="muted">4K needs about 2 GB of free memory on the album computer.</p>'}</section>`;
 }
 function poll(h){
  clearTimeout(timer);
  if(!['running','queued'].includes(h.render?.state))return;
  const id=visit;
  timer=setTimeout(async()=>{
   if(id!==visit||h!==current||!$('#hl-export'))return;
   if(working){poll(h);return}
   try{
    const next=await get('/'+h.id);
    if(id!==visit||h!==current||!$('#hl-export'))return;
    if(next.revision!==h.revision){message('This highlight changed. Open it again to see the latest version.',true);return}
    if(working){poll(h);return}
    const sameState=h.render.state===next.render.state;
    h.render=next.render;
    if(sameState){
     // Keep the focused Stop button in place while the progress changes.
     const r=h.render;
     $('#hl-export progress').value=Number(r.progress)||0;
     $('#hl-export .hl-percent').textContent=Math.round((r.progress||0)*100)+'%';
     $('#hl-export .hl-stage').textContent=stageText(r);
     $('#hl-export .hl-left').textContent=timeLeft(r);
    }else{
     if(next.render.state==='done')toast('Video ready');
     if(next.render.state==='failed')toast('Video failed');
     $('#hl-status').textContent=tag(h);
     $('#hl-export').outerHTML=exportSection(h);
    }
    poll(h);
   }catch(e){if(id===visit&&!isAbortError(e)){message(e.message,true);poll(h)}}
  },2500);
 }
 function show(h){
  current=h;preview=null;
  const cover=h.items.some(p=>p.photo===h.cover)?h.cover:h.items[0]?.photo;
  screen.innerHTML=`<div class="hl-bar">${back()}${button('edit','Edit highlight')}${button('delete','Delete highlight')}</div>
    ${heading(title(h))}
    <div class="hl-visibility">
     <p id="hl-status" role="status">${tag(h)}</p>
     <p class="hl-audience">${esc(audience(h))}</p>
     <div class="hl-bar">
      ${h.state==='draft'||h.pending?button('approve','Approve for the album and TV',true,h.rebuild||!h.items.length?'disabled':''):''}
      ${h.state==='approved'?button('unpublish','Hide from the family'):''}
      ${button('undo',undoLabel(h),false,h.undo?'':'disabled')}
     </div>
     ${h.undo?'':'<p class="muted">You can undo the next edit to this highlight.</p>'}
    </div>
    ${h.rebuild?'<p>Settings changed. Refresh the selection before approving.</p>':summary(h)}
    <div class="hl-bar">
     ${button('play','Watch',false,h.items.length?'':'disabled')}${button('refresh','Refresh selection',h.rebuild)}
     ${h.pending?button('discard','Discard changes'):''}
    </div>
    <div id="hl-proposal"></div>
    ${exportSection(h)}
    <p>Drag photos or use the arrows to reorder. Pin a photo to keep it on refresh.</p>
    <div class="hl-list hl-film">${h.items.map((item,i)=>itemCard(item,i,cover,h.items.length)).join('')}</div>
    ${h.excluded?.length?`<p>Left out · ${h.excluded.length} ${button('restore','Allow the last removed photo on refresh')}</p>`:''}`;
  poll(h);
 }
 function showPreview(result){
  preview=result;
  const added=new Set(result.diff.added),removed=new Set(result.diff.removed);
  $('#hl-proposal').innerHTML=`<div class="hl-box">${heading('Review new selection')}${summary(result.proposal)}
   <h4>Added · ${added.size}</h4>${strip(result.proposal.items.filter(p=>added.has(p.photo)))}
   <h4>Removed · ${removed.size}</h4>${strip(current.items.filter(p=>removed.has(p.photo)))}
   <p>The new order follows photo dates. Check the selection before applying.</p>
   ${strip(result.proposal.items)}
   <div class="hl-bar">${button('apply','Apply selection',true)}${button('cancel-preview','Cancel')}</div></div>`;
  $('#hl-proposal').scrollIntoView({block:'nearest'});
 }
 async function write(id,tail,body={},keepPosition=false){
  const h=current;
  const reply=await api(base+'/'+h.id+tail,{...body,revision:h.revision});
  if(visit!==id||h!==current)return;
  if(tail==='/delete'){const list=await get('');if(visit===id){listView(list.highlights);top()}return}
  if(body.preview){showPreview(reply);return}
  const next=reply.id?reply:await get('/'+h.id);
  if(visit!==id||h!==current)return;
  show(next);
  if(tail==='/undo')toast('Change undone');
  else if(tail.startsWith('/render'))toast(tail==='/render'?'Video started':'Changes saved');
  else if(next.undo&&next.revision!==h.revision)toast(tail==='/unpublish'?'Hidden from the family':'Changes saved',undoLabel(next),()=>{
   if(visit===id&&current===next&&!$('#hl-form'))run(session=>undo(session,next));
  });
  else toast('Changes saved');
  if(!keepPosition)top();
 }
 async function undo(id,h){
  const hint={unpublish:'The last approved version will be visible to the family in the album and on TV again.',
   approve:'The highlight will become a private draft and leave the album and TV.',
   reapprove:'The album and TV will show the previous approved version.'}[h.undo];
  if(hint&&!await askAdmin('highlights',title(h),undoLabel(h),hint))return;
  if(id===visit&&current===h)return write(id,'/undo');
 }
 async function act(id,b){
  const action=b.dataset.hl;
  if(action==='list'||(action==='cancel-edit'&&!current)){
   const list=await get('');
   if(visit===id){listView(list.highlights);top()}
   return;
  }
  if(action==='new'||action==='edit'){
   if(!options){
    const result=await get('/options');
    if(visit!==id)return;
    options=result;
   }
   editor(current);return;
  }
  if(action==='open'){
   const [result,opts]=await Promise.all([get('/'+b.dataset.id),options||get('/options')]);
   if(visit===id){options=opts;show(result);top()}
   return;
  }
  if(['add-track','earlier','later','drop'].includes(action)){
   const n=Number(b.dataset.index);
   if(action==='add-track')playlist.push($('#hl-form').elements.song.value);
   else if(action==='drop')playlist.splice(n,1);
   else playlist.splice(n+(action==='earlier'?-1:1),0,playlist.splice(n,1)[0]);
   trackSelection();return;
  }
  const h=current,card=b.closest('[data-pos]'),index=Number(card?.dataset.pos),item=h?.items[index];
  if(!h)return;
  if(action==='cancel-edit'){show(h);top();return}
  if(action==='refresh')return write(id,'/build',{preview:true});
  if(action==='cancel-preview'){preview=null;$('#hl-proposal').replaceChildren();return}
  if(action==='apply')return write(id,'/build',{ticket:preview.ticket});
  if(action==='approve')return write(id,'/approve');
  if(action==='undo')return undo(id,h);
  if(action==='unpublish'){
   const hint='This highlight will leave the album and TV immediately. A finished video stays available to administrators.';
   if(await askAdmin('highlights',title(h),b.textContent,hint)&&id===visit&&current===h)return write(id,'/unpublish');
   return;
  }
  if(action==='render'){b.disabled=true;b.textContent='Starting…';pace=null;return write(id,'/render',{quality:$('#hl-resolution').value},true)}
  if(action==='stop')return write(id,'/render/stop',{},true);
  if(action==='delete'||action==='discard'||action==='delete-video'){
   const hint=action==='discard'?'The last approved version will replace these edits.':
    action==='delete'?'The highlight and its video will be deleted. Your photos and music will stay.':'The highlight and its photos will stay.';
   if(await askAdmin('highlights',title(h),b.textContent,hint,{danger:true})&&id===visit)
    return write(id,action==='delete-video'?'/render/delete':'/'+action);
   return;
  }
  if(action==='play'||action==='play-item'){
   window.HighlightPlayer.open(h,{admin:true,tracks:library,start:item?.photo,member:key=>options.people.find(p=>p.id===key)?.name||''});
   return;
  }
  if(action==='restore')return write(id,'/items',{action,photo:h.excluded[h.excluded.length-1]},true);
  if(!item)return;
  if(action==='choices'){
   const box=card.querySelector('.hl-other');
   if(!box.hidden){box.hidden=true;return}
   const data=await get('/'+h.id+'/alternatives?limit=5&photo='+encodeURIComponent(item.photo));
   if(id!==visit||!card.isConnected)return;
   box.innerHTML=data.alternatives.map(p=>`<button type="button" data-hl="replace" data-with="${esc(p.photo)}">
    <img alt="" src="${esc(p.thumb)}">${esc(fmt(p.date)||'Replace')}${mark(p)}</button>`).join('')||'<p>No alternatives in this event or year.</p>';
   box.hidden=false;box.scrollIntoView({block:'nearest'});return;
  }
  if(action==='left'||action==='right')return write(id,'/items',{action:'move',photo:item.photo,to:index+(action==='left'?-1:1)},true);
  return write(id,'/items',{action,photo:item.photo,with:b.dataset.with},true);
 }
 screen.addEventListener('submit',e=>{
  e.preventDefault();
  const body=settings(e.target);
  run(async id=>{
   if(current)return write(id,'',body);
   const h=await api(base,body);
   if(id===visit){show(h);top()}
  });
 });
 screen.addEventListener('input',e=>{
  const f=e.target;
  if(f.name==='fitMusic')fitLength(f.form);
  if(f.name==='occasion'&&f.value==='events')$('#hl-include').open=true;
  if(['from','to','search'].includes(f.name))events();
  if(f.name==='event'){
   if(f.checked)eventIds.add(f.value);else eventIds.delete(f.value);
   $('#hl-event-count').textContent=String(eventIds.size);
  }
 });
 screen.addEventListener('click',e=>{
  const b=e.target.closest('[data-hl]');
  if(b)run(id=>act(id,b));
 });
 screen.addEventListener('dragstart',e=>{
  const row=e.target.closest('[data-pos]');
  if(!row||working)return;
  drag=current.items[Number(row.dataset.pos)].photo;
  e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','photo');
 });
 screen.addEventListener('dragover',e=>{if(drag&&e.target.closest('[data-pos]'))e.preventDefault()});
 screen.addEventListener('drop',e=>{
  const row=e.target.closest('[data-pos]'),photo=drag;
  if(!row||!photo)return;
  e.preventDefault();drag=null;
  run(id=>write(id,'/items',{action:'move',photo,to:Number(row.dataset.pos)},true));
 });
 screen.addEventListener('dragend',()=>{drag=null});
 return {reset,load};
})();
