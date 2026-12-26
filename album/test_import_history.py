"""Up to which day a person's photos are in the album (hosting/import_history.py), and an import of Preview 5 beside it.
Fixtures/LastImport.json is shared with the import apps: a day never passes a photo that did not arrive."""
import contextlib
import datetime
import http.client
import io
import json
import secrets
import time
import unittest
from pathlib import Path
from unittest import mock

import test_import_connect
import test_uploads as pictures
from hosting import import_history as h, video_backup

FIXTURES = Path(__file__).resolve().parent.parent / 'Fixtures'
TABLE = json.loads((FIXTURES / 'LastImport.json').read_text(encoding='utf-8'))
PREVIEW_5 = json.loads((FIXTURES / 'ImportPreview5.json').read_text(encoding='utf-8'))['calls']
ROUTE = '/api/import/history'


def form(value):
    """The names in an answer without its values. Of a list the first item counts."""
    if isinstance(value, dict):
        return {k: form(v) for k, v in sorted(value.items())}
    return [form(value[0])] if isinstance(value, list) and value else [] if isinstance(value, list) else True


class RuleTests(unittest.TestCase):
    def test_the_days_move_as_in_the_import_apps(self):
        for case in TABLE['after']['cases']:
            said, before = case['import'], case['before']
            read = said['read']
            if said.get('export'):      # the app knows only what is in the export
                read = said.get('newest') if said.get('newest', '9999') <= read else None
            with self.subTest(case['id']):
                if read is None:
                    self.assertEqual(case['after'], before)     # the app leaves out the whole call
                    continue
                reach = min(read, said.get('end', read))
                whole = {'photos': said['media'] != 'videos', 'videos': said['media'] != 'photos' and said.get('videosDone', True)}
                body = {'start': said.get('start'), 'reach': reach, 'members': [], 'minimum': 1,
                        **{k: whole[k] and said.get('finished', True) and k not in said.get('leftOut', []) for k in h.KINDS}}
                days = {**h.empty(), **{k: {'from': None, 'to': d} for k, d in before.items()}}
                after = h.after(days, body, set(), h.told(0))
                self.assertEqual({k: after[k]['to'] for k in h.KINDS if after[k]}, case['after'])

    def test_the_first_day_without_a_gap(self):
        kept = {'from': '2024-01-01', 'to': '2026-12-01'}
        for start, reach, first in ((None, '2026-12-15', None), (None, '2023-06-01', '2024-01-01'), ('2020-01-01', '2024-01-01', '2020-01-01'),
                                    ('2020-01-01', '2023-12-31', '2024-01-01'), ('2026-11-01', '2026-12-15', '2024-01-01')):
            self.assertEqual(h.moved(kept, start, reach)['from'], first, (start, reach))

    def test_with_a_gap_the_earlier_range_counts(self):
        early, late = {'from': None, 'to': '2025-01-01'}, {'from': '2026-01-01', 'to': '2026-12-01'}
        self.assertEqual(h.together(early, late), early)
        self.assertEqual(h.together(late, early), early)
        self.assertEqual(h.together(early, {'from': '2024-12-01', 'to': '2026-12-01'}), {'from': None, 'to': '2026-12-01'})
        self.assertEqual(h.together(None, late), late)

    def test_an_import_of_the_last_days_does_not_add_a_person_to_the_years_before(self):
        kept = {**h.empty(), 'photos': {'from': None, 'to': '2026-12-01'}, 'members': ['anna'], 'minimum': 1}
        body = {'start': '2026-11-01', 'reach': '2026-12-15', 'photos': True, 'videos': False, 'members': ['anna', 'leo'], 'minimum': 1}
        self.assertEqual(h.after(kept, body, set(), h.told(0))['members'], ['anna'])
        self.assertEqual(h.after(kept, {**body, 'start': None}, set(), h.told(0))['members'], ['anna', 'leo'])

    def test_an_import_of_old_years_does_not_add_a_person_to_the_years_after(self):
        body = {'start': None, 'reach': '2015-12-31', 'photos': True, 'videos': False, 'members': ['anna', 'leo'], 'minimum': 1}
        for first in (None, '2010-01-01', '2024-01-01'):
            kept = {**h.empty(), 'photos': {'from': first, 'to': '2026-12-01'}, 'members': ['anna'], 'minimum': 2}
            with self.subTest(first):
                said = h.after(kept, body, set(), h.told(0))
                self.assertEqual((said['members'], said['minimum']), (['anna'], 2))
                said = h.after(kept, {**body, 'reach': '2026-12-01'}, set(), h.told(0))
                self.assertEqual((said['members'], said['minimum']), (['anna', 'leo'], 1))

    def test_a_videos_only_import_for_fewer_people_narrows_the_member_list(self):
        # Library already has photos for anna & leo; a videos-only import for anna alone must narrow members.
        kept = {**h.empty(), 'photos': {'from': None, 'to': '2026-12-01'}, 'members': ['anna', 'leo'], 'minimum': 1}
        body = {'start': None, 'reach': '2026-12-01', 'photos': False, 'videos': True, 'members': ['anna'], 'minimum': 1}
        said = h.after(kept, body, set(), h.told(0))
        self.assertEqual((said['members'], said['minimum']), (['anna'], 1))
        # Videos-only with a wider member list must not claim the earlier photos covered the extra person.
        wider = h.after(kept, {**body, 'members': ['anna', 'leo', 'max']}, set(), h.told(0))
        self.assertEqual((wider['members'], wider['minimum']), (['anna', 'leo'], 1))
        # Stricter minimum on a videos-only import raises minimum.
        stricter = h.after(kept, {**body, 'members': ['anna', 'leo'], 'minimum': 2}, set(), h.told(0))
        self.assertEqual((stricter['members'], stricter['minimum']), (['anna', 'leo'], 2))
        # Library with only videos: full-range videos-only can replace members; partial range narrows only.
        only_v = {**h.empty(), 'videos': {'from': None, 'to': '2026-12-01'}, 'members': ['anna'], 'minimum': 1}
        self.assertEqual(h.after(only_v, {**body, 'start': '2026-11-01', 'reach': '2026-12-15', 'members': ['anna', 'leo']}, set(), h.told(0))['members'], ['anna'])
        self.assertEqual(h.after(only_v, {**body, 'start': None, 'reach': '2026-12-15', 'members': ['anna', 'leo']}, set(), h.told(0))['members'], ['anna', 'leo'])


class HistoryTests(test_import_connect.KeyTests):
    def setUp(self):
        super().setUp()
        self.today = datetime.datetime.now(datetime.timezone.utc).date()

    def body(self, server, **changes):
        scope = self.ask(server, '/api/import/info', admin=False)[1]
        return {'albumId': scope['albumId'], 'generation': scope['generation'], 'source': 'apple-photos', 'library': 'one', 'start': None,
                'reach': '2026-12-01', 'photos': True, 'videos': False, 'members': self.people(server)[:1], 'minimum': 1, **changes}

    def report(self, server, key, **changes):
        return self.call(server, key, ROUTE, self.body(server, **changes), apps=server.apps.needed)

    def days(self, server, key, library='one'):
        status, answer = self.call(server, key, ROUTE, apps=server.apps.needed)
        self.assertEqual(status, 200)
        found = [e for e in answer['libraries'] if e['library'] == library]
        return found[0] if found else None

    def batch(self, server, key, run, names, *, queue=True, broken=(), **spec):
        """One batch of real pictures, as an app sends it. `broken`: names whose file is not a picture."""
        call = lambda path, payload: self.call(server, key, path, payload, apps=server.apps.needed)
        ident = call('/api/import/batches', {'source': 'apple-photos', 'library': 'one', **spec})[1]['id']
        for seed, name in enumerate(names):
            content = b'no picture' if name in broken else pictures.photo_at(sum(name.encode()) % 40, '2024-06-11T08:30:00')
            server.uploads.receive(ident, name, name + '.jpg', io.BytesIO(content), len(content))
        if queue:
            status, _ = call(f'/api/import/batches/{ident}/queue',
                             {'run': run, 'photos': [{'id': n, 'members': self.people(server)[:1]} for n in names]})
            self.assertEqual(status, 202)
        return ident

    def seal(self, server, key, run, count):
        return self.call(server, key, '/api/import/runs/status', {'run': run, 'seal': count}, apps=server.apps.needed)

    def settled(self, server, key, run):
        for _ in range(300):
            state = self.call(server, key, '/api/import/runs/status', {'run': run}, apps=server.apps.needed)[1]
            if state['state'] in ('complete', 'attention'):
                return state
            time.sleep(.05)
        self.fail('the run did not end')

    def test_only_a_connected_computer_asks_and_only_for_its_person(self):
        server = self.start(needed=False)
        first, second = self.people(server)[:2]
        (_, anna), (_, ben) = self.joined(server, first), self.joined(server, second)
        for payload in (None, self.body(server)):
            status, answer = self.ask(server, ROUTE, payload, admin=False)
            self.assertEqual((status, answer['code']), (401, 'key'))
        self.assertEqual(self.report(server, anna)[0], 200)
        self.assertEqual(self.days(server, anna)['photos'], {'from': None, 'to': '2026-12-01'})
        self.assertIsNone(self.days(server, ben))                                   # the same library id, another person
        self.assertEqual(self.report(server, ben, continues={'source': 'apple-photos', 'library': 'two'})[0], 404)
        self.assertEqual(self.report(server, ben, library='two', continues={'source': 'apple-photos', 'library': 'one'})[0], 404)

    def test_over_the_encrypted_port(self):
        server = self.start()
        _, key = self.joined(server)
        self.assertEqual(self.report(server, key)[0], 200)
        self.assertEqual(self.days(server, key)['photos']['to'], '2026-12-01')
        self.assertEqual(self.call(server, key, ROUTE, apps=False)[1]['code'], 'encrypted')

    def test_the_day_moves_only_when_every_photo_arrived_and_was_checked(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.report(server, key, reach='2026-11-01')
        run = secrets.token_hex(16)
        self.batch(server, key, run, ['a', 'b'])
        # The connection breaks here: the second batch never comes, and nothing says that this was all.
        status, answer = self.report(server, key, run=run)
        self.assertEqual((status, answer['photos']['to']), (202, '2026-11-01'))
        server.uploads.wake.set()
        time.sleep(.5)
        self.assertEqual(self.days(server, key)['photos']['to'], '2026-11-01')
        self.batch(server, key, run, ['c'])
        self.assertEqual(self.seal(server, key, run, 2)[0], 400)                    # the app counts three
        self.assertEqual(self.days(server, key)['photos']['to'], '2026-11-01')
        self.assertEqual(self.seal(server, key, run, 3)[0], 200)
        self.assertEqual(self.settled(server, key, run)['failed'], 0)
        found = self.days(server, key)      # the app was closed long ago
        self.assertEqual((found['photos']['to'], found['last']['added'] + found['last']['waiting'] + found['last']['already']), ('2026-12-01', 3))
        self.assertEqual(self.report(server, key, run=run, reach='2026-12-20')[1], found)       # the same run again

    def test_a_photo_that_did_not_arrive_whole_holds_the_day(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.report(server, key, reach='2026-11-01')
        run = secrets.token_hex(16)
        self.batch(server, key, run, ['a', 'b'], broken=['b'])
        self.seal(server, key, run, 2)
        self.settled(server, key, run)
        status, answer = self.report(server, key, run=run)
        self.assertEqual((status, answer['photos']['to'], answer['last']['failed']), (200, '2026-11-01', 1))
        # An import that begins after the kept day cannot jump over it, and one with all photos can.
        self.assertEqual(self.report(server, key, start='2026-12-01', reach='2026-12-10')[1]['photos']['to'], '2026-11-01')
        again = secrets.token_hex(16)
        self.batch(server, key, again, ['b'])
        self.seal(server, key, again, 1)
        self.settled(server, key, again)
        self.assertEqual(self.report(server, key, run=again, start='2026-11-01', reach='2026-12-10')[1]['photos']['to'], '2026-12-10')

    def test_a_later_import_waits_for_an_earlier_one_only_when_it_has_to(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.report(server, key, reach='2026-11-01')
        first, second = secrets.token_hex(16), secrets.token_hex(16)
        self.batch(server, key, first, ['a'])
        self.batch(server, key, second, ['b'])
        self.assertEqual(self.report(server, key, run=first, start='2026-11-01', reach='2026-11-20')[0], 202)
        self.seal(server, key, second, 1)
        self.settled(server, key, second)
        self.assertEqual(self.report(server, key, run=second, start='2026-11-15', reach='2026-12-01')[0], 202)
        self.assertEqual(self.days(server, key)['photos']['to'], '2026-11-01')
        self.seal(server, key, first, 1)
        self.settled(server, key, first)
        self.assertEqual(self.days(server, key)['photos']['to'], '2026-12-01')

    def test_a_run_of_somebody_else_moves_nothing(self):
        server = self.start(needed=False)
        first, second = self.people(server)[:2]
        (_, anna), (_, ben) = self.joined(server, first), self.joined(server, second)
        run = secrets.token_hex(16)
        self.batch(server, ben, run, ['a'])
        self.seal(server, ben, run, 1)
        for wrong in ({'run': run}, {'run': secrets.token_hex(16)}, {'run': 'x'}):
            self.assertEqual(self.report(server, anna, **wrong)[0], 400)
        self.assertEqual(self.report(server, ben, run=run, library='two')[0], 400)
        self.assertIsNone(self.days(server, anna))

    def test_what_is_wrong_with_a_report(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        late = (self.today + datetime.timedelta(days=2)).isoformat()
        for wrong in ({'reach': late}, {'reach': '2026-13-01'}, {'reach': None}, {'start': '1'}, {'photos': 1}, {'minimum': 3}, {'members': 'anna'},
                      {'members': [1]}, {'library': 'a b'}, {'more': 1}, {'continues': {'source': 'folder', 'library': 'x'}},
                      {'continues': {'source': 'apple-photos', 'library': 'one'}}):
            self.assertEqual(self.report(server, key, **wrong)[0], 400, wrong)
        self.assertEqual(self.report(server, key, generation=99), (409, {'refresh': True}))
        self.assertIsNone(self.days(server, key))
        self.assertEqual(self.report(server, key, members=[self.people(server)[0], 'stranger'])[1]['members'], self.people(server)[:1])

    def test_the_same_library_on_a_new_computer(self):
        server = self.start(needed=False)
        member = self.people(server)[0]
        _, old = self.joined(server, member)
        self.report(server, old)
        _, new = self.joined(server, member)
        before = {'source': 'apple-photos', 'library': 'one'}
        for _ in range(2):          # the first answer was lost
            status, answer = self.report(server, new, library='two', continues=before, start='2026-11-01', reach='2026-12-20')
            self.assertEqual((status, answer['photos']), (200, {'from': None, 'to': '2026-12-20'}))
        self.assertIsNone(self.days(server, new, 'one'))
        self.report(server, new, library='three', start='2026-12-01', reach='2026-12-20')       # another library
        self.assertEqual(self.days(server, new, 'three')['photos']['from'], '2026-12-01')
        self.assertEqual(self.days(server, new, 'two')['photos']['to'], '2026-12-20')

    def test_a_new_computer_as_in_the_import_apps(self):
        """The table says what the app sends and what the album keeps then."""
        server = self.start(needed=False)
        member = self.people(server)[0]
        _, key = self.joined(server, member)
        # The table has two people of its own.
        names = dict(zip(('anna', 'leo'), self.people(server)))
        real = lambda entry: {**entry, 'members': [names[m] for m in entry['members']]}
        for case in TABLE['computers']['cases']:
            with self.subTest(case['id']):
                with contextlib.closing(server.store.connect()) as db, db:
                    h.tables(db)
                    db.execute('DELETE FROM import_days')
                    for entry in map(real, case['kept']):
                        days = {k: entry[k] for k in ('photos', 'videos', 'members', 'minimum')}
                        h.save(db, member, entry['source'], entry['library'], {**days, 'last': None})
                said = real(case['report'])
                for _ in range(2):      # the answer got lost
                    self.assertEqual(self.report(server, key, source=case['source'], library='new', **said)[0], 200)
                found = self.call(server, key, ROUTE, apps=False)[1]['libraries']
                place = lambda entry: (entry['source'], entry['library'])
                self.assertEqual([{k: v for k, v in e.items() if k != 'last'} for e in found], sorted(map(real, case['after']), key=place))

    def test_a_video_that_a_restore_could_not_bring_is_looked_for_again(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.report(server, key, videos=True)
        self.assertEqual(self.days(server, key)['videos']['to'], '2026-12-01')
        with mock.patch.object(video_backup, 'lost', lambda *_: {'x'}):
            found = self.days(server, key)
            self.assertEqual((found['videos'], found['photos']['to']), (None, '2026-12-01'))
        self.assertEqual(self.days(server, key)['videos']['to'], '2026-12-01')

    def family(self, server, change):
        members = [dict(m) for m in server.store.site_settings()['members']]
        server.admin.save_members(change(members))

    def test_who_leaves_the_list_and_comes_back_begins_anew(self):
        server = self.start(needed=False)
        member = self.people(server)[1]
        _, key = self.joined(server, member)
        self.report(server, key)
        kept = [dict(m) for m in server.store.site_settings()['members']]
        self.family(server, lambda members: [m for m in members if m['id'] != member])
        self.assertEqual(self.call(server, key, ROUTE, apps=False)[0], 401)
        self.family(server, lambda _: kept)
        self.assertEqual(self.call(server, key, ROUTE, apps=False)[0], 401)         # the old key does not come back
        _, key = self.joined(server, member)
        self.assertIsNone(self.days(server, key))

    def test_two_entries_of_one_person_are_merged_with_computers_and_days(self):
        server = self.start(needed=False)
        first, second = self.people(server)[:2]
        (_, one), (_, two) = self.joined(server, first), self.joined(server, second)
        self.report(server, one, reach='2026-11-01', members=[first, second])
        self.report(server, two, library='two')

        def merge(members):
            into, gone = (next(m for m in members if m['id'] == i) for i in (first, second))
            into['aliases'] = [*into['aliases'], *gone['aliases']]
            return [m for m in members if m['id'] != second]
        self.family(server, merge)
        status, answer = self.call(server, two, ROUTE, apps=False)
        self.assertEqual((status, answer['member'], [e['library'] for e in answer['libraries']]), (200, first, ['one', 'two']))
        self.assertEqual(self.days(server, two, 'one')['members'], [first])

    def test_the_app_of_preview_5_sends_as_before(self):
        """What its engine really sent, to an album where another computer is connected for the same person."""
        server = self.start()
        member = self.people(server)[0]
        _, key = self.joined(server, member)
        self.report(server, key, library='LIBRARY-1')
        before = self.days(server, key, 'LIBRARY-1')
        values = {'{run}': secrets.token_hex(16), '{member}': member}
        for number, said in enumerate(PREVIEW_5):
            text = json.dumps(said)
            for name, value in values.items():
                text = text.replace(name, value)
            call = json.loads(text)
            photo = pictures.photo_at(number, '2024-06-11T08:30:00') if call['path'].endswith('/files') else None
            for _ in range(300):
                with contextlib.closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=20)) as connection:
                    connection.request(call['method'], call['path'], photo or (call['body'] and json.dumps(call['body'])), call['headers'])
                    answer = connection.getresponse()
                    status, body = answer.status, json.loads(answer.read())
                if status == 200 and 'processing' in call['answer'] and body['state'] != 'complete':
                    time.sleep(.05)     # the app asks again, too
                    continue
                break
            self.assertEqual(status, call['status'], call['path'])
            if call['path'] == '/api/import/info':
                self.assertEqual({name: form(body).get(name) for name in call['answer']}, call['answer'])
                self.assertEqual(set(body) & {'people', 'secure'}, set())
            else:
                self.assertEqual(form(body), call['answer'], call['path'])
            if call['path'] == '/api/import/batches':
                values['{batch}'] = body['id']
        self.assertEqual((body['published'], [f['status'] for f in body['files']]), (True, ['published'] * 4))
        kept = json.loads(self.rows(server, 'SELECT payload FROM upload_batches')[0][0])['import']
        kept.pop('newEvents')
        self.assertEqual(kept, {'source': 'apple-photos', 'library': 'LIBRARY-1', 'sender': member})
        self.assertEqual(self.days(server, key, 'LIBRARY-1'), before)       # a label moves nobody's day
        self.assertEqual(self.rows(server, 'SELECT 1 FROM import_report'), [])
        self.assertEqual(self.ask(server, '/api/admin/import/people')[1]['unnamed'], 1)

    def test_an_administrator_sees_the_libraries(self):
        server = self.start(needed=False)
        _, key = self.joined(server)
        self.report(server, key)
        answer = self.ask(server, '/api/admin/import/people')[1]
        self.assertEqual(answer['people'][0]['libraries'], [self.days(server, key)])
        self.assertEqual(answer['unnamed'], 0)


for name in dir(test_import_connect.KeyTests):
    if name.startswith('test_') and name not in vars(HistoryTests):
        setattr(HistoryTests, name, None)       # they run in test_import_connect.py


if __name__ == '__main__':
    unittest.main()
