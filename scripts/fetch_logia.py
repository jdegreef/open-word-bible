"""Refresh data/logia_coverage.json: which chapters and verses have
commentary on Logia (logia.faith), so the chapter and verse pages, and the
reader's verse panel, can link to what the church has said about them.

    python3 scripts/fetch_logia.py              from github.com/jdegreef/logia (a shallow clone)
    python3 scripts/fetch_logia.py PATH         from a Logia checkout at PATH

Logia is a separate site (github.com/jdegreef/logia, CC0) whose Bible text is
this translation, numbered as this translation numbers it. Its public API
(/api/v1/coverage.json, which this script used to read) was taken down in
December 2026, so the counts are worked out here from Logia's own library,
as its site works them out (Library.voices_on and coverage() in its
scripts/build_site.py):

- a chapter's "voices" are the works with an excerpt on any of its verses;
- a verse is listed where Logia gives it a page of its own (an excerpt that
  stays within the chapter covers it), with the number of works on it.

The snapshot is committed so the build never depends on Logia; run this
again when Logia adds a book.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "logia_coverage.json"
REPO = "https://github.com/jdegreef/logia"


def ref_parts(ref):
    book, chapter, verse = ref.split(".")
    return book, int(chapter), int(verse)


def excerpts(logia):
    """[(work, start, end)] for each excerpt Logia shows as commentary of its
    own: the ones library/folds.json folds into another (a heading, a Catena
    Father's name) or into the cross-references (a list of parallels) are
    left out, as Logia's fold_excerpts does."""
    rows = []
    for path in sorted((logia / "library" / "comments").glob("*/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows += [(data["work"], e["id"], e["start"], e["end"]) for e in data["entries"]]
    folds_path = logia / "library" / "folds.json"
    folds = json.loads(folds_path.read_text(encoding="utf-8"))["folds"] if folds_path.exists() else {}
    ids = {cid for _w, cid, _s, _e in rows}
    dropped = {cid for cid, f in folds.items()
               if f["kind"] == "refs" or (f["kind"] in ("heading", "speaker") and f.get("into") in ids)}
    return [(w, s, e) for w, cid, s, e in rows if cid not in dropped]


def coverage(rows):
    """{"JHN.3": {"voices": works on the chapter, "verses": {"16": works on the verse}}}."""
    works_on, pages = {}, set()
    spans = []
    for work, start, end in rows:
        book, sc, sv = ref_parts(start)
        _b, ec, ev = ref_parts(end)
        spans.append((work, book, (sc, sv), (ec, ev)))
        for ch in range(sc, ec + 1):
            works_on.setdefault((book, ch), set()).add(work)
        if sc == ec:
            pages.update((book, sc, v) for v in range(sv, ev + 1))
    by_chapter = {}
    for b, ch, v in pages:
        by_chapter.setdefault((b, ch), []).append(v)
    on_verse = {}
    for work, book, lo, hi in spans:
        for ch in range(lo[0], hi[0] + 1):
            for v in by_chapter.get((book, ch), ()):
                if lo <= (ch, v) <= hi:
                    on_verse.setdefault((book, ch, v), set()).add(work)
    out = {}
    for (book, ch), works in works_on.items():
        verses = {str(v): len(on_verse[(b, c, v)]) for b, c, v in sorted(pages) if (b, c) == (book, ch)}
        if verses:
            out[f"{book}.{ch}"] = {"voices": len(works), "verses": verses}
    return out


def main(argv):
    if argv:
        return write(Path(argv[0]))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", REPO, tmp], check=True)
        return write(Path(tmp))


def write(logia):
    commit = subprocess.run(["git", "-C", str(logia), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    data = coverage(excerpts(logia))
    keys = sorted(data)
    about = ("What Logia (logia.faith) holds on each chapter: written by scripts/fetch_logia.py from"
             f" {REPO}{' at ' + commit if commit else ''}; don't edit by hand.")
    text = json.dumps({"about": about, "chapters": {k: data[k] for k in keys}},
                      ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text + "\n", encoding="utf-8")
    verses = sum(len(v["verses"]) for v in data.values())
    books = len({k.split(".")[0] for k in data})
    print(f"{OUT.relative_to(ROOT)}: {books} books, {len(data)} chapters, {verses} verses")


if __name__ == "__main__":
    main(sys.argv[1:])
