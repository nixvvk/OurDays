#!/usr/bin/env python3
"""Validate draft home-server catalogue templates under deploy/.

Standard library only (uses Ruby's built-in Psych YAML parser when available,
or PyYAML if installed, plus Python's xml.etree.ElementTree for Unraid XML).
Run from the repository root:
  python3 deploy/validate_templates.py
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
EXPECTED_IMAGE = "ghcr.io/nixvvk/ourdays:v0.1.0-preview.6"
PRIVATE_IP_RE = re.compile(
    r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)


def parse_yaml(path: Path) -> dict:
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top-level YAML value is not a mapping")
        return data
    except ModuleNotFoundError:
        pass
    ruby = shutil.which("ruby")
    if not ruby:
        raise RuntimeError("Neither PyYAML nor ruby is available to parse YAML")
    out = subprocess.check_output(
        [ruby, "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.safe_load(File.read(ARGV[0])))", str(path)],
        text=True,
        encoding="utf-8",
    )
    data = json.loads(out)
    if not isinstance(data, dict):
        raise ValueError("top-level YAML value is not a mapping")
    return data


def check_unraid(errors: list[str]) -> None:
    profile = ROOT / "unraid/ca_profile.xml"
    template = ROOT / "unraid/templates/ourdays.xml"
    for p in (profile, template):
        if not p.is_file():
            errors.append(f"Missing {p.relative_to(ROOT)}")
            return

    prof_root = ET.fromstring(profile.read_text(encoding="utf-8"))
    if prof_root.tag != "Maintainer":
        errors.append("unraid/ca_profile.xml: root tag must be <Maintainer>")
    for tag in ("Icon", "Profile", "Forum", "WebPage"):
        if not (prof_root.findtext(tag) or "").strip():
            errors.append(f"unraid/ca_profile.xml: missing <{tag}>")

    root = ET.fromstring(template.read_text(encoding="utf-8"))
    if root.tag != "Container" or root.attrib.get("version") != "2":
        errors.append("unraid/templates/ourdays.xml: must be <Container version=\"2\">")
    for tag in ("Name", "Repository", "Overview", "Category", "WebUI", "Icon", "Project", "Support", "ExtraParams"):
        if not (root.findtext(tag) or "").strip():
            errors.append(f"unraid/templates/ourdays.xml: missing <{tag}>")
    repo = (root.findtext("Repository") or "").strip()
    if repo != EXPECTED_IMAGE:
        errors.append(f"unraid/templates/ourdays.xml: Repository is {repo!r}, expected {EXPECTED_IMAGE!r}")
    extra = root.findtext("ExtraParams") or ""
    for flag in ("--user 99:100", "--read-only", "--cap-drop=ALL", "no-new-privileges:true", "--init"):
        if flag not in extra:
            errors.append(f"unraid/templates/ourdays.xml: ExtraParams missing {flag!r}")
    configs = root.findall("Config")
    targets = {c.attrib.get("Target") for c in configs}
    for req in ("8770", "8780", "/data/album", "/data/readers", "/data/backup",
                "OURDAYS_HOME_ADDRESS", "OURDAYS_PORT", "OURDAYS_APPS_PORT", "OURDAYS_HTTPS"):
        if req not in targets:
            errors.append(f"unraid/templates/ourdays.xml: missing <Config Target={req!r}>")


def check_casaos(errors: list[str]) -> None:
    path = ROOT / "casaos/Apps/OurDays/docker-compose.yml"
    data = parse_yaml(path)
    svc = (data.get("services") or {}).get("album") or {}
    if svc.get("image") != EXPECTED_IMAGE:
        errors.append(f"casaos: image is {svc.get('image')!r}, expected {EXPECTED_IMAGE!r}")
    if svc.get("read_only") is not True or svc.get("init") is not True:
        errors.append("casaos: expected read_only: true and init: true")
    if "ALL" not in (svc.get("cap_drop") or []):
        errors.append("casaos: expected cap_drop: [ALL]")
    if "no-new-privileges:true" not in (svc.get("security_opt") or []):
        errors.append("casaos: expected security_opt: [no-new-privileges:true]")
    vols = data.get("volumes") or {}
    for vname in ("ourdays_album", "ourdays_readers"):
        if vname not in vols:
            errors.append(f"casaos: expected named volume {vname!r} to avoid root-owned auto-created bind dirs")
    xc = data.get("x-casaos") or {}
    for key in ("architectures", "main", "category", "icon", "tagline", "title", "description", "port_map"):
        if not xc.get(key):
            errors.append(f"casaos: x-casaos missing {key!r}")
    if set(xc.get("architectures") or []) != {"amd64", "arm64"}:
        errors.append(f"casaos: unexpected architectures {xc.get('architectures')!r}")
    for loc_key in ("title", "tagline", "description"):
        if not {"en_US", "uk_UA"}.issubset(set((xc.get(loc_key) or {}).keys())):
            errors.append(f"casaos: x-casaos.{loc_key} must include en_US and uk_UA")
    if str(xc.get("port_map")) != "8770":
        errors.append(f"casaos: port_map should be '8770', got {xc.get('port_map')!r}")


def check_truenas(errors: list[str]) -> None:
    app = parse_yaml(ROOT / "truenas/apps/ourdays/app.yaml")
    if app.get("app_version") != "v0.1.0-preview.6":
        errors.append(f"truenas/app.yaml: unexpected app_version {app.get('app_version')!r}")
    if app.get("train") != "community":
        errors.append(f"truenas/app.yaml: expected train 'community', got {app.get('train')!r}")
    ctx = (app.get("run_as_context") or [{}])[0]
    if ctx.get("uid") != 568 or ctx.get("gid") != 568:
        errors.append(f"truenas/app.yaml: expected run_as_context uid/gid 568 (TrueNAS apps), got {ctx!r}")

    questions = parse_yaml(ROOT / "truenas/apps/ourdays/questions.yaml")
    q_list = questions.get("questions") or []
    q_vars = {q.get("variable") for q in q_list}
    for req in ("ourdays", "network", "storage", "resources"):
        if req not in q_vars:
            errors.append(f"truenas/questions.yaml: missing question group {req!r}")

    defined_vars: set[str] = set()

    def collect_vars(items: list, prefix: str = "") -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("variable")
            if not name:
                continue
            full = f"{prefix}.{name}" if prefix else str(name)
            defined_vars.add(full)
            attrs = (item.get("schema") or {}).get("attrs")
            if isinstance(attrs, list):
                collect_vars(attrs, full)

    collect_vars(q_list)

    def check_portal_refs(node: object, where: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                check_portal_refs(v, f"{where}.{k}")
        elif isinstance(node, list):
            for idx, v in enumerate(node):
                check_portal_refs(v, f"{where}[{idx}]")
        elif isinstance(node, str) and node.startswith("$variable-"):
            ref = node[len("$variable-"):]
            if ref not in defined_vars:
                errors.append(
                    f"truenas/questions.yaml: {where} references undefined variable {node!r} "
                    f"(not found in questions)"
                )

    check_portal_refs(questions.get("portals") or {}, "portals")

    compose = parse_yaml(ROOT / "truenas/apps/ourdays/templates/docker-compose.yaml")
    svc = (compose.get("services") or {}).get("ourdays") or {}
    if svc.get("image") != EXPECTED_IMAGE:
        errors.append(f"truenas/docker-compose.yaml: image is {svc.get('image')!r}, expected {EXPECTED_IMAGE!r}")
    if svc.get("user") != "568:568":
        errors.append(f"truenas/docker-compose.yaml: user must be '568:568', got {svc.get('user')!r}")
    if svc.get("read_only") is not True or "ALL" not in (svc.get("cap_drop") or []):
        errors.append("truenas/docker-compose.yaml: missing read_only or cap_drop: [ALL]")


def check_hygiene(errors: list[str]) -> None:
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        if ":latest" in text and path.suffix in (".xml", ".yml", ".yaml"):
            errors.append(f"{rel}: template must pin release tag, not :latest")
        hit = PRIVATE_IP_RE.search(text)
        if hit:
            errors.append(f"{rel}: contains hardcoded private IP {hit.group(0)!r}")


def main() -> int:
    errors: list[str] = []
    check_unraid(errors)
    check_casaos(errors)
    check_truenas(errors)
    check_hygiene(errors)
    if errors:
        print(f"FAIL ({len(errors)} issue(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("OK: Unraid XML, CasaOS/ZimaOS Compose, and TrueNAS Apps YAML drafts validated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
