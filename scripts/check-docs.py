"""Check the product documentation against the code it describes.

    python3 scripts/check-docs.py            report problems, exit 1 if there are any
    python3 scripts/check-docs.py --write    also regenerate docs/llms.txt from the pages

Standard library only. Reads the checkout, starts nothing and sends nothing."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
TYPES = {'index', 'overview', 'part', 'flow', 'reference'}
KEYS = ['title', 'summary', 'type', 'audience', 'sources', 'verified']
problems = []


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


def say(path, text):
    problems.append(f'{path.relative_to(ROOT) if isinstance(path, Path) else path}: {text}')


def front(path):
    """The front matter of a page as a dict, or None for the older guides that have none."""
    text = path.read_text(encoding='utf-8')
    if not text.startswith('---\n'):
        return None
    head = text[4:text.index('\n---\n', 4)]
    out = {}
    for line in head.splitlines():
        key, _, value = line.partition(': ')
        value = value.strip()
        out[key] = [v.strip() for v in value[1:-1].split(',') if v.strip()] if value.startswith('[') else value.strip('"')
    return out


def without_code(text):
    return re.sub(r'`[^`\n]*`', '', re.sub(r'^```.*?^```', '', text, flags=re.S | re.M))


def anchors(path):
    """Heading anchors the way GitHub makes them."""
    found, seen = set(), {}
    for line in re.sub(r'^```.*?^```', '', path.read_text(encoding='utf-8'), flags=re.S | re.M).splitlines():
        m = re.match(r'#{1,6}\s+(.*?)\s*#*$', line)
        if not m:
            continue
        title = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', m[1]).replace('`', '').replace('*', '')
        slug = re.sub(r'[^\w\- ]', '', title.lower()).replace(' ', '-')
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        found.add(f'{slug}-{n}' if n else slug)
    return found


def check_links(path):
    for target in re.findall(r'\]\(([^)\s]+)\)', without_code(path.read_text(encoding='utf-8'))):
        if re.match(r'[a-z]+:', target):
            continue
        name, _, anchor = target.partition('#')
        file = (path.parent / name).resolve() if name else path
        if not file.exists():
            say(path, f'link to a missing file: {target}')
        elif anchor and file.suffix == '.md' and anchor not in anchors(file):
            say(path, f'link to a missing heading: {target}')


def check_page(path, meta):
    if list(meta) != KEYS:
        say(path, f'front matter keys are {list(meta)}, expected {KEYS}')
        return
    if meta['type'] not in TYPES:
        say(path, f"unknown type {meta['type']}")
    for source in meta['sources']:
        if not (ROOT / source).exists():
            say(path, f'source does not exist: {source}')
    text = path.read_text(encoding='utf-8')
    if len(re.findall(r'^```', text, flags=re.M)) % 2:
        say(path, 'a code block is not closed')
    if meta['type'] == 'flow' and '```mermaid' not in text:
        say(path, 'a flow page needs a diagram')


def check_covered(page, names, what):
    path = DOCS / page
    if not path.exists():
        return say(path, 'page is missing')
    text = path.read_text(encoding='utf-8')
    for name in sorted(names):
        if name not in text:
            say(path, f'{what} is not described: {name}')


def coverage():
    """Everything a reader would look up must be on its reference page."""
    service = read('album/hosting/shared_edits.py') + read('album/hosting/uploads.py')
    routes = {r.rstrip('/') for r in re.findall(r"'(/api/[a-z][a-z0-9/.-]*)'", service)}
    check_covered('reference/http-api.md', routes - {'/api/admin', '/api/import', '/api/uploads'}, 'route')
    tables = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', service))
    check_covered('reference/data-model.md', tables, 'table')
    commands = {c for group in re.findall(r"sys\.argv\[1:2\]\s*(?:==|in)\s*(\([^\n]*?\)|\[[^\n]*?\]):", service)
                for c in re.findall(r"'([a-z-]+)'", group)}
    check_covered('reference/commands.md', commands, 'server command')
    settings = json.loads(read('album/config/family.example.json'))
    nested = {f'{k}.{n}' for k, v in settings.items() if isinstance(v, dict) for n in v}
    check_covered('reference/settings.md', set(settings) | nested, 'settings key')
    tools = set(re.findall(r'data-tool="([a-z-]+)"', read('album/dist/admin.html')))
    check_covered('parts/admin-page.md', {{'people': '?people=1', 'discover': '?people=discover'}.get(t, f'#admin-{t}') for t in tools}, 'admin section')
    scripts = {p.name for p in (ROOT / 'scripts').iterdir() if p.is_file()}
    check_covered('reference/commands.md', scripts, 'script')
    workflows = {p.name for p in (ROOT / '.github/workflows').iterdir()}
    check_covered('reference/checks.md', workflows, 'workflow')


def llms(pages):
    """A plain index for assistants: one line per page, in reading order."""
    out = ['# Our Days', '',
           '> A family photo album that one household runs at home. Import apps send chosen photos; the album service '
           'checks, groups and serves them to phones, computers and the TV on the home network.', '',
           'Rules for changing this repository: ../AGENTS.md. Setting up an album for a family: Agent-setup.md.', '']
    for kind, title in (('overview', 'Start here'), ('flow', 'Flows'), ('part', 'Parts'), ('reference', 'Reference')):
        rows = [(p, m) for p, m in pages if m['type'] == kind]
        out += [f'## {title}', ''] + [f"- [{m['title']}]({p.relative_to(DOCS).as_posix()}): {m['summary']}" for p, m in rows] + ['']
    return '\n'.join(out)


def main():
    index_file = DOCS / 'llms.txt'
    if '--write' in sys.argv[1:] and not index_file.exists():
        index_file.touch()  # the index page links to it
    pages = []
    for path in sorted(DOCS.rglob('*.md')):
        check_links(path)
        meta = front(path)
        if meta is not None:
            check_page(path, meta)
            pages.append((path, meta))
    for path in (ROOT / 'README.md', ROOT / 'AGENTS.md', ROOT / 'CONTRIBUTING.md'):
        check_links(path)
    index = (DOCS / 'README.md').read_text(encoding='utf-8')
    for path in sorted(DOCS.rglob('*.md')):
        name = path.relative_to(DOCS).as_posix()
        if name != 'README.md' and f'({name}' not in index and name.split('/')[0] != 'journeys':
            say(DOCS / 'README.md', f'page is not in the index: {name}')
    coverage()
    if not problems:
        text = llms(pages)
        if '--write' in sys.argv[1:]:
            index_file.write_text(text, encoding='utf-8', newline='\n')
        elif not index_file.exists() or index_file.read_text(encoding='utf-8') != text:
            say(index_file, 'out of date: run scripts/check-docs.py --write')
    for line in problems:
        print(line)
    print(f'{len(pages)} pages, {len(problems)} problems')
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
