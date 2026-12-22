"""Videos in highlights. A video is one item of a show, like a photo, and plays for at most `MOST` seconds.

`highlights.py` chooses the photos as it always did. Then `mix` lets videos in: they take the time of photos, never a day.
How long an item is on the screen is decided here once. The pages and the MP4 get it with the item.
"""
import math

MOST = 10       # seconds of one video
LEAST = 2       # a shorter video keeps its last picture for the rest
SHARE = 4       # at most one item in so many is a video


def is_film(photo):
    return photo.get('media') == 'video'


def part(photo):
    """{'from', 'seconds'}: the part of a video that is shown. A long one starts after its first second and stops before
    its last; a short one plays whole."""
    whole = photo.get('seconds')
    if type(whole) not in (int, float) or not math.isfinite(whole) or whole <= 0:
        return {'from': 0, 'seconds': MOST}
    # Rounded down: the picture must not run out before the clock does.
    return {'from': round(max(0, min(1, (whole - MOST) / 2)), 2), 'seconds': max(LEAST, min(MOST, math.floor(whole * 10) / 10))}


def fields(photo, play):
    """What an item of a show says when it is a video."""
    return {'media': 'video', 'play': play, **part(photo)} if is_film(photo) else {}


def admin_play(photo):
    """The address of the copy for watching that the signed-in administrator uses."""
    return str(photo.get('play') or '').replace('/api/upload-media/', '/api/admin/upload-media/', 1)


def export(admin, ident, photo):
    """The part of a video for the MP4: {'from', 'seconds', 'play'}, without `play` when the copy is gone. {} for a photo."""
    if not is_film(photo):
        return {}
    path = admin.store.uploads.videos.target(ident.removeprefix('upload-'), 'play')
    return {**part(photo), **({'play': str(path)} if path.is_file() else {})}


def count(ctx, items):
    """{'videos': n} for a show that has any."""
    films = sum(is_film(ctx['index'][i['photo']][1]) for i in items)
    return {'videos': films} if films else {}


def _day(c):
    return c['date'][:10] or c['event']


def _turns(films):
    """Best first, but every day has its turn before a day gets a second video."""
    seen, turn = {}, []
    for c in films:
        turn.append((seen.get(_day(c), 0), c))
        seen[_day(c)] = seen.get(_day(c), 0) + 1
    return [c for _, c in sorted(turn, key=lambda row: row[0])]


def _room(chosen, film, pinned, fits):
    """The photos that leave so that `film` fits, or None. First those of its own day, the weakest first. A photo of
    another day leaves only while that day keeps something else in the show."""
    gone, left = set(), {}
    for c in chosen:
        left[_day(c)] = left.get(_day(c), 0) + 1
    photos = sorted((c for c in chosen if not c['seconds'] and c['photo'] not in pinned),
                    key=lambda c: (_day(c) != _day(film), c['score'], c['photo']))
    for c in [None, *photos]:
        if c:
            if _day(c) != _day(film) and left[_day(c)] < 2:
                continue
            gone.add(c['photo'])
            left[_day(c)] -= 1
        if fits([x for x in chosen if x['photo'] not in gone] + [film]):
            return gone
    return None


def mix(chosen, films, pinned, fits, cap=None):
    """`chosen` photos and pinned videos, with more of `films` (best first) in place of some photos. `fits` says whether a
    list keeps to the length, `cap` is the most items of one event."""
    for film in _turns([c for c in films if c['photo'] not in pinned]):
        moving = sum(bool(c['seconds']) for c in chosen) + 1
        if moving * SHARE > len(chosen) + 1:
            break                                       # photos only become fewer from here
        gone = _room(chosen, film, pinned, fits)
        if gone is None:
            continue
        after = [c for c in chosen if c['photo'] not in gone] + [film]
        same = sum(c['event'] == film['event'] for c in after)
        # The cap spreads a show. It keeps no video out of a show that has room for it.
        crowded = cap and gone and same > max(cap, sum(c['event'] == film['event'] for c in chosen))
        if moving * SHARE <= len(after) and not crowded:
            chosen = after
    return chosen
