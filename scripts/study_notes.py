#!/usr/bin/env python3
"""Translate the study notes (data/study/) into a reading language.

    python3 scripts/study_notes.py export es JHN -o work.txt   # what is missing or stale
    python3 scripts/study_notes.py export es JHN --all -o work.txt
    python3 scripts/study_notes.py import es JHN work.txt
    python3 scripts/study_notes.py report [--lang es]

The worklist is plain text. "# source:" names the English it was written
from; import refuses a file whose English has changed since. Then come the
outline's parts, one per line, and the notes, each a line with its
reference and title and a line with its text:

    # source: 0123456789ab
    @outline
    1.1-1.18 Prologue: the Word became flesh
    @notes
    1:1-2 In the beginning
    John opens with the first words of Genesis. ...

Replace the titles and texts with the translation and leave the references
as they are. Import writes what the file has into data/study/<lang>/<BOOK>.json,
beside what is there already, and refuses a note with a missing or added
verse reference. docs/study-notes.md has the rules.
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from owb import languages, refs, study  # noqa: E402

PART = re.compile(r"(\d+\.\d+)-(\d+\.\d+) (.+)")
NOTE = re.compile(r"(\d+):(\d+)-(\d+) (.+)")
DESCRIPTION = (
    "The study notes on this book (data/study/<BOOK>.json) in this language, with the same verse spans. "
    "\"source\" is a digest of the English each was translated from (owb/study.py); when the English changes "
    "the entry is stale and the site shows the English until it is translated again. AI draft until a named "
    "reviewer approves them. See docs/study-notes.md.")


def book_digest(book):
    data = study.english(book)
    return study._digest([data["outline"], data["notes"]])


def export(lang, book, everything=False):
    data = study.english(book)
    lines = [f"# source: {book_digest(book)}"]
    if data["outline"] and (everything or not study.outline(book, lang)):
        lines.append("@outline")
        lines += [f"{p['start']}-{p['end']} {p['title']}" for p in study.flat(data["outline"])]
    lines.append("@notes")
    for chapter, english in data["notes"].items():
        shown = {(n["start"], n["end"]): n for n in study.notes(book, chapter, lang)}
        for n in english:
            got = shown.get((n["start"], n["end"]))
            if everything or got is None or got.get("lang") == "en":
                lines += [f"{chapter}:{n['start']}-{n['end']} {n['title']}", n["text"], ""]
    return "\n".join(lines).rstrip() + "\n"


def parse(text):
    """(source digest, {(start, end): title} of the outline,
    {(chapter, start, end): (title, text)})."""
    digest, outline, notes, section, head = None, {}, {}, None, None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line.startswith("# source:"):
            digest = line.split(":", 1)[1].strip()
        elif line in ("@outline", "@notes"):
            section = line
        elif section == "@outline" and (m := PART.fullmatch(line)):
            outline[m[1], m[2]] = m[3]
        elif section == "@notes" and head is None and (m := NOTE.fullmatch(line)):
            head = (m[1], int(m[2]), int(m[3])), m[4]
        elif section == "@notes" and head is not None:
            if head[0] in notes:
                raise ValueError(f"line {number}: {head[0]} is there twice")
            notes[head[0]] = head[1], line
            head = None
        else:
            raise ValueError(f"line {number}: expected a reference and a title: {line[:60]}")
    if head:
        raise ValueError(f"{head[0]} has no text")
    return digest, outline, notes


def build(lang, book, text):
    """The translation file's data, from the worklist and what is there
    already, and the errors found."""
    digest, outline, notes = parse(text)
    errors = []
    if digest != book_digest(book):
        return None, [f"the English has changed since this was exported (source {digest}); export again"]
    english = study.english(book)
    old = study.translation(book, lang) or {"outline": None, "notes": {}}
    data = {"description": DESCRIPTION, "status": "ai_draft", "reviewer": "", "language": lang,
            "updated": datetime.date.today().isoformat(), "outline": old["outline"], "notes": {}}
    if outline:
        def translated(parts):
            out = []
            for p in parts:
                title = outline.pop((p["start"], p["end"]), None)
                if title is None:
                    errors.append(f"outline: {p['start']}-{p['end']} is missing")
                q = {"start": p["start"], "end": p["end"], "title": title or ""}
                if p.get("parts"):
                    q["parts"] = translated(p["parts"])
                out.append(q)
            return out
        data["outline"] = {"source": study.outline_digest(english["outline"]), "parts": translated(english["outline"])}
        errors += [f"outline: no part {s}-{e} in the English" for s, e in outline]
    for chapter, base in english["notes"].items():
        kept = {(n["start"], n["end"]): n for n in old["notes"].get(chapter, [])}
        out = []
        for n in base:
            key = (n["start"], n["end"])
            got = notes.pop((chapter, *key), None)
            if got:
                errors += [f"{chapter}:{key[0]}-{key[1]}: {e}" for e in study.reference_errors(n["text"], got[1])]
                if got == (n["title"], n["text"]):
                    errors.append(f"{chapter}:{key[0]}-{key[1]}: still in English")
                out.append({"start": key[0], "end": key[1], "title": got[0], "text": got[1],
                            "source": study.note_digest(n)})
            elif key in kept:
                out.append(kept[key])
        if out:
            data["notes"][chapter] = out
    errors += [f"no note {c}:{s}-{e} in the English" for c, s, e in notes]
    return data, errors


def report(only=None):
    books = sorted((p.stem for p in study.STUDY.glob("*.json")), key=refs.BOOK_CODES.index)
    total = sum(len(ns) for b in books for ns in study.english(b)["notes"].values())
    print(f"English: {total} notes in {len(books)} books")
    for lang in languages.CODES:
        if lang == "en" or (only and lang != only):
            continue
        done, full = 0, []
        stale = 0
        for b in books:
            english, theirs = study.english(b), study.translation(b, lang)
            current = 0
            for c in english["notes"]:
                current += sum(n.get("lang") != "en" for n in study.notes(b, c, lang))
            stored = sum(len(ns) for ns in theirs["notes"].values()) if theirs else 0
            stale += stored - current
            done += current
            if current == sum(len(ns) for ns in english["notes"].values()):
                full.append(b)
        print(f"{lang}: {done}/{total} notes, {len(full)}/{len(books)} books complete"
              + (f", {stale} stale" if stale else "") + (f" ({' '.join(full)})" if full else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("export", "import"):
        s = sub.add_parser(name)
        s.add_argument("lang", choices=[c for c in languages.CODES if c != "en"])
        s.add_argument("book", choices=sorted(q.stem for q in study.STUDY.glob("*.json")))
        if name == "export":
            s.add_argument("--all", action="store_true", help="translated notes too")
            s.add_argument("-o", "--output", type=Path)
        else:
            s.add_argument("file", type=Path)
    sub.add_parser("report").add_argument("--lang")
    a = p.parse_args()
    if a.command == "report":
        report(a.lang)
    elif a.command == "export":
        text = export(a.lang, a.book, a.all)
        if a.output:
            a.output.write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    else:
        try:
            data, errors = build(a.lang, a.book, a.file.read_text(encoding="utf-8"))
        except ValueError as e:
            data, errors = None, [str(e)]
        if errors:
            sys.exit("\n".join(errors))
        path = study.STUDY / a.lang / f"{a.book}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        study.translation.cache_clear()
        problems = study.check_file(path)
        if problems:
            sys.exit("\n".join(problems))
        print(f"{path.relative_to(ROOT)}: {sum(len(n) for n in data['notes'].values())} notes")


if __name__ == "__main__":
    main()
