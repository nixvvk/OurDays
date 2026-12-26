"""Which computers the pinned readers support, reader files prepared for a later installation, and the certificates of
the downloads. No network."""
import hashlib,json,os,ssl,subprocess,sys,tempfile,unittest,urllib.error
from pathlib import Path
from unittest.mock import Mock, patch
import python_version
import setup_readers as setup


class SetupPlatformTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_only_computers_with_every_pinned_package_are_accepted(self):
        for system, cpu, release in [("linux", "x86_64", (2, 28)), ("linux", "aarch64", (2, 41)), ("win32", "amd64", ()),
                                     ("darwin", "arm64", (15, 0)), ("darwin", "x86_64", (15, 4))]:
            with self.subTest(system=system, cpu=cpu):
                self.assertTrue(setup.supported(system, cpu, (3, 12), release, 64, False))
                self.assertFalse(setup.supported(system, cpu, (3, 15), release, 64, False), "ONNX Runtime has no wheel")
                self.assertFalse(setup.supported(system, cpu, (3, 12), release, 32, False))
                self.assertFalse(setup.supported(system, cpu, (3, 14), release, 64, True))
        self.assertTrue(setup.supported("darwin", "arm64", (3, 14), (15,), 64, False))
        for refused in [("linux", "x86_64", (3, 12), (2, 27)), ("linux", "x86_64", (3, 12), ()), ("linux", "armv7l", (3, 12), (2, 41)),
                        ("win32", "arm64", (3, 12), ()), ("darwin", "x86_64", (3, 14), (15,)), ("darwin", "arm64", (3, 12), (14, 7))]:
            self.assertFalse(setup.supported(*refused, 64, False), refused)

    def test_an_unsupported_computer_stops_before_any_download(self):
        for arguments in (["--download-only", str(self.root)], []):
            with patch.object(setup, "supported", return_value=False), patch.object(setup, "download") as fetch, \
                    patch.object(setup, "install") as install, patch.object(sys, "argv", ["setup_readers.py", *arguments]), \
                    patch.object(sys, "prefix", "/made-up/venv"):
                with self.assertRaisesRegex(SystemExit, "--manual-readers"):
                    setup.main()
                fetch.assert_not_called()
                install.assert_not_called()
        # Readers a family provides itself need none of these packages.
        with patch.object(setup, "supported", return_value=False), patch.object(setup, "install") as install, \
                patch.object(sys, "argv", ["setup_readers.py", "--manual-readers"]), patch.object(sys, "prefix", "/made-up/venv"):
            setup.main()
        install.assert_called_once()

    def refusal(self, platform="linux", argv=(), prefix="/usr", **found):
        """What a person with Python 3.15 reads, on a computer that is right otherwise."""
        listed = subprocess.CompletedProcess([], 0, stdout=found.get("listed", ""))
        with patch.object(setup.sys, "version_info", (3, 15, 0)), patch.object(setup.sys, "platform", platform), \
                patch.object(setup, "supported", side_effect=lambda system, cpu, python, *_: python in setup.PYTHONS), \
                patch.object(setup.platform, "libc_ver", return_value=("glibc", "2.41")), \
                patch.object(setup.sysconfig, "get_config_var", return_value=0), \
                patch.object(setup.sysconfig, "get_platform", return_value="win-amd64"), \
                patch.object(setup.sys, "orig_argv", ["python3", *argv]), patch.object(setup.sys, "prefix", prefix), \
                patch.object(setup.sys, "base_prefix", "/usr"), patch.object(subprocess, "run", return_value=listed), \
                patch.object(setup.shutil, "which", side_effect=lambda name: name if name in found.get("path", ()) else None):
            with self.assertRaises(ValueError) as stopped:
                setup.check_platform()
        text = str(stopped.exception)
        self.assertTrue(text.startswith("This is Python 3.15. Our Days needs 3.12, 3.13 or 3.14."), text)
        self.assertGreater(text.index("--manual-readers"), text.index("Для «Наших днів» потрібен 3.12, 3.13 або 3.14."))
        return text

    def test_a_wrong_python_version_gives_the_same_command_with_one_that_works(self):
        command = ["scripts/album-service.py", "install", "--folder", "My album"]
        self.assertIn("\n    python3.13 scripts/album-service.py install --folder 'My album'\n",
                      self.refusal(argv=command, path=("python3.12", "python3.13")))
        for listed in (" -V:3.15 *        Python 3.15 (64-bit)\n -V:3.14          Python 3.14 (64-bit)\n",
                       "Tag           Name           Managed By  Version  Alias\n3.14[-64]     Python 3.14.2  PythonCore  3.14.2\n"):
            self.assertIn('\n    py -3.14 scripts/album-service.py install --folder "My album"\n',
                          self.refusal("win32", command, listed=listed))
        # In the environment of the setup guide the environment itself has the wrong Python.
        self.assertIn("\n    python3.12 -m venv --clear /made-up/.venv\n",
                      self.refusal(argv=["setup_readers.py"], prefix="/made-up/.venv", path=("python3.12",)))

    def test_a_wrong_python_version_says_where_to_get_one_that_works(self):
        install = ["scripts/album-service.py", "install"]
        address = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-"
        self.assertIn(f"\n    {address}macos11.pkg\n    python3.14 scripts/album-service.py install\n", self.refusal("darwin", install))
        self.assertIn(f"\n    {address}amd64.exe\n    py -3.14 scripts/album-service.py install\n",
                      self.refusal("win32", install, listed=" -V:3.15 *  Python 3.15\n -V:3.14-32  Python 3.14 (32-bit)\n"))
        self.assertIn(f"\n    {address}macos11.pkg\n    python3.14 -m venv --clear /made-up/.venv\n",
                      self.refusal("darwin", ["setup_readers.py"], prefix="/made-up/.venv"))
        # On Linux without a distro package for 3.12-3.14 (such as Ubuntu 22.04 or Debian 12), point to the package manager.
        linux_fallback = self.refusal("linux")
        self.assertIn("Install one of them with your system's package manager", linux_fallback)
        self.assertNotIn("python.org", linux_fallback)
        self.assertNotIn("\n    ", linux_fallback)

    def test_linux_wrong_python_names_distro_package_only_when_offered(self):
        # Fedora 45: dnf offers python3.14
        dnf_ok = subprocess.CompletedProcess([], 0, stdout="Available packages\npython3.14.aarch64 3.14.11-1.fc45 updates\n")
        with patch.object(setup.sys, "platform", "linux"), \
                patch.object(setup.shutil, "which", side_effect=lambda name: "/usr/bin/dnf" if name == "dnf" else None), \
                patch.object(subprocess, "run", return_value=dnf_ok):
            self.assertEqual(python_version.linux_python_package(setup.PYTHONS), "sudo dnf install python3.14")
        # Ubuntu 24.04: apt-cache offers python3.12 + python3.12-venv
        apt_ok = subprocess.CompletedProcess([], 0, stdout="python3.12:\n  Candidate: 3.12.3-0ubuntu2\npython3.12-venv:\n  Candidate: 3.12.3-0ubuntu2\n")
        apt_none = subprocess.CompletedProcess([], 0, stdout="python3.14:\n  Candidate: (none)\n")
        def fake_apt(cmd, **_):
            return apt_ok if "python3.12" in cmd else apt_none
        with patch.object(setup.sys, "platform", "linux"), \
                patch.object(setup.shutil, "which", side_effect=lambda name: "/usr/bin/apt-cache" if name == "apt-cache" else None), \
                patch.object(subprocess, "run", side_effect=fake_apt):
            self.assertEqual(python_version.linux_python_package(setup.PYTHONS), "sudo apt install python3.12 python3.12-venv")
        # Ubuntu 22.04 / Debian 12: apt-cache has no 3.12-3.14 candidate
        with patch.object(setup.sys, "platform", "linux"), \
                patch.object(setup.shutil, "which", side_effect=lambda name: "/usr/bin/apt-cache" if name == "apt-cache" else None), \
                patch.object(subprocess, "run", return_value=apt_none):
            self.assertIsNone(python_version.linux_python_package(setup.PYTHONS))

    def test_python_older_than_312_in_venv_gets_clear_version_guidance(self):
        with patch.object(setup.sys, "version_info", (3, 11, 18)), patch.object(setup.sys, "platform", "linux"), \
                patch.object(setup, "supported", side_effect=lambda system, cpu, python, *_: python in setup.PYTHONS), \
                patch.object(setup.platform, "libc_ver", return_value=("glibc", "2.39")), \
                patch.object(setup.sysconfig, "get_config_var", return_value=0), \
                patch.object(setup.sys, "prefix", "/made-up/.venv"), patch.object(setup.sys, "base_prefix", "/usr"), \
                patch.object(setup.shutil, "which", side_effect=lambda name: "/usr/bin/python3.12" if name == "python3.12" else None):
            with patch.object(setup.sys, "argv", ["setup_readers.py"]):
                with self.assertRaises(SystemExit) as normal:
                    setup.main()
            self.assertIn("This is Python 3.11.", str(normal.exception))
            self.assertIn("python3.12 -m venv --clear /made-up/.venv", str(normal.exception))
            with patch.object(setup.sys, "argv", ["setup_readers.py", "--manual-readers"]):
                with self.assertRaises(SystemExit) as manual:
                    setup.main()
            self.assertIn("This is Python 3.11.", str(manual.exception))
            self.assertIn("python3.12 -m venv --clear /made-up/.venv", str(manual.exception))
            self.assertNotIn("--manual-readers", str(manual.exception))

    def test_space_check_counts_only_missing_files_and_stops_before_download(self):
        data1, data2 = b"a" * 1024, b"b" * 1024
        d1, d2 = hashlib.sha256(data1).hexdigest(), hashlib.sha256(data2).hexdigest()
        items = [
            ("clip", "text_model.onnx", 200 * setup.MIB, d1, "https://example.invalid/1"),
            ("clip", "vision_model.onnx", 300 * setup.MIB, d2, "https://example.invalid/2"),
        ]
        base = self.root / "readers"
        cache = base / "downloads"
        base.mkdir(mode=0o700)
        cache.mkdir(mode=0o700)
        # Fresh: needs full downloads + env + headroom; refuses before any download on a 100 MiB disk.
        with patch.object(setup, "sources", return_value=items), patch.object(setup, "packages") as pkgs, \
                patch.object(setup.shutil, "disk_usage", return_value=os.statvfs_result((0,) * 10) if False else Mock(free=100 * setup.MIB)):
            with self.assertRaisesRegex(setup.NoSpace, r"Free at least \d+ MiB"):
                setup.install(base, self.root / "marker")
            pkgs.assert_not_called()
        # With text_model.onnx already verified in cache, missing_download_bytes drops by its 200 MiB.
        before = setup.missing_download_bytes(cache, items)
        (cache / d1).write_bytes(data1)
        after = setup.missing_download_bytes(cache, items)
        self.assertEqual(before - after, 200 * setup.MIB)
        # With all models verified and a complete reader env already present (e.g. rerun after installing ffmpeg),
        # base needs 0 bytes and is never refused even on a tiny disk.
        (cache / d2).write_bytes(data2)
        key = setup.installation_key([d1, d2])
        env_dir = base / f"{key}-ready"
        env_dir.mkdir()
        (env_dir / ".complete").touch()
        with patch.object(setup.importlib.util, "find_spec", return_value=object()):
            base_need, prefix_need = setup.missing_install_bytes(base, cache, items, workers_only=True)
            self.assertEqual((base_need, prefix_need), (0, 0))
            with patch.object(setup.shutil, "disk_usage", return_value=Mock(free=1)):
                setup.check_free_space((base, base_need), (Path(sys.prefix), prefix_need))

    def test_fedora_guidance_included_for_ocr_and_ffmpeg(self):
        import io
        import readers
        buf = io.StringIO()
        with patch.object(readers.sys, "stdout", buf):
            readers.guidance()
            readers.video_guidance({"state": "missing", "ffmpeg": None, "missing": ["ffmpeg"], "h264Encoders": [], "h264Works": []})
        out = buf.getvalue()
        self.assertIn("Fedora: sudo dnf install tesseract tesseract-langpack-eng", out)
        self.assertIn("Fedora: enable RPM Fusion and run sudo dnf install ffmpeg", out)

    def test_reader_files_are_saved_without_installing_and_used_without_network(self):
        data = b"fictional model"
        digest = hashlib.sha256(data).hexdigest()
        source = [("clip", "example", 100, digest, "https://example.invalid/")]
        cache = self.root / "readers"
        with patch.object(setup, "sources", return_value=source), patch.object(setup, "asset") as asset, \
                patch.object(subprocess, "run") as run, patch.object(setup, "notice"):
            setup.download(cache)
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertIn("download", call.args[0])
                self.assertIn("--require-hashes", call.args[0])
                self.assertNotIn("install", call.args[0])
            asset.assert_called_once_with(cache, "example", 100, digest, "https://example.invalid/")
            run.reset_mock()
            setup.packages("python", setup.LOCK, cache, offline=True)
            run.assert_called_once()
            self.assertIn("--no-index", run.call_args.args[0])
            run.reset_mock()
            with self.assertRaisesRegex(ValueError, "no packages"):
                setup.packages("python", setup.LOCK, self.root / "elsewhere", offline=True)
            run.assert_not_called()
        with patch.object(setup.urllib.request, "build_opener", side_effect=AssertionError("network")):
            for content in (None, b"damaged"):
                if content is not None:
                    (cache / digest).write_bytes(content)
                with self.assertRaisesRegex(ValueError, "missing or damaged"):
                    setup.asset(cache, *source[0][1:], offline=True)
            (cache / digest).write_bytes(data)
            self.assertEqual(setup.asset(cache, *source[0][1:], offline=True), cache / digest)

    def test_an_offline_installation_reads_only_the_given_folder(self):
        cache = self.root / "readers"
        cache.mkdir()
        with patch.object(setup, "packages") as packages, patch.object(setup, "asset", side_effect=ValueError("missing")) as asset, \
                patch.object(setup.readers, "ocr", return_value="ocr"), patch.object(setup.readers, "video", return_value=None), \
                patch.object(setup, "notice"):
            with self.assertRaisesRegex(ValueError, "missing"):
                setup.install(self.root / "base", self.root / "marker", readers_folder=cache)
        self.assertEqual((packages.call_args.args[2], packages.call_args.kwargs), (cache, {"offline": True}))
        self.assertEqual((asset.call_args.args[0], asset.call_args.kwargs), (cache, {"offline": True}))
        self.assertFalse((self.root / "base/downloads").exists() or (self.root / "marker").exists())


class CertificateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def certificates(self, **env):
        """(certificates, whether they are checked) in a fresh Python that finds none on the computer, except by `env`."""
        nowhere = str(self.root / "nowhere")
        code = ("import json, ssl; from recognition.models import https_context; c = https_context(); "
                "print(json.dumps([c.cert_store_stats()['x509'], c.check_hostname and c.verify_mode == ssl.CERT_REQUIRED]))")
        run = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(setup.__file__).parent, capture_output=True, text=True,
                             encoding="utf-8", timeout=60, check=True,
                             env={**os.environ, "SSL_CERT_FILE": nowhere, "SSL_CERT_DIR": nowhere, **env})
        return json.loads(run.stdout)

    @unittest.skipIf(sys.platform == "win32", "Windows has its own certificate list")
    def test_a_python_without_certificates_uses_those_of_its_pip(self):
        from pip._vendor import certifi
        found, checked = self.certificates()
        self.assertGreater(found, 50)
        self.assertTrue(checked)
        # A list that the person chose is used alone.
        text = Path(certifi.where()).read_text(encoding="utf-8")
        start, end = text.index("-----BEGIN"), "-----END CERTIFICATE-----"
        own = self.root / "own.pem"
        own.write_text(text[start:text.index(end, start)] + end + "\n", encoding="utf-8")
        self.assertEqual(self.certificates(SSL_CERT_FILE=str(own)), [1, True])
        # A folder is read later, so no certificate is loaded yet. It counts too.
        (self.root / "certs").mkdir()
        own.rename(self.root / "certs/own.pem")
        self.assertEqual(self.certificates(SSL_CERT_DIR=str(self.root / "certs")), [0, True])

    def test_a_refused_certificate_says_the_one_thing_to_do(self):
        def stopped(code, certificates, system):
            error = ssl.SSLCertVerificationError(1, "certificate verify failed")
            error.verify_code = code
            context = Mock()
            context.cert_store_stats.return_value = {"x509": certificates}
            cache = str(self.root / "cache")
            with patch.object(setup.urllib.request, "build_opener") as build, patch.object(setup, "https_context", return_value=context), \
                    patch.object(setup.urllib.request, "HTTPSHandler") as handler, patch.object(setup, "packages"), \
                    patch.object(setup, "check_platform"), patch.object(setup.sys, "platform", system), \
                    patch.object(setup.sys, "argv", ["setup_readers.py", "--download-only", cache]):
                build.return_value.open.side_effect = urllib.error.URLError(error)
                with self.assertRaises(SystemExit) as raised:
                    setup.main()
                self.assertIs(handler.call_args.kwargs["context"], context)
            self.assertEqual(list(Path(cache).iterdir()), [])
            english, ukrainian = str(raised.exception).split("\n")
            self.assertTrue(english.startswith("The certificate of huggingface.co could not be checked. "), english)
            self.assertTrue(ukrainian.startswith("Не вдалося перевірити сертифікат huggingface.co. "), ukrainian)
            return english
        script = "/Applications/Python {}.{}/Install Certificates.command".format(*sys.version_info)
        self.assertIn(script, stopped(20, 0, "darwin"))
        self.assertIn("ca-certificates", stopped(20, 0, "linux"))
        self.assertIn("SSL_CERT_FILE", stopped(19, 140, "darwin"))
        for code in (9, 10):
            self.assertIn("date and time", stopped(code, 140, "win32"))


if __name__ == "__main__":
    unittest.main()
