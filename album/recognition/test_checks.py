"""Fictional vectors only. Does not read images or require model weights."""
from contextlib import closing
from pathlib import Path
from random import Random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from hosting.shared_edits import Store
from .checks import draw, screen
from .prepare_checks import prepare


class Checks(unittest.TestCase):
    def test_stratified_blind_draw(self):
        names = ['a', 'b', 'c', 'd', 'e', 'f']
        pool = {(str(i), 0): names[i % len(names)] for i in range(129)}
        controls = set(list(pool)[30:])
        picks = draw(pool, controls, Random(172))
        self.assertEqual(len(picks), 40)
        self.assertEqual(len({k for k, _, _ in picks}), 40)
        self.assertEqual({k for k, _, check in picks if not check}, set(pool) - controls)
        self.assertEqual({m for _, m, check in picks if check}, set(names))
        for start in range(0, 40, 10):
            self.assertIn(sum(check for _, _, check in picks[start:start+10]), (2, 3))
        self.assertEqual(draw({}, set()), [])
        self.assertEqual(len(draw(pool, set())), 30)
        self.assertEqual(len(draw(pool, set(pool))), 10)
        self.assertEqual(draw({('one', 0): 'a'}, set()), [(('one', 0), 'a', False)])

    def test_independent_support(self):
        def run(*, repeat=False, weak=False, duplicate=False, veto=False,
                conflict=False, unsure=False, tagged=False, already=False, earlier=False):
            photos, blocks, readings, feedback, rows = {}, {}, {}, {}, []

            def add(i, member=None, proposal=False):
                p = 'test' if proposal else str(i)
                photos[p] = dict(year=2021, names=['a'] if proposal and tagged else [],
                                 ineligible=['a'] if proposal and earlier else [])
                blocks[p] = 1 if repeat and member == 'a' else i + 1
                j = len(readings.setdefault(p, []))
                readings[p].append(dict(strong=not (proposal and weak),
                                        vector=np.eye(3)[int(member == 'b' and i != 7)]))
                token = str(i) if member or i == 6 else None
                if token:
                    feedback[token] = {'photo': p, 'nobody': False, 'is': member,
                                       'is_not': ['a'] if i == 6 else []}
                rows.append(dict(photo=p, index=j, source='parent' if member else None,
                                 person=member, saved=token, usable=True, suggestion=(
                                     dict(person='a', strength='ask' if unsure else 'sure')
                                     if proposal else None)))

            add(0, proposal=True)
            for i in (1, 2, 3):
                add(i, 'a')
            add(4, 'b')
            if duplicate:
                add(5, proposal=True)
            if veto:
                add(6)
            if conflict:
                add(7, 'b')
            cards = [dict(kind='match', person='a', faces=[('test', 0)])]
            plan = dict(interface=2, names=['a'] if already else [], faces=rows, cards=cards, placements=[])
            return screen(plan, ['a', 'b'], photos, blocks, readings, feedback)

        self.assertEqual(run(), ({('test', 0): 'a'}, {('test', 0)}))
        for flag in ('repeat', 'weak', 'duplicate', 'veto', 'conflict'):
            with self.subTest(flag=flag):
                self.assertEqual(run(**{flag: True}), ({('test', 0): 'a'}, set()))
        self.assertEqual(run(tagged=True), ({}, set()))
        self.assertEqual(run(earlier=True), ({}, set()))
        self.assertEqual(run(unsure=True), ({}, set()))
        with self.assertRaises(ValueError):
            run(already=True)

    def test_one_atomic_sample(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path = root / 'album.db'
            store = Store(root, path)
            with closing(sqlite3.connect(str(path)+'.people.sqlite3')) as idx, idx:
                idx.execute('CREATE TABLE meta(version,generation)')
                idx.execute("INSERT INTO meta VALUES('sface-2021dec-yunet-2023mar-v1','test')")
            rows = [(0, 2, 'x', 'a', 1, 'stamp'), (1, 3, 'y', 'b', 0, 'stamp')]
            with patch(__package__+'.prepare_checks.build', return_value=(rows, (1, 1))) as build:
                preview = dict(questions=1, checks=1, saved=False, uncertainPool=1, confidentPool=1)
                self.assertEqual(prepare(root, path), preview)
                with self.assertRaises(ValueError):
                    prepare(root, path, True, (2, 1))
                build.return_value = (rows + [rows[0]], (1, 1))
                with self.assertRaises(sqlite3.IntegrityError):
                    prepare(root, path, True)
                build.return_value = (rows, (1, 1))
                self.assertEqual(prepare(root, path, True, (1, 1)), dict(preview, saved=True))
                with self.assertRaises(FileExistsError):
                    prepare(root, path, True)
            with closing(store.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM person_check').fetchone(), (2,))
                self.assertEqual(db.execute('SELECT count(*) FROM person_choice').fetchone(), (0,))
