import assert from "node:assert/strict";
import { readTakeout } from "./reader.mjs";
const meta = {photoTakenTime:{timestamp:"120"},people:[{name:"Sky"},{name:" Sky "},null],
  geoData:{latitude:0,longitude:0},geoDataExif:{latitude:0,longitude:1}};
for (const [media,json] of [
  ["a.jpg","a.jpg.json"], ["a.png","a.png.supplemental-metadata.json"],
  ["b(1).jpg","b.jpg(1).json"], ["b(2).jpg","b.jpg.supplemental-metadata(2).json"],
  ["c-edited.jpg","c.jpg.json"], ["ab".repeat(26)+".jpg","ab".repeat(23)+".json"],
  ["test-🏝️-photo-20260124121312.png",("test-🏝️-photo-20260124121312.png.supplemental-metadata").slice(0,46)+".json"]
]){
  const item = readTakeout(["Trip/"+media,{path:"Trip/"+json,text:JSON.stringify(meta)}])[0];
  assert.equal(item.status,"matched",media);
  assert.deepEqual(item.people,["Sky"]);
  assert.deepEqual(item.location,{latitude:0,longitude:1});
  assert.equal(item.album,"Trip");
  assert.equal(item.capturedAt,"1970-01-01T00:02:00.000Z");
}
const list = ["A/a.jpg","B/a.jpg","A/a.jpg.json","other.png","other.png.json","ignored.txt"];
const results = readTakeout(list,new Map([["A/a.jpg.json","{}"],["other.png.json","x"]]));
assert.deepEqual(results.map(f=>f.status),["matched","missing","invalid"]);
assert.equal(results[0].capturedAt,null);
const head = "x".repeat(46);
const collision = readTakeout([head+"1.jpg",head+"2.jpg",{path:head+".json",text:"{}"}]);
assert.ok(collision.every(f=>f.status==="ambiguous"));
const edited = readTakeout(["x-edited.jpg",{path:"x.jpg.json",text:"{}"},
  {path:"x-edited.jpg.json",text:JSON.stringify(meta)}]);
assert.deepEqual(edited[0].people,["Sky"]);
console.log("Takeout sidecar tests passed");
