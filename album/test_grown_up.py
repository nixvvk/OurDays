"""Ask once who is grown-up: storage with since year, revision check, member cleanup, exam/near/eligible_age/look/plan, and re-comparison."""
from contextlib import closing
from datetime import datetime
import json
import sqlite3
import unittest
from unittest.mock import patch

from hosting import face_audit, grown_up, people_generation, people_input, processing_backup
from hosting.shared_edits import opened
from test_admin_base import AdminBase, HAVE_IMAGES

try:
    import numpy as np
    from recognition import library_exam, look as look_mod
    from recognition.matcher import Rule
    from recognition.plan import plan as plan_faces
    HAVE_RECOGNITION = True
except ModuleNotFoundError:
    HAVE_RECOGNITION = False

URL = '/api/admin/grown-up'


class RecognitionGrownUpTests(unittest.TestCase):
    @unittest.skipUnless(HAVE_RECOGNITION, 'optional recognition dependencies')
    def test_near_honours_since_year_and_falls_back_before_it(self):
        old_examples = [2009 * 12 + 1, 2010 * 12 + 6, 2011 * 12 + 3]
        # From since (2009) onward: accepted across decades.
        self.assertFalse(library_exam.near(None, 2025 * 12 + 5, old_examples))
        self.assertTrue(library_exam.near('adult:2009', 2025 * 12 + 5, old_examples))
        self.assertTrue(library_exam.near('adult:2009', 2009 * 12, old_examples))
        # Before since (1985): treated as without a birthday (12-month window).
        self.assertFalse(library_exam.near('adult:2009', 1985 * 12 + 5, old_examples))
        self.assertTrue(library_exam.near('adult:2009', 1985 * 12 + 5, [1985 * 12 + 1, 1986 * 12 + 2]))
        # Undated photos remain rejected.
        self.assertFalse(library_exam.near('adult:2009', 0, old_examples))

    def test_eligible_age_honours_since_year_and_falls_back_before_it(self):
        # From since (2009) onward: camera-dated photos pass without verified years.
        self.assertTrue(face_audit.eligible_age({'date': '2009-01-01'}, 'adult:2009', set()))
        self.assertTrue(face_audit.eligible_age({'date': '2025-07-04'}, 'adult:2009', set()))
        self.assertFalse(face_audit.eligible_age({'date': '2009-07-04'}, None, set()))
        # Before since (1985): treated as without a birthday (requires verified year).
        self.assertFalse(face_audit.eligible_age({'date': '1985-06-15'}, 'adult:2009', set()))
        self.assertTrue(face_audit.eligible_age({'date': '1985-06-15'}, 'adult:2009', {1985}))
        # Guessed or missing dates stay rejected even after since.
        for bad in ({'date': '2009-07-04', 'dateFrom': 'estimated'},
                    {'date': '2009-07-04', 'dateFrom': 'unknown'},
                    {'date': '2009-07-04', 'dateFrom': 'event'},
                    {'date': ''},
                    {}):
            self.assertFalse(face_audit.eligible_age(bad, 'adult:2009', set()), bad)

    def test_effective_born_prefers_real_birthday_over_adult_since(self):
        self.assertEqual(grown_up.effective_born('a', {'a': '2014-05-01'}, {'a': 2009}), '2014-05-01')
        self.assertEqual(grown_up.effective_born('a', {}, {'a': 2009}), 'adult:2009')
        self.assertIsNone(grown_up.effective_born('a', {}, {}))

    @unittest.skipUnless(HAVE_RECOGNITION, 'optional recognition dependencies')
    def test_exam_plan_and_look_honour_since_and_reject_before_since(self):
        unit = np.eye(128, dtype=np.float32)
        photos, faces, labels = {}, {}, {}
        for i, name in enumerate('abcd'):
            for n in range(220):
                p = f'{name}-{n}'
                year = 2009 if n < 110 else 2024
                photos[p] = dict(year=year, month=year * 12 + 5, event=f'{name}-{n}')
                faces[p, 0] = dict(strong=True, vector=unit[i])
                labels[p, 0] = (name, 'single')
        limits = Rule(.68, .10, .40)
        res_adult = library_exam.examine(photos, faces, labels, list('abcd'), limits, {'a': 'adult:2009'})
        self.assertTrue(res_adult['a']['passed'])
        self.assertEqual(res_adult['a']['checked'], 220)

        # plan(): 2025 photo is sure from 2009 examples with adultSince=2009, but 1985 photo before since is NOT sure.
        p_photos, p_readings, dims = [], {}, {}
        for n in range(5):
            pid = f'ref-{n}'
            p_photos.append(dict(photo=pid, event=f'ev-{n}', named=True, names=['a'], year=2009, month=2009 * 12 + 1, ineligible=[]))
            p_readings[pid] = [dict(x=.5, y=.5, size=.2, usable=True, strong=True, vector=unit[0])]
            dims[pid] = (1000, 1000)
        for pid, yr in (('query-after', 2025), ('query-before', 1985)):
            p_photos.append(dict(photo=pid, event=f'ev-{pid}', named=False, names=[], year=yr, month=yr * 12 + 6, ineligible=[]))
            p_readings[pid] = [dict(x=.5, y=.5, size=.2, usable=True, strong=True, vector=unit[0])]
            dims[pid] = (1000, 1000)
        rule = dict(version='review-2', score=.68, margin=.10, line=.40, calibrate=True)
        out_plain = plan_faces(dict(interface=2, photos=p_photos, people=[dict(id='a', kind='member', born=None)],
                                    rule=rule, saved=[], hints=[]), p_readings, dims)
        out_adult = plan_faces(dict(interface=2, photos=p_photos, people=[dict(id='a', kind='member', born=None, adultSince=2009)],
                                    rule=rule, saved=[], hints=[]), p_readings, dims)
        self.assertNotIn('sure', next(r for r in out_plain['faces'] if r['photo'] == 'query-after'))
        self.assertEqual(next(r for r in out_adult['faces'] if r['photo'] == 'query-after').get('sure'), 'a')
        self.assertNotIn('sure', next(r for r in out_adult['faces'] if r['photo'] == 'query-before'))

        # look.judge(): 2025 photo -> FAMILY; guessed photo -> FAMILY; 1985 photo before since -> UNSURE (not FAMILY).
        examples = [('a', f'e{n}', 2009 * 12 + 1, unit[0]) for n in range(12)]
        known = look_mod.learn(examples, {'a': 'adult:2009'})
        face = type('F', (), {'vector': unit[0], 'usable': lambda self, reference=True: True})()
        self.assertEqual(look_mod.judge([face], known, look_mod.Ask(frozenset({'a'}), frozenset(), 1, 2025 * 12 + 6, False)), look_mod.FAMILY)
        self.assertEqual(look_mod.judge([face], known, look_mod.Ask(frozenset({'a'}), frozenset(), 1, 2025 * 12 + 6, True)), look_mod.FAMILY)
        self.assertEqual(look_mod.judge([face], known, look_mod.Ask(frozenset({'a'}), frozenset(), 1, 1985 * 12 + 6, False)), look_mod.UNSURE)


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class GrownUpApiTests(AdminBase):
    uploads = True

    def sql(self, statement, *values):
        with opened(self.server.admin.store.db) as db:
            db.execute(statement, values)
            db.commit()

    def set_family_with_pet(self):
        members = [
            {'id': 'anna', 'name': {'en': 'Anna', 'uk': 'Анна'}, 'aliases': ['Anna'], 'group': 'family'},
            {'id': 'mark', 'name': {'en': 'Mark', 'uk': 'Марк'}, 'aliases': ['Mark'], 'group': 'family'},
            {'id': 'leo', 'name': {'en': 'Leo', 'uk': 'Лео'}, 'aliases': ['Leo'], 'group': 'family'},
            {'id': 'rex', 'name': {'en': 'Rex', 'uk': 'Рекс'}, 'aliases': ['Rex'], 'group': 'pets', 'kind': 'pet'},
        ]
        self.sql("INSERT OR REPLACE INTO settings VALUES('members',?,?)", json.dumps(members), '2026-01-01T00:00:00Z')

    def test_says_because_of_whom_the_album_still_asks(self):
        self.assertEqual(self.request(URL)[0], 401)
        self.login()
        self.set_family_with_pet()
        unknown = lambda: {p['id']: (p['unknown'], p['unknownAge']) for p in self.request(URL)[1]['people']}
        self.assertEqual(unknown(), dict.fromkeys(('anna', 'mark', 'leo'), ([], [])))      # no index yet
        path = self.root/'index.sqlite3'
        with closing(sqlite3.connect(path)) as index, index:
            index.execute('CREATE TABLE summary(data)')
            index.execute('INSERT INTO summary VALUES(?)', (json.dumps({
                'leo': dict(exam=dict(unknown=['anna', 'gone'], unknownAge=['anna'])), 'anna': dict(exam=dict(checked=3)), 'mark': {}}),))
        people = self.server.admin.people
        with patch.object(people, 'path', path), patch.object(people, 'available', return_value=True):
            self.assertEqual(grown_up._exams(self.server.admin)['leo']['unknown'], ['anna', 'gone'])
            with patch.object(grown_up, '_face_crops', return_value={}):
                self.assertEqual(unknown(), dict(leo=(['anna'], ['anna']), anna=([], []), mark=([], [])))      # not who has left

    def test_requires_admin_session(self):
        self.assertEqual(self.request(URL)[0], 401)
        self.assertEqual(self.request(URL, {'action': 'later'})[0], 401)

    def test_overview_timing_default_unticked_and_pets_excluded(self):
        self.login()
        self.set_family_with_pet()
        for event in self.server.admin.store.events():
            self.sql("INSERT OR REPLACE INTO edits(id,payload,revision,updated_at) VALUES(?,?,1,'2026-01-01')",
                     event['id'], json.dumps({**event, 'deleted': True}))
        status, data = self.request(URL)
        self.assertEqual(status, 200)
        self.assertFalse(data['askOverview'])
        self.assertEqual([p['id'] for p in data['people']], ['anna', 'mark', 'leo'])
        self.assertTrue(all(p['grownUp'] is False for p in data['people']))

        self.sql("INSERT OR REPLACE INTO upload_files VALUES('u1','a','b1','p.jpg','s1','published','{}')")
        _, data = self.request(URL)
        self.assertTrue(data['askOverview'])
        self.sql("INSERT OR REPLACE INTO upload_files VALUES('u2','a','b2','q.jpg','s2','processing','{}')")
        _, data = self.request(URL)
        self.assertFalse(data['askOverview'])
        self.sql("DELETE FROM upload_files WHERE id='u2'")
        _, data = self.request(URL)
        self.assertTrue(data['askOverview'])

    def test_save_stores_since_reasks_on_older_photos_and_retriggers_comparison(self):
        self.login()
        self.set_family_with_pet()
        ev = {
            'id': 'ev-2009',
            'title': 'Summer',
            'start': '2009-08-15',
            'end': '2009-08-15',
            'photos': [{'id': 'p-2009', 'date': '2009-08-15', 'people': ['Anna']}],
        }
        self.sql("INSERT OR REPLACE INTO upload_events(id,payload) VALUES(?,?)", ev['id'], json.dumps(ev))
        self.sql("INSERT OR REPLACE INTO person_birthday VALUES('mark','1984-05-12')")
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('anna','library-1',1,200,0,'insufficient',0)")
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('mark','library-1',1,200,0,'paused',0)")
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('leo','library-1',1,200,0,'off',0)")

        _, initial = self.request(URL)
        with closing(self.server.admin.store.connect()) as db:
            rev_before = people_generation.revision(db)
            proof_empty = processing_backup.proof(db)['decisionsSHA256']
        snap_before = people_input.snapshot(self.server.admin)
        woken = []
        orig_set = self.server.uploads.wake.set

        # Invalid year is rejected cleanly.
        status, _ = self.request(URL, {'action': 'save', 'revision': initial['revision'], 'people': [
            {'id': 'anna', 'grownUp': False, 'birthYear': '2015-01-01'},
        ]})
        self.assertEqual(status, 400)

        # Save: anna grown-up (has 2009 photo -> since=2009), leo birthYear 2016, mark untouched full birthday.
        with patch.object(self.server.uploads.wake, 'set', side_effect=lambda: (woken.append(1), orig_set())):
            status, data = self.request(URL, {'action': 'save', 'revision': initial['revision'], 'people': [
                {'id': 'anna', 'grownUp': True, 'birthYear': ''},
                {'id': 'mark', 'grownUp': False, 'birthYear': ''},
                {'id': 'leo', 'grownUp': False, 'birthYear': '2016'},
            ]})
        self.assertEqual(status, 200, data)
        self.assertFalse(data['askOverview'])
        by_id = {p['id']: p for p in data['people']}
        self.assertTrue(by_id['anna']['grownUp'])
        self.assertEqual(by_id['anna']['grownSince'], 2009)
        self.assertEqual(by_id['anna']['birthday'], '')
        self.assertEqual(by_id['mark']['birthday'], '1984-05-12')
        self.assertTrue(by_id['mark']['hasFullBirthday'])
        self.assertEqual(by_id['leo']['birthday'], '2016')

        # Never invented a birthday for anna; person_grown_up keeps since=2009.
        self.assertEqual(self.server.admin.store.birthdays(), {'mark': '1984-05-12', 'leo': '2016'})
        self.assertEqual(self.server.admin.store.grown_ups(), {'anna': 2009})
        self.assertTrue(woken)
        with closing(self.server.admin.store.connect()) as db:
            rev_after = people_generation.revision(db)
            proof_after = processing_backup.proof(db)['decisionsSHA256']
            audits = dict(db.execute("SELECT member,total||':'||state FROM person_audit WHERE rule='library-1'"))
        self.assertGreater(rev_after, rev_before)
        self.assertNotEqual(proof_after, proof_empty)
        self.assertEqual(audits['anna'], '200:insufficient')
        self.assertEqual(audits['mark'], '200:paused')
        self.assertEqual(audits['leo'], '200:off')

        # Snapshot carries adultSince=2009 and no born.
        snap_after = people_input.snapshot(self.server.admin)
        self.assertNotEqual(snap_after.version, snap_before.version)
        self.assertEqual(snap_after.adults, {'anna': 2009})
        anna_entry = next(p for p in snap_after.data['people'] if p['id'] == 'anna')
        self.assertIsNone(anna_entry['born'])
        self.assertEqual(anna_entry.get('adultSince'), 2009)

        # A name from the blind check: visible_assignments accepts the 2009 photo and rejects the one of 1985 before `since`.
        with closing(self.server.admin.store.connect()) as db:
            db.execute("INSERT INTO person_audit VALUES('anna','blind',1,1000,238,'passed',1)")
            db.execute("INSERT INTO person_system VALUES(99,'p-after','anna','blind',1,0)")
            db.execute("INSERT INTO person_system VALUES(100,'p-before','anna','blind',1,0)")
            events = [{'id': 'e1', 'photos': [{'id': 'p-after', 'date': '2009-06-01'}, {'id': 'p-before', 'date': '1985-06-01'}]}]
            self.assertEqual(face_audit.visible_assignments(db, events, []), [('p-after', 'anna')])

        # Older 1985 photo of Anna arrives -> Overview asks once more, ONLY about Anna!
        ev_old = {
            'id': 'ev-1985',
            'title': 'Old box',
            'start': '1985-06-01',
            'end': '1985-06-01',
            'photos': [{'id': 'p-1985', 'date': '1985-06-01', 'people': ['Anna']}],
        }
        self.sql("INSERT OR REPLACE INTO upload_events(id,payload) VALUES(?,?)", ev_old['id'], json.dumps(ev_old))
        _, reask = self.request(URL)
        self.assertTrue(reask['askOverview'])
        self.assertEqual([p['id'] for p in reask['people'] if p['needsAsk']], ['anna'])
        status, updated = self.request(URL, {'action': 'save', 'revision': reask['revision'], 'people': [
            {'id': 'anna', 'grownUp': True, 'birthYear': ''},
        ]})
        self.assertEqual(status, 200, updated)
        self.assertFalse(updated['askOverview'])
        self.assertEqual(self.server.admin.store.grown_ups(), {'anna': 1985})

        # Member without dated photos gets current year as since.
        status, data = self.request(URL, {'action': 'save', 'revision': updated['revision'], 'people': [
            {'id': 'mark', 'grownUp': True, 'birthYear': ''},
        ]})
        self.assertEqual(status, 200)
        self.assertEqual(self.server.admin.store.grown_ups()['mark'], datetime.now().year)
        self.assertEqual(self.server.admin.store.birthdays()['mark'], '1984-05-12')

    def test_stale_revision_refuses_to_overwrite_concurrent_family_birth_year(self):
        self.login()
        self.set_family_with_pet()
        _, tab1 = self.request(URL)
        # Another tab enters Leo's birth year in Family.
        self.sql("INSERT OR REPLACE INTO person_birthday VALUES('leo','2016')")
        # Tab 1 submits with its stale revision and empty birthYear for Leo -> 409, birth year preserved!
        status, body = self.request(URL, {'action': 'save', 'revision': tab1['revision'], 'people': [
            {'id': 'anna', 'grownUp': True, 'birthYear': ''},
            {'id': 'leo', 'grownUp': False, 'birthYear': ''},
        ]})
        self.assertEqual(status, 409, body)
        self.assertIn('changed', body.get('error', '').lower())
        self.assertEqual(self.server.admin.store.birthdays(), {'leo': '2016'})
        self.assertEqual(self.server.admin.store.grown_ups(), {})

    def test_removing_member_from_family_cleans_person_grown_up_only_for_removed_member(self):
        self.login()
        self.set_family_with_pet()
        _, initial = self.request(URL)
        status, _ = self.request(URL, {'action': 'save', 'revision': initial['revision'], 'people': [
            {'id': 'anna', 'grownUp': True, 'birthYear': ''},
            {'id': 'mark', 'grownUp': True, 'birthYear': ''},
        ]})
        self.assertEqual(status, 200)
        self.assertEqual(set(self.server.admin.store.grown_ups()), {'anna', 'mark'})

        _, fam = self.request('/api/admin/members')
        kept = [m for m in fam['members'] if m['id'] != 'mark']
        status, res = self.request('/api/admin/members', {'members': kept, 'revision': fam['revision']})
        self.assertEqual(status, 200, res)
        self.assertEqual(set(self.server.admin.store.grown_ups()), {'anna'})

    def test_later_hides_overview_only_and_first_year_ignores_guessed_dates(self):
        self.login()
        self.set_family_with_pet()
        ev = {
            'id': 'ev-years',
            'title': 'Summer',
            'start': '2009-08-15',
            'end': '2018-04-02',
            'photos': [
                {'id': 'p-guess', 'date': '2001-01-01', 'dateFrom': 'estimated', 'people': ['Anna']},
                {'id': 'p-real', 'date': '2009-08-15', 'people': ['Anna']},
                {'id': 'p-later', 'date': '2018-04-02', 'people': ['Anna']},
            ],
        }
        self.sql("INSERT OR REPLACE INTO upload_events(id,payload) VALUES(?,?)", ev['id'], json.dumps(ev))
        _, data = self.request(URL)
        self.assertTrue(data['askOverview'])
        by_id = {p['id']: p for p in data['people']}
        self.assertEqual(by_id['anna']['firstYear'], 2009)
        self.assertIsNone(by_id['mark']['firstYear'])

        status, data = self.request(URL, {'action': 'later'})
        self.assertEqual(status, 200)
        self.assertFalse(data['askOverview'])
        self.assertTrue(data['dismissed'])
        self.assertEqual(len(data['people']), 3)


if __name__ == '__main__':
    unittest.main()
