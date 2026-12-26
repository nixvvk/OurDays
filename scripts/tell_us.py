"""Where a person can write to the people who make Our Days, and the lines they can copy when a command failed.

Nothing here opens a connection. The lines hold versions, the system and where in our own code it stopped. The text of an
error can hold a folder or a name, so it is never one of them. See docs/guides/talk-to-us.md."""
import errno
from pathlib import Path
import platform
import re
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
TALK = 'https://github.com/nixvvk/OurDays/discussions'
ACTIONS = frozenset({'install', 'update', 'readers-only', 'status', 'recover', 'stop', 'start', 'remove', 'erase'})
AFTER_DEMO = f'What stopped you? Tell us: {TALK}'


def version():
    try:
        text = (ROOT / 'album/hosting/shared_edits.py').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return 'unknown'
    found = re.search(r"^ALBUM_VERSION='([0-9A-Za-z.-]{1,40})'$", text, re.M)
    return found[1] if found else 'unknown'


def place(error):
    """The last function of this repository that the error went through: `preflight.space`, never a path."""
    for frame in reversed(traceback.extract_tb(error.__traceback__)):
        try:
            inside = Path(frame.filename).resolve().relative_to(ROOT)
        except (OSError, ValueError):
            continue
        if inside.parts[0] in ('scripts', 'album') and inside.suffix == '.py' and not any(p.startswith('.') for p in inside.parts):
            return f'{inside.stem}.{frame.name}'
    return 'unknown'


def code(error):
    name = type(error).__name__ if type(error).__module__ in ('builtins', 'subprocess', 'http.client', 'urllib.error', 'socket') else 'other'
    number = getattr(error, 'returncode', None)
    if isinstance(number, int):
        return f'{name} {number}'
    return f'{name} {errno.errorcode[error.errno]}' if getattr(error, 'errno', None) in errno.errorcode else name


def report(error, words, docker=False):
    action = words[0] if words and words[0] in ACTIONS else 'command'
    system = {'linux': 'Linux', 'darwin': 'macOS', 'win32': 'Windows'}.get(sys.platform, 'other')
    machine = {'x86_64': 'Intel or AMD', 'amd64': 'Intel or AMD', 'arm64': 'ARM', 'aarch64': 'ARM'}.get(platform.machine().lower(), 'other processor')
    return [f'Our Days {version()}', f'System: {system}, {machine}' + (', Docker' if docker else ''), 'Python: ' + '.'.join(map(str, sys.version_info[:3])),
            f'Error: {action}, {place(error)}, {code(error)}']


def after_failure(error, words, docker=False):
    return '\n'.join(['', 'To ask about it, copy only these lines. They hold no names, folders or addresses.',
                      'Щоб запитати про це, скопіюйте лише ці рядки. У них немає імен, папок чи адрес.',
                      *('  ' + line for line in report(error, words, docker)), TALK])
