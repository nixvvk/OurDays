"""Send a file in parts, as players ask for it. Safari and TVs play sound and video only from a server that does."""
import re


def parse(value, size):
    """(first, last) of one `Range` header, or None when it cannot be satisfied."""
    match = re.fullmatch(r'bytes=([0-9]{0,18})-([0-9]{0,18})', value.strip())
    if not match or not any(match.groups()):
        return None
    start, end = match.groups()
    if not start:
        return (max(0, size - int(end)), size - 1) if int(end) else None
    first = int(start)
    last = min(size - 1, int(end)) if end else size - 1
    return (first, last) if first <= last else None


def send(handler, source, size, mime):
    """Answer with an open file, whole or the part that was asked for. Never more than a small piece in memory."""
    asked = handler.headers.get_all('Range', [])
    section = parse(asked[0], size) if len(asked) == 1 else None
    status = 200 if not asked else 206 if section else 416
    first, last = section or (0, size - 1)
    remaining = last - first + 1 if status != 416 else 0
    handler.send_response(status)
    handler.send_header('Accept-Ranges', 'bytes')
    handler.send_header('Content-Type', mime)
    handler.send_header('Content-Length', str(remaining))
    if asked:
        handler.send_header('Content-Range', f'bytes {first}-{last}/{size}' if section else f'bytes */{size}')
    handler.send_header('Cache-Control', 'private, no-store')
    handler.send_header('X-Robots-Tag', 'noindex, nofollow')
    handler.end_headers()
    if handler.command == 'HEAD':
        return
    try:
        source.seek(first)
        while remaining:
            chunk = source.read(min(65536, remaining))
            if not chunk:
                handler.close_connection = True
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)
    except OSError:                         # the person stopped watching
        handler.close_connection = True
