/* Family: which computers send photos for whom. An administrator makes a code, and a person types it once into the import
   app. The part stays hidden while the album does not offer codes to the apps. Loaded before admin.js, whose $, api, esc,
   toast, askAdmin and navigation it uses once the page runs, and TellUs.copy from admin-tell-us.js. */
const ImportPeople=(()=>{
 'use strict';
 const url='/api/admin/import/people',every=5000;
 let answer=null,fresh=false,shown=null,chosen='',timer=0,run=0,boundList=null;   // shown: the code just made. The album never says it a second time.
 const box=()=>$('#import-people');
 const name=id=>{
  const m=typeof family!=='undefined'&&family?.members?.find?.(x=>x.id===id);
  const label=m&&(m.name?.[Locale.lang]||m.name?.[family.sourceLanguage]||Object.values(m.name||{}).find(Boolean));
  return esc(label||Locale.member(id));
 };
 const day=at=>esc(new Date(at).toLocaleDateString(Locale.locale,{day:'numeric',month:'long',year:'numeric'}).replace(/\s*р\.$/,''));
 const kinds={mac:'Mac',windows:'Windows computer',phone:'Phone'};
 const slots=()=>typeof document!=='undefined'&&typeof document.querySelectorAll==='function'?[...document.querySelectorAll('#members-list [data-import-slot]')]:[];
 function computer(c,inline){
  const waits=c.state==='waiting',renew=c.state==='renew',kind=esc(kinds[c.app]||c.app),cid=`import-computer-${esc(c.id)}`;
  const cls=inline?' class="fam-comp-item"':'';
  const actions=`${waits?`<button type="button" class="text-button" data-computer-confirm aria-describedby="${cid}">Let it send again</button>`:''}<button type="button" class="text-button" data-computer-end aria-describedby="${cid}">${renew?'Remove':'Disconnect'}</button>`;
  return `<li${cls} data-computer="${esc(c.id)}"${renew?' data-renew':''}><span><strong id="${cid}">${c.name?esc(c.name):kind}</strong><small>${c.name?kind+' · ':''}${'Connected on'} ${day(c.created)}</small>${renew?'<small>Needs a new code, because the album was restored or now has its own HTTPS</small>':''}${waits?'<small>Waits for you, because the album was restored from a backup</small>':''}</span>${inline?`<div class="fam-comp-actions">${actions}</div>`:actions}</li>`;
 }
 function person(p){
  const waits=p.code&&shown?.member!==p.member;   // the code just made stands above, with its digits
  if(!waits&&!p.connections.length)return '';
  return `<section data-import-person="${esc(p.member)}"><h4>${name(p.member)}</h4><ul>${p.connections.map(c=>computer(c,false)).join('')}
   ${waits?`<li><span>${'A code waits for a computer'}<small>${'Valid until'} ${day(p.code.until)}</small></span><button type="button" class="text-button" data-code-end>Cancel the code</button></li>`:''}</ul></section>`;
 }
 const isLocal=host=>!host||['localhost','127.0.0.1','::1','[::1]'].includes(host.toLowerCase())||host.startsWith('127.');
 const albumAddress=()=>{
  if(typeof location==='undefined'||!location.origin||location.origin==='null')return {addr:'',local:false};
  if(isLocal(location.hostname||''))return {addr:'',local:true};
  return {addr:location.origin,local:false};
 };
 function code(inline){
  if(!shown)return '';
  const who=name(shown.member);
  const cls=inline?'fam-code-box':'import-code';
  if(shown.used)return `<div class="${cls}"><p><strong>${'A computer is connected'} · ${who}</strong></p></div>`;
  const {addr,local}=albumAddress();
  return `<div class="${cls}"><p><strong>${'Code for one computer'} · ${who}</strong></p><p class="import-digits">${shown.code.match(/.{4}/g).join(' ')}</p>
   ${addr?`<p class="muted">${'Album address'}: <code class="import-address">${esc(addr)}</code></p>`:local?`<p class="muted">${'For another computer, use the home network address printed when the album started.'}</p>`:''}
   <p>Type it into the Our Days Mac or Windows app on that computer (under Rules or People). It works once. Write it down now: the album shows it only this once.</p>${shown.port?`<p class="muted">${'If a firewall blocks the connection, allow port {port} from your home network.'.replace('{port}',esc(String(shown.port)))}</p>`:''}<p class="muted">${'Valid until'} ${day(shown.until)}</p>
   <div class="training-card-actions"><button type="button" class="text-button" data-code-copy>Copy code</button>${addr?'<button type="button" class="text-button" data-address-copy>Copy address</button>':''}<button type="button" class="text-button" data-code-end>Cancel the code</button></div></div>`;
 }
 function drawInline(slotList){
  const b=box(),people=answer?.people||[],offered=!!answer?.offered;
  const byId=new Map(people.map(p=>[p.member,p]));
  for(const slot of slotList){
   const memberId=slot.dataset.importSlot,p=offered?byId.get(memberId):null;
   const grid=slot.closest?.('.fam-card-grid');
   if(!p){
    slot.hidden=true;slot.replaceChildren?.();slot.innerHTML='';
    grid?.classList?.remove?.('has-computers');
    continue;
   }
   const isShown=shown&&shown.member===memberId;
   const waits=p.code&&!isShown;
   const rows=[...p.connections.map(c=>computer(c,true))];
   if(waits){
    rows.push(`<li class="fam-comp-item"><span><strong>${'A code waits for a computer'}</strong><small>${'Valid until'} ${day(p.code.until)}</small></span><div class="fam-comp-actions"><button type="button" class="text-button" data-code-end>Cancel the code</button></div></li>`);
   }
   slot.innerHTML=`<p class="fam-comp-title">Computers that send photos</p>${rows.length?`<ul class="fam-comp-list">${rows.join('')}</ul>`:''}${isShown?`<div aria-live="polite">${code(true)}</div>`:''}${isShown&&!shown.used?'':`<button type="button" class="fam-code-btn" data-code-new>Make a code for a computer</button>`}`;
   slot.hidden=false;
   grid?.classList?.add?.('has-computers');
  }
  if(offered&&answer?.problem){
   b.hidden=false;
   b.innerHTML=`<p role="alert">${esc(Locale.error(answer.error))}</p>`;
  }else{
   b.hidden=true;b.replaceChildren?.();b.innerHTML='';
  }
  const listEl=$('#members-list');
  if(listEl&&boundList!==listEl&&typeof listEl.addEventListener==='function'){
   boundList=listEl;
   listEl.addEventListener('click',ev=>{
    if(ev.target.closest?.('[data-import-slot] button'))return click(ev);
   });
  }
 }
 function draw(){
  const slotList=slots();
  if(slotList.length){drawInline(slotList);return}
  const b=box(),people=answer?.people||[];
  b.hidden=!answer?.offered||!people.length;
  if(b.hidden){b.replaceChildren();return}
  if(!people.some(p=>p.member===chosen))chosen=people[0].member;
  b.innerHTML=`<h3>Computers that send photos</h3><p class="muted">Make a code for a person and type it into the import app on their computer. The album then knows whose photos arrive. Sending without a code still works.</p>
   ${answer.problem?`<p role="alert">${esc(Locale.error(answer.error))}</p>`:''}
   <div class="import-new"><label>Who uses the computer?<select>${people.map(p=>`<option value="${esc(p.member)}" ${p.member===chosen?'selected':''}>${name(p.member)}</option>`).join('')}</select></label><button type="button" class="text-button" data-code-new>Make a code</button></div>
   <div aria-live="polite">${code(false)}</div>${people.map(person).join('')}
   ${shown||people.some(p=>p.connections.length)?'':'<p class="muted">No computer is connected. After the album is restored from a backup, each computer needs a new code.</p>'}`;
 }
 function watch(){
  clearTimeout(timer);
  const host=slots()[0]||box();
  if(shown&&!shown.used)timer=setTimeout(()=>{if(shown&&!host?.closest?.('section')?.hidden&&!document.hidden)read().catch(()=>watch());else watch()},every);
 }
 async function read(){
  const mine=++run,version=navigation,next=await api(url);
  if(mine!==run||version!==navigation)return;
  const now=next.people.find(p=>p.member===shown?.member),same=JSON.stringify(next)===JSON.stringify(answer);
  // The code is gone and there is one computer more: the person has typed it.
  if(shown&&!shown.used&&!now?.code){
   if((now?.connections||[]).some(c=>!shown.before.includes(c.id)))shown.used=true;else shown=null;
  }
  answer=next;
  // Drawing again would take the focus from a control for nothing.
  if(!same||fresh||(!slots().length&&!box().innerHTML))draw();
  fresh=false;
  watch();
 }
 async function make(targetMember){
  const who=targetMember||chosen;
  const before=answer.people.find(p=>p.member===who)?.connections.map(c=>c.id)||[];
  try{shown={member:who,before,...await api(url+'/code',{member:who})}}
  catch(err){shown=null;if(err.status!==409){draw();throw err}}   // the list then says why the album cannot offer codes
  fresh=true;
  // The album says a code only once, so it is on the page before anything else can fail.
  if(shown){draw();watch()}
  await read();
 }
 async function change(what,body){await api(`${url}/${what}`,body);fresh=true;await read()}
 async function click(ev){
  const button=ev.target.closest('button');
  if(!button)return;
  const ident=button.closest('[data-computer]')?.dataset.computer,slot=button.closest('[data-import-person]'),member=slot?.dataset.importPerson||shown?.member;
  button.disabled=true;
  let focusAfter=null;
  try{
   if(button.matches('[data-code-new]')){await make(member);focusAfter='[data-code-end], [data-code-new]'}
   else if(button.matches('[data-code-copy]')){const text=shown?.code?shown.code.match(/.{4}/g).join(' '):'';const card=button.closest('.fam-code-box,.import-code')||slot||box();if(text)await TellUs.copy(text,card?.querySelector?.('.import-digits'),'Code copied.','The code is marked. Copy it with your keyboard.')}
   else if(button.matches('[data-address-copy]')){const {addr}=albumAddress();const card=button.closest('.fam-code-box,.import-code')||slot||box();if(addr)await TellUs.copy(addr,card?.querySelector?.('.import-address'),'Address copied.','The address is marked. Copy it with your keyboard.')}
   else if(button.matches('[data-code-end]')){if(shown?.member===member)shown=null;await change('code/cancel',{member});focusAfter='[data-code-new]'}
   else if(button.matches('[data-computer-confirm]')){await change('confirm',{connections:[ident]});focusAfter='[data-code-new]'}
   else if(button.closest('[data-renew]')||await askAdmin('members','Disconnect this computer?','Disconnect','It can no longer send photos for this person. Photos that arrived stay in the album. To connect it again, make a new code.',{danger:true})){await change('disconnect',{connection:ident});focusAfter='[data-code-new]'}
  }catch(err){toast(err.message)}
  finally{
   button.disabled=false;
   if(focusAfter)(slot?.querySelector?slot:box()).querySelector?.(focusAfter)?.focus?.();
  }
 }
 return {
  async load(){
   const b=box();
   b.onclick=click;b.onchange=ev=>{if(ev.target.matches('select'))chosen=ev.target.value};
   fresh=true;
   try{await read()}catch(err){if(err.status!==404)throw err;b.hidden=true;for(const s of slots()){s.hidden=true;s.closest?.('.fam-card-grid')?.classList?.remove?.('has-computers')}}   // 404: an album that is not at home
  },
  render(){if(answer)draw()},
  clear(){answer=shown=null;chosen='';clearTimeout(timer)}
 };
})();
