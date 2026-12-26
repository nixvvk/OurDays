"""The question after the first finished import, the report that can be copied, and what neither may ever do."""
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import re
import time
import unittest

from hosting import tell_us
from hosting.shared_edits import opened
from test_admin_base import AdminBase, HAVE_IMAGES

ROOT = Path(__file__).resolve().parent
URL = '/api/admin/tell-us'
TALK = 'https://github.com/nixvvk/OurDays/discussions'
SECRETS = ('Grandma', 'lake.heic', '/Users/family', '192.168.1.20', 'ben')

spec = importlib.util.spec_from_file_location('scripts_tell_us', ROOT.parent / 'scripts/tell_us.py')
terminal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(terminal)


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class TellUs(AdminBase):
    uploads = True

    def sql(self, statement, *values):
        with opened(self.server.admin.store.db) as db:
            db.execute(statement, values)
            db.commit()

    def file(self, ident, status, reason=''):
        self.sql("INSERT OR REPLACE INTO upload_files VALUES(?,?,?,?,?,?,?)", ident, 'b' * 32, ident, 'lake.heic', ident, status,
                 json.dumps({'reason': reason} if reason else {}))

    def video(self, ident, status, details='{}'):
        self.sql("INSERT OR REPLACE INTO video_files VALUES(?,?,?,?,?,?,?,?,?,?,?)", ident, 'c' * 32, ident, 'lake.mov', ident, 5, 5, status,
                 details, '2026-01-01', 0)

    def answer(self):
        status, body = self.request(URL)
        self.assertEqual(status, 200, body)
        self.assertEqual(set(body), {'ask', 'report'})
        return body

    def test_only_an_administrator_is_asked(self):
        self.file('a', 'published')
        self.assertEqual(self.request(URL)[0], 401)
        self.assertEqual(self.request(URL, {})[0], 401)

    def test_asked_after_the_first_import_and_never_again(self):
        self.login()
        self.assertEqual(self.answer(), {'ask': False, 'report': []})       # nothing was imported
        self.file('a', 'error')
        self.assertFalse(self.answer()['ask'])                              # nothing arrived
        self.file('a', 'published')
        self.assertTrue(self.answer()['ask'])
        self.assertTrue(self.answer()['ask'])                               # looking at it does not answer it
        for wrong in ({'answer': 'good'}, {'photos': 5}, []):
            self.assertEqual(self.request(URL, wrong)[0], 400, wrong)
        self.assertTrue(self.answer()['ask'])
        self.assertEqual(self.request(URL, {}), (200, {'ask': False}))
        self.file('b', 'published')
        self.assertFalse(self.answer()['ask'])
        with closing(self.server.admin.store.connect()) as db:              # nothing about the person or the photos is kept
            self.assertEqual([tuple(r) for r in db.execute("SELECT key,value FROM settings WHERE key LIKE 'tellUs%'")], [('tellUs.done', 'true')])

    def test_a_video_or_a_photo_that_waits_for_a_decision_is_an_import_too(self):
        self.login()
        self.video('v', 'similar')
        self.assertTrue(self.answer()['ask'])

    def test_never_during_an_import(self):
        self.login()
        self.file('a', 'published')
        for status in ('received', 'queued', 'processing'):
            self.file('b', status)
            self.assertFalse(self.answer()['ask'], status)
            self.file('b', 'published')
            self.video('v', status)
            self.assertFalse(self.answer()['ask'], status)
            self.video('v', 'published')
            self.assertTrue(self.answer()['ask'])
        for age, asks in ((60, False), (2 * 86400, True)):                  # an import that was left a day ago is not running
            self.sql('INSERT OR REPLACE INTO import_runs(token,library,source,started) VALUES(?,?,?,?)', 'r', 'l', 'folder', int(time.time()) - age)
            self.assertEqual(self.answer()['ask'], asks)

    def test_the_report_holds_only_known_words(self):
        self.login()
        self.file('ok', 'published')
        self.assertEqual(self.answer()['report'], [])
        self.file('a', 'error', 'Only JPEG, PNG, HEIC and WebP are supported')
        self.file('b', 'error', "Grandma at /Users/family/lake.heic on 192.168.1.20, 48123 photos")
        self.file('c', 'error', "[Errno 13] Permission denied: '/Users/family/lake.heic'")
        self.video('v', 'error', json.dumps({'code': 'too_large'}))
        self.video('w', 'error', json.dumps({'reason': 'ben 48123'}))
        self.sql("INSERT INTO processing_job(module,kind,retry,version,digest,state,total) VALUES('faces','index-new','r','v','d','failed',48123)")
        lines = self.answer()['report']
        self.assertEqual([line.split(':')[0] for line in lines[1:3]], ['System', 'Python'])
        self.assertRegex(lines[0], r'^Our Days [0-9a-z.-]+, database version \d+$')
        self.assertEqual(sorted(lines[3:]), ['Error: faces: unknown (Unknown)', 'Error: photo: format', 'Error: photo: other',
                                             'Error: video: other', 'Error: video: size'])
        text = '\n'.join(lines)
        for secret in (*SECRETS, '48123', str(self.server.server_address[1]), str(self.server.admin.store.db)):
            self.assertNotIn(secret, text)
        self.request('/api/admin/unreadable/done', {'all': True})
        self.assertEqual(self.answer()['report'][3:], ['Error: faces: unknown (Unknown)'])

    def test_the_words_are_still_those_of_the_album(self):
        source = ''.join((ROOT / 'hosting' / name).read_text(encoding='utf-8') for name in ('uploads.py', 'unreadable_files.py', 'photo.py')
                         if (ROOT / 'hosting' / name).is_file())
        for start, _ in tell_us.PHOTO + tell_us.VIDEO:
            self.assertIn(start, source)


class Pages(unittest.TestCase):
    def read(self, name):
        return (ROOT / 'dist' / name).read_text(encoding='utf-8')

    def test_every_link_is_the_same_plain_address_and_gives_no_referrer(self):
        for name in ('admin.html', 'admin-uk.html', 'admin-tell-us.js', 'admin-tell-us.uk.js'):
            text = self.read(name)
            self.assertEqual(set(re.findall(r'https://github\.com/nixvvk/OurDays/discussions[^"\'\s<]*', text)), {TALK}, name)
            links = re.findall(r'<a [^>]*(?:discussions|\$\{talk\})[^>]*>', text)
            self.assertTrue(links, name)
            for link in links:
                self.assertIn('target="_blank" rel="noopener noreferrer"', link, name)
        self.assertIn('<meta name="referrer" content="no-referrer">', self.read('admin.html'))

    def test_the_page_contacts_only_the_album(self):
        for name in ('admin-tell-us.js', 'admin-tell-us.uk.js'):
            text = self.read(name)
            self.assertNotRegex(text, r'fetch\(|sendBeacon|XMLHttpRequest|WebSocket|<img|<iframe|\bsrc=|window\.open|location')
            self.assertEqual(set(re.findall(r'api\((\w+)', text)), {'url'})

    def test_the_bottom_link_is_behind_the_sign_in(self):
        text = self.read('admin.html')
        self.assertLess(text.index('id="admin-workspace" hidden'), text.index(TALK))
        self.assertLess(text.index(TALK), text.index('id="album-version"'))
        self.assertIn('</p></section><p id="album-version"', text)

    def test_nobody_else_is_asked(self):
        for path in (ROOT / 'dist').iterdir():
            if path.suffix in ('.html', '.js') and not path.name.startswith('admin'):
                text = path.read_text(encoding='utf-8')
                self.assertNotIn('OurDays/discussions', text, path.name)
                self.assertNotIn('tell-us', text, path.name)


class Terminal(unittest.TestCase):
    def test_the_report_of_a_failed_command_has_no_text_of_the_error(self):
        def failing(error):
            try:
                terminal_error(error)
            except Exception as caught:
                return caught

        def terminal_error(error):
            raise error
        for error, end in ((RuntimeError("Grandma at /Users/family/lake.heic, ben, 192.168.1.20"), 'RuntimeError'),
                           (OSError(28, 'No space left', '/Users/family/lake.heic'), 'OSError ENOSPC'),
                           (type('Grandma', (Exception,), {})('ben'), 'other')):
            lines = terminal.report(failing(error), ['install', '--folder', '/Users/family'])
            self.assertEqual(lines[-1], 'Error: install, test_tell_us.terminal_error, ' + end)
            text = terminal.after_failure(failing(error), ['install', '--folder', '/Users/family'])
            for line in lines:
                self.assertIn(line, text)
            for secret in (*SECRETS, str(Path.home())):
                self.assertNotIn(secret, text)
        self.assertTrue(terminal.report(ValueError(), ['Grandma'])[-1].startswith('Error: command, unknown,'))
        self.assertRegex(lines[0], r'^Our Days \d')

    def test_nothing_opens_a_connection(self):
        for path in (ROOT / 'hosting/tell_us.py', ROOT.parent / 'scripts/tell_us.py'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'import (?:socket|http|urllib|webbrowser|requests|ssl)|from (?:http|urllib)')

    def test_the_demo_ends_with_the_question(self):
        self.assertEqual(terminal.AFTER_DEMO, 'What stopped you? Tell us: ' + TALK)
        self.assertEqual(terminal.TALK, TALK)
        self.assertIn(TALK, (ROOT.parent / 'docs/guides/talk-to-us.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
