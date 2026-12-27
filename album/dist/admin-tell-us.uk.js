/* Overview: "How did it go?" once after the first finished import, and a report to copy when an import failed. This page
   contacts nobody but the album. The links open a new tab after a click, without the address of the album. What the report
   says comes from hosting/tell_us.py, and every line is on the page before it can be copied. docs/guides/talk-to-us.md.
   Loaded by its own line in the overview, so before the deferred admin.js, whose $, api, esc, toast, navigation and activeTool it uses once the page runs. */
const TellUs=(()=>{
 'use strict';
 const url='/api/admin/tell-us',talk='https://github.com/nixvvk/OurDays/discussions';
 const link=(text,look,mark='')=>`<a class="${look}" href="${talk}" target="_blank" rel="noopener noreferrer"${mark}>${text}</a>`;
 let importing=false,run=0,answer=null;
 function hide(box){if(box){box.hidden=true;box.replaceChildren()}}
 function drawAsk(){
  const box=$('#tell-us');
  if(!box)return;
  if(!answer?.ask||importing)return hide(box);
  box.innerHTML=`<p class="training-summary-lead">${'Як усе пройшло? Розкажіть тим, хто робить «Наші дні».'}</p>
   <p class="muted">${'Кнопка відкриває публічну сторінку GitHub у новій вкладці. Альбом нічого не надсилає. Будь ласка, не пишіть там імен і не додавайте фото.'}</p>
   <div class="training-summary-actions">${link('Розповісти','primary',' data-tell-open')}<button type="button" class="text-button" data-tell-no>${'Не зараз'}</button></div>`;
  box.hidden=false;
  box.onclick=ev=>{const no=ev.target.closest('[data-tell-no]');if(no||ev.target.closest('[data-tell-open]'))end(no)};
 }
 /* Both ways end the question for good. The link opens by itself: a failure here must not stop it. */
 async function end(button){
  if(button)button.disabled=true;
  try{await api(url,{});if(answer)answer.ask=false;drawAsk()}
  catch(err){if(button){button.disabled=false;toast(err.message)}}
 }
 function drawReport(){
  const box=$('#tell-us-report'),lines=Array.isArray(answer?.report)?answer.report:[];
  if(!box)return;
  if(!lines.length)return hide(box);
  const text=lines.join('\n');
  if(!box.hidden&&box.dataset.lines===text)return;       // it may be open
  box.dataset.lines=text;
  box.innerHTML=`<details><summary>${'Скопіювати звіт'}</summary>
   <p class="muted">${'Ці рядки — увесь звіт. У них немає імен, кількості фото, адрес чи назв файлів.'}</p>
   <pre id="tell-us-lines" tabindex="0">${esc(text)}</pre>
   <div class="training-summary-actions"><button type="button" class="text-button" data-tell-copy>${'Скопіювати ці рядки'}</button>${link('Відкрити обговорення','text-button')}</div></details>`;
  box.hidden=false;
  box.onclick=ev=>{if(ev.target.closest('[data-tell-copy]'))copy(text)};
 }
 /* Most albums are opened over plain HTTP, where the browser has no clipboard for a page. Then the marked text is copied. */
 async function copy(text,node=$('#tell-us-lines'),ok='Скопійовано',fallback='Рядки виділено. Скопіюйте їх за допомогою клавіатури.'){
  let copied=false;
  try{if(typeof window!=='undefined'&&window.isSecureContext&&typeof navigator!=='undefined'&&navigator.clipboard){await navigator.clipboard.writeText(text);copied=true}}catch{}
  if(!copied&&node&&typeof document!=='undefined'&&document.createRange&&typeof getSelection==='function'){
   const range=document.createRange(),marked=getSelection();
   range.selectNodeContents(node);marked.removeAllRanges();marked.addRange(range);
   try{copied=document.execCommand('copy')}catch{}
  }
  toast(copied?ok:fallback);
  return copied;
 }
 async function load(version){
  const mine=++run;
  let next=null;
  try{next=await api(url,undefined,tabSignal())}catch{/* An older album or no connection: nothing to ask. */}
  if(version!==navigation||mine!==run)return;
  answer=next;drawAsk();drawReport();
 }
 /* From the watch over imports: nothing is asked while one runs, and the end of one is the moment to look again. */
 function progress(active){
  const ended=importing&&!active;
  importing=active;
  if(active)hide($('#tell-us'));
  else if(ended&&activeTool==='overview')load(navigation);
 }
 return {load,progress,copy,clear(){run++;answer=null;importing=false;hide($('#tell-us'));hide($('#tell-us-report'))}};
})();
