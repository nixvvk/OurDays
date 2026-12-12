/* Puts the album's own name, caption, decoration into the page. The values come from /api/settings.js (the album
   service); the site build writes the same values into the pages, so nothing here changes unless they were edited
   on the admin page since the last build. Without the service the built-in values stay. */
(function(root){
 'use strict';
 function texts(settings,lang){
  const site=settings.site,pick=o=>String(o[lang]||o[site.sourceLanguage]||'');
  const name=pick(site.title),caption=pick(site.caption);
  const note=String((site.uploadNote||{})[lang]||(site.uploadNote||{})[site.sourceLanguage]||'');
  return {name,caption,uploadNote:note,Caption:caption.charAt(0).toLocaleUpperCase(lang)+caption.slice(1),lower:name.toLocaleLowerCase(lang),icon:name.charAt(0).toLocaleLowerCase(lang)+'.'};
 }
 const fill=(template,t)=>template.replace(/\{(name|caption|Caption)\}/g,(_,key)=>t[key]);
 function apply(doc,settings){
  if(!settings||!settings.site)return;
  const html=doc.documentElement,t=texts(settings,html.lang||settings.site.sourceLanguage);
  for(const e of doc.querySelectorAll('[data-site]'))e.textContent=e.dataset.site==='name'?t.lower:e.dataset.site==='icon'?t.icon:e.dataset.site==='uploadNote'?t.uploadNote:t.caption;
  for(const e of doc.querySelectorAll('[data-site-label]'))e.setAttribute('aria-label',fill(e.dataset.siteLabel,t));
  const title=doc.querySelector('title[data-site-title]');if(title)doc.title=fill(title.dataset.siteTitle,t);
  if(settings.site.festive)html.dataset.festive='christmas';else delete html.dataset.festive;
 }
 const api={texts,fill,apply};
 if(typeof module==='object'&&module.exports)module.exports=api;else{root.SiteSettings=api;apply(document,root.AlbumSettings)}
})(typeof window==='undefined'?this:window);
