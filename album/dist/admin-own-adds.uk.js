/* Sort imports: photos the album added by itself, because it was sure of every face on them. The list is open to look
   through, and each photo has a way back. ?own=ben#admin-held opens it for one person. Loaded before admin.js, whose $,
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
  b.innerHTML=`<div class="held-group"><p><strong>Фото, які альбом додав сам${who} · ${list.total}</strong><small>Альбом був певен щодо кожного обличчя на них. Якщо якесь фото не має бути в альбомі, поверніть його.</small></p>
   <div class="task-links">${member?'<button type="button" class="text-button" data-own-all>Показати всіх людей</button>':''}<button type="button" class="text-button" data-own-open aria-expanded="${open}">${open?'Закрити список':'Показати фото'}</button></div></div>
   ${open?(list.photos.length?`<div class="result-photos">${list.photos.map(card).join('')}</div>${pager}`:'<p class="muted">У цьому списку немає фото.</p>'):''}`;
 }
 async function read(){
  const wanted=new URLSearchParams(location.search).get('own')||'',mine=++run;
  if(wanted!==asked){asked=member=wanted;open=!!wanted;offset=0}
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
 return {
  load:read,told,
  after:(text,r)=>told(r)?text.replace(/\.?$/,'.')+told(r):text,
  others:(r,id)=>r?.others?' '+link(id,r.others):'',
  button:p=>p.added?`<p>${link(p.member,p.added)}</p>`:'',
  clear(){run++;list=null;open=false;member='';asked=null;offset=0;box()?.replaceChildren()},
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
