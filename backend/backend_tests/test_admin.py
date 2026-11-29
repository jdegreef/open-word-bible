"""The admin (staff/) and reader messages (feedback/): who may open what,
the progress numbers, the team, accounts, the inbox, jobs and team email."""
import http.client
import io
import json
import re
import zipfile
import shutil
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.core.management import CommandError, call_command
from django.db import OperationalError, connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import ApiToken, Mark, Role, new_secret
from feedback.models import ReaderMessage
from owb import languages
from staff import articles as staff_articles
from staff import github as staff_github
from staff import jobs as staff_jobs
from staff import overlap as staff_overlap
from staff.models import AdminAction, Broadcast
from staff.permissions import AREAS
from staff.verses import covers
from texts.models import Edition, Verse, Word
from translation import counts
from translation.models import ContentFile, Decision, ImportRun, Rendering, ReviewEvent, Sentence

SITE = "https://openwordbible.org"
User = get_user_model()
K = Role.Kind


def admin_routes():
    """(path pattern, view) for every /api/admin/ endpoint."""
    staff = next(p for p in get_resolver().url_patterns if str(p.pattern) == "api/admin/")
    return [(str(p.pattern), p.callback) for p in staff.url_patterns]


def account(email, *roles):
    user = User.objects.create(username=email, email=email)
    for kind, *language in roles:
        Role.objects.create(user=user, kind=kind, language=language[0] if language else "")
    return user


def client_for(user):
    secret, key_hash = new_secret()
    ApiToken.objects.create(user=user, key_hash=key_hash)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {secret}")
    return client


def sentence(record_id, langs=("en",), status="ai_draft", edition=None):
    edition = edition or Edition.objects.get_or_create(
        code="sblgnt", defaults=dict(name="SBLGNT", language="grc", kind="original", licence="CC BY 4.0",
                                     source="sblgnt", source_commit="0" * 40))[0]
    book, chapter, verse, _ = record_id.split(".")
    s = Sentence.objects.create(record_id=record_id, book=book, chapter=int(chapter), verse=int(verse),
                                number=1, refs=[record_id.rsplit(".", 1)[0]], source_edition=edition,
                                source_text_id="SBLGNT@v1.2", tokens=[], literal_gloss="x", status=status)
    for lang in langs:
        for level in "LBR":
            Rendering.objects.create(sentence=s, language=lang, level=level, text="x")
    # import_content keeps the drafted counts as it saves; so does this.
    counts.recount([book])
    return s


@override_settings(OWB_SITE_URL=SITE, CORS_ALLOWED_ORIGINS=[SITE], OWB_SUPER_ADMIN_EMAILS=[],
                   OWB_GITHUB_TOKEN="", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AdminTestCase(TestCase):
    def setUp(self):
        self.boss = account("boss@example.org", (K.SUPER_ADMIN,))
        self.admin = client_for(self.boss)


class AccessTest(AdminTestCase):
    def test_every_admin_endpoint_names_an_area(self):
        routes = admin_routes()
        self.assertGreater(len(routes), 10)
        for pattern, view in routes:
            self.assertIn(getattr(view, "admin_area", None), AREAS, f"{pattern} has no admin area")

    def test_signed_out_is_401_and_a_reader_is_403_everywhere(self):
        reader = client_for(account("reader@example.org"))
        for pattern, view in admin_routes():
            path = "/api/admin/" + pattern.replace("<str:code>", "JHN").replace("<int:message_id>", "1") \
                .replace("<int:user_id>", "1").replace("<int:role_id>", "1") \
                .replace("<int:assignment_id>", "1").replace("<int:event_id>", "1")
            allowed = [m.lower() for m in view.cls().allowed_methods if m not in ("OPTIONS",)]
            method = allowed[0]
            self.assertEqual(getattr(APIClient(), method)(path).status_code, 401, path)
            self.assertEqual(getattr(reader, method)(path).status_code, 403, path)

    def test_roles_open_their_areas(self):
        cases = {
            K.EDITOR: ["overview", "export", "inbox"],
            K.REPORTING: ["overview", "export"],
            K.USERS: ["overview", "export", "users"],
            K.EMAIL: ["overview", "export", "email"],
            K.SUPER_ADMIN: list(AREAS),
        }
        for kind, expected in cases.items():
            user = account(f"{kind}@example.org", (kind,))
            me = client_for(user).get("/api/me").json()
            self.assertEqual(me["admin"], expected, kind)
        reviewer = account("fr@example.org", (K.LANGUAGE_REVIEWER, "fr"))
        self.assertEqual(client_for(reviewer).get("/api/me").json()["admin"], ["overview", "export", "review"])
        self.assertEqual(client_for(account("r@example.org")).get("/api/me").json()["admin"], [])

    def test_a_failing_endpoint_answers_json_with_a_request_id(self):
        with mock.patch("staff.progress._coverage", side_effect=RuntimeError("boom")), \
                self.assertLogs("staff.permissions", "ERROR") as logged:
            r = self.admin.get("/api/admin/coverage/?q=private")
        self.assertEqual(r.status_code, 500)
        body = r.json()
        self.assertEqual(body["code"], "server_error")
        self.assertRegex(body["request_id"], r"^[0-9a-f]{8}$")
        self.assertEqual(r["X-Request-Id"], body["request_id"])
        self.assertIn(body["request_id"], logged.output[0])
        self.assertNotIn("private", logged.output[0])   # no query strings in the log

    def test_a_query_the_database_stopped_is_a_503_timeout(self):
        error = OperationalError("canceling statement due to statement timeout")
        with mock.patch("staff.progress._coverage", side_effect=error), self.assertLogs("staff.permissions", "ERROR"):
            r = self.admin.get("/api/admin/coverage/")
        self.assertEqual((r.status_code, r.json()["code"]), (503, "timeout"))

    def test_api_errors_keep_their_own_answers(self):
        self.assertEqual(self.admin.get("/api/admin/books/XYZ/").status_code, 404)

    def test_an_editor_cannot_open_the_team(self):
        editor = client_for(account("ed@example.org", (K.EDITOR,)))
        self.assertEqual(editor.get("/api/admin/inbox/").status_code, 200)
        self.assertEqual(editor.get("/api/admin/team/").status_code, 403)
        self.assertEqual(editor.get("/api/admin/users/").status_code, 403)


class ProgressTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        for v in range(1, 4):
            sentence(f"PHM.1.{v}.s1", ("en", "fr"))   # Philemon: one chapter, so wholly drafted
        sentence("JHN.1.1.s1", ("en",))
        sentence("JHN.1.2.s1", ("en", "fr"))
        Decision.objects.create(sentence=Sentence.objects.get(record_id="JHN.1.2.s1"), key="r-fr-1", order=0,
                                layer="rendering", language="fr", category="word_choice", choice="x",
                                reason="x", uncertain=True)

    def test_coverage(self):
        books = {b["code"]: b for b in self.admin.get("/api/admin/coverage/").json()["books"]}
        self.assertEqual(len(books), 66)
        self.assertEqual(books["PHM"]["languages"]["en"]["state"], "drafted")
        self.assertEqual(books["PHM"]["languages"]["fr"]["state"], "drafted")
        self.assertEqual(books["PHM"]["languages"]["es"]["state"], "none")
        self.assertEqual(books["JHN"]["languages"]["en"]["state"], "partial")   # 1 of 21 chapters
        self.assertEqual(books["JHN"]["languages"]["fr"], {"sentences": 1, "state": "partial"})
        self.assertEqual(books["JHN"]["statuses"], {"ai_draft": 2})
        self.assertEqual(books["GEN"]["sentences"], 0)

    def test_coverage_reads_the_drafted_counts_not_the_renderings(self):
        # Counting every rendering in the request made Coverage fail with a
        # 500 once the table outgrew the database's memory.
        with CaptureQueriesContext(connection) as queries:
            books = self.admin.get("/api/admin/coverage/").json()["books"]
        self.assertFalse([q["sql"] for q in queries if Rendering._meta.db_table in q["sql"]])
        self.assertEqual(next(b for b in books if b["code"] == "JHN")["languages"]["fr"]["sentences"], 1)
        sentence("JHN.1.3.s1", ("en", "fr"))
        books = self.admin.get("/api/admin/coverage/").json()["books"]
        self.assertEqual(next(b for b in books if b["code"] == "JHN")["languages"]["fr"]["sentences"], 2)

    def test_languages(self):
        data = self.admin.get("/api/admin/languages/").json()
        fr = next(row for row in data["languages"] if row["code"] == "fr")
        self.assertEqual((fr["sentences"], fr["of"], fr["books_drafted"], fr["books_partial"]), (4, 5, 1, 1))
        self.assertEqual(fr["uncertain"], 1)
        self.assertEqual(fr["style_brief"], "docs/french-style.md")

    def test_book(self):
        data = self.admin.get("/api/admin/books/jhn/").json()
        self.assertEqual(len(data["chapters"]), 21)
        self.assertEqual(data["chapters"][0]["sentences"], 2)
        self.assertEqual(data["chapters"][0]["languages"]["fr"], 1)
        self.assertEqual(data["uncertain"], {"fr": 1})
        self.assertEqual(self.admin.get("/api/admin/books/XYZ/").status_code, 404)

    def test_overview(self):
        ReaderMessage.objects.create(user=self.boss, kind="question", verse="JHN.1.1", language="en", text="Why?")
        account("pending@example.org", (K.EDITOR,))
        data = self.admin.get("/api/admin/overview/").json()
        self.assertEqual(data["totals"]["sentences"], 5)
        self.assertEqual(data["totals"]["books_drafted"], 1)
        keys = {a["key"]: a["count"] for a in data["attention"]}
        self.assertEqual(keys["inbox"], 1)
        self.assertEqual(keys["books"], 64)
        self.assertEqual(keys["invites"], 2)   # boss has never signed in either
        # Someone with reporting only sees nothing about the inbox or the team.
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        keys = {a["key"] for a in reporter.get("/api/admin/overview/").json()["attention"]}
        self.assertNotIn("inbox", keys)
        self.assertNotIn("invites", keys)

    def test_health_lists_import_runs(self):
        with self.assertRaises(CommandError):
            call_command("import_content", str(settings.REPO_ROOT / "content" / "PHM" / "PHM.1.json"),
                         stdout=io.StringIO(),
                         stderr=io.StringIO())
        run = ImportRun.objects.get()
        self.assertTrue(run.finished_at)
        self.assertIn("not in the database", run.error)
        with mock.patch("staff.progress._ci_status", return_value=None):
            data = self.admin.get("/api/admin/health/").json()
        self.assertFalse(data["imports"][0]["ok"])
        self.assertEqual(data["sentences"], 5)
        self.assertEqual(data["editions"][0]["code"], "sblgnt")

    def test_engagement_counts_only(self):
        reader = account("reader@example.org")
        Mark.objects.create(user=reader, verse="JHN.3.16", bookmark=True, lang="en", updated_at=1)
        Mark.objects.create(user=reader, verse="JHN.3.17", highlight="yellow", lang="en", updated_at=1)
        data = self.admin.get("/api/admin/engagement/").json()
        self.assertEqual(data["marks"], {"bookmarks": 1, "highlights": 1, "readers": 1})
        self.assertEqual(data["marks_by_book"], [{"code": "JHN", "name": "John", "marks": 2}])
        self.assertNotIn("reader@example.org", json.dumps(data))


class TeamTest(AdminTestCase):
    def test_grant_invites_and_logs(self):
        r = self.admin.post("/api/admin/team/", {"email": "New@Example.org", "kind": "language_reviewer",
                                                 "language": "fr"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["invited"])
        self.assertEqual(mail.outbox[-1].to, ["new@example.org"])
        self.assertIn(f"{SITE}/login/?redirect=/admin/", mail.outbox[-1].body)
        role = Role.objects.get(user__username="new@example.org")
        self.assertEqual((role.kind, role.language, role.granted_by), ("language_reviewer", "fr", self.boss))
        self.assertEqual(AdminAction.objects.filter(action="role.grant").count(), 1)
        again = self.admin.post("/api/admin/team/", {"email": "new@example.org", "kind": "language_reviewer",
                                                     "language": "fr"}, format="json")
        self.assertEqual(again.status_code, 409)

    def test_grant_checks_the_language(self):
        for body in ({"email": "a@example.org", "kind": "editor", "language": "fr"},
                     {"email": "a@example.org", "kind": "scholar_reviewer"},
                     {"email": "a@example.org", "kind": "super_admin"},
                     {"email": "nope", "kind": "editor"}):
            self.assertEqual(self.admin.post("/api/admin/team/", body, format="json").status_code, 400, body)
        self.assertFalse(User.objects.filter(username="a@example.org").exists())

    def test_revoke(self):
        user = account("ed@example.org", (K.EDITOR,))
        role = user.roles.get()
        self.assertEqual(self.admin.delete(f"/api/admin/team/roles/{role.id}/").status_code, 204)
        self.assertFalse(Role.objects.filter(id=role.id).exists())
        boss_role = self.boss.roles.get()
        self.assertEqual(self.admin.delete(f"/api/admin/team/roles/{boss_role.id}/").status_code, 400)
        data = self.admin.get("/api/admin/activity/").json()
        self.assertEqual(data["actions"][0]["action"], "role.revoke")

    def test_the_activity_log_pages_in_its_own_order_and_filters(self):
        # Ids that don't follow the times (an import of old actions, a clock
        # change), and some actions at the same moment.
        start = timezone.now()
        for i in range(120):
            a = AdminAction.objects.create(actor_email="ed@example.org" if i % 3 else "boss@example.org",
                                           action="message.reply" if i % 2 else "role.grant", target=str(i))
            AdminAction.objects.filter(id=a.id).update(created_at=start - timedelta(minutes=(i * 7) % 120 // 2))
        expected = list(AdminAction.objects.order_by("-created_at", "-id").values_list("id", flat=True))
        seen, before = [], ""
        while True:
            d = self.admin.get("/api/admin/activity/" + (f"?before={before}" if before else "")).json()
            seen += [a["id"] for a in d["actions"]]
            if not d["more"]:
                break
            before = d["actions"][-1]["id"]
        self.assertEqual(seen, expected)
        d = self.admin.get("/api/admin/activity/?by=ED@example.org&kind=message").json()
        self.assertTrue(d["actions"])
        self.assertTrue(all(a["actor"] == "ed@example.org" and a["action"] == "message.reply" for a in d["actions"]))
        self.assertEqual((d["people"], d["kinds"]), (["boss@example.org", "ed@example.org"], ["message", "role"]))

    def test_team_lists_members_and_grantable_roles(self):
        account("ed@example.org", (K.EDITOR,), (K.LANGUAGE_REVIEWER, "en"))
        data = self.admin.get("/api/admin/team/").json()
        self.assertEqual([m["email"] for m in data["members"]], ["boss@example.org", "ed@example.org"])
        self.assertEqual(len(data["members"][1]["roles"]), 2)
        self.assertNotIn("super_admin", [g["kind"] for g in data["grantable"]])

    def test_resend(self):
        account("ed@example.org", (K.EDITOR,))
        r = self.admin.post("/api/admin/team/invite/", {"email": "ed@example.org"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(mail.outbox[-1].to, ["ed@example.org"])
        r = self.admin.post("/api/admin/team/invite/", {"email": "nobody@example.org"}, format="json")
        self.assertEqual(r.status_code, 404)


class UsersTest(AdminTestCase):
    def test_list_search_and_detail(self):
        reader = account("reader@example.org")
        reader.first_name = "Ruth"
        reader.save()
        Mark.objects.create(user=reader, verse="RUT.1.16", bookmark=True, updated_at=1)
        viewer = client_for(account("helper@example.org", (K.USERS,)))
        data = viewer.get("/api/admin/users/?q=ruth").json()
        self.assertEqual([u["email"] for u in data["users"]], ["reader@example.org"])
        self.assertEqual(data["users"][0]["marks"], 1)
        team = viewer.get("/api/admin/users/?role=any").json()
        self.assertEqual({u["email"] for u in team["users"]}, {"boss@example.org", "helper@example.org"})
        detail = viewer.get(f"/api/admin/users/{reader.id}/").json()
        self.assertEqual(detail["marks"], {"bookmarks": 1, "highlights": 0})
        self.assertFalse(detail["can_delete"])
        # Only a super admin deletes.
        self.assertEqual(viewer.delete(f"/api/admin/users/{reader.id}/").status_code, 403)
        self.assertEqual(self.admin.delete(f"/api/admin/users/{reader.id}/").status_code, 204)
        self.assertFalse(User.objects.filter(username="reader@example.org").exists())
        self.assertEqual(AdminAction.objects.get(action="user.delete").target, "reader@example.org")

    def test_super_admins_and_yourself_are_not_deleted_here(self):
        other = account("boss2@example.org", (K.SUPER_ADMIN,))
        self.assertEqual(self.admin.delete(f"/api/admin/users/{other.id}/").status_code, 400)
        self.assertEqual(self.admin.delete(f"/api/admin/users/{self.boss.id}/").status_code, 400)

    def test_sign_out_everywhere(self):
        reader = account("reader@example.org")
        client_for(reader)
        client_for(reader)
        r = self.admin.post(f"/api/admin/users/{reader.id}/sign-out/")
        self.assertEqual(r.json(), {"signed_out": 2})
        self.assertFalse(ApiToken.objects.filter(user=reader).exists())

    def test_deactivate_and_reactivate(self):
        reader = account("reader@example.org")
        device = client_for(reader)
        self.assertTrue(self.admin.get(f"/api/admin/users/{reader.id}/").json()["can_deactivate"])
        r = self.admin.patch(f"/api/admin/users/{reader.id}/", {"active": False}, format="json")
        self.assertEqual(r.status_code, 200)
        reader.refresh_from_db()
        self.assertFalse(reader.is_active)
        self.assertFalse(ApiToken.objects.filter(user=reader).exists())   # signed out everywhere
        self.assertEqual(device.get("/api/me").status_code, 401)
        self.assertTrue(User.objects.filter(id=reader.id).exists())        # kept, unlike delete
        self.assertEqual(AdminAction.objects.get(action="user.deactivate").target, "reader@example.org")
        self.admin.patch(f"/api/admin/users/{reader.id}/", {"active": True}, format="json")
        reader.refresh_from_db()
        self.assertTrue(reader.is_active)

    def test_who_may_deactivate_whom(self):
        other_boss = account("boss2@example.org", (K.SUPER_ADMIN,))
        r = self.admin.patch(f"/api/admin/users/{other_boss.id}/", {"active": False}, format="json")
        self.assertEqual((r.status_code, r.json()["code"]), (400, "super_admin"))
        r = self.admin.patch(f"/api/admin/users/{self.boss.id}/", {"active": False}, format="json")
        self.assertEqual(r.status_code, 400)
        reader = account("reader@example.org")
        users = client_for(account("users@example.org", (K.USERS,)))
        self.assertFalse(users.get(f"/api/admin/users/{reader.id}/").json()["can_deactivate"])
        path = f"/api/admin/users/{reader.id}/"
        self.assertEqual(users.patch(path, {"active": False}, format="json").status_code, 403)
        self.assertEqual(self.admin.patch(path, {"active": "no"}, format="json").status_code, 400)
        reader.refresh_from_db()
        self.assertTrue(reader.is_active)

    def test_the_users_role_signs_out_readers_but_not_the_team(self):
        users = client_for(account("users@example.org", (K.USERS,)))
        reader = account("reader@example.org")
        client_for(reader)
        self.assertTrue(users.get(f"/api/admin/users/{reader.id}/").json()["can_sign_out"])
        self.assertEqual(users.post(f"/api/admin/users/{reader.id}/sign-out/").json(), {"signed_out": 1})
        # A super admin (or any member of the team) stays signed in.
        self.assertFalse(users.get(f"/api/admin/users/{self.boss.id}/").json()["can_sign_out"])
        r = users.post(f"/api/admin/users/{self.boss.id}/sign-out/")
        self.assertEqual((r.status_code, r.json()["code"]), (403, "forbidden"))
        self.assertTrue(ApiToken.objects.filter(user=self.boss).exists())
        editor = account("ed@example.org", (K.EDITOR,))
        client_for(editor)
        self.assertEqual(users.post(f"/api/admin/users/{editor.id}/sign-out/").status_code, 403)
        # A super admin may.
        self.assertEqual(self.admin.post(f"/api/admin/users/{editor.id}/sign-out/").json(), {"signed_out": 1})


class MessagesTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.reader_user = account("reader@example.org")
        self.reader = client_for(self.reader_user)

    def send(self, **body):
        body = {"kind": "suggestion", "verse": "JHN.1.1", "lang": "fr", "level": "B",
                "text": "La Parole ?", **body}
        return self.reader.post("/api/messages", body, format="json")

    def test_a_reader_sends_and_sees_their_messages(self):
        self.assertEqual(APIClient().post("/api/messages", {}, format="json").status_code, 401)
        self.assertEqual(self.send().status_code, 201)
        for bad in ({"verse": "JHN.1"}, {"verse": "XYZ.1.1"}, {"kind": "praise"}, {"text": " "},
                    {"text": "x" * 2001}):
            self.assertEqual(self.send(**bad).status_code, 400, bad)
        mine = self.reader.get("/api/messages").json()
        self.assertEqual([m["verse"] for m in mine], ["JHN.1.1"])

    def test_a_reader_sends_a_sentence_check(self):
        # A check is a message for editors, never an approval.
        text = "Literal follows the original: yes\nMeaning decisions right: not sure"
        self.assertEqual(self.send(kind="check", text=text).status_code, 201)
        m = ReaderMessage.objects.get(user=self.reader_user)
        self.assertEqual((m.kind, m.text), ("check", text))
        self.assertFalse(ReviewEvent.objects.exists())

    def test_a_reader_offers_to_review_a_book(self):
        # The review board's offer: the layer goes in language, the book's first verse in verse.
        self.assertEqual(self.send(kind="offer", lang="grc", text="Offer to review John").status_code, 201)
        self.assertEqual(self.send(kind="offer", lang="xx", text="Offer").status_code, 400)
        m = ReaderMessage.objects.get(user=self.reader_user)
        self.assertEqual((m.kind, m.language, m.verse), ("offer", "grc", "JHN.1.1"))

    def test_the_review_board_counts_books_and_names_no_one(self):
        from staff.models import ReviewAssignment
        for rid in ("JHN.3.1.s1", "JHN.3.2.s1"):
            sentence(rid, ("en", "fr"))
        cache.clear()
        board = APIClient().get("/api/review-board").json()["layers"]
        self.assertEqual(board["fr"]["JHN"], {"sentences": 2, "approved": 0, "taken": False})
        self.assertEqual(board["grc"]["JHN"]["sentences"], 2)
        ReviewAssignment.objects.create(layer="fr", book="JHN", assignee=self.reader_user)
        cache.clear()
        board = APIClient().get("/api/review-board").json()
        self.assertTrue(board["layers"]["fr"]["JHN"]["taken"])
        self.assertNotIn("reader@example.org", json.dumps(board))
        cache.clear()

    def test_rate_limit(self):
        for _ in range(10):
            self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 429)

    def test_an_editor_answers_by_email_once(self):
        self.send()
        editor_user = account("ed@example.org", (K.EDITOR,))
        editor_user.first_name = "Priscilla"
        editor_user.save()
        editor = client_for(editor_user)
        data = editor.get("/api/admin/inbox/").json()
        self.assertEqual(data["counts"]["new"], 1)
        m = data["messages"][0]
        self.assertEqual((m["verse_label"], m["from"]["email"]), ("John 1:1", "reader@example.org"))
        self.assertEqual(m["url"], f"{SITE}/fr/jhn/1/#v1")
        r = editor.patch(f"/api/admin/inbox/{m['id']}/", {"reply": "Merci ! Bonne question."}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "answered")
        self.assertEqual(mail.outbox[-1].to, ["reader@example.org"])
        self.assertIn("Priscilla replied", mail.outbox[-1].body)
        self.assertIn("> La Parole ?", mail.outbox[-1].body)
        again = editor.patch(f"/api/admin/inbox/{m['id']}/", {"reply": "Again"}, format="json")
        self.assertEqual(again.status_code, 400)
        r = editor.patch(f"/api/admin/inbox/{m['id']}/", {"status": "done"}, format="json")
        self.assertEqual(r.json()["status"], "done")
        self.assertEqual(editor.get("/api/admin/inbox/?status=done").json()["total"], 1)
        self.assertEqual(self.reader.get("/api/messages").json()[0]["reply"], "Merci ! Bonne question.")

    def test_answering_needs_a_reply(self):
        self.send()
        m = ReaderMessage.objects.get()
        r = self.admin.patch(f"/api/admin/inbox/{m.id}/", {"status": "answered"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.admin.patch(f"/api/admin/inbox/{m.id}/", {"status": "declined", "note": "duplicate"},
                             format="json")
        self.assertEqual(r.json()["status"], "declined")


class JobsTest(AdminTestCase):
    def test_not_configured(self):
        with mock.patch.object(staff_jobs, "open_jobs", return_value=[]):
            data = self.admin.get("/api/admin/jobs/").json()
        self.assertFalse(data["configured"])
        r = self.admin.post("/api/admin/jobs/", {"book": "EZK", "languages": ["en"]}, format="json")
        self.assertEqual(r.status_code, 503)

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_file_a_job(self):
        sentence("PHM.1.1.s1", ("en",))
        calls = []

        def github(path, method="GET", body=None, stop=None):
            calls.append((path, method, body))
            if method == "POST":
                return {"number": 7, "html_url": "https://github.com/x/y/issues/7"}
            return [{"number": 5, "title": "t", "html_url": "u", "created_at": "2026-10-15T00:00:00Z",
                     "body": 'x\n<!-- drafting-job {"book": "EZK", "languages": ["en"]} -->'}]
        with mock.patch("staff.github.call", side_effect=github):
            self.assertEqual(self.admin.get("/api/admin/jobs/").json()["jobs"][0]["book"], "EZK")
            dup = self.admin.post("/api/admin/jobs/", {"book": "EZK", "languages": ["en"]}, format="json")
            self.assertEqual(dup.json()["code"], "duplicate")
            first = self.admin.post("/api/admin/jobs/", {"book": "DAN", "languages": ["fr"]}, format="json")
            self.assertEqual(first.json()["code"], "english_first")
            done = self.admin.post("/api/admin/jobs/", {"book": "PHM", "languages": ["en"]}, format="json")
            self.assertEqual(done.json()["code"], "already_drafted")
            r = self.admin.post("/api/admin/jobs/", {"book": "PHM", "languages": ["fr", "es"], "note": "Soon"},
                                format="json")
        self.assertEqual(r.status_code, 201, r.content)
        path, method, body = calls[-1]
        self.assertEqual((path, method, body["labels"]), ("issues", "POST", ["drafting-job"]))
        self.assertEqual(body["title"], "Draft Philemon in Spanish, French")
        self.assertIn('<!-- drafting-job {"book": "PHM", "languages": ["es", "fr"]} -->', body["body"])
        self.assertEqual(AdminAction.objects.get(action="job.file").target, "#7 PHM")

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_the_same_job_sent_twice_is_filed_once(self):
        cache.clear()
        sentence("PHM.1.1.s1", ("en",))
        filed = []

        def github(path, method="GET", body=None, stop=None):
            if method == "POST":
                filed.append(body["title"])
                return {"number": 7, "html_url": "https://github.com/x/y/issues/7"}
            return []
        job = {"book": "PHM", "languages": ["fr"]}
        with mock.patch("staff.github.call", side_effect=github):
            first = self.admin.post("/api/admin/jobs/", job, format="json", HTTP_IDEMPOTENCY_KEY="k1")
            again = self.admin.post("/api/admin/jobs/", job, format="json", HTTP_IDEMPOTENCY_KEY="k1")
            # A refused change frees its key: fixed and sent again, it goes through.
            bad = self.admin.post("/api/admin/jobs/", {"book": "PHM"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
            retry = self.admin.post("/api/admin/jobs/", {"book": "PHM"}, format="json", HTTP_IDEMPOTENCY_KEY="k2")
            # Another account's key is its own.
            other = client_for(account("boss2@example.org", (K.SUPER_ADMIN,)))
            theirs = other.post("/api/admin/jobs/", job, format="json", HTTP_IDEMPOTENCY_KEY="k1")
        self.assertEqual(first.status_code, 201)
        self.assertEqual((again.status_code, again.json()["code"]), (409, "duplicate"))
        self.assertEqual((bad.status_code, retry.status_code), (400, 400))
        self.assertEqual(theirs.status_code, 201)
        self.assertEqual(len(filed), 2)


class EmailTest(AdminTestCase):
    def test_test_then_send_to_a_role(self):
        account("ed1@example.org", (K.EDITOR,))
        account("ed2@example.org", (K.EDITOR,))
        account("reader@example.org")
        sender = client_for(account("mail@example.org", (K.EMAIL,)))
        data = sender.get("/api/admin/emails/").json()
        counts = {a["key"]: a["count"] for a in data["audiences"]}
        self.assertEqual((counts["team"], counts["editor"]), (4, 2))
        body = {"subject": "Hello team", "body": "News.", "audience": "editor"}
        r = sender.post("/api/admin/emails/", {**body, "test": True}, format="json")
        self.assertEqual(r.json(), {"test": True, "sent": 1})
        self.assertEqual((mail.outbox[-1].to, mail.outbox[-1].subject), (["mail@example.org"], "[Test] Hello team"))
        self.assertFalse(Broadcast.objects.exists())
        r = sender.post("/api/admin/emails/", body, format="json")
        self.assertEqual(r.json()["sent"], 2)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox[1:]), ["ed1@example.org", "ed2@example.org"])
        self.assertIn("Open Word Bible team (editors)", mail.outbox[-1].body)
        self.assertEqual(Broadcast.objects.get().recipients, 2)

    def test_validation(self):
        for body in ({"subject": "", "body": "x", "audience": "team"},
                     {"subject": "a\nb", "body": "x", "audience": "team"},
                     {"subject": "s", "body": "", "audience": "team"},
                     {"subject": "s", "body": "x", "audience": "readers"}):
            self.assertEqual(self.admin.post("/api/admin/emails/", body, format="json").status_code, 400, body)


class VerseTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.s1 = sentence("JHN.1.1.s1", ("en", "fr"))
        self.s2 = sentence("JHN.1.2.s1", ("en",))
        Decision.objects.create(sentence=self.s1, key="m1", order=0, layer="meaning", category="allusion",
                                choice="In the beginning", reason="Genesis 1:1", footnote=True)
        ContentFile.objects.create(path="content/JHN/JHN.1.1-18.json", digest="x")
        ContentFile.objects.create(path="content/JHN/JHN.3.json", digest="x")

    def test_covers(self):
        self.assertTrue(covers("content/JHN/JHN.3.json", 3, 16))
        self.assertFalse(covers("content/JHN/JHN.3.json", 4, 1))
        self.assertTrue(covers("content/JHN/JHN.1.1-18.json", 1, 18))
        self.assertFalse(covers("content/JHN/JHN.1.1-18.json", 1, 19))
        self.assertTrue(covers("content/JHN/JHN.7.53-8.11.json", 8, 2))
        self.assertTrue(covers("content/JHN/JHN.7.53-8.11.json", 7, 53))
        self.assertFalse(covers("content/JHN/JHN.7.53-8.11.json", 7, 52))
        self.assertTrue(covers("content/1JN/1JN.1.json", 1, 1))

    def test_a_verse_whole(self):
        ReaderMessage.objects.create(user=self.boss, kind="question", verse="JHN.1.1", language="fr", text="?")
        data = self.admin.get("/api/admin/verses/jhn.1.1/").json()
        self.assertEqual((data["verse"], data["label"]), ("JHN.1.1", "John 1:1"))
        record = data["records"][0]
        self.assertEqual(record["id"], "JHN.1.1.s1")
        self.assertEqual(sorted(record["renderings"]), ["en", "fr"])
        self.assertEqual(record["decisions"][0]["choice"], "In the beginning")
        self.assertEqual(data["files"], {"JHN.1.1.s1": "content/JHN/JHN.1.1-18.json"})
        self.assertEqual(data["neighbours"], [None, "JHN.1.2"])
        self.assertEqual(len(data["messages"]), 1)
        # Whom its messages can be assigned to, as the inbox lists them.
        self.assertEqual([u["email"] for u in data["team"]], ["boss@example.org"])
        # Reporting sees the text, not who wrote in.
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        self.assertNotIn("messages", reporter.get("/api/admin/verses/JHN.1.1/").json())
        self.assertEqual(self.admin.get("/api/admin/verses/nonsense/").status_code, 404)

    def test_find(self):
        self.assertEqual(self.admin.get("/api/admin/verses/?q=JHN.1.2").json(), {"verse": "JHN.1.2"})
        self.assertEqual(self.admin.get("/api/admin/verses/?q=no such").status_code, 400)


class FixTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.s = sentence("JHN.1.1.s1", ("en", "fr"))
        ContentFile.objects.create(path="content/JHN/JHN.1.1-18.json", digest="x")
        self.body = {"record": "JHN.1.1.s1", "verse": "JHN.1.1", "language": "fr", "levels": ["B", "R"],
                     "change": "Use la Parole", "reason": "Readers hear grammar in le Verbe"}

    def test_not_configured_and_only_for_the_inbox(self):
        self.assertEqual(self.admin.post("/api/admin/fixes/", self.body, format="json").status_code, 503)
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        self.assertEqual(reporter.post("/api/admin/fixes/", self.body, format="json").status_code, 403)

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_file_a_fix_from_a_reader_message(self):
        reader = account("reader@example.org")
        message = ReaderMessage.objects.create(user=reader, kind="suggestion", verse="JHN.1.1", language="fr",
                                               text="La Parole, s'il vous plaît")
        calls = []

        def github(path, method="GET", body=None, stop=None):
            calls.append((path, method, body))
            if method == "POST":
                return {"number": 9, "html_url": "https://github.com/x/y/issues/9"}
            return [{"number": 9, "title": "t", "html_url": "u", "created_at": "2026-10-16T00:00:00Z",
                     "body": 'x\n<!-- fix-request {"record": "JHN.1.1.s1", "verse": "JHN.1.1", "language": "fr"} -->'}]
        editor = client_for(account("ed@example.org", (K.EDITOR,)))
        with mock.patch("staff.github.call", side_effect=github):
            bad = editor.post("/api/admin/fixes/", {**self.body, "language": "es"}, format="json")
            self.assertEqual(bad.json()["code"], "not_drafted")
            r = editor.post("/api/admin/fixes/", {**self.body, "message": message.id}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
            listed = editor.get("/api/admin/fixes/").json()
        self.assertEqual(listed["fixes"][0]["record"], "JHN.1.1.s1")
        path, method, body = calls[-2]
        self.assertEqual((path, method, body["labels"]), ("issues", "POST", ["fix-request"]))
        self.assertEqual(body["title"], "Fix John 1:1 (French): Use la Parole")
        self.assertIn("**File:** `content/JHN/JHN.1.1-18.json`", body["body"])
        self.assertIn("- Balanced: x", body["body"])
        self.assertNotIn("- Literal:", body["body"])
        # The issue is public: the reader's message is named, never quoted,
        # and the editor is named without their address.
        self.assertNotIn("La Parole, s'il vous plaît", body["body"])
        self.assertIn(f"Prompted by a reader's suggestion (admin inbox #{message.id}).", body["body"])
        self.assertIn("Requested in the admin by an editor.", body["body"])
        self.assertNotIn("ed@example.org", body["body"])
        self.assertIn(f'"message": {message.id}', body["body"])
        message.refresh_from_db()
        self.assertEqual(message.note, "Fix requested: #9")
        self.assertEqual((message.status, message.fix_issue), ("fixing", 9))   # awaiting the fix, not an editor
        action = AdminAction.objects.get(action="fix.request")
        self.assertEqual((action.target, action.detail["verse"]), ("#9 JHN.1.1.s1", "JHN.1.1"))
        # The inspector lists it.
        fixes = editor.get("/api/admin/verses/JHN.1.1/").json()["fixes"]
        self.assertEqual(fixes[0]["number"], 9)
        # Who filed it: the address for its filer and super admins, a name for anyone else.
        self.assertEqual(fixes[0]["by"], "ed@example.org")
        self.assertEqual(self.admin.get("/api/admin/verses/JHN.1.1/").json()["fixes"][0]["by"], "ed@example.org")
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        self.assertEqual(reporter.get("/api/admin/verses/JHN.1.1/").json()["fixes"][0]["by"], "A team member")
        User.objects.filter(username="ed@example.org").update(first_name="Ed")
        self.assertEqual(reporter.get("/api/admin/verses/JHN.1.1/").json()["fixes"][0]["by"], "Ed")

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_input_that_is_not_what_was_asked_for_is_a_400(self):
        editor = client_for(account("ed@example.org", (K.EDITOR,)))
        with mock.patch("staff.github.call", side_effect=AssertionError("nothing filed")):
            r = editor.post("/api/admin/fixes/", {**self.body, "message": "abc"}, format="json")
            self.assertEqual((r.status_code, r.json()["code"]), (400, "invalid"))
            for body in ({"book": "PHM", "languages": "fr"}, {"book": "PHM", "languages": [{"x": 1}]}):
                r = self.admin.post("/api/admin/jobs/", body, format="json")
                self.assertEqual((r.status_code, r.json()["code"]), (400, "invalid"), body)
            r = self.admin.post("/api/admin/jobs/bulk/", {"languages": ["fr"], "books": 5, "dry_run": True},
                                format="json")
            self.assertEqual((r.status_code, r.json()["code"]), (400, "invalid"))
            r = self.admin.post("/api/admin/articles/", {"language": "fr", "slugs": [["x"]]}, format="json")
            self.assertEqual((r.status_code, r.json()["code"]), (400, "invalid"))

    def test_a_marker_is_read_only_when_it_is_an_object_and_never_replaces_the_issue(self):
        def issue(marker):
            return {"number": 5, "title": "Draft", "html_url": "https://github.com/x/y/issues/5",
                    "created_at": "2026-11-01T00:00:00Z", "body": f"text\n<!-- drafting-job {marker} -->"}
        self.assertEqual(staff_jobs.marker(issue('{"book": "JHN"}'), "drafting-job"), {"book": "JHN"})
        for junk in ("[1, 2]", '"JHN"', "not json", "null"):
            self.assertEqual(staff_jobs.marker(issue(junk), "drafting-job"), {}, junk)
        hijack = issue('{"book": "JHN", "url": "https://elsewhere.example", "number": 1}')
        with mock.patch("staff.github.call", return_value=[hijack]):
            job = staff_jobs.open_jobs()[0]
        self.assertEqual((job["book"], job["url"], job["number"]), ("JHN", "https://github.com/x/y/issues/5", 5))

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_file_word_links(self):
        calls = []

        def github(path, method="GET", body=None, stop=None):
            calls.append((path, method, body))
            return {"number": 10, "html_url": "https://github.com/x/y/issues/10"}
        editor = client_for(account("ed@example.org", (K.EDITOR,)))
        links = {"record": "JHN.1.1.s1", "verse": "JHN.1.1", "language": "fr", "levels": ["B"],
                 "links": "JHN.1.1.s1: Au commencement=1,2 | Verbe=4,5", "reason": "Missing links"}
        with mock.patch("staff.github.call", side_effect=github):
            two = editor.post("/api/admin/fixes/", {**links, "levels": ["B", "R"]}, format="json")
            self.assertEqual(two.json()["code"], "one_level")
            other = editor.post("/api/admin/fixes/", {**links, "links": "JHN.1.2.s1: x=1"}, format="json")
            self.assertEqual(other.json()["code"], "invalid_links")
            r = editor.post("/api/admin/fixes/", links, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        body = calls[-1][2]
        self.assertEqual(body["title"], "Word links John 1:1 (French, Balanced)")
        self.assertIn("```\nJHN.1.1.s1: Au commencement=1,2 | Verbe=4,5\n```", body["body"])
        self.assertIn("scripts/align.py apply", body["body"])
        self.assertIn('"kind": "links"', body["body"])
        self.assertEqual(AdminAction.objects.get(action="fix.request").detail["kind"], "links")


class TextTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.a = sentence("JHN.1.1.s1", ("en", "fr"))
        self.b = sentence("GEN.1.1.s1", ("en",))
        for s, key, lang, cat, unc in ((self.a, "m1", "", "word_sense", True),
                                       (self.a, "r-fr-1", "fr", "word_choice", True),
                                       (self.b, "m1", "", "grammar", True), (self.b, "m2", "", "grammar", False)):
            Decision.objects.create(sentence=s, key=key, order=0, layer="rendering" if lang else "meaning",
                                    language=lang, category=cat, choice=f"choice {key}", reason=f"reason {s.book}",
                                    uncertain=unc)

    def test_uncertain_decisions_in_bible_order_with_filters(self):
        data = self.admin.get("/api/admin/decisions/").json()
        self.assertEqual(data["total"], 3)
        self.assertEqual([x["record"] for x in data["decisions"]], ["GEN.1.1.s1", "JHN.1.1.s1", "JHN.1.1.s1"])
        layers = {x["code"]: x["count"] for x in data["layers"]}
        self.assertEqual((layers["meaning"], layers["fr"], layers["es"]), (2, 1, 0))
        fr = self.admin.get("/api/admin/decisions/?layer=fr").json()
        self.assertEqual([x["key"] for x in fr["decisions"]], ["r-fr-1"])
        self.assertEqual(self.admin.get("/api/admin/decisions/?layer=meaning&category=grammar").json()["total"], 1)
        self.assertEqual(self.admin.get("/api/admin/decisions/?book=jhn").json()["total"], 2)
        self.assertEqual(self.admin.get("/api/admin/decisions/?q=reason GEN").json()["total"], 1)
        self.assertEqual(self.admin.get("/api/admin/decisions/?all=1").json()["total"], 4)

    def test_key_terms_count_their_uses(self):
        edition = Edition.objects.get(code="sblgnt")
        Word.objects.create(id="n43001001001", edition=edition, book="JHN", chapter=1, verse=1, position=1, seq=1,
                            text="charis", strong="5485", lang="grc")
        Sentence.objects.filter(id=self.a.id).update(tokens=["n43001001001"])
        # A Hebrew word with the same number is not the Greek term.
        Word.objects.create(id="o010010010011", edition=edition, book="GEN", chapter=1, verse=1, position=1, seq=2,
                            text="x", strong="5485", lang="H")
        Sentence.objects.filter(id=self.b.id).update(tokens=["o010010010011"])
        grace = next(t for t in self.admin.get("/api/admin/terms/").json()["terms"] if t["slug"] == "grace")
        self.assertEqual(grace["uses"], 1)
        self.assertEqual((grace["by_language"]["fr"], grace["by_language"]["es"]), (1, 0))
        self.assertEqual(grace["first"], [{"verse": "JHN.1.1", "label": "John 1:1"}])


class ArticlesTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        english = '---\ntitle: "On \\"words\\""\nsummary: S\ndate: 2026-10-01\n---\nBody one.\n'
        (self.root / "one.md").write_text(english, encoding="utf-8")
        (self.root / "two.md").write_text("---\ntitle: Two\nsummary: S\ndate: 2026-10-02\n---\nBody two.\n",
                                          encoding="utf-8")
        (self.root / "es").mkdir()
        es = self.root / "es" / "one.md"
        es.write_text("---\ntitle: Uno\nsummary: S\ndate: 2026-10-01\n---\nCuerpo.\n", encoding="utf-8")
        staff_articles.check_translations.stamp(es, english)
        (self.root / "fr").mkdir()
        (self.root / "fr" / "one.md").write_text("---\ntitle: Un\nsummary: S\ndate: 2026-10-01\nsource: old\n---\n.\n",
                                                 encoding="utf-8")
        real = staff_articles._articles
        patcher = mock.patch.object(staff_articles, "_articles", lambda root=None: real(self.root))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_states_for_the_team(self):
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        data = reporter.get("/api/admin/articles/").json()
        one = next(a for a in data["articles"] if a["slug"] == "one")
        self.assertEqual(one["title"], 'On "words"')
        self.assertEqual((one["languages"]["es"], one["languages"]["fr"], one["languages"]["sw"]),
                         ("current", "out_of_date", "missing"))
        self.assertEqual(data["totals"]["es"]["missing"], 1)
        self.assertFalse(data["can_file"])
        self.assertEqual(reporter.post("/api/admin/articles/", {"language": "es", "slugs": ["two"]},
                                       format="json").status_code, 403)

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_file_a_job_for_what_needs_work(self):
        calls = []

        def github(path, method="GET", body=None, stop=None):
            calls.append((path, method, body))
            if method == "POST":
                return {"number": 11, "html_url": "https://github.com/x/y/issues/11"}
            return [{"number": 10, "title": "t", "html_url": "u", "created_at": "2026-10-16T00:00:00Z",
                     "body": 'x\n<!-- article-job {"language": "sw", "slugs": ["two"]} -->'}]
        with mock.patch("staff.github.call", side_effect=github):
            current = self.admin.post("/api/admin/articles/", {"language": "es", "slugs": ["one"]}, format="json")
            self.assertEqual(current.json()["code"], "nothing_to_do")
            dup = self.admin.post("/api/admin/articles/", {"language": "sw", "slugs": ["two"]}, format="json")
            self.assertEqual(dup.json()["code"], "duplicate")
            r = self.admin.post("/api/admin/articles/", {"language": "fr", "slugs": ["one", "two", "nope"]},
                                format="json")
        self.assertEqual(r.status_code, 201, r.content)
        path, method, body = calls[-1]
        self.assertEqual(body["labels"], ["article-job"])
        self.assertEqual(body["title"], "Articles in French: 2 to translate or update")
        self.assertIn('- `one` (On "words"): bring up to date with the English', body["body"])
        self.assertIn("- `two` (Two): translate", body["body"])
        self.assertIn('<!-- article-job {"language": "fr", "slugs": ["one", "two"]} -->', body["body"])


class DigestTest(AdminTestCase):
    def test_nothing_to_report_sends_nothing(self):
        # A super admin who joined long ago and has signed in: nothing waits.
        User.objects.filter(id=self.boss.id).update(date_joined=timezone.now() - timedelta(days=30),
                                                     last_login=timezone.now())
        out = io.StringIO()
        call_command("send_digest", stdout=out)
        self.assertIn("Nothing to report", out.getvalue())
        self.assertEqual(mail.outbox, [])

    def test_the_super_admins_hear_what_waits(self):
        account("boss2@example.org", (K.SUPER_ADMIN,))
        account("ed@example.org", (K.EDITOR,))
        reader = account("reader@example.org")
        ReaderMessage.objects.create(user=reader, kind="question", verse="JHN.1.1", language="en", text="Why?")
        call_command("send_digest", stdout=io.StringIO())
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["boss2@example.org", "boss@example.org"])
        body = mail.outbox[0].body
        self.assertIn("1 waits for an answer", body)
        self.assertIn(f"{SITE}/admin/#inbox", body)
        self.assertIn("haven’t signed in yet", body)   # the super admins and the editor never have
        self.assertTrue(mail.outbox[0].subject.startswith("Open Word Bible: "))
        self.assertEqual(AdminAction.objects.get(action="digest.send").target, "2 super admin(s)")
        out = io.StringIO()
        call_command("send_digest", "--dry-run", stdout=out)
        self.assertIn("To: boss2@example.org, boss@example.org", out.getvalue())
        self.assertEqual(len(mail.outbox), 2)


ISSUES = [
    {"number": 20, "title": "Fix John 1:1 (French): la Parole", "html_url": "https://github.com/x/y/issues/20",
     "state": "closed", "state_reason": "completed", "created_at": "2026-10-10T00:00:00Z",
     "closed_at": "2026-10-11T00:00:00Z", "labels": [{"name": "fix-request"}], "assignees": [],
     "body": 'x\n<!-- fix-request {"record": "JHN.1.1.s1", "verse": "JHN.1.1", "language": "fr", "message": MSG} -->'},
    {"number": 21, "title": "Draft Ezekiel in English", "html_url": "u21", "state": "open",
     "created_at": "2026-10-01T00:00:00Z", "labels": [{"name": "drafting-job"}],
     "assignees": [{"login": "claude"}], "body": ""},
    {"number": 22, "title": "Articles in Korean", "html_url": "u22", "state": "open",
     "created_at": "2026-10-16T00:00:00Z", "labels": [{"name": "article-job"}], "assignees": [], "body": ""},
    {"number": 23, "title": "A bug", "html_url": "u23", "state": "open", "created_at": "2026-10-16T00:00:00Z",
     "labels": [{"name": "bug"}], "assignees": [], "body": ""},
]
PULLS = [
    {"number": 30, "title": "French John 1:1: la Parole", "body": "Fixes #20",
     "html_url": "https://github.com/x/y/pull/30", "state": "closed", "merged_at": "2026-10-11T00:00:00Z",
     "draft": False},
    {"number": 31, "title": "Ezekiel 1-10 in English", "body": "Part of #21", "html_url": "p31",
     "state": "open", "merged_at": None, "draft": False},
]


class WorkTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.reader = account("reader@example.org")
        self.message = ReaderMessage.objects.create(user=self.reader, kind="suggestion", verse="JHN.1.1",
                                                    language="fr", text="La Parole ?")
        issues = json.loads(json.dumps(ISSUES).replace("MSG", str(self.message.id)))

        def github(path, method="GET", body=None, stop=None):
            return PULLS if path.startswith("pulls") else issues
        patcher = mock.patch("staff.github.call", side_effect=github)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_jobs_with_their_pull_requests(self):
        with mock.patch("staff.work.timezone.now", return_value=datetime(2026, 10, 17, 12, tzinfo=UTC)):
            data = self.admin.get("/api/admin/work/").json()
        items = {w["number"]: w for w in data["items"]}
        self.assertEqual(sorted(items), [20, 21, 22])   # not the bug
        self.assertEqual([p["state"] for p in items[20]["prs"]], ["merged"])
        self.assertEqual(items[21]["prs"][0]["number"], 31)
        self.assertFalse(items[21]["stale"])   # it has a pull request
        self.assertTrue(items[22]["stale"])    # a day old with none
        self.assertEqual(data["counts"], {"open": 2, "stale": 1, "in_review": 1, "done": 1})

    def test_an_old_copy_is_served_at_once_while_github_is_asked_again(self):
        from staff import work as staff_work
        with mock.patch("staff.work.timezone.now", return_value=datetime(2026, 10, 17, 12, tzinfo=UTC)):
            first = self.admin.get("/api/admin/work/").json()
        self.assertTrue(first["fetched_at"])
        kept = cache.get(staff_work.KEY)
        cache.set(staff_work.KEY, {**kept, "at": kept["at"] - staff_work.FRESH - 1}, staff_work.KEEP)
        started = []
        with mock.patch("staff.github.call", side_effect=AssertionError("not in the request")), \
                mock.patch("staff.work.threading.Thread") as thread:
            thread.return_value.start.side_effect = lambda: started.append(True)
            again = self.admin.get("/api/admin/work/").json()
            self.assertEqual(len(again["items"]), len(first["items"]))
            self.admin.get("/api/admin/work/")   # a second page doesn't start a second refresh
        self.assertEqual(started, [True])

    def test_with_no_copy_kept_the_page_waits_on_github_only_so_long(self):
        from staff import work as staff_work
        answer = threading.Event()
        # The thread asking GitHub has its own database connection, which
        # doesn't see this test's transaction: a cache in memory instead.
        kept = LocMemCache("work-test", {})

        def slow(path, method="GET", body=None, stop=None):
            answer.wait(5)
            return []
        with mock.patch("staff.github.call", side_effect=slow), mock.patch("staff.work.WAIT", 0.2), \
                mock.patch("staff.work.cache", kept):
            start = time.perf_counter()
            data = self.admin.get("/api/admin/work/").json()
            self.assertLess(time.perf_counter() - start, 2)
            self.assertTrue(data["pending"])
            self.assertIn("still being asked", data["error"])
            self.assertEqual((data["items"], data["days"]), ([], 30))
            # A second page doesn't start a second round of requests meanwhile.
            self.assertTrue(self.admin.get("/api/admin/work/").json()["pending"])
            answer.set()
            for _ in range(100):
                if kept.get(staff_work.KEY) and not kept.get(staff_work.KEY + ".refreshing"):
                    break
                time.sleep(0.05)
            self.assertEqual(kept.get(staff_work.KEY)["items"], [])
            data = self.admin.get("/api/admin/work/").json()
        self.assertNotIn("pending", data)
        self.assertTrue(data["fetched_at"])

    def test_github_out_of_reach_still_says_the_window(self):
        # The page's heading reads days and stale_hours ("the last undefined days" before).
        with mock.patch("staff.github.call", side_effect=staff_github.GitHubError):
            data = self.admin.get("/api/admin/work/").json()
        self.assertEqual((data["items"], data["days"], data["stale_hours"]), ([], 30, 24))
        self.assertIn("could not be reached", data["error"])

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_a_reader_is_told_once_when_their_fix_merges(self):
        call_command("sync_fixes", stdout=io.StringIO())
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, "done")
        self.assertEqual(self.message.fix_url, "https://github.com/x/y/pull/30")
        self.assertEqual(mail.outbox[0].to, ["reader@example.org"])
        self.assertIn("> La Parole ?", mail.outbox[0].body)
        self.assertIn(f"{SITE}/fr/jhn/1/#v1", mail.outbox[0].body)
        call_command("sync_fixes", stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)
        inbox = self.admin.get("/api/admin/inbox/?status=done").json()["messages"]
        self.assertEqual(inbox[0]["fix_url"], "https://github.com/x/y/pull/30")

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_one_request_for_many_sentences_and_a_term_change_for_the_founder(self):
        for rid in ("JHN.2.1.s1", "JHN.2.2.s1"):
            sentence(rid, ("en", "fr"))
        issue = {"number": 50, "html_url": "https://github.com/x/y/issues/50"}
        with mock.patch("staff.github.call", return_value=issue) as call:
            r = self.admin.post("/api/admin/fixes/batch/", {"language": "fr", "records": ["JHN.2.1.s1", "JHN.2.2.s1"],
                                                           "levels": ["B"], "change": "la Parole"}, format="json")
            self.assertEqual(r.status_code, 201)
            filed = call.call_args.args[2]
            self.assertEqual(filed["labels"], ["fix-request"])
            self.assertIn('"kind": "batch"', filed["body"])
            self.assertIn("`JHN.2.2.s1`", filed["body"])
            r = self.admin.post("/api/admin/fixes/term/", {"slug": "grace", "change": "favour at R"}, format="json")
            self.assertEqual(r.status_code, 201)
            self.assertEqual(call.call_args.args[2]["labels"], ["key-term"])
        bad = self.admin.post("/api/admin/fixes/batch/", {"language": "fr", "records": ["NOPE.1.1.s1"],
                                                         "change": "x"}, format="json")
        self.assertEqual(bad.json()["code"], "invalid_records")

    @override_settings(OWB_GITHUB_TOKEN="t")
    def test_a_declined_fix_brings_the_message_back_with_a_reply_drafted(self):
        m = ReaderMessage.objects.create(user=self.reader, kind="suggestion", verse="JHN.1.2", language="fr",
                                         text="Plutôt « au commencement »", status="fixing", fix_issue=40)
        issue = {"number": 40, "title": "Fix John 1:2 (French)", "html_url": "https://github.com/x/y/issues/40",
                 "state": "closed", "state_reason": "not_planned", "labels": [{"name": "fix-request"}],
                 "created_at": "2026-10-16T10:00:00Z", "closed_at": "2026-10-17T10:00:00Z", "assignees": [],
                 "body": '<!-- fix-request {"record": "JHN.1.2.s1", "message": %d} -->' % m.id}

        def github(path, method="GET", body=None, stop=None):
            if path.startswith("issues/40/comments"):
                return [{"body": "The wording follows the French style brief here. <!-- worker -->"}]
            return [] if path.startswith("pulls") else [issue]
        with mock.patch("staff.github.call", side_effect=github):
            # The inbox shows the fix's state while it is open.
            call_command("sync_fixes", stdout=io.StringIO())
        m.refresh_from_db()
        self.assertEqual(m.status, "new")
        self.assertIn("The wording follows the French style brief here.", m.follow_up)
        self.assertNotIn("worker", m.follow_up)
        self.assertIn("Fix #40 closed without a change", m.note)
        self.assertEqual(mail.outbox, [])   # an editor sends the reply, not the job
        # The reader saw it as waiting all along.
        m.status = "fixing"
        m.save()
        mine = client_for(self.reader).get("/api/messages").json()
        self.assertEqual({x["status"] for x in mine if x["id"] == m.id}, {"new"})

    def test_sync_fixes_needs_a_token(self):
        out = io.StringIO()
        call_command("sync_fixes", stdout=out)
        self.assertIn("not set", out.getvalue())
        self.assertEqual(mail.outbox, [])


class OverlapTest(AdminTestCase):
    def test_shared_runs_with_a_reference_bible(self):
        cache.clear()
        s = sentence("JHN.1.1.s1", ())
        for level, text in (("L", "In the beginning was the Word and the Word was with God"),
                            ("B", "At the start there was a Word who stood beside God himself"),
                            ("R", "x")):
            Rendering.objects.create(sentence=s, language="en", level=level, text=text)
        web = Edition.objects.create(code="web", name="World English Bible", language="eng", kind="reference",
                                     licence="Public domain", source="web", source_commit="0" * 40)
        Verse.objects.create(edition=web, book="JHN", chapter=1, verse=1,
                             text="In the beginning was the Word, and the Word was with God, and the Word was God.")
        data = self.admin.get("/api/admin/overlap/jhn/?lang=en&min=6").json()
        self.assertEqual(data["sentences"], 1)
        edition = data["editions"][0]
        self.assertEqual((edition["code"], edition["share"]["L"], edition["share"]["B"]), ("web", 100.0, 0.0))
        self.assertEqual(edition["longest"], 12)
        self.assertEqual(data["longest_runs"][0]["verse"], "JHN.1.1")
        self.assertEqual(self.admin.get("/api/admin/overlap/jhn/?lang=sw").json()["editions"], [])
        self.assertEqual(self.admin.get("/api/admin/overlap/xyz/").status_code, 404)
        # A book by its English name too, and every book for the page's list.
        by_name = self.admin.get("/api/admin/overlap/John/?lang=en&min=6").json()
        self.assertEqual(by_name["book"], "JHN")
        self.assertEqual((len(by_name["books"]), by_name["books"][0]), (66, {"code": "GEN", "name": "Genesis"}))
        self.assertEqual(self.admin.get("/api/admin/overlap/1%20john/").json()["book"], "1JN")
        # Every reading language is offered, saying which have a Bible to compare with.
        offered = {lang["code"]: lang["references"] for lang in data["languages"]}
        self.assertEqual(set(offered), set(languages.CODES))
        self.assertEqual((offered["en"], offered["sw"]), (1, 0))

    def test_every_reading_language_names_its_reference_bibles(self):
        # A language added to data/languages.json needs its Edition.language
        # in staff/overlap.py, or Similarity refuses it.
        self.assertEqual(set(staff_overlap.EDITION_LANGUAGE), set(languages.CODES))


class ExportTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        sblgnt = Edition.objects.create(code="sblgnt", name="SBLGNT", language="grc", kind="original",
                                        licence="CC BY 4.0", source="sblgnt", source_commit="0" * 40)
        for v in (16, 17, 18):
            Verse.objects.create(edition=sblgnt, book="JHN", chapter=3, verse=v, text="x")
        s = sentence("JHN.3.16.s1", edition=sblgnt)
        s.refs = ["JHN.3.16", "JHN.3.17"]
        s.save()
        s.renderings.filter(level="B").update(text="God gave {{deity_pronoun:his|His}} Son, \\v 17 not to condemn.")
        sentence("JHN.3.18.s1", langs=("en", "es"), edition=sblgnt)

    def test_the_choices(self):
        d = self.admin.get("/api/admin/export/").json()
        en = next(lang for lang in d["languages"] if lang["code"] == "en")
        self.assertEqual(en["sentences"], {"L": 2, "B": 2, "R": 2})
        self.assertIn({"name": "deity_pronoun", "options": ["he", "He"], "default": 1}, en["settings"])
        es = next(lang for lang in d["languages"] if lang["code"] == "es")
        self.assertIn({"name": "plural_you", "options": ["ustedes", "vosotros"], "default": 0}, es["settings"])
        zh = next(lang for lang in d["languages"] if lang["code"] == "zh")
        self.assertIn({"name": "god_term", "options": ["神", "上帝"], "default": 0}, zh["settings"])
        self.assertNotIn("god_term", [s["name"] for s in es["settings"]])
        self.assertEqual(len(d["books"]), 66)

    def test_preview(self):
        d = self.admin.get("/api/admin/export/preview/?lang=en&level=B&settings=deity_pronoun:1").json()
        self.assertEqual(d["verses"], 3)
        self.assertEqual(d["missing"], 0)
        self.assertEqual(d["samples"][0], {"verse": "JHN.3.16", "label": "John 3:16", "text": "God gave His Son,"})
        # Pronouns for God are capitalised by default; lowercase is asked for.
        d = self.admin.get("/api/admin/export/preview/?lang=en&level=B").json()
        self.assertEqual(d["samples"][0]["text"], "God gave His Son,")
        d = self.admin.get("/api/admin/export/preview/?lang=en&level=B&settings=deity_pronoun:0").json()
        self.assertEqual(d["samples"][0]["text"], "God gave his Son,")
        d = self.admin.get("/api/admin/export/preview/?lang=es&level=B").json()
        self.assertEqual((d["verses"], d["missing"], d["missing_by_book"]), (1, 2, {"JHN": 2}))

    def test_download(self):
        r = self.admin.get("/api/admin/export/file/?lang=en&level=B&books=JHN")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/zip")
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="owb-en-b-usfm.zip"')
        z = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertEqual(z.namelist(), ["manifest.json", "43-JHN.usfm"])
        john = z.read("43-JHN.usfm").decode()
        self.assertIn("\\v 16 God gave His Son,\n\\v 17 not to condemn.\n\\v 18 x\n", john)
        manifest = json.loads(z.read("manifest.json"))
        self.assertEqual((manifest["verses"], manifest["missing"]["count"]), (3, 0))
        action = AdminAction.objects.get(action="export.download")
        self.assertEqual((action.target, action.detail["language"], action.detail["verses"]),
                         ("owb-en-b-usfm.zip", "en", 3))

    def test_json_download(self):
        r = self.admin.get("/api/admin/export/file/?lang=en&level=B&type=json&numbering=source")
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="owb-en-b-source.json"')
        self.assertEqual(json.loads(r.content)["books"][0]["chapters"][0]["verses"][2], {"verse": 18, "text": "x"})

    def test_bad_choices(self):
        for query in ("lang=xx", "level=Q", "type=pdf", "numbering=kjv", "books=XYZ",
                      "settings=gender:7", "settings=plural_you:1"):
            self.assertEqual(self.admin.get(f"/api/admin/export/file/?{query}").status_code, 400, query)

    def test_every_role_may_export(self):
        reporter = client_for(account("rep@example.org", (K.REPORTING,)))
        self.assertEqual(reporter.get("/api/admin/export/").status_code, 200)
        self.assertEqual(client_for(account("r@example.org")).get("/api/admin/export/file/").status_code, 403)


class GitHubPagesTest(SimpleTestCase):
    """staff.github.call reads every page of a list (more than 100 open
    jobs), stops where asked, and turns a dropped connection into
    GitHubError rather than a 500."""

    def pages(self, *pages):
        """A stand-in for urlopen answering pages[i] for page i+1, each with
        a Link to the next."""
        requested = []

        def urlopen(req, timeout):
            requested.append(req.full_url)
            page = re.search(r"[?&]page=(\d+)", req.full_url)
            n = int(page[1]) if page else 1
            more = n < len(pages)
            answer = mock.MagicMock()
            answer.__enter__.return_value = answer
            answer.headers = {"Link": f'<https://api.github.com/x?page={n + 1}>; rel="next"'} if more else {}
            answer.read.return_value = json.dumps(pages[n - 1]).encode()
            return answer
        return urlopen, requested

    def test_every_page_is_read(self):
        jobs = [{"number": n, "title": f"Draft {n}", "html_url": "u", "created_at": "2026-11-01T00:00:00Z",
                 "body": ""} for n in range(150)]
        urlopen, requested = self.pages(jobs[:100], jobs[100:])
        with mock.patch("urllib.request.urlopen", urlopen):
            self.assertEqual(len(staff_jobs.open_jobs()), 150)
        self.assertEqual(len(requested), 2)

    def test_stop_ends_the_pages_early(self):
        urlopen, requested = self.pages([{"n": 1}], [{"n": 2}], [{"n": 3}])
        with mock.patch("urllib.request.urlopen", urlopen):
            got = staff_github.call("pulls", stop=lambda page: page[-1]["n"] >= 2)
        self.assertEqual(got, [{"n": 1}, {"n": 2}])
        self.assertEqual(len(requested), 2)

    def test_a_dropped_connection_is_a_github_error(self):
        for error in (http.client.IncompleteRead(b""), ConnectionResetError(), http.client.RemoteDisconnected()):
            with mock.patch("urllib.request.urlopen", side_effect=error), self.assertLogs("staff.github", "WARNING"):
                with self.assertRaises(staff_github.GitHubError):
                    staff_github.call("issues")
