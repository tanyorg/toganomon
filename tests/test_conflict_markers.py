#!/usr/bin/env python3
"""No merge conflict markers in any tracked file.

A marker left in CSS, HTML or Markdown passes every other check (the
browser skips a CSS line it cannot read), so look for them directly:
a line that starts with seven "<" or ">" and then a space or nothing.
"""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = re.compile(rb"^(<{7}|>{7})( |$)")


def tracked_files():
    """The files git tracks under ROOT, or None outside a git checkout."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [f for f in out.decode("utf-8", "surrogateescape").split("\0") if f]


def markers(path):
    """[(line number, line)] of the conflict markers in one file."""
    found = []
    with open(path, "rb") as fh:
        for n, line in enumerate(fh, 1):
            if MARK.match(line.rstrip(b"\r\n")):
                found.append((n, line.rstrip(b"\r\n").decode("utf-8", "replace")))
    return found


class ConflictMarkers(unittest.TestCase):
    def test_marker_pattern(self):
        self.assertTrue(MARK.match(b"<<<<<<< HEAD"))
        self.assertTrue(MARK.match(b">>>>>>> feat/x"))
        self.assertTrue(MARK.match(b"<<<<<<<"))
        self.assertFalse(MARK.match(b"======="))          # Markdown underlines use it
        self.assertFalse(MARK.match(b"  <<<<<<< HEAD"))   # not at the start of the line
        self.assertFalse(MARK.match(b"<<<<<<<<"))         # eight

    def test_none_in_tracked_files(self):
        files = tracked_files()
        if files is None:
            self.skipTest("not a git checkout")
        bad = []
        for f in files:
            p = os.path.join(ROOT, f)
            if os.path.isfile(p) and not os.path.islink(p):
                bad += [f"{f}:{n}: {line}" for n, line in markers(p)]
        self.assertEqual(bad, [], "merge conflict markers left:\n" + "\n".join(bad))


if __name__ == "__main__":
    unittest.main()
