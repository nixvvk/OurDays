"""Build the optional People index beside a stopped home album."""
import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .album_data import album_index, file_of, fingerprint, members_config, person_key, primary_name


def _collect_entries(source, members, index, resolve_file):
    owners = {person_key(a): i for i, member in enumerate(members, 1)
              if member.get("kind") != "pet"
              for a in member["aliases"] + [primary_name(member["name"], source)]}
    images, info, events = {}, {}, {}
    for key, (event, photo, hidden) in index.items():
        if hidden:
            continue
        tags = {owners.get(person_key(a)) for a in photo.get("people", []) +
                photo.get("selections", []) if a}
        member = next(iter(tags)) if len(tags) == 1 else None
        year = int(event["start"][:4])
        group = events.setdefault(event["id"], len(events) + 1)
        path = resolve_file(photo)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing or linked media")
        images[key] = path
        info[key] = (group, year, member or 0)
    return images, info


def collect(admin):
    """Use the same visibility boundary as browsing. Keep original photo tags separate."""
    config = admin.store.site_settings()
    return _collect_entries(
        config["site"]["sourceLanguage"],
        config["members"],
        admin.album_index(),
        lambda photo: admin.file_of(photo, "full"),
    )


def collect_album(db_path, webroot):
    """Collect visible photos directly from a stopped album database and web root."""
    db_path = Path(db_path).resolve()
    webroot = Path(webroot).resolve()
    uploads_root = db_path.parent / "uploads"
    uri = db_path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        source, members = members_config(db, webroot)
        index = album_index(db, webroot)
    return _collect_entries(
        source,
        members,
        index,
        lambda photo: file_of(webroot, uploads_root, photo, "full"),
    )


def build(args):
    from .indexer import link, scan

    db, web = args.db.resolve(), args.webroot.resolve()
    target = Path(str(db) + ".people.sqlite3")
    if (not db.is_file() or not (web / "index.html").is_file()
            or db.is_relative_to(web) or target.is_symlink()):
        raise ValueError("Check the album paths and keep the database outside the web root")
    before = fingerprint(db, web)
    images, info = collect_album(db, web)
    if not images:
        raise ValueError("No visible photos to index")
    with tempfile.TemporaryDirectory(dir=db.parent, prefix=".people-") as work:
        path = Path(work) / "index.sqlite3"
        if target.exists():
            with closing(sqlite3.connect(target)) as src, closing(sqlite3.connect(path)) as dest:
                src.backup(dest)
        scan(path, images, args.detector, args.recognizer, args.workers)
        link(path, info)
        if before != fingerprint(db, web):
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
