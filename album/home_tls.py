"""Private HTTPS for the standalone album. No trust store edits or automatic downloads."""
import hashlib
import ipaddress
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import tempfile
from urllib.parse import urlsplit


def origin(address, local, *, public_name=False):
    """Parse an HTTPS origin without resolving its name or contacting a network."""
    if not isinstance(address, str) or not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?', address):
        raise ValueError('Use an HTTPS address without a path, user name, query or fragment')
    url = urlsplit(address)
    if url.port == 0:
        raise ValueError('Choose a non-zero HTTPS port')
    host = url.hostname
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        if (len(host) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                                      for label in host.split('.')) or host.split('.')[-1].isdigit()
                or (host != 'localhost' and ('.' not in host or
                    not (public_name or host.endswith(('.local', '.home.arpa')))))):
            raise ValueError('Use a valid local name, or a DNS name with a proxy or your own certificate')
    else:
        if not local(str(ip)):
            raise ValueError('Choose a home-network address')
    return host, url.port or 443


def host_for(address, port, local, *, public_name=False):
    host, expected = origin(address, local, public_name=public_name)
    if port != expected:
        raise ValueError('Use the listening port in the HTTPS address (default 443)')
    return host


def own_context(cert_file, key_file, host, folder):
    """Use the supplied leaf as the local probe anchor. Devices still verify the chain themselves."""
    cert, key = Path(cert_file), Path(key_file)
    for path in (cert, key):
        if not path.is_file() or path.resolve().is_relative_to(Path(folder).resolve()):
            raise ValueError('Keep both PEM files outside the album in a readable private location')
    if os.name == 'posix' and key.stat().st_mode & 0o077:
        raise ValueError('The private key must be accessible only to its owner')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        pem = cert.read_text(encoding='ascii')
        if 'PRIVATE KEY' in pem:
            raise ValueError('Keep the private key in a separate file')
        context.load_cert_chain(cert, key, password=b'')
        expires = verify(context, pem, host, own=True)
    except ssl.SSLError as exc:
        raise ValueError('Check the certificate date, hostname, full chain and matching unencrypted key') from exc
    return context, None, {'expires': expires}


def generate(directory, host):
    """Issue one server certificate. The signing key is never needed again."""
    binary = shutil.which('openssl')
    if not binary:
        raise ValueError('HTTPS setup needs the OpenSSL command line tool. See SETUP.md')
    names = ['DNS:localhost', 'IP:127.0.0.1']
    if host not in ('localhost', '127.0.0.1'):
        names.append(('IP:' if host[0].isdigit() and host[-1].isdigit() else 'DNS:') + host)
    config = """[req]
distinguished_name=subject
prompt=no
[subject]
CN=Our Days Home CA
[ca]
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
[server]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
authorityKeyIdentifier=keyid,issuer
subjectKeyIdentifier=hash
subjectAltName=""" + ','.join(names) + '\n'
    def run(*args):
        try:
            subprocess.run([binary, *args], cwd=directory, stdin=subprocess.DEVNULL,
                           capture_output=True, check=True, timeout=90)
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError('OpenSSL could not create the local HTTPS certificate') from error

    (directory / 'cert.cnf').write_text(config, encoding='ascii')
    try:
        run('req', '-new', '-x509', '-nodes', '-sha256', '-days', '366', '-newkey', 'rsa:3072',
            '-config', 'cert.cnf', '-extensions', 'ca', '-keyout', 'issuer.key', '-out', 'ca.crt')
        run('req', '-new', '-nodes', '-sha256', '-newkey', 'rsa:2048', '-config', 'cert.cnf',
            '-subj', '/CN=Our Days album', '-keyout', 'server.key', '-out', 'server.csr')
        run('x509', '-req', '-in', 'server.csr', '-CA', 'ca.crt', '-CAkey', 'issuer.key',
            '-set_serial', '0x01' + secrets.token_hex(15), '-sha256', '-days', '365',
            '-extfile', 'cert.cnf', '-extensions', 'server', '-out', 'server.crt')
    finally:
        (directory / 'issuer.key').unlink(missing_ok=True)
    (directory / 'server.key').chmod(0o600)
    (directory / 'cert.cnf').unlink()
    (directory / 'server.csr').unlink()


def verify(context, public, host, *, own=False):
    # Handshake in memory before binding. Reject a changed address, expired certificate or wrong issuer.
    client = ssl.create_default_context(cadata=public)
    if own:
        client.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    left, right = ssl.MemoryBIO(), ssl.MemoryBIO()
    a = client.wrap_bio(left, right, server_hostname=host)
    b = context.wrap_bio(right, left, server_side=True)
    for _ in range(10):
        for peer in (a, b):
            try:
                peer.do_handshake()
            except ssl.SSLWantReadError:
                continue
            if peer is a:
                return a.getpeercert()['notAfter']
    raise ValueError('Local HTTPS verification did not finish')


def load(directory, host):
    for name in ('ca.crt', 'server.key', 'server.crt'):
        item = directory / name
        if not item.is_file() or item.is_symlink():
            raise ValueError('The HTTPS installation is incomplete. Restore the private certificate folder')
    key = directory / 'server.key'
    if os.name == 'posix' and (key.stat().st_mode & 0o077 or directory.stat().st_mode & 0o077):
        raise ValueError('Keep the HTTPS folder and key accessible only to the album account')
    ca = (directory / 'ca.crt').read_text(encoding='ascii')
    der = ssl.PEM_cert_to_DER_cert(ca)
    public = ssl.DER_cert_to_PEM_cert(der)
    if ca.strip() != public.strip():
        raise ValueError('Expected only the public CA certificate')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(directory / 'server.crt', key, password=b'')
        expires = verify(context, public, host)
    except ssl.SSLError as exc:
        raise ValueError('The HTTPS certificate is invalid, expired or for another address. See SETUP.md') from exc
    return context, der, {'fingerprint': hashlib.sha256(der).hexdigest().upper(), 'expires': expires}


def prepare(folder, host, renew=False):
    target = folder / 'https'
    if target.is_symlink():
        raise ValueError('Use a private HTTPS directory without symbolic links')
    if target.exists() and not renew:
        return load(target, host)
    if renew and not target.is_dir():
        raise ValueError('No previous HTTPS installation to replace')
    with tempfile.TemporaryDirectory(dir=folder, prefix='.tls-') as scratch:
        staging = Path(scratch) / 'new'
        staging.mkdir(mode=0o700)
        generate(staging, host)
        result = load(staging, host)
        previous = folder / ('https-previous-' + secrets.token_hex(6))
        if renew:
            target.rename(previous)
        try:
            staging.rename(target)
        except OSError:
            if renew:
                previous.rename(target)
            raise
        return result
