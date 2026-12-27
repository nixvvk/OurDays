"""When a verification of the private filter still holds after the limits changed. Invented pictures and scores only."""
import json
import unittest
from contextlib import closing
from unittest.mock import patch

from hosting import filter_audit, screening as s, training_journal as journal
from test_admin_base import HAVE_IMAGES
from test_private_answers import BREAST, PrivateBase

SAMPLE = [f'checked-{n:02}' for n in range(60)]


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class KeptVerification(PrivateBase):
    def setUp(self):
        super().setUp()
        self.login()
        self.scores = {}
        read = self.worker.cached

        def cached(ids=None, *args, **more):
            """The invented photos of the list have scores but no files."""
            known = {p: self.scores[p] for p in ids or () if p in self.scores}
            return {**read(ids, *args, **more), **known}
        patcher = patch.object(self.worker, 'cached', cached)
        patcher.start()
        self.addCleanup(patcher.stop)

    def passed(self, sample=.60, others=(), enabled=1):
        """A verification that passed: 60 checked photos with this score, and `others` that nobody has looked at."""
        pool = {**dict.fromkeys(SAMPLE, sample), **{f'other-{n}': v for n, v in enumerate(others)}}
        for p, breast in pool.items():
            self.scores[p] = {**dict.fromkeys(s.FIELDS, 0.), BREAST: breast}
        with closing(self.store.connect()) as db, db:
            version = journal.rule(db, 'nudity')[0]
            reader = filter_audit.reader(self.server.admin, 'nudity')
            db.execute("""INSERT INTO training_audit(module,version,created,admin,candidates,sample,state,reader,policy,
                checked,bound,enabled) VALUES('nudity',?,1,'Sky',?,?,'passed',?,?,60,?,?)""",
                (version, json.dumps(dict.fromkeys(pool, 'sensitive')), json.dumps(SAMPLE), reader,
                 filter_audit.policy(db, 'nudity', reader), filter_audit.bound(len(pool), 60, 0), enabled))
        self.assertEqual(self.audit()['state'], 'passed')

    def audit(self):
        with closing(self.store.connect()) as db:
            return filter_audit.status(db, 'nudity', self.server.admin)

    def why(self):
        audit = next(m['audit'] for m in self.request('/api/admin/training')[1]['modules'] if m['module'] == 'nudity')
        return audit.get('why')

    def switched(self, on=True, at='2026-01-02T00:00:00+00:00'):
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,'filter-automatic','','',?,'Sky')",
                       (at, 'nudity-on' if on else 'nudity-off'))

    def pool(self):
        """The photos that may be hidden without a person now."""
        with closing(self.store.connect()) as db:
            return set(filter_audit.approved(db, 'nudity', self.server.admin))

    def version(self):
        with closing(self.store.connect()) as db:
            return journal.rule(db, 'nudity')[0]

    def looser(self):
        """Five photos added in Sort imports: the limit for breasts goes from .25 to .45."""
        before = self.version()
        self.add(self.waiting(5, breast=.42))
        self.assertEqual((self.version(), self.limits()[BREAST]), (before+1, .45))

    def stricter(self, photo=None):
        """One Hide in the review list: the limit for breasts goes down to .20."""
        photo = photo or self.published(1, breast=.23)[0]
        before = self.version()
        self.decide([photo], 'hide')
        self.assertEqual((self.version(), self.limits()[BREAST]), (before+1, .20))
        return photo

    def off(self):
        audit = self.audit()
        self.assertIn(audit['state'], ('none', 'paused'))  # none: these limits may have a verification of their own
        self.assertEqual((audit['enabled'], self.pool()), (False, set()))

    def test_a_stricter_limit_keeps_the_verification_and_its_list(self):
        self.passed(others=[.30, .50])
        pool = self.pool()
        self.assertEqual(len(pool), 62)
        self.scores.clear()  # Whatever the old limits held, stricter ones hold too. No score is needed for that.
        self.stricter()
        self.assertEqual((self.audit()['enabled'], self.pool()), (True, pool))

    def test_a_looser_limit_shortens_the_list_to_the_photos_that_are_still_found(self):
        self.passed(others=[.30, .44, .45, .50])
        self.looser()
        self.assertEqual(self.pool(), {*SAMPLE, 'other-2', 'other-3'})
        audit = self.audit()
        self.assertEqual((audit['state'], audit['enabled'], audit['candidates'], audit['checked']),
                         ('passed', True, 62, 60))
        # A later stricter limit does not bring the others back: this shorter list is what the 60 speak for.
        self.stricter()
        self.assertEqual(self.pool(), {*SAMPLE, 'other-2', 'other-3'})

    def test_a_checked_photo_that_is_no_longer_found_ends_it(self):
        self.passed(others=[.50])
        self.scores[SAMPLE[7]][BREAST] = .44
        self.looser()
        self.off()

    def test_a_checked_photo_without_a_score_ends_it_and_another_one_only_leaves_the_list(self):
        self.passed(others=[.50, .50])
        del self.scores['other-0']
        self.looser()
        self.assertEqual(self.pool(), {*SAMPLE, 'other-1'})
        del self.scores[SAMPLE[0]]
        self.add(self.waiting(5, breast=.52))
        self.assertEqual(self.limits()[BREAST], .55)
        self.off()

    def test_a_list_too_long_for_60_photos_is_not_kept(self):
        self.passed(others=[.50]*5)
        with patch.object(filter_audit, 'bound', return_value=.051):
            self.looser()
        self.off()
        with closing(self.store.connect()) as db:
            self.assertEqual(tuple(db.execute('SELECT state,enabled,version FROM training_audit').fetchone()),
                             ('paused', 0, self.version()-1))

    def test_an_answer_other_than_hide_about_a_photo_of_the_list_ends_it(self):
        for answer in ('keep', 'unsure'):
            with self.subTest(answer):
                self.passed(others=[.50])
                with closing(self.store.connect()) as db, db:
                    db.execute("""INSERT INTO training_answer(module,signal,answer,admin,at,shown_version,sample_role,
                        rule_version,retry) VALUES('nudity','other-0',?,'Sky',1,1,'manual',0,?)""", (answer, 'x:'+answer))
                (self.looser if answer == 'keep' else self.stricter)()
                self.off()
                with closing(self.store.connect()) as db, db:
                    db.execute("UPDATE training_answer SET undone=1 WHERE signal='other-0'")
                    db.execute('DELETE FROM training_audit')

    def test_a_photo_of_the_list_that_somebody_brought_back_ends_it(self):
        self.passed(others=[.50])
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO photo_hold(photo,reason,source,at,released) VALUES(?,'nudity','Sky','2020','2021')",
                       (SAMPLE[3],))
        self.stricter()
        self.off()

    def test_a_verification_that_was_switched_off_stays_off(self):
        self.passed(enabled=0)
        self.stricter()
        audit = self.audit()
        self.assertEqual((audit['state'], audit['enabled'], self.pool()), ('passed', False, set()))

    def test_only_a_passed_verification_of_the_last_rule_and_the_same_reader_is_kept(self):
        self.passed()
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE training_audit SET state='insufficient',enabled=0")
        self.looser()
        self.off()
        with closing(self.store.connect()) as db, db:
            db.execute('DELETE FROM training_audit')
        self.passed()
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE training_audit SET reader='another'")
        self.stricter()
        self.off()

    def test_an_earlier_rule_that_somebody_brings_back_needs_its_own_verification(self):
        self.stricter()
        self.passed()
        with closing(self.store.connect()) as db:
            view = self.worker.snapshot(db)
            with db:
                journal.recalculate(self.server.admin, db, 'nudity', 1, view=view)
        self.off()

    def test_a_failed_verification_of_the_same_limits_is_not_replaced(self):
        self.passed()
        with closing(self.store.connect()) as db, db:
            reader = filter_audit.reader(self.server.admin, 'nudity')
            with patch.object(journal, 'rule', return_value=(0, json.dumps(
                    dict(ruleVersion=s.RULE_VERSION, ceilings={**dict.fromkeys(s.ZONES, .70), BREAST: .20})))):
                policy = filter_audit.policy(db, 'nudity', reader)
            db.execute("""INSERT INTO training_audit(module,version,candidates,sample,state,reader,policy)
                VALUES('nudity',-1,'{}','[]','insufficient',?,?)""", (reader, policy))
        self.stricter()
        self.off()

    def test_a_round_that_changes_no_limit_keeps_it(self):
        self.passed()
        with closing(self.store.connect()) as db:
            db.execute("""INSERT INTO training_answer(module,signal,answer,admin,at,shown_version,sample_role,
                rule_version,retry) VALUES('nudity','elsewhere','keep','Sky',1,1,'manual',1,'one')""")
            db.commit()
            view = self.worker.snapshot(db)
            with db:
                journal.recalculate(self.server.admin, db, 'nudity', view=view)
        self.assertEqual((self.version(), self.audit()['state'], self.audit()['enabled']), (2, 'passed', True))

    def test_only_photos_of_the_list_are_hidden_after_the_change(self):
        listed, new, found, photo = self.published(4, breast=.23)
        self.values = {BREAST: .60}
        index = self.server.admin.review_index()
        for p in (listed, new):
            self.worker.cache.erase(p)
            self.worker.score(p, index[p][1])
        self.passed()
        with closing(self.store.connect()) as db, db:
            pool = json.loads(db.execute('SELECT candidates FROM training_audit').fetchone()[0])
            db.execute('UPDATE training_audit SET candidates=?', (json.dumps({**pool, listed: 'sensitive'}),))
        self.stricter(photo)
        self.work()
        # `new` came after the verification, and only the stricter limit finds `found`. Both stay for a person.
        self.assertEqual(self.server.admin.hidden_ids(), {listed, photo})
        # Somebody brings it back: that ends the permission, as it always did.
        with closing(self.store.connect()) as db:
            from hosting import filter_holds
            revision = filter_holds.revision(filter_holds.active(db))
        status, result = self.request('/api/admin/training/hidden/return',
                                      dict(module='nudity', photos=[listed], revision=revision, retry='back'))
        self.assertEqual(status, 200, result)
        self.off()


    def test_the_page_can_say_why_hiding_is_still_on(self):
        self.passed()
        self.switched()
        with closing(self.store.connect()) as db, db:
            ident, version = db.execute('SELECT id,version FROM training_audit').fetchone()
            rid = filter_audit.page(db, ident, 'nudity', version, 'Sky', SAMPLE)
            db.execute('UPDATE training_round SET closed=1 WHERE id=?', (rid,))
        self.assertIsNone(self.why())
        self.stricter()
        self.assertEqual(self.why(), 'kept')

    def test_the_page_can_say_why_hiding_went_off(self):
        self.passed(others=[.50])
        self.looser()
        self.assertIsNone(self.why())  # nobody had switched it on
        self.switched()
        with closing(self.store.connect()) as db, db:
            db.execute('UPDATE training_audit SET enabled=0')
        self.assertEqual(self.why(), 'backup')
        screening, self.store.screening = self.store.screening, None
        self.assertEqual(self.why(), 'reader')
        self.store.screening = screening
        self.scores[SAMPLE[7]][BREAST] = .46
        self.add(self.waiting(5, breast=.52))
        self.off()
        self.assertEqual(self.why(), 'limits')
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE training_rule SET source='restore' WHERE version=(SELECT max(version) FROM training_rule WHERE module='nudity') AND module='nudity'")
        self.assertEqual(self.why(), 'earlier')
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO photo_hold(photo,reason,source,at,released) VALUES('other-0','nudity','Sky','2020','2021')")
        self.assertEqual(self.why(), 'answer')
        self.switched(on=False)
        self.assertIsNone(self.why())

    def test_a_newer_verification_that_nobody_switched_on_has_no_reason(self):
        self.switched(at='1970-01-01T00:00:00+00:00')
        self.passed(enabled=0)
        self.assertIsNone(self.why())


class SmallerList(unittest.TestCase):
    def test_60_checked_photos_say_at_least_as_much_about_a_shorter_list(self):
        for total in (60, 61, 100, 1000, 20000):
            self.assertLessEqual(filter_audit.bound(total, 60, 0), .05)


if __name__ == '__main__':
    unittest.main()
