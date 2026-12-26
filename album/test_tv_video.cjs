const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const read=name=>fs.readFileSync('dist/'+name,'utf8');
const film={id:'v',media:'video',src:'/m/v/full',play:'/m/v/play',seconds:65.4,date:'2026-07-04T18:30:05'},photo={id:'p',src:'/m/p.jpg',date:'2026-07-04T18:31:00'};

/* The TV player with made-up elements and a clock of its own. `tv` also runs the slideshow part of tv.js. */
function screen(lang='en',{tv=false,events=[]}={}){
 let clock=0,timers=[],id=0;
 const made=[],loaded=[];
 function element(tag){
  const on={},classes=new Set(),el={tag,hidden:true,textContent:'',innerHTML:'',style:{},paused:true,currentTime:0,duration:NaN,calls:[],removed:false,offsetWidth:1,
   classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),toggle:(c,v)=>v?classes.add(c):classes.delete(c),contains:c=>classes.has(c)},
   addEventListener:(n,f)=>(on[n]||=[]).push(f),fire:n=>(on[n]||[]).forEach(f=>f()),
   setAttribute(){},removeAttribute(k){delete el[k]},after(){},focus(){},remove(){el.removed=true},
   load(){el.calls.push('load '+(el.src||'nothing'))},pause(){el.paused=true;el.calls.push('pause')},
   play(){el.paused=false;el.calls.push('play');return el.refuse?Promise.reject(Object.assign(Error(),{name:el.refuse})):Promise.resolve()}};
  if(tag==='video')made.push(el);
  return el;
 }
 const nodes={},$=n=>nodes[n]||(nodes[n]=element('div'));
 const ctx={console,Intl,Number,Math,setTimeout:(f,ms)=>{timers.push({id:++id,at:clock+ms,f});return id},clearTimeout:n=>{timers=timers.filter(t=>t.id!==n)},
  document:{documentElement:{lang},getElementById:$,createElement:element,querySelector:()=>null}};
 ctx.window=ctx;vm.createContext(ctx);
 vm.runInContext(read('album-video.js')+read('tv-video.js'),ctx);
 if(tv){
  Object.assign(ctx,{$,state:{events},Image:class{set src(v){loaded.push(v)}}});
  const source=read('tv.js'),cut=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
  vm.runInContext(`const root=window,uk=${lang==='uk'},LOCALE='en-GB',t=(a,b)=>uk?b:a,text=s=>s,eventName=e=>e.title,eventPlace=e=>e?.place||'',dateRange=()=>'4 July',keepAwake=()=>{},paintFocus=()=>{};`
   +cut(' const SLIDE_MS',' const t=')+cut(' const videos=root',' function filterTools')+cut(' // ---- Slideshow',' // ---- TV integration')+';window.play=play;window.key=playerKey;window.player=player',ctx);
 }
 const pass=ms=>{clock+=ms;for(;;){const next=timers.filter(t=>t.at<=clock).sort((a,b)=>a.at-b.at)[0];if(!next)return;timers=timers.filter(t=>t!==next);next.f()}};
 return {ctx,$,made,loaded,pass,V:ctx.TvVideo,timers:()=>timers.length,live:()=>made.filter(v=>!v.removed),text:n=>nodes[n]?.hidden?'':nodes[n]?.textContent};
}
function opened(lang){
 const s=screen(lang),left=[];
 s.V.open(film,why=>left.push(why));
 return Object.assign(s,{left,video:s.made[0]});
}

test('a small video is shown at no more than three times its size, in the middle',()=>{
 for(const [width,height,padding] of [[176,144,'324px 696px'],[1920,1080,'0px 0px'],[undefined,undefined,'0px 0px']]){
  const s=screen();Object.assign(s.ctx,{innerWidth:1920,innerHeight:1080});
  s.V.open({...film,width,height},()=>{});
  assert.equal(s.made[0].style.padding,padding);
 }
});
test('OK loads and plays a video with sound; OK again pauses it and shows the time',()=>{
 const {V,video,$,text,pass}=opened();
 assert.deepEqual([video.src,video.preload,video.calls,!!video.muted],['/m/v/play','none',['play'],false]);
 assert.equal(video.classList.contains('show'),false,'the picture stays until the video runs');
 pass(900);assert.equal(text('video-note'),'Loading…');
 video.duration=65.4;video.fire('playing');
 assert.equal(video.classList.contains('show'),true);assert.equal(text('video-note'),'');
 video.currentTime=12.9;video.fire('timeupdate');
 assert.equal($('caption-count').textContent,'0:12 / 1:05');assert.equal($('progress-bar').style.width.slice(0,5),'19.72');
 pass(3000);assert.equal($('caption').classList.contains('show'),false);
 V.key('playpause');
 assert.equal(video.paused,true);assert.equal(text('video-note'),'Paused · OK to continue');
 pass(60000);assert.equal($('caption').classList.contains('show'),true,'the time stays while it is paused');
 V.key('ok');assert.equal(video.paused,false);assert.equal(text('video-note'),'');
});
test('left and right move ten seconds; holding the key asks the server once',()=>{
 const {V,video,$,pass}=opened();
 video.duration=200;video.fire('playing');video.currentTime=20;
 let moves=0;Object.defineProperty(video,'currentTime',{get(){return this.now??20},set(v){moves++;this.now=v}});
 for(let i=0;i<5;i++)V.key('right');
 assert.equal($('caption-count').textContent,'1:10 / 3:20');assert.equal(moves,0);
 pass(300);assert.deepEqual([moves,video.currentTime],[1,70]);
 V.key('forward');V.key('left');V.key('rewind');pass(300);assert.deepEqual([moves,video.currentTime],[2,60]);
 for(let i=0;i<9;i++)V.key('left');pass(300);assert.equal(video.currentTime,0);
 V.key('up');V.key('down');pass(300);assert.equal(moves,3);
 assert.deepEqual([V.target(195,10,200),V.target(199.5,10,200),V.target(5,10,0)],[199,199.5,15]);
});
test('every way out takes the address away, removes the player and leaves nothing running',()=>{
 for(const [act,why] of [[s=>s.V.key('back'),'back'],[s=>s.video.fire('ended'),'ended'],[s=>s.video.fire('error'),'failed'],[s=>s.pass(31000),'failed'],[s=>s.V.close(),undefined]]){
  const s=opened('uk');
  s.V.key('right');act(s);
  assert.deepEqual(s.left,why?[why]:[]);
  assert.deepEqual([s.video.src,s.video.calls.slice(-2),s.video.removed,s.V.isOpen(),s.timers(),s.text('video-note')],[undefined,['pause','load nothing'],true,false,0,''],String(why));
  s.video.fire('error');s.video.fire('ended');s.V.close();
  assert.equal(s.left.length,why?1:0,'an event that comes late changes nothing');
 }
});
test('a video that runs or is paused is never given up; a browser that wants a press shows the pause',async()=>{
 const a=opened();a.video.fire('playing');a.pass(120000);assert.equal(a.V.isOpen(),true);
 const b=opened('uk');b.V.key('ok');b.pass(120000);assert.equal(b.V.isOpen(),true);assert.equal(b.text('video-note'),'Пауза · OK для продовження');
 const c=opened();c.video.refuse='NotAllowedError';c.V.key('ok');c.V.key('ok');await null;await null;await null;
 assert.equal(c.text('video-note'),'Paused · OK to continue');
});

const seaside={title:'Seaside',photos:[photo,film,{...film,id:'w',play:'/m/w/play'},photo]};
function show(lang,at=1){
 const s=screen(lang,{tv:true,events:[seaside]});
 let frame='b';
 // The picture of a slide has arrived.
 s.arrive=()=>{s.$('frame-'+frame).onload();frame=frame==='b'?'a':'b'};
 s.ctx.play([seaside],0,at);s.arrive();
 return s;
}
test('in an event a video shows its picture, the play sign and its length, and moves on like a photo',()=>{
 for(const [lang,words] of [['en',/1:05.*Video, 1 minute 5 seconds.*OK to play/],['uk',/1:05.*Відео, 1 хвилина 5 секунд.*OK — дивитися/]]){
  const s=show(lang);
  assert.equal(s.$('video-sign').hidden,false);assert.match(s.$('video-sign').innerHTML,words);
  s.pass(7600);assert.equal(s.ctx.player.p,2);
  s.ctx.key('right');s.arrive();assert.equal(s.$('video-sign').hidden,true);
  assert.deepEqual(s.made,[]);assert.ok(s.loaded.every(u=>!u.includes('play')),'no video is loaded before OK');
 }
});
test('OK plays the video on the screen, and afterwards the next slide waits for the person',()=>{
 for(const way of ['back','ended']){
  const s=show('en');
  s.ctx.key('ok');
  assert.equal(s.live().length,1);assert.equal(s.$('video-sign').hidden,true);
  s.live()[0].fire('playing');s.pass(60000);assert.equal(s.ctx.player.p,1,'the slideshow waits while it plays');
  if(way==='back')s.ctx.key('back');else s.live()[0].fire('ended');
  assert.deepEqual([s.live().length,s.ctx.player.open,s.$('video-sign').hidden,s.$('caption-count').textContent],[0,true,false,'2 / 4']);
  s.pass(600000);assert.equal(s.ctx.player.p,1);
  s.ctx.key('playpause');assert.equal(s.live().length,1);s.ctx.key('back');
  s.ctx.key('right');s.arrive();assert.equal(s.ctx.player.p,2);
  s.pass(6000);assert.equal(s.ctx.player.p,3,'then the slideshow goes on');
 }
});
test('a video that cannot play says so in one sentence, and the next slide opens',()=>{
 for(const [lang,words] of [['en','This video cannot be played right now.'],['uk','Це відео зараз не вдається відтворити.']]){
  const s=show(lang);
  s.ctx.key('ok');s.live()[0].fire('error');
  assert.equal(s.text('video-note'),words);assert.equal(s.$('video-sign').hidden,true);
  s.pass(4000);s.arrive();assert.deepEqual([s.ctx.player.p,s.text('video-note'),s.live().length],[2,'',0]);
  s.ctx.key('ok');s.live()[0].fire('error');s.ctx.key('ok');assert.equal(s.ctx.player.p,3,'OK does not wait for it');
 }
});
test('leaving the event ends a video too, and a paused slideshow never hides the play sign',()=>{
 const s=show('en',0);
 s.ctx.key('ok');assert.equal(s.$('paused').hidden,false);
 s.ctx.key('right');s.arrive();assert.deepEqual([s.$('paused').hidden,s.$('video-sign').hidden],[true,false]);
 s.ctx.key('ok');assert.equal(s.live().length,1);
 s.ctx.key('back');s.ctx.key('back');
 assert.deepEqual([s.ctx.player.open,s.live().length,s.$('player').hidden],[false,0,true]);
 const next=show('en');next.ctx.key('ok');vm.runInContext('stop()',next.ctx);assert.equal(next.live().length,0);
});
test('a held OK or Back is one press, and rewind does nothing outside a video',()=>{
 const tv=read('tv.js');
 assert.match(tv,/if\(player\.open&&event\.repeat&&!\['left','right','rewind','forward'\]\.includes\(key\)\)return;/);
 assert.match(tv,/else if\(player\.open&&video\.isOpen\(\)\)stop\(\)/,'another app on the TV ends the video');
 const {keyName}=require('./dist/tv.js');
 assert.deepEqual([{keyCode:412},{key:'MediaRewind'},{keyCode:417},{key:'MediaFastForward'}].map(keyName),['rewind','rewind','forward','forward']);
});
test('the site build knows every script of the TV page',()=>{
 const build=fs.readFileSync('refresh_static_frontend.py','utf8'),names=[...read('tv.html').matchAll(/src="\/([\w-]+\.js)"/g)].map(m=>m[1]);
 assert.ok(names.indexOf('album-video.js')<names.indexOf('tv-video.js')&&names.indexOf('tv-video.js')<names.indexOf('tv.js'));
 for(const name of names)assert.ok(build.includes(`'${name}'`),name);
});
