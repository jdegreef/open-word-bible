"""Round three's corrections: what approvals, flags, releases, reminders,
dismissals and Plan get right now (staff/flags.py, bulk.py, fixes.py,
releases.py, notify.py, checks.py, plan.py, sync_fixes)."""
import datetime
import io
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from backend_tests.test_admin import K, AdminTestCase, account, client_for, sentence
from feedback.models import ReaderMessage
from staff import notify
from staff.models import FlagReply, Release, ReviewAssignment
from translation.models import ReviewEvent, ReviewState, Sentence


class Base(AdminTestCase):
    def setUp(self):
        super().setUp()
        for rid in ("JHN.1.1.s1", "JHN.1.2.s1", "JHN.2.1.s1"):
            sentence(rid, ("en", "fr"))
        self.a = client_for(account("a@example.org", (K.SCHOLAR_REVIEWER, "grc")))
        self.b = client_for(account("b@example.org", (K.SCHOLAR_REVIEWER, "grc")))
        self.fr_user = account("fr@example.org", (K.LANGUAGE_REVIEWER, "fr"))
        self.french = client_for(self.fr_user)
        self.editor = client_for(account("ed@example.org", (K.EDITOR,)))

    def act(self, client, record, layer, action="approve", note="x"):
        return client.post(f"/api/admin/review/{record}/", {"layer": layer, "action": action, "note": note},
                           format="json")


class FlagTest(Base):
    def test_declining_a_flag_doesnt_bring_back_the_approval_it_overruled(self):   # 1
        self.act(self.a, "JHN.1.1.s1", "grc")
        flag = self.act(self.b, "JHN.1.1.s1", "grc", "flag", "Wrong sense").json()["event"]["id"]
        self.editor.post(f"/api/admin/review/flags/{flag}/", {"action": "decline", "text": "It stays"}, format="json")
        self.assertFalse(ReviewState.objects.filter(layer="grc").exists())
        self.assertEqual(Sentence.objects.get(record_id="JHN.1.1.s1").status, "ai_draft")
        self.act(self.a, "JHN.1.1.s1", "grc")   # a reviewer's new approval settles it
        self.assertEqual(ReviewState.objects.get(layer="grc").state, "approved")

    def test_a_flag_answered_can_no_longer_be_taken_back(self):   # 5
        flag = self.act(self.b, "JHN.1.1.s1", "grc", "flag", "Wrong sense").json()["event"]["id"]
        self.editor.post(f"/api/admin/review/flags/{flag}/", {"action": "reply", "text": "Which word?"}, format="json")
        r = self.b.post("/api/admin/review/JHN.1.1.s1/", {"layer": "grc", "action": "undo", "event": flag},
                        format="json")
        self.assertEqual((r.status_code, r.json()["code"]), (400, "answered"))
        self.assertEqual(FlagReply.objects.count(), 1)

    def test_two_flags_on_a_sentence_are_both_open(self):   # 6
        first = self.act(self.a, "JHN.1.1.s1", "grc", "flag", "One").json()["event"]["id"]
        self.act(self.b, "JHN.1.1.s1", "grc", "flag", "Two")
        listed = self.editor.get("/api/admin/review/flags/").json()["flags"]
        self.assertEqual(sorted(f["note"] for f in listed), ["One", "Two"])
        mine = self.a.get("/api/admin/review/workspace/?layer=grc").json()["flags"]
        self.assertEqual([(f["id"], f["outcome"]) for f in mine], [(first, "open")])
        r = self.editor.post(f"/api/admin/review/flags/{first}/", {"action": "reply", "text": "Seen"}, format="json")
        self.assertEqual(r.json()["flag"]["outcome"], "open")

    def test_settled_flags_take_no_replies_and_a_reviewers_reply_reaches_the_editors(self):   # 11
        flag = self.act(self.b, "JHN.1.1.s1", "grc", "flag", "Wrong sense").json()["event"]["id"]
        path = f"/api/admin/review/flags/{flag}/"
        self.editor.post(path, {"action": "reply", "text": "Which word?"}, format="json")
        mail.outbox.clear()
        self.b.post(path, {"action": "reply", "text": "The verb"}, format="json")
        self.assertEqual([m.to for m in mail.outbox], [["ed@example.org"]])
        self.editor.post(path, {"action": "resolve", "text": ""}, format="json")
        r = self.editor.post(path, {"action": "reply", "text": "One more"}, format="json")
        self.assertEqual((r.status_code, r.json()["code"]), (400, "closed"))

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_a_flag_whose_fix_merged_is_closed_and_its_reviewer_told(self):   # 14
        flag = self.act(self.french, "JHN.1.1.s1", "fr", "flag", "Verbe").json()["event"]["id"]
        FlagReply.objects.create(flag_id=flag, kind=FlagReply.Kind.FIX, fix_issue=20)
        issue = {"number": 20, "title": "Fix", "html_url": "u", "state": "closed", "labels": [{"name": "fix-request"}],
                 "created_at": "2026-11-01T10:00:00Z", "assignees": [], "body": ""}
        pull = {"number": 30, "title": "Fixes #20", "body": "Fixes #20", "html_url": "p", "state": "closed",
                "merged_at": "2026-11-02T10:00:00Z", "updated_at": "2099-01-01T00:00:00Z"}

        def github(path, method="GET", body=None, stop=None):
            return [pull] if path.startswith("pulls") else [issue]
        mail.outbox.clear()
        with mock.patch("staff.github.call", side_effect=github):
            call_command("sync_fixes", stdout=io.StringIO())
        f = ReviewEvent.objects.get(id=flag)
        self.assertEqual(f.closed_as, "fixed")
        self.assertFalse(ReviewState.objects.filter(layer="fr").exists())
        self.assertEqual(mail.outbox[-1].to, ["fr@example.org"])

    def test_my_review_keeps_the_testaments_apart(self):   # 15
        from backend_tests.test_review import hebrew
        hebrew("GEN.1.1.s1")
        both = client_for(account("both@example.org", (K.SCHOLAR_REVIEWER, "grc"), (K.SCHOLAR_REVIEWER, "hbo")))
        heb = self.act(both, "GEN.1.1.s1", "hbo", "flag", "Hebrew one").json()["event"]["id"]
        self.editor.post(f"/api/admin/review/flags/{heb}/", {"action": "resolve", "text": ""}, format="json")
        greek = both.get("/api/admin/review/workspace/?layer=grc").json()["flags"]
        self.assertEqual(greek, [])


class ApprovalAndPermissionTest(Base):
    def test_a_chapter_approval_refuses_what_the_preview_didnt_show(self):   # 2
        self.act(self.french, "JHN.1.2.s1", "fr")
        preview = self.french.post("/api/admin/review/bulk/", {"layer": "fr", "action": "approve", "chapter": "JHN.1",
                                                              "dry_run": True}, format="json").json()
        seen = {x["record"]: x["digest"] for x in preview["results"] if x.get("digest")}
        self.assertEqual(list(seen), ["JHN.1.1.s1"])
        s = Sentence.objects.get(record_id="JHN.1.2.s1")
        s.renderings.filter(language="fr", level="B").update(text="nouveau")
        s.save()   # an import changes the approved one meanwhile
        r = self.french.post("/api/admin/review/bulk/", {"layer": "fr", "action": "approve", "chapter": "JHN.1",
                                                        "seen": seen}, format="json")
        self.assertEqual((r.status_code, r.json()["code"], r.json()["record"]), (409, "changed", "JHN.1.2.s1"))

    def test_editors_file_meaning_changes(self):   # 3
        from translation.models import Decision
        s = Sentence.objects.get(record_id="JHN.1.1.s1")
        Decision.objects.create(sentence=s, key="d1", layer="meaning", category="sense", order=0, choice="Word",
                                alternatives=[], reason="r", levels=["B"])
        with mock.patch("staff.github.call", return_value={"number": 3, "html_url": "u"}), \
                self.settings(OWB_GITHUB_TOKEN="t"):
            r = self.editor.post("/api/admin/fixes/meaning/", {"record": "JHN.1.1.s1", "decision": "d1",
                                                              "change": "Reason"}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_only_editors_cut_a_release_and_only_once(self):   # 4
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        with mock.patch("staff.releases._ci_status", return_value=None):
            self.assertEqual(reporter.post("/api/admin/releases/", {"lang": "fr", "name": "v1"}, format="json")
                             .status_code, 403)
            self.assertEqual(self.editor.post("/api/admin/releases/", {"lang": "fr", "name": "v1"}, format="json")
                             .status_code, 201)
            r = self.editor.post("/api/admin/releases/", {"lang": "fr", "name": "v1"}, format="json")
        self.assertEqual(r.json()["code"], "duplicate")
        self.assertEqual(Release.objects.count(), 1)

    def test_a_check_hit_is_hidden_by_those_who_may_and_can_come_back(self):   # 10
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        r = reporter.post("/api/admin/checks/dismiss/", {"lang": "fr", "signature": "x"}, format="json")
        self.assertEqual(r.status_code, 403)
        from staff.models import CheckDismissal
        CheckDismissal.objects.create(language="fr", signature="s" * 64, record_id="JHN.1.1.s1")
        r = self.french.delete("/api/admin/checks/dismiss/?lang=fr&signature=" + "s" * 64)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(CheckDismissal.objects.exists())


class AssignmentAndReminderTest(Base):
    def test_a_resent_assignment_is_made_once(self):   # 9
        body = {"layer": "fr", "book": "JHN", "assignee": self.fr_user.id}
        first = self.editor.post("/api/admin/assignments/", body, format="json", HTTP_IDEMPOTENCY_KEY="k1")
        again = self.editor.post("/api/admin/assignments/", body, format="json", HTTP_IDEMPOTENCY_KEY="k1")
        self.assertEqual((first.status_code, again.status_code), (201, 409))
        self.assertEqual(ReviewAssignment.objects.count(), 1)

    def test_former_reviewers_get_no_reminders_and_their_work_closes(self):   # 7
        today = timezone.localdate()
        a = ReviewAssignment.objects.create(layer="fr", book="JHN", assignee=self.fr_user, due=today)
        role = self.fr_user.roles.get()
        self.admin.delete(f"/api/admin/team/roles/{role.id}/")
        a.refresh_from_db()
        self.assertIsNotNone(a.closed_at)
        a.closed_at = None
        a.save()
        mail.outbox.clear()
        self.assertEqual(notify.send_due(timezone.now()), 0)

    def test_a_moved_date_gets_its_reminder_and_a_failed_one_is_retried(self):   # 8
        today = timezone.localdate()
        if today.weekday() == notify.DIGEST_WEEKDAY:
            today += datetime.timedelta(days=1)
        now = timezone.make_aware(datetime.datetime.combine(today, datetime.time(9)))
        a = ReviewAssignment.objects.create(layer="fr", book="JHN", assignee=self.fr_user, due=today)
        with mock.patch("staff.notify.send_mail", side_effect=OSError("down")):
            self.assertEqual(notify.send_due(now), 0)
        self.assertEqual(notify.send_due(now), 1)   # retried once mail is back
        self.assertEqual(notify.send_due(now), 0)
        nxt = today + datetime.timedelta(days=7)
        a.due = nxt
        a.save()
        later = timezone.make_aware(datetime.datetime.combine(nxt, datetime.time(9)))
        with mock.patch("staff.notify.DIGEST_WEEKDAY", 9):
            self.assertEqual(notify.send_due(later), 1)

    def test_plan_counts_cover_by_chapter(self):   # 13
        ReviewAssignment.objects.create(layer="fr", book="JHN", chapter_from=1, chapter_to=1, assignee=self.fr_user)
        d = self.admin.get("/api/admin/plan/?lang=fr").json()
        self.assertEqual([(b["code"], b["chapters"]) for b in d["unassigned"]], [("JHN", "2")])


class InboxTest(Base):
    def test_a_message_back_from_a_declined_fix_waits_from_when_it_came_back(self):   # 12
        reader = account("reader@example.org")
        old = timezone.now() - datetime.timedelta(days=20)
        m = ReaderMessage.objects.create(user=reader, kind="suggestion", verse="JHN.1.1", language="fr", text="x",
                                         returned_at=timezone.now())
        ReaderMessage.objects.filter(id=m.id).update(created_at=old)
        listed = self.admin.get("/api/admin/inbox/").json()["messages"]
        self.assertEqual((listed[0]["age_days"], listed[0]["waiting"]), (0, False))
        from staff import alerts
        self.assertIsNone(alerts._inbox_problem())
        r = self.admin.patch(f"/api/admin/inbox/{m.id}/", {"status": "fixing"}, format="json")
        self.assertEqual(r.status_code, 400)
