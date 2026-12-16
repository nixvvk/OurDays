"""Manage one Our Days quick-start installation under the current account."""
import argparse
import http.client
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from urllib.parse import urlsplit

from home_service.erase import console_output, erase as erase_retired
from home_service.host import read
from home_service.manager import Manager, SOURCE, exclusive, install, probe, stage
from home_service.native import register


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


def main():
    console_output()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("install", help="create a new private album and start it at sign-in")
    create.add_argument("--family", type=Path, default=SOURCE / "album/config/family.json")
    create.add_argument("--folder", type=Path, default=Path.home() / "OurDaysAlbum")
    create.add_argument("--port", type=int, default=8770)
    create.add_argument("--boot", action="store_true", help="start before sign-in, see docs/Home-service.md")
    create.add_argument("--https", action="store_true", help="use built-in TLS and a private home certificate")
    create.add_argument("--lan", action="store_true", help="also accept home network connections over HTTPS")
    create.add_argument("--address", help="stable home HTTPS origin with port, required for --lan")
    update = sub.add_parser("update", help="install the reviewed local Git commit with automatic rollback")
    for action in (create, update):
        action.add_argument("--manual-readers", action="store_true",
                            help="Provide readers separately / Встановити зчитувачі окремо")
    sub.add_parser("status", help="check the running service")
    sub.add_parser("stop", help="pause the album, keeping registration")
    sub.add_parser("start", help="resume a deliberately stopped album")
    sub.add_parser("remove", help="stop and unregister, preserving all files")
    erase = sub.add_parser("erase", help="permanently erase a retired album / назавжди видалити зупинений альбом")
    erase.add_argument("--backup", type=Path, help="also erase this album's backup at DIR / також видалити копію в DIR")
    args = parser.parse_args()
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        parser.error("Use a regular account")
    os.umask(0o077)
    root = Path.home() / ".ourdays-service"
    if root.is_symlink():
        parser.error("Unexpected service folder link")
    if args.action == "install":
        if not 1024 <= args.port <= 65535:
            parser.error("Choose a port between 1024 and 65535")
        if args.lan:
            if not (args.https and args.address and
                    re.fullmatch(r"https://[A-Za-z0-9.-]+:[0-9]{1,5}", args.address)
                    and urlsplit(args.address).port == args.port):
                parser.error("Use --lan --https --address https://pictures.local:8770 with the correct port")
        elif args.address:
            parser.error("Custom addresses require --lan")
        if args.https:
            if not (SOURCE / "album/home_tls.py").is_file() or not shutil.which("openssl"):
                parser.error("Built-in HTTPS requires album/home_tls.py and the OpenSSL command-line tool")
            sys.path.insert(0, str(SOURCE / "album"))
            import home_album
            import home_tls
            if args.lan:
                host = home_tls.host_for(args.address, args.port, home_album.home_address)
                if host == "localhost" or host.startswith("127.") or home_album.network_address() == "127.0.0.1":
                    parser.error("Connect to your home network and use a reachable home address")
        with socket.socket() as test:
            if os.name == "nt":
                test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            test.bind(("0.0.0.0" if args.lan else "127.0.0.1", args.port))
        config = dict(folder=str(args.folder.expanduser().resolve()), port=args.port,
                      this_computer_only=not args.lan, https=args.https, address=args.address)
        from functools import partial
        install(root, config, args.family.expanduser(), args.boot,
                prepare=partial(stage, manual_readers=args.manual_readers))
    else:
        with exclusive(root):
            manager = Manager(root)
            if args.action == "erase":
                if not erase_retired(manager, args.backup):
                    sys.exit("Cancelled. / Скасовано.")
                return
            if args.action == "update":
                manager.active()
                candidate = stage(root, manager.config["https"], manual_readers=args.manual_readers)
                manager.update(candidate.name)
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
    address = conf["address"] or f"{scheme}://127.0.0.1:{conf['port']}"
    print(f"Healthy at {address} ({release[:12]})")
    if conf["https"]:
        print("Public certificate:", manager.folder / "https/ca.crt")
    else:
        print("HTTP is unencrypted. This album answers only on this computer.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nSee docs/Home-service.md for recovery.")
