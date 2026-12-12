#!/usr/bin/env python3
"""Build a private Samsung TV staging directory from the public wrapper."""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WIDGET = 'http://www.w3.org/ns/widgets'
TIZEN = 'http://tizen.org/ns/widgets'
ET.register_namespace('', WIDGET)
ET.register_namespace('tizen', TIZEN)


def album_origin(value):
    """Only permit a single named LAN origin or a private IPv4 literal."""
    if not re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?', value):
        raise ValueError('Enter the home server origin without a path.')
    parts = urlsplit(value)
    host = parts.hostname
    if not host or parts.port == 0:
        raise ValueError('Invalid home server address.')
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.local', host):
        ip = ipaddress.IPv4Address(host)
        if not any(ip in ipaddress.ip_network(net) for net in
                   ('192.168.0.0/16', '172.16.0.0/12', '10.0.0.0/8')):
            raise ValueError('Use a private IPv4 address or a .local name.')
    return parts.scheme + '://' + parts.netloc.lower()


def stage(source, origin, output):
    origin = album_origin(origin)
    widget = ET.parse(source / 'config.xml')
    root = widget.getroot()
    access = root.findall('{' + WIDGET + '}access')
    nav = root.findall('{' + TIZEN + '}allow-navigation')
    if len(access) != 1 or len(nav) != 1:
        raise ValueError('Check the wrapper navigation rules.')
    access[0].set('origin', origin)
    access[0].set('subdomains', 'false')
    nav[0].text = urlsplit(origin).hostname
    html = (source / 'index.html').read_text(encoding='utf-8')
    # Restrict the reachability request (including redirects) to this server.
    policy = f"connect-src {origin}; object-src 'none'; base-uri 'none'"
    html = html.replace('<head>', f'<head><meta http-equiv="Content-Security-Policy" content="{policy}">', 1)
    start = html.index('<script>')
    end = html.index('</script>', start) + len('</script>')
    html = html[:start] + '<script src="destination.js"></script><script src="launch.js"></script>' + html[end:]
    if 'id="message"' not in html or 'id="detail"' not in html or html.count('<script') != 2:
        raise ValueError('Check the wrapper markup.')
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix='stage-', dir=output))
    widget.write(target / 'config.xml', encoding='utf-8', xml_declaration=True)
    (target / 'index.html').write_text(html, encoding='utf-8')
    (target / 'destination.js').write_text('var albumPage = ' + json.dumps(origin + '/tv.html') + ';\n')
    (target / 'launch.js').write_bytes((ROOT / 'scripts/tv-launch.js').read_bytes())
    (target / 'icon.png').write_bytes((source / 'icon.png').read_bytes())
    return target


def unsigned(folder):
    """Make an inspectable archive. Installation requires a Samsung profile."""
    archive = folder.with_suffix('.unsigned.wgt')
    files = ('config.xml', 'destination.js', 'index.html', 'launch.js', 'icon.png')
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as widget:
        for name in files:
            widget.write(folder / name, name)
    archive.chmod(0o600)
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin', type=album_origin)
    parser.add_argument('--source', type=Path, default=ROOT / 'tv')
    parser.add_argument('--unsigned', action='store_true', help='also make an unsigned archive for inspection')
    options = parser.parse_args()
    folder = stage(options.source, options.origin, ROOT / 'build' / 'samsung')
    if options.unsigned:
        print(unsigned(folder))
    print(folder)
