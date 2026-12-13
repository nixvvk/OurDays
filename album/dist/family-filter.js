/* Apple Photos labels are preserved; only known family aliases are normalized. */
(function(root){
 'use strict';
 const members=[
  {id:'anna',label:'Anna',aliases:['Я','Ганна','Anna','Hanna']},
  {id:'ben',label:'Ben',aliases:['Бен','Бенджамін Сміт','Бенджамін Коваль','Ben']},
  {id:'mia',label:'Mia',aliases:['Мія','Mia','Mimi']},
  {id:'leo',label:'Leo',aliases:['Лео','Leo']},
  {id:'zoe',label:'Zoe',aliases:['Зої','Зої Сміт','Zoe']}
 ];
 // Members changed on the admin page since the site was built arrive with /api/settings.js.
 const live=root.AlbumSettings&&root.AlbumSettings.members;
 if(live&&live.length){const source=root.AlbumSettings.site.sourceLanguage;members.splice(0,members.length,...live.map(m=>({id:m.id,label:m.name[source],aliases:m.aliases})))}
 for(const m of members){const original=m.label;Object.defineProperty(m,'label',{get:()=>root.Locale?root.Locale.member(m.id):original})}
 const normalize=value=>String(value).normalize('NFC').trim().toLocaleLowerCase('ru');
 const aliases=new Map(members.flatMap(m=>m.aliases.map(a=>[normalize(a),m.id])));
 const all=()=>members.map(m=>m.id);
 const people=photo=>new Set([...(photo.people||[]),...(photo.selections||[])].map(name=>aliases.get(normalize(name))).filter(Boolean));
 function matches(photo,selected,mode='any'){
  const chosen=new Set(selected),present=people(photo);
  if(!chosen.size)return false;
  if(mode==='any')return [...chosen].some(id=>present.has(id));
  return present.size===chosen.size&&[...chosen].every(id=>present.has(id));
 }
 const unhidden=event=>event.deleted?[]:event.photos.filter(p=>!(event.hiddenPhotos||[]).includes(p.id));
 const visible=(event,selected,mode='any')=>unhidden(event).filter(p=>matches(p,selected,mode));
 const cover=(event,selected,mode='any')=>{const photos=visible(event,selected,mode);return photos.find(p=>p.id===event.cover)||photos[0]};
 const api={members,all,people,matches,unhidden,visible,cover};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.FamilyFilter=api;
})(typeof window==='undefined'?this:window);
