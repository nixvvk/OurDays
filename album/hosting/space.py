"""How much room the album takes, by kind, and whether its disk is nearly full. For "Is everything ready?" in Admin.

Adding up the files can take a while on a slow disk. So it is done beside the requests, at most once an hour, and a page
shows the last result. Only sizes are read, never the files."""
import os
import shutil
import threading
import time
from pathlib import Path

EVERY = 3600
LOW = 20 * 10 ** 9      # warn below this much free space, or below a tenth of a smaller disk
VIDEO = ('.mov', '.mp4', '.m4v', '.part')      # `.part` is a video that is still arriving


def tree_bytes(folder, wanted=lambda name: True):
    """The size of the files below a folder. What disappears while it is read does not count."""
    total, open_folders = 0, [folder]
    while open_folders:
        try:
            with os.scandir(open_folders.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            open_folders.append(entry.path)
                        elif entry.is_file(follow_symlinks=False) and wanted(entry.name):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


class Space:
    def __init__(self, store):
        self.store, self.lock = store, threading.Lock()
        self.kinds, self.measured, self.thread = None, None, None

    def folders(self):
        """(folder of the uploads or None, folder of the first archive)"""
        uploads = getattr(self.store, 'uploads', None)
        return uploads and Path(uploads.root), Path(self.store.webroot) / 'media'

    def measure(self):
        uploads, archive = self.folders()
        kinds = {'photos': tree_bytes(archive), 'videos': 0, 'music': 0}
        if uploads:
            def video(name):
                return name.lower().endswith(VIDEO)
            for part in ('raw', 'originals'):
                kinds['videos'] += tree_bytes(uploads / part, video)
                kinds['photos'] += tree_bytes(uploads / part, lambda name: not video(name))
            kinds['photos'] += tree_bytes(uploads / 'images')
            kinds['videos'] += tree_bytes(uploads / 'video')
            kinds['music'] = tree_bytes(uploads / 'music')
        with self.lock:
            self.kinds, self.measured = kinds, time.monotonic()

    def refresh(self):
        """Start adding up when the last result is old. Never waits for it."""
        with self.lock:
            running = self.thread and self.thread.is_alive()
            if running or self.measured is not None and time.monotonic() - self.measured < EVERY:
                return
            self.thread = threading.Thread(target=self.measure, name='album-space', daemon=True)
            self.thread.start()

    def point(self):
        """(state, facts) for the readiness list."""
        uploads = getattr(self.store, 'uploads', None)
        needed = uploads.upload_room if uploads else 512 * 1024 ** 2
        try:
            disks = [shutil.disk_usage(p) for p in [Path(self.store.db).parent] + ([uploads.root] if uploads else [])]
        except OSError:
            return 'unknown', {}
        self.refresh()
        tightest = min(disks, key=lambda disk: disk.free)
        enough = all(disk.free >= max(needed, min(LOW, disk.total // 10)) for disk in disks)
        with self.lock:
            return 'done' if enough else 'needs', {'free': tightest.free, **(self.kinds or {})}
