"""Check the staged TV widget. No certificate, device or network required."""
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from zipfile import ZipFile
import xml.etree.ElementTree as ET


stage = runpy.run_path(str(Path(__file__).with_name('stage-tv.py')))
source = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else stage['ROOT'] / 'tv'


class WidgetChecks(unittest.TestCase):
    def test_explicit_lan_ip_keeps_one_origin_for_probe_and_navigation(self):
        with tempfile.TemporaryDirectory() as work:
            origin = 'http://192.168.10.8:8080'
            folder = stage['stage'](source, origin, Path(work))
            widget = ET.parse(folder / 'config.xml')
            self.assertEqual(widget.find('{*}access').attrib,
                             {'origin': origin, 'subdomains': 'false'})
            self.assertEqual(widget.find('{*}allow-navigation').text, '192.168.10.8')
            html = (folder / 'index.html').read_text()
            self.assertIn(f'connect-src {origin};', html)
            self.assertIn(f'data-album="{origin}/tv.html"', html)
            self.assertNotIn('album.local', html)

    def test_allowed_origins(self):
        for origin in ['https://album.local', 'http://10.2.3.4:9090', 'http://172.26.0.2']:
            self.assertEqual(stage['album_origin'](origin + '/'), origin)
        for value in ('https://album.invalid', 'http://album.local@public.invalid', 'http://172.32.0.1',
                      'https://album.local/a', 'http://10.1.1.1?x', 'http://10.1.1.1:0', 'file:///tmp'):
            with self.assertRaises(ValueError):
                stage['album_origin'](value)

    def test_only_widget_files_and_one_host(self):
        with tempfile.TemporaryDirectory() as work:
            folder = stage['stage'](source, 'https://paper.local', Path(work))
            self.assertEqual({p.name for p in folder.iterdir()},
                             {'config.xml', 'index.html', 'launch.js', 'launch.css', 'icon.png'})
            with ZipFile(stage['unsigned'](folder)) as package:
                self.assertIsNone(package.testzip())
                self.assertEqual(set(package.namelist()), {p.name for p in folder.iterdir()})
            widget = ET.parse(folder / 'config.xml')
            self.assertEqual(widget.find('{*}access').attrib,
                             {'origin': 'https://paper.local', 'subdomains': 'false'})
            self.assertEqual(widget.find('{*}allow-navigation').text, 'paper.local')
            self.assertIn('connect-src https://paper.local;', (folder / 'index.html').read_text())
            self.assertNotIn('album.local', (folder / 'index.html').read_text())
            html = (folder / 'index.html').read_text()
            self.assertIn('data-album="https://paper.local/tv.html"', html)
            self.assertIn('href="launch.css"', html)
            self.assertIn('src="launch.js"', html)
            self.assertNotRegex(html, r'<style| style=|<script>')
            self.assertIn('color:', (folder / 'launch.css').read_text())
            self.assertTrue((folder / 'icon.png').read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))


if __name__ == '__main__':
    unittest.main()
