"""Server 1: the rules for edits, the database of the album, and the first archive leave shared_edits.py."""
SOURCE = 'album/hosting/shared_edits.py'
H = 'album/hosting/'
MOVES = {
    H + 'edit_rules.py': ('''"""Small rules about the things a family edits: names, birthdays, settings, designs and titles. No database, no
server, no other module of the album, so every module may use them."""
import datetime,json,re,unicodedata
from pathlib import Path
''', ['PHOTO_ID', 'REVIEW_KINDS', 'SITE_TEXTS', 'person_key', 'birth_date', 'before_birth', 'SETTING_KEYS', 'DESIGNS',
      'legacy_design', 'apply_design', 'family_file', 'conflict_message', 'public_edit', 'apply_title']),
    H + 'store.py': ('''"""The database of the album: edits with their versions, settings, holds, proposals for review, and the events of the
first archive. `Store` upgrades the schema at start."""
import contextlib,copy,datetime,json,re,sqlite3,threading
from pathlib import Path
if __package__:
 from . import home_rules,photo_shoots
 from .database import _readonly_db,_writable_db,now,opened
 from .edit_rules import PHOTO_ID,REVIEW_KINDS,SETTING_KEYS,apply_design,apply_title,family_file,person_key,public_edit
 from .versions import SCHEMA_VERSION,check_compatible,schema_number
else:
 import home_rules,photo_shoots
 from database import _readonly_db,_writable_db,now,opened
 from edit_rules import PHOTO_ID,REVIEW_KINDS,SETTING_KEYS,apply_design,apply_title,family_file,person_key,public_edit
 from versions import SCHEMA_VERSION,check_compatible,schema_number
''', ['member_group', 'store_suggestion', 'Store', 'archive_key', 'archive_load', 'face_tables']),
    H + 'archive.py': ('''"""The first archive as a whole: folding it into the database, and the record of what a backup holds."""
import contextlib,hashlib,json,re,tempfile
from pathlib import Path
from urllib.parse import unquote
if __package__:
 from .backup import BAD_CATALOG,catalog_file,selected_catalog
 from .database import now,opened
 from .store import Store,archive_key,archive_load
else:
 from backup import BAD_CATALOG,catalog_file,selected_catalog
 from database import now,opened
 from store import Store,archive_key,archive_load
''', ['album_snapshot', 'archive_fold', 'BACKUP_VERSION', 'backup_archive', 'id_digest', 'recovery_record']),
}


def instead(file, old, new, *times):
    """The same import twice: once in the package, once for a start as a program."""
    return [(H + file, f'from .shared_edits import {old}\n', f'from .{new} import {old}\n', *times),
            (H + file, f'from shared_edits import {old}\n', f'from {new} import {old}\n', *times)]


RULES = 'DESIGNS,PHOTO_ID,REVIEW_KINDS,SITE_TEXTS,apply_design,before_birth,birth_date,conflict_message,family_file,legacy_design,person_key'
NEW = ''' from {0}archive import archive_fold
 from {0}edit_rules import ''' + RULES + '''
 from {0}store import Store,archive_key,archive_load,face_tables,member_group
'''
OLD = 'hosting.shared_edits'
EDITS = [
    (SOURCE, ' from .versions import check_compatible,schema_number\n', NEW.format('.') + ' from .versions import check_compatible\n'),
    (SOURCE, ' from versions import check_compatible,schema_number\n', NEW.format('') + ' from versions import check_compatible\n'),
    (SOURCE, 'contextlib,copy,datetime,', 'contextlib,datetime,'),
    (SOURCE, ',sys,tempfile,threading,time,unicodedata\n', ',sys,threading,time\n'),
    # Those who need one of the new files, and not the whole service.
    *(edit for file in ('face_audit', 'held_names', 'library_names', 'people_live', 'video_matching', 'video_own')
      for edit in instead(file + '.py', 'before_birth', 'edit_rules')),
    *instead('people_input.py', 'before_birth, person_key', 'edit_rules'),
    *instead('import_codes.py', 'person_key', 'edit_rules'),
    *instead('grown_up.py', 'person_key', 'edit_rules'),
    *instead('forget.py', 'now', 'database'),
    *instead('forget_history.py', 'now', 'database'),
    *instead('own_adds.py', 'now', 'database', 3),
    *instead('uploads.py', 'archive_key,archive_load', 'store'),
    *instead('backup.py', 'recovery_record', 'archive'),
    (H + 'backup.py', 'counted by `recovery_record` in shared_edits.py.', 'counted by `recovery_record` in archive.py.'),
    (H + 'apps_port.py', '    from .shared_edits import AlbumHTTPServer, now\n', '    from .database import now\n    from .shared_edits import AlbumHTTPServer\n'),
    (H + 'apps_port.py', '    from shared_edits import AlbumHTTPServer, now\n', '    from database import now\n    from shared_edits import AlbumHTTPServer\n'),
    (H + 'unreadable_files.py', '        from . import backup as backup_mod, shared_edits, training\n', '        from . import backup as backup_mod, training\n'),
    (H + 'unreadable_files.py', '        import backup as backup_mod, shared_edits, training\n', '        import backup as backup_mod, training\n'),
    (H + 'unreadable_files.py', 'shared_edits.PENDING_UPLOADS', 'backup_mod.PENDING_UPLOADS'),
    # Tests that replace a name have to name the file that uses it.
    ('album/test_versions.py', 'from hosting import shared_edits, versions\n', 'from hosting import shared_edits, store, versions\n'),
    ('album/test_versions.py', "patch.object(shared_edits, 'SCHEMA_VERSION', schema)", "patch.object(store, 'SCHEMA_VERSION', schema)"),
    ('album/test_admin.py', "patch('hosting.shared_edits.archive_load',lossy)", "patch('hosting.store.archive_load',lossy)"),
    ('album/test_backup.py', f'from {OLD} import recovery_record', 'from hosting.archive import recovery_record'),
    ('album/test_admin_review.py', f'from {OLD} import store_suggestion', 'from hosting.store import store_suggestion'),
    ('album/test_shared_edits.py', f'from {OLD} import Admin, opened, store_suggestion\n', f'from {OLD} import Admin, opened\n  from hosting.store import store_suggestion\n'),
    # Ten restore tests skipped themselves when a name was not in shared_edits. Both parts are always there now.
    ('album/test_backup_restore.py', """  from hosting import shared_edits
  if not hasattr(shared_edits,'BACKUP_VERSION') or not hasattr(restore_check,'archive_choice'):
   self.skipTest('The versioned backup writer and restore reader must both be installed for this integration test')
""", ''),
    # Tests that read the source as text: the names of no family, and a Ukrainian text for every message.
    ('album/test_config.py', "ROOT / 'hosting/shared_edits.py', ROOT / 'hosting/uploads.py'",
     "ROOT / 'hosting/shared_edits.py', ROOT / 'hosting/edit_rules.py', ROOT / 'hosting/store.py', ROOT / 'hosting/archive.py', ROOT / 'hosting/uploads.py'"),
    ('album/test_config.py', "SOURCES = ('hosting/shared_edits.py', ",
     "SOURCES = ('hosting/shared_edits.py', 'hosting/versions.py', 'hosting/edit_rules.py', 'hosting/store.py', 'hosting/archive.py',\n               "),
    # Documentation.
    ('docs/parts/album-service.md', 'album/hosting/versions.py, ', 'album/hosting/versions.py, album/hosting/edit_rules.py, album/hosting/store.py, album/hosting/archive.py, '),
    ('docs/parts/album-service.md', '| `server.store` | `Store` | `shared_edits.py` |', '| `server.store` | `Store` | `store.py` |'),
    ('docs/parts/album-service.md', '`serve`, `Store`, `Admin`, `PeopleReview`, `archive_key`, `archive_load`, `archive_fold`, `print_copy`', '`serve`, `Admin`, `PeopleReview`, `print_copy`'),
    ('docs/parts/album-service.md', '- `album/hosting/versions.py`: ',
     '- `album/hosting/store.py`: `Store`, `archive_key`, `archive_load`, `store_suggestion`: the database. `album/hosting/archive.py`: `archive_fold`, `recovery_record`. `album/hosting/edit_rules.py`: small rules without a database, such as `before_birth` and `person_key`.\n- `album/hosting/versions.py`: '),
    ('docs/parts/album-service.md', '`store_suggestion` in `shared_edits.py`', '`store_suggestion` in `store.py`'),
    ('docs/reference/data-model.md', 'album/hosting/shared_edits.py, ', 'album/hosting/shared_edits.py, album/hosting/store.py, '),
    ('docs/reference/data-model.md', '(`Store` in `shared_edits.py`,', '(`Store` in `store.py`,'),
    ('docs/reference/data-model.md', 'Step 1 creates the tables of `shared_edits.py`.', 'Step 1 creates the tables of `store.py`.'),
    ('docs/reference/data-model.md', '`face_tables` in `album/hosting/shared_edits.py`;', '`face_tables` in `album/hosting/store.py`;'),
    ('docs/flows/backup-and-restore.md', 'album/hosting/shared_edits.py, ', 'album/hosting/shared_edits.py, album/hosting/archive.py, '),
    ('docs/flows/backup-and-restore.md', '`backup_archive` in `album/hosting/shared_edits.py`', '`backup_archive` in `album/hosting/archive.py`'),
    ('docs/parts/album-pages.md', '| `album/hosting/shared_edits.py`: `Store.save`, `public_edit`; `Admin.public_year`', '| `album/hosting/store.py`: `Store.save`; `album/hosting/edit_rules.py`: `public_edit`; `album/hosting/shared_edits.py`: `Admin.public_year`'),
    ('docs/parts/privacy-check.md', '`review_decide`, `Store.review_add`, `Admin.optional_tools`, command `review-add`.', '`review_decide`, `Admin.optional_tools`, command `review-add`. `album/hosting/store.py`: `Store.review_add`.'),
    ('docs/parts/recognition.md', '`picture`), `Store.confirmed_names`, `Admin.add_relative`, `Admin.optional_tools`, `face_tables`, `save_position`, `migrate_faces`.',
     '`picture`), `Admin.add_relative`, `Admin.optional_tools`, `save_position`, `migrate_faces`. `album/hosting/store.py`: `Store.confirmed_names`, `face_tables`.'),
    ('docs/flows/events-and-trips.md', '- `album/hosting/shared_edits.py`: `Store.save`, `apply_title`, `store_suggestion`, `Admin.stack_relink`, command `homes-set`.',
     '- `album/hosting/store.py`: `Store.save`, `store_suggestion`. `album/hosting/edit_rules.py`: `apply_title`. `album/hosting/shared_edits.py`: `Admin.stack_relink`, command `homes-set`.'),
]
