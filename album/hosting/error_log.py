"""One line in the server log for an error nobody expected: its type and the place in our code, nothing else.

The message of an exception can hold a path, a name or an address, so it is never written. Standard library only."""
import sys
import threading
import time
import traceback
from pathlib import Path

ALBUM = Path(__file__).resolve().parents[1]
REPEAT = 600  # seconds before the same error at the same place is written again

_lock = threading.Lock()
_seen = {}  # (type, place) -> [when it was last written, how many were left out since]


def place(exc):
    """The deepest line of the album's own code in the traceback, as file:line."""
    found = 'unknown place'
    for frame, line in traceback.walk_tb(exc.__traceback__):
        # A start from another folder can name a file as album/../scripts/x.py, which is not the album.
        path = Path(frame.f_code.co_filename).resolve()
        if path.is_relative_to(ALBUM) and not {'site-packages', '.venv'} & set(path.parts):
            found = f'{path.name}:{line}'
    return found


def report(exc):
    """Write the error to the server log. A lost connection is not an error of the album. Never raises."""
    if isinstance(exc, ConnectionError) or sys.stderr is None:
        return
    try:
        key = type(exc).__name__, place(exc)
        now = time.monotonic()
        with _lock:
            last = _seen.get(key)
            if last and now - last[0] < REPEAT:
                last[1] += 1
                return
            _seen[key] = [now, 0]
        more = f' ({last[1]} more since the last line)' if last and last[1] else ''
        print(f'Unexpected error: {key[0]} at {key[1]}{more}', file=sys.stderr, flush=True)
    except Exception:
        pass  # A closed or full log must not stop the work that reports to it.
