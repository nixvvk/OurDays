import unittest
import test_import
import test_uploads


class Suggestions(unittest.TestCase):
    HOME, AWAY, SETTINGS = (test_import.ImportTests.HOME, test_import.ImportTests.AWAY, test_import.ImportTests.SETTINGS)
    setUp = test_import.ImportHTTPTests.setUp
    tearDown = test_import.ImportHTTPTests.tearDown
    req = test_import.ImportHTTPTests.req
    get = test_import.ImportHTTPTests.get
    path = '/api/import/suggestions'
    admin = '/api/admin/import/suggestions'

    def offer(self, entries):
        info = self.get('/api/import/info')[1]
        self.assertTrue(info['suggestMembers'])
        return self.get(self.path, dict(albumId=info['albumId'], generation=info['generation'], entries=entries))

    def family(self):
        return self.get('/api/admin/members', headers={'Cookie': test_uploads.admin_cookie(self.server)})[1]

    def test_review(self):
        before = self.family()
        entry = dict(name='Fictional Fern', kind='person', group='relatives')
        pet = dict(name='Fictional Clover', kind='pet', group='pets')
        self.assertEqual(self.offer([entry, pet]), (200, {'ok': True}))
        self.assertNotIn('Fictional Fern', str(self.get('/api/import/info')))
        self.assertEqual(self.get('/api/admin/members')[0], 401)
        self.assertEqual(self.get(self.admin, {})[0], 401)
        self.assertEqual(self.get('/api/admin/members', {})[0], 401)
        family = self.family()
        self.assertEqual(family['members'], before['members'])
        proposal = family['suggestions']
        self.assertEqual(proposal['entries'], [entry, pet])
        headers = {'Cookie': test_uploads.admin_cookie(self.server)}
        request = dict(id=proposal['id'], revision=family['revision'], entries=[dict(pet, name='Clover Test')])
        self.assertEqual(self.get(self.admin, request, headers=headers)[0], 200)
        saved = self.family()
        self.assertNotIn('suggestions', saved)
        self.assertEqual(len(saved['members']), len(before['members']) + 1)
        self.assertEqual(saved['members'][-1]['kind'], 'pet')
        self.assertIn('Clover Test', saved['members'][-1]['name'].values())
        self.assertEqual(self.get(self.admin, request, headers=headers)[0], 409)

    def test_replace_expire_and_validate(self):
        entry = dict(name='Fictional Fern', kind='person', group='family')
        self.assertEqual(self.offer([entry])[0], 200)
        first = self.family()['suggestions']
        for invalid in [[], [entry]*41, [entry, entry], [dict(entry, name='x'*41)],
                        [dict(entry, name='a,b')], [dict(entry, kind='pet')], [dict(entry, admin=True)]]:
            self.assertEqual(self.offer(invalid)[0], 400)
        self.assertEqual(self.family()['suggestions'], first)
        self.assertEqual(self.offer([dict(entry, name='Second Fern')])[0], 200)
        self.assertEqual(self.get(self.admin, dict(first, entries=[]),
                                  headers={'Cookie': test_uploads.admin_cookie(self.server)})[0], 409)
        self.server.name_checks.suggestions.deadline = 0
        self.assertNotIn('suggestions', self.family())

    def test_revision_and_dismissal(self):
        entry = dict(name='Fern Test', kind='person', group='family')
        self.assertEqual(self.offer([entry])[0], 200)
        family = self.family()
        pending = family['suggestions']
        headers = {'Cookie': test_uploads.admin_cookie(self.server)}
        stale = dict(pending, revision='old')
        self.assertEqual(self.get(self.admin, stale, headers=headers)[0], 409)
        self.assertEqual(self.family()['suggestions'], pending)
        self.assertEqual(self.get(self.admin, dict(pending, entries=[]), headers=headers)[0], 200)
        self.assertNotIn('suggestions', self.family())
        self.assertEqual(self.family()['members'], family['members'])
