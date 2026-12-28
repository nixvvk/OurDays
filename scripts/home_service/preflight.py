"""What an installation needs, asked before anything is downloaded, registered or written."""
import getpass
import importlib.util
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import warnings

ALBUM = Path(__file__).resolve().parents[2] / "album"
# MiB on the disk of the service folder: images only, or the readers too (about 1.9 GB installed, plus the downloads).
IMAGES, READERS, EMPTY_ALBUM, READER_CACHE = 512, 4096, 128, 2048


def album_modules():
    if str(ALBUM) not in sys.path:
        sys.path.insert(0, str(ALBUM))


def capacity(*reservations):
    """Each reservation is a folder and MiB. Folders on one disk are counted together."""
    totals = {}
    for folder, mib in reservations:
        parent = next((p for p in (folder, *folder.parents) if p.exists()), None)
        if not parent or not parent.is_dir() or not os.access(parent, os.W_OK):
            raise RuntimeError(f"Choose a writable folder: {folder} / Виберіть теку, доступну для запису")
        disk = parent.stat().st_dev
        totals[disk] = (folder, parent, mib + (totals[disk][2] if disk in totals else 0))
    for folder, parent, mib in totals.values():
        if shutil.disk_usage(parent).free < mib * 1024 ** 2:
            raise RuntimeError(f"Free at least {mib} MiB on the disk of {folder} "
                               f"/ Звільніть щонайменше {mib} МіБ на цьому диску")


def readers_fit(manual):
    """The pinned reader packages exist only for some systems. Manual readers need none of them."""
    if not manual:
        album_modules()
        import setup_readers
        setup_readers.check_platform()


def venv_ready():
    """Creating a release runtime needs both venv and ensurepip (on Debian/Ubuntu, python3.X-venv)."""
    if importlib.util.find_spec("venv") is not None and importlib.util.find_spec("ensurepip") is not None:
        return
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    if sys.platform.startswith("linux") and shutil.which("apt-get"):
        cmd = f"sudo apt install python{minor}-venv"
        raise RuntimeError(
            f"Python virtual environments cannot be created here (ensurepip is missing). Run `{cmd}` and repeat this command. "
            f"/ Тут не можна створити віртуальне середовище Python (бракує ensurepip). Виконайте `{cmd}` і повторіть цю команду."
        )
    raise RuntimeError(
        f"Python {minor} here is missing venv or ensurepip. Install the venv package for Python {minor} and repeat this command. "
        f"/ У цьому Python {minor} бракує venv або ensurepip. Встановіть пакет venv для Python {minor} і повторіть цю команду."
    )


def runtime(root, manual, *others):
    venv_ready()
    readers_fit(manual)
    capacity((root, IMAGES if manual else READERS), *others)


def family_file(path):
    album_modules()
    import album_config
    album_config.load(path, new=True)


def backup_folder(path, *private):
    """The place for automatic backups as [folder, disk, folder number]: the staged release compares it after the
    downloads, so a disk that was unplugged meanwhile is not taken for an empty folder. The album makes its own checks
    (Backup.check) when it takes the folder."""
    path = path.expanduser().absolute()
    if path.is_symlink() or path.is_junction() or not path.is_dir() or len(str(path)) > 500 or not str(path).isprintable():
        raise ValueError(f"--backup-folder {path}: connect the disk and choose a folder that exists, not a link "
                         "/ Підключіть диск і виберіть наявну теку, не посилання")
    path = path.resolve()
    target = path / "album-backup"      # BACKUP_FOLDER of the album
    for own in (*private, ALBUM.parent, Path.home() / ".ourdays-readers"):
        own = own.resolve()
        if path.is_relative_to(own) or own.is_relative_to(target):
            raise ValueError("Choose a --backup-folder outside the album, the service and the checkout "
                             "/ Виберіть теку для копій поза альбомом, службою та кодом")
    if target.is_symlink() or target.is_junction() or (
            target.exists() and (not target.is_dir() or any(target.iterdir()))):
        raise ValueError(f"{target} already holds something, perhaps the backup of another album. Choose another folder "
                         "/ Тут уже щось є, можливо, копія іншого альбому. Виберіть іншу теку")
    try:
        with tempfile.NamedTemporaryFile(dir=path) as probe:
            probe.write(b"ok")
    except OSError:
        raise ValueError(f"--backup-folder {path}: this account cannot write there "
                         "/ Цей обліковий запис не може туди записувати") from None
    info = path.stat()
    if any(next(p for p in (own, *own.parents) if p.exists()).stat().st_dev == info.st_dev for own in private):
        print("The backup folder is on the album's own disk. It does not help if that disk fails. "
              "/ Тека для копій на тому самому диску, що й альбом. Якщо диск зламається, копія не допоможе.", file=sys.stderr)
    return [str(path), info.st_dev, info.st_ino]


def backup_to_restore(path, config):
    """Check the backup of `install --restore` before the downloads. Returns {folder, mib, totals} for the installation."""
    album_modules()
    import restore
    try:
        root, record, size, url = restore.survey(path, config["folder"])
    except restore.Refused as refused:
        english, ukrainian, detail = refused.answer
        raise ValueError(f"{english} / {ukrainian}{detail}") from None
    if url.startswith("https://") and not (config["https"] or config.get("proxy_url")):
        raise ValueError(f"This album was opened with HTTPS at {url}. Repeat the command with --lan --https --address URL, "
                         "or with --proxy-url URL behind your own proxy. URL is the address from now on. "
                         "/ Цей альбом відкривали через HTTPS. Повторіть команду з --lan --https --address URL або з --proxy-url URL")
    counts = record["counts"]
    print(f"Backup of {record['at'][:10]}: {counts['totalPhotos']} photos in {counts['totalEvents']} events. Its settings and "
          "administrators come back with it. / Її налаштування й адміністратори повернуться разом з альбомом.", flush=True)
    return dict(folder=str(root), mib=size // 1024 ** 2 + 1, totals=(counts["totalPhotos"], counts["totalEvents"]))


def typed_password():
    if sys.stdin.isatty():
        with warnings.catch_warnings():
            # Never fall back to a password that shows on the screen.
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass("New administrator password: "), getpass.getpass("Repeat the password: ")
    print("Reading the password from standard input. Supply it twice, one line at a time.", file=sys.stderr, flush=True)
    return input(), input()


def administrator(name=None, password_stdin=False):
    """The first administrator as (name, password), checked by the album's own rules (Accounts.account_name and
    new_password). The album's code needs Pillow, which this Python may lack, so the staged release makes the hash."""
    piped = sys.stdin is None or not sys.stdin.isatty()
    if sys.stdin is None or (password_stdin and (not name or not piped)):
        raise ValueError("Use --admin NAME and pipe one password line to --password-stdin "
                         "/ Вкажіть --admin NAME і передайте пароль через --password-stdin")
    for attempt in range(1 if piped else 3):
        try:
            chosen = " ".join((name if name is not None else input("Choose an administrator name: ")).split())
            if not re.fullmatch(r"[^\W_][\w .'-]{0,29}", chosen):
                name = None
                raise ValueError("Administrator name: up to 30 characters; letters, digits, space, full stop, hyphen "
                                 "/ Ім’я адміністратора: до 30 знаків; літери, цифри, пробіл, крапка, дефіс")
            if password_stdin:
                first = second = input()
            else:
                first, second = typed_password()
            if first != second:
                raise ValueError("The passwords differ / Паролі не збігаються")
            if not 10 <= len(first) <= 1000:
                raise ValueError("The password must be at least 10 characters / Пароль має бути не коротший за 10 знаків")
            return chosen, first
        except getpass.GetPassWarning:
            raise ValueError("Cannot hide the password here. Use a terminal or --password-stdin "
                             "/ Тут не можна приховати пароль. Скористайтеся терміналом або --password-stdin") from None
        except (EOFError, UnicodeError):
            raise ValueError("No administrator name or password was given "
                             "/ Не вказано ім’я або пароль адміністратора") from None
        except ValueError as error:
            if piped or attempt == 2:
                raise
            print(error, file=sys.stderr)
