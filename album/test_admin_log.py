"""Who acts and the log of the admin page alone (hosting/admin_log.py): no server and no sign-in."""
import contextlib
import sqlite3
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

from hosting import admin_log


class AdminLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.connect = lambda: sqlite3.connect(Path(tmp.name) / 'album.sqlite3')
        self.journal = admin_log.AdminLog(SimpleNamespace(connect=self.connect))
        with contextlib.closing(self.connect()) as db, db:
            admin_log.create_table(db)
            db.execute("ALTER TABLE admin_log ADD COLUMN admin TEXT NOT NULL DEFAULT ''")  # as the store does

    def lines(self):
        with contextlib.closing(self.connect()) as db:
            return db.execute('SELECT action,photo,event,kind,admin FROM admin_log ORDER BY id').fetchall()

    def test_a_line_carries_the_name_of_its_own_thread(self):
        self.journal.who = 'Olena'
        seen = []

        def other():
            seen.append(self.journal.who)
            self.journal.log('import-confirm', 'p1', 'e1', 'k')
            self.journal.who = 'Danylo'
            self.journal.log('restore', 'p2')
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        self.journal.log('login')
        self.assertEqual(seen, [''])
        self.assertEqual(self.lines(), [('import-confirm', 'p1', 'e1', 'k', ''), ('restore', 'p2', '', '', 'Danylo'),
                                        ('login', '', '', '', 'Olena')])

    def test_a_line_goes_back_with_the_transaction_of_its_caller(self):
        with contextlib.closing(self.connect()) as db:
            admin_log.write(db, 'delete', 'p1', who='Olena')
            db.rollback()
            admin_log.write(db, 'focus-add', kind='3')
            db.commit()
        self.assertEqual(self.lines(), [('focus-add', '', '', '3', '')])

    def test_nobody_and_no_name_are_the_same(self):
        self.assertEqual(self.journal.who, '')
        self.journal.who = None
        self.assertEqual(self.journal.who, '')
