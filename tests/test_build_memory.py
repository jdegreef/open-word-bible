"""The build lets go of what each language's pages cached once they are
written (build_site.release_language_caches): kept, they grew the build by
about 95 MB a language, past Render's 8 GB."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class ReleaseLanguageCachesTest(unittest.TestCase):
    def test_a_finished_language_s_caches_are_emptied(self):
        build_site.chapter_indexed("JHN", 3, "es")
        build_site.reader_shared("es")
        self.assertGreater(build_site.chapter_indexed.cache_info().currsize, 0)
        build_site.release_language_caches()
        for cached in (build_site.chapter_indexed, build_site.reader_shared, build_site.book_notes,
                       build_site.owb_notes.load_notes):
            self.assertEqual(cached.cache_info().currsize, 0, cached.__name__)
        # What is cached again is the same.
        self.assertEqual(build_site.chapter_indexed("JHN", 3, "es"), build_site.chapter_indexed("JHN", 3, "es"))


if __name__ == "__main__":
    unittest.main()
