"""Reading grades (owb/readability.py) and the promise behind the levels:
Readable is the plainest English and Literal the hardest."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
import more_pages  # noqa: E402
from owb import readability  # noqa: E402


class GradeTest(unittest.TestCase):
    def test_syllables(self):
        self.assertEqual(readability.syllables("the"), 1)
        self.assertEqual(readability.syllables("beginning"), 3)
        self.assertEqual(readability.syllables("made"), 1)
        self.assertEqual(readability.syllables("righteousness"), 3)

    def test_longer_sentences_and_words_grade_higher(self):
        easy = readability.grade(*readability.counts("God made the light. It was good."))
        hard = readability.grade(*readability.counts(
            "Righteousness, justification and reconciliation are communicated through faithfulness."))
        self.assertLess(easy, hard)


class LevelsTest(unittest.TestCase):
    def test_readable_is_plainest(self):
        data = more_pages.readability_by_book(build_site)
        whole = {lv: [sum(data[b][lv][i] for b in data if lv in data[b]) for i in range(3)] for lv in "LBR"}
        grades = {lv: readability.grade(*whole[lv]) for lv in "LBR"}
        self.assertLess(grades["R"], grades["B"])
        self.assertLess(grades["B"], grades["L"])
        for book, levels in data.items():
            if "R" in levels and levels["R"][1] > 500:
                self.assertLess(readability.grade(*levels["R"]), 8, f"{book}'s Readable level")
