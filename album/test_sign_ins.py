"""Sign-ins of named administrators through a restart (hosting/sign_ins.py): what keeps them, what ends them, and that
a missing, damaged or locked file never stops the album and never lets anybody in."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import home_album
from hosting import sign_ins

FAMILY = home_album.ROOT / 'fixtures/lantern-bay-family.json'
FIRST, SECOND = 'made-up password 1', 'made-up password 2'


class SignInTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name).resolve() / 'album'
        self.file = self.folder / 'album.sqlite3.sign-ins.sqlite3'
        self.server = None
        self.addCleanup(self.stop)
        self.start()
        with self.db() as db:
            for name in ('Mum', 'Dad'):
                self.admin.accounts.insert_account(db, name, self.admin.accounts.new_password(FIRST), 'now')

    def start(self, folder=None):
        self.stop()
        self.server, _ = home_album.build(folder or self.folder, FAMILY, port=0, this_computer_only=True,
                                          document_check=lambda path: {'suspected': False, 'reason': ''})
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        self.thread.start()
        self.admin = self.server.admin

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server.uploads.close()
            self.thread.join()
            self.server = None

    @contextlib.contextmanager
    def db(self, path=None):
        with contextlib.closing(sqlite3.connect(path or self.folder / 'album.sqlite3')) as db, db:
            yield db

    def rows(self):
        with self.db(self.file) as db:
            return db.execute('SELECT * FROM sign_in').fetchall()

    def names(self, *tokens):
        return [self.admin.accounts.who(token) for token in tokens]

    def test_a_restart_keeps_named_sign_ins_and_the_file_holds_no_token(self):
        self.assertFalse(self.file.exists(), 'no file before the first sign-in')
        mum, dad = self.admin.accounts.login(FIRST, 'mum'), self.admin.accounts.login(FIRST, 'Dad')
        self.start()
        self.assertEqual(self.names(mum, dad, '', 'made-up token', None), ['Mum', 'Dad', None, None, None])
        content = self.file.read_bytes()
        with self.db() as db:
            secrets = [mum, dad] + [stored for stored, in db.execute('SELECT hash FROM admins')]
        for secret in secrets:
            self.assertNotIn(secret.encode(), content)
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual([p.name for p in self.folder.glob('*sign-ins*')], [self.file.name])

    def test_twelve_hours_also_over_a_restart_and_with_a_wrong_clock(self):
        token = self.admin.accounts.login(FIRST, 'Mum')
        (_, _, _, started, ends), = self.rows()
        self.assertEqual(ends - started, 12 * 3600)
        real = time.time
        for shift, name in ((12 * 3600 - 60, 'Mum'), (12 * 3600 + 1, None), (-3600, None)):
            with self.subTest(shift=shift), patch.object(sign_ins.time, 'time', side_effect=lambda: real() + shift):
                again = sign_ins.SignIns(self.server.store, 12 * 3600)
                self.assertEqual(again.who(token), name)
        with patch.object(sign_ins.time, 'time', side_effect=lambda: real() + 12 * 3600 + 1):
            self.assertIsNone(self.admin.accounts.who(token))
        with self.db(self.file) as db:      # a row that claims more than 12 hours
            db.execute('UPDATE sign_in SET ends=ends+86400')
        self.start()
        self.assertIsNone(self.admin.accounts.who(token))

    def test_sign_out_a_new_password_and_a_removed_account_end_it(self):
        out, here, there, dad = (self.admin.accounts.login(FIRST, name) for name in ('Mum', 'Mum', 'Mum', 'Dad'))
        self.admin.accounts.logout(out)
        self.admin.actor.name = 'Mum'
        self.admin.accounts.change_password(FIRST, SECOND, here)
        expected = [None, 'Mum', None, 'Dad']
        self.assertEqual(self.names(out, here, there, dad), expected)
        self.start()
        self.assertEqual(self.names(out, here, there, dad), expected)
        self.admin.actor.name = 'Mum'
        self.admin.accounts.remove_account('Dad', SECOND)
        self.assertEqual(self.names(here, dad), ['Mum', None])
        with self.db() as db:       # the same name again is another account
            self.admin.accounts.insert_account(db, 'Dad', self.admin.accounts.new_password(FIRST), 'now')
        self.start()
        self.assertEqual(self.names(here, dad), ['Mum', None])
        self.assertEqual(len(self.rows()), 1)

    def test_a_password_set_in_the_terminal_ends_it_while_the_album_runs(self):
        mum, dad = self.admin.accounts.login(FIRST, 'Mum'), self.admin.accounts.login(FIRST, 'Dad')
        done = subprocess.run([sys.executable, '-B', 'hosting/shared_edits.py', 'add-admin', 'Mum', '--db', str(self.folder / 'album.sqlite3')],
                              input=f'{SECOND}\n{SECOND}\n', capture_output=True, text=True, encoding='utf-8', cwd=home_album.ROOT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.names(mum, dad), [None, 'Dad'])
        self.start()
        self.assertEqual(self.names(mum, dad), [None, 'Dad'])

    def test_a_password_that_changes_during_the_sign_in_does_not_count(self):
        verify = self.admin.accounts.verify

        def slow(*args):
            name = verify(*args)
            with self.db() as db:
                db.execute("UPDATE admins SET hash=? WHERE key='mum'", (self.admin.accounts.new_password(SECOND),))
            return name
        with patch.object(self.admin.accounts, 'verify', side_effect=slow):
            token = self.admin.accounts.login(FIRST, 'Mum')
        self.assertIsNone(self.admin.accounts.who(token))

    def test_a_backup_holds_no_sign_in_and_a_restored_album_starts_without(self):
        token = self.admin.accounts.login(FIRST, 'Mum')
        drive = Path(self.tmp.name).resolve() / 'drive'
        drive.mkdir()
        self.server.backup.set_folder(str(drive))
        self.assertTrue(self.server.backup.run()['ok'])
        found = [p for p in drive.rglob('*') if p.is_file()]
        self.assertFalse([p for p in found if 'sign-in' in p.name])
        proof = self.rows()[0][2].encode()
        for path in found:
            content = path.read_bytes()
            self.assertFalse(sign_ins.digest(token).encode() in content or proof in content, path.name)
        copy, = (drive / 'album-backup/database').glob('edits-*.sqlite3')
        self.stop()
        # The worst case: the database is put back in the same folder, beside the old file, and the password is the same.
        for ext in ('-wal', '-shm'):
            (self.folder / ('album.sqlite3' + ext)).unlink(missing_ok=True)
        shutil.copyfile(copy, self.folder / 'album.sqlite3')
        self.start()
        self.assertIsNone(self.admin.accounts.who(token))
        self.assertEqual(self.admin.accounts.who(self.admin.accounts.login(FIRST, 'Mum')), 'Mum')

    def test_without_a_usable_file_the_album_starts_and_people_sign_in_again(self):
        def damaged():
            self.file.write_bytes(b'not a database' * 200)

        def other():
            self.file.unlink()
            with self.db(self.file) as db:
                db.execute('CREATE TABLE sign_in(something)')

        def wrong():
            with self.db(self.file) as db:
                db.execute("UPDATE sign_in SET started='soon',ends=NULL")
        for broken in (self.file.unlink, damaged, other, wrong):
            with self.subTest(broken=broken.__name__):
                token = self.admin.accounts.login(FIRST, 'Mum')
                self.stop()
                broken()
                self.start()
                self.assertIsNone(self.admin.accounts.who(token))
                again = self.admin.accounts.login(FIRST, 'Mum')
                self.start()
                self.assertEqual(self.admin.accounts.who(again), 'Mum')

    @unittest.skipIf(os.name == 'nt', 'Windows accounts often may not make links')
    def test_a_link_in_its_place_is_never_followed(self):
        notes = Path(self.tmp.name) / 'notes'
        notes.write_bytes(b'untouched')
        self.file.symlink_to(notes)
        token = self.admin.accounts.login(FIRST, 'Mum')
        self.assertEqual((notes.read_bytes(), self.file.is_symlink(), self.admin.accounts.who(token)), (b'untouched', False, 'Mum'))

    def test_a_sign_out_lasts_although_the_file_was_locked(self):
        token = self.admin.accounts.login(FIRST, 'Mum')
        with contextlib.closing(sqlite3.connect(self.file, isolation_level=None)) as other, \
                patch.object(sign_ins.os, 'unlink', side_effect=PermissionError):     # as on Windows while it is open
            other.execute('BEGIN EXCLUSIVE')
            self.admin.accounts.logout(token)
            self.assertIsNone(self.admin.accounts.who(token))
            self.assertTrue(self.admin.accounts.sign_ins.unsaved)
            started = sign_ins.SignIns(self.server.store, 12 * 3600)        # an album that starts now
            self.assertIsNone(started.who(token))
            other.execute('ROLLBACK')
        self.assertEqual(len(self.rows()), 1)
        self.admin.accounts.sign_ins.retry = 0
        self.admin.accounts.who('')
        self.admin.accounts.who('any request')
        self.assertEqual((self.rows(), self.admin.accounts.sign_ins.unsaved), ([], False))

    def test_a_folder_that_cannot_be_written_only_costs_the_restart(self):
        with patch.object(sign_ins.os, 'open', side_effect=PermissionError):
            token = self.admin.accounts.login(FIRST, 'Mum')
        self.assertEqual(self.admin.accounts.who(token), 'Mum')
        self.start()
        self.assertIsNone(self.admin.accounts.who(token))


if __name__ == '__main__':
    unittest.main()
