"""Unit tests for scripts/inspect-docker-image.py and .github/workflows/docker-image.yml safety rules."""
import gzip
import importlib.util
import io
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("inspect_docker_image", ROOT / "scripts/inspect-docker-image.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class InspectDockerImageTests(unittest.TestCase):
    def test_valid_labels_and_empty_model_contents_pass(self):
        labels = {
            "org.opencontainers.image.source": "https://github.com/nixvvk/OurDays",
            "org.opencontainers.image.documentation": "https://github.com/nixvvk/OurDays/blob/main/THIRD-PARTY-NOTICES.md",
            "org.opencontainers.image.version": "v0.1.0-preview.5",
            "org.opencontainers.image.revision": "a" * 40,
        }
        self.assertEqual(MOD.check_labels(labels, version="v0.1.0-preview.5", revision="a" * 40), [])
        self.assertEqual(MOD.check_contents({"forbiddenModules": [], "onnxFiles": [], "readersItems": []}), [])

    def test_missing_or_wrong_labels_and_bundled_models_fail(self):
        errors = MOD.check_labels({
            "org.opencontainers.image.source": "https://example.invalid",
            "org.opencontainers.image.licenses": "MIT",
        }, version="v0.1.0-preview.5", revision="abc")
        self.assertEqual(len(errors), 5)
        content_errors = MOD.check_contents({
            "forbiddenModules": ["nudenet"],
            "onnxFiles": ["/opt/ourdays/320n.onnx"],
            "readersItems": ["ourdays-readers.json"],
        })
        self.assertEqual(len(content_errors), 3)

    def test_measure_stream_sizes_matches_raw_and_gzip_output(self):
        payload = b"ourdays-image-layer-sample\n" * 4000
        raw_size, gz_size = MOD.measure_stream_sizes(io.BytesIO(payload), chunk_size=1024)
        self.assertEqual(raw_size, len(payload))
        self.assertGreater(gz_size, 0)
        self.assertLess(gz_size, len(payload))
        self.assertAlmostEqual(gz_size, len(gzip.compress(payload, compresslevel=6)), delta=32)

    def test_docker_image_workflow_is_manual_only_and_dry_run_by_default(self):
        raw = (ROOT / ".github/workflows/docker-image.yml").read_text(encoding="utf-8")
        wf = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
        # Starts by hand only: no push, pull_request, schedule, or tag trigger.
        on_section = wf.split("permissions:", 1)[0]
        self.assertIn("workflow_dispatch:", on_section)
        for forbidden in ("push:", "pull_request:", "schedule:", "release:"):
            self.assertNotIn(forbidden, on_section)
        # Default publish input is false.
        self.assertRegex(on_section, r"publish:\s*\n(?:[ \t]+\S.*\n)*?[ \t]+default:\s*false\b")
        # packages: write appears once only, inside the publish job (never at top level or build-and-check).
        self.assertEqual(len(re.findall(r"packages:\s*write", wf)), 1)
        before_publish, publish_section = wf.split("\n  publish:\n", 1)
        self.assertNotIn("packages: write", before_publish)
        self.assertIn("packages: write", publish_section)
        # Never publishes a :latest tag.
        self.assertNotIn(":latest", wf)
        # Publish job uses no foreign actions, no QEMU, and no second docker build: it loads, pushes and joins the checked images.
        for uses in re.findall(r"uses:\s*(\S+)", publish_section):
            self.assertTrue(
                uses.startswith("actions/") or re.search(r"@[0-9a-f]{40}$", uses),
                f"unpinned third-party action in publish job: {uses}",
            )
        self.assertNotIn("qemu", publish_section.lower())
        self.assertNotIn("docker build ", publish_section)
        self.assertIn("docker load", publish_section)
        self.assertIn("docker login ghcr.io", publish_section)
        self.assertIn("docker buildx imagetools create", publish_section)


if __name__ == "__main__":
    unittest.main()
