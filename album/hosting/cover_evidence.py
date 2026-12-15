"""Versioned cover evidence. Never infer new features for a historical choice."""
from contextlib import closing
import json
import sqlite3

PRIORS = (.32,.12,.55,.18,.18,.16,.08,.08,.04)


def migrate(db):
    db.execute('CREATE TABLE cover_examples(event TEXT PRIMARY KEY,version INTEGER,choices TEXT)')
    db.execute('CREATE TABLE cover_tone(photo TEXT PRIMARY KEY,light REAL,contrast REAL)')
    db.execute("""CREATE TRIGGER forget_cover_choices AFTER DELETE ON event_cover_vote
                BEGIN DELETE FROM cover_examples WHERE event=OLD.event; END""")


def family(members):
    return {a.strip().casefold():m['id'] for m in members
            if m.get('group','family')=='family' and m.get('kind')!='pet'
            for a in [*m['name'].values(),*m['aliases']] if a}


def boxes(people, db):
    active = db.execute("SELECT active FROM people_generation WHERE ready=revision").fetchone()
    if (getattr(people.store,'recognition_block',None) or not active or not active[0] or
            not people.available() or people.path == people.original):
        return {}
    try:
        with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
            if index.execute('SELECT generation FROM meta').fetchone()!=active:
                return {}
            return dict(index.execute("SELECT photo,max(w*h) FROM face WHERE strong=1 GROUP BY photo"))
    except sqlite3.Error:
        return {}


def features(photos, aliases, favourites, quality, tones, area):
    tags = {p['id']:set(p.get('people',[])+p.get('selections',[])) for p in photos}
    present = {k:{aliases[a.strip().casefold()] for a in names if a.strip().casefold() in aliases}
               for k,names in tags.items()}
    group = set().union(*present.values())
    result = {}
    for n,p in enumerate(photos):
        key = p['id']
        light,contrast = tones.get(key,(0.,0.))
        result[key] = (min(4,len(tags[key]))/4,int((p.get('width') or 0)>(p.get('height') or 0)),
                       int(key in favourites),min(1,(quality.get(key) or 0)/200),area.get(key,0.) or 0.,
                       len(present[key])/max(1,len(group)),light,contrast,1-abs(2*n/max(1,len(photos)-1)-1))
    return result


def delta(values, winner, options):
    rest = [values[p] for p in options if p!=winner]
    return [x-sum(r[k] for r in rest)/len(rest) for k,x in enumerate(values[winner])]


def weights(votes, stacks):
    out = []
    for k,prior in enumerate(PRIORS):
        # A legacy answer says nothing about a feature that wasn't measured.
        known = [row[k] for row in votes if len(row)>k]
        change = sum(known) + .5*sum(row[k] for row in stacks)
        out.append(prior+change/(4+len(known)+len(stacks)))
    return out


def collect(admin, db, events, hidden, votes, favourites):
    if __package__:
        from .series_rounds import cover_examples
    else:
        from series_rounds import cover_examples
    aliases = family(admin.store.site_settings()['members'])
    quality = dict(db.execute('SELECT photo,sharp FROM photo_quality'))
    tones = {k:(a,b) for k,a,b in db.execute('SELECT * FROM cover_tone')}
    area = boxes(admin.people,db)
    values = {}
    for event in events:
        if not event.get('deleted'):
            photos = [p for p in event['photos'] if p['id'] not in hidden]
            values.update(features(photos,aliases,favourites,quality,tones,area))
    weak = []
    for signal in cover_examples(db):
        keys = signal['photos']
        if len(set(keys))>1 and all(k in values for k in keys):
            weak.append(delta(values,signal['cover'],keys))
    return values,weights([json.loads(d) for _,_,p,d,_ in votes if p not in hidden],weak)


def vote(db, event, selected, picks, values, actor):
    shown = {p['id']:values[p['id']] for p in picks}
    row = delta(values,selected,shown)
    db.execute('DELETE FROM event_cover_vote WHERE event=?',(event,))
    db.execute('INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,?)',
               (event,selected,json.dumps(row),actor))
    db.execute('INSERT INTO cover_examples VALUES(?,2,?)',(event,json.dumps(shown)))
