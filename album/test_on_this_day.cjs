const test=require('node:test'),assert=require('node:assert'),fs=require('node:fs'),vm=require('node:vm');
const day=require('./dist/on-this-day.js');

test('the device sends its own date, not the date in Greenwich',()=>{
 assert.equal(day.today(new Date(2026,0,5,0,10)),'2026-01-05');
 assert.equal(day.today(new Date(2026,11,31,23,59)),'2026-12-31');
});
test('years ago in both languages',()=>{
 assert.deepEqual([1,2,5,21].map(n=>day.ago(n,false)),['1 year ago','2 years ago','5 years ago','21 years ago']);
 assert.deepEqual([1,2,5,11,21,23].map(n=>day.ago(n,true)),['Рік тому','2 роки тому','5 років тому','11 років тому','21 рік тому','23 роки тому']);
});
test('an event without a photo for this viewer has no card, and a cover the viewer cannot see is replaced',()=>{
 const data={events:[{id:'a',cover:'1',photos:[{id:'1',who:'x'},{id:'2',who:'y'}]},{id:'b',cover:'3',photos:[{id:'3',who:'x'}]}]};
 const shown=day.cards(data,e=>e.photos.filter(p=>p.who==='y'));
 assert.deepEqual(shown.map(c=>[c.event.id,c.photo.id,c.count]),[['a','2',1]]);
 assert.deepEqual(day.cards(null,()=>[]),[]);
 // Without its cover, a day shows a photo before a video.
 const mixed={events:[{id:'a',cover:'gone',photos:[{id:'v',media:'video'},{id:'p'}]},{id:'b',cover:'gone',photos:[{id:'v',media:'video'}]}]};
 assert.deepEqual(day.cards(mixed,e=>e.photos).map(c=>c.photo.id),['p','v']);
});
function page(answers,more={}){
 const nodes={'on-this-day':{hidden:true},'on-this-day-label':{},'on-this-day-cards':{innerHTML:'',buttons:[],querySelectorAll(){return this.buttons=[...this.innerHTML.matchAll(/data-memory/g)].map(()=>({}))}}};
 const ctx={...more,console,Intl,Date,setInterval(){},addEventListener(){},document:{hidden:false,getElementById:id=>nodes[id]},
  fetch:async()=>{const a=answers.shift();if(!a)throw Error('offline');return {ok:true,json:async()=>a}}};
 ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync('dist/on-this-day.js','utf8'),ctx);
 return {nodes,api:ctx.OnThisDay};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
test('cards open the event at the shown photo, and names are text, not markup',async()=>{
 const {nodes,api}=page([{date:'2026-06-12',near:false,events:[{id:'a',title:'<b>Boat</b>',yearsAgo:6,cover:'p',photos:[{id:'p',date:'2020-06-12T10:00:00'}]}]}]),opened=[];
 api.start({visible:e=>e.photos,title:e=>e.title,lang:'en',image:()=>'<img>',observe(){},open:(e,p)=>opened.push([e.id,p])});
 await settle();
 assert.equal(nodes['on-this-day'].hidden,false);
 assert.equal(nodes['on-this-day-label'].textContent,'On this day');
 const html=nodes['on-this-day-cards'].innerHTML;
 assert.match(html,/6 years ago.*&lt;b&gt;Boat.*12 June 2020/);
 nodes['on-this-day-cards'].buttons[0].onclick();
 assert.deepEqual(opened,[['a','p']]);
});
test('nothing is shown when no photo is left, or when an older server has no answer',async()=>{
 for(const answers of [[{date:'2026-06-12',near:false,events:[]}],[]]){
  const {nodes,api}=page(answers);
  api.start({visible:e=>e.photos,title:e=>e.title,lang:'uk',image:()=>'',observe(){},open(){}});
  await settle();
  assert.equal(nodes['on-this-day'].hidden,true);
 }
});
test('a card with a video says so, with its length',async()=>{
 const {nodes,api}=page([{date:'2026-06-12',near:false,events:[{id:'a',title:'Boat',yearsAgo:6,cover:'v',photos:[{id:'v',media:'video',seconds:65,date:'2020-06-12T10:00:00'}]}]}],{AlbumVideo:require('./dist/album-video.js')});
 api.start({visible:e=>e.photos,title:e=>e.title,lang:'en',image:()=>'<img>',observe(){},open(){}});
 await settle();
 assert.match(nodes['on-this-day-cards'].innerHTML,/aria-hidden="true">.*1:05<\/span><span class="sr-only">Video, 1 minute 5 seconds<\/span><b>6 years ago/);
});
test('a card does not repeat a day that its title already has',async()=>{
 for(const [lang,title] of [['en','Boat · 12 June 2020'],['uk','Човен · 12 червня 2020']]){
  const {nodes,api}=page([{date:'2026-06-12',near:false,events:[{id:'a',title,yearsAgo:6,cover:'p',photos:[{id:'p',date:'2020-06-12T10:00:00'}]}]}]);
  api.start({visible:e=>e.photos,title:e=>e.title,lang,image:()=>'<img>',observe(){},open(){}});
  await settle();
  assert.doesNotMatch(nodes['on-this-day-cards'].innerHTML,/<small>/,lang);
 }
});
