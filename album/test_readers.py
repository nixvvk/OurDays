"""Fictional inputs only. The real model rehearsal is separate."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import readers
import setup_readers as setup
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
                patch.object(readers, "ocr", return_value=None), \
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

    def test_pinned_platforms_reject_unsupported_runtimes_before_download(self):
        for system,cpu,release in [("linux","x86_64",(2,28)),("linux","aarch64",(2,37)),
                                   ("win32","amd64",()),("darwin","arm64",(15,0)),("darwin","x86_64",(15,4))]:
            self.assertTrue(setup.supported(system,cpu,(3,12),release,64,False))
            self.assertFalse(setup.supported(system,cpu,(3,15),release,64,False))
            self.assertFalse(setup.supported(system,cpu,(3,12),release,32,False))
            self.assertFalse(setup.supported(system,cpu,(3,13),release,64,True))
        self.assertFalse(setup.supported("linux","x86_64",(3,12),(2,27),64,False))
        self.assertFalse(setup.supported("win32","arm64",(3,12),(),64,False))
        self.assertFalse(setup.supported("darwin","x86_64",(3,14),(15,),64,False))
        self.assertFalse(setup.supported("darwin","arm64",(3,12),(14,),64,False))
        with patch.object(setup.sys,"version_info",(3,15,0)),patch.object(setup,"download") as fetch, \
                patch.object(setup.sys,"argv",["setup_readers.py","--download-only",str(self.root)]):
            with self.assertRaisesRegex(SystemExit,"Use Python 3.12.*--manual-readers"):
                setup.main()
            fetch.assert_not_called()

    def test_pip_uses_hashes_and_local_cache(self):
        with patch.object(subprocess, "run") as run:
            setup.packages("python", setup.LOCK, self.root)
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertIn("--only-binary=:all:", call.args[0])
                self.assertIn("--require-hashes", call.args[0])
            self.assertIn("--no-index", run.call_args.args[0])

    def test_reader_cache_can_be_prepared_without_activation_then_used_without_network(self):
        with patch.object(setup,"sources",return_value=[]), patch.object(subprocess,"run") as run, \
                patch.object(setup,"notice") as notice:
            setup.download(self.root)
            notice.assert_called_once()
            self.assertFalse(self.marker.exists())
            self.assertEqual(run.call_count,2)
            for call in run.call_args_list:
                self.assertIn("download",call.args[0])
                self.assertIn("--require-hashes",call.args[0])
                self.assertNotIn("install",call.args[0])
            run.reset_mock()
            run.side_effect = subprocess.CalledProcessError(1,"fixture")
            with self.assertRaises(subprocess.CalledProcessError):
                setup.packages("python",setup.LOCK,self.root,offline=True)
            run.assert_called_once()
            self.assertIn("--no-index",run.call_args.args[0])
            self.assertNotIn("download",run.call_args.args[0])
        data = b"fictional"
        digest = hashlib.sha256(data).hexdigest()
        with patch.object(setup.urllib.request,"build_opener",side_effect=AssertionError):
            for fixture in (None,b"broken",data):
                if fixture is not None:
                    (self.root/digest).write_bytes(fixture)
                args = (self.root,"example",len(data),digest,"https://example.invalid/")
                if fixture != data:
                    with self.assertRaisesRegex(ValueError,"offline"):
                        setup.asset(*args,offline=True)
                else:
                    self.assertEqual(setup.asset(*args,offline=True).read_bytes(),data)

    def test_failed_probe_preserves_previous_configuration(self):
        self.marker.write_bytes(b"existing")
        with patch.object(setup, "sources", return_value=[]), patch.object(setup, "packages"), \
                patch.object(setup.venv.EnvBuilder, "create"), patch.object(readers, "probe", return_value=False), \
                patch.object(readers, "ocr", return_value=None), patch.object(readers, "guidance") as guide:
            with self.assertRaisesRegex(ValueError, "self-test"):
                setup.install(self.root / "models", self.marker)
            guide.assert_called_once()
        self.assertEqual(self.marker.read_bytes(), b"existing")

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
