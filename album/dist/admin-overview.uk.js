// Progressive Overview: renders immediately and fills each section as its request returns.
// Shows only what needs a decision, then unreadable files with Done, then backup/HTTPS only when needed.
// Loaded before admin.js, whose $, api, esc, Locale, careLink, backupFailure, stalledBackup, drillFailed, missingVideos, readyInfo, toast and navigation it uses once running.
const AdminOverview=(()=>{
 const OLD_BACKUP_MS=7*86400*1000;
 const CHECK_FAILED='Не вдалося перевірити. Оновіть сторінку, щоб спробувати ще раз.';
 let opened=false;
 let state={library:null,inbox:null,unreadable:null,backup:null,ready:null,loaded:{},failed:{},version:0};

 function setNewBadge(inbox){
  const badge=$('#nav-new-count');
  if(!badge)return;
  const waiting=inbox?.held;
  const uploads=waiting?(waiting.copy||0)+(waiting.frame||0)+(waiting.unsure||0)+(waiting.video||0):0;
  const count=uploads+(inbox?.review||0);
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
  state={library:null,inbox:null,unreadable:null,backup:null,ready:null,loaded:{},failed:{},version:0};
  setNewBadge(null);
 }

 function reset(version){
  state.version=version;
  if(!opened){
   opened=true;
   state={library:null,inbox:null,unreadable:null,backup:null,ready:null,loaded:{},failed:{},version};
   const totals=$('#care-totals');
   if(totals&&!totals.textContent)totals.textContent='Перевіряємо…';
   const un=$('#care-unreadable');if(un)un.hidden=true;
   const nt=$('#care-notices');if(nt)nt.hidden=true;
   const calm=$('#care-calm');if(calm)calm.hidden=true;
  }
 }

 function formatDay(day){
  if(!day)return '';
  const d=new Date(String(day).slice(0,10)+'T12:00:00');
  return Number.isFinite(d.getTime())?d.toLocaleDateString(Locale.locale,{day:'numeric',month:'short',year:'numeric'}):String(day);
 }

 function decisions(inbox,library){
  if(!inbox||library?.totalPhotos===0)return [];
  const waiting=inbox.held,uploads=waiting?waiting.copy+waiting.frame+waiting.unsure+(waiting.video||0):0;
  const out=[];
  if(uploads>0)out.push({key:'held',title:'Розібрати імпорт',description:'Перевірте імена, дати, документи, знімки екрана, приватні фото й відео.',amount:uploads,action:'Переглянути фото',primary:true});
  if(inbox.review>0)out.push({key:'review',title:'Перевірити приватність фото',description:'Вирішіть, чи варто показувати позначені фото в альбомі.',amount:inbox.review,action:'Перевірити фото',primary:!out.length});
  if(inbox.tripQuestions>0)out.push({key:'homes',title:'Фото для розгляду',description:'Виберіть, куди додати фото, які можуть належати до подорожі.',amount:inbox.tripQuestions,action:'Перевірити фото з подорожей',primary:!out.length});
  if(inbox.peopleChecks>0)out.push({key:'people',title:'Перевірка облич',description:'Перевіряйте по десять облич за раз. Лише ви можете додати ім’я.',amount:inbox.peopleChecks,action:'Почати перевірку',primary:!out.length});
  return out;
 }

 function backupProblem(copy){
  if(!copy)return null;
  if(!copy.folder){
   if(copy.otherCopy)return null;
   return {kind:'none',title:'Резервної копії ще немає',text:'Якщо цей комп’ютер або диск вийде з ладу, фото й зміни в альбомі можуть зникнути. Виберіть теку на іншому диску або повідомте, що зберігаєте іншу копію окремо.',action:'Вибрати теку'};
  }
  if(copy.stalled)return {kind:'stalled',title:'Копіювання зупинилося',text:stalledBackup(copy)};
  if(copy.running)return null;
  if(copy.last&&copy.last.ok===false)return {kind:'failed',title:'Не вдалося створити копію',text:backupFailure(copy.last)};
  if(drillFailed(copy))return {kind:'drill',title:'Помилка перевірки відновлення',text:'Збережіть оригінал альбому. Перевірте резервну копію перед відновленням.'};
  if(copy.last?.videosMissing?.count)return {kind:'videos',title:'Бракує відео',text:missingVideos(copy.last)};
  if(copy.last?.ok&&copy.last.at){
   const ms=Date.parse(copy.last.at);
   if(Number.isFinite(ms)&&Date.now()-ms>OLD_BACKUP_MS){
    const day=new Date(ms).toLocaleDateString(Locale.locale,{dateStyle:'medium'});
    return {kind:'old',title:'Резервна копія застаріла',text:`Останню резервну копію збережено ${day}. Перевірте, чи під’єднано диск для резервних копій.`};
   }
  }
  if(copy.sameDisk&&!copy.otherCopy){
   return {kind:'sameDisk',title:'Резервна копія на тому ж диску',text:'Тека резервної копії лежить на тому ж диску, що й альбом. Якщо диск вийде з ладу, зникнуть обидві копії. Виберіть окремий диск або повідомте, що зберігаєте іншу копію окремо.'};
  }
  return null;
 }

 function secureProblem(ready){
  const points=Array.isArray(ready?.points)?ready.points:[];
  const sec=points.find(p=>p&&p.id==='secure'&&p.state==='needs');
  if(!sec)return null;
  const info=typeof readyInfo==='function'?readyInfo(sec):null;
  return {title:'Захищене з’єднання',text:info?.needs||'Відкрийте альбом через HTTPS, щоб паролі залишалися приватними.',href:'/https-guide.txt',action:'Відкрити інструкцію HTTPS'};
 }

 function drawDecisions(){
  const lib=state.library,inbox=state.inbox,empty=lib?.totalPhotos===0;
  const feature=$('.care-feature'),head=$('.care-list-head'),list=$('#care-tasks'),opt=$('#care-optional'),calm=$('#care-calm');
  if(!list)return;
  if(empty){
   if(feature)feature.hidden=false;
   if(calm)calm.hidden=true;
   if(head)head.hidden=false;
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
   return `<div class="ov-row" data-unreadable-kind="${esc(item.kind)}" data-unreadable-id="${esc(item.id)}"><div class="ov-row-text"><strong>${esc(item.name)}${day}</strong><div class="err-reason">${esc(Locale.error(item.reason))}</div><small>${esc(Locale.error(item.advice))}</small></div><button type="button" class="ov-btn" data-unreadable-done>Готово</button></div>`;
  }).join('');
  box.hidden=false;
  syncCalm();
 }

 function drawNotices(){
  const box=$('#care-notices');
  if(!box)return;
  const cards=[];
  if(state.failed.backup){
   cards.push(`<div class="ov-alert ov-failed" data-notice="backup-error"><strong>Резервна копія</strong><p>${esc(CHECK_FAILED)}</p></div>`);
  }else{
   const bk=backupProblem(state.backup);
   if(bk){
    const extra=(bk.kind==='sameDisk'||bk.kind==='none')?'<button type="button" class="ov-btn" data-backup-other-copy="1">Маю іншу копію</button>':'';
    const action=bk.action||'Відкрити «Резервна копія»';
    cards.push(`<div class="ov-alert" data-notice="${esc(bk.kind)}"><strong>${esc(bk.title)}</strong><p>${esc(bk.text)}</p><div class="ov-alert-btns"><a class="ov-btn primary-sm" href="#admin-backup">${esc(action)}</a>${extra}</div></div>`);
   }
  }
  if(state.failed.ready){
   cards.push(`<div class="ov-alert ov-failed" data-notice="ready-error"><strong>Захищене з’єднання</strong><p>${esc(CHECK_FAILED)}</p></div>`);
  }else{
   const sec=secureProblem(state.ready);
   if(sec){
    cards.push(`<div class="ov-alert" data-notice="secure"><strong>${esc(sec.title)}</strong><p>${esc(sec.text)}</p><div class="ov-alert-btns"><a class="ov-btn" href="${esc(sec.href)}" target="_blank" rel="noopener noreferrer">${esc(sec.action)}</a></div></div>`);
   }
  }
  box.innerHTML=cards.join('');
  box.hidden=!cards.length;
  syncCalm();
 }

 function syncCalm(){
  const calm=$('#care-calm');
  if(!calm)return;
  if(state.library?.totalPhotos===0){calm.hidden=true;return}
  // Work that still runs or has failed stands in its own box; "up to date" beside it would be wrong.
  if($('#album-processing')?.hidden===false){calm.hidden=true;return}
  for(const k of ['library','inbox','unreadable','backup','ready']){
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
   if(typeof toast==='function')toast(accepted?'Нагадування про резервну копію вимкнено':'Нагадування про резервну копію увімкнено');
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
  if(part==='library'||part==='inbox')drawDecisions();
  if(part==='unreadable')drawUnreadable();
  if(part==='backup'||part==='ready')drawNotices();
  if(part==='backup')drawBackupOtherCopy(value);
 }

 async function load(version,hooks){
  bind();reset(version);
  const optional=async path=>{try{return await api(path,undefined,hooks.signal)}catch{return null}};
  let library=null,inbox=null,groups=null,copy=null;
  const redraw=()=>{if(hooks.current()&&library?.totalPhotos===0)hooks.drawEmpty(library,inbox,groups,copy)};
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
  const pSer=optional(hooks.seriesPath).then(g=>{if(!hooks.current())return;groups=g?.available===false||(g?.available===true&&Number.isInteger(g.open))?g:null;redraw()});
  const pBk=optional('/api/admin/backup').then(c=>{if(!hooks.current())return;copy=typeof c?.running==='boolean'?c:null;update('backup',copy,version);redraw()});
  const pRd=optional('/api/admin/ready?point=secure').then(r=>{if(hooks.current())update('ready',r&&Array.isArray(r.points)?r:null,version)});
  await Promise.all([pLib,pInbox,pUn,pSer,pBk,pRd]);
  if(hooks.current())hooks.onDone(library,inbox,groups,copy);
 }

 return {clear,reset,bind,syncCalm,update,load,decisions,backupProblem,secureProblem,drawBackupOtherCopy,formatDay,setNewBadge,refreshNewBadge};
})();
window.AdminOverview=AdminOverview;
