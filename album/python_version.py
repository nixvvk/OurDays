"""Which Python an album needs, and where a person gets it. Every start asks here before it installs anything, and the
guides name the same versions: test_python_version.py compares them. Python 3.9, which a Mac brings along, must be able to
read this file too, so that it can say what is wrong."""
import os
import platform
import shlex
import shutil
import subprocess
import sys

# Every pinned package of workers.lock has a wheel for these. Check again when a pin changes: ONNX Runtime sets the limit.
PYTHONS = (3, 12), (3, 13), (3, 14)
INTEL_MAC = (3, 12), (3, 13)
# The last release of each version that python.org offers with an installer. Later ones of 3.13 are source code only.
INSTALLERS = {(3, 14): "3.14.11", (3, 13): "3.13.17"}


def fitting(system=None, cpu=None):
    """The versions that work on this kind of computer."""
    system, cpu = system or sys.platform, (cpu or platform.machine()).lower()
    return INTEL_MAC if system == "darwin" and cpu == "x86_64" else PYTHONS


def words(versions, last="or"):
    names = ["{}.{}".format(*version) for version in versions]
    return f"{', '.join(names[:-1])} {last} {names[-1]}" if names[1:] else names[0]


def installer(versions, system=None):
    """(version, address of the file) of the newest of these versions, for a Mac or Windows. Linux has its own packages."""
    ending = {"darwin": "macos11.pkg", "win32": "amd64.exe"}.get(system or sys.platform)
    for version in reversed(versions):
        if ending and version in INSTALLERS:
            full = INSTALLERS[version]
            return version, f"https://www.python.org/ftp/python/{full}/python-{full}-{ending}"
    return None


def start(version):
    """How a command begins that uses this version."""
    return ["py", "-{}.{}".format(*version)] if sys.platform == "win32" else ["python{}.{}".format(*version)]


def other_python(versions):
    """The start of a command for the newest of these versions on this computer, or None. Nothing is installed."""
    if sys.platform == "win32":
        try:
            listed = subprocess.run(["py", "--list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        tags = {line.split()[0].replace("-V:", "", 1).lstrip("-") for line in listed.splitlines() if line.strip()}
        return next((start((3, minor)) for _, minor in reversed(versions)
                     if tags & {f"3.{minor}", f"3.{minor}-64", f"3.{minor}[-64]"}), None)
    return next((start(version) for version in reversed(versions) if shutil.which(start(version)[0])), None)


def linux_python_package(versions):
    """Distro install command for a matching Python, only when the system's own packages actually offer it."""
    if not sys.platform.startswith("linux"):
        return None
    english = {**os.environ, "LC_ALL": "C"}     # apt-cache translates the word "Candidate"
    if shutil.which("apt-cache"):
        for _, minor in reversed(versions):
            pkg, venv_pkg = f"python3.{minor}", f"python3.{minor}-venv"
            try:
                out = subprocess.run(["apt-cache", "policy", pkg, venv_pkg], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=8, env=english).stdout
            except (OSError, subprocess.SubprocessError):
                return None
            candidates = [line.split(":", 1)[1].strip() for line in out.splitlines() if line.strip().startswith("Candidate:")]
            if len(candidates) == 2 and all(c and c != "(none)" for c in candidates):
                return f"sudo apt install {pkg} {venv_pkg}"
        return None
    if shutil.which("dnf"):
        for _, minor in reversed(versions):
            pkg = f"python3.{minor}"
            try:
                res = subprocess.run(["dnf", "-q", "-C", "list", "--available", pkg], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=8, env=english)
            except (OSError, subprocess.SubprocessError):
                return None
            if res.returncode == 0 and any(line.startswith(pkg + ".") or line.startswith(pkg + " ") for line in res.stdout.splitlines()):
                return f"sudo dnf install {pkg}"
        return None
    return None


def wrong_python(versions=None, *, manual_hint=False, then=None):
    """What to do when only the Python is wrong: the same command, ready to copy, after the link when there is no other
    Python here yet. `then`: another command than the one that was given, without its Python."""
    versions = versions or fitting()
    found = "{}.{}".format(*sys.version_info)
    english = f"This is Python {found}. Our Days needs {words(versions)}."
    ukrainian = f"Це Python {found}. Для «Наших днів» потрібен {words(versions, 'або')}."
    other, download = other_python(versions), None
    if not other:
        download = installer(versions)
        if download:
            other = start(download[0])
    if other:
        in_environment = sys.prefix != sys.base_prefix
        if then is None:
            # An environment belongs to the wrong Python: it has to be made again first.
            then = ["-m", "venv", "--clear", sys.prefix] if in_environment else getattr(sys, "orig_argv", [None, *sys.argv])[1:]
        command = (subprocess.list2cmdline if sys.platform == "win32" else shlex.join)([*other, *then])
        if download:
            number = "{}.{}".format(*download[0])
            english += f" Install {number} with the file below. It can stay beside {found}. Then run the command below it"
            ukrainian += f" Встановіть {number} з файлу нижче. Він може бути поруч із {found}. Потім виконайте команду під ним"
        else:
            english += " Run the command below"
            ukrainian += " Виконайте команду нижче"
        english += ", which makes the environment again, and repeat the last one." if in_environment else "."
        ukrainian += ", яка заново створить середовище, і повторіть попередню." if in_environment else "."
        ukrainian += "\n\n" + (f"    {download[1]}\n" if download else "") + f"    {command}\n"
    else:
        package = linux_python_package(versions)
        if package:
            english += f" Install it with `{package}` and run this command again with it."
            ukrainian += f" Встановіть його командою `{package}` і повторіть цю команду з ним."
        else:
            english += " Install one of them with your system's package manager and run this command again with it."
            ukrainian += " Встановіть один із них через менеджер пакетів вашої системи і повторіть цю команду з ним."
    if not manual_hint:
        return f"{english}\n{ukrainian}"
    return (f"{english}\n{ukrainian}\nOr add --manual-readers to provide the readers yourself. "
            "/ Або додайте --manual-readers, щоб надати зчитувачі самостійно.")


def for_your_own_album():
    """After the demo comes an album, and that one needs more packages. None when this Python has them all."""
    versions = fitting()
    if tuple(sys.version_info[:2]) in versions:
        return None
    download, found = installer(versions), "{}.{}".format(*sys.version_info)
    return (f"Good to know: the demo runs with Python {found}, but an album of your own needs {words(versions)}. "
            f"/ Демо працює з Python {found}, але для власного альбому потрібен {words(versions, 'або')}."
            + (f"\n    {download[1]}" if download else ""))


def without_readers():
    """An album that starts on a Python the readers have no packages for, and has none yet."""
    versions = fitting()
    download, found = installer(versions), "{}.{}".format(*sys.version_info)
    return (f"The checks for private photos and for faces do not work with Python {found} yet. They need {words(versions)}: see "
            f"step 1 of SETUP.md. / Перевірка приватних фото й облич ще не працює з Python {found}. Потрібен "
            f"{words(versions, 'або')}: див. крок 1 у SETUP.md." + (f"\n    {download[1]}" if download else ""))
