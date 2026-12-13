import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .named import named_cards, combine


class NamedQuestions(unittest.TestCase):
    def test_two_rounds_without_positions(self):
        names = list('abcde')
        photos, faces, labels, truth, confirmed = {}, {}, {}, {}, set()
        for i, person in enumerate(names):
            for year in range(2000, 2020, 5):
                for event in range(3):
                    for frame in range(3):
                        ref = f'{year}-{person}-{event}-{frame}'
                        key = (ref, 0)
                        photos[ref] = dict(event=ref[:-2], year=year, named=True, names=[person])
                        faces[key] = dict(usable=True, strong=True, size=.1, vector=np.eye(5)[i])
                        labels[key] = person, 'single'
                        truth[key] = person, year
        for _ in range(2):
            cards = named_cards(photos, faces, labels, set(), {}, names)
            first = cards[:10]
            self.assertEqual(len(first), 10)
            for card in first:
                self.assertEqual(card['kind'], 'named')
                self.assertEqual(len(card['faces']), 3)
                for key in card['faces']:
                    self.assertEqual(truth[key][0], card['person'])
                    labels[key] = card['person'], 'parent'
                    confirmed.add(truth[key])
        self.assertEqual(confirmed, set(truth.values()))

    def test_few_examples_first_and_no_duplicate_questions(self):
        photos = {p:dict(event=p, year=y, names=['a','b'], named=True)
                  for p,y in [('old',2000), ('new',2020), ('seed',2001)]}
        faces = {(p,i):dict(usable=True, strong=True, size=.1, vector=np.eye(2)[i])
                 for p in photos for i in range(2)}
        labels = {('seed',0):('a','parent')}
        cards = named_cards(photos, faces, labels, {('seed',1)}, {}, ['a','b'])
        self.assertEqual((cards[0]['person'],cards[0]['faces'][0][0]), ('b','old'))
        asked = [k for c in cards for k in c['faces']]
        self.assertEqual(len(asked),len(set(asked)))
        self.assertFalse(any(k[0]=='seed' for k in asked))
        rows = [dict(photo=p,index=i,suggestion=True) for p,i in asked]
        self.assertEqual(combine(cards,[dict(faces=asked)],rows),cards)
        self.assertTrue(all(r['suggestion'] is None for r in rows))

    def test_bound_and_avoid_missing_or_vetoed_members(self):
        photos = {str(n):dict(event=str(n), year=2015, names=['a','unknown'], named=True)
                  for n in range(25)}
        faces = {(p,0):dict(usable=p!='0',strong=True,size=.1,vector=np.ones(1)) for p in photos}
        cards = named_cards(photos, faces, {}, {('1',0)}, {}, ['a'])
        self.assertEqual(len(cards), 1)
        self.assertEqual(len(cards[0]['faces']), 12)
        self.assertFalse({('0',0),('1',0)}.intersection(cards[0]['faces']))
