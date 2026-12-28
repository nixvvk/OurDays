// The setup-code form of the admin page: what a new album asks for, in English and Ukrainian.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const {coreAdminScripts}=require('./admin_scripts.cjs');
function adminPage(lang){
 const uk=lang==='uk',html=fs.readFileSync(uk?'dist/admin-uk.html':'dist/admin.html','utf8');
 const core=coreAdminScripts(lang);
 const scripts=[core[0],...['admin-setup','admin-welcome','admin-videos'].map(name=>name+(uk?'.uk.js':'.js')),...core.slice(1)];
 const at=scripts.map(name=>html.indexOf(`src="/${name}"`));
 assert.ok(at.every((n,i)=>n>(at[i-1]||0)),'the form scripts are loaded before the admin page script');
 const ctx={window:{addEventListener(){}},location:{hash:'',search:'',pathname:'/',replace(){},assign(){}},URLSearchParams,
  localStorage:{getItem(){return null},setItem(){}},
  document:{documentElement:{lang},addEventListener(){},querySelector(){return {addEventListener(){}}},querySelectorAll(){return []}},
  fetch:async()=>({ok:true,json:async()=>({configured:false})})};
 vm.createContext(ctx);
 const run=name=>vm.runInContext(fs.readFileSync('dist/'+name,'utf8'),ctx);
 run('locale-data.js');run('locale.js');ctx.Locale=ctx.window.Locale;scripts.forEach(run);
 return {ctx,html};
}
for(const lang of ['en','uk']){
test(lang+' a new album asks for the setup code and makes the first administrator',async()=>{
 const {ctx,html}=adminPage(lang);
 const form=html.match(/<form id="admin-setup"[^]*?<\/form>/)[0];
 assert.match(form,/^<form id="admin-setup" class="admin-login" hidden>/);
 assert.match(form,/name="code" inputmode="numeric" autocomplete="off" placeholder="[^"]+" required/);
 const nodes=new Map(),sent=[];
 const node=key=>{if(!nodes.has(key))nodes.set(key,{textContent:'',hidden:true,focus(){this.focused=true}});return nodes.get(key)};
 ctx.document.querySelector=node;ctx.location.protocol='http:';ctx.location.hostname='album.local';
 const setup=node('#admin-setup'),button={disabled:false};
 setup.elements={code:{value:'1234 5678',focus(){this.focused=true}},name:{value:'Mum'},password:{value:'made-up password 1'},again:{value:'made-up password 2'}};
 setup.querySelector=()=>button;setup.reset=()=>{setup.cleared=true};
 const cleared=[];
 let loads=0,answer={ok:false,status:403,json:async()=>({error:'Wrong setup code. It is shown where the album was started.'})};
 ctx.fetch=async(url,options)=>{sent.push([url,JSON.parse(options.body)]);return answer};
 ctx.load=async()=>{loads++};ctx.localStorage={removeItem(key){cleared.push(key)}};
 ctx.showSetup();
 assert.equal(setup.hidden,false);assert.equal(setup.elements.code.focused,true);
 assert.equal(node('#insecure-login').hidden,false);
 assert.match(node('#admin-status').textContent,lang==='uk'?/код налаштування/:/setup code/);
 const event={preventDefault(){},target:setup};
 await ctx.createFirstAdministrator(event);
 assert.equal(sent.length,0);assert.match(node('#setup-error').textContent,lang==='uk'?/не збігаються/:/differ/);
 setup.elements.again.value='made-up password 1';
 await ctx.createFirstAdministrator(event);
 assert.match(node('#setup-error').textContent,lang==='uk'?/^Неправильний код/:/^Wrong setup code/);
 assert.equal(loads,0);assert.equal(setup.hidden,false);assert.equal(button.disabled,false);
 answer={ok:true,status:200,json:async()=>({ok:true})};
 await ctx.createFirstAdministrator(event);
 assert.deepEqual(sent[1],['/api/admin/setup',{code:'1234 5678',name:'Mum',password:'made-up password 1'}]);
 assert.equal(loads,1);assert.deepEqual(cleared,['ourdays-welcome'],'the welcome page starts from the beginning');assert.equal(setup.hidden,true);assert.equal(setup.cleared,true);assert.equal(node('#setup-error').textContent,'');
});
}
