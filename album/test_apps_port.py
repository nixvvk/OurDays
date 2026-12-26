"""The encrypted port for the import apps: its certificate, when it opens and closes, what answers there, and the codes that
an administrator makes for it. No app can use a code yet."""
import contextlib, datetime, hashlib, http.client, json, os, socket, sqlite3, ssl, stat, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

import home_album
import test_kept_files  # refuses writes into kept originals from here on
from hosting import apps_port, import_codes, own_certificate
from test_home_album import FAMILY, admin_cookie
import hosting.uploads as u


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class CertificateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'apps.pem'

    def write(self, key, certificate):
        self.path.write_text(key + certificate, encoding='ascii')

    def test_made_certificates_pass_a_strict_check(self):
        for _ in range(40):         # numbers of every length: a wrong leading zero shows in one of a few hundred
            key, certificate = own_certificate.make()
            self.write(key, certificate)
            own_certificate.check(self.path, certificate)

    def test_a_wrong_signature_or_key_is_refused(self):
        key, certificate = own_certificate.make()
        body = bytearray(ssl.PEM_cert_to_DER_cert(certificate))
        body[-3] ^= 1
        wrong = ssl.DER_cert_to_PEM_cert(bytes(body))
        self.write(key, wrong)
        with self.assertRaises(ssl.SSLError):
            own_certificate.check(self.path, wrong)
        self.write(own_certificate.make()[0], certificate)
        with self.assertRaises(ssl.SSLError):
            own_certificate.check(self.path, certificate)

    def test_dates_after_2049_have_four_digits(self):
        for year, start, end in ((2026, b'\x17\x0d260530', b'\x17\x0d460526'), (2040, b'\x17\x0d400530', b'\x18\x0f20600526'),
                                 (1970, b'\x17\x0d700530', b'\x17\x0d900526')):
            _, certificate = own_certificate.make(datetime.datetime(year, 5, 31, tzinfo=datetime.timezone.utc))
            body = ssl.PEM_cert_to_DER_cert(certificate)
            self.assertIn(start, body, year)
            self.assertIn(end, body, year)

    def test_it_stays_and_only_a_damaged_one_is_replaced(self):
        _, first, made = own_certificate.prepare(self.path)
        self.assertTrue(made)
        self.assertEqual(own_certificate.prepare(self.path)[1:], (first, False))
        self.assertEqual(os.listdir(self.tmp.name), ['apps.pem'])
        if os.name == 'posix':
            self.path.chmod(0o644)
            own_certificate.prepare(self.path)
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.path.write_bytes(self.path.read_bytes()[:300])
        _, second, made = own_certificate.prepare(self.path)
        self.assertTrue(made)
        self.assertNotEqual(second, first)

    def test_an_old_certificate_is_still_used(self):
        # A small computer can start with a wrong clock. A new certificate would shut out every app.
        self.write(*own_certificate.make(datetime.datetime(1990, 1, 1, tzinfo=datetime.timezone.utc)))
        self.assertFalse(own_certificate.prepare(self.path)[2])

    @unittest.skipUnless(os.name == 'posix', 'links need a right of their own on Windows')
    def test_a_link_is_never_followed(self):
        other = Path(self.tmp.name) / 'other'
        other.write_text('kept', encoding='ascii')
        self.path.symlink_to(other)
        with self.assertRaises(OSError):
            own_certificate.prepare(self.path)
        self.assertEqual(other.read_text(encoding='ascii'), 'kept')

    def test_a_failed_check_leaves_nothing(self):
        with mock.patch.object(own_certificate, 'check', side_effect=ssl.SSLError('wrong')), self.assertRaises(ssl.SSLError):
            own_certificate.prepare(self.path)
        self.assertEqual(os.listdir(self.tmp.name), [])


class PortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'album'
        members, aliases = u.MEMBERS, u.ALIASES
        self.addCleanup(lambda: (setattr(u, 'MEMBERS', members), setattr(u, 'ALIASES', aliases)))
        self.running = []
        self.addCleanup(lambda: [self.stop(server) for server, _ in list(self.running)])

    def start(self, needed=True, apps_port=0, **options):
        options = {'this_computer_only': True, 'document_check': lambda path: {'suspected': False, 'reason': ''}, **options}
        server, _ = home_album.build(self.folder, FAMILY if not self.folder.exists() else None, port=0, apps_port=apps_port, **options)
        server.apps.needed = needed         # the tests stay on 127.0.0.1, where the album itself needs no such port
        server.apps.start()
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.running.append((server, thread))
        return server

    def stop(self, server):
        thread = dict(self.running)[server]
        self.running.remove((server, thread))
        server.shutdown()
        server.server_close()
        server.uploads.close()
        thread.join()

    def ask(self, server, path, payload=None, *, apps=False, admin=True, method=None, more=None):
        if apps:
            context = ssl._create_unverified_context()
            connection = http.client.HTTPSConnection('127.0.0.1', server.apps.port, timeout=20, context=context)
        else:
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=20)
        headers = {'Content-Type': 'application/json', **(more or {})}
        if admin:
            headers['Cookie'] = admin_cookie(server).replace('album_admin', server.admin_cookie, 1)
        with contextlib.closing(connection):
            connection.request(method or ('GET' if payload is None else 'POST'), path,
                               None if payload is None else json.dumps(payload), headers)
            if apps:
                seen = hashlib.sha256(connection.sock.getpeercert(True)).hexdigest()
                self.assertEqual(seen, server.apps.fingerprint)
            answer = connection.getresponse()
            body = answer.read()
            return answer.status, json.loads(body) if body else None

    def code(self, server, member=None):
        return self.ask(server, '/api/admin/import/people/code', {'member': member or self.people(server)[0]})

    def people(self, server):
        return [p['member'] for p in self.ask(server, '/api/admin/import/people')[1]['people']]

    def rows(self, server, query):
        with contextlib.closing(server.store.connect()) as db:
            return db.execute(query).fetchall()

    def test_it_opens_with_the_first_code_and_closes_with_the_last(self):
        server = self.start()
        kept = Path(server.apps.path)
        self.assertIsNone(server.apps.port)
        self.assertFalse(kept.exists())
        first, second = self.people(server)[:2]
        status, made = self.code(server, first)
        self.assertEqual((status, set(made)), (200, {'code', 'until', 'port'}))
        self.assertRegex(made['code'], r'\A[0-9]{12}\Z')
        port = server.apps.port
        self.assertTrue(port)
        self.assertEqual(made['port'], port)
        self.assertTrue(kept.exists())
        self.code(server, second)
        self.assertEqual(server.apps.port, port)
        waiting = {p['member']: p['code'] for p in self.ask(server, '/api/admin/import/people')[1]['people']}
        self.assertEqual({m for m, c in waiting.items() if c}, {first, second})
        self.assertEqual(waiting[first], {'until': made['until']})
        for member in (first, second):
            self.assertIsNotNone(server.apps.port)
            self.assertEqual(self.ask(server, '/api/admin/import/people/code/cancel', {'member': member}), (200, {'ok': True}))
        self.assertIsNone(server.apps.port)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', port), timeout=2)

    def test_only_the_routes_of_the_apps_answer_there(self):
        server = self.start()
        self.code(server)
        self.assertEqual(self.ask(server, '/api/import/info', apps=True)[0], 200)
        self.assertEqual(self.ask(server, '/api/uploads/status', apps=True)[0], 200)
        for path in ('/', '/index.html', '/tv.html', '/admin.html', '/api/library', '/api/health', '/api/settings.js',
                     '/api/admin/session', '/api/admin/import/people', '/api/uploads/batches', '/api/tls/ca',
                     '/api/upload-media/' + '0' * 32 + '/full', '/api/import', '/api/import/../admin/session'):
            self.assertEqual(self.ask(server, path, apps=True)[0], 404, path)
        for path in ('/api/admin/import/people/code', '/api/admin/logout', '/api/favourites', '/api/download'):
            self.assertEqual(self.ask(server, path, {'member': 'x'}, apps=True)[0], 404, path)
        self.assertNotEqual(self.ask(server, '/tv.html', apps=True, method='HEAD')[0], 200)

    def test_the_checks_of_the_album_hold_there_too(self):
        refused = []
        server = self.start(client_check=lambda address: not refused)
        self.code(server)
        refused.append(True)
        self.assertEqual(self.ask(server, '/api/import/info', apps=True)[0], 403)
        refused.clear()

        class Maintenance(server.RequestHandlerClass):
            def allowed(self):
                self.reply(503, {'error': 'Album maintenance'})
                return False
        server.RequestHandlerClass = Maintenance        # as the background service does it before an update
        self.assertEqual(self.ask(server, '/api/import/info', apps=True)[0], 503)

    def test_plain_http_gets_no_answer_there(self):
        server = self.start()
        self.code(server)
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', server.apps.port, timeout=20)) as connection:
            with self.assertRaises((http.client.HTTPException, OSError)):
                connection.request('GET', '/api/import/info')
                connection.getresponse()

    def test_a_restart_opens_it_again_with_the_same_certificate(self):
        server = self.start()
        self.code(server)
        mark = server.apps.fingerprint
        self.stop(server)
        server = self.start()
        self.assertTrue(server.apps.port)
        self.assertEqual(server.apps.fingerprint, mark)
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute('UPDATE import_code SET created=created-?,ends=ends-?', (import_codes.LIFE,) * 2)
        self.stop(server)
        server = self.start()
        self.assertIsNone(server.apps.port)
        self.assertEqual(self.rows(server, 'SELECT * FROM import_code'), [])

    def test_it_closes_by_itself_when_the_last_code_ends(self):
        server = self.start()
        with mock.patch.object(apps_port, 'LOOK_AGAIN', 0):
            self.code(server)
            self.assertTrue(server.apps.port)
            with contextlib.closing(server.store.connect()) as db, db:
                db.execute('UPDATE import_code SET created=created-?,ends=ends-?', (import_codes.LIFE,) * 2)
            end = time.monotonic() + 20
            while server.apps.port and time.monotonic() < end:
                time.sleep(.05)
        self.assertIsNone(server.apps.port)

    def test_the_code_is_not_kept(self):
        server = self.start()
        member = self.people(server)[0]
        with self.assertNoLogs():
            old = self.code(server, member)[1]['code']
            code = self.code(server, member)[1]['code']
        self.assertNotEqual(old, code)
        row, = self.rows(server, 'SELECT member,secret,fingerprint FROM import_code')
        album = json.loads(self.rows(server, "SELECT value FROM settings WHERE key='albumId'")[0][0])
        self.assertEqual(row, (member, import_codes.secret(code, album, server.apps.fingerprint), server.apps.fingerprint))
        self.assertEqual(self.rows(server, "SELECT action,photo FROM admin_log WHERE action LIKE 'import-code%'"), [('import-code', member)] * 2)
        with contextlib.closing(server.store.connect()) as db:
            dump = '\n'.join(db.iterdump())
        self.assertNotIn(code, dump)
        self.assertNotIn(old, dump)

    def test_what_ends_a_code(self):
        server = self.start()
        member = self.people(server)[0]
        now = time.time()
        for change in ("generation=generation-1", "member='nobody'", "fingerprint='00'", f'ends={now - 1}', f'created={now + 9999},ends={now + 99999}',
                       f'ends={now + 2 * import_codes.LIFE}'):
            self.code(server, member)
            with contextlib.closing(server.store.connect()) as db, db:
                db.execute('UPDATE import_code SET ' + change)
            self.assertEqual(server.apps.codes.waiting(), {}, change)
            self.assertEqual(self.rows(server, 'SELECT * FROM import_code'), [], change)

    def test_a_backup_carries_no_code_and_no_certificate(self):
        server = self.start()
        member = self.people(server)[0]
        self.code(server, member)
        root = Path(self.tmp.name) / 'backup'
        root.mkdir()
        server.backup.set_folder(str(root))
        self.assertTrue(server.backup.run()['ok'])
        self.assertEqual(len(self.rows(server, 'SELECT * FROM import_code')), 1)
        names = [p.name for p in root.rglob('*')]
        self.assertFalse([n for n in names if n.endswith('.pem')])
        copies = list(root.rglob('*.sqlite3'))
        self.assertTrue(copies)
        for copy in copies:
            with contextlib.closing(sqlite3.connect(copy)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM import_code').fetchone(), (0,))

    def test_who_may_make_a_code_and_for_whom(self):
        server = self.start()
        member = self.people(server)[0]
        for path, payload in (('', None), ('/code', {'member': member}), ('/code/cancel', {'member': member})):
            self.assertEqual(self.ask(server, '/api/admin/import/people' + path, payload, admin=False)[0], 401, path)
        pets = [m['id'] for m in server.store.site_settings()['members'] if m.get('kind') == 'pet']
        for wrong in ('nobody', None, 7, *pets):
            self.assertEqual(self.ask(server, '/api/admin/import/people/code', {'member': wrong})[0], 404, wrong)
        self.assertEqual(self.ask(server, '/api/admin/import/people/code', {'member': member, 'more': 1})[0], 400)
        self.assertEqual(self.ask(server, '/api/admin/import/people/other', {'member': member})[0], 404)
        self.assertIsNone(server.apps.port)
        self.assertEqual(self.rows(server, "SELECT name FROM sqlite_master WHERE name='import_code'"), [])

    def test_an_album_with_https_or_only_for_this_computer_needs_no_port(self):
        server = self.start(needed=False)
        self.assertEqual(self.code(server)[0], 200)
        self.assertIsNone(server.apps.port)
        self.assertFalse(Path(server.apps.path).exists())
        self.assertEqual(self.rows(server, 'SELECT fingerprint FROM import_code'), [('',)])
        server.apps.needed = True           # the same album later on plain HTTP: the code was made for another way
        server.apps.start()
        self.assertEqual(self.rows(server, 'SELECT * FROM import_code'), [])
        self.assertIsNone(server.apps.port)

    def test_what_decides_whether_it_is_needed(self):
        for options, needed, missing in (({}, False, False), ({'container': 'published', 'address': 'http://localhost:8770'}, True, True),
                                         ({'container': 'published', 'address': 'http://localhost:8770', 'apps_port': 8780}, True, False),
                                         ({'proxy_url': 'https://photos.example.org'}, False, False)):
            options = {'apps_port': None, **options}
            server, _ = home_album.build(self.folder, FAMILY if not self.folder.exists() else None, port=0, this_computer_only='container' not in options,
                                         document_check=lambda path: {'suspected': False, 'reason': ''}, **options)
            try:
                self.assertEqual((server.apps.needed, server.apps.missing), (needed, missing), options)
                self.assertIsNone(server.apps.port)
            finally:
                server.server_close()
                server.uploads.close()

    def test_docker_without_the_line_says_so_and_makes_no_code(self):
        server = self.start()
        server.apps.missing = True
        self.assertEqual(self.ask(server, '/api/admin/import/people')[1]['problem'], 'compose')
        status, answer = self.code(server)
        self.assertEqual((status, answer['problem']), (409, 'compose'))
        self.assertIn('compose.yaml', answer['error'])
        self.assertIn('OURDAYS_APPS_PORT', answer['error'])
        self.assertIn('environment:', answer['error'])
        self.assertIn('ports:', answer['error'])
        self.assertEqual(server.apps.codes.waiting(), {})

    def test_a_port_in_use(self):
        server = self.start()
        with socket.socket() as other:
            if os.name == 'nt':
                other.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            other.bind(('127.0.0.1', 0))
            other.listen()
            taken = other.getsockname()[1]
            server.apps.fixed = taken
            status, answer = self.code(server)
            self.assertEqual((status, answer['problem']), (409, 'port'))
            self.assertEqual(server.apps.codes.waiting(), {})
            server.apps.fixed, after = None, free_port()
            with mock.patch.object(server.apps, 'choices', return_value=[taken, after]):
                self.assertEqual(self.code(server)[0], 200)
            self.assertEqual(server.apps.port, after)
        self.assertNotIn('problem', self.ask(server, '/api/admin/import/people')[1])
        self.assertEqual(server.apps.choices()[:2], [after, apps_port.FIRST])

    def test_a_certificate_that_cannot_be_written(self):
        server = self.start()
        with mock.patch.object(own_certificate, 'prepare', side_effect=OSError('full')):
            status, answer = self.code(server)
        self.assertEqual((status, answer['problem']), (409, 'certificate'))
        self.assertEqual(self.code(server)[0], 200)

    def test_an_app_can_send_there(self):
        server = self.start()
        self.code(server)
        members = self.people(server)
        status, answer = self.ask(server, '/api/uploads/batches', {'members': members[:1], 'files': []}, apps=True, admin=False)
        plain = self.ask(server, '/api/uploads/batches', {'members': members[:1], 'files': []}, admin=False)
        self.assertEqual((status, set(answer or ())), (plain[0], set(plain[1] or ())))
        self.assertNotIn(status, (403, 404))

    def test_a_closed_album_does_not_open_it_again(self):
        server = self.start()
        self.code(server)
        self.stop(server)
        self.assertIsNone(server.apps.port)
        self.assertFalse(server.apps.open())

    def test_a_slow_caller_without_a_key_cannot_hold_a_thread(self):
        server = self.start()
        self.code(server)
        limit = getattr(apps_port, 'UNAUTH_TIMEOUT', 5.0)
        self.assertLessEqual(limit, 6.0)
        with mock.patch.object(apps_port, 'UNAUTH_TIMEOUT', 0.4, create=True):
            # 1) Slow body trickle on /api/import/connect (no key).
            ctx = ssl._create_unverified_context()
            sock = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.apps.port), timeout=5))
            self.addCleanup(sock.close)
            sock.sendall(
                f'POST /api/import/connect HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{server.apps.port}\r\n'
                f'Content-Type: application/json\r\n'
                f'Content-Length: 200\r\n\r\n'.encode('ascii')
            )
            t0 = time.monotonic()
            closed = False
            sock.settimeout(0.15)
            for _ in range(25):
                try:
                    sock.sendall(b' ')
                    data = sock.recv(1024)
                    if data == b'':
                        closed = True
                        break
                except TimeoutError:
                    pass
                except OSError:
                    closed = True
                    break
                time.sleep(0.08)
                if time.monotonic() - t0 > 1.8:
                    break
            elapsed = time.monotonic() - t0
            self.assertTrue(closed, f'slow caller without key stayed open for {elapsed:.2f}s')
            self.assertLess(elapsed, 1.8)

            # 2) Slow unread-body trickle after 401 refusal (finish() drain).
            sock2 = ctx.wrap_socket(socket.create_connection(('127.0.0.1', server.apps.port), timeout=5))
            self.addCleanup(sock2.close)
            sock2.sendall(
                f'POST /api/import/look HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{server.apps.port}\r\n'
                f'Content-Type: application/octet-stream\r\n'
                f'Content-Length: 50000\r\n\r\n'.encode('ascii')
            )
            sock2.settimeout(2.0)
            resp = sock2.recv(4096)
            self.assertIn(b'401', resp)
            t1 = time.monotonic()
            closed2 = False
            sock2.settimeout(0.15)
            for _ in range(25):
                try:
                    sock2.sendall(b'x')
                    more = sock2.recv(1024)
                    if more == b'':
                        closed2 = True
                        break
                except TimeoutError:
                    pass
                except OSError:
                    closed2 = True
                    break
                time.sleep(0.08)
                if time.monotonic() - t1 > 1.8:
                    break
            elapsed2 = time.monotonic() - t1
            self.assertTrue(closed2, f'finish() drain stayed open for {elapsed2:.2f}s')
            self.assertLess(elapsed2, 1.8)


if __name__ == '__main__':
    unittest.main()
