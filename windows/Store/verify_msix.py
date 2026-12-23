#!/usr/bin/env python3
"""Exercise an installed MSIX Our Days package on Windows against disposable album services.

Run on Windows AFTER installing the test-signed MSIX package:
    python windows/Store/verify_msix.py --exe "%LOCALAPPDATA%\\Microsoft\\WindowsApps\\OurDays.exe" \\
        --package-family-name OurDays.dev.OurDays.dev_<id>

Runs without modifying the app or windows/check_ui.py:
1. Starts the installed packaged app with the existing real WPF window check against a live
   loopback album service (all 5 steps, mid-import close, offline demo in both languages with an
   unfinished import on disk, resume, repeat run) reading a photo folder outside the package.
2. Copies the saved ZIP-style state files into real %LOCALAPPDATA%\\OurDays, then re-runs the
   packaged app with --state-dir=%LOCALAPPDATA%\\OurDays to verify whether the MSIX app reads
   prior ZIP-version import history and sends 0 duplicate photos.
3. Starts a second fresh disposable album and runs the packaged app against an external Google
   Takeout .zip archive outside the package directory while writing fresh state into
   %LOCALAPPDATA%\\OurDays, then reports whether Windows redirected writes into
   Packages\\<PFN>\\LocalCache\\Local\\OurDays or wrote directly to %LOCALAPPDATA%\\OurDays.
4. Verifies Ukrainian UI (uk-UA) inside the installed MSIX package.
"""
import argparse
from contextlib import closing
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "album"))
sys.path.insert(0, str(ROOT / "windows"))

from hosting.shared_edits import serve  # noqa: E402
from check_ui import run_ui  # noqa: E402


def prepare_weekend_and_web(root):
    folder = root / "weekend"
    subprocess.run(["node", str(ROOT / "demo/weekend.mjs"), str(folder)], check=True)
    weekend = json.loads((folder / "weekend.json").read_text(encoding="utf-8"))
    for i, labels in enumerate([["Iv"], ["Iv", "Kit"], ["Iv"]]):
        picture = weekend["photos"][i]
        stamp = datetime.datetime(2026, 9, 5, 10 + i, 0, tzinfo=datetime.timezone.utc)
        sidecar = {
            "photoTakenTime": {"timestamp": str(int(stamp.timestamp()))},
            "geoData": {k: picture[k] for k in ("latitude", "longitude")},
            "people": [{"name": name} for name in labels],
        }
        (folder / (picture["file"] + ".supplemental-metadata.json")).write_text(
            json.dumps(sidecar), encoding="utf-8"
        )

    takeout_dir = root / "takeout-zips"
    takeout_dir.mkdir()
    zip_path = takeout_dir / "takeout-20260905T120000Z-001.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.name != "weekend.json":
                zf.write(f, f"Takeout/Google Photos/Weekend/{f.name}")

    web = root / "web"
    web.mkdir()
    (web / "index.html").write_text('<html data-album-url="/manifest.json">', encoding="utf-8")
    (web / "manifest.json").write_text(json.dumps({"schema": 2, "years": []}), encoding="utf-8")
    config = json.loads((ROOT / "album/config/family.example.json").read_text(encoding="utf-8"))
    config["site"]["title"] = {"en": "Paper Coast", "uk": "Паперове узбережжя"}
    config["members"] = [
        dict(id=m["id"], name={"en": m["name"], "uk": m["name"]}, kind=m["kind"], aliases=[m["name"], *m["aliases"]])
        for m in weekend["members"]
    ]
    (web / "family-settings.json").write_text(json.dumps(config), encoding="utf-8")
    return folder, takeout_dir, web


class UploadGate:
    """Delays the second file upload POST cleanly even when HttpClient reuses one keep-alive connection."""

    def __init__(self):
        self.hold_second = True
        self.uploads_seen = 0
        self.requests_seen = 0
        self._lock = threading.Lock()
        self._release = threading.Event()

    def record_request(self):
        with self._lock:
            self.requests_seen += 1

    def release(self):
        self.hold_second = False
        self._release.set()

    def should_hold(self, path):
        if not (path.startswith("/api/uploads/batches/") and path.endswith("/files")):
            return False
        with self._lock:
            self.uploads_seen += 1
            return self.hold_second and self.uploads_seen >= 2

    def wait_hold(self):
        self._release.wait(5.0)


def start_album(web, db_path):
    server = serve(web, db_path, 0, hosts={"127.0.0.1"}, uploads=True)
    server.uploads.available = True
    server.uploads.ocr_function = lambda path: {"suspected": False, "reason": ""}
    gate = UploadGate()
    base_cls = server.RequestHandlerClass

    class GatedHandler(base_cls):
        def do_GET(self):
            gate.record_request()
            return super().do_GET()

        def do_POST(self):
            gate.record_request()
            if gate.should_hold(self.path):
                gate.wait_hold()
                self.close_connection = True
                return
            return super().do_POST()

    server.RequestHandlerClass = GatedHandler
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    opener = build_opener(ProxyHandler({}))

    def get(path):
        with opener.open(f"http://127.0.0.1:{port}/api/{path}", timeout=10) as resp:
            return json.load(resp)

    last_status = None
    for _ in range(200):
        last_status = get("uploads/status")
        if last_status["enabled"] and last_status["indexReady"]:
            break
        time.sleep(0.05)
    else:
        raise RuntimeError(f"Album upload worker did not become ready in time: {last_status}")
    return server, thread, gate, f"http://127.0.0.1:{port}/", get


def stop_album(server, thread, gate):
    gate.release()
    server.shutdown()
    server.server_close()
    server.uploads.close()
    thread.join()


def list_tree(path):
    if not path.exists():
        return []
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file())


def snapshot_tree(path):
    if not path.exists():
        return {}
    return {
        p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def verify_installed_msix(exe, package_family_name):
    if sys.platform != "win32":
        raise RuntimeError("verify_msix.py must run on Windows.")
    if not exe.exists():
        raise FileNotFoundError(f"Installed MSIX executable alias not found: {exe}")

    local_app_data = Path(os.environ["LOCALAPPDATA"])
    real_ourdays_dir = local_app_data / "OurDays"
    pkg_local_cache_dir = local_app_data / "Packages" / package_family_name / "LocalCache" / "Local" / "OurDays"

    with tempfile.TemporaryDirectory(prefix="ourdays-msix-check-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        folder, takeout_dir, web = prepare_weekend_and_web(root)

        # Album 1 (fresh MSIX user: %LOCALAPPDATA%\OurDays does NOT exist yet):
        # full window check (all 5 steps, mid-import close, resume) writing directly to %LOCALAPPDATA%\OurDays
        # so we see whether Windows redirects fresh MSIX writes to LocalCache\Local\OurDays.
        if real_ourdays_dir.exists():
            for child in list(real_ourdays_dir.iterdir()):
                if child.is_file():
                    child.unlink()
            try:
                real_ourdays_dir.rmdir()
            except OSError:
                pass

        server1, thread1, gate1, url1, get1 = start_album(web, root / "album-1.sqlite3")
        try:
            run_ui(
                exe,
                [
                    "--url", url1,
                    "--folder", str(folder),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "interrupt-after-1",
                    "--keep-out", "Kit",
                    "--tag-file", "frame-4.png",
                    "--tag-member", "Pip",
                    "--tag-date", "2026-09-05",
                ],
                root / "res-1.json",
            )
            gate1.release()

            # Offline demo inside the installed MSIX package (English + Ukrainian) while the
            # unfinished import is saved on disk: must walk both sources, contact no album, and
            # leave both real LocalAppData\OurDays and package LocalCache untouched.
            real_before_demo = snapshot_tree(real_ourdays_dir)
            cache_before_demo = snapshot_tree(pkg_local_cache_dir)
            requests_before_demo = gate1.requests_seen
            for lang_tag, extra_args in (("en", []), ("uk", ["--uk"])):
                demo_res = run_ui(
                    exe,
                    [
                        "--url", url1,
                        "--folder", str(folder),
                        "--state-dir", str(real_ourdays_dir),
                        "--mode", "demo",
                        *extra_args,
                    ],
                    root / f"res-demo-{lang_tag}.json",
                )
                steps = demo_res.get("steps") or []
                assert any(s.startswith("demo-export-") for s in steps) and any(
                    s.startswith("demo-folder-") for s in steps
                ), f"Expected both demo sources in steps ({lang_tag}): {steps}"
                print(f"[MSIX probe] Offline --mode demo ({lang_tag}) passed: {', '.join(steps)}", flush=True)
            assert snapshot_tree(real_ourdays_dir) == real_before_demo, "Demo modified real LocalAppData\\OurDays"
            assert snapshot_tree(pkg_local_cache_dir) == cache_before_demo, "Demo modified package LocalCache\\Local\\OurDays"
            assert gate1.requests_seen == requests_before_demo, (
                f"Demo contacted album {gate1.requests_seen - requests_before_demo} time(s)"
            )

            run_ui(
                exe,
                [
                    "--url", url1,
                    "--folder", str(folder),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "resume",
                ],
                root / "res-2.json",
            )
            with closing(server1.uploads.connect()) as db:
                rows = db.execute("SELECT id, name, status FROM upload_files").fetchall()
            assert len(rows) == 3 and all(r[2] == "published" for r in rows), f"Unexpected rows: {rows}"
            photos = [p for e in get1("library/year/2026")["events"] for p in e["photos"]]
            assert len(photos) == 3 and sorted(p["people"] for p in photos) == [["Ivy"], ["Ivy"], ["Pip"]]

            fresh_real = list_tree(real_ourdays_dir)
            fresh_cache = list_tree(pkg_local_cache_dir)
            print(f"[MSIX probe] Fresh run (no prior ZIP dir) real LocalAppData\\OurDays: {fresh_real}", flush=True)
            print(f"[MSIX probe] Fresh run (no prior ZIP dir) package LocalCache\\Local\\OurDays: {fresh_cache}", flush=True)

            # Copy whichever directory received the state into a backup, clear LocalCache if present,
            # and seed real %LOCALAPPDATA%\OurDays to simulate a user switching from the ZIP build.
            src_state = pkg_local_cache_dir if fresh_cache else real_ourdays_dir
            backup_state = root / "zip-seed"
            backup_state.mkdir()
            for f in src_state.iterdir():
                if f.is_file():
                    (backup_state / f.name).write_bytes(f.read_bytes())
            if pkg_local_cache_dir.exists():
                for f in list(pkg_local_cache_dir.iterdir()):
                    if f.is_file():
                        f.unlink()
            real_ourdays_dir.mkdir(parents=True, exist_ok=True)
            for f in backup_state.iterdir():
                (real_ourdays_dir / f.name).write_bytes(f.read_bytes())
            seeded = set(list_tree(real_ourdays_dir))
            print(f"[MSIX probe] Seeded ZIP-style state in real LocalAppData\\OurDays: {sorted(seeded)}", flush=True)

            # Re-run second-run pointing at real %LOCALAPPDATA%\OurDays with the SAME folder:
            # proves whether the MSIX app sees prior ZIP-version history and skips already-sent photos.
            res3 = run_ui(
                exe,
                [
                    "--url", url1,
                    "--folder", str(folder),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "second-run",
                ],
                root / "res-3.json",
            )
            with closing(server1.uploads.connect()) as db:
                rows_after = db.execute("SELECT id, name, status FROM upload_files").fetchall()
            assert len(rows_after) == 3, f"Repeat run via LocalAppData sent extra photos: {rows_after}"
            print(f"[MSIX probe] ZIP history read via LocalAppData\\OurDays OK (0 extra photos sent): {res3.get('details')}", flush=True)

            # PerMonitorV2 DPI awareness + 100%/150% layout check inside the installed MSIX package.
            dpi_res = run_ui(
                exe,
                [
                    "--url", url1,
                    "--folder", str(folder),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "dpi",
                ],
                root / "res-dpi.json",
            )
            dpi_steps = dpi_res.get("steps") or []
            for req in ("dpi-pmv2-verified", "dpi-100-verified", "dpi-150-verified", "dpi-roundtrip-verified"):
                assert req in dpi_steps, f"Missing DPI check step {req!r}: {dpi_steps}"
            print(f"[MSIX probe] DPI check inside installed MSIX passed: {dpi_res.get('details')}", flush=True)

            # Ukrainian UI check inside the installed MSIX app (verifies uk-UA heading & repeat run).
            run_ui(
                exe,
                [
                    "--url", url1,
                    "--folder", str(folder),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "second-run",
                    "--uk",
                ],
                root / "res-uk.json",
            )
            print("[MSIX probe] Ukrainian UI (uk-UA) check inside installed MSIX passed.", flush=True)
        finally:
            stop_album(server1, thread1, gate1)

        # Album 2: read an external Google Takeout .zip outside the package folder AND write brand-new
        # state files to %LOCALAPPDATA%\OurDays so we observe directly where Windows stores new MSIX writes.
        server2, thread2, gate2, url2, get2 = start_album(web, root / "album-2.sqlite3")
        try:
            run_ui(
                exe,
                [
                    "--url", url2,
                    "--folder", str(takeout_dir),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "interrupt-after-1",
                    "--keep-out", "Kit",
                    "--tag-file", "frame-4.png",
                    "--tag-member", "Pip",
                    "--tag-date", "2026-09-05",
                ],
                root / "res-zip-1.json",
            )
            gate2.release()
            run_ui(
                exe,
                [
                    "--url", url2,
                    "--folder", str(takeout_dir),
                    "--state-dir", str(real_ourdays_dir),
                    "--mode", "resume",
                ],
                root / "res-zip-2.json",
            )
            with closing(server2.uploads.connect()) as db:
                zip_rows = db.execute("SELECT id, name, status FROM upload_files").fetchall()
            assert len(zip_rows) == 3 and all(r[2] == "published" for r in zip_rows), f"Unexpected Takeout ZIP rows: {zip_rows}"
            print("[MSIX probe] External Google Takeout ZIP import + resume succeeded (3/3 photos published).", flush=True)
        finally:
            stop_album(server2, thread2, gate2)

        real_after = set(list_tree(real_ourdays_dir))
        cache_after = set(list_tree(pkg_local_cache_dir))
        new_in_real = sorted(real_after - seeded)
        print(f"[MSIX probe] Real LocalAppData\\OurDays after MSIX writes: {sorted(real_after)} (new={new_in_real})", flush=True)
        print(f"[MSIX probe] Package LocalCache\\Local\\OurDays after MSIX writes: {sorted(cache_after)}", flush=True)
        if cache_after:
            print("[MSIX probe] RESULT: Windows redirected MSIX writes to Packages\\<PFN>\\LocalCache\\Local\\OurDays.", flush=True)
        else:
            print("[MSIX probe] RESULT: MSIX writes landed directly in real LocalAppData\\OurDays (not redirected).", flush=True)

        print("Installed MSIX desktop app verified end-to-end.", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, required=True, help="installed MSIX app execution alias path")
    parser.add_argument("--package-family-name", required=True, help="installed PackageFamilyName from Get-AppxPackage")
    args = parser.parse_args(argv)
    verify_installed_msix(args.exe, args.package_family_name)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without Python optimization to keep assertions enabled.")
    main()
