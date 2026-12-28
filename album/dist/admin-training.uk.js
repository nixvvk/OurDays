'use strict';
const TRAINING_MODULES=['faces','documents','nudity','series','covers'];
const TRAINING_LABELS={
 documents:'Документи й знімки екрана',
 nudity:'Приватний вміст',
 series:'Схожі фото',
 faces:'Люди',
 covers:'Обкладинки подій'
};
const TRAINING_CHOICE_LABELS={
 document:'Документ',
 screenshot:'Знімок екрана',
 ordinary:'Це звичайне фото',
 return:'Повернути до сімейного альбому',
 hide:'Сховати',
 keep:'Залишити',
 collapse:'Згорнути в одне',
 compact:'Згорнути в одне',
 keep_all:'Залишити всі',
 all:'Залишити всі',
 different:'Різні миті',
 confirm:'Підтвердити',
 yes:'Підтвердити',
 other:'Це інша людина',
 not_family:'Не з родини',
 outside:'Не з родини',
 keep_current:'Залишити поточну',
 current:'Залишити поточну',
 first:'Вибрати обкладинку 1',
 second:'Вибрати обкладинку 2',
 third:'Вибрати обкладинку 3',
 unsure:'Не знаю'
};
let trainingState=null,trainingRound=null,trainingBusy=false,pendingTrainingModule='',trainingHidden=null,trainingHiddenFilter='all',trainingSeriesCover='',otherFacesState=null,otherFacesTab='open',autoNameState=null,autoNameCheckState=null;
const autoNameCheckAnswers=new Map();
const trainingLastQuestions=new Map();
const trainingHiddenPicked=new Set();
let trainingHiddenLoad=0,trainingHiddenReturning=false;
let otherFacesLoad=0,autoNameLoad=0,autoNameCheckLoad=0;
const trainingRetryKeys=new Map();
let trainingRetrySeq=0;
function trainingRetryFor(slot){
 if(!trainingRetryKeys.has(slot))trainingRetryKeys.set(slot,`tr-${Date.now().toString(36)}-${(++trainingRetrySeq).toString(36)}-${Math.random().toString(36).slice(2,6)}`);
 return trainingRetryKeys.get(slot);
}
function clearTrainingRetry(slot){trainingRetryKeys.delete(slot)}
function isNetworkError(err){return !err||typeof err.status!=='number'}
// A new check needs enough fresh candidates to reach audit.minimum (when set) and no sample already drawn.
function canStartTrainingAudit(audit){
 const min=Number.isInteger(audit?.minimum)&&audit.minimum>0?audit.minimum:1;
 return (audit?.candidates||0)>=min&&!audit?.planned;
}
function trainingAuditLine(audit,module){
 if(!audit||audit.state==='none'){
  if(module==='faces')return 'Підтверджуйте схожі обличчя. Для автоматичних імен є окремий тест точності.';
  if(module==='series')return 'Виберіть, які знімки згрупувати. Стос можна відкрити й побачити всі фото.';
  if(module==='covers')return 'Вибирайте обкладинки подій, щоб поліпшити наступні підказки.';
 }
 const min=Number.isInteger(audit?.minimum)&&audit.minimum>0?audit.minimum:0;
 if(!audit||audit.state==='none'){
  if(min>0&&(audit?.candidates||0)<min)return `Замало фото для перевірки (${audit?.candidates||0} з ${min}). Доти альбом лише підказує й нічого не приховує сам.`;
  return 'Лише підказки: альбом нічого не приховує сам. Перевірте точність, щоб увімкнути автоприховування.';
 }
 const total=audit.planned??audit.candidates??0;
 if(min>0&&audit.state!=='running'&&audit.state!=='paused'&&total<min){
  const errSuffix=(audit.errors||0)>0?`, помилок: ${audit.errors}`:'';
  return `Замало фото для перевірки (${audit.checked||0} з ${min}${errSuffix}). Доти альбом лише підказує й нічого не приховує сам.`;
 }
 // A drawn sample is spent until a learning round changes the rule; with nothing drawn and nothing fresh, only new photos help.
 const exhausted=!['insufficient','paused'].includes(audit.state)||canStartTrainingAudit(audit)?'':(audit.planned||0)>0?' Перед новою перевіркою потрібен ще один навчальний раунд.':min>0&&(audit.candidates||0)<min?` Замало фото для перевірки (${audit.candidates||0} з ${min}).`:' Нових фото для перевірки поки немає.';
 if(audit.state==='running'||audit.state==='insufficient')return `Перевірено ${audit.checked||0} з ${total} — даних ще недостатньо.`+exhausted;
 if(audit.state==='paused')return ((audit.errors||0)>0?`Призупинено після підтвердженої помилки (${audit.errors}). Альбом лише підказує й нічого не приховує сам.`:'Перевірку призупинено. Альбом лише підказує й нічого не приховує сам до нової перевірки.')+exhausted;
 const pct=v=>Number.isFinite(v)?`${(v<=1?v*100:v).toFixed(1)}%`:'—';
 const errPart=(audit.errors||0)===0?'без помилок':`помилок: ${audit.errors}`;
 return `Перевірено ${audit.checked||0} з ${total}, ${errPart} · верхня межа ${pct(audit.bound)} (ціль ${pct(audit.target)}).`+exhausted;
}
// Why auto-hide is still on after the limits changed, or why it went off without a click (filter_audit.why).
const AUTO_HIDE_WHY={
 kept:'Автоприховування працює далі: після перевірки фільтр навчився нового й досі знаходить усі перевірені фото.',
 limits:'Автоприховування вимкнено: межі змінилися, і попередня перевірка на них уже не поширюється.',
 answer:'Автоприховування вимкнено: адміністратор повернув одне з його фото, назвав його безпечним або не був певен.',
 earlier:'Автоприховування вимкнено: відновлено попереднє правило, і воно потребує власної перевірки.',
 reader:'Автоприховування призупинено: зчитувач приватного вмісту недоступний або змінився.',
 backup:'Автоприховування вимкнено після відновлення альбому з резервної копії.'
};
function nuditySensitivityLine(m){
 const s=m&&m.sensitivity;
 if(!s||typeof s!=='object')return '';
 const level=v=>v==='high'?'Висока чутливість':v==='low'?'Низька чутливість':'Середня чутливість';
 const parts=[];
 if(s.female)parts.push(`Жіноча зона: ${level(s.female)}`);
 if(s.male)parts.push(`Чоловіча зона: ${level(s.male)}`);
 if(s.breast)parts.push(`Зона грудей: ${level(s.breast)}`);
 return parts.length?parts.join(' · '):'';
}
// A member's name as this page shows it: the family list read from the service first (it has people added today),
// then the names the page was built with.
function memberDisplayName(id){
 const m=(family&&Array.isArray(family.members)?family.members:[]).find(x=>x&&x.id===id);
 const n=m&&m.name&&typeof m.name==='object'?m.name:{};
 return n[Locale.lang]||n[family?.sourceLanguage]||Object.values(n).find(v=>typeof v==='string'&&v)||Locale.member(id)||id;
}
function facesAgreementBlock(m){
 const rows=m&&Array.isArray(m.agreement)?m.agreement:[];
 if(!rows.length)return '';
 const policyLabel=p=>p==='person'?'Особисте правило':p==='family'?'Сімейне правило':'Початкове правило';
 const items=rows.map(r=>{
  const who=memberDisplayName(r.member||''),pol=policyLabel(r.policy);
  const stats=r.per100==null?'ще немає контрольних перевірок':`перевірено ${r.checked||0}, розбіжностей ${r.wrong||0} (${Number(r.per100).toFixed(1)} на 100)`;
  return `<li>${esc(`${who}: ${stats} · ${pol}`)}</li>`;
 }).join('');
 return `<details class="faces-agreement"><summary class="muted training-audit">Збіг із підписами бібліотеки (не перевірка автоназивання):</summary><ul>${items}</ul></details>`;
}
function trainingChoiceText(code){
 return TRAINING_CHOICE_LABELS[code]||code;
}
const COVER_POSITIONS=['first','second','third'];
// Cover cards come from the service's own choice codes, in its order: first, second and third show photos[0..2],
// current keeps the event's cover. Each card sends exactly its code; unsure is a separate button.
function coverOptions(q){
 const choices=Array.isArray(q?.choices)?q.choices:[],photos=Array.isArray(q?.photos)?q.photos:[];
 const current=q&&q.current!=null&&q.current!==''?String(q.current):'';
 const out=[];
 for(const code of choices){
  if(code==='unsure')continue;
  const k=COVER_POSITIONS.indexOf(code);
  if(k>=0&&photos[k]==null)continue;
  // The event's current cover is offered once, as Keep current cover, even when it is also one of the candidates.
  if(k>=0&&current&&String(photos[k])===current&&choices.includes('current'))continue;
  const photo=k>=0?String(photos[k]):code==='current'?current:'';
  const url=photo?`/api/admin/training/photo/${encodeURIComponent(photo)}/preview`:'';
  const number=out.length+1;
  const label=trainingChoiceText(k>=0?COVER_POSITIONS[number-1]:code);
  out.push({code,photo,url,label,number});
 }
 return out;
}
// One card per cover option, numbered like its key. A private question keeps every photo closed until Show.
// On the Training page the buttons below the cards answer; on Event covers each card has its own button.
function coverCardsHTML(q,page){
 const closed=false,training=page==='training';
 const cards=coverOptions(q).map(o=>{
  const media=!o.url?'':closed
   ?`<button type="button" class="private-reveal" ${training?'data-training-reveal':'data-cover-reveal'}>Показати фото</button><img class="training-photo" hidden data-src="${esc(o.url)}" alt="${esc(o.label)}">`
   :`<a href="${esc(o.url)}" target="_blank" rel="noopener"><img class="training-photo" src="${esc(o.url)}" alt="${esc(o.label)}"></a>`;
  const text=`<span class="hotkey-hint" aria-hidden="true">${o.number}</span>${esc(o.label)}`;
  const foot=training?`<p class="cover-option-label">${text}</p>`
   :`<button type="button" class="training-choice${o.number===1?' primary':''}" data-cover-answer="${esc(o.code)}" data-hotkey="${o.number}"${closed?' disabled':''}>${text}</button>`;
  return `<article class="cover-option${closed&&o.url?' is-closed':''}${o.code==='current'?' is-current':''}">${media}${foot}</article>`;
 }).join('');
 return `<div class="cover-grid">${cards}</div>`;
}
// The order of the choice buttons and keys 1–4: the cards as shown, then Not sure.
function coverChoiceOrder(q){
 const choices=Array.isArray(q?.choices)?q.choices:[];
 return [...coverOptions(q).map(o=>o.code),...(choices.includes('unsure')?['unsure']:[])];
}
function trainingRunReportText(module,run){
 const rep=run&&run.report;
 if(!rep||typeof rep!=='object')return '';
 const parts=[];
 if(module==='covers'&&typeof rep.changed==='number')parts.push(`Змінено обкладинок: ${rep.changed}`);
 if(typeof rep.collapsed==='number')parts.push(`Згорнуто: ${rep.collapsed}`);
 if(typeof rep.hidden==='number')parts.push(`Приховано: ${rep.hidden}`);
 if(typeof rep.named==='number')parts.push(`Названо: ${rep.named}`);
 if(typeof rep.unchanged==='number'&&parts.length)parts.push(`Без змін: ${rep.unchanged}`);
 return parts.join(' · ');
}
function faceRevisionRetryCounts(jobs){
 return Array.isArray(jobs?.faceRevisionRetries)?jobs.faceRevisionRetries.filter(n=>Number.isInteger(n)&&n>0):[];
}
function faceRevisionRetryText(counts){
 return counts.length?`Розпізнавання облич чекало, поки надходили нові фото: ${counts.join(', ')} раз(и). Воно продовжиться саме.`:'';
}
function drawTrainingSummary(data){
 summaryData=data;
 const box=$('#training-summary');
 if(!box)return;
 const jobs=data&&data.jobs;
 const blockedMods=Array.isArray(jobs?.blockedModules)?jobs.blockedModules:[];
 const faceRetries=faceRevisionRetryCounts(jobs);
 const failures=normalizeFailures(jobs?.failures||data?.failures||(((jobs?.failedJobs??jobs?.failed)>0)?processingFailures:null));
 const trainingJobsRetry=$('#training-jobs-retry');
 if(!jobs||(!['ready','waiting','background','failed','blocked'].some(k=>Number.isInteger(jobs[k])&&jobs[k]>0)&&!blockedMods.length&&!faceRetries.length&&!failures.length)){
  box.hidden=true;if(trainingJobsRetry)trainingJobsRetry.hidden=true;
  const oldFail=$('#training-summary-failures');if(oldFail){oldFail.innerHTML='';oldFail.hidden=true}
  return;
 }
 const ready=jobs.ready||0,waiting=jobs.waiting||0,bg=jobs.background||0,failed=jobs.failed||0,blocked=jobs.blocked||0;
 const total=summaryLibrary?.totalPhotos;
 const visible=Number.isInteger(total)?AdminCounts.total(summaryLibrary):'';
 const lead=[visible?`Готово до перегляду: ${visible}.`:activeTool==='overview'?'Дані про кількість фото недоступні':`Опубліковані завантаження · ${ready.toLocaleString(Locale.locale)}`];
 if(waiting)lead.push(`${waiting} чекають вашого рішення.`);
 if(summaryPrivacy>0)lead.push(`Перевірка приватності · ${photoWord(summaryPrivacy)}`);
 if(bg)lead.push(`Решту перевіряємо у фоні (${bg}).`);
 $('#training-summary-lead').textContent=lead.join(' ');
 const parts=[];
 if(waiting)parts.push(`Затримані файли: ${waiting}`);
 const optionalPending=(data.modules||[]).reduce((n,m)=>n+(m.pending||0),0);
 if(optionalPending)parts.push(`Необов’язкові покращення: ${optionalPending}`);
 if(Number.isInteger(jobs.failedJobs)){
  if(jobs.fileErrors)parts.push(`Файлів із помилками за всі імпорти · ${jobs.fileErrors}`);
  if(jobs.failedJobs)parts.push(`Невдалі фонові завдання · ${jobs.failedJobs}`);
 }else if(failed)parts.push(`Технічні збої: ${failed}`);
 if(blocked||blockedMods.length){
  const names=blockedMods.map(id=>TRAINING_LABELS[id]||id).join(', ');
  parts.push(names?`Заблоковані етапи (${blocked||blockedMods.length}): ${names}`:`Заблоковані етапи: ${blocked}`);
 }
 if(faceRetries.length)parts.push(faceRevisionRetryText(faceRetries));
 $('#training-summary-detail').textContent=parts.join(' · ');
 let failList=$('#training-summary-failures');
 const detailEl=$('#training-summary-detail');
 if(!failList&&failures.length&&typeof document.createElement==='function'&&(detailEl?.after||box.append)){
  const created=document.createElement('ul');
  if(created){
   created.id='training-summary-failures';
   created.className='processing-failures';
   if(detailEl?.after)detailEl.after(created);
   else box.append(created);
   failList=created;
  }
 }
 if(failList){
  const fHtml=renderFailureItems(failures);
  failList.innerHTML=fHtml;
  failList.hidden=!fHtml;
 }
 const btn=$('#training-summary-review');
 if(btn){
  btn.hidden=!waiting&&!optionalPending;
  btn.textContent=waiting?`Відкрити «Розібрати імпорт» (${waiting})`:`Відкрити навчання (${optionalPending})`;
  btn.onclick=()=>{
   if(waiting>0){
    if(location.hash==='#admin-held')openTool(true);
    else location.hash='#admin-held';
    return;
   }
   const target=(data.modules||[]).find(m=>(m.pending||0)>0);
   pendingTrainingModule=target?target.module:'';
   if(location.hash==='#admin-training')loadTraining();
   else location.hash='#admin-training';
  };
 }
 const retryBtn=$('#training-summary-retry');
 const canRetry=(jobs.failedJobs??failed)>0&&jobs.revision!==undefined&&jobs.revision!==null;
 if(retryBtn){retryBtn.hidden=!canRetry;retryBtn.onclick=()=>retryProcessingJobs(jobs.revision)}
 if(trainingJobsRetry){trainingJobsRetry.hidden=!canRetry;trainingJobsRetry.onclick=()=>retryProcessingJobs(jobs.revision)}
 box.hidden=false;
}
async function retryProcessingJobs(revision){
 if(trainingBusy||revision===undefined||revision===null)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`proc-retry:${revision}`;
 const retry=trainingRetryFor(slot);
 try{
  const res=await api('/api/admin/processing/retry',{revision,retry});
  clearTrainingRetry(slot);
  const n=Number(res&&res.retried)||0;
  toast(n>0?`Невдалі завдання знову в черзі: ${n}`:'Не залишилось невдалих завдань для повтору.');
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   toast('Альбом змінився. Показуємо актуальний стан обробки.');
   await loadTraining();
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
function trainingReaderNote(id,m){
 const rs=typeof m.readerState==='string'&&READY_STATES.has(m.readerState)?m.readerState:'';
 if(rs){
  const copy={
   documents:{
    done:'Зчитувач документів: активний.',
    off:'Зчитувач документів не встановлено. Встановіть Tesseract з англійською мовою й перезапустіть альбом.',
    needs:'Зчитувач документів недоступний. Перевірте, що Tesseract з англійською мовою працює на цьому комп’ютері, і перезапустіть альбом.',
    unknown:'Зчитувач документів ще не перевірено. Перевіряйте завантаження на документи самостійно, доки не перевірите роботу.'
   },
   nudity:{
    done:'Зчитувач приватного вмісту: активний.',
    off:'Зчитувач приватного вмісту не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',
    needs:'Зчитувач приватного вмісту недоступний. Запустіть setup_readers.py, щоб його відновити, і перезапустіть альбом.',
    unknown:'Зчитувач приватного вмісту ще не перевірено. Запустіть setup_readers.py або перевіряйте завантаження самостійно, доки не перевірите роботу.'
   },
   faces:{
    done:'Зчитувач облич: активний.',
    off:'Зчитувач облич не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',
    needs:'Зчитувач облич недоступний. Запустіть setup_readers.py, щоб його відновити, і перезапустіть альбом.',
    unknown:'Зчитувач облич ще не перевірено. Перевірте налаштування зчитувача облич і перезапустіть альбом.'
   }
  }[id];
  if(!copy)return '';
  const cls=rs==='off'||rs==='needs'?'training-ocr-note':'muted training-audit';
  return `<p class="${cls}">${esc(copy[rs])}</p>`;
 }
 if(id==='documents'&&m.ocr===false)return '<p class="training-ocr-note">Розпізнавання тексту не встановлено — документи розпізнаються гірше.</p>';
 if(id==='nudity'&&m.enabled===false)return '<p class="training-ocr-note">Перевірка приватних фото вимкнена на цьому комп’ютері.</p>';
 if(id==='faces'&&m.readerConfigured===false)return '<p class="training-ocr-note">Зчитувач облич не налаштовано.</p>';
 return '';
}
function trainingStartingNote(m){
 if(m.startingParameters!==true)return '';
 return (m.answers>0||m.rounds>0)
  ?'<p class="muted training-audit">Вбудовані стартові параметри донавчаються за відповідями вашої родини.</p>'
  :'<p class="muted training-audit">Починає з вбудованих стартових параметрів. Ваші відповіді доналаштують його для вашої родини.</p>';
}
function questionsWaiting(n){
 const category=new Intl.PluralRules(Locale.locale).select(n);
 const words=category==='one'?'запитання чекає':category==='few'?'запитання чекають':'запитань чекають';
 return n.toLocaleString(Locale.locale)+' '+words;
}
function drawTrainingCards(){
 const container=$('#training-cards');
 if(!container)return;
 if(!trainingState||!Array.isArray(trainingState.modules)){container.replaceChildren();return}
 const lead=$('#training-lead');
 const seenNotes=new Set();
 const isFilterAutoActive=m=>m.audit?.state==='passed'&&m.enabled!==false&&(typeof m.audit?.enabled!=='boolean'||m.audit.enabled===true);
 const anyPassed=trainingState.modules.some(isFilterAutoActive);
 if(lead)lead.textContent=anyPassed?'Короткі раунди до 10 запитань навчають альбом правил вашої родини. Кожен автоматичний прогін можна скасувати.':'Короткі раунди до 10 запитань навчають альбом правил вашої родини.';
 const byId=new Map(trainingState.modules.map(m=>[m.module,m]));
 const faceRetries=faceRevisionRetryCounts(trainingState.jobs);
 const failures=normalizeFailures(trainingState.jobs?.failures||trainingState.failures||(((trainingState.jobs?.failedJobs??trainingState.jobs?.failed)>0)?processingFailures:null));
 const failuresBlock=failures.length?`<div class="training-failures" role="status"><p class="training-failures-heading">Невдалі фонові перевірки</p>${renderFailuresList(failures)}</div>`:'';
 container.innerHTML=failuresBlock+TRAINING_MODULES.filter(id=>byId.has(id)).map(id=>{
  const m=byId.get(id);
  const progressText=m.running&&m.progress&&Number.isInteger(m.progress.total)&&m.progress.total>0?`Оцінювання у фоні (${m.progress.done||0} з ${m.progress.total})…`:'Оцінювання у фоні…';
  const coverVotes=id==='covers'&&m.answers>0?Locale.count(m.answers,'choice'):'';
  const status=m.running?progressText:m.pending>0?questionsWaiting(m.pending)+(coverVotes?` · ${coverVotes}`:''):m.audit?.state==='passed'?(coverVotes?`Configured · ${m.rounds||0} раундів · ${coverVotes}`:`Configured · ${m.rounds||0} раундів`):coverVotes||(m.answers>0||m.rounds>0?`Навчання: ${m.answers||0} відповідей`:m.startingParameters===true?'Стартові параметри':'Не налаштовано');
  // A second round is rejected while a question is open. Face training
  // has its own guided queue instead of a generic "more" provider.
  const primary=m.pending>0
   ?`<button type="button" class="primary" data-training-act="round" data-module="${esc(id)}">Почати раунд</button>`
   :id==='faces'?(indexReadyForReview?
    '<a class="primary" href="?people=guided">Швидке налаштування</a>':'<a class="text-button" href="#admin-settings">Налаштування альбому</a>'):
   m.running?'':`<button type="button" class="primary" data-training-act="more" data-module="${esc(id)}">Ще раунд</button>`;
  const isFilterMod=id==='documents'||id==='nudity';
  const canToggleAutoHide=isFilterMod&&m.audit?.state==='passed'&&typeof m.audit?.enabled==='boolean';
  const autoTag=isFilterMod?`<span class="training-mode-tag">${isFilterAutoActive(m)?'Автоприховування активне':'Лише підказки'}</span>`:'';
  const autoHideReadyNote=canToggleAutoHide&&!m.audit.enabled?'<p class="muted training-audit">Перевірку пройдено — автоприховування залишається вимкненим, доки ви його не увімкнете.</p>':'';
  const why=AUTO_HIDE_WHY[m.audit?.why];
  const whyNote=why?`<p class="muted training-audit" data-auto-hide-why>${esc(why)}</p>`:'';
  const readerNote=trainingReaderNote(id,m);
  const note=trainingStartingNote(m);
  const startingNote=seenNotes.has(note)?'':note;
  seenNotes.add(note);
  const sensText=id==='nudity'?nuditySensitivityLine(m):'';
  const sensNote=sensText?`<p class="muted training-audit">${esc(sensText)}</p>`:'';
  const missNote=id==='nudity'&&m.modelMisses>0?'<p class="training-ocr-note">Деякі фото модель не змогла перевірити.</p>':'';
  const seriesFallbackNote=id==='series'&&m.fallback===true?'<p class="muted training-audit">Використовується стандартне правило серій — навчене правило не перевершило його на перевірених прикладах.</p>':'';
  const agreementBlock=id==='faces'?facesAgreementBlock(m):'';
  const destinations={faces:indexReadyForReview?'?people=1':'#admin-settings',documents:'#admin-documents',nudity:'#admin-review',series:'#admin-series',covers:'#admin-covers'};
  const more=startingNote+agreementBlock;
  const faceRetryNote=id==='faces'&&faceRetries.length?`<p class="muted training-audit">${esc(faceRevisionRetryText(faceRetries))}</p>`:'';
  const hasAuditCandidates=canStartTrainingAudit(m.audit);
  const auditBtn=isFilterMod&&!m.running&&!(m.pending>0)&&hasAuditCandidates&&m.audit?.state!=='passed'&&m.audit?.state!=='running'?`<button type="button" class="text-button" data-training-act="audit" data-module="${esc(id)}">Почати перевірку</button>`:'';
  const autoHideToggleBtn=canToggleAutoHide
   ?(m.audit.enabled
    ?`<button type="button" class="text-button" data-training-act="toggle-auto" data-module="${esc(id)}" data-next="off">Вимкнути автоприховування</button>`
    :`<button type="button" class="text-button" data-training-act="toggle-auto" data-module="${esc(id)}" data-next="on">Увімкнути автоприховування</button>`)
   :'';
  const hiddenBtn=isFilterMod?`<button type="button" class="text-button" data-training-act="hidden" data-module="${esc(id)}">Приховано фільтром${m.hiddenCount>0?` (${m.hiddenCount})`:''}</button>`:'';
  const faceBtns=id==='faces'?'<button type="button" class="text-button" data-training-act="other-faces" data-module="faces">Інші обличчя</button><button type="button" class="text-button" data-training-act="autoname" data-module="faces">Автоназивання</button>':'';
  return `<article class="training-card" data-training-module="${esc(id)}">
   <div class="training-card-head"><h3><a href="${destinations[id]}">${esc(TRAINING_LABELS[id]||id)}</a></h3><span class="training-badge">${esc(status)}</span></div>
   ${autoTag}
   <p class="muted training-audit">${esc(trainingAuditLine(m.audit,id))}</p>
   ${whyNote}${autoHideReadyNote}${readerNote}${sensNote}${missNote}${seriesFallbackNote}${faceRetryNote}
   <div class="training-card-actions">
    ${primary}
    ${auditBtn}${autoHideToggleBtn}${hiddenBtn}${faceBtns}
    <button type="button" class="text-button" data-training-act="runs" data-module="${esc(id)}">Історія прогонів</button>
   </div>
   ${more?`<details class="task-help"><summary>Звідки беруться підказки</summary>${more}</details>`:''}
  </article>`;
 }).join('');
}
function canStepBackTraining(r){
 if(!r)return false;
 const stack=trainingLastQuestions.get(r.module),target=!!(r.lastQuestion||(Array.isArray(stack)&&stack.length>0));
 if(typeof r.canBack==='boolean')return r.canBack&&target;
 if(r.question)return target;
 const lastStack=trainingLastQuestions.get(r.module);
 return !!(r.lastQuestion||(Array.isArray(lastStack)&&lastStack.length>0));
}
function trainingNext(mod){
 if(mod==='faces')return '<a href="?sort=document#admin-held">Далі · Перевірити документи</a>';
 if(mod==='documents')return '<a href="?sort=sensitive#admin-held">Далі · Приватна перевірка</a>';
 if(mod==='nudity')return '<a href="#admin-review">Перевірити приватність фото</a>';
 return '<a href="#admin-overview">До панелі керування</a>';
}
function showTrainingResult(module,message,waiting=false){
 const result=$('#training-result');
 if(!result)return;
 result.hidden=false;
 result.dataset.waiting=waiting?module:'';
 result.innerHTML='<strong>'+esc(TRAINING_LABELS[module]||module)+'</strong><p>'+esc(message)+'</p>'+trainingNext(module);
}
function pauseTrainingRound(){
 if(!trainingRound)return;
 const module=trainingRound.module;
 trainingRound=null;drawTrainingRound();
 showTrainingResult(module,'Збережено. Можна продовжити будь-коли.');
 if($('#training-result'))focusTrainingPanel($('#training-result'));
}
function drawTrainingRound(conflictNote=''){
 const previous=$('#training-result');
 if(previous)previous.hidden=true;
 const box=$('#training-round'),stage=$('#training-stage'),choicesBox=$('#training-choices'),conflict=$('#training-conflict');
 if(!box||!stage||!choicesBox)return;
 if(!trainingRound){
  trainingSeriesCover='';
  box.hidden=true;stage.replaceChildren();choicesBox.replaceChildren();
  if(conflict){conflict.textContent='';conflict.hidden=true}
  return;
 }
 const r=trainingRound;
 if(!r.question){
  if(r.answered>0){
   box.hidden=false;
   $('#training-round-title').textContent=TRAINING_LABELS[r.module]||r.module;
   $('#training-round-progress').textContent='Раунд завершено';
   const backBtn=$('#training-round-back');
   if(backBtn)backBtn.hidden=!canStepBackTraining(r);
   if(conflict){conflict.textContent=conflictNote;conflict.hidden=!conflictNote}
   stage.innerHTML='<div><p>'+'Збережено відповідей · '+esc(r.answered)+'</p><p class="muted">Раунд завершено. Можна повернутися до останньої відповіді або почати ще один раунд.</p>'+trainingNext(r.module)+'</div>';
   choicesBox.innerHTML=r.module==='faces'?
    '<a class="primary" href="?people=guided">Швидке налаштування</a>':
    `<button type="button" class="primary" data-training-more="${esc(r.module)}">Ще раунд</button>`;
   return;
  }
  box.hidden=true;stage.replaceChildren();choicesBox.replaceChildren();
  if(conflict){conflict.textContent='';conflict.hidden=true}
  return;
 }
 // The admin page shows every photo directly, private questions included.
 const q=r.question,isPrivate=false;
 box.hidden=false;
 const modLabel=TRAINING_LABELS[r.module]||r.module;
 $('#training-round-title').textContent=q.kind==='audit'?`${modLabel} · Перевірка`:modLabel;
 $('#training-round-progress').textContent=`Запитання ${q.position||((r.answered||0)+1)} з ${r.total||10}`;
 const backBtn=$('#training-round-back');
 if(backBtn)backBtn.hidden=!canStepBackTraining(r);
 if(conflict){
  conflict.textContent=conflictNote;
  conflict.hidden=!conflictNote;
 }
 const photos=Array.isArray(q.photos)?q.photos:[];
 if(r.module!=='series'||!photos.includes(trainingSeriesCover))trainingSeriesCover='';
 const faceCrop=q.subject&&q.subject.face?`/api/admin/people/${encodeURIComponent(q.subject.face)}/crop`:'';
 if(faceCrop){
  if(isPrivate){
   stage.innerHTML=`<div class="training-media-item is-closed"><button type="button" class="private-reveal" data-training-reveal>Показати фото</button><img class="training-photo" hidden data-src="${esc(faceCrop)}" alt="Обличчя для перевірки"></div>`;
  }else{
   stage.innerHTML=`<div class="training-media-item"><img class="training-photo" src="${esc(faceCrop)}" alt="Обличчя для перевірки"></div>`;
  }
 }else if(r.module==='covers'){
  stage.innerHTML=coverCardsHTML(q,'training');
 }else{
  stage.innerHTML=photos.map(id=>{
   const url=`/api/admin/training/photo/${encodeURIComponent(id)}/preview`;
   if(isPrivate){
    return `<div class="training-media-item is-closed"><button type="button" class="private-reveal" data-training-reveal>Показати фото</button><img class="training-photo" hidden data-src="${esc(url)}" alt="Фото для перевірки"></div>`;
   }
   if(r.module==='series'&&photos.length>1){
    const picked=trainingSeriesCover===id;
    return `<div class="training-media-item${picked?' is-cover':''}"><img class="training-photo" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(id)}/full`)}" tabindex="0" alt="Фото для перевірки"><button type="button" class="text-button training-cover-pick" data-series-cover="${esc(id)}">${picked?'Обрано обкладинкою':'Зробити обкладинкою'}</button></div>`;
   }
   return `<div class="training-media-item"><img class="training-photo" src="${esc(url)}" data-full="${esc(`/api/admin/media/${encodeURIComponent(id)}/full`)}" tabindex="0" alt="Фото для перевірки"></div>`;
  }).join('');
 }
 const choices=r.module==='covers'?coverChoiceOrder(q):Array.isArray(q.choices)?q.choices:[];
 const reasonPicker=r.module==='nudity'&&q.kind!=='audit'
  ?'<label class="nudity-reason-field">Причина приховування (необов’язково)<select id="nudity-hide-reason"><option value="">Без конкретної причини</option><option value="female">Жіноча зона</option><option value="male">Чоловіча зона</option><option value="breast">Зона грудей</option></select></label>'
  :'';
 choicesBox.innerHTML=reasonPicker+choices.map((code,i)=>{
  const label=r.module==='covers'?coverOptions(q).find(o=>o.code===code)?.label:null;
  const disabled=isPrivate&&code!=='unsure'?' disabled':'';
  return `<button type="button" class="training-choice${i===0?' primary':''}" data-training-answer="${esc(code)}" data-hotkey="${i+1}"${disabled}><span class="hotkey-hint" aria-hidden="true">${i+1}</span>${esc(label||trainingChoiceText(code))}</button>`;
 }).join('');
}
function revealTrainingPhotos(){
 const stage=$('#training-stage');
 if(!stage)return;
 for(const img of stage.querySelectorAll('img[data-src]')){
  img.src=img.dataset.src;
  img.removeAttribute('data-src');
  img.hidden=false;
 }
 for(const btn of stage.querySelectorAll('[data-training-reveal]'))btn.remove();
 for(const item of stage.querySelectorAll('.is-closed'))item.classList.remove('is-closed');
 for(const btn of document.querySelectorAll('#training-choices [data-training-answer]'))btn.disabled=false;
}
function scheduleTrainingPoll(version){
 clearTimeout(refreshTimer);
 if(activeTool==='training'&&trainingState?.modules?.some(m=>m.running)){
  refreshTimer=setTimeout(()=>{if(activeTool==='training'&&version===navigation)loadTraining()},20000);
 }
}
async function loadTraining(fromOpenTool=false){
 const version=navigation,signal=tabSignal();
 $('#training-error').textContent='';
 if($('#training-retry'))$('#training-retry').hidden=true;
 try{
  let nextState=await api('/api/admin/training',undefined,signal);
  if(version!==navigation)return;
  nextState=await attachProcessingFailures(nextState,version,signal);
  if(version!==navigation)return;
  trainingState=nextState;
  drawTrainingSummary(trainingState);
  drawTrainingCards();
  tripGuide('guide-trips',version);
  const first=$('#guide-people');
  if(first?.parentElement)first.parentElement.hidden=!indexReadyForReview;
  const notice=$('#training-result');
  if(notice&&!notice.hidden&&notice.dataset?.waiting){
   const item=trainingState.modules?.find(m=>m.module===notice.dataset.waiting);
   if(item&&!item.running){
    showTrainingResult(item.module,item.pending>0?questionsWaiting(item.pending):'Зараз у цьому раунді немає відкритих запитань.');
    if(item.pending>0)notice.insertAdjacentHTML('beforeend',' <button type="button" class="primary">Почати раунд</button>');
    if(item.pending>0)notice.querySelector('button').onclick=()=>openTrainingPanel({dataset:{trainingAct:'round',module:item.module}});
   }
  }
  $('#admin-training').hidden=false;
  // Redraw any open card closed when returning to the Training tab.
  if(fromOpenTool&&trainingRound)drawTrainingRound();
  if(fromOpenTool&&trainingHidden)drawTrainingHidden();
  scheduleTrainingPoll(version);
  if(pendingTrainingModule){
   const mod=pendingTrainingModule;pendingTrainingModule='';
   await openTrainingRound(mod,false);
  }
 }catch(err){
  if(isAbortError(err)||version!==navigation)return;
  if(err.status===404){trainingState=null;$('#admin-training').hidden=true;return}
  if(fromOpenTool)throw err;
  $('#admin-training').hidden=false;
  $('#training-error').textContent=err.message;
  if($('#training-retry'))$('#training-retry').hidden=false;
 }
}
async function reloadTrainingAndRound(mod,note=''){
 try{
  const next=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  trainingRound=next;
  drawTrainingRound(note);
 }catch{
  trainingRound=null;drawTrainingRound();
 }
 await loadTraining();
}
async function openTrainingRound(module,createMore=false){
 if(trainingBusy)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`more:${module}`;
 try{
  let data;
  if(createMore){
   const mod=trainingState?.modules?.find(m=>m.module===module);
   const retry=trainingRetryFor(slot);
   const moreRes=await api(`/api/admin/training/${encodeURIComponent(module)}/more`,{revision:mod?.revision??0,retry});
   clearTrainingRetry(slot);
   if(moreRes&&moreRes.running===true&&!moreRes.round){
    trainingRound=null;drawTrainingRound();
    showTrainingResult(module,'Оцінювання у фоні…',true);
    await loadTraining();
    scheduleTrainingPoll(navigation);
    return;
   }
   data=await api(`/api/admin/training/${encodeURIComponent(module)}/round`);
  }else{
   // GET only reads; never creates a new round as a side effect.
   data=await api(`/api/admin/training/${encodeURIComponent(module)}/round`);
  }
  if(!(data.answered>0))trainingLastQuestions.delete(module);
  trainingRound=data;
  if(!data.question){
   drawTrainingRound();
   if(!(data.answered>0))showTrainingResult(module,'Зараз у цьому раунді немає відкритих запитань.');
  }else{
   drawTrainingRound();
  }
  if(createMore)await loadTraining();
 }catch(err){
  if(createMore&&!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   await reloadTrainingAndRound(module,err.message||'Альбом змінився. Показуємо актуальний раунд.');
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function submitTrainingAnswer(answer){
 if(trainingBusy||!trainingRound||!trainingRound.question)return;
 const mod=trainingRound.module,q=trainingRound.question;
 const answered=(trainingRound.answered||0)+1;
 const version=navigation;
 const isPrivate=q.private===true||mod==='documents'||mod==='nudity';
 if(isPrivate&&answer!=='unsure'&&$('#training-stage')?.querySelector('[data-training-reveal]'))return;
 trainingBusy=true;$('#training-error').textContent='';
 const reason=mod==='nudity'&&answer==='hide'?($('#nudity-hide-reason')?.value||''):'';
 const validReason=reason==='female'||reason==='male'||reason==='breast'?reason:'';
 const cover=mod==='series'&&answer==='compact'&&trainingSeriesCover&&Array.isArray(q.photos)&&q.photos.includes(trainingSeriesCover)?trainingSeriesCover:'';
 const slot=`answer:${mod}:${q.id}:${answer}:${validReason}:${cover}`;
 const retry=trainingRetryFor(slot);
 const payload={revision:trainingRound.revision,retry,question:q.id,answer};
 if(validReason)payload.reason=validReason;
 if(cover)payload.cover=cover;
 try{
  await api(`/api/admin/training/${encodeURIComponent(mod)}/answer`,payload);
  clearTrainingRetry(slot);
  const stack=trainingLastQuestions.get(mod)||[];
  if(!stack.length||stack[stack.length-1]!==q.id)stack.push(q.id);
  trainingLastQuestions.set(mod,stack);
  const next=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  if(version!==navigation)return;
  if(!next||!(next.answered>0))trainingLastQuestions.delete(mod);
  // A closed round can already have disappeared from the active-round endpoint.
  const closed=!next?.question&&!(next?.answered>0);
  trainingRound=closed?null:next;
  drawTrainingRound();
  if(closed){
   showTrainingResult(mod,'Раунд завершено'+' · '+'Збережено відповідей · '+answered);
   if($('#training-result'))focusTrainingPanel($('#training-result'));
  }
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   const note=err.body&&err.body.answeredBy
    ?`Уже відповів(ла) ${err.body.answeredBy}: ${trainingChoiceText(err.body.answer||'')}.`
    :(err.message||'Альбом змінився. Показуємо актуальний раунд.');
   await reloadTrainingAndRound(mod,note);
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function undoTrainingBack(){
 if(trainingBusy||!trainingRound||!canStepBackTraining(trainingRound))return;
 const mod=trainingRound.module;
 const stack=trainingLastQuestions.get(mod)||[];
 const qid=trainingRound.lastQuestion||(stack.length?stack[stack.length-1]:null)||null;
 if(!qid)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`back:${mod}:${qid}`;
 const retry=trainingRetryFor(slot);
 try{
  await api(`/api/admin/training/${encodeURIComponent(mod)}/back`,{revision:trainingRound.revision,retry,question:qid});
  clearTrainingRetry(slot);
  if(stack.length&&stack[stack.length-1]===qid)stack.pop();
  if(!stack.length)trainingLastQuestions.delete(mod);
  trainingRound=await api(`/api/admin/training/${encodeURIComponent(mod)}/round`);
  drawTrainingRound();
  await loadTraining();
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){
   await reloadTrainingAndRound(mod,err.message||'Альбом змінився. Показуємо актуальний раунд.');
  }else{
   $('#training-error').textContent=err.message;
  }
 }finally{trainingBusy=false}
}
async function openTrainingRuns(module,targetSelector='#training-runs'){
 const box=$(targetSelector),epoch=navigation;
 if(!box)return;
 if(targetSelector==='#training-runs')$('#training-error').textContent='';
 try{
  const d=await api(`/api/admin/training/${encodeURIComponent(module)}/runs`,undefined,tabSignal());
  if(epoch!==navigation)return;
  const runs=Array.isArray(d.runs)?d.runs:[],versions=Array.isArray(d.versions)?d.versions:[];
  const runsHTML=runs.length?runs.map(run=>{
   const report=trainingRunReportText(module,run);
   return `<div class="training-run-row" data-run="${esc(run.id)}"><strong>Прогін №${esc(run.id)}</strong> <span class="muted">Правило v${esc(run.version)} · ${esc(run.state)}${report?` · ${esc(report)}`:''}</span> ${run.state==='done'?`<button type="button" class="text-button" data-training-undo="${esc(run.id)}" data-module="${esc(module)}" data-rev="${esc(d.revision)}">Скасувати прогін</button>`:''}</div>`;
  }).join(''):'<p class="muted">Автоматичних прогонів ще немає.</p>';
  const restoreHTML=versions.length>1?`<div class="training-restore-row"><label>Повернути минуле правило <select data-training-restore-ver>${versions.slice(0,-1).map(v=>`<option value="${esc(v)}">Правило v${esc(v)}</option>`).join('')}</select></label><button type="button" class="text-button" data-training-restore="${esc(module)}" data-rev="${esc(d.revision)}">Повернути минуле правило</button></div>`:'';
  box.innerHTML=`<h3>${esc(TRAINING_LABELS[module]||module)} · Історія прогонів</h3>${runsHTML}${restoreHTML}`;
  box.hidden=false;
 }catch(err){if(isAbortError(err)||epoch!==navigation)return;if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;else toast(err.message)}
}
async function startTrainingAudit(module){
 if(trainingBusy)return;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`audit:${module}`;
 try{
  const mod=trainingState?.modules?.find(m=>m.module===module);
  const retry=trainingRetryFor(slot);
  await api(`/api/admin/training/${encodeURIComponent(module)}/audit`,{revision:mod?.revision??0,retry});
  clearTrainingRetry(slot);
  trainingBusy=false;
  await loadTraining();
  await openTrainingRound(module,false);
  return;
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(err.status===409){await loadTraining();toast(err.message||'Альбом змінився. Показуємо актуальний раунд.')}
  else $('#training-error').textContent=err.message;
 }finally{trainingBusy=false}
}
async function toggleFilterAutoHide(module,enabled){
 if(trainingBusy||(module!=='documents'&&module!=='nudity'))return;
 const mod=trainingState?.modules?.find(m=>m.module===module);
 if(!mod||mod.audit?.state!=='passed'||typeof mod.audit?.enabled!=='boolean')return;
 const version=navigation;
 trainingBusy=true;$('#training-error').textContent='';
 const slot=`filter-toggle:${module}:${mod.revision??0}:${enabled?'on':'off'}`;
 const retry=trainingRetryFor(slot);
 try{
  const res=await api(`/api/admin/training/${encodeURIComponent(module)}/toggle`,{enabled,revision:mod.revision??0,retry});
  clearTrainingRetry(slot);
  if(version!==navigation)return;
  toast(enabled
   ?(res&&res.run!=null?'Автоприховування увімкнено. Запущено фоновий прогін.':'Автоприховування увімкнено')
   :'Автоприховування вимкнено. Наявні притримання залишаються в розділі «Приховано фільтром», доки ви їх не повернете.');
  trainingBusy=false;
  await loadTraining();
  return;
 }catch(err){
  if(!isNetworkError(err))clearTrainingRetry(slot);
  if(version!==navigation)return;
  if(err.status===409){
   trainingBusy=false;
   await loadTraining();
   if(version===navigation)toast(err.message||'Альбом змінився. Показано актуальний стан.');
   return;
  }
  $('#training-error').textContent=err.message;
 }finally{trainingBusy=false}
}
$('#training-retry')?.addEventListener('click',()=>loadTraining());
async function openTrainingPanel(button){
 const {trainingAct:act,module:mod}=button.dataset;
 const cards=$('#training-cards'),epoch=navigation;
 if(cards.inert||trainingBusy)return;
 const panels={round:'round',more:'round',audit:'round',hidden:'hidden','other-faces':'other-faces',autoname:'autoname',runs:'runs'};
 const panel=panels[act];
 if(!panel&&act!=='toggle-auto')return;
 const label=button.textContent;
 cards.inert=true;
 cards.setAttribute('aria-busy','true');
 button.textContent='Відкриваємо…';
 try{
  if(act==='round'||act==='more')await openTrainingRound(mod,act==='more');
  else if(act==='audit')await startTrainingAudit(mod);
  else if(act==='toggle-auto')await toggleFilterAutoHide(mod,button.dataset.next==='on');
  else if(act==='hidden')await loadTrainingHidden(mod);
  else if(act==='other-faces')await loadOtherFaces('open');
  else if(act==='autoname')await loadAutoName();
  else if(act==='runs')await openTrainingRuns(mod);
 }finally{
  cards.inert=false;
  cards.removeAttribute('aria-busy');
  button.textContent=label;
 }
 if(epoch!==navigation)return;
 const error=$('#training-error');
 const notice=$('#training-result');
 const target=error.textContent?error:panel==='round'&&notice&&!notice.hidden&&$('#training-round').hidden?notice:panel?$('#training-'+panel):null;
 if(!target)return;
 if(target.hidden){
  if(panel!=='round')toast('Навчання недоступне в цій версії сервісу.');
  return;
 }
 // The result is below every module, sometimes several screens away.
 focusTrainingPanel(target);
}
function focusTrainingPanel(target){
 target.tabIndex=-1;
 target.focus({preventScroll:true});
 target.scrollIntoView({block:'start',behavior:'instant'});
}
$('#training-cards')?.addEventListener('click',ev=>{
 const button=ev.target.closest('[data-training-act]');
 if(button)openTrainingPanel(button);
});
$('#training-stage')?.addEventListener('click',ev=>{
 if(ev.target.closest('[data-training-reveal]')){revealTrainingPhotos();return}
 const pick=ev.target.closest('[data-series-cover]');
 if(pick&&trainingRound?.module==='series'){
  const id=pick.dataset.seriesCover||'';
  trainingSeriesCover=trainingSeriesCover===id?'':id;
  drawTrainingRound();
 }
});
$('#training-choices')?.addEventListener('click',ev=>{
 const more=ev.target.closest('[data-training-more]');
 if(more&&!more.disabled){openTrainingPanel({dataset:{trainingAct:'more',module:more.dataset.trainingMore}});return}
 const b=ev.target.closest('[data-training-answer]');
 if(b&&!b.disabled)submitTrainingAnswer(b.dataset.trainingAnswer);
});
$('#training-round-back')?.addEventListener('click',undoTrainingBack);
$('#training-round-later')?.addEventListener('click',pauseTrainingRound);
$('#training-round-done')?.addEventListener('click',pauseTrainingRound);
// What an undo restored, and why anything was left as it is.
function trainingUndoText(r){
 const skipped=Array.isArray(r?.skipped)?r.skipped:[];
 const count=reason=>skipped.filter(x=>x&&x.reason===reason).length;
 const parts=[];
 const later=count('laterEdit'),undone=count('laterUndo'),changed=skipped.length-later-undone;
 if(later)parts.push(`пізніше змінила людина: ${later}`);
 if(undone)parts.push(`вже повернуто під час скасування новішого прогону: ${undone}`);
 if(changed)parts.push(`змінено після цього прогону: ${changed}`);
 const restored=Number.isInteger(r?.restored)?r.restored:null;
 return (restored==null?'Прогін скасовано.':`Прогін скасовано. Відновлено: ${restored}.`)+(parts.length?` Залишено як є · ${parts.join(' · ')}.`:'');
}
async function handleTrainingRunsClick(ev,targetSelector='#training-runs'){
 const tool=targetSelector==='#cover-runs'?'covers':'training';
 const epoch=navigation;
 const undo=ev.target.closest('[data-training-undo]');
 if(undo){
  if(trainingBusy)return;
  if(!await askAdmin(tool,'Скасувати цей прогін?','Скасувати прогін','Скасовує цей автоматичний прогін без перезапису новіших рішень.'))return;
  if(epoch!==navigation)return;
  trainingBusy=true;undo.disabled=true;
  const mod=undo.dataset.module,runId=undo.dataset.trainingUndo,slot=`undo:${mod}:${runId}`;
  try{
   const retry=trainingRetryFor(slot);
   const r=await api(`/api/admin/training/${encodeURIComponent(mod)}/runs/${encodeURIComponent(runId)}/undo`,{revision:Number(undo.dataset.rev)||0,retry});
   clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   toast(trainingUndoText(r));
   await openTrainingRuns(mod,targetSelector);
   if(targetSelector==='#training-runs')await loadTraining();
   else await loadCoversTraining();
  }catch(err){
   if(!isNetworkError(err))clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   if(err.status===409){
    await openTrainingRuns(mod,targetSelector);
    if(targetSelector==='#training-runs')await loadTraining();
    else await loadCoversTraining();
    toast(err.message||'Альбом змінився. Перевірте історію прогонів ще раз.');
   }else if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;
   else toast(err.message);
  }finally{trainingBusy=false;undo.disabled=false}
  return;
 }
 const restore=ev.target.closest('[data-training-restore]');
 if(restore){
  if(trainingBusy)return;
  const box=$(targetSelector);
  const ver=Number((box?.querySelector('[data-training-restore-ver]')||$('#training-restore-ver'))?.value);
  if(!Number.isInteger(ver))return;
  if(!await askAdmin(tool,'Повернути минуле правило?','Повернути минуле правило',`Повертає цей модуль до правила v${ver}.`))return;
  if(epoch!==navigation)return;
  trainingBusy=true;restore.disabled=true;
  const mod=restore.dataset.trainingRestore,slot=`restore:${mod}`;
  try{
   const retry=trainingRetryFor(slot);
   await api(`/api/admin/training/${encodeURIComponent(mod)}/restore`,{revision:Number(restore.dataset.rev)||0,retry,version:ver});
   clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   toast('Минуле правило повернуто');
   await openTrainingRuns(mod,targetSelector);
   if(targetSelector==='#training-runs')await loadTraining();
   else await loadCoversTraining();
  }catch(err){
   if(!isNetworkError(err))clearTrainingRetry(slot);
   if(epoch!==navigation)return;
   if(err.status===409){
    await openTrainingRuns(mod,targetSelector);
    if(targetSelector==='#training-runs')await loadTraining();
    else await loadCoversTraining();
    toast(err.message||'Альбом змінився. Перевірте історію прогонів ще раз.');
   }else if(targetSelector==='#training-runs')$('#training-error').textContent=err.message;
   else toast(err.message);
  }finally{trainingBusy=false;restore.disabled=false}
 }
}
$('#training-runs')?.addEventListener('click',ev=>handleTrainingRunsClick(ev,'#training-runs'));
$('#cover-runs')?.addEventListener('click',ev=>handleTrainingRunsClick(ev,'#cover-runs'));
document.addEventListener('keydown',ev=>{
 if(ev.ctrlKey||ev.metaKey||ev.altKey||ev.repeat)return;
 if(document.querySelector('dialog[open]'))return;
 if(ev.target&&(['INPUT','TEXTAREA','SELECT'].includes(ev.target.tagName)||ev.target.isContentEditable))return;
 if(ev.key<'1'||ev.key>'4')return;
 if(activeTool==='training'&&trainingRound&&trainingRound.question){
  const btn=$(`#training-choices [data-hotkey="${ev.key}"]`);
  if(btn&&!btn.disabled){ev.preventDefault();btn.click()}
 }else if(activeTool==='covers'&&coverMode==='training'&&!coverTrainingPaused&&coverTrainingRound&&coverTrainingRound.question){
  const btn=$(`#cover-candidates [data-hotkey="${ev.key}"]`);
  if(btn&&!btn.disabled){ev.preventDefault();btn.click()}
 }
});

