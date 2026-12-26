// Overview: the question after the first import and the report to copy. Nothing is contacted but the album.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
const TALK='https://github.com/nixvvk/OurDays/discussions',URL_='/api/admin/tell-us';
function page({answers=[],lang='en',secure=false,clipboard=true}={}){
 const element=()=>({hidden:true,innerHTML:'',dataset:{},onclick:null,replaceChildren(){this.innerHTML=''}});
 const boxes={'#tell-us':element(),'#tell-us-report':element(),'#tell-us-lines':{}};
 const ctx={boxes,calls:[],said:[],copied:[],navigation:1,activeTool:'overview',$:s=>boxes[s],esc:v=>String(v).replace(/</g,'&lt;'),toast:t=>ctx.said.push(t),
  tabSignal:()=>undefined,navigator:{clipboard:{writeText:async t=>{if(!clipboard)throw Error('no');ctx.copied.push(t)}}},
  document:{createRange:()=>({selectNodeContents(){}}),execCommand:c=>{ctx.copied.push('marked');return clipboard}},
  getSelection:()=>({removeAllRanges(){},addRange(){}})};
 ctx.window={isSecureContext:secure};
 ctx.api=async(path,body)=>{ctx.calls.push(body?[path,JSON.parse(JSON.stringify(body))]:path);const a=answers.shift();if(a instanceof Error)throw a;return structuredClone(a)};
 vm.runInNewContext(fs.readFileSync(`dist/admin-tell-us${lang==='uk'?'.uk':''}.js`,'utf8')+';this.Tell=TellUs',ctx);
 ctx.ask=boxes['#tell-us'];ctx.report=boxes['#tell-us-report'];
 ctx.click=async(box,name)=>{const target={disabled:false,closest:s=>s==='['+name+']'?target:null};box.onclick({target});for(let i=0;i<5;i++)await null;return target};
 return ctx;
}
const yes={ask:true,report:[]},no={ask:false,report:[]};         // the page gets copies, as from a real answer
test('asked once, and "Not now" ends it',async()=>{
 const ctx=page({answers:[yes,{ask:false},no]});await ctx.Tell.load(1);
 assert.equal(ctx.ask.hidden,false);assert.ok(ctx.ask.innerHTML.includes('How did it go? Tell the people who make Our Days.'));
 assert.ok(ctx.ask.innerHTML.includes(`href="${TALK}" target="_blank" rel="noopener noreferrer"`));
 assert.deepEqual(ctx.calls,[URL_]);                            // looking contacts only the album
 await ctx.click(ctx.ask,'data-tell-no');
 assert.deepEqual(ctx.calls,[URL_,[URL_,{}]]);assert.equal(ctx.ask.hidden,true);
 await ctx.Tell.load(1);assert.equal(ctx.ask.hidden,true);
});
test('opening the link ends it too, and sends the album nothing about it',async()=>{
 const ctx=page({answers:[yes,{ask:false}]});await ctx.Tell.load(1);await ctx.click(ctx.ask,'data-tell-open');
 assert.deepEqual(ctx.calls[1],[URL_,{}]);assert.equal(ctx.ask.hidden,true);
});
test('"Not now" that could not be saved says so and stays',async()=>{
 const ctx=page({answers:[yes,Error('Busy')]});await ctx.Tell.load(1);const button=await ctx.click(ctx.ask,'data-tell-no');
 assert.deepEqual(ctx.said,['Busy']);assert.equal(ctx.ask.hidden,false);assert.equal(button.disabled,false);
});
test('never while an import runs, and again looked at when it ends',async()=>{
 const ctx=page({answers:[yes,yes,no]});await ctx.Tell.load(1);
 ctx.Tell.progress(true);assert.equal(ctx.ask.hidden,true);
 await ctx.Tell.load(1);assert.equal(ctx.ask.hidden,true);
 ctx.Tell.progress(false);for(let i=0;i<5;i++)await null;
 assert.equal(ctx.calls.length,3);assert.equal(ctx.ask.hidden,true);
 ctx.Tell.progress(false);assert.equal(ctx.calls.length,3);
});
test('an answer for another tab, an old album and a sign-out show nothing',async()=>{
 const late=page({answers:[yes]});const waiting=late.Tell.load(1);late.navigation=2;await waiting;assert.equal(late.ask.hidden,true);
 const old=page({answers:[Error('Not found')]});await old.Tell.load(1);assert.equal(old.ask.hidden,true);assert.deepEqual(old.said,[]);
 const out=page({answers:[{ask:true,report:['Our Days 1']}]});await out.Tell.load(1);out.Tell.clear();
 assert.ok(out.ask.hidden&&out.report.hidden&&!out.ask.innerHTML&&!out.report.innerHTML);
});
test('the report shows every line before it is copied, and copies just these',async()=>{
 const lines=['Our Days 0.1.0, database version 18','System: Linux, ARM','Error: photo: <format>'];
 for(const [options,expected] of [[{secure:true},lines.join('\n')],[{secure:false},'marked']]){
  const ctx=page({answers:[{ask:false,report:lines}],...options});await ctx.Tell.load(1);
  for(const line of lines)assert.ok(ctx.report.innerHTML.includes(line.replace(/</g,'&lt;')),line);
  assert.deepEqual(ctx.copied,[]);
  await ctx.click(ctx.report,'data-tell-copy');
  assert.deepEqual(ctx.copied,[expected]);assert.deepEqual(ctx.said,['Copied']);
  assert.deepEqual(ctx.calls,[URL_]);
 }
 const ctx=page({answers:[{ask:false,report:lines}],clipboard:false,secure:true});await ctx.Tell.load(1);await ctx.click(ctx.report,'data-tell-copy');
 assert.deepEqual(ctx.said,['The lines are marked. Copy them with your keyboard.']);
});
test('no failure, no report; one that is open stays open',async()=>{
 const ctx=page({answers:[{ask:false,report:['a']},{ask:false,report:['a']},no]});await ctx.Tell.load(1);
 ctx.report.innerHTML='open';await ctx.Tell.load(1);assert.equal(ctx.report.innerHTML,'open');
 await ctx.Tell.load(1);assert.equal(ctx.report.hidden,true);
});
test('Ukrainian',async()=>{
 const ctx=page({lang:'uk',answers:[{ask:true,report:['a']}]});await ctx.Tell.load(1);
 for(const text of ['Як усе пройшло?','Не зараз','Розповісти'])assert.ok(ctx.ask.innerHTML.includes(text),text);
 for(const text of ['Скопіювати звіт','Скопіювати ці рядки','Відкрити обговорення'])assert.ok(ctx.report.innerHTML.includes(text),text);
});
