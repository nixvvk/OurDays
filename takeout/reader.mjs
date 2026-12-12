// Input: [{path:"Trip/A.jpg"}, {path:"Trip/A.jpg.json", text:"{...}"}]
// Browser File objects are also accepted, with JSON text in a Map keyed by path.
const picture = /\.(?:heic|heif|jpg|jpeg|png|webp|gif|tiff?|dng|avif)$/i;
const normalize = path => path.replaceAll("\\", "/").normalize("NFC");
const cut = name => name.slice(0, 46).replace(/[\uD800-\uDBFF]$/, "");
function variants(name) {
  const match = name.match(/^(.*?)(\(\d+\))?(\.[^.]+)$/);
  if (!match) return [];
  const [,stem,n = "",ext] = match;
  const roots = [stem, stem.replace(/-edited$/i,"")];
  const options = new Map();
  function candidate(s, priority) {
    options.set(s, Math.min(options.get(s) ?? Infinity, priority));
  }
  for (const root of new Set(roots)) {
    const rank = root === stem ? 0 : 10;
    for (const [prefix,number] of [[root+n+ext,""],[root+ext,n]]) {
      for (const postfix of [".supplemental-metadata",""]) {
        const alt = prefix + postfix;
        candidate(alt + number + ".json",rank);
        candidate(cut(alt) + number + ".json",rank+1);
        candidate(cut(alt + number) + ".json",rank+2);
        if (number) candidate(prefix+number+postfix+".json",rank+1);
      }
    }
  }
  return options;
}

function readTime(meta) {
  const seconds = meta?.photoTakenTime?.timestamp;
  if (!/^-?\d+$/.test(String(seconds))) return null;
  const date = new Date(Number(seconds)*1000);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function location(meta) {
  for (const geo of [meta?.geoData,meta?.geoDataExif]) {
    const lat = geo?.latitude, lon = geo?.longitude;
    if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat)<=90 &&
        Math.abs(lon)<=180 && (lat!==0 || lon!==0)) return {latitude:lat, longitude:lon};
  }
  return null;
}

export function readTakeout(files, texts = new Map()) {
  const folders = new Map(), photos = [];
  for (const file of files) {
    const raw = typeof file === "string" ? file : file.webkitRelativePath || file.path || file.name;
    const path = normalize(raw);
    const split = path.lastIndexOf("/");
    const folder = path.slice(0,Math.max(0,split)), name = path.slice(split+1);
    if (picture.test(name)) photos.push({path,folder,name});
    if (!/\.json$/i.test(name)) continue;
    const text = (texts instanceof Map ? texts.get(raw) : texts[raw]) ?? file.text;
    let meta = null;
    if (typeof text === "string") {
      try { meta = JSON.parse(text); } catch { /* Report malformed sidecars per picture. */ }
    }
    const group = folders.get(folder) ?? {byName:new Map(),byTitle:new Map()};
    folders.set(folder,group);
    const entry = {path,meta};
    for (const [map,key] of [[group.byName,name],[group.byTitle,meta?.title]]) {
      if (typeof key !== "string" || !key || (map===group.byTitle && !picture.test(key))) continue;
      const normalized = normalize(key);
      if (!map.has(normalized)) map.set(normalized,[]);
      map.get(normalized).push(entry);
    }
  }
  const owners = new Map();
  for (const {folder,name} of photos) {
    for (const [key,priority] of variants(name)) {
      if (priority >= 10) continue;
      const path = folder+"/"+key;
      owners.set(path,(owners.get(path)??0)+1);
    }
  }
  return photos.map(({path,folder,name})=>{
    const candidates = new Map(), group = folders.get(folder);
    const add = (found,rank)=>{
      for (const record of found ?? []) {
        const exact = record.meta?.title === name;
        candidates.set(record,Math.min(candidates.get(record)??Infinity,rank-(exact?1:0)));
      }
    };
    for (const [key,rank] of variants(name)) add(group?.byName.get(key),rank);
    add(group?.byTitle.get(name),5);
    const best = Math.min(...candidates.values());
    const matches = [...candidates].filter(([,rank])=>rank===best).map(([m])=>m);
    const clash = matches.length===1 && (owners.get(folder+"/"+matches[0].path.split("/").pop())??0)>1 && matches[0].meta?.title!==name;
    const sidecar = matches.length===1 && !clash ? matches[0] : null;
    const meta = sidecar?.meta;
    const status = matches.length>1 || clash ? "ambiguous" : !sidecar ? "missing" :
        !meta || typeof meta!=="object" || Array.isArray(meta) ? "invalid" : "matched";
    const people = Array.isArray(meta?.people) ? [...new Set(meta.people.map(p=>p?.name)
      .filter(n=>typeof n==="string" && n.trim()).map(n=>n.trim()))] : [];
    return {path, album:folder.split("/").pop(), folder, sidecar:sidecar?.path??null,
      status, capturedAt:readTime(meta), location:location(meta), people};
  });
}
