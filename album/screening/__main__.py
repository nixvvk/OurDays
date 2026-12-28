"""Run a synthetic smoke test or an explicit offline review comparison."""
import argparse
import json
import os
import struct
import sys
from pathlib import Path

from .trial import DECISIONS, Example, compare
from .engine import Reader

# No file names, titles, people, photo IDs or SQL. A declared count prevents
# a short pipe from turning into a deceptively successful partial result.
HEADER = struct.Struct("!5sI")
ROW = struct.Struct("!IIBI")
MAGIC = b"ODPR1"


def _take(stream, length):
    chunk = stream.read(length)
    if len(chunk) != length:
        raise ValueError("Incomplete input")
    return chunk


def run(reader, stream):
    import numpy as np
    magic, count = HEADER.unpack(_take(stream, HEADER.size))
    if magic != MAGIC or not 1 <= count <= 10000:
        raise ValueError("Invalid input")
    rows = []
    for _ in range(count):
        event, series, decision, length = ROW.unpack(_take(stream, ROW.size))
        if not event or decision >= len(DECISIONS) or not 0 < length <= 40 * 1024 * 1024:
            raise ValueError("Invalid row")
        jpeg = _take(stream, length)
        if not jpeg.startswith(b"\xff\xd8") or not jpeg.endswith(b"\xff\xd9"):
            raise ValueError("Expected complete album JPEG")
        picture = reader.cv.imdecode(np.frombuffer(jpeg, np.uint8), reader.cv.IMREAD_COLOR)
        reading = reader.read(picture)
        rows.append(Example(event, DECISIONS[decision], reading, series or None))
    if stream.read(1):
        raise ValueError("Unexpected trailing data")
    return compare(rows)


def smoke_test(reader):
    """Check that the models respond to changing inputs, without photos."""
    import numpy as np
    random = np.random.default_rng(42)
    samples = []
    for height, width in ((192, 192), (192, 320), (320, 192)):
        grid = random.integers(0, 256, (12, 10, 3), dtype=np.uint8)
        sample = reader.cv.resize(grid, (width, height))
        samples.append(reader.read(sample))
    cues = np.stack([r.features()[:6] for r in samples])
    vectors = np.stack([r.picture for r in samples])
    if np.any(np.ptp(cues, axis=0) == 0) or np.unique(vectors, axis=0).shape[0] != len(samples):
        raise ValueError("Constant model output")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--compare", action="store_true", help="Read an authorized local stream on stdin")
    args = parser.parse_args()
    # Read only trusted upright album JPEGs. Avoid native image warnings on stderr.
    os.environ["OPENCV_IO_MAX_IMAGE_PIXELS"] = "24000000"
    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
    try:
        reader = Reader(args.models)
        if args.self_test:
            smoke_test(reader)
            print("Synthetic inference passed. No accuracy measured.")
        else:
            print(json.dumps(run(reader, sys.stdin.buffer), sort_keys=True))
    except Exception:
        print("Comparison unavailable. Check models, environment and complete input.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
