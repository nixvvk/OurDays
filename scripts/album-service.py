"""Manage a home album. Use --instance NAME on each command for a second installation."""
import argparse
import http.client
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

from home_service.erase import console_output, erase as erase_retired
from home_service.host import read
from home_service.manager import Manager, SOURCE, capacity, check_python, exclusive, install, probe, stage
from home_service.native import instance_suffix, register


def checked_status(manager):
    root = manager.root
    release = read(manager.job).get("release")
    paths = [read(root / "registration.json")["python"]]
    if release:
        paths.append(read(root / "releases" / release / "python.json"))
    for python in paths:
        if not Path(python).is_file() or not os.access(python, os.X_OK):
            raise RuntimeError("Python is missing or cannot run. Restore the original installation as described "
                               "in the service guide. / Python відсутній або не запускається. "
                               "Відновіть попередню інсталяцію за інструкцією.")
    try:
        probe(manager.config, manager.active())
    except (OSError, ValueError, RuntimeError, http.client.HTTPException):
        path = root / "last-error.txt"
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                lines = stream.read(4096).decode("utf-8", "replace").splitlines()
            for line in lines[-5:]:
                print(line, file=sys.stderr)
        raise


def listener(args, parser):
    sys.path.insert(0, str(SOURCE / "album"))
    import home_album
    import home_tls
    port = home_album.listener_port(args.port, args.address, args.https)
    if port == 443:
        parser.error("Use --proxy-url https://photos.example.org with a local proxy, or "
                     "--address https://photos.example.org:8770 for direct HTTPS on a high port")
    if not 1024 <= port <= 65535:
        parser.error("Choose a port between 1024 and 65535")
    folder = args.folder.expanduser().resolve()
    config = dict(folder=str(folder), port=port, this_computer_only=not args.lan,
                  https=args.https, address=args.address)
    if args.proxy_url is not None:
        if args.address or args.https or args.lan or args.cert_file or args.key_file:
            parser.error("Use --proxy-url alone for a proxy on this computer only")
        config["proxy_url"] = home_album.proxy_origin(args.proxy_url)
    elif args.lan:
        if not (args.https and args.address):
            parser.error("Use --lan --https --address https://pictures.local:8770")
        host = home_tls.host_for(args.address, port, home_album.home_address,
                                 public_name=bool(args.cert_file))
        if host == "localhost" or host.startswith("127.") or home_album.network_address() == "127.0.0.1":
            parser.error("Connect to your home network and use a reachable home address")
        config["address"] = args.address.rstrip("/")
    elif args.address:
        parser.error("Custom direct addresses require --lan")
    if args.cert_file or args.key_file:
        if not (args.cert_file and args.key_file and args.lan and args.https):
            parser.error("Use --cert-file and --key-file together with --lan --https --address")
        # Keep a renewal symlink, not the path of a particular generation.
        cert, key = (f.expanduser().absolute() for f in (args.cert_file, args.key_file))
        try:
            home_tls.own_context(cert, key, host, folder)
        except ValueError as error:
            parser.error(str(error))
        except OSError as error:
            parser.error(f"Cannot read both PEM files as the album account. Check read permission ({error.strerror})")
        config.update(cert_file=str(cert), key_file=str(key))
    elif args.https and not shutil.which("openssl"):
        parser.error("Built-in HTTPS requires the OpenSSL command-line tool")
    with socket.socket() as test:
        if os.name == "nt":
            test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            test.bind(("0.0.0.0" if args.lan else "127.0.0.1", port))
        except OSError as error:
            parser.error(f"Cannot listen on port {port}. Choose a free --port. / Виберіть вільний порт. ({error.strerror})")
    return config


def check_readers(args):
    if not args.manual_readers:
        sys.path.insert(0,str(SOURCE / "album"))
        import setup_readers
        setup_readers.check_platform()


def main():
    console_output()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("install", help="create a new private album and start it at sign-in")
    create.add_argument("--family", type=Path, default=SOURCE / "album/config/family.json")
    create.add_argument("--folder", type=Path)
    create.add_argument("--backup-folder", type=Path, help="existing private folder for automatic backups")
    create.add_argument("--admin", help="first administrator name")
    create.add_argument("--password-stdin", action="store_true", help="read one password line from a private pipe")
    cache = sub.add_parser("readers-only", help="download verified files for a later offline installation")
    cache.add_argument("--readers-folder", type=Path, required=True)
    create.add_argument("--port", type=int, help="local listener port (default 8770 or the direct HTTPS port)")
    create.add_argument("--proxy-url", help="family HTTPS address on this computer’s reverse proxy")
    create.add_argument("--cert-file", type=Path, help="existing full certificate chain in PEM format")
    create.add_argument("--key-file", type=Path, help="matching private key outside the album")
    create.add_argument("--boot", action="store_true", help="start before sign-in, see docs/Home-service.md")
    create.add_argument("--https", action="store_true", help="use built-in TLS and a private home certificate")
    create.add_argument("--lan", action="store_true", help="also accept home network connections over HTTPS")
    create.add_argument("--address", help="home HTTPS origin for --lan (default HTTPS port 443)")
    update = sub.add_parser("update", help="install the reviewed local Git commit with automatic rollback")
    update.add_argument("--proxy-url", help="move a loopback installation behind a local HTTPS proxy")
    for action in (create, update):
        choice = action.add_mutually_exclusive_group()
        choice.add_argument("--readers-folder", type=Path, help="use only this local reader cache")
        choice.add_argument("--manual-readers", action="store_true",
                            help="Provide readers separately / Встановити зчитувачі окремо")
    sub.add_parser("status", help="check the running service")
    sub.add_parser("stop", help="pause the album, keeping registration")
    sub.add_parser("start", help="resume a deliberately stopped album")
    sub.add_parser("remove", help="stop and unregister, preserving all files")
    erase = sub.add_parser("erase", help="permanently erase a retired album / назавжди видалити зупинений альбом")
    erase.add_argument("--backup", type=Path, help="also erase this album's backup at DIR / також видалити копію в DIR")
    for action in sub.choices.values():
        if action is not cache:
            action.add_argument("--instance", default="", help="name of the separate service and album")
    args = parser.parse_args()
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        parser.error("Use a regular account")
    os.umask(0o077)
    if args.action in ("install", "update", "readers-only"):
        check_python()
        if args.readers_folder:
            args.readers_folder = args.readers_folder.expanduser().resolve()
            if args.action == "readers-only":
                capacity((args.readers_folder, 2048))
                subprocess.run([sys.executable, "-I", "-B", SOURCE / "album/setup_readers.py",
                                "--download-only", args.readers_folder], check=True)
                return
            if not args.readers_folder.is_dir():
                parser.error("Choose an existing cache from readers-only")
    suffix = instance_suffix(args.instance)
    root = Path.home() / (".ourdays-service" + suffix)
    if root.is_symlink():
        parser.error("Unexpected service folder link")
    if args.action == "install":
        if suffix and args.port is None:
            parser.error("Choose a separate --port for each named instance")
        args.folder = args.folder or Path.home() / ("OurDaysAlbum" + suffix)
        config = listener(args, parser)
        check_readers(args)
        capacity((root, 512 if args.manual_readers else 4096), (Path(config["folder"]), 128))
        from functools import partial
        install(root, config, args.family.expanduser(), args.boot,
                administrator=(args.admin, args.password_stdin), instance=args.instance, backup_folder=args.backup_folder,
                prepare=partial(stage, manual_readers=args.manual_readers, readers_folder=args.readers_folder))
    else:
        with exclusive(root):
            manager = Manager(root)
            if args.action == "erase":
                if not erase_retired(manager, args.backup):
                    sys.exit("Cancelled. / Скасовано.")
                return
            if args.action == "update":
                manager.active()
                if args.proxy_url is not None:
                    sys.path.insert(0, str(SOURCE / "album"))
                    import home_album
                    args.proxy_url = home_album.proxy_origin(args.proxy_url)
                    if manager.config["https"] or not manager.config["this_computer_only"]:
                        parser.error("Use update --proxy-url only for an existing loopback HTTP listener")
                check_readers(args)
                capacity((root, 512 if args.manual_readers else 4096))
                candidate = stage(root, manager.config["https"], manual_readers=args.manual_readers,
                                  readers_folder=args.readers_folder)
                manager.update(candidate.name, proxy_url=args.proxy_url)
            elif args.action == "stop":
                manager.stop()
                print("Album stopped. Run start to resume.")
                return
            elif args.action == "start":
                manager.start()
            elif args.action == "remove":
                manager.pause()
                register(root, **read(root / "registration.json"), remove=True)
                manager.request("exit")
                print("Registration removed. Album, certificates and releases retained.")
                return
    manager = Manager(root)
    if args.action == "status":
        checked_status(manager)
    release = manager.active()
    conf = manager.config
    if args.action != "status":
        probe(conf, release)
    scheme = "https" if conf["https"] else "http"
    address = conf.get("proxy_url") or conf["address"] or f"{scheme}://127.0.0.1:{conf['port']}"
    print(f"Local service healthy ({release[:12]})")
    print(f"Family address for browsers and importers: {address}")
    print(f"Admin: {address}/admin.html   TV: {address}/tv.html")
    if conf.get("proxy_url"):
        print("Check the HTTPS proxy on this same computer from another home device.")
    elif conf.get("cert_file"):
        print("Using your certificate. Restart the service after renewing the certificate and key.")
    elif conf["https"]:
        print("Public certificate:", manager.folder / "https/ca.crt")
    else:
        print("HTTP is unencrypted. This album answers only on this computer.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nSee docs/Home-service.md for recovery.")
