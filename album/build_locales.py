"""Write the Ukrainian copies of the English pages in dist/ (translations: locales/uk.tsv) and the dictionary
pages use for stored album text. Also writes the family members from config/family.json into dist/family-filter.js and dist/locale.js."""
import json,re
from pathlib import Path
import album_config
ROOT=Path(__file__).parent

def js(text):
 """A JavaScript string literal in the single-quoted style the page sources use."""
 return "'"+str(text).replace('\\','\\\\').replace("'","\\'")+"'"

def family_sources(cfg,filter_js,locale_js):
 """Write the family from the settings file into the two page scripts that name its members:
 the people filter (ids, source-language names, photo-library aliases) and the translated names (English, Ukrainian)."""
 source=cfg.source_language;pick=album_config.primary_name
 members=',\n'.join(f"  {{id:{js(m['id'])},label:{js(pick(m['name'],source))},aliases:[{','.join(js(a) for a in m['aliases'])}]}}" for m in cfg.members)
 filter_js,n=re.subn(r" const members=\[\n.*?\n \];",lambda _:" const members=[\n"+members+"\n ];",filter_js,count=1,flags=re.S)
 if n!=1:raise ValueError('dist/family-filter.js: the members list was not found')
 names=','.join(f"{m['id']}:[{js(pick(m['name'],source,'en'))},{js(pick(m['name'],source,'uk'))}]" for m in cfg.members)
 locale_js,n=re.subn(r" const names=\{.*?\};",lambda _:" const names={"+names+"};",locale_js,count=1)
 if n!=1:raise ValueError('dist/locale.js: the member names were not found')
 return filter_js,locale_js

def family(config=None):
 cfg=album_config.load(config);paths=ROOT/'dist/family-filter.js',ROOT/'dist/locale.js'
 for path,text in zip(paths,family_sources(cfg,*(p.read_text(encoding='utf-8') for p in paths))):
  if path.read_text(encoding='utf-8')!=text:path.write_text(text,encoding='utf-8')

FAMILY_TERMS=ROOT/'config/album.tsv'
def album_terms():
 """English album text -> Ukrainian, from locales/album.tsv: place and country names, months, and the words the service
 writes into titles. A month has a third column: its form after a day number ("3 квітня"). Returns (pairs, months)."""
 pairs={};months={}
 def read(path,own):
  seen=set()
  for n,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1):
   if not line.strip():continue
   cells=line.split('\t')
   if len(cells) not in (2,3) or not all(cells) or cells[0] in seen or (not own and (cells[0] in pairs or cells[0] in months)):raise SystemExit(f"{'config' if own else 'locales'}/album.tsv line {n}: expected English<TAB>Ukrainian, each English text once")
   seen.add(cells[0])
   if len(cells)==3:months[cells[0]]=cells[1:]
   else:pairs[cells[0]]=cells[1]
 read(ROOT/'locales/album.tsv',False)
 # A family's own places and titles: config/album.tsv, kept out of git like the family settings. Its lines add to or replace the shared ones.
 if FAMILY_TERMS.is_file():read(FAMILY_TERMS,True)
 return pairs,months

def album_translator(pairs,months):
 """The rule dist/locale.js uses on Ukrainian pages for stored English text: a text the list knows as a whole is taken
 as a whole; otherwise listed terms are replaced, longest first, only as whole words ("event" never changes "Steventon")."""
 edge=lambda k:(r'(?<![^\W_])' if re.match(r'[^\W_]',k[0]) else '')+re.escape(k)+(r'(?![^\W_])' if re.match(r'[^\W_]',k[-1]) else '')
 terms=re.compile('|'.join(edge(k) for k in sorted(pairs,key=len,reverse=True))) if pairs else None
 month=re.compile(r'(\d )?(?<![^\W_])('+'|'.join(map(re.escape,months))+r')(?![^\W_])') if months else None
 def translate(text):
  text=text or ''
  if text in pairs:return pairs[text]
  if month:text=month.sub(lambda m:(m[1] or '')+months[m[2]][1 if m[1] else 0],text)
  return terms.sub(lambda m:pairs[m[0]],text) if terms else text
 return translate

def ukrainian(name='uk.tsv'):
 """English interface text -> Ukrainian, from locales/uk.tsv (album and upload pages) or locales/uk-admin.tsv (admin page)."""
 pairs={}
 for n,line in enumerate((ROOT/'locales'/name).read_text(encoding='utf-8').splitlines(),1):
  if not line.strip():continue
  try:en,uk=line.split('\t')
  except ValueError:raise ValueError(f'locales/{name} line {n}: expected English<TAB>Ukrainian')
  if en in pairs:raise ValueError(f'locales/{name} line {n}: {en!r} is listed twice')
  pairs[en]=uk
 return pairs

def js_text(t):
 """Where a script holds text: (start,end) of every string and of the text parts of template strings."""
 out=[];n=len(t)
 def template(i):
  s=i
  while i<n:
   c=t[i]
   if c=='\\':i+=2;continue
   if c=='`':out.append((s,i));return i+1
   if c=='$' and t[i+1:i+2]=='{':out.append((s,i));i=code(i+2,True);s=i;continue
   i+=1
  return i
 def code(i,inner=False):
  depth=0;prev=''
  while i<n:
   c=t[i]
   if c in '\'"':
    s=i=i+1
    while t[i]!=c:i+=2 if t[i]=='\\' else 1
    out.append((s,i));i+=1;prev='s';continue
   if c=='`':i=template(i+1);prev='s';continue
   if c=='/' and t[i+1:i+2]=='*':i=t.index('*/',i)+2;continue
   if c=='/' and t[i+1:i+2]=='/':
    j=t.find('\n',i);i=n if j<0 else j;continue
   if c=='/' and (prev=='' or prev in '(,=:[!&|?{};'):  # a regular expression, not a division
    i+=1;group=False
    while i<n and (t[i]!='/' or group):
     if t[i]=='\\':i+=1
     elif t[i]=='[':group=True
     elif t[i]==']':group=False
     i+=1
    i+=1;prev='r';continue
   if inner:
    if c=='{':depth+=1
    elif c=='}':
     if depth==0:return i+1
     depth-=1
   if not c.isspace():prev=c
   i+=1
  return i
 code(0);return sorted(out)

def html_text(t):
 """Where a page holds text people read: between tags, and in the attributes that are shown or spoken."""
 out=[(m.start(1),m.end(1)) for m in re.finditer(r'>([^<>]+)<',t)]
 out+=[(m.start(2),m.end(2)) for m in re.finditer(r'\b(aria-label|placeholder|title|alt|data-site-label|data-site-title)="([^"]*)"',t)]
 return sorted(out)

def translate(text,pairs,regions,used=None):
 """Put Ukrainian in place of English inside the given text regions. Words that are part of code are left alone:
 inside a class name, an id, an address or a data attribute, or a whole string that is one lowercase word (a key)."""
 pattern=re.compile('|'.join(re.escape(k) for k in sorted(pairs,key=len,reverse=True)));out=[];last=0
 for s,e in regions:
  if s<last:continue
  chunk=text[s:e]
  def swap(m):
   w=m[0];before=chunk[m.start()-1] if m.start() else text[s-1:s];after=chunk[m.end()] if m.end()<len(chunk) else text[e:e+1]
   if w[0].isalnum() and (before.isalnum() or (before and before in '-_#.=/[]:')):return w
   if w[-1].isalnum() and (after.isalnum() or (after and after in '-_=[')):return w
   if re.fullmatch(r'[a-z]+',w) and m.start()==0 and m.end()==len(chunk) and before in ('"',"'"):return w
   if used is not None:used.add(w)
   return pairs[w]
  out+=[text[last:s],pattern.sub(swap,chunk)];last=e
 out.append(text[last:]);return ''.join(out)

# English page, its Ukrainian copy, its script, and the list its text is translated with.
PAGES=[('index.html','uk.html','app','uk.tsv'),('upload.html','upload-uk.html','upload','uk.tsv'),('admin.html','admin-uk.html','admin','uk-admin.tsv')]
LINKS=[('href="/upload.html"','href="/upload-uk.html"'),('href="/admin.html"','href="/admin-uk.html"'),('href="/"','href="/uk.html"'),('>Language<','>Мова<'),('aria-label="Language"','aria-label="Мова"')]
# Scripts loaded by admin.html that carry no Ukrainian copy of their own.
ADMIN_SHARED=frozenset({'site-settings.js','locale-data.js','locale.js','highlight-film.js','highlight-player.js','album-video.js','admin-space.js','admin-counts.js'})
def admin_scripts(dist=None):
 """Read the single list of admin page scripts from dist/admin.html, in load order.
 Returns (all_scripts, translated_stems) excluding /api/* endpoints."""
 html=((dist or ROOT/'dist')/'admin.html').read_text(encoding='utf-8')
 names=[m[1] for m in re.finditer(r'<script[^>]+src="/([^"]+\.js)"',html) if not m[1].startswith('api/')]
 translated=tuple(n[:-3] for n in names if n not in ADMIN_SHARED)
 return tuple(names),translated
def build(report=False):
 """The English pages and scripts in dist/ are the sources. This writes their Ukrainian copies and the data dictionary."""
 family()
 # AlbumMessages: the service's English messages and their Ukrainian wording ({} marks a value). AlbumEnglish: album text terms.
 dump=lambda value:json.dumps(value,ensure_ascii=False,separators=(',',':'))
 (ROOT/'dist/locale-data.js').write_text('window.AlbumMessages='+dump(ukrainian('messages.tsv'))+';\nwindow.AlbumEnglish='+dump(dict(zip(('terms','months'),album_terms())))+';\n',encoding='utf-8')
 lists={};used={}
 _,admin_parts=admin_scripts()
 for source,dest,script,name in PAGES:
  pairs=lists.setdefault(name,ukrainian(name));seen=used.setdefault(name,set())
  text=(ROOT/f'dist/{script}.js').read_text(encoding='utf-8');text=translate(text,pairs,js_text(text),seen)
  (ROOT/f'dist/{script}.uk.js').write_text(text.replace('href="/?year=','href="/uk.html?year='),encoding='utf-8')
  html=(ROOT/'dist'/source).read_text(encoding='utf-8');html=translate(html,pairs,html_text(html),seen)
  PARTS={
   'app':('event-shoot',),
   'upload':('upload-shoot',),
   'admin':tuple(p for p in admin_parts if p!='admin'),
  }
  for part in PARTS.get(script,()):
   text=(ROOT/f'dist/{part}.js').read_text(encoding='utf-8')
   (ROOT/f'dist/{part}.uk.js').write_text(translate(text,pairs,js_text(text),seen).replace('href="/?year=','href="/uk.html?year='),encoding='utf-8')
   html=html.replace(f'src="/{part}.js"',f'src="/{part}.uk.js"')
  for a,b in [('<html lang="en">','<html lang="uk">'),(f'src="/{script}.js"',f'src="/{script}.uk.js"'),*LINKS]:html=html.replace(a,b)
  (ROOT/'dist'/dest).write_text(html,encoding='utf-8')
 unused=sorted(f'{name}: {en}' for name,pairs in lists.items() for en in set(pairs)-used[name])
 if report and unused:print('translations no page uses:',unused)
 return unused
if __name__=='__main__':build(report=True)
