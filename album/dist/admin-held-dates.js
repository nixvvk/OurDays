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
   return `${g?`<strong class="paper-alert">Date is a guess: saved on ${esc(savedDay(g))}</strong>`:''}<label>Capture date${input('data-held-date',val)}</label>`;
  },
  all:photos=>photos.some(asks)?`<label class="held-date-all">Capture date for every selected photo without one${input('data-held-date-all')}</label>`:'',
  acceptButton(){
   const n=guessedReady().length;
   return `<button type="button" class="admin-restore" data-held-accept-guessed ${n?'':'hidden'}>Accept guessed dates (${n})</button>`;
  },
  update(){
   const btn=document.querySelector?.('[data-held-accept-guessed]');
   if(!btn)return;
   const n=guessedReady().length;
   btn.hidden=!n;
   btn.textContent=`Accept guessed dates (${n})`;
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
 if(!counts&&cleared)return `<div class="held-group"><p><strong>No longer marked as private · ${cleared}</strong><small>The album tells private photos apart better now. These photos still wait here. Nothing was shared.</small></p><button class="admin-restore" type="button" data-import="recheck">Look at them</button></div>`;
 if(!counts)return `<div class="held-group"><p><strong>Private review</strong><small>Check earlier holds for visible exposure using saved results. Nothing will be shared.</small></p><button class="admin-restore" type="button" data-import="recheck">Recheck private photos</button></div>`;
 const count=resumeTab(heldKind)?(held.resumeParts||[]).reduce((n,p)=>n+p.photos.length,0):0;
 const tabs={recheck:'No exposure flagged',flagged:'Exposure flagged',unverified:'Needs a manual check'};
 return `<div class="held-group"><div><strong>Privacy recheck</strong>
 <small>This check changes nothing. Flagged photos, missing results and previous decisions stay private.</small>
 <div class="people-tabs">${Object.entries(tabs).map(([id,label])=>
  `<button type="button" data-import="${id}" aria-pressed="${id===heldKind}">${label} · ${Number(counts[id])}</button>`).join('')}</div>
 ${count?'<div class="resume-imports"><button type="button" class="primary" data-resume-cleared>Resume cleared imports ('+count+')</button><small>Return all eligible photos with no exposure flagged across all pages. No selection needed. Ready photos will be visible to the family.</small></div><small role="status" id="resume-progress"></small>':
   resumeTab(heldKind)&&counts.recheck?'<small>Only finished imports can resume together. Check the remaining photos individually.</small>':''}
 </div></div>`;
}
function heldToolbar(labels){
 const end=held.offset+held.unsure.length,more=held.filtered>end;
 return `<div class="held-pages">
 <button type="button" class="text-button" data-held-page="-1" ${held.offset?'':'disabled'}>Previous page</button>
 <b>${held.offset+1}–${end} / ${held.filtered}</b>
 <button type="button" class="text-button" data-held-page="1" ${more?'':'disabled'}>Next page</button>
 <label>Per page <select data-held-limit>${[24,48,96].map(n=>`<option ${n===held.page?'selected':''}>${n}</option>`).join('')}</select></label></div>
 <div class="held-tools">
 <div><strong aria-live="polite">Selected now: <span id="held-count">0</span></strong>
 <button type="button" class="text-button" data-held-select>Select all eligible</button>
 <button type="button" class="text-button" data-held-private hidden>Select private photos</button>
 ${HeldNames.select()}
 ${HeldDates.acceptButton()}
 <button type="button" class="text-button" data-held-clear>Clear selection</button></div>
 <small id="held-explain" aria-live="polite" ${privateTab(heldKind)?'hidden':''}></small>
 ${privateTab(heldKind)?'<small>Tick photos to set them aside together. To add one, first confirm that it is safe.</small>':''}
 <div class="held-selection" hidden><div class="held-people"><span>In every selected photo</span>
 ${[...labels].map(([id,name])=>`<button type="button" class="held-person" data-held-tag="${esc(id)}" aria-pressed="false">${esc(name)}</button>`).join('')}</div>
 ${HeldDates.all(held.unsure)}
 <div><button type="button" class="admin-restore" data-held-many disabled>${heldKind==='prints'||heldKind==='undated'?'Add to Old photos':'Add selected'}</button>
 ${held.unsure.some(archiveChoice)?'<button type="button" class="admin-restore" data-print-documents disabled>Add to Old photos</button>':''}
 <button type="button" class="admin-delete" data-held-aside>Set aside selected</button>
 <small id="held-missing"></small></div></div></div>`;
}
/* What still holds the buttons for the selection back. Old photos need neither a date nor names, the album needs both. */
function heldMissing(chosen,waiting,archive,people){
 const secret=chosen.filter(p=>!heldEligible(p)).length;
 if(secret)return `Not confirmed as safe · ${secret}. You can set the selection aside. To add it, confirm these photos or untick them.`;
 if(waiting)return 'Wait for the selected previews to load.';
 const dates=chosen.filter(HeldDates.missing).length,needs=[];
 if(dates)needs.push(`Still need a date · ${dates}`);
 if(people)needs.push(`Still need people · ${people}`);
 if(archive&&(dates||people||chosen.every(p=>p.document)))needs.unshift('“Add to Old photos” is ready: it needs no date and no names.');
 else if(!archive&&chosen.some(archiveChoice))needs.push('Some of the selected pictures cannot go to Old photos yet. First check the private ones and the documents.');
 return needs.map(text=>/[.]$/.test(text)?text:text+'.').join(' ');
}
async function acceptGuessedDates(){
 const ready=HeldDates.guessedReady();
 if(!ready.length)return;
 const photos=ready.map(p=>({photo:p.id,members:[...heldPeople.get(p.id)],...HeldNames.sent(p.id),date:HeldDates.of(p),notDocument:true,differentPhoto:true}));
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos});
  for(const p of ready){heldPeople.delete(p.id);heldSelected.delete(p.id)}
  toast(heldAddResult(r,`Added to the album: ${r.added}`));await load();
  (document.querySelector?.('[data-held-select]')||document.querySelector?.('#held-last button, #held-tabs button'))?.focus?.();
 });
}
async function addHeldSelection(){
 const chosen=held.unsure.filter(p=>heldSelected.has(p.id));
 if(chosen.some(p=>p.printProof))return addOldPhotos(chosen);
 if(!chosen.length||chosen.some(p=>!heldEligible(p)||!HeldDates.of(p)||!heldPeople.get(p.id)?.size))return;
 const papers=chosen.filter(p=>p.document).length,privateCount=chosen.filter(p=>p.private).length;
 if(!await askAdmin('held',`Add selected photos (${chosen.length})?`,'Add selected',
  `Everyone will see the photos with the names you marked. You can undo this step.\n\nDocuments and screenshots · ${papers}\nConfirm you checked every photo for documents and screenshots.`+
  (privateCount?'\n\n'+'Private photos you confirmed for everyone'+' · '+privateCount:'')+HeldNames.asks(chosen)))return;
 const photos=chosen.map(p=>({photo:p.id,members:[...heldPeople.get(p.id)],...HeldNames.sent(p.id),...(HeldDates.typed(p.id)?{date:HeldDates.typed(p.id)}:{}),notDocument:true,differentPhoto:true,...(p.private?{confirmation:heldChecked.get(p.id)}:{})}));
 return heldRun(async()=>{
  const r=await api('/api/admin/held/add-many',{photos});
  for(const p of chosen)heldPeople.delete(p.id);
  heldSelected.clear();toast(heldAddResult(r,`Added to the album: ${r.added}`));await load();
 });
}

function heldAddResult(r,text){
 return r.stayed?text+'\n'+'Some suggested names changed. Still waiting'+' · '+r.stayed:text;
}
/* What to say after a refused step. If this page is out of date, it first shows the present list. Ticks, names and typed dates stay. */
async function heldRefused(err){
 if(err.status!==409&&err.status!==404)return err.message;
 try{await load()}catch{return err.message}
 return 'The list had changed and is refreshed now. Your selection is kept. Check it and try again.';
}
