"""A connected computer asks whether photos without names show the family (docs/plans/preview-6-people-contract.md, section 10).

The copies stay in memory: people_look.py passes them on to the face reader. No answer is kept and none is written to a log."""
from contextlib import closing, contextmanager, suppress
import json
import sqlite3
import threading
import time

if __package__:
    from . import people_look, processing
    from .people_input import month
else:
    import people_look
    import processing
    from people_input import month

ROUTE = '/api/import/look'
FIELDS = {'albumId', 'generation', 'members', 'keepOut', 'minimum', 'pictures'}
HEAD = 16384
DAY = 10_000            # copies of one computer in 24 hours, so that nobody can try faces for long
SOON, BROKEN = 10, 60   # seconds until the app may ask again
SLOT = 2                # seconds to wait for a brief idle check on model_slot
IDLE_TIMEOUT = 10       # seconds without a single byte before dropping a silent computer
BODY_TIMEOUT = 120      # seconds in all for reading one request body (up to 16 MB on slow Wi-Fi)


@contextmanager
def _body_deadline(request, total, idle):
    raw_io = getattr(request, '_raw_io', None)
    deadline = time.monotonic() + total
    prev_deadline = getattr(raw_io, 'deadline', None) if raw_io is not None else None
    prev_step = getattr(raw_io, 'step_timeout', None) if raw_io is not None else None
    if raw_io is not None:
        raw_io.deadline = min(prev_deadline, deadline) if prev_deadline is not None else deadline
        raw_io.step_timeout = min(prev_step, idle) if prev_step is not None else idle
    else:
        with suppress(OSError, AttributeError):
            request.connection.settimeout(min(total, idle))
    try:
        yield
    finally:
        if raw_io is not None:
            raw_io.deadline = prev_deadline
            raw_io.step_timeout = prev_step
        if prev_deadline is None:
            with suppress(OSError, AttributeError):
                request.connection.settimeout(getattr(request, '_io_timeout', 30))


class Problem(Exception):
    def __init__(self, status, wait=0, **answer):
        # The apps read `wait`. The header says the same to a proxy.
        self.status, self.answer, self.headers = status, {**answer, **({'wait': wait} if wait else {})}, (('Retry-After', str(wait)),) if wait else ()


class Looks:
    def __init__(self, codes):
        self.codes, self.admin, self.store = codes, codes.admin, codes.store
        self.turn, self.lock = threading.Lock(), threading.Lock()
        self.asked = {}         # {connection: {hour: copies}}
        self.found = None, {}

    @property
    def uploads(self):
        return getattr(self.codes.port.album, 'uploads', None)

    def reader(self):
        uploads = self.uploads
        if not uploads or not uploads.screening or getattr(self.store, 'recognition_block', None):
            return None
        return getattr(uploads.processing_handlers.get('faces'), 'reader', None)

    def known(self):
        """`people_look.faces`, read again only after a change. It goes through all photos, so with 20,000 of them it took a
        tenth of the time of a question. Only places in pictures are kept here, never a face print."""
        with closing(self.store.connect()) as db:
            key = db.execute('SELECT revision,active FROM people_generation').fetchone()
        if self.found[0] != key:
            self.found = key, people_look.faces(self.admin)
        return self.found[1]

    def left(self, connection):
        with self.lock:
            return DAY - sum(self.hours(connection).values())

    def hours(self, connection):
        now = int(time.monotonic() // 3600)
        kept = {hour: n for hour, n in self.asked.get(connection, {}).items() if now - hour < 24 and n}
        self.asked[connection] = kept
        return kept

    def count(self, connection, number):
        with self.lock:
            hours, now = self.hours(connection), time.monotonic()
            if sum(hours.values()) + number > DAY:
                raise Problem(429, int((min(hours) + 24) * 3600 - now) + 1 if hours else 3600,
                              code='limit', error='This computer has asked about enough photos for today')
            hour = int(now // 3600)
            hours[hour] = hours.get(hour, 0) + number
            return hour

    def give_back(self, connection, hour, number):
        with self.lock:
            hours = self.asked.get(connection, {})
            if hour in hours:
                hours[hour] -= number

    def state(self, connection):
        members = sorted(people_look.learned(self.known())) if self.reader() else []
        return {'members': members, 'left': self.left(connection)}

    def busy(self):
        """New photos go first, and everything that is still to be read from them."""
        if not self.uploads.available or self.uploads.videos.photos_wait():
            return True
        with closing(self.uploads.connect()) as db:
            return bool(db.execute("""SELECT 1 FROM processing_job WHERE module IN ('documents','nudity','faces')
                AND (state='working' OR state='queued' AND coalesce(resume_after,0)<=?) LIMIT 1""", (time.time(),)).fetchone())

    def stopped(self):
        return self.uploads.stop.is_set() or self.uploads.videos.photos_wait()

    def question(self, data):
        """(the JSON, the copies) of a request. ValueError for anything that is not in the contract."""
        line, mark, _ = data[:HEAD + 1].partition(b'\n')
        if not mark:
            raise ValueError('Invalid request')
        body, at = json.loads(line), len(line) + 1
        if not isinstance(body, dict) or set(body) != FIELDS or type(body['generation']) is not int or type(body['minimum']) is not int:
            raise ValueError('Invalid request')
        for key in ('members', 'keepOut'):
            if not isinstance(body[key], list) or len(body[key]) > 200 or not all(isinstance(m, str) for m in body[key]):
                raise ValueError('Invalid request')
        pictures = body['pictures']
        if body['minimum'] not in (1, 2) or not body['members'] or not isinstance(pictures, list) or not 0 < len(pictures) <= people_look.PICTURES:
            raise ValueError('Invalid request')
        copies = []
        for item in pictures:
            if not isinstance(item, dict) or set(item) != {'bytes', 'date', 'guess'} or type(item['guess']) is not bool:
                raise ValueError('Invalid request')
            size, date = item['bytes'], item['date']
            if type(size) is not int or not 0 < size <= people_look.BYTES:
                raise ValueError('Invalid request')
            if date is not None and (not isinstance(date, str) or len(date) != 10 or month(date) is None):
                raise ValueError('Invalid request')
            copies.append((data[at:at + size], date, item['guess']))
            at += size
        if at != len(data):
            raise ValueError('Invalid request')
        return body, copies

    def check(self, body):
        with closing(self.store.connect()) as db:
            scope, people = self.codes.scope(db), set(self.codes.people(db))
        if scope != (body['albumId'], body['generation']) or not people.issuperset(body['members'] + body['keepOut']):
            raise Problem(409, refresh=True)

    def ask(self, connection, data):
        body, copies = self.question(data)
        self.check(body)
        reader = self.reader()
        if not reader or not people_look.learned(self.known()) & set(body['members']):
            raise Problem(409, code='learning', error='The album does not know these people well enough yet')
        busy = Problem(503, SOON, code='busy', error='The album is busy with new photos. Try again')
        if self.busy() or not self.uploads.model_slot.acquire(timeout=SLOT):
            raise busy
        try:
            if self.busy():
                raise busy
            hour = self.count(connection, len(copies))
            try:
                processing.release_screening(self.uploads)
                answers = people_look.ask(self.admin, reader, copies, wanted=body['members'], keep_out=body['keepOut'], need=body['minimum'],
                                          stopped=self.stopped, found=self.known())
            except BaseException as error:
                self.give_back(connection, hour, len(copies))
                if isinstance(error, InterruptedError):
                    raise busy from None
                if isinstance(error, LookupError):
                    raise Problem(409, code='learning', error='The album does not know these people well enough yet') from None
                if isinstance(error, RuntimeError):
                    raise Problem(503, BROKEN, code='reader', error='The face reader could not answer') from None
                raise
        finally:
            self.uploads.model_slot.release()
        return {'answers': answers, 'left': self.left(connection)}

    def request(self, request):
        """GET and POST. `request`: the handler, after the checks of the album and of the key."""
        if not request.sending:
            return request.reply(401, {'code': 'key', 'error': 'Only a connected computer can ask this'})
        connection = request.sending['id']
        try:
            if request.command != 'POST':
                return request.reply(200, self.state(connection))
            if request.headers.get('Content-Type', '').split(';')[0] != 'application/octet-stream':
                return request.reply(415, {'error': 'application/octet-stream required'})
            size = int(request.headers.get('Content-Length', '0'))
            if not 0 < size <= HEAD + people_look.PICTURES * people_look.BYTES:
                raise ValueError('Invalid request size')
            if not self.turn.acquire(blocking=False):       # one question at a time, so that few copies are in memory
                with _body_deadline(request, BODY_TIMEOUT, IDLE_TIMEOUT):
                    while size > 0 and (part := request._read_body(min(size, 65536))):
                        size -= len(part)
                raise Problem(503, SOON, code='busy', error='The album answers another computer. Try again')
            try:
                with _body_deadline(request, BODY_TIMEOUT, IDLE_TIMEOUT):
                    data = request._read_body(size)
                answer = 200, self.ask(connection, data), ()
            finally:
                self.turn.release()
        except Problem as problem:
            answer = problem.status, problem.answer, problem.headers
        except (ValueError, TypeError):
            answer = 400, {'error': 'Invalid request'}, ()
        except sqlite3.Error:
            busy = Problem(503, SOON, code='busy', error='The album is busy. Try again')
            answer = busy.status, busy.answer, busy.headers
        return request.reply(*answer)
