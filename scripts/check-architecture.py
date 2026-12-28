#!/usr/bin/env python3
"""Guard architectural boundaries so new changes do not widen existing coupling.

    python3 scripts/check-architecture.py                    fail only on NEW violations
    python3 scripts/check-architecture.py --write            shorten architecture-exceptions.txt after fixes
    python3 scripts/check-architecture.py --moved OLD NEW    carry OLD's existing exceptions to NEW after a split

Four rules are checked against scripts/architecture-exceptions.txt:
  1. Top-level import loops in album/hosting/*.py (tracked separately from function-local loops).
  2. Function-local import loops in album/hosting/*.py (modules in an SCC of size > 1).
  3. Table write ownership: INSERT/REPLACE/UPDATE/DELETE in album/hosting/*.py on a table owned
     by another file.
  4. Layer boundary: non-test files in album/recognition/ importing hosting.

--write only removes exceptions that are no longer violated; it never adds new exceptions.
"""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
LIST = 'scripts/architecture-exceptions.txt'

CREATE_RE = re.compile(
    r'\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([a-zA-Z_][a-zA-Z0-9_]*)',
    re.IGNORECASE,
)
WRITE_RES = (
    re.compile(r'\bINSERT(?:\s+OR\s+[A-Z]+)?\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)', re.IGNORECASE),
    re.compile(r'\bREPLACE\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)', re.IGNORECASE),
    re.compile(r'\bUPDATE(?:\s+OR\s+[A-Z]+)?\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+SET\b', re.IGNORECASE),
    re.compile(r'\bDELETE\s+FROM\s+([a-zA-Z_][a-zA-Z0-9_]*)', re.IGNORECASE),
)

HEADER = (
    '# Existing architecture exceptions when check-architecture.py began.',
    '# New violations fail the check. After fixing an exception, shorten this list with:',
    '#   python3 scripts/check-architecture.py --write',
    '# --write only removes fixed entries; it never adds new exceptions.',
    '#',
    '# Kinds:',
    '#   top-cycle <hosting-module>             top-level import loop in album/hosting/',
    '#   cycle <hosting-module>                 function-local import loop in album/hosting/',
    '#   table-owner <table> <owner-file>       canonical owner when >1 file defines CREATE TABLE',
    '#   table-write <table> <writer-file>      non-owner file writing to <table>',
    '#   recognition-hosting <relative-path>    non-test file in album/recognition/ importing hosting',
)


def _hosting_files(root: Path) -> list[Path]:
    hosting = root / 'album' / 'hosting'
    if not hosting.is_dir():
        return []
    return sorted(
        p for p in hosting.glob('*.py')
        if p.name != '__init__.py' and not p.name.startswith('test')
    )


def _recognition_files(root: Path) -> list[Path]:
    rec = root / 'album' / 'recognition'
    if not rec.is_dir():
        return []
    return sorted(
        p for p in rec.rglob('*.py')
        if p.name != '__init__.py' and not p.name.startswith('test_') and not p.name.endswith('_test.py')
    )


def _parse_file(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding='utf-8'), filename=str(path))


def _hosting_import_graph(files: list[Path], *, include_local: bool) -> dict[str, set[str]]:
    mods = {p.stem for p in files}
    edges: dict[str, set[str]] = {m: set() for m in mods}
    for path in files:
        tree = _parse_file(path)

        def walk(node: ast.AST) -> None:
            if not include_local and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = alias.name.split('.')
                    target = parts[1] if parts[0] == 'hosting' and len(parts) > 1 else parts[0]
                    if target in mods and target != path.stem:
                        edges[path.stem].add(target)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ''
                if node.level > 0:
                    if mod:
                        target = mod.split('.')[0]
                        if target in mods and target != path.stem:
                            edges[path.stem].add(target)
                    else:
                        for alias in node.names:
                            if alias.name in mods and alias.name != path.stem:
                                edges[path.stem].add(alias.name)
                else:
                    parts = mod.split('.')
                    if parts[0] == 'hosting':
                        if len(parts) > 1 and parts[1] in mods and parts[1] != path.stem:
                            edges[path.stem].add(parts[1])
                        elif len(parts) == 1:
                            for alias in node.names:
                                if alias.name in mods and alias.name != path.stem:
                                    edges[path.stem].add(alias.name)
                    elif parts[0] in mods and parts[0] != path.stem:
                        edges[path.stem].add(parts[0])
            for child in ast.iter_child_nodes(node):
                walk(child)

        walk(tree)
    return edges


def _sccs(edges: dict[str, set[str]]) -> list[list[str]]:
    counter = [0]
    stack: list[str] = []
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    comps: list[list[str]] = []

    def connect(v: str) -> None:
        index[v] = lowlink[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(edges.get(v, ())):
            if w not in index:
                connect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], index[w])
        if lowlink[v] == index[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                comps.append(sorted(comp))

    for node in sorted(edges):
        if node not in index:
            connect(node)
    return sorted(comps)


def _string_literals(path: Path) -> list[str]:
    tree = _parse_file(path)
    doc_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                doc_ids.add(id(node.body[0].value))
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids
    ]


def scan(root: Path, explicit_owners: dict[str, str] | None = None) -> dict:
    """Inspect root and return current cycles, table ownership/writes, and recognition->hosting imports."""
    hosting_files = _hosting_files(root)
    top_graph = _hosting_import_graph(hosting_files, include_local=False)
    all_graph = _hosting_import_graph(hosting_files, include_local=True)
    top_sccs = _sccs(top_graph)
    all_sccs = _sccs(all_graph)
    top_cycle = {m for comp in top_sccs for m in comp}
    all_cycle = {m for comp in all_sccs for m in comp}

    creators: dict[str, set[str]] = defaultdict(set)
    file_strings = {p.name: _string_literals(p) for p in hosting_files}
    for name, literals in file_strings.items():
        for text in literals:
            for match in CREATE_RE.finditer(text):
                creators[match.group(1)].add(name)

    owners: dict[str, str] = {}
    for table, files in creators.items():
        if explicit_owners and table in explicit_owners:
            owners[table] = explicit_owners[table]
        else:
            owners[table] = sorted(files)[0]

    table_writes: set[tuple[str, str]] = set()
    for name, literals in file_strings.items():
        for text in literals:
            for pattern in WRITE_RES:
                for match in pattern.finditer(text):
                    table = match.group(1)
                    if table in owners and name != owners[table]:
                        table_writes.add((table, name))

    rec_imports: dict[str, list[str]] = {}
    for path in _recognition_files(root):
        tree = _parse_file(path)
        targets: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'hosting' or alias.name.startswith('hosting.'):
                        targets.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ''
                if mod == 'hosting' or mod.startswith('hosting.'):
                    targets.append(mod)
        if targets:
            rel = path.relative_to(root).as_posix()
            rec_imports[rel] = sorted(set(targets))

    return {
        'hosting_count': len(hosting_files),
        'table_count': len(owners),
        'owners': owners,
        'creators': creators,
        'top_graph': top_graph,
        'all_graph': all_graph,
        'top_cycle': top_cycle,
        'all_cycle': all_cycle,
        'table_writes': table_writes,
        'recognition_hosting': rec_imports,
    }


def load_exceptions(root: Path) -> dict:
    """Parse scripts/architecture-exceptions.txt."""
    path = root / LIST
    data = {
        'top_cycle': set(),
        'cycle': set(),
        'table_owners': {},
        'table_writes': set(),
        'recognition_hosting': set(),
    }
    if not path.is_file():
        return data
    for lineno, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split()
        kind = parts[0]
        if kind == 'top-cycle' and len(parts) == 2:
            data['top_cycle'].add(parts[1])
        elif kind == 'cycle' and len(parts) == 2:
            data['cycle'].add(parts[1])
        elif kind == 'table-owner' and len(parts) == 3:
            data['table_owners'][parts[1]] = parts[2]
        elif kind == 'table-write' and len(parts) == 3:
            data['table_writes'].add((parts[1], parts[2]))
        elif kind == 'recognition-hosting' and len(parts) == 2:
            data['recognition_hosting'].add(parts[1])
        else:
            raise ValueError(f'{LIST}:{lineno}: invalid entry {raw!r}')
    return data


def problems(found: dict, allowed: dict) -> list[str]:
    out: list[str] = []
    for mod in sorted(found['top_cycle'] - allowed['top_cycle']):
        peers = sorted(found['top_graph'].get(mod, ()) & found['top_cycle'])
        out.append(
            f"album/hosting/{mod}.py is in a TOP-LEVEL import loop (imports: {', '.join(peers) or '?'}). "
            f"Extract shared code into a lower-level module without cycles, or pass dependencies in."
        )
    for mod in sorted(found['all_cycle'] - allowed['cycle']):
        peers = sorted(found['all_graph'].get(mod, ()) & found['all_cycle'])
        out.append(
            f"album/hosting/{mod}.py joined the hosting import loop (imports: {', '.join(peers) or '?'}). "
            f"Keep new modules acyclic: extract shared helpers into a lower-level module or pass callbacks/objects."
        )
    for table, writer in sorted(found['table_writes'] - allowed['table_writes']):
        owner = found['owners'][table]
        out.append(
            f"album/hosting/{writer} writes to table '{table}' owned by album/hosting/{owner}. "
            f"Call a write helper in {owner} instead of running SQL against '{table}' directly."
        )
    for rel in sorted(set(found['recognition_hosting']) - allowed['recognition_hosting']):
        targets = ', '.join(found['recognition_hosting'][rel])
        out.append(
            f"{rel} imports hosting ({targets}). "
            f"Keep album/recognition independent of album/hosting: pass plain data, paths, or callbacks from the caller."
        )
    return out


def shortened(found: dict, allowed: dict) -> dict:
    """Keep only exceptions that are still present; never add new exceptions."""
    return {
        'top_cycle': allowed['top_cycle'] & found['top_cycle'],
        'cycle': allowed['cycle'] & found['all_cycle'],
        'table_owners': {
            t: o for t, o in allowed['table_owners'].items()
            if t in found['creators'] and len(found['creators'][t]) > 1
        },
        'table_writes': allowed['table_writes'] & found['table_writes'],
        'recognition_hosting': allowed['recognition_hosting'] & set(found['recognition_hosting']),
    }


def stale_count(found: dict, allowed: dict) -> int:
    shrunk = shortened(found, allowed)
    return (
        len(allowed['top_cycle'] - shrunk['top_cycle'])
        + len(allowed['cycle'] - shrunk['cycle'])
        + len(set(allowed['table_owners']) - set(shrunk['table_owners']))
        + len(allowed['table_writes'] - shrunk['table_writes'])
        + len(allowed['recognition_hosting'] - shrunk['recognition_hosting'])
    )


def format_exceptions(data: dict) -> str:
    lines = list(HEADER)
    if data['top_cycle']:
        lines.append('')
        lines.extend(f'top-cycle {m}' for m in sorted(data['top_cycle']))
    if data['cycle']:
        lines.append('')
        lines.extend(f'cycle {m}' for m in sorted(data['cycle']))
    if data['table_owners']:
        lines.append('')
        lines.extend(f'table-owner {t} {o}' for t, o in sorted(data['table_owners'].items()))
    if data['table_writes']:
        lines.append('')
        lines.extend(f'table-write {t} {w}' for t, w in sorted(data['table_writes']))
    if data['recognition_hosting']:
        lines.append('')
        lines.extend(f'recognition-hosting {p}' for p in sorted(data['recognition_hosting']))
    return '\n'.join(lines) + '\n'


def write_exceptions(root: Path, data: dict) -> None:
    (root / LIST).write_text(format_exceptions(data), encoding='utf-8')


def _norm_hosting_file(name: str) -> tuple[str, str]:
    p = Path(name)
    fname = p.name if p.suffix == '.py' else p.name + '.py'
    return fname, Path(fname).stem


def carry_moved(found: dict, allowed: dict, moves: list[tuple[str, str]]) -> tuple[dict, list[str]]:
    """Carry existing exceptions from OLD to NEW when code splits across files.

    For NEW, adds only entries that OLD already had (or owned for table writes) and that NEW
    actually needs in `found`. OLD keeps an entry only if OLD still needs it. Any write or
    loop that OLD never had is NOT added and remains a violation.
    """
    updated = {
        'top_cycle': set(allowed['top_cycle']),
        'cycle': set(allowed['cycle']),
        'table_owners': dict(allowed['table_owners']),
        'table_writes': set(allowed['table_writes']),
        'recognition_hosting': set(allowed['recognition_hosting']),
    }
    carried: list[str] = []
    for raw_old, raw_new in moves:
        old_file, old_mod = _norm_hosting_file(raw_old)
        new_file, new_mod = _norm_hosting_file(raw_new)
        if old_mod in allowed['top_cycle'] and new_mod in found['top_cycle'] and new_mod not in updated['top_cycle']:
            updated['top_cycle'].add(new_mod)
            carried.append(f'top-cycle {new_mod} (from {old_mod})')
        if old_mod in allowed['cycle'] and new_mod in found['all_cycle'] and new_mod not in updated['cycle']:
            updated['cycle'].add(new_mod)
            carried.append(f'cycle {new_mod} (from {old_mod})')
        for table, writer in sorted(found['table_writes']):
            owner = found['owners'].get(table)
            if writer == new_file and (table, new_file) not in updated['table_writes']:
                if (table, old_file) in allowed['table_writes']:
                    updated['table_writes'].add((table, new_file))
                    carried.append(f'table-write {table} {new_file} (from {old_file})')
                elif owner == old_file:
                    updated['table_writes'].add((table, new_file))
                    carried.append(f'table-write {table} {new_file} (from owner {old_file})')
            elif writer == old_file and owner == new_file and (table, old_file) not in updated['table_writes']:
                # CREATE TABLE moved from old_file to new_file while old_file still has a write.
                updated['table_writes'].add((table, old_file))
                carried.append(f'table-write {table} {old_file} (owner moved to {new_file})')
        old_rel = raw_old.lstrip('./')
        new_rel = raw_new.lstrip('./')
        if (old_rel in allowed['recognition_hosting']
                and new_rel in found['recognition_hosting']
                and new_rel not in updated['recognition_hosting']):
            updated['recognition_hosting'].add(new_rel)
            carried.append(f'recognition-hosting {new_rel} (from {old_rel})')
    return shortened(found, updated), carried


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description='Check architectural boundaries against allowed exceptions.')
    parser.add_argument('--write', action='store_true',
                        help='shorten architecture-exceptions.txt by removing fixed exceptions (never adds new ones)')
    parser.add_argument('--moved', nargs=2, action='append', metavar=('OLD', 'NEW'), default=[],
                        help='carry OLD exceptions to NEW after moving code (drops entries OLD no longer needs)')
    args = parser.parse_args(argv)
    allowed = load_exceptions(root)
    found = scan(root, explicit_owners=allowed['table_owners'])
    carried: list[str] = []
    if args.moved:
        allowed, carried = carry_moved(found, allowed, [tuple(pair) for pair in args.moved])
        write_exceptions(root, allowed)
        for item in carried:
            print(f'carried: {item}')
    elif args.write:
        write_exceptions(root, shortened(found, allowed))
    wrong = problems(found, allowed)
    removable = stale_count(found, allowed)
    for msg in wrong:
        print(msg)
    if removable and not args.write and not args.moved:
        print(f'Note: {removable} fixed exception(s) can be removed with: python3 scripts/check-architecture.py --write')
    print(
        f"{found['hosting_count']} hosting modules, {found['table_count']} tables, "
        f"{len(wrong)} new architecture violation(s)."
    )
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
