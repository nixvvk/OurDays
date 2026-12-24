"""The certificate of the encrypted port for the import apps (apps_port.py).

The album makes it by itself: Python alone cannot make one, and a home computer may have no `openssl` command. This file
does the one thing that is missing, a P-256 key with one signature, and OpenSSL checks the result through `ssl` before
the album uses it. Everything after that, each connection of an app, is the work of `ssl`.

The apps compare the fingerprint and nothing else. So the certificate names no address, and its dates do not matter.
"""
import base64
import contextlib
import datetime
import hashlib
import os
import secrets
import ssl
import stat

NAME = 'album.invalid'      # a name that can never exist
YEARS = 20
P = 2**256 - 2**224 + 2**192 + 2**96 - 1
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
CHECK_OWN_SIGNATURE = 0x4000        # X509_V_FLAG_CHECK_SS_SIGNATURE. Without it OpenSSL trusts the signature unread.


def _add(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0] and (a[1] + b[1]) % P == 0:
        return None
    slope = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
    x = (slope * slope - a[0] - b[0]) % P
    return x, (slope * (a[0] - x) - a[1]) % P


def _times(factor, point=G):
    found = None
    while factor:
        if factor & 1:
            found = _add(found, point)
        point = _add(point, point)
        factor >>= 1
    return found


def _tlv(tag, body):
    size = len(body)
    if size < 128:
        return bytes([tag, size]) + body
    length = size.to_bytes((size.bit_length() + 7) // 8, 'big')
    return bytes([tag, 128 + len(length)]) + length + body


def _seq(*parts):
    return _tlv(0x30, b''.join(parts))


def _number(value):
    return _tlv(0x02, value.to_bytes(value.bit_length() // 8 + 1, 'big'))


def _bits(body, unused=0):
    return _tlv(0x03, bytes([unused]) + body)


def _oid(text):
    first, second, *rest = map(int, text.split('.'))
    body = bytes([first * 40 + second])
    for value in rest:
        part = [value & 127]
        while value > 127:
            value >>= 7
            part.append(value & 127 | 128)
        body += bytes(reversed(part))
    return _tlv(0x06, body)


def _time(moment):
    """Two digits for the year up to 2049, four after it (RFC 5280)."""
    long = not 1950 <= moment.year < 2050
    return _tlv(0x18 if long else 0x17, (f'{moment.year:04}'[0 if long else 2:] + moment.strftime('%m%d%H%M%SZ')).encode())


def _extension(name, body, critical=False):
    return _seq(_oid(name), _tlv(0x01, b'\xff') if critical else b'', _tlv(0x04, body))


def _sign(key, body):
    digest = int.from_bytes(hashlib.sha256(body).digest(), 'big')
    while True:
        once = 1 + secrets.randbelow(N - 1)
        r = _times(once)[0] % N
        s = pow(once, -1, N) * (digest + r * key) % N
        if r and s:
            return _seq(_number(r), _number(s))


def _pem(name, body):
    return f'-----BEGIN {name}-----\n{base64.encodebytes(body).decode()}-----END {name}-----\n'


def make(now=None):
    """(private key, certificate), both as PEM text."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    key = 1 + secrets.randbelow(N - 1)
    point = b'\4' + b''.join(part.to_bytes(32, 'big') for part in _times(key))
    curve, signature = _oid('1.2.840.10045.3.1.7'), _seq(_oid('1.2.840.10045.4.3.2'))
    name = _seq(_tlv(0x31, _seq(_oid('2.5.4.3'), _tlv(0x0c, b'Our Days album'))))
    extensions = _seq(
        _extension('2.5.29.19', _seq(), critical=True),                             # not an authority
        _extension('2.5.29.15', _bits(b'\x80', 7), critical=True),                  # signs its own handshakes
        _extension('2.5.29.37', _seq(_oid('1.3.6.1.5.5.7.3.1'))),                   # a server
        _extension('2.5.29.17', _seq(_tlv(0x82, NAME.encode()))))
    body = _seq(
        _tlv(0xa0, _number(2)), _number(1 + secrets.randbits(120)), signature, name,
        _seq(_time(now - datetime.timedelta(days=1)), _time(now + datetime.timedelta(days=365 * YEARS))),
        name, _seq(_seq(_oid('1.2.840.10045.2.1'), curve), _bits(point)), _tlv(0xa3, extensions))
    private = _seq(_number(1), _tlv(0x04, key.to_bytes(32, 'big')), _tlv(0xa0, curve), _tlv(0xa1, _bits(point)))
    return _pem('EC PRIVATE KEY', private), _pem('CERTIFICATE', _seq(body, signature, _bits(_sign(key, body))))


def _context(path):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(path, password=b'')         # also checks that the key belongs to the certificate
    return context


def check(path, certificate):
    """A strict client connects in memory. Raises ssl.SSLError or ValueError when anything about the certificate is wrong."""
    client = ssl.create_default_context(cadata=certificate)
    client.verify_flags |= ssl.VERIFY_X509_STRICT | CHECK_OWN_SIGNATURE
    left, right = ssl.MemoryBIO(), ssl.MemoryBIO()
    peers = [client.wrap_bio(left, right, server_hostname=NAME), _context(path).wrap_bio(right, left, server_side=True)]
    for _ in range(10):
        for peer in list(peers):
            with contextlib.suppress(ssl.SSLWantReadError):
                peer.do_handshake()
                peers.remove(peer)
        if not peers:
            return
    raise ValueError('The check of the certificate did not finish')


def load(path):
    """(context, fingerprint), or None when there is no usable certificate. OSError: it is there and cannot be read now."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    except FileNotFoundError:
        return None
    with open(handle, 'rb') as file:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise OSError('The certificate of the apps is not a file')
        if os.name == 'posix':
            os.fchmod(handle, 0o600)
        text = file.read(65536)
    try:
        start = text.index(b'-----BEGIN CERTIFICATE-----')
        body = ssl.PEM_cert_to_DER_cert(text[start:].decode('ascii'))
        return _context(path), hashlib.sha256(body).hexdigest()
    except (ssl.SSLError, ValueError):
        return None


def prepare(path):
    """(context, fingerprint, made). A certificate that is there stays, whatever its dates say. A damaged one is replaced:
    without its key no app could connect to it any more."""
    found = load(path)
    if found:
        return *found, False
    draft = f'{path}.new'
    with contextlib.suppress(FileNotFoundError):
        os.unlink(draft)
    try:
        key, certificate = make()
        with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='ascii', newline='\n') as file:
            file.write(key + certificate)
            file.flush()
            os.fsync(file.fileno())
        check(draft, certificate)
        os.replace(draft, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(draft)
    found = load(path)
    if not found:
        raise ValueError('The new certificate of the apps cannot be used')
    return *found, True
