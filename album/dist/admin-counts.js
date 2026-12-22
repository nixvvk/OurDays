/* The totals of the album in "Album overview": photos and videos apart, as the album itself names them. */
(function(root){
 'use strict';
 const say=(n,type)=>root.Locale.count(n,type).replace(String(n),n.toLocaleString(root.Locale.locale));
 // Without a video the words are those for photos alone.
 const words=(photos,videos)=>[photos||!videos?say(photos,'photo'):'',videos?say(videos,'video'):''].filter(Boolean).join(', ');
 // A year counts its videos among its photos, and names them again in `videoFacets`: place, then people. An album without videos has none.
 const videos=library=>(library?.years||[]).flatMap(year=>Object.values(year.videoFacets||{})).flatMap(people=>Object.values(people)).reduce((sum,n)=>sum+n,0);
 const total=library=>words(library.totalPhotos-videos(library),videos(library));
 const api={words,videos,total};
 if(typeof module==='object'&&module.exports)module.exports=api;else root.AdminCounts=api;
})(typeof window==='undefined'?globalThis:window);
