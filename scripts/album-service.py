"""Manage one Our Days quick-start installation under the current account."""
import argparse
import errno
import http.client
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

from home_service import cutoff, preflight, terminal
from home_service.erase import console_output, erase as erase_retired
from home_service.host import read
from home_service.manager import Manager, SOURCE, check_python, exclusive, install, probe, stage, update_checkout
from home_service.native import register
import tell_us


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
        diagnostics = {}
        probe(manager.config, manager.active(), diagnostics=diagnostics)
        return diagnostics.get("processingFailed") is True
    except (OSError, ValueError, RuntimeError, http.client.HTTPException):
        path = root / "last-error.txt"
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                lines = stream.read(4096).decode("utf-8", "replace").splitlines()
            for line in lines[-5:]:
                print(line, file=sys.stderr)
        raise


def check_port(host, port):
    """Raise OSError when another program uses the port.

    For about a minute after a stop, the system keeps old connections and calls the port in use. The album can start
    then. On a Mac, SO_REUSEADDR alone would also accept a port that a program really uses, so ask it first."""
    with socket.socket() as test:
        if os.name == "nt":
            test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            return test.bind((host, port))
        except OSError:
            if os.name == "nt":
                raise
            with socket.socket() as ask:
                ask.settimeout(1)
                if ask.connect_ex(("127.0.0.1", port)) != errno.ECONNREFUSED:
                    raise
    with socket.socket() as again:
        again.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        again.bind((host, port))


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
    try:
        check_port("0.0.0.0" if args.lan else "127.0.0.1", port)
    except OSError as error:
        parser.error(f"Cannot listen on port {port} ({error.strerror}). Choose a free --port / Виберіть вільний --port")
    return config


def main():
    console_output()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("install", help="create a new private album and start it at sign-in")
    create.add_argument("--family", type=Path, help="family settings file (default: album/config/family.json when it exists)")
    create.add_argument("--folder", type=Path, default=Path.home() / "OurDaysAlbum")
    create.add_argument("--admin", metavar="NAME", help="first administrator (default: asked in the terminal)")
    create.add_argument("--password-stdin", action="store_true", help="read the password as one line from a private pipe")
    create.add_argument("--backup-folder", type=Path, metavar="DIR",
                        help="existing folder for automatic backups, on another disk (default: set later in Admin)")
    create.add_argument("--restore", metavar="BACKUP",
                        help="fill the new album from this backup, with its settings and administrators")
    create.add_argument("--port", type=int, help="local listener port (default 8770 or the direct HTTPS port)")
    create.add_argument("--proxy-url", help="family HTTPS address on this computer’s reverse proxy")
    create.add_argument("--cert-file", type=Path, help="existing full certificate chain in PEM format")
    create.add_argument("--key-file", type=Path, help="matching private key outside the album")
    create.add_argument("--boot", action="store_true", help="start before sign-in, see docs/Home-service.md")
    create.add_argument("--https", action="store_true", help="use built-in TLS and a private home certificate")
    create.add_argument("--lan", action="store_true", help="also accept home network connections over HTTPS")
    create.add_argument("--address", help="home HTTPS origin for --lan (default HTTPS port 443)")
    update = sub.add_parser("update", help="install the reviewed local Git commit with automatic rollback")
    update.add_argument("--full", action="store_true", help="force a full update even for version-only changes")
    update.add_argument("--proxy-url", help="move a loopback installation behind a local HTTPS proxy")
    for action in (create, update):
        choice = action.add_mutually_exclusive_group()
        choice.add_argument("--manual-readers", action="store_true",
                            help="Provide readers separately / Встановити зчитувачі окремо")
        choice.add_argument("--readers-folder", type=Path, help="use the files that readers-only saved, without a download")
    cache = sub.add_parser("readers-only", help="only download and check the reader files, for a later installation")
    cache.add_argument("--readers-folder", type=Path, required=True, help="where to keep them")
    sub.add_parser("status", help="check the running service")
    sub.add_parser("recover", help="bring the album back after a command that was cut off, such as an update in a power cut")
    sub.add_parser("stop", help="pause the album, keeping registration")
    sub.add_parser("start", help="resume a deliberately stopped album")
    sub.add_parser("remove", help="stop and unregister, preserving all files")
    erase = sub.add_parser("erase", help="permanently erase a retired album / назавжди видалити зупинений альбом")
    erase.add_argument("--backup", type=Path, help="also erase this album's backup at DIR / також видалити копію в DIR")
    args = parser.parse_args()
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        parser.error("Use a regular account")
    os.umask(0o077)
    if args.action in ("install", "update", "readers-only"):
        check_python()
        if args.readers_folder:
            args.readers_folder = args.readers_folder.expanduser().resolve()
    if args.action == "readers-only":
        preflight.readers_fit(False)
        preflight.capacity((args.readers_folder, preflight.READER_CACHE))
        subprocess.run([sys.executable, "-I", "-B", SOURCE / "album/setup_readers.py",
                        "--download-only", args.readers_folder], check=True)
        print("Reader files are ready. No service was created. / Файли зчитувачів готові. Службу не створено.")
        return
    if args.action in ("install", "update") and args.readers_folder and not args.readers_folder.is_dir():
        parser.error("Choose a --readers-folder that readers-only filled")
    root = Path.home() / ".ourdays-service"
    if root.is_symlink():
        parser.error("Unexpected service folder link")
    if args.action in ("install", "update", "remove", "recover", "start", "stop"):
        with terminal.steady() if args.action not in ("start", "stop") else terminal.signals():
            act(args, parser, root)
    else:
        act(args, parser, root)


def act(args, parser, root):
    if args.action == "install":
        if args.restore is not None and (args.family or args.admin or args.password_stdin or args.backup_folder):
            parser.error("--restore takes the settings and the administrators from the backup. Choose the folder for new "
                         "backups in Admin afterwards / Налаштування й адміністратори беруться з копії. Теку для нових копій "
                         "виберіть потім в адмінці")
        cutoff.refuse(root)
        config = listener(args, parser)
        from functools import partial
        family = args.family.expanduser() if args.family is not None else SOURCE / "album/config/family.json"
        if args.restore is not None or (args.family is None and not os.path.lexists(family)):
            family = None  # the settings of the backup, or a new album with built-in settings
        backup, album = None, preflight.EMPTY_ALBUM
        if args.restore is not None:
            preflight.readers_fit(args.manual_readers)      # quick, while the look at a large backup is not
            backup = preflight.backup_to_restore(args.restore, config)
            album += backup["mib"]
        preflight.runtime(root, args.manual_readers, (Path(config["folder"]), album))
        install(root, config, family, args.boot, administrator=(args.admin, args.password_stdin),
                backup_folder=args.backup_folder, restore=backup,
                prepare=partial(stage, manual_readers=args.manual_readers, readers_folder=args.readers_folder))
    else:
        with exclusive(root, args.action, recovering=args.action == "recover") as cut:
            if cut:
                cutoff.half_installed(root, register)
            manager = Manager(root)
            if args.action == "recover":
                if not cut:
                    print("Nothing was cut off here. Run status. / Тут нічого не перервано. Виконайте status.")
                    return
                if not cutoff.recover(manager, register):
                    return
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
                with terminal.remembered(root):
                    update_checkout(manager, manual_readers=args.manual_readers, readers_folder=args.readers_folder,
                                    proxy_url=args.proxy_url, full=args.full)
            elif args.action == "stop":
                manager.stop()
                print("Album stopped. Run start to resume.")
                return
            elif args.action == "start":
                manager.start()
            elif args.action == "remove":
                job = read(manager.job)
                manager.pause_or_return(job["release"]) if job["mode"] == "active" else manager.pause()
                terminal.settle()       # half registered would be worse than removed
                manager.note("removing")
                register(root, **read(root / "registration.json"), remove=True)
                manager.request("exit")
                manager.note(None)
                print("Registration removed. Album, certificates and releases retained.")
                return
    manager = Manager(root)
    if args.action == "status":
        if last := terminal.last_update(root):
            print(last)
        processing_failed = checked_status(manager)
    release = manager.active()
    conf = manager.config
    if args.action != "status":
        probe(conf, release)
    scheme = "https" if conf["https"] else "http"
    address = conf.get("proxy_url") or conf["address"] or f"{scheme}://127.0.0.1:{conf['port']}"
    print(f"Local service reachable ({release[:12]})")
    print(f"Family address for browsers and importers: {address}")
    print(f"Admin: {address}/admin.html   TV: {address}/tv.html")
    display = root / "releases" / release / "display.json"
    if display.exists():
        info = read(display)
        print(f"Display version: {info['version']} ({info['revision']})")
    if conf.get("proxy_url"):
        print("Check the HTTPS proxy on this same computer from another home device.")
    elif conf.get("cert_file"):
        print("Using your certificate. Restart the service after renewing the certificate and key.")
    elif conf["https"]:
        print("Public certificate:", manager.folder / "https/ca.crt")
    else:
        print("HTTP is unencrypted. This album answers only on this computer.")
    if args.action == "status" and processing_failed:
        print("Warning: Background processing failed. Admin > Training > Retry failed jobs. "
              "/ Помилка фонової обробки. Відкрийте навчання в адмінці та повторіть невдалі завдання.", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nSee docs/Home-service.md for recovery.\n{tell_us.after_failure(exc, sys.argv[1:2])}")
    except KeyboardInterrupt:
        sys.exit("Stopped. / Зупинено.")
