#!/usr/bin/env python3
"""Move whole definitions of one Python file into new files, and prove that nothing else changed.

    python3 scripts/move_code.py scripts/moves/PLAN.py                 do the move in this checkout
    python3 scripts/move_code.py scripts/moves/PLAN.py --check COMMIT  prove that this checkout is COMMIT plus the plan

A plan is a Python file with three names:

    SOURCE   the file that becomes smaller
    MOVES    {new file: (its first lines, [names of the definitions, any order])}
    EDITS    [(file, old text, new text)], the lines that must change because of the move: imports, tests, documentation.
             A fourth value says how often the old text is there, when it is not once.

The definitions keep their text and their order. Every old text must be there exactly that often, or the plan stops and
writes nothing. So the same plan can run again on a newer commit: where that commit changed a moved definition, the new
text is moved; where it changed a line of EDITS, the plan says which one.

--check does the move again on COMMIT, in memory. It compares every file with this checkout, and it compares all
definitions before and after: each must be there once, with the same text. Standard library only."""
import argparse
import ast
import collections
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def names(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [t.id for t in targets if isinstance(t, ast.Name)]
    return []


def blocks(text):
    """[(names, first line, line after the last)] of the statements of a file. A comment above belongs to what follows."""
    lines = text.split('\n')
    found = []
    end = 0
    for node in ast.parse(text).body:
        start = min([node.lineno, *(d.lineno for d in getattr(node, 'decorator_list', []))]) - 1
        if found and start < end:                     # two statements on one line move together or not at all
            found[-1][0].extend(names(node))
            end = found[-1][2] = node.end_lineno
            continue
        while start > end and lines[start - 1].startswith('#'):
            start -= 1
        found.append([names(node), start, node.end_lineno])
        end = node.end_lineno
    return found


def definitions(text):
    """The text of every function, class and constant of a file, as a list: the same one twice is found twice."""
    lines = text.split('\n')
    return [(','.join(who), '\n'.join(lines[a:b])) for who, a, b in blocks(text) if who]


def move(plan, read):
    """{file: new text} for a plan. `read` gives the text of a file as it is now."""
    source = read(plan['SOURCE'])
    lines = source.split('\n')
    place = {}
    for target, (_, wanted) in plan['MOVES'].items():
        for name in wanted:
            if name in place:
                raise SystemExit(f'{name} is named twice in the plan')
            place[name] = target
    parts = collections.defaultdict(list)
    gone = set()
    seen = collections.Counter()
    for who, start, end in blocks(source):
        seen.update(who)
        targets = {place.get(name) for name in who}
        if targets <= {None}:
            continue
        if len(targets) > 1:
            raise SystemExit(f'{who} stand on one line and cannot go to different files')
        parts[targets.pop()].append('\n'.join(lines[start:end]))
        gone.update(range(start, end))
        after = end
        while after < len(lines) and not lines[after].strip():        # the empty lines behind it go too
            gone.add(after)
            after += 1
    wrong = [name for name in place if seen[name] != 1]
    if wrong:
        raise SystemExit(f'Not exactly once in {plan["SOURCE"]}: {", ".join(wrong)}')
    result = {plan['SOURCE']: '\n'.join(line for i, line in enumerate(lines) if i not in gone)}
    for target, (head, _) in plan['MOVES'].items():
        result[target] = head.strip('\n') + '\n\n\n' + '\n\n'.join(parts[target]) + '\n'
    problems = []
    for file, old, new, *times in plan['EDITS']:
        text = result.get(file)
        if text is None:
            text = read(file)
        if text.count(old) != (times or [1])[0]:
            problems.append(f'{file}: found {text.count(old)} times: {old.strip()[:100]!r}')
            continue
        result[file] = text.replace(old, new)
    if problems:
        raise SystemExit('Nothing was written.\n' + '\n'.join(problems))
    return result


def at(commit):
    def read(file):
        return subprocess.run(['git', '-C', str(ROOT), 'show', f'{commit}:{file}'], check=True,
                              capture_output=True).stdout.decode('utf-8')
    return read


def here(file):
    return (ROOT / file).read_bytes().decode('utf-8')


def check(plan, commit):
    before = at(commit)
    problems = [f'{file} is not what the plan makes of {commit}'
                for file, text in move(plan, before).items() if here(file) != text]
    files = [plan['SOURCE'], *plan['MOVES']]
    old = collections.Counter(definitions(before(plan['SOURCE'])))
    new = collections.Counter(d for file in files for d in definitions(here(file)))
    edited = {name for name, _ in (old - new)} & {name for name, _ in (new - old)}
    problems += [f'{name} is lost' for name, _ in (old - new) if name not in edited]
    print(f'{commit}: {sum(old.values())} definitions in {plan["SOURCE"]}')
    for file in files:
        print(f'  {len(definitions(here(file))):4}  {len(here(file).encode()) // 1024:4} KB  {file}')
    print('Same text, there once:', sum((old & new).values()))
    print('Changed inside, by a line of EDITS:', ', '.join(sorted(edited)) or 'none')
    print('New:', ', '.join(sorted(name for name, _ in (new - old) if name not in edited)) or 'none')
    if problems:
        raise SystemExit('\n'.join(problems))
    print('OK')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('plan', type=Path)
    parser.add_argument('--check', metavar='COMMIT')
    args = parser.parse_args()
    plan = runpy.run_path(str(args.plan))
    if args.check:
        return check(plan, args.check)
    for file, text in move(plan, here).items():
        (ROOT / file).write_bytes(text.encode('utf-8'))
        print('wrote', file)


if __name__ == '__main__':
    sys.exit(main())
