"""What is a still photo. An event holds photos and videos in one list, and a video looks like a photo there: `src` is its
poster. Whatever reads faces, compares pictures, turns, prints or downloads asks here first."""


def is_still(item):
    return item.get('media') != 'video'


def stills(items):
    return [item for item in items if is_still(item)]


def cover(chosen, items):
    """The cover of an event that shows `items`, not empty: the chosen one while it is there. A video only when the event
    has no photo."""
    photos = stills(items) or items
    return chosen if any(item['id'] == chosen for item in photos) else photos[0]['id']
