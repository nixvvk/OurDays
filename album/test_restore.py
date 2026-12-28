"""`home_album.py --restore`: a backup of a made-up album goes into a new, empty one, or nothing changes."""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import container
import home_album
import test_pages_once  # the pages are built once in each process
import restore
import restore_check
import test_restore_guide       # the module, so that its own tests do not run here again

NO_FAMILY = home_album.ROOT / 'config/there-is-none.json'      # the settings must come from the backup


def picture_of(folder):
    """Every file with its digest and time: what a program that only reads leaves the same."""
    return {path.relative_to(folder).as_posix(): (hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else '', path.stat().st_mtime_ns)
            for path in sorted(folder.rglob('*'))}


class RestoreTests(unittest.TestCase):
    setUp, tearDown, stop, launch, get, build_backup = (
        getattr(test_restore_guide.RestoreGuideTests, name) for name in ('setUp', 'tearDown', 'stop', 'launch', 'get', 'build_backup'))

    def run_main(self, *args, **more):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = restore.main(*args, 'START', **more)
        return code, out.getvalue()

    def check(self, label, folded):
        backup, before, photo = self.build_backup(label, folded=folded)
        saved = picture_of(backup)
        album = self.base / 'new' / 'album'
        code, said = self.run_main(backup.parent, album)        # the folder chosen on the admin page
        self.assertEqual(code, 0, said)
        self.assertIn('Restored: 2 photos in 2 events', said)
        self.assertIn('Відновлено: фото 2, подій 2', said)
        self.assertEqual(picture_of(backup), saved, 'the backup is only read')
        self.assertEqual({entry.name for entry in album.iterdir()}, {'album.sqlite3', 'family.json', 'uploads', 'web'})
        with mock.patch.object(home_album, 'SETTINGS', NO_FAMILY):
            server, _ = self.launch(album, None)                # nobody names a catalog or a settings file
        self.assertEqual(restore_check.totals(album / 'album.sqlite3', server.server_port), before)
        self.assertEqual(self.get(server, '/media/archive-1.jpg')[0], 200)
        self.assertEqual(self.get(server, f'/api/upload-media/{photo}/full')[0], 200)
        self.assertEqual(server.backup.folder(), '', 'the restored album does not write into the old backup by itself')
        self.assertFalse(server.backup.due())
        self.assertEqual(picture_of(backup), saved)
        # An administrator chooses the same folder again: it is the backup of this album, and it goes on.
        server.backup.set_folder(str(backup.parent))
        result = server.backup.run()
        self.assertTrue(result['ok'], result)
        self.assertEqual((result['removed'], result['heldRemovals']), (0, 0))
        return album

    def test_an_album_with_album_files_comes_back_and_names_its_catalog_itself(self):
        album = self.check('files', False)
        self.assertIn('data-album-url="/assets/book.json"', (album / 'web/index.html').read_text(encoding='utf-8'))

    def test_an_album_kept_in_the_database_comes_back(self):
        self.check('database', True)

    def test_a_folder_that_is_not_empty_stays_as_it_is(self):
        backup, _, _ = self.build_backup('full')
        for name in ('album.sqlite3', 'uploads', 'notes.txt'):
            with self.subTest(name):
                album = self.base / name.replace('.', '-')
                album.mkdir()
                (album / name).write_text('mine', encoding='utf-8')
                before = picture_of(album)
                code, said = self.run_main(backup, album)
                self.assertEqual(code, 1)
                self.assertIn('is not empty', said)
                self.assertIn('Нічого не змінено', said)
                self.assertEqual(picture_of(album), before)

    def test_a_damaged_backup_leaves_an_empty_album(self):
        backup, _, _ = self.build_backup('damaged')
        mark = json.loads((backup / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        photo = next((backup / 'uploads/originals').iterdir())

        def shorter(path):
            path.write_bytes(path.read_bytes()[:-1])

        def other_count(_):
            (backup / 'ALBUM-BACKUP.json').write_text(json.dumps(mark | {'counts': mark['counts'] | {'totalPhotos': 7}}), encoding='utf-8')
        for path, damage in ((photo, shorter), (photo, Path.unlink), (backup / 'database' / mark['database'], shorter),
                             (backup / 'private/family.json', Path.unlink), (backup / 'site/assets/year-2025.json', shorter),
                             (backup / 'ALBUM-BACKUP.json', other_count)):
            with self.subTest(path=path.name, damage=damage.__name__):
                whole = path.read_bytes()
                damage(path)
                album = self.base / 'never'
                code, said = self.run_main(backup, album)
                self.assertEqual(code, 1, said)
                self.assertIn('could not be restored', said)
                self.assertIn('досі порожній', said)
                self.assertFalse(album.exists())
                path.write_bytes(whole)

    def test_a_failure_while_the_album_is_put_in_place_leaves_it_empty(self):
        backup, _, _ = self.build_backup('fails')
        album = self.base / 'album'
        album.mkdir()                                           # as a volume of Docker: there before, and it stays
        real = os.replace

        def replace(source, target):
            if Path(target) == album / 'family.json':
                raise OSError('No space left on device')
            return real(source, target)
        with mock.patch.object(restore.os, 'replace', replace):
            code, said = self.run_main(backup, album)
        self.assertEqual(code, 1, said)
        self.assertIn('No space left on device', said)
        self.assertEqual(list(album.iterdir()), [])
        with mock.patch.object(restore_check, 'try_copy', side_effect=KeyboardInterrupt):
            code, said = self.run_main(backup, album)
        self.assertEqual((code, list(album.iterdir())), (130, []))
        self.assertIn('Зупинено', said)

    def test_after_a_sudden_stop_the_album_does_not_start_and_the_command_begins_again(self):
        backup, _, _ = self.build_backup('stopped')
        album = self.base / 'album'
        # The process ends between two moves, and nothing is cleaned up.
        program = ('import os, sys; sys.path.insert(0, sys.argv[1]); import restore; real = os.replace\n'
                   'def replace(source, target):\n'
                   '    if str(target).endswith("album.sqlite3"): os._exit(9)\n'
                   '    real(source, target)\n'
                   'restore.os.replace = replace; restore.restore(sys.argv[2], sys.argv[3])')
        ended = subprocess.run([sys.executable, '-B', '-c', program, str(home_album.ROOT), str(backup), str(album)], capture_output=True, timeout=300)
        self.assertEqual(ended.returncode, 9, ended.stderr)
        self.assertEqual({entry.name for entry in album.iterdir()}, {'.restoring', 'uploads', 'web', 'family.json'})
        with self.assertRaisesRegex(SystemExit, 'already holds other files'):
            self.launch(album, None)
        code, said = self.run_main(backup, album)
        self.assertEqual(code, 0, said)
        self.assertEqual({entry.name for entry in album.iterdir()}, {'album.sqlite3', 'family.json', 'uploads', 'web'})

    def test_a_copy_that_does_not_open_says_why(self):
        """The copy is opened by a program of its own, and only that one knows the reason."""
        backup, _, _ = self.build_backup('closed')
        real = subprocess.run
        def broken(command, **more):
            return real([*command[:4], 'import sys; sys.path.insert(0, sys.argv[1]); import home_album\n'
                         'home_album.build("missing", "missing/family.json", port="none")', *command[5:]], **more)
        with mock.patch.object(restore_check.subprocess, 'run', broken):
            code, said = self.run_main(backup, self.base / 'album')
            self.assertEqual(code, 1)
            self.assertRegex(said, r'Restored service did not start\. \w+: .+ \(code 1, home_album\.py, line \d+\)')
            with self.assertRaises(restore_check.DrillFailure) as fixed:
                scratch = self.base / 'scratch'
                scratch.mkdir()
                restore_check.rehearse(backup, scratch)
        self.assertNotIn('home_album', str(fixed.exception), 'the check keeps its fixed messages')
        self.assertFalse((self.base / 'album').exists())
        self.assertIn('It said nothing. (code -9)', restore_check.why(subprocess.CompletedProcess([], -9, b'', b'')))

    def test_clearing_leaves_the_files_of_the_lock_alone(self):
        """Windows refuses to remove an open file, and SQLite keeps a second one beside the lock."""
        album = self.base / 'album'
        stage = album / restore.STAGE
        (stage / 'album').mkdir(parents=True)
        with restore.only_one(stage):
            held = {entry.name for entry in stage.iterdir()} - {'album'}
            self.assertGreater(len(held), 1)
            restore.clear(album, stage)
            self.assertEqual({entry.name for entry in stage.iterdir()}, held)

    def test_only_one_restore_at_a_time(self):
        backup, _, _ = self.build_backup('twice')
        album = self.base / 'album'
        stage = album / restore.STAGE
        stage.mkdir(parents=True)
        with restore.only_one(stage):
            (stage / 'album').mkdir()
            code, said = self.run_main(backup, album)
            self.assertEqual(code, 1)
            self.assertIn('already being restored', said)
            self.assertTrue((stage / 'album').is_dir(), 'the other one goes on')

    def test_what_is_no_backup_is_named(self):
        empty = self.base / 'empty'
        empty.mkdir()
        code, said = self.run_main(empty, self.base / 'album')
        self.assertEqual(code, 1)
        self.assertIn('No finished backup', said)
        backup, _, _ = self.build_backup('old')
        with mock.patch.object(Path, 'read_bytes', side_effect=PermissionError(13, 'Permission denied')):
            code, said = self.run_main(backup, self.base / 'album')
        self.assertEqual(code, 1)
        self.assertIn('may not read the backup', said)
        code, said = self.run_main(backup, backup / 'inside')
        self.assertIn('outside the backup', said)
        self.assertFalse((backup / 'inside').exists())
        mark = json.loads((backup / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        for key in ('version', 'archive', 'counts', *restore_check.SETS):
            del mark[key]
        (backup / 'ALBUM-BACKUP.json').write_text(json.dumps(mark), encoding='utf-8')
        code, said = self.run_main(backup, self.base / 'album')
        self.assertIn('by hand', said)
        self.assertFalse((self.base / 'album').exists())

    def test_an_empty_name_never_starts_an_album(self):
        backup, _, _ = self.build_backup('unnamed')
        for given in (['--restore', ''], ['--restore='], ['--restore', ' ']):
            with self.subTest(given):
                album = self.base / 'album'
                done = subprocess.run([sys.executable, '-B', str(home_album.ROOT / 'home_album.py'), *given, '--folder', str(album)],
                                      cwd=backup, capture_output=True, timeout=60, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn('No backup folder was named', done.stdout.decode('utf-8'))
                self.assertFalse(album.exists())

    @unittest.skipIf(os.name == 'nt', 'Windows has no such modes')
    def test_a_folder_that_was_there_is_closed_before_the_photos_arrive(self):
        backup, _, _ = self.build_backup('open')
        album = self.base / 'album'
        album.mkdir()
        album.chmod(0o755)
        real, modes = os.replace, []

        def replace(source, target):
            modes.append(album.stat().st_mode & 0o777)
            return real(source, target)
        with mock.patch.object(restore.os, 'replace', replace):
            code, said = self.run_main(backup, album)
        self.assertEqual(code, 0, said)
        self.assertEqual(set(modes), {0o700})
        self.assertEqual(album.stat().st_mode & 0o777, 0o700)

    def test_the_command_and_its_hint_for_https(self):
        backup, _, _ = self.build_backup('command')
        family = backup / 'private/family.json'
        settings = json.loads(family.read_text(encoding='utf-8'))
        settings['server']['url'] = 'https://192.168.1.20:8770'
        family.write_text(json.dumps(settings), encoding='utf-8')
        mark = json.loads((backup / 'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        mark['familySHA256'] = restore_check.digest(family)
        (backup / 'ALBUM-BACKUP.json').write_text(json.dumps(mark), encoding='utf-8')
        album = self.base / 'album'
        done = subprocess.run([sys.executable, '-B', str(home_album.ROOT / 'home_album.py'), '--restore', str(backup), '--folder', str(album)],
                              capture_output=True, timeout=300, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        said = done.stdout.decode('utf-8')
        self.assertEqual(done.returncode, 0, said + done.stderr.decode('utf-8', 'replace'))
        self.assertIn('start it with --https', said)
        self.assertIn(f'home_album.py --folder {album}', said)
        with mock.patch.object(home_album, 'SETTINGS', NO_FAMILY), self.assertRaisesRegex(SystemExit, 'uses HTTPS'):
            self.launch(album, None)                            # never back to an open connection by itself
        self.assertTrue((album / 'album.sqlite3').is_file())


class ContainerTests(unittest.TestCase):
    def test_a_restore_in_docker_needs_no_readers_and_no_settings(self):
        with (tempfile.TemporaryDirectory() as folder, mock.patch.object(container, 'READERS', Path(folder)),
              mock.patch.object(container, 'ALBUM', Path(folder)), mock.patch.object(container.os.path, 'ismount', return_value=True),
              mock.patch.object(container, 'prepare') as prepare, mock.patch.object(container.os, 'execv') as execv,
              mock.patch.object(container.signal, 'signal'), mock.patch.dict(os.environ, {'OURDAYS_HOME_ADDRESS': 'wrong'})):
            for given in (['--restore', '/data/backup'], ['--restore', ''], ['--restore=']):      # the empty ones are refused there
                container.main(given)
                self.assertEqual(execv.call_args.args[1][-3 - len(given):], [folder, '--container', 'published', *given])
        prepare.assert_not_called()


if __name__ == '__main__':
    unittest.main()
