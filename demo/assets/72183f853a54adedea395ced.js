/* Short home events: Overview one-time offer (dismissible, never moves anything by itself) and Homes & trips
   preview details (joined count, rested covers and kept short home events with their reasons).
   Loaded before admin.js, whose $, api, esc, toast and Locale it uses once the page runs. */
const ShortHome=(()=>{
 'use strict';
 const box=()=>$('#short-home-offer');
 function preview(result,container){
  if(!container||!result)return;
  const extra=[];
  if(result.shortHomeJoined>0)extra.push(`Short home events joining their week · ${result.shortHomeJoined}`);
  if(result.restedCovers>0)extra.push(`Chosen covers set aside · ${result.restedCovers}`);
  if(extra.length){
   const note=document.createElement('p');
   note.textContent=extra.join(' · ');
   container.append(note);
  }
  if(result.restedCovers>0){
   const explain=document.createElement('p');
   explain.className='muted';
   explain.textContent='When more than one chosen cover lands in one week, the newest stays and the others return on Undo.';
   container.append(explain);
  }
  const kept=Array.isArray(result.shortHomeKept)?result.shortHomeKept:[];
  if(!kept.length)return;
  // An old album can have hundreds of edited events, so the list opens on demand.
  const more=document.createElement('details'),count=document.createElement('summary'),list=document.createElement('ul');
  count.textContent=`Short home events that stay as they are · ${kept.length}`;
  for(const g of kept){
   const row=document.createElement('li');
   row.textContent=g.reason==='splitStack'?`${g.title} — spans two weeks across a stack or similar-photo group, so it stays as it is.`:
    g.reason==='noLocation'?`${g.title} — has no location data and has stacks, similar photos or a chosen cover, so it stays as it is.`:
    `${g.title} — was edited by hand, so it stays as it is.`;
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
  b.innerHTML=`<p class="training-summary-lead"><strong>${'Home days can be put together by week'} · ${esc(n)}</strong></p>`+
   `<p class="muted">${'The album can now join short home events into weeks, also those with stacks, similar photos or a chosen cover. Look at the preview first. Nothing moves until you apply it.'}</p>`+
   `<div class="training-summary-actions"><a class="primary" href="#admin-homes">${'Open Homes and trips'}</a>`+
   `<button type="button" class="text-button" data-dismiss-short-home>${'Dismiss'}</button></div>`;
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
