"""Stable, unprivileged supervisor. Only the child opens the album."""
import json
import os
from pathlib import Path
import re
import subprocess
import time


def read(path):
    # A Windows reader can briefly lose access during an atomic replacement.
    # Reopen the file each time. Never reuse an earlier control message.
    for attempt in range(25):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            if os.name != "nt" or attempt == 24:
                raise
            time.sleep(.04)


def write(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    # On Windows another process briefly reading the old file can deny a rename.
    for attempt in range(25):
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            if os.name != "nt" or attempt == 24:
                raise
            time.sleep(.04)


def run_child(root, command):
    """Keep only recognized error categories. A traceback may contain a private path."""
    from collections import deque
    import tempfile
    errors = deque(maxlen=12)
    path = root / "last-error.txt"
    path.unlink(missing_ok=True)
    try:
        with subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as child:
            while line := child.stderr.readline(2048):
                kind = line.partition(b":")[0].strip().split(b".")[-1]
                if kind in (b"RuntimeError", b"ImportError", b"ModuleNotFoundError", b"PermissionError",
                            b"FileNotFoundError", b"OperationalError", b"ValueError", b"OSError",
                            b"DatabaseError", b"SSLError", b"TimeoutError", b"MemoryError"):
                    errors.append(kind.decode("ascii"))
            code = child.wait()
    except OSError as exc:
        errors.append(type(exc).__name__)
        code = 1
    if code:
        errors.append(f"Album process exited with code {code} / Код завершення процесу альбому {code}")
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as out:
            out.write("\n".join(errors) + "\n")
        os.replace(out.name, path)
    return code


def supervise(root):
    # A pause acknowledgement means the previous process has actually
    # exited, including its SQLite connections and background threads.
    while True:
        job = read(root / "job.json")
        if job["mode"] == "pause":
            write(root / "stopped.json", job["nonce"])
            while read(root / "job.json") == job:
                time.sleep(.25)
            continue
        if job["mode"] == "exit":
            return
        name = job["release"]
        if not re.fullmatch(r"[a-z0-9_-]+", name):
            raise ValueError("Invalid release")
        release = root / "releases" / name
        command = [read(release / "python.json"), "-I", "-B",
                   str(release / "scripts/home_service/runner.py")]
        code = run_child(root, command)
        if read(root / "job.json") == job:
            write(root / "failure.json", {"nonce": job["nonce"], "exit": code})
            for _ in range(40):
                if read(root / "job.json") != job:
                    break
                time.sleep(.25)


if __name__ == "__main__":
    os.umask(0o077)
    supervise(Path(__file__).resolve().parent)
