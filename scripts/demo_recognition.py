"""Build deterministic invented Recognition & Training snapshots from exported demo photos.

Kept in its own module so `scripts/export-demo.py` stays comfortably below the repository line limit.
Every face item points to real exported demo photos (`./media/p00X-thumb.jpg`, `./media/p00X-full.jpg`)
and uses only the exported demo family members (character-sheet names).
"""
from __future__ import annotations

FIXED_STAMP = '2026-12-26T12:00:00Z'


def _collect_photos(years_clean: dict) -> list[dict]:
    """Return all exported non-video photos in deterministic newest-first order."""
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
                photos.append({
                    'id': str(p.get('id') or ''),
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
    """Return photos featuring `member`, falling back deterministically if a short set has few photos."""
    tokens = _member_tokens(member)
    matched = [p for p in photos if tokens & set(p['people'])]
    if matched:
        return matched
    if not photos:
        return []
    rotated = photos[fallback_offset % len(photos):] + photos[:fallback_offset % len(photos)]
    return rotated[: min(3, len(rotated))]


def _photo_entry(photo: dict, face_id: str, *, can_remove: bool = True, own: bool = False) -> dict:
    return {
        'photo': photo['id'],
        'face': face_id,
        'date': photo['date'],
        'datePrecision': photo['datePrecision'],
        'place': photo['place'],
        'eventTitle': photo['eventTitle'],
        'thumb': photo['thumb'],
        'crop': photo['thumb'],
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
) -> dict:
    """Create deterministic invented Recognition, Auto-name, Pets, and Training data."""
    photos = _collect_photos(years_clean)
    n_photos = max(total_photos, len(photos))
    humans = [m for m in members if m.get('kind') != 'pet']
    pets = [m for m in members if m.get('kind') == 'pet']

    face_seq = 0
    face_media: dict[str, dict] = {}

    def alloc_face(photo: dict, member_id: str) -> str:
        nonlocal face_seq
        face_seq += 1
        fid = f'demo-f{face_seq:02d}'
        face_media[fid] = {
            'crop': photo['thumb'],
            'picture': photo['full'],
            'photo': photo['id'],
            'member': member_id,
            'date': photo['date'],
            'datePrecision': photo['datePrecision'],
            'place': photo['place'],
            'eventTitle': photo['eventTitle'],
        }
        return fid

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

        # Distribute exported photos across Confirmed, Found by the album, Waiting for yes, and Tagged.
        confirmed_list: list[dict] = []
        found_list: list[dict] = []
        waiting_list: list[dict] = []
        tagged_list: list[dict] = []

        # Pick up to 2 confirmed photos for each member.
        for p in m_photos[:2]:
            fid = alloc_face(p, mid)
            confirmed_list.append(_photo_entry(p, fid, can_remove=True, own=False))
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

        # First 3 members (Lia, Mum, Dad) get "Found by the album" items with one-click undo.
        auto_enabled = idx < 2
        found_sources = m_photos[1:3] if len(m_photos) >= 3 else m_photos[: min(2, len(m_photos))]
        if idx >= 2:
            found_sources = found_sources[:1]
        for f_idx, p in enumerate(found_sources):
            fid = alloc_face(p, mid)
            is_own = auto_enabled and f_idx == 0
            entry = _photo_entry(p, fid, can_remove=True, own=is_own)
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

        # Create 3 faces waiting for a yes/no across the first 3 members (Lia, Mum, Dad).
        if idx < 3:
            wp = m_photos[-1]
            wfid = alloc_face(wp, mid)
            waiting_list.append(_photo_entry(wp, wfid, can_remove=True, own=False))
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

        # Library tags from the same exported photos.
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

        audit_obj = (
            {
                'state': 'passed', 'enabled': True, 'checked': 100, 'required': 100,
                'planned': 100, 'candidates': 118, 'errors': 0, 'bound': 0.008,
                'target': 0.01, 'remaining': 118, 'minimum': 100, 'library': 'passed',
            }
            if auto_enabled else
            {
                'state': 'needed' if waiting_list else 'none', 'enabled': False, 'checked': 0,
                'required': 100, 'planned': 0, 'candidates': 24, 'errors': None,
                'remaining': 24, 'minimum': 100, 'library': 'none',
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
                    'state': 'passed' if auto_enabled else 'learning',
                    'allowed': auto_enabled,
                    'exam': {'checked': 160 if auto_enabled else 42, 'others': 620 if auto_enabled else 180, 'otherPeople': 3, 'enough': auto_enabled},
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

    # Pet recognition results (e.g. Dog).
    rec_pets_members: list[dict] = []
    pets_map: dict[str, dict] = {}
    pet_list: list[dict] = []
    for p_idx, pet in enumerate(pets):
        pid = pet['id']
        pet_photos = _photos_for_member(photos, pet, p_idx)
        p_confirmed = [_photo_entry(p, alloc_face(p, pid), can_remove=True, own=False) for p in pet_photos[:2]]
        p_found = [_photo_entry(p, alloc_face(p, pid), can_remove=True, own=False) for p in pet_photos[2:3]]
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

    auto_name = {
        'revision': 1,
        'recovery': None,
        'people': auto_name_people,
    }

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
