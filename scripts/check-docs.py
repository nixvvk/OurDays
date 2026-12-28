"""Check the product documentation against the code it describes.

    python3 scripts/check-docs.py            report problems, exit 1 if there are any
    python3 scripts/check-docs.py --write    also regenerate docs/llms.txt from the pages
    python3 scripts/check-docs.py --for album/readers.py   list the pages to read before changing that file

Standard library only. Reads the checkout, starts nothing and sends nothing."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
TYPES = {'index', 'overview', 'part', 'flow', 'reference'}
KEYS = ['title', 'summary', 'type', 'audience', 'sources', 'verified']
# Older standalone guides kept without front matter. Any new page under docs/ must carry a header.
PLAIN_DOCS = {
    'Agent-setup.md',
    'First-install.md',
    'Import.md',
    'LibraryCheck.md',
    'Package-preview.md',
    'Preview-3.md',
    'Series.md',
    'TV-platforms.md',
    'TV-testing.md',
    'Update-drill.md',
}
SKIP_DIRS = {'.git', '.venv', 'venv', 'node_modules', 'build', 'deploy', 'data', '__pycache__'}
MD_SUBTREES = ('docs', 'album', 'windows', 'tv', 'demo', '.github')
ROUTE_HEADING = re.compile(r'^#{2,6}\s+(?:GET|POST|PUT|DELETE|PATCH|HEAD)\s+(/api/(?:[^\s<>]+|<[^>\n]+>)+)\s*$', flags=re.M)
CREATE_TABLE = re.compile(r'\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*\(', flags=re.I)
OURDAYS_ENV = re.compile(r'\b(OURDAYS_[A-Z0-9_]+)\b')
HEX_REV = re.compile(r'^[0-9a-f]{7,40}$')
problems = []
_rev_cache = {}
_full_history = True


def has_full_history():
    inside = subprocess.run(
        ['git', '-C', str(ROOT), 'rev-parse', '--is-inside-work-tree'],
        capture_output=True, text=True, encoding='utf-8',
    )
    if inside.returncode != 0 or inside.stdout.strip() != 'true':
        return False
    shallow = subprocess.run(
        ['git', '-C', str(ROOT), 'rev-parse', '--is-shallow-repository'],
        capture_output=True, text=True, encoding='utf-8',
    )
    return shallow.returncode == 0 and shallow.stdout.strip() == 'false'


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


def say(path, text):
    problems.append(f'{path.relative_to(ROOT) if isinstance(path, Path) else path}: {text}')


def front(path):
    """The front matter of a page as a dict, or None for the older guides that have none."""
    text = path.read_text(encoding='utf-8')
    if not text.startswith('---\n'):
        return None
    end = text.find('\n---\n', 4)
    if end < 0:
        say(path, 'front matter header is not closed')
        return {}
    head = text[4:end]
    out = {}
    for line in head.splitlines():
        key, _, value = line.partition(': ')
        value = value.strip()
        out[key] = [v.strip() for v in value[1:-1].split(',') if v.strip()] if value.startswith('[') else value.strip('"')
    return out


def revision_exists(rev):
    if not HEX_REV.fullmatch(rev):
        return False
    key = (ROOT, rev)
    if key not in _rev_cache:
        run = subprocess.run(
            ['git', '-C', str(ROOT), 'cat-file', '-e', f'{rev}^{{commit}}'],
            capture_output=True,
        )
        _rev_cache[key] = run.returncode == 0
    return _rev_cache[key]


def strip_front_matter(text):
    if text.startswith('---\n'):
        end = text.find('\n---\n', 4)
        if end >= 0:
            return text[end + 5:]
    return text


def without_code(text):
    return re.sub(r'`[^`\n]*`', '', re.sub(r'^```.*?^```', '', strip_front_matter(text), flags=re.S | re.M))


def anchors(path):
    """Heading anchors the way GitHub makes them."""
    found, seen = set(), {}
    body = re.sub(r'^```.*?^```', '', strip_front_matter(path.read_text(encoding='utf-8')), flags=re.S | re.M)
    for line in body.splitlines():
        m = re.match(r'#{1,6}\s+(.*?)\s*#*$', line)
        if not m:
            continue
        title = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', m[1]).replace('`', '').replace('*', '')
        slug = re.sub(r'[^\w\- ]', '', title.lower()).replace(' ', '-')
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        found.add(f'{slug}-{n}' if n else slug)
    return found


def markdown_files():
    """All repository Markdown files (root, docs/, album/, windows/, tv/, demo/, .github/, plus git-tracked .md)."""
    found = {p for p in ROOT.glob('*.md') if p.is_file()}
    for folder in MD_SUBTREES:
        base = ROOT / folder
        if not base.is_dir():
            continue
        for path in base.rglob('*.md'):
            rel_parts = path.relative_to(ROOT).parts
            if any(part in SKIP_DIRS or (part.startswith('.') and part != '.github') for part in rel_parts[:-1]):
                continue
            if path.is_file():
                found.add(path)
    tracked = subprocess.run(
        ['git', '-C', str(ROOT), 'ls-files', '*.md'],
        capture_output=True, text=True, encoding='utf-8',
    )
    if tracked.returncode == 0:
        for line in tracked.stdout.splitlines():
            candidate = ROOT / line
            if candidate.is_file():
                found.add(candidate)
    return sorted(found)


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
    if _full_history and not revision_exists(meta['verified']):
        say(path, f"verified revision does not exist: {meta['verified']}")
    for source in meta['sources']:
        if not (ROOT / source).exists():
            say(path, f'source does not exist: {source}')
    text = path.read_text(encoding='utf-8')
    if len(re.findall(r'^```', text, flags=re.M)) % 2:
        say(path, 'a code block is not closed')
    if meta['type'] == 'flow' and '```mermaid' not in text:
        say(path, 'a flow page needs a diagram')


def check_routes(page, routes):
    path = DOCS / page
    if not path.exists():
        return say(path, 'page is missing')
    body = re.sub(r'^```.*?^```', '', path.read_text(encoding='utf-8'), flags=re.S | re.M)
    headings = [m[1].rstrip('/') for m in ROUTE_HEADING.finditer(body)]
    for route in sorted(routes):
        if not any(h == route or h.startswith(route + '/<') for h in headings):
            say(path, f'route has no method/path heading: {route}')


def check_covered(page, names, what):
    path = DOCS / page
    if not path.exists():
        return say(path, 'page is missing')
    text = path.read_text(encoding='utf-8')
    for name in sorted(names):
        if name not in text:
            say(path, f'{what} is not described: {name}')


def check_code_identifiers(page, names, what):
    """Subset check (code_names - doc_backticked_names == empty) so pre-documented tables/vars pass cleanly."""
    path = DOCS / page
    if not path.exists():
        return say(path, 'page is missing')
    body = re.sub(r'^```.*?^```', '', path.read_text(encoding='utf-8'), flags=re.S | re.M)
    documented = set(re.findall(r'`([A-Za-z_][A-Za-z0-9_.]*)`', body))
    for name in sorted(set(names) - documented):
        say(path, f'{what} is not described: {name}')


def extract_hosting_tables(hosting_sources):
    """Extract real SQLite table names across all album/hosting/*.py modules, ignoring attached schema.table aliases."""
    tables = set()
    for text in hosting_sources:
        for raw in CREATE_TABLE.findall(text):
            if '.' not in raw:
                tables.add(raw)
        if "'CREATE TABLE training_'" in text or '"CREATE TABLE training_"' in text:
            for suffix in re.findall(r"['\"]([a-z_]+)\([a-z_]+\s", text):
                tables.add(f'training_{suffix}')
    return tables


def table_routes(text):
    """The addresses of the table in admin_routes.py, without those with a part that differs, like the number of a photo."""
    found, waiting = set(), re.findall(r"^    (?:get|post|both)\('([^']+)'", text, flags=re.M)
    while waiting:
        address = waiting.pop()
        choice = re.search(r'\((?:\?:)?([a-z/|-]+)\)', address)
        if choice:
            waiting += [address[:choice.start()] + word + address[choice.end():] for word in choice[1].split('|')]
        elif re.fullmatch('[a-z0-9/-]+', address):
            found.add('/api/admin/' + address)
    return found


def coverage():
    """Everything a reader would look up must be on its reference page."""
    hosting_dir = ROOT / 'album/hosting'
    hosting_files = [p for p in sorted(hosting_dir.glob('*.py')) if p.is_file() and not p.name.startswith('test_')]
    hosting_texts = [p.read_text(encoding='utf-8') for p in hosting_files]
    service = read('album/hosting/shared_edits.py') + read('album/hosting/uploads.py')
    routes = {r.rstrip('/') for r in re.findall(r"(?<![A-Za-z])'(/api/[a-z][a-z0-9/.-]*)'", '\n'.join(hosting_texts))}
    routes |= table_routes('\n'.join(hosting_texts))
    check_routes('reference/http-api.md', routes - {'/api/admin', '/api/import', '/api/uploads'})
    tables = extract_hosting_tables(hosting_texts)
    check_code_identifiers('reference/data-model.md', tables, 'table')
    commands = {c for group in re.findall(r"sys\.argv\[1:2\]\s*(?:==|in)\s*(\([^\n]*?\)|\[[^\n]*?\]):", service)
                for c in re.findall(r"'([a-z-]+)'", group)}
    check_covered('reference/commands.md', commands, 'server command')
    settings = json.loads(read('album/config/family.example.json'))
    nested = {f'{k}.{n}' for k, v in settings.items() if isinstance(v, dict) for n in v}
    check_covered('reference/settings.md', set(settings) | nested, 'settings key')
    album_files = [p for p in sorted((ROOT / 'album').glob('*.py')) if p.is_file() and not p.name.startswith('test_')]
    env_vars = {
        var
        for path in (*album_files, *hosting_files)
        for var in OURDAYS_ENV.findall(path.read_text(encoding='utf-8'))
    }
    check_code_identifiers('reference/settings.md', env_vars, 'environment variable')
    tools = set(re.findall(r'data-tool="([a-z-]+)"', read('album/dist/admin.html')))
    check_covered('parts/admin-page.md', {{'people': '?people=1', 'discover': '?people=discover'}.get(t, f'#admin-{t}') for t in tools}, 'admin section')
    scripts = {p.name for p in (ROOT / 'scripts').iterdir() if p.is_file()}
    check_covered('reference/commands.md', scripts, 'script')
    workflows = {p.name for p in (ROOT / '.github/workflows').iterdir() if p.is_file()}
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


def check_repo(root=ROOT, write=False):
    global ROOT, DOCS, _full_history
    ROOT = Path(root).resolve()
    DOCS = ROOT / 'docs'
    problems.clear()
    _rev_cache.clear()
    _full_history = has_full_history()
    if not _full_history:
        say(DOCS, 'this copy has no full git history, so verified revisions cannot be checked (use a full clone / fetch-depth: 0)')
    index_file = DOCS / 'llms.txt'
    if write and not index_file.exists():
        index_file.touch()  # the index page links to it
    pages = []
    for path in sorted(DOCS.rglob('*.md')):
        rel = path.relative_to(DOCS).as_posix()
        meta = front(path)
        if meta is None:
            if rel not in PLAIN_DOCS:
                say(path, 'missing front matter header (add a header or list in PLAIN_DOCS)')
        else:
            if rel in PLAIN_DOCS:
                say(path, 'listed in PLAIN_DOCS but has a front matter header')
            if meta:
                check_page(path, meta)
                pages.append((path, meta))
    for path in markdown_files():
        check_links(path)
    index = (DOCS / 'README.md').read_text(encoding='utf-8')
    for path in sorted(DOCS.rglob('*.md')):
        name = path.relative_to(DOCS).as_posix()
        if name != 'README.md' and f'({name}' not in index and name.split('/')[0] != 'journeys':
            say(DOCS / 'README.md', f'page is not in the index: {name}')
    coverage()
    if not problems:
        text = llms(pages)
        if write:
            index_file.write_text(text, encoding='utf-8', newline='\n')
        elif not index_file.exists() or index_file.read_text(encoding='utf-8') != text:
            say(index_file, 'out of date: run scripts/check-docs.py --write')
    for line in problems:
        print(line)
    print(f'{len(pages)} pages, {len(problems)} problems')
    return 1 if problems else 0


def pages_for(file, root=ROOT):
    """Which pages describe this file: (page, listed as a source, lines that name it). Sources first."""
    root = Path(root).resolve()
    given = Path(file)
    path = (given if given.is_absolute() else root / given).resolve()
    if not path.exists() or not path.is_relative_to(root):
        raise FileNotFoundError(file)
    rel = path.relative_to(root).as_posix()
    # A page may name the file alone, but a name like README.md says nothing without its folder.
    plain = path.name not in {'README.md', 'AGENTS.md', 'SKILL.md', '__init__.py', 'index.html'}
    named = re.compile(r'(?<![\w./-])(?:[\w.-]+/)*' + re.escape(path.name) + r'(?![\w-])')
    found = []
    for page in sorted((root / 'docs').rglob('*.md')):
        sources = (front(page) or {}).get('sources') or []
        listed = any(s == rel or (s.endswith('/') and rel.startswith(s)) for s in sources)
        text = page.read_text(encoding='utf-8')
        skip = text[:len(text) - len(strip_front_matter(text))].count('\n')
        lines = []
        for number, line in enumerate(text.splitlines(), 1):
            for m in named.finditer(line) if number > skip else ():
                said = re.sub(r'^(?:\.{1,2}/)+', '', m[0])
                if (rel == said or rel.endswith('/' + said)) and ('/' in said or plain or rel == said):
                    lines.append(number)
                    break
        if listed or lines:
            found.append((page.relative_to(root).as_posix(), listed, lines))
    return sorted(found, key=lambda f: (not f[1], -len(f[2]), f[0]))


def show_pages_for(file, root=ROOT):
    try:
        found = pages_for(file, root)
    except FileNotFoundError:
        print(f'no such file in this checkout: {file}')
        return 1
    for page, listed, lines in found:
        where = ', '.join(map(str, lines[:12])) + (f' and {len(lines) - 12} more' if len(lines) > 12 else '')
        print(f"{'describes' if listed else 'mentions '}  {page}" + (f'  lines {where}' if lines else ''))
    if not any(listed for _, listed, _ in found):
        print('No page lists this file in its sources. Add it to the page that describes it.')
    return 0


def main():
    args = sys.argv[1:]
    if args[:1] == ['--for']:
        if len(args) != 2:
            print('usage: check-docs.py --for <file>')
            return 2
        return show_pages_for(args[1])
    return check_repo(ROOT, write='--write' in args)


if __name__ == '__main__':
    raise SystemExit(main())
