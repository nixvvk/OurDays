/* Videos on the album page: the badge on a tile, the words around it, and the player in the photo viewer.
   The TV page takes the badge and the words from here too, and has a player of its own (tv-video.js).
   A video lies in an event like a photo: `src` is its poster, `play` the copy for watching, `seconds` its length.
   Nothing of the copy is loaded before the person presses play. */
(function(root){
 'use strict';
 // The TV page has no Locale. It names its language on the page.
 const uk=()=>(root.Locale?root.Locale.lang:root.document?.documentElement.lang)==='uk';
 const is=photo=>photo?.media==='video';
 const whole=seconds=>Math.max(1,Math.round(Number(seconds)||0));
 function time(n){
  const two=v=>String(v).padStart(2,'0'),h=Math.floor(n/3600),m=Math.floor(n/60)%60;
  return h?`${h}:${two(m)}:${two(n%60)}`:`${m}:${two(n%60)}`;
 }
 const clock=seconds=>time(whole(seconds));
 const units={en:[['hour','hours','hours'],['minute','minutes','minutes'],['second','seconds','seconds']],
  uk:[['година','години','годин'],['хвилина','хвилини','хвилин'],['секунда','секунди','секунд']]};
 // The length for a screen reader: "1 minute 5 seconds", not "1:05".
 function spoken(seconds){
  const n=whole(seconds),lang=uk()?'uk':'en',rules=new Intl.PluralRules(lang);
  return [Math.floor(n/3600),Math.floor(n/60)%60,n%60].map((v,i)=>{
   const form=rules.select(v);
   return v?v+' '+units[lang][i][form==='one'?0:form==='few'?1:2]:'';
  }).filter(Boolean).join(' ');
 }
 const known=photo=>Number(photo.seconds)>0;
 function label(photo,date=''){
  return [uk()?'Відкрити відео':'Open video',known(photo)?spoken(photo.seconds):'',date].filter(Boolean).join(', ');
 }
 // `alone`: the button around the picture has no label of its own, so the badge says what this is.
 function badge(photo,alone=false){
  if(!is(photo))return '';
  const says=[uk()?'Відео':'Video',known(photo)?spoken(photo.seconds):''].filter(Boolean).join(', ');
  return `<span class="video-badge" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>${known(photo)?clock(photo.seconds):''}</span>${alone?`<span class="sr-only">${says}</span>`:''}`;
 }
 // The saved file is named by the time of the video, like a saved photo.
 function fileName(photo){
  const d=String(photo.date||'').match(/^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d)(?::(\d\d))?)?/);
  return (d?`${d[1]}-${d[2]}-${d[3]}${d[4]?`_${d[4]}-${d[5]}-${d[6]||'00'}`:''}`:'video')+'.mp4';
 }

 const find=s=>document.querySelector(s);
 let player=null;
 const broken=()=>uk()?'Це відео зараз не вдається відтворити.':'This video cannot be played right now.';
 // Taking the address away ends the transfer; pausing alone would let the browser load the rest.
 function release(video){video.pause();video.removeAttribute('src');video.load();video.remove()}
 function stop(){
  if(!player)return;
  const old=player,focused=document.activeElement===old;
  player=null;
  release(old);
  find('#light-image').hidden=false;
  // The arrow keys belong to the viewer again, also when the player had them.
  if(focused&&find('#lightbox').open)find('.light-next').focus({preventScroll:true});
 }
 function save(link,photo){
  const video=is(photo),text=video?(uk()?'Завантажити це відео':'Download this video'):(uk()?'Завантажити це фото':'Download this photo');
  link.href=video?photo.play:'/api/download/photo/'+encodeURIComponent(photo.id);
  link.download=video?fileName(photo):'';
  link.title=text;link.setAttribute('aria-label',text);
 }
 // Only an administrator can correct a date, so only an administrator reads that it is just the one in the file.
 async function doubt(video,photo){
  try{
   const answer=await fetch(`/api/admin/videos/${String(photo.id).replace('upload-','')}/date`,{cache:'no-store'});
   const date=answer.ok&&(await answer.json()).uncertain;
   if(video===player&&date&&date===photo.date)find('.light-caption').textContent+=uk()?' · Дата з файлу, може бути неправильною':' · Date from the file, may be wrong';
  }catch{}
 }
 /* Shows a video in the viewer and answers true. For a photo it only clears the last video away. */
 function show(photo,name){
  stop();
  if(!is(photo))return false;
  const picture=find('#light-image'),status=find('#light-status'),video=document.createElement('video');
  video.id='light-video';video.controls=true;video.playsInline=true;video.preload='none';
  video.poster=photo.src;video.setAttribute('aria-label',[name,known(photo)?spoken(photo.seconds):''].filter(Boolean).join(', '));
  const shape=Number(photo.width)/Number(photo.height);
  if(shape>0&&Number.isFinite(shape))video.style.setProperty('--video-shape',shape.toFixed(4));
  // A video of an old phone would be a blur on a whole screen.
  if(photo.width>0)video.style.maxWidth=3*photo.width+'px';
  video.addEventListener('error',()=>{
   if(video!==player)return;
   stop();
   picture.src=photo.src;
   status.textContent=broken();
  });
  // Before anything is loaded, Chrome starts only from its small button. A click on the picture starts it too.
  video.addEventListener('click',event=>{if(video.paused&&!video.readyState&&!onControls(event))video.play().catch(()=>{})});
  video.src=photo.play;
  picture.hidden=true;picture.removeAttribute('src');status.textContent='';
  picture.after(video);
  player=video;
  if(api.admin)doubt(video,photo);
  return true;
 }
 // The lower part of the player holds its time slider and buttons. Full screen, all of it is the player's.
 const CONTROLS=96;
 const onControls=point=>point.clientY>player.getBoundingClientRect().bottom-CONTROLS;
 function owns(event){
  if(!player)return false;
  if(document.fullscreenElement||player.webkitDisplayingFullscreen)return true;
  if(event.target!==player)return false;
  const touch=event.touches?.[0];
  return !touch||onControls(touch);
 }
 const api={is,time,clock,spoken,broken,release,label,badge,fileName,save,show,stop,owns};
 if(typeof module==='object'&&module.exports)module.exports=api;
 else{
  root.AlbumVideo=api;
  // Every way out of the viewer ends here: the cross, Esc, the Back gesture and leaving the event.
  find('#lightbox')?.addEventListener('close',()=>{if(!find('#lightbox').open)stop()});
 }
})(typeof window==='undefined'?globalThis:window);
