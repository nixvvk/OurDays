"""Photos that wait in Sort imports get the new scores once after an update. Invented pictures and invented scores only."""
from contextlib import closing
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from hosting import document_scores as scores, photo_again, processing, screening as s, training_journal as journal
from test_admin_base import HAVE_IMAGES
from test_private_answers import PrivateBase

BEACH = dict(context=.60, outdoor=.92, scene_v3=.03, bare=0., bare_small=0.)    # held by the old rule, not by the new one
INDOORS = dict(context=.60, outdoor=.05, scene_v3=.60, bare=.30, bare_small=0.)  # held by both


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class PhotoAgain(PrivateBase):
    def update(self, **values):
        """The readers of the new version answer with these scores from now on."""
        self.values = values
        self.store.screening.scene_head = self.store.screening.bare_head = True

    def jobs(self):
        with closing(self.store.connect()) as db:
            return [tuple(r) for r in db.execute("""SELECT module,total FROM processing_job
                WHERE kind='rescore-all' AND retry LIKE 'again:%' ORDER BY id""")]

    def test_a_beach_photo_that_waits_loses_its_mark_and_still_waits(self):
        self.login()
        ids = self.waiting(3, context=.60)
        self.work('index-new')
        self.assertEqual(self.privacy(ids), ['hold']*3)
        self.assertTrue(photo_again.begin(self.store))
        self.assertEqual(self.jobs(), [])               # the readers know nothing new
        self.update(**BEACH)
        self.assertTrue(photo_again.begin(self.store))
        self.assertEqual(self.jobs(), [('nudity', 3)])
        self.work('rescore-all')
        self.assertEqual([self.payload(i)[0] for i in ids], ['similar']*3)
        self.assertEqual({self.payload(i)[1]['privacyReview'] for i in ids}, {'limit'})
        self.assertEqual(self.privacy(ids), ['clear']*3)
        self.assertEqual(self.request('/api/admin/held?category=all')[1]['totals']['cleared'], 3)
        photo_again.begin(self.store)                   # the next start has nothing to do
        self.assertEqual(len(self.jobs()), 1)

    def test_a_photo_that_the_new_rule_holds_too_keeps_its_mark(self):
        ids = self.waiting(2, context=.60)
        self.work('index-new')
        self.update(**INDOORS)
        photo_again.begin(self.store)
        self.work('rescore-all')
        self.assertEqual(self.privacy(ids), ['hold']*2)
        photo_again.begin(self.store)
        self.assertEqual(len(self.jobs()), 1)

    def test_an_answer_of_a_person_and_the_photos_of_the_album_stay_as_they_are(self):
        self.login()
        mine, other = self.waiting(2, context=.60)
        self.work('index-new')
        shown = self.published(1, context=.10)          # this also stops the album's own worker
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacyReview','hide') WHERE id=?", (mine,))
        self.update(**BEACH)
        photo_again.begin(self.store)
        self.work('rescore-all')
        self.assertEqual(self.privacy([mine, other]), ['hold', 'clear'])
        self.assertFalse(s.has_scene_scores(self.worker.cached(shown)[shown[0]]))

    def test_new_limits_reach_waiting_photos_whose_scores_are_complete(self):
        ids = self.waiting(2, context=.60)
        self.update(**INDOORS)
        self.work('index-new')
        photo_again.begin(self.store)
        self.work('rescore-all')
        self.assertEqual(self.privacy(ids), ['hold']*2)
        jobs = self.jobs()
        with patch.object(s, 'BARE_SCENE_MIN', .31):    # the limits of the next version
            photo_again.begin(self.store)
        self.assertEqual(self.privacy(ids), ['clear']*2)
        self.assertEqual([self.payload(i)[0] for i in ids], ['similar']*2)
        self.assertEqual(self.jobs(), jobs)             # nothing was read again

    def marks(self, photo=None, **values):
        """Read the saved marks, or write one: how the album knows that saved scores belong to this file."""
        with closing(sqlite3.connect(self.worker.cache.path)) as db, db:
            if photo:
                db.execute("UPDATE photo_score SET stamp=? WHERE photo=? AND module='nudity'", (values['mark'], 'upload-'+photo))
            return dict(db.execute("SELECT photo,stamp FROM photo_score WHERE module='nudity'"))

    def files(self, ident):
        return self.store.media(ident, 'full'), self.store.scoring_original(ident)

    def test_the_number_of_the_disk_is_no_part_of_the_mark(self):
        ident, = self.waiting(1, context=.60)
        before = scores.stamps(*self.files(ident))
        real = Path.stat

        class Moved:
            """The same file after a start at which the system numbered its disks anew."""
            def __init__(self, info):
                self.info = info

            def __getattr__(self, name):
                return self.info.st_dev+1 if name == 'st_dev' else getattr(self.info, name)

        files = self.files(ident)
        with patch.object(Path, 'stat', lambda path, **kw: Moved(real(path, **kw))):
            after = scores.stamps(*files)
        self.assertEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])

    def test_scores_with_the_old_mark_stay_good_and_get_the_new_one(self):
        ids = self.waiting(2, context=.60)
        self.work('index-new')
        for ident in ids:
            self.marks(ident, mark=scores.stamps(*self.files(ident))[1])
        self.assertTrue(photo_again.begin(self.store))
        self.assertEqual(self.jobs(), [])               # nothing has to be read again
        self.assertEqual(self.marks(), {'upload-'+i: scores.stamp(*self.files(i)) for i in ids})

    def test_a_waiting_photo_whose_scores_no_longer_fit_is_read_and_judged_again(self):
        ids = self.waiting(3, context=.60)
        self.work('index-new')
        for ident in ids[:2]:
            self.marks(ident, mark='0'*64)               # after a restart, a move of the folder or a restore
        self.values = dict(context=.10)
        self.assertTrue(photo_again.begin(self.store))
        self.assertEqual(self.jobs(), [('nudity', 2)])
        self.work('rescore-all')
        self.assertEqual(self.privacy(ids), ['clear', 'clear', 'hold'])
        self.assertEqual([self.payload(i)[0] for i in ids], ['similar']*3)
        photo_again.begin(self.store)
        self.assertEqual(len(self.jobs()), 1)

    def test_a_photo_that_leaves_the_list_meanwhile_does_not_stop_the_others(self):
        ids = self.waiting(3, context=.60)
        self.work('index-new')
        self.update(**BEACH)
        with patch_work():
            photo_again.begin(self.store)
            with closing(self.server.admin.store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                processing.invalidate(db, ['upload-'+ids[0]])
        self.work('rescore-all')
        self.assertEqual(self.privacy(ids[1:]), ['clear']*2)

    def test_a_rule_that_changes_meanwhile_does_not_lose_the_second_look(self):
        ids = self.waiting(2, context=.60)
        self.work('index-new')
        self.update(**BEACH)
        with patch_work():
            photo_again.begin(self.store)
            with closing(self.server.admin.store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                journal.recalculate(self.server.admin, db, 'nudity', view=self.worker.snapshot(db), empty=True)
        self.work()
        self.work('rescore-all')
        self.assertEqual(self.privacy(ids), ['clear']*2)


def patch_work():
    """The album's own background worker takes no job inside this block."""
    return patch.object(processing, 'work', return_value=False)


if __name__ == '__main__':
    unittest.main()
