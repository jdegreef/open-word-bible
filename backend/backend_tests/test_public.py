"""public/views.py: a sentence's history, the people named on the site and
note votes. A reviewer is named only with their consent."""
from django.test import TestCase
from rest_framework.test import APIClient

from backend_tests.test_admin import K, account, client_for, sentence
from feedback.models import ReaderMessage
from public.models import LanguageVote, NoteVote, PublicProfile
from translation.models import ImportRun, ReviewEvent, SentenceChange


class HistoryTest(TestCase):
    def setUp(self):
        self.s = sentence("JHN.3.16.s1")
        run = ImportRun.objects.create()
        SentenceChange.objects.create(run=run, record_id="JHN.3.16.s1", verse="JHN.3.16", book="JHN", chapter=3,
                                      language="en", level="B", kind="changed", before="God so loved",
                                      after="God loved")
        SentenceChange.objects.create(run=run, record_id="JHN.3.16.s1", verse="JHN.3.16", book="JHN", chapter=3,
                                      language="es", level="B", kind="changed", before="a", after="b")
        self.reviewer = account("r@example.org", (K.SCHOLAR_REVIEWER, "grc"))
        self.reviewer.first_name = "Ana Reviewer"
        self.reviewer.save()
        ReviewEvent.objects.create(sentence=self.s, user=self.reviewer, action="meaning_reviewed")
        ReviewEvent.objects.create(sentence=self.s, user=self.reviewer, action="flagged", note="private")

    def test_history_names_a_reviewer_only_with_consent(self):
        answer = self.client.get("/api/history/JHN.3.16.s1").json()
        self.assertEqual([c["after"] for c in answer["changes"]], ["God loved"])
        self.assertEqual([r["action"] for r in answer["reviews"]], ["meaning_reviewed"])
        self.assertIsNone(answer["reviews"][0]["reviewer"])
        self.assertEqual(answer["reviews"][0]["layer"], "grc")
        PublicProfile.objects.create(user=self.reviewer, slug="ana", show_reviews=True)
        answer = self.client.get("/api/history/JHN.3.16.s1").json()
        self.assertEqual(answer["reviews"][0]["reviewer"], {"name": "Ana Reviewer", "slug": "ana"})
        self.assertEqual(self.client.get("/api/history/JHN.3.16.s1?lang=es").json()["changes"][0]["after"], "b")

    def test_unknown_sentence(self):
        self.assertEqual(self.client.get("/api/history/JHN.3.99.s1").status_code, 404)
        self.assertEqual(self.client.get("/api/history/nonsense").status_code, 404)

    def test_people(self):
        PublicProfile.objects.create(user=self.reviewer, slug="ana", show_reviews=True, bio="Greek teacher")
        reader = account("c@example.org")
        reader.first_name = "Ben"
        reader.save()
        ReaderMessage.objects.create(user=reader, kind="check", verse="JHN.3.16", language="en", text="ok")
        answer = self.client.get("/api/people").json()
        self.assertEqual(answer["reviewers"][0]["slug"], "ana")
        self.assertEqual(answer["reviewers"][0]["approved"], {"grc": 1})
        self.assertEqual(answer["reviewers"][0]["books"], ["JHN"])
        self.assertEqual(answer["checkers"], [])   # Ben has not asked to be named
        client_for(reader).patch("/api/me/credit", {"credit": True}, format="json")
        self.assertEqual(self.client.get("/api/people").json()["checkers"], [{"name": "Ben", "checks": 1}])


class VoteTest(TestCase):
    def setUp(self):
        sentence("JHN.1.1.s1")
        self.api = APIClient()

    def vote(self, **data):
        body = {"record": "JHN.1.1.s1", "key": "m1", "language": "en", "helpful": True, "voter": "x" * 20, **data}
        return self.api.post("/api/notes/vote", body, format="json")

    def test_one_vote_per_browser_and_note(self):
        self.assertEqual(self.vote().status_code, 200)
        self.assertEqual(self.vote(helpful=False).status_code, 200)
        self.assertEqual(NoteVote.objects.count(), 1)
        self.assertFalse(NoteVote.objects.get().helpful)
        self.assertNotEqual(NoteVote.objects.get().voter, "x" * 20)   # kept hashed
        self.vote(voter="y" * 20)
        self.assertEqual(NoteVote.objects.count(), 2)

    def test_bad_votes(self):
        self.assertEqual(self.vote(record="JHN.1.99.s1").status_code, 404)
        self.assertEqual(self.vote(key="bad key!").status_code, 400)
        self.assertEqual(self.vote(helpful="yes").status_code, 400)
        self.assertEqual(self.vote(language="xx").status_code, 400)
        self.assertEqual(self.vote(voter="short").status_code, 400)


class CreditTest(TestCase):
    def test_reader_sets_credit(self):
        reader = account("c@example.org")
        api = client_for(reader)
        self.assertEqual(api.get("/api/me/credit").json(), {"credit": False})
        self.assertEqual(api.patch("/api/me/credit", {"credit": True}, format="json").json(), {"credit": True})
        self.assertEqual(api.patch("/api/me/credit", {"credit": "x"}, format="json").status_code, 400)
        self.assertEqual(APIClient().get("/api/me/credit").status_code, 401)


class LanguageVoteTest(TestCase):
    def vote(self, api=None, **data):
        body = {"language": "deu", "voter": "v" * 20, **data}
        return (api or APIClient()).post("/api/languages/vote", body, format="json")

    def test_one_vote_per_browser_and_counts(self):
        self.assertEqual(self.vote().status_code, 200)
        self.assertEqual(self.vote(language="yor").status_code, 200)   # a change of mind
        self.vote(voter="w" * 20)
        answer = APIClient().get("/api/languages/votes").json()
        self.assertEqual(answer["votes"], {"yor": 1, "deu": 1})
        self.assertEqual(answer["reviewers"], {})
        mine = APIClient().get("/api/languages/votes?voter=" + "v" * 20).json()["mine"]
        self.assertEqual(mine, {"language": "yor", "review": False})
        self.assertNotEqual(LanguageVote.objects.first().voter, "v" * 20)   # kept hashed

    def test_offering_to_review_needs_an_account(self):
        self.assertEqual(self.vote(review=True).status_code, 400)
        reader = account("r@example.org")
        self.assertEqual(self.vote(client_for(reader), review=True).status_code, 200)
        self.assertEqual(LanguageVote.objects.get().reviewer, reader)
        self.assertEqual(APIClient().get("/api/languages/votes").json()["reviewers"], {"deu": 1})

    def test_bad_votes(self):
        self.assertEqual(self.vote(language="eng").status_code, 400)   # the site has it
        self.assertEqual(self.vote(voter="short").status_code, 400)
        self.assertEqual(self.vote(review="yes").status_code, 400)
