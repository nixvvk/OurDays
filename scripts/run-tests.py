"""Run the album's Python tests on several processor cores at once.

    python scripts/run-tests.py                          every suite of the album service
    python scripts/run-tests.py test_admin test_uploads  only these
    python scripts/run-tests.py --jobs 4                 at most four at a time
    python scripts/run-tests.py --write-times            also save how long each suite took (scripts/test-times.json)

The same tests as `python -m unittest`, in small groups. The command counts them: it fails when a test that was found
did not run. A group that fails beside others runs once more alone, as it would without this command, and the output
says so. The saved times only share the work evenly; a suite without one gets a guess. Standard library only."""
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
SUITES = ['test_private_outdoor', 'test_pages_once', 'test_document_b2', 'test_readers', 'test_setup_platform', 'test_python_version', 'test_shared_edits', 'test_admin', 'test_admin_cookies', 'test_admin_review', 'test_admin_training', 'test_private_limits', 'test_private_answers', 'test_photo_again', 'test_kept_verification', 'test_admin_people', 'test_admin_naming', 'test_library_names', 'test_grown_up', 'test_people_look', 'test_import_look', 'test_own_adds', 'test_doubtful_names', 'test_tell_us', 'test_admin_held_dates', 'test_admin_held_names', 'test_admin_series', 'test_admin_stacks', 'test_admin_covers', 'test_admin_inbox', 'test_old_photos', 'test_trip_answers', 'test_admin_pages', 'test_admin_highlights', 'test_admin_db', 'test_backup', 'test_space', 'test_backup_restore', 'test_preview_restore', 'test_restore', 'test_uploads', 'test_event_places', 'test_known', 'test_videos', 'test_video_copies', 'test_video_frames', 'test_video_private', 'test_video_again', 'test_video_review', 'test_video_cards', 'test_video_people', 'test_video_checks', 'test_video_matching', 'test_video_own', 'test_video_face_list', 'test_video_places', 'test_video_names', 'test_video_twins', 'test_video_progress', 'test_video_backup', 'test_time_limits', 'test_kept_files', 'test_stills', 'test_highlight_films', 'test_highlight_clips', 'test_downloads', 'test_import', 'test_local_album', 'test_on_this_day',
          'test_home_album', 'test_home_refs', 'test_short_home_events', 'test_photo_shoots', 'test_setup_code', 'test_step0_fixes', 'test_sign_ins', 'test_apps_port', 'test_import_connect', 'test_import_suggestions', 'test_aside', 'test_import_history', 'test_https_client', 'test_old_videos', 'test_guessed_dates', 'test_config', 'test_container', 'test_export_demo']
GROUP = 12
SECONDS = 6         # a group is not meant to take longer, on a computer like the one that measured
TIMES = Path(__file__).with_name('test-times.json')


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


def split(found, times):
    """Groups of one suite each as (expected seconds, tests), the longest first, so that none is left for the end."""
    groups = []
    for suite, tests in found.items():
        each = times.get(suite, .3 * len(tests)) / len(tests)
        size = max(1, min(GROUP, int(SECONDS / max(each, .001))))
        groups += [(each * len(tests[i:i + size]), tests[i:i + size]) for i in range(0, len(tests), size)]
    return sorted(groups, key=lambda group: (-group[0], group[1]))


def share(groups, parts):
    """The same groups for `parts` computers: each group goes to the one with the least to do."""
    shares = [[0, i, []] for i in range(parts)]
    for seconds, tests in groups:
        least = min(shares)
        least[0] += seconds + .5            # starting Python
        least[2].append(tests)
    return [groups for _, _, groups in shares]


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
    parser.add_argument('--write-times', action='store_true', help='save how long each suite took, for the next runs')
    parser.add_argument('--part', default='1/1', help='only one part of the tests, like 1/2. All parts together are every test once')
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error('--jobs must be 1 or more')
    part, _, parts = args.part.partition('/')
    if not (part.isascii() and part.isdigit() and parts.isascii() and parts.isdigit() and 1 <= int(part) <= int(parts)):
        parser.error('--part is like 1/2: the first of two parts')
    start = time.monotonic()
    found = find(args.suites or SUITES, folder)
    times = json.loads(TIMES.read_text(encoding='utf-8')) if TIMES.exists() else {}
    groups = share(split(found, times), int(parts))[int(part) - 1]
    if not groups:
        raise SystemExit(f'No tests in part {args.part}')
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda tests: (time.monotonic(), run(tests, folder), time.monotonic()), groups))
    took = {}
    for tests, (begun, _, ended) in zip(groups, results):
        suite = tests[0].split('.')[0]
        took[suite] = round(took.get(suite, 0) + ended - begun, 1)
    results = [result for _, result, _ in results]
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
    if args.write_times:
        TIMES.write_text(json.dumps({**times, **took}, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 1 if failed or ran != wanted else 0


if __name__ == '__main__':
    sys.exit(main())
