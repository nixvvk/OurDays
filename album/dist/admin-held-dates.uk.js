/* Sort imports: capture dates typed for photos that came without one, guessed saved dates, and adding together.
   A typed date stays until the page is closed or the administrator signs out, so adding one photo does not lose the
   dates of the others. Loaded before admin.js and uses its page state when called. */
const HeldDates=(()=>{
 'use strict';
 const typed=new Map();   // held photo -> YYYY-MM-DD (or '' when a guessed date was cleared)
 const today=()=>{const d=new Date();return [d.getFullYear(),d.getMonth()+1,d.getDate()].map(n=>String(n).padStart(2,'0')).join('-')};
 const valid=day=>/^\d{4}-\d\d-\d\d$/.test(day)&&day>='1800-01-01'&&day<=today();
 const asks=p=>!!p&&!p.date&&!p.printProof;
 const guessDay=p=>asks(p)&&typeof p.guess==='string'&&valid(p.guess.slice(0,10))?p.guess.slice(0,10):'';
 const savedDay=day=>{
  const loc=typeof Locale!=='undefined'&&Locale.locale?Locale.locale:'en-GB';
  return new Intl.DateTimeFormat(loc,{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(day+'T12:00:00Z')).replace(/\s*р\.$/,'');
 };
 const valueFor=p=>typed.has(p?.id)?typed.get(p.id):guessDay(p);
 const input=(name,value='')=>`<input type="date" ${name} min="1800-01-01" max="${today()}" value="${value}">`;
 const guessedReady=()=>held.unsure.filter(p=>guessDay(p)&&!p.twin&&!p.document&&!p.private&&heldEligible(p)&&!!valueFor(p)&&!!heldPeople.get(p.id)?.size);
 return {
  of:p=>p?.date||valueFor(p)||'',
  typed(id){
   if(typed.has(id))return typed.get(id)||undefined;
   const p=typeof held!=='undefined'&&held?.unsure?held.unsure.find(x=>x.id===id):null;
   return guessDay(p)||undefined;
  },
  missing:p=>asks(p)&&!valueFor(p),
  field(p){
   if(!asks(p))return '';
   const g=guessDay(p),val=valueFor(p)||'';
   return `${g?`<strong class="paper-alert">Дата приблизна: збережено ${esc(savedDay(g))}</strong>`:''}<label>Дата знімання${input('data-held-date',val)}</label>`;
  },
  all:photos=>photos.some(asks)?`<label class="held-date-all">Дата знімання для всіх вибраних фото без дати${input('data-held-date-all')}</label>`:'',
  acceptButton(){
   const n=guessedReady().length;
   return `<button type="button" class="admin-restore" data-held-accept-guessed ${n?'':'hidden'}>Прийняти приблизні дати (${n})</button>`;
  },
  update(){
   const btn=document.querySelector?.('[data-held-accept-guessed]');
   if(!btn)return;
   const n=guessedReady().length;
   btn.hidden=!n;
   btn.textContent=`Прийняти приблизні дати (${n})`;
  },
  guessedReady,
  /* A changed field on one card, or the one above the list. Returns false for any other control. */
  change(el){
   const one=el.matches('[data-held-date]');
   if(!one&&!el.matches('[data-held-date-all]'))return false;
   const day=valid(el.value)?el.value:'';
   // A half-typed year must not clear dates already given to the other photos.
   if(!one&&!day)return true;
   const photos=held.unsure.filter(p=>asks(p)&&(one?p.id===el.closest('.held-card').dataset.held:heldSelected.has(p.id)));
   for(const p of photos){
    if(day)typed.set(p.id,day);
    else if(guessDay(p))typed.set(p.id,'');
    else typed.delete(p.id);
    if(!one){const field=document.querySelector(`[data-held="${p.id}"] [data-held-date]`);if(field)field.value=day}
   }
   return true;
  },
  clear:()=>typed.clear()
 };
})();
function heldRecheckPanel(){
 const cleared=held.totals?.cleared;
 if(!held.totals?.sensitive&&!cleared)return '';
 const counts=held.recheck;
 if(!counts&&cleared)return `<div class="held-group"><p><strong>Більше не позначені як приватні · ${cleared}</strong><small>Тепер альбом точніше розпізнає приватні фото. Ці фото й далі чекають тут. Нічого не опубліковано.</small></p><button class="admin-restore" type="button" data-import="recheck">Переглянути їх</button></div>`;
 if(!counts)return `<div class="held-group"><p><strong>Приватна перевірка</strong><small>Повторно перевірте відкладені фото на оголеність за збереженими результатами. Нічого не буде опубліковано.</small></p><button class="admin-restore" type="button" data-import="recheck">Повторно перевірити приватні фото</button></div>`;
 const count=resumeTab(heldKind)?(held.resumeParts||[]).reduce((n,p)=>n+p.photos.length,0):0;
 const tabs={recheck:'Оголеності не виявлено',flagged:'Можлива оголеність',unverified:'Потрібна ручна перевірка'};
 return `<div class="held-group"><div><strong>Повторна перевірка приватності</strong>
 <small>Перевірка нічого не змінює. Позначені фото, знімки без результатів і попередні рішення залишаються приватними.</small>
 <div class="people-tabs">${Object.entries(tabs).map(([id,label])=>
  `<button type="button" data-import="${id}" aria-pressed="${id===heldKind}">${label} · ${Number(counts[id])}</button>`).join('')}</div>
 ${count?'<div class="resume-imports"><button type="button" class="primary" data-resume-cleared>Відновити імпорт перевірених фото ('+count+')</button><small>Поверніть до імпорту всі придатні фото без ознак оголеності з усіх сторінок. Вибирати їх окремо не потрібно. Готові фото побачить родина.</small></div><small role="status" id="resume-progress"></small>':
   resumeTab(heldKind)&&counts.recheck?'<small>Разом можна відновити лише завершені імпорти. Решту фото перевірте окремо.</small>':''}
 </div></div>`;
}
function heldToolbar(labels){
 const end=held.offset+held.unsure.length,more=held.filtered>end;
 return `<div class="held-pages">
 <button type="button" class="text-button" data-held-page="-1" ${held.offset?'':'disabled'}>Попередня сторінка</button>
 <b>${held.offset+1}–${end} / ${held.filtered}</b>
 <button type="button" class="text-button" data-held-page="1" ${more?'':'disabled'}>Наступна сторінка</button>
 <label>На сторінці <select data-held-limit>${[24,48,96].map(n=>`<option ${n===held.page?'selected':''}>${n}</option>`).join('')}</select></label></div>
 <div class="held-tools">
 <div><strong aria-live="polite">Вибрано: <span id="held-count">0</span></strong>
 <button type="button" class="text-button" data-held-select>Вибрати всі доступні</button>
 <button type="button" class="text-button" data-held-private hidden>Вибрати приватні фото</button>
 ${HeldNames.select()}
 ${HeldDates.acceptButton()}
 <button type="button" class="text-button" data-held-clear>Зняти вибір</button></div>
 <small id="held-explain" aria-live="polite" ${privateTab(heldKind)?'hidden':''}></small>
 ${privateTab(heldKind)?'<small>Позначте фото, щоб відкласти їх разом. Щоб додати фото, спершу підтвердьте, що його можна показати всім.</small>':''}
 <div class="held-selection" hidden><div class="held-people"><span>На кожному вибраному фото</span>
 ${[...labels].map(([id,name])=>`<button type="button" class="held-person" data-held-tag="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
 ${HeldDates.all(held.unsure)}
 <div><button type="button" class="admin-restore" data-held-many disabled>${heldKind==='prints'||heldKind==='undated'?'Додати до старих фото':'Додати вибрані'}</button>
 ${held.unsure.some(archiveChoice)?'<button type="button" class="admin-restore" data-print-documents disabled>Додати до старих фото</button>':''}
 <button type="button" class="admin-delete" data-held-aside>Відкласти вибрані</button>
 <small id="held-missing"></small></div></div></div>`;
}
/* What still holds the buttons for the selection back. Old photos need neither a date nor names, the album needs both. */
function heldMissing(chosen,waiting,archive,people){
 const secret=chosen.filter(p=>!heldEligible(p)).length;
 if(secret)return `Не підтверджено, що можна показати · ${secret}. Вибране можна відкласти. Щоб додати його, підтвердьте ці фото або зніміть з них позначки.`;
 if(waiting)return 'Зачекайте, поки завантажаться вибрані фото.';
 const dates=chosen.filter(HeldDates.missing).length,needs=[];
 if(dates)needs.push(`Ще потрібна дата · ${dates}`);
 if(people)needs.push(`Ще слід позначити людей · ${people}`);
 if(archive&&(dates||people||chosen.every(p=>p.document)))needs.unshift('Кнопка «Додати до старих фото» готова: дата й імена не потрібні.');
 else if(!archive&&chosen.some(archiveChoice))needs.push('Деякі з вибраних знімків поки не можна додати до старих фото. Спершу перевірте приватні знімки та документи.');
 return needs.map(text=>/[.]$/.test(text)?text:text+'.').join(' ');
}
async function acceptGuessedDates(){
 const ready=HeldDates.guessedReady();
 if(!ready.length)return;
 const photos=ready.map(p=>({photo:p.id,members:[...heldPeople.get(p.id)],...HeldNames.sent(p.id),date:HeldDates.of(p),notDocument:true,differentPhoto:true}));
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos});
  for(const p of ready){heldPeople.delete(p.id);heldSelected.delete(p.id)}
  toast(heldAddResult(r,`Додано до альбому: ${r.added}`));await load();
  (document.querySelector?.('[data-held-select]')||document.querySelector?.('#held-last button, #held-tabs button'))?.focus?.();
 });
}
async function addHeldSelection(){
 const chosen=held.unsure.filter(p=>heldSelected.has(p.id));
 if(chosen.some(p=>p.printProof))return addOldPhotos(chosen);
 if(!chosen.length||chosen.some(p=>!heldEligible(p)||!HeldDates.of(p)||!heldPeople.get(p.id)?.size))return;
 const papers=chosen.filter(p=>p.document).length,privateCount=chosen.filter(p=>p.private).length;
 if(!await askAdmin('held',`Додати вибрані фото (${chosen.length})?`,'Додати вибрані',
  `Усі побачать фото з вибраними іменами. Цю дію можна скасувати.\n\nДокументи й знімки екрана · ${papers}\nПідтвердьте, що перевірили всі фото на наявність документів і знімків екрана.`+
  (privateCount?'\n\n'+'Приватних фото, які ви дозволили показати всім'+' · '+privateCount:'')+HeldNames.asks(chosen)))return;
 const photos=chosen.map(p=>({photo:p.id,members:[...heldPeople.get(p.id)],...HeldNames.sent(p.id),...(HeldDates.typed(p.id)?{date:HeldDates.typed(p.id)}:{}),notDocument:true,differentPhoto:true,...(p.private?{confirmation:heldChecked.get(p.id)}:{})}));
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos});
  for(const p of chosen)heldPeople.delete(p.id);
  heldSelected.clear();toast(heldAddResult(r,`Додано до альбому: ${r.added}`));await load();
 });
}

function heldAddResult(r,text){
 return r.stayed?text+'\n'+'Деякі запропоновані імена змінилися. Ще чекають'+' · '+r.stayed:text;
}
/* What to say after a refused step. If this page is out of date, it first shows the present list. Ticks, names and typed dates stay. */
async function heldRefused(err){
 if(err.status!==409&&err.status!==404)return err.message;
 try{await load()}catch{return err.message}
 return 'Список змінився, тож ми його оновили. Вибране збережено. Перевірте його й спробуйте ще раз.';
}
