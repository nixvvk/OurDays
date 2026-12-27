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

// Grown-up question on Overview (after first import) and in Family.
const AdminGrownUp=(()=>{
 'use strict';
 const URL='/api/admin/grown-up';
 let state=null,importing=false,run=0;

 function hide(box){if(box){box.hidden=true;box.replaceChildren?.()}}

 function ensureBox(id,afterSel){
  let box=$('#'+id);
  if(box)return box;
  const anchor=$(afterSel);
  if(!anchor||!anchor.after||typeof document.createElement!=='function')return null;
  box=document.createElement('div');
  box.id=id;
  box.className='gu-card';
  box.hidden=true;
  anchor.after(box);
  return box;
 }

 function personName(p){
  return String(p.names?.[Locale?.lang]||p.name||p.id||'').trim();
 }

 function avatarHtml(p){
  const ch=(personName(p)[0]||'?').toUpperCase();
  if(p.face)return `<img class="gu-face" src="${esc(p.face)}" width="44" height="44" alt="" loading="lazy" decoding="async">`;
  return `<span class="gu-face gu-face-fallback" aria-hidden="true">${esc(ch)}</span>`;
 }

 function rowHtml(p,prefix){
  const checked=!!p.grownUp;
  const yearVal=!checked&&/^\d{4}/.test(String(p.birthday||''))?String(p.birthday).slice(0,4):'';
  const since=p.firstYear?`<span class="gu-since">${'фото з '}${esc(String(p.firstYear))}</span>`:'';
  const cid=`${prefix}-gu-${p.id}`,yid=`${prefix}-yr-${p.id}`;
  const fullNote=p.hasFullBirthday?`<span class="gu-since">${'день народження збережено'}</span>`:'';
  return `<li class="gu-row" data-gu-id="${esc(p.id)}">
   <div class="gu-person">${avatarHtml(p)}<div class="gu-meta"><strong class="gu-name">${esc(personName(p))}</strong>${since}${fullNote}</div></div>
   <div class="gu-controls">
    <label class="gu-check" for="${esc(cid)}"><input type="checkbox" id="${esc(cid)}" data-gu-tick${checked?' checked':''}><span>${'На всіх цих фото – вже доросла людина'}</span></label>
    <label class="gu-year" for="${esc(yid)}"${checked?' hidden':''}><span>${'Рік народження'}</span><input type="text" id="${esc(yid)}" data-gu-year inputmode="numeric" maxlength="4" pattern="[0-9]{4}" placeholder="${'РРРР'}" value="${esc(yearVal)}"${p.hasFullBirthday?' disabled':''}></label>
   </div>
  </li>`;
 }

 function renderInto(box,people,isOverview){
  if(!box)return;
  if(!people.length)return hide(box);
  const prefix=isOverview?'ov':'fam';
  const laterBtn=isOverview?`<button type="button" class="text-button" data-gu-later>${'На потім'}</button>`:'';
  const heading=isOverview
   ?`<p class="training-summary-lead">${'Хто вже дорослий?'}</p>`
   :`<h3>${'Хто вже дорослий?'}</h3>`;
  box.innerHTML=`<div class="gu-head"><div>${heading}<p class="muted gu-sub">${'Тоді альбом зможе впізнавати їх на старих і нових фото. Позначте всіх, хто вже був дорослим на всіх цих фото; для тих, хто на частині фото був дитиною, укажіть рік народження або залиште поле порожнім.'}</p></div><button type="button" class="ov-btn" data-gu-all>${'Усі дорослі'}</button></div>
   ${isOverview?'':people.map(p=>OwnAdds.unknown(p.id,p)).join('')}<ul class="gu-list">${people.map(p=>rowHtml(p,prefix)).join('')}</ul>
   <p class="gu-error" role="alert" hidden></p>
   <div class="gu-actions"><button type="button" class="primary" data-gu-save>${'Зберегти'}</button>${laterBtn}</div>`;
  box.hidden=false;

  box.onchange=ev=>{
   const tick=ev.target.closest('[data-gu-tick]');
   if(!tick)return;
   const row=tick.closest('[data-gu-id]');
   const yr=row?.querySelector('.gu-year');
   if(yr)yr.hidden=tick.checked;
  };
  box.onclick=async ev=>{
   if(ev.target.closest('[data-gu-all]')){
    for(const row of box.querySelectorAll('[data-gu-id]')){
     const tick=row.querySelector('[data-gu-tick]');
     const yr=row.querySelector('.gu-year');
     if(tick){tick.checked=true;if(yr)yr.hidden=true}
    }
    return;
   }
   const later=ev.target.closest('[data-gu-later]');
   if(later){
    later.disabled=true;
    try{
     state=await api(URL,{action:'later'});
     draw();
    }catch(err){later.disabled=false;toast(err.message)}
    return;
   }
   const saveBtn=ev.target.closest('[data-gu-save]');
   if(!saveBtn)return;
   const errEl=box.querySelector('.gu-error');
   if(errEl){errEl.textContent='';errEl.hidden=true}
   const entries=[];
   const nowYear=new Date().getFullYear();
   for(const row of box.querySelectorAll('[data-gu-id]')){
    const id=row.dataset.guId;
    const grownUp=!!row.querySelector('[data-gu-tick]')?.checked;
    const yrInput=row.querySelector('[data-gu-year]');
    const birthYear=grownUp||yrInput?.disabled?'':(yrInput?.value||'').trim();
    if(birthYear&&(!/^\d{4}$/.test(birthYear)||+birthYear<1900||+birthYear>nowYear)){
     if(errEl){errEl.textContent='Уведіть 4-значний рік народження або залиште поле порожнім.';errEl.hidden=false}
     yrInput?.focus?.();
     return;
    }
    entries.push({id,grownUp,birthYear});
   }
   saveBtn.disabled=true;
   try{
    state=await api(URL,{action:'save',people:entries,revision:state?.revision||''});
    draw();
    toast('Збережено. Альбом знову порівняє обличчя.');
    if(activeTool==='members'&&!(typeof editingFamily!=='undefined'&&editingFamily)){
     if(typeof loadMembers==='function')loadMembers();
     else if(typeof load==='function')load();
    }
   }catch(err){
    saveBtn.disabled=false;
    if(errEl){errEl.textContent=err.status===409?'Склад родини або позначки на фото змінилися. Оновіть сторінку й перевірте ще раз.':err.message;errEl.hidden=false}
   }
  };
 }

 function draw(){
  const ovBox=ensureBox('grown-up-overview','#album-processing');
  const famBox=ensureBox('grown-up-family','#members-form');
  if(!state||!Array.isArray(state.people)){hide(ovBox);hide(famBox);return}
  if(ovBox){
   const pending=state.people.filter(p=>p.needsAsk===undefined?(!p.grownUp&&!p.birthday):p.needsAsk).map(p=>({...p,grownUp:false}));
   if(state.askOverview&&!importing&&pending.length)renderInto(ovBox,pending,true);
   else hide(ovBox);
  }
  if(famBox){
   if(state.people.length)renderInto(famBox,state.people,false);
   else hide(famBox);
  }
 }

 async function load(version){
  const mine=++run;
  let next=null;
  try{next=await api(URL,undefined,tabSignal())}catch{/* Older album or no connection. */}
  if(version!==undefined&&version!==navigation||mine!==run)return;
  state=next;
  draw();
 }

 function progress(active){
  const ended=importing&&!active;
  importing=active;
  if(active)hide($('#grown-up-overview'));
  else if(ended&&activeTool==='overview')load(navigation);
 }

 return {
  load,progress,draw,renderInto,
  clear(){run++;state=null;importing=false;hide($('#grown-up-overview'));hide($('#grown-up-family'))}
 };
})();
window.AdminGrownUp=AdminGrownUp;
