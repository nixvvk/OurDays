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
  if(clean.length)lines.push(`<p>Names in photo libraries: <strong>${esc(clean.join(', '))}</strong></p>`);
  if(!isPet&&birthday&&String(birthday).trim()){
   lines.push(`<p>Birthday: <strong>${esc(formatBirthday(birthday))}</strong></p>`);
  }
  if(!lines.length)lines.push('<p>No photo-library names added yet.</p>');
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
   btn.textContent=open?'Close':'Edit';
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
  panel.innerHTML=`<h3>Names waiting from an import · ${offer.entries.length}</h3>
   <p>Check these names before adding them. Clear a checkbox to leave a name out.</p>
   ${offer.entries.map(item=>`<div class="member-row" data-offer>
    <label><input type="checkbox" checked> Add</label>
    <label>Name <input type="text" maxlength="40" value="${esc(item.name)}"></label>
    <label>Group <select>${['family','relatives','pets'].map(group=>`<option value="${group}"${group===item.group?' selected':''}>${esc(MEMBER_GROUP_LABELS[group])}</option>`).join('')}</select></label>
   </div>`).join('')}
   <button type="button">Add all</button> <p role="status"></p>`;
  const button=panel.querySelector('button'),status=panel.querySelector('[role=status]');
  const rows=Array.from(panel.querySelectorAll('[data-offer]'));
  const selected=()=>rows.filter(row=>row.querySelector('input').checked);
  panel.onchange=()=>{
   button.textContent=selected().length===rows.length?'Add all':selected().length?'Add selected names':'Dismiss list';
  };
  button.onclick=async()=>{
   if(editingFamily){status.textContent='Save your family changes first.';return}
   const entries=selected().map(row=>{
    const group=row.querySelector('select').value;
    return {name:row.querySelector('input[type=text]').value,kind:group==='pets'?'pet':'person',group};
   });
   button.disabled=true;
   try{
    await api('/api/admin/import/suggestions',{id:offer.id,revision,entries});
    if(panel.isConnected && !editingFamily)await loadMembers();
   }catch(error){
    status.textContent=error.status===409?'The list changed. Reload Family.':error.message;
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
  const counts=[c.tagged&&'Tagged in photo libraries · '+c.tagged,c.confirmed&&(isPet?'Named by you · ':'Confirmed by you · ')+c.confirmed,
   c.found&&'Found by the album · '+c.found,c.waiting&&'Waiting for an accuracy test · '+c.waiting].filter(Boolean);
  const totalPhotos=(c.tagged||0)+(c.confirmed||0)+(c.found||0);
  const onPhotos=counts.length>0,kept=onPhotos||m.linked;
  const names=family.languages.map(l=>`<label>Person’s name · ${esc(languageNames[l]||l)}${l===family.sourceLanguage?' (main language)':''}<input name="name.${esc(l)}" maxlength="40" ${l===family.sourceLanguage?'data-main-name':''} value="${esc(m.name[l]||'')}"></label>`).join('');
  const groupField=isPet
   ?`<label class="member-group-field">Group<select name="group" disabled><option value="pets" selected>Pets</option></select></label>`
   :`<label class="member-group-field">Group<select name="group">${['family','relatives','friends'].map(g=>`<option value="${g}"${g===group?' selected':''}>${MEMBER_GROUP_LABELS[g]}</option>`).join('')}</select></label>`;
  const legend=isNew?(isPet?'New pet':'New person'):esc(m.name[Locale.lang]||m.name[family.sourceLanguage]||Object.values(m.name).find(Boolean)||m.id);
  const heading=isNew?legend:esc(displayNames(m,family.languages));
  const summary=summaryHtml(m.aliases,m.birthday,isPet);
  const compSlot=!isPet&&!isNew&&m.id?`<div class="fam-computers" data-import-slot="${esc(m.id)}" data-import-person="${esc(m.id)}" hidden></div>`:'';
  return `<fieldset class="settings-language member fam-card" data-member="${esc(m.id)}" data-member-kind="${isPet?'pet':'person'}" data-member-group="${group}">
  <legend>${legend}</legend>
  <div class="fam-card-grid"><div class="fam-person">
  <div class="fam-person-head"><div class="fam-name-line"><strong class="fam-name">${heading}</strong>${totalPhotos?`<span class="fam-count">${esc(photoWord(totalPhotos))}</span>`:''}</div><button type="button" class="fam-edit-btn" data-member-edit aria-expanded="${isNew?'true':'false'}">${isNew?'Close':'Edit'}</button></div>
  <div class="fam-summary"${isNew?' hidden':''}>${summary}</div>
  <div class="fam-fields"${isNew?'':' hidden'}>
  <div class="member-top-row">${groupField}<div class="member-order-controls"><button type="button" class="text-button" data-member-move="-1" aria-label="Move up">↑</button><button type="button" class="text-button" data-member-move="1" aria-label="Move down">↓</button></div></div>
  ${names}
  <label class="care-alias">Names in the photo library, separated by commas<input name="aliases" maxlength="900" value="${esc(m.aliases.join(', '))}"></label>
  ${isPet?'':`<label class="member-album-field"${group==='family'?' hidden':''}><input type="checkbox" name="album"${m.album===false?'':' checked'}> Show in the album and on TV</label><p class="muted member-album-hint"${group==='family'?' hidden':''}>Off: the album still recognises this person and you can use them in highlights, but they are not in the album’s people filter or on TV.</p>`}
  ${isPet?'':`<div class="fam-birth-wrap"><label class="birth-field">Birthday · optional<input name="birthday" autocomplete="off" placeholder="YYYY or YYYY-MM-DD" maxlength="10" pattern="[0-9]{4}(-[0-9]{2}-[0-9]{2})?" value="${esc(m.birthday||'')}"></label><p class="birth-help muted">A birth year is enough to skip face suggestions on earlier photos. Add a full date for more precision. Only administrators can see birthdays.</p></div>`}
  <details><summary>Advanced options</summary>
  <label>Person’s code<input name="id" maxlength="31" value="${esc(m.id)}" ${isNew?'':'readonly'}></label>
  <p>This code links imports to the right person. It stays the same after saving.</p></details>
  <p class="muted member-use">${isNew?'No photos yet.':onPhotos?counts.join(' · '):m.linked?'Kept by earlier decisions on hidden photos or in a paused check.':'No photos with this person yet.'} ${kept?'':'<button type="button" class="text-button" data-member-remove>Remove from the family</button>'}</p>
  </div></div>${compSlot}</div></fieldset>`;
 }

 return {card,displayNames,formatBirthday,summaryHtml,refreshCard,setOpen,setDirty,setup,syncGroups};
})();
window.AdminFamily=AdminFamily;
