"""Tests for scripts/check-docs.py: route headings, verified revisions, and doc headers."""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_DOCS = ROOT / 'scripts' / 'check-docs.py'


def load_checker():
    spec = importlib.util.spec_from_file_location('check_docs_module', CHECK_DOCS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_checker(repo, write=False):
    mod = load_checker()
    buf = io.StringIO()
    if hasattr(mod, 'check_repo'):
        with redirect_stdout(buf):
            code = mod.check_repo(repo, write=write)
        return code, list(mod.problems), buf.getvalue()
    mod.ROOT = repo
    mod.DOCS = repo / 'docs'
    mod.problems.clear()
    old_argv = sys.argv
    sys.argv = [str(CHECK_DOCS)] + (['--write'] if write else [])
    try:
        with redirect_stdout(buf):
            code = mod.main()
    finally:
        sys.argv = old_argv
    return code, list(mod.problems), buf.getvalue()


def make_repo(root):
    """Build a minimal valid checkout with a real git commit for check-docs.py."""
    for rel in (
        'docs/reference',
        'docs/parts',
        'album/hosting',
        'album/config',
        'album/dist',
        'scripts',
        '.github/workflows',
    ):
        (root / rel).mkdir(parents=True, exist_ok=True)
    (root / 'README.md').write_text('# Example\n', encoding='utf-8')
    (root / 'AGENTS.md').write_text('# Rules\n', encoding='utf-8')
    (root / 'CONTRIBUTING.md').write_text('# Contributing\n', encoding='utf-8')
    (root / 'album/hosting/shared_edits.py').write_text(
        "if path == '/api/example': pass\n"
        "if path == '/api/admin/login': pass\n"
        "CREATE TABLE IF NOT EXISTS sample (id TEXT)\n"
        "if sys.argv[1:2] == ['hello']:\n    pass\n",
        encoding='utf-8',
    )
    (root / 'album/hosting/uploads.py').write_text('', encoding='utf-8')
    (root / 'album/config/family.example.json').write_text(
        json.dumps({'site': {'title': 'Demo'}}), encoding='utf-8'
    )
    (root / 'album/dist/admin.html').write_text(
        '<a data-tool="overview">Overview</a>\n', encoding='utf-8'
    )
    (root / 'scripts/check-docs.py').write_text('# stub\n', encoding='utf-8')
    (root / '.github/workflows/album.yml').write_text('name: Album\n', encoding='utf-8')

    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    subprocess.run(['git', 'config', 'user.name', 'Test'], cwd=root, check=True)
    subprocess.run(['git', 'config', 'user.email', 'test@example.invalid'], cwd=root, check=True)
    subprocess.run(['git', 'config', 'commit.gpgsign', 'false'], cwd=root, check=True)
    subprocess.run(['git', 'add', '.'], cwd=root, check=True)
    subprocess.run(['git', 'commit', '-q', '-m', 'Initial'], cwd=root, check=True)
    rev = subprocess.check_output(
        ['git', 'rev-parse', '--short=7', 'HEAD'], cwd=root, text=True, encoding='utf-8'
    ).strip()

    def page(title, kind, sources, body, verified=rev):
        return (
            f'---\n'
            f'title: {title}\n'
            f'summary: Summary for {title}.\n'
            f'type: {kind}\n'
            f'audience: [developer]\n'
            f'sources: [{", ".join(sources)}]\n'
            f'verified: {verified}\n'
            f'---\n\n'
            f'{body}\n'
        )

    (root / 'docs/README.md').write_text(
        page(
            'Docs',
            'index',
            ['README.md'],
            '# Docs\n'
            '- [HTTP](reference/http-api.md)\n'
            '- [Data](reference/data-model.md)\n'
            '- [Commands](reference/commands.md)\n'
            '- [Settings](reference/settings.md)\n'
            '- [Checks](reference/checks.md)\n'
            '- [Admin](parts/admin-page.md)\n'
            '- [Agent](Agent-setup.md)\n',
        ),
        encoding='utf-8',
    )
    (root / 'docs/Agent-setup.md').write_text('# Legacy guide\n', encoding='utf-8')
    (root / 'docs/reference/http-api.md').write_text(
        page(
            'HTTP API',
            'reference',
            ['album/hosting/shared_edits.py'],
            '# HTTP API\n\n### GET /api/example\nExample.\n\n#### POST /api/admin/login\nSign in.\n',
        ),
        encoding='utf-8',
    )
    (root / 'docs/reference/data-model.md').write_text(
        page('Data', 'reference', ['album/hosting/shared_edits.py'], '# Data\n\n`sample`\n'),
        encoding='utf-8',
    )
    (root / 'docs/reference/commands.md').write_text(
        page('Commands', 'reference', ['scripts/check-docs.py'], '# Commands\n\n`hello` `check-docs.py`\n'),
        encoding='utf-8',
    )
    (root / 'docs/reference/settings.md').write_text(
        page('Settings', 'reference', ['album/config/family.example.json'], '# Settings\n\n`site` `site.title`\n'),
        encoding='utf-8',
    )
    (root / 'docs/reference/checks.md').write_text(
        page('Checks', 'reference', ['.github/workflows/album.yml'], '# Checks\n\n`album.yml`\n'),
        encoding='utf-8',
    )
    (root / 'docs/parts/admin-page.md').write_text(
        page('Admin', 'part', ['album/dist/admin.html'], '# Admin\n\n`#admin-overview`\n'),
        encoding='utf-8',
    )
    code, problems, _ = run_checker(root, write=True)
    if code != 0:
        raise AssertionError(f'fixture setup failed: {problems}')
    return rev


class CheckDocsTests(unittest.TestCase):
    def test_route_must_have_own_heading_with_method_and_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            rev = make_repo(repo)
            api = repo / 'docs/reference/http-api.md'
            # Mentioning the route only in a table (no heading) must fail.
            api.write_text(
                f'---\ntitle: HTTP API\nsummary: Summary for HTTP API.\ntype: reference\naudience: [developer]\n'
                f'sources: [album/hosting/shared_edits.py]\nverified: {rev}\n---\n\n'
                '# HTTP API\n\n### GET /api/example\nExample.\n\n'
                '| Route |\n|---|\n| `POST /api/admin/login` |\n',
                encoding='utf-8',
            )
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('/api/admin/login' in p for p in problems), problems)

            # A heading with a path but no HTTP method must also fail.
            api.write_text(
                f'---\ntitle: HTTP API\nsummary: Summary for HTTP API.\ntype: reference\naudience: [developer]\n'
                f'sources: [album/hosting/shared_edits.py]\nverified: {rev}\n---\n\n'
                '# HTTP API\n\n### GET /api/example\nExample.\n\n### /api/admin/login\nSign in.\n',
                encoding='utf-8',
            )
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('/api/admin/login' in p for p in problems), problems)

    def test_an_address_in_the_table_of_routes_needs_its_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            (repo / 'album/hosting/admin_routes.py').write_text(
                "TABLE = (\n    get('login', a),\n    post('stacks/(?:decide|undo)', b, kb=4),\n"
                "    get('media/{photo}/(full|preview)', c),\n    post('events/**', d),\n)\n", encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            missing = [p for p in problems if '/api/' in p]
            self.assertEqual(len(missing), 2, problems)
            for address in ('/api/admin/stacks/decide', '/api/admin/stacks/undo'):
                self.assertTrue(any(address in p for p in missing), problems)

    def test_verified_must_be_an_existing_git_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            target = repo / 'docs/parts/admin-page.md'
            for bad in ('deadbee', 'not-a-rev', 'HEAD'):
                with self.subTest(verified=bad):
                    text = target.read_text(encoding='utf-8')
                    updated = '\n'.join(
                        f'verified: {bad}' if line.startswith('verified: ') else line
                        for line in text.splitlines()
                    ) + '\n'
                    target.write_text(updated, encoding='utf-8')
                    code, problems, _ = run_checker(repo)
                    self.assertEqual(code, 1)
                    self.assertTrue(any('verified' in p for p in problems), problems)

    def test_unlisted_doc_without_front_matter_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            extra = repo / 'docs/unlisted-note.md'
            extra.write_text('# Unlisted note without header\n', encoding='utf-8')
            index = repo / 'docs/README.md'
            index.write_text(index.read_text(encoding='utf-8') + '- [Note](unlisted-note.md)\n', encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('unlisted-note.md' in p and 'header' in p.lower() for p in problems), problems)

    def test_missing_full_git_history_reports_once_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'full'
            make_repo(repo)
            # Commit docs and add a second commit so a --depth 1 shallow clone lacks the verified initial commit.
            subprocess.run(['git', 'add', 'docs'], cwd=repo, check=True)
            subprocess.run(['git', 'commit', '-q', '-m', 'Add docs'], cwd=repo, check=True)
            (repo / 'README.md').write_text('# Example updated\n', encoding='utf-8')
            subprocess.run(['git', 'add', 'README.md'], cwd=repo, check=True)
            subprocess.run(['git', 'commit', '-q', '-m', 'Second'], cwd=repo, check=True)
            shallow = Path(tmp) / 'shallow'
            subprocess.run(['git', 'clone', '-q', '--depth', '1', repo.as_uri(), str(shallow)], check=True)
            code, problems, _ = run_checker(shallow)
            self.assertEqual(code, 1)
            history_msgs = [p for p in problems if 'full git history' in p]
            self.assertEqual(len(history_msgs), 1, problems)
            self.assertFalse(any('verified revision does not exist' in p for p in problems), problems)
            # Plain download without .git behaves the same way.
            plain = Path(tmp) / 'plain'
            import shutil
            shutil.copytree(repo, plain, ignore=shutil.ignore_patterns('.git'))
            code, problems, _ = run_checker(plain)
            self.assertEqual(code, 1)
            history_msgs = [p for p in problems if 'full git history' in p]
            self.assertEqual(len(history_msgs), 1, problems)
            self.assertFalse(any('verified revision does not exist' in p for p in problems), problems)

    def test_undocumented_create_table_in_hosting_submodule_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            extra = repo / 'album/hosting/extra.py'
            extra.write_text('def migrate(db):\n    db.execute("CREATE TABLE foo(id INTEGER PRIMARY KEY)")\n', encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('data-model.md' in p and 'foo' in p for p in problems), problems)

            # Documenting `foo` (plus pre-documenting an upcoming `future_table`) passes via subset check.
            data_model = repo / 'docs/reference/data-model.md'
            data_model.write_text(
                data_model.read_text(encoding='utf-8') + '\n`foo` `future_table`\n',
                encoding='utf-8',
            )
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 0, problems)

    def test_broken_relative_link_or_anchor_in_root_or_album_markdown_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            setup = repo / 'album/SETUP.md'
            setup.write_text('# Setup guide\n\nSee [missing](../docs/no-such-file.md).\n', encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('album/SETUP.md' in p and 'no-such-file.md' in p for p in problems), problems)

            # Fix album/SETUP.md, then add a broken heading anchor link in root README.md.
            setup.write_text('# Setup guide\n\n## 1. Get the code\n', encoding='utf-8')
            readme = repo / 'README.md'
            readme.write_text('# Example\n\nRead [setup](album/SETUP.md#wrong-heading).\n', encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('README.md' in p and 'album/SETUP.md#wrong-heading' in p for p in problems), problems)

            readme.write_text('# Example\n\nRead [setup](album/SETUP.md#1-get-the-code).\n', encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 0, problems)

    def test_undocumented_ourdays_env_var_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            make_repo(repo)
            readers = repo / 'album/readers.py'
            readers.write_text("import os\nVAL = os.environ.get('OURDAYS_NEW_VAR')\n", encoding='utf-8')
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 1)
            self.assertTrue(any('settings.md' in p and 'OURDAYS_NEW_VAR' in p for p in problems), problems)

            settings = repo / 'docs/reference/settings.md'
            settings.write_text(
                settings.read_text(encoding='utf-8') + '\n`OURDAYS_NEW_VAR`\n',
                encoding='utf-8',
            )
            code, problems, _ = run_checker(repo)
            self.assertEqual(code, 0, problems)

    def test_pages_for_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            make_repo(repo)
            mod = load_checker()
            settings = repo / 'docs/reference/settings.md'
            before = settings.read_text(encoding='utf-8')
            # Another folder's file of the same name and a longer name are other files.
            settings.write_text(before + 'other/uploads.py test_uploads.py\n[code](../../album/hosting/uploads.py)\n`uploads.py`\n', encoding='utf-8')
            last = len(before.splitlines()) + 3
            self.assertEqual(mod.pages_for('album/hosting/uploads.py', repo), [('docs/reference/settings.md', False, [last - 1, last])])
            # Pages that list the file come first. The header itself is not a mention.
            self.assertEqual(mod.pages_for('scripts/check-docs.py', repo), [('docs/reference/commands.md', True, [12])])
            self.assertEqual([p[:2] for p in mod.pages_for(repo / 'album/hosting/shared_edits.py', repo)],
                             [('docs/reference/data-model.md', True), ('docs/reference/http-api.md', True)])
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(mod.show_pages_for('album/hosting/uploads.py', repo), 0)
                self.assertEqual(mod.show_pages_for('album/gone.py', repo), 1)
                self.assertEqual(mod.show_pages_for('../outside.py', repo), 1)
            self.assertIn('No page lists this file', buf.getvalue())
            self.assertIn('no such file', buf.getvalue())

    def test_real_checkout_passes(self):
        code, problems, _ = run_checker(ROOT)
        self.assertEqual(code, 0, problems)


if __name__ == '__main__':
    unittest.main()
