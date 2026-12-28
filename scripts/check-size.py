#!/usr/bin/env python3
"""Keep source files small enough to read whole.

    python3 scripts/check-size.py            fail when a file is over its limit
    python3 scripts/check-size.py --write    lower the limits of large files that became smaller

A source file has at most 1,000 lines and 64 KB. The files that were larger when this check began are in
size-limits.txt, each with a ceiling of its own: its size then and a little room for fixes. New work goes into a new
file. --write never raises a ceiling; raising one is an edit of size-limits.txt that the reviewer has to agree to.
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = 'scripts/size-limits.txt'
LINES, KB = 1000, 64
ROOM_LINES, ROOM_KB = 50, 3
KINDS = {'.py', '.js', '.mjs', '.cjs', '.swift', '.cs', '.xaml', '.css', '.html', '.sh', '.ps1'}
# Written by album/build_locales.py from the English pages, which are checked.
GENERATED = {'album/dist/' + name for name in ('admin-uk.html', 'admin.uk.js', 'admin-held-names.uk.js', 'admin-own-adds.uk.js', 'admin-tell-us.uk.js', 'admin-short-home.uk.js', 'admin-held-dates.uk.js', 'admin-aside.uk.js', 'admin-import-people.uk.js', 'app.uk.js', 'event-shoot.uk.js', 'highlight-editor.uk.js',
                                               'locale-data.js', 'uk.html', 'upload-uk.html', 'upload.uk.js', 'upload-shoot.uk.js')}


def sizes(root):
    """{path: (lines, KB)} of the source files that git tracks or would add."""
    names = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                           check=True, capture_output=True).stdout.decode('utf-8').split('\0')
    found = {}
    for name in sorted(set(names)):
        path = root / name
        if Path(name).suffix not in KINDS or name in GENERATED or not path.is_file():
            continue
        data = path.read_bytes().replace(b'\r\n', b'\n')
        lines = data.count(b'\n') + (not data.endswith(b'\n') and bool(data))
        found[name] = (lines, -(-len(data) // 1024))
    return found


def ceilings(root):
    """{path: (lines, KB)} from the list. A line is: lines, KB, path."""
    rows = {}
    for text in (root / LIST).read_text(encoding='utf-8').splitlines():
        if text.strip() and not text.startswith('#'):
            lines, kb, name = text.split(None, 2)
            rows[name] = (int(lines), int(kb))
    return rows


def problems(found, allowed):
    out = []
    for name, (lines, kb) in found.items():
        top_lines, top_kb = allowed.get(name, (LINES, KB))
        if lines > top_lines or kb > top_kb:
            out.append(f'{name}: {lines:,} lines and {kb} KB; the limit is {top_lines:,} lines and {top_kb} KB')
    return out


def lowered(found, allowed):
    """The list after files became smaller: never a higher ceiling, and no entry for a file that no longer needs one."""
    rows = {}
    for name, (top_lines, top_kb) in allowed.items():
        lines, kb = found.get(name, (0, 0))
        if lines > LINES or kb > KB:
            rows[name] = (min(top_lines, lines + ROOM_LINES), min(top_kb, kb + ROOM_KB))
    return rows


def write(root, rows):
    path = root / LIST
    head = [text for text in path.read_text(encoding='utf-8').splitlines() if text.startswith('#')]
    body = [f'{lines:>6} {kb:>4} {name}' for name, (lines, kb) in sorted(rows.items(), key=lambda row: (-row[1][0], row[0]))]
    path.write_text('\n'.join(head + body) + '\n', encoding='utf-8')


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description='Keep source files small enough to read whole.')
    parser.add_argument('--write', action='store_true', help='lower the limits of large files that became smaller')
    args = parser.parse_args(argv)
    found, allowed = sizes(root), ceilings(root)
    wrong = problems(found, allowed)
    if args.write:
        write(root, lowered(found, allowed))
    for text in wrong:
        print(text)
    if wrong:
        print('Put the new code into a file of its own, or move a finished part out first. Do not join lines to fit.')
    print(f'{len(found)} source files, {len(wrong)} over the limit.')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
