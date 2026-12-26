/* TV view of the family album. Read-only. Driven by arrows, OK (Enter) and Back.
   Shows only what the album shows: removed events and hidden photos are left out. */
(function(root){
 'use strict';

 // ---- Pure logic (tested in test_tv.cjs) ----
 const node=typeof module==='object'&&module.exports;
 let family=node?require('./family-filter.js'):root.FamilyFilter;
 const album=node?require('./album-core.js'):root.AlbumCore;
 const day=node?require('./on-this-day.js'):root.OnThisDay;
 function visibleEvents(events,edits,{people=[],mode='any',trips=false,prefs=null,filter=null}={}){
  const activeFilter=filter||family;
  const out=[];
  for(const source of events||[]){
   const edit=(edits||{})[source.id];
   const e=Object.assign({},source,edit||{});
   if(edit&&'place' in edit){e.placeSource='person';delete e.placeUk}
   if(edit&&'title' in edit&&edit.titleSource!=='auto'){e.titleSource='person';delete e.titleUk}
   if(e.deleted||e.shortTrip||(trips&&e.kind!=='trip'))continue;
   // Filter before choosing the series tile. A different frame may match
   // even when the chosen cover is hidden or shows someone else.
   const matches=mode==='groups'?activeFilter.visible(e,people,'groups',prefs):(people.length?activeFilter.visible(e,people,mode):activeFilter.unhidden(e));
   if(!matches.length)continue;
   const photos=album.stackTiles(matches,e.stacks||[]).map(tile=>tile.photo);
   const stacked=matches.length-photos.length;
   const cover=photos.find(p=>p.id===e.cover)||photos.find(p=>!album.isVideo(p))||photos[0];
   out.push(Object.assign(e,{photos,stacked,totalPhotos:matches.length,coverPhoto:cover}));
  }
  return out.sort((a,b)=>{
   const sa=String(a.start||''),sb=String(b.start||'');
   if(!sa&&!sb)return 0;
   if(!sa)return 1;
   if(!sb)return -1;
   return sa<sb?1:sa>sb?-1:0;
  });
 }
 // Pure remote navigation for the filter row and expandable group-members strip.
 // Down on a group opens its members; Up/Back returns to groups; Down from members moves to years so Down never traps focus.
 function stepFilterNav(nav,key,tools,memberCount){
  const next={zone:nav.zone,tool:nav.tool,openGroup:nav.openGroup||null,memberIndex:nav.memberIndex||0};
  if(next.zone==='filters'){
   const minTool=tools.length?-1:0,maxTool=tools.length-1;
   const current=next.tool>=0&&next.tool<tools.length?tools[next.tool]:null;
   if(key==='left'&&next.tool>minTool){next.tool--;next.openGroup=null}
   else if(key==='right'&&next.tool<maxTool){next.tool++;next.openGroup=null}
   else if(key==='down'){
    if(current&&current.kind==='group'){
     next.openGroup=current.group;
     next.zone='members';
     next.memberIndex=0;
    }else{
     next.openGroup=null;
     next.zone='years';
    }
   }else if(key==='back'){
    next.openGroup=null;
    next.zone='years';
   }
  }else if(next.zone==='members'){
   if(key==='left'&&next.memberIndex>0)next.memberIndex--;
   else if(key==='right'&&next.memberIndex+1<memberCount)next.memberIndex++;
   else if(key==='up'||key==='back'){next.openGroup=null;next.zone='filters'}
   else if(key==='down'){next.openGroup=null;next.zone='years'}
  }
  return next;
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
  if(code===412||key==='MediaRewind')return 'rewind';
  if(code===417||key==='MediaFastForward')return 'forward';
  if(code===10252||code===415||code===19||key==='MediaPlayPause')return 'playpause';
  return '';
 }
 function initialFocus(events){
  return {zone:events&&events.length?'events':'years',eventIndex:0};
 }
 function statusCounts(list,kind,uk=false){
  if(uk){
   if(!list.length)return kind==='trip'?'Поїздок немає. Виберіть інший рік або «Усі».':'Подій немає. Виберіть інший рік або «Усі».';
   const forms=kind==='trip'?['поїздка','поїздки','поїздок']:['подія','події','подій'];
   const form=new Intl.PluralRules('uk-UA').select(list.length);
   const extra=list.reduce((n,e)=>n+(e.stacked||0),0);
   return list.length+' '+forms[form==='one'?0:form==='few'?1:2]+' · '+album.itemWords(list.flatMap(e=>e.photos),'uk')+(extra?' · у стосах ще '+extra:'');
  }
  if(!list.length)return `No matching ${kind}s. Try another year or choose Everyone.`;
  const shown=list.reduce((n,e)=>n+e.photos.length,0);
  const stacked=list.reduce((n,e)=>n+(e.stacked||0),0);
  const head=`${list.length} ${kind}${list.length===1?'':'s'}`;
  if(stacked>0)return `${head} · ${shown} shown, ${stacked} in stacks`;
  return `${head} · ${album.itemWords(list.flatMap(e=>e.photos),'en')}`;
 }
 function cardBadge(event){
  const shown=event.photos.length,stacked=event.stacked||0;
  return stacked>0?`${shown} (+${stacked})`:String(shown);
 }
 function selectedLabel(names,mode,uk=false){
  if(!names.length)return '';
  const label=(mode==='all'?(uk?'Лише ':'Only '):'')+names.join(mode==='all'?' + ':uk?' або ':' or ');
  if(label.length<=34)return label;
  if(uk)return (mode==='all'?'Лише разом (':'Будь-хто з вибраних (')+names.length+')';
  return mode==='all'?'Together only ('+names.length+')':'Any selected ('+names.length+')';
 }
 function tvLanguage(request,saved,source){
  return [request,saved,source].find(v=>v==='en'||v==='uk')||'en';
 }
 function eventName(event,uk){
  if(uk&&event.titleSource!=='person'&&event.titleUk)return event.titleUk;
  return String(event.title||'');
 }
 function coverPosition(p,img){
  const box=img.getBoundingClientRect();
  const shape=(Number(p.width)||img.naturalWidth||4)/(Number(p.height)||img.naturalHeight||3);
  const frame=box.width&&box.height?box.width/box.height:16/9;
  const focus=Array.isArray(p.focus)?p.focus:album.coverFocus(img);
  const [x,y]=album.cropPosition(shape,frame,focus);
  return `${(x*100).toFixed(1)}% ${(y*100).toFixed(1)}%`;
 }
 // The first card of the Highlights row: this day in earlier years, for the people chosen in the filter.
 function memoryCard(data,filter,uk){
  const events=visibleEvents(data?.events,{},{...filter,trips:false});
  if(!events.length)return [];
  const years=[...new Set(events.map(e=>String(e.coverPhoto.date).slice(0,4)))].sort().reverse(),p=events[0].coverPhoto;
  return [{id:'on-this-day',events,title:day.heading(data.near,uk),line:years.slice(0,3).join(' · ')+(years.length>3?' …':''),coverThumb:p.thumb||p.preview||p.src}];
 }
 function translatePlace(value,uk,terms){
  const s=String(value||'');
  if(!uk||!s||!terms)return s;
  if(Object.prototype.hasOwnProperty.call(terms,s))return terms[s];
  return s.split(', ').map(p=>Object.prototype.hasOwnProperty.call(terms,p)?terms[p]:p).join(', ');
 }
 function eventPlace(event,uk,terms){
  if(!event)return '';
  if(event.placeSource==='person')return String(event.place||'');
  if(uk&&event.placeUk)return event.placeUk;
  return translatePlace(event.place||'',uk,terms);
 }
 function yearTabs(years){
  const list=(years||[]).map(y=>y.year);
  return list.length>1?['*',...list]:list;
 }
 function groupsGuide(count,uk=false){
  if(uk)return `▲ Поїздки й люди · групи (${count})`;
  return `▲ Trips & people (${count} ${count===1?'group':'groups'})`;
 }
 const core={translatePlace,eventPlace,yearTabs,groupsGuide,memoryCard,coverPosition,tvLanguage,eventName,selectedLabel,visibleEvents,moveInGrid,stepFilterNav,initialFocus,statusCounts,cardBadge,dateRange,keyName};
 if(typeof module==='object'&&module.exports){module.exports=core;return}
 root.TvCore=core;

 // ---- Page ----
 const $=id=>document.getElementById(id);
 const langKey='ourdays-tv-language';
 let preferred=new URLSearchParams(location.search).get('lang');
 let saved='';
 try{saved=safeStorage()?.getItem(langKey)}catch{}
 let uk=false,LOCALE='en-GB',GROUP_LABELS;
 const SLIDE_MS=6000,CARD_MS=3500,BROKEN_MS=4000,STALE_MS=10*60*1000;
 const t=(en,ua)=>uk?ua:en;
 function applyLanguage(settings){
  const lang=tvLanguage(preferred,saved,settings?.site.sourceLanguage);
  uk=lang==='uk';LOCALE=t('en-GB','uk-UA');document.documentElement.lang=lang;
  GROUP_LABELS=uk?{family:'Родина',relatives:'Родичі',friends:'Друзі',pets:'Улюбленці'}:
   {family:'Family',relatives:'Relatives',friends:'Friends',pets:'Pets'};
  for(const [id,en,ua] of [['browse','Family album','Родинний альбом'],['filters','View and people','Перегляд і люди'],
    ['group-members','People in group','Люди в групі'],['years','Years','Роки'],['events','Events','Події'],['player','Slideshow','Слайдшоу']])
   $(id)?.setAttribute('aria-label',t(en,ua));
  $('paused').textContent=t('Paused · OK, Enter or Space to resume','Пауза · OK, Enter або пробіл для продовження');
  document.querySelector('.hints').innerHTML=uk?
   '<span id="guide">▲ Поїздки й люди</span><span><b>◀ ▶ ▲ ▼</b> рух</span><span><b>OK</b> вибір</span><span><b>Back</b> назад</span>':
   '<span id="guide">▲ Trips &amp; people</span><span><b>◀ ▶ ▲ ▼</b> move</span><span><b>OK</b> select</span><span><b>Back</b> go back</span>';
  if(settings){
   family=root.FamilyFilter.fromSettings(settings);
   const labels=new Map(settings.members.map(m=>[m.id,m.name[lang]||m.name[settings.site.sourceLanguage]||Object.values(m.name).find(Boolean)||m.id]));
   for(const member of family.members)member.label=labels.get(member.id)||member.label;
   root.SiteSettings.apply(document,settings);
  }
 }
 const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function safeStorage(){try{return root.localStorage||null}catch{return null}}

 const ALL='*';
 const state={shows:[],showIndex:0,highlights:[],memories:null,years:[],strip:0,year:null,events:[],eventIndex:0,zone:'years',cache:new Map(),loadedAt:0,loadToken:0,
              trips:false,prefs:null,people:[],mode:'groups',openGroup:null,memberIndex:0,tool:1,loading:false,error:false,previousYear:null,settings:null};
 const videos=root.AlbumVideo,video=root.TvVideo;
 // `film`: the video on the screen that OK would play. `hold`: a video was played here. No timer runs, so the next slide waits for the person.
 const player={from:'events',open:false,events:[],e:0,p:0,paused:false,film:null,hold:false,timer:0,front:'a',token:0};

 function filterTools(){
  const groups=family.nonEmptyGroups();
  const chosen=new Set(state.people);
  const allOn=family.members.length>0&&family.members.every(m=>chosen.has(m.id));
  return [
   {kind:'view',label:t('All events','Усі події'),pressed:String(!state.trips)},
   {kind:'view',label:t('Trips','Поїздки'),pressed:String(state.trips)},
   {kind:'reset',label:t('Everyone','Усі'),pressed:String(allOn&&state.mode!=='all')},
   ...groups.map(g=>{
    const members=family.groupMembers(g),on=members.filter(m=>chosen.has(m.id)).length;
    const pressed=on===0?'false':on===members.length?'true':'mixed';
    const label=pressed==='mixed'?`${GROUP_LABELS[g]} (${on}/${members.length})`:GROUP_LABELS[g];
    return {kind:'group',group:g,label,pressed};
   }),
   {kind:'mode',label:state.mode==='groups'?t('By groups','За групами'):state.mode==='all'?t('Only together','Лише разом'):t('Only selected','Лише вибрані'),pressed:String(state.mode!=='groups')},
   {kind:'language',label:t('Українська','English'),pressed:'false'}
  ];
 }

 async function getJSON(url){const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error(url+' '+r.status);return r.json()}
 async function loadYears(token){
  const [library,settings]=await Promise.all([getJSON('/api/library'),getJSON('/api/settings')]);
  if(token!==state.loadToken)return;
  state.settings=settings;
  state.hasTrips=library.tripsUrl==='/api/library/trips';
  applyLanguage(settings);
  state.prefs=family.readPrefs(safeStorage());
  if(state.mode==='groups'){
   state.people=family.selectedFromPrefs(state.prefs);
  }else{
   const ids=new Set(family.all());
   state.people=state.people.filter(id=>ids.has(id));
   if(!state.people.length)state.mode='groups',state.people=family.selectedFromPrefs(state.prefs);
  }
  if(state.openGroup&&!family.groupMembers(state.openGroup).length){state.openGroup=null;if(state.zone==='members')state.zone='filters'}
  state.tool=Math.min(state.tool,filterTools().length-1);
  state.years=album.sortYears((library.years||[]).filter(y=>y.photos>0));state.loadedAt=Date.now();state.cache.clear();
 }
 // Cache raw year data so changing a person can bring other photos back.
 // One edits snapshot applies to the whole result, including across years.
 async function loadEvents(year,token){
  // The trip feed is a separate cache entry. A filtered set must never
  // substitute for a full year when the viewer switches back to All events.
  const entries=year===ALL&&state.trips&&state.hasTrips?
   [{year:'*trips',url:'/api/library/trips'}]:
   year===ALL?state.years:state.years.filter(y=>y.year===year);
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
  const tools=filterTools();
  $('filters').innerHTML='<button class="filter refresh" data-tool="-1">↻ '+t('Refresh','Оновити')+'</button>'+tools.map((t,i)=>
   `<button class="filter ${t.kind}${t.kind==='group'&&state.openGroup===t.group?' open':''}" data-tool="${i}" aria-pressed="${t.pressed}">${esc(t.label)}</button>`).join('');
  if(state.memories)renderHighlights();
  renderGroupMembers();
 }
 function renderGroupMembers(){
  const box=$('group-members');
  if(!box)return;
  const members=state.openGroup?family.groupMembers(state.openGroup):[];
  box.hidden=!members.length;
  if(!members.length){box.replaceChildren();return}
  state.memberIndex=Math.min(state.memberIndex,members.length-1);
  const chosen=new Set(state.people);
  box.innerHTML=`<span class="group-members-label">${esc(GROUP_LABELS[state.openGroup])}:</span>`+members.map((m,i)=>
   `<button class="filter person" data-member-index="${i}" data-member="${esc(m.id)}" aria-pressed="${chosen.has(m.id)}">${esc(m.label)}</button>`).join('');
 }
 function toggleGroupMember(index){
  const members=state.openGroup?family.groupMembers(state.openGroup):[];
  const member=members[index];
  if(!member)return;
  state.memberIndex=index;state.zone='members';
  if(state.mode==='groups'){
   state.prefs=family.toggleMember(member.id,state.prefs||family.defaultPrefs());
   family.writePrefs(state.prefs,safeStorage());
   state.people=family.selectedFromPrefs(state.prefs);
  }else{
   state.people=state.people.includes(member.id)?state.people.filter(p=>p!==member.id):[...state.people,member.id];
  }
  renderFilters();
  selectYear(state.year,true);paintFocus();
 }
 function changeFilter(index){
  const tools=filterTools();
  state.tool=index;state.zone='filters';
  if(index===-1){state.openGroup=null;start();return}
  const item=tools[index];
  if(!item)return;
  let year=state.year;
  if(item.kind==='language'){
   preferred=t('uk','en');
   try{safeStorage()?.setItem(langKey,preferred)}catch{}
   if(location.search.includes('lang=')){
    const url=new URL(location.href);url.searchParams.set('lang',preferred);
    try{history.replaceState(null,'',url.href)}catch{}
   }
   applyLanguage(state.settings);renderHighlights();
   renderFilters();renderYears();
   if(!state.years.length)$('status').textContent=t('The album is empty.','Альбом порожній.');
   else if(!state.loading&&!state.error)renderEvents();
   paintFocus();return;
  }
  if(item.kind==='view'){
   state.openGroup=null;
   const trips=index===1;
   if(trips!==state.trips){
    if(trips)state.previousYear=year;
    year=trips?(state.years.length>1?ALL:state.years[0]?.year||ALL):state.previousYear;
    state.trips=trips;
   }
  }else if(item.kind==='reset'){
   state.openGroup=null;
   state.mode='groups';
   state.prefs={excludedGroups:[],members:{}};
   family.writePrefs(state.prefs,safeStorage());
   state.people=family.all();
  }else if(item.kind==='mode'){
   state.openGroup=null;
   state.mode=state.mode==='groups'?'any':state.mode==='any'?'all':'groups';
   if(state.mode==='groups'){
    state.prefs=family.readPrefs(safeStorage());
    state.people=family.selectedFromPrefs(state.prefs);
   }else if(!state.people.length){
    state.people=family.all();
   }
  }else if(item.kind==='group'){
   if(state.mode==='groups'){
    state.prefs=family.toggleGroup(item.group,state.prefs||family.defaultPrefs());
    family.writePrefs(state.prefs,safeStorage());
    state.people=family.selectedFromPrefs(state.prefs);
   }else{
    const members=family.groupMembers(item.group),next=new Set(state.people);
    const allOn=members.every(m=>next.has(m.id));
    for(const m of members)allOn?next.delete(m.id):next.add(m.id);
    state.people=[...next];
   }
  }
  renderFilters();
  state.strip=stripFor(year);selectYear(year,true);paintFocus();
 }
 function hasAllYears(){return state.years.length>1}
 function stripFor(year){const tabs=yearTabs(state.years),idx=tabs.indexOf(year);return idx>=0?idx+1:1}
 function yearAt(i){const tabs=yearTabs(state.years);return tabs[i-1]??tabs[0]??ALL}
 function yearTitle(year){return album.yearLabel(year,state.settings,document.documentElement.lang||'en')}
 // Approved shows are independent of year, trip and person filters.
 let showGeneration=0,openGeneration=0,playingHighlight='';
 function renderHighlights(){
  const selected=state.shows[state.showIndex]?.id;
  state.shows=[...memoryCard(state.memories,{people:state.people,mode:state.mode,prefs:state.prefs},uk),...state.highlights];
  state.showIndex=Math.max(0,state.shows.findIndex(h=>h.id===selected));
  if(!state.shows.length&&state.zone==='highlights')state.zone='years';
  const row=$('highlights');
  row.hidden=!state.shows.length;
  row.innerHTML=state.shows.map((h,i)=>{
   const seconds=Math.round(h.seconds);
   const name=(uk&&h.titleUk)||h.title||h.titleUk||t('Highlights','Добірки');
   return `<button data-show="${i}" type="button">${h.coverThumb?`<img src="${esc(h.coverThumb)}" loading="lazy" alt="">`:''}
    <span><b>${esc(name)}</b><small>${h.events?esc(h.line):Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')}</small></span></button>`;
  }).join('');
  $('tv-highlights').hidden=row.hidden;
  $('tv-shows-label').textContent=state.highlights.length?t('Highlights','Добірки'):t('Memories','Спогади');
 }
 async function loadHighlights(){
  const generation=++showGeneration;
  let shows=[];
  const memories=day?.load().catch(()=>null);
  try{
   const result=await getJSON('/api/highlights?watch=1');
   if(generation!==showGeneration)return;
   shows=result.highlights.filter(h=>h.itemCount);
   root.HighlightPlayer?.watch?.(result.watch,loadHighlights);
  }catch{}
  if(generation!==showGeneration)return;
  state.memories=await memories||null;
  if(generation!==showGeneration)return;
  state.highlights=shows;
  renderHighlights();
  if(playingHighlight&&!shows.some(h=>h.id===playingHighlight)){
   openGeneration++;playingHighlight='';root.HighlightPlayer?.close();
  }
  if(!state.loading&&!player.open&&!root.HighlightPlayer?.isOpen())paintFocus();
 }
 async function watchHighlight(index,loop=false){
  const summary=state.shows[index];
  if(!summary)return;
  if(summary.events){state.zone='highlights';state.showIndex=index;play(summary.events,0,0,'highlights');return}
  const generation=++openGeneration;
  state.zone='highlights';state.showIndex=index;playingHighlight=summary.id;paintFocus();
  $('guide').textContent=t('Opening highlight…','Відкриваємо добірку…');
  try{
   const show=await getJSON('/api/highlights/'+encodeURIComponent(summary.id));
   if(generation!==openGeneration||state.zone!=='highlights'||document.hidden)return;
   if(!show.items?.length)throw Error();
   root.HighlightPlayer.open(show,{tv:true,loop,member:id=>family.members.find(m=>m.id===id)?.label||'',
    onClose:()=>{playingHighlight='';keepAwake(false);paintFocus()}});
   keepAwake(true);
  }catch{
   if(generation===openGeneration)$('guide').textContent=t('Show unavailable. Press Back to return.','Добірка недоступна. Натисніть Back для повернення.');
  }
 }
 function renderYears(){
  const tabs=yearTabs(state.years);
  $('years').innerHTML='<button class="year surprise" data-strip="0">★ '+t('Surprise me','Здивуй мене')+'</button>'+
   tabs.map((y,i)=>`<button class="year" role="tab" data-strip="${i+1}">${esc(y===ALL?t('All years','Усі роки'):yearTitle(y))}</button>`).join('');
 }
 function fitCovers(list){
  $('events').querySelectorAll('button.event img').forEach((img,i)=>{
   if(!list[i])return;
   const place=()=>{img.style.objectPosition=coverPosition(list[i].coverPhoto,img)};
   if(img.complete&&img.naturalWidth)place();else img.onload=place;
  });
 }
 function renderEvents(){
  const list=state.events;
  $('events').innerHTML=list.map((e,i)=>{
   const c=e.coverPhoto,place=eventPlace(e,uk,root.AlbumEnglish?.terms),title=eventName(e,uk)||t('Untitled','Без назви');
   // Archive titles often already carry their dates; do not repeat them underneath.
   const yr=String(e.start||'').slice(0,4);
   const line=[yr&&title.includes(yr)?'':dateRange(e.start,e.end,LOCALE,e.datePrecision),place].filter(Boolean).join(' · ');
   const badge=cardBadge(e);
   const badgeTitle=e.stacked>0?` title="${e.photos.length} ${t('shown','показано')}, ${e.stacked} ${t('in stacks','у стосах')}"`:'';
   const trip=e.separate?'<span class="trip-badge">'+t('Photo shoot','Фотосесія')+'</span>':e.kind==='trip'?'<span class="trip-badge">'+t('Trip','Поїздка')+'</span>':'';
   return `<button class="event" data-event="${i}"><img loading="lazy" decoding="async" src="${esc(c.preview||c.thumb||c.src)}" alt="">${trip}<span class="count"${badgeTitle}>${esc(badge)}</span><span class="meta"><h2>${esc(title)}</h2><p>${esc(line)}</p></span></button>`;
  }).join('');
  fitCovers(list);
  $('events').scrollTop=0;
  const period=state.year===ALL?t('All years','Усі роки'):yearTitle(state.year);
  const kind=state.trips?'trip':'event';
  const chosen=new Set(state.people);
  let who='',detail='';
  if(state.mode==='groups'){
   const groups=family.nonEmptyGroups(),parts=[];
   let allOn=true;
   for(const g of groups){
    const members=family.groupMembers(g),on=members.filter(m=>chosen.has(m.id)).length;
    if(on<members.length)allOn=false;
    if(on===members.length)parts.push(GROUP_LABELS[g]);
    else if(on>0)parts.push(`${GROUP_LABELS[g]} (${on}/${members.length})`);
   }
   who=allOn?'':' · '+(parts.length?parts.join(', '):t('No people groups','Жодної групи'));
  }else{
   const names=family.members.filter(m=>chosen.has(m.id)).map(m=>m.label);
   who=names.length?' · '+selectedLabel(names,state.mode,uk):'';
   if(names.length)detail=' · '+(state.mode==='all'?t('Only ','Лише '):'')+names.join(state.mode==='all'?' + ':t(' or ',' або '));
  }
  const count=statusCounts(list,kind,uk);
  const status=$('status');
  status.textContent=period+' · '+count+who;
  status.title=period+' · '+count+(detail||who);
  status.setAttribute('aria-label',status.title);
 }
 function yearEdges(){
  const bar=$('years');
  bar.classList.toggle('more-left',bar.scrollLeft>1);
  bar.classList.toggle('more-right',bar.scrollLeft+bar.clientWidth<bar.scrollWidth-1);
 }
 $('years').addEventListener('scroll',yearEdges);
 root.addEventListener('resize',()=>{yearEdges();fitCovers(state.events)});
 function paintFocus(){
  document.querySelectorAll('.focus').forEach(n=>n.classList.remove('focus'));
  const selected=stripFor(state.year);
  for(const b of $('years').children){
   const on=Number(b.dataset.strip)===selected;
   b.classList.toggle('selected',on);
   if(b.hasAttribute('role'))b.setAttribute('aria-selected',String(on));
  }
  const tool=state.zone==='filters',inMembers=state.zone==='members';
  const tools=filterTools(),curTool=tool&&state.tool>=0?tools[state.tool]:null;
  $('guide').textContent=inMembers?t('OK to toggle person · ▲ or Back for groups · ▼ Years','OK вибрати людину · ▲ або Back до груп · ▼ Роки'):
   tool?(curTool?.kind==='language'?t('OK to switch language','OK для зміни мови'):state.tool===-1?t('OK to refresh people and photos','OK оновити людей і фото'):curTool&&curTool.kind==='group'?t('OK to toggle group · ▼ Open people in group','OK вибрати групу · ▼ Люди в групі'):
    curTool&&curTool.kind==='view'?t('OK to change view · ▼ Years','OK змінити вигляд · ▼ Роки'):
    state.mode==='groups'?t('OK to change filter · ▼ Years','OK змінити фільтр · ▼ Роки'):
    state.mode==='all'?t('Only these people together, no other tagged family members','Лише вибрані разом, без інших позначених людей'):t('Match any selected person · Everyone clears the filter','Будь-хто з вибраних · «Усі» знімає фільтр')):
    state.zone==='years'?groupsGuide(family.nonEmptyGroups().length,uk):t('▲ Years & filters','▲ Роки та фільтри');
  if(state.zone==='highlights')$('guide').textContent=t('OK Watch · Play Screensaver · ▲ Years','OK Дивитися · Play Заставка · ▲ Роки');
  const active=inMembers?$('group-members').querySelector(`[data-member-index="${state.memberIndex}"]`):
   $(state.zone).children[tool?state.tool+1:state.zone==='years'?state.strip:state.zone==='highlights'?state.showIndex:state.eventIndex];
  if(active&&!player.open&&!root.HighlightPlayer?.isOpen()){
   active.classList.add('focus');
   if(document.activeElement!==active){
    active.focus({preventScroll:true});
    active.scrollIntoView({block:'nearest',inline:'center',behavior:'smooth'});
   }
  }
  yearEdges();
 }
 async function selectYear(year,immediate=false,initial=false){
  const token=++state.loadToken;
  state.year=year;state.eventIndex=0;state.error=false;state.loading=true;
  state.events=[];$('events').replaceChildren();
  $('status').removeAttribute('aria-label');$('status').removeAttribute('title');
  $('status').textContent=year===ALL?(state.trips?t('Loading trips…','Завантаження поїздок…'):t('Loading all years…','Завантаження всіх років…')):t('Loading ','Завантаження ')+yearTitle(year)+'…';
  if(!immediate)await new Promise(resolve=>setTimeout(resolve,250));
  if(token!==state.loadToken)return false;
  if(Date.now()-state.loadedAt>STALE_MS){state.cache.clear();state.loadedAt=Date.now()}
  try{
   const events=await loadEvents(year,token);
   if(token!==state.loadToken)return false;
   state.events=events;
   if(initial&&state.zone==='events')Object.assign(state,initialFocus(events));
   renderEvents();paintFocus();return true;
  }catch(err){
   if(token===state.loadToken){
    state.error=true;if(state.zone==='events')state.zone='years';paintFocus();
    $('status').textContent=t('Could not load the album. Check the home server and press OK on the year to retry.','Не вдалося завантажити альбом. Перевірте сервер і натисніть OK на році для повтору.');
   }
   return false;
  }finally{if(token===state.loadToken)state.loading=false}
 }
 function columns(){return getComputedStyle($('events')).gridTemplateColumns.split(' ').length||4}

 function browseKey(key){
  openGeneration++;
  if(state.zone==='highlights'){
   if(key==='ok'||key==='playpause'){watchHighlight(state.showIndex,key==='playpause');return}
   if(key==='left'||key==='right')state.showIndex=Math.max(0,Math.min(state.shows.length-1,state.showIndex+(key==='right'?1:-1)));
   if(key==='up'||key==='back')state.zone='years';
   if(key==='down'&&state.events.length)state.zone='events';
   paintFocus();return;
  }
  if(!state.years.length){
   // A loaded empty album still offers the language switch and refresh.
   if(!state.loading&&state.settings&&['right','left'].includes(key)){
    state.zone='filters';state.tool=key==='right'?filterTools().length-1:-1;paintFocus();
   }else if(key==='ok'){
    if(!state.loading&&state.zone==='filters'&&state.tool===filterTools().length-1)changeFilter(state.tool);
    else start();
   }else if(key==='back')exitApp();
   return;
  }
  if(state.zone==='filters'||state.zone==='members'){
   if(key==='ok'){
    if(state.zone==='filters')changeFilter(state.tool);
    else toggleGroupMember(state.memberIndex);
    return;
   }
   const tools=filterTools();
   const memberCount=state.openGroup?family.groupMembers(state.openGroup).length:0;
   const prevGroup=state.openGroup;
   Object.assign(state,stepFilterNav(state,key,tools,memberCount));
   if(prevGroup!==state.openGroup)renderFilters();
  }else if(state.zone==='years'){
   const old=state.strip;
   if(key==='left'&&state.strip>0)state.strip--;
   else if(key==='right'&&state.strip<state.years.length+1)state.strip++;
   else if(key==='up')state.zone='filters';
   else if(key==='down'&&state.shows.length)state.zone='highlights';
   else if(key==='down'&&state.events.length)state.zone='events';
   else if(key==='ok'){
    if(state.strip===0){surprise();return}
    if(state.error||state.year!==yearAt(state.strip))selectYear(yearAt(state.strip),true);
    else if(state.events.length)state.zone='events';
    else if(!state.loading)state.zone='filters';
   }else if(key==='back'){exitApp();return}
   if(old!==state.strip&&state.strip>0)selectYear(yearAt(state.strip));
  }else{
   if(key==='ok'){play(state.events,state.eventIndex,0);return}
   if(key==='back')state.zone='years';
   else{
    const next=moveInGrid(state.eventIndex,state.events.length,columns(),key);
    if(next==='up')state.zone=state.shows.length?'highlights':'years';else state.eventIndex=next;
   }
   if(state.zone==='years')state.strip=stripFor(state.year);
  }
  paintFocus();
 }
 async function surprise(){
  if(!state.years.length||state.loading)return;
  // Preserve the original across-year surprise for unfiltered browsing.
  // With a filter, choose only from the events the viewer can see.
  const defaultUnfiltered=state.mode==='groups'&&family.members.every(m=>state.people.includes(m.id));
  if(!state.trips&&(!state.people.length||defaultUnfiltered)&&state.year!==ALL){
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
 function play(events,eventIndex,photoIndex,from='events'){
  Object.assign(player,{from,open:true,events,e:eventIndex,p:photoIndex,paused:false});
  $('browse').hidden=true;$('player').hidden=false;$('paused').hidden=true;
  for(const id of ['frame-a','frame-b']){$(id).classList.remove('show');$(id).removeAttribute('src')}
  $('player').classList.remove('is-paused');$('player').focus({preventScroll:true});
  keepAwake(true);show(true);
 }
 function stop(){
  player.open=false;player.token++;clearTimeout(player.timer);video.close();sign(null);keepAwake(false);
  $('player').hidden=true;$('browse').hidden=false;
  state.zone=player.from;
  if(player.from==='events')state.eventIndex=Math.min(player.e,state.events.length-1);
  paintFocus();
 }
 function show(withCard){
  const token=++player.token,e=player.events[player.e],p=e.photos[player.p];
  clearTimeout(player.timer);player.film=null;player.hold=false;$('video-note').hidden=true;
  const next=$(player.front==='a'?'frame-b':'frame-a'),current=$(player.front==='a'?'frame-a':'frame-b');
  const reveal=()=>{
   if(token!==player.token)return;
   next.classList.add('show');current.classList.remove('show');player.front=player.front==='a'?'b':'a';
   caption(e,p);sign(videos.is(p)?p:null);
   if(withCard){
    const ey=String(e.start||'').slice(0,4);
    $('card-title').textContent=eventName(e,uk)||'';$('card-date').textContent=ey&&(eventName(e,uk)||'').includes(ey)?'':dateRange(e.start,e.end,LOCALE,e.datePrecision);$('card-place').textContent=eventPlace(e,uk,root.AlbumEnglish?.terms);
    $('title-card').classList.add('show');setTimeout(()=>{if(token===player.token)$('title-card').classList.remove('show')},CARD_MS);
   }else $('title-card').classList.remove('show');
   preload(1);schedule(withCard?SLIDE_MS+1500:SLIDE_MS);
  };
  next.onload=reveal;
  next.onerror=()=>{if(token===player.token)step(1)};
  next.src=p.src||p.preview;
 }
 function caption(e,p){
  const slideDate=dateRange(p.date||e.start,p.date||e.start,LOCALE,p.datePrecision||e.datePrecision);
  $('caption-text').textContent=[eventName(e,uk)||'',slideDate].filter(Boolean).join(' · ');
  $('caption-count').textContent=`${player.p+1} / ${e.photos.length}`;
  $('caption').classList.add('show');
 }
 // The play sign over the picture of a video. There OK plays, so the words for a paused slideshow would be wrong.
 function sign(film){
  player.film=film;
  $('video-sign').hidden=!film;
  $('video-sign').innerHTML=film?videos.badge(film,true)+'<span>'+t('OK to play','OK — дивитися')+'</span>':'';
  $('paused').hidden=!player.paused||!!film;
 }
 function playVideo(){
  const token=player.token,film=player.film,e=player.events[player.e];
  clearTimeout(player.timer);$('title-card').classList.remove('show');sign(null);$('paused').hidden=true;
  video.open(film,why=>{
   if(token!==player.token)return;
   player.hold=true;caption(e,film);
   if(why!=='failed'){sign(film);return}
   $('video-note').textContent=videos.broken();$('video-note').hidden=false;
   player.timer=setTimeout(()=>step(1),BROKEN_MS);
  });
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
  if(video.isOpen()){video.key(key);return}
  if(key==='back'){stop();return}
  if(key==='right'){step(1);return}
  if(key==='left'){step(-1);return}
  if((key==='ok'||key==='playpause')&&(player.film||player.hold)){if(player.film)playVideo();else step(1);return}
  if(key==='ok'||key==='playpause'){
   player.paused=!player.paused;$('paused').hidden=!player.paused;
   $('player').classList.toggle('is-paused',player.paused);
   if(player.paused){clearTimeout(player.timer);const bar=$('progress-bar');bar.style.transition='none';bar.style.width='0'}else schedule(SLIDE_MS);
  }
 }

 // ---- TV integration (only inside a Samsung TV app; harmless elsewhere) ----
 function keepAwake(on){try{const w=root.webapis;if(w&&w.appcommon)w.appcommon.setScreenSaver(on?w.appcommon.AppCommonScreenSaverState.SCREEN_SAVER_OFF:w.appcommon.AppCommonScreenSaverState.SCREEN_SAVER_ON)}catch(e){}}
 function exitApp(){try{if(root.tizen)root.tizen.application.getCurrentApplication().exit()}catch(e){}}
 function registerKeys(){try{if(root.tizen)['MediaPlayPause','MediaPlay','MediaPause','MediaRewind','MediaFastForward'].forEach(k=>root.tizen.tvinputdevice.registerKey(k))}catch(e){}}

 // Tab and assistive technology can move DOM focus independently of the remote.
 $('browse').addEventListener('focusin',event=>{
  const button=event.target;
  if(button.classList.contains('focus')||player.open)return;
  const data=button.dataset;
  if(data.tool!==undefined){state.zone='filters';state.tool=+data.tool}
  else if(data.memberIndex!==undefined){state.zone='members';state.memberIndex=+data.memberIndex}
  else if(data.strip!==undefined){state.zone='years';state.strip=+data.strip}
  else if(data.show!==undefined){state.zone='highlights';state.showIndex=+data.show}
  else if(data.event!==undefined){state.zone='events';state.eventIndex=+data.event}
  else return;
  paintFocus();
 });
 document.addEventListener('keydown',event=>{
  const key=keyName(event);if(!key)return;
  event.preventDefault();
  // Holding OK or Back is one press. Otherwise a video would start and pause by turns.
  if(player.open&&event.repeat&&!['left','right','rewind','forward'].includes(key))return;
  if(player.open)playerKey(key);else if(key!=='rewind'&&key!=='forward')browseKey(key);
 });
 // Pointer and touch also work: TV browser cursor, laptop, tablet.
 $('filters').addEventListener('click',event=>{
  const b=event.target.closest('[data-tool]');if(b)changeFilter(+b.dataset.tool);
 });
 $('group-members')?.addEventListener('click',event=>{
  const b=event.target.closest('[data-member-index]');if(b)toggleGroupMember(+b.dataset.memberIndex);
 });
 $('years').addEventListener('click',event=>{
  const b=event.target.closest('[data-strip]');if(!b)return;
  state.zone='years';state.strip=+b.dataset.strip;
  if(state.strip===0){paintFocus();surprise();return}
  selectYear(yearAt(state.strip),true);paintFocus();
 });
 $('highlights').addEventListener('click',event=>{
  const b=event.target.closest('[data-show]');if(b)watchHighlight(+b.dataset.show);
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
  openGeneration++;showGeneration++;state.highlights=[];state.memories=null;renderHighlights();
  const token=++state.loadToken;
  state.loading=true;state.years=[];state.events=[];state.cache.clear();
  for(const id of ['events','years','filters','group-members'])$(id)?.replaceChildren();
  if($('group-members'))$('group-members').hidden=true;
  state.openGroup=null;
  try{
   $('status').removeAttribute('aria-label');$('status').removeAttribute('title');
   $('status').textContent=t('Loading the album…','Завантаження альбому…');
   await loadYears(token);
   if(token!==state.loadToken)return;
   renderYears();renderFilters();
   loadHighlights();
   if(!state.years.length){state.loading=false;state.zone='filters';state.tool=-1;paintFocus();$('status').textContent=t('The album is empty.','Альбом порожній.');return}
   const valid=y=>(hasAllYears()&&y===ALL)||state.years.some(row=>row.year===y);
   const year=valid(state.year)?state.year:state.years[0].year;
   if(!valid(state.previousYear))state.previousYear=state.years[0].year;
   state.strip=stripFor(year);state.zone='events';state.eventIndex=0;
   await selectYear(year,true,true);
  }catch(err){if(token===state.loadToken)$('status').textContent=t('Could not reach the album. Check that the home server is on, then press OK.','Альбом недоступний. Перевірте, чи ввімкнено сервер, і натисніть OK.')}
 }
 function resume(){
  root.HighlightPlayer?.close();
  if(player.open)stop();
  start();
 }
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)resume();else if(player.open&&video.isOpen())stop()});
 root.addEventListener('pageshow',event=>{if(event.persisted)resume()});
 // A TV can stay on past midnight.
 setInterval(()=>{if(state.memories&&!document.hidden&&!player.open&&state.memories.date!==day.today())loadHighlights()},60000);
 applyLanguage(root.AlbumSettings);registerKeys();start();
})(typeof window==='undefined'?this:window);
