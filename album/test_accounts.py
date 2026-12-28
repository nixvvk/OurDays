"""Accounts alone (hosting/accounts.py): no server and no pages. test_admin.py and test_admin_cookies.py sign in as a browser does."""
import contextlib
import sqlite3
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hosting import accounts, admin_log


class AccountsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'album.sqlite3'
        self.connect = lambda: sqlite3.connect(path)
        with contextlib.closing(self.connect()) as db, db:
            admin_log.create_table(db)
            db.execute("ALTER TABLE admin_log ADD COLUMN admin TEXT NOT NULL DEFAULT ''")  # as the store does
            db.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL)')
            accounts.create_table(db)
        store = SimpleNamespace(db=path, connect=self.connect, lock=threading.Lock())
        self.journal, self.finished = admin_log.AdminLog(store), []
        shared = Path(tmp.name) / 'admin-password'
        shared.write_text(accounts.hash_password('shared made-up pass', rounds=100000), encoding='utf-8')
        self.accounts = accounts.Accounts(store, self.journal, self.finished.append, shared)

    def log(self):
        with contextlib.closing(self.connect()) as db:
            return db.execute('SELECT action,photo,admin FROM admin_log ORDER BY id').fetchall()

    def test_a_wrong_password_waits_a_second_and_is_in_the_log(self):
        with patch('time.sleep') as wait:
            for tries in range(1, accounts.ADMIN_MAX_FAILURES + 1):
                with self.assertRaises(PermissionError):
                    self.accounts.login('wrong')
                self.assertEqual([c.args for c in wait.call_args_list], [(1,)] * tries)
            with self.assertRaises(TimeoutError):
                self.accounts.login('shared made-up pass')
        self.assertEqual(self.log(), [('login-failed', '', '')] * accounts.ADMIN_MAX_FAILURES)

    def test_the_first_account_ends_the_setup_and_the_shared_password(self):
        token = self.accounts.login('shared made-up pass')
        self.assertEqual((self.accounts.who(token), self.finished), ('', []))
        self.assertTrue(self.accounts.add_account('Olena', 'one made-up pass', 'shared made-up pass')['signedOut'])
        self.assertEqual(len(self.finished), 1)          # inside the transaction that adds the account
        self.assertIsNone(self.accounts.who(token))
        with patch('time.sleep'), self.assertRaises(PermissionError):
            self.accounts.login('shared made-up pass')
        self.assertEqual(self.accounts.who(self.accounts.login('one made-up pass', 'olena')), 'Olena')
        self.assertEqual(self.log(), [('login', '', ''), ('admin-added', 'Olena', ''), ('login-failed', '', ''), ('login', '', 'Olena')])
