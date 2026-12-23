"""Per-album administrator session cookies, keeping two albums on one host separate.

Each album sets its own cookie name (`album_admin_<port>` or `album_admin_<port>_<id>`)
and reads that name first so two albums on the same host never sign each other out.
Keep the legacy `album_admin` cookie alongside the per-album name as long as import apps up to Preview 4.4 are supported.
"""
import hmac
import re
from http.cookies import SimpleCookie

LEGACY = 'album_admin'


def cookie_name(port, album_id=''):
    tag = f'_{album_id[:8]}' if re.fullmatch('[0-9a-f]{8,}', album_id or '') else ''
    return f'{LEGACY}_{port}{tag}'


def _parse(header):
    jar = SimpleCookie()
    try:
        jar.load(header or '')
    except Exception:
        return SimpleCookie()
    return jar


def read_token(header, name):
    """Return the token from this album's cookie first, falling back to the legacy cookie for older apps."""
    jar = _parse(header)
    if name in jar:
        return jar[name].value
    if LEGACY in jar:
        return jar[LEGACY].value
    return ''


def login_headers(name, token, max_age, secure):
    attrs = f'Path=/api/admin/; HttpOnly; SameSite=Strict; Max-Age={max_age}' + ('; Secure' if secure else '')
    headers = [('Set-Cookie', f'{name}={token}; {attrs}')]
    if name != LEGACY:
        headers.append(('Set-Cookie', f'{LEGACY}={token}; {attrs}'))
    return headers


def logout_headers(name, header, session_token):
    attrs = 'Path=/api/admin/; HttpOnly; SameSite=Strict; Max-Age=0'
    headers = [('Set-Cookie', f'{name}=; {attrs}')]
    if name != LEGACY and session_token:
        jar = _parse(header)
        if LEGACY in jar and hmac.compare_digest(jar[LEGACY].value, session_token):
            headers.append(('Set-Cookie', f'{LEGACY}=; {attrs}'))
    return headers
