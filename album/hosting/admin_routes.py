"""Every address of the admin page: who may ask, how large a request may be, and which part of the album answers.

`AlbumHandler.admin_request` in shared_edits.py looks here for each request under /api/admin/. It checks the sign-in,
the origin and the size before it calls anything, so a new address needs one line in `TABLE` and no check of its own.
album/test_admin_paths.py lists the same addresses a second time and asks a running album; docs/reference/http-api.md
describes them."""
import contextlib
import re
import sys
from typing import Callable, NamedTuple
from urllib.parse import parse_qs, quote, unquote, urlsplit
if __package__:
    from . import (admin_cookies, auto_name, date_edits, highlights, music, other_faces, photo_shoots, processing, training,
                   trip_places, trip_questions, unreadable_files)
    from .database import now, opened
    from .people_review import UnavailableFace
else:
    import admin_cookies, auto_name, date_edits, highlights, music, other_faces, photo_shoots, processing, training
    import trip_places, trip_questions, unreadable_files
    from database import now, opened
    from people_review import UnavailableFace

ANYBODY, ADMIN, HTTPS, FILE = 'anybody at home', 'an administrator', 'an administrator, only over HTTPS', 'an administrator, a file'
SENT = object()                                     # the function has sent its answer itself, for example a picture
NOT_FOUND = 404, {'error': 'Not found'}
REFRESH = 409, {'refresh': True}


class Call:
    """One request, after all checks."""

    def __init__(self, handler, method, path, payload, token, name):
        self.handler, self.method, self.path, self.payload = handler, method, path, payload
        self.token, self.name, self.parts = token, name, ()
        self.server, self.admin = handler.server, handler.server.admin
        self.uploads = getattr(handler.server, 'uploads', None)
        self.names = getattr(handler.server, 'name_checks', None)

    def query(self, **options):
        return parse_qs(urlsplit(self.handler.path).query, **options)

    def last(self):
        return self.path.rsplit('/', 1)[1]

    def number(self, digits, **options):
        """The offset of a page. It must be there once or not at all."""
        found = self.query(**options).get('offset', ['0'])
        if len(found) != 1 or not re.fullmatch('[0-9]{1,%d}' % digits, found[0]):
            raise ValueError('Invalid request')
        return int(found[0])

    def jpeg(self, image):
        self.handler.send_jpeg(image, 'private, no-store')
        return SENT


class Route(NamedTuple):
    method: str                                     # GET, POST, or ANY: the function looks at the method itself
    address: str                                    # after /api/admin/: {name} is one of PARTS, ** everything that follows
    do: Callable                                    # do(call) -> the answer, or (status, answer[, headers]), or SENT
    kb: int = 4                                     # the largest request
    who: str = ADMIN


PARTS = {'file': '[a-f0-9]{32}', 'photo': '[A-Za-z0-9_-]{1,160}', 'event': '[^/]{1,200}', 'face': '[0-9]{1,19}',
         'highlight': '[a-zA-Z0-9]{16}', 'filter': '[a-z]+', 'topic': '[a-z][a-z0-9-]{0,30}'}


def get(address, do, **more):
    return Route('GET', address, do, **more)


def post(address, do, **more):
    return Route('POST', address, do, **more)


def both(address, do, **more):
    return Route('ANY', address, do, **more)


# Sign-in ----------------------------------------------------------------------------------------------------------

def session(c):
    admin = c.admin
    return {'configured': admin.accounts.configured(), 'authenticated': c.name is not None, 'accounts': bool(admin.accounts.all()),
            'name': c.name or '', **({'setup': True} if admin.setup.open() else {}),
            **({'waiting': admin.inbox(session=True)['total']} if c.name is not None else {})}


def login(c):
    return 200, {'ok': True}, c.handler.login_headers(c.admin.accounts.login(c.payload.get('password'), c.payload.get('name')))


def setup(c):
    return 200, {'ok': True}, c.handler.login_headers(c.admin.setup.sign_up(c.handler, c.payload))


def logout(c):
    signed_in = c.name is not None
    if signed_in:
        c.admin.accounts.logout(c.token)
    return 200, {'ok': True}, admin_cookies.logout_headers(
        c.handler.admin_cookie_name(), c.handler.headers.get('Cookie', ''), c.token if signed_in else '')


# Settings, backup and what runs in the background -----------------------------------------------------------------

def ready(c):
    only = c.query().get('point', [''])[0]
    if only and only != 'secure':
        raise ValueError('Invalid request')
    return c.admin.readiness('done' if c.handler.secure_request() else 'needs', only or None)


def overview(c):
    answer = unreadable_files.route(c.admin, c.method, c.path, c.payload)
    return NOT_FOUND if answer is None else answer


def progress(c):
    uploads = getattr(c.admin.store, 'uploads', None)
    with contextlib.closing(c.admin.store.connect()) as db, db:
        db.execute('BEGIN')
        result = processing.progress(db, getattr(uploads, 'processing_handlers', {}))
    if getattr(uploads, 'processing_error', False):
        result['retrying'] = True
    return result


def retry(c):
    with contextlib.closing(c.admin.store.connect()) as db, db:
        try:
            return processing.retry(db, c.admin.actor.name, c.payload)
        except FileExistsError:
            return REFRESH


def scan(name):
    def run(c):
        job = getattr(c.admin, name)
        if c.method == 'POST':
            job.change(c.payload)
        return job.state()
    return run


def turns(c):
    work, action = c.admin.turns, c.payload.get('action')
    if c.method == 'GET':
        return work.state(c.number(9, keep_blank_values=True))
    if action == 'save':
        return work.save(c.payload)
    if action == 'save-many':
        return work.save_many(c.payload.get('changes'))
    if action not in ('start', 'stop'):
        raise ValueError('Invalid request')
    work.start() if action == 'start' else work.stop()
    return work.state()


# The family and the import apps -----------------------------------------------------------------------------------

def members(c):
    result = c.admin.members()
    if c.names and (pending := c.names.pending()):
        result['suggestions'] = pending
    return result


def apps(c):
    port = getattr(c.server, 'apps', None)
    return port.request(c.method, c.path, c.payload) if port else NOT_FOUND


def suggestions(c):
    if not c.names:
        return NOT_FOUND
    try:
        return c.names.pending(c.payload)
    except FileExistsError:
        return REFRESH


def import_members(c):
    if not c.names:
        return NOT_FOUND
    try:
        return c.names.add_members(c.payload)
    except FileExistsError:
        return REFRESH


def name_checks(c):
    if not c.names:
        return NOT_FOUND
    try:
        return c.names.preview(c.token, c.payload) if c.last() == 'preview' else c.names.change(c.token, c.last(), c.payload)
    except PermissionError:
        return 401, {'error': 'Sign-in needed: enter the administrator password'}
    except (ValueError, TypeError):
        return 400, {'error': 'Invalid request'}


def imports(c):
    query = c.query(keep_blank_values=True)
    if 'limit' not in query and 'offset' not in query:
        return c.admin.import_history()
    numbers = query.get('limit', ['']), query.get('offset', ['0'])
    if not all(len(n) == 1 and n[0].isascii() and n[0].isdigit() for n in numbers):
        raise ValueError('Invalid request')
    limit, offset = (int(n[0]) for n in numbers)
    if not 1 <= limit <= 200:
        raise ValueError('Invalid request')
    return c.admin.import_history(limit, offset)


def imports_progress(c):
    with opened(c.admin.store.db, timeout=10) as db:
        db.execute('BEGIN')
        result = {'background': c.uploads.dispatch.recent(db) if c.uploads else []}
        if c.uploads:
            result['processing'] = c.uploads.dispatch.processing_status(db, c.uploads)
    return result


def dispatch(c):
    if not c.uploads:
        raise ValueError('Uploaded photos are unavailable')
    try:
        return c.uploads.dispatch.resolve_blocked(c.admin, c.uploads, c.payload)
    except FileExistsError:
        return 409, {'error': 'The blocked imports changed. Refresh the page and try again.'}


def batches(c):
    return {'batches': c.uploads.list_batches(unfinished=True)} if c.uploads else NOT_FOUND


def discard(c):
    return c.uploads.discard(c.parts[0], admin=True) if c.uploads else NOT_FOUND


# People and pets --------------------------------------------------------------------------------------------------

def people(c):
    query = c.query()
    offset = query.get('offset', ['0'])[0]
    if not offset.isascii() or not offset.isdigit() or len(offset) > 8:
        raise ValueError('Invalid request')
    return c.admin.people.state(query.get('view', ['next'])[0], query.get('person', [''])[0], int(offset))


def people_decide(c):
    try:
        return c.admin.people.change(c.payload)
    except UnavailableFace as e:
        return 409, {'unavailableFace': str(e)}


def face(c):
    body, handler = c.admin.people.picture(int(c.parts[0]), c.parts[1] == 'picture'), c.handler
    handler.send_response(200)
    for name, value in (('Content-Type', 'image/jpeg'), ('Content-Length', str(len(body))), ('Cache-Control', 'private, no-store'),
                        ('X-Robots-Tag', 'noindex, nofollow'), ('X-Content-Type-Options', 'nosniff')):
        handler.send_header(name, value)
    handler.end_headers()
    handler._write_body(body)
    return SENT


def names_shown(c):
    action, query = c.parts[0] if c.parts else '', c.query(keep_blank_values=True)
    member, offset = query.get('member', [''])[0], c.number(9, keep_blank_values=True)
    if len(query.get('member', [])) > 1 or 'offset' in query and action != 'added' and (action or not member):
        raise ValueError('Invalid request')
    return auto_name.request(c.admin, action, member, offset=offset)


def people_videos(c):
    try:
        from . import video_people
    except ImportError:
        import video_people
    return video_people.request(c.admin, c.payload)


def pets(c):
    try:
        from . import pet_review
    except ImportError:
        import pet_review
    change = c.method == 'POST'
    with contextlib.ExitStack() as stack:
        for guard in (c.admin.import_review_lock, c.admin.people.lock) if change else ():
            stack.enter_context(guard)
        with opened(c.admin.store.db, timeout=10) as db:
            return pet_review.review(c.admin, db, c.payload if change else None, now())


def pets_scan(c):
    try:
        from . import pet_review
    except ImportError:
        import pet_review
    with c.admin.lock:
        if not hasattr(c.admin, 'pet_scan'):
            c.admin.pet_scan = pet_review.Backfill(c.admin)
    return c.admin.pet_scan.request(c.payload if c.method == 'POST' else None)


def results(c):
    try:
        from . import recognition_results as found
    except ImportError:
        import recognition_results as found
    if c.method == 'POST':
        # The same guards as People and Pets decisions: no checkpoint or index swap in between.
        with c.admin.import_review_lock, c.admin.people.lock:
            return (found.not_this(c.admin, c.parts[0], c.payload, now()) if c.parts
                    else found.undo(c.admin, c.payload, now()))
    query = c.query(keep_blank_values=True)
    if not c.parts:
        return found.results(c.admin, (query.get('kind') or ['people'])[0])
    offset, limit = (query.get('offset') or ['0'])[0], (query.get('limit') or ['48'])[0]
    if not re.fullmatch('[0-9]{1,9}', offset) or not re.fullmatch('[0-9]{1,3}', limit):
        raise ValueError('Invalid page')
    return found.detail(c.admin, c.parts[0], (query.get('view') or ['confirmed'])[0], int(offset), int(limit))


# What waits for an answer -----------------------------------------------------------------------------------------

def held(c):
    query = c.query()
    offset, limit = query.get('offset', ['0'])[0], query.get('limit', [''])[0]
    return c.admin.held_list(int(offset) if offset.isdigit() and len(offset) < 7 else 0,
                             **({'limit': int(limit)} if limit in ('24', '48', '96') else {}),
                             category=query.get('category', ['all'])[0])


def filters(c):
    """The training of the filters. `training.request` checks the name of the filter and what is asked of it."""
    decision = c.method == 'POST' and c.path.endswith(('/answer', '/restore', '/undo', '/return', '/audit', '/toggle'))
    # A rebuild can commit twice per photo. Reserve the interval from the catalogue snapshot through commit, in the same
    # order as review_decide. Previews and sampling new cards do not need this priority.
    with c.admin.import_review_lock if decision else contextlib.nullcontext(), opened(c.admin.store.db, timeout=10) as db:
        return training.request(c.admin, db, '/'.join(c.path.split('/')[4:]), c.method == 'POST', c.payload)


def filters_hidden(c):
    with opened(c.admin.store.db, timeout=10) as db:
        return training.filter_holds.page(c.admin, db, c.query())


def filters_photo(c):
    with opened(c.admin.store.db, timeout=10) as db:
        return c.jpeg(training.preview(c.admin, db, c.parts[0]))


def dates(c):
    with opened(c.admin.store.db, timeout=10) as db:
        return date_edits.change(c.admin, db, 'get' if c.method == 'GET' else c.last(), c.payload, now())


def covers(c):
    change = c.method == 'POST'
    offset = c.payload.get('offset', 0) if change else c.query().get('offset', ['0'])[0]
    if not re.fullmatch('[0-9]{1,7}', str(offset)):
        raise ValueError('Invalid request')
    return c.admin.cover_review(c.payload if change else None, int(offset))


def series_of_event(c):
    query, wider = c.query(), c.query().get('match') == ['wider']
    if c.method == 'GET':
        return c.admin.event_series_list(c.parts[0], query.get('focus', [''])[0], wider=wider)
    return c.admin.event_series_change(c.parts[0], c.payload, undo=c.parts[1] == 'undo', wider=wider)


def series_wider(c):
    query = c.query()
    return c.admin.album_series_list(query.get('focus', [''])[0], refresh=query.get('refresh') == ['1'])


def series_wider_change(c):
    return c.admin.event_series_change(c.payload.get('event'), c.payload, undo=c.last() == 'undo', wider=True, album=True)


def stacks(c):
    query = c.query()
    offset = query.get('offset', ['0'])[0]
    return c.admin.stack_list(int(offset) if offset.isdigit() and len(offset) < 7 else 0, query.get('focus', [''])[0])


# Events, trips and homes ------------------------------------------------------------------------------------------

def places(c):
    """Type a place instead of coordinates: names come from the gazetteer that ships with the album."""
    country = (lambda lat, lon: c.uploads.country({'lat': lat, 'lon': lon})) if c.uploads else (lambda lat, lon: '')
    return {'places': trip_places.search(c.query().get('q', [''])[0][:80], country)}


def event_action(c):
    if not c.uploads:
        return 404, {'error': 'Merging needs the home album service'}
    return photo_shoots.event_action(c.uploads, c.admin, c.method, unquote(c.parts[0]), c.parts[1], c.payload, now())


def event(c):
    """Only a signed-in administrator edits events from the album page: title, place, notes, removed photos."""
    answer = c.server.store.save(unquote(c.parts[0]), c.payload, allow_separate=True)
    return {k: answer[k] for k in ('ok', 'id', 'deleted', 'revision', 'updatedAt')} if answer.get('deleted') else answer


def trips(c):
    with opened(c.admin.store.db, timeout=10) as db:
        return trip_questions.questions(c.admin, db, c.number(9, keep_blank_values=True),
                                        c.query(keep_blank_values=True).get('count') == ['1'])


def trips_change(c):
    with c.admin.import_review_lock, opened(c.admin.store.db, timeout=10) as db:
        try:
            return trip_questions.decide(c.admin, db, c.last(), c.payload, now())
        except (FileExistsError, ValueError) as e:
            # The service journal shows why an answer was refused. Reasons only: never names, photos or places.
            print(f'Trip answer refused ({type(e).__name__}): {e}'[:240], file=sys.stderr, flush=True)
            raise


def trip_names(c):
    guard = c.admin.import_review_lock if c.last() != 'preview' else contextlib.nullcontext()
    with guard, opened(c.admin.store.db, timeout=10) as db:
        return trip_places.rename(c.admin, db, c.last(), c.payload, now())


def homes(c):
    return SENT if trip_questions.route(c.handler, c.admin, c.method, c.path, c.payload, c.handler.ROBOTS, opened, now()) else NOT_FOUND


# Highlights, music and videos -------------------------------------------------------------------------------------

def highlight(c):
    try:
        return highlights.request(c.admin, c.method, c.path.split('/')[4:], c.payload, c.query(keep_blank_values=True))
    except highlights.Stale as e:
        return 409, {'error': str(e), 'highlight': e.current}
    except highlights._video().Busy as e:
        return 409, {'error': str(e), 'busy': e.ident}


def highlight_video(c):
    file, name = highlights._video().video_file(c.admin, c.parts[0], False)
    c.handler.stream_file(file, 'video/mp4', 'private, no-store', headers=c.handler.ROBOTS + [
        ('Content-Disposition', f"attachment; filename=\"highlight.mp4\"; filename*=UTF-8''{quote(name)}")])
    return SENT


def track(c):
    result = music.request(c.admin.store, c.method, c.parts[0] if c.parts else None, c.last() == 'delete', c.payload)
    return (409 if 'usedBy' in result else 200), result


def track_audio(c):
    if c.method != 'GET':
        raise LookupError('Track not found')
    music.stream(c.handler, c.parts[0])
    return SENT


def videos(c):
    try:
        from . import video_review
    except ImportError:
        import video_review
    video_review.route(c.handler, c.admin, c.method, c.path, c.payload, c.handler.ROBOTS)
    return SENT


# Pictures ---------------------------------------------------------------------------------------------------------

def held_picture(c):
    if not c.uploads:
        return NOT_FOUND
    c.admin.previews.send(c.token, c.parts[0], lambda: c.handler.send_upload(*c.parts, admin=True, held=True))
    return SENT


def upload_picture(c):
    if not c.uploads:
        return NOT_FOUND
    c.handler.send_upload(*c.parts, admin=True)
    return SENT


def upload_play(c):
    if not c.uploads:
        return NOT_FOUND
    c.uploads.videos.play(c.handler, c.parts[0], admin=True)
    return SENT


TABLE = (
    get('session', session, who=ANYBODY),
    post('login', login, who=ANYBODY),
    post('setup', setup, who=ANYBODY),
    post('logout', logout, who=ANYBODY),

    get('settings', lambda c: c.admin.settings()),
    post('settings', lambda c: c.admin.save_settings(c.payload)),
    post('settings/reset', lambda c: c.admin.reset_settings()),
    get('ready', ready),
    get('optional-tools', lambda c: c.admin.optional_tools()),
    get('accounts', lambda c: c.admin.accounts.account_list()),
    post('accounts/add', lambda c: c.admin.accounts.add_account(*map(c.payload.get, ('name', 'password', 'current')))),
    post('accounts/password', lambda c: c.admin.accounts.change_password(c.payload.get('current'), c.payload.get('password'), c.token)),
    post('accounts/remove', lambda c: c.admin.accounts.remove_account(c.payload.get('name'), c.payload.get('current'))),
    get('backup', lambda c: c.admin.backup_status()),
    post('backup', lambda c: c.admin.backup_set(c.payload)),
    post('backup/run', lambda c: c.admin.backup_run(c.payload)),
    post('backup/other-copy', overview),
    get('processing', progress),
    post('processing/retry', retry),
    both('privacy-scan', scan('privacy_scan')),
    both('document-scan', scan('document_scan')),
    both('turns', turns, kb=512),
    get('photo-counts', lambda c: c.admin.photo_counts()),
    both('tell-us', overview),
    get('unreadable', overview),
    post('unreadable/done', overview),

    get('members', members),
    post('members', lambda c: c.admin.save_members(c.payload.get('members'), c.payload.get('revision')), kb=32),
    both('grown-up', overview),
    get('import/people', apps),
    post('import/people/(?:code|code/cancel|confirm|disconnect)', apps),
    post('import/suggestions', suggestions, kb=32),
    post('import/members', import_members, kb=32, who=HTTPS),
    post('import/update/(?:preview|apply)', name_checks, kb=2048, who=HTTPS),
    post('import/update/(?:undo|history)', name_checks, who=HTTPS),
    get('imports', imports),
    get('imports/progress', imports_progress),
    post('imports/dispatch', dispatch),
    post('imports/(preview|hide|undo)', lambda c: c.admin.change_import(c.parts[0], c.payload)),
    get('uploads/batches', batches),
    post('uploads/batches/{file}/discard', discard),

    get('people', people),
    post('people/decide', people_decide),
    post('people/relative', lambda c: c.admin.add_relative(c.payload)),
    get('people/{face}/(crop|picture)', face),
    get('people/other-faces', lambda c: other_faces.page(c.admin, c.query())),
    post('people/other-faces/decide', lambda c: other_faces.decide(c.admin, c.payload)),
    both('people/videos', people_videos),
    get('people/auto-name', names_shown),
    get('people/auto-name/(check|forget|added)', names_shown),
    post('people/auto-name/(audit|toggle|check|remove|label|forget|recover|added|back|seen)',
         lambda c: auto_name.request(c.admin, c.parts[0], c.payload.get('member'), c.payload)),
    both('pets', pets, kb=32),
    both('pets/scan', pets_scan),
    get('recognition/results', results),
    get('recognition/results/{topic}', results),
    post('recognition/results/undo', results),
    post('recognition/results/{topic}/not', results),

    get('inbox', lambda c: c.admin.inbox()),
    get('hidden', lambda c: c.admin.listing()),
    get('review', lambda c: c.admin.review()),
    post('review/decide', lambda c: c.admin.review_decide(*map(c.payload.get, ('kind', 'photos', 'action', 'scans'))), kb=128),
    get('held', held),
    post('held/add', lambda c: c.admin.held_add(*map(c.payload.get, ('photo', 'members', 'privacyChecked', 'date', 'suggested')))),
    post('held/add-many', lambda c: c.admin.held_add_many(c.payload, c.token), kb=192),
    post('held/confirm', lambda c: c.admin.held_confirm(c.token, c.payload)),
    post('held/decide', lambda c: c.admin.held_decide(*map(c.payload.get, ('action', 'photos', 'ticket'))), kb=32),
    post('held/name-old', lambda c: c.admin.name_old_photos(c.payload)),
    post('held/resume-cleared', lambda c: c.admin.resume_cleared(c.payload)),
    post('held/undo', lambda c: c.admin.held_undo(c.payload.get('batch'))),
    get('training', filters),
    get('training/hidden', filters_hidden),
    post('training/hidden/return', filters),
    get('training/photo/{photo}/preview', filters_photo),
    get('training/{filter}/(?:round|runs)', filters),
    post('training/{filter}/(?:answer|back|more|audit|toggle|restore)', filters),
    post('training/{filter}/runs/[1-9][0-9]{0,17}/undo', filters),
    get('dates', dates),
    post('dates/(?:preview|apply|undo)', dates),
    both('event-covers', covers),
    get('event-series/{photo}', series_of_event),
    post('event-series/{photo}/(decide|undo)', series_of_event),
    get('series', lambda c: c.admin.series_list()),
    post('series/scan', lambda c: c.admin.series_scan()),
    post('series/decide', lambda c: c.admin.series_decide(*map(c.payload.get, ('series', 'keep', 'skip')))),
    get('series/wider', series_wider),
    post('series/wider/(?:decide|undo)', series_wider_change),
    get('stacks', stacks),
    get('stacks/compact', lambda c: c.admin.scene_progress),
    post('stacks/compact', lambda c: c.admin.scene_start()),
    post('stacks/run', lambda c: c.admin.stack_run(c.payload.get('batch') or '')),
    post('stacks/decide', lambda c: c.admin.stack_decide(c.payload.get('stack'), c.payload.get('action'))),
    post('stacks/cover', lambda c: c.admin.stack_cover(c.payload.get('stack'), c.payload.get('photo'))),
    post('stacks/undo', lambda c: c.admin.stack_undo(c.payload.get('batch'))),

    get('places', places),
    both('events/{event}/(nearby|merge|separate|move-out)', event_action, kb=128),
    post('events/**', event, kb=128),
    get('homes', homes),
    post('homes/(?:preview|apply)', homes, kb=512),
    post('homes/place', homes, kb=64),
    post('homes/(?:undo|dismiss-short)', homes),
    get('homes/questions', trips),
    post('homes/questions/(?:apply|undo)', trips_change),
    post('homes/names/(?:preview|apply|undo)', trip_names),

    both('highlights', highlight, kb=64),
    get('highlights/options', highlight, kb=64),
    get('highlights/([a-f0-9]{16})/video', highlight_video, kb=64),
    both('highlights/{highlight}', highlight, kb=64),
    get('highlights/{highlight}/(?:alternatives|video)', highlight, kb=64),
    post('highlights/{highlight}/(?:build|items|approve|unpublish|undo|discard|delete|render|render/stop|render/delete)', highlight, kb=64),
    post('music', lambda c: music.upload(c.admin.store, c.handler), who=FILE),
    get('music', track),
    both('music/{file}', track),
    both('music/{file}/audio', track_audio),
    both('music/{file}/delete', track),
    get('videos/held', videos),
    both('videos/(?:group|names)', videos),
    post('videos/(?:decide|keep-out)', videos),
    get('videos/{file}/(?:frame|date)', videos),

    get('media/{photo}/(full|preview|thumb)', lambda c: c.jpeg(c.admin.media(*c.parts))),
    get('held-media/{file}/(full|preview|thumb|print)', held_picture),
    get('upload-media/{file}/(full|preview|thumb|print)', upload_picture),
    get('upload-media/{file}/play', upload_play),
    get('album-deletions', lambda c: (200, c.admin.album_deletions(), [('Content-Disposition', 'attachment; filename="album-deletions.json"')])),
    post('restore', lambda c: c.admin.restore(c.payload.get('photo'))),
    post('restore-many', lambda c: c.admin.restore_many(c.payload.get('photos')), kb=128),
    post('restore-event', lambda c: c.admin.restore_event(c.payload.get('event'), c.payload.get('confirm'))),
    post('restore-removed-event', lambda c: c.admin.restore_removed_event(c.payload.get('event'), c.payload.get('confirm'))),
    post('delete', lambda c: c.admin.delete(c.payload.get('photo'), c.payload.get('confirm'))),
    post('delete-many', lambda c: c.admin.delete_many(c.payload.get('photos'), c.payload.get('confirm')), kb=128),
)


def pattern(address):
    """The regular expression of an address of TABLE."""
    return re.sub(r'\{([a-z]+)\}', lambda m: f'({PARTS[m[1]]})', address).replace('**', '(.*)')


READY = tuple((re.compile('/api/admin/' + pattern(route.address)), route) for route in TABLE)


def matching(path):
    """[(route, its parts)] of the lines with this address, whatever their method."""
    return [(route, found.groups()) for expression, route in READY if (found := expression.fullmatch(path))]
