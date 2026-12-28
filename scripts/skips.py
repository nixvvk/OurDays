"""Skipped tests are named, and a reason must be true.

A test that skips itself is not a failure, so nobody sees when a move or a missing package silences it for good. The
commands that run tests use this file: every skipped test becomes a line with its reason, and the run fails when the
reason is not in `REASONS` or does not hold on this computer. With OURDAYS_SKIPS=none no test may skip itself: one job
in CI has everything installed and runs this way, so every test runs there."""
import importlib.util
import os
import shutil
import sys
import unittest

WINDOWS = os.name == 'nt'


def missing(*programs):
    return lambda: not all(map(shutil.which, programs))


def not_installed(package):
    return lambda: importlib.util.find_spec(package) is None


def on_windows():
    return WINDOWS


def may_be():
    """Depends on how a program was built, and only the test itself can find that out."""
    return True


no_ffmpeg, no_images, no_numpy = missing('ffmpeg', 'ffprobe'), not_installed('PIL'), not_installed('numpy')
# The start of a reason -> whether it holds here. Write a new reason here when a test needs one.
REASONS = {
    'ffmpeg is not installed': no_ffmpeg, 'needs ffmpeg': no_ffmpeg, 'Optional local audio tools': no_ffmpeg,
    'needs libx264 and a filter that joins': may_be, 'this ffmpeg has no filters for HDR': may_be,
    'tesseract is not installed': missing('tesseract'),
    'node is not installed': missing('node'), 'Node.js runs the page': missing('node'),
    'Needs a test certificate': missing('openssl'),
    'Requires the optional built-in HTTPS module and OpenSSL': missing('openssl'),
    'requires image support': no_images, 'needs Pillow': no_images,
    'optional recognition dependencies': no_numpy,
    'Fetch v': may_be,                      # a checkout without the tags of older versions
    'Standalone service requires 3.12': lambda: sys.version_info < (3, 12),
    'folder permissions do not stop writes here': lambda: WINDOWS or os.geteuid() == 0,
    'Windows ': on_windows, 'POSIX permissions only': on_windows, 'Needs POSIX file modes': on_windows,
    'Homebrew and its links are on Mac and Linux': on_windows, 'links need a right of their own on Windows': on_windows,
    'Native rehearsal uses POSIX pipes': on_windows, 'closing the window ends the command on Windows': on_windows,
}


def refused(skipped):
    """The lines about those of [(test, reason)] that may not be skipped here."""
    if os.environ.get('OURDAYS_SKIPS') == 'none':
        return [f'No test may be skipped here: {test}' for test, _ in skipped]
    wrong = []
    for test, reason in skipped:
        holds = [check for start, check in REASONS.items() if reason.startswith(start)]
        if not holds:
            wrong.append(f'This reason is not in scripts/skips.py: {test} · {reason}')
        elif not any(check() for check in holds):
            wrong.append(f'Skipped although the reason does not hold here: {test} · {reason}')
    return wrong


class Named(unittest.TextTestResult):
    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.stream.writeln(f"\nskipped: {test.id()} · {' '.join(reason.split())}")


class Runner(unittest.TextTestRunner):
    """Names every skipped test."""
    resultclass = Named


class StrictResult(Named):
    def wasSuccessful(self):
        return super().wasSuccessful() and not refused([(test.id(), reason) for test, reason in self.skipped])


class Strict(Runner):
    """Names every skipped test, and fails when one may not be skipped."""
    resultclass = StrictResult

    def run(self, test):
        result = super().run(test)
        for line in refused([(test.id(), reason) for test, reason in result.skipped]):
            self.stream.writeln(line)
        return result
