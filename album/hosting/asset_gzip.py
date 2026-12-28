"""Bounded in-memory gzip cache and response helper for public static text files under /assets/.

Only public immutable text assets (.js, .css, .svg) are eligible; API responses, HTML pages,
private /assets/*.json catalogs, /media/, and binary files are never passed here.
"""
import collections, gzip, threading

COMPRESSIBLE_SUFFIXES = frozenset({'.js', '.css', '.svg'})
CACHE_MAX_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 2 * 1024 * 1024


def accepts_gzip(header):
    """Return True when an HTTP Accept-Encoding header accepts gzip (or x-gzip) with q > 0."""
    if not header:
        return False
    best = None
    for part in header.split(','):
        pieces = [p.strip() for p in part.split(';') if p.strip()]
        if not pieces or pieces[0].lower() not in ('gzip', 'x-gzip'):
            continue
        q = 1.0
        for param in pieces[1:]:
            k, sep, v = param.partition('=')
            if sep and k.strip().lower() == 'q':
                try:
                    q = float(v.strip())
                except ValueError:
                    q = 0.0
        best = q if best is None else max(best, q)
    return bool(best and best > 0)


class GzipAssetCache:
    """Bounded LRU cache of gzip-compressed public text assets, keyed by (path, mtime_ns, size)."""

    def __init__(self, max_bytes=CACHE_MAX_BYTES):
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._entries = collections.OrderedDict()
        self._bytes = 0

    def get(self, path, st):
        if st.st_size <= 0 or st.st_size > MAX_FILE_BYTES or self.max_bytes <= 0:
            return None
        key = (str(path), st.st_mtime_ns, st.st_size)
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None:
                self._entries.move_to_end(key)
                return hit
        raw = path.read_bytes()
        if len(raw) != st.st_size:
            return None
        compressed = gzip.compress(raw, compresslevel=6, mtime=0)
        size = len(compressed)
        if size > self.max_bytes:
            return None
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None:
                self._entries.move_to_end(key)
                return hit
            while self._entries and self._bytes + size > self.max_bytes:
                _, old = self._entries.popitem(last=False)
                self._bytes -= len(old)
            self._entries[key] = compressed
            self._bytes += size
        return compressed


def serve(handler, cache_store, path, content_type, cache_control, etag_matches):
    """Serve a public text asset under /assets/, using cached gzip when allowed.

    Returns True when this helper handled the response (compressed or plain fallback with Vary),
    or False when `path` is not a compressible text asset so the caller should serve it normally.
    """
    if path.suffix.lower() not in COMPRESSIBLE_SUFFIXES:
        return False
    vary = [('Vary', 'Accept-Encoding')]
    if handler.headers.get('Range') or not accepts_gzip(handler.headers.get('Accept-Encoding', '')):
        handler.stream_file(path, content_type, cache_control, use_etag=True, headers=vary)
        return True
    try:
        st = path.stat()
    except OSError:
        handler.stream_file(path, content_type, cache_control, use_etag=True, headers=vary)
        return True
    if st.st_size <= 0 or st.st_size > MAX_FILE_BYTES:
        handler.stream_file(path, content_type, cache_control, use_etag=True, headers=vary)
        return True
    tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}-gzip"'
    if etag_matches(handler.headers.get('If-None-Match'), tag):
        handler.send_response(304)
        handler.send_header('Cache-Control', cache_control)
        handler.send_header('ETag', tag)
        handler.send_header('Vary', 'Accept-Encoding')
        handler.end_headers()
        return True
    try:
        gz = cache_store.get(path, st)
    except OSError:
        gz = None
    if gz is None:
        handler.stream_file(path, content_type, cache_control, use_etag=True, headers=vary)
        return True
    handler.send_response(200)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Content-Encoding', 'gzip')
    handler.send_header('Content-Length', str(len(gz)))
    handler.send_header('Cache-Control', cache_control)
    handler.send_header('ETag', tag)
    handler.send_header('Vary', 'Accept-Encoding')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.end_headers()
    if handler.command != 'HEAD':
        handler._write_body(gz)
    return True
