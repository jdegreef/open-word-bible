"""Ask the reasoning's box on chapter pages (build_site.ask_box): only when
switched on, only in English, and labelled as answered by AI."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class AskBoxTest(unittest.TestCase):
    def test_shown_only_when_switched_on_and_in_english(self):
        with mock.patch.object(build_site, "ASK_ENABLED", False):
            self.assertEqual(build_site.ask_box("JHN", 3, "en"), "")
        with mock.patch.object(build_site, "ASK_ENABLED", True):
            self.assertEqual(build_site.ask_box("JHN", 3, "es"), "")
            box = build_site.ask_box("JHN", 3, "en")
        self.assertIn('data-book="JHN" data-chapter="3"', box)
        self.assertIn("Answered by AI", box)
        self.assertIn('maxlength="500"', box)


if __name__ == "__main__":
    unittest.main()
