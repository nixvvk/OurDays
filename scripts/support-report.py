"""Print a small report for review. No network, command output, raw logs or user strings."""
from contextlib import closing
from importlib.metadata import version
import json
from pathlib import Path
import re
import sqlite3
import sys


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
        return dict(schema=schema, upload_rows=total, published_uploads=published, upload_errors=errors,
                    recent_upload_error_codes=codes)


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
