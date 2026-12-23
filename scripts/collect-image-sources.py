#!/usr/bin/env python3
"""Verify and collect Corresponding Source for built Our Days Docker images.

    python3 scripts/collect-image-sources.py check IMAGE [--manifest OUT.json] [--export-notices OUT.tar.gz] [--offline]
    python3 scripts/collect-image-sources.py collect --manifest M1.json [--manifest M2.json ...] --out-dir DIR \\
        [--notices N1.tar.gz ...] --version VER --revision SHA --created ISO [--repo-root DIR]

Standard library only. `check` reads packages strictly from the built image (never from today's
Debian binary index), verifies every Debian package has a source package and copyright file,
verifies every Python package has licence files and a PyPI sdist, verifies every wheel-bundled
shared library against the reviewed allowlist, and checks pillow-heif's build_libs.py URLs.
`collect` downloads and SHA-256-verifies all sources for the merged manifests and stages a
multi-layer FROM-scratch source image context (Debian, Python, Our Days/notices in separate layers).
"""
import argparse
import concurrent.futures
import hashlib
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REQUIRED_COMMON_LICENSES = ("GPL-2", "GPL-3", "LGPL-2.1", "LGPL-3", "MPL-2.0", "Apache-2.0", "CC-BY-4.0")
REQUIRED_OURDAYS_FILES = ("/opt/ourdays/LICENSE", "/opt/ourdays/THIRD-PARTY-NOTICES.md")
DEBIAN_MIRRORS = (
    ("https://deb.debian.org/debian", "dists/{codename}/main/source/Sources.xz"),
    ("https://deb.debian.org/debian", "dists/{codename}-updates/main/source/Sources.xz"),
    ("https://deb.debian.org/debian-security", "dists/{codename}-security/main/source/Sources.xz"),
)
USER_AGENT = "OurDays-SourceCollector/1.0 (+https://github.com/nixvvk/OurDays)"

# Explicit reviewed allowlist for PyPI binary wheels that bundle native shared libraries (*.libs/*.so*).
# Any new wheel with bundled *.so* libraries or any version bump must be reviewed and updated here.
REVIEWED_WHEEL_LIBS = {
    ("pillow", "13.0.0"): {
        "libs": (
            "libXau", "libavif", "libbrotlicommon", "libbrotlidec", "libfreetype", "libharfbuzz",
            "libjpeg", "liblcms2", "liblzma", "libopenjp2", "libpng16", "libsharpyuv", "libtiff",
            "libwebp", "libwebpdemux", "libwebpmux", "libxcb", "libzstd",
        ),
        "build_libs_member": None,
        "extra_archives": (),
    },
    ("pillow-heif", "1.9.0"): {
        "libs": ("libde265", "libheif", "libx265"),
        "build_libs_member": "libheif/build_libs.py",
        "bundled_notice_tokens": ("v1.23.7", "v1.1.3", "4.3"),
        "extra_archives": (
            {
                "name": "libheif",
                "var": "LIBHEIF_URL",
                "version": "1.23.7",
                "license": "LGPL-3.0-or-later",
                "filename": "libheif-1.23.7.tar.gz",
                "url": "https://github.com/strukturag/libheif/releases/download/v1.23.7/libheif-1.23.7.tar.gz",
                "sha256": "f7483e818503ea6224c8863e4a56ac02c7089021a98472c811c12aa19faf2475",
            },
            {
                "name": "libde265",
                "var": "LIBDE265_URL",
                "version": "1.1.3",
                "license": "LGPL-3.0-or-later",
                "filename": "libde265-1.1.3.tar.gz",
                "url": "https://github.com/strukturag/libde265/releases/download/v1.1.3/libde265-1.1.3.tar.gz",
                "sha256": "554228bd17788c99a7e63b37ab5634722190e6e2bf60c1dcb01cef328e133905",
            },
            {
                "name": "x265",
                "var": "LIBX265_URL",
                "version": "4.3",
                "license": "GPL-2.0-or-later",
                "filename": "x265_4.3.tar.gz",
                "url": "https://github.com/Multicorewareinc/x265/releases/download/4.3/x265_4.3.tar.gz",
                "sha256": "83c53e4c8bbb8f1e33ed59e10a7d621d1d7801ca853910c3eb41f038b8ffb121",
            },
        ),
    },
}

INSIDE_INVENTORY = """
import importlib.metadata as md, json, platform, subprocess, sysconfig
from pathlib import Path

os_release = {}
if Path('/etc/os-release').is_file():
    for line in Path('/etc/os-release').read_text(encoding='utf-8').splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            os_release[k.strip()] = v.strip().strip('"')

fmt = '${db:Status-Abbrev}\\t${Package}\\t${Architecture}\\t${Version}\\t${source:Package}\\t${source:Version}\\t${Built-Using}\\t${Static-Built-Using}\\n'
rows = subprocess.check_output(['dpkg-query', '-W', f'-f={fmt}'], text=True).splitlines()
debian = []
for row in rows:
    parts = row.split('\\t')
    if len(parts) != 8:
        continue
    status, pkg, arch, ver, src_pkg, src_ver, built_using, static_built_using = [p.strip() for p in parts]
    cpaths = [Path(f'/usr/share/doc/{pkg}/copyright'), Path(f'/usr/share/doc/{pkg}:{arch}/copyright')]
    cfile = next((str(p) for p in cpaths if p.is_file() and p.stat().st_size > 0), '')
    debian.append({
        'status': status, 'package': pkg, 'arch': arch, 'version': ver,
        'source_package': src_pkg, 'source_version': src_ver, 'copyright_file': cfile,
        'built_using': built_using, 'static_built_using': static_built_using,
    })

common_licenses = {}
for name in %r:
    p = Path('/usr/share/common-licenses') / name
    common_licenses[name] = p.is_file() and p.stat().st_size > 0

ourdays_files = {p: (Path(p).is_file() and Path(p).stat().st_size > 0) for p in %r}

site_dirs = sorted({Path(sysconfig.get_paths()[k]).resolve() for k in ('purelib', 'platlib') if k in sysconfig.get_paths()})
libs_dirs = {}
for sdir in site_dirs:
    if not sdir.is_dir():
        continue
    for d in sorted(sdir.glob('*.libs')):
        if d.is_dir():
            files = sorted(f.name for f in d.rglob('*') if f.is_file() and ('.so' in f.name))
            if files:
                libs_dirs[d.name] = files

python_pkgs = []
seen_libs = set()
for dist in sorted(md.distributions(), key=lambda d: (d.metadata.get('Name') or '').lower()):
    name = (dist.metadata.get('Name') or '').strip()
    ver = (dist.version or '').strip()
    norm = name.lower().replace('-', '_')
    dpath = Path(str(dist._path))
    lic_files = []
    if dpath.is_dir():
        for p in sorted(dpath.rglob('*')):
            rel = p.relative_to(dpath).as_posix()
            if p.is_file() and p.stat().st_size > 0 and (
                rel.startswith('licenses/') or rel.upper().startswith('LICENSE') or rel.upper().startswith('COPYING')
            ):
                lic_files.append(rel)
    bundled_notice = ''
    bn = dpath / 'licenses' / 'LICENSES_bundled.txt'
    if bn.is_file():
        bundled_notice = bn.read_text(encoding='utf-8', errors='replace')
    matched_libs = []
    for key in (f'{norm}.libs', f'{name.lower()}.libs'):
        if key in libs_dirs:
            matched_libs = libs_dirs[key]
            seen_libs.add(key)
            break
    python_pkgs.append({
        'name': name, 'version': ver, 'license_files': lic_files,
        'bundled_libs': matched_libs, 'bundled_notice': bundled_notice,
    })

unowned_libs = {k: v for k, v in libs_dirs.items() if k not in seen_libs}
print(json.dumps({
    'os_codename': os_release.get('VERSION_CODENAME', ''),
    'os_pretty': os_release.get('PRETTY_NAME', ''),
    'python_version': platform.python_version(),
    'debian': sorted(debian, key=lambda x: (x['package'], x['arch'])),
    'python': python_pkgs,
    'unowned_libs': unowned_libs,
    'common_licenses': common_licenses,
    'ourdays_files': ourdays_files,
}))
""" % (REQUIRED_COMMON_LICENSES, REQUIRED_OURDAYS_FILES)


def normalize_pkg_name(name):
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def strip_so_prefix(filename):
    """Extract canonical library name from auditwheel name like `libheif-65decb9a.so.1.23.7` -> `libheif`."""
    base = filename.split(".so", 1)[0]
    return re.sub(r"-[0-9a-f]{6,}$", "", base)


def parse_build_libs_urls(text):
    """Parse `LIB*_URL = "https://..."` constants from pillow-heif's `libheif/build_libs.py`."""
    return dict(re.findall(r'^([A-Z0-9_]+_URL)\s*=\s*["\']([^"\']+)["\']', text, flags=re.M))


def parse_deb822_sources(text, base_url):
    """Parse Debian `Sources` text into {(source_package, source_version): [file_entry, ...]}."""
    index = {}
    stanza = {}
    cur_key = None

    def flush():
        pkg = stanza.get("Package", "").strip()
        ver = stanza.get("Version", "").strip()
        directory = stanza.get("Directory", "").strip()
        if not (pkg and ver and directory):
            return
        files = []
        for line in stanza.get("Checksums-Sha256", "").splitlines():
            parts = line.split()
            if len(parts) >= 3:
                sha256, size, fname = parts[0], int(parts[1]), parts[2]
                files.append({
                    "filename": fname,
                    "size": size,
                    "sha256": sha256,
                    "url": f"{base_url.rstrip('/')}/{directory.strip('/')}/{fname}",
                    "origin": "debian-mirror",
                })
        if files:
            index[(pkg, ver)] = files

    for line in text.splitlines():
        if not line.strip():
            if stanza:
                flush()
                stanza = {}
                cur_key = None
            continue
        if line[0] in (" ", "\t"):
            if cur_key:
                stanza[cur_key] += "\n" + line.strip()
        elif ":" in line:
            k, v = line.split(":", 1)
            cur_key = k.strip()
            stanza[cur_key] = v.strip()
    if stanza:
        flush()
    return index


def parse_dsc_sha256(text):
    """Return {filename: (sha256, size)} from a Debian `.dsc` file's Checksums-Sha256 section."""
    out = {}
    in_block = False
    for line in text.splitlines():
        if line.startswith("Checksums-Sha256:"):
            in_block = True
            continue
        if in_block:
            if not line or not line[0].isspace():
                break
            parts = line.split()
            if len(parts) >= 3:
                out[parts[2]] = (parts[0], int(parts[1]))
    return out


BUILT_USING_ENTRY = re.compile(r"^\s*([a-z0-9][a-z0-9+.-]*)\s*\(\s*=\s*([^)\s]+)\s*\)\s*$")


def parse_built_using(field_value):
    """Parse Debian `Built-Using` or `Static-Built-Using` field into [(source_package, exact_version), ...]."""
    out = []
    if not field_value or not field_value.strip():
        return out
    for raw_part in field_value.split(","):
        part = raw_part.strip()
        if not part:
            continue
        m = BUILT_USING_ENTRY.match(part)
        if not m:
            raise ValueError(f"cannot parse Built-Using / Static-Built-Using entry: {part!r}")
        out.append((m.group(1), m.group(2)))
    return out


def collect_debian_source_specs(inv):
    """Return (direct_sources, built_in_sources, all_sources, packages_with_built_in) from an image inventory."""
    direct = set()
    built_in = set()
    pkgs_with_built_in = 0
    for pkg in inv.get("debian") or []:
        if pkg.get("source_package") and pkg.get("source_version"):
            direct.add((pkg["source_package"], pkg["source_version"]))
        found_for_pkg = False
        for field in ("built_using", "static_built_using"):
            entries = parse_built_using(pkg.get(field) or "")
            if entries:
                found_for_pkg = True
                built_in.update(entries)
        if found_for_pkg:
            pkgs_with_built_in += 1
    extra_only = sorted(built_in - direct)
    return sorted(direct), sorted(built_in), sorted(direct | built_in), extra_only, pkgs_with_built_in


def format_built_using_status(debian_count, built_in_sources, pkgs_with_built_in):
    if not built_in_sources:
        return f"Built-Using / Static-Built-Using: none (checked all {debian_count} Debian packages; both fields empty)."
    return (
        f"Built-Using / Static-Built-Using: {len(built_in_sources)} source package(s) referenced "
        f"by {pkgs_with_built_in} of {debian_count} Debian packages."
    )


def validate_inventory(inv):
    """Validate offline facts read from a built image. Returns a list of error strings."""
    errors = []
    if not inv.get("os_codename"):
        errors.append("missing OS VERSION_CODENAME in /etc/os-release")
    if not inv.get("python_version"):
        errors.append("missing Python version")

    for name in REQUIRED_COMMON_LICENSES:
        if not (inv.get("common_licenses") or {}).get(name):
            errors.append(f"missing or empty /usr/share/common-licenses/{name}")
    for path in REQUIRED_OURDAYS_FILES:
        if not (inv.get("ourdays_files") or {}).get(path):
            errors.append(f"missing or empty required notice file {path}")

    debian = inv.get("debian") or []
    if not debian:
        errors.append("no Debian packages found in image")
    for pkg in debian:
        name = pkg.get("package", "<unknown>")
        if not str(pkg.get("status", "")).startswith("ii"):
            errors.append(f"Debian package {name} is not cleanly installed (status={pkg.get('status')!r})")
        if not pkg.get("source_package") or not pkg.get("source_version"):
            errors.append(f"Debian package {name} ({pkg.get('version')}) has no source package/version")
        if not pkg.get("copyright_file"):
            errors.append(f"Debian package {name} ({pkg.get('version')}) has no /usr/share/doc/*/copyright file")
        for field in ("built_using", "static_built_using"):
            try:
                parse_built_using(pkg.get(field) or "")
            except ValueError as err:
                errors.append(f"Debian package {name} ({pkg.get('version')}) invalid {field}: {err}")

    unowned = inv.get("unowned_libs") or {}
    if unowned:
        errors.append(f"unowned native wheel library directory(ies): {sorted(unowned)}")

    python_pkgs = inv.get("python") or []
    if not python_pkgs:
        errors.append("no Python packages found in image")
    for pkg in python_pkgs:
        name = pkg.get("name", "<unknown>")
        ver = pkg.get("version", "")
        norm = normalize_pkg_name(name)
        if not pkg.get("license_files"):
            errors.append(f"Python package {name}=={ver} has no licence file in dist-info")
        bundled = pkg.get("bundled_libs") or []
        rule = REVIEWED_WHEEL_LIBS.get((norm, ver))
        if bundled:
            if rule is None:
                errors.append(
                    f"Python wheel {name}=={ver} bundles native libraries {bundled} "
                    "and is not in REVIEWED_WHEEL_LIBS"
                )
            else:
                allowed = set(rule["libs"])
                found = {strip_so_prefix(f) for f in bundled}
                extra = sorted(found - allowed)
                if extra:
                    errors.append(
                        f"Python wheel {name}=={ver} bundles unreviewed native library(ies): {extra}"
                    )
                for token in rule.get("bundled_notice_tokens", ()):
                    if token not in (pkg.get("bundled_notice") or ""):
                        errors.append(
                            f"Python wheel {name}=={ver} LICENSES_bundled.txt is missing expected version {token!r}"
                        )
    return errors


def validate_build_libs_against_rule(pkg_name, pkg_ver, build_libs_text, rule):
    """Compare URLs in pillow-heif's sdist `libheif/build_libs.py` against REVIEWED_WHEEL_LIBS."""
    errors = []
    found_urls = parse_build_libs_urls(build_libs_text)
    for arc in rule.get("extra_archives", ()):
        var = arc["var"]
        expected = arc["url"]
        actual = found_urls.get(var)
        if actual != expected:
            errors.append(
                f"{pkg_name}=={pkg_ver} build_libs.py mismatch for {var}: "
                f"sdist has {actual!r}, reviewed list expects {expected!r}"
            )
    return errors


def http_get_bytes(url, *, retries=3, timeout=60):
    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            last_err = err
            if isinstance(err, urllib.error.HTTPError) and err.code == 404:
                raise
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"GET {url} failed after {retries} attempts: {last_err}")


def download_verified(url, dest, *, expected_sha256=None, expected_sha1=None, expected_size=None, retries=3):
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err = None
    for attempt in range(1, retries + 1):
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            h256 = hashlib.sha256()
            h1 = hashlib.sha1()
            total = 0
            with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    h256.update(chunk)
                    h1.update(chunk)
                    total += len(chunk)
            got256 = h256.hexdigest()
            got1 = h1.hexdigest()
            if expected_size is not None and total != expected_size:
                raise RuntimeError(f"size mismatch for {url}: got {total}, expected {expected_size}")
            if expected_sha256 and got256 != expected_sha256:
                raise RuntimeError(f"SHA-256 mismatch for {url}: got {got256}, expected {expected_sha256}")
            if expected_sha1 and got1 != expected_sha1:
                raise RuntimeError(f"SHA-1 mismatch for {url}: got {got1}, expected {expected_sha1}")
            tmp.replace(dest)
            return got256, total
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as err:
            last_err = err
            if tmp.exists():
                tmp.unlink()
            if isinstance(err, urllib.error.HTTPError) and err.code == 404:
                raise
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"download failed for {url}: {last_err}")


def fetch_debian_source_indices(codename):
    merged = {}
    for base_url, rel_tmpl in DEBIAN_MIRRORS:
        rel = rel_tmpl.format(codename=codename)
        url = f"{base_url}/{rel}"
        raw = lzma.decompress(http_get_bytes(url)).decode("utf-8", "replace")
        merged.update(parse_deb822_sources(raw, base_url))
    return merged


def lookup_snapshot_debian_source(src_pkg, src_ver):
    quoted_pkg = urllib.parse.quote(src_pkg, safe="")
    quoted_ver = urllib.parse.quote(src_ver, safe="")
    url = f"https://snapshot.debian.org/mr/package/{quoted_pkg}/{quoted_ver}/srcfiles?fileinfo=1"
    try:
        data = json.loads(http_get_bytes(url).decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return []
        raise
    fileinfo = data.get("fileinfo") or {}
    files = []
    for item in data.get("result") or []:
        sha1 = item.get("hash")
        infos = fileinfo.get(sha1) or []
        if not sha1 or not infos:
            continue
        info = infos[0]
        files.append({
            "filename": info["name"],
            "size": int(info["size"]),
            "sha1": sha1,
            "url": f"https://snapshot.debian.org/file/{sha1}",
            "origin": "snapshot.debian.org",
        })
    return files


def resolve_cpython_source(version):
    rel_url = "https://www.python.org/api/v2/downloads/release/?" + urllib.parse.urlencode({"name": f"Python {version}"})
    releases = json.loads(http_get_bytes(rel_url).decode("utf-8"))
    if not releases:
        raise RuntimeError(f"python.org release API has no entry for Python {version}")
    rid = releases[0]["resource_uri"].rstrip("/").split("/")[-1]
    files = json.loads(
        http_get_bytes(f"https://www.python.org/api/v2/downloads/release_file/?release={rid}").decode("utf-8")
    )
    for item in files:
        if str(item.get("url", "")).endswith(f"Python-{version}.tar.xz"):
            sha256 = (item.get("sha256_sum") or "").strip()
            if not sha256:
                raise RuntimeError(f"python.org release_file for Python {version} has no sha256_sum")
            return {
                "version": version,
                "filename": f"Python-{version}.tar.xz",
                "url": item["url"],
                "size": int(item["filesize"]),
                "sha256": sha256,
            }
    raise RuntimeError(f"python.org release_file API has no Python-{version}.tar.xz tarball")


def resolve_pypi_sdist(name, version):
    url = f"https://pypi.org/pypi/{urllib.parse.quote(name, safe='')}/{urllib.parse.quote(version, safe='')}/json"
    data = json.loads(http_get_bytes(url).decode("utf-8"))
    for item in data.get("urls") or []:
        if item.get("packagetype") == "sdist":
            sha256 = (item.get("digests") or {}).get("sha256", "")
            if not sha256:
                raise RuntimeError(f"PyPI sdist for {name}=={version} has no sha256 digest")
            return {
                "name": name,
                "version": version,
                "filename": item["filename"],
                "url": item["url"],
                "size": int(item["size"]),
                "sha256": sha256,
            }
    raise RuntimeError(f"Python package {name}=={version} has no sdist on PyPI")


def verify_sdist_build_libs(sdist_path, pkg_name, pkg_ver, rule):
    member_suffix = rule.get("build_libs_member")
    if not member_suffix:
        return []
    with tarfile.open(sdist_path, "r:*") as tf:
        matches = [m for m in tf.getmembers() if m.isfile() and m.name.endswith("/" + member_suffix)]
        if not matches:
            return [f"{pkg_name}=={pkg_ver} sdist does not contain {member_suffix}"]
        fobj = tf.extractfile(matches[0])
        text = fobj.read().decode("utf-8", "replace")
    return validate_build_libs_against_rule(pkg_name, pkg_ver, text, rule)


def inspect_built_image(image):
    arch = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0].get("Architecture", "unknown")
    raw = subprocess.check_output(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python", image, "-B", "-c", INSIDE_INVENTORY],
        text=True,
    )
    inv = json.loads(raw)
    inv["image"] = image
    inv["arch"] = arch
    return inv


INSIDE_EXPORT_NOTICES = """
import importlib.metadata as md, io, sys, tarfile
from pathlib import Path

buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w:gz', dereference=True) as tf:
    added = set()
    def add_path(p, arcname=None):
        p = Path(p)
        if not p.is_file():
            return
        arc = arcname or p.as_posix().lstrip('/')
        if arc in added:
            return
        added.add(arc)
        tf.add(p, arcname=arc)

    for fixed in ('/opt/ourdays/LICENSE', '/opt/ourdays/THIRD-PARTY-NOTICES.md'):
        add_path(fixed)
    cl = Path('/usr/share/common-licenses')
    if cl.is_dir():
        for p in sorted(cl.iterdir()):
            if p.is_file():
                add_path(p)
    doc = Path('/usr/share/doc')
    if doc.is_dir():
        for p in sorted(doc.glob('*/copyright')):
            if p.is_file():
                add_path(p)
    for dist in sorted(md.distributions(), key=lambda d: (d.metadata.get('Name') or '').lower()):
        dpath = Path(str(dist._path))
        if not dpath.is_dir():
            continue
        for p in sorted(dpath.rglob('*')):
            rel = p.relative_to(dpath).as_posix()
            if p.is_file() and (
                rel.startswith('licenses/') or rel.upper().startswith('LICENSE') or rel.upper().startswith('COPYING')
            ):
                add_path(p, arcname=f'python-dist-info/{dpath.name}/{rel}')
sys.stdout.buffer.write(buf.getvalue())
"""


def export_image_notices(image, out_tar_gz):
    """Copy copyright and licence notice files verbatim out of the checked image."""
    out_tar_gz.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python", image, "-B", "-c", INSIDE_EXPORT_NOTICES],
        capture_output=True,
        check=True,
    )
    out_tar_gz.write_bytes(proc.stdout)


def run_check(args):
    inv = inspect_built_image(args.image)
    errors = validate_inventory(inv)
    direct_deb, built_in_deb, unique_deb, extra_built_in, pkgs_with_built_in = (
        ([], [], [], [], 0) if errors else collect_debian_source_specs(inv)
    )
    resolved_deb = {}
    resolved_pypi = []
    resolved_cpython = None

    if not args.offline and not errors:
        deb_index = fetch_debian_source_indices(inv["os_codename"])
        for src_pkg, src_ver in unique_deb:
            files = deb_index.get((src_pkg, src_ver))
            if not files:
                files = lookup_snapshot_debian_source(src_pkg, src_ver)
            if not files:
                errors.append(f"Debian source package not found on mirror or snapshot.debian.org: {src_pkg} {src_ver}")
            else:
                resolved_deb[f"{src_pkg}={src_ver}"] = {
                    "package": src_pkg,
                    "version": src_ver,
                    "files": files,
                }

        try:
            resolved_cpython = resolve_cpython_source(inv["python_version"])
        except Exception as err:
            errors.append(str(err))

        with tempfile.TemporaryDirectory() as tmpdir:
            for pkg in inv["python"]:
                try:
                    sdist = resolve_pypi_sdist(pkg["name"], pkg["version"])
                except Exception as err:
                    errors.append(str(err))
                    continue
                norm = normalize_pkg_name(pkg["name"])
                rule = REVIEWED_WHEEL_LIBS.get((norm, pkg["version"]))
                extra_archives = list(rule["extra_archives"]) if rule else []
                if rule and rule.get("build_libs_member"):
                    sdist_file = Path(tmpdir) / sdist["filename"]
                    download_verified(sdist["url"], sdist_file, expected_sha256=sdist["sha256"], expected_size=sdist["size"])
                    errors.extend(verify_sdist_build_libs(sdist_file, pkg["name"], pkg["version"], rule))
                resolved_pypi.append({
                    "name": pkg["name"],
                    "version": pkg["version"],
                    "sdist": sdist,
                    "bundled_libs": pkg["bundled_libs"],
                    "extra_archives": extra_archives,
                })
    else:
        for src_pkg, src_ver in unique_deb:
            resolved_deb[f"{src_pkg}={src_ver}"] = {"package": src_pkg, "version": src_ver, "files": []}
        resolved_cpython = {"version": inv["python_version"]}
        for pkg in inv["python"]:
            norm = normalize_pkg_name(pkg["name"])
            rule = REVIEWED_WHEEL_LIBS.get((norm, pkg["version"]))
            resolved_pypi.append({
                "name": pkg["name"],
                "version": pkg["version"],
                "sdist": None,
                "bundled_libs": pkg["bundled_libs"],
                "extra_archives": list(rule["extra_archives"]) if rule else [],
            })

    if errors:
        raise SystemExit("Image source check failed:\n- " + "\n- ".join(errors))

    manifest = {
        "schema_version": 1,
        "image": inv["image"],
        "arch": inv["arch"],
        "os_codename": inv["os_codename"],
        "os_pretty": inv["os_pretty"],
        "debian_binary_count": len(inv["debian"]),
        "debian_direct_source_count": len(direct_deb),
        "debian_built_in_source_count": len(built_in_deb),
        "debian_built_in_extra_count": len(extra_built_in),
        "debian_sources": resolved_deb,
        "cpython": resolved_cpython,
        "python_packages": resolved_pypi,
    }
    if args.manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.export_notices:
        export_image_notices(args.image, args.export_notices)

    deb_bytes = sum(f["size"] for s in resolved_deb.values() for f in s["files"])
    size_note = f" ({deb_bytes / (1024 * 1024):.1f} MiB)" if not args.offline else " (offline check)"
    print(
        f"Source check passed for {args.image} ({inv['arch']}): "
        f"{len(inv['debian'])} Debian binaries -> {len(resolved_deb)} source packages "
        f"({len(direct_deb)} direct + {len(extra_built_in)} from Built-Using/Static-Built-Using){size_note}, "
        f"CPython {inv['python_version']}, {len(resolved_pypi)} Python packages.",
        flush=True,
    )
    print(format_built_using_status(len(inv["debian"]), built_in_deb, pkgs_with_built_in), flush=True)


def merge_manifests(manifests):
    """Merge per-architecture checked manifests into one union plan, rejecting version conflicts."""
    if not manifests:
        raise ValueError("at least one --manifest is required")
    merged_deb = {}
    arches = []
    codename = manifests[0]["os_codename"]
    cpython = manifests[0]["cpython"]
    pypi_by_name = {}
    for m in manifests:
        arches.append(m["arch"])
        if m["os_codename"] != codename:
            raise ValueError(f"OS codename mismatch across manifests: {codename!r} vs {m['os_codename']!r}")
        if m["cpython"]["version"] != cpython["version"]:
            raise ValueError(f"CPython version mismatch across manifests: {cpython['version']} vs {m['cpython']['version']}")
        for key, entry in m["debian_sources"].items():
            if key not in merged_deb:
                merged_deb[key] = entry
        for pkg in m["python_packages"]:
            norm = normalize_pkg_name(pkg["name"])
            if norm in pypi_by_name and pypi_by_name[norm]["version"] != pkg["version"]:
                raise ValueError(f"Python package {norm} version mismatch across manifests")
            pypi_by_name[norm] = pkg
    return {
        "arches": sorted(set(arches)),
        "os_codename": codename,
        "debian_sources": dict(sorted(merged_deb.items())),
        "cpython": cpython,
        "python_packages": [pypi_by_name[k] for k in sorted(pypi_by_name)],
    }


def write_source_dockerfile(out_dir, *, version, revision, created):
    """Write a layered FROM-scratch Dockerfile keeping Debian, Python, and Our Days in separate layers."""
    content = "\n".join([
        "# Companion Corresponding Source OCI image for Our Days.",
        "# Debian, Python/PyPI, and Our Days/notices sit in separate layers so unchanged parts stay deduplicated.",
        "FROM scratch",
        "COPY debian /sources/debian",
        "COPY python /sources/python",
        "COPY ourdays /sources/ourdays",
        "COPY notices /notices",
        "COPY manifest.json SHA256SUMS /",
        'LABEL org.opencontainers.image.title="Our Days (Corresponding Source)" \\',
        '      org.opencontainers.image.description="Corresponding source code and licence notices for the Our Days Docker image" \\',
        '      org.opencontainers.image.source="https://github.com/nixvvk/OurDays" \\',
        '      org.opencontainers.image.documentation="https://github.com/nixvvk/OurDays/blob/main/THIRD-PARTY-NOTICES.md" \\',
        f'      org.opencontainers.image.version="{version}" \\',
        f'      org.opencontainers.image.revision="{revision}" \\',
        f'      org.opencontainers.image.created="{created}"',
        "",
    ])
    (out_dir / "Dockerfile.source").write_text(content, encoding="utf-8")


def normalize_tree_mtimes(root):
    for p in sorted(root.rglob("*")):
        os.utime(p, (0, 0), follow_symlinks=False)
    os.utime(root, (0, 0))


def collect_debian_package(out_dir, entry):
    pkg = entry["package"]
    ver = entry["version"]
    pkg_dir = out_dir / "debian" / pkg / ver
    dsc_path = None
    downloaded = []
    for f in entry["files"]:
        dest = pkg_dir / f["filename"]
        sha256, size = download_verified(
            f["url"],
            dest,
            expected_sha256=f.get("sha256"),
            expected_sha1=f.get("sha1"),
            expected_size=f.get("size"),
        )
        if f["filename"].endswith(".dsc"):
            dsc_path = dest
        downloaded.append((dest, sha256, size))
    # Cross-check tarballs against the .dsc Checksums-Sha256 table (especially important for snapshot.debian.org).
    if dsc_path and dsc_path.is_file():
        expected = parse_dsc_sha256(dsc_path.read_text(encoding="utf-8", errors="replace"))
        for dest, sha256, size in downloaded:
            if dest.name in expected:
                exp_sha, exp_size = expected[dest.name]
                if sha256 != exp_sha or size != exp_size:
                    raise RuntimeError(f".dsc checksum mismatch for {pkg} {ver} {dest.name}")
    return sum(sz for _, _, sz in downloaded)


def run_collect(args):
    manifests = [json.loads(p.read_text(encoding="utf-8")) for p in args.manifest]
    plan = merge_manifests(manifests)
    out_dir = args.out_dir
    if out_dir.exists():
        shutil.rmtree(out_dir)
    for sub in ("debian", "python/cpython", "python/pypi", "python/wheel-libs", "ourdays", "notices"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. Debian sources (parallel for deb.debian.org, sequential for snapshot.debian.org to respect rate limits).
    mirror_entries = []
    snapshot_entries = []
    for entry in plan["debian_sources"].values():
        if not entry["files"]:
            raise SystemExit(f"Manifest has no resolved files for Debian source {entry['package']} {entry['version']}")
        if any(f.get("origin") == "snapshot.debian.org" for f in entry["files"]):
            snapshot_entries.append(entry)
        else:
            mirror_entries.append(entry)

    deb_bytes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(collect_debian_package, out_dir, e) for e in mirror_entries]
        for fut in concurrent.futures.as_completed(futs):
            deb_bytes += fut.result()
    for entry in snapshot_entries:
        deb_bytes += collect_debian_package(out_dir, entry)

    # 2. CPython + PyPI sdists + reviewed wheel native archives (verified against sdist build_libs.py + SHA-256).
    py_bytes = 0
    cp = plan["cpython"]
    _, sz = download_verified(
        cp["url"],
        out_dir / "python/cpython" / cp["filename"],
        expected_sha256=cp["sha256"],
        expected_size=cp["size"],
    )
    py_bytes += sz

    for pkg in plan["python_packages"]:
        sdist = pkg.get("sdist")
        if not sdist:
            raise SystemExit(f"Manifest has no sdist for Python package {pkg['name']}=={pkg['version']}")
        sdist_dest = out_dir / "python/pypi" / sdist["filename"]
        _, sz = download_verified(sdist["url"], sdist_dest, expected_sha256=sdist["sha256"], expected_size=sdist["size"])
        py_bytes += sz
        norm = normalize_pkg_name(pkg["name"])
        rule = REVIEWED_WHEEL_LIBS.get((norm, pkg["version"]))
        if rule and rule.get("build_libs_member"):
            errs = verify_sdist_build_libs(sdist_dest, pkg["name"], pkg["version"], rule)
            if errs:
                raise SystemExit("sdist build_libs.py verification failed:\n- " + "\n- ".join(errs))
        for arc in pkg.get("extra_archives") or []:
            arc_dest = out_dir / "python/wheel-libs" / norm / arc["filename"]
            _, sz = download_verified(arc["url"], arc_dest, expected_sha256=arc["sha256"])
            py_bytes += sz

    # 3. Our Days source tarball from committed HEAD + notices exported from the checked images.
    ourdays_tar = out_dir / "ourdays" / f"ourdays-{args.version}.tar.gz"
    subprocess.run(
        ["git", "-C", str(args.repo_root), "archive", "--format=tar.gz", f"--prefix=ourdays-{args.version}/", "HEAD", "-o", str(ourdays_tar)],
        check=True,
    )
    for ntar in args.notices or []:
        with tarfile.open(ntar, "r:*") as tf:
            tf.extractall(out_dir / "notices", filter="data")

    # Normalize Debian and Python mtimes so unchanged layers keep identical digests across releases.
    normalize_tree_mtimes(out_dir / "debian")
    normalize_tree_mtimes(out_dir / "python")

    # Write manifest.json, SHA256SUMS, and Dockerfile.source.
    manifest_out = {
        "schema_version": 1,
        "version": args.version,
        "revision": args.revision,
        "created": args.created,
        "arches": plan["arches"],
        "os_codename": plan["os_codename"],
        "debian_source_count": len(plan["debian_sources"]),
        "cpython": cp,
        "python_packages": plan["python_packages"],
        "debian_sources": plan["debian_sources"],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest_out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    sums = []
    for p in sorted(out_dir.rglob("*")):
        if not p.is_file() or p.name in ("SHA256SUMS", "Dockerfile.source"):
            continue
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(256 * 1024), b""):
                h.update(chunk)
        sums.append(f"{h.hexdigest()}  {p.relative_to(out_dir).as_posix()}")
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    write_source_dockerfile(out_dir, version=args.version, revision=args.revision, created=args.created)

    od_bytes = ourdays_tar.stat().st_size
    total_bytes = deb_bytes + py_bytes + od_bytes
    print(
        f"Collected source image context in {out_dir}:\n"
        f"  Debian layer:  {len(plan['debian_sources'])} source packages ({deb_bytes / (1024 * 1024):.1f} MiB)\n"
        f"  Python layer:  CPython {cp['version']} + {len(plan['python_packages'])} PyPI sdists ({py_bytes / (1024 * 1024):.1f} MiB)\n"
        f"  Our Days tar:  {od_bytes / (1024 * 1024):.1f} MiB\n"
        f"  Total archive: {total_bytes / (1024 * 1024):.1f} MiB ({len(sums)} verified files)",
        flush=True,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="inspect a built Docker image and verify every package has a source and licence")
    p_check.add_argument("image", help="local built Docker image tag")
    p_check.add_argument("--manifest", type=Path, help="write verified source manifest JSON to this path")
    p_check.add_argument("--export-notices", type=Path, help="export image copyright/licence files to this .tar.gz")
    p_check.add_argument("--offline", action="store_true", help="skip Debian/PyPI/python.org metadata checks")

    p_collect = sub.add_parser("collect", help="download and verify all sources from checked manifests and stage Dockerfile.source")
    p_collect.add_argument("--manifest", type=Path, action="append", required=True, help="manifest JSON from `check` (repeatable)")
    p_collect.add_argument("--notices", type=Path, action="append", default=[], help="notices .tar.gz from `check` (repeatable)")
    p_collect.add_argument("--out-dir", type=Path, required=True, help="output build context directory")
    p_collect.add_argument("--version", required=True, help="image version tag")
    p_collect.add_argument("--revision", required=True, help="git commit SHA")
    p_collect.add_argument("--created", required=True, help="ISO-8601 build timestamp")
    p_collect.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1], help="Our Days git repository root")

    args = parser.parse_args(argv)
    if args.cmd == "check":
        run_check(args)
    else:
        run_collect(args)


if __name__ == "__main__":
    main()
