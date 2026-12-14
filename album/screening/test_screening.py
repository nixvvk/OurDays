"""Synthetic tests only. Never fetch model files or use a household album."""
import contextlib
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from . import engine, models, trial
from . import __main__ as cli


def reading(i=0, signal=-.05):
    rng = np.random.default_rng(i)
    vector = rng.normal(size=768)
    vector[0] += 12 if signal > -.03 else -12
    return engine.Reading(vector / np.linalg.norm(vector), np.full(3, signal),
                          (.1, .2, .3), rng.bytes(8))


class Stub:
    def __init__(self, value):
        self.value = np.array([value], dtype=np.float32)
        self.calls = []

    def get_outputs(self):
        return [SimpleNamespace(name="last_hidden_state"), SimpleNamespace(name="pooler_output")]

    def get_inputs(self):
        return [SimpleNamespace(name="input")]

    def run(self, names, feed):
        self.calls.append((names, feed["input"]))
        return [self.value]


def fake_reader():
    reader = engine.Reader.__new__(engine.Reader)
    reader.cv = cv2
    reader.prompts = np.eye(len(engine.PROMPTS), 768)
    reader.swift = Stub([.2, .1, .7])
    reader.marqo = Stub([1., 1.])
    reader.vision = Stub(np.ones(768))
    return reader


class ModelTests(unittest.TestCase):
    def test_check_pinned_file_before_runtime_or_network(self):
        blob = b"fixture"
        files = {"fixture": ("source/file.onnx", len(blob), hashlib.sha256(blob).hexdigest())}
        with tempfile.TemporaryDirectory() as root, patch.object(models, "FILES", files), \
                patch.object(models, "_fetch") as fetch:
            path = Path(root) / "file.onnx"
            with self.assertRaises(ValueError):
                engine.Reader(root)
            for data in (b"partial file", b"fixture"[:-1], b"Fixture"):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    models.verify(root, fetch=True)
                self.assertEqual(path.read_bytes(), data)
            path.write_bytes(blob)
            self.assertEqual(models.verify(root)["fixture"], str(path))
            fetch.assert_not_called()

    def test_download_uses_limit_and_never_replaces(self):
        blob = b"synthetic"
        digest = hashlib.sha256(blob).hexdigest()
        with tempfile.TemporaryDirectory() as root, patch("urllib.request.build_opener") as client:
            target = Path(root) / "model"
            for bad in (blob[:-1], blob + b"!", blob.upper()):
                client.return_value.open.return_value = io.BytesIO(bad)
                with self.assertRaises(ValueError):
                    models._fetch(target, "example", len(blob), digest)
                self.assertFalse(any(Path(root).iterdir()))
            client.return_value.open.return_value = io.BytesIO(blob)
            models._fetch(target, "example", len(blob), digest)
            self.assertEqual(target.read_bytes(), blob)
            client.return_value.open.return_value = io.BytesIO(blob)
            with self.assertRaises(FileExistsError):
                models._fetch(target, "example", len(blob), digest)
            self.assertEqual(list(Path(root).iterdir()), [target])

    def test_prompt_padding(self):
        tokenizer = SimpleNamespace(token_to_id={"<pad>": 0, "<eos>": 1}.get,
                                    encode=lambda text, add_special_tokens: SimpleNamespace(ids=[5, 6]))
        inputs = engine._tokens(tokenizer)
        self.assertEqual(inputs.shape, (len(engine.PROMPTS), 64))
        self.assertEqual(inputs[0, :4].tolist(), [5, 6, 1, 0])
        self.assertTrue(np.all(inputs[:, 3:] == 0))

    def test_matched_and_unrelated_ordinary_scenes(self):
        baseline = np.zeros(len(engine.PROMPTS))
        baseline[-2:] = .35
        self.assertTrue((engine._contrasts(baseline) < 0).all())
        baseline[:2] = .45
        baseline[4:6] = .50
        baseline[16:18] = .42
        # A swimwear match only competes with the first contrast.
        np.testing.assert_allclose(engine._contrasts(baseline), [-.05, -.35, .07])

    def test_separate_preprocessing_class_order_and_crop_coverage(self):
        reader = fake_reader()
        image = np.full((80, 120, 3), (0, 100, 255), dtype=np.uint8)
        image[:, -1] = (255, 0, 0)
        record = reader.read(image)
        self.assertEqual(len(reader.swift.calls), 3)
        self.assertEqual(len(reader.vision.calls), 1)
        self.assertEqual(reader.vision.calls[0][0], ["pooler_output"])
        self.assertEqual(reader.marqo.calls[0][1].shape, (1, 3, 384, 384))
        self.assertEqual(reader.swift.calls[0][1].shape, (1, 3, 224, 224))
        np.testing.assert_array_equal(reader.swift.calls[0][1][0, :, 0, 0], [255, 100, 0])
        np.testing.assert_allclose(reader.vision.calls[0][1][0, :, 0, 0], [1, 100/127.5-1, -1], atol=1e-6)
        np.testing.assert_allclose(record.safety, [.1, .5, .1])
        self.assertEqual(len(record.fingerprint), 8)
        self.assertEqual(len(list(engine._windows(image[:, :80]))), 1)
        self.assertEqual(len(list(engine._windows(image.transpose(1, 0, 2)))), 3)

    def test_malformed_outputs_are_never_low_risk(self):
        for bad in ([np.nan, 0, 1], [.8, .8, 0], [1], [-.1, .1, 1]):
            with self.assertRaises(ValueError):
                engine._classifier(Stub(bad), None, 3)
        for bad in (np.zeros(768), np.ones(512), np.full(768, np.inf)):
            with self.assertRaises(ValueError):
                engine._pooled(Stub(bad), np.ones((1, 1)))
        with self.assertRaises(ValueError):
            fake_reader().read(None)


class CalibrationTests(unittest.TestCase):
    def test_separate_guards_and_disagreement(self):
        r = reading()
        self.assertFalse(r.guard())
        # Swimwear-like classifier response alone is not a permanent guard.
        self.assertFalse(replace(r, safety=(.01, .98, .02)).guard())
        self.assertTrue(replace(r, safety=(.01, .98, .95)).guard())
        for i in range(3):
            values = np.full(3, -.1)
            values[i] = .05
            self.assertTrue(replace(r, contrasts=values).guard())
        with self.assertRaises(ValueError):
            replace(r, safety=(.1, np.nan, .8)).guard()

    def test_transitive_event_series_and_near_copy_links(self):
        rows = [trial.Example(1, "keep", reading(1)), trial.Example(1, "hide", reading(2), 3),
                trial.Example(2, "keep", reading(3), 3), trial.Example(3, "keep", reading(4)),
                trial.Example(4, "keep", reading(5))]
        copy = bytes([rows[2].reading.fingerprint[0] ^ 3]) + rows[2].reading.fingerprint[1:]
        rows[3] = replace(rows[3], reading=replace(rows[3].reading, fingerprint=copy))
        groups = trial._groups(rows)
        self.assertEqual(groups.tolist(), [0, 0, 0, 0, 1])
        self.assertEqual(trial.compare(rows)["fallback_reviews"], len(rows))
        self.assertTrue(trial.learn(rows)(reading(19)))

    def test_calibration_protects_exposure_and_ties(self):
        scores = np.arange(100, dtype=float)
        hidden, guard = np.ones(100, dtype=bool), np.zeros(100, dtype=bool)
        self.assertEqual(trial._threshold(scores, hidden, guard, guard), 2)
        explicit = scores == 0
        self.assertEqual(trial._threshold(scores, hidden, explicit, guard), 0)
        scores[:3] = 0
        self.assertEqual(trial._threshold(scores, hidden, guard, guard), 0)
        self.assertTrue(np.isinf(trial._threshold(scores, hidden, explicit, hidden)))

    def test_no_relaxation_if_all_hides_already_have_a_guard(self):
        rows = [trial.Example(i, "exposure" if i % 2 else "keep", reading(i, .08 if i % 2 else -.05))
                for i in range(1, 21)]
        self.assertTrue(trial.learn(rows)(reading(30)))
        self.assertFalse(trial.first_use(reading(30)))

    def test_folds_keep_whole_groups_and_each_picture_is_counted_once(self):
        groups = np.repeat(np.arange(32), 3)
        hidden = np.arange(len(groups)) % 4 == 2
        parts = trial._folds(groups, hidden, 5)
        self.assertEqual(len(set(parts)), 5)
        for k in range(5):
            self.assertFalse(set(groups[parts == k]) & set(groups[parts != k]))
        for n in (1, 5, 15):
            rows = [trial.Example(i+1, "hide" if i % 2 else "keep", reading(i)) for i in range(n)]
            report = trial.compare(rows)
            for mode in ("first_use", "personalized"):
                totals = report[mode]
                self.assertEqual(totals["hide_missed"] + totals["hide_caught"], report["hide"])
                self.assertEqual(totals["keep_held"] + totals["hide_caught"], totals["reviews"])
                self.assertEqual(report["hide"] + report["keep"], n)

    def test_learned_rule_handles_unseen_cases_and_guards(self):
        rows = [trial.Example(i, "hide" if i % 2 else "keep", reading(i, -.01 if i % 2 else -.05))
                for i in range(1, 61)]
        result = trial.compare(rows)
        self.assertEqual(result["fallback_reviews"], 0)
        self.assertNotIn("nursing", result["personalized"])
        self.assertGreater(result["personalized"]["hide_caught"], 25)
        self.assertLess(result["personalized"]["keep_held"], 5)
        self.assertEqual(result["first_use"]["reviews"], 0)
        predictor = trial.learn(rows)
        self.assertFalse(predictor(reading(90)))
        self.assertTrue(predictor(replace(reading(90), contrasts=np.array([.1, 0, 0]))))
        self.assertTrue(predictor(reading(91, -.01)))
        self.assertNotIn("array", repr(rows[0]))

    def test_calibration_is_independent_of_test_answers(self):
        rows = [trial.Example(i, "hide" if i % 2 else "keep", reading(i)) for i in range(1, 26)]
        x, cues, groups, labels, guard = trial._inputs(rows)
        train = np.arange(20)
        def predict():
            model = trial._calibrate(x, cues, groups, labels != "keep", labels == "exposure", guard, train)
            return model[1], model[0](x[20:], cues[20:])
        first = predict()
        labels[20:] = "hide"
        second = predict()
        self.assertEqual(first[0], second[0])
        np.testing.assert_array_equal(first[1], second[1])


class StreamTests(unittest.TestCase):
    def test_constant_model_output_fails_smoke_test(self):
        with self.assertRaisesRegex(ValueError, "Constant model output"):
            cli.smoke_test(fake_reader())

    def test_only_aggregate_counts_and_preserve_missing_reasons(self):
        ok, data = cv2.imencode(".jpg", np.full((50, 90, 3), 128, np.uint8))
        self.assertTrue(ok)
        frame = data.tobytes()
        row = lambda d: cli.ROW.pack(72341, 0, d, len(frame)) + frame
        stream = cli.HEADER.pack(cli.MAGIC, 3) + row(0) + row(1) + row(4)
        counts = cli.run(fake_reader(), io.BytesIO(stream))
        self.assertEqual(counts["photos"], 3)
        self.assertEqual(counts["personalized"]["nursing"], {"marked": 1, "missed": 0})
        self.assertNotIn("exposure", counts["personalized"])
        self.assertNotIn("72341", json.dumps(counts))
        for bad in (stream[:-1], stream + b"x", cli.HEADER.pack(cli.MAGIC, 1) + row(255),
                    b"", cli.HEADER.pack(cli.MAGIC, 1) + cli.ROW.pack(1, 0, 0, 2**32-1)):
            with self.assertRaises(ValueError):
                cli.run(fake_reader(), io.BytesIO(bad))

    def test_runtime_failure_does_not_log_inputs(self):
        out, err = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["compare", "private-test-dir", "--self-test"]), \
                patch.object(cli, "Reader", side_effect=ValueError("private-test-dir")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private-test-dir", err.getvalue())
