"""Unit tests for scripts/collect-image-sources.py and workflow source-check/publish invariants."""
import importlib.util
import io
import re
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("collect_image_sources", ROOT / "scripts/collect-image-sources.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def sample_inventory():
    return {
        "os_codename": "trixie",
        "os_pretty": "Debian GNU/Linux 13 (trixie)",
        "python_version": "3.12.13",
        "common_licenses": {name: True for name in MOD.REQUIRED_COMMON_LICENSES},
        "ourdays_files": {path: True for path in MOD.REQUIRED_OURDAYS_FILES},
        "unowned_libs": {},
        "debian": [
            {
                "status": "ii",
                "package": "ffmpeg",
                "arch": "amd64",
                "version": "7:7.1.6-0+deb13u1",
                "source_package": "ffmpeg",
                "source_version": "7:7.1.6-0+deb13u1",
                "copyright_file": "/usr/share/doc/ffmpeg/copyright",
            },
            {
                "status": "ii",
                "package": "grep",
                "arch": "arm64",
                "version": "3.11-4+b1",
                "source_package": "grep",
                "source_version": "3.11-4",
                "copyright_file": "/usr/share/doc/grep/copyright",
            },
        ],
        "python": [
            {
                "name": "Pillow",
                "version": "13.0.0",
                "license_files": ["licenses/LICENSE"],
                "bundled_libs": ["libfreetype-57f805ba.so.6.20.6", "libjpeg-6dc8d115.so.62.4.0"],
                "bundled_notice": "",
            },
            {
                "name": "pillow-heif",
                "version": "1.9.0",
                "license_files": ["licenses/LICENSE.txt", "licenses/LICENSES_bundled.txt"],
                "bundled_libs": [
                    "libde265-91206b2b.so.0.2.3",
                    "libheif-65decb9a.so.1.23.7",
                    "libx265-4883ecb5.so.217",
                ],
                "bundled_notice": "libheif v1.23.7\nlibde265 v1.1.3\nx265 4.3\n",
            },
            {
                "name": "pip",
                "version": "25.0.1",
                "license_files": ["licenses/LICENSE.txt"],
                "bundled_libs": [],
                "bundled_notice": "",
            },
        ],
    }


class CollectImageSourcesTests(unittest.TestCase):
    def test_valid_inventory_passes(self):
        self.assertEqual(MOD.validate_inventory(sample_inventory()), [])

    def test_missing_debian_source_or_copyright_fails(self):
        inv = sample_inventory()
        inv["debian"][0]["source_package"] = ""
        inv["debian"][1]["copyright_file"] = ""
        errors = MOD.validate_inventory(inv)
        self.assertTrue(any("no source package" in e for e in errors))
        self.assertTrue(any("no /usr/share/doc/*/copyright" in e for e in errors))

    def test_missing_common_license_or_ourdays_notice_fails(self):
        inv = sample_inventory()
        inv["common_licenses"]["GPL-2"] = False
        inv["ourdays_files"]["/opt/ourdays/THIRD-PARTY-NOTICES.md"] = False
        errors = MOD.validate_inventory(inv)
        self.assertTrue(any("GPL-2" in e for e in errors))
        self.assertTrue(any("THIRD-PARTY-NOTICES.md" in e for e in errors))

    def test_unreviewed_wheel_library_or_version_bump_fails(self):
        inv = sample_inventory()
        inv["python"][1]["bundled_libs"].append("libmystery-deadbeef.so.1")
        errors = MOD.validate_inventory(inv)
        self.assertTrue(any("libmystery" in e for e in errors))

        inv2 = sample_inventory()
        inv2["python"][1]["version"] = "1.9.1"
        errors2 = MOD.validate_inventory(inv2)
        self.assertTrue(any("not in REVIEWED_WHEEL_LIBS" in e for e in errors2))

        inv3 = sample_inventory()
        inv3["python"][2]["license_files"] = []
        errors3 = MOD.validate_inventory(inv3)
        self.assertTrue(any("no licence file" in e for e in errors3))

    def test_pillow_heif_bundled_notice_and_build_libs_verification(self):
        inv = sample_inventory()
        inv["python"][1]["bundled_notice"] = "libheif v1.99.0"
        errors = MOD.validate_inventory(inv)
        self.assertTrue(any("v1.23.7" in e for e in errors))

        rule = MOD.REVIEWED_WHEEL_LIBS[("pillow-heif", "1.9.0")]
        good_py = (
            'LIBX265_URL = "https://github.com/Multicorewareinc/x265/releases/download/4.3/x265_4.3.tar.gz"\n'
            'LIBDE265_URL = "https://github.com/strukturag/libde265/releases/download/v1.1.3/libde265-1.1.3.tar.gz"\n'
            'LIBHEIF_URL = "https://github.com/strukturag/libheif/releases/download/v1.23.7/libheif-1.23.7.tar.gz"\n'
        )
        self.assertEqual(MOD.validate_build_libs_against_rule("pillow-heif", "1.9.0", good_py, rule), [])

        bad_py = good_py.replace("4.3", "4.4")
        bad_errs = MOD.validate_build_libs_against_rule("pillow-heif", "1.9.0", bad_py, rule)
        self.assertEqual(len(bad_errs), 1)
        self.assertIn("LIBX265_URL", bad_errs[0])

        with tempfile.TemporaryDirectory() as tmp:
            sdist = Path(tmp) / "pillow_heif-1.9.0.tar.gz"
            with tarfile.open(sdist, "w:gz") as tf:
                data = good_py.encode("utf-8")
                ti = tarfile.TarInfo("pillow_heif-1.9.0/libheif/build_libs.py")
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            self.assertEqual(MOD.verify_sdist_build_libs(sdist, "pillow-heif", "1.9.0", rule), [])

    def test_parse_deb822_sources_and_dsc_sha256(self):
        sample = (
            "Package: grep\n"
            "Version: 3.11-4\n"
            "Directory: pool/main/g/grep\n"
            "Checksums-Sha256:\n"
            " aaa111 1642 grep_3.11-4.dsc\n"
            " bbb222 1703776 grep_3.11.orig.tar.xz\n"
        )
        idx = MOD.parse_deb822_sources(sample, "https://deb.debian.org/debian")
        self.assertIn(("grep", "3.11-4"), idx)
        files = idx[("grep", "3.11-4")]
        self.assertEqual(len(files), 2)
        self.assertEqual(files[1]["url"], "https://deb.debian.org/debian/pool/main/g/grep/grep_3.11.orig.tar.xz")
        self.assertEqual(MOD.parse_dsc_sha256(sample), {"grep_3.11-4.dsc": ("aaa111", 1642), "grep_3.11.orig.tar.xz": ("bbb222", 1703776)})

    def test_merge_manifests_and_layered_source_dockerfile(self):
        m1 = {
            "arch": "amd64",
            "os_codename": "trixie",
            "cpython": {"version": "3.12.13"},
            "debian_sources": {
                "grep=3.11-4": {"package": "grep", "version": "3.11-4", "files": []},
                "libvpl=2.14.0-1": {"package": "libvpl", "version": "2.14.0-1", "files": []},
            },
            "python_packages": [{"name": "Pillow", "version": "13.0.0"}],
        }
        m2 = {
            "arch": "arm64",
            "os_codename": "trixie",
            "cpython": {"version": "3.12.13"},
            "debian_sources": {"grep=3.11-4": {"package": "grep", "version": "3.11-4", "files": []}},
            "python_packages": [{"name": "Pillow", "version": "13.0.0"}],
        }
        merged = MOD.merge_manifests([m1, m2])
        self.assertEqual(merged["arches"], ["amd64", "arm64"])
        self.assertEqual(sorted(merged["debian_sources"]), ["grep=3.11-4", "libvpl=2.14.0-1"])

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            MOD.write_source_dockerfile(out, version="v0.1.0-preview.5", revision="a" * 40, created="2026-12-23T00:00:00Z")
            df = (out / "Dockerfile.source").read_text(encoding="utf-8")
            self.assertIn("FROM scratch", df)
            # Debian, Python, and Our Days must be in separate COPY layers.
            self.assertIn("COPY debian /sources/debian", df)
            self.assertIn("COPY python /sources/python", df)
            self.assertIn("COPY ourdays /sources/ourdays", df)

    def test_workflows_enforce_fast_pr_check_and_source_first_publish(self):
        docker_yml = (ROOT / ".github/workflows/docker.yml").read_text(encoding="utf-8")
        self.assertIn("collect-image-sources.py check", docker_yml)
        self.assertNotIn("collect-image-sources.py collect", docker_yml)

        img_wf_raw = (ROOT / ".github/workflows/docker-image.yml").read_text(encoding="utf-8")
        img_wf = "\n".join(line for line in img_wf_raw.splitlines() if not line.lstrip().startswith("#"))
        self.assertIn("build-source-image:", img_wf)
        self.assertIn("collect-image-sources.py check", img_wf)
        self.assertIn("collect-image-sources.py collect", img_wf)

        before_publish, publish_section = img_wf.split("\n  publish:\n", 1)
        self.assertNotIn("packages: write", before_publish)
        self.assertIn("build-source-image", publish_section)
        # Source image must be pushed BEFORE the runtime image.
        src_push = publish_section.find('docker push "${REPO_REF}:${TAG}-source"')
        amd_push = publish_section.find('docker push "${REPO_REF}:${TAG}-amd64"')
        self.assertGreater(src_push, 0)
        self.assertGreater(amd_push, src_push)
        self.assertNotIn("docker build ", publish_section)


if __name__ == "__main__":
    unittest.main()
