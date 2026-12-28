/* The videos of a highlight, for the player in highlight-player.js. The show has its own clock and never waits here:
   the picture of a video is on the screen from the start, and the moving picture covers it only while it runs.
   A whole show has one video element. It lets go of its file when the item leaves, before the next one may load. */
(function(root){
 'use strict';
 const is=frame=>frame.kind==='photo'&&frame.item.media==='video';
 // Where in the file the show is now.
 const place=(frame,position)=>frame.item.from+Math.min(frame.seconds,Math.max(0,position-frame.start));
 // Its own sound comes and goes softly, within half a second.
 function loudness(frame,position){
  const run=position-frame.start;
  return Math.min(1,Math.max(0,Math.min(run,frame.seconds-run)*2));
 }
 /* `refused`: the browser wants a press before it plays sound. The video then goes on in silence. */
 function create(refused){
  let video=null,holder=null,leaving=0,broken=null,at=0,going=false;
  function release(){
   clearTimeout(leaving);leaving=0;
   if(!holder)return;
   holder=null;
   video.pause();video.removeAttribute('src');video.load();
   video.classList.remove('hl-on');video.remove();
  }
  // The last picture stays while the next item fades in over it.
  function leave(fade){
   if(!holder)return;
   video.pause();
   if(leaving||!fade)release();
   else leaving=setTimeout(release,fade*1000);
  }
  function fail(){broken=holder;release()}
  function run(){
   const now=holder;
   video.play()?.catch(error=>{
    // Stopped by a pause or a step of the show: nothing is wrong.
    if(now!==holder||leaving||!going)return;
    // Chrome says AbortError when it finds the sound only after it has begun to load.
    if(['NotAllowedError','AbortError'].includes(error.name)&&!video.muted){video.muted=true;refused();run()}
    else fail();
   });
  }
  function move(){if(Math.abs(video.currentTime-at)>.3)video.currentTime=at}
  function make(){
   video=document.createElement('video');
   video.playsInline=true;video.disablePictureInPicture=true;video.disableRemotePlayback=true;
   video.tabIndex=-1;video.setAttribute('aria-hidden','true');
   video.onloadedmetadata=()=>{if(holder)move()};
   video.onplaying=video.onseeked=()=>{if(holder&&video.readyState>1)video.classList.add('hl-on')};
   video.onerror=()=>{if(holder&&video.error)fail()};
  }
  /* Called with every picture of the show. `jump`: somebody moved the show or let it go on. */
  function sync(frame,el,position,{playing,silent,jump}){
   if(!is(frame)||broken===el||leaving)return;
   at=place(frame,position);going=playing;
   if(!holder){
    if(!playing)return;
    if(!video)make();
    holder=el;video.muted=silent;video.volume=loudness(frame,position);
    video.src=frame.item.play;
    // Above the picture, under the age.
    el.insertBefore(video,el.children[1]||null);
    run();return;
   }
   if(video.muted!==silent)video.muted=silent;
   if(!silent)video.volume=loudness(frame,position);
   if(jump&&video.readyState)move();
   if(!playing)video.pause();
   else if(jump&&video.paused&&!video.ended)run();
  }
  return {sync,leave,close:release};
 }
 const api={is,place,loudness,create};
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.HighlightFilm=api;
})(typeof window==='object'?window:globalThis);
