"""The Bible timeline (build_site.timeline_page, data/timeline.json)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class TimelineTest(unittest.TestCase):
    def test_entries_sit_in_their_eras_and_name_chapters_that_exist(self):
        data = build_site.timeline()
        self.assertEqual(data["status"], "ai_draft")
        eras = {e["id"]: e for e in data["eras"]}
        have = build_site.chapter_set()
        for x in data["entries"]:
            era = eras[x["era"]]
            lo, hi = x.get("lo", x["from"]), x.get("hi", x["to"])
            self.assertTrue(lo <= x["from"] <= x["to"] <= hi, x["id"])
            self.assertTrue(era["from"] <= lo and hi <= era["to"], x["id"])
            self.assertIn(x["kind"], ("person", "king", "prophet", "event"), x["id"])
            if x.get("ref"):
                book, chapter, _ = x["ref"].split(".")
                self.assertIn((book, int(chapter)), have, x["id"])

    def test_the_page_links_each_entry_and_labels_years(self):
        text = build_site.timeline_page()
        self.assertIn('<a href="/2sa/5/#v4">David, king</a>', text)
        self.assertEqual(build_site.years_label(-37, -4), "37–4 BC")
        self.assertEqual(build_site.years_label(-6, 30), "6 BC – AD 30")
        self.assertEqual(build_site.years_label(46, 48), "AD 46–48")
        # Not among the pages Google is asked to index (build_site.in_core):
        # noindex, and no hreflang links.
        self.assertIn('<meta name="robots" content="noindex, follow">', text)
        self.assertNotIn('<link rel="alternate" hreflang=', text)


if __name__ == "__main__":
    unittest.main()
