/* Puts the album's own name, caption and design template into the page. The values come from /api/settings.js (the
   album service); the site build writes the same values into the pages, so nothing here changes unless they were edited
   on the admin page since the last build. Without the service the built-in values stay. */
(function(root){
 'use strict';
 const DESIGNS=['light','dark','christmas'];
 const DESIGN_SET=new Set(DESIGNS);
 function resolveDesign(site){
  if(!site||typeof site!=='object')return 'light';
  if(typeof site.design==='string'&&site.design)return DESIGN_SET.has(site.design)?site.design:'light';
  return site.festive?'christmas':'light';
 }
 function applyDesign(doc,design){
  const valid=DESIGN_SET.has(design)?design:'light';
  const html=doc&&doc.documentElement;
  if(!html)return valid;
  html.dataset.design=valid;
  if(valid==='christmas')html.dataset.festive='christmas';else delete html.dataset.festive;
  const meta=doc.querySelector&&doc.querySelector('meta[name="theme-color"]');
  if(meta&&meta.setAttribute)meta.setAttribute('content',valid==='dark'?'#101614':'#213b32');
  return valid;
 }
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
  applyDesign(doc,resolveDesign(settings.site));
  for(const e of doc.querySelectorAll('[data-site]'))e.textContent=e.dataset.site==='name'?t.lower:e.dataset.site==='icon'?t.icon:e.dataset.site==='uploadNote'?t.uploadNote:t.caption;
  for(const e of doc.querySelectorAll('[data-site-label]'))e.setAttribute('aria-label',fill(e.dataset.siteLabel,t));
  const title=doc.querySelector('title[data-site-title]');if(title)doc.title=fill(title.dataset.siteTitle,t);
 }
 function syncVisibility(doc){
  const html=doc&&doc.documentElement;
  if(!html)return;
  if(doc.hidden)html.dataset.pageHidden='true';
  else delete html.dataset.pageHidden;
 }
 const api={DESIGNS,resolveDesign,applyDesign,syncVisibility,texts,fill,apply};
 if(typeof module==='object'&&module.exports)module.exports=api;else{
  root.SiteSettings=api;
  if(root.AlbumSettings&&root.AlbumSettings.site)applyDesign(document,resolveDesign(root.AlbumSettings.site));
  syncVisibility(document);
  document.addEventListener('visibilitychange',()=>syncVisibility(document));
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>apply(document,root.AlbumSettings));
  else apply(document,root.AlbumSettings);
 }
})(typeof window==='undefined'?this:window);
