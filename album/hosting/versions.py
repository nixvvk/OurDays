"""Which version of the album this is, and which databases it can open.

The two numbers stand as text in shared_edits.py and nowhere else: the updater of an installed album, the restore, the
packages and the Docker workflow read them there without running anything. This file reads them in the same way, so a
module that needs a version does not need the whole album service."""
import re
from pathlib import Path
if __package__:from .database import opened
else:from database import opened

_TEXT=Path(__file__).with_name('shared_edits.py').read_text(encoding='utf-8')
ALBUM_VERSION=re.search(r"^ALBUM_VERSION='([^']+)'$",_TEXT,re.M)[1]
SCHEMA_VERSION=int(re.search(r'^SCHEMA_VERSION=(\d+)$',_TEXT,re.M)[1])
del _TEXT


def schema_number(db):
 version=db.execute('PRAGMA user_version').fetchone()[0]
 if version>SCHEMA_VERSION or version<0:
  raise RuntimeError(f'Unsupported album database version {version}. This album supports up to {SCHEMA_VERSION}. Use a compatible release or restore a matching backup in a new folder.')
 return version

def check_compatible(path):
 path=Path(path).resolve()
 if not path.is_file():return
 with path.open('rb') as f:header=f.read(100)
 if len(header)>=64 and header[:16]==b'SQLite format 3\x00':
  version=int.from_bytes(header[60:64],'big',signed=True)
  if version<0 or version>SCHEMA_VERSION:
   raise RuntimeError(f'Unsupported album database version {version}. This album supports up to {SCHEMA_VERSION}. Use a compatible release or restore a matching backup in a new folder.')
  return
 with opened(path.as_uri()+'?mode=ro&immutable=1',uri=True) as db:schema_number(db)
