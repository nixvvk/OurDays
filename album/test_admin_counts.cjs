const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('fs'),vm=require('vm');
const source=fs.readFileSync('dist/admin-counts.js','utf8');
const locale=fs.readFileSync('dist/locale.js','utf8');
function counts(lang){
 const page=lang==='uk'?'/admin-uk.html':'/admin.html';
 const ctx={document:{documentElement:{lang},querySelector:()=>null},location:{pathname:page,search:'',hash:''}};
 ctx.window=ctx;
 vm.runInNewContext(locale,ctx);
 vm.runInNewContext(source,ctx);
 return ctx.AdminCounts;
}
const year=(photos,videoFacets)=>({photos,...(videoFacets?{videoFacets}:{})});

test('the album total names photos and videos apart, in both languages',()=>{
 const library={totalPhotos:12345,years:[year(12000,{Seaside:{'lia,mum':2,'':1},'No location':{':pet':1}}),year(300),year(45,{Hillview:{lia:1}})]};
 assert.equal(counts('en').videos(library),5);
 assert.equal(counts('en').total(library),'12,340 photos, 5 videos');
 assert.match(counts('uk').total(library),/^12\s340 фото, 5 відео$/);
});
test('without a video the total stays as it was, also from a service that names no videos',()=>{
 for(const library of [{totalPhotos:1,years:[year(1)]},{totalPhotos:1}])assert.equal(counts('en').total(library),'1 photo');
 assert.equal(counts('en').total({totalPhotos:0,years:[]}),'0 photos');
 assert.equal(counts('en').videos(null),0);
});
test('an album of videos only does not say "0 photos"',()=>{
 assert.equal(counts('en').total({totalPhotos:1,years:[year(1,{Seaside:{'':1}})]}),'1 video');
});
