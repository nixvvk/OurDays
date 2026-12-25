"""The family settings file: who is in the family, where home is, how photos are grouped, where the album runs.

One file, `config/family.json`, replaces the names, homes and addresses that used to be written into the code.
`config/family.example.json` is a made-up family to copy from. Fields are described in `config/README.md`.

    import album_config
    cfg = album_config.load()
    cfg.member_names('en')   # {'me': 'Anna', ...}
    cfg.alias_ids()          # {'anna': 'me', ...} keys normalised with album_config.normalize
    cfg.home_on(date)        # the home in force on that day, or None
"""
import datetime as dt, json, os, re, unicodedata
from pathlib import Path
from hosting.home_rules import MAX_AWAY_KM, member_group, primary_name

CONFIG_DIR = Path(__file__).resolve().parent / 'config'
DEFAULT = CONFIG_DIR / 'family.json'
EXAMPLE = CONFIG_DIR / 'family.example.json'

def default_path():
    """The family's own settings file, or the made-up example family when a checkout has none yet (tests, a first look)."""
    return DEFAULT if DEFAULT.is_file() else EXAMPLE
ID = re.compile(r'[a-z][a-z0-9_-]{0,31}')
LANG = re.compile(r'[a-z]{2}')
GROUPING = {'awayKm': 60, 'bridgeKm': 300, 'coastKm': 25, 'weeklyHomeGroups': True}


class ConfigError(ValueError):
    """The settings file is missing something or holds a value that cannot be used."""


def normalize(name):
    """How a name from a photo library is compared with an alias."""
    return unicodedata.normalize('NFC', str(name)).strip().lower()


def _need(ok, message):
    if not ok: raise ConfigError(message)


def _text(value, where, limit=200):
    _need(isinstance(value, str) and value.strip() and len(value) <= limit and not re.search(r'[\x00-\x1f<>]', value), f'{where}: expected a short line of text')
    return value


def _date(value, where):
    if value is None: return None
    try: return dt.date.fromisoformat(value)
    except (TypeError, ValueError): raise ConfigError(f'{where}: expected a date like 2019-09-01 or null')


def _number(value, where, low, high):
    _need(type(value) in (int, float) and low <= value <= high, f'{where}: expected a number from {low} to {high}')
    return value


def _labels(value, where, languages, source, require_source=True):
    _need(isinstance(value, dict) and (source in value if require_source else bool(value)), f'{where}: needs at least the "{source}" text' if require_source else f'{where}: needs a name in at least one language')
    for lang, text in value.items():
        _need(lang in languages, f'{where}: "{lang}" is not one of the site languages')
        _text(text, f'{where}.{lang}')
    return dict(value)


def new_album():
    """The settings of a new album whose family has written no settings file. People and homes are added on the admin page."""
    return {'site': {'title': {'en': 'Our Days', 'uk': 'Наші дні'}, 'caption': {'en': 'Family album', 'uk': 'Сімейний альбом'},
                     'sourceLanguage': 'en', 'languages': ['en', 'uk']}, 'members': [], 'homes': []}


class Config:
    def __init__(self, data):
        _need(isinstance(data, dict), 'the settings file must hold one JSON object')
        site = data.get('site'); _need(isinstance(site, dict), 'site: missing')
        langs = site.get('languages')
        _need(isinstance(langs, list) and langs and len(set(langs)) == len(langs) and all(isinstance(l, str) and LANG.fullmatch(l) for l in langs), 'site.languages: expected a list such as ["en","uk"]')
        source = site.get('sourceLanguage'); _need(source in langs, 'site.sourceLanguage: must be one of site.languages')
        self.languages, self.source_language = list(langs), source
        self.title = _labels(site.get('title'), 'site.title', langs, source)
        self.caption = _labels(site.get('caption'), 'site.caption', langs, source)
        note = site.get('uploadNote', {}); _need(isinstance(note, dict) and all(l in langs and isinstance(t, str) and len(t) <= 300 and not re.search(r'[\x00-\x1f<>]', t) for l, t in note.items()), 'site.uploadNote: expected a short line of text per language')
        self.upload_note = dict(note)
        defaults = {lang: 'Старі фото' if lang == 'uk' else 'Old photos' for lang in langs}
        self.old_photos = _labels(site.get('oldPhotosTitle', defaults), 'site.oldPhotosTitle', langs, source)
        _need(type(site.get('festive', False)) is bool, 'site.festive: expected true or false')
        design = site.get('design', 'christmas' if site.get('festive') else 'light')
        self.design = design if design in ('light', 'dark', 'christmas') else 'light'
        self.festive = self.design == 'christmas'

        members = data.get('members'); _need(isinstance(members, list), 'members: expected a list (use [] before the first import)')
        self.members, seen, aliases = [], set(), {}
        for i, m in enumerate(members):
            where = f'members[{i}]'
            _need(isinstance(m, dict) and isinstance(m.get('id'), str) and ID.fullmatch(m['id']), f'{where}.id: expected a short id of small latin letters, such as "anna"')
            _need(m['id'] not in seen, f'{where}.id: "{m["id"]}" is used twice'); seen.add(m['id'])
            name = _labels(m.get('name'), f'{where}.name', langs, source, require_source=False)
            if source not in name: name[source] = primary_name(name, source)
            names = m.get('aliases'); _need(isinstance(names, list) and names, f'{where}.aliases: list the names this person has in the photo libraries')
            for a in names:
                key = normalize(_text(a, f'{where}.aliases'))
                _need(aliases.get(key, m['id']) == m['id'], f'{where}.aliases: "{a}" already belongs to "{aliases.get(key)}"')
                aliases[key] = m['id']
            kind = m.get('kind', 'person'); _need(kind in ('person', 'pet'), f'{where}.kind: expected "person" or "pet"')
            try:
                group = member_group(m)
            except ValueError as error:
                raise ConfigError(f'{where}.group: expected pets for a pet or family, relatives or friends for a person') from error
            shown = m.get('album', True); _need(isinstance(shown, bool), f'{where}.album: expected true or false')
            self.members.append({'group': group, 'id': m['id'], 'name': name, 'aliases': list(names), 'born': _date(m.get('born'), f'{where}.born'), 'kind': kind,
                                 'album': not (shown is False and kind == 'person' and group != 'family')})
        self._aliases = aliases

        homes = data.get('homes', []); _need(isinstance(homes, list), 'homes: expected a list')
        self.homes, seen = [], set()
        for i, h in enumerate(homes):
            where = f'homes[{i}]'
            _need(isinstance(h, dict) and isinstance(h.get('id'), str) and ID.fullmatch(h['id']) and h['id'] not in seen, f'{where}.id: expected a short unique id, such as "bristol"'); seen.add(h['id'])
            start, end = _date(h.get('from'), f'{where}.from'), _date(h.get('until'), f'{where}.until')
            _need(not (start and end) or start <= end, f'{where}: "from" is after "until"')
            self.homes.append({'id': h['id'], 'name': _text(h.get('name'), f'{where}.name'), 'place': _text(h.get('place'), f'{where}.place'),
                               'lat': _number(h.get('lat'), f'{where}.lat', -90, 90), 'lon': _number(h.get('lon'), f'{where}.lon', -180, 180),
                               'from': start or dt.date.min, 'until': end or dt.date.max})
        ordered = sorted(self.homes, key=lambda h: h['from'])
        for a, b in zip(ordered, ordered[1:]): _need(a['until'] < b['from'], f'homes: "{a["id"]}" and "{b["id"]}" overlap in time')

        grouping = data.get('grouping', {}); _need(isinstance(grouping, dict) and set(grouping) <= set(GROUPING), 'grouping: unknown setting; allowed: ' + ', '.join(GROUPING))
        g = {**GROUPING, **grouping}
        self.away_km = _number(g['awayKm'], 'grouping.awayKm', 1, MAX_AWAY_KM)
        self.bridge_km = _number(g['bridgeKm'], 'grouping.bridgeKm', 0, 20000)
        self.coast_km = _number(g['coastKm'], 'grouping.coastKm', 0, 200)
        _need(type(g['weeklyHomeGroups']) is bool, 'grouping.weeklyHomeGroups: expected true or false'); self.weekly_home_groups = g['weeklyHomeGroups']

        server = data.get('server', {}); _need(isinstance(server, dict), 'server: expected an object')
        self.server_url = server.get('url', 'http://127.0.0.1'); _need(isinstance(self.server_url, str) and re.fullmatch(r'https?://[A-Za-z0-9.\-]+(:\d{1,5})?', self.server_url), 'server.url: expected an address such as http://album.local, without a trailing slash')
        self.server_host = server.get('host', self.server_url.split('//')[1]); _need(isinstance(self.server_host, str) and re.fullmatch(r'[A-Za-z0-9.\-]+(:\d{1,5})?', self.server_host), 'server.host: expected a host name such as album.local')
        others = server.get('otherHosts', []); _need(isinstance(others, list) and all(isinstance(h, str) and re.fullmatch(r'[A-Za-z0-9.\-]+', h) for h in others), 'server.otherHosts: expected a list of host names')
        self.server_hosts = sorted({self.server_url.split('//')[1].split(':')[0], self.server_host.split(':')[0], *others})
        self.server_ssh = server.get('ssh', ''); _need(isinstance(self.server_ssh, str) and re.fullmatch(r'[A-Za-z0-9._@\-]*', self.server_ssh), 'server.ssh: expected an ssh name such as album@album.local')

    def member_ids(self): return [m['id'] for m in self.members]
    def member_names(self, lang=None):
        """Display name per member id; a language without its own name falls back to the source language."""
        lang = lang or self.source_language
        return {m['id']: primary_name(m['name'], self.source_language, lang) for m in self.members}
    def alias_ids(self): return dict(self._aliases)
    def member_of(self, name): return self._aliases.get(normalize(name))
    def home_on(self, day): return next((h for h in self.homes if h['from'] <= day <= h['until']), None)
    def public(self):
        """What the pages need. No homes and no server address: those stay out of anything a browser downloads."""
        return {'site': {'title': self.title, 'caption': self.caption, 'uploadNote': self.upload_note, 'oldPhotosTitle': self.old_photos, 'sourceLanguage': self.source_language, 'languages': self.languages, 'festive': self.festive, 'design': self.design},
                'members': [{'id': m['id'], 'group': m['group'], 'name': m['name'], 'aliases': m['aliases'], **({'kind': 'pet'} if m['kind'] == 'pet' else {}), **({} if m['album'] else {'album': False})} for m in self.members]}
    def service(self):
        """What the album service on the server needs. The site build writes it into the web root as family-settings.json,
        so it is downloadable on the home network: no homes. `hosts` are the names the server answers to, which
        anyone opening the album already knows."""
        return {**self.public(), 'grouping': {'coastKm': self.coast_km}, 'hosts': self.server_hosts}


def load(path=None, new=False):
    """Read and check the settings file. `ALBUM_CONFIG` names another file; the default is config/family.json, or the
    example family when that file does not exist yet. `new`: for an album that does not exist yet. Its homes cannot be
    the placeholder 0,0; an existing album with one still starts."""
    path = Path(path or os.environ.get('ALBUM_CONFIG') or default_path())
    try: data = json.loads(path.read_text(encoding='utf-8-sig'))     # with or without the mark some Windows editors put first
    except FileNotFoundError: raise ConfigError(f'{path}: not found. Copy config/family.example.json to config/family.json and fill it in.')
    except UnicodeDecodeError: raise ConfigError(f'{path}: save it as UTF-8 text (in Notepad: Save as, Encoding: UTF-8)')
    except json.JSONDecodeError as e: raise ConfigError(f'{path}: not valid JSON ({e})')
    try:
        config = Config(data)
        for home in config.homes if new else ():
            _need(home['lat'] or home['lon'], f'homes: "{home["id"]}" is at 0,0. Enter the coordinates of the town, or leave this home out')
        return config
    except ConfigError as e: raise ConfigError(f'{path}: {e}')


if __name__ == '__main__':
    import sys
    try: cfg = load(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None)
    except ConfigError as e: sys.exit(f'Settings file problem: {e}')
    if len(sys.argv) > 2:  # python3 album_config.py <file or ""> <setting>: print one value, for shell scripts
        value = {'server.url': cfg.server_url, 'server.host': cfg.server_host, 'server.ssh': cfg.server_ssh}.get(sys.argv[2])
        if value is None: sys.exit('Unknown setting ' + sys.argv[2])
        print(value)
    else: print(f'OK: {len(cfg.members)} family members, {len(cfg.homes)} homes, languages {", ".join(cfg.languages)}')
