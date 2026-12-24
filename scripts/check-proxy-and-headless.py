#!/usr/bin/env python3
"""Run the nginx, Caddy and headless-Linux instructions from docs/parts/album-service.md on a clean Linux host.

    sudo <venv-python> -B scripts/check-proxy-and-headless.py --proxies
    sudo python3 -B scripts/check-proxy-and-headless.py --headless

Extracts the nginx and Caddy configuration blocks directly from docs/parts/album-service.md so the
documented examples and the live check cannot drift apart. Uses made-up data and disposable accounts only.
"""
import argparse
import contextlib
import http.client
import io
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/parts/album-service.md"
HOST = "photos.home.test"
LAN_IP = ".".join(("10", "254", "0", "2"))
LAN_SUBNET = ".".join(("10", "254", "0", "0")) + "/24"
OUTSIDE_IP = "203.0.113.9"
HEADLESS_USER = "ourdays-headless-check"


class Failed(Exception):
    pass


def expect(ok, message):
    if not ok:
        raise Failed(message)


def say(text):
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def extract_block(doc_path, language):
    text = doc_path.read_text(encoding="utf-8")
    match = re.search(rf"```{re.escape(language)}\n(.*?)\n```", text, re.S)
    if not match:
        raise Failed(f"Missing ```{language} example block in {doc_path}")
    return match.group(1)


def render_nginx(doc_path, *, host, cert, key, lan_subnet, https_port=443, backend_port=8770, only=None):
    """`only`: listen at this address alone. GitHub's machines sometimes use 443 at another one themselves."""
    block = extract_block(doc_path, "nginx")
    for needle in ("photos.example.org", "/path/to/fullchain.pem", "/path/to/privkey.pem", "<YOUR-LAN-SUBNET>"):
        expect(needle in block, f"nginx block in {doc_path} is missing placeholder {needle}")
    rendered = (block
                .replace("photos.example.org", host)
                .replace("/path/to/fullchain.pem", str(cert))
                .replace("/path/to/privkey.pem", str(key))
                .replace("<YOUR-LAN-SUBNET>", lan_subnet))
    if https_port != 443:
        rendered = rendered.replace("listen 443 ssl;", f"listen {https_port} ssl;")
        rendered = rendered.replace("listen [::]:443 ssl;", f"listen [::]:{https_port} ssl;")
    if only:
        for line in (f"listen {https_port} ssl;", f"listen [::]:{https_port} ssl;"):
            expect(line in rendered, f"nginx block in {doc_path} is missing {line}")
        rendered = rendered.replace(f"listen {https_port} ssl;", f"listen {only}:{https_port} ssl;")
        rendered = rendered.replace(f"listen [::]:{https_port} ssl;", "")
    if backend_port != 8770:
        rendered = rendered.replace("127.0.0.1:8770", f"127.0.0.1:{backend_port}")
    return rendered


def render_caddy(doc_path, *, host, cert, key, https_port=443, backend_port=8770, only=None):
    block = extract_block(doc_path, "caddy")
    for needle in ("photos.example.org", "/path/to/fullchain.pem", "/path/to/privkey.pem"):
        expect(needle in block, f"Caddy block in {doc_path} is missing placeholder {needle}")
    site = host if https_port == 443 else f"{host}:{https_port}"
    rendered = (block
                .replace("photos.example.org", site)
                .replace("/path/to/fullchain.pem", str(cert))
                .replace("/path/to/privkey.pem", str(key)))
    if backend_port != 8770:
        rendered = rendered.replace("127.0.0.1:8770", f"127.0.0.1:{backend_port}")
    bind = f"    default_bind {only}\n" if only else ""
    return "{\n    admin off\n" + bind + "}\n\n" + rendered + "\n"


def make_test_certs(folder, host):
    """Create a disposable CA and leaf certificate with SAN for `host`."""
    ca_key, ca_crt = folder / "ca.key", folder / "ca.crt"
    srv_key, srv_csr, srv_crt = folder / "privkey.pem", folder / "server.csr", folder / "server.crt"
    fullchain = folder / "fullchain.pem"
    ext = folder / "ext.cnf"
    ext.write_text(
        f"basicConstraints=CA:FALSE\n"
        f"keyUsage=critical,digitalSignature,keyEncipherment\n"
        f"extendedKeyUsage=serverAuth\n"
        f"subjectAltName=DNS:{host}\n",
        encoding="utf-8",
    )
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                    "-subj", "/CN=OurDays Test CA",
                    "-addext", "basicConstraints=critical,CA:TRUE",
                    "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                    "-keyout", str(ca_key), "-out", str(ca_crt)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-nodes",
                    "-subj", f"/CN={host}", "-keyout", str(srv_key), "-out", str(srv_csr)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    subprocess.run(["openssl", "x509", "-req", "-in", str(srv_csr), "-CA", str(ca_crt), "-CAkey", str(ca_key),
                    "-CAcreateserial", "-out", str(srv_crt), "-days", "2", "-extfile", str(ext)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    fullchain.write_bytes(srv_crt.read_bytes() + ca_crt.read_bytes())
    # Disposable test keys must be readable by nginx/caddy worker accounts on the runner.
    for path in (folder, ca_crt, fullchain, srv_key):
        os.chmod(path, 0o755 if path.is_dir() else 0o644)
    return ca_crt, fullchain, srv_key


@contextlib.contextmanager
def loopback_addresses(*cidrs):
    added = []
    try:
        for cidr in cidrs:
            res = subprocess.run(["ip", "address", "add", cidr, "dev", "lo"], capture_output=True, text=True)
            if res.returncode == 0:
                added.append(cidr)
            elif "File exists" not in res.stderr:
                raise Failed(f"ip address add {cidr} failed: {res.stderr.strip()}")
        yield
    finally:
        for cidr in added:
            subprocess.run(["ip", "address", "del", cidr, "dev", "lo"], capture_output=True)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to `connect_ip:port` from `source_address` while validating TLS for `server_hostname`."""

    def __init__(self, connect_ip, port, *, server_hostname, context, source_address=None, timeout=30):
        super().__init__(connect_ip, port, timeout=timeout, context=context, source_address=source_address)
        self._sni = server_hostname

    def connect(self):
        sock = socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(sock, server_hostname=self._sni)


def https_request(connect_ip, port, method, path, *, host, tls, source_ip=None, body=None, headers=None, timeout=30):
    hdrs = {"Host": host, **(headers or {})}
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    conn = PinnedHTTPSConnection(connect_ip, port, server_hostname=host, context=tls,
                                 source_address=(source_ip, 0) if source_ip else None, timeout=timeout)
    with contextlib.closing(conn):
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        return resp.status, resp.headers, resp.read()


def wait_for_port(ip, port, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with contextlib.closing(socket.socket()) as sock:
            if sock.connect_ex((ip, port)) == 0:
                return
        time.sleep(0.2)
    # Something else may use the port. Say what.
    if shutil.which("ss"):
        subprocess.run(["ss", "-ltnp", f"sport = :{port}"], check=False)
    raise Failed(f"{ip}:{port} did not start listening within {timeout}s")


def make_invented_jpegs(seed):
    """Return (small_jpeg, large_jpeg > 4 MiB) with distinct pixels and dates per `seed`."""
    from PIL import Image, ImageDraw
    sys.path.insert(0, str(ROOT / "album"))
    import local_album

    small_im = Image.new("RGB", (640, 480), (60 + seed * 35, 140, 210 - seed * 35))
    draw = ImageDraw.Draw(small_im)
    draw.ellipse((100 + seed * 40, 80, 480 + seed * 20, 390), fill=(210 - seed * 25, 120 + seed * 30, 70))
    small = local_album.jpeg(small_im, f"2024-0{5 + seed}-15T10:20:00", None)

    # Random RGB noise does not compress well, producing a ~5-7 MiB JPEG (well above nginx's 1 MiB default).
    w, h = 2000, 1400
    large_im = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
    out = io.BytesIO()
    exif = Image.Exif()
    exif[36867] = f"2024-0{6 + seed}-20 14:30:00"
    large_im.save(out, "JPEG", quality=96, subsampling=0, exif=exif.tobytes())
    large = out.getvalue()
    expect(len(large) > 4 * 1024 * 1024, f"Large test JPEG was only {len(large)} bytes")
    return small, large


def start_real_album(folder, host, port):
    """Start real home_album.py behind --proxy-url in-process, recording every peer & forwarded header."""
    sys.path.insert(0, str(ROOT / "album"))
    import home_album
    from hosting import shared_edits

    family = ROOT / "album/fixtures/lantern-bay-family.json"
    server, facts = home_album.build(
        folder, family, port=port, proxy_url=f"https://{host}",
        document_check=lambda path: {"suspected": False, "reason": ""},
    )
    password = "made-up-proxy-password-" + secrets.token_hex(6)
    with server.store.connect() as db:
        db.execute("INSERT INTO admins VALUES(?,?,?,?,?)",
                   ("demo", "Demo", shared_edits.hash_password(password, rounds=100000),
                    shared_edits.now(), shared_edits.now()))

    seen = []
    seen_lock = threading.Lock()
    base_cls = server.RequestHandlerClass

    class RecordingHandler(base_cls):
        def allowed(self):
            with seen_lock:
                seen.append({
                    "path": self.path,
                    "peer": self.client_address[0],
                    "xff": list(self.headers.get_all("X-Forwarded-For", [])),
                    "xri": list(self.headers.get_all("X-Real-IP", [])),
                })
            return super().allowed()

    server.RequestHandlerClass = RecordingHandler
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    return server, thread, password, seen, seen_lock


def verify_through_proxy(proxy_name, *, host, port, tls, password, seen, seen_lock, small_jpg, large_jpg, tag):
    say(f"[{proxy_name}] Checking pages, caller IP overwrite, admin sign-in, import contract, large photo, outside refusal")
    origin = f"https://{host}"

    # 1. Pages & spoofed X-Forwarded-For from a home client (LAN_IP): proxy must overwrite with LAN_IP.
    with seen_lock:
        seen.clear()
    spoof = {"X-Forwarded-For": OUTSIDE_IP, "X-Real-IP": OUTSIDE_IP, "Forwarded": f"for={OUTSIDE_IP}"}
    for page in ("/", "/uk.html", "/admin.html", "/upload.html", "/tv.html", "/api/health"):
        st, _, body = https_request(LAN_IP, port, "GET", page, host=host, tls=tls, source_ip=LAN_IP, headers=spoof)
        expect(st == 200 and len(body) > 0, f"[{proxy_name}] GET {page} returned {st}")
    with seen_lock:
        records = list(seen)
    expect(len(records) >= 6, f"[{proxy_name}] expected >= 6 recorded backend requests, got {len(records)}")
    for rec in records:
        expect(rec["peer"] == "127.0.0.1", f"[{proxy_name}] backend peer was {rec['peer']}, expected 127.0.0.1")
        expect(rec["xff"] == [LAN_IP], f"[{proxy_name}] album saw X-Forwarded-For={rec['xff']}, expected [{LAN_IP}] (not web server 127.0.0.1)")
    say(f"[{proxy_name}] Pages OK; album saw caller IP {LAN_IP} (not 127.0.0.1) even with spoofed X-Forwarded-For")

    # 2. Admin sign-in over HTTPS + session + readiness check.
    st, hdrs, body = https_request(LAN_IP, port, "POST", "/api/admin/login", host=host, tls=tls, source_ip=LAN_IP,
                                   body={"name": "Demo", "password": password}, headers={"Origin": origin})
    expect(st == 200, f"[{proxy_name}] admin login failed: {st} {body[:200]}")
    set_cookies = hdrs.get_all("Set-Cookie") or []
    expect(any("; Secure" in c for c in set_cookies), f"[{proxy_name}] missing Secure cookie attribute: {set_cookies}")
    cookie = "; ".join(c.split(";", 1)[0] for c in set_cookies)
    st, _, sess = https_request(LAN_IP, port, "GET", "/api/admin/session", host=host, tls=tls, source_ip=LAN_IP,
                                headers={"Cookie": cookie})
    expect(st == 200 and json.loads(sess).get("authenticated") is True, f"[{proxy_name}] admin session failed: {st} {sess}")
    st, _, ready_raw = https_request(LAN_IP, port, "GET", "/api/admin/ready", host=host, tls=tls, source_ip=LAN_IP,
                                     headers={"Cookie": cookie})
    ready = {p["id"]: p["state"] for p in json.loads(ready_raw)["points"]}
    expect(st == 200 and ready.get("secure") == "done", f"[{proxy_name}] admin ready secure={ready.get('secure')}")
    say(f"[{proxy_name}] Admin sign-in OK (Secure cookies, secure=done)")

    # 3. Import contract v2: send an ordinary photo + a >4 MiB large photo, finish batch, load a picture.
    st, _, info_raw = https_request(LAN_IP, port, "GET", "/api/import/info", host=host, tls=tls, source_ip=LAN_IP)
    info = json.loads(info_raw)
    expect(st == 200 and info.get("contract") == 2 and info.get("members"), f"[{proxy_name}] import info failed: {st}")
    member_id = info["members"][0]["id"]

    st, _, batch_raw = https_request(LAN_IP, port, "POST", "/api/import/batches", host=host, tls=tls, source_ip=LAN_IP,
                                     body={"source": "proxy-check", "library": f"lib-{tag}"}, headers={"Origin": origin})
    expect(st in (200, 201), f"[{proxy_name}] create batch failed: {st} {batch_raw[:200]}")
    batch_id = json.loads(batch_raw)["id"]

    uploads = [(f"{tag}-small", small_jpg), (f"{tag}-large", large_jpg)]
    for upload_id, jpeg_bytes in uploads:
        st, _, up_raw = https_request(
            LAN_IP, port, "POST", f"/api/uploads/batches/{batch_id}/files", host=host, tls=tls, source_ip=LAN_IP,
            body=jpeg_bytes, timeout=60,
            headers={"Origin": origin, "Content-Type": "application/octet-stream",
                     "X-Upload-Id": upload_id, "X-File-Name": f"{upload_id}.jpg",
                     "X-Source-Id": f"{upload_id}/L0/001", "X-Source-Rev": "2024-06-15T10:20:00Z"},
        )
        expect(st == 202, f"[{proxy_name}] upload {upload_id} ({len(jpeg_bytes)} B) returned {st}: {up_raw[:200]}")

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        st, _, state_raw = https_request(LAN_IP, port, "GET", f"/api/uploads/batches/{batch_id}", host=host, tls=tls, source_ip=LAN_IP)
        expect(st == 200, f"[{proxy_name}] batch poll returned {st}")
        files = json.loads(state_raw)["files"]
        if len(files) == 2 and all(f["status"] not in ("queued", "processing") for f in files):
            break
        time.sleep(0.25)
    else:
        raise Failed(f"[{proxy_name}] upload worker did not finish batch {batch_id} in time")

    finish_body = {"photos": [{"id": uid, "members": [member_id], "pet": False} for uid, _ in uploads]}
    st, _, fin_raw = https_request(LAN_IP, port, "POST", f"/api/import/batches/{batch_id}/finish",
                                   host=host, tls=tls, source_ip=LAN_IP, body=finish_body, headers={"Origin": origin})
    fin = json.loads(fin_raw)
    expect(st == 200 and fin.get("added") == 2, f"[{proxy_name}] import finish failed: {st} {fin}")

    st, _, lib_raw = https_request(LAN_IP, port, "GET", "/api/library", host=host, tls=tls, source_ip=LAN_IP)
    lib = json.loads(lib_raw)
    expect(st == 200 and lib["totalPhotos"] >= 2, f"[{proxy_name}] library missing uploaded photos: {lib}")
    year_url = lib["years"][0]["url"]
    st, _, yr_raw = https_request(LAN_IP, port, "GET", year_url, host=host, tls=tls, source_ip=LAN_IP)
    photo_url = json.loads(yr_raw)["events"][0]["photos"][0]["preview"]
    st, _, pic = https_request(LAN_IP, port, "GET", photo_url, host=host, tls=tls, source_ip=LAN_IP)
    expect(st == 200 and pic.startswith(b"\xff\xd8"), f"[{proxy_name}] picture {photo_url} returned {st} ({len(pic)} B)")
    say(f"[{proxy_name}] Import contract + large photo ({len(large_jpg) / (1024 * 1024):.1f} MiB) + picture load OK")

    # 4. Outside caller (OUTSIDE_IP) must be refused, both plain and with spoofed X-Forwarded-For: 127.0.0.1.
    with seen_lock:
        seen.clear()
    for label, hdrs in (("plain", {}),
                        ("spoofed XFF", {"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1", "Forwarded": "for=127.0.0.1"})):
        for target in ("/", "/api/admin/session"):
            try:
                st, _, _ = https_request(OUTSIDE_IP, port, "GET", target, host=host, tls=tls, source_ip=OUTSIDE_IP, headers=hdrs)
            except (OSError, http.client.HTTPException):
                # Caddy's `abort @outside` drops the connection without an HTTP response.
                continue
            expect(st == 403, f"[{proxy_name}] outside caller ({label}) on {target} got {st}, expected 403 or abort")
    with seen_lock:
        leaked = list(seen)
    expect(not leaked, f"[{proxy_name}] outside caller reached the album backend: {leaked}")
    say(f"[{proxy_name}] Outside caller ({OUTSIDE_IP}) refused (plain and spoofed X-Forwarded-For); 0 requests reached backend")


def run_proxies():
    expect(sys.platform.startswith("linux"), "Proxy check is for Linux")
    expect(shutil.which("nginx"), "nginx is not installed")
    expect(shutil.which("caddy"), "caddy is not installed")

    with tempfile.TemporaryDirectory(prefix="ourdays-proxy-") as tmp_str:
        tmp = Path(tmp_str)
        os.chmod(tmp, 0o755)
        ca_crt, fullchain, privkey = make_test_certs(tmp, HOST)
        tls = ssl.create_default_context(cafile=str(ca_crt))
        ng_small, ng_large = make_invented_jpegs(1)
        cd_small, cd_large = make_invented_jpegs(2)

        album_dir = tmp / "album"
        server, thread, password, seen, seen_lock = start_real_album(album_dir, HOST, 8770)
        try:
            with loopback_addresses(f"{LAN_IP}/32", f"{OUTSIDE_IP}/32"):
                # --- nginx ---
                for sub in ("nginx-body", "nginx-proxy"):
                    d = tmp / sub
                    d.mkdir()
                    os.chmod(d, 0o777)
                site_conf = tmp / "ourdays-site.conf"
                site_conf.write_text(render_nginx(DOC, host=HOST, cert=fullchain, key=privkey, lan_subnet=LAN_SUBNET, only=LAN_IP), encoding="utf-8")
                nginx_conf = tmp / "nginx.conf"
                nginx_conf.write_text(
                    f"user root;\n"
                    f"pid {tmp / 'nginx.pid'};\n"
                    f"events {{}}\n"
                    f"http {{\n"
                    f"    access_log {tmp / 'nginx-access.log'};\n"
                    f"    error_log {tmp / 'nginx-error.log'};\n"
                    f"    client_body_temp_path {tmp / 'nginx-body'};\n"
                    f"    proxy_temp_path {tmp / 'nginx-proxy'};\n"
                    f"    include {site_conf};\n"
                    f"}}\n",
                    encoding="utf-8",
                )
                subprocess.run(["nginx", "-t", "-c", str(nginx_conf)], check=True)
                proc = subprocess.Popen(["nginx", "-c", str(nginx_conf), "-g", "daemon off;"])
                try:
                    wait_for_port(LAN_IP, 443)
                    verify_through_proxy("nginx", host=HOST, port=443, tls=tls, password=password,
                                         seen=seen, seen_lock=seen_lock, small_jpg=ng_small, large_jpg=ng_large, tag="ng")
                finally:
                    proc.terminate()
                    proc.wait(timeout=15)

                # --- Caddy ---
                caddyfile = tmp / "Caddyfile"
                caddyfile.write_text(render_caddy(DOC, host=HOST, cert=fullchain, key=privkey, only=LAN_IP), encoding="utf-8")
                subprocess.run(["caddy", "validate", "--config", str(caddyfile), "--adapter", "caddyfile"], check=True)
                proc = subprocess.Popen(["caddy", "run", "--config", str(caddyfile), "--adapter", "caddyfile"])
                try:
                    wait_for_port(LAN_IP, 443)
                    verify_through_proxy("Caddy", host=HOST, port=443, tls=tls, password=password,
                                         seen=seen, seen_lock=seen_lock, small_jpg=cd_small, large_jpg=cd_large, tag="cd")
                finally:
                    proc.terminate()
                    proc.wait(timeout=15)
        finally:
            server.backup.stop.set()
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join(timeout=10)
    say("Both nginx and Caddy examples passed every check.")


def run_as_user(user, home, command, *, cwd=None, stdin_text=None, extra_env=None, timeout=240):
    """Run `command` as `user` with a clean headless environment (no XDG_RUNTIME_DIR or DBUS)."""
    env = {
        "HOME": str(home),
        "USER": user,
        "LOGNAME": user,
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LANG": "C.UTF-8",
        **(extra_env or {}),
    }
    full = ["sudo", "-u", user, "env", "-i", *(f"{k}={v}" for k, v in env.items()), *command]
    res = subprocess.run(full, cwd=cwd, input=stdin_text, text=True, capture_output=True, timeout=timeout)
    if res.returncode != 0:
        raise Failed(f"Command as {user} failed ({res.returncode}): {' '.join(command)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return res


def dir_size_bytes(path):
    """Total regular-file bytes under `path` (0 when missing); ignores symlinks."""
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path, followlinks=False):
        for name in files:
            entry = Path(root) / name
            if not entry.is_symlink():
                with contextlib.suppress(OSError):
                    total += entry.stat().st_size
    return total


def format_mib(num_bytes):
    return f"{num_bytes / (1024 * 1024):.1f} MiB ({num_bytes:,} bytes)"


def run_headless(*, with_readers=False):
    """Follow docs/parts/album-service.md#dedicated-headless-linux-account step by step on Linux."""
    expect(sys.platform.startswith("linux") and os.geteuid() == 0, "Run --headless as root (sudo) on Linux")
    user = HEADLESS_USER
    subprocess.run(["userdel", "-r", user], capture_output=True)
    subprocess.run(["useradd", "-m", "-s", "/bin/bash", user], check=True)
    info = pwd.getpwnam(user)
    home = Path(info.pw_dir)
    checkout = home / "OurDays"
    password = "made-up-headless-pass-" + secrets.token_hex(6)

    try:
        say(f"[headless] Step 1: Created regular account {user} (uid {info.pw_uid}); cloning checkout")
        subprocess.run(["git", "clone", "--no-hardlinks", str(ROOT), str(checkout)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["chown", "-R", f"{user}:{user}", str(checkout)], check=True)

        say(f"[headless] Step 2: Enabling linger for {user} and waiting for /run/user/{info.pw_uid}/bus")
        subprocess.run(["loginctl", "enable-linger", user], check=True)
        bus = Path(f"/run/user/{info.pw_uid}/bus")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not bus.is_socket():
            time.sleep(0.25)
        expect(bus.is_socket(), f"User service manager socket {bus} did not appear after loginctl enable-linger")

        with contextlib.closing(socket.socket()) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        cli = ["/usr/bin/python3", "-B", str(checkout / "scripts/album-service.py")]
        install_cmd = [*cli, "install", "--boot"]
        if not with_readers:
            install_cmd.append("--manual-readers")
        install_cmd += ["--port", str(port), "--admin", "Demo", "--password-stdin",
                        "--family", str(checkout / "album/fixtures/lantern-bay-family.json")]
        mode_note = "with real readers" if with_readers else "with --manual-readers"
        say(f"[headless] Step 3: Running album-service.py install --boot ({mode_note}) on port {port} with piped password (no XDG_RUNTIME_DIR in env)")
        install_begun = time.monotonic()
        run_as_user(
            user, home, install_cmd,
            cwd=checkout, stdin_text=password + "\n", timeout=900 if with_readers else 300,
        )
        install_elapsed = time.monotonic() - install_begun
        if with_readers:
            readers_dir = home / ".ourdays-readers"
            downloads_dir = readers_dir / "downloads"
            service_dir = home / ".ourdays-service"
            album_dir = home / "OurDaysAlbum"
            downloads_total = dir_size_bytes(downloads_dir)
            wheels_bytes = sum(dir_size_bytes(p) for p in downloads_dir.iterdir() if p.is_dir()) if downloads_dir.is_dir() else 0
            models_bytes = downloads_total - wheels_bytes
            readers_total = dir_size_bytes(readers_dir)
            service_total = dir_size_bytes(service_dir)
            album_total = dir_size_bytes(album_dir)
            used_total = readers_total + service_total + album_total
            say(f"[headless] Readers install time: {install_elapsed:.1f} s")
            say(f"[headless] Readers download total: {format_mib(downloads_total)} "
                f"(models {format_mib(models_bytes)}, Python wheels {format_mib(wheels_bytes)})")
            say(f"[headless] Space used: {format_mib(used_total)} total "
                f"(~/.ourdays-readers {format_mib(readers_total)}, "
                f"~/.ourdays-service {format_mib(service_total)}, "
                f"~/OurDaysAlbum {format_mib(album_total)})")

        def check_http_and_login(cookie=None):
            for path in ("/api/health", "/", "/tv.html"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                with contextlib.closing(conn):
                    conn.request("GET", path)
                    r = conn.getresponse()
                    expect(r.status == 200 and len(r.read()) > 0, f"[headless] GET {path} returned {r.status}")
            if cookie is None:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                with contextlib.closing(conn):
                    conn.request("POST", "/api/admin/login",
                                 body=json.dumps({"name": "Demo", "password": password}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
                    r = conn.getresponse()
                    body = r.read()
                    expect(r.status == 200, f"[headless] admin login returned {r.status}: {body}")
                    return "; ".join(c.split(";", 1)[0] for c in (r.headers.get_all("Set-Cookie") or []))
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            with contextlib.closing(conn):
                conn.request("GET", "/api/admin/session", headers={"Cookie": cookie})
                r = conn.getresponse()
                sess = json.loads(r.read())
                expect(r.status == 200 and sess.get("authenticated") is True and sess.get("name") == "Demo",
                       f"[headless] session after restart failed: {r.status} {sess}")
                return cookie

        run_as_user(user, home, [*cli, "status"], cwd=checkout, timeout=30)
        cookie = check_http_and_login()
        if with_readers:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            with contextlib.closing(conn):
                conn.request("GET", "/api/admin/ready", headers={"Cookie": cookie})
                r = conn.getresponse()
                ready = json.loads(r.read())
                expect(r.status == 200, f"[headless] /api/admin/ready returned {r.status}")
            points = {p["id"]: p["state"] for p in ready.get("points", [])}
            for name in ("privacy", "faces"):
                expect(points.get(name) == "done", f"[headless] reader {name!r} is {points.get(name)!r}, expected 'done'")
            say(f"[headless] Reader readiness: privacy={points.get('privacy')}, faces={points.get('faces')}, documents={points.get('documents')}")
        say("[headless] Fresh boot-mode install answered and accepted piped admin password")

        # Restart via systemd --user and confirm the album answers again (and sign-in persists).
        bus_env = {"XDG_RUNTIME_DIR": f"/run/user/{info.pw_uid}",
                   "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{info.pw_uid}/bus"}
        run_as_user(user, home, ["systemctl", "--user", "restart", "ourdays.service"], extra_env=bus_env, timeout=30)
        wait_for_port("127.0.0.1", port, timeout=30)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                run_as_user(user, home, [*cli, "status"], cwd=checkout, timeout=20)
                break
            except Failed:
                time.sleep(0.5)
        else:
            raise Failed("[headless] album-service.py status did not pass after systemctl --user restart")
        check_http_and_login(cookie)
        say("[headless] Service answered again after systemctl --user restart (persistent sign-in intact)")
    finally:
        with contextlib.suppress(Exception):
            run_as_user(user, home, ["/usr/bin/python3", "-B", str(checkout / "scripts/album-service.py"), "remove"],
                        cwd=checkout, timeout=60)
        subprocess.run(["loginctl", "disable-linger", user], capture_output=True)
        subprocess.run(["userdel", "-r", user], capture_output=True)
    say("Headless Linux account check passed.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify documented nginx, Caddy, and headless Linux account steps.")
    parser.add_argument("--proxies", action="store_true", help="run the nginx and Caddy examples from docs/parts/album-service.md")
    parser.add_argument("--headless", action="store_true", help="run the dedicated headless Linux account steps")
    parser.add_argument("--with-readers", action="store_true",
                        help="with --headless: install the real recognition readers instead of --manual-readers and report time, download, and space used")
    args = parser.parse_args(argv)
    if not (args.proxies or args.headless):
        parser.error("Choose --proxies, --headless, or both")
    if args.with_readers and not args.headless:
        parser.error("--with-readers requires --headless")
    if args.proxies:
        run_proxies()
    if args.headless:
        run_headless(with_readers=args.with_readers)


if __name__ == "__main__":
    try:
        main()
    except Failed as exc:
        sys.exit(f"FAILED: {exc}")
