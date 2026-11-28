"""Ask the reasoning (POST /api/ask, translation/ask.py): answered from the
chapter's decision records only, off without a key, limited per reader and
per day. The Claude API is never called: its client is replaced."""
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from backend_tests.test_admin import SITE, account, client_for, sentence
from translation import ask
from translation.models import Decision


def reply(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, model=ask.MODEL,
                           content=[SimpleNamespace(type="text", text=text)])


@override_settings(OWB_SITE_URL=SITE, CORS_ALLOWED_ORIGINS=[SITE], ANTHROPIC_API_KEY="test-key",
                   OWB_ASK_PER_DAY=2, OWB_ASK_SITE_PER_DAY=100)
class AskTest(TestCase):
    def setUp(self):
        cache.clear()
        s = sentence("JHN.3.3.s1")
        Decision.objects.create(sentence=s, key="m1", order=1, layer="meaning", category="lexical",
                                choice="from above", alternatives=["again"],
                                reason="The word means both; verse 31 uses it for from above.")
        Decision.objects.create(sentence=s, key="r-es-1", order=2, layer="rendering", language="es",
                                category="wording", choice="de nuevo", reason="Spanish wording.")
        self.reader = client_for(account("reader@example.org"))
        self.api = mock.MagicMock()
        patcher = mock.patch.object(ask, "_client", return_value=self.api)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, question="Why from above, not again?", client=None, **body):
        return (client or self.reader).post("/api/ask", {"book": "JHN", "chapter": 3, "question": question, **body},
                                            format="json")

    def test_answers_from_the_chapter_records_and_keeps_only_real_citations(self):
        self.api.beta.messages.create.return_value = reply(
            "It can mean either; the records choose from above [JHN.3.3.s1 m1]. See also [JHN.3.9.s1 m4].")
        r = self.post()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["cites"], [{"sentence": "JHN.3.3.s1", "decision": "m1"}])
        kwargs = self.api.beta.messages.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "claude-opus-5-5")
        record = kwargs["system"][1]["text"]
        self.assertIn("[JHN.3.3.s1 m1]", record)
        self.assertIn("Alternatives: again.", record)
        # Only meaning and English decisions: another language's wording is not the reader's question.
        self.assertNotIn("r-es-1", record)
        self.assertEqual(kwargs["messages"], [{"role": "user", "content": "Why from above, not again?"}])

    def test_is_off_without_a_key(self):
        with override_settings(ANTHROPIC_API_KEY=""):
            r = self.post()
        self.assertEqual((r.status_code, r.json()["code"]), (503, "not_enabled"))
        self.api.beta.messages.create.assert_not_called()

    def test_needs_a_signed_in_reader_a_chapter_and_a_question(self):
        self.assertEqual(APIClient().post("/api/ask", {}, format="json").status_code, 401)
        self.assertEqual(self.post(book="XYZ").json()["code"], "invalid_chapter")
        self.assertEqual(self.post(chapter=99).json()["code"], "invalid_chapter")
        self.assertEqual(self.post(question="  ").json()["code"], "empty")
        self.assertEqual(self.post(question="x" * 501).json()["code"], "too_long")
        self.api.beta.messages.create.assert_not_called()

    def test_a_reader_may_ask_so_many_a_day(self):
        self.api.beta.messages.create.return_value = reply("An answer.")
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.post().status_code, 200)
        r = self.post()
        self.assertEqual((r.status_code, r.json()["code"]), (429, "rate_limited"))
        self.assertEqual(self.post(client=client_for(account("other@example.org"))).status_code, 200)

    def test_a_declined_question_says_so(self):
        self.api.beta.messages.create.return_value = reply("", stop="refusal")
        self.assertEqual(self.post().json()["code"], "declined")
