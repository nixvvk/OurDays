// A new album: the one-time code from the terminal or the container log makes the first administrator.
// Loaded before admin.js, whose $, api, byName, load and warnUnprotected it uses once the page runs.
function showSetup(){
 const form=$('#admin-setup');
 $('#sign-in-hint').hidden=true;
 warnUnprotected();
 form.onsubmit=createFirstAdministrator;
 form.hidden=false;
 $('#admin-status').textContent='This album has no administrator yet. Enter the setup code shown where the album was started: in the terminal or in the container log.';
 form.elements.code.focus();
}
async function createFirstAdministrator(ev){
 ev.preventDefault();
 const form=ev.target,field=form.elements,error=$('#setup-error'),button=form.querySelector('button');
 error.textContent='';
 if(field.password.value!==field.again.value){error.textContent='The passwords differ. Type the same password twice.';return}
 button.disabled=true;
 try{
  await api('/api/admin/setup',{code:field.code.value,name:field.name.value,password:field.password.value});
  form.reset();form.hidden=true;byName=true;Welcome.restart();
  await load();
 }catch(err){error.textContent=err.message}
 finally{button.disabled=false}
}
