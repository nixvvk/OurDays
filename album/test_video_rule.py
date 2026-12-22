"""The rule for the candidates of a video check in plain Python, and a matching without the recognition worker."""
from math import sumprod

from hosting import video_matching
from hosting.video_checks import MARGIN, unit

SCORE = .6


def candidates(db, member, examples=None):
    """{video: (score, face)}. `examples`: the faces that a round learned from, or None for all."""
    refs = [(video, name, unit(raw)) for key, video, name, raw in db.execute(
        'SELECT id,video,member,vector FROM video_face WHERE member IS NOT NULL') if examples is None or name != member or key in examples]
    if len({video for video, name, _ in refs if name == member}) < 2:
        return {}
    best = {}
    for key, video, raw in db.execute("""SELECT id,video,vector FROM video_face WHERE member IS NULL AND NOT aside
            AND video NOT IN (SELECT video FROM video_face WHERE member IS NOT NULL) ORDER BY id"""):
        vector = unit(raw)
        scores, rival = {}, 0
        for source, name, reference in refs:
            score = sumprod(vector, reference)
            if name == member:
                scores[source] = max(score, scores.get(source, 0))
            else:
                rival = max(score, rival)
        score = sorted(scores.values())[-2]
        if score >= SCORE and score >= rival + MARGIN and score > best.get(video, (0,))[0]:
            best[video] = score, key
    return best


def look(db, members=('a', 'b')):
    """What the worker would find now."""
    named, asks = video_matching.questions(db, members)
    return named, asks, {key: candidates(db, member, faces) for key, (member, _, faces) in asks.items()}


def match(db, members=('a', 'b'), found=None, suggestions=()):
    named, asks, rows = found or look(db, members)
    video_matching.save(db, named, asks, suggestions, rows, 'done')
