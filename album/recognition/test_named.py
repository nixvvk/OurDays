import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .guided import guided_round
from .named import named_cards
from .matcher import Evidence, Rule
from .questions import schedule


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
            rows = [dict(photo=p, index=i, person=m, source=source, suggestion=None)
                    for (p, i), (m, source) in labels.items()]
            first = guided_round(cards, rows, photos, 1)
            self.assertGreater(len(cards), len(first))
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

    def test_bound_and_avoid_missing_or_vetoed_members(self):
        photos = {str(n):dict(event=str(n), year=2015, names=['a','unknown'], named=True)
                  for n in range(25)}
        faces = {(p,0):dict(usable=p!='0',strong=True,size=.1,vector=np.ones(1)) for p in photos}
        cards = named_cards(photos, faces, {}, {('1',0)}, {}, ['a'])
        self.assertEqual([len(c['faces']) for c in cards], [12, 11])
        asked = {k for c in cards for k in c['faces']}
        self.assertEqual(asked, set(faces) - {('0', 0), ('1', 0)})

    def test_incoherent_anchors_and_bursts_remain_reachable(self):
        photos = {str(n): dict(event=str(n//2), year=2015, names=['a'], named=True)
                  for n in range(8)}
        faces = {(p, 0): dict(usable=True, strong=True, size=.1, vector=np.eye(2)[int(p)//4])
                 for p in photos}
        cards = named_cards(photos, faces, {}, set(), {}, ['a'])
        self.assertEqual([[p for p, _ in c['faces']] for c in cards],
                         [['0', '2'], ['4', '6'], ['1', '3'], ['5', '7']])
        self.assertEqual(guided_round(cards, [], photos, 1), cards[:1])


class ShortRounds(unittest.TestCase):
    def setUp(self):
        self.photos, self.faces, self.labels, self.blocked = {}, {}, {}, set()
        self.ranks, self.matches = {}, []

    def add(self, p, vector=0, names=(), index=0, event='event', fixed=None):
        k = p, index
        self.photos[p] = dict(event=event, year=2020, names=list(names), named=bool(names))
        self.faces[k] = dict(usable=True, strong=True, size=.1, vector=np.eye(3)[vector])
        if fixed:
            self.labels[k] = fixed, 'parent'
            self.blocked.add(k)
        return k

    def match(self, key, member, score):
        self.ranks[key] = [Evidence('abc'.index(member)+1, score, (1,))]
        self.matches.append(dict(kind='match', person=member, faces=[key], why='possible_match'))

    def run_plan(self):
        rows = []
        for (p, i), face in self.faces.items():
            person, source = self.labels.get((p, i), (None, None))
            rank = self.ranks.get((p, i), [])
            guess = dict(person='abc'[rank[0].member-1], strength='ask') if rank else None
            rows.append(dict(photo=p, index=i, usable=face['usable'], person=person,
                             source=source, suggestion=guess))
        cards, reserved = schedule(self.photos, self.faces, self.labels, self.blocked, self.ranks,
                                   list('abc'), rows, self.matches, Rule(.68, .10, .40))
        keys = [k for c in cards for k in c['faces']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(len({k[0] for k in c['faces']}) == len(c['faces']) <= 12 for c in cards))
        return cards, reserved, rows

    def test_first_confirmation_recovers_neighbours_without_upgrading_them(self):
        self.add('ref', fixed='a')
        self.add('ref', index=1)
        self.add('different', event='elsewhere')
        self.blocked.add(self.add('veto'))
        self.add('poor')
        self.faces['poor', 0]['usable'] = False
        self.add('one')
        self.add('two')
        self.add('tag', names='a')
        cards, reserved, rows = self.run_plan()
        self.assertEqual(reserved, {('one', 0), ('two', 0)})
        self.assertEqual([r['suggestion'] for r in rows if r['suggestion']],
                         [dict(person='a', strength='ask')]*2)
        self.assertEqual([c['kind'] for c in cards], ['match', 'named'])
        self.assertEqual(guided_round(cards, rows, self.photos, 2), cards[:1])
        self.add('conflict', fixed='b')
        self.assertFalse(self.run_plan()[1])

    def test_library_name_cannot_steal_a_missing_name(self):
        self.match(self.add('pair', names='a'), 'b', .72)
        self.add('pair', vector=1, names='a', index=1)
        self.match(self.add('compete'), 'b', .47)
        self.match(self.add('compete', index=1), 'b', .71)
        cards, _, rows = self.run_plan()
        self.assertEqual([(c['person'], c['faces']) for c in cards],
                         [('b', [('pair', 0), ('compete', 1)]), ('a', [('pair', 1)])])
        self.assertEqual(rows[0]['suggestion']['person'], 'b')
        self.assertIsNone(rows[1]['suggestion'])

    def test_three_rounds_with_known_truth_and_optional_stopping(self):
        # A long run of bursts must not obscure the second person.
        for m, n in [('a', 240), ('b', 60)]:
            for i in range(n):
                self.match(self.add(m+str(i), 'ab'.index(m), event=str(i//3)), m, .8)
        cards, _, rows = self.run_plan()
        covered = set()
        for number in range(1, 4):
            batch = guided_round(cards, rows, self.photos, number)
            self.assertLessEqual(len(batch), 10)
            if number == 1:
                self.assertEqual({c['person'] for c in batch[:2]}, {'a', 'b'})
            for card in batch:
                for key in card['faces']:
                    self.assertTrue(key[0].startswith(card['person']))
                    self.assertNotIn(key, covered)
                    covered.add(key)
            cards = [c for c in cards if c not in batch]
        self.assertEqual(covered, set(self.faces))
        cards, _, rows = self.run_plan()
        self.assertEqual(len(guided_round(cards, rows, self.photos, 5)), 10)
        self.assertFalse(guided_round(cards, rows, self.photos, 6))
        with self.assertRaises(ValueError):
            guided_round(cards, rows, self.photos, 0)


class GuidedSetup(unittest.TestCase):
    def test_examples_are_optional_and_bursts_count_once(self):
        from .guided import setup_round
        photos = {str(i): dict(event=str(i//2), year=2015) for i in range(6)}
        rows = [dict(photo=str(i), index=0, source='parent', person='a', suggestion=None)
                for i in range(3)]
        rows.append(dict(photo='3', index=0, source=None, person=None,
                         suggestion=dict(strength='sure', person='b')))
        card = dict(kind='match', person='b', faces=[['3', 0]])
        result = dict(interface=2, cards=[card], faces=rows,
                      people={'a': dict(examples=3), 'b': dict(examples=0)})
        step = setup_round(result, photos, 1)
        self.assertEqual(step['step'], 'examples')
        self.assertEqual(step['cards'], [])
        self.assertEqual(step['examples'], [
            dict(person='a', needed=1, exclude_events=['0','1']),
            dict(person='b', needed=3, exclude_events=[])])
        rows.append(dict(photo='4', index=0, source='position', person='a', suggestion=None))
        self.assertEqual(setup_round(result, photos, 1, skipped=['b'])['cards'], [card])
        self.assertEqual(setup_round(result, photos, 3)['step'], 'review')
        self.assertEqual(setup_round(result, photos, 4)['step'], 'pause')
        self.assertEqual(setup_round(result, photos, 4, continue_after_three=True)['cards'], [card])
        self.assertEqual(setup_round(result, photos, 6, continue_after_three=True)['step'], 'pause')
        self.assertEqual(setup_round(dict(result, cards=[]), photos, 3)['step'], 'pause')
