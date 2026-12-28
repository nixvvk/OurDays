'use strict';
// One active admin page. Every async response belongs to a tab, a member
// and a page. An old response must never repaint a newer selection.
let recognition=null;
const pauseWarning='Якщо виправити автоматичну позначку, усі автоматичні позначки цієї людини можуть зникнути до нового тесту точності. Інші фото залишаться в альбомі.';
const resultPath='/api/admin/recognition/results';
const resultLabels={confirmed:'Підтвердили ви',found:'Знайшов альбом',waiting:'На перегляді',tagged:'Позначки медіатеки'};
function resetRecognition(){
 globalThis.VideoPeople?.clear();
 const r=recognition;
 if(!r)return;
 recognition=null;
 r.shell.onclick=null;
 r.report.inert=false;
 clearTimeout(r.timer);
 r.shell.hidden=true;
 r.teach.hidden=false;
 r.matches.replaceChildren();
 r.answer.replaceChildren();
 r.summary.replaceChildren();
}
function startRecognition(kind,results){
 resetRecognition();
 const shell=$('#'+kind+'-recognition');
 const r=recognition={kind,shell,teach:$('#'+kind+'-teach'),report:$('#'+kind+'-report'),
  summary:$('#'+kind+'-scan-summary'),answer:$('#'+kind+'-answer'),matches:$('#'+kind+'-matches'),
  reportVersion:0,pageVersion:0,busy:false};
 shell.hidden=false;
 shell.onclick=e=>{
  const b=e.target.closest('button');
  if(!b||r!==recognition||r.busy||b.disabled)return;
  recognitionClick(r,b.dataset);
 };
 selectRecognitionTab(r,results);
}
function selectRecognitionTab(r,results){
 closeViewer();
 if(r.kind==='people')resetFacesTraining();
 if(r.kind==='people')globalThis.VideoPeople?.open(results);
 r.pageVersion++;
 r.results=results;r.detail=null;r.auditMember='';
 r.teach.hidden=results;r.report.hidden=!results;
 for(const b of r.shell.querySelectorAll('[data-rec-tab]')){
  b.setAttribute('aria-pressed',String((b.dataset.recTab==='results')===results));
 }
 if(results){
  if(r.kind==='people')stopPeopleTimer();
  r.matches.textContent='Відкриваємо…';
 }else if(r.reload){
  r.reload=false;
  if(r.kind==='people')loadPeople(peopleState.view,peopleState.person,peopleState.offset);
  else loadPets().catch(err=>{if(r===recognition&&!isAbortError(err))toast(err.message)});
 }else if(r.kind==='people'&&peopleState?.refreshing)waitForPeople(peopleState,0);
 refreshRecognition(r);
}
function resultName(m){
 const own=Locale.member(m.id);
 if(typeof m.name==='string')return own===m.id?m.name:own;
 return m.name?.[Locale.lang]||m.name?.en||m.name?.uk||Locale.member(m.id);
}
function scanSummary(scan){
 if(!scan)return '';
 if(scan.state==='queued')return 'У черзі на перевірку фото';
 if(scan.state==='running'){
  const total=Number(scan.total),done=Math.max(0,Number(scan.done)||0);
  return 'Перевіряємо фото…'+(total>0?` <span>${Math.min(done,total)} / ${total}</span> <progress max="${total}" value="${Math.min(done,total)}" aria-label="Перевіряємо фото"></progress>`:'');
 }
 if(scan.state==='paused')return 'Перевірку призупинено';
 if(scan.state==='failed')return 'Не вдалося перевірити фото';
 if(scan.state==='done'&&scan.job!=null&&scan.job!==''&&scan.finished){
  if(scan.finished===true)return 'Перевірку завершено';
  const time=new Date(scan.finished);
  return 'Остання перевірка'+(Number.isFinite(time.getTime())?' · '+esc(time.toLocaleString(Locale.locale)):'');
 }
 return '';
}
function memberStatus(m,scan){
 const audit=m.audit?.state;
 if(m.audit?.paused==='correction')return 'Після виправлення автоматичне додавання імен призупинено. Повторіть тест точності.';
 if(!m.audit?.enabled&&m.audit?.library==='paused')return 'Автоматичне додавання імен призупинено';
 if(!m.audit?.enabled&&m.audit?.library==='off')return 'Автоматичне додавання імен вимкнено';
 if(audit==='failed')return 'Тест точності не пройдено';
 if(audit==='paused'||m.paused)return 'Автоматичне додавання імен призупинено';
 if(audit==='running'||(['none','insufficient'].includes(audit)&&m.audit.remaining<m.audit.required))return '';
 if(audit==='needed'||m.waiting>0)return 'Перевірте ці пропозиції';
 if(audit==='passed'&&m.audit.enabled===false)return 'Автоматичне додавання імен вимкнено';
 if(m.needed>0)return 'Потрібно ще прикладів'+' · '+Number(m.needed);
 if(m.checked===true&&scan?.state==='done'&&scan.finished&&scan.job!=null&&scan.job!=='')return 'Усі фото перевірено';
 return '';
}
function accuracyStep(m){
 const a=m.audit||{};
 const checked=Number(a.checked)||0,required=Number(a.required)||0;
 const target=Math.max(required,Number(a.planned)||0);
 const left=Math.max(0,target-checked);
 const progress=target&&a.state==='running'?
  `<small class="accuracy-meter">${'Тест точності'} · ${checked} / ${target}<progress max="${target}" value="${checked}" aria-label="Тест точності"></progress>${'Залишилося перевірити'} ${left}</small>`:'';
 // The last sample size can be larger than the pool needed for a new check.
 const minimum=Number(a.minimum)||100;
 const missing=['none','insufficient'].includes(a.state)&&a.remaining!=null?
  Math.max(0,(a.state==='none'?required:minimum)-Number(a.remaining)):0;
 const fresh=['paused','failed'].includes(a.state)&&Number.isInteger(a.remaining)&&a.remaining<minimum?
  `<small>${'Незалежні збіги для нової перевірки ·'} ${a.remaining} / ${minimum}</small>`:'';
 const learned=['passed','paused','off'].includes(a.library);   // the album knows this person from the photo library
 if(missing&&!learned&&!a.learning)return progress+`<small>${'Потрібно ще прикладів'} · ${missing}</small>`;
 const action=m.waiting||m.paused||['needed','paused','running','failed','passed','insufficient'].includes(a.state)||
  (a.state==='none'&&required>0&&a.remaining>=required)||learned||a.learning;
 const title=a.state==='running'?'Продовжити перевірку':'Перевірити точність і автоназивання';
 return progress+fresh+(action?`<button type="button" class="text-button" data-accuracy="${esc(m.id)}">${title}</button>`:'');
}
function resultCards(data,kind,pending){
 const people=kind==='people';
 const headings=people?{family:'Родина',relatives:'Родичі',friends:'Друзі'}:{pets:'Тварини'};
 const cards=Object.entries(headings).map(([group,title])=>{
  const members=data.members.filter(m=>(people&&Object.hasOwn(headings,m.group)?m.group:people?'family':'pets')===group);
  if(!members.length)return '';
  return members.map(m=>{
   const id=esc(m.id),name=esc(resultName(m)),status=memberStatus(m,data.scan);
   const views=Object.keys(resultLabels);
   const first=views.find(view=>m[view]>0);
   const count=views.filter(view=>m[view]>0||['confirmed','found'].includes(view)).map(view=>{
    const row=`${resultLabels[view]} <b>${Number(m[view])||0}</b>`;
    return m[view]>0?`<button type="button" data-member-results="${id}" data-result-view="${view}">${row}</button>`:`<span>${row}</span>`;
   }).join('');
   const label=first?`<button type="button" class="result-name" data-member-results="${id}" data-result-view="${first}">${name}</button>`:`<strong>${name}</strong>`;
   const audit=people?accuracyStep(m):'';
   const scan=!m.checked&&data.scan?.state==='running'?`<div class="scan-summary">${scanSummary(data.scan)}</div>`:'';
   return `<article class="result-person"><div class="result-heading">${label}${people?`<small>${title}</small>`:''}</div><div class="result-counts">${count}</div>${status?`<small>${esc(status)}</small>`:''}${scan}${audit}</article>`;
  }).join('');
 }).join('');
 const folds=people?{notFamily:'Не з родини',later:'На потім'}:{notOurs:'Не наші тварини',later:'На потім'};
 const links=Object.entries(folds).map(([id,title])=>{
  const fold=data.folds?.[id];
  const count=Number(fold?.groups??fold?.photos)||0;
  if(!count)return '';
  const extra=fold.groups&&fold.photos?' · '+photoWord(fold.photos):fold.faces?' · '+'Обличчя'+' '+Number(fold.faces):'';
  return `<button type="button" class="text-button" data-fold="${id}">${title} · ${count}${esc(extra)} ›</button>`;
 }).join('');
 return (cards?`<div class="recognition-grid">${cards}</div>`:'<p class="muted">Імен поки немає. Почніть із короткого раунду.</p>')+
  `<div class="result-links"><button type="button" class="text-button" data-fold="open">${people?'Усі групи':'Переглянути групи тварин'}${Number.isInteger(pending)&&pending>0?' · '+pending:''} ›</button>${links}</div>`;
}
function resultFailure(r,err){
 r.matches.innerHTML=`<p role="alert">${esc(err.message)}</p><button type="button" class="text-button" data-report-refresh>Спробувати ще раз</button>`;
}
async function refreshRecognition(r){
 clearTimeout(r.timer);
 const version=++r.reportVersion;
 try{
  const data=await api(resultPath+'?kind='+r.kind,undefined,tabSignal());
  if(recognition!==r||version!==r.reportVersion)return;
  if(!Array.isArray(data.members))throw Error('Результати недоступні');
  r.data=data;
  const retry=['failed','paused'].includes(data.scan?.state)?' <button type="button" class="text-button" data-scan-refresh>Оновити</button>':'';
  r.summary.innerHTML=scanSummary(data.scan)+retry;
  if(r.results&&!r.detail){
   const focused=document.activeElement;
   const member=focused?.dataset?.memberResults;
   const pending=r.kind==='people'?peopleState?.counts?.people:petPanel?.groups?.length;
   r.matches.innerHTML=resultCards(data,r.kind,data.folds?.open?.groups??pending);
   if(member)Array.from(r.matches.querySelectorAll('[data-member-results]')).find(b=>b.dataset.memberResults===member&&b.dataset.resultView===focused.dataset.resultView&&b.className===focused.className)?.focus({preventScroll:true});
  }
  if(['queued','running'].includes(data.scan?.state)){
   r.timer=setTimeout(()=>{if(r===recognition)refreshRecognition(r)},3500);
  }
 }catch(err){
  if(recognition!==r||version!==r.reportVersion||isAbortError(err))return;
  r.summary.textContent='Результати недоступні';
  if(r.results&&!r.detail)resultFailure(r,err);
 }
}
function resultPhotoLabel(p){
 return fmtPhotoDate(p)+' · '+(p.place?Locale.content(p.place):'Місце невідоме');
}
function canCorrectResult(p,view){
 return !!p&&!p.hidden&&view!=='tagged'&&p.canRemove!==false&&(p.face!=null||p.canRemove===true);
}
function resultAction(p,i,view,name){
 if(canCorrectResult(p,view))return `<button type="button" class="text-button" data-not-result="${i}">${'Це не '}${name}</button>`;
 if(p.fixIn==='pets')return `<button type="button" class="text-button" data-edit-pet="${i}">${'Виправити ім’я тварини'}</button>`;
 if(p.fixIn==='names')return `<small>${'Перевірте це ім’я в програмі імпорту в розділі «Перевірити зміни» → «Історія».'}</small>`;
 if(p.fixIn==='library'||view==='tagged')return `<small>${'Виправте цю позначку у вихідній фототеці.'}</small>`;
 return '';
}
function resultPage(m,view,offset,page){
 const name=esc(resultName(m));
 const tabs=Object.entries(resultLabels).map(([key,title])=>
  `<button type="button" data-member-results="${esc(m.id)}" data-result-view="${key}" aria-pressed="${key===view}">${title} <b>${Number(key===view?page.total:m[key])||0}</b></button>`).join('');
 const cards=page.photos.map((p,i)=>{
  if(p.hidden)return '';
  const label=esc(resultPhotoLabel(p));
  const image=`<button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(p.crop||p.thumb)}" data-full="${esc(p.full)}" loading="lazy" alt="${label}"></button>`;
  const correct=resultAction(p,i,view,name);
  if(p.media==='video')return `<article>${videoResult(p,label)}${correct}</article>`;
  return `<article>${image}<small>${label}</small>${correct}</article>`;
 }).join('');
 const end=offset+page.photos.length;
 const pager=page.total>24?`<div class="result-links"><button type="button" class="text-button" data-result-page="${offset-24}" ${offset?'':'disabled'}>Попередня сторінка</button><span>${offset+1}–${end} / ${page.total}</span><button type="button" class="text-button" data-result-page="${end}" ${end<page.total?'':'disabled'}>Наступна сторінка</button></div>`:'';
 return `<button type="button" class="text-button" data-report-refresh>‹ Результати</button><h3 tabindex="-1">${name}</h3>
  <div class="people-tabs" role="group" aria-label="${name}">${tabs}</div>
  ${cards?`<div class="result-photos">${cards}</div>`:'<p class="muted">У цьому списку немає фото.</p>'}${pager}`;
}
async function loadResultPage(r,id,view,offset=0){
 const m=r.data?.members.find(m=>m.id===id);
 if(!Object.hasOwn(resultLabels,view))return;
 if(!m){selectRecognitionTab(r,true);return}
 const version=++r.pageVersion;
 if(r.kind==='people')resetFacesTraining();
 const path=resultPath+'/'+encodeURIComponent(id);
 r.detail={id,view,offset,path};
 r.matches.textContent='Відкриваємо…';
 try{
  const page=await api(path+'?'+new URLSearchParams({view,offset,limit:24}),undefined,tabSignal());
  if(r!==recognition||version!==r.pageVersion)return;
  if(!page.photos.length&&offset>0)return loadResultPage(r,id,view,Math.max(0,Math.ceil(page.total/24)-1)*24);
  r.detail.page=page;
  r.matches.innerHTML=resultPage(m,view,offset,page);
  r.matches.querySelector('h3')?.focus();
 }catch(err){
  if(r===recognition&&version===r.pageVersion&&!isAbortError(err))resultFailure(r,err);
 }
}
async function correctResult(r,index,undo=false){
 const d=r.detail;
 const p=d?.page?.photos[index];
 const previous=r.undo;
 if(undo?!previous:!canCorrectResult(p,d?.view))return;
 const {id,path,view,offset}=undo?previous:d;
 const member=r.data.members.find(m=>m.id===id);
 if(!undo&&!member){selectRecognitionTab(r,true);return}
 r.busy=true;
 try{
  closeViewer();
  const mayPause=r.kind==='people'&&(view==='found'||view==='waiting'||member?.audit?.enabled===true);
  if(!undo){
   const text=(mayPause?pauseWarning:p.own?'Буде знято лише це ім’я.':'Буде знято лише цю позначку. Фото залишиться в альбомі.')+(p.own?' '+'Альбом додав це фото сам, тому воно повернеться до розділу «Розібрати імпорт». Якщо хтось відтоді працював із ним, воно залишиться.':'');
   if(!await askAdmin(r.kind,'Зняти ім’я'+' · '+resultName(member)+'?','Зняти ім’я',text,{preview:p.thumb})||recognition!==r)return;
  }
  r.report.inert=true;
  const answer=await api(undo?resultPath+'/undo':path+'/not',undo?{batch:previous.batch}:{view,photo:p.photo,face:p.face??null,revision:d.page.revision});
  if(r!==recognition)return;
  r.reload=true;
  r.undo=undo||answer.batch==null?null:{id,path,view,offset,batch:answer.batch};
  r.answer.textContent=undo?'Рішення скасовано':OwnAdds.after(answer.paused?'Ім’я знято. Автоназивання для цієї людини призупинено.':'Ім’я знято',answer);
  if(!undo)r.answer.insertAdjacentHTML('beforeend',OwnAdds.others(answer,id));
  if(!undo&&answer.batch!=null)r.answer.insertAdjacentHTML('beforeend',' <button type="button" class="text-button" data-undo-name>Скасувати</button>');
  await refreshRecognition(r);
  if(r===recognition)await loadResultPage(r,id,view,offset);
 }catch(err){
  if(r!==recognition||isAbortError(err))return;
  if(err.status===409){
   await refreshRecognition(r);
   if(r===recognition)await loadResultPage(r,id,view,offset);
  }
  if(r===recognition)toast(err.message);
 }finally{if(r===recognition)r.report.inert=false;r.busy=false}
}
async function recognitionClick(r,action){
 if(action.scanRefresh!==undefined){
  await refreshRecognition(r);
 }else if(action.recTab){
  selectRecognitionTab(r,action.recTab==='results');
 }else if(action.reportRefresh!==undefined){
  selectRecognitionTab(r,true);
 }else if(action.memberResults){
  await loadResultPage(r,action.memberResults,action.resultView);
 }else if(action.resultPage!==undefined){
  await loadResultPage(r,r.detail.id,r.detail.view,Number(action.resultPage));
 }else if(action.editPet!==undefined&&r.kind==='pets'){
  const detail=r.detail,p=detail?.page?.photos[Number(action.editPet)];
  if(!p||p.hidden||p.fixIn!=='pets')return;
  if(r.reload||petPanel?.photos?.[p.photo]?.manual!==detail.id){
   try{await loadPets()}catch(err){if(!isAbortError(err)&&r===recognition)toast(err.message);return}
   if(r!==recognition||r.detail!==detail)return;
   r.reload=false;
  }
  const button=Array.from($('#pet-assigned').querySelectorAll('[data-pet-remove]')).find(b=>b.dataset.petRemove===p.photo);
  if(!button||petPanel?.photos?.[p.photo]?.manual!==detail.id){
   toast('Цю позначку змінено. Відкрийте «Результати» ще раз.');
   selectRecognitionTab(r,true);
   return;
  }
  selectRecognitionTab(r,false);
  $('#pet-edits').open=true;
  focusTrainingPanel(button.closest('article'));
 }else if(action.notResult!==undefined||action.undoName!==undefined){
  await correctResult(r,Number(action.notResult),action.undoName!==undefined);
 }else if(action.accuracy){
  resetFacesTraining();
  const page=++r.pageVersion;
  r.auditMember=action.accuracy;
  await loadAutoName(action.accuracy);
  if(r!==recognition||!r.results||page!==r.pageVersion)return;
  const person=autoNameState?.people?.find(p=>p.member===action.accuracy);
  if(person?.audit?.state==='running')await loadAutoNameCheck(action.accuracy);
  if(r!==recognition||!r.results||page!==r.pageVersion)return;
  const panel=$('#autoname-check').hidden?$('#training-autoname'):$('#autoname-check');
  if(panel.hidden&&!$('#training-error').textContent)$('#training-error').textContent='Результати недоступні';
  focusTrainingPanel($('#training-error').textContent?$('#training-error'):panel);
 }else if(action.fold){
  if(r.kind==='people'&&action.fold!=='open'){
   r.pageVersion++;
   resetFacesTraining();
   await loadOtherFaces(action.fold==='later'?'later':'not_relative');
   if(r===recognition&&r.results)focusTrainingPanel($('#training-error').textContent?$('#training-error'):$('#training-other-faces'));
   return;
  }
  if(r.kind==='people'){
   r.reload=false;
   selectRecognitionTab(r,false);
   await loadPeople('people');
   return;
  }
  if(r.reload){
   try{await loadPets()}catch(err){if(!isAbortError(err)&&r===recognition)toast(err.message);return}
   if(r!==recognition||!r.results)return;
   r.reload=false;
  }
  selectRecognitionTab(r,false);
  if(action.fold==='open')$('#pet-queue').focus();
  else{
   const list=$(action.fold==='later'?'#pet-skipped-list':'#pet-strangers-list');
   list.open=true;list.scrollIntoView({block:'start'});
   list.querySelector('summary').focus({preventScroll:true});
  }
 }
}

