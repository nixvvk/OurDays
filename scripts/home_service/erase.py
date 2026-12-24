"""Remove only the contents of an explicitly retired standalone album."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import tempfile

from .host import read

DATA = {"album.sqlite3", "web", "uploads", "pages-build", "family.json"}
COPIES = {"site", "uploads", "database", "private", "ALBUM-BACKUP.json", "README.txt"}
UNSAFE = "Unexpected file or location. Check the folders. / Перевірте склад і розташування папок."


def require(condition):
    if not condition:
        raise RuntimeError(UNSAFE)


def checked(path):
    info = path.lstat()
    require(not getattr(info, "st_file_attributes", 0) & 1024 and
            (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            and not os.path.ismount(path))
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns


def tree(path):
    info = checked(path)
    if stat.S_ISDIR(info[2]):
        for child in sorted(path.iterdir()):
            yield from tree(child)
    yield path, info


def separate(folder, other):
    return folder != other and folder not in other.parents and other not in folder.parents


def settings(folder):
    # The supervisor is gone. Never modify the live folder or create SQLite sidecars in it;
    # replay any uncheckpointed -wal or -journal on an isolated temporary copy instead.
    db_path = folder / "album.sqlite3"
    require(stat.S_ISREG(checked(db_path)[2]))
    try:
        with tempfile.TemporaryDirectory(prefix="ourdays-erase-") as tmp:
            copy_db = Path(tmp) / "album.sqlite3"
            shutil.copyfile(db_path, copy_db)
            for suffix in ("-wal", "-journal"):
                sidecar = folder / ("album.sqlite3" + suffix)
                if sidecar.exists():
                    require(stat.S_ISREG(checked(sidecar)[2]))
                    shutil.copyfile(sidecar, Path(tmp) / sidecar.name)
            with closing(sqlite3.connect(copy_db)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)])
                db.execute("SELECT id FROM upload_files LIMIT 1")
                require(db.execute("SELECT 1 FROM admins LIMIT 1").fetchone())
                return {k: json.loads(v) for k, v in db.execute(
                    "SELECT key,value FROM settings WHERE key IN ('backup.folder','backup.last')")}
    except sqlite3.Error as exc:
        raise RuntimeError(UNSAFE) from exc


def screening_cache(path, table='photo_score', columns=None):
    # The disposable score file is optional. Never accept another database or directory by name.
    require(stat.S_ISREG(checked(path)[2]))
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            require(db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'").fetchall()
                    == [("table", table)])
            require([row[1] for row in db.execute(f"PRAGMA table_info({table})")] ==
                    (columns or ["photo", "module", "model", "stamp", "scores"]))
    except sqlite3.Error as exc:
        raise RuntimeError(UNSAFE) from exc


def face_plan(path, token):
    require(stat.S_ISREG(checked(path)[2]))
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            require(set(db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'")) ==
                    {("table", n) for n in ("meta","image","face","edge","hint","proposal","summary","snapshot")}
                    | {("index","by_picture")})
            require(db.execute("SELECT * FROM meta").fetchall() == [("review-interface-2",token)])
    except sqlite3.Error as exc:
        raise RuntimeError(UNSAFE) from exc


def inventory(service, backup):
    root, folder = service.root, service.folder
    if read(service.job).get("mode") != "exit":
        raise RuntimeError("Run remove first. / Спершу виконайте remove.")
    require(read(root / "config.json") == service.config and folder.is_absolute()
            and not any(ord(c) < 32 or ord(c) == 127 for c in str(folder))
            and folder.resolve(strict=True) == folder and separate(folder, root.resolve())
            and not (root / "initial.json").exists())
    checked(folder)
    keep = []
    items = {}
    for path in sorted(folder.iterdir()):
        if path.name in {"https", "privacy", "recognition-history"} or re.fullmatch("https-previous-[0-9a-f]{12}", path.name):
            require(stat.S_ISDIR(checked(path)[2]))
            keep.append(path)
        else:
            cache = folder / "album.sqlite3.screening.sqlite3"
            if path == cache:
                screening_cache(path)
            elif path.name in {cache.name + ext for ext in ("-wal", "-shm", "-journal")}:
                require(cache in items and stat.S_ISREG(checked(path)[2]))
            elif path.name in {"album.sqlite3-wal", "album.sqlite3-shm", "album.sqlite3-journal"}:
                require((folder / "album.sqlite3") in items and stat.S_ISREG(checked(path)[2]))
            elif sibling := re.fullmatch(
                    r"(album[.]sqlite3[.](?:readings-v2(?:[.]links)?|people-v2-[0-9a-f]{32})[.]sqlite3)"
                    r"-(?:journal|shm|wal)", path.name):
                require(folder / sibling[1] in items and stat.S_ISREG(checked(path)[2]))
            elif path.name == "album.sqlite3.readings-v2.sqlite3":
                screening_cache(path,"readings",["photo","stamp","model","faces","width","height"])
            elif path.name == "album.sqlite3.readings-v2.links.sqlite3":
                screening_cache(path,"ranking",["member","query","revision","score","examples"])
            elif path.name == "album.sqlite3.apps-port.pem":
                require(stat.S_ISREG(checked(path)[2]))
            elif path.name == "album.sqlite3.sign-ins.sqlite3":
                screening_cache(path,"sign_in",["digest","account","proof","started","ends"])
            elif match := re.fullmatch(r"album[.]sqlite3[.]people-v2-([0-9a-f]{32})[.]sqlite3", path.name):
                face_plan(path, match[1])
            else:
                require(path.name in DATA)
            items[path] = tuple(tree(path))
    require({p.name for p in items} >= DATA - {"pages-build"})
    try:
        family = read(folder / "family.json")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(UNSAFE) from exc
    require(all((folder / p).is_dir() for p in ("web", "uploads")) and
            (folder / "web/index.html").is_file() and (folder / "uploads/originals").is_dir()
            and isinstance(family, dict) and isinstance(family.get("site"), dict)
            and isinstance(family.get("members"), list))
    config = settings(folder)
    if backup is not None:
        # Never choose a second disk for the caller. Bind it to the last completed
        # run with the evidence kept in this database, not just a folder name.
        require(backup.is_absolute() and backup.resolve(strict=True) == backup
                and str(backup) == config.get("backup.folder"))
        target = backup / "album-backup"
        require(separate(target, folder) and separate(target, root.resolve()))
        items[target] = tuple(tree(target))
        require({p.name for p in target.iterdir()} <= COPIES)
        proof = hashlib.sha256((target / "ALBUM-BACKUP.json").read_bytes()).hexdigest()
        last = config.get("backup.last") or {}
        require(last.get("ok") and last.get("drillProof") == proof)
    return items, keep


def console_output():
    # Windows pipes can use a legacy code page even with a Unicode terminal.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")


def display_path(path):
    # Don't turn distinct folder names into the same row of question marks.
    text = str(path)
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        return ascii(text)
    return text


def erase(service, backup=None):
    console_output()
    items, keep = inventory(service, backup)
    print("Permanently remove / Видалити назавжди")
    print("Site, database, uploads, originals and settings / Сайт, база даних, знімки, оригінали й налаштування")
    for path, entries in items.items():
        print(f"  {display_path(path)}  ({sum(stat.S_ISREG(i[2]) for _, i in entries)} files / файлів)")
    print("Keep computer settings, releases, address and certificates / Зберегти системні налаштування, версії, адресу й сертифікати")
    for path in keep:
        print(" ", display_path(path))
    if backup is None:
        print("Keep all backups / Зберегти всі резервні копії")
    else:
        print("Remove the listed backup only / Видалити лише вказану резервну копію")
    print("Other copies stay, including the original settings file. / Інші копії та вихідний файл налаштувань залишаться.")
    try:
        if input("Type ERASE to confirm / Введіть ERASE для підтвердження > ") != "ERASE":
            return False
    except EOFError:
        return False
    require(inventory(service, backup) == (items, keep))
    # Recheck parent identities too, including a directory replaced with a link.
    parents = {p: info[:3] for entries in items.values() for p, info in entries if stat.S_ISDIR(info[2])}
    parents[service.folder] = checked(service.folder)[:3]
    # No recursive deletion of new children. Keep database sidecars and the database until last.
    for path in sorted(items, key=lambda p: (p.name == "album.sqlite3", p.name.startswith("album.sqlite3-"))):
        for child, before in items[path]:
            for parent in reversed(child.parents):
                if parent in parents:
                    require(checked(parent)[:3] == parents[parent])
            current = checked(child)
            if stat.S_ISDIR(before[2]):
                require(current[:3] == before[:3])
                child.rmdir()
            else:
                require(current == before)
                child.unlink()
    require(sorted(service.folder.iterdir()) == keep)
    if backup is not None:
        require(backup / "album-backup" not in set(backup.iterdir()))
    print("Verified removal / Видалення перевірено")
    return True
