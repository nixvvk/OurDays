"""Private rollback image. Warm media while online, trust only the stopped tree."""
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import platform
import shutil
import stat
import sys
import tempfile
import time

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None

ELIGIBLE_MEDIA = {("uploads", "images"), ("uploads", "originals"), ("uploads", "video"), ("web", "media")}
# The largest files of an album, often hundreds of gigabytes. The album only adds, replaces and deletes them and never
# writes into one. So a disk that cannot clone gives the rollback copy a second name for the same file, not a second copy.
LINKED_MEDIA = {("uploads", "originals"), ("uploads", "video")}
_UNSUPPORTED_CLONE = {
    errno.ENOTSUP,
    getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
    errno.EXDEV,
    errno.ENOSYS,
    errno.ENOTTY,
    errno.EINVAL,
    errno.EACCES,
    errno.EPERM,
}
_NO_CLONE_DEVS = set()
_SETTLE_NS = 2_000_000_000
# In-process staging records keyed by scratch cache path; only valid inside one
# Manager update (warm -> stopped_copy) and bounded if a test skips snapshot.
_WARMED = {}

if sys.platform == "darwin":
    try:
        _libc = ctypes.CDLL(None, use_errno=True)
        _darwin_clonefile = _libc.clonefile
        _darwin_clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
        _darwin_clonefile.restype = ctypes.c_int
    except (AttributeError, OSError):
        _darwin_clonefile = None
else:
    _darwin_clonefile = None

if sys.platform.startswith("linux") and _fcntl is not None:
    _arch = platform.machine().lower()
    _FICLONE = getattr(
        _fcntl,
        "FICLONE",
        0x80049409 if _arch.startswith(("ppc", "powerpc", "mips", "sparc", "alpha")) else 0x40049409,
    )
else:
    _FICLONE = None

if os.name == "nt":
    _WIN_EPOCH_DIFF = 116444736000000000
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

    class _FileBasicInfo(ctypes.Structure):
        _fields_ = [
            ("CreationTime", ctypes.c_longlong),
            ("LastAccessTime", ctypes.c_longlong),
            ("LastWriteTime", ctypes.c_longlong),
            ("ChangeTime", ctypes.c_longlong),
            ("FileAttributes", ctypes.c_ulong),
        ]

    _kernel32 = ctypes.windll.kernel32
    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    _CreateFileW.restype = ctypes.c_void_p
    _GetFileInformationByHandleEx = _kernel32.GetFileInformationByHandleEx
    _GetFileInformationByHandleEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    _GetFileInformationByHandleEx.restype = ctypes.c_int
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = [ctypes.c_void_p]
    _CloseHandle.restype = ctypes.c_int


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


def change_time_ns(path, info):
    if os.name != "nt":
        return info.st_ctime_ns
    # On Windows st_ctime_ns is creation time; query NTFS ChangeTime so in-place writes with utime cannot match.
    handle = _CreateFileW(str(path), 0x80, 7, None, 3, 0x02200000, None)
    if handle is None or handle == _INVALID_HANDLE:
        return None
    try:
        basic = _FileBasicInfo()
        if not _GetFileInformationByHandleEx(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic)):
            return None
        return (basic.ChangeTime - _WIN_EPOCH_DIFF) * 100 if basic.ChangeTime > _WIN_EPOCH_DIFF else None
    finally:
        _CloseHandle(handle)


def file_stamp(info, ctime_ns):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, ctime_ns


def open_regular(path):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise RuntimeError("Use a local album folder without links or nested mounts") from exc
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("Use a local album folder without links or nested mounts")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def digest(path):
    with open_regular(path) as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def clone_file(src, dst):
    """Clone extents via CoW reflink when supported, keeping distinct inodes and st_nlink == 1."""
    if _darwin_clonefile is None and _FICLONE is None:
        return False
    src_info = inspect(src)
    if not stat.S_ISREG(src_info.st_mode):
        raise RuntimeError("Use a local album folder without links or nested mounts")
    dst_dev = dst.parent.lstat().st_dev
    pair = (src_info.st_dev, dst_dev)
    if src_info.st_dev != dst_dev or pair in _NO_CLONE_DEVS:
        return False
    if _darwin_clonefile is not None:
        if _darwin_clonefile(os.fsencode(src), os.fsencode(dst), 1) == 0:
            try:
                inspect(dst)
            except BaseException:
                dst.unlink(missing_ok=True)
                raise
            return True
        err = ctypes.get_errno()
        if err in _UNSUPPORTED_CLONE:
            _NO_CLONE_DEVS.add(pair)
            return False
        raise OSError(err, os.strerror(err), str(src), None, str(dst))
    read_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        src_fd = os.open(src, read_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise RuntimeError("Use a local album folder without links or nested mounts") from exc
        raise
    try:
        if not stat.S_ISREG(os.fstat(src_fd).st_mode):
            raise RuntimeError("Use a local album folder without links or nested mounts")
        write_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        dst_fd = os.open(dst, write_flags, 0o600)
        try:
            _fcntl.ioctl(dst_fd, _FICLONE, src_fd)
        except OSError as exc:
            os.close(dst_fd)
            dst.unlink(missing_ok=True)
            if exc.errno in _UNSUPPORTED_CLONE:
                _NO_CLONE_DEVS.add(pair)
                return False
            raise
        except BaseException:
            os.close(dst_fd)
            dst.unlink(missing_ok=True)
            raise
        os.close(dst_fd)
    finally:
        os.close(src_fd)
    try:
        shutil.copystat(src, dst, follow_symlinks=False)
        inspect(dst)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    return True


def link_file(src, dst):
    """A second name for the same file, or False where the disk has none. It stays when the album deletes or replaces
    the first one. Only a program that writes into the file would change both: see `changed_links`."""
    if not stat.S_ISREG(inspect(src).st_mode):
        raise RuntimeError("Use a local album folder without links or nested mounts")
    try:
        os.link(src, dst)
    except FileNotFoundError:
        raise
    except (OSError, NotImplementedError):
        return False                        # exFAT, some network disks; the caller copies
    return True


def link_stamp(path):
    # Not the change time: a new name changes it.
    info = inspect(path)
    return info.st_ino, info.st_size, info.st_mtime_ns


def changed_links(target, linked):
    """How many files of the rollback copy that share their bytes with the album are not what they were."""
    changed = 0
    for relative, stamp in (linked or {}).items():
        try:
            changed += link_stamp(target / relative) != stamp
        except OSError:
            changed += 1
    return changed


def can_link(folder, media):
    sample = next((relative for relative, _ in media if relative.parts[:2] in LINKED_MEDIA), None)
    if not sample:
        return False
    try:
        with tempfile.TemporaryDirectory(prefix=".ourdays-probe-", dir=folder.parent) as probe:
            return link_file(folder / sample, Path(probe) / "sample")
    except OSError:
        return False


def can_clone(folder, media):
    if not media or (_darwin_clonefile is None and _FICLONE is None):
        return False
    try:
        with tempfile.TemporaryDirectory(prefix=".ourdays-probe-", dir=folder.parent) as probe:
            target = Path(probe) / "sample"
            for relative, _ in sorted(media, key=lambda item: item[1])[:3]:
                try:
                    return clone_file(folder / relative, target)
                except FileNotFoundError:
                    target.unlink(missing_ok=True)
    except OSError:
        return False
    return False


def copy_and_hash(src, dst, keep=os.name == "nt"):
    hasher = hashlib.sha256()
    with open_regular(src) as reader, dst.open("wb") as writer:
        while chunk := reader.read(1048576):
            hasher.update(chunk)
            writer.write(chunk)
        if keep:                    # Windows has no `sync` for everything, so there each file is written out at once
            writer.flush()
            os.fsync(writer.fileno())
    shutil.copystat(src, dst, follow_symlinks=False)
    return hasher.digest()


def copy_verified(src, dst):
    expected = copy_and_hash(src, dst, keep=True)
    if digest(dst) != expected:
        raise RuntimeError("Rollback copy failed verification")


def to_disk(target=None):
    """What was written so far has to survive a power cut. With a target only that folder counts: its large files were
    written before, and `copy_verified` wrote the rest. Writing everything takes minutes on a slow disk, because each
    of many thousand files has moved."""
    if os.name == "nt":
        return
    if target is None:
        os.sync()
        return
    for folder in [*(path for path, _, _ in os.walk(target)), target.parent, target.parent.parent]:
        opened = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(opened)
        finally:
            os.close(opened)


def measure(folder):
    """The number and size of all files, as a list for JSON. Not the index that SQLite makes again when it opens a file."""
    files = size = 0
    for parent, _, names in os.walk(folder):
        for name in names:
            if name.endswith("-shm"):
                continue
            files += 1
            size += (Path(parent) / name).lstat().st_size
    return [files, size]


def fits(needed, free):
    if free < needed:
        raise RuntimeError(f"Recovery needs {needed} bytes, only {free} bytes free. "
                           f"Для відновлення потрібно {needed} байтів, вільно {free} байтів.")


def plan(folder):
    total, media, needed, free = survey(folder)
    fits(needed, free)
    return total, media


def survey(folder):
    """Count all files: (bytes, files to stage, bytes the rollback copy needs, bytes free). Only immutable media
    locations are eligible for staging. Files that will share their bytes with the copy need neither space nor staging."""
    def fail(error):
        raise error
    inspect(folder)
    progress = Progress("Checking disk space / Перевірка місця на диску")
    media = []
    for parent, directories, files in os.walk(folder, onerror=fail):
        # A video that is being made works in such a folder, and it can vanish between two looks.
        directories[:] = [name for name in directories if not name.startswith(".work-")]
        for name in directories:
            inspect(Path(parent) / name)
        directory = Path(parent).relative_to(folder)
        eligible = directory.parts[:2] in ELIGIBLE_MEDIA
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
    media_bytes = sum(size for _, size in media)
    non_media = progress.done - media_bytes
    needed = progress.done
    if can_clone(folder, media):
        needed = min(progress.done, non_media + len(media) * 4096)
    elif can_link(folder, media):
        staged = [(relative, size) for relative, size in media if relative.parts[:2] not in LINKED_MEDIA]
        needed -= media_bytes - sum(size for _, size in staged)
        media = staged
    return progress.done, media, needed, shutil.disk_usage(folder.parent).free


def warm(folder, cache, media):
    key = os.path.abspath(cache)
    _WARMED.pop(key, None)
    if not media:
        return
    if len(_WARMED) >= 8:
        _WARMED.clear()
    records = {}
    pending = []
    progress = Progress("Online · Copying media / Альбом працює · Копіювання фото",
                        sum(size for _, size in media))
    try:
        for relative, _ in media:
            src, dst = folder / relative, cache / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.unlink(missing_ok=True)
            try:
                copy_started = time.time_ns()
                before = inspect(src)
                before_ctime = change_time_ns(src, before)
                if clone_file(src, dst):
                    after = inspect(src)
                    after_ctime = change_time_ns(src, after)
                    info = inspect(dst)
                    dst_ctime = change_time_ns(dst, info)
                    src_stamp = file_stamp(before, before_ctime)
                    dst_stamp = file_stamp(info, dst_ctime)
                    src_settled = bool(
                        before.st_ino and info.st_ino
                        and before_ctime is not None
                        and copy_started - before_ctime >= _SETTLE_NS
                        and src_stamp == file_stamp(after, after_ctime)
                    )
                    records[relative] = (src_stamp, dst_stamp, None, src_settled, False)
                    progress.advance(info.st_size)
                else:
                    src_digest = copy_and_hash(src, dst)
                    after = inspect(src)
                    after_ctime = change_time_ns(src, after)
                    src_stamp = file_stamp(before, before_ctime)
                    src_settled = bool(
                        before.st_ino
                        and before_ctime is not None
                        and copy_started - before_ctime >= _SETTLE_NS
                        and src_stamp == file_stamp(after, after_ctime)
                    )
                    pending.append((relative, dst, src_stamp, src_digest, src_settled))
            except FileNotFoundError:
                dst.unlink(missing_ok=True)
                continue
        for relative, dst, src_stamp, src_digest, src_settled in pending:
            try:
                verify_started = time.time_ns()
                info_before = inspect(dst)
                ctime_before = change_time_ns(dst, info_before)
                if digest(dst) != src_digest:
                    dst.unlink(missing_ok=True)
                    continue
                info_after = inspect(dst)
                ctime_after = change_time_ns(dst, info_after)
            except FileNotFoundError:
                dst.unlink(missing_ok=True)
                continue
            dst_stamp = file_stamp(info_before, ctime_before)
            if dst_stamp != file_stamp(info_after, ctime_after):
                dst.unlink(missing_ok=True)
                continue
            dst_settled = bool(
                info_before.st_ino
                and ctime_before is not None
                and verify_started - ctime_before >= _SETTLE_NS
            )
            records[relative] = (src_stamp, dst_stamp, src_digest, src_settled, dst_settled)
            progress.advance(info_after.st_size)
    except BaseException:
        _WARMED.pop(key, None)
        raise
    _WARMED[key] = records
    progress.advance(0, final=True)


def stopped_copy(folder, target, total=0, cache=None):
    """Rewalk the authoritative tree. Never reuse a database or unverified byte. Returns the stamps of the files that
    share their bytes with the album, for `changed_links`."""
    progress = Progress("Paused · Verifying rollback copy / Пауза · Перевірка копії", total)
    warmed = _WARMED.pop(os.path.abspath(cache), {}) if cache else {}
    linked = {}

    def verify(path, names):
        for name in names:
            inspect(Path(path) / name)
        return []

    def copy(src, dst):
        source = Path(src)
        destination = Path(dst)
        relative = source.relative_to(folder)
        eligible = relative.parts[:2] in ELIGIBLE_MEDIA
        staged = cache / relative if (cache and eligible) else None
        if eligible and clone_file(source, destination):
            if staged:
                staged.unlink(missing_ok=True)
            progress.advance(inspect(destination).st_size)
            return dst
        if relative.parts[:2] in LINKED_MEDIA and link_file(source, destination):
            if staged:
                staged.unlink(missing_ok=True)
            linked[relative] = link_stamp(destination)
            progress.advance(linked[relative][1])
            return dst
        if staged and staged.exists():
            staged_info = inspect(staged)
            entry = warmed.pop(relative, None)
            if entry is not None:
                src_stamp, dst_stamp, src_digest, src_settled, dst_settled = entry
                staged_ctime = change_time_ns(staged, staged_info)
                if src_digest is not None and file_stamp(staged_info, staged_ctime) == dst_stamp:
                    if dst_settled or digest(staged) == src_digest:
                        src_info = inspect(source)
                        src_ctime = change_time_ns(source, src_info)
                        if (src_settled and file_stamp(src_info, src_ctime) == src_stamp) or digest(source) == src_digest:
                            os.replace(staged, dst)
                            shutil.copystat(src, dst, follow_symlinks=False)
                            progress.advance(src_info.st_size)
                            return dst
            elif digest(source) == digest(staged):
                os.replace(staged, dst)
                shutil.copystat(src, dst, follow_symlinks=False)
                progress.advance(source.stat().st_size)
                return dst
            staged.unlink(missing_ok=True)
        copy_verified(source, destination)
        progress.advance(source.stat().st_size)
        return dst

    try:
        inspect(folder)
        shutil.copytree(folder, target, ignore=verify, copy_function=copy)
        progress.advance(0, final=True)
        return linked
    finally:
        warmed.clear()
