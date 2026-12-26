"""Build deterministic invented Recognition & Training snapshots from exported demo photos.

Kept in its own module so `scripts/export-demo.py` stays comfortably below the repository line limit.
Cuts real single-face portrait crops (`media/face-demo-fXX.jpg`) from exported demo photos using
optional CSV face coordinates or built-in character-sheet face boxes, and gives every family member
enough invented examples so no member displays "More examples needed".
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image

FIXED_STAMP = '2026-12-26T12:00:00Z'
CROP_SIZE = 256

# Integer percentages (cx%, cy%, face_size% of width) for real promo demo photos (part-0 & part-1).
# Optional `faces` column in photos.csv overrides or extends these entries for future batches.
KNOWN_FACE_BOXES: dict[str, dict[str, tuple[float, float, float]]] = {
    '01-cascais-beach': {
        'lia': (49, 40, 17),
        'mum': (31, 18, 13),
        'dog': (73, 73, 22),
    },
    '02-cascais-beach-dup': {
        'lia': (52, 39, 17),
        'mum': (29, 16, 13),
        'dog': (79, 77, 22),
    },
    '03-chamonix-sledge': {
        'dad': (54, 22, 15),
        'lia': (33, 54, 14),
        'dog': (69, 64, 17),
    },
    '05-sintra-garden-planting': {
        'grandma': (30, 32, 24),
        'lia': (47, 38, 22),
        'dog': (74, 72, 26),
    },
    '06-sintra-garden-lunch': {
        'grandma': (21, 34, 21),
        'mum': (37, 30, 20),
        'dad': (66, 29, 20),
        'lia': (84, 47, 19),
        'dog': (76, 68, 24),
    },
    # part-1 filenames (every photo with people/dog so both face crops and photo_focus keep heads in frame)
    '01-sintra-garden-planting': {
        'grandma': (30, 32, 23),
        'lia': (47, 40, 17),
        'dog': (75, 73, 24),
    },
    '02-sintra-garden-lunch': {
        'grandma': (20, 34, 19),
        'mum': (37, 30, 17),
        'dad': (66, 28, 18),
        'lia': (84, 48, 17),
        'dog': (76, 69, 23),
    },
    '03-sintra-lemons-vertical': {
        'grandpa': (77, 20, 22),
        'lia': (20, 49, 17),
    },
    '04-chamonix-sledge': {
        'dad': (54, 22, 15),
        'lia': (33, 54, 14),
        'dog': (69, 64, 17),
    },
    '05-chamonix-snow-imperfect': {
        'dad': (52, 12, 16),
        'lia': (36, 46, 15),
    },
    '06-chamonix-snowball-vertical': {
        'lia': (28, 25, 16),
        'dog': (78, 49, 25),
    },
    '07-christmas-baking': {
        'grandma': (31, 21, 18),
        'lia': (54, 31, 16),
        'dog': (80, 59, 20),
    },
    '08-christmas-tree-vertical': {
        'lia': (38, 16, 16),
        'mum': (68, 26, 10),
        'dad': (79, 25, 10),
        'grandma': (93, 28, 11),
        'grandpa': (80, 52, 22),
        'dog': (28, 76, 24),
    },
    '09-christmas-eve-dinner': {
        'lia': (14, 25, 14),
        'mum': (30, 20, 13),
        'grandpa': (44, 18, 14),
        'grandma': (65, 22, 14),
        'dad': (81, 22, 16),
        'dog': (11, 88, 20),
    },
    '10-christmas-presents-a': {
        'mum': (35, 12, 13),
        'grandma': (52, 15, 14),
        'grandpa': (68, 13, 14),
        'lia': (40, 44, 14),
        'dog': (68, 70, 20),
    },
    '11-christmas-presents-b': {
        'mum': (35, 12, 13),
        'grandma': (52, 15, 14),
        'grandpa': (68, 13, 14),
        'lia': (40, 44, 14),
        'dog': (68, 70, 20),
    },
    '12-christmas-grandpa-dog': {
        'grandpa': (30, 16, 18),
        'dog': (46, 84, 24),
    },
    '14-cascais-arrival': {
        'dad': (35, 14, 15),
        'mum': (70, 25, 13),
        'lia': (53, 56, 13),
        'dog': (70, 86, 18),
    },
    '15-cascais-beach': {
        'lia': (49, 40, 17),
        'mum': (31, 18, 13),
        'dog': (73, 73, 22),
    },
    '16-cascais-beach-dup': {
        'lia': (52, 39, 17),
        'mum': (29, 16, 13),
        'dog': (79, 77, 22),
    },
    '17-cascais-lunch': {
        'lia': (17, 35, 14),
        'mum': (28, 19, 16),
        'dad': (47, 16, 16),
        'grandma': (70, 20, 17),
        'grandpa': (87, 19, 19),
        'dog': (60, 88, 20),
    },
    '18-cascais-dog-water': {
        'grandma': (33, 20, 11),
        'lia': (59, 33, 12),
        'dog': (18, 69, 16),
    },
    '19-cascais-sunset': {
        'lia': (15, 27, 8),
        'grandma': (26, 21, 7),
        'mum': (54, 34, 18),
        'dad': (76, 26, 20),
        'dog': (36, 44, 9),
    },
    '20-cascais-breakfast': {
        'lia': (26, 39, 18),
        'grandma': (67, 24, 21),
        'dog': (46, 56, 20),
    },
    '21-cascais-group': {
        'mum': (26, 16, 14),
        'dad': (41, 12, 15),
        'grandma': (59, 20, 15),
        'grandpa': (76, 16, 16),
        'lia': (45, 59, 14),
        'dog': (56, 77, 17),
    },
    '22-cascais-icecream': {
        'lia': (27, 38, 17),
        'grandpa': (68, 14, 18),
        'dog': (58, 76, 24),
    },
    '24-cascais-dog-alone-vertical': {
        'dog': (52, 62, 34),
    },
    '26-birthday-cake-family': {
        'mum': (23, 26, 16),
        'dad': (41, 18, 17),
        'grandma': (61, 24, 16),
        'grandpa': (81, 19, 19),
        'lia': (47, 52, 16),
        'dog': (74, 73, 24),
    },
    '27-birthday-blowing-candles': {
        'lia': (47, 32, 34),
    },
    '28-birthday-grandpa-garland': {
        'grandpa': (65, 28, 24),
    },
    '29-birthday-dog-hat-vertical': {
        'dog': (52, 38, 32),
    },
    '30-home-homework-kitchen': {
        'dad': (36, 12, 16),
        'lia': (62, 50, 20),
    },
    '31-home-rain-walk-dog': {
        'lia': (38, 11, 16),
        'dog': (76, 59, 22),
    },
    '32-home-sofa-reading': {
        'mum': (44, 31, 19),
        'lia': (56, 45, 17),
    },
    '33-home-drawing-dog-sleeping': {
        'lia': (44, 28, 20),
        'dog': (87, 60, 26),
    },
}


def compute_focus_point(stem: str, faces_override: dict[str, tuple[float, float, float]] | None = None) -> tuple[float, float] | None:
    """Return normalized (x, y) focus point for `photo_focus` from face boxes (biasing y upward so heads stay uncut)."""
    boxes = dict(KNOWN_FACE_BOXES.get(stem, {}))
    if faces_override:
        boxes.update(faces_override)
    if not boxes:
        return None
    humans = [b for k, b in boxes.items() if k != 'dog']
    chosen = humans or list(boxes.values())
    norm = []
    for cx, cy, sz in chosen:
        if cx > 1 or cy > 1 or sz > 1:
            cx, cy, sz = cx / 100.0, cy / 100.0, sz / 100.0
        norm.append((cx, cy, sz))
    xs = [p[0] for p in norm]
    ys = [p[1] for p in norm]
    # Keep the highest face (head + forehead) inside wide header crops while centering horizontally on the group.
    fx = sum(xs) / len(xs)
    min_y = min(ys)
    avg_y = sum(ys) / len(ys)
    fy = min(avg_y, min_y * 0.65 + avg_y * 0.35)
    fx = max(0.05, min(0.95, round(fx, 2)))
    fy = max(0.05, min(0.95, round(fy, 2)))
    return (fx, fy)


def _collect_photos(years_clean: dict, photo_meta: dict[str, dict] | None = None) -> list[dict]:
    """Return all exported non-video photos in deterministic newest-first order."""
    meta = photo_meta or {}
    photos: list[dict] = []
    for yr in sorted(years_clean.keys(), reverse=True):
        events = sorted(
            years_clean[yr].get('events', []),
            key=lambda e: (str(e.get('start') or ''), str(e.get('title') or '')),
            reverse=True,
        )
        for ev in events:
            if ev.get('deleted'):
                continue
            ev_title = ev.get('title') or ''
            ev_place = ev.get('place') or ''
            for p in sorted(ev.get('photos', []), key=lambda x: str(x.get('id') or '')):
                if p.get('media') == 'video':
                    continue
                thumb = p.get('thumb') or ''
                full = p.get('src') or p.get('preview') or thumb
                if not thumb:
                    continue
                pid = str(p.get('id') or '')
                pinfo = meta.get(pid) or {}
                stem = str(pinfo.get('stem') or '')
                boxes = dict(KNOWN_FACE_BOXES.get(stem, {}))
                boxes.update(pinfo.get('faces') or {})
                photos.append({
                    'id': pid,
                    'stem': stem,
                    'faces': boxes,
                    'date': str(p.get('date') or ev.get('start') or '2026-06-13'),
                    'datePrecision': p.get('datePrecision') or ev.get('datePrecision') or 'day',
                    'place': ev_place or p.get('place') or '',
                    'eventTitle': ev_title,
                    'thumb': thumb,
                    'full': full,
                    'people': [str(x).lower() for x in (p.get('people') or [])],
                })
    return photos


def _member_tokens(member: dict) -> set[str]:
    tokens = {str(member.get('id') or '').lower()}
    for v in (member.get('name') or {}).values():
        if v:
            tokens.add(str(v).strip().lower())
    for a in (member.get('aliases') or []):
        if a:
            tokens.add(str(a).strip().lower())
    return {t for t in tokens if t}


def _photos_for_member(photos: list[dict], member: dict, fallback_offset: int) -> list[dict]:
    """Return photos featuring `member`, preferring crisp photos with known large face boxes."""
    mid = str(member.get('id') or '').lower()
    tokens = _member_tokens(member)
    matched = [p for p in photos if tokens & set(p['people'])]
    if not matched:
        if not photos:
            return []
        rotated = photos[fallback_offset % len(photos):] + photos[:fallback_offset % len(photos)]
        return rotated[: min(3, len(rotated))]
    # Prefer photos that have a clear single-face box and are not marked imperfect/dup.
    def rank(p: dict) -> tuple:
        stem = p.get('stem') or ''
        bad = 1 if ('imperfect' in stem or 'dup' in stem) else 0
        box = (p.get('faces') or {}).get(mid)
        has_box = 0 if box else 1
        # Prefer larger face size, with Lia's beach photo first when present.
        beach_boost = 0 if (mid == 'lia' and ('01-cascais-beach' in stem or '15-cascais-beach' in stem)) else 1
        face_sz = -(box[2] if box else 0.0)
        return (bad, has_box, beach_boost, face_sz, p['id'])
    return sorted(matched, key=rank)


def _cut_face_crop(
    photo: dict,
    member_id: str,
    face_id: str,
    media_dir: Path | None,
) -> str:
    """Cut a single-face 256x256 square JPEG crop into `media/face-<face_id>.jpg` and return its relative URL."""
    if media_dir is None:
        return photo['thumb']
    full_rel = (photo.get('full') or '').lstrip('./')
    src_path = media_dir.parent / full_rel if full_rel else None
    if not src_path or not src_path.is_file():
        return photo['thumb']

    box = (photo.get('faces') or {}).get(member_id.lower())
    with Image.open(src_path) as im:
        im = im.convert('RGB')
        w, h = im.size
        if box:
            cx, cy, sz = box
            if cx > 1 or cy > 1 or sz > 1:
                cx, cy, sz = cx / 100.0, cy / 100.0, sz / 100.0
            side = max(96, int(round(sz * w * 1.45)))
            side = min(side, w, h)
            x0 = int(round(cx * w - side / 2))
            y0 = int(round(cy * h - side / 2))
            x0 = max(0, min(w - side, x0))
            y0 = max(0, min(h - side, y0))
        else:
            # Fallback for drawn demo photos: upper-center square crop around the figure's head.
            side = min(w, h, max(160, int(min(w, h) * 0.55)))
            x0 = max(0, (w - side) // 2)
            y0 = max(0, int(h * 0.14))
            y0 = min(y0, h - side)
        crop = im.crop((x0, y0, x0 + side, y0 + side)).resize((CROP_SIZE, CROP_SIZE), Image.Resampling.LANCZOS)
        out_name = f'face-{face_id}.jpg'
        crop.save(media_dir / out_name, 'JPEG', quality=86)
        return f'./media/{out_name}'


def _photo_entry(photo: dict, face_id: str, crop_url: str, *, can_remove: bool = True, own: bool = False) -> dict:
    return {
        'photo': photo['id'],
        'face': face_id,
        'date': photo['date'],
        'datePrecision': photo['datePrecision'],
        'place': photo['place'],
        'eventTitle': photo['eventTitle'],
        'thumb': photo['thumb'],
        'crop': crop_url,
        'full': photo['full'],
        'canRemove': can_remove,
        'own': own,
    }


def build_demo_recognition(
    years_clean: dict,
    members: list[dict],
    *,
    waiting_held_count: int = 0,
    total_photos: int = 0,
    photo_meta: dict[str, dict] | None = None,
    media_dir: Path | None = None,
) -> dict:
    """Create deterministic invented Recognition, Auto-name, Pets, and Training data with single-face crops."""
    photos = _collect_photos(years_clean, photo_meta)
    n_photos = max(total_photos, len(photos))
    humans = [m for m in members if m.get('kind') != 'pet']
    pets = [m for m in members if m.get('kind') == 'pet']

    face_seq = 0
    face_media: dict[str, dict] = {}

    def alloc_face(photo: dict, member_id: str) -> tuple[str, str]:
        nonlocal face_seq
        face_seq += 1
        fid = f'demo-f{face_seq:02d}'
        crop_url = _cut_face_crop(photo, member_id, fid, media_dir)
        face_media[fid] = {
            'crop': crop_url,
            'picture': photo['full'],
            'photo': photo['id'],
            'member': member_id,
            'date': photo['date'],
            'datePrecision': photo['datePrecision'],
            'place': photo['place'],
            'eventTitle': photo['eventTitle'],
        }
        return fid, crop_url

    result_pages: dict[str, dict[str, list[dict]]] = {}
    rec_people_members: list[dict] = []
    waiting_cards: list[dict] = []
    done_cards: list[dict] = []
    auto_name_people: list[dict] = []
    own_added_photos: list[dict] = []
    examples_count: dict[str, int] = {}

    for idx, m in enumerate(humans):
        mid = m['id']
        m_photos = _photos_for_member(photos, m, idx)
        if not m_photos:
            continue

        confirmed_list: list[dict] = []
        found_list: list[dict] = []
        waiting_list: list[dict] = []
        tagged_list: list[dict] = []

        # Pick the clearest large-face photo FIRST for the "Is this <Name>?" waiting card!
        if idx < 3:
            wp = m_photos[0]
            wfid, wcrop = alloc_face(wp, mid)
            waiting_list.append(_photo_entry(wp, wfid, wcrop, can_remove=True, own=False))
            waiting_cards.append({
                'member': mid,
                'learned': True,
                'faces': [{
                    'id': wfid,
                    'photo': wp['id'],
                    'date': wp['date'],
                    'datePrecision': wp['datePrecision'],
                    'place': wp['place'],
                    'event': wp['eventTitle'],
                    'assigned': [],
                }],
            })

        # Confirmed photos (up to 2).
        for p in m_photos[:2]:
            fid, crop_url = alloc_face(p, mid)
            confirmed_list.append(_photo_entry(p, fid, crop_url, can_remove=True, own=False))
            done_cards.append({
                'member': mid,
                'learned': False,
                'faces': [{
                    'id': fid,
                    'photo': p['id'],
                    'date': p['date'],
                    'datePrecision': p['datePrecision'],
                    'place': p['place'],
                    'event': p['eventTitle'],
                    'assigned': [mid],
                }],
            })

        # "Found by the album" items with one-click undo ("This isn't <Name>").
        auto_enabled = idx != 2  # Lia, Mum, Grandma have automatic naming active; Dad has suggestions to check.
        found_sources = m_photos[1:3] if len(m_photos) >= 3 else m_photos[: min(2, len(m_photos))]
        if idx >= 2:
            found_sources = found_sources[:1]
        for f_idx, p in enumerate(found_sources):
            fid, crop_url = alloc_face(p, mid)
            is_own = idx < 2 and f_idx == 0
            entry = _photo_entry(p, fid, crop_url, can_remove=True, own=is_own)
            found_list.append(entry)
            if is_own and not any(x['photo'] == p['id'] for x in own_added_photos):
                own_added_photos.append({
                    'photo': p['id'],
                    'date': p['date'],
                    'datePrecision': p['datePrecision'],
                    'place': p['place'],
                    'eventTitle': p['eventTitle'],
                    'thumb': p['thumb'],
                    'full': p['full'],
                    'names': [mid] + ([humans[1]['id']] if idx == 0 and len(humans) > 1 else []),
                    'canReturn': True,
                })

        # Library tags from exported photos.
        for p in m_photos[:3]:
            tagged_list.append({
                'photo': p['id'],
                'face': None,
                'date': p['date'],
                'datePrecision': p['datePrecision'],
                'place': p['place'],
                'eventTitle': p['eventTitle'],
                'thumb': p['thumb'],
                'crop': p['thumb'],
                'full': p['full'],
                'canRemove': False,
                'fixIn': 'library',
            })

        result_pages[mid] = {
            'confirmed': confirmed_list,
            'found': found_list,
            'waiting': waiting_list,
            'tagged': tagged_list,
        }
        examples_count[mid] = len(confirmed_list) + len(found_list)

        # Give EVERY family member enough invented examples (remaining >= 108, library: 'passed')
        # so nobody displays "More examples needed · N".
        pool_size = 118 - idx * 3
        audit_obj = (
            {
                'state': 'passed', 'enabled': True, 'checked': 100, 'required': 100,
                'planned': 100, 'candidates': pool_size, 'errors': 0, 'bound': 0.008,
                'target': 0.01, 'remaining': pool_size, 'minimum': 100, 'library': 'passed',
            }
            if auto_enabled else
            {
                'state': 'needed', 'enabled': False, 'checked': 0,
                'required': 100, 'planned': 0, 'candidates': pool_size, 'errors': None,
                'remaining': pool_size, 'minimum': 100, 'library': 'passed',
            }
        )
        rec_people_members.append({
            'id': mid,
            'name': m.get('name', {'en': mid}),
            'group': m.get('group') or 'family',
            'confirmed': len(confirmed_list),
            'found': len(found_list),
            'waiting': len(waiting_list),
            'tagged': len(tagged_list),
            'checked': True,
            'needed': 0,
            'paused': False,
            'audit': audit_obj,
        })

        if found_list:
            auto_name_people.append({
                'member': mid,
                'name': (m.get('name') or {}).get('en') or mid,
                'enabled': auto_enabled,
                'paused': False,
                'canTurnOn': auto_enabled,
                'controls': 0,
                'total': len(found_list),
                'added': sum(1 for x in own_added_photos if mid in x.get('names', [])),
                'birthday': bool(m.get('birthday')),
                'nextOffset': None,
                'audit': audit_obj,
                'library': {
                    'state': 'passed',
                    'allowed': auto_enabled,
                    'exam': {'checked': 160, 'others': 620, 'otherPeople': 3, 'enough': True},
                },
                'recent': [
                    {
                        'face': item['face'],
                        'photo': item['photo'],
                        'date': item['date'],
                        'datePrecision': item['datePrecision'],
                        'place': item['place'],
                        'eventTitle': item['eventTitle'],
                    }
                    for item in found_list
                ],
            })

    # Pet recognition results (Dog).
    rec_pets_members: list[dict] = []
    pets_map: dict[str, dict] = {}
    pet_list: list[dict] = []
    for p_idx, pet in enumerate(pets):
        pid = pet['id']
        pet_photos = _photos_for_member(photos, pet, p_idx)
        p_confirmed = []
        for p in pet_photos[:2]:
            fid, crop_url = alloc_face(p, pid)
            p_confirmed.append(_photo_entry(p, fid, crop_url, can_remove=True, own=False))
        p_found = []
        for p in pet_photos[2:3]:
            fid, crop_url = alloc_face(p, pid)
            p_found.append(_photo_entry(p, fid, crop_url, can_remove=True, own=False))
        p_tagged = [
            {
                'photo': p['id'], 'face': None, 'date': p['date'], 'datePrecision': p['datePrecision'],
                'place': p['place'], 'eventTitle': p['eventTitle'],
                'thumb': p['thumb'], 'crop': p['thumb'], 'full': p['full'],
                'canRemove': False, 'fixIn': 'library',
            }
            for p in pet_photos[:3]
        ]
        result_pages[pid] = {
            'confirmed': p_confirmed, 'found': p_found, 'waiting': [], 'tagged': p_tagged,
        }
        rec_pets_members.append({
            'id': pid,
            'name': pet.get('name', {'en': pid}),
            'group': 'pets',
            'confirmed': len(p_confirmed),
            'found': len(p_found),
            'waiting': 0,
            'tagged': len(p_tagged),
            'checked': True,
            'needed': 0,
            'paused': False,
        })
        pets_map[pid] = {'name': pet.get('name', {'en': pid}), 'examples': len(p_confirmed) + len(p_found)}
        pet_list.append({'id': pid, 'name': pet.get('name', {'en': pid})})

    by_member: dict[str, int] = {m['id']: 0 for m in humans}
    by_member[''] = 0
    for card in waiting_cards:
        mid = card.get('member') or ''
        by_member[mid] = by_member.get(mid, 0) + 1

    groups = [
        {
            'offset': i,
            'face': card['faces'][0]['id'],
            'member': card['member'],
            'count': len(card['faces']),
            'events': 1,
        }
        for i, card in enumerate(waiting_cards)
    ]

    people_initial = {
        'available': True,
        'revision': 'demo-people-1',
        'view': 'guided',
        'person': '',
        'offset': 0,
        'total': len(waiting_cards),
        'refreshing': False,
        'waitingIndex': 0,
        'canVerify': False,
        'undo': None,
        'examples': examples_count,
        'pets': pets_map,
        'counts': {
            'guided': len(waiting_cards),
            'people': len(waiting_cards),
            'done': len(done_cards),
            'later': 0,
        },
        'byMember': by_member,
        'directory': {'@named': len(waiting_cards), '@unknown': 0, '@later': 0},
        'guided': {
            'number': 1, 'prior': 0, 'normal': 3, 'max': 5,
            'used': 0, 'size': max(1, len(waiting_cards)),
            'more': False, 'ready': len(waiting_cards) == 0,
            'why': 'missing', 'newNames': 0, 'events': 0,
        },
        'groups': groups,
        'card': waiting_cards[0] if waiting_cards else None,
    }

    recognition_people = {
        'revision': 'demo-rec-1',
        'scan': {'state': 'done', 'job': 'demo-scan-1', 'done': n_photos, 'total': n_photos, 'finished': True},
        'members': rec_people_members,
        'folds': {
            'open': {'groups': len(waiting_cards), 'faces': len(waiting_cards)},
            'later': {'groups': 0, 'faces': 0},
            'notFamily': {'groups': 0, 'faces': 0},
        },
    }

    recognition_pets = {
        'revision': 'demo-pet-rec-1',
        'scan': {'state': 'done', 'job': 'demo-pet-scan-1', 'done': n_photos, 'total': n_photos, 'finished': True},
        'members': rec_pets_members,
        'folds': {'open': {'groups': 0, 'photos': 0}, 'later': {'groups': 0, 'photos': 0}, 'notOurs': {'groups': 0, 'photos': 0}},
    }

    pets_panel = {
        'revision': 'demo-pets-1',
        'photos': {},
        'pets': pet_list,
        'unavailable': {},
        'imports': [],
        'groups': [],
        'skipped': [],
        'strangers': [],
        'assigned': [],
    }

    auto_name = {'revision': 1, 'recovery': None, 'people': auto_name_people}
    own_adds = {
        'photos': own_added_photos,
        'total': len(own_added_photos),
        'offset': 0,
        'limit': 24,
        'news': [],
        'started': True,
    }

    training = {
        'jobs': {
            'ready': n_photos,
            'waiting': waiting_held_count,
            'background': 0,
            'failed': 0,
            'blocked': 0,
            'failedJobs': 0,
            'fileErrors': 0,
            'revision': 1,
        },
        'modules': [
            {
                'module': 'faces', 'rounds': 3, 'answers': 28, 'pending': 0,
                'running': False, 'revision': 1, 'startingParameters': True,
                'readerState': 'done', 'readerConfigured': True,
                'audit': {'state': 'passed', 'enabled': True, 'checked': 100, 'planned': 100, 'candidates': 118, 'errors': 0, 'bound': 0.008, 'target': 0.01},
            },
            {
                'module': 'documents', 'rounds': 2, 'answers': 18, 'pending': 0,
                'running': False, 'revision': 1, 'startingParameters': True,
                'hiddenCount': 0, 'readerState': 'done', 'ocr': True,
                'audit': {'state': 'passed', 'enabled': True, 'checked': 60, 'planned': 60, 'candidates': 60, 'errors': 0, 'bound': 0.01, 'target': 0.02},
            },
            {
                'module': 'nudity', 'rounds': 1, 'answers': 10, 'pending': 0,
                'running': False, 'revision': 1, 'startingParameters': True,
                'hiddenCount': 0, 'readerState': 'done', 'enabled': True,
                'audit': {'state': 'none', 'checked': 0, 'planned': 0, 'candidates': 0, 'errors': None},
            },
            {
                'module': 'series', 'rounds': 2, 'answers': 14, 'pending': 0,
                'running': False, 'revision': 1, 'startingParameters': True, 'fallback': False,
                'audit': {'state': 'passed', 'checked': 24, 'planned': 24, 'candidates': 24, 'errors': 0, 'bound': 0.01, 'target': 0.02},
            },
            {
                'module': 'covers', 'rounds': 1, 'answers': 6, 'pending': 0,
                'running': False, 'revision': 1, 'questions': False, 'startingParameters': True,
                'audit': {'state': 'none', 'checked': 6, 'planned': 6, 'candidates': 6, 'errors': None},
            },
        ],
    }

    training_runs = {
        'faces': {'revision': 1, 'versions': [1], 'runs': [{'id': 1, 'version': 1, 'state': 'done', 'report': {'named': sum(m['found'] for m in rec_people_members), 'unchanged': max(0, n_photos - 2)}}]},
        'documents': {'revision': 1, 'versions': [1], 'runs': [{'id': 1, 'version': 1, 'state': 'done', 'report': {'hidden': 0, 'unchanged': n_photos}}]},
        'nudity': {'revision': 1, 'versions': [1], 'runs': []},
        'series': {'revision': 1, 'versions': [1], 'runs': [{'id': 1, 'version': 1, 'state': 'done', 'report': {'collapsed': 1, 'unchanged': max(0, n_photos - 2)}}]},
        'covers': {'revision': 1, 'versions': [1], 'runs': [{'id': 1, 'version': 1, 'state': 'done', 'report': {'changed': 1, 'unchanged': 2}}]},
    }

    return {
        'people': people_initial,
        'recognition_people': recognition_people,
        'recognition_pets': recognition_pets,
        'pets': pets_panel,
        'auto_name': auto_name,
        'own_adds': own_adds,
        'training': training,
        'recognition_data': {
            'faceMedia': face_media,
            'pages': result_pages,
            'waitingQueue': waiting_cards,
            'doneQueue': done_cards,
            'laterQueue': [],
            'trainingRuns': training_runs,
        },
        'waiting_people_count': len(waiting_cards),
    }
