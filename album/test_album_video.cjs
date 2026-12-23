const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('dist/album-video.js','utf8');
const film={id:'upload-v',media:'video',src:'/m/v/full',preview:'/m/v/preview',play:'/m/v/play',seconds:65.4,width:720,height:1280,date:'2026-07-04T18:30:05'};
const photo={id:'photo a',src:'/m/p.jpg',preview:'/m/p-800.jpg',date:'2026-07-04T18:31:00'};

/* The viewer of the page with made-up elements: what the browser would show, load and focus. */
function viewer(lang='en'){
 const doc={activeElement:null,fullscreenElement:null};
 function element(tag){
  const on={},el={tag,on,hidden:false,attributes:{},textContent:'',style:{setProperty(k,v){this[k]=v}},
   addEventListener:(type,f)=>(on[type]||=[]).push(f),fire:(type,event={})=>(on[type]||[]).forEach(f=>f(event)),
   setAttribute(k,v){this.attributes[k]=v},removeAttribute(k){delete this[k];delete this.attributes[k]},
   focus(){doc.activeElement=el},after(next){nodes['#'+next.id]=next;next.shown=true},
   remove(){delete nodes['#'+el.id];el.shown=false;if(doc.activeElement===el)doc.activeElement=null},
   calls:[],paused:true,readyState:0,pause(){el.calls.push('pause')},load(){el.calls.push('load '+(el.src||'nothing'))},play(){el.paused=false;el.calls.push('play');return Promise.resolve()},
   getBoundingClientRect:()=>({bottom:600})};
  return el;
 }
 const nodes=Object.fromEntries(['#lightbox','#light-image','#light-status','.light-next','.light-caption','.light-download','.light-fav'].map(s=>[s,element(s)]));
 nodes['#lightbox'].open=true;nodes['#lightbox'].showModal=()=>{nodes['#lightbox'].open=true};
 const loaded=[],$=s=>nodes[s]||null;
 const ctx={console,Intl,Locale:{lang,eventTitle:e=>e.title},document:Object.assign(doc,{querySelector:$,createElement:element}),$,loaded,
  Image:class{set src(v){loaded.push(v)}}};
 ctx.window=ctx;vm.createContext(ctx);vm.runInContext(source,ctx);
 return {ctx,nodes,doc,loaded,V:ctx.AlbumVideo,video:()=>nodes['#light-video']};
}

test('the length of a video is short on the badge and in words for a screen reader',()=>{
 const en=viewer().V,uk=viewer('uk').V;
 assert.deepEqual([0.2,59.6,65.4,3599.7,3725].map(en.clock),['0:01','1:00','1:05','1:00:00','1:02:05']);
 assert.deepEqual([1,62,120,3725].map(en.spoken),['1 second','1 minute 2 seconds','2 minutes','1 hour 2 minutes 5 seconds']);
 assert.deepEqual([1,62,300,7321].map(uk.spoken),['1 секунда','1 хвилина 2 секунди','5 хвилин','2 години 2 хвилини 1 секунда']);
});
test('a tile says that it is a video; a photo gets no badge',()=>{
 const en=viewer().V,uk=viewer('uk').V;
 assert.equal(en.label(film,'4 July'),'Open video, 1 minute 5 seconds, 4 July');
 assert.equal(uk.label(film),'Відкрити відео, 1 хвилина 5 секунд');
 assert.equal(en.label({media:'video'}),'Open video');
 assert.equal(en.badge(photo,true),'');
 assert.match(en.badge(film),/^<span class="video-badge" aria-hidden="true">.*1:05<\/span>$/);
 assert.match(uk.badge(film,true),/<span class="sr-only">Відео, 1 хвилина 5 секунд<\/span>$/);
 assert.doesNotMatch(en.badge({media:'video',seconds:'<b>'}),/<b>|NaN/);
});
test('Save hands out the copy for watching, named by the time of the video',()=>{
 const {V,nodes}=viewer(),link=nodes['.light-download'];
 V.save(link,film);
 assert.deepEqual([link.href,link.download,link.title],['/m/v/play','2026-07-04_18-30-05.mp4','Download this video']);
 V.save(link,photo);
 assert.deepEqual([link.href,link.download,link.attributes['aria-label']],['/api/download/photo/photo%20a','','Download this photo']);
 assert.deepEqual(['2026-07-04','2026-07-04T18:30','2026',undefined].map(date=>V.fileName({date})),['2026-07-04.mp4','2026-07-04_18-30-00.mp4','video.mp4','video.mp4']);
});
test('a video waits for the person, and leaving it ends its transfer',()=>{
 const {V,nodes,doc,video}=viewer(),picture=nodes['#light-image'];
 assert.equal(V.show(film,'Seaside'),true);
 const player=video();
 assert.deepEqual([player.src,player.poster,player.preload,player.controls,player.playsInline,player.autoplay,player.muted],['/m/v/play','/m/v/full','none',true,true,undefined,undefined]);
 assert.deepEqual(player.calls,[]);
 assert.equal(player.attributes['aria-label'],'Seaside, 1 minute 5 seconds');
 assert.equal(player.style['--video-shape'],'0.5625');
 assert.equal(player.style.maxWidth,3*film.width+'px','a small video stays small');
 assert.equal(picture.hidden,true);
 player.focus();
 assert.equal(V.show(photo,'Seaside'),false);
 assert.deepEqual([player.calls,player.shown,picture.hidden],[['pause','load nothing'],false,false]);
 assert.equal(doc.activeElement,nodes['.light-next'],'the arrow keys reach the viewer again');
 // The viewer closes: the cross, Esc and Back all end in this event. One that comes late does not stop a newer video.
 V.show(film,'');const second=video();
 nodes['#lightbox'].fire('close');assert.equal(video(),second);
 nodes['#lightbox'].open=false;nodes['#lightbox'].fire('close');
 assert.deepEqual([video(),second.calls],[undefined,['pause','load nothing']]);
});
test('a video that cannot play leaves its picture and one sentence; an old error changes nothing',()=>{
 for(const [lang,text] of [['en','This video cannot be played right now.'],['uk','Це відео зараз не вдається відтворити.']]){
  const {V,nodes,video}=viewer(lang);
  V.show(film,'');const first=video();first.fire('error');
  assert.deepEqual([video(),nodes['#light-image'].hidden,nodes['#light-image'].src,nodes['#light-status'].textContent],[undefined,false,'/m/v/full',text]);
  V.show(film,'');assert.equal(nodes['#light-status'].textContent,'');
  first.fire('error');
  assert.ok(video());assert.equal(nodes['#light-status'].textContent,'');
 }
});
test('a click on the picture starts a video that is not loaded; the controls keep their own clicks',()=>{
 const {V,video}=viewer();V.show(film,'');
 video().fire('click',{clientY:580});assert.deepEqual(video().calls,[]);
 video().fire('click',{clientY:200});assert.deepEqual(video().calls,['play']);
 video().fire('click',{clientY:200});assert.deepEqual(video().calls,['play']);
 Object.assign(video(),{paused:true,readyState:4});
 video().fire('click',{clientY:200});assert.deepEqual(video().calls,['play'],'from here on the browser does it itself');
});
test('the time slider keeps its keys and swipes, and everything in full screen',()=>{
 const {V,doc,nodes,video}=viewer(),touch=y=>({target:video(),touches:[{clientX:9,clientY:y}]});
 assert.equal(V.owns({target:nodes['.light-next']}),false);
 V.show(film,'');
 assert.equal(V.owns({target:nodes['.light-next']}),false);
 assert.equal(V.owns({target:video()}),true);
 assert.deepEqual([touch(590),touch(505),touch(300)].map(V.owns),[true,true,false]);
 doc.fullscreenElement=video();assert.equal(V.owns(touch(300)),true);doc.fullscreenElement=null;
 video().webkitDisplayingFullscreen=true;assert.equal(V.owns(touch(300)),true);
});
test('the viewer of the page walks through photos and videos in both languages',()=>{
 for(const name of ['app.js','app.uk.js']){
  const {ctx,nodes,loaded,V,video}=viewer(name==='app.js'?'en':'uk'),app=fs.readFileSync('dist/'+name,'utf8');
  Object.assign(ctx,{favourites:new Map([['upload-v','2026']]),canDownload:true,photoDateLabel:()=>'4 July',photoFullDate:()=>'4 July 2026',
   state:{current:{title:'Seaside'},lightPhotos:[photo,film],lightIndex:1},retryFullPhoto(){}});
  const cut=(from,to)=>app.slice(app.indexOf(from),app.indexOf(to));
  vm.runInContext(cut('let lightVersion=0','function openLight')+cut('function renderLight(){','// A heart on a photo')+cut('function renderLightHeart','// The event behind')+cut('function stepLight','function renderPlaces'),ctx);
  ctx.renderLight();
  assert.ok(video());assert.deepEqual(loaded,[],'neither the photo loader nor the copy');
  assert.equal(nodes['.light-caption'].textContent,'2 / 2 · 4 July 2026');
  assert.equal(nodes['.light-fav'].attributes['aria-pressed'],'true');
  assert.equal(nodes['.light-download'].href,'/m/v/play');
  ctx.stepLight(1);
  assert.equal(video(),undefined);assert.deepEqual(loaded,['/m/p.jpg']);
  assert.equal(nodes['#light-image'].src,'/m/p-800.jpg');
  assert.equal(nodes['.light-fav'].attributes['aria-pressed'],'false');
  assert.match(app,/onkeydown=e=>\{if\(AlbumVideo\.owns\(e\)\)return;/);
  assert.match(app,/touches\.length===1&&!AlbumVideo\.owns\(e\)/);
 }
});
test('an administrator reads when the date is only the one in the file',async()=>{
 for(const [lang,words] of [['en',' · Date from the file, may be wrong'],['uk',' · Дата з файлу, може бути неправильною']])for(const [admin,said,expected] of [[true,film.date,words],[true,'2020-01-01T00:00:00',''],[true,'',''],[false,film.date,'']]){
  const {ctx,nodes,V}=viewer(lang),asked=[];
  ctx.fetch=async url=>{asked.push(url);return {ok:true,json:async()=>({uncertain:said})}};
  V.admin=admin;V.show(film,'Seaside');nodes['.light-caption'].textContent='1 / 1';
  await new Promise(setImmediate);
  assert.equal(nodes['.light-caption'].textContent,'1 / 1'+expected);
  assert.deepEqual(asked,admin?['/api/admin/videos/v/date']:[]);
 }
 const {ctx,nodes,V}=viewer();ctx.fetch=async()=>({ok:true,json:async()=>({uncertain:film.date})});V.admin=true;
 V.show(film,'Seaside');V.show(photo,'Seaside');nodes['.light-caption'].textContent='2 / 2';await new Promise(setImmediate);
 assert.equal(nodes['.light-caption'].textContent,'2 / 2','the next photo is open already');
});
test('the site build knows every script and style of the album page',()=>{
 const build=fs.readFileSync('refresh_static_frontend.py','utf8');
 for(const page of ['index.html','uk.html']){
  const names=[...fs.readFileSync('dist/'+page,'utf8').matchAll(/(?:src|href)="\/([\w.-]+\.(?:js|css))"/g)].map(m=>m[1]).filter(n=>!n.startsWith('theme-'));
  assert.ok(names.indexOf('album-video.js')>0&&names.indexOf('album-video.js')<names.length-1);
  for(const name of names)assert.ok(build.includes(`'${name}'`),name);
 }
});
test('the count beside a person names photos and videos in both languages',()=>{
 for(const name of ['app.js','app.uk.js']){
  const uk=name==='app.uk.js',{ctx,nodes}=viewer(uk?'uk':'en'),app=fs.readFileSync('dist/'+name,'utf8'),AlbumCore=require('./dist/album-core.js');
  ctx.document.querySelectorAll=()=>[];
  const any=()=>({innerHTML:'',textContent:'',setAttribute(){},addEventListener(){},classList:{toggle(){}}}),member={id:'anna',label:'Anna'},group={id:'family',label:'Family'};
  Object.assign(ctx,{$:key=>nodes[key]||=any(),esc:text=>String(text),yearLabel:text=>text,groupLabels:{},familyIsAll:()=>true,eventCount:String,visible:e=>e.photos,itemCount:items=>AlbumCore.itemWords(items,uk?'uk':'en'),
   state:{family:['anna'],match:'any',place:'all',query:'',year:'2026',expandedGroups:new Set(),events:[{photos:[{people:['anna']},{people:['anna'],media:'video'},{people:[],media:'video'}]}]},
   FamilyFilter:{members:[member],unhidden:e=>e.photos,people:p=>p.people,nonEmptyGroups:()=>[group],groupMembers:()=>[member],groups:[group],groupState:()=>'all'}});
  vm.runInContext(app.slice(app.indexOf('function renderFamily('),app.indexOf('\n}\n',app.indexOf('function renderFamily('))+3),ctx);
  ctx.renderFamily([]);
  const html=nodes['#family-members'].innerHTML;
  assert.ok(html.includes(uk?'title="Anna · 2026: 1 фото, 1 відео"':'title="Anna · 2026: 1 photo, 1 video"'),html);
  assert.match(html,/member-count" aria-hidden="true">2</);
 }
});
