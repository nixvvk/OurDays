const test=require('node:test'),assert=require('node:assert/strict'),C=require('./dist/album-core'),F=require('./dist/family-filter');
test('URL roundtrip preserves mode, family, place and year',()=>{const s={year:'2018',place:'Portugal',family:['anna','ben'],match:'all',fromLink:true,query:'sea',kind:'trip',mode:'places',fav:true};assert.deepEqual(C.urlState(C.searchState(s),[{year:'2026'},{year:'2018'}]),s);assert.equal(C.urlState('?year=2018',[{year:'2018'}]).fav,false);assert.ok(!C.searchState({...s,fav:false}).includes('fav'))});
test('default mode is groups with saved prefs, while link people param overrides without mutating saved prefs',()=>{
 const saved={excludedGroups:['friends'],members:{ben:false}};
 const def=C.urlState('',[{year:'2020'}],saved);
 assert.equal(def.match,'groups');
 assert.equal(def.fromLink,false);
 assert.deepEqual(def.family,['anna','mia','leo','zoe']);
 const linked=C.urlState('?people=anna,ben',[{year:'2020'}],saved);
 assert.equal(linked.match,'any');
 assert.equal(linked.fromLink,true);
 assert.deepEqual(linked.family,['anna','ben']);
 assert.deepEqual(saved,{excludedGroups:['friends'],members:{ben:false}});
 assert.deepEqual(C.urlState('?people=',[{year:'2020'}]).family,[]);
 assert.equal(C.searchState({year:'2020',match:'groups',fromLink:false,family:['anna'],place:'all',query:'',kind:'all',mode:'album',fav:false}),'?year=2020');
});
test('unknown year falls back to newest',()=>assert.equal(C.urlState('?year=1999',[{year:'2026'}]).year,'2026'));
test('place and exact family apply together',()=>{const e={photos:[{id:'a',people:['Anna','Бенджамін Сміт'],country:'Spain'},{id:'b',people:['Anna','Бенджамін Сміт','Mia'],country:'Spain'},{id:'c',people:['Anna','Бенджамін Сміт'],country:'Португалія'}]};assert.deepEqual(C.visible(e,['anna','ben'],'Spain','all').map(p=>p.id),['a']);assert.equal(C.visible(e,['anna'],'Spain','any').length,2)});
test('year facets reflect either mode and place',()=>{const year={facets:{A:{'anna,ben':5,'anna,ben,mia':4,'':2,'sam':3},B:{'anna,ben':3}}};assert.equal(C.countYear(year,['anna','ben'],'all','all'),8);assert.equal(C.countYear(year,['anna','ben'],'A','all'),5);assert.equal(C.countYear(year,['anna','ben'],'A','any'),9);assert.equal(C.countYear(year,['anna','ben'],'A','groups'),11);assert.equal(C.countYear(year,[],'A','groups'),2);assert.equal(C.countYear(year,F.all(),'all','all'),0);assert.equal(C.countYear(year,[]),0)});
test('year and place facet counts match timeline visibility for unnamed-pet photos when Pets is toggled',()=>{
 const ff=F.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],group:'family'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends'},
   {id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet',group:'pets'}
  ]
 });
 const events=[
  {id:'e1',country:'Spain',photos:[
   {id:'p-anna',people:['Anna'],country:'Spain'},
   {id:'p-friend',people:['Sam'],country:'Spain'},
   {id:'p-pet-unnamed',people:[],pet:true,country:'Spain'},
   {id:'p-land',people:[],country:'Spain'}
  ]},
  {id:'e2',country:'Italy',photos:[
   {id:'p-pet-italy',people:[],pet:true,country:'Italy'}
  ]}
 ];
 // Build facets the exact same way app.js and hosting/uploads.py do (using facetKey).
 const facets={};
 for(const e of events)for(const p of ff.unhidden(e)){
  const c=C.photoCountry(p,e),k=ff.facetKey(p);
  facets[c]??={};facets[c][k]=(facets[c][k]||0)+1;
 }
 assert.equal(facets.Spain[':pet'],1);
 assert.equal(facets.Italy[':pet'],1);
 const year={year:'2026',facets};
 const timelineCount=(sel,place,prefs)=>events.reduce((n,e)=>n+ff.visible(e,sel,'groups',prefs).filter(p=>place==='all'||C.photoCountry(p,e)===place).length,0);
 // Pets ON (default): timeline & counts both include unnamed-pet photos (Spain: 3, Italy: 1, all: 4).
 const petsOn=ff.defaultPrefs();
 const selOn=ff.selectedFromPrefs(petsOn);
 for(const place of ['all','Spain','Italy']){
  assert.equal(C.countYear(year,selOn,place,'groups',petsOn,ff),timelineCount(selOn,place,petsOn));
 }
 assert.equal(C.countYear(year,selOn,'all','groups',petsOn,ff),4);
 // Pets OFF: timeline hides unnamed-pet photos AND year/place counts agree (Spain: 2, Italy: 0, all: 2).
 const petsOff=ff.toggleGroup('pets',petsOn);
 const selOff=ff.selectedFromPrefs(petsOff);
 for(const place of ['all','Spain','Italy']){
  assert.equal(C.countYear(year,selOff,place,'groups',petsOff,ff),timelineCount(selOff,place,petsOff));
 }
 assert.equal(C.countYear(year,selOff,'all','groups',petsOff,ff),2);
 assert.equal(C.countYear(year,selOff,'Italy','groups',petsOff,ff),0);
});
test('card titles drop the repeated year and report their own dates',()=>{const en=['January','October','December'],uk=['січня','листопада','грудня'];assert.deepEqual(C.cardTitle('Porto · 7–13 December 2026','2026',en),{title:'Porto · 7–13 December',dated:true});assert.deepEqual(C.cardTitle('Порту · 30 листопада — 6 грудня 2026','2026',uk),{title:'Порту · 30 листопада — 6 грудня',dated:true});assert.deepEqual(C.cardTitle('December in Braga','2026',en),{title:'December in Braga',dated:false});assert.deepEqual(C.cardTitle('New Year 2025','2026',en),{title:'New Year 2025',dated:false});assert.deepEqual(C.cardTitle('2026','2026',en),{title:'2026',dated:false});assert.deepEqual(C.cardTitle('Trip','2026',[]),{title:'Trip',dated:false})});
test('a photo without its own place falls back to country, event place, then the English marker',()=>{assert.equal(C.photoPlace({place:'Braga'},{}),'Braga');assert.equal(C.photoPlace({place:'Location on the map',country:'Portugal'},{}),'Portugal');assert.equal(C.photoPlace({},{place:'Porto'}),'Porto');assert.equal(C.photoPlace({},{}),'Location not yet set');assert.equal(C.photoCountry({country:'Spain',place:'Girona'},{}),'Spain')});
test('stack covers preserve order and stay grouped when the shown photo is filtered out or hidden',()=>{
 const alt={id:'a'},single={id:'b'},cover={id:'c'};
 const stacks=[{id:'one',cover:'c',alternate:'a'}];
 assert.deepEqual(C.stackTiles([alt,single,cover],stacks),[{photo:cover,alternate:alt,others:[alt],stack:'one'},{photo:single}]);
 // A stack of three: the shown photo stands for all; a filtered-out member just leaves the stack; without its shown photo the next remaining frame stands in.
 const third={id:'d'},three=[{id:'big',cover:'c',alternate:'a',photos:['c','a','d']}];
 assert.deepEqual(C.stackTiles([alt,single,cover,third],three),[{photo:cover,alternate:alt,others:[alt,third],stack:'big'},{photo:single}]);
 assert.deepEqual([...C.tucked([alt,single,cover,third],three)],['a','d']);
 assert.deepEqual(C.stackTiles([single,cover,third],three),[{photo:single},{photo:cover,alternate:third,others:[third],stack:'big'}]);
 assert.deepEqual(C.stackTiles([alt,third],three),[{photo:alt,alternate:third,others:[third],stack:'big'}]);
 assert.deepEqual([...C.tucked([alt,third],three)],['d']);
 assert.deepEqual(C.stackTiles([alt,single],stacks),[{photo:alt},{photo:single}]);
 assert.deepEqual(C.stackTiles([cover]),[{photo:cover}]);
 // A series of 12 without its shown photo stays one tile in existing order, does not mutate the saved stack, and restores the cover when it returns.
 const twelve=Array.from({length:12},(_,i)=>({id:'p'+(i+1),people:i===0?['Ben']:['Anna']}));
 const series=[{id:'burst',cover:'p1',alternate:'p2',photos:twelve.map(p=>p.id)}];
 const filtered=C.visible({photos:twelve},['anna'],'all','any');
 const tiles=C.stackTiles(filtered,series);
 assert.equal(tiles.length,1);
 assert.equal(tiles[0].photo.id,'p2');
 assert.deepEqual(tiles[0].others.map(p=>p.id),twelve.slice(2).map(p=>p.id));
 assert.equal(C.tucked(filtered,series).size,10);
 assert.equal(series[0].cover,'p1');
 assert.equal(series[0].photos.length,12);
 const restored=C.stackTiles(twelve,series);
 assert.equal(restored.length,1);
 assert.equal(restored[0].photo.id,'p1');
 assert.equal(restored[0].others.length,11);
});
test('a crop is held where the faces are',()=>{
 const near=(got,want)=>got.forEach((v,i)=>assert.ok(Math.abs(v-want[i])<1e-9,`${got} vs ${want}`));
 // A portrait photo (3:4) in a 4:3 card shows 56% of its height. Faces near the top: the crop starts at the top.
 near(C.cropPosition(3/4,4/3,[.5,.2]),[.5,0]);
 // Faces in the middle stay in the middle; faces low in the picture pull the crop down, never past the edge.
 near(C.cropPosition(3/4,4/3,[.5,.5]),[.5,.5]);near(C.cropPosition(3/4,4/3,[.5,.95]),[.5,1]);
 near(C.cropPosition(3/4,4/3,[.5,.4]),[.5,(.4-.5625/2)/(1-.5625)]);
 // A wide photo in a tall tile is cropped left and right instead.
 near(C.cropPosition(4/3,3/4,[.6,.5]),[(.6-.5625/2)/(1-.5625),.5]);near(C.cropPosition(4/3,3/4,[.8,.5]),[1,.5]);
 // Without a focus: a crop that cuts top and bottom leans upward, one that cuts the sides stays centred.
 near(C.cropPosition(3/4,4/3,null),[.5,.35]);near(C.cropPosition(4/3,3/4,null),[.5,.5]);
 // The same shape as the frame, or nonsense, needs no shift.
 near(C.cropPosition(4/3,4/3,[.1,.1]),[.5,.5]);near(C.cropPosition(0,4/3,[.1,.1]),[.5,.5]);
});
test('the archive follows the earliest year without changing the newest default or person filters',()=>{
 const years=C.sortYears([{year:'unknown'},{year:'2004'},{year:'1975'}]);
 assert.deepEqual(C.navigationYears(years).map(y=>y.year),['2004','1975','unknown']);
 const mixed=[{year:'unknown'},{year:'1975'},{year:'2004'}];
 assert.deepEqual(C.navigationYears(mixed),years);
 assert.equal(mixed[0].year,'unknown');
 assert.deepEqual(C.navigationYears(mixed.slice(1)),years.slice(0,2));
 assert.deepEqual(C.navigationYears(mixed.slice(0,1)),[{year:'unknown'}]);
 assert.deepEqual(C.navigationYears([]),[]);
 assert.equal(C.urlState('',years).year,'2004');
 assert.equal(C.urlState('?year=unknown',years).year,'unknown');
 const p={id:'p',date:'',people:[]},event={photos:[p]};
 assert.deepEqual(C.visible(event,[],'all','groups'),[p]);
 assert.deepEqual(C.visible(event,['anna'],'all','any'),[]);
 assert.equal(C.countYear({facets:{here:{'':1}}},[],'all','groups'),1);
});
test('unknown year sorts last and uses configured or default old photos title in both languages',()=>{
 const sorted=C.sortYears([{year:'unknown'},{year:'2020'},{year:'2026'},{year:'1975'}]);
 assert.deepEqual(sorted.map(y=>y.year),['2026','2020','1975','unknown']);
 assert.equal(C.yearLabel('unknown',null,'en'),'Old photos');
 assert.equal(C.yearLabel('unknown',null,'uk'),'Старі фото');
 assert.equal(C.yearLabel('2026',null,'en'),'2026');
 const custom={site:{sourceLanguage:'en',oldPhotosTitle:{en:'Family archive',uk:'Родинний архів'}}};
 assert.equal(C.yearLabel('unknown',custom,'en'),'Family archive');
 assert.equal(C.yearLabel('unknown',custom,'uk'),'Родинний архів');
 const fallback={site:{sourceLanguage:'en',oldPhotosTitle:{en:'Scanned prints'}}};
 assert.equal(C.yearLabel('unknown',fallback,'uk'),'Scanned prints');
});
test('year-only and unknown dates never invent 1 January or Invalid Date',()=>{
 assert.equal(C.datePrecision({date:'1975',datePrecision:'year'}),'year');
 assert.equal(C.datePrecision({date:'',datePrecision:'unknown'}),'unknown');
 assert.equal(C.datePrecision({start:'1975'}),'year');
 assert.equal(C.datePrecision({start:''}),'unknown');
 assert.equal(C.datePrecision({date:'2026-07-18'}),'exact');
 assert.equal(C.formatDate('1975','year','en-GB'),'1975');
 assert.equal(C.formatDate('1975-01-01','year','en-GB'),'1975');
 assert.equal(C.formatDate('','unknown','en-GB'),'');
 assert.equal(C.formatDate('bad-date','exact','en-GB'),'');
 assert.equal(C.formatRange({start:'1975',end:'1975',datePrecision:'year'},'en-GB'),'1975');
 assert.equal(C.formatRange({start:'1975',end:'1978',datePrecision:'year'},'en-GB'),'1975 — 1978');
 assert.equal(C.formatRange({start:'',end:'',datePrecision:'unknown'},'en-GB'),'');
 assert.equal(C.groupKey({start:'1975',datePrecision:'year'}),'year');
 assert.equal(C.groupKey({start:'',datePrecision:'unknown'}),'unknown');
 assert.equal(C.groupKey({start:'2026-07-18'}),6);
 assert.deepEqual(C.cardTitle('Summer box','unknown',['January']),{title:'Summer box',dated:false});
});

test('a loaded cover without face or manual focus uses a contrasting subject, or the upper third',()=>{
 const pixels=new Uint8ClampedArray(16*16*4);
 const img={naturalWidth:480,complete:true};
 assert.equal(C.subjectPoint(pixels),null);
 assert.deepEqual(C.coverFocus(img),[.5,1/3]);
 for(let y=10;y<14;y++)for(let x=2;x<6;x++)pixels[(y*16+x)*4]=200;
 assert.deepEqual(C.subjectPoint(pixels),[.25,.75]);
 let samples=0;
 const ctx={drawImage(){samples++},getImageData(){return {data:pixels}}};
 const loaded={...img,ownerDocument:{createElement:()=>({getContext:()=>ctx})}};
 assert.deepEqual(C.coverFocus(loaded),[.25,.75]);
 assert.deepEqual(C.coverFocus(loaded),[.25,.75]);
 assert.equal(samples,1);
});
test('counts name photos and videos in both languages',()=>{
 const film={media:'video'},words=(photos,videos)=>['en','uk'].map(lang=>C.itemWords([...Array(photos).fill({}),...Array(videos).fill(film)],lang));
 assert.deepEqual(words(1,0),['1 photo','1 фото']);
 assert.deepEqual(words(8,0),['8 photos','8 фото']);
 assert.deepEqual(words(0,0),['0 photos','0 фото']);
 assert.deepEqual(words(0,1),['1 video','1 відео']);
 assert.deepEqual(words(0,2),['2 videos','2 відео']);
 assert.deepEqual(words(8,1),['8 photos, 1 video','8 фото, 1 відео']);
 assert.deepEqual(words(1,21),['1 photo, 21 videos','1 фото, 21 відео']);
});
test('a year counts its videos under every filter, and the hearts on their own',()=>{
 const everyone=['anna','ben','mia','leo','zoe'],[one,two]=everyone,film={media:'video',country:'Italy'};
 const events=[{id:'e',hiddenPhotos:['gone'],photos:[{id:'a',people:[one],country:'Spain'},{id:'b',people:[two],country:'Italy'},{...film,id:'v',people:[one]},{...film,id:'w',people:[]},{...film,id:'gone',people:[one]}]},{id:'empty',photos:[]}];
 const year={year:'2026',...C.yearCounts(events)},words=(...filters)=>C.yearWords(year,filters,null,'en').words;
 assert.deepEqual([year.photos,year.events,year.places],[4,1,{Spain:1,Italy:3}]);
 assert.equal(words(everyone,'all','groups'),'2 photos, 2 videos');
 assert.equal(words(everyone,'Spain','groups'),'1 photo');
 assert.equal(words(everyone,'Italy','groups'),'1 photo, 2 videos');
 assert.equal(words([one],'Italy','any'),'1 video');
 for(const family of [everyone,[one],[two],[]])for(const place of ['all','Italy','Spain'])for(const match of ['any','all','groups'])
  assert.equal(words(family,place,match),C.itemWords(events.flatMap(e=>C.visible(e,family,place,match)),'en'),`${family} ${place} ${match}`);
 // The catalog of an older server has no videos in it.
 assert.deepEqual(C.yearWords({year:'2026',facets:year.facets},[everyone,'all','groups'],null,'en'),{count:4,words:'4 photos'});
 const hearts={photos:{a:'2026',v:'2026',x:'2025'},videos:['v']};
 assert.deepEqual(C.yearWords(year,[[],'Spain','any'],hearts,'uk'),{count:2,words:'1 фото, 1 відео'});
 assert.equal(C.yearWords(year,[everyone],{photos:{}},'en').words,'0 photos');
});
test('the album page takes its counts from one place; only similar photos and highlights count photos alone',()=>{
 for(const name of ['app.js','app.uk.js']){
  const app=require('node:fs').readFileSync('dist/'+name,'utf8');
  assert.deepEqual([...app.matchAll(/photoCount\(([\w.]+)\)/g)].map(m=>m[1]),['photos.length','h.itemCount'],name);
  assert.equal(app.match(/itemCount\(/g).length,6,name);
 }
});
