"""Size budgets for the built site: fails when a page, a script or style or
the whole site grows past its limit, so growth like the old static search
index's (3 MB to 22 MB a language) is noticed when it happens.

    python3 scripts/build_site.py
    python3 scripts/check_budgets.py [site]

Prints each measure, its limit and the headroom left. Sizes over the network
are gzipped (what a reader downloads); the total is the files on disk. When
a budget fails for a good reason, raise its limit in BUDGETS and say why in
the pull request.
"""
import argparse
import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

KB = 1024
MB = 1024 * KB

# Limits, about 25% above the largest measured on 2026-10-12 (in brackets).
BUDGETS = {
    # The largest chapter page (/<book>/<chapter>/, in any language)
    # [127 KB, es/jhn/6; 165 KB on 2026-10-14 once John 6 had French, since
    # a page carries every language's renderings; 175 KB (jhn/6) with Vietnamese and
    # Korean too, though a page now carries only its own language's
    # rendering decisions; 231 KB (psa/119, the longest chapter, 176
    # verses) on 2026-10-17 once Psalms had all six languages].
    # Since 2026-10-19 a page is measured with its chapter's shared reader
    # data (chapter-data/), which every language's page loads; 262 KB
    # (ko/psa/119) on 2026-11-01 once the records, with every language's
    # decisions, moved there from the page; 294 KB (am/jhn/6) on 2026-11-09
    # once John had Japanese, the eleventh language; 410 KB (am/psa/119) on
    # 2026-11-12 once Psalms had Hindi, Russian, Ukrainian and Japanese.
    "chapter_page_gz": 470 * KB,
    # The largest script or style sheet (not counting the reader data
    # scripts, chapter-data/ and reader-<lang>.js) [21 KB, reader.js; 26 KB on
    # 2026-10-13 after the verse panel tools, poetry lines and account sync;
    # 33.1 KB on 2026-10-17 with personal verse notes; 39 KB on 2026-10-30
    # with the study tools, own plans and reading groups; 41.5 KB on
    # 2026-11-03 with setting presets; 47.7 KB on 2026-11-14 with memorizing
    # in the reader, links from notes to articles and speaker labels; 53.3 KB
    # on 2026-11-17 with Parallel's language pair tools, word links across
    # languages and their word card, furigana and the spoken word lit].
    # Not admin.js or admin.css, which only signed-in staff load.
    "js_css_asset_gz": 58 * KB,
    # The admin's largest script or style sheet (/admin/, staff only) [58
    # KB, admin.js, on 2026-11-22 with the review workspace, inbox paging
    # and undo; it was counted with the readers' scripts until then; 34 KB
    # on 2026-11-23 once the sections opened less often moved to
    # admin-<module>.js, loaded when first opened].
    "admin_asset_gz": 80 * KB,
    # Every file in the site [703 MB; 909 MB on 2026-10-14 with Numbers to
    # Ruth; 1,150 MB later that day with 1 Samuel to 2 Chronicles; 1,810 MB
    # with Vietnamese and Korean as site languages, each about 250 MB, since
    # every page is built in every language; less on 2026-10-15 once the
    # static search index (about 41 MB a language) was no longer built;
    # 2,264 MB on 2026-10-19 with 1 and 2 Samuel in six languages, until the
    # source words, interface text and book names were no longer copied into
    # every language's page (scripts/build_site.py chapter_shared,
    # reader_shared); 2,263 MB on 2026-10-23 with Portuguese and Amharic as
    # site languages, each about 210 MB; 1,541 MB on 2026-11-01 once the
    # sentence records came from chapter-data/ rather than every
    # language's page (each language then about 130 MB); 2,996 MB on
    # 2026-11-14 with Indonesian as the thirteenth site language and
    # footnotes in every reader language; 3,579 MB on 2026-11-19 with
    # Chinese (Simplified) as the fourteenth, its folder about 95 MB before
    # any Chinese text is drafted; +150 MB on 2026-11-20 for Arabic as the
    # fifteenth, its folder about as big as Chinese's before any Arabic text
    # is drafted, with room for its first books; +150 MB the same day for
    # Tagalog as the sixteenth, its folder about 95 MB before its first
    # books; +180 MB the same day for Persian as the seventeenth (CI measured 3,752 MB with Persian and
    # without Arabic, so its folder is about 175 MB before any Persian text);
    # +200 MB on 2026-11-21 for Punjabi (Gurmukhi) as the eighteenth, its folder
    # about as big as Hindi's before its first books, with room for Ruth;
    # +550 MB on 2026-11-21 for search pages in English (CI measured 4,868 MB):
    # a page for each word found five times or more, about 380 MB, and a
    # verse page for each verse with a footnoted meaning decision, about
    # 400 MB (build_site WORD_PAGE_MIN and verse_page_ids); 4,944 MB on
    # 2026-11-22 with forty Punjabi books and Tagalog Numbers to Nehemiah;
    # about 1,000 MB less once the header's dropdowns came from one
    # nav-<lang>.js instead of every page (build_site nav_script); +200 MB
    # on 2026-12-03 for Bengali as a reading language, about as big as
    # Punjabi's folder was before its first books, with room for the Gospels;
    # +180 MB the same day for Urdu, its folder about as big as Persian's
    # before its first books; +150 MB the same day for Hausa (Latin script),
    # its folder about as big as Tagalog's before its first books, with room
    # for the Gospels; +200 MB each the same day for German and Dutch,
    # registered together, as Bengali; +200 MB on 2026-12-05 for Thai, with
    # room for the Gospels; +320 MB on 2026-12-22 for the on-site SEO work:
    # 113 more named-passage pages in every language (about 190 MB), the
    # famous verses' and top chapters' level pages, book-group hubs, map
    # images and the readable-address stubs].
    # Grows with each book translated and each language added. Languages
    # added at the same time each add their own increment.
    "site_total": 6600 * MB,
    # Everything a first visit to John 3 in English downloads before a verse
    # is tapped: the page, each script and style sheet it names, the reader
    # data and the fonts it preloads (first_visit_gz). Not the fonts that
    # load later by what the page shows, nor images. About 1.8 MB with every
    # font on 2026-11-28, measured in a browser; 900 KB here leaves room
    # for now, and should come down towards 600 KB once a chapter's
    # decisions and words load on first tap.
    "first_visit_gz": 900 * KB,
}

# The page first_visit_gz measures: a long, much-read chapter.
FIRST_VISIT = "jhn/3/index.html"


def gzipped(path):
    return len(gzip.compress(path.read_bytes(), compresslevel=6, mtime=0))


def is_chapter_page(rel):
    """<book>/<chapter>/index.html, optionally under a language: /jhn/1/,
    /es/jhn/1/."""
    parts = rel.parts
    return (len(parts) >= 3 and parts[-1] == "index.html" and parts[-2].isdigit()
            and len(parts) <= 4)


def is_reader_data(rel):
    """A script of reader data, not code: chapter-data/<book>/<chapter>.js
    or reader-<lang>.js (scripts/build_site.py chapter_shared, reader_shared)."""
    return rel.parts[0] == "chapter-data" or (len(rel.parts) == 1 and rel.name.startswith("reader-"))


def is_admin(rel):
    """One of the admin's own scripts or style sheet (admin.js, admin-core.js,
    admin-review.js, ...), which only staff load."""
    return len(rel.parts) == 1 and (rel.stem == "admin" or rel.stem.startswith("admin-"))


CHAPTER_DATA = re.compile(rb'<script src="/(chapter-data/[^"?]+\.js)\?v=[0-9a-f]+"></script>')


def chapter_page_gz(site, path):
    """A chapter page's gzipped size with the chapter's reader data it loads:
    the shared records and the text of its own language (and any it falls
    back on). The language's interface data is shared by every chapter."""
    loaded = {rel.decode() for rel in CHAPTER_DATA.findall(path.read_bytes())}
    return gzipped(path) + sum(gzipped(site / rel) for rel in loaded if (site / rel).is_file())


LOCAL_ASSET = re.compile(rb'<(?:script[^>]*\ssrc|link[^>]*\shref)="(/[^"?#]+\.(?:js|css|woff2))(?:\?v=[0-9a-f]+)?"')


def first_visit_gz(site, path):
    """A page's gzipped size with every script, style sheet and preloaded
    font it names on our own site; fonts and other compressed files count
    as they are."""
    text = path.read_bytes()
    total = gzipped(path)
    for rel in dict.fromkeys(m.decode().lstrip("/") for m in LOCAL_ASSET.findall(text)):
        file = site / rel
        if file.is_file():
            total += file.stat().st_size if file.suffix == ".woff2" else gzipped(file)
    return total


def largest(paths, measure):
    best = (0, None)
    for path in paths:
        size = measure(path)
        if size > best[0]:
            best = (size, path)
    return best


def measure(site):
    """{budget name: (size, the file it is from or None)}, for the budgets
    in BUDGETS."""
    files = [p for p in site.rglob("*") if p.is_file()]
    found = {}
    if "chapter_page_gz" in BUDGETS:
        found["chapter_page_gz"] = largest(
            (p for p in files if is_chapter_page(p.relative_to(site))), lambda p: chapter_page_gz(site, p))
    if "js_css_asset_gz" in BUDGETS:
        found["js_css_asset_gz"] = largest(
            (p for p in files if p.suffix in (".js", ".css") and not is_reader_data(p.relative_to(site))
             and not is_admin(p.relative_to(site))), gzipped)
    if "admin_asset_gz" in BUDGETS:
        found["admin_asset_gz"] = largest(
            (p for p in files if p.suffix in (".js", ".css") and is_admin(p.relative_to(site))), gzipped)
    if "first_visit_gz" in BUDGETS and (site / FIRST_VISIT).is_file():
        found["first_visit_gz"] = (first_visit_gz(site, site / FIRST_VISIT), site / FIRST_VISIT)
    if "site_total" in BUDGETS:
        found["site_total"] = (sum(p.stat().st_size for p in files), None)
    return found


def human(n):
    return f"{n / MB:.1f} MB" if n >= MB else f"{n / KB:.0f} KB"


def check(site, out=None):
    """Prints the report to out (stdout); returns the names of the budgets
    that failed."""
    out = sys.stdout if out is None else out
    failed = []
    for name, (size, path) in measure(site).items():
        limit = BUDGETS[name]
        where = f"  ({path.relative_to(site)})" if path else ""
        if size > limit:
            failed.append(name)
            status = f"OVER by {human(size - limit)}"
        else:
            status = f"{100 * (limit - size) / limit:.0f}% headroom"
        print(f"{name:18} {human(size):>9} of {human(limit):>9}  {status}{where}", file=out)
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("site", nargs="?", type=Path, default=ROOT / "site",
                        help="the built site (default: site/)")
    args = parser.parse_args(argv)
    if not (args.site / "index.html").is_file():
        parser.error(f"{args.site} is not a built site; run scripts/build_site.py first")
    failed = check(args.site)
    if failed:
        print(f"\nOver budget: {', '.join(failed)}. Make it smaller, or raise the limit "
              "in scripts/check_budgets.py (BUDGETS) and say why.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
