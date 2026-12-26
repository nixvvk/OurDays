"""Private location evidence. Never use a library, uploader, handset model or name as a camera."""
from collections import defaultdict
from datetime import datetime
import hashlib
import math


def capture(image):
    result = {}
    exif = image.getexif()
    try:
        serial = exif.get_ifd(34665).get(42033) if 34665 in exif else None
        if isinstance(serial,bytes):
            serial = serial.decode('ascii')
        if isinstance(serial,str):
            serial = serial.strip(' \0').upper()
            if 5 <= len(serial) <= 128 and serial.isalnum() and len(set(serial)) > 1 and serial not in ('UNKNOWN','UNDEFINED','NONE','SERIALNUMBER'):
                raw = str(exif.get(271,'')).strip().upper() + '\0' + serial
                result['cameraKey'] = hashlib.sha256(raw.encode()).hexdigest()
    except (ValueError,TypeError,AttributeError,OSError,OverflowError):
        pass
    try:
        accuracy = float(exif.get_ifd(34853)[31])
        if math.isfinite(accuracy) and accuracy>0:
            result['gpsErrorM'] = accuracy
    except (KeyError,ValueError,TypeError,AttributeError,OSError,OverflowError,ZeroDivisionError):
        pass
    return result


def metadata(db):
    return {'upload-'+key:(camera,error) for key,camera,error in db.execute("""
        SELECT id,json_extract(payload,'$.cameraKey'),json_extract(payload,'$.gpsErrorM')
          FROM upload_files
         WHERE status IN ('published','ready','similar','document')
           AND (json_extract(payload,'$.cameraKey') IS NOT NULL OR json_extract(payload,'$.gpsErrorM') IS NOT NULL)""")}


def moment(p):
    try:
        if len(p['date'])>=16:
            return datetime.fromisoformat(p['date'])
    except ValueError:
        pass
    return None


class Evidence:
    def __init__(self, groups, data, classify):
        self.data = data
        self.days = defaultdict(set)
        self.by_camera = defaultdict(list)
        for group in groups:
            for p in group['photos']:
                side = classify(p)
                if not side or (side=='away') != (group['kind']=='trip' or bool(group.get('away'))):
                    continue
                self.days[p['date'][:10]].add(side)
                key = data.get(p['id'],(None,None))[0]
                if key:
                    self.by_camera[key].append((p,group))

    def target(self,p,distance):
        camera = self.data.get(p['id'],(None,None))[0]
        if not camera:
            return None
        day = p['date'][:10]
        anchors = self.by_camera[camera]
        same = {id(g):g for q,g in anchors if q['date'][:10]==day}
        # Part of the family stayed home. Only an unambiguous camera can assign the day.
        if len(self.days[day])>1:
            return next(iter(same.values())) if len(same)==1 else None
        instant = moment(p)
        if instant is None:
            return None
        neighbours = [[],[]]
        for q,g in anchors:
            when = moment(q)
            if when is None or bool(instant.tzinfo)!=bool(when.tzinfo):
                continue
            seconds = (when-instant).total_seconds()
            if seconds==0:
                return None
            if abs(seconds)<=1800:
                neighbours[seconds>0].append((abs(seconds),q['id'],q,g))
        if not all(neighbours) or any(len({id(g) for _,_,_,g in side})!=1 for side in neighbours):
            return None
        (_,_,a,left),(_,_,b,right) = (min(side,key=lambda row:row[:2]) for side in neighbours)
        return left if left is right and distance(a,b)<=1 else None


def choose(groups, choices, home, put, separate):
    """Offer server-derived destinations. Never accept a raw target from a client."""
    pending = []
    used = set()
    routes = [(min(t['photoIds']), t, {q['date'][:10] for q in t['photos']}) for t in groups if t.get('away')]
    for g in list(groups):
        if not g.get('review'):
            continue
        for p in list(g['photos']):
            d = p['date'][:10]
            targets = {key:t for key,t,days in routes if d in days}
            pending.append(dict(photo=p['id'],date=p['date'],options=[
                dict(key=k,place=t.get('place',''),date=t['start'].isoformat()) for k,t in targets.items()]))
            pick = choices.get(p['id'])
            if not pick:
                continue
            used.add(p['id'])
            selected = separate() if pick=='separate' else home(p) if pick=='home' else targets.get(pick)
            if not selected:
                raise FileExistsError
            g['photos'].remove(p)
            short = p['id'].removeprefix('upload-')
            g['photoIds'].remove(short)
            if pick in ('home','separate'):
                p['groupChoice']=pick
            else:
                p['onTrip']=True
            put(selected,p)
    return pending,used
