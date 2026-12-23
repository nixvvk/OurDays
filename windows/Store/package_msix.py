#!/usr/bin/env python3
"""Stage the Microsoft Store MSIX layout and build an unsigned x64 MSIX package with MakeAppx.

    python3 windows/Store/package_msix.py \\
        --published build/windows \\
        --out build/store \\
        --version 0.1.0-preview.5 \\
        --identity-name OurDays.dev.OurDays.dev \\
        --publisher "CN=C5295C2D-644D-4763-A5C0-A1807715647C" \\
        --publisher-display-name OurDays.dev \\
        --display-name OurDays.dev

Produces an unsigned OurDays-Windows-x64.msix (ready for Partner Center upload) plus
SHA256SUMS-Windows-MSIX.txt. It never signs, uploads or publishes anything.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parents[2]
STORE_DIR = Path(__file__).resolve().parent
TEMPLATE = STORE_DIR / "AppxManifest.template.xml"
ICON_FILE = ROOT / "windows/Desktop/OurDays.ico"
ASSETS_FILE = ROOT / "windows/Desktop/obj/project.assets.json"
MSIX_NAME = "OurDays-Windows-x64.msix"
SUMS_NAME = "SHA256SUMS-Windows-MSIX.txt"

RUNTIME_NOTICES = (
    ("netcore.app.runtime", ("LICENSE.TXT", "THIRD-PARTY-NOTICES.TXT"), True),
    ("netcore.app.host", ("LICENSE.TXT", "THIRD-PARTY-NOTICES.TXT"), False),
    ("windowsdesktop.app.runtime", ("LICENSE",), True),
)

# Microsoft Store scale and taskbar target-size PNG assets indexed by MakePri into resources.pri.
# AppxManifest.xml references the five unqualified logical names; MakePri maps these qualified files.
SCALE_FACTORS = (100, 125, 150, 200, 400)
SCALED_BASES = (
    ("StoreLogo", 50, 50),
    ("Square44x44Logo", 44, 44),
    ("Square71x71Logo", 71, 71),
    ("Square150x150Logo", 150, 150),
    ("Wide310x150Logo", 310, 150),
)
TASKBAR_TARGET_SIZES = (16, 24, 32, 48, 256)
TASKBAR_ALTFORMS = ("", "_altform-unplated", "_altform-lightunplated")


def build_icon_specs():
    specs = []
    for base, w, h in SCALED_BASES:
        for scale in SCALE_FACTORS:
            # Half-up rounding matches Microsoft's Store asset pixel table (e.g. 50*1.25=63, 71*1.25=89).
            sw = (w * scale + 50) // 100
            sh = (h * scale + 50) // 100
            specs.append((f"{base}.scale-{scale}.png", sw, sh))
    for size in TASKBAR_TARGET_SIZES:
        for alt in TASKBAR_ALTFORMS:
            specs.append((f"Square44x44Logo.targetsize-{size}{alt}.png", size, size))
    return tuple(specs)


ICON_SPECS = build_icon_specs()

VERSION_RE = re.compile(
    r"^(?P<major>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)\.(?P<patch>0|[1-9][0-9]*)"
    r"(?:-preview\.(?P<preview>[1-9][0-9]*)(?:\.(?P<hotfix>0|[1-9][0-9]*))?)?$"
)


def to_msix_version(app_version):
    """Map an Our Days version string to a strictly growing Store MSIX 4-part version A.B.C.0.

    Microsoft Store requires:
      - four 16-bit unsigned integers A.B.C.D (0..65535)
      - A >= 1 (Major cannot be 0)
      - D == 0 (Revision is reserved for the Store)

    Scheme:
      - A = major + 1  (so 0.x.y -> 1.x.*, 1.x.y -> 2.x.*, always >= 1)
      - B = minor
      - C = patch * 1000 + sub, where:
            -preview.P      -> sub = P * 10        (1 <= P <= 98)
            -preview.P.Q    -> sub = P * 10 + Q    (0 <= Q <= 9)
            final (no tag)  -> sub = 990
      - D = 0

    Examples:
      0.1.0-preview.4.4 -> 1.1.44.0
      0.1.0-preview.5   -> 1.1.50.0
      0.1.0-preview.5.1 -> 1.1.51.0
      0.1.0             -> 1.1.990.0
      0.1.1-preview.1   -> 1.1.1010.0
      0.1.1             -> 1.1.1990.0
      1.0.0             -> 2.0.990.0
    """
    m = VERSION_RE.fullmatch(app_version.strip())
    if not m:
        raise ValueError(f"Unsupported Our Days version for MSIX conversion: {app_version!r}")
    major = int(m.group("major"))
    minor = int(m.group("minor"))
    patch = int(m.group("patch"))
    preview = int(m.group("preview")) if m.group("preview") is not None else None
    hotfix = int(m.group("hotfix")) if m.group("hotfix") is not None else 0

    if preview is not None:
        if not (1 <= preview <= 98):
            raise ValueError(f"Preview number {preview} out of supported range 1..98")
        if not (0 <= hotfix <= 9):
            raise ValueError(f"Preview hotfix {hotfix} out of supported range 0..9")
        sub = preview * 10 + hotfix
    else:
        sub = 990

    msix_major = major + 1
    msix_minor = minor
    msix_build = patch * 1000 + sub
    for label, val in (("major", msix_major), ("minor", msix_minor), ("build", msix_build)):
        if not (0 <= val <= 65535):
            raise ValueError(f"MSIX {label} value {val} exceeds 65535 for version {app_version!r}")
    return f"{msix_major}.{msix_minor}.{msix_build}.0"


def render_manifest(template_text, *, identity_name, publisher, msix_version, publisher_display_name, display_name):
    replacements = {
        "@@IDENTITY_NAME@@": xml_escape(identity_name),
        "@@PUBLISHER@@": xml_escape(publisher),
        "@@MSIX_VERSION@@": xml_escape(msix_version),
        "@@PUBLISHER_DISPLAY_NAME@@": xml_escape(publisher_display_name),
        "@@DISPLAY_NAME@@": xml_escape(display_name),
    }
    rendered = template_text
    for key, value in replacements.items():
        if key not in rendered:
            raise ValueError(f"Template is missing placeholder {key}")
        rendered = rendered.replace(key, value)
    if "@@" in rendered:
        raise ValueError("Unreplaced placeholder remains in rendered AppxManifest.xml")
    return rendered


def generate_icons(ico_path, assets_dir):
    from PIL import Image

    assets_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(ico_path) as src:
        base = src.convert("RGBA")
        for filename, width, height in ICON_SPECS:
            side = min(width, height)
            resized = base.resize((side, side), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            canvas.paste(resized, ((width - side) // 2, (height - side) // 2), resized)
            canvas.save(assets_dir / filename, format="PNG")


def collect_runtime_notices(assets_file):
    data = json.loads(assets_file.read_text(encoding="utf-8-sig"))
    folders = [Path(p) for p in data["packageFolders"]]
    packs = {
        item["name"].lower(): item["version"]
        for framework in data["project"]["frameworks"].values()
        for item in framework.get("downloadDependencies", [])
    }
    found = []
    for family, files, required in RUNTIME_NOTICES:
        pack = f"microsoft.{family}.win-x64"
        version = re.fullmatch(r"\[([0-9.]+), *\1\]", packs.get(pack, ""))
        if not version:
            if not required:
                continue
            raise SystemExit("Missing exact SDK pack version for " + pack)
        for filename in files:
            source = next((p for p in (root / pack / version[1] / filename for root in folders) if p.is_file()), None)
            if not source:
                raise SystemExit("Missing runtime notice for " + pack)
            found.append((f"{family}-{filename.lower().removesuffix('.txt')}.txt", source))
    return found


def find_sdk_tool(name, explicit=None):
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise SystemExit(f"{name} not found at {path}")
        return path
    found = shutil.which(name.removesuffix(".exe")) or shutil.which(name)
    if found:
        return Path(found)
    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    if kits_root.is_dir():
        candidates = sorted(kits_root.glob(f"10.*/x64/{name}"), reverse=True)
        if candidates:
            return candidates[0]
    raise SystemExit(f"{name} not found on PATH or under Windows Kits 10")


def find_makeappx(explicit=None):
    return find_sdk_tool("makeappx.exe", explicit)


def find_makepri(explicit=None):
    return find_sdk_tool("makepri.exe", explicit)


def strip_pri_packaging(config_xml):
    """Remove <packaging> auto-split rules so MakePri emits one unified resources.pri."""
    root = ET.fromstring(config_xml)
    for child in list(root):
        tag = child.tag.split("}", 1)[-1]
        if tag == "packaging":
            root.remove(child)
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def verify_pri_dump(dump_xml):
    """Verify every logical Store asset and all 40 scale/target-size/unplated PNGs are indexed."""
    folded = dump_xml.lower()
    for base, _, _ in SCALED_BASES:
        expected = f"{base}.png"
        if expected.lower() not in folded:
            raise SystemExit(f"resources.pri dump is missing logical asset {expected}")
    for filename, _, _ in ICON_SPECS:
        if filename.lower() not in folded:
            raise SystemExit(f"resources.pri dump is missing asset candidate {filename}")


def build_resources_pri(layout_dir, makepri_path):
    """Index only AppxManifest.xml and Assets/ into one unified layout_dir/resources.pri."""
    for stale in layout_dir.glob("resources*.pri"):
        stale.unlink()
    with tempfile.TemporaryDirectory(prefix="ourdays-pri-") as tmp:
        tmp_dir = Path(tmp)
        pri_stage = tmp_dir / "stage"
        pri_stage.mkdir()
        shutil.copy2(layout_dir / "AppxManifest.xml", pri_stage / "AppxManifest.xml")
        shutil.copytree(layout_dir / "Assets", pri_stage / "Assets")

        config_path = tmp_dir / "priconfig.xml"
        subprocess.run(
            [str(makepri_path), "createconfig", "/cf", str(config_path), "/dq", "en-US", "/pv", "10.0.0", "/o"],
            check=True,
        )
        config_path.write_text(
            strip_pri_packaging(config_path.read_text(encoding="utf-8-sig")),
            encoding="utf-8",
            newline="\n",
        )

        pri_out = layout_dir / "resources.pri"
        subprocess.run(
            [
                str(makepri_path),
                "new",
                "/pr",
                str(pri_stage),
                "/cf",
                str(config_path),
                "/mn",
                str(pri_stage / "AppxManifest.xml"),
                "/of",
                str(pri_out),
                "/o",
            ],
            check=True,
        )
        pri_files = sorted(p.name for p in layout_dir.glob("resources*.pri"))
        if pri_files != ["resources.pri"]:
            raise SystemExit(f"Expected single resources.pri without split packs, got: {pri_files}")

        dump_path = tmp_dir / "pri-dump.xml"
        subprocess.run(
            [str(makepri_path), "dump", "/if", str(pri_out), "/of", str(dump_path), "/o"],
            check=True,
        )
        verify_pri_dump(dump_path.read_text(encoding="utf-8-sig"))
        return pri_out


def stage_layout(
    *,
    published,
    layout_dir,
    app_version,
    identity_name,
    publisher,
    publisher_display_name,
    display_name,
    template_path=TEMPLATE,
    icon_path=ICON_FILE,
    assets_file=ASSETS_FILE,
    skip_notices=False,
):
    program = published / "OurDays.exe"
    if not program.is_file() or not program.stat().st_size:
        raise SystemExit(f"OurDays.exe is missing or empty in {published}")

    msix_version = to_msix_version(app_version)
    if layout_dir.exists():
        shutil.rmtree(layout_dir)
    layout_dir.mkdir(parents=True, exist_ok=True)

    # Copy the unpacked self-contained published folder (OurDays.exe + .NET runtime DLLs/resources).
    # Exclude PDBs if any slipped in; MSIX compresses the package itself so PublishSingleFile is not used here.
    for entry in sorted(published.iterdir()):
        if entry.suffix.lower() == ".pdb":
            continue
        dest = layout_dir / entry.name
        if entry.is_dir():
            shutil.copytree(entry, dest)
        else:
            shutil.copy2(entry, dest)

    # Include LICENSE and Microsoft .NET runtime notices, but NOT windows/README.md (which is for the unsigned ZIP).
    shutil.copy2(ROOT / "LICENSE", layout_dir / "LICENSE.txt")
    if not skip_notices:
        notices_dir = layout_dir / "Notices"
        notices_dir.mkdir(parents=True, exist_ok=True)
        for name, src in collect_runtime_notices(assets_file):
            shutil.copy2(src, notices_dir / name)

    generate_icons(icon_path, layout_dir / "Assets")
    manifest_xml = render_manifest(
        template_path.read_text(encoding="utf-8"),
        identity_name=identity_name,
        publisher=publisher,
        msix_version=msix_version,
        publisher_display_name=publisher_display_name,
        display_name=display_name,
    )
    (layout_dir / "AppxManifest.xml").write_text(manifest_xml, encoding="utf-8", newline="\n")
    return msix_version


def pack_msix(layout_dir, out_dir, makeappx_path):
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / MSIX_NAME
    if target.exists():
        target.unlink()
    subprocess.run(
        [str(makeappx_path), "pack", "/o", "/d", str(layout_dir), "/p", str(target)],
        check=True,
    )
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (out_dir / SUMS_NAME).write_text(f"{digest}  {MSIX_NAME}\n", encoding="utf-8", newline="\n")
    return target, digest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build an unsigned x64 MSIX package for the Microsoft Store.")
    parser.add_argument("--published", type=Path, required=True, help="folder containing published OurDays.exe")
    parser.add_argument("--out", type=Path, required=True, help="output folder for unsigned MSIX and checksum")
    parser.add_argument("--layout", type=Path, help="staging directory (default: <out>/layout)")
    parser.add_argument("--version", required=True, help="Our Days app version (e.g. 0.1.0-preview.5)")
    parser.add_argument("--identity-name", required=True, help="Partner Center Package/Identity/Name")
    parser.add_argument("--publisher", required=True, help="Partner Center Package/Identity/Publisher")
    parser.add_argument("--publisher-display-name", required=True, help="Partner Center PublisherDisplayName")
    parser.add_argument("--display-name", required=True, help="Reserved Store app display name")
    parser.add_argument("--makeappx", help="explicit path to MakeAppx.exe")
    parser.add_argument("--makepri", help="explicit path to MakePri.exe")
    parser.add_argument("--stage-only", action="store_true", help="stage layout only without calling MakePri/MakeAppx")
    args = parser.parse_args(argv)

    layout_dir = args.layout or (args.out / "layout")
    msix_version = stage_layout(
        published=args.published,
        layout_dir=layout_dir,
        app_version=args.version,
        identity_name=args.identity_name,
        publisher=args.publisher,
        publisher_display_name=args.publisher_display_name,
        display_name=args.display_name,
    )
    print(f"Staged MSIX layout in {layout_dir} (app={args.version} -> msix={msix_version}, assets={len(ICON_SPECS)})", flush=True)
    if args.stage_only:
        return 0
    pri_path = build_resources_pri(layout_dir, find_makepri(args.makepri))
    print(f"Indexed {len(ICON_SPECS)} icon assets into {pri_path.name} ({pri_path.stat().st_size} bytes)", flush=True)
    target, digest = pack_msix(layout_dir, args.out, find_makeappx(args.makeappx))
    print(f"{digest}  {target.name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
