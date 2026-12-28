'use strict';
let settings=null,chosenDesign='light';
const designCards={
 light:{name:'Світле',note:'Теплий папір і темно-зелений текст'},
 dark:{name:'Темне',note:'Глибоке темне тло, фото без затемнення'},
 christmas:{name:'Різдвяне',note:'Хвойна гілка, золоті акценти й теплі вогники'}
};
function designList(){return window.SiteSettings?.DESIGNS||['light','dark','christmas']}
function resolveSiteDesign(site){
 if(window.SiteSettings?.resolveDesign)return window.SiteSettings.resolveDesign(site);
 if(site&&typeof site.design==='string'&&designList().includes(site.design))return site.design;
 return site&&site.festive?'christmas':'light';
}
function applyPreviewDesign(design){
 const valid=designList().includes(design)?design:'light';
 chosenDesign=valid;
 if(window.SiteSettings?.applyDesign)window.SiteSettings.applyDesign(document,valid);
 else{
  document.documentElement.dataset.design=valid;
  if(valid==='christmas')document.documentElement.dataset.festive='christmas';
  else delete document.documentElement.dataset.festive;
 }
 const box=$('#settings-designs');
 if(box)for(const card of box.querySelectorAll('.design-card'))card.classList.toggle('is-selected',card.dataset.designCard===valid);
}
function restoreSavedDesign(){
 const saved=settings?.site||window.AlbumSettings?.site;
 if(saved)applyPreviewDesign(resolveSiteDesign(saved));
}
function renderSettings(){
 const site=settings.site,langs=[...site.languages].sort((a,b)=>(b===Locale.lang)-(a===Locale.lang)),field=(lang,key,label,max)=>`<label>${label}<input name="${key}.${esc(lang)}" maxlength="${max}" value="${esc(site[key][lang]||'')}"></label>`;
 $('#settings-languages').innerHTML=langs.map(l=>`<fieldset class="settings-language"><legend>${esc(languageNames[l]||l)}${l===site.sourceLanguage?' · основна мова':''}</legend>${field(l,'title','Назва альбому',60)}${field(l,'caption','Підпис під назвою',80)}${field(l,'uploadNote','Пояснення на сторінці завантаження (можна залишити порожнім)',300)}</fieldset>`).join('');
 const active=resolveSiteDesign(site);
 chosenDesign=active;
 const designsBox=$('#settings-designs');
 if(designsBox){
  designsBox.innerHTML=designList().map(id=>{
   const info=designCards[id]||{name:id,note:''};
   return `<label class="design-card${id===active?' is-selected':''}" data-design-card="${esc(id)}"><input type="radio" name="design" value="${esc(id)}"${id===active?' checked':''}><span class="design-swatch design-swatch-${esc(id)}" aria-hidden="true"><span class="swatch-bar"><i></i></span><span class="swatch-grid"><span></span><span></span></span></span><strong>${esc(info.name)}</strong><small>${esc(info.note)}</small></label>`;
  }).join('');
  designsBox.onchange=ev=>{
   const input=ev.target?.closest?.('input[name="design"]')||(ev.target?.name==='design'?ev.target:null);
   if(input)applyPreviewDesign(input.value);
  };
 }
 $('#settings-error').textContent='';
 // Show the new name and design on this page too, without a reload.
 if(window.AlbumSettings&&window.SiteSettings){Object.assign(window.AlbumSettings.site,site);window.SiteSettings.apply(document,window.AlbumSettings)}
 else applyPreviewDesign(active);
}
async function loadSettings(){
 const version=navigation;
 const [next,ready]=await Promise.all([api('/api/admin/settings',undefined,tabSignal()),api('/api/admin/ready',undefined,tabSignal()).catch(()=>null)]);
 if(version!==navigation)return;
 settings=next;renderSettings();rememberForm('settings');drawReady(ready);
}
$('#settings-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target;
 const pickedDesign=f.elements.design?.value||chosenDesign||'light';
 const validDesign=designList().includes(pickedDesign)?pickedDesign:'light';
 const body={design:validDesign,festive:validDesign==='christmas'};
 for(const key of ['title','caption','uploadNote']){body[key]={};for(const l of settings.site.languages)body[key][l]=f.elements[key+'.'+l].value}
 try{const r=await api('/api/admin/settings',body);rememberForm('settings');toast(r.changed.length?'Налаштування збережено':'Змін немає');await load()}catch(err){$('#settings-error').textContent=err.message}
};
$('#settings-reset').onclick=async()=>{
 if(!await askAdmin('settings','Скинути налаштування альбому?','Повернути початкові',
  'Назва альбому, підписи й оформлення повернуться до початкових налаштувань.',{danger:true}))return;
 try{await api('/api/admin/settings/reset',{});rememberForm('settings');toast('Налаштування повернуто до початкових');await load()}catch(err){$('#settings-error').textContent=err.message}};
let family=null;
const MEMBER_GROUPS=['family','relatives','friends','pets'];
const MEMBER_GROUP_LABELS={family:'Родина',relatives:'Родичі',friends:'Друзі',pets:'Тварини'};
function resolveMemberGroup(m){
 if(m&&m.kind==='pet')return 'pets';
 if(m&&['family','relatives','friends'].includes(m.group))return m.group;
 return 'family';
}
// Keep existing import keys stable. Offer a readable, unique suggestion
// when a new name is entered, including a fallback for non-Latin names.
function suggestedCode(name, taken){
 const stem=name.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
  .replace(/[^a-z0-9]+/g,'-').replace(/^[^a-z]+/,'').slice(0,26).replace(/-$/,'') || 'person';
 let code=stem;
 for(let i=2;taken.has(code);i++)code=stem+'-'+i;
 return code;
}
function memberBlock(m,isNew){return AdminFamily.card(m,isNew)}
function syncMemberGroups(){AdminFamily.syncGroups()}
function fillCodes(){
 const taken=new Set(family.members.map(m=>m.id));
 const fresh=[...document.querySelectorAll('#members-list [data-member=""]')];
 for(const row of fresh){
  const field=row.querySelector('[name=id]');
  if(field.dataset.custom && field.value.trim())taken.add(field.value.trim());
 }
 for(const row of fresh){
  const field=row.querySelector('[name=id]');
  if(field.dataset.custom && field.value.trim())continue;
  field.value=suggestedCode(row.querySelector('[data-main-name]')?.value.trim()||[...row.querySelectorAll('[name^="name."]')].map(i=>i.value.trim()).find(Boolean)||'',taken);
  taken.add(field.value);
 }
}
// A library name represents a set of tags. Never rewrite a photo or silently transfer face decisions.
function correctedMembers(list,source,from,to,tag){
 const a=list.find(m=>m.id===from),b=list.find(m=>m.id===to);
 if(!a||!b||a===b||a.kind==='pet'||b.kind==='pet')return null;
 const combine=tag===null;
 const primary=a.name[source]||Object.values(a.name).find(Boolean)||'';
 if(!combine&&(!a.aliases.includes(tag)||tag.toLowerCase()===primary.toLowerCase()))return null;
 if(combine&&a.birthday&&b.birthday&&a.birthday!==b.birthday)return null;
 const moved=combine?a.aliases:[tag];
 const members=list.filter(m=>m!==a||!combine).map(m=>{
  if(m===a)return {...m,aliases:m.aliases.filter(t=>t!==tag)};
  if(m===b)return {...m,aliases:[...m.aliases,...moved],birthday:m.birthday||(combine?a.birthday:'')};
  return m;
 });
 return {members,moved,combine,a,b};
}
function familyEntries(list){
 return list.map(({use,...entry})=>entry);
}
let correctionUndo=null,editingFamily=false;
function prepareCorrection(){
 const area=$('#family-correction');
 if(!area||!family?.revision)return;
 const people=family.members.filter(m=>m.kind!=='pet'),lang=family.sourceLanguage;
 const from=$('#correction-from'),to=$('#correction-to'),tag=$('#correction-tag');
 const apply=$('#correction-apply'),cancel=$('#correction-cancel'),undo=$('#correction-undo'),review=$('#correction-review');
 const summary=$('#correction-preview'),err=$('#correction-error');
 const called=(m,first=Locale.lang)=>m.name[first]||m.name[lang]||Object.values(m.name).find(Boolean)||m.id;
 const option=m=>`<option value="${esc(m.id)}">${esc(called(m))}</option>`;
 let pending=null;
 editingFamily=false;
 area.hidden=people.length<2&&!correctionUndo;
 function reset(){
  pending=null;
  summary.replaceChildren();err.textContent='';
  apply.hidden=cancel.hidden=true;
  review.hidden=people.length<2;
  undo.hidden=!correctionUndo;
  from.disabled=to.disabled=tag.disabled=people.length<2;
 }
 function fill(){
  reset();
  const person=people.find(m=>m.id===from.value);
  if(!person)return;
  to.innerHTML='<option value="">Виберіть людину</option>'+people.filter(m=>m!==person).map(option).join('');
  tag.innerHTML='<option value="">Виберіть ім’я</option>'+
   person.aliases.filter(t=>t.toLowerCase()!==called(person,lang).toLowerCase()).map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join('')+
   '<option value="all">Усі: це одна людина, записана двічі</option>';
 }
 from.innerHTML=people.map(option).join('');fill();
 from.onchange=fill;to.onchange=tag.onchange=cancel.onclick=reset;
 function ready(){
  if(!editingFamily)return true;
  err.textContent='Спочатку збережіть інші зміни в розділі «Родина».';
  return false;
 }
 review.onclick=()=>{
  reset();
  if(!ready())return;
  if(!tag.value||!to.value){err.textContent='Виберіть ім’я та людину, якій його передати.';return}
  const choice=tag.value==='all'?null:tag.selectedOptions[0].textContent;
  pending=correctedMembers(family.members,lang,from.value,to.value,choice);
  if(!pending){err.textContent='Спочатку перевірте обидва профілі та дати народження.';return}
  const {a,b,moved,combine}=pending;
  const note=combine?'Перший профіль буде видалено. Другий збереже своє ім’я, код і групу.':'Обидва профілі залишаться в розділі «Родина».';
  summary.innerHTML=`<p><strong>${esc(called(a))} → ${esc(called(b))}</strong></p><ul>${moved.map(t=>`<li>${esc(t)} · ${photoWord(a.use[t]||0)}</li>`).join('')}</ul><p>${note}</p><p>Початкові позначки з бібліотеки залишаться на фото. Зміну можна скасувати тут до виходу або наступного редагування.</p>`;
  apply.hidden=cancel.hidden=false;
  from.disabled=to.disabled=tag.disabled=true;
  review.hidden=undo.hidden=true;
  apply.focus();
 };
 async function save(list,restore){
  if(!list||!ready()||area.inert)return;
  const previous=family,form=$('#members-form');
  area.inert=form.inert=true;
  try{
   const next=await api('/api/admin/members',{members:familyEntries(list),revision:previous.revision});
   if(family!==previous||activeTool!=='members')return;
   correctionUndo=restore?null:previous.members;
   family=next;
   if(window.AlbumSettings)window.AlbumSettings.members=next.members.map(({use,birthday,...m})=>m);
   renderMembers();
   summary.textContent=restore?'Виправлення скасовано':'Склад родини збережено';
   toast(summary.textContent);
  }catch(e){
   err.textContent=e.status===409?'Склад родини або позначки на фото змінилися. Оновіть сторінку й перевірте ще раз.':e.message;
  }finally{area.inert=form.inert=false}
 }
 apply.onclick=()=>save(pending?.members,false);
 undo.onclick=()=>save(correctionUndo,true);
}
// Leave the fields and their order intact, including native validation of a closed row.
function setupProfiles(){AdminFamily.setup()}
function renderMembers(){
 prepareCorrection();
 const buckets=Object.fromEntries(MEMBER_GROUPS.map(g=>[g,[]]));
 for(const m of family.members)buckets[resolveMemberGroup(m)].push(m);
 $('#members-list').innerHTML=MEMBER_GROUPS.map(g=>`<section class="member-group" data-group="${g}"><h3>${MEMBER_GROUP_LABELS[g]}</h3><p class="muted member-group-empty"${buckets[g].length?' hidden':''}>У цій групі поки нікого немає.</p><div class="member-group-items">${buckets[g].map(m=>memberBlock(m,false)).join('')}</div></section>`).join('');
 syncMemberGroups();setupProfiles();
 window.AdminFamily?.setDirty?.(false);
 if(typeof ImportPeople!=='undefined')ImportPeople.render?.();
 $('#members-error').textContent='';
}
async function loadMembers(){
 const version=navigation;
 const next=await api('/api/admin/members',undefined,tabSignal());
 if(version!==navigation)return;
 family=next;correctionUndo=null;renderMembers();
}
$('#members-form').addEventListener('input',()=>{editingFamily=true;window.AdminFamily?.setDirty?.(true)});
$('#members-form').addEventListener('change',()=>{editingFamily=true;window.AdminFamily?.setDirty?.(true)});
$('#members-form').addEventListener('click',e=>{
 if(e.target.closest('#member-add,#pet-add,[data-member-move],[data-member-remove]')){editingFamily=true;window.AdminFamily?.setDirty?.(true)}
});
function addMemberRow(kind){
 const isPet=kind==='pet';
 const group=isPet?'pets':'relatives';
 const container=$(`#members-list .member-group[data-group="${group}"] .member-group-items`);
 if(!container)return;
 container.insertAdjacentHTML('beforeend',memberBlock({id:'',name:{},aliases:[],use:{},kind:isPet?'pet':'person',group},true));
 fillCodes();
 syncMemberGroups();
 setupProfiles();
 editingFamily=true;window.AdminFamily?.setDirty?.(true);
 container.lastElementChild?.querySelector('[data-main-name]')?.focus();
}
$('#member-add').onclick=()=>addMemberRow('person');
$('#pet-add')?.addEventListener('click',()=>addMemberRow('pet'));
$('#members-cancel')?.addEventListener('click',()=>{
 editingFamily=false;window.AdminFamily?.setDirty?.(false);
 if(family)renderMembers();
});
$('#members-list').addEventListener('input',ev=>{
 if(ev.target.name==='id')ev.target.dataset.custom='1';
 if(ev.target.hasAttribute('data-main-name'))fillCodes();
});
$('#members-list').addEventListener('change',ev=>{
 if(ev.target.name!=='group')return;
 const card=ev.target.closest('.member');
 if(!card||card.dataset.memberKind==='pet')return;
 const nextGroup=['family','relatives','friends'].includes(ev.target.value)?ev.target.value:'family';
 card.dataset.memberGroup=nextGroup;
 for(const el of card.querySelectorAll('.member-album-field,.member-album-hint'))el.hidden=nextGroup==='family';
 const dest=$(`#members-list .member-group[data-group="${nextGroup}"] .member-group-items`);
 if(dest&&card.parentElement!==dest)dest.append(card);
 syncMemberGroups();
 ev.target.focus();
});
$('#members-list').addEventListener('click',ev=>{
 const move=ev.target.closest('[data-member-move]');
 if(move){
  const card=move.closest('.member'),dir=Number(move.dataset.memberMove);
  const sibling=dir<0?card?.previousElementSibling:card?.nextElementSibling;
  if(card&&sibling&&sibling.classList.contains('member')){
   if(dir<0)sibling.before(card);else sibling.after(card);
   syncMemberGroups();
   move.focus();
  }
  return;
 }
 const b=ev.target.closest('[data-member-remove]');
 if(b){b.closest('.member').remove();syncMemberGroups()}
});
$('#members-form').onsubmit=async ev=>{
 ev.preventDefault();
 fillCodes();
 const members=[...document.querySelectorAll('#members-list .member')].map(f=>{
  const isPet=f.dataset.memberKind==='pet';
  const groupSel=f.querySelector('[name=group]');
  const group=isPet?'pets':(['family','relatives','friends'].includes(groupSel?.value)?groupSel.value:'family');
  const birth=f.querySelector('[name=birthday]');
  return {id:f.querySelector('[name=id]').value.trim(),
   name:Object.fromEntries(family.languages.map(l=>[l,f.querySelector(`[name="name.${l}"]`).value])),
   aliases:f.querySelector('[name=aliases]').value.split(',').map(s=>s.trim()).filter(Boolean),
   group,
   ...(isPet?{kind:'pet'}:{album:f.querySelector('[name=album]')?.checked!==false}),
   ...(birth&&birth.value!==birth.defaultValue?{birthday:birth.value.trim()}:{})};
 });
 try{const r=await api('/api/admin/members',{members,revision:family.revision});toast(r.changed.length?'Склад родини збережено':'Змін немає');if(window.AlbumSettings)window.AlbumSettings.members=r.members.map(({use,birthday,...m})=>m);familyChecked=true;editingFamily=false;window.AdminFamily?.setDirty?.(false);await load();if(activeTool==='members'){ImportPeople.load();window.AdminGrownUp?.load?.();$('#care-saved').hidden=false;$('#care-saved').scrollIntoView({block:'nearest'})}}catch(err){$('#members-error').textContent=err.status===409?'Склад родини або позначки на фото змінилися. Оновіть сторінку й перевірте ще раз.':err.message}
};
let accounts=null;
function renderAccounts(){
 const shared=accounts.shared,day=d=>new Date(d).toLocaleDateString(Locale.locale);
 $('#accounts-note').textContent=shared?'Зараз вхід за спільним паролем, який задали під час встановлення альбому. Створіть власний обліковий запис з іменем: тоді в журналі буде видно, хто що зробив, а пароль можна буде змінювати тут. Після створення спільний пароль перестане діяти, і потрібно буде увійти знову вже за іменем.':'Кожен адміністратор входить під своїм іменем і паролем. Забутий пароль можна задати знову лише командою на сервері (див. hosting/README.md).';
 $('#accounts-list').innerHTML=accounts.accounts.map(a=>`<div class="account" data-account="${esc(a.name)}"><strong>${esc(a.name)}</strong>${a.name===accounts.me?' <span class="muted">(це ви)</span>':''}<span class="muted">додано ${esc(day(a.created))}${a.updated!==a.created?', пароль змінено '+esc(day(a.updated)):''}</span>${accounts.accounts.length>1?'<button type="button" class="text-button" data-account-remove>Прибрати</button>':''}</div>`).join('');
 $('#password-form').hidden=shared;$('#account-form-title').textContent=shared?'Створити власний обліковий запис':'Додати адміністратора';
 $('#account-current-label').firstChild.textContent=shared?'Спільний пароль, яким ви увійшли':'Ваш поточний пароль';
 $('#admin-status').textContent=accounts.me?`Ви увійшли як ${accounts.me}.`:'Ви увійшли як адміністратор.';
}
let backup=null;
const size=b=>b>=1e9?(b/1e9).toFixed(1)+' ГБ':Math.max(1,Math.round(b/1e6))+' МБ';
function stalledBackup(copy){
 const started=new Date(copy.startedAt).toLocaleString(Locale.locale);
 const saved=copy.last?.ok?copy.last.at:copy.last?.lastSuccess;
 const previous=saved?'Остання успішна резервна копія' + ': ' + new Date(saved).toLocaleString(Locale.locale):'У цій теці ще не було жодної успішної резервної копії.';
 return 'Копіювання не просувається вже 15 хвилин. Перевірте диск або з’єднання з мережею.'+' '+'Початок копіювання'+' '+started+'. '+previous;
}
function originalGaps(last){
 return last?.ok&&Number.isInteger(last.missingOriginals)?'Фото без збереженого оригіналу'+' · '+last.missingOriginals:'';
}
function pendingTransfers(last){
 return last?.ok&&Number.isInteger(last.pendingUploads)?'Файлів для повторного надсилання після відновлення'+' · '+last.pendingUploads:'';
}
function backupFailure(last){
 const failed=new Date(last.at).toLocaleString(Locale.locale);
 const previous=last.lastSuccess? 'Остання успішна резервна копія' + ': ' + new Date(last.lastSuccess).toLocaleString(Locale.locale):'У цій теці ще не було жодної успішної резервної копії.';
 return `Остання резервна копія не вдалася, ${failed}: ${Locale.error(last.error)} ${previous}`;
}
function missingVideos(last){
 const v=last?.videosMissing;
 return !v?'':(v.count?`Відео, яких немає в цій копії: ${v.count}, разом ${size(v.bytes)}. Фото збережено. На диску для копії бракує місця: ${size(v.space)}.`:'')+(v.lost?' '+'Відео, які не вдалося повернути під час відновлення: '+v.lost:'');
}
function drillFailed(b){return b?.drill?.current && b.drill.state==='failed'}
function drillSummary(b){
 const report=b.drill;
 const pending='Відновлення з останньої копії ще не перевіряли.';
 if(!report)return pending;
 const labels={totalPhotos:'Кількість фото',totalEvents:'Кількість подій',stacks:'Кількість серій',answers:'Підтвердження людей',
  administrators:'Адміністратори',birthdays:'Дні народження','visible photos':'Видимі фото','hidden photos':'Приховані фото'};
 const state=report.state==='incomplete'?'Перевірку не завершено. Запустіть її ще раз.':
  report.state==='passed'?'Успішно':report.state==='failed'?'Помилка':'Не перевірено';
 const details=report.checks.map(key=>labels[key]).filter(Boolean).join(', ');
 const last='Остання перевірка відновлення'+' · '+new Date(report.at).toLocaleString(Locale.locale)+' · '+state+(details?' · '+details:'')+(report.state==='incomplete'?'':'.');
 return report.current?last:pending+' '+last;
}
function renderBackup(){
 const f=$('#backup-form'),b=backup,last=b.last,at=last?new Date(last.at).toLocaleString(Locale.locale):'';
 if(document.activeElement!==f.elements.folder)f.elements.folder.value=b.folder;
 $('#backup-run').hidden=!b.folder;$('#backup-run').disabled=b.running;
 let text;
 if(b.stalled)text=stalledBackup(b);
 else if(b.running)text=b.progress&&b.progress.step==='photos'?`Копіюю файли: ${b.progress.done} з ${b.progress.of}`+(b.progress.ofBytes>=1e9?` · ${size(b.progress.bytes)} / ${size(b.progress.ofBytes)}`:''):'Роблю резервну копію…';
 else if(!b.folder)text='Тут ще не вказано папку для резервних копій. Якщо копіями опікується хтось інший, спершу уточніть у цієї людини.';
 else if(!last)text='Резервної копії ще не було. Перша почнеться сама за кілька хвилин.';
 else if(last.ok)text=`Остання резервна копія: ${at}. Файлів у копії: ${last.files} (${size(last.bytes)}), звірено з альбомом. Скопійовано цього разу: ${last.copied}.`;
 else text=backupFailure(last);
 if(b.folder&&!b.running&&last?.ok)text+=' '+drillSummary(b);
 if(b.folder&&!b.running&&last?.videosMissing)text+=' '+missingVideos(last);
 if(!b.running&&drillFailed(b))text+=' '+'Збережіть оригінал альбому. Перевірте резервну копію перед відновленням.';
 if(b.firstVideos&&!b.running)text+=' '+`Наступна резервна копія вперше міститиме відео. Відео: ${b.firstVideos.count}, разом ${size(b.firstVideos.bytes)}. Перевірте, чи є на диску для копії стільки вільного місця. Копіювання може тривати кілька годин.`;
 const recNote=forgetRecoveryNote(b.recovery);
 if(recNote)text+=' '+recNote;
 const s=$('#backup-status');s.textContent=text;s.classList.toggle('backup-failed',!!b.stalled||(!b.running&&!!b.folder&&!!last&&(!last.ok||!!last.videosMissing?.count||!!drillFailed(b))));
 const w=$('#backup-warning'),unknown=b.folder&&b.sameDisk==null;w.hidden=!b.sameDisk&&!unknown;w.textContent=unknown&&b.container?CONTAINER_DISK:unknown?'Збережіть теку резервних копій ще раз, щоб перевірити, на якому вона диску.':b.sameDisk?'Ця тека на тому самому диску, що й альбом. Якщо диск вийде з ладу, пропаде і альбом, і копія. Виберіть теку на іншому диску або на іншому комп’ютері.':'';
 const held=$('#backup-held'),n=last&&!b.running?last.heldRemovals:0;held.hidden=!n;
 if(n)held.querySelector('p').textContent=`Файлів у копії, яких уже немає в альбомі: ${n}. Це більше, ніж зазвичай, тому їх залишено.`;
 const pending=$('#backup-pending');pending.textContent=b.folder&&!b.running?pendingTransfers(last):'';pending.hidden=!pending.textContent;
 const gaps=$('#backup-originals');gaps.textContent=b.folder&&!b.running?originalGaps(last):'';gaps.hidden=!gaps.textContent;
 window.AdminOverview?.drawBackupOtherCopy?.(b);
 clearTimeout(renderBackup.timer);if(b.running&&activeTool==='backup')renderBackup.timer=setTimeout(loadBackup,2000);
}
async function loadBackup(){
 const version=navigation;
 try{
  const next=await api('/api/admin/backup',undefined,tabSignal());
  if(version!==navigation)return;
  backup=next;renderBackup();
 }catch(err){if(isAbortError(err)||version!==navigation)return;$('#backup-status').textContent=err.message}
}
$('#backup-form').onsubmit=async ev=>{
 ev.preventDefault();$('#backup-error').textContent='';
 try{backup=await api('/api/admin/backup',{folder:ev.target.elements.folder.value.trim()});ev.target.elements.folder.blur();toast(backup.folder?'Теку резервної копії збережено':'Резервне копіювання вимкнено');await load()}catch(err){$('#backup-error').textContent=err.message}
};
async function startBackup(removals){$('#backup-error').textContent='';try{backup=await api('/api/admin/backup/run',{removals});renderBackup();loadBackup()}catch(err){$('#backup-error').textContent=err.message}}
$('#backup-run').onclick=()=>startBackup(false);
$('#backup-removals').onclick=async()=>{
 if(await askAdmin('backup','Вилучити файли з резервної копії?','Вилучити файли',
  'Файли, яких більше немає в альбомі, буде вилучено і з резервної копії. Продовжуйте, лише якщо видалили їх навмисно.',{danger:true}))startBackup(true);
};
async function loadAccounts(){
 const version=navigation;
 const next=await api('/api/admin/accounts',undefined,tabSignal());
 if(version!==navigation)return;
 accounts=next;byName=!accounts.shared;renderAccounts();
}
const formError=(f,text)=>{f.querySelector('.account-error').textContent=text};
$('#password-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target,v=n=>f.elements[n].value;formError(f,'');
 if(v('password')!==v('repeat'))return formError(f,'Новий пароль введено по-різному');
 try{await api('/api/admin/accounts/password',{current:v('current'),password:v('password')});f.reset();toast('Пароль змінено');await load()}catch(err){formError(f,err.message)}
};
$('#account-form').onsubmit=async ev=>{
 ev.preventDefault();const f=ev.target,v=n=>f.elements[n].value;formError(f,'');
 if(v('password')!==v('repeat'))return formError(f,'Пароль введено по-різному');
 try{const r=await api('/api/admin/accounts/add',{name:v('name'),password:v('password'),current:v('current')});const name=v('name').trim();f.reset();
  if(r.signedOut){byName=true;$('#admin-login').elements.name.value=name;return showLogin('Обліковий запис створено. Увійдіть під своїм іменем і новим паролем.')}
  toast('Адміністратора додано');await load()}catch(err){formError(f,err.message)}
};
$('#accounts-list').addEventListener('click',async ev=>{
 const b=ev.target.closest('[data-account-remove]');if(!b)return;
 const name=b.closest('.account').dataset.account;
 const result=await askAdmin('accounts',`Прибрати адміністратора «${name}»?`,'Прибрати',
  'Ця людина більше не зможе увійти на сторінку адміністратора. Для підтвердження введіть свій поточний пароль.',
  {danger:true,password:true,submit:current=>api('/api/admin/accounts/remove',{name,current})});
 if(!result)return;
 if(result.signedOut)return showLogin('Ви прибрали свій обліковий запис.');
 toast('Адміністратора прибрано');await load();
});
// The audio picker and the list live only in the signed-in music panel.
function trackTime(seconds){
 const t=Math.round(seconds);
 return Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
}
function resetMusic(){
 $('#music-list').querySelectorAll('audio').forEach(audio=>audio.pause());
 $('#music-list').replaceChildren();
 $('#music-add').reset();
 $('#music-status').textContent='';
}
function trackRow(t){
 return `<article class="track-panel" data-track="${esc(t.id)}">
  <div class="track-info">
   <div><h3>${esc(t.title)}</h3><span class="muted">${esc(t.artist)}${t.artist?' · ':''}${trackTime(t.seconds)} · ${esc(t.format.toUpperCase())}</span></div>
   <audio controls preload="none" aria-label="${esc(t.title)}" src="/api/admin/music/${encodeURIComponent(t.id)}/audio"></audio>
   <div><button class="text-button" data-rename>Редагувати</button><button class="text-button" data-remove>Видалити композицію</button></div>
  </div>
  <form class="track-fields" hidden>
   <label>Назва композиції<input name="title" type="text" maxlength="120" value="${esc(t.title)}" required></label>
   <label>Виконавець (необов’язково)<input name="artist" type="text" maxlength="120" value="${esc(t.artist)}"></label>
   <button class="primary">Зберегти зміни</button>
   <button type="button" class="text-button" data-cancel>Скасувати</button>
  </form>
  <p class="track-error" role="alert" hidden></p>
 </article>`;
}
async function loadMusic(version){
 const {tracks}=await api('/api/admin/music',undefined,tabSignal());
 if(navigation!==version)return;
 $('#music-list').innerHTML=tracks.map(trackRow).join('')||'<p class="muted">Композицій ще немає. Додайте музику для добірок у формі вище.</p>';
}
function trackLabels(form){
 return {title:form.elements.title.value.trim(),artist:form.elements.artist.value.trim()};
}
async function musicWrite(path,body,notice,row){
 const version=navigation,scope=row||$('#music-add'),note=row?row.querySelector('.track-error'):$('#music-status');
 if(scope.getAttribute('aria-busy')==='true')return;
 scope.setAttribute('aria-busy','true');
 scope.querySelectorAll('button,input').forEach(el=>el.disabled=true);
 note.hidden=false;note.textContent=row?'':'Перевіряємо аудіо…';
 try{
  const result=await api('/api/admin/music'+path,body);
  if(version!==navigation)return;
  if(row){
   row.querySelector('audio').pause();
   if(result.track)row.outerHTML=trackRow(result.track);
   else row.remove();
  }else{
   scope.reset();
   $('#music-list > p')?.remove();
   $('#music-list').insertAdjacentHTML('afterbegin',trackRow(result.track));
  }
  if(!$('#music-list').children.length)$('#music-list').innerHTML='<p class="muted">Композицій ще немає. Додайте музику для добірок у формі вище.</p>';
  $('#music-status').textContent=notice;
  toast(notice);
 }catch(e){
  if(version===navigation)note.textContent=e.message;
 }finally{
  scope.removeAttribute('aria-busy');
  scope.querySelectorAll('button,input').forEach(el=>el.disabled=false);
 }
}
// Most music files are already named after the track: offer that name, without the extension, as the title.
function trackTitleFromFile(name){return String(name||'').replace(/\.[A-Za-z0-9]{1,5}$/,'').replace(/[_]+/g,' ').replace(/\s+/g,' ').trim().slice(0,120)}
$('#music-file').addEventListener('change',event=>{
 const title=$('#music-add').elements.title,file=event.currentTarget.files[0];
 if(file&&(!title.value.trim()||title.dataset.fromFile===title.value)){title.value=trackTitleFromFile(file.name);title.dataset.fromFile=title.value}
});
$('#music-add').onsubmit=event=>{
 event.preventDefault();
 const form=event.currentTarget,file=$('#music-file').files[0];
 if(!file||!file.size||file.size>50*1024*1024){$('#music-status').textContent='Виберіть аудіофайл до 50 МБ';return}
 const data=new FormData();
 data.append('file',file,'audio');
 for(const [key,value] of Object.entries(trackLabels(form)))data.append(key,value);
 musicWrite('',data,'Композицію додано');
};
$('#music-list').addEventListener('play',event=>{
 for(const audio of $('#music-list').querySelectorAll('audio'))if(audio!==event.target)audio.pause();
},true);
$('#music-list').addEventListener('error',event=>{
 const note=event.target.closest('[data-track]')?.querySelector('.track-error');
 if(note){note.hidden=false;note.textContent='Не вдалося відтворити аудіо. Спробуйте інший формат.'}
},true);
$('#music-list').onsubmit=event=>{
 event.preventDefault();
 const row=event.target.closest('[data-track]');
 musicWrite('/'+row.dataset.track,trackLabels(event.target),'Композицію збережено',row);
};
$('#music-list').onclick=async event=>{
 const button=event.target.closest('button'),row=button?.closest('[data-track]');
 if(!row)return;
 const form=row.querySelector('form');
 if(button.hasAttribute('data-rename')){form.hidden=false;form.elements.title.focus()}
 if(button.hasAttribute('data-cancel')){form.reset();form.hidden=true;row.querySelector('[data-rename]').focus()}
 if(button.hasAttribute('data-remove')&&await askAdmin('music','Видалити композицію?','Видалити композицію',
  row.querySelector('h3').textContent+' · '+'Композиція зникне з чернеток добірок. Скасувати цю дію неможливо.',{danger:true})){
  if(row.isConnected)musicWrite('/'+row.dataset.track+'/delete',{},'Композицію видалено',row);
 }
};
