const test=require('node:test'),assert=require('node:assert');
const {visibleEvents,moveInGrid,dateRange,keyName}=require('./dist/tv.js');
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
