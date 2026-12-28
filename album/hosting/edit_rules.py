"""Small rules about the things a family edits: names, birthdays, settings, designs and titles. No database, no
server, no other module of the album, so every module may use them."""
import datetime,json,re,unicodedata
from pathlib import Path


PHOTO_ID=re.compile(r'[A-Za-z0-9_-]{1,160}')

# What a checker may propose for an administrator's review: photos that look like documents, and intimate photos.
REVIEW_KINDS=('document','sensitive')

SITE_TEXTS=('title','caption','uploadNote','oldPhotosTitle')

def person_key(name):return unicodedata.normalize('NFC',str(name)).strip().lower()

def primary_name(names, source, lang=None):
    """Display name for a member: requested language, source language, or any non-empty language."""
    if not isinstance(names, dict):
        return ''
    if lang and names.get(lang):
        return names[lang]
    if names.get(source):
        return names[source]
    return next((v for v in names.values() if v), '')

def birth_date(value):
 """Keep the supplied precision. An empty field removes the constraint."""
 if isinstance(value,str):
  value=value.strip()
  if not value:return ''
  if re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}-[0-9]{2})?',value):
   try:
    if datetime.date.fromisoformat(value+'-01-01' if len(value)==4 else value)<=datetime.date.today():return value
   except ValueError:pass
 raise ValueError('Enter a valid birth year or date in YYYY-MM-DD format, no later than today.')

def before_birth(photo,birthdays):
 """Exclude only on the capture date, at the precision both dates share."""
 if not birthdays or photo.get('dateFrom') in ('event','estimated','unknown'):return ()
 stamp=photo.get('date')
 if not isinstance(stamp,str):return ()
 try:
  if re.fullmatch(r'[0-9]{4}(?:-[0-9]{2})?',stamp):
   datetime.date.fromisoformat(stamp+('-01-01' if len(stamp)==4 else '-01'))
  elif re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:$|[T ])',stamp):
   # Use the local day recorded by the camera, including around midnight.
   datetime.datetime.fromisoformat(stamp.removesuffix('Z'))
   stamp=stamp[:10]
  else:return ()
 except ValueError:return ()
 return tuple(m for m,born in birthdays.items() if stamp[:len(born)]<born[:len(stamp)])

SETTING_KEYS=('site.title','site.caption','site.uploadNote','site.oldPhotosTitle','site.festive','site.design','members')

DESIGNS=('light','dark','christmas')

def legacy_design(festive):
 return 'christmas' if festive else 'light'

def apply_design(site,changed):
 # A previous service version can change the checkbox without knowing about designs.
 design=site.get('design',legacy_design(site.get('festive')))
 if 'site.design' in changed:design=changed['site.design']
 if 'site.festive' in changed and ('site.design' not in changed or (design in DESIGNS and (design=='christmas')!=changed['site.festive'])):
  design=legacy_design(changed['site.festive'])
 site['design']=design if design in DESIGNS else 'light'
 site['festive']=site['design']=='christmas'

def family_file(webroot):
 """The family settings the site was built from: `<webroot>/family-settings.json` on the server (written by the site
 build) or `config/family.json` in a checkout."""
 places=[Path(webroot)/'family-settings.json',Path(__file__).resolve().parent.parent/'config'/'family.json',Path(__file__).resolve().parent.parent/'config'/'family.example.json']
 path=next((p for p in places if p.is_file()),None)
 if not path:raise RuntimeError('Family settings not found: expected '+' or '.join(map(str,places)))
 return json.loads(path.read_text(encoding='utf-8'))

def conflict_message(error):
 """Only our own conflict text: a FileExistsError from the file system keeps the general sentence."""
 text=str(error) if error.errno is None and error.filename is None else ''
 return text or 'The event has just been changed. Refresh the page and try again.'

def public_edit(payload):
 """A stored recipe is internal. Clients need only the two display strings."""
 return {k:v for k,v in payload.items() if k!='titleRecipe'}

def apply_title(event,edit):
 if 'title' in edit:
  event['title']=edit['title']
  event['titleSource']=edit.get('titleSource','person')
  event.pop('titleUk',None)
  if event['titleSource']=='auto' and 'titleUk' in edit:event['titleUk']=edit['titleUk']
