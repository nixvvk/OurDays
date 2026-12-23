"""Unit tests for extracting and rendering the nginx and Caddy doc examples."""
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
