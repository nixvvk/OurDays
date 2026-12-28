'use strict';
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const fmt=d=>d?new Date(d.slice(0,10)+'T12:00:00').toLocaleDateString(Locale.locale,{day:'numeric',month:'long',year:'numeric'}):'';
const actions={'highlight-unpublish':'Hid a highlight from the family','highlight-undo':'Undid a highlight change',
 'highlight-approve':'Approved a highlight for the family','homes-place':'Placed trip photos','import-code':'Made a code for an import app','import-code-cancel':'Cancelled a code for an import app','import-connect':'Connected a computer that sends photos','import-disconnect':'Disconnected a computer that sends photos','import-confirm':'Let a computer send again','trip-later':'Deferred a trip photo','trip-later-undo':'Undid a trip choice','hide-import':'Hid photos from an import','undo-import':'Returned photos from a hidden import','import-retry':'Retried blocked import placement','import-dismiss':'Dismissed blocked import','homes-apply':'Updated homes and grouping rules','homes-undo':'Undid grouping change','homes-dismiss-short':'Dismissed short home events offer','dates-apply':'Changed photo dates','dates-undo':'Undid photo date change','event-cover':'Chose an event cover','event-cover-undo':'Undid an event cover choice','scene-auto':'Automatic scene grouping','scene-undo':'Undid scene grouping','held-many':'Held photos added to the album','person-advance':'Started the next round of face review','person-reject':'Ruled out a suggested name','person-confirm':'Confirmed selected faces','person-dismiss':'Set aside selected faces','person-later':'Postponed a group of faces','person-reopen':'Reopened selected faces','person-undo':'Undid a people decision','stack-auto':'Stacked similar photos automatically','stack-relink':'Put stacks back with their moved photos','backup-folder':'Backup folder changed','backup-run':'Backup started by hand','held-dismiss':'Held uploads set aside','video-allow':'Allowed a held video','video-dismiss':'Set a held video aside','video-names':'Corrected video names','video-keep-out':'Said who must stay out of videos','held-stack':'Held frames added behind their photos','held-add':'Held photo added to the album','held-undo':'Undid a step on held uploads','stack-cover':'Chose the photo a stack shows','stack-undo':'Undid an automatic stacking run','series-undo':'Undid series decision','series-different':'Different moments',login:'Signed in',logout:'Signed out','login-failed':'Wrong password',restore:'Returned to the album',delete:'Deleted for good','restore-removed-event':'Event restored',settings:'Settings changed',members:'Family changed','members-main-name':'Filled missing main-language names','admin-added':'Administrator added','admin-removed':'Administrator removed','password-changed':'Password changed','settings-reset':'Settings reset to the original','review-hide':'Reviewed: hidden','review-keep':'Reviewed: kept in the album','series-scan':'Looked for series, new found','series-hide':'Series: frame hidden','series-return':'Series: frame returned','series-keep':'Series: all frames kept','series-skip':'Series skipped'};
const settingNames={title:'Album name',caption:'Caption under the name',uploadNote:'Upload page note',festive:'Festive decoration',design:'Album design'},languageNames={ru:'Russian',en:'English',uk:'Українська'};
const actionName=l=>l.action==='delete'&&l.kind==='album'?'Hidden for good (archive)':actions[l.action]||l.action;
// How the service's log wording for family changes is shown (the Ukrainian copy translates these).
const logWords=['Added: ','Removed: ','Changed: ','Order of people'];
let data=null,events=new Map(),tabRequest=null;const picked=new Set();
const isAbortError=err=>!!(err&&(err.name==='AbortError'||err.code===20));
function tabSignal(){return tabRequest?.signal}
async function api(path,body,signal){
 if(body&&typeof body==='object'&&!Array.isArray(body)&&Object.keys(body).length===1&&body.signal&&typeof body.signal.aborted==='boolean'){
  signal=body.signal;body=undefined;
 }
 const r=await fetch(path,body===undefined?{cache:'no-store',credentials:'same-origin',signal}:{method:'POST',cache:'no-store',credentials:'same-origin',...(typeof FormData!=='undefined'&&body instanceof FormData?{body}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 let d={};try{d=await r.json()}catch{}
 if(r.status===401&&!path.endsWith('/login')){showLogin('Your session has ended. Please sign in again.');throw Error('Sign-in needed')}
 if(!r.ok)throw Object.assign(Error(Locale.error(d.error)||'The request failed'),{status:r.status,body:d,retryAfter:r.headers?.get?.('Retry-After')});return d;
}
function clearUndoToast(){
 const action=$('#toast button');
 if(action?.remove){action.remove();$('#toast').classList.remove('show')}
}
function toast(text,label,undo){
 const t=$('#toast');t.textContent=text;t.classList.add('show');clearTimeout(toast.timer);
 if(undo){
  const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=undo;t.append(b);
 }
 toast.timer=setTimeout(()=>{t.classList.remove('show');if(undo)t.replaceChildren()},undo?8500:3500);
}
const photoWord=n=>Locale.count(n,'photo'),eventWord=n=>Locale.count(n,'event');
// Date and place under a photo in People and Pets, so an admin can tell similar photos apart.
const photoMeta=(date,place,datePrecision)=>fmtPhotoDate({date,datePrecision})+' · '+(place?Locale.content(place):'Place unknown');
// A close, a navigation or an expired session always cancels the question.
// Only an explicit submit can run an action. Keep sensitive errors in the dialog.
function askAdmin(tool,title,action,text,{danger=false,preview='',password=false,submit}={}){
 const dialog=$('#admin-confirm'),section=tools.get(tool==='stacks'?'series':tool);
 if(dialog.open||dialog.onclose)return Promise.resolve(false);
 const epoch=navigation,form=dialog.querySelector('form'),input=form.elements.current;
 const ok=$('#confirm-ok'),cancel=$('#confirm-cancel'),close=$('#confirm-close');
 const image=$('#confirm-image'),error=$('#confirm-error');
 dialog.dataset.tool=tool;
 dialog.classList.toggle('destructive',danger);
 // A tool without an icon of its own shows the icon of its place in the menu.
 const icon=section.querySelector('svg')||$(`#care-tools a[data-area="${section.closest?.('[data-topics]')?.dataset.topics}"] svg`);
 if(icon)dialog.querySelector('.care-symbol').replaceChildren(icon.cloneNode(true));
 else dialog.querySelector('.care-symbol').replaceChildren();
 $('#confirm-section').textContent=(section.querySelector('span')||section).textContent.trim();
 $('#confirm-title').textContent=title;
 $('#confirm-text').textContent=text;
 ok.textContent=action;
 input.disabled=$('#confirm-password').hidden=!password;
 image.hidden=!preview;
 if(preview)image.src=preview;
 let result=false;
 function busy(on){
  ok.disabled=cancel.disabled=close.disabled=on;
  input.readOnly=on;
  form.setAttribute('aria-busy',String(on));
 }
 return new Promise(resolve=>{
  close.onclick=cancel.onclick=()=>dialog.close();
  dialog.oncancel=ev=>{if(ok.disabled)ev.preventDefault()};
  dialog.onclose=()=>{
   dialog.onclose=dialog.oncancel=form.onsubmit=close.onclick=cancel.onclick=null;
   busy(false);
   input.value='';input.disabled=true;
   image.removeAttribute('src');
   $('#confirm-title').textContent=$('#confirm-text').textContent=error.textContent='';
   resolve(epoch===navigation?result:false);
  };
  form.onsubmit=async ev=>{
   ev.preventDefault();
   if(ev.submitter!==ok||ok.disabled||!dialog.open)return;
   if(epoch!==navigation)return dialog.close();
   busy(true);
   error.textContent='';
   try{
    result=submit?await submit(input.value):true;
    if(dialog.open)dialog.close();
   }catch(err){
    if(!dialog.open)return;
    busy(false);
    error.textContent=err.message;
    if(password){input.value='';input.focus()}else ok.focus();
    error.scrollIntoView?.({block:'nearest'});
   }
  };
  dialog.showModal();
  dialog.querySelector('.confirm-content').scrollTop=0;
 });
}
