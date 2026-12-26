"""Build the optional People index beside a stopped home album."""
import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .indexer import link, scan


def collect(admin):
    """Use the same visibility boundary as browsing. Keep original photo tags separate."""
    from hosting.home_rules import primary_name
    from hosting.shared_edits import person_key
    config = admin.store.site_settings()
    source = config["site"]["sourceLanguage"]
    owners = {person_key(a): i for i, member in enumerate(config["members"], 1)
              if member.get("kind") != "pet"
              for a in member["aliases"] + [primary_name(member["name"], source)]}
    images, info, events = {}, {}, {}
    for key, (event, photo, hidden) in admin.album_index().items():
        if hidden:
            continue
        tags = {owners.get(person_key(a)) for a in photo.get("people", []) +
                photo.get("selections", []) if a}
        member = next(iter(tags)) if len(tags) == 1 else None
        year = int(event["start"][:4])
        group = events.setdefault(event["id"], len(events) + 1)
        path = admin.file_of(photo, "full")
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing or linked media")
        images[key] = path
        info[key] = (group, year, member or 0)
    return images, info


def build(args):
    from hosting.shared_edits import Store, Admin
    from hosting.uploads import UploadStore

    db, web = args.db.resolve(), args.webroot.resolve()
    target = Path(str(db) + ".people.sqlite3")
    if (not db.is_file() or not (web / "index.html").is_file()
            or db.is_relative_to(web) or target.is_symlink()):
        raise ValueError("Check the album paths and keep the database outside the web root")
    store = Store(web, db)
    store.uploads = UploadStore(web, db, start_worker=False)
    store.uploads.edits_store = store
    admin = Admin(store)
    before = admin.fingerprint()
    images, info = collect(admin)
    if not images:
        raise ValueError("No visible photos to index")
    with tempfile.TemporaryDirectory(dir=db.parent, prefix=".people-") as work:
        path = Path(work) / "index.sqlite3"
        if target.exists():
            with closing(sqlite3.connect(target)) as src, closing(sqlite3.connect(path)) as dest:
                src.backup(dest)
        scan(path, images, args.detector, args.recognizer, args.workers)
        link(path, info)
        if before != admin.fingerprint():
            raise RuntimeError("Album changed during indexing. Stop the album and retry.")
        path.chmod(0o600)
        os.replace(path, target)
    print("Index ready. Start the album and open People to confirm.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--webroot", type=Path, required=True)
    parser.add_argument("--detector", type=Path, required=True)
    parser.add_argument("--recognizer", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
