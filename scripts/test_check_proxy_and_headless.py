"""Unit tests for extracting and rendering the nginx and Caddy doc examples."""
import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/parts/album-service.md"
SPEC = importlib.util.spec_from_file_location("check_proxy_and_headless", ROOT / "scripts/check-proxy-and-headless.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class ProxyDocExtractionTests(unittest.TestCase):
    def test_nginx_example_extracts_and_renders_placeholders(self):
        subnet = ".".join(("10", "254", "0", "0")) + "/24"
        rendered = MOD.render_nginx(DOC, host="photos.home.test", cert="/tmp/fullchain.pem",
                                    key="/tmp/privkey.pem", lan_subnet=subnet)
        self.assertIn("server_name photos.home.test;", rendered)
        self.assertIn("ssl_certificate     /tmp/fullchain.pem;", rendered)
        self.assertIn("ssl_certificate_key /tmp/privkey.pem;", rendered)
        self.assertIn(f"allow {subnet};", rendered)
        self.assertIn("proxy_pass http://127.0.0.1:8770;", rendered)
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", rendered)
        self.assertNotIn("<YOUR-LAN-SUBNET>", rendered)
        self.assertNotIn("photos.example.org", rendered)

    def test_caddy_example_extracts_and_renders_placeholders(self):
        rendered = MOD.render_caddy(DOC, host="photos.home.test", cert="/tmp/fullchain.pem", key="/tmp/privkey.pem")
        self.assertIn("photos.home.test {", rendered)
        self.assertIn("tls /tmp/fullchain.pem /tmp/privkey.pem", rendered)
        self.assertIn("reverse_proxy 127.0.0.1:8770 {", rendered)
        self.assertIn("header_up X-Forwarded-For {remote_host}", rendered)
        self.assertNotIn("header_up Host", rendered)
        self.assertNotIn("photos.example.org", rendered)

    def test_both_can_listen_at_one_address_only(self):
        only = ".".join(("10", "254", "0", "2"))
        nginx = MOD.render_nginx(DOC, host="photos.home.test", cert="/tmp/c.pem", key="/tmp/k.pem", lan_subnet=only + "/32", only=only)
        self.assertIn(f"listen {only}:443 ssl;", nginx)
        self.assertNotIn("listen 443 ssl;", nginx)
        self.assertNotIn("listen [::]", nginx)
        self.assertIn(f"default_bind {only}\n", MOD.render_caddy(DOC, host="photos.home.test", cert="/tmp/c.pem", key="/tmp/k.pem", only=only))

    def test_dir_size_bytes_sums_regular_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"x" * 120)
            sub = root / "sub"
            sub.mkdir()
            (sub / "b.bin").write_bytes(b"y" * 80)
            self.assertEqual(MOD.dir_size_bytes(root), 200)
            self.assertEqual(MOD.dir_size_bytes(root / "missing"), 0)

    def test_proxy_and_headless_workflow_runs_with_readers_only_by_hand(self):
        wf = (ROOT / ".github/workflows/proxy-and-headless.yml").read_text(encoding="utf-8")
        self.assertRegex(wf, r"with_readers:\s*\n(?:[ \t]+\S.*\n)*?[ \t]+default:\s*false\b")
        self.assertIn("--with-readers", wf)
        self.assertIn("inputs.with_readers", wf)


if __name__ == "__main__":
    unittest.main()
