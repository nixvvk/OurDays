"""The review of faces on the admin page: suggestions, rounds, checks, and what an administrator answers."""
import contextlib,hashlib,io,json,sqlite3,threading
from pathlib import Path
if __package__:
 from . import held_names,home_rules,stills
 from .database import now,opened
 from .edit_rules import before_birth,person_key
 from .face_positions import old_position,save_position
else:
 import held_names,home_rules,stills
 from database import now,opened
 from edit_rules import before_birth,person_key
 from face_positions import old_position,save_position


class UnavailableFace(FileExistsError):
 # Keep a bad detection distinct from a stale revision. Neither can be saved.
 pass

class PeopleReview:
 """Use local similarity links for suggestions. Only an administrator can add a name."""
 def __init__(self,admin):
  self.admin=admin
  self.store=admin.store
  self.original=self.path=Path(str(self.store.db)+'.people.sqlite3')
  self.lock=threading.RLock()
  self.base_key=self.queue_key=None

 def available(self):
  return self.path.is_file() and not self.path.is_symlink()

 def attach(self,db):
  db.execute('PRAGMA foreign_keys=ON')
  db.execute('ATTACH DATABASE ? AS people',(str(self.path),))
  db.execute('PRAGMA people.secure_delete=ON')
  if not db.in_transaction:db.execute('PRAGMA people.synchronous=FULL')

 def erase_many(self,db,photos):
  photos=list(photos)
  if not photos:return
  try:from . import people_live
  except ImportError:import people_live
  if len(photos)>1:
   kept=set(db.execute('SELECT active,previous FROM people_generation').fetchone())
   for path,token in people_live.files(self.store.db):
    if path!=self.path and token not in kept:
     with contextlib.closing(sqlite3.connect(path.absolute().as_uri()+'?mode=rw',uri=True)) as old,old:
      old.execute('PRAGMA trusted_schema=OFF');old.execute('PRAGMA foreign_keys=ON');old.execute('PRAGMA secure_delete=ON')
      if old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='image'").fetchone():
       old.executemany('DELETE FROM image WHERE photo=?',[(p,) for p in photos[1:]])
  active=self.available()
  if active:self.attach(db)
  people_live.erase(self,db,photos[0])
  if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
  if len(photos)>1:
   rest=[(p,) for p in photos[1:]]
   for _,schema,_ in db.execute('PRAGMA database_list').fetchall():
    if not schema.startswith('prior'):continue
    for table in ('image','readings'):
     if db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
      db.executemany(f'DELETE FROM {schema}.{table} WHERE photo=?',rest)
  rows=[(p,) for p in photos]
  if active:db.executemany('DELETE FROM people.image WHERE photo=?',rows)
  try:from . import face_audit
  except ImportError:import face_audit
  for photo in photos:face_audit.purge(db,photo)
  db.executemany('DELETE FROM person_forgotten WHERE photo=?',rows)
  db.executemany('DELETE FROM person_other WHERE photo=?',rows)
  db.executemany('DELETE FROM person_face_link WHERE photo=?',rows)
  db.executemany('DELETE FROM person_face WHERE photo=?',rows)
  db.executemany('DELETE FROM person_check WHERE photo=?',rows)
  db.executemany('DELETE FROM person_choice WHERE photo=?',rows)
  db.executemany('DELETE FROM person_exclusion WHERE photo=?',rows)
  try:from . import recognition_results
  except ImportError:import recognition_results
  recognition_results.forget_undo(db,photos=photos)
  self.base_key=self.queue_key=None

 def erase(self,db,photo):
  self.erase_many(db,[photo])

 def db_stamp(self,db):
  tables=[tuple(db.execute("SELECT member,born FROM person_birthday ORDER BY member")),
          db.execute("SELECT max(id) FROM admin_log WHERE action LIKE 'person-%'").fetchone(),
          db.execute("SELECT token,round FROM person_check_run WHERE id=1").fetchone(),
          db.execute("SELECT count(*),sum(revision),max(updated_at) FROM edits").fetchone(),
          db.execute("SELECT count(*),max(at) FROM admin_purged").fetchone(),
          db.execute("SELECT updated_at FROM settings WHERE key='members'").fetchone()]
  if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_events'").fetchone():
   up_rev=db.execute("SELECT value FROM settings WHERE key='revision.uploads'").fetchone()
   if up_rev:tables.append(up_rev)
   else:
    tables.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_events').fetchone())
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_folders'").fetchone():
     tables.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_folders').fetchone())
  tables.append(db.execute("SELECT max(id) FROM admin_log WHERE action IN ('dates-apply','dates-undo')").fetchone())
  tables.append(db.execute('SELECT revision,ready,active FROM people_generation').fetchone())
  return tuple(tables)

 def version(self):
  with contextlib.closing(self.store.connect()) as db:
   revision=self.db_stamp(db)
   pending=revision[-1] if self.path!=self.original else None
  st=self.path.stat()
  return (self.admin.fingerprint(),st.st_ino,st.st_size,st.st_mtime_ns,pending,
          json.dumps(self.store.site_settings()['members'],sort_keys=True),revision[0]),revision

 def refresh(self,key):
  if self.base_key==key:return
  settings=self.store.site_settings()
  self.members={m['id']:m for m in settings['members'] if m.get('kind')!='pet'}
  self.pets={m['id']:m for m in settings['members'] if m.get('kind')=='pet'}
  source=settings['site']['sourceLanguage']
  aliases={person_key(a):m['id'] for m in self.members.values() for a in m['aliases']+[home_rules.primary_name(m['name'],source)]}
  visible={k:(e,p) for k,(e,p,hidden) in self.admin.album_index().items() if not hidden and stills.is_still(p)}
  # Only the authenticated People view may see these private imports.
  if self.path!=self.original:
   try:from . import people_input
   except ImportError:import people_input
   visible.update(people_input.awaiting(self.admin))
  self.visible=visible
  birthdays=dict(key[-1])
  self.ineligible={k:before_birth(p,birthdays) for k,(_,p) in visible.items()}
  self.tagged={}
  sole={}
  for k,(e,p) in visible.items():
   tags={person_key(a) for a in p.get('people',[])+p.get('selections',[]) if a}
   owners={aliases.get(a) for a in tags}
   if len(owners)==1 and None not in owners and owners.isdisjoint(self.ineligible[k]):sole[k]=next(iter(owners))
   self.tagged[k]=owners-{None}
  # The album must not learn from its own suggestions.
  with contextlib.closing(self.store.connect()) as db:own=held_names.marked(db)
  with opened(self.path) as db:
   self.second=self.path!=self.original
   reader='review-interface-2' if self.second else 'sface-2021dec-yunet-2023mar-v1'
   row=db.execute('SELECT generation FROM meta WHERE version=?',(reader,)).fetchone()
   if not row or not row[0]:raise ValueError('Invalid request')
   self.generation=row[0]
   # A zero-face image was scanned too. Count missing visible imports only.
   indexed={p for p, in db.execute('SELECT photo FROM image')}
   self.waiting_index=sum(p.startswith('upload-') and p not in indexed for p in visible)
   self.frames={i:(p,c) for i,p,c in db.execute('SELECT id,photo,cluster FROM face') if p in visible}
   self.anchors={i:sole[p] for i,p in db.execute('SELECT id,photo FROM face JOIN image USING(photo) WHERE strong=1 AND detections=1') if p in sole and p not in own}
   self.named_boxes={i for i,p in db.execute('SELECT id,photo FROM face JOIN image USING(photo) WHERE detections=1') if p in sole}
   if self.second:
    self.named_boxes.update(i for i, in db.execute('SELECT id FROM face WHERE example IS NOT NULL'))
   self.hints={}
   for query,refs,score,gap in db.execute('SELECT query,group_concat(ref),score,gap FROM hint GROUP BY query HAVING count(*)=3'):
    if query in self.frames:
     refs=tuple(map(int,refs.split(',')))
     if all(k in self.anchors for k in refs):
      self.hints[query]=(refs,score,gap)
  self.context={}
  for i,(pid,_) in self.frames.items():
   event,photo=visible[pid]
   year=str(photo.get('date') or event.get('start') or '')[:4]
   self.context[i]=(event['id'],int(year)//5 if year.isascii() and year.isdigit() else 0)
  self.base_key=key
  self.queue_key=None

 # The full inbox is an archive of possibilities. Guided review gets its
 # own bounded budget. No model prediction becomes a training label.
 ROUND_SIZE=10
 NORMAL_ROUNDS=3
 MAX_ROUNDS=5

 def guide(self,steps,quality,touched,focus=''):
  from collections import Counter,defaultdict
  current=steps[-1][1] if steps else 1
  answers=[row for row in steps if row[2]!='advance']
  this=[row for row in answers if row[1]==current]
  asked=Counter(row[3] for row in answers)
  in_round=Counter(row[3] for row in this)
  # Count useful outcomes from decisions still in force. Undo, re-opening
  # and hiding a photo must also remove that example from the gallery.
  by_member=Counter()
  events=defaultdict(set)
  eras=defaultdict(set)
  round_batches={row[0] for row in this}
  new_names=0
  fresh=set()
  for i,(act,m,batch,*_) in self.choices.items():
   if act!='confirm' or m in self.ineligible[self.frames[i][0]]:continue
   by_member[m]+=1
   event,era=self.context[i]
   eras[m].add(era)
   if batch in round_batches:
    new_names+=int(m not in self.tagged[self.frames[i][0]])
    fresh.add((m,event))
   else:events[m].add(event)
  new_events=sum(e not in events[m] for m,e in fresh)
  for m,e in fresh:events[m].add(e)
  # Prefer a reliable first example. Then look for missing tags and
  # distinct years. Rotate across people even if the last answer was No.
  seeded={m for m in self.members if by_member[m]>=24 and len(events[m])>=6}
  targets=set(self.members)-seeded
  # Limit short setup across both entry points. Switching to one person
  # must not start another five rounds after five family rounds for them.
  if self.second:
   targets.update(m for _,m,ids,_ in self.cards['next'] if m in self.members and any(quality.get(i,0)<.70 for i in ids))
  prior=self.family_rounds.get(focus,0) if focus else 0
  limit=max(0,self.MAX_ROUNDS-prior)
  if focus:targets={focus} if current<=limit else set()
  else:
   targets={m for m in targets if in_round[m] or
            self.family_rounds.get(m,0)+self.focus_rounds.get(m,0)<self.MAX_ROUNDS}
  targets-=self.verifying
  best={}
  unknown=None
  candidates=set()
  for row in self.cards['next']:
   _,m,ids,learned=row
   cluster=self.frames[ids[0]][1]
   if cluster in touched or self.refreshing:
    # Other faces explicitly leaves unselected boxes for this person's
    # follow-up. Those links come from the decision, not a stale prediction.
    if not focus or m!=focus:continue
    ids=tuple(i for i in ids if self.follow.get(i)==focus)
    if not ids:continue
   if not m:
    # A recurring unnamed face is useful when a library lacks a person.
    occasions={self.context[i][0] for i in ids}
    if len(ids)>=2 and (unknown is None or len(occasions)>unknown[0]):unknown=(len(occasions),row)
    continue
   if m not in targets:continue
   # Stop asking about routine matches once the gallery is diverse.
   # The audit is independent. A confident suggestion is never a label.
   eligible=[i for i in ids if quality.get(i,0)>=.40 and
             (m not in seeded and m not in self.automatic or quality[i]<.70)]
   if not eligible:continue
   seed=len(events[m])<3
   missing=[i for i in eligible if m not in self.tagged[self.frames[i][0]]]
   novel=[i for i in eligible if self.context[i][0] not in events[m]]
   # Once seeded, repeated photo tags only merit a question in a
   # previously uncovered era. No automatic names, even on a strong match.
   if seed:
    chosen=novel or eligible
    why='seed'
   elif missing:
    chosen=missing
    why='missing'
   else:
    chosen=[i for i in novel if self.context[i][1] not in eras[m]]
    why='era'
   if not chosen:continue
   candidates.add(cluster)
   distinct=len({self.context[i][0] for i in chosen}-events[m])
   years=len({self.context[i][1] for i in chosen}-eras[m])
   tagged=sum(m in self.tagged[self.frames[i][0]] for i in chosen)
   confidence=sum(quality[i] for i in chosen)/len(chosen)
   score=(int(bool(distinct)),int(bool(years)),int(tagged>0 if seed else bool(missing)),
          int(len(chosen)>1),confidence+.025*min(distinct,4)+.01*min(len(chosen),6),-cluster)
   if m not in best or score>best[m][0]:
    best[m]=(score,(row[0],m,tuple(chosen),learned),why)
  picked=None
  why=''
  if best:
   m=min(best,key=lambda m:(in_round[m],asked[m],len(events[m]),by_member[m],m))
   _,picked,why=best[m]
  elif not focus and targets and unknown and in_round['']<2:
   picked,why=unknown[1],'unknown'
   candidates.add(self.frames[picked[2][0]][1])
  used=len(this)
  full=used>=self.ROUND_SIZE
  # A round without any new photo labels or event coverage has stalled.
  # Always pause at the normal stopping point and require an explicit
  # request for each extra round. The full queue remains available.
  useful=bool(new_names or new_events)
  more=bool(full and picked and current<limit and
            (current==1 or useful) and
            (current+prior<self.NORMAL_ROUNDS or new_names or new_events>=3))
  remaining=min(self.ROUND_SIZE-used,len(candidates)) if picked and not full else 0
  ready=not remaining and (not more or current+prior>=self.NORMAL_ROUNDS)
  if self.refreshing and not remaining:
   ready=more=False
  info={'number':current,'prior':prior,'normal':self.NORMAL_ROUNDS,'max':self.MAX_ROUNDS,
               'size':self.ROUND_SIZE,'used':used,'remaining':remaining,
               'ready':ready,'more':more,'newNames':new_names,'events':new_events,
               'why':why if remaining else ''}
  return info,[picked] if remaining else []


 def queue(self):
  base,revision=self.version()
  self.refresh(base)
  if self.queue_key==(base,revision):return
  # The index has no names. Re-evaluate the evidence against current labels,
  # excluding hidden, removed, rejected and superseded examples.
  with contextlib.closing(self.store.connect()) as db:
   self.attach(db)
   choices={i:(action,m,batch,actor,prior) for i,action,m,batch,actor,prior in db.execute(
    'SELECT face,action,member,batch,actor,prior FROM person_choice ORDER BY rowid') if i in self.frames}
   excluded={(i,m) for i,p,m in db.execute('SELECT face,photo,member FROM person_exclusion')
             if i in self.frames and self.frames[i][0]==p and (m in self.members or m in self.pets)}
   steps=db.execute('SELECT batch,round,action,target FROM person_round_step ORDER BY batch').fetchall()
   self.family_rounds=dict(db.execute("SELECT target,count(distinct round) FROM person_round_step WHERE action!='advance' AND target!='' GROUP BY target"))
   self.focus_rounds=dict(db.execute("SELECT target,count(distinct round) FROM person_focus_step WHERE action!='advance' GROUP BY target"))
   # Manual names apply immediately. Do not use answers to random checks
   # as training examples while the verification draw is still open.
   held={i for i, in db.execute("""SELECT face FROM person_check
    WHERE verify=1 AND batch IS NOT NULL AND EXISTS(SELECT 1 FROM person_check WHERE batch IS NULL)
    AND EXISTS(SELECT 1 FROM person_check_run WHERE generation=?)""",(self.generation,))}
   held_groups={i:(a,m) for i,a,m in db.execute('SELECT face,action,member FROM person_other')}
   reserved={i for i, in db.execute('SELECT face FROM person_system UNION SELECT face FROM person_rejected UNION SELECT face FROM person_forgotten')}
   proposals={}
   current=self.second and db.execute('SELECT ready=revision AND active=? FROM people_generation',(self.generation,)).fetchone()==(1,)
   self.refreshing=self.second and not current
   self.automatic=set()
   self.verifying=set()
   if current:
    proposals={i:(m,s) for i,m,s in db.execute('SELECT face,member,strength FROM people.proposal')}
    rules={m:summary.get('auditKey') for m,summary in json.loads(db.execute('SELECT data FROM people.summary').fetchone()[0]).items()}
    for m,rule,status,on in db.execute("SELECT member,rule,state,enabled FROM person_audit WHERE state IN ('passed','running')"):
     if rules.get(m)!=rule:continue
     if status=='running':self.verifying.add(m)
     elif on==1:self.automatic.add(m)
    # Keep blind verification candidates out of the training queues.
    reserved.update(i for i,m,r in db.execute('''SELECT face,member,rule FROM person_sample
      JOIN person_audit USING(member,rule) WHERE state='running' ''') if rules.get(m)==r)
   votes={}
   pet_votes={}
   for ref,(action,m,_,_,_) in choices.items():
    if action=='pet' and m in self.pets and (not self.second or current):
     # Only an explicit, still-visible pet decision may supply a pet hint.
     # The original reader has anonymous links. New ones are computed
     # separately for pets when the local review index is refreshed.
     for target,score in db.execute('SELECT query,score FROM people.edge WHERE ref=? AND score>=.55',(ref,)):
      if target in self.frames and self.frames[ref][0]!=self.frames[target][0]:
       scores=pet_votes.setdefault(target,{})
       scores[m]=max(scores.get(m,0),score)
     continue
    if self.second or ref in held or action not in ('confirm','dismiss') or m in self.ineligible[self.frames[ref][0]]:continue
    for target,score in db.execute('SELECT query,score FROM people.edge WHERE ref=? AND score>=.5',(ref,)):
     if target not in self.frames:continue
     # Re-score the local links from explicit examples on every decision.
     # A burst counts as one occasion, irrespective of how many frames it has.
     event=self.context[ref][0]
     support=votes.setdefault(target,{}).setdefault(m,{})
     support[event]=max(support.get(event,0),score)
  confirmed={}
  for face,(act,m,*_) in choices.items():
   if act in ('confirm','pet'):confirmed.setdefault(self.frames[face][0],set()).add(m)
  touched={self.frames[i][1] for i in choices}
  groups={}
  counts={'next':0,'later':0,'done':0}
  quality={}
  for i,(photo,cluster) in self.frames.items():
   selected=choices.get(i)
   if selected and selected[0] in ('confirm','pet','dismiss'):
    key=('done',selected[1],selected[2])
    groups.setdefault(key,[]).append((i,'saved'))
    continue
   if i in reserved:continue
   deferred,follow=held_groups.get(i,('',''))
   if deferred in ('later','not_relative'):continue
   if deferred=='follow' and follow in self.members:proposals[i]=(follow,'ask')
   suggestion='';reason='unknown';sure=False
   if i in proposals:
    suggestion,strength=proposals[i]
    sure=strength=='sure';reason='library'
    quality[i]=.75 if sure else .55
   if i in self.hints:
    refs,score,gap=self.hints[i]
    # A rejected name cannot serve as library evidence for another face.
    # An explicit confirmation still takes precedence over a library tag.
    names={'' if k in held else choices[k][1] if k in choices and choices[k][0] in ('confirm','pet','dismiss')
           else '' if (k,self.anchors[k]) in excluded else self.anchors[k] for k in refs}
    if len(names)==1 and names=={self.anchors[refs[0]]} and all(self.anchors[k] in names for k in refs):
     suggestion=self.anchors[refs[0]]
     reason='library'
     quality[i]=score if gap>=.05 else 0
     sure=score>=.70 and gap>=.12
   if i in votes:
    ranked=[]
    for candidate,support in votes[i].items():
     top=sorted(support.values(),reverse=True)[:3]
     weights=(.5,.3,.2)[:len(top)]
     ranked.append((candidate,sum(w*s for w,s in zip(weights,top))/sum(weights)))
    ranked.sort(key=lambda x:-x[1])
    winner,best=ranked[0]
    # A nearby confirmed example can supply a missing name immediately.
    # A close conflict or a negative example leaves the choice to the parent.
    previous=suggestion
    suggestion=winner if len(ranked)==1 or best-ranked[1][1]>=.06 else ''
    reason='confirmed' if suggestion else 'unknown'
    quality[i]=best
    sure=sure and previous==suggestion
   # Veto only the rejected name, after ranking. Never promote a runner-up.
   if (i,suggestion) in excluded or suggestion not in self.members or suggestion in confirmed.get(photo,()) or suggestion in self.ineligible[photo]:
    suggestion='';reason='unknown'
   if not selected and sure and suggestion and suggestion in self.tagged[photo]:continue
   if not suggestion and i in pet_votes and i not in votes and i not in proposals and i not in self.hints and i not in self.anchors:
    ranked=sorted(pet_votes[i].items(),key=lambda x:-x[1])
    pet,score=ranked[0]
    if (score>=.65 and (len(ranked)==1 or score-ranked[1][1]>=.10)
        and (i,pet) not in excluded and pet not in confirmed.get(photo,())):
     suggestion=pet;reason='confirmed'
   view='later' if selected and selected[0]=='later' else 'next'
   # Manual follow-ups from Other faces remain valid while the reader
   # rebuilds its index. Keep only those in the active queue, after the
   # normal eligibility checks, and leave Later and Reviewed untouched.
   if self.refreshing and view=='next' and (deferred!='follow' or not suggestion or suggestion!=follow):continue
   groups.setdefault((view,suggestion,cluster),[]).append((i,reason))
  cards={v:[] for v in counts}
  recurring=[]
  directory=[]
  limit=self.ROUND_SIZE if self.second else 12
  for (view,member,cluster),items in groups.items():
   # The directory has one entry per actionable group, before short rounds
   # slice it into cards. Never mix postponed faces with pending ones.
   if view in ('next','later'):
    distinct={}
    for i,reason in items:
     if view=='next' and not member and i in self.named_boxes and cluster not in touched:continue
     distinct.setdefault(self.frames[i][0],(i,reason))
    if distinct:
     sample=tuple(i for i,_ in distinct.values())[:limit]
     events=len({self.context[i][0] for i,_ in distinct.values()})
     priority=(len(distinct),events,-sample[0],view=='later')
     directory.append((priority,member,sample,any(r=='confirmed' for _,r in distinct.values())))
   # Discovery counts distinct pictures BEFORE review cards are split or
   # singletons are dropped from the quick-review queue. Keep one box per
   # picture and never offer already reviewed clusters as a new relative.
   if view=='next' and not member and not self.refreshing and cluster not in touched:
    pictures={}
    for i,_ in items:
     if i not in self.named_boxes:
      pictures.setdefault(self.frames[i][0],i)
    if pictures:
     examples=tuple(pictures.values())[:limit]
     events=len({self.context[i][0] for i in pictures.values()})
     recurring.append(((len(pictures),events,-examples[0]),'',examples,False))
   # No stream of isolated strangers. Multi-image groups and postponed
   # questions remain reviewable even when there is no proposed name.
   if view=='next' and not member and len(items)<2 and cluster not in touched:continue
   ids=tuple(i for i,_ in items)
   learned=any(r=='confirmed' for _,r in items)
   priority=(cluster,) if view=='done' else (int(bool(member)),int(len(ids)>1),int(learned),len(ids),cluster)
   for start in range(0,len(ids),limit):
    cards[view].append((priority,member,ids[start:start+limit],learned))
    counts[view]+=1
  for rows in cards.values():rows.sort(reverse=True)
  self.cards=cards
  self.by_member={}
  for _,member,_,_ in cards['next']:
   self.by_member[member]=self.by_member.get(member,0)+1
  self.counts=counts
  self.excluded=excluded
  self.choices=choices
  self.confirmed=confirmed
  self.quality=quality
  self.touched=touched
  self.follow={i:m for i,(act,m) in held_groups.items() if act=='follow' and i not in choices}
  self.guided,self.cards['guided']=self.guide(steps,quality,touched)
  self.cards['discover']=sorted(recurring,reverse=True)
  self.directory=sorted(directory,reverse=True)
  self.directory_counts={'@named':0,'@unknown':0,'@later':0}
  for priority,member,_,_ in directory:
   self.directory_counts['@later' if priority[3] else '@named' if member else '@unknown']+=1
  # Both queues refresh on plan changes. A background link migration does
  # not change the legacy card already on screen, which has no plan proposals.
  visible_revision=revision if self.second else revision[:-1]
  self.token=hashlib.sha256(repr((base,visible_revision,self.generation)).encode()).hexdigest()[:32]
  self.queue_key=(base,revision)

 def check_state(self):
  """A fixed, blinded sample. Changes elsewhere never earn verification credit."""
  with contextlib.closing(self.store.connect()) as db:
   run=db.execute('SELECT generation,round FROM person_check_run WHERE id=1').fetchone()
   if not run or run[0]!=self.generation:return None,[]
   rows=db.execute('SELECT position,face,photo,member,verify,batch,result,stamp FROM person_check ORDER BY position').fetchall()
  current=run[1]
  stats={m:dict(right=0,wrong=0,unsure=0) for m in self.members}
  remaining=[];answered=0;skipped=0;future=0;done=0
  with opened(self.path) as index:
   for slot,i,p,m,verify,batch,result,stamp in rows:
    number=slot//self.ROUND_SIZE+1
    if i not in self.frames or self.frames[i][0]!=p or m not in self.members:
     skipped+=1
     continue
    decision=self.choices.get(i)
    if batch:
     # A later edit cannot remove a failed check or credit a reopened match.
     if result=='right' and (not decision or decision[2]!=batch):
      result='wrong' if decision and decision[0]=='confirm' and decision[1]!=m else 'unsure'
     if verify:stats[m][result]+=1
     done+=1
     if number==current:answered+=1
     continue
    if (number<current or decision or (i,m) in self.excluded or m in self.tagged.get(p,()) or m in self.confirmed.get(p,())
        or m in self.ineligible[p]
        or index.execute('SELECT stamp FROM image WHERE photo=?',(p,)).fetchone()!=(stamp,)):
     skipped+=1
     continue
    try:stat=self.admin.file_of(self.visible[p][1],'full').stat()
    except (OSError,LookupError):stat=None
    if not stat or stamp!=f'{stat.st_size}-{stat.st_mtime_ns}':
     skipped+=1
     continue
    if number==current:remaining.append(((slot,),m,(i,),False))
    elif number>current:future+=1
  info={'number':current,'used':answered,'size':answered+len(remaining),'remaining':len(remaining),
        'more':bool(future and not remaining),'ready':not remaining and not future,'total':done+len(remaining)+future,
        'done':done,'skipped':skipped,'rounds':max(current,max((r[0]//self.ROUND_SIZE+1 for r in rows),default=1)),
        'automatic':False,'targetPercent':1,'verification':stats if not remaining else {}}
  return info,remaining[:1]

 def refresh_status(self,db):
  # Polling a review must not start a job or report activity just because
  # the previous index is out of date. The worker can be waiting or stopped.
  try:from . import processing
  except ImportError:import processing
  uploads=getattr(self.store,'uploads',None)
  if getattr(self.store,'recognition_block',None) or not processing.epoch(db):return 'paused'
  handlers=getattr(uploads,'processing_handlers',{})
  if getattr(handlers.get('faces'),'reader',None) is None:return 'off'
  if getattr(uploads,'processing_error',False):return 'retrying'
  jobs=dict(db.execute("SELECT state,count(*) FROM processing_job WHERE module='faces' AND state IN ('working','queued','failed') GROUP BY state"))
  if jobs.get('working'):return 'working'
  if jobs.get('queued'):
   if 'faces' in processing.progress(db,handlers).get('blockedModules',[]):return 'blocked'
   return 'queued'
  if jobs.get('failed'):return 'failed'
  return 'waiting'

 def state(self,view='next',person='',offset=0):
  if not self.available():return {'available':False}
  with self.lock:
   self.queue()
   if type(offset) is not int or offset<0:raise ValueError('Invalid request')
   guided=self.guided
   checks,pending=self.check_state()
   if view=='start':view='checks' if checks and not checks['ready'] else 'guided'
   if view=='checks':
    if person or offset:raise ValueError('Invalid request')
    if not checks:raise FileExistsError()
    rows=pending
   elif view=='people':
    if person and person not in self.directory_counts and person not in self.members and person not in self.pets:
     raise ValueError('Invalid request')
    def include(row):
     if row[0][3]:return person=='@later'
     if person=='@named':return bool(row[1])
     if person=='@unknown':return not row[1]
     return not person or row[1]==person
    rows=[row for row in self.directory if include(row)]
   elif view=='focus':
    if person not in self.members or offset:raise ValueError('Invalid request')
    with contextlib.closing(self.store.connect()) as db:
     steps=db.execute('SELECT batch,round,action,target FROM person_focus_step WHERE target=? ORDER BY batch',(person,)).fetchall()
    guided,rows=self.guide(steps,self.quality,self.touched,person)
   else:
    if view not in self.cards:raise ValueError('Invalid request')
    if (view=='guided' and (person or offset)) or (view=='discover' and person):raise ValueError('Invalid request')
    rows=self.cards[view]
    if person:rows=[row for row in rows if row[1]==person]
   # An old generation lacks current proposals. Showing it as an empty
   # name filter or as thousands of anonymous groups changes the question.
   waiting=self.refreshing and view in ('next','discover','people') and person!='@later' and offset>=len(rows)
   if waiting:rows=[]
   else:offset=min(offset,max(0,len(rows)-1))
   actor=getattr(self.admin.actor,'name','')
   # Undo refers to this administrator's last operation, never an older
   # batch merely because the newer one was reopened or is no longer visible.
   with contextlib.closing(self.store.connect()) as db:
    last=db.execute("SELECT id,action FROM admin_log WHERE action LIKE 'person-%' AND admin=? ORDER BY id DESC LIMIT 1",(actor,)).fetchone()
   batch=last[0] if last and last[1] in ('person-confirm','person-dismiss','person-later','person-reject') and any(c[2]==last[0] for c in self.choices.values()) else 0
   if batch:
    with contextlib.closing(self.store.connect()) as db:
     step=db.execute('SELECT round FROM person_round_step WHERE batch=?',(batch,)).fetchone()
     target=db.execute('SELECT round,target,action FROM person_focus_step WHERE batch=?',(batch,)).fetchone()
     mixed=db.execute('SELECT position FROM person_check WHERE batch=?',(batch,)).fetchone()
    if (view=='checks')!=bool(mixed):batch=0
    if mixed and (not checks or mixed[0]//self.ROUND_SIZE+1!=checks['number']):batch=0
    if step and step[0]!=self.guided['number']:batch=0
    if target and not (view=='discover' and target[2]=='discover') and (view!='focus' or target[:2]!=(guided['number'],person)):batch=0
   stats={m:0 for m in self.members}
   for action,m,*_ in self.choices.values():
    if action=='confirm' and m in stats:stats[m]+=1
   result={'available':True,'revision':self.token,'view':view,'person':person,'offset':offset,'total':len(rows),
           'counts':self.counts,'checks':checks,'waitingIndex':self.waiting_index,'examples':stats,'undo':batch,'card':None,'guided':guided}
   if self.refreshing:result['counts']=dict(self.counts,next=None)
   elif view=='next':result['byMember']=self.by_member
   result['refreshing']=waiting or (self.refreshing and (view=='guided' or (view=='focus' and not rows)))
   if result['refreshing']:
    with contextlib.closing(self.store.connect()) as db:result['update']=self.refresh_status(db)
   result['canVerify']=self.second and not self.refreshing and view=='focus'
   if self.pets:
    result['pets']={k:dict(name=m['name'],examples=0) for k,m in self.pets.items()}
    for action,m,*_ in self.choices.values():
     if action=='pet' and m in self.pets:result['pets'][m]['examples']+=1
   if view=='people':
    result['directory']=self.directory_counts
    result['byMember']={}
    for priority,key,_,_ in self.directory:
     if not priority[3] and key:result['byMember'][key]=result['byMember'].get(key,0)+1
   if view in ('discover','people'):
    start=offset//12*12
    result['groups']=[{'offset':k,'face':str(row[2][0]),'count':row[0][0],'events':row[0][1],
                       **({'member':row[1]} if view=='people' else {})}
                      for k,row in enumerate(rows[start:start+12],start)]
   if rows:
    _,suggestion,ids,learned=rows[offset]
    tiles=[]
    positions={}
    for i in ids:
     pid=self.frames[i][0]
     # Only expose an ordinal within this card, never the source photo ID.
     first=positions.setdefault(pid,len(tiles)+1)
     event,photo=self.visible[pid]
     tiles.append({'id':str(i),'date':photo.get('date',''),'place':photo.get('place') or event.get('place',''),'event':event.get('title',''),
                   **({'datePrecision':photo['datePrecision']} if photo.get('datePrecision') else {}),
                   'assigned':sorted(self.confirmed.get(pid,())),**({'awaitPeople':True} if photo.get('awaitPeople') else {}),**({'needPeople':photo['needPeople']} if photo.get('needPeople') else {})})
     if first<len(tiles):tiles[-1]['samePhotoAs']=first
    result['card']={'member':suggestion,'learned':learned,'faces':tiles}
   return result

 def change(self,req):
  with self.lock:
   if not self.available():raise LookupError('Photo not found')
   view,person,offset=req.get('view','next'),req.get('person',''),req.get('offset',0)
   if not isinstance(view,str) or not isinstance(person,str):raise ValueError('Invalid request')
   state=self.state(view,person,offset)
   if req.get('revision')!=state['revision']:raise FileExistsError()
   if view=='start':raise ValueError('Invalid request')
   action=req.get('action')
   member=req.get('member','')
   actor=getattr(self.admin.actor,'name','')
   if action=='advance':
    if view=='checks':
     if not state['checks']['more']:raise FileExistsError()
    elif view not in ('guided','focus') or not state['guided']['more']:raise FileExistsError()
    ids=[]
   elif action=='undo':
    if not state['undo'] or req.get('batch')!=state['undo']:raise FileExistsError()
    ids=[i for i,c in self.choices.items() if c[2]==state['undo'] and c[3]==actor]
   else:
    selected=req.get('faces')
    if not isinstance(selected,list) or not selected or len(selected)>12 or not all(isinstance(s,str) for s in selected):raise ValueError('Invalid request')
    if len(selected)!=len(set(selected)):raise ValueError('Invalid request')
    if not state['card'] or not set(selected)<={f['id'] for f in state['card']['faces']}:raise FileExistsError()
    ids=list(map(int,selected))
    if view=='focus' and action=='confirm' and member!=person:raise ValueError('Invalid name')
    if action not in {'people':('confirm','dismiss','reopen','reject') if person=='@later' else ('confirm','dismiss','later','reject'),'checks':('confirm','later','dismiss','reject'),'focus':('confirm','dismiss','later','reject'),'discover':('confirm','dismiss','later'),'guided':('confirm','dismiss','later','reject'),'next':('confirm','dismiss','later','reject'),'later':('confirm','dismiss','reopen','reject'),'done':('reopen',)}[view]:raise ValueError('Invalid request')
    if action=='reject':
     # A whole-card action is never inferred from an empty or partial selection.
     if not state['card']['member'] or member!=state['card']['member']:raise FileExistsError()
     if len(ids)!=len(state['card']['faces']):raise FileExistsError()
   pet=action=='confirm' and isinstance(member,str) and member in self.pets and view in ('next','later','guided','discover','people')
   if action=='confirm':
    if not pet and (not isinstance(member,str) or member not in self.members):raise ValueError('Invalid name')
    photos={self.frames[i][0] for i in ids}
    if len(photos)!=len(ids) or any(member in self.confirmed.get(k,()) for k in photos):raise ValueError('Invalid name')
   elif action!='reject':member=''
   # Stale browser tabs cannot overwrite another administrator's answers.
   expected=self.queue_key
   with contextlib.closing(self.store.connect()) as db,db:
    db.execute('BEGIN IMMEDIATE')
    if expected[1]!=self.db_stamp(db):raise FileExistsError()
    if action in ('confirm','dismiss','later','reject'):
     with opened(self.path.resolve().as_uri()+'?mode=ro',uri=True) as index:
      index.execute('BEGIN')
      if index.execute('SELECT generation FROM meta').fetchone()!=(self.generation,):raise FileExistsError()
      for i in ids:
       photo=self.frames[i][0]
       position,reason=old_position(index,i,photo,lambda k:self.admin.file_of(self.visible[k][1],'full'))
       previous=db.execute('SELECT photo,saved FROM person_face_link WHERE face=?',(i,)).fetchone()
       if previous and previous[0]!=photo:raise FileExistsError()
       if reason:
        # Only set aside the same indexed face. Never guess a position or
        # attach a name or exclusion to an unverifiable detection.
        if not index.execute('SELECT 1 FROM face WHERE id=? AND photo=?',(i,photo)).fetchone():raise FileExistsError()
        if action not in ('later','dismiss'):raise UnavailableFace(str(i))
        if not previous:save_position(db,index,i,photo,None,reason)
       elif not previous or not previous[1]:save_position(db,index,i,photo,position,None)
    if view=='checks':
     stat=self.path.stat()
     if (stat.st_ino,stat.st_size,stat.st_mtime_ns)!=expected[0][1:4]:raise FileExistsError()
    stamp=now()
    batch=db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'','',?,?)",
                     (stamp,'person-'+action,str(len(ids)),actor)).lastrowid
    if action=='undo':
     db.execute('UPDATE person_check SET batch=NULL,result=NULL WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_other WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_round_step WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_focus_step WHERE batch=?',(state['undo'],))
    elif view=='checks':
     if action=='advance':
      db.execute('UPDATE person_check_run SET round=round+1 WHERE id=1')
     else:
      matches=action=='confirm' and member==state['card']['member']
      outcome='unsure' if action=='later' else 'right' if matches else 'wrong'
      count=db.execute('UPDATE person_check SET batch=?,result=? WHERE face=? AND member=? AND batch IS NULL',
                       (batch,outcome,ids[0],state['card']['member'])).rowcount
      if count!=1:raise FileExistsError()
    elif view=='focus':
     db.execute('INSERT INTO person_focus_step VALUES(?,?,?,?)',
                (batch,state['guided']['number']+int(action=='advance'),action,person))
    elif view=='discover' and action=='confirm' and not pet:
     # One named group is one answer, regardless of how many boxes were
     # selected. Resume the same personal budget after navigation or restart.
     number,used=db.execute('''SELECT round,sum(action!='advance') FROM person_focus_step
       WHERE target=? GROUP BY round ORDER BY round DESC LIMIT 1''',(member,)).fetchone() or (1,0)
     number+=int(used>=self.ROUND_SIZE)
     if number+self.family_rounds.get(member,0)<=self.MAX_ROUNDS:
      db.execute("INSERT INTO person_focus_step VALUES(?,?,'discover',?)",(batch,number,member))
    elif view=='guided' and not pet:
     advance=action=='advance'
     target='' if advance else member if action=='confirm' else state['card']['member']
     db.execute('INSERT INTO person_round_step VALUES(?,?,?,?)',
                (batch,self.guided['number']+int(advance),action,target))
    for i in ids:
     prior=self.choices.get(i)
     db.execute('DELETE FROM person_choice WHERE face=?',(i,))
     new='pet' if pet else action
     if action=='reopen':new='next'
     if action=='reject':
      db.execute('INSERT INTO person_exclusion VALUES(?,?,?,?)',(i,self.frames[i][0],member,batch))
      new='later'
     if action=='undo':
      db.execute('DELETE FROM person_exclusion WHERE face=? AND batch=?',(i,state['undo']))
      if not prior[4]:continue
      new=prior[4]
     db.execute('INSERT INTO person_choice VALUES(?,?,?,?,?,?,?,?)',
      (i,self.frames[i][0],new,member if new in ('confirm','pet') else '',batch,actor,stamp,prior[0] if prior and action not in ('undo','reopen') else ''))
   self.queue_key=None
   return self.state(view,person,offset)

 def picture(self,ident,context=False):
  from PIL import Image,ImageOps,ImageDraw
  with self.lock:
   if not self.available():raise LookupError('Photo not found')
   self.refresh(self.version()[0])
   if ident not in self.frames:raise LookupError('Photo not found')
   photo=self.frames[ident][0]
   with opened(self.path) as db:
    row=db.execute('SELECT x,y,w,h,stamp FROM face JOIN image USING(photo) WHERE id=? AND photo=?',(ident,photo)).fetchone()
   if not row:raise LookupError('Photo not found')
   path=self.admin.file_of(self.visible[photo][1],'full')
   stat=path.stat()
   if row[4]!=f'{stat.st_size}-{stat.st_mtime_ns}':raise LookupError('Photo not found')
  with Image.open(path) as source:
   image=ImageOps.exif_transpose(source).convert('RGB')
  w,h=image.size
  x,y,bw,bh=row[0]*w,row[1]*h,row[2]*w,row[3]*h
  if context:
   draw=ImageDraw.Draw(image)
   draw.rectangle((x,y,x+bw,y+bh),outline='#ffcc52',width=max(3,w//240))
   image.thumbnail((1280,1024))
  else:
   size=min(w,h,max(bw,bh)*1.65)
   left=max(0,min(w-size,x+bw/2-size/2))
   top=max(0,min(h-size,y+bh/2-size/2))
   image=image.crop((left,top,left+size,top+size))
   image.thumbnail((360,360))
  out=io.BytesIO()
  image.save(out,'JPEG',quality=88)
  return out.getvalue()
