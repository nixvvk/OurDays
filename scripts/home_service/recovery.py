"""Private rollback image. Warm media while online, trust only the stopped tree."""
from pathlib import Path
import hashlib
import os
import shutil
import stat
import time


def say(text):
    # A closed progress pipe must not interrupt activation or recovery.
    try:
        print(text, flush=True)
    except (OSError, UnicodeError, ValueError):
        pass


class Progress:
    def __init__(self, label, total=0):
        self.label = label
        self.total = total
        self.started = self.last = time.monotonic()
        self.done = self.files = 0
        say(label)

    def advance(self, size, *, final=False):
        self.done += size
        self.files += int(not final)
        now = time.monotonic()
        if final or now - self.last >= 3:
            suffix = f"/~{self.total}" if self.total else ""
            say(f"{self.label} · {self.files} files / файлів · {self.done}{suffix} B · {int(now-self.started)} s")
            self.last = now


def inspect(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
            or stat.S_ISDIR(info.st_mode) and os.path.ismount(path)):
        raise RuntimeError("Use a local album folder without links or nested mounts")
    return info


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def plan(folder):
    """Count all files. Only immutable image locations are eligible for staging."""
    def fail(error):
        raise error
    inspect(folder)
    progress = Progress("Checking disk space / Перевірка місця на диску")
    media = []
    for parent, directories, files in os.walk(folder, onerror=fail):
        for name in directories:
            inspect(Path(parent) / name)
        directory = Path(parent).relative_to(folder)
        eligible = directory.parts[:2] in (("uploads", "images"), ("uploads", "originals"), ("web", "media"))
        for name in files:
            try:
                info = inspect(Path(parent) / name)
            except FileNotFoundError:
                # A temporary upload or WAL file may disappear while online.
                continue
            progress.advance(info.st_size)
            if eligible:
                media.append((directory / name, info.st_size))
    progress.advance(0, final=True)
    free = shutil.disk_usage(folder.parent).free
    if free < progress.done:
        raise RuntimeError(f"Recovery needs {progress.done} bytes, only {free} bytes free. "
                           f"Для відновлення потрібно {progress.done} байтів, вільно {free} байтів.")
    return progress.done, media


def warm(folder, cache, media):
    if not media:
        return
    progress = Progress("Online · Copying media / Альбом працює · Копіювання фото",
                        sum(size for _, size in media))
    for relative, _ in media:
        src, dst = folder / relative, cache / relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            inspect(src)
            shutil.copy2(src, dst, follow_symlinks=False)
        except FileNotFoundError:
            dst.unlink(missing_ok=True)
            continue
        info = inspect(dst)
        progress.advance(info.st_size)
    progress.advance(0, final=True)


def stopped_copy(folder, target, total=0, cache=None):
    """Rewalk the authoritative tree. Never reuse a database, link or unverified byte."""
    progress = Progress("Paused · Verifying rollback copy / Пауза · Перевірка копії", total)

    def verify(path, names):
        for name in names:
            inspect(Path(path) / name)
        return []

    def copy(src, dst):
        source = Path(src)
        staged = cache / source.relative_to(folder) if cache else None
        # Compare actual bytes after draining writes, even for equal size and mtime.
        if staged and staged.exists():
            inspect(staged)
            if digest(source) == digest(staged):
                os.replace(staged, dst)
                shutil.copystat(src, dst)
                progress.advance(source.stat().st_size)
                return dst
            staged.unlink()
        shutil.copy2(src, dst)
        if digest(source) != digest(Path(dst)):
            raise RuntimeError("Rollback copy failed verification")
        progress.advance(source.stat().st_size)
        return dst

    inspect(folder)
    shutil.copytree(folder, target, ignore=verify, copy_function=copy)
    progress.advance(0, final=True)
