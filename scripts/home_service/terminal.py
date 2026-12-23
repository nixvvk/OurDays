"""An installation or update must end well when nobody is left at its terminal, or when it is told to stop."""
from contextlib import contextmanager
import os
import signal
import sys
import threading
import time

from .host import read, write

LOG = "last-command.txt"        # everything the last install, update or remove printed
RESULT = "last-update.json"
_asked = None                   # the signal that told this command to stop
_settling = False
_log = None                     # the folder for LOG, as soon as this command alone works there


def keep_log(root):
    global _log
    _log = root


def settle():
    """From here on the command only brings the album back or tidies up. Another request to stop would break that."""
    global _settling
    _settling = True


def _stop(number, frame):
    global _asked
    if not _settling:
        settle()
        _asked = number
        raise KeyboardInterrupt


def pass_on(child):
    """Ctrl+C reaches the programs of this terminal by itself. A request to this process alone does not."""
    if _asked is not None and _asked != signal.SIGINT and child.poll() is None:
        child.send_signal(signal.SIGINT)


@contextmanager
def signals():
    global _asked, _settling
    _asked, _settling = None, False
    wanted = {"SIGINT": _stop, "SIGTERM": _stop, "SIGHUP": signal.SIG_IGN}      # Windows has no SIGHUP
    before = {getattr(signal, name): signal.signal(getattr(signal, name), action)
              for name, action in wanted.items() if hasattr(signal, name)}
    try:
        yield
    finally:
        for number, action in before.items():
            signal.signal(number, action)


class _Log:
    """What was printed before the service folder belongs to this command waits in memory."""
    def __init__(self):
        self.file, self.waiting, self.lock = None, b"", threading.Lock()

    def add(self, text):
        with self.lock:
            self.waiting += text
            try:
                if self.file is None and _log is not None:
                    self.file = os.open(_log / LOG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                if self.file is not None:
                    os.write(self.file, self.waiting)
                    self.waiting = b""
            except OSError:
                self.waiting = self.waiting[-65536:]        # a full disk; try again with the next lines


def _relay(source, screen, log):
    """Show what arrives, and keep it. The terminal can go away at any time."""
    while text := os.read(source, 65536):
        log.add(text)
        while text and screen is not None:
            try:
                text = text[os.write(screen, text):]
            except OSError:
                screen = None


@contextmanager
def _output():
    """This process and every program it starts write into pipes, never to the terminal itself."""
    keep_log(None)
    if os.name == "nt":         # closing the window ends the command there in any case
        yield
        return
    log, streams = _Log(), []
    for number, stream in ((1, sys.stdout), (2, sys.stderr)):
        stream.flush()
        screen = os.dup(number)
        source, pipe = os.pipe()
        os.dup2(pipe, number)
        os.close(pipe)
        relay = threading.Thread(target=_relay, args=(source, screen, log), daemon=True)
        relay.start()
        streams.append((number, stream, screen, source, relay))
    try:
        yield
    except BaseException as error:
        text = "Stopped. / Зупинено." if isinstance(error, KeyboardInterrupt) else str(error) or type(error).__name__
        raise
    else:
        text = ""
    finally:
        for number, stream, screen, source, relay in streams:
            stream.flush()
            os.dup2(screen, number)
            relay.join(10)
            if not relay.is_alive():
                os.close(screen)
                os.close(source)
        if text:                # the caller shows it on the screen
            log.add(text.encode() + b"\n")
        if log.file is not None:
            os.close(log.file)


@contextmanager
def steady():
    with signals(), _output():
        yield


def keep(root, state, text=""):
    write(root / RESULT, {"at": time.strftime("%Y-%m-%d %H:%M", time.gmtime()), "state": state, "text": text[:500]})


@contextmanager
def remembered(root):
    """Leave the result of an update for `status`."""
    try:
        yield
    except KeyboardInterrupt:
        keep(root, "stopped")
        raise
    except BaseException as error:
        keep(root, "failed", str(error))
        raise
    keep(root, "finished")


def last_update(root):
    """One line about the last update, or None."""
    try:
        last = read(root / RESULT)
        said = {"finished": "finished / завершено", "failed": "failed / не вдалося",
                "stopped": "stopped on request / зупинено на прохання"}[last["state"]]
        return f"Last update / Останнє оновлення: {last['at']} UTC · {said}" + (f"\n  {last['text']}" if last["text"] else "")
    except (OSError, ValueError, KeyError, TypeError):
        return None
