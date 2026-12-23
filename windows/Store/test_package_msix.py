"""Unit tests for windows/Store/package_msix.py and .github/workflows/windows-store.yml safety rules."""
import importlib.util
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("package_msix", ROOT / "windows/Store/package_msix.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class PackageMsixTests(unittest.TestCase):
    def test_version_scheme_is_strictly_growing_with_nonzero_major_and_zero_revision(self):
        ordered = [
            "0.1.0-preview.4.4",
            "0.1.0-preview.5",
            "0.1.0-preview.5.1",
            "0.1.0-preview.6",
            "0.1.0",
            "0.1.1-preview.1",
            "0.1.1",
            "0.2.0-preview.1",
            "0.2.0",
            "1.0.0-preview.1",
            "1.0.0",
        ]
        converted = [MOD.to_msix_version(v) for v in ordered]
        tuples = [tuple(int(x) for x in v.split(".")) for v in converted]
        for raw, tup in zip(ordered, tuples):
            self.assertEqual(len(tup), 4, raw)
            self.assertGreaterEqual(tup[0], 1, f"Major must be >= 1 for Store: {raw} -> {tup}")
            self.assertEqual(tup[3], 0, f"Revision must be 0 for Store: {raw} -> {tup}")
            self.assertTrue(all(0 <= part <= 65535 for part in tup), f"Segment overflow: {raw} -> {tup}")
        self.assertEqual(tuples, sorted(set(tuples)))
        self.assertEqual(MOD.to_msix_version("0.1.0-preview.5"), "1.1.50.0")
        self.assertEqual(MOD.to_msix_version("0.1.0"), "1.1.990.0")
        self.assertEqual(MOD.to_msix_version("1.0.0"), "2.0.990.0")

        with self.assertRaises(ValueError):
            MOD.to_msix_version("0.1.0-beta.1")

    def test_render_manifest_from_template_is_valid_xml_with_identity_and_languages(self):
        xml_text = MOD.render_manifest(
            MOD.TEMPLATE.read_text(encoding="utf-8"),
            identity_name="OurDays.dev.OurDays.dev",
            publisher="CN=C5295C2D-644D-4763-A5C0-A1807715647C",
            msix_version=MOD.to_msix_version("0.1.0-preview.5"),
            publisher_display_name="OurDays.dev",
            display_name="OurDays.dev",
        )
        root = ET.fromstring(xml_text)
        ns = {
            "m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
            "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
        }
        ident = root.find("m:Identity", ns)
        self.assertEqual(ident.attrib["Name"], "OurDays.dev.OurDays.dev")
        self.assertEqual(ident.attrib["Publisher"], "CN=C5295C2D-644D-4763-A5C0-A1807715647C")
        self.assertEqual(ident.attrib["Version"], "1.1.50.0")
        self.assertEqual(ident.attrib["ProcessorArchitecture"], "x64")
        langs = [el.attrib["Language"] for el in root.findall("m:Resources/m:Resource", ns)]
        self.assertEqual(langs, ["en-US", "uk-UA"])
        caps = [el.attrib["Name"] for el in root.findall("m:Capabilities/rescap:Capability", ns)]
        self.assertEqual(caps, ["runFullTrust"])

    def test_icon_specs_cover_all_scales_and_unplated_taskbar_sizes(self):
        names = {name: (w, h) for name, w, h in MOD.ICON_SPECS}
        self.assertEqual(len(names), 40)
        # Spot-check Microsoft Store half-up scale rounding and unplated taskbar variants.
        self.assertEqual(names["StoreLogo.scale-125.png"], (63, 63))
        self.assertEqual(names["Square71x71Logo.scale-125.png"], (89, 89))
        self.assertEqual(names["Square71x71Logo.scale-150.png"], (107, 107))
        self.assertEqual(names["Square150x150Logo.scale-125.png"], (188, 188))
        self.assertEqual(names["Square150x150Logo.scale-400.png"], (600, 600))
        self.assertEqual(names["Wide310x150Logo.scale-125.png"], (388, 188))
        self.assertEqual(names["Wide310x150Logo.scale-400.png"], (1240, 600))
        self.assertEqual(names["Square44x44Logo.targetsize-24_altform-unplated.png"], (24, 24))
        self.assertEqual(names["Square44x44Logo.targetsize-48_altform-lightunplated.png"], (48, 48))
        self.assertEqual(names["Square44x44Logo.targetsize-256_altform-unplated.png"], (256, 256))
        # No duplicate unqualified PNGs alongside MRT scale-* assets.
        self.assertNotIn("StoreLogo.png", names)
        self.assertNotIn("Square44x44Logo.png", names)

    def test_strip_pri_packaging_and_verify_pri_dump(self):
        sample_cfg = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<resources targetOsVersion=\"10.0.0\" majorVersion=\"1\">"
            "<packaging><autoResourcePackage qualifier=\"Scale\"/><autoResourcePackage qualifier=\"Language\"/></packaging>"
            "<index root=\"\\\" startIndexAt=\"\\\"><default><qualifier name=\"Language\" value=\"en-US\"/></default></index>"
            "</resources>"
        )
        stripped = MOD.strip_pri_packaging(sample_cfg)
        self.assertNotIn("packaging", stripped)
        self.assertNotIn("autoResourcePackage", stripped)
        self.assertIn("startIndexAt", stripped)

        good_dump = (
            "<PriInfo>"
            + " ".join(f"{b}.png" for b, _, _ in MOD.SCALED_BASES)
            + " "
            + " ".join(f"Assets\\{name}" for name, _, _ in MOD.ICON_SPECS)
            + "</PriInfo>"
        )
        MOD.verify_pri_dump(good_dump)
        with self.assertRaises(SystemExit):
            MOD.verify_pri_dump(good_dump.replace("Square44x44Logo.targetsize-24_altform-unplated.png", ""))

    def test_desktop_app_manifest_declares_permonitorv2_and_is_linked(self):
        csproj = (ROOT / "windows/Desktop/Desktop.csproj").read_text(encoding="utf-8")
        self.assertIn("<ApplicationManifest>app.manifest</ApplicationManifest>", csproj)
        manifest_text = (ROOT / "windows/Desktop/app.manifest").read_text(encoding="utf-8")
        root = ET.fromstring(manifest_text)
        self.assertIn("PerMonitorV2", manifest_text)
        self.assertIn("asInvoker", manifest_text)
        self.assertEqual(root.tag.split("}", 1)[-1], "assembly")

    def test_stage_layout_renders_valid_manifest_and_generates_png_icons(self):
        if importlib.util.find_spec("PIL") is None:
            self.skipTest("Pillow is not installed in this local Python")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            published = root / "published"
            published.mkdir()
            (published / "OurDays.exe").write_bytes(b"MZfake-exe")
            (published / "OurDays.dll").write_bytes(b"fake-dll")
            (published / "OurDays.pdb").write_bytes(b"debug-symbols")
            layout = root / "layout"
            msix_ver = MOD.stage_layout(
                published=published,
                layout_dir=layout,
                app_version="0.1.0-preview.5",
                identity_name="OurDays.dev.OurDays.dev",
                publisher="CN=C5295C2D-644D-4763-A5C0-A1807715647C",
                publisher_display_name="OurDays.dev",
                display_name="OurDays.dev",
                skip_notices=True,
            )
            self.assertEqual(msix_ver, "1.1.50.0")
            self.assertTrue((layout / "AppxManifest.xml").is_file())
            self.assertTrue((layout / "OurDays.exe").is_file())
            self.assertTrue((layout / "OurDays.dll").is_file())
            self.assertTrue((layout / "LICENSE.txt").is_file())
            # ZIP README and PDBs must stay out of the Store MSIX.
            self.assertFalse((layout / "Readme.txt").exists())
            self.assertFalse((layout / "OurDays.pdb").exists())
            for filename, width, height in MOD.ICON_SPECS:
                icon_file = layout / "Assets" / filename
                self.assertTrue(icon_file.is_file(), filename)
                self.assertTrue(icon_file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(len(list((layout / "Assets").glob("*.png"))), 40)

    def test_windows_store_workflow_keeps_artifact_unsigned_and_publishes_nothing(self):
        raw = (ROOT / ".github/workflows/windows-store.yml").read_text(encoding="utf-8")
        wf = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
        self.assertIn("workflow_dispatch:", wf)
        self.assertIn("pull_request:", wf)
        self.assertIn("contents: read", wf)
        self.assertNotIn("packages: write", wf)
        self.assertIn("OurDays.dev.OurDays.dev", wf)
        self.assertIn("CN=C5295C2D-644D-4763-A5C0-A1807715647C", wf)
        self.assertIn("OurDays.dev", wf)
        # Store artifact must stay unsigned; only a separate test copy is test-signed.
        self.assertIn("OurDays-Windows-x64-test.msix", wf)
        self.assertIn("NotSigned", wf)
        self.assertIn("Remove-AppxPackage", wf)
        self.assertIn("PublishSingleFile=false", wf)
        self.assertIn("$overallResult -ceq 'FAIL'", wf)
        self.assertIn("$name -cne 'Blocked executables'", wf)
        self.assertIn("$requiredFailures.Count -gt 0", wf)
        self.assertIn("https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/windows-desktop-bridge-app-tests", raw)
        # Never sends anything to Partner Center / Microsoft Store.
        self.assertNotRegex(wf, r"(?i)msstore\s+publish|storebroker|partnercenter")


if __name__ == "__main__":
    unittest.main()
