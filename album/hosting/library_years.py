"""The list of years with their numbers, for the home page and Overview: photos, events, trips, places and people."""
import copy


def library_catalog(uploads, hidden, family_fn, stills_mod, no_location):
    """Year list for the home page and Overview, including per-year and total trip counts."""
    events = uploads.events()
    groups = {}
    if getattr(uploads, 'edits_store', None):
        uploads.edits_store.confirmed_names(events)
    for e in events:
        groups.setdefault(e['start'][:4] or 'unknown', []).append(e)
    m = copy.deepcopy(uploads.manifest)
    m['years'] = []
    for year, es in sorted(groups.items(), key=lambda pair: '' if pair[0] == 'unknown' else pair[0], reverse=True):
        facets, films, places = {}, {}, {}
        count = event_count = trip_count = 0
        for e in es:
            hidden_here = set(e.get('hiddenPhotos', [])) | hidden
            visible = [] if e.get('deleted') else [p for p in e['photos'] if p['id'] not in hidden_here]
            if visible:
                event_count += 1
                if e.get('kind') == 'trip':
                    trip_count += 1
            for p in visible:
                place = p.get('country') or no_location
                key = ','.join(family_fn(p)) or (':pet' if p.get('pet') is True else '')
                places[place] = places.get(place, 0) + 1
                grp = facets.setdefault(place, {})
                grp[key] = grp.get(key, 0) + 1
                count += 1
                if not stills_mod.is_still(p):
                    fgrp = films.setdefault(place, {})
                    fgrp[key] = fgrp.get(key, 0) + 1
        m['years'].append({
            'year': year,
            'url': '/api/library/year/' + year,
            'photos': count,
            'events': event_count,
            'trips': trip_count,
            'facets': facets,
            'places': places,
            **({'videoFacets': films} if films else {}),
        })
    m.update(
        totalPhotos=sum(y['photos'] for y in m['years']),
        totalEvents=sum(y['events'] for y in m['years']),
        totalTrips=sum(y['trips'] for y in m['years']),
        uploads=True,
    )
    return m
