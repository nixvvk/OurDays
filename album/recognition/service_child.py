"""Entrypoint used only by the album service. The parent keeps stdin open."""
import os
from pathlib import Path
import runpy
import sys
import threading


def watch_parent():
    def monitor():
        try:
            while os.read(0, 1):
                pass
        finally:
            os._exit(74)
    threading.Thread(target=monitor, daemon=True).start()


if __name__ == '__main__':
    watch_parent()
    task = sys.argv.pop(1)
    if task not in ('read', 'plan'):
        raise SystemExit(2)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if task == 'read':
        sys.argv.append('--partial')
    runpy.run_module('recognition.' + task, run_name='__main__')
