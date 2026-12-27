// Progressive Overview: unified state (Sort imports + waiting decisions), unreadable files, backup/HTTPS notices,
// the album in numbers, last three imports, and a quiet last-backup line. Each part fills in as its own request returns.
// Loaded before admin.js, whose $, api, esc, Locale, AdminCounts, careLink, backupFailure, stalledBackup, drillFailed, missingVideos, readyInfo, toast and navigation it uses once running.
const AdminOverview=(()=>{
 const OLD_BACKUP_MS=7*86400*1000;
 const CHECK_FAILED='Could not check this. Refresh to try again.';
 let opened=false;
 let state={library:null,inbox:null,unreadable:null,backup:null,ready:null,imports:null,loaded:{},failed:{},version:0};

 function waitingUploads(inbox){
  const waiting=inbox?.held;
  return waiting?(waiting.copy||0)+(waiting.frame||0)+(waiting.unsure||0)+(waiting.video||0):0;
 }

 function setNewBadge(inbox){
  const badge=$('#nav-new-count');
  if(!badge)return;
  const count=waitingUploads(inbox);
  if(count>0){
   badge.textContent=count.toLocaleString(Locale.locale);
   badge.hidden=false;
  }else{
   badge.textContent='';
   badge.hidden=true;
  }
 }

 async function refreshNewBadge(){
  try{
   const raw=await api('/api/admin/inbox');
   if([raw?.review,raw?.held?.copy,raw?.held?.frame,raw?.held?.unsure].every(Number.isInteger))setNewBadge(raw);
  }catch{}
 }

 function clear(){
  opened=false;
  state={library:null,inbox:null,unreadable:null,backup:null,ready:null,imports:null,loaded:{},failed:{},version:0};
  setNewBadge(null);
 }

 function reset(version){
  state.version=version;
  if(!opened){
   opened=true;
   state={library:null,inbox:null,unreadable:null,backup:null,ready:null,imports:null,loaded:{},failed:{},version};
   const totals=$('#care-totals');
   if(totals&&!totals.textContent)totals.textContent='Checking…';
   for(const id of ['#care-unreadable','#care-notices','#care-calm','#care-numbers','#care-imports','#care-backup-line']){
    const el=$(id);if(el)el.hidden=true;
   }
  }
 }

 function formatDay(day){
  if(!day)return '';
  const d=new Date(String(day).slice(0,10)+'T12:00:00');
  return Number.isFinite(d.getTime())?d.toLocaleDateString(Locale.locale,{day:'numeric',month:'short',year:'numeric'}):String(day);
 }

 function formatDayTime(iso){
  if(!iso)return '';
  const ms=Date.parse(iso);
  if(!Number.isFinite(ms))return String(iso);
  return new Date(ms).toLocaleString(Locale.locale,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'});
 }

 function importWho(sender){
  if(sender&&!sender.removed&&sender.name){
   const name=String(sender.name[Locale.lang]||sender.name.en||sender.name.uk||(sender.id?Locale.member(sender.id):'')).trim();
   if(name)return name;
  }
  return 'Not named';
 }

 // What became of an import: what is in the album, what waits for a person, and why the rest is not there.
 function importResult(imp){
  const n=key=>Number(imp[key])||0,amount=key=>n(key).toLocaleString(Locale.locale),parts=[];
  if(n('waiting'))parts.push(`<a href="#admin-held">${'Waiting in Sort imports: '}${amount('waiting')}</a>`);
  if(n('repeated'))parts.push('Already in the album: '+amount('repeated'));
  if(n('aside'))parts.push('Set aside or removed: '+amount('aside'));
  if(n('failed'))parts.push('Could not be read: '+amount('failed'));
  if(n('photos')||n('videos')||!parts.length)parts.unshift(esc(AdminCounts.words(n('photos'),n('videos'))));
  return parts.join(' · ');
 }

 function decisions(inbox,library){
  if(!inbox||library?.totalPhotos===0)return [];
  const uploads=waitingUploads(inbox);
  const out=[];
  if(uploads>0)out.push({key:'held',title:'Sort imports',description:'Check names, dates, documents, screenshots, private photos and videos.',amount:uploads,action:'Review uploads',primary:true});
  if(inbox.review>0)out.push({key:'review',title:'Check photo privacy',description:'Decide whether flagged photos should be visible in the album.',amount:inbox.review,action:'Check photos',primary:!out.length});
  if(inbox.tripQuestions>0)out.push({key:'homes',title:'Photos to decide',description:'Choose where uncertain trip photos belong.',amount:inbox.tripQuestions,action:'Review trip photos',primary:!out.length});
  if(inbox.peopleChecks>0)out.push({key:'people',title:'Face checks',description:'Check ten faces at a time. Only you can add a name.',amount:inbox.peopleChecks,action:'Start checking',primary:!out.length});
  return out;
 }

 function backupProblem(copy){
  if(!copy)return null;
  if(!copy.folder){
   if(copy.otherCopy)return null;
   return {kind:'none',title:'There is no backup yet',text:'If this computer or drive fails, your photos and album edits could be lost. Choose a folder on another drive, or tell the album you keep another copy outside.',action:'Choose a folder'};
  }
  if(copy.stalled)return {kind:'stalled',title:'Backup stalled',text:stalledBackup(copy)};
  if(copy.running)return null;
  if(copy.last&&copy.last.ok===false)return {kind:'failed',title:'Backup failed',text:backupFailure(copy.last)};
  if(drillFailed(copy))return {kind:'drill',title:'Restore check failed',text:'Keep the original album. Check the backup before restoring.'};
  if(copy.last?.videosMissing?.count)return {kind:'videos',title:'Videos missing',text:missingVideos(copy.last)};
  if(copy.last?.ok&&copy.last.at){
   const ms=Date.parse(copy.last.at);
   if(Number.isFinite(ms)&&Date.now()-ms>OLD_BACKUP_MS){
    const day=new Date(ms).toLocaleDateString(Locale.locale,{dateStyle:'medium'});
    return {kind:'old',title:'Backup is out of date',text:`Last backup was saved on ${day}. Check that the backup drive is connected.`};
   }
  }
  if(copy.sameDisk&&!copy.otherCopy){
   return {kind:'sameDisk',title:'Backup is on the same disk',text:'Your backup folder is on the same drive as the album. If that drive fails, both copies are lost. Choose a separate drive, or tell the album you keep another copy outside.'};
  }
  return null;
 }

 function secureProblem(ready){
  const points=Array.isArray(ready?.points)?ready.points:[];
  const sec=points.find(p=>p&&p.id==='secure'&&p.state==='needs');
  if(!sec)return null;
  const info=typeof readyInfo==='function'?readyInfo(sec):null;
  return {title:'Secure connection',text:info?.needs||'Open the album over HTTPS to keep passwords private.',href:'/https-guide.txt',action:'Open HTTPS guide'};
 }

 function yearsSummary(lib){
  const active=(lib?.years||[]).filter(y=>y&&y.photos>0);
  const nums=active.map(y=>String(y.year)).filter(y=>/^\d{4}$/.test(y)).map(Number).sort((a,b)=>a-b);
  if(nums.length>1)return {text:`${nums[0]}–${nums[nums.length-1]}`,unknown:false};
  if(nums.length===1)return {text:String(nums[0]),unknown:false};
  if(active.some(y=>String(y.year)==='unknown'))return {text:'Old photos',unknown:true};
  return null;
 }

 function peopleGroups(members){
  const counts={family:0,relatives:0,friends:0,pets:0};
  for(const m of Array.isArray(members)?members:[]){
   if(!m)continue;
   if(m.kind==='pet')counts.pets++;
   else if(Object.hasOwn(counts,m.group)&&m.group!=='pets')counts[m.group]++;
   else counts.family++;
  }
  const labels=[['family','Family'],['relatives','Relatives'],['friends','Friends'],['pets','Pets']];
  return labels.filter(([k])=>counts[k]>0).map(([key,label])=>({key,label,count:counts[key]}));
 }

 function drawNumbers(){
  const box=$('#care-numbers'),stats=$('#ov-stats'),people=$('#ov-people');
  if(!box||!stats)return;
  if(state.library?.totalPhotos===0){
   box.hidden=true;stats.replaceChildren();if(people){people.hidden=true;people.replaceChildren()}
   return;
  }
  if(state.failed.library){
   stats.innerHTML=`<div class="ov-row ov-failed"><div class="ov-row-text"><small>${esc(CHECK_FAILED)}</small></div></div>`;
   if(people){people.hidden=true;people.replaceChildren()}
   box.hidden=false;
   return;
  }
  const lib=state.library;
  if(!lib){box.hidden=true;return}
  const n=v=>v.toLocaleString(Locale.locale);
  const albumHref=$('.brand')?.getAttribute?.('href')||'/';
  const videos=typeof AdminCounts!=='undefined'&&typeof AdminCounts.videos==='function'?AdminCounts.videos(lib):0;
  const photos=Math.max(0,(lib.totalPhotos||0)-videos);
  const trips=Number.isInteger(lib.totalTrips)?lib.totalTrips:(lib.years||[]).reduce((s,y)=>s+(Number(y?.trips)||0),0);
  const yr=yearsSummary(lib);
  const tiles=[
   {label:'Photos',value:n(photos),href:albumHref},
   {label:'Videos',value:n(videos),href:albumHref},
   {label:'Events',value:n(lib.totalEvents||0),href:albumHref},
   {label:'Trips',value:n(trips),href:albumHref+(albumHref.includes('?')?'&':'?')+'kind=trip'},
  ];
  if(yr)tiles.push({label:'Years',value:yr.text,href:yr.unknown?albumHref+(albumHref.includes('?')?'&':'?')+'year=unknown':albumHref});
  stats.innerHTML=tiles.map(t=>`<a class="ov-stat" href="${esc(t.href)}"><strong>${esc(t.value)}</strong><span>${esc(t.label)}</span></a>`).join('');
  if(people){
   const groups=peopleGroups(window.AlbumSettings?.members);
   if(groups.length){
    people.innerHTML=groups.map(g=>`<a class="ov-pill" href="#admin-members"><span>${esc(g.label)}</span><strong>${esc(n(g.count))}</strong></a>`).join('');
    people.hidden=false;
   }else{
    people.hidden=true;people.replaceChildren();
   }
  }
  box.hidden=false;
 }

 function drawImports(){
  const box=$('#care-imports'),list=$('#ov-imports-list');
  if(!box||!list)return;
  if(state.library?.totalPhotos===0){box.hidden=true;list.replaceChildren();return}
  if(state.failed.imports){
   list.innerHTML=`<div class="ov-row ov-failed"><div class="ov-row-text"><small>${esc(CHECK_FAILED)}</small></div></div>`;
   box.hidden=false;
   syncCalm();
   return;
  }
  if(!state.loaded.imports){box.hidden=true;return}
  const rows=(Array.isArray(state.imports?.imports)?state.imports.imports:[]).slice(0,3);
  if(!rows.length){box.hidden=true;list.replaceChildren();syncCalm();return}
  list.innerHTML=rows.map(imp=>{
   const day=formatDay(imp.created);
   const who=importWho(imp.sender);
   const left=[day,who].filter(Boolean).join(' · ');
   return `<div class="ov-row ov-import-row"><div class="ov-row-text"><strong>${esc(left)}</strong></div><span class="ov-import-count">${importResult(imp)}</span></div>`;
  }).join('');
  box.hidden=false;
  syncCalm();
 }

 function drawBackupLine(){
  const line=$('#care-backup-line');
  if(!line)return;
  const copy=state.backup;
  if(state.library?.totalPhotos===0||!state.loaded.backup||state.failed.backup||!copy||backupProblem(copy)){
   line.hidden=true;line.textContent='';
   return;
  }
  if(copy.running){
   line.innerHTML=`<a href="#admin-backup">${esc('Backup in progress…')}</a>`;
   line.hidden=false;
   return;
  }
  if(copy.last?.ok&&copy.last.at){
   line.innerHTML=`<a href="#admin-backup">${esc('Last backup: ')}${esc(formatDayTime(copy.last.at))}</a>`;
   line.hidden=false;
   return;
  }
  line.hidden=true;line.textContent='';
 }

 function drawDecisions(){
  const lib=state.library,inbox=state.inbox,empty=lib?.totalPhotos===0;
  const feature=$('.care-feature'),head=$('.care-list-head'),list=$('#care-tasks'),opt=$('#care-optional'),calm=$('#care-calm');
  if(!list)return;
  if(empty){
   if(feature)feature.hidden=false;
   if(calm)calm.hidden=true;
   if(head)head.hidden=false;
   list.hidden=false;
   if(opt)opt.hidden=true;
   return;
  }
  if(feature)feature.hidden=true;
  if(opt)opt.hidden=true;
  list.replaceChildren();
  if(state.failed.inbox){
   const row=document.createElement('div');
   row.className='ov-row ov-failed';
   row.innerHTML=`<div class="ov-row-text"><small>${esc(CHECK_FAILED)}</small></div>`;
   list.append(row);
   list.hidden=false;
   if(head)head.hidden=false;
   syncCalm();
   return;
  }
  const items=decisions(inbox,lib);
  const n=v=>v.toLocaleString(Locale.locale);
  for(const item of items){
   const row=document.createElement('div');
   row.className='ov-row';
   row.innerHTML=`<div class="ov-row-text"><strong>${esc(item.title)} · ${esc(n(item.amount))}</strong><small>${esc(item.description)}</small></div><a class="ov-btn${item.primary?' primary-sm':''}" href="${esc(careLink(item.key))}">${esc(item.action)}</a>`;
   list.append(row);
  }
  const hasItems=items.length>0;
  list.hidden=!hasItems;
  if(head)head.hidden=!hasItems;
  syncCalm();
 }

 function drawUnreadable(){
  const box=$('#care-unreadable'),list=$('#unreadable-list'),count=$('#unreadable-count'),allBtn=$('#unreadable-done-all');
  if(!box||!list)return;
  if(state.failed.unreadable){
   if(count)count.hidden=true;
   if(allBtn)allBtn.hidden=true;
   list.innerHTML=`<div class="ov-row ov-failed"><div class="ov-row-text"><small>${esc(CHECK_FAILED)}</small></div></div>`;
   box.hidden=false;
   syncCalm();
   return;
  }
  const items=Array.isArray(state.unreadable?.items)?state.unreadable.items:[];
  if(!items.length){box.hidden=true;list.replaceChildren();syncCalm();return}
  if(count){count.hidden=false;count.textContent=items.length.toLocaleString(Locale.locale)}
  if(allBtn)allBtn.hidden=false;
  list.innerHTML=items.map(item=>{
   const day=item.day?` <span class="err-meta">· ${esc(formatDay(item.day))}</span>`:'';
   return `<div class="ov-row" data-unreadable-kind="${esc(item.kind)}" data-unreadable-id="${esc(item.id)}"><div class="ov-row-text"><strong>${esc(item.name)}${day}</strong><div class="err-reason">${esc(Locale.error(item.reason))}</div><small>${esc(Locale.error(item.advice))}</small></div><button type="button" class="ov-btn" data-unreadable-done>Done</button></div>`;
  }).join('');
  box.hidden=false;
  syncCalm();
 }

 function drawNotices(){
  const box=$('#care-notices');
  if(!box)return;
  const cards=[];
  if(state.failed.backup){
   cards.push(`<div class="ov-alert ov-failed" data-notice="backup-error"><strong>Backup</strong><p>${esc(CHECK_FAILED)}</p></div>`);
  }else{
   const bk=backupProblem(state.backup);
   if(bk){
    const extra=(bk.kind==='sameDisk'||bk.kind==='none')?'<button type="button" class="ov-btn" data-backup-other-copy="1">I keep another copy</button>':'';
    const action=bk.action||'Open Backup';
    cards.push(`<div class="ov-alert" data-notice="${esc(bk.kind)}"><strong>${esc(bk.title)}</strong><p>${esc(bk.text)}</p><div class="ov-alert-btns"><a class="ov-btn primary-sm" href="#admin-backup">${esc(action)}</a>${extra}</div></div>`);
   }
  }
  if(state.failed.ready){
   cards.push(`<div class="ov-alert ov-failed" data-notice="ready-error"><strong>Secure connection</strong><p>${esc(CHECK_FAILED)}</p></div>`);
  }else{
   const sec=secureProblem(state.ready);
   if(sec){
    cards.push(`<div class="ov-alert" data-notice="secure"><strong>${esc(sec.title)}</strong><p>${esc(sec.text)}</p><div class="ov-alert-btns"><a class="ov-btn" href="${esc(sec.href)}" target="_blank" rel="noopener noreferrer">${esc(sec.action)}</a></div></div>`);
   }
  }
  box.innerHTML=cards.join('');
  box.hidden=!cards.length;
  drawBackupLine();
  syncCalm();
 }

 function syncCalm(){
  const calm=$('#care-calm');
  if(!calm)return;
  if(state.library?.totalPhotos===0){calm.hidden=true;return}
  // Work that still runs or has failed stands in its own box; "up to date" beside it would be wrong.
  if($('#album-processing')?.hidden===false||state.backup?.running){calm.hidden=true;return}
  for(const k of ['library','inbox','unreadable','backup','ready','imports']){
   if(!state.loaded[k]||state.failed[k]){calm.hidden=true;return}
  }
  const hasDecisions=decisions(state.inbox,state.library).length>0;
  const hasUnreadable=(state.unreadable?.items?.length||0)>0;
  const hasNotice=!!backupProblem(state.backup)||!!secureProblem(state.ready);
  calm.hidden=hasDecisions||hasUnreadable||hasNotice;
 }

 function drawBackupOtherCopy(copy){
  const box=$('#backup-other-copy');
  if(!box)return;
  box.hidden=!copy?.otherCopy;
 }

 async function markDone(payload,button){
  if(button)button.disabled=true;
  try{
   state.unreadable=await api('/api/admin/unreadable/done',payload);
   state.loaded.unreadable=true;state.failed.unreadable=false;
   drawUnreadable();
   if(typeof loadImports==='function')loadImports();
  }catch(err){
   if(button)button.disabled=false;
   if(typeof toast==='function')toast(err.message);
  }
 }

 async function setOtherCopy(accepted,button){
  if(button)button.disabled=true;
  try{
   const next=await api('/api/admin/backup/other-copy',{accepted});
   state.backup=next;state.loaded.backup=true;state.failed.backup=false;
   if(typeof backup!=='undefined')backup=next;
   drawNotices();
   drawBackupOtherCopy(next);
   if(typeof toast==='function')toast(accepted?'Backup reminder turned off':'Backup reminder turned on');
  }catch(err){
   if(button)button.disabled=false;
   if(typeof toast==='function')toast(err.message);
  }
 }

 function bind(){
  const un=$('#care-unreadable');
  if(un&&!un.dataset.bound){
   un.dataset.bound='1';
   un.addEventListener('click',ev=>{
    const all=ev.target.closest('#unreadable-done-all');
    if(all){markDone({all:true},all);return}
    const one=ev.target.closest('[data-unreadable-done]');
    const row=one?.closest('[data-unreadable-id]');
    if(row)markDone({kind:row.dataset.unreadableKind,id:row.dataset.unreadableId},one);
   });
  }
  const nt=$('#care-notices');
  if(nt&&!nt.dataset.bound){
   nt.dataset.bound='1';
   nt.addEventListener('click',ev=>{
    const btn=ev.target.closest('[data-backup-other-copy]');
    if(btn)setOtherCopy(true,btn);
   });
  }
  const undo=$('#backup-other-copy-undo');
  if(undo&&!undo.dataset.bound){
   undo.dataset.bound='1';
   undo.onclick=()=>setOtherCopy(false,undo);
  }
 }

 function update(part,value,version){
  if(version!==state.version)return;
  if(value===null||value===undefined){
   state[part]=null;state.loaded[part]=false;state.failed[part]=true;
  }else{
   state[part]=value;state.loaded[part]=true;state.failed[part]=false;
  }
  if(part==='inbox')setNewBadge(value);
  if(part==='library'){drawDecisions();drawNumbers();drawImports();drawBackupLine()}
  else if(part==='inbox')drawDecisions();
  if(part==='unreadable')drawUnreadable();
  if(part==='backup'||part==='ready')drawNotices();
  if(part==='backup')drawBackupOtherCopy(value);
  if(part==='imports')drawImports();
 }

 async function load(version,hooks){
  bind();reset(version);
  const optional=async path=>{try{return await api(path,undefined,hooks.signal)}catch{return null}};
  let library=null,inbox=null,copy=null;
  const redraw=()=>{if(hooks.current()&&library?.totalPhotos===0)hooks.drawEmpty(library,inbox,null,copy)};
  const pLib=optional('/api/library').then(album=>{
   if(!hooks.current())return;
   library=Number.isInteger(album?.totalPhotos)&&Number.isInteger(album?.totalEvents)?album:null;
   hooks.onLibrary(library);
   update('library',library,version);redraw();
  });
  const pInbox=optional('/api/admin/inbox').then(raw=>{
   if(!hooks.current())return;
   inbox=[raw?.review,raw?.held?.copy,raw?.held?.frame,raw?.held?.unsure].every(Number.isInteger)?raw:null;
   hooks.onInbox(inbox);
   update('inbox',inbox,version);redraw();
  });
  const pUn=optional('/api/admin/unreadable').then(u=>{if(hooks.current())update('unreadable',u&&Array.isArray(u.items)?u:null,version)});
  const pBk=optional('/api/admin/backup').then(c=>{if(!hooks.current())return;copy=typeof c?.running==='boolean'?c:null;update('backup',copy,version);redraw()});
  const pRd=optional('/api/admin/ready?point=secure').then(r=>{if(hooks.current())update('ready',r&&Array.isArray(r.points)?r:null,version)});
  const pImp=optional('/api/admin/imports?limit=3').then(r=>{if(hooks.current())update('imports',r&&Array.isArray(r.imports)?r:null,version)});
  await Promise.all([pLib,pInbox,pUn,pBk,pRd,pImp]);
  if(hooks.current())hooks.onDone(library,inbox,null,copy);
 }

 return {clear,reset,bind,syncCalm,update,load,decisions,backupProblem,secureProblem,drawBackupOtherCopy,drawNumbers,drawImports,drawBackupLine,formatDay,formatDayTime,importWho,importResult,peopleGroups,yearsSummary,setNewBadge,refreshNewBadge};
})();
window.AdminOverview=AdminOverview;
