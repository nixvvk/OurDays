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
import test_pages_once  # the pages are built once in each process
import local_album
import hosting.shared_edits as shared_edits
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

    def test_one_address_for_the_port_and_the_album(self):
        base = ["--container", "published"]
        for env, expected in (
                ({}, ["--address", "http://localhost:8770", "--port", "8770"]),
                ({"OURDAYS_HOME_ADDRESS": "", "OURDAYS_PORT": "", "OURDAYS_HTTPS": ""}, ["--address", "http://localhost:8770", "--port", "8770"]),
                ({"OURDAYS_HOME_ADDRESS": "192.168.1.20", "OURDAYS_PORT": "8771"}, ["--address", "http://192.168.1.20:8771", "--port", "8771"]),
                ({"OURDAYS_HOME_ADDRESS": "192.168.1.20", "OURDAYS_HTTPS": "1"},
                 ["--address", "https://192.168.1.20:8770", "--port", "8770", "--https"])):
            self.assertEqual(container.options([], env), base + expected, env)
        self.assertEqual(container.options(["--renew-https"], {"OURDAYS_HTTPS": "1"})[-2:], ["--https", "--renew-https"])
        own = ["--address", "http://album.local:8770"]
        self.assertEqual(container.options(own, {"OURDAYS_PORT": "9000"}), base + own, "options written by hand win")
        apps = {"OURDAYS_APPS_PORT": "8780"}
        self.assertEqual(container.options([], apps), base + ["--apps-port", "8780", "--address", "http://localhost:8770", "--port", "8770"])
        self.assertEqual(container.options(own, apps), base + ["--apps-port", "8780"] + own)
        self.assertEqual(container.page_port(container.options([], apps)), 8770)

    def test_wrong_settings_stop_the_start_and_name_themselves(self):
        for name, values in {"OURDAYS_HOME_ADDRESS": ("8.8.8.8", "0.0.0.0", "album.local", "192.168.1", "192.168.1.20:8770"),
                             "OURDAYS_PORT": ("80", "0", "70000", "x", "-1"), "OURDAYS_HTTPS": ("yes", "2"),
                             "OURDAYS_APPS_PORT": ("80", "70000", "x", "8770")}.items():
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaisesRegex(SystemExit, name):
                    container.options([], {name: value})

    def test_the_computers_own_network_is_believed_only_where_it_is_true(self):
        own = self.patch(container, "own_network", return_value=True)
        self.assertEqual(container.options([], {"OURDAYS_NETWORK": "host"}), ["--container", "host", "--port", "8770"])
        own.return_value = False
        with self.assertRaisesRegex(SystemExit, "compose.linux.yaml"):
            container.options([], {"OURDAYS_NETWORK": "host"})

    def test_own_network_needs_a_real_card_and_no_docker_desktop(self):
        for release, cards, answer in (("6.12.0-generic", ["eth0"], True), ("6.12.0-generic", [], False),
                                       ("6.10.14-linuxkit", ["eth0"], False), ("5.15.0-microsoft-standard-WSL2", ["eth0"], False)):
            with self.subTest(release=release, cards=cards), \
                    mock.patch.object(container.os, "uname", create=True, return_value=mock.Mock(release=release)), \
                    mock.patch.object(container.Path, "glob", return_value=iter(cards)):
                self.assertIs(container.own_network(), answer)

    def test_the_log_names_only_addresses_that_work(self):
        facts = {"album": "Lia's album", "address": "http://localhost:8770", "photos": 0, "events": 0, "waiting": 0,
                 "documentCheck": "on", "admins": []}
        here = container.welcome(facts, "1234 5678", "published")
        self.assertIn("Open it on this computer:  http://localhost:8770/", here)
        self.assertIn("1234 5678", here)
        self.assertNotIn("any device", here)
        home = container.welcome({**facts, "address": "http://192.168.1.20:8770", "admins": ["Mum"]}, None, "published")
        self.assertIn("Open it on any device at home:  http://192.168.1.20:8770/", home)
        self.assertIn("connect the Our Days app to http://192.168.1.20:8770", home)
        self.assertIn("cannot be sure that a caller is at home", home)
        self.assertNotIn("Setup code", home)
        linux = container.welcome({**facts, "address": "https://192.168.1.20:8770", "tls": {"expires": "soon", "fingerprint": "AB"}},
                                  None, "host")
        self.assertIn("Only devices on the home network are answered", linux)
        self.assertIn("ca.crt", linux)
        self.assertNotIn("not encrypted", linux)
        for text in (here, home, linux):
            self.assertIn("Never forward this port on your router", text)
            self.assertNotIn("Ctrl+C", text)

    def test_an_album_behind_a_port_knows_what_it_cannot_check(self):
        members, aliases = uploads.MEMBERS, uploads.ALIASES
        self.addCleanup(lambda: (setattr(uploads, "MEMBERS", members), setattr(uploads, "ALIASES", aliases)))
        for n, (kind, address, unknown) in enumerate((("published", "http://192.168.1.20", True), ("published", "http://localhost", False),
                                                      ("host", "http://192.168.1.20", False), (None, "http://192.168.1.20", False))):
            port = self.free_port()
            server, facts = home_album.build(self.folder / f"album-{n}", home_album.ROOT / "fixtures/lantern-bay-family.json",
                                             port=port, address=f"{address}:{port}", container=kind,
                                             document_check=lambda path: {"suspected": False, "reason": ""})
            try:
                points = {p["id"]: p["state"] for p in server.admin.readiness("needs")["points"]}
                self.assertEqual(points.get("callers"), "unknown" if unknown else None, (kind, address))
                self.assertEqual(server.backup.container, bool(kind))
                if kind == "published":
                    self.assertEqual(facts["numbers"], facts["address"])
                    self.assertNotIn(home_album.socket.gethostname().lower(), server.hosts)
            finally:
                server.server_close()
                server.uploads.close()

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

    def test_the_demo_never_opens_an_album(self):
        run, start = self.patch(container.os, "execv"), self.patch(container.local_album, "main")
        with mock.patch.object(container.os.path, "ismount", return_value=False):
            self.assertEqual(container.main(["demo"]), 0)
            start.assert_called_once_with([], bind="0.0.0.0")
            for more in (["--folder", "/data/album"], ["--family", "x"], ["--port", "9000"]):
                with self.assertRaisesRegex(SystemExit, "takes no options"):
                    container.main(["demo", *more])
        for volume in ("/data", "/data/album", "/data/readers"):
            with mock.patch.object(container.os.path, "ismount", side_effect=lambda path: path == Path(volume)):
                with self.assertRaisesRegex(SystemExit, "never opens an album of yours"):
                    container.main(["demo"])
        start.assert_called_once()
        run.assert_not_called()

    def test_the_demo_makes_a_new_album_every_time_and_answers_only_as_this_computer(self):
        made = []

        def build(folder, family, empty, port, **options):
            made.append((Path(folder), options))
            self.assertEqual((family, empty, port, list(Path(folder).iterdir())), (None, False, 8770, []))
            raise RuntimeError("far enough")

        self.patch(local_album.signal, "signal")
        self.patch(local_album, "build", side_effect=build)
        self.patch(container.os.path, "ismount", return_value=False)
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "far enough"):
                container.main(["demo"])
        self.assertNotEqual(made[0][0], made[1][0])
        self.assertFalse(any(folder.exists() for folder, _ in made), "nothing is kept")
        self.assertEqual(made[0][1], {"full": True, "bind": "0.0.0.0"})
        text = (home_album.ROOT / "local_album.py").read_text(encoding="utf-8")
        self.assertIn("hosts={'127.0.0.1', 'localhost'}, uploads=True, bind=bind)", text)
        self.assertNotIn("'--bind'", text, "on a computer the demo listens on 127.0.0.1 only")

    def test_a_start_that_fails_ends_with_lines_to_copy(self):
        """In the log, after the error itself. They name no folder, and `docker compose logs` shows them."""
        import runpy
        import shutil
        import sys
        self.patch(shutil, "disk_usage", side_effect=OSError(28, "No space left", "/data/readers/private"))
        self.patch(setup_readers, "install", side_effect=lambda *_, **__: shutil.disk_usage("/data/readers/private"))
        self.patch(setup_readers, "check_platform")
        with mock.patch.object(sys, "argv", ["container.py", "--fetch"]), self.assertRaises(SystemExit) as stopped:
            runpy.run_path(str(home_album.ROOT / "container.py"), run_name="__main__")
        lines = stopped.exception.code.splitlines()
        self.assertIn("No space left", lines[0])
        self.assertEqual(lines[-1], "https://github.com/nixvvk/OurDays/discussions")
        copied = lines[lines.index(next(line for line in lines if line.startswith("  Our Days"))):-1]
        self.assertEqual(len(copied), 4)
        self.assertTrue(copied[1].endswith(", Docker"))
        self.assertRegex(copied[3], r"^  Error: start, \S+, OSError ENOSPC$")
        self.assertNotIn("private", "\n".join(copied))

    def test_the_health_check_knows_the_demo(self):
        asked = self.patch(container, "answers", return_value=True)
        with mock.patch.object(container.os.path, "ismount", return_value=False):
            self.assertEqual(container.main(["--health"]), 0)
        asked.assert_called_once_with("http://localhost:8770")

    def test_the_album_starts_after_the_readers_with_the_given_options(self):
        order = mock.Mock()
        self.patch(container, "prepare", order.prepare)
        self.patch(container.os, "execv", order.execv)
        self.patch(container.os.path, "ismount", return_value=True)
        self.patch(container.os, "access", return_value=True)
        self.patch(container.signal, "signal")
        with mock.patch.dict(os.environ):
            container.main(["--address", "http://localhost:8770"])
            self.assertEqual(os.environ["HOME"], str(container.READERS))
        self.assertEqual([call[0] for call in order.mock_calls], ["prepare", "execv"])
        command = order.execv.call_args.args[1]
        self.assertEqual(command[2:], [str(home_album.ROOT / "home_album.py"), "--folder", str(container.ALBUM),
                                       "--container", "published", "--address", "http://localhost:8770"])

    def test_user_owned_readers_folder_is_tightened_to_0700(self):
        if os.name == "nt":
            self.skipTest("POSIX permissions only")
        readers_dir = self.folder / "readers"
        readers_dir.mkdir(mode=0o755)
        os.chmod(readers_dir, 0o755)
        self.assertEqual(readers_dir.stat().st_mode & 0o777, 0o755)
        container.private_dir(readers_dir)
        self.assertEqual(readers_dir.stat().st_mode & 0o777, 0o700)

    def test_localhost_only_container_explains_ourdays_home_address_to_other_hosts(self):
        members, aliases = uploads.MEMBERS, uploads.ALIASES
        self.addCleanup(lambda: (setattr(uploads, "MEMBERS", members), setattr(uploads, "ALIASES", aliases)))
        port = self.free_port()
        server, _ = home_album.build(self.folder / "local-hint", home_album.ROOT / "fixtures/lantern-bay-family.json",
                                     port=port, address=f"http://localhost:{port}", container="published",
                                     document_check=lambda path: {"suspected": False, "reason": ""})
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            self.addCleanup(conn.close)
            conn.request("GET", "/", headers={"Host": f"server:{port}"})
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 403)
            self.assertIn("text/html", resp.getheader("Content-Type", ""))
            self.assertIn("OURDAYS_HOME_ADDRESS", body)
            self.assertIn("Цей альбом відкривається лише на цьому комп’ютері", body)

            conn.request("GET", "/api/settings", headers={"Host": f"server:{port}"})
            api_resp = conn.getresponse()
            api_body = json.loads(api_resp.read().decode("utf-8"))
            self.assertEqual(api_resp.status, 403)
            self.assertIn("OURDAYS_HOME_ADDRESS", api_body["error"])

            conn.request("GET", "/api/health", headers={"Host": f"localhost:{port}"})
            ok_resp = conn.getresponse()
            ok_resp.read()
            self.assertEqual(ok_resp.status, 200)
        finally:
            server.shutdown()
            server.server_close()
            server.uploads.close()
            thread.join()

    def test_welcome_mentions_data_backup_only_when_no_backup_folder_is_set(self):
        base = {"address": "http://localhost:8770", "album": "Our Days", "photos": 3, "events": 1,
                "waiting": 0, "documentCheck": "on", "admins": ["Parent"], "backupSet": False}
        self.assertIn("/data/backup", container.welcome(base, None, "published"))
        self.assertNotIn("/data/backup", container.welcome({**base, "backupSet": True}, None, "published"))


class ImageTests(unittest.TestCase):
    """Promises of the files around the image. That they work is checked with Docker itself."""

    def lines(self, name):
        text = (REPO / name).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]

    def test_only_named_files_enter_the_image(self):
        lines = self.lines(".dockerignore")
        self.assertEqual(lines[0], "*")
        self.assertIn("album/test_*", lines)
        self.assertEqual([line for line in lines if line.startswith("!scripts")],
                         ["!scripts/home_service/requirements.lock", "!scripts/tell_us.py"])
        config = [line for line in lines if line.startswith("!album/config")]
        self.assertEqual(config, ["!album/config/family.example.json"], "never a family's own settings")
        self.assertNotIn("!album", lines)

    def test_the_image_is_pinned_and_does_not_run_as_root(self):
        lines = self.lines("Dockerfile")
        self.assertRegex(lines[0], r"^FROM python:3\.12-[a-z-]+@sha256:[0-9a-f]{64}$")
        self.assertEqual([line for line in lines if line.startswith("USER")], ["USER ourdays"])
        text = (REPO / "Dockerfile").read_text(encoding="utf-8")
        for expected in (
                'org.opencontainers.image.source="https://github.com/nixvvk/OurDays"',
                'org.opencontainers.image.documentation="https://github.com/nixvvk/OurDays/blob/main/THIRD-PARTY-NOTICES.md"',
                'org.opencontainers.image.version="${VERSION}"',
                'org.opencontainers.image.revision="${REVISION}"',
        ):
            self.assertIn(expected, text)
        self.assertNotIn('org.opencontainers.image.licenses=', text)
        self.assertGreater(text.index("LABEL "), text.index("RUN pip install"),
                           "labels belong at the end so version bumps reuse package layers")

    def test_compose_opens_the_album_to_this_computer_only_and_without_rights(self):
        lines = self.lines("compose.yaml")
        port = "${OURDAYS_PORT:-8770}"
        self.assertEqual(lines[lines.index("ports:") + 1], '- "${OURDAYS_HOME_ADDRESS:-127.0.0.1}:' + f'{port}:{port}"')
        apps = "${OURDAYS_APPS_PORT:-8780}"
        ports = lines[lines.index("ports:") + 1:lines.index("volumes:")]
        self.assertEqual([line for line in ports if not line.startswith("#")][1:],
                         ['- "${OURDAYS_HOME_ADDRESS:-127.0.0.1}:' + f'{apps}:{apps}"'], "the album and the port of the apps")
        self.assertIn('OURDAYS_APPS_PORT: "' + apps + '"', lines)
        text = "\n".join(lines)
        for promise in ("read_only: true", "init: true", "cap_drop:\n- ALL", "- no-new-privileges:true",
                        "create_host_path: false"):
            self.assertIn(promise, text)
        self.assertIn('- type: bind\nsource: "${OURDAYS_BACKUP:-./backup}"\ntarget: /data/backup', text)     # nobody edits this file
        for refused in ("privileged: true", "network_mode", "docker.sock", "cap_add"):
            self.assertNotIn(refused, text)

    def test_the_short_file_starts_the_same_album_from_the_ready_image(self):
        """Only the image differs, so the volumes, the ports and the rights stay when a family changes from one to the other."""
        built, ready = self.lines("compose.yaml"), self.lines("docker/compose.yaml")
        image = [line for line in ready if line.startswith("image:")]
        self.assertEqual(len(image), 1)
        self.assertEqual([line for line in ready if line not in image],
                         [line for line in built if line not in ("build: .", "image: ourdays-album:local")])
        found = re.fullmatch(r"image: ghcr\.io/nixvvk/ourdays:v(\d+\.\d+\.\d+(?:-preview\.\d+(?:\.\d+)?)?)", image[0])
        self.assertTrue(found, "a fixed version, never one that moves")

        for page in ("docker.md", "try-docker.md"):
            text = (REPO / "docs/guides" / page).read_text(encoding="utf-8")
            named = {name.removesuffix("-source")      # the image with the source code has the same version
                     for name in re.findall(r"(?:ourdays:|OurDays\.git#)v([\w.-]+)", text)}
            self.assertEqual(named, {found[1]}, f"{page} names the version of the short file")

        def order(version):
            number, _, preview = version.partition("-preview.")
            return [int(part) for part in number.split(".")], not preview, [int(part) for part in preview.split(".") if part]
        self.assertGreaterEqual(order(found[1]), order(shared_edits.ALBUM_VERSION),
                                "write the version of this release into docker/compose.yaml")

    def test_the_linux_file_changes_the_network_and_nothing_else(self):
        self.assertEqual(self.lines("compose.linux.yaml"), ["services:", "album:", "network_mode: host", "ports: !reset []",
                                                            "environment:", "OURDAYS_NETWORK: host"])


if __name__ == "__main__":
    unittest.main()
