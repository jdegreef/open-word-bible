import copy
import json
import re
import unittest
from pathlib import Path

from owb import validate

EXAMPLE = Path(__file__).resolve().parents[1] / "content" / "JHN" / "JHN.1.1-18.json"


def example_records():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))["records"]


class ValidateTest(unittest.TestCase):
    def test_example_file_validates(self):
        self.assertEqual(validate.validate_file(EXAMPLE), [])

    def test_made_up_token_fails(self):
        record = example_records()[0]
        record["decisions"][0]["tokens"] = ["n43001001099"]
        errors = validate.validate_record(record)
        self.assertTrue(any("unknown token 'n43001001099'" in e for e in errors), errors)

    def test_made_up_source_token_fails(self):
        record = example_records()[0]
        record["source"]["tokens"].append("n43001001018")
        self.assertTrue(validate.validate_record(record))

    def test_token_from_another_verse_fails(self):
        record = example_records()[1]  # John 1:2
        record["decisions"][0]["tokens"] = ["n43001001001"]  # John 1:1
        self.assertTrue(validate.validate_record(record))

    def test_edited_source_text_fails(self):
        record = example_records()[0]
        record["source"]["text"] += " "
        self.assertTrue(any("source.text" in e for e in validate.validate_record(record)))

    def test_romans_16_25_27_name_the_nestle_1904_text(self):
        path = EXAMPLE.parents[1] / "ROM" / "ROM.16.json"
        record = next(r for r in json.loads(path.read_text(encoding="utf-8"))["records"]
                      if r["id"] == "ROM.16.25.s1")
        self.assertEqual(validate.validate_record(record), [])
        record["source"]["text_id"] = "SBLGNT@v1.2"
        self.assertTrue(any("is not the text" in e for e in validate.validate_record(record)))
        other = example_records()[0]
        other["source"]["text_id"] = "Nestle1904@macula-greek"
        self.assertTrue(any("is not the text" in e for e in validate.validate_record(other)))

    def test_unknown_setting_fails(self):
        record = example_records()[0]
        record["renderings"]["en"]["B"] = "In the {{colour:beginning|start}}"
        self.assertTrue(any("unknown setting 'colour'" in e for e in validate.validate_record(record)))

    def test_known_setting_passes(self):
        record = example_records()[0]
        record["renderings"]["en"]["B"] = "the light of {{gender:all people|men}}"
        record.pop("alignments", None)   # they belong to the real rendering
        self.assertEqual(validate.validate_record(record), [])

    def test_line_markers_between_words_pass(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.12.s1")
        en = record["renderings"]["en"]
        en["B"] = en["B"].replace(", ", ", \\q ", 1)
        self.assertIn("\\q", en["B"])
        self.assertEqual(validate.validate_record(record), [])

    def test_misplaced_line_markers_fail(self):
        for bad, reason in (("\\q In the beginning", "starts with a line marker"),
                            ("In the beginning \\q", "ends with a line marker"),
                            ("In the \\q \\q beginning", "doubled line marker"),
                            ("In the\\q beginning", "stand alone"),
                            ("In the {{gender:all \\q people|men}}", "inside a setting span"),
                            ("In the \\x beginning", "unknown backslash marker")):
            record = example_records()[0]
            record["renderings"]["en"]["L"] = bad
            errors = validate.validate_record(record)
            self.assertTrue(any(reason in e for e in errors), (bad, errors))

    def test_line_marker_next_to_a_verse_marker_fails(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.12.s1")
        record["renderings"]["en"]["B"] = record["renderings"]["en"]["B"].replace("\\v 13 ", "\\q \\v 13 ")
        self.assertTrue(any("next to a verse marker" in e for e in validate.validate_record(record)))

    def test_line_marker_in_the_gloss_fails(self):
        record = example_records()[0]
        record["literal_gloss"] = record["literal_gloss"].replace(" ", " \\q ", 1)
        self.assertTrue(any("renderings only" in e for e in validate.validate_record(record)))

    def test_placeholder_left_in_the_text_fails(self):
        record = example_records()[0]
        record["renderings"]["en"]["R"] = "In the beginning @He@ was there."
        self.assertTrue(any("placeholder '@He@'" in e for e in validate.validate_record(record)))

    def test_layer_language_rules(self):
        base = example_records()[0]
        meaning = copy.deepcopy(base)
        meaning["decisions"][0]["language"] = "en"
        self.assertTrue(any("language null" in e for e in validate.validate_record(meaning)))
        rendering = copy.deepcopy(base)
        rendering["decisions"][4]["language"] = None
        self.assertTrue(validate.validate_record(rendering))

    def test_bad_enums_fail(self):
        record = example_records()[0]
        record["status"] = "approved"
        record["decisions"][0]["category"] = "vibes"
        errors = validate.validate_record(record)
        self.assertTrue(any("status" in e for e in errors))
        self.assertTrue(any("category" in e for e in errors))

    def test_enums_come_from_schema(self):
        self.assertEqual(validate.STATUSES, ["ai_draft", "meaning_reviewed", "reviewed", "revised"])
        self.assertIn("setting_alternative", validate.CATEGORIES)

    def test_sentence_across_verses_needs_its_marker(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.12.s1")
        self.assertEqual(record["refs"], ["JHN.1.12", "JHN.1.13"])
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["B"] = record["renderings"]["en"]["B"].replace("\\v 13 ", "")
        self.assertTrue(any("verse markers" in e for e in validate.validate_record(record)))

    def _reason_errors(self, word):
        record = example_records()[0]
        record["decisions"][0]["reason"] += f" Compare {word}."
        return [e for e in validate.validate_record(record) if "source data" in e]

    def test_greek_copied_from_the_data_passes(self):
        from owb.sources import macula_greek
        tok = macula_greek.load_tokens("JHN.1.1")[4]
        for word in (tok.text, tok.lemma, tok.normalized):
            self.assertEqual(self._reason_errors(word), [], word)

    def test_greek_typed_by_hand_fails(self):
        import unicodedata
        from owb.sources import macula_greek
        word = macula_greek.load_tokens("JHN.1.1")[4].text
        # The same word with oxia for tonos, decomposed, or misspelled.
        lookalike = word.translate({0x03cc: 0x1f79})
        self.assertNotEqual(lookalike, word)
        for bad in (lookalike, unicodedata.normalize("NFD", word), word + word[-1]):
            errors = self._reason_errors(bad)
            self.assertTrue(errors and "decisions[0].reason: Greek" in errors[0], bad)

    def test_greek_in_renderings_is_checked_too(self):
        from owb.sources import macula_greek
        word = macula_greek.load_tokens("JHN.1.1")[4].text
        record = example_records()[0]
        record["renderings"]["en"]["L"] += " " + word[::-1]
        self.assertTrue(any("renderings.en.L: Greek" in e
                            for e in validate.validate_record(record)))

    def test_hebrew_copied_from_the_data_passes(self):
        from owb import refs
        from owb.sources import macula_hebrew
        prefix, noun = macula_hebrew._all()[refs.parse("GEN.1.1")][:2]
        whole = prefix.text + noun.text
        for word in (noun.text, noun.lemma, whole, macula_hebrew._ACCENTS.sub("", whole)):
            self.assertEqual(self._reason_errors(word), [], word)

    def test_hebrew_typed_by_hand_fails(self):
        from owb import refs
        from owb.sources import macula_hebrew
        noun = macula_hebrew._all()[refs.parse("GEN.1.1")][1]
        errors = self._reason_errors(noun.lemma[::-1])
        self.assertTrue(errors and "Hebrew" in errors[0], errors)

    def test_genesis_validates(self):
        for path in sorted((EXAMPLE.parents[1] / "GEN").glob("*.json")):
            self.assertEqual(validate.validate_file(path), [], path)

    def _genesis(self, rid):
        path = EXAMPLE.parents[1] / "GEN" / "GEN.1.1-13.json"
        return next(r for r in json.loads(path.read_text(encoding="utf-8"))["records"]
                    if r["id"] == rid)

    def test_hebrew_record_must_hold_whole_verses(self):
        record = self._genesis("GEN.1.3.s1")
        record["source"]["tokens"] = record["source"]["tokens"][:-2]
        del record["source"]["text"]
        record["decisions"] = []
        errors = validate.validate_record(record)
        self.assertTrue(any("every word of its verses" in e for e in errors), errors)

    def test_hebrew_source_text_is_rebuilt_from_morphemes(self):
        record = self._genesis("GEN.1.1.s1")
        # A prefix is written joined to its word: 11 morphemes, 7 words.
        self.assertEqual(len(record["source"]["tokens"]), 11)
        self.assertEqual(len(record["source"]["text"].split()), 7)
        record["source"]["text"] = record["source"]["text"].replace(" ", "", 1)
        self.assertTrue(any("source.text" in e for e in validate.validate_record(record)))

    def test_source_text_id_must_match_its_language(self):
        record = self._genesis("GEN.1.1.s1")
        record["source"]["text_id"] = "SBLGNT@v1.2"
        errors = validate.validate_record(record)
        self.assertTrue(any("is not the text for 'hbo'" in e for e in errors), errors)

    def test_record_cut_mid_sentence_fails(self):
        record = example_records()[0]
        record["source"]["tokens"] = record["source"]["tokens"][:5]
        del record["source"]["text"]
        record["decisions"] = [d for d in record["decisions"]
                               if set(d["tokens"]) <= set(record["source"]["tokens"])]
        self.assertTrue(any("ends mid-sentence at n43001001005" in e
                            for e in validate.validate_record(record)))

    def test_two_sentences_in_one_record_fail(self):
        first, second = example_records()[:2]
        first["refs"] += second["refs"]
        first["source"]["tokens"] += second["source"]["tokens"]
        del first["source"]["text"]
        for level in "LBR":
            for lang in first["renderings"]:
                first["renderings"][lang][level] += " \\v 2 x"
        first["literal_gloss"] += " \\v 2 x"
        errors = validate.validate_record(first)
        self.assertTrue(any("a sentence ends at n43001001017" in e for e in errors), errors)

    def test_punctuation_decision_allows_a_different_boundary(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        self.assertEqual(validate.validate_record(record), [])
        record["decisions"] = [d for d in record["decisions"] if d["category"] != "punctuation"]
        errors = validate.validate_record(record)
        self.assertTrue(any("a sentence ends at n43001003010" in e for e in errors), errors)
        self.assertTrue(any("ends mid-sentence at n43001003012" in e for e in errors), errors)

    def test_meaning_decision_with_a_wording_category_fails(self):
        record = example_records()[0]
        record["decisions"][0]["category"] = "word_choice"
        self.assertTrue(any("about wording" in e for e in validate.validate_record(record)))

    def test_meaning_categories_come_from_schema(self):
        self.assertIn("word_sense", validate.MEANING_CATEGORIES)
        self.assertNotIn("setting_alternative", validate.MEANING_CATEGORIES)

    def test_meaning_decision_naming_a_language_fails(self):
        for text in ("English needs the article here.", "En espa\u00f1ol se dice así."):
            record = example_records()[0]
            record["decisions"][0]["reason"] = text
            errors = validate.validate_record(record)
            self.assertTrue(any("decisions[0].reason: names" in e for e in errors), (text, errors))

    def test_a_people_and_its_ancient_language_may_be_named(self):
        # Persian kings and Arabic cognates of Hebrew words are history, not
        # wording, even once Arabic and Persian are reading languages.
        for text in ("The Persian king Cyrus.", "An Arabic word of the same root means \"to cover\"."):
            record = example_records()[0]
            record["decisions"][0]["reason"] = text
            errors = validate.validate_record(record)
            self.assertFalse(any("names" in e for e in errors), (text, errors))
        self.assertEqual(validate.HISTORICAL_NAMES, {"Arabic", "Persian"})

    def test_meaning_decision_with_a_setting_fails(self):
        record = example_records()[0]
        record["decisions"][0]["choice"] = "{{gender:all people|men}}"
        self.assertTrue(any("decisions[0].choice: a reader setting is wording" in e
                            for e in validate.validate_record(record)))

    def test_rendering_decision_may_name_its_language(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        rendering = next(d for d in record["decisions"] if d["layer"] == "rendering")
        rendering["reason"] = "Plain English for Readable."
        self.assertEqual(validate.validate_record(record), [])

    def test_badly_formed_setting_spans_fail(self):
        for span, message in (("{{gender:people}}", "at least one"),
                              ("{{gender:people|}}", "at least one"),
                              ("{{gender:people|people}}", "repeats"),
                              ("{{gender:people| men}}", "spaces"),
                              ("{{deity_pronoun:him|He}}", "capitalised")):
            record = example_records()[0]
            record["renderings"]["en"]["B"] = f"the light of {span}"
            errors = validate.validate_record(record)
            self.assertTrue(any(message in e for e in errors), (span, errors))

    def test_alignments_must_follow_the_rendering_in_order(self):
        record = example_records()[0]  # John 1:1
        toks = record["source"]["tokens"]
        text = record["renderings"]["en"]["B"]
        word = text.split()[0]
        record["alignments"] = [{"tokens": toks[:1], "language": "en", "level": "B", "target_span": word}]
        self.assertEqual(validate.validate_record(record), [])
        record["alignments"].append({"tokens": toks[:1], "language": "en", "level": "B", "target_span": word})
        errors = validate.validate_record(record)
        self.assertTrue(any("alignments[1]" in e and "after the previous" in e for e in errors), errors)

    def _record(self, rid):
        path = EXAMPLE.parents[1] / "PHP" / "PHP.4.1-9.json"
        for r in example_records() + json.loads(path.read_text(encoding="utf-8"))["records"]:
            if r["id"] == rid:
                return r

    def test_key_term_must_keep_its_english_word(self):
        record = self._record("JHN.1.17.s1")
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["R"] = record["renderings"]["en"]["R"].replace("Grace", "Kindness")
        errors = validate.validate_record(record)
        self.assertTrue(any("renderings.en.R: key term 'grace'" in e for e in errors), errors)

    def test_a_decision_on_the_word_explains_an_exception(self):
        record = self._record("JHN.1.17.s1")
        record["renderings"]["en"]["R"] = record["renderings"]["en"]["R"].replace("Grace", "Kindness")
        grace = next(t for t in validate.macula_greek.load_tokens("JHN.1.17")
                     if t.strong == "5485")
        record["decisions"].append({
            "id": "r-en-9", "layer": "rendering", "language": "en", "levels": ["R"],
            "category": "word_choice", "tokens": [grace.id], "choice": "kindness",
            "alternatives": ["grace"], "reason": "Test.", "uncertain": False, "footnote": False})
        self.assertEqual(validate.validate_record(record), [])

    def test_gospel_is_good_news_at_readable_only(self):
        record = self._record("PHP.4.3.s1")
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["B"] = record["renderings"]["en"]["B"].replace("gospel", "good news")
        self.assertTrue(any("renderings.en.B: key term 'gospel'" in e
                            for e in validate.validate_record(record)))

    def test_key_term_lemmas_are_copied_from_the_data(self):
        from owb.sources import macula_hebrew
        sources = {"grc": (validate.macula_greek.forms(), validate.macula_greek._all_tokens()),
                   "hbo": (macula_hebrew.forms(), macula_hebrew._all())}
        for (language, strong), term in validate.KEY_TERMS.items():
            forms, words = sources[language]
            self.assertIn(term["lemma"], forms, strong)
            lemmas = {t.lemma for v in words.values() for t in v if t.strong == strong}
            self.assertIn(term["lemma"], lemmas, strong)

    def _content_record(self, path, rid):
        path = EXAMPLE.parents[1] / path
        return next(r for r in json.loads(path.read_text(encoding="utf-8"))["records"] if r["id"] == rid)

    def test_old_testament_key_term_keeps_its_english_by_level(self):
        # Ruth 1:8, chesed: "faithful love" at Balanced in the historical books.
        record = self._content_record("RUT/RUT.1.json", "RUT.1.8.s1")
        hesed = {t.id for t in validate.macula_hebrew.tokens_for_refs(["RUT.1.8"]).values()
                 if t.strong == "2617"}
        record["decisions"] = [d for d in record["decisions"] if not hesed & set(d["tokens"])]
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["B"] = record["renderings"]["en"]["B"].replace("faithful love", "kindness")
        self.assertTrue(any("renderings.en.B: key term 'loyal love (hesed)'" in e
                            for e in validate.validate_record(record)))

    def test_a_term_settled_by_sense_is_not_checked(self):
        nephesh = validate.KEY_TERMS[("hbo", "5315")]
        self.assertFalse(validate.is_checked(nephesh))
        self.assertTrue(validate.is_checked(validate.KEY_TERMS[("hbo", "2617")]))
        record = self._content_record("GEN/GEN.2.4-25.json", "GEN.2.7.s1")
        for level in "LBR":
            record["renderings"]["en"][level] = re.sub(r"\b(being|soul|life|creature)\b", "thing",
                                                       record["renderings"]["en"][level])
        self.assertFalse(any("nephesh" in e for e in validate.validate_record(record)))

    def test_a_pending_key_term_record_is_skipped(self):
        # Psalm 46:5 once waited in a patch file, listed under the term's
        # `pending`; the fix is applied, so the record is checked again.
        term = validate.KEY_TERMS[("hbo", "6918")]
        self.assertNotIn("PSA.46.5.s1", term.get("pending", ()))
        record = self._content_record("PSA/PSA.46.json", "PSA.46.5.s1")
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["B"] = record["renderings"]["en"]["B"].replace("holy", "sacred")
        # The word links on the old wording no longer fit; this is about the term.
        record["alignments"] = [a for a in record.get("alignments", [])
                                if (a["language"], a["level"]) != ("en", "B")]
        self.assertTrue(any("key term 'holy (qadosh)'" in e for e in validate.validate_record(record)))
        term.setdefault("pending", []).append("PSA.46.5.s1")
        try:
            self.assertEqual(validate.validate_record(record), [])
        finally:
            term["pending"].remove("PSA.46.5.s1")
            if not term["pending"]:
                del term["pending"]

    def test_key_terms_are_matched_by_language(self):
        # Hebrew Strong's 4100 ("what", Genesis 2:19) is not Greek 4100 ("believe").
        path = EXAMPLE.parents[1] / "GEN" / "GEN.2.4-25.json"
        self.assertEqual(validate.validate_file(path), [])
        record = next(r for r in json.loads(path.read_text(encoding="utf-8"))["records"]
                      if r["id"] == "GEN.2.5.s1")
        record["renderings"]["en"]["R"] = re.sub(r"\{\{divine_name:[^}]*\}\}", "God",
                                                 record["renderings"]["en"]["R"])
        self.assertTrue(any("key term 'the divine name (YHWH)'" in e
                            for e in validate.validate_record(record)))

    def test_plural_you_is_spanish_only(self):
        path = EXAMPLE.parents[1] / "PHP" / "PHP.4.1-9.json"
        for record in json.loads(path.read_text(encoding="utf-8"))["records"]:
            self.assertNotIn("plural_you", json.dumps(record["renderings"]["en"]))
        self.assertEqual(validate.validate_file(path), [])

    def test_plural_you_outside_spanish_fails(self):
        record = example_records()[0]
        record["renderings"]["en"]["R"] += " {{plural_you:you all|you}}"
        self.assertIn("renderings.en.R: plural_you is not a setting in this language",
                      validate.validate_record(record))

    def test_god_term_is_chinese_only(self):
        # The word for God, 神 or 上帝, is a Chinese reader setting; the
        # English stands in for the rest of the Chinese text here.
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["zh"] = {level: text + " {{god_term:神|上帝}}的话"
                                      for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["en"]["R"] += " {{god_term:God|the Lord}}"
        self.assertIn("renderings.en.R: god_term is not a setting in this language",
                      validate.validate_record(record))

    def test_tagalog_spans_hold_the_case_marker(self):
        # Tagalog marks a title (ang, ng, sa) and a name (si, ni, kay) with
        # different particles, so the marker, and a following linker, go
        # inside the span (docs/tagalog-style.md, section 4).
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["tl"] = {
            level: text + " Ito ang salita {{divine_name:ng PANGINOON|ni Yahweh}};"
                          " {{divine_name:ang PANGINOONG|si Yahweh na}} Diyos;"
                          " sa {{deity_pronoun:kaniyang|Kaniyang}} pangalan."
            for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])

    def test_chinese_deity_pronouns_take_their_reverent_forms(self):
        # Chinese has no capitals: 他 / 祂 and 你 / 祢 are its pairs, and
        # only in Chinese; any other pair is still a change of wording.
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["zh"] = {level: text + " {{deity_pronoun:他|祂}} {{deity_pronoun:你|祢}}"
                                      for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["zh"]["B"] += " {{deity_pronoun:他|你}}"
        self.assertTrue(any(e.startswith("renderings.zh.B: deity_pronoun alternative")
                            for e in validate.validate_record(record)))
        del record["renderings"]["zh"]
        record["renderings"]["en"]["B"] += " {{deity_pronoun:他|祂}}"
        self.assertTrue(any(e.startswith("renderings.en.B: deity_pronoun alternative must be the default capitalised")
                            for e in validate.validate_record(record)))

    def test_persian_letters_and_digits_are_persian(self):
        # The Arabic yeh and kaf, and Arabic-Indic digits, look like
        # Persian's own in many fonts; in Persian text they are refused.
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["fa"] = {level: text + " \u06cc\u06a9 \u06f3"
                                      for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["fa"]["B"] += " \u064a"
        record["renderings"]["fa"]["R"] += " \u0663"
        errors = validate.validate_record(record)
        self.assertTrue(any(e.startswith("renderings.fa.B: the Arabic") for e in errors), errors)
        self.assertTrue(any(e.startswith("renderings.fa.R: the Arabic") for e in errors), errors)
        # Another language may write them (an Arabic word quoted in English).
        del record["renderings"]["fa"]
        record["decisions"] = [d for d in record["decisions"] if d.get("language") != "fa"]
        record["renderings"]["en"]["B"] += " \u064a"
        self.assertEqual(validate.validate_record(record), [])

    def test_hausa_writes_its_hooked_letters_and_its_apostrophe(self):
        # Hausa's \u0253, \u0257, \u0199 and the apostrophe letter \u02bc are its
        # own; their look-alikes, and a quotation mark standing for the
        # apostrophe inside a word, are refused (docs/hausa-style.md, section 10).
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["ha"] = {
            level: text + " \u0253awa, \u0257an Isra\u02bcila, \u0199asa, \u02bcya\u02bcyan"
                          " {{deity_pronoun:sa|Sa}}; ya ce, 'Ku zo.'"
            for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["ha"]["L"] += " Isra'ila"
        record["renderings"]["ha"]["B"] += " \u0111aya"
        record["renderings"]["ha"]["R"] += " Isra\u2019ila"
        errors = validate.validate_record(record)
        for level in "LBR":
            self.assertTrue(any(e.startswith(f"renderings.ha.{level}: a look-alike") for e in errors), errors)

    def test_urdu_letters_and_digits_are_urdu(self):
        # Urdu's yeh, kaf, heh and digits, not the Arabic look-alikes an
        # Arabic keyboard or an old converter types.
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["ur"] = {level: text + " \u06cc\u06d2\u06a9\u06c1\u06be \u06f4"
                                      for level, text in record["renderings"]["en"].items()}
        self.assertEqual(validate.validate_record(record), [])
        record["renderings"]["ur"]["L"] += " \u0647"
        record["renderings"]["ur"]["B"] += " \u064a"
        record["renderings"]["ur"]["R"] += " \u0664"
        errors = validate.validate_record(record)
        for level in "LBR":
            self.assertTrue(any(e.startswith(f"renderings.ur.{level}: the Arabic") for e in errors), errors)

    def test_renderings_hold_no_direction_marks(self):
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["en"]["L"] += "\u200f"
        self.assertTrue(any(e.startswith("renderings.en.L: a direction mark")
                            for e in validate.validate_record(record)))

    def test_persian_is_not_named_but_the_persians_may_be(self):
        # A meaning decision may speak of the Persians (Esther, Daniel) but
        # not of Persian wording, by its own name or as Farsi.
        self.assertIsNone(validate.TARGET_LANGUAGE_NAMES.search("Cyrus the Persian; a Persian loanword"))
        self.assertIsNotNone(validate.TARGET_LANGUAGE_NAMES.search("Farsi says it otherwise"))
        self.assertIsNotNone(validate.TARGET_LANGUAGE_NAMES.search("\u0641\u0627\u0631\u0633\u06cc"))

    def test_indonesian_renderings_keep_the_record_id(self):
        # Indonesian's code is "id", which is also the name of a record's
        # and a decision's own field. (The English stands in for Indonesian
        # text here.)
        record = next(r for r in example_records() if r["id"] == "JHN.1.3.s1")
        record["renderings"]["id"] = copy.deepcopy(record["renderings"]["en"])
        decision = copy.deepcopy(next(d for d in record["decisions"] if d["layer"] == "rendering"))
        taken = {d["id"] for d in record["decisions"]}
        free = next(f"r-id-{n}" for n in range(1, 1000) if f"r-id-{n}" not in taken)
        decision.update({"id": free, "language": "id"})
        record["decisions"].append(decision)
        self.assertEqual(validate.validate_record(record), [])
        self.assertEqual(record["id"], "JHN.1.3.s1")

    def test_rendering_in_a_language_not_in_the_registry_fails(self):
        record = example_records()[0]
        record["renderings"]["de"] = copy.deepcopy(record["renderings"]["en"])
        self.assertIn("renderings: 'de' is not a language in data/languages.json",
                      validate.validate_record(record))


if __name__ == "__main__":
    unittest.main()
