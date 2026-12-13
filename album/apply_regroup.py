"""Apply a plan written by plan_regroup.py through the album's own absorb and move operations.

Without --apply it only checks the plan against the live album and prints what it would do. A trip whose source
events changed since the plan was written is skipped. Album (original archive) events are only marked removed by
the service, and each target records what it absorbed, so the result can be undone.

usage: python3 apply_regroup.py data/regroup-plan-YYYY-MM-DD.json [--apply] [--base http://album.local]
"""
import json,sys,collections,urllib.request,urllib.error
import album_config
CFG=album_config.load()
BASE=sys.argv[sys.argv.index('--base')+1] if '--base' in sys.argv else CFG.server_url
H={'Host':CFG.server_host,'Content-Type':'application/json'}
def get(p):return json.load(urllib.request.urlopen(urllib.request.Request(BASE+p,headers=H),timeout=120))
def post(p,d):
    try:return json.load(urllib.request.urlopen(urllib.request.Request(BASE+p,data=json.dumps(d).encode(),headers=H,method='POST'),timeout=120))
    except urllib.error.HTTPError as e:raise RuntimeError('%s %s: %s'%(e.code,p,e.read().decode('utf-8','replace')[:200]))
def main():
    plan=json.load(open(sys.argv[1],encoding='utf-8'))['journeys'];apply='--apply' in sys.argv;live={};total=collections.Counter()
    for y in sorted({j['year'] for j in plan}):
        for e in get('/api/library/year/'+y)['events']:
            if not e.get('deleted'):live[e['id']]={p['id'] for p in e['photos']}
    for j in plan:
        acting=[x for x in j['parts'] if x['op'] in ('absorb','move')];tgt=next((x for x in j['parts'] if x['op']=='target'),None)
        stale=[x['title'] for x in acting+([tgt] if tgt else []) if x['id'] not in live or not set(x['ids'])<=live[x['id']] or (x['whole'] and len(live[x['id']])!=x['of'])]
        if stale:total['skipped: changed since the plan']+=1;print('SKIP',j['title'],'| changed:',stale[:2]);continue
        meta={'into':j['target'],'title':j['title'],'place':j['place'],'kind':'trip'}
        try:
            for x in acting:
                if x['op']=='absorb':
                    if apply:post('/api/uploads/events/%s/absorb'%x['id'],meta)
                    total['events folded in']+=1;total['photos folded in']+=x['photos']
                else:
                    # The plan chose these photos with the whole trip in view (plan_regroup.py: taken away from home, or showing
                    # somebody who travelled). The service sees one piece at a time, so the plan vouches for them.
                    if apply:post('/api/uploads/events/%s/move'%x['id'],dict(meta,photos=x['ids'],onTrip=True))
                    total['photos moved']+=x['photos']
            if tgt and tgt['title']!=j['title']:
                if apply:post('/api/uploads/events/%s/absorb'%j['target'],meta)
                total['retitled']+=1
            total['trips done']+=1
        except RuntimeError as e:total['failed']+=1;print('FAIL',j['title'],'|',e)
    print(('APPLIED' if apply else 'DRY RUN'),dict(total))
if __name__=='__main__':main()
