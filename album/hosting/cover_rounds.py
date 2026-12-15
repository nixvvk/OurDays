"""Conditional event-cover decisions and background passes. No image work in a write."""
from contextlib import closing
from dataclasses import dataclass
import json
import time

if __package__:
    from . import cover_evidence as evidence, processing, training, training_journal as journal
else:
    import cover_evidence as evidence, processing, training, training_journal as journal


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


def touched(db, event, actor):
    journal.record(db,'covers','event',event,'manual',None,None,admin=actor)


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
        touched(db,event,actor)


class Covers:
    module = 'covers'

    def __init__(self,admin):
        self.admin = admin
        for group,method in [('sources',self.request),('learners',self.learn),('targets',self.targets),
                             ('decisions',decide),('restore',undo)]:
            vars(admin).setdefault('training_'+group,{})[self.module] = method

    def request(self, db):
        if db.execute("""SELECT 1 FROM processing_job WHERE module='covers' AND state IN ('working','queued')
                          AND (kind='run' OR retry LIKE 'round:%')""").fetchone():
            raise FileExistsError
        ids = self.targets(db)
        if ids:
            rev,v = db.execute("SELECT revision,version FROM training_module WHERE module='covers'").fetchone()
            processing.enqueue(db,'rescore-all','covers',f'round:covers:{rev}',str(v),ids)
        return ()

    def targets(self, db):
        # The catalog has already been loaded. Never acquire its lock from the writer.
        ids = set().union(*self.admin.store.photo_ids.values())
        ids.update('upload-'+k for k, in db.execute("SELECT id FROM upload_files WHERE status='published'"))
        return sorted(ids-{p for p, in db.execute('SELECT photo FROM admin_purged')})

    def learn(self, db, prior):
        votes = [json.loads(d) for d, in db.execute('SELECT delta FROM event_cover_vote ORDER BY id')]
        return dict(weights=evidence.weights(votes,[]),rounds=db.execute(
            "SELECT count(*) FROM training_round WHERE module='covers' AND closed IS NOT NULL").fetchone()[0])

    def __call__(self,part):
        if not part.last:
            return lambda db: None
        admin = self.admin
        with closing(admin.store.connect()) as db:
            stamp = admin.cover_stamp(db)
            version,raw = journal.rule(db,'covers')
            rule = json.loads(raw)
            votes = db.execute("SELECT id,event,photo,delta,actor FROM event_cover_vote ORDER BY id").fetchall()
            protected = {e for _,e,*_ in votes}
            stacks = admin.active_stacks(db)
            events = admin.store.events()
            admin.store.confirmed_names(events)
            hidden = admin.hidden_ids()
            values,weights = evidence.collect(admin,db,events,hidden,votes,{p for p, in stamp[-1]})
            if 'weights' in rule:
                base = evidence.weights([json.loads(d) for _,_,p,d,_ in votes if p not in hidden],[])
                weights = [saved+live-old for saved,live,old in zip(rule['weights'],weights,base)]
            fresh = {p for p, in db.execute('SELECT photo FROM processing_item WHERE job=?',(part.job,))}
        asking = part.retry.startswith('round:')
        run = int(part.retry[4:]) if part.kind=='run' else None
        cards,changes = [],{}
        for event in events:
            key = event['id']
            if event.get('deleted') or key in protected:
                continue
            ids = [p['id'] for p in event['photos'] if p['id'] not in hidden]
            if len(ids)<2 or part.kind=='index-new' and fresh.isdisjoint(ids):
                continue
            current = event.get('cover') if event.get('cover') in ids else ids[0]
            omitted = set()
            for shown,others in stacks.get(key,{}).values():
                if shown in ids:
                    omitted.update({shown,*others}-{current if current in others else shown})
            def score(k):
                return sum(w*v for w,v in zip(weights,values[k]))
            options = sorted((p for p in ids if p!=current and p not in omitted),key=score,reverse=True)
            if not options:
                continue
            gain = score(options[0])-score(current)
            if not asking and gain>.05:
                changes[key]=options[0]
                options[0],current=current,options[0]
            if asking or rule.get('rounds',0)<3:
                others = sorted(options,key=score,reverse=True)
                margin = score(current)-score(others[0])
                if asking or margin<=.12:
                    cards.append(Case(key,(current,*others[:2]),values,abs(margin)))

        def apply(db):
            if admin.cover_stamp(db)!=stamp or journal.rule(db,'covers')[0]!=version:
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
                journal.record(db,'covers','event',event,'changed',previous,photo,run=rid)
            if rid:
                journal.complete(db,rid)
                db.execute("""UPDATE training_run SET report=json_set(report,'$.changed',0)
                           WHERE id=? AND report='{}'""",(rid,))
            if cards and not training.pending(db,'covers'):
                training.open_round(db,'covers',version,'',cards)
            if rid or cards:
                db.execute("UPDATE training_module SET revision=revision+1 WHERE module='covers'")
        return apply
