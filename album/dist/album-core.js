(function(root){
 'use strict';
 const FamilyFilter=typeof module==='object'&&module.exports?require('./family-filter.js'):root.FamilyFilter;
 const photoPlace=(photo,event)=>photo.place&&photo.place!=='Location on the map'?photo.place:photo.country||event.place||'Location not yet set';
 const photoCountry=(photo,event)=>photo.country||photoPlace(photo,event);
 function visible(event,family,place='all',match='any'){
  return FamilyFilter.visible(event,family,match).filter(p=>place==='all'||photoCountry(p,event)===place);
 }
 function urlState(search,years){
  const p=new URLSearchParams(search),available=years.map(y=>String(y.year));
  const year=available.includes(p.get('year'))?p.get('year'):available[0]||'2026';
  const family=p.has('people')?p.get('people').split(',').filter(id=>FamilyFilter.all().includes(id)):FamilyFilter.all();
  return {year,family,match:p.get('match')==='all'?'all':'any',place:p.get('place')||'all',query:p.get('q')||'',kind:['all','trip','day'].includes(p.get('kind'))?p.get('kind'):'all',mode:p.get('view')==='places'?'places':'album',fav:p.get('fav')==='1'};
 }
 function searchState(state){
  const p=new URLSearchParams({year:state.year});
  if(state.match==='all')p.set('match','all');
  if(state.place!=='all')p.set('place',state.place);
  if(state.family.length!==FamilyFilter.all().length)p.set('people',FamilyFilter.all().filter(id=>state.family.includes(id)).join(','));
  if(state.query)p.set('q',state.query);
  if(state.kind!=='all')p.set('kind',state.kind);
  if(state.mode==='places')p.set('view','places');
  if(state.fav)p.set('fav','1');
  return '?'+p.toString();
 }
 function countYear(year,family,place='all',match='any'){
  if(!family.length)return 0;
  const selected=new Set(family),key=[...selected].sort().join(',');
  return Object.entries(year.facets||{}).reduce((n,[country,groups])=>n+(place==='all'||place===country?Object.entries(groups).reduce((sum,[people,count])=>sum+((match==='all'?people===key:people.split(',').some(id=>selected.has(id)))?count:0),0):0),0);
 }
 // Title for an event card under a year heading: the year is not repeated, and `dated` says the title already
 // carries its own dates (generated titles such as "Bristol · 7–13 December 2026"), so the card need not show them twice.
 function cardTitle(title,year,months){
  const text=String(title||''),short=text.replace(new RegExp('[\\s,]+'+year+'\\s*$'),'')||text;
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
 const api={photoPlace,photoCountry,visible,urlState,searchState,countYear,cardTitle,stackTiles,tucked,cropPosition};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.AlbumCore=api;
})(typeof window==='undefined'?this:window);
