/* Photos and videos as files, for printing and keeping: the home server packs the listed ones into one archive, named by
   capture time, with no location inside. Videos are large, so they come only when the person asks for them. */
(function(root){
 'use strict';
 const uk=()=>root.Locale?.lang==='uk';
 // 1,342,177,280 bytes are "1.3 GB". Small videos never read as "0 MB".
 function size(bytes){
  const locale=uk()?'uk-UA':'en-GB',mb=Math.max(1,bytes/1024**2);
  return mb<1000?Math.round(mb).toLocaleString(locale)+(uk()?' МБ':' MB')
   :(mb/1024).toLocaleString(locale,{minimumFractionDigits:1,maximumFractionDigits:1})+(uk()?' ГБ':' GB');
 }
 async function prepare(photos,title,videos){
  const answer=await fetch('/api/download',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({photos,title,videos})}),data=await answer.json();
  if(!answer.ok)throw Error(root.Locale.error(data.error)||(uk()?'Не вдалося підготувати завантаження':'Could not prepare the download'));
  return data;
 }
 function words(data){
  const videos=root.Locale.count(data.videos,'video')+' ('+size(data.videoBytes)+')';
  if(!data.photos)return {text:uk()?`Тут ${videos}.`:`This set has ${videos}.`,photos:'',all:uk()?'Завантажити відео':'Download videos',cancel:uk()?'Скасувати':'Cancel'};
  return {text:uk()?`Тут також ${videos}. Додати їх до архіву?`:`This set also has ${videos}. Do you want them in the archive too?`,
   photos:uk()?'Лише фото':'Photos only',all:uk()?'Фото й відео':'Photos and videos',cancel:uk()?'Скасувати':'Cancel'};
 }
 /* Asks what to take. Answers 'photos', 'all', or '' when the person closes the question. */
 function choose(data){
  const says=words(data),box=document.createElement('dialog');
  box.id='download-dialog';box.setAttribute('aria-labelledby','download-text');
  box.innerHTML=`<p id="download-text">${says.text}</p>${says.photos?`<button type="button" class="primary" data-take="photos">${says.photos}</button>`:''}<button type="button" class="${says.photos?'second':'primary'}" data-take="all">${says.all}</button><button type="button" class="text-button" data-take="">${says.cancel}</button>`;
  document.body.append(box);
  return new Promise(resolve=>{
   let take='';
   box.querySelectorAll('[data-take]').forEach(b=>b.onclick=()=>{take=b.dataset.take;box.close()});
   box.addEventListener('close',()=>{box.remove();resolve(take)});
   box.showModal();
  });
 }
 async function start(photos,title,button,toast){
  if(!photos.length||button.disabled)return;
  const hadFocus=typeof document!=='undefined'&&document.activeElement===button;
  button.disabled=true;
  try{
   // The first answer already holds everything, so only "Photos only" asks again.
   let data=await prepare(photos,title,true);
   const take=data.videos?await choose(data):'all';
   if(take==='photos')data=await prepare(photos,title,false);
   if(take){
    const link=document.createElement('a');
    link.href=data.url;link.download='';document.body.append(link);link.click();link.remove();
    toast(uk()?'Завантаження починається':'The download is starting');
   }
  }catch(error){toast(error.message)}
  button.disabled=false;
  if(hadFocus&&(typeof document==='undefined'||!document.activeElement||document.activeElement===document.body||document.activeElement===button))button.focus?.();
 }
 const api={size,words,start};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.AlbumDownload=api;
})(typeof window==='undefined'?globalThis:window);
