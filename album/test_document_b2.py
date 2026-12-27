"""Tests for B2* document rules, single-owner limits, Portuguese/Ukrainian OCR cues, and backward compatibility."""
from contextlib import closing
import json
from pathlib import Path
import secrets
import sys
import tempfile
import unittest

ALBUM = Path(__file__).resolve().parent
sys.path.insert(0, str(ALBUM))
sys.path.insert(0, str(ALBUM / 'hosting'))

import privacy_worker
from hosting import document_rounds, document_scores as ds, screening, uploads
from PIL import Image
import sqlite3
from types import SimpleNamespace


def base_scores(**extra):
    out = dict(ocr=1, lines=0, words=0, unique=0, height=0., mrz=0, bank=0, identity=0,
               billing=0, travel=0, medical=0, fields=0, dense=0, ratio=1.5, bar=0,
               clock=0, marker=0, paper=0., screen=0., screenshot=0)
    out.update(extra)
    return out


class DocumentB2Tests(unittest.TestCase):
    def test_single_owner_screening_admission_delegates_to_document_scores(self):
        calm = dict.fromkeys(screening.FIELDS, 0.)
        # With id_card present, B2* limits from document_scores apply: paper=0.70 alone does not hold.
        self.assertEqual(screening.admission({**calm, 'paper': .70}, id_card=.10)[1], 'clear')
        self.assertEqual(screening.admission({**calm, 'paper': .99}, id_card=.10)[1], 'document')
        self.assertEqual(screening.admission({**calm, 'paper': .30}, id_card=.82)[1], 'document')
        # Paired paper >= .90 and id_card >= .60 holds in visual_verdict (both sides of both limits).
        self.assertEqual(ds.PAPER_ID_HOLD, .90)
        self.assertEqual(ds.ID_CARD_PAPER_HOLD, .60)
        self.assertEqual(screening.admission({**calm, 'paper': .90}, id_card=.60)[1], 'document')
        self.assertEqual(screening.admission({**calm, 'paper': .899}, id_card=.60)[1], 'clear')
        self.assertEqual(screening.admission({**calm, 'paper': .90}, id_card=.599)[1], 'clear')
        self.assertEqual(screening.admission({**calm, 'screen': .85}, id_card=.05)[1], 'clear')
        self.assertEqual(screening.admission({**calm, 'screen': .94}, id_card=.05)[1], 'screenshot')
        # Without id_card (legacy worker), previous starter cutoffs stay intact.
        self.assertEqual(screening.admission({**calm, 'paper': .70})[1], 'document')
        self.assertEqual(screening.admission({**calm, 'screen': .85})[1], 'screenshot')

    def test_b2_middle_band_and_screen_clock_rules(self):
        # Birthday card in middle paper band with no OCR second sign -> question, NOT held.
        card = base_scores(paper=.78, id_card=.22, words_all=3, digits=0, id_terms=0, id_general=0)
        self.assertEqual(ds.verdict(card, {}), 'question')
        # Same paper band with a structured digit group and >=6 OCR tokens -> held.
        doc_digits = base_scores(paper=.62, id_card=.35, words_all=8, digits=1, id_terms=0, id_general=0)
        self.assertEqual(ds.verdict(doc_digits, {}), 'document')
        # Same paper band with a specific ID term -> held.
        doc_id = base_scores(paper=.45, id_card=.30, words_all=4, digits=0, id_terms=1, id_general=0)
        self.assertEqual(ds.verdict(doc_id, {}), 'document')
        # General word alone ("Ukraine", "republic", "Україна", "identity", "muster") does NOT hold.
        sign = base_scores(paper=.60, id_card=.15, words_all=3, digits=0, id_terms=0, id_general=1)
        self.assertEqual(ds.verdict(sign, {}), 'question')
        # General word together with a structured digit group DOES hold.
        id_gen_digits = base_scores(paper=.60, id_card=.15, words_all=3, digits=1, id_terms=0, id_general=1)
        self.assertEqual(ds.verdict(id_gen_digits, {}), 'document')
        # Separate CLIP ID head holds blurred/non-OCR ID card even with low paper.
        blur_id = base_scores(paper=.30, id_card=.84, words_all=0, digits=0, id_terms=0, id_general=0)
        self.assertEqual(ds.verdict(blur_id, {}), 'document')
        # High paper alone (>= 0.98) holds receipts without OCR.
        receipt = base_scores(paper=.99, id_card=.12, words_all=2, digits=0, id_terms=0, id_general=0)
        self.assertEqual(ds.verdict(receipt, {}), 'document')
        # Paired paper >= .90 AND id_card >= .60 holds in verdict and probabilities (just below/above each limit).
        at_pair = base_scores(paper=.90, id_card=.60, words_all=0, digits=0, id_terms=0, id_general=0)
        low_paper = base_scores(paper=.899, id_card=.60, words_all=0, digits=0, id_terms=0, id_general=0)
        low_id = base_scores(paper=.90, id_card=.599, words_all=0, digits=0, id_terms=0, id_general=0)
        self.assertEqual(ds.verdict(at_pair, {}), 'document')
        self.assertGreaterEqual(ds.probabilities(at_pair, {})[0], ds.HOLD_CUTOFF)
        self.assertEqual(ds.verdict(low_paper, {}), 'question')
        self.assertLess(ds.probabilities(low_paper, {})[0], ds.HOLD_CUTOFF)
        self.assertEqual(ds.verdict(low_id, {}), 'question')
        self.assertLess(ds.probabilities(low_id, {})[0], ds.HOLD_CUTOFF)
        self.assertEqual(ds.visual_verdict(at_pair, id_card=.60), 'document')
        self.assertEqual(ds.visual_verdict(low_paper, id_card=.60), 'clear')
        self.assertEqual(ds.visual_verdict(low_id, id_card=.599), 'clear')
        # Screenshot with clock + moderate CLIP screen holds; without clock requires >= 0.93.
        android = base_scores(paper=.02, screen=.56, id_card=.01, clock=1)
        polaroid = base_scores(paper=.02, screen=.86, id_card=.01, clock=0)
        self.assertEqual(ds.verdict(android, {}), 'screenshot')
        self.assertEqual(ds.verdict(polaroid, {}), 'question')
        # Screenshot without clock/bar holds when screen >= SCREEN_TEXT_HOLD and words_all >= SCREEN_TEXT_WORDS:
        # test both sides of both limits.
        self.assertEqual(ds.verdict(base_scores(paper=.02, screen=.40, id_card=.01, clock=0, words_all=30), {}), 'screenshot')
        self.assertEqual(ds.verdict(base_scores(paper=.02, screen=.39, id_card=.01, clock=0, words_all=30), {}), 'question')
        self.assertEqual(ds.verdict(base_scores(paper=.02, screen=.40, id_card=.01, clock=0, words_all=29), {}), 'question')

    def test_saved_score_without_id_head_keeps_previous_decision(self):
        # Legacy cached score (no 'id_card' key) must preserve the old paper>=0.50 / screen>=0.80 verdict.
        old_doc = base_scores(paper=.65, screen=.05)
        old_scr = base_scores(paper=.05, screen=.84)
        self.assertEqual(ds.verdict(old_doc, {}), 'document')
        self.assertEqual(ds.verdict(old_scr, {}), 'screenshot')
        # A score with id_checked=1 (reader had no ID head) still keeps the legacy starter decision.
        checked_old = base_scores(paper=.65, screen=.05, id_checked=1)
        self.assertEqual(ds.verdict(checked_old, {}), 'document')

    def test_saved_household_rule_stays_compatible_with_new_features(self):
        weights = [0.] * (1 + len(ds.FIELDS))
        raw = json.dumps({'model': 'v1:eng:5:vision1', 'count': 25, 'document': weights, 'starter': 2})
        rule = ds.compatible(raw, 'v1:eng:5:vision1')
        self.assertEqual(rule['count'], 25)
        # Blending works with both legacy and B2* scores carrying EXTRA_FIELDS.
        p, c = ds.probabilities(base_scores(paper=.99, id_card=.90, words_all=12, digits=2, id_terms=1, id_general=1), rule)
        self.assertTrue(0. <= p <= 1. and 0. <= c <= 1.)

    def test_every_id_term_matches_itself_after_normalization(self):
        for term in ds.ID_SPECIFIC_TERMS:
            _, _, spec, _ = ds.mid_ocr_signals(term.split())
            self.assertGreaterEqual(spec, 1, f'Specific term failed to match itself: {term!r}')
            _, _, spec_upper, _ = ds.mid_ocr_signals(term.upper().split())
            self.assertGreaterEqual(spec_upper, 1, f'Uppercase specific term failed: {term!r}')
        for term in ds.ID_GENERAL_TERMS:
            _, _, _, gen = ds.mid_ocr_signals(term.split())
            self.assertGreaterEqual(gen, 1, f'General term failed to match itself: {term!r}')
            _, _, _, gen_upper = ds.mid_ocr_signals(term.upper().split())
            self.assertGreaterEqual(gen_upper, 1, f'Uppercase general term failed: {term!r}')
        # Explicitly verify Ukrainian words with й / ї / curly apostrophe and Portuguese/German diacritics.
        for phrase in ('Дійсний до', 'Унікальний номер', 'Ідентифікаційний', 'Cartão de Cidadão', 'Carta de Condução', 'Führerschein'):
            _, _, spec, _ = ds.mid_ocr_signals(phrase.split())
            self.assertGreaterEqual(spec, 1, phrase)
        for phrase in ('Україна', 'УКРАЇНА', 'Ім’я', "Ім'я", 'Ukraine', 'republic', 'identity', 'muster'):
            _, _, spec, gen = ds.mid_ocr_signals(phrase.split())
            self.assertEqual(spec, 0, phrase)
            self.assertGreaterEqual(gen, 1, phrase)

    def test_portuguese_and_ukrainian_ocr_signals_work_with_eng_only_tesseract(self):
        # Portuguese with diacritics stripped (as eng-only Tesseract reads it)
        w, d, t, g = ds.mid_ocr_signals(['REPUBLICA', 'PORTUGUESA', 'Cartao', 'de', 'Cidadao', '14.08.1985', 'NIF', '123456789'])
        self.assertGreaterEqual(w, 6)
        self.assertGreaterEqual(d, 2)
        self.assertGreaterEqual(t, 1)
        self.assertGreaterEqual(g, 1)
        # Ukrainian Cyrillic (when ukr traineddata is installed)
        w2, d2, t2, g2 = ds.mid_ocr_signals(['УКРАЇНА', 'ПАСПОРТ', 'Прізвище', 'Дата', 'народження', 'Дійсний', 'до', '01.02.1990'])
        self.assertGreaterEqual(d2, 1)
        self.assertGreaterEqual(t2, 4)
        self.assertGreaterEqual(g2, 1)
        # Ukrainian bilingual Latin/digits (when only eng traineddata is installed)
        w3, d3, t3, g3 = ds.mid_ocr_signals(['UKRAINE', 'PASSPORT', '1990-02-01', 'Record', 'No', '19900201-00012'])
        self.assertGreaterEqual(d3, 2)
        self.assertGreaterEqual(t3, 2)
        self.assertGreaterEqual(g3, 1)
        # Ordinary birthday card text must trigger 0 digits, 0 id_terms, 0 id_general
        w4, d4, t4, g4 = ds.mid_ocr_signals(['Happy', 'Birthday', 'Lia', 'Wishing', 'you', 'joy'])
        self.assertEqual((d4, t4, g4), (0, 0, 0))

    def test_screening_decode_optional_id_card(self):
        req = secrets.token_bytes(16)
        vals = dict.fromkeys(screening.FIELDS, 0.1)
        raw_with = (privacy_worker.response(req, vals, id_card=0.87) + '\n').encode('ascii')
        raw_without = (privacy_worker.response(req, vals) + '\n').encode('ascii')
        # Existing callers without include_id still receive the exact 9-key scores dict.
        self.assertEqual(screening.decode(raw_with, req), vals)
        self.assertEqual(screening.decode(raw_without, req), vals)
        # Callers with include_id receive the validated id_card float or None.
        self.assertEqual(screening.decode(raw_with, req, include_id=True), (vals, 0.87))
        self.assertEqual(screening.decode(raw_without, req, include_id=True), (vals, None))
        # Out-of-range idCard is rejected.
        bad = (privacy_worker.response(req, vals, id_card=1.5) + '\n').encode('ascii')
        with self.assertRaises(ValueError):
            screening.decode(bad, req, include_id=True)

    def test_cache_accepts_extra_document_fields(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / 'album.sqlite3'
            with closing(sqlite3.connect(db)) as con, con:
                con.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')
            cache = ds.Cache(db)
            sample = base_scores(paper=.72, id_card=.88, id_checked=1, words_all=14, digits=2, id_terms=1, id_general=1)
            cache.write('upload-1', 'documents', 'v1:eng:5:vision1', 'fp1', sample)
            loaded = cache.read('upload-1', 'documents', 'v1:eng:5:vision1', 'fp1')
            self.assertEqual(loaded['id_card'], .88)
            self.assertEqual(loaded['id_checked'], 1)
            self.assertEqual(loaded['id_general'], 1)

    def test_document_rounds_never_rereads_endlessly_when_reader_omits_id_card(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / 'album.sqlite3'
            img = root / 'u1.jpg'
            Image.new('RGB', (60, 40), (180, 180, 180)).save(img, 'JPEG')
            with closing(sqlite3.connect(db_path)) as con, con:
                con.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')
                con.execute('CREATE TABLE photo_hold(photo TEXT, reason TEXT, released TEXT)')
                con.execute('CREATE TABLE upload_files(id TEXT PRIMARY KEY, batch TEXT, status TEXT, payload TEXT)')
                con.execute("INSERT INTO upload_files VALUES('u1', 'b1', 'document', '{\"privacy\":\"clear\"}')")
            # 1) Slim PrivacyGate without id_card.f32 (--manual-readers / old table): has_id_head is False.
            slim_root = root / 'slim'
            (slim_root / 'clip').mkdir(parents=True)
            (slim_root / 'clip/prompts.f32').write_bytes(b'x')
            slim_gate = uploads.PrivacyGate(slim_root)
            self.assertFalse(screening.has_id_head(slim_gate))
            # 2) Reader claiming supports_id + id_head=True that NEVER returns id_card (e.g. corrupt table):
            #    must be queried at most once per photo and reader, even across restarts.
            class NoIdReader:
                supports_id = True
                id_head = True
                def __init__(self):
                    self.calls = 0
                def exchange(self, path, *, include_id=False):
                    self.calls += 1
                    assert include_id
                    return ({**dict.fromkeys(screening.FIELDS, 0.0), 'paper': 0.65}, None)

            reader = NoIdReader()
            fake_uploads = SimpleNamespace(
                document_reader=False, screening=reader, languages='eng', reader_version='5',
                media=lambda ident, size: img, upload_media=lambda ident, size, **kw: img,
                scoring_original=lambda ident: None,
            )
            fake_store = SimpleNamespace(db=db_path, uploads=fake_uploads)
            fake_admin = SimpleNamespace(
                store=fake_store, live_stills=set(),
                hidden_ids=lambda: None, review_index=lambda events=None: {},
            )
            worker = document_rounds.Documents(fake_admin)
            mark = ds.stamp(img, None)
            # Pre-seed a legacy cached score without id_card.
            worker.cache.write('upload-u1', 'documents', worker.model, mark, base_scores(paper=.65))
            with closing(sqlite3.connect(db_path)) as con, con:
                # Round 1: asks once because reader claims has_id_head and photo lacks id_card/id_checked.
                self.assertEqual(worker.request(con).photos, ('upload-u1',))
                worker.score('upload-u1', None)
                self.assertEqual(reader.calls, 1)
                cached = worker.cache.read('upload-u1', 'documents', worker.model, mark)
                self.assertNotIn('id_card', cached)
                self.assertEqual(cached['id_checked'], 1)
                # Round 2: sampling job returns 1 photo, but score() does NOT re-read it.
                worker.score('upload-u1', None)
                self.assertEqual(reader.calls, 1)
                # Round 3 (fresh worker instance, simulating restart): still never re-reads it!
                worker2 = document_rounds.Documents(fake_admin)
                self.assertFalse(worker2._needs_id_refresh('upload-u1', cached, worker2.model))
                worker2.score('upload-u1', None)
                self.assertEqual(reader.calls, 1)

    def test_document_rounds_protocol_dispatch_does_not_hide_type_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / 'album.sqlite3'
            img = root / 'u2.jpg'
            Image.new('RGB', (60, 40), (180, 180, 180)).save(img, 'JPEG')
            with closing(sqlite3.connect(db_path)) as con, con:
                con.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')

            class BuggyIdReader:
                supports_id = True
                def exchange(self, path, *, include_id=False):
                    raise TypeError('real internal bug')

            class LegacyReader:
                def __init__(self):
                    self.seen = []
                def exchange(self, path):
                    self.seen.append(path)
                    return {**dict.fromkeys(screening.FIELDS, 0.0), 'paper': 0.30}

            fake_uploads = SimpleNamespace(
                document_reader=False, screening=BuggyIdReader(), languages='eng', reader_version='5',
                scoring_original=lambda ident: None,
            )
            fake_admin = SimpleNamespace(store=SimpleNamespace(db=db_path, uploads=fake_uploads))
            worker = document_rounds.Documents(fake_admin)
            with self.assertRaisesRegex(TypeError, 'real internal bug'):
                worker.extract(img, None)
            # Legacy reader without supports_id is called without include_id.
            legacy = LegacyReader()
            fake_uploads.screening = legacy
            extracted = worker.extract(img, None)
            self.assertEqual(len(legacy.seen), 1)
            self.assertEqual(extracted['paper'], 0.30)
            self.assertNotIn('id_card', extracted)


if __name__ == '__main__':
    unittest.main()
