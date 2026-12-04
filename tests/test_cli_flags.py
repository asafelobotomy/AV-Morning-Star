"""`av-morning-star --version` and `--help` answer on the terminal before any window exists."""

import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from constants import APP_VERSION  # noqa: E402


class CliFlagsTest(unittest.TestCase):
    def _run(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            answered = main.answer_version_or_help(["av-morning-star", *args])
        return answered, out.getvalue()

    def test_version(self):
        for flag in ("--version", "-V"):
            answered, text = self._run(flag)
            self.assertTrue(answered)
            self.assertEqual(text, f"av-morning-star {APP_VERSION}\n")

    def test_help(self):
        for flag in ("--help", "-h"):
            answered, text = self._run(flag)
            self.assertTrue(answered)
            self.assertIn("Usage: av-morning-star", text)

    def test_no_flag_opens_the_window(self):
        self.assertEqual(self._run(), (False, ""))
        self.assertEqual(self._run("https://example.com/v"), (False, ""))


if __name__ == "__main__":
    unittest.main()
