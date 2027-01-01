"""Study notes and book outlines (data/study/, docs/study-notes.md): the
data's shape, and how the chapter and book pages show them."""
import json
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
import study_notes  # noqa: E402
from owb import refs, study  # noqa: E402

STUDY = sorted((ROOT / "data" / "study").glob("*.json"))
# Greek and Hebrew script: notes name words in English, never in the original.
ORIGINAL_SCRIPT = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u0590-\u05ff]")


def chapter_verses(book, chapter):
    records, _ = build_site.load_chapter(book, chapter)
    return {refs.parse(v).verse for r in records for v in r["refs"] if refs.parse(v).chapter == chapter}


class StudyDataTest(unittest.TestCase):
    def test_there_is_at_least_one_book(self):
        self.assertTrue(STUDY)

    def test_files_are_drafts_with_notes_on_every_chapter(self):
        for path in STUDY:
            data = json.loads(path.read_text(encoding="utf-8"))
            book = path.stem
            self.assertIn(book, refs.BOOK_CODES, path.name)
            # Only a named human reviewer changes this.
            self.assertEqual(data["status"], "ai_draft", path.name)
            have = {c for b, c in build_site.chapter_set() if b == book}
            self.assertEqual({int(c) for c in data["notes"]}, have, f"{book}: a chapter without notes, or one too many")

    def test_each_note_is_a_span_of_its_chapter_in_order(self):
        for path in STUDY:
            data = json.loads(path.read_text(encoding="utf-8"))
            for chapter, notes in data["notes"].items():
                verses = chapter_verses(path.stem, int(chapter))
                starts = [(n["start"], n["end"]) for n in notes]
                self.assertEqual(starts, sorted(starts), f"{path.stem} {chapter}: notes out of order")
                for n in notes:
                    where = f'{path.stem} {chapter}:{n["start"]}-{n["end"]}'
                    self.assertEqual(set(n), {"start", "end", "title", "text"}, where)
                    self.assertLessEqual(n["start"], n["end"], where)
                    self.assertIn(n["start"], verses, where)
                    self.assertIn(n["end"], verses, where)

    def test_notes_are_short_plain_english(self):
        for path in STUDY:
            data = json.loads(path.read_text(encoding="utf-8"))
            for chapter, notes in data["notes"].items():
                for n in notes:
                    where = f'{path.stem} {chapter}:{n["start"]}'
                    words = len(n["text"].split())
                    self.assertTrue(12 <= words <= 120, f"{where}: {words} words (12 to 120)")
                    self.assertLessEqual(len(n["title"].split()), 10, where)
                    for text in (n["title"], n["text"]):
                        self.assertNotRegex(text, ORIGINAL_SCRIPT, where)
                        # No reader settings: notes are not translation.
                        self.assertNotIn("{{", text, where)
                        self.assertEqual(text, text.strip(), where)

    def test_outline_parts_follow_each_other(self):
        for path in STUDY:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not data.get("outline"):
                continue

            def key(v):
                c, n = v.split(".")
                return int(c), int(n)

            def check(parts, start, end, book=path.stem):
                self.assertEqual(key(parts[0]["start"]), start, book)
                self.assertEqual(key(parts[-1]["end"]), end, book)
                for a, b in zip(parts, parts[1:]):
                    ea, sb = key(a["end"]), key(b["start"])
                    self.assertTrue(sb == (ea[0], ea[1] + 1) or sb == (ea[0] + 1, 1),
                                    f'{book}: gap or overlap between {a["end"]} and {b["start"]}')
                for p in parts:
                    if p.get("parts"):
                        check(p["parts"], key(p["start"]), key(p["end"]), book)

            chapters = sorted(c for b, c in build_site.chapter_set() if b == path.stem)
            last = max(chapter_verses(path.stem, chapters[-1]))
            check(data["outline"], (chapters[0], 1), (chapters[-1], last))


class StudyPagesTest(unittest.TestCase):
    def test_chapter_block_lists_the_notes_for_readers_without_script(self):
        notes = build_site.chapter_study("JHN", 3, "en")
        self.assertTrue(notes)
        block = build_site.chapter_study_html("JHN", 3, "en")
        self.assertIn('id="study-static"', block)
        self.assertEqual(block.count('class="study-note"'), len(notes))
        self.assertIn('<a class="study-ref" href="#v16">3:16\u201318</a>', block)
        # The draft notice, as on every editorial aid.
        self.assertIn("drafts", block)

    def test_books_without_notes_and_languages_without_a_translation_have_none(self):
        with unittest.mock.patch.object(study, "translation", return_value=None):
            self.assertEqual(build_site.chapter_study_html("JHN", 3, "fr"), "")
            self.assertEqual(build_site.book_study_outline("JHN", "fr"), "")
        self.assertEqual(build_site.chapter_study("OBA", 1, "en"), [])
        self.assertEqual(build_site.chapter_study_html("OBA", 1, "en"), "")

    def test_book_page_outline_links_each_part(self):
        html = build_site.book_study_outline("JHN", "en")
        self.assertIn('id="book-structure-h"', html)
        self.assertIn(f'href="{build_site.chapter_url("JHN", 13)}#v1"', html)
        self.assertIn("John 1:19\u201312:50", html)

    def test_chapter_page_offers_the_switch_and_carries_the_notes(self):
        page = build_site.chapter_page("JHN", 3, "en")
        text = page if isinstance(page, str) else page[0]
        self.assertIn('data-setting="study_notes"', text)
        self.assertIn('id="study-static"', text)

    def test_a_translated_book_shows_its_notes_in_that_language(self):
        page = build_site.chapter_page("JHN", 3, "es")
        text = page if isinstance(page, str) else page[0]
        self.assertIn('data-setting="study_notes"', text)
        block = build_site.chapter_study_html("JHN", 3, "es")
        self.assertIn("Nicodemo", block)
        self.assertNotIn('lang="en"', block)
        self.assertIn("Prólogo", build_site.book_study_outline("JHN", "es"))


class StudyTranslationTest(unittest.TestCase):
    """data/study/<lang>/<BOOK>.json (owb/study.py, scripts/study_notes.py)."""

    def test_every_translation_is_valid(self):
        for path in sorted((ROOT / "data" / "study").glob("*/*.json")):
            self.assertEqual(study.check_file(path), [])

    def stale(self):
        """John in Spanish, with the note on 3:16-18 written from older English."""
        data = json.loads((ROOT / "data" / "study" / "es" / "JHN.json").read_text(encoding="utf-8"))
        next(n for n in data["notes"]["3"] if n["start"] == 16)["source"] = "0" * 12
        data["outline"]["source"] = "0" * 12
        return unittest.mock.patch.object(study, "translation", return_value=data)

    def test_a_stale_note_shows_in_english_and_says_so(self):
        with self.stale():
            notes = {n["start"]: n for n in build_site.chapter_study("JHN", 3, "es")}
            self.assertEqual(notes[16]["lang"], "en")
            self.assertEqual(notes[16]["title"], "For God so loved the world")
            self.assertNotIn("lang", notes[19])
            self.assertIn('id="study-3-16-18" lang="en" dir="ltr"', build_site.chapter_study_html("JHN", 3, "es"))
            self.assertEqual(study.outline("JHN", "es"), [])
            # And the worklist asks for it again, with nothing else.
            _, outline, todo = study_notes.parse(study_notes.export("es", "JHN"))
            self.assertEqual(list(todo), [("3", 16, 18)])
            self.assertTrue(outline)

    def test_german_notes_print_paired_quotation_marks(self):
        # German is stored with straight quotes, which the site turns into
        # low-high ones; marks stored already curled come out wrong.
        for path in sorted((ROOT / "data" / "study" / "de").glob("*.json")):
            for chapter in json.loads(path.read_text(encoding="utf-8"))["notes"]:
                for n in build_site.chapter_study(path.stem, int(chapter), "de"):
                    for text in (n["title"], n["text"]):
                        self.assertEqual(text.count("\u201e"), text.count("\u201c"),
                                         f"{path.stem} {chapter}:{n['start']}: {text}")

    def test_import_refuses_english_and_lost_references(self):
        _, errors = study_notes.build("es", "JHN", study_notes.export("es", "JHN", everything=True))
        self.assertTrue(any("still in English" in e for e in errors))
        head = f"# source: {study_notes.book_digest('JHN')}\n@notes\n"
        text = head + "10:40-42 De nuevo\nJesús vuelve al lugar donde bautizó Juan.\n"
        data, errors = study_notes.build("es", "JHN", text)
        self.assertEqual(errors, ["10:40-42: references differ from the English: 1:28 there, none here"])
        # The notes the worklist doesn't have are kept.
        self.assertEqual(data["notes"]["3"], study.translation("JHN", "es")["notes"]["3"])
        self.assertTrue(study_notes.build("es", "JHN", "# source: 0\n@notes\n")[1])


if __name__ == "__main__":
    unittest.main()
