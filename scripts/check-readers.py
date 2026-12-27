"""Run in the freshly provisioned environment. Only generated inputs, loopback only."""
from pathlib import Path
import sys
import tempfile

ALBUM = Path(__file__).resolve().parents[1] / "album"
sys.path.insert(0, str(ALBUM))
import readers
import home_album
import privacy_worker
from hosting import screening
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
            clip = server.uploads.screening.root / "clip"
            expected_tables = ("prompts.f32", *(name for name, _ in privacy_worker.OPTIONAL_TABLES))
            missing = [name for name in expected_tables if not (clip / name).is_file()]
            if missing:
                raise RuntimeError(f"Missing precomputed CLIP tables: {', '.join(missing)}")
            photo = base / "blank.jpg"
            Image.new("RGB", (416, 320), "#8193ab").save(photo)
            result = server.uploads.screening.exchange(photo, include_id=True)
            if not isinstance(result, tuple) or not isinstance(result[0], dict):
                raise RuntimeError("Screening process failed")
            scores, id_card = result
            if not (screening.has_scene_scores(scores) and screening.has_bare_scores(scores) and id_card is not None):
                raise RuntimeError("Screening worker omitted expected CLIP tables")
            server.uploads.processing_handlers["faces"].reader.check()
        finally:
            server.server_close()
            server.uploads.close()


if __name__ == "__main__":
    main()
