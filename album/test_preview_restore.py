"""Restore a fictional current backup with each previous release, when its tag is available."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unittest
import zipfile

import restore_check
from hosting import processing_backup
import test_video_backup


class PreviousRestore(test_video_backup.BackupAlbum):
    def test_answers_have_a_required_independent_check(self):
        with closing(self.server.admin.store.connect()) as db:
            empty = processing_backup.proof(db)
            db.execute("INSERT INTO person_grown_up VALUES('ben',2020)")
            saved = processing_backup.proof(db)
            self.assertEqual(empty['decisionsSHA256'], saved['decisionsSHA256'])
            self.assertNotEqual(empty['grownUpSHA256'], saved['grownUpSHA256'])
            restore_check.verify_processing(db, dict(processing=saved))
            missing = saved.copy()
            del missing['grownUpSHA256']
            with self.assertRaises(restore_check.Mismatch):
                restore_check.verify_processing(db, dict(processing=missing))
            db.execute("UPDATE person_grown_up SET since=2021")
            with self.assertRaises(restore_check.Mismatch):
                restore_check.verify_processing(db, dict(processing=saved))
            db.execute('DROP TABLE person_grown_up')
            with self.assertRaises(restore_check.Mismatch):
                restore_check.verify_processing(db, dict(processing=saved))
            # A Preview 5 source has neither the table nor its check.
            self.assertEqual(restore_check.verify_processing(db, dict(processing=missing)), empty)

    def previous(self, tag):
        repo = Path(__file__).resolve().parents[1]
        if not shutil.which('git') or subprocess.run(
                ['git', 'rev-parse', '--verify', '--quiet', 'refs/tags/' + tag], cwd=repo,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            self.skipTest('Fetch ' + tag + ' to exercise its restore tool')
        archive = self.base / 'source.zip'
        subprocess.run(['git', 'archive', '--format=zip', '-o', str(archive), 'refs/tags/' + tag, 'album'],
                       cwd=repo, check=True)
        with zipfile.ZipFile(archive) as source:
            source.extractall(self.base / tag)
        self.as_admin('/api/admin/backup')
        for answers in ([], [('ben', 2020)]):
            with self.subTest(answers=answers):
                if answers:
                    self.change('INSERT INTO person_grown_up VALUES(?,?)', *answers[0])
                result = self.back_up()
                self.assertTrue(result['ok'], result)
                target = self.base / ('restored-' + str(len(answers)))
                child = subprocess.run([sys.executable, '-E', '-s', '-c',
                    'import sys, restore; from pathlib import Path; '
                    'sys.exit(restore.main(Path(sys.argv[1]), Path(sys.argv[2]), "START"))',
                    str(self.folder), str(target)], cwd=self.base / tag / 'album',
                    capture_output=True, timeout=120)
                self.assertEqual(child.returncode, 0, child.stdout + child.stderr)
                with closing(sqlite3.connect(target / 'album.sqlite3')) as db:
                    self.assertEqual(db.execute('SELECT member,since FROM person_grown_up').fetchall(), answers)

    def test_preview_5(self):
        self.previous('v0.1.0-preview.5')

    def test_preview_5_1(self):
        self.previous('v0.1.0-preview.5.1')
