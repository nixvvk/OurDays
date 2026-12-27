"""Tests for B2* document rules, single-owner limits, Portuguese/Ukrainian OCR cues, and backward compatibility."""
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
from hosting import document_scores as ds, screening, uploads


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
        self.assertEqual(screening.admission({**calm, 'screen': .85}, id_card=.05)[1], 'clear')
        self.assertEqual(screening.admission({**calm, 'screen': .94}, id_card=.05)[1], 'screenshot')
        # Without id_card (legacy worker), previous starter cutoffs stay intact.
        self.assertEqual(screening.admission({**calm, 'paper': .70})[1], 'document')
        self.assertEqual(screening.admission({**calm, 'screen': .85})[1], 'screenshot')

    def test_b2_middle_band_and_screen_clock_rules(self):
        # Birthday card in middle paper band with no OCR second sign -> question, NOT held.
        card = base_scores(paper=.78, id_card=.22, words_all=3, digits=0, id_terms=0)
        self.assertEqual(ds.verdict(card, {}), 'question')
        # Same paper band with a structured digit group and >=6 OCR tokens -> held.
        doc_digits = base_scores(paper=.62, id_card=.35, words_all=8, digits=1, id_terms=0)
        self.assertEqual(ds.verdict(doc_digits, {}), 'document')
        # Same paper band with an ID term -> held.
        doc_id = base_scores(paper=.45, id_card=.30, words_all=4, digits=0, id_terms=1)
        self.assertEqual(ds.verdict(doc_id, {}), 'document')
        # Separate CLIP ID head holds blurred/non-OCR ID card even with low paper.
        blur_id = base_scores(paper=.30, id_card=.84, words_all=0, digits=0, id_terms=0)
        self.assertEqual(ds.verdict(blur_id, {}), 'document')
        # High paper alone (>= 0.98) holds receipts without OCR.
        receipt = base_scores(paper=.99, id_card=.12, words_all=2, digits=0, id_terms=0)
        self.assertEqual(ds.verdict(receipt, {}), 'document')
        # Screenshot with clock + moderate CLIP screen holds; without clock requires >= 0.93.
        android = base_scores(paper=.02, screen=.56, id_card=.01, clock=1)
        polaroid = base_scores(paper=.02, screen=.86, id_card=.01, clock=0)
        self.assertEqual(ds.verdict(android, {}), 'screenshot')
        self.assertEqual(ds.verdict(polaroid, {}), 'question')

    def test_saved_score_without_id_head_keeps_previous_decision(self):
        # Legacy cached score (no 'id_card' key) must preserve the old paper>=0.50 / screen>=0.80 verdict.
        old_doc = base_scores(paper=.65, screen=.05)
        old_scr = base_scores(paper=.05, screen=.84)
        self.assertEqual(ds.verdict(old_doc, {}), 'document')
        self.assertEqual(ds.verdict(old_scr, {}), 'screenshot')

    def test_saved_household_rule_stays_compatible_with_new_features(self):
        weights = [0.] * (1 + len(ds.FIELDS))
        raw = json.dumps({'model': 'v1:eng:5:vision1', 'count': 25, 'document': weights, 'starter': 2})
        rule = ds.compatible(raw, 'v1:eng:5:vision1')
        self.assertEqual(rule['count'], 25)
        # Blending works with both legacy and B2* scores carrying EXTRA_FIELDS.
        p, c = ds.probabilities(base_scores(paper=.99, id_card=.90, words_all=12, digits=2, id_terms=1), rule)
        self.assertTrue(0. <= p <= 1. and 0. <= c <= 1.)

    def test_portuguese_and_ukrainian_ocr_signals_work_with_eng_only_tesseract(self):
        # Portuguese with diacritics stripped (as eng-only Tesseract reads it)
        w, d, t = ds.mid_ocr_signals(['REPUBLICA', 'PORTUGUESA', 'Cartao', 'de', 'Cidadao', '14.08.1985', 'NIF', '123456789'])
        self.assertGreaterEqual(w, 6)
        self.assertGreaterEqual(d, 2)
        self.assertGreaterEqual(t, 2)
        # Ukrainian Cyrillic (when ukr traineddata is installed)
        w2, d2, t2 = ds.mid_ocr_signals(['УКРАЇНА', 'ПАСПОРТ', 'Прізвище', 'Дата', 'народження', '01.02.1990'])
        self.assertGreaterEqual(d2, 1)
        self.assertGreaterEqual(t2, 3)
        # Ukrainian bilingual Latin/digits (when only eng traineddata is installed)
        w3, d3, t3 = ds.mid_ocr_signals(['UKRAINE', 'PASSPORT', '1990-02-01', 'Record', 'No', '19900201-00012'])
        self.assertGreaterEqual(d3, 2)
        self.assertGreaterEqual(t3, 2)
        # Ordinary birthday card text must trigger 0 digits and 0 id_terms
        w4, d4, t4 = ds.mid_ocr_signals(['Happy', 'Birthday', 'Lia', 'Wishing', 'you', 'joy'])
        self.assertEqual(d4, 0)
        self.assertEqual(t4, 0)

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
            import sqlite3
            with sqlite3.connect(db) as con:
                con.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')
            cache = ds.Cache(db)
            sample = base_scores(paper=.72, id_card=.88, words_all=14, digits=2, id_terms=1)
            cache.write('upload-1', 'documents', 'v1:eng:5:vision1', 'fp1', sample)
            loaded = cache.read('upload-1', 'documents', 'v1:eng:5:vision1', 'fp1')
            self.assertEqual(loaded['id_card'], .88)
            self.assertEqual(loaded['digits'], 2)


if __name__ == '__main__':
    unittest.main()
