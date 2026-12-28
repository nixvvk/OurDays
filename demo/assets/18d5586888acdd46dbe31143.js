/* This day in earlier years: the cards on the album's first page, and the words the TV uses for them.
   Both pages load it. The server chooses the photos (hosting/on_this_day.py); the page applies the viewer's people filter. */
(function(root){
 'use strict';
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 // The device's own date: the server can be in another time zone.
 function today(now=new Date()){
  const two=n=>String(n).padStart(2,'0');
  return now.getFullYear()+'-'+two(now.getMonth()+1)+'-'+two(now.getDate());
 }
 function heading(near,uk){
  return near?(uk?'Приблизно цими днями':'Around this day'):(uk?'Цього дня':'On this day');
 }
 function ago(years,uk){
  if(!uk)return years===1?'1 year ago':years+' years ago';
  if(years===1)return 'Рік тому';
  const form=new Intl.PluralRules('uk-UA').select(years);
  return years+' '+(form==='one'?'рік':form==='few'?'роки':'років')+' тому';
 }
 // Events that still have a photo for this viewer, each with the photo to show: the event's cover when it is from this day.
 function cards(data,visible){
  return (data?.events||[]).map(event=>{
   const photos=visible(event);
   return {event,photo:photos.find(p=>p.id===event.cover)||photos.find(p=>p.media!=='video')||photos[0],count:photos.length};
  }).filter(card=>card.photo);
 }
 async function load(day=today()){
  const answer=await fetch('/api/on-this-day?date='+day,{cache:'no-store'});
  if(!answer.ok)throw Error('on-this-day '+answer.status);
  return answer.json();
 }
 let page=null,data=null,shown='',asked=0;
 function render(){
  if(!page)return;
  const uk=page.lang==='uk',list=cards(data,page.visible),section=document.getElementById('on-this-day');
  const day=p=>new Date(String(p.date).slice(0,10)+'T12:00:00').toLocaleDateString(uk?'uk-UA':'en-GB',{day:'numeric',month:'long',year:'numeric'});
  const html=list.map(({event,photo},i)=>`<button type="button" data-memory="${i}">${page.image(photo,'')}${root.AlbumVideo?.badge(photo,true)||''}<b>${esc(ago(event.yearsAgo,uk))}</b><strong>${esc(page.title(event))}</strong>${page.title(event).includes(day(photo).replace(/\s*р\.$/,''))?'':`<small>${esc(day(photo))}</small>`}</button>`).join('');
  section.hidden=!list.length;
  document.getElementById('on-this-day-label').textContent=heading(data?.near,uk);
  if(html===shown)return;
  shown=html;
  const row=document.getElementById('on-this-day-cards');
  row.innerHTML=html;
  row.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>page.open(list[i].event,list[i].photo.id));
  page.observe();
 }
 async function refresh(){
  const request=++asked;
  let next=null;
  try{next=await load()}catch{}
  if(request!==asked)return;
  data=next;render();
 }
 function start(options){
  page=options;refresh();
  root.addEventListener('focus',refresh);
  // The page can stay open past midnight.
  setInterval(()=>{if(data&&!document.hidden&&data.date!==today())refresh()},60000);
 }
 const api={today,heading,ago,cards,load,render,start};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.OnThisDay=api;
})(typeof window==='undefined'?this:window);
