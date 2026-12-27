"""A fixed, blind, per-person audit. Never treat a check as a training example."""
from datetime import datetime
import random
import secrets
import time

try:
    from . import library_names
    from .filter_audit import bound
except ImportError:
    import library_names
    from filter_audit import bound

TARGET = .01
# A running check can carry consent for this exact draw. Only 1 plus a
# passed audit authorizes names. Existing 0/1 records retain their meaning.
AFTER_PASS = 2


def migrate(db):
    db.execute("""CREATE TABLE person_audit(member TEXT,rule TEXT,started REAL,total INTEGER,
                  planned INTEGER,state TEXT,enabled INTEGER DEFAULT 0,PRIMARY KEY(member,rule))""")
    db.execute("""CREATE TABLE person_sample(member TEXT,rule TEXT,face INTEGER,photo TEXT,
                  number INTEGER,answer TEXT,PRIMARY KEY(member,rule,face))""")
    db.execute("""CREATE TABLE person_system(face INTEGER PRIMARY KEY,photo TEXT,member TEXT,
                  rule TEXT,created REAL,control INTEGER,UNIQUE(photo,member))""")
    db.execute("""CREATE TABLE person_rejected(face INTEGER,photo TEXT,member TEXT,
                  PRIMARY KEY(face,member))""")


def eligible_age(photo, born, verified):
    if photo.get('dateFrom') in ('estimated','unknown','event'):
        return False
    try:
        day = datetime.fromisoformat(photo['date']).date()
    except (ValueError, KeyError, TypeError):
        return False
    if isinstance(born, str) and born.startswith('adult:'):
        if day.year >= int(born[6:]):
            return True
        born = None
    if not born:
        return day.year in verified
    year = int(born[:4])
    if len(born) == 4:
        age = day.year-year
        if age in (0,16):
            return False
    else:
        if len(born) != 10:
            return False
        age = day.year-year-int(day.isoformat()[5:] < born[5:])
    return age >= 16 or (age >= 0 and any(abs(day.year-y) <= 2 for y in verified))


def visible_assignments(db, events, confirmations, settings=None):
    """Check permission and current dates each time a family view is built, for photos and for videos.

    settings: reads the family's names. Then a dated library name also proves a year, for names the exam allowed."""
    try:
        from . import grown_up, video_own, video_people
        from .shared_edits import before_birth
    except ImportError:
        import grown_up
        import video_own
        import video_people
        from shared_edits import before_birth
    rows = db.execute("""SELECT s.photo,s.member,s.rule FROM person_system s
        JOIN person_audit a ON a.member=s.member AND a.rule=s.rule
        WHERE a.state='passed' AND a.enabled=1 AND NOT EXISTS(
        SELECT 1 FROM person_choice c WHERE c.face=s.face OR (c.photo=s.photo AND c.member=s.member))
        AND NOT EXISTS(SELECT 1 FROM person_exclusion e WHERE e.photo=s.photo AND e.member=s.member)""").fetchall()
    assigned = [(photo, member) for photo, member, _ in rows]
    learned = {(photo, member) for photo, member, rule in rows if rule == library_names.RULE}
    films = video_people.origins(db)
    assigned += [key for key, sure in films.items() if not sure]
    confirmations = [*confirmations, *(key for key, sure in films.items() if sure)]
    if not assigned:
        return []
    births = dict(db.execute('SELECT member,born FROM person_birthday'))
    adults = grown_up.load(db)
    required = {photo for photo, _ in assigned} | {photo for photo, _ in confirmations}
    photos = {}
    for event in events:
        if not event.get('deleted'):
            hidden = set(event.get('hiddenPhotos', ()))
            for photo in event.get('photos', ()):
                if photo['id'] in required and photo['id'] not in hidden:
                    photos[photo['id']] = photo
    verified = {}
    for key, member in confirmations:
        photo = photos.get(key)
        if not photo or photo.get('dateFrom') in ('estimated', 'unknown', 'event'):
            continue
        try:
            day = datetime.fromisoformat(photo['date']).date()
        except (ValueError, KeyError, TypeError):
            continue
        if day.isoformat() >= births.get(member, ''):
            verified.setdefault(member, set()).add(day.year)
    fits = {(key, m) for key, m in assigned if key in photos and
            eligible_age(photos[key], grown_up.effective_born(m, births, adults), verified.get(m, ()))}
    # The album was only sure after comparing with photos of this person from about that time (recognition/library_exam.py).
    for key, m in {('upload-' + video, m) for video, m in video_own.named(db).values()} & set(assigned):
        if key in photos and photos[key].get('dateFrom') not in ('estimated', 'unknown', 'event') and not before_birth(photos[key], {m: births[m]} if m in births else {}):
            fits.add((key, m))
    late = [(key, m) for key, m in learned - fits if key in photos] if settings else []
    if late:
        years = library_names.label_years(db, events, settings(db), births)
        fits.update((key, m) for key, m in late if
                    eligible_age(photos[key], grown_up.effective_born(m, births, adults), {*verified.get(m, ()), *years.get(m, ())}))
    return [pair for pair in assigned if pair in fits]


def required(total):
    # 300 checks with no errors suffice even in the infinite-population
    # limit. Do not compute huge central binomial coefficients per request.
    low, high = 100, max(100, min(300, total))
    while low < high:
        n = (low + high) // 2
        if bound(total, n, 0) <= TARGET:
            high = n
        else:
            low = n + 1
    return low


def fresh_pool(db, member, pool):
    """Exclude earlier test samples even when a new index renumbers a face."""
    seen = db.execute("""SELECT s.face,s.photo FROM person_sample s
               JOIN person_audit a USING(member,rule) WHERE s.member=? AND s.number<a.planned
               UNION ALL SELECT face,photo FROM person_rejected WHERE member=?
               UNION ALL SELECT face,photo FROM person_system WHERE member=? AND control IN (2,3)""",
               (member, member, member)).fetchall()
    ids = {i for i, _ in seen}
    photos = {p for _, p in seen}
    return {i:p for i,p in pool.items() if i not in ids and p not in photos}


def start(db, member, rule, pool, *, apply_after=False):
    if type(apply_after) is not bool:
        raise ValueError('Invalid choice')
    state = status(db,member,rule)['state']
    if state not in ('none','insufficient','paused'):
        raise FileExistsError
    pool = fresh_pool(db,member,pool)
    count = len(pool)
    n = required(count)
    if n > count:
        if state != 'none':
            raise FileExistsError
        return
    if len(set(pool.values())) != count:
        raise ValueError('Repeated picture')
    if state != 'none':
        # Keep the complete previous cohort for the audit trail without letting
        # its permission or favourable answers leak into the next attempt.
        prior = 'previous:' + secrets.token_hex(16) + ':' + rule
        db.execute("""UPDATE person_audit SET rule=?,enabled=0
                   WHERE member=? AND rule=?""", (prior,member,rule))
        db.execute("UPDATE person_sample SET rule=? WHERE member=? AND rule=?", (prior,member,rule))
    db.execute("INSERT INTO person_audit VALUES(?,?,?,?,?,'running',?)",
               (member,rule,time.time(),count,n,AFTER_PASS if apply_after else 0))
    # Keep the entire population fixed. Only the random prefix can be answered.
    order = random.SystemRandom().sample(sorted(pool),count)
    db.executemany("INSERT INTO person_sample VALUES(?,?,?,?,?,NULL)",
                   ((member,rule,i,pool[i],pos) for pos,i in enumerate(order)))


def status(db, member, rule, available=None):
    row = db.execute("SELECT state,total,planned,enabled FROM person_audit WHERE member=? AND rule=?",
                     (member,rule)).fetchone()
    if not row:
        state = 'insufficient' if available is not None and available<100 else 'none'
        return dict(state=state,checked=0,candidates=available or 0,planned=required(available or 0),errors=None,bound=None,target=TARGET,applyAfter=False)
    state,total,n,permission = row
    checked,errors = db.execute("""SELECT count(CASE WHEN answer IN ('yes','no') THEN 1 END),sum(answer='no') FROM person_sample
                                 WHERE member=? AND rule=? AND number<?""",(member,rule,n)).fetchone()
    complete = checked == n
    upper = bound(total,n,errors) if complete else None
    # Older, looser checks cannot grant fresh permission.
    if state == 'passed' and permission != 1 and (upper is None or upper > TARGET or errors or n < 100):
        state = 'insufficient'
    return dict(state=state,checked=checked,candidates=total,planned=n,errors=errors if complete else None,
                bound=upper,target=TARGET,applyAfter=state == 'running' and permission == AFTER_PASS)


def page(db, member, rule, *, visible=None):
    s = status(db,member,rule)
    if s['state'] == 'running':
        return db.execute("""SELECT face,photo FROM person_sample WHERE member=? AND rule=?
                AND answer IS NULL AND number<? ORDER BY number LIMIT 10""",(member,rule,s['planned'])).fetchall()
    # Only the later spot checks may skip unavailable entries. Hidden rows
    # keep their pending state and can reappear when restored.
    rows = []
    for i,p in db.execute("""SELECT face,photo FROM person_system WHERE member=? AND control=1
                              ORDER BY created,face""",(member,)):
        if visible is None or visible(i,p):
            rows.append((i,p))
            if len(rows) == 5:
                break
    return rows


def check(db, member, rule, answers, *, visible=None):
    items = page(db,member,rule,visible=visible)
    if (not items or [i for i,p in items] != [i for i,a in answers]
            or any(a not in ('yes','no','unsure') for i,a in answers)):
        raise ValueError('Check the whole page')
    if status(db,member,rule)['state'] != 'running':
        for i,a in answers:
            if a == 'no':
                remove(db,member,i)
            else:
                # Only unseen (0) system names may become future controls.
                # Reserve both unsure (2) and accepted (3) for sample exclusion.
                db.execute("UPDATE person_system SET control=? WHERE face=?",(3 if a=='yes' else 2,i))
        return
    # A repeat audit can sample an earlier system assignment. Respect a
    # refusal immediately, without ending the fixed blind sample early.
    for (i,p),(_,answer) in zip(items,answers):
        if answer == 'no':
            # The album would have been wrong, so the exam on library names no longer speaks for this person.
            library_names.stop(db,member,'paused')
            if db.execute('DELETE FROM person_system WHERE face=? AND photo=? AND member=?',(i,p,member)).rowcount:
                db.execute('INSERT OR IGNORE INTO person_rejected VALUES(?,?,?)',(i,p,member))
        else:
            db.execute('''UPDATE person_system SET control=?
                          WHERE face=? AND photo=? AND member=? AND control=1''',
                       (3 if answer=='yes' else 2,i,p,member))
    db.executemany('UPDATE person_sample SET answer=? WHERE member=? AND rule=? AND face=?',
                   ((a,member,rule,i) for i,a in answers))
    s = status(db,member,rule)
    if not page(db,member,rule):
        passed = (s['checked'] == s['planned'] and s['checked'] >= 100
                  and s['errors'] == 0 and s['bound'] is not None and s['bound'] <= TARGET)
        enable = passed and s['applyAfter']
        db.execute('UPDATE person_audit SET state=?,enabled=? WHERE member=? AND rule=?',
                   ('passed' if passed else 'insufficient',int(enable),member,rule))
        if enable:
            db.execute('UPDATE person_audit SET enabled=0 WHERE member=? AND rule NOT IN (?,?)',(member,rule,library_names.RULE))


def toggle(db, member, rule, on):
    if type(on) is not bool:
        raise ValueError('Invalid choice')
    blind = on and qualified(db,member,rule)
    if on and not blind and not library_names.can_start(db,member):
        raise FileExistsError
    # One switch for both permissions. Turning on gives back only what a passed check or exam allows.
    db.execute('UPDATE person_audit SET enabled=(rule=? AND ?) WHERE member=? AND rule!=?',(rule,blind,member,library_names.RULE))
    if on:
        library_names.start(db,member)
    else:
        library_names.stop(db,member,'off')


def qualified(db, member, rule):
    check = status(db,member,rule)
    return (check['state'] == 'passed' and check['checked'] >= 100 and check['errors'] == 0
            and check['bound'] is not None and check['bound'] <= TARGET)


def enabled(db, member, rule):
    return bool(db.execute("""SELECT 1 FROM person_audit WHERE member=? AND rule=?
                            AND enabled=1 AND state='passed'""",(member,rule)).fetchone())


def install(db, member, rule, pool):
    if not enabled(db,member,rule) or not qualified(db,member,rule):
        return
    blocked = db.execute("""SELECT face,photo FROM person_rejected WHERE member=?
                 UNION ALL SELECT face,photo FROM person_sample
                 WHERE member=? AND answer IN ('no','unsure')""", (member,member)).fetchall()
    ids = {i for i,_ in blocked}
    photos = {p for _,p in blocked}
    checked = dict(db.execute('''SELECT face,photo FROM person_sample
                                WHERE member=? AND rule=?''',(member,rule)))
    now = time.time()
    fresh = []
    for i,p in pool.items():
        if checked.get(i) != p or i in ids or p in photos:
            continue
        if db.execute("INSERT OR IGNORE INTO person_system VALUES(?,?,?,?,?,0)", (i,p,member,rule,now)).rowcount:
            fresh.append(i)
    sampled = {i for i, in db.execute('''SELECT face FROM person_sample
                  WHERE member=? AND rule=? AND answer IS NOT NULL''',(member,rule))}
    rng = random.SystemRandom()
    unseen = [i for i in fresh if i not in sampled]
    controls = rng.sample(unseen,min(len(unseen),5))
    if len(controls) < 5:
        again = [i for i in fresh if i in sampled]
        controls.extend(rng.sample(again,min(len(again),5-len(controls))))
    for i in controls:
        db.execute('UPDATE person_system SET control=1 WHERE face=?',(i,))


def remove(db, member, face):
    row = db.execute('SELECT photo FROM person_system WHERE face=? AND member=?',(face,member)).fetchone()
    if not row:
        raise FileExistsError
    db.execute('DELETE FROM person_system WHERE face=?',(face,))
    db.execute('INSERT OR IGNORE INTO person_rejected VALUES(?,?,?)',(face,row[0],member))
    stopped = db.execute("UPDATE person_audit SET state='paused',enabled=0 WHERE member=? AND state IN ('passed','running')",(member,)).rowcount
    earlier = library_names.row(db,member)
    if not earlier or earlier['state'] == 'insufficient':
        library_names.stop(db,member,'paused')
    if not stopped:
        return
    db.execute('''UPDATE person_system SET control=1 WHERE face IN
               (SELECT face FROM person_system WHERE member=? AND control=0 ORDER BY created DESC,face LIMIT 5)''',
               (member,))


def purge(db, photo):
    db.execute("""UPDATE person_audit SET state='paused',enabled=0 WHERE (member,rule) IN
                (SELECT member,rule FROM person_sample WHERE photo=?)""",(photo,))
    for table in ('person_sample','person_system','person_rejected'):
        db.execute(f'DELETE FROM {table} WHERE photo=?',(photo,))
