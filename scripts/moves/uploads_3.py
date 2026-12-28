"""Uploads 3: series detection, the "keep several frames" model, and scene compaction leave uploads.py."""
SOURCE = 'album/hosting/uploads.py'
H = 'album/hosting/'
MOVES = {
    H + 'scenes.py': ('''"""Series detection, the "keep several frames" logistic model, and scene compaction.
No database, no server; depends only on `photo_prints` and `trip_rules`."""
import datetime as dt, hashlib, math
from PIL import Image, ImageOps
if __package__:
    from .photo_prints import similarity
    from .trip_rules import distance
else:
    from photo_prints import similarity
    from trip_rules import distance
''', ['COPY_SCORE', 'FRAME_SECONDS', 'SERIES_SECONDS', 'SERIES_LOOK_BACK', 'find_series', 'event_series',
      'group_features', 'SEVERAL_DEFAULT', 'SEVERAL_MIN_EACH', 'SEVERAL_MIN_CHECK', 'fit_several',
      'several_probability', 'scene_distance', 'SCENE_EDGE', 'scene_candidates', 'scene_detail',
      'scene_change', 'scene_partition', 'scene_model']),
}

SCENE_NAMES = (
    'COPY_SCORE,FRAME_SECONDS,SCENE_EDGE,SERIES_LOOK_BACK,SERIES_SECONDS,SEVERAL_DEFAULT,'
    'SEVERAL_MIN_CHECK,SEVERAL_MIN_EACH,event_series,find_series,fit_several,group_features,'
    'scene_candidates,scene_change,scene_detail,scene_distance,scene_model,scene_partition,'
    'several_probability'
)
EDITS = [
    (SOURCE,
     'try:from .upload_hints import capture_date,clean_hints,instant,metadata\n'
     'except ImportError:from upload_hints import capture_date,clean_hints,instant,metadata\n',
     'try:from .upload_hints import capture_date,clean_hints,instant,metadata\n'
     'except ImportError:from upload_hints import capture_date,clean_hints,instant,metadata\n'
     f'try:from .scenes import {SCENE_NAMES}\nexcept ImportError:from scenes import {SCENE_NAMES}\n'),
    # series_rounds.py stops importing uploads completely.
    (H + 'series_rounds.py',
     '    from . import processing, series_choices, stills, training, uploads, training_journal as journal\n'
     'except ImportError:\n'
     '    import processing, series_choices, stills, training, uploads, training_journal as journal\n',
     '    from . import processing, scenes, series_choices, stills, training, training_journal as journal\n'
     'except ImportError:\n'
     '    import processing, scenes, series_choices, stills, training, training_journal as journal\n'),
    (H + 'series_rounds.py', 'uploads.scene_candidates(', 'scenes.scene_candidates('),
    (H + 'series_rounds.py', 'uploads.scene_change(', 'scenes.scene_change('),
    # shared_edits.py imports series/scene helpers directly from scenes.
    (H + 'shared_edits.py',
     '  try:from .uploads import group_features,scene_model\n  except ImportError:from uploads import group_features,scene_model\n',
     '  try:from .scenes import group_features,scene_model\n  except ImportError:from scenes import group_features,scene_model\n'),
    (H + 'shared_edits.py',
     '  try:from .uploads import group_features,several_probability\n  except ImportError:from uploads import group_features,several_probability\n',
     '  try:from .scenes import group_features,several_probability\n  except ImportError:from scenes import group_features,several_probability\n'),
    (H + 'shared_edits.py',
     '  try:from . import uploads as engine\n  except ImportError:import uploads as engine\n',
     '  try:from . import scenes as engine\n  except ImportError:import scenes as engine\n'),
    (H + 'shared_edits.py',
     '   from .uploads import event_series\n  except ImportError:\n   from uploads import event_series\n',
     '   from .scenes import event_series\n  except ImportError:\n   from scenes import event_series\n'),
    # Tests that patch moved series/scene functions or inspect source files as text.
    ('album/test_admin_stacks.py',
     "  from hosting import uploads,training_journal\n",
     "  from hosting import scenes,training_journal\n"),
    ('album/test_admin_stacks.py',
     "   with patch.object(uploads,'several_probability',side_effect=[.42,.01]):\n",
     "   with patch.object(scenes,'several_probability',side_effect=[.42,.01]):\n"),
    ('album/test_admin_stacks.py',
     "  from hosting import processing, uploads\n",
     "  from hosting import processing, scenes\n"),
    ('album/test_admin_stacks.py',
     "  with opened(admin.store.db) as db,patch.object(uploads,'scene_candidates',pair), \\\n"
     "       patch.object(uploads,'group_features',return_value=[1.]), \\\n"
     "       patch.object(uploads,'several_probability',return_value=.42), \\\n"
     "       patch.object(uploads,'scene_partition',side_effect=lambda group,*a:[group]), \\\n"
     "       patch.object(uploads,'scene_change',return_value=.9):\n",
     "  with opened(admin.store.db) as db,patch.object(scenes,'scene_candidates',pair), \\\n"
     "       patch.object(scenes,'group_features',return_value=[1.]), \\\n"
     "       patch.object(scenes,'several_probability',return_value=.42), \\\n"
     "       patch.object(scenes,'scene_partition',side_effect=lambda group,*a:[group]), \\\n"
     "       patch.object(scenes,'scene_change',return_value=.9):\n"),
    ('album/test_admin_stacks.py',
     "  with patch('hosting.uploads.scene_model',return_value=dict(SEVERAL_DEFAULT,fallback=True)):\n",
     "  with patch('hosting.scenes.scene_model',return_value=dict(SEVERAL_DEFAULT,fallback=True)):\n"),
    ('album/test_admin_stacks.py',
     "  with patch('hosting.uploads.several_probability',return_value=.55):\n",
     "  with patch('hosting.scenes.several_probability',return_value=.55):\n"),
    ('album/test_uploads.py',
     "  with patch('hosting.uploads.several_probability',return_value=.5):\n",
     "  with patch('hosting.scenes.several_probability',return_value=.5):\n"),
    ('album/test_config.py',
     "ROOT / 'hosting/upload_hints.py'",
     "ROOT / 'hosting/upload_hints.py', ROOT / 'hosting/scenes.py'"),
    ('album/test_config.py',
     "'hosting/upload_hints.py', 'hosting/recognition_results.py',",
     "'hosting/upload_hints.py', 'hosting/scenes.py', 'hosting/recognition_results.py',"),
    # Documentation.
    ('docs/parts/album-service.md',
     'album/hosting/upload_hints.py, ',
     'album/hosting/upload_hints.py, album/hosting/scenes.py, '),
    ('docs/parts/album-service.md',
     'the checks (`read_document`, `capture_marker`). the series and scene functions (`event_series`, `scene_candidates`, `fit_several`).',
     'the checks (`read_document`, `capture_marker`). `album/hosting/scenes.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_partition`, `scene_model`.'),
    ('docs/flows/series.md',
     'album/hosting/photo_prints.py, ',
     'album/hosting/photo_prints.py, album/hosting/scenes.py, '),
    ('docs/flows/series.md',
     '- `album/hosting/uploads.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_change`, `scene_partition`, `scene_model`, `UploadStore.held`',
     '- `album/hosting/scenes.py`: `find_series`, `event_series`, `group_features`, `fit_several`, `several_probability`, `scene_candidates`, `scene_change`, `scene_partition`, `scene_model`.\n- `album/hosting/uploads.py`: `UploadStore.held`'),
]
