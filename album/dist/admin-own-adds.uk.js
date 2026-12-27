/* Sort imports: photos the album added by itself, because it was sure of somebody in the family on them. The list is open to look
   through, and each photo has a way back. ?own=ben#admin-held opens it for one person, ?own=-#admin-held for all. The
   overview says once whom the album has learned (the first time, nothing moves before that is read), and Automatic naming how far each person is and
   which names of the photo library look like a mistake. Loaded before admin.js, whose $,
   api, esc, toast, heldRun, load and resultPhotoLabel it uses once the page runs. */
const OwnAdds=(()=>{
 'use strict';
 const url='/api/admin/people/auto-name/';
 let list=null,open=false,member='',asked=null,offset=0,run=0;
 const box=()=>$('#held-own');
 const link=(id,n)=>`<a href="?own=${encodeURIComponent(id)}#admin-held">${'Фото, які альбом додав через це ім’я'} · ${Number(n)}</a>`;
 function card(p){
  const label=esc(resultPhotoLabel(p));
  return `<article data-own-photo="${esc(p.photo)}"><button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(p.thumb)}" data-full="${esc(p.full)}" loading="lazy" alt="${label}"></button>
   <small>${label}</small>${p.eventTitle?`<small>${esc(Locale.content(p.eventTitle))}</small>`:''}<small>${p.names.map(id=>esc(Locale.member(id))).join(', ')||'Імен не залишилося'}</small>
   ${p.canReturn?'<button type="button" class="text-button" data-own-back>Повернути до розбору імпорту</button>':'<small>Відтоді хтось уже працював із цим фото. Воно лишається в альбомі.</small>'}</article>`;
 }
 function draw(){
  const b=box();
  b.hidden=!list||!list.total&&!member;
  if(b.hidden){b.replaceChildren();return}
  const end=list.offset+list.photos.length,who=member?` · ${esc(Locale.member(member))}`:'';
  const pager=list.total>list.limit?`<div class="result-links"><button type="button" class="text-button" data-own-page="${list.offset-list.limit}" ${list.offset?'':'disabled'}>Попередня сторінка</button><span>${list.offset+1}–${end} / ${list.total}</span><button type="button" class="text-button" data-own-page="${end}" ${end<list.total?'':'disabled'}>Наступна сторінка</button></div>`:'';
  b.innerHTML=`<div class="held-group"><p><strong>Фото, які альбом додав сам${who} · ${list.total}</strong><small>На кожному з них альбом певно впізнав когось із родини. Поруч можуть бути й інші люди. Якщо якесь фото не має бути в альбомі, поверніть його.</small></p>
   <div class="task-links">${member?'<button type="button" class="text-button" data-own-all>Показати всіх людей</button>':''}<button type="button" class="text-button" data-own-open aria-expanded="${open}">${open?'Закрити список':'Показати фото'}</button></div></div>
   ${open?(list.photos.length?`<div class="result-photos">${list.photos.map(card).join('')}</div>${pager}`:'<p class="muted">У цьому списку немає фото.</p>'):''}`;
 }
 async function read(){
  const wanted=new URLSearchParams(location.search).get('own')||'',mine=++run;
  if(wanted!==asked){asked=wanted;member=wanted==='-'?'':wanted;open=!!wanted;offset=0}
  let answer=null;
  try{answer=await api(`${url}added?member=${encodeURIComponent(member)}&offset=${offset}`)}
  catch(err){
   // An album without uploads has no such list. A name from an old link may be gone.
   if(![400,404,409].includes(err.status))throw err;
   if(member&&err.status===404){member='';open=false;return read()}
  }
  if(mine!==run)return;
  if(answer&&!answer.photos.length&&answer.total&&offset){offset=Math.floor((answer.total-1)/answer.limit)*answer.limit;return read()}
  list=answer;draw();
 }
 /* What happened to the photo after "This isn't Ben", as sentences. */
 const told=r=>(r?.sentBack?' '+'Фото знову чекає в розділі «Розібрати імпорт».':'')+(r?.stayed?' '+'Хтось уже працював із цим фото, тому воно лишається в альбомі.':'');
 /* The first line after the album has passed its own test on a person. It stays until an administrator has read it. */
 const newsBox=()=>$('#own-news');
 let asking=false;    // the questions about names are open on the overview
 async function news(version,ask=false){
  let answer=null;
  try{answer=await api(url+'added',undefined,tabSignal())}catch{/* No uploads, a lock after a restore or no connection: nothing to tell. */}
  if(version!==navigation)return;
  const b=newsBox(),who=answer?.news||[],unsure=Number(answer?.doubts)||0;
  asking=ask&&unsure>0;b.hidden=!who.length&&!unsure;
  b.onclick=ev=>{
   const button=ev.target.closest('[data-own-seen],[data-own-ask],[data-name-says]');
   if(button)return button.dataset.ownSeen!==undefined?seen(button):button.dataset.ownAsk!==undefined?questions(button):reply(button);
  };
  b.innerHTML=(!unsure?'':heading(unsure)+(asking?note+`<div class="autoname-recent doubtful-names">${(autoNameState?.people||[]).map(cards).join('')}</div>`
   :`<p>${'Ваші відповіді допоможуть альбому навчитися впізнавати вашу родину.'}</p><div class="training-card-actions"><button type="button" class="text-button" data-own-ask>Відповісти на запитання</button></div>`))+(!who.length?'':`<p><strong>${'Альбом навчився впізнавати цих людей за іменами з вашої фототеки'} · ${who.map(id=>esc(Locale.member(id))).join(', ')}</strong></p>
   <p>${answer.started?'Тепер фото, що чекає, потрапляє в альбом саме, якщо альбом певно впізнав на ньому когось із цих людей, навіть коли поруч є хтось незнайомий. Кожне таке фото можна повернути.':'Коли ви натиснете «Зрозуміло», фото, що чекають, потраплятимуть в альбом самі, якщо альбом певно впізнав на них когось із цих людей, навіть коли поруч є хтось незнайомий. Кожне таке фото можна повернути. Доти нічого не зміниться.'}</p>
   ${answer.total?`<div class="task-links"><a href="?own=-#admin-held">${'Фото, які альбом додав сам'} · ${Number(answer.total)}</a></div>`:''}<div class="training-card-actions"><button type="button" class="text-button" data-own-seen="${esc(who.join(' '))}">Зрозуміло</button></div>`);
 }
 async function questions(button){
  button.disabled=true;await loadAutoName();
  if(autoNameState?.people?.some(p=>p.doubts?.total))return news(navigation,true);
  button.disabled=false;toast($('#training-error').textContent||'Альбом змінився. Показано актуальний список.');
 }
 /* An answer on the overview. The error of the other page is not visible here. */
 async function reply(button){
  await answer(button);
  const error=$('#training-error').textContent;if(error)return toast(error);
  if(asking)await news(navigation,true);
  newsBox().querySelector('[data-name-says]')?.focus();
 }
 async function seen(button){
  button.disabled=true;
  try{await api(url+'seen',{members:button.dataset.ownSeen.split(' ')});await news(navigation,asking)}
  catch(err){button.disabled=false;toast(err.message)}
 }
 /* Why somebody still waits, when the family is tested together (recognition/shared_exam.py). Not used before that exam is. */
 function reason(e,member){
  const count=(n,needed)=>` ${Number(n)} / ${Number(needed)}.`;
  if(e.why==='few')return 'Альбому потрібно ще більше фото цієї людини з різних подій. Події, у яких він її вже впізнав:'+count(e.checked,e.own);
  if(e.why==='confused')return e.mixed?.length?'Альбом ще плутає цих людей, тому й далі питатиме вас про них:'+` ${[member,...e.mixed].map(id=>esc(Locale.member(id))).join(', ')}.`
   :'Альбом ще плутає цю людину з іншою, тому й далі питатиме вас.';
  if(e.why==='alone')return 'Альбому потрібні фото щонайменше ще двох людей із родини. Лише тоді він побачить, чи не плутає людей.';
  return 'Альбом уже досить добре впізнає цю людину. Щоб додавати фото самостійно, йому потрібно більше фото всієї родини. Події, у яких він уже когось упізнав:'+count(e.family,e.familyNeeds);
 }
 /* "Is this really Ben?": a name of the photo library that looks like a mistake. The names stay in the form in which they were
    written, because the album cannot inflect them. */
 const heading=n=>`<p><strong>${'Імена у вашій фототеці, які можуть бути неправильними'} · ${Number(n)}</strong></p>`;
 const note=`<p class="muted">${'Якщо ви не певні, залиште запитання без відповіді. Після «Ні» альбом більше не вчитиметься на цьому фото. Ім’я у вашій фототеці залишиться: змініть його там та імпортуйте фото знову.'}</p>`;
 const doubts=p=>p.doubts?.photos?.length?`<section>${heading(p.doubts.total)}${note}<div class="autoname-recent doubtful-names">${cards(p)}</div></section>`:'';
 function cards(p){
  const who=esc(Locale.member(p.member));
  return (p.doubts?.photos||[]).map(d=>{
    const label=esc(resultPhotoLabel(d)),say=(answer,text)=>`<button type="button" class="text-button" data-name-says="${answer}" data-face="${esc(d.face)}" data-photo="${esc(d.photo)}" data-member="${esc(p.member)}">${text} ${who}</button>`;
    return `<div class="autoname-face doubtful-name"><button type="button" class="result-photo" data-open-full aria-label="${label}"><img src="${esc(d.crop)}" data-full="/api/admin/media/${esc(d.photo)}/full" alt="${'Обличчя для перевірки'}"></button>
     <div><strong>${'Це справді'} ${who}?</strong><p>${'У вашій фототеці вказано:'} ${who}. ${'Альбому здається, що це:'} ${esc(Locale.member(d.looksLike))}.</p><small>${label}${d.eventTitle?` · ${esc(Locale.content(d.eventTitle))}`:''}</small>
     <div class="training-card-actions">${say('yes','Так, це')}${say('no','Ні, це не')}</div></div></div>`}).join('');
 }
 async function answer(button){
  const {nameSays:says,face,photo,member}=button.dataset;
  if(button.disabled)return;
  for(const b of button.parentElement.children)b.disabled=true;
  try{
   await autoNameWrite(`name-label:${member}:${face}`,url+'label',{member,face,photo,answer:says,revision:autoNameState?.revision??''},async()=>{
    toast(says==='yes'?'Дякуємо. Ім’я залишається, і альбом далі вчиться на цьому фото.':'Альбом більше не вчиться на цьому фото.');
    await loadAutoName();
   });
  }finally{for(const b of button.parentElement?.children||[])b.disabled=false}
 }
 /* How far the test on the names of the photo library is. The numbers are those of recognition/library_exam.py. */
 function exam(p){
  const e=p.library?.exam,state=p.library?.state,known=state==='passed'&&p.library.allowed;
  if(!e||!e.checked&&!known||['paused','off'].includes(state))return '';
  const born=p.birthday===false?`<p>${'Для цієї людини не вказано день народження, тому альбом порівнює лише фото, зняті з різницею не більше року.'}</p><div class="task-links"><a href="#admin-members">${'Додати день народження в розділі «Родина»'}</a></div>`:'';
  if(known)return born;
  if(e.why)return `<p>${reason(e,p.member)}</p>${born}`;
  if(e.enough)return `<p>${'Альбом перевірив себе на іменах із вашої фототеки й зробив забагато помилок щодо цієї людини. Можливо, деякі з цих імен неправильні. Нові фото й далі чекають на вас.'}</p>${born}`;
  return `<p>${'Альбом ще вчиться впізнавати цю людину за іменами з вашої фототеки. Для цього потрібні фото з багатьох різних подій, тож що більше фото, то краще.'}</p>
   <ul class="muted">
   <li>${'Події, у яких альбом упізнав цю людину'} · ${Number(e.checked)} (${'потрібно близько 150'})</li>
   <li>${'Події з іншими людьми для порівняння'} · ${Number(e.others)} (${'потрібно близько 600'})</li>
   <li>${'Інші люди, у яких таких подій щонайменше 20'} · ${Number(e.otherPeople)} (${'потрібно 3'})</li></ul>${born}`;
 }
 return {
  load:read,told,news,exam,doubts,answer,
  after:(text,r)=>told(r)?text.replace(/\.?$/,'.')+told(r):text,
  others:(r,id)=>r?.others?' '+link(id,r.others):'',
  button:p=>p.added?`<div class="task-links">${link(p.member,p.added)}</div>`:'',
  clear(){run++;const n=newsBox();if(n){n.hidden=true;n.replaceChildren()}list=null;open=false;member='';asked=null;offset=0;box()?.replaceChildren()},
  async click(ev){
   if(ev.target.closest('[data-own-open]')){open=!open;return draw()}
   if(ev.target.closest('[data-own-all]')){member='';offset=0;return heldRun(read)}
   const page=ev.target.closest('[data-own-page]'),back=ev.target.closest('[data-own-back]');
   if(page){offset=Math.max(0,Number(page.dataset.ownPage));return heldRun(read)}
   if(back)return heldRun(async()=>{
    const r=await api(url+'back',{photo:back.closest('[data-own-photo]').dataset.ownPhoto});
    toast(told(r).trim());await load();
   });
  }
 };
})();
