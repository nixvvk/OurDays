// Sort imports: photos and videos the album added by itself, the way back, and what is said after a wrong name.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
const photo=(id,more={})=>({photo:'upload-'+id,date:'2020-05-01',eventTitle:'Lake <day>',names:['ben'],canReturn:true,thumb:'/t',full:'/f',...more});
function page({search='',answers=[],lang='en'}={}){
 const element={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''}};
 const ctx={URLSearchParams,element,$:()=>element,esc:v=>String(v).replace(/</g,'&lt;'),location:{search},calls:[],said:[],loads:0,resultPhotoLabel:p=>p.date,fmt:d=>d,senderLabel:s=>s?.name||'',
  Locale:{member:id=>id[0].toUpperCase()+id.slice(1),content:t=>t},toast:t=>ctx.said.push(t),heldRun:work=>work(),load:async()=>{ctx.loads++}};
 ctx.api=async(path,body)=>{ctx.calls.push(body?[path,JSON.parse(JSON.stringify(body))]:path);const a=answers.shift();if(a instanceof Error)throw a;return a};
 vm.runInNewContext(fs.readFileSync(`dist/admin-own-adds${lang==='uk'?'.uk':''}.js`,'utf8')+';this.Own=OwnAdds',ctx);
 ctx.tabSignal=()=>undefined;ctx.navigation=1;ctx.click=(name,dataset={})=>ctx.Own.click({target:{closest:s=>s==='['+name+']'?{dataset,closest:()=>({dataset})}:null}});
 return ctx;
}
const list=(photos,more={})=>({total:photos.length,offset:0,limit:50,member:'',photos,...more});
const url='/api/admin/people/auto-name/added';
test('nothing is shown when the album added nothing',async()=>{
 const ctx=page({answers:[list([])]});await ctx.Own.load();
 assert.equal(ctx.element.hidden,true);assert.equal(ctx.element.innerHTML,'');assert.deepEqual(ctx.calls,[url+'?member=&offset=0']);
});
test('one line first, and the photos after a press',async()=>{
 const ctx=page({answers:[list([photo('a'),photo('b',{canReturn:false,names:[]})])]});await ctx.Own.load();
 assert.ok(ctx.element.innerHTML.includes('Photos and videos the album added by itself · 2'));assert.ok(!ctx.element.innerHTML.includes('<article'));
 await ctx.click('data-own-open');
 const html=ctx.element.innerHTML;
 assert.equal(html.match(/<article/g).length,2);assert.equal(html.match(/data-own-back/g).length,1);
 for(const words of ['Lake &lt;day>','Ben','No name left','Somebody has worked on this photo since'])assert.ok(html.includes(words),words);
});
test('a link opens the list of one person, and all people are one press away',async()=>{
 const ctx=page({search:'?own=ben',answers:[list([photo('a')]),list([photo('a'),photo('b')])]});await ctx.Own.load();
 assert.equal(ctx.calls[0],url+'?member=ben&offset=0');
 assert.ok(ctx.element.innerHTML.includes('Photos and videos the album added by itself · Ben · 1'));assert.ok(ctx.element.innerHTML.includes('<article'));
 await ctx.click('data-own-all');
 assert.equal(ctx.calls[1],url+'?member=&offset=0');assert.ok(!ctx.element.innerHTML.includes('data-own-all'));
});
test('a person who is gone opens the whole list, and an album without uploads has none',async()=>{
 const gone=Object.assign(Error('gone'),{status:404}),none=Object.assign(Error('none'),{status:400});
 const ctx=page({search:'?own=old',answers:[gone,list([photo('a')])]});await ctx.Own.load();
 assert.deepEqual(ctx.calls,[url+'?member=old&offset=0',url+'?member=&offset=0']);assert.equal(ctx.element.hidden,false);
 const empty=page({answers:[none]});await empty.Own.load();assert.equal(empty.element.hidden,true);
 const broken=page({answers:[Object.assign(Error('broken'),{status:500})]});await assert.rejects(broken.Own.load());
});
test('the last page of a list that became shorter is shown',async()=>{
 const ctx=page({answers:[list([photo('a')],{total:51}),list([],{total:50,offset:50}),list([photo('a')],{total:50})]});
 await ctx.Own.load();await ctx.click('data-own-page',{ownPage:'50'});
 assert.deepEqual(ctx.calls,[0,50,0].map(n=>url+'?member=&offset='+n));
});
test('back sends one photo, says what happened and reads the lists again',async()=>{
 for(const [answer,words] of [[{sentBack:1,stayed:0},'The photo waits in Sort imports again.'],[{sentBack:0,stayed:1},'Somebody has worked on this photo, so it stays in the album.']]){
  const ctx=page({answers:[list([photo('a')]),answer]});await ctx.Own.load();await ctx.click('data-own-back',{ownPhoto:'upload-a'});
  assert.deepEqual(ctx.calls[1],['/api/admin/people/auto-name/back',{photo:'upload-a'}]);assert.deepEqual(ctx.said,[words]);assert.equal(ctx.loads,1);
 }
});
test('after a wrong name the other photos of that person are one link away',()=>{
 const {Own}=page();
 assert.equal(Own.others({others:0},'ben'),'');assert.equal(Own.told({}),'');assert.equal(Own.told(undefined),'');
 assert.equal(Own.after('Name removed',{}),'Name removed');
 for(const text of ['Name removed','Name removed.'])assert.equal(Own.after(text,{sentBack:1}),'Name removed. The photo waits in Sort imports again.');
 assert.equal(Own.others({others:3},'ben'),' <a href="?own=ben#admin-held">Photos the album added because of this name · 3</a>');
 assert.equal(Own.button({member:'ben',added:0}),'');assert.ok(Own.button({member:'ben',added:2}).includes('· 2</a>'));
});
test('one link opens the list of all people',async()=>{
 const ctx=page({search:'?own=-',answers:[list([photo('a')])]});await ctx.Own.load();
 assert.equal(ctx.calls[0],url+'?member=&offset=0');assert.ok(ctx.element.innerHTML.includes('<article'));assert.ok(!ctx.element.innerHTML.includes('data-own-all'));
});
test('the overview says once whom the album has learned',async()=>{
 const ctx=page({answers:[list([photo('a')],{news:['anna','ben'],started:true}),{ok:true},list([]),Object.assign(Error('locked'),{status:409})]});await ctx.Own.news(1);
 const html=ctx.element.innerHTML;
 assert.equal(ctx.element.hidden,false);for(const words of ['· Anna, Ben','href="?own=-#admin-held"','· 1</a>','data-own-seen="anna ben"'])assert.ok(html.includes(words),words);
 const button={dataset:{ownSeen:'anna ben'}};
 await ctx.element.onclick({target:{closest:s=>s.includes('[data-own-seen]')?button:null}});
 assert.deepEqual(ctx.calls[1],['/api/admin/people/auto-name/seen',{members:['anna','ben']}]);assert.equal(ctx.element.hidden,true);
 await ctx.Own.news(1);assert.equal(ctx.element.hidden,true);
 await ctx.Own.news(1);assert.equal(ctx.element.hidden,true);
 const first=page({answers:[list([],{news:['ben'],started:false})]});await first.Own.news(1);
 assert.ok(first.element.innerHTML.includes('Until then nothing moves'));assert.ok(!html.includes('Until then nothing moves')&&html.includes('now goes into the album by itself'));assert.ok(!first.element.innerHTML.includes('<a '));
 const late=page({answers:[list([],{news:['ben']})]});await late.Own.news(0);assert.equal(late.element.innerHTML,'');
});
const exam=(more={},state='none')=>({member:'ben',birthday:true,library:{state,allowed:state==='passed',exam:{checked:7,wrong:0,why:'few',own:10,family:96,familyNeeds:149,passed:false,...more}}});
test('nothing is said about a person without photos, with a switch that is off, or from an index of the first exam',()=>{
 const {Own}=page();
 assert.ok(!Own.exam(exam()).includes('birthday'));assert.equal(Own.exam(exam({why:undefined})),'');
 assert.equal(Own.exam({library:null}),'');assert.equal(Own.exam(exam({checked:0})),'');
 for(const state of ['paused','off'])assert.equal(Own.exam(exam({},state)),'');
});
test('a missing birthday is explained, also after the test is passed',()=>{
 const {Own}=page(),passed=exam({checked:200,why:'passed',passed:true},'passed');
 assert.equal(Own.exam(passed),'');
 for(const p of [passed,exam()]){const html=Own.exam({...p,birthday:false});assert.ok(html.includes('No birthday is saved')&&html.includes('href="#admin-members"'))}
 assert.equal(Own.exam({...passed,birthday:undefined}),'');
});
test('a family that is tested together reads why somebody still waits',()=>{
 const {Own}=page(),said=(why,more={})=>Own.exam(exam({why,...more}));
 assert.ok(said('few',{checked:7}).includes('needs more photos of this person')&&said('few',{checked:7}).includes(' 7 / 10.'));
 assert.ok(said('shared').includes('more photos of the whole family')&&said('shared').includes(' 96 / 149.'));
 assert.ok(said('confused',{mixed:['leo','anna']}).includes('asking you about them: Ben, Leo, Anna.'));assert.ok(said('confused').includes('keeps asking you.'));
 assert.ok(said('alone').includes('at least two more people'));
 for(const why of ['few','shared','confused','alone'])assert.doesNotMatch(said(why),/exam|test|passed|%|about 150/);
});
test('a child whom the album keeps asking about, also after the test is passed',()=>{
 const {Own}=page(),said=(state,why,more)=>Own.exam(exam({why,passed:why==='passed',unknown:['anna'],unknownAge:[],...more},state)).replace(/<[^>]*>/g,'');
 for(const text of [said('passed','passed'),said('none','few')])assert.ok(text.includes('The album still asks about Ben, because it does not know Anna well enough yet.')&&!text.includes('grown-up'));
 assert.ok(said('passed','passed',{unknownAge:['anna']}).includes('If this other person is grown-up'));assert.equal(said('paused','passed'),'');
});
test('somebody whom the album found twice on one photo',()=>{
 const {Own}=page(),said=(state,twice)=>Own.exam(exam({why:'passed',passed:true,twice},state)).replace(/<[^>]*>/g,'');
 assert.ok(said('passed',2).includes('The album still asks about Ben, because it found this person twice on one photo at several events.')&&said('passed',2).includes('add them there'));
 assert.equal(said('passed',0),'');assert.equal(said('off',2),'');
});
const doubt=(more={})=>({member:'ben',doubts:{total:8,photos:[{face:'5',photo:'upload-a',date:'2020-05-01',eventTitle:'Lake <day>',crop:'/api/admin/people/5/crop',looksLike:'anna',...more}]}});
test('a name of the library that looks wrong is a question with two answers',async()=>{
 const ctx=page(),html=ctx.Own.doubts(doubt()),plain=html.replace(/<[^>]*>/g,'').replace(/\s+/g,' ');
 for(const words of ['may be wrong · 8','Is this really Ben?','Your photo library says: Ben.','To the album it looks like: Anna.','Yes, this is Ben','No, this isn’t Ben','Lake &lt;day>'])assert.ok(plain.includes(words),words);
 assert.ok(html.includes('data-full="/api/admin/media/upload-a/full"')&&html.includes('src="/api/admin/people/5/crop"'));
 for(const p of [{member:'ben'},{member:'ben',doubts:{total:0,photos:[]}}])assert.equal(ctx.Own.doubts(p),'');
 ctx.autoNameState={revision:'r1'};ctx.read=0;ctx.loadAutoName=async()=>{ctx.read++};
 for(const [says,words] of [['yes','keeps learning from this photo'],['no','no longer learns from this photo']]){
  const row={children:[]},button={dataset:{nameSays:says,face:'5',photo:'upload-a',member:'ben'},parentElement:row};row.children=[button,{}];
  ctx.autoNameWrite=async(slot,path,body,done)=>{assert.ok(row.children.every(b=>b.disabled));ctx.sent=[slot,path,JSON.parse(JSON.stringify(body))];await done({ok:true})};
  await ctx.Own.answer(button);
  assert.deepEqual(ctx.sent,['name-label:ben:5','/api/admin/people/auto-name/label',{member:'ben',face:'5',photo:'upload-a',answer:says,revision:'r1'}]);
  assert.ok(ctx.said.at(-1).includes(words));assert.ok(row.children.every(b=>!b.disabled));
 }
 assert.equal(ctx.read,2);
});
test('the overview says that questions wait, with and without news',async()=>{
 const ctx=page({answers:[list([],{news:[],doubts:3}),list([],{news:['ben'],started:true,doubts:3}),list([],{news:[],doubts:0})]});await ctx.Own.news(1);
 assert.equal(ctx.element.hidden,false);assert.ok(ctx.element.innerHTML.includes('may be wrong · 3')&&ctx.element.innerHTML.includes('data-own-ask')&&!ctx.element.innerHTML.includes('Got it'));
 await ctx.Own.news(1);assert.ok(ctx.element.innerHTML.includes('may be wrong · 3')&&ctx.element.innerHTML.includes('Got it'));
 await ctx.Own.news(1);assert.equal(ctx.element.hidden,true);assert.equal(ctx.element.innerHTML,'');
});
test('the questions open on the overview, and the last answer closes them',async()=>{
 const news=doubts=>list([],{news:[],doubts}),ctx=page({answers:[news(2),news(2),news(1),news(0)]}),error={textContent:''};
 ctx.$=id=>id==='#training-error'?error:ctx.element;ctx.focused=0;ctx.element.querySelector=()=>({focus(){ctx.focused++}});
 ctx.loadAutoName=async()=>{ctx.autoNameState={revision:'r',people:[{member:'anna',doubts:{total:0,photos:[]}},doubt()]}};
 const press=(kind,dataset={})=>ctx.element.onclick({target:{closest:()=>({dataset:{[kind]:'',...dataset},parentElement:{children:[]}})}});
 await ctx.Own.news(1);assert.ok(!ctx.element.innerHTML.includes('Is this really'));
 await press('ownAsk');assert.ok(ctx.element.innerHTML.includes('Is this really')&&ctx.element.innerHTML.includes('may be wrong · 2')&&ctx.element.innerHTML.includes('leave the question open'));
 ctx.autoNameWrite=async(slot,path,body,done)=>done({ok:true});
 await press('nameSays',{nameSays:'no'});assert.ok(ctx.element.innerHTML.includes('may be wrong · 1')&&ctx.element.innerHTML.includes('Is this really'));assert.equal(ctx.focused,1);
 ctx.autoNameWrite=async()=>{error.textContent='No connection'};await press('nameSays',{nameSays:'no'});assert.equal(ctx.said.at(-1),'No connection');
 error.textContent='';ctx.autoNameWrite=async(slot,path,body,done)=>done({ok:true});
 await press('nameSays',{nameSays:'yes'});assert.equal(ctx.element.hidden,true);
});
test('the Ukrainian page has no English left',async()=>{
 const ctx=page({lang:'uk',search:'?own=ben',answers:[list([photo('a',{eventTitle:'',names:[]}),photo('b',{canReturn:false,eventTitle:''})],{total:120})]});await ctx.Own.load();
 const text=(ctx.element.innerHTML.replace(/<[^>]*>/g,' ')+ctx.Own.told({sentBack:1,stayed:1})+ctx.Own.others({others:2},'x').replace(/<[^>]*>/g,'')+[exam(),exam({enough:true}),...['few','shared','alone','confused'].map(why=>exam({why,own:10,family:96,familyNeeds:149})),exam({why:'confused',mixed:['x']}),exam({why:'few',unknown:['x'],unknownAge:['x'],twice:2})].map(p=>ctx.Own.exam({...p,birthday:false})).join('').replace(/<[^>]*>/g,' ')+ctx.Own.doubts(doubt({eventTitle:'',looksLike:'x'})).replace(/<[^>]*>/g,' ')).replace(/Ben/g,'');
 assert.ok(text.includes('Це справді'));
 for(const started of [true,false]){
  const first=page({lang:'uk',answers:[list([photo('a')],{news:['ben'],started,doubts:2})]});await first.Own.news(1);
  assert.doesNotMatch(first.element.innerHTML.replace(/<[^>]*>/g,' ').replace(/Ben/g,''),/[A-Za-z]{3}/);
 }
 assert.doesNotMatch(text,/[A-Za-z]{3}/);
});
test('a video in the list plays, and its way back speaks of a video',async()=>{
 const film=photo('v',{media:'video',seconds:8,play:'/play'});
 for(const [answer,words] of [[{sentBack:1,stayed:0},'The video waits in “Videos to check” again.'],[{sentBack:0,stayed:1},'Somebody has worked on this video, so it stays in the album.']]){
  const ctx=page({answers:[list([film,photo('w',{media:'video',play:'/w',canReturn:false})]),answer]});await ctx.Own.load();await ctx.click('data-own-open');
  const html=ctx.element.innerHTML;assert.ok(html.includes('src="/play"'));assert.ok(!html.includes('data-open-full'));assert.ok(html.includes('worked on this video since'));
  await ctx.click('data-own-back',{ownPhoto:'upload-v',ownFilm:''});
  assert.deepEqual(ctx.calls[1],['/api/admin/people/auto-name/back',{photo:'upload-v'}]);assert.deepEqual(ctx.said,[words]);
 }
});
const ask=(more={})=>({batches:['b1','b2'],sender:{name:'Anna <x>'},videos:3,since:'2026-07-01T10:00:00+00:00',until:'2026-07-03T10:00:00+00:00',answered:false,...more});
const own=(more={})=>({reader:true,waits:{},asks:[],...more});
for(const lang of ['en','uk'])test(lang+' the album asks once for each import who has to stay out',()=>{
 const {Own}=page({lang}),html=Own.films(own({waits:{ask:3},asks:[ask()]}));
 assert.ok(html.includes(lang==='uk'?'Чи є хтось, кого не має бути на цих відео?':'Is there anybody who must stay out of these videos?'));
 assert.ok(html.includes('Anna &lt;x> · 2026-07-01 – 2026-07-03'));assert.ok(html.includes(': 3. '));
 assert.deepEqual([...html.matchAll(/data-keep-out="(\w+)" data-imports="([\w ]+)"/g)].map(m=>m.slice(1)),[['nobody','b1 b2'],['somebody','b1 b2']]);
 const later=Own.films(own({waits:{left:3},asks:[ask({answered:true,sender:null,until:'2026-07-01T12:00:00+00:00'})]}));
 assert.deepEqual([...later.matchAll(/data-keep-out="(\w+)"/g)].map(m=>m[1]),['nobody'],'the answer can be changed');
 assert.ok(later.includes('<small>2026-07-01</small>'));
});
for(const lang of ['en','uk'])test(lang+' it says how far the album is and why the other videos wait',()=>{
 const {Own}=page({lang});
 // Every reason of hosting/video_own.py is said, or is one of those with a line of its own.
 const source=fs.readFileSync('hosting/video_own.py','utf8'),keys=[...source.slice(source.indexOf('REASONS = {'),source.indexOf('\n}\n')).matchAll(/^ {4}'(\w+)':/gm)].map(m=>m[1]);
 assert.ok(keys.length>20);
 const html=Own.films(own({waits:Object.fromEntries(keys.map((key,n)=>[key,100+n]))}));
 const said=[...html.matchAll(/: (\d+)/g)].map(m=>Number(m[1])).sort((a,b)=>a-b),at=key=>100+keys.indexOf(key);
 const special=['reading','comparing','go','left','ask'];
 assert.deepEqual(said,[...keys.filter(key=>!special.includes(key)).map(at),at('reading')+at('comparing')+at('go')].sort((a,b)=>a-b));
 if(lang==='uk')assert.doesNotMatch(html.replace(/<[^>]*>/g,' '),/[A-Za-z]{3}/);
 assert.equal(Own.films(own()),'');assert.equal(Own.films(undefined),'');
 assert.equal(Own.films(own({reader:false,waits:{reading:4}})),'','without face recognition the album looks at nothing');
});
test('the answer is sent for this import and the page is read again',async()=>{
 const ctx=page({answers:[{ok:true}]});await ctx.Own.answered({keepOut:'nobody',imports:'b1 b2'});
 assert.deepEqual(ctx.calls,[['/api/admin/videos/keep-out',{imports:['b1','b2'],answer:'nobody'}]]);
 assert.deepEqual(ctx.said,['The album adds the videos it is sure about in a moment.']);assert.equal(ctx.loads,1);
 const gone=page({answers:[Error('gone')]});await assert.rejects(gone.Own.answered({keepOut:'somebody',import:'b1'}));assert.equal(gone.loads,1,'an old page is read again');
});
for(const lang of ['en','uk'])test(lang+' repeated video comparison failure replaces the progress message',()=>{
 const {Own}=page({lang}),html=Own.films(own({comparisonFailed:true,waits:{comparing:2}}));
 assert.match(html,/role="alert"/);
 assert.match(html,lang==='uk'?/спробує ще раз автоматично/:/try again automatically/);
 assert.doesNotMatch(Own.films(own({comparisonFailed:false})),/role="alert"/);
});
