const test=require('node:test'),assert=require('node:assert');
const {visibleEvents,moveInGrid,stepFilterNav,initialFocus,statusCounts,cardBadge,dateRange,keyName}=require('./dist/tv.js');
const FamilyFilter=require('./dist/family-filter.js');
const photo=id=>({id,src:'/media/'+id+'.jpg'});

test('removed events and hidden photos are never shown',()=>{
 const events=[
  {id:'a',start:'2026-01-01',end:'2026-01-01',cover:'a2',photos:[photo('a1'),photo('a2')],hiddenPhotos:['a2']},
  {id:'b',start:'2026-02-01',end:'2026-02-01',photos:[photo('b1')],deleted:true},
  {id:'c',start:'2026-03-01',end:'2026-03-02',cover:'c1',photos:[photo('c1')]},
  {id:'d',start:'2026-04-01',end:'2026-04-01',photos:[photo('d1')],hiddenPhotos:['d1']},
  {id:'e',start:'2026-05-01',end:'2026-05-01',photos:[photo('e1'),photo('e2')]}];
 const edits={e:{deleted:true},c:{title:'Renamed',hiddenPhotos:[]},a:{hiddenPhotos:['a2']}};
 const shown=visibleEvents(events,edits);
 assert.deepStrictEqual(shown.map(e=>e.id),['c','a']);
 assert.deepStrictEqual(shown[1].photos.map(p=>p.id),['a1']);
 assert.strictEqual(shown[1].coverPhoto.id,'a1','hidden cover falls back to a visible photo');
 assert.strictEqual(shown[0].title,'Renamed');
});
test('shared edit can hide a photo the year data still lists',()=>{
 const shown=visibleEvents([{id:'a',start:'2026-01-01',photos:[photo('a1'),photo('a2')]}],{a:{hiddenPhotos:['a1']}});
 assert.deepStrictEqual(shown[0].photos.map(p=>p.id),['a2']);
});
test('the card of this day follows the people filter and names the years of its photos',()=>{
 const {memoryCard}=require('./dist/tv.js'),shot=(id,date,people=[])=>({...photo(id),date,people});
 const events=['2025','2022','2020','2018'].map((y,i)=>({id:y,start:y+'-12-20',cover:'c'+i,photos:[shot('c'+i,y+'-12-24T10:00:00')]}));
 const [card]=memoryCard({near:false,events},{mode:'any'},false);
 assert.equal(card.title,'On this day');assert.equal(card.line,'2025 · 2022 · 2020 …');
 assert.deepEqual(card.events.map(e=>e.id),['2025','2022','2020','2018']);
 // Around New Year the photo's own year counts, not the year of the anniversary.
 const [around]=memoryCard({near:true,events:[{id:'n',start:'2020-12-30',photos:[shot('n','2020-12-30T10:00:00')]}]},{mode:'any'},true);
 assert.equal(around.title,'Приблизно цими днями');assert.equal(around.line,'2020');
 assert.deepEqual(memoryCard({near:false,events},{people:['nobody'],mode:'any'},false),[]);
 assert.deepEqual(memoryCard(null,{mode:'any'},false),[]);
});
test('pending short trips stay off both TV views',()=>{
 const e={id:'stop',start:'2025-01-03',kind:'trip',shortTrip:true,photos:[photo('x')]};
 for(const trips of [true,false]){
  assert.equal(visibleEvents([e],{},{trips}).length,0);
  assert.equal(visibleEvents([{...e,shortTrip:false}],{},{trips}).length,1);
 }
});
// TV browsers are years behind. `?.` and `??` are in use since the first version; anything newer would leave the page empty.
test('the scripts of the TV page use no JavaScript that is newer than what they already need',()=>{
 const fs=require('node:fs'),scripts=[...fs.readFileSync('dist/tv.html','utf8').matchAll(/<script[^>]* src="\/([\w-]+\.js)"/g)].map(m=>m[1]);
 assert.ok(scripts.includes('album-core.js')&&scripts.includes('tv.js'));
 for(const name of scripts)assert.doesNotMatch(fs.readFileSync('dist/'+name,'utf8'),/\?\?=|\|\|=|&&=|\.(?:at|replaceAll|findLast|findLastIndex|toSorted|toReversed|hasOwn|any)\(|structuredClone|static\s*\{|\(\?<[=!]/,name);
});
test('newest event first',()=>{
 const shown=visibleEvents([{id:'old',start:'2026-01-01',photos:[photo('1')]},{id:'new',start:'2026-06-01',photos:[photo('2')]}],{});
 assert.deepStrictEqual(shown.map(e=>e.id),['new','old']);
});
test('grid movement with the remote',()=>{
 assert.strictEqual(moveInGrid(0,10,4,'left'),0);
 assert.strictEqual(moveInGrid(1,10,4,'left'),0);
 assert.strictEqual(moveInGrid(3,10,4,'right'),3,'does not wrap to next row');
 assert.strictEqual(moveInGrid(9,10,4,'right'),9,'stops at last tile');
 assert.strictEqual(moveInGrid(2,10,4,'up'),'up','first row leaves to the year strip');
 assert.strictEqual(moveInGrid(5,10,4,'up'),1);
 assert.strictEqual(moveInGrid(1,10,4,'down'),5);
 assert.strictEqual(moveInGrid(7,10,4,'down'),9,'short last row: jump to last tile');
 assert.strictEqual(moveInGrid(9,10,4,'down'),9);
 assert.strictEqual(moveInGrid(0,0,4,'down'),'up');
});
test('date ranges read naturally',()=>{
 assert.strictEqual(dateRange('2026-07-18','2026-07-18','en-GB'),'18 July 2026');
 assert.strictEqual(dateRange('2026-07-18','2026-07-25','en-GB'),'18 – 25 July 2026');
 assert.strictEqual(dateRange('2026-07-28','2026-08-03','en-GB'),'28 July – 3 August 2026');
 assert.strictEqual(dateRange('2025-12-28','2026-01-03','en-GB'),'28 December 2025 – 3 January 2026');
});
test('remote and keyboard keys map to the same actions',()=>{
 assert.strictEqual(keyName({keyCode:10009}),'back','Samsung Back');
 assert.strictEqual(keyName({key:'Escape'}),'back');
 assert.strictEqual(keyName({keyCode:13}),'ok');
 assert.strictEqual(keyName({keyCode:39}),'right');
 assert.strictEqual(keyName({keyCode:10252}),'playpause');
 assert.strictEqual(keyName({key:'a',keyCode:65}),'');
});

test('trips and people filter photos, counts and covers without changing the source',()=>{
 const pair={...photo('pair'),people:['Anna'],selections:['Ben']};
 const group={...photo('group'),people:['Ben','Anna','Mia']};
 const single={...photo('solo'),people:['Mimi']};
 const trips={id:'trip',kind:'trip',start:'2025-01-02',cover:'solo',photos:[single,group,pair]};
 const home={id:'day',kind:'day',start:'2026-03-04',photos:[pair]};
 const people=['anna','ben'], events=[home,trips];
 assert.deepStrictEqual(visibleEvents(events,{}, {trips:true}).map(e=>e.id),['trip']);
 assert.deepStrictEqual(visibleEvents(events,{}, {people}).map(e=>e.id),['day','trip']);
 const any=visibleEvents(events,{}, {trips:true,people});
 assert.deepStrictEqual(any[0].photos.map(p=>p.id),['group','pair']);
 assert.strictEqual(any[0].coverPhoto.id,'group');
 const only={trips:true,people,mode:'all'};
 assert.deepStrictEqual(visibleEvents(events,{},only)[0].photos,[pair]);
 assert.strictEqual(visibleEvents(events,{},only)[0].coverPhoto.id,'pair');
 assert.deepStrictEqual(visibleEvents(events,{trip:{hiddenPhotos:['pair']}},only),[]);
 assert.deepStrictEqual(visibleEvents(events,{trip:{deleted:true}},only),[]);
 assert.deepStrictEqual(visibleEvents(events,{trip:{kind:'day'}},only),[]);
 assert.strictEqual(trips.photos.length,3);
 assert.strictEqual(trips.cover,'solo');
});

test('a video with the chosen person shows its event, and is the cover only without a photo',()=>{
 const film={...photo('film'),media:'video',people:['Anna']},mia={...photo('mia'),people:['Mia']},anna={...photo('anna'),people:['Anna']};
 const day=photos=>[{id:'day',start:'2026-03-04',cover:'mia',photos}];
 const [alone]=visibleEvents(day([film,mia]),{},{people:['anna']});
 assert.deepStrictEqual([alone.coverPhoto.id,alone.totalPhotos],['film',1]);
 assert.strictEqual(visibleEvents(day([film,mia,anna]),{},{people:['anna']})[0].coverPhoto.id,'anna');
 assert.deepStrictEqual(visibleEvents(day([{...film,people:[]},mia]),{},{people:['anna']}),[],'the name was taken away');
});
test('filter before stacking so a matching alternate can replace an excluded cover',()=>{
 const a={...photo('a'),people:['Ben']},b={...photo('b'),selections:['Anna']};
 const event={id:'stack',cover:'a',photos:[a,b],stacks:[{id:'one',cover:'a',photos:['a','b']}]};
 assert.deepStrictEqual(visibleEvents([event],{})[0].photos,[a]);
 const options={people:['anna']};
 assert.deepStrictEqual(visibleEvents([event],{},options)[0].photos,[b]);
 assert.strictEqual(visibleEvents([event],{},options)[0].coverPhoto.id,'b');
 assert.deepStrictEqual(visibleEvents([event],{stack:{hiddenPhotos:['b']}},options),[]);
});

test('a series of 12 without its shown photo stays one TV slide in existing order',()=>{
 const frames=Array.from({length:12},(_,i)=>({...photo('p'+(i+1)),people:i===0?['Ben']:['Anna']}));
 const event={id:'burst',start:'2026-06-01',cover:'p1',photos:frames,stacks:[{id:'s1',cover:'p1',alternate:'p2',photos:frames.map(p=>p.id)}]};
 assert.deepStrictEqual(visibleEvents([event],{},{people:['anna']})[0].photos.map(p=>p.id),['p2']);
 assert.deepStrictEqual(visibleEvents([event],{burst:{hiddenPhotos:['p1']}})[0].photos.map(p=>p.id),['p2']);
 assert.deepStrictEqual(visibleEvents([event],{})[0].photos.map(p=>p.id),['p1']);
 assert.strictEqual(event.stacks[0].cover,'p1');
});

test('unfiltered albums keep untagged pictures and one member can be selected alone',()=>{
 const label={...photo('one'),people:['Anna']},untagged=photo('two');
 const events=[{id:'old',photos:[label,untagged]}];
 assert.deepStrictEqual(visibleEvents(events,{})[0].photos,[label,untagged]);
 assert.deepStrictEqual(visibleEvents(events,{}, {people:['anna'],mode:'all'})[0].photos,[label]);
 assert.deepStrictEqual(visibleEvents(events,{}, {people:['ben']}),[]);
});

test('unknown-year and year-only events sort cleanly and never invent a day',()=>{
 assert.strictEqual(dateRange('1975','1975','en-GB','year'),'1975');
 assert.strictEqual(dateRange('1975','1978','en-GB','year'),'1975 – 1978');
 assert.strictEqual(dateRange('1975','1975','en-GB'),'1975');
 assert.strictEqual(dateRange('','','en-GB','unknown'),'');
 assert.strictEqual(dateRange('','','en-GB'),'');
 const shown=visibleEvents([
  {id:'u',start:'',end:'',datePrecision:'unknown',photos:[photo('u1')]},
  {id:'y',start:'1975',end:'1975',datePrecision:'year',photos:[photo('y1')]},
  {id:'d',start:'2026-06-01',end:'2026-06-01',photos:[photo('d1')]}
 ],{});
 assert.deepStrictEqual(shown.map(e=>e.id),['d','y','u']);
});

test('TV groups mode hides friends-only photos, keeps mixed and untagged photos, and falls back when storage throws',()=>{
 const filter=FamilyFilter.fromSettings({
  site:{sourceLanguage:'en'},
  members:[
   {id:'anna',name:{en:'Anna'},aliases:['Anna'],group:'family'},
   {id:'sam',name:{en:'Sam'},aliases:['Sam'],group:'friends'},
   {id:'rex',name:{en:'Rex'},aliases:['Rex'],kind:'pet'}
  ]
 });
 const brokenStorage={getItem(){throw Error('quota')},setItem(){throw Error('quota')}};
 const prefs=filter.readPrefs(brokenStorage);
 assert.deepStrictEqual(prefs,{excludedGroups:['friends'],members:{}});
 assert.strictEqual(filter.writePrefs(prefs,brokenStorage),false);
 const people=filter.selectedFromPrefs(prefs);
 const events=[
  {id:'friends-only',start:'2026-06-01',photos:[{...photo('f1'),people:['Sam']}]},
  {id:'mixed',start:'2026-06-02',photos:[{...photo('m1'),people:['Sam','Anna']}]},
  {id:'landscape',start:'2026-06-03',photos:[photo('l1')]}
 ];
 const shown=visibleEvents(events,{},{people,mode:'groups',prefs,filter});
 assert.deepStrictEqual(shown.map(e=>e.id),['landscape','mixed']);
});

test('TV remote navigation opens group members with Down, returns with Up/Back, and never traps Down',()=>{
 const tools=[
  {kind:'view',label:'All events'},
  {kind:'view',label:'Trips'},
  {kind:'reset',label:'Everyone'},
  {kind:'group',group:'family',label:'Family'},
  {kind:'group',group:'friends',label:'Friends'},
  {kind:'mode',label:'By groups'}
 ];
 // Down on a non-group filter button goes straight to years.
 let nav={zone:'filters',tool:1,openGroup:null,memberIndex:0};
 assert.deepStrictEqual(stepFilterNav(nav,'down',tools,0),{zone:'years',tool:1,openGroup:null,memberIndex:0});
 // Right to Family group, then Down opens its member strip.
 nav={zone:'filters',tool:3,openGroup:null,memberIndex:0};
 nav=stepFilterNav(nav,'down',tools,3);
 assert.deepStrictEqual(nav,{zone:'members',tool:3,openGroup:'family',memberIndex:0});
 // Right moves within the member strip and clamps at end.
 nav=stepFilterNav(nav,'right',tools,3);
 assert.strictEqual(nav.memberIndex,1);
 // Back closes strip and returns focus to the Family group button.
 const back=stepFilterNav(nav,'back',tools,3);
 assert.deepStrictEqual(back,{zone:'filters',tool:3,openGroup:null,memberIndex:1});
 // Up also returns to the Family group button.
 const up=stepFilterNav(nav,'up',tools,3);
 assert.deepStrictEqual(up,{zone:'filters',tool:3,openGroup:null,memberIndex:1});
 // Down from the member strip closes it and moves cleanly to years (never traps).
 const down=stepFilterNav(nav,'down',tools,3);
 assert.deepStrictEqual(down,{zone:'years',tool:3,openGroup:null,memberIndex:1});
});

test('TV initial focus lands on the first event card when events exist and falls back to years when empty',()=>{
 assert.deepStrictEqual(initialFocus([{id:'a'},{id:'b'}]),{zone:'events',eventIndex:0});
 assert.deepStrictEqual(initialFocus([]),{zone:'years',eventIndex:0});
 assert.strictEqual(moveInGrid(0,4,4,'right'),1,'Right moves to the second card from initial focus');
 assert.strictEqual(moveInGrid(1,4,4,'left'),0,'Left moves back to the first card');
 assert.strictEqual(moveInGrid(0,4,4,'up'),'up','Up from the first row reaches years and filters');
});

test('TV counts report collapsed stacks clearly alongside shown slides and preserve trip kind',()=>{
 const frames=[photo('j1'),photo('j2'),photo('j3')];
 const tripWithStack={id:'t1',kind:'trip',start:'2026-08-15',photos:[photo('g1'),...frames],stacks:[{id:'s1',cover:'j1',photos:['j1','j2','j3']}]};
 const plain={id:'d1',kind:'day',start:'2026-06-01',photos:[photo('w1'),photo('w2')]};
 const shown=visibleEvents([plain,tripWithStack],{});
 assert.strictEqual(shown[0].kind,'trip');
 assert.strictEqual(shown[0].photos.length,2);
 assert.strictEqual(shown[0].stacked,2);
 assert.strictEqual(shown[0].totalPhotos,4);
 assert.strictEqual(cardBadge(shown[0]),'2 (+2)');
 assert.strictEqual(cardBadge(shown[1]),'2');
 assert.strictEqual(statusCounts(shown,'event'),'2 events · 4 shown, 2 in stacks');
 assert.strictEqual(statusCounts([shown[1]],'event'),'1 event · 2 photos');
 assert.strictEqual(statusCounts([],'trip'),'No matching trips. Try another year or choose Everyone.');
});

test('An album before its first member shows no sample names and keeps untagged pictures',()=>{
 const settings={site:{sourceLanguage:'en'},members:[]};
 const browser={AlbumSettings:settings};
 require('node:vm').runInNewContext(require('node:fs').readFileSync(require.resolve('./dist/family-filter.js'),'utf8'),{window:browser});
 for(const filter of [browser.FamilyFilter, FamilyFilter.fromSettings(settings)]){
  assert.equal(filter.members.length,0);
  assert.equal(filter.nonEmptyGroups().length,0);
  const prefs=filter.defaultPrefs(), people=filter.selectedFromPrefs(prefs);
  const events=[{id:'views',start:'2025-01-02',photos:[photo('bay')]}];
  assert.equal(visibleEvents(events,{},{people,mode:'groups',prefs,filter}).length,1);
 }
});

test('TV selection summary keeps short names and counts long selections in either mode',()=>{
 const {selectedLabel}=require('./dist/tv.js');
 assert.equal(selectedLabel([], 'any'),'');
 assert.equal(selectedLabel(['A','B'],'any'),'A or B');
 assert.equal(selectedLabel(['A','B'],'all'),'Only A + B');
 const many=Array.from({length:20},(_,i)=>'Example '+i);
 assert.equal(selectedLabel(many,'any'),'Any selected (20)');
 assert.equal(selectedLabel(many,'all'),'Together only (20)');
});

test('TV language follows a supported override, local preference or album language',()=>{
 const {tvLanguage,eventName}=require('./dist/tv.js');
 assert.equal(tvLanguage('uk','en','en'),'uk');
 assert.equal(tvLanguage('x','uk','en'),'uk');
 assert.equal(tvLanguage('','','uk'),'uk');
 assert.equal(tvLanguage(null,null,null),'en');
 const e={title:'Family day',titleUk:'Родинний день',titleSource:'auto'};
 assert.equal(eventName(e,true),e.titleUk);
 assert.equal(eventName({...e,titleSource:'person'},true),e.title);
 const rows=Array.from({length:5},()=>({photos:[{}]}));
 assert.equal(statusCounts(rows,'trip',true),'5 поїздок · 5 фото');
 assert.equal(statusCounts(rows.slice(1),'event',true),'4 події · 4 фото');
 const film={media:'video'},mixed=[{photos:[{},film]},{photos:[{},film,film]}];
 assert.equal(statusCounts(mixed,'event',true),'2 події · 2 фото, 3 відео');
 assert.equal(statusCounts(mixed,'event'),'2 events · 2 photos, 3 videos');
 assert.equal(statusCounts([{photos:[film]}],'trip'),'1 trip · 1 video');
 assert.equal(statusCounts([{photos:[{},film],stacked:3}],'event',true),'1 подія · 1 фото, 1 відео · у стосах ще 3');
 assert.match(statusCounts([],'trip',true),/Поїздок немає/);
 assert.equal(require('./dist/tv.js').selectedLabel(['A','B'],'any',true),'A або B');
});

test('TV fits the loaded cover to the actual frame, including an off-centre focus',()=>{
 const {coverPosition}=require('./dist/tv.js');
 const image={getBoundingClientRect:()=>({width:1600,height:900})};
 const p={width:1500,height:1000,focus:[.5,.10]};
 assert.equal(coverPosition(p,image),'50.0% 0.0%');
 image.getBoundingClientRect=()=>({width:400,height:300});
 assert.equal(coverPosition(p,image),'50.0% 50.0%');
});

test('TV translates countries in Ukrainian places and hides All years when only one year exists',()=>{
 const {translatePlace,yearTabs}=require('./dist/tv.js');
 const terms={Portugal:'Португалія','United Kingdom':'Велика Британія',Switzerland:'Швейцарія'};
 assert.equal(translatePlace('Lisbon, Portugal',true,terms),'Lisbon, Португалія');
 assert.equal(translatePlace('Bristol, United Kingdom',true,terms),'Bristol, Велика Британія');
 assert.equal(translatePlace('Portugal',true,terms),'Португалія');
 assert.equal(translatePlace('Lisbon, Portugal',false,terms),'Lisbon, Portugal');
 assert.deepEqual(yearTabs([{year:'2026'}]),['2026']);
 assert.deepEqual(yearTabs([{year:'2026'},{year:'2025'}]),['*','2026','2025']);
});

test('TV groups hint uses singular group for 1 and plural groups otherwise',()=>{
 const {groupsGuide}=require('./dist/tv.js');
 assert.equal(groupsGuide(1,false),'▲ Trips & people (1 group)');
 assert.equal(groupsGuide(2,false),'▲ Trips & people (2 groups)');
 assert.equal(groupsGuide(0,false),'▲ Trips & people (0 groups)');
 assert.equal(groupsGuide(1,true),'▲ Поїздки й люди · групи (1)');
});
