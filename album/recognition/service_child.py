"""Entrypoint used only by the album service. The parent keeps stdin open."""
import os
from pathlib import Path
import runpy
import sys
import threading
import time


def watch_parent():
    # A blocking read holds the Windows stdin descriptor lock while Python
    # shuts down. The service keeps its writer open until this process exits.
    os.set_blocking(0, False)

    def monitor():
        while True:
            try:
                if not os.read(0, 1):
                    break
            except BlockingIOError:
                time.sleep(.1)
            except OSError:
                break
        os._exit(74)

    threading.Thread(target=monitor, daemon=True).start()


if __name__ == '__main__':
    task = sys.argv.pop(1)
    if task not in ('read', 'plan', 'video_tracks', 'video_match', 'look'):
        raise SystemExit(2)
    if task != 'look':  # it reads its pictures from stdin, and ends when they do
        watch_parent()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if task == 'read':
        sys.argv.append('--partial')
    runpy.run_module('recognition.' + task, run_name='__main__')
