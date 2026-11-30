"""Round three's speed changes keep their answers right: one pass to
re-check approvals, assignment counts from one layer count, CI out of the
request, one cache key per answer, and the flags list paged."""
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext

from backend_tests.test_admin import K, AdminTestCase, account, client_for, sentence
from staff import assignments, progress, review
from staff.models import ReviewAssignment
from translation.models import ReviewState, Sentence


class Base(AdminTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for n in range(1, 7):
            sentence(f"JHN.{1 + n // 4}.{n}.s1", ("en", "fr"))
        self.fr_user = account("fr@example.org", (K.LANGUAGE_REVIEWER, "fr"))
        self.french = client_for(self.fr_user)

    def approve_all(self):
        for s in Sentence.objects.order_by("id"):
            self.french.post(f"/api/admin/review/{s.record_id}/", {"layer": "fr", "action": "approve"}, format="json")


class SpeedTest(Base):
    def test_rechecking_after_an_import_writes_once_a_chunk(self):   # 16
        self.approve_all()
        for s in Sentence.objects.all():
            s.renderings.filter(language="fr", level="B").update(text=f"nouveau {s.id}")
            s.save()   # an import: every sentence its own updated_at
        cache.delete("staff.review.refreshed.fr")
        with CaptureQueriesContext(connection) as q:
            review.refresh("fr")
        updates = [x for x in q.captured_queries
                   if x["sql"].startswith("UPDATE") and "translation_reviewstate" in x["sql"].split("SET")[0]]
        self.assertLessEqual(len(updates), 1)
        self.assertEqual(set(ReviewState.objects.values_list("state", flat=True)), {"changed"})

    def test_assignment_counts_come_from_one_count_of_the_layer(self):   # 17
        for ch in (1, 2):
            ReviewAssignment.objects.create(layer="fr", book="JHN", chapter_from=ch, chapter_to=ch,
                                            assignee=self.fr_user)
        self.approve_all()
        rows = assignments.listed(ReviewAssignment.objects.all())
        self.assertEqual([(x["label"], x["progress"]["approved"], x["progress"]["total"]) for x in rows],
                         [("John 1", 3, 3), ("John 2", 3, 3)])
        self.assertEqual({x["standing"] for x in rows}, {"done"})

    def test_ci_out_of_reach_never_holds_the_page(self):   # 21
        cache.delete("staff.kept.ci")
        with mock.patch("staff.progress.threading.Thread") as thread:
            self.assertIsNone(progress._ci_status())
        thread.return_value.start.assert_called_once()

    def test_one_key_per_answer(self):   # 22
        self.admin.get("/api/admin/overview/")
        first = cache.get(f"staff.overview.{progress.SUMMARY_SHAPE}")["stamp"]
        self.approve_all()
        self.admin.get("/api/admin/overview/")
        self.assertNotEqual(cache.get(f"staff.overview.{progress.SUMMARY_SHAPE}")["stamp"], first)

    def test_a_chapter_is_approved_with_one_status_settling(self):   # 24
        scholar = client_for(account("grc@example.org", (K.SCHOLAR_REVIEWER, "grc")))
        with mock.patch("staff.review.settle_status", wraps=review.settle_status) as settle:
            r = scholar.post("/api/admin/review/bulk/", {"layer": "grc", "action": "approve", "chapter": "JHN.1"},
                             format="json")
        self.assertEqual(r.json()["applied"], 3)
        self.assertEqual(settle.call_count, 1)
        self.assertEqual(Sentence.objects.filter(status="meaning_reviewed").count(), 3)

    def test_the_flags_list_is_paged_and_filtered_by_layer(self):   # 28
        for s in Sentence.objects.all():
            self.french.post(f"/api/admin/review/{s.record_id}/", {"layer": "fr", "action": "flag", "note": "x"},
                             format="json")
        with mock.patch("staff.flags.PAGE", 4):
            d = self.admin.get("/api/admin/review/flags/?layer=fr").json()
            self.assertEqual((len(d["flags"]), d["total"]), (4, 6))
            d = self.admin.get("/api/admin/review/flags/?layer=fr&offset=4").json()
            self.assertEqual(len(d["flags"]), 2)
        self.assertEqual(self.admin.get("/api/admin/review/flags/?layer=en").json()["total"], 0)
        self.assertEqual(self.admin.get("/api/admin/review/flags/?layer=xx").status_code, 400)
