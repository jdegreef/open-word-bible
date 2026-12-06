import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ngram_overlap  # noqa: E402

RECORD = {
    "id": "COL.1.27.s1",
    "refs": ["COL.1.27"],
    "renderings": {"en": {
        "B": "God chose to make known how rich this is. \\v 27 The mystery is this: "
             "{{christos:Christ|the Messiah}} in you, the hope of glory.",
    }},
}


class NgramOverlapTest(unittest.TestCase):
    def test_plain_uses_defaults_and_drops_markers_and_brackets(self):
        self.assertEqual(ngram_overlap.plain("[the] Son \\v 2 of {{christos:Christ|Messiah}}"),
                         "the Son  of Christ")

    def test_words_keep_apostrophes(self):
        self.assertEqual(ngram_overlap.words("Christ’s body, God's people."),
                         ["Christ's", "body", "God's", "people"])

    def test_hausa_apostrophe_letter_matches_a_typed_apostrophe(self):
        # Open Word Bible writes Hausa's glottal stop as the letter ʼ; other
        # Hausa Bibles type ' or ’ (docs/hausa-style.md, section 10).
        self.assertEqual(ngram_overlap.words("ʼyaʼyan Israʼila ɗaya"),
                         ngram_overlap.words("'ya'yan Isra’ila ɗaya"))
        self.assertEqual(ngram_overlap.words("ʼyaʼyan Israʼila ɗaya"), ["ya'yan", "Isra'ila", "ɗaya"])

    def test_arabic_words_are_compared_without_marks(self):
        self.assertEqual(ngram_overlap.words("فَقَالَتْ رَاعُوثُ ٱلْمُوآبِيَّةُ إِلَى ٱلْحَقْلِ"),
                         ngram_overlap.words("فقالت راعوث الموابيه الي الحقل"))

    def test_usx_verses(self):
        usx = ('<usx><chapter number="1" style="c" sid="RUT 1"/>'
               '<para style="s1">heading</para>'
               '<para style="p"><verse number="1" style="v" sid="RUT 1:1"/>one '
               '<note caller="+" style="f">note</note>two<verse eid="RUT 1:1"/>'
               '<verse number="2" style="v" sid="RUT 1:2"/>three</para>'
               '<para style="p">four<verse eid="RUT 1:2"/></para></usx>')
        with tempfile.TemporaryDirectory() as d:
            Path(d, "08RUT.usx").write_text(usx, encoding="utf-8")
            self.assertEqual(ngram_overlap.read_usx(d), {"RUT.1.1": "one two", "RUT.1.2": "three four"})

    def test_gurmukhi_words_are_compared_without_spelling_marks(self):
        self.assertEqual(ngram_overlap.words("ਪੁੱਤ੍ਰਾਂ ਖ਼ੁਸ਼ਖ਼ਬਰੀ ਸੰਸਾਰ"),
                         ngram_overlap.words("ਪੁਤਰਾਂ ਖੁਸਖਬਰੀ ਸਂਸਾਰ"))

    def test_bengali_words_are_compared_without_spelling_marks(self):
        # Carey-era and modern spellings; য় typed precomposed or with a nukta.
        self.assertEqual(ngram_overlap.words("যীশু খ্রীষ্ট ঈশ্বরের দয়া"),
                         ngram_overlap.words("যিশু খ্রিষ্ট ইশ্বরের দয\u09bc\u09be"))
        self.assertEqual(len(ngram_overlap.words("আমি তোমাকে ভালবাসি।")), 3)

    def test_thai_is_cut_into_words_or_clusters(self):
        # Thai has no spaces between words: without a dictionary it is cut
        # into clusters, a letter with its vowels and tone marks.
        found = ngram_overlap.words("พระเจ้าทรงรักโลก")
        self.assertGreater(len(found), 1)
        self.assertEqual("".join(found), "พระเจ้าทรงรักโลก")
        if not ngram_overlap.THAI_WORDS:
            self.assertEqual(found, ["พ", "ระ", "เจ้า", "ท", "ร", "ง", "รั", "ก", "โล", "ก"])

    def test_usfm_verses(self):
        usfm = ("\\id RUT Punjabi\n\\h ਰੂਥ\n\\c 1\n\\s ਸਿਰਲੇਖ\n"
                "\\p \\v 1 ਇੱਕ \\f + \\ft ਨੋਟ\\f* ਦੋ\n\\q ਤਿੰਨ \\v 2 \\wj ਚਾਰ\\wj*\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "08_RUT.usfm").write_text(usfm, encoding="utf-8")
            self.assertEqual(ngram_overlap.read_usfm(d), {"RUT.1.1": "ਇੱਕ ਦੋ ਤਿੰਨ", "RUT.1.2": "ਚਾਰ"})

    def test_runs_merge_overlapping_ngrams(self):
        ours = "a b c d e x f g h".split()
        theirs = "q a b c d e r f g h".split()
        self.assertEqual(ngram_overlap.runs(ours, theirs, 3), [(0, 5), (6, 9)])
        self.assertEqual(ngram_overlap.runs(ours, theirs, 4), [(0, 5)])

    def test_compare_and_distinctive(self):
        editions = {
            "pd": {"COL.1.27": "To them God willed to make known ... Christ in you, the hope of glory"},
            "other": {"COL.1.27": "God chose to make known how rich ... Christ in you, the hope of glory."},
        }
        [result] = ngram_overlap.compare([RECORD], "en", ["L", "B"], editions, 5)
        self.assertEqual(result["level"], "B")
        text = {name: [" ".join(result["words"][s:e]) for s, e in spans]
                for name, spans in result["runs"].items()}
        self.assertEqual(text, {
            "pd": ["Christ in you the hope of glory"],
            "other": ["God chose to make known how rich", "Christ in you the hope of glory"],
        })
        found = ngram_overlap.distinctive(result, ["other"], ["pd"])
        self.assertEqual([" ".join(result["words"][s:e]) for s, e in found["other"]],
                         ["God chose to make known how rich"])

    def test_compare_uses_english_verse_numbers(self):
        # Our PSA.3.2 is Psalm 3:1 in English Bibles; PSA.3.1 is the title.
        record = {"id": "PSA.3.2.s1", "refs": ["PSA.3.1", "PSA.3.2"],
                  "renderings": {"en": {"L": "how many are my foes have become"}}}
        editions = {"pd": {"PSA.3.1": "LORD, how many are my foes have become!",
                           "PSA.3.2": "Many are saying of me"}}
        [result] = ngram_overlap.compare([record], "en", ["L"], editions, 6)
        self.assertEqual(result["runs"], {"pd": [(0, 7)]})
        record["refs"] = ["PSA.3.3"]
        [result] = ngram_overlap.compare([record], "en", ["L"], editions, 6)
        self.assertEqual(result["runs"], {})

    def test_main_with_extra_file_only(self):
        with tempfile.TemporaryDirectory() as d:
            content = Path(d) / "COL.1.json"
            content.write_text(json.dumps({"records": [RECORD]}), encoding="utf-8")
            extra = Path(d) / "other.tsv"
            extra.write_text("# comment\nCOL.1.27\tGod chose to make known how rich it is\n",
                             encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                ngram_overlap.main([str(content), "--no-open-bibles", "--extra", f"other={extra}"])
        self.assertIn("other     7 words  God chose to make known how rich", out.getvalue())
        self.assertIn("(extra)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
