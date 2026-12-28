"""Unit tests for hosting/asset_gzip.py: Accept-Encoding parsing, bounded gzip cache, and HTTP response rules."""
import gzip, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

from hosting import asset_gzip
from hosting.shared_edits import etag_matches


class FakeHandler:
    def __init__(self, headers=None, command='GET'):
        self.headers = headers or {}
        self.command = command
        self.status = None
        self.sent_headers = []
        self.body = b''
        self.streamed = None

    def send_response(self, status):
        self.status = status

    def send_header(self, k, v):
        self.sent_headers.append((k, v))

    def end_headers(self):
        pass

    def _write_body(self, data):
        self.body += data

    def stream_file(self, path, content_type, cache, *, use_etag=False, headers=()):
        self.streamed = (path, content_type, cache, use_etag, list(headers))

    def header(self, name):
        for k, v in self.sent_headers:
            if k.lower() == name.lower():
                return v
        return None


class AssetGzipTests(unittest.TestCase):
    def test_accepts_gzip_parsing(self):
        self.assertTrue(asset_gzip.accepts_gzip('gzip'))
        self.assertTrue(asset_gzip.accepts_gzip('br, gzip, deflate'))
        self.assertTrue(asset_gzip.accepts_gzip('deflate, GZIP;q=0.5'))
        self.assertTrue(asset_gzip.accepts_gzip('x-gzip'))
        self.assertFalse(asset_gzip.accepts_gzip(''))
        self.assertFalse(asset_gzip.accepts_gzip(None))
        self.assertFalse(asset_gzip.accepts_gzip('br, deflate'))
        self.assertFalse(asset_gzip.accepts_gzip('gzip;q=0'))
        self.assertFalse(asset_gzip.accepts_gzip('gzip;q=0.000'))
        self.assertFalse(asset_gzip.accepts_gzip('x-notgzip'))
        self.assertFalse(asset_gzip.accepts_gzip('gzip;q=invalid'))

    def test_cache_compresses_once_evicts_lru_and_caps_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / 'a.js'; b = root / 'b.js'; big = root / 'big.js'; empty = root / 'empty.js'
            a.write_bytes(os.urandom(110))
            b.write_bytes(os.urandom(110))
            big.write_bytes(os.urandom(300))
            empty.write_bytes(b'')

            cache = asset_gzip.GzipAssetCache(max_bytes=200)
            with patch('hosting.asset_gzip.gzip.compress', wraps=gzip.compress) as spy:
                g1 = cache.get(a, a.stat())
                g1_again = cache.get(a, a.stat())
                self.assertEqual(g1, g1_again)
                self.assertEqual(spy.call_count, 1)
                self.assertEqual(len(cache._entries), 1)
                self.assertLessEqual(cache._bytes, 200)

                # Second entry evicts the first to stay within max_bytes.
                g2 = cache.get(b, b.stat())
                self.assertIsNotNone(g2)
                self.assertEqual(spy.call_count, 2)
                self.assertEqual(len(cache._entries), 1)
                self.assertLessEqual(cache._bytes, 200)

                # Entry larger than max_bytes returns None without evicting or caching.
                self.assertIsNone(cache.get(big, big.stat()))
                self.assertEqual(len(cache._entries), 1)
                self.assertLessEqual(cache._bytes, 200)

                # Empty file is skipped without calling gzip.compress.
                calls_before = spy.call_count
                self.assertIsNone(cache.get(empty, empty.stat()))
                self.assertEqual(spy.call_count, calls_before)

    def test_serve_rules_suffix_range_etag_vary_and_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            js = root / 'abc12345.js'; js_raw = b'console.log("hello world");\n' * 40
            js.write_bytes(js_raw)
            png = root / 'abc12345.png'; png.write_bytes(b'\x89PNG' + b'\x00' * 32)
            jsn = root / 'manifest.json'; jsn.write_bytes(b'{"years":[]}')
            cache = asset_gzip.GzipAssetCache()
            cc = 'public, max-age=31536000, immutable'

            # Non-text / non-eligible suffixes return False untouched.
            for other in (png, jsn):
                h = FakeHandler({'Accept-Encoding': 'gzip'})
                self.assertFalse(asset_gzip.serve(h, cache, other, 'application/octet-stream', cc, etag_matches))
                self.assertIsNone(h.status)
                self.assertIsNone(h.streamed)

            # Compressed GET sets Content-Encoding, Vary, own -gzip ETag, and valid gzip bytes.
            h = FakeHandler({'Accept-Encoding': 'br, gzip'})
            self.assertTrue(asset_gzip.serve(h, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertEqual(h.status, 200)
            self.assertEqual(h.header('Content-Encoding'), 'gzip')
            self.assertEqual(h.header('Vary'), 'Accept-Encoding')
            gz_tag = h.header('ETag')
            self.assertTrue(gz_tag and gz_tag.endswith('-gzip"'))
            self.assertEqual(gzip.decompress(h.body), js_raw)

            # Matching If-None-Match returns 304 with Vary and same gzip ETag.
            h304 = FakeHandler({'Accept-Encoding': 'gzip', 'If-None-Match': gz_tag})
            self.assertTrue(asset_gzip.serve(h304, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertEqual((h304.status, h304.body, h304.header('ETag'), h304.header('Vary')),
                             (304, b'', gz_tag, 'Accept-Encoding'))

            # Uncompressed ETag does not falsely match gzip representation.
            plain_tag = gz_tag.replace('-gzip"', '"')
            h200 = FakeHandler({'Accept-Encoding': 'gzip', 'If-None-Match': plain_tag})
            self.assertTrue(asset_gzip.serve(h200, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertEqual((h200.status, h200.header('Content-Encoding'), h200.header('ETag')),
                             (200, 'gzip', gz_tag))

            # HEAD returns headers and no body.
            hhead = FakeHandler({'Accept-Encoding': 'gzip'}, command='HEAD')
            self.assertTrue(asset_gzip.serve(hhead, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertEqual((hhead.status, hhead.body, hhead.header('Content-Encoding')), (200, b'', 'gzip'))

            # Range request falls back to uncompressed stream_file with Vary.
            hrange = FakeHandler({'Accept-Encoding': 'gzip', 'Range': 'bytes=0-10'})
            self.assertTrue(asset_gzip.serve(hrange, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertIsNone(hrange.status)
            self.assertEqual(hrange.streamed, (js, 'text/javascript; charset=utf-8', cc, True, [('Vary', 'Accept-Encoding')]))

            # gzip;q=0 falls back to uncompressed stream_file with Vary.
            hq0 = FakeHandler({'Accept-Encoding': 'gzip;q=0'})
            self.assertTrue(asset_gzip.serve(hq0, cache, js, 'text/javascript; charset=utf-8', cc, etag_matches))
            self.assertEqual(hq0.streamed, (js, 'text/javascript; charset=utf-8', cc, True, [('Vary', 'Accept-Encoding')]))


if __name__ == '__main__':
    unittest.main()
