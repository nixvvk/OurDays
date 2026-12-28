"""Every address under /api/admin/, asked by somebody who may not: without sign-in, from another site, from outside the
home network, with a body that is too large. What is allowed stands in RULES.

The addresses are also read out of the code. One that is in the code and not in RULES fails here, so nobody can add an
address without saying who may use it. The tests ask the running album, not the code, how it answers."""
import ast
import http.client
import json
import re
import tempfile
import unittest
from re import _parser as sre
from pathlib import Path
from hosting import admin_routes
from test_admin_base import HAVE_IMAGES, AdminBase, admin_cookie

HOSTING = Path(__file__).parent / 'hosting'
KB = 1024

# {who may ask: {largest body in KB: addresses after /api/admin/}}
# * is one part that differs, like the number of a photo. /** stands for a beginning that the code names, like
# '/api/admin/training/': what follows is taken apart elsewhere, after the sign-in was checked.
RULES = {
    'anybody at home': {4: 'session login logout setup'},
    'an administrator': {
        4: """accounts accounts/add accounts/password accounts/remove album-deletions backup backup/other-copy
            backup/run dates dates/apply dates/preview dates/undo delete document-scan event-covers event-series/*
            event-series/*/decide event-series/*/undo grown-up held held/add held/confirm held/name-old
            held/resume-cleared held/undo held-media/** held-media/*/full held-media/*/preview held-media/*/print
            held-media/*/thumb hidden homes homes/dismiss-short homes/names/apply homes/names/preview homes/names/undo
            homes/questions homes/questions/apply homes/questions/undo homes/undo import/people import/people/code
            import/people/code/cancel import/people/confirm import/people/disconnect imports imports/dispatch
            imports/hide imports/preview imports/progress imports/undo inbox media/** media/*/full media/*/preview
            media/*/thumb music/* music/*/audio music/*/delete optional-tools people people/*/crop people/*/picture
            people/auto-name people/auto-name/added people/auto-name/audit people/auto-name/back
            people/auto-name/check people/auto-name/forget people/auto-name/label people/auto-name/recover
            people/auto-name/remove people/auto-name/seen people/auto-name/toggle people/decide people/other-faces
            people/other-faces/decide people/relative people/videos pets/scan photo-counts places privacy-scan
            processing processing/retry ready recognition/results recognition/results/* recognition/results/undo
            recognition/results/*/not restore restore-event restore-removed-event review series series/decide
            series/scan series/wider series/wider/decide series/wider/undo settings settings/reset stacks
            stacks/compact stacks/cover stacks/decide stacks/run stacks/undo tell-us training training/hidden
            training/hidden/return training/photo/*/preview training/*/round training/*/runs training/*/answer
            training/*/back training/*/more training/*/audit training/*/toggle training/*/restore
            training/*/runs/*/undo unreadable unreadable/done upload-media/** upload-media/*/full upload-media/*/play
            upload-media/*/preview upload-media/*/print upload-media/*/thumb uploads/batches uploads/batches/*/discard
            videos/*/date videos/*/frame videos/decide videos/group videos/held videos/keep-out videos/names""",
        32: 'held/decide import/suggestions members pets',
        64: """homes/place highlights highlights/options highlights/* highlights/*/alternatives highlights/*/approve
            highlights/*/build highlights/*/delete highlights/*/discard highlights/*/items highlights/*/render
            highlights/*/render/delete highlights/*/render/stop highlights/*/undo highlights/*/unpublish highlights/*/video""",
        128: 'delete-many events/** events/*/merge events/*/move-out events/*/nearby events/*/separate restore-many review/decide',
        192: 'held/add-many',
        512: 'homes/apply homes/preview turns'},
    'an administrator, only over HTTPS': {
        4: 'import/update/history import/update/undo', 32: 'import/members', 2048: 'import/update/apply import/update/preview'},
    'an administrator, a file': {None: 'music'},
}
TABLE = {address: (who, kb and kb * KB) for who, sizes in RULES.items() for kb, words in sizes.items() for address in words.split()}


def spelled(pattern):
    """Addresses that a regular expression stands for: each of its written words once, one sample for the rest."""
    def one(parts):
        found = ['']
        for kind, value in parts:
            kind = str(kind)
            if kind == 'LITERAL':
                options = [chr(value)]
            elif kind == 'NOT_LITERAL':
                options = ['a']
            elif kind == 'IN':
                options = [sample(value)]
            elif kind == 'SUBPATTERN':
                options = one(value[-1])
            elif kind == 'BRANCH':
                options = [text for branch in value[1] for text in one(branch)]
            elif kind in ('MAX_REPEAT', 'MIN_REPEAT', 'POSSESSIVE_REPEAT'):
                low, high, inner = value
                options = ([''] if low == 0 else []) + [text * max(1, low) for text in one(inner)]
            else:
                raise AssertionError(f'Teach this test to read {kind} in {pattern}')
            found = [a + b for a in found for b in options]
        return found
    return one(sre.parse(pattern))


def sample(choices):
    for kind, value in choices:
        if str(kind) == 'RANGE':
            return chr(value[0])
        if str(kind) == 'LITERAL':
            return chr(value)


def in_the_code(folder=HOSTING, table=admin_routes.TABLE):
    """{address: file} of the table of routes, and of everything else in the service that names an address of the admin
    page. Links that are put together, f'/api/admin/media/{photo}', are for the page and answer nothing."""
    found = {address: 'admin_routes.py' for route in table
             for address in spelled(admin_routes.pattern(route.address).removesuffix('(.*)'))}
    for path in sorted(folder.glob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        links = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
        for node in ast.walk(tree):
            if id(node) not in links and isinstance(node, ast.Constant) and isinstance(node.value, str) and re.match('/api/admin/[a-z]', node.value):
                for address in spelled(node.value) if re.search(r'[\[(\\]', node.value) else [node.value]:
                    found.setdefault(address.removeprefix('/api/admin/'), path.name)
    return found


def rule(address):
    """The line of RULES for an address in the code. A beginning needs a line with /**, and such a line is good for
    nothing else: 'people/**' does not cover a new 'people/something'. And * is good only for the samples of `spelled`,
    not for a written word: 'highlights/*' does not cover a new 'highlights/something'."""
    if address.endswith('/'):
        return address + '**' if address + '**' in TABLE else None
    if address in TABLE:
        return address
    for known in TABLE:
        if not known.endswith('/**') and re.fullmatch(re.escape(known).replace(r'\*', '(?:a+|A+|[01]+)'), address):
            return known
    return None


class AdminPaths(AdminBase):
    uploads = HAVE_IMAGES

    def setUp(self):
        super().setUp()
        self.port = self.server.server_port
        self.home = f'127.0.0.1:{self.port}'
        self.signed_in = admin_cookie(self.server)
        # Every address of the code, with a sample for what differs, and addresses that do not exist.
        self.rules = {a + 'x/y' if a.endswith('/') else a: TABLE[rule(a)] for a in in_the_code()}
        self.rules.update({x: ('an administrator', 4 * KB) for x in (
            'nothing-here', 'people/nothing-here', 'import/people/x', 'highlights/x/y', 'training/x/y', 'videos/x/y')})

    def ask(self, method, address, *, cookie=None, origin=None, size=None, body=b'{}', kind='application/json', **more):
        """(status, answer). `size` is what the request promises to send."""
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        try:
            headers = {k.replace('_', '-'): v for k, v in more.items()}
            headers.update({k: v for k, v in (('Cookie', cookie), ('Origin', origin)) if v})
            if method == 'POST':
                headers.update({'Content-Type': kind, 'Content-Length': str(len(body) if size is None else size)})
            # In one piece. A refusal closes the connection without reading the body, and a body that arrives after that
            # makes Windows throw away the answer.
            pieces, connection.send = [], lambda data: pieces.append(bytes(data))
            connection.request(method, '/api/admin/' + address, body if method == 'POST' and size is None else None, headers)
            connection.connect()
            connection.sock.sendall(b''.join(pieces))
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def everywhere(self, expected, **how):
        """Ask every address with GET and with POST. `expected` gives the status for the line of RULES, or None."""
        for address, (who, _) in self.rules.items():
            for method in ('GET', 'POST'):
                want = expected(who, method)
                if want is None:
                    continue
                status, answer = self.ask(method, address, **how)
                self.assertEqual(status, want, f'{method} {address}: {answer[:200]!r}')
                self.assertEqual(list(json.loads(answer)), ['error'], f'{method} {address} says more than an error')

    def test_every_address_has_a_rule_and_every_rule_an_address(self):
        code = in_the_code()
        self.assertEqual({a: file for a, file in code.items() if rule(a) is None}, {}, 'Say in RULES who may ask this')
        self.assertEqual(set(TABLE) - {rule(a) for a in code}, set(), 'No longer in the code')

    def test_a_new_address_without_a_rule_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder:
            for source in ("if path=='/api/admin/people/new':pass", "if path.startswith('/api/admin/stacks/'):pass",
                           "if path=='/api/admin/new-tool':pass", "re.fullmatch('/api/admin/stacks/(decide|burn)',path)",
                           "re.fullmatch(r'/api/admin/pets/([0-9]{1,9})/(face|name)',path)"):
                (Path(folder) / 'new.py').write_text(source, encoding='utf-8')
                self.assertTrue([a for a in in_the_code(Path(folder), ()) if rule(a) is None], source)
            (Path(folder) / 'new.py').unlink()
            for address in ('people/new', 'highlights/new', 'stacks/**', 'pets/{face}/(name|crop)', 'videos/{file}/(?:frame|sound)'):
                table = (admin_routes.get(address, None),)
                self.assertTrue([a for a in in_the_code(Path(folder), table) if rule(a) is None], address)

    def test_nobody_gets_in_without_signing_in(self):
        self.everywhere(lambda who, method: None if who == 'anybody at home'
                        else 403 if 'HTTPS' in who else 401)
        # Over HTTPS, from the album's own page: the sign-in is still missing. So is it with a cookie that is not known.
        https = {'origin': 'https://' + self.home, 'X_Forwarded_Proto': 'https', 'X_Real_IP': '127.0.0.1'}
        self.everywhere(lambda who, method: None if who == 'anybody at home' else 401, **https)
        self.everywhere(lambda who, method: None if who == 'anybody at home' else 401,
                        cookie=self.signed_in + 'x', **https)

    def test_what_anybody_at_home_may_ask(self):
        status, answer = self.ask('GET', 'session')
        self.assertEqual((status, json.loads(answer)['authenticated']), (200, False))
        self.assertEqual(self.ask('POST', 'logout')[0], 200)
        self.assertEqual(self.ask('POST', 'login')[0], 403)          # no password
        self.assertGreaterEqual(self.ask('POST', 'setup')[0], 400)   # an album with a password needs no first one
        for address in ('login', 'logout', 'setup'):
            self.assertEqual(self.ask('GET', address)[0], 401)
        self.assertEqual(self.ask('POST', 'session')[0], 401)

    def test_another_site_gets_nothing_even_with_the_cookie(self):
        for origin in ('http://example.org', 'https://example.org', f'http://127.0.0.1:{self.port + 1}', 'null'):
            self.everywhere(lambda who, method: 403, cookie=self.signed_in, origin=origin)
        # Over HTTPS also the album's own address without HTTPS is another site.
        self.everywhere(lambda who, method: 403, cookie=self.signed_in, origin='http://' + self.home,
                        X_Forwarded_Proto='https', X_Real_IP='127.0.0.1')

    def test_outside_the_home_network_nothing_answers(self):
        self.everywhere(lambda who, method: 403, cookie=self.signed_in, X_Forwarded_For='203.0.113.7')

    def test_some_changes_need_https_or_the_page_of_the_album_also_with_the_cookie(self):
        self.everywhere(lambda who, method: 403 if 'HTTPS' in who or (who.endswith('a file') and method == 'POST')
                        else None, cookie=self.signed_in)

    def test_a_body_that_is_too_large_is_refused_before_it_is_read(self):
        for address, (who, limit) in self.rules.items():
            if limit is None:
                continue
            how = {'cookie': self.signed_in}
            if 'HTTPS' in who:
                how.update(origin='https://' + self.home, X_Forwarded_Proto='https', X_Real_IP='127.0.0.1')
            for size in (limit + 1, 0, -1):
                status, answer = self.ask('POST', address, size=size, **how)
                self.assertEqual((status, json.loads(answer)['error']), (400, 'Invalid request size'), f'{address} with {size} bytes')
            # As large as allowed, and nothing that could be carried out.
            status, answer = self.ask('POST', address, body=b'x' * limit, **how)
            self.assertEqual(status, 400, address)
            self.assertNotIn(b'Invalid request size', answer, address)
            self.assertEqual(self.ask('POST', address, kind='text/plain', **how)[0], 415, address)


if __name__ == '__main__':
    unittest.main()
