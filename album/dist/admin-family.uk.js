// Family page (C3): inline Edit per person, live card summary, conditional Save changes, and clean group visibility.
// Loaded before admin.js, whose $, esc, Locale, family and photoWord it uses once running.
const AdminFamily=(()=>{
 'use strict';

 function displayNames(m,languages){
  const order=[Locale.lang,...(languages||[])].filter((v,i,a)=>v&&a.indexOf(v)===i);
  const seen=[],out=[];
  for(const l of order){
   const val=(m.name?.[l]||'').trim();
   if(val&&!seen.includes(val.toLowerCase())){seen.push(val.toLowerCase());out.push(val)}
  }
  for(const val of Object.values(m.name||{})){
   const s=(val||'').trim();
   if(s&&!seen.includes(s.toLowerCase())){seen.push(s.toLowerCase());out.push(s)}
  }
  return out.join(' · ')||m.id||'';
 }

 function formatBirthday(raw){
  const s=String(raw||'').trim();
  if(!s)return '';
  if(/^\d{4}-\d{2}-\d{2}$/.test(s)){
   const d=new Date(s+'T12:00:00');
   if(Number.isFinite(d.getTime()))return d.toLocaleDateString(Locale.locale,{day:'numeric',month:'short',year:'numeric'});
  }
  return s;
 }

 function summaryHtml(aliases,birthday,isPet){
  const lines=[];
  const clean=(aliases||[]).map(s=>s.trim()).filter(Boolean);
  if(clean.length)lines.push(`<p>Імена у фототеках: <strong>${esc(clean.join(', '))}</strong></p>`);
  if(!isPet&&birthday&&String(birthday).trim()){
   lines.push(`<p>День народження: <strong>${esc(formatBirthday(birthday))}</strong></p>`);
  }
  if(!lines.length)lines.push('<p>Імен із фототек ще не додано.</p>');
  return lines.join('');
 }

 function refreshCard(card){
  if(!card)return;
  const isPet=card.dataset.memberKind==='pet';
  const nameInputs=[...card.querySelectorAll('[name^="name."]')];
  const map={};
  for(const inp of nameInputs){
   const lang=inp.name.slice(5);
   if(inp.value.trim())map[lang]=inp.value.trim();
  }
  const title=displayNames({id:card.querySelector('[name=id]')?.value||'',name:map},family?.languages||[]);
  const nameEl=card.querySelector('.fam-name');
  if(nameEl&&title)nameEl.textContent=title;
  const aliasVal=card.querySelector('[name=aliases]')?.value||'';
  const birthVal=card.querySelector('[name=birthday]')?.value||'';
  const sum=card.querySelector('.fam-summary');
  if(sum)sum.innerHTML=summaryHtml(aliasVal.split(','),birthVal,isPet);
 }

 function setOpen(card,open){
  if(!card)return;
  const fields=card.querySelector('.fam-fields');
  const sum=card.querySelector('.fam-summary');
  const btn=card.querySelector('[data-member-edit]');
  if(fields)fields.hidden=!open;
  if(sum)sum.hidden=open;
  if(btn){
   btn.setAttribute('aria-expanded',String(open));
   btn.textContent=open?'Закрити':'Редагувати';
  }
  if(!open)refreshCard(card);
 }

 function setDirty(dirty){
  if(typeof family!=='undefined' && !family)$('#import-suggestions')?.remove?.();
  const bar=$('#members-save-bar');
  if(bar)bar.hidden=!dirty;
  $('#admin-members')?.classList?.toggle?.('is-dirty',!!dirty);
 }

 function suggestions(){
  const last=$('#import-suggestions');
  if(last?.offer===family.suggestions && family.suggestions)return;
  last?.remove?.();
  const offer=family.suggestions;
  if(!offer?.entries?.length)return;
  const panel=document.createElement('section');
  panel.id='import-suggestions';
  panel.offer=offer;
  const revision=family.revision;
  panel.innerHTML=`<h3>Імена з імпорту, що чекають на перевірку · ${offer.entries.length}</h3>
   <p>Перевірте імена перед додаванням. Зніміть позначку, щоб пропустити ім’я.</p>
   ${offer.entries.map(item=>`<div class="member-row" data-offer>
    <label><input type="checkbox" checked> Додати</label>
    <label>Ім’я <input type="text" maxlength="40" value="${esc(item.name)}"></label>
    <label>Група <select>${['family','relatives','pets'].map(group=>`<option value="${group}"${group===item.group?' selected':''}>${esc(MEMBER_GROUP_LABELS[group])}</option>`).join('')}</select></label>
   </div>`).join('')}
   <button type="button">Додати всіх</button> <p role="status"></p>`;
  const button=panel.querySelector('button'),status=panel.querySelector('[role=status]');
  const rows=Array.from(panel.querySelectorAll('[data-offer]'));
  const selected=()=>rows.filter(row=>row.querySelector('input').checked);
  panel.onchange=()=>{
   button.textContent=selected().length===rows.length?'Додати всіх':selected().length?'Додати вибрані імена':'Відхилити список';
  };
  button.onclick=async()=>{
   if(editingFamily){status.textContent='Спочатку збережіть зміни в родині.';return}
   const entries=selected().map(row=>{
    const group=row.querySelector('select').value;
    return {name:row.querySelector('input[type=text]').value,kind:group==='pets'?'pet':'person',group};
   });
   button.disabled=true;
   try{
    await api('/api/admin/import/suggestions',{id:offer.id,revision,entries});
    if(panel.isConnected && !editingFamily)await loadMembers();
   }catch(error){
    status.textContent=error.status===409?'Список змінився. Оновіть сторінку родини.':error.message;
    button.disabled=false;
   }
  };
  $('#members-form').before(panel);
 }

 function setup(){
  if(typeof family!=="undefined" && family) suggestions();
  for(const card of document.querySelectorAll('#members-list .member')){
   const btn=card.querySelector('[data-member-edit]');
   if(!btn)continue;
   const isOpen=btn.getAttribute('aria-expanded')==='true';
   setOpen(card,isOpen);
   btn.onclick=()=>{
    const open=btn.getAttribute('aria-expanded')!=='true';
    setOpen(card,open);
    if(open)card.querySelector('[data-main-name],[name^="name."]')?.focus?.();
   };
   card.addEventListener('invalid',ev=>{
    setOpen(card,true);
    const detail=ev.target.closest('details');
    if(detail)detail.open=true;
   },true);
  }
 }

 function syncGroups(){
  for(const section of document.querySelectorAll('#members-list .member-group')){
   const items=[...section.querySelectorAll('.member-group-items > .member')];
   const empty=section.querySelector('.member-group-empty');
   if(empty)empty.hidden=items.length>0;
   section.hidden=!items.length&&section.dataset.group!=='family';
   items.forEach((card,i)=>{
    const up=card.querySelector('[data-member-move="-1"]'),down=card.querySelector('[data-member-move="1"]');
    if(up)up.disabled=i===0;
    if(down)down.disabled=i===items.length-1;
   });
  }
 }

 function card(m,isNew){
  const isPet=m.kind==='pet';
  const group=resolveMemberGroup(m);
  const used=Object.values(m.use||{}).reduce((a,b)=>a+b,0),c=m.counts||{tagged:used};
  const counts=[c.tagged&&'Позначено в медіатеках · '+c.tagged,c.confirmed&&(isPet?'Назвали ви · ':'Підтвердили ви · ')+c.confirmed,
   c.found&&'Знайшов альбом · '+c.found,c.waiting&&'Чекають тесту точності · '+c.waiting].filter(Boolean);
  const totalPhotos=(c.tagged||0)+(c.confirmed||0)+(c.found||0);
  const onPhotos=counts.length>0,kept=onPhotos||m.linked;
  const names=family.languages.map(l=>`<label>Ім’я · ${esc(languageNames[l]||l)}${l===family.sourceLanguage?' (основна мова)':''}<input name="name.${esc(l)}" maxlength="40" ${l===family.sourceLanguage?'data-main-name':''} value="${esc(m.name[l]||'')}"></label>`).join('');
  const groupField=isPet
   ?`<label class="member-group-field">Група<select name="group" disabled><option value="pets" selected>Тварини</option></select></label>`
   :`<label class="member-group-field">Група<select name="group">${['family','relatives','friends'].map(g=>`<option value="${g}"${g===group?' selected':''}>${MEMBER_GROUP_LABELS[g]}</option>`).join('')}</select></label>`;
  const legend=isNew?(isPet?'Новий улюбленець':'Нова людина'):esc(m.name[Locale.lang]||m.name[family.sourceLanguage]||Object.values(m.name).find(Boolean)||m.id);
  const heading=isNew?legend:esc(displayNames(m,family.languages));
  const summary=summaryHtml(m.aliases,m.birthday,isPet);
  const compSlot=!isPet&&!isNew&&m.id?`<div class="fam-computers" data-import-slot="${esc(m.id)}" data-import-person="${esc(m.id)}" hidden></div>`:'';
  return `<fieldset class="settings-language member fam-card" data-member="${esc(m.id)}" data-member-kind="${isPet?'pet':'person'}" data-member-group="${group}">
  <legend>${legend}</legend>
  <div class="fam-card-grid"><div class="fam-person">
  <div class="fam-person-head"><div class="fam-name-line"><strong class="fam-name">${heading}</strong>${totalPhotos?`<span class="fam-count">${esc(photoWord(totalPhotos))}</span>`:''}</div><button type="button" class="fam-edit-btn" data-member-edit aria-expanded="${isNew?'true':'false'}">${isNew?'Закрити':'Редагувати'}</button></div>
  <div class="fam-summary"${isNew?' hidden':''}>${summary}</div>
  <div class="fam-fields"${isNew?'':' hidden'}>
  <div class="member-top-row">${groupField}<div class="member-order-controls"><button type="button" class="text-button" data-member-move="-1" aria-label="Перемістити вище">↑</button><button type="button" class="text-button" data-member-move="1" aria-label="Перемістити нижче">↓</button></div></div>
  ${names}
  <label class="care-alias">Імена у фототеці, через кому<input name="aliases" maxlength="900" value="${esc(m.aliases.join(', '))}"></label>
  ${isPet?'':`<label class="member-album-field"${group==='family'?' hidden':''}><input type="checkbox" name="album"${m.album===false?'':' checked'}> Показувати в альбомі та на ТБ</label><p class="muted member-album-hint"${group==='family'?' hidden':''}>Вимкнено: альбом і далі розпізнає цю людину, і її можна брати в добірки, але її немає у фільтрі людей альбому і на ТБ.</p>`}
  ${isPet?'':`<div class="fam-birth-wrap"><label class="birth-field">Дата народження · необов’язково<input name="birthday" autocomplete="off" placeholder="РРРР або РРРР-ММ-ДД" maxlength="10" pattern="[0-9]{4}(-[0-9]{2}-[0-9]{2})?" value="${esc(m.birthday||'')}"></label><p class="birth-help muted">Достатньо вказати рік народження, щоб альбом не пропонував це ім’я на давніших фото. Для більшої точності вкажіть повну дату. Дати народження бачать лише адміністратори.</p></div>`}
  <details><summary>Додаткові параметри</summary>
  <label>Код<input name="id" maxlength="31" value="${esc(m.id)}" ${isNew?'':'readonly'}></label>
  <p>За цим кодом альбом визначає людину під час імпорту. Після збереження код не змінюється.</p></details>
  <p class="muted member-use">${isNew?'Поки без фото.':onPhotos?counts.join(' · '):m.linked?'Людину тримають попередні рішення щодо прихованих фото або призупинена перевірка.':'Фото з цією людиною поки немає.'} ${kept?'':'<button type="button" class="text-button" data-member-remove>Прибрати з родини</button>'}</p>
  </div></div>${compSlot}</div></fieldset>`;
 }

 return {card,displayNames,formatBirthday,summaryHtml,refreshCard,setOpen,setDirty,setup,syncGroups};
})();
window.AdminFamily=AdminFamily;
