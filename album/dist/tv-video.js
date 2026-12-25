/* A video in an event on the TV, played with the remote. OK or Play starts it and pauses it, Left and Right move
   10 seconds, Back leaves it. There is never more than one player, and nothing of a video is loaded before OK. */
(function(root){
 'use strict';
 const STEP=10,SETTLE_MS=250,PATIENCE_MS=30000,SLOW_MS=800,BAR_MS=3000;
 // Where a press of Left or Right leads. The last second stays, so holding Right does not jump over the end.
 function target(now,delta,length){
  const to=now+delta;
  return Math.max(0,length>0?Math.min(to,Math.max(now,length-1)):to);
 }
 const videos=root.AlbumVideo,$=id=>root.document.getElementById(id);
 let now=null;
 const t=(en,ua)=>root.document.documentElement.lang==='uk'?ua:en;
 function note(text){$('video-note').textContent=text;$('video-note').hidden=!text}
 function length(){const n=now.video.duration;return Number.isFinite(n)&&n>0?n:Number(now.photo.seconds)||0}
 function at(){return now.goal===null?now.video.currentTime||0:now.goal}
 function paint(){
  const total=length();
  $('caption-count').textContent=videos.time(Math.floor(at()))+' / '+videos.clock(total);
  $('progress-bar').style.transition='none';
  $('progress-bar').style.width=(total?Math.min(100,at()/total*100):0)+'%';
 }
 // The caption with the time shows for a moment after each press, and all the time while the video is paused.
 function showBar(){
  const mine=now;
  clearTimeout(mine.bar);$('caption').classList.add('show');
  mine.bar=setTimeout(()=>{if(mine===now&&!mine.video.paused)$('caption').classList.remove('show')},BAR_MS);
 }
 function wait(){
  const mine=now;
  clearTimeout(mine.slow);
  mine.slow=setTimeout(()=>{if(mine===now&&!mine.video.paused)note(t('Loading…','Завантаження…'))},SLOW_MS);
 }
 function start(){
  const mine=now;
  note('');wait();
  const started=mine.video.play();
  // A browser that wants another press shows the pause. A video that cannot play reports an error of its own.
  if(started)started.catch(error=>{if(mine===now&&error.name==='NotAllowedError')paused()});
 }
 function paused(){clearTimeout(now.slow);note(t('Paused · OK to continue','Пауза · OK для продовження'));showBar()}
 function toggle(){
  if(now.video.paused){start();showBar()}else{now.video.pause();paused()}
 }
 // Holding the key moves the time on the screen at once, and the video once, when the key rests.
 function move(delta){
  const mine=now;
  mine.goal=target(at(),delta,length());paint();showBar();
  clearTimeout(mine.settle);
  mine.settle=setTimeout(()=>{if(mine===now){mine.video.currentTime=mine.goal;mine.goal=null}},SETTLE_MS);
 }
 // Every way out ends here. Taking the address away ends the transfer and gives the memory back.
 function close(){
  if(!now)return;
  const old=now;
  now=null;
  for(const timer of ['bar','slow','settle','patience'])clearTimeout(old[timer]);
  videos.release(old.video);note('');
  $('progress-bar').style.width='0';
 }
 function leave(why){const {onLeave}=now;close();onLeave(why)}
 // `onLeave` gets 'back', 'ended' or 'failed'.
 function open(photo,onLeave){
  close();
  const video=root.document.createElement('video'),mine={photo,video,onLeave,goal:null};
  now=mine;
  video.id='tv-video';video.playsInline=true;video.preload='none';
  const on=(name,act)=>video.addEventListener(name,()=>{if(mine===now)act()});
  on('playing',()=>{clearTimeout(mine.patience);clearTimeout(mine.slow);note('');video.classList.add('show')});
  on('waiting',wait);
  on('timeupdate',paint);
  on('ended',()=>leave('ended'));
  on('error',()=>leave('failed'));
  mine.patience=setTimeout(()=>{if(mine===now&&!video.paused)leave('failed')},PATIENCE_MS);
  // At most three times its own size: a video of an old phone would be a blur on this screen.
  const beside=(screen,own)=>own>0?Math.max(0,Math.floor((screen-3*own)/2)):0;
  video.style.boxSizing='border-box';
  video.style.padding=beside(root.innerHeight,photo.height)+'px '+beside(root.innerWidth,photo.width)+'px';
  video.src=photo.play;
  $('frame-b').after(video);
  start();paint();showBar();
 }
 function key(name){
  if(name==='back')leave('back');
  else if(name==='ok'||name==='playpause')toggle();
  else if(name==='left'||name==='rewind')move(-STEP);
  else if(name==='right'||name==='forward')move(STEP);
 }
 const api={target,open,close,key,isOpen:()=>!!now};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.TvVideo=api;
})(typeof window==='undefined'?globalThis:window);
