"""Verify fixed model revisions. Only the explicit setup command can download."""
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
import urllib.request

SIGLIP = "onnx-community/siglip2-base-patch16-224-ONNX/resolve/dedd1e35000301332db9d8d769b3c0f9d5af72ad/"
SWIFT = "OwenElliott/image-safety-classifier-s/resolve/68667681a0a99593d9d1abcc70d83b6a400e6406/"
MARQO = "kasimtmc/nsfw-image-detection-384-onnx/resolve/8a2d1b7d93d38688c6f9a38767c16acd7de4280b/"
FILES = {
    "tokenizer": (SIGLIP + "tokenizer.json", 34363039,
                  "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322"),
    "text": (SIGLIP + "onnx/text_model_int8.onnx", 283438275,
             "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400"),
    "vision": (SIGLIP + "onnx/vision_model_int8.onnx", 94553333,
               "0dd31785a2713f1113ef2272472165c69d580473dae38d7b47568ac587795e70"),
    "swift": (SWIFT + "onnx/image-safety-classifier-s.onnx", 23701765,
              "fef443ed68ae25ed693b6fef9e456071692ed3963cff4168acb39c3de6f017e7"),
    "marqo": (MARQO + "nsfw_vit_tiny_384_int8.onnx", 6661897,
              "20cc99a8986320972273253325975203f2a647ca0010a1ac9c869a0dbb9eb77d"),
}


class _HTTPS(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Insecure model redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check(stream, size, expected, dest=None):
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        block = stream.read(min(remaining, 1024 * 1024))
        if not block:
            raise ValueError("Short model file")
        remaining -= len(block)
        digest.update(block)
        if dest is not None:
            dest.write(block)
    if stream.read(1) or digest.hexdigest() != expected:
        raise ValueError("Unexpected model file")


def _fetch(path, source, size, expected):
    url = "https://huggingface.co/" + source
    with urllib.request.build_opener(_HTTPS).open(url, timeout=120) as response:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            part = Path(tmp.name)
            try:
                _check(response, size, expected, tmp)
                tmp.close()
                os.link(part, path)  # Atomic, no overwrite even with simultaneous setup.
            finally:
                tmp.close()
                part.unlink(missing_ok=True)


def verify(folder, *, fetch=False):
    root = Path(folder)
    if root.is_symlink():
        raise ValueError("Use a private model folder")
    if fetch:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    paths = {}
    for key, (source, size, expected) in FILES.items():
        path = root / source.rsplit("/", 1)[1]
        if path.is_symlink():
            raise ValueError("Unexpected model link")
        if fetch and not path.exists():
            _fetch(path, source, size, expected)
        if not path.is_file() or path.stat().st_size != size:
            raise ValueError("Missing or incomplete model")
        with path.open("rb") as stream:
            _check(stream, size, expected)
        paths[key] = str(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    try:
        verify(args.models, fetch=args.fetch)
    except (OSError, ValueError):
        print("Model check failed. Verify the pinned sources and local folder.")
        return 2
    print("All five files verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
