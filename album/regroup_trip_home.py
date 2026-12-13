"""Take photos that were taken at home out of trips and put them into the home group of their day.

A trip holds only photos taken on the trip. The album service lists the photos that break this
(GET /api/uploads/trips/review; the rule is in hosting/uploads.py): photos located at home, and photos without
coordinates that show nobody who travelled. This script moves them through the album's own move operation:

  - photos located at home that show nobody who travelled: always;
  - with --departure-days, also photos located at home that show a traveller (the day of leaving or coming back);
  - with --confirmed EVENT [EVENT ...], also the photos without coordinates in those trips. Use it only after the
    owner confirmed that the people in them stayed at home: the person behind the camera is rarely in the photos.

Only uploaded photos can move; photos of the original archive are counted and left. Dry run unless --apply.
The move can be undone with the same operation and `onTrip`, see skills/album-organize-events/SKILL.md.

usage: python3 regroup_trip_home.py [--departure-days] [--confirmed EVENT ...] [--apply] [--base http://album.local]
"""
import sys,collections
from plan_regroup import span,D,CFG
from regroup_home_places import HOMES,week,get,post

def options(argv):
    confirmed=set();flags=set();target=None
    for a in argv:
        if a in ('--departure-days','--apply'):flags.add(a);target=None
        elif a=='--confirmed':target=confirmed
        elif a=='--base':target=[]          # its value is read by plan_regroup
        elif a.startswith('--'):sys.exit('Unknown option '+a+'\n'+__doc__)
        elif target is confirmed:confirmed.add(a)
        elif target==[]:target=None
        else:sys.exit('Unexpected '+a+'\n'+__doc__)
    return flags,confirmed

def group_for(home,day,events):
    """(event id, title to create it with or None) for a photo taken at `home` on `day`."""
    wid,title=week(home,day) if CFG.weekly_home_groups else ('uploaded-event-day-%s-%s'%(home[0],day.isoformat()),'%s · %s'%(home[1],span(day,day)))
    if wid in events:return wid,None
    for e in events.values():   # a home card that already covers the day, whatever made it
        if e.get('kind')!='trip' and e['start']<=day.isoformat()<=e['end'] and e.get('place')==home[2]:return e['id'],None
    return wid,title

def main():
    flags,confirmed=options(sys.argv[1:]);apply='--apply' in flags
    review=get('/api/uploads/trips/review')
    if not review.get('ruleOn'):sys.exit('The album service does not know where home is yet. Store it first: hosting/README.md, "Homes for the trip rule".')
    edits=get('/api/album-edits')['edits'];events={};total=collections.Counter()
    for y in get('/api/library')['years']:
        for e in get('/api/library/year/'+y['year'])['events']:
            if not e.get('deleted') and e['photos']:events[e['id']]={'id':e['id'],'kind':e.get('kind'),'start':e['start'],'end':e['end'],'place':edits.get(e['id'],{}).get('place') or e.get('place',''),'title':edits.get(e['id'],{}).get('title') or e['title']}
    unknown=confirmed-{t['id'] for t in review['trips']}
    if unknown:sys.exit('No such trip with photos to review: '+', '.join(sorted(unknown)))
    for trip in sorted(review['trips'],key=lambda t:t['start']):
        moves=collections.defaultdict(list);left=collections.Counter()
        for p in trip['photos']:
            day=D(p['date'][:10]);home=next((h for h in HOMES if h[3]<=day<=h[4]),None)   # the service never says where home is
            if p['why']=='home' and p['showsTraveller'] and '--departure-days' not in flags:left['at home with a traveller in it (--departure-days)']+=1
            elif p['why']=='nobody' and trip['id'] not in confirmed:left['no coordinates, nobody who travelled (--confirmed %s)'%trip['id']]+=1
            elif not p['movable']:left['a photo of the original archive']+=1
            elif not home:left['no home in the settings file for that day']+=1
            else:moves[group_for(home,day,events)+(home,)].append(p['id'])
        if not moves and not left:continue
        print('%s  (%s)'%(trip['title'],trip['id']))
        for (into,title,home),ids in moves.items():
            body={'into':into,'photos':ids}
            if title:body.update(title=title,place=home[2],kind='day')
            if apply:post('/api/uploads/events/%s/move'%trip['id'],body)
            total['photos moved home']+=len(ids);total['home groups created']+=bool(title)
            print('   %3d -> %s%s'%(len(ids),title or events[into]['title'],' (new)' if title else ''))
            # A group made for one trip is found by its id for the next; the empty span keeps it out of the search by day.
            if title:events[into]={'id':into,'kind':'day','start':'9999-12-31','end':'0001-01-01','place':home[2],'title':title}
        for why,n in left.items():total['left: '+why.split(' (')[0]]+=n;print('   %3d left: %s'%(n,why))
        total['trips touched']+=bool(moves)
    print('APPLIED' if apply else 'DRY RUN',dict(total))
if __name__=='__main__':main()
