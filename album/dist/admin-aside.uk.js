/* Hidden photos and videos: what was set aside in Sort imports. How much space it takes, back to waiting, or deleted for
   good. Loaded before admin.js and uses its page state when called. */
const AdminAside=(()=>{
 'use strict';
 let data=null,open=false,kind='',ticked=new Set(),asked=0;
 // Its place is above the hidden photos. The script makes it, because admin.html is at its size limit.
 function box(){
  const made=$('#admin-aside');
  if(made)return made;
  const node=document.createElement('section');
  node.id='admin-aside';node.hidden=true;
  $('#admin-pending').after(node);
  return node;
 }
 const day=seconds=>fmt(new Date(seconds*1000).toISOString());
 const count=name=>data.totals[name].count,space=name=>size(data.totals[name].bytes);
 const lines=()=>[count('video')?`Відео: ${count('video')} · ${space('video')}`:'',count('photo')?`Фото: ${count('photo')} · ${space('photo')}`:''].filter(Boolean).join('. ');
 function card(item){
  const video=data.kind==='video',on=ticked.has(item.id);
  return `<article class="held-small${on?' picked':''}" data-aside="${esc(item.id)}"><label><input type="checkbox" data-aside-tick ${on?'checked':''} aria-label="${video?'Вибрати це відео,':'Вибрати фото,'} ${esc(fmt(item.date))}"><img loading="lazy" decoding="async" src="${esc(item.thumb)}" alt=""></label>
   ${video?`<button type="button" class="text-button" data-aside-play>Відтворити · ${AlbumVideo.clock(item.seconds)}</button>`:`<a class="text-button" href="${esc(item.full)}" target="_blank" rel="noopener">Відкрити в повному розмірі</a>`}
   <small>${esc(fmt(item.date))||'Без дати зйомки'} · ${size(item.bytes)}</small>${item.private?'<small>Може бути приватним</small>':''}${item.until?`<small>Видалиться саме ${esc(day(item.until))}</small>`:''}</article>`;
 }
 function draw(){
  const node=box(),total=count('video')+count('photo');
  node.hidden=!total;
  if(!total){open=false;return node.replaceChildren()}
  const head=`<h3>Відкладено під час розбору імпорту</h3><p>${lines()}. Родина їх не бачить, але їхні файли досі на сервері.</p>`;
  if(!open){node.innerHTML=head+'<button type="button" class="held-pairs" data-aside-open>Переглянути їх</button>';return}
  const {items,offset,page}=data,all=count(data.kind),video=data.kind==='video',every=items.length>0&&items.every(item=>ticked.has(item.id));
  const pages=all>page?`<p class="held-pages"><button type="button" class="text-button" data-aside-page="${offset-page}" ${offset?'':'disabled'}>Попередня сторінка</button> ${offset+1}–${offset+items.length} / ${all} <button type="button" class="text-button" data-aside-page="${offset+page}" ${offset+page<all?'':'disabled'}>Наступна сторінка</button></p>`:'';
  node.innerHTML=head+`<p>${video?'Спочатку найбільші відео. Відкладене відео видаляється саме через 30 днів.':'Спочатку фото, відкладені останніми. Сам альбом їх ніколи не видаляє.'}</p>
   <div class="people-tabs" role="group" aria-label="What to show">${['video','photo'].filter(count).map(name=>`<button type="button" data-aside-kind="${name}" aria-pressed="${name===data.kind}">${name==='video'?'Відео':'Фото'} <b>${count(name)}</b></button>`).join('')}</div>
   <div class="held-group-tools"><button type="button" class="text-button" data-aside-every>${every?'Зняти всі позначки':'Позначити всі на цій сторінці'}</button><button type="button" class="admin-restore" data-aside-return></button><button type="button" class="admin-delete" data-aside-delete></button></div>
   <div class="held-small-grid">${items.map(card).join('')}</div>${pages}
   <p><button type="button" class="admin-delete" data-aside-all>${video?'Видалити всі відкладені відео':'Видалити всі відкладені фото'} (${all} · ${space(data.kind)})</button> <button type="button" class="text-button" data-aside-close>Закрити список</button></p>`;
  numbers();
 }
 // After a tick only the numbers change: a video that plays goes on.
 function numbers(){
  const back=box().querySelector('[data-aside-return]'),gone=box().querySelector('[data-aside-delete]'),n=ticked.size;
  back.textContent=`Повернути до розбору імпорту (${n})`;gone.textContent=`Видалити назавжди (${n})`;back.disabled=gone.disabled=!n;
  box().querySelector('[data-aside-every]').textContent=data.items.every(item=>ticked.has(item.id))?'Зняти всі позначки':'Позначити всі на цій сторінці';
  for(const node of box().querySelectorAll('[data-aside]')){const on=ticked.has(node.dataset.aside);node.classList.toggle('picked',on);node.querySelector('[data-aside-tick]').checked=on}
 }
 async function load(offset=data?.offset||0){
  const turn=++asked;
  let answer;
  // An older service does not know this address: the page then shows nothing here.
  try{answer=await api('/api/admin/aside?offset='+offset+(kind?'&kind='+kind:''))}catch(err){if(err.status===404)return;throw err}
  if(turn!==asked)return;
  // After the last one of a kind is gone, show the other kind.
  if(kind&&!answer.totals[kind].count&&answer.totals[kind==='video'?'photo':'video'].count){kind='';return load(0)}
  data=answer;kind=open?data.kind:'';ticked=new Set();
  box().onclick=click;box().onchange=tick;
  draw();
 }
 async function run(work){
  const node=box();
  if(node.inert)return;
  node.inert=true;node.setAttribute('aria-busy','true');
  try{await work()}catch(err){toast(err.message)}finally{node.inert=false;node.removeAttribute('aria-busy')}
 }
 async function remove(all){
  const video=data.kind==='video',items=data.items.filter(item=>ticked.has(item.id)),n=all?count(data.kind):items.length;
  if(!n)return;
  const bytes=all?data.totals[data.kind].bytes:items.reduce((sum,item)=>sum+item.bytes,0);
  const body={kind:data.kind,confirm:n,...(all?{all:true,ticket:data.ticket}:{items:items.map(item=>item.id)})};
  const done=await askAdmin('hidden',video?`Видалити відкладені відео назавжди (${n})?`:`Видалити відкладені фото назавжди (${n})?`,'Видалити назавжди',
   [`Їхні файли буде видалено з домашнього сервера, а з резервної копії під час наступного копіювання. Скасувати це не можна. На диску альбому звільниться: ${size(bytes)}.`,
    'Оригінали лишаться тільки в тих, хто їх надіслав. Ті самі файли альбом більше не прийме.'].join('\n\n'),
   {danger:true,submit:()=>api('/api/admin/aside/delete',body)});
  if(!done)return;
  toast(`Видалено назавжди: ${done.deleted}. Звільнено місця: ${size(done.bytes)}.`);
  await load();
 }
 function tick(ev){
  if(ev.target.dataset.asideTick===undefined)return;
  const id=ev.target.closest('[data-aside]').dataset.aside;
  if(!ticked.delete(id))ticked.add(id);
  numbers();
 }
 function click(ev){
  const button=ev.target.closest('button');
  if(!button)return;
  const said=button.dataset,top=()=>box().scrollIntoView({block:'start'});
  if(said.asideOpen!==undefined)return run(async()=>{open=true;await load(0);top()});
  if(said.asideClose!==undefined){open=false;kind='';ticked=new Set();draw();return top()}
  if(said.asideKind!==undefined)return run(async()=>{kind=said.asideKind;await load(0)});
  if(said.asidePage!==undefined)return run(async()=>{await load(Number(said.asidePage));top()});
  if(said.asideEvery!==undefined){ticked=new Set(data.items.every(item=>ticked.has(item.id))?[]:data.items.map(item=>item.id));return numbers()}
  if(said.asideReturn!==undefined)return run(async()=>{
   try{const done=await api('/api/admin/aside/return',{kind:data.kind,items:[...ticked]});toast(`Знову чекають у розборі імпорту: ${done.returned}`)}finally{await load()}
  });
  if(said.asideDelete!==undefined||said.asideAll!==undefined)return run(()=>remove(said.asideAll!==undefined));
  if(said.asidePlay!==undefined){
   const node=button.closest('[data-aside]'),item=data.items.find(other=>other.id===node.dataset.aside),player=document.createElement('video');
   Object.assign(player,{controls:true,playsInline:true,autoplay:true,src:item.full});
   node.classList.add('playing');button.replaceWith(player);
  }
 }
 return {load};
})();
