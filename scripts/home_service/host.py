"""Stable, unprivileged supervisor. Only the child opens the album."""
import json
import os
from pathlib import Path
import re
import subprocess
import time


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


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
        code = subprocess.call(command, cwd=root, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if read(root / "job.json") == job:
            write(root / "failure.json", {"nonce": job["nonce"], "exit": code})
            for _ in range(40):
                if read(root / "job.json") != job:
                    break
                time.sleep(.25)


if __name__ == "__main__":
    os.umask(0o077)
    supervise(Path(__file__).resolve().parent)
