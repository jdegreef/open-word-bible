"""staff/reads.py: chapter reads from Cloudflare Web Analytics paths."""
from django.test import SimpleTestCase, TestCase

from staff import reads
from staff.models import ChapterReads


class ChapterCountsTest(SimpleTestCase):
    def test_every_page_of_a_chapter_counts_for_it(self):
        rows = [("/jhn/3/", 10), ("/es/jhn/3/", 4), ("/jhn/3/16/", 6), ("/jhn/3/readable/", 1),
                ("/psa/23/interlinear/", 2), ("/about/", 99), ("/xyz/1/", 5), ("/jhn/", 3)]
        self.assertEqual(reads.chapter_counts(rows), {("JHN", 3): 21, ("PSA", 23): 2})


class SaveTest(TestCase):
    def test_save_replaces(self):
        reads.save({("JHN", 3): 5})
        reads.save({("ROM", 8): 2})
        self.assertEqual(list(ChapterReads.objects.values_list("book", "chapter", "views")), [("ROM", 8, 2)])

    def test_not_configured_does_nothing(self):
        self.assertIsNone(reads.fetch())
