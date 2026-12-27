"""Parts 2, 3, and 4 + host cgroup reader + unified Markdown report for scripts/measure-weak-host.py."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import quote

# Probe inside the container to simulate a Preview 5 -> Preview 6 upgrade:
# - mark all waiting videos as video_read.version = 0 so Preview 6 re-reads them (version -> 1),
# - turn waiting photos into document/privacy-held waiting items and strip Preview 6 extra score heads
#   (id_card, id_checked, outdoor, scene_v3, scene_checked) from album.sqlite3.screening.sqlite3.
UPGRADE_PREP_SCRIPT = """
import json, sqlite3, sys
from pathlib import Path

wait_ids = set(json.loads(sys.argv[1]))
db_path = Path('/data/album/album.sqlite3')
score_path = Path('/data/album/album.sqlite3.screening.sqlite3')

con = sqlite3.connect(db_path, timeout=30)
with con:
    # Split the waiting photos 50/50 across document-held and privacy-held waiting states so BOTH
    # document_rounds (id_card) and privacy_rounds (outdoor/scene_v3) perform real second readings.
    ordered = sorted(wait_ids)
    half = len(ordered) // 2
    doc_ids = set(ordered[:half])
    priv_ids = set(ordered[half:])
    for fid, raw in con.execute('SELECT id, payload FROM upload_files').fetchall():
        if fid not in wait_ids:
            continue
        p = json.loads(raw or '{}')
        if fid in doc_ids:
            p['privacy'] = 'clear'
            p.pop('privacyReview', None)
            p.pop('documentReview', None)
            p['document'] = {'suspected': True, 'reason': 'upgrade-bench'}
            con.execute("UPDATE upload_files SET status='document', payload=? WHERE id=?", (json.dumps(p), fid))
        else:
            p['privacy'] = 'hold'
            p.pop('privacyReview', None)
            con.execute("UPDATE upload_files SET status='similar', payload=? WHERE id=?", (json.dumps(p), fid))
    # Ensure all waiting videos are in clear waiting state and downgraded to Preview 5 version (0 < video_own.READING=1).
    for vid, raw in con.execute('SELECT id, details FROM video_files').fetchall():
        d = json.loads(raw or '{}')
        d['privacy'] = 'clear'
        d['awaitPeople'] = True
        d['made'] = 1
        d.pop('likeHidden', None)
        asked = d.get('asked') if isinstance(d.get('asked'), dict) else {}
        asked['recognize'] = True
        asked['members'] = []
        d['asked'] = asked
        con.execute("UPDATE video_files SET status='similar', details=? WHERE id=?", (json.dumps(d), vid))
        con.execute("INSERT OR REPLACE INTO video_read(video, faces, version) VALUES(?, coalesce((SELECT faces FROM video_read WHERE video=?), 0), 0)", (vid, vid))
    con.execute("DELETE FROM training_round")
    con.execute("DELETE FROM training_question")
    con.execute("DELETE FROM training_receipt")
con.close()

stripped = 0
if score_path.is_file():
    scon = sqlite3.connect(score_path, timeout=30)
    with scon:
        for photo, module, raw in scon.execute('SELECT photo, module, scores FROM photo_score').fetchall():
            if not photo.startswith('upload-') or photo[7:] not in wait_ids:
                continue
            vals = json.loads(raw or '{}')
            changed = False
            for key in ('id_card', 'id_checked', 'outdoor', 'scene_v3', 'scene_checked'):
                if key in vals:
                    vals.pop(key, None)
                    changed = True
            if changed:
                scon.execute('UPDATE photo_score SET scores=? WHERE photo=? AND module=?', (json.dumps(vals), photo, module))
                stripped += 1
    scon.close()

print(json.dumps({'doc_waiting': len(doc_ids), 'priv_waiting': len(priv_ids), 'stripped_scores': stripped}))
"""

INTEGRITY_PROBE = """
import json, sqlite3
from pathlib import Path

db_path = Path('/data/album/album.sqlite3')
score_path = Path('/data/album/album.sqlite3.screening.sqlite3')
con = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=10)
def scalar(sql):
    try:
        return con.execute(sql).fetchone()[0]
    except sqlite3.Error:
        return 0

upload_total = scalar('SELECT count(*) FROM upload_files')
upload_distinct_sha = scalar("SELECT count(DISTINCT sha) FROM upload_files WHERE sha != ''")
upload_distinct_id = scalar('SELECT count(DISTINCT id) FROM upload_files')
video_total = scalar('SELECT count(*) FROM video_files')
video_distinct_sha = scalar("SELECT count(DISTINCT sha256) FROM video_files WHERE sha256 != ''")
video_read_v2 = scalar('SELECT count(*) FROM video_read WHERE version>=1')
video_read_total = scalar('SELECT count(*) FROM video_read')
event_photo_ids = []
try:
    for (raw,) in con.execute('SELECT payload FROM upload_events'):
        ev = json.loads(raw or '{}')
        if not ev.get('deleted'):
            event_photo_ids.extend(p['id'] for p in ev.get('photos', []) if isinstance(p, dict) and 'id' in p)
except sqlite3.Error:
    pass
con.close()

refreshed_docs = 0
refreshed_priv = 0
if score_path.is_file():
    scon = sqlite3.connect(f'file:{score_path}?mode=ro', uri=True, timeout=10)
    try:
        for photo, module, raw in scon.execute('SELECT photo, module, scores FROM photo_score'):
            vals = json.loads(raw or '{}')
            if module == 'documents' and ('id_card' in vals or vals.get('id_checked')):
                refreshed_docs += 1
            if module == 'nudity' and (('outdoor' in vals and 'scene_v3' in vals) or vals.get('scene_checked')):
                refreshed_priv += 1
    except sqlite3.Error:
        pass
    finally:
        scon.close()

print(json.dumps({
    'upload_total': upload_total,
    'upload_distinct_id': upload_distinct_id,
    'upload_distinct_sha': upload_distinct_sha,
    'duplicate_upload_files': max(0, upload_total - upload_distinct_sha),
    'event_photos_total': len(event_photo_ids),
    'event_photos_distinct': len(set(event_photo_ids)),
    'duplicate_album_photos': max(0, len(event_photo_ids) - len(set(event_photo_ids))),
    'video_total': video_total,
    'video_distinct_sha': video_distinct_sha,
    'duplicate_videos': max(0, video_total - video_distinct_sha),
    'video_read_total': video_read_total,
    'video_read_v2': video_read_v2,
    'refreshed_docs': refreshed_docs,
    'refreshed_priv': refreshed_priv,
}))
"""


def find_host_cgroup(container_id: str) -> Path | None:
    """Locate the container's cgroup v2 directory on the Linux host (zero docker-exec overhead)."""
    cid = (container_id or "").strip()
    if not cid:
        return None
    candidates = (
        Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope"),
        Path(f"/sys/fs/cgroup/docker/{cid}"),
    )
    for path in candidates:
        if (path / "memory.current").is_file():
            return path
    return None


def read_host_cgroup(cgroup_dir: Path) -> dict[str, str]:
    def rd(name: str) -> str:
        try:
            return (cgroup_dir / name).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return {
        "current": rd("memory.current"),
        "peak": rd("memory.peak"),
        "events": rd("memory.events"),
        "cpu": rd("cpu.stat"),
    }


def start_album_container(mod, image: str, readers_vol: str, album_vol: str, backup_vol: str,
                          container: str, port: int, memory: str, cpus: str) -> float:
    mod.run([
        "docker", "run", "-d", "--name", container,
        f"--cpus={cpus}", f"--memory={memory}", f"--memory-swap={memory}",
        "-p", f"127.0.0.1:{port}:8770",
        "-v", f"{album_vol}:/data/album",
        "-v", f"{readers_vol}:/data/readers",
        "-v", f"{backup_vol}:/data/backup",
        image,
    ])
    return mod.wait_album_open(container, mod.AlbumClient(port), timeout_s=300)


def setup_album_admin(mod, container: str, client) -> dict:
    log_res = mod.run(["docker", "logs", container])
    logs = (log_res.stdout or "") + "\n" + (log_res.stderr or "")
    codes = re.findall(r"Setup code:[ \t]+([^\r\n]+)", logs)
    if not codes:
        raise RuntimeError("No setup code found in container logs")
    client.json("/api/admin/setup", {"code": codes[-1].strip(), "name": "Bench", "password": "bench-password-123"})
    ready = {p["id"]: p["state"] for p in client.json("/api/admin/ready")["points"]}
    for req in ("documents", "privacy", "faces", "videos"):
        if ready.get(req) != "done":
            raise RuntimeError(f"Reader {req!r} not ready: {ready}")
    now = client.json("/api/admin/members")
    members = [{k: v for k, v in m.items() if k not in ("use", "counts", "linked")} for m in now["members"]]
    existing_ids = {m["id"] for m in members}
    for mid, label in (("anna", "Anna"), ("ben", "Ben")):
        if mid not in existing_ids:
            members.append({"id": mid, "name": {"en": label}, "aliases": [], "group": "family"})
    client.json("/api/admin/members", {"members": members, "revision": now["revision"]})
    return client.json("/api/import/info")


def login_album_admin(client) -> None:
    client.json("/api/admin/login", {"name": "Bench", "password": "bench-password-123"})


def upload_photo_batches(mod, client, photos: list[dict], run_token: str, max_batch: int, *, named: bool = True,
                         on_batch=None) -> list[str]:
    uploaded_ids: list[str] = []
    for batch_items in mod.chunked(photos, max_batch):
        bid = client.json("/api/import/batches", {"source": "apple-photos", "library": "BenchMac"}, expect_status=(200, 201))["id"]
        for p in batch_items:
            hdrs = {
                "Content-Type": "application/octet-stream",
                "X-Upload-Id": p["id"],
                "X-File-Name": quote(p["name"]),
                "X-Source-Id": f"{p['id']}/L0/001",
                "X-Source-Rev": p["taken"] + "Z",
            }
            status, body = client.ask(f"/api/uploads/batches/{bid}/files", p["path"].read_bytes(), headers=hdrs)
            if status not in (200, 201, 202):
                raise RuntimeError(f"Photo upload {p['id']} failed ({status}): {body[:200]}")
            uploaded_ids.append(p["id"])
        manifest = {
            "run": run_token,
            "photos": [
                {"id": p["id"], "members": [p["member"]] if named else [], **({} if named else {"recognize": True})}
                for p in batch_items
            ],
        }
        client.json(f"/api/import/batches/{bid}/queue", manifest, expect_status=(200, 202))
        if on_batch is not None:
            on_batch(batch_items)
    return uploaded_ids


def upload_video_batches(mod, client, videos: list[dict], run_token: str, chunk_bytes: int, max_video_batch: int) -> None:
    for v_items in mod.chunked(videos, max_video_batch):
        vbid = client.json(
            "/api/import/batches",
            {"source": "apple-photos", "library": "BenchMac", "media": "video"},
            expect_status=(200, 201),
        )["id"]
        for v in v_items:
            started = client.json(
                f"/api/import/batches/{vbid}/videos",
                {"client": v["id"], "name": v["name"], "size": v["size"], "sha256": v["sha256"]},
                expect_status=(200, 201),
            )
            vid = started["video"]
            raw = v["path"].read_bytes()
            offset = int(started.get("offset", 0))
            while offset < len(raw):
                part = raw[offset:offset + chunk_bytes]
                hdrs = {
                    "Content-Type": "application/octet-stream",
                    "Content-Range": f"bytes {offset}-{offset + len(part) - 1}/{len(raw)}",
                }
                ans = client.json(f"/api/import/batches/{vbid}/videos/{vid}/bytes", part, headers=hdrs, expect_status=(200, 202))
                offset = int(ans["offset"])
        while True:
            listed = client.json(f"/api/uploads/batches/{vbid}")["files"]
            if not any(f["status"] == "receiving" for f in listed):
                break
            time.sleep(0.5)
        vmanifest = {
            "run": run_token,
            "photos": [{"id": v["id"], "members": [], "recognize": True} for v in v_items],
        }
        client.json(f"/api/import/batches/{vbid}/queue", vmanifest, expect_status=(200, 202))


def wait_settled(mod, container: str, expected_photos: int, expected_videos: int, timeout_s: int,
                 *, monitors=None, on_tick=None) -> dict:
    t0 = time.monotonic()
    last_log = 0.0
    final_state: dict = {}
    while time.monotonic() - t0 < timeout_s:
        elapsed = time.monotonic() - t0
        st = mod.probe_work_status(container)
        final_state = st
        if on_tick is not None:
            on_tick(elapsed, st)
        if st.get("ready"):
            done = (
                st["photos_total"] >= expected_photos
                and st["photos_active"] == 0
                and st["batches_open"] == 0
                and st["videos_total"] >= expected_videos
                and st["videos_active"] == 0
                and st["videos_unread"] == 0
                and st["jobs_active"] == 0
            )
            if done:
                return st
        if elapsed - last_log >= 20:
            last_log = elapsed
            pk = f"{monitors.peak_bytes / 1048576:.0f}MB" if monitors else "-"
            mod.say(
                f"  t={elapsed:.0f}s peak={pk} photos_active={st.get('photos_active')} "
                f"videos_unread={st.get('videos_unread')} jobs_active={st.get('jobs_active')}"
            )
        time.sleep(2.0)
    raise TimeoutError(f"Album did not settle within {timeout_s}s; last state: {final_state}")


def probe_integrity(mod, container: str) -> dict:
    res = mod.run(["docker", "exec", container, "python", "-c", INTEGRITY_PROBE], check=False, timeout=20)
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    return json.loads(res.stdout)


def trigger_reread_rounds(client) -> list[str]:
    """Ask Training for `documents` and `nudity` rounds so waiting photos missing Preview 6 heads rescore."""
    dash = client.json("/api/admin/training")
    modules = {m["module"]: m for m in dash.get("modules", [])}
    triggered: list[str] = []
    for name in ("documents", "nudity"):
        info = modules.get(name)
        if not info:
            continue
        status, body = client.ask(
            f"/api/admin/training/{name}/more",
            {"revision": int(info["revision"]), "retry": f"bench-reread-{name}-{secrets.token_hex(6)}"},
        )
        if status in (200, 202):
            triggered.append(name)
    return triggered


def prepare_part2_template(mod, image: str, readers_vol: str, base_photos: list[dict],
                           waiting_photos: list[dict], waiting_videos: list[dict],
                           timeout_s: int) -> tuple[str, dict]:
    """Seed one reusable pre-upgrade album volume (published + waiting photos + waiting videos in Preview 5 state)."""
    tag = secrets.token_hex(4)
    seed_vol = f"od-bench-seed-album-{tag}"
    backup_vol = f"od-bench-seed-backup-{tag}"
    mod.run(["docker", "volume", "create", seed_vol])
    mod.run(["docker", "volume", "create", backup_vol])
    try:
        prep_info = _prepare_part2_volume(
            mod, image, readers_vol, seed_vol, backup_vol, "4g", "3",
            base_photos, waiting_photos, waiting_videos, timeout_s,
        )
        return seed_vol, prep_info
    except BaseException:
        mod.run(["docker", "volume", "rm", "-f", seed_vol], check=False)
        raise
    finally:
        mod.run(["docker", "volume", "rm", "-f", backup_vol], check=False)


def clone_volume(mod, image: str, src_vol: str, dst_vol: str) -> None:
    copy_code = (
        "import pathlib, shutil\n"
        "src, dst = pathlib.Path('/data/backup'), pathlib.Path('/data/album')\n"
        "for p in src.iterdir():\n"
        "    target = dst / p.name\n"
        "    if p.is_dir(): shutil.copytree(p, target, symlinks=True)\n"
        "    else: shutil.copy2(p, target)\n"
    )
    res = mod.run([
        "docker", "run", "--rm", "--entrypoint", "python",
        "-v", f"{src_vol}:/data/backup:ro", "-v", f"{dst_vol}:/data/album",
        image, "-c", copy_code,
    ], check=False)
    if res.returncode != 0:
        raise RuntimeError(f"clone_volume failed ({res.returncode}): {(res.stderr or res.stdout)[-1000:]}")


def _prepare_part2_volume(mod, image: str, readers_vol: str, album_vol: str, backup_vol: str,
                          memory: str, cpus: str, base_photos: list[dict], waiting_photos: list[dict],
                          waiting_videos: list[dict], timeout_s: int) -> dict:
    """Seed an album with published photos + 300 waiting photos + 10 waiting videos, then downgrade to Preview 5 state."""
    tag = secrets.token_hex(4)
    seed_container = f"od-bench-seed-{tag}"
    port = mod.free_port()
    client = mod.AlbumClient(port)
    try:
        # Seed with generous unmeasured host resources so only the measured Part 2 / 4b run pays the constrained CPU cost.
        start_album_container(mod, image, readers_vol, album_vol, backup_vol, seed_container, port, "4g", "3")
        info = setup_album_admin(mod, seed_container, client)
        max_batch = min(int(info.get("maxBatch", 100)), 50)
        video_info = info.get("video") or {}
        chunk_bytes = int(video_info.get("chunkBytes", 4 * 1024 * 1024))
        max_video_batch = int(video_info.get("maxBatch", 20))
        run_token = secrets.token_hex(16)
        upload_photo_batches(mod, client, base_photos, run_token, max_batch, named=True)
        upload_photo_batches(mod, client, waiting_photos, run_token, max_batch, named=False)
        upload_video_batches(mod, client, waiting_videos, run_token, chunk_bytes, max_video_batch)
        wait_settled(mod, seed_container, len(base_photos) + len(waiting_photos), len(waiting_videos), timeout_s)
        # Collect upload_files IDs of the waiting photos before stopping the container.
        id_res = mod.run([
            "docker", "exec", seed_container, "python", "-c",
            "import json, sqlite3; con=sqlite3.connect('/data/album/album.sqlite3'); "
            "print(json.dumps([r[0] for r in con.execute(\"SELECT id FROM upload_files WHERE status!='published'\")]))",
        ])
        wait_db_ids = json.loads(id_res.stdout)
        # If any unlabelled photos were auto-published or fewer than expected waited, select the newest N.
        if len(wait_db_ids) < len(waiting_photos):
            all_res = mod.run([
                "docker", "exec", seed_container, "python", "-c",
                f"import json, sqlite3; con=sqlite3.connect('/data/album/album.sqlite3'); "
                f"print(json.dumps([r[0] for r in con.execute('SELECT id FROM upload_files ORDER BY rowid DESC LIMIT {len(waiting_photos)}')]))",
            ])
            wait_db_ids = json.loads(all_res.stdout)
        mod.run(["docker", "stop", "-t", "15", seed_container])
    finally:
        mod.run(["docker", "rm", "-f", seed_container], check=False)

    prep = mod.run([
        "docker", "run", "--rm", "--entrypoint", "python",
        "-v", f"{album_vol}:/data/album",
        image, "-c", UPGRADE_PREP_SCRIPT, json.dumps(wait_db_ids),
    ], check=False)
    if prep.returncode != 0:
        raise RuntimeError(f"UPGRADE_PREP_SCRIPT failed ({prep.returncode}): {(prep.stderr or prep.stdout)[-1000:]}")
    return json.loads(prep.stdout)


def run_part2(mod, image: str, readers_vol: str, memory: str, cpus: str,
              base_photos: list[dict], waiting_photos: list[dict], waiting_videos: list[dict],
              timeout_s: int, *, restart_mid: bool = False, template: tuple[str, dict] | None = None) -> dict:
    """Part 2 (and Part 4b when restart_mid=True): second reading of 300 waiting photos + 10 waiting videos."""
    tag = secrets.token_hex(4)
    album_vol = f"od-bench-p2-album-{tag}"
    backup_vol = f"od-bench-p2-backup-{tag}"
    container = f"od-bench-p2-{memory}-{tag}"
    port = mod.free_port()
    client = mod.AlbumClient(port)
    label = "Part 4b (restart mid-Part 2)" if restart_mid else "Part 2 (upgrade second reading)"
    mod.say(f"=== {label} ({memory}, --cpus={cpus}): {len(base_photos)} album + {len(waiting_photos)} waiting photos + {len(waiting_videos)} waiting videos ===")
    monitors = None
    try:
        mod.run(["docker", "volume", "create", album_vol])
        mod.run(["docker", "volume", "create", backup_vol])
        if template is not None:
            clone_volume(mod, image, template[0], album_vol)
            prep_info = template[1]
        else:
            prep_info = _prepare_part2_volume(
                mod, image, readers_vol, album_vol, backup_vol, memory, cpus,
                base_photos, waiting_photos, waiting_videos, timeout_s,
            )
        mod.say(f"  Seeded upgrade volume: {prep_info}")

        boot_s = start_album_container(mod, image, readers_vol, album_vol, backup_vol, container, port, memory, cpus)
        login_album_admin(client)
        monitors = mod.Monitors(container, port)
        monitors.start()

        t0 = time.monotonic()
        triggered = trigger_reread_rounds(client)
        mod.say(f"  Triggered rescore rounds: {triggered}")

        restarted = False
        before_restart: dict = {}
        t_videos_done: float | None = None
        t_photos_done: float | None = None

        def on_tick(elapsed: float, st: dict) -> None:
            nonlocal restarted, before_restart, t_videos_done, t_photos_done
            if not st.get("ready"):
                return
            if t_videos_done is None and st["videos_unread"] == 0:
                t_videos_done = elapsed
                mod.say(f"  Waiting videos second-read done at {elapsed:.1f}s")
            if t_photos_done is None and st["jobs_active"] == 0 and elapsed >= 3.0:
                t_photos_done = elapsed
            if restart_mid and not restarted and elapsed >= 12.0 and (st["jobs_active"] > 0 or st["videos_unread"] > 0):
                restarted = True
                before_restart = probe_integrity(mod, container)
                mod.say(f"  Restarting container mid-Part 2 at {elapsed:.1f}s (before={before_restart})...")
                mod.run(["docker", "restart", "-t", "10", container])
                mod.wait_album_open(container, client, timeout_s=300)
                login_album_admin(client)
                mod.say("  Container back online; waiting for automatic resume to finish...")

        total_photos = len(base_photos) + len(waiting_photos)
        final_state = wait_settled(mod, container, total_photos, len(waiting_videos), timeout_s, monitors=monitors, on_tick=on_tick)
        t_all_done = time.monotonic() - t0
        monitors.stop()
        integrity = probe_integrity(mod, container)
        browse = mod.summarize_latencies(monitors.latencies_ms, monitors.browse_errors)
        result = {
            "part": "4b" if restart_mid else 2,
            "memory": memory,
            "cpus": cpus,
            "base_photos": len(base_photos),
            "waiting_photos": len(waiting_photos),
            "waiting_videos": len(waiting_videos),
            "boot_s": round(boot_s, 1),
            "videos_reread_s": round(t_videos_done, 1) if t_videos_done is not None else round(t_all_done, 1),
            "photos_reread_s": round(t_photos_done, 1) if t_photos_done is not None else round(t_all_done, 1),
            "all_done_s": round(t_all_done, 1),
            "peak_memory_mb": round(monitors.peak_bytes / 1048576.0, 1),
            "oom_kills": monitors.oom_kills,
            "container_oom_killed": monitors.container_oom_killed,
            "cpu_seconds": round(monitors.cpu_usage_usec / 1_000_000.0, 1),
            "browse": browse,
            "prep": prep_info,
            "integrity": integrity,
            "db_state": final_state,
        }
        if restart_mid:
            result["restarted"] = restarted
            result["before_restart"] = before_restart
            result["lost"] = (
                final_state.get("photos_total", 0) != total_photos
                or final_state.get("videos_total", 0) != len(waiting_videos)
                or final_state.get("videos_unread", 1) != 0
                or final_state.get("jobs_failed", 0) > 0
                or final_state.get("photos_error", 0) > 0
                or final_state.get("videos_error", 0) > 0
            )
            result["duplicated"] = (
                integrity.get("duplicate_upload_files", 0) > 0
                or integrity.get("duplicate_album_photos", 0) > 0
                or integrity.get("duplicate_videos", 0) > 0
            )
        mod.say(f"=== {label} ({memory}) DONE in {t_all_done:.1f}s | peak={result['peak_memory_mb']} MB | max browse={browse['max_ms']} ms ===")
        return result
    finally:
        if monitors is not None:
            monitors.stop()
        mod.run(["docker", "rm", "-f", container], check=False)
        mod.run(["docker", "volume", "rm", "-f", album_vol, backup_vol], check=False)


def run_part3(mod, image: str, readers_vol: str, memory: str, cpus: str,
              seed_photos: list[dict], seed_videos: list[dict], idle_minutes: int, timeout_s: int) -> dict:
    """Part 3: quiet evening (default 30 min idle). Reads host cgroup directly so probing adds zero CPU."""
    tag = secrets.token_hex(4)
    album_vol = f"od-bench-p3-album-{tag}"
    backup_vol = f"od-bench-p3-backup-{tag}"
    container = f"od-bench-p3-{memory}-{tag}"
    port = mod.free_port()
    client = mod.AlbumClient(port)
    mod.say(f"=== Part 3 (quiet evening, {idle_minutes}m, {memory}, --cpus={cpus}) ===")
    try:
        mod.run(["docker", "volume", "create", album_vol])
        mod.run(["docker", "volume", "create", backup_vol])
        start_album_container(mod, image, readers_vol, album_vol, backup_vol, container, port, memory, cpus)
        info = setup_album_admin(mod, container, client)
        max_batch = min(int(info.get("maxBatch", 100)), 50)
        video_info = info.get("video") or {}
        run_token = secrets.token_hex(16)
        upload_photo_batches(mod, client, seed_photos, run_token, max_batch, named=True)
        upload_video_batches(mod, client, seed_videos, run_token, int(video_info.get("chunkBytes", 4 * 1024 * 1024)), int(video_info.get("maxBatch", 20)))
        wait_settled(mod, container, len(seed_photos), len(seed_videos), timeout_s)
        mod.say("  Album settled; waiting 15s for final quiet baseline...")
        time.sleep(15)

        cid = mod.run(["docker", "inspect", "--format", "{{.Id}}", container]).stdout.strip()
        cg_dir = find_host_cgroup(cid)

        def sample_raw() -> dict[str, str]:
            if cg_dir is not None:
                return read_host_cgroup(cg_dir)
            res = mod.run(["docker", "exec", container, "python", "-c", mod.CGROUP_PROBE], check=False, timeout=15)
            return json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else {}

        start_s = sample_raw()
        t0 = time.monotonic()
        cpu_start = mod.parse_key_values(start_s.get("cpu", "")).get("usage_usec", 0)
        mem_start = mod.parse_cgroup_int(start_s.get("current", "")) or 0
        oom_start = mod.parse_key_values(start_s.get("events", "")).get("oom_kill", 0)
        mem_max = mem_start
        samples: list[float] = [round(mem_start / 1048576.0, 1)]

        duration_s = max(10, int(idle_minutes * 60))
        step_s = 30 if cg_dir is not None else duration_s
        while True:
            left = duration_s - (time.monotonic() - t0)
            if left <= 0:
                break
            time.sleep(min(step_s, left))
            if cg_dir is not None:
                cur_s = read_host_cgroup(cg_dir)
                cur_b = mod.parse_cgroup_int(cur_s.get("current", "")) or 0
                mem_max = max(mem_max, cur_b)
                samples.append(round(cur_b / 1048576.0, 1))

        end_s = sample_raw()
        elapsed_s = max(1.0, time.monotonic() - t0)
        cpu_end = mod.parse_key_values(end_s.get("cpu", "")).get("usage_usec", cpu_start)
        mem_end = mod.parse_cgroup_int(end_s.get("current", "")) or mem_start
        mem_max = max(mem_max, mem_end)
        oom_end = mod.parse_key_values(end_s.get("events", "")).get("oom_kill", oom_start)
        cpu_delta_s = max(0.0, (cpu_end - cpu_start) / 1_000_000.0)
        cpu_pct = 100.0 * cpu_delta_s / elapsed_s
        mem_growth_mb = (mem_end - mem_start) / 1048576.0
        result = {
            "part": 3,
            "memory": memory,
            "cpus": cpus,
            "idle_minutes": idle_minutes,
            "elapsed_s": round(elapsed_s, 1),
            "host_cgroup": cg_dir is not None,
            "cpu_seconds": round(cpu_delta_s, 2),
            "cpu_pct_one_core": round(cpu_pct, 2),
            "memory_start_mb": round(mem_start / 1048576.0, 1),
            "memory_end_mb": round(mem_end / 1048576.0, 1),
            "memory_max_mb": round(mem_max / 1048576.0, 1),
            "memory_growth_mb": round(mem_growth_mb, 1),
            "oom_kills": max(0, oom_end - oom_start),
            "container_oom_killed": False,
            "quiet": cpu_pct <= 2.0 and mem_growth_mb <= 50.0 and (oom_end - oom_start) == 0,
            "samples_count": len(samples),
        }
        mod.say(
            f"=== Part 3 ({memory}) DONE | cpu={result['cpu_seconds']}s ({result['cpu_pct_one_core']}% of 1 core) "
            f"| mem {result['memory_start_mb']}->{result['memory_end_mb']} MB (max {result['memory_max_mb']} MB) ==="
        )
        return result
    finally:
        mod.run(["docker", "rm", "-f", container], check=False)
        mod.run(["docker", "volume", "rm", "-f", album_vol, backup_vol], check=False)


def run_part4a(mod, image: str, readers_vol: str, memory: str, cpus: str,
               photos: list[dict], videos: list[dict], timeout_s: int) -> dict:
    """Part 4a: docker restart in the middle of Part 1 first import. Nothing lost, nothing done twice."""
    tag = secrets.token_hex(4)
    album_vol = f"od-bench-p4a-album-{tag}"
    backup_vol = f"od-bench-p4a-backup-{tag}"
    container = f"od-bench-p4a-{memory}-{tag}"
    port = mod.free_port()
    client = mod.AlbumClient(port)
    mod.say(f"=== Part 4a (restart mid-Part 1, {memory}, --cpus={cpus}): {len(photos)} photos + {len(videos)} videos ===")
    monitors = None
    try:
        mod.run(["docker", "volume", "create", album_vol])
        mod.run(["docker", "volume", "create", backup_vol])
        boot_s = start_album_container(mod, image, readers_vol, album_vol, backup_vol, container, port, memory, cpus)
        info = setup_album_admin(mod, container, client)
        max_batch = min(int(info.get("maxBatch", 100)), 50)
        video_info = info.get("video") or {}
        chunk_bytes = int(video_info.get("chunkBytes", 4 * 1024 * 1024))
        max_video_batch = int(video_info.get("maxBatch", 20))
        run_token = secrets.token_hex(16)

        monitors = mod.Monitors(container, port)
        monitors.start()
        t0 = time.monotonic()

        # Upload first half of photos + first half of videos, then restart container mid-processing!
        split_p = max(1, len(photos) // 2)
        split_v = max(1, len(videos) // 2) if videos else 0
        upload_photo_batches(mod, client, photos[:split_p], run_token, max_batch, named=True)
        if videos:
            upload_video_batches(mod, client, videos[:split_v], run_token, chunk_bytes, max_video_batch)

        # Wait briefly until background processing is visibly active, then restart container abruptly.
        for _ in range(15):
            st = mod.probe_work_status(container)
            if st.get("ready") and (st["photos_published"] + st["photos_held"] >= 5 or st["photos_active"] > 0 or st["videos_active"] > 0):
                break
            time.sleep(1.0)
        before_restart = mod.probe_work_status(container)
        mod.say(f"  Restarting container mid-Part 1 at {time.monotonic() - t0:.1f}s (state={before_restart})...")
        mod.run(["docker", "restart", "-t", "10", container])
        mod.wait_album_open(container, client, timeout_s=300)
        login_album_admin(client)

        # Resume sending remaining batches (plus re-sending the first batch's photos? Only remaining batches,
        # matching an importer resuming after a reboot).
        upload_photo_batches(mod, client, photos[split_p:], run_token, max_batch, named=True)
        if videos:
            upload_video_batches(mod, client, videos[split_v:], run_token, chunk_bytes, max_video_batch)

        final_state = wait_settled(mod, container, len(photos), len(videos), timeout_s, monitors=monitors)
        t_all_done = time.monotonic() - t0
        monitors.stop()
        integrity = probe_integrity(mod, container)
        browse = mod.summarize_latencies(monitors.latencies_ms, monitors.browse_errors)
        lost = (
            final_state.get("photos_total", 0) != len(photos)
            or final_state.get("videos_total", 0) != len(videos)
            or final_state.get("videos_unread", 1) != 0
            or final_state.get("photos_error", 0) > 0
            or final_state.get("videos_error", 0) > 0
            or final_state.get("jobs_failed", 0) > 0
        )
        duplicated = (
            integrity.get("duplicate_upload_files", 0) > 0
            or integrity.get("duplicate_album_photos", 0) > 0
            or integrity.get("duplicate_videos", 0) > 0
        )
        result = {
            "part": "4a",
            "memory": memory,
            "cpus": cpus,
            "photos": len(photos),
            "videos": len(videos),
            "boot_s": round(boot_s, 1),
            "all_done_s": round(t_all_done, 1),
            "peak_memory_mb": round(monitors.peak_bytes / 1048576.0, 1),
            "oom_kills": monitors.oom_kills,
            "container_oom_killed": monitors.container_oom_killed,
            "cpu_seconds": round(monitors.cpu_usage_usec / 1_000_000.0, 1),
            "browse": browse,
            "before_restart": before_restart,
            "integrity": integrity,
            "db_state": final_state,
            "lost": lost,
            "duplicated": duplicated,
        }
        mod.say(f"=== Part 4a ({memory}) DONE in {t_all_done:.1f}s | lost={lost} duplicated={duplicated} | peak={result['peak_memory_mb']} MB ===")
        return result
    finally:
        if monitors is not None:
            monitors.stop()
        mod.run(["docker", "rm", "-f", container], check=False)
        mod.run(["docker", "volume", "rm", "-f", album_vol, backup_vol], check=False)


def format_all_markdown(results: list[dict], commit: str, preview5_ref: dict) -> str:
    lines = [
        f"# Weak home computer benchmark (Preview 6, `{commit}`)",
        "",
        "Invented drawn-face photos and synthetic short MP4 videos in Docker (`--cpus=1`, `--memory` == `--memory-swap`, no swap).",
    ]
    alerts: list[str] = []

    p1 = [r for r in results if r.get("part") == 1]
    if p1:
        lines += [
            "",
            "## Part 1 — First import (300 named photos + 10 short videos)",
            "",
            "| Limit | First photo visible | Photos settled | Videos + faces settled | All done | Peak memory (cgroup) | OOM kills | Browse max (median / p95, errors) | Preview 5 reference (`docs/reference/speed.md`) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
        for r in p1:
            b = r["browse"]
            ref = preview5_ref.get(r["memory"], {})
            ref_txt = f"{ref.get('import', '—')}; peak {ref.get('peak_mb', '—')}; browse max {ref.get('browse_max_ms', '—')}" if ref else "—"
            oom_txt = f"{r['oom_kills']}" + (" (container killed)" if r["container_oom_killed"] else "")
            lines.append(
                f"| `{r['memory']}`, `{r['cpus']} CPU` | {r['first_photo_visible_s']}s | {r['photos_settled_s']}s "
                f"| {r['videos_settled_s']}s | **{r['all_done_s']}s** | **{r['peak_memory_mb']} MB** | {oom_txt} "
                f"| {b['max_ms']} ms ({b['median_ms']} / {b['p95_ms']} ms, {b['errors']} err, n={b['count']}) | {ref_txt} |"
            )
            _collect_common_alerts(r, f"Part 1 `{r['memory']}`", alerts)

    p2 = [r for r in results if r.get("part") == 2]
    if p2:
        lines += [
            "",
            "## Part 2 — Upgrade second reading (300 waiting photos + 10 waiting videos)",
            "",
            "| Limit | Photos rescored | Videos re-read | All done | Peak memory (cgroup) | OOM kills | Browse max (median / p95, errors) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for r in p2:
            b = r["browse"]
            oom_txt = f"{r['oom_kills']}" + (" (container killed)" if r["container_oom_killed"] else "")
            lines.append(
                f"| `{r['memory']}`, `{r['cpus']} CPU` | {r['photos_reread_s']}s | {r['videos_reread_s']}s "
                f"| **{r['all_done_s']}s** | **{r['peak_memory_mb']} MB** | {oom_txt} "
                f"| {b['max_ms']} ms ({b['median_ms']} / {b['p95_ms']} ms, {b['errors']} err, n={b['count']}) |"
            )
            _collect_common_alerts(r, f"Part 2 `{r['memory']}`", alerts)

    p3 = [r for r in results if r.get("part") == 3]
    if p3:
        lines += [
            "",
            "## Part 3 — Quiet evening (idle)",
            "",
            "| Limit | Duration | CPU time (% of 1 core) | Memory start → end (max) | Growth | OOM kills | Quiet? |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for r in p3:
            lines.append(
                f"| `{r['memory']}`, `{r['cpus']} CPU` | {r['idle_minutes']}m ({r['elapsed_s']}s) "
                f"| **{r['cpu_seconds']}s ({r['cpu_pct_one_core']}%)** "
                f"| {r['memory_start_mb']} → {r['memory_end_mb']} MB (max {r['memory_max_mb']} MB) "
                f"| {r['memory_growth_mb']:+.1f} MB | {r['oom_kills']} | {'Yes' if r['quiet'] else 'NO'} |"
            )
            if not r["quiet"]:
                alerts.append(
                    f"- **ALERT (Part 3 `{r['memory']}`):** Album did not become quiet "
                    f"(CPU {r['cpu_pct_one_core']}%, memory growth {r['memory_growth_mb']:+.1f} MB, OOM {r['oom_kills']})."
                )

    p4 = [r for r in results if r.get("part") in ("4a", "4b")]
    if p4:
        lines += [
            "",
            "## Part 4 — Restart in the middle of Part 1 and Part 2",
            "",
            "| Scenario & limit | All done | Peak memory | OOM kills | Nothing lost? | Nothing done twice? | Browse max (errors) |",
            "| --- | ---: | ---: | ---: | --- | --- | --- |",
        ]
        for r in p4:
            b = r["browse"]
            tag = "Mid-Part 1" if r["part"] == "4a" else "Mid-Part 2"
            lines.append(
                f"| {tag} (`{r['memory']}`, `{r['cpus']} CPU`) | **{r['all_done_s']}s** "
                f"| **{r['peak_memory_mb']} MB** | {r['oom_kills']} "
                f"| {'Yes' if not r['lost'] else 'NO (lost/error)'} "
                f"| {'Yes' if not r['duplicated'] else 'NO (duplicates)'} "
                f"| {b['max_ms']} ms ({b['errors']} err) |"
            )
            _collect_common_alerts(r, f"Part {r['part']} `{r['memory']}`", alerts)
            if r["lost"]:
                alerts.append(f"- **ALERT (Part {r['part']} `{r['memory']}`):** Items lost or failed after mid-run restart.")
            if r["duplicated"]:
                alerts.append(f"- **ALERT (Part {r['part']} `{r['memory']}`):** Duplicate photos or videos created after mid-run restart.")

    if alerts:
        lines += ["", "## Alerts", *alerts]
    return "\n".join(lines) + "\n"


def _collect_common_alerts(r: dict, label: str, alerts: list[str]) -> None:
    b = r.get("browse") or {}
    if r.get("oom_kills", 0) > 0 or r.get("container_oom_killed"):
        alerts.append(f"- **ALERT ({label}):** OOM kill observed (`oom_kills={r['oom_kills']}`, `container_oom_killed={r['container_oom_killed']}`).")
    if r.get("memory") == "2g" and r.get("peak_memory_mb", 0) >= 1900:
        alerts.append(f"- **ALERT ({label}):** Peak memory {r['peak_memory_mb']} MB is close to or exceeds 2 GB.")
    if b.get("errors", 0) > 0 or (b.get("max_ms") is not None and b["max_ms"] >= 1000):
        alerts.append(f"- **WARNING ({label}):** Browse responsiveness degraded (max {b.get('max_ms')} ms, {b.get('errors')} errors).")
