"""Full entries (data/entries/): their shape, their references and their
length, checked without building the site. EntityPagesTest in test_site.py
checks the pages they make."""
import datetime
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402

KINDS = {"person", "place", "people", "concept", "deity", "disambiguation"}
REF = re.compile(r"^[1-3A-Z]{3}\.\d+(\.\d+(-\d+)?)?$")


def words(text):
    return len(re.findall(r"[\w’'-]+", text))


def entry_refs(entry):
    """Every verse reference an entry makes, in its fields and its text."""
    found = list(entry.get("key_passages", []))
    found += [r for rel in entry.get("relations", []) for r in rel.get("refs", [])]
    text = json.dumps(entry["en"], ensure_ascii=False)
    found += [m[1] for m in build_site.ENTRY_MARKUP.findall(text) if m[0] in ("quote", "ref")]
    w = entry["en"]
    found += [r for f in w.get("facts", []) for r in f.get("refs", [])] + [s["ref"] for s in w.get("story", [])]
    return found


class EntriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = build_site.entries()

    def test_shape(self):
        self.assertTrue(self.entries)
        for path, e in self.entries.items():
            with self.subTest(path):
                self.assertRegex(path, r"^/(names|glossary)/[a-z0-9-]+/$")
                self.assertIn(e["kind"], KINDS)
                # Nothing is marked reviewed by Claude (CLAUDE.md).
                self.assertEqual(e["status"], "ai_draft")
                datetime.date.fromisoformat(e["updated"])
                self.assertIn("en", e)
                if e["kind"] == "disambiguation":
                    self.assertGreaterEqual(len(e["en"]["items"]), 2)

    def test_lengths(self):
        """An answer of 40 to 60 words; a full entry's body 400 to 700."""
        for path, e in self.entries.items():
            w = e["en"]
            with self.subTest(path):
                self.assertTrue(40 <= words(build_site.entry_plain(w["answer"])) <= 60, path)
                if e["kind"] != "disambiguation":
                    body = sum(words(build_site.entry_plain(p)) for s in w["sections"] for p in s["text"])
                    self.assertTrue(400 <= body <= 700, f"{path}: {body} words")
                    self.assertTrue(3 <= len(e["key_passages"]) <= 7)
                    self.assertTrue(3 <= len(w["faq"]) <= 5)

    def test_references_are_verses(self):
        """Every reference names verses the translation has, so a quote is
        never empty and a link never leads nowhere."""
        for path, e in self.entries.items():
            for ref in entry_refs(e):
                with self.subTest(path=path, ref=ref):
                    self.assertRegex(ref, REF)
                    # A range may span a verse the translation omits
                    # (Matthew 23:14); its ends must be there.
                    vids = build_site.entry_ref_vids(ref)
                    for vid in {vids[0], vids[-1]}:
                        self.assertTrue(build_site.verse_levels(vid, "en").get("B"), vid)

    def test_markup_is_whole(self):
        """No stray braces: every {...} in an entry's text is markup."""
        for path, e in self.entries.items():
            text = build_site.ENTRY_MARKUP.sub("", json.dumps(e["en"], ensure_ascii=False))
            with self.subTest(path):
                self.assertNotRegex(text, r"[{}][a-z]+:")

    def test_relations_stored_once(self):
        """A relation is stored on one side only; the other page shows its
        inverse (build_site.RELATION_INVERSE)."""
        seen = set()
        for path, e in self.entries.items():
            for r in e.get("relations", []):
                with self.subTest(path=path, to=r["to"]):
                    self.assertIn(r["type"], build_site.RELATION_INVERSE)
                    self.assertNotEqual(r["to"], path)
                    pair = frozenset((path, r["to"]))
                    self.assertNotIn(pair, seen)
                    seen.add(pair)


if __name__ == "__main__":
    unittest.main()
