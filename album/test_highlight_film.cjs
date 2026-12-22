const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {timeline}=require('./dist/highlight-player.js');
const film={media:'video',play:'/v/1',from:1,seconds:10,year:'2020'},short={media:'video',play:'/v/2',from:0,seconds:4.5,year:'2020'},photo={year:'2020'};
const {frames,length}=timeline({items:[photo,film,short,photo],yearCards:false,timing:{title:3,year:2,end:3,photo:5}});
const [,first,moving,second,last]=frames;

/* The film part of the player with a made-up video element and a clock of its own. */
function show(){
 let timers=[],id=0;
 const made=[],asked=[];
 const ctx={Math,setTimeout:(f,ms)=>{timers.push({id:++id,ms,f});return id},clearTimeout:n=>{timers=timers.filter(t=>t.id!==n)},document:{createElement:tag=>{
  assert.equal(tag,'video');
  const classes=new Set(),v={paused:true,ended:false,readyState:0,currentTime:0,volume:1,muted:false,error:null,home:null,plays:0,refuse:[],
   classList:{add:c=>classes.add(c),remove:c=>classes.delete(c)},setAttribute(){},removeAttribute(k){delete v[k]},shown:()=>classes.has('hl-on'),
   load(){v.readyState=0;v.currentTime=0;v.paused=true},pause(){v.paused=true},remove(){v.home=null},
   play(){v.plays++;const name=v.refuse.shift();if(name)return Promise.reject(Object.assign(Error(),{name}));v.paused=false;return Promise.resolve()},
   ready(){v.readyState=4;v.onloadedmetadata();v.onplaying()}};
  made.push(v);return v;
 }}};
 ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync('dist/highlight-film.js','utf8'),ctx);
 const part=ctx.HighlightFilm.create(()=>asked.push('sound'));
 const cell=()=>({children:[{}],insertBefore(v){v.home=this}});
 return {part,made,asked,cell,fade(){const due=timers;timers=[];due.forEach(t=>t.f())},waits:()=>timers.map(t=>t.ms),
  at:(frame,el,seconds,more={})=>part.sync(frame,el,frame.start+seconds,{playing:true,silent:false,jump:false,...more})};
}
const settle=()=>new Promise(setImmediate);

test('a video has its own seconds in the clock of the show',()=>{
 assert.deepEqual(frames.map(f=>[f.start,f.seconds]),[[0,3],[3,5],[8,10],[18,4.5],[22.5,5],[27.5,3]]);
 assert.equal(length,30.5);
});
test('the picture stays until the video runs, and the chosen part plays with its own sound',()=>{
 const s=show(),el=s.cell();
 s.at(first,s.cell(),1);assert.equal(s.made.length,0,'a photo needs no video');
 s.at(moving,el,0);
 const [v]=s.made;
 assert.deepEqual([v.src,v.home===el,v.muted,v.volume,v.shown()],['/v/1',true,false,0,false]);
 s.at(moving,el,.25);
 v.ready();
 assert.deepEqual([v.currentTime,v.shown(),v.paused],[1.25,true,false]);
 assert.equal(v.volume,.5);s.at(moving,el,5);assert.equal(v.volume,1);s.at(moving,el,9.75);assert.equal(v.volume,.5);
 assert.equal(v.currentTime,1.25,'a slow video is not pushed while the show goes on');
});
test('it stays the only one: the last picture during the fade, then the file goes and the next one may load',()=>{
 const s=show(),a=s.cell(),b=s.cell();
 s.at(moving,a,0);const [v]=s.made;v.ready();
 s.part.leave(.8);
 assert.deepEqual([v.paused,v.src,v.home===a,v.shown(),s.waits()],[true,'/v/1',true,true,[800]]);
 s.at(second,b,.4,{jump:true});assert.deepEqual([v.src,v.paused],['/v/1',true],'the next one waits');
 s.fade();
 assert.deepEqual([v.src,v.home,v.shown()],[undefined,null,false]);
 s.at(second,b,.9);
 assert.deepEqual([s.made.length,v.src,v.home===b,v.shown()],[1,'/v/2',true,false]);
 v.ready();assert.equal(v.currentTime.toFixed(2),'0.90');
 // Two quick steps, or no fades at all: nothing is kept.
 s.part.leave(.8);s.part.leave(.8);assert.deepEqual([v.src,s.waits()],[undefined,[]]);
 s.at(moving,a,0);s.part.leave(0);assert.equal(v.src,undefined);
 s.at(moving,a,0);s.part.close();assert.deepEqual([v.src,v.home,v.paused],[undefined,null,true]);
});
test('with music it is silent, and Mute works at once',()=>{
 const s=show(),el=s.cell();
 s.at(moving,el,0,{silent:true});const [v]=s.made;
 assert.equal(v.muted,true);
 s.at(moving,el,3);assert.equal(v.muted,false);
 s.at(moving,el,3,{silent:true});assert.equal(v.muted,true);
});
test('a paused show loads nothing; pause, go on and the slider move the video',()=>{
 const s=show(),el=s.cell();
 s.at(moving,el,2,{playing:false,jump:true});assert.equal(s.made.length,0);
 s.at(moving,el,2,{jump:true});const [v]=s.made;v.ready();assert.equal(v.currentTime,3);
 s.at(moving,el,2.5,{playing:false,jump:true});assert.equal(v.paused,true);
 s.at(moving,el,7,{playing:false,jump:true});assert.deepEqual([v.currentTime,v.paused],[8,true]);
 s.at(moving,el,7,{jump:true});assert.deepEqual([v.currentTime,v.paused],[8,false]);
 // A short video that has ended is not started again by the end of a pause.
 v.pause();v.ended=true;const plays=v.plays;s.at(moving,el,7.1,{jump:true});assert.equal(v.plays,plays);
});
test('a video that cannot play stays a picture and is not asked for again',async()=>{
 for(const way of ['error','refused']){
  const s=show(),el=s.cell();
  s.at(first,s.cell(),0);
  if(way==='error'){s.at(moving,el,0);s.made[0].error={code:4};s.made[0].onerror()}
  else{s.at(moving,el,0,{silent:true});s.part.close();s.made[0].refuse=['NotAllowedError'];s.at(moving,el,0,{silent:true});await settle()}
  const [v]=s.made;
  assert.deepEqual([v.src,v.home,v.shown()],[undefined,null,false],way);
  const plays=v.plays;s.at(moving,el,5);s.at(moving,el,6,{jump:true});assert.equal(v.plays,plays,way);
  // The next video, and this one in the next round of a screensaver, get their chance.
  s.at(second,s.cell(),0);assert.equal(v.src,'/v/2');s.part.close();s.at(moving,s.cell(),0);assert.equal(v.src,'/v/1');
 }
});
for(const name of ['NotAllowedError','AbortError'])test('when the browser wants a press before sound, the video goes on in silence and the show says so: '+name,async()=>{
 const s=show(),el=s.cell();
 s.at(moving,el,0);s.part.close();
 const [v]=s.made;v.refuse=[name];
 s.at(moving,el,0);await settle();
 assert.deepEqual([s.asked,v.muted,v.paused,v.src],[['sound'],true,false,'/v/1']);
});
test('leaving or pausing a video that is still starting is no failure',async()=>{
 for(const stop of [(s,el)=>s.part.leave(.8),(s,el)=>s.at(moving,el,0,{playing:false,jump:true})]){
  const s=show(),el=s.cell();
  s.at(moving,el,0);s.part.close();
  const [v]=s.made;v.refuse=['AbortError'];s.at(moving,el,0);stop(s,el);await settle();
  assert.deepEqual([s.asked,v.src,v.muted],[[],'/v/1',false]);
 }
});
for(const lang of ['','.uk'])test('the editor marks videos and counts them apart'+lang,()=>{
 const src=fs.readFileSync('dist/highlight-editor'+lang+'.js','utf8'),uk=!!lang;
 const part=src.slice(src.indexOf(' const mark='),src.indexOf(' let visit=0'))+src.slice(src.indexOf(' function itemCard('),src.indexOf(' // While a video is made'));
 const words={photo:uk?'фото':'photos',video:uk?'відео':'videos'},count=(n,type)=>n+' '+words[type];
 const Locale={content:String,locale:'en-GB',count};
 const ctx={AdminCounts:vm.runInNewContext(fs.readFileSync('dist/admin-counts.js','utf8')+'AdminCounts',{Locale}),esc:String,fmt:String,button:(action,label)=>label,Locale,trackTime:n=>'0:'+String(Math.round(n)).padStart(2,'0')};
 vm.runInNewContext(part+';this.itemCard=itemCard;this.strip=strip;this.itemWords=itemWords',ctx);
 const still={photo:'p',thumb:'/p',date:'2020'},clip={...still,photo:'v',media:'video',seconds:10};
 assert.match(ctx.itemCard(clip,0,'',2),uk?/Дивитися з цього відео.*Відео · 0:10/s:/Watch from this video.*Video · 0:10/s);
 assert.doesNotMatch(ctx.itemCard(still,0,'',2),/hl-film-mark/);
 assert.equal(ctx.strip([still,clip]).match(/hl-film-mark/g).length,1);
 assert.deepEqual([ctx.itemWords(8,1),ctx.itemWords(0,2),ctx.itemWords(0)],uk?['8 фото, 1 відео','2 відео','0 фото']:['8 photos, 1 videos','2 videos','0 photos']);
});
