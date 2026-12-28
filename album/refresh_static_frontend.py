"""Refresh only app assets in an already built deploy tree; keep immutable photo files."""
import json,re,shutil
from html import escape,unescape
from pathlib import Path
import hashlib
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'deploy'
def hashed_copy(source,directory):
 """Copy a file under a name made from its content, so browsers never show an old copy."""
 content=source.read_bytes();name=hashlib.sha256(content).hexdigest()[:24]+source.suffix;target=directory/name
 if not target.exists():target.write_bytes(content)
 return '/'+target.relative_to(OUT).as_posix()

def agent_upload_for(family,text):
 """The upload helper agents download from the site: a standalone file, so the family's server is written into it."""
 line="SERVER,HOSTS='http://album.local',{'album.local'}\nUPLOAD_TEXT=None\n"
 if text.count(line)!=1:raise ValueError('hosting/agent_upload.py: the server line was not found')
 messages=json.loads((Path(__file__).resolve().parent/'locales/upload-helper.json').read_text(encoding='utf-8'))
 return text.replace(line,f'SERVER,HOSTS={family.server_url!r},{{'+','.join(map(repr,family.server_hosts))+'}\n'+f'UPLOAD_TEXT={messages!r}\n')

def guide_for(family,text):
 """The guides assistants and family members read on the site are written once for any family; the build writes in
 this album's address and its members. A mark left unfilled stops the build."""
 scheme=family.server_url.split('//')[0];name=family.server_host;names=family.member_names();ids=family.member_ids()
 host,_,port=name.partition(':')
 port=port or family.server_url.split('//')[1].partition(':')[2]
 suffix=':'+port if port else ''
 name=host+suffix
 others=[h for h in family.server_hosts if h!=host]
 members='\n'.join(f"{m['id']} = "+' / '.join(dict.fromkeys([names[m['id']],*m['aliases']]))+'.' for m in family.members)
 if not ids and '{{first_id}}' in text:
  return ('First import\n\nUse the Mac or Windows importer to build the family, or add names in Admin > Family. '
          'Check the current names and IDs at '+family.server_url+'/api/import/info before preparing files.\n')
 values={'album':scheme+'//'+name,'album_https':family.server_url if scheme=='https:' else 'https://'+name,'members':members,'member_ids':', '.join(ids),
  'first_id':ids[0] if ids else '','second_id':ids[min(1,len(ids)-1)] if ids else '','member_names':', '.join(names[i] for i in ids),
  'other_addresses':''.join(f'Other address of the same album: {scheme}//{h}{suffix}/\n' for h in others)}
 text=re.sub(r'\{\{(\w+)\}\}',lambda m:values[m[1]],text)
 return text

def site_texts(html,family,lang):
 """Write the album's own name and caption into a built page, the same way dist/site-settings.js does in the browser.
 The page sources carry neutral defaults, so the project code names no family."""
 pick=lambda o:o.get(lang,o[family.source_language]);name,caption=pick(family.title),pick(family.caption)
 t={'name':name,'caption':caption,'Caption':caption[:1].upper()+caption[1:]}
 fill=lambda template:escape(re.sub(r'\{(name|caption|Caption)\}',lambda m:t[m[1]],unescape(template)),quote=True)
 note=family.upload_note.get(lang,family.upload_note.get(family.source_language,''))
 value={'name':name.lower(),'icon':name[:1].lower()+'.','caption':caption,'uploadNote':note}
 html=re.sub(r'(<[^>]*\bdata-site="(name|icon|caption|uploadNote)"[^>]*>)[^<]*',lambda m:m[1]+escape(value[m[2]],quote=False),html)
 html=re.sub(r'(<title data-site-title="([^"]*)">)[^<]*',lambda m:m[1]+fill(m[2]),html)
 return re.sub(r'(data-site-label="([^"]*)" aria-label=")[^"]*',lambda m:m[1]+fill(m[2]),html)

def frontend(album_url):
 from build_locales import build as build_languages
 build_languages()
 assets={name:hashed_copy(ROOT/'dist'/name,OUT/'assets') for name in ('site-settings.js','style.css','seasonal.css','family-filter.js','album-core.js','locale-data.js','locale.js','app.js','app.uk.js','event-shoot.js','event-shoot.uk.js','upload.js','upload.uk.js','upload-shoot.js','upload-shoot.uk.js','admin.js','admin.uk.js','admin.css',
     'highlight-editor.js','highlight-editor.uk.js','admin-setup.js','admin-setup.uk.js','admin-import-people.js','admin-import-people.uk.js','admin-welcome.js','admin-welcome.uk.js','admin-overview.css','admin-overview.js','admin-overview.uk.js','admin-family.css','admin-family.js','admin-family.uk.js','admin-videos.css','admin-videos.js','admin-videos.uk.js','admin-video-people.js','admin-video-people.uk.js','admin-space.js','admin-counts.js','admin-held-names.js','admin-held-names.uk.js','admin-own-adds.js','admin-own-adds.uk.js','admin-tell-us.js','admin-tell-us.uk.js','admin-short-home.js','admin-short-home.uk.js','admin-held-dates.js','admin-held-dates.uk.js','admin-aside.js','admin-aside.uk.js','highlight-player.css','highlight-film.js','highlight-player.js','on-this-day.js','album-video.js','album-download.js','tv.css','tv-video.js','tv.js')}
 for sheet in sorted((ROOT/'dist').glob('theme-*.css')):
  if sheet.is_file() and not sheet.is_symlink():assets[sheet.name]=hashed_copy(sheet,OUT/'assets')
 # The service reads who is in the family from this file; a bad settings file stops the build before anything changes.
 import album_config
 family=album_config.load();festive=family.festive
 (OUT/'family-settings.json').write_text(json.dumps(family.service(),ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
 for source,name in [('index.html','index.html'),('uk.html','uk.html'),('upload.html','upload.html'),('upload-uk.html','upload-uk.html'),('tv.html','tv.html')]:
  html=(ROOT/'dist'/source).read_text(encoding='utf-8')
  if name in ('index.html','uk.html'):html=re.sub(r'<html lang="(en|uk)">',lambda m:f'<html lang="{m[1]}" data-read-only="true" data-album-url="{album_url}">',html)
  if festive:html=html.replace('<html ','<html data-festive="christmas" ',1)
  html=site_texts(html,family,re.search(r'<html[^>]*\blang="(\w+)"',html)[1])
  for original,url in assets.items():html=html.replace('/'+original,url)
  (OUT/name).write_text(html,encoding='utf-8')
 # Admin page, English and Ukrainian; its data comes from the password-protected /api/admin/ endpoints.
 for name,lang in (('admin.html','en'),('admin-uk.html','uk')):
  html=site_texts((ROOT/'dist'/name).read_text(encoding='utf-8'),family,lang)
  for original,url in assets.items():html=html.replace('/'+original,url)
  (OUT/name).write_text(html,encoding='utf-8')
 (OUT/'upload-guide.txt').write_text(guide_for(family,(ROOT/'dist/upload-guide.txt').read_text(encoding='utf-8')),encoding='utf-8')
 # The map of countries: the upload service names a photo's country from it, so it must travel with every site build.
 shutil.copy2(ROOT/'dist/world.json',OUT/'world.json')
 shutil.copy2(ROOT/'dist/known-limits.txt',OUT/'known-limits.txt')
 shutil.copy2(ROOT/'dist/favicon.ico',OUT/'favicon.ico')
 shutil.copy2(ROOT/'dist/favicon.svg',OUT/'favicon.svg')
 (OUT/'https-guide.txt').write_text(guide_for(family,(ROOT/'dist/https-guide.txt').read_text(encoding='utf-8')),encoding='utf-8')
 (OUT/'agent_upload.py').write_text(agent_upload_for(family,(ROOT/'hosting/agent_upload.py').read_text(encoding='utf-8')),encoding='utf-8')
 used=set(assets.values())
 for path in (OUT/'assets').iterdir():
  if path.suffix in ('.js','.css') and '/assets/'+path.name not in used:path.unlink()

if __name__=='__main__':
 html=(OUT/'index.html').read_text(encoding='utf-8');album_url=re.search(r'data-album-url="([^"]+)"',html)[1];frontend(album_url)
 report=ROOT/'data/static-build-report.json';data=json.loads(report.read_text(encoding='utf-8'));data.update(files=sum(p.is_file() for p in OUT.rglob('*')),bytes=sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file()));report.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
 print('Refreshed app, upload UI, assistant guide and server update package')
