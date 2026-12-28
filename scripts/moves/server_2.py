"""Server 2: the review of faces and the saved positions of faces leave shared_edits.py."""
SOURCE = 'album/hosting/shared_edits.py'
H = 'album/hosting/'
MOVES = {
    H + 'face_positions.py': ('''"""Where a face is in its photo, saved with the answer about it, so that the answer outlives the index of faces."""
import contextlib,json,re,secrets
from pathlib import Path
if __package__:
 from .database import now,opened
 from .store import archive_key,archive_load,face_tables
else:
 from database import now,opened
 from store import archive_key,archive_load,face_tables
''', ['upright_size', 'old_position', 'save_position', 'migrate_faces']),
    H + 'people_review.py': ('''"""The review of faces on the admin page: suggestions, rounds, checks, and what an administrator answers."""
import contextlib,hashlib,io,json,sqlite3,threading
from pathlib import Path
if __package__:
 from . import held_names,home_rules,stills
 from .database import now,opened
 from .edit_rules import before_birth,person_key
 from .face_positions import old_position,save_position
else:
 import held_names,home_rules,stills
 from database import now,opened
 from edit_rules import before_birth,person_key
 from face_positions import old_position,save_position
''', ['UnavailableFace', 'PeopleReview']),
}
PLAIN = '''if __package__:
    from . import shared_edits as edits
else:
    import shared_edits as edits
'''
DIRECT = '''if __package__:
    from . import face_positions
    from .database import now
else:
    import face_positions
    from database import now
'''
EDITS = [
    (SOURCE, ' from .store import Store,archive_key,archive_load,face_tables,member_group\n',
     ' from .face_positions import migrate_faces\n from .people_review import PeopleReview,UnavailableFace\n from .store import Store,archive_key,archive_load,member_group\n'),
    (SOURCE, ' from store import Store,archive_key,archive_load,face_tables,member_group\n',
     ' from face_positions import migrate_faces\n from people_review import PeopleReview,UnavailableFace\n from store import Store,archive_key,archive_load,member_group\n'),
    # Three modules needed the whole service for a position and the time.
    (H + 'auto_name.py', '    from . import face_audit as audit, face_candidates as candidates, doubtful_names, library_names, own_adds, shared_edits as edits\n',
     '    from . import face_audit as audit, face_candidates as candidates, doubtful_names, face_positions, library_names, own_adds\n    from .database import now\n'),
    (H + 'auto_name.py', '    import face_audit as audit, face_candidates as candidates, doubtful_names, library_names, own_adds, shared_edits as edits\n',
     '    import face_audit as audit, face_candidates as candidates, doubtful_names, face_positions, library_names, own_adds\n    from database import now\n'),
    (H + 'doubtful_names.py', PLAIN, DIRECT),
    (H + 'other_faces.py', PLAIN, DIRECT),
    *((H + file + '.py', 'edits.' + name, new, times) for file, times in (('auto_name', 1), ('doubtful_names', 1), ('other_faces', 1))
      for name, new in (('old_position(', 'face_positions.old_position('), ('save_position(', 'face_positions.save_position('))),
    (H + 'auto_name.py', 'edits.now()', 'now()'),
    (H + 'doubtful_names.py', 'edits.now()', 'now()'),
    (H + 'other_faces.py', 'edits.now()', 'now()', 3),
    # Tests.
    ('album/test_admin_people.py', 'from hosting.shared_edits import upright_size', 'from hosting.face_positions import upright_size'),
    ('album/test_config.py', "ROOT / 'hosting/archive.py', ", "ROOT / 'hosting/archive.py', ROOT / 'hosting/face_positions.py', ROOT / 'hosting/people_review.py', "),
    ('album/test_config.py', " 'hosting/archive.py',\n", " 'hosting/archive.py',\n               'hosting/face_positions.py', 'hosting/people_review.py',\n"),
    # Documentation.
    ('docs/parts/album-service.md', '| `admin.people` | `PeopleReview` | `shared_edits.py` |', '| `admin.people` | `PeopleReview` | `people_review.py` |'),
    ('docs/parts/album-service.md', 'album/hosting/archive.py, ', 'album/hosting/archive.py, album/hosting/people_review.py, album/hosting/face_positions.py, '),
    ('docs/parts/album-service.md', '`serve`, `Admin`, `PeopleReview`, `print_copy`, `migrate_faces`, the command', '`serve`, `Admin`, `print_copy`, the command'),
    ('docs/parts/album-service.md', '- `album/hosting/versions.py`: ',
     '- `album/hosting/people_review.py`: `PeopleReview`: the review of faces. `album/hosting/face_positions.py`: `old_position`, `save_position`, `migrate_faces`: where a face is in its photo.\n- `album/hosting/versions.py`: '),
    ('docs/parts/recognition.md', '(`PeopleReview` in `album/hosting/shared_edits.py`)', '(`PeopleReview` in `album/hosting/people_review.py`)'),
    ('docs/parts/recognition.md', '- `album/hosting/shared_edits.py`: `PeopleReview` (`refresh`, `queue`, `guide`, `check_state`, `state`, `change`, `picture`), `Admin.add_relative`, `Admin.optional_tools`, `save_position`, `migrate_faces`.',
     '- `album/hosting/people_review.py`: `PeopleReview` (`refresh`, `queue`, `guide`, `check_state`, `state`, `change`, `picture`). `album/hosting/face_positions.py`: `save_position`, `migrate_faces`. `album/hosting/shared_edits.py`: `Admin.add_relative`, `Admin.optional_tools`.'),
    ('docs/flows/people.md', '`picture`) in `album/hosting/shared_edits.py`.', '`picture`) in `album/hosting/people_review.py`.'),
]
