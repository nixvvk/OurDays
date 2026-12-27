"""The check of the pictures of a video for private things and documents.

A video is held when one of its frames would hold a photo as a document or a screenshot. A frame that only looks like a
page or a screen needs words on it (`readable`). For private things video_private.py counts the frames. The frames come from the copy for watching, because that is
what people see. A frame that cannot be checked is never let through: the video waits, and the check goes on where it
stopped.
"""
from pathlib import Path
import re
import tempfile

from PIL import Image

try:
    from . import document_scores, screening, video_copies, video_private
except ImportError:
    import document_scores
    import screening
    import video_copies
    import video_private

EVERY = 2                                   # seconds between two frames
MOST = 300                                  # frames of one video
CHANGE = .3                                 # how different two pictures are when the scene changes, 0 to 1
SAME = .1                                   # seconds: closer than this is the same picture
WORDS = 8                                   # on a picture that only looks like a page or a screen, before it counts as one


class Unavailable(RuntimeError):
    """A check cannot run now. The video waits."""


# --- which frames ---------------------------------------------------------------------------------------------------

def moments(seconds, changes):
    """The times to look at: one every two seconds and each change of the scene. A video with more than `MOST` of them
    is cut into that many equal parts, and each part gives its first change of scene, or else its beginning."""
    changes = sorted({round(at, 2) for at in changes if 0 < at < seconds})
    regular = [at * EVERY for at in range(max(1, int(-(-seconds // EVERY))))]
    both = []
    for at in sorted({*regular, *changes}):
        if not both or at - both[-1] >= SAME:
            both.append(at)
    if len(both) <= MOST:
        return both
    part, chosen = seconds / MOST, {}
    for at in changes:
        chosen.setdefault(min(MOST - 1, int(at / part)), at)
    return [chosen.get(number, round(number * part, 2)) for number in range(MOST)]


def changes(ffmpeg, path, seconds, stop):
    """The times when the scene changes. Pictures that no other picture needs are left out: that halves the work."""
    few = video_copies.threads()
    said = video_copies.run([ffmpeg, '-v', 'error', '-nostdin', '-filter_threads', few, '-threads', few, '-skip_frame', 'noref',
                             *video_copies.INPUT, '-i', path, '-an', '-sn', '-dn',
                             '-vf', f"scale=320:-2,select='gt(scene,{CHANGE})',metadata=print:file=-", '-f', 'null', '-'],
                            600 + 10 * seconds, stop)
    return [float(at) for at in re.findall(rb'pts_time:(\d+(?:\.\d+)?)', said)]


def picture(ffmpeg, path, at, out, stop):
    """Write the picture that the video shows at `at` seconds as a JPEG."""
    few = video_copies.threads()

    def write(start, *how, more=0):
        out.unlink(missing_ok=True)
        try:
            video_copies.run([ffmpeg, '-v', 'error', '-nostdin', '-y', '-filter_threads', few, '-threads', few, '-ss', f'{start:.3f}',
                              *video_copies.INPUT, '-i', path, '-an', '-sn', '-dn', *how, '-q:v', '2', '-map_metadata', '-1',
                              '-f', 'image2', '-update', '1', out], 300 + 60 * more, stop)
        except video_copies.Failed as error:
            if str(error) != 'exit':        # newer versions fail when there is no picture after `start`, older ones do not
                raise
            return False
        return out.is_file()

    if write(at, '-frames:v', '1'):
        return
    for before in (5, 60, at):              # its last picture stays on the screen until the end: take that one
        if write(max(0, at - before), more=min(at, before)):    # it reads every picture from there on
            return
    raise video_copies.Failed('no picture')


# --- one frame ------------------------------------------------------------------------------------------------------

def reasons(uploads, path):
    """Why a photo that looks like this would be held: a list of `document`, `screenshot` and `private`, or nothing. The
    same readers and learned rules as in `UploadStore._inspect_claim`; test_video_frames.py compares them. `scene` beside
    `private`: no part of the body is the reason (video_private.py)."""
    try:
        from . import uploads as photos
    except ImportError:
        import uploads as photos
    module = uploads.processing_handlers.get('documents')
    private = uploads.processing_handlers.get('nudity')
    features = {'marker': 0, 'ocr': int(uploads.ocr_function is None)}
    if module:
        with Image.open(path) as image:
            width, height = image.size
        ratio = max(width, height) / min(width, height)
        features.update(ratio=ratio, bar=int(height > width and 2.13 <= ratio <= 2.20 and photos.bottom_bar(path)))
    try:
        text = uploads.ocr_function(path) if uploads.ocr_function else photos.ocr(path, uploads.languages, features=features)
    except Exception as error:
        uploads.document_failed = True
        raise Unavailable('documents') from error
    uploads.document_failed = False
    document, private_signs, scores = 'document' if text['suspected'] else '', [], None
    if uploads.screening:
        try:
            verdict = uploads.screening.check(path)
        except Exception as error:
            uploads.privacy_ok = False
            raise Unavailable('private') from error
        seen = 'clear'
        if isinstance(verdict, screening.Admission):
            scores, seen = verdict.scores, verdict[1]
            id_card = getattr(verdict, 'id_card', None)
            private_signs = video_private.signs(scores, private and private.admit)
            verdict = 'unavailable' if private_signs is None else 'hold' if private_signs else 'clear'
            features.update({key: scores[key] for key in ('paper', 'screen')})
            if id_card is not None:
                features['id_card'] = id_card
        if isinstance(verdict, tuple):
            verdict, seen = verdict
        elif verdict in ('document', 'screenshot'):
            seen, verdict = verdict, 'clear'
        uploads.privacy_ok = verdict in ('clear', 'hold')
        if verdict not in ('clear', 'hold'):
            raise Unavailable('private')
        private_signs = private_signs or (['private'] if verdict == 'hold' else [])
        if seen in ('document', 'screenshot'):
            document = document or seen
    if module and (not uploads.screening or scores is not None) and not (uploads.ocr_function and text['suspected']):
        rule, decision = module.admit(features)
        if decision in ('document', 'screenshot'):
            document = decision
        elif decision == 'clear' and rule > 1:
            document = ''
    if document and not (text['suspected'] or readable(features)):
        document = ''
    return [*([document] if document else []), *private_signs]


def readable(features):
    """Whether a picture that looks like a page or a screen can be one, by what is written on it.

    A video has a hundred pictures, and one is enough to hold it. Blurred and small ones without a word look like a screen to
    the reader of the scene, so nearly every video would wait. A document that can be read has words on it. Without the
    number of words the picture counts, as it does for a photo."""
    from_text = ('mrz', 'bank', 'identity', 'marker')
    if any(features.get(name) for name in from_text) or features.get('id_card', 0) >= document_scores.ID_CARD_HOLD:
        return True
    return features.get('words_all', WORDS) >= WORDS


def readers_work(uploads):
    """Whether the checks can judge an empty picture. If so, a frame that fails again and again is itself the trouble."""
    with tempfile.TemporaryDirectory() as folder:
        blank = Path(folder) / 'blank.jpg'
        Image.new('RGB', (640, 360), (255, 255, 255)).save(blank, 'JPEG')
        try:
            reasons(uploads, blank)
        except Unavailable:
            return False
    return True
