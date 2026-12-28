/* One clock for the editor, family album and TV. Never fetch a track outside this show's playlist. */
(function(root){
 'use strict';
 function timeline(show){
  const frames=[],seen=new Set(),t=show.timing;
  let length=0;
  function add(kind,seconds,item){
   frames.push({kind,start:length,seconds,item});
   length+=seconds;
  }
  add('title',t.title);
  for(const item of show.items){
   if(show.yearCards&&!seen.has(item.year)){seen.add(item.year);add('year',t.year,item)}
   add('photo',item.seconds||t.photo,item);
  }
  add('end',t.end);
  return {frames,length};
 }
 function soundtrack(show,time){
  const total=show.tracks.reduce((n,t)=>n+t.seconds,0);
  if(!total||(time>=total&&show.musicEnd==='once'))return null;
  let offset=time%total;
  for(let i=0;i<show.tracks.length;i++){
   const track=show.tracks[i];
   if(offset<track.seconds)return {id:track.id,index:i,offset};
   offset-=track.seconds;
  }
  return null;
 }
 function age(c,name,uk){
  if(!c||!name)return '';
  const n=c.years,last=n%10,teens=n%100>=11&&n%100<=14;
  if(n===0)return name+' · '+(uk?'До року':'Under a year old');
  const unit=uk?(last===1&&!teens?'рік':last>=2&&last<=4&&!teens?'роки':'років'):(n===1?'year old':'years old');
  return name+' · '+n+' '+unit;
 }
 if(typeof module==='object'&&module.exports){module.exports={timeline,soundtrack,age};return}
 let active=null;
 const clock=sec=>Math.floor(sec/60)+':'+String(Math.floor(sec%60)).padStart(2,'0');
 function open(show,options={}){
  active?.();
  const uk=document.documentElement.lang==='uk',t=(en,ua)=>uk?ua:en;
  const title=(uk&&show.titleUk)||show.title||show.titleUk||t('Highlights','Добірки');
  const {frames,length}=timeline(show),prior=document.activeElement;
  const stage=document.createElement('dialog');
  stage.className='highlight-player';stage.setAttribute('aria-label',title);
  const control=(name,label)=>'<button type="button" data-play="'+name+'">'+label+'</button>';
  stage.innerHTML='<div class="hl-stage"></div><p class="hl-audio-note" role="status"></p><div class="hl-transport">'+
   '<input type="range" min="0" step="0.1" max="'+length+'" aria-label="'+t('Show progress','Перебіг показу')+'">'+
   '<div>'+control('start',t('Restart','Спочатку'))+control('prev',t('Previous','Назад'))+
   control('toggle',t('Pause','Пауза'))+control('next',t('Next','Далі'))+'<span></span>'+
   control('sound',t('Mute','Без звуку'))+control('loop',t('Screensaver','Заставка'))+
   control('exit',t('Close','Закрити'))+'</div></div>';
  document.body.append(stage);
  const q=s=>stage.querySelector(s),surface=q('.hl-stage'),slider=q('input'),note=q('.hl-audio-note');
  const toggle=q('[data-play="toggle"]'),sound=q('[data-play="sound"]'),loop=q('[data-play="loop"]');
  const audio=new Audio(),readout=q('.hl-transport span');
  const songs=show.tracks.map(track=>typeof track==='string'?options.tracks?.find(t=>t.id===track):track).filter(Boolean);
  const music={tracks:songs,musicEnd:show.musicEnd};
  let looping=!!options.loop,lock=null,closed=false,paused=false,muted=false,blocked=false,ending=false,track=-1,job=0,request=0,playId=0,hideTimer;
  let index=-1,frame=null,preload=null,position=frames.find(f=>f.kind==='photo'&&f.item.photo===options.start)?.start||0;
  let last=performance.now(),lastSync=-1;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  sound.hidden=!songs.length&&!frames.some(HighlightFilm.is);loop.hidden=!options.tv;
  const member=options.member||(key=>root.Locale?.member(key)||'');
  function soundState(){
   sound.textContent=muted||blocked?t('Sound on','Зі звуком'):t('Mute','Без звуку');
  }
  // The browser waits for a press before it plays the music or the sound of a video.
  function refused(){
   blocked=true;soundState();reveal();
   note.textContent=options.tv?t('Press OK for sound','Натисніть OK для звуку'):songs.length?
    t('Select Sound on to play the music.','Виберіть «Зі звуком», щоб увімкнути музику.'):
    t('Select Sound on to hear the video.','Виберіть «Зі звуком», щоб чути відео.');
  }
  const film=HighlightFilm.create(refused);
  function audioError(){
   if(closed||muted)return;
   note.textContent=t('Music unavailable. The show continues.','Музика недоступна. Показ триває.');
  }
  function sync(force=false){
   if(!songs.length)return;
   const at=soundtrack(music,position);
   if(!at||muted||blocked||paused||ending){
    audio.pause();job++;playId++;
    if(!at)track=-1;
    return;
   }
   const changed=track!==at.index;
   if(changed){
    track=at.index;job++;
    audio.src=(options.admin?'/api/admin/music/'+encodeURIComponent(at.id)+'/audio':
     '/api/highlights/'+encodeURIComponent(show.id)+'/audio/'+encodeURIComponent(at.id));
    note.textContent='';
   }
   if(changed||force||Math.abs(audio.currentTime-at.offset)>.7){
    const seek=()=>{try{audio.currentTime=at.offset}catch{}};
    if(audio.readyState)seek();
    else{
     const pending=job;
     audio.onloadedmetadata=()=>{if(!closed&&pending===job)seek()};
    }
   }
   if(changed||force){
    const pending=++playId;
    audio.play()?.catch(error=>{
     if(closed||playId!==pending||paused||ending||muted)return;
     if(error.name!=='NotAllowedError'){audioError();return}
     refused();
    });
   }
  }
  audio.onerror=audioError;
  function paint(f){
   film.leave(reduced?0:show.timing.crossfade);
   const el=document.createElement('div');
   el.className='hl-frame';
   if(f.kind==='photo'){
    const img=document.createElement('img');img.alt='';img.src=f.item.full;
    // Without its picture a video still plays, over these words.
    img.onerror=()=>HighlightFilm.is(f)?img.replaceWith(Object.assign(document.createElement('span'),{textContent:t('Video unavailable','Відео недоступне')})):
     el===frame&&(el.textContent=t('Photo unavailable','Фото недоступне'));
    el.append(img);
    if(show.ageCaptions&&f.item.caption){
     const label=document.createElement('div');label.className='hl-age';
     label.textContent=age(f.item.caption,member(f.item.caption.person),uk);
     if(label.textContent)el.append(label);
    }
   }else if(f.kind==='year')el.textContent=f.item.year==='unknown'?t('Year unknown','Рік невідомий'):f.item.year;
   else el.textContent=f.kind==='title'?title:t('The end','Кінець');
   const old=frame;
   surface.replaceChildren(...(old?[old,el]:[el]));frame=el;
   if(old&&show.timing.crossfade&&!reduced){
    const transition='opacity '+show.timing.crossfade+'s ease';
    el.style.opacity='0';el.style.transition=transition;
    requestAnimationFrame(()=>{if(frame===el)el.style.opacity='1'});
   }
   let at=index+1;while(at<frames.length&&frames[at].kind!=='photo')at++;
   const next=frames[at];
   if(next){preload=new Image();preload.src=next.item.full}
  }
  function draw(force=false){
   let i=index;
   if(i<0||frames[i].start>position)i=0;
   while(i+1<frames.length&&frames[i+1].start<=position)i++;
   if(i!==index){index=i;paint(frames[i])}
   const f=frames[index],img=frame.querySelector('img');
   if(img&&show.zoom&&!reduced&&!HighlightFilm.is(f))
    img.style.transform='scale('+(1+.045*Math.min(1,(position-f.start)/f.seconds))+')';
   film.sync(f,frame,position,{playing:!paused&&!ending,silent:muted||blocked||songs.length>0,jump:force});
   slider.value=position;
   const counter=clock(position)+' / '+clock(length);
   if(counter!==readout.textContent)readout.textContent=counter;
   if(force||position-lastSync>.25||position<lastSync){sync(force);lastSync=position}
   if(songs.length)audio.volume=Math.min(1,Math.max(0,(length-position)/2));
  }
  function reveal(){
   clearTimeout(hideTimer);stage.classList.remove('hl-quiet');
   if(!paused&&!ending&&!blocked)hideTimer=setTimeout(()=>stage.classList.add('hl-quiet'),3500);
  }
  function pause(on){
   paused=on;last=performance.now();
   toggle.textContent=ending?t('Replay','Ще раз'):on?t('Play','Дивитися'):t('Pause','Пауза');
   draw(true);reveal();
  }
  function seek(to){
   position=Math.min(length,Math.max(0,to));
   const replay=ending;ending=false;pause(replay?false:paused);
  }
  function step(direction){
   let i=index+direction;
   while(frames[i]&&frames[i].kind==='year')i+=direction;
   if(frames[i])seek(frames[i].start);
  }
  function tick(now){
   if(closed)return;
   if(!paused){
    position+=Math.max(0,now-last)/1000;
    if(position>=length){
     if(looping){position=0;draw(true)}
     else{ending=true;position=length;pause(true)}
    }else draw();
   }
   last=now;
   request=root.requestAnimationFrame(tick);
  }
  async function wake(){
   loop.setAttribute('aria-pressed',String(looping));
   if(!looping||closed){lock?.release().catch(()=>{});lock=null;return}
   try{
    if(navigator.wakeLock&&!lock){
     const next=await navigator.wakeLock.request('screen');
     if(!looping||closed)await next.release();
     else{lock=next;next.addEventListener('release',()=>{if(lock===next)lock=null})}
    }
   }catch{}
  }
  function visibility(){if(document.hidden)pause(true);else wake()}
  function close(){
   if(closed)return;
   closed=true;active=null;job++;cancelAnimationFrame(request);clearTimeout(hideTimer);film.close();
   audio.onerror=null;audio.onloadedmetadata=null;audio.pause();audio.removeAttribute('src');audio.load();
   document.removeEventListener('visibilitychange',visibility);
   root.removeEventListener('keydown',keys,true);preload=null;
   if(document.fullscreenElement===stage)document.exitFullscreen()?.catch(()=>{});
   wake();stage.close?.();stage.remove();prior?.focus?.({preventScroll:true});options.onClose?.();
  }
  function action(key){
   reveal();
   if(key==='exit')close();
   if(key==='toggle'){if(ending)seek(0);else pause(!paused)}
   if(key==='play'){if(ending)seek(0);else if(paused)pause(false)}
   if(key==='pause'&&!paused)pause(true);
   if(key==='prev')step(-1);
   if(key==='next')step(1);
   if(key==='start'){seek(0);if(paused)pause(false)}
   if(key==='loop'){looping=!looping;wake()}
   if(key==='sound'){
    muted=blocked?false:!muted;blocked=false;soundState();
    note.textContent='';sync(true);reveal();
   }
  }
  function keys(e){
   if(options.tv&&blocked&&(e.key==='Enter'||e.keyCode===13)){
    e.preventDefault();e.stopImmediatePropagation();action('sound');return;
   }
   if(options.tv&&(['ArrowUp','ArrowDown'].includes(e.key)||[38,40].includes(e.keyCode))){
    e.preventDefault();e.stopImmediatePropagation();
    if(e.key==='ArrowUp'||e.keyCode===38)action('loop');else action('start');
    return;
   }
   const key=({10009:'exit',461:'exit',37:'prev',39:'next',10252:'toggle',415:'play',19:'pause'})[e.keyCode]||
    ({Escape:'exit',XF86Back:'exit',Backspace:'exit',ArrowLeft:'prev',ArrowRight:'next',MediaPlayPause:'toggle',MediaPlay:'play',MediaPause:'pause',Home:'start'})[e.key]||
    ((e.key==='Enter'||e.keyCode===13||e.key===' ')?(options.tv?'toggle':e.target.dataset.play||'toggle'):'');
   if(key){e.preventDefault();e.stopImmediatePropagation();action(key)}
   else if(options.tv){e.preventDefault();e.stopImmediatePropagation();reveal()}
   else reveal();
  }
  slider.oninput=()=>seek(Number(slider.value));
  stage.onclick=e=>{
   const button=e.target.closest('[data-play]');
   if(button)action(button.dataset.play);
   else if(surface.contains(e.target))action('toggle');
  };
  stage.onpointermove=reveal;
  stage.oncancel=e=>{e.preventDefault();close()};
  active=close;
  if(stage.showModal)stage.showModal();else stage.setAttribute('open','');
  toggle.focus();root.addEventListener('keydown',keys,true);document.addEventListener('visibilitychange',visibility);
  draw(true);reveal();wake();
  request=requestAnimationFrame(tick);
 }
 // One outstanding request per page, without reading the full album on a timer.
 // A new server generation also refreshes old tabs after an album restart.
 let version='',refresh,waiting=false,retry;
 function watch(token,onChange){
  if(!token)return; // A static preview or an older album.
  version=token;refresh=onChange;
  if(!waiting)check();
 }
 async function check(){
  clearTimeout(retry);
  if(!version||document.hidden||waiting)return;
  waiting=true;
  const before=version,controller=typeof AbortController==='function'?new AbortController():null;
  const timeout=setTimeout(()=>controller?.abort(),30000);
  let delay=0,changed=false;
  try{
   const r=await fetch('/api/highlights?after='+encodeURIComponent(before),{cache:'no-store',signal:controller?.signal});
   if(!r.ok)throw Error();
   const data=await r.json();
   if(!data.watch)delay=5000;
   else changed=before!==data.watch&&before===version;
  }catch{delay=3000}
  finally{clearTimeout(timeout)}
  if(changed){
   try{await refresh()}catch{delay=3000}
   if(before===version)delay=3000
  }
  waiting=false;retry=setTimeout(check,delay);
 }
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)check()});
 root.HighlightPlayer={open,close:()=>active?.(),isOpen:()=>!!active,watch};
})(typeof window==='object'?window:this);
