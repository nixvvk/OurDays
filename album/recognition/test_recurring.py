"""Fictional vectors with controlled similarities. No images or weights."""
import unittest
try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from .plan import plan


class RecurringTests(unittest.TestCase):
    def setUp(self):
        self.photos, self.readings = [], {}
        self.v = np.eye(128, dtype=np.float32)

    def put(self, key, *vectors, event=None, named=False):
        self.photos.append(dict(photo=key, event=event or key, named=named, names=['known'] if named else [],
                                year=2000+len(self.photos)%10))
        self.readings[key] = [dict(x=.1+n*.3,y=.4,size=.22,strong=True,usable=True,vector=v)
                              for n,v in enumerate(vectors)]

    def groups(self, **params):
        data = dict(interface=2, people=[dict(id='known',kind='member')], photos=self.photos,
                    saved=[],hints=params.pop('hints',[]),rule=dict(version='test',score=.68,margin=.1,line=.4),**params)
        return plan(data,self.readings,{k:(800,600) for k in self.readings})['unknown']

    def test_frequency_is_not_a_card_size_and_relative_never_appears_alone(self):
        for i in range(40):
            self.put(f'a{i}', self.v[0], self.v[1], named=True)
        for i in range(12):
            self.put(f'b{i}', self.v[2])
        for i in range(5):
            self.put(f'c{i}', self.v[3], event='same')
        # The named companion is positioned in each picture.
        self.hints = [dict(photo=f'a{i}',person='known',x=.1,y=.4,size=.22) for i in range(40)]
        result = self.groups(hints=self.hints)
        self.assertEqual([len(g['members']) for g in result],[40,12])
        self.assertTrue(all(i==1 for _,i in result[0]['members']))
        self.assertEqual(len(result[0]['faces']),6)
        self.assertEqual(len({dict((p['photo'],p['year']) for p in self.photos)[k] for k,_ in result[0]['faces']}),6)

    def test_siblings_in_the_same_picture_and_a_weak_bridge_stay_separate(self):
        sibling = .64*self.v[0]+np.sqrt(1-.64**2)*self.v[1]
        for i in range(9):
            self.put(str(i),self.v[0],sibling)
        self.put('bridge',(self.v[0]+sibling)/np.linalg.norm(self.v[0]+sibling))
        groups = self.groups()
        self.assertEqual([len(g['members']) for g in groups],[9,9])
        for g in groups:
            self.assertEqual(len({i for p,i in g['members']}),1)

    def test_several_years_of_photos_without_a_display_cutoff(self):
        for i in range(1000):
            self.put(str(i),self.v[0])
        group, = self.groups()
        self.assertEqual(len(group['members']),1000)
        self.assertEqual(len(group['faces']),6)

    def test_an_attachment_cannot_be_a_bridge_between_two_cores(self):
        for n in range(5):
            self.put('a'+str(n), self.v[0])
            self.put('b'+str(n), self.v[1])
        self.put('link',.70*self.v[0]+.70*self.v[1]+np.sqrt(.02)*self.v[2])
        self.assertEqual([len(g['members']) for g in self.groups()],[5,5])

    def test_distant_centres_and_explicit_separation(self):
        for i in range(45):
            self.put(f'a{i:02}',self.v[i])
        self.put('z',self.v[0])
        self.assertEqual(len(self.groups()),1)
        self.assertEqual(self.groups(separate=[[['a00',0],['z',0]]]),[])
