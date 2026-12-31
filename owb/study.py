"""Study notes and book outlines (data/study/<BOOK>.json, in English) and
their translations into the reading languages (data/study/<lang>/<BOOK>.json).

A translation has the same shape as the English: an outline and, by chapter,
notes with the same verse spans in the same order. Each note, and the outline
as a whole, carries `source`, a digest of the English it was translated from,
as decision notes do (owb/notes.py). When the English changes, the digests
differ, the entry is stale, and the site shows the English for it (marked as
English) until it is translated again.

scripts/study_notes.py exports, imports and reports; docs/study-notes.md is
the workflow. tests/test_study.py runs check_file on every translation.
"""
import functools
import hashlib
import json
import re
from pathlib import Path

from owb import languages, refs

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "data" / "study"
# Notes name words by their sense, never in the original script.
ORIGINAL_SCRIPT = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u0590-\u05ff]")
# A chapter-and-verse number, the part of a reference every language keeps.
REFERENCE = re.compile(r"(?<!\d)\d+:\d+(?!\d)")


def _digest(value):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def note_digest(note):
    return _digest([note["title"], note["text"]])


def outline_digest(outline):
    return _digest(outline)


def _load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


@functools.lru_cache(maxsize=None)
def english(book):
    """A book's English study notes, or None."""
    return _load(STUDY / f"{book}.json")


@functools.lru_cache(maxsize=None)
def translation(book, lang):
    """A book's study notes in lang as stored, stale entries included, or None."""
    return _load(STUDY / lang / f"{book}.json")


def notes(book, chapter, lang):
    """A chapter's notes for a reader of lang, in verse order: {"start",
    "end", "title", "text"}, with "lang": "en" on one shown in English
    because its translation is out of date. [] when the chapter has none, or
    none of them is translated into lang."""
    data = english(book)
    base = data["notes"].get(str(chapter), []) if data else []
    if lang == "en":
        return base
    theirs = translation(book, lang) or {"notes": {}}
    current = {(n["start"], n["end"]): n for n in theirs["notes"].get(str(chapter), [])}
    out, any_current = [], False
    for n in base:
        t = current.get((n["start"], n["end"]))
        if t and t["source"] == note_digest(n):
            any_current = True
            out.append({k: t[k] for k in ("start", "end", "title", "text")})
        else:
            out.append({**n, "lang": "en"})
    return out if any_current else []


def outline(book, lang):
    """A book's outline for a reader of lang, or [] when it has none in lang
    or the translation is out of date."""
    data = english(book)
    base = (data or {}).get("outline") or []
    if lang == "en" or not base:
        return base
    theirs = (translation(book, lang) or {}).get("outline")
    return theirs["parts"] if theirs and theirs["source"] == outline_digest(base) else []


def flat(parts):
    """An outline's parts, each before its own parts."""
    for p in parts:
        yield p
        yield from flat(p.get("parts", []))


def check_text(value, where, errors):
    if not isinstance(value, str) or not value or value != value.strip():
        errors.append(f"{where}: empty, or has space around it")
        return
    if ORIGINAL_SCRIPT.search(value):
        errors.append(f"{where}: Greek or Hebrew script; name the sense instead")
    if "{{" in value:
        errors.append(f"{where}: notes have no reader settings")


def check_file(path):
    """Error strings for data/study/<lang>/<BOOK>.json (empty when valid)."""
    path = Path(path)
    lang, book = path.parent.name, path.stem
    where = f"data/study/{lang}/{book}.json"
    if lang not in languages.CODES or lang == "en" or book not in refs.BOOK_CODES:
        return [f"{where}: not data/study/<language>/<BOOK>.json for a reading language other than English"]
    base = english(book)
    if base is None:
        return [f"{where}: there is no English to translate"]
    data = json.loads(path.read_text(encoding="utf-8"))
    errors = []
    if data.get("status") != "ai_draft" and not data.get("reviewer"):
        errors.append(f"{where}: only a named reviewer changes the status")
    if data.get("language") != lang:
        errors.append(f"{where}: language should be {lang!r}")
    if data.get("outline"):
        theirs = data["outline"]
        for p in flat(theirs["parts"]):
            check_text(p["title"], f"{where} outline {p['start']}", errors)
        if theirs["source"] == outline_digest(base["outline"]):
            spans = [(p["start"], p["end"]) for p in flat(base["outline"])]
            if [(p["start"], p["end"]) for p in flat(theirs["parts"])] != spans:
                errors.append(f"{where}: the outline's parts are not the English's")
    for chapter, theirs in data["notes"].items():
        own = {(n["start"], n["end"]): n for n in base["notes"].get(chapter, [])}
        spans = [(n["start"], n["end"]) for n in theirs]
        if spans != sorted(set(spans)):
            errors.append(f"{where} {chapter}: notes out of order, or one twice")
        for n in theirs:
            at = f"{where} {chapter}:{n['start']}-{n['end']}"
            if set(n) != {"start", "end", "title", "text", "source"}:
                errors.append(f"{at}: fields should be start, end, title, text, source")
                continue
            check_text(n["title"], f"{at} title", errors)
            check_text(n["text"], f"{at} text", errors)
            source = own.get((n["start"], n["end"]))
            if source and n["source"] == note_digest(source):
                errors += [f"{at}: {e}" for e in reference_errors(source["text"], n["text"])]
    return errors


def reference_errors(source, text):
    """The references a translated note has lost or added."""
    want, got = sorted(REFERENCE.findall(source)), sorted(REFERENCE.findall(text))
    if want == got:
        return []
    return [f"references differ from the English: {', '.join(want) or 'none'} there, {', '.join(got) or 'none'} here"]
