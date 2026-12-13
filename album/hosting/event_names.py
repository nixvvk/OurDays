"""Event titles from a private snapshot. No database, clock, model or network.

The caller supplies facts about visible photos, including confirmed face counts
per distinct photo. Keep these inputs private. Only the chosen public words
go into the recipe. A preview is the same calculation as a saved suggestion.
"""
import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

LIMIT = 40
# A small allowlist. Do not infer the holiday calendar from UI language.
CALENDAR = {
    code: ("01-01", "12-25") for code in ("AT", "CA", "DE", "ES", "FR", "GB", "IT", "NO", "PT", "US")
}
CALENDAR["UA"] = ("01-01",)


@dataclass(frozen=True)
class Person:
    name: tuple[str, str]                 # public English and Ukrainian labels
    confirmed: int                        # distinct visible photos, no library-only tags
    born: str = ""                        # private ISO date or year
    earlier_home_events: int | None = None


@dataclass(frozen=True)
class Facts:
    key: str
    start: dt.date
    end: dt.date
    place: tuple[str, str] = ("", "")
    location: str = "unknown"             # home, away or unknown
    trip: bool = False
    country_code: str = ""                # only when unambiguous
    country: tuple[str, str] = ("", "")
    stops: tuple[tuple[str, str], ...] = ()  # observed route, in order
    hemisphere: str = ""                  # N or S, leave blank across hemispheres
    earlier_trip: bool = False             # to this same place
    same_season_return: bool = False       # same place, same season, earlier year
    period: str = ""                       # only if all capture times support it
    home_week: bool = False
    total: int = 0
    people: tuple[Person, ...] = ()
    earlier_home_events: int = 0
    birthdays: bool = False
    family_dates: tuple[tuple[str, tuple[str, str]], ...] = ()  # opt-in MM-DD and public labels


@lru_cache(maxsize=1)
def templates():
    file = Path(__file__).resolve().parents[1] / "locales" / "event-names.json"
    return json.loads(file.read_text(encoding="utf-8"))


def render(recipe, language):
    index = {"en": 0, "uk": 1}[language]
    template = templates()[recipe["pattern"]][recipe["wording"]][index]
    return template.format_map({name: label[index] for name, label in recipe["slots"].items()})


def _label(pair):
    return len(pair) == 2 and all(isinstance(s, str) and s.strip() and s == s.strip()
                                  and s.isprintable() for s in pair)


def _includes(facts, month_day, after=None):
    if len(month_day) != 5:
        return False
    for year in range(facts.start.year, facts.end.year + 1):
        try:
            day = dt.date.fromisoformat(f"{year:04d}-{month_day}")
        except ValueError:
            continue
        if facts.start <= day <= facts.end and (after is None or day >= after):
            return True
    return False


def _part(day):
    terms = templates()
    wording = terms["part"][min(2, (day.day - 1) // 10)]
    return [word.format(month=name) for word, name in zip(wording, terms["months"][day.month - 1])]


def _duration(days):
    if days == 14:
        return templates()["weeks"]
    unit = templates()["days"]
    uk = unit[1]
    if days % 100 not in (11, 12, 13, 14):
        if days % 10 == 1:
            uk = templates()["day_units"][0]
        elif days % 10 in (2, 3, 4):
            uk = templates()["day_units"][1]
    return [f"{days} {unit[0]}", f"{days} {uk}"]


def _candidates(f):
    terms = templates()
    days = (f.end - f.start).days + 1
    home = f.location == "home" and not f.trip
    away = f.location == "away"
    place = _label(f.place)
    people = sorted((p for p in f.people if _label(p.name)
                     and 3 <= p.confirmed <= f.total <= p.confirmed * 5),
                    key=lambda p: (-p.confirmed, tuple(p.name)))
    if f.birthdays is True:
        for p in people:
            try:
                birth = dt.date.fromisoformat(p.born)
            except ValueError:
                continue
            if birth.isoformat() == p.born and _includes(f, p.born[5:], birth):
                yield "person.birthday", dict(person=p.name)

    holidays = [(md, terms["holiday"][md]) for md in CALENDAR.get(f.country_code, ())]
    for md, name in (*sorted(f.family_dates), *holidays):
        if not _label(name) or not _includes(f, md):
            continue
        if home:
            yield "home.holiday", dict(holiday=name)
        elif away and f.trip and place:
            yield "trip.holiday", dict(holiday=name, place=f.place)

    if away and f.trip:
        if len({s[0] for s in f.stops if _label(s)}) >= 3 and all(map(_label, f.stops)):
            yield "trip.route", dict(route=[" → ".join(names) for names in zip(*f.stops)])
        if days >= 8 and f.country_code and _label(f.country):
            yield "trip.long", dict(country=f.country, duration=_duration(days))
        if place:
            if (days == 2 and f.start.weekday() == 5) or (days == 3 and f.start.weekday() in (4, 5)):
                yield "trip.weekend", dict(place=f.place)
            first, last = (f.start.month % 12) // 3, (f.end.month % 12) // 3
            season = None
            if first == last and days <= 90 and f.hemisphere in ("N", "S"):
                season = terms["season"][(first + (2 if f.hemisphere == "S" else 0)) % 4]
            if f.earlier_trip:
                yield "trip.back", dict(place=f.place, season=season if f.same_season_return else None)
            if 4 <= days <= 7 and season:
                yield "trip.season", dict(place=f.place, season=season)
    if place and away and not f.trip and days == 1:
        yield "day.out", dict(place=f.place, period=terms["period"].get(f.period))
    if home:
        for p in people:
            # At least ten earlier home events, in at most one in ten.
            count = p.earlier_home_events
            if (count is not None and 0 <= count * 10 <= f.earlier_home_events
                    and f.earlier_home_events >= 10 and p.confirmed * 2 > f.total):
                yield "home.guest", dict(person=p.name)
        if f.home_week and days <= 7:
            yield "home.season", dict(part=_part(f.start))
    if place:
        yield "plain", dict(place=f.place, part=_part(f.start))
    # Generic alternatives are distinct in both languages even when a very
    # long place or a missing translation rules out every specific option.
    generic = terms["generic"]
    for label in (generic[int(days > 1)], *generic[2:]):
        yield "plain", dict(place=label, part=_part(f.start))


def suggest(facts, previous=None):
    """Previous is the preceding event's actual {title, titleUk} within this year."""
    if facts.end < facts.start:
        raise ValueError("Invalid date range")
    previous = previous or {}
    for pattern, values in _candidates(facts):
        alternatives = templates()[pattern]
        offset = 0
        if pattern != "plain":
            seed = hashlib.sha256((facts.key + "/" + pattern).encode()).digest()
            offset = int.from_bytes(seed[:4], "big") % len(alternatives)
        if (pattern == "day.out" and values.get("period")) or (pattern == "trip.back" and values.get("season")):
            offset = len(alternatives) - 1
        for index in range(len(alternatives)):
            wording = (offset + index) % len(alternatives)
            required = [key for key in values if "{" + key + "}" in alternatives[wording][0]]
            if any(not values[key] for key in required):
                continue
            slots = {key: list(values[key]) for key in required}
            recipe = dict(pattern=pattern, wording=wording, slots=slots)
            en, uk = render(recipe, "en"), render(recipe, "uk")
            if max(len(en), len(uk)) > LIMIT:
                continue
            if en == previous.get("title") or uk == previous.get("titleUk", previous.get("title")):
                continue
            return dict(recipe=recipe, title=en, titleUk=uk)
    raise ValueError("No matching title")
