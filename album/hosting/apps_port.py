"""The encrypted port for the import apps (docs/plans/preview-6-people-contract.md, section 1).

A code or a key never travels over plain HTTP. An album at home that has no HTTPS gets a second port for them. It opens
with the first code an administrator makes, and at each start while a code waits or a computer is connected. It is a second listener of
the same album: each request goes through the album's own checks, and only two groups of routes answer here.
"""
import contextlib
import errno
import json
import os
import socket
import sqlite3
import threading
import time
from contextlib import closing
from urllib.parse import urlsplit

if __package__:
    from . import import_codes, import_connect, import_history, import_look, own_certificate
    from .shared_edits import AlbumHTTPServer, now
else:
    import import_codes, import_connect, import_history, import_look, own_certificate
    from shared_edits import AlbumHTTPServer, now

FIRST, LAST = 8780, 8799
ROUTES = '/api/import/', '/api/uploads/'
TAKEN = {errno.EADDRINUSE, errno.EACCES, 10048, 10013}
OPEN = '/api/import/info', '/api/import/connect'       # no key belongs to these
LOOK_AGAIN = 60
UNREAD = 1 << 20
UNAUTH_TIMEOUT = 5.0    # seconds for a whole request from a caller without a key


class AppsServer(AlbumHTTPServer):
    """Everything but the socket belongs to the album's own server."""
    allow_reuse_address = os.name != 'nt'

    def __init__(self, album, address, context, tick):
        self.album, self.home_tls, self.tick, self.handlers = album, context, tick, {}
        self.looked = time.monotonic()
        super().__init__(address, None)

    def __getattr__(self, name):
        if name == 'album':         # not there yet
            raise AttributeError(name)
        return getattr(self.album, name)

    @property
    def daemon_threads(self):       # the service waits for running uploads before it copies the album
        return self.album.daemon_threads

    def server_bind(self):
        if os.name == 'nt':         # elsewhere a second program cannot take a port in use; Windows has to be asked
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def finish_request(self, request, client_address):
        # The handler of the album as it is now: the service puts its own in front, which refuses during an update.
        base = self.album.RequestHandlerClass
        if base not in self.handlers:
            self.handlers[base] = handler(base)
        self.handlers[base](request, client_address, self)

    def service_actions(self):
        if time.monotonic() - self.looked >= LOOK_AGAIN:
            self.looked = time.monotonic()
            threading.Thread(target=self.tick, daemon=True).start()     # it may close this server and wait for this loop


def handler(base):
    class Apps(base):
        @property
        def header_timeout(self):
            return UNAUTH_TIMEOUT

        def parse_request(self):
            self._req_start = time.monotonic()
            return super().parse_request()

        def _cap_unauth(self):
            raw_io = getattr(self, '_raw_io', None)
            if raw_io is not None:
                limit = getattr(self, '_req_start', time.monotonic()) + UNAUTH_TIMEOUT
                raw_io.deadline = min(raw_io.deadline, limit) if raw_io.deadline is not None else limit

        def allowed(self):
            if not urlsplit(self.path).path.startswith(ROUTES):
                self._cap_unauth()
                self.reply(404, {'error': 'Not found'})
                return False
            ok = super().allowed()
            if not ok or not getattr(self, 'sending', None):
                self._cap_unauth()
            return ok

        def admin_request(self, method, path):
            return self.reply(404, {'error': 'Not found'})

        def finish(self):
            # A connection that closes with an unread body can take the answer with it. The app has to see a refusal.
            left = min(max(getattr(self, '_body_left', 0), 0), UNREAD)
            if left:
                raw_io = getattr(self, '_raw_io', None)
                prev = getattr(raw_io, 'deadline', None) if raw_io is not None else None
                deadline = min(prev, time.monotonic() + 2) if prev is not None else time.monotonic() + 2
                with contextlib.suppress(OSError):
                    while left:
                        rem = deadline - time.monotonic()
                        if rem <= 0:
                            break
                        self.connection.settimeout(rem)
                        part = self.rfile.read1(min(left, 65536))
                        if not part:
                            break
                        left -= len(part)
            super().finish()
    return Apps


class AppsPort:
    """`needed`: codes travel over this port, because the album itself answers over plain HTTP. `port`: the one that must be
    used, None for the first free one. `missing`: Docker does not publish a port for the apps."""

    def __init__(self, server, bind, *, needed, port=None, missing=False):
        self.album, self.bind, self.needed, self.fixed, self.missing = server, bind, needed, port, missing
        self.store = server.store
        self.path = str(server.store.db) + '.apps-port.pem'
        self.lock = threading.RLock()
        self.listener = self.thread = None
        self.fingerprint = ''
        self.problem = ''           # why it could not open: 'compose', 'port' or 'certificate'
        self.closed = False
        self.codes = import_codes.Codes(server.admin, self)
        self.request = self.codes.request
        self.looks = import_look.Looks(self.codes)
        server.name_checks.people = self.info
        save = server.admin._save_members

        def saved(*args):
            before = self.store.site_settings()['members']
            answer = save(*args)
            with contextlib.suppress(sqlite3.Error):        # the list is saved; the next look at the list cleans up
                self.codes.family(before)
            return answer
        server.admin._save_members = saved
        close = server.server_close
        server.server_close = lambda: (self.close(), close())

    @property
    def port(self):
        return self.listener.server_port if self.listener else None

    def start(self):
        """Called when the album begins to answer. A problem here never stops the album."""
        with self.lock:
            try:
                if self.needed and not self.fingerprint:
                    # Known before anything opens. Without a certificate all that was made for one is lost, as after a restore.
                    with contextlib.suppress(OSError):
                        self.fingerprint = (own_certificate.load(self.path) or (None, 'none'))[1]
                if self.needed and self.codes.needed() and self.open():
                    self.settle()
            except sqlite3.Error:
                self.problem = 'certificate'

    def open(self):
        """True when codes can travel safely now. Otherwise `problem` says why not."""
        with self.lock:
            self.problem = ''
            if not self.needed or self.listener:
                return True
            if self.missing or self.closed:
                self.problem = 'compose' if self.missing else 'port'
                return False
            try:
                context, self.fingerprint, _ = own_certificate.prepare(self.path)
            except (OSError, ValueError):       # ssl.SSLError is an OSError
                self.problem = 'certificate'
                return False
            for port in self.choices():
                try:
                    self.listener = AppsServer(self.album, (self.bind, port), context, self.settle)
                    break
                except OSError as error:
                    if error.errno not in TAKEN and getattr(error, 'winerror', None) not in TAKEN:
                        break
            if not self.listener:
                self.problem = 'port'
                return False
            self.thread = threading.Thread(target=self.listener.serve_forever, daemon=True)
            self.thread.start()
            self.keep(self.port)
            return True

    def choices(self):
        if self.fixed is not None:
            return [self.fixed]
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT value FROM settings WHERE key='import.port'").fetchone()
        try:
            last = json.loads(row[0]) if row else None
        except ValueError:
            last = None
        ports = [last] if type(last) is int and 1024 <= last <= 65535 else []
        return [port for port in dict.fromkeys([*ports, *range(FIRST, LAST + 1)]) if port != self.album.server_port]

    def keep(self, port):
        if self.fixed is None:
            with self.store.lock, closing(self.store.connect()) as db, db:
                db.execute("INSERT OR REPLACE INTO settings VALUES('import.port',?,?)", (json.dumps(port), now()))

    def settle(self):
        """Close when no code and no computer is left."""
        with self.lock:
            if self.listener:
                try:
                    needed = self.codes.needed()
                except sqlite3.Error:
                    return
                if not needed:
                    self.stop()

    def connect(self, request):
        """POST /api/import/connect. `request`: the handler, after the checks of the album."""
        if self.needed and request.server is not self.listener:
            return request.reply(403, {'code': 'encrypted', 'error': 'Use the encrypted port of the album'})
        return self.answer(request, lambda body: import_connect.connect(self.codes, body))

    def history(self, request):
        """GET and POST /api/import/history: only with a key, and only the days of its own person."""
        if not request.sending:
            return request.reply(401, {'code': 'key', 'error': 'Only a connected computer can ask this'})
        work = lambda *body: import_history.request(self.codes, request.sending['member'], *body)
        return self.answer(request, work, request.command == 'POST')

    def answer(self, request, work, body=True):
        """`work`: called with the JSON of the request, or without it."""
        if body and request.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return request.reply(415, {'error': 'JSON required'})
        try:
            size = int(request.headers.get('Content-Length', '0')) if body else 0
            if body and not 0 < size <= 4096:
                raise ValueError('Invalid request size')
            raw_io = getattr(request, '_raw_io', None)
            prev = getattr(raw_io, 'deadline', None) if raw_io is not None else None
            cap = body and not getattr(request, 'sending', None) and raw_io is not None
            if cap:
                limit = time.monotonic() + UNAUTH_TIMEOUT
                raw_io.deadline = min(prev, limit) if prev is not None else limit
            try:
                raw_body = request._read_body(size) if body else None
            finally:
                if cap:
                    raw_io.deadline = prev
                    if prev is None:
                        with contextlib.suppress(OSError):
                            request.connection.settimeout(getattr(request, '_io_timeout', 30))
            answer = work(json.loads(raw_body)) if body else work()
        except import_history.Unknown as error:
            answer = 404, {'error': str(error)}
        except (ValueError, TypeError):
            answer = 400, {'error': 'Invalid request'}
        except sqlite3.Error:
            answer = 503, {'error': 'The album is busy. Try again'}
        return request.reply(*answer)

    def sending(self, request, path):
        """The connection whose key came with this request, or None without a key. False: refused, and the answer is sent."""
        if not path.startswith(ROUTES) or path in OPEN:
            return None
        # A proxy can have a password of its own: only `Bearer` is ours.
        keys = [value.split(None, 1) for value in request.headers.get_all('Authorization', [])]
        keys = [value[1].strip() if len(value) > 1 else '' for value in keys if value and value[0].lower() == 'bearer']
        if not keys:
            return None
        if self.needed and request.server is not self.listener:
            request.reply(403, {'code': 'encrypted', 'error': 'Use the encrypted port of the album'})
            return False
        try:
            found, problem = import_connect.sender(self.codes, keys[0]) if len(keys) == 1 else (None, 'key')
        except sqlite3.Error:
            request.reply(503, {'error': 'The album is busy. Try again'})
            return False
        if found:
            return found
        if problem == 'waiting':
            request.reply(403, {'code': problem, 'error': 'The album was restored. An administrator has to let this computer send again'})
        else:
            request.reply(401, {'code': problem, 'error': 'This computer is no longer connected to the album. Ask for a new code'})
        return False

    def info(self):
        """What `GET /api/import/info` says about codes. Nothing while an app could not use one."""
        if not import_codes.OFFERED or not self.album.admin.configured():
            return {}
        port = self.port
        if self.needed:
            return {'people': 1, 'secure': {'port': port}} if port else {}
        return {'people': 1}

    def stop(self):
        listener, self.listener = self.listener, None
        if listener:
            listener.shutdown()
            listener.server_close()
            self.thread.join()

    def close(self):
        with self.lock:
            self.closed = True
            self.stop()
