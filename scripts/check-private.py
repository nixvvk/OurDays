"""Look for private data before it is pushed, posted or merged.

    python3 scripts/check-private.py --init              make the empty word list, outside the repository
    python3 scripts/check-private.py                     check the change since origin/main and the whole checkout
    python3 scripts/check-private.py --base REF          compare with another commit
    python3 scripts/check-private.py --text FILE         check a text before posting it (- reads standard input)

The family's own words (names, places, addresses) stay in a file on the owner's computer, never in the repository.
A finding names the file, the line and the number of the word in that list. It never prints the word itself, so the
output can be shared with an assistant. Standard library only. Reads files and git, changes nothing, sends nothing.

Exit codes: 0 nothing found; 1 something found; 2 the check is incomplete, for example without a word list."""
import argparse
import fnmatch
import os
import re
import subprocess
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = Path.home() / '.ourdays-private' / 'words.txt'
START = """# PRIVATE WORDS OF YOUR FAMILY
#
# Before anything goes to the public project, a program looks for these words and stops if it finds one.
# This file stays on this computer. It is never sent or published.
#
# HOW TO FILL IT IN: write under each heading, one entry on a line, then save.
# Lines that start with # are notes. The examples are invented. Skip a heading you do not need.


# 1. NAMES: first names, last names and nicknames of family, friends and pets.
#    Example:  Bramblewick
#    Example:  Оленчук*     (the star finds every ending: Оленчука, Оленчуком)


# 2. HOME ADDRESSES: the street, and the postcode. No house number alone. Cities only if you want them private.
#    Example:  Hillview Street


# 3. CONTACTS: phone numbers and mail addresses. Spaces in a number do not matter.
#    Example:  +44 20 7946 0000


# 4. BIRTHDAYS: year-month-day. Other ways to write the same date are found too.
#    Example:  1985-03-14


# 5. ANYTHING ELSE: the name of your home server or Wi-Fi, a school, your own web address.


# If a word is found where it is not about your family, allow it in that file:  Hillview | docs/guides/*.md
"""
MONTHS = tuple(zip(
    'january february march april may june july august september october november december'.split(),
    'січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня'.split()))
MEDIA = {'.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.gif', '.tif', '.tiff', '.mov', '.mp4', '.m4v', '.mp3',
         '.m4a', '.wav', '.db', '.sqlite', '.sqlite3', '.zip', '.p12', '.pem', '.key', '.crt'}
# General signs of private data. They run on the lines a change adds: older lines were read when they came in.
SIGNS = (
    ('an access token', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[abpr]-[\w-]{10,})')),
    ('a private key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
    ('a home network address', re.compile(r'(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\d.])')),
    ('a mail address', re.compile(r'(?<![\w.+-])[\w.+-]+@(?!(?:[\w-]+\.)*example\.(?:com|org|net)\b|users\.noreply\.github\.com\b)(?:[\w-]+\.)+[a-z]{2,}\b', re.I)),
    ('a folder of a real account', re.compile(r'(?:/Users/|/home/|\\Users\\)(?!(?:you|name|user|me|family|example|runner|public|shared)\b)[A-Za-z][\w.-]*', re.I)),
    ('a precise location', re.compile(r'(?<![\d.])-?\d{1,2}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}(?![\d.])')),
)
SENT_BY_TOOLS = {'noreply@anthropic.com', 'noreply@github.com'}


def plain(text):
    return unicodedata.normalize('NFC', text).casefold()


def outside_git(path):
    """The word list must not sit where git could pick it up."""
    folder = path.expanduser().resolve().parent
    return not any((f / '.git').exists() for f in (folder, *folder.parents))


def date_pattern(word):
    """A birthday in the usual ways to write it, or None when the word is not a date."""
    found = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})\.(\d{1,2})\.(\d{4})', word)
    if not found:
        return None
    year, month, day = map(int, found.groups()[:3] if found[1] else found.groups()[:2:-1])
    date(year, month, day)  # refuses a day that does not exist
    english, ukrainian = MONTHS[month - 1]
    name = rf'(?:{english}|{english[:3]}|{ukrainian})\.?'
    d, m, sign = rf'0?{day}', rf'0?{month}', r'\s*[-./]\s*'
    ways = (year, m, d), (d, m, year), (m, d, year)
    texts = [sign.join(map(str, way)) for way in ways]
    texts += [rf'{d}(?:st|nd|rd|th)?\s+(?:of\s+)?{name},?\s+{year}', rf'{name}\s+{d}(?:st|nd|rd|th)?,?\s+{year}']
    return re.compile(rf'(?<!\d)(?:{"|".join(texts)})(?!\d)')


def phone_pattern(word):
    """A phone number with any spaces or signs in it, also without the country code. None when it is not one."""
    digits = re.sub(r'\D', '', word)
    if not re.fullmatch(r'\+?[\d\s()./-]+', word) or len(digits) < 7:
        return None
    return re.compile((r'(?<!\d)' if len(digits) <= 9 else '') + r'[\s()./-]*'.join(digits[-9:]) + r'(?!\d)')


def read_words(path):
    """[(number, pattern, allowed files)]. The number is the line in the file."""
    words = []
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        word, _, allowed = line.partition('|')
        word = plain(word.strip())
        try:
            special = date_pattern(word) or phone_pattern(word)
        except ValueError:
            raise ValueError(f'line {number} of the word list is not a real date') from None
        if special:
            words.append((number, special, [a.strip() for a in allowed.split(',') if a.strip()]))
            continue
        start, tail = word.rstrip('*').strip(), word.endswith('*')
        if len(start) < 2:
            raise ValueError(f'line {number} of the word list is too short to search for')
        # Not \b: it does not work beside a sign such as a dot or an apostrophe.
        parts = r'\s+'.join(map(re.escape, start.split()))
        pattern = re.compile(r'(?<!\w)' + parts + ('' if tail else r'(?!\w)'))
        words.append((number, pattern, [a.strip() for a in allowed.split(',') if a.strip()]))
    return words


def git(*args):
    done = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True)
    if done.returncode:
        raise RuntimeError(done.stderr.decode('utf-8', 'replace').strip() or 'git failed')
    return done.stdout.decode('utf-8', 'replace')


def check_words(name, lines, words):
    lines = list(lines)
    text = plain('\n'.join(line for _, line in lines))
    for entry, pattern, allowed in words:
        if any(fnmatch.fnmatch(name, a) for a in allowed):
            continue
        # On the whole text and not line by line: it is faster, and a name can be split over two lines.
        for match in pattern.finditer(text):
            yield f'{name}:{lines[text.count(chr(10), 0, match.start())][0]}: word {entry} of your list'


def check_signs(name, lines):
    for number, line in lines:
        for what, pattern in SIGNS:
            if any(m.group().lower() not in SENT_BY_TOOLS for m in pattern.finditer(line)):
                yield f'{name}:{number}: looks like {what}'


def added(base):
    """The lines and the files a change adds: ({file: [(line number, text)]}, [new or changed media files])."""
    files, name, number = {}, None, 0
    # Uncommitted work counts too, so compare with the files on disk.
    for line in git('-c', 'core.quotePath=false', 'diff', '--no-color', '--no-ext-diff', '-U0', base).splitlines():
        if line.startswith('+++ '):
            name = line[6:].rstrip('\t') if line.startswith('+++ b/') else None
        elif line.startswith('@@'):
            number = int(re.match(r'@@ -\S+ \+(\d+)', line)[1])
        elif name and line.startswith('+'):
            files.setdefault(name, []).append((number, line[1:]))
            number += 1
    changed = git('diff', '--name-only', '-z', '--diff-filter=AM', base).split('\0')
    changed += git('ls-files', '-z', '--others', '--exclude-standard').split('\0')
    return files, sorted({f for f in changed if Path(f).suffix.lower() in MEDIA})


def text_of(path):
    """The lines of a file, or none for a binary one."""
    try:
        data = path.read_bytes()
    except (FileNotFoundError, IsADirectoryError):
        return []
    return [] if b'\0' in data[:8192] else list(enumerate(data.decode('utf-8', 'replace').splitlines(), 1))


def check_change(base, words):
    start = git('merge-base', base, 'HEAD').strip()
    new, media = added(start)
    listed = [f for f in git('ls-files', '-z', '--cached', '--others', '--exclude-standard').split('\0') if f]
    fresh = set(filter(None, git('ls-files', '-z', '--others', '--exclude-standard').split('\0')))
    for name in listed:
        lines = text_of(ROOT / name)
        yield from check_words(name, [(0, name), *lines], words)
        yield from check_signs(name, lines if name in fresh else new.get(name, []))
    for commit in git('rev-list', f'{start}..HEAD').split():
        about = git('show', '-s', '--format=%an <%ae>%n%cn <%ce>%n%B', commit).splitlines()
        lines = list(enumerate(about, 1))
        # Everything pushed is public, also what a later commit takes out again.
        for line in git('show', '--no-color', '--no-ext-diff', '--format=', '-U0', commit).splitlines():
            if line.startswith('+') and not line.startswith('+++ '):
                lines.append(('earlier', line[1:]))
        yield from check_words(f'commit {commit[:7]}', lines, words)
        yield from check_signs(f'commit {commit[:7]}', lines)
    for name in media:
        yield f'{name}: a picture, recording, database or key. Look at it yourself'


def init(path):
    if not outside_git(path):
        print('Choose a folder that is not inside a git checkout.')
        return 2
    if path.exists():
        print(f'The word list is already there: {path}')
        return 0
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as f:
        f.write(START)
    print(f'Fill in your words: {path}')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--init', action='store_true', help='make the empty word list')
    parser.add_argument('--words', type=Path, default=WORDS, help=f'the word list (default: {WORDS})')
    parser.add_argument('--base', default='origin/main', help='compare with this commit (default: origin/main)')
    parser.add_argument('--text', help='check this text file instead of the checkout; - reads standard input')
    args = parser.parse_args(argv)
    if args.init:
        return init(args.words)
    words, incomplete = [], ''
    try:
        if not outside_git(args.words):
            raise ValueError('the word list is inside a git checkout. Move it out before anything is pushed')
        words = read_words(args.words)
        if not words:
            incomplete = 'the word list is empty'
    except FileNotFoundError:
        incomplete = 'there is no word list. Make one with --init'
    except (OSError, ValueError) as err:
        incomplete = str(err)
    try:
        if args.text:
            text = sys.stdin.read() if args.text == '-' else Path(args.text).read_text(encoding='utf-8')
            lines = list(enumerate(text.splitlines(), 1))
            found = [*check_words('text', lines, words), *check_signs('text', lines)]
        else:
            found = list(check_change(args.base, words))
    except (OSError, RuntimeError, UnicodeDecodeError) as err:
        print(f'Incomplete: {err}')
        return 2
    found = list(dict.fromkeys(found))
    for line in found:
        print(line)
    print(f'{len(found)} to look at, {len(words)} private words checked.')
    if incomplete:
        print(f'Incomplete: {incomplete}.')
    return 1 if found else 2 if incomplete else 0


if __name__ == '__main__':
    sys.exit(main())
