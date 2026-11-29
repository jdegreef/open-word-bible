"""The translation as a file other software can read: one language at one
level, verse by verse, as USFM (a zip of one file per book, which most
Bible software and importers read) or JSON.

The text is our wording with the reader settings chosen (each span at the
option asked for, else its default), poetry line breaks read as spaces and
verse markers split out, so each verse is plain text. A verse not yet
translated is left out, never filled from another Bible; the manifest lists
which.

Most Bibles and importers number verses as English Bibles do, not as the
Hebrew (and, in five places, the SBLGNT) does, so numbering="english" (the default) moves each
verse to its English number (owb/versification.py); numbering="source" keeps
ours. A
psalm title, which English Bibles print unnumbered, becomes the chapter's
title (USFM \\d); a Hebrew verse that holds two English ones (PSA.13.6 is
Psalm 13:5-6) becomes a verse bridge (\\v 5-6). Given the verses that open
a paragraph (the site's, from the source text's own marks), a USFM chapter
starts a new paragraph (\\p) at each, and a JSON verse says "paragraph".
Given where Jesus speaks (owb/words_of_jesus.py), USFM marks his words
(\\wj ... \\wj*, closed and reopened at a verse boundary) and a JSON verse
lists them as "wj": [[start, end], ...] in its text.

Only our translation is exported: no Greek or Hebrew, no word data.

build() takes records in the content/ file format, of which it reads only
"refs", "renderings" and "status", so the admin (from the database,
backend/staff/export.py) and scripts (from content/) make the same file.
"""
import html
import io
import json
import zipfile
from pathlib import Path

from owb import languages, markup, refs, versification

BOOKS = json.loads((Path(__file__).resolve().parents[1] / "data" / "books.json")
                   .read_text(encoding="utf-8"))["books"]

LEVELS = {"L": "Literal", "B": "Balanced", "R": "Readable"}
FORMATS = ("usfm", "json", "osis", "epub")
NUMBERINGS = ("english", "source")

# The settings every language has, with the English labels of their options
# (the reader's own, web/reader.js); a language's own settings and labels are
# in data/languages.json.
SETTING_LABELS = {
    "gender": ["Inclusive", "Traditional"],
    "christos": ["Christ", "Messiah"],
    "divine_name": ["LORD", "Yahweh"],
    "deity_pronoun": ["he", "He"],
    "units": ["Modern", "Original"],
}

LICENCE = "CC0 1.0 Universal (public domain dedication)"
LICENCE_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
SITE = "https://openwordbible.org"
DRAFT_NOTE = ("Every sentence is an AI-assisted draft until a named reviewer approves it; "
              "\"status\" counts the sentences in this file by review state.")

# Zip entries carry this date, so the same text makes the same bytes.
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def settings_for(lang):
    """{setting: [option labels]} for the settings lang's text can hold."""
    return {**SETTING_LABELS, **languages.settings(lang)}


# Stand-ins for the start and end of Jesus's words while a rendering is
# rendered and split into verses; no rendering holds them.
WJ_OPEN, WJ_CLOSE = "\x02", "\x03"


def mark_words_of_jesus(text, ranges):
    """text with WJ_OPEN/WJ_CLOSE around each of ranges ([[start, end], ...],
    where Jesus speaks: owb/words_of_jesus.py). Quotation marks never sit
    inside a {{setting:...}} span, so neither do the stand-ins."""
    for start, end in sorted(ranges, reverse=True):
        text = text[:start] + WJ_OPEN + text[start:end] + WJ_CLOSE + text[end:]
    return text


def wj_runs(text):
    """(text without stand-ins, [[start, end], ...]) for one verse. A run
    the verse opens without closing (or closes without opening) runs to its
    end (or from its start)."""
    plain_text, runs, start = "", [], None
    first = next((c for c in text if c in (WJ_OPEN, WJ_CLOSE)), None)
    if first == WJ_CLOSE:
        start = 0
    for c in text:
        if c == WJ_OPEN:
            start = len(plain_text)
        elif c == WJ_CLOSE:
            if start is not None and len(plain_text) > start:
                runs.append([start, len(plain_text)])
            start = None
        else:
            plain_text += c
    if start is not None and len(plain_text) > start:
        runs.append([start, len(plain_text)])
    return plain_text, runs


def usfm_text(text):
    """One verse's text for USFM, its words of Jesus marked \\wj ... \\wj*."""
    plain_text, runs = wj_runs(text)
    for start, end in reversed(runs):
        # Keep the marker off the spaces at either end of a run.
        while end > start and plain_text[end - 1] == " ":
            end -= 1
        while start < end and plain_text[start] == " ":
            start += 1
        plain_text = plain_text[:start] + "\\wj " + plain_text[start:end] + "\\wj*" + plain_text[end:]
    return plain_text


def record_verses(r):
    """{verse id: {lang: {level: text}}} for one record, split at its verse
    markers. A record's markers follow its refs in order."""
    out = {}
    for lang, levels in r["renderings"].items():
        for level, text in levels.items():
            parts = markup.split_verses(text)
            if len(parts) != len(r["refs"]):
                continue
            for vid, (_, part) in zip(r["refs"], parts):
                out.setdefault(vid, {}).setdefault(lang, {})[level] = part.strip()
    return out


def plain(text, settings=None):
    """One verse's text as plain text: settings chosen, lines run together."""
    return " ".join(markup.flat(markup.render(text, settings)).split())


def verse_texts(records, lang, level, settings=None, words_of_jesus=None):
    """{verse id: plain text}, our numbering, in Bible order. Two sentences
    in one verse (Philippians 4:5) are joined in record order. With
    words_of_jesus ({record id: marking}), his words are between WJ_OPEN and
    WJ_CLOSE: where a record carries them already ("wj", as the site's
    loader adds them before it curls the quotes), those ranges; else
    found from the marking."""
    out = {}
    for r in records:
        text = r["renderings"].get(lang, {}).get(level)
        if words_of_jesus is not None and text is not None:
            ranges = r.get("wj", {}).get(lang, {}).get(level)
            if ranges is None and r.get("id") in words_of_jesus:
                from owb import words_of_jesus as wj
                ranges = wj.ranges(text, words_of_jesus[r["id"]])
            if ranges:
                r = {**r, "renderings": {lang: {level: mark_words_of_jesus(text, ranges)}}}
        for vid, langs in record_verses(r).items():
            text = langs.get(lang, {}).get(level)
            if text:
                text = plain(text, settings)
                out[vid] = f"{out[vid]} {text}" if vid in out else text
    return dict(sorted(out.items(), key=lambda kv: refs.parse(kv[0]).sort_key()))


def numbered(verses, numbering="english", paragraphs=frozenset()):
    """The verses as they are numbered in the file:
    ([{"book", "chapter", "verse", "to"?, "holds"?, "paragraph"?, "text"}],
    {(book, chapter): title}). With English numbering a verse goes to its
    English number; verses whose English numbers overlap are joined into
    one entry, a bridge ("to") when it covers several verses of a chapter,
    else numbered as its first and listing the verses it "holds"; a verse
    with no English number is a title. An entry whose first verse is in
    paragraphs (our verse ids) opens a paragraph."""
    entries, titles = [], {}
    for vid, text in verses.items():
        ref = refs.parse(vid)
        english = list(versification.to_english(ref)) if numbering == "english" else [ref]
        if not english:
            key = (ref.book, ref.chapter)
            text = wj_runs(text)[0]
            titles[key] = f"{titles[key]} {text}" if key in titles else text
            continue
        last = entries[-1] if entries else None
        if last and set(english) & set(last[0]):
            last[0] = sorted(set(last[0]) | set(english), key=refs.Ref.sort_key)
            last[1].append(text)
        else:
            entries.append([english, [text], vid in paragraphs])
    out = []
    for numbers, texts, opens in sorted(entries, key=lambda e: e[0][0].sort_key()):
        first, end = numbers[0], numbers[-1]
        entry = {"book": first.book, "chapter": first.chapter, "verse": first.verse, "text": " ".join(texts)}
        if opens:
            entry["paragraph"] = True
        if end.chapter != first.chapter:
            # A bridge can't cross chapters (Hebrew ISA.63.19 is English
            # Isaiah 63:19 and 64:1): the text goes under the first verse.
            entry["holds"] = [str(n) for n in numbers]
        elif end != first:
            entry["to"] = end.verse
        out.append(entry)
    return out, titles


def book_name(code, lang):
    return BOOKS[code].get(lang) or BOOKS[code]["en"]


def edition_code(lang, level):
    """"owb-en-b": how a file names its edition."""
    return f"owb-{lang}-{level.lower()}"


def usfm_book(code, lang, level, entries, titles):
    """One book as USFM 3."""
    name = book_name(code, lang)
    lines = [f"\\id {code} Open Word Bible, {languages.READING[lang]['name']}, {LEVELS[level]} (OWB-{level})",
             "\\usfm 3.0", "\\ide UTF-8", f"\\h {name}", f"\\toc1 {name}", f"\\toc2 {name}", f"\\mt1 {name}"]
    chapter = None
    for e in entries:
        if e["chapter"] != chapter:
            chapter = e["chapter"]
            lines.append(f"\\c {chapter}")
            if (code, chapter) in titles:
                lines.append(f"\\d {titles[code, chapter]}")
            lines.append("\\p")
        elif e.get("paragraph"):
            lines.append("\\p")
        number = f"{e['verse']}-{e['to']}" if "to" in e else str(e["verse"])
        lines.append(f"\\v {number} {usfm_text(e['text'])}")
    return "\n".join(lines) + "\n"


def json_books(lang, entries, titles):
    """[{"code", "name", "chapters": [{"chapter", "title"?, "verses": [...]}]}]"""
    books = []
    for e in entries:
        if not books or books[-1]["code"] != e["book"]:
            books.append({"code": e["book"], "name": book_name(e["book"], lang), "chapters": []})
        chapters = books[-1]["chapters"]
        if not chapters or chapters[-1]["chapter"] != e["chapter"]:
            chapter = {"chapter": e["chapter"]}
            if (e["book"], e["chapter"]) in titles:
                chapter["title"] = titles[e["book"], e["chapter"]]
            chapter["verses"] = []
            chapters.append(chapter)
        verse = {k: e[k] for k in ("verse", "to", "holds", "paragraph") if k in e}
        verse["text"], runs = wj_runs(e["text"])
        if runs:
            verse["wj"] = runs
        chapters[-1]["verses"].append(verse)
    return books


# OSIS book names (the OSIS 2.1 manual's), in the order of refs.BOOK_CODES.
OSIS_BOOKS = dict(zip(refs.BOOK_CODES, (
    "Gen Exod Lev Num Deut Josh Judg Ruth 1Sam 2Sam 1Kgs 2Kgs 1Chr 2Chr Ezra Neh Esth Job Ps Prov Eccl Song "
    "Isa Jer Lam Ezek Dan Hos Joel Amos Obad Jonah Mic Nah Hab Zeph Hag Zech Mal "
    "Matt Mark Luke John Acts Rom 1Cor 2Cor Gal Eph Phil Col 1Thess 2Thess 1Tim 2Tim Titus Phlm Heb Jas "
    "1Pet 2Pet 1John 2John 3John Jude Rev").split()))


def _marked(text, open_tag, close_tag):
    """One verse's text, XML-escaped, its words of Jesus between open_tag
    and close_tag."""
    plain_text, runs = wj_runs(text)
    out, at = [], 0
    for start, end in runs:
        while end > start and plain_text[end - 1] == " ":
            end -= 1
        while start < end and plain_text[start] == " ":
            start += 1
        out += [html.escape(plain_text[at:start], quote=False), open_tag,
                html.escape(plain_text[start:end], quote=False), close_tag]
        at = end
    out.append(html.escape(plain_text[at:], quote=False))
    return "".join(out)


def _osis_ids(e):
    """A verse entry's osisID: one id, or several for a bridge or a verse
    that holds others."""
    book = OSIS_BOOKS[e["book"]]
    if "holds" in e:
        return " ".join(f"{OSIS_BOOKS[h.split('.')[0]]}.{'.'.join(h.split('.')[1:])}" for h in e["holds"])
    last = e.get("to", e["verse"])
    return " ".join(f"{book}.{e['chapter']}.{v}" for v in range(e["verse"], last + 1))


def osis(lang, level, entries, titles, manifest):
    """The whole text as one OSIS 2.1 document: a div per book, a chapter
    per chapter, a verse per entry (Jesus's words a q who="Jesus"), a psalm
    title as a canonical title. CrossWire's osis2mod makes a SWORD module
    from it."""
    work = f"OWB.{lang}.{level}"
    name = languages.READING[lang]["name"]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace" '
           'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
           'xsi:schemaLocation="http://www.bibletechnologies.net/2003/OSIS/namespace '
           'http://www.bibletechnologies.net/osisCore.2.1.1.xsd">',
           f'<osisText osisIDWork="{work}" osisRefWork="Bible" xml:lang="{lang}" canonical="true">',
           '<header>',
           f'<work osisWork="{work}"><title>Open Word Bible, {html.escape(name)}, {LEVELS[level]}</title>'
           '<creator role="translator">Open Word Bible</creator>'
           + (f'<date>{html.escape(manifest["generated_at"][:10])}</date>' if manifest["generated_at"] else "") +
           f'<description>{html.escape(DRAFT_NOTE)}</description><type type="OSIS">Bible</type>'
           f'<identifier type="URL">{SITE}</identifier><language type="IETF">{lang}</language>'
           f'<rights type="x-copyright">{LICENCE} {LICENCE_URL}</rights><refSystem>Bible.KJV</refSystem></work>',
           '</header>']
    book = chapter = None
    for e in entries:
        if e["book"] != book:
            if chapter is not None:
                out.append("</chapter>")
            if book is not None:
                out.append("</div>")
            book, chapter = e["book"], None
            name_here = html.escape(book_name(book, lang))
            out.append(f'<div type="book" osisID="{OSIS_BOOKS[book]}" canonical="true">'
                       f'<title type="main" short="{name_here}">{name_here}</title>')
        if e["chapter"] != chapter:
            if chapter is not None:
                out.append("</chapter>")
            chapter = e["chapter"]
            out.append(f'<chapter osisID="{OSIS_BOOKS[book]}.{chapter}">')
            if (book, chapter) in titles:
                title = html.escape(titles[book, chapter], quote=False)
                out.append(f'<title type="psalm" canonical="true">{title}</title>')
        text = _marked(e["text"], '<q who="Jesus" marker="">', "</q>")
        out.append(f'<verse osisID="{_osis_ids(e)}">{text}</verse>')
    if chapter is not None:
        out.append("</chapter>")
    if book is not None:
        out.append("</div>")
    out += ["</osisText>", "</osis>"]
    return "\n".join(out) + "\n"


EPUB_CSS = """body { font-family: serif; line-height: 1.5; margin: 0 1em; }
h1 { text-align: center; margin: 2em 0 1em; }
h2 { font-size: 1.1em; margin: 1.6em 0 .4em; }
p { margin: 0 0 .6em; text-indent: 0; }
p.title { font-style: italic; }
sup.v { font-size: .65em; font-family: sans-serif; color: #666; margin-inline-end: .15em; }
.wj { color: #8b1a1a; }
.note { font-size: .9em; color: #444; }
"""


def _epub_book(code, lang, entries, titles):
    """One book's XHTML body for the EPUB: its chapters, each with its psalm
    title, in paragraphs, verse numbers small and Jesus's words marked."""
    name = html.escape(book_name(code, lang))
    parts, chapter, para = [f"<h1>{name}</h1>"], None, []

    def close():
        if para:
            parts.append("<p>" + " ".join(para) + "</p>")
            para.clear()
    for e in entries:
        if e["chapter"] != chapter:
            close()
            chapter = e["chapter"]
            parts.append(f'<h2 id="c{chapter}">{name} {chapter}</h2>')
            if (code, chapter) in titles:
                parts.append(f'<p class="title">{html.escape(titles[code, chapter], quote=False)}</p>')
        elif e.get("paragraph"):
            close()
        number = f"{e['verse']}-{e['to']}" if "to" in e else str(e["verse"])
        para.append(f'<sup class="v">{number}</sup>' + _marked(e["text"], '<span class="wj">', "</span>"))
    close()
    return "".join(parts)


def epub(lang, level, entries, titles, manifest):
    """The whole text as an EPUB 3 book for e-readers: a title page, then a
    page per book with its chapters, verse numbers small, a paragraph where
    the source text opens one, Jesus's words marked. Right-to-left for a
    right-to-left language."""
    name = languages.READING[lang]["name"]
    rtl = languages.READING[lang].get("dir") == "rtl"
    direction = ' dir="rtl"' if rtl else ""
    title = f"Open Word Bible ({name}, {LEVELS[level]})"
    ident = f"urn:openwordbible:{edition_code(lang, level)}"

    def page(head, body):
        return (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
                f'lang="{lang}" xml:lang="{lang}"{direction}><head><meta charset="utf-8"/>'
                f'<title>{html.escape(head)}</title><link rel="stylesheet" href="style.css"/></head>'
                f'<body>{body}</body></html>\n')

    books = []
    for e in entries:
        if not books or books[-1][0] != e["book"]:
            books.append((e["book"], []))
        books[-1][1].append(e)
    files = {}
    for code, book_entries in books:
        number = refs.BOOK_CODES.index(code) + 1
        files[f"b{number:02d}-{code.lower()}.xhtml"] = (code, page(book_name(code, lang),
                                                                   _epub_book(code, lang, book_entries, titles)))

    front = (f"<h1>{html.escape(title)}</h1><p>Translated from the Hebrew and Greek, with the reasoning behind "
             f"every sentence, at {SITE}.</p><p class=\"note\">{html.escape(DRAFT_NOTE)}</p>"
             f"<p class=\"note\">{LICENCE}: {LICENCE_URL}. Credit: {manifest['credit']}.</p>"
             f"<p class=\"note\">Edition {manifest['edition']}, {manifest['generated_at'][:10]}"
             f"{', commit ' + manifest['commit'][:12] if manifest.get('commit') else ''}.</p>")
    nav_items = "".join(f'<li><a href="{f}">{html.escape(book_name(code, lang))}</a></li>'
                        for f, (code, _) in files.items())
    nav = page(title, f'<nav epub:type="toc" id="toc"><h1>{html.escape(title)}</h1><ol>{nav_items}</ol></nav>')
    manifest_items = "".join(f'<item id="{f[:-6]}" href="{f}" media-type="application/xhtml+xml"/>' for f in files)
    spine = "".join(f'<itemref idref="{f[:-6]}"/>' for f in files)
    modified = (manifest["generated_at"][:19] or "2026-01-01T00:00:00") + "Z"
    opf = (f'<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
           f'unique-identifier="id" xml:lang="{lang}"{direction}><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="id">{ident}</dc:identifier><dc:title>{html.escape(title)}</dc:title>'
           f'<dc:language>{lang}</dc:language><dc:creator>Open Word Bible</dc:creator>'
           f'<dc:rights>{LICENCE}</dc:rights><meta property="dcterms:modified">{modified}</meta></metadata>'
           f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           f'<item id="front" href="front.xhtml" media-type="application/xhtml+xml"/>'
           f'<item id="css" href="style.css" media-type="text/css"/>{manifest_items}</manifest>'
           f'<spine{" page-progression-direction=" + chr(34) + "rtl" + chr(34) if rtl else ""}>'
           f'<itemref idref="front"/><itemref idref="nav"/>{spine}</spine></package>\n')
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" '
                 'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                 '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                 '</rootfiles></container>\n')
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        def put(path, text, method=zipfile.ZIP_DEFLATED):
            info = zipfile.ZipInfo(path, ZIP_DATE)
            info.compress_type = method
            z.writestr(info, text.encode())
        put("mimetype", "application/epub+zip", zipfile.ZIP_STORED)   # first and stored, as EPUB requires
        put("META-INF/container.xml", container)
        put("OEBPS/content.opf", opf)
        put("OEBPS/nav.xhtml", nav)
        put("OEBPS/front.xhtml", page(title, front))
        put("OEBPS/style.css", EPUB_CSS)
        for f, (_, text) in files.items():
            put(f"OEBPS/{f}", text)
    return data.getvalue()


def build(records, lang, level, fmt="usfm", numbering="english", settings=None, books=None,
          expected=None, generated_at="", commit="", paragraphs=frozenset(), words_of_jesus=None):
    """The export of records in lang at level: (filename, content type,
    bytes, manifest). books limits it to those book codes (None: all).
    expected, if given, is every verse id the source text has (our
    numbering), so the manifest can list those not yet translated.
    paragraphs is the verse ids (our numbering) that open a paragraph;
    words_of_jesus is {record id: marking} (owb/words_of_jesus.py)."""
    if lang not in languages.READING:
        raise ValueError(f"unknown language {lang!r}")
    if level not in LEVELS:
        raise ValueError(f"unknown level {level!r}")
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}")
    if numbering not in NUMBERINGS:
        raise ValueError(f"unknown numbering {numbering!r}")
    known = settings_for(lang)
    settings = {name: index for name, index in (settings or {}).items() if name in known}
    wanted = set(books) if books else None
    records = [r for r in records if wanted is None or refs.parse(r["refs"][0]).book in wanted]
    verses = verse_texts(records, lang, level, settings, words_of_jesus)
    entries, titles = numbered(verses, numbering, paragraphs)

    status = {}
    for r in records:
        if level in r["renderings"].get(lang, {}):
            status[r.get("status", "ai_draft")] = status.get(r.get("status", "ai_draft"), 0) + 1
    in_file = sorted({e["book"] for e in entries} | {book for book, _ in titles}, key=refs.BOOK_CODES.index)
    manifest = {
        "title": "Open Word Bible",
        "edition": edition_code(lang, level),
        "language": lang,
        "language_name": languages.READING[lang]["name"],
        "level": level,
        "level_name": LEVELS[level],
        "format": fmt,
        "numbering": numbering,
        "numbering_note": ("English Bible (KJV) verse numbers; psalm titles are chapter titles"
                           if numbering == "english" else
                           "the source text's numbers: Hebrew in the Old Testament, so a psalm title is verse 1"),
        "settings": {name: labels[settings.get(name, markup.DEFAULTS.get(name, 0))]
                     for name, labels in known.items()},
        "books": in_file,
        "verses": len(verses),
        "combined": [{"verse": f"{e['book']}.{e['chapter']}.{e['verse']}", "holds": e["holds"]}
                     for e in entries if "holds" in e],
        "status": dict(sorted(status.items())),
        "note": DRAFT_NOTE,
        "licence": LICENCE,
        "licence_url": LICENCE_URL,
        "credit": "Open Word Bible (openwordbible.org)",
        "url": SITE,
        "generated_at": generated_at,
        "commit": commit,
    }
    if expected is not None:
        missing = sorted((v for v in expected if v not in verses
                          and (wanted is None or refs.parse(v).book in wanted)),
                         key=lambda v: refs.parse(v).sort_key())
        by_book = {}
        for v in missing:
            book = v.split(".")[0]
            by_book[book] = by_book.get(book, 0) + 1
        manifest["missing"] = {"count": len(missing), "by_book": by_book, "verses": missing}

    stem = edition_code(lang, level) + ("" if numbering == "english" else "-source")
    if fmt == "osis":
        return f"{stem}.osis.xml", "application/xml", osis(lang, level, entries, titles, manifest).encode(), manifest
    if fmt == "epub":
        return f"{stem}.epub", "application/epub+zip", epub(lang, level, entries, titles, manifest), manifest
    if fmt == "json":
        body = {"manifest": manifest, "books": json_books(lang, entries, titles)}
        return f"{stem}.json", "application/json", json.dumps(body, ensure_ascii=False, indent=1).encode(), manifest

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, text):
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode())
        put("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
        for code in in_file:
            book_entries = [e for e in entries if e["book"] == code]
            number = refs.BOOK_CODES.index(code) + 1
            put(f"{number:02d}-{code}.usfm", usfm_book(code, lang, level, book_entries, titles))
    return f"{stem}-usfm.zip", "application/zip", data.getvalue(), manifest
