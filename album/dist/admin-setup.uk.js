// A new album: the one-time code from the terminal or the container log makes the first administrator.
// Loaded before admin.js, whose $, api, byName, load and warnUnprotected it uses once the page runs.
function showSetup(){
 const form=$('#admin-setup');
 $('#sign-in-hint').hidden=true;
 warnUnprotected();
 form.onsubmit=createFirstAdministrator;
 form.hidden=false;
 $('#admin-status').textContent='Цей альбом ще не має адміністратора. Введіть код налаштування, показаний там, де запускали альбом: у терміналі або в журналі контейнера.';
 form.elements.code.focus();
}
async function createFirstAdministrator(ev){
 ev.preventDefault();
 const form=ev.target,field=form.elements,error=$('#setup-error'),button=form.querySelector('button');
 error.textContent='';
 if(field.password.value!==field.again.value){error.textContent='Паролі не збігаються. Введіть двічі той самий пароль.';return}
 button.disabled=true;
 try{
  await api('/api/admin/setup',{code:field.code.value,name:field.name.value,password:field.password.value});
  form.reset();form.hidden=true;byName=true;Welcome.restart();
  await load();
 }catch(err){error.textContent=err.message}
 finally{button.disabled=false}
}
