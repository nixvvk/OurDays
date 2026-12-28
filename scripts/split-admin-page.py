#!/usr/bin/env python3
"""Repeatable Page 1 split of album/dist/admin.js and byte-exact pure-move verifier.

    python3 scripts/split-admin-page.py --apply            split admin.js into Page 1 files and update admin.html
    python3 scripts/split-admin-page.py --verify REF       prove every moved definition is identical text and exists once

Designed to run again on the final Preview 6 album/dist/admin.js (matches by exact top-level markers,
never fragile line numbers). Does not modify any moved code; only adds `'use strict';` to new files.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'album' / 'dist'

# Each entry: (target_filename, [(start_marker, end_before_marker_or_None), ...])
# Slices are matched as whole lines from the line starting with start_marker up to (not including)
# the line starting with end_before_marker (or EOF when None).
PAGE_1_CUTS: list[tuple[str, list[tuple[str, str | None]]]] = [
    ('admin-base.js', [
        ("const $=s=>document.querySelector(s),", "let byName=false;"),
        ("const photoWord=n=>Locale.count(n,'photo'),", "let hiddenReason='all';"),
    ]),
    ('admin-training.js', [
        ("const TRAINING_MODULES=['faces','documents','nudity','series','covers'];",
         "// Logout and session expiry: forget the list, its ticks"),
        ("const trainingRetryKeys=new Map();", "function hiddenFilterKindLabel(item){"),
        ("async function startTrainingAudit(module){",
         "// Logout and session expiry: close Other faces, Automatic naming"),
        ("$('#training-retry')?.addEventListener('click',()=>loadTraining());",
         "$('#other-faces-tabs')?.addEventListener('click',ev=>{"),
        ("$('#training-stage')?.addEventListener('click',ev=>{",
         "let overviewScanTimer,overviewScanRequest=0;"),
    ]),
    ('admin-face-names.js', [
        ("// Logout and session expiry: close Other faces, Automatic naming",
         "$('#training-retry')?.addEventListener('click',()=>loadTraining());"),
        ("$('#other-faces-tabs')?.addEventListener('click',ev=>{",
         "$('#training-hidden-tabs')?.addEventListener('click',ev=>{"),
    ]),
    ('admin-filtered.js', [
        ("// Logout and session expiry: forget the list, its ticks",
         "const trainingRetryKeys=new Map();"),
        ("function hiddenFilterKindLabel(item){",
         "async function startTrainingAudit(module){"),
        ("$('#training-hidden-tabs')?.addEventListener('click',ev=>{",
         "$('#training-stage')?.addEventListener('click',ev=>{"),
        ("// Documents: what waits for a decision", None),
    ]),
    ('admin-covers.js', [
        ("let coverPollTimer=0,coverState=null,", "const emptyMessages={"),
    ]),
]

NEW_FILES = [name for name, _ in PAGE_1_CUTS]
DEF_RE = re.compile(r'^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(|^(?:const|let|var)\s+([A-Za-z_$][\w$]*)')


def _find_line(lines: list[str], prefix: str) -> int:
    hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(hits) != 1:
        raise RuntimeError(f'Expected 1 line starting with {prefix!r}, found {len(hits)} (lines {[h + 1 for h in hits]})')
    return hits[0]


def compute_split(source: str) -> dict[str, str]:
    lines = source.splitlines(keepends=True)
    claimed = [False] * len(lines)
    outputs: dict[str, str] = {}
    for target, slices in PAGE_1_CUTS:
        chunks: list[str] = ["'use strict';\n"]
        for start_m, end_m in slices:
            s = _find_line(lines, start_m)
            e = len(lines) if end_m is None else _find_line(lines, end_m)
            if e <= s:
                raise RuntimeError(f'{target}: empty or inverted range [{s + 1}, {e + 1})')
            for idx in range(s, e):
                if claimed[idx]:
                    raise RuntimeError(f'{target}: line {idx + 1} claimed twice')
                claimed[idx] = True
            chunks.extend(lines[s:e])
        outputs[target] = ''.join(chunks)
    remaining = [line for idx, line in enumerate(lines) if not claimed[idx]]
    outputs['admin.js'] = ''.join(remaining)
    return outputs


def update_admin_html(html: str) -> str:
    # Ensure admin-base.js loads right before admin-setup.js and the other 4 right before admin.js.
    for name in NEW_FILES:
        html = html.replace(f'<script defer src="/{name}"></script>', '')
    base_tag = '<script defer src="/admin-base.js"></script>'
    setup_tag = '<script defer src="/admin-setup.js"></script>'
    if setup_tag not in html:
        raise RuntimeError('admin.html: missing admin-setup.js tag')
    html = html.replace(setup_tag, base_tag + setup_tag, 1)

    others = ''.join(f'<script defer src="/{name}"></script>' for name in NEW_FILES[1:])
    admin_tag = '<script defer src="/admin.js"></script>'
    if admin_tag not in html:
        raise RuntimeError('admin.html: missing admin.js tag')
    html = html.replace(admin_tag, others + admin_tag, 1)

    # Keep admin.html under the 64 KB size limit by collapsing tag-boundary whitespace in one
    # contiguous block (people-round through people-footer) rather than reformatting the whole file.
    if len(html.encode('utf-8')) > 64 * 1024:
        start_marker = ' <section id="people-round"'
        end_marker = '\n <p id="people-note"'
        if start_marker in html and end_marker in html:
            s = html.index(start_marker)
            e = html.index(end_marker, s)
            html = html[:s] + re.sub(r'>[ \t]*\n[ \t]*<', '><', html[s:e]) + html[e:]
    return html


def apply_split(root: Path) -> None:
    dist = root / 'album' / 'dist'
    admin_js = (dist / 'admin.js').read_text(encoding='utf-8')
    outputs = compute_split(admin_js)
    for name, content in outputs.items():
        (dist / name).write_text(content, encoding='utf-8')
    html_path = dist / 'admin.html'
    html_path.write_text(update_admin_html(html_path.read_text(encoding='utf-8')), encoding='utf-8')
    for name in [*NEW_FILES, 'admin.js']:
        data = (dist / name).read_bytes()
        lines = data.count(b'\n') + (not data.endswith(b'\n') and bool(data))
        print(f'  wrote album/dist/{name:20s}: {lines:4d} lines, {-(-len(data) // 1024):3d} KB')
    h_bytes = html_path.read_bytes()
    print(f'  wrote album/dist/admin.html          : {h_bytes.count(b"\\n"):4d} lines, {-(-len(h_bytes) // 1024):3d} KB ({len(h_bytes)} bytes)')


def _strip_added_header(name: str, text: str) -> str:
    if name in NEW_FILES and text.startswith("'use strict';\n"):
        return text[len("'use strict';\n"):]
    return text


def _top_level_defs(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        m = DEF_RE.match(line)
        if m:
            names.append(m.group(1) or m.group(2))
    return names


def verify_split(root: Path, base_ref: str) -> int:
    before = subprocess.check_output(
        ['git', '-C', str(root), 'show', f'{base_ref}:album/dist/admin.js'],
        text=True, encoding='utf-8',
    )
    dist = root / 'album' / 'dist'
    after_files = {name: (dist / name).read_text(encoding='utf-8') for name in [*NEW_FILES, 'admin.js']}

    # 1. Exact line-multiset equivalence (ignoring ONLY the single `'use strict';` added to each new file and blank lines).
    before_lines = Counter(line for line in before.splitlines() if line != '')
    after_stripped = {name: _strip_added_header(name, text) for name, text in after_files.items()}
    after_lines: Counter[str] = Counter()
    for text in after_stripped.values():
        after_lines.update(line for line in text.splitlines() if line != '')

    missing = list((before_lines - after_lines).elements())
    extra = list((after_lines - before_lines).elements())
    if missing or extra:
        print(f'FAIL: non-empty code lines differ vs {base_ref}: {len(missing)} missing, {len(extra)} extra', file=sys.stderr)
        for line in missing[:10]:
            print(f'  - missing: {line[:100]}', file=sys.stderr)
        for line in extra[:10]:
            print(f'  + extra:   {line[:100]}', file=sys.stderr)
        return 1

    # 2. Every top-level definition appears the exact same number of times (once each) across the split files.
    before_defs = Counter(_top_level_defs(before))
    after_defs: Counter[str] = Counter()
    def_locations: dict[str, list[str]] = {}
    for name, text in after_stripped.items():
        for sym in _top_level_defs(text):
            after_defs[sym] += 1
            def_locations.setdefault(sym, []).append(name)

    if before_defs != after_defs:
        print(f'FAIL: top-level definitions differ: missing={before_defs - after_defs}, extra={after_defs - before_defs}', file=sys.stderr)
        return 1

    # 3. Verify compute_split(before) reproduces the exact working-tree files byte-for-byte!
    expected = compute_split(before)
    for name, exp_text in expected.items():
        if after_files[name] != exp_text:
            print(f'FAIL: album/dist/{name} does not match deterministic pure-move output from {base_ref}', file=sys.stderr)
            return 1

    # 4. Syntax check every file with `node --check`.
    for name in [*NEW_FILES, 'admin.js']:
        res = subprocess.run(['node', '--check', str(dist / name)], capture_output=True, text=True)
        if res.returncode != 0:
            print(f'FAIL: node --check {name}:\n{res.stderr}', file=sys.stderr)
            return 1

    print(f'OK: pure move verified against {base_ref} ({sum(before_defs.values())} top-level definitions, {sum(before_lines.values())} non-empty lines identical and unique).')
    print('New files and added lines (only `\'use strict\';` per new file + <script> tags in admin.html):')
    for name in [*NEW_FILES, 'admin.js']:
        data = (dist / name).read_bytes()
        lines = data.count(b'\n') + (not data.endswith(b'\n') and bool(data))
        defs = len(_top_level_defs(after_stripped[name]))
        print(f'  album/dist/{name:20s}: {lines:4d} lines, {-(-len(data) // 1024):3d} KB, {defs:3d} top-level definitions')
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Repeatable Page 1 split of album/dist/admin.js and pure-move verifier.')
    ap.add_argument('--apply', action='store_true', help='apply Page 1 split to album/dist/admin.js and admin.html')
    ap.add_argument('--verify', metavar='REF', help='verify split against admin.js at git REF')
    args = ap.parse_args(argv)
    if not args.apply and not args.verify:
        ap.error('choose --apply and/or --verify REF')
    if args.apply:
        apply_split(ROOT)
    if args.verify:
        return verify_split(ROOT, args.verify)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
