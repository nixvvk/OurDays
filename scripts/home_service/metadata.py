"""A reviewed label and plain-text release notes may change without replacing code."""
import os
import re
import stat
from pathlib import Path

from .host import read, write
from .recovery import digest, say

VERSION = re.compile(rb"(?m)^ALBUM_VERSION='([0-9][0-9A-Za-z.+-]{0,80})'$")
NOTES = "album/dist/known-limits.txt"


def inventory(release):
    # Compare staged bytes, not just commit ancestry or a list of changed paths.
    def fail(error):
        raise error
    files = {}
    version = None
    for part in ("album", "scripts/home_service"):
        start = release / part
        if start.is_symlink() or not start.is_dir():
            return None
        for parent, directories, names in os.walk(start, onerror=fail):
            for name in [*directories, *names]:
                path = Path(parent) / name
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
                    return None
                if stat.S_ISDIR(info.st_mode):
                    continue
                if not stat.S_ISREG(info.st_mode):
                    return None
                key = path.relative_to(release).as_posix()
                if key == "album/hosting/shared_edits.py":
                    body = path.read_bytes()
                    labels = VERSION.findall(body)
                    if len(labels) != 1:
                        return None
                    version = labels[0].decode("ascii")
                    files[key] = VERSION.sub(b"ALBUM_VERSION=''", body)
                elif key not in ("album/CHANGELOG.md", NOTES):
                    files[key] = digest(path)
    if not version or "scripts/home_service/runner.py" not in files:
        return None
    return files, version


def compatible(active, source, manual_readers):
    marker = active / "reader-mode.json"
    if not marker.is_file() or marker.is_symlink() or read(marker) is not manual_readers:
        return None
    prior = inventory(active)
    if not prior:
        return None
    candidate = inventory(source)
    if not candidate or prior[0] != candidate[0]:
        return None
    notes = source / NOTES
    if not notes.is_file() or not 0 < notes.stat().st_size <= 65536:
        return None
    return dict(version=candidate[1], notes=notes.read_bytes().decode("utf-8"), revision=source.name[:12])


def apply(active, info, verify):
    # One atomic file outside the release code and album, also used after a restart.
    path = active / "display.json"
    before = read(path) if path.exists() else None
    try:
        write(path, info)
        verify(info)
    except BaseException:
        if before is None:
            path.unlink(missing_ok=True)
        else:
            write(path, before)
        verify(before)
        raise
    say("Online · Version and notes verified / Альбом працює · Версію та примітки перевірено")
