"""Choose only high-confidence, independent faces. No portraits or vectors in rules."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json

if __package__:
    from .face_audit import eligible_age
    from .grown_up import effective_born
    from .people_input import HELD
else:
    from face_audit import eligible_age
    from grown_up import effective_born
    from people_input import HELD


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


def plan(source, output):
    # Minimal service bundles can read the stored audit without the optional reader.
    if __package__:
        from .people_worker import VERSION
    else:
        from people_worker import VERSION
    data = source.data
    photos = {p['photo']:p for p in data['photos']}
    gallery = sorted((r['photo'],r['index'],r['person'],source.files[r['photo']][1],
                      photos[r['photo']]['event'],photos[r['photo']].get('year'))
                     for r in output['faces'] if r.get('reference'))
    rule = digest([VERSION,'independent-1',data['rule'],gallery])
    verified = defaultdict(set)
    used = {p for p,photo in photos.items() if photo['names']}
    for item in data['saved']:
        p = item['photo']
        used.add(p)
        date = source.calendar[p]
        if item['is'] and date.get('dateFrom') not in ('estimated','unknown','event'):
            try:
                day = datetime.fromisoformat(date['date']).date()
            except (TypeError,KeyError,ValueError):
                continue
            member = item['is']
            born = source.birthdays.get(member) or ''
            if member not in photos[p].get('ineligible',()) and day.isoformat() >= born:
                verified[member].add(day.year)
    adults = getattr(source, 'adults', frozenset())
    policies = {}
    for member,stats in output['people'].items():
        agreement = stats.get('agreement',{})
        policies[member] = digest([member,rule,effective_born(member,source.birthdays,adults),sorted(verified[member]),
                                   agreement.get('score'),agreement.get('margin')])

    # Union event, stack and duplicate links before taking any representatives.
    roots = {}

    def root(k):
        roots.setdefault(k,k)
        while k != roots[k]:
            roots[k] = roots[roots[k]]
            k = roots[k]
        return k

    for p,item in photos.items():
        for link in ['event:'+item['event'],*item.get('links',())]:
            roots[root((p,))] = root(link)
    excluded = {root((p,)) for p in used}
    seen, targets = set(), {}
    for r in sorted(output['faces'], key=lambda row:(row['photo'],row['index'])):
        m,p = r.get('eligible'),r['photo']
        scene = root((p,))
        # A photo that a check holds back is nobody's test question.
        if (not m or photos[p]['event'].startswith(HELD) or m not in policies or scene in excluded or (m,scene) in seen or
                m in photos[p].get('ineligible',()) or r.get('saved') or
                not eligible_age(source.calendar[p],effective_born(m,source.birthdays,adults),verified[m])):
            continue
        targets[p,r['index']] = m
        seen.add((m,scene))
    return policies,targets


def inventory(index, db):
    summary = json.loads(index.execute('SELECT data FROM summary').fetchone()[0])
    rules = {m:stats['auditKey'] for m,stats in summary.items() if stats.get('auditKey')}
    pools = {m:{} for m in rules}
    if not rules:
        return rules,pools
    reviewed = {p for p, in db.execute("""SELECT photo FROM person_choice UNION SELECT photo FROM person_check
                    UNION SELECT photo FROM person_other UNION SELECT photo FROM person_exclusion
                    UNION SELECT photo FROM person_rejected UNION SELECT photo FROM admin_purged
                    UNION SELECT photo FROM review_items WHERE kind='sensitive' AND state='open'
                    UNION SELECT photo FROM photo_hold WHERE released IS NULL""")}
    for i,p,m in index.execute("SELECT id,photo,eligible FROM face WHERE eligible IS NOT NULL AND strong=1"):
        if p not in reviewed and m in rules:
            pools[m][i] = p
    return rules,pools
