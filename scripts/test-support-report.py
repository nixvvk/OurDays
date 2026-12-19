from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class SupportReportTests(unittest.TestCase):
    def report(self, result, *args):
        program = Path(__file__).with_name('support-report.py')
        output = subprocess.run([sys.executable, '-I', program, *args], capture_output=True, timeout=10)
        self.assertEqual(output.returncode, result)
        self.assertEqual(output.stderr, b'')
        self.assertNotIn(b'NEVER_PRINT', output.stdout)
        return json.loads(output.stdout)

    def test_explicit_and_read_only(self):
        self.assertNotIn('upload_rows', self.report(0))
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'NEVER_PRINT #1.sqlite3'
            self.assertEqual('DATABASE_UNAVAILABLE', self.report(1, '--database', p)['check'])
            self.assertFalse(p.exists())
            self.assertEqual('BAD_ARGUMENTS', self.report(2, 'NEVER_PRINT')['check'])
            with closing(sqlite3.connect(p)) as db:
                db.execute('CREATE TABLE upload_files(status,payload)')
                db.executemany('INSERT INTO upload_files VALUES(?,?)', [
                    ('error', '{}'), ('error', '{"reason":"NEVER_PRINT"}'),
                    ('published', 'NEVER_PRINT'), ('error', 'NEVER_PRINT'),
                    ('error', '{"reason":"This photo has no capture date. NEVER_PRINT"}')])
                db.commit()
            original = p.read_bytes()
            report = self.report(0, '--database', p)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(report['recent_upload_error_codes'], ['DATE_MISSING', 'PROCESSING', 'PROCESSING'])
            self.assertEqual([report[k] for k in ('upload_rows', 'published_uploads', 'upload_errors')], [5, 1, 4])
            self.assertNotIn('processingFailed', report)
            self.assertNotIn('processingFailures', report)

    def test_processing_failures_reported_and_sanitized(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'NEVER_PRINT #2.sqlite3'
            with closing(sqlite3.connect(p)) as db:
                db.execute('CREATE TABLE upload_files(status,payload)')
                db.execute('CREATE TABLE processing_job(id INTEGER PRIMARY KEY, kind TEXT, module TEXT, state TEXT)')
                db.executemany('INSERT INTO processing_job VALUES(?,?,?,?)', [
                    (1, 'index-new', 'documents', 'done'),
                    (2, 'index-new', 'faces', 'failed'),
                ])
                db.commit()
            original = p.read_bytes()
            pre_upgrade = self.report(0, '--database', p)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(pre_upgrade['processingFailed'], 1)
            self.assertEqual(pre_upgrade['processingFailures'], [
                {'module': 'faces', 'kind': 'index-new', 'code': 'unknown', 'errorType': 'Unknown'},
            ])

            with closing(sqlite3.connect(p)) as db:
                db.execute('CREATE TABLE processing_error(job INTEGER PRIMARY KEY, code TEXT, error_type TEXT, at INTEGER)')
                db.executemany('INSERT INTO processing_job VALUES(?,?,?,?)', [
                    (3, 'run', 'series', 'failed'),
                    (4, 'rescore-all', 'nudity', 'failed'),
                    (5, 'NEVER_PRINT', 'NEVER_PRINT', 'failed'),
                    (6, 'index-new', 'covers', 'failed'),
                    (7, 'run', 'documents', 'failed'),
                    (8, 'index-new', 'faces', 'queued'),
                ])
                db.executemany('INSERT INTO processing_error VALUES(?,?,?,?)', [
                    (3, 'input_conflict', 'ConcurrentEdit', 100),
                    (4, 'timeout', 'TimeoutExpired', 200),
                    (5, 'NEVER_PRINT', 'NEVER_PRINT', 300),
                    (6, 'database_locked', 'OperationalError', 400),
                    (7, 'missing_file', 'FileNotFoundError', 500),
                    (8, 'NEVER_PRINT', 'NEVER_PRINT', 600),
                ])
                db.commit()
            original = p.read_bytes()
            report = self.report(0, '--database', p)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(report['processingFailed'], 6)
            self.assertEqual(report['processingFailures'], [
                {'module': 'documents', 'kind': 'run', 'code': 'missing_file', 'errorType': 'FileNotFoundError'},
                {'module': 'covers', 'kind': 'index-new', 'code': 'database_locked', 'errorType': 'OperationalError'},
                {'module': 'other', 'kind': 'other', 'code': 'unknown', 'errorType': 'Unknown'},
                {'module': 'nudity', 'kind': 'rescore-all', 'code': 'timeout', 'errorType': 'TimeoutExpired'},
                {'module': 'series', 'kind': 'run', 'code': 'input_conflict', 'errorType': 'ConcurrentEdit'},
            ])


if __name__ == '__main__':
    unittest.main()
