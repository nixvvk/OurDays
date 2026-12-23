"""A command that was cut off, by a power cut or a closed window: how the next one notices, and the way back.

The operating system holds a file lock for the running command and frees it when that program ends in any way. The note
says what the command was about to do. The folder `maintenance.lock` is the lock of releases before Preview 5."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3

from . import recovery, terminal
from .host import read, write

NOTE, HELD, OLD_LOCK = "unfinished.json", "command.lock", "maintenance.lock"
COMMAND = ("py" if os.name == "nt" else "python3") + " scripts/album-service.py recover"


class CutOff(RuntimeError):
    pass


def _hold(root):
    """The lock as an open file, or None while another program has it."""
    held = os.open(root / HELD, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(held, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        os.close(held)
        return None
    except OSError as error:
        os.close(held)
        if os.name == "nt":
            return None
        raise RuntimeError(f"This disk cannot lock files ({error.strerror}). Keep the service folder on a local disk") from None
    return held


def note(root, step, **facts):
    """Say what comes next, before it is done. No step: nothing is left to repair. Survives a power cut."""
    path = root / NOTE
    known = read(path) if path.is_file() else {}
    write(path, dict(known, step=step, **facts))
    if os.name != "nt":         # the new name of the file is in the folder, which has to reach the disk too
        folder = os.open(root, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def _told(root):
    try:
        found = read(root / NOTE)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return None


def refuse(root):
    """Stop when an earlier command was cut off in the middle of something."""
    found = _told(root) if (root / OLD_LOCK).exists() else {}
    if found is None:
        raise RuntimeError(
            f"{root / OLD_LOCK} is left from an older version of this command. If it is not running any more, it was cut "
            "off, and nobody can tell from here which copy of the album is whole. Do not move or delete anything. See "
            "docs/Home-service.md, When something goes wrong. / Цей замок лишила старіша версія команди. Якщо вона вже не "
            "працює, її було перервано. Нічого не переміщуйте й не видаляйте")
    if found.get("step"):
        raise CutOff(f"The command `{found.get('action')}` did not finish, perhaps because of a power cut. Do not move or delete "
                     f"anything. This brings the album back:\n  {COMMAND}\n"
                     "Команда не завершилася, можливо, через вимкнення світла. Нічого не переміщуйте й не видаляйте. "
                     f"Альбом поверне команда:\n  {COMMAND}")


@contextmanager
def exclusive(root, action="", *, recovering=False):
    """Only one command at a time. Yields whether there is something to recover."""
    held = _hold(root)
    if held is None:
        raise RuntimeError(f"Another command is still at work here. What it says is in {root / terminal.LOG} "
                           "/ Тут ще працює інша команда")
    lock = root / OLD_LOCK
    try:
        try:
            refuse(root)
            cut = False
        except CutOff:
            if not recovering:
                raise
            cut = True
        if not cut:
            write(root / NOTE, {"action": action, "step": None})
            lock.mkdir(exist_ok=True)       # left by a command that had not begun anything
        terminal.keep_log(root)
        try:
            yield cut
        finally:
            # A step that is still noted waits for `recover`, also when this command could not finish the way back.
            if not (_told(root) or {}).get("step"):
                lock.rmdir()
                (root / NOTE).unlink(missing_ok=True)
    finally:
        os.close(held)


def swap(folder, scratch, copy):
    """The copy takes the place of the album, which moves aside. Can be repeated after a stop at any point."""
    before, aside = scratch / "before", scratch / "failed"
    there = folder.exists(), before.exists(), aside.exists()
    if there not in ((True, True, False), (False, True, True), (True, False, True)):
        raise RuntimeError(f"The folders in {scratch} are not as the update left them. Nothing was changed. Keep them all "
                           "and use your backup / Теки не такі, якими їх лишило оновлення. Нічого не змінено")
    if copy and before.exists():
        from .manager import check_db
        recovery.say("Checking the copy from before the update / Перевірка копії, зробленої до оновлення")
        try:
            whole = recovery.measure(before) == copy
            check_db(before)
        except (OSError, RuntimeError, sqlite3.Error):
            whole = False
        if not whole:
            raise RuntimeError(f"The copy in {before} is not whole. Nothing was changed. Keep all folders and use your backup "
                               "/ Копія неповна. Нічого не змінено. Збережіть усі теки й скористайтеся резервною копією")
    if there == (True, True, False):
        folder.rename(aside)
    if before.exists():
        before.rename(folder)


def half_installed(root, register):
    """After an installation that was cut off before the album ran: say how to begin again. There may be no album, no
    settings and no job yet. The note stays, so every command leads here until the folder has another name."""
    told = _told(root)
    if told["step"] != "installing":
        return
    job = root / "job.json"
    if job.is_file():
        if read(job)["mode"] == "active":
            return
        write(job, {"mode": "exit"})
        register(root, **read(root / "registration.json"), remove=True, missing_ok=True)
    folder = Path(told["folder"])
    # A restore that was cut off leaves only its own folder there, which does not stop the next one.
    used = folder.is_dir() and any(entry.name != ".restoring" for entry in folder.iterdir())
    names = f"{root}\n  {folder}" if used else str(root)
    raise RuntimeError("The installation was cut off before the album ran. No service is registered now. Give another name to:\n"
                       f"  {names}\nThen repeat the install command. / Встановлення перервано, службу не зареєстровано. "
                       f"Перейменуйте:\n  {names}\nПотім повторіть команду встановлення.")


def recover(manager, register):
    """Bring the album back after a cut-off command. Deletes nothing. Can be cut off and started again itself."""
    root = manager.root
    told = _told(root)
    step, prior, scratch = told["step"], told.get("prior"), told.get("scratch") and manager.folder.parent / told["scratch"]
    job = read(manager.job)
    if step == "removing":
        register(root, **read(root / "registration.json"), remove=True, missing_ok=True)
        manager.request("exit")
        note(root, None)
        recovery.say("The registration is removed now. / Реєстрацію тепер скасовано.")
        return False
    changed = 0
    if job["mode"] != "active":
        recovery.say("Waiting for the service to confirm that nothing runs / Очікування підтвердження від служби")
        manager.pause()
        if step in ("testing", "swapping"):
            swap(manager.folder, scratch, told.get("copy"))
            if manager.config != told["config"]:
                write(root / "config.json", told["config"])
                manager.config = told["config"]
            note(root, "swapping")
            changed = recovery.changed_links(manager.folder, linked(scratch))
        manager.activate(prior)
    (root / "resume.json").unlink(missing_ok=True)
    runs = manager.active()
    updated = runs == told.get("candidate")
    text = (f"The installation had finished. The album runs ({runs[:12]}). / Встановлення вже завершилося. Альбом працює."
            if step == "installing" else
            f"The update had finished. The new version runs ({runs[:12]}). / Оновлення вже завершилося. Працює нова версія."
            if updated else
            f"The version from before runs ({runs[:12]}), with everything that was in the album. "
            "/ Працює попередня версія з усім, що було в альбомі.")
    recovery.say(text)
    if changed:
        recovery.say(f"The update changed {changed} originals or videos. Restore them from your backup. "
                     f"/ Оновлення змінило оригінали або відео: {changed}. Відновіть їх із резервної копії.")
    if scratch and scratch.exists():
        recovery.say(f"Left over and not needed by the album: {scratch}\nIt holds private photos. Look at the album first, then "
                     "delete this folder. / Зайва тека з приватними фото. Спершу перегляньте альбом, потім видаліть її.")
    if told.get("action") == "update":
        terminal.keep(root, "finished" if updated else "failed", "" if updated else "It was cut off, and `recover` brought back the version from before.")
    note(root, None)
    return True


def keep_linked(scratch, links):
    write(scratch / "linked.json", [[path.as_posix(), *stamp] for path, stamp in (links or {}).items()])


def linked(scratch):
    try:
        return {Path(path): tuple(stamp) for path, *stamp in json.loads((scratch / "linked.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {}
