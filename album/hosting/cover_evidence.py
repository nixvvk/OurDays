"""Versioned cover evidence. Never infer new features for a historical choice."""
from contextlib import closing
import hashlib
import json
import math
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


def current_index(people, db):
    active = db.execute("SELECT active FROM people_generation WHERE ready=revision").fetchone()
    if (getattr(people.store,'recognition_block',None) or not active or not active[0] or
            not people.available() or people.path == people.original):
        return None
    return active


def boxes(people, db):
    active = current_index(people, db)
    if not active:
        return {}
    try:
        with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
            if index.execute('SELECT generation FROM meta').fetchone()!=active:
                return {}
            return dict(index.execute("SELECT photo,max(w*h) FROM face WHERE strong=1 GROUP BY photo"))
    except sqlite3.Error:
        return {}


def _centre(spans, room):
    """Retain the outer edges of a group, including an off-centre face."""
    first = min(left for left, _, _ in spans)
    last = max(right for _, right, _ in spans)
    if last-first <= room or len(spans)==1:
        return (first+last)/2
    # In a tight crop, slide the window along the edges. Each complete face
    # counts, with larger faces breaking ties. Centre on a lone oversized face.
    best = None
    for left, right, area in spans:
        start = min(left, 1-room)
        inside = [s for s in spans if start <= s[0] and s[1] <= start+room+1e-9]
        if inside:
            centre = (min(a for a,_,_ in inside)+max(b for _,b,_ in inside))/2
            score = (len(inside),sum(a for _,_,a in inside),-abs(centre-.5),centre)
        else:
            centre = (left+right)/2
            score = (0,area,-abs(centre-.5),centre)
        best = max(best,score) if best is not None else score
    return best[-1]


def face_focus(boxes, shape, quarter_turns=0):
    """A single display point. Face rectangles, identity and scores stay local."""
    x_spans, y_spans = [], []
    for x,y,w,h in boxes:
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (x,y,w,h)):
            continue
        left,top,right,bottom = max(0,x),max(0,y),min(1,x+w),min(1,y+h)
        if left >= right or top >= bottom:
            continue
        area = (right-left)*(bottom-top)
        x_spans.append((left,right,area))
        y_spans.append((top,bottom,area))
    if not x_spans:
        return None
    # Keep similarly sized faces together. A cluster of tiny background
    # detections must not outvote the person in the foreground.
    minimum_area = .15 * max(area for _,_,area in x_spans)
    x_spans = [s for s in x_spans if s[2] >= minimum_area]
    y_spans = [s for s in y_spans if s[2] >= minimum_area]
    # One point must work for both the narrow phone cards and wide covers.
    if quarter_turns % 2:
        # The display transform rotates the point later. Only swap the
        # constraints here, keeping the point in source coordinates.
        x_room,y_room = 1/(shape*1.95),1.17*shape
    else:
        x_room,y_room = 1.17/shape,shape/1.95
    return [round(_centre(x_spans,min(1,x_room)),4),
            round(_centre(y_spans,min(1,y_room)),4)]


def crop_points(people, db, photos, turns):
    """Read only visible, unpinned photos from the completed local pass."""
    active = current_index(people, db)
    if not active or not photos:
        return {}
    try:
        with closing(sqlite3.connect(people.path.absolute().as_uri()+'?mode=ro',uri=True)) as index:
            index.execute('BEGIN')
            if index.execute('SELECT generation FROM meta').fetchone()!=active:
                return {}
            grouped = {}
            for key,x,y,w,h in index.execute("""
                    SELECT f.photo,f.x,f.y,f.w,f.h FROM json_each(?) p
                    JOIN face f ON f.photo=p.value""",(json.dumps(list(photos)),)):
                grouped.setdefault(key,[]).append((x,y,w,h))
    except (sqlite3.Error,OSError):
        return {}
    result = {}
    for key,boxes_for_photo in grouped.items():
        p = photos[key]
        width,height = p.get('width'),p.get('height')
        shape = width/height if all(isinstance(v,(int,float)) and v>0 and math.isfinite(v) for v in (width,height)) else 4/3
        point = face_focus(boxes_for_photo,shape,turns.get(key,0))
        if point:
            result[key] = point
    return result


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


def checked(db, votes, weak):
    """Keep whole events for validation. Never reconstruct old alternatives."""
    default = list(PRIORS)
    if len(votes) < 16:
        return default
    offered = {e:json.loads(raw) for e,raw in db.execute(
        'SELECT event,choices FROM cover_examples WHERE version=2')}
    labels = {e:p for _,e,p,_,_ in votes if p in offered.get(e,{})}
    held, pictures = {}, set()
    for event in sorted(labels,key=lambda e:hashlib.sha256(e.encode()).digest()):
        row = offered[event]
        if len(row) < 2 or not pictures.isdisjoint(row):
            continue
        held[event] = row
        pictures.update(row)
        if len(held) == max(8,len(labels)//5):
            break
    if len(held) < 8:
        return default
    train = {e:json.loads(delta) for _,e,p,delta,_ in votes if e not in held
             and p not in pictures and pictures.isdisjoint(offered.get(e,{}))}
    if len(train) < 8:
        return default
    extra = [row for e,keys,row in weak if e not in held and pictures.isdisjoint(keys)]
    candidate = weights(list(train.values()),extra)

    def correct(policy):
        def score(features):
            return sum(w*x for w,x in zip(policy,features))
        return sum(max(row,key=lambda k:score(row[k])) == labels[e] for e,row in held.items())

    return candidate if correct(candidate) > correct(default) else default


def first_score(row, sharp):
    """First event pick only. Keep the vote feature scale and stack ranking intact."""
    people, wide, star, _, area, family_count, light, contrast, position = row
    return (.32*people + .12*wide + .55*star + .30*min(1., sharp/7000)
            + .18*area + .16*family_count + .02*light + .02*contrast + .04*position)


def collect(admin, db, events, hidden, votes, favourites, *, quality=None):
    if __package__:
        from .series_rounds import cover_examples
    else:
        from series_rounds import cover_examples
    aliases = family(admin.store.site_settings()['members'])
    if quality is None:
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
            weak.append((signal['event'],keys,delta(values,signal['cover'],keys)))
    return values,checked(db,[row for row in votes if row[2] not in hidden],weak)


def vote(db, event, selected, picks, values, actor):
    shown = {p['id']:values[p['id']] for p in picks}
    row = delta(values,selected,shown)
    db.execute('DELETE FROM event_cover_vote WHERE event=?',(event,))
    db.execute('INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,?)',
               (event,selected,json.dumps(row),actor))
    db.execute('INSERT INTO cover_examples VALUES(?,2,?)',(event,json.dumps(shown)))
