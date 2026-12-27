"""Fictional inputs only. The real model rehearsal is separate."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import privacy_worker as worker
import readers
import setup_readers as setup
from hosting import ffmpeg_tools as tools
from hosting.shared_edits import Admin
from hosting.uploads import PrivacyGate


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.marker = self.root / "settings.json"
        old = patch.dict(os.environ)
        old.start()
        self.addCleanup(old.stop)

    def test_asset_output_accepts_strict_windows_and_utf8_streams_without_main(self):
        data = b"fictional"
        digest = hashlib.sha256(data).hexdigest()
        url = "https://example.invalid/fixture"
        for encoding, expected in (("cp1252", "Downloading fixture"),
                                   ("utf-8", "Downloading / Завантаження fixture")):
            with self.subTest(encoding=encoding):
                buf = io.BytesIO()
                cache = self.root / encoding
                cache.mkdir()
                response = io.BytesIO(data)
                response.geturl = lambda: url
                with io.TextIOWrapper(buf, encoding=encoding, errors="strict") as stream, \
                     patch.object(setup.sys, "stdout", stream), \
                     patch.object(setup.urllib.request, "build_opener") as build:
                    build.return_value.open.return_value = response
                    path = setup.asset(cache, "fixture", len(data), digest, url)
                    self.assertEqual(path.read_bytes(), data)
                    self.assertEqual(buf.getvalue().decode(encoding).strip(), expected)
                    self.assertEqual(stream.errors, "strict")

    def test_large_asset_reports_milestone_progress_on_utf8_and_cp1252(self):
        data = b"m" * (4 * 1024 * 1024)
        digest = hashlib.sha256(data).hexdigest()
        url = "https://example.invalid/large.onnx"
        for encoding, token in (("cp1252", "Downloaded large.onnx: 100% (4/4 MB)"),
                                ("utf-8", "Downloaded / Завантажено large.onnx: 100% (4/4 MB)")):
            with self.subTest(encoding=encoding):
                buf = io.BytesIO()
                cache = self.root / f"large-{encoding}"
                cache.mkdir()
                response = io.BytesIO(data)
                response.geturl = lambda: url
                response.headers = {"Content-Length": str(len(data))}
                with io.TextIOWrapper(buf, encoding=encoding, errors="strict") as stream, \
                     patch.object(setup.sys, "stdout", stream), \
                     patch.object(setup.urllib.request, "build_opener") as build:
                    build.return_value.open.return_value = response
                    path = setup.asset(cache, "large.onnx", len(data), digest, url)
                    self.assertEqual(path.stat().st_size, len(data))
                    text = buf.getvalue().decode(encoding)
                    self.assertIn("25%", text)
                    self.assertIn("50%", text)
                    self.assertIn("75%", text)
                    self.assertIn(token, text)

    def test_bad_download_never_activated_retry_reuses_verified_asset(self):
        data = b"fixture 1"
        digest = hashlib.sha256(data).hexdigest()
        url = "https://example.invalid/file"
        args = (self.root, "fixture", len(data), digest, url)
        class Response(io.BytesIO):
            def geturl(self):
                return url
        with patch.object(setup.urllib.request, "build_opener") as build:
            fetch = build.return_value.open
            fetch.side_effect = [Response(b"fixture 2"), Response(data + b"!"), Response(data), Response(data)]
            for _ in range(2):
                with self.assertRaises(ValueError):
                    setup.asset(*args)
                self.assertEqual(list(self.root.iterdir()), [])
            path = setup.asset(*args)
            self.assertEqual(setup.asset(*args), path)
            self.assertEqual(fetch.call_count, 3)
            path.write_bytes(b"fixture 2")
            self.assertEqual(setup.asset(*args).read_bytes(), data)
            self.assertEqual(fetch.call_count, 4)
        with self.assertRaises(ValueError):
            setup.SecureRedirect().redirect_request(None, None, 302, "", {}, "http://example.invalid/")

    def test_slow_download_stops_and_removes_partial_file(self):
        with patch.object(setup.urllib.request, "build_opener") as build, \
                patch.object(setup.time, "monotonic", side_effect=[10, 1811]):
            response = build.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = "https://example.invalid"
            response.read1.return_value = b"x"
            with self.assertRaisesRegex(TimeoutError, "30 minutes"):
                setup.asset(self.root, "fixture", 8, "fake", response.geturl())
            self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_ocr_and_offline_environment(self):
        from hosting import training
        self.marker.write_bytes(json.dumps({"directory": str(self.root), "ocr": None}).encode())
        with patch.object(readers, "guidance") as guide, patch.object(subprocess, "run") as run:
            run.return_value.returncode = 0
            readers.activate(self.marker)
            guide.assert_called_once()
            self.assertEqual(training.reader_state(object(), "documents"), "needs")
            for key in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK"):
                self.assertEqual(os.environ[key], "1")
                self.assertEqual(run.call_args_list[0].kwargs["env"][key], "1")

    def test_missing_ocr_and_failed_readers_are_readable_on_legacy_console(self):
        buf = io.BytesIO()
        with io.TextIOWrapper(buf, encoding="cp1252", errors="strict") as stream, \
                patch.object(setup.sys, "stdout", stream), patch.object(setup, "packages"), \
                patch.object(readers, "ocr", return_value=None), patch.object(readers, "video", return_value=None), patch.object(readers, "video_guidance"), \
                patch.object(setup, "sources", side_effect=RuntimeError("reached download step")):
            with self.assertRaisesRegex(RuntimeError, "reached download step"):
                setup.install(self.root / "models", self.marker)
            self.marker.write_bytes(b"{")
            readers.activate(self.marker)
            text = buf.getvalue().decode("cp1252")
            self.assertIn("Install Tesseract", text)
            self.assertIn("Windows", text)
            self.assertIn("Face reader not ready", text)
            self.assertIn("Privacy check not ready", text)
            self.assertEqual(stream.errors, "strict")

    def test_pip_uses_hashes_and_local_cache(self):
        with patch.object(subprocess, "run") as run:
            setup.packages("python", setup.LOCK, self.root)
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertIn("--only-binary=:all:", call.args[0])
                self.assertIn("--require-hashes", call.args[0])
            self.assertIn("--no-index", run.call_args.args[0])

    def test_failed_probe_preserves_previous_configuration(self):
        self.marker.write_bytes(b"existing")
        with patch.object(setup, "sources", return_value=[]), patch.object(setup, "packages"), \
                patch.object(setup.venv.EnvBuilder, "create"), patch.object(readers, "probe", return_value=False), \
                patch.object(readers, "ocr", return_value=None), patch.object(readers, "video", return_value=None), patch.object(readers, "video_guidance"), patch.object(readers, "guidance") as guide:
            with self.assertRaisesRegex(ValueError, "self-test"):
                setup.install(self.root / "models", self.marker)
            guide.assert_called_once()
        self.assertEqual(self.marker.read_bytes(), b"existing")

    def test_reusing_complete_readers_skips_download_notice_and_only_warns_for_missing_tools(self):
        base = self.root / "models"
        base.mkdir(mode=0o700)
        key = setup.installation_key(())
        existing = base / f"{key}-ready"
        existing.mkdir()
        (existing / ".complete").touch()
        ready_video = {"state": "ready", "ffmpeg": "/usr/bin/ffmpeg", "missing": [], "h264Encoders": [], "h264Works": ["libx264"]}
        buf = io.StringIO()
        with patch.object(setup, "sources", return_value=[]), patch.object(setup, "packages"), \
                patch.object(readers, "probe", return_value=True), patch.object(readers, "ocr", return_value="/usr/bin/tesseract"), \
                patch.object(readers, "video", side_effect=lambda: (readers.video_guidance(ready_video), "/usr/bin/ffmpeg")[1]), \
                patch.object(setup.sys, "stdout", buf):
            setup.install(base, self.marker)
        out = buf.getvalue()
        self.assertNotIn("660 MB", out)
        self.assertNotIn("run setup again", out)
        self.assertIn("Offline self-tests passed.", out)

        buf2 = io.StringIO()
        with patch.object(setup, "sources", return_value=[]), patch.object(setup, "packages"), \
                patch.object(readers, "probe", return_value=True), patch.object(readers, "ocr", return_value=None), \
                patch.object(readers, "video", side_effect=lambda: (readers.video_guidance(ready_video), "/usr/bin/ffmpeg")[1]), \
                patch.object(setup.sys, "stdout", buf2):
            setup.install(base, self.marker)
        out2 = buf2.getvalue()
        self.assertNotIn("660 MB", out2)
        self.assertIn("Install Tesseract", out2)

    def test_start_offline_and_broken_reader_is_never_an_all_clear(self):
        self.marker.write_text(json.dumps({"directory": str(self.root)}), encoding="utf-8")
        with patch.object(setup.urllib.request, "build_opener", side_effect=AssertionError), \
                patch.object(readers, "probe", side_effect=[True, True, False, False]):
            readers.activate(self.marker)
            self.assertEqual(os.environ["OURDAYS_FACE_PYTHON"], str(self.root / "venv" / readers.PYTHON))
            self.assertEqual(os.environ["OURDAYS_FACE_MODELS"], str(self.root / "face"))
            self.assertEqual(os.environ["OURDAYS_PRIVACY_DIR"], str(self.root))
            readers.activate(self.marker)
            self.assertNotIn("OURDAYS_FACE_PYTHON", os.environ)
            self.assertEqual(os.environ["OURDAYS_PRIVACY_STATE"], "failed")
            self.assertEqual(PrivacyGate(self.root).exchange(self.root), "unavailable")

    def test_manual_install_keeps_legacy_paths(self):
        os.environ["OURDAYS_FACE_MODELS"] = "manual"
        with patch.object(readers, "probe", side_effect=AssertionError):
            readers.activate(self.marker)
        self.assertEqual(os.environ["OURDAYS_FACE_MODELS"], "manual")

    def test_corrupt_marker_starts_in_repair_state(self):
        self.marker.write_bytes(b"{")
        readers.activate(self.marker)
        self.assertEqual(os.environ["OURDAYS_FACE_STATE"], "failed")
        self.assertEqual(os.environ["OURDAYS_PRIVACY_STATE"], "failed")


# A stand-in for ffmpeg and ffprobe. SPEC says what the made-up build offers and what really works in it.
FAKE = """import sys, time
SPEC = {spec!r}
args = sys.argv[1:]
if SPEC.get("slow"): time.sleep(6)
if SPEC.get("broken"): sys.exit(1)
if "-version" in args: print("fake version 1")
elif "-encoders" in args:
    print(" V..... = Video")
    for name in SPEC["h264"]: print(f" V....D {{name:<20}} Made-up encoder (codec h264)")
    print(" A....D aac                  AAC (Advanced Audio Coding)")
elif "-decoders" in args:
    for name in SPEC["decoders"]: print(f" VFS..D {{name:<20}} Made-up decoder")
elif "-filters" in args:
    print("  T.. = Timeline support")
    for name in SPEC["filters"]: print(f" .S. {{name:<17}} V->V       Made-up filter.")
elif "-c:v" in args or "-c:a" in args:
    if args[args.index("-c:v" if "-c:v" in args else "-c:a") + 1] not in SPEC["works"]: sys.exit(1)
    with open(args[-1], "wb") as out: out.write(b"clip")
elif "null" in args and SPEC.get("unreadable"): sys.exit(1)
"""
FULL = {"h264": ["h264_nvenc", "libx264", "libx264rgb"], "works": ["libx264", "aac"],
        "decoders": ["h264", "hevc"], "filters": ["zscale", "tonemap"]}


class VideoToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for patcher in (patch.dict(os.environ, {"PATH": str(self.root / "path")}), patch.object(tools, "USUAL", ()),
                        patch.object(tools, "SUFFIX", ".cmd" if os.name == "nt" else ""),
                        patch.dict(tools._known, clear=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("OURDAYS_FFMPEG", None)

    def program(self, folder, name="ffmpeg", **spec):
        folder = self.root / folder
        folder.mkdir(parents=True, exist_ok=True)
        script = folder / f"{name}.py"
        script.write_text(FAKE.format(spec={**FULL, **spec}), encoding="utf-8")
        path = folder / (name + tools.SUFFIX)
        line = f'"{sys.executable}" -I -S "{script}"'
        path.write_text(f"@{line} %*\n" if os.name == "nt" else f'#!/bin/sh\nexec {line} "$@"\n', encoding="utf-8")
        path.chmod(0o700)
        return str(path)

    def pair(self, folder, **spec):
        return self.program(folder, **spec), self.program(folder, "ffprobe")

    def same(self, found, expected):
        self.assertEqual([p and os.path.normcase(p) for p in found], [p and os.path.normcase(p) for p in expected])

    def said(self, action):
        out = io.StringIO()
        with patch.object(sys, "stdout", out):
            result = action()
        return result, out.getvalue()

    def test_pair_is_found_in_order_recorded_path_usual(self):
        self.same(tools.find(), (None, None))
        usual = self.pair("usual")
        with patch.object(tools, "USUAL", (str(self.root / "usual"),)):
            self.same(tools.find(), usual)
            on_path = self.pair("path")
            self.same(tools.find(), on_path)
            recorded = self.pair("recorded")
            os.environ["OURDAYS_FFMPEG"] = recorded[0]
            self.same(tools.find(), recorded)
            # ffprobe comes from elsewhere only when there is none beside ffmpeg.
            Path(recorded[1]).unlink()
            self.same(tools.find(), (recorded[0], on_path[1]))
            # A recorded program that is gone does not hide the others.
            Path(recorded[0]).unlink()
            self.same(tools.find(), on_path)

    def test_highlights_and_music_use_the_same_pair(self):
        from hosting import highlight_video, music
        pair = self.pair("usual")
        with patch.object(tools, "USUAL", (str(self.root / "usual"),)):
            self.same([highlight_video.ffmpeg_path(), music._binary("ffmpeg"), music._binary("ffprobe")], (pair[0], *pair))

    @unittest.skipIf(os.name == "nt", "Homebrew and its links are on Mac and Linux")
    def test_homebrew_upgrade_keeps_an_old_marker_and_a_new_one_working(self):
        self.pair("brew/Cellar/ffmpeg/8.0/bin")
        opt, linked = self.root / "brew/opt/ffmpeg", self.root / "path"
        opt.parent.mkdir()
        opt.symlink_to(self.root / "brew/Cellar/ffmpeg/8.0")
        linked.mkdir()
        for name in ("ffmpeg", "ffprobe"):
            (linked / name).symlink_to(opt / "bin" / name)
        # Setup records the lasting link and not the folder of one version.
        path, _ = self.said(readers.video)
        self.assertEqual(path, str(linked / "ffmpeg"))
        # The upgrade removes 8.0. A marker of an earlier release names it.
        self.pair("brew/Cellar/ffmpeg/9.0/bin")
        for old in (self.root / "brew/Cellar/ffmpeg/8.0/bin").iterdir():
            old.unlink()
        opt.unlink()
        opt.symlink_to(self.root / "brew/Cellar/ffmpeg/9.0")
        marker = self.root / "marker.json"
        marker.write_text(json.dumps({"directory": str(self.root), "ocr": None,
                                      "ffmpeg": str(self.root / "brew/Cellar/ffmpeg/8.0/bin/ffmpeg")}), encoding="utf-8")
        os.environ["PATH"] = ""
        with patch.object(readers, "probe", return_value=True):
            self.said(lambda: readers.activate(marker))
        self.assertEqual(tools.find(), (str(opt / "bin/ffmpeg"), str(opt / "bin/ffprobe")))

    def test_full_build_is_ready_and_lists_its_encoders(self):
        pair = self.pair("path")
        result = tools.check(*pair)
        self.assertEqual(result, dict(state="ready", missing=[], ffmpeg=pair[0], ffprobe=pair[1],
                                      h264Encoders=["libx264", "h264_nvenc"], h264Works=["libx264"], old=[], joins=None))
        path, text = self.said(readers.video)
        self.same([path], [pair[0]])
        self.assertIn("ffmpeg is ready / Відео: ffmpeg готовий", text.replace(".", ""))
        self.assertNotIn("brew install", text)

    def test_missing_parts_are_named(self):
        for spec, state, missing in (
                (dict(filters=["tonemap"]), "no-hdr", ["zscale"]),
                (dict(filters=[]), "no-hdr", ["zscale", "tonemap"]),
                (dict(works=["aac"]), "missing", ["h264-encode"]),
                (dict(h264=[], decoders=["hevc"]), "missing", ["h264-decode", "h264-encode"]),
                (dict(works=["libx264"], decoders=["h264"]), "missing", ["hevc-decode", "aac-encode"]),
                (dict(unreadable=True), "missing", ["h264-decode"])):
            with self.subTest(spec=spec):
                result = tools.check(*self.pair("path", **spec))
                self.assertEqual((result["state"], result["missing"]), (state, missing))
                path, text = self.said(readers.video)
                self.assertTrue(path)
                for part in missing:
                    for words in readers.PARTS[part]:
                        self.assertIn(words, text)
                for command in ("brew install ffmpeg-full", "sudo apt install ffmpeg", "winget install Gyan.FFmpeg"):
                    self.assertIn(command, text)

    def test_other_h264_encoder_is_not_refused_but_highlights_are_explained(self):
        result = tools.check(*self.pair("path", h264=["libopenh264"], works=["libopenh264", "aac"]))
        self.assertEqual((result["state"], result["h264Works"]), ("ready", ["libopenh264"]))
        self.assertIn("needs the libx264 encoder", self.said(readers.video)[1])

    def test_absent_broken_and_slow_programs(self):
        path, text = self.said(readers.video)
        self.assertIsNone(path)
        self.assertIn("not found", text)
        self.assertEqual(tools.check(None, None)["missing"], ["ffmpeg", "ffprobe"])
        _, probe = self.pair("path", broken=True)
        path, text = self.said(readers.video)
        self.assertIsNone(path)
        self.assertIn("does not run", text)
        self.program("path", "ffprobe", broken=True)
        self.assertEqual(tools.check(self.program("path"), probe)["missing"], ["ffprobe"])
        started = tools.time.monotonic()
        with patch.object(tools, "TIMEOUT", 0.5):
            result = tools.check(self.program("path", slow=True), None)
        self.assertEqual((result["state"], result["missing"]), ("missing", ["ffmpeg", "ffprobe"]))
        self.assertLess(tools.time.monotonic() - started, 5)

    def test_setup_prefers_the_more_capable_build(self):
        # Homebrew's plain ffmpeg is on PATH without the HDR filters. ffmpeg-full is installed but kept off PATH.
        self.pair("path", filters=["tonemap"])
        full = self.pair("full")
        with patch.object(tools, "USUAL", (str(self.root / "full"),)):
            self.same([self.said(readers.video)[0]], [full[0]])

    def test_status_is_kept_until_a_program_changes_or_a_failure_is_old(self):
        self.pair("path")
        with patch.object(tools, "check", wraps=tools.check) as check:
            first = tools.status()
            first["missing"].append("changed by a caller")
            self.assertEqual(tools.status()["missing"], [])
            self.assertEqual(check.call_count, 1)
            self.program("path", works=["aac"])
            (self.root / "path" / ("ffmpeg" + tools.SUFFIX)).touch()
            os.utime(self.root / "path" / ("ffmpeg" + tools.SUFFIX), (1, 1))
            self.assertEqual(tools.status()["state"], "missing")
            self.assertEqual(tools.status()["state"], "missing")
            self.assertEqual(check.call_count, 2)
            tools._known["at"] -= tools.RETRY + 1
            tools.status()
            self.assertEqual(check.call_count, 3)

    def test_setup_finishes_and_records_with_and_without_ffmpeg(self):
        def install(marker):
            with patch.object(setup, "sources", return_value=[]), patch.object(setup, "packages"), \
                    patch.object(setup.venv.EnvBuilder, "create"), patch.object(readers, "probe", return_value=True), \
                    patch.object(readers, "ocr", return_value=None):
                self.said(lambda: setup.install(self.root / "models", marker, workers_only=True))
            return json.loads(marker.read_bytes())["ffmpeg"]
        self.assertIsNone(install(self.root / "without.json"))
        pair = self.pair("path")
        self.same([install(self.root / "with.json")], [pair[0]])


class RealVideoToolsTests(unittest.TestCase):
    def test_real_ffmpeg_when_available(self):
        ffmpeg, ffprobe = tools.find()
        if not (ffmpeg and ffprobe):
            # CI installs ffmpeg on one job and sets this flag there, so this check cannot be skipped by accident.
            if os.environ.get("OURDAYS_REQUIRE_FFMPEG") == "1":
                self.fail("OURDAYS_REQUIRE_FFMPEG is set but ffmpeg or ffprobe is missing")
            self.skipTest("needs ffmpeg and ffprobe")
        result = tools.check(ffmpeg, ffprobe)
        if os.environ.get("OURDAYS_REQUIRE_FFMPEG") == "1":
            # Ubuntu's build has everything.
            self.assertEqual((result["state"], result["missing"]), ("ready", []), result)
            self.assertIn("libx264", result["h264Works"])
            self.assertEqual((result["old"], result["joins"]), ([ending for endings, *_ in tools.OLD for ending in endings], "bwdif"))
        else:
            self.assertNotIn("ffmpeg", result["missing"])


class _FakeArray:
    """Minimal IEEE-754 float/int tensor double so CI runs without NumPy installed."""

    def __init__(self, data, shape, raw_bytes=None):
        self.data = list(data)
        self.shape = tuple(shape)
        self._raw = raw_bytes

    @property
    def ndim(self):
        return len(self.shape)

    @property
    def T(self):
        rows, cols = self.shape
        return _FakeArray([self.data[r * cols + c] for c in range(cols) for r in range(rows)], (cols, rows))

    def astype(self, dtype, copy=False):
        if dtype in ("<f4", "float32", _FakeNumpy.float32):
            packed = struct.pack(f"<{len(self.data)}f", *(float(x) for x in self.data))
            return _FakeArray(struct.unpack(f"<{len(self.data)}f", packed), self.shape, packed)
        return _FakeArray([float(x) for x in self.data], self.shape)

    def tobytes(self):
        if self._raw is not None:
            return self._raw
        return struct.pack(f"<{len(self.data)}f", *(float(x) for x in self.data))

    def reshape(self, *dims):
        shape = dims[0] if len(dims) == 1 and isinstance(dims[0], tuple) else dims
        return _FakeArray(self.data, shape)

    def transpose(self, *axes):
        h, w, c = self.shape
        dims = (h, w, c)
        out_shape = tuple(dims[a] for a in axes)
        out = [0.0] * len(self.data)
        for i in range(h):
            for j in range(w):
                for k in range(c):
                    src = (i, j, k)
                    d0, d1, d2 = src[axes[0]], src[axes[1]], src[axes[2]]
                    out[(d0 * out_shape[1] + d1) * out_shape[2] + d2] = self.data[(i * w + j) * c + k]
        return _FakeArray(out, out_shape)

    def __len__(self):
        return self.shape[0]

    def __iter__(self):
        for idx in range(self.shape[0]):
            yield self[idx]

    def __getitem__(self, key):
        if key is None:
            return _FakeArray(self.data, (1, *self.shape))
        if isinstance(key, tuple):
            batch, sl = key
            _, rows, cols = self.shape
            base = batch * rows * cols
            picked = [self.data[base + r * cols:base + (r + 1) * cols] for r in range(rows)][sl]
            return _FakeArray([x for row in picked for x in row], (len(picked), cols))
        if isinstance(key, int):
            idx = key if key >= 0 else self.shape[0] + key
            if self.ndim == 1:
                return self.data[idx]
            stride = math.prod(self.shape[1:])
            return _FakeArray(self.data[idx * stride:(idx + 1) * stride], self.shape[1:])
        if isinstance(key, slice):
            if self.ndim == 1:
                sub = self.data[key]
                return _FakeArray(sub, (len(sub),))
            stride = math.prod(self.shape[1:])
            indices = range(*key.indices(self.shape[0]))
            sub = [x for i in indices for x in self.data[i * stride:(i + 1) * stride]]
            return _FakeArray(sub, (len(indices), *self.shape[1:]))
        raise TypeError(key)

    def _binop(self, other, op):
        if isinstance(other, _FakeArray):
            if other.shape == self.shape:
                return _FakeArray([op(a, b) for a, b in zip(self.data, other.data)], self.shape)
            width = other.shape[0]
            return _FakeArray([op(self.data[i], other.data[i % width]) for i in range(len(self.data))], self.shape)
        return _FakeArray([op(a, other) for a in self.data], self.shape)

    def __add__(self, other):
        return self._binop(other, lambda a, b: a + b)

    def __sub__(self, other):
        return self._binop(other, lambda a, b: a - b)

    def __mul__(self, other):
        return self._binop(other, lambda a, b: a * b)

    def __rmul__(self, other):
        return self._binop(other, lambda a, b: other * a)

    def __truediv__(self, other):
        return self._binop(other, lambda a, b: a / b)

    def __itruediv__(self, other):
        res = self / other
        self.data = res.data
        self._raw = None
        return self

    def __lt__(self, other):
        return self._binop(other, lambda a, b: a < b)

    def __gt__(self, other):
        return self._binop(other, lambda a, b: a > b)

    def __matmul__(self, other):
        dim, cols = other.shape
        return _FakeArray(
            [sum(self.data[i] * other.data[i * cols + j] for i in range(dim)) for j in range(cols)],
            (cols,),
        )

    def sum(self):
        return float(sum(self.data))

    def max(self, axis=None):
        if axis is None:
            return max(self.data)
        rows, cols = self.shape
        return _FakeArray([max(self.data[r * cols:(r + 1) * cols]) for r in range(rows)], (rows,))

    def all(self):
        return all(bool(x) for x in self.data)

    def any(self):
        return any(bool(x) for x in self.data)


def _l2_norm(values):
    if any(math.isnan(x) for x in values):
        return float("nan")
    if any(math.isinf(x) for x in values):
        return float("inf")
    return math.sqrt(sum(x * x for x in values))


class _FakeLinalg:
    @staticmethod
    def norm(arr, axis=None):
        if axis is None:
            return _l2_norm(arr.data)
        rows, cols = arr.shape
        return _FakeArray([_l2_norm(arr.data[r * cols:(r + 1) * cols]) for r in range(rows)], (rows,))


class _FakeNumpy:
    int64 = "int64"
    float32 = "float32"
    float64 = "float64"
    uint8 = "uint8"
    linalg = _FakeLinalg

    @staticmethod
    def array(seq, dtype=None):
        return _FakeNumpy.asarray(seq, dtype=dtype)

    @staticmethod
    def asarray(seq, dtype=None):
        if isinstance(seq, _FakeArray):
            return seq.astype(dtype) if dtype == _FakeNumpy.float32 else seq
        rows = list(seq)
        if rows and isinstance(rows[0], (list, tuple, _FakeArray)):
            first = list(rows[0])
            arr = _FakeArray([x for r in rows for x in list(r)], (len(rows), len(first)))
        else:
            arr = _FakeArray(rows, (len(rows),))
        return arr.astype(dtype) if dtype == _FakeNumpy.float32 else arr

    @staticmethod
    def ones_like(arr):
        return _FakeArray([1] * len(arr.data), arr.shape)

    @staticmethod
    def full(shape, fill_value, dtype=None):
        # Keep synthetic self-test images tiny in pure Python while preserving pixel values.
        dims = (2, 2, shape[2]) if len(shape) == 3 else tuple(shape)
        return _FakeArray([fill_value] * math.prod(dims), dims)

    @staticmethod
    def frombuffer(buf, dtype=None):
        raw = bytes(buf)
        if dtype == "<f4":
            count = len(raw) // 4
            return _FakeArray(struct.unpack(f"<{count}f", raw), (count,), raw)
        return _FakeArray(list(raw), (len(raw),))

    @staticmethod
    def stack(rows):
        items = list(rows)
        return _FakeArray([x for r in items for x in r.data], (len(items), *items[0].shape))

    @staticmethod
    def isfinite(arr):
        return _FakeArray([math.isfinite(x) for x in arr.data], arr.shape)

    @staticmethod
    def abs(arr):
        return _FakeArray([abs(x) for x in arr.data], arr.shape)

    @staticmethod
    def all(arr):
        return arr.all()

    @staticmethod
    def allclose(left, right, rtol=1e-5, atol=1e-8):
        if isinstance(left, _FakeArray):
            return all(abs(x - right) <= atol + rtol * abs(right) for x in left.data)
        return abs(left - right) <= atol + rtol * abs(right)

    @staticmethod
    def exp(arr):
        return _FakeArray([math.exp(x) for x in arr.data], arr.shape)

    @staticmethod
    def minimum(left, right):
        return min(float(left), float(right))


def _prompt_vector(label_bytes):
    blocks = b"".join(hashlib.sha256(label_bytes + i.to_bytes(2, "little")).digest() for i in range(16))
    return [((b - 127.5) / 64.0) * 2.5 for b in blocks[:worker.PROMPT_EMBEDDING_DIM]]


class PrecomputedPromptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        old_env = patch.dict(os.environ, ORT_DISABLE_TELEMETRY="1")
        old_env.start()
        self.addCleanup(old_env.stop)

    def _stage_models(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        pkg = self.root / "fake_nudenet"
        pkg.mkdir(exist_ok=True)

        def write_pin(area, name):
            payload = f"synthetic-{name}".encode("utf-8")
            (area / name).write_bytes(payload)
            return (name, len(payload), hashlib.sha256(payload).hexdigest())

        clip = tuple(write_pin(folder, row[0]) for row in worker.CLIP_FILES)
        region = write_pin(pkg, worker.REGION_FILE[0])
        spec = SimpleNamespace(origin=str(pkg / "__init__.py"))
        return clip, region, spec

    def _runtime_modules(self, np_mod, *, vector_override=None):
        sessions_opened = []
        labels = sorted(worker.EXPOSED) + ["FACE_FEMALE", "BELLY_EXPOSED"]

        class FakeTokenizer:
            @classmethod
            def from_file(cls, path):
                if not Path(path).is_file():
                    raise FileNotFoundError(path)
                return cls()

            @staticmethod
            def encode(text):
                return SimpleNamespace(ids=[101, *text.encode("utf-8"), 102])

        class FakeSessionOptions:
            intra_op_num_threads = 0
            inter_op_num_threads = 0

        class FakeSession:
            def __init__(self, path, options, providers):
                self.path = Path(path)
                sessions_opened.append(self.path.name)
                if providers != ["CPUExecutionProvider"]:
                    raise AssertionError(providers)
                if options.intra_op_num_threads != 1 or options.inter_op_num_threads != 1:
                    raise AssertionError("expected single-threaded ORT session")

            def get_inputs(self):
                if self.path.name == "text_model.onnx":
                    return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]
                if self.path.name == "vision_model.onnx":
                    return [SimpleNamespace(name="pixel_values")]
                return [SimpleNamespace(name="images")]

            def run(self, _, feed):
                if self.path.name == "text_model.onnx":
                    raw_ids = [int(x) for x in list(feed["input_ids"][0])]
                    text = bytes(raw_ids[1:-1])
                    vec = vector_override(text) if vector_override else _prompt_vector(text)
                    return [np_mod.asarray([vec], np_mod.float32)]
                if self.path.name == "vision_model.onnx":
                    sample = float(feed["pixel_values"][0][0][0][0])
                    bg = _prompt_vector(b"a plain solid color")
                    if sample > 1.3:
                        fg = _prompt_vector(b"an erotic photo")
                        mixed = [a + 0.05 * ((i % 5) - 2) for i, a in enumerate(fg)]
                    elif 0.35 < sample < 0.5:
                        mixed = _prompt_vector(b"a photo of a dog")
                    elif 0.1 < sample < 0.3:
                        mixed = _prompt_vector(b"a photo of a cat")
                    elif sample > 0.5:
                        fg = _prompt_vector(b"a photograph of a passport")
                        mixed = [a + 0.9 * b for a, b in zip(fg, bg)]
                    elif sample < -0.5:
                        fg = _prompt_vector(b"a mobile phone screenshot")
                        mixed = [a + 0.9 * b for a, b in zip(fg, bg)]
                    else:
                        fg = _prompt_vector(b"a solid color")
                        mixed = [a + 0.9 * b for a, b in zip(fg, bg)]
                    return [np_mod.asarray([mixed], np_mod.float32)]
                rows = [[0.01, 0.01] for _ in range(4 + len(labels))]
                if np_mod is _FakeNumpy:
                    flat = [x for r in rows for x in r]
                    return [_FakeArray(flat, (1, 4 + len(labels), 2))]
                return [np_mod.asarray([rows], np_mod.float32)]

        fake_ort = SimpleNamespace(
            SessionOptions=FakeSessionOptions,
            InferenceSession=FakeSession,
            disable_telemetry_events=lambda: None,
        )
        fake_tokenizers = SimpleNamespace(Tokenizer=FakeTokenizer)

        class FakeCV2:
            IMREAD_COLOR = 1
            INTER_AREA = 3
            COLOR_BGR2RGB = 4

            @staticmethod
            def setNumThreads(n):
                pass

            @staticmethod
            def imencode(ext, img):
                return True, SimpleNamespace(tobytes=lambda: b"synthetic-gray")

            @staticmethod
            def imdecode(buf, mode):
                raw = bytes(buf.data if isinstance(buf, _FakeArray) else buf)
                if not raw.startswith(b"synthetic-"):
                    return None
                level = {
                    "synthetic-dog": 152,
                    "synthetic-cat": 137,
                    "synthetic-hold": 245,
                    "synthetic-doc": 200,
                    "synthetic-screen": 40,
                }.get(raw.decode("ascii"), 128)
                if np_mod is _FakeNumpy:
                    return _FakeArray([level] * 12, (2, 2, 3))
                return np_mod.full((2, 2, 3), level, dtype=np_mod.uint8)

            @staticmethod
            def resize(img, size, interpolation=0):
                return img

            @staticmethod
            def cvtColor(img, code):
                return img

        fake_nn_inner = SimpleNamespace(__labels=labels, _read_image=lambda img, size: (img,))
        fake_nudenet = SimpleNamespace(nudenet=fake_nn_inner)
        modules = {
            "numpy": np_mod,
            "cv2": FakeCV2,
            "onnxruntime": fake_ort,
            "tokenizers": fake_tokenizers,
            "nudenet": fake_nudenet,
            "nudenet.nudenet": fake_nn_inner,
        }
        return modules, sessions_opened

    def _numpy_backends(self):
        backends = [("fake_numpy", _FakeNumpy)]
        try:
            import numpy as real_np
        except ImportError:
            pass
        else:
            backends.append(("real_numpy", real_np))
        return backends

    def test_precompute_and_verify_prompts_round_trip_and_tamper_rejection(self):
        raw_dir = self.root / "raw"
        clip, region, spec = self._stage_models(raw_dir)
        modules, _ = self._runtime_modules(_FakeNumpy)
        dest = self.root / "out" / "prompts.f32"
        with patch.dict(sys.modules, modules), \
                patch("importlib.util.find_spec", return_value=spec), \
                patch("importlib.metadata.version", return_value="3.4.2"), \
                patch.object(worker, "CLIP_FILES", clip), \
                patch.object(worker, "REGION_FILE", region):
            worker.precompute_prompts(raw_dir, dest)
            self.assertTrue(dest.is_file())
            raw = worker.verify_prompts_file(dest)
            self.assertEqual(len(raw), worker.PROMPTS_SIZE)
            self.assertEqual(len(raw), 32 + len(worker.UNIQUE_PROMPTS) * 512 * 4)
            self.assertEqual(raw[:8], b"ODCLIP01")

            # Missing file or directory rejected.
            with self.assertRaisesRegex(ValueError, "prompt cache"):
                worker.verify_prompts_file(self.root / "missing.f32")
            with self.assertRaisesRegex(ValueError, "prompt cache"):
                worker.verify_prompts_file(self.root / "out")

            # Wrong byte sizes (truncated and extended) rejected.
            short = self.root / "short.f32"
            short.write_bytes(raw[:-4])
            if os.name != "nt":
                os.chmod(short, 0o600)
            with self.assertRaisesRegex(ValueError, "prompt cache"):
                worker.verify_prompts_file(short)
            long_file = self.root / "long.f32"
            long_file.write_bytes(raw + b"\0\0\0\0")
            if os.name != "nt":
                os.chmod(long_file, 0o600)
            with self.assertRaisesRegex(ValueError, "prompt cache"):
                worker.verify_prompts_file(long_file)

            # Tampered magic or schema header rejected.
            bad_header = self.root / "bad_header.f32"
            bad_header.write_bytes(b"ODCLIP02" + raw[8:])
            if os.name != "nt":
                os.chmod(bad_header, 0o600)
            with self.assertRaisesRegex(ValueError, "header mismatch"):
                worker.verify_prompts_file(bad_header)

            # CLIP_REVISION or prompt list change invalidates cached header.
            with patch.object(worker, "CLIP_REVISION", "0" * 40):
                with self.assertRaisesRegex(ValueError, "header mismatch"):
                    worker.verify_prompts_file(dest)
            altered = (*worker.UNIQUE_PROMPTS[:-1], "an altered fictional prompt")
            with patch.object(worker, "UNIQUE_PROMPTS", altered):
                with self.assertRaisesRegex(ValueError, "header mismatch"):
                    worker.verify_prompts_file(dest)

            # POSIX symlinks, group/world-writable modes and wrong owner uid rejected.
            if os.name != "nt":
                self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
                link = self.root / "link.f32"
                link.symlink_to(dest)
                with self.assertRaisesRegex(ValueError, "prompt cache"):
                    worker.verify_prompts_file(link)
                with self.assertRaisesRegex(ValueError, "prompt cache"):
                    worker.precompute_prompts(raw_dir, link)

                writable = self.root / "writable.f32"
                writable.write_bytes(raw)
                for bad_mode in (0o664, 0o646, 0o666):
                    os.chmod(writable, bad_mode)
                    with self.assertRaisesRegex(ValueError, "prompt cache"):
                        worker.verify_prompts_file(writable)
                os.chmod(writable, 0o600)
                worker.verify_prompts_file(writable)
                with patch.object(worker.os, "getuid", return_value=os.getuid() + 1):
                    with self.assertRaisesRegex(ValueError, "prompt cache"):
                        worker.verify_prompts_file(writable)

    def test_non_finite_and_unnormalized_vectors_rejected(self):
        raw_dir = self.root / "raw"
        clip, region, spec = self._stage_models(raw_dir)
        for bad_label, bad_vec in (
            ("nan", [float("nan")] + [0.0] * 511),
            ("inf", [float("inf")] + [0.0] * 511),
            ("zero", [0.0] * 512),
        ):
            with self.subTest(precompute=bad_label):
                modules, _ = self._runtime_modules(_FakeNumpy, vector_override=lambda _, v=bad_vec: v)
                with patch.dict(sys.modules, modules), \
                        patch("importlib.util.find_spec", return_value=spec), \
                        patch("importlib.metadata.version", return_value="3.4.2"), \
                        patch.object(worker, "CLIP_FILES", clip), \
                        patch.object(worker, "REGION_FILE", region):
                    out = self.root / f"{bad_label}.f32"
                    with self.assertRaises(ValueError):
                        worker.precompute_prompts(raw_dir, out)
                    self.assertFalse(out.exists())

        # Corrupting floats inside a valid header+size cache is rejected by Detector.
        slim = self.root / "slim"
        slim.mkdir()
        (slim / "vision_model.onnx").write_bytes((raw_dir / "vision_model.onnx").read_bytes())
        modules, _ = self._runtime_modules(_FakeNumpy)
        with patch.dict(sys.modules, modules), \
                patch("importlib.util.find_spec", return_value=spec), \
                patch("importlib.metadata.version", return_value="3.4.2"), \
                patch.object(worker, "CLIP_FILES", clip), \
                patch.object(worker, "REGION_FILE", region):
            cache = slim / "prompts.f32"
            worker.precompute_prompts(raw_dir, cache)
            good = cache.read_bytes()
            for name, replacement in (
                ("nan", struct.pack("<f", float("nan")) * 512),
                ("inf", struct.pack("<f", float("inf")) + struct.pack("<f", 0.0) * 511),
                ("zero_norm", struct.pack("<f", 0.0) * 512),
                ("scaled_norm", struct.pack("<f", 0.5) + struct.pack("<f", 0.0) * 511),
            ):
                with self.subTest(load=name):
                    cache.write_bytes(good[:32] + replacement + good[32 + 512 * 4:])
                    if os.name != "nt":
                        os.chmod(cache, 0o600)
                    with self.assertRaises(ValueError):
                        worker.Detector(slim)

    def test_detector_slim_layout_matches_text_model_fallback_without_tokenizers(self):
        for backend_name, np_mod in self._numpy_backends():
            with self.subTest(backend=backend_name):
                base = self.root / backend_name
                raw_dir = base / "raw"
                slim_dir = base / "slim"
                slim_dir.mkdir(parents=True)
                clip, region, spec = self._stage_models(raw_dir)
                (slim_dir / "vision_model.onnx").write_bytes((raw_dir / "vision_model.onnx").read_bytes())

                modules, opened = self._runtime_modules(np_mod)
                with patch.dict(sys.modules, modules), \
                        patch("importlib.util.find_spec", return_value=spec), \
                        patch("importlib.metadata.version", return_value="3.4.2"), \
                        patch.object(worker, "CLIP_FILES", clip), \
                        patch.object(worker, "REGION_FILE", region):
                    worker.precompute_prompts(raw_dir, slim_dir / "prompts.f32")
                    fallback = worker.Detector(raw_dir)

                # Block tokenizers import completely and ensure text_model.onnx is absent.
                slim_modules, slim_opened = self._runtime_modules(np_mod)
                slim_modules["tokenizers"] = None
                self.assertFalse((slim_dir / "text_model.onnx").exists())
                self.assertFalse((slim_dir / "tokenizer.json").exists())

                with patch.dict(sys.modules, slim_modules), \
                        patch("importlib.util.find_spec", return_value=spec), \
                        patch("importlib.metadata.version", return_value="3.4.2"), \
                        patch.object(worker, "CLIP_FILES", clip), \
                        patch.object(worker, "REGION_FILE", region):
                    self.assertEqual(worker.verify_models(slim_dir), Path(spec.origin).parent / region[0])
                    slim = worker.Detector(slim_dir)
                    self.assertEqual(slim_opened, ["vision_model.onnx", "320n.onnx"])
                    self.assertIn("text_model.onnx", opened)
                    expected_tables = {"prompts.f32", *(n for n, _ in worker.OPTIONAL_TABLES)}
                    self.assertTrue(expected_tables.issubset({p.name for p in slim_dir.iterdir()}))

                    for sample, expected_verdict in (
                        (b"synthetic-gray", "clear"),
                        (b"synthetic-doc", "document"),
                        (b"synthetic-screen", "screenshot"),
                        (b"synthetic-hold", "hold"),
                    ):
                        slim_scene, raw_scene = {}, {}
                        slim_scores = slim.score(sample, scene=slim_scene)
                        raw_scores = fallback.score(sample, scene=raw_scene)
                        self.assertEqual(slim.classify(sample), expected_verdict)
                        self.assertEqual(raw_scores.keys(), slim_scores.keys())
                        self.assertEqual(set(slim_scene), {"outdoor", "sceneV3", "bare", "bareSmall"})
                        for key in raw_scores:
                            self.assertAlmostEqual(slim_scores[key], raw_scores[key], places=6)
                        for key in slim_scene:
                            self.assertAlmostEqual(slim_scene[key], raw_scene[key], places=6)

                    from hosting import screening
                    # The scoped model fixtures use their own verified digest.
                    self.enterContext(patch.object(screening, "MODELS", [region[2], worker.CLIP_REVISION]))
                    for sample in (b"synthetic-dog", b"synthetic-cat", b"synthetic-gray"):
                        pet = {}
                        scores = slim.score(sample, pet)
                        self.assertEqual(pet["candidate"], sample != b"synthetic-gray")
                        self.assertEqual(slim.score(sample), scores)
                        request = bytes(range(16))
                        raw = (worker.response(request, scores, pet)+"\n").encode()
                        self.assertEqual(screening.decode(raw, request), scores)
                        _, data = screening.decode(raw, request, include_pet=True)
                        self.assertEqual(len(data[1]), 512)
                        for bad in (dict(pet, vector="abcd"), dict(pet, candidate=1)):
                            with self.assertRaises(ValueError):
                                screening.decode((worker.response(request, scores, bad)+"\n").encode(), request)

                    # CLI --verify and --self-test succeed on slimmed directory without tokenizers.
                    out = io.StringIO()
                    with patch.object(sys, "argv", ["privacy_worker.py", "--verify", str(slim_dir)]), \
                            patch.object(sys, "stdout", out):
                        self.assertEqual(worker.main(), 0)
                    self.assertIn("Verified", out.getvalue())

                    out = io.StringIO()
                    with patch.object(sys, "argv", ["privacy_worker.py", "--self-test", str(slim_dir)]), \
                            patch.object(sys, "stdout", out):
                        self.assertEqual(worker.main(), 0)
                    self.assertIn("Verified model files and synthetic checks.", out.getvalue())

                # CLI --precompute writes prompts.f32 and returns 0.
                cli_modules, _ = self._runtime_modules(np_mod)
                cli_dest = base / "cli-prompts.f32"
                out = io.StringIO()
                with patch.dict(sys.modules, cli_modules), \
                        patch("importlib.util.find_spec", return_value=spec), \
                        patch("importlib.metadata.version", return_value="3.4.2"), \
                        patch.object(worker, "CLIP_FILES", clip), \
                        patch.object(worker, "REGION_FILE", region), \
                        patch.object(sys, "argv", ["privacy_worker.py", "--precompute", str(cli_dest), str(raw_dir)]), \
                        patch.object(sys, "stdout", out):
                    self.assertEqual(worker.main(), 0)
                self.assertTrue(cli_dest.is_file())
                self.assertIn("Precomputed prompt vectors.", out.getvalue())

    def test_verify_models_checks_partial_and_combined_layouts(self):
        area = self.root / "models"
        clip, region, spec = self._stage_models(area)
        modules, _ = self._runtime_modules(_FakeNumpy)
        with patch.dict(sys.modules, modules), \
                patch("importlib.util.find_spec", return_value=spec), \
                patch("importlib.metadata.version", return_value="3.4.2"), \
                patch.object(worker, "CLIP_FILES", clip), \
                patch.object(worker, "REGION_FILE", region):
            worker.precompute_prompts(area, area / "prompts.f32")
            # Combined layout verifies both raw files and prompts.f32.
            worker.verify_models(area)
            (area / "prompts.f32").write_bytes(b"corrupt")
            if os.name != "nt":
                os.chmod(area / "prompts.f32", 0o600)
            with self.assertRaisesRegex(ValueError, "prompt cache"):
                worker.verify_models(area)

            # Regenerate valid prompts.f32, remove only tokenizer.json -> partial raw layout rejected.
            worker.precompute_prompts(area, area / "prompts.f32")
            (area / "tokenizer.json").unlink()
            with self.assertRaisesRegex(ValueError, "model file"):
                worker.verify_models(area)

            # Remove text_model.onnx as well -> clean slimmed layout accepted.
            (area / "text_model.onnx").unlink()
            worker.verify_models(area)

            # Corrupt vision_model.onnx in slimmed layout -> rejected.
            vision_size = (area / "vision_model.onnx").stat().st_size
            (area / "vision_model.onnx").write_bytes(b"x" * vision_size)
            with self.assertRaisesRegex(ValueError, "checksum"):
                worker.verify_models(area)

    def test_setup_install_precomputes_prompts_and_removes_staging_and_text_model(self):
        fixtures = []
        for group, name in (
            ("clip", "text_model.onnx"),
            ("clip", "vision_model.onnx"),
            ("clip", "tokenizer.json"),
            ("face", "yunet.onnx"),
        ):
            payload = f"fixture-{group}-{name}".encode("utf-8")
            digest = hashlib.sha256(payload).hexdigest()
            fixtures.append((group, name, len(payload), digest, f"https://example.invalid/{name}", payload))

        def fake_asset(cache, name, limit, digest, url, **_):
            payload = next(row[5] for row in fixtures if row[1] == name)
            target = cache / digest
            target.write_bytes(payload)
            return target

        for link_works in (True, False):
            with self.subTest(hardlink=link_works):
                base = self.root / ("install-link" if link_works else "install-copy")
                marker = self.root / f"marker-{link_works}.json"
                observed = {}

                def fake_run(cmd, **kwargs):
                    self.assertIn("--precompute", cmd)
                    idx = cmd.index("--precompute")
                    dest = Path(cmd[idx + 1])
                    stage = Path(cmd[idx + 2])
                    self.assertEqual(stage.name, ".clip-stage")
                    self.assertEqual(
                        sorted(p.name for p in stage.iterdir()),
                        ["text_model.onnx", "tokenizer.json", "vision_model.onnx"],
                    )
                    for key in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK"):
                        self.assertEqual(kwargs["env"][key], "1")
                    dest.write_bytes(worker.PROMPT_HEADER + b"\0" * (worker.PROMPTS_SIZE - 32))
                    if os.name != "nt":
                        os.chmod(dest, 0o600)
                    observed["stage"] = stage
                    return SimpleNamespace(returncode=0)

                def fake_probe(runtime_root, kind):
                    self.assertFalse((runtime_root / ".clip-stage").exists())
                    self.assertEqual(
                        sorted(p.name for p in (runtime_root / "clip").iterdir()),
                        ["prompts.f32", "vision_model.onnx"],
                    )
                    return True

                link_patch = (
                    patch.object(setup.os, "link", side_effect=OSError("cross-device"))
                    if not link_works else patch.dict(os.environ)
                )
                with link_patch, \
                        patch.object(setup, "sources", return_value=[row[:5] for row in fixtures]), \
                        patch.object(setup, "asset", side_effect=fake_asset), \
                        patch.object(setup, "packages"), \
                        patch.object(setup.venv.EnvBuilder, "create"), \
                        patch.object(setup.subprocess, "run", side_effect=fake_run), \
                        patch.object(readers, "probe", side_effect=fake_probe), \
                        patch.object(readers, "ocr", return_value=None), patch.object(readers, "video", return_value=None), patch.object(readers, "video_guidance"), \
                        patch.object(readers, "guidance"):
                    setup.install(base, marker, workers_only=True)

                runtime_dir = Path(json.loads(marker.read_text(encoding="utf-8"))["directory"])
                self.assertTrue((runtime_dir / ".complete").is_file())
                self.assertFalse(observed["stage"].exists())
                self.assertEqual(
                    sorted(p.name for p in (runtime_dir / "clip").iterdir()),
                    ["prompts.f32", "vision_model.onnx"],
                )
                self.assertTrue((runtime_dir / "face" / "yunet.onnx").is_file())
                # Downloads cache keeps all three original verified CLIP assets intact.
                for _, _, _, digest, _, payload in fixtures:
                    self.assertEqual((base / "downloads" / digest).read_bytes(), payload)

        # Failed --precompute cleans up runtime directory and preserves previous marker.
        fail_base = self.root / "install-fail"
        fail_marker = self.root / "marker-fail.json"
        fail_marker.write_bytes(b"previous")
        with patch.object(setup, "sources", return_value=[row[:5] for row in fixtures]), \
                patch.object(setup, "asset", side_effect=fake_asset), \
                patch.object(setup, "packages"), \
                patch.object(setup.venv.EnvBuilder, "create"), \
                patch.object(setup.subprocess, "run", return_value=SimpleNamespace(returncode=2)), \
                patch.object(readers, "probe", side_effect=AssertionError("probe must not run")), \
                patch.object(readers, "ocr", return_value=None), patch.object(readers, "video", return_value=None), patch.object(readers, "video_guidance"), \
                patch.object(readers, "guidance"):
            with self.assertRaisesRegex(ValueError, "precompute failed"):
                setup.install(fail_base, fail_marker, workers_only=True)
        self.assertEqual(fail_marker.read_bytes(), b"previous")
        self.assertEqual([p.name for p in fail_base.iterdir()], ["downloads"])

    def test_admin_optional_tools_accepts_slimmed_and_legacy_clip_layouts(self):
        def check(area):
            stub = SimpleNamespace(
                people=SimpleNamespace(available=lambda: False),
                store=SimpleNamespace(uploads=SimpleNamespace(screening=PrivacyGate(area))),
            )
            return Admin.optional_tools(stub)["screening"]

        slim = self.root / "admin-slim"
        py = slim / "venv" / readers.PYTHON
        py.parent.mkdir(parents=True)
        py.touch()
        (slim / "privacy_worker.py").touch()
        (slim / "clip").mkdir()
        (slim / "clip" / "vision_model.onnx").touch()
        self.assertEqual(check(slim), "incomplete")
        (slim / "clip" / "prompts.f32").touch()
        self.assertEqual(check(slim), "configured")
        (slim / "clip" / "vision_model.onnx").unlink()
        self.assertEqual(check(slim), "incomplete")

        legacy = self.root / "admin-legacy"
        py_legacy = legacy / "venv" / readers.PYTHON
        py_legacy.parent.mkdir(parents=True)
        py_legacy.touch()
        (legacy / "privacy_worker.py").touch()
        (legacy / "clip").mkdir()
        (legacy / "clip" / "vision_model.onnx").touch()
        (legacy / "clip" / "text_model.onnx").touch()
        self.assertEqual(check(legacy), "incomplete")
        (legacy / "clip" / "tokenizer.json").touch()
        self.assertEqual(check(legacy), "configured")
