#!/usr/bin/env python3
"""Measure Preview 6 on a weak home computer inside Docker (--cpus=1, --memory=2g and 1g).

Uses invented drawn faces and synthetic short videos only — no real photos and no external media.
Part 1 measures a first import of 300 named photos and 10 short videos while browsing the album:
  - time until the first photo is visible in /api/library
  - time until all photos, videos, and background face indexing finish
  - highest kernel cgroup memory use and any OOM kills
  - longest web page response time during the import and processing
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "album"))
sys.path.insert(0, str(ROOT / "scripts"))

import weak_host_parts as bench_parts

# Preview 5 reference lines from docs/reference/speed.md ("On a small computer with recognition on").
PREVIEW_5_REF = {
    "2g": {
        "import": "73.2s for 100 photos (62.4s screen + 9.7s faces/plan)",
        "peak_mb": "979 MB (before low-memory fix; ~980 MB + 400 MB FFmpeg)",
        "browse_max_ms": "79 ms (p95 18 ms, 0 errors)",
    },
    "1g": {
        "import": "73.2s for 100 photos; 82.1s for one 60s 4K video",
        "peak_mb": "808–824 MB (0 OOM kills after low-memory fix)",
        "browse_max_ms": "104 ms (p95 15 ms, 0 errors)",
    },
}

BROWSE_ROUTES = ("/", "/api/library", "/api/on-this-day?date=2026-05-02")
CGROUP_PROBE = (
    "import json\n"
    "from pathlib import Path\n"
    "def rd(p):\n"
    "    try: return Path(p).read_text().strip()\n"
    "    except OSError: return ''\n"
    "print(json.dumps({'current': rd('/sys/fs/cgroup/memory.current'),"
    " 'peak': rd('/sys/fs/cgroup/memory.peak'),"
    " 'events': rd('/sys/fs/cgroup/memory.events'),"
    " 'cpu': rd('/sys/fs/cgroup/cpu.stat')}))\n"
)
WORK_STATUS_PROBE = (
    "import json, sqlite3\n"
    "from pathlib import Path\n"
    "db_path = Path('/data/album/album.sqlite3')\n"
    "if not db_path.is_file():\n"
    "    print(json.dumps({'ready': False}))\n"
    "    raise SystemExit(0)\n"
    "con = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=5)\n"
    "def scalar(sql):\n"
    "    try: return con.execute(sql).fetchone()[0]\n"
    "    except sqlite3.Error: return 0\n"
    "out = {\n"
    "    'ready': True,\n"
    "    'photos_active': scalar(\"SELECT count(*) FROM upload_files WHERE status IN ('receiving','received','queued','processing')\"),\n"
    "    'photos_total': scalar('SELECT count(*) FROM upload_files'),\n"
    "    'photos_published': scalar(\"SELECT count(*) FROM upload_files WHERE status='published'\"),\n"
    "    'photos_held': scalar(\"SELECT count(*) FROM upload_files WHERE status IN ('document','similar')\"),\n"
    "    'photos_error': scalar(\"SELECT count(*) FROM upload_files WHERE status='error'\"),\n"
    "    'batches_open': scalar('SELECT count(*) FROM upload_batches WHERE published=0'),\n"
    "    'videos_active': scalar(\"SELECT count(*) FROM video_files WHERE status IN ('receiving','received','queued','processing')\"),\n"
    "    'videos_total': scalar('SELECT count(*) FROM video_files'),\n"
    "    'videos_published': scalar(\"SELECT count(*) FROM video_files WHERE status='published'\"),\n"
    "    'videos_waiting': scalar(\"SELECT count(*) FROM video_files WHERE status IN ('similar','ready')\"),\n"
    "    'videos_error': scalar(\"SELECT count(*) FROM video_files WHERE status='error'\"),\n"
    "    'videos_read_v2': scalar('SELECT count(*) FROM video_read WHERE version>=1'),\n"
    "    'videos_read_fail': scalar('SELECT count(*) FROM video_read_failure WHERE attempts>=3'),\n"
    "    'videos_unread': scalar(\"SELECT count(*) FROM video_files f JOIN upload_batches b ON b.id=f.batch \"\n"
    "        \"WHERE b.published=1 AND json_type(b.payload,'$.discarded') IS NULL \"\n"
    "        \"AND ((f.status='similar' AND json_type(f.details,'$.awaitPeople')='true' \"\n"
    "        \"AND json_type(f.details,'$.asked.recognize')='true' AND json_type(f.details,'$.likeHidden') IS NULL \"\n"
    "        \"AND json_extract(f.details,'$.made')=1 AND json_extract(f.details,'$.privacy')='clear') \"\n"
    "        \"OR (f.status='published' AND coalesce(json_array_length(f.details,'$.asked.members'),0)=0)) \"\n"
    "        \"AND NOT EXISTS (SELECT 1 FROM video_read r WHERE r.video=f.id AND r.version>=1) \"\n"
    "        \"AND NOT EXISTS (SELECT 1 FROM video_read_failure e WHERE e.video=f.id AND e.attempts>=3)\"),\n"
    "    'video_statuses': dict(con.execute('SELECT status, count(*) FROM video_files GROUP BY status')),\n"
    "    'video_breakdown': [list(r) for r in con.execute(\"SELECT status, coalesce(json_extract(details,'$.privacy'),''), \"\n"
    "        \"coalesce(json_type(details,'$.awaitPeople'),''), count(*) FROM video_files GROUP BY 1,2,3\")],\n"
    "    'jobs_active': scalar(\"SELECT count(*) FROM processing_job WHERE state IN ('queued','working')\"),\n"
    "    'jobs_failed': scalar(\"SELECT count(*) FROM processing_job WHERE state='failed'\"),\n"
    "}\n"
    "con.close()\n"
    "print(json.dumps(out))\n"
)


def say(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd: list[str], *, check: bool = True, timeout: int = 1800, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(c) for c in cmd],
        check=check,
        timeout=timeout,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        text=True,
    )


def parse_cgroup_int(raw: str) -> int | None:
    raw = (raw or "").strip()
    return int(raw) if raw.isdigit() else None


def parse_key_values(raw: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in (raw or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            out[parts[0]] = int(parts[1])
    return out


def summarize_latencies(samples_ms: list[float], errors: int) -> dict[str, float | int | None]:
    if not samples_ms:
        return {"count": 0, "errors": errors, "median_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(samples_ms)
    n = len(ordered)
    mid = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "count": n,
        "errors": errors,
        "median_ms": round(mid, 1),
        "p95_ms": round(ordered[p95_idx], 1),
        "max_ms": round(ordered[-1], 1),
    }


def chunked(items: list, size: int) -> list[list]:
    if size <= 0:
        raise ValueError("Batch size must be positive")
    return [items[i:i + size] for i in range(0, len(items), size)]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def generate_media(dest: Path, photo_count: int, video_count: int, video_seconds: int) -> tuple[list[dict], list[dict]]:
    """Create invented drawn-face JPEGs and short synthetic MP4s outside the container."""
    from PIL import Image, ImageDraw
    import local_album
    from drawn_people import ANNA, BEN, person

    photos_dir = dest / "photos"
    videos_dir = dest / "videos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    videos_dir.mkdir(parents=True, exist_ok=True)

    anna_face = person(*ANNA).resize((520, 520))
    ben_face = person(*BEN).resize((520, 520))
    noise = Image.effect_noise((1600, 1200), 60).convert("RGB")
    base_days = [
        "2021-05-02", "2021-08-14", "2022-02-19", "2022-07-04", "2022-11-11",
        "2023-03-21", "2023-06-18", "2023-10-05", "2024-01-12", "2024-05-25",
        "2024-09-08", "2025-02-14", "2025-06-30", "2025-11-22", "2026-04-10",
    ]
    say(f"Generating {photo_count} invented photos and {video_count} short videos in {dest}...")
    photos: list[dict] = []
    for i in range(photo_count):
        rng = random.Random(1000 + i)
        member = "anna" if i % 2 == 0 else "ben"
        face = anna_face if member == "anna" else ben_face
        day = base_days[i % len(base_days)]
        hour = 9 + (i // len(base_days)) % 11
        minute = (i * 7) % 60
        sec = (i * 13) % 60
        taken = f"{day}T{hour:02d}:{minute:02d}:{sec:02d}"
        sky = (rng.randrange(90, 175), rng.randrange(145, 210), rng.randrange(185, 240))
        ground = (rng.randrange(55, 115), rng.randrange(105, 165), rng.randrange(70, 130))
        img = Image.new("RGB", (1600, 1200), sky)
        draw = ImageDraw.Draw(img)
        draw.rectangle((0, 680, 1600, 1200), fill=ground)
        for k in range(5):
            cx = rng.randrange(100, 1500)
            cy = rng.randrange(180, 950)
            r = rng.randrange(70, 220)
            col = (rng.randrange(60, 210), rng.randrange(60, 210), rng.randrange(60, 210))
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
        ox = 420 + (i % 7) * 45
        oy = 280 + (i % 5) * 30
        img.paste(face, (ox, oy), face)
        img = Image.blend(img, noise, 0.18)
        raw = local_album.jpeg(img, taken, None)
        path = photos_dir / f"p-{i:04d}.jpg"
        path.write_bytes(raw)
        photos.append({"id": f"p-{i:04d}", "name": path.name, "path": path, "member": member, "taken": taken})

    videos: list[dict] = []
    if video_count > 0:
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("ffmpeg is required on the host to generate synthetic test videos")
        face_pngs = {}
        for who, spec in (("anna", ANNA), ("ben", BEN)):
            fp = videos_dir / f"face-{who}.png"
            person(*spec).resize((260, 260)).save(fp)
            face_pngs[who] = fp
        bg_noise = Image.effect_noise((1280, 720), 45).convert("RGB")
        for i in range(video_count):
            rng = random.Random(7000 + i)
            who = "anna" if i % 2 == 0 else "ben"
            day = base_days[i % len(base_days)]
            out = videos_dir / f"v-{i:02d}.mp4"
            # Outdoor blue-sky / green-hills / pine-tree landscape (no skin-colored shapes, no flat screenshot look).
            bg = Image.new("RGB", (1280, 720), (110 + (i * 5) % 35, 170 + (i * 4) % 30, 225))
            bdraw = ImageDraw.Draw(bg)
            for y in range(0, 380, 12):
                shade = int(y / 380 * 40)
                bdraw.rectangle((0, y, 1280, y + 12), fill=(105 + shade, 165 + shade // 2, 228 - shade // 4))
            # Soft white clouds
            for _ in range(4):
                cx, cy = rng.randrange(120, 1160), rng.randrange(40, 180)
                bdraw.ellipse((cx - 90, cy - 28, cx + 90, cy + 28), fill=(242, 246, 250))
            # Distant blue-green hills + sunlit green meadow + lake band
            bdraw.polygon([(0, 390), (260, 250), (580, 360), (920, 230), (1280, 370), (1280, 720), (0, 720)], fill=(78, 132, 92))
            bdraw.rectangle((0, 410, 1280, 500), fill=(68, 138, 178))
            bdraw.rectangle((0, 495, 1280, 720), fill=(64, 126, 66))
            # Pine trees on left and right edges
            for tx in (90, 180, 270, 1010, 1110, 1190):
                th = rng.randrange(140, 220)
                bdraw.polygon([(tx, 510 - th), (tx - 48, 510), (tx + 48, 510)], fill=(34, 82, 46))
            bg = Image.blend(bg, bg_noise, 0.16)
            bg_png = videos_dir / f"bg-{i:02d}.png"
            bg.save(bg_png)
            overlay = (
                f"[0:v]noise=alls=5:allf=t[bg];"
                f"[bg][1:v]overlay=x='500+45*sin(t*{1 + (i % 3) * 0.3:.2f})':y='210+14*sin(t*2)'[v]"
            )
            run([
                ffmpeg_bin, "-v", "error", "-y",
                "-loop", "1", "-r", "24", "-i", str(bg_png),
                "-loop", "1", "-r", "24", "-i", str(face_pngs[who]),
                "-f", "lavfi", "-i", f"sine=frequency={310 + i * 15}:duration={video_seconds}",
                "-filter_complex", overlay, "-map", "[v]", "-map", "2:a",
                "-t", str(video_seconds),
                "-metadata", f"creation_time={day}T12:{i:02d}:00Z",
                "-c:v", "libx264", "-preset", "veryfast", "-b:v", "2M", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-movflags", "+faststart", str(out),
            ])
            bg_png.unlink(missing_ok=True)
            raw = out.read_bytes()
            videos.append({
                "id": f"v-{i:02d}",
                "name": out.name,
                "path": out,
                "size": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "member": who,
            })
        for fp in face_pngs.values():
            fp.unlink(missing_ok=True)
    say(f"Media ready ({len(photos)} photos, {len(videos)} videos).")
    return photos, videos


class AlbumClient:
    def __init__(self, port: int):
        self.port = port
        self.cookie: str | None = None

    def ask(self, path: str, payload=None, *, headers: dict[str, str] | None = None, timeout: int = 120) -> tuple[int, bytes]:
        host = f"localhost:{self.port}"
        hdrs = {"Host": host, **({"Cookie": self.cookie} if self.cookie else {})}
        body = None
        if isinstance(payload, (bytes, bytearray)):
            body = bytes(payload)
        elif payload is not None:
            body = json.dumps(payload).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
            hdrs["Origin"] = f"http://{host}"
        if headers:
            hdrs.update(headers)
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)) as conn:
            conn.request("GET" if body is None else "POST", path, body=body, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            given = resp.headers.get_all("Set-Cookie")
            if given:
                jar = dict(p.split("=", 1) for p in (self.cookie or "").split("; ") if p)
                jar.update(line.split(";")[0].split("=", 1) for line in given)
                self.cookie = "; ".join(f"{k}={v}" for k, v in jar.items() if v)
            return resp.status, data

    def json(self, path: str, payload=None, *, headers: dict[str, str] | None = None, expect_status=(200,)):
        status, data = self.ask(path, payload, headers=headers)
        if status not in expect_status:
            raise RuntimeError(f"{path} returned {status}: {data[:300].decode('utf-8', 'replace')}")
        return json.loads(data)


class Monitors:
    """Background cgroup memory/OOM monitor and family web-browsing latency probe."""

    def __init__(self, container: str, port: int):
        self.container = container
        self.port = port
        self._cgroup_dir = None
        cid = run(["docker", "inspect", "--format", "{{.Id}}", container], check=False, timeout=10)
        if cid.returncode == 0 and cid.stdout.strip():
            self._cgroup_dir = bench_parts.find_host_cgroup(cid.stdout.strip())
        self.stop_event = threading.Event()
        self.peak_bytes = 0
        self.last_current_bytes = 0
        self.oom_kills = 0
        self.container_oom_killed = False
        self.cpu_usage_usec = 0
        self.latencies_ms: list[float] = []
        self.route_max_ms: dict[str, float] = {}
        self.errors_by_route: dict[str, int] = {}
        self.browse_errors = 0
        self._year_url: str | None = None
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self._threads = [
            threading.Thread(target=self._mem_loop, daemon=True),
            threading.Thread(target=self._browse_loop, daemon=True),
        ]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self.stop_event.set()
        for t in self._threads:
            t.join(timeout=10)
        self._sample_cgroup()

    def _sample_cgroup(self) -> None:
        ins = run(
            ["docker", "inspect", "--format", "{{.State.Running}} {{.State.OOMKilled}}", self.container],
            check=False, timeout=15,
        )
        if ins.returncode == 0:
            parts = ins.stdout.strip().split()
            if len(parts) >= 2 and parts[1].lower() == "true":
                self.container_oom_killed = True
            if parts and parts[0].lower() != "true":
                return
        if self._cgroup_dir is not None:
            data = bench_parts.read_host_cgroup(self._cgroup_dir)
        else:
            res = run(["docker", "exec", self.container, "python", "-c", CGROUP_PROBE], check=False, timeout=15)
            if res.returncode != 0 or not res.stdout.strip():
                return
            try:
                data = json.loads(res.stdout)
            except ValueError:
                return
        cur = parse_cgroup_int(data.get("current", ""))
        pk = parse_cgroup_int(data.get("peak", ""))
        if cur is not None:
            self.last_current_bytes = cur
            self.peak_bytes = max(self.peak_bytes, cur)
        if pk is not None:
            self.peak_bytes = max(self.peak_bytes, pk)
        events = parse_key_values(data.get("events", ""))
        self.oom_kills = max(self.oom_kills, events.get("oom_kill", 0))
        cpu = parse_key_values(data.get("cpu", ""))
        if "usage_usec" in cpu:
            self.cpu_usage_usec = cpu["usage_usec"]

    def _mem_loop(self) -> None:
        while not self.stop_event.is_set():
            self._sample_cgroup()
            self.stop_event.wait(1.0)

    def _browse_loop(self) -> None:
        idx = 0
        while not self.stop_event.is_set():
            routes = list(BROWSE_ROUTES)
            if self._year_url:
                routes.append(self._year_url)
            route = routes[idx % len(routes)]
            idx += 1
            t0 = time.monotonic()
            try:
                with contextlib.closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)) as conn:
                    conn.request("GET", route, headers={"Host": f"localhost:{self.port}"})
                    resp = conn.getresponse()
                    body = resp.read()
                dt_ms = (time.monotonic() - t0) * 1000.0
                if resp.status == 200:
                    self.latencies_ms.append(dt_ms)
                    self.route_max_ms[route] = max(self.route_max_ms.get(route, 0.0), dt_ms)
                    if route == "/api/library" and not self._year_url:
                        with contextlib.suppress(ValueError, KeyError, IndexError):
                            years = json.loads(body).get("years") or []
                            if years:
                                self._year_url = years[0]["url"]
                else:
                    self.browse_errors += 1
                    self.errors_by_route[route] = self.errors_by_route.get(route, 0) + 1
            except (OSError, http.client.HTTPException):
                self.browse_errors += 1
                self.errors_by_route[route] = self.errors_by_route.get(route, 0) + 1
            self.stop_event.wait(0.8)


def wait_album_open(container: str, client: AlbumClient, timeout_s: int = 1200) -> float:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        with contextlib.suppress(OSError, http.client.HTTPException):
            status, _ = client.ask("/api/health", timeout=10)
            if status == 200:
                return time.monotonic() - t0
        ins = run(["docker", "inspect", "--format", "{{.State.Status}}", container], check=False, timeout=15)
        if ins.returncode != 0 or ins.stdout.strip() in ("exited", "dead"):
            logs = run(["docker", "logs", "--tail", "80", container], check=False, timeout=15).stdout
            raise RuntimeError(f"Container {container} stopped before opening ({ins.stdout.strip()}):\n{logs}")
        time.sleep(2)
    raise RuntimeError(f"Container {container} did not open within {timeout_s}s")


def prepare_readers(image: str, readers_vol: str) -> None:
    """Download/precompute the approved readers once into a shared Docker volume before timed runs."""
    name = f"od-bench-prep-{secrets.token_hex(4)}"
    album_vol = f"od-bench-prep-album-{secrets.token_hex(4)}"
    backup_vol = f"od-bench-prep-backup-{secrets.token_hex(4)}"
    port = free_port()
    say(f"Preparing readers volume {readers_vol} (one-time download/precompute)...")
    try:
        run(["docker", "volume", "create", readers_vol])
        run(["docker", "volume", "create", album_vol])
        run(["docker", "volume", "create", backup_vol])
        run([
            "docker", "run", "-d", "--name", name,
            "-p", f"127.0.0.1:{port}:8770",
            "-v", f"{album_vol}:/data/album",
            "-v", f"{readers_vol}:/data/readers",
            "-v", f"{backup_vol}:/data/backup",
            image,
        ])
        dt = wait_album_open(name, AlbumClient(port), timeout_s=1500)
        say(f"Readers ready in {dt:.1f}s.")
    finally:
        run(["docker", "rm", "-f", name], check=False)
        run(["docker", "volume", "rm", "-f", album_vol, backup_vol], check=False)


def probe_work_status(container: str) -> dict:
    res = run(["docker", "exec", container, "python", "-c", WORK_STATUS_PROBE], check=False, timeout=20)
    if res.returncode != 0 or not res.stdout.strip():
        return {"ready": False}
    return json.loads(res.stdout)


def run_part1(image: str, readers_vol: str, memory: str, cpus: str,
              photos: list[dict], videos: list[dict], timeout_s: int) -> dict:
    """Run Part 1: first import of N named photos + M short videos inside Docker."""
    tag = secrets.token_hex(4)
    container = f"od-bench-p1-{memory}-{tag}"
    album_vol = f"od-bench-album-{tag}"
    backup_vol = f"od-bench-backup-{tag}"
    port = free_port()
    client = AlbumClient(port)
    say(f"=== Part 1 ({memory}, --cpus={cpus}): {len(photos)} photos + {len(videos)} videos ===")
    monitors: Monitors | None = None
    try:
        run(["docker", "volume", "create", album_vol])
        run(["docker", "volume", "create", backup_vol])
        run([
            "docker", "run", "-d", "--name", container,
            f"--cpus={cpus}", f"--memory={memory}", f"--memory-swap={memory}",
            "-p", f"127.0.0.1:{port}:8770",
            "-v", f"{album_vol}:/data/album",
            "-v", f"{readers_vol}:/data/readers",
            "-v", f"{backup_vol}:/data/backup",
            image,
        ])
        boot_s = wait_album_open(container, client, timeout_s=300)
        log_res = run(["docker", "logs", container])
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

        info = client.json("/api/import/info")
        max_batch = min(int(info.get("maxBatch", 100)), 50)
        video_info = info.get("video") or {}
        chunk_bytes = int(video_info.get("chunkBytes", 4 * 1024 * 1024))
        max_video_batch = int(video_info.get("maxBatch", 20))
        run_token = secrets.token_hex(16)

        monitors = Monitors(container, port)
        monitors.start()

        t0 = time.monotonic()
        t_first_visible: float | None = None
        t_photos_uploaded: float | None = None
        t_videos_uploaded: float | None = None
        t_all_photos_settled: float | None = None
        t_all_videos_settled: float | None = None

        # Send photos in batches (just like the Mac importer) and notice when the first photo appears.
        for batch_items in chunked(photos, max_batch):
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
            manifest = {"run": run_token, "photos": [{"id": p["id"], "members": [p["member"]]} for p in batch_items]}
            client.json(f"/api/import/batches/{bid}/queue", manifest, expect_status=(200, 202))
            if t_first_visible is None:
                lib = client.json("/api/library")
                if int(lib.get("totalPhotos", 0)) >= 1:
                    t_first_visible = time.monotonic() - t0
                    say(f"  First photo visible at {t_first_visible:.1f}s (during upload)")
        t_photos_uploaded = time.monotonic() - t0
        say(f"  All {len(photos)} photos uploaded and queued in {t_photos_uploaded:.1f}s")

        # Send the 10 short videos in video batches.
        for v_items in chunked(videos, max_video_batch):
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
            # Wait for video checksums to move from receiving -> queued before queuing the batch.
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
        t_videos_uploaded = time.monotonic() - t0
        say(f"  All {len(videos)} videos uploaded and queued at {t_videos_uploaded:.1f}s")

        # Poll until every photo, video, video face scan, and background processing job is finished.
        last_log = 0.0
        final_state: dict = {}
        while time.monotonic() - t0 < timeout_s:
            elapsed = time.monotonic() - t0
            if t_first_visible is None:
                with contextlib.suppress(Exception):
                    if int(client.json("/api/library").get("totalPhotos", 0)) >= 1:
                        t_first_visible = elapsed
                        say(f"  First photo visible at {t_first_visible:.1f}s")
            st = probe_work_status(container)
            final_state = st
            if st.get("ready"):
                if t_all_photos_settled is None and st["photos_total"] >= len(photos) and st["photos_active"] == 0:
                    t_all_photos_settled = elapsed
                    say(f"  All photos settled at {t_all_photos_settled:.1f}s (published={st['photos_published']}, held={st['photos_held']}, err={st['photos_error']})")
                if (t_all_videos_settled is None and st["videos_total"] >= len(videos)
                        and st["videos_active"] == 0 and st["videos_unread"] == 0):
                    t_all_videos_settled = elapsed
                    say(f"  All videos + video faces settled at {t_all_videos_settled:.1f}s (pub={st['videos_published']}, wait={st['videos_waiting']}, err={st['videos_error']})")
                done = (
                    st["photos_total"] >= len(photos)
                    and st["photos_active"] == 0
                    and st["batches_open"] == 0
                    and st["videos_total"] >= len(videos)
                    and st["videos_active"] == 0
                    and st["videos_unread"] == 0
                    and st["jobs_active"] == 0
                )
                if done:
                    break
            if elapsed - last_log >= 20:
                last_log = elapsed
                say(
                    f"  t={elapsed:.0f}s peak={monitors.peak_bytes / 1048576:.0f}MB "
                    f"oom={monitors.oom_kills} photos_active={st.get('photos_active')} "
                    f"videos_active={st.get('videos_active')} videos_unread={st.get('videos_unread')} "
                    f"jobs_active={st.get('jobs_active')}"
                )
            time.sleep(2.0)
        else:
            raise TimeoutError(f"Part 1 ({memory}) did not finish within {timeout_s}s; last state: {final_state}")

        t_all_done = time.monotonic() - t0
        monitors.stop()
        lib_final = client.json("/api/library")
        browse = summarize_latencies(monitors.latencies_ms, monitors.browse_errors)
        result = {
            "part": 1,
            "memory": memory,
            "cpus": cpus,
            "photos": len(photos),
            "videos": len(videos),
            "boot_s": round(boot_s, 1),
            "first_photo_visible_s": round(t_first_visible, 1) if t_first_visible is not None else None,
            "photos_uploaded_s": round(t_photos_uploaded, 1),
            "videos_uploaded_s": round(t_videos_uploaded, 1),
            "photos_settled_s": round(t_all_photos_settled, 1) if t_all_photos_settled is not None else None,
            "videos_settled_s": round(t_all_videos_settled, 1) if t_all_videos_settled is not None else None,
            "all_done_s": round(t_all_done, 1),
            "peak_memory_mb": round(monitors.peak_bytes / 1048576.0, 1),
            "oom_kills": monitors.oom_kills,
            "container_oom_killed": monitors.container_oom_killed,
            "cpu_seconds": round(monitors.cpu_usage_usec / 1_000_000.0, 1),
            "browse": browse,
            "route_max_ms": {k: round(v, 1) for k, v in sorted(monitors.route_max_ms.items())},
            "errors_by_route": dict(sorted(monitors.errors_by_route.items())),
            "library_total_photos": int(lib_final.get("totalPhotos", 0)),
            "db_state": final_state,
        }
        say(
            f"=== Part 1 ({memory}) DONE in {t_all_done:.1f}s | first visible={result['first_photo_visible_s']}s "
            f"| peak={result['peak_memory_mb']} MB | oom={result['oom_kills']} | max browse={browse['max_ms']} ms ==="
        )
        return result
    finally:
        if monitors is not None:
            monitors.stop()
        run(["docker", "rm", "-f", container], check=False)
        run(["docker", "volume", "rm", "-f", album_vol, backup_vol], check=False)


def format_markdown(results: list[dict], commit: str) -> str:
    return bench_parts.format_all_markdown(results, commit, PREVIEW_5_REF)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Weak home computer Docker benchmark for Preview 6.")
    ap.add_argument("--part", choices=("1", "2", "3", "4", "all"), default="1",
                    help="Benchmark part to run (1: first import, 2: upgrade second reading, 3: quiet evening, 4: mid-run restarts, all).")
    ap.add_argument("--memory", default="2g,1g", help="Comma-separated memory limits (default: 2g,1g).")
    ap.add_argument("--cpus", default="1", help="Docker --cpus limit (default: 1).")
    ap.add_argument("--photos", type=int, default=300, help="Number of invented photos (default: 300).")
    ap.add_argument("--base-photos", type=int, default=60, help="Published album photos for Part 2 browsing (default: 60).")
    ap.add_argument("--videos", type=int, default=10, help="Number of short invented videos (default: 10).")
    ap.add_argument("--video-seconds", type=int, default=8, help="Length of each synthetic video in seconds (default: 8).")
    ap.add_argument("--idle-minutes", type=int, default=30, help="Idle duration in minutes for Part 3 (default: 30).")
    ap.add_argument("--timeout", type=int, default=2400, help="Per-limit timeout in seconds (default: 2400).")
    ap.add_argument("--image", default="", help="Existing Docker image tag (builds from repo if omitted).")
    ap.add_argument("--out", type=Path, default=Path("weak-host-report"), help="Output directory for report.md and report.json.")
    args = ap.parse_args(argv)

    limits = [m.strip().lower() for m in args.memory.split(",") if m.strip()]
    if not limits:
        raise ValueError("Provide at least one memory limit")
    selected = ("1", "2", "3", "4") if args.part == "all" else (args.part,)
    need_base = any(p in ("2", "4") for p in selected)
    total_photos = args.photos + (args.base_photos if need_base else 0)
    commit = run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], check=False).stdout.strip() or "unknown"
    image = args.image or f"ourdays-weak-host:{commit}"
    built_image = not bool(args.image)
    readers_vol = f"od-bench-readers-{secrets.token_hex(4)}"

    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="od-weak-host-") as td:
        media_dir = Path(td) / "media"
        all_photos, videos = generate_media(media_dir, total_photos, args.videos, args.video_seconds)
        photos = all_photos[:args.photos]
        base_photos = all_photos[args.photos:args.photos + args.base_photos]
        if built_image:
            say(f"Building Docker image {image}...")
            run(["docker", "build", "-t", image, str(ROOT)], capture=False)
        results: list[dict] = []
        part2_template: tuple[str, dict] | None = None
        try:
            prepare_readers(image, readers_vol)
            if need_base:
                say("Preparing shared pre-upgrade volume for Part 2 / Part 4b...")
                part2_template = bench_parts.prepare_part2_template(
                    sys.modules[__name__], image, readers_vol, base_photos, photos, videos, args.timeout,
                )
            for mem in limits:
                if "1" in selected:
                    results.append(run_part1(image, readers_vol, mem, args.cpus, photos, videos, args.timeout))
                if "2" in selected:
                    results.append(bench_parts.run_part2(
                        sys.modules[__name__], image, readers_vol, mem, args.cpus,
                        base_photos, photos, videos, args.timeout, template=part2_template,
                    ))
                if "3" in selected:
                    results.append(bench_parts.run_part3(
                        sys.modules[__name__], image, readers_vol, mem, args.cpus,
                        photos[:min(30, len(photos))], videos[:min(2, len(videos))], args.idle_minutes, args.timeout,
                    ))
                if "4" in selected:
                    results.append(bench_parts.run_part4a(
                        sys.modules[__name__], image, readers_vol, mem, args.cpus,
                        photos, videos, args.timeout,
                    ))
                    results.append(bench_parts.run_part2(
                        sys.modules[__name__], image, readers_vol, mem, args.cpus,
                        base_photos, photos, videos, args.timeout, restart_mid=True, template=part2_template,
                    ))
        finally:
            if part2_template is not None:
                run(["docker", "volume", "rm", "-f", part2_template[0]], check=False)
            run(["docker", "volume", "rm", "-f", readers_vol], check=False)
            if built_image:
                run(["docker", "image", "rm", "-f", image], check=False)

    md = format_markdown(results, commit)
    (args.out / "report.md").write_text(md, encoding="utf-8")
    (args.out / "report.json").write_text(json.dumps({"commit": commit, "results": results}, indent=2), encoding="utf-8")
    print("\n" + md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
