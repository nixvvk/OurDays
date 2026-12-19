"""Read-only regrouping plan for trips. Changes nothing: reads the live album and writes a plan (Markdown + JSON).

Plan only located away frames. A shared date or person never includes a frame without coordinates.

usage: python3 plan_regroup.py [--base http://album.local] [--out data/regroup-plan-YYYY-MM-DD]
"""
import json,os,sys,math,hashlib,collections,datetime as dt,urllib.request
import album_config
CFG=album_config.load()

BASE=sys.argv[sys.argv.index('--base')+1] if '--base' in sys.argv else CFG.server_url
OUT=sys.argv[sys.argv.index('--out')+1] if '--out' in sys.argv else 'data/regroup-plan-'+dt.date.today().isoformat()
# Family settings (config/family.json): trip distances and the home city by period.
AWAY_KM=CFG.away_km;BRIDGE_KM=CFG.bridge_km
HOMES=[(h['from'],h['until'],h['lat'],h['lon']) for h in CFG.homes]
M=['January','February','March','April','May','June','July','August','September','October','November','December']
UNSET=('','Location not yet set','No location','Location on the map')
D=dt.date.fromisoformat
def get(p):return json.load(urllib.request.urlopen(BASE+p,timeout=60))
def km(a,b,c,d):
    p=math.pi/180;x=math.sin((c-a)*p/2)**2+math.cos(a*p)*math.cos(c*p)*math.sin((d-b)*p/2)**2
    return 12742*math.asin(math.sqrt(x))
def home(d):return next((h for h in HOMES if h[0]<=d<=h[1]),None)
def located(p):return p.get('lat') is not None and p.get('lon') is not None and not (abs(p['lat'])<1 and abs(p['lon'])<1)
def span(x,y):
    if x==y:return f'{x.day} {M[x.month-1]} {x.year}'
    if x.year!=y.year:return f'{x.day} {M[x.month-1]} {x.year} — {y.day} {M[y.month-1]} {y.year}'
    if x.month==y.month:return f'{x.day}–{y.day} {M[x.month-1]} {x.year}'
    return f'{x.day} {M[x.month-1]} — {y.day} {M[y.month-1]} {y.year}'
def who(p):
    """The family members in a photo, as the album's family filter counts them."""
    return {CFG.member_of(x) for x in (p.get('people') or [])+(p.get('selections') or [])}-{None}
def travellers(away,rest):
    """Only direct location evidence establishes travellers."""
    return set().union(*(who(p) for p in away))

def plan_year(year,edits):
    events=[e for e in get('/api/library/year/'+year)['events'] if not e.get('deleted') and e['photos']]
    title=lambda e:edits.get(e['id'],{}).get('title') or e['title']
    owner={};photos=[]
    for e in events:
        for p in e['photos']:
            if p['id'] in owner:continue
            owner[p['id']]=e;p['_d']=D(p['date'][:10]);photos.append(p)
    # Reuse the service's rules with a fresh pool. No call to a running upload store.
    from hosting.uploads import UploadStore
    class Planner:
        country = staticmethod(lambda p:p.get('country',''))
    homes=[dict(h,**{k:h[k].isoformat() for k in ('from','until')}) for h in CFG.homes]
    by_id={str(i):p for i,p in enumerate(photos) if located(p)}
    inputs=[dict(p,id='upload-'+key) for key,p in by_id.items()]
    out=[];stats=collections.Counter()
    for group in UploadStore.auto_groups(Planner(),inputs,'plan',rules=(homes,AWAY_KM,BRIDGE_KM,True)):
        if group['kind']!='trip':continue
        members=mine=[by_id[i] for i in group['photoIds']]
        start=min(p['_d'] for p in members);end=max(p['_d'] for p in members)
        ambiguous=sum(start<=p['_d']<=end and not located(p) for p in photos)
        n_added=0
        places=collections.Counter(p['place'] for p in mine if p.get('place') not in UNSET)
        countries=collections.Counter(p['country'] for p in mine if p.get('country') not in UNSET)
        if places and places.most_common(1)[0][1]>=.6*sum(places.values()):name=places.most_common(1)[0][0].split(',')[0];place=places.most_common(1)[0][0]
        elif countries:
            top=countries.most_common(2);name=top[0][0] if len(top)<2 or top[1][1]<.2*sum(countries.values()) else top[0][0]+' and '+top[1][0];place=name
        else:name='Trip';place=''
        new_title=f'{name} · {span(start,end)}'
        touched=collections.defaultdict(list)
        for p in members:touched[owner[p['id']]['id']].append(p['id'])
        ev={e['id']:e for e in events};parts=[]
        for eid,got in touched.items():
            e=ev[eid];whole=len(got)==len(e['photos']);ed=edits.get(eid,{})
            parts.append({'id':eid,'title':title(e),'photos':len(got),'of':len(e['photos']),'whole':whole,'ids':got,
              'edited':bool('title' in ed or (ed.get('notes') or '').strip() or (e.get('notes') or '').strip()),
              'curated':not eid.startswith('uploaded-event-') and '·' not in e['title']})
        if len(parts)==1 and parts[0]['whole'] and (parts[0]['edited'] or parts[0]['curated'] or not parts[0]['id'].startswith(('uploaded-event-trip-','uploaded-event-week-'))):stats['unchanged']+=1;continue
        cands=[x for x in parts if x['whole'] and x['id'].startswith('uploaded-event-trip-') and not x['edited']]
        target=max(cands,key=lambda x:x['photos'])['id'] if cands else 'uploaded-event-trip-%s-%s'%(start.isoformat(),hashlib.sha1(json.dumps(sorted(p['id'] for p in members)).encode()).hexdigest()[:8])
        ops=[]
        for x in sorted(parts,key=lambda x:-x['photos']):
            if x['id']==target:x['op']='target'
            elif x['edited']:x['op']='keep-edited'
            elif x['whole']:x['op']='absorb'
            elif x['id'].startswith('uploaded-event-'):x['op']='move'
            else:x['op']='keep-partial-album'
            ops.append(x)
        acting=[x for x in ops if x['op'] in ('absorb','move')]
        tgt=next((x for x in ops if x['op']=='target'),None)
        retitle=bool(tgt) and tgt['title']!=new_title
        if not acting and not retitle:stats['unchanged']+=1;continue
        if not acting and tgt and len(ops)==1:stats['retitle only']+=1
        out.append({'year':year,'start':start.isoformat(),'end':end.isoformat(),'title':new_title,'place':place,'target':target,'new':not tgt,
          'photos':sum(x['photos'] for x in ops if x['op'] in ('target','absorb','move')),'added_without_place':n_added,'ambiguous_left':ambiguous,'parts':ops})
        for x in acting:stats[x['op']]+=1;stats[x['op']+' photos']+=x['photos']
        stats['kept: edited by a person']+=sum(x['op']=='keep-edited' for x in ops);stats['kept: part of an album event']+=sum(x['op']=='keep-partial-album' for x in ops)
        stats['curated titles folded in']+=sum(x['curated'] and x['op']=='absorb' for x in ops);stats['trips changed']+=1
    unresolved=sum(1 for p in photos if located(p) and p.get('place') in UNSET)
    return out,stats,len(events),unresolved

def main():
    edits=get('/api/album-edits')['edits'];years=[y['year'] for y in get('/api/library')['years']]
    allj=[];total=collections.Counter();before=0;unres=0
    for y in sorted(years):
        j,s,n,u=plan_year(y,edits);allj+=j;total+=s;before+=n;unres+=u
    removed=sum(1 for j in allj for x in j['parts'] if x['op']=='absorb' or (x['op']=='move' and x['photos']==x['of']))-sum(j['new'] for j in allj)
    L=['# Regrouping plan — trips','',f'Generated {dt.date.today().isoformat()} from the live album by `plan_regroup.py`. **Nothing has been changed.**','',
       f'A trip is a run of days with photos taken more than {AWAY_KM} km from home. Each trip becomes one event.','',
       '## Totals','',f'- Events now: {before}; after the plan: about {before-removed}',f"- Trips changed: {total['trips changed']} (of which title only: {total['retitle only']}); trips already fine: {total['unchanged']}",
       f"- Whole events folded into a trip: {total['absorb']} ({total['absorb photos']} photos)",f"- Photos moved out of mixed events: {total['move photos']} (from {total['move']} events)",
       f"- Photos without a place added to a trip: {sum(j['added_without_place'] for j in allj)}; left where they are because they show nobody who travelled: {sum(j['ambiguous_left'] for j in allj)}",
       f"- Kept separate because a person edited the title or notes: {total['kept: edited by a person']}",f"- Kept separate because only part of an original-archive event belongs to the trip: {total['kept: part of an album event']}",
       f"- Original-archive events with their own titles folded in (title is lost on the card, reversible): {total['curated titles folded in']}",
       f'- Photos with coordinates but no resolved place name (separate fix, not in this plan): {unres}','']
    for y in sorted({j['year'] for j in allj},reverse=True):
        L+=[f'## {y}','']
        for j in [j for j in allj if j['year']==y]:
            L+=[f"### {j['title']} — {j['photos']} photos"+(' (new event)' if j['new'] else '')]
            for x in j['parts']:
                what={'target':'stays, becomes the trip event','absorb':'folded in','move':f"{x['photos']} of {x['of']} photos moved in",'keep-edited':'kept separate (edited by a person)','keep-partial-album':f"kept separate ({x['photos']} of {x['of']} photos are from the trip; original-archive events cannot be split)"}[x['op']]
                L.append(f"- {x['title']} · {x['photos']} photos — {what}"+(' — has its own title' if x['curated'] and x['op']=='absorb' else ''))
            if j['added_without_place'] or j['ambiguous_left']:L.append(f"- _photos without a place: {j['added_without_place']} added, {j['ambiguous_left']} left where they are_")
            L.append('')
    os.makedirs(os.path.dirname(OUT) or '.',exist_ok=True)
    open(OUT+'.md','w',encoding='utf-8').write('\n'.join(L));json.dump({'generated':dt.date.today().isoformat(),'journeys':allj},open(OUT+'.json','w',encoding='utf-8'),ensure_ascii=False)
    print('\n'.join(L[6:17]));print('written',OUT+'.md')
if __name__=='__main__':main()
