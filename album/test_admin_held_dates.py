"""Sort imports: undated photos are added together, each with the date an administrator typed."""
import datetime
import unittest

try:
    from . import test_admin_inbox as inbox, test_old_photos as old_photos
except ImportError:
    import test_admin_inbox as inbox
    import test_old_photos as old_photos

Base = next(c for c in vars(old_photos).values() if isinstance(c, type) and hasattr(c, 'archive_prints'))


class HeldDates(Base):
    send, publish = inbox.HeldInboxTests.send, inbox.HeldInboxTests.publish

    def add(self, *photos, **more):
        return self.request('/api/admin/held/add-many', dict(photos=list(photos), **more))

    def test_undated_photos_of_one_day_become_one_event_and_can_return(self):
        ids = self.archive_prints()[0]
        self.login()
        rows = [dict(photo=i, members=['ben'], differentPhoto=True, date='2024-06-02') for i in ids]
        code, added = self.add(*rows)
        self.assertEqual((code, added.get('added'), added.get('events')), (200, 4, 1), added)
        event, = self.request('/api/library/year/2024')[1]['events']
        self.assertEqual({p['id'] for p in event['photos']}, {'upload-'+i for i in ids})
        self.assertEqual((event['start'], event['end']), ('2024-06-02', '2024-06-02'))
        self.assertTrue(all(len(p['people']) == 1 for p in event['photos']))
        self.assertEqual(self.request('/api/admin/held/undo', dict(batch=added['batch']))[1]['taken'], 4)
        waiting = self.request('/api/admin/held?category=all')[1]['unsure']
        self.assertEqual({(p['id'], p['date']) for p in waiting}, {(i, '') for i in ids})

    def test_a_wrong_date_adds_nothing(self):
        ids = self.archive_prints()[0]
        self.login()
        good = dict(photo=ids[2], members=['ben'], differentPhoto=True, date='2024-06-02')
        later = (datetime.date.today()+datetime.timedelta(days=9)).isoformat()
        for day in ('2024-02-31', '2024', '1700-01-01', later, 20240602, None, ['2024-06-02']):
            code, _ = self.add(good, dict(good, photo=ids[3], date=day))
            self.assertEqual(code, 400, day)
        self.assertEqual(self.request('/api/admin/held')[1]['counts']['unsure'], 4)

    def test_a_date_does_not_replace_the_one_in_the_photo(self):
        self.publish(inbox.held_scene(1))
        late = self.send(inbox.held_scene(1, 12, '2020-06-01T15:00:00'))[1]
        self.login()
        self.assertEqual(self.add(dict(photo=late, members=['ben'], differentPhoto=True, date='2024-06-02'))[0], 200)
        photos = [p for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']]
        self.assertEqual(next(p['date'] for p in photos if p['id'] == 'upload-'+late), '2020-06-01T15:00:00')


def load_tests(loader, tests, pattern):
    # The base class brings its own tests, which test_old_photos.py already runs.
    return unittest.TestSuite(HeldDates(n) for n in vars(HeldDates) if n.startswith('test_'))


if __name__ == '__main__':
    unittest.main()
