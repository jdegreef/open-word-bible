"""The word-study additions: how a word is rendered (build_site.word_index
"r"), the words behind an English word (behind_files), and the pages in
scripts/more_pages.py."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
import hub_pages  # noqa: E402
import more_pages  # noqa: E402
from tests.site_build import built_site  # noqa: E402


class RenderingKeyTest(unittest.TestCase):
    def test_english_drops_leading_articles_and_possessives(self):
        key = build_site.rendering_key
        self.assertEqual(key("the Word", "en"), "word")
        self.assertEqual(key("his loyal love", "en"), "loyal love")
        self.assertEqual(key("\\v 13 my soul; \\q", "en"), "soul")
        self.assertEqual(key("to {{deity_pronoun:him|Him}}", "en"), "to him")
        # Japanese is kept as written.
        self.assertEqual(key("わたしの命", "ja"), "わたしの命")

    def test_only_content_words_are_credited(self):
        by_id = {"a": ("GEN.1.1", {"morph": "Td"}), "b": ("GEN.1.1", {"morph": "Ncbsa"}),
                 "c": ("JHN.1.1", {"morph": "T-NSM"}), "d": ("JHN.1.1", {"morph": "N-NSM"}),
                 "e": ("JHN.1.1", {"morph": "PREP"})}
        self.assertEqual(build_site.credited_tokens(["a", "b"], by_id), ["b"])
        self.assertEqual(build_site.credited_tokens(["c", "d"], by_id), ["d"])
        self.assertEqual(build_site.credited_tokens(["e", "d"], by_id), ["d"])
        # A link of function words alone credits them.
        self.assertEqual(build_site.credited_tokens(["e"], by_id), ["e"])


class WordIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = build_site.word_entries()

    def test_renderings_count_our_english(self):
        e = self.entries.get("λόγος")
        if not e:
            self.skipTest("John is not in this build")
        rows = e["r"]["en"]
        self.assertEqual(rows[0][0], "word")
        self.assertEqual([r[1] for r in rows], sorted((r[1] for r in rows), reverse=True))
        self.assertLessEqual(len(rows), build_site.RENDERINGS_SHOWN)
        self.assertGreaterEqual(e["rn"]["en"], sum(r[1] for r in rows))

    def test_behind_love(self):
        files = build_site.behind_files()
        self.assertEqual(len(files), build_site.WORD_SHARDS)
        love = json.loads(files[f"{build_site.BEHIND_DIR}/{build_site.word_shard('love')}.json"]).get("love")
        if not love:
            self.skipTest("no love in this build")
        lemmas = [row[0] for row in love]
        self.assertIn("ἀγάπη", lemmas)
        self.assertTrue(all(len(row) == 4 for row in love))


class FamilyTreesTest(unittest.TestCase):
    def test_every_name_is_in_its_verse(self):
        """Each name is spelled as our English has it in the sentence that
        holds its verse, at some level."""
        texts = {}
        for tree in more_pages.FAMILY_TREES:
            for _, line in tree["lines"]:
                for name, vid, _ in line:
                    book, chapter, _ = vid.split(".")
                    if (book, chapter) not in texts:
                        paths = [*(ROOT / "content" / book).glob(f"{book}.{chapter}.json"),
                                 *(ROOT / "content" / book).glob(f"{book}.{chapter}.*-*.json")]
                        if not paths:
                            self.skipTest(f"{book} {chapter} is not in this build")
                        texts[book, chapter] = [r for path in paths
                                                for r in json.loads(path.read_text(encoding="utf-8"))["records"]]
                    english = " ".join(text for r in texts[book, chapter] if vid in r["refs"]
                                       for text in r["renderings"]["en"].values())
                    self.assertIn(name, english, vid)


class MorePagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def read(self, path):
        return (self.out / path.strip("/") / "index.html").read_text(encoding="utf-8")

    def test_grammar_page_has_every_anchor_the_reader_links(self):
        text = self.read(more_pages.GRAMMAR_PATH)
        for letter in "PIFARL":
            self.assertIn(f'id="grc-tense-{letter}"', text)
        for letter in "NGDAV":
            self.assertIn(f'id="grc-case-{letter}"', text)
        for letter in "qNphHPt":
            self.assertIn(f'id="hbo-stem-{letter}"', text)
        self.assertIn('id="hbo-state-c"', text)

    def test_find_page(self):
        text = self.read(more_pages.FIND_PATH)
        self.assertIn('id="find-form"', text)
        self.assertIn("/api/words/find/", text)
        self.assertIn("more.js", text)

    def test_uncertain_pages(self):
        text = self.read(more_pages.UNCERTAIN_PATH)
        self.assertIn('class="unc-map"', text)
        self.assertIn(more_pages.uncertain_path("JHN"), text)
        self.assertIn('class="unc-list"', self.read(more_pages.uncertain_path("JHN")))

    def test_family_trees_page(self):
        text = self.read(more_pages.TREES_PATH)
        self.assertIn('data-person="Kenan"', text)
        self.assertEqual(text.count('id="jesus"'), 1)

    def test_readability_and_people_pages(self):
        self.assertIn("Flesch-Kincaid", self.read(more_pages.READABILITY_PATH))
        people = self.read(more_pages.PEOPLE_PATH)
        self.assertIn('id="people-data"', people)
        self.assertIn("/api/people", people)

    def test_classroom_and_stories_pages(self):
        text = self.read(more_pages.CLASSROOM_PATH)
        self.assertIn('id="cls-data"', text)
        self.assertIn('"interlinear": "/{b}/{c}/interlinear/"', text)
        self.assertIn('class="story-list"', self.read(more_pages.STORIES_PATH))
        self.assertIn('id="story"', self.read(more_pages.story_path(1)))

    def test_hub_pages_lead_into_what_they_name(self):
        text = self.read(hub_pages.INTERLINEAR_PATH)
        links = re.findall(r'href="(/[a-z0-9]+/\d+/interlinear/)"', text)
        self.assertTrue(links)
        for path in links:
            self.assertTrue((self.out / path.strip("/") / "index.html").exists(), path)
        for hub in (hub_pages.CROSSREFS_PATH, hub_pages.NOTES_PATH):
            # Its own links, not the footer's.
            links = re.findall(r'<li><a href="(/[^"#?]+/)"', self.read(hub).split("<main", 1)[1].split("</main>")[0])
            self.assertTrue(links, hub)
            for path in links:
                self.assertTrue((self.out / path.strip("/") / "index.html").exists(), path)
        verses = json.loads(re.search(r'id="rv-data">(.*?)</script>', self.read(hub_pages.RANDOM_PATH), re.S)[1])
        for name, path, text in verses:
            self.assertTrue(name and text)
            self.assertTrue((self.out / path.strip("/") / "index.html").exists(), path)

    def test_every_tool_is_a_page_and_the_footer_links_them(self):
        for _, rows in more_pages.tool_groups(build_site):
            for path, _, _ in rows:
                self.assertTrue((self.out / path.strip("/") / "index.html").exists(), path)
        self.assertIn('href="/tools/"', self.read("/"))


class SayItTest(unittest.TestCase):
    def test_respellings_mark_a_stress(self):
        for n in more_pages.pronunciations(build_site):
            self.assertRegex(n["say"], r"[A-Z]{2,}|^[A-Z]+$", n["name"])
            self.assertNotRegex(n["say"], r"[^A-Za-z -]", n["name"])


class DebatedTest(unittest.TestCase):
    def test_every_passage_has_decisions_to_show(self):
        data = json.loads((ROOT / "data" / "debated.json").read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ai_draft")
        for entry in data["passages"]:
            b, c, _ = entry["verse"].split(".")
            records = [r for r in build_site.chapter_records(b, int(c)) if entry["verse"] in r["refs"]]
            if not records:
                continue
            shown = more_pages.debated_decisions(records, entry)
            self.assertTrue(shown, entry["verse"])
            if entry.get("decisions"):
                self.assertEqual(len(shown), len(entry["decisions"]), entry["verse"])


    def test_each_passage_has_its_own_page(self):
        pages = more_pages.debated_item_pages(build_site)
        page = pages["/debated/isa-7-14/"]
        self.assertIn("<title>Isaiah 7:14: The young woman, or the virgin? · Open Word Bible</title>", page)
        self.assertIn('"@type":"FAQPage"', page)
        self.assertIn('href="/debated/isa-7-14/"', more_pages.debated_page(build_site))


class QuestionsTest(unittest.TestCase):
    def test_quotations_are_our_wording(self):
        """Words a question quotes are our English, at some level, in that chapter."""
        def norm(text):
            return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", "", text.lower().replace("’", "")))
        for path in sorted((ROOT / "data" / "questions").glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "ai_draft")
            for chapter, questions in data["chapters"].items():
                self.assertEqual(len(questions), 3, f"{path.stem} {chapter}")
                records = build_site.chapter_records(path.stem, int(chapter))
                text = norm(" ".join(build_site.plain(t) for r in records for t in r["renderings"]["en"].values()))
                for q in questions:
                    for quoted in re.findall(r'"([^"]+)"', q):
                        self.assertIn(norm(quoted).strip(), text, f"{path.stem} {chapter}: {quoted}")


class StoriesTest(unittest.TestCase):
    def test_a_year_of_stories_with_text(self):
        data = json.loads((ROOT / "data" / "stories.json").read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ai_draft")
        self.assertEqual(len(data["stories"]), 52)
        for entry in data["stories"]:
            self.assertTrue(entry["question"].endswith("?"), entry["title"])
            if entry["from"] not in build_site.translated_verses():
                continue
            self.assertTrue(more_pages.story_paragraphs(build_site, entry), entry["title"])


class LectionaryTest(unittest.TestCase):
    def test_easter_and_every_day_has_readings(self):
        import datetime
        self.assertEqual(more_pages.easter(2026), datetime.date(2026, 4, 5))
        self.assertEqual(more_pages.easter(2027), datetime.date(2027, 3, 28))
        self.assertEqual(more_pages.easter(2038), datetime.date(2038, 4, 25))
        data = json.loads((ROOT / "data" / "lectionary.json").read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ai_draft")
        for start in range(2025, 2045):
            letter, days = more_pages.church_year(start)
            self.assertEqual(days[0][1], "advent1")
            self.assertEqual(days[-1][1], "proper29", start)
            self.assertEqual(len({d for d, _ in days}), len(days), start)
            for day, key in days:
                readings = data["feasts"].get(key) or data["years"][letter].get(key)
                self.assertTrue(readings, (start, key))
                self.assertTrue(key in ("christmas", "ash", "goodfriday", "ascension", "epiphany")
                                or day.weekday() == 6, (start, key, day))

    def test_references_are_books_we_know(self):
        data = json.loads((ROOT / "data" / "lectionary.json").read_text(encoding="utf-8"))
        days = list(data["feasts"].values()) + [d for y in data["years"].values() for d in y.values()]
        for d in days:
            for name in ("first", "psalm", "second", "gospel"):
                if name in d:
                    book = d[name].split(" ")[0]
                    self.assertIn(book, build_site.refs.BOOK_CODES, d[name])
                    starts, chapters = more_pages.reading_parts(d[name])
                    self.assertTrue(starts and chapters, d[name])


class EmbedTest(unittest.TestCase):
    def test_every_book_has_a_name_and_slug(self):
        books = more_pages.embed_books(build_site)
        self.assertEqual([b[0] for b in books], list(build_site.refs.BOOK_CODES))
        names = [n.lower() for b in books for n in [b[2], *b[3]]]
        self.assertEqual(len(names), len(set(names)), "a name shared by two books")
        self.assertIn("1 cor", names)
        self.assertNotIn("/*BOOKS*/[]", more_pages.embed_js(build_site))
