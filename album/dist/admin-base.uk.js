'use strict';
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const fmt=d=>d?new Date(d.slice(0,10)+'T12:00:00').toLocaleDateString(Locale.locale,{day:'numeric',month:'long',year:'numeric'}):'';
const actions={'highlight-unpublish':'Приховано добірку від родини','highlight-undo':'Скасовано зміну добірки',
 'highlight-approve':'Затверджено добірку для родини','homes-place':'Визначено події для фото','import-code':'Створено код для застосунку імпорту','import-code-cancel':'Скасовано код для застосунку імпорту','import-connect':'Підключено комп’ютер, з якого надсилають фото','import-disconnect':'Відключено комп’ютер, з якого надсилали фото','import-confirm':'Комп’ютеру знову дозволено надсилати фото','trip-later':'Фото з подорожі відкладено','trip-later-undo':'Вибір події для фото скасовано','hide-import':'Приховано фото з імпорту','undo-import':'Повернуто фото з прихованого імпорту','import-retry':'Повторено розміщення заблокованого імпорту','import-dismiss':'Відхилено заблокований імпорт','homes-apply':'Оновлено доми та правила групування','homes-undo':'Скасовано зміну групування','homes-dismiss-short':'Пропозицію щодо коротких домашніх подій приховано','dates-apply':'Змінено дати фото','dates-undo':'Скасовано зміну дат фото','event-cover':'Вибрано обкладинку події','event-cover-undo':'Скасовано вибір обкладинки події','scene-auto':'Автоматичне групування сцен','scene-undo':'Групування сцен скасовано','held-many':'Притримані фото додано до альбому','person-advance':'Розпочато наступний раунд перевірки облич','person-reject':'Відхилено запропоноване ім’я','person-confirm':'Підтверджено вибрані обличчя','person-dismiss':'Вибрані обличчя позначено як сторонні','person-later':'Перевірку облич відкладено','person-reopen':'Вибрані обличчя повернуто на перевірку','person-undo':'Скасовано рішення щодо облич','stack-auto':'Схожі фото складено автоматично','stack-relink':'Стоси повернуто до переміщених фото','backup-folder':'Змінено теку резервної копії','backup-run':'Резервне копіювання запущено вручну','held-dismiss':'Притримані фото відкладено','video-allow':'Дозволено затримане відео','video-dismiss':'Відкладено затримане відео','video-names':'Виправлено імена у відео','video-keep-out':'Зазначено, кого не має бути на відео','held-stack':'Притримані кадри додано за їхніми фото','held-add':'Притримане фото додано до альбому','held-undo':'Скасовано крок щодо притриманих фото','stack-cover':'Вибрано фото, яке показує стос','stack-undo':'Скасовано автоматичне складання','series-undo':'Скасовано рішення щодо серії','series-different':'Різні миті',login:'Вхід',logout:'Вихід','login-failed':'Неправильний пароль',restore:'Повернуто до альбому',delete:'Видалено назавжди','restore-removed-event':'Подію повернуто',settings:'Налаштування змінено',members:'Склад родини змінено','members-main-name':'Заповнено пропущені імена основною мовою','admin-added':'Адміністратора додано','admin-removed':'Адміністратора прибрано','password-changed':'Пароль змінено','settings-reset':'Налаштування повернуто до початкових','review-hide':'Переглянуто: приховано','review-keep':'Переглянуто: залишено в альбомі','series-scan':'Пошук серій, знайдено нових','series-hide':'Серія: кадр приховано','series-return':'Серія: кадр повернено','series-keep':'Серія: усі кадри залишено','series-skip':'Серію пропущено'};
const settingNames={title:'Назва альбому',caption:'Підпис під назвою',uploadNote:'Пояснення до завантаження',festive:'Святкове оформлення',design:'Оформлення альбому'},languageNames={ru:'Російська',en:'English',uk:'Українська'};
const actionName=l=>l.action==='delete'&&l.kind==='album'?'Приховано назавжди (архів)':actions[l.action]||l.action;
// How the service's log wording for family changes is shown (the Ukrainian copy translates these).
const logWords=['Додано: ','Прибрано: ','Змінено: ','Порядок'];
let data=null,events=new Map(),tabRequest=null;const picked=new Set();
const isAbortError=err=>!!(err&&(err.name==='AbortError'||err.code===20));
function tabSignal(){return tabRequest?.signal}
async function api(path,body,signal){
 if(body&&typeof body==='object'&&!Array.isArray(body)&&Object.keys(body).length===1&&body.signal&&typeof body.signal.aborted==='boolean'){
  signal=body.signal;body=undefined;
 }
 const r=await fetch(path,body===undefined?{cache:'no-store',credentials:'same-origin',signal}:{method:'POST',cache:'no-store',credentials:'same-origin',...(typeof FormData!=='undefined'&&body instanceof FormData?{body}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 let d={};try{d=await r.json()}catch{}
 if(r.status===401&&!path.endsWith('/login')){showLogin('Сесія закінчилася. Увійдіть знову.');throw Error('Потрібно увійти')}
 if(!r.ok)throw Object.assign(Error(Locale.error(d.error)||'Не вдалося виконати запит'),{status:r.status,body:d,retryAfter:r.headers?.get?.('Retry-After')});return d;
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
const photoMeta=(date,place,datePrecision)=>fmtPhotoDate({date,datePrecision})+' · '+(place?Locale.content(place):'Місце невідоме');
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
