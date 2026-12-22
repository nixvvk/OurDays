#!/usr/bin/env python3
"""The Windows ZIP: what it holds, and when the script refuses. Made-up packs, no .NET needed."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('package_windows', Path(__file__).with_name('package-windows.py'))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class PackageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.published = self.root / 'published'
        self.published.mkdir()
        (self.published / 'OurDays.exe').write_bytes(b'made-up program')
        packs = []
        for family, files in tool.NOTICES:
            name = f'microsoft.{family}.win-x64'
            packs.append({'name': name, 'version': '[10.0.1, 10.0.1]'})
            (self.root / 'packs' / name / '10.0.1').mkdir(parents=True)
            for file in files:
                (self.root / 'packs' / name / '10.0.1' / file).write_text(family, encoding='utf-8')
        self.assets = {'packageFolders': {str(self.root / 'packs'): {}},
                       'project': {'frameworks': {'net10.0-windows': {'downloadDependencies': packs}}}}

    def package(self, sdk=None):
        file = self.root / 'project.assets.json'
        file.write_text(json.dumps(self.assets), encoding='utf-8')
        return tool.package(self.published, self.root / 'out', file, sdk)

    def test_the_zip_holds_the_program_and_every_notice(self):
        digest = self.package()
        target = self.root / 'out' / tool.NAME
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.namelist(), [
                'OurDays.exe', 'LICENSE.txt', 'Readme.txt', 'netcore.app.runtime-license.txt',
                'netcore.app.runtime-third-party-notices.txt', 'netcore.app.host-license.txt',
                'netcore.app.host-third-party-notices.txt', 'windowsdesktop.app.runtime-license.txt'])
            self.assertEqual(archive.read('OurDays.exe'), b'made-up program')
        self.assertEqual(digest, hashlib.sha256(target.read_bytes()).hexdigest())
        self.assertEqual((self.root / 'out' / tool.SUMS).read_text(encoding='utf-8'), f'{digest}  {tool.NAME}\n')

    def test_the_host_pack_may_come_with_the_sdk_in_the_same_version_only(self):
        packs = self.assets['project']['frameworks']['net10.0-windows']['downloadDependencies']
        packs[:] = [p for p in packs if '.host.' not in p['name']]
        sdk = self.root / 'dotnet/packs'
        sdk.mkdir(parents=True)
        (self.root / 'packs/microsoft.netcore.app.host.win-x64').rename(sdk / 'Microsoft.NETCore.App.Host.win-x64')
        with self.assertRaisesRegex(SystemExit, 'Missing exact SDK pack version for microsoft.netcore.app.host'):
            self.package()
        self.package(sdk)
        with zipfile.ZipFile(self.root / 'out' / tool.NAME) as archive:
            self.assertEqual(archive.read('netcore.app.host-license.txt'), b'netcore.app.host')
        host = sdk / 'Microsoft.NETCore.App.Host.win-x64'
        (host / '10.0.1').rename(host / '10.0.2')
        with self.assertRaisesRegex(SystemExit, 'Missing runtime notice for microsoft.netcore.app.host'):
            self.package(sdk)

    def test_a_missing_program_notice_or_exact_version_stops_it(self):
        (self.published / 'extra.dll').write_bytes(b'x')
        with self.assertRaisesRegex(SystemExit, 'extra.dll'):
            self.package()
        (self.published / 'extra.dll').unlink()
        notice = next((self.root / 'packs').rglob('THIRD-PARTY-NOTICES.TXT'))
        notice.unlink()
        with self.assertRaisesRegex(SystemExit, 'Missing runtime notice'):
            self.package()
        self.assets['project']['frameworks']['net10.0-windows']['downloadDependencies'][0]['version'] = '[10.0.1, )'
        with self.assertRaisesRegex(SystemExit, 'Missing exact SDK pack version'):
            self.package()
        (self.published / 'OurDays.exe').write_bytes(b'')
        with self.assertRaisesRegex(SystemExit, 'missing or empty'):
            self.package()


if __name__ == '__main__':
    unittest.main()
