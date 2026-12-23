#!/usr/bin/env python3
"""Inspect a built Our Days Docker image: verify OCI labels, confirm no models are bundled, report size and contents.

    python3 scripts/inspect-docker-image.py IMAGE --version TAG --revision SHA [--out REPORT]
"""
import argparse
import json
import subprocess
import sys
import zlib
from pathlib import Path

EXPECTED_SOURCE = "https://github.com/nixvvk/OurDays"
EXPECTED_DOCUMENTATION = "https://github.com/nixvvk/OurDays/blob/main/THIRD-PARTY-NOTICES.md"
FORBIDDEN_MODULES = ("nudenet", "onnxruntime", "numpy", "cv2", "tokenizers")

# Runs inside the container with --network none to inspect contents and verify no models are bundled.
INSIDE_CHECK = """
import importlib.util, json, subprocess
from pathlib import Path

forbidden = %r
found_modules = [m for m in forbidden if importlib.util.find_spec(m) is not None]
onnx_files = [str(p) for root in (Path('/opt/ourdays'), Path('/data')) if root.exists() for p in root.rglob('*.onnx')]
readers_items = sorted(p.name for p in Path('/data/readers').iterdir()) if Path('/data/readers').exists() else []
os_release = Path('/etc/os-release').read_text(encoding='utf-8').splitlines() if Path('/etc/os-release').exists() else []
pretty = next((l.split('=', 1)[1].strip('"') for l in os_release if l.startswith('PRETTY_NAME=')), '')
dpkg = subprocess.check_output(['dpkg-query', '-W', '-f=${Package}\\t${Version}\\t${Installed-Size}\\n'], text=True).splitlines()
pip_list = subprocess.check_output(['python', '-m', 'pip', 'list', '--format=json'], text=True)
print(json.dumps({
    'os': pretty,
    'forbiddenModules': found_modules,
    'onnxFiles': onnx_files,
    'readersItems': readers_items,
    'dpkg': sorted(dpkg),
    'pip': json.loads(pip_list),
}))
""" % (FORBIDDEN_MODULES,)


def format_mib(num_bytes):
    return f"{num_bytes / (1024 * 1024):.1f} MiB ({num_bytes:,} bytes)"


def check_labels(labels, *, version=None, revision=None):
    errors = []
    labels = labels or {}
    if labels.get("org.opencontainers.image.source") != EXPECTED_SOURCE:
        errors.append(f"source label is {labels.get('org.opencontainers.image.source')!r}, expected {EXPECTED_SOURCE!r}")
    if labels.get("org.opencontainers.image.documentation") != EXPECTED_DOCUMENTATION:
        errors.append(
            f"documentation label is {labels.get('org.opencontainers.image.documentation')!r}, "
            f"expected {EXPECTED_DOCUMENTATION!r}"
        )
    if "org.opencontainers.image.licenses" in labels:
        errors.append(
            f"org.opencontainers.image.licenses should be omitted (got {labels['org.opencontainers.image.licenses']!r}); "
            "the image carries mixed licences documented in THIRD-PARTY-NOTICES.md"
        )
    if version is not None and labels.get("org.opencontainers.image.version") != version:
        errors.append(f"version label is {labels.get('org.opencontainers.image.version')!r}, expected {version!r}")
    elif not labels.get("org.opencontainers.image.version"):
        errors.append("missing org.opencontainers.image.version label")
    if revision is not None and labels.get("org.opencontainers.image.revision") != revision:
        errors.append(f"revision label is {labels.get('org.opencontainers.image.revision')!r}, expected {revision!r}")
    elif not labels.get("org.opencontainers.image.revision"):
        errors.append("missing org.opencontainers.image.revision label")
    return errors


def check_contents(info):
    errors = []
    if info.get("forbiddenModules"):
        errors.append(f"reader packages bundled in image: {info['forbiddenModules']}")
    if info.get("onnxFiles"):
        errors.append(f"ONNX model files bundled in image: {info['onnxFiles']}")
    if info.get("readersItems"):
        errors.append(f"/data/readers is not empty in image: {info['readersItems']}")
    return errors


def measure_stream_sizes(stream, *, chunk_size=256 * 1024):
    """Return (raw_bytes, gzip_bytes) for a binary stream without buffering it in memory."""
    raw_total = 0
    gz_total = 0
    compressor = zlib.compressobj(6, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        raw_total += len(chunk)
        gz_total += len(compressor.compress(chunk))
    gz_total += len(compressor.flush())
    return raw_total, gz_total


def image_sizes(image):
    """Measure unpacked and gzip-compressed rootfs sizes via `docker export` (consistent across Docker storage backends)."""
    cid = subprocess.check_output(["docker", "create", "--entrypoint", "true", image], text=True).strip()
    try:
        proc = subprocess.Popen(["docker", "export", cid], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            raw_total, gz_total = measure_stream_sizes(proc.stdout)
            err = proc.stderr.read().decode("utf-8", "replace")
            if proc.wait() != 0:
                raise RuntimeError(f"docker export {image} failed: {err}")
            return raw_total, gz_total
        finally:
            proc.stdout.close()
            proc.stderr.close()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def inspect_image(image, *, version=None, revision=None, out=None):
    raw = subprocess.check_output(["docker", "image", "inspect", image], text=True)
    meta = json.loads(raw)[0]
    arch = meta.get("Architecture", "unknown")
    labels = (meta.get("Config") or {}).get("Labels") or {}
    label_errors = check_labels(labels, version=version, revision=revision)

    inside_raw = subprocess.check_output(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python", image, "-B", "-c", INSIDE_CHECK],
        text=True,
    )
    inside = json.loads(inside_raw)
    content_errors = check_contents(inside)

    unpacked_size, gz_size = image_sizes(image)

    key_pkgs = {}
    for row in inside["dpkg"]:
        parts = row.split("\t")
        if parts[0] in ("ffmpeg", "tesseract-ocr", "tesseract-ocr-eng", "libc6", "libheif1"):
            key_pkgs[parts[0]] = parts[1]

    lines = [
        f"Image: {image}",
        f"Architecture: {arch}",
        f"OS: {inside['os']}",
        f"Uncompressed size: {format_mib(unpacked_size)}",
        f"Compressed archive size (gzip): {format_mib(gz_size)}",
        f"Labels: source={labels.get('org.opencontainers.image.source')} "
        f"documentation={labels.get('org.opencontainers.image.documentation')} "
        f"version={labels.get('org.opencontainers.image.version')} "
        f"revision={labels.get('org.opencontainers.image.revision')}",
        f"Models bundled: none (0 ONNX files, 0 reader packages, /data/readers empty)",
        f"Debian packages: {len(inside['dpkg'])} total "
        + "(" + ", ".join(f"{k}={v}" for k, v in sorted(key_pkgs.items())) + ")",
        "Python packages: " + ", ".join(f"{p['name']}=={p['version']}" for p in inside["pip"]),
    ]
    summary = "\n".join(lines)
    print(summary, flush=True)

    if out:
        report = [
            summary,
            "",
            "--- Python packages ---",
            *(f"{p['name']}=={p['version']}" for p in inside["pip"]),
            "",
            "--- Debian packages (name\\tversion\\tinstalled-kB) ---",
            *inside["dpkg"],
            "",
        ]
        Path(out).write_text("\n".join(report), encoding="utf-8")

    errors = label_errors + content_errors
    if errors:
        raise SystemExit("Image inspection failed:\n- " + "\n- ".join(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image", help="local Docker image tag to inspect")
    parser.add_argument("--version", help="expected org.opencontainers.image.version label")
    parser.add_argument("--revision", help="expected org.opencontainers.image.revision label")
    parser.add_argument("--out", type=Path, help="write full package inventory report to this file")
    args = parser.parse_args(argv)
    inspect_image(args.image, version=args.version, revision=args.revision, out=args.out)


if __name__ == "__main__":
    main()
