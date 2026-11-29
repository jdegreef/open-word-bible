"""The review board (/review/, build_site.review_page): every review layer
with drafted books, each book once, and nothing that names a reviewer."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
from owb import refs  # noqa: E402


class ReviewBoardTest(unittest.TestCase):
    def test_layers_and_books(self):
        layers = {code: books for code, _, _, books in build_site.review_layers()}
        self.assertEqual(list(layers)[:3], ["grc", "hbo", "en"])
        for code, books in layers.items():
            names = [b for b, _ in books]
            self.assertEqual(len(names), len(set(names)), code)
            self.assertTrue(all(n > 0 for _, n in books), code)
        self.assertTrue(all(b not in refs.OT_CODES for b, _ in layers["grc"]))
        self.assertTrue(all(b in refs.OT_CODES for b, _ in layers["hbo"]))

    def test_the_page_lists_each_layer_and_offers_through_the_api(self):
        text = build_site.review_page("en")
        options = re.findall(r'<option value="([a-z]+)">', text)
        sections = re.findall(r'<section class="rb-layer" data-layer="([a-z]+)"', text)
        self.assertEqual(options, sections)
        self.assertEqual(text.count("<section class=\"rb-layer\""), len(build_site.review_layers()))
        self.assertIn('id="review-board"', text)
        self.assertNotIn("@", re.sub(r"<script.*?</script>|<head>.*?</head>", "", text, flags=re.S).split("<footer")[0])


if __name__ == "__main__":
    unittest.main()
