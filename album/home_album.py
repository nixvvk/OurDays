"""The album for your own family, on a computer at home: the real service and its pages, started with one command.
SETUP.md walks through it.

Run it with the Python of SETUP.md, step 1 (`.venv/bin/python`), which has the packages the album needs:

    .venv/bin/python home_album.py                       start the album; the first start makes it and asks for an administrator
    .venv/bin/python home_album.py --family FILE         your family settings (default: config/family.json when it
                                                         exists, then the album's own copy; a new album needs none)
    .venv/bin/python home_album.py --folder DIR          where the album is kept (default: OurDaysAlbum in your home folder)
    .venv/bin/python home_album.py --port 8770
    .venv/bin/python home_album.py --https               enable HTTPS and print the public CA fingerprint
    .venv/bin/python home_album.py --this-computer-only  answer this computer only, not the home network
    .venv/bin/python home_album.py --address URL         the address the family types, once this computer has a name of its own
    .venv/bin/python home_album.py --restore BACKUP      restore a backup into the empty album folder, then stop
    .venv/bin/python home_album.py add-admin NAME        add an administrator, or set a new password for one
                                                         (asked in the terminal; without one, give it twice on standard input)

It answers devices on the home network only. Plain HTTP is unencrypted. Use --https for a standalone TLS listener.
Stop with Ctrl+C; start it again with the same command. Everything is kept in the album folder.
"""
import argparse, importlib.util, ipaddress, json, os, re, signal, socket, subprocess, sys
from urllib.parse import urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import python_version
if sys.version_info < (3, 12): sys.exit(python_version.wrong_python(then=None if sys.prefix != sys.base_prefix else ['-m', 'venv', '.venv']))
import local_album as local

SETTINGS = ROOT / 'config/family.json'
PORT = 8770
APPS_PORT = 8780        # hosting/apps_port.py
FOLDER = Path.home() / 'OurDaysAlbum'
HOME_NETWORKS = [ipaddress.ip_network(n) for n in ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '::1/128', 'fc00::/7', 'fe80::/10')]


def home_address(text):
    """True for this computer and for the address ranges home networks use. Anything else is the internet."""
    try: address = ipaddress.ip_address(str(text).split('%')[0])
    except ValueError: return False
    if address.version == 6 and address.ipv4_mapped: address = address.ipv4_mapped
    return any(address in network for network in HOME_NETWORKS if network.version == address.version)


def network_address():
    """This computer's address on the home network, or 127.0.0.1 when it has none."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: probe.connect(('192.0.2.1', 9)); address = probe.getsockname()[0]      # sends nothing: it asks which address would be used
    except OSError: address = '127.0.0.1'
    finally: probe.close()
    return address if home_address(address) else '127.0.0.1'


def own_names():
    """Names this computer goes by on a home network, as people may type them into a browser."""
    name = socket.gethostname().lower(); short = name.split('.')[0]
    return {n for n in (name, short, short + '.local') if n and all(c.isalnum() or c in '.-' for c in n)}


def listener_port(port, address, https):
    if https and address:
        import home_tls
        _, expected = home_tls.origin(address, home_address, public_name=True)
        if port is not None and port != expected:
            raise ValueError('--port must match --address (HTTPS defaults to 443)')
        return expected
    return PORT if port is None else port


def proxy_origin(address):
    import home_tls
    host, port = home_tls.origin(address, home_address, public_name=True)
    if host == 'localhost' or host.startswith('127.'):
        raise ValueError('Use the HTTPS address people at home use, not loopback')
    return 'https://' + host + (f':{port}' if port != 443 else '')


def proxy_request(peer, headers, address, aliases):
    """Trust one local hop. Require the proxy to overwrite the client address on every route."""
    if peer != '127.0.0.1' or headers.get_all('X-Forwarded-Proto') != ['https']:
        return False
    forwarded = headers.get_all('X-Forwarded-For', [])
    if len(forwarded) != 1 or headers.get_all('X-Real-IP', forwarded) != forwarded:
        return False
    client = forwarded[0]
    if '%' in client or not home_address(client):
        return False
    hosts = headers.get_all('Host', [])
    if len(hosts) != 1 or headers.get_all('X-Forwarded-Host', hosts) != hosts:
        return False
    if 'Forwarded' in headers:
        return False
    target = urlsplit(address)
    names = {target.hostname, *aliases}
    ports = ('', ':443') if target.port in (None, 443) else (f':{target.port}',)
    return hosts[0].lower() in {name + suffix for name in names for suffix in ports}


CONTAINER_LOCAL_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Our Days</title>
<style>body{font:18px/1.5 system-ui,sans-serif;max-width:34em;margin:12vh auto;padding:0 1.2em;color:#222;background:#faf8f5}
code{font-size:.92em;padding:.1em .3em;border-radius:4px;background:rgba(127,127,127,.15)}
@media(prefers-color-scheme:dark){body{color:#eee;background:#1c1b1a}}</style></head>
<body><h1>Our Days</h1>
<p>This album answers this computer only. Set <code>OURDAYS_HOME_ADDRESS</code> to this server's local IPv4 address and restart the container to open it from other devices at home.</p>
<p lang="uk">Цей альбом відкривається лише на цьому комп’ютері. Укажіть локальну IPv4-адресу цього сервера в <code>OURDAYS_HOME_ADDRESS</code> і перезапустіть контейнер, щоб відкривати його з інших пристроїв удома.</p>
</body></html>
""".encode('utf-8')


def home_handler(base, client_check=home_address):
    class Home(base):
        """The album as local_album.py serves it, for callers on the home network only."""
        protocol_version = 'HTTP/1.1'
        def __init__(self, request, address, server):
            if getattr(server, '_closing', False):
                return
            # Each handshake runs on a separate client thread with a bounded wait.
            context = getattr(server, 'home_tls', None)
            if not context:
                super().__init__(request, address, server)
                return
            request.settimeout(15)
            try:
                connection = context.wrap_socket(request, server_side=True)
            except OSError:
                return
            with connection:
                connection.settimeout(120)
                super().__init__(connection, address, server)

        def _container_local_hint(self):
            if not getattr(self.server, '_local_hint_logged', False):
                self.server._local_hint_logged = True
                print("A browser opened the album from another address. Set OURDAYS_HOME_ADDRESS to this server's "
                      "local IPv4 address and restart the container.", flush=True)
            if urlsplit(self.path).path.startswith('/api/'):
                self.reply(403, {'error': "Set OURDAYS_HOME_ADDRESS to this server's local IPv4 address and restart the container"})
                return
            self.send_response(403)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(CONTAINER_LOCAL_PAGE)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(CONTAINER_LOCAL_PAGE)

        def allowed(self):
            if not client_check(self.client_address[0]): self.reply(403, {'error': 'The album answers on the home network only'}); return False
            proxy = getattr(self.server, 'proxy_url', None)
            if proxy:
                if not proxy_request(self.client_address[0], self.headers, proxy, self.server.hosts):
                    self.reply(403, {'error': 'Use a proxy on this computer only. Check Host, HTTPS and the home client address'})
                    return False
            elif any(key in self.headers for key in ('X-Forwarded-For', 'X-Forwarded-Proto', 'X-Real-IP')):
                self.reply(403, {'error': 'Start with --proxy-url https://photos.example.org for a proxy on this computer, or run album-service.py update --proxy-url with your HTTPS address'})
                return False
            if getattr(self.server, 'container_local', False):
                hosts = self.headers.get_all('Host', [])
                if len(hosts) == 1 and re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]{1,5})?', hosts[0]):
                    if hosts[0].split(':')[0].lower() not in self.server.hosts:
                        self._container_local_hint()
                        return False
            if not super().allowed():
                return False
            # Asked with every request: an administrator can disconnect a computer at any moment.
            self.sending = self.server.apps.sending(self, urlsplit(self.path).path) if hasattr(self.server, 'apps') else None
            return self.sending is not False

        def do_GET(self):
            if urlsplit(self.path).path == '/api/import/history' and hasattr(self.server, 'apps'):
                return self.server.apps.history(self) if self.allowed() else None
            if urlsplit(self.path).path == '/api/import/look' and hasattr(self.server, 'apps'):
                return self.server.apps.looks.request(self) if self.allowed() else None
            return super().do_GET()

        def upload_request(self, path):
            if path == '/api/import/connect' and hasattr(self.server, 'apps'):
                return self.server.apps.connect(self)
            if path == '/api/import/history' and hasattr(self.server, 'apps'):
                return self.server.apps.history(self)
            if path == '/api/import/look' and hasattr(self.server, 'apps'):
                return self.server.apps.looks.request(self)
            return super().upload_request(path)
    return Home


def settings_source(folder, given=None):
    """The settings file this start uses: the one named, config/family.json, or the copy the album kept from an earlier
    start. None: a new album without a settings file. An existing album never falls back to empty settings."""
    if given is not None: return Path(given)
    # A link to a file that is gone counts as present: the start then says so, and does not begin with an empty family.
    for path in (SETTINGS, Path(folder) / 'family.json'):
        if os.path.lexists(path): return path
    if (Path(folder) / 'album.sqlite3').exists():
        raise SystemExit(f'{folder} holds an album without its family.json. Start it with --family FILE (a backup keeps the file in private/family.json).')
    return None


def family_for_home(source, folder, address, prepare=None, *, explicit=False):
    """The family's settings as this album uses them: the same file with this computer's address as the album's
    address. Kept in the album folder, outside anything a browser can download, and readable by its owner only."""
    import album_config
    try: raw = json.loads(Path(source).read_text(encoding='utf-8-sig')) if source else album_config.new_album()     # with or without the mark some Windows editors put first
    except UnicodeDecodeError: raise SystemExit(f'{source}: save it as UTF-8 text (in Notepad: Save as, Encoding: UTF-8)')
    except FileNotFoundError: raise SystemExit(f'{source}: not found.\nCopy config/family.example.json to config/family.json, put your family in it (SETUP.md, step 2) and start again. A new album also starts without --family.')
    except json.JSONDecodeError as e: raise SystemExit(f'{source}: not valid JSON ({e})')
    if not isinstance(raw, dict): raise SystemExit(f'{source}: expected a family settings file (config/README.md)')
    server = raw.get('server') if isinstance(raw.get('server'), dict) else {}
    aliases = server.get('otherHosts', [])
    if not isinstance(aliases, list) or not all(isinstance(h, str) for h in aliases):
        raise SystemExit('server.otherHosts requires a list of bare host names')
    # Preserve the legacy local alias for an implicit listener only.
    if not explicit and isinstance(server.get('host'), str):
        aliases = aliases + [server['host'].split(':')[0]]
    raw['server'] = {'url': address, 'host': address.split('//')[-1],
                     'otherHosts': sorted({h.lower() for h in aliases} - {urlsplit(address).hostname})}
    target = Path(folder) / 'family.json'; draft = Path(folder) / 'family.json.new'
    draft.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding='utf-8'); os.chmod(draft, 0o600)
    try: settings = album_config.load(draft, new=not (Path(folder) / 'album.sqlite3').exists())
    except album_config.ConfigError as e: draft.unlink(); raise SystemExit(str(e).replace(str(draft), str(source)))
    if prepare:
        try:
            prepare()
        except BaseException:
            draft.unlink(missing_ok=True)
            raise
    os.replace(draft, target)
    return target, raw, settings


EMPTY_CATALOG = json.dumps({'schema': 2, 'years': []}).encode('utf-8')
SETUP_TOKEN = b'Our Days initial setup v1'


def interrupted_setup(folder):
    """Only reopen an unfinished new album. A populated folder with a missing database is never a first start."""
    marker = folder / '.creating-album'
    try:
        if marker.is_symlink() or not marker.is_file() or marker.read_bytes() != SETUP_TOKEN:
            return False
        allowed = {marker.name, 'web', 'family.json', 'family.json.new', 'pages-build', 'https'}
        if any(f.name not in allowed or f.is_symlink() for f in folder.iterdir()):
            return False
        web = folder / 'web'
        if any(f.is_symlink() for f in web.rglob('*')):
            return False
        catalog = web / 'assets/manifest.json'
        if not catalog.exists():
            # No pages are built before the catalog. Only the two empty
            # directories of a new album can be present at this point.
            return (not web.exists() or (web.is_dir() and all(
                item.is_dir() and item.name in {'assets', 'media'} and not any(item.iterdir())
                for item in web.iterdir())))
        return not any((web / 'media').iterdir()) and catalog.read_bytes() == EMPTY_CATALOG
    except OSError:
        return False


def select_catalog(web, db, catalog):
    from hosting import shared_edits
    if not db.exists():
        if catalog is not None:
            raise SystemExit('A restored catalog requires its database.')
        url = '/assets/manifest.json'
        try:
            with (web / url[1:]).open('xb') as out:
                out.write(EMPTY_CATALOG)
        except FileExistsError:
            if shared_edits.catalog_file(web, url).read_bytes() != EMPTY_CATALOG:
                raise SystemExit('Existing album catalog is not empty. Check the album folder.') from None
        return url
    # Keep the choice on the next restart. Never create an empty first
    # archive to make an existing database open.
    try:
        with shared_edits.opened(db.resolve().as_uri() + '?mode=ro', uri=True) as con:
            if con.execute("SELECT 1 FROM settings WHERE key='archive.folded'").fetchone():
                return '/api/library'
            if catalog is None:
                catalog = shared_edits.archive_key(web, con)
        path = shared_edits.catalog_file(web, catalog)
        for year in json.loads(path.read_text(encoding='utf-8'))['years']:
            shared_edits.catalog_file(web, year['url'])
        return catalog
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit('Check the recorded album catalog and year files before starting.') from None


def build(folder, family, port=None, address=None, this_computer_only=False, client_check=home_address, document_check=None, https=False, renew_https=False, catalog=None, rehearsal=False, proxy_url=None, cert_file=None, key_file=None, container=None, apps_port=None):
    """Make or open the album in `folder` for the family in `family` and return (server, facts). The server is ready but
    not yet serving: call serve_forever(). `family` None: see settings_source. `container`: how the album is reached inside
    Docker, 'published' (through a published port) or 'host' (the network of the computer itself). `apps_port`: see
    hosting/apps_port.py; the album opens it in serve(), never here."""
    from hosting import apps_port as apps, shared_edits, uploads
    folder = Path(folder); web = folder / 'web'; db = folder / 'album.sqlite3'
    first_start = not db.exists()
    marker = folder / '.creating-album'
    if first_start and catalog is not None:
        raise SystemExit('A restored catalog requires its database.')
    if folder.exists() and first_start and any(folder.iterdir()) and not interrupted_setup(folder):
        raise SystemExit(f'{folder} already holds other files. Choose an empty folder for the album, or a new name: it is made for you.')
    shared_edits.check_compatible(db)  # before rebuilding pages or replacing settings
    family = settings_source(folder, family)
    explicit = bool(address or proxy_url)
    try:
        port = listener_port(port, address, https)
        if proxy_url is not None:
            if https or address or cert_file or key_file or renew_https:
                raise ValueError('Use --proxy-url alone for a local HTTPS proxy')
            address = proxy_url = proxy_origin(proxy_url)
            this_computer_only = True
        elif not https and address and not address.startswith('http://'):
            raise ValueError('Use --https for direct HTTPS or --proxy-url for a local proxy')
        if (cert_file or key_file) and not (cert_file and key_file and address and https and not renew_https):
            raise ValueError('Use --cert-file and --key-file together with --https and --address')
        if not (https or proxy_url or rehearsal or first_start) and (folder / 'family.json').is_file():
            previous = json.loads((folder / 'family.json').read_text(encoding='utf-8'))
            if previous.get('server', {}).get('url', '').startswith('https://'):
                raise ValueError('This album uses HTTPS. Start with --https or --proxy-url')
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    network = '127.0.0.1' if this_computer_only else network_address()
    bind = '127.0.0.1' if network == '127.0.0.1' else '0.0.0.0'
    with socket.socket() as probe:                  # before anything is written: is the port free? (0: any free port, for tests)
        # Windows lets a second program take a port that is in use unless asked not to; elsewhere this option only allows a quick restart.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if os.name == 'nt' else socket.SO_REUSEADDR, 1)
        probe.bind((bind, port)); port = probe.getsockname()[1]
    folder.mkdir(parents=True, exist_ok=True); os.chmod(folder, 0o700)      # family photos: for the owner of the folder only
    if not https and (renew_https or (folder / 'https').exists() or any(folder.glob('https-previous-*'))):
        raise SystemExit('This album uses HTTPS. Start it with --https')
    scheme = 'https' if https else 'http'
    address = address or f'{scheme}://{network}:{port}'
    if https:
        import home_tls
        try:
            host = home_tls.host_for(address, port, home_address, public_name=bool(cert_file))
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    context = public = details = None

    def prepare_tls():
        nonlocal context, public, details
        try:
            if cert_file:
                context, public, details = home_tls.own_context(cert_file, key_file, host, folder)
            else:
                context, public, details = home_tls.prepare(folder, host, renew_https)
        except (OSError, ValueError) as exc:
            raise SystemExit(f'HTTPS setup failed. {exc}') from exc

    if first_start and not marker.exists():
        with marker.open('xb') as out:
            out.write(SETUP_TOKEN)
    try:
        settings_file, raw, settings = family_for_home(family, folder, address, prepare_tls if https else None, explicit=explicit)
    except SystemExit:
        # A refused settings file or TLS configuration has not started an album.
        if first_start and list(folder.iterdir()) == [marker]:
            marker.unlink()
        raise
    (web / 'assets').mkdir(parents=True, exist_ok=True); (web / 'media').mkdir(exist_ok=True)
    catalog = select_catalog(web, db, catalog)
    local.build_pages(folder / 'pages-build', web, settings_file, catalog)
    hosts = shared_edits.family_hosts(web) | own_names() | {network}
    if container == 'published': hosts = shared_edits.family_hosts(web)      # the container's own name and address mean nothing at home
    if proxy_url or cert_file:
        hosts = {h.lower() for h in settings.server_hosts}
    server = shared_edits.serve(web, db, port, hosts=hosts, uploads=True, bind=bind, rehearsal=rehearsal)
    if not marker.is_symlink() and marker.is_file() and marker.stat().st_size == len(SETUP_TOKEN) and marker.read_bytes() == SETUP_TOKEN:
        marker.unlink(missing_ok=True)
    server.backup.family_path = settings_file.resolve()
    server.proxy_url = proxy_url
    server.own_certificate = bool(cert_file)
    server.backup.container = bool(container)
    # Behind a published port every caller can look like home. A port of this computer only needs no such check.
    server.admin.callers_unknown = container == 'published' and urlsplit(address).hostname not in ('localhost', '127.0.0.1')
    server.container_local = container == 'published' and urlsplit(address).hostname in ('localhost', '127.0.0.1')
    if https:
        import ssl
        server.admin.certificate_ends = ssl.cert_time_to_seconds(details['expires'])
        server.home_tls = context
        server.public_ca = public
    server.RequestHandlerClass = home_handler(local.local_handler(shared_edits.Handler, web), client_check)
    if not rehearsal:
        server.apps = apps.AppsPort(server, bind, needed=not (https or proxy_url) and (bind != '127.0.0.1' or bool(container)),
                                    port=apps_port, missing=container == 'published' and apps_port is None)
    store = server.uploads; uploads.save_homes(db, raw, startup=True)
    checks = 'a stand-in' if document_check else 'on' if store.available else 'off'
    if document_check or not store.available:       # Screenshot markers and optional visual checks still apply without OCR.
        store.ocr_function = document_check or (lambda path: {'suspected': False, 'reason': ''}); store.available = True; store.wake.set()
    if not rehearsal:
        local.wait(lambda: store.index_ready, 'the album index')
    totals = store.catalog(); port = server.server_address[1]
    # The album's name and members as they are now: what was changed on the admin page replaces what the file says.
    live = server.store.site_settings(); source = settings.source_language; name = lambda labels: labels.get(source) or next(iter(labels.values()), '')
    facts = {'address': address, 'numbers': address if https or proxy_url or container == 'published' else f'http://{network}:{port}', 'here': address if proxy_url or cert_file else f'{scheme}://127.0.0.1:{port}', 'homeNetwork': bind != '127.0.0.1',
             'album': ' · '.join(filter(None, (name(live['site']['title']), name(live['site']['caption'])))),
             'members': [name(m['name']) for m in live['members']], 'photos': totals['totalPhotos'], 'events': totals['totalEvents'],
             'waiting': len(server.admin.held_sorted(fresh=True) or []), 'documentCheck': checks,
             'backupSet': bool(server.admin.backup_status().get('folder')),
             'admins': [a['name'] for a in server.admin.accounts.all()], 'folder': str(folder), 'db': str(db)}
    if https:
        facts['tls'] = details
    return server, facts


def add_admin(db, name):
    """Create an administrator or set a new password for one. The password is asked for in the terminal by the service's
    own command and goes nowhere else. Returns True when it was stored."""
    return subprocess.run([sys.executable, '-B', str(ROOT / 'hosting/shared_edits.py'), 'add-admin', name, '--db', str(db)]).returncode == 0


def serve(server):
    server.backup.watch()
    server.apps.start()
    try: server.serve_forever()
    except KeyboardInterrupt: print()


def main():
    local.plain_output()
    p = argparse.ArgumentParser(description='The album for your own family, on a computer at home. See SETUP.md.')
    p.add_argument('command', nargs='?', choices=['add-admin'], help='add-admin NAME: add an administrator or set a new password')
    p.add_argument('name', nargs='?')
    p.add_argument('--family', help='your family settings file (default: config/family.json, then the copy in the album folder; a new album needs none)')
    p.add_argument('--folder', default=str(FOLDER), help=f'where the album is kept (default: {FOLDER})')
    p.add_argument('--catalog', help='recorded /assets/ catalog path for a restored album')
    p.add_argument('--restore', metavar='BACKUP', help='restore a backup of an album into the empty folder --folder, then stop')
    p.add_argument('--port', type=int)
    p.add_argument('--proxy-url', help='family HTTPS address served by a proxy on this computer')
    p.add_argument('--cert-file', type=Path, help='existing full chain in PEM format')
    p.add_argument('--key-file', type=Path, help='matching private key outside the album')
    p.add_argument('--this-computer-only', action='store_true', help='answer this computer only, not the home network')
    p.add_argument('--https', action='store_true', help='serve only HTTPS with an album-specific certificate')
    p.add_argument('--renew-https', action='store_true', help='replace the local certificate and CA, requiring new trust on devices')
    p.add_argument('--address', help='the address the family types, such as http://album.local:8770')
    p.add_argument('--apps-port', type=int, help=f'the encrypted port for the import apps, opened with the first code for a computer (default: the first free one from {APPS_PORT})')
    p.add_argument('--container', choices=['published', 'host'], help=argparse.SUPPRESS)      # container.py says how Docker reaches the album
    a = p.parse_args()
    folder = Path(a.folder).expanduser().resolve(); db = folder / 'album.sqlite3'
    # Commands as the person has to type them: the same Python, the same script, the same folder.
    python = os.path.relpath(sys.executable) if Path(sys.executable).is_relative_to(Path.cwd()) else sys.executable
    me = f'{python} {sys.argv[0]}'; where = '' if a.folder == str(FOLDER) else f' --folder {a.folder}'; add = f'{me} add-admin NAME{where}'
    if a.command == 'add-admin':
        if not a.name: p.error(f'add-admin needs a name: {add}')
        if not db.is_file(): sys.exit(f'No album in {folder} yet. Start it once first: {me}{where}')
        sys.exit(0 if add_admin(db, a.name) else 1)
    if a.restore is not None:           # also an empty name, from a script with an unset variable
        import restore
        if a.family or a.catalog: p.error('--restore takes the family settings and the catalog from the backup')
        sys.exit(restore.main(a.restore, folder, 'docker compose up -d' if a.container else f'{me}{where}', bool(a.container)))
    if a.renew_https and not a.https: p.error('Only use --renew-https with --https')
    if a.address: a.address = a.address.rstrip('/')
    if a.address and not re.fullmatch(r'https?://[A-Za-z0-9.\-]+(:\d{1,5})?', a.address): p.error('--address: expected an address without a path, such as http://album.local:8770')
    try: a.port = listener_port(a.port, a.address, a.https)
    except ValueError as exc: p.error(str(exc))
    if a.apps_port is not None and (not 1024 <= a.apps_port <= 65535 or a.apps_port == a.port): p.error('--apps-port: another port than the album, from 1024 to 65535')
    def stop(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    import readers
    fits = tuple(sys.version_info[:2]) in python_version.fitting()
    if importlib.util.find_spec('PIL') is None:       # nothing is set up yet, or this is not the Python of step 1
        sys.exit('Set the album up first: step 1 of SETUP.md. Then use the Python of its environment, .venv. / Спершу налаштуйте альбом: крок 1 у SETUP.md. Потім запускайте Python із його середовища, .venv.' if fits else python_version.wrong_python(then=['-m', 'venv', '--clear', sys.prefix if sys.prefix != sys.base_prefix else '.venv']))
    if not fits and not readers.MARKER.exists(): print(python_version.without_readers(), file=sys.stderr, flush=True)
    readers.activate()
    try: server, facts = build(folder, Path(a.family).expanduser() if a.family is not None else None, a.port, a.address, a.this_computer_only, https=a.https, renew_https=a.renew_https, catalog=a.catalog, proxy_url=a.proxy_url, cert_file=a.cert_file, key_file=a.key_file, container=a.container, apps_port=a.apps_port)
    except OSError as e:
        if e.errno == 13:
            sys.exit('This account cannot bind the port. Use --proxy-url https://photos.example.org '
                     'on this computer or --address https://photos.example.org:8770 with --port 8770.')
        if e.errno in (48, 98, 10048, 10013) or getattr(e, 'winerror', None) in (10048, 10013): sys.exit(f'Port {a.port} is taken. Stop the other album, or pass --port with another number.')
        raise
    try:
        # Only here, where somebody can read it: the automatic start (runner.py) shows no output and makes no code.
        code = server.admin.setup.make()
        address = facts['address']
        if a.container:
            import container
            print(container.welcome(facts, code, a.container), flush=True)
            serve(server)
            return
        print(f"\n{facts['album']} is running.")
        if a.proxy_url:
            print("  HTTPS through the local proxy. Check the proxy from a second home device.")
        elif a.cert_file:
            print(f"  Your HTTPS certificate expires {facts['tls']['expires']}")
        elif a.https:
            print(f"  Public certificate for your devices  {folder / 'https/ca.crt'}")
            print(f"  Verify its SHA-256 fingerprint       {facts['tls']['fingerprint']}")
            print(f"  Renew before                         {facts['tls']['expires']}")
            print("  Only share ca.crt. Keep server.key private. See SETUP.md for device trust.")
        else:
            print("  HTTP is unencrypted. Use loopback for local setup or --https before sharing on the LAN.")
        if a.proxy_url: print(f"  Open it on any device at home:   {address}/")
        elif facts['homeNetwork']: print(f"  Open it on any device at home:   {address}/\n  On this computer:                {facts['here']}/")
        else: print(f"  Open it on this computer:        {facts['here']}/\n  It answers this computer only" + ('.' if a.this_computer_only else ': no home network was found.'))
        print(f"  Family:                          {', '.join(facts['members']) or 'nobody yet: add people on the admin page'}")
        print(f"  Photos:                          {facts['photos']} in {facts['events']} events; {facts['waiting']} waiting on the admin page")
        print(f"  Add photos with the app:         connect the Our Days app to {facts['numbers'] if address.startswith('http://') else address}")
        print(f"  Add photos in a browser:         {address}/upload.html")
        print(f"  Admin page:                      {address}/admin.html   " + (f"(administrators: {', '.join(facts['admins'])})" if facts['admins'] else '(needs its first administrator: see below)' if code else f'(closed until you add an administrator: {add})'))
        print(f"  TV view:                         {address}/tv.html")
        print('  Document check:                  ' + {'on': 'on: photos of documents are held back for an administrator', 'a stand-in': 'a stand-in'}.get(facts['documentCheck'], 'limited: text recognition is unavailable. Some documents may be missed (SETUP.md, step 1)'))
        print(f"  Kept in:                         {facts['folder']}   (set a backup folder on the admin page)")
        if code:
            print(f"\n  Setup code:                      {code}")
            print('  Open the admin page and enter this code to become the first administrator: the person who looks at held')
            print('  photos, hides or returns photos and changes settings. The code works once. A restart makes a new one.')
            print(f'  Or add the administrator in a terminal: {add}\n')
        print(('Only devices on the home network are answered. ' if facts['homeNetwork'] else '') + 'Stop with Ctrl+C; start again with the same command.', flush=True)
        serve(server)
    finally:
        server.backup.stop.set()
        video = getattr(server.admin, 'highlight_video', None)
        if video: video.close()
        server.server_close()
        server.uploads.close()


if __name__ == '__main__':
    main()
