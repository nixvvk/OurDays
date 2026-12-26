/* Short home events: Overview one-time offer (dismissible, never moves anything by itself) and Homes & trips
   preview details (joined count, rested covers and kept short home events with their reasons).
   Loaded before admin.js, whose $, api, esc, toast and Locale it uses once the page runs. */
const ShortHome=(()=>{
 'use strict';
 const box=()=>$('#short-home-offer');
 function preview(result,container){
  if(!container||!result)return;
  const extra=[];
  if(result.shortHomeJoined>0)extra.push(`Короткі домашні події, що приєднаються до свого тижня · ${result.shortHomeJoined}`);
  if(result.restedCovers>0)extra.push(`Відкладені вибрані обкладинки · ${result.restedCovers}`);
  if(extra.length){
   const note=document.createElement('p');
   note.textContent=extra.join(' · ');
   container.append(note);
  }
  if(result.restedCovers>0){
   const explain=document.createElement('p');
   explain.className='muted';
   explain.textContent='Коли до одного тижня потрапляє кілька вибраних обкладинок, лишається найновіша, а інші повернуться після скасування.';
   container.append(explain);
  }
  const kept=Array.isArray(result.shortHomeKept)?result.shortHomeKept:[];
  if(!kept.length)return;
  // An old album can have hundreds of edited events, so the list opens on demand.
  const more=document.createElement('details'),count=document.createElement('summary'),list=document.createElement('ul');
  count.textContent=`Короткі домашні події, що лишаються як є · ${kept.length}`;
  for(const g of kept){
   const row=document.createElement('li');
   row.textContent=g.reason==='splitStack'?`${g.title} — охоплює два тижні через стос або групу схожих фото, тому лишається як є.`:
    g.reason==='noLocation'?`${g.title} — не має даних про місце й містить стоси, схожі фото або вибрану обкладинку, тому лишається як є.`:
    `${g.title} — змінено вручну, тому лишається як є.`;
   list.append(row);
  }
  more.append(count,list);
  container.append(more);
 }
 function offer(inbox){
  const b=box();
  if(!b)return;
  const count=Number.isInteger(inbox?.shortHomeEvents)?inbox.shortHomeEvents:0;
  b.hidden=count<=0;
  if(b.hidden){b.replaceChildren();return}
  const n=count.toLocaleString(Locale.locale);
  b.innerHTML=`<p class="training-summary-lead"><strong>${'Домашні дні можна зібрати в тижні'} · ${esc(n)}</strong></p>`+
   `<p class="muted">${'Тепер альбом може збирати короткі домашні події в тижні, також ті, де є стоси, схожі фото чи вибрана обкладинка. Спершу перегляньте зміни. Без вашого підтвердження нічого не переміститься.'}</p>`+
   `<div class="training-summary-actions"><a class="primary" href="#admin-homes">${'Відкрити «Доми та поїздки»'}</a>`+
   `<button type="button" class="text-button" data-dismiss-short-home>${'Приховати'}</button></div>`;
  b.onclick=async ev=>{
   const btn=ev.target.closest('[data-dismiss-short-home]');
   if(!btn)return;
   btn.disabled=true;
   try{
    await api('/api/admin/homes/dismiss-short',{});
    b.hidden=true;b.replaceChildren();
   }catch(err){btn.disabled=false;toast(err.message)}
  };
 }
 function clear(){
  const b=box();
  if(b){b.hidden=true;b.replaceChildren()}
 }
 return {preview,offer,clear};
})();
