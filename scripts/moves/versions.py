"""Step 0 of the server split: which version of the album this is, and which databases it can open."""
SOURCE = 'album/hosting/shared_edits.py'
MOVES = {'album/hosting/versions.py': ('''"""Which version of the album this is, and which databases it can open.

The two numbers stand as text in shared_edits.py and nowhere else: the updater of an installed album, the restore, the
packages and the Docker workflow read them there without running anything. This file reads them in the same way, so a
module that needs a version does not need the whole album service."""
import re
from pathlib import Path
if __package__:from .database import opened
else:from database import opened

_TEXT=Path(__file__).with_name('shared_edits.py').read_text(encoding='utf-8')
ALBUM_VERSION=re.search(r"^ALBUM_VERSION='([^']+)'$",_TEXT,re.M)[1]
SCHEMA_VERSION=int(re.search(r'^SCHEMA_VERSION=(\\d+)$',_TEXT,re.M)[1])
del _TEXT
''', ['schema_number', 'check_compatible'])}

TESTS = 'album/test_'
PATCH = "patch.object(shared_edits,'SCHEMA_VERSION',"
EDITS = [
    (SOURCE, ' from .database import _readonly_db,_writable_db,now,opened\n',
     ' from .database import _readonly_db,_writable_db,now,opened\n from .versions import check_compatible,schema_number\n'),
    (SOURCE, ' from database import _readonly_db,_writable_db,now,opened\n',
     ' from database import _readonly_db,_writable_db,now,opened\n from versions import check_compatible,schema_number\n'),
    # Those who need nothing else from the service.
    ('album/hosting/uploads.py', '''   try:from . import shared_edits as _se
   except ImportError:
    try:import shared_edits as _se
    except ImportError:_se=None
   if _se is not None:_se.check_compatible(self.db)
''', '''   try:from .versions import check_compatible
   except ImportError:from versions import check_compatible
   check_compatible(self.db)
'''),
    ('album/hosting/unreadable_files.py', '            from . import shared_edits, tell_us\n', '            from . import tell_us, versions\n'),
    ('album/hosting/unreadable_files.py', '            import shared_edits, tell_us\n', '            import tell_us, versions\n'),
    ('album/hosting/unreadable_files.py', 'shared_edits.ALBUM_VERSION, shared_edits.SCHEMA_VERSION', 'versions.ALBUM_VERSION, versions.SCHEMA_VERSION'),
    ('album/restore_check.py', 'from hosting.shared_edits import SCHEMA_VERSION', 'from hosting.versions import SCHEMA_VERSION'),
    # Tests that pretend an older version must reach every file that reads the number: test_versions.pretend does.
    (TESTS + 'admin_training.py', "  from hosting import processing,shared_edits\n  with " + PATCH + '16):\n',
     "  from hosting import processing\n  from test_versions import pretend\n  with pretend(16):\n"),
    (TESTS + 'admin_training.py', "  from hosting import filter_audit,shared_edits,processing_backup,document_rounds\n",
     "  from hosting import filter_audit,processing_backup,document_rounds\n  from test_versions import pretend\n"),
    (TESTS + 'admin_training.py', PATCH + '15)', 'pretend(15)'),
    (TESTS + 'backup_restore.py', '''  from hosting import processing_backup as pb,shared_edits
  import restore_check as rc
  from contextlib import closing
  with closing(sqlite3.connect(':memory:')) as db:
   with ''' + PATCH + '10),db:\n', '''  from hosting import processing_backup as pb
  from test_versions import pretend
  import restore_check as rc
  from contextlib import closing
  with closing(sqlite3.connect(':memory:')) as db:
   with pretend(10),db:
'''),
    (TESTS + 'backup_restore.py', '''  from hosting import processing_backup as pb,shared_edits
  import restore_check as rc
  from contextlib import closing
  for source''', '''  from hosting import processing_backup as pb,shared_edits
  from test_versions import pretend
  import restore_check as rc
  from contextlib import closing
  for source'''),
    (TESTS + 'backup_restore.py', PATCH + 'source)', 'pretend(source)'),
    (TESTS + 'videos.py', "        with patch.object(shared_edits, 'SCHEMA_VERSION', 17):\n", '        with pretend(17):\n'),
    (TESTS + 'videos.py', "        with patch.object(shared_edits, 'SCHEMA_VERSION', 17), self", '        with pretend(17), self'),
    (TESTS + 'videos.py', 'from hosting import shared_edits, videos\n', 'from hosting import shared_edits, videos\nfrom test_versions import pretend\n'),
    ('scripts/run-tests.py', "'test_python_version', ", "'test_python_version', 'test_versions', "),
    # Documentation.
    ('docs/parts/album-service.md', 'sources: [album/hosting/shared_edits.py, ', 'sources: [album/hosting/shared_edits.py, album/hosting/versions.py, '),
    ('docs/parts/album-service.md', '- `album/hosting/backup.py`: `Backup`, `catalog_file`',
     '- `album/hosting/versions.py`: `ALBUM_VERSION`, `SCHEMA_VERSION`, `schema_number`, `check_compatible`: which databases this version can open. The two numbers stand as text in `shared_edits.py`, where the updater reads them.\n- `album/hosting/backup.py`: `Backup`, `catalog_file`'),
    ('docs/reference/checks.md', '| `album/test_container.py` |',
     '| `album/test_versions.py` | The version of the album and of its database stands in one place, and an older version refuses a newer database. | `python3 -m unittest test_versions` | Pillow packages |\n| `album/test_container.py` |'),
    ('docs/reference/commands.md', '| `check-size.py` |',
     '| `move_code.py PLAN` | Move whole definitions of one Python file into new files, as a plan in `scripts/moves/` says. | `--check COMMIT` proves that the checkout is that commit plus the plan, and that each definition is there once with the same text | Without `--check`: the files of the plan. A line that does not fit stops it before it writes | git | 0 done or proved; 1 a difference |\n| `check-size.py` |'),
]
