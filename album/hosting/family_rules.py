"""What one album knows about its family: who belongs to it, where home is, and how photos are placed.

Each album has its own `FamilyRules`, as `UploadStore.family_rules`. Nothing here belongs to the whole program: several
albums in one process must never read each other's names or homes. A rule that needs the family gets this object from its
album. There is no default on purpose: a missing one is an error, not another family."""
import datetime as dt
import json
from pathlib import Path
if __package__:
    from .edit_rules import person_key, primary_name
else:
    from edit_rules import person_key, primary_name

FAMILY_FILE = 'family-settings.json'


def clean_homes(homes):
    """Check the homes of a family settings file and return them in the form the trip rule uses."""
    if not isinstance(homes, list) or len(homes) > 50:
        raise ValueError('Homes: expected a list')
    out = []
    for h in homes:
        if (not isinstance(h, dict) or any(type(h.get(k)) not in (int, float) for k in ('lat', 'lon'))
                or not -90 <= h['lat'] <= 90 or not -180 <= h['lon'] <= 180):
            raise ValueError('Homes: each home needs lat and lon')
        days = []
        for key, open_end in (('from', '0001-01-01'), ('until', '9999-12-31')):
            day = h.get(key) or open_end
            try:
                dt.date.fromisoformat(day)
            except (TypeError, ValueError):
                raise ValueError('Homes: dates look like 2019-09-01, or null for no limit')
            days.append(day)
        out.append({'id': str(h.get('id', ''))[:32], 'name': str(h.get('name', ''))[:200], 'place': str(h.get('place', ''))[:200],
                    'lat': float(h['lat']), 'lon': float(h['lon']), 'from': days[0], 'until': days[1]})
    return out


class FamilyRules:
    """`members`: id -> display name in the album's source language. `aliases`: normalised name of a photo library -> id.

    `homes`, `away_km`, `bridge_km` and `weekly` come from the settings file of a checkout. In an installed album the
    database has them, and wins: see `UploadStore.trip_settings` and `group_settings`. They are private to the service and
    never in the web root, so no browser can download them."""

    def __init__(self, settings, path=None):
        """`settings`: the content of a family settings file."""
        if not isinstance(settings['members'], list):
            raise RuntimeError(f'{path}: no family members')
        grouping = settings.get('grouping', {})
        self.path = path
        self.use(settings['members'], settings['site']['sourceLanguage'])
        self.homes = clean_homes(settings.get('homes', []))     # [{'id','name','place','lat','lon','from','until'}]
        self.away_km = float(grouping.get('awayKm', 60))        # how far from home a trip starts
        self.coast_km = float(grouping.get('coastKm', 25))      # see UploadStore.country
        # Placing new photos by itself (UploadStore.auto_groups): trip days with one empty day between them join when
        # closer than `bridge_km`; `weekly` puts photos taken at home into one event per week.
        self.bridge_km = float(grouping.get('bridgeKm', 300))
        self.weekly = grouping.get('weeklyHomeGroups', True) is not False

    @classmethod
    def read(cls, webroot=None):
        """From `<webroot>/family-settings.json`, written by the site build on the server, or `config/family.json` beside
        this code when running from a checkout (tests, previews)."""
        config = Path(__file__).resolve().parent.parent / 'config'
        places = ([Path(webroot) / FAMILY_FILE] if webroot else []) + [config / 'family.json', config / 'family.example.json']
        path = next((p for p in places if p.is_file()), None)
        if not path:
            raise RuntimeError('Family settings not found: expected ' + ' or '.join(map(str, places))
                               + '. The site build writes this file; deploy the site first.')
        return cls(json.loads(path.read_text(encoding='utf-8')), path)

    def use(self, members, source):
        """Use this list of family members from now on: at start from the family settings file, and again whenever the
        administrator changes the members on the admin page."""
        self.members = {m['id']: primary_name(m['name'], source) for m in members}
        self.aliases = {person_key(a): m['id'] for m in members for a in m['aliases']}

    def family(self, photo):
        """The ids of the family members that a photo names, sorted. Other names say nothing."""
        return sorted({self.aliases.get(person_key(s)) for s in photo.get('people', []) + photo.get('selections', [])} - {None})
