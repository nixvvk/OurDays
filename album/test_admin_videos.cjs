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
 const document={addEventListener:(name,fn)=>{ctx.edit=fn},querySelector:()=>null};
 const ctx={document,$:key=>({'#held-videos':box,'#admin-held':panel})[key],esc:s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;'),
  clearTimeout(){},fmt:d=>d.slice(0,10),senderLabel:()=>'',toast:text=>said.push(text),heldRun:fn=>fn(),
  api:async(path,body)=>{if(body){sent.push([path,body]);return {ok:true,batch:'held-'+sent.length}}asked.push(path);return answer}};
 vm.createContext(ctx);vm.runInContext(fs.readFileSync(`dist/admin-own-adds${uk?'.uk':''}.js`,'utf8')+fs.readFileSync('dist/'+script,'utf8')+';globalThis.HeldVideos=HeldVideos;globalThis.load=HeldVideos.load',ctx);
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
// The names on a card. The box is made of text, so a card that is drawn again is found by its video.
const FAMILY=['lia','mum','dad'].map(id=>({id,pet:false,close:true}));
const who=(more={})=>({state:'read',faces:0,aside:0,named:[],automatic:[],suggested:[],...more});
function family(p,members=FAMILY){
 p.answer.members=members;p.ctx.Locale={member:id=>'<'+id+'>'};p.ctx.document={activeElement:null,hidden:false};
 p.timers=[];p.ctx.setTimeout=fn=>p.timers.push(fn);p.ctx.clearTimeout=()=>{};
 p.drawn={};p.buttons={'[data-video-all]':{},'[data-video-pairs]':{}};p.box.isConnected=true;p.box.offsetParent={};
 p.box.querySelector=key=>p.buttons[key];
 p.box.querySelectorAll=key=>key==='[data-video]'?p.answer.videos.map(video=>({dataset:{video:video.id},querySelector:()=>({contains:()=>false,set outerHTML(text){p.drawn[video.id]=text}})})):[];
 return p;
}
const chips=html=>[...html.matchAll(/data-video-name="(\w+)" aria-pressed="(\w+)" (disabled)?>([^<]*)&lt;\w+>([^<]*)</g)].map(m=>[m[1],m[2]==='true',Boolean(m[3]),m[5]]);
for(const lang of ['en','uk'])test(lang+' a card says how far the search for faces is',async()=>{
 const uk=lang==='uk',plain=more=>held({private:false,found:[],unnamed:true,who:who(more)});
 for(const [more,words] of [[{state:'looking'},uk?/Шукаємо обличчя, ще не готово/:/Looking for faces, not ready yet/],[{},uk?/Облич не знайдено/:/No face found/],
  [{faces:2,suggested:['dad']},uk?/video=a{32}">Облич без імені: 2</:/video=a{32}">Faces to name: 2</],[{faces:1},uk?/>1 обличчя без імені</:/>1 face to name</],
  [{aside:2},uk?/Лише люди не з родини/:/Only people outside the family/],[{state:'failed'},uk?/не вдалося пошукати/:/could not look for faces/],
  [{state:'off'},uk?/не налаштовано/:/not set up/],[{named:['mum']},uk?/>Перевірити імена облич</:/>Check the names of the faces</]]){
  const p=family(page(lang,[plain(more)]));await p.ctx.HeldVideos.load();
  assert.match(p.box.innerHTML,words);
  assert.match(p.box.innerHTML,uk?/>Додати до альбому</:/>Add to album</);
  if(uk)assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>|&lt;\w+>/g,' '),/[A-Za-z]{3}/,'no English is left');
 }
 const p=family(page(lang,[held({who:who({state:''})})]));await p.ctx.HeldVideos.load();
 assert.doesNotMatch(p.box.innerHTML,uk?/Облич не знайдено/:/No face found/,'nothing is said about the faces of a private one');
 assert.match(p.box.innerHTML,uk?/>Дозволити це відео</:/>Allow this video</);assert.equal(chips(p.box.innerHTML).length,3,'but its people can be named');
});
test('a name goes with the video only when somebody adds it, and a suggestion says that it is one',async()=>{
 const video=held({private:false,found:[],unnamed:true,who:who({faces:1,suggested:['dad']})}),p=family(page('en',[video]));
 await p.ctx.HeldVideos.load();
 assert.deepEqual(chips(p.box.innerHTML),[['lia',false,false,''],['mum',false,false,''],['dad',true,false,' · suggested name']]);
 await press(p.box,{videoAll:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[0][1])),{video:ID,action:'allow'},'"without names" means it');
 await press(p.box,{videoName:'lia'});await press(p.box,{videoName:'dad'});
 assert.deepEqual(chips(p.drawn[ID]),[['lia',true,false,''],['mum',false,false,''],['dad',false,false,' · suggested name']]);
 assert.equal(p.buttons['[data-video-all]'].disabled,true,'a card with a chosen name is not added without it');
 await press(p.box,{videoDismiss:''});assert.deepEqual(JSON.parse(JSON.stringify(p.sent[1][1])),{video:ID,action:'dismiss'});
 await press(p.box,{videoName:'lia'});await press(p.box,{videoAllow:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[2][1])),{video:ID,action:'allow',privacyChecked:false,members:['dad','lia']});
});
test('a choice on one card stays when another card is decided',async()=>{
 const other='b'.repeat(32),p=family(page('en',[held({private:false,found:[],unnamed:true,who:who()}),held({id:other,private:false,found:[],unnamed:true,who:who()})]));
 await p.ctx.HeldVideos.load();await press(p.box,{videoName:'mum'});
 await p.ctx.HeldVideos.load();
 assert.deepEqual(chips(p.box.innerHTML).map(row=>row[1]),[false,true,false,false,false,false]);
 assert.match(p.box.innerHTML,/data-video-all>[^<]*\(1\)/);
});
test('names that are sure cannot be changed on the card, and two people meet the rule of two',async()=>{
 const video=held({private:false,found:[],few:true,who:who({named:['mum']})}),dog={id:'dog',pet:true,close:true},p=family(page('en',[video]),[...FAMILY,dog]);
 await p.ctx.HeldVideos.load();
 assert.deepEqual(chips(p.box.innerHTML)[1],['mum',true,true,'']);assert.match(p.box.innerHTML,/Waits for two names/);
 await press(p.box,{videoName:'dog'});assert.match(p.drawn[ID],/Waits for two names/,'a pet is not the second person');
 await press(p.box,{videoName:'lia'});assert.doesNotMatch(p.drawn[ID],/Waits for two names/);
 await press(p.box,{videoAllow:''});assert.deepEqual(p.sent[0][1].members.join(),'dog,lia');
});
test('a large family shows relatives and friends after one more press',async()=>{
 const many=Array.from({length:14},(_,n)=>({id:'m'+n,pet:false,close:n<3})),p=family(page('en',[held({private:false,found:[],who:who({suggested:['m9']})})]),many);
 await p.ctx.HeldVideos.load();
 assert.deepEqual(chips(p.box.innerHTML).map(row=>row[0]),['m0','m1','m2','m9']);
 await press(p.box,{videoEverybody:''});assert.equal(chips(p.drawn[ID]).length,14);assert.doesNotMatch(p.drawn[ID],/data-video-everybody/);
});
test('a video that is read while the page is open changes only the names on its card',async()=>{
 const video=held({private:false,found:[],unnamed:true,who:who({state:'looking'})}),p=family(page('en',[video]));
 await p.ctx.HeldVideos.load();const before=p.box.innerHTML;assert.equal(p.timers.length,1);
 p.answer={...p.answer,videos:[{...video,who:who({faces:1,suggested:['mum']})}]};p.ctx.api=async path=>{p.asked.push(path);return p.answer};
 await p.timers[0]();
 assert.equal(p.box.innerHTML,before,'the player is not drawn again');assert.match(p.drawn[ID],/1 face to name/);assert.equal(chips(p.drawn[ID])[1][1],true);
 assert.equal(p.timers.length,1,'nothing is left to wait for');
});
// The three groups that can be allowed or set aside many at once: no face found, only strangers, and faces with nobody sure.
const small=id=>({id:id.repeat(32),date:'2026-07-04T10:00:00',seconds:9,thumb:'/thumb/'+id,play:'/play/'+id});
function grouped(lang,videos,total=videos.length,name='none'){
 const p=family(page(lang,[held({who:who({state:''})})])),api=p.ctx.api;
 p.answer.groups={none:name==='none'?total:0,outside:name==='outside'?total:0,faces:name==='faces'?total:0};
 p.group={group:name,total,offset:0,page:48,videos};
 p.groupReply=body=>({ok:true,batch:'held-1',videos:body.videos.length,skipped:0,reasons:{}});
 p.ctx.api=async(path,body)=>path.startsWith('/api/admin/videos/group')&&!body?(p.asked.push(path),p.group):body?.videos?(p.sent.push([path,body]),p.groupReply(body)):api(path,body);
 p.parts={'[data-group-all]':{},'[data-group-allow]':{},'[data-group-aside]':{}};p.box.querySelector=key=>p.parts[key];
 p.tick=id=>p.box.onchange({target:{dataset:{groupTick:''},closest:()=>({dataset:{video:id.repeat(32)}})}});
 return p;
}
for(const lang of ['en','uk'])test(lang+' videos without a face are a group of their own, where nothing is ticked at first',async()=>{
 const uk=lang==='uk',p=grouped(lang,['b','c','d'].map(small),50);await p.ctx.HeldVideos.load();
 assert.match(p.box.innerHTML,uk?/Облич не знайдено: 50 /:/No face found: 50 /);assert.doesNotMatch(p.box.innerHTML,/data-group="outside"/,'an empty group is not named');
 await press(p.box,{group:'none'});
 assert.equal(p.asked.at(-1),'/api/admin/videos/group?name=none&offset=0');
 assert.match(p.box.innerHTML,uk?/зі спини або здалеку/:/from behind or far away/);assert.match(p.box.innerHTML,uk?/протягом 30 днів/:/works for 30 days/);
 assert.doesNotMatch(p.box.innerHTML,/ checked/);assert.match(p.box.innerHTML,/data-group-allow disabled/);assert.match(p.box.innerHTML,/data-group-aside disabled/);
 assert.match(p.box.innerHTML,uk?/1–3 з 50/:/1–3 of 50/);assert.doesNotMatch(p.box.innerHTML,/<video/,'only small pictures');
 if(uk)assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/,'no English is left');
 p.tick('c');
 assert.equal(p.parts['[data-group-allow]'].textContent,uk?'Додати 1 до альбому':'Add 1 to the album');
 assert.equal(p.parts['[data-group-aside]'].textContent,uk?'Відкласти 1':'Set 1 aside');
 assert.equal(p.parts['[data-group-allow]'].disabled,false);assert.equal(p.parts['[data-group-aside]'].disabled,false);
 await press(p.box,{groupAll:''});
 assert.equal(p.parts['[data-group-allow]'].textContent,uk?'Додати 3 до альбому':'Add 3 to the album');
 assert.equal(p.parts['[data-group-aside]'].textContent,uk?'Відкласти 3':'Set 3 aside');
 await press(p.box,{groupAll:''});
 assert.equal(p.parts['[data-group-allow]'].disabled,true);assert.equal(p.parts['[data-group-aside]'].disabled,true,'and all of them off again');
 p.tick('b');p.tick('d');
 await press(p.box,{groupPage:'48'});assert.equal(p.asked.at(-1),'/api/admin/videos/group?name=none&offset=48');assert.match(p.box.innerHTML,/data-group-allow disabled/);assert.match(p.box.innerHTML,/data-group-aside disabled/,'a tick never goes on to another page');
});
test('the ticked videos are set aside in one step, which can be undone there',async()=>{
 const p=grouped('en',['b','c','d'].map(small));await p.ctx.HeldVideos.load();await press(p.box,{group:'none'});
 p.tick('b');p.tick('d');p.answer.last={step:'held-1',videos:2,allowed:0};p.group={...p.group,total:1,videos:[small('c')]};
 await press(p.box,{groupAside:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent)),[['/api/admin/videos/group',{name:'none',action:'dismiss',videos:['b'.repeat(32),'d'.repeat(32)]}]]);
 assert.match(p.said[0],/^Set aside: 2\./);assert.match(p.box.innerHTML,/No face found \(1\)/,'the group stays open');assert.match(p.box.innerHTML,/Last step: set aside\. Videos: 2\./);
 await press(p.box,{videoUndo:'held-1'});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[1])),['/api/admin/held/undo',{batch:'held-1'}]);assert.match(p.said[1],/looks for faces in these videos again/);
 await press(p.box,{group:''});assert.match(p.box.innerHTML,/Videos to check \(1\)/);
});
for(const lang of ['en','uk'])test(lang+' faces group allows many videos at once, explains skipped ones, and undoes in one step',async()=>{
 const uk=lang==='uk',p=grouped(lang,['b','c','d'].map(small),3,'faces');await p.ctx.HeldVideos.load();
 assert.match(p.box.innerHTML,uk?/Обличчя є, але альбом ні в кому не впевнений: 3 /:/Faces, but nobody the album is sure of: 3 /);
 await press(p.box,{group:'faces'});
 assert.equal(p.asked.at(-1),'/api/admin/videos/group?name=faces&offset=0');
 assert.match(p.box.innerHTML,uk?/Обличчя є, але альбом ні в кому не впевнений \(3\)/:/Faces, but nobody the album is sure of \(3\)/);
 if(uk)assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/,'no English is left');
 p.tick('b');p.tick('c');
 p.answer.last={step:'held-2',videos:2,allowed:2};p.group={...p.group,total:1,videos:[small('d')]};
 await press(p.box,{groupAllow:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[0])),['/api/admin/videos/group',{name:'faces',action:'allow',videos:['b'.repeat(32),'c'.repeat(32)]}]);
 assert.match(p.said[0],uk?/Додано до альбому: 2\./:/Added to the album: 2\./);
 if(uk)assert.doesNotMatch(p.said[0],/[A-Za-z]{3}/);
 await press(p.box,{videoUndo:'held-2'});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent[1])),['/api/admin/held/undo',{batch:'held-2'}]);
 assert.match(p.said[1],uk?/Крок скасовано\. Відео знову чекають\./:/Step undone\. The videos wait again\./);
 p.tick('d');p.groupReply=()=>({ok:true,batch:'held-3',videos:1,skipped:1,reasons:{date:1}});
 await press(p.box,{groupAllow:''});
 assert.match(p.said[2],uk?/Залишилися \(1\): немає дати зйомки: 1/:/Stayed out \(1\): no capture date: 1/);
 if(uk)assert.doesNotMatch(p.said[2],/[A-Za-z]{3}/);
 p.tick('d');p.groupReply=()=>({ok:true,batch:null,videos:0,skipped:1,reasons:{removed:1}});
 await press(p.box,{groupAllow:''});
 assert.match(p.said[3],uk?/Нічого не додано\. Залишилися \(1\): видалено назавжди: 1/:/None added\. Stayed out \(1\): deleted for good: 1/);
 if(uk)assert.doesNotMatch(p.said[3],/[A-Za-z]{3}/);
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
  const film=ctx.videoResult({photo:'upload-'+ID,thumb:'/a',play:'/play"',seconds:8},'2003 · Hill &lt;b&gt;');
  assert.match(film,/<video class="result-photo" controls playsinline preload="none" poster="\/a" src="\/play&quot;"/);
  assert.ok(film.includes(`<small>${lang==='uk'?'Відео':'Video'} 0:08 · 2003 · Hill &lt;b&gt;</small>`));
  assert.doesNotMatch(film,/<img|data-full|Teach|Навчити/);
  assert.ok(film.endsWith(`<button type="button" class="text-button" data-video-correct="${ID}">${lang==='uk'?'Виправити імена':'Correct names'}</button>`));
  assert.match(ctx.videoResult({photo:'upload-'+ID,thumb:'/a',play:'/p',seconds:8,fixIn:'videos'},'2003'),lang==='uk'?/<small>Виправте це ім’я в розділі «Розпізнавання»/:/<small>Correct this name under Recognition → People → Faces in videos/);
  assert.match(fs.readFileSync(lang==='uk'?'dist/admin.uk.js':'dist/admin.js','utf8'),/if\(p\.media==='video'\)return `<article>\$\{videoResult\(p,label\)\}/);
 }
});
// A video that is in the album: the names somebody chose can be changed, the others are only shown.
const inAlbum=(more={})=>({id:ID,date:'2026-07-04T20:30:00',seconds:8,event:'Hill <b>',preview:'/p',play:'/v',unnamed:false,who:who({state:'read',named:['mum'],suggested:['dad'],chosen:['lia'],...more})});
function edited(p){
 // The place that a click finds, and what is drawn into it.
 const place={dataset:{videoEdit:ID},querySelectorAll:()=>[]};
 Object.defineProperty(place,'outerHTML',{set(html){p.editor=html}});
 p.ctx.document.querySelector=()=>place;
 return data=>{const button={dataset:data,closest:key=>key==='button'?button:place};Object.defineProperty(button,'outerHTML',{set(html){p.editor=html}});return p.ctx.edit({target:button})};
}
test('the names of a video in the album are corrected from the results of a person',async()=>{
 const p=page('en',[]),click=edited(p),opened=[];p.ctx.Locale={member:id=>'<'+id+'>'};
 p.answer={group:'album',total:1,offset:0,page:12,videos:[inAlbum()],members:FAMILY};
 p.ctx.api=async(path,body)=>{(body?p.sent:p.asked).push(body?[path,body]:path);return p.answer};
 p.box.contains=()=>false;p.ctx.recognition={detail:{id:'lia',view:'confirmed',offset:24}};p.ctx.loadResultPage=async(...all)=>opened.push(all.slice(1));
 await click({videoCorrect:ID});
 assert.equal(p.asked[0],'/api/admin/videos/names?video='+ID);
 assert.deepEqual(chips(p.editor),[['lia',true,false,''],['mum',true,true,''],['dad',false,false,' · suggested name']],'a suggestion is not chosen here');
 assert.match(p.editor,/data-video-save disabled/);assert.match(p.editor,/comes from the import or from a face/);
 await click({videoName:'dad'});await click({videoName:'lia'});
 assert.doesNotMatch(p.editor,/data-video-save disabled/);
 await click({videoSave:''});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent)),[['/api/admin/videos/names',{video:ID,members:['dad']}]]);
 assert.deepEqual(opened,[['lia','confirmed',24]],'the same page of the results is read again');
});
for(const lang of ['en','uk'])test(lang+' videos without names in the album have a list of their own',async()=>{
 const p=page(lang,[]);p.ctx.Locale={member:id=>'<'+id+'>'};
 await p.ctx.HeldVideos.load();assert.equal(p.box.hidden,true);
 p.answer={...p.answer,groups:{none:0,outside:0,album:2,hand:1},total:0,videos:[]};
 const listed={group:'album',total:2,offset:0,page:12,members:FAMILY,videos:[{...inAlbum({named:[],suggested:[],chosen:[]}),unnamed:true}]};
 p.ctx.api=async path=>{p.asked.push(path);return path.includes('/names')?listed:p.answer};
 await p.ctx.HeldVideos.load();
 assert.equal(p.box.hidden,false,'also when nothing waits');assert.match(p.box.innerHTML,/data-group="album"/);
 await press(p.box,{group:'album'});
 assert.equal(p.asked.at(-1),'/api/admin/videos/names?group=album&offset=0');
 assert.match(p.box.innerHTML,lang==='uk'?/В альбомі без імен \(2\)/:/In the album without names \(2\)/);
 assert.match(p.box.innerHTML,/Hill &lt;b>/);assert.equal(chips(p.box.innerHTML).length,3);
 assert.doesNotMatch(p.box.innerHTML,/data-group-tick|data-video-dismiss|undefined|null/,'nothing there takes a video out of the album');
 if(lang==='uk')assert.doesNotMatch(p.box.innerHTML.replace(/Hill &lt;b>/,'').replace(/<[^>]*>/g,' ').replace(/lia|mum|dad/gi,''),/[A-Za-z]{3}/,'no English is left');
 listed.group='hand';listed.total=1;listed.videos=[{...inAlbum({named:[],suggested:[],chosen:['mum']}),unnamed:false}];
 await press(p.box,{group:'hand'});
 assert.equal(p.asked.at(-1),'/api/admin/videos/names?group=hand&offset=0');
 assert.match(p.box.innerHTML,lang==='uk'?/В альбомі з іменами, вибраними вручну \(1\)/:/In the album with names chosen by hand \(1\)/);
 assert.deepEqual(chips(p.box.innerHTML).filter(c=>c[1]).map(c=>c[0]),['mum']);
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
test('the question about people to keep out is above the videos and is answered there',async()=>{
 const p=page('en',[held()]);p.answer.own={reader:true,waits:{ask:2,comparing:1},asks:[{batches:['b1'],sender:null,videos:2,since:'2026-07-01',until:'2026-07-01',answered:false}]};
 await p.ctx.HeldVideos.load();
 const html=p.box.innerHTML;assert.ok(html.indexOf('Is there anybody')>0&&html.indexOf('Is there anybody')<html.indexOf('<article'));
 assert.ok(html.includes('Videos the album still looks at by itself: 1'));
 await press(p.box,{keepOut:'nobody',imports:'b1'});
 assert.deepEqual(JSON.parse(JSON.stringify(p.sent)),[['/api/admin/videos/keep-out',{imports:['b1'],answer:'nobody'}]]);
 assert.equal(p.asked.length,2);
});
