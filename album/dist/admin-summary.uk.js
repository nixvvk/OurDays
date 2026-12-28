'use strict';
// Decide the next useful step from the server's actual state. The People
// queue is optional. A large recognition backlog never blocks the album.
function carePlan(library, inbox, groups, copy, checked=false){
 const empty=library?.totalPhotos===0;
 const privacy=inbox?.review, waiting=inbox?.held;
 const uploads=waiting ? waiting.copy+waiting.frame+waiting.unsure+(waiting.video||0) : null;
 const review={key:'review',title:'Перевірити приватність фото',description:'Вирішіть, чи варто показувати позначені фото в альбомі.',amount:privacy,action:'Перевірити фото'};
 const heldTask={key:'held',title:'Розібрати імпорт',description:'Перевірте імена, дати, документи, знімки екрана, приватні фото й відео.',amount:uploads,action:'Переглянути фото'};
 const add={key:'upload',title:'Додати перші фото',description:'Почніть із кількох фото за один день чи з однієї подорожі.',action:'Додати фото'};
 const setup={key:'members',title:'Перевірити список родини',description:'Додайте тих, кого хочете знаходити на фото. Потім завантажте кілька знімків.',action:'Перевірити імена'};
 const grouping={key:'series',label:'Почати',title:'Згрупувати схожі фото',description:'Об’єднайте схожі кадри в серії. Ви завжди можете відкрити серію й побачити всі фото.',action:'Як це працює'};
 const questions={key:'series',title:'Переглянути схожі фото',description:'Перевірте сумнівні групи й виберіть головне фото для кожної серії.',action:'Переглянути групи',amount:groups?.open};
 const busy={key:'series',title:'Групування фото',description:'Поки альбом порівнює фото, можна закрити цю сторінку.',action:'Переглянути перебіг',label:'Триває'};
 const people={key:'people',title:'Швидке налаштування',description:'Почніть з імен із фототеки. Для кожної людини можна пройти до п’яти коротких раундів.',action:'Переглянути пропозиції',label:inbox?.peopleReady?'Налаштування завершено':'За бажанням'};
 if(inbox?.peopleChecks)Object.assign(people,{title:'Перевірка облич',description:'Перевіряйте по десять облич за раз. Лише ви можете додати ім’я.',action:'Почати перевірку',amount:inbox.peopleChecks,label:''});
 const covers={key:'covers',title:'Вибрати обкладинки подій',description:'Порівняйте кілька варіантів для кожної події. Ваш вибір допоможе уточнити наступні пропозиції.',label:'По 5 за раз'};
 const discover={key:'discover',title:'Люди',description:'Переглядайте пропозиції, обличчя без імен та відкладені групи.',label:globalThis.VideoPeople?.waits(inbox)||'За бажанням'};
 const backupTask={key:'backup',title:'Зберегти резервну копію',description:'Зберігайте другу копію альбому на окремому диску.',action:'Перевірити копію'};
 if(!copy)backupTask.label='Недоступно';
 else if(copy.stalled){backupTask.label='Копіювання зупинилося';backupTask.description=stalledBackup(copy)}
 else if(copy.running)backupTask.label='Триває';
 else if(!copy.folder)backupTask.label='Налаштувати';
 else if(copy.last && !copy.last.ok){backupTask.label='Не вдалося створити копію';backupTask.description=backupFailure(copy.last)}
 else if(drillFailed(copy)){backupTask.label='Помилка перевірки відновлення';backupTask.description=drillSummary(copy)}
 else if(copy.drill?.current&&copy.drill.state==='incomplete'){backupTask.label='Перевірку не завершено';backupTask.description=drillSummary(copy)}
 else if(copy.last?.videosMissing?.count){backupTask.label='Бракує відео';backupTask.description=missingVideos(copy.last)}
 else if(copy.sameDisk==null&&!copy.container)backupTask.label='Стан невідомий';
 else if(copy.sameDisk)backupTask.label='Той самий диск';
 else if(copy.last?.heldRemovals)backupTask.label='Перевірити файли';
 else if(!copy.last)backupTask.label='Очікування';
 else backupTask.label='Копію збережено';
 backupTask.done=!!copy?.folder&&!!copy.last?.ok&&(copy.sameDisk===false||(copy.sameDisk==null&&!!copy.container))&&!copy.running&&!copy.last.heldRemovals&&!copy.last.videosMissing?.count&&!drillFailed(copy)&&!(copy.drill?.current&&copy.drill.state==='incomplete');
 const stack=groups?.progress?.busy?busy:groups?.compact?questions:grouping;
 if(groups?.compact){
  const n=groups.compact.rounds||0;
  const due=groups.compact.newAnswers>=10;
  questions.amount=n>=3?0:Math.min(groups.open,Math.max(0,10-(groups.compact.newAnswers||0)));
  if(due&&n<3)questions.label='Перевірити ще раз';
  if(n>=3)questions.label='Налаштування завершено';
  questions.description=due?'Раунд завершено. Запустіть групування ще раз, щоб врахувати ваші відповіді.':'Перевірте сумнівні групи за три короткі раунди. Альбом врахує ваш вибір під час наступної перевірки.';
 }
 if(!groups?.available)stack.label='Недоступно';
 const rows=[];
 if(empty){if(checked){setup.done=true;setup.label='Перевірено'}rows.push(setup,add)}
 if(!empty && inbox?.people!=null)rows.push(people);
 if(uploads||!empty||!inbox)rows.push(heldTask);
 if(privacy||!inbox)rows.push(review);
 const trips={key:'homes',title:'Фото для розгляду',description:'Виберіть, куди додати фото, які можуть належати до подорожі.',action:'Перевірити фото з подорожей',amount:inbox?.tripQuestions};
 if(inbox?.tripQuestions)rows.push(trips);
 if(!empty && groups?.available!==false)rows.push(stack);
 if(!empty)rows.push(covers);
 if(!empty&&inbox?.people!=null)rows.push(discover);
 rows.push(backupTask);
 const viewAlbum={key:'album',title:'Час переглянути альбом',description:'Нових фото й перевірок приватності немає. До впорядкування можна повернутися будь-коли.',action:'Відкрити альбом'};
 const missing={key:'refresh',title:'Не всі дані доступні',description:'Перевірте з’єднання з альбомом і спробуйте ще раз.',action:'Спробувати ще раз'};
 let next=viewAlbum;
 if(library&&!empty&&inbox?.people>0&&inbox.peopleReady===false)next=people;
 else if(uploads>0)next=heldTask;
 else if(privacy>0)next=review;
 else if(inbox?.tripQuestions>0)next=trips;
 else if(!inbox||!library||inbox.tripQuestionsUnavailable)next=missing;
 else if(empty)next=checked?add:setup;
 else if(inbox.people>0&&inbox.peopleReady!==true)next=people;
 else if(groups?.available && (stack!==questions||questions.amount>0||questions.label==='Перевірити ще раз'))next=stack;
 else if(!groups||!copy)next=missing;
 else if(copy.stalled||(!backupTask.done&&!copy.running))next=backupTask;
 return {next,rows,empty};
}
function careLink(key){
 if(key==='album')return $('.brand').getAttribute('href');
 if(key==='upload')return $('.care-add').getAttribute('href');
 if(key==='refresh')return '#admin-overview';
 return tools.get(key).getAttribute('href');
}
let countRequest=0;
function resetPhotoCounts(){
 countRequest++;
 $('#photo-counts').open=false;
 $('#photo-count-status').textContent='';
 $('#photo-count-list').hidden=true;
 $('#photo-count-list').textContent='';
}
function countBreakdown(c){
 return [
  ['Опубліковані завантаження',c.published],
  ['Видалені назавжди',-c.purged],
  ['Приховані в альбомі',-c.hidden],
  ['Лише у видалених подіях',-c.removed],
  ['Без події',-c.unlinked],
  ['Інші видимі фото',c.other],
  ['Унікальні видимі фото',c.distinct],
  ['Додаткові появи в подіях',c.repeated],
  ['Усього в альбомі',c.totalPhotos]
 ];
}
$('#photo-counts').addEventListener('toggle',async()=>{
 const panel=$('#photo-counts'),list=$('#photo-count-list'),status=$('#photo-count-status');
 if(!panel.open)return resetPhotoCounts();
 const request=++countRequest;
 status.textContent='Підраховуємо фото…';
 try{
  const c=await api('/api/admin/photo-counts');
  if(request!==countRequest||!panel.open)return;
  list.replaceChildren();
  for(const [label,value] of countBreakdown(c)){
   const key=document.createElement('dt'),amount=document.createElement('dd');
   key.textContent=label;amount.textContent=(value||0).toLocaleString(Locale.locale);
   list.append(key,amount);
  }
  list.hidden=false;
  status.textContent=[c.unlinked?'Деякі опубліковані фото не мають події. Перевірте альбом, перш ніж вносити зміни.':'',AdminCounts.videos(summaryLibrary)?'У цьому списку відео враховано як фото.':''].filter(Boolean).join(' ');
 }catch(e){
  if(request===countRequest&&panel.open)status.textContent='Не вдалося підрахувати фото. Закрийте й відкрийте знову.';
 }
});
let summaryLibrary=null,summaryPrivacy=null,summaryData=null;
function showAlbumTotals(library){
 summaryLibrary=library;
 if(summaryData)drawTrainingSummary(summaryData);
 // Refreshes while work is running must not close a breakdown being read.
 if($('#photo-counts').open&&$('#photo-counts').dataset?.total!==String(library?.totalPhotos))resetPhotoCounts();
 if($('#photo-counts').dataset)$('#photo-counts').dataset.total=String(library?.totalPhotos);
 const n=value=>value.toLocaleString(Locale.locale);
 $('#care-totals').textContent=library ? AdminCounts.total(library)+' · '+eventWord(library.totalEvents).replace(String(library.totalEvents),n(library.totalEvents)) : 'Дані про кількість фото недоступні';
}
function drawOverview(library,inbox,groups,copy){
 summaryPrivacy=inbox?.review??null;
 if(!indexReadyForReview && inbox)inbox={...inbox,people:null,peopleChecks:0};
 const {next,rows,empty}=carePlan(library,inbox,groups,copy,familyChecked||!!window.AlbumSettings?.members?.length);
 if(typeof ShortHome!=='undefined')ShortHome.offer(inbox);
 const n=value=>value.toLocaleString(Locale.locale);
 showAlbumTotals(library);
 $('#care-kicker').textContent=next.key==='album'?'Усе готово':empty?'Перші кроки':'Наступний крок';
 $('#care-action').textContent=next.title;
 $('#care-explain').textContent=next.key==='held'?'Ці фото й відео ще не видно в альбомі. Додайте ті, які хочете показати всім, або відкладіть їх.':next.key==='review'?'Деякі фото можуть бути особистими. Перевірте, які з них бачить родина.':next.description;
 if(next.amount>0)$('#care-kicker').textContent+=' · '+n(next.amount);
 if(next.label==='За бажанням')$('#care-kicker').textContent=next.label;
 const go=$('#care-go');go.href=careLink(next.key);go.querySelector('span').textContent=next.action;
 go.onclick=next.key==='refresh'?ev=>{ev.preventDefault();openTool(true)}:null;
 tools.get('people').hidden=!indexReadyForReview;
 const list=$('#care-tasks');
 list.replaceChildren();
 for(const task of rows){
  if(task===next)continue;
  if(empty&&task.key==='backup'&&window.AdminOverview)continue;
  const row=document.createElement('a');
  row.className='care-task';
  row.href=careLink(task.key);
  const sec=tools.get(task.key);
  const icon=task.key==='upload'?$('#care-upload-icon').content.firstElementChild:(sec?.querySelector('svg')||$(`#care-tools a[data-area="${sec?.closest?.('[data-topics]')?.dataset.topics}"] svg`));
  const done=task.done||(task.amount===0&&task.label!=='Перевірити ще раз');
  let label=task.label;
  if(task.amount>0)label=task.key==='series'?'Групи · '+n(task.amount):task.key==='held'?'Очікування · '+n(task.amount):photoWord(task.amount).replace(String(task.amount),n(task.amount));
  else if(done&&!label)label=task.key==='series'?'Немає груп для перевірки':'Готово';
  else if('amount' in task&&task.amount==null)label='Недоступно';
  const urgent=task.amount>0||task===next||task.key==='backup'&&(copy?.stalled||copy?.last?.ok===false);
  row.classList.toggle('done',!!done);
  row.classList.toggle('attention',!!urgent);
  row.innerHTML='<span class="care-symbol"></span><span class="care-description"><strong></strong><small></small></span><span class="care-count"></span><span class="care-chevron" aria-hidden="true"></span>';
  if(icon)row.firstElementChild.append(icon.cloneNode(true));
  row.querySelector('strong').textContent=task.title;
  row.querySelector('small').textContent=task.description;
  row.querySelector('.care-count').textContent=label||'Відкрити';
  list.append(row);
 }
}
const READY_ORDER=['signIn','secure','space','backupDisk','restoreCheck','waiting','originals','documents','privacy'];
const READY_KNOWN=new Set([...READY_ORDER,'callers','archive','faces','videos']);
const CONTAINER_DISK='У Docker альбом не бачить, на якому диску ця тека. Переконайтеся, що це не диск альбому.';
const READY_STATES=new Set(['done','needs','off','unknown']);
function normalizeReady(payload){
 if(!payload||typeof payload!=='object'||!Array.isArray(payload.points))return null;
 const byId=new Map();
 for(const raw of payload.points){
  if(!raw||typeof raw!=='object'||typeof raw.id!=='string'||!READY_KNOWN.has(raw.id))continue;
  const state=typeof raw.state==='string'&&READY_STATES.has(raw.state)?raw.state:'unknown';
  const item={id:raw.id,state};
  if((raw.id==='waiting'||raw.id==='originals'||raw.id==='archive')&&Number.isInteger(raw.count)&&raw.count>=0)item.count=raw.count;
  if(raw.id==='archive'&&raw.waiting===true)item.waiting=true;
  if(raw.id==='space')Object.assign(item,window.AdminSpace?.facts(raw));
  if(raw.id==='backupDisk'&&raw.container===true)item.container=true;
  if(raw.id==='backupDisk'&&Number.isInteger(raw.missingVideos)&&Number.isFinite(raw.missingSpace))Object.assign(item,{missingVideos:raw.missingVideos,missingSpace:raw.missingSpace});
  if(raw.id==='secure'&&state==='needs'&&typeof raw.expires==='string'&&Number.isFinite(Date.parse(raw.expires)))item.expires=raw.expires;
  if(raw.id==='videos')Object.assign(item,VideoReady.facts(raw));
  if(raw.id==='restoreCheck'&&typeof raw.at==='string'&&raw.at.trim())item.at=raw.at.trim();
  byId.set(raw.id,item);
 }
 const list=READY_ORDER.map(id=>byId.get(id)||{id,state:'unknown'});
 // Sent only by an album in Docker behind a published port.
 if(byId.has('callers'))list.splice(READY_ORDER.indexOf('secure')+1,0,byId.get('callers'));
 // Sent only when pictures of the first archive could not be read.
 if(byId.has('archive'))list.splice(list.findIndex(p=>p.id==='originals')+1,0,byId.get('archive'));
 for(const id of ['faces','videos'])if(byId.has(id))list.push(byId.get(id));
 return list;
}
function readyInfo(point){
 const n=value=>value.toLocaleString(Locale.locale);
 const fmtDate=iso=>{const ms=Date.parse(iso);return Number.isNaN(ms)?iso:new Date(ms).toLocaleString(Locale.locale,{dateStyle:'medium',timeStyle:'short'})};
 const entries={
  signIn:{title:'Вхід адміністратора',href:'#admin-accounts',action:'Відкрити «Адміністратори»',done:'Захищено паролем адміністратора.',needs:'Встановіть пароль адміністратора.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  secure:{title:'Захищене з’єднання',href:'/https-guide.txt',external:true,action:'Відкрити інструкцію HTTPS',done:'Використовується зашифроване з’єднання HTTPS.',needs:point.expires?`Оновіть сертифікат HTTPS до ${fmtDate(point.expires)}. Після оновлення перезапустіть альбом.`:'Відкрийте альбом через HTTPS, щоб паролі залишалися приватними.',off:'На цьому з’єднанні HTTPS не використовується.',unknown:'Зараз не вдалося перевірити.'},
  callers:{title:'Лише пристрої з дому',done:'Зараз не вдалося перевірити.',needs:'Зараз не вдалося перевірити.',off:'Вимкнено',unknown:'У Docker альбом не може бути певен, що пристрій справді вдома. Ніколи не відкривайте його порт на роутері.'},
  space:{title:'Вільне місце на диску',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Достатньо вільного місця для фото й резервних копій.',needs:'На диску закінчується вільне місце.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.',...(point.id==='space'&&window.AdminSpace?.words(point))},
  backupDisk:{title:'Резервна копія на іншому диску',href:'#admin-backup',action:'Відкрити «Резервна копія»',offHref:'#admin-backup',offAction:'Відкрити «Резервна копія»',done:'Резервні копії зберігаються на окремому диску.',needs:point.missingVideos?`Відео, які не вміщаються на диск для копії: ${n(point.missingVideos)}. Бракує місця: ${size(point.missingSpace)}. Виберіть більший диск.`:'Виберіть теку резервних копій на іншому диску.',off:'Резервне копіювання вимкнено.',unknown:point.container?CONTAINER_DISK:'Зараз не вдалося перевірити.'},
  restoreCheck:{title:'Остання перевірка відновлення',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:point.at?`Остання перевірка: ${fmtDate(point.at)}`:'Остання резервна копія пройшла перевірку відновлення.',needs:point.at?`Потрібна перевірка. Остання перевірка: ${fmtDate(point.at)}`:'Запустіть перевірку відновлення останньої резервної копії.',off:'Ще немає резервної копії для перевірки.',unknown:'Зараз не вдалося перевірити.'},
  waiting:{title:'Файли ще очікують',href:'#admin-held',action:'Відкрити «Розібрати імпорт»',done:'Немає завантажених файлів, що очікують завершення.',needs:typeof point.count==='number'?`Файлів ще не збережено в альбомі: ${n(point.count)}`:'Деякі завантажені файли ще не завершили обробку.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  originals:{title:'Відсутні оригінали',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Кожне додане фото має збережений оригінал.',needs:typeof point.count==='number'?`Доданих фото без збереженого оригіналу: ${n(point.count)}`:'У деяких доданих фото відсутній файл оригіналу.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  archive:{title:'Архівні фото, які не вдалося прочитати',href:'#admin-backup',action:'Відкрити «Резервна копія»',done:'Кожне архівне фото можна порівняти з новими.',needs:point.waiting?`Нові фото чекають. Архівних фото, які не вдається прочитати: ${n(point.count||0)}. Можливо, папки з фото немає: під’єднайте її диск або відновіть папку. Альбом перевіряє знову щохвилини.`:typeof point.count==='number'?`Пропущено фото: ${n(point.count)}. Альбом не впізнає їхніх нових копій. Відновіть файли цих фото з резервної копії та перезапустіть альбом.`:'Деякі архівні фото не вдалося прочитати, тому альбом не впізнає їхніх нових копій.',off:'Вимкнено',unknown:'Зараз не вдалося перевірити.'},
  documents:{title:'Перевірка документів і знімків екрана',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Перевіряє нові завантаження на документи й знімки екрана.',needs:'Недоступно. Перевірте, що Tesseract з англійською мовою працює на цьому комп’ютері, і перезапустіть альбом.',off:'Не встановлено. Встановіть Tesseract з англійською мовою й перезапустіть альбом.',unknown:'Ще не перевірено. Перевіряйте завантаження на документи самостійно, доки не перевірите роботу.'},
  privacy:{title:'Перевірка приватного вмісту',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Перевіряє нові завантаження на приватний вміст.',needs:'Недоступно. Запустіть setup_readers.py, щоб відновити зчитувач приватного вмісту, і перезапустіть альбом.',off:'Не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',unknown:'Ще не перевірено. Запустіть setup_readers.py або перевіряйте завантаження самостійно, доки не перевірите роботу.'},
  faces:{title:'Розпізнавання облич',href:'#admin-training',action:'Відкрити Навчання',done:'Активно. Локально розпізнає обличчя й пропонує рідних.',needs:'Недоступно. Запустіть setup_readers.py, щоб відновити зчитувач облич, і перезапустіть альбом.',off:'Не встановлено. Запустіть setup_readers.py у середовищі альбому й перезапустіть альбом.',unknown:'Ще не перевірено. Перевірте налаштування зчитувача облич і перезапустіть альбом.'}
 };
 return point.id==='videos'?VideoReady.words(point):entries[point.id];
}
function drawReady(payload){
 const section=$('#care-ready'),list=$('#care-ready-list');
 if(!section||!list)return;
 const points=normalizeReady(payload);
 list.replaceChildren();
 if(!points){section.hidden=true;return}
 const badges={done:'Готово',needs:'Потрібна дія',off:'Вимкнено',unknown:'Невідомо'};
 for(const point of points){
  const info=readyInfo(point);
  const li=document.createElement('li');
  li.className='ready-item ready-'+point.state;
  li.dataset.readyId=point.id;
  li.dataset.readyState=point.state;
  const text=document.createElement('div');
  text.className='ready-text';
  const title=document.createElement('strong');
  title.textContent=info.title;
  const detail=document.createElement('small');
  detail.textContent=info[point.state];
  text.append(title,detail);
  const meta=document.createElement('div');
  meta.className='ready-meta';
  const badge=document.createElement('span');
  badge.className='ready-badge';
  badge.textContent=badges[point.state];
  meta.append(badge);
  const off=point.state==='off'&&info.offHref;
  if(off||point.state==='needs'&&info.href){
   const link=document.createElement('a');
   link.className='ready-link';
   link.href=off||info.href;
   link.textContent=off?info.offAction:info.action;
   if((off&&!off.startsWith('#'))||info.external){link.target='_blank';link.rel='noopener noreferrer'}
   meta.append(link);
  }
  li.append(text,meta);
  list.append(li);
 }
 section.hidden=false;
}
let overviewScanTimer,overviewScanRequest=0;
async function overviewScans(version){
 const box=$('#care-scans');
 if(!box)return;
 clearTimeout(overviewScanTimer);
 const request=++overviewScanRequest;
 const states=await Promise.all(['people','pets'].map(async kind=>{
  try{return (await api(resultPath+'?kind='+kind,undefined,tabSignal())).scan}catch{return null}
 }));
 if(version!==navigation||activeTool!=='people'||request!==overviewScanRequest)return;
 box.innerHTML=states.map((s,i)=>s&&['running','queued','paused','failed'].includes(s.state)?
  `<a href="${i?'#admin-pets':'?people=results'}">${i?'Тварини':'Люди'} · ${scanSummary(s)}</a>`:'').join('');
 box.hidden=!box.innerHTML;
 if(states.some(s=>['queued','running'].includes(s?.state)))overviewScanTimer=setTimeout(()=>overviewScans(version),5000);
}
async function overview(version){
 OwnAdds.news(version);TellUs.load(version);window.AdminGrownUp?.load?.(version);
 const signal=tabSignal();
 if(window.AdminOverview)return AdminOverview.load(version,{
  signal,current:()=>version===navigation,
  drawEmpty:(l,i,g,c)=>drawOverview(l,i,g,c),
  onLibrary:l=>showAlbumTotals(l),
  onInbox:i=>{summaryPrivacy=i?.review??null;if(typeof ShortHome!=='undefined'&&i)ShortHome.offer(i)},
  onDone:(l,i,g,c)=>{if(c?.running)refreshTimer=setTimeout(()=>overview(version),5000)}
 });
 const optional=async path=>{try{return await api(path,undefined,signal)}catch{return null}};
 const [album,inbox,groups,copy,ready]=await Promise.all([optional('/api/library'),optional('/api/admin/inbox'),optional(albumSeriesPath),optional('/api/admin/backup'),optional('/api/admin/ready')]);
 if(version!==navigation)return;
 const library=Number.isInteger(album?.totalPhotos)&&Number.isInteger(album?.totalEvents)?album:null;
 drawOverview(library,[inbox?.review,inbox?.held?.copy,inbox?.held?.frame,inbox?.held?.unsure].every(Number.isInteger)?inbox:null,groups?.available===false||(groups?.available===true&&Number.isInteger(groups.open))?groups:null,typeof copy?.running==='boolean'?copy:null);
 drawReady(ready);
}
