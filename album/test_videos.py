"""A video on its way to the album (hosting/videos.py): pieces, lost connections, restarts, refusals. The bytes are
random: nothing here looks inside a video."""
from contextlib import closing
import errno
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import tracemalloc
import unittest
from unittest.mock import patch

from hosting import shared_edits, videos
from test_videos_base import PIECE, VIDEO, VideoAlbum

SCREENED = videos.Videos.screened       # before the tests replace it


class VideoTests(VideoAlbum):
    # --- the ordinary way

    def test_without_the_privacy_check_no_video_is_announced_or_taken(self):
        self.store.videos.screened = lambda: SCREENED(self.store.videos)        # the real answer; this album has no check
        told = self.ask('/api/import/info')[1]
        self.assertNotIn('video', told)
        self.assertIn('privacy check', told['videoUnavailable'])
        self.refused(self.ask('/api/import/batches', {'source': 'apple-photos', 'library': 'L', 'media': 'video'}), 'off')
        self.refused(self.start(), 'off')
        self.refused(self.piece('0' * 32, 0), 'off')
        self.new_batch('photo')

    def test_is_everything_ready_says_what_the_apps_are_told(self):
        def point():
            return next(p for p in json.loads(self.as_admin('/api/admin/ready')[1])['points'] if p['id'] == 'videos')
        self.assertEqual(point(), {'id': 'videos', 'state': 'done'})
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'no-hdr'})):
            self.assertEqual(point(), {'id': 'videos', 'state': 'done', 'paleHdr': True})
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'missing'})):
            told = self.ask('/api/import/info')[1]['videoUnavailable']
            self.assertIn('FFmpeg', told)
            self.assertEqual(point(), {'id': 'videos', 'state': 'off', 'reason': told})
        with patch.object(videos.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(10, 0, videos.RESERVE)):
            self.assertEqual(self.ask('/api/import/info')[1]['video']['freeBytes'], 0)
            self.assertEqual(point(), {'id': 'videos', 'state': 'needs'})
        with patch.object(videos.shutil, 'disk_usage', side_effect=OSError('gone')):
            self.assertEqual(point(), {'id': 'videos', 'state': 'unknown'})

    def test_ffmpeg_is_checked_when_the_album_starts_and_not_when_an_app_asks(self):
        asked = threading.Event()
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: asked.set() or {'state': 'ready'})):
            self.restart()
            self.assertTrue(asked.wait(10))

    def test_the_album_names_only_the_old_formats_that_its_ffmpeg_reads(self):
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'ready', 'old': ['avi', '3gp']})):
            self.assertEqual(self.ask('/api/import/info')[1]['video']['formats'], ['mov', 'mp4', 'm4v', 'avi', '3gp'])

    def test_an_app_may_say_when_the_file_was_changed(self):
        self.assertIs(self.ask('/api/import/info')[1]['video']['fileTime'], True)
        video = self.start(fileTime='2005-07-01T18:30:00+03:00')[1]['video']
        self.assertEqual(json.loads(self.row(video)['details']), {'fileTime': '2005-07-01T18:30:00+03:00'})

    def test_a_video_arrives_in_pieces(self):
        told = self.ask('/api/import/info')[1]
        self.assertEqual(told['contract'], 2)
        self.assertEqual({key: told['video'][key] for key in ('version', 'maxBytes', 'maxBatch', 'chunkBytes', 'formats')},
                         {'version': 1, 'maxBytes': 4 * 1024 ** 3, 'maxBatch': 20, 'chunkBytes': 8 * 1024 ** 2, 'formats': ['mov', 'mp4', 'm4v']})
        self.assertGreaterEqual(told['video']['freeBytes'], 0)
        status, answer = self.start(id='D4/L0/001', rev='2026-07-04T18:30:00Z', taken='2026-07-04T20:30:00-05:00',
                                    location='0.5000,-30.5000', seconds=62.4)
        video = answer['video']
        self.assertEqual((status, answer), (201, {'video': video, 'state': 'receiving', 'offset': 0}))
        self.assertEqual(self.piece(video, 0), (202, {'state': 'receiving', 'offset': PIECE}))
        self.assertEqual(self.start(), (200, {'video': video, 'state': 'receiving', 'offset': PIECE}))
        self.send(video, first=PIECE)
        self.assertEqual(self.file(video).read_bytes(), VIDEO)
        self.assertEqual(self.start(), (200, {'video': video, 'state': 'received', 'offset': len(VIDEO)}))
        row = self.checked(video)
        self.assertEqual((row['status'], json.loads(row['details'])), ('queued', {'seconds': 62.4, 'taken': '2026-07-04T20:30:00-05:00'}))
        with closing(self.store.connect()) as db:
            hint = db.execute('SELECT * FROM upload_hints WHERE file=?', (video,)).fetchone()
        self.assertEqual((hint['asset'], hint['taken'], hint['lat'], hint['lon']), ('D4/L0/001', '2026-07-04T20:30:00', .5, -30.5))
        self.assertEqual(self.store.videos.turns, {})

    def test_a_piece_out_of_place_gets_the_right_place(self):
        video = self.start()[1]['video']
        self.piece(video, 0)
        for first in (0, 2 * PIECE):            # a lost answer, and a piece too early
            answer = self.piece(video, first)
            self.refused(answer, 'offset', 409)
            self.assertEqual(answer[1]['offset'], PIECE)
        self.send(video, first=PIECE)
        self.assertEqual(self.file(video).read_bytes(), VIDEO)
        # The answer to the last piece was lost: the album says again that it has everything.
        self.assertEqual(self.piece(video, 3 * PIECE), (202, {'state': 'received', 'offset': len(VIDEO)}))

    def test_a_refused_piece_of_full_size_still_gets_its_answer(self):
        """The app is still sending when the album knows the answer. A closed connection would lose it."""
        content = bytes(2 * videos.CHUNK)
        video = self.start(content)[1]['video']
        for _ in range(3):
            self.refused(self.piece(video, videos.CHUNK, content, videos.CHUNK), 'offset', 409)

    def test_wrong_pieces_are_refused(self):
        video = self.start()[1]['video']
        size = len(VIDEO)
        for said in ('', 'bytes 0-1/2', f'bytes 1-{PIECE + 1}/{size}', f'bytes 0-{PIECE - 1}/*', f'bytes {size}-{size + PIECE - 1}/{size}'):
            with self.subTest(said):
                self.assertEqual(self.piece(video, 0, said=said)[0], 400)
        self.refused(self.piece(video, 0, VIDEO + b'more'), 'changed')
        with patch.object(videos, 'CHUNK', PIECE - 1):
            self.assertEqual(self.piece(video, 0)[0], 400)
        self.assertEqual(self.ask(f'/api/import/batches/{self.batch}/videos/{video}/bytes', {})[0], 415)
        self.assertEqual(self.ask(f'/api/import/batches/{self.batch}/videos/{video}/other', {})[0], 404)
        self.refused(self.piece(video, 0, batch='0' * 32), 'gone', 404)
        self.assertEqual(self.row(video)['offset'], 0)

    def test_the_details_of_a_video_are_checked(self):
        for wrong in ({'client': 'a b'}, {'client': None}, {'name': ' '}, {'size': 0}, {'size': True}, {'size': '5'}, {'sha256': 'A' * 64},
                      {'id': 'A'}, {'id': 5, 'rev': '2026-07-04T18:30:00Z'}, {'location': '95,0'}, {'taken': 'today'},
                      {'seconds': -1}, {'seconds': '62'}, {'seconds': 10 ** 9}, {'title': 'Seaside'},
                      {'fileTime': '2005-07-01T18:30:00'}, {'fileTime': 'soon'}, {'fileTime': 7}):
            with self.subTest(wrong):
                self.assertEqual(self.start(**wrong)[0], 400)
        self.assertEqual(self.ask(f'/api/import/batches/{self.batch}/videos', b'{"seconds": NaN}', {'Content-Type': 'application/json'})[0], 400)
        self.assertEqual(self.start(batch='0' * 32)[0], 404)
        self.assertEqual(list((self.root / 'uploads/raw').iterdir()), [])

    # --- when something breaks

    def test_a_restart_in_the_middle_of_a_piece(self):
        video = self.start()[1]['video']
        self.piece(video, 0)
        self.half_a_piece(video, PIECE).close()
        self.restart()
        self.assertEqual(self.start(), (200, {'video': video, 'state': 'receiving', 'offset': PIECE}))
        self.send(video, first=PIECE)
        self.assertEqual(self.file(video).read_bytes(), VIDEO)

    def test_a_phone_that_comes_back_does_not_wait_for_its_old_connection(self):
        video = self.start()[1]['video']
        old = self.half_a_piece(video)
        self.send(video)
        old.sendall(b'\0' * (PIECE - PIECE // 2))           # it wakes up, too late
        self.assertIn(b' 400 ', old.recv(100))
        self.assertEqual(self.file(video).read_bytes(), VIDEO)

    def test_a_changed_file_needs_a_new_client_id(self):
        video = self.start()[1]['video']
        other = VIDEO[:-1] + b'?'
        self.refused(self.start(other), 'changed')
        self.refused(self.start(VIDEO + b'?'), 'changed')
        status, answer = self.start(other, client='v-2')
        self.assertEqual(status, 201)
        self.assertNotEqual(answer['video'], video)

    def test_two_apps_at_once(self):
        answers = []
        apps = [threading.Thread(target=lambda: answers.append(self.start())) for _ in range(6)]
        for app in apps: app.start()
        for app in apps: app.join()
        self.assertEqual(sorted(status for status, _ in answers), [200] * 5 + [201])
        self.assertEqual(len({answer['video'] for _, answer in answers}), 1)
        # The same video from a second library travels on its own. Nobody waits for the other's connection.
        second = self.new_batch(library='LIB-2')
        mine, theirs = answers[0][1]['video'], self.start(batch=second)[1]['video']
        self.assertNotEqual(mine, theirs)
        senders = [threading.Thread(target=self.send, args=(mine,)), threading.Thread(target=self.send, args=(theirs, VIDEO, 0, second))]
        for sender in senders: sender.start()
        for sender in senders: sender.join()
        self.assertEqual(self.file(mine).read_bytes(), self.file(theirs).read_bytes())
        for video in (mine, theirs):
            self.checked(video)

    def test_a_copy_costs_no_upload_and_the_answer_does_not_tell_why(self):
        video = self.start()[1]['video']
        self.send(video)
        for number, status in enumerate(('received', *videos.SETTLED)):
            self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
            code, answer = self.start(client=f'copy-{number}')
            with self.subTest(status):
                if status == 'received':        # not checked yet: nobody knows whether those bytes are right
                    self.assertEqual(answer['state'], 'receiving')
                    self.cancel(answer['video'])
                    continue
                self.assertEqual((code, answer), (201, {'video': answer['video'], 'state': 'received', 'offset': len(VIDEO)}))
                self.assertFalse(self.file(answer['video']).exists())
                self.assertEqual(self.row(answer['video'])['status'], 'removed' if status in ('removed', 'deleted') else 'duplicate')
        self.change('DELETE FROM video_files')
        self.change("INSERT INTO removed_photos(id,sha,at) VALUES('upload-x',?,'')", hashlib.sha256(VIDEO).hexdigest())
        self.assertEqual(self.start()[1]['state'], 'received')

    def test_a_full_disk_stops_videos_and_the_transfer_continues_later(self):
        def free(amount):
            return patch.object(videos.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(0, 0, amount))
        needed = videos.RESERVE + len(VIDEO) + 62 * videos.COPY_RATE
        with free(needed - 1):
            self.refused(self.start(seconds=62), 'space')
        self.assertEqual(list((self.root / 'uploads/raw').iterdir()), [])
        with free(needed):
            video = self.start(seconds=62)[1]['video']
            # The next video must also leave room for the rest of this one and for its copy.
            self.assertEqual(self.ask('/api/import/info')[1]['video']['freeBytes'], 0)
            self.refused(self.start(client='v-2', seconds=1), 'space')
        with free(videos.RESERVE_LATE):
            self.refused(self.piece(video, 0), 'space')
        with patch.object(videos.os, 'fsync', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            self.refused(self.piece(video, 0), 'space')
        self.assertEqual(self.row(video)['offset'], 0)
        self.send(video)
        self.assertEqual(self.file(video).read_bytes(), VIDEO)

    # --- batches and limits

    def test_a_batch_takes_one_kind(self):
        photos = self.new_batch('photo')
        self.refused(self.start(batch=photos), 'kind')
        self.refused(self.ask(f'/api/uploads/batches/{self.batch}/files', b'photo', {'X-Upload-Id': 'p-1'}), 'kind')
        older = self.ask('/api/import/batches', {'source': 'apple-photos', 'library': 'L'})[1]['id']
        self.refused(self.start(batch=older), 'kind')
        for wrong in ('both', None, 1):
            self.assertEqual(self.ask('/api/import/batches', {'source': 'apple-photos', 'library': 'L', 'media': wrong})[0], 400)
        self.change('UPDATE upload_batches SET published=1 WHERE id=?', self.batch)
        self.assertEqual(self.start()[0], 400)

    def test_limits(self):
        self.refused(self.start(size=videos.MAX_BYTES + 1), 'size')
        self.change("INSERT INTO settings VALUES('video.maxBytes',?,'')", str(len(VIDEO) - 1))
        self.assertEqual(self.ask('/api/import/info')[1]['video']['maxBytes'], len(VIDEO) - 1)
        self.refused(self.start(), 'size')
        self.change("DELETE FROM settings WHERE key='video.maxBytes'")
        for number in range(videos.MAX_BATCH):
            self.assertEqual(self.start(client=f'n-{number}')[0], 201)
        self.assertEqual(self.start()[0], 400)
        self.assertEqual(self.start(client='n-0')[0], 200)

    def test_cancel_removes_the_bytes_also_while_they_arrive(self):
        video = self.start(id='D4/L0/001', rev='2026-07-04T18:30:00Z')[1]['video']
        old = self.half_a_piece(video)
        self.assertEqual(self.cancel(video), (200, {'ok': True}))
        old.sendall(b'\0' * (PIECE - PIECE // 2))
        self.assertIn(b' 400 ', old.recv(100))
        self.assertIsNone(self.row(video))
        if os.name != 'nt':                     # Windows keeps it until the next start of the album
            self.assertFalse(self.file(video).exists())
        self.refused(self.piece(video, 0), 'gone', 404)
        self.refused(self.cancel(video), 'gone', 404)
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM upload_hints').fetchone()[0], 0)
        whole = self.start()[1]['video']
        self.send(whole)
        self.assertEqual(self.cancel(whole)[0], 400)
        self.assertTrue(self.file(whole).exists())

    def test_a_transfer_without_new_bytes_is_deleted_after_seven_days(self):
        old, fresh, done = (self.start(client=name)[1]['video'] for name in ('old', 'fresh', 'done'))
        self.send(done)
        for video, days in ((old, 7.01), (fresh, 6.9), (done, 30)):
            self.change('UPDATE video_files SET touched=? WHERE id=?', time.time() - days * 86400, video)
        self.start(client='next')
        self.refused(self.piece(old, 0), 'gone', 404)
        self.assertFalse(self.file(old).exists())
        self.assertEqual(self.piece(fresh, 0)[0], 202)
        self.assertTrue(self.file(done).exists())

    def test_a_start_puts_rows_and_files_in_order(self):
        kept, short, lost = (self.start(client=name)[1]['video'] for name in ('kept', 'short', 'lost'))
        for video in (kept, short, lost):
            self.piece(video, 0)
        self.stop()
        os.truncate(self.file(short), PIECE - 1)
        self.file(lost).unlink()
        orphan, other = self.file('f' * 32), self.root / 'uploads/raw/notes.video.part'
        orphan.write_bytes(b'x')
        other.write_bytes(b'x')
        self.open_album()
        self.assertFalse(orphan.exists())
        self.assertTrue(other.exists(), 'not a name of ours')
        self.refused(self.piece(short, PIECE), 'gone', 404)
        self.refused(self.piece(lost, PIECE), 'gone', 404)
        self.send(kept, first=PIECE)
        self.file(self.start(client='gone')[1]['video']).unlink()       # while the album runs
        self.refused(self.piece(self.start(client='gone')[1]['video'], 0), 'gone', 404)
        self.assertEqual(self.start(client='gone')[0], 201)

    def test_a_stop_before_the_bytes_of_a_refused_video_are_gone(self):
        video = self.start()[1]['video']
        with patch.object(videos.Videos, 'remove_files', lambda self, ident: None):
            self.send(video, VIDEO[:-1] + b'?')
            self.checked(video, 'error')
            self.stop()
        self.assertTrue(self.file(video).exists())
        self.open_album()
        self.assertFalse(self.file(video).exists())

    # --- the whole file, and the batch

    def checked(self, video, status='queued'):
        self.until(lambda: self.row(video)['status'] == status)
        return self.row(video)

    def finish(self, *clients, batch=None):
        return self.ask(f'/api/import/batches/{batch or self.batch}/finish', self.manifest(*clients))

    @staticmethod
    def manifest(*clients, **more):
        return {'photos': [{'id': client, 'members': [], 'recognize': True} for client in clients], **more}

    def test_a_video_that_arrived_right_waits_for_the_next_step(self):
        video = self.start()[1]['video']
        self.send(video)
        self.checked(video)
        self.assertEqual(self.file(video).read_bytes(), VIDEO)
        self.assertEqual(self.listed(), {'v-1': {'file': video, 'name': 'clip.mov', 'status': 'queued'}})
        self.assertEqual(self.start(), (200, {'video': video, 'state': 'received', 'offset': len(VIDEO)}))

    def test_a_wrong_checksum_is_found_and_the_same_file_can_be_sent_again(self):
        said = hashlib.sha256(VIDEO).hexdigest()
        other = VIDEO[:-1] + bytes([VIDEO[-1] ^ 1])
        video = self.start(id='D4/L0/001', rev='2026-07-04T18:30:00Z')[1]['video']
        self.send(video, other)
        self.checked(video, 'error')
        self.until(lambda: not self.file(video).exists())
        item = self.listed()['v-1']
        self.assertEqual((item['status'], item['code']), ('error', 'checksum'))
        self.assertTrue(item['reason'])
        status, answer = self.start(id='D4/L0/001', rev='2026-07-04T18:30:00Z')
        self.assertEqual((status, answer['state'], answer['offset']), (201, 'receiving', 0))
        self.send(answer['video'])
        self.assertEqual(self.checked(answer['video'])['sha256'], said)
        self.assertEqual(list(self.listed()), ['v-1'])
        with closing(self.store.connect()) as db:
            self.assertEqual([row[0] for row in db.execute('SELECT file FROM upload_hints')], [answer['video']])

    def test_a_restart_during_the_check_begins_it_again(self):
        with patch.object(self.store.videos, 'digest', return_value=''):       # as when the album stops in the middle
            video = self.start()[1]['video']
            self.send(video)
            self.stop()
        self.open_album()
        self.checked(video)

    def test_the_same_video_from_two_libraries_is_kept_once(self):
        other = self.new_batch(library='LIB-2')
        first, second = self.start()[1]['video'], self.start(batch=other)[1]['video']
        self.send(first)
        self.checked(first)
        self.change("UPDATE video_files SET status='ready' WHERE id=?", first)
        self.send(second, batch=other)
        self.assertEqual(json.loads(self.checked(second, 'duplicate')['details'])['duplicateOf'], first)
        self.until(lambda: not self.file(second).exists())
        self.assertEqual(self.listed(other), {'v-1': {'file': second, 'status': 'duplicate'}})
        third = self.start(client='v-3')[1]['video']
        self.assertEqual(self.row(third)['status'], 'duplicate')

    def test_a_file_that_cannot_be_read_is_tried_again_and_then_asked_for_again(self):
        self.enterContext(patch('hosting.error_log.report'))
        checks, digest = self.store.videos, self.store.videos.digest
        with patch.object(checks, 'digest', side_effect=OSError('disk')) as read:
            video = self.start()[1]['video']
            self.send(video)
            self.until(lambda: video in checks.postponed)
            self.assertEqual(self.row(video)['status'], 'received')
            self.assertFalse(checks.check_next(), 'not at once')
            for tries in range(2, videos.TRIES + 1):
                self.assertEqual(checks.postponed[video][0], tries - 1)
                checks.postponed[video][1] = 0
                self.assertTrue(checks.check_next())
            self.assertEqual(read.call_count, videos.TRIES)
        self.assertEqual(self.listed()['v-1']['code'], 'storage')
        self.assertEqual(self.start()[0], 201)

    def test_a_stored_file_that_is_gone_at_the_start_is_asked_for_again(self):
        video = self.start()[1]['video']
        self.send(video)
        self.checked(video)
        self.stop()
        self.file(video).unlink()
        self.open_album()
        self.assertEqual(self.listed()['v-1']['code'], 'storage')

    def test_finish_and_the_queue_wait_for_every_video(self):
        run = 'ab' * 16
        video = self.start()[1]['video']
        self.assertEqual(self.listed()['v-1'], {'file': video, 'name': 'clip.mov', 'status': 'receiving', 'offset': 0})
        queue = lambda: self.ask(f'/api/import/batches/{self.batch}/queue', self.manifest('v-1', run=run))
        for answer in (self.finish('v-1'), queue()):
            self.assertEqual(answer, (400, {'error': 'Wait until all videos have arrived'}))
        self.send(video)
        self.checked(video)
        self.assertEqual(self.finish('v-1'), (400, {'error': 'Wait until all files have been checked'}))
        self.assertEqual(queue()[0], 202)
        self.assertEqual(self.start(client='v-2')[0], 400, 'the batch is closed')
        self.assertFalse(self.store.dispatch.step(self.store, self.server.admin.import_finish))
        progress = lambda: self.ask('/api/import/runs/status', {'run': run})[1]
        self.assertEqual((progress()['total'], progress()['checked'], progress()['added']), (1, 0, 0))
        self.change("UPDATE video_files SET status='duplicate' WHERE id=?", video)
        self.store.wake.set()
        self.until(lambda: progress()['alreadyInAlbum'] == 1)
        self.assertEqual(progress()['checked'], 1)

    def discard(self, run):
        """The administrator gives up an import that could not be finished five times."""
        run = hashlib.sha256(run.encode()).hexdigest()
        with closing(self.store.connect()) as db:
            shown = self.store.dispatch.snapshot(db, run, admin_view=True)
        return self.store.dispatch.resolve_blocked(self.server.admin, self.store, {
            'action': 'dismiss', 'dispatchId': shown['dispatchId'], 'ticket': shown['dispatchTicket'], 'confirmed': True})

    def test_transfers_of_a_discarded_import_go_at_once(self):
        run, checks = 'cd' * 16, self.store.videos
        late, done = self.start()[1]['video'], self.start(client='v-2')[1]['video']
        self.piece(late, 0)
        self.send(done)
        self.checked(done)
        row, other = self.row(late), self.start(batch=self.new_batch())[1]['video']
        self.change("UPDATE video_files SET status='error' WHERE id=?", late)       # the queue takes a batch only when all arrived
        self.assertEqual(self.ask(f'/api/import/batches/{self.batch}/queue', self.manifest('v-1', 'v-2', run=run))[0], 202)
        self.change("UPDATE video_files SET status='receiving' WHERE id=?", late)
        self.change('UPDATE import_dispatch SET attempts=5')
        with self.assertRaisesRegex(ValueError, 'have been checked'):
            self.discard(run)
        self.change("UPDATE video_files SET status='similar' WHERE id=?", done)
        with patch.object(checks, 'sweep'):                     # the album stops before it has removed them
            self.discard(run)
        self.refused(self.piece(late, PIECE), 'gone', 404)
        self.assertEqual(self.start()[0], 404)
        self.assertTrue(self.file(late).exists())
        self.restart()
        self.assertEqual((self.row(late), self.file(late).exists()), (None, False))
        self.assertEqual((self.row(done)['status'], self.row(other)['status']), ('dismissed', 'receiving'))
        self.change('UPDATE import_dispatch SET result=NULL')   # once more, without the stop
        self.change("UPDATE upload_batches SET published=0,payload=json_remove(payload,'$.discarded')")
        self.change(f"INSERT INTO video_files VALUES({','.join('?' * len(row))})", *row)
        self.file(late).write_bytes(VIDEO[:PIECE])
        self.change('UPDATE import_dispatch SET attempts=5')
        self.discard(run)
        self.assertEqual((self.row(late), self.file(late).exists()), (None, False))

    def test_videos_of_a_batch_nobody_finishes_are_deleted_after_thirty_days(self):
        run, batches = 'ef' * 16, {name: self.new_batch() for name in ('left', 'fresh', 'queued')}
        kept = {name: self.start(batch=batch)[1]['video'] for name, batch in batches.items()}
        for name, video in kept.items():
            self.send(video, batch=batches[name])
            self.checked(video)
        self.assertEqual(self.ask(f"/api/import/batches/{batches['queued']}/queue", self.manifest('v-1', run=run))[0], 202)
        second = self.start(client='v-2', batch=batches['fresh'])[1]['video']
        for video in kept.values():
            self.change('UPDATE video_files SET touched=? WHERE id=?', time.time() - 30.01 * 86400, video)
        self.change('UPDATE video_files SET touched=? WHERE id=?', time.time() - 6 * 86400, second)
        self.store.videos.expire()
        self.assertEqual((self.row(kept['left']), self.file(kept['left']).exists()), (None, False))
        for name in ('fresh', 'queued'):
            self.assertTrue(self.row(kept[name]) and self.file(kept[name]).exists(), name)
        self.assertEqual(self.start(batch=batches['left'])[1]['state'], 'receiving', 'the app can begin again')

    def test_finish_counts_what_became_of_each_video(self):
        clients = {'copy': 'duplicate', 'gone': 'removed', 'bad': 'error', 'held': 'similar'}
        for client, status in clients.items():
            self.change('UPDATE video_files SET status=? WHERE id=?', status, self.start(client=client)[1]['video'])
        counts = {'added': 0, 'alreadyInAlbum': 2, 'waiting': 1, 'failed': 2, 'events': []}
        self.assertEqual(self.finish(*clients, 'never-sent'), (200, counts))
        self.assertEqual(self.finish(*clients, 'never-sent'), (200, counts), 'asking again changes nothing')
        self.assertEqual({item.get('name') for item in self.listed().values()}, {None})
        self.assertEqual(self.start(client='late')[0], 400)

    # --- playing and deleting

    def arrived(self, client='v-1'):
        video = self.start(client=client)[1]['video']
        self.send(video)
        self.checked(video)
        return video

    def test_a_video_plays_from_any_place(self):
        video = self.arrived()
        item = self.in_album(video)
        shown = json.loads(self.fetch('/api/library/year/2026')[1])['events'][0]['photos'][0]
        self.assertEqual({key: shown.get(key) for key in ('media', 'seconds', 'play')}, {key: item[key] for key in ('media', 'seconds', 'play')})
        status, body, headers = self.fetch(item['play'])
        self.assertEqual((status, body, headers['Content-Type'], headers['Accept-Ranges']), (200, b'0123456789', 'video/mp4', 'bytes'))
        self.assertEqual(headers['Cache-Control'], 'private, no-store')
        for asked, wanted, place in (('bytes=0-1', b'01', 'bytes 0-1/10'), ('bytes=7-', b'789', 'bytes 7-9/10'), ('bytes=-2', b'89', 'bytes 8-9/10'),
                                     ('bytes=4-99', b'456789', 'bytes 4-9/10')):
            status, body, headers = self.fetch(item['play'], {'Range': asked})
            self.assertEqual((status, body, headers['Content-Range']), (206, wanted, place))
        for wrong in ('bytes=10-', 'bytes=5-2', 'bytes=-0', 'bytes=0-1,4-5', 'words'):
            self.assertEqual(self.fetch(item['play'], {'Range': wrong})[:2], (416, b''), wrong)
        self.assertEqual(self.fetch(item['thumb'])[:2], (200, b'thumb'))
        self.assertEqual(self.fetch(item['src'].replace('full', 'print'))[0], 404, 'a poster is no photo to print')

    def test_who_may_see_a_video(self):
        video = self.arrived()
        item = self.in_album(video)
        private = item['play'].replace('/api/', '/api/admin/')
        family = lambda: (self.fetch(item['play'])[0], self.fetch(item['thumb'])[0], self.fetch(item['play'] + '?batch=' + self.batch)[0])
        admin = lambda: (self.as_admin(private)[0], self.as_admin(private.replace('play', 'thumb'))[0])
        self.assertEqual((family(), admin(), self.fetch(private)[0]), ((200, 200, 200), (200, 200), 401))
        for status, wanted in (('similar', 200), ('ready', 200), ('document', 200), ('dismissed', 200), ('queued', 404), ('processing', 404),
                               ('received', 404), ('error', 404), ('deleted', 404), ('removed', 404)):
            self.change('UPDATE video_files SET status=? WHERE id=?', status, video)
            self.assertEqual((family(), admin()), ((404, 404, 404), (wanted, wanted)), status)
        self.change("UPDATE video_files SET status='published' WHERE id=?", video)
        self.assertEqual(self.as_admin('/api/admin/events/day-1', {'hiddenPhotos': [item['id']], 'revision': 0})[0], 200)
        self.assertEqual((family(), admin()), ((404, 404, 404), (200, 200)), 'hidden by a parent')
        shown, = [photo for year in json.loads(self.as_admin('/api/admin/hidden')[1])['years'] for event in year['events'] for photo in event['photos']]
        self.assertEqual((shown['play'], shown['seconds']), (private, item['seconds']), 'the page can play it before somebody deletes it')
        self.store.videos.target(video, 'play').unlink()
        self.assertEqual(self.as_admin(private)[0], 404)

    def test_deleted_for_good_leaves_nothing_and_stays_out(self):
        video = self.arrived()
        item = self.in_album(video)
        self.change("INSERT OR REPLACE INTO upload_hints VALUES(?,'asset-1','1','2026-07-04T20:30:00',.5,-30.5)", video)
        self.assertEqual(self.as_admin('/api/admin/events/day-1', {'hiddenPhotos': [item['id']], 'revision': 0})[0], 200)
        status, body, _ = self.as_admin('/api/admin/delete', {'photo': item['id'], 'confirm': item['id']})
        self.assertEqual(status, 200, body)
        self.assertEqual([str(path) for path in (self.root / 'uploads').rglob(f'*{video}*') if '.part' not in path.name], [])
        self.assertEqual((self.row(video)['status'], self.row(video)['details']), ('deleted', '{}'))
        with closing(self.store.connect()) as db:
            self.assertEqual(tuple(db.execute('SELECT taken,lat,lon FROM upload_hints WHERE file=?', (video,)).fetchone()), (None, None, None))
        self.assertEqual(self.as_admin(item['play'].replace('/api/', '/api/admin/'))[0], 404)
        again = self.start(client='v-2', batch=self.new_batch(library='LIB-2'))[1]
        self.assertEqual((again['state'], self.row(again['video'])['status']), ('received', 'removed'))
        self.change('DELETE FROM video_files')          # the record outlives the row
        again = self.start(client='v-3')[1]
        self.assertEqual(self.row(again['video'])['status'], 'removed')

    def test_deletion_is_finished_after_a_stop(self):
        video = self.arrived()
        item = self.in_album(video)
        self.as_admin('/api/admin/events/day-1', {'hiddenPhotos': [item['id']], 'revision': 0})
        with patch.object(self.store, 'unlink_deleted_files'):
            self.assertEqual(self.as_admin('/api/admin/delete', {'photo': item['id'], 'confirm': item['id']})[0], 200)
        self.assertTrue(self.store.videos.target(video, 'play').exists())
        self.restart()
        self.assertEqual(list((self.root / 'uploads').rglob(f'*{video}*')), [])

    # --- the rest of the album

    def test_memory_stays_small(self):
        size = videos.CHUNK

        class Endless(io.RawIOBase):
            largest = 0

            def read(self, count=-1):
                Endless.largest = max(Endless.largest, count)
                return bytes(count)
        video = self.start(size=3 * size)[1]['video']
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        for first in (0, size, 2 * size):
            self.store.videos.receive(self.batch, video, f'bytes {first}-{first + size - 1}/{3 * size}', Endless(), size)
        self.assertLess(tracemalloc.get_traced_memory()[1], 2 * 1024 ** 2)
        self.assertEqual(Endless.largest, videos.BLOCK)
        self.assertEqual(self.row(video)['status'], 'received')

    def test_an_older_album_gets_the_table_and_an_older_version_refuses_the_new_database(self):
        path = self.root / 'older.sqlite3'
        with patch.object(shared_edits, 'SCHEMA_VERSION', 17):
            shared_edits.Store(self.web, path)
            with closing(sqlite3.connect(path)) as db:
                self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='video_files'").fetchone())
        shared_edits.Store(self.web, path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 18)
            self.assertEqual(db.execute('SELECT count(*) FROM video_files').fetchone()[0], 0)
        with patch.object(shared_edits, 'SCHEMA_VERSION', 17), self.assertRaisesRegex(RuntimeError, 'database version 18'):
            shared_edits.Store(self.web, path)

    def test_a_backup_does_not_promise_bytes_it_does_not_have(self):
        open_, ready = self.start(id='A', rev='2026-07-04T18:30:00Z')[1]['video'], self.start(client='v-2')[1]['video']
        self.in_album(ready)
        disk = self.base / 'disk'
        disk.mkdir()
        self.server.backup.family_path = Path(__file__).resolve().parent / 'fixtures/lantern-bay-family.json'
        self.server.backup.set_folder(str(disk))
        result = self.server.backup.run()
        self.assertTrue(result['ok'], result)
        mark = json.loads((disk / 'album-backup/ALBUM-BACKUP.json').read_text(encoding='utf-8'))
        with closing(sqlite3.connect(disk / 'album-backup/database' / mark['database'])) as db:
            self.assertEqual(db.execute('SELECT id FROM video_files').fetchall(), [(ready,)])
            self.assertEqual(db.execute('SELECT count(*) FROM upload_hints').fetchone()[0], 0)
        self.assertEqual(self.row(open_)['status'], 'receiving', 'the album itself goes on')


if __name__ == '__main__':
    unittest.main()
