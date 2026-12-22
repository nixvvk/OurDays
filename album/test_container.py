"""The start of the album inside its Docker image (container.py), without Docker: what it fetches, what it shows
meanwhile, when it counts as healthy, and what the image and compose.yaml promise."""
import http.client
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import unittest
from unittest import mock

import container
import home_album
import hosting.uploads as uploads
import setup_readers

REPO = home_album.ROOT.parent


class ContainerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.probe = self.patch(container.readers, "probe", return_value=True)
        self.patch(container.readers, "say")

    def patch(self, *args, **kwargs):
        patcher = mock.patch.object(*args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def readers(self, key=None):
        """Readers as setup_readers.py leaves them."""
        key = key or setup_readers.installation_key(digest for _, _, _, digest, _ in setup_readers.sources())
        root = self.folder / f"{key}-made"
        root.mkdir()
        (root / ".complete").touch()
        (self.folder / container.MARKER).write_text(json.dumps({"directory": str(root)}), encoding="utf-8")
        return root

    def free_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def get(self, port, method="GET", path="/"):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path)
        answer = connection.getresponse()
        return answer.status, answer.read().decode("utf-8")

    def test_readers_of_this_version_that_work_are_used(self):
        self.assertIsNone(container.installed(self.folder), "an empty volume")
        root = self.readers()
        self.assertEqual(container.installed(self.folder), root)
        self.probe.side_effect = lambda root, kind: kind != "faces"
        self.assertIsNone(container.installed(self.folder), "a reader that fails")
        self.probe.side_effect = None
        (root / ".complete").unlink()
        self.assertIsNone(container.installed(self.folder), "an unfinished installation")
        for broken in (b"", b"[]", b'{"directory": 5}', b"{}"):
            (self.folder / container.MARKER).write_bytes(broken)
            self.assertIsNone(container.installed(self.folder), broken)

    def test_readers_of_another_version_are_not_used(self):
        self.readers("0123456789abcdef")
        self.assertIsNone(container.installed(self.folder))
        self.probe.assert_not_called()

    def test_clearing_keeps_verified_downloads_and_the_readers_in_use(self):
        root = self.readers()
        old = self.folder / "0123456789abcdef-old"
        downloads = self.folder / "downloads"
        for folder in (old, downloads, self.folder / "tmp", self.folder / "something-else"):
            folder.mkdir()
            (folder / "file").touch()
        (downloads / "tmpabc").touch()
        container.clear(self.folder)
        self.assertTrue(old.is_dir(), "nothing old goes before new readers work")
        container.clear(self.folder, root)
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {root.name, "downloads", "tmp", "something-else", container.MARKER})
        self.assertEqual([p.name for p in downloads.iterdir()], ["file"])
        self.assertEqual(list((self.folder / "tmp").iterdir()), [])

    def test_a_start_with_working_readers_downloads_nothing(self):
        self.readers()
        fetch = self.patch(container, "fetch")
        container.prepare(self.folder, self.free_port())
        fetch.assert_not_called()

    def test_a_page_answers_until_the_readers_work(self):
        port, seen, waits = self.free_port(), [], []

        def fetch(folder):
            seen.append(self.get(port))
            if len(seen) == 3:
                self.readers()
            return len(seen) != 1       # the second try ends well, but its readers do not work

        def pause(seconds):
            waits.append(seconds)
            seen_waiting.append(self.get(port, path="/api/health"))

        seen_waiting = []
        self.patch(container, "fetch", side_effect=fetch)
        container.prepare(self.folder, port, pause=pause)
        self.assertEqual([status for status, _ in seen + seen_waiting], [503] * 5)
        self.assertEqual(waits, [60, 120])
        for _, text in seen:
            self.assertIn("still preparing", text)
            self.assertIn("ще готується", text)
        for _, text in seen_waiting:
            self.assertIn("tries again by itself", text)
            self.assertIn("спробує ще раз", text)
        with self.assertRaises(OSError):
            self.get(port)      # the port is free for the album

    def test_the_page_answers_every_kind_of_request(self):
        server = container.page(0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        self.assertEqual(self.get(port, "HEAD"), (503, ""))
        self.assertEqual(self.get(port, "POST", "/api/uploads/batches")[0], 503)

    def test_the_page_uses_the_port_of_the_album(self):
        for args, port in (([], 8770), (["--port", "9000"], 9000), (["--address", "http://album.local:8770"], 8770),
                           (["--https", "--address", "https://album.local"], None)):
            self.assertEqual(container.page_port(args), port, args)

    def test_healthy_only_while_the_album_answers(self):
        members, aliases = uploads.MEMBERS, uploads.ALIASES
        self.addCleanup(lambda: (setattr(uploads, "MEMBERS", members), setattr(uploads, "ALIASES", aliases)))
        album = self.folder / "album"
        self.assertFalse(container.healthy(album), "no album yet")
        port = self.free_port()
        server, _ = home_album.build(album, home_album.ROOT / "fixtures/lantern-bay-family.json", port=port,
                                     address=f"http://localhost:{port}", this_computer_only=True,
                                     document_check=lambda path: {"suspected": False, "reason": ""})
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            self.assertTrue(container.healthy(album))
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()
        self.assertFalse(container.healthy(album), "a stopped album")
        page = container.page(port)
        self.addCleanup(page.server_close)
        self.addCleanup(page.shutdown)
        self.assertFalse(container.healthy(album), "the album is preparing again")

    def test_no_start_without_volumes(self):
        run, prepare = self.patch(container.os, "execv"), self.patch(container, "prepare")
        self.patch(container.os.path, "ismount", return_value=False)
        with self.assertRaisesRegex(SystemExit, "Mount a volume"):
            container.main([])
        run.assert_not_called()
        prepare.assert_not_called()

    def test_the_album_starts_after_the_readers_with_the_given_options(self):
        order = mock.Mock()
        self.patch(container, "prepare", order.prepare)
        self.patch(container.os, "execv", order.execv)
        self.patch(container.os.path, "ismount", return_value=True)
        self.patch(container.os, "access", return_value=True)
        self.patch(container.signal, "signal")
        with mock.patch.dict(os.environ):
            container.main(["--address", "http://localhost:8770"])
        self.assertEqual([call[0] for call in order.mock_calls], ["prepare", "execv"])
        command = order.execv.call_args.args[1]
        self.assertEqual(command[2:], [str(home_album.ROOT / "home_album.py"), "--folder", str(container.ALBUM),
                                       "--address", "http://localhost:8770"])


class ImageTests(unittest.TestCase):
    """Promises of the files around the image. That they work is checked with Docker itself."""

    def lines(self, name):
        text = (REPO / name).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]

    def test_only_named_files_enter_the_image(self):
        lines = self.lines(".dockerignore")
        self.assertEqual(lines[0], "*")
        self.assertIn("album/test_*", lines)
        config = [line for line in lines if line.startswith("!album/config")]
        self.assertEqual(config, ["!album/config/family.example.json"], "never a family's own settings")
        self.assertNotIn("!album", lines)

    def test_the_image_is_pinned_and_does_not_run_as_root(self):
        lines = self.lines("Dockerfile")
        self.assertRegex(lines[0], r"^FROM python:3\.12-[a-z-]+@sha256:[0-9a-f]{64}$")
        self.assertEqual([line for line in lines if line.startswith("USER")], ["USER ourdays"])

    def test_compose_opens_the_album_to_this_computer_only_and_without_rights(self):
        lines = self.lines("compose.yaml")
        self.assertEqual([line for line in lines if re.search(r"\d+:\d+", line)], ['- "127.0.0.1:8770:8770"'])
        text = "\n".join(lines)
        for promise in ("read_only: true", "init: true", "cap_drop:\n- ALL", "- no-new-privileges:true",
                        "create_host_path: false"):
            self.assertIn(promise, text)
        for refused in ("privileged: true", "network_mode", "docker.sock", "cap_add"):
            self.assertNotIn(refused, text)


if __name__ == "__main__":
    unittest.main()
