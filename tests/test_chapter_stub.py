"""A chapter's page in a language with none of its sentences yet is a short
page leading to the English one (build_site.chapter_stub), not the whole
chapter in English under that language's interface."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class ChapterStubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Every language may have every chapter, so take one language's text
        # out of a chapter, as in a language whose translation is under way.
        cls.book, cls.chapter, cls.lang = "OBA", 1, build_site.LANGUAGES[-1]
        load_chapter = build_site.load_chapter

        def without_lang(book, chapter):
            records, *rest = load_chapter(book, chapter)
            if (book, chapter) == (cls.book, cls.chapter):
                records = [{**r, "renderings": {code: text for code, text in r["renderings"].items()
                                                if code != cls.lang}} for r in records]
            return records, *rest

        patch = mock.patch.object(build_site, "load_chapter", without_lang)
        patch.start()
        cls.addClassCleanup(build_site.chapter_has.cache_clear)
        cls.addClassCleanup(patch.stop)
        build_site.chapter_has.cache_clear()

    def test_says_so_and_leads_to_english(self):
        page = build_site.chapter_stub(self.book, self.chapter, self.lang)
        english = build_site.chapter_url(self.book, self.chapter)
        self.assertIn(f'<html lang="{self.lang}"', page)
        self.assertIn(build_site.catalog(self.lang)["reader.ui"]["not_in_language"], page)
        self.assertIn(f'<a class="button" href="{english}" hreflang="en">', page)
        self.assertIn('<meta name="robots" content="noindex', page)
        self.assertNotIn('<div class="reader">', page)
        # The site's header and footer, as on every page.
        self.assertIn('class="tool-btn prefs-btn"', page)
        self.assertLess(len(page.encode()), 60_000)

    def test_a_chapter_with_text_is_not_a_stub(self):
        self.assertTrue(build_site.chapter_has("JHN", 1, "en"))
        self.assertFalse(build_site.chapter_has(self.book, self.chapter, self.lang))


if __name__ == "__main__":
    unittest.main()
