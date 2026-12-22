// The disk space line of "Is everything ready?".
const test=require('node:test'),assert=require('node:assert/strict');
const Space=require('./dist/admin-space.js');
const plain=text=>text.replace(/[\u00a0\u202f]/g,' ');
function say(lang,point){globalThis.Locale={lang};try{return Space.words(Space.facts(point))}finally{delete globalThis.Locale}}

test('names what is free and what each kind takes',()=>{
 const point={id:'space',free:412.34e9,photos:58.2e9,videos:12e9,music:22e6};
 assert.equal(plain(say('en',point).done),'412.3 GB free. In the album: photos 58.2 GB, videos 12.0 GB, music 22 MB.');
 assert.equal(plain(say('uk',point).done),'Вільно 412,3 ГБ. В альбомі: фото 58,2 ГБ, відео 12,0 ГБ, музика 22 МБ.');
});
test('leaves out a kind that the album does not have, and all kinds before they are added up',()=>{
 assert.equal(say('en',{free:5e11,photos:1e9,videos:0,music:0}).done,'500.0 GB free. In the album: photos 1.0 GB.');
 assert.equal(say('en',{free:5e11}).done,'500.0 GB free.');
});
test('says what to do when the disk is almost full',()=>{
 assert.match(say('en',{free:8.1e9}).needs,/^The disk is almost full: only 8\.1 GB free\. Make room before you add photos or videos\.$/);
 assert.match(say('uk',{free:8.1e9}).needs,/^Диск майже повний: вільно лише 8,1 ГБ\. Звільніть місце/);
});
test('keeps the old sentences when the service sends no sizes or something odd',()=>{
 for(const point of [{},{free:'many'},{free:-1},{free:null}])assert.deepEqual(say('en',point),{});
});
