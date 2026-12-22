/* The signed-in Highlights panel. State belongs to this visit and to the revision we actually displayed. */
'use strict';
const HighlightEditor=(()=>{
 const base='/api/admin/highlights';
 const root=$('#admin-highlights'),screen=$('#highlight-screen'),notice=$('#highlight-note');
 const get=path=>api(base+path,undefined,tabSignal());
 const title=h=>(Locale.lang==='uk'&&h.titleUk)||h.title||h.titleUk||'Добірки';
 const audioLabel=t=>[t.title,t.artist,trackTime(t.seconds)].filter(Boolean).join(' · ');
 const labels={draft:'Чернетка',approved:'Затверджено',pending:'Неопубліковані зміни',queued:'Відео в черзі',running:'Створюємо відео',
  done:'Відео готове',failed:'Створити відео не вдалося',stale:'Відео застаріло'};
 const tag=h=>[h.pending?labels.pending:labels[h.state],labels[h.render?.state]].filter(Boolean).join(' · ');
 const audience=h=>h?.pending?'В альбомі й на телевізорі родина поки що бачить останню затверджену версію.':
  h?.state==='approved'?'Родина бачить цю добірку в альбомі й на телевізорі.':
  'Цю чернетку бачать лише адміністратори. Її немає в альбомі й на телевізорі.';
 const previous={settings:'змінено налаштування',build:'оновлено добірку',remove:'вилучено фото',replace:'замінено фото',
  pin:'закріплено фото',unpin:'відкріплено фото',cover:'змінено обкладинку',move:'переміщено фото',restore:'фото знову дозволено',
  approve:'затверджено добірку',reapprove:'затверджено нову версію',discard:'відкинуто зміни',unpublish:'приховано від родини'};
 const undoLabel=h=>['Скасувати останню зміну',previous[h.undo]].filter(Boolean).join(' · ');
 const field=(name,label,value,extra='')=>`<label>${label}<input name="${name}" value="${esc(value)}" ${extra}></label>`;
 const option=(value,label,current)=>`<option value="${esc(value)}"${value===current?' selected':''}>${esc(label)}</option>`;
 const tick=(name,label,on,value='1')=>`<label class="hl-check"><input type="checkbox" name="${name}" value="${esc(value)}"${on?' checked':''}>${esc(label)}</label>`;
 const button=(action,label,primary=false,attrs='')=>`<button type="button" class="${primary?'primary':'text-button'}" data-hl="${action}" ${attrs}>${esc(label)}</button>`;
 const back=()=>button('list','Усі добірки');
 const heading=text=>`<h3 tabindex="-1">${esc(text)}</h3>`;
 // An item of a show is a photo, or a video with the seconds it plays.
 const mark=i=>i.media==='video'?`<span class="hl-film-mark">${'Відео'+' · '+trackTime(i.seconds)}</span>`:'';
 const strip=(items,cls='hl-picks')=>`<div class="${cls}">${items.map(i=>`<figure><img src="${esc(i.thumb)}" loading="lazy" alt="${esc(fmt(i.date))}">${mark(i)}</figure>`).join('')}</div>`;
 const itemWords=(photos,videos)=>[photos||!videos?photoWord(photos):'',videos?Locale.count(videos,'video'):''].filter(Boolean).join(', ');
 let visit=0,working=false,current=null,preview=null,library=[],options=null,playlist=[],eventIds=new Set(),timer,drag;
 function message(text='',problem=false){
  notice.hidden=!text;notice.textContent=text;notice.classList.toggle('hl-error',problem);
  if(problem)notice.scrollIntoView({block:'nearest'});
 }
 function reset(){
  clearUndoToast();
  visit++;clearTimeout(timer);working=false;current=preview=options=drag=null;library=[];playlist=[];eventIds.clear();
  screen.replaceChildren();screen.removeAttribute('inert');screen.removeAttribute('aria-busy');message();
  window.HighlightPlayer?.close();
 }
 async function run(fn){
  if(working||activeTool!=='highlights')return;
  clearUndoToast();
  const session=visit;
  working=true;screen.setAttribute('aria-busy','true');screen.setAttribute('inert','');
  message();
  try{await fn(session)}
  catch(e){
   if(session!==visit||isAbortError(e))return;
   if(e.status===409&&e.body?.highlight)show(e.body.highlight);
   message(e.message,true);
  }finally{
   if(session===visit){
    working=false;screen.removeAttribute('inert');screen.removeAttribute('aria-busy');
   }
  }
 }
 function top(){
  const target=screen.querySelector('h3');
  requestAnimationFrame(()=>{if(target?.isConnected){target.focus({preventScroll:true});root.scrollIntoView({block:'start'})}});
 }
 async function load(){
  reset();
  const id=visit;
  const [list,songs]=await Promise.all([get(''),api('/api/admin/music',undefined,tabSignal())]);
  if(id!==visit)return;
  library=songs.tracks;
  listView(list.highlights);
 }
 function listView(shows){
  clearTimeout(timer);current=preview=null;
  screen.innerHTML=`<div class="hl-bar">${button('new','Нова добірка',true)}<a href="#admin-music">Музика</a></div>
   <div class="hl-list">${shows.map(h=>`<article class="hl-box">
    ${h.coverThumb?`<img class="hl-cover" src="${esc(h.coverThumb)}" loading="lazy" alt="">`:''}
    ${heading(title(h))}<p>${esc(tag(h))}</p><p>${esc(audience(h))}</p>
    <p class="muted">${itemWords(h.itemCount-(h.videos||0),h.videos)} · ${trackTime(h.summary?.seconds||0)}</p>
    <p class="muted">${esc(h.tracks.map(id=>library.find(t=>t.id===id)?.title).filter(Boolean).join(' · ')||'Без музики')}</p>
    ${button('open','Відкрити добірку',false,'data-id="'+esc(h.id)+'"')}</article>`).join('')}</div>
    ${shows.length?'':'<p>Виберіть людей або тварин, дати й музику. В альбомі та на телевізорі видно лише затверджені добірки.</p>'}`;
 }
 function fitLength(form){
  const {minutes,fitMusic}=form.elements;
  if(fitMusic.checked&&!minutes.validity.valid)minutes.value=minutes.defaultValue;
  minutes.disabled=fitMusic.checked;
 }
 function trackSelection(){
  const box=$('#hl-tracks');
  box.innerHTML=playlist.map((id,i)=>`<li><span>${esc(audioLabel(library.find(t=>t.id===id)))}</span>
   ${button('earlier','Перемістити вище',false,'data-index="'+i+'"'+(!i?' disabled':''))}
   ${button('later','Перемістити нижче',false,'data-index="'+i+'"'+(i===playlist.length-1?' disabled':''))}
   ${button('drop','Вилучити композицію',false,'data-index="'+i+'"')}</li>`).join('');
  const input=$('#hl-form').elements.fitMusic;
  if(!playlist.length)input.checked=false;
  input.disabled=!playlist.length;
  fitLength(input.form);
  $('#hl-total').textContent=playlist.length?'Тривалість музики'+' · '+trackTime(playlist.reduce((a,id)=>a+library.find(t=>t.id===id).seconds,0)):'';
  if(library.length)$('#hl-add-track').disabled=playlist.length>=10;
 }
 const occasions=[['','Будь-яка нагода'],['newyear','Новий рік'],['christmas','Різдвяне'],['holidays','Новий рік і Різдво'],
  ['birthday','День народження'],['trips','Поїздки'],['events','Лише вибрані події']];
 function events(){
  const form=$('#hl-form'),q=form.elements.search.value.toLocaleLowerCase().trim();
  const rows=options.events.filter(e=>eventIds.has(e.id)||((!form.elements.from.value||e.end>=form.elements.from.value)&&
   (!form.elements.to.value||e.start<=form.elements.to.value)&&[e.title,e.titleUk,e.start].join(' ').toLocaleLowerCase().includes(q)));
  $('#hl-event-count').textContent=String(eventIds.size);
  $('#hl-events').innerHTML=rows.map(e=>tick('event',[fmt(e.start),title(e),itemWords(e.photos,e.videos)].filter(Boolean).join(' · '),eventIds.has(e.id),e.id)).join('')||'<p>Відповідних подій немає</p>';
 }
 function editor(h){
  clearTimeout(timer);
  const x=h||{people:[],minutes:3,secondsPerPhoto:5,ageCaptions:true,zoom:true,yearCards:true,tracks:[],events:[]};
  eventIds=new Set(x.events.filter(id=>options.events.some(e=>e.id===id)));
  playlist=x.tracks.filter(id=>library.some(t=>t.id===id));
  screen.innerHTML=`<div class="hl-bar">${heading(h?'Редагувати добірку':'Нова добірка')}${button('cancel-edit','Скасувати')}</div>
   <p class="hl-audience">${esc(audience(h))}</p>
   <form id="hl-form">
    <fieldset class="hl-box"><legend>Люди й тварини</legend>
     <div class="hl-choices">${options.people.map(m=>tick('person',m.name,x.people.includes(m.id),m.id)).join('')}</div>
     <label>На кожному фото<select name="together">${option('any','Хтось із них',x.together?'all':'any')}${option('all','Усі разом',x.together?'all':'any')}</select></label>
    </fieldset>
    <fieldset class="hl-box"><legend>Дати й нагоди</legend>
     <div class="hl-grid">${field('from','З дати',x.from||'','type="date"')}${field('to','До дати',x.to||'','type="date"')}
     <label>Нагода<select name="occasion">${occasions.map(([v,l])=>option(v,l,x.occasion)).join('')}</select></label></div>
     <p class="muted">Залиште дати порожніми, щоб охопити весь альбом. Для дня народження виберіть одну людину з датою народження в розділі «Родина».</p>
     <details id="hl-include" ${x.events.length||x.occasion==='events'?'open':''}><summary>Додати події · <span id="hl-event-count"></span></summary>
      <label>Знайти події<input type="search" name="search"></label><div id="hl-events"></div></details>
    </fieldset>
    <fieldset class="hl-box"><legend>Музика</legend>
     ${library.length?`<div class="hl-bar"><label>Виберіть композицію<select name="song">${library.map(t=>option(t.id,audioLabel(t))).join('')}</select></label>
      ${button('add-track','Додати до списку',false,'id="hl-add-track"')}</div>`:'<p class="muted">Додайте композиції в розділі «Музика», а потім відредагуйте добірку, щоб їх вибрати.</p>'}
     <ol id="hl-tracks"></ol><p id="hl-total"></p>
     <label>Коли музика закінчиться<select name="musicEnd">${option('loop','Повторювати музику',x.musicEnd)}${option('once','Відтворити один раз, далі тиша',x.musicEnd)}</select></label>
    </fieldset>
    <fieldset class="hl-box"><legend>Тривалість і відтворення</legend>
     <div class="hl-grid">${field('minutes','Хвилини',x.minutes,'type="number" min="0.5" max="60" step="any" required')}
      ${field('secondsPerPhoto','Секунд на фото',x.secondsPerPhoto,'type="number" min="2" max="20" required')}</div>
     <div class="hl-choices">${tick('fitMusic','Підігнати під музику',x.fitMusic)}${tick('ageCaptions','Показувати вік',x.ageCaptions)}
      ${tick('zoom','Повільне наближення',x.zoom)}${tick('yearCards','Картки з роками',x.yearCards)}</div>
     <p class="muted">Відео триває до 10 секунд, без власного звуку, якщо в добірці є музика.</p>
    </fieldset>
    <div class="hl-box hl-grid">${field('title','Назва англійською',x.title||'','maxlength="120"')}
     ${field('titleUk','Назва українською',x.titleUk||'','maxlength="120"')}</div>
    <div class="hl-bar"><button class="primary" type="submit">${h?'Зберегти зміни':'Створити добірку'}</button>${button('cancel-edit','Скасувати')}</div>
   </form>`;
  trackSelection();events();top();
 }
 function settings(form){
  const f=form.elements,values=new FormData(form);
  return {people:values.getAll('person'),together:f.together.value==='all',from:f.from.value,to:f.to.value,
   occasion:f.occasion.value,events:Array.from(eventIds),title:f.title.value.trim(),titleUk:f.titleUk.value.trim(),
   tracks:playlist,minutes:Number(f.minutes.value),secondsPerPhoto:Number(f.secondsPerPhoto.value),fitMusic:f.fitMusic.checked,
   musicEnd:f.musicEnd.value,zoom:f.zoom.checked,ageCaptions:f.ageCaptions.checked,yearCards:f.yearCards.checked};
 }

 function summary(h){
  const s=h.summary;
  if(h.fitMusic&&s.found&&!s.used&&s.musicSeconds<h.timing.title+h.timing.end+(h.yearCards?h.timing.year:0)+h.timing.photo){
   return `<div class="hl-box hl-result">
    <strong>Музика закоротка навіть для першого фото</strong>
    <p>Тривалість музики · ${trackTime(s.musicSeconds)}</p>
    <p>Додайте довшу композицію або вимкніть припасування до музики в редакторі.</p></div>`;
  }
  const verdict={none:'Відповідних фото немає',few:'Фото менше, ніж заплановано',many:'Вибрано найкращі фото',ok:'Фото достатньо'};
  return `<div class="hl-box hl-result">
   <strong>${verdict[s.verdict]}</strong>
   <p>Знайдено · ${s.found} · Вибрано · ${s.used} / ${s.needed} · Тривалість показу · ${trackTime(s.seconds)}</p>
   ${s.verdict==='few'||s.verdict==='none'?'<p>Скоротіть показ, збільште час на фото, розширте період або зменште кількість умов.</p>':''}
   ${s.musicSeconds?`<p>Тривалість музики · ${trackTime(s.musicSeconds)} · ${h.musicEnd==='loop'?'Повторювати музику':'Відтворити один раз, далі тиша'}</p>
   ${Math.abs(s.musicSeconds-s.seconds)>=1?'<p>Тривалість різна. У налаштуваннях добірки можна повторювати музику, програти її раз, підігнати показ під музику або змінити композиції.</p>':''}`:''}
   </div>`;
 }
 function itemCard(item,i,coverId,count){
  const cover=coverId===item.photo;
  return `<article class="hl-box hl-item" data-pos="${i}" draggable="true">
   <button class="hl-image" type="button" data-hl="play-item" aria-label="${item.media?'Дивитися з цього відео':'Дивитися з цього фото'}"><img src="${esc(item.thumb)}" draggable="false" loading="lazy" alt="">${mark(item)}</button>
   <p class="muted">${i+1} · ${esc([fmt(item.date),Locale.content(item.place||'')].filter(Boolean).join(' · '))}</p>
   <div class="hl-controls">
    ${button('choices','Замінити')}${button(item.pinned?'unpin':'pin',item.pinned?'Відкріпити':'Закріпити')}
    ${button('cover',cover?'Обкладинка':'Зробити обкладинкою',false,cover?'disabled':'')}
    ${button('remove','Вилучити')}</div>
   <div class="hl-controls">${button('left','←',false,'aria-label="Перемістити раніше"'+(!i?' disabled':''))}
    ${button('right','→',false,'aria-label="Перемістити пізніше"'+(i===count-1?' disabled':''))}</div>
   <div class="hl-other" hidden></div></article>`;
 }
 // While a video is made: which stage, how far, and about how long is left (from the progress seen on this page,
 // so the album computer's clock does not matter).
 let pace=null;
 function stageText(r){
  if(r.state==='queued')return 'Очікує початку';
  if(r.stage==='photos')return r.steps?`Готуємо фото · ${Number(r.step)||0}/${Number(r.steps)}`:'Готуємо фото';
  return {waiting:'Чекаємо, поки додаються нові фото й відео',video:'Створюємо відео',music:'Додаємо музику',finish:'Завершуємо файл'}[r.stage]||'';
 }
 function timeLeft(r){
  const p=Number(r.progress)||0,now=Date.now();
  if(!pace||pace.started!==r.started||p<pace.p)pace={started:r.started,t:now,p};
  const gained=p-pace.p,spent=(now-pace.t)/1000;
  if(gained<0.02||spent<5)return '';
  const left=spent*(1-p)/gained;
  return left<60?'Залишилося менше хвилини':'Приблизно '+Math.max(1,Math.round(left/60))+' хв залишилося';
 }
 function exportProgress(r){
  return `<span class="hl-stage">${esc(stageText(r))}</span><progress max="1" value="${Number(r.progress)||0}"></progress>
     <span class="hl-percent">${Math.round((r.progress||0)*100)}%</span><span class="hl-left muted">${esc(timeLeft(r))}</span>`;
 }
 function exportSection(h){
  const render=h.render||{},busy=['running','queued'].includes(render.state);
  const eligible=h.state==='approved'&&!h.pending&&!h.rebuild&&h.items.length;
  return `<section class="hl-box" id="hl-export"><h4>Відео</h4>
   ${!busy&&!eligible?'<p class="muted">Щоб створити відео, затвердьте поточну добірку.</p>':''}
   ${render.state==='failed'&&render.error?`<p class="hl-error" role="status">${esc(Locale.error(render.error))}</p>`:''}
   ${render.state==='stale'?'<p class="hl-error" role="status">Фото цієї добірки змінилися під час або після створення відео, наприклад фото приховали чи вибір знову затвердили. Створіть відео ще раз.</p>':''}
   ${render.state==='done'&&render.skipped?`<p class="muted" role="status">${Number(render.skipped)===1?'1 фото не вдалося прочитати, тож його немає у відео.':Number(render.skipped)+' фото не вдалося прочитати, тож їх немає у відео.'}</p>`:''}
   <div class="hl-bar">${labels[render.state]?`<strong>${labels[render.state]}</strong>`:''}
    ${busy?`${exportProgress(render)}${button('stop','Зупинити експорт')}`:
     `<label>Роздільна здатність<select id="hl-resolution">${option('1080p','1080p',render.quality)}${option('4k','4K',render.quality)}</select></label>
     ${button('render','Створити відео',false,eligible?'':'disabled')}
     ${render.download?`<a href="${base}/${encodeURIComponent(h.id)}/video" download>Завантажити відео</a>`:''}
     ${render.state==='done'&&render.download&&h.state==='approved'?'<p class="muted hl-ready">Відео готове: завантажте його або перегляньте добірку на телевізорі.</p>':''}
     ${render.bytes||render.state==='done'||render.state==='stale'?button('delete-video','Видалити відео'):''}`}
   </div>${busy?'':'<p class="muted">Для 4K потрібно близько 2 ГБ вільної пам’яті на комп’ютері з альбомом.</p>'}</section>`;
 }
 function poll(h){
  clearTimeout(timer);
  if(!['running','queued'].includes(h.render?.state))return;
  const id=visit;
  timer=setTimeout(async()=>{
   if(id!==visit||h!==current||!$('#hl-export'))return;
   if(working){poll(h);return}
   try{
    const next=await get('/'+h.id);
    if(id!==visit||h!==current||!$('#hl-export'))return;
    if(next.revision!==h.revision){message('Добірка змінилася. Відкрийте її знову, щоб побачити останню версію.',true);return}
    if(working){poll(h);return}
    const sameState=h.render.state===next.render.state;
    h.render=next.render;
    if(sameState){
     // Keep the focused Stop button in place while the progress changes.
     const r=h.render;
     $('#hl-export progress').value=Number(r.progress)||0;
     $('#hl-export .hl-percent').textContent=Math.round((r.progress||0)*100)+'%';
     $('#hl-export .hl-stage').textContent=stageText(r);
     $('#hl-export .hl-left').textContent=timeLeft(r);
    }else{
     if(next.render.state==='done')toast('Відео готове');
     if(next.render.state==='failed')toast('Створити відео не вдалося');
     $('#hl-status').textContent=tag(h);
     $('#hl-export').outerHTML=exportSection(h);
    }
    poll(h);
   }catch(e){if(id===visit&&!isAbortError(e)){message(e.message,true);poll(h)}}
  },2500);
 }
 function show(h){
  current=h;preview=null;
  const cover=h.items.some(p=>p.photo===h.cover)?h.cover:h.items[0]?.photo;
  screen.innerHTML=`<div class="hl-bar">${back()}${button('edit','Редагувати добірку')}${button('delete','Видалити добірку')}</div>
    ${heading(title(h))}
    <div class="hl-visibility">
     <p id="hl-status" role="status">${tag(h)}</p>
     <p class="hl-audience">${esc(audience(h))}</p>
     <div class="hl-bar">
      ${h.state==='draft'||h.pending?button('approve','Затвердити для альбому й телевізора',true,h.rebuild||!h.items.length?'disabled':''):''}
      ${h.state==='approved'?button('unpublish','Приховати від родини'):''}
      ${button('undo',undoLabel(h),false,h.undo?'':'disabled')}
     </div>
     ${h.undo?'':'<p class="muted">Ви зможете скасувати наступну зміну цієї добірки.</p>'}
    </div>
    ${h.rebuild?'<p>Налаштування змінилися. Оновіть добірку перед затвердженням.</p>':summary(h)}
    <div class="hl-bar">
     ${button('play','Дивитися',false,h.items.length?'':'disabled')}${button('refresh','Оновити добірку',h.rebuild)}
     ${h.pending?button('discard','Відкинути зміни'):''}
    </div>
    <div id="hl-proposal"></div>
    ${exportSection(h)}
    <p>Перетягуйте фото або змінюйте порядок стрілками. Закріпіть фото, щоб зберегти його під час оновлення.</p>
    <div class="hl-list hl-film">${h.items.map((item,i)=>itemCard(item,i,cover,h.items.length)).join('')}</div>
    ${h.excluded?.length?`<p>Вилучено · ${h.excluded.length} ${button('restore','Дозволити останнє вилучене фото під час оновлення')}</p>`:''}`;
  poll(h);
 }
 function showPreview(result){
  preview=result;
  const added=new Set(result.diff.added),removed=new Set(result.diff.removed);
  $('#hl-proposal').innerHTML=`<div class="hl-box">${heading('Перевірте нову добірку')}${summary(result.proposal)}
   <h4>Додано · ${added.size}</h4>${strip(result.proposal.items.filter(p=>added.has(p.photo)))}
   <h4>Вилучено · ${removed.size}</h4>${strip(current.items.filter(p=>removed.has(p.photo)))}
   <p>Новий порядок відповідає датам фото. Перевірте добірку перед застосуванням.</p>
   ${strip(result.proposal.items)}
   <div class="hl-bar">${button('apply','Застосувати добірку',true)}${button('cancel-preview','Скасувати')}</div></div>`;
  $('#hl-proposal').scrollIntoView({block:'nearest'});
 }
 async function write(id,tail,body={},keepPosition=false){
  const h=current;
  const reply=await api(base+'/'+h.id+tail,{...body,revision:h.revision});
  if(visit!==id||h!==current)return;
  if(tail==='/delete'){const list=await get('');if(visit===id){listView(list.highlights);top()}return}
  if(body.preview){showPreview(reply);return}
  const next=reply.id?reply:await get('/'+h.id);
  if(visit!==id||h!==current)return;
  show(next);
  if(tail==='/undo')toast('Зміну скасовано');
  else if(tail.startsWith('/render'))toast(tail==='/render'?'Відео створюється':'Зміни збережено');
  else if(next.undo&&next.revision!==h.revision)toast(tail==='/unpublish'?'Приховано від родини':'Зміни збережено',undoLabel(next),()=>{
   if(visit===id&&current===next&&!$('#hl-form'))run(session=>undo(session,next));
  });
  else toast('Зміни збережено');
  if(!keepPosition)top();
 }
 async function undo(id,h){
  const hint={unpublish:'Родина знову побачить останню затверджену версію в альбомі й на телевізорі.',
   approve:'Добірка стане приватною чернеткою й зникне з альбому та телевізора.',
   reapprove:'В альбомі й на телевізорі з’явиться попередня затверджена версія.'}[h.undo];
  if(hint&&!await askAdmin('highlights',title(h),undoLabel(h),hint))return;
  if(id===visit&&current===h)return write(id,'/undo');
 }
 async function act(id,b){
  const action=b.dataset.hl;
  if(action==='list'||(action==='cancel-edit'&&!current)){
   const list=await get('');
   if(visit===id){listView(list.highlights);top()}
   return;
  }
  if(action==='new'||action==='edit'){
   if(!options){
    const result=await get('/options');
    if(visit!==id)return;
    options=result;
   }
   editor(current);return;
  }
  if(action==='open'){
   const [result,opts]=await Promise.all([get('/'+b.dataset.id),options||get('/options')]);
   if(visit===id){options=opts;show(result);top()}
   return;
  }
  if(['add-track','earlier','later','drop'].includes(action)){
   const n=Number(b.dataset.index);
   if(action==='add-track')playlist.push($('#hl-form').elements.song.value);
   else if(action==='drop')playlist.splice(n,1);
   else playlist.splice(n+(action==='earlier'?-1:1),0,playlist.splice(n,1)[0]);
   trackSelection();return;
  }
  const h=current,card=b.closest('[data-pos]'),index=Number(card?.dataset.pos),item=h?.items[index];
  if(!h)return;
  if(action==='cancel-edit'){show(h);top();return}
  if(action==='refresh')return write(id,'/build',{preview:true});
  if(action==='cancel-preview'){preview=null;$('#hl-proposal').replaceChildren();return}
  if(action==='apply')return write(id,'/build',{ticket:preview.ticket});
  if(action==='approve')return write(id,'/approve');
  if(action==='undo')return undo(id,h);
  if(action==='unpublish'){
   const hint='Добірка одразу зникне з альбому й телевізора. Готове відео залишиться доступним адміністраторам.';
   if(await askAdmin('highlights',title(h),b.textContent,hint)&&id===visit&&current===h)return write(id,'/unpublish');
   return;
  }
  if(action==='render'){b.disabled=true;b.textContent='Починаємо…';pace=null;return write(id,'/render',{quality:$('#hl-resolution').value},true)}
  if(action==='stop')return write(id,'/render/stop',{},true);
  if(action==='delete'||action==='discard'||action==='delete-video'){
   const hint=action==='discard'?'Остання затверджена версія замінить ці зміни.':
    action==='delete'?'Добірку та її відео буде видалено. Фото й музика залишаться.':'Добірка та її фото залишаться.';
   if(await askAdmin('highlights',title(h),b.textContent,hint,{danger:true})&&id===visit)
    return write(id,action==='delete-video'?'/render/delete':'/'+action);
   return;
  }
  if(action==='play'||action==='play-item'){
   window.HighlightPlayer.open(h,{admin:true,tracks:library,start:item?.photo,member:key=>options.people.find(p=>p.id===key)?.name||''});
   return;
  }
  if(action==='restore')return write(id,'/items',{action,photo:h.excluded[h.excluded.length-1]},true);
  if(!item)return;
  if(action==='choices'){
   const box=card.querySelector('.hl-other');
   if(!box.hidden){box.hidden=true;return}
   const data=await get('/'+h.id+'/alternatives?limit=5&photo='+encodeURIComponent(item.photo));
   if(id!==visit||!card.isConnected)return;
   box.innerHTML=data.alternatives.map(p=>`<button type="button" data-hl="replace" data-with="${esc(p.photo)}">
    <img alt="" src="${esc(p.thumb)}">${esc(fmt(p.date)||'Замінити')}${mark(p)}</button>`).join('')||'<p>Інших варіантів у цій події чи році немає.</p>';
   box.hidden=false;box.scrollIntoView({block:'nearest'});return;
  }
  if(action==='left'||action==='right')return write(id,'/items',{action:'move',photo:item.photo,to:index+(action==='left'?-1:1)},true);
  return write(id,'/items',{action,photo:item.photo,with:b.dataset.with},true);
 }
 screen.addEventListener('submit',e=>{
  e.preventDefault();
  const body=settings(e.target);
  run(async id=>{
   if(current)return write(id,'',body);
   const h=await api(base,body);
   if(id===visit){show(h);top()}
  });
 });
 screen.addEventListener('input',e=>{
  const f=e.target;
  if(f.name==='fitMusic')fitLength(f.form);
  if(f.name==='occasion'&&f.value==='events')$('#hl-include').open=true;
  if(['from','to','search'].includes(f.name))events();
  if(f.name==='event'){
   if(f.checked)eventIds.add(f.value);else eventIds.delete(f.value);
   $('#hl-event-count').textContent=String(eventIds.size);
  }
 });
 screen.addEventListener('click',e=>{
  const b=e.target.closest('[data-hl]');
  if(b)run(id=>act(id,b));
 });
 screen.addEventListener('dragstart',e=>{
  const row=e.target.closest('[data-pos]');
  if(!row||working)return;
  drag=current.items[Number(row.dataset.pos)].photo;
  e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','photo');
 });
 screen.addEventListener('dragover',e=>{if(drag&&e.target.closest('[data-pos]'))e.preventDefault()});
 screen.addEventListener('drop',e=>{
  const row=e.target.closest('[data-pos]'),photo=drag;
  if(!row||!photo)return;
  e.preventDefault();drag=null;
  run(id=>write(id,'/items',{action:'move',photo,to:Number(row.dataset.pos)},true));
 });
 screen.addEventListener('dragend',()=>{drag=null});
 return {reset,load};
})();
