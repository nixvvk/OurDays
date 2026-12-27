"""Run the album's Python tests on several processor cores at once.

    python scripts/run-tests.py                          every suite of the album service
    python scripts/run-tests.py test_admin test_uploads  only these
    python scripts/run-tests.py --jobs 4                 at most four at a time

The same tests as `python -m unittest`, in small groups. The command counts them: it fails when a test that was found
did not run. A group that fails beside others runs once more alone, as it would without this command, and the output
says so. Standard library only."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ALBUM = Path(__file__).resolve().parents[1] / 'album'
<<<<<<< HEAD
SUITES = ['test_readers', 'test_setup_platform', 'test_python_version', 'test_shared_edits', 'test_admin', 'test_admin_cookies', 'test_admin_review', 'test_admin_training', 'test_private_limits', 'test_private_answers', 'test_kept_verification', 'test_admin_people', 'test_admin_naming', 'test_library_names', 'test_people_look', 'test_import_look', 'test_own_adds', 'test_tell_us', 'test_admin_held_dates', 'test_admin_held_names', 'test_admin_series', 'test_admin_stacks', 'test_admin_covers', 'test_admin_inbox', 'test_admin_pages', 'test_admin_highlights', 'test_admin_db', 'test_backup', 'test_space', 'test_backup_restore', 'test_restore', 'test_uploads', 'test_event_places', 'test_known', 'test_videos', 'test_video_copies', 'test_video_frames', 'test_video_review', 'test_video_cards', 'test_video_people', 'test_video_checks', 'test_video_matching', 'test_video_face_list', 'test_video_places', 'test_video_names', 'test_video_twins', 'test_video_progress', 'test_video_backup', 'test_time_limits', 'test_kept_files', 'test_stills', 'test_highlight_films', 'test_highlight_clips', 'test_downloads', 'test_import', 'test_local_album', 'test_on_this_day',
          'test_home_album', 'test_home_refs', 'test_short_home_events', 'test_photo_shoots', 'test_setup_code', 'test_sign_ins', 'test_apps_port', 'test_import_connect', 'test_import_history', 'test_https_client', 'test_old_videos', 'test_guessed_dates', 'test_config', 'test_container', 'test_export_demo']
=======
SUITES = ['test_readers', 'test_setup_platform', 'test_python_version', 'test_shared_edits', 'test_admin', 'test_admin_cookies', 'test_admin_review', 'test_admin_training', 'test_private_limits', 'test_private_answers', 'test_admin_people', 'test_admin_naming', 'test_library_names', 'test_people_look', 'test_import_look', 'test_own_adds', 'test_tell_us', 'test_admin_held_dates', 'test_admin_held_names', 'test_admin_series', 'test_admin_stacks', 'test_admin_covers', 'test_admin_inbox', 'test_admin_pages', 'test_admin_highlights', 'test_admin_db', 'test_backup', 'test_space', 'test_backup_restore', 'test_restore', 'test_uploads', 'test_event_places', 'test_known', 'test_videos', 'test_video_copies', 'test_video_frames', 'test_video_review', 'test_video_cards', 'test_video_people', 'test_video_checks', 'test_video_matching', 'test_video_face_list', 'test_video_places', 'test_video_names', 'test_video_twins', 'test_video_progress', 'test_video_backup', 'test_time_limits', 'test_kept_files', 'test_stills', 'test_highlight_films', 'test_highlight_clips', 'test_downloads', 'test_import', 'test_local_album', 'test_on_this_day',
          'test_home_album', 'test_home_refs', 'test_short_home_events', 'test_photo_shoots', 'test_setup_code', 'test_sign_ins', 'test_apps_port', 'test_import_connect', 'test_import_suggestions', 'test_import_history', 'test_https_client', 'test_old_videos', 'test_guessed_dates', 'test_config', 'test_container', 'test_export_demo']
>>>>>>> origin/od-astra/import-name-inbox
GROUP = 12


def names(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from names(test)
        else:
            yield test.id()


def find(suites, folder):
    sys.path.insert(0, str(folder))
    loader = unittest.TestLoader()
    found = {suite: list(names(loader.loadTestsFromName(suite))) for suite in suites}
    if loader.errors:
        raise SystemExit('\n'.join(loader.errors))
    empty = [suite for suite, tests in found.items() if not tests]
    if empty:
        raise SystemExit('No tests in ' + ', '.join(empty))
    return found


def run(tests, folder):
    """(all passed, number run, number skipped, output). The names go in through a pipe: Windows limits a command line."""
    code = 'import json,sys,unittest;sys.path.insert(0,"");unittest.main(module=None,argv=["unittest",*json.load(sys.stdin)])'
    done = subprocess.run([sys.executable, '-B', '-c', code], cwd=folder, input=json.dumps(tests), encoding='utf-8',
                          errors='replace', stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={**os.environ, 'PYTHONIOENCODING': 'utf-8',
                               # As in CI: a file opened without naming its encoding fails here too, not only there.
                               'PYTHONWARNDEFAULTENCODING': '1', 'PYTHONWARNINGS': 'error::EncodingWarning'})
    ran = re.findall(r'^Ran (\d+) tests? in', done.stdout, re.M)
    skipped = re.findall(r'^OK \(.*?skipped=(\d+)|^FAILED \(.*?skipped=(\d+)', done.stdout, re.M)
    count = int(ran[-1]) if ran else 0
    return done.returncode == 0 and count == len(tests), count, sum(int(a or b) for a, b in skipped), done.stdout


def main(argv=None, folder=ALBUM):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('suites', nargs='*', help='test modules in album/ (default: all of the service)')
    parser.add_argument('--jobs', type=int, default=min(8, os.cpu_count() or 1), help='how many at once (default: the cores, at most 8)')
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error('--jobs must be 1 or more')
    start = time.monotonic()
    found = find(args.suites or SUITES, folder)
    # The largest suite first, so that no long group is left for the end.
    groups = [tests[i:i + GROUP] for tests in sorted(found.values(), key=len, reverse=True) for i in range(0, len(tests), GROUP)]
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda tests: run(tests, folder), groups))
    failed = 0
    for i, (passed, _, _, output) in enumerate(results):
        if passed:
            continue
        print(output, flush=True)
        results[i] = run(groups[i], folder)
        if results[i][0]:
            print(f'Passed alone, failed beside other tests: {groups[i][0]} and the {len(groups[i]) - 1} after it', flush=True)
        else:
            failed += 1
            print(results[i][3], flush=True)
    wanted, ran, skipped = sum(map(len, groups)), sum(r[1] for r in results), sum(r[2] for r in results)
    print(f'{ran} of {wanted} tests ran in {time.monotonic() - start:.0f}s with {args.jobs} at once: '
          f'{skipped} skipped, {failed} groups failed')
    return 1 if failed or ran != wanted else 0


if __name__ == '__main__':
    sys.exit(main())
