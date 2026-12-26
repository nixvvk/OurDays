"""Every start names the Python to take before anything is installed, and the guides name the same versions. No network."""
import contextlib
import io
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import home_album
import python_version as python
import setup_readers

REPO = Path(__file__).resolve().parents[1]
# What a person reads before they set an album up. The changelog, the decisions and the plans tell about earlier times.
GUIDES = ['README.md', 'album/README.md', 'album/SETUP.md', 'album/IMPORT.md', 'album/hosting/README.md', 'docs/Agent-setup.md',
          'docs/First-install.md', 'docs/Home-service.md', 'docs/flows/setup.md', 'docs/parts/privacy-check.md',
          'docs/parts/recognition.md', 'docs/reference/commands.md', 'docs/guides/docker.md']


class PythonVersionTests(unittest.TestCase):
    def on(self, system, cpu='arm64', version=(3, 15, 3)):
        """A computer that has this one Python only, outside an environment."""
        for target, name, value in ((python.sys, 'platform', system), (python.sys, 'version_info', version),
                                    (python.sys, 'prefix', '/usr'), (python.sys, 'base_prefix', '/usr')):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, name, options in ((python.platform, 'machine', {'return_value': cpu}), (python.shutil, 'which', {'return_value': None}),
                                      (python.subprocess, 'run', {'return_value': subprocess.CompletedProcess([], 0, stdout='')})):
            patcher = patch.object(target, name, **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_link_fits_the_computer(self):
        for system, cpu, ending in (('darwin', 'arm64', '3.14.11/python-3.14.11-macos11.pkg'), ('darwin', 'x86_64', '3.13.17/python-3.13.17-macos11.pkg'),
                                    ('win32', 'AMD64', '3.14.11/python-3.14.11-amd64.exe'), ('win32', 'ARM64', '3.14.11/python-3.14.11-amd64.exe')):
            with self.subTest(system=system, cpu=cpu):
                version, address = python.installer(python.fitting(system, cpu), system)
                self.assertEqual(address, 'https://www.python.org/ftp/python/' + ending)
                self.assertIn(version, python.PYTHONS)
        self.assertIsNone(python.installer(python.PYTHONS, 'linux'))
        for version, full in python.INSTALLERS.items():
            self.assertTrue(full.startswith('{}.{}.'.format(*version)))

    def test_only_the_newest_python_on_a_mac_with_intel(self):
        self.on('darwin', 'x86_64')
        text = python.wrong_python(then=['scripts/album-service.py', 'install'])
        self.assertIn('Our Days needs 3.12 or 3.13.', text)
        self.assertIn('\n    https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg\n    python3.13 scripts/album-service.py install\n', text)

    def test_the_demo_runs_and_says_what_an_album_needs(self):
        self.on('darwin')
        text = python.for_your_own_album()
        self.assertIn('the demo runs with Python 3.15, but an album of your own needs 3.12, 3.13 or 3.14', text)
        self.assertIn('python-3.14.11-macos11.pkg', text)
        with patch.object(python.sys, 'version_info', (3, 14, 1)):
            self.assertIsNone(python.for_your_own_album())

    def test_the_album_without_its_environment_names_the_first_step(self):
        """Not `No module named 'PIL'`, and never a new environment with the Python that does not fit."""
        with patch.object(home_album.importlib.util, 'find_spec', return_value=None), patch.object(sys, 'argv', ['home_album.py']):
            for version, expected in (((3, 15, 3), 'python3.14 -m venv --clear .venv'), ((3, 14, 1), 'step 1 of SETUP.md')):
                with self.subTest(version=version):
                    self.on('darwin', version=version)
                    with self.assertRaises(SystemExit) as stopped:
                        home_album.main()
                    self.assertIn(expected, str(stopped.exception))

    def test_setup_outside_an_environment_names_a_python_that_fits(self):
        for version, expected in (((3, 15, 3), 'python3.14 -m venv .venv'), ((3, 9, 6), 'python3.14 -m venv .venv'),
                                  ((3, 13, 1), 'python3.13 -m venv .venv')):
            with self.subTest(version=version):
                self.on('darwin', version=version)
                with patch.object(sys, 'argv', ['setup_readers.py']), patch.object(setup_readers, 'install') as install, \
                        self.assertRaises(SystemExit) as stopped:
                    setup_readers.main()
                self.assertIn('\n    ' + expected + '\n', str(stopped.exception))
                install.assert_not_called()

    def test_an_old_python_can_read_the_first_files(self):
        """A Mac brings Python 3.9 along. It must reach the message, not stop at a word it does not know."""
        import ast
        for name in ('album/python_version.py', 'album/home_album.py', 'album/setup_readers.py', 'scripts/try-demo.py',
                     'scripts/album-service.py', 'scripts/home_service/manager.py', 'scripts/home_service/preflight.py'):
            ast.parse((REPO / name).read_text(encoding='utf-8'), feature_version=(3, 9))

    def test_the_guides_name_the_versions_of_the_code(self):
        wanted, minors = python.words(python.PYTHONS), {minor for _, minor in python.PYTHONS}
        links = {python.installer(python.PYTHONS, 'win32')[1], python.installer(python.PYTHONS, 'darwin')[1],
                 python.installer(python.INTEL_MAC, 'darwin')[1]}
        for name in GUIDES:
            text = (REPO / name).read_text(encoding='utf-8')
            with self.subTest(guide=name):
                self.assertEqual(re.findall(r'3\.1\d(?:\+| or (?:newer|later))', text), [], 'the newest Python may not work: name the versions')
                self.assertLessEqual(set(re.findall(r'https://www\.python\.org/(?:ftp|downloads)[^\s)>|`]*', text)), links)
                for listed in re.findall(r'3\.1\d(?:, 3\.1\d)+ or 3\.1\d', text):
                    self.assertEqual(listed, wanted)
                for line in text.splitlines():
                    newer = {int(minor) for minor in re.findall(r'(?<![\d.])3\.(1\d)(?![\d.])', line)} - minors
                    self.assertTrue(not newer or re.search(r'does not work|do not work|tested on|run on|runs with', line),
                                    f'Python 3.{max(newer, default=0)} is not in python_version.py: {line[:160]}')
        for name in ('README.md', 'album/SETUP.md', 'docs/Agent-setup.md', 'docs/Home-service.md', 'docs/flows/setup.md'):
            text = (REPO / name).read_text(encoding='utf-8')
            self.assertIn('Python ' + wanted, text.replace('CPython', 'Python'), name)
            self.assertLessEqual(links, set(re.findall(r'https://www\.python\.org/ftp[^\s)>|`]*', text)), f'{name}: a link for each computer')


if __name__ == '__main__':
    unittest.main()
