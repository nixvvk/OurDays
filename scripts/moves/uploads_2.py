"""Uploads 2: pure trip/event rules and capture/import hints leave uploads.py."""
SOURCE = 'album/hosting/uploads.py'
H = 'album/hosting/'
MOVES = {
    H + 'trip_rules.py': ('''"""Pure geographic, trip-doubt, and event title/span/clone rules.
No database, no server; depends only on `photo_place`."""
import datetime as dt, json, math
if __package__:
    from .photo_place import located
else:
    from photo_place import located
''', ['TRIP_EVIDENCE', 'NO_LOCATION', 'PLACE_UNSET', '_within_bbox', '_clone_events', 'MONTHS',
      'distance', 'home_on', 'whereabouts', 'travellers', 'trip_doubts', 'span', 'title_source',
      'regroup_fields', 'TripDoubt', 'point_inside', 'edited_event']),
    H + 'upload_hints.py': ('''"""Capture times, EXIF/IPTC photo metadata, and import-header hints.
No database, no server; depends only on `photo_place`."""
import datetime as dt, math, re, unicodedata
from PIL import IptcImagePlugin
if __package__:
    from .photo_place import _embedded_location
else:
    from photo_place import _embedded_location
''', ['capture_date', 'instant', 'clean_hints', 'metadata']),
}

TRIP_NAMES = (
    'MONTHS,NO_LOCATION,PLACE_UNSET,TRIP_EVIDENCE,TripDoubt,_clone_events,_within_bbox,'
    'distance,edited_event,home_on,point_inside,regroup_fields,span,title_source,'
    'travellers,trip_doubts,whereabouts'
)
HINT_NAMES = 'capture_date,clean_hints,instant,metadata'
EDITS = [
    (SOURCE,
     'from PIL import Image, ImageFilter, ImageOps, ImageStat, IptcImagePlugin\n',
     'from PIL import Image, ImageFilter, ImageOps, ImageStat\n'),
    (SOURCE,
     'try:from .photo_prints import MATCH_BITS,_BandHashDict,fingerprint,same_rendering,screen_rgb,sharpness,similarity\n'
     'except ImportError:from photo_prints import MATCH_BITS,_BandHashDict,fingerprint,same_rendering,screen_rgb,sharpness,similarity\n',
     'try:from .photo_prints import MATCH_BITS,_BandHashDict,fingerprint,same_rendering,screen_rgb,sharpness,similarity\n'
     'except ImportError:from photo_prints import MATCH_BITS,_BandHashDict,fingerprint,same_rendering,screen_rgb,sharpness,similarity\n'
     f'try:from .trip_rules import {TRIP_NAMES}\nexcept ImportError:from trip_rules import {TRIP_NAMES}\n'
     f'try:from .upload_hints import {HINT_NAMES}\nexcept ImportError:from upload_hints import {HINT_NAMES}\n'),
    # Modules that stop importing uploads completely (or drop unneeded uploads imports).
    (H + 'store.py',
     ' try:from .uploads import title_source\n except ImportError:from uploads import title_source\n',
     ' try:from .trip_rules import title_source\n except ImportError:from trip_rules import title_source\n'),
    (H + 'on_this_day.py',
     ' try:from .uploads import _clone_events\n except ImportError:from uploads import _clone_events\n',
     ' try:from .trip_rules import _clone_events\n except ImportError:from trip_rules import _clone_events\n'),
    (H + 'video_places.py',
     '    from . import error_log, uploads as photos, video_again, video_own, video_twins\nexcept ImportError:\n'
     '    import error_log\n    import uploads as photos\n',
     '    from . import error_log, trip_rules as photos, video_again, video_own, video_twins\nexcept ImportError:\n'
     '    import error_log\n    import trip_rules as photos\n'),
    (H + 'trip_places.py',
     '        from . import home_rules, uploads\n    except ImportError:\n        import home_rules, uploads\n    return home_rules, uploads\n',
     '        from . import home_rules, trip_rules as uploads\n    except ImportError:\n        import home_rules, trip_rules as uploads\n    return home_rules, uploads\n'),
    (H + 'trip_answers.py',
     'def _uploads():\n    if __package__:\n        from . import uploads\n    else:\n        import uploads\n    return uploads\n',
     'def _uploads():\n    if __package__:\n        from . import trip_rules\n    else:\n        import trip_rules\n    return trip_rules\n'),
    (H + 'home_rules.py',
     '        from .uploads import clean_homes\n    except ImportError:\n        from uploads import clean_homes\n',
     '        from .family_rules import clean_homes\n    except ImportError:\n        from family_rules import clean_homes\n'),
    (H + 'home_rules.py',
     '        from .uploads import whereabouts, NO_LOCATION, trip_evidence, located, home_on, distance\n'
     '    else:\n'
     '        from uploads import whereabouts, NO_LOCATION, trip_evidence, located, home_on, distance\n',
     '        from . import trip_evidence\n'
     '        from .photo_place import located\n'
     '        from .trip_rules import NO_LOCATION, distance, home_on, whereabouts\n'
     '    else:\n'
     '        import trip_evidence\n'
     '        from photo_place import located\n'
     '        from trip_rules import NO_LOCATION, distance, home_on, whereabouts\n'),
    (H + 'home_refs.py',
     '        from .uploads import clean_homes, home_on, located, whereabouts\n'
     '    else:\n'
     '        import home_rules, photo_shoots\n'
     '        from uploads import clean_homes, home_on, located, whereabouts\n',
     '        from .family_rules import clean_homes\n'
     '        from .photo_place import located\n'
     '        from .trip_rules import home_on, whereabouts\n'
     '    else:\n'
     '        import home_rules, photo_shoots\n'
     '        from family_rules import clean_homes\n'
     '        from photo_place import located\n'
     '        from trip_rules import home_on, whereabouts\n'),
    (H + 'guessed_dates.py',
     'def _uploads():\n    if __package__:\n        from . import uploads\n    else:\n        import uploads\n    return uploads\n',
     'def _uploads():\n    if __package__:\n        from . import upload_hints\n    else:\n        import upload_hints\n    return upload_hints\n'),
    (H + 'import_update.py',
     '    from .uploads import clean_hints, person_key\nexcept ImportError:\n    from import_suggestions import Suggestions\n    from uploads import clean_hints, person_key\n',
     '    from .edit_rules import person_key\n    from .upload_hints import clean_hints\nexcept ImportError:\n'
     '    from import_suggestions import Suggestions\n    from edit_rules import person_key\n    from upload_hints import clean_hints\n'),
    (H + 'known.py',
     '    from . import uploads as photos, video_backup\nexcept ImportError:\n    import uploads as photos\n',
     '    from . import upload_hints as photos, video_backup\nexcept ImportError:\n    import upload_hints as photos\n'),
    (H + 'videos.py',
     '            from .uploads import clean_hints\n        except ImportError:\n            from uploads import clean_hints\n',
     '            from .upload_hints import clean_hints\n        except ImportError:\n            from upload_hints import clean_hints\n'),
    (H + 'shared_edits.py',
     '     from .uploads import clean_hints\n     from . import guessed_dates\n    except ImportError:\n     from uploads import clean_hints\n',
     '     from .upload_hints import clean_hints\n     from . import guessed_dates\n    except ImportError:\n     from upload_hints import clean_hints\n'),
    # Tests that inspect source files as text or patch moved helpers.
    ('album/test_known.py',
     '        source = inspect.getsource(known.photos.UploadStore)\n',
     '        from hosting import uploads\n        source = inspect.getsource(uploads.UploadStore)\n'),
    ('album/test_family_rules.py',
     "        with patch.object(rules.IptcImagePlugin, 'getiptcinfo', return_value=inside):\n",
     "        from hosting import upload_hints\n        with patch.object(upload_hints.IptcImagePlugin, 'getiptcinfo', return_value=inside):\n"),
    ('album/test_config.py',
     "ROOT / 'hosting/photo_prints.py'",
     "ROOT / 'hosting/photo_prints.py', ROOT / 'hosting/trip_rules.py', ROOT / 'hosting/upload_hints.py'"),
    ('album/test_config.py',
     "'hosting/photo_prints.py', 'hosting/recognition_results.py',",
     "'hosting/photo_prints.py', 'hosting/trip_rules.py', 'hosting/upload_hints.py', 'hosting/recognition_results.py',"),
    # Documentation.
    ('docs/parts/album-service.md',
     'album/hosting/photo_prints.py, ',
     'album/hosting/photo_prints.py, album/hosting/trip_rules.py, album/hosting/upload_hints.py, '),
    ('docs/parts/album-service.md',
     '`album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `screen_rgb`, `sharpness`, `_BandHashDict`, the trip rule (`trip_doubts`, `whereabouts`, `travellers`), the series and scene functions (`event_series`, `scene_candidates`, `fit_several`).',
     'the series and scene functions (`event_series`, `scene_candidates`, `fit_several`). `album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `screen_rgb`, `sharpness`, `_BandHashDict`. `album/hosting/trip_rules.py`: `trip_doubts`, `whereabouts`, `travellers`, `home_on`, `distance`, `span`, `title_source`, `regroup_fields`, `TripDoubt`. `album/hosting/upload_hints.py`: `clean_hints`, `capture_date`, `instant`, `metadata`.'),
    ('docs/flows/events-and-trips.md',
     'sources: [album/hosting/uploads.py, ',
     'sources: [album/hosting/uploads.py, album/hosting/trip_rules.py, '),
    ('docs/flows/events-and-trips.md',
     '`trip_review`, `trip_doubts`, `travellers`, `whereabouts`, `home_on`, `clean_homes`, `save_homes`, `span`, `title_source`, `regroup_fields`, `stacks_follow`',
     '`trip_review`, `save_homes`, `stacks_follow` (with `album/hosting/trip_rules.py`: `trip_doubts`, `travellers`, `whereabouts`, `home_on`, `span`, `title_source`, `regroup_fields`)'),
    ('docs/flows/import-again.md',
     'album/hosting/uploads.py, album/hosting/shared_edits.py',
     'album/hosting/uploads.py, album/hosting/upload_hints.py, album/hosting/shared_edits.py'),
    ('docs/flows/import-again.md',
     '`album/hosting/uploads.py`: `UploadStore.known`, `clean_hints`, table `upload_hints`',
     '`album/hosting/uploads.py`: `UploadStore.known`, table `upload_hints`; `album/hosting/upload_hints.py`: `clean_hints`'),
]
