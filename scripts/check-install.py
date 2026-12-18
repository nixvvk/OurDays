#!/usr/bin/env python3
"""Read-only setup check. Never print the origin, response content or exception details."""
import argparse
import ipaddress
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def origin(value):
    try:
        url = urllib.parse.urlsplit(value)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                or url.path not in ("", "/") or url.query or url.fragment or url.port == 0
                or any(c.isspace() or c in "\\?#" for c in value)):
            raise ValueError
        if url.scheme == "http" and url.hostname != "localhost":
            address = ipaddress.IPv4Address(url.hostname)
            if not (address.is_loopback or any(address in ipaddress.ip_network(net) for net in
                    ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12"))):
                raise ValueError
        return value.rstrip("/")
    except ValueError:
        raise argparse.ArgumentTypeError(
            "Use the album HTTPS origin or an HTTP loopback/private IPv4 address without a path.") from None


def check(base, ca_file=None):
    handlers = [urllib.request.ProxyHandler({}), NoRedirect()]
    if ca_file:
        if not base.startswith('https://'):
            print('A certificate requires an HTTPS address.')
            return 1
        try:
            handlers.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca_file)))
        except (ValueError, OSError):
            print('Cannot load the public certificate.')
            return 1
    client = urllib.request.build_opener(*handlers)
    checks = [
        ("/api/health", lambda d: d.get("ok") is True and d.get("service") == "family-album-edits"),
        ("/api/import/info", lambda d: d.get("contract") == 2 and bool(d.get("members"))),
        ("/api/uploads/status", lambda d: all(d.get(k) is True for k in
                                              ("enabled", "indexReady", "keepsOriginals"))),
        ("/api/admin/session", lambda d: d.get("configured") is True and d.get("authenticated") is False),
        ("/", "data-album-url="),
        ("/uk.html", 'lang="uk"'),
        ("/admin.html", 'id="admin-login"'),
        ("/upload.html", 'id="upload-'),
        ("/tv.html", 'id="browse"'),
    ]
    failed = 0
    processing_failed = False
    for route, test in checks:
        try:
            with client.open(base + route, timeout=12) as response:
                body = response.read(1024 * 1024).decode("utf-8")
                ok = response.status == 200 and (
                    test in body if isinstance(test, str) else test(json.loads(body)))
            if route == "/api/health" and ok:
                processing_failed = json.loads(body).get("processingFailed") is True
            detail = "ok" if ok else "unexpected response or not ready"
        except urllib.error.HTTPError as error:
            error.close()
            detail = f"HTTP {error.code}"
        except urllib.error.URLError as error:
            detail = "certificate or TLS issue" if isinstance(error.reason, ssl.SSLError) else "unreachable"
        except (ValueError, AttributeError, OSError):
            detail = "unreadable response"
        print(route, detail)
        failed += int(detail != "ok")
    if processing_failed:
        print("Warning: Background processing failed. Admin > Training > Retry failed jobs. "
              "/ Помилка фонової обробки. Відкрийте навчання в адмінці та повторіть невдалі завдання.")
    return 1 if failed else 2 if processing_failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", type=origin, help="Family-approved album origin without path")
    parser.add_argument('--ca-file', help='Verified public home CA for this check only')
    args = parser.parse_args()
    sys.exit(check(args.origin, args.ca_file))
