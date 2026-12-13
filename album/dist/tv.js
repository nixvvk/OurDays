/* TV view of the family album. Read-only. Driven by arrows, OK (Enter) and Back.
   Shows only what the album shows: removed events and hidden photos are left out. */
(function(root){
 'use strict';

 // ---- Pure logic (tested in test_tv.cjs) ----
 function visibleEvents(events,edits){
  const out=[];
  for(const source of events||[]){
   const e=Object.assign({},source,(edits||{})[source.id]||{});
   if(e.deleted)continue;
   const hidden=new Set(e.hiddenPhotos||[]);
   // Of a stack of similar photos the TV shows only the chosen one.
   const tucked=new Set();for(const s of e.stacks||[]){const ids=s.photos||[s.cover,s.alternate];if(!hidden.has(ids[0]))for(const id of ids.slice(1))tucked.add(id)}
   const photos=(e.photos||[]).filter(p=>!hidden.has(p.id)&&!tucked.has(p.id));
   if(!photos.length)continue;
   const cover=photos.find(p=>p.id===e.cover)||photos[0];
   out.push(Object.assign(e,{photos,coverPhoto:cover}));
  }
  return out.sort((a,b)=>a.start<b.start?1:a.start>b.start?-1:0);
 }
 // Grid movement. Returns the new index, or 'up' when leaving the grid from the first row.
 function moveInGrid(index,count,columns,key){
  if(!count)return 'up';
  if(key==='left')return index%columns?index-1:index;
  if(key==='right')return index%columns<columns-1&&index+1<count?index+1:index;
  if(key==='up')return index<columns?'up':index-columns;
  if(key==='down'){
   if(index+columns<count)return index+columns;
   const lastRow=Math.floor((count-1)/columns);
   return Math.floor(index/columns)<lastRow?count-1:index;
  }
  return index;
 }
 function dateRange(start,end,locale){
  const day=s=>new Date(s.slice(0,10)+'T12:00:00');
  const full={day:'numeric',month:'long',year:'numeric'},a=day(start),b=day(end||start);
  if(start.slice(0,10)===(end||start).slice(0,10))return a.toLocaleDateString(locale,full);
  const sameYear=a.getFullYear()===b.getFullYear(),sameMonth=sameYear&&a.getMonth()===b.getMonth();
  const first=a.toLocaleDateString(locale,sameMonth?{day:'numeric'}:sameYear?{day:'numeric',month:'long'}:full);
  return first+' – '+b.toLocaleDateString(locale,full);
 }
 function keyName(event){
  const code=event.keyCode,key=event.key;
  if(key==='ArrowLeft'||code===37)return 'left';
  if(key==='ArrowRight'||code===39)return 'right';
  if(key==='ArrowUp'||code===38)return 'up';
  if(key==='ArrowDown'||code===40)return 'down';
  if(key==='Enter'||code===13||key===' '||code===32)return 'ok';
  if(code===10009||key==='XF86Back'||key==='Escape'||key==='Backspace'||code===461)return 'back';
  if(code===10252||code===415||code===19||key==='MediaPlayPause')return 'playpause';
  return '';
 }
 const core={visibleEvents,moveInGrid,dateRange,keyName};
 if(typeof module==='object'&&module.exports){module.exports=core;return}
 root.TvCore=core;

 // ---- Page ----
 const $=id=>document.getElementById(id);
 const LOCALE='en-GB',SLIDE_MS=6000,CARD_MS=3500,STALE_MS=10*60*1000;
 const text=value=>String(value==null?'':value);   // album text is stored in English
 const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

 const state={years:[],strip:0,year:null,events:[],eventIndex:0,zone:'years',cache:new Map(),loadedAt:0,loadToken:0};
 const player={open:false,events:[],e:0,p:0,paused:false,timer:0,front:'a',token:0};

 async function getJSON(url){const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error(url+' '+r.status);return r.json()}
 async function loadYears(){
  const library=await getJSON('/api/library');
  state.years=(library.years||[]).filter(y=>y.photos>0);state.loadedAt=Date.now();state.cache.clear();
 }
 async function loadEvents(year){
  if(!state.cache.has(year)){
   const entry=state.years.find(y=>y.year===year);
   const [data,edits]=await Promise.all([getJSON(entry.url),getJSON('/api/album-edits').catch(()=>({edits:{}}))]);
   state.cache.set(year,visibleEvents(data.events,edits.edits));
  }
  return state.cache.get(year);
 }

 // Strip item 0 is "Surprise me"; items 1..n are years.
 function renderYears(){
  $('years').innerHTML='<button class="year surprise" data-strip="0">★ Surprise me</button>'+
   state.years.map((y,i)=>`<button class="year" role="tab" data-strip="${i+1}">${esc(y.year)}</button>`).join('');
 }
 // Covers are cropped to 4:3. Hold the crop where the faces are (the photo's focus), as the album page does; without a
 // focus a crop that cuts top and bottom leans to the upper part.
 function coverPosition(p){
  const shape=(Number(p.width)||4)/(Number(p.height)||3),frame=4/3,focus=Array.isArray(p.focus)?p.focus.map(Number):null;
  const hold=(at,part)=>part>=1?.5:Math.min(1,Math.max(0,(at-part/2)/(1-part)));
  const x=shape>frame&&focus?hold(focus[0],frame/shape):.5,y=shape>frame?.5:focus?hold(focus[1],shape/frame):.35;
  return `${(x*100).toFixed(1)}% ${(y*100).toFixed(1)}%`;
 }
 function renderEvents(){
  const list=state.events;
  $('events').innerHTML=list.map((e,i)=>{
   const c=e.coverPhoto,place=text(e.place||''),title=text(e.title)||'Untitled';
   // Archive titles often already carry their dates; do not repeat them underneath.
   const line=[title.includes(e.start.slice(0,4))?'':dateRange(e.start,e.end,LOCALE),place].filter(Boolean).join(' · ');
   return `<button class="event" data-event="${i}"><img loading="lazy" decoding="async" src="${esc(c.preview||c.thumb||c.src)}" style="object-position:${coverPosition(c)}" alt=""><span class="count">${e.photos.length}</span><span class="meta"><h2>${esc(title)}</h2><p>${esc(line)}</p></span></button>`;
  }).join('');
  $('events').scrollTop=0;
  const photos=list.reduce((n,e)=>n+e.photos.length,0);
  $('status').textContent=list.length?`${state.year} · ${list.length} ${list.length===1?'event':'events'} · ${photos} photos`:`Nothing to show for ${state.year}`;
 }
 function paintFocus(){
  document.querySelectorAll('.focus').forEach(n=>n.classList.remove('focus'));
  document.querySelectorAll('.year.selected').forEach(n=>n.classList.remove('selected'));
  const selected=state.years.findIndex(y=>y.year===state.year);
  if(selected>=0)$('years').children[selected+1].classList.add('selected');
  const node=state.zone==='years'?$('years').children[state.strip]:$('events').children[state.eventIndex];
  if(node){node.classList.add('focus');node.scrollIntoView({block:'nearest',inline:'center',behavior:'smooth'})}
 }
 let selectTimer=0;
 function selectYear(year,immediate){
  if(year===state.year&&state.events.length)return Promise.resolve();
  state.year=year;state.eventIndex=0;clearTimeout(selectTimer);
  if(Date.now()-state.loadedAt>STALE_MS){state.cache.clear();state.loadedAt=Date.now()}
  const token=++state.loadToken;
  return new Promise(resolve=>{
   selectTimer=setTimeout(async()=>{
    try{
     $('status').textContent=`Loading ${year}…`;
     const events=await loadEvents(year);
     if(token!==state.loadToken)return resolve();
     state.events=events;renderEvents();paintFocus();
    }catch(err){if(token===state.loadToken){state.events=[];$('events').innerHTML='';$('status').textContent='Could not load the album. Check that the home server is on, then press OK.'}}
    resolve();
   },immediate?0:250);
  });
 }
 function columns(){return getComputedStyle($('events')).gridTemplateColumns.split(' ').length||4}

 function browseKey(key){
  if(key==='ok'&&!state.events.length&&state.strip!==0){start();return}
  if(state.zone==='years'){
   if(key==='left'&&state.strip>0)state.strip--;
   else if(key==='right'&&state.strip<state.years.length)state.strip++;
   else if(key==='down'&&state.events.length){state.zone='events'}
   else if(key==='ok'){
    if(state.strip===0){surprise();return}
    if(state.events.length)state.zone='events';
   }
   else if(key==='back'){exitApp();return}
   if(state.zone==='years'&&state.strip>0&&(key==='left'||key==='right'))selectYear(state.years[state.strip-1].year);
  }else{
   if(key==='ok'){play(state.events,state.eventIndex,0);return}
   if(key==='back'){state.zone='years'}
   else{
    const next=moveInGrid(state.eventIndex,state.events.length,columns(),key);
    if(next==='up')state.zone='years';else state.eventIndex=next;
   }
   if(state.zone==='years'){const i=state.years.findIndex(y=>y.year===state.year);state.strip=i<0?0:i+1}
  }
  paintFocus();
 }
 async function surprise(){
  const pool=state.years;if(!pool.length)return;
  const total=pool.reduce((n,y)=>n+y.events,0);let pick=Math.random()*total,chosen=pool[0];
  for(const y of pool){pick-=y.events;if(pick<=0){chosen=y;break}}
  state.strip=state.years.indexOf(chosen)+1;
  await selectYear(chosen.year,true);
  if(!state.events.length)return;
  const good=state.events.map((e,i)=>e.photos.length>=5?i:-1).filter(i=>i>=0);
  state.eventIndex=good.length?good[Math.floor(Math.random()*good.length)]:0;
  state.zone='events';paintFocus();play(state.events,state.eventIndex,0);
 }

 // ---- Slideshow ----
 function play(events,eventIndex,photoIndex){
  Object.assign(player,{open:true,events,e:eventIndex,p:photoIndex,paused:false});
  $('browse').hidden=true;$('player').hidden=false;$('paused').hidden=true;
  for(const id of ['frame-a','frame-b']){$(id).classList.remove('show');$(id).removeAttribute('src')}
  keepAwake(true);show(true);
 }
 function stop(){
  player.open=false;player.token++;clearTimeout(player.timer);keepAwake(false);
  $('player').hidden=true;$('browse').hidden=false;
  state.eventIndex=Math.min(player.e,state.events.length-1);state.zone='events';paintFocus();
 }
 function show(withCard){
  const token=++player.token,e=player.events[player.e],p=e.photos[player.p];
  clearTimeout(player.timer);
  const next=$(player.front==='a'?'frame-b':'frame-a'),current=$(player.front==='a'?'frame-a':'frame-b');
  const reveal=()=>{
   if(token!==player.token)return;
   next.classList.add('show');current.classList.remove('show');player.front=player.front==='a'?'b':'a';
   $('caption-text').textContent=`${text(e.title)||''} · ${dateRange(p.date||e.start,p.date||e.start,LOCALE)}`;
   $('caption-count').textContent=`${player.p+1} / ${e.photos.length}`;
   $('caption').classList.add('show');
   if(withCard){
    $('card-title').textContent=text(e.title)||'';$('card-date').textContent=(text(e.title)||'').includes(e.start.slice(0,4))?'':dateRange(e.start,e.end,LOCALE);$('card-place').textContent=text(e.place||'');
    $('title-card').classList.add('show');setTimeout(()=>{if(token===player.token)$('title-card').classList.remove('show')},CARD_MS);
   }else $('title-card').classList.remove('show');
   preload(1);schedule(withCard?SLIDE_MS+1500:SLIDE_MS);
  };
  next.onload=reveal;
  next.onerror=()=>{if(token===player.token)step(1)};
  next.src=p.src||p.preview;
 }
 function schedule(ms){
  clearTimeout(player.timer);
  const bar=$('progress-bar');bar.style.transition='none';bar.style.width='0';
  if(player.paused)return;
  void bar.offsetWidth;bar.style.transition=`width ${ms}ms linear`;bar.style.width='100%';
  player.timer=setTimeout(()=>step(1),ms);
 }
 function position(delta){
  let e=player.e,p=player.p+delta;
  if(p>=player.events[e].photos.length){e++;p=0}
  else if(p<0){e--;if(e>=0)p=player.events[e].photos.length-1}
  return e<0||e>=player.events.length?null:{e,p};
 }
 function preload(delta){const at=position(delta);if(at){const photo=player.events[at.e].photos[at.p];new Image().src=photo.src||photo.preview}}
 function step(delta){
  const at=position(delta);
  if(!at){if(delta>0)stop();return}
  const newEvent=at.e!==player.e;player.e=at.e;player.p=at.p;show(newEvent&&delta>0);
 }
 function playerKey(key){
  if(key==='back'){stop();return}
  if(key==='right'){step(1);return}
  if(key==='left'){step(-1);return}
  if(key==='ok'||key==='playpause'){
   player.paused=!player.paused;$('paused').hidden=!player.paused;
   if(player.paused){clearTimeout(player.timer);const bar=$('progress-bar');bar.style.transition='none';bar.style.width='0'}else schedule(SLIDE_MS);
  }
 }

 // ---- TV integration (only inside a Samsung TV app; harmless elsewhere) ----
 function keepAwake(on){try{const w=root.webapis;if(w&&w.appcommon)w.appcommon.setScreenSaver(on?w.appcommon.AppCommonScreenSaverState.SCREEN_SAVER_OFF:w.appcommon.AppCommonScreenSaverState.SCREEN_SAVER_ON)}catch(e){}}
 function exitApp(){try{if(root.tizen)root.tizen.application.getCurrentApplication().exit()}catch(e){}}
 function registerKeys(){try{if(root.tizen)['MediaPlayPause','MediaPlay','MediaPause'].forEach(k=>root.tizen.tvinputdevice.registerKey(k))}catch(e){}}

 document.addEventListener('keydown',event=>{
  const key=keyName(event);if(!key)return;
  event.preventDefault();
  if(player.open)playerKey(key);else browseKey(key);
 });
 // Pointer and touch also work: TV browser cursor, laptop, tablet.
 $('years').addEventListener('click',event=>{
  const b=event.target.closest('[data-strip]');if(!b)return;
  state.zone='years';state.strip=+b.dataset.strip;
  if(state.strip===0){paintFocus();surprise();return}
  selectYear(state.years[state.strip-1].year,true);paintFocus();
 });
 $('events').addEventListener('click',event=>{
  const b=event.target.closest('[data-event]');if(!b)return;
  state.zone='events';state.eventIndex=+b.dataset.event;paintFocus();play(state.events,state.eventIndex,0);
 });
 $('events').addEventListener('wheel',event=>{$('events').scrollTop+=event.deltaY},{passive:true});
 $('player').addEventListener('click',event=>{const x=event.clientX/root.innerWidth;playerKey(x<.25?'left':x>.75?'right':'ok')});

 async function start(){
  try{
   $('status').textContent='Loading the album…';
   await loadYears();renderYears();
   if(!state.years.length){$('status').textContent='The album is empty.';return}
   state.strip=1;state.zone='years';state.events=[];state.year=null;
   await selectYear(state.years[0].year,true);paintFocus();
  }catch(err){$('status').textContent='Could not reach the album. Check that the home server is on, then press OK.'}
 }
 registerKeys();start();
})(typeof window==='undefined'?this:window);
