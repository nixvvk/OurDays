"""Only for a fresh GitHub-hosted Mac or Linux runner. Registers a real per-user job."""
from pathlib import Path
import os
import secrets
import select
import socket
import subprocess
import sys
import time

from home_service.host import read
from home_service.manager import Manager, SOURCE, probe
from home_service.native import LABEL


def answer_setup(command, *, timeout=90):
    # Wait until the second process is reading stdin. Otherwise the first
    # interpreter can buffer the password while reading the account name.
    with subprocess.Popen(command, env={**os.environ, "LANGUAGE": "en"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as proc:
        try:
            password = secrets.token_hex(24).encode()
            for prompt, answer in ((b"administrator name: ", b"Demo"),
                                   (b"Reading the password from standard input.", password + b"\n" + password)):
                seen = b""
                while prompt not in seen:
                    if not select.select([proc.stdout], [], [], timeout)[0]:
                        raise RuntimeError("Installer prompt timed out")
                    chunk = os.read(proc.stdout.fileno(), 4096)
                    if not chunk:
                        raise RuntimeError("Installer stopped before the next prompt")
                    seen = (seen + chunk)[-2048:]
                proc.stdin.write(answer + b"\n")
                proc.stdin.flush()
            proc.communicate(timeout=270)
            if proc.returncode:
                raise RuntimeError("Installer failed after account creation")
        finally:
            if proc.poll() is None:
                proc.kill()


def rehearse():
    if (os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or sys.platform not in ("darwin", "linux") or os.getuid() == 0):
        raise SystemExit("Reserved for disposable hosted runners")
    home = Path.home()
    root = home / ".ourdays-service"
    folder = home / "OurDaysAlbum"
    mac = sys.platform == "darwin"
    job = home / ("Library/LaunchAgents/" + LABEL + ".plist" if mac else ".config/systemd/user/ourdays.service")
    if any(p.exists() or p.is_symlink() for p in (root, folder, job)):
        raise SystemExit("Runner is not empty")
    cli = [sys.executable, "-B", str(SOURCE / "scripts/album-service.py")]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    install = [*cli, "install", "--manual-readers", "--family", str(SOURCE / "album/fixtures/lantern-bay-family.json"), "--port", port]
    answer_setup(install)
    manager = Manager(root)
    release = manager.active()
    def check():
        subprocess.run(cli + ["status"], check=True, timeout=30)
        assert manager.active() == release and probe(manager.config, release) == (0, 0)
    try:
        check()
        print("Fresh start with the example family passed", flush=True)
        # Recreate the state at a clean shutdown. Ask the OS itself to load the
        # persisted active job again, without using the install or start command.
        manager.pause()
        domain = f"gui/{os.getuid()}"
        def control(stop):
            cmd = (["launchctl", "bootout" if stop else "bootstrap", domain, str(job)] if mac else
                   ["systemctl", "--user", "stop" if stop else "start", job.name])
            subprocess.run(cmd, check=True, timeout=35)
        control(True)
        manager.request("active", release)
        control(False)
        for _ in range(120):
            try:
                probe(manager.config, release)
                break
            except OSError:
                time.sleep(.25)
        check()
        print("Native restart with the saved job passed", flush=True)
        # The candidate cannot open the album. The supervisor must return to the
        # verified earlier copy and retain the administrator and the same album.
        candidate = root / "releases" / "test-failure"
        candidate.mkdir()
        (candidate / "python.json").write_bytes((root / "releases" / release / "python.json").read_bytes())
        try:
            manager.update(candidate.name)
        except RuntimeError as error:
            if "Previous album restored and checked" not in str(error):
                raise
        else:
            raise AssertionError("Invalid candidate accepted")
        check()
        print("Rollback to the earlier version passed", flush=True)
    finally:
        subprocess.run(cli + ["remove"], check=True, timeout=270)
    assert not job.exists() and read(root / "job.json")["mode"] == "exit"
    assert (folder / "album.sqlite3").is_file() and (folder / "family.json").is_file()
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", int(port))) != 0
    print("Native job removed, private album retained")


if __name__ == "__main__":
    rehearse()
