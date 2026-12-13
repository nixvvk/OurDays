import json
import unittest

from .parity import measure, upper95


class ParityTests(unittest.TestCase):
    def test_blind_replay_and_accounting(self):
        def answer(i, m=None):
            return dict(id=str(i), photo='pic'+str(i), is_not=['other'], nobody=False, **{'is':m})
        data = dict(interface=2,saved=[answer(1,'first'),answer(2,'second'),answer(3),answer(4)])
        placements = [dict(id=str(i),ref=['pic'+str(i),0]) for i in (1,3,4)]
        placements.append(dict(id='2',unplaced='geometry'))
        def replay(request, readings, dimensions):
            if request['saved']:
                return dict(placements=placements)
            rows = [dict(photo='pic'+str(i),index=0,suggestion=dict(person=m,strength='sure'))
                    for i,m in [(1,'first'),(3,'other'),(4,'unknown')]]
            cards = [dict(person=row['suggestion']['person'],faces=[[row['photo'],0]]) for row in rows]
            return dict(faces=rows,cards=cards,unknown=[])

        def run():
            return measure(data, {}, {}, [dict(person='second',faces=['2'])], {'1','3','4'},
                           {str(i):1 for i in range(1,5)}, 2, replay)

        r = run()
        self.assertEqual((r['saved'],r['placed'],r['unchanged_placed']), (4,3,3))
        self.assertEqual((r['previous']['correct_offer'],r['new']['correct_offer']), (1,1))
        self.assertEqual(r['new']['repeated_veto'],1)
        self.assertEqual((r['sure']['checked'],r['sure']['wrong'],r['sure']['blocks']), (2,1,1))
        self.assertNotIn('pic',json.dumps(r))
        self.assertNotIn('other',json.dumps(r))
        self.assertEqual(len(data['saved']),4)
        placements.pop()
        with self.assertRaises(ValueError):
            run()

    def test_error_bounds(self):
        self.assertIsNone(upper95(0,0))
        self.assertAlmostEqual(upper95(0,1),.95)
        self.assertLess(upper95(0,300),.01)
        self.assertLess(upper95(1,473),.01)
        self.assertGreater(upper95(1,472),.01)
