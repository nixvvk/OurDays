(function(root){
 'use strict';
 const FamilyFilter=typeof module==='object'&&module.exports?require('./family-filter.js'):root.FamilyFilter;
 const UNKNOWN_YEAR='unknown';
 const YEAR_ONLY=/^\d{4}$/;
 function oldPhotosTitle(settings,lang){
  const titles=settings?.site?.oldPhotosTitle;
  const pick=titles&&typeof titles==='object'?(titles[lang]||titles[settings?.site?.sourceLanguage]||titles.en||''):'';
  const text=String(pick||'').trim();
  if(text)return text;
  return lang==='uk'?'Старі фото':'Old photos';
 }
 function yearLabel(year,settings,lang){
  return String(year)===UNKNOWN_YEAR?oldPhotosTitle(settings,lang):String(year);
 }
 // Match the older/newer controls, including when a catalog arrives out of order.
 const navigationYears=sortYears;
 function sortYears(years){
  return [...(years||[])].sort((a,b)=>{
   const ay=String(a.year),by=String(b.year);
   if(ay===UNKNOWN_YEAR&&by===UNKNOWN_YEAR)return 0;
   if(ay===UNKNOWN_YEAR)return 1;
   if(by===UNKNOWN_YEAR)return -1;
   return by.localeCompare(ay);
  });
 }
 function datePrecision(item){
  if(item&&typeof item==='object'){
   if(item.datePrecision==='year'||item.datePrecision==='unknown'||item.datePrecision==='exact')return item.datePrecision;
   const raw=String(item.date??item.start??'').trim();
   if(!raw)return 'unknown';
   return YEAR_ONLY.test(raw)?'year':'exact';
  }
  const raw=String(item??'').trim();
  if(!raw)return 'unknown';
  return YEAR_ONLY.test(raw)?'year':'exact';
 }
 function formatDate(date,precision,locale,opts={day:'numeric',month:'long'}){
  const raw=String(date??'').trim();
  const prec=precision==='year'||precision==='unknown'||precision==='exact'?precision:datePrecision(raw);
  if(prec==='unknown'||!raw)return '';
  if(prec==='year'||YEAR_ONLY.test(raw))return raw.slice(0,4);
  const parsed=new Date(raw.slice(0,10)+'T12:00:00');
  if(Number.isNaN(parsed.getTime()))return '';
  return parsed.toLocaleDateString(locale,opts);
 }
 function formatRange(event,locale,opts={day:'numeric',month:'long'}){
  const prec=datePrecision(event);
  if(prec==='unknown')return '';
  const start=String(event?.start??'').trim(),end=String(event?.end??start).trim()||start;
  if(!start)return '';
  if(prec==='year'||YEAR_ONLY.test(start)){
   const sy=start.slice(0,4),ey=end.slice(0,4);
   return ey&&ey!==sy?`${sy} — ${ey}`:sy;
  }
  const a=formatDate(start,'exact',locale,opts),b=formatDate(end,'exact',locale,opts);
  if(!a)return '';
  if(start===end||!b)return a;
  if(start.slice(0,4)!==end.slice(0,4))return `${a} ${start.slice(0,4)} — ${b} ${end.slice(0,4)}`;
  return `${a} — ${b}`;
 }
 function groupKey(event){
  const prec=datePrecision(event);
  if(prec==='unknown')return 'unknown';
  if(prec==='year')return 'year';
  const m=Number(String(event?.start||'').slice(5,7))-1;
  return Number.isInteger(m)&&m>=0&&m<12?m:'unknown';
 }
 const photoPlace=(photo,event)=>photo.place&&photo.place!=='Location on the map'?photo.place:photo.country||event.place||'Location not yet set';
 const photoCountry=(photo,event)=>photo.country||photoPlace(photo,event);
 function visible(event,family,place='all',match='any',prefs=null){
  return FamilyFilter.visible(event,family,match,prefs).filter(p=>place==='all'||photoCountry(p,event)===place);
 }
 function urlState(search,years,savedPrefs=null){
  const p=new URLSearchParams(search),available=years.map(y=>String(y.year));
  const year=available.includes(p.get('year'))?p.get('year'):available[0]||'2026';
  const hasPeople=p.has('people'),rawMatch=p.get('match');
  const fromLink=hasPeople||rawMatch==='any'||rawMatch==='all';
  let match,family;
  if(fromLink){
   match=rawMatch==='all'?'all':rawMatch==='groups'?'groups':'any';
   family=hasPeople?p.get('people').split(',').filter(id=>FamilyFilter.all().includes(id)):FamilyFilter.all();
  }else{
   match='groups';
   const prefs=savedPrefs||FamilyFilter.defaultPrefs();
   family=FamilyFilter.selectedFromPrefs(prefs);
  }
  return {year,family,match,fromLink,place:p.get('place')||'all',query:p.get('q')||'',kind:['all','trip','day'].includes(p.get('kind'))?p.get('kind'):'all',mode:p.get('view')==='places'?'places':'album',fav:p.get('fav')==='1'};
 }
 function searchState(state){
  const p=new URLSearchParams({year:state.year});
  if(state.match==='all'||state.match==='any'){
   p.set('match',state.match);
   p.set('people',FamilyFilter.all().filter(id=>state.family.includes(id)).join(','));
  }else if(state.fromLink){
   p.set('match','groups');
   p.set('people',FamilyFilter.all().filter(id=>state.family.includes(id)).join(','));
  }
  if(state.place!=='all')p.set('place',state.place);
  if(state.query)p.set('q',state.query);
  if(state.kind!=='all')p.set('kind',state.kind);
  if(state.mode==='places')p.set('view','places');
  if(state.fav)p.set('fav','1');
  return '?'+p.toString();
 }
 const isVideo=item=>item?.media==='video';
 /* How many photos and videos, in words: "8 photos, 1 video". Without a video the words are those for photos alone.
    Every page that counts what an event holds takes its words from here. */
 function countWords(photos,videos,lang){
  const uk=lang==='uk',words=[];
  if(photos||!videos)words.push(photos+(uk?' фото':photos===1?' photo':' photos'));
  if(videos)words.push(videos+(uk?' відео':videos===1?' video':' videos'));
  return words.join(', ');
 }
 function itemWords(items,lang){
  const videos=items.filter(isVideo).length;
  return countWords(items.length-videos,videos,lang);
 }
 // The counts of one year as the server makes them: `facets` counts photos and videos together, `videoFacets` the videos in it.
 function yearCounts(events){
  const out={places:{},facets:{},videoFacets:{},photos:0,events:0};
  const add=(facets,place,people)=>{const group=facets[place]||(facets[place]={});group[people]=(group[people]||0)+1};
  for(const event of events){
   const items=FamilyFilter.unhidden(event);
   if(items.length)out.events++;
   for(const item of items){
    const place=photoCountry(item,event),people=FamilyFilter.facetKey(item);
    out.places[place]=(out.places[place]||0)+1;out.photos++;
    add(out.facets,place,people);
    if(isVideo(item))add(out.videoFacets,place,people);
   }
  }
  return out;
 }
 // The words for a year under the current filters. With `hearts` ({photos: {id: year}, videos: [id]}) only those count.
 function yearWords(year,filters,hearts,lang){
  const count=facets=>countYear({facets},...filters);
  let all,videos;
  if(hearts){
   const ids=Object.keys(hearts.photos).filter(id=>hearts.photos[id]===String(year.year)),films=new Set(hearts.videos||[]);
   all=ids.length;videos=ids.filter(id=>films.has(id)).length;
  }else{all=count(year.facets);videos=count(year.videoFacets)}
  return {count:all,words:countWords(all-videos,videos,lang)};
 }
 function countYear(year,family,place='all',match='any',prefs=null,filter=FamilyFilter){
  if(match==='groups'){
   const selected=new Set(family);
   const allowPets=filter&&typeof filter.petsEnabled==='function'?filter.petsEnabled(family,prefs):true;
   const petKey=(filter&&filter.PET_FACET)||':pet';
   return Object.entries(year.facets||{}).reduce((n,[country,groups])=>n+(place==='all'||place===country?Object.entries(groups).reduce((sum,[people,count])=>{
    if(!people)return sum+count;
    if(people===petKey)return sum+(allowPets?count:0);
    return sum+(people.split(',').some(id=>selected.has(id))?count:0);
   },0):0),0);
  }
  if(!family.length)return 0;
  const selected=new Set(family),key=[...selected].sort().join(',');
  return Object.entries(year.facets||{}).reduce((n,[country,groups])=>n+(place==='all'||place===country?Object.entries(groups).reduce((sum,[people,count])=>sum+((match==='all'?people===key:people.split(',').some(id=>selected.has(id)))?count:0),0):0),0);
 }
 // Title for an event card under a year heading: the year is not repeated, and `dated` says the title already
 // carries its own dates (generated titles such as "Bristol · 7–13 December 2026"), so the card need not show them twice.
 function cardTitle(title,year,months){
  const text=String(title||''),y=String(year||''),short=/^\d{4}$/.test(y)?text.replace(new RegExp('[\\s,]+'+y+'\\s*$'),'')||text:text;
  const names=(months||[]).filter(Boolean).map(m=>m.toLocaleLowerCase().replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
  const dated=names.length>0&&new RegExp('\\d\\s+('+names.join('|')+')','u').test(short.toLocaleLowerCase());
  return {title:short,dated};
 }
 function stackTiles(photos,stacks=[]){
  // A stack shows one photo and keeps the others behind it. If filters or hiding take away the chosen shown photo
  // and at least two others remain, the next photo in the stack's order stands in; one photo left renders on its own.
  const visible=new Map(photos.map(p=>[p.id,p])),member=new Map();
  for(const s of stacks){
   const ids=[...new Set([s.cover,...(s.photos||[s.alternate])].filter(id=>id&&visible.has(id)))];
   if(ids.length<2||ids.some(id=>member.has(id)))continue;
   for(const id of ids)member.set(id,{id:s.id,ids});
  }
  const tiles=[],shown=new Set();
  for(const photo of photos){
   const s=member.get(photo.id);
   if(!s){tiles.push({photo});continue}
   if(!shown.has(s.id)){
    const others=s.ids.slice(1).map(id=>visible.get(id));
    tiles.push({photo:visible.get(s.ids[0]),alternate:others[0],others,stack:s.id});
    shown.add(s.id);
   }
  }
  return tiles;
 }
 // Photos kept behind the shown photo of a stack: the viewer and slideshows skip them unless one is opened on purpose.
 function tucked(photos,stacks=[]){return new Set(stackTiles(photos,stacks).flatMap(t=>(t.others||[]).map(p=>p.id)))}
 // Where to hold a photo that is cropped to a frame of another shape, as CSS object-position fractions [x, y].
 // shape and frame are width/height. With a focus (the middle of the faces, as fractions of the picture) the crop brings
 // it as close to the middle of the frame as the picture allows. Without one, a crop that cuts top and bottom leans to
 // the upper part, where faces usually are.
 function cropPosition(shape,frame,focus){
  const hold=(at,part)=>part>=1?.5:Math.min(1,Math.max(0,(at-part/2)/(1-part)));
  if(!(shape>0)||!(frame>0))return [.5,.5];
  if(shape>frame)return [focus?hold(focus[0],frame/shape):.5,.5];
  return [.5,focus?hold(focus[1],shape/frame):.35];
 }
 // A compact colour contrast peak approximates the subject when the
 // album has no focus. Flat backgrounds and broad gradients give no vote.
 function subjectPoint(rgba){
  const side=16,mean=[0,0,0];
  for(let i=0;i<rgba.length;i+=4)for(let k=0;k<3;k++)mean[k]+=rgba[i+k]/(side*side);
  let total=0,x=0,y=0;
  for(let i=0;i<rgba.length;i+=4){
   let distance=0;
   for(let k=0;k<3;k++)distance+=(rgba[i+k]-mean[k])**2;
   if(distance<3*24*24)continue;
   const weight=distance*distance;
   total+=weight;x+=weight*(i/4%side+.5);y+=weight*(Math.floor(i/4/side)+.5);
  }
  return total?[x/(total*side),y/(total*side)]:null;
 }
 const subjectCache=new WeakMap();
 function coverFocus(img){
  const fallback=[.5,1/3];
  if(!img.naturalWidth||!img.complete)return fallback;
  if(subjectCache.has(img))return subjectCache.get(img);
  let focus;
  try{
   // Only the already displayed, local rendition. No additional requests.
   const canvas=img.ownerDocument.createElement('canvas');
   canvas.width=canvas.height=16;
   const ctx=canvas.getContext('2d');
   ctx.drawImage(img,0,0,16,16);
   focus=subjectPoint(ctx.getImageData(0,0,16,16).data);
  }catch{ /* Canvas can be unavailable on older TVs. */ }
  subjectCache.set(img,focus||fallback);
  return focus||fallback;
 }
 const api={subjectPoint,coverFocus,UNKNOWN_YEAR,oldPhotosTitle,yearLabel,navigationYears,sortYears,datePrecision,formatDate,formatRange,groupKey,photoPlace,photoCountry,visible,urlState,searchState,countYear,isVideo,countWords,itemWords,yearCounts,yearWords,cardTitle,stackTiles,tucked,cropPosition};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.AlbumCore=api;
})(typeof window==='undefined'?this:window);
