"""Photos with a guessed date (saved/file time) wait in Sort imports for a person.

No database schema change:
- `GET /api/import/info` advertises `"fileTime": true`.
- `POST /api/uploads/batches/<id>/files` accepts optional `X-File-Time`.
- `receive()` stores `fileTime` in `upload_files.payload` until `process_one()`.
- `process_one()` keeps a real EXIF or `X-Taken-At` date first; only when neither
  exists does it validate `fileTime` and store `"guess": "YYYY-MM-DDTHH:MM:SS"`
  with `"date": ""`.
"""
import datetime as dt
import json

BAD_CLOCK_DAYS = frozenset({'1970-01-01', '1980-01-01', '2000-01-01'})


def _uploads():
    if __package__:
        from . import upload_hints
    else:
        import upload_hints
    return upload_hints


def clean_file_time(raw):
    """Validate optional `X-File-Time` header and keep local clock time (seconds)."""
    if not raw:
        return ''
    try:
        return _uploads().instant(raw).replace(tzinfo=None).isoformat(timespec='seconds')
    except (ValueError, TypeError, OverflowError):
        raise ValueError('Check the details sent with the file: its source id, edit time, capture time or location') from None


def usable_guess(stamp, *, today=None):
    """Return `stamp` when it looks like a real saved date, or '' for a broken clock."""
    if not isinstance(stamp, str) or len(stamp) < 10:
        return ''
    norm = _uploads().capture_date(stamp)
    if not norm:
        return ''
    day = norm[:10]
    if day in BAD_CLOCK_DAYS:
        return ''
    try:
        parsed = dt.date.fromisoformat(day)
    except ValueError:
        return ''
    limit = (today or dt.date.today()) + dt.timedelta(days=1)
    if parsed.year < 1990 or parsed > limit:
        return ''
    return norm


def initial_payload(hints, prior_payload=None):
    """Initial `upload_files.payload` written at `receive()` time before `process_one()`."""
    prior = prior_payload if isinstance(prior_payload, dict) else {}
    hints = hints if isinstance(hints, dict) else {}
    out = {}
    if hints.get('petFound') or prior.get('petFound'):
        out['petFound'] = True
    ft = hints.get('fileTime') or prior.get('fileTime') or ''
    if ft:
        out['fileTime'] = ft
    return out


def apply_file_time(data, prior_raw):
    """Attach a validated `guess` when the file and `X-Taken-At` gave no capture date."""
    if data.get('date'):
        return
    try:
        prior = json.loads(prior_raw) if isinstance(prior_raw, str) else (prior_raw or {})
    except (TypeError, ValueError):
        prior = {}
    guess = usable_guess(prior.get('fileTime', ''))
    if guess:
        data['guess'] = guess


def confirm_date(d, entered):
    """Turn an administrator's confirmed day into a timestamp, keeping `guess`'s time if the day matches."""
    if not entered:
        return ''
    entered_str = str(entered).strip()
    guess = d.get('guess', '') if isinstance(d, dict) else ''
    if isinstance(guess, str) and len(guess) >= 19 and guess[:10] == entered_str[:10]:
        return guess
    return _uploads().capture_date(entered_str)
