"""Run in the freshly provisioned environment. Only generated inputs, loopback only."""
from pathlib import Path
import sys
import tempfile

ALBUM = Path(__file__).resolve().parents[1] / "album"
sys.path.insert(0, str(ALBUM))
import readers
import home_album
from PIL import Image


def main():
    if not readers.MARKER.is_file():
        raise SystemExit("Run setup_readers.py first")
    readers.activate()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        server, _ = home_album.build(base / "trial", ALBUM / "fixtures/lantern-bay-family.json",
                                     port=0, this_computer_only=True)
        try:
            points = server.admin.readiness("done")["points"]
            states = {p["id"]: p["state"] for p in points if p["id"] in ("documents", "privacy", "faces")}
            print(states)
            if set(states.values()) != {"done"} or len(states) != 3:
                raise RuntimeError("One or more readers unavailable")
            photo = base / "blank.jpg"
            Image.new("RGB", (416, 320), "#8193ab").save(photo)
            if not isinstance(server.uploads.screening.exchange(photo), dict):
                raise RuntimeError("Screening process failed")
            server.uploads.processing_handlers["faces"].reader.check()
        finally:
            server.server_close()
            server.uploads.close()


if __name__ == "__main__":
    main()
