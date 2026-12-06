"""Validate sentence records (stdlib only).

Checks the rules in schema/sentence-record.schema.json that matter most, plus
what a schema cannot: every token id exists in the MACULA data for the
record's verses, generated source text matches the data, every Greek or
Hebrew word anywhere else in the record is a form or lemma copied from the
source data, a Greek record holds one whole source sentence and a Hebrew
record whole verses, meaning
decisions carry no wording for one language (no wording category, setting
span or target-language name), and every {{setting:...}} span names a known
setting and is well formed, and key terms (data/key_terms.json) keep their
settled English word at every level, and poetic line markers (\\q) sit only
between a verse's words in renderings (markup.line_errors).

Usage: python3 -m owb.validate content/en/JHN/JHN.1.1-2.json [...]

A translation of notes or cards (data/notes/<lang>/<BOOK>.json,
data/cards/<lang>/<kind>.json) given here is checked by owb.notes instead.
"""
import json
import re
import sys
from pathlib import Path

from owb import languages, markup, refs
from owb.sources import macula_greek, macula_hebrew

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "schema" /
                     "sentence-record.schema.json").read_text(encoding="utf-8"))
_DEFS = SCHEMA["$defs"]
_PROPS = SCHEMA["properties"]
STATUSES = _PROPS["status"]["enum"]
TEXT_IDS = _PROPS["source"]["properties"]["text_id"]["enum"]
SOURCE_LANGUAGES = _PROPS["source"]["properties"]["language"]["enum"]
LEVELS = _DEFS["level"]["enum"]
LAYERS = _DEFS["decision"]["properties"]["layer"]["enum"]
CATEGORIES = _DEFS["decision"]["properties"]["category"]["enum"]
MEANING_CATEGORIES = _DEFS["decision"]["then"]["properties"]["category"]["enum"]
# The edition each source language is translated from. Greek is the SBLGNT,
# except the few verses it does not print (macula_greek.text_id_for).
TEXT_ID_FOR = {"grc": macula_greek.TEXT_ID, "hbo": macula_hebrew.TEXT_ID, "arc": macula_hebrew.TEXT_ID}
RECORD_ID = re.compile(_PROPS["id"]["pattern"])
LANGUAGE = re.compile(_DEFS["language"]["pattern"])

# A meaning decision is shared by every language, so it must not name one of
# the languages the translation is made into (in English or in that language),
# nor Spanish by its other name or Portuguese, which may come next, nor
# Chinese without "(Simplified)", nor Persian as Farsi.
# Reading languages' English names that are also the names of a people and
# an ancient language a meaning decision may speak of (the Persian kings of
# Ezra and Esther, an Arabic cognate of a rare Hebrew word): they are not
# taken as naming a reading language. The native names still are.
HISTORICAL_NAMES = {"Arabic", "Persian"}
TARGET_LANGUAGE_NAMES = re.compile(r"(?<!\w)(" + "|".join(map(re.escape,
    [n for lang in languages.READING.values() for n in dict.fromkeys([lang["name"], lang["native"]])
     if n not in HISTORICAL_NAMES]
    + ["castellano", "Portuguese", "portugu\u00eas", "Chinese", "Farsi"])) + r")(?!\w)", re.IGNORECASE)
# Reader settings only some languages have ({{plural_you:...}} is Spanish).
LANGUAGE_SETTINGS = {name for lang in languages.READING.values() for name in lang.get("settings", {})}
# A deity_pronoun span capitalises the pronoun ({{deity_pronoun:he|He}}).
# Chinese has no capitals; its reverent forms take the radical 礻 instead:
# 他 / 祂 ("he") and 你 / 祢 ("you"), these pairs only (docs/chinese-style.md).
DEITY_PRONOUN_PAIRS = {"zh": {("他", "祂"), ("你", "祢")}}
# Persian has its own yeh, kaf and digits (ی ک ۰-۹); the Arabic ones look
# the same in many fonts but are other letters to search, sorting and a
# screen reader (docs/persian-style.md section 7).
# Urdu likewise has its own yeh, kaf, heh and teh marbuta (\u06cc \u06d2 \u06a9
# \u06c1 \u06be \u06c3) and shares Persian's digits (docs/urdu-style.md
# section 7).
FOREIGN_CHARACTERS = {"fa": (re.compile("[\u064a\u0643\u0660-\u0669]"),
                             "the Arabic \u064a, \u0643 or Arabic-Indic digits; Persian writes "
                             "\u06cc, \u06a9 and \u06f0-\u06f9"),
                      # Hausa's hooked letters have look-alikes (\u0111, \u0183, \u0137), and
                      # its glottal stop is the letter \u02bc, never a quotation mark
                      # (Isra\u02bcila, \u02bcya\u02bcya); Niger's \u01b4 is written \u02bcy
                      # in Nigeria (docs/hausa-style.md section 10).
                      "ha": (re.compile("[\u0111\u0110\u0183\u0182\u018c\u018b\u0137\u0136\u01b4\u01b3]"
                                        "|(?<=[^\\W\\d_])['\u2019](?=[^\\W\\d_])"),
                             "a look-alike of \u0253, \u0257 or \u0199, \u01b4, or ' or \u2019 inside a word; "
                             "Hausa writes \u0253 \u0257 \u0199 and the apostrophe \u02bc"),
                      "ur": (re.compile("[\u064a\u0649\u0643\u0647\u0629\u0660-\u0669]"),
                             "the Arabic \u064a, \u0649, \u0643, \u0647, \u0629 or Arabic-Indic digits; "
                             "Urdu writes \u06cc, \u06d2, \u06a9, \u06c1, \u06be, \u06c3 and \u06f0-\u06f9")}
# Text is stored in logical order in every language and the site sets its
# direction, so a rendering holds no direction marks or embeddings.
DIRECTION_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

# Keyed by (source language, Strong's number): Greek and Hebrew Strong's
# numbers overlap (4100 is "believe" in Greek and "what" in Hebrew).
KEY_TERMS = {(t.get("language", "grc"), t["strong"]): t for t in json.loads(
    (Path(__file__).resolve().parents[1] / "data" / "key_terms.json")
    .read_text(encoding="utf-8"))["terms"]}


PLACEHOLDER = re.compile(r"@[A-Za-z]+@")


def token_language(token_id):
    """grc for a MACULA Greek id (n...), hbo for a MACULA Hebrew one (o...)."""
    return "hbo" if token_id.startswith("o") else "grc"

# Runs of Greek or Hebrew letters and their marks. Punctuation (ano teleia,
# maqaf, sof pasuq, elision marks) ends a word.
_SCRIPTS = {
    "Greek": (re.compile("[\u0300-\u036f\u0370-\u0373\u0376-\u037d"
                         "\u0386\u0388-\u03ff\u1f00-\u1fff]+"),
              macula_greek.forms),
    "Hebrew": (re.compile("[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5"
                          "\u05c7\u05d0-\u05f2\ufb1d-\ufb4f]+"),
               macula_hebrew.forms),
}


def _fields(obj, schema_obj, where, errors):
    """Check required and unknown keys of obj against a schema object."""
    if not isinstance(obj, dict):
        errors.append(f"{where}: must be an object")
        return False
    for key in schema_obj["required"]:
        if key not in obj:
            errors.append(f"{where}: missing {key!r}")
    for key in obj:
        if key not in schema_obj["properties"]:
            errors.append(f"{where}: unknown field {key!r}")
    return True


def _check_markup(text, where, errors, lang=None):
    if not isinstance(text, str):
        errors.append(f"{where}: must be a string")
        return
    if markup.stray_braces(text):
        errors.append(f"{where}: malformed {{{{...}}}} span")
    for span in markup.spans(text):
        if span.setting not in markup.SETTINGS:
            errors.append(f"{where}: unknown setting {span.setting!r}")
        options = span.options
        if len(options) < 2 or not all(o.strip() for o in options):
            errors.append(f"{where}: {span.setting} span needs a default and at least one "
                          "non-empty alternative")
        elif len(set(options)) != len(options):
            errors.append(f"{where}: {span.setting} span repeats an option")
        elif any(o != o.strip() for o in options):
            errors.append(f"{where}: {span.setting} span option has spaces at its edge")
        elif span.setting == "deity_pronoun" and any(
                o != options[0][:1].upper() + options[0][1:] for o in options[1:]) and (
                tuple(options) not in DEITY_PRONOUN_PAIRS.get(lang, ())):
            # The setting only capitalises the pronoun (or, in Chinese, gives
            # it its reverent form); any other change of wording would be a
            # decision, not a setting.
            errors.append(f"{where}: deity_pronoun alternative must be the default "
                          "capitalised"
                          + (" or its reverent form (他|祂, 你|祢)" if lang in DEITY_PRONOUN_PAIRS else ""))


def _strings(obj, where):
    """Yield (where, string) for every string inside obj."""
    if isinstance(obj, str):
        yield where, obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield from _strings(value, f"{where}.{key}" if where else key)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from _strings(value, f"{where}[{i}]")


def check_original_language(record, errors):
    """Every Greek or Hebrew word outside source must be copied from the
    source data: it must equal, code point for code point, a word form or
    lemma in MACULA. A word typed by hand usually differs in an accent,
    breathing or vowel point, or is not a real form at all."""
    for where, text in _strings({k: v for k, v in record.items() if k != "source"}, ""):
        for script, (pattern, forms) in _SCRIPTS.items():
            for word in pattern.findall(text):
                if word not in forms():
                    errors.append(f"{where}: {script} {word!r} is not a form or lemma "
                                  "in the source data; copy it from MACULA")


def key_term(token_id, strong):
    """The key term (data/key_terms.json) a source word is, or None."""
    return KEY_TERMS.get((token_language(token_id), strong))


def is_checked(term):
    """Whether owb.validate holds the English to a key term's words. A term
    whose English is settled by sense (nephesh, ruach, mishpat: soul, life
    or person; spirit, wind or breath) says "checked": false; its rule is in
    its note and a meaning decision says which sense a passage has."""
    return term.get("checked", True) is not False


def key_term_words(term, level):
    """The English words a key term may be rendered by at a level."""
    allowed = term["english"]
    return allowed.get(level, []) if isinstance(allowed, dict) else allowed


def key_term_pattern(words, flags=re.IGNORECASE):
    """A regex for any of a key term's English words (or their plural)."""
    return re.compile(r"\b(%s)s?\b" % "|".join(map(re.escape, words)), flags)


def explaining_decisions(record):
    """The decisions that may explain a key term rendered otherwise, by the
    token they are on: an English rendering decision (a different word), or
    a word_sense meaning decision (a different sense, such as
    "faithfulness" for faith). Other meaning decisions that happen to
    include the word do not count."""
    out = {}
    for d in record.get("decisions") or []:
        if isinstance(d, dict) and (d.get("language") == "en" or (
                d.get("layer") == "meaning" and d.get("category") == "word_sense")):
            for tid in d.get("tokens") or []:
                out.setdefault(tid, []).append(d)
    return out


def check_key_terms(record, tokens, errors):
    """Every English level of a record that contains a key term
    (data/key_terms.json) uses one of the term's settled English words,
    unless a decision on that word explains the exception
    (explaining_decisions)."""
    explained = explaining_decisions(record)
    english = (record.get("renderings") or {}).get("en")
    if not isinstance(english, dict):
        return
    for tok in tokens:
        term = key_term(tok.id, tok.strong)
        if (term is None or tok.id in explained or not is_checked(term)
                or record.get("id") in term.get("pending", ())):
            continue
        for level, text in sorted(english.items()):
            allowed = key_term_words(term, level)
            if isinstance(text, str) and not key_term_pattern(allowed).search(text):
                errors.append(f"renderings.en.{level}: key term {term['sense']!r} ({tok.id}) "
                              f"should be rendered {' or '.join(allowed)}; or add "
                              "a decision on that word explaining why not")


def check_sentence(tokens, decisions, errors):
    """A Greek record holds one source sentence: it ends where the SBLGNT
    ends a sentence (full stop, question mark or raised dot) and has no full
    stop or question mark inside. A meaning decision in the punctuation
    category exempts the record, since it reads the text's punctuation
    differently (as John 1:3 does with the last two words)."""
    if any(isinstance(d, dict) and d.get("layer") == "meaning"
           and d.get("category") == "punctuation" for d in decisions):
        return
    ends = macula_greek.FULL_STOPS + macula_greek.RAISED_DOT
    if not any(c in tokens[-1].after for c in ends):
        errors.append(f"source.tokens: the record ends mid-sentence at {tokens[-1].id}; "
                      "extend it to the end of the sentence, or add a punctuation "
                      "meaning decision")
    for tok in tokens[:-1]:
        if any(c in tok.after for c in macula_greek.FULL_STOPS):
            errors.append(f"source.tokens: a sentence ends at {tok.id}; split the record "
                          "there, or add a punctuation meaning decision")


def check_hebrew_verses(tokens, known_tokens, decisions, errors):
    """A Hebrew record holds whole verses, in order: the WLC marks no
    sentence boundary inside a verse, only the end of one. A punctuation
    meaning decision exempts the record, as it does for Greek."""
    if any(isinstance(d, dict) and d.get("layer") == "meaning"
           and d.get("category") == "punctuation" for d in decisions):
        return
    ids = [t.id for t in tokens]
    verses = {macula_hebrew.verse_of(i) for i in ids}
    expected = sorted(tid for tid, t in known_tokens.items()
                      if macula_hebrew.verse_of(tid) in verses and macula_hebrew.written(t))
    if ids != expected:
        errors.append("source.tokens: a Hebrew record holds every word of its verses, in "
                      "order; add the missing words, or add a punctuation meaning decision")


def source_text(tokens):
    """The source text of a token list, rebuilt from the MACULA data."""
    if tokens and tokens[0].id.startswith("o"):   # MACULA Hebrew
        return macula_hebrew.text_of(tokens)
    return " ".join(t.text + t.after.rstrip() for t in tokens)


def validate_record(record, known_tokens=None, original_language=True):
    """Return a list of error strings (empty if the record is valid).

    known_tokens maps token id -> Token; by default it is loaded from MACULA
    for the record's refs. original_language=False skips the check of Greek
    and Hebrew quoted outside source, which needs the whole MACULA data.
    """
    errors = []
    if not _fields(record, SCHEMA, "record", errors):
        return errors
    rid = record.get("id", "?")
    if not (isinstance(rid, str) and RECORD_ID.fullmatch(rid)):
        errors.append(f"id: bad record id {rid!r}")

    verse_ids = record.get("refs") or []
    for vid in verse_ids:
        try:
            refs.parse(vid)
        except (ValueError, TypeError):
            errors.append(f"refs: bad verse id {vid!r}")
    if errors:
        return errors
    source = record["source"]
    hebrew = isinstance(source, dict) and source.get("language") in ("hbo", "arc")
    if known_tokens is None:
        known_tokens = (macula_hebrew if hebrew else macula_greek).tokens_for_refs(verse_ids)

    source_tokens = []
    if _fields(source, _PROPS["source"], "source", errors):
        if source.get("language") not in SOURCE_LANGUAGES:
            errors.append(f"source.language: {source.get('language')!r} not allowed")
        if source.get("text_id") not in TEXT_IDS:
            errors.append(f"source.text_id: {source.get('text_id')!r} not allowed")
        elif source.get("text_id") != (macula_greek.text_id_for(verse_ids) if source.get("language") == "grc"
                                       else TEXT_ID_FOR.get(source.get("language"))):
            errors.append(f"source.text_id: {source.get('text_id')!r} is not the text "
                          f"for {source.get('language')!r}")
        source_tokens = source.get("tokens") or []
        if not source_tokens:
            errors.append("source.tokens: must not be empty")
        for tid in source_tokens:
            if tid not in known_tokens:
                errors.append(f"source.tokens: unknown token {tid!r} for {verse_ids}")
        if "text" in source and all(t in known_tokens for t in source_tokens):
            expected = source_text([known_tokens[t] for t in source_tokens])
            if source["text"] != expected:
                errors.append("source.text: does not match the source data "
                              "(regenerate it with scripts/build_skeleton.py)")
        if (source.get("language") == "grc" and source_tokens
                and all(t in known_tokens for t in source_tokens)):
            check_sentence([known_tokens[t] for t in source_tokens],
                           record.get("decisions") or [], errors)
        if (hebrew and source_tokens
                and all(t in known_tokens for t in source_tokens)):
            check_hebrew_verses([known_tokens[t] for t in source_tokens], known_tokens,
                                record.get("decisions") or [], errors)
        if source_tokens and all(t in known_tokens for t in source_tokens):
            check_key_terms(record, [known_tokens[t] for t in source_tokens], errors)
    in_source = set(source_tokens)

    def check_tokens(ids, where):
        if not isinstance(ids, list):
            errors.append(f"{where}: must be a list")
            return
        for tid in ids:
            if tid not in known_tokens:
                errors.append(f"{where}: unknown token {tid!r}")
            elif tid not in in_source:
                errors.append(f"{where}: token {tid!r} is not in source.tokens")

    # Every verse after the first is marked where it starts, in order.
    later_verses = [refs.parse(v).verse for v in verse_ids[1:]]

    def check_verses(text, where):
        if isinstance(text, str) and markup.verse_markers(text) != later_verses:
            errors.append(f"{where}: verse markers {markup.verse_markers(text)} "
                          f"should be {later_verses}")

    _check_markup(record.get("literal_gloss"), "literal_gloss", errors)
    check_verses(record.get("literal_gloss"), "literal_gloss")
    if isinstance(record.get("literal_gloss"), str) and "\\q" in record["literal_gloss"]:
        errors.append("literal_gloss: line markers (\\q) belong in renderings only")

    renderings = record.get("renderings")
    if not isinstance(renderings, dict) or not renderings:
        errors.append("renderings: must be a non-empty object")
        renderings = {}
    for lang, levels in renderings.items():
        if not LANGUAGE.fullmatch(lang):
            errors.append(f"renderings: bad language code {lang!r}")
        elif lang not in languages.READING:
            errors.append(f"renderings: {lang!r} is not a language in data/languages.json")
        if not isinstance(levels, dict) or set(levels) != set(LEVELS):
            errors.append(f"renderings.{lang}: must have exactly {LEVELS}")
            continue
        for level, text in levels.items():
            _check_markup(text, f"renderings.{lang}.{level}", errors, lang)
            check_verses(text, f"renderings.{lang}.{level}")
            used = {span.setting for span in markup.spans(text)} if isinstance(text, str) else set()
            own = languages.READING.get(lang, {}).get("settings", {})
            for setting in sorted(used & LANGUAGE_SETTINGS - set(own)):
                errors.append(f"renderings.{lang}.{level}: {setting} is not a setting in this language")
            if isinstance(text, str):
                for reason in markup.line_errors(text):
                    errors.append(f"renderings.{lang}.{level}: {reason}")
                if DIRECTION_MARKS.search(text):
                    errors.append(f"renderings.{lang}.{level}: a direction mark (U+200E, U+200F, "
                                  "U+202A-U+202E, U+2066-U+2069); the site sets direction")
                foreign, what = FOREIGN_CHARACTERS.get(lang, (None, None))
                if foreign and foreign.search(text):
                    errors.append(f"renderings.{lang}.{level}: {what}")

    by_rendering = {}
    for i, al in enumerate(record.get("alignments", [])):
        where = f"alignments[{i}]"
        if not _fields(al, _PROPS["alignments"]["items"], where, errors):
            continue
        check_tokens(al.get("tokens"), f"{where}.tokens")
        target = renderings.get(al.get("language"), {}).get(al.get("level"))
        if target is None:
            errors.append(f"{where}: no rendering for {al.get('language')}/{al.get('level')}")
        else:
            by_rendering.setdefault((al["language"], al["level"]), []).append((i, al["target_span"]))
    # Each rendering's spans in order, each found after the one before.
    for (lang, level), items in by_rendering.items():
        try:
            markup.alignment_ranges(renderings[lang][level], [t for _, t in items])
        except ValueError as e:
            n, _, reason = str(e).partition(": ")
            errors.append(f"alignments[{items[int(n)][0]}] ({lang}/{level}): {reason}")

    seen = set()
    for i, d in enumerate(record.get("decisions") or []):
        where = f"decisions[{i}]"
        if not _fields(d, _DEFS["decision"], where, errors):
            continue
        if d.get("id") in seen:
            errors.append(f"{where}: duplicate id {d.get('id')!r}")
        seen.add(d.get("id"))
        layer = d.get("layer")
        if layer not in LAYERS:
            errors.append(f"{where}.layer: {layer!r} not allowed")
        elif layer == "meaning":
            if d.get("language") is not None:
                errors.append(f"{where}: meaning decisions must have language null")
            if "levels" in d:
                errors.append(f"{where}: meaning decisions apply to every level; drop 'levels'")
            if d.get("category") in CATEGORIES and d.get("category") not in MEANING_CATEGORIES:
                errors.append(f"{where}.category: {d.get('category')!r} is about wording; "
                              "make it a rendering decision")
            for key, text in _strings({k: d.get(k) for k in ("choice", "alternatives", "reason")},
                                      where):
                if markup.spans(text):
                    errors.append(f"{key}: a reader setting is wording; move it to a "
                                  "rendering decision")
                m = TARGET_LANGUAGE_NAMES.search(text)
                if m:
                    errors.append(f"{key}: names {m[0]!r}; meaning decisions are shared by "
                                  "every language, so wording for one language belongs in "
                                  "its rendering decisions")
        else:
            if d.get("language") not in renderings:
                errors.append(f"{where}: rendering decisions need a language "
                              "that has renderings")
            levels = d.get("levels")
            if not levels or not isinstance(levels, list) or not set(levels) <= set(LEVELS):
                errors.append(f"{where}.levels: must be a non-empty subset of {LEVELS}")
        if d.get("category") not in CATEGORIES:
            errors.append(f"{where}.category: {d.get('category')!r} not allowed")
        check_tokens(d.get("tokens"), f"{where}.tokens")
        _check_markup(d.get("choice"), f"{where}.choice", errors, d.get("language"))
        alternatives = d.get("alternatives")
        if not isinstance(alternatives, list):
            errors.append(f"{where}.alternatives: must be a list")
        else:
            for alt in alternatives:
                _check_markup(alt, f"{where}.alternatives", errors, d.get("language"))
        if not (isinstance(d.get("reason"), str) and d.get("reason").strip()):
            errors.append(f"{where}.reason: must be a non-empty string")
        for flag in ("uncertain", "footnote"):
            if not isinstance(d.get(flag), bool):
                errors.append(f"{where}.{flag}: must be true or false")

    # A drafting placeholder such as @He@ or @CB@ that was never filled in.
    for where, text in _strings({k: v for k, v in record.items() if k != "source"}, ""):
        for m in PLACEHOLDER.findall(text):
            errors.append(f"{where}: placeholder {m!r} left in the text")

    if original_language:
        check_original_language(record, errors)

    if record.get("status") not in STATUSES:
        errors.append(f"status: {record.get('status')!r} not allowed")
    return errors


def validate_file(path):
    """Validate a content file {"records": [...]}; return error strings."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list) or not records:
        return [f"{path}: expected {{\"records\": [...]}} with at least one record"]
    errors, ids = [], set()
    for record in records:
        rid = record.get("id", "?") if isinstance(record, dict) else "?"
        if rid in ids:
            errors.append(f"{path}: duplicate record id {rid!r}")
        ids.add(rid)
        errors += [f"{path}: {rid}: {e}" for e in validate_record(record)]
    return errors


def main(paths):
    from owb import notes  # translations of notes and cards (data/notes/, data/cards/)
    errors = [e for p in paths for e in (notes.check_file(p) if notes.is_translation_file(p)
                                         else validate_file(p))]
    for e in errors:
        print(e)
    print(f"{len(paths)} file(s), {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
