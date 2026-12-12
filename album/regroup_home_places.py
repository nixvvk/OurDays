"""Move photos that have coordinates near home but sit in an event without a place into that week's home group.

Why they exist: the service names a photo's country from coarse country outlines, which miss points on the coast
(much of a seaside city), so such photos were filed under "Location not yet set". Dry run unless --apply.

usage: python3 regroup_home_places.py [--apply] [--base http://album.local]
"""
import json,sys,collections,datetime as dt,urllib.request,urllib.error
from plan_regroup import km,span,located,AWAY_KM,UNSET,D,CFG
BASE=sys.argv[sys.argv.index('--base')+1] if '--base' in sys.argv else CFG.server_url
H={'Host':CFG.server_host,'Content-Type':'application/json'}
# id part, title, place, from, to, lat, lon (config/family.json)
HOMES=[(h['id'],h['name'],h['place'],h['from'],h['until'],h['lat'],h['lon']) for h in CFG.homes]
def get(p):return json.load(urllib.request.urlopen(urllib.request.Request(BASE+p,headers=H),timeout=120))
def post(p,d):
    try:return json.load(urllib.request.urlopen(urllib.request.Request(BASE+p,data=json.dumps(d).encode(),headers=H,method='POST'),timeout=120))
    except urllib.error.HTTPError as e:raise RuntimeError('%s %s: %s'%(e.code,p,e.read().decode('utf-8','replace')[:200]))
def week(h,d):
    mon=d-dt.timedelta(days=d.weekday());a=max(mon,dt.date(d.year,1,1),h[3]);b=min(mon+dt.timedelta(days=6),dt.date(d.year,12,31),h[4])
    return 'uploaded-event-week-%s-%s'%(h[0],a.isoformat()),'%s · %s'%(h[1],span(a,b))
def main():
    apply='--apply' in sys.argv;edits=get('/api/album-edits')['edits'];total=collections.Counter()
    for y in sorted(x['year'] for x in get('/api/library')['years']):
        events=[e for e in get('/api/library/year/'+y)['events'] if not e.get('deleted') and e['photos']];have={e['id'] for e in events}
        for e in events:
            if (edits.get(e['id'],{}).get('place') or e.get('place','')) not in UNSET:continue
            moves=collections.defaultdict(list)
            for p in e['photos']:
                d=D(p['date'][:10]);h=next((h for h in HOMES if h[3]<=d<=h[4]),None)
                if not located(p):total['left: no coordinates']+=1
                elif not h or km(p['lat'],p['lon'],h[5],h[6])>AWAY_KM:total['left: away from home']+=1
                elif not e['id'].startswith('uploaded-event-'):total['left: original-archive event']+=1
                else:moves[(h,)+week(h,d)].append(p['id'])
            for (h,wid,title),ids in moves.items():
                body={'into':wid,'photos':ids}
                if wid not in have:body.update(title=title,place=h[2],kind='day');total['week groups created']+=1;have.add(wid)
                if apply:post('/api/uploads/events/%s/move'%e['id'],body)
                total['photos moved']+=len(ids)
            if moves:total['events touched']+=1
    print('APPLIED' if apply else 'DRY RUN',dict(total))
if __name__=='__main__':main()
