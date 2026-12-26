const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');

/* The page with made-up elements. `answers` are the replies of the server, `press` is the button the person takes. */
function page(lang,answers,press){
 const asked=[],saved=[],toasts=[],boxes=[];
 function element(tag){
  const el={tag,attributes:{},setAttribute(k,v){el.attributes[k]=v},remove(){el.gone=true},click(){saved.push(el.href)},
   addEventListener(type,f){el.closed=f},close(){el.closed()},
   querySelectorAll(){return el.buttons=[...el.innerHTML.matchAll(/data-take="(\w*)"/g)].map(m=>({dataset:{take:m[1]}}))},
   showModal(){boxes.push(el);setImmediate(()=>{const b=press===undefined?null:el.buttons.find(b=>b.dataset.take===press);if(b)b.onclick();else el.close()})}};
  return el;
 }
 const ctx={console,Intl,document:{documentElement:{lang},querySelector:()=>null,createElement:element,body:{append(){}},activeElement:null},location:{pathname:'/'},JSON,Error,
  fetch:async(path,options)=>{asked.push(JSON.parse(options.body));const a=answers.shift();return {ok:!a.error,json:async()=>a}}};
 ctx.window=ctx;vm.createContext(ctx);
 for(const name of ['locale-data.js','locale.js','album-download.js'])vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),ctx);
 const button={disabled:false,focused:0,focus(){this.focused++;ctx.document.activeElement=this}};
 return {asked,saved,toasts,boxes,button,ctx,D:ctx.AlbumDownload,start:ids=>ctx.AlbumDownload.start(ids,'Seaside',button,t=>toasts.push(t))};
}
const mixed={url:'/all',photos:12,bytes:9,videos:2,videoBytes:1.3*1024**3};

test('sizes are short, and never zero',()=>{
 const en=page('en',[]).D,uk=page('uk',[]).D,mb=1024**2;
 assert.deepEqual([5,40*mb,999*mb,1000*mb,1.3*1024*mb,12.04*1024*mb].map(en.size),['1 MB','40 MB','999 MB','1.0 GB','1.3 GB','12.0 GB']);
 assert.equal(uk.size(1.3*1024*mb),'1,3 ГБ');
});
test('photos alone start at once, also from a server that knows no videos',async()=>{
 for(const answer of [{url:'/a',photos:3,videos:0,videoBytes:0},{url:'/a',photos:3}]){
  const p=page('en',[answer]);await p.start(['a','b','c']);
  assert.deepEqual([p.saved,p.boxes.length,p.toasts,p.button.disabled],[['/a'],0,['The download is starting'],false]);
  assert.deepEqual(p.asked,[{photos:['a','b','c'],title:'Seaside',videos:true}]);
 }
});
test('with videos the person chooses, and sees how large they are',async()=>{
 const only=page('en',[{...mixed},{url:'/photos',photos:12}],'photos');await only.start(['a','v']);
 assert.match(only.boxes[0].innerHTML,/This set also has 2 videos \(1\.3 GB\)\. Do you want them in the archive too\?/);
 assert.deepEqual([only.saved,only.asked.map(a=>a.videos)],[['/photos'],[true,false]]);
 const all=page('uk',[{...mixed}],'all');await all.start(['a','v']);
 assert.match(all.boxes[0].innerHTML,/Тут також 2 відео \(1,3 ГБ\)\. Додати їх до архіву\?/);
 assert.deepEqual([all.saved,all.asked.length,all.boxes[0].gone],[['/all'],1,true]);
 for(const press of ['',undefined]){       // Cancel, and Esc
  const none=page('en',[{...mixed}],press);await none.start(['a','v']);
  assert.deepEqual([none.saved,none.toasts,none.button.disabled],[[],[],false]);
 }
});
test('only videos: one button, and no word about photos',async()=>{
 const p=page('en',[{...mixed,photos:0,videos:1}],'all');await p.start(['v']);
 assert.match(p.boxes[0].innerHTML,/This set has 1 video \(1\.3 GB\)\./);
 assert.doesNotMatch(p.boxes[0].innerHTML,/Photos only/);
 assert.deepEqual(p.saved,['/all']);
});
test('a refusal is shown in the language of the page',async()=>{
 const p=page('uk',[{error:'Too many photos for one download'}]);await p.start(['a']);
 assert.deepEqual([p.toasts,p.saved,p.button.disabled],[['Забагато фото для одного завантаження'],[],false]);
 const nothing=page('en',[]);await nothing.start([]);assert.equal(nothing.asked.length,0);
});
test('focus returns to the Download button after downloading or closing the video choice dialog',async()=>{
 for(const [answers,press] of [[[{url:'/a',photos:2,videos:0}],undefined],[[{...mixed}],undefined],[[{...mixed}],''],[[{...mixed}],'all']]){
  const p=page('en',answers,press);
  p.ctx.document.activeElement=p.button;
  // Simulate the browser dropping focus to body when the button is disabled.
  Object.defineProperty(p.button,'disabled',{get(){return this._d||false},set(v){this._d=v;if(v)p.ctx.document.activeElement=p.ctx.document.body}});
  await p.start(['a','v']);
  assert.equal(p.button.disabled,false);
  assert.equal(p.ctx.document.activeElement,p.button);
  assert.equal(p.button.focused,1);
 }
});
