"""Private photo confirmations. No session cookie or record of a view is saved to disk."""
import hashlib
import secrets
import threading
import time

WAIT = 1.0


def key_for(session, photo):
    return hashlib.sha256(session.encode()).digest(), photo


class Previews:
    def __init__(self):
        self.lock = threading.Condition()
        self.pending = {}
        self.viewed = {}

    def send(self, session, photo, write):
        """The client can finish reading before the sending thread gets to record success."""
        key = key_for(session, photo)
        with self.lock:
            sends = self.pending.setdefault(key, set())
            ticket = object()
            sends.add(ticket)
        complete = False
        try:
            complete = write() is True
        finally:
            with self.lock:
                sends.remove(ticket)
                # Forgetting a photo also invalidates any sends still in progress.
                if self.pending.get(key) is sends:
                    if not sends:
                        del self.pending[key]
                    if complete:
                        self.record(key)
                    self.lock.notify_all()

    def record(self, key):
        now = time.monotonic()
        if self.viewed.get(key, (0,))[0] > now:
            return
        if len(self.viewed) >= 2048:
            self.viewed = {k: v for k, v in self.viewed.items() if v[0] > now}
            if len(self.viewed) >= 2048:
                self.viewed.pop(next(iter(self.viewed)))
        self.viewed[key] = now + 3600, None

    def confirm(self, session, payload):
        photo = payload.get('photo')
        if not isinstance(photo, str) or payload.get('privacyChecked') is not True:
            raise ValueError('Invalid request')
        key = key_for(session, photo)
        with self.lock:
            self.lock.wait_for(lambda: key not in self.pending or self.viewed.get(key, (0,))[0] > time.monotonic(), WAIT)
            expires, proof = self.viewed.get(key, (0, None))
            if expires <= time.monotonic():
                raise ValueError('Open this photo again and confirm it is safe to share')
            proof = proof or secrets.token_hex(24)
            self.viewed[key] = expires, proof
            return {'confirmation': proof}

    def forget(self, photos):
        with self.lock:
            self.viewed = {k: v for k, v in self.viewed.items() if k[1] not in photos}
            self.pending = {k: v for k, v in self.pending.items() if k[1] not in photos}
            self.lock.notify_all()
