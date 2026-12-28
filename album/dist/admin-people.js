'use strict';
// People review is a focused part of the signed-in admin page.
let peopleMode=false,peopleResume=null;
const peopleWork = $('#people-work');
const peoplePath = '/api/admin/people';
let peopleState = null, peopleBusy = false, peopleSession = 0;
const peoplePicture = $('#people-picture');

let peopleTimer=null;
function stopPeopleTimer(){
 if(peopleTimer!==null)clearTimeout(peopleTimer);
 peopleTimer=null;
}
function resetPeople(){
 resetComparison();
 stopPeopleTimer();
 peopleSession++;
 peopleState=null;
 peopleBusy=false;
 peopleWork.inert=false;
 peopleWork.removeAttribute('aria-busy');
 relativeNames.clear();
 $('#people-index').textContent='';$('#people-index').hidden=true;
 $('#people-update').hidden=true;$('#people-update span').textContent='';
 $('#people-retry').textContent=$('#people-saved').textContent=$('#people-position').textContent=$('#people-conflict').textContent='';
 $('#people-progress').textContent='';$('#relative-page').value='';$('#relative-page-count').textContent='';
 $('#check-name').replaceChildren();
 $('#check-report').replaceChildren();
 $('#check-choices').hidden=true;
 $('#round-title').textContent=$('#people-question').textContent=$('#round-facts').textContent='';
 $('#pet-links').replaceChildren();$('#pet-groups').hidden=true;$('#relative-count').textContent=$('#relative-range').textContent='';
 $('#relative-grid').replaceChildren();$('#relative-pick').replaceChildren();$('#relative-add').reset();
 $('#people-name').replaceChildren();$('#people-filter').replaceChildren();$('#guided-person').replaceChildren();
 peoplePicture.close();
 peopleWork.hidden=true;
 $('#people-grid').replaceChildren();
 $('#people-note').textContent='';
}

// Move the three shared panels, preserving their listeners and their exact Training positions.
const panelSlots=new Map();
function seatPeople(open){
 if(open===peopleMode)return;
 peopleMode=open;
 resetFacesTraining();
 $('#training-error').textContent='';
 if(open){
  for(const id of ['training-error','training-autoname','training-other-faces']){
   const panel=$('#'+id),slot=document.createComment(id);
   panel.before(slot);panelSlots.set(panel,slot);peopleWork.append(panel);
  }
 }else{
  for(const [panel,slot] of panelSlots)slot.replaceWith(panel);
  panelSlots.clear();
 }
}
function rememberPeople(){
 const state=peopleState;
 if(state&&!peopleBusy){
  const {view,person,offset,card}=state;
  peopleResume={view,person,offset,card,scroll:window.scrollY,results:!!recognition?.results,
   name:$('#people-name').value,choice:[...document.querySelectorAll('#people-grid input:checked')].map(b=>b.value)};
 }else peopleResume=null;
 resetRecognition();resetPeople();seatPeople(false);
}
function resumeCard(saved,state){
 return saved.view===state.view&&saved.person===state.person&&saved.offset===state.offset&&
  JSON.stringify(saved.card)===JSON.stringify(state.card);
}
async function openPeople(version){
 const request=reviewParams.get('people')||'1';
 const saved=request==='1'?peopleResume:null;
 const unavailable=$('#people-unavailable');
 unavailable.hidden=true;
 seatPeople(true);
 overviewScans(version);
 if(indexReadyForReview){
  const initial=request==='discover'?'people':['checks','guided'].includes(request)?request:'start';
  await loadPeople(saved?.view||initial,saved?.person||'',saved?.offset||0);
 }
 if(version!==navigation)return;
 const state=peopleState;
 if(!state){
  unavailable.querySelector('span').textContent=$('#admin-status').textContent||
   'Check face recognition in Album settings. You can still review pets and edit profiles.';
  unavailable.hidden=false;
  globalThis.VideoPeople?.open(request==='results',true);
  return;
 }
 const same=saved&&resumeCard(saved,state);
 if(saved&&state.card&&state.view!=='checks'){
  for(const box of document.querySelectorAll('#people-grid input'))box.checked=same&&saved.choice.includes(box.value);
  if(same)$('#people-name').value=saved.name;
  else $('#people-retry').textContent='The group changed. Check the faces before confirming.';
  updatePeopleSelection();
 }
 const ready=state.guided?.ready&&!state.refreshing&&state.view==='guided';
 startRecognition('people',saved?saved.results:request==='results'||(request==='1'&&ready));
 if(same)return saved.scroll;
}

const relativeNames=new Map();
const displayRelative=id=>{
 const n=peopleState?.pets?.[id]?.name;
 return n?.[Locale.lang]||n?.en||n?.uk||relativeNames.get(id)||Locale.member(id);
};
function petGroups(state){
 const pets=Object.entries(state.pets||{});
 const box=$('#pet-groups'),links=$('#pet-links'),note=$('#pet-empty');
 // A pet filtered in the legacy face queue may still have face examples.
 box.hidden=!pets.length||!state.pets[state.person]||state.view==='checks';
 links.replaceChildren();
 if(box.hidden)return;
 for(const [id,pet] of pets){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.petFilter=id;
  button.textContent=displayRelative(id)+' · '+pet.examples;
  button.setAttribute('aria-pressed',String(['next','people'].includes(state.view)&&state.person===id));
  links.append(button);
 }
 const current=state.pets[state.person];
 note.hidden=!['next','people'].includes(state.view)||!current||!!state.card||state.refreshing;
 if(!note.hidden)note.querySelector('span').textContent=current.examples?
  'No suggestions for this pet right now. Confirm more examples in unnamed groups when you see this pet.':
  'No confirmed examples yet. Find a picture of your pet in an unnamed group, choose the pet below the pictures and confirm. Photo tags alone do not teach pet recognition.';
}
const relativePageSize=12;
function relativePage(state){
 const start=state.groups[0]?.offset||0;
 return {number:1+Math.floor(start/relativePageSize),pages:Math.ceil(state.total/relativePageSize),
  first:start+1,last:start+state.groups.length};
}
function browseRelatives(number){
 if(!['people','discover'].includes(peopleState?.view)||!Number.isInteger(number)||number<1||number>relativePage(peopleState).pages)return;
 return loadPeople(peopleState.view,peopleState.person||'',(number-1)*relativePageSize,'',0,true);
}
$('#relative-pages').onsubmit=ev=>{
 ev.preventDefault();
 browseRelatives($('#relative-page').valueAsNumber);
};
function relativeGroups(state){
 const box=$('#find-relative'),grid=$('#relative-grid');
 const browsing=['discover','people'].includes(state.view);
 box.hidden=!browsing;
 $('#relative-add').hidden=!browsing||!state.card;
 grid.replaceChildren();
 if(!browsing)return;
 const {number,pages,first,last}=relativePage(state);
 $('#relative-range').textContent=state.total?'Groups · '+first+'–'+last+' / '+state.total:'';
 $('#relative-pages').hidden=pages<2;
 $('#relative-prev').disabled=number<=1;
 $('#relative-next').disabled=number>=pages;
 $('#relative-page').max=pages;
 $('#relative-page').value=number;
 $('#relative-page-count').textContent=pages;
 const selected=state.groups.find(g=>g.offset===state.offset);
 const summary=$('#relative-count');
 summary.hidden=!selected;
 summary.textContent=selected?photoWord(selected.count)+' · '+eventWord(selected.events)+' · '+'Examples shown'+' '+state.card.faces.length:'';
 const pick=$('#relative-pick'),previous=pick.value;
 pick.innerHTML=personOptions(Object.keys(state.examples),'Choose a person');
 pick.value=previous;
 $('#relative-start').disabled=!pick.value;
 for(const g of state.groups){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.recurring=g.offset;
  button.setAttribute('aria-pressed',String(g.offset===state.offset));
  button.innerHTML='<img width="128" height="128" loading="lazy" decoding="async" alt=""><span></span>';
  const img=button.querySelector('img');
  img.onload=()=>{img.classList?.remove('crop-missing');button.classList?.remove('crop-missing')};
  img.onerror=()=>{img.classList?.add('crop-missing');button.classList?.add('crop-missing')};
  img.src=peoplePath+'/'+encodeURIComponent(g.face)+'/crop';
  button.querySelector('span').textContent=(state.view==='people'?(g.member?displayRelative(g.member):'No name yet')+' · ':'')+photoWord(g.count)+' · '+eventWord(g.events);
  grid.append(button);
 }
 if(!state.groups.length&&!state.refreshing)grid.textContent=state.view==='people'?'No groups here':'No unnamed groups to review.';
}
$('#relative-pick').onchange=ev=>{$('#relative-start').disabled=!ev.target.value};
$('#relative-start').onclick=()=>loadPeople('focus',$('#relative-pick').value);
$('#relative-add').onsubmit=async ev=>{
 ev.preventDefault();
 const form=ev.target,name=form.elements.relative.value.trim(),before=peopleState;
 const rawGroup=form.elements.group?form.elements.group.value:'relatives';
 const group=['family','relatives','friends'].includes(rawGroup)?rawGroup:'relatives';
 if(!name||peopleBusy||!['people','discover'].includes(before.view))return;
 if(!await askAdmin('discover',`Add “${name}” to the family?`,'Add to family',
  'This name will appear on all devices. You will check the faces separately.'))return;
 const session=peopleSession;
 const selected=new Set([...document.querySelectorAll('#people-grid input:checked')].map(b=>b.value));
 peopleBusy=true;peopleWork.inert=true;
 try{
  const result=await api(peoplePath+'/relative',{name,group});
  if(peopleSession!==session)return;
  relativeNames.set(result.id,result.name);
  form.reset();
  const next=await api(peoplePath+'?'+new URLSearchParams({view:before.view,person:before.person||'',offset:before.offset}));
  if(peopleSession!==session)return;
  drawPeople(next);
  if(recognition?.kind==='people')refreshRecognition(recognition);
  const same=next.card&&JSON.stringify(next.card.faces.map(f=>f.id))===JSON.stringify(before.card.faces.map(f=>f.id));
  if(same){
   for(const box of document.querySelectorAll('#people-grid input'))box.checked=selected.has(box.value);
   $('#people-name').value=result.id;
   updatePeopleSelection();
  }
  $('#people-note').textContent=same?'Name added. Check the faces, then confirm.':'Family saved. This group changed. Check the new faces before naming them.';
 }catch(err){if(peopleSession===session)$('#people-note').textContent=err.message}
 finally{if(peopleSession===session){peopleBusy=false;peopleWork.inert=false}}
};

function personOptions(keys,empty,pets={},groups){
 const count=id=>groups?' · '+(groups[id]||0):'';
 const options=ids=>ids.map(id=>
  '<option value="'+esc(id)+'">'+esc(displayRelative(id))+count(id)+'</option>').join('');
 const ids=Object.keys(pets);
 return '<option value="">'+esc(empty)+'</option>'+options(keys)+
  (ids.length?'<optgroup label="'+esc('Pets')+'">'+options(ids)+'</optgroup>':'');
}
function peoplePosition(state){
 if(!state.card||['guided','focus','checks'].includes(state.view))return '';
 const group=state.groups?.find(g=>g.offset===state.offset);
 const position='Group '+(state.offset+1)+' of '+state.total;
 return group?position+'   ·   '+'Photos shown · '+state.card.faces.length+' of '+group.count:position;
}
function peopleReceipt(action,selected,shown){
 if(!['confirm','dismiss','later','reject','reopen'].includes(action))return '';
 const saved=action==='confirm'?'Faces confirmed · ':action==='dismiss'?'Faces set aside · ':
  action==='reopen'?'Faces returned to review · ':action==='reject'?'Name ruled out for faces · ':'Faces moved to Later · ';
 return saved+selected+(shown>selected?'   ·   '+'Left unchanged · '+(shown-selected):'');
}
function updatePeopleSelection(){
 if(!peopleState?.card)return;
 const chosen=[...document.querySelectorAll('#people-grid input:checked')];
 const name=$('#people-name');
 const assigned=new Set(peopleState.card.faces.filter(f=>chosen.some(box=>box.value===f.id)).flatMap(f=>f.assigned));
 for(const option of name.options)option.disabled=assigned.has(option.value);
 if(assigned.has(name.value))name.value='';
 const pet=peopleState.pets?.[name.value];
 const help=$('#people-pet-help');
 help.hidden=!pet||peopleState.view==='done'||!chosen.length;
 help.textContent=pet?'Pet suggestions use only confirmed pets. You choose every name. Examples · '+pet.examples:'';
 const status=input=>input.closest('article').querySelector('img').dataset.ready;
 const ready=input=>status(input)==='yes';
 const loaded=chosen.every(ready);
 const pending=chosen.some(input=>!status(input));
 const {card,view}=peopleState;
 const all=chosen.length===card.faces.length;
 const none=chosen.length===0;
 const selected=new Set(chosen.map(box=>box.value));
 const first=new Map(),conflicts=new Set();
 if(view!=='done')card.faces.forEach((f,i)=>{
  if(!selected.has(f.id))return;
  const photo=f.samePhotoAs||i+1;
  if(first.has(photo))conflicts.add(first.get(photo)).add(i+1);
  else first.set(photo,i+1);
 });
 $('#people-conflict').textContent=conflicts.size?'Select one face per photo to confirm a name. Check faces · '+[...conflicts].join(', '):'';
 $('#people-picked').textContent='Selected faces · '+chosen.length+' of '+card.faces.length;
 $('#people-all').hidden=all;
 $('.people-confirm').hidden=view==='done'||none;
 // This action refers to the question, never to the dropdown or to a subset.
 const canReject=view!=='done'&&!!card.member&&(all||none);
 $('#people-ruleout').hidden=!canReject;
 $('[data-people-action="reject"]').disabled=!canReject||![...document.querySelectorAll('#people-grid input')].every(ready);
 for(const btn of peopleWork.querySelectorAll('.people-secondary [data-people-action]')){
  // Setting faces aside or returning them to review assigns no name.
  btn.disabled=none||pending;
 }
 $('[data-people-action="confirm"]').disabled=none||!loaded||!name.value||conflicts.size>0;
}
function drawChecks(state){
 const g=state.checks,active=!!state.card;
 $('#round-number').textContent='Round '+g.number+' / '+g.rounds;
 $('#round-title').textContent=active?'Face '+(g.used+1)+' / '+g.size:g.more?'Round complete':'Face checks complete';
 const meter=$('#round-meter');
 meter.hidden=!active;meter.max=Math.max(g.size,1);meter.value=g.used;
 $('#round-description').textContent=active?'A mix of uncertain suggestions and random checks. Automatic naming is off.':
  'Only random checks count toward the 1% error target for each person. Automatic naming stays off.';
 $('#round-facts').textContent='Answers saved · '+g.done+' / '+g.total;
 const advance=$('#round-advance');
 advance.hidden=!g.more;
 advance.textContent='Start round '+(g.number+1);
 $('#round-open').hidden=active;
 $('#round-open').className='text-button';
 const report=$('#check-report');
 report.hidden=active;
 if(!active){
  const summary=document.createElement('strong');
  summary.textContent='Verification by person';
  report.append(summary);
  for(const [id,v] of Object.entries(g.verification)){
   const row=document.createElement('div');
   const name=document.createElement('span');
   name.textContent=displayRelative(id);
   const detail=document.createElement('span');
   detail.textContent='Correct · '+v.right+'   /   '+'Wrong · '+v.wrong+'   /   '+'Uncertain · '+v.unsure;
   row.append(name,detail);report.append(row);
  }
  const note=document.createElement('small');
  note.textContent='These results are preliminary. An uncertain answer cannot count as a correct match.';
  report.append(note);
 }
}
function drawCheckCard(state){
 const f=state.card.faces[0],choices=$('#check-choices'),pick=$('#check-name');
 $('#check-correct').open=false;
 pick.innerHTML=personOptions(Object.keys(state.examples).filter(m=>m!==state.card.member&&!f.assigned.includes(m)),'Choose a person');
 pick.value='';
 const grid=$('#people-grid'),box=document.createElement('article');
 const date=f.awaitPeople&&!f.date?'Undated import · approve sharing in Sort imports':f.needPeople?'Private import · two named family members add this photo to the album':f.awaitPeople?'Private import · confirming a name adds this photo to the album':photoMeta(f.date,f.place,f.datePrecision)+(f.event&&f.event!==f.place?' · '+Locale.content(f.event):'');
 const path=peoplePath+'/'+f.id;
 const full=document.createElement('button');
 full.type='button';full.className='text-button';full.textContent='View full photo';
 const img=document.createElement('img');img.alt=date;
 const label=document.createElement('span');label.textContent=date;
 const show=()=>{
  const picture=peoplePicture.querySelector('img');
  picture.alt=date;picture.src=path+'/picture';
  peoplePicture.querySelector('p').textContent=date;peoplePicture.showModal();
 };
 full.onclick=show;
 const buttons=choices.querySelectorAll('button');
 const ready=()=>{
  for(const btn of buttons){
   const action=btn.dataset.check;
   btn.disabled=action==='unsure'?!img.dataset.ready:img.dataset.ready!=='yes'||(action==='correct'&&!pick.value);
  }
 };
 pick.onchange=ready;
 ready();
 img.onload=()=>{if(peopleState===state){img.dataset.ready='yes';ready()}};
 img.onerror=()=>{if(peopleState===state){img.dataset.ready='no';ready();$('#people-note').textContent='This face is unavailable. Choose “Not sure” or refresh groups.'}};
 box.append(img,label,full);grid.append(box);
 img.src=path+'/crop';
}
function updateTitle(state){
 if(!state.update||state.update==='working')return 'Updating suggestions…';
 return ['failed','off','paused'].includes(state.update)?'Suggestions unavailable':'Waiting for suggestions';
}
function updateMessage(state){
 const status={
  failed:'The last face job failed. Check Training and retry failed jobs.',
  blocked:'Another job must finish first. Check for failed jobs in Training.',
  queued:'The face check is in the queue. This page will refresh automatically.',
  retrying:'Processing encountered a problem. The server will try again.',
  off:'The face reader is off. Check the reader in Training.',
  paused:'Face processing is paused. Check recovery in the admin page.',
  waiting:'Waiting for the latest suggestions. This page will refresh automatically.',
  working:'The server is updating matches. This page will refresh automatically.'
 };
 return status[state.update]||status.waiting;
}
function drawRound(state){
 const guided=['guided','focus','checks'].includes(state.view);
 const docs=$('#round-documents');
 if(docs)docs.hidden=!guided||!!state.card||!!state.refreshing;
 const g=state.guided;
 $('#people-round').hidden=!guided;
 $('#round-verify').hidden=!state.canVerify;
 $('#round-find').hidden=state.view!=='focus';
 const petEmpty=state.view==='next'&&state.pets?.[state.person]&&!state.refreshing;
 $('.people-panel').hidden=!state.card&&(guided||petEmpty||['discover','people'].includes(state.view)||state.refreshing);
 $('#people-filter').hidden=guided||state.view==='discover';
 $('#people-progress').hidden=guided||state.view==='discover';
 $('#people-paging').hidden=guided||!state.card;
 $('#people-guidance').hidden=state.view==='checks'||(guided&&!state.card);
 $('#check-report').replaceChildren();$('#check-report').hidden=true;
 if(state.view==='checks')return drawChecks(state);
 if(!guided)return;
 const active=!!state.card;
 const count=state.view==='focus'?state.examples[state.person]||0:Object.values(state.examples).reduce((a,b)=>a+b,0);
 const number=Math.min(g.max||5,g.number+(g.prior||0));
 $('#round-number').textContent=(number>g.normal?'Optional round ':'Round ')+number+(number>g.normal?'':' / '+g.normal);
 $('#round-title').textContent=state.refreshing?updateTitle(state):active?'Groups answered · '+g.used+' / '+g.size:
  g.more?'Round complete':g.ready?'No more training groups right now':'Round complete';
 if(!active&&!g.more)$('#round-number').textContent='';
 if(state.view==='focus')$('#round-title').textContent=displayRelative(state.person)+' · '+$('#round-title').textContent;
 const progress=$('#round-meter');
 progress.hidden=!active;progress.max=g.size;progress.value=g.used;
 const explanations={
  seed:'Start with clear examples of relatives who have fewer confirmations. A round has up to ten groups.',
  era:'This fills a gap in the family’s timeline. Check how this person looked at another age.',
  missing:'These photos may be missing a name. Check the faces before adding it.',
  unknown:'These faces look alike. Choose a name only if you recognize them.'
 };
 $('#round-description').textContent=state.refreshing?updateMessage(state):active?explanations[g.why]:
  g.ready?(g.more?'You can stop here. A short extra round is available if you want to improve suggestions.':state.canVerify?'Your examples are saved. Run the accuracy test before applying names across the album.':'Your answers are saved. You can always review more faces in People.'):
  'Your answers have updated the suggestions. Start the next round when you’re ready.';
 const facts=['Confirmed faces · '+count];
 if(g.used)facts.push('Names added this round · '+g.newNames,'Examples from new events · '+g.events);
 $('#round-facts').replaceChildren(...facts.map(text=>{
  const item=document.createElement('span');item.textContent=text;return item;
 }));
 const advance=$('#round-advance');
 advance.hidden=!g.more;
 advance.textContent=(g.ready?'Try optional round ':'Start round ')+(number+1);
 $('#round-open').hidden=active||state.refreshing||state.view==='focus';
 $('#round-open').className=g.ready?'primary':'text-button';
}

// The results endpoint only serves visible photos. Compare on request, never prefetch.
function comparisonPhoto(page,card){
 if(!card?.member||page.member!==card.member||page.view!=='confirmed')return null;
 const candidates=new Set(card.faces.map(face=>String(face.id)));
 return page.photos.find(p=>!p.hidden&&p.crop&&p.face!=null&&!candidates.has(String(p.face)))||null;
}
let exampleVersion=0;
function resetComparison(){
 exampleVersion++;
 $('#people-compare').open=false;
 $('#people-compare').hidden=true;
 $('#people-example').replaceChildren();
}
$('#people-compare').addEventListener('toggle',async event=>{
 const version=++exampleVersion,box=$('#people-example'),card=peopleState?.card;
 box.replaceChildren();
 if(!event.target.open||event.target.hidden||!card?.member)return;
 box.textContent='Opening…';
 try{
  const path=resultPath+'/'+encodeURIComponent(card.member)+'?view=confirmed&offset=0&limit=24';
  const page=await api(path,undefined,tabSignal());
  if(version!==exampleVersion||card!==peopleState?.card)return;
  const photo=comparisonPhoto(page,card);
  if(!photo){box.textContent='No recent confirmed face to compare.';return}
  const img=document.createElement('img');
  img.alt=displayRelative(card.member);
  img.onerror=()=>{if(version===exampleVersion)box.textContent='This example is unavailable.'};
  img.src=photo.crop;
  box.replaceChildren(img,displayRelative(card.member)+' · '+resultPhotoLabel(photo));
 }catch(err){
  if(version===exampleVersion&&!isAbortError(err))box.textContent='This example is unavailable.';
 }
});
function drawPeople(state){
 resetComparison();
 $('#people-compare').hidden=!state.card?.member||!state.examples?.[state.card.member]||state.view==='done'||state.view==='checks';
 $('#round-info').open=!state.card||state.refreshing||state.view==='checks';
 if(peopleMode){
  resetFacesTraining();
  $('#training-error').textContent='';
 }
 peopleState=state;
 const {counts,view,card,offset,total,examples}=state;
 const done=view==='done',checking=view==='checks';
 peopleWork.classList.toggle('checking',checking);
 $('[data-queue="checks"]').hidden=!state.checks;
 $('#check-choices').hidden=!checking||!card;
 for(const btn of peopleWork.querySelectorAll('[data-queue]')){
  btn.setAttribute('aria-pressed',String(btn.dataset.queue===view));
  const badge=btn.querySelector('b');
  if(badge)badge.textContent=btn.dataset.queue==='people'&&state.directory?state.directory['@named']+state.directory['@unknown']:counts[btn.dataset.queue]??'';
 }
 const indexNote=$('#people-index');
 indexNote.hidden=!state.waitingIndex;
 indexNote.textContent=state.waitingIndex?'Imported photos outside the current face index · '+state.waitingIndex:'';
 const update=$('#people-update');
 update.hidden=!state.refreshing;
 update.querySelector('span').textContent=state.refreshing?
  (['guided','focus'].includes(view)?'':updateMessage(state)):'';
 update.querySelector('a').href=location.pathname+'#admin-training';
 const quick=$('#guided-person');
 $('#guided-person-field').hidden=!['guided','focus'].includes(view);
 quick.innerHTML=personOptions(Object.keys(examples),'Whole family');
 quick.value=view==='focus'?state.person:'';
 const filter=$('#people-filter');
 filter.innerHTML=personOptions(Object.keys(examples),'All suggestions',state.pets,state.byMember);
 if(state.directory){
  const n=state.directory;
  const labels=[['','All pending',n['@named']+n['@unknown']],['@named','Suggested name',n['@named']],['@unknown','No name yet',n['@unknown']],['@later','Later',n['@later']]];
  filter.firstElementChild.remove();
  filter.insertAdjacentHTML('afterbegin',labels.map(([value,label,count])=>'<option value="'+value+'">'+esc(label)+' · '+count+'</option>').join(''));
 }
 filter.value=state.person;
 drawRound(state);
 relativeGroups(state);
 petGroups(state);
 const instructions=$('#people-manual');
 instructions.hidden=false;
 instructions.textContent=checking?'Check suggestions before turning on automatic naming.':
  done?'Review a past decision or return selected faces for another look.':
  state.person==='@later'?'These groups are undecided. Name them now or return them for review.':
  ['guided','focus'].includes(view)?'Start here to teach the album names in short rounds. You can stop after any round.':
  'Optional review. One person can appear in several groups. You can finish Quick setup without reviewing them all.';
 const progress=[];
 if(!state.pets?.[state.person]){
  const confirmed=state.person&&!state.person.startsWith('@')?examples[state.person]||0:Object.values(examples).reduce((a,b)=>a+b,0);
  progress.push('Confirmed faces · '+confirmed);
 }
 $('#people-position').textContent=peoplePosition(state);
 if(state.directory)progress.push('All pending'+' · '+(state.directory['@named']+state.directory['@unknown']),'Later'+' · '+state.directory['@later'],'Reviewed'+' · '+counts.done);
 else if(!state.person&&state.byMember)progress.push('Groups without a suggested name · '+(state.byMember['']||0));
 $('#people-progress').textContent=progress.join('   ·   ');
 $('#people-prev').disabled=!offset;
 $('#people-next').disabled=offset+1>=total;
 $('[data-people-action="undo"]').hidden=!state.undo;
 $('#people-help').hidden=$('#people-actions').hidden=!card;
 const grid=$('#people-grid');
 grid.replaceChildren();
 const title=$('#people-question'),source=$('#people-source');
 source.textContent='';
 if(!card){
  title.textContent=state.refreshing?updateTitle(state):view==='next'&&state.person?'No suggestions for this name right now.':'No groups here';
  return;
 }
 if(checking){
  $('#people-help').hidden=$('#people-actions').hidden=true;
  title.textContent='Is this '+displayRelative(card.member)+'?';
  drawCheckCard(state);
  return;
 }
 const name=card.member?displayRelative(card.member):'';
 source.textContent=done?'Your decision':state.pets?.[card.member]?'Suggested from confirmed pets':card.learned?'Based on your confirmations':name?'Suggested from library tags':'Similar faces';
 title.textContent=done?(name||'Not a family member'):name?'Is this '+name+'?':'Who is this?';
 for(const f of card.faces){
  const tile=document.createElement('article');
  const label=f.awaitPeople&&!f.date?'Undated import · approve sharing in Sort imports':f.needPeople?'Private import · two named family members add this photo to the album':f.awaitPeople?'Private import · confirming a name adds this photo to the album':photoMeta(f.date,f.place,f.datePrecision)+(f.event&&f.event!==f.place?' · '+Locale.content(f.event):'');
  tile.innerHTML='<label><img alt=""><input type="checkbox" checked><span></span></label><button type="button" class="text-button">View full photo</button>';
  const input=tile.querySelector('input'),img=tile.querySelector('img');
  input.value=f.id;
  tile.querySelector('span').textContent=label;
  input.onchange=updatePeopleSelection;
  img.onload=()=>{if(peopleState===state){img.dataset.ready='yes';updatePeopleSelection()}};
  img.onerror=()=>{if(peopleState===state){img.dataset.ready='no';$('#people-note').textContent='A photo is unavailable. Uncheck it or set it aside.';updatePeopleSelection()}};
  const path=peoplePath+'/'+f.id;
  img.src=path+'/crop';
  tile.querySelector('button').onclick=()=>{
   const picture=peoplePicture.querySelector('img');
   picture.alt=label;
   picture.src=path+'/picture';
   peoplePicture.querySelector('p').textContent=label;
   peoplePicture.showModal();
  };
  grid.append(tile);
 }
 const member=$('#people-name');
 const pets=view==='focus'?undefined:state.pets;
 member.innerHTML=personOptions(Object.keys(examples),pets?'Choose a person or pet':'Choose a person',pets);
 member.value=card.member;
 member.disabled=view==='focus';
 $('[data-people-action="reject"]').textContent=(card.faces.length===1?'This isn’t ':'None of these are ')+name;
 $('[data-people-action="later"]').hidden=state.person==='@later'||!['people','next','guided','discover','focus'].includes(view);
 $('[data-people-action="dismiss"]').hidden=done;
 $('[data-people-action="reopen"]').hidden=state.person!=='@later'&&!['later','done'].includes(view);
 updatePeopleSelection();
}
function waitForPeople(state,attempt){
 stopPeopleTimer();
 if(!state.refreshing||state.card)return;
 if(attempt>=30)$('#people-note').textContent='Still waiting. You can leave this page and return later.';
 const session=peopleSession;
 peopleTimer=setTimeout(()=>{
  peopleTimer=null;
  if(session!==peopleSession||peopleState!==state||peopleWork.hidden||peopleBusy)return;
  // Only retry the read. Never replay a decision or replace an active card.
  loadPeople(state.view,state.person,state.offset,'',attempt+1);
 },attempt>=30?30000:Math.min(8000,2000+attempt*500));
}
async function refreshAfterConflict(before,session,version){
 // The index may have changed between viewing and saving. Only retry the read.
 const {view,person,offset}=before;
 const chosen=new Set([...document.querySelectorAll('#people-grid input:checked')].map(box=>box.value));
 const name=$('#people-name').value;
 const retry=$('#people-retry');
 let current;
 try{
  current=await api(peoplePath+'?'+new URLSearchParams({view,person,offset}),undefined,tabSignal());
 }catch(err){
  if(isAbortError(err))return;
 }
 if(session!==peopleSession||version!==navigation)return;
 if(!current?.available){
  retry.textContent='Nothing was saved. Refresh groups to try again.';
  $('#people-actions').hidden=$('#check-choices').hidden=$('#round-advance').hidden=true;
 }else{
  drawPeople(current);
  const same=current.card&&current.view===view&&current.person===person&&JSON.stringify(current.card)===JSON.stringify(before.card);
  if(current.card&&view!=='checks'){
   for(const box of document.querySelectorAll('#people-grid input'))box.checked=!!same&&chosen.has(box.value);
   if(same)$('#people-name').value=name;
   updatePeopleSelection();
  }
  retry.textContent=same?'Nothing was saved. Check your selection and confirm again.':
   'Nothing was saved. The list changed. Review the latest suggestions before answering.';
  waitForPeople(current,0);
 }
 retry.scrollIntoView({block:'nearest'});
}
async function loadPeople(view='guided',person='',offset=0,action='',attempt=0,pageChange=false){
 if(peopleBusy)return;
 stopPeopleTimer();
 const session=peopleSession,version=navigation;
 const note=$('#people-note'),saved=$('#people-saved');
 // Keep the receipt across read-only polling, never across a new action or navigation.
 if(!attempt)saved.textContent=$('#people-retry').textContent='';
 let receipt='';
 peopleBusy=true;
 peopleWork.inert=true;
 peopleWork.setAttribute('aria-busy','true');
 note.textContent='';
 try{
  let next;
  if(action){
   const {revision,view,person,offset,undo}=peopleState;
   const {card}=peopleState;
   const check=view==='checks';
   const faces=check?(card?.faces.map(f=>f.id)||[]):action==='reject'?card.faces.map(f=>f.id):
    [...document.querySelectorAll('#people-grid input:checked')].map(input=>input.value);
   const member=check?(action==='correct'?$('#check-name').value:card?.member||''):action==='reject'?card.member:$('#people-name').value;
   if(action==='correct')action='confirm';
   next=await api(peoplePath+'/decide',{action,faces,member,revision,view,person,offset,batch:undo});
   if(!check)receipt=peopleReceipt(action,faces.length,card?.faces.length||0);
   if(view==='discover'&&action==='confirm'&&!peopleState.pets?.[member]&&session===peopleSession&&version===navigation){
    // The decision already succeeded. A failed follow-up cannot undo it.
    try{next=await api(peoplePath+'?'+new URLSearchParams({view:'focus',person:member}),undefined,tabSignal())}
    catch(e){if(!isAbortError(e)&&session===peopleSession&&version===navigation)note.textContent='Answer saved. Refresh groups to see the latest suggestions.'}
   }
  }else next=await api(peoplePath+'?'+new URLSearchParams({view,person,offset}),undefined,tabSignal());
  if(session!==peopleSession||version!==navigation)return;
  if(!next.available){resetPeople();$('#admin-status').textContent='People review is not enabled on this server.';return}
  peopleWork.hidden=false;
  if(receipt)saved.textContent=receipt;
  drawPeople(next);
  if(action&&recognition?.kind==='people')refreshRecognition(recognition);
  peopleWork.inert=false;
  waitForPeople(next,attempt);
  if(['people','discover'].includes(next.view)&&pageChange===true){
   const range=$('#relative-range');
   range.focus({preventScroll:true});
   range.scrollIntoView({block:'start'});
   return;
  }
  if(pageChange==='open'&&next.card){
   $('#people-question').focus({preventScroll:true});
   $('.people-panel').scrollIntoView({block:'start'});
   return;
  }
  if(action==='advance')$('#round-title').focus({preventScroll:true});
  else if(action==='reject')toast('Name ruled out. Find these faces in People under Later.');
  else if(action)toast(action==='undo'?'Decision undone':action==='confirm'?(next.refreshing?'Answer saved.':'Confirmed. Suggestions updated.'):'Review updated');
  const heading=['guided','focus','checks'].includes(next.view)?$('#round-title'):$('#people-question');
  if(receipt&&next.view==='people')saved.scrollIntoView({block:'nearest'});
  else if(!attempt&&heading.getBoundingClientRect().top<0)peopleWork.scrollIntoView({block:'start'});
 }catch(err){
  if(isAbortError(err)||session!==peopleSession||version!==navigation)return;
  if(attempt&&peopleState?.refreshing&&(!err.status||err.status>=500)){
   waitForPeople(peopleState,attempt+1);
  }
  const failed=peopleState?.card?.faces.findIndex(f=>f.id===err.body?.unavailableFace)??-1;
  if(err.status===409&&failed>=0){
   const input=document.querySelectorAll('#people-grid input')[failed];
   note.textContent=input?'Nothing was saved. Uncheck this face or set it aside. Face · '+(failed+1):
    'Nothing was saved. Choose “Not sure” or refresh groups.';
   if(input){
    const tile=input.closest('article');
    tile.querySelector('img').dataset.ready='no';
    input.setAttribute('aria-invalid','true');
    input.setAttribute('aria-describedby','people-note');
    updatePeopleSelection();
   }else if(peopleState.view==='checks'){
    $('#people-grid img').dataset.ready='no';
    $('#check-name').onchange();
   }
   note.scrollIntoView({block:'nearest'});
  }else if(err.status===409&&action&&peopleState){
   return await refreshAfterConflict(peopleState,session,version);
  }else if(err.status===409){
   note.textContent='This group changed. Refresh groups before confirming.';
   $('#people-actions').hidden=$('#check-choices').hidden=true;$('#round-advance').hidden=true;
  }else note.textContent=err.message;
  if(peopleWork.hidden)$('#admin-status').textContent=note.textContent;
 }finally{
  if(session===peopleSession){peopleBusy=false;peopleWork.inert=false;peopleWork.removeAttribute('aria-busy')}
 }
}
peoplePicture.onclose=()=>peoplePicture.querySelector('img').removeAttribute('src');
$('#people-name').onchange=updatePeopleSelection;
$('#guided-person').onchange=ev=>loadPeople(ev.target.value?'focus':'guided',ev.target.value);
$('#people-filter').onchange=ev=>loadPeople(peopleState.view,ev.target.value);
peopleWork.onclick=ev=>{
 const btn=ev.target.closest('button');
 if(!btn||peopleBusy||!peopleState)return;
 const {view,person,offset}=peopleState;
 if(btn.id==='people-all'){
  for(const input of document.querySelectorAll('#people-grid input'))input.checked=true;
  updatePeopleSelection();
  return;
 }
 if(btn.dataset.petFilter)return loadPeople('people',btn.dataset.petFilter);
 if(btn.id==='pet-browse')return loadPeople('people','@unknown');
 if(['people','discover'].includes(view)&&btn.id==='relative-prev')return browseRelatives(relativePage(peopleState).number-1);
 if(['people','discover'].includes(view)&&btn.id==='relative-next')return browseRelatives(relativePage(peopleState).number+1);
 if(btn.dataset.recurring!==undefined)return loadPeople(view,person,Number(btn.dataset.recurring),'',0,'open');
 if(btn.dataset.check&&view==='checks')return loadPeople(view,'',0,({yes:'confirm',no:'reject',unsure:'later',correct:'correct'})[btn.dataset.check]);
 if(btn.dataset.queue)loadPeople(btn.dataset.queue);
 if(btn.dataset.peopleAction)loadPeople(view,person,offset,btn.dataset.peopleAction);
 if(btn.id==='people-next')loadPeople(view,person,offset+1);
 if(btn.id==='people-prev')loadPeople(view,person,offset-1);
 if(btn.id==='people-refresh')loadPeople(view,person,offset);
 if(btn.id==='round-find')loadPeople('people','@unknown');
 if(btn.id==='round-verify'&&peopleState.canVerify){
  const before=peopleState;
  loadAutoName().then(()=>{
   if(before===peopleState)$('#training-autoname').scrollIntoView({block:'start'});
  });
 }
};

let petPanel=null,petOffset=0,petBusy=false;
const petSelection=new Set();
function petName(k){
 const n=petPanel.pets.find(m=>m.id===k)?.name;
 return n?.[Locale.lang]||n?.en||n?.uk||Object.values(n||{})[0]||'';
}
function updatePetCount(){
 const count=petSelection.size;
 $('#pet-scan-refresh').disabled=petBusy||count>0;
 $('#pet-count').textContent='Selected photos · '+count;
 $('#pet-save').disabled=petBusy||!count||count>200||!($('#pet-choice').value||$('#pet-new').value.trim());
 $('#pet-form').hidden=!count;
 $('#pet-skip').hidden=!count||![...petSelection].every(k=>petPanel?.photos[k]?.suggested);
 $('#pet-skip').disabled=petBusy||count>200;
 $('#pet-not-ours').disabled=petBusy||!count||count>200;
}
function renderPetPage(){
 const {photos,groups}=petPanel;
 const tile=k=>{
  const p=photos[k];
  return `<label class="pet-tile"><input type="checkbox" data-pet-photo="${esc(k)}" ${petSelection.has(k)?'checked':''}><img loading="lazy" src="${esc(p.thumb)}" data-full="${esc(p.full||p.thumb)}" alt="Pet photo"><button type="button" class="pet-zoom" data-open-full aria-label="Open full size">⤢</button><small class="pet-meta">${esc(p.waiting&&!p.date?'Waiting for review':photoMeta(p.date,p.place,p.datePrecision))}</small></label>`;
 };
 $('#pet-queue').innerHTML=groups.slice(petOffset,petOffset+8).map((g,i)=>
  `<article><div class="pet-line"><strong>Photos in group · ${g.ids.length}</strong>
  ${g.hint?`<span>Possible match · ${esc(petName(g.hint))}</span>`:''}
  <button type="button" class="text-button" data-pet-group="${petOffset+i}">Toggle group</button></div>
  <div class="pet-tiles">${g.ids.map(tile).join('')}</div></article>`).join('')||
  '<p>No unnamed pets to review. The local reader can suggest pets on new imports.</p>';
 $('#pet-range').textContent=groups.length?(petOffset+1)+'–'+Math.min(petOffset+8,groups.length)+' / '+groups.length:'';
 $('#pet-prev').disabled=!petOffset;
 $('#pet-next').disabled=petOffset+8>=groups.length;
 $('#pet-pages').hidden=groups.length<=8;
 updatePetCount();
}
let petScanTimer,petScanSequence=0;
function resetPetScan(){
 clearTimeout(petScanTimer);
 petScanSequence++;
 $('#pet-scan').hidden=true;
 $('#pet-results').hidden=false;
 $('#pet-scan-status').textContent='';
}
async function petScan(body){
 clearTimeout(petScanTimer);
 const seq=++petScanSequence,epoch=navigation;
 const live=()=>seq===petScanSequence&&epoch===navigation&&activeTool==='pets';
 const start=$('#pet-scan-start'),stop=$('#pet-scan-stop'),note=$('#pet-scan-status');
 start.disabled=stop.disabled=true;
 try{
  const result=await api('/api/admin/pets/scan',body);
  if(!live())return;
  const {state,checked,total,saved,candidates,errors,available}=result;
  const running=state==='running'||state==='stopping';
  const labels={running:'Looking for pets…',stopping:'Stopping…',stopped:'Stopped',failed:'Check interrupted. Try again.',done:'Check complete',updateReader:'Update the local readers first.'};
  $('#pet-scan').hidden=false;
  // A new comparison can invalidate the whole group's revision. Never let a user
  // select photos from an old result while new groups are being built.
  const results=$('#pet-results');
  results.hidden=running||Boolean(results.hidden&&saved);
  start.hidden=running||results.hidden;
  start.disabled=!available||state==='updateReader';
  stop.hidden=!running;
  stop.disabled=state!=='running';
  $('#pet-scan-refresh').hidden=running||!saved;
  const counts=state==='idle'?'':' · '+checked+' / '+total+' · Possible pets '+candidates+(errors?' · Errors '+errors:'');
  note.textContent=(!available?'Set up the local readers to check earlier photos.':labels[state]||'')+counts;
  if(state==='done'&&!total)note.textContent='No earlier photos need checking.';
  if(running)note.textContent+=' · Stop or wait until the check finishes to review groups.';
  if(running)petScanTimer=setTimeout(()=>{if(live())petScan()},2500);
 }catch(e){
  if(!live())return;
  if(e.status===404){resetPetScan();return}
  $('#pet-scan').hidden=false;
  note.textContent=e.message;
  petScanTimer=setTimeout(()=>{if(live())petScan()},8000);
 }
}
$('#pet-scan-start').onclick=async()=>{
 if(petSelection.size||petBusy){toast('Save or clear the selected photos first.');return}
 if(await askAdmin('pets','Check earlier photos','Start check','Check visible uploads missing pet comparisons on this computer? This can take a while. It does not change names or visibility.')){
  $('#pet-results').hidden=true;
  await petScan({action:'start',confirmed:true});
 }
};
$('#pet-scan-stop').onclick=()=>petScan({action:'stop'});
$('#pet-scan-refresh').onclick=async()=>{
 if(petBusy||petSelection.size)return;
 try{
  await loadPets();
  if(activeTool!=='pets')return;
  $('#pet-results').hidden=false;
  $('#pet-scan-start').hidden=false;
  $('#pet-scan-refresh').hidden=true;
  $('#pet-queue').focus();
 }catch(e){toast(e.message)}
};
function petReviewTile(p,action){
 const label=esc(resultPhotoLabel(p));
 return `<article><button type="button" class="result-photo" data-open-full aria-label="${label}"><img loading="lazy" src="${esc(p.thumb)}" data-full="${esc(p.full||p.thumb)}" alt="${label}"></button><small>${label}</small>${action}</article>`;
}
async function loadPets(){
 const version=navigation;
 const panel=await api('/api/admin/pets',undefined,tabSignal());
 if(version!==navigation||activeTool!=='pets')return;
 petPanel=panel;petSelection.clear();petOffset=0;
 $('#pet-choice').innerHTML='<option value="">Choose a pet</option>'+panel.pets.map(m=>`<option value="${esc(m.id)}">${esc(petName(m.id))}</option>`).join('');
 $('#pet-new').value='';
 $('#pet-examples').innerHTML=panel.imports.map(r=>`<li>Import ${r.number} ${esc(r.date)} · Named examples ${r.learned} · Unnamed ${r.unnamed} · Pending ${r.waiting}</li>`).join('')||'<li>No pet examples yet.</li>';
 $('#pet-assigned').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.manual).map(([k,p])=>
  petReviewTile(p,`<strong>${esc(petName(p.manual))}</strong><button type="button" class="text-button" data-pet-remove="${esc(k)}">Remove label</button>`)).join('');
 for(const [member,count] of Object.entries(panel.unavailable||{})){
  $('#pet-assigned').insertAdjacentHTML('beforeend',`<div><strong>${esc(petName(member))}</strong><span>Unavailable photos · ${count}</span><button type="button" class="text-button" data-pet-clear="${esc(member)}">Remove unavailable labels</button></div>`);
 }
 $('#pet-edits').hidden=!$('#pet-assigned').childElementCount;
 $('#pet-skipped').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.skipped).map(([k,p])=>
  petReviewTile(p,`<button type="button" class="text-button" data-pet-restore="${esc(k)}">Review again</button>`)).join('');
 $('#pet-skipped-list').hidden=!$('#pet-skipped').childElementCount;
 $('#pet-strangers').innerHTML=Object.entries(panel.photos).filter(([,p])=>p.notOurs).map(([k,p])=>
  petReviewTile(p,`<button type="button" class="text-button" data-pet-ours="${esc(k)}">Our pet after all</button>`)).join('');
 $('#pet-strangers-list').hidden=!$('#pet-strangers').childElementCount;
 renderPetPage();
}
async function savePets(removed,correction=''){
 if(!petPanel||petBusy)return;
 const payload=correction==='clearUnavailable'?{action:correction,member:removed}:correction?{action:correction,photos:removed?[removed]:[...petSelection]}:removed?{action:'remove',photos:[removed]}:{action:'name',photos:[...petSelection],member:$('#pet-choice').value,name:$('#pet-new').value};
 petBusy=true;updatePetCount();
 try{
  await api('/api/admin/pets',{...payload,revision:petPanel.revision});
  toast(correction==='notOurs'?'Marked as not our pet':correction==='ours'?'Back in the list to name':correction?'Pet suggestions updated':removed?'Pet label removed':'Pet labels saved');
  await loadPets();
  if(recognition?.kind==='pets')refreshRecognition(recognition);
 }catch(e){toast(e.message);if(e.status===409)await loadPets()}
 finally{petBusy=false;updatePetCount()}
}
$('#admin-pets').addEventListener('change',e=>{
 const k=e.target.dataset.petPhoto;
 if(k){if(e.target.checked)petSelection.add(k);else petSelection.delete(k)}
 if(e.target.id==='pet-choice'&&e.target.value)$('#pet-new').value='';
 updatePetCount();
});
$('#pet-new').oninput=()=>{if($('#pet-new').value.trim())$('#pet-choice').value='';updatePetCount()};
$('#pet-form').onsubmit=e=>{e.preventDefault();savePets()};
$('#admin-pets').addEventListener('click',async e=>{
 const b=e.target.closest('button');
 if(!b||!petPanel||petBusy)return;
 if(b.dataset.petClear){
  const member=b.dataset.petClear,panel=petPanel;
  const proceed=await askAdmin('pets',petName(member)+' · '+photoWord(panel.unavailable[member]),'Remove unavailable labels','Remove this pet’s labels from all hidden, removed or set-aside photos? Restoring a photo will not restore its label.',{danger:true});
  if(proceed&&panel===petPanel)savePets(member,'clearUnavailable');
  return;
 }
 if(b.dataset.petRemove)return savePets(b.dataset.petRemove);
 if(b.dataset.petRestore)return savePets(b.dataset.petRestore,'restore');
 if(b.id==='pet-skip')return savePets(null,'skip');
 if(b.id==='pet-not-ours')return savePets(null,'notOurs');
 if(b.dataset.petOurs)return savePets(b.dataset.petOurs,'ours');
 if(b.hasAttribute('data-pet-group')){
  const ids=petPanel.groups[Number(b.dataset.petGroup)].ids;
  const all=ids.every(k=>petSelection.has(k));
  for(const k of ids)if(all)petSelection.delete(k);else petSelection.add(k);
  return renderPetPage();
 }
 if(b.id==='pet-clear'){petSelection.clear();return renderPetPage()}
 if(b.id==='pet-prev'||b.id==='pet-next'){
  petOffset+=b.id==='pet-next'?8:-8;renderPetPage();
  $('#pet-queue').focus();
 }
});

