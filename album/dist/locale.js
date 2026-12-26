/* Display-only localization: album text and service messages are stored in English and shown in Ukrainian on Ukrainian pages. */
(function(root){
 'use strict';
 const lang=document.documentElement.lang==='uk'?'uk':'en',locale=lang==='uk'?'uk-UA':'en-GB';
 // Stored album text is English; Ukrainian pages translate the terms listed in locales/album.tsv: a text known as a whole is
 // taken as a whole, otherwise terms are replaced as whole words and a month after a day number takes its "3 квітня" form.
 const english=root.AlbumEnglish||{terms:{},months:{}},word=/[\p{L}\p{N}]/u,escape=k=>k.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const edge=k=>(word.test(k[0])?'(?<![\\p{L}\\p{N}])':'')+escape(k)+(word.test(k.at(-1))?'(?![\\p{L}\\p{N}])':'');
 const termKeys=Object.keys(english.terms).sort((a,b)=>b.length-a.length),monthKeys=Object.keys(english.months);
 const termPattern=termKeys.length&&new RegExp(termKeys.map(edge).join('|'),'gu'),monthPattern=monthKeys.length&&new RegExp('(\\d )?(?<![\\p{L}\\p{N}])('+monthKeys.map(escape).join('|')+')(?![\\p{L}\\p{N}])','gu');
 function fromEnglish(s){if(english.terms[s])return english.terms[s];if(monthPattern)s=s.replace(monthPattern,(m,day,name)=>(day||'')+english.months[name][day?1:0]);return termPattern?s.replace(termPattern,k=>english.terms[k]):s}
 const content=value=>{const s=String(value??'');return lang==='uk'?fromEnglish(s):s};
 // Stored suggestions already have both renderings. An explicit family title
 // is literal, even if it happens to contain a translated place or month.
 function eventTitle(event){
  if(event.titleSource==='person')return String(event.title??'');
  if(event.titleUk)return lang==='uk'?event.titleUk:String(event.title??'');
  return content(event.title);
 }
 function eventPlace(event){
  const raw=String(event?.place??'');
  if(event?.placeSource==='person')return raw;
  if(lang==='uk'&&event?.placeUk)return event.placeUk;
  return content(raw);
 }
 function photoPlace(photo,event){
  const p=photo?.place&&photo.place!=='Location on the map'?photo.place:'';
  if(p){
   if(lang==='uk'){
    if(photo.placeUk)return photo.placeUk;
    if(event?.placeSource!=='person'&&event?.placeUk){
     if(p===event.place)return event.placeUk;
     if(event.place?.startsWith(p+', '))return event.placeUk.split(', ')[0];
    }
   }
   return content(p);
  }
  if(photo?.country)return content(photo.country);
  if(event?.place)return eventPlace(event);
  return content('Location not yet set');
 }
 function eventRoute(event){
  if(!Array.isArray(event?.route))return [];
  return lang==='uk'&&Array.isArray(event.routeUk)&&event.routeUk.length===event.route.length?event.routeUk:event.route.map(content);
 }
 function searchText(e){
  const parts=[
   e.title||'',e.titleSource==='person'?'':(e.titleUk||''),eventTitle(e),
   e.place||'',e.placeSource==='person'?'':(e.placeUk||''),eventPlace(e),
   e.notes||'',content(e.notes||''),
   ...(Array.isArray(e.route)?e.route:[]),
   ...(Array.isArray(e.routeUk)?e.routeUk:[]),
  ];
  for(const p of e.photos||[]){
   if(p.place){parts.push(p.place);if(p.placeUk)parts.push(p.placeUk)}
   if(p.country){parts.push(p.country);if(english.terms[p.country])parts.push(english.terms[p.country])}
   if(p.people)parts.push(...p.people);
   if(p.selections)parts.push(...p.selections);
  }
  return parts.join(' ');
 }
 const foldSearch=s=>String(s??'').toLocaleLowerCase(locale).replace(/['’ʼ`]/g,"'");
 const matchesSearch=(e,query)=>foldSearch(searchText(e)).includes(foldSearch(query));
 const names={anna:['Anna','Анна'],ben:['Ben','Бен'],mia:['Mia','Мія'],leo:['Leo','Лео'],zoe:['Zoe','Зої']};
 const live=root.AlbumSettings&&root.AlbumSettings.members;
 if(live)for(const m of live){const source=m.name[root.AlbumSettings.site.sourceLanguage]||Object.values(m.name).find(Boolean)||m.id;names[m.id]=[m.name.en||source,m.name.uk||source]}
 function count(n,type){const forms={event:lang==='uk'?['подія','події','подій']:['event','events','events'],photo:lang==='uk'?['фото','фото','фото']:['photo','photos','photos'],video:lang==='uk'?['відео','відео','відео']:['video','videos','videos'],day:lang==='uk'?['день','дні','днів']:['day','days','days'],choice:lang==='uk'?['збережений вибір','збережені вибори','збережених виборів']:['saved choice','saved choices','saved choices']};const category=new Intl.PluralRules(locale).select(n);return n+' '+forms[type][category==='one'?0:category==='few'?1:2]}
 // The service answers in English. Ukrainian pages look the message up (a {} in the list stands for a value such as a number or a name).
 const messages=root.AlbumMessages||{},patterns=Object.keys(messages).filter(k=>k.includes('{}')).map(k=>[new RegExp('^'+k.split('{}').map(p=>p.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('(.+?)')+'$'),messages[k]]);
 function message(s){if(messages[s])return messages[s];for(const [pattern,text] of patterns){const m=s.match(pattern);if(m){let i=0;return text.replace(/\{\}/g,()=>m[++i])}}return ''}
 function error(value){const s=String(value||'');return lang==='uk'&&message(s)||s}
 root.Locale={lang,locale,content,eventTitle,eventPlace,photoPlace,eventRoute,searchText,matchesSearch,error,count,member:id=>names[id]?.[lang==='uk'?1:0]||id};
 const path=location.pathname,pages=path.includes('admin')?['/admin.html','/admin-uk.html']:path.includes('upload')?['/upload.html','/upload-uk.html']:['/','/uk.html'];
 // Bookmarks and shared links specify their own language.
 const select=document.querySelector('#language');
 if(select){
  select.value=lang;
  select.onchange=()=>location.assign(pages[select.value==='uk'?1:0]+location.search+location.hash);
 }
})(window);
