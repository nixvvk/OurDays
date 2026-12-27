"""When the pictures of a video hold it as private. video_again.py looks again at videos that an older rule held.

A photo is held by one sign. A video has up to 300 pictures, and a beach or a pool looks private in one of them now and
then. So a video is held when a part of the body shows in two of its pictures, or when at least half of its pictures would
hold a photo. The price: a private moment of a second or two can pass. See docs/parts/privacy-check.md.
"""
try:
    from . import screening
except ImportError:
    import screening

RULE = 2                                    # in the details of a video: the rule that decided. A higher number looks again
BODIES = 2                                  # pictures that show a part of the body
SHARE = .5                                  # of all pictures, when only the scene looks private
SMALL = 240                                 # points of the shorter side; the checks see too little in a smaller picture


def signs(scores, admit=None):
    """What one picture says: `private`, and `scene` with it when no part of the body is the reason. The scores that only
    photos use (`bare`) are left out, because the rule for videos was measured without them."""
    admit = admit or screening.admission
    scores = {key: value for key, value in scores.items() if key not in ('bare', 'bare_small')}

    def held(values):
        said = admit(values)
        return said[0] if isinstance(said, tuple) else said

    said = held(scores)
    if said not in ('clear', 'hold'):
        return None                         # the check cannot run now
    if said == 'clear':
        return []
    return ['private'] if held({**scores, 'context': 0}) != 'clear' else ['private', 'scene']


def settle(found, frames):
    """The findings that count, as the page shows them. Without enough private pictures none of them is private."""
    private = [item for item in found if 'private' in item['why']]
    bodies = sum('scene' not in item['why'] for item in private)
    least = min(BODIES, frames)             # a video of a second has one picture
    held = bodies >= least or len(private) >= max(least, SHARE * frames)
    drop = {'scene'} if held else {'scene', 'private'}
    kept = [{**item, 'why': [why for why in item['why'] if why not in drop]} for item in found]
    return [item for item in kept if item['why']]


def verdict(details, found):
    """Apply the rule to the findings of all pictures: (findings that count, their reasons)."""
    found = settle(found, details['frames'])
    why = {reason for item in found for reason in item['why']}
    if min(details.get('width', SMALL), details.get('height', SMALL)) < SMALL:
        found, why = [*found, {'at': 0, 'why': ['small']}], why | {'small'}
    return found, why


def outcome(details, found, why):
    """(status, what else to write) of a video whose pictures are all checked."""
    privacy = 'hold' if 'private' in why else 'unavailable' if why & {'unavailable', 'small'} else 'clear'
    status = 'document' if why & {'document', 'screenshot'} else 'similar' if why or not details.get('date') else 'ready'
    return status, {'privacy': privacy, **({'found': found} if found else {})}
