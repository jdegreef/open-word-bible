"""Backend tests. They need a Postgres database (DATABASE_URL) but not the
large source clones: source words come from the committed extracts in
data/grc/ and data/hbo/."""
import io
import json
import tempfile
from collections import Counter
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase, override_settings

from owb import subset
from texts.models import Edition, Verse, Word
from translation import counts
from translation.management.commands.import_content import Command as ImportContent
from translation.models import ContentFile, Decision, DraftedCount, ImportRun, Rendering, ReviewEvent, Sentence

CONTENT = settings.REPO_ROOT / "content"


def load_extract_words(languages=("grc", "hbo"), books=None):
    """Create the SBLGNT and WLC editions and the words for every chapter in
    content/ (or only the editions for languages, and only the words of
    books). Returns the SBLGNT edition.

    The words go in with COPY: there are over 600,000 of them now, and
    creating them as objects took most of a minute for each test class."""
    editions = {
        "grc": Edition.objects.create(code="sblgnt", name="SBL Greek New Testament", language="grc",
                                      kind="original", licence="CC BY 4.0", source="sblgnt",
                                      source_commit="test"),
        "hbo": Edition.objects.create(code="wlc", name="Westminster Leningrad Codex", language="hbo",
                                      kind="original", licence="Public domain", source="macula-hebrew",
                                      source_commit="test"),
    }
    fields = Word._meta.concrete_fields
    defaults = {f.attname: f.get_default() for f in fields}
    seq = 0
    with connection.cursor() as cursor, cursor.cursor.copy(
            f"COPY {Word._meta.db_table} ({', '.join(f.column for f in fields)}) FROM STDIN") as copy:
        for folder, edition in editions.items():
            if folder not in languages:
                continue
            keep = books if books is not None else subset.only_books()
            for path in sorted((settings.REPO_ROOT / "data" / folder).glob("*.json")):
                if keep is not None and path.name.split(".")[0] not in keep:
                    continue
                for vid, verse_words in json.loads(path.read_text(encoding="utf-8"))["verses"].items():
                    book, chapter, verse = vid.split(".")
                    for w in verse_words:
                        # Hebrew extracts carry each morpheme's language (H or A).
                        word = {**defaults, "lang": folder, **w, "edition_id": edition.pk, "book": book,
                                "chapter": int(chapter), "verse": int(verse), "seq": seq}
                        copy.write_row([word[f.attname] for f in fields])
                        seq += 1
    return editions["grc"]


def import_content(*args, stdout=None, search=False):
    """Run import_content. The search tables are rebuilt only with search=True
    (test_search.py): a rebuild reads all of content/ for every site
    language, and most tests don't look at them."""
    stdout = stdout or io.StringIO()
    if search:
        call_command("import_content", *args, stdout=stdout, stderr=io.StringIO())
        return
    with mock.patch("translation.search.rebuild", return_value={}):
        call_command("import_content", *args, stdout=stdout, stderr=io.StringIO())


def content_files(*patterns):
    """The content files matching patterns ("JHN/JHN.1.*.json"), as paths."""
    return [str(p) for pattern in patterns for p in sorted(CONTENT.glob(pattern))]


class ImportContentTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_extract_words()

    def test_imports_every_record(self):
        import_content()
        files = subset.content_files(CONTENT)
        expected = sum(len(json.loads(p.read_text())["records"]) for p in files)
        self.assertEqual(Sentence.objects.count(), expected)
        s = Sentence.objects.get(record_id="JHN.1.12.s1")
        self.assertEqual(s.refs, ["JHN.1.12", "JHN.1.13"])
        # One rendering per language and level the record has.
        record = next(r for r in json.loads((CONTENT / "JHN" / "JHN.1.1-18.json").read_text())["records"]
                      if r["id"] == "JHN.1.12.s1")
        self.assertEqual(s.renderings.count(), sum(len(levels) for levels in record["renderings"].values()))
        self.assertTrue(s.decisions.filter(layer="meaning").exists())
        # The drafted counts import_content keeps match the records. Counted
        # from the files: a count over every rendering here, in the test's
        # transaction (no statistics), was planned so badly on CI that it
        # ran past the job's time limit.
        expected = Counter()
        for p in files:
            for r in json.loads(p.read_text())["records"]:
                expected.update((r["id"].split(".")[0], lang) for lang, levels in r["renderings"].items() if levels)
        stored = {(c.book, c.language): c.sentences for c in DraftedCount.objects.exclude(sentences=0)}
        self.assertEqual(stored, dict(expected))

    def test_drafted_counts_follow_a_language_leaving_and_coming_back(self):
        path = CONTENT / "JHN" / "JHN.1.1-18.json"
        import_content(str(path))
        records = json.loads(path.read_text(encoding="utf-8"))["records"]
        french = sum(1 for r in records if r["renderings"].get("fr"))
        self.assertGreater(french, 0)
        command = ImportContent()
        command.run = ImportRun.objects.create()
        editions = {e.code: e for e in Edition.objects.all()}
        command.save([{**r, "renderings": {k: v for k, v in r["renderings"].items() if k != "fr"}}
                      for r in records], editions)
        self.assertFalse(DraftedCount.objects.filter(book="JHN", language="fr", sentences__gt=0).exists())
        command.save(records, editions)
        self.assertEqual(DraftedCount.objects.get(book="JHN", language="fr").sentences, french)
        counts.recount()
        self.assertEqual(DraftedCount.objects.get(book="JHN", language="fr").sentences, french)

    def test_reimport_never_resets_review_status(self):
        john = content_files("JHN/JHN.1.1-18.json")
        import_content(*john)
        s = Sentence.objects.get(record_id="JHN.1.1.s1")
        s.status = "reviewed"
        s.save()
        import_content(*john)
        s.refresh_from_db()
        self.assertEqual(s.status, "reviewed")

    def test_reimport_updates_sentences_in_place(self):
        # The upsert hands back each existing sentence's id, so renderings and
        # decisions are replaced on the same rows rather than added to them.
        john = content_files("JHN/JHN.1.1-18.json")
        import_content(*john)
        ids = dict(Sentence.objects.values_list("record_id", "id"))
        counts = (Rendering.objects.count(), Decision.objects.count())
        s = Sentence.objects.get(record_id="JHN.1.12.s1")
        s.literal_gloss = "changed"
        s.save()
        s.renderings.update(text="changed")
        import_content("--all", *john)
        self.assertEqual(dict(Sentence.objects.values_list("record_id", "id")), ids)
        self.assertEqual((Rendering.objects.count(), Decision.objects.count()), counts)
        s.refresh_from_db()
        self.assertNotEqual(s.literal_gloss, "changed")
        self.assertFalse(s.renderings.filter(text="changed").exists())

    def test_reimport_skips_unchanged_files(self):
        # A deploy imports only the files changed since the last import.
        john = content_files("JHN/JHN.1.1-18.json")
        import_content(*john)
        Sentence.objects.filter(record_id="JHN.1.12.s1").update(literal_gloss="changed")
        out = io.StringIO()
        import_content(*john, stdout=out)
        self.assertIn("0 records imported; 1 files unchanged", out.getvalue())
        self.assertEqual(Sentence.objects.get(record_id="JHN.1.12.s1").literal_gloss, "changed")
        # A changed file is imported again.
        data = json.loads(Path(john[0]).read_text())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "JHN.1.1-18.json"
            path.write_text(json.dumps(data))
            import_content(str(path))
            self.assertNotEqual(Sentence.objects.get(record_id="JHN.1.12.s1").literal_gloss, "changed")
            Sentence.objects.filter(record_id="JHN.1.12.s1").update(literal_gloss="changed")
            data["records"][0]["literal_gloss"] += " (edited)"
            path.write_text(json.dumps(data))
            import_content(str(path))
        self.assertNotEqual(Sentence.objects.get(record_id="JHN.1.12.s1").literal_gloss, "changed")

    def test_a_changed_file_saves_only_its_changed_records(self):
        # Saving a record unchanged marked its sentence saved (updated_at),
        # which made every count kept against the content recount.
        john = content_files("JHN/JHN.1.1-18.json")
        import_content(*john)
        saved = dict(Sentence.objects.values_list("record_id", "updated_at"))
        data = json.loads(Path(john[0]).read_text())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "JHN.1.1-18.json"
            path.write_text(json.dumps(data))   # a new file, the same records
            import_content(str(path))
            self.assertEqual(dict(Sentence.objects.values_list("record_id", "updated_at")), saved)
            first = data["records"][0]
            lang = next(iter(first["renderings"]))
            first["renderings"][lang]["B"] += " (edited)"
            path.write_text(json.dumps(data))
            import_content(str(path))
        now = dict(Sentence.objects.values_list("record_id", "updated_at"))
        self.assertEqual([rid for rid in saved if now[rid] != saved[rid]], [first["id"]])
        self.assertTrue(Rendering.objects.filter(sentence__record_id=first["id"], language=lang, level="B",
                                                 text__endswith=" (edited)").exists())

    def test_budget_leaves_the_rest_for_the_next_run(self):
        # A deploy stops starting files after --budget seconds, so it finishes
        # inside Render's 30-minute pre-deploy limit and the next one catches up.
        files = content_files("PHP/PHP.4.*.json", "JHN/JHN.1.*.json")
        self.assertGreater(len(files), 1)
        out = io.StringIO()
        import_content("--budget", "0", *files, stdout=out)
        self.assertIn("file(s) left for the next run", out.getvalue())
        self.assertFalse(Sentence.objects.exists())
        import_content("--budget", "100000", *files)
        self.assertEqual(ContentFile.objects.count(), len(files))

    def test_file_with_an_unknown_word_is_not_imported(self):
        data = json.loads((CONTENT / "JHN" / "JHN.1.1-18.json").read_text())
        data["records"][0]["decisions"][0]["tokens"] = ["n43001001099"]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(data, f)
        with self.assertRaises(CommandError):
            import_content(f.name)
        Path(f.name).unlink()
        self.assertEqual(Sentence.objects.count(), 0)


class FreshDatabaseTest(TestCase):
    def test_deploy_import_skips_until_texts_are_loaded(self):
        out = io.StringIO()
        import_content("--if-texts-loaded", stdout=out)
        self.assertIn("run import_texts", out.getvalue())
        self.assertEqual(Sentence.objects.count(), 0)
        with self.assertRaises(CommandError):
            import_content()

    def test_deploy_import_runs_once_texts_are_loaded(self):
        load_extract_words(books=("PHP",))
        import_content("--if-texts-loaded", *content_files("PHP/*.json"))
        self.assertTrue(Sentence.objects.exists())

    def test_deploy_import_skips_files_whose_text_is_not_loaded(self):
        # Only the Greek is in: the deploy imports the New Testament and skips
        # Genesis instead of failing (which blocked every deploy once Genesis
        # was added before the Hebrew was imported).
        load_extract_words(languages=("grc",), books=("JHN", "ROM"))
        out = io.StringIO()
        genesis = content_files("GEN/GEN.1.*.json")
        import_content("--if-texts-loaded", *genesis, *content_files("JHN/JHN.1.*.json", "ROM/ROM.1.json"),
                       stdout=out)
        self.assertIn("run import_texts wlc. Skipped.", out.getvalue())
        self.assertTrue(Sentence.objects.filter(book="JHN").exists())
        self.assertTrue(Sentence.objects.filter(book="ROM").exists())
        self.assertFalse(Sentence.objects.filter(book="GEN").exists())
        # Run by hand, the missing text is an error that says what to do.
        with self.assertRaisesMessage(CommandError, "run import_texts wlc"):
            import_content(*genesis)


@override_settings(OWB_API_KEYS=["test-key"])
class ApiTest(TestCase):
    def setUp(self):
        # These endpoints are for our own servers (config/access.py).
        self.client.defaults["HTTP_X_OWB_KEY"] = "test-key"

    @classmethod
    def setUpTestData(cls):
        edition = load_extract_words(books=("JHN", "GEN"))
        import_content(*content_files("JHN/JHN.1.*.json", "GEN/GEN.1.*.json"))
        bsb = Edition.objects.create(code="bsb", name="Berean Standard Bible", language="eng",
                                     kind="reference", licence="Public domain", source="open-bibles",
                                     source_commit="test")
        Verse.objects.create(edition=bsb, book="JHN", chapter=1, verse=1,
                             text="In the beginning was the Word")
        Verse.objects.create(edition=edition, book="JHN", chapter=1, verse=1, text="Ἐν ἀρχῇ")
        # English numbering: a psalm's title is not a verse, so Psalm 3:1 is
        # our PSA.3.2; Hebrew Psalm 13:6 is English 13:5-6; Hebrew Genesis
        # 32:1 is English 31:55.
        for (book, chapter, verse), text in {
                ("PSA", 3, 1): "O LORD, how many are my foes!", ("PSA", 3, 2): "Many say of me",
                ("PSA", 13, 5): "But I have trusted in Your loving devotion;",
                ("PSA", 13, 6): "I will sing to the LORD,", ("GEN", 31, 55): "Early the next morning",
                ("GEN", 32, 1): "Jacob also went on his way"}.items():
            Verse.objects.create(edition=bsb, book=book, chapter=chapter, verse=verse, text=text)

    def test_passages_round_trip_the_content_files(self):
        response = self.client.get("/api/passages/jhn/1/")
        self.assertEqual(response.status_code, 200)
        # A chapter may be spread over several content files (John 1:1-18,
        # 1:19-51); the API returns all of its records, in file order.
        from_file = [r for path in sorted((CONTENT / "JHN").glob("JHN.1.*.json"))
                     for r in json.loads(path.read_text())["records"]]
        self.assertGreater(len(from_file), 17)   # both files, not just 1:1-18
        self.assertEqual(response.json()["records"], from_file)
        self.assertIn("JHN.1.1", response.json()["words"])

    def test_hebrew_passage_round_trips(self):
        response = self.client.get("/api/passages/gen/1/")
        self.assertEqual(response.status_code, 200)
        from_file = [r for path in sorted((CONTENT / "GEN").glob("GEN.1.*.json"))
                     for r in json.loads(path.read_text())["records"]]
        self.assertEqual(response.json()["records"], from_file)
        extract = json.loads((settings.REPO_ROOT / "data" / "hbo" / "GEN.1.json").read_text())
        self.assertEqual(response.json()["words"]["GEN.1.1"], extract["verses"]["GEN.1.1"])

    def test_chapter_text_by_edition(self):
        response = self.client.get("/api/text/JHN/1/?editions=bsb,sblgnt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["verses"][0]["text"],
                         {"bsb": "In the beginning was the Word", "sblgnt": "Ἐν ἀρχῇ"})

    def test_chapter_text_uses_our_verse_numbers(self):
        data = self.client.get("/api/text/PSA/3/?editions=bsb").json()
        self.assertEqual(data["numbering"], "source")
        self.assertEqual(data["verses"], [
            {"verse": 2, "text": {"bsb": "O LORD, how many are my foes!"}, "refs": {"bsb": ["PSA.3.1"]}},
            {"verse": 3, "text": {"bsb": "Many say of me"}, "refs": {"bsb": ["PSA.3.2"]}}])
        [verse] = self.client.get("/api/text/PSA/13/?editions=bsb").json()["verses"]
        self.assertEqual(verse, {"verse": 6, "refs": {"bsb": ["PSA.13.5", "PSA.13.6"]},
                                 "text": {"bsb": "But I have trusted in Your loving devotion; "
                                                 "I will sing to the LORD,"}})
        # A verse can move to another chapter.
        verses = self.client.get("/api/text/GEN/32/?editions=bsb").json()["verses"]
        self.assertEqual([(v["verse"], v["text"]["bsb"]) for v in verses],
                         [(1, "Early the next morning"), (2, "Jacob also went on his way")])
        self.assertEqual(self.client.get("/api/text/GEN/31/?editions=bsb").status_code, 404)

    def test_chapter_text_in_each_editions_numbering(self):
        data = self.client.get("/api/text/PSA/3/?editions=bsb&numbering=edition").json()
        self.assertEqual(data["verses"][0], {"verse": 1, "text": {"bsb": "O LORD, how many are my foes!"}})
        verses = self.client.get("/api/text/GEN/31/?editions=bsb&numbering=edition").json()["verses"]
        self.assertEqual(verses, [{"verse": 55, "text": {"bsb": "Early the next morning"}}])
        self.assertEqual(self.client.get("/api/text/PSA/3/?numbering=english").status_code, 400)

    def test_unknown_book_and_edition(self):
        self.assertEqual(self.client.get("/api/passages/XYZ/1/").status_code, 404)
        self.assertEqual(self.client.get("/api/text/JHN/1/?editions=nope").status_code, 400)

    def test_no_restricted_macula_fields(self):
        # Louw-Nida and SDBH word senses are used with permission, not openly
        # licensed: the word table and the API never carry them.
        from owb.sources import macula_greek, macula_hebrew
        restricted = set(macula_greek.RESTRICTED + macula_hebrew.RESTRICTED)
        self.assertFalse({f.name for f in Word._meta.get_fields()} & restricted)
        words = self.client.get("/api/passages/jhn/1/").json()["words"]["JHN.1.1"]
        self.assertTrue(words)
        self.assertFalse({k for w in words for k in w} & restricted)

    def test_editions_and_health(self):
        self.assertEqual({e["code"] for e in self.client.get("/api/editions/").json()}, {"sblgnt", "wlc", "bsb"})
        self.assertEqual(self.client.get("/healthz").json(), {"ok": True})


class AdminTest(TestCase):
    def test_review_event_records_the_reviewer(self):
        load_extract_words(books=("PHP",))
        import_content(*content_files("PHP/PHP.4.*.json"))
        user = get_user_model().objects.create_superuser("reviewer", "r@example.com", "pw-not-used-elsewhere")
        self.client.force_login(user)
        s = Sentence.objects.get(record_id="PHP.4.5.s2")
        page = self.client.get(f"/admin/translation/sentence/{s.pk}/change/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "PHP.4.5.s2")
        ReviewEvent.objects.create(sentence=s, user=user, action="comment", note="test")
        self.assertEqual(s.review_events.get().user, user)


class FindWordsTest(TestCase):
    """/api/words/find/ (api/views.py find_words): words by form and grammar."""

    @classmethod
    def setUpTestData(cls):
        load_extract_words(books=("JHN", "GEN"))

    def find(self, **params):
        return self.client.get("/api/words/find/", params)

    def test_a_greek_lemma_in_an_aorist_imperative(self):
        from api.views import find_pattern
        self.assertEqual(find_pattern("grc", {"tense": "A", "mood": "M"}), "^V-2?A.M")
        self.assertEqual(find_pattern("grc", {"pos": "noun", "case": "G"}), "^N-G..")
        answer = self.find(language="grc", lemma="λέγω", book="JHN").json()
        self.assertGreater(answer["count"], 50)
        self.assertTrue(all(v["v"].startswith("JHN.") for v in answer["verses"]))
        self.assertTrue(answer["more"])
        self.assertEqual(len(answer["verses"]), 50)
        imperatives = self.find(language="grc", tense="A", mood="M", book="JHN").json()
        for verse in imperatives["verses"]:
            for w in verse["words"]:
                self.assertRegex(w["morph"], r"^V-2?A.M")

    def test_hebrew_stem_and_state(self):
        answer = self.find(language="hbo", stem="h", book="GEN").json()
        self.assertTrue(answer["verses"])
        for verse in answer["verses"]:
            self.assertTrue(all(w["morph"].startswith("Vh") for w in verse["words"]))
        construct = self.find(language="hbo", pos="noun", state="c", book="GEN").json()
        self.assertTrue(all(w["morph"].endswith("c") for v in construct["verses"] for w in v["words"]))

    def test_bad_letters_are_refused(self):
        self.assertEqual(self.find(language="grc", tense="Z").status_code, 400)
        self.assertEqual(self.find(language="grc", tense=".*").status_code, 400)
        self.assertEqual(self.find(language="xx", lemma="x").status_code, 400)
        self.assertEqual(self.find(language="grc").status_code, 400)

    def test_paging(self):
        first = self.find(language="grc", lemma="λέγω").json()
        second = self.find(language="grc", lemma="λέγω", offset=50).json()
        self.assertNotEqual(first["verses"][0]["v"], second["verses"][0]["v"])
