"""Print a small report for review. No network, command output, raw logs or user strings."""
from contextlib import closing
from importlib.metadata import version
import json
from pathlib import Path
import re
import sqlite3
import sys

MODULES = frozenset({'documents', 'nudity', 'faces', 'series', 'covers'})
JOB_KINDS = frozenset({'index-new', 'rescore-all', 'run'})
PROCESSING_CODES = frozenset({
    'timeout', 'database_locked', 'database_error', 'missing_file',
    'permission_denied', 'storage_io', 'worker_unavailable', 'memory_limit',
    'invalid_data', 'unexpected_error', 'input_conflict', 'worker_failed',
    'lease_expired', 'unknown',
})
PROCESSING_ERROR_TYPES = frozenset({
    'ArithmeticError', 'CalledProcessError', 'ConcurrentEdit', 'DatabaseError',
    'EOFError', 'Exception', 'FileExistsError', 'FileNotFoundError',
    'FloatingPointError', 'IndexError', 'IntegrityError', 'InterruptedError',
    'IsADirectoryError', 'JSONDecodeError', 'KeyError', 'LookupError',
    'MemoryError', 'NotADirectoryError', 'OperationalError', 'OSError',
    'OverflowError', 'PermissionError', 'ProcessLookupError', 'ProgrammingError',
    'RuntimeError', 'SubprocessError', 'TimeoutError', 'TimeoutExpired',
    'TypeError', 'UnicodeDecodeError', 'UnicodeError', 'Unknown', 'ValueError',
    'ZeroDivisionError',
})


def release(text):
    return text if re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}(?:-preview\.[0-9]{1,3}(?:-dev)?)?', text) else None


def versions():
    data = {'system': {'linux': 'Linux', 'darwin': 'macOS', 'win32': 'Windows'}.get(sys.platform, 'other'),
            'python': '.'.join(map(str, sys.version_info[:3])), 'sqlite': sqlite3.sqlite_version}
    for package in ('pillow', 'pillow-heif'):
        try:
            data[package] = release(version(package))
        except Exception:
            data[package] = None
    try:
        # The checkout version may differ from the running service.
        source = Path(__file__).resolve().parents[1] / 'album/hosting/shared_edits.py'
        match = re.search(r"^ALBUM_VERSION='([^']+)'$", source.read_text(encoding='utf-8'), re.M)
        data['checkout'] = release(match[1]) if match else None
    except Exception:
        data['checkout'] = None
    return data


def details(path):
    uri = path.expanduser().resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        schema = db.execute('PRAGMA user_version').fetchone()[0]
        total, published, errors = db.execute("""
            SELECT count(*), count(CASE WHEN status='published' THEN 1 END),
                   count(CASE WHEN status='error' THEN 1 END) FROM upload_files
        """).fetchone()
        # The stored reason may contain arbitrary text. Map it to fixed codes here.
        codes = []
        for (payload,) in db.execute("SELECT substr(payload,1,4096) FROM upload_files "
                                     "WHERE status='error' ORDER BY rowid DESC LIMIT 3"):
            try:
                reason = json.loads(payload)['reason']
                if not isinstance(reason, str):
                    raise ValueError
            except (TypeError, KeyError, ValueError, RecursionError):
                reason = ''
            code = 'PROCESSING'
            for prefix, token in [('This photo has no capture date.', 'DATE_MISSING'),
                                  ('Could not read the photo or check it for documents.', 'READ_OR_OCR'),
                                  ('Only JPEG, PNG, HEIC and WebP are supported', 'FORMAT'),
                                  ('Animated images are not supported', 'ANIMATION')]:
                if reason.startswith(prefix):
                    code = token
                    break
            codes.append(code)
        result = dict(schema=schema, upload_rows=total, published_uploads=published, upload_errors=errors,
                      recent_upload_error_codes=codes)
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'processing_job' in tables:
            failed = db.execute("SELECT count(*) FROM processing_job WHERE state='failed'").fetchone()[0]
            if 'processing_error' in tables:
                rows = db.execute("""
                    SELECT CASE WHEN typeof(j.module)='text' THEN substr(j.module,1,32) END,
                           CASE WHEN typeof(j.kind)='text' THEN substr(j.kind,1,32) END,
                           CASE WHEN typeof(e.code)='text' THEN substr(e.code,1,64) END,
                           CASE WHEN typeof(e.error_type)='text' THEN substr(e.error_type,1,64) END
                    FROM processing_job j LEFT JOIN processing_error e ON e.job=j.id
                    WHERE j.state='failed' ORDER BY j.id DESC LIMIT 5
                """).fetchall()
            else:
                rows = db.execute("""
                    SELECT CASE WHEN typeof(module)='text' THEN substr(module,1,32) END,
                           CASE WHEN typeof(kind)='text' THEN substr(kind,1,32) END,
                           NULL, NULL
                    FROM processing_job WHERE state='failed' ORDER BY id DESC LIMIT 5
                """).fetchall()
            result['processingFailed'] = failed
            result['processingFailures'] = [
                {
                    'module': module if module in MODULES else 'other',
                    'kind': kind if kind in JOB_KINDS else 'other',
                    'code': code if code in PROCESSING_CODES else 'unknown',
                    'errorType': error_type if error_type in PROCESSING_ERROR_TYPES else 'Unknown',
                }
                for module, kind, code, error_type in rows
            ]
        return result


def main(args):
    report = versions()
    status = 0
    if args:
        if len(args) != 2 or args[0] != '--database':
            report['check'] = 'BAD_ARGUMENTS'
            status = 2
        else:
            try:
                report.update(details(Path(args[1])))
            except Exception:
                report['check'] = 'DATABASE_UNAVAILABLE'
                status = 1
    print(json.dumps(report, sort_keys=True, indent=2))
    return status


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
