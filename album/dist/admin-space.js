/* The line about disk space in "Is everything ready?": what is free, and what photos, videos and music take. */
(function(root){
 'use strict';
 const uk=()=>root.Locale?.lang==='uk';
 const KINDS=['photos','videos','music'];
 const whole=n=>Number.isFinite(n)&&n>=0;
 function size(bytes){
  const digits=n=>({minimumFractionDigits:n,maximumFractionDigits:n}),locale=uk()?'uk-UA':'en-GB';
  return bytes>=1e9?(bytes/1e9).toLocaleString(locale,digits(1))+(uk()?' ГБ':' GB'):Math.max(1,Math.round(bytes/1e6)).toLocaleString(locale)+(uk()?' МБ':' MB');
 }
 // Only what the page knows how to show. An older service sends no sizes.
 function facts(raw){
  const found={};
  for(const key of ['free',...KINDS])if(whole(raw[key]))found[key]=raw[key];
  return found;
 }
 function words(point){
  if(!whole(point.free))return {};
  const names=uk()?{photos:'фото',videos:'відео',music:'музика'}:{photos:'photos',videos:'videos',music:'music'};
  const parts=KINDS.filter(k=>point[k]>0).map(k=>names[k]+' '+size(point[k])).join(', ');
  const taken=parts?(uk()?` В альбомі: ${parts}.`:` In the album: ${parts}.`):'';
  return {
   done:(uk()?`Вільно ${size(point.free)}.`:`${size(point.free)} free.`)+taken,
   needs:(uk()?`Диск майже повний: вільно лише ${size(point.free)}. Звільніть місце, перш ніж додавати фото чи відео.`
    :`The disk is almost full: only ${size(point.free)} free. Make room before you add photos or videos.`)+taken};
 }
 const api={facts,words};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.AdminSpace=api;
})(typeof window==='undefined'?globalThis:window);
