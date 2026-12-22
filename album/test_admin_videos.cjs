// Sort imports: the videos that the album holds, as an administrator reviews them, in English and Ukrainian.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const ID='a'.repeat(32);
const held=(more={})=>({id:ID,sender:null,date:'2026-07-04T20:30:00',seconds:75.4,document:false,private:true,found:[{at:3.5,why:['private']},{at:64,why:['document','private']}],
 preview:`/api/admin/held-media/${ID}/preview`,play:`/api/admin/upload-media/${ID}/play`,...more});
function page(lang,videos,last=null,few=0){
 const uk=lang==='uk',html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8'),script=uk?'admin-videos.uk.js':'admin-videos.js';
 assert.ok(html.indexOf(`src="/${script}"`)>0&&html.indexOf(`src="/${script}"`)<html.indexOf(uk?'src="/admin.uk.js"':'src="/admin.js"'));
 assert.match(html,/<section id="held-videos" hidden><\/section>/);
 const box={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''},scrollIntoView(){this.scrolled=true}};
 const sent=[],said=[],asked=[];
 const answer={total:videos.length,offset:0,page:12,videos,last,few};
 const panel={hidden:true};
 const ctx={$:key=>({'#held-videos':box,'#admin-held':panel})[key],esc:s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;'),
  fmt:d=>d.slice(0,10),senderLabel:()=>'',toast:text=>said.push(text),heldRun:fn=>fn(),
  api:async(path,body)=>{if(body){sent.push([path,body]);return {ok:true,batch:'held-'+sent.length}}asked.push(path);return answer}};
 vm.createContext(ctx);vm.runInContext(fs.readFileSync('dist/'+script,'utf8')+';globalThis.HeldVideos=HeldVideos',ctx);
 return {ctx,panel,box,sent,said,asked,answer};
}
// What a click finds: the button's data and the parts of its card.
function press(box,data,{checked=false,date='',player={},image={}}={}){
 const parts={'[data-video-checked]':{checked},'[data-video-date]':{value:date},video:player,'[data-video-picture]':image};
 const article={dataset:{video:ID},querySelector:key=>parts[key],querySelectorAll:()=>[]};
 return box.onclick({target:{closest:()=>({dataset:data,closest:()=>article})}});
}
for(const lang of ['en','uk']){
test(lang+' a held video says why, when, and that its sound is not checked',async()=>{
 const p=page(lang,[held(),held({private:false,document:true,date:'',found:[]})]);
 await p.ctx.HeldVideos.load();
 assert.equal(p.box.hidden,false);assert.equal(p.panel.hidden,false,'also when no photo waits');
 assert.match(p.box.innerHTML,/data-video-frame="0">0:03 · /);
 assert.match(p.box.innerHTML,/data-video-frame="1">1:04 · /);
 assert.match(p.box.innerHTML,lang==='uk'?/Може бути приватним/:/May be private/);
 assert.match(p.box.innerHTML,lang==='uk'?/але не звук/:/not its sound/);
 assert.equal((p.box.innerHTML.match(/data-video-checked/g)||[]).length,1,'only a private one asks whether it was watched');
 assert.equal((p.box.innerHTML.match(/data-video-date/g)||[]).length,1,'only the undated one asks for a day');
 assert.doesNotMatch(p.box.innerHTML,/undefined|null/);
 if(lang==='uk')assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/,'no English is left');
});
}
test('no picture is asked for before somebody opens its time',async()=>{
 const p=page('en',[held()]);await p.ctx.HeldVideos.load();
 assert.doesNotMatch(p.box.innerHTML,/\/frame/);
 const image={},player={readyState:0,load(){this.loaded=true}};
 await press(p.box,{videoFrame:'0'},{image,player});
 assert.equal(image.src,`/api/admin/videos/${ID}/frame?at=3.5`);
 assert.equal(player.loaded,true);player.onloadedmetadata();assert.equal(player.currentTime,1.5,'two seconds before it');
 image.onerror();assert.equal(image.hidden,true);assert.match(p.said[0],/Play the video/);
 const running={readyState:4};await press(p.box,{videoFrame:'0'},{image:{},player:running});assert.equal(running.currentTime,1.5);
});
test('a private video is allowed only after the box is ticked',async()=>{
 const p=page('en',[held()]);await p.ctx.HeldVideos.load();
 await press(p.box,{videoAllow:''});
 assert.equal(p.sent.length,0);assert.match(p.said[0],/tick the box/);
 await press(p.box,{videoAllow:''},{checked:true});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[0])),['/api/admin/videos/decide',{video:ID,action:'allow',privacyChecked:true}]);
 await press(p.box,{videoDismiss:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[1][1])),{video:ID,action:'dismiss'});
 assert.equal(p.asked.length,3,'the list is read again after each step');
});
test('a copy of a hidden video says so',async()=>{
 for(const [lang,words] of [['en',/Looks the same as a hidden video/],['uk',/Виглядає так само, як приховане відео/]]){
  const p=page(lang,[held({private:false,likeHidden:true,found:[]}),held({private:false,found:[]})]);
  await p.ctx.HeldVideos.load();
  assert.equal((p.box.innerHTML.match(new RegExp(words,'g'))||[]).length,1);
 }
});
test('an undated video needs a day, and the last step can be undone',async()=>{
 const p=page('en',[held({private:false,date:''})],{step:'held-1',videos:1,allowed:0});await p.ctx.HeldVideos.load();
 await press(p.box,{videoAllow:''});
 assert.equal(p.sent.length,0);assert.match(p.said[0],/day/);
 await press(p.box,{videoAllow:''},{date:'2026-07-04'});
 assert.equal(p.sent[0][1].date,'2026-07-04');
 await press(p.box,{videoUndo:'held-1'});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[1])),['/api/admin/held/undo',{batch:'held-1'}]);
});
for(const lang of ['en','uk'])test(lang+' videos without names are added together, and the others are not',async()=>{
 const plain=id=>held({id:id.repeat(32),private:false,found:[],unnamed:true});
 const p=page(lang,[held(),plain('b'),plain('c')],null,4);await p.ctx.HeldVideos.load();
 assert.match(p.box.innerHTML,lang==='uk'?/Додати всі на цій сторінці \(2\)/:/Add all on this page \(2\)/);
 assert.match(p.box.innerHTML,lang==='uk'?/двох членів родини: 4\./:/two family members are named in them: 4\./);
 assert.equal((p.box.innerHTML.match(lang==='uk'?/<strong>На цьому відео ще нікого не названо/g:/<strong>Nobody is named in this video yet/g)||[]).length,2);
 if(lang==='uk')assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/,'no English is left');
 p.answer.last={step:'held-2',videos:1,allowed:1};
 await press(p.box,{videoAll:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent)),['b','c'].map(id=>['/api/admin/videos/decide',{video:id.repeat(32),action:'allow'}]));
 assert.match(p.box.innerHTML,lang==='uk'?/Скасувати всі \(2\)/:/Undo all \(2\)/);
 await press(p.box,{videoUndo:'held-2'});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent.slice(2))),['held-2','held-1'].map(batch=>['/api/admin/held/undo',{batch}]));
 p.answer.last={step:'held-9',videos:1,allowed:1};await p.ctx.HeldVideos.load();
 assert.match(p.box.innerHTML,lang==='uk'?/>Скасувати</:/>Undo</);
});
test('when nothing is to decide the page still says what waits for names',async()=>{
 const p=page('en',[],null,3);await p.ctx.HeldVideos.load();
 assert.equal(p.box.hidden,false);assert.match(p.box.innerHTML,/named in them: 3\./);assert.doesNotMatch(p.box.innerHTML,/data-video-all|data-video-pairs/);
});
for(const lang of ['en','uk'])test(lang+' videos that wait for two names are shown on request and added apart from the others',async()=>{
 const plain=(id,few)=>held({id:id.repeat(32),private:false,found:[],unnamed:true,few});
 const p=page(lang,[held(),plain('b',false)],null,2);p.answer.total=14;await p.ctx.HeldVideos.load();
 assert.equal(p.asked[0],'/api/admin/videos/held?offset=0');
 assert.match(p.box.innerHTML,lang==='uk'?/>Показати їх</:/>Show them</);
 assert.doesNotMatch(p.box.innerHTML,lang==='uk'?/правило двох/:/rule of two/);
 p.answer.offset=12;p.answer.videos=[plain('b',false),plain('c',false),plain('d',true),{...plain('e',true),unnamed:false,likeHidden:true}];
 await press(p.box,{videoTwo:''});
 assert.equal(p.asked[1],'/api/admin/videos/held?offset=12&few=1','the first page with them');
 assert.match(p.box.innerHTML,lang==='uk'?/не перевіряє для них правило двох/:/does not check the rule of two for them/);
 assert.match(p.box.innerHTML,lang==='uk'?/13–16 з 16/:/13–16 of 16/);
 assert.match(p.box.innerHTML,/data-video-all>[^<]*\(2\)/);
 assert.match(p.box.innerHTML,/data-video-pairs>[^<]*\(1\)/,'not a copy of a hidden one');
 if(lang==='uk')assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/,'no English is left');
 const ids=()=>p.sent.splice(0).map(([,body])=>body.video[0]).join('');
 await press(p.box,{videoAll:''});assert.equal(ids(),'bc');
 await press(p.box,{videoPairs:''});assert.equal(ids(),'d');
 await press(p.box,{videoTwo:''});assert.equal(p.asked.at(-1),'/api/admin/videos/held?offset=0');
 await press(p.box,{videoTwo:''});p.answer.few=0;await p.ctx.HeldVideos.load();await p.ctx.HeldVideos.load();
 assert.doesNotMatch(p.asked.at(-1),/few/,'none is left, so the list is the ordinary one again');
});
test('an error in the middle of "add all" leaves the rest and says so',async()=>{
 const p=page('en',['b','c'].map(id=>held({id:id.repeat(32),private:false,found:[],unnamed:true})));await p.ctx.HeldVideos.load();
 const api=p.ctx.api;let calls=0;p.ctx.api=(path,body)=>body&&++calls===2?Promise.reject(Error('gone')):api(path,body);
 await assert.rejects(press(p.box,{videoAll:''}),/gone/);
 assert.equal(p.sent.length,1);assert.equal(p.asked.length,2,'the list is read again');
});
test('many times and many videos stay short',async()=>{
 const p=page('en',[held({found:Array.from({length:40},(_,n)=>({at:n*2,why:['document']}))})]);
 p.answer.total=30;await p.ctx.HeldVideos.load();
 assert.equal((p.box.innerHTML.match(/<li hidden>/g)||[]).length,34);
 assert.match(p.box.innerHTML,/Show all times \(40\)/);
 assert.match(p.box.innerHTML,/1–1 of 30/);
 await press(p.box,{videoPage:'12'});assert.match(p.asked[1],/offset=12$/);
});
test('without held videos nothing is shown',async()=>{
 const p=page('en',[]);await p.ctx.HeldVideos.load();assert.equal(p.box.hidden,true);assert.equal(p.panel.hidden,true);
 p.ctx.api=async()=>{throw Object.assign(Error('x'),{status:404})};await p.ctx.HeldVideos.load();
});

// Teach, play from a track, and Results use a separate path from photo recognition.
for(const lang of ['en','uk'])test('Private video tracks in People · '+lang,async()=>{
 const file=lang==='uk'?'admin-video-people.uk.js':'admin-video-people.js';
 const html=fs.readFileSync(lang==='uk'?'dist/admin-uk.html':'dist/admin.html','utf8');
 assert.ok(html.includes('src="/'+file+'"'));
 const box={hidden:true,replaceChildren(){this.innerHTML=''},setAttribute(){},removeAttribute(){}};
 const sent=[];
 const f={id:1,video:ID,at:1.75,crop:'AA==',names:['a'],member:'a'};
 const data={waiting:2,unread:0,failed:[ID],members:['a'],faces:[f],checks:[{member:'a',taught:2,state:'running',planned:100,done:2}],question:f,offset:0,total:1};
 const ctx={$:s=>s==='#video-people'?box:null,esc:s=>String(s).replace(/</g,'&lt;'),tabSignal:()=>null,Locale:{member:()=>'<Lia>'},
  api:async(path,payload)=>{assert.equal(path,'/api/admin/people/videos');sent.push(payload);return data}};
 vm.createContext(ctx);
 vm.runInContext(fs.readFileSync('dist/'+file,'utf8')+';globalThis.page=VideoPeople',ctx);
 await ctx.page.open(false);
 assert.match(box.innerHTML,lang==='uk'?/Обличчя у відео/:/Faces in videos/);
 assert.ok(!box.innerHTML.includes('<Lia>'));
 assert.match(box.innerHTML,lang==='uk'?/Не вдалося прочитати це відео/:/This video could not be read/);
 const player={hidden:true,async play(){this.played=true}};
 const click=dataset=>box.onclick({stopPropagation(){},target:{closest(){return {dataset,nextElementSibling:player,
  closest(){return {dataset:{member:'a',face:'1'},querySelector:()=>({value:'a'})}}}}}});
 await click({play:'1.75'});
 assert.equal(player.currentTime,1.75);
 assert.equal(player.played,true);
 await click({choice:'teach'});
 assert.equal(sent.at(-1).action,'teach');
 await ctx.page.open(true);
 assert.ok(box.innerHTML.includes('2 / 100'));
 await click({choice:'resume'});
 assert.ok(box.innerHTML.includes('data-choice="unsure"'));
 await click({choice:'unsure'});
 assert.equal(sent.at(-1).answer,'unsure');
 assert.equal(sent.at(-1).face,1);
 ctx.page.clear();
 assert.equal(box.innerHTML,'');
});

test('a video among the results of a person plays there, and loads nothing before that',()=>{
 for(const lang of ['en','uk']){
  const {ctx}=page(lang,[]);ctx.AlbumVideo={clock:()=>'0:08',spoken:()=>'8 s'};
  const film=ctx.videoResult({thumb:'/a',play:'/play"',seconds:8},'2003 · Hill &lt;b&gt;');
  assert.match(film,/<video class="result-photo" controls playsinline preload="none" poster="\/a" src="\/play&quot;"/);
  assert.ok(film.includes(`<small>${lang==='uk'?'Відео':'Video'} 0:08 · 2003 · Hill &lt;b&gt;</small>`));
  assert.doesNotMatch(film,/<img|data-full/);
  assert.match(fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8'),/if\(p\.media==='video'\)return `<article>\$\{videoResult\(p,label\)\}/);
 }
});
