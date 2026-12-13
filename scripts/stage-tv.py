#!/usr/bin/env python3
"""Build a private Samsung TV staging directory from the public wrapper."""
import argparse
import ipaddress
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


LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def album_origin(value):
    """Keep HTTP local. Allow a household's own DNS name over HTTPS."""
    if not re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?', value):
        raise ValueError('Enter the home server origin without a path.')
    parts = urlsplit(value)
    host = parts.hostname
    try:
        port = parts.port
    except ValueError as error:
        raise ValueError('Choose a port between 1 and 65535.') from error
    if port == 0:
        raise ValueError('Choose a port between 1 and 65535.')
    try:
        ip = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        labels = host.split('.')
        # A browser can interpret short, hex or octal numeric hosts as IPv4.
        if (len(host) > 253 or len(labels) < 2 or not all(LABEL.fullmatch(s) for s in labels)
                or re.fullmatch(r'(?:[0-9]+|0x[0-9a-f]*)', labels[-1])):
            raise ValueError('Use a complete DNS name or a private IPv4 address.')
        if parts.scheme == 'http' and not (len(labels) == 2 and labels[-1] == 'local'):
            raise ValueError('Use HTTPS for this name. HTTP requires private IPv4 or a .local name.')
    else:
        if not any(ip in ipaddress.ip_network(net) for net in
                   ('192.168.0.0/16', '172.16.0.0/12', '10.0.0.0/8')):
            raise ValueError('The IPv4 address must be on a private home network.')
    return parts.scheme + '://' + host + (f':{port}' if port is not None else '')


def origin_argument(value):
    try:
        return album_origin(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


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
    # Keep the widget policy and the launch destination on the same origin.
    template = 'https://album.local'
    if (html.count(template) != 2 or f'connect-src {template};' not in html or
            f'data-album="{template}/tv.html"' not in html):
        raise ValueError('Check the wrapper destination and policy.')
    html = html.replace(template, origin)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix='stage-', dir=output))
    widget.write(target / 'config.xml', encoding='utf-8', xml_declaration=True)
    (target / 'index.html').write_text(html, encoding='utf-8')
    for name in ('launch.js', 'launch.css', 'icon.png'):
        (target / name).write_bytes((source / name).read_bytes())
    return target


def unsigned(folder):
    """Make an inspectable archive. Installation requires a Samsung profile."""
    archive = folder.with_suffix('.unsigned.wgt')
    files = ('config.xml', 'launch.css', 'index.html', 'launch.js', 'icon.png')
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as widget:
        for name in files:
            widget.write(folder / name, name)
    archive.chmod(0o600)
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin', type=origin_argument)
    parser.add_argument('--source', type=Path, default=ROOT / 'tv')
    parser.add_argument('--unsigned', action='store_true', help='also make an unsigned archive for inspection')
    options = parser.parse_args()
    folder = stage(options.source, options.origin, ROOT / 'build' / 'samsung')
    if options.unsigned:
        print(unsigned(folder))
    print(folder)
