"""Uploads 1: image fingerprints, perceptual similarity, rendering checks, sharpness and the 9-band hash index leave uploads.py."""
SOURCE = 'album/hosting/uploads.py'
H = 'album/hosting/'
MOVES = {
    H + 'photo_prints.py': ('''"""Image fingerprints, perceptual similarity, rendering checks, sharpness and the 9-band hash index.
No database, no server, no other module of the album, so every module may use them."""
import hashlib, io, math, threading
from PIL import Image, ImageFilter, ImageOps, ImageStat
''', ['screen_rgb', 'fingerprint', 'same_rendering', 'MATCH_BITS', '_hash_bands', '_BandHashDict', 'similarity', 'sharpness']),
}

PRINTS = 'MATCH_BITS,_BandHashDict,fingerprint,same_rendering,screen_rgb,sharpness,similarity'
EDITS = [
    (SOURCE,
     'try:from .photo_place import _embedded_location,located\nexcept ImportError:from photo_place import _embedded_location,located\n',
     'try:from .photo_place import _embedded_location,located\nexcept ImportError:from photo_place import _embedded_location,located\n'
     f'try:from .photo_prints import {PRINTS}\nexcept ImportError:from photo_prints import {PRINTS}\n'),
    # Modules that only needed photo_prints (and edit_rules) stop importing uploads.
    (H + 'pet_review.py',
     '    from .uploads import similarity, person_key\nexcept ImportError:\n    from uploads import similarity, person_key\n',
     '    from .edit_rules import person_key\n    from .photo_prints import similarity\nexcept ImportError:\n'
     '    from edit_rules import person_key\n    from photo_prints import similarity\n'),
    (H + 'video_twins.py',
     '    from . import uploads as photos, video_frames\nexcept ImportError:\n    import uploads as photos\n',
     '    from . import photo_prints as photos, video_frames\nexcept ImportError:\n    import photo_prints as photos\n'),
    (H + 'video_twins.py',
     'The numbers of `uploads.fingerprint`',
     'The numbers of `photo_prints.fingerprint`'),
    (H + 'shared_edits.py',
     '  try:from .uploads import similarity\n  except ImportError:from uploads import similarity\n',
     '  try:from .photo_prints import similarity\n  except ImportError:from photo_prints import similarity\n'),
    (H + 'shared_edits.py',
     '  try:from .uploads import sharpness\n  except ImportError:from uploads import sharpness\n',
     '  try:from .photo_prints import sharpness\n  except ImportError:from photo_prints import sharpness\n'),
    # Tests that check source files as text.
    ('album/test_config.py',
     "ROOT / 'hosting/uploads.py'",
     "ROOT / 'hosting/uploads.py', ROOT / 'hosting/photo_prints.py'"),
    ('album/test_config.py',
     "'hosting/uploads.py', 'hosting/recognition_results.py',",
     "'hosting/uploads.py', 'hosting/photo_prints.py', 'hosting/recognition_results.py',"),
    # Documentation.
    ('docs/parts/album-service.md',
     'album/hosting/uploads.py, ',
     'album/hosting/uploads.py, album/hosting/photo_prints.py, '),
    ('docs/parts/album-service.md',
     'the checks (`read_document`, `capture_marker`, `similarity`, `same_rendering`)',
     'the checks (`read_document`, `capture_marker`). `album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `screen_rgb`, `sharpness`, `_BandHashDict`'),
    ('docs/flows/series.md',
     'sources: [album/hosting/uploads.py, ',
     'sources: [album/hosting/uploads.py, album/hosting/photo_prints.py, '),
    ('docs/flows/series.md',
     '- `album/hosting/uploads.py`: `fingerprint`, `similarity`, `same_rendering`, `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_change`, `scene_partition`, `scene_model`, `sharpness`, `UploadStore.held`',
     '- `album/hosting/photo_prints.py`: `fingerprint`, `similarity`, `same_rendering`, `sharpness`.\n- `album/hosting/uploads.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_change`, `scene_partition`, `scene_model`, `UploadStore.held`'),
]
