"""What an app learns before it sends photos and videos again: hosting/known.py."""
import inspect
import json
import unittest

from hosting import known, video_backup, videos
from test_videos_base import VideoAlbum

EARLY, EDIT, LATE = '2026-07-04T10:00:00Z', '2026-07-05T10:00:00Z', '2026-07-06T10:00:00Z'
NOTHING = {'known': [], 'older': [], 'refused': []}


class KnownTests(VideoAlbum):
    def setUp(self):
        super().setUp()
        self.number = 0

    def arrived(self, item, status, *, rev=EDIT, media='video', code=None, reason=None, library='LIB-1', finished=True):
        """One item in a batch of its own, in the state the album left it in."""
        self.number += 1
        ident, batch = f'{self.number:032x}', self.new_batch(media, library)
        if media == 'video':
            self.change('INSERT INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) VALUES(?,?,?,?,?,1,1,?,?,?,0)',
                        ident, batch, 'v-1', 'clip.mov', ident * 2, status, json.dumps({'code': code} if code else {}), EDIT)
        else:
            self.change('INSERT INTO upload_files(id,batch,client,name,sha,status,payload) VALUES(?,?,?,?,?,?,?)',
                        ident, batch, 'p-1', 'photo.jpg', ident * 2, status, json.dumps({'reason': reason} if reason else {}))
        hint = known.photos.clean_hints(item, rev)
        self.change('INSERT INTO upload_hints(file,asset,rev) VALUES(?,?,?)', ident, hint['asset'], hint['rev'])
        self.change('UPDATE upload_batches SET published=? WHERE id=?', int(finished), batch)

    def told(self, *items, rev=EDIT, library='LIB-1', source='apple-photos'):
        status, answer = self.ask('/api/import/known', {'source': source, 'library': library, 'photos': [{'id': item, 'rev': rev} for item in items]})
        self.assertEqual(status, 200, answer)
        return answer

    def test_the_album_announces_it(self):
        self.assertIs(self.ask('/api/import/info')[1]['knownDetails'], True)

    def test_photos_and_videos_in_one_question(self):
        self.arrived('PHOTO', 'published', media='photo')
        self.arrived('VIDEO', 'published')
        self.assertEqual(self.told('NEW', 'VIDEO', 'PHOTO'), {**NOTHING, 'known': ['VIDEO', 'PHOTO']})

    def test_an_edit_after_the_import_is_older_and_an_earlier_one_is_known(self):
        self.arrived('PHOTO', 'published', media='photo')
        self.arrived('VIDEO', 'document')
        self.assertEqual(self.told('PHOTO', 'VIDEO', rev=LATE), {**NOTHING, 'older': ['PHOTO', 'VIDEO']})
        self.assertEqual(self.told('PHOTO', 'VIDEO', rev=EARLY), {**NOTHING, 'known': ['PHOTO', 'VIDEO']})
        self.arrived('PHOTO', 'published', media='photo', rev=LATE)         # both edits are on the album
        self.assertEqual(self.told('PHOTO', rev=LATE), {**NOTHING, 'known': ['PHOTO']})

    def test_every_state_of_a_video(self):
        for status in known.SEEN['video_files']:
            self.arrived(status, status)
        self.assertEqual(self.told(*known.SEEN['video_files'])['known'], list(known.SEEN['video_files']))
        self.assertEqual(set(videos.SETTLED) - set(known.SEEN['video_files']), set())
        for status in videos.WAITING:
            self.arrived(status, status)
        self.assertEqual(self.told(*videos.WAITING), NOTHING)

    def test_a_batch_nobody_finished_makes_nothing_known(self):
        self.arrived('PHOTO', 'ready', media='photo', finished=False)
        self.arrived('VIDEO', 'ready', finished=False)
        self.assertEqual(self.told('PHOTO', 'VIDEO'), NOTHING)
        self.assertEqual(self.told('PHOTO', 'VIDEO', rev=LATE), NOTHING)

    def test_refused_only_when_this_very_edit_can_never_be_used(self):
        for code in videos.REASONS:
            self.arrived(code, 'error', code=code)
        for number, reason in enumerate((*known.FORMAT, 'Could not process the file. Try exporting it as JPEG.')):
            self.arrived(f'P{number}', 'error', media='photo', reason=reason)
        items = (*videos.REASONS, 'P0', 'P1', 'P2')
        self.assertEqual(self.told(*items), {**NOTHING, 'refused': [
            {'id': 'format', 'reason': 'format'}, {'id': 'length', 'reason': 'length'}, {'id': 'unreadable', 'reason': 'unreadable'}, {'id': 'failed', 'reason': 'failed'},
            {'id': 'P0', 'reason': 'format'}, {'id': 'P1', 'reason': 'format'}]})
        self.assertEqual(self.told(*items, rev=LATE), NOTHING)              # a newer edit may work
        self.assertEqual(set(known.FINAL) | set(videos.AGAIN), set(videos.REASONS))

    def test_an_item_is_in_one_list_only(self):
        self.arrived('BOTH', 'published')
        self.arrived('BOTH', 'error', code='failed')
        self.assertEqual(self.told('BOTH'), {**NOTHING, 'known': ['BOTH']})
        self.arrived('EDITED', 'published')
        self.arrived('EDITED', 'error', rev=LATE, code='format')
        self.assertEqual(self.told('EDITED', rev=LATE), {**NOTHING, 'refused': [{'id': 'EDITED', 'reason': 'format'}]})

    def test_the_photo_check_still_says_the_same_sentences(self):
        """`refused` for photos goes by the stored sentence, so the two files must agree."""
        from hosting import uploads
        source = inspect.getsource(uploads.UploadStore)
        for sentence in known.FORMAT:
            self.assertIn(f"ValueError('{sentence}')", source)

    def test_another_library_learns_nothing(self):
        self.arrived('VIDEO', 'published')
        self.arrived('BAD', 'error', code='format')
        self.assertEqual(self.told('VIDEO', 'BAD', library='LIB-2'), NOTHING)
        self.assertEqual(self.told('VIDEO', 'BAD', source='google-takeout'), NOTHING)

    def test_a_copy_from_a_second_library_is_known_there(self):
        first = self.start(id='A/L0/001', rev=EDIT)[1]['video']
        self.send(first)
        self.change("UPDATE video_files SET status='published' WHERE id=?", first)
        other = self.new_batch(library='LIB-2')
        self.assertEqual(self.start(batch=other, id='B/L0/001', rev=EDIT)[1]['state'], 'received')     # nothing to send
        self.change('UPDATE upload_batches SET published=1')
        self.assertEqual(self.told('B/L0/001', library='LIB-2')['known'], ['B/L0/001'])
        self.assertEqual(self.told('A/L0/001')['known'], ['A/L0/001'])

    def test_a_video_that_a_restore_did_not_bring_is_asked_for_again(self):
        self.arrived('LOST', 'published')
        lost = f'{self.number:032x}'
        self.arrived('COPY', 'duplicate', library='LIB-2')
        self.change("UPDATE video_files SET details=? WHERE status='duplicate'", json.dumps({'duplicateOf': lost}))
        self.assertEqual((self.told('LOST')['known'], self.told('COPY', library='LIB-2')['known']), (['LOST'], ['COPY']))
        self.change("INSERT INTO settings(key,value,updated_at) VALUES(?,?,'')", video_backup.MISSING, json.dumps([lost]))
        for rev in (EDIT, LATE):
            self.assertEqual((self.told('LOST', rev=rev), self.told('COPY', rev=rev, library='LIB-2')), (NOTHING, NOTHING))
        for file in (self.root / f'uploads/originals/{lost}.mp4', self.store.videos.target(lost, 'play')):      # it came back
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(b'0')
        self.assertEqual((self.told('LOST')['known'], self.told('COPY', library='LIB-2')['known']), (['LOST'], ['COPY']))

    def test_a_full_question_and_one_too_many(self):
        self.arrived('N-1999', 'published')
        self.arrived('N-0', 'published', media='photo')
        self.assertEqual(self.told(*(f'N-{n}' for n in range(known.MOST)))['known'], ['N-0', 'N-1999'])
        for photos in ([{'id': 'A', 'rev': EDIT}] * (known.MOST + 1), [{'id': 'A'}], ['A'], 'A', [{'id': 'A', 'rev': 'noon'}], [{'id': '', 'rev': EDIT}]):
            self.assertEqual(self.ask('/api/import/known', {'source': 'apple-photos', 'library': 'LIB-1', 'photos': photos})[0], 400)


if __name__ == '__main__':
    unittest.main()
