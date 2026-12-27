// Family: codes for import apps and the computers that send photos.
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),test=require('node:test');
const person=(member,code=null,connections=[])=>({member,code,connections});
const mac=(id,state='active',name='')=>({id,app:'mac',name,created:'2026-12-24T10:00:00Z',used:null,state});
function page(answers,lang='en'){
 const focused=[];
 const box={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''},closest:()=>({hidden:false}),querySelector(sel){return {focus(){focused.push(sel)}}}};
 const ctx={navigation:1,calls:[],timers:[],toasts:[],agree:true,focused,document:{hidden:false},$:()=>box,esc:v=>String(v).replace(/</g,'&lt;'),toast:text=>ctx.toasts.push(text),
  askAdmin:async()=>ctx.agree,Locale:{locale:lang==='uk'?'uk':'en-GB',member:id=>({anna:'Anna',ben:'Ben'})[id]||id,error:text=>text},
  setTimeout:work=>{ctx.timers.push(work);return ctx.timers.length},clearTimeout(){ctx.timers.length=0}};
 ctx.api=async(path,payload)=>{ctx.calls.push([path.replace('/api/admin/import/people',''),payload&&JSON.parse(JSON.stringify(payload))]);const next=answers.shift();if(next instanceof Error)throw next;return next};
 vm.runInNewContext(fs.readFileSync(`dist/admin-import-people${lang==='uk'?'.uk':''}.js`,'utf8')+';this.People=ImportPeople',ctx);
 const press=async(what,{computer,member,renew}={})=>{
  const button={disabled:false,matches:key=>key===`[data-${what}]`,closest:key=>key==='button'?button:key==='[data-renew]'?renew&&{}:key==='[data-computer]'?computer&&{dataset:{computer}}:member&&{dataset:{importPerson:member}}};
  await box.onclick({target:button});assert.equal(button.disabled,false);
 };
 return {ctx,box,press,load:()=>ctx.People.load()};
}
const list=(...people)=>({offered:true,people});
test('it stays hidden while the album does not offer codes',async()=>{
 const {box,load}=page([{offered:false,people:[person('anna')]}]);
 await load();assert.equal(box.hidden,true);assert.equal(box.innerHTML,'');
 const old=page([Object.assign(Error('Not found'),{status:404})]);
 await old.load();assert.equal(old.box.hidden,true);
});
test('a new code is shown once, and the page notices the computer',async()=>{
 const waiting={until:'2026-12-31T10:00:00Z'};
 const {ctx,box,press,load}=page([list(person('anna',null,[mac('old')]),person('ben')),{code:'123456789012',until:waiting.until},
  list(person('anna',waiting,[mac('old')]),person('ben')),list(person('anna',waiting,[mac('old')]),person('ben')),list(person('anna',null,[mac('old'),mac('new')]),person('ben')),list(person('anna'))]);
 await load();assert.equal(box.hidden,false);assert.doesNotMatch(box.innerHTML,/import-digits/);
 await press('code-new');
 assert.deepEqual(ctx.calls[1],['/code',{member:'anna'}]);
 assert.match(box.innerHTML,/1234 5678 9012/);assert.match(box.innerHTML,/31 December 2026/);
 assert.doesNotMatch(box.innerHTML,/A code waits for a computer/);
 const drawn=box.innerHTML;box.innerHTML+='<!-- same -->';
 ctx.timers.pop()();await new Promise(setImmediate);
 assert.match(box.innerHTML,/same/,'nothing changed, so the page is not drawn again');assert.ok(drawn);
 ctx.timers.pop()();await new Promise(setImmediate);
 assert.doesNotMatch(box.innerHTML,/1234/);assert.match(box.innerHTML,/A computer is connected · Anna/);
 assert.equal(ctx.timers.length,0,'nothing left to wait for');
 ctx.People.clear();await load();assert.doesNotMatch(box.innerHTML,/A computer is connected|1234/);
});
test('the first code of a person stands alone, without an empty list below',async()=>{
 const until='2026-12-31T10:00:00Z',{box,press,load}=page([list(person('anna')),{code:'123456789012',until},list(person('anna',{until}))]);
 await load();await press('code-new');
 assert.match(box.innerHTML,/1234 5678 9012/);assert.doesNotMatch(box.innerHTML,/data-import-person/);
});
test('a code from before can be cancelled but not read',async()=>{
 const {ctx,box,press,load}=page([list(person('anna'),person('ben',{until:'2026-12-31T10:00:00Z'})),{ok:true},list(person('anna'),person('ben'))]);
 await load();assert.match(box.innerHTML,/A code waits for a computer/);
 await press('code-end',{member:'ben'});
 assert.deepEqual(ctx.calls[1],['/code/cancel',{member:'ben'}]);assert.doesNotMatch(box.innerHTML,/A code waits/);
});
test('a computer is disconnected only after a question, and waits after a restore',async()=>{
 const {ctx,box,press,load}=page([list(person('anna',null,[mac('a1','waiting')])),{ok:true},list(person('anna',null,[mac('a1')])),{ok:true},list(person('anna'))]);
 await load();assert.match(box.innerHTML,/restored from a backup/);
 await press('computer-confirm',{computer:'a1',member:'anna'});
 assert.deepEqual(ctx.calls[1],['/confirm',{connections:['a1']}]);assert.doesNotMatch(box.innerHTML,/restored from a backup/);
 ctx.agree=false;await press('computer-end',{computer:'a1',member:'anna'});assert.equal(ctx.calls.length,3);
 ctx.agree=true;await press('computer-end',{computer:'a1',member:'anna'});
 assert.deepEqual(ctx.calls[3],['/disconnect',{connection:'a1'}]);assert.doesNotMatch(box.innerHTML,/data-computer=/);
});
test('a computer that cannot reach the album any more needs a new code and is removed without a question',async()=>{
 const {ctx,box,press,load}=page([list(person('anna',null,[mac('a1','renew','Anna<s Mac')])),{ok:true},list(person('anna'))]);
 await load();assert.match(box.innerHTML,/<strong id="import-computer-a1">Anna&lt;s Mac<\/strong><small>Mac · Connected on/);assert.match(box.innerHTML,/aria-describedby="import-computer-a1">Remove</);assert.match(box.innerHTML,/Needs a new code/);
 assert.doesNotMatch(box.innerHTML,/After the album is restored/);
 ctx.agree=false;await press('computer-end',{computer:'a1',member:'anna',renew:true});
 assert.deepEqual(ctx.calls[1],['/disconnect',{connection:'a1'}]);assert.match(box.innerHTML,/No computer is connected\. After the album is restored/);
});
test('a code is on the page even when the list cannot be read after it',async()=>{
 const until='2026-12-31T10:00:00Z',{ctx,box,press,load}=page([list(person('anna')),{code:'123456789012',until},Error('No connection'),Error('No connection'),list(person('anna',null,[mac('new')]))]);
 await load();await press('code-new');
 assert.match(box.innerHTML,/1234 5678 9012/);assert.deepEqual(ctx.toasts,['No connection']);
 ctx.timers.pop()();await new Promise(setImmediate);assert.match(box.innerHTML,/1234 5678 9012/);
 ctx.timers.pop()();await new Promise(setImmediate);assert.match(box.innerHTML,/A computer is connected · Anna/);
});
test('the page says why the album cannot offer a code',async()=>{
 const {ctx,box,press,load}=page([list(person('anna')),Object.assign(Error('no port'),{status:409}),{...list(person('anna')),problem:'port',error:'The album cannot open its port'}]);
 await load();await press('code-new');
 assert.match(box.innerHTML,/role="alert">The album cannot open its port/);assert.doesNotMatch(box.innerHTML,/import-digits/);assert.deepEqual(ctx.toasts,[]);
});
test('Ukrainian texts',async()=>{
 const {box,load}=page([list(person('anna',{until:'2026-12-31T10:00:00Z'},[mac('a1','waiting')]))],'uk');
 await load();assert.match(box.innerHTML,/Комп’ютери, з яких надсилають фото/);
 assert.doesNotMatch(box.innerHTML,/2026 р\./);
 assert.doesNotMatch(box.innerHTML.replace(/<[^>]*>/g,' ').replace(/Anna|Mac/g,''),/[A-Za-z]{2,}/);
});
test('keyboard focus stays inside the section after actions and never jumps during polling',async()=>{
 const until='2026-12-31T10:00:00Z',{ctx,press,load}=page([list(person('anna')),{code:'123456789012',until},list(person('anna',{until})),list(person('anna',{until})),{ok:true},list(person('anna'))]);
 await load();assert.deepEqual(ctx.focused,[]);
 await press('code-new');assert.deepEqual(ctx.focused,['[data-code-end], [data-code-new]']);
 ctx.timers.pop()();await new Promise(setImmediate);assert.equal(ctx.focused.length,1,'background poll never steals focus');
 await press('code-end',{member:'anna'});assert.deepEqual(ctx.focused,['[data-code-end], [data-code-new]','[data-code-new]']);
});
test('inline per-person slots render connected computers and 12-digit codes beside each person',async()=>{
 const until='2026-12-31T10:00:00Z';
 const makeSlot=id=>{
  const classes=new Set();
  const grid={classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),has:c=>classes.has(c)}};
  return {dataset:{importSlot:id,importPerson:id},hidden:true,innerHTML:'',grid,closest:s=>s==='.fam-card-grid'?grid:{hidden:false},querySelector:()=>({focus(){}})};
 };
 const slotA=makeSlot('anna'),slotB=makeSlot('ben');
 const box={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''},closest:()=>({hidden:false}),querySelector:()=>({focus(){}})};
 let listClick=null;
 const listEl={addEventListener(ev,fn){if(ev==='click')listClick=fn}};
 const answers=[list(person('anna',null,[mac('m1','active','MacBook')]),person('ben')),{code:'123456789012',until},list(person('anna',null,[mac('m1','active','MacBook')]),person('ben',{until}))];
 const ctx={navigation:1,calls:[],timers:[],toasts:[],document:{hidden:false,querySelectorAll:s=>s==='#members-list [data-import-slot]'?[slotA,slotB]:[]},
  $:s=>s==='#members-list'?listEl:box,esc:v=>String(v).replace(/</g,'&lt;'),toast:t=>ctx.toasts.push(t),askAdmin:async()=>true,
  Locale:{locale:'en-GB',member:id=>({anna:'Anna',ben:'Ben'})[id]||id,error:t=>t},
  setTimeout:fn=>{ctx.timers.push(fn);return 1},clearTimeout(){ctx.timers.length=0}};
 ctx.api=async(path,payload)=>{ctx.calls.push([path.replace('/api/admin/import/people',''),payload&&JSON.parse(JSON.stringify(payload))]);return answers.shift()};
 vm.runInNewContext(fs.readFileSync('dist/admin-import-people.js','utf8')+';this.People=ImportPeople',ctx);
 await ctx.People.load();
 assert.equal(box.hidden,true);
 assert.equal(slotA.hidden,false);assert.equal(slotA.grid.classList.has('has-computers'),true);
 assert.match(slotA.innerHTML,/MacBook/);assert.match(slotA.innerHTML,/Make a code for a computer/);
 assert.equal(slotB.hidden,false);assert.match(slotB.innerHTML,/Make a code for a computer/);
 // Clicking Make a code inside Ben's card requests a code for Ben, renders 12 digits in groups of four, and moves focus to Cancel the code.
 let focused=null;
 slotB.querySelector=sel=>{
  const hasCancel=slotB.innerHTML.includes('data-code-end'),hasNew=slotB.innerHTML.includes('data-code-new');
  if(sel.includes('[data-code-end]')&&hasCancel)return {focus(){focused='code-end'}};
  if(sel.includes('[data-code-new]')&&hasNew)return {focus(){focused='code-new'}};
  return null;
 };
 const btn={disabled:false,matches:s=>s==='[data-code-new]',closest:s=>s==='button'||s==='[data-import-slot] button'?btn:s==='[data-import-person]'?slotB:null};
 await listClick({target:btn});
 assert.deepEqual(ctx.calls[1],['/code',{member:'ben'}]);
 assert.match(slotB.innerHTML,/1234 5678 9012/);
 assert.doesNotMatch(slotA.innerHTML,/1234 5678 9012/);
 assert.doesNotMatch(slotB.innerHTML,/8780|firewall/);
 assert.equal(focused,'code-end');
});
test('code box shows the firewall port line only when the album answers on an apps port (EN and UK)',async()=>{
 const until='2026-12-31T10:00:00Z';
 for(const lang of ['en','uk']){
  const withPort=page([list(person('anna')),{code:'123456789012',until,port:8780},list(person('anna',{until}))],lang);
  await withPort.load();await withPort.press('code-new');
  assert.match(withPort.box.innerHTML,/8780/);
  assert.match(withPort.box.innerHTML,lang==='uk'?/брандмауер.*8780/:(/firewall.*8780/));
  if(lang==='uk')assert.doesNotMatch(withPort.box.innerHTML.replace(/<[^>]*>/g,' ').replace(/Anna|Our Days|Mac|Windows/g,''),/[A-Za-z]{2,}/);
  const noPort=page([list(person('anna')),{code:'123456789012',until},list(person('anna',{until}))],lang);
  await noPort.load();await noPort.press('code-new');
  assert.doesNotMatch(noPort.box.innerHTML,/8780|firewall|брандмауер/);
 }
});
test('copy buttons use TellUs.copy over plain HTTP and HTTPS, and hide localhost addresses (EN and UK)',async()=>{
 const until='2026-12-31T10:00:00Z';
 function runWithEnv({lang='en',origin='http://192.168.1.42:8779',hostname='192.168.1.42',secure=false,execOk=true,clipOk=true}={}){
  const nodes={'.import-digits':{kind:'digits'},'.import-address':{kind:'address'}};
  const selected=[],copied=[];
  const box={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''},closest:()=>({hidden:false}),querySelector:sel=>nodes[sel]||{focus(){}}};
  const answers=[list(person('anna')),{code:'123456789012',until},list(person('anna',{until}))];
  const ctx={navigation:1,activeTool:'members',calls:[],timers:[],toasts:[],selected,copied,
   window:{isSecureContext:secure},location:{origin,hostname},
   navigator:{clipboard:{writeText:async t=>{if(!clipOk)throw Error('no');copied.push(['clip',t])}}},
   document:{hidden:false,createRange:()=>({selectNodeContents(n){selected.push(n)}}),execCommand:cmd=>{copied.push(['exec',cmd]);return execOk}},
   getSelection:()=>({removeAllRanges(){},addRange(){}}),
   $:()=>box,esc:v=>String(v).replace(/</g,'&lt;'),toast:t=>ctx.toasts.push(t),tabSignal:()=>undefined,askAdmin:async()=>true,
   Locale:{locale:lang==='uk'?'uk':'en-GB',member:id=>({anna:'Anna'})[id]||id,error:t=>t},
   setTimeout:fn=>{ctx.timers.push(fn);return 1},clearTimeout(){ctx.timers.length=0}};
  ctx.api=async(path,payload)=>{ctx.calls.push([path,payload]);return answers.shift()};
  vm.runInNewContext(fs.readFileSync(`dist/admin-tell-us${lang==='uk'?'.uk':''}.js`,'utf8')+';\n'+fs.readFileSync(`dist/admin-import-people${lang==='uk'?'.uk':''}.js`,'utf8')+';this.People=ImportPeople',ctx);
  const press=async what=>{
   const button={disabled:false,matches:k=>k===`[data-${what}]`,closest:k=>k==='button'?button:k==='.fam-code-box,.import-code'?box:null};
   await box.onclick({target:button});assert.equal(button.disabled,false);
  };
  return {ctx,box,press,load:()=>ctx.People.load()};
 }
 // Plain HTTP on LAN: shows address and copies via marked selection + execCommand.
 const httpLan=runWithEnv({origin:'http://192.168.1.42:8779',hostname:'192.168.1.42',secure:false,execOk:true});
 await httpLan.load();await httpLan.press('code-new');
 assert.match(httpLan.box.innerHTML,/http:\/\/192\.168\.1\.42:8779/);
 assert.match(httpLan.box.innerHTML,/data-address-copy/);
 await httpLan.press('code-copy');
 assert.deepEqual(httpLan.ctx.selected,[{kind:'digits'}]);
 assert.deepEqual(httpLan.ctx.copied,[['exec','copy']]);
 assert.deepEqual(httpLan.ctx.toasts,['Code copied.']);
 await httpLan.press('address-copy');
 assert.deepEqual(httpLan.ctx.selected,[{kind:'digits'},{kind:'address'}]);
 assert.deepEqual(httpLan.ctx.copied,[['exec','copy'],['exec','copy']]);
 assert.deepEqual(httpLan.ctx.toasts,['Code copied.','Address copied.']);
 // Plain HTTP when execCommand fails: leaves text marked and shows keyboard-copy toast.
 const httpFail=runWithEnv({origin:'http://192.168.1.42:8779',hostname:'192.168.1.42',secure:false,execOk:false});
 await httpFail.load();await httpFail.press('code-new');
 await httpFail.press('code-copy');
 assert.deepEqual(httpFail.ctx.toasts,['The code is marked. Copy it with your keyboard.']);
 // Secure HTTPS on LAN: uses navigator.clipboard.writeText directly.
 const httpsLan=runWithEnv({origin:'https://album.local',hostname:'album.local',secure:true});
 await httpsLan.load();await httpsLan.press('code-new');
 await httpsLan.press('code-copy');await httpsLan.press('address-copy');
 assert.deepEqual(httpsLan.ctx.copied,[['clip','1234 5678 9012'],['clip','https://album.local']]);
 assert.deepEqual(httpsLan.ctx.toasts,['Code copied.','Address copied.']);
 // Localhost / 127.0.0.1 / [::1]: never shows the useless loopback address or Copy address; explains where to find the right one.
 for(const [origin,hostname] of [['http://localhost:8779','localhost'],['http://127.0.0.1:8779','127.0.0.1'],['http://[::1]:8779','[::1]']]){
  for(const lang of ['en','uk']){
   const local=runWithEnv({lang,origin,hostname});
   await local.load();await local.press('code-new');
   assert.doesNotMatch(local.box.innerHTML,/127\.0\.0\.1|localhost|\[::1\]|data-address-copy/);
   assert.match(local.box.innerHTML,lang==='uk'?/домашній мережі/:(/home network address/));
   if(lang==='uk')assert.doesNotMatch(local.box.innerHTML.replace(/<[^>]*>/g,' ').replace(/Anna|Mac|Our Days|Windows/g,''),/[A-Za-z]{2,}/);
  }
 }
});
