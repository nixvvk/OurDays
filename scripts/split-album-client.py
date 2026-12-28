#!/usr/bin/env python3
"""Repeatable pure-move split of windows/Import/AlbumClient.cs into partial class files and verifier.

    python3 scripts/split-album-client.py --apply          split AlbumClient.cs into partial class files
    python3 scripts/split-album-client.py --verify REF     prove every moved line and member is identical text and exists once

Matches slices by exact member markers (no fragile line numbers). Does not alter any moved code;
only adds `using`, `namespace OurDays.Import;`, and `public sealed partial class AlbumClient { ... }` wrappers.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IMPORT_DIR = ROOT / 'windows' / 'Import'

# Each entry: (filename, required_usings, [(start_marker, end_before_marker), ...])
CUTS: list[tuple[str, list[str], list[tuple[str, str]]]] = [
    (
        'AlbumClient.Admin.cs',
        ['System.Net', 'System.Text.Json', 'System.Text.RegularExpressions'],
        [('    private static string CookieHeader(string adminCookie) =>',
          '    private (string? Sha, SkipReason? Skip) ComputeShaResilient(')],
    ),
    (
        'AlbumClient.Exact.cs',
        ['System.Net'],
        [('    private (string? Sha, SkipReason? Skip) ComputeShaResilient(',
          '    private static bool SameAlbumDestination(')],
    ),
    (
        'AlbumClient.Delivery.cs',
        ['System.Net', 'System.Text.RegularExpressions'],
        [('    private async Task<bool> TryEnqueueBatch(',
          '    private static HttpContent BatchCreateBody(')],
    ),
    (
        'AlbumClient.State.cs',
        ['System.Net', 'System.Security.Cryptography', 'System.Text.RegularExpressions'],
        [('    private static HttpContent BatchCreateBody(',
          '    public async Task<Summary> Send(')],
    ),
]

NEW_FILES = [name for name, _, _ in CUTS]
MEMBER_RE = re.compile(
    r'^    (?:public|internal|private)\s+(?:static\s+)?(?:sealed\s+)?(?:async\s+)?'
    r'(?:record|class|struct|enum|[^\s(]+\s+[A-Za-z_]\w*\s*(?:<[^>]+>)?\s*\()'
)


def _find_line(lines: list[str], prefix: str) -> int:
    hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(hits) != 1:
        raise RuntimeError(f'Expected 1 line starting with {prefix!r}, found {len(hits)} (lines {[h + 1 for h in hits]})')
    return hits[0]


def _wrap_partial(usings: list[str], body_lines: list[str]) -> str:
    # Trim leading/trailing blank lines inside the partial class body for clean formatting.
    while body_lines and body_lines[0].strip() == '':
        body_lines = body_lines[1:]
    while body_lines and body_lines[-1].strip() == '':
        body_lines = body_lines[:-1]
    header = ''.join(f'using {u};\n' for u in usings)
    if header:
        header += '\n'
    header += 'namespace OurDays.Import;\n\npublic sealed partial class AlbumClient\n{\n'
    return header + ''.join(body_lines) + '}\n'


def _strip_partial_wrapper(name: str, text: str) -> str:
    if name not in NEW_FILES:
        return text
    lines = text.splitlines(keepends=True)
    marker = 'public sealed partial class AlbumClient\n'
    idx = lines.index(marker)
    assert lines[idx + 1] == '{\n' and lines[-1] == '}\n', f'Unexpected wrapper in {name}'
    return ''.join(lines[idx + 2:-1])


def _check_balanced_braces(name: str, text: str) -> None:
    depth = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ''
        if ch == '/' and nxt == '/':
            i = text.find('\n', i)
            if i == -1:
                break
            continue
        if ch == '/' and nxt == '*':
            end = text.find('*/', i + 2)
            if end == -1:
                raise RuntimeError(f'{name}: unterminated block comment')
            i = end + 2
            continue
        if ch == '@' and nxt == '"':
            i += 2
            while i < n:
                if text[i] == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == '\\':
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            i += 1
            while i < n:
                if text[i] == '\\':
                    i += 2
                    continue
                if text[i] == "'":
                    i += 1
                    break
                i += 1
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth < 0:
                raise RuntimeError(f'{name}: negative brace depth')
        i += 1
    if depth != 0:
        raise RuntimeError(f'{name}: unbalanced braces (final depth {depth})')


def compute_split(source: str) -> dict[str, str]:
    lines = source.splitlines(keepends=True)
    claimed = [False] * len(lines)
    outputs: dict[str, str] = {}
    for target, usings, slices in CUTS:
        body: list[str] = []
        for start_m, end_m in slices:
            s = _find_line(lines, start_m)
            e = _find_line(lines, end_m)
            if e <= s:
                raise RuntimeError(f'{target}: empty or inverted range [{s + 1}, {e + 1})')
            for idx in range(s, e):
                if claimed[idx]:
                    raise RuntimeError(f'{target}: line {idx + 1} claimed twice')
                claimed[idx] = True
            body.extend(lines[s:e])
        outputs[target] = _wrap_partial(usings, body)
    remaining: list[str] = []
    for idx, line in enumerate(lines):
        if claimed[idx]:
            continue
        # Collapse consecutive blank lines left behind at cut boundaries.
        if line.strip() == '' and remaining and remaining[-1].strip() == '':
            continue
        remaining.append(line)
    outputs['AlbumClient.cs'] = ''.join(remaining)
    return outputs


def apply_split(root: Path) -> None:
    imp = root / 'windows' / 'Import'
    src = (imp / 'AlbumClient.cs').read_text(encoding='utf-8')
    outputs = compute_split(src)
    for name, content in outputs.items():
        _check_balanced_braces(name, content)
        (imp / name).write_text(content, encoding='utf-8')
    for name in [*NEW_FILES, 'AlbumClient.cs']:
        data = (imp / name).read_bytes()
        nlines = data.count(b'\n') + (not data.endswith(b'\n') and bool(data))
        print(f'  wrote windows/Import/{name:24s}: {nlines:4d} lines, {-(-len(data) // 1024):3d} KB')


def _members(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if MEMBER_RE.match(line)]


def verify_split(root: Path, base_ref: str) -> int:
    before = subprocess.check_output(
        ['git', '-C', str(root), 'show', f'{base_ref}:windows/Import/AlbumClient.cs'],
        text=True, encoding='utf-8',
    )
    imp = root / 'windows' / 'Import'
    after_files = {name: (imp / name).read_text(encoding='utf-8') for name in [*NEW_FILES, 'AlbumClient.cs']}

    for name, text in after_files.items():
        _check_balanced_braces(name, text)

    before_lines = Counter(line for line in before.splitlines() if line.strip() != '')
    after_stripped = {name: _strip_partial_wrapper(name, text) for name, text in after_files.items()}
    after_lines: Counter[str] = Counter()
    for text in after_stripped.values():
        after_lines.update(line for line in text.splitlines() if line.strip() != '')

    missing = list((before_lines - after_lines).elements())
    extra = list((after_lines - before_lines).elements())
    if missing or extra:
        print(f'FAIL: non-empty lines differ vs {base_ref}: {len(missing)} missing, {len(extra)} extra', file=sys.stderr)
        for line in missing[:10]:
            print(f'  - missing: {line[:100]}', file=sys.stderr)
        for line in extra[:10]:
            print(f'  + extra:   {line[:100]}', file=sys.stderr)
        return 1

    before_members = Counter(_members(before))
    after_members: Counter[str] = Counter()
    for text in after_stripped.values():
        after_members.update(_members(text))
    if before_members != after_members:
        print(f'FAIL: class members differ vs {base_ref}', file=sys.stderr)
        return 1

    expected = compute_split(before)
    for name, exp_text in expected.items():
        if after_files[name] != exp_text:
            print(f'FAIL: windows/Import/{name} does not match deterministic pure-move output from {base_ref}', file=sys.stderr)
            return 1

    print(f'OK: pure move verified against {base_ref} ({sum(before_members.values())} class members, {sum(before_lines.values())} non-empty lines identical and unique).')
    print('New files and added lines (only using/namespace/partial class wrappers):')
    for name in [*NEW_FILES, 'AlbumClient.cs']:
        data = (imp / name).read_bytes()
        nlines = data.count(b'\n') + (not data.endswith(b'\n') and bool(data))
        mcount = len(_members(after_stripped[name]))
        print(f'  windows/Import/{name:24s}: {nlines:4d} lines, {-(-len(data) // 1024):3d} KB, {mcount:2d} class members')
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Repeatable pure-move split of windows/Import/AlbumClient.cs and verifier.')
    ap.add_argument('--apply', action='store_true', help='apply split to windows/Import/AlbumClient.cs')
    ap.add_argument('--verify', metavar='REF', help='verify split against AlbumClient.cs at git REF')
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
