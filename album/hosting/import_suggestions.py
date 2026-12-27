"""One private, temporary list per running album. Never write it into a backup."""
import secrets
import threading
import time


class Suggestions:
    lifetime = 7 * 86400

    def __init__(self, admin):
        self.admin = admin
        self.pending = None
        self.deadline = 0
        self.timer = None

    def expire(self):
        with self.admin.people.lock:
            self.timer = None
            if self.pending is None:
                return
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                self.pending = None
            else:
                self.timer = threading.Timer(remaining, self.expire)
                self.timer.daemon = True
                self.timer.start()

    def combined(self, entries):
        if not isinstance(entries, list) or not 1 <= len(entries) <= 40:
            raise ValueError('Invalid list')
        live = self.admin.store.site_settings()
        source = live['site']['sourceLanguage']
        members = list(live['members'])
        for item in entries:
            if not isinstance(item, dict) or set(item) != {'name', 'kind', 'group'}:
                raise ValueError('Invalid entry')
            name, kind, group = item['name'], item['kind'], item['group']
            if not isinstance(name, str) or not name.strip() or len(name) > 40:
                raise ValueError('Invalid name')
            if (kind, group) not in (('person', 'family'), ('person', 'relatives'), ('pet', 'pets')):
                raise ValueError('Invalid group')
            members.append(dict(id='member-' + secrets.token_hex(10), name={source: name}, kind=kind, group=group))
        return members

    def offer(self, entries, scope):
        with self.admin.people.lock:
            self.admin.validate_members(self.combined(entries))
            self.pending = (scope, {'id': secrets.token_hex(16), 'entries': entries})
            self.deadline = time.monotonic() + self.lifetime
            if self.timer is None:
                self.expire()
        return {'ok': True}

    def current(self, scope):
        with self.admin.people.lock:
            if self.pending and (self.deadline <= time.monotonic() or self.pending[0] != scope):
                self.pending = None
            return self.pending[1] if self.pending else None

    def accept(self, body, scope):
        with self.admin.people.lock:
            current = self.current(scope)
            if not current or body.get('id') != current['id']:
                raise FileExistsError('Refresh the list')
            entries = body.get('entries')
            if entries != []:
                if not isinstance(body.get('revision'), str):
                    raise ValueError('Missing family revision')
                self.admin.save_members(self.combined(entries), body['revision'])
            self.pending = None
            return {'ok': True}
