/* Family: which computers send photos for whom. An administrator makes a code, and a person types it once into the import
   app. The part stays hidden while the album does not offer codes to the apps. Loaded before admin.js, whose $, api, esc,
   toast, askAdmin and navigation it uses once the page runs. */
const ImportPeople=(()=>{
 'use strict';
 const url='/api/admin/import/people',every=5000;
 let answer=null,fresh=false,shown=null,chosen='',timer=0,run=0;   // shown: the code just made. The album never says it a second time.
 const box=()=>$('#import-people');
 const name=id=>esc(Locale.member(id));
 const day=at=>esc(new Date(at).toLocaleDateString(Locale.locale,{day:'numeric',month:'long',year:'numeric'}).replace(/\s*р\.$/,''));
 const kinds={mac:'Mac',windows:'Комп’ютер з Windows',phone:'Телефон'};
 function computer(c){
  const waits=c.state==='waiting',renew=c.state==='renew',kind=esc(kinds[c.app]||c.app),cid=`import-computer-${esc(c.id)}`;
  return `<li data-computer="${esc(c.id)}"${renew?' data-renew':''}><span><strong id="${cid}">${c.name?esc(c.name):kind}</strong><small>${c.name?kind+' · ':''}${'Підключено'} ${day(c.created)}</small>${renew?'<small>Потрібен новий код, бо альбом відновлено або тепер він має власний HTTPS</small>':''}${waits?'<small>Чекає на вас, бо альбом відновлено з резервної копії</small>':''}</span>
   ${waits?`<button type="button" class="text-button" data-computer-confirm aria-describedby="${cid}">Дозволити надсилати знову</button>`:''}<button type="button" class="text-button" data-computer-end aria-describedby="${cid}">${renew?'Вилучити':'Відключити'}</button></li>`;
 }
 function person(p){
  const waits=p.code&&shown?.member!==p.member;   // the code just made stands above, with its digits
  if(!waits&&!p.connections.length)return '';
  return `<section data-import-person="${esc(p.member)}"><h4>${name(p.member)}</h4><ul>${p.connections.map(computer).join('')}
   ${waits?`<li><span>${'Код чекає на комп’ютер'}<small>${'Діє до'} ${day(p.code.until)}</small></span><button type="button" class="text-button" data-code-end>Скасувати код</button></li>`:''}</ul></section>`;
 }
 function code(){
  if(!shown)return '';
  const who=name(shown.member);
  if(shown.used)return `<div class="import-code"><p><strong>${'Комп’ютер підключено'} · ${who}</strong></p></div>`;
  return `<div class="import-code"><p><strong>${'Код для одного комп’ютера'} · ${who}</strong></p><p class="import-digits">${shown.code.match(/.{4}/g).join(' ')}</p>
   <p>Введіть його в застосунку для імпорту на тому комп’ютері. Код діє один раз. Запишіть його зараз: альбом показує код лише раз.</p><p class="muted">${'Діє до'} ${day(shown.until)}</p>
   <div class="training-card-actions"><button type="button" class="text-button" data-code-end>Скасувати код</button></div></div>`;
 }
 function draw(){
  const b=box(),people=answer?.people||[];
  b.hidden=!answer?.offered||!people.length;
  if(b.hidden){b.replaceChildren();return}
  if(!people.some(p=>p.member===chosen))chosen=people[0].member;
  b.innerHTML=`<h3>Комп’ютери, з яких надсилають фото</h3><p class="muted">Створіть код для людини й введіть його в застосунку для імпорту на її комп’ютері. Так альбом знатиме, чиї фото надходять. Надсилати без коду теж можна.</p>
   ${answer.problem?`<p role="alert">${esc(Locale.error(answer.error))}</p>`:''}
   <div class="import-new"><label>Хто користується комп’ютером?<select>${people.map(p=>`<option value="${esc(p.member)}" ${p.member===chosen?'selected':''}>${name(p.member)}</option>`).join('')}</select></label><button type="button" class="text-button" data-code-new>Створити код</button></div>
   <div aria-live="polite">${code()}</div>${people.map(person).join('')}
   ${shown||people.some(p=>p.connections.length)?'':'<p class="muted">Жоден комп’ютер не підключено. Після відновлення альбому з резервної копії кожному комп’ютеру потрібен новий код.</p>'}`;
 }
 function watch(){
  clearTimeout(timer);
  if(shown&&!shown.used)timer=setTimeout(()=>{if(shown&&!box().closest('section').hidden&&!document.hidden)read().catch(()=>watch());else watch()},every);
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
  if(!same||fresh||!box().innerHTML)draw();
  fresh=false;
  watch();
 }
 async function make(){
  const before=answer.people.find(p=>p.member===chosen)?.connections.map(c=>c.id)||[];
  try{shown={member:chosen,before,...await api(url+'/code',{member:chosen})}}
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
  const ident=button.closest('[data-computer]')?.dataset.computer,member=button.closest('[data-import-person]')?.dataset.importPerson||shown?.member;
  button.disabled=true;
  let focusAfter=null;
  try{
   if(button.matches('[data-code-new]')){await make();focusAfter='[data-code-new]'}
   else if(button.matches('[data-code-end]')){if(shown?.member===member)shown=null;await change('code/cancel',{member});focusAfter='[data-code-new]'}
   else if(button.matches('[data-computer-confirm]')){await change('confirm',{connections:[ident]});focusAfter='[data-code-new]'}
   else if(button.closest('[data-renew]')||await askAdmin('members','Відключити цей комп’ютер?','Відключити','Він більше не зможе надсилати фото від імені цієї людини. Фото, які вже надійшли, залишаться в альбомі. Щоб підключити його знову, створіть новий код.',{danger:true})){await change('disconnect',{connection:ident});focusAfter='[data-code-new]'}
  }catch(err){toast(err.message)}
  finally{
   button.disabled=false;
   if(focusAfter)box().querySelector?.(focusAfter)?.focus?.();
  }
 }
 return {
  async load(){
   const b=box();
   b.onclick=click;b.onchange=ev=>{if(ev.target.matches('select'))chosen=ev.target.value};
   fresh=true;
   try{await read()}catch(err){if(err.status!==404)throw err;b.hidden=true}   // 404: an album that is not at home
  },
  clear(){answer=shown=null;chosen='';clearTimeout(timer)}
 };
})();
