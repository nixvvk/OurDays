"""The separate check of video names: hosting/video_checks.py. Only invented unit vectors."""
from math import sqrt
import sqlite3
import struct
import unittest

from hosting import face_audit, video_checks as vc, video_people as vp
from test_video_people import vector
from test_video_rule import look, match


def between(near, first, second):
    """A face that is like `first` to the degree `near`, and like `second` for the rest."""
    return struct.pack('<128f', *(near if n == first else sqrt(1 - near * near) if n == second else 0 for n in range(128)))


class Checks(unittest.TestCase):
    """Two teaching videos of "a" (0 and 1) and, in the other videos, a face each that is like them."""

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE video_files(id TEXT PRIMARY KEY,status TEXT,details TEXT)')
        vp.create(self.db)
        face_audit.migrate(self.db)
        for i in range(108):
            self.film(i, vector(1), 'a' if i < 2 else None)
        match(self.db)

    def film(self, video, data, member=None, track=1):
        self.db.execute("INSERT OR IGNORE INTO video_files(id,status) VALUES(?,'similar')", (str(video),))
        return self.db.execute("INSERT INTO video_face(video,track,play,vector,crop,member) VALUES(?,?,500,?,?,?)",
                               (str(video), track, data, b'crop', member)).lastrowid

    def name(self, key, member=None):
        """What the list does with an answer; without a name the face is put aside."""
        video, track = self.db.execute('SELECT video,track FROM video_face WHERE id=?', (key,)).fetchone()
        self.db.execute('UPDATE video_face SET member=?,aside=? WHERE id=?', (member, int(not member), key))
        return vc.told(self.db, video, track, member)

    def answers(self, choice='yes'):
        while item := vc.question(self.db, 'a'):
            vc.answer(self.db, 'a', item, choice)

    def passed(self):
        match(self.db)
        vc.start(self.db, 'a')
        self.answers()
        vc.toggle(self.db, 'a', True)

    def state(self):
        return vc.state(self.db, 'a')

    def named(self):
        return sum(not sure for sure in vp.origins(self.db).values())

    def draws(self, answered):
        return [face for face, in self.db.execute(f"SELECT face FROM video_draw WHERE answer IS {'NOT ' if answered else ''}NULL ORDER BY position")]

    def test_a_passed_check_still_needs_consent(self):
        self.assertEqual(len(vc.pool(self.db, 'a')), 106)
        vc.start(self.db, 'a')
        with self.assertRaises(FileExistsError):
            vc.start(self.db, 'a')
        self.answers()
        self.assertEqual((self.state()['state'], self.named()), ('passed', 0))
        vc.toggle(self.db, 'a', True)
        self.assertEqual((self.named(), vc.automatic(self.db, self.draws(True)[0])), (106, 'a'))
        vc.toggle(self.db, 'a', False)
        self.assertEqual(self.named(), 0)
        with self.assertRaises(FileExistsError):
            vc.toggle(self.db, 'b', True)

    def test_no_retry_with_same_evidence(self):
        for choice in ('no', 'unsure'):
            with self.subTest(choice):
                self.setUp()
                vc.start(self.db, 'a')
                first = vc.question(self.db, 'a')
                vc.answer(self.db, 'a', first, choice)
                with self.assertRaises((ValueError, FileExistsError)):
                    vc.answer(self.db, 'a', first, 'yes')
                self.answers()
                self.assertEqual(self.state()['state'], 'failed')
                for again in (lambda: vc.toggle(self.db, 'a', True), lambda: vc.start(self.db, 'a')):
                    with self.assertRaises(FileExistsError):
                        again()
                self.assertEqual(self.db.execute('SELECT count(member) FROM video_face').fetchone()[0], 2, 'an answer teaches nothing')

    def test_a_later_name_does_not_end_a_check(self):
        self.passed()
        self.name(self.film(200, vector(5)), 'b')
        self.name(self.film(201, vector(1)), 'a')
        self.assertEqual((self.state()['state'], self.named()), ('passed', 106))

    def test_taking_back_an_example_ends_the_check(self):
        for how in ("UPDATE video_face SET member=NULL WHERE video='0'", "UPDATE video_files SET status='deleted' WHERE id='0'"):
            with self.subTest(how):
                self.setUp()
                self.passed()
                self.db.execute(how)
                self.assertEqual((self.state()['state'], self.named()), ('off', 0))
                self.assertFalse(self.db.execute('SELECT 1 FROM video_draw UNION ALL SELECT 1 FROM video_example').fetchone())

    def test_a_competing_name_takes_only_uncertain_faces_out(self):
        close = [self.film(300 + i, between(.8, 1, 7)) for i in range(4)]
        self.passed()
        self.assertEqual(self.named(), 110)
        told = self.name(self.film(400, vector(7)), 'b')          # .6 from the four faces that are .8 from "a"
        self.assertEqual((told, self.named()), ([], 110), 'still far enough away')
        self.name(self.film(401, between(.6, 1, 7)), 'b')         # .96 from them, but .6 from all others
        left = set(self.draws(False))
        self.assertFalse(left & set(close), 'they come back into the list')
        self.assertEqual(self.named(), 110 - len([key for key in close if key not in self.draws(True)]))
        self.assertEqual(self.state()['state'], 'passed')

    def test_a_running_check_loses_uncertain_faces_and_goes_on(self):
        for i in range(60):
            self.film(300 + i, between(.8, 1, 7))
        match(self.db)
        vc.start(self.db, 'a')
        planned = self.state()['planned']
        self.name(self.film(401, between(.6, 1, 7)), 'b')
        self.assertEqual(self.db.execute('SELECT total FROM video_check').fetchone()[0], 106)
        self.assertLess(self.state()['planned'], planned)
        self.assertEqual([row[0] for row in self.db.execute('SELECT position FROM video_draw ORDER BY position')], list(range(106)))
        self.answers()
        self.assertEqual(self.state()['state'], 'passed')
        self.setUp()
        for i in range(20):                                       # too few are left for any check
            self.db.execute('UPDATE video_face SET vector=? WHERE video=?', (between(.8, 1, 7), str(20 + i)))
        match(self.db)
        vc.start(self.db, 'a')
        self.name(self.film(401, between(.6, 1, 7)), 'b')
        self.assertEqual(self.state()['state'], 'off')

    def test_a_wrong_name_pauses_until_another_check(self):
        for wrong in ('b', None):
            for answered in (True, False):
                with self.subTest(wrong=wrong, answered=answered):
                    self.setUp()
                    self.passed()
                    self.assertEqual(self.name(self.draws(answered)[0], wrong), ['a'])
                    self.assertEqual((self.state()['state'], self.named()), ('paused', 0))
                    with self.assertRaises(FileExistsError):
                        vc.toggle(self.db, 'a', True)
        self.assertEqual(self.name(self.film(400, vector(9))), [], 'a stranger in no check changes nothing')

    def test_the_same_name_by_hand_is_an_answer(self):
        vc.start(self.db, 'a')
        first = vc.question(self.db, 'a')
        self.assertEqual(self.name(first, 'a'), [])
        self.assertNotEqual(vc.question(self.db, 'a'), first)
        self.assertEqual(self.state()['done'], 1)
        self.answers()
        self.assertEqual(self.state()['state'], 'passed')

    def test_new_videos_are_covered_as_long_as_the_answers_prove_it(self):
        self.passed()
        planned = self.state()['planned']
        most = max(total for total in range(106, 400) if face_audit.required(total) <= planned)
        new = [self.film(500 + i, vector(1)) for i in range(most - 106 + 5)]
        match(self.db)
        self.assertEqual((self.named(), self.db.execute('SELECT total FROM video_check').fetchone()[0]), (most, most))
        self.assertIsNone(vc.automatic(self.db, new[-1]))
        match(self.db)                                            # once more changes nothing
        self.assertEqual((self.state()['state'], self.state()['available'], self.named()), ('passed', 5, most))
        self.film(700, vector(9))
        match(self.db)
        self.assertEqual((self.state()['available'], self.named()), (5, most), 'a stranger is not covered')

    def test_a_new_check_beside_the_old_one(self):
        self.passed()
        for i in range(150):
            self.film(500 + i, vector(1))
        match(self.db)
        before, more = self.named(), self.state()
        self.assertGreaterEqual(more['available'], more['needed'])
        vc.start(self.db, 'a')
        self.assertEqual((self.state()['state'], self.named()), ('running', before), 'the old names stay')
        self.answers()
        self.assertEqual((self.state()['state'], self.named()), ('passed', 256), 'the consent goes on')
        vc.toggle(self.db, 'a', False)
        self.assertEqual(self.named(), 0)
        for i in range(150):
            self.film(700 + i, vector(1))
        match(self.db)
        before = self.state()['covered']
        vc.start(self.db, 'a')
        self.answers('no')
        self.assertEqual(self.state()['covered'], before, 'a failed check takes nothing from the old ones')

    def test_forget_preserves_other_confirmed_examples(self):
        self.db.execute("UPDATE video_face SET member='b' WHERE video='5'")
        vp.clear(self.db, 'a')
        self.assertEqual(self.db.execute('SELECT member FROM video_face').fetchall(), [('b',)])

    def test_one_track_per_video_and_ambiguous_match(self):
        self.film(3, vector(1), track=2)
        match(self.db)
        self.assertEqual(len(vc.pool(self.db, 'a')), 106)
        self.db.execute("UPDATE video_face SET member='b' WHERE video='4'")
        self.assertEqual(len(vc.pool(self.db, 'a')), 105)
        match(self.db)
        self.assertFalse(vc.pool(self.db, 'a'))

    def test_the_candidates_stay_right_between_two_matchings(self):
        close = self.film(300, between(.8, 1, 7))
        match(self.db)
        self.name(self.film(401, between(.6, 1, 7)), 'b')
        self.assertEqual(len(vc.pool(self.db, 'a')), 106)
        self.assertNotIn(close, [face for _, face in vc.pool(self.db, 'a').values()], 'the new name is too near')
        self.name(self.film(402, vector(1)), 'a')                 # after the matching: the check has not learned from it
        vc.start(self.db, 'a')
        self.assertEqual([face for face, in self.db.execute('SELECT face FROM video_example ORDER BY face')], [1, 2])
        match(self.db)
        self.db.execute("UPDATE video_face SET member=NULL WHERE video='0'")
        self.assertFalse(vc.pool(self.db, 'a'), 'an example was taken back')

    def test_names_that_change_while_the_matching_runs(self):
        close = self.film(300, between(.8, 1, 7))
        found = look(self.db)
        self.name(self.film(401, between(.6, 1, 7)), 'b')
        self.name(5, 'a')
        match(self.db, found=found, suggestions=[(5, 'a', .9), (6, 'a', .9), (close, 'a', .7), (9999, 'a', .9)])
        self.assertEqual(self.db.execute('SELECT face FROM video_suggestion').fetchall(), [(6,), (close,)])
        self.assertEqual(len(vc.pool(self.db, 'a')), 105)
        found = look(self.db)
        self.db.execute("UPDATE video_face SET member=NULL WHERE video='0'")
        match(self.db, found=found)
        self.assertFalse(vc.pool(self.db, 'a'))

    def test_the_first_tables_are_replaced(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE video_files(id TEXT PRIMARY KEY,status TEXT,details TEXT)')
        db.execute('CREATE TABLE video_check(member TEXT PRIMARY KEY,state TEXT,total INTEGER,planned INTEGER,enabled INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE video_draw(member TEXT,face INTEGER,video TEXT,position INTEGER,answer TEXT,PRIMARY KEY(member,video))')
        for _ in range(2):
            vp.create(db)
        self.assertIn('id', [row[1] for row in db.execute('PRAGMA table_info(video_check)')])


if __name__ == '__main__':
    unittest.main()
