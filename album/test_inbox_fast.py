"""Old-vs-new equivalence tests for /api/admin/inbox and Sort imports (/api/admin/held) speedups (#703)."""
import contextlib
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import home_album
from hosting import home_refs, inbox_fast, shared_edits, trip_evidence, trip_questions, uploads as uploads_mod


def _old_album_index(admin):
    hidden = admin.hidden_ids()
    index = {}
    for event in admin.store.events():
        if event.get('deleted'):
            continue
        for photo in event['photos']:
            index.setdefault(photo['id'], (event, photo, photo['id'] in hidden))
    return index


def _old_current_matches(admin, rows, index):
    missing = [i['id'] for i in rows if i['status'] == 'similar' and (i['twin'] not in index or index[i['twin']][2])]
    if not missing:
        return {}, 0
    def bands(bits):
        for j in range(9):
            yield (j, (bits >> (7 * j)) & (255 if j == 8 else 127))
    seen, matches, queries, buckets = set(), {}, {}, {}
    with contextlib.closing(admin.store.uploads.connect()) as db:
        for ident in missing:
            row = db.execute("SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=? AND status='similar'", (ident,)).fetchone()
            if not row or not row[0]:
                continue
            fp = json.loads(row[0])
            bits = int(fp['hash'], 16)
            queries[ident] = (bits, fp)
            for part in bands(bits):
                buckets.setdefault(part, []).append(ident)
        for other, h, body in db.execute(
            "SELECT id,json_extract(payload,'$.hash'),payload FROM photo_fingerprints "
            "UNION ALL SELECT 'upload-'||id,json_extract(payload,'$.fingerprint.hash'),json_extract(payload,'$.fingerprint') "
            "FROM upload_files WHERE status='published'"
        ):
            if not h or other not in index or index[other][2]:
                continue
            seen.add(other)
            bits = int(h, 16)
            candidate = None
            for ident in {i for part in bands(bits) for i in buckets.get(part, ())}:
                code, q = queries[ident]
                if (bits ^ code).bit_count() > 8:
                    continue
                if candidate is None:
                    candidate = json.loads(body)
                score = uploads_mod.similarity(q, candidate)
                if score is not None and (ident not in matches or score < matches[ident][0]):
                    matches[ident] = (score, other)
    return {k: p for k, (_, p) in matches.items()}, len(seen)


def _old_trip_metadata(db):
    return {'upload-' + key: (camera, error) for key, camera, error in db.execute("""
        SELECT id,json_extract(payload,'$.cameraKey'),json_extract(payload,'$.gpsErrorM')
          FROM upload_files WHERE (payload LIKE '%"cameraKey"%' OR payload LIKE '%"gpsErrorM"%')
          AND status IN ('published','ready','similar','document')""")}


class InboxFastEquivalenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        fam = root / 'family.json'
        fam.write_text(json.dumps({
            'site': {'title': {'en': 'Our Days', 'uk': 'Наші дні'}, 'caption': {'en': 'Test', 'uk': 'Тест'},
                     'languages': ['en', 'uk'], 'sourceLanguage': 'en'},
            'members': [{'id': 'anna', 'name': {'en': 'Anna', 'uk': 'Анна'}, 'aliases': ['Anna'], 'group': 'family'}],
            'homes': [{'id': 'lisbon', 'name': 'Lisbon', 'place': 'Lisbon, Portugal', 'lat': 38.7223, 'lon': -9.1393,
                       'from': None, 'until': None}],
            'grouping': {'awayKm': 60, 'bridgeKm': 300, 'coastKm': 25, 'weeklyHomeGroups': True},
        }), encoding='utf-8')
        album_dir = root / 'album'
        album_dir.mkdir()
        self.server, _ = home_album.build(album_dir, fam, port=0, this_computer_only=True,
                                          document_check=lambda p: {'suspected': False, 'reason': ''})
        self.addCleanup(self.server.uploads.close)
        self.addCleanup(self.server.server_close)
        self.admin = self.server.admin
        self.db_path = album_dir / 'album.sqlite3'
        self._seed()

    def _seed(self):
        with contextlib.closing(sqlite3.connect(self.db_path)) as con, con:
            batch = 'b-equiv'
            con.execute("INSERT INTO upload_batches(id,created,published,payload) VALUES(?,?,1,?)",
                        (batch, '2026-07-10T10:00:00Z', json.dumps({'import': {'source': 'mac', 'library': 'lib', 'member': 'anna'}})))
            p1, p2, p3 = '1' * 32, '2' * 32, '3' * 32
            w_match, w_far, w_doc = 'a' * 32, 'b' * 32, 'c' * 32
            fp1 = {'hash': '00000000000000ff', 'ratio': 1.333, 'rgb': [120] * 768}
            fp2 = {'hash': 'ffffffffffffffff', 'ratio': 1.333, 'rgb': [200] * 768}
            fp_near = {'hash': '00000000000000fe', 'ratio': 1.333, 'rgb': [121] * 768}  # 1 bit away from fp1
            fp_far = {'hash': '0f0f0f0f0f0f0f0f', 'ratio': 1.333, 'rgb': [50] * 768}
            events = [
                ('uploaded-event-home1', {
                    'id': 'uploaded-event-home1', 'kind': 'day', 'title': 'Lisbon', 'titleSource': 'auto',
                    'place': 'Lisbon', 'start': '2026-07-06', 'end': '2026-07-06', 'cover': '/u/1.jpg',
                    'photos': [
                        {'id': 'upload-' + p1, 'date': '2026-07-06T10:00:00', 'src': '/u/1.jpg', 'lat': 38.72, 'lon': -9.14, 'people': ['Anna']},
                        {'id': 'upload-' + p2, 'date': '2026-07-06T10:05:00', 'src': '/u/2.jpg', 'lat': 38.72, 'lon': -9.14, 'people': ['Anna']},
                    ],
                }),
                ('uploaded-event-del', {
                    'id': 'uploaded-event-del', 'kind': 'day', 'title': 'Gone', 'deleted': True,
                    'start': '2026-07-07', 'end': '2026-07-07',
                    'photos': [{'id': 'upload-' + p3, 'date': '2026-07-07T10:00:00', 'src': '/u/3.jpg'}],
                }),
            ]
            con.executemany("INSERT INTO upload_events(id,payload) VALUES(?,?)", [(i, json.dumps(e)) for i, e in events])
            files = [
                (p1, batch, 'c1', '1.jpg', hashlib.sha256(b'1').hexdigest(), 'published',
                 json.dumps({'date': '2026-07-06T10:00:00', 'fingerprint': fp1, 'cameraKey': 'cam-1', 'gpsErrorM': 12.5,
                             'held': {'batch': 'held-20260710T100000000000', 'manual': True, 'as': 'similar'}})),
                (p2, batch, 'c2', '2.jpg', hashlib.sha256(b'2').hexdigest(), 'published',
                 json.dumps({'date': '2026-07-06T10:05:00', 'fingerprint': fp2, 'gpsErrorM': 500.0})),
                (p3, batch, 'c3', '3.jpg', hashlib.sha256(b'3').hexdigest(), 'deleted',
                 json.dumps({'date': '2026-07-07T10:00:00', 'cameraKey': 'ignored-deleted'})),
                (w_match, batch, 'w1', 'w1.jpg', hashlib.sha256(b'w1').hexdigest(), 'similar',
                 json.dumps({'date': '2026-07-06T11:00:00', 'fingerprint': fp_near, 'similar': [{'id': p3, 'batch': batch}],
                             'members': ['anna'], 'privacy': 'clear'})),
                (w_far, batch, 'w2', 'w2.jpg', hashlib.sha256(b'w2').hexdigest(), 'similar',
                 json.dumps({'date': '2026-07-06T12:00:00', 'fingerprint': fp_far, 'similar': [{'id': p3, 'batch': batch}],
                             'members': ['anna'], 'privacy': 'clear'})),
                (w_doc, batch, 'w3', 'w3.jpg', hashlib.sha256(b'w3').hexdigest(), 'document',
                 json.dumps({'date': '2026-07-06T13:00:00', 'document': {'suspected': True, 'reason': 'text'},
                             'members': ['anna'], 'privacy': 'clear'})),
            ]
            con.executemany("INSERT INTO upload_files(id,batch,client,name,sha,status,payload) VALUES(?,?,?,?,?,?,?)", files)
            con.execute("INSERT OR REPLACE INTO settings VALUES('revision.uploads','99','2026-07-10T10:00:00Z')")

    def test_album_index_matches_old_and_invalidates_on_edit(self):
        old = _old_album_index(self.admin)
        new = inbox_fast.album_index(self.admin)
        self.assertEqual(set(new), set(old))
        for pid in old:
            self.assertEqual((new[pid][0]['id'], new[pid][1]['id'], new[pid][2]),
                             (old[pid][0]['id'], old[pid][1]['id'], old[pid][2]))
        # Hide one photo and verify cached index updates immediately
        with contextlib.closing(sqlite3.connect(self.db_path)) as con, con:
            con.execute("INSERT INTO photo_hold(photo,reason,source,at) VALUES(?,'manual','test','2026-07-10T12:00:00Z')", ('upload-' + '1' * 32,))
            con.execute("INSERT OR REPLACE INTO settings VALUES('revision.holds','99','2026-07-10T12:00:00Z')")
        self.assertEqual(inbox_fast.album_index(self.admin)['upload-' + '1' * 32][2],
                         _old_album_index(self.admin)['upload-' + '1' * 32][2])

    def test_current_matches_matches_old_exactly(self):
        items = self.admin.held_for_review()
        waiting = [i for i in items if i['group'] == 'unsure']
        index = inbox_fast.album_index(self.admin)
        old = _old_current_matches(self.admin, waiting, index)
        self.admin.match_cache = None
        new = inbox_fast.current_matches(self.admin, waiting, index)
        self.assertEqual(new, old)
        self.assertEqual(new[0], {'a' * 32: 'upload-' + '1' * 32})
        self.assertEqual(new[1], 2)

    def test_trip_evidence_metadata_matches_old_exactly(self):
        with shared_edits.opened(self.db_path) as db:
            self.assertEqual(trip_evidence.metadata(db), _old_trip_metadata(db))

    def test_short_home_offer_cached_matches_old_and_invalidates(self):
        with shared_edits.opened(self.db_path) as db:
            old = home_refs.short_home_offer(db, self.admin.store.uploads, self.admin.hidden_ids())
            new1 = inbox_fast.short_home_offer_cached(self.admin, db)
            new2 = inbox_fast.short_home_offer_cached(self.admin, db)
            self.assertEqual((new1, new2), (old, old))
            self.assertEqual(new1, 1)
            home_refs.dismiss_short_home_offer(db, self.admin, '2026-07-10T13:00:00Z')
            db.commit()
            self.assertEqual(inbox_fast.short_home_offer_cached(self.admin, db), 0)

    def test_inbox_part_new_matches_full_inbox_and_skips_slow_counters(self):
        full = self.admin.inbox()
        with mock.patch.object(trip_questions, 'questions', side_effect=AssertionError('must not run')), \
                mock.patch.object(trip_questions, 'short_home_offer', side_effect=AssertionError('must not run')):
            part = inbox_fast.inbox_new(self.admin)
        self.assertEqual(part['review'], full['review'])
        self.assertEqual(part['held'], full['held'])
        self.assertEqual(part['total'], full['review'] + sum(full['held'].values()))

    def test_held_list_last_step_matches_old_sql(self):
        res = self.admin.held_list(0, 24, 'all')
        self.assertEqual(res['last'], {
            'batch': 'held-20260710T100000000000',
            'at': '2026-07-10T10:00:00+00:00',
            'photos': 1, 'added': 1, 'manual': True,
        })
        self.assertEqual(res['totals'], {'match': 1, 'document': 1, 'unmatched': 1})


if __name__ == '__main__':
    unittest.main()
