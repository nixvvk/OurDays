// Private video tracks in People. The photo queue owns its own requests and state.
globalThis.VideoPeople=(()=>{
 const path='/api/admin/people/videos';
 let revision=0,view='todo',only='',last=null;       // last: the face of the last answer and its name before, for Undo; only: one video, from its card in "Videos to check"
 const panel=()=>$('#video-people');
 function clear(){
  revision++;
  const box=panel();
  if(!box)return;
  box.onclick=null;
  box.hidden=true;
  box.replaceChildren();
 }
 function picture(f){
  const time=Math.floor(f.at);
  return `<img class="video-face" alt="Обличчя у відео" src="data:image/jpeg;base64,${esc(f.crop)}">
   <button type="button" class="text-button" data-play="${f.at}">Відтворити звідси · ${Math.floor(time/60)}:${String(time%60).padStart(2,'0')}</button>
   <video controls playsinline preload="none" hidden src="/api/admin/upload-media/${esc(f.video)}/play"></video>`;
 }
 function card(f,members){
  const options=members.map(id=>`<option value="${esc(id)}"${id===f.member?' selected':''}>${esc(Locale.member(id))}</option>`).join('');
  const aside=view==='aside';
  return `<article class="admin-photo held-video" data-face="${f.id}">
   <div class="admin-photo-body">${picture(f)}
   ${f.automatic?`<strong>Автоматичне ім’я у відео · ${esc(Locale.member(f.automatic))}</strong>`:''}
   ${f.needsTwo?'<strong>Коли ви збережете ім’я другої людини, відео потрапить до альбому.</strong>':''}
   ${f.suggested&&!f.member?`<p>Це справді ця людина? · ${esc(Locale.member(f.suggested))}</p><button type="button" class="admin-restore" data-choice="suggested" data-suggested="${esc(f.suggested)}">Так</button>`:''}
   <label>Хто це? <select><option value="">${f.member?'Без імені':'Виберіть людину'}</option>${options}</select></label>
   <button type="button" class="admin-restore" data-choice="teach">${f.published?'Зберегти ім’я в альбомі':'Зберегти ім’я у відео'}</button>
   <button type="button" class="text-button" data-choice="${aside?'reopen':'aside'}">${aside?'Перевірити знову':'Не з родини'}</button></div></article>`;
 }
 // A video with names that waits for the administrator. Its faces left the list with their names.
 function waiting(v){
  return `<article class="admin-photo held-video" data-video="${esc(v.id)}" data-names="${esc(JSON.stringify(v.names))}">
   <video controls playsinline preload="none" poster="${esc(v.preview)}" src="/api/admin/upload-media/${esc(v.id)}/play"></video>
   <div class="admin-photo-body"><strong>${v.names.map(id=>esc(Locale.member(id))).join(', ')}</strong>
   ${v.left?`<small>Облич без імені в цьому відео: ${v.left}</small>`:''}
   <button type="button" class="admin-restore" data-choice="place">Додати це відео до альбому</button></div></article>`;
 }
 function check(row,question){
  const name=esc(Locale.member(row.member));
  const banner=`<strong>${name}</strong><small>${row.taught} навчальних відео</small>`;
  let body='';
  if(row.state==='running'){
   body=`<p>Тест точності · ${row.done} / ${row.planned}</p>`+(question?
    `<div class="held-video" data-face="${question.id}">${picture(question)}<p>Це справді ця людина? · ${name}</p>
    <button type="button" data-choice="yes">Так</button>
    <button type="button" data-choice="no">Ні</button>
    <button type="button" data-choice="unsure">Не знаю</button></div>`:
    '<button type="button" data-choice="resume">Продовжити тест точності</button>');
  }else{
   body={passed:`<p>Тест точності пройдено · ${row.done} / ${row.planned}</p>`,failed:'<p>Тест точності не пройдено.</p>',paused:'<p>Автоматичне додавання імен призупинено</p>'}[row.state]||'';
   if(row.available||row.state!=='passed')body+=`<p>Нові відео зі збігами · ${row.available} / ${row.needed}</p>`+
    (row.state==='passed'?'<p>Останній тест їх не охоплює. Новий тест їх додасть, а вже надані імена залишаться.</p>':'')+
    (row.available>=row.needed?'<button type="button" data-choice="start">Почати тест точності</button>':'');
  }
  if(row.covered)body+=`<p>Відео, які охоплює тест: ${row.covered}</p>
   <button type="button" data-choice="toggle" data-on="${!row.enabled}">${row.enabled?'Вимкнути імена у відео':'Увімкнути імена у відео'}</button>`;
  return `<article class="admin-photo-body" data-member="${esc(row.member)}">${banner}${body}</article>`;
 }
 const about={todo:'Коли ім’я збережено, обличчя зникає з цього списку. Знайти його можна на вкладці «З іменем».',
  named:'Щоб виправити помилку, виберіть іншу людину або «Без імені». Якщо забрати ім’я, тести точності, які на ньому навчалися, скасуються.',
  aside:'На цих обличчях альбом не навчається. Їх можна повернути на перевірку.',
  ready:'На цих відео вже когось названо, але їх ще немає в альбомі. За бажання спершу назвіть інші обличчя.'};
 const empty={todo:'Жодне обличчя не чекає на ім’я. Нове відео з’явиться тут після перевірки його кадрів. Якщо воно чекає у «Відео для перевірки», спершу дозвольте його там.',
  named:'Жодне обличчя ще не має імені.',aside:'Нікого не відкладено.',ready:'Жодне відео не чекає на додавання.'};
 function render(box,d,results,member){
  if(!d.waiting){box.hidden=true;box.replaceChildren();return}
  box.hidden=false;
  const end=d.offset+(d.videos||d.faces).length;
  const tabs=results?[]:[['todo','Очікують'],['named','З іменем'],['aside','Не з родини'],['ready','Можна додати']];
  const cards=results?[]:view==='ready'?(d.videos||[]).map(waiting):d.faces.map(f=>card(f,d.members));
  const teach=results?'':`<div class="people-tabs" role="group" aria-label="Обличчя у відео">${tabs.map(([key,title])=>`<button type="button" data-view="${key}" aria-pressed="${key===view}">${title} <b>${d.counts[key]}</b></button>`).join('')}</div>
   ${last?`<p role="status">${last.add?'Збережено. Відео можна додати на вкладці «Можна додати».':'Збережено.'} <button type="button" class="text-button" data-choice="undo">Скасувати</button></p>`:''}
   ${d.unread&&!only?`<p>Відео, які альбом ще має переглянути: ${d.unread}</p>`+(d.reader?'':'<p>Налаштуйте розпізнавання облич у налаштуваннях альбому.</p>'):''}
   ${(d.failed||[]).map(id=>`<details class="held-video"><summary>Не вдалося прочитати це відео.</summary>
    <video controls playsinline preload="none" src="/api/admin/upload-media/${esc(id)}/play"></video></details>`).join('')}
   ${cards.length?`<p>${about[view]}</p><div class="admin-grid held-video-grid">${cards.join('')}</div>`:`<p>${empty[view]}</p>${view==='todo'?'<p><a href="#admin-held">Відкрити «Відео для перевірки»</a></p>':''}`}
   ${d.offset?'<button type="button" data-choice="previous">Назад</button>':''}
   ${end<d.total?'<button type="button" data-choice="next">Далі</button>':''}`;
  const one=only&&!results?'<p>Лише обличчя з одного відео. <button type="button" class="text-button" data-choice="every">Показати всі відео</button> · <a href="#admin-held">Назад до відео для перевірки</a></p>':'';
  box.innerHTML=`<h3>Обличчя у відео</h3>${one}${results?
   '<p>Альбом зможе сам називати людину у відео, коли ви перевірите його відповіді щодо неї. Цей тест точності починається, коли ім’я є у двох відео й набралося досить нових відео зі схожою людиною. До того називайте обличчя в розділі «Навчити».</p>'+
    d.checks.map(row=>check(row,row.member===member?d.question:null)).join(''):teach}`;
 }
 // Another answer than the automatic name pauses all of that person's, as with photos.
 const correct=(f,name)=>!f?.automatic||f.automatic===name||confirm(pauseWarning);
 async function open(results,standalone=false){
  clear();
  const box=panel();
  if(!box)return;
  const tabs=$('#people-recognition');
  const host=standalone?$('#people-work'):$('#people-report');
  // The results of the people come first: the checks for videos are for later.
  if(tabs&&host)results&&!standalone?host.after(box):host.before(box);
  const current=revision;
  last=null;
  const address=globalThis.location?.search;
  only=results||!address?'':new URLSearchParams(address).get('video')||'';
  if(only)view='todo';
  let offset=0,busy=false,faces=[],counts=null;
  async function load(body,done){
   if(busy)return;
   busy=true;
   box.setAttribute('aria-busy','true');
   try{
    const d=await api(path,results?{...body,results:true}:{...body,view,...(only?{only}:{})},tabSignal());
    if(current===revision){offset=d.offset;faces=d.faces||[];counts=d.counts;last=done||null;if(d.paused?.length||d.ownPaused?.length)toast('Ім’я знято. Автоназивання для цієї людини призупинено.'+(d.sentBack?' '+'Відео знову чекає в розділі «Відео для перевірки».':''));render(box,d,results,body?.member);
     if(standalone&&!box.hidden)box.insertAdjacentHTML('afterbegin','<button type="button" data-choice="switch">'+(results?'Навчити':'Результати')+'</button>')}
   }catch(error){
    if(current===revision&&!isAbortError(error)&&error.status!==404)toast(error.message);
   }finally{
    busy=false;
    if(current===revision)box.removeAttribute('aria-busy');
   }
  }
  box.onclick=async event=>{
   event.stopPropagation();
   const b=event.target.closest('button');
   if(!b||busy||current!==revision)return;
   if(b.dataset.play!==undefined){
    const player=b.nextElementSibling;
    player.hidden=false;
    player.currentTime=Number(b.dataset.play);
    try{await player.play()}catch{}
    return;
   }
   const item=b.closest('[data-face]'),face=Number(item?.dataset.face);
   const member=b.closest('[data-member]')?.dataset.member;
   const action=b.dataset.choice;
   if(action==='every'){only='';return load({action:'list',offset:0})}
   if(b.dataset.view){view=b.dataset.view;return load({action:'list',offset:0})}
   if(action==='switch')return open(!results,true);
   if(action==='previous'||action==='next'){
    offset=Math.max(0,offset+(action==='next'?8:-8));
    return load({action:'list',offset});
   }
   if(action==='place'){
    const film=b.closest('[data-video]').dataset,names=JSON.parse(film.names);
    if(!confirm('Додати це відео зі збереженими іменами до родинного альбому?'+'\n'+names.map(id=>Locale.member(id)).join(', ')))return;
    offset=0;
    return load({action,video:film.video,names});
   }
   const shown=faces.find(f=>f.id===face);
   // The second name of an import that asks for two adds the video. Its faces are then no longer here to be changed.
   const before={face,member:shown?.member||'',aside:view==='aside'};
   if(action==='teach'||action==='suggested'){
    const name=action==='teach'?item.querySelector('select').value:b.dataset.suggested;
    if(!name&&!shown?.member)return toast('Виберіть людину');
    if(!correct(shown,name))return;
    return load({action:'teach',face,member:name,offset},shown?.needsTwo?null:{...before,add:name&&!shown?.published});
   }
   if(action==='aside'&&!correct(shown,''))return;
   if(action==='aside')return load({action,face,offset},before);
   if(action==='reopen')return load({action:'teach',face,member:'',offset},before);
   if(action==='undo'){
    const {face,member,aside}=last;
    return load(aside?{action:'aside',face,offset}:{action:'teach',face,member,offset});
   }
   if(['yes','no','unsure'].includes(action))return load({action:'answer',member,face,answer:action});
   return load({action:action==='resume'?'list':action,member,on:b.dataset.on==='true',offset});
  };
  await load();
  // Every face of this video has its answer: show the names, to be corrected.
  if(only&&current===revision&&counts&&!counts.todo&&counts.named){view='named';await load()}
 }
 // For the task "People" on the Overview.
 const waits=inbox=>inbox?.videoFaces>0?`Обличчя у відео · ${inbox.videoFaces.toLocaleString(Locale.locale)}`:'';
 return {open,clear,waits};
})();
