"""Building the pages of an album takes half a second (longer on Windows), and the tests start more than a hundred
albums that differ only in their port. From here on each process builds the pages once for every family and catalog, with
the real command. Every later album gets a copy with its own address in it."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import local_album

BUILD = local_album.build_pages
KEEP = tempfile.TemporaryDirectory(prefix='ourdays-pages-', ignore_cleanup_errors=True)
MADE = {}


def build_pages(work, web, family, catalog='/assets/manifest.json'):
    web, raw = Path(web), Path(family).read_bytes()
    host = json.loads(raw.decode('utf-8-sig')).get('server', {}).get('host', '').encode()
    if not host.startswith(b'127.0.0.1:'):
        return BUILD(work, web, family, catalog)
    port = host.removeprefix(b'127.0.0.1')          # with its colon; a guide names other hosts with the same port
    key = raw.replace(port, b'PORT'), catalog
    if key not in MADE:
        fresh = Path(KEEP.name) / str(len(MADE))
        (fresh / 'assets').mkdir(parents=True)
        BUILD(Path(KEEP.name) / 'work', fresh, family, catalog)
        MADE[key] = port, {p.relative_to(fresh): p.read_bytes() for p in fresh.rglob('*') if p.is_file()}
        shutil.rmtree(fresh)
    first, files = MADE[key]
    for old in (web / 'assets').iterdir():          # as the build does: no page file of an earlier version stays
        if old.suffix in ('.js', '.css') and old.relative_to(web) not in files:
            old.unlink()
    for name, content in files.items():
        (web / name).write_bytes(content.replace(first, port))
    shutil.rmtree(work, ignore_errors=True)


local_album.build_pages = build_pages


class SamePages(unittest.TestCase):
    def test_a_copy_is_what_the_command_builds(self):
        example = json.loads((local_album.ROOT / 'config/family.example.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            found = {}
            for name, port, build in ('first', 49001, build_pages), ('copy', 8123, build_pages), ('real', 8123, BUILD):
                web, family = Path(folder) / name, Path(folder) / (name + '.json')
                (web / 'assets').mkdir(parents=True)
                (web / 'assets/style-of-an-earlier-version.css').write_bytes(b'')
                host = f'127.0.0.1:{port}'
                family.write_text(json.dumps({**example, 'server': {**example['server'], 'url': 'http://' + host, 'host': host}}), encoding='utf-8')
                build(Path(folder) / 'work', web, family)
                found[name] = {p.relative_to(web).as_posix(): p.read_bytes() for p in web.rglob('*') if p.is_file()}
        self.assertEqual(found['copy'].keys(), found['real'].keys())
        self.assertEqual([n for n in found['real'] if found['copy'][n] != found['real'][n]], [])
        self.assertTrue(any(b'127.0.0.1:8123' in content for content in found['real'].values()))
        self.assertNotIn('assets/style-of-an-earlier-version.css', found['copy'])


if __name__ == '__main__':
    unittest.main()
