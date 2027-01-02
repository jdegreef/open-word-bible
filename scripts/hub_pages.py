"""Front pages for study features that had none: the interlinear chapters,
a random verse, the cross-references and the study notes. Each feature lives
on chapter and verse pages; these say what it is, in the words people search
for, and lead into it. English only, like the rest of more_pages, which adds
them to the site and to /tools/."""
import functools
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from owb import crossrefs, refs  # noqa: E402

INTERLINEAR_PATH = "/interlinear/"
RANDOM_PATH = "/random-verse/"
CROSSREFS_PATH = "/cross-references/"
NOTES_PATH = "/study-notes/"

# Chapters people most often want word by word.
INTERLINEAR_PICKS = (("GEN", 1), ("PSA", 23), ("ISA", 53), ("MAT", 5), ("JHN", 1), ("JHN", 3), ("ROM", 8), ("1CO", 13))
# How many of the most pointed-to verses /cross-references/ lists.
MOST_LINKED = 50


def _list(rows):
    """[(path, name, what)] as the list /tools/ uses; what may be empty."""
    return ('<ul class="tool-list">' + "".join(
        f'<li><a href="{path}">{html.escape(name)}</a>' + (f' <span class="tool-what">{html.escape(what)}</span>' if what else "")
        + "</li>" for path, name, what in rows) + "</ul>")


def _section(heading, inner):
    return f'<section class="cls-section"><h2>{html.escape(heading)}</h2>\n{inner}</section>'


def _head(title, dek):
    return f'<header class="page-head">\n<h1>{html.escape(title)}</h1>\n<p class="dek">{html.escape(dek)}</p>\n</header>'


def _chapter_list(bs, link):
    """Every book with its chapters as numbered links, in two parts.
    link(book, chapter) is a chapter's address, or None to leave it out."""
    parts = []
    for heading, codes in (("Old Testament", refs.BOOK_CODES[:39]), ("New Testament", refs.BOOK_CODES[39:])):
        rows = []
        for book, chaps in bs.books("en"):
            links = "".join(f'<a href="{to}" aria-label="{html.escape(bs.chapter_book(book, "en"))} {p.chapter}">{p.chapter}</a>'
                            for p in chaps if (to := link(book, p.chapter)))
            if book in codes and links:
                rows.append(f'<h3>{html.escape(bs.book_name(book, "en"))}</h3><p class="hub-chapters">{links}</p>')
        if rows:
            parts.append(_section(heading, "".join(rows)))
    return "\n".join(parts)


def interlinear_hub(bs):
    def link(book, chapter):
        return bs.interlinear_url(book, chapter) if bs.chapter_indexed(book, chapter, "en") else None
    picks = [(link(b, c), f'{bs.chapter_book(b, "en")} {c}', "") for b, c in INTERLINEAR_PICKS
             if (b, c) in bs.chapter_set() and link(b, c)]
    body = f"""
{_head("Interlinear Bible: Hebrew and Greek with English",
       "Every chapter word by word: the original, how to say it, and what it means in English, free and with no account.")}
<div class="prose">
<p>An interlinear Bible prints the original language with an English gloss under each word. Here each word has four lines: the Hebrew or Greek, its sound in English letters, its meaning, and its Strong's number, which leads to every other place the word is used. Our translation of the verse is underneath.</p>
<p>Hebrew runs from right to left, so start at the right. A gloss gives one short sense of a word, not everything it can mean, so read it beside the translation.</p>
</div>
{_section("Start with a well-known chapter", _list(picks)) if picks else ""}
{_chapter_list(bs, link)}
<p class="fine">To print a chapter with space for your own notes, use the <a href="/classroom/">classroom kit</a>.</p>
"""
    return bs.page("en", "Interlinear Bible: Hebrew and Greek with English", body, path=INTERLINEAR_PATH,
                   current="/read/", translated=("en",),
                   description="A free interlinear Bible: every chapter in Hebrew or Greek, word by word, with "
                               "pronunciation, English meaning and Strong's numbers.")


def random_verses(bs):
    """[[reference, address, text]]: the verses of the day, which are
    chosen to stand alone, at the Balanced level."""
    ids = sorted(bs.verse_of_the_day_ids(), key=lambda v: refs.parse(v).sort_key())
    return [[bs.verse_ref_name(v, "en"), bs.verse_page_url(v), text]
            for v in ids if (text := bs.verse_levels(v, "en").get("B"))]


def random_verse_page(bs):
    verses = random_verses(bs)
    name, link, text = next((v for v in verses if v[0] == "John 3:16"), verses[0])
    data = json.dumps(verses, ensure_ascii=False).replace("</", "<\\/")
    body = f"""
{_head("Random Bible verse", f"One verse at a time from {len(verses)} that are worth reading on their own. Press the button for another.")}
<section class="votd" aria-live="polite">
<blockquote><p class="votd-text" id="rv-text">{html.escape(text, quote=False)}</p></blockquote>
<footer><a class="votd-ref" id="rv-ref" href="{link}">{html.escape(name)}</a></footer>
</section>
<p class="actions"><button type="button" class="button" id="rv-next" hidden>Another verse</button>
<a class="button ghost" href="/verse-of-the-day/">Verse of the day</a></p>
<div class="prose">
<p>The reference leads to the verse's own page, with its wording at three levels, the original words and the reasons for our translation. A single verse can mislead without its setting, so the page also links to the whole chapter.</p>
<p>Looking for a verse about something? Browse <a href="/topics/">Bible verses by topic</a>.</p>
</div>
<script type="application/json" id="rv-data">{data}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Random Bible verse", body, path=RANDOM_PATH, current="/read/", translated=("en",),
                   description="Get a random Bible verse, one press at a time, each linked to its chapter, its original "
                               "words and the reasons for the translation.")


@functools.cache
def most_linked():
    """[(verse id, how many verses list it)], most first: the verses that
    begin a cross-reference, over the whole Bible."""
    counts = {}
    for book in refs.BOOK_CODES:
        for targets in crossrefs.load_reader(book).values():
            for target in targets:
                m = crossrefs.TARGET.match(target)
                vid = f"{m[1]}.{int(m[2])}.{int(m[3])}"
                counts[vid] = counts.get(vid, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], refs.parse(kv[0]).sort_key()))


def crossrefs_page(bs):
    pages = set(bs.verse_page_ids())
    rows = []
    for vid, n in most_linked():
        text = bs.verse_levels(vid, "en").get("B") if vid in pages else None
        if not text:
            continue
        rows.append(f'<li><a href="{bs.verse_page_url(vid)}">{html.escape(bs.verse_ref_name(vid, "en"))}</a> '
                    f'<span class="tool-what">{n} verses point here</span>'
                    f'<p>{html.escape(text, quote=False)}</p></li>')
        if len(rows) == MOST_LINKED:
            break
    body = f"""
{_head("Bible cross-references", "Passages that share a theme, a story or a quotation, listed beside each verse so you can let the Bible explain itself.")}
<div class="prose">
<p>A cross-reference points from one verse to another worth reading with it: a prophecy and where it is quoted, two accounts of one event, or the same idea in other words.</p>
<p>On any <a href="/read/">chapter page</a>, open "Cross-references" to see up to five passages for each verse. The pages of single verses list them too. To see the Old Testament passages that the New Testament quotes, go to <a href="/quotations/">quotations</a>, and for events told more than once, go to <a href="/told-twice/">told twice</a>.</p>
</div>
{_section("The verses most often cross-referenced", '<ol class="hub-verses">' + "".join(rows) + "</ol>") if rows else ""}
<p class="fine">{html.escape(bs.catalog("en")["reader.ui"]["crossrefs_credit"])} The counts include only the references shown on this site.</p>
"""
    return bs.page("en", "Bible cross-references", body, path=CROSSREFS_PATH, current="/read/", translated=("en",),
                   description="Bible cross-references for every verse, and the verses other passages point to most, "
                               "free to read with the text beside them.")


def study_notes_page(bs):
    have = [book for book, _ in bs.books("en") if "en" in bs.book_languages(book)]
    books = "".join(_section(heading, _list([(bs.book_url(b), bs.book_name(b, "en"), "") for b in have if b in codes]))
                    for heading, codes in (("Introductions to the Old Testament books", refs.BOOK_CODES[:39]),
                                           ("Introductions to the New Testament books", refs.BOOK_CODES[39:]))
                    if any(b in codes for b in have))
    notes = _list([
        ("/debated/", "Debated passages", "The verses read in more than one way, with the case for each reading."),
        ("/uncertain/", "Where we weren't sure", "Every choice we marked as uncertain, book by book."),
        ("/variants/", "Where the manuscripts differ", "The places where old copies disagree, and what we followed."),
        ("/terms/", "Key terms", "How words such as grace, covenant and righteousness are translated, and why."),
        ("/articles/", "Articles", "Longer reading on hard passages and on how the Bible reached us."),
        (CROSSREFS_PATH, "Cross-references", "Passages to read beside each verse."),
    ])
    body = f"""
{_head("Free study Bible notes", "Notes on what the text says and why it is translated as it is, an introduction to each book, and the places where readers disagree.")}
<div class="prose">
<p>This is not a commentary that tells you what to believe a passage teaches. The notes explain the text itself: what a word can mean, where the old manuscripts differ, which readings are possible, and why we chose one. Where Christians disagree about a verse, the notes say so.</p>
<p>To use them, open a <a href="/read/">chapter</a> and select a verse. Its notes, original words and cross-references appear beside it. The notes are AI-assisted drafts until a named human reviewer has approved them.</p>
</div>
{_section("Notes by kind", notes)}
{books}
"""
    return bs.page("en", "Free study Bible notes", body, path=NOTES_PATH, current="/read/", translated=("en",),
                   description="Free Bible study notes: an introduction to every book, debated passages, manuscript "
                               "differences and the reasons behind each verse's translation.")


def pages(bs):
    """{path: html} for more_pages.english_pages."""
    return {INTERLINEAR_PATH: interlinear_hub(bs), RANDOM_PATH: random_verse_page(bs),
            CROSSREFS_PATH: crossrefs_page(bs), NOTES_PATH: study_notes_page(bs)}
