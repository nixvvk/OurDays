"""Ask once who is grown-up: storage, API, Overview/Family rules, exam/near/eligible_age, and automatic re-comparison."""
from contextlib import closing
import json
import sqlite3
import time
import unittest
from unittest.mock import patch

from hosting import face_audit, face_candidates, grown_up, library_names, people_generation, people_input, processing_backup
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
    def test_near_accepts_adult_across_decades_and_rejects_undated(self):
        taken = 2025 * 12 + 5
        old = [2005 * 12 + 1, 2008 * 12 + 6, 2010 * 12 + 3]
        self.assertFalse(library_exam.near(None, taken, old))
        self.assertTrue(library_exam.near('adult', taken, old))
        self.assertFalse(library_exam.near('adult', 0, old))

    def test_eligible_age_accepts_adult_on_camera_dates_only(self):
        self.assertTrue(face_audit.eligible_age({'date': '2009-07-04'}, 'adult', set()))
        self.assertFalse(face_audit.eligible_age({'date': '2009-07-04'}, None, set()))
        for bad in ({'date': '2009-07-04', 'dateFrom': 'estimated'},
                    {'date': '2009-07-04', 'dateFrom': 'unknown'},
                    {'date': '2009-07-04', 'dateFrom': 'event'},
                    {'date': ''},
                    {}):
            self.assertFalse(face_audit.eligible_age(bad, 'adult', set()), bad)

    def test_effective_born_prefers_real_birthday_over_adult_flag(self):
        self.assertEqual(grown_up.effective_born('a', {'a': '2014-05-01'}, frozenset({'a'})), '2014-05-01')
        self.assertEqual(grown_up.effective_born('a', {}, frozenset({'a'})), 'adult')
        self.assertIsNone(grown_up.effective_born('a', {}, frozenset()))

    @unittest.skipUnless(HAVE_RECOGNITION, 'optional recognition dependencies')
    def test_exam_plan_and_look_honour_adult_without_birthday(self):
        unit = np.eye(128, dtype=np.float32)
        photos, faces, labels = {}, {}, {}
        for i, name in enumerate('abcd'):
            for n in range(220):
                p = f'{name}-{n}'
                year = 2005 if n < 110 else 2024
                photos[p] = dict(year=year, month=year * 12 + 5, event=f'{name}-{n}')
                faces[p, 0] = dict(strong=True, vector=unit[i])
                labels[p, 0] = (name, 'single')
        limits = Rule(.68, .10, .40)
        # Without birthday or grown-up, split-decade photos can still fail when examples fall across years.
        res_adult = library_exam.examine(photos, faces, labels, list('abcd'), limits, {'a': 'adult'})
        self.assertTrue(res_adult['a']['passed'])
        self.assertEqual(res_adult['a']['checked'], 220)

        # plan() reads adult=True on people without born and marks a 2025 photo sure from 2008 examples.
        p_photos, p_readings, dims = [], {}, {}
        for n in range(5):
            pid = f'ref-{n}'
            p_photos.append(dict(photo=pid, event=f'ev-{n}', named=True, names=['a'], year=2008, month=2008 * 12 + 1, ineligible=[]))
            p_readings[pid] = [dict(x=.5, y=.5, size=.2, usable=True, strong=True, vector=unit[0])]
            dims[pid] = (1000, 1000)
        p_photos.append(dict(photo='query', event='ev-q', named=False, names=[], year=2025, month=2025 * 12 + 6, ineligible=[]))
        p_readings['query'] = [dict(x=.5, y=.5, size=.2, usable=True, strong=True, vector=unit[0])]
        dims['query'] = (1000, 1000)
        rule = dict(version='review-2', score=.68, margin=.10, line=.40, calibrate=True)
        out_plain = plan_faces(dict(interface=2, photos=p_photos, people=[dict(id='a', kind='member', born=None)],
                                    rule=rule, saved=[], hints=[]), p_readings, dims)
        out_adult = plan_faces(dict(interface=2, photos=p_photos, people=[dict(id='a', kind='member', born=None, adult=True)],
                                    rule=rule, saved=[], hints=[]), p_readings, dims)
        q_plain = next(r for r in out_plain['faces'] if r['photo'] == 'query')
        q_adult = next(r for r in out_adult['faces'] if r['photo'] == 'query')
        self.assertNotIn('sure', q_plain)
        self.assertEqual(q_adult.get('sure'), 'a')

        # look.judge() accepts born='adult' for both dated and undated photos without raising TypeError.
        examples = [('a', f'e{n}', 2008 * 12 + 1, unit[0]) for n in range(12)]
        known = look_mod.learn(examples, {'a': 'adult'})
        face = type('F', (), {'vector': unit[0], 'usable': lambda self, reference=True: True})()
        self.assertEqual(look_mod.judge([face], known, look_mod.Ask(frozenset({'a'}), frozenset(), 1, 2025 * 12 + 6, False)), look_mod.FAMILY)
        self.assertEqual(look_mod.judge([face], known, look_mod.Ask(frozenset({'a'}), frozenset(), 1, 2025 * 12 + 6, True)), look_mod.FAMILY)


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

    def test_requires_admin_session(self):
        self.assertEqual(self.request(URL)[0], 401)
        self.assertEqual(self.request(URL, {'action': 'later'})[0], 401)

    def test_overview_timing_default_unticked_and_pets_excluded(self):
        self.login()
        self.set_family_with_pet()
        # Hide all seeded demo events so the album has no imported photos yet.
        for event in self.server.admin.store.events():
            self.sql("INSERT OR REPLACE INTO edits(id,payload,revision,updated_at) VALUES(?,?,1,'2026-01-01')",
                     event['id'], json.dumps({**event, 'deleted': True}))
        status, data = self.request(URL)
        self.assertEqual(status, 200)
        self.assertFalse(data['askOverview'])
        self.assertEqual([p['id'] for p in data['people']], ['anna', 'mark', 'leo'])
        self.assertTrue(all(p['grownUp'] is False for p in data['people']))

        # First finished upload triggers askOverview, unless an import is currently running.
        self.sql("INSERT OR REPLACE INTO upload_files VALUES('u1','a','b1','p.jpg','s1','published','{}')")
        _, data = self.request(URL)
        self.assertTrue(data['askOverview'])
        self.sql("INSERT OR REPLACE INTO upload_files VALUES('u2','a','b2','q.jpg','s2','processing','{}')")
        _, data = self.request(URL)
        self.assertFalse(data['askOverview'])
        self.sql("DELETE FROM upload_files WHERE id='u2'")
        _, data = self.request(URL)
        self.assertTrue(data['askOverview'])

    def test_save_grown_up_never_invents_birthday_and_retriggers_comparison(self):
        self.login()
        self.set_family_with_pet()
        # Preserve an existing full birthday on mark.
        self.sql("INSERT OR REPLACE INTO person_birthday VALUES('mark','1984-05-12')")
        # Seed audit rows: insufficient should be reset on change; paused/off must remain untouched.
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('anna','library-1',1,200,0,'insufficient',0)")
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('mark','library-1',1,200,0,'paused',0)")
        self.sql("INSERT OR REPLACE INTO person_audit VALUES('leo','library-1',1,200,0,'off',0)")

        with closing(self.server.admin.store.connect()) as db:
            rev_before = people_generation.revision(db)
            proof_empty = processing_backup.proof(db)['decisionsSHA256']
        snap_before = people_input.snapshot(self.server.admin)
        woken = []
        orig_set = self.server.uploads.wake.set

        # Invalid year is rejected cleanly.
        status, _ = self.request(URL, {'action': 'save', 'people': [
            {'id': 'anna', 'grownUp': False, 'birthYear': '2015-01-01'},
        ]})
        self.assertEqual(status, 400)

        # Save: anna grown-up, leo birthYear 2016, mark untouched full birthday.
        with patch.object(self.server.uploads.wake, 'set', side_effect=lambda: (woken.append(1), orig_set())):
            status, data = self.request(URL, {'action': 'save', 'people': [
                {'id': 'anna', 'grownUp': True, 'birthYear': ''},
                {'id': 'mark', 'grownUp': False, 'birthYear': ''},
                {'id': 'leo', 'grownUp': False, 'birthYear': '2016'},
            ]})
        self.assertEqual(status, 200, data)
        self.assertFalse(data['askOverview'])
        by_id = {p['id']: p for p in data['people']}
        self.assertTrue(by_id['anna']['grownUp'])
        self.assertEqual(by_id['anna']['birthday'], '')
        self.assertEqual(by_id['mark']['birthday'], '1984-05-12')
        self.assertTrue(by_id['mark']['hasFullBirthday'])
        self.assertEqual(by_id['leo']['birthday'], '2016')
        self.assertFalse(by_id['leo']['hasFullBirthday'])

        # Never invented a birthday for anna!
        self.assertEqual(self.server.admin.store.birthdays(), {'mark': '1984-05-12', 'leo': '2016'})
        self.assertEqual(self.server.admin.store.grown_ups(), frozenset({'anna'}))

        # Background worker woken and people_generation + Snapshot.version advanced.
        self.assertTrue(woken)
        with closing(self.server.admin.store.connect()) as db:
            rev_after = people_generation.revision(db)
            proof_after = processing_backup.proof(db)['decisionsSHA256']
            audits = dict(db.execute("SELECT member,total||':'||state FROM person_audit WHERE rule='library-1'"))
        self.assertGreater(rev_after, rev_before)
        self.assertNotEqual(proof_after, proof_empty)
        self.assertEqual(audits['anna'], '0:insufficient')
        self.assertEqual(audits['mark'], '200:paused')
        self.assertEqual(audits['leo'], '200:off')

        snap_after = people_input.snapshot(self.server.admin)
        self.assertNotEqual(snap_after.version, snap_before.version)
        self.assertEqual(snap_after.adults, frozenset({'anna'}))
        anna_entry = next(p for p in snap_after.data['people'] if p['id'] == 'anna')
        self.assertIsNone(anna_entry['born'])
        self.assertTrue(anna_entry.get('adult'))

        # face_audit.visible_assignments & face_candidates.plan recognise anna as grown-up without a birthday.
        with closing(self.server.admin.store.connect()) as db:
            db.execute("UPDATE person_audit SET state='passed',enabled=1 WHERE member='anna' AND rule='library-1'")
            db.execute("INSERT INTO person_system VALUES(99,'p-old','anna','library-1',1,0)")
            events = [{'id': 'e1', 'photos': [{'id': 'p-old', 'date': '2009-06-01'}]}]
            self.assertEqual(face_audit.visible_assignments(db, events, []), [('p-old', 'anna')])

        # Unticking anna removes person_grown_up without touching mark's full birthday.
        status, data = self.request(URL, {'action': 'save', 'people': [
            {'id': 'anna', 'grownUp': False, 'birthYear': ''},
            {'id': 'mark', 'grownUp': True, 'birthYear': ''},
            {'id': 'leo', 'grownUp': False, 'birthYear': ''},
        ]})
        self.assertEqual(status, 200)
        self.assertEqual(self.server.admin.store.birthdays(), {'mark': '1984-05-12'})
        self.assertEqual(self.server.admin.store.grown_ups(), frozenset({'mark'}))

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
