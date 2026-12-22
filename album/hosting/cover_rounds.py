"""Conditional event-cover decisions and background passes. No image work in a write."""
from contextlib import closing
from dataclasses import dataclass
import json
import time

if __package__:
    from . import cover_evidence as evidence, stills, training, training_journal as journal
else:
    import cover_evidence as evidence, stills, training, training_journal as journal


def migrate(db):
    db.execute("CREATE TABLE automatic_cover(event TEXT PRIMARY KEY,photo TEXT,version INTEGER)")
    db.execute("""CREATE TRIGGER expire_automatic AFTER INSERT ON event_cover_vote
                BEGIN DELETE FROM automatic_cover WHERE event=NEW.event; END""")


def manual(db, event):
    return db.execute('SELECT photo FROM event_cover_vote WHERE event=?',(event,)).fetchone()


def automatic(db, event):
    row = db.execute('SELECT photo FROM automatic_cover WHERE event=?',(event,)).fetchone()
    return row[0] if row else None


def update(db, event, photo):
    if photo is None:
        db.execute('DELETE FROM automatic_cover WHERE event=?',(event,))
    else:
        db.execute('INSERT OR REPLACE INTO automatic_cover VALUES(?,?,?)',
                   (event,photo,journal.rule(db,'covers')[0]))


def undo(db, kind, event, applied, original):
    if kind!='event' or manual(db,event) or automatic(db,event)!=applied:
        return False
    if original and db.execute("SELECT 1 FROM photo_hold WHERE photo=? AND released IS NULL UNION SELECT 1 FROM admin_purged WHERE photo=?",
                               (original,original)).fetchone():
        return False
    update(db,event,original)
    return True


@dataclass(frozen=True)
class Case:
    event: str
    photos: tuple
    values: dict
    score: float
    kind: str = 'border'

    def subject(self):
        return dict(event=self.event,photos=self.photos,face='',values={p:self.values[p] for p in self.photos})


def select(cards, seen):
    eligible = [c for c in cards if not any((p,'') in seen for p in c.photos)]
    for card in sorted(eligible,key=lambda c:(c.score,c.event))[:10]:
        yield card,'border'


def decide(db, rid, actor):
    for raw,answer in db.execute("""SELECT q.subject,a.answer FROM training_question q
              JOIN training_answer a ON q.id=a.question WHERE q.round=? AND a.undone IS NULL
              AND a.answer!='unsure'""",(rid,)):
        item = json.loads(raw)
        event,keys = item['event'],item['photos']
        if manual(db,event):
            continue
        key = keys[dict(first=0,second=1,third=2,current=0)[answer]]
        if db.execute("""SELECT 1 FROM photo_hold WHERE photo=? AND released IS NULL
                      UNION SELECT 1 FROM admin_purged WHERE photo=?""",(key,key)).fetchone():
            continue
        evidence.vote(db,event,key,[dict(id=k) for k in keys],item['values'],actor)


class Covers:
    job_kinds = ('index-new', 'rescore-all', 'run')
    module = 'covers'

    def __init__(self,admin):
        self.admin = admin
        for group,method in [('sources',self.request),('learners',self.learn),('targets',self.targets),
                             ('decisions',decide),('restore',undo)]:
            vars(admin).setdefault('training_'+group,{})[self.module] = method

    def request(self, db):
        return training.Rescore(tuple(self.targets(db)))

    def targets(self, db):
        # The catalog has already been loaded. Never acquire its lock from the writer.
        ids = set().union(*self.admin.store.photo_ids.values())
        ids.update('upload-'+k for k, in db.execute("SELECT id FROM upload_files WHERE status='published'"))
        return sorted(ids-{p for p, in db.execute('SELECT photo FROM admin_purged')})

    def learn(self, db, prior):
        # A restore uses these weights directly. Keep saved rules subject to
        # active holds too, without opening the catalogue in the writer.
        votes = db.execute("""SELECT id,event,photo,delta,actor FROM event_cover_vote AS v
                              WHERE NOT EXISTS (SELECT 1 FROM photo_hold AS h
                                                WHERE h.photo=v.photo AND h.released IS NULL)
                                AND NOT EXISTS (SELECT 1 FROM admin_purged AS p WHERE p.photo=v.photo)
                              ORDER BY id""").fetchall()
        return dict(weights=evidence.checked(db,votes,[]),rounds=db.execute(
            "SELECT count(*) FROM training_round WHERE module='covers' AND closed IS NOT NULL").fetchone()[0])

    def __call__(self,part):
        if not part.last:
            return lambda db: None
        admin = self.admin
        with closing(admin.store.connect()) as db:
            stamp = admin.cover_stamp(db,part.scope)
            versions = dict(db.execute("""SELECT object_id,max(version_after) FROM training_action
                    WHERE module='covers' AND object_type='event' GROUP BY object_id"""))
            version,raw = journal.rule(db,'covers')
            rule = json.loads(raw)
            votes = db.execute("SELECT id,event,photo,delta,actor FROM event_cover_vote ORDER BY id").fetchall()
            protected = {e for _,e,*_ in votes}
            restored = db.execute("SELECT source='restore' FROM training_rule WHERE module='covers' AND version=?",
                                  (version,)).fetchone()
            hidden = admin.hidden_ids()
            all_events = admin.store.events()
            if part.scope is not None:
                scope_ids = set(part.scope[0])
                needed = set(scope_ids)
                if len(votes) >= 16 and not (restored and restored[0]):
                    if __package__:
                        from .series_rounds import cover_examples
                    else:
                        from series_rounds import cover_examples
                    needed.update(s['event'] for s in cover_examples(db) if isinstance(s.get('event'), str))
                events = [e for e in all_events if not e.get('deleted') and e['id'] in needed]
                stacks = (admin.active_stacks(db, event=next(iter(scope_ids)))
                          if len(scope_ids) == 1 else admin.active_stacks(db))
                scoped_photos = sorted({p['id'] for e in events for p in e['photos']})
                quality = (dict(db.execute('SELECT photo,sharp FROM photo_quality WHERE photo IN (SELECT value FROM json_each(?))',
                                           (json.dumps(scoped_photos),))) if scoped_photos else {})
            else:
                events = all_events
                stacks = admin.active_stacks(db)
                quality = dict(db.execute('SELECT photo,sharp FROM photo_quality'))
            admin.store.confirmed_names(events)
            values,weights = evidence.collect(admin,db,events,hidden,votes,{p for p, in stamp[-1]},quality=quality)
            initial = part.kind=='index-new' and version==1 and not votes and not part.retry.startswith('round:')
            if initial:
                already = set(versions) | {k for k, in db.execute('SELECT event FROM automatic_cover')}
            if restored and restored[0]:
                weights = rule.get('weights',evidence.PRIORS)
            fresh = {p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?',(part.job,))}
        asking = part.retry.startswith('round:')
        run = int(part.retry[4:]) if part.kind=='run' else None
        cards,changes = [],{}
        for event in events:
            key = event['id']
            if event.get('deleted') or key in protected or (part.scope is not None and key not in part.scope[0]):
                continue
            ids = [p['id'] for p in stills.stills(event['photos']) if p['id'] not in hidden]
            if len(ids)<2 or part.kind=='index-new' and fresh.isdisjoint(ids):
                continue
            current = event.get('cover') if event.get('cover') in ids else ids[0]
            omitted = set()
            for shown,others in stacks.get(key,{}).values():
                if shown in ids:
                    omitted.update({shown,*others}-{current if current in others else shown})
            first = (initial and key not in already and fresh.issuperset(ids) and not (restored and restored[0])
                     and all(quality.get(k) is not None for k in ids if k not in omitted))
            def score(k):
                if first:
                    return evidence.first_score(values[k], quality[k])
                return sum(w*v for w,v in zip(weights,values[k]))
            options = sorted((p for p in ids if p!=current and p not in omitted),key=score,reverse=True)
            if not options:
                continue
            gain = score(options[0])-score(current)
            if not asking and gain>.05:
                changes[key]=options[0]
                options[0],current=current,options[0]
            if asking or part.kind=='index-new' or (not (restored and restored[0]) and rule.get('rounds',0)<3):
                others = sorted(options,key=score,reverse=True)
                margin = score(current)-score(others[0])
                if asking or margin<=.12:
                    cards.append(Case(key,(current,*others[:2]),values,abs(margin)))

        chosen = ()
        if cards:
            with closing(admin.store.connect()) as db:
                chosen = training.choose(db, 'covers', cards)

        def apply(db):
            if admin.cover_stamp(db,part.scope)!=stamp or journal.rule(db,'covers')[0]!=version:
                raise FileExistsError
            rid = run
            if changes and not rid:
                rid = db.execute("""INSERT INTO training_run(module,version,started,state,report)
                      VALUES('covers',?,?,'running','{}')""",(version,time.time())).lastrowid
            for event,photo in changes.items():
                previous = automatic(db,event)
                if previous==photo or manual(db,event):
                    continue
                update(db,event,photo)
                journal.record(db,'covers','event',event,'changed',previous,photo,run=rid,expected=versions.get(event,0))
            if rid:
                journal.complete(db,rid)
                db.execute("""UPDATE training_run SET report=json_set(report,'$.changed',0)
                           WHERE id=? AND report='{}'""",(rid,))
            if cards and not training.pending(db,'covers'):
                training.save_round(db,'covers',version,'',chosen)
            if rid or cards:
                db.execute("UPDATE training_module SET revision=revision+1 WHERE module='covers'")
        return apply
