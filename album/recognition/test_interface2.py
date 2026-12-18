"""Only fictional metadata and vectors, no detector weights."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from .test_plan import example
from .plan import VERSION, execute, main, plan


def saved(key='one', photo='80', who=None, **changes):
    return {**dict(id=key, photo=photo, x=.3, y=.4, size=.25, width=800, height=600,
                   is_not=[], nobody=False), 'is': who, **changes}


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.data, self.readings = example(180)
        del self.data['answers']
        self.data.update(interface=2, saved=[])
        self.shape = {p: (800, 600) for p in self.readings}

    def test_review_alternative_preserves_the_original_gate_and_never_grants_eligibility(self):
        from .matcher import Evidence, Gallery
        self.data['rule'].update(score=.68, margin=.10, wideReview=[.52, .20])
        def result(score, other, count=3):
            ranking = [Evidence(1, score, tuple(range(count))), Evidence(2, other, (4, 5, 6))]
            with patch.object(Gallery, 'rank', return_value=iter([ranking]*200)):
                output = plan(self.data, self.readings, self.shape)
            self.assertEqual(output['names'], [])
            self.assertTrue(all(p['automatic']=='off' for p in output['people'].values()))
            row = next(r for r in output['faces'] if r['photo']=='80')
            return row['suggestion']['strength'], row['eligible']
        self.assertEqual(result(.55, .30), ('sure', None))
        self.assertEqual(result(.55, .36), ('ask', None))
        self.assertEqual(result(.55, .30, 2), ('ask', None))
        self.assertEqual(result(.70, .56), ('sure', 'a'))
        del self.data['rule']['wideReview']
        self.assertEqual(result(.55, .30), ('ask', None))

    def test_pet_gallery_is_independent_and_ambiguous_names_are_withheld(self):
        baseline = self.check(saved('one', '84'))
        result = self.check(saved('one', '84', pet=0))
        self.assertIn([['89', 0], 'one', 1.0], result['petLinks'])
        self.assertEqual(result['people'], baseline['people'])
        self.assertEqual(result['cards'], baseline['cards'])
        self.assertTrue(all(int(k[0]) % 5 == 4 and k[0] != '84'
                            for k, _, _ in result['petLinks']))
        self.assertEqual(self.check(saved('one', '84', pet=0),
                                    saved('two', '89', pet=1))['petLinks'], [])
        self.assertNotIn('petLinks', self.check())

    def test_failed_picture_has_no_candidate_but_keeps_its_saved_position_unplaced(self):
        self.readings['80'] = []
        self.shape['80'] = (None, None)
        self.data['saved'] = [saved()]
        result = plan(self.data, self.readings, self.shape)
        self.assertEqual(result['placements'], [dict(id='one', unplaced='missing')])
        self.assertFalse(any(f['photo']=='80' for f in result['faces']))

    def check(self, *answers):
        self.data['saved'] = list(answers)
        result = plan(self.data, self.readings, self.shape)
        self.assertEqual(result['names'], [])
        self.assertEqual([r['id'] for r in result['placements']], [r['id'] for r in answers])
        self.assertEqual(len(result['faces']), sum(map(len, self.readings.values())))
        for c in result['cards'] + result['unknown']:
            self.assertLessEqual(len(c['faces']), 12)
        return result

    def test_cleanup_of_removed_gallery_uses_index_at_ten_thousand_faces(self):
        from .incremental import Links
        import time
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'links'
            with Links(path) as cache:
                db=cache.db
                db.executemany("INSERT INTO ranking(member,query) VALUES(?,?)",
                               ((str(m),str(q)) for m in range(10) for q in range(10000)))
                db.execute("INSERT INTO active SELECT DISTINCT member FROM ranking WHERE member != '5'")
                db.execute("INSERT INTO live SELECT query FROM ranking WHERE member='0'")
                # Deterministic work budget also catches a regression on fast hosts.
                budget=iter(range(800))
                db.set_progress_handler(lambda: next(budget,None) is None, 10000)
                start=time.monotonic()
            self.assertLess(time.monotonic()-start,5)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*),sum(member='5') FROM ranking").fetchone(),(90000,0))

    def test_birth_exclusions_are_applied_before_scheduling_and_leave_unknown_faces(self):
        from . import questions
        self.data['photos'][80]['ineligible']=['a']
        self.data['photos'][100]['ineligible']=['a']
        with patch.object(questions, 'schedule', wraps=questions.schedule) as schedule:
            result = plan(self.data,self.readings,self.shape)
        self.assertIsNone(result['faces'][80]['suggestion'])
        self.assertTrue(any(('80',0) in c['faces'] for c in result['unknown']))
        self.assertFalse(any(c['person']=='a' and ('80',0) in c['faces'] for c in schedule.call_args.args[-2]))

    def test_plan_reuses_links_tracks_relabels_and_never_publishes(self):
        from hosting.people_worker import Reader
        from hosting.people_input import Snapshot
        from .matcher import Gallery
        from .incremental import Links
        from . import plan as planner
        import sys

        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            reader = Reader(folder/'db', sys.executable, folder)
            files = {}
            with closing(sqlite3.connect(reader.path)) as db, db:
                db.execute('CREATE TABLE readings(photo PRIMARY KEY,stamp,model,faces,width,height)')
                for p, rows in self.readings.items():
                    blob = json.dumps([dict(f, vector=f['vector'].astype('<f4').tobytes().hex()) for f in rows])
                    db.execute('INSERT INTO readings VALUES(?,?,?,?,800,600)', (p,'same',VERSION,blob))
                    files[p] = (folder/p, 'same')
            def view():
                return reader.plan(Snapshot('demo', self.data, files))
            # A rejected request must finish, remove its scratch and release the
            # cache so that a corrected request succeeds through a new worker.
            self.data['saved'] = [saved(), saved()]
            with self.assertRaises(RuntimeError):
                view()
            self.assertEqual(list(folder.glob('.face-*')), [])
            self.data['saved'] = []
            first = view()
            self.assertEqual(len([r for r in first['faces'] if r['suggestion']]),80)
            self.assertEqual(len(first['faces']),180)
            self.assertEqual(first['names'], [])
            self.assertEqual(first['faces'][80]['suggestion']['person'], 'a')
            with Links(reader.links) as links, patch.object(Gallery, 'rank', side_effect=AssertionError):
                same = planner.plan(self.data, self.readings, self.shape, links=links)
            self.assertEqual(json.loads(json.dumps(same)), first)
            self.data['photos'][80]['ineligible'] = ['a']
            constrained = view()
            self.assertIsNone(constrained['faces'][80]['suggestion'])
            self.assertFalse(any(c.get('person')=='a' and ['80',0] in c['faces'] for c in constrained['cards']))
            self.data['photos'][80].pop('ineligible')
            for photo in self.data['photos']:
                if photo['names']==['a']:
                    photo.update(names=[], named=False)
            last = view()
            self.assertEqual(last['people']['a']['examples'], 0)
            self.assertIsNone(last['faces'][80]['suggestion'])
            self.assertEqual(last['names'], [])
            self.assertEqual(last, json.loads(json.dumps(plan(self.data, self.readings, self.shape))))
            self.assertEqual(list(folder.glob('.face-*')), [])

    def test_duplicate_or_moved_saved_face_cannot_pass_the_worker_boundary(self):
        from hosting.people_worker import Reader
        from hosting.people_input import Snapshot
        import sys
        result = self.check(saved(who='a'))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            reader = Reader(folder/'db', sys.executable, folder)
            files = {p: (folder/p, 'same') for p in self.readings}
            def child(module, *args):
                out = dict(zip(args[::2], args[1::2]))['--output']
                out.write_text(json.dumps(result), encoding='utf-8')
            def view():
                return reader.plan(Snapshot('demo', self.data, files))
            with patch.object(reader, 'dirty', return_value=[]), patch.object(reader, 'child', child):
                self.assertEqual(view()['names'], [])
                with patch.object(reader,'dirty',side_effect=[[],['80']]),self.assertRaises(FileExistsError):
                    view()
                for key in (80,81):
                    face=result['faces'][key]
                    self.data['photos'][81]['ineligible']=['a']
                    previous=face['suggestion']
                    face['suggestion']=dict(person='a',strength='ask')
                    with self.assertRaises(ValueError):
                        view()
                    face['suggestion']=previous
                self.data['photos'][81].pop('ineligible')
                result['placements'] *= 2
                with self.assertRaises(ValueError):
                    view()
                result['placements'].pop()
                result['placements'][0]['ref'] = ['81', 0]
                with self.assertRaises(ValueError):
                    view()
                result['placements'][0]['ref'] = ['80', 0]
                result['faces'][80]['saved'] = None
                with self.assertRaises(ValueError):
                    view()

    def test_new_faces_share_evidence_and_removed_examples_leave_the_cache(self):
        from .incremental import Links
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)/'links'
            def compare():
                with Links(path) as cache:
                    result = plan(self.data, self.readings, self.shape, links=cache)
                self.assertEqual(result, plan(self.data, self.readings, self.shape))
                return result
            compare()
            for photo in ('extra-a','extra-b'):
                self.data['photos'].append(dict(photo=photo,event=photo,year=2024,names=[],named=False))
                self.readings[photo] = self.readings['80']
                self.shape[photo] = (800,600)
            result=compare()
            self.assertEqual([r['suggestion']['person'] for r in result['faces'][-2:]], ['a','a'])
            self.data['saved'] = [saved(who='a')]
            compare()
            self.data['saved'] = []
            self.data['photos'][0].update(names=[],named=False)
            self.data['photos'][5]['event']='new-day'
            compare()

    def test_improvement_requires_independent_winning_evidence(self):
        from .calibration import improve
        from .matcher import Rule, Evidence
        from .benchmark import Probe
        higher, lower = Rule(.72,.1), Rule(.64,.1)
        def sample(n):
            return [Probe(1,(Evidence(1,.68,(1,2,3)),),True,i%n) for i in range(120)]
        self.assertTrue(improve(lower,higher,sample(120)))
        self.assertFalse(improve(lower,higher,sample(99)))
        self.assertFalse(improve(lower,Rule(.66,.1),sample(120)))
        self.assertFalse(improve(higher,lower,sample(120)))

    def test_household_thresholds_and_separate_label_agreement(self):
        data, readings = example(1600)
        data.pop('answers')
        data.update(interface=2,saved=[])
        data['rule']['calibrate'] = True
        for n,p in enumerate(data['photos']):
            p.update(names=['ab'[n%2]], named=True, event=str(n))
            readings[str(n)][0]['vector'] = self.readings[str(n%2)][0]['vector']
        dimensions = {p:(800,600) for p in readings}
        out = plan(data,readings,dimensions)
        self.assertEqual(out['names'],[])
        for m in 'ab':
            report = out['people'][m]['agreement']
            self.assertGreater(report['checked'],100)
            self.assertEqual(report['wrong'],0)
            self.assertEqual(report['per100'],0)
            self.assertEqual(report['policy'],'starter')  # a tie leaves the baseline intact
            self.assertEqual(out['people'][m]['automatic'],'off')
        self.assertIsNone(out['people']['c']['agreement']['per100'])
        # Bursts with both family members in each event provide at most one
        # independent check per predicted member in each held-out event.
        for n,p in enumerate(data['photos']):
            p['event']=str(n//40)
        bursts = plan(data,readings,dimensions)
        for m in 'ab':
            self.assertGreater(bursts['people'][m]['agreement']['checked'],0)
            self.assertLessEqual(bursts['people'][m]['agreement']['checked'],40)
        for p in data['photos']:
            p['links']=['same-series']
        sparse = plan(data,readings,dimensions)
        self.assertEqual(sparse['people']['a']['agreement']['policy'],'starter')
        self.assertIsNone(sparse['people']['a']['agreement']['per100'])

    def test_strict_candidates_are_separate_from_questions(self):
        rows = self.check()['faces']
        self.assertTrue(rows[0]['reference'])
        self.assertEqual(rows[80]['eligible'],'a')
        self.assertFalse(rows[80]['reference'])
        self.readings['80'][0]['strong'] = False
        self.assertIsNone(self.check()['faces'][80]['eligible'])
        self.readings['80'][0]['strong'] = True
        self.assertIsNone(self.check(saved(is_not=['a']))['faces'][80]['eligible'])
        self.assertIsNone(self.check(saved(who='a'))['faces'][80]['eligible'])

    def test_parent_overrides_and_vetoes(self):
        veto = saved(is_not=['a', 'c'])
        for answer in (veto, saved(nobody=True), saved()):
            out = self.check(answer)
            self.assertEqual(out['placements'], [{'id':'one', 'ref':['80', 0]}])
            self.assertIsNone(out['faces'][80]['suggestion'])
            for group in out['cards'] + out['unknown']:
                self.assertNotIn(('80', 0), group['faces'])
        self.readings['80'].append(dict(self.readings['80'][0], x=.8))
        out = self.check(saved(who='b', is_not=['a', 'c']))
        self.assertEqual(out['faces'][80]['person'], 'b')
        self.assertEqual(out['faces'][80]['saved'], 'one')
        self.assertEqual(out['faces'][80]['source'], 'parent')
        self.assertEqual(out['faces'][81]['suggestion']['person'], 'a')
        questions = {ref:c for c in out['cards'] for ref in c['faces']}
        self.assertEqual(len(questions), sum(len(c['faces']) for c in out['cards']))
        self.assertEqual(questions['80', 1]['kind'], 'match')
        for c in out['cards']:
            self.assertIn(c['kind'], ('match', 'named'))
            for p, _ in c['faces']:
                self.assertEqual(c['person'] in self.data['photos'][int(p)]['names'],
                                 c['kind'] == 'named')

    def test_reorder_missing_neighbour_and_collision(self):
        original = self.readings['80'][0]
        other = dict(original, x=.8, usable=False)
        self.readings['80'] = [other, original]
        out = self.check(saved(who='a'))
        self.assertEqual(out['placements'][0]['ref'], ['80', 1])
        self.assertFalse(out['faces'][80]['usable'])
        self.assertEqual(out['faces'][81]['index'], 1)
        self.assertEqual(out['faces'][81]['saved'], 'one')
        self.readings['80'] = [dict(original,x=.39), original]
        self.assertEqual(self.check(saved())['placements'][0]['unplaced'], 'ambiguous')
        self.readings['80'] = [dict(original,x=.39)]
        out = self.check(saved(who='a'), saved('gone', 'outside'))
        self.assertEqual([r['unplaced'] for r in out['placements']], ['missing','not_in_plan'])
        self.assertIsNone(out['faces'][80]['suggestion'])
        self.readings['80'] = [original]
        out = self.check(saved(who='a'), saved('two', x=.31))
        self.assertEqual([r['unplaced'] for r in out['placements']], ['collision']*2)
        self.assertIsNone(out['faces'][80]['person'])

    def test_aspect_ratio_boundary_and_missing_label(self):
        self.shape['80'] = (1616, 1200)
        self.assertIn('ref', self.check(saved())['placements'][0])
        self.shape['80'] = (1617, 1200)
        self.assertEqual(self.check(saved())['placements'][0]['unplaced'], 'geometry')
        self.readings['0'] = []
        out = self.check(saved('old', '0', who='a'), saved('veto', '1', is_not=['b']))
        self.assertEqual(out['placements'][0]['unplaced'], 'missing')
        self.assertIsNone(out['faces'][0]['person'])

    def test_atomic_refusal_and_same_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            db, source, output = (Path(d)/n for n in ('readings','input','plan'))
            with closing(sqlite3.connect(db)) as c, c:
                c.execute('CREATE TABLE readings(photo,model,faces,width,height)')
                for p, items in self.readings.items():
                    raw = json.dumps(items, default=lambda v:v.astype('<f4').tobytes().hex())
                    c.execute('INSERT INTO readings VALUES(?,?,?,?,?)',(p, VERSION, raw, *self.shape[p]))
            def write(entries):
                self.data['saved'] = entries
                source.write_text(json.dumps(self.data), encoding='utf-8')
            write([saved(who='b')])
            execute(db, source, output)
            before = output.read_bytes()
            execute(db, source, output)
            self.assertEqual(output.read_bytes(), before)
            for bad in [saved(), saved('x', who='b', nobody=True), saved('x', who='a', is_not=['a']),
                        saved('x',width=True), saved('x',x=float('nan')), saved('x',size=0),
                        saved('x',nobody=1), saved('x',is_not=['b','b']), saved('x',is_not=['absent']), {}]:
                write([saved(),bad])
                with patch('sys.argv',['plan','--input',str(source),'--faces',str(db),'--output',str(output)]):
                    self.assertEqual(main(),3)
                self.assertEqual(output.read_bytes(), before)
            self.assertEqual(len(list(Path(d).iterdir())), 3)
