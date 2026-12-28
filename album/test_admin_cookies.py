"""Tests for per-album administrator cookies and Preview 4.4 legacy compatibility."""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hosting import admin_cookies
from hosting.accounts import hash_password


class CookieHelperTests(unittest.TestCase):
    def test_cookie_name_and_headers_keep_albums_separate(self):
        self.assertEqual(admin_cookies.cookie_name(8770), 'album_admin_8770')
        self.assertEqual(admin_cookies.cookie_name(8770, 'abcdef1234567890'), 'album_admin_8770_abcdef12')
        self.assertEqual(admin_cookies.cookie_name(8770, 'not-hex'), 'album_admin_8770')

        login = admin_cookies.login_headers('album_admin_8770_abcdef12', 'tokA', 43200, True)
        self.assertEqual([v.split(';', 1)[0] for _, v in login], ['album_admin_8770_abcdef12=tokA', 'album_admin=tokA'])
        self.assertTrue(all('; Secure' in v for _, v in login))

        # Both cookies present, legacy overwritten by another album: own cookie wins.
        jar = 'album_admin_8770_abcdef12=tokA; album_admin_8771_11223344=tokB; album_admin=tokB'
        self.assertEqual(admin_cookies.read_token(jar, 'album_admin_8770_abcdef12'), 'tokA')
        self.assertEqual(admin_cookies.read_token(jar, 'album_admin_8771_11223344'), 'tokB')

        # The album moved to another port: a browser sends both cookies, and the old name keeps the person signed in.
        self.assertEqual(admin_cookies.read_token('album_admin_8770_abcdef12=tokA; album_admin=tokA', 'album_admin_8771_abcdef12'), 'tokA')

        # Logout clears legacy only when legacy holds this session's token.
        out_a = admin_cookies.logout_headers('album_admin_8770_abcdef12', jar, 'tokA')
        self.assertEqual([v.split('=', 1)[0] for _, v in out_a], ['album_admin_8770_abcdef12'])
        out_b = admin_cookies.logout_headers('album_admin_8771_11223344', jar, 'tokB')
        self.assertEqual([v.split('=', 1)[0] for _, v in out_b], ['album_admin_8771_11223344', 'album_admin'])


def _have_images():
    try:
        import PIL, pillow_heif  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(_have_images(), 'needs Pillow and pillow-heif')
class TwoAlbumsCookieTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.web = self.root / 'web'
        (self.web / 'assets').mkdir(parents=True)
        (self.web / 'media').mkdir()
        (self.web / 'index.html').write_text('<html data-album-url="/assets/index.json">', encoding='utf-8')
        (self.web / 'assets/index.json').write_text(json.dumps({'years': []}), encoding='utf-8')

    def start_album(self, tag, admin_name=None, password=None):
        from hosting import shared_edits
        srv = shared_edits.serve(self.web, self.root / f'{tag}.sqlite3', 0,
                                 hosts={'127.0.0.1', 'localhost'}, uploads=True, rehearsal=True)
        if admin_name and password:
            with srv.store.connect() as db:
                db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',
                           (admin_name.lower(), admin_name,
                            shared_edits.hash_password(password, rounds=100000),
                            shared_edits.now(), shared_edits.now()))
        thread = threading.Thread(target=srv.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close(), srv.uploads.close(), thread.join()))
        return srv

    @staticmethod
    def call(srv, method, path, payload=None, cookies=None, extra_headers=None):
        con = http.client.HTTPConnection('127.0.0.1', srv.server_port, timeout=10)
        try:
            headers = dict(extra_headers or {})
            if cookies:
                headers['Cookie'] = '; '.join(f'{k}={v}' for k, v in cookies.items())
            body = None
            if payload is not None:
                body = json.dumps(payload).encode('utf-8')
                headers['Content-Type'] = 'application/json'
            con.request(method, path, body=body, headers=headers)
            resp = con.getresponse()
            return resp.status, resp.headers.get_all('Set-Cookie') or [], json.loads(resp.read())
        finally:
            con.close()

    @staticmethod
    def apply_set_cookies(jar, set_cookies):
        for raw in set_cookies:
            pair, *attrs = [part.strip() for part in raw.split(';')]
            name, value = pair.split('=', 1)
            if any(a.lower() == 'max-age=0' for a in attrs) or value == '':
                jar.pop(name, None)
            else:
                jar[name] = value

    def test_two_albums_in_one_browser_both_sign_in_orders(self):
        first = self.start_album('first', 'Anna', 'first made-up pass')
        second = self.start_album('second', 'Ben', 'second made-up pass')
        self.assertNotEqual(first.admin_cookie, second.admin_cookie)
        self.assertTrue(first.admin_cookie.startswith(f'album_admin_{first.server_port}_'))
        self.assertTrue(second.admin_cookie.startswith(f'album_admin_{second.server_port}_'))

        # Test both sign-in orders (A then B, and B then A) and signing out of each.
        for order in ((('first', first, 'Anna', 'first made-up pass'), ('second', second, 'Ben', 'second made-up pass')),
                      (('second', second, 'Ben', 'second made-up pass'), ('first', first, 'Anna', 'first made-up pass'))):
            for logout_index in (0, 1):
                with self.subTest(order=[o[0] for o in order], logout=order[logout_index][0]):
                    jar = {}
                    for _, srv, name, password in order:
                        st, hdrs, _ = self.call(srv, 'POST', '/api/admin/login',
                                                {'name': name, 'password': password}, cookies=jar)
                        self.assertEqual(st, 200)
                        pairs = dict(h.split(';', 1)[0].split('=', 1) for h in hdrs)
                        self.assertEqual(set(pairs), {srv.admin_cookie, 'album_admin'})
                        self.assertEqual(pairs[srv.admin_cookie], pairs['album_admin'])
                        self.apply_set_cookies(jar, hdrs)

                    # Both albums recognize their own administrator from the shared host jar.
                    for _, srv, name, _ in order:
                        st, _, body = self.call(srv, 'GET', '/api/admin/session', cookies=jar)
                        self.assertEqual((st, body['authenticated'], body['name']), (200, True, name))

                    # Sign out of one album; the other stays signed in.
                    _, leaving, _, _ = order[logout_index]
                    _, staying, stay_name, _ = order[1 - logout_index]
                    st_out, out_hdrs, _ = self.call(leaving, 'POST', '/api/admin/logout', {}, cookies=jar)
                    self.assertEqual(st_out, 200)
                    cleared = {h.split('=', 1)[0] for h in out_hdrs}
                    expected_cleared = {leaving.admin_cookie} | ({'album_admin'} if logout_index == 1 else set())
                    self.assertEqual(cleared, expected_cleared)
                    self.apply_set_cookies(jar, out_hdrs)

                    self.assertFalse(self.call(leaving, 'GET', '/api/admin/session', cookies=jar)[2]['authenticated'])
                    stay_session = self.call(staying, 'GET', '/api/admin/session', cookies=jar)[2]
                    self.assertEqual((stay_session['authenticated'], stay_session['name']), (True, stay_name))

                    # Clean up the remaining session.
                    st_end, end_hdrs, _ = self.call(staying, 'POST', '/api/admin/logout', {}, cookies=jar)
                    self.assertEqual(st_end, 200)
                    self.apply_set_cookies(jar, end_hdrs)
                    self.assertEqual(jar, {})

    def test_the_same_person_in_two_albums_is_two_administrators(self):
        """The hardest case: the same name and password in both. Nothing of one album may count in the other."""
        one, two = (self.start_album(tag, 'Anna', 'one made-up pass') for tag in ('one', 'two'))

        def sign_in(srv):
            status, cookies, _ = self.call(srv, 'POST', '/api/admin/login', {'name': 'Anna', 'password': 'one made-up pass'})
            self.assertEqual(status, 200)
            return next(c for c in cookies if c.startswith('album_admin=')).split(';')[0].split('=', 1)[1]

        def known(srv, token):
            """Under the album's own cookie, and under the old name that all albums share."""
            found = {self.call(srv, 'GET', '/api/admin/hidden', cookies={name: token})[0] for name in (srv.admin_cookie, 'album_admin')}
            self.assertEqual(len(found), 1)
            return found == {200}

        mine, other = sign_in(one), sign_in(two)
        self.assertEqual([known(srv, token) for srv in (one, two) for token in (mine, other)], [True, False, False, True])
        self.call(two, 'POST', '/api/admin/logout', {}, cookies={two.admin_cookie: mine})
        self.assertTrue(known(one, mine), 'signing out of one album with the cookie of the other')

        with patch('time.sleep'):
            for _ in range(5):
                self.assertEqual(self.call(one, 'POST', '/api/admin/login', {'name': 'Anna', 'password': 'wrong'})[0], 403)
        self.assertEqual(self.call(one, 'POST', '/api/admin/login', {'name': 'Anna', 'password': 'one made-up pass'})[0], 429)
        again = sign_in(two)                                        # wrong tries in one album do not lock the other
        one.admin.accounts.failures.clear()

        status, _, answer = self.call(one, 'POST', '/api/admin/accounts/password', {'current': 'one made-up pass', 'password': 'new made-up pass'},
                                      cookies={one.admin_cookie: mine})
        self.assertEqual(status, 200, answer)
        self.assertEqual([known(one, mine), known(two, other), known(two, again)], [True, True, True])
        self.assertEqual(self.call(two, 'POST', '/api/admin/login', {'name': 'Anna', 'password': 'new made-up pass'})[0], 403)

    def test_the_shared_setup_password_signs_in_to_one_album_only(self):
        one, two = (self.start_album(tag) for tag in ('one', 'two'))
        for srv in (one, two):
            srv.admin.accounts.password_file = self.root / 'admin-password'
        (self.root / 'admin-password').write_text(hash_password('one made-up pass', rounds=100000) + '\n', encoding='utf-8')
        status, cookies, _ = self.call(one, 'POST', '/api/admin/login', {'password': 'one made-up pass'})
        self.assertEqual(status, 200)
        token = cookies[0].split(';')[0].split('=', 1)[1]
        self.assertEqual([self.call(srv, 'GET', '/api/admin/hidden', cookies={srv.admin_cookie: token})[0] for srv in (one, two)], [200, 401])

    def test_preview_4_4_app_using_only_legacy_cookie_and_setup(self):
        srv = self.start_album('legacy')
        code = srv.admin.setup.make()
        st, hdrs, _ = self.call(srv, 'POST', '/api/admin/setup',
                                {'code': code, 'name': 'Anna', 'password': 'first made-up pass'},
                                extra_headers={'Origin': f'http://127.0.0.1:{srv.server_port}'})
        self.assertEqual(st, 200)
        setup_pairs = dict(h.split(';', 1)[0].split('=', 1) for h in hdrs)
        self.assertEqual(set(setup_pairs), {srv.admin_cookie, 'album_admin'})
        self.assertEqual(setup_pairs[srv.admin_cookie], setup_pairs['album_admin'])

        # Simulate a Preview 4.4 Windows app that reads ONLY album_admin= and sends ONLY album_admin=.
        st, login_hdrs, _ = self.call(srv, 'POST', '/api/admin/login',
                                      {'name': 'Anna', 'password': 'first made-up pass'})
        self.assertEqual(st, 200)
        legacy_val = next(h.split(';', 1)[0].split('=', 1)[1] for h in login_hdrs if h.startswith('album_admin='))
        app_jar = {'album_admin': legacy_val}
        session = self.call(srv, 'GET', '/api/admin/session', cookies=app_jar)[2]
        self.assertEqual((session['authenticated'], session['name']), (True, 'Anna'))

        st_out, out_hdrs, _ = self.call(srv, 'POST', '/api/admin/logout', {}, cookies=app_jar)
        self.assertEqual(st_out, 200)
        self.assertEqual({h.split('=', 1)[0] for h in out_hdrs}, {srv.admin_cookie, 'album_admin'})
        self.assertFalse(self.call(srv, 'GET', '/api/admin/session', cookies=app_jar)[2]['authenticated'])


if __name__ == '__main__':
    unittest.main()
