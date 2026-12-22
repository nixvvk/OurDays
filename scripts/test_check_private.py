"""Tests of check-private.py on a made-up repository and a made-up word list."""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('check_private', HERE / 'check-private.py')
private = importlib.util.module_from_spec(spec)
spec.loader.exec_module(private)
TOKEN = 'gh' + 'p_' + 'a1' * 18


class CheckPrivate(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.repo, self.words = Path(box.name, 'repo'), Path(box.name, 'home', 'words.txt')
        self.repo.mkdir()
        self.words.parent.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.write('old.md', 'Quillfeather is in an old line, and so is 38.7' + '001, -9.1001\n')
        self.commit('Start')
        self.git('branch', 'base')
        self.list('Quillfeather', 'Морськ*', 'Sandy  Cove')
        old, private.ROOT = private.ROOT, self.repo
        self.addCleanup(setattr, private, 'ROOT', old)

    def git(self, *args):
        env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}
        subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=Lia', '-c', 'user.email=lia@example.org',
                        '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True, env=env)

    def write(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text, encoding='utf-8')

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message)

    def list(self, *words):
        self.words.write_text('# a note\n' + '\n'.join(words) + '\n', encoding='utf-8')

    def run_check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = private.main(['--words', str(self.words), '--base', 'base', *args])
        return code, out.getvalue()

    def test_a_word_is_found_in_the_whole_checkout_and_never_printed(self):
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('old.md:1: word 2 of your list', out)
        self.assertNotIn('quillfeather', out.casefold())
        self.assertNotIn('location', out)            # an old line was read when it came in

    def test_a_birthday_is_found_in_every_usual_form(self):
        for entry in ('1985-03-04', '04.03.1985'):
            self.list(entry)
            for text in ('1985-03-04T10:00', '4.3.1985', '04/03/1985', '3/4/1985', '4 March 1985', '4th of March, 1985',
                         'Mar 4, 1985', '4 березня 1985 року'):
                self.write('a.md', text + '\n')
                self.assertIn('a.md:1: word 2', self.run_check()[1], text)
            for text in ('1985-03-05', '14.03.1985', '1985-03-041', 'March 1985', '4 March 1986'):
                self.write('a.md', text + '\n')
                self.assertNotIn('a.md', self.run_check()[1], text)
        self.list('1985-02-30')
        code, out = self.run_check()
        self.assertEqual(code, 2)
        self.assertIn('line 2 of the word list is not a real date', out)

    def test_a_phone_number_is_found_with_any_spaces_and_without_the_country(self):
        self.list('+44 20 7946 0958')
        for text in ('+442079460958', '020 7946 0958', '(020) 7946-0958'):
            self.write('a.md', text + '\n')
            self.assertIn('a.md:1: word 2', self.run_check()[1], text)
        self.write('a.md', '020 7946 0959 and 20794609581\n')
        self.assertNotIn('a.md', self.run_check()[1])

    def test_the_new_list_has_only_notes(self):
        new = self.words.with_name('new.txt')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(private.main(['--init', '--words', str(new)]), 0)
        self.assertEqual(private.read_words(new), [])

    def test_case_endings_line_breaks_file_names_and_allowed_files(self):
        self.list('Quillfeather | old.md', 'Морськ*', 'Sandy  Cove')
        self.assertEqual(self.run_check()[0], 0)
        self.write('a.md', 'біля МОРСЬКОГО берега\nSandy\nCove\nQuillfeathers\n')
        self.write('notes/quillfeather.md', 'nothing\n')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('a.md:1: word 3', out)
        self.assertIn('a.md:2: word 4', out)
        self.assertIn(':0: word 2', out)
        self.assertNotIn('a.md:4', out)              # a whole word only, without the star

    def test_signs_in_added_lines(self):
        self.list('Nobody')
        lines = {'a precise location': '"location": "38.7' + '000,-9.1000"', 'an access token': TOKEN,
                 'a home network address': 'http://192.168' + '.7.20:8770', 'a mail address': 'write to lia@home' + '.test',
                 'a private key': '-----BEGIN ' + 'PRIVATE KEY-----', 'a folder of a real account': '/Users/' + 'lia/Album'}
        for what, line in lines.items():
            with self.subTest(what):
                self.write('new.md', line + '\n')
                code, out = self.run_check()
                self.assertEqual(code, 1)
                self.assertIn(f'new.md:1: looks like {what}', out)
        self.write('new.md', 'lia@example.org, 5+lia@users.noreply.github.com, 192.0.2.10, version 4.3.1, /Users/you/x\n')
        self.assertEqual(self.run_check()[0], 0)

    def test_a_commit_message_and_a_line_taken_out_again_are_public_too(self):
        self.list('Quillfeather | old.md')
        self.write('new.md', 'for Quillfeather\n')
        self.commit('Say hello')
        self.write('new.md', 'for nobody\n')
        self.commit('Remove the name of Quillfeather')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(out.count(': word 2 of your list'), 2)
        self.assertNotIn('new.md:', out)

    def test_new_pictures_are_listed_for_a_look(self):
        self.list('Nobody')
        self.write('docs/beach.JPG', 'x')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('docs/beach.JPG: a picture', out)

    def test_without_words_the_check_is_never_called_clean(self):
        for words in (None, '', '# only a note\n', 'x\n'):
            with self.subTest(words):
                self.words.unlink(missing_ok=True)
                if words is not None:
                    self.words.write_text(words, encoding='utf-8')
                code, out = self.run_check()
                self.assertEqual(code, 2)
                self.assertIn('Incomplete', out)

    def test_a_word_list_inside_a_checkout_is_refused(self):
        inside = self.repo / 'words.txt'
        inside.write_text('Quillfeather\n', encoding='utf-8')
        for args in (['--init', '--words', str(inside)], ['--words', str(inside), '--base', 'base']):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertIn(private.main(args), (1, 2))
            self.assertIn('git checkout', out.getvalue())

    def test_a_text_before_posting(self):
        note = self.words.parent / 'note.md'
        note.write_text('All good.\nSee Sandy Cove.\n', encoding='utf-8')
        code, out = self.run_check('--text', str(note))
        self.assertEqual((code, 'text:2: word 4' in out), (1, True))

    def test_init_makes_a_private_file_once(self):
        path = self.words.parent / 'new' / 'words.txt'
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(private.main(['--init', '--words', str(path)]), 0)
            path.write_text('Quillfeather\n', encoding='utf-8')
            self.assertEqual(private.main(['--init', '--words', str(path)]), 0)
        self.assertEqual(path.read_text(encoding='utf-8'), 'Quillfeather\n')
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_an_unknown_base_is_incomplete(self):
        self.assertEqual(self.run_check('--base', 'no-such-branch')[0], 2)


if __name__ == '__main__':
    sys.exit(unittest.main())
