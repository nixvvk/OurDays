"""A computer connects with a code (hosting/import_connect.py): both proofs, a lost answer, wrong codes, and what ends a
connection. The table Fixtures/ImportConnect.json is shared with the import apps."""
import contextlib, hashlib, json, re, secrets, unittest
from pathlib import Path
from unittest import mock

import test_apps_port
from hosting import apps_port, import_codes, import_connect

TABLE = json.loads((Path(__file__).resolve().parent.parent / 'Fixtures/ImportConnect.json').read_text(encoding='utf-8'))
CODE = '/api/admin/import/people/code'


class TableTests(unittest.TestCase):
    def test_the_shared_table(self):
        for case in TABLE['cases']:
            with self.subTest(case['id']):
                self.assertEqual(hashlib.sha256(case['key'].encode()).hexdigest(), case['keyHash'])
                secret = import_codes.secret(case['code'], case['albumId'], case['fingerprint'])
                self.assertEqual(secret, case['secret'])
                self.assertEqual(import_connect.app_proof(secret, case['keyHash']), case['appProof'])
                self.assertEqual(import_connect.album_proof(secret, case['keyHash'], case['connection'], case['member']), case['albumProof'])

    def test_a_computer_in_between_proves_nothing(self):
        between, = [case for case in TABLE['cases'] if case.get('accepted') is False]
        own = import_codes.secret(between['code'], between['albumId'], between['albumFingerprint'])
        self.assertNotEqual(import_connect.app_proof(own, between['keyHash']), between['appProof'])
        self.assertNotEqual(import_connect.album_proof(own, between['keyHash'], between['connection'], between['member']), between['albumProof'])

    def test_the_name_of_a_computer(self):
        # What an app does: take out what the album refuses, at most 60 code points, no blanks around it.
        for case in TABLE['names']:
            with self.subTest(case['computer']):
                clean = re.sub('[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]', '', case['computer']).strip()[:import_connect.NAME].strip()
                self.assertEqual(clean, case['name'])
                self.assertTrue(import_connect.named(case['name']))
        for name in [*TABLE['refusedNames'], '\ud800', None, 7, ['Mac']]:
            self.assertFalse(import_connect.named(name), repr(name))


class ConnectTests(test_apps_port.PortTests):
    """The helpers of PortTests, without its tests."""

    def request(self, server, code, *, key=None, mark=None, app='mac', name='', **changes):
        """What an app sends. `mark`: the fingerprint that it saw."""
        scope = self.ask(server, '/api/import/info', admin=False)[1]
        key = key or hashlib.sha256(secrets.token_urlsafe(32).encode()).hexdigest()
        secret = import_codes.secret(code, scope['albumId'], server.apps.fingerprint if mark is None else mark)
        return {'albumId': scope['albumId'], 'generation': scope['generation'], 'keyHash': key, 'proof': import_connect.app_proof(secret, key),
                'app': app, 'name': name, **changes}, secret

    def send(self, server, body, apps=True):
        return self.ask(server, '/api/import/connect', body, apps=apps, admin=False)

    def connected(self, server, member=None, **options):
        body, _ = self.request(server, self.code(server, member)[1]['code'], **options)
        status, answer = self.send(server, body, server.apps.needed)
        self.assertEqual(status, 201)
        return answer['connection'], body

    def computers(self, server):
        return [c for p in self.ask(server, '/api/admin/import/people')[1]['people'] for c in p['connections']]

    def test_a_code_connects_one_computer_and_both_sides_prove_it(self):
        server = self.start()
        member = self.people(server)[1]
        code = self.code(server, member)[1]['code']
        body, secret = self.request(server, code)
        status, answer = self.send(server, body)
        self.assertEqual((status, set(answer), answer['member']), (201, {'connection', 'member', 'proof'}, member))
        self.assertEqual(answer['proof'], import_connect.album_proof(secret, body['keyHash'], answer['connection'], member))
        self.assertEqual(self.send(server, body), (200, answer))        # the first answer was lost
        self.assertEqual(self.send(server, self.request(server, code)[0])[0], 403)      # a second computer
        listed = {p['member']: p for p in self.ask(server, '/api/admin/import/people')[1]['people']}
        self.assertIsNone(listed[member]['code'])
        computer, = listed[member]['connections']
        self.assertEqual((computer['id'], computer['app'], computer['used'], computer['state']), (answer['connection'], 'mac', None, 'active'))
        self.assertEqual(self.rows(server, "SELECT photo,kind,admin FROM admin_log WHERE action='import-connect'"), [(member, 'mac', '')])
        with contextlib.closing(server.store.connect()) as db:
            self.assertNotIn(code, '\n'.join(db.iterdump()))

    def test_the_port_stays_open_for_a_connected_computer(self):
        server = self.start()
        ident, _ = self.connected(server)
        server.apps.settle()
        self.assertTrue(server.apps.port)
        self.stop(server)
        server = self.start()
        self.assertTrue(server.apps.port)
        self.assertEqual(self.ask(server, '/api/admin/import/people/disconnect', {'connection': ident}), (200, {'ok': True}))
        self.assertIsNone(server.apps.port)
        self.assertEqual(self.computers(server), [])

    def test_a_disconnected_computer_does_not_come_back_with_its_old_code(self):
        server = self.start()
        self.code(server, self.people(server)[1])       # keeps the port open
        ident, body = self.connected(server, self.people(server)[0])
        self.ask(server, '/api/admin/import/people/disconnect', {'connection': ident})
        self.assertEqual(self.send(server, body)[0], 403)

    def test_everything_wrong_with_a_code_gets_one_answer(self):
        server = self.start()
        first, second = self.people(server)[:2]
        old = self.code(server, first)[1]['code']
        code = self.code(server, first)[1]['code']
        self.code(server, second)
        answers = []
        for wrong in (self.request(server, old)[0],                             # replaced
                      self.request(server, code, mark='0' * 64)[0],             # another certificate
                      self.request(server, code, mark='')[0],                   # no certificate
                      self.request(server, code, keyHash='1' * 64)[0]):         # a proof for another key
            answers.append(self.send(server, wrong))
        self.assertEqual([a[0] for a in answers], [403] * 4)
        self.assertEqual(len({json.dumps(a) for a in answers}), 1)
        self.assertEqual(answers[0][1]['code'], 'code')
        self.assertEqual(self.computers(server), [])

    def test_five_wrong_codes_stop_all_for_a_while(self):
        server = self.start()
        good, _ = self.request(server, self.code(server)[1]['code'])
        for _ in range(5):
            self.assertEqual(self.send(server, self.request(server, '000000000000')[0])[0], 403)
        self.assertEqual(self.send(server, good)[0], 429)
        with mock.patch.object(import_connect, 'PAUSE', 0):
            self.assertEqual(self.send(server, good)[0], 201)

    def test_a_request_with_a_mistake_is_no_wrong_code(self):
        server = self.start()
        good, _ = self.request(server, self.code(server)[1]['code'])
        for change in ({'app': 'tv'}, {'app': ['mac']}, {'keyHash': 'A' * 64}, {'proof': None}, {'generation': '1'}, {'more': 1}, {'albumId': 7}, {'name': 'x' * 61}, {'name': None}):
            self.assertEqual(self.send(server, {**good, **change})[0], 400, change)
        self.assertEqual(self.send(server, [1])[0], 400)
        for change in ({'albumId': '0' * 32}, {'generation': good['generation'] - 1}):
            self.assertEqual(self.send(server, {**good, **change})[0], 409, change)
        self.assertEqual(self.send(server, good)[0], 201)

    def test_never_over_plain_http(self):
        server = self.start()
        good, _ = self.request(server, self.code(server)[1]['code'])
        status, answer = self.send(server, good, apps=False)
        self.assertEqual((status, answer['code']), (403, 'encrypted'))
        self.assertEqual(self.send(server, good)[0], 201)

    def test_an_album_that_needs_no_port_takes_the_code_itself(self):
        server = self.start(needed=False)
        ident, _ = self.connected(server, mark='')
        self.assertEqual([c['id'] for c in self.computers(server)], [ident])
        self.assertIsNone(server.apps.port)

    def test_one_key_is_for_one_connection(self):
        server = self.start()
        first, second = self.people(server)[:2]
        _, body = self.connected(server, first)
        again, _ = self.request(server, self.code(server, second)[1]['code'], key=body['keyHash'])
        self.assertEqual(self.send(server, again)[0], 403)
        self.assertEqual(len(self.computers(server)), 1)

    def test_after_a_restore_the_computers_wait_for_an_administrator(self):
        server = self.start(needed=False)
        ident, body = self.connected(server, mark='')
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("UPDATE settings SET value=value+1 WHERE key='generation'")
        self.assertEqual([c['state'] for c in self.computers(server)], ['waiting'])
        self.assertEqual(self.send(server, {**body, 'generation': body['generation'] + 1}, apps=False)[0], 403)      # the code is gone
        for wrong in ([], 'x', [1], None):
            self.assertEqual(self.ask(server, '/api/admin/import/people/confirm', {'connections': wrong})[0], 400, wrong)
        self.assertEqual(self.ask(server, '/api/admin/import/people/confirm', {'connections': [ident, 'unknown']}), (200, {'ok': True}))
        self.assertEqual([c['state'] for c in self.computers(server)], ['active'])
        self.assertEqual(len(self.rows(server, "SELECT 1 FROM admin_log WHERE action='import-confirm'")), 1)

    def test_only_an_administrator_sees_the_name_of_a_computer(self):
        server = self.start()
        body, _ = self.request(server, self.code(server)[1]['code'], name='Anna’s Mac')
        self.assertNotIn('Anna’s Mac', json.dumps(self.send(server, body), ensure_ascii=False))
        self.assertEqual([c['name'] for c in self.computers(server)], ['Anna’s Mac'])
        self.assertNotIn('Anna’s Mac', str(self.rows(server, 'SELECT * FROM admin_log')))

    def test_with_https_of_its_own_later_each_computer_needs_a_new_code(self):
        server = self.start()
        first, second = self.people(server)[:2]
        self.connected(server, first, name='Anna’s Mac')
        self.connected(server, first, name='Desk')
        self.connected(server, second)
        self.stop(server)
        server = self.start(needed=False)
        self.assertEqual([c['state'] for c in self.computers(server)], ['renew'] * 3)
        self.assertFalse(server.apps.codes.needed())
        # The same computer comes back: one line, not two. The others stay until somebody removes them.
        self.connected(server, first, name='Anna’s Mac', mark='')
        self.assertEqual(sorted((c['name'], c['state']) for c in self.computers(server)), [('', 'renew'), ('Anna’s Mac', 'active'), ('Desk', 'renew')])
        for computer in self.computers(server):
            self.ask(server, '/api/admin/import/people/disconnect', {'connection': computer['id']})
        self.assertEqual(self.computers(server), [])

    def test_a_new_certificate_or_a_removed_person_ends_the_connection(self):
        server = self.start()
        self.connected(server)
        self.stop(server)
        Path(server.apps.path).unlink()         # as after a restore into a new folder
        server = self.start()
        self.assertEqual([c['state'] for c in self.computers(server)], ['renew'])
        self.assertIsNone(server.apps.port)
        self.assertFalse(Path(server.apps.path).exists())       # nothing opened, not even for a moment
        self.connected(server)
        self.assertEqual([c['state'] for c in self.computers(server)], ['renew', 'active'])
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("UPDATE import_connection SET member='nobody'")
        self.assertEqual(self.computers(server), [])

    def test_only_an_administrator_ends_or_confirms(self):
        server = self.start()
        ident, _ = self.connected(server)
        for path, payload in (('disconnect', {'connection': ident}), ('confirm', {'connections': [ident]})):
            self.assertEqual(self.ask(server, '/api/admin/import/people/' + path, payload, admin=False)[0], 401)
            self.assertEqual(self.ask(server, '/api/admin/import/people/' + path, payload, apps=True)[0], 404)
        self.assertEqual(len(self.computers(server)), 1)


class KeyTests(ConnectTests):
    """A call with the key of a connection (section 3)."""

    def joined(self, server, member=None):
        key = secrets.token_urlsafe(32)
        ident, _ = self.connected(server, member, key=hashlib.sha256(key.encode()).hexdigest(), **({} if server.apps.needed else {'mark': ''}))
        return ident, key

    def call(self, server, key, path='/api/import/known', payload=None, *, apps=True, kind='Bearer'):
        payload = {'source': 'apple-photos', 'library': 'one', 'photos': [{'id': 'a', 'rev': '2026-01-01T10:00:00Z'}]} if payload is None and path.endswith('known') else payload
        return self.ask(server, path, payload, apps=apps, admin=False, more={'Authorization': f'{kind} {key}'})

    def test_the_album_takes_the_sender_from_the_key(self):
        server = self.start()
        first, second = self.people(server)[:2]
        ident, key = self.joined(server, second)
        self.assertIsNone(self.computers(server)[0]['used'])
        batch = {'source': 'apple-photos', 'library': 'one', 'sender': first}
        status, made = self.call(server, key, '/api/import/batches', batch)
        self.assertEqual(status, 201)
        kept = json.loads(self.rows(server, 'SELECT payload FROM upload_batches')[0][0])['import']
        self.assertEqual((kept['sender'], kept['connection']), (second, ident))
        status, seen = self.call(server, key, '/api/uploads/batches/' + made['id'])
        self.assertEqual((status, set(seen['import'])), (200, {'source', 'library'}))
        self.assertTrue(self.computers(server)[0]['used'])
        # Without a key everything stays as it was.
        status, made = self.ask(server, '/api/import/batches', batch, admin=False)
        self.assertEqual(status, 201)
        kept = json.loads(self.rows(server, f"SELECT payload FROM upload_batches WHERE id='{made['id']}'")[0][0])['import']
        self.assertEqual((kept['sender'], 'connection' in kept), (first, False))

    def test_a_key_that_ended_never_sends_without_a_name(self):
        server = self.start()
        self.code(server, self.people(server)[1])       # keeps the port open
        ident, key = self.joined(server)
        self.assertEqual(self.call(server, key)[0], 200)
        for wrong in ('x', '', secrets.token_urlsafe(32), key + 'A', key[:-1]):
            status, answer = self.call(server, wrong)
            self.assertEqual((status, answer['code']), (401, 'key'), wrong)
        self.assertEqual(self.call(server, 'x', '/api/import/info')[0], 200)
        self.ask(server, '/api/admin/import/people/disconnect', {'connection': ident})
        for path, payload in (('/api/import/known', None), ('/api/import/batches', {'source': 'apple-photos', 'library': 'one'}), ('/api/uploads/status', None)):
            self.assertEqual(self.call(server, key, path, payload)[1].get('code'), 'key', path)
        self.assertEqual(self.rows(server, 'SELECT 1 FROM upload_batches'), [])

    def test_a_key_travels_only_over_the_encrypted_port(self):
        server = self.start()
        _, key = self.joined(server)
        status, answer = self.call(server, key, apps=False)
        self.assertEqual((status, answer['code']), (403, 'encrypted'))

    def test_another_kind_of_password_is_not_ours(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.assertEqual(self.call(server, 'dTpw', apps=False, kind='Basic')[0], 200)
        self.assertEqual(self.call(server, key, apps=False, kind='bearer')[0], 200)
        self.assertEqual(self.call(server, 'x', apps=False, kind='bearer')[0], 401)

    def test_a_key_gives_no_other_right(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        for path in ('/api/admin/import/people', '/api/admin/members', '/api/uploads/batches'):
            self.assertEqual(self.call(server, key, path, apps=False)[0], 401, path)

    def test_after_a_restore_it_waits_and_after_a_change_of_the_certificate_it_ends(self):
        server = self.start(needed=False)
        ident, key = self.joined(server)
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("UPDATE settings SET value=value+1 WHERE key='generation'")
        status, answer = self.call(server, key, apps=False)
        self.assertEqual((status, answer['code']), (403, 'waiting'))
        self.ask(server, '/api/admin/import/people/confirm', {'connections': [ident]})
        self.assertEqual(self.call(server, key, apps=False)[0], 200)
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("UPDATE import_connection SET fingerprint='00'")
        self.assertEqual(self.call(server, key, apps=False)[1]['code'], 'key')
        with contextlib.closing(server.store.connect()) as db, db:
            db.execute("UPDATE import_connection SET fingerprint='',member='nobody'")
        self.assertEqual(self.call(server, key, apps=False)[1]['code'], 'key')

    def test_info_offers_codes_only_when_an_app_can_use_one(self):
        server = self.start()
        told = lambda: {k: v for k, v in self.ask(server, '/api/import/info', admin=False)[1].items() if k in ('people', 'secure')}
        self.code(server)
        with mock.patch.object(import_codes, 'OFFERED', False):
            self.assertEqual(told(), {})
        with mock.patch.object(import_codes, 'OFFERED', True):
            self.assertEqual(told(), {})        # no administrator
            server.admin.accounts.configured = lambda: True
            self.assertEqual(told(), {'people': 1, 'secure': {'port': server.apps.port}})
            self.ask(server, '/api/admin/import/people/code/cancel', {'member': self.people(server)[0]})
            self.assertEqual(told(), {})
            server.apps.needed = False
            self.assertEqual(told(), {'people': 1})


for name in dir(test_apps_port.PortTests):
    if name.startswith('test_') and name not in vars(ConnectTests):
        setattr(ConnectTests, name, None)       # they run in test_apps_port.py
for name in dir(ConnectTests):
    if name.startswith('test_') and name not in vars(KeyTests):
        setattr(KeyTests, name, None)


if __name__ == '__main__':
    unittest.main()
