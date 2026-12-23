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
for(const [lang,said] of [['en','This day is a guess'],['uk','Цей день — лише припущення']])test(lang+' a day that is a guess is filled in and said to be one',async()=>{
 const p=page(lang,[held({date:'',guess:'2005-07-01T18:30:00'}),held({date:''})]);await p.ctx.HeldVideos.load();
 assert.equal(p.box.innerHTML.split(said).length,2);
 assert.deepEqual([...p.box.innerHTML.matchAll(/data-video-date value="([^"]*)"/g)].map(m=>m[1]),['2005-07-01','']);
});
for(const [lang,said] of [['en','The picture is very small'],['uk','Зображення дуже мале']])test(lang+' a very small video says in one sentence why it waits',async()=>{
 const p=page(lang,[held({document:true,found:[{at:0,why:['small']}]}),held({found:[{at:4,why:['private']},{at:0,why:['small']}]}),held({found:[]})]);await p.ctx.HeldVideos.load();
 assert.equal(p.box.innerHTML.split(said).length,3);
 assert.deepEqual([...p.box.innerHTML.matchAll(/data-video-frame="(\d+)">([\d:]+)/g)].map(m=>m.slice(1)),[['0','0:04']],'it is no moment to look at');
 assert.equal(p.box.innerHTML.split('data-video-checked').length,4);
 assert.equal(p.box.innerHTML.split(lang==='en'?'>May be private<':'>Може бути приватним<').length,3,'not when the size is the only reason');
});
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
 assert.match(p.box.innerHTML,lang==='uk'?/Додати відео без імен \(2\)/:/Add videos without names \(2\)/);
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
 const p=page('en',[held({found:Array.from({length:40},(_,n)=>({at:n*4,why:['document']}))})]);
 p.answer.total=30;await p.ctx.HeldVideos.load();
 assert.equal((p.box.innerHTML.match(/<li hidden>/g)||[]).length,34);
 assert.match(p.box.innerHTML,/Show all times \(40\)/);
 assert.match(p.box.innerHTML,/1–1 of 30/);
 await press(p.box,{videoPage:'12'});assert.match(p.asked[1],/offset=12$/);
});
test('neighbouring times with the same reason are one line',async()=>{
 const found=[...[0,2,4,6,8,10].map(at=>({at,why:['private']})),{at:12,why:['document']},{at:20,why:['document']},{at:22,why:['document']}];
 for(const lang of ['en','uk']){
  const p=page(lang,[held({found})]);await p.ctx.HeldVideos.load();
  const rows=[...p.box.innerHTML.matchAll(/data-video-frame="(\d+)">([^<]*)</g)].map(m=>[m[1],m[2].split(' · ')[0]]);
  assert.deepEqual(rows,[['0','0:00–0:10'],['6','0:12'],['7','0:20–0:22']]);
 }
 // A long video is looked at less often, so its neighbours are further apart.
 const long=page('en',[held({seconds:1200,found:[0,4,8,16].map(at=>({at,why:['private']}))})]);await long.ctx.HeldVideos.load();
 assert.match(long.box.innerHTML,/>0:00–0:08 ·/);assert.match(long.box.innerHTML,/>0:16 ·/);
});
test('without held videos nothing is shown',async()=>{
 const p=page('en',[]);await p.ctx.HeldVideos.load();assert.equal(p.box.hidden,true);assert.equal(p.panel.hidden,true);
 p.ctx.api=async()=>{throw Object.assign(Error('x'),{status:404})};await p.ctx.HeldVideos.load();
});

// Teach, play from a track, and Results use a separate path from photo recognition.
const face=(more={})=>({id:1,video:ID,at:1.75,crop:'AA==',member:null,automatic:null,published:false,needsTwo:false,...more});
const counts=(more={})=>({todo:12,named:3,aside:2,ready:1,...more});
function people(lang,data){
 const file=lang==='uk'?'admin-video-people.uk.js':'admin-video-people.js';
 assert.ok(fs.readFileSync(lang==='uk'?'dist/admin-uk.html':'dist/admin.html','utf8').includes('src="/'+file+'"'));
 const box={hidden:true,replaceChildren(){this.innerHTML=''},setAttribute(){},removeAttribute(){}},sent=[],said=[],asked=[];
 const ctx={$:s=>s==='#video-people'?box:null,esc:s=>String(s).replace(/</g,'&lt;').replace(/"/g,'&quot;'),tabSignal:()=>null,Locale:{member:()=>'<Lia>'},toast:text=>said.push(text),isAbortError:()=>false,
  confirm:text=>asked.push(text),api:async(path,payload)=>{assert.equal(path,'/api/admin/people/videos');sent.push(payload);return data}};
 vm.createContext(ctx);vm.runInContext(fs.readFileSync('dist/'+file,'utf8')+';globalThis.page=VideoPeople',ctx);
 const player={hidden:true,async play(){this.played=true}};
 // A button in a card: the card carries the face or the video, the select the chosen name.
 const click=(dataset,{value='a',card={face:'1'}}={})=>box.onclick({stopPropagation(){},target:{closest:()=>({dataset,nextElementSibling:player,
  closest:key=>key==='[data-member]'?{dataset:{member:'a'}}:{dataset:card,querySelector:()=>({value})}})}});
 const last=()=>JSON.parse(JSON.stringify(sent.at(-1)));
 return {ctx,box,sent,said,asked,player,click,last};
}
for(const lang of ['en','uk']){
test('Private video tracks in People · '+lang,async()=>{
 const f=face({member:'a'});
 const data={waiting:2,unread:4,reader:true,failed:[ID],members:['a'],faces:[f],counts:counts(),checks:[{member:'a',taught:2,state:'running',planned:100,done:2}],question:f,offset:0,total:1};
 const {ctx,box,player,click,last}=people(lang,data);
 await ctx.page.open(false);
 assert.match(box.innerHTML,lang==='uk'?/Обличчя у відео/:/Faces in videos/);
 assert.ok(!box.innerHTML.includes('<Lia>'));
 assert.match(box.innerHTML,lang==='uk'?/Не вдалося прочитати це відео/:/This video could not be read/);
 if(lang==='uk')assert.doesNotMatch(box.innerHTML.replace(/<[^>]*>|&lt;Lia>/g,' '),/[A-Za-z]{3}/,'no English is left');
 await click({play:'1.75'});
 assert.equal(player.currentTime,1.75);
 assert.equal(player.played,true);
 await click({choice:'teach'});
 assert.equal(last().action,'teach');
 await ctx.page.open(true);
 assert.ok(box.innerHTML.includes('2 / 100'));
 await click({choice:'resume'});
 assert.ok(box.innerHTML.includes('data-choice="unsure"'));
 await click({choice:'unsure'});
 assert.equal(last().answer,'unsure');
 assert.equal(last().face,1);
 ctx.page.clear();
 assert.equal(box.innerHTML,'');
});
test('the faces still to name come first, and each tab says how many it has · '+lang,async()=>{
 const uk=lang==='uk',data={waiting:2,unread:0,failed:[],members:['a'],faces:[face()],counts:counts(),checks:[],offset:0,total:12};
 const {ctx,box,click,last}=people(lang,data);
 await ctx.page.open(false);
 assert.equal(last().view,'todo');
 assert.ok(box.innerHTML.includes(`data-view="todo" aria-pressed="true">${uk?'Очікують':'Waiting to be named'} <b>12</b>`));
 assert.ok(box.innerHTML.includes(`data-view="aside" aria-pressed="false">${uk?'Не з родини':'Not a family member'} <b>2</b>`));
 assert.ok(!box.innerHTML.includes('data-choice="suggested"'),'no suggestion is sent yet');
 data.faces=[];data.videos=[{id:ID,names:['a'],left:2,preview:'/p"'}];data.total=1;
 await click({view:'ready'});
 assert.deepEqual(last(),{action:'list',offset:0,view:'ready'});
 assert.match(box.innerHTML,/poster="\/p&quot;"/);
 assert.match(box.innerHTML,uk?/Облич без імені в цьому відео: 2/:/Faces without a name in this video: 2/);
 if(uk)assert.doesNotMatch(box.innerHTML.replace(/<[^>]*>|&lt;Lia>/g,' '),/[A-Za-z]{3}/);
 data.videos=[];
 await click({view:'aside'});
 assert.match(box.innerHTML,uk?/<p>Нікого не відкладено\.<\/p>/:/<p>Nobody was put aside\.<\/p>/);
});
}
test('a person’s accuracy test for videos says what it covers, and a new one can start beside it',async()=>{
 for(const lang of ['en','uk']){
  const row={member:'a',taught:2,planned:104,done:104,enabled:true,covered:126,available:0,needed:100,state:'passed'};
  const data={waiting:2,unread:0,failed:[],members:['a'],faces:[],counts:counts(),checks:[row],offset:0,total:0};
  const {ctx,box,click,last}=people(lang,data);
  const start=/data-choice="start"/,off=/data-choice="toggle" data-on="false"/;
  await ctx.page.open(true);
  assert.match(box.innerHTML,/104 \/ 104/);assert.match(box.innerHTML,off);assert.doesNotMatch(box.innerHTML,start);
  assert.match(box.innerHTML,lang==='uk'?/Відео, які охоплює тест: 126/:/Videos covered by a test: 126/);
  row.available=150;row.needed=117;
  await click({choice:'toggle',on:'false'});
  assert.match(box.innerHTML,/150 \/ 117/);assert.match(box.innerHTML,start);assert.match(box.innerHTML,off);
  if(lang==='uk')assert.doesNotMatch(box.innerHTML.replace(/<[^>]*>|&lt;Lia>/g,' '),/[A-Za-z]{3}/,'no English is left');
  await click({choice:'start'});assert.equal(last().action,'start');
  Object.assign(row,{state:'paused',covered:0,enabled:false,available:3,needed:100});
  await ctx.page.open(true);
  assert.match(box.innerHTML,lang==='uk'?/призупинено/:/Automatic names paused/);assert.match(box.innerHTML,/3 \/ 100/);
  assert.doesNotMatch(box.innerHTML,/data-choice="(start|toggle)"/);
 }
});
test('the Overview says how many faces in videos wait for a name',()=>{
 for(const [lang,words] of [['en','Faces in videos'],['uk','Обличчя у відео']]){
  const {ctx}=people(lang,{}),waits=ctx.page.waits;
  assert.equal(waits({videoFaces:3}),words+' · 3');
  for(const inbox of [undefined,null,{},{videoFaces:0}])assert.equal(waits(inbox),'');
 }
});
test('another answer than an automatic name asks first, because it pauses the names of that person',async()=>{
 const data={waiting:2,unread:0,failed:[],members:['a','b'],faces:[face({automatic:'a'})],counts:counts(),checks:[],offset:0,total:1};
 const {ctx,said,click,last}=people('en',data),asked=[];
 let yes=false;ctx.pauseWarning='It pauses';ctx.confirm=text=>{asked.push(text);return yes};
 await ctx.page.open(false);
 await click({choice:'teach'},{value:'a'});assert.deepEqual([last().member,asked.length],['a',0],'the same name is no correction');
 await click({choice:'aside'});await click({choice:'teach'},{value:'b'});
 assert.deepEqual([asked,last().member],[['It pauses','It pauses'],'a']);
 yes=true;data.paused=['a'];
 await click({choice:'teach'},{value:'b'});assert.equal(last().member,'b');
 assert.match(said.at(-1),/Automatic naming paused/);
});
test('an answer can be undone, with the name the face had before',async()=>{
 const data={waiting:2,unread:0,failed:[],members:['a','b'],faces:[face()],counts:counts(),checks:[],offset:0,total:12};
 const {ctx,box,said,click,last}=people('en',data),undo=/data-choice="undo"/;
 await ctx.page.open(false);
 await click({choice:'teach'},{value:''});
 assert.equal(last().action,undefined,'nothing is sent without a name');assert.deepEqual(said,['Choose a person']);
 await click({choice:'aside'});
 assert.deepEqual(last(),{action:'aside',face:1,offset:0,view:'todo'});assert.match(box.innerHTML,undo);
 await click({choice:'undo'});
 assert.deepEqual(last(),{action:'teach',face:1,member:'',offset:0,view:'todo'});assert.doesNotMatch(box.innerHTML,undo);
 await click({choice:'teach'});
 assert.match(box.innerHTML,/You can add the video under/);
 data.faces=[face({member:'b',published:true})];
 await click({view:'named'});assert.doesNotMatch(box.innerHTML,undo);
 await click({choice:'teach'},{value:'a'});
 assert.doesNotMatch(box.innerHTML,/You can add the video/,'it is in the album already');
 await click({choice:'undo'});
 assert.deepEqual([last().member,last().view],['b','named']);
 data.faces=[face()];
 await click({view:'aside'});
 assert.match(box.innerHTML,/data-choice="reopen">Return to review</);
 await click({choice:'reopen'});assert.deepEqual([last().action,last().member],['teach','']);
 await click({choice:'undo'});assert.equal(last().action,'aside');
 data.faces=[face({needsTwo:true})];
 await click({view:'todo'});await click({choice:'teach'});
 assert.doesNotMatch(box.innerHTML,undo,'the second name may have added the video');
});
test('a video is added with the names the page shows, and a suggested name is one press',async()=>{
 const data={waiting:2,unread:0,failed:[],members:['a'],faces:[face({suggested:'a'})],counts:counts(),checks:[],offset:0,total:12};
 const {ctx,box,asked,click,last}=people('en',data);
 await ctx.page.open(false);
 assert.match(box.innerHTML,/data-choice="suggested" data-suggested="a">Yes</);
 await click({choice:'suggested',suggested:'a'});
 assert.deepEqual([last().action,last().member],['teach','a']);
 ctx.confirm=text=>{asked.push(text);return true};
 await click({choice:'place'},{card:{video:ID,names:'["a"]'}});
 assert.deepEqual([last().action,last().video,last().names],['place',ID,['a']]);assert.match(asked[0],/<Lia>/);
});
test('a video among the results of a person plays there, and loads nothing before that',()=>{
 for(const lang of ['en','uk']){
  const {ctx}=page(lang,[]);ctx.AlbumVideo={clock:()=>'0:08',spoken:()=>'8 s'};
  const film=ctx.videoResult({thumb:'/a',play:'/play"',seconds:8},'2003 · Hill &lt;b&gt;');
  assert.match(film,/<video class="result-photo" controls playsinline preload="none" poster="\/a" src="\/play&quot;"/);
  assert.ok(film.includes(`<small>${lang==='uk'?'Відео':'Video'} 0:08 · 2003 · Hill &lt;b&gt;</small>`));
  assert.doesNotMatch(film,/<img|data-full|Teach|Навчити/);
  assert.match(ctx.videoResult({thumb:'/a',play:'/p',seconds:8,fixIn:'videos'},'2003'),lang==='uk'?/<small>Виправте це ім’я в розділі «Навчити»/:/<small>Correct this name under Teach → Faces in videos/);
  assert.match(fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8'),/if\(p\.media==='video'\)return `<article>\$\{videoResult\(p,label\)\}/);
 }
});
for(const lang of ['en','uk'])test(lang+' "Is everything ready?" gives the reason of the apps, and off is a choice with one next step',()=>{
 const uk=lang==='uk',reason='This album needs FFmpeg to take videos. See the setup page.',list={children:[]},section={};
 const element=()=>({dataset:{},children:[],append(...more){this.children.push(...more)},addEventListener(){}});
 list.replaceChildren=()=>{list.children=[]};list.append=li=>list.children.push(li);
 const document={addEventListener(){},querySelectorAll:()=>[],createElement:element,querySelector:key=>key==='#care-ready'?section:key==='#care-ready-list'?list:element()};
 const ctx={document,window:{addEventListener(){}},location:{hash:'',search:''},URLSearchParams,fetch:async()=>({ok:true,json:async()=>({configured:false})}),navigator:{languages:[]}};
 ctx.Locale={lang,locale:uk?'uk-UA':'en-GB',error:text=>uk&&text===reason?'Потрібен FFmpeg.':text,content:String};
 vm.createContext(ctx);
 for(const name of ['admin-videos','admin'])vm.runInContext(fs.readFileSync(`dist/${name}${uk?'.uk':''}.js`,'utf8'),ctx);
 const row=facts=>{ctx.drawReady({points:[{id:'faces',state:'done'},{id:'videos',...facts}]});const li=list.children.at(-1),[text,meta]=li.children;
  assert.equal(li.dataset.readyId,'videos');return {title:text.children[0].textContent,says:text.children[1].textContent,badge:meta.children[0].textContent,link:meta.children[1]}};
 const off=row({state:'off',reason});
 assert.equal(off.says,uk?'Потрібен FFmpeg. На фото це не впливає.':reason+' Photos are not affected.');
 assert.equal(off.title,uk?'Відео':'Videos');
 assert.equal(off.badge,uk?'Вимкнено':'Off');
 assert.match(off.link.href,/docs\/guides\/videos\.md#2-what-you-need$/);assert.equal(off.link.rel,'noopener noreferrer');
 assert.match(row({state:'done',paleHdr:true}).says,/HDR/);assert.doesNotMatch(row({state:'done'}).says,/HDR/);
 assert.equal(row({state:'done'}).link,undefined);
 assert.equal(row({state:'needs'}).link.href,'#admin-backup');
 ctx.drawReady({points:[{id:'faces',state:'done'}]});
 assert.equal(list.children.at(-1).dataset.readyId,'faces','an older service does not send it');
});
