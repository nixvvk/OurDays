/* Apple Photos labels are preserved; only known family aliases are normalized. */
(function(root){
 'use strict';
 const GROUPS=['family','relatives','friends','pets'];
 const DEFAULT_EXCLUDED=['friends'];
 const STORAGE_KEY='ourdays-people-filter';
 const PET_FACET=':pet';
 const normalizeGroup=m=>{
  if(m&&GROUPS.includes(m.group))return m.group;
  return m&&m.kind==='pet'?'pets':'family';
 };
 // Relatives and friends can be recognised for highlights but kept out of the album's filters and the TV.
 const shown=m=>!(m&&m.album===false&&m.kind!=='pet'&&normalizeGroup(m)!=='family');
 const members=[
  {id:'lia',label:'Lia',aliases:['Lia','Лія']},
  {id:'mum',label:'Mum',aliases:['Mum','Мама']},
  {id:'dad',label:'Dad',aliases:['Dad','Тато']},
  {id:'grandma',label:'Grandma',aliases:['Grandma','Бабуся']},
  {id:'grandpa',label:'Grandpa',aliases:['Grandpa','Дідусь']},
  {id:'dog',label:'Dog',aliases:['Dog','Собака']}
 ];
 // Members changed on the admin page since the site was built arrive with /api/settings.js.
 const live=root.AlbumSettings&&root.AlbumSettings.members;
 if(Array.isArray(live)){const source=root.AlbumSettings.site.sourceLanguage;const pick=m=>m.name[source]||Object.values(m.name).find(Boolean)||m.id;members.splice(0,members.length,...live.filter(shown).map(m=>({id:m.id,label:pick(m),aliases:m.aliases,kind:m.kind==='pet'?'pet':'person',group:normalizeGroup(m)})))}
 for(const m of members){
  m.kind=m.kind==='pet'?'pet':'person';
  m.group=normalizeGroup(m);
  const original=m.label;
  Object.defineProperty(m,'label',{get:()=>root.Locale?root.Locale.member(m.id):original});
 }
 function defaultPrefs(){return {excludedGroups:[...DEFAULT_EXCLUDED],members:{}}}
 function normalizePrefs(raw){
  if(!raw||typeof raw!=='object')return defaultPrefs();
  const excludedGroups=Array.isArray(raw.excludedGroups)?[...new Set(raw.excludedGroups.filter(g=>GROUPS.includes(g)))]:[...DEFAULT_EXCLUDED];
  const memberMap={};
  if(raw.members&&typeof raw.members==='object'&&!Array.isArray(raw.members)){
   for(const [k,v] of Object.entries(raw.members))if(typeof v==='boolean')memberMap[k]=v;
  }
  return {excludedGroups,members:memberMap};
 }
 function getStorage(storage){
  if(storage)return storage;
  try{return root.localStorage||null}catch{return null}
 }
 function readPrefs(storage){
  const store=getStorage(storage);
  if(!store)return defaultPrefs();
  try{
   const raw=store.getItem(STORAGE_KEY);
   if(!raw)return defaultPrefs();
   return normalizePrefs(JSON.parse(raw));
  }catch{return defaultPrefs()}
 }
 function writePrefs(prefs,storage){
  const store=getStorage(storage);
  if(!store)return false;
  try{
   store.setItem(STORAGE_KEY,JSON.stringify(normalizePrefs(prefs)));
   return true;
  }catch{return false}
 }
 function create(members){
  for(const m of members){
   m.kind=m.kind==='pet'?'pet':'person';
   m.group=normalizeGroup(m);
  }
  const normalize=value=>String(value).normalize('NFC').trim().toLocaleLowerCase('ru');
  const aliases=new Map(members.flatMap(m=>m.aliases.map(a=>[normalize(a),m.id])));
  const byId=new Map(members.map(m=>[m.id,m]));
  const all=()=>members.map(m=>m.id);
  const groupMembers=group=>members.filter(m=>m.group===group);
  const nonEmptyGroups=()=>GROUPS.filter(g=>members.some(m=>m.group===g));
  const isMemberOn=(id,prefs)=>{
   const p=normalizePrefs(prefs),m=byId.get(id);
   if(!m)return false;
   if(Object.prototype.hasOwnProperty.call(p.members,id))return p.members[id];
   return !p.excludedGroups.includes(m.group);
  };
  const selectedFromPrefs=prefs=>members.filter(m=>isMemberOn(m.id,prefs)).map(m=>m.id);
  const groupState=(group,prefs)=>{
   const list=groupMembers(group),total=list.length;
   const on=list.filter(m=>isMemberOn(m.id,prefs)).length;
   const state=!total||on===0?'off':on===total?'on':'partial';
   return {group,total,on,state};
  };
  const canonicalize=(prefs)=>{
   const p=normalizePrefs(prefs);
   const excluded=new Set(p.excludedGroups),overrides={...p.members};
   for(const g of GROUPS){
    const list=groupMembers(g);
    if(!list.length)continue;
    const states=list.map(m=>Object.prototype.hasOwnProperty.call(overrides,m.id)?overrides[m.id]:!excluded.has(g));
    if(states.every(Boolean)){
     excluded.delete(g);
     for(const m of list)delete overrides[m.id];
    }else if(states.every(v=>!v)){
     excluded.add(g);
     for(const m of list)delete overrides[m.id];
    }else{
     const base=!excluded.has(g);
     for(const m of list){
      const val=Object.prototype.hasOwnProperty.call(overrides,m.id)?overrides[m.id]:base;
      if(val===base)delete overrides[m.id];else overrides[m.id]=val;
     }
    }
   }
   return {excludedGroups:GROUPS.filter(g=>excluded.has(g)),members:overrides};
  };
  const toggleGroup=(group,prefs)=>{
   const p=normalizePrefs(prefs);
   const st=groupState(group,p);
   const excluded=new Set(p.excludedGroups),overrides={...p.members};
   for(const m of groupMembers(group))delete overrides[m.id];
   if(st.state==='on')excluded.add(group);else excluded.delete(group);
   return canonicalize({excludedGroups:[...excluded],members:overrides});
  };
  const toggleMember=(id,prefs)=>{
   const m=byId.get(id);
   if(!m)return normalizePrefs(prefs);
   const p=normalizePrefs(prefs);
   const next=!isMemberOn(id,p);
   return canonicalize({excludedGroups:p.excludedGroups,members:{...p.members,[id]:next}});
  };
  const prefsFromSelection=selected=>{
   const chosen=new Set(selected||[]);
   const overrides={};
   for(const m of members)overrides[m.id]=chosen.has(m.id);
   return canonicalize({excludedGroups:[],members:overrides});
  };
  const petsEnabled=(selected,prefs)=>{
   if(prefs){
    const p=normalizePrefs(prefs);
    const petList=groupMembers('pets');
    if(petList.length)return petList.some(m=>isMemberOn(m.id,p));
    return !p.excludedGroups.includes('pets');
   }
   const petList=groupMembers('pets');
   if(!petList.length)return true;
   const chosen=new Set(selected);
   return petList.some(m=>chosen.has(m.id));
  };
  const people=photo=>new Set([...(photo.people||[]),...(photo.selections||[])].map(name=>aliases.get(normalize(name))).filter(Boolean));
  const facetKey=photo=>{
   const ids=[...people(photo)].sort();
   if(ids.length)return ids.join(',');
   return photo&&photo.pet===true?PET_FACET:'';
  };
  function matches(photo,selected,mode='any',prefs=null){
   const chosen=new Set(selected),present=people(photo);
   if(mode==='groups'){
    if(present.size)return [...present].some(id=>chosen.has(id));
    if(photo&&photo.pet===true)return petsEnabled(selected,prefs);
    return true;
   }
   if(!chosen.size)return false;
   if(mode==='any')return [...chosen].some(id=>present.has(id));
   return present.size===chosen.size&&[...chosen].every(id=>present.has(id));
  }
  const unhidden=event=>event.deleted?[]:event.photos.filter(p=>!(event.hiddenPhotos||[]).includes(p.id));
  const visible=(event,selected,mode='any',prefs=null)=>unhidden(event).filter(p=>matches(p,selected,mode,prefs));
  const cover=(event,selected,mode='any',prefs=null)=>{const photos=visible(event,selected,mode,prefs);return photos.find(p=>p.id===event.cover)||photos[0]};
  return {GROUPS,STORAGE_KEY,PET_FACET,members,all,groupMembers,nonEmptyGroups,defaultPrefs,normalizePrefs,readPrefs,writePrefs,isMemberOn,selectedFromPrefs,prefsFromSelection,petsEnabled,groupState,toggleGroup,toggleMember,people,facetKey,matches,unhidden,visible,cover};
 }
 // An open TV can outlive a settings edit. Rebuild the alias map as well as the buttons.
 function fromSettings(settings){
  const source=settings.site.sourceLanguage,pick=m=>m.name[source]||Object.values(m.name).find(Boolean)||m.id;
  return create(settings.members.filter(shown).map(m=>({id:m.id,label:m.name.en||pick(m),
   aliases:[...m.aliases,pick(m)],kind:m.kind==='pet'?'pet':'person',group:normalizeGroup(m)})));
 }
 const api={...create(members),fromSettings,create,normalizeGroup};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.FamilyFilter=api;
})(typeof window==='undefined'?this:window);
