/* TV view of the family album. Read-only. Driven by arrows, OK (Enter) and Back.
   Shows only what the album shows: removed events and hidden photos are left out. */
(function(root){
 'use strict';

 // ---- Pure logic (tested in test_tv.cjs) ----
 const node=typeof module==='object'&&module.exports;
 let family=node?require('./family-filter.js'):root.FamilyFilter;
 const album=node?require('./album-core.js'):root.AlbumCore;
 function visibleEvents(events,edits,{people=[],mode='any',trips=false}={}){
  const out=[];
  for(const source of events||[]){
   const e=Object.assign({},source,(edits||{})[source.id]||{});
   if(e.deleted||(trips&&e.kind!=='trip'))continue;
   // Filter before choosing the series tile. A different frame may match
   // even when the chosen cover is hidden or shows someone else.
   const matches=people.length?family.visible(e,people,mode):family.unhidden(e);
   if(!matches.length)continue;
   const photos=album.stackTiles(matches,e.stacks||[]).map(tile=>tile.photo);
   const cover=photos.find(p=>p.id===e.cover)||photos[0];
   out.push(Object.assign(e,{photos,coverPhoto:cover}));
  }
  return out.sort((a,b)=>{
   const sa=String(a.start||''),sb=String(b.start||'');
   if(!sa&&!sb)return 0;
   if(!sa)return 1;
   if(!sb)return -1;
   return sa<sb?1:sa>sb?-1:0;
  });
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
 function dateRange(start,end,locale,precision){
  const s=String(start||'').trim(),e=String(end||start||'').trim();
  const prec=precision||album.datePrecision(s);
  if(prec==='unknown'||!s)return '';
  if(prec==='year'||/^\d{4}$/.test(s)){
   const sy=s.slice(0,4),ey=e.slice(0,4);
   return ey&&ey!==sy?sy+' – '+ey:sy;
  }
  const day=str=>new Date(str.slice(0,10)+'T12:00:00');
  const full={day:'numeric',month:'long',year:'numeric'},a=day(s),b=day(e||s);
  if(Number.isNaN(a.getTime()))return '';
  if(s.slice(0,10)===(e||s).slice(0,10)||Number.isNaN(b.getTime()))return a.toLocaleDateString(locale,full);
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

 const ALL='*';
 const state={years:[],strip:0,year:null,events:[],eventIndex:0,zone:'years',cache:new Map(),loadedAt:0,loadToken:0,
              trips:false,people:[],mode:'any',tool:1,loading:false,error:false,previousYear:null,settings:null};
 const player={open:false,events:[],e:0,p:0,paused:false,timer:0,front:'a',token:0};

 async function getJSON(url){const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error(url+' '+r.status);return r.json()}
 async function loadYears(token){
  const [library,settings]=await Promise.all([getJSON('/api/library'),getJSON('/api/settings')]);
  if(token!==state.loadToken)return;
  state.settings=settings;
  family=root.FamilyFilter.fromSettings(settings);
  root.SiteSettings.apply(document,settings);
  const ids=new Set(family.all());
  state.people=state.people.filter(id=>ids.has(id));
  if(!state.people.length)state.mode='any';
  state.tool=Math.min(state.tool,family.members.length+3);
  state.years=album.sortYears((library.years||[]).filter(y=>y.photos>0));state.loadedAt=Date.now();state.cache.clear();
 }
 // Cache raw year data so changing a person can bring other photos back.
 // One edits snapshot applies to the whole result, including across years.
 async function loadEvents(year,token){
  const entries=year===ALL?state.years:state.years.filter(y=>y.year===year);
  const missing=entries.filter(y=>!state.cache.has(y.year));
  async function worker(){
   while(missing.length&&state.loadToken===token){
    const y=missing.shift(),data=await getJSON(y.url);
    if(state.loadToken===token)state.cache.set(y.year,data.events);
   }
  }
  const [updates]=await Promise.all([getJSON('/api/album-edits'),worker(),worker(),worker()]);
  if(token!==state.loadToken)return [];
  if(!updates.edits)throw Error('Missing album edits');
  return visibleEvents(entries.flatMap(y=>state.cache.get(y.year)),updates.edits,state);
 }

 function renderFilters(){
  const buttons=[['view','All events',!state.trips],['view','Trips',state.trips],
   ['reset','Everyone',!state.people.length],
   ...family.members.map(m=>['person',m.label,state.people.includes(m.id)]),
   ['mode',state.mode==='all'?'Only together':'Any selected',state.mode==='all']];
  $('filters').innerHTML='<button class="filter refresh" data-tool="-1">↻ Refresh</button>'+buttons.map(([kind,label,on],i)=>
   `<button class="filter ${kind}" data-tool="${i}" aria-pressed="${on}">${esc(label)}</button>`).join('');
 }
 function changeFilter(index){
  state.tool=index;state.zone='filters';
  if(index===-1){start();return}
  let year=state.year;
  if(index<2){
   const trips=index===1;
   if(trips!==state.trips){
    if(trips)state.previousYear=year;
    year=trips?ALL:state.previousYear;
    state.trips=trips;
   }
  }else if(index===2){
   state.people=[];state.mode='any';
  }else if(index===family.members.length+3){
   if(!state.people.length)state.people=family.all();
   state.mode=state.mode==='any'?'all':'any';
  }else{
   const id=family.members[index-3].id;
   state.people=state.people.includes(id)?state.people.filter(p=>p!==id):[...state.people,id];
   if(!state.people.length)state.mode='any';
  }
  renderFilters();
  state.strip=stripFor(year);selectYear(year,true);paintFocus();
 }
 function stripFor(year){return year===ALL?1:state.years.findIndex(y=>y.year===year)+2}
 function yearAt(i){return i===1?ALL:state.years[i-2].year}
 function yearTitle(year){return album.yearLabel(year,state.settings,document.documentElement.lang||'en')}
 function renderYears(){
  $('years').innerHTML='<button class="year surprise" data-strip="0">★ Surprise me</button>'+
   '<button class="year" role="tab" data-strip="1">All years</button>'+
   state.years.map((y,i)=>`<button class="year" role="tab" data-strip="${i+2}">${esc(yearTitle(y.year))}</button>`).join('');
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
   const yr=String(e.start||'').slice(0,4);
   const line=[yr&&title.includes(yr)?'':dateRange(e.start,e.end,LOCALE,e.datePrecision),place].filter(Boolean).join(' · ');
   return `<button class="event" data-event="${i}"><img loading="lazy" decoding="async" src="${esc(c.preview||c.thumb||c.src)}" style="object-position:${coverPosition(c)}" alt=""><span class="count">${e.photos.length}</span><span class="meta"><h2>${esc(title)}</h2><p>${esc(line)}</p></span></button>`;
  }).join('');
  $('events').scrollTop=0;
  const photos=list.reduce((n,e)=>n+e.photos.length,0);
  const period=state.year===ALL?'All years':yearTitle(state.year);
  const kind=state.trips?'trip':'event';
  const names=family.members.filter(m=>state.people.includes(m.id)).map(m=>m.label);
  const who=names.length?' · '+(state.mode==='all'?'Only ':'')+names.join(state.mode==='all'?' + ':' or '):'';
  const count=list.length?`${list.length} ${kind}${list.length===1?'':'s'} · ${photos} photo${photos===1?'':'s'}`:
   `No matching ${kind}s. Try another year or choose Everyone.`;
  $('status').textContent=period+' · '+count+who;
 }
 function paintFocus(){
  document.querySelectorAll('.focus').forEach(n=>n.classList.remove('focus'));
  const selected=stripFor(state.year);
  for(const b of $('years').children){
   const on=Number(b.dataset.strip)===selected;
   b.classList.toggle('selected',on);
   if(b.hasAttribute('role'))b.setAttribute('aria-selected',String(on));
  }
  const tool=state.zone==='filters';
  $('guide').textContent=tool?(state.tool===-1?'OK to refresh people and photos':state.tool<2?'OK to change view · ▼ Years':
    state.mode==='all'?'Only these people together, no other tagged family members':'Match any selected person · Everyone clears the filter'):
    state.zone==='years'?`▲ Trips & people (${family.members.length})`:'▲ Years';
  const i=tool?state.tool:state.zone==='years'?state.strip:state.eventIndex;
  const active=$(state.zone).children[tool?i+1:i];
  if(active){active.classList.add('focus');active.scrollIntoView({block:'nearest',inline:'center',behavior:'smooth'})}
 }
 async function selectYear(year,immediate=false){
  const token=++state.loadToken;
  state.year=year;state.eventIndex=0;state.error=false;state.loading=true;
  state.events=[];$('events').replaceChildren();
  $('status').textContent=year===ALL?'Loading all years…':`Loading ${yearTitle(year)}…`;
  if(!immediate)await new Promise(resolve=>setTimeout(resolve,250));
  if(token!==state.loadToken)return false;
  if(Date.now()-state.loadedAt>STALE_MS){state.cache.clear();state.loadedAt=Date.now()}
  try{
   const events=await loadEvents(year,token);
   if(token!==state.loadToken)return false;
   state.events=events;renderEvents();paintFocus();return true;
  }catch(err){
   if(token===state.loadToken){
    state.error=true;
    $('status').textContent='Could not load the album. Check the home server and press OK on the year to retry.';
   }
   return false;
  }finally{if(token===state.loadToken)state.loading=false}
 }
 function columns(){return getComputedStyle($('events')).gridTemplateColumns.split(' ').length||4}

 function browseKey(key){
  if(!state.years.length){if(key==='ok')start();else if(key==='back')exitApp();return}
  if(state.zone==='filters'){
   if(key==='left'&&state.tool>-1)state.tool--;
   else if(key==='right'&&state.tool+2<$('filters').children.length)state.tool++;
   else if(key==='ok'){changeFilter(state.tool);return}
   else if(key==='back'||key==='down')state.zone='years';
  }else if(state.zone==='years'){
   const old=state.strip;
   if(key==='left'&&state.strip>0)state.strip--;
   else if(key==='right'&&state.strip<state.years.length+1)state.strip++;
   else if(key==='up')state.zone='filters';
   else if(key==='down'&&state.events.length)state.zone='events';
   else if(key==='ok'){
    if(state.strip===0){surprise();return}
    if(state.error)selectYear(state.year,true);
    else if(state.events.length)state.zone='events';
    else if(!state.loading)state.zone='filters';
   }else if(key==='back'){exitApp();return}
   if(old!==state.strip&&state.strip>0)selectYear(yearAt(state.strip));
  }else{
   if(key==='ok'){play(state.events,state.eventIndex,0);return}
   if(key==='back')state.zone='years';
   else{
    const next=moveInGrid(state.eventIndex,state.events.length,columns(),key);
    if(next==='up')state.zone='years';else state.eventIndex=next;
   }
   if(state.zone==='years')state.strip=stripFor(state.year);
  }
  paintFocus();
 }
 async function surprise(){
  if(!state.years.length||state.loading)return;
  // Preserve the original across-year surprise for unfiltered browsing.
  // With a filter, choose only from the events the viewer can see.
  if(!state.trips&&!state.people.length&&state.year!==ALL){
   const pool=state.years,total=pool.reduce((n,y)=>n+y.events,0);
   let pick=Math.random()*total,chosen=pool[0];
   for(const y of pool){pick-=y.events;if(pick<=0){chosen=y;break}}
   if(!await selectYear(chosen.year,true)||state.zone!=='years'||state.strip!==0)return;
  }
  if(!state.events.length)return;
  state.strip=stripFor(state.year);
  const good=state.events.map((e,i)=>e.photos.length>=5?i:-1).filter(i=>i>=0);
  state.eventIndex=good.length?good[Math.floor(Math.random()*good.length)]:Math.floor(Math.random()*state.events.length);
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
   const slideDate=dateRange(p.date||e.start,p.date||e.start,LOCALE,p.datePrecision||e.datePrecision);
   $('caption-text').textContent=[text(e.title)||'',slideDate].filter(Boolean).join(' · ');
   $('caption-count').textContent=`${player.p+1} / ${e.photos.length}`;
   $('caption').classList.add('show');
   if(withCard){
    const ey=String(e.start||'').slice(0,4);
    $('card-title').textContent=text(e.title)||'';$('card-date').textContent=ey&&(text(e.title)||'').includes(ey)?'':dateRange(e.start,e.end,LOCALE,e.datePrecision);$('card-place').textContent=text(e.place||'');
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
 $('filters').addEventListener('click',event=>{
  const b=event.target.closest('[data-tool]');if(b)changeFilter(+b.dataset.tool);
 });
 $('years').addEventListener('click',event=>{
  const b=event.target.closest('[data-strip]');if(!b)return;
  state.zone='years';state.strip=+b.dataset.strip;
  if(state.strip===0){paintFocus();surprise();return}
  selectYear(yearAt(state.strip),true);paintFocus();
 });
 $('events').addEventListener('click',event=>{
  const b=event.target.closest('[data-event]');if(!b)return;
  state.zone='events';state.eventIndex=+b.dataset.event;paintFocus();play(state.events,state.eventIndex,0);
 });
 $('events').addEventListener('wheel',event=>{$('events').scrollTop+=event.deltaY},{passive:true});
 $('player').addEventListener('click',event=>{const x=event.clientX/root.innerWidth;playerKey(x<.25?'left':x>.75?'right':'ok')});

 // Reload the public snapshot after the TV wakes or a viewer chooses Refresh.
 // Invalidate in-flight year requests before clearing anything on screen.
 async function start(){
  const token=++state.loadToken;
  state.loading=true;state.years=[];state.events=[];state.cache.clear();
  for(const id of ['events','years','filters'])$(id).replaceChildren();
  try{
   $('status').textContent='Loading the album…';
   await loadYears(token);
   if(token!==state.loadToken)return;
   renderYears();renderFilters();
   if(!state.years.length){state.loading=false;$('status').textContent='The album is empty.';return}
   const valid=y=>y===ALL||state.years.some(row=>row.year===y);
   const year=valid(state.year)?state.year:state.years[0].year;
   if(!valid(state.previousYear))state.previousYear=state.years[0].year;
   state.strip=stripFor(year);state.zone='years';
   await selectYear(year,true);paintFocus();
  }catch(err){if(token===state.loadToken)$('status').textContent='Could not reach the album. Check that the home server is on, then press OK.'}
 }
 function resume(){
  if(player.open)stop();
  start();
 }
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)resume()});
 root.addEventListener('pageshow',event=>{if(event.persisted)resume()});
 registerKeys();start();
})(typeof window==='undefined'?this:window);
