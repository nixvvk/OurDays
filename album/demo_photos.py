"""More drawn pictures for the demo: invented trips and weeks at home over nine years, so that the years, the trips
and the people on the album and TV pages are worth looking at. Every person, date and trip is made up. The places are
real cities, because the album names a trip by its coordinates."""
import random
from datetime import datetime, timedelta

W, H = 1200, 800
SKIES = {'morning': ((120, 180, 225), (250, 225, 195)), 'day': ((70, 150, 220), (190, 225, 245)),
         'evening': ((70, 70, 130), (250, 160, 110)), 'grey': ((130, 150, 170), (205, 215, 222))}
# (height, hair, clothes) of each member of the family, in the order of the settings file.
LOOKS = ((300, (92, 52, 30), (196, 70, 84)), (330, (45, 38, 36), (52, 92, 140)), (235, (196, 140, 70), (240, 178, 60)),
         (200, (70, 44, 28), (74, 150, 110)), (165, (150, 84, 44), (150, 104, 176)))

# name, latitude, longitude, first day, scenes, members
TRIPS = (
    ('torquay', 50.46, -3.53, '2018-08-11', ('beach', 'harbour', 'beach', 'hills', 'beach'), (0, 1, 2)),
    ('annecy', 45.90, 6.13, '2019-02-16', ('snow', 'snow', 'forest', 'snow', 'snow'), (0, 1, 2, 3)),
    ('albufeira', 37.09, -8.25, '2020-08-08', ('beach', 'beach', 'harbour', 'hills', 'beach', 'beach'), (0, 1, 2, 3)),
    ('san-sebastian', 43.32, -1.98, '2021-07-03', ('beach', 'city', 'hills', 'harbour', 'city'), (0, 1, 2, 3, 4)),
    ('amsterdam', 52.37, 4.90, '2022-04-15', ('canal', 'tulips', 'city', 'canal', 'tulips'), (0, 2, 3, 4)),
    ('lucerne', 47.05, 8.31, '2022-08-06', ('lake', 'mountains', 'forest', 'mountains', 'lake', 'mountains'), (0, 1, 2, 3, 4)),
    ('rome', 41.90, 12.50, '2023-05-18', ('arches', 'city', 'arches', 'city', 'hills'), (0, 1)),
    ('innsbruck', 47.27, 11.39, '2023-12-27', ('snow', 'city', 'snow', 'snow', 'forest'), (0, 1, 2, 3, 4)),
    ('chania', 35.51, 24.02, '2024-07-13', ('harbour', 'beach', 'beach', 'hills', 'beach', 'harbour'), (0, 1, 2, 3, 4)),
    ('marrakesh', 31.63, -8.00, '2025-03-21', ('desert', 'arches', 'desert', 'city', 'desert'), (0, 1, 2)),
    ('bergen', 60.39, 5.32, '2025-08-02', ('harbour', 'lake', 'mountains', 'lake', 'forest', 'mountains'), (0, 1, 2, 3, 4)),
    ('edinburgh', 55.95, -3.19, '2026-04-03', ('castle', 'city', 'hills', 'castle', 'hills'), (0, 2, 3, 4)),
)
# first day, scenes, members
AT_HOME = (
    ('2018-05-05', ('park', 'garden'), (0, 1, 2)), ('2018-12-24', ('tree', 'tree'), (0, 1, 2)),
    ('2019-10-12', ('city', 'harbour', 'park'), (0, 1, 2, 3)), ('2020-03-28', ('garden', 'cake'), (2, 3)),
    ('2020-12-24', ('tree', 'tree'), (0, 1, 2, 3)), ('2021-05-15', ('park', 'garden', 'cake'), (0, 1, 2, 3, 4)),
    ('2021-11-06', ('park', 'forest'), (1, 3)), ('2022-10-15', ('park', 'garden'), (0, 2, 4)),
    ('2022-12-24', ('tree', 'tree', 'tree'), (0, 1, 2, 3, 4)), ('2023-09-09', ('harbour', 'cake'), (0, 3, 4)),
    ('2024-04-20', ('garden', 'park', 'garden'), (2, 3, 4)), ('2024-12-24', ('tree', 'tree'), (0, 1, 2, 3, 4)),
    ('2025-06-14', ('beach', 'cake', 'garden'), (0, 1, 4)), ('2025-12-24', ('tree', 'tree', 'tree'), (0, 1, 2, 3, 4)),
    ('2026-02-14', ('park', 'cake'), (1, 2, 3)), ('2026-10-10', ('forest', 'park', 'garden'), (0, 1, 2, 3, 4)),
)


def sky(name):
    """Two colours, blended from top to bottom: one narrow strip made wide, which is much faster than single lines."""
    from PIL import Image
    top, low = SKIES[name]
    strip = Image.new('RGB', (1, 32)); strip.putdata([tuple(top[i] + (low[i] - top[i]) * y // 31 for i in range(3)) for y in range(32)])
    return strip.resize((W, H), Image.Resampling.BILINEAR)


def ridge(d, r, base, height, colour, cap=None, step=230):
    """A row of peaks. `cap` paints snow on their tops."""
    x = -r.randrange(60, 200)
    while x < W + 100:
        top, half = base - r.randrange(height // 2, height), r.randrange(step - 40, step + 80)
        d.polygon((x - half, base, x, top, x + half, base), fill=colour)
        if cap:
            part = (base - top) // 3; side = half // 3
            d.polygon((x - side, top + part, x, top, x + side, top + part, x + side // 3, top + part - 16, x - side // 4, top + part + 10), fill=cap)
        x += r.randrange(step - 70, step + 60)


def trees(d, r, base, colours, count, size=(110, 210), pointed=False):
    for n in range(count):
        x, tall = (n * W) // count + r.randrange(-20, 60), r.randrange(*size); colour = r.choice(colours)
        d.rectangle((x - 7, base - tall // 3, x + 7, base + 12), fill=(96, 68, 48))
        if pointed:
            for k in range(3): d.polygon((x - tall // 3 + k * 9, base - tall // 5 - k * tall // 4, x, base - tall // 2 - k * tall // 4, x + tall // 3 - k * 9, base - tall // 5 - k * tall // 4), fill=colour)
        else: d.ellipse((x - tall // 3, base - tall, x + tall // 3, base - tall // 4), fill=colour)


def houses(d, r, base, colours, roof=(176, 84, 62), low=150, high=330):
    x = -20
    while x < W:
        wide, tall = r.randrange(90, 160), r.randrange(low, high); colour = r.choice(colours)
        d.rectangle((x, base - tall, x + wide, base), fill=colour)
        d.polygon((x - 6, base - tall, x + wide // 2, base - tall - 46, x + wide + 6, base - tall), fill=roof)
        for wy in range(base - tall + 22, base - 40, 58):
            for wx in range(x + 18, x + wide - 26, 38): d.rectangle((wx, wy, wx + 18, wy + 28), fill=(250, 236, 190) if r.random() < .35 else (92, 112, 134))
        x += wide + r.randrange(0, 8)


def boat(d, x, y, colour):
    d.polygon((x - 58, y, x + 58, y, x + 36, y + 26, x - 36, y + 26), fill=colour)
    d.rectangle((x - 2, y - 96, x + 2, y), fill=(90, 70, 54)); d.polygon((x + 6, y - 92, x + 6, y - 10, x + 52, y - 10), fill=(248, 246, 238))


def room(d, r, name):
    """Indoors. The wall, the floor, the window and the tree or the table move from picture to picture; drawn alike,
    the album would rightly take one Christmas for a repeat of another."""
    wall, floor = r.choice((((236, 214, 184), (168, 118, 82)), ((122, 146, 156), (92, 68, 58)), ((206, 150, 128), (228, 206, 176)), ((88, 82, 118), (150, 112, 90)), ((214, 224, 206), (116, 92, 78))))
    level = r.randrange(480, 640); d.rectangle((0, 0, W, H), fill=wall); d.rectangle((0, level, W, H), fill=floor)
    x, wide, tall = r.randrange(40, 860), r.randrange(180, 330), r.randrange(180, 330)
    d.rectangle((x, 70, x + wide, 70 + tall), fill=(248, 244, 236)); d.rectangle((x + 16, 86, x + wide - 16, 54 + tall), fill=(54, 66, 108) if name == 'tree' else (150, 205, 235))
    if name == 'tree':
        cx, size, foot = r.randrange(200, 1000), r.randrange(85, 135) / 100, level + 50
        def at(dx, dy): return cx + dx * size, foot - dy * size
        for k in range(4): d.polygon((at(-190 + k * 38, k * 100), at(0, 190 + k * 90), at(190 - k * 38, k * 100)), fill=(40, 104 + k * 8, 70))
        for _ in range(34):
            up = r.randrange(10, 430); side = int(170 * (1 - up / 470)); bx, by = at(r.randrange(-side, side + 1), up)
            d.ellipse((bx - 9, by - 9, bx + 9, by + 9), fill=r.choice(((222, 60, 60), (250, 206, 90), (120, 170, 230))))
        for dx, colour in ((-210, (190, 60, 66)), (120, (66, 116, 170)), (190, (240, 196, 90))):
            a, b = at(dx, 0); d.rectangle((a, b - r.randrange(30, 80), a + r.randrange(60, 110), b + 14), fill=colour)
    else:
        a = r.randrange(60, 520); top = level - r.randrange(20, 90); cx = a + r.randrange(120, 420); cake = r.choice(((214, 96, 122), (120, 82, 60), (110, 160, 200)))
        d.rectangle((a, top, a + 640, top + 28), fill=(120, 78, 52)); d.rectangle((cx, top - 84, cx + 190, top), fill=(250, 232, 220)); d.rectangle((cx, top - 84, cx + 190, top - 56), fill=cake)
        for x in range(cx + 24, cx + 176, 32): d.rectangle((x, top - 120, x + 8, top - 84), fill=(110, 170, 220)); d.ellipse((x - 3, top - 138, x + 11, top - 118), fill=(252, 196, 70))
        for k in range(7): bx, by = r.randrange(30, 1170), r.randrange(40, 260); d.line((bx, by + 30, bx + 6, by + 150), fill=(240, 240, 240), width=2); d.ellipse((bx - 26, by - 32, bx + 26, by + 32), fill=r.choice(((230, 84, 90), (250, 200, 80), (110, 180, 140), (120, 140, 210))))


def scene(name, seed):
    from PIL import Image, ImageDraw
    r = random.Random(seed); light = r.choice(('morning', 'day', 'day', 'evening'))
    if name in ('snow', 'castle'): light = r.choice(('day', 'grey', 'morning'))
    im = sky(light); d = ImageDraw.Draw(im)
    if name in ('tree', 'cake'):
        room(d, r, name); return im
    if light != 'grey':
        x, y = r.randrange(140, W - 140), r.randrange(80, 190); d.ellipse((x - 48, y - 48, x + 48, y + 48), fill=(255, 236, 170) if light != 'evening' else (255, 190, 110))
    for _ in range(3):
        x, y = r.randrange(60, W - 160), r.randrange(50, 210)
        for k in range(3): d.ellipse((x + k * 46, y - (k % 2) * 18, x + k * 46 + 92, y + 40), fill=(250, 250, 250))
    if name == 'beach':
        d.rectangle((0, 380, W, 560), fill=(48, 140, 180)); d.rectangle((0, 470, W, 560), fill=(86, 182, 200)); d.ellipse((-200, 520, W + 200, 1100), fill=(240, 216, 164))
        boat(d, r.randrange(150, W - 150), 400, (200, 70, 60)); x = r.randrange(160, 1000)
        d.line((x, 480, x + 10, 690), fill=(120, 90, 70), width=7); d.pieslice((x - 120, 420, x + 120, 620), 180, 360, fill=r.choice(((224, 84, 76), (246, 190, 70), (70, 130, 180))))
    elif name in ('harbour', 'canal'):
        houses(d, r, 470, ((236, 200, 150), (214, 130, 100), (240, 226, 200), (150, 178, 190)), low=110, high=230)
        d.rectangle((0, 470, W, H), fill=(58, 116, 146)); d.rectangle((0, 690, W, H), fill=(176, 164, 148))
        for _ in range(3): boat(d, r.randrange(90, W - 90), r.randrange(530, 640), r.choice(((190, 62, 56), (40, 84, 130), (240, 236, 226))))
    elif name in ('mountains', 'lake'):
        ridge(d, r, 520, 360, (112, 130, 156), (246, 248, 252)); ridge(d, r, 540, 200, (74, 116, 98))
        d.rectangle((0, 520, W, H), fill=(104, 158, 92))
        if name == 'lake': d.ellipse((-120, 520, W + 120, 700), fill=(70, 142, 176))
        trees(d, r, 700 if name == 'lake' else 560, ((38, 92, 66), (52, 108, 74)), 7, (90, 160), True)
    elif name == 'snow':
        ridge(d, r, 540, 380, (134, 150, 176), (252, 253, 255)); d.ellipse((-300, 480, W + 300, 1300), fill=(244, 248, 252)); trees(d, r, 600, ((54, 96, 84), (72, 118, 104)), 8, (110, 190), True)
    elif name == 'forest':
        d.rectangle((0, 480, W, H), fill=(116, 128, 70)); trees(d, r, 520, ((176, 112, 46), (204, 146, 58), (94, 126, 62)), 12, (220, 380)); trees(d, r, 610, ((140, 84, 40), (78, 112, 58)), 6, (200, 300))
    elif name == 'hills':
        d.ellipse((-300, 430, 800, 1100), fill=(122, 168, 92)); d.ellipse((420, 400, 1600, 1100), fill=(96, 148, 84)); d.rectangle((0, 640, W, H), fill=(142, 184, 102))
        d.polygon((560, 640, 640, 640, 760, 800, 380, 800), fill=(222, 204, 160))
    elif name == 'tulips':
        d.rectangle((0, 440, W, H), fill=(96, 150, 84))
        for k, colour in enumerate(((220, 60, 72), (250, 200, 70), (236, 120, 160), (240, 240, 236), (160, 80, 160))):
            d.rectangle((0, 470 + k * 58, W, 502 + k * 62), fill=colour)
        d.rectangle((880, 250, 960, 450), fill=(150, 96, 70)); d.polygon((868, 252, 920, 200, 972, 252), fill=(80, 60, 52))
        for dx, dy in ((130, 90), (-90, 130), (-130, -90), (90, -130)): d.line((920, 270, 920 + dx, 270 + dy), fill=(240, 234, 222), width=16)
    elif name in ('desert', 'arches'):
        d.ellipse((-300, 440, 900, 1200), fill=(226, 172, 108)); d.ellipse((300, 480, 1600, 1200), fill=(210, 148, 88))
        if name == 'arches':
            d.rectangle((120, 230, 1080, 620), fill=(214, 164, 122))
            for x in range(170, 1040, 180): d.rectangle((x, 400, x + 110, 620), fill=(120, 84, 66)); d.pieslice((x, 340, x + 110, 460), 180, 360, fill=(120, 84, 66))
        else:
            x = r.randrange(200, 1000); d.line((x, 420, x + 14, 620), fill=(130, 90, 60), width=16)
            for dx, dy in ((-120, -10), (-80, -70), (0, -100), (90, -66), (130, -4)): d.line((x, 420, x + dx, 420 + dy), fill=(66, 124, 74), width=18)
    elif name == 'castle':
        d.polygon((260, 520, 420, 330, 860, 310, 1010, 520), fill=(104, 106, 98)); d.rectangle((440, 210, 840, 340), fill=(150, 144, 134))
        for x in (420, 610, 800):
            d.rectangle((x, 150, x + 70, 340), fill=(134, 128, 120))
            for k in range(0, 70, 28): d.rectangle((x + k, 134, x + k + 14, 152), fill=(134, 128, 120))
        d.rectangle((0, 510, W, H), fill=(108, 150, 88))
    elif name == 'city':
        houses(d, r, 600, ((226, 190, 150), (204, 214, 206), (236, 170, 130), (184, 196, 214)), low=200, high=390); d.rectangle((0, 600, W, H), fill=(190, 182, 170))
    else:                                                                          # park and garden
        d.rectangle((0, 460, W, H), fill=(124, 178, 96)); trees(d, r, 510, ((72, 134, 72), (96, 156, 80), (58, 118, 74)), 6, (190, 320))
        for _ in range(60 if name == 'garden' else 14):
            x, y = r.randrange(0, W), r.randrange(540, 780); d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=r.choice(((236, 96, 120), (250, 214, 90), (250, 250, 250))))
    return im


def person(d, x, look, r):
    tall, hair, clothes = look; foot, wide = H - 24, tall // 5; head = tall // 7; top = foot - tall
    skin = (238, 200, 168); shoulder = top + head * 2 + 8
    for side in (-1, 1): d.rounded_rectangle((x + side * wide // 2 - wide // 4, foot - tall // 3, x + side * wide // 2 + wide // 4, foot), 8, fill=(66, 74, 98))
    for side in (-1, 1):
        lift = r.choice((0, 0, -tall // 4)); d.line((x + side * wide * 3 // 4, shoulder + 16, x + side * (wide + 26), shoulder + tall // 4 + lift * 2), fill=clothes, width=max(12, wide // 3))
    d.rounded_rectangle((x - wide, shoulder, x + wide, foot - tall // 4), 22, fill=clothes)
    d.ellipse((x - head - 6, top - 10, x + head + 6, top + head * 2 - 4), fill=hair); d.ellipse((x - head, top + 6, x + head, top + head * 2 + 6), fill=skin)
    d.pieslice((x - head - 2, top - 8, x + head + 2, top + head * 2 - 8), 180, 360, fill=hair)
    for side in (-1, 1): d.ellipse((x + side * head // 2 - 4, top + head + 2, x + side * head // 2 + 4, top + head + 10), fill=(50, 40, 38))
    d.arc((x - head // 2, top + head, x + head // 2, top + head * 2 - 4), 20, 160, fill=(170, 70, 70), width=4)


def photo(name, seed, people, shift=0):
    """One picture: a scene with these members of the family in it, each always drawn alike. `shift` moves one of them a
    little, which makes another frame of the same moment."""
    from PIL import ImageDraw
    im = scene(name, seed); d = ImageDraw.Draw(im); r = random.Random(seed * 7 + 1)
    order = list(people); r.shuffle(order); gap = min(200, 900 // max(1, len(order))); x = r.randrange(170, max(171, W - 170 - gap * (len(order) - 1)))
    for n, who in enumerate(order): person(d, x + n * gap + (shift if n == 0 else 0), LOOKS[who % len(LOOKS)], r)
    return im


# The scenes of the short starting set (local_album.starting_photos), drawn like the rest.
FIRST = {'week-1': 'park', 'week-2': 'city', 'week-3': 'harbour', 'week-4': 'garden', 'week-5': 'cake', 'trip-1': 'city', 'trip-2': 'arches',
         'trip-3': 'hills', 'trip-4': 'city', 'trip-5': 'park', 'stayed-home': 'beach', 'garden': 'forest', 'jump-1': 'beach', 'jump-2': 'beach', 'jump-3': 'beach'}


def first_look(name, seed, people, shift=0):
    return photo(FIRST[name], seed, people, shift * 3)      # less, and the album drops a frame as an exact repeat


def more_photos(family, encode):
    """[(name, bytes, member ids)] in the order they were taken. `encode(picture, when, place)` writes the JPEG."""
    ids = [m['id'] for m in family.members]; out = []; seed = 1000
    if not ids: return out
    def add(label, first, scenes, people, place, hours):
        nonlocal seed
        start = datetime.fromisoformat(first + 'T10:20:00'); r = random.Random(seed)
        for n, name in enumerate(scenes):
            seed += 1; when = start + timedelta(hours=n * hours + r.randrange(0, 3), minutes=r.randrange(0, 50))
            if when.hour < 8 or when.hour > 20: when = when.replace(hour=15)
            chosen = people if n == len(scenes) - 1 else sorted(r.sample(people, r.randrange(1, len(people) + 1)))
            here = (place[0] + r.uniform(-.01, .01), place[1] + r.uniform(-.01, .01))
            members = sorted({ids[i % len(ids)] for i in chosen})
            out.append((f'{label}-{n + 1}', encode(photo(name, seed, chosen), when.isoformat(timespec='seconds'), here), members))
    for label, lat, lon, first, scenes, people in TRIPS: add(label, first, scenes, people, (lat, lon), 14)
    for first, scenes, people in AT_HOME:
        home = next((h for h in family.homes if str(h.get('from') or '') <= first <= str(h.get('until') or '9999')), None)
        if home: add('home-' + first, first, scenes, people, (home['lat'], home['lon']), 5)
    return out
