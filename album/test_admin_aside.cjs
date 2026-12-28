// Hidden photos and videos: the list of what was set aside in Sort imports, in English and Ukrainian.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const id=n=>String(n).repeat(32);
const video=(n,more={})=>({id:id(n),date:'2026-07-04T20:30:00',seconds:75.4,bytes:2.5e9,private:false,until:1798000000,thumb:'/t'+n,full:'/v'+n,...more});
const photo=(n,more={})=>({id:id(n),date:'',bytes:4e6,private:false,thumb:'/t'+n,full:'/f'+n,...more});
function page(lang,lists,{agree=true}={}){
 const uk=lang==='uk',html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8'),script=uk?'admin-aside.uk.js':'admin-aside.js';
 assert.ok(html.indexOf(`src="/${script}"`)>0&&html.indexOf(`src="/${script}"`)<html.indexOf(uk?'src="/admin.uk.js"':'src="/admin.js"'));
 assert.match(html,/<p id="admin-pending"/);   // the script puts its section after it
 const buttons={},cards=()=>[...box.innerHTML.matchAll(/data-aside="(\w+)"/g)].map(m=>({dataset:{aside:m[1]},classList:{toggle(){}},querySelector:()=>({})}));
 const box={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML=''},scrollIntoView(){},setAttribute(){},removeAttribute(){},
  querySelector:key=>buttons[key]||={},querySelectorAll:cards};
 const asked=[],sent=[],said=[],questions=[];
 const ctx={$:key=>key==='#admin-aside'?box:null,esc:s=>String(s??''),fmt:d=>d.slice(0,10),size:b=>(b/1e9).toFixed(1)+' GB',AlbumVideo:{clock:s=>'1:'+Math.floor(s-60)},toast:t=>said.push(t),
  // As the page's own dialog: the answer of `submit`, or false.
  askAdmin:async(tool,title,action,text,{danger,submit})=>{questions.push({tool,title,action,text,danger});return agree?submit():false},
  api:async(path,body)=>{
   if(body){
    sent.push([path,JSON.parse(JSON.stringify(body))]);
    const gone=body.all?lists[body.kind].map(i=>i.id):body.items,bytes=lists[body.kind].filter(i=>gone.includes(i.id)).reduce((s,i)=>s+i.bytes,0);
    lists[body.kind]=lists[body.kind].filter(i=>!gone.includes(i.id));
    return {ok:true,deleted:gone.length,returned:gone.length,bytes};
   }
   asked.push(path);
   const at=new URL('http://a'+path).searchParams,kind=at.get('kind')||(lists.video.length||!lists.photo.length?'video':'photo');
   const total=k=>({count:lists[k].length,bytes:lists[k].reduce((s,i)=>s+i.bytes,0)});
   return {totals:{video:total('video'),photo:total('photo')},kind,offset:0,page:48,ticket:'ticket-'+kind,items:lists[kind]};
  }};
 vm.createContext(ctx);vm.runInContext(fs.readFileSync('dist/'+script,'utf8')+';globalThis.AdminAside=AdminAside',ctx);
 const press=async data=>{await box.onclick({target:{closest:()=>({dataset:data})}})};
 const tick=n=>box.onchange({target:{dataset:{asideTick:''},closest:()=>({dataset:{aside:id(n)}})}});
 return {ctx,box,buttons,asked,sent,said,questions,press,tick};
}
test('nothing is shown when nothing was set aside',async()=>{
 const p=page('en',{video:[],photo:[]});await p.ctx.AdminAside.load();
 assert.equal(p.box.hidden,true);assert.equal(p.box.innerHTML,'');
});
test('the numbers and the space come first, the pictures only after a press',async()=>{
 const p=page('en',{video:[video(1),video(2)],photo:[photo(3)]});await p.ctx.AdminAside.load();
 assert.equal(p.box.hidden,false);
 assert.match(p.box.innerHTML,/Videos: 2 · 5\.0 GB\. Photos: 1 · 0\.0 GB\./);assert.doesNotMatch(p.box.innerHTML,/<img/);
 await p.press({asideOpen:''});
 assert.equal(p.box.innerHTML.split('<img').length,3);assert.match(p.box.innerHTML,/Deleted by itself on 2026-12-2\d/);
 assert.match(p.box.innerHTML,/Delete all set-aside videos \(2 · 5\.0 GB\)/);
});
test('only the ticked ones are deleted, after a question with their number and space',async()=>{
 const p=page('en',{video:[video(1),video(2)],photo:[]});await p.ctx.AdminAside.load();await p.press({asideOpen:''});
 assert.equal(p.buttons['[data-aside-delete]'].disabled,true);
 await p.press({asideDelete:''});assert.equal(p.questions.length,0,'nothing is ticked');
 p.tick(2);assert.equal(p.buttons['[data-aside-delete]'].textContent,'Delete for good (1)');
 await p.press({asideDelete:''});
 assert.equal(p.questions[0].title,'Delete set-aside videos for good (1)?');assert.equal(p.questions[0].danger,true);
 assert.match(p.questions[0].text,/cannot be undone.*2\.5 GB\.\n\nThe originals/s);
 assert.deepEqual(p.sent,[['/api/admin/aside/delete',{kind:'video',confirm:1,items:[id(2)]}]]);
 assert.deepEqual(p.said,['Deleted for good: 1. Space freed: 2.5 GB.']);
 assert.equal(p.box.innerHTML.split('<img').length,2,'the list is asked for again');
});
test('all of one kind go with the ticket of the shown list, and nothing without a yes',async()=>{
 const lists={video:[video(1),video(2)],photo:[photo(3)]};
 const no=page('en',lists,{agree:false});await no.ctx.AdminAside.load();await no.press({asideOpen:''});await no.press({asideAll:''});
 assert.equal(no.questions.length,1);assert.deepEqual(no.sent,[]);
 const p=page('en',lists);await p.ctx.AdminAside.load();await p.press({asideOpen:''});await p.press({asideAll:''});
 assert.deepEqual(p.sent,[['/api/admin/aside/delete',{kind:'video',confirm:2,all:true,ticket:'ticket-video'}]]);
 assert.match(p.box.innerHTML,/data-aside-kind="photo" aria-pressed="true"/,'the photos that are left show next');
});
test('ticked ones return to the waiting list without a question',async()=>{
 const p=page('en',{video:[],photo:[photo(3),photo(4)]});await p.ctx.AdminAside.load();await p.press({asideOpen:''});
 await p.press({asideEvery:''});await p.press({asideReturn:''});
 assert.deepEqual(p.sent,[['/api/admin/aside/return',{kind:'photo',items:[id(3),id(4)]}]]);
 assert.equal(p.questions.length,0);assert.equal(p.box.hidden,true);
});
test('an older service leaves the page as it was, another failure is told',async()=>{
 const p=page('en',{video:[],photo:[]}),fail=status=>{p.ctx.api=async()=>{throw Object.assign(new Error('x'),{status})}};
 fail(404);await p.ctx.AdminAside.load();assert.equal(p.box.hidden,true);
 fail(500);await assert.rejects(p.ctx.AdminAside.load());
});
test('no English is left on the Ukrainian page',async()=>{
 const p=page('uk',{video:[video(1,{private:true})],photo:[photo(3)]});await p.ctx.AdminAside.load();
 const clean=()=>assert.doesNotMatch(p.box.innerHTML.replace(/<[^>]*>/g,' ').replace(/GB/g,''),/[A-Za-z]{3}/);
 clean();await p.press({asideOpen:''});clean();await p.press({asideKind:'photo'});clean();
 p.tick(3);await p.press({asideDelete:''});
 for(const text of [p.questions[0].title,p.questions[0].text,p.questions[0].action,p.said[0],p.buttons['[data-aside-return]'].textContent])assert.doesNotMatch(text.replace(/GB/g,''),/[A-Za-z]{3}/);
});
