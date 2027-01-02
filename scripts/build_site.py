"""Build the static site into site/ from content/, data/grc/, data/hbo/ and i18n/.

Usage: python3 scripts/build_site.py [-o DIR]

Needs only the repository: the Greek words come from the committed extracts
in data/grc/ (see scripts/extract_tokens.py), so a deploy never fetches the
full sources. Every page is built in each interface language: English at
the root, the others under their codes (/es/, /fr/, /sw/, /vi/, /ko/, /am/).
"""
import argparse
import base64
import contextlib
import datetime
import difflib
import functools
import gc
import hashlib
import html
import io
import json
import os
import re
import resource
import shutil
import struct
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from typing import NamedTuple  # noqa: E402

from owb import crossrefs, export, languages as owb_languages, markup, morph, refs, translit, validate, versification  # noqa: E402
from owb import furigana, modules, notes as owb_notes, renumber, speakers, subset, words_of_jesus  # noqa: E402
from owb import study as owb_study  # noqa: E402
from owb.export import record_verses  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import book_redirects  # noqa: E402  (scripts/book_redirects.py)
import indexnow  # noqa: E402  (scripts/indexnow.py)
import minify  # noqa: E402  (scripts/minify.py)
import static_maps  # noqa: E402  (scripts/static_maps.py)
import more_pages  # noqa: E402  (scripts/more_pages.py)
import parallels  # noqa: E402  (scripts/parallels.py)

# The interface languages, English first (data/languages.json; see catalog below).
# OWB_ONLY_LANGS="es,bn" builds English and those only: pull request CI sets
# it to the languages a content pull request changed (scripts/changed_languages.py),
# so a book in one language doesn't build and test all of them. The site
# it makes is only for checking: its language lists name only those
# languages. Unset or empty, every language is built (main, deploys).
ONLY_LANGS = {code.strip() for code in os.environ.get("OWB_ONLY_LANGS", "").split(",") if code.strip()}
LANGUAGES = tuple(code for code in owb_languages.CODES if not ONLY_LANGS or code == "en" or code in ONLY_LANGS)
# Every book's name in each interface language and its number of chapters
# (data/books.json). All 66 are listed, so adding a book needs no edit here.
_BOOKS = json.loads((ROOT / "data" / "books.json").read_text(encoding="utf-8"))["books"]
BOOK_NAMES = {code: {k: v for k, v in b.items() if k not in ("chapters", "chapter_names")}
              for code, b in _BOOKS.items()}
# Short names for references in tight places (data/book_abbreviations.json).
BOOK_ABBREVIATIONS = json.loads((ROOT / "data" / "book_abbreviations.json").read_text(encoding="utf-8"))["books"]
# A book whose chapters go by another name: "Psalm 23", not "Psalms 23".
CHAPTER_NAMES = {code: b["chapter_names"] for code, b in _BOOKS.items() if "chapter_names" in b}


def _reader_chapter_count(code, chapters):
    """A book's chapter count in reader (NIV) numbering: the chapter its last
    verse is in there (Malachi has 3 chapters in Hebrew and 4 in the NIV,
    Joel 4 and 3)."""
    path = ROOT / "data" / ("hbo" if code in refs.OT_CODES else "grc") / f"{code}.{chapters}.json"
    if not path.exists():
        return chapters
    last = list(json.loads(path.read_text(encoding="utf-8"))["verses"])[-1]
    return refs.parse(versification.reader_ids(last)[-1]).chapter


# Chapters in each book, for "2 of 21 chapters" and a book's completeness, as
# the site numbers them (data/books.json counts content/'s).
BOOK_CHAPTERS = {code: _reader_chapter_count(code, b["chapters"]) for code, b in _BOOKS.items()}
SITE_NAME = "Open Word Bible"
# The site's home (Render serves it on openwordbible.org and redirects www).
# Canonical links, the sitemap and link previews use it.
SITE_URL = "https://openwordbible.org"
# On Cloudflare (cloudflare/worker.js), a Worker draws the pages a static
# site has no room for: every verse's page in every language, and each
# chapter at its Literal and Readable levels (WORKER_LANGS). Static files
# could not hold them (some 430,000 pages, past Cloudflare's 100,000 files a
# version). With OWB_WORKER_PAGES=1 (CI's build, which deploys to
# Cloudflare) the build links to them, lists them in the sitemaps and writes
# what the Worker draws them from (worker_files); without it (Render, which
# cannot run the Worker) none of that is there and pages are as before.
WORKER_PAGES = os.environ.get("OWB_WORKER_PAGES") == "1"
GITHUB_URL = "https://github.com/jdegreef/open-word-bible"
# Speculation rules (render.yaml's Speculation-Rules header names the file):
# a link to the next chapter (rel="next", chapter_turns and the phone's
# reading bar) is prerendered when the reader points at or presses it.
# When this build started, naming it for caches that must not outlive it
# (the Worker's drawn pages, worker_meta).
BUILD_STAMP = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S")
SPECULATION_RULES = {"prerender": [{"where": {"selector_matches": 'a[rel~="next"]'}, "eagerness": "moderate"}]}


def _build_commit():
    """The commit this build is of: Render names it in RENDER_GIT_COMMIT and
    GitHub Actions in GITHUB_SHA; elsewhere git is asked. /build.json
    carries it, so scripts/live_check.py can tell whether the live site is
    behind main."""
    for key in ("RENDER_GIT_COMMIT", "GITHUB_SHA"):
        if os.environ.get(key):
            return os.environ[key]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


BUILD_COMMIT = _build_commit()
# Search Console and Bing Webmaster Tools verify a site by a tag on its home
# page. Set in the site's environment (Render dashboard), each names the
# value the tool gives; unset, no tag is written. (A DNS record verifies
# the same, and needs none of this.)
SITE_VERIFICATION = tuple((name, os.environ.get(key, "").strip()) for name, key in (
    ("google-site-verification", "OWB_GOOGLE_SITE_VERIFICATION"),
    ("msvalidate.01", "OWB_BING_SITE_VERIFICATION")))
# Cloudflare Web Analytics (chosen 2026-11-29): its beacon counts page views
# and measures how fast pages load (Core Web Vitals), with no cookies and
# nothing kept in the browser. OWB_CF_ANALYTICS_TOKEN is the site token
# from Cloudflare (Analytics & Logs > Web Analytics > Add a site); unset, no
# beacon is written. render.yaml's Content-Security-Policy allows its script
# and where it reports; the privacy page says what Cloudflare sees.
CF_ANALYTICS_TOKEN = os.environ.get("OWB_CF_ANALYTICS_TOKEN", "").strip()
if CF_ANALYTICS_TOKEN and not re.fullmatch(r"[0-9a-f]{32}", CF_ANALYTICS_TOKEN):
    raise SystemExit("OWB_CF_ANALYTICS_TOKEN should be the 32 hex digits Cloudflare gives")
CF_BEACON_SRC = "https://static.cloudflareinsights.com/beacon.min.js"


def analytics_tag():
    """The Cloudflare Web Analytics beacon, or nothing when no token is set."""
    if not CF_ANALYTICS_TOKEN:
        return ""
    beacon = json.dumps({"token": CF_ANALYTICS_TOKEN}, separators=(",", ":"))
    return f"\n<script defer src=\"{CF_BEACON_SRC}\" data-cf-beacon='{beacon}'></script>"


# The Django API (backend/), for accounts and search. OWB_API_URL points a
# local build at a local API.
API_URL = os.environ.get("OWB_API_URL", "https://api.openwordbible.org").rstrip("/")
# Take Root, the app for learning verses by heart, which carries our text:
# Open Word Bible is for reading and study, and sends readers there to
# memorize. Its "Memorize in Take Root" links open Take Root's add-a-verse
# form filled in (/memorize?translation=&book=&chapter=&verse=; see
# OWBTakeRoot in web/site.js). Empty, the site offers no Take Root links (the
# memorize page still names the app).
TAKE_ROOT_URL = os.environ.get("OWB_TAKE_ROOT_URL", "https://takeroot.bible").strip().rstrip("/")
# The languages Take Root has our text in, as its translation owb-<lang>
# (take-root's backend/data/bibles/open-word-bible.json). In another language
# the link leaves the translation to Take Root (its default for the reader).
TAKE_ROOT_LANGS = ("en", "es", "fr", "sw", "vi", "ko", "pt", "am", "hi", "ru", "uk", "ja")

# The open-book mark: the favicon, and the logo in the header and footer
# (where style.css colours it from the current colour mode).
BOOK_PATH = ("M30 19C24 15.5 17 14.5 10 15.5v31c7-1 14 0 20 3.5zM34 19c6-3.5 13-4.5 20-3.5v31"
             "c-7-1-14 0-20 3.5z")
# Quotation marks on its pages, opening on the left and closing on the right:
# the book is a Word that speaks. Cut out in the tile's colour.
_QUOTE = ("M{x0} 31a3.6 3.6 0 1 0 7.2 0a3.6 3.6 0 1 0-7.2 0zM{x0} 31q0-7.5 6.6-9.8l1.2 1.7"
          "q-4.4 2.2-4.2 8.1z")
QUOTES_PATH = _QUOTE.format(x0=13.4) + _QUOTE.format(x0=21.4)
QUOTES = (f'<path class="quotes" d="{QUOTES_PATH}" fill="{{fill}}"/>'
          f'<path class="quotes" d="{QUOTES_PATH}" transform="rotate(180 32 31)" fill="{{fill}}"/>')
# Sized and filled in its own attributes too, so a page whose stylesheet has
# not loaded shows a small mark rather than a black square across the header.
MARK_DRAWING = (f'<rect width="64" height="64" rx="14" fill="#3f3d9a"/><path d="{BOOK_PATH}" fill="#faf6ef"/>'
                f'{QUOTES.format(fill="#3f3d9a")}')
MARK = (f'<svg class="mark" width="32" height="32" viewBox="0 0 64 64" aria-hidden="true">'
        f'{MARK_DRAWING}</svg>')


def mark_use():
    """The brand mark from the sprite, for a second mark on a page (the
    footer's): the header's is drawn whole, so the page has its mark even
    before the sprite loads."""
    return f'<svg class="mark" width="32" height="32" aria-hidden="true"><use href="{sprite()[1]}#mark"/></svg>'


ICON_STROKE = ('fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
               'stroke-linejoin="round"')


def icon(paths, size=18, cls="icon"):
    """A line icon in the header's style (24-unit grid, drawn in currentColor).
    One of ICONS is drawn from the site's sprite (sprite()), so a page names
    it in a few bytes instead of repeating its paths: a page has some forty
    icons, and the site some 30,000 pages."""
    name = ICON_NAMES.get(paths)
    if name:
        return (f'<svg class="{cls}" width="{size}" height="{size}" aria-hidden="true">'
                f'<use href="{sprite()[1]}#{name}"/></svg>')
    return (f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" {ICON_STROKE} '
            f'aria-hidden="true">{paths}</svg>')


ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/>',
    "book": '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
    "articles": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "cross": '<path d="M12 3v18M6 8.5h12"/>',
    "key": '<circle cx="8" cy="15" r="4.5"/><path d="m11.2 11.8 9.3-9.3M17 6l3 3M14.5 8.5l2.5 2.5"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "gift": '<path d="M20 12v9H4v-9M2 7h20v5H2zM12 21V7"/><path d="M12 7H7.5a2.5 2.5 0 0 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 0 0 0-5C13 2 12 7 12 7z"/>',
    "languages": '<path d="M5 8h8M9 5v3c0 4-2 7-5 8M7 12c1.5 2 3.5 3.5 6 4"/><path d="m13 21 4-9 4 9M14.5 18h5"/>',
    "sliders": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "scale": '<path d="M12 3v18M7 21h10M5 7h14"/><path d="m5 7-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z"/>',
    "code": '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "bookmark": '<path d="M6 3h12v18l-6-4-6 4z"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "feed": '<path d="M5 11a8 8 0 0 1 8 8"/><path d="M5 5a14 14 0 0 1 14 14"/><circle cx="6" cy="18" r="1"/>',
    "github": '<path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 5v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21"/>',
}
ICON_NAMES = {paths: name for name, paths in ICONS.items()}


@functools.cache
def sprite():
    """/sprite.svg, every icon in ICONS and the brand mark as symbols that
    pages draw with <use>, and its URL with a content hash as its version.
    A symbol carries the icon's drawing attributes, which its paths inherit,
    and currentColor is the colour where it is used."""
    symbols = "".join(f'<symbol id="{name}" viewBox="0 0 24 24" {ICON_STROKE}>{paths}</symbol>'
                      for name, paths in ICONS.items())
    # The page's style sheet cannot reach inside a <use>, so the mark's
    # colours (.mark rect, path and .quotes in style.css) are the colour
    # mode's own variables here, which do reach it.
    accent, contrast = "fill:var(--accent,#3f3d9a)", "fill:var(--accent-contrast,#faf6ef)"
    themed = (f'<rect width="64" height="64" rx="14" style="{accent}"/><path d="{BOOK_PATH}" style="{contrast}"/>'
              f'<path d="{QUOTES_PATH}" style="{accent}"/>'
              f'<path d="{QUOTES_PATH}" transform="rotate(180 32 31)" style="{accent}"/>')
    symbols += f'<symbol id="mark" viewBox="0 0 64 64">{themed}</symbol>'
    text = f'<svg xmlns="http://www.w3.org/2000/svg">{symbols}</svg>\n'
    return text, f"/sprite.svg?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


# The site's interface languages. English is served at the root and every
# other language under its own prefix (/es/...), as Ochorus does; each page
# is built once per language. Interface text lives in i18n/<lang>.json.
I18N = ROOT / "i18n"


@functools.lru_cache(maxsize=None)
def catalog(lang):
    return json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))


def t(lang, key, **values):
    """Interface text in lang. Catalog values are trusted HTML; {name}
    placeholders are filled from values, which the caller escapes."""
    text = catalog(lang)[key]
    return text.format(**values) if values else text


def tn(lang, key, n):
    """A count in lang: key's "_one" form for one, key itself otherwise."""
    return t(lang, f"{key}_one" if n == 1 else key, n=n)


def url(lang, path):
    """A site path ("/read/") in a language: English has no prefix."""
    return path if lang == "en" else f"/{lang}{path}"


# The scripts and style sheets copied from web/ into the site, each always
# named with asset(), so render.yaml lets browsers keep them a year
# (tests/test_headers.py). web/sw.js is not one: it is built, and checked
# on every visit.
WEB_FILES = ("style.css", "markup.js", "memorize.js", "reader.js", "site.js", "account.js", "search.js", "plans.js", "compare.js",
             "word.js", "saved.js", "groups.js", "edition.js", "map.js", "journeys.js", "admin-core.js", "admin.js",
             "admin-review.js", "admin-quality.js", "admin-publish.js", "admin.css", "more.js")
# The admin's sections loaded when first opened (web/admin.js MODULE_OF).
ADMIN_MODULES = ("review", "quality", "publish")


@functools.lru_cache(maxsize=None)
def asset(name):
    """The URL of a file from web/, with its content hash as a version.
    Browsers keep style.css and the scripts for hours; a new version is a
    new URL, so a deploy can never pair new pages with old styles."""
    data = served_web_file(name).encode("utf-8") if name in WEB_FILES else (ROOT / "web" / name).read_bytes()
    return f"/{name}?v={hashlib.sha256(data).hexdigest()[:10]}"


@functools.cache
def served_web_file(name):
    """web/<name> as the site serves it: without comments or indentation
    (scripts/minify.py), a quarter fewer bytes, gzipped, for every reader.
    asset() versions this copy, not the source."""
    return minify.minify(name, (ROOT / "web" / name).read_text(encoding="utf-8"))


# Colour modes (see web/style.css and web/site.js): value, and the
# background and accent its swatch shows. Labels are in i18n/ (theme.*).
# "auto" (follow the device: Paper by day, Lamplight by night) is the
# default; "light" keeps Paper whatever the device says.
COLOUR_MODES = (("auto", "#faf6ef", "#16130f"),
                ("light", "#faf6ef", "#3f3d9a"),
                ("sepia", "#f4ecd8", "#3f3d9a"),
                ("dark", "#16130f", "#9c9af2"),
                ("night", "#000000", "#e0b45c"),
                ("contrast", "#ffffff", "#000000"))

# The gear menu's settings after the colour mode (see web/style.css): name,
# default, and the values in the menu's order. A choice is kept as
# owb-<name> and applied as data-<name> on <html>. Size, font and leading
# are the reading text's; motion "auto" follows the device. They change how
# the page looks, never the text's wording. Labels are in i18n/
# (prefs.<name>, <name>.<value>).
DISPLAY_PREFS = (("size", "m", ("s", "m", "l", "xl")),
                 ("font", "serif", ("serif", "sans", "readable")),
                 ("leading", "normal", ("compact", "normal", "spacious")),
                 ("motion", "auto", ("auto", "reduce")))

# Applies the saved colour mode and display settings before the first paint,
# so a page never flashes the default colours or text. Mirrors web/site.js.
BOOT_SCRIPT = ("try{var d=document.documentElement,t=localStorage.getItem('owb-theme');"
               "if(['auto','light','sepia','dark','night','contrast'].indexOf(t)>=0)"
               "d.setAttribute('data-theme',t);"
               "var p={" + ",".join(f"{name}:{[v for v in values if v != default]!r}"
                                   for name, default, values in DISPLAY_PREFS) + "};"
               "for(var k in p){var v=localStorage.getItem('owb-'+k);"
               "if(p[k].indexOf(v)>=0)d.setAttribute('data-'+k,v)}"
               # Signed in (web/account.js): the header's "Sign in" stays hidden.
               "if(localStorage.getItem('owb.account'))d.classList.add('signed-in');"
               # A search in the address (/search/?q=...): its results take
               # the place of the ways in from the first paint (web/search.js
               # takes the class off once it runs), so nothing jumps while
               # the answer comes.
               "if(/[?&]q=[^&]/.test(location.search))d.classList.add('owb-q')"
               "}catch(e){}")

# A reader who picked a language in the footer (web/site.js keeps it as
# owb-lang) is taken to this page in that language before the first paint,
# so a link shared in English still opens in Spanish for them. Only the
# languages the page is in count, from its owb-langs meta tag: an article
# not yet translated into the reader's language stays in its own. The
# script reads the tag rather than naming the languages so that it is the
# same on every page, and the Content-Security-Policy in render.yaml can
# allow it by its hash (BOOT_SCRIPT_HASH; tests/test_headers.py).
BOOT_SCRIPT += ("try{var m=document.querySelector('meta[name=owb-langs]'),"
                "l=localStorage.getItem('owb-lang'),h=document.documentElement.lang;"
                "if(m&&l&&l!==h&&m.content.split(' ').indexOf(l)>=0){"
                "var p=h==='en'?location.pathname:location.pathname.slice(h.length+1);"
                "location.replace((l==='en'?'':'/'+l)+p+location.search+location.hash)}}catch(e){}")
BOOT_SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(BOOT_SCRIPT.encode()).digest()).decode()

# With JavaScript off, a chapter page's server-rendered disputed notes hide
# their "reasoning" buttons (only reader.js can open the reasoning). It is the
# site's one <style> element, so render.yaml's Content-Security-Policy allows
# it by its hash in style-src-elem (NOSCRIPT_STYLE_HASH; tests/test_headers.py).
NOSCRIPT_STYLE = ".disputed-note .fn-pop-more { display: none; }"
NOSCRIPT_STYLE_HASH = "sha256-" + base64.b64encode(hashlib.sha256(NOSCRIPT_STYLE.encode()).digest()).decode()


def langs_meta(translated):
    """The tag naming the languages a page is in, for the boot script."""
    return f'<meta name="owb-langs" content="{" ".join(translated)}">'


# Right to left (owb/languages.py; docs/adding-a-language.md). A page in a
# language written right to left is <html dir="rtl">. While any reading
# language is, every page names the codes written right to left in an
# owb-rtl tag, for web/site.js (OWBDir), and isolate_directions gives each
# element tagged with a language its own dir where that language's direction
# differs from what surrounds it: an Arabic verse in an English page, an
# English fallback or a Greek word in an Arabic one. With every reading
# language left to right, pages are as they were: Hebrew carries its own
# dir="rtl" where it is shown.
_TAG = re.compile(r"""<(/?)([a-zA-Z][a-zA-Z0-9-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>""")
_ATTR_LANG = re.compile(r'\slang="([^"]*)"')
_ATTR_DIR = re.compile(r'\sdir="([^"]*)"')
_VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
_RAW = frozenset(("script", "style"))


def html_dir(lang):
    """The dir attribute of a page's <html> in lang: none for left to right."""
    return ' dir="rtl"' if owb_languages.direction(lang) == "rtl" else ""


def rtl_meta():
    """The tag naming the codes written right to left, for web/site.js:
    none while every reading language is left to right."""
    if not owb_languages.RTL_READING:
        return ""
    return f'\n<meta name="owb-rtl" content="{" ".join(sorted(owb_languages.RTL))}">'


def forward(lang):
    """The arrow after a link that leads on ("Read&nbsp;&rarr;"), pointing
    the way lang reads. Arrows in the catalogs are their translators'."""
    return "&larr;" if owb_languages.direction(lang) == "rtl" else "&rarr;"


def isolate_directions(text, base, direction=None):
    """text (a page's body) with dir="rtl" or dir="ltr" added to each element
    whose lang is written in the other direction from its nearest ancestor
    with a dir (base, the page's, at the top). An element with a dir of its
    own keeps it. Script and style elements are left as they are."""
    direction = direction or owb_languages.direction
    out, pos, stack = [], 0, [("", base)]
    while True:
        m = _TAG.search(text, pos)
        if not m:
            break
        closing, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        out.append(text[pos:m.start()])
        pos = m.end()
        if closing:
            out.append(m.group())
            names = [n for n, _ in stack]
            if name in names[1:]:
                del stack[len(names) - 1 - names[::-1].index(name):]
            continue
        around = stack[-1][1]
        own = _ATTR_DIR.search(attrs)
        tag = m.group()
        if own and own.group(1) in ("ltr", "rtl"):
            here = own.group(1)
        elif own:
            here = around
        else:
            code = _ATTR_LANG.search(attrs)
            here = direction(code.group(1)) if code and code.group(1) else around
            if here != around:
                at = m.start(3) - m.start() + code.end()
                tag = f'{tag[:at]} dir="{here}"{tag[at:]}'
        out.append(tag)
        if name in _RAW:
            end = text.find(f"</{name}", pos)
            end = len(text) if end < 0 else end
            out.append(text[pos:end])
            pos = end
        elif name not in _VOID and not attrs.rstrip().endswith("/"):
            stack.append((name, here))
    out.append(text[pos:])
    return "".join(out)

# Digits (owb/languages.py DIGITS). Numbers in a language with digits of
# its own, Persian's ۰-۹, are shown in them: verse and chapter numbers,
# references, counts. The records and the addresses keep ASCII. Text in
# another language (an English fallback, a Greek word) keeps its digits, as
# do script, style and code, character references (&#8212;), and digits
# joined to Latin letters (G2316, H430, CC0). web/site.js (OWBDigits) does
# the same for text the scripts add.
_NUMBER = re.compile(r"&#?[0-9A-Za-z]+;|(?<![A-Za-z0-9])[0-9]+(?![A-Za-z])")
_KEEP = frozenset(("script", "style", "code", "pre", "textarea"))


def localize_digits(text, base, digits=None):
    """text (a page's body, in language base) with ASCII digits shown in the
    digits of the language each piece of text is in. digits(code) gives a
    language's digits or None (owb_languages.digits)."""
    digits = digits or owb_languages.digits

    def swap(segment, table):
        return _NUMBER.sub(lambda m: m.group().translate(table) if m.group()[0] != "&" else m.group(),
                           segment)

    tables = {}

    def table_of(code):
        if code not in tables:
            d = digits(code)
            tables[code] = str.maketrans("0123456789", d) if d else None
        return tables[code]

    out, pos, stack = [], 0, [("", base)]
    while True:
        m = _TAG.search(text, pos)
        here = table_of(stack[-1][1])
        segment = text[pos:m.start()] if m else text[pos:]
        out.append(swap(segment, here) if here and any(c.isdigit() for c in segment) else segment)
        if not m:
            break
        closing, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        pos = m.end()
        out.append(m.group())
        if closing:
            names = [n for n, _ in stack]
            if name in names[1:]:
                del stack[len(names) - 1 - names[::-1].index(name):]
            continue
        if name in _RAW or name in _KEEP:
            end = text.find(f"</{name}", pos)
            end = len(text) if end < 0 else end
            out.append(text[pos:end])
            pos = end
        elif name not in _VOID and not attrs.rstrip().endswith("/"):
            code = _ATTR_LANG.search(attrs)
            stack.append((name, code.group(1) if code and code.group(1) else stack[-1][1]))
    return "".join(out)


def digits_meta():
    """The tag naming each language's own digits, for web/site.js: none while
    every reading language shows ASCII digits."""
    if not owb_languages.DIGITS:
        return ""
    pairs = " ".join(f"{code}:{d}" for code, d in sorted(owb_languages.DIGITS.items()))
    return f'\n<meta name="owb-digits" content="{pairs}">'


GEAR = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83'
        'l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4'
        'a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1'
        'H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06'
        'A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 '
        '1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4'
        'h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>')


def account_menu(lang):
    """Signed out, a "Sign in" button; signed in, the reader's initial,
    opening a menu with their name, the account page and signing out
    (web/site.js swaps them, from the copy of the account web/account.js
    keeps). The sign-in link gets ?redirect=<this page> when it is used."""
    return (
        '<div class="account-menu">'
        f'<a class="sign-in-btn" href="{url(lang, "/login/")}" data-login>'
        f'{icon(ICONS["user"])}<span>{t(lang, "tools.sign_in")}</span></a>'
        '<button type="button" class="tool-btn avatar-btn" aria-expanded="false" aria-controls="account-pop" '
        f'aria-label="{t(lang, "tools.your_account")}" title="{t(lang, "tools.your_account")}" hidden>'
        '<span class="account-initial"></span></button>'
        f'<div class="account-pop" id="account-pop" role="group" aria-label="{t(lang, "tools.your_account")}" hidden>'
        '<p class="who"><strong class="who-name"></strong><span class="who-email"></span></p>'
        f'<a class="pop-item" href="{url(lang, "/account/")}">{t(lang, "tools.account")}</a>'
        f'<a class="pop-item admin-link" href="/admin/" hidden>{t(lang, "tools.admin")}</a>'
        f'<button type="button" class="pop-item sign-out">{t(lang, "tools.sign_out")}</button>'
        '</div></div>')


def leading_sample(gap):
    """Three lines of text, gap apart, for a line-spacing tile."""
    ys = [13 - gap, 13, 13 + gap]
    lines = "".join(f'<line x1="2" x2="{24 if i < 2 else 16}" y1="{y}" y2="{y}"/>' for i, y in enumerate(ys))
    return ('<svg width="26" height="26" viewBox="0 0 26 26" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" aria-hidden="true">{lines}</svg>')


LEADING_GAPS = {"compact": 5, "normal": 7, "spacious": 9}


def language_menu(lang, path=None, translated=LANGUAGES):
    """The header's language switch: the page's language, opening the
    language links (language_items). Each link carries its language's own
    offer to read in it, which web/site.js shows a first-time visitor whose
    browser prefers that language."""
    label = t(lang, "footer.languages")
    items = language_items(lang, path, translated, '<span class="check" aria-hidden="true">&#10003;</span>')
    for code in LANGUAGES:
        # After data-lang, whatever follows it (rel on a link to a chapter stub).
        items = items.replace(f'data-lang="{code}"', f'data-lang="{code}" data-offer="{html.escape(t(code, "lang.offer"))}" '
                                                     f'data-offer-no="{html.escape(t(code, "lang.offer_no"))}"', 1)
    return ('<div class="lang-menu">'
            f'<button type="button" class="tool-btn lang-btn" aria-expanded="false" aria-controls="lang-pop" '
            f'aria-label="{label}" title="{label}">{icon(ICONS["languages"])}<span class="lang-code">{lang.upper()}</span></button>'
            f'<div id="lang-pop" class="lang-pop" role="group" aria-label="{label}" hidden>'
            f'<ul class="prefs-langs">{items}</ul></div></div>')


@functools.cache
def colour_prefs(lang):
    """The gear menu's settings: the colour mode and the display settings
    (DISPLAY_PREFS). The same on every page in a language, and about 6.5 KB,
    so they come from nav-<lang>.js (nav_script, NAV_SCRIPT puts them at the
    top of the menu, before web/site.js runs it), not from every page."""
    def option(value, default, face, name):
        on = value == default
        return (f'<button type="button" role="radio" aria-checked="{"true" if on else "false"}" '
                f'tabindex="{0 if on else -1}" data-value="{value}">'
                f'{face}{name}<span class="check" aria-hidden="true">&#10003;</span></button>')

    def group(pref, heading, default, options):
        return (f'<p class="prefs-label" id="prefs-{pref}">{heading}</p>'
                f'<div role="radiogroup" aria-labelledby="prefs-{pref}" data-pref="{pref}" data-default="{default}">'
                + "".join(option(v, default, face, name) for v, face, name in options) + '</div>')

    theme = group("theme", t(lang, "tools.theme"), "auto", [
        (v, f'<span class="swatch" style="--sw-bg:{bg};--sw-accent:{accent}" aria-hidden="true"></span>',
         t(lang, "theme." + v)) for v, bg, accent in COLOUR_MODES])
    def sample(pref, value):
        if pref == "motion":
            return ""
        inner = leading_sample(LEADING_GAPS[value]) if pref == "leading" else "Aa"
        return f'<span class="sample" aria-hidden="true">{inner}</span>'

    rows = [group(pref, t(lang, "prefs." + pref), default,
                  [(v, sample(pref, v), t(lang, f"{pref}.{v}")) for v in values])
            for pref, default, values in DISPLAY_PREFS]
    return theme + "".join(rows)


def colour_menu(lang, path=None, translated=LANGUAGES):
    """The gear menu: the colour mode and the display settings
    (colour_prefs, filled in from nav-<lang>.js), then the languages
    (language_items, as in the footer). web/site.js runs it."""
    label = t(lang, "tools.display")
    # The same links as the header's language menu (language_menu), which
    # nav_script copies in, so a page carries the list once.
    languages = (f'<p class="prefs-label" id="prefs-lang">{t(lang, "footer.languages")}</p>'
                 f'<ul class="prefs-langs" aria-labelledby="prefs-lang" data-copy="lang-pop"></ul>')
    return (
        '<div class="prefs">'
        '<button type="button" class="tool-btn prefs-btn" aria-expanded="false" aria-controls="colour-menu" '
        f'aria-label="{label}" title="{label}">{GEAR}</button>'
        f'<div id="colour-menu" class="prefs-menu" role="group" aria-label="{label}" hidden>'
        + languages + '</div></div>')


OG = ROOT / "web" / "og"


def og_card_chapter(book, chapter):
    """The name of a passage's link-preview image in web/og/ (scripts/build_og.py)."""
    return f"{book.lower()}-{chapter}"


def og_card_article(article):
    return f"article-{article['slug']}"


# Open Graph names a locale as language_TERRITORY. Each language's is the
# territory most of its readers are in (or the language's home): Portuguese
# as in Brazil, Spanish as in Latin America's largest country, Swahili as
# in Tanzania.
OG_LOCALES = {"en": "en_US", "es": "es_MX", "fr": "fr_FR", "sw": "sw_TZ", "vi": "vi_VN", "ko": "ko_KR",
              "pt": "pt_BR", "am": "am_ET", "hi": "hi_IN", "ru": "ru_RU", "uk": "uk_UA", "ja": "ja_JP",
              "id": "id_ID", "zh": "zh_CN", "ar": "ar_AR", "tl": "tl_PH", "fa": "fa_IR", "pa": "pa_IN",
              "ha": "ha_NG", "ur": "ur_PK", "bn": "bn_IN", "th": "th_TH", "de": "de_DE", "nl": "nl_NL"}


def og_locale(lang):
    return OG_LOCALES.get(lang, lang)


# Index pages whose body is a list of pages but which had no structured data
# of their own: page() adds a CollectionPage of the pages they link to, under
# the given path ("/" for any page of the site, as a list of quotations links
# chapters).
HUB_LD = {"/articles/": "/articles/", "/terms/": "/terms/", "/stories/": "/stories/", "/told-twice/": "/",
          "/quotations/": "/", "/sayings/": "/", "/timeline/": "/", "/lectionary/": "/",
          "/interlinear/": "/", "/cross-references/": "/"}


def seo_title(lang, path):
    """An index page's title as people search for it. {year} is the year
    readers are planning for: next year's from the middle of November, when
    searches for "Bible reading plan 2027" start."""
    year = (datetime.date.today() + datetime.timedelta(days=46)).year
    return catalog(lang)["seo_titles"][path].replace("{year}", str(year))


def page(lang, title, body, path=None, current="", description="", card="site", card_alt=None,
         translated=LANGUAGES, unlisted=None, head="", alternates=None, indexed=True, og=None, foot="",
         slim_footer=False, body_class=""):
    """A full HTML page in lang. path is the page's URL path without the
    language ("/read/"); pages with one get a canonical link, hreflang links
    to the page in each language in translated (the languages it exists in),
    and link-preview tags, and go in the sitemap. card names the
    page's preview image in web/og/; a card not drawn yet falls back to the
    site's. card_alt says what the card shows. An unlisted page (the account
    page) has no path: it is not indexed and has no preview, but unlisted
    names its path, so the language switch still leads to it. head is more
    for the <head> (the articles page's feed link).

    alternates, when given, are the languages the hreflang links name
    instead of translated: a chapter is offered in every language (the
    switch leads to it, and it reads in English where it has no
    translation yet) but is the same page in another language only where
    it is wholly translated. A page that is not indexed (a chapter not yet
    wholly in lang) says noindex and has no canonical link, and the sitemap
    leaves it out. og is more link-preview tags as (property, value) pairs,
    with og:type among them for a page that is not a website's page (an
    article). foot goes at the top of the footer (a chapter's other
    languages, chapter_in_languages). body_class is the <body>'s class."""
    if path is not None and path in catalog(lang)["seo_titles"]:
        # An index page's <title> says what people search for ("Free Bible
        # reading plans"), where its heading stays the short name.
        if path in HUB_LD and "CollectionPage" not in body:
            body += collection_ld(lang, title, path, body, within=HUB_LD[path])
        title = seo_title(lang, path)
    full_title = f"{title} · {SITE_NAME}" if title != SITE_NAME else SITE_NAME
    description = description or t(lang, "meta.description")
    meta = ""
    if path is not None:
        own = html.escape(SITE_URL + url(lang, path))
        indexed = indexed and in_core(lang, path)
        same = [code for code in (translated if alternates is None else alternates) if in_core(code, path)]
        if not indexed:
            same = []
        links = "".join(
            f'\n<link rel="alternate" hreflang="{code}" href="{html.escape(SITE_URL + url(code, path))}">'
            for code in same)
        if same:
            default = url("en" if "en" in same else same[0], path)
            links += f'\n<link rel="alternate" hreflang="x-default" href="{html.escape(SITE_URL + default)}">'
        canonical = f'<link rel="canonical" href="{own}">' if indexed else '<meta name="robots" content="noindex, follow">'
        extra = dict(og or ())
        og_type = extra.pop("og:type", "website")
        more_og = "".join(f'\n<meta property="{html.escape(k)}" content="{html.escape(v)}">' for k, v in extra.items())
        if not (OG / f"{card}.jpg").is_file():
            card, card_alt = "site", None
        card_alt = card_alt or t(lang, "meta.card_alt")
        image = html.escape(f"{SITE_URL}/og/{card}.jpg")
        meta = f"""
{canonical}{links}
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:type" content="{og_type}">
<meta property="og:url" content="{own}">
<meta property="og:locale" content="{og_locale(lang)}">
<meta property="og:title" content="{html.escape(full_title)}">
<meta property="og:description" content="{html.escape(description)}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{html.escape(card_alt)}">
<meta name="twitter:card" content="summary_large_image">{more_og}"""
    here = path if path is not None else unlisted
    takeroot = (f'\n<meta name="owb-takeroot" content="{html.escape(TAKE_ROOT_URL)}" data-langs="{" ".join(TAKE_ROOT_LANGS)}">'
                if TAKE_ROOT_URL else "")
    if unlisted is not None:
        meta += '\n<meta name="robots" content="noindex">'
    if here is not None:
        meta += "\n" + langs_meta(translated)
    text = f"""<!doctype html>
<html lang="{lang}"{html_dir(lang)}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(full_title)}</title>
<meta name="description" content="{html.escape(description)}">{meta}{head}
<meta name="owb-api" content="{API_URL}">{takeroot}
<meta name="owb-search" content="{search_source(lang)}" data-ui="{search_ui_url(lang)}">{rtl_meta()}{digits_meta()}
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<meta name="theme-color" content="#f4eee3" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#2a241c" media="(prefers-color-scheme: dark)">
<script>{BOOT_SCRIPT}</script>
<link rel="preload" href="/fonts/hanken-grotesk-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/gentium-book-plus-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/fraunces-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{asset("style.css")}">
<script src="{nav_script(lang)[1]}" defer></script>
<script src="{asset("site.js")}" defer></script>
<script src="{asset("search.js")}" defer></script>{analytics_tag()}
</head>
<body{f' class="{body_class}"' if body_class else ""}>
<a class="skip" href="#main">{t(lang, "skip")}</a>
{site_header(lang, current, path, here, translated)}
<main class="wrap" id="main" tabindex="-1">
{body}
</main>
{site_footer(lang, here, translated, alternates, foot, slim_footer)}
{palette(lang)}
</body>
</html>
"""
    if not owb_languages.RTL_READING and not owb_languages.DIGITS:
        return text
    start = text.index("<body")
    head, body = text[:start], text[start:]
    if owb_languages.RTL_READING:
        body = isolate_directions(body, owb_languages.direction(lang))
    # Most pages have no text in a language with digits of its own.
    if owb_languages.digits(lang) or any(f'lang="{code}' in body for code in owb_languages.DIGITS):
        body = localize_digits(body, lang)
    return head + body


def languages_label(records):
    """"English · Español": the languages every sentence of a passage is in,
    each in its own name."""
    return " &middot; ".join(owb_languages.native(code) for code in LANGUAGES
                             if all(code in r["renderings"] for r in records))


MENU_ARTICLES = 4  # articles per section in the header menu
MENU_BOOKS_PER_COLUMN = 8  # a testament with more books takes two columns


@functools.lru_cache(maxsize=None)
def nav_menus(lang):
    """The header's dropdowns in lang, as [(key, label, icon, href, panel
    html)]. Built once per build and language; site_header marks the
    current one."""
    def row(href, title, note="", ico=None, ext=False):
        lead = f'<span class="dd-ico">{icon(ICONS[ico])}</span>' if ico else ""
        note = f'<span class="dd-note">{note}</span>' if note else ""
        rel = ' rel="noopener"' if ext else ""
        return (f'<a class="dd-item" href="{href}"{rel}>{lead}'
                f'<span class="dd-text"><span class="dd-title">{title}</span>{note}</span></a>')

    def all_link(href, label):
        return f'<a class="dd-all" href="{href}">{label} {icon(ICONS["arrow"], 16)}</a>'

    # Each book on one line with its progress, under its testament; its
    # chapters are one click further on, on the Read page. A testament with
    # many books takes two columns.
    def book_row(book, chaps):
        done, total, progress = book_progress(book, chaps, lang)
        return (f'<a class="dd-item dd-book" href="{url(lang, f"/read/#{book.lower()}")}" data-book="{book.lower()}">'
                f'<span class="dd-title">{BOOK_NAMES[book][lang]}</span>'
                f'<span class="dd-count" aria-hidden="true">{done}/{total}</span>'
                f'<span class="sr-only">, {progress}</span></a>')

    have = books(lang)
    testaments = []
    for key, codes in (("old_testament", refs.OT_CODES), ("new_testament", refs.BOOK_CODES[39:])):
        rows = [book_row(book, chaps) for book, chaps in have if book in codes]
        if rows:
            cols = 1 if len(rows) <= MENU_BOOKS_PER_COLUMN else 2
            testaments.append(f'<div class="dd-col" style="--cols: {cols}"><p class="dd-head">{t(lang, "footer." + key)}</p>'
                              f'<div class="dd-books">{"".join(rows)}</div></div>')
    read = (f'{resume_link(lang, "dd-resume")}<div class="dd-testaments">{"".join(testaments)}</div>'
            f'<div class="dd-alls">{all_link(url(lang, "/plans/"), t(lang, "nav.plans"))}'
            f'{all_link(url(lang, "/read/"), t(lang, "nav.all_books"))}</div>')

    # The first few articles of each section, by their short menu titles;
    # the rest are on the articles page.
    articles = sorted(load_articles(lang), key=lambda a: a["order"])
    cols = []
    for key in SECTIONS:
        section = [a for a in articles if a["section"] == key]
        if not section:
            continue
        more = (f'<a class="dd-more" href="{url(lang, "/articles/")}#{key}">'
                f'{t(lang, "nav.section_all", n=len(section))} {icon(ICONS["arrow"], 14)}</a>'
                if len(section) > MENU_ARTICLES else "")
        cols.append(f'<div class="dd-col"><p class="dd-head">{catalog(lang)["sections"][key]}</p>'
                    + "".join(row(url(lang, article_url(a)), display(a.get("nav_title") or a["title"]))
                              for a in section[:MENU_ARTICLES])
                    + f"{more}</div>")
    arts = (f'<div class="dd-cols" style="--cols: {len(cols)}">{"".join(cols)}</div>'
            f'{all_link(url(lang, "/articles/"), t(lang, "nav.all_articles"))}')

    about = ("".join((
        row(url(lang, "/about/"), t(lang, "nav.about_project"), t(lang, "nav.about_project_note"), "info"),
        row(url(lang, "/about/beliefs/"), t(lang, "nav.beliefs"), t(lang, "nav.beliefs_note"), "cross"),
        row(url(lang, "/terms/"), t(lang, "nav.terms"), t(lang, "nav.terms_note"), "key"),
        row(url(lang, "/about/#credits"), t(lang, "nav.credits"), t(lang, "nav.credits_note"), "scale"),
        row(url(lang, "/#help"), t(lang, "nav.help"), t(lang, "nav.help_note"), "users"),
        row(GITHUB_URL, t(lang, "nav.source"), t(lang, "nav.source_note"), "code", ext=True),
    )))
    # A language with no articles of its own yet has no articles menu.
    return (("read", t(lang, "nav.read"), "book", "/read/", read, "dd-read"),
            *((("articles", t(lang, "nav.articles"), "articles", "/articles/", arts, "dd-wide"),) if articles else ()),
            ("about", t(lang, "nav.about"), "info", "/about/", about, "dd-about"))


def site_header(lang, current, path=None, lang_path=None, translated=LANGUAGES):
    """Logo, the main links with their dropdowns, and the tools. On narrow
    screens the links fold into a panel behind the menu button, where each
    dropdown opens in place (web/site.js). The section trigger for current
    is lit, and the dropdown link to this page (path) is aria-current. The
    gear menu's language links go to lang_path, as the footer's do."""
    home_on = current == "/"
    home = url(lang, "/")
    items = [f'<li><a class="nav-link" href="{home}"{" aria-current=page" if home_on else ""}>'
             f'{icon(ICONS["home"])}<span>{t(lang, "nav.home")}</span></a></li>']
    for key, label, ico, href, _panel, cls in nav_menus(lang):
        on = current == href
        items.append(
            f'<li class="nav-item">'
            f'<button type="button" class="nav-link nav-trigger{" active" if on else ""}" '
            f'aria-expanded="false" aria-controls="dd-{key}" data-href="{url(lang, href)}">'
            f'{icon(ICONS[ico])}<span>{label}</span>{icon(ICONS["chevron"], 15, "icon caret")}</button>'
            f'<div class="dropdown {cls}" id="dd-{key}" hidden></div></li>')
    # On a phone the header keeps search, the gear and the menu, so the
    # languages and signing in are the menu's last lines (style.css hides
    # the header's buttons there). The links are the language menu's own,
    # copied in by nav_script.
    items.append(f'<li class="nav-item nav-lang"><details><summary class="nav-link">{icon(ICONS["languages"])}'
                 f'<span>{t(lang, "footer.languages")}</span><span class="nav-lang-now">{owb_languages.native(lang)}</span>'
                 f'{icon(ICONS["chevron"], 15, "icon caret")}</summary>'
                 f'<ul class="prefs-langs" data-copy="lang-pop"></ul></details></li>')
    items.append(f'<li class="nav-signin"><a class="nav-link" href="{url(lang, "/login/")}">'
                 f'{icon(ICONS["user"])}<span>{t(lang, "tools.sign_in")}</span></a></li>')
    return f"""<header class="site"><div class="wrap bar">
<a class="brand" href="{home}"{" aria-current=page" if home_on else ""}>{MARK}<span class="brand-name">Open Word <em>Bible</em></span></a>
<nav class="primary" id="site-nav" aria-label="{t(lang, "nav.main")}" data-menus="{menus_file(lang)[1]}"><ul class="nav-list">{"".join(items)}</ul></nav>
<div class="tools">
<a class="tool-btn search-btn" href="{url(lang, "/search/")}" aria-label="{t(lang, "nav.search")}" title="{t(lang, "nav.search")}" aria-keyshortcuts="Control+K Meta+K">{icon(ICONS["search"])}<span class="search-label">{t(lang, "nav.search")}</span><kbd class="search-kbd" hidden>Ctrl K</kbd></a>
{account_menu(lang)}
{language_menu(lang, lang_path, translated)}
{colour_menu(lang, lang_path, translated)}
<button type="button" class="tool-btn menu-btn" aria-expanded="false" aria-controls="site-nav" aria-label="{t(lang, "nav.menu")}">{icon(ICONS["menu"], 22)}{icon(ICONS["close"], 22)}</button>
</div>
</div></header>"""


# The header's dropdowns are the same on every page in a language, and were
# about a third of each page (the Read menu names every book). They are one
# file per language, menus-<lang>.json ({key: panel html}), that web/site.js
# fetches the first time a reader reaches for the menus (a pointer over the
# header's links, focus in them, or the narrow-screen menu button), so a
# page that is only read never downloads or lays them out. web/sw.js keeps
# it for offline reading. Without scripts the dropdowns could not open
# anyway; each trigger's data-href is its section's page, where a reader is
# sent if the file can't be fetched.
#
# nav-<lang>.js, which every page loads before web/site.js, carries what a
# page shows at once: the gear menu's settings and the footer's book chips.
NAV_SCRIPT = r"""(function () {
  "use strict";
  var here = location.pathname.replace(/index\.html$/, "");
  var book = /\/([a-z0-9]{3})\/\d+\/$/.exec(here);
  // A chapter is drawn in the Reading view (chapter_page). For a reader
  // whose view is Study, change it here, before web/reader.js starts and
  // as a rule before the first paint; the test is reader.js firstView's.
  if (document.body.classList.contains("plain")) {
    var kept = {}, tip = null;
    try {
      kept = JSON.parse(localStorage.getItem("owb.settings") || "{}") || {};
      tip = localStorage.getItem("owb.tip");
    } catch (e) { /* no storage: a first visit */ }
    if ("view" in kept ? !kept.view || kept.view === 4 : tip || /^#v?\d/.test(location.hash)) {
      document.body.classList.remove("plain", "numbered");
    } else if ("view" in kept && !kept.verse_numbers) {
      document.body.classList.remove("numbered");
    }
  }
  // The gear menu's settings (build_site.colour_prefs), before its
  // languages; web/site.js, which runs after this, wires them up.
  var prefs = document.getElementById("colour-menu");
  if (prefs && window.OWB_PREFS && !prefs.querySelector("[data-pref]")) {
    prefs.insertAdjacentHTML("afterbegin", window.OWB_PREFS);
  }
  // The gear menu's language links are the header language menu's.
  document.querySelectorAll("ul[data-copy]").forEach(function (ul) {
    var from = document.getElementById(ul.getAttribute("data-copy"));
    var list = from && from.querySelector("ul");
    if (!list || ul.firstChild) return;
    ul.innerHTML = list.innerHTML;
    ul.querySelectorAll("[data-offer]").forEach(function (a) {
      a.removeAttribute("data-offer");
      a.removeAttribute("data-offer-no");
    });
  });
  // The footer's book chips (footer_data), and on a chapter page its book's
  // chip is the current one.
  var foot = window.OWB_FOOT;
  if (foot) document.querySelectorAll("ul[data-foot-chips]").forEach(function (ul) {
    // The page's plain book links (build_site.book_index) give way to the
    // chips, once.
    if (ul.hasAttribute("data-filled")) return;
    ul.setAttribute("data-filled", "");
    ul.innerHTML = foot.chips[ul.getAttribute("data-foot-chips")] || "";
    if (book) ul.querySelectorAll('a[href$="/' + book[1] + '/"], a[href$="#' + book[1] + '"]')
      .forEach(function (a) { a.setAttribute("aria-current", "true"); });
  });
})();
"""


@functools.cache
def nav_script(lang):
    """The gear menu's settings (colour_prefs) and the footer's book chips
    and book names (footer_data), which were the largest part of every
    page's footer, as a script that fills them in (NAV_SCRIPT), and its URL."""
    text, _ = shared_script("OWB_PREFS", colour_prefs(lang))
    text += shared_script("OWB_FOOT", footer_data(lang))[0]
    text += NAV_SCRIPT
    return text, f"/nav-{lang}.js?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


@functools.cache
def menus_file(lang):
    """The header's dropdown panels in lang (nav_menus) as JSON, {key: html},
    and its URL, which web/site.js fetches when the menus are first wanted."""
    text = json.dumps({key: panel for key, _l, _i, _h, panel, _c in nav_menus(lang)},
                      ensure_ascii=False, separators=(",", ":"))
    return text, f"/menus-{lang}.json?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


CC0_DEED = "https://creativecommons.org/publicdomain/zero/1.0/"
# The chapters people most often look up, shown in the footer in each
# language that has them: short links to the pages most worth finding.
OFTEN_READ = (("JHN", 3), ("PSA", 23), ("ROM", 8), ("1CO", 13), ("GEN", 1), ("MAT", 5), ("ISA", 53), ("PHP", 4))
REPORT_KINDS = ("typo", "translation", "note", "site")


# The comma that stands for a name's own brackets (unbracket), by language.
GLOSS_COMMAS = {"ja": "、", "zh": "、", "ar": "، ", "fa": "، "}


def unbracket(name, lang="en"):
    """A language's name in lang with its own brackets turned into a comma
    ("Chinese (Simplified)" -> "Chinese, Simplified"), so the footer's gloss,
    which is in brackets, never nests them."""
    return re.sub(r"\s*[(（]([^)）]*)[)）]", lambda m: GLOSS_COMMAS.get(lang, ", ") + m[1], name)


def foot_section(key, heading, inner, cls=""):
    """A footer column: a heading that folds its links away on a phone
    (web/site.js closes them there), open everywhere else and without
    scripts."""
    return (f'<details class="foot-sec{" " + cls if cls else ""}" open>'
            f'<summary><h2 id="foot-{key}">{heading}</h2></summary>{inner}</details>')


@functools.lru_cache(maxsize=None)
def footer_links(lang):
    """The footer's Learn and Project columns in lang. Built once per build
    and language. Learn has the same links in every language: an article or
    section not written in lang yet links to the English one, marked so."""
    names = catalog(lang)["language_names"]

    def items(pairs):
        out = []
        for href, label, tl in pairs:
            if tl and tl != lang:
                out.append(f'<li><a href="{href}" hreflang="{tl}"><span lang="{tl}">{label}</span> '
                           f'<span class="lang-gloss">({names[tl]})</span></a></li>')
            else:
                out.append(f'<li><a href="{href}">{label}</a></li>')
        return "".join(out)

    def method(code):
        return sorted((a for a in load_articles(code) if a["section"] == "method"), key=lambda a: a["order"])[:3]

    start = method(lang)
    own = {a["slug"] for a in start}
    learn = [(url(lang, article_url(a)), display(a["title"]), None) for a in start]
    if lang != "en" and len(start) < 3:
        learn += [(article_url(a), display(a["title"]), "en") for a in method("en")
                  if a["slug"] not in own][:3 - len(start)]
    learn.append((url(lang, "/articles/"), t(lang, "nav.all_articles"), None))
    learn.append((url(lang, "/terms/"), t(lang, "nav.terms"), None))
    learn.append((url(lang, "/journeys/"), t(lang, "journeys.title"), None))
    learn.append((url(lang, "/quotations/"), t(lang, "quotations.title"), None))
    learn.append((TIMELINE_PATH, t(lang, "timeline.title"), None if lang == "en" else "en"))
    learn.append((url(lang, "/sayings/"), t(lang, "sayings.title"), None))
    # The study pages and tools (scripts/more_pages.py), in English for now.
    learn.append(("/tools/", t(lang, "footer.tools"), None if lang == "en" else "en"))
    learn.append((url(lang, "/verse-of-the-day/"), t(lang, "votd.title"), None))
    learn.append((url(lang, "/topics/"), catalog(lang)["topics"]["title"], None) if topics_in(lang)
                 else ("/topics/", catalog("en")["topics"]["title"], "en"))
    learn += [(section_path, t("en", f"entities.{section}_title") if lang != "en" else t(lang, f"entities.{section}_title"),
               None if lang == "en" else "en")
              for section, section_path in ENTITY_SECTIONS.items()]
    report = "".join(f'<li><a href="{GITHUB_URL}/issues/new" data-report data-kind="{html.escape(t(lang, "footer.report_" + k))}">'
                     f'{t(lang, "footer.report_" + k)}</a></li>' for k in REPORT_KINDS)
    feeds = [(votd_feed_url(lang), f'{t(lang, "home.votd")} (Atom)', None)]
    if load_articles(lang):
        feeds.append((feed_url(lang), t(lang, "articles.feed"), None))
    project = [(url(lang, "/about/"), t(lang, "footer.about"), None),
               (url(lang, "/about/beliefs/"), t(lang, "nav.beliefs"), None),
               ("/whats-new/", "What's new", None if lang == "en" else "en"),
               (url(lang, "/download/"), catalog(lang)["download"]["nav"], None),
               *feeds,
               (url(lang, "/about/#credits"), t(lang, "nav.credits"), None),
               (url(lang, "/#help"), t(lang, "nav.help"), None),
               (REVIEW_PATH, t(lang, "footer.adopt"), None if lang == "en" else "en"),
               (GITHUB_URL, t(lang, "nav.source"), None)]
    tail = [(url(lang, "/about/privacy/"), t(lang, "nav.privacy"), None),
            (url(lang, "/about/terms-of-use/"), t(lang, "nav.terms_of_use"), None)]
    project = (f'{items(project)}<li><details class="foot-report"><summary>{t(lang, "footer.report")}</summary>'
               f'<ul>{report}</ul></details></li>{items(tail)}')
    return (foot_section("learn", t(lang, "footer.learn"), f"<ul>{items(learn)}</ul>") + "\n"
            + foot_section("project", t(lang, "footer.project"), f"<ul>{project}</ul>"))


def book_name(book, lang):
    """A book's name in lang, drafted or not."""
    return BOOK_NAMES[book][lang]


def book_href(book, lang):
    """Where the footer's chip for a book leads: the book's own page where
    lang has one, else the book on the Read page."""
    return url(lang, book_url(book) if lang in book_languages(book) else f"/read/#{book.lower()}")


@functools.lru_cache(maxsize=None)
def footer_data(lang):
    """What nav-<lang>.js gives the footer (NAV_SCRIPT): the book chips,
    by testament, and every book's name in lang, for the "Continue reading"
    and recently read links. In the page they were a third of the footer."""
    have = dict(books(lang))

    def chip(book):
        done, total, progress = book_progress(book, have[book], lang)
        return (f'<li><a class="book-chip{"" if done == total else " part"}" '
                f'href="{book_href(book, lang)}" title="{progress}">{book_name(book, lang)}</a></li>')

    def testament(codes):
        missing = [b for b in codes if b not in have]
        # A last book not started is named; more are counted.
        more = (f'<li><span class="book-chip none">{book_name(missing[0], lang)}'
                f'<span class="sr-only"> ({t(lang, "footer.key_none")})</span></span></li>' if len(missing) == 1 else
                f'<li><a class="book-chip none" href="{url(lang, "/read/")}">'
                f'{t(lang, "footer.not_started", n=len(missing))}</a></li>' if missing else "")
        return "".join(chip(b) for b in codes if b in have) + more

    return {"books": {b: BOOK_NAMES[b][lang] for b, _ in books()},
            "chips": {"old_testament": testament(refs.OT_CODES), "new_testament": testament(refs.BOOK_CODES[39:])}}


@functools.lru_cache(maxsize=None)
def book_index(lang):
    """The footer's books, by testament: how many chapters each testament
    has in lang, as a count and a bar, then the books' chips, which
    nav-<lang>.js fills in (footer_data; without scripts, the link to the
    Read page lists them all), and the chapters most often read. The page
    has the books as plain links until the script fills in the chips."""
    have = dict(books(lang))

    def testament(key, codes):
        done = sum(p.complete for b in codes for p in have.get(b, ()))
        total = sum(BOOK_CHAPTERS[b] for b in codes)
        share = 100 * done / total
        return (f'<div class="testament"><div class="testament-head">'
                f'<h3 id="foot-{key}">{t(lang, "footer." + key)}</h3>'
                f'<span>{t(lang, "progress.chapters", done=number(done, lang), total=number(total, lang))}</span></div>'
                f'<span class="foot-bar" aria-hidden="true"><i style="width:{share:.1f}%"></i></span>'
                f'<ul class="book-chips" data-foot-chips="{key}">{plain_chips(codes)}</ul></div>')

    def plain_chips(codes):
        # Each book as a plain link, so the page links every book's page
        # for crawlers that do not run scripts (most but Google's) and for
        # readers without them; nav-<lang>.js replaces them with the chips
        # that show each book's progress (footer_data).
        return "".join(f'<li><a class="book-chip" href="{book_href(b, lang)}">{book_name(b, lang)}</a></li>'
                       for b in codes if b in have)

    key = "".join(f'<span><span class="book-chip{cls}" aria-hidden="true"></span>{t(lang, "footer.key_" + k)}</span>'
                  for k, cls in (("done", ""), ("part", " part"), ("none", " none")))
    shown = {(p.book, p.chapter) for p in passages_in(lang)}
    often = "".join(f'<a href="{url(lang, chapter_url(b, c))}">{chapter_book(b, lang)} {c}</a>'
                    for b, c in OFTEN_READ if (b, c) in shown)
    often = f'<p class="foot-often"><span>{t(lang, "footer.often_read")}</span>{often}</p>' if often else ""
    inner = (f'<div class="testaments">{testament("old_testament", refs.OT_CODES)}'
             f'{testament("new_testament", refs.BOOK_CODES[39:])}</div>{often}'
             f'<p class="foot-key">{key}<a href="{url(lang, "/plans/")}">{t(lang, "nav.plans")}'
             f'{icon(ICONS["arrow"], 15)}</a><a href="{url(lang, "/read/")}">{t(lang, "nav.all_books")}'
             f'{icon(ICONS["arrow"], 15)}</a></p>')
    return foot_section("read", t(lang, "footer.read"), inner, "foot-books")


@functools.lru_cache(maxsize=None)
def review_share(lang):
    """(sentences in lang, how many a named reviewer has approved)."""
    mine = [r for r in _all_records() if lang in r["renderings"]]
    return len(mine), sum(r["status"] in APPROVED for r in mine)


# The article on how AI drafts the text and what review means, which the
# footer's review line links to (and /about/ai/ redirects to).
AI_ARTICLE = "ai-assisted-translation-and-human-review"


def ai_article_href(lang):
    """The AI article (AI_ARTICLE) in lang where it is translated, else in
    English: how the text is drafted and what review means."""
    ai = next(a for a in load_articles("en") if a["slug"] == AI_ARTICLE)
    return url(lang, article_url(ai)) if lang in article_languages(ai) else article_url(ai)


def draft_notice(lang):
    """A chapter's line saying it is an AI-assisted draft that no named
    reviewer has approved yet, with the article on how the text is made:
    what readers, and search engines judging AI-assisted pages, should know
    before they rely on it. Gone once the chapter is reviewed."""
    return (f'<p class="fine draft-notice">{t(lang, "footer.review")} '
            f'<a href="{ai_article_href(lang)}">{t(lang, "footer.ai_how")}</a></p>')


def view_switch(records, lang):
    """Between a chapter's title and its text: the Reading and Study views as
    one switch, and, while the chapter is a draft, a short line saying so.
    The whole notice (draft_notice) stands under the text, so that on a
    phone the text itself is on the first screen."""
    ui = catalog(lang)["reader.ui"]
    draft = (f'<a class="draft-mark" href="{ai_article_href(lang)}">{html.escape(ui["review_status"]["ai_draft"])}</a>'
             if any(r["status"] == "ai_draft" for r in records) else "")
    buttons = "".join(f'<button type="button" data-value="{v}" aria-pressed="{"true" if v == "1" else "false"}" '
                      f'title="{html.escape(ui["hint_view"][int(v)])}">{t(lang, "reader." + name)}</button>'
                      for v, name in (("1", "reading"), ("0", "study")))
    return (f'<div class="view-switch"><span class="seg" role="group" aria-label="{t(lang, "reader.view")}" '
            f'data-setting="view">{buttons}</span>{draft}</div>')


def review_status(lang):
    """The footer's review line: what review means, the share of lang's
    sentences a named reviewer has approved as a bar and a count, and an
    invitation to help. The bar shows once there is something on it: an
    empty bar on every page read as a failure rather than as the state of
    a draft (the line above already says nothing is reviewed yet)."""
    total, approved = review_share(lang)
    pct = 100 * approved // total if total else 0
    pct = max(pct, 1) if approved else pct
    meter = (f'<p class="foot-meter"><span class="foot-bar" aria-hidden="true"><i style="width:{pct}%"></i></span>'
             f'<span>{t(lang, "footer.reviewed", pct=pct)}</span></p>') if approved else ""
    ai_href = ai_article_href(lang)
    return (f'<div class="foot-review"><p>{t(lang, "footer.review")} <a href="{ai_href}">{t(lang, "footer.ai_how")}</a></p>'
            f'{meter}<p><a class="foot-reviewer" href="{url(lang, "/#help")}">{t(lang, "footer.reviewer_ask")}'
            f'{icon(ICONS["arrow"], 15)}</a></p></div>')


def language_items(lang, path, translated=LANGUAGES, mark="", complete=None):
    """Each language in its own name, as list items: the current one as plain
    text (followed by mark) and the others, with their name in lang in
    brackets after it (catalog "language_names"), as links to this page in that
    language: the home page from a page without a path, the plans or
    articles page from a plan or article not in that language, and the Read
    page from a book's page not in that language. web/site.js remembers
    the choice. The lang (and so the dir, isolate_directions) goes on the
    own name, not the link, so that a name written in the other direction
    is isolated and its gloss still follows it in the page's direction.
    Given complete (the footer's), a link to a page not in that language,
    or not wholly in it, says the page is not translated yet."""
    def target(code):
        if path is None:
            return "/"
        if code in translated:
            return path
        if path.startswith("/plans/"):
            return "/plans/"
        return "/articles/" if path.startswith("/articles/") else "/read/"

    names = catalog(lang)["language_names"]

    def gloss(code):
        return f' <span class="lang-gloss" lang="{lang}">({unbracket(names[code], lang)})</span>'

    # A chapter not yet in a language is a short page there that leads to
    # the English one (chapter_stub), not indexed. The links to it stay, for
    # readers, but ask crawlers not to follow them, so a crawl of the site
    # goes to pages that can be indexed instead of some 2,000 stubs.
    chapter = re.fullmatch(r"/([0-9a-z]{3})/(\d+)/", path or "")
    stubs = ({code for code in LANGUAGES if not chapter_has(chapter[1].upper(), int(chapter[2]), code)}
             if chapter and chapter[1].upper() in refs.BOOK_CODES
             and (chapter[1].upper(), int(chapter[2])) in chapter_set() else set())

    def rel(code):
        return ' rel="nofollow"' if code in stubs else ""

    def where(code):
        if complete is None or path is None or (code in complete and target(code) == path):
            return share(code)
        return f' <span class="lang-where">{t(lang, "footer.not_translated")}</span>'

    def share(code):
        # A language still under way says how far it has got (review item
        # 34): Arabic with 6% of its sentences reads as a whole Bible otherwise.
        drafted, total = language_coverage()[code]
        if not 0 < drafted < total:
            return ""
        return f' <span class="lang-where">{t(lang, "footer.partial", pct=min(99, round(100 * drafted / total)))}</span>'

    return "".join(
        f'<li><span class="lang-native" lang="{code}" aria-current="true">{owb_languages.native(code)}{mark}</span></li>' if code == lang
        else f'<li><a href="{url(code, target(code))}" hreflang="{code}" data-lang="{code}"{rel(code)}>'
             f'<span class="lang-native" lang="{code}">{owb_languages.native(code)}</span>{gloss(code)}{where(code)}</a></li>'
        for code in LANGUAGES)


def language_links(lang, path, translated=LANGUAGES, alternates=None):
    """The footer's language switch, as Ochorus has it (language_items).
    alternates, for a chapter, are the languages it is wholly in."""
    complete = translated if alternates is None else alternates
    return ('<nav class="foot-langs" aria-labelledby="foot-langs">'
            + foot_section("langs", t(lang, "footer.languages"),
                           f'<ul>{language_items(lang, path, translated, complete=complete)}</ul>')
            + '</nav>')


def chapter_in_languages(book, chapter, lang, complete):
    """The top of a chapter page's footer: the chapter in each other
    language it is wholly in."""
    others = [code for code in LANGUAGES if code in complete and code != lang]
    if not others:
        return ""
    links = "".join(f'<a href="{url(code, chapter_url(book, chapter))}" hreflang="{code}" data-lang="{code}">'
                    f'<span class="lang-native" lang="{code}">{owb_languages.native(code)}</span></a>' for code in others)
    return (f'<div class="foot-chapter"><h2>{t(lang, "footer.this_chapter", chapter=f"{chapter_book(book, lang)} {chapter}")}</h2>'
            f'<p class="foot-chapter-langs">{links}</p></div>')


def site_footer(lang, path=None, translated=LANGUAGES, alternates=None, foot="", slim=False):
    """The footer on every page: on a chapter page, the chapter in the other
    languages (foot); the project and a box to go to a passage; the books;
    the first articles to read, the project's links and the language
    switch; then the review status and the licences. Its columns fold on a
    phone. After it, a line for print only: where the page was printed
    from, its status and its licence. A slim footer (chapter pages) leaves
    out the passage box and the books: the reader has its own Go to and
    chapter picker, and the full footer ran to three phone screens."""
    home = url(lang, "/")
    placeholder = html.escape(catalog(lang)["search.ui"]["palette_placeholder"])
    address = f'{SITE_URL.split("://")[-1]}{url(lang, path) if path is not None else ""}'
    find = "" if slim else f"""<div class="foot-find">
<h2 id="foot-find">{t(lang, "footer.find")}</h2>
<form class="foot-search" action="{url(lang, "/search/")}" method="get" role="search" aria-labelledby="foot-find">
<span class="foot-q"><input type="search" name="q" id="foot-q" autocomplete="off" spellcheck="false" enterkeyhint="go" placeholder="{placeholder}" aria-labelledby="foot-find" aria-keyshortcuts="/">
<kbd class="foot-kbd" aria-hidden="true">/</kbd></span>
<button class="button" type="submit">{t(lang, "footer.go")}</button>
</form>
<p class="foot-recent" hidden><span>{t(lang, "footer.recent")}</span></p>
{resume_link(lang, "foot-resume")}
</div>
"""
    books = "" if slim else book_index(lang)
    return f"""<footer class="site{' slim' if slim else ''}"><div class="wrap">
{foot}<div class="foot-top">
<div class="foot-about">
<a class="brand" href="{home}">{mark_use()}<span class="brand-name">Open Word <em>Bible</em></span></a>
<p>{t(lang, "footer.tagline")}</p>
<details class="foot-licence"><summary><span class="pill">CC0</span> {t(lang, "footer.licence")}</summary>
<p>{t(lang, "footer.cc0_more")} <a href="{CC0_DEED}" rel="license">{t(lang, "footer.cc0_deed")}</a></p></details>
</div>
{find}</div>
{books}
<div class="foot-grid">
{footer_links(lang)}
{language_links(lang, path, translated, alternates)}
</div>
<div class="foot-base">
{review_status(lang)}
<p>{t(lang, "footer.licences")}</p>
<p class="foot-tools"><button type="button" class="foot-display">{t(lang, "tools.display")}</button>
<a class="foot-up" href="#">{t(lang, "footer.top")}</a></p>
</div>
</div></footer>
<p class="print-only print-colophon">{SITE_NAME} · {address} · <span data-print-date></span><br>{t(lang, "footer.review")} {t(lang, "footer.licence")}</p>"""


def markdown(text):
    """The small subset of Markdown that CREDITS.md uses."""
    def inline(s):
        s = html.escape(s, quote=False)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
        s = re.sub(r"&lt;(https?://[^&\s]+)&gt;", r'<a href="\1">\1</a>', s)
        return re.sub(r"(?<![\"'>])(https?://[^\s<)]+)", r'<a href="\1">\1</a>', s)

    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.splitlines()
        if block.startswith("#"):
            level = len(block) - len(block.lstrip("#"))
            out.append(f"<h{level}>{inline(block.lstrip('#').strip())}</h{level}>")
        elif lines[0].startswith("- "):
            items, cur = [], []
            for line in lines:
                if line.startswith("- ") and cur:
                    items.append(" ".join(cur))
                    cur = []
                cur.append(line[2:] if line.startswith("- ") else line.strip())
            items.append(" ".join(cur))
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
        else:
            out.append(f"<p>{inline(' '.join(l.strip() for l in lines))}</p>")
    return "\n".join(out)


def alignment_links(r):
    """A record's alignments as the reader uses them: for each language and
    level, [start, end, token ids] ranges into the rendering. Curling quotes
    keeps every character in place, so the ranges hold afterwards too."""
    groups = {}
    for al in r.get("alignments", []):
        groups.setdefault((al["language"], al["level"]), []).append(al)
    links = {}
    for (lang, level), als in groups.items():
        ranges = markup.alignment_ranges(r["renderings"][lang][level], [a["target_span"] for a in als])
        links.setdefault(lang, {})[level] = [[s, e, a["tokens"]] for (s, e), a in zip(ranges, als)]
    return links


def built_languages_only(r):
    """r with only the languages this build makes (ONLY_LANGS): the others'
    renderings and decisions left out, as if they weren't drafted yet, so
    nothing downstream meets a language with no catalog or pages."""
    if not ONLY_LANGS:
        return r

    def kept(item):
        return not isinstance(item, dict) or item.get("language") not in owb_languages.CODES or item["language"] in LANGUAGES

    # Renderings by language; decisions, alignments and the like are lists
    # of items each naming its language.
    return {**{k: [i for i in v if kept(i)] if isinstance(v, list) else v for k, v in r.items()},
            "renderings": {code: levels for code, levels in r["renderings"].items() if code in LANGUAGES}}


def curl_record(r):
    """The record with curly quotes in every text a reader sees. content/
    stores straight ones; curling here, the one loader, covers the reader,
    the home page and articles alike."""
    r["links"] = alignment_links(r)
    # Readings over kanji where written (data/furigana/), ranges like the links.
    ruby = furigana.record_ranges(r)
    if ruby:
        r["ruby"] = ruby
    # Where Jesus speaks, for the reader's red letters: ranges into each
    # rendering, like the links (data/words_of_jesus/).
    if r["id"] in words_of_jesus.marked():
        r["wj"] = words_of_jesus.record_ranges(r, words_of_jesus.marked()[r["id"]])
    r["literal_gloss"] = smart_quotes(r["literal_gloss"])
    return curl_texts(r)


def curl_texts(r):
    """curl_record's quotes in a record's renderings and decisions, and the
    decisions' verse references in reader numbering (reader_note_refs)."""
    for lang, levels in r["renderings"].items():
        for level, text in levels.items():
            levels[level] = curl(text, lang)
    for d in r["decisions"]:
        def moved(text, did=d["id"]):
            return note_refs(smart_quotes(text), "en", r["id"], did)
        d["choice"] = moved(d["choice"])
        d["alternatives"] = [moved(a) for a in d["alternatives"]]
        d["reason"] = moved(d["reason"])
    return r


@functools.cache
def niv_notes():
    """The notes written in NIV numbering already (data/niv_notes.json), as
    (record id, decision id): those that explain the numbering itself."""
    data = json.loads((ROOT / "data" / "niv_notes.json").read_text(encoding="utf-8"))
    return frozenset(tuple(key.split(" ")) for key in data["notes"])


def note_refs(text, lang, record_id, decision_id):
    """reader_note_refs for a decision's text, unless niv_notes has it."""
    if (record_id, decision_id) in niv_notes():
        return text
    return reader_note_refs(text, lang, record_id)


# A note's bare reference to a verse of its own chapter ("verse 7",
# "verses 2, 7", "vv. 5-9", "7節"), in each language: the words before or
# after the numbers, and the numbers between them.
# A number that starts a book's name ("and 1 Samuel 21:1") is not one of them.
_NUMBERS = (r"\d+(?:\s*(?:[-–,、~]|and|or|y|o|et|ou|e|na|au|và|hoặc|и|или|і|або|dan|atau|和|或)\s*"
            r"\d+(?!\s*\S+\s?\d+:\d))*")
_BARE_BEFORE = {
    "en": r"\b(?:[Vv]erses?|vv?\.)", "es": r"\b[Vv]ers[íi]culos?|\bvv?\.", "pt": r"\b[Vv]ers[íi]culos?|\bvv?\.",
    "fr": r"\b[Vv]ersets?|\bv\.", "sw": r"\b[Mm]stari|\b[Mm]istari|\b[Aa]ya", "vi": r"\b[Cc]âu",
    "am": r"ቁጥር", "hi": r"पद", "ru": r"\b[Сс]тих(?:и|а|е|ов|ам|ах)?", "uk": r"\b[Вв]ірш(?:і|а|у|ів|ах)?",
    "id": r"\b[Aa]yat", "zh": r"第", "bn": r"পদ", "th": r"ข้อ",
    "de": r"\b[Vv]ers(?:e|en)?\b", "nl": r"\b[Vv]erzen\b|\b[Vv]ers\b",
}
_BARE_AFTER = {"ko": "절", "ja": "節", "zh": "节"}


@functools.lru_cache(maxsize=None)
def _renumbered_chapter(book, chapter):
    """Whether any verse of one of content/'s chapters has another number in
    reader numbering (owb/versification.py)."""
    return any(versification.reader_ids(v) != (v,) for v in source_chapter_verses(book, chapter))


@functools.lru_cache(maxsize=None)
def _bare_pattern(lang):
    parts = []
    if lang in _BARE_BEFORE:
        parts.append(r"(?P<b>(?:" + _BARE_BEFORE[lang] + r")\s?)(?P<bn>" + _NUMBERS + r")(?![\d:])")
    if lang in _BARE_AFTER:
        parts.append(r"(?<![\d:])(?P<an>" + _NUMBERS + r")(?P<a>\s?" + _BARE_AFTER[lang] + ")")
    return re.compile("|".join(parts)) if parts else None


def _bare_refs(text, lang, book, chapter):
    """reader_note_refs for a note's bare references to verses of its own
    chapter. One that follows a reference to another chapter in the same
    sentence ("Exodus 3:15 ... verse 14") is left alone: it may mean that
    chapter's verse."""
    pattern = _bare_pattern(lang)
    if pattern is None:
        return text
    other = _note_ref_pattern(lang)[0]

    def number(n):
        ref = refs.parse(versification.reader_ids(f"{book}.{chapter}.{n}")[0])
        if ref.verse == 0:
            return catalog(lang)["reader.ui"]["title_short"]
        return str(ref.verse) if ref.chapter == chapter else f"{ref.chapter}:{ref.verse}"

    def moved(m):
        start = max(text.rfind(". ", 0, m.start()), text.rfind("。", 0, m.start()), text.rfind("። ", 0, m.start()))
        if other.search(text, start + 1, m.start()) or numbering_word(text, m.start(), m.end()):
            return m[0]
        g = m.groupdict()
        before = g.get("bn") is not None
        new = re.sub(r"\d+", lambda d: number(d[0]), g["bn"] if before else g["an"])
        # "4:1-4:6" (Malachi 3:19-24) as "4:1-6".
        new = re.sub(r"(\d+):(\d+)([-–])\1:(\d+)", r"\1:\2\3\4", new)
        return (g["b"] + new) if before else (new + g["a"])

    return pattern.sub(moved, text)


@functools.lru_cache(maxsize=None)
def _note_ref_pattern(lang):
    """"Psalm 51:3" or "Malachi 3:19–24" in a note in lang (English names
    too, which notes in other languages keep at times): (name, chapter,
    verse, dash, last verse), and each name's book."""
    names = {}
    for code, name in refs.BOOK_NAMES.items():
        for form in (name, BOOK_NAMES.get(code, {}).get(lang), chapter_book(code), chapter_book(code, lang)):
            if form:
                names[form] = code
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    # The book name is optional: "13:1" on its own is matched too, but not
    # the "3:16" of a time or a ratio inside a word.
    return re.compile(r"(?<![\w:.])(?:(" + alts + r") ?)?(\d+):(\d+)(?:([-–])(\d+))?(?![\d:])"), names


# Words that say a reference near them is in one numbering or the other
# ("Leviticus 6:17-23 in the Hebrew numbering", "4:1 in many Bibles"): such a
# reference is left as written (numbering_word).
_NUMBERING_WORDS = re.compile(
    r"Hebrew|numbering|numbered|English|[Mm]any Bibles|other Bibles|hebre|hébr|hebr|Kiebrania|Hê-bơ-rơ|히브리|ヘブライ|"
    r"ዕብራይስጥ|इब्रानी|еврей|єврей|Ibrani|希伯来|numérot|numeraç|numeración|нумерац|нумерац|번호|番号|编号|penomoran|"
    r"inglés|anglais|inglês|Kiingereza|tiếng Anh|영어|英語|英文|अंग्रेज़ी|английск|англійськ|Inggris|እንግሊዝኛ")


def numbering_word(text, start, end):
    """Whether a reference at text[start:end] has a numbering word close by,
    or in the brackets right after it: "Exodus 22:28 (22:27 in the Hebrew
    numbering)" already gives the English number."""
    if _NUMBERING_WORDS.search(text[max(0, start - 12):end + 20]):
        return True
    after = re.match(r"\s*[(（]([^)）]*)", text[end:])
    return bool(after and _NUMBERING_WORDS.search(after[1]))


# Between two references of one list ("Exodus 12:14; 28:12", "Psalms 9:9,
# 96:13 and 98:9"): the second is in the first's book.
_LIST_GAP = re.compile(r"[\s,;、，；]*(?:and|et|y|e|na|và|및|과|와|と|और|и|і|та|dan|及|ve)?[\s,;、，；]*")


def reader_note_refs(text, lang="en", record_id=None):
    """A note with its references to verses in reader (NIV) numbering:
    content/ writes notes in its own numbering, so "Psalm 51:3" (the
    verse after its two-verse title) is shown as "Psalm 51:1", and
    "Malachi 3:19–24" as "Malachi 4:1–6". A range keeps one chapter where
    the NIV does; a reference to a psalm's title says so. A chapter and
    verse with no book name ("13:1") is in the book named just before it
    in a list, or else in the note's own book."""
    pattern, names = _note_ref_pattern(lang)
    own = record_id.split(".")[0] if record_id else None
    last = {"end": -1, "code": None}

    def moved(m):
        if m[1]:
            code = names[m[1]]
        elif last["code"] and last["end"] >= 0 and _LIST_GAP.fullmatch(m.string, last["end"], m.start()):
            code = last["code"]
        else:
            code = own
        last["end"], last["code"] = m.end(), code
        if code is None or numbering_word(m.string, m.start(), m.end()):
            return m[0]
        name = m[1] or ""
        first = refs.parse(versification.reader_ids(f"{code}.{m[2]}.{m[3]}")[0])
        space = " " if name and m[0][len(name)] == " " else ""
        end = refs.parse(versification.reader_ids(f"{code}.{m[2]}.{m[5] or m[3]}")[-1])
        if not m[5] or end.verse == 0:
            if first.verse == 0:
                if not name:
                    return m[0]
                return catalog(lang)["reader.ui"]["title_ref"].format(ref=f"{name}{space}{first.chapter}")
            if end == first:
                return f"{name}{space}{first.chapter}:{first.verse}"
        if first.verse == 0:
            first = refs.Ref(first.book, first.chapter, 1)
        tail = str(end.verse) if end.chapter == first.chapter else f"{end.chapter}:{end.verse}"
        return f"{name}{space}{first.chapter}:{first.verse}{m[4] or '–'}{tail}"

    text = pattern.sub(moved, text)
    if record_id:
        book, chapter = record_id.split(".")[0], int(record_id.split(".")[1])
        if _renumbered_chapter(book, chapter):
            text = _bare_refs(text, lang, book, chapter)
    return text


def source_language(book):
    """hbo for an Old Testament book (Hebrew, with some Aramaic), grc for the New."""
    return "hbo" if book in refs.OT_CODES else "grc"


def words_path(book, chapter):
    """A chapter's word extract (scripts/extract_tokens.py)."""
    return ROOT / "data" / source_language(book) / f"{book}.{chapter}.json"


def grammar_key(word):
    """The key of a word's grammar in the reader data. Aramaic verb stems
    share letters with Hebrew ones but not names, so they are kept apart."""
    return ("A:" if word.get("lang") == "A" else "") + word["morph"]


def describe(word, lang):
    if "lang" in word:   # MACULA Hebrew
        return morph.describe_hebrew(word["morph"], lang, word["lang"])
    return morph.describe(word["morph"], lang)


# What search_documents reads of a record, and of a decision. The API's
# search rebuild (backend/translation/search.py) sets SEARCH_ONLY, so the
# records it holds keep only these: all of content/ in memory otherwise
# outgrows the API's 512 MB. It also sets SEARCH_LANG to the one language it
# is indexing: only that language's renderings and wording notes are kept,
# or English's where a sentence is not in it yet (text_lang). Every other
# language keeps an empty entry, so a record still says which languages it
# is in (passages_in, languages_label).
SEARCH_DECISION_KEYS = ("id", "layer", "language", "category", "choice", "alternatives", "reason")
SEARCH_ONLY = False
SEARCH_LANG = None


def search_only(r):
    keep = {text_lang(r, SEARCH_LANG)} if SEARCH_LANG else set(r["renderings"])
    return {"id": r["id"], "refs": r["refs"],
            "renderings": {code: levels if code in keep else {} for code, levels in r["renderings"].items()},
            "decisions": [{k: d[k] for k in SEARCH_DECISION_KEYS} for d in r["decisions"]
                          if d["layer"] != "rendering" or d["language"] in keep]}


@functools.cache
def reader_verse_starts():
    """data/reader_verses.json's records: {record id: {"verse", "before":
    {lang: {level: text}}}}, where an NIV verse starts inside a sentence."""
    return json.loads((ROOT / "data" / "reader_verses.json").read_text(encoding="utf-8"))["records"]


def mark_reader_verses(r):
    """Put a verse marker where an NIV verse starts inside the record
    (reader_verse_starts): Psalm 13:6 in content/ is NIV 13:5 and 13:6, and
    "I will sing" starts 13:6. A line marker just before it gives way to the
    verse marker, which always starts a line. A rendering whose text no
    longer holds the start (edited since) is left as it is."""
    start = reader_verse_starts().get(r["id"])
    if not start:
        return r
    n = refs.parse(start["verse"]).verse
    for lang, levels in r["renderings"].items():
        for level, text in levels.items():
            before = start["before"].get(lang, {}).get(level)
            if not before or text.count(before) != 1:
                continue
            i = text.index(before)
            head = text[:i]
            head = head[:-3] if head.endswith("\\q ") else head
            levels[level] = f"{head.rstrip()} \\v {n} {text[i:]}"
    return r


def reader_record(r):
    """A record as the site shows it: its refs in reader (NIV) numbering
    (owb/versification.py reader_ids), so Malachi 3:19 is 4:1 and a psalm's
    title is verse 0; "source_refs" keeps the verses as content/ numbers
    them. Its id stays as content/ has it: headings, notes and the API know
    a sentence by it. A record with verse markers (\\v) is never one of the
    renumbered ones (tests/test_site.py checks), so its text needs no change."""
    r["source_refs"] = r["refs"]
    # Search keeps one language's renderings, perhaps none: any will do, as
    # every language marks the same verses.
    texts = [t for levels in r["renderings"].values() for t in levels.values()][:1]
    segments = len(markup.split_verses(texts[0])) if texts else 1
    r["refs"] = versification.record_reader_ids(r["id"], r["refs"], segments)
    return r


@functools.lru_cache(maxsize=None)
def _book_records(book):
    """A book's records, read once, by every chapter each one touches, in
    reader numbering (reader_record)."""
    by_chapter = {}
    for path in sorted((ROOT / "content" / book).glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8"))["records"]:
            # Search needs no links or red letters: only the texts it keeps
            # are curled.
            r = mark_reader_verses(built_languages_only(r))
            r = reader_record(curl_texts(search_only(r)) if SEARCH_ONLY else curl_record(r))
            for ch in {refs.parse(v).chapter for v in r["refs"]}:
                by_chapter.setdefault(ch, []).append(r)
    return by_chapter


@functools.lru_cache(maxsize=None)
def _chapter_words(book, chapter):
    """A chapter's source words by verse, as the word extract numbers both."""
    return json.loads(words_path(book, chapter).read_text(encoding="utf-8"))["verses"]


@functools.lru_cache(maxsize=None)
def _reader_book_words(book):
    """{reader chapter: {reader verse id: source words}} for a book: the word
    extracts renumbered as the site shows them (reader_record). Two of our
    verses that are one NIV verse share it (Numbers 25:19 and 26:1 are NIV
    26:1); one of ours that is two NIV verses (Psalm 13:6) gives its words to
    the first, and the second is listed with none."""
    files = sorted(words_path(book, 1).parent.glob(f"{book}.*.json"), key=lambda p: int(p.stem.split(".")[1]))
    # A sentence the NIV numbers on its own (versification.READER_RECORDS)
    # takes its words to its verse.
    moved = {t: versification.READER_RECORDS[r["id"]][0] for rs in _book_records(book).values() for r in rs
             if r["id"] in versification.READER_RECORDS for t in r["source"]["tokens"]}
    # Where an NIV verse starts inside one of our verses (mark_reader_verses),
    # nothing says which source words fall in it (the Hebrew is not aligned
    # word by word), so the verse's words all stay with the first NIV verse.
    have = book_reader_verses(book)
    out = {}
    for path in files:
        for vid, ws in json.loads(path.read_text(encoding="utf-8"))["verses"].items():
            rids = [rid for rid in versification.reader_ids(vid) if rid in have] or list(versification.reader_ids(vid))[:1]
            for rid in rids:
                out.setdefault(refs.parse(rid).chapter, {}).setdefault(rid, [])
            for w in ws:
                rid = moved.get(w["id"], rids[0])
                out.setdefault(refs.parse(rid).chapter, {}).setdefault(rid, []).append(w)
    return {ch: dict(sorted(vs.items(), key=lambda kv: refs.parse(kv[0]).sort_key())) for ch, vs in out.items()}


def reader_chapter_words(book, chapter):
    """A chapter's source words by verse, in reader numbering (_reader_book_words)."""
    return _reader_book_words(book).get(chapter, {})


def chapter_records(book, chapter):
    """A chapter's records, in order, without its words (see load_chapter)."""
    return sorted(_book_records(book).get(chapter, []),
                  key=lambda r: refs.parse(r["refs"][0]).sort_key()
                  + refs.parse(r["source_refs"][0]).sort_key() + (r["id"],))


@functools.lru_cache(maxsize=None)
def chapter_verses(book, chapter):
    """The verse ids of a chapter in reader numbering. Listing the chapters
    needs only these: the words themselves are hundreds of megabytes for the
    whole Bible, more than the API's search rebuild has room for, so a book's
    are read once and only their verse ids kept."""
    return tuple(versification_chapter_verses(book).get(chapter, ()))


@functools.lru_cache(maxsize=None)
def versification_chapter_verses(book):
    """{reader chapter: [reader verse ids]} for a book, from its word extracts."""
    have = book_reader_verses(book)
    out = {}
    for path in words_path(book, 1).parent.glob(f"{book}.*.json"):
        for vid in json.loads(path.read_text(encoding="utf-8"))["verses"]:
            # One of our verses that is two NIV verses counts the second only
            # once a record has it (versification.record_reader_ids).
            rids = versification.reader_ids(vid)
            for rid in [r for r in rids if r in have] or rids[:1]:
                out.setdefault(refs.parse(rid).chapter, set()).add(rid)
    return {ch: sorted(vs, key=lambda v: refs.parse(v).sort_key()) for ch, vs in out.items()}


@functools.lru_cache(maxsize=None)
def book_reader_verses(book):
    """Every verse id a record of book has, in reader numbering."""
    return frozenset(v for rs in _book_records(book).values() for r in rs for v in r["refs"])


def load_chapter(book, chapter):
    """A chapter's records, and the Greek words of every verse they cover. A
    sentence that runs into the next chapter (John 7:53-8:1) belongs to both:
    without it the next chapter would lose a verse, and John 8 would open
    without the bracket and the note that begin the disputed passage.
    Each book is read once (a build asks for every chapter a dozen times);
    the lists are fresh, the records shared, so don't change them."""
    records = chapter_records(book, chapter)
    words = {}
    for ch in sorted({chapter} | {refs.parse(v).chapter for r in records for v in r["refs"]}):
        words.update(reader_chapter_words(book, ch))
    return records, words


# Pe and samekh, the codex's paragraph signs (written as escapes: Hebrew in
# this project is only ever copied from the source data).
HEBREW_PARAGRAPH = re.compile("[\u05e4\u05e1]")


def paragraph_starts(records, words):
    """The ids of the records that open a paragraph. SBLGNT marks a
    paragraph by capitalising its first word, but it also capitalises the
    start of a quotation, which follows a raised dot or a comma. So a record
    opens a paragraph when its first word is capitalised (and is not a name,
    whose dictionary form is capitalised too) and the word before it ends a
    sentence with a full stop. The Hebrew codex has no capitals; it marks a
    paragraph's end with an open or closed paragraph sign (petuchah, pe;
    setumah, samekh) after the last word, which MACULA keeps in "after".
    A chapter's first record always opens one, and so does the first record
    of a Hebrew chapter that the NIV numbering puts inside another (Hebrew
    1 Kings 5:1 is 4:21): the codex marks no paragraph at a chapter's end."""
    order = [w for verse in words.values() for w in verse]
    by_id = {w["id"]: w for w in order}
    before = {b["id"]: a for a, b in zip(order, order[1:])}
    starts = []
    for i, r in enumerate(records):
        first = r["source"]["tokens"][0]
        word = by_id.get(first)
        prev = before.get(first)
        if i == 0 or prev is None or r["id"].split(".")[2:] == ["1", "s1"] or HEBREW_PARAGRAPH.search(prev["after"]) or (
                word and word["text"][:1].isupper() and word["lemma"][:1].islower()
                and prev["after"].strip().endswith(".")):
            starts.append(r["id"])
    return starts


@functools.lru_cache(maxsize=None)
def word_uses():
    """Every dictionary form in the translated sentences, with the verses it
    is in, in canonical order: the reader's "elsewhere" list for a word. As
    JSON, and its URL with a content hash, so a deploy is never served an old
    copy. Pages fetch it only when a reader taps a word."""
    uses = {}
    for book, chapter in chapters():
        records, words = load_chapter(book, chapter)
        lemma = {w["id"]: w["lemma"] for ws in words.values() for w in ws}
        verse_of = {w["id"]: vid for vid, ws in words.items() for w in ws}
        for r in records:
            for token in r["source"]["tokens"]:
                verse = verse_of.get(token)
                if token in lemma and verse:
                    uses.setdefault(lemma[token], set()).add(verse)
    # A chapter's records need not come in verse order (a passage the
    # manuscripts place differently), so sort each list.
    uses = {k: sorted(v, key=lambda vid: refs.parse(vid).sort_key()) for k, v in uses.items()}
    text = json.dumps(uses, ensure_ascii=False, separators=(",", ":"))
    return text, f"/word-uses.json?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


@functools.cache
def headings():
    """Section headings by the record they stand above (data/headings/, one
    file per book), each in the languages it has, with curly quotes. A
    heading over a sentence that shares its NIV verse with the sentence
    before (Hebrew Numbers 26:1, whose verse begins with 25:19's "After the
    plague") stands over the verse's first sentence instead."""
    out = {}
    for path in sorted((ROOT / "data" / "headings").glob("*.json")):
        for rid, h in json.loads(path.read_text(encoding="utf-8"))["headings"].items():
            out[heading_record(rid)] = {lang: curl(text, lang) for lang, text in h.items()}
    return out


def heading_record(rid):
    """The record a heading written over rid stands over (headings())."""
    r = record_by_id(rid)
    if r is None:
        return rid
    ref = refs.parse(r["refs"][0])
    # Only where two of our verses are one NIV verse: a heading over a
    # verse's second sentence (Philippians 4:5), or over the first of them
    # (a psalm title's first verse), stays.
    same = [x for x in chapter_records(ref.book, ref.chapter) if x["refs"][0] == r["refs"][0]]
    if same[0]["source_refs"][0] == r["source_refs"][0]:
        return rid
    if ref.verse == 1:
        # The verse opens an NIV chapter (Hebrew Numbers 25:19 + 26:1 are NIV
        # 26:1): the heading goes over all of it.
        return same[0]["id"]
    # The verse ends an NIV chapter (Hebrew 1 Samuel 20:42 + 21:1 are NIV
    # 20:42): the heading goes over the verse after it, NIV 21:1.
    order = chapter_records(ref.book, ref.chapter) + chapter_records(ref.book, ref.chapter + 1)
    ids = [x["id"] for x in order]
    after = [x for x in order[ids.index(rid) + 1:] if x["refs"][0] != r["refs"][0]]
    return after[0]["id"] if after else rid


@functools.cache
def summaries():
    """Chapter summaries by (book, chapter) (data/summaries/, one file per
    book, keyed by the chapter number readers see), each in the languages it has."""
    return {(path.stem, int(ch)): {lang: curl(text, lang) for lang, text in s.items()}
            for path in sorted((ROOT / "data" / "summaries").glob("*.json"))
            for ch, s in json.loads(path.read_text(encoding="utf-8"))["summaries"].items()}


def chapter_summary(book, chapter, records, lang):
    """The chapter's summary paragraph, or "" if it has none to show. Like a
    heading, a summary is shown in the language the text is shown in: the
    page's, or English where no sentence has the page's language yet (the
    whole chapter then reads in English)."""
    summary = summaries().get((book, chapter), {})
    shown = lang if any(lang in r["renderings"] for r in records) else "en"
    if shown not in summary:
        return ""
    text = link_entities(html.escape(summary[shown]), shown) if shown == lang else html.escape(summary[shown])
    return f'<p class="chapter-summary"{lang_attr(shown, lang)}>{text}</p>'


# The parts of the Bible, each with its own tint and emblem (web/style.css,
# [data-part]): on book tiles, book pages, chapter pages, passage cards and
# plan cards. Acts and Revelation are named by their book.
PARTS = (("law", "GEN", "DEU"), ("history", "JOS", "EST"), ("wisdom", "JOB", "SNG"),
         ("prophets", "ISA", "MAL"), ("gospels", "MAT", "JHN"), ("acts", "ACT", "ACT"),
         ("letters", "ROM", "JUD"), ("revelation", "REV", "REV"))
PART_OF = {code: key for key, first, last in PARTS
           for code in refs.BOOK_CODES[refs.BOOK_CODES.index(first):refs.BOOK_CODES.index(last) + 1]}


def part_attr(book):
    """ data-part="..." for a book, which sets its part's tint."""
    return f' data-part="{PART_OF[book]}"'


def part_name(book, lang):
    """The name of a book's part in lang: Acts and Revelation are their own."""
    key = PART_OF[book]
    if key in ("acts", "revelation"):
        return BOOK_NAMES["ACT" if key == "acts" else "REV"][lang]
    return catalog(lang)["book_page"]["part_" + key]


def chapter_book_link(book, lang):
    """Under a chapter: a link to its book's introduction, where
    the book has one in lang."""
    if lang not in book_languages(book):
        return ""
    return (f'<p class="chapter-book"><a href="{url(lang, book_url(book))}">'
            f'{t(lang, "reader.about_book", book=html.escape(BOOK_NAMES[book][lang]))}&nbsp;{forward(lang)}</a></p>')


@functools.lru_cache(maxsize=None)
def chapter_set():
    """chapters() as a set, read once: a page that asks whether a chapter
    exists must not read all of content/ again, as chapters() does."""
    return frozenset(chapters())


def chapters():
    """Every (book, chapter) with content, in canonical order. Read once per
    build (_chapters): it parses all of content/ (about 4 s), and a build
    asked for it 25 times or more."""
    return list(_chapters())


@functools.cache
def _chapters():
    found = set()
    # Every book, or for the backend's tests a few (owb/subset.py).
    for path in subset.content_files(ROOT / "content"):
        for r in json.loads(path.read_text(encoding="utf-8"))["records"]:
            for v in versification.reader_ids_of(r["refs"]):
                ref = refs.parse(v)
                found.add((ref.book, ref.chapter))
    return tuple(sorted(found, key=lambda bc: refs.Ref(bc[0], bc[1], 1).sort_key()))


class Passage(NamedTuple):
    """One chapter with content: its records, and whether every verse of the
    chapter in the word extract is translated. name is the English one;
    chapter_name gives it in another language."""
    book: str
    chapter: int
    url: str
    name: str
    records: list
    verses: int
    complete: bool


@functools.lru_cache(maxsize=None)
def passages():
    """Every chapter with content, in canonical order. Built once per build;
    the header, Read page, home page, footer and reader all list it."""
    out = []
    for b, c in chapters():
        records = chapter_records(b, c)
        verses = len(own_verses(records, c))
        total = sum(refs.parse(v).chapter == c for v in chapter_verses(b, c))
        out.append(Passage(b, c, chapter_url(b, c), chapter_name(records, b, c), records,
                           verses, verses == total))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def passages_in(lang):
    """The chapters with sentences in lang, each holding only those
    sentences: a chapter is complete in lang only if every sentence of it
    is in lang. Cached for the language being built (release_language_caches):
    every chapter page asks for it several times (reader_passages, books,
    drafted_chapters), and each call went through all the records again,
    about 46% of the English pages stage on 2026-11-29."""
    out = []
    for p in passages():
        records = [r for r in p.records if lang in r["renderings"]]
        if len(records) == len(p.records):
            out.append(p)
        elif records:
            out.append(p._replace(records=records, verses=len(own_verses(records, p.chapter)),
                                  complete=False))
    return tuple(out)


def books(lang=None):
    """The books with content, in canonical order, as (book, [Passage]);
    with lang, only the books and chapters with sentences in lang."""
    grouped = {}
    for p in (passages() if lang is None else passages_in(lang)):
        grouped.setdefault(p.book, []).append(p)
    return list(grouped.items())


def book_progress(book, chapters_, lang="en"):
    """"All 4 chapters translated" / "2 of 21 chapters" / "1 chapter,
    translated" (Philemon): a book's progress."""
    done = sum(p.complete for p in chapters_)
    total = BOOK_CHAPTERS[book]
    key = "progress.one" if total == 1 else "progress.complete" if done == total else "progress.chapters"
    return done, total, t(lang, key, done=done, total=total)


def chapter_pills(chaps, lang="en", current=None, total=None):
    """A pill per chapter, linked; a dashed one for a chapter only partly
    translated, and the current chapter marked. Given the book's number of
    chapters, the ones not yet translated are shown too, greyed out."""
    def pill(p):
        return (f'<a class="chap{"" if p.complete else " part"}" href="{url(lang, p.url)}"'
                f'{" aria-current=page" if p.chapter == current else ""} '
                f'title="{html.escape(chapter_name(p.records, p.book, p.chapter, lang))}">{p.chapter}</a>')
    if total is None:
        return "".join(pill(p) for p in chaps)
    have = {p.chapter: p for p in chaps}
    missing = t(lang, "reader.not_translated")
    return "".join(pill(have[n]) if n in have else
                   f'<span class="chap none" title="{missing}" aria-label="{n}: {missing}">{n}</span>'
                   for n in range(1, total + 1))


def read_label(lang):
    """The chapter lists' word for a chapter read to the end, which
    web/site.js adds to the ones this browser has read (owb.done)."""
    return f' data-read="{html.escape(catalog(lang)["reader.ui"]["chapter_read"])}"'


def meter(done, total):
    """A progress meter, done of total (decorative: the text says it too)."""
    return f'<span class="meter" aria-hidden="true"><span style="width:{100 * done / total:.0f}%"></span></span>'


def chapter_url(book, chapter):
    return f"/{book.lower()}/{chapter}/"


def own_verses(records, chapter):
    """The verses of this chapter the records cover; a record that runs on
    into the next chapter (John 7:53-8:1) does not count its verses there."""
    return {v for r in records for v in r["refs"] if refs.parse(v).chapter == chapter}


def chapter_book(book, lang="en"):
    """The book's name before a chapter number: "Psalm" in "Psalm 23"."""
    return CHAPTER_NAMES.get(book, BOOK_NAMES[book])[lang]


def chapter_title(records, book, chapter, lang="en"):
    verses = [refs.parse(v).verse for v in own_verses(records, chapter)]
    return f"{chapter_book(book, lang)} {chapter}:{min(verses)}–{max(verses)}"


def chapter_name(records, book, chapter, lang="en"):
    """What the site calls a passage: "Philippians 2" for a whole chapter,
    "John 1:1–18" for part of one. (Share cards keep chapter_title.)"""
    total = len(chapter_verses(book, chapter))
    verses = own_verses(records, chapter)
    return f"{chapter_book(book, lang)} {chapter}" if len(verses) == total else chapter_title(records, book, chapter, lang)


def text_lang(record, lang):
    """The language a record is shown in on a page in lang: lang if the
    record has it yet, otherwise English, which runs ahead of the others."""
    return lang if lang in record["renderings"] else "en"


def lang_attr(text_language, lang):
    """A lang attribute for text that is not in the page's language."""
    return f' lang="{text_language}"' if text_language != lang else ""


def transliterated(verse_words, source):
    """A verse's words for the reader, each with its transliteration
    (owb.translit) for the word panel's Transliteration setting. Hebrew is
    transliterated morpheme by morpheme, in one style for the whole Old
    Testament; MACULA's own column has gaps and is not used."""
    if source == "hbo":
        latin = translit.hebrew_words(verse_words)
    else:
        latin = {w["id"]: translit.greek(w["text"]) for w in verse_words}
    return [{**{k: v for k, v in w.items() if k != "transliteration"}, "translit": latin[w["id"]]}
            for w in verse_words]


def footnote_letter(n):
    """The reader's footnote letters: a..z, then aa, ab, ... (n from 0)."""
    out = ""
    n += 1
    while n > 0:
        out = chr(97 + (n - 1) % 26) + out
        n = (n - 1) // 26
    return out


def footnote_decisions(r, lang):
    """A record's decisions with a footnote, in the reader's order: its
    meaning decisions, then lang's Balanced rendering decisions."""
    meaning = [d for d in r["decisions"] if d["layer"] == "meaning"]
    rendering = [d for d in r["decisions"] if d["layer"] != "meaning"
                 and d.get("language") == lang and "B" in d.get("levels", [])]
    return [d for d in meaning + rendering if d.get("footnote")]


def verse_range(r, chapter):
    """A record's verses as reader.js's verseRange() writes them: "12",
    "12\u201313", or "7:53\u20138:1" across a chapter break."""
    ends = [refs.parse(r["refs"][0]), refs.parse(r["refs"][-1])]
    across = ends[0].chapter != ends[1].chapter
    names = [f"{e.chapter}:{e.verse}" if across or e.chapter != chapter else str(e.verse) for e in ends]
    return names[0] if names[0] == names[1] else f"{names[0]}\u2013{names[1]}"


@functools.lru_cache(maxsize=None)
def book_notes(book, lang):
    """A book's decision notes translated into lang and still current
    (data/notes/<lang>/<BOOK>.json, owb/notes.py), with curly quotes:
    {record id: {decision id: {"choice", "alternatives", "reason"}}}. A
    stale note, whose English changed after it was translated, is left
    out, so the English shows until it is translated again."""
    if lang == "en":
        return {}
    return {rid: {did: {"choice": note_refs(smart_quotes(n["choice"]), lang, rid, did),
                        "alternatives": [note_refs(smart_quotes(a), lang, rid, did) for a in n["alternatives"]],
                        "reason": note_refs(smart_quotes(n["reason"]), lang, rid, did)} for did, n in ds.items()}
            for rid, ds in owb_notes.current_notes(lang, book).items()}


def page_notes(records, lang):
    """The translated notes (book_notes) of a page's records."""
    out = {}
    for r in records:
        got = book_notes(r["id"].split(".")[0], lang).get(r["id"])
        if got:
            out[r["id"]] = got
    return out


@functools.lru_cache(maxsize=None)
def article_links():
    """data/article_links.json: (words, verses, slug) for each lemma entry,
    words a frozenset of (Strong's number, lemma) that must all be among a
    decision's words and verses a frozenset (or None for anywhere); and
    {category: slug} for decisions linked by category."""
    data = json.loads((ROOT / "data" / "article_links.json").read_text(encoding="utf-8"))
    lemmas = [(frozenset((w["strong"], w["lemma"]) for w in e["words"]),
               frozenset(e["verses"]) if e.get("verses") else None, e["article"]) for e in data["lemmas"]]
    return lemmas, {c["category"]: c["article"] for c in data["categories"]}


def decision_article(r, d, words_by_id):
    """The slug of the article a decision's note links to, or None: the
    first lemma entry (data/article_links.json) whose words are all among
    the decision's words, in its verses if it names any; else the entry for
    the decision's category."""
    lemmas, categories = article_links()
    mine = {(word_strong(w), w["lemma"]) for w in (words_by_id.get(t) for t in d["tokens"]) if w}
    verses = set(r.get("source_refs", r["refs"]))   # the file numbers verses as content/ does
    for need, where, slug in lemmas:
        if need <= mine and (where is None or where & verses):
            return slug
    return categories.get(d["category"])


def note_articles(records, words, lang):
    """{record id: {decision id: {"url", "title", "lang"}}}: the article
    each decision shown on a page in lang links to (decision_article), in
    lang where it is translated."""
    by_id = {w["id"]: w for ws in words.values() for w in ws}
    out = {}
    for r in records:
        for d in r["decisions"]:
            if d["language"] not in (None, lang):
                continue
            slug = decision_article(r, d, by_id)
            link = article_link(slug, lang) if slug else None
            if link:
                out.setdefault(r["id"], {})[d["id"]] = link
    return out


def note_html(d, lang, translated=None):
    """A footnote's text as reader.js's noteText() writes it: the choice,
    the alternatives, and whether it is uncertain. Decisions are written in
    English. Given translated, the note in lang (page_notes), its words
    replace the English; otherwise, on another language's page, the words
    say they are English (the labels between them are in the page's
    language)."""
    ui = catalog(lang)["reader.ui"]
    if translated:
        d = {**d, **translated}

    def words(text):
        text = html.escape(markup.render(text), quote=False)
        return (f'<span lang="en">{text}</span>' if d["layer"] == "meaning" and lang != "en"
                and not translated else text)

    out = words(d["choice"])
    alts = d.get("alternatives", [])
    if alts:
        label = "fn_other" if d["category"] == "text_variant" else "fn_or" if d.get("uncertain") else "also"
        out += ". " + html.escape(ui[label], quote=False) + words("; ".join(alts))
    if d.get("uncertain"):
        out += f" ({html.escape(ui['uncertain'], quote=False)})"
    return out + "."


def chapter_notes(records, chapter, lang="en", words=None):
    """The notes section under the chapter, with its footnotes listed as
    reader.js's drawNotes() first lists them. Written into the page so the
    footnotes are there without JavaScript (and for crawlers and AI search,
    which mostly read a page as served); the reader redraws the section in
    place."""
    esc = html.escape
    label = f'aria-label="{esc(t(lang, "reader.notes"))}"'
    notes = [(r, d) for r in records for d in footnote_decisions(r, lang)]
    if not notes:
        return f'<section class="notes" id="notes" {label} hidden></section>'
    translated = page_notes(records, lang)
    linked = note_articles(records, words or {}, lang)

    def more(r, d):
        """"Read the article" after a note whose words have one."""
        a = linked.get(r["id"], {}).get(d["id"])
        if not a:
            return ""
        attr = f' lang="{a["lang"]}"' if a["lang"] != lang else ""
        return (f' <a class="note-article" href="{esc(a["url"])}">'
                f'{esc(catalog(lang)["reader.ui"]["note_article"], quote=False)} '
                f'<span{attr}>{esc(a["title"], quote=False)}</span> {html.unescape(forward(lang))}</a>')
    why_label = esc(catalog(lang)["compare.ui"]["why"], quote=False)

    def why(r, d):
        """The decision's reason, folded under the note: the reasoning the
        site exists to show, in the page as served, so search engines and
        AI answers read it too (the reader opens it in its panel)."""
        own = translated.get(r["id"], {}).get(d["id"], {}).get("reason")
        reason = own or d.get("reason")
        if not reason:
            return ""
        attr = ' lang="en"' if not own and lang != "en" else ""
        return (f'<details class="note-why"><summary>{why_label}</summary>'
                f'<p{attr}>{esc(markup.render(reason), quote=False)}</p></details>')
    items = "".join(f'<li><span class="note"><span class="note-mark">{footnote_letter(i)}</span>'
                    f'<span class="note-ref">{esc(verse_range(r, chapter))}</span>'
                    f'<span class="note-text">{note_html(d, lang, translated.get(r["id"], {}).get(d["id"]))}'
                    f'</span>{more(r, d)}</span>{why(r, d)}</li>'
                    for i, (r, d) in enumerate(notes))
    heading = esc(catalog(lang)["reader.ui"]["notes"], quote=False)
    return (f'<section class="notes" id="notes" {label}><div class="notes-head">'
            f'<h2>{heading}</h2></div><ol>{items}</ol></section>')


def section_id(record, chapter):
    """The id of the section a heading over record opens: "s" and the
    verse it starts at ("s16", or "s7-53" in the chapter before)."""
    ref = refs.parse(record["refs"][0])
    return f"s{ref.verse}" if ref.chapter == chapter else f"s{ref.chapter}-{ref.verse}"


def chapter_text(records, chapter, paragraphs, disputed_info, lang="en", verse_pages=None):
    """The chapter as reader.js's drawText() first draws it: Balanced, every
    setting at its default, headings shown, Study view. Written into the
    page so it has its text without JavaScript (and for crawlers); the
    reader redraws the same markup in place. Each sentence is in lang, or
    in English while it has no lang yet (text_lang). verse_pages is {verse
    number as shown: its page's address}: those numbers link to the verse's
    page, so each verse page has a link from its chapter."""
    verse_pages = verse_pages or {}
    def verse_of(vid):
        ref = refs.parse(vid)
        return str(ref.verse) if ref.chapter == chapter else f"{ref.chapter}:{ref.verse}"

    def marker_verse(r, n):
        vid = next((v for v in r["refs"] if refs.parse(v).verse == int(n)), None)
        return verse_of(vid) if vid else n

    esc = html.escape
    starts = set(paragraphs)
    disputed_ids = set(disputed_info["records"]) if disputed_info else set()
    ui = catalog(lang)["reader.ui"]
    out, para, shown, in_disputed, notes = [], None, None, False, 0

    def close():
        if para is not None:
            out.append("".join(para) + "</p>")

    for r in records:
        if (r["id"] in disputed_ids) != in_disputed:
            close()
            para = None
            in_disputed = not in_disputed
            if in_disputed:
                note = ui[disputed_info["message"]].replace("{ref}", disputed_info["ref"])
                # The reader's button to the note's reasoning, so the text
                # below does not move when it is drawn; it does nothing
                # without JavaScript, and is hidden then (chapter_page).
                why = (f'<button type="button" class="fn-pop-more">{esc(ui["fn_reasoning"], quote=False)} \u2192</button>'
                       if disputed_info["note"] else "")
                art = disputed_info["article"]
                more = (f'<a class="disputed-article" href="{esc(art["url"])}"{lang_attr(art["lang"], lang)}>'
                        f'{esc(art["title"], quote=False)}</a>' if art else "")
                out.append(f'<div class="disputed-block"><div class="disputed-note"><p>{esc(note, quote=False)}</p>{why}{more}</div>')
            else:
                out.append("</div>")
        heading = headings().get(r["id"])
        tl = text_lang(r, lang)
        hlang = next((code for code in (lang, tl) if heading and heading.get(code)), None)
        if hlang:
            close()
            para = None
            cls = "section-head" + ("" if hlang == lang else " fallback")
            # Each section has an address (#s16, from the verse it opens
            # with), the same in every language, that search results and
            # the book's outline link to.
            out.append(f'<h2 class="{cls}" id="{section_id(r, chapter)}"{lang_attr(hlang, lang)}>'
                       f'{esc(markup.render(heading[hlang]), quote=False)}</h2>')
        if para is None or heading or r["id"] in starts:
            close()
            para = ['<p class="para">']
        # Footnote letters, counted through the page as the reader counts them.
        marks = []
        for _ in footnote_decisions(r, lang):
            marks.append(footnote_letter(notes))
            notes += 1
        parts = markup.VERSE.split(r["renderings"][tl]["B"])
        verses = [(verse_of(r["refs"][0]), parts[0].lstrip())]
        verses += [(marker_verse(r, n), text) for n, text in zip(parts[1::2], parts[2::2])]
        cls = "verse" if tl == lang else "verse fallback"
        for i, (v, text) in enumerate(verses):
            # A psalm's title is verse 0, unnumbered (reader.js shownVerse).
            number = (f'<a class="vn-link" href="{esc(verse_pages[v])}">{esc(v)}</a>' if v in verse_pages
                      else esc(v))
            sup = f"<sup>{number}</sup>" if v != shown and v != "0" else ""
            # A verse's address (#v16), on its first sentence: the links
            # across the site lead there, and work before reader.js runs.
            anchor = f' id="v{esc(v)}"' if v != shown else ""
            shown = v
            fn = ""
            if marks and i == len(verses) - 1:
                fn = ('<sup class="fn" aria-hidden="true">'
                      + "".join(f'<span class="fn-mark">{m}</span>' for m in marks) + "</sup>")
            para.append(f'<span class="{cls}{" psalm-title" if v == "0" else ""}"{anchor}{lang_attr(tl, lang)} data-v="{esc(v)}" data-record="{esc(r["id"])}">'
                        f'{sup}{esc(markup.render(text), quote=False)}{fn}</span> ')
    close()
    if in_disputed:
        out.append("</div>")
    return "".join(out)


# The text each testament is translated from, for the pages' linked data.
SOURCE_TEXTS = {
    "grc": {"@type": "Book", "name": "SBL Greek New Testament (SBLGNT)", "inLanguage": "grc",
            "url": "https://github.com/LogosBible/SBLGNT"},
    "hbo": {"@type": "Book", "name": "Westminster Leningrad Codex (Open Scriptures Hebrew Bible)",
            "inLanguage": "hbo", "url": "https://github.com/openscriptures/morphhb"},
}
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"


# Render and CI clone the repository shallow (one commit), which leaves the
# sitemap with no lastmod, pages with no dateModified and /whats-new/ empty
# (all three were empty on the live site, 2026-12-10). On Render (which sets
# RENDER) or with OWB_FULL_HISTORY=1 the build first fetches the rest of the
# history: commits and trees only (blob:none), which is all `git log
# --name-only` reads, in a minute or two.
FULL_HISTORY = bool(os.environ.get("RENDER")) or os.environ.get("OWB_FULL_HISTORY") == "1"


@functools.cache
def ensure_history():
    """Fetch the rest of a shallow clone's history, where FULL_HISTORY says
    to. Says on stderr what happened; a failure leaves the clone as it was."""
    if not FULL_HISTORY:
        return
    try:
        shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return
    if shallow != "true":
        return
    for remote in ("origin", GITHUB_URL):
        try:
            subprocess.run(["git", "fetch", "--quiet", "--unshallow", "--filter=blob:none", remote, "HEAD"],
                           cwd=ROOT, capture_output=True, text=True, check=True, timeout=900)
            print(f"history: fetched the full history from {remote}", file=sys.stderr, flush=True)
            return
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            print(f"history: could not fetch from {remote}: {getattr(e, 'stderr', '') or e}",
                  file=sys.stderr, flush=True)


@functools.cache
def git_dates():
    """{path relative to the repository: the date of the last commit that
    changed it}, for the sitemap's lastmod and the linked data's
    dateModified. Empty in a shallow clone, whose history would give every
    file the date of its one commit, or where git is missing."""
    ensure_history()
    try:
        shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.strip()
        if shallow != "false":
            return {}
        log = subprocess.run(["git", "log", "--format=%x01%cs", "--name-only", "--no-renames",
                              "--", "content", "data", "articles"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return {}
    dates, day = {}, None
    for line in log.splitlines():
        if line.startswith("\x01"):
            day = line[1:]
        elif line:
            # Newest first: the first date seen for a file is its last change.
            dates.setdefault(line, day)
    return dates


def last_modified(paths):
    """The latest of the last-change dates of paths (relative to the
    repository), or None if git knows none of them."""
    found = [git_dates()[p] for p in paths if p in git_dates()]
    return max(found) if found else None


@functools.cache
def chapter_sources(book, chapter):
    """The files a chapter page is made from that change with its text: its
    passages' records, and the book's headings and summaries."""
    study = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "data" / "study").glob(f"**/{book}.json"))]
    return tuple(book_chapter_files(book).get(chapter, []) + [f"data/headings/{book}.json", f"data/summaries/{book}.json"]
                 + study)


@functools.cache
def book_chapter_files(book):
    """{chapter: the record files of a book that have a sentence in it}."""
    found = {}
    for path in sorted((ROOT / "content" / book).glob("*.json")):
        rel = path.relative_to(ROOT).as_posix()
        for ch in sorted({refs.parse(v).chapter for r in json.loads(path.read_text(encoding="utf-8"))["records"]
                          for v in versification.reader_ids_of(r["refs"])}):
            found.setdefault(ch, []).append(rel)
    return found


def chapter_ld(records, book, chapter, title, lang="en", summary=None):
    """schema.org data for a chapter page, as a script element: the chapter,
    with its summary and its sections (from the headings), as part of its
    book of the Bible, which is part of the translation."""
    source = SOURCE_TEXTS[source_language(book)]
    own = SITE_URL + url(lang, chapter_url(book, chapter))
    whole = all(lang in r["renderings"] for r in records)
    bible = {"@type": "Book", "@id": bible_id(lang), "name": SITE_NAME, "url": SITE_URL + url(lang, "/"),
             "license": CC0_URL}
    book_ld = {"@type": "Book", "name": BOOK_NAMES[book][lang], "isPartOf": bible}
    if lang in book_languages(book):
        book_ld["@id"] = book_id(book, lang)
        book_ld["url"] = SITE_URL + url(lang, book_url(book))
    data = {
        "@context": "https://schema.org",
        "@type": "Chapter",
        "@id": chapter_id(book, chapter, lang),
        "name": title,
        "url": own,
        "inLanguage": lang,
        "position": chapter,
        "isPartOf": book_ld,
        "license": CC0_URL,
        # Nothing is reviewed until a named human reviewer approves it.
        "creativeWorkStatus": "Draft" if any(r["status"] == "ai_draft" for r in records) else "Published",
        "translationOfWork": source,
        "isBasedOn": source,
    }
    if summary:
        data["description"] = summary
    sections = [{"@type": "CreativeWork", "name": markup.render(headings()[r["id"]][lang]),
                 "url": f"{own}#{section_id(r, chapter)}"}
                for r in records if whole and headings().get(r["id"], {}).get(lang)]
    if sections:
        data["hasPart"] = sections
    modified = last_modified(chapter_sources(book, chapter))
    if modified:
        data["dateModified"] = modified
    return ld_script(data)


def updated_line(paths, lang):
    """A visible "Updated 9 December 2026" from the last change to the
    files a page is made from, matching its dateModified; "" where git
    knows none."""
    modified = last_modified(paths)
    if not modified:
        return ""
    return f'<p class="fine page-updated"><time datetime="{modified}">{t(lang, "meta.updated", date=_date(modified, lang))}</time></p>'


def ld_script(data):
    """schema.org data as a script element. Every "<" is written as an
    escape, so nothing in it can close the element."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


ORGANIZATION = {"@type": "Organization", "@id": f"{SITE_URL}/#organization", "name": SITE_NAME, "url": SITE_URL}


# Stable ids for the linked data, so a verse, its chapter, its book and the
# translation join into one graph across pages: every page names the same
# node by the same @id (the page's address and a fragment).
def bible_id(lang):
    return SITE_URL + url(lang, "/") + "#bible"


def book_id(book, lang):
    return SITE_URL + url(lang, book_url(book)) + "#book"


def chapter_id(book, chapter, lang):
    return SITE_URL + url(lang, chapter_url(book, chapter)) + "#chapter"


def verse_id(vid, lang):
    return SITE_URL + url(lang, verse_page_url(vid)) + "#verse"


# The reader data that is the same on every language's page of a chapter,
# one script a chapter (chapter_shared), and the reader data that is the
# same on every chapter page of a language, one script a language
# (reader_shared). A page loads both before reader.js, which adds them to
# the page's own data. Built into every page, they were most of the site:
# the words alone were six copies of about 100 MB, and the records (each
# with every language's renderings) a copy per language of the rest.
CHAPTER_DATA_DIR = "chapter-data"


def shared_script(name, data):
    """A script that sets window.<name> to data, and a content hash for its
    URL, so a page is never paired with another deploy's copy."""
    text = (f"window.{name}="
            + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n")
    return text, hashlib.sha256(text.encode()).hexdigest()[:10]


def chapter_data_path(book, chapter, code=None):
    """chapter-data/jhn/1.js, or with a language chapter-data/jhn/1.es.js."""
    return f"/{CHAPTER_DATA_DIR}{chapter_url(book, chapter).rstrip('/')}{'.' + code if code else ''}.js"


@functools.cache
def chapter_shared(book, chapter):
    """A chapter's reader data in no language: its sentence records without
    their renderings and word links, and with only their meaning decisions
    (each language's come in chapter_language_data), the source words of
    each verse and the cross-references. As a script, and its URL."""
    records, words = load_chapter(book, chapter)
    source = source_language(book)
    text, digest = shared_script("OWB_CHAPTER", {
        "records": [{**{k: v for k, v in r.items() if k not in ("renderings", "links")},
                     "decisions": [d for d in r["decisions"] if d["language"] is None],
                     # The languages it is in, for the Worker's verse pages
                     # (a verse's page is in each language all its sentences are).
                     **({"languages": [c for c in LANGUAGES if c in r["renderings"]]} if WORKER_PAGES else {})}
                    for r in records],
        "words": {vid: transliterated(words[vid], source) for r in records for vid in r["refs"]},
        "crossrefs": chapter_crossrefs(records)})
    return text, f"{chapter_data_path(book, chapter)}?v={digest}"


def chapter_languages(records):
    """Every language any of the sentences has, in the site's order: English
    may run ahead of the others."""
    return [code for code in LANGUAGES if any(code in r["renderings"] for r in records)]


def passage_languages(records):
    """The languages every sentence of a passage has: the languages its page
    is wholly in. A page in another language reads partly in English, so it
    is offered (the language switch leads to it) but not indexed as that
    language's page (chapter_page)."""
    return [code for code in LANGUAGES if all(code in r["renderings"] for r in records)]


@functools.cache
def chapter_indexed(book, chapter, lang):
    """Whether a chapter's page in lang is indexed: whether every sentence
    of it is in lang."""
    return lang in passage_languages(load_chapter(book, chapter)[0])


def text_width(text):
    """How wide text is in search results, in Latin letters: a Chinese,
    Japanese or Korean character takes about two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def shorten(text, limit=160):
    """text cut to at most limit wide (text_width) for a meta description:
    whole while it fits, else at the last sentence end, then the last word,
    before the limit, with an ellipsis."""
    text = " ".join(text.split())
    if text_width(text) <= limit:
        return text
    cut, width = "", 0
    for c in text:
        width += text_width(c)
        if width > limit - 1:
            break
        cut += c
    for stop in (". ", "。", "। ", "። ", "! ", "? "):
        at = cut.rfind(stop)
        if at >= len(cut) // 2:
            return cut[:at + len(stop)].rstrip()
    at = cut.rfind(" ")
    return (cut[:at] if at >= len(cut) // 2 else cut).rstrip(",;:、，") + "…"


def chapter_heads(records, lang):
    """A passage's section headings in lang, as plain text, in order."""
    return [markup.render(headings()[r["id"]][lang]) for r in records
            if r["id"] in headings() and headings()[r["id"]].get(lang)]


def chapter_h1(records, title, lang):
    """A chapter's heading: its name and, quieter, its first story ("John 3:
    Jesus and Nicodemus"), as its <title> has; the name alone where the
    chapter has no heading in lang. reader.js redraws only the name."""
    heads = chapter_heads(records, lang) if all(lang in r["renderings"] for r in records) else []
    name = f'<span id="title-name">{html.escape(title)}</span>'
    if not heads:
        return name
    story = t(lang, "meta.chapter_title", title="\x00", headings=heads[0]).split("\x00", 1)[1]
    return f'{name}<span class="title-story">{html.escape(story)}</span>'


# A page title at most this long (without " · Open Word Bible") is shown
# whole in search results.
TITLE_LIMIT = 60


def chapter_page_title(records, title, lang):
    """A chapter page's <title>: its name with the stories it tells, from
    its section headings ("John 3: Jesus and Nicodemus, John points to
    Jesus"), as many as fit in TITLE_LIMIT, so a search for the story finds
    it. Only headings in lang: a page that reads in English where lang has
    no translation yet keeps its plain name."""
    heads = chapter_heads(records, lang) if all(lang in r["renderings"] for r in records) else []
    best = title
    for n in range(1, len(heads) + 1):
        candidate = t(lang, "meta.chapter_title", title=title,
                      headings=t(lang, "meta.list_join").join(heads[:n]))
        if text_width(candidate) > TITLE_LIMIT:
            break
        best = candidate
    return best


@functools.cache
def chapter_language_data(book, chapter, code):
    """A chapter in one language: each sentence's renderings, word links
    and rendering decisions in it, by sentence. As a script that adds them
    to window.OWB_TEXTS, which reader.js joins to the records, and its URL.
    A page loads its own language's (page_texts); Parallel the other's."""
    records, _ = load_chapter(book, chapter)
    data = {"renderings": {r["id"]: r["renderings"][code] for r in records if code in r["renderings"]},
            # Each sentence's verses, so the comparison page (web/compare.js)
            # can show our wording from this script alone, before the
            # chapter's records (chapter_shared) come.
            "refs": {r["id"]: r["refs"] for r in records if code in r["renderings"]},
            "links": {r["id"]: r["links"][code] for r in records if code in r.get("links", {})},
            # Furigana over kanji (data/furigana/), as ranges into each rendering.
            "ruby": {r["id"]: r["ruby"][code] for r in records if code in r.get("ruby", {})},
            "decisions": {r["id"]: mine for r in records
                          if (mine := [d for d in r["decisions"] if d["language"] == code])}}
    text = (f'window.OWB_TEXTS=window.OWB_TEXTS||{{}};window.OWB_TEXTS["{code}"]='
            + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n")
    return text, f"{chapter_data_path(book, chapter, code)}?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


def page_texts(records, lang):
    """The languages a chapter page in lang loads with it
    (chapter_language_data): lang, and for each sentence not yet in lang the
    first language that has it, which reader.js shows instead (textLang)."""
    languages = chapter_languages(records)
    shown = {lang if lang in r["renderings"] else next(c for c in languages if c in r["renderings"])
             for r in records}
    return [code for code in languages if code in shown]


@functools.cache
def reader_shared(lang):
    """A language's reader data for every chapter: the reader's interface
    text, the book names notes link by (book_refs) and the names before a
    chapter number. As a script, and its URL."""
    text, digest = shared_script("OWB_LANG", {
        "ui": catalog(lang)["reader.ui"],
        # The Take Root link (OWBTakeRoot in web/site.js): its text.
        "memory": catalog(lang)["memory.ui"],
        # The levels' names, for Parallel's level of the other language.
        "levelNames": catalog(lang)["levels"],
        "bookRefs": book_refs(lang),
        # Names before a chapter number ("Psalm 23:1"), for "Book 1:2" links.
        "books": {b: chapter_book(b, lang) for b, _ in books()}})
    return text, f"/reader-{lang}.js?v={digest}"


def chapter_data_files():
    """{path: text} of every chapter's and every language's shared reader
    data (chapter_shared, reader_shared), the header's menus (menus_file)
    and the gear menu's and footer's shared parts (nav_script)."""
    files = {chapter_data_path(b, c).lstrip("/"): chapter_shared(b, c)[0] for b, c in chapters()}
    for b, c in chapters():
        for code in chapter_languages(load_chapter(b, c)[0]):
            files[chapter_data_path(b, c, code).lstrip("/")] = chapter_language_data(b, c, code)[0]
    files.update({f"reader-{lang}.js": reader_shared(lang)[0] for lang in LANGUAGES})
    files.update({f"nav-{lang}.js": nav_script(lang)[0] for lang in LANGUAGES})
    files.update({f"menus-{lang}.json": menus_file(lang)[0] for lang in LANGUAGES})
    return files


def chapter_stub(book, chapter, lang):
    """A chapter's page in a language that has none of its sentences yet: a
    short page that says so and leads to the English one, where the full
    page would have been English text under lang's interface (about
    95 MB of a new language's folder, before any of its text). Not indexed,
    as such pages never were; the reader's language switch, next and
    previous links and saved places still find a page here."""
    records, _ = load_chapter(book, chapter)
    esc = html.escape
    title = chapter_name(records, book, chapter, lang)
    english = chapter_url(book, chapter)
    label = (f'<span lang="en">{esc(chapter_name(records, book, chapter, "en"))}</span> · '
             f'{esc(catalog(lang)["language_names"]["en"])}')
    body = (f'<div class="prose chapter-stub"><h1>{esc(title)}</h1>'
            f'<p>{esc(catalog(lang)["reader.ui"]["not_in_language"])}</p>'
            f'<p><a class="button" href="{english}" hreflang="en">{label} {forward(lang)}</a></p></div>')
    return page(lang, title, body, path=english, current="/read/", card=og_card_chapter(book, chapter),
                alternates=passage_languages(records), indexed=False)


@functools.cache
def chapter_has(book, chapter, lang):
    """Whether any sentence of a chapter is in lang (else chapter_stub)."""
    return lang in chapter_languages(load_chapter(book, chapter)[0])


FAMILIAR = ROOT / "data" / "familiar_wordings.json"


@functools.lru_cache(maxsize=None)
def familiar_wordings():
    """{verse id: [phrase, record id, decision id]}: each famous older
    wording (data/familiar_wordings.json) that no English level of its
    verse uses and a decision on the verse names, a meaning decision
    first, then an English one."""
    out = {}
    for vid, phrase in json.loads(FAMILIAR.read_text(encoding="utf-8"))["verses"].items():
        ref = refs.parse(vid)
        if (ref.book, ref.chapter) not in chapter_set():
            continue
        rs = [r for r in chapter_records(ref.book, ref.chapter) if vid in r["refs"]]
        low = phrase.lower()
        if any(low in plain(text).lower() for r in rs for text in r["renderings"].get("en", {}).values()):
            continue
        named = [(r, d) for r in rs for d in r["decisions"] if d.get("language") in (None, "en") and low in
                 " ".join([d["choice"], d.get("reason", ""), *d.get("alternatives", [])]).lower()]
        named.sort(key=lambda rd: rd[1]["layer"] != "meaning")
        if named:
            out[vid] = [phrase, named[0][0]["id"], named[0][1]["id"]]
    return out


def reader_bars(records, lang, source, data):
    """The rows web/reader.js draws around the text, as it first draws them
    at the default settings: above it the Parallel and Interlinear tools
    (hidden) and the bar of text tools (drawUnsureToggle), and under it
    "When and where" (drawWhenWhere), as (above, below). Drawn here, they take their room before the
    first paint, so the text does not jump down when the reader starts (a
    layout shift that failed the speed budget, .github/workflows/lighthouse.yml).
    reader.js replaces each data-ssr row with its own."""
    ui = catalog(lang)["reader.ui"]

    def rt(key):  # reader.js t(): an Old Testament page's own wording first
        return ui.get(key + "_hbo", ui[key]) if source == "hbo" else ui[key]

    esc = html.escape
    rows = ['<div class="view-tools" id="view-tools" hidden></div>']
    below = ""
    when = data.get("when")
    cards = data["cards"]
    places = len({cards["tokens"][tok] for r in records for tok in r["source"]["tokens"]
                  if tok in cards["tokens"] and cards["list"][cards["tokens"][tok]].get("at")})
    if when or places:
        summary = f'<span class="ww-title">{esc(rt("when_where"))}</span>'
        body = ""
        if when:
            summary += f'<span class="ww-when" lang="en">{esc(when["name"])} \u00b7 {esc(when["years"])}</span>'
            body = (f'<p class="ww-era"><a href="{esc(when["href"])}" lang="en">{esc(when["era"])}</a>'
                    f'<span class="fine"> {esc(rt("when_rough"))}</span></p>')
        if places:
            summary += (f'<span class="ww-places">'
                        f'{esc(rt("when_place") if places == 1 else rt("when_places").replace("{n}", str(places)))}</span>')
        below = (f'<details class="when-where" id="when-where" data-ssr><summary>{summary}</summary>'
                 f'<div class="ww-body">{body}</div></details>')

    def text_lang(r):
        return lang if lang in r["renderings"] else next(code for code in data["languages"] if code in r["renderings"])
    unsure = sum(1 for r in records if any(
        d.get("uncertain") and (d["layer"] == "meaning" or (d.get("language") == lang and "B" in d.get("levels", ())))
        for d in r["decisions"]))
    voiced = bool(data.get("speakers"))
    poems = any("\\q" in text for r in records for text in r["renderings"][text_lang(r)].values())

    def tool(label, shown):
        return f'<button type="button" class="text-tool"{"" if shown else " hidden"}>{esc(label)}</button>'
    rows.append(f'<div class="unsure-bar" id="unsure-bar" data-ssr{"" if unsure or voiced or poems else " hidden"}>'
                f'{tool(rt("script_view"), voiced)}{tool(rt("echoes"), poems)}'
                f'{tool(rt("unsure_toggle").replace("{n}", str(unsure)), unsure)}</div>')
    return "\n    ".join(rows), below


def chapter_page(book, chapter, lang="en"):
    records, words = load_chapter(book, chapter)
    title = chapter_name(records, book, chapter, lang)
    # Every language any sentence has: English may run ahead of the others,
    # and the reader shows a sentence not yet translated in English.
    languages = chapter_languages(records)
    source = source_language(book)
    # What is the same on other pages comes in chapter_shared,
    # chapter_language_data and reader_shared.
    data = {"book": book, "chapter": chapter, "title": title, "lang": lang, "languages": languages,
            "source": source,
            # Each language's text, for Parallel to load the one it sets beside.
            "texts": {code: chapter_language_data(book, chapter, code)[1] for code in languages},
            "paragraphs": paragraph_starts(records, words),
            "disputed": disputed_block(records, lang),
            # The article on how manuscripts differ, from a manuscript-reading footnote.
            "variants": article_link(VARIANTS_ARTICLE, lang),
            # Images of the manuscripts this chapter's variant notes name.
            "manuscripts": chapter_manuscripts(records),
            "compare": comparison_verses(records, lang),
            "cards": word_cards(records, words, lang),
            # Decision notes translated into the page's language (data/notes/),
            # which reader.js shows instead of the English.
            "notes": page_notes(records, lang),
            # The article a note's words link to (data/article_links.json).
            "noteArticles": note_articles(records, words, lang),
            # The verses Logia has a page on, with how many commentators,
            # for the verse panel's link (reader.js logiaNote).
            "logia": logia_reader(book, chapter, lang),
            "headings": {r["id"]: headings()[r["id"]] for r in records if r["id"] in headings()},
            # Famous older English wordings the text does not use, with the
            # decision that says why (English pages only).
            "familiar": {v: f for v, f in familiar_wordings().items()
                         if lang == "en" and refs.parse(v).book == book and refs.parse(v).chapter == chapter},
            # Who speaks, where the voice changes (data/speakers/, a pilot: Job, Jeremiah).
            "speakers": speakers.labels(book, [r["id"] for r in records], lang),
            "questions": chapter_questions(book, chapter) if lang == "en" else [],
            # Study notes (data/study/), drawn under their paragraphs in the
            # Study view (reader.js drawStudy).
            "study": chapter_study(book, chapter, lang),
            # Roughly when (data/timeline.json; English pages, as the timeline is).
            "when": ({**chapter_when(book, chapter), "href": f"{TIMELINE_PATH}#{chapter_when(book, chapter)['era_id']}"}
                     if lang == "en" and chapter_when(book, chapter) else None),
            # Where previews of other verses come from (verse_files), and the
            # comparison edition for verses not translated yet: the page
            # language's, then the World English Bible.
            "compare_url": compare_url(lang),
            # Signing in to send a suggestion or question (reader.js noteBox).
            "login": url(lang, "/login/"),
            "word_url": word_url(lang),
            "verses": {"url": f"/{VERSES_DIR}/",
                       "compare": [list(COMPARISON.get(lang, COMPARISON_DEFAULT)), list(COMPARISON_DEFAULT)]}}
    # Each morphology code's description in every language, once per page.
    data["uses"] = word_uses()[1]
    # The panel's map of the places in a sentence (web/map.js, loaded when first needed).
    data["map"] = {"script": asset("map.js"), "base": basemap_file()[1]}
    # The journeys with a stop in this chapter: the panel's map links them.
    data["journeys"] = chapter_journeys(book, chapter, lang)
    data["saved"] = url(lang, "/saved/")
    # The reader shows a word's grammar in the page's language only.
    data["grammar"] = {grammar_key(w): {lang: describe(w, lang)}
                       for r in records for vid in r["refs"] for w in words[vid]}
    # "</" cannot appear inside a script element.
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    # Without JavaScript (and for crawlers) the page still has its text.
    # The verses with a page of their own, by number as shown: their
    # numbers link to it, here and as reader.js draws them (versePages).
    data["versePages"] = {str(refs.parse(vid).verse): url(lang, verse_page_url(vid))
                          for vid in chapter_verse_pages(book, chapter, lang)}
    text = chapter_text(records, chapter, data["paragraphs"], data["disputed"], lang, data["versePages"])
    # The reader's scripts stand in a <template> (#owb-after-paint), inert
    # until web/site.js runs them, in order, once the text is on screen: the
    # text is in the page, and the stylesheet and fonts its first paint waits
    # for need the connection more than ~150 KB of script does (the speed
    # budget, .github/workflows/lighthouse.yml). As plain <script src> tags
    # they still name the chapter's data for compare.js and sw.js.
    own_texts = "".join(f'<script src="{chapter_language_data(book, chapter, code)[1]}"></script>\n'
                        for code in page_texts(records, lang))
    partial = any(lang not in r["renderings"] for r in records)

    def seg(name, options):
        buttons = "".join(f'<button type="button" data-value="{v}">{label}</button>' for v, label in options)
        return f'<span class="seg" data-setting="{name}">{buttons}</span>'

    def control(key, name, options, cls=""):
        return f'<div class="control{cls}"><span>{t(lang, "reader." + key)}</span> {seg(name, options)}</div>'

    # Old Testament pages name the Hebrew where New Testament ones name the Greek.
    suffix = "_hbo" if source == "hbo" else ""
    # The Old Testament has the divine name (the LORD or Yahweh); the New
    # Testament has the title Christ (Christ or Messiah).
    if source == "hbo":
        title_setting = "divine_name"
        title_control = control("name", "divine_name", [("0", t(lang, "reader.lord")), ("1", t(lang, "reader.yahweh"))])
    else:
        title_setting = "christos"
        title_control = control("title", "christos", [("0", t(lang, "reader.christ")), ("1", t(lang, "reader.messiah"))])
    # Only where the text shown has the choice: Arabic writes one word for
    # Christ and Messiah (docs/arabic-style.md), so its pages had a switch
    # in English that changed nothing. Sentences not yet in lang show in
    # English, so their spans count.
    if not any("{{" + title_setting + ":" in text for r in records
               for text in r["renderings"].get(lang, r["renderings"].get("en", {})).values()):
        title_control = ""
    title_hint = f'<span id="hint-{title_setting}"></span>' if title_control else ""
    levels = catalog(lang)["levels"]
    # Reader settings whose control only some languages have (data/languages.json).
    own = owb_languages.settings(lang)
    plural = ("\n  " + control("plural", "plural_you", list(enumerate(own["plural_you"])))
              if "plural_you" in own else "")
    # The word for God (Chinese: 神 or 上帝) only where a passage has it.
    has_god = "god_term" in own and any("{{god_term:" in text for r in records
                                        for text in r["renderings"].get(lang, {}).values())
    god = ("\n  " + control("god_term", "god_term", list(enumerate(own["god_term"]))) if has_god else "")
    # Measures (modern or original units) only where a passage has them.
    has_units = any("{{units:" in text for r in records
                    for levels_ in r["renderings"].values() for text in levels_.values())
    units = ("\n  " + control("measures", "units", [("0", t(lang, "reader.modern")),
                                                     ("1", t(lang, "reader.original"))])
             if has_units else "")
    # Capitals for God's pronouns only where this language marks them: scripts
    # without capitals (Hindi, Japanese, Korean, Amharic) have no spans, and
    # a switch that changes nothing would only confuse.
    has_pronouns = any("{{deity_pronoun:" in text for r in records
                       for text in r["renderings"].get(lang, {}).values())
    pronouns = (control("pronouns", "deity_pronoun", [("0", t(lang, "reader.he")), ("1", t(lang, "reader.He"))])
                if has_pronouns else "")
    # Red letters only where a passage has words of Jesus marked.
    red_letter = ("\n  " + control("words_of_jesus", "red_letter", [("0", t(lang, "reader.black")),
                                                                     ("1", t(lang, "reader.red"))])
                  if any("wj" in r for r in records) else "")
    # Study notes only where the chapter has them in this language.
    study_control = ("\n  " + control("study_notes", "study_notes", [("0", t(lang, "reader.show")),
                                                                     ("1", t(lang, "reader.hide"))])
                     if chapter_study(book, chapter, lang) else "")
    # Presets set several choices at once (web/reader.js PRESETS); the
    # reader's own saved presets are drawn under them by reader.js.
    preset_buttons = "".join(f'<button type="button" data-preset="{name}">{t(lang, "reader.preset_" + name)}</button>'
                             for name in PRESETS)
    presets = (f'<div class="control presets-control"><span>{t(lang, "reader.presets")}</span> '
               f'<span class="seg" role="group" aria-label="{t(lang, "reader.presets")}">{preset_buttons}</span></div>\n'
               f'  <div class="my-presets" id="my-presets" hidden></div>')
    bars, when_where = reader_bars(records, lang, source, data)
    body = f"""
<button type="button" class="settings-toggle" id="settings-toggle" aria-expanded="false" aria-controls="settings">
  <span>{t(lang, "reader.settings")}</span> <span class="settings-summary" id="settings-summary"></span>
</button>
<div class="settings" id="settings">
<div class="controls">
  {control("level", "level", [(code, levels[code]) for code in "LBR"])}
  <div class="wording-wrap">
  <button type="button" class="wording-toggle" id="wording-toggle" aria-expanded="false" aria-controls="wording">
    <span class="wording-label">{t(lang, "reader.wording")}</span> <span class="wording-summary" id="wording-summary"></span>
  </button>
  <div class="wording" id="wording">
  {presets}
  {control("gender", "gender", [("0", t(lang, "reader.inclusive")), ("1", t(lang, "reader.traditional"))])}
  {title_control}
  {pronouns}{god}{units}{plural}
  {control("headings", "headings", [("0", t(lang, "reader.show")), ("1", t(lang, "reader.hide"))])}
  {control("crossrefs", "crossrefs", [("0", t(lang, "reader.show")), ("1", t(lang, "reader.hide"))])}{red_letter}{study_control}
  </div>
  </div>
  {control("view", "view", [("0", t(lang, "reader.study")), ("1", t(lang, "reader.reading")),
                            ("2", t(lang, "reader.parallel")), ("3", t(lang, "reader.interlinear"))], " view-control")}
  {control("verse_numbers", "verse_numbers", [("1", t(lang, "reader.show")), ("0", t(lang, "reader.hide"))], " numbers-control")}
</div>
<p class="hint"><span id="hint-presets"></span> <span id="hint-level"></span> <span id="hint-gender"></span> {title_hint} <span id="hint-deity_pronoun"></span> <span id="hint-units"></span> <span id="hint-plural_you"></span> <span id="hint-god_term"></span> <span id="hint-headings"></span> <span id="hint-crossrefs"></span> <span id="hint-red_letter"></span> <span id="hint-view"></span> <span id="hint-verse_numbers"></span></p>
</div>
<div class="reader">
  <article class="passage"{part_attr(book)}>
    {chapter_strip(book, chapter, lang)}
    <h1 id="title">{chapter_h1(records, title, lang)}</h1>
    {chapter_summary(book, chapter, records, lang)}
    <p class="print-only print-head" id="print-head"></p>
    <p class="sub">{t(lang, "reader.sub" + suffix)}</p>
    {view_switch(records, lang)}
    <p class="notice" id="partial"{"" if partial else " hidden"}>{html.escape(catalog(lang)["reader.ui"]["partial"]) if partial else ""}</p>
    <noscript><p class="notice">{t(lang, "reader.noscript", level=levels["B"])}</p><style>{NOSCRIPT_STYLE}</style></noscript>
    <div class="xr-margin" id="xr-margin"></div>
    {bars}
    <div class="text" id="text">{text}</div>
    {draft_notice(lang) if any(r["status"] not in APPROVED for r in records) else ""}
    {chapter_notes(records, chapter, lang, words)}
    {chapter_study_html(book, chapter, lang)}
    {chapter_crossrefs_html(records, chapter, lang)}
    {plan_bar(book, chapter, lang)}
    {chapter_turns(book, chapter, lang)}
    {when_where}
    {chapter_book_link(book, lang)}
    {verse_page_links(book, chapter, lang)}
    {chapter_passage_links(book, chapter, lang)}
    {interlinear_link(book, chapter, lang) if not partial else ""}
    {chapter_told_twice(book, chapter, lang)}
    {chapter_terms_html(book, chapter, lang)}
    {chapter_topics_html(book, chapter, lang)}
    {chapter_articles_html(book, chapter, lang)}
    {logia_chapter_html(book, chapter, lang)}
    {updated_line(chapter_sources(book, chapter), lang) if not partial else ""}
  </article>
  <aside class="panel" id="panel" aria-live="polite" tabindex="-1"></aside>
</div>
{edge_turns(book, chapter, lang)}
<script type="application/json" id="owb-data">{blob}</script>
{chapter_ld(records, book, chapter, title, lang, None if partial else summaries().get((book, chapter), {}).get(lang))}
{breadcrumb_ld(lang, book_crumbs(book, lang) + [(title, chapter_url(book, chapter))])}
<template id="owb-after-paint">
<script src="{reader_shared(lang)[1]}"></script>
<script src="{chapter_shared(book, chapter)[1]}"></script>
{own_texts}<script src="{asset("markup.js")}"></script>
<script src="{asset("reader.js")}"></script>
</template>
"""
    # The summary says what this chapter is about; the plain description
    # is the fallback, and stands where the summary is not in lang.
    summary = summaries().get((book, chapter), {}).get(lang) if not partial else None
    complete = passage_languages(records)
    return page(lang, chapter_page_title(records, title, lang), body, path=chapter_url(book, chapter),
                current="/read/",
                card=og_card_chapter(book, chapter),
                card_alt=t(lang, "meta.chapter_card_alt" + suffix, title=title,
                           verse=opening_verse(records, chapter, lang)),
                description=shorten(summary) if summary else t(lang, "meta.chapter_description" + suffix, title=title),
                alternates=complete, indexed=lang in complete,
                head=markdown_alternate(chapter_url(book, chapter), lang) if lang in complete else "",
                foot=chapter_in_languages(book, chapter, lang, complete), slim_footer=True,
                # The view a first visit has (web/reader.js firstView).
                body_class="plain numbered")


# How many cross-references of each verse the chapter page lists as links
# (the reader's margin shows them all).
STATIC_CROSSREFS = 2


def crossref_link(target, lang):
    """A cross-reference ("ROM.5.8" or "PSA.26.4-5") as a link to its
    verse's address in lang."""
    first, _, last = target.partition("-")
    ref = refs.parse(first)
    label = verse_name(ref.book, ref.chapter, ref.verse, lang) + (f"\u2013{last}" if last else "")
    href = url(lang, chapter_url(ref.book, ref.chapter)) + f"#v{ref.verse}"
    return f'<a href="{href}">{html.escape(label)}</a>'


def chapter_crossrefs_html(records, chapter, lang):
    """Under the notes: each verse's strongest cross-references as links,
    folded, in the page as served. The reader draws them all in its margin
    from its data; these are for readers without it and for crawlers, and
    tie each chapter to the passages it is read with."""
    have = chapter_set()
    rows = []
    for vid, targets in chapter_crossrefs(records).items():
        ref = refs.parse(vid)
        if ref.chapter != chapter:
            continue
        shown = [x for x in targets if (refs.parse(x.partition("-")[0]).book,
                                        refs.parse(x.partition("-")[0]).chapter) in have][:STATIC_CROSSREFS]
        if shown:
            rows.append(f'<li><a href="#v{ref.verse}">{ref.verse}</a> '
                        f'{", ".join(crossref_link(x, lang) for x in shown)}</li>')
    if not rows:
        return ""
    ui = catalog(lang)["reader.ui"]
    return (f'<details class="xr-static"><summary>{t(lang, "reader.crossrefs")}</summary>'
            f'<ol>{"".join(rows)}</ol><p class="fine">{ui["crossrefs_credit"]}</p></details>')


def chapter_crossrefs(records):
    """The cross-references of every verse on a chapter page (owb/crossrefs.py),
    by verse id, most voted first; the reader shows them in the margin."""
    out = {}
    for r in records:
        for vid in r["refs"]:
            found = crossrefs.load_reader(vid.split(".")[0]).get(vid)
            if found:
                out[vid] = found
    return out


def reader_passages(book, chapter, lang="en"):
    """The passages a reader page in lang links to: those with sentences in
    lang, or every passage on a page not yet in lang, which is shown in
    English."""
    ps = passages_in(lang)
    if any((p.book, p.chapter) == (book, chapter) for p in ps):
        return ps
    return list(passages())


# A book's introduction: data/intros/<BOOK>.md in English and
# data/intros/<lang>/<BOOK>.md in another language, each with a front
# matter block holding its summary, then Markdown as in an article. A book
# has a page (/<book>/) in each language its introduction is written in.
INTROS = ROOT / "data" / "intros"


@functools.lru_cache(maxsize=None)
def load_intro(book, lang="en"):
    """A book's introduction in lang ({"summary", "body"}), or None."""
    path = (INTROS if lang == "en" else INTROS / lang) / f"{book}.md"
    if not path.is_file():
        return None
    m = re.match(r"---\nsummary: (.*?)\n---\n(.*)", path.read_text(encoding="utf-8"), re.S)
    if not m:
        raise SystemExit(f"{path.name}: needs a front matter block with its summary")
    return {"summary": smart_quotes(m[1]), "body": m[2]}


def book_url(book):
    return f"/{book.lower()}/"


def intro_sources(book, lang):
    """The files a book's page is made from: its introduction in lang, and
    the book's headings and summaries, which its outline lists."""
    path = (INTROS if lang == "en" else INTROS / lang) / f"{book}.md"
    return (path.relative_to(ROOT).as_posix(), f"data/headings/{book}.json", f"data/summaries/{book}.json")


@functools.lru_cache(maxsize=None)
def book_languages(book):
    """The languages a book's page is built in: those its introduction is
    written in and that have some of its chapters."""
    return tuple(code for code in LANGUAGES
                 if load_intro(book, code) and any(b == book for b, _ in books(code)))


def breadcrumb_ld(lang, crumbs):
    """schema.org data for the trail to a page: (name, path) pairs from the
    home page down, the page itself last."""
    return ld_script({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": SITE_URL + url(lang, path)}
        for i, (name, path) in enumerate(crumbs, 1)]})


def collection_ld(lang, name, path, body, within=None):
    """schema.org data for an index page (topics, people and places, the
    glossary, journeys, plans, the verses of the day): a CollectionPage
    whose ItemList is the pages its body links to, in order, under within
    (default: the index's own path), so search engines and answer engines
    read it as a list of those pages rather than a page of links."""
    own = url(lang, path)
    prefix = url(lang, within or path)
    seen = []
    for href in re.findall(r'href="(/[^"#?]*)[#?"]', body):
        if (href.startswith(prefix) and href.endswith("/") and href not in (own, url(lang, "/"))
                and href not in seen):
            seen.append(href)
    if not seen:
        return ""
    return ld_script({"@context": "https://schema.org", "@type": "CollectionPage", "name": name,
                      "url": SITE_URL + own, "inLanguage": lang,
                      "isPartOf": {"@id": SITE_URL + url(lang, "/") + "#website"},
                      "mainEntity": {"@type": "ItemList", "numberOfItems": len(seen), "itemListElement": [
                          {"@type": "ListItem", "position": i, "url": SITE_URL + h}
                          for i, h in enumerate(seen, 1)]}})


# Hubs for each testament and each part of the Bible (/books/gospels/):
# what people search for ("books of the New Testament") and a level in
# the trail between Read and a book.
BOOK_GROUPS = (("old-testament", "ot", tuple(refs.OT_CODES)), ("new-testament", "nt", tuple(refs.BOOK_CODES[39:])),
               *((key, key, tuple(code for code, part in PART_OF.items() if part == key))
                 for key in ("law", "history", "wisdom", "prophets", "gospels", "letters")))


def group_name(lang, key):
    return catalog(lang)["book_groups"][key]


def book_group_url(slug):
    return f"/books/{slug}/"


def book_group_of(book):
    """The part a book's trail goes through: its part, or for Acts and
    Revelation (parts of their own) the New Testament."""
    return next((g for g in BOOK_GROUPS[2:] if book in g[2]), BOOK_GROUPS[1])


def book_group_languages(slug):
    codes = next(g[2] for g in BOOK_GROUPS if g[0] == slug)
    return tuple(lang for lang in LANGUAGES if any(b in codes for b, _ in books(lang)))


def book_group_page(slug, lang="en"):
    """A testament or part of the Bible: its books in order, each with the
    summary from its introduction, and the other groups."""
    esc = html.escape
    _, key, codes = next(g for g in BOOK_GROUPS if g[0] == slug)
    title = group_name(lang, key)
    items = []
    for book, _ in books(lang):
        if book not in codes:
            continue
        intro = load_intro(book, lang) if lang in book_languages(book) else None
        about = f'<span class="outline-summary">{esc(intro["summary"])}</span>' if intro else ""
        items.append(f'<li{part_attr(book)}><a href="{book_href(book, lang)}">{esc(BOOK_NAMES[book][lang])}</a>{about}</li>')
    others = " · ".join(f'<a href="{url(lang, book_group_url(s))}">{esc(group_name(lang, k))}</a>'
                        for s, k, _ in BOOK_GROUPS if s != slug and lang in book_group_languages(s))
    path = book_group_url(slug)
    body = f"""
<article class="article">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, "/read/")}">{t(lang, "read.title")}</a></p>
<h1>{esc(title)}</h1>
<p class="dek">{group_name(lang, "dek").replace("{n}", str(len(items)))}</p>
</header>
<ol class="book-outline book-group">{"".join(items)}</ol>
<p class="verse-pages">{others}</p>
</article>
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, "read.title"), "/read/"), (title, path)])}
"""
    body += collection_ld(lang, title, path, body, within="/")
    return page(lang, title, body, path=path, current="/read/", description=group_name(lang, "dek").replace("{n}", str(len(items))),
                translated=book_group_languages(slug))


def book_crumbs(book, lang):
    """The trail to a book: the home page, Read, its part of the Bible, then
    the book where it has a page."""
    slug, key, _ = book_group_of(book)
    crumbs = [(SITE_NAME, "/"), (t(lang, "read.title"), "/read/"), (group_name(lang, key), book_group_url(slug))]
    if lang in book_languages(book):
        crumbs.append((BOOK_NAMES[book][lang], book_url(book)))
    return crumbs


def book_page(book, lang="en"):
    """A book: its introduction, an outline of its chapters from the section
    headings, and the articles that read it. Like the translation, the
    introduction is a draft until a named reviewer has checked it."""
    intro = load_intro(book, lang)
    ui = catalog(lang)["book_page"]
    name = BOOK_NAMES[book][lang]
    chaps = dict(books(lang))[book]
    outline = []
    for p in chaps:
        href = url(lang, chapter_url(book, p.chapter))
        # Each heading links to its section of the chapter (chapter_text).
        heads = [f'<a href="{href}#{section_id(r, p.chapter)}">'
                 f'{html.escape(markup.render(headings()[r["id"]][lang]))}</a>'
                 for r in p.records if r["id"] in headings() and headings()[r["id"]].get(lang)]
        sections = f'<span class="outline-heads">{" · ".join(heads)}</span>' if heads else ""
        # What the chapter is about, so the outline reads as a summary of
        # the whole book.
        summary = summaries().get((book, p.chapter), {}).get(lang)
        about = f'<span class="outline-summary">{html.escape(summary)}</span>' if summary else ""
        outline.append(f'<li><a href="{href}">'
                       f'{html.escape(ui["chapter"].replace("{n}", str(p.chapter)))}</a>{sections}{about}</li>')
    articles = [a for a in sorted(load_articles(lang), key=lambda a: a["order"])
                if any(b == book for b, _, _ in a["passages"])]
    more = (f'<section class="more" aria-labelledby="book-articles-h"><h2 id="book-articles-h">'
            f'{html.escape(ui["articles"].replace("{book}", name))}</h2>'
            f'<ul class="a-grid">{article_list(articles, lang)}</ul></section>' if articles else "")
    body = f"""
<div class="book-layout"{part_attr(book)}>
<article class="article book-intro">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, "/read/")}">{t(lang, "read.title")}</a> · <a class="part-tag" href="{url(lang, book_group_url(book_group_of(book)[0]))}">{html.escape(part_name(book, lang))}</a></p>
<h1>{html.escape(name)}</h1>
<p class="dek">{display(intro["summary"])}</p>
<p class="notice">{ui["draft"]}</p>
<p class="actions"><a class="button" href="{url(lang, chapter_url(book, chaps[0].chapter))}">{ui["start"]}&nbsp;{forward(lang)}</a>
<a class="button ghost" href="{url(lang, edition_url(book))}">{catalog(lang)["edition"]["read"]}</a></p>
</header>
{book_overview(book, chaps, lang)}
<div class="article-body">
{link_entities(article_html(intro["body"], None, lang, lang), lang)}
</div>
{book_study_outline(book, lang)}
<section aria-labelledby="book-chapters-h">
<h2 id="book-chapters-h">{ui["chapters"]}</h2>
<ol class="book-outline">{"".join(outline)}</ol>
</section>
{book_words_html(book, lang)}
</article>
</div>
{more}
{book_ld(book, lang, intro, chaps)}
{intro_faq_ld(book, lang, intro)}
{breadcrumb_ld(lang, book_crumbs(book, lang))}
"""
    return page(lang, ui["title"].replace("{book}", book_title_name(book, lang)), body, path=book_url(book), current="/read/",
                description=intro["summary"], translated=book_languages(book))


@functools.lru_cache(maxsize=None)
def book_core_words(book):
    """The fewest dictionary forms that make up half of a book's words in
    the original, most frequent first: [(lemma, count)], and the book's
    word count."""
    counts, total = {}, 0
    for b, chapter in chapters():
        if b != book:
            continue
        for ws in reader_chapter_words(book, chapter).values():
            for w in ws:
                if not w.get("lemma"):
                    continue
                counts[w["lemma"]] = counts.get(w["lemma"], 0) + 1
                total += 1
    out, seen = [], 0
    for lemma, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if seen * 2 >= total:
            break
        out.append((lemma, n))
        seen += n
    return out, total


BOOK_WORDS_SHOWN = 60


def book_words_html(book, lang):
    """A book page's core vocabulary (book_core_words): each word with its
    commonest English gloss and count, linking to its word page in English."""
    core, total = book_core_words(book)
    if not core or len(core) > BOOK_WORDS_SHOWN:
        return ""
    ui = catalog(lang)["book_page"]
    entries = word_entries()
    source = source_language(book)
    items = []
    for lemma, n in core:
        e = entries.get(lemma)
        gloss = e["g"][0][0] if e and e.get("g") else ""
        word = f'<span class="cw-lemma" lang="{e["lang"] if e else source}">{html.escape(lemma)}</span>'
        if e and word_has_page(e):
            word = f'<a href="{word_path(lemma)}">{word}</a>'
        items.append(f'<li>{word} <span class="cw-gloss"{lang_attr("en", lang)}>{html.escape(gloss)}</span>'
                     f' <span class="cw-n">{n}</span></li>')
    name = BOOK_NAMES[book][lang]
    return (f'<section class="core-words" aria-labelledby="core-words-h">'
            f'<h2 id="core-words-h">{ui["words_title"].replace("{n}", str(len(core))).replace("{book}", html.escape(name))}</h2>'
            f'<p class="fine">{ui["words_note"].replace("{total}", str(total))}</p>'
            f'<ol class="core-word-list">{"".join(items)}</ol></section>')
# Reading speed for a book's reading time: words a minute, or characters a
# minute for languages written without spaces between words.
READ_WPM = 200
READ_CPM = {"zh": 400, "ja": 450, "th": 900}


def reading_minutes(records, lang):
    """About how long the Balanced text of these sentences takes to read
    in lang (English where a sentence is not translated yet)."""
    words = chars = 0
    for r in records:
        text = plain(r["renderings"].get(lang, r["renderings"].get("en", {})).get("B", ""))
        words += len(text.split())
        chars += len(re.sub(r"\s", "", text))
    return chars / READ_CPM[lang] if lang in READ_CPM else words / READ_WPM


@functools.lru_cache(maxsize=None)
def terms_by_chapter():
    """{(book, chapter): {term_key: uses}} from term_uses()."""
    out = {}
    for key, uses in term_uses().items():
        for u in uses:
            for v in u.verses:
                ref = refs.parse(v)
                counts = out.setdefault((ref.book, ref.chapter), {})
                counts[key] = counts.get(key, 0) + 1
    return out


def term_chips(keys, lang):
    """Key terms as chips: the lemma and its sense in lang, to its page."""
    chips = []
    for key in keys:
        term = validate.KEY_TERMS[key]
        sense, sense_lang = term_sense(term, lang)
        chips.append(f'<li><a class="term-chip" href="{url(lang, term_path(term))}">{term_lemma(term)} '
                     f'<span{lang_attr(sense_lang, lang)}>{html.escape(sense)}</span></a></li>')
    return f'<ul class="term-chips">{"".join(chips)}</ul>'


def chapter_terms_html(book, chapter, lang):
    """A chapter's key terms, most used first, linking to their pages."""
    counts = terms_by_chapter().get((book, chapter))
    if not counts:
        return ""
    keys = sorted(counts, key=lambda k: -counts[k])[:8]
    return (f'<section class="chapter-terms" aria-labelledby="chapter-terms-h">'
            f'<h2 class="label" id="chapter-terms-h">{catalog(lang)["book_page"]["chapter_terms"]}</h2>'
            f'{term_chips(keys, lang)}</section>')


@functools.lru_cache(maxsize=None)
def entities_by_book():
    """{book: [(verses named in, path, entity)]} for people and places with
    pages (entities()), most named first."""
    out = {}
    for path, e in entities()[0].items():
        if e["kind"] not in ("person", "place"):
            continue
        counts = {}
        for v in e["verses"]:
            b = refs.parse(v).book
            counts[b] = counts.get(b, 0) + 1
        for b, n in counts.items():
            out.setdefault(b, []).append((n, path, e))
    return {b: sorted(xs, key=lambda x: (-x[0], x[2]["name"])) for b, xs in out.items()}


def book_overview(book, chaps, lang):
    """A book at a glance: its chapters to scale by verses (each linked,
    named by its first heading), its reading time, its key terms and, in
    English, the people and places it names most."""
    ui = catalog(lang)["book_page"]
    band = []
    for p in chaps:
        n = len(own_verses(p.records, p.chapter))
        first = next((headings()[r["id"]][lang] for r in p.records
                      if r["id"] in headings() and headings()[r["id"]].get(lang)), "")
        label = ui["chapter"].replace("{n}", str(p.chapter)) + (f": {plain(markup.render(first))}" if first else "")
        band.append(f'<a href="{url(lang, chapter_url(book, p.chapter))}" style="flex-grow: {n}" '
                    f'title="{html.escape(label)}" aria-label="{html.escape(label)}"><span>{p.chapter}</span></a>')
    minutes = reading_minutes([r for p in chaps for r in p.records], lang)
    time = (ui["read_hours"].replace("{n}", f"{minutes / 60:.0f}") if minutes >= 90
            else ui["read_minutes"].replace("{n}", str(max(1, round(minutes)))))
    counts = {}
    for p in chaps:
        for key, n in terms_by_chapter().get((book, p.chapter), {}).items():
            counts[key] = counts.get(key, 0) + n
    terms = (f'<div><h3 class="label">{t(lang, "terms.title")}</h3>'
             f'{term_chips(sorted(counts, key=lambda k: -counts[k])[:8], lang)}</div>' if counts else "")
    named = ""
    if lang == "en":
        for kind, key in (("person", "people"), ("place", "places")):
            top = [(path, e) for _, path, e in entities_by_book().get(book, []) if e["kind"] == kind][:8]
            if top:
                links = "".join(f'<li><a href="{path}">{html.escape(e["name"])}</a></li>' for path, e in top)
                named += f'<div><h3 class="label">{ui[key]}</h3><ul class="name-chips">{links}</ul></div>'
    return (f'<section class="book-glance" aria-labelledby="book-glance-h">'
            f'<h2 class="label" id="book-glance-h">{ui["glance"]} · <span class="glance-time">{time}</span></h2>'
            f'<nav class="chapter-band{" dense" if len(chaps) > 30 else " mid" if len(chaps) > 12 else ""}" aria-label="{ui["chapters"]}">{"".join(band)}</nav>'
            f'<div class="glance-grid">{terms}{named}</div></section>')


# Other English names a book is searched by, as on its redirects
# (scripts/book_redirects.py ALSO): in its page's <title> and alternateName.
BOOK_OTHER_NAMES = {"SNG": "Song of Solomon", "REV": "Apocalypse", "ECC": "Qoheleth"}


def book_title_name(book, lang):
    """A book's name for its page's <title>, with the other name it is
    searched by in English ("Song of Songs (Song of Solomon)")."""
    name = BOOK_NAMES[book][lang]
    other = BOOK_OTHER_NAMES.get(book) if lang == "en" else None
    return f"{name} ({other})" if other else name


def book_ld(book, lang, intro, chaps):
    """schema.org data for a book's page: the book of the Bible, its
    introduction's summary, and its chapters."""
    data = {"@context": "https://schema.org", "@type": "Book", "@id": book_id(book, lang), "name": BOOK_NAMES[book][lang],
            "url": SITE_URL + url(lang, book_url(book)), "inLanguage": lang,
            "abstract": intro["summary"], "license": CC0_URL, "creativeWorkStatus": "Draft",
            "isPartOf": {"@type": "Book", "@id": bible_id(lang), "name": SITE_NAME, "url": SITE_URL + url(lang, "/"),
                         "license": CC0_URL},
            "translationOfWork": SOURCE_TEXTS[source_language(book)],
            "hasPart": [{"@type": "Chapter", "@id": chapter_id(book, p.chapter, lang), "position": p.chapter, "name": chapter_name(p.records, book, p.chapter, lang),
                         "url": SITE_URL + url(lang, chapter_url(book, p.chapter))} for p in chaps]}
    modified = last_modified(intro_sources(book, lang))
    if modified:
        data["dateModified"] = modified
    return ld_script(data)


# The questions a book's introduction answers, by its English section
# heading: each translation keeps the English sections' order.
INTRO_QUESTIONS = {"What the book is": "q_about", "Who wrote it, and when": "q_author",
                   "Who wrote them, and when": "q_author"}


def intro_sections(body):
    """An introduction's sections as (heading, text) pairs."""
    return [(m[1].strip(), m[2]) for m in re.finditer(r"^## ([^\n]*)\n(.*?)(?=^## |\Z)", body, re.M | re.S)]


def first_paragraph(text):
    """A section's opening paragraph as plain text: links read as their
    words, emphasis dropped. A quotation, list or table is not one."""
    for block in re.split(r"\n\s*\n", text.strip()):
        block = block.strip()
        if block and not block.startswith((">", "-", "*", "|", "{{", "#")):
            block = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", block)
            return smart_quotes(re.sub(r"\*\*?([^*]+)\*\*?", r"\1", " ".join(block.split())))
    return ""


def intro_questions(book, lang, intro):
    """The questions a book's introduction answers, each with its section's
    opening paragraph, which states the answer before the detail."""
    english = [h for h, _ in intro_sections(load_intro(book)["body"])]
    sections = intro_sections(intro["body"])
    if len(sections) != len(english):
        return []
    ui, name = catalog(lang)["book_page"], BOOK_NAMES[book][lang]
    out = []
    for heading, (_, text) in zip(english, sections):
        answer = first_paragraph(text)
        if heading in INTRO_QUESTIONS and answer:
            out.append((ui[INTRO_QUESTIONS[heading]].replace("{book}", name), answer))
    return out


def intro_faq_ld(book, lang, intro):
    """schema.org data for the questions a book's introduction answers."""
    qs = intro_questions(book, lang, intro)
    if not qs:
        return ""
    return ld_script({"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": lang, "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qs]})


# Verse pages: one page for each of the best-known verses (the verses of the
# day, data/verse_of_the_day.json), at /<book>/<chapter>/<verse>/, with the
# verse at all three levels, the original words and every decision behind
# it with its reasoning. People search for a verse by its reference ("John
# 3:16 meaning"), and a chapter page shows only the Balanced text, with the
# reasoning in the reader's data. The verses of the day have their page in
# every language they are wholly in; every other verse with a footnoted
# meaning decision (a question worth a note: a variant, an idiom, a
# disputed sense) has one in English, where its reasoning is written.
@functools.cache
def verse_of_the_day_ids():
    """The verses of the day that have records."""
    have = chapter_set()
    return frozenset(vid for vid in VERSES_OF_THE_DAY if (refs.parse(vid).book, refs.parse(vid).chapter) in have
                     and verse_records(vid))


@functools.cache
def verse_page_ids():
    """The verses that have a page, once each, in Bible order: the verses
    of the day, the verses with a footnoted meaning decision, the verses of
    the named passages, the most cited verses (famous_verse_ids) and the
    verses people search for that none of these has (SEARCHED_VERSES)."""
    found = set(verse_of_the_day_ids()) | famous_verse_ids() | {vid for vid in SEARCHED_VERSES if verse_records(vid)}
    for book, chapter in chapters():
        for r in chapter_records(book, chapter):
            if any(d["layer"] == "meaning" and d.get("footnote") for d in r["decisions"]):
                found.update(vid for vid in r["refs"] if refs.parse(vid).chapter == chapter)
    return sorted(found, key=lambda vid: refs.parse(vid).sort_key())


# How many of the verses other verses point to most (data/crossrefs) get a
# page of their own: the cross-reference count stands in for how often a
# verse is looked up (Matthew 5:3, Luke 15:11 had no page).
FAMOUS_VERSES = 1500
# Verses with many searches a month (the keyword list of 1 January 2027)
# that cross-references seldom point to.
SEARCHED_VERSES = ("NUM.31.17", "NUM.31.18", "ECC.10.2", "SNG.4.7", "MAT.12.31", "MAT.12.32", "ROM.3.23")
_XREF_START = re.compile(r"([1-3A-Z][A-Z0-9]{2})\.(\d+)\.(\d+)")


@functools.cache
def famous_verse_ids():
    """The verses of the named passages and the FAMOUS_VERSES verses most
    pointed to by cross-references, that have records."""
    have = chapter_set()
    counts = {}
    for path in sorted((ROOT / "data" / "crossrefs").glob("*.json")):
        for targets in json.loads(path.read_text(encoding="utf-8"))["refs"].values():
            for target in targets:
                m = _XREF_START.match(target)
                if m:
                    vid = f"{m[1]}.{int(m[2])}.{int(m[3])}"
                    counts[vid] = counts.get(vid, 0) + 1
    have_chapter = [vid for vid in sorted(counts, key=lambda v: (-counts[v], refs.parse(v).sort_key()))
                    if (refs.parse(vid).book, refs.parse(vid).chapter) in have]
    found = set(have_chapter[:FAMOUS_VERSES])
    found.update(vid for p in NAMED_PASSAGES for vid in passage_vids(p) if (p["book"], p["chapter"]) in have)
    return frozenset(vid for vid in found if verse_records(vid))


def verse_page_url(vid):
    ref = refs.parse(vid)
    return f"/{ref.book.lower()}/{ref.chapter}/{ref.verse}/"


# A chapter at its Literal and Readable levels, each a page of its own that
# the Worker draws (WORKER_PAGES): "John 3 in easy-to-read English" and "John
# 3, word for word" are searches of their own, and the texts differ, so each
# is indexed. The chapter's own page is its Balanced text; its level control
# stays a setting.
LEVEL_PATHS = {"L": "literal", "R": "readable"}


def level_page_url(book, chapter, level):
    return f"{chapter_url(book, chapter)}{LEVEL_PATHS[level]}/"


def has_level_pages(book, chapter, lang):
    """Whether a chapter has Literal and Readable pages in lang: every
    chapter wholly in lang where the Worker draws them, else the most cited
    English chapters, built here (static_level_page)."""
    if WORKER_PAGES:
        return chapter_indexed(book, chapter, lang)
    return lang == "en" and (book, chapter) in static_level_chapters()


# Without the Worker, this many of the chapters other verses point to most
# get static Literal and Readable pages: "John 3 word for word" and "Psalm 23
# in easy English" are searches of their own.
STATIC_LEVEL_CHAPTERS = 100


@functools.cache
def static_level_chapters():
    have = chapter_set()
    counts = {}
    for path in sorted((ROOT / "data" / "crossrefs").glob("*.json")):
        for targets in json.loads(path.read_text(encoding="utf-8"))["refs"].values():
            for target in targets:
                m = _XREF_START.match(target)
                if m and (m[1], int(m[2])) in have:
                    counts[(m[1], int(m[2]))] = counts.get((m[1], int(m[2])), 0) + 1
    ranked = sorted(counts, key=lambda c: (-counts[c], refs.BOOK_CODES.index(c[0]), c[1]))
    return frozenset([c for c in ranked if chapter_indexed(c[0], c[1], "en")][:STATIC_LEVEL_CHAPTERS])


def static_level_page(book, chapter, level, lang="en"):
    """A chapter at its Literal or Readable level as a page of its own, for
    builds without the Worker: its sections' headings and its verses,
    numbered, at that level with the default settings. The same page as
    cloudflare/render.js levelPage, in a plainer setting."""
    records, _ = load_chapter(book, chapter)
    name = chapter_name(records, book, chapter, lang)
    lp = catalog(lang)["level_page"]
    names = catalog(lang)["levels"]
    title = lp[f"title_{level}"].replace("{chapter}", name)
    path = level_page_url(book, chapter, level)
    heads = {r["id"]: markup.render(headings()[r["id"]][lang]) for r in records
             if headings().get(r["id"], {}).get(lang)}
    done, parts, para, first = set(), [], [], ""
    for r in records:
        if r["id"] in heads:
            if para:
                parts.append(f'<p>{" ".join(para)}</p>')
                para = []
            parts.append(f'<h2>{html.escape(heads[r["id"]])}</h2>')
        for vid in r["refs"]:
            if vid in done or refs.parse(vid).chapter != chapter:
                continue
            done.add(vid)
            text = verse_levels(vid, lang).get(level)
            if not text:
                continue
            n = refs.parse(vid).verse
            number = (f'<a class="vn-link" href="{url(lang, verse_page_url(vid))}">{n}</a>'
                      if vid in verse_page_ids() and lang in verse_page_languages(vid) else str(n))
            para.append(f"<sup>{number}</sup>{html.escape(text, quote=False)}")
            first = first or text
    if para:
        parts.append(f'<p>{" ".join(para)}</p>')
    other = [f'<a href="{url(lang, level_page_url(book, chapter, c))}">{html.escape(names[c])}</a>'
             for c in LEVEL_PATHS if c != level]
    other.append(f'<a href="{url(lang, chapter_url(book, chapter))}">{html.escape(names["B"])}</a>')
    source = SOURCE_TEXTS[source_language(book)]
    ld = ld_script({"@context": "https://schema.org", "@type": "Chapter", "@id": f"{SITE_URL}{url(lang, path)}#chapter",
                    "name": title, "url": SITE_URL + url(lang, path), "inLanguage": lang, "license": CC0_URL,
                    "creativeWorkStatus": "Draft", "version": names[level],
                    "workExample": {"@id": chapter_id(book, chapter, lang)},
                    "translationOfWork": source, "isBasedOn": source})
    body = f"""
<article class="edition level-page" lang="{lang}">
<header class="edition-head">
<p class="eyebrow"><a href="{url(lang, chapter_url(book, chapter))}">{html.escape(name)}</a></p>
<h1>{html.escape(title)}</h1>
<p class="dek">{html.escape(lp[f"dek_{level}"], quote=False)}</p>
<p class="notice">{catalog(lang)["verse_page"]["draft"]}</p>
<p class="level-pages">{lp["links"]} {" ".join(other)}</p>
</header>
<div class="edition-text"><div class="ed-body">
{"".join(parts)}
</div></div>
<p class="actions"><a class="button" href="{url(lang, chapter_url(book, chapter))}?level={level}">{lp["study"]}&nbsp;{forward(lang)}</a></p>
</article>
{ld}
{breadcrumb_ld(lang, book_crumbs(book, lang) + [(name, chapter_url(book, chapter)), (title, path)])}
"""
    return page(lang, title, body, path=path, current="/read/", translated=(lang,),
                description=shorten(f"{title}: {first}"), card=og_card_chapter(book, chapter))


def level_page_links(book, chapter, lang):
    """Under a chapter wholly in lang: links to it at the other levels."""
    if not has_level_pages(book, chapter, lang):
        return ""
    names = catalog(lang)["levels"]
    links = " ".join(f'<a href="{url(lang, level_page_url(book, chapter, code))}">{html.escape(names[code])}</a>'
                     for code in LEVEL_PATHS)
    return f'<p class="level-pages">{catalog(lang)["level_page"]["links"]} {links}</p>'


def verse_records(vid):
    """The records with a sentence in a verse."""
    ref = refs.parse(vid)
    return [r for r in chapter_records(ref.book, ref.chapter) if vid in r["refs"]]


@functools.cache
def verse_page_languages(vid):
    """The languages its page is built in: for a verse of the day, every
    language all its sentences are in; for another verse, English if they
    are in it (see verse_page_ids)."""
    rs = verse_records(vid)
    langs = tuple(code for code in LANGUAGES if all(code in r["renderings"] for r in rs))
    if vid in verse_of_the_day_ids():
        return langs
    return tuple(code for code in langs if code == "en")


@functools.cache
def chapter_verse_languages(book, chapter):
    """{verse id: the languages every sentence of it is in} for a chapter's
    own verses, in reading order: the languages the Worker draws its page
    in (WORKER_PAGES)."""
    out = {}
    for r in chapter_records(book, chapter):
        for vid in r["refs"]:
            if refs.parse(vid).chapter == chapter:
                have = set(r["renderings"])
                out[vid] = have if vid not in out else out[vid] & have
    return {vid: tuple(code for code in LANGUAGES if code in have) for vid, have in out.items()}


def verse_languages(vid):
    """The languages a verse has a page in: built (verse_page_languages),
    or with WORKER_PAGES, drawn by the Worker in every language it is in."""
    if not WORKER_PAGES:
        return verse_page_languages(vid)
    ref = refs.parse(vid)
    return chapter_verse_languages(ref.book, ref.chapter).get(vid, ())


def chapter_verse_pages(book, chapter, lang):
    """The verses of a chapter with a page in lang, in order."""
    if WORKER_PAGES:
        return [vid for vid, langs in chapter_verse_languages(book, chapter).items() if lang in langs]
    return [vid for vid in verse_pages_in_chapter(book, chapter) if lang in verse_page_languages(vid)]


def verse_levels(vid, lang):
    """{level: the verse's text at that level in lang}, at the default
    settings, its sentences joined."""
    out = {}
    for r in verse_records(vid):
        for level, text in record_verses(r).get(vid, {}).get(lang, {}).items():
            text = plain(text)
            out[level] = f"{out[level]} {text}" if level in out else text
    return out


def verse_ref_name(vid, lang):
    """A verse's reference in lang: "John 3:16", "Psalm 23:1"."""
    ref = refs.parse(vid)
    return f"{chapter_book(ref.book, lang)} {ref.chapter}:{ref.verse}"


@functools.cache
def verse_pages_in_chapter(book, chapter):
    """The verses of a chapter that have a page, by verse number."""
    return [vid for vid in verse_page_ids() if refs.parse(vid).book == book and refs.parse(vid).chapter == chapter]


def verse_page_links(book, chapter, lang):
    """Under a chapter: links to the pages of its verses that have one."""
    # With every verse a page (WORKER_PAGES), every verse number links to
    # one, and the chapter links its Literal and Readable pages instead.
    if WORKER_PAGES:
        return level_page_links(book, chapter, lang)
    vids = chapter_verse_pages(book, chapter, lang)
    levels = level_page_links(book, chapter, lang)
    if not vids:
        return levels
    links = " ".join(f'<a href="{url(lang, verse_page_url(vid))}">{html.escape(verse_ref_name(vid, lang))}</a>'
                     for vid in vids)
    return f'<p class="verse-pages">{catalog(lang)["verse_page"]["in_chapter"]} {links}</p>{levels}'


def verse_decision_html(d, own, lang, tag="h3"):
    """One decision on a verse page: the choice, whether it is uncertain,
    the alternatives and the reason. own is its translation into lang
    (data/notes/), if any; a meaning decision not translated, and every
    reason not translated, is marked as English."""
    esc = html.escape
    ui = catalog(lang)["compare.ui"]
    english = ' lang="en"' if lang != "en" else ""
    shown = {**d, **(own or {})}
    choice_attr = english if d["layer"] == "meaning" and not own else ""
    reason_attr = english if not (own and own.get("reason")) else ""
    # Headed by the question it answers ("Why "the Word was God", not ...?"),
    # as people ask search engines and AI tools.
    q = owb_languages.READING[lang]["quotes"]
    vui = catalog(lang)["verse_page"]
    choice = f'<strong{choice_attr}>{q.format(esc(markup.render(shown["choice"]), quote=False))}</strong>'
    if shown.get("alternatives"):
        alt = f'<span{choice_attr}>{q.format(esc(markup.render(shown["alternatives"][0]), quote=False))}</span>'
        question = vui["why_not_q"].replace("{choice}", choice).replace("{alt}", alt)
    else:
        question = vui["why_q"].replace("{choice}", choice)
    out = f'<li><{tag} class="vd-choice">{question}'
    if d.get("uncertain"):
        out += f' <span class="vd-unsure">{esc(ui["uncertain"], quote=False)}</span>'
    out += f"</{tag}>"
    if shown.get("alternatives"):
        alts = "; ".join(markup.render(a) for a in shown["alternatives"])
        out += (f'<p class="vd-alts">{esc(ui["also"], quote=False)}'
                f'<span{choice_attr}>{esc(alts, quote=False)}</span></p>')
    if shown.get("reason"):
        out += f'<p class="vd-reason"{reason_attr}>{esc(markup.render(shown["reason"]), quote=False)}</p>'
    return out + "</li>"


def verse_page(vid, lang="en"):
    """A verse's page in lang (see verse_page_ids)."""
    esc = html.escape
    ref = refs.parse(vid)
    book, chapter = ref.book, ref.chapter
    records, words = load_chapter(book, chapter)
    rs = verse_records(vid)
    ui = catalog(lang)["verse_page"]
    cui = catalog(lang)["compare.ui"]
    names = catalog(lang)["levels"]
    source = source_language(book)
    suffix = "_hbo" if source == "hbo" else ""
    name = verse_ref_name(vid, lang)
    levels = verse_levels(vid, lang)
    level_rows = "".join(f'<div class="vl-row"><dt>{names[code]}</dt><dd>{esc(levels[code], quote=False)}</dd></div>'
                         for code in "BLR" if code in levels)
    gloss = ""
    if lang == "en" and len(rs) == 1 and rs[0]["refs"] == [vid] and rs[0].get("literal_gloss"):
        gloss = (f'<section class="verse-section"><h2>{ui["gloss"]}</h2>'
                 f'<p class="verse-gloss">{esc(rs[0]["literal_gloss"], quote=False)}</p></section>')
    # A Hebrew word's "after" is empty where a prefix joins the next word;
    # a Greek word's may be bare punctuation, which a space follows.
    original = "".join(w["text"] + (w.get("after", " ") if source == "hbo" or w.get("after", " ").endswith(" ")
                                    else w["after"] + " ")
                       for w in words.get(vid, [])).strip()
    direction = ' dir="rtl"' if source == "hbo" else ""
    # Where Hebrew Bibles number the verse otherwise (Malachi 4:1 is their 3:19).
    hebrew = [v for r in rs for v in r.get("source_refs", []) if vid in versification.reader_ids(v) and v != vid]
    numbering = (f'<p class="fine">{ui["hebrew_number"].format(ref=esc(verse_ref_name(hebrew[0], lang)))}</p>'
                 if hebrew and source == "hbo" else "")
    translated = page_notes(rs, lang)
    in_verse = {w["id"] for w in words.get(vid, [])}

    def about_verse(d):
        return not d.get("tokens") or bool(in_verse & set(d["tokens"]))
    meaning = "".join(verse_decision_html(d, translated.get(r["id"], {}).get(d["id"]), lang, "h4")
                      for r in rs for d in r["decisions"] if d["layer"] == "meaning" and about_verse(d))
    wording = "".join(verse_decision_html(d, translated.get(r["id"], {}).get(d["id"]), lang, "h4")
                      for r in rs for d in r["decisions"]
                      if d["layer"] != "meaning" and d.get("language") == lang and about_verse(d))
    why = ""
    if meaning or wording:
        # Headed with the question people search ("What does John 3:16
        # mean?"); the decisions under it answer it.
        why = (f'<section class="verse-section"><h2>{esc(ui["meaning_q"].format(ref=name), quote=False)}</h2>'
               + (f'<h3>{cui["meaning"]}</h3><ul class="verse-decisions">{meaning}</ul>' if meaning else "")
               + (f'<h3>{cui["wording"]}</h3><ul class="verse-decisions">{wording}</ul>' if wording else "")
               + "</section>")
    chapter_link = url(lang, chapter_url(book, chapter)) + f"#v{ref.verse}"
    # The chapter's other verse pages before and after this one, so each is
    # linked from its neighbours as well as from its chapter.
    near = chapter_verse_pages(book, chapter, lang)
    at = near.index(vid)
    turns = "".join(f'<a class="button ghost" href="{url(lang, verse_page_url(v))}" rel="{rel}">{esc(verse_ref_name(v, lang))}</a>'
                    for v, rel in ((near[at - 1] if at else None, "prev"),
                                   (near[at + 1] if at + 1 < len(near) else None, "next")) if v)
    others = verse_comparison_html(vid, lang, name)
    body = f"""
<article class="article verse-page">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, chapter_url(book, chapter))}">{esc(f"{chapter_book(book, lang)} {chapter}")}</a></p>
<h1>{esc(name)}</h1>
<p class="notice">{ui["draft"]}</p>
</header>
<dl class="verse-levels">{level_rows}</dl>
{numbering}
<section class="verse-section"><h2>{ui["original" + suffix]}</h2>
<p class="verse-original" lang="{source}"{direction}>{esc(original, quote=False)}</p></section>
{gloss}
{why}
{others}
{verse_topics_html(vid, lang)}
{verse_crossrefs_html(vid, lang)}
{logia_verse_html(vid, lang)}
<p class="actions"><a class="button" href="{chapter_link}">{cui["read"]}&nbsp;{forward(lang)}</a>
<a class="button ghost" href="{url(lang, "/compare/")}?v={vid}">{esc(cui["title"].replace("{ref}", name))}</a></p>
{f'<p class="actions verse-turns">{turns}</p>' if turns else ""}
{updated_line(chapter_sources(book, chapter), lang)}
</article>
{verse_ld(vid, lang, name, levels, rs)}
{breadcrumb_ld(lang, book_crumbs(book, lang) + [(chapter_name(records, book, chapter, lang), chapter_url(book, chapter)), (name, verse_page_url(vid))])}
"""
    return page(lang, ui["title" + suffix].format(ref=name), body, path=verse_page_url(vid), current="/read/",
                description=shorten(f"{name}: {levels.get('B', '')}") if levels.get("B")
                else ui["description" + suffix].format(ref=name),
                card=og_card_chapter(book, chapter), translated=verse_languages(vid),
                head=(markdown_alternate(verse_page_url(vid), lang) if vid in verse_page_ids() else "")
                + oembed_link(verse_page_url(vid), lang))


# The oEmbed answer for a verse page (cloudflare/worker.js oembed, so only
# where the Worker serves the site), named in the page's head for the sites
# that look for it there; cloudflare/render.js writes the same link.
def oembed_link(path, lang):
    if not WORKER_PAGES:
        return ""
    target = urllib.parse.quote(SITE_URL + url(lang, path), safe="")
    return f'\n<link rel="alternate" type="application/json+oembed" href="{html.escape(SITE_URL)}/oembed?url={html.escape(target)}">'


# Plain Markdown copies of the English chapter and verse pages, beside each
# page as index.md and named by its <link rel="alternate">: the text, its
# three levels and its reasoning without the reader's interface, for AI
# tools that quote a page (llms.txt says how to cite it). English only, to
# keep within the host's file count.
MARKDOWN_LANGS = ("en",)


def markdown_alternate(path, lang):
    """A page's <link> to its Markdown copy, where it has one."""
    if lang not in MARKDOWN_LANGS:
        return ""
    return f'\n<link rel="alternate" type="text/markdown" href="{html.escape(url(lang, path))}index.md">'


def chapter_markdown(book, chapter, lang="en"):
    """A chapter as Markdown: its headings and Balanced text, verse by verse."""
    records, _ = load_chapter(book, chapter)
    title = chapter_name(records, book, chapter, lang)
    out = [f"# {title} ({SITE_NAME}, draft)", ""]
    summary = summaries().get((book, chapter), {}).get(lang)
    if summary:
        out += [summary, ""]
    last = None
    for r in records:
        heading = headings().get(r["id"], {}).get(lang)
        if heading:
            out += [f"## {markup.flat(markup.render(heading))}", ""]
        for vid, levels in record_verses(r).items():
            text = levels.get(lang, {}).get("B")
            ref = refs.parse(vid)
            if not text or ref.chapter != chapter:
                continue
            # A verse of several sentences is one line; a psalm's title
            # (verse 0) has no number.
            if vid == last and out[-2:-1] != [""]:
                out[-2] += f" {plain(text)}"
                continue
            out += [f"**{ref.verse}** {plain(text)}" if ref.verse else plain(text), ""]
            last = vid
    out += [f"Source: {SITE_URL}{url(lang, chapter_url(book, chapter))} · CC0 1.0 (public domain)", ""]
    return "\n".join(out)


def topic_markdown(topic, lang="en"):
    """A topic page as Markdown: what the Bible says about it, passage by
    passage, in the Balanced text."""
    name = topic["names"][lang]
    answer = topic_answer(topic, lang)
    out = [f"# {topic_title(topic, lang)} ({SITE_NAME}, draft)", "",
           *([entry_plain(answer, lang), ""] if answer else []),
           topic_text(lang, "dek", name, n=len(topic["passages"])), ""]
    for ref in topic["passages"]:
        book, chapter, vids = topic_passage(ref)
        label = verse_ref_name(vids[0], lang) + (f"\u2013{refs.parse(vids[-1]).verse}" if len(vids) > 1 else "")
        text = " ".join(t_ for v in vids if (t_ := verse_levels(v, lang).get("B")))
        out += [f"## {label}", "", text, "",
                f"{SITE_URL}{url(lang, chapter_url(book, chapter))}#v{refs.parse(vids[0]).verse}", ""]
    out += [f"Source: {SITE_URL}{url(lang, topic_url(topic))} · CC0 1.0 (public domain)", ""]
    return "\n".join(out)


def article_markdown(article, lang="en"):
    """An article as Markdown: its title, summary and text as written."""
    return (f"# {article['title']} ({SITE_NAME})\n\n> {article['summary']}\n\n{article['body'].strip()}\n\n"
            f"Source: {SITE_URL}{url(lang, article_url(article))} · CC0 1.0 (public domain)\n")


def llms_full_txt():
    """/llms-full.txt: the whole English translation so far as one Markdown
    file (each wholly translated chapter's Balanced text, as its index.md),
    for AI tools that read a site's text in one fetch (https://llmstxt.org)."""
    lang = "en"
    out = [f"# {SITE_NAME}: the Balanced English text (draft)", "",
           f"> {t(lang, 'meta.description')} Public domain (CC0 1.0). Every sentence is an AI-assisted draft until "
           f"a named reviewer approves it. Guide: {SITE_URL}/llms.txt", ""]
    for book, chapter in chapters():
        if chapter_has(book, chapter, lang) and chapter_indexed(book, chapter, lang):
            out.append(chapter_markdown(book, chapter, lang).replace("\n## ", "\n### ").replace("# ", "## ", 1))
    return "\n".join(out)


def verse_markdown(vid, lang="en"):
    """A verse page as Markdown: the verse at each level, its word-for-word
    gloss and the decisions behind it."""
    names = catalog(lang)["levels"]
    levels = verse_levels(vid, lang)
    rs = verse_records(vid)
    name = verse_ref_name(vid, lang)
    out = [f"# {name} ({SITE_NAME}, draft)", ""]
    out += [f"- **{names[code]}:** {levels[code]}" for code in "BLR" if code in levels]
    gloss = rs[0].get("literal_gloss") if len(rs) == 1 and rs[0]["refs"] == [vid] else None
    if gloss:
        out += ["", f"**Word for word:** {gloss}"]
    meaning = [d for r in rs for d in r["decisions"] if d["layer"] == "meaning"]
    if meaning:
        out += ["", f"## {catalog(lang)['compare.ui']['why']}", ""]
        out += [f"- **{markup.flat(markup.render(d['choice']))}**: {markup.flat(markup.render(d.get('reason', '')))}"
                for d in meaning]
    out += ["", f"Source: {SITE_URL}{url(lang, verse_page_url(vid))} · CC0 1.0 (public domain)", ""]
    return "\n".join(out)


def verse_comparison_html(vid, lang, name):
    """A verse page's comparison: the verse in the public-domain Bibles in
    the page's language (EDITIONS), as the compare page shows them, so
    the page answers a search for the verse in another translation. For
    comparison only, never the basis of our wording."""
    esc = html.escape
    rows = "".join(f'<div class="vl-row"><dt>{esc(title)}</dt><dd>{esc(text, quote=False)}</dd></div>'
                   for code, title, elang in EDITIONS if elang == lang
                   if (text := comparison_text(code).get(vid)))
    if not rows:
        return ""
    cui = catalog(lang)["compare.ui"]
    return (f'<section class="verse-section verse-others"><h2>{esc(cui["title"].replace("{ref}", name), quote=False)}</h2>'
            f'<dl class="verse-levels">{rows}</dl></section>')


# Named passages (data/named_passages.json): well-known passages people
# search for by name ("the Lord's Prayer") or by range ("1 Corinthians
# 13:4-7"), each with a page at /<book>/<chapter>/<first>-<last>/ in every
# language the whole passage is in, and in English an address by its name
# that redirects there (moved_page; on Cloudflare, scripts/cloudflare_config.py).
NAMED_PASSAGES = json.loads((ROOT / "data" / "named_passages.json").read_text(encoding="utf-8"))["passages"]


def passage_url(p):
    return f"/{p['book'].lower()}/{p['chapter']}/{p['first']}-{p['last']}/"


def passage_vids(p):
    return [f"{p['book']}.{p['chapter']}.{v}" for v in range(p["first"], p["last"] + 1)]


def passage_records(p):
    vids = set(passage_vids(p))
    return [r for r in chapter_records(p["book"], p["chapter"]) if vids & set(r["refs"])]


@functools.cache
def passage_page_languages(pid):
    """The languages a named passage's page is built in: those every
    sentence of it is in."""
    p = next(x for x in NAMED_PASSAGES if x["id"] == pid)
    rs = passage_records(p)
    return tuple(code for code in LANGUAGES if rs and all(code in r["renderings"] for r in rs))


def passage_ref_name(p, lang):
    return f"{chapter_book(p['book'], lang)} {p['chapter']}:{p['first']}\u2013{p['last']}"


PASSAGES_PATH = "/passages/"


def passages_index_languages():
    return tuple(lang for lang in LANGUAGES if any(lang in passage_page_languages(p["id"]) for p in NAMED_PASSAGES))


def passages_index_page(lang="en"):
    """/passages/: every named passage with a page in lang, by testament
    and in Bible order, each with its reference."""
    esc = html.escape
    order = {code: i for i, code in enumerate(refs.BOOK_CODES)}
    found = sorted((p for p in NAMED_PASSAGES if lang in passage_page_languages(p["id"])),
                   key=lambda p: (order[p["book"]], p["chapter"], p["first"]))
    groups = []
    for key, codes in (("old_testament", set(refs.OT_CODES)), ("new_testament", set(refs.BOOK_CODES[39:]))):
        items = "".join(f'<li><a href="{url(lang, passage_url(p))}">{esc(p["names"].get(lang) or passage_ref_name(p, lang))}</a>'
                        f' <span class="say-ref">{esc(passage_ref_name(p, lang))}</span></li>'
                        for p in found if p["book"] in codes)
        if items:
            groups.append(f'<section><h2>{t(lang, "footer." + key)}</h2><ul class="passage-list">{items}</ul></section>')
    title = t(lang, "passages.title")
    body = f"""
<article class="article">
<header class="article-head">
<h1>{title}</h1>
<p class="dek">{t(lang, "passages.dek")}</p>
</header>
{"".join(groups)}
</article>
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (title, PASSAGES_PATH)])}
"""
    body += collection_ld(lang, title, PASSAGES_PATH, body, within="/")
    return page(lang, title, body, path=PASSAGES_PATH, current="/read/", description=t(lang, "passages.dek"),
                translated=passages_index_languages())


def passage_page(p, lang="en"):
    """A named passage's page: at each level, with its verses' numbers
    linking to their pages where they have one, the original words, and
    the meaning decisions behind it."""
    esc = html.escape
    book, chapter = p["book"], p["chapter"]
    _, words = load_chapter(book, chapter)
    vids = passage_vids(p)
    rs = passage_records(p)
    names = catalog(lang)["levels"]
    ui, cui, vui = catalog(lang)["passage_page"], catalog(lang)["compare.ui"], catalog(lang)["verse_page"]
    source = source_language(book)
    suffix = "_hbo" if source == "hbo" else ""
    ref = passage_ref_name(p, lang)
    name = p["names"].get(lang) or ref
    pages = {v for v in verse_pages_in_chapter(book, chapter) if lang in verse_page_languages(v)}

    def level_text(code):
        out = []
        for vid in vids:
            text = verse_levels(vid, lang).get(code)
            if not text:
                continue
            n = esc(str(refs.parse(vid).verse))
            number = f'<a href="{url(lang, verse_page_url(vid))}">{n}</a>' if vid in pages else n
            out.append(f"<sup>{number}</sup>{esc(text, quote=False)}")
        return " ".join(out)
    level_rows = "".join(f'<div class="vl-row"><dt>{names[code]}</dt><dd>{level_text(code)}</dd></div>'
                         for code in "BLR")
    direction = ' dir="rtl"' if source == "hbo" else ""
    original = " ".join("".join(w["text"] + (w.get("after", " ") if source == "hbo" or w.get("after", " ").endswith(" ")
                                             else w["after"] + " ") for w in words.get(vid, [])).strip()
                        for vid in vids)
    translated = page_notes(rs, lang)
    in_range = {w["id"] for vid in vids for w in words.get(vid, [])}
    meaning = "".join(verse_decision_html(d, translated.get(r["id"], {}).get(d["id"]), lang)
                      for r in rs for d in r["decisions"]
                      if d["layer"] == "meaning" and (not d.get("tokens") or in_range & set(d["tokens"])))
    why = (f'<section class="verse-section"><h2>{esc(vui["meaning_q"].format(ref=name), quote=False)}</h2>'
           f'<ul class="verse-decisions">{meaning}</ul></section>' if meaning and "meaning_q" in vui else
           f'<section class="verse-section"><h2>{cui["why"]}</h2><ul class="verse-decisions">{meaning}</ul></section>'
           if meaning else "")
    chapter_link = url(lang, chapter_url(book, chapter)) + f"#v{p['first']}"
    body = f"""
<article class="article verse-page passage-page">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, chapter_url(book, chapter))}">{esc(f"{chapter_book(book, lang)} {chapter}")}</a></p>
<h1>{esc(name)}</h1>
{f'<p class="dek">{esc(ref)}</p>' if name != ref else ""}
<p class="notice">{vui["draft"]}</p>
</header>
<dl class="verse-levels">{level_rows}</dl>
<section class="verse-section"><h2>{vui["original" + suffix]}</h2>
<p class="verse-original" lang="{source}"{direction}>{esc(original, quote=False)}</p></section>
{why}
<p class="actions"><a class="button" href="{chapter_link}">{cui["read"]}&nbsp;{forward(lang)}</a></p>
</article>
{breadcrumb_ld(lang, book_crumbs(book, lang) + [(chapter_name(load_chapter(book, chapter)[0], book, chapter, lang), chapter_url(book, chapter)), (name, passage_url(p))])}
"""
    title = ui["title"].format(name=name, ref=ref) if name != ref else vui.get("title" + suffix, vui["title"]).format(ref=ref)
    first = verse_levels(vids[0], lang).get("B", "")
    return page(lang, title, body, path=passage_url(p), current="/read/",
                description=shorten(f"{ref}: {first}") if first else vui["description" + suffix].format(ref=ref),
                translated=passage_page_languages(p["id"]))


def interlinear_link(book, chapter, lang):
    """Under an English chapter: its interlinear page (interlinear_page)."""
    if lang != "en":
        return ""
    records, _ = load_chapter(book, chapter)
    suffix = "_hbo" if source_language(book) == "hbo" else ""
    label = catalog(lang)["interlinear"]["title" + suffix].format(chapter=chapter_name(records, book, chapter, lang))
    return f'<p class="verse-pages"><a href="{url(lang, interlinear_url(book, chapter))}">{html.escape(label)}</a></p>'


def chapter_passage_links(book, chapter, lang):
    """Under a chapter: links to its named passages' pages."""
    links = " ".join(f'<a href="{url(lang, passage_url(p))}">{html.escape(p["names"].get(lang) or passage_ref_name(p, lang))}</a>'
                     for p in NAMED_PASSAGES if (p["book"], p["chapter"]) == (book, chapter)
                     and lang in passage_page_languages(p["id"]))
    return f'<p class="verse-pages">{links}</p>' if links else ""


# A chapter's interlinear page (/<book>/<chapter>/interlinear/): each verse
# word by word, the original over its transliteration and English gloss,
# each word linking to its page, and the verse in Balanced English under
# it. English only, as the glosses are.
def interlinear_url(book, chapter):
    return chapter_url(book, chapter) + "interlinear/"


def interlinear_page(book, chapter, lang="en"):
    esc = html.escape
    records, words = load_chapter(book, chapter)
    source = source_language(book)
    suffix = "_hbo" if source == "hbo" else ""
    title = chapter_name(records, book, chapter, lang)
    entries = word_entries()
    direction = ' dir="rtl"' if source == "hbo" else ""
    rows = []
    for vid in dict.fromkeys(v for r in records for v in r["refs"] if refs.parse(v).chapter == chapter):
        ws = transliterated(words.get(vid, []), source)
        if not ws:
            continue
        cells = []
        for w in ws:
            e = entries.get(w["lemma"])
            strong = entry_strong(e) if e else ""
            word = (f'<a href="{url(lang, word_path(w["lemma"]))}">{esc(strong)}</a>' if e and word_has_page(e)
                    else esc(strong))
            cells.append(f'<span class="iw"><span class="iw-g" lang="{source}">{esc(w["text"])}</span>'
                         f'<span class="iw-t">{esc(w["translit"])}</span>'
                         f'<span class="iw-e">{esc(w.get("gloss", ""))}</span>'
                         f'<span class="iw-e">{word}</span></span>')
        v = refs.parse(vid).verse
        text = verse_levels(vid, lang).get("B", "")
        rows.append(f'<section class="verse-section" id="v{v}"><h2>{esc(verse_ref_name(vid, lang))}</h2>'
                    f'<div class="interlinear"{direction}>{"".join(cells)}</div>'
                    f'<p>{esc(text, quote=False)}</p></section>')
    name = catalog(lang)["interlinear"]["title" + suffix].format(chapter=title)
    body = f"""
<article class="article interlinear-page">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, chapter_url(book, chapter))}">{esc(title)}</a></p>
<h1>{esc(name)}</h1>
<p class="notice">{catalog(lang)["verse_page"]["draft"]}</p>
</header>
<div id="worksheet" data-language="{"Hebrew" if source == "hbo" else "Greek"}" hidden></div>
{"".join(rows)}
<p class="actions"><a class="button" href="{url(lang, chapter_url(book, chapter))}">{catalog(lang)["compare.ui"]["read"]}&nbsp;{forward(lang)}</a>
<a class="button ghost" href="/classroom/?b={book}&amp;c={chapter}#worksheets">Make a worksheet</a></p>
</article>
<script src="{asset("more.js")}" defer></script>
{breadcrumb_ld(lang, book_crumbs(book, lang) + [(title, chapter_url(book, chapter)), (name, interlinear_url(book, chapter))])}
"""
    return page(lang, name, body, path=interlinear_url(book, chapter), current="/read/",
                description=catalog(lang)["interlinear"]["description"].format(chapter=title),
                translated=("en",))


# Topic pages (data/topics.json): what the Bible says about a subject people
# search for, as its passages in the page's language, each linking to its
# verse page or its place in the chapter. The choice of passages is a draft
# until a named reviewer has checked it, and each page says so.
TOPICS = json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))["topics"]


def topic_url(topic=None):
    return f"/topics/{topic['id']}/" if topic else "/topics/"


def topic_passage(ref):
    """A topic's passage ("PHP.4.6-7") as (book, chapter, [verse ids])."""
    book, chapter, verses = ref.split(".")
    first, _, last = verses.partition("-")
    return book, int(chapter), [f"{book}.{chapter}.{v}" for v in range(int(first), int(last or first) + 1)]


@functools.cache
def topic_languages(tid):
    """The languages a topic has a page in: those with a name for it and
    every verse of its passages."""
    topic = next(x for x in TOPICS if x["id"] == tid)
    vids = [v for ref in topic["passages"] for v in topic_passage(ref)[2]]
    return tuple(code for code in LANGUAGES if code in topic["names"]
                 and all(code in r["renderings"] for v in vids for r in verse_records(v)))


def topics_in(lang):
    return [x for x in TOPICS if lang in topic_languages(x["id"])]


def topic_name(topic, lang):
    name = topic["names"][lang]
    return name[:1].upper() + name[1:]


def topic_title(topic, lang):
    """A topic page's title and heading: its own, worded as people ask
    ("What is the gospel?"), or "Bible verses about anxiety"."""
    return topic.get("titles", {}).get(lang) or topic_text(lang, "page_title", topic["names"][lang])


def topic_answer(topic, lang):
    """The plain answer that opens a topic's page, in an entry's markup, or ""."""
    return topic.get("answer", {}).get(lang, "")


def topic_text(lang, key, name, **values):
    """The topics catalog's text key about a topic named name. Russian's
    "о" becomes "об" before a vowel ("об одиночестве"), as the catalog
    can't know which names start with one."""
    text = catalog(lang)["topics"][key]
    if lang == "ru" and name[:1].lower() in "аоуэиы":
        text = text.replace("о {topic}", "об {topic}")
    return text.format(topic=name, **values)


RELATED_TOPICS = 10


def related_topics(topic, lang):
    """The topics in lang most like topic, for the foot of its page: those
    sharing the most verses, then the most chapters; then, if that leaves
    few, the topics next to it in the file. The index lists them all."""
    def chapters_of(x):
        return {ref.rsplit(".", 1)[0] for ref in x["passages"]}

    def verses(x):
        return {v for ref in x["passages"] for v in topic_passage(ref)[2]}

    mine, my_chapters = verses(topic), chapters_of(topic)
    others = [x for x in topics_in(lang) if x["id"] != topic["id"]]
    scored = [((len(mine & verses(x)), len(my_chapters & chapters_of(x))), x) for x in others]
    near = [x for score, x in sorted(scored, key=lambda p: (-p[0][0], -p[0][1])) if any(score)]
    if len(near) < RELATED_TOPICS:
        at = next((i for i, x in enumerate(TOPICS) if x["id"] == topic["id"]), 0)
        order = sorted(others, key=lambda x: abs(TOPICS.index(x) - at))
        near += [x for x in order if x not in near][:RELATED_TOPICS - len(near)]
    return near[:RELATED_TOPICS]


def topic_page(topic, lang="en"):
    esc = html.escape
    ui = catalog(lang)["topics"]
    name = topic["names"][lang]
    title = topic_title(topic, lang)
    answer = topic_answer(topic, lang)
    items = []
    for ref in topic["passages"]:
        book, chapter, vids = topic_passage(ref)
        first = refs.parse(vids[0]).verse
        label = verse_ref_name(vids[0], lang) + (f"\u2013{refs.parse(vids[-1]).verse}" if len(vids) > 1 else "")
        named = next((p for p in NAMED_PASSAGES if passage_vids(p) == vids and lang in passage_page_languages(p["id"])), None)
        if named:
            href = url(lang, passage_url(named))
        elif len(vids) == 1 and vids[0] in verse_page_ids() and lang in verse_page_languages(vids[0]):
            href = url(lang, verse_page_url(vids[0]))
        else:
            href = url(lang, chapter_url(book, chapter)) + f"#v{first}"
        text = " ".join(t_ for v in vids if (t_ := verse_levels(v, lang).get("B")))
        items.append(f'<li class="topic-passage"><h2><a href="{esc(href)}">{esc(label)}</a></h2>'
                     f'<p>{esc(text, quote=False)}</p>'
                     f'<p class="fine"><a href="{url(lang, chapter_url(book, chapter))}#v{first}">'
                     f'{catalog(lang)["compare.ui"]["read"]}&nbsp;{forward(lang)}</a></p></li>')
    others = " · ".join(f'<a href="{url(lang, topic_url(x))}">{esc(topic_name(x, lang))}</a>'
                        for x in related_topics(topic, lang))
    body = f"""
<article class="article topic-page">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, topic_url())}">{ui["title"]}</a></p>
<h1>{esc(title)}</h1>
{f'<p class="dek">{entry_text(answer, lang)}</p>' if answer else ""}
<p class="{"fine" if answer else "dek"}">{esc(topic_text(lang, "dek", name, n=len(topic["passages"])))}</p>
<p class="notice">{ui["draft"]}</p>
</header>
<ol class="topic-passages">{"".join(items)}</ol>
<section class="more"><h2>{ui["title"]}</h2><p>{others}</p></section>
</article>
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (ui["title"], topic_url()), (title, topic_url(topic))])}
"""
    first = verse_levels(topic_passage(topic["passages"][0])[2][0], lang).get("B", "")
    return page(lang, title, body, path=topic_url(topic), current="/read/", head=markdown_alternate(topic_url(topic), lang),
                description=(shorten(entry_plain(answer, lang), 320) if answer else
                             shorten(f'{topic_text(lang, "dek", name, n=len(topic["passages"]))} {first}')),
                translated=topic_languages(topic["id"]), og=[("og:type", "article")])


def topics_page(lang="en"):
    esc = html.escape
    ui = catalog(lang)["topics"]
    rows = "".join(f'<li><a class="data-card" href="{url(lang, topic_url(x))}"><span><strong>{esc(topic_name(x, lang))}</strong>'
                   f'<span>{esc(topic_text(lang, "dek", x["names"][lang], n=len(x["passages"])))}</span></span></a></li>'
                   for x in topics_in(lang))
    body = f"""
<header class="page-head">
<h1>{ui["title"]}</h1>
<p class="dek">{ui["index_dek"]}</p>
<p class="notice">{ui["draft"]}</p>
</header>
<ul class="data-cards">{rows}</ul>
"""
    have = tuple(code for code in LANGUAGES if topics_in(code))
    body += collection_ld(lang, ui["title"], topic_url(), body)
    return page(lang, ui["title"], body, path=topic_url(), current="/read/", description=ui["index_dek"],
                alternates=have, indexed=lang in have)


def verse_crossrefs_html(vid, lang):
    """On a verse page: the passages most read beside it (owb/crossrefs.py,
    most voted first), each linked to its place in its chapter.
    cloudflare/render.js versePage writes the same section."""
    targets = crossrefs.load_reader(vid.split(".")[0]).get(vid)
    if not targets:
        return ""
    links = ", ".join(crossref_link(x, lang) for x in targets)
    return (f'<section class="verse-section"><h2>{t(lang, "reader.crossrefs")}</h2>'
            f'<p class="verse-pages">{links}</p><p class="fine">{catalog(lang)["reader.ui"]["crossrefs_credit"]}</p></section>')


def verse_topics_html(vid, lang):
    """On a verse page: the topics whose passages include it."""
    found = [x for x in topics_in(lang) if any(vid in topic_passage(ref)[2] for ref in x["passages"])]
    if not found:
        return ""
    links = " · ".join(f'<a href="{url(lang, topic_url(x))}">{html.escape(topic_name(x, lang))}</a>' for x in found)
    return f'<p class="verse-pages">{catalog(lang)["topics"]["title"]}: {links}</p>'


@functools.lru_cache(maxsize=None)
def topics_by_chapter(lang):
    """{(book, chapter): [topics in lang with a passage in it]}."""
    out = {}
    for x in topics_in(lang):
        for ref in x["passages"]:
            book, chapter, _ = topic_passage(ref)
            found = out.setdefault((book, chapter), [])
            if x not in found:
                found.append(x)
    return out


def chapter_topics_html(book, chapter, lang):
    """Under a chapter: the topics that quote it, so a topic page is linked
    from the text it quotes as well as to it."""
    found = topics_by_chapter(lang).get((book, chapter))
    if not found:
        return ""
    links = " · ".join(f'<a href="{url(lang, topic_url(x))}">{html.escape(topic_name(x, lang))}</a>' for x in found)
    return f'<p class="verse-pages chapter-topics">{catalog(lang)["topics"]["title"]}: {links}</p>'


def verse_ld(vid, lang, name, levels, rs):
    """schema.org data for a verse's page: the verse as a work, its
    Balanced text, part of its chapter, translated from the source text."""
    ref = refs.parse(vid)
    source = SOURCE_TEXTS[source_language(ref.book)]
    data = {"@context": "https://schema.org", "@type": "CreativeWork", "@id": verse_id(vid, lang), "name": name,
            "url": SITE_URL + url(lang, verse_page_url(vid)), "inLanguage": lang,
            "text": levels.get("B", ""), "license": CC0_URL,
            "creativeWorkStatus": "Draft" if any(r["status"] == "ai_draft" for r in rs) else "Published",
            "isPartOf": {"@type": "Chapter", "@id": chapter_id(ref.book, ref.chapter, lang),
                         "name": f"{chapter_book(ref.book, lang)} {ref.chapter}",
                         "url": SITE_URL + url(lang, chapter_url(ref.book, ref.chapter))},
            "translationOfWork": source, "isBasedOn": source}
    modified = last_modified(chapter_sources(ref.book, ref.chapter))
    if modified:
        data["dateModified"] = modified
    return ld_script(data)


def edition_url(book):
    return f"/{book.lower()}/read/"


def edition_page(book, lang="en"):
    """The reader's edition of a book: the whole book as one continuous
    text, set like a printed book, at the reader's level and wording, with
    no verse numbers, headings, footnotes or notes. web/edition.js fetches
    each chapter's verses (verse_files) as the reader comes to it. The page
    holds no text of its own, so it is not indexed: the chapter pages are
    the book's text for search engines."""
    name = BOOK_NAMES[book][lang]
    chaps = [p.chapter for p in dict(books())[book]]
    e = catalog(lang)["edition"]
    data = {"book": book, "lang": lang, "chapters": chaps, "verses": f"/{VERSES_DIR}/",
            "chapter": e["chapter"], "failed": e["failed"], "fallback": e["fallback"],
            "levels": catalog(lang)["levels"]}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    levels = "".join(f'<button type="button" data-level="{code}">{html.escape(label)}</button>'
                     for code, label in catalog(lang)["levels"].items())
    sections = "".join(f'<section class="ed-chapter" id="c{c}" data-chapter="{c}" aria-labelledby="c{c}-h">'
                       f'<h2 class="ed-chapter-h" id="c{c}-h">{html.escape(e["chapter"].replace("{n}", str(c)))}</h2>'
                       f'<p class="ed-loading">{e["loading"]}</p></section>' for c in chaps)
    home = url(lang, book_url(book) if lang in book_languages(book) else f"/read/#{book.lower()}")
    body = f"""
<article class="edition" id="edition" lang="{lang}">
<header class="edition-head">
<p class="eyebrow"><a href="{url(lang, "/read/")}">{t(lang, "read.title")}</a> · <a href="{home}">{html.escape(name)}</a></p>
<h1>{html.escape(name)}</h1>
<p class="dek">{e["dek"]}</p>
<div class="edition-tools">
<span class="seg" role="group" aria-label="{t(lang, "reader.level")}">{levels}</span>
<a href="{url(lang, chapter_url(book, chaps[0]))}">{e["study"]}</a>
</div>
<noscript><p class="notice">{e["noscript"]}</p></noscript>
</header>
<div class="edition-text">{sections}</div>
</article>
<script type="application/json" id="edition-data">{blob}</script>
<script src="{asset("markup.js")}"></script>
<script src="{asset("edition.js")}"></script>
"""
    return page(lang, e["title"].replace("{book}", name), body, current="/read/", unlisted=edition_url(book))


def chapter_strip(book, chapter, lang="en"):
    """Above a passage: its book, how far the book has got, and a pill for
    each chapter translated so far, this one marked."""
    chaps = [p for p in reader_passages(book, chapter, lang) if p.book == book]
    name = BOOK_NAMES[book][lang]
    progress = book_progress(book, chaps, lang)[2]
    return (f'<nav class="chapstrip" aria-label="{t(lang, "reader.strip", book=name)}">'
            f'<a class="chap-book" href="{url(lang, book_url(book) if lang in book_languages(book) else f"/read/#{book.lower()}")}">'
            f'{icon(ICONS["book"], 16)}{name}</a>'
            f'<span class="chap-pills"{read_label(lang)}>{chapter_pills(chaps, lang, chapter, BOOK_CHAPTERS[book])}</span>'
            f'<button type="button" class="chap-goto" data-open-search aria-keyshortcuts="/">'
            f'{icon(ICONS["search"], 15)}{t(lang, "reader.goto")}</button>'
            f'<a class="chap-goto chap-edition" href="{url(lang, edition_url(book))}">'
            f'{icon(ICONS["book"], 15)}{catalog(lang)["edition"]["read"]}</a>'
            f'<button type="button" class="chap-goto chap-levels" id="levels-open" hidden>'
            f'{icon(ICONS["sliders"], 15)}{catalog(lang)["reader.ui"]["levels_table"]}</button>'
            f'<button type="button" class="chap-goto chap-project" id="project-start" hidden>'
            f'{icon(ICONS["sliders"], 15)}{catalog(lang)["reader.ui"]["project"]}</button>'
            f'<span class="chap-progress">{progress}</span></nav>')


def neighbours(book, chapter, lang="en"):
    """The passages before and after this one in lang, across books (None
    at the ends); see reader_passages."""
    ps = reader_passages(book, chapter, lang)
    i = next(n for n, p in enumerate(ps) if (p.book, p.chapter) == (book, chapter))
    return (ps[i - 1] if i > 0 else None), (ps[i + 1] if i + 1 < len(ps) else None)


def edge_turns(book, chapter, lang="en"):
    """Arrows at the sides of the window on wide screens, for the previous
    and next passages; the reader's arrow keys follow them (web/reader.js)."""
    prev, nxt = neighbours(book, chapter, lang)

    def arrow(p, rel, label, glyph):
        if p is None:
            return ""
        name = html.escape(chapter_name(p.records, p.book, p.chapter, lang))
        return (f'<a class="edge-turn {rel}" href="{url(lang, p.url)}" data-turn="{rel}" '
                f'aria-label="{plain_label(label)}: {name}" title="{name}">{glyph}</a>')

    return (arrow(prev, "prev", t(lang, "reader.prev"), "&lsaquo;")
            + arrow(nxt, "next", t(lang, "reader.next"), "&rsaquo;"))


def plain_label(label):
    """A button label without its arrow entity, for an aria-label."""
    return re.sub(r"\s*&[lr]arr;\s*", "", label)


def chapter_turns(book, chapter, lang="en"):
    """Below a passage: the previous and next passages, across books."""
    prev, nxt = neighbours(book, chapter, lang)

    def turn(p, rel, label):
        if p is None:
            return '<span class="turn-gap"></span>'
        # The next chapter says what it is about, where it has a summary in lang.
        about = summaries().get((p.book, p.chapter), {}).get(lang) if rel == "next" else None
        dek = f'<span class="turn-dek">{html.escape(shorten(about, 110))}</span>' if about else ""
        return (f'<a class="turn {rel}" href="{url(lang, p.url)}" rel="{rel}">'
                f'<span class="turn-label">{label}</span>'
                f'<span class="turn-name">{display(chapter_name(p.records, p.book, p.chapter, lang))}</span>{dek}</a>')

    return (f'<nav class="turns" aria-label="{t(lang, "reader.turns")}">'
            f'{turn(prev, "prev", t(lang, "reader.prev"))}{turn(nxt, "next", t(lang, "reader.next"))}</nav>')


# Passages whose place in the text is disputed, translated in [square
# brackets] (docs/john-terms.md), as (first, last, the message of the note
# set above them in reader.ui, the article that tells their story). first is
# a verse, or a sentence where the passage starts inside a verse: Mark's
# short ending follows 16:8 in the same verse. A chapter's cards quote the
# first verse outside them.
DISPUTED = (("JHN.7.53", "JHN.8.11", "disputed_note", "the-woman-caught-in-adultery"),
            ("MRK.16.8.s2", "MRK.16.20", "disputed_note_mark", "the-ending-of-mark"))


def _place(rid_or_vid):
    """Where a verse or a sentence stands, to compare with DISPUTED's ends: a
    verse stands before its sentences."""
    m = re.fullmatch(r"(.+)\.s(\d+)", rid_or_vid)
    return (refs.parse(m[1]).sort_key(), int(m[2])) if m else (refs.parse(rid_or_vid).sort_key(), 0)


def _disputed_entry(place):
    for entry in DISPUTED:
        if _place(entry[0]) <= place and place[0] <= refs.parse(entry[1]).sort_key():
            return entry
    return None


def disputed(vid):
    """True for a verse wholly inside a disputed passage."""
    return _disputed_entry(_place(vid)) is not None


def disputed_record(r):
    """The DISPUTED entry a sentence is part of, or None."""
    return _disputed_entry(_place(r["id"]))


@functools.lru_cache(maxsize=None)
def name_cards():
    """data/names.json (people, places and peoples) and data/glossary.json
    (words a reader may need explained: feasts, offerings, offices), by
    (Strong's number, lemma). Each has one or more senses; a sense with
    "verses" is the one for those verses, a sense without is the one for
    every other verse. A glossary sense's kind is "concept"."""
    cards = {}
    for name, key in (("names.json", "names"), ("glossary.json", "glossary")):
        path = ROOT / "data" / name
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            cards.update({(n["strong"], n["lemma"]): n["senses"] for n in data[key]})
    return cards


# A page of its own for each person, place, people and glossary word the
# reader's cards explain (data/names.json, data/glossary.json): its note,
# the original words it translates, where a place is, and every chapter it
# is named in. In English, and in the languages that name it (entity_local:
# Japanese from its word links, the glossary from its translated cards). A name's senses that are one
# referent share a page: the same person's note, the same place's point,
# or the same people, deity or word.
ENTITY_SECTIONS = {"names": "/names/", "glossary": "/glossary/"}
# An entity named in a single verse has no page: its card says all there is,
# and a page of one link is thin (and the site's size budget is tight).
ENTITY_MIN_VERSES = 2


def entity_section(kind):
    return "glossary" if kind == "concept" else "names"


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "x"


def card_sense(senses, vid):
    """The sense of a name card for a verse: the one listing the verse, or
    the one for every other verse."""
    # A card lists verses as content/ numbers them; vid is in reader numbering.
    ours = {vid, *versification.from_reader(vid)}
    return next((s for s in senses if ours & set(s.get("verses", []))), None) \
        or next((s for s in senses if "verses" not in s), None)


@functools.lru_cache(maxsize=None)
def entities():
    """Every entity with a page: {path: entity} in each section's order,
    and {(strong, lemma, sense index): path} for the cards. An entity is
    {"name", "kind", "note", "lemmas": [(strong, lemma)], "verses": [verse
    ids in canonical order], "where": a place's point or None}. A name used
    by two entities gets its plain slug for the one named in more verses.
    Senses of one name are one entity (Aaron in the Hebrew and the Greek)
    unless they are a located place's different sites, or a word's senses
    for different people of that name."""
    cards = name_cards()
    found = {}
    for book, chapter in chapters():
        for vid, ws in reader_chapter_words(book, chapter).items():
            for w in ws:
                key = (word_strong(w), w["lemma"])
                senses = cards.get(key)
                if not senses or validate.key_term(w["id"], w.get("strong") or ""):
                    continue
                sense = card_sense(senses, vid)
                if sense:
                    found.setdefault((*key, senses.index(sense)), []).append(vid)
    groups = {}
    for (strong, lemma, i), vids in found.items():
        sense = cards[(strong, lemma)][i]
        where = places().get(f"{strong}|{lemma}|{sense['name']}") if sense["kind"] == "place" else None
        if where:
            gkey = ("place", sense["name"], tuple(where["at"]))
        elif "verses" in sense and sum(x["name"] == sense["name"] for x in cards[(strong, lemma)]) > 1:
            # One of several people (or places) a word names: a page of its own.
            gkey = (sense["kind"], sense["name"], strong, lemma, i)
        else:
            gkey = (sense["kind"], sense["name"])
        g = groups.setdefault(gkey, {"name": sense["name"], "kind": sense["kind"], "members": [], "verses": set(),
                                     "where": where})
        g["members"].append(((strong, lemma, i), sense["note"], len(vids)))
        g["verses"].update(vids)
        g["where"] = g["where"] or where
    out, paths, by_slug = {}, {}, {}
    for g in groups.values():
        if len(g["verses"]) < ENTITY_MIN_VERSES:
            continue
        g["verses"] = sorted(g["verses"], key=lambda v: refs.parse(v).sort_key())
        by_slug.setdefault((entity_section(g["kind"]), slugify(g["name"])), []).append(g)
    for (section, slug), gs in sorted(by_slug.items()):
        gs.sort(key=lambda g: (-len(g["verses"]), refs.parse(g["verses"][0]).sort_key()))
        for n, g in enumerate(gs, 1):
            path = f"{ENTITY_SECTIONS[section]}{slug}{'' if n == 1 else f'-{n}'}/"
            members = sorted(g["members"], key=lambda m: -m[2])
            out[path] = {"name": g["name"], "kind": g["kind"], "note": members[0][1],
                         "lemmas": list(dict.fromkeys(m[0][:2] for m in members)), "verses": g["verses"],
                         "where": g["where"], "same_name": len(gs) > 1, "cards": [m[0] for m in members]}
            paths.update({m[0]: path for m in members})
    return out, paths


# The people, places, peoples and glossary words have pages in other
# languages too, wherever we know what that language calls them: from the
# entity's translated card (data/cards/<lang>/, the glossary in several
# languages), or else from how a word-linked translation (RENDERING_LANGS)
# renders its word most often. A card not yet translated keeps its English
# note, marked as English. No name, no page: an English name on a page in
# another language would answer nobody's search.
@functools.lru_cache(maxsize=None)
def entity_local(path, lang):
    """{"name", "note", "note_lang"} of an entity's page in lang, or None."""
    e = entities()[0][path]
    if lang == "en":
        return {"name": e["name"], "note": e["note"], "note_lang": "en"}
    strong, lemma, index = e["cards"][0]
    tr = sense_translation(strong, lemma, index, lang)
    if tr.get("name") and tr.get("note"):
        return {"name": tr["name"], "note": tr["note"], "note_lang": lang}
    if lang in RENDERING_LANGS:
        name = entity_rendering(path, lang)
        if name:
            return {"name": name, "note": e["note"], "note_lang": "en"}
    return None


# A Japanese link can take in the particle after a name ("キルへ", to Kir).
_JA_NAME_PARTICLE = re.compile(r"^([\u30a0-\u30ff\u30fc\u30fb]+)(?:へ|に|を|の|は|が|で|と|から|まで|より)$")

# A name's rendering must be how the text renders it in most of the verses
# that name it, so that a word that is a name only now and then (Jamin,
# "right hand") is named as the name, and a link that took in more than the
# name does not name the page.
ENTITY_RENDERING_SHARE = 0.5


@functools.cache
def name_renderings():
    """{(strong, lemma): {verse id: {language: {rendering: count}}}} for the
    words with name or glossary cards, from the Balanced text's word links
    (RENDERING_LANGS other than English)."""
    cards = name_cards()
    langs = [code for code in RENDERING_LANGS if code != "en"]
    out = {}
    for book, chapter in chapters():
        records, words = load_chapter(book, chapter)
        by_id = {w["id"]: (vid, w) for vid, ws in words.items() for w in ws}
        for r in records:
            for a in r.get("alignments", ()):
                if a.get("level") != "B" or a.get("language") not in langs:
                    continue
                key = rendering_key(a.get("target_span", ""), a["language"])
                if a["language"] == "ja":
                    key = _JA_NAME_PARTICLE.sub(r"\1", key)
                if not key:
                    continue
                for token in credited_tokens(a["tokens"], by_id):
                    vid, w = by_id[token]
                    card = (word_strong(w), w["lemma"])
                    if card in cards:
                        counts = out.setdefault(card, {}).setdefault(vid, {}).setdefault(a["language"], {})
                        counts[key] = counts.get(key, 0) + 1
    return out


def entity_rendering(path, lang):
    """How lang's text names an entity, or None (ENTITY_RENDERING_SHARE)."""
    e = entities()[0][path]
    found = name_renderings()
    counts, verses = {}, 0
    for vid in e["verses"]:
        seen = {}
        for card in e["lemmas"]:
            for key, n in found.get(card, {}).get(vid, {}).get(lang, {}).items():
                seen[key] = seen.get(key, 0) + n
        if seen:
            verses += 1
            for key in seen:
                counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    best = min(counts, key=lambda k: (-counts[k], k))
    return best if counts[best] >= ENTITY_RENDERING_SHARE * verses and counts[best] >= 2 else None


@functools.lru_cache(maxsize=None)
@functools.lru_cache(maxsize=None)
def entity_link_table(lang):
    """(pattern, {escaped name: path}) for linking the people, places and
    glossary words that have a page in lang where a text names them
    (link_entities), or None. Only names that are one entity's alone, start
    with a capital (so a common word is never taken for a name, and scripts
    without capitals are left out), are four letters or more and are not a
    book's name."""
    found = {}
    # A book's name ("Matthew", "Ruth") in an intro or article is usually
    # the book, not the person.
    books_ = {names.get(lang) for names in BOOK_NAMES.values()}
    for path, e in entities()[0].items():
        if e["kind"] not in ("person", "place", "concept") or e.get("same_name"):
            continue
        local = entity_local(path, lang)
        name = local and local["name"]
        if name and len(name) >= 4 and name[0].isupper() and not name.isupper() and name not in books_:
            found.setdefault(name, []).append(path)
    table = {html.escape(n, quote=False): ps[0] for n, ps in found.items() if len(ps) == 1}
    if not table:
        return None
    alt = "|".join(re.escape(n) for n in sorted(table, key=len, reverse=True))
    return re.compile(rf"(?<![\w&-])({alt})(?![\w-])"), table


_ANY_TAG = re.compile(r"(<[^>]+>)")


def link_entities(fragment, lang, seen=None, skip=()):
    """HTML with the first mention of each person, place and glossary word
    that has a page in lang linked to it, so the pages people search
    ("Who was Nicodemus?") are linked from the text that names them. Text
    already in a link or a heading is left alone. seen is the set of pages
    already linked on this page (shared across calls); skip names pages
    not to link (the page itself)."""
    found = entity_link_table(lang)
    if not found:
        return fragment
    pattern, table = found
    seen = set(skip) if seen is None else seen
    out, inside = [], 0
    for part in _ANY_TAG.split(fragment):
        if part.startswith("<"):
            tag = re.match(r"</?\s*([a-zA-Z0-9]+)", part)
            if tag and tag[1].lower() in ("a", "h1", "h2", "h3", "h4", "h5", "h6", "script", "style", "code"):
                inside += -1 if part.startswith("</") else (0 if part.endswith("/>") else 1)
            out.append(part)
            continue
        if inside > 0 or not part.strip():
            out.append(part)
            continue

        def one(m):
            path = table[m[1]]
            if path in seen:
                return m[0]
            seen.add(path)
            return f'<a class="ent-link" href="{url(lang, path)}">{m[0]}</a>'
        out.append(pattern.sub(one, part))
    return "".join(out)


# Pages that were one entity under two names and are now one page: the old
# address stays as a page that sends readers and crawlers to the new one.
MOVED_ENTITY_PAGES = {"/names/mary-mother-of-jesus/": "/names/mary-the-mother-of-jesus/",
                      "/names/john-mark/": "/names/mark/",
                      "/names/pontius-pilate/": "/names/pilate/"}


def moved_page(lang, to, name=None):
    """A page that has moved: a canonical link and an immediate refresh to
    its new address, which search engines treat as a permanent redirect
    (the static host has no per-page redirects), and a plain link. name,
    the new page's name ("John 3"), titles it and the link, so a crawler or
    reader that stops here sees what the page is, not only the site's name."""
    href = html.escape(url(lang, to))
    full = html.escape(SITE_URL + url(lang, to))
    title = f"{html.escape(name)} · {SITE_NAME}" if name else SITE_NAME
    return (f'<!DOCTYPE html>\n<html lang="{lang}"><head><meta charset="utf-8"><title>{title}</title>'
            f'<link rel="canonical" href="{full}">'
            f'<meta http-equiv="refresh" content="0; url={href}"></head>'
            f'<body><p><a href="{href}">{html.escape(name) if name else full}</a></p></body></html>\n')


def readable_book_paths():
    """[(readable path, its page, its name)]: each book and chapter at the lower-case
    English names people type (/john/, /john/3/, /psalm/23/,
    /1-corinthians/13/), from book_redirects.sources(); the joined forms
    (/1corinthians/) are left to the host's routes."""
    out = []
    chapters = dict(books("en"))
    found = book_redirects.sources()
    joined = {s.replace("-", "") for s in found if "-" in s}
    for slug, code in found.items():
        if slug != slug.lower() or code not in chapters or slug in joined:
            continue
        out.append((f"/{slug}/", book_url(code) if "en" in book_languages(code) else chapter_url(code, 1),
                    chapter_book(code)))
        out += [(f"/{slug}/{p.chapter}/", chapter_url(code, p.chapter), f"{chapter_book(code)} {p.chapter}")
                for p in chapters[code]]
    return out


def is_moved_page(text):
    """Whether a built page is a moved page's stub (moved_page): a canonical
    link and an instant refresh, with none of the site's header or footer."""
    return '<meta http-equiv="refresh" content="0; url=' in text[:600]


def entity_languages(path):
    """The languages an entity has a page in (entity_local)."""
    return tuple(lang for lang in LANGUAGES if entity_local(path, lang))


def entity_ld(e, path, lang="en"):
    local = entity_local(path, lang)
    kind = {"person": "Person", "place": "Place", "concept": "DefinedTerm"}.get(e["kind"], "Thing")
    data = {"@context": "https://schema.org", "@type": kind, "name": local["name"], "description": local["note"],
            "url": SITE_URL + url(lang, path), "inLanguage": lang,
            "alternateName": list(dict.fromkeys(([e["name"]] if lang != "en" else []) + [lemma for _, lemma in e["lemmas"]]))}
    if kind == "DefinedTerm":
        data["termCode"] = e["lemmas"][0][0]
        data["inDefinedTermSet"] = {"@type": "DefinedTermSet", "name": t(lang, "entities.glossary_title"),
                                    "url": SITE_URL + url(lang, "/glossary/")}
    if kind == "Place" and e["where"]:
        lon, lat = e["where"]["at"]
        data["geo"] = {"@type": "GeoCoordinates", "latitude": lat, "longitude": lon}
        if place_map_path(path, e):
            data["hasMap"] = SITE_URL + place_map_path(path, e)
    return ld_script(data)


def entity_mentions(verses, lang="en"):
    """Where an entity is named: by book, each chapter linked at the first
    verse naming it there."""
    books_ = {}
    for vid in verses:
        ref = refs.parse(vid)
        books_.setdefault(ref.book, {}).setdefault(ref.chapter, ref.verse)
    rows = []
    for book, chaps in books_.items():
        links = ", ".join(f'<a href="{url(lang, chapter_url(book, c))}#v{v}">{c}</a>' for c, v in chaps.items())
        rows.append(f"<li><b>{html.escape(chapter_book(book, lang))}</b> {links}</li>")
    return f'<ul class="ent-mentions">{"".join(rows)}</ul>'


@functools.cache
def say_names():
    """{English name: its respelling} from data/pronunciations.json (/say-it/)."""
    return {n["name"]: n["say"] for n in more_pages.pronunciations(sys.modules[__name__])}


def say_line(name):
    """An English entity page's "Say it" line, where /say-it/ has the name."""
    say = say_names().get(name)
    return (f'<p class="fine say-line"><a href="{more_pages.SAY_PATH}">Say it</a>: '
            f'<span class="say-respell">{html.escape(say)}</span></p>') if say else ""


def entity_page(path, e, lang="en"):
    if lang != "en":
        return entity_local_page(path, e, lang)
    ui = catalog(lang)["entities.ui"]
    section = entity_section(e["kind"])
    kind = catalog(lang)["reader.ui"]["card_kind"].get(e["kind"], "")
    original = ", ".join(
        f'<span lang="{source_language("GEN" if strong.startswith("H") else "MAT")}">{html.escape(lemma)}</span> '
        f'<span class="ent-strong">{html.escape(strong)}</span>' for strong, lemma in e["lemmas"])
    where = ""
    if e["where"]:
        lon, lat = e["where"]["at"]
        sure = catalog(lang)["reader.ui"]["map_sure" if e["where"]["sure"] else "map_unsure"]
        where = (f'<dt>{ui["where"]}</dt><dd>{abs(lat):.3f}\u00b0{"N" if lat >= 0 else "S"}, '
                 f'{abs(lon):.3f}\u00b0{"E" if lon >= 0 else "W"} ({sure})</dd>')
    n = len(e["verses"])
    mentions = f"""<h2>{ui["mentions_one"] if n == 1 else ui["mentions"].format(n=n)}</h2>
{entity_mentions(e["verses"], lang)}"""
    entry = entries().get(path)
    if entry:
        # A full entry: the answer first, then the facts, passages and body
        # (entry_body); the original words and every chapter still close it.
        words = entry[lang]
        body = f"""
<article class="ent-entry">
<header class="page-head ent-head">
<p class="eyebrow"><a href="{ENTITY_SECTIONS[section]}">{t(lang, f"entities.{section}_title")}</a> · {kind}</p>
<h1>{html.escape(e["name"])}</h1>
{say_line(e["name"])}
<p class="dek ent-answer">{entry_text(words["answer"], lang)}</p>
{entry_status_html(entry, lang)}
</header>
{entry_body(path, e, entry, lang)}
<section class="ent-section"><h2>{ui["original"]}</h2><dl class="ent-facts"><dt>{ui["lemmas"]}</dt><dd>{original}</dd>{where}</dl>{place_map_html(path, e, lang)}</section>
<section class="ent-section">{mentions}</section>
</article>
{entry_ld(path, e, entry, lang)}
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, f"entities.{section}_title"), ENTITY_SECTIONS[section]), (e["name"], path)])}
"""
        return page(lang, words.get("seo_title") or e["name"], body, path=path, current="/read/",
                    description=shorten(entry_plain(words["answer"], lang), 320), translated=("en",),
                    og=[("og:type", "article")])
    body = f"""
<header class="page-head ent-head">
<p class="eyebrow"><a href="{ENTITY_SECTIONS[section]}">{t(lang, f"entities.{section}_title")}</a> · {kind}</p>
<h1>{html.escape(e["name"])}</h1>
{say_line(e["name"])}
<p class="dek">{html.escape(e["note"])}</p>
</header>
<dl class="ent-facts"><dt>{ui["original"]}</dt><dd>{original}</dd>{where}</dl>
{place_map_html(path, e, lang)}
{mentions}
{entry_relations_html(path, lang)}
<p class="fine">{t(lang, "entities.draft")}</p>
{entity_ld(e, path)}
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, f"entities.{section}_title"), ENTITY_SECTIONS[section]), (e["name"], path)])}
"""
    return page(lang, entity_title(lang, e["name"], e["kind"]), body, path=path, current="/read/",
                description=shorten(e["note"]), translated=entity_languages(path), og=[("og:type", "article")],
                alternates=entity_indexed_languages(path), indexed=entity_indexed(path, lang))


def entity_title(lang, name, kind):
    """A person or place page's <title> as the question people search
    ("Who was Nicodemus in the Bible?"); peoples and gods, whose names come
    with and without "the", keep "X in the Bible"."""
    key = {"person": "entities.seo_title_person", "place": "entities.seo_title_place"}.get(kind, "entities.seo_title")
    return t(lang, key, name=name)


def entity_original_html(e):
    return ", ".join(
        f'<span lang="{source_language("GEN" if strong.startswith("H") else "MAT")}">{html.escape(lemma)}</span> '
        f'<span class="ent-strong">{html.escape(strong)}</span>' for strong, lemma in e["lemmas"])


def entity_local_page(path, e, lang):
    """An entity's page in a language other than English (entity_local):
    its name there, its note (in English until the card is translated),
    the original words, where a place is, and every chapter naming it, in
    that language's text."""
    esc = html.escape
    local = entity_local(path, lang)
    ui = catalog(lang)["entities.ui"]
    section = entity_section(e["kind"])
    kind = catalog(lang)["reader.ui"]["card_kind"].get(e["kind"], "")
    where = ""
    if e["where"]:
        lon, lat = e["where"]["at"]
        sure = catalog(lang)["reader.ui"]["map_sure" if e["where"]["sure"] else "map_unsure"]
        where = (f'<dt>{ui["where"]}</dt><dd>{abs(lat):.3f}\u00b0{"N" if lat >= 0 else "S"}, '
                 f'{abs(lon):.3f}\u00b0{"E" if lon >= 0 else "W"} ({sure})</dd>')
    n = len(e["verses"])
    count = ui["mentions_one"] if n == 1 else ui["mentions"].format(n=n)
    english = local["note_lang"] != lang
    note_attrs = ' lang="en"' + (' dir="ltr"' if lang in owb_languages.RTL else "") if english else ""
    title = t(lang, f"entities.{section}_title")
    body = f"""
<header class="page-head ent-head">
<p class="eyebrow"><a href="{url(lang, ENTITY_SECTIONS[section])}">{title}</a> · {kind}</p>
<h1>{esc(local["name"])}</h1>
<p class="dek"{note_attrs}>{esc(local["note"])}</p>
{f'<p class="fine">{catalog(lang)["reader.ui"]["notes_language"]}</p>' if english and catalog(lang)["reader.ui"].get("notes_language") else ""}
</header>
<dl class="ent-facts"><dt>{ui["original"]}</dt><dd>{entity_original_html(e)}</dd>{where}</dl>
{place_map_html(path, e, lang)}
<h2>{count}</h2>
{entity_mentions(e["verses"], lang)}
<p class="fine">{t(lang, "entities.draft")}</p>
{entity_ld(e, path, lang)}
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (title, ENTITY_SECTIONS[section]), (local["name"], path)])}
"""
    lemmas = ", ".join(lemma for _, lemma in e["lemmas"])
    description = (local["note"] if not english
                   else " · ".join(x for x in (f"{local['name']} ({lemmas})", kind, count) if x))
    return page(lang, entity_title(lang, local["name"], e["kind"]), body, path=path, current="/read/",
                description=shorten(description), translated=entity_languages(path), og=[("og:type", "article")],
                alternates=entity_indexed_languages(path), indexed=entity_indexed(path, lang))


def entity_index_languages(section):
    """The languages a section's index is built in: those with a page in it."""
    return tuple(lang for lang in LANGUAGES
                 if any(p.startswith(ENTITY_SECTIONS[section]) and lang in entity_languages(p) for p in entities()[0]))


def entity_index_page(section, lang="en"):
    """/names/ or /glossary/: every entity in the section, A to Z; a name
    shared by two entities says which is which."""
    if lang != "en":
        return entity_local_index_page(section, lang)
    items = sorted(((p, e) for p, e in entities()[0].items() if p.startswith(ENTITY_SECTIONS[section])),
                   key=lambda pe: (slugify(pe[1]["name"]), pe[0]))
    if section == "names":
        # The names shared by many people (entries(): Mary, James) list them.
        items += [(p, {"name": d["en"]["title"], "note": "", "same_name": False}) for p, d in disambiguations().items()]
        items.sort(key=lambda pe: (slugify(pe[1]["name"]), pe[0]))
    letters = {}
    for p, e in items:
        hint = f' <span class="ent-hint">{html.escape(shorten(e["note"], 70))}</span>' if e["same_name"] else ""
        letters.setdefault(slugify(e["name"])[0].upper(), []).append(f'<li><a href="{p}">{html.escape(e["name"])}</a>{hint}</li>')
    nav = " ".join(f'<a href="#l-{k}">{k}</a>' for k in letters)
    lists = "\n".join(f'<h2 id="l-{k}">{k}</h2><ul class="ent-list">{"".join(v)}</ul>' for k, v in letters.items())
    body = f"""
<header class="page-head">
<h1>{t(lang, f"entities.{section}_title")}</h1>
<p class="dek">{t(lang, f"entities.{section}_dek")}</p>
</header>
<nav class="ent-letters">{nav}</nav>
{lists}
"""
    body += collection_ld(lang, t(lang, f"entities.{section}_title"), ENTITY_SECTIONS[section], body)
    return page(lang, t(lang, f"entities.{section}_title"), body, path=ENTITY_SECTIONS[section], current="/read/",
                description=shorten(t(lang, f"entities.{section}_dek")), translated=entity_index_languages(section))


def entity_local_index_page(section, lang):
    """A section's index in a language other than English: the entities
    with a page in it, by their names there, A to Z where the names are in
    the Latin alphabet."""
    esc = html.escape
    items = sorted(((p, entity_local(p, lang)) for p in entities()[0]
                    if p.startswith(ENTITY_SECTIONS[section]) and lang in entity_languages(p)),
                   key=lambda pl: (pl[1]["name"].casefold(), pl[0]))
    letters = {}
    for p, local in items:
        first = slugify(local["name"])[:1].upper()
        letters.setdefault(first if first.isascii() and first.isalpha() else "", []).append(
            f'<li><a href="{url(lang, p)}">{esc(local["name"])}</a></li>')
    nav = " ".join(f'<a href="#l-{k}">{k}</a>' for k in letters if k)
    lists = "\n".join((f'<h2 id="l-{k}">{k}</h2>' if k else "") + f'<ul class="ent-list">{"".join(v)}</ul>'
                      for k, v in letters.items())
    title = t(lang, f"entities.{section}_title")
    body = f"""
<header class="page-head">
<h1>{title}</h1>
<p class="dek">{t(lang, f"entities.{section}_dek")}</p>
</header>
{f'<nav class="ent-letters">{nav}</nav>' if len(letters) > 1 else ""}
{lists}
"""
    body += collection_ld(lang, title, ENTITY_SECTIONS[section], body)
    return page(lang, title, body, path=ENTITY_SECTIONS[section], current="/read/",
                description=shorten(t(lang, f"entities.{section}_dek")), translated=entity_index_languages(section))


# Full entries (data/entries/*.json): the people, places, peoples and
# subjects most searched for get more than a card's note on their page: an
# answer of 40 to 60 words first (which search snippets and AI answers lift,
# and the page's description), facts with the verse behind each, key
# passages printed from the translation, a body of short sections under
# question-shaped headings, the story in order of reading, connected
# entries, questions and answers (FAQPage) and the sources. A
# disambiguation entry (Mary, James) is a page of its own listing the people
# of that name. Words are per language ("en"); references, relations and
# links are entered once. Every entry is an AI draft until a named reviewer
# approves it (docs/entries.md).
ENTRIES_DIR = ROOT / "data" / "entries"
# Each relation type and the type its target sees (born in: birthplace of).
# A relation is stored once, on one side; the other page shows its inverse.
RELATION_INVERSE = {
    "parent": "child", "child": "parent", "spouse": "spouse", "sibling": "sibling",
    "relative": "relative", "mentor": "student", "student": "mentor", "companion": "companion",
    "opponent": "opponent", "same_person": "same_person", "born_in": "birthplace_of",
    "birthplace_of": "born_in", "lived_in": "home_of", "home_of": "lived_in",
    "died_in": "death_place_of", "death_place_of": "died_in", "visited": "visited_by",
    "visited_by": "visited", "ruled": "ruled_by", "ruled_by": "ruled", "located_in": "contains",
    "contains": "located_in", "part_of": "includes", "includes": "part_of", "member_of": "members",
    "members": "member_of", "see_also": "see_also"}
ENTRY_MARKUP = re.compile(r"\{(quote|ref|link):([^}|]+)(?:\|([^}]*))?\}")


@functools.lru_cache(maxsize=None)
def entries():
    """{path: entry} from data/entries/, each file one entry."""
    out = {}
    if ENTRIES_DIR.is_dir():
        for path in sorted(ENTRIES_DIR.glob("*.json")):
            e = json.loads(path.read_text(encoding="utf-8"))
            out[e["path"]] = {**e, "file": path.name}
    return out


def disambiguations():
    return {p: e for p, e in entries().items() if e["kind"] == "disambiguation"}


def entry_sources(path):
    """The file a page's full entry is in, for its lastmod, if it has one."""
    entry = entries().get(path)
    return (f"data/entries/{entry['file']}",) if entry else ()


# Which people, places and words Google is asked to index. Every page is
# built and linked, but a page that says little is marked noindex and left
# out of the sitemap, so a young site isn't judged by thousands of thin,
# look-alike pages (Google's scaled-content policy): a name page needs a
# full entry, or a note in the page's own language and a few verses; a
# word's page needs the word to be common enough to have a story.
ENTITY_INDEX_MIN_VERSES = 3
WORD_INDEX_MIN = 20


def entity_indexed(path, lang):
    """Whether an entity's page in lang is worth indexing (see above)."""
    if lang == "en" and path in entries():
        return True
    local = entity_local(path, lang)
    if not local or local["note_lang"] != lang:
        return False
    return len(entities()[0][path]["verses"]) >= ENTITY_INDEX_MIN_VERSES


def entity_indexed_languages(path):
    return tuple(lang for lang in entity_languages(path) if entity_indexed(path, lang))


def word_indexed(entry):
    """Whether a word's own page is worth indexing (see above)."""
    return entry["n"] >= WORD_INDEX_MIN


def entry_ref_vids(ref):
    """The verse ids of an entry's reference: "ACT.9.15", "ACT.9.1-19", or a
    whole chapter, "ACT.9" (its first verse only)."""
    parts = ref.split(".")
    if len(parts) == 2:
        return [f"{parts[0]}.{parts[1]}.1"]
    book, chapter, verses = parts
    first, _, last = verses.partition("-")
    return [f"{book}.{chapter}.{v}" for v in range(int(first), int(last or first) + 1)]


def entry_ref_name(ref, lang="en"):
    parts = ref.split(".")
    if len(parts) == 2:
        return f"{chapter_book(parts[0], lang)} {parts[1]}"
    vids = entry_ref_vids(ref)
    name = verse_ref_name(vids[0], lang)
    return f"{name}–{refs.parse(vids[-1]).verse}" if len(vids) > 1 else name


def entry_ref_href(ref, lang="en"):
    first = refs.parse(entry_ref_vids(ref)[0])
    return f"{url(lang, chapter_url(first.book, first.chapter))}#v{first.verse}"


def entry_ref_link(ref, lang="en", label=None):
    return f'<a href="{entry_ref_href(ref, lang)}">{html.escape(label or entry_ref_name(ref, lang))}</a>'


def entry_quote(ref, lang="en"):
    """A reference's Balanced text, as the translation has it."""
    return " ".join(x for v in entry_ref_vids(ref) if (x := verse_levels(v, lang).get("B")))


def entry_target_name(path):
    """What a link to another page is called: an entity's or entry's name."""
    e = entities()[0].get(path)
    if e:
        return e["name"]
    d = disambiguations().get(path)
    return d["en"]["title"] if d else path


def entry_text(text, lang="en"):
    """An entry's paragraph as HTML: text escaped, {quote:REF} the verse
    quoted from the translation with its reference linked, {ref:REF} and
    {ref:REF|label} a link to the chapter, {link:/path/|label} a link to
    another page of the site."""
    out, at = [], 0
    for m in ENTRY_MARKUP.finditer(text):
        out.append(html.escape(text[at:m.start()], quote=False))
        kind, target, label = m.groups()
        if kind == "quote":
            out.append(f"“{html.escape(entry_quote(target, lang), quote=False)}” "
                       f"({entry_ref_link(target, lang)})")
        elif kind == "ref":
            out.append(entry_ref_link(target, lang, label))
        else:
            out.append(f'<a href="{url(lang, target)}">{html.escape(label or entry_target_name(target))}</a>')
        at = m.end()
    out.append(html.escape(text[at:], quote=False))
    return "".join(out)


def entry_plain(text, lang="en"):
    """An entry's text without its markup, for schema.org data: a quote
    becomes the verse and its reference, a link its label."""
    def sub(m):
        kind, target, label = m.groups()
        if kind == "quote":
            return f"“{entry_quote(target, lang)}” ({entry_ref_name(target, lang)})"
        if kind == "ref":
            return label or entry_ref_name(target, lang)
        return label or entry_target_name(target)
    return ENTRY_MARKUP.sub(sub, text)


@functools.lru_cache(maxsize=None)
def entry_relations():
    """{path: [(relation type as seen from path, other path, refs)]}: each
    relation an entry states, and its inverse on the page it points to."""
    out = {}
    for path, e in entries().items():
        for r in e.get("relations", []):
            out.setdefault(path, []).append((r["type"], r["to"], tuple(r.get("refs", ()))))
            out.setdefault(r["to"], []).append((RELATION_INVERSE[r["type"]], path, tuple(r.get("refs", ()))))
    return out


def entry_relations_html(path, lang="en"):
    """Connected entries, grouped by relation, each with the verse behind it."""
    rels = entry_relations().get(path)
    if not rels:
        return ""
    ui = catalog(lang)["entities.ui"]
    groups = {}
    for kind, other, rrefs in rels:
        cite = f' <span class="ent-cite">({", ".join(entry_ref_link(r, lang) for r in rrefs)})</span>' if rrefs else ""
        groups.setdefault(kind, []).append(f'<a href="{url(lang, other)}">{html.escape(entry_target_name(other))}</a>{cite}')
    order = list(RELATION_INVERSE)
    rows = "".join(f'<dt>{ui["relations"][k]}</dt><dd>{"; ".join(v)}</dd>'
                   for k, v in sorted(groups.items(), key=lambda kv: order.index(kv[0])))
    return f'<section class="ent-section"><h2>{ui["connected"]}</h2><dl class="ent-facts ent-rel">{rows}</dl></section>'


def entry_ld(path, e, entry, lang="en"):
    """schema.org data for a full entry: the entity with its other names,
    sameAs links and relations, the page with its date and author, and its
    questions and answers."""
    words = entry[lang]
    kind = entry.get("schema_type") or {"person": "Person", "place": "Place", "concept": "DefinedTerm"}.get(e["kind"], "Thing")
    data = {"@context": "https://schema.org", "@type": kind, "name": e["name"],
            "description": entry_plain(words["answer"], lang), "url": SITE_URL + url(lang, path),
            "alternateName": list(dict.fromkeys(words.get("aliases", []) + [lemma for _, lemma in e["lemmas"]]))}
    if entry.get("same_as"):
        data["sameAs"] = entry["same_as"]
    if kind == "DefinedTerm":
        data["inDefinedTermSet"] = {"@type": "DefinedTermSet", "name": t(lang, "entities.glossary_title"),
                                    "url": SITE_URL + "/glossary/"}
    if kind == "Place" and e["where"]:
        lon, lat = e["where"]["at"]
        data["geo"] = {"@type": "GeoCoordinates", "latitude": lat, "longitude": lon}
        if place_map_path(path, e):
            data["hasMap"] = SITE_URL + place_map_path(path, e)
    props = {"Person": {"parent": "parent", "child": "children", "spouse": "spouse", "sibling": "sibling",
                        "relative": "relatedTo", "mentor": "knows", "student": "knows", "companion": "knows",
                        "born_in": "birthPlace", "died_in": "deathPlace", "lived_in": "homeLocation"},
             "Place": {"located_in": "containedInPlace", "part_of": "containedInPlace", "contains": "containsPlace",
                       "includes": "containsPlace"}}.get(kind, {})
    for rkind, other, _ in entry_relations().get(path, []):
        if rkind in props:
            data.setdefault(props[rkind], []).append({"@type": "Place" if rkind in ("born_in", "died_in", "lived_in")
                                                      or kind == "Place" else "Person",
                                                      "name": entry_target_name(other), "url": SITE_URL + url(lang, other)})
    page_data = {"@context": "https://schema.org", "@type": "WebPage", "url": SITE_URL + url(lang, path),
                 "name": words.get("title") or e["name"], "inLanguage": lang, "dateModified": entry["updated"],
                 "author": ORGANIZATION, "publisher": ORGANIZATION, "about": {"@id": SITE_URL + url(lang, path) + "#entity"},
                 "creativeWorkStatus": "AI draft" if entry["status"] == "ai_draft" else "Reviewed"}
    data["@id"] = SITE_URL + url(lang, path) + "#entity"
    out = ld_script(data) + ld_script(page_data)
    if words.get("faq"):
        out += ld_script({"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": lang, "mainEntity": [
            {"@type": "Question", "name": qa["q"], "acceptedAnswer": {"@type": "Answer", "text": entry_plain(qa["a"], lang)}}
            for qa in words["faq"]]})
    return out


def entry_status_html(entry, lang="en"):
    ui = catalog(lang)["entities.ui"]
    status = ui["status_draft"] if entry["status"] == "ai_draft" else ui["status_reviewed"].format(
        reviewer=html.escape(entry.get("reviewer", "")))
    return (f'<p class="ent-status">{status} · '
            f'<time datetime="{entry["updated"]}">{ui["updated"].format(date=_date(entry["updated"], lang))}</time></p>')


def entry_body(path, e, entry, lang="en"):
    """The parts of a full entry after its answer, as HTML."""
    esc = html.escape
    ui = catalog(lang)["entities.ui"]
    words = entry[lang]
    parts = []
    facts = "".join(f'<dt>{esc(f["label"])}</dt><dd>{entry_text(f["text"], lang)}'
                    + (f' <span class="ent-cite">({", ".join(entry_ref_link(r, lang) for r in f["refs"])})</span>'
                       if f.get("refs") else "") + "</dd>" for f in words.get("facts", []))
    parts.append(f'<section class="ent-box" aria-labelledby="ent-facts-h"><h2 id="ent-facts-h" class="label">{ui["facts"]}</h2>'
                 f'<dl class="ent-facts">{facts}</dl></section>')
    passages = "".join(f'<li><p class="ent-passage">{esc(entry_quote(r, lang), quote=False)}</p>'
                       f'<p class="fine">{entry_ref_link(r, lang)}</p></li>' for r in entry.get("key_passages", []))
    if passages:
        parts.append(f'<section class="ent-section"><h2>{ui["key_passages"]}</h2><ul class="ent-passages">{passages}</ul></section>')
    for s in words.get("sections", []):
        paras = "".join(f"<p>{entry_text(p, lang)}</p>" for p in s["text"])
        parts.append(f'<section class="ent-section ent-prose"><h2>{esc(s["heading"])}</h2>{paras}</section>')
    story = "".join(f'<li>{entry_ref_link(s["ref"], lang)} <span>{esc(s["label"])}</span></li>'
                    for s in words.get("story", []))
    if story:
        trips = "".join(f'<li><a href="{journeys_url(lang, j["id"])}">{esc(j["name"].get(lang, j["name"]["en"]))}</a></li>'
                        for jid in entry.get("journeys", []) for j in journeys() if j["id"] == jid)
        trips = f'<p class="fine">{ui["on_the_map"]}</p><ul class="ent-journeys">{trips}</ul>' if trips else ""
        parts.append(f'<section class="ent-section"><h2>{ui["story"]}</h2><ol class="ent-story">{story}</ol>{trips}</section>')
    parts.append(entry_relations_html(path, lang))
    if words.get("faq"):
        qas = "".join(f'<div class="ent-qa"><h3>{esc(qa["q"])}</h3><p>{entry_text(qa["a"], lang)}</p></div>'
                      for qa in words["faq"])
        parts.append(f'<section class="ent-section"><h2>{ui["faq"]}</h2>{qas}</section>')
    if entry.get("ochorus"):
        links = "".join(f'<li><a href="{esc(o["url"])}">{esc(o["title"])}</a></li>' for o in entry["ochorus"])
        parts.append(f'<section class="ent-section"><h2>{ui["ochorus"]}</h2><ul>{links}</ul></section>')
    if words.get("sources"):
        items = "".join("<li>" + (f'<a href="{esc(s["url"])}">{esc(s["title"])}</a>' if s.get("url") else esc(s["title"]))
                        + "</li>" for s in words["sources"])
        parts.append(f'<section class="ent-section ent-sources"><h2>{ui["sources"]}</h2><ul>{items}</ul></section>')
    return "\n".join(p for p in parts if p)


def disambiguation_page(path, entry, lang="en"):
    """/names/mary/: the people of a name, one line each."""
    esc = html.escape
    ui = catalog(lang)["entities.ui"]
    words = entry[lang]
    items = "".join("<li>" + (f'<a href="{url(lang, it["to"])}">{esc(it["name"])}</a>' if it.get("to")
                              else f'<b>{esc(it["name"])}</b>')
                    + f' <span>{entry_text(it["line"], lang)}</span></li>' for it in words["items"])
    prose = "".join(f'<section class="ent-section ent-prose"><h2>{esc(s["heading"])}</h2>'
                    + "".join(f"<p>{entry_text(p, lang)}</p>" for p in s["text"]) + "</section>"
                    for s in words.get("sections", []))
    qas = "".join(f'<div class="ent-qa"><h3>{esc(qa["q"])}</h3><p>{entry_text(qa["a"], lang)}</p></div>'
                  for qa in words.get("faq", []))
    faq = f'<section class="ent-section"><h2>{ui["faq"]}</h2>{qas}</section>' if qas else ""
    ld = ld_script({"@context": "https://schema.org", "@type": "ItemList", "name": words.get("seo_title") or words["title"],
                    "itemListElement": [{"@type": "ListItem", "position": i, "url": SITE_URL + url(lang, it["to"]),
                                         "name": it["name"]}
                                        for i, it in enumerate((x for x in words["items"] if x.get("to")), 1)]})
    if words.get("faq"):
        ld += ld_script({"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": lang, "mainEntity": [
            {"@type": "Question", "name": qa["q"], "acceptedAnswer": {"@type": "Answer", "text": entry_plain(qa["a"], lang)}}
            for qa in words["faq"]]})
    body = f"""
<article class="ent-entry">
<header class="page-head ent-head">
<p class="eyebrow"><a href="{ENTITY_SECTIONS["names"]}">{t(lang, "entities.names_title")}</a> · {ui["disambiguation"]}</p>
<h1>{esc(words["title"])}</h1>
<p class="dek ent-answer">{entry_text(words["answer"], lang)}</p>
{entry_status_html(entry, lang)}
</header>
<ul class="ent-people">{items}</ul>
{prose}
{faq}
</article>
{ld}
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, "entities.names_title"), "/names/"), (words["title"], path)])}
"""
    return page(lang, words.get("seo_title") or words["title"], body, path=path, current="/read/",
                description=shorten(entry_plain(words["answer"], lang), 320), translated=("en",))


@functools.lru_cache(maxsize=None)
def places():
    """data/places.json: where each place in data/names.json is, by
    "strong|lemma|name" (scripts/extract_places.py)."""
    path = ROOT / "data" / "places.json"
    return json.loads(path.read_text(encoding="utf-8"))["places"] if path.exists() else {}


@functools.lru_cache(maxsize=None)
def places_more():
    """data/places.json's "more": places OpenBible.info locates among the
    words data/names.json has no card for yet, by (Strong's number, lemma):
    (MACULA's name for it, where it is, the verses it is found in)."""
    path = ROOT / "data" / "places.json"
    more = json.loads(path.read_text(encoding="utf-8")).get("more", {}) if path.exists() else {}
    out = {}
    for key, p in more.items():
        strong, lemma, name = key.split("|")
        out[(strong, lemma)] = (name, {k: p[k] for k in ("at", "sure", "area")},
                                frozenset(versification.reader_ids_of(p["verses"])))
    return out


@functools.lru_cache(maxsize=None)
def journeys():
    """data/journeys.json's journeys: ordered stops (a place in
    data/places.json and the verse that takes the traveller there), with a
    name and description per language."""
    path = ROOT / "data" / "journeys.json"
    found = json.loads(path.read_text(encoding="utf-8"))["journeys"] if path.exists() else []
    # Stops name verses as content/ numbers them; the site's are reader numbering.
    return [{**j, "stops": [{**st, "ref": versification.reader_ids(st["ref"])[0]} for st in j["stops"]]}
            for j in found]


def journey_map_path(jid):
    return f"/maps/journeys/{jid}.svg"


def journey_map_svg(j):
    one = journey_data(j, "en")
    return static_maps.journey_svg(basemap(), one["stops"], one["uncertain"], one["name"],
                                   catalog("en")["reader.ui"]["map_credit"])


def journey_path(jid):
    return f"/journeys/{jid}/"


def journeys_url(lang, jid=None):
    """The journeys page, or one journey's own page."""
    return url(lang, journey_path(jid) if jid else "/journeys/")


def journey_data(j, lang):
    """One journey as the journeys page draws it: its stops' names, points,
    whether each site is known, and links to the verses, in lang."""
    stops = []
    for s in j["stops"]:
        ref = refs.parse(s["ref"])
        name = s["place"].split("|")[2]
        where = places().get(s["place"]) or places_more()[tuple(s["place"].split("|")[:2])][1]
        stops.append({"title": name, "at": where["at"], "sure": where["sure"], "area": where["area"],
                      "ref": verse_name(ref.book, ref.chapter, ref.verse, lang),
                      "href": f"{url(lang, chapter_url(ref.book, ref.chapter))}#v{ref.verse}"})
    return {"id": j["id"], "testament": j["testament"], "name": j["name"].get(lang, j["name"]["en"]),
            "description": j["description"].get(lang, j["description"]["en"]),
            "uncertain": bool(j.get("uncertain")), "stops": stops}


def chapter_journeys(book, chapter, lang):
    """The journeys with a stop in this chapter, for the reader's map:
    [{"name", "href", "verses": [verse ids of its stops here]}]."""
    out = []
    for j in journeys():
        here = [s["ref"] for s in j["stops"] if s["ref"].startswith(f"{book}.{chapter}.")]
        if here:
            out.append({"name": j["name"].get(lang, j["name"]["en"]), "href": journeys_url(lang, j["id"]),
                        "verses": sorted(set(here), key=here.index)})
    return out


def journeys_page(lang="en"):
    """/journeys/: every journey, one at a time on a map (web/map.js
    drawJourney) with its numbered stops and links to their verses."""
    reader = catalog(lang)["reader.ui"]
    data = {"ui": {**catalog(lang)["journeys.ui"], **{k: reader[k] for k in ("map_sure", "map_unsure", "map_credit")}},
            "map": {"base": basemap_file()[1]},
            "journeys": [journey_data(j, lang) for j in journeys()]}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    ui = data["ui"]
    groups = []
    for testament in ("ot", "nt"):
        items = "".join(f'<li><a href="{journeys_url(lang, j["id"])}" data-journey="{j["id"]}">'
                        f'{html.escape(j["name"])}</a></li>'
                        for j in data["journeys"] if j["testament"] == testament)
        if items:
            groups.append(f'<h2>{html.escape(ui[testament])}</h2>\n<ul class="jr-list">{items}</ul>')
    lists = "\n".join(groups)
    body = f"""
<header class="page-head journeys-head">
<p class="eyebrow">{t(lang, "journeys.title")}</p>
<h1>{t(lang, "journeys.heading")}</h1>
<p class="dek">{t(lang, "journeys.dek")}</p>
</header>
<div class="jr">
<nav class="jr-nav" aria-label="{html.escape(ui["choose"])}">
{lists}
</nav>
<section class="jr-show" id="jr-show" aria-live="polite">
<noscript><p class="notice">{t(lang, "journeys.noscript")}</p></noscript>
</section>
</div>
<script type="application/json" id="jr-data">{blob}</script>
<script src="{asset("map.js")}"></script>
<script src="{asset("journeys.js")}" defer></script>
"""
    body += collection_ld(lang, t(lang, "journeys.title"), "/journeys/", body)
    return page(lang, t(lang, "journeys.title"), body, path="/journeys/", current="/read/",
                description=t(lang, "journeys.dek"))


def journey_page(j, lang="en"):
    """/journeys/<id>/: one journey, its stops listed in the page as served
    with links to their verses, and its map as an image (journey_map_svg),
    so each journey can be found and linked on its own."""
    reader = catalog(lang)["reader.ui"]
    ui = {**catalog(lang)["journeys.ui"], **{k: reader[k] for k in ("map_sure", "map_unsure", "map_credit")}}
    one = journey_data(j, lang)
    stops = "".join(f'<li>{html.escape(s["title"])} <a href="{s["href"]}">{html.escape(s["ref"])}</a></li>'
                    for s in one["stops"])
    uncertain = f'<p class="notice">{html.escape(ui["uncertain"])}</p>' if one["uncertain"] else ""
    others = "".join(f'<li><a href="{journeys_url(lang, o["id"])}">{html.escape(o["name"].get(lang, o["name"]["en"]))}'
                     f'</a></li>' for o in journeys() if o["id"] != j["id"])
    body = f"""
<header class="page-head journeys-head">
<p class="eyebrow"><a href="{url(lang, "/journeys/")}">{t(lang, "journeys.title")}</a> · {html.escape(ui[one["testament"]])}</p>
<h1>{html.escape(one["name"])}</h1>
<p class="dek">{html.escape(one["description"])}</p>
</header>
{uncertain}
<section class="jr-show" id="jr-show">{map_figure(journey_map_path(j["id"]), ui["map_label"].replace("{name}", one["name"]), lang)}</section>
<h2>{html.escape(ui["stops"])}</h2>
<ol class="jr-stops">{stops}</ol>
<nav class="jr-more" aria-label="{html.escape(ui["choose"])}"><h2>{html.escape(ui["choose"])}</h2>
<ul class="jr-list">{others}</ul></nav>
"""
    return page(lang, one["name"], body, path=journey_path(j["id"]), current="/read/",
                description=shorten(one["description"]))


TIMELINE_PATH = "/timeline/"


def timeline():
    """data/timeline.json: its eras and entries (years negative for BC)."""
    return json.loads((ROOT / "data" / "timeline.json").read_text(encoding="utf-8"))


def year_label(y):
    return f"AD {y}" if y > 0 else f"{-y} BC"


def years_label(a, b):
    """"1010–970 BC", "6–4 BC", "AD 46–48", "37 BC – AD 4"."""
    if a == b:
        return year_label(a)
    if a < 0 and b < 0:
        return f"{-a}\u2013{-b} BC"
    if a > 0 and b > 0:
        return f"AD {a}\u2013{b}"
    return f"{year_label(a)} \u2013 {year_label(b)}"


@functools.cache
def manuscripts():
    """data/manuscripts.json: where to see the manuscripts notes name."""
    return json.loads((ROOT / "data" / "manuscripts.json").read_text(encoding="utf-8"))["manuscripts"]


def chapter_manuscripts(records):
    """The manuscripts (name, match, links) any of the chapter's text-variant
    decisions names, for reader.js manuscriptLinks."""
    text = " ".join(d.get("reason", "") for r in records for d in r["decisions"] if d.get("category") == "text_variant")
    return [m for m in manuscripts() if text and re.search(m["match"], text)]


# Entries a Gospel tells of, at the chapter they begin there, where the
# timeline's own reference is in another Gospel: (entry id, chapter).
WHEN_ALSO = {"MAT": [("ministry", 3)], "LUK": [("ministry", 4)], "JHN": [("ministry", 1)]}
# Entries whose reference is a prophecy of them, not when the chapter is set.
WHEN_NOT = {"temple-falls"}


@functools.cache
def chapter_when(book, chapter):
    """The timeline entry a chapter falls under, for the reader's "When and
    where" strip: the book's last entry at or before the chapter, or its
    first if that is no more than 3 chapters on (WHEN_ALSO, WHEN_NOT). None
    where nothing fits (Genesis 1-11, Psalms, most letters). {"name",
    "years", "era", "era_id"}."""
    data = timeline()
    eras = {e["id"]: e for e in data["eras"]}
    by_id = {e["id"]: e for e in data["entries"]}
    mine = [(refs.parse(e["ref"]).chapter, e) for e in data["entries"]
            if e.get("ref") and refs.parse(e["ref"]).book == book and e["id"] not in WHEN_NOT]
    mine = sorted(mine + [(c, by_id[i]) for i, c in WHEN_ALSO.get(book, [])], key=lambda x: x[0])
    before = [e for c, e in mine if c <= chapter]
    found = before[-1] if before else next((e for c, e in mine if c - chapter <= 3), None)
    if not found:
        return None
    return {"name": found["name"], "years": years_label(found["from"], found["to"]),
            "era": eras[found["era"]]["name"], "era_id": found["era"]}


def timeline_page():
    """/timeline/ (English only): people, kings, prophets and events on a
    true time scale. The whole span is one band of eras to scale; each era
    then has its own axis, on which an entry's bar is its usual dates and a
    paler band the earliest to latest they could be. Every entry links to
    the chapter it is told in."""
    data = timeline()
    have = chapter_set()
    esc = html.escape
    first, last = data["eras"][0]["from"], data["eras"][-1]["to"]

    def pct(y, a, b):
        return f"{100 * (y - a) / (b - a):.2f}%"

    def width(y0, y1, a, b):
        return f"{100 * (y1 - y0) / (b - a):.2f}%"
    # The band is hidden from screen readers (the eras' headings say the
    # same), so its links stay out of the Tab order too.
    band = "".join(f'<a class="tl-era-band" href="#{e["id"]}" tabindex="-1" style="left:{pct(e["from"], first, last)};'
                   f'width:{width(e["from"], e["to"], first, last)}" title="{esc(e["name"])}">'
                   f'<span>{esc(e["name"])}</span></a>' for e in data["eras"])
    ticks = "".join(f'<span class="tl-tick" style="left:{pct(y, first, last)}">{year_label(y) if y else "BC | AD"}</span>'
                    for y in range(-2000, 1, 500))
    eras = []
    for era in data["eras"]:
        a, b = era["from"], era["to"]
        step = 100 if b - a > 300 else 50 if b - a > 150 else 20
        axis = "".join(f'<span class="tl-tick" style="left:{pct(y, a, b)}">{year_label(y) if y else "BC | AD"}</span>'
                       for y in range((a // step + 1) * step, b, step))
        rows = []
        for x in sorted((x for x in data["entries"] if x["era"] == era["id"]), key=lambda x: (x["from"], x["to"])):
            lo, hi = max(x.get("lo", x["from"]), a), min(x.get("hi", x["to"]), b)
            span = f'<span class="tl-bar" style="left:{pct(x["from"], a, b)};width:{width(x["from"], x["to"], a, b)}"></span>'
            maybe = (f'<span class="tl-maybe" style="left:{pct(lo, a, b)};width:{width(lo, hi, a, b)}"></span>'
                     if (lo, hi) != (x["from"], x["to"]) else "")
            when = years_label(x["from"], x["to"])
            if (lo, hi) != (x["from"], x["to"]):
                when = f"about {when}"
            name = esc(x["name"])
            if x.get("ref"):
                book, chapter, verse = x["ref"].split(".")
                if (book, int(chapter)) in have:
                    name = f'<a href="{chapter_url(book, int(chapter))}#v{verse}">{name}</a>'
            note = f'<span class="tl-note">{esc(x["note"])}</span>' if x.get("note") else ""
            rows.append(f'<li class="tl-row tl-{x["kind"]}"><p class="tl-what">{name} '
                        f'<span class="tl-when">{when}</span>{note}</p>'
                        f'<p class="tl-track" aria-hidden="true">{maybe}{span}</p></li>')
        eras.append(f'<section class="tl-era" id="{era["id"]}"><h2>{esc(era["name"])} '
                    f'<span class="tl-when">{years_label(a, b)}</span></h2>'
                    f'<p class="tl-axis" aria-hidden="true">{axis}</p><ol class="tl-rows">{"".join(rows)}</ol></section>')
    kinds = "".join(f'<li class="tl-{k}"><span class="tl-key"></span>{label}</li>' for k, label in (
        ("person", "People"), ("king", "Kings"), ("prophet", "Prophets"), ("event", "Events")))
    body = f"""
<header class="page-head">
<p class="eyebrow">{icon(ICONS["calendar"], 16)}{t("en", "timeline.title")}</p>
<h1>The Bible on a time scale</h1>
<p class="dek">People, kings, prophets and events from Abraham to Revelation, each drawn to scale and linked to the chapter that tells it.</p>
</header>
<div class="prose">
<p>Dates are approximate. Before the kings they are uncertain, and historians reckon some of them differently: where they do, a paler band shows the earliest to the latest the dates could be. These dates are an AI draft until a reviewer has checked them.</p>
</div>
<div class="tl-whole" aria-hidden="true"><p class="tl-bands">{band}</p><p class="tl-axis">{ticks}</p></div>
<ul class="tl-legend">{kinds}<li><span class="tl-key tl-key-maybe"></span>Could be as early or late as</li></ul>
{"".join(eras)}
"""
    return page("en", t("en", "timeline.title"), body, path=TIMELINE_PATH, current="/read/", translated=("en",),
                description="A Bible timeline from Abraham to Revelation, on a true time scale with honest "
                            "uncertainty, each person and event linked to its chapter.")


# Quotation marks trimmed from the ends of a quoted New Testament verse,
# which often opens or closes mid-speech.
QUOTE_MARKS = "\u201c\u201d\u2018\u2019\"'\u00ab\u00bb\u300c\u300d\u300e\u300f\u201e \u00a0"


def quotations():
    """data/quotations.json: the Old Testament quoted in the New, "nt" in
    our numbering and "ot" in English numbering."""
    return json.loads((ROOT / "data" / "quotations.json").read_text(encoding="utf-8"))["quotations"]


def span_verses(span):
    """A verse id or a range in one chapter ("MAT.4.15-16") as its verse ids."""
    first, _, last = span.partition("-")
    ref = refs.parse(first)
    end = int(last) if last else ref.verse
    return [f"{ref.book}.{ref.chapter}.{v}" for v in range(ref.verse, end + 1)]


def span_label(vids, lang):
    first, last = refs.parse(vids[0]), refs.parse(vids[-1])
    name = verse_name(first.book, first.chapter, first.verse, lang)
    if last == first:
        return name
    return name + (f"\u2013{last.verse}" if last.chapter == first.chapter else f"\u2013{last.chapter}:{last.verse}")


def quotation_ot(span):
    """A quotation's Old Testament side, as verse ids. The file numbers it
    as English Bibles do, which is the site's reader numbering too
    (owb/versification.py reader_ids)."""
    return span_verses(span)


# Passages told twice (scripts/parallels.py PARALLELS: Samuel-Kings and
# Chronicles, 2 Samuel 22 and Psalm 18, the Gospels...), side by side in
# English, verses paired by their source words as the consistency check
# pairs them. English only: the pairs' names are English.
TOLD_TWICE = "/told-twice/"


@functools.cache
def told_twice():
    """[{"name", "slug", "a", "b", "rows": [(left verse or None, right verse
    or None, same source word for word)]}] for each pair with both sides
    drafted, in PARALLELS' order."""
    out = []
    for name, a, b in parallels.PARALLELS:
        left, right = parallels.passage_verses(a), parallels.passage_verses(b)
        if not left or not right or any(parallels.verse_text(v, "en", "B") is None for v in left + right):
            continue
        bar = parallels.SIMILAR["grc" if parallels.parse_passage(a)[0] not in refs.OT_CODES else "hbo"]
        lem = {v: parallels.lemmas(v) for v in left + right}
        sims = {}

        def score(x, y):
            if (x, y) not in sims:
                sim = parallels.similarity(lem[x], lem[y])
                sims[x, y] = sim if sim >= bar else 0.0
            return sims[x, y]
        rows, i, j = [], 0, 0
        for pi, pj in parallels.align(left, right, score):
            rows += [(v, None, False) for v in left[i:pi]] + [(None, v, False) for v in right[j:pj]]
            rows.append((left[pi], right[pj], parallels.same_source(left[pi], right[pj])))
            i, j = pi + 1, pj + 1
        rows += [(v, None, False) for v in left[i:]] + [(None, v, False) for v in right[j:]]
        out.append({"name": name, "slug": slugify(name.replace("'", "")), "a": a, "b": b, "rows": rows})
    return out


def told_twice_label(passage, lang="en"):
    book, (c1, v1), (c2, v2) = parallels.parse_passage(passage)
    return f"{chapter_book(book, lang)} {c1}:{v1}\u2013" + (f"{v2}" if c1 == c2 else f"{c2}:{v2}")


def told_twice_text(vid):
    return smart_quotes(plain(parallels.verse_text(vid, "en", "B") or ""))


def word_marks(text, other):
    """text escaped, with the words other does not share marked."""
    words, theirs = text.split(" "), other.split(" ")
    keep = set()
    for op, i1, i2, _, _ in difflib.SequenceMatcher(None, [re.sub(r"[^\w]", "", w.lower()) for w in words],
                                                    [re.sub(r"[^\w]", "", w.lower()) for w in theirs],
                                                    autojunk=False).get_opcodes():
        if op == "equal":
            keep.update(range(i1, i2))
    return " ".join(html.escape(w, quote=False) if n in keep or not other else f"<mark>{html.escape(w, quote=False)}</mark>"
                    for n, w in enumerate(words))


def told_twice_cell(vid, other):
    if not vid:
        return '<td class="tt-gap"></td>'
    ref = refs.parse(vid)
    href = url("en", chapter_url(ref.book, ref.chapter)) + f"#v{ref.verse}"
    return (f'<td><a class="tt-ref" href="{href}">{ref.chapter}:{ref.verse}</a> '
            f'{word_marks(told_twice_text(vid), told_twice_text(other) if other else "")}</td>')


def told_twice_page(pair):
    rows = "".join(f'<tr{" class=tt-same" if same else ""}>{told_twice_cell(x, y)}{told_twice_cell(y, x)}</tr>'
                   for x, y, same in pair["rows"])
    same = sum(1 for _, _, s in pair["rows"] if s)
    source = "Greek" if parallels.parse_passage(pair["a"])[0] not in refs.OT_CODES else "Hebrew"
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{TOLD_TWICE}">Told twice</a></p>
<h1>{html.escape(pair["name"])}</h1>
<p class="dek">{told_twice_label(pair["a"])} and {told_twice_label(pair["b"])}, side by side at the Balanced level.
Verses are paired by their {source} words. Highlighted words are where the two English texts differ; a tinted row is
where the {source} is word for word the same ({same} of {len(pair["rows"])} rows).</p>
</header>
<div class="tt-wrap"><table class="told-twice">
<thead><tr><th>{told_twice_label(pair["a"])}</th><th>{told_twice_label(pair["b"])}</th></tr></thead>
<tbody>{rows}</tbody></table></div>
"""
    return page("en", f'{pair["name"]} · Told twice', body, path=f'{TOLD_TWICE}{pair["slug"]}/', current="/read/",
                translated=("en",), description=shorten(f'{told_twice_label(pair["a"])} and {told_twice_label(pair["b"])} '
                                                        f'side by side, verse by verse, with the differences marked.'))


def told_twice_index():
    groups = {}
    for pair in told_twice():
        nt = parallels.parse_passage(pair["a"])[0] not in refs.OT_CODES
        groups.setdefault("The Gospels" if nt else "The Old Testament", []).append(
            f'<li><a href="{TOLD_TWICE}{pair["slug"]}/">{html.escape(pair["name"])}</a> '
            f'<span class="say-ref">{told_twice_label(pair["a"])} · {told_twice_label(pair["b"])}</span></li>')
    sections = "".join(f'<section><h2>{name}</h2><ul class="tt-index">{"".join(items)}</ul></section>'
                       for name, items in sorted(groups.items(), key=lambda kv: kv[0] != "The Old Testament"))
    body = f"""
<header class="page-head">
<p class="eyebrow">Study</p>
<h1>Passages told twice</h1>
<p class="dek">Some passages appear twice in the Bible: David's song in 2 Samuel 22 and Psalm 18, the reigns of the kings
in Samuel-Kings and again in Chronicles, the same scene in two Gospels. Each page sets the two side by side,
verse by verse, with the differences marked.</p>
</header>
{sections}
"""
    return page("en", "Passages told twice", body, path=TOLD_TWICE, current="/read/", translated=("en",),
                description="Parallel passages side by side: Samuel-Kings and Chronicles, Psalms told twice, and the Gospels.")


def chapter_told_twice(book, chapter, lang):
    """On an English chapter page, links to the passages it shares."""
    if lang != "en":
        return ""
    links = []
    for pair in told_twice():
        for side, other in ((pair["a"], pair["b"]), (pair["b"], pair["a"])):
            b, (c1, _), (c2, _) = parallels.parse_passage(side)
            if b == book and c1 <= chapter <= c2:
                links.append(f'<a href="{TOLD_TWICE}{pair["slug"]}/">{html.escape(pair["name"])}</a> '
                             f'<span class="say-ref">(also {told_twice_label(other)})</span>')
    return (f'<p class="chapter-told-twice"><strong>Told twice:</strong> {" · ".join(dict.fromkeys(links))}</p>'
            if links else "")
def votd_archive_page(lang="en"):
    """Every verse of the day in lang, in the order they come round from
    the day the site was built (web/site.js marks the reader's own day),
    each with its Balanced text and a link into the reader."""
    verses = verses_of_the_day(lang)
    start = (datetime.date.today() - datetime.date(1970, 1, 1)).days % len(verses)
    q = owb_languages.READING[lang]["quotes"]
    inner = quoted_inner(q)
    today = f' <span class="votd-today">{t(lang, "votd.today")}</span>'
    items = "".join(
        f'<li data-votd-n="{n}"><p class="q-text"{lang_attr(v["l"], lang) if "l" in v else ""}>{q.format(html.escape(inner(v["t"])))}</p>'
        f'<p class="q-refs"><a href="{v["u"]}">{html.escape(v["r"])}</a>'
        f'{today if n == start else ""}</p></li>'
        for n, v in (((i + start) % len(verses), verses[(i + start) % len(verses)]) for i in range(len(verses))))
    body = f"""
<header class="page-head">
<p class="eyebrow">{icon(ICONS["calendar"], 16)}{t(lang, "votd.title")}</p>
<h1>{t(lang, "votd.heading")}</h1>
<p class="dek">{t(lang, "votd.dek", n=len(verses))}</p>
<p class="actions"><a class="button ghost" href="{votd_feed_url(lang)}">{icon(ICONS["feed"])}{t(lang, "home.votd_feed")}</a></p>
</header>
<ol class="q-list votd-list">{items}</ol>
"""
    body += collection_ld(lang, t(lang, "votd.title"), "/verse-of-the-day/", body, within="/")
    return page(lang, t(lang, "votd.title"), body, path="/verse-of-the-day/", current="/read/",
                description=shorten(t(lang, "votd.dek", n=len(verses))))


SAYINGS_BOOKS = ("MAT", "MRK", "LUK", "JHN")


def sayings(lang="en"):
    """[(book, [(heading, href, first words, their language)])]: each
    section of the Gospels where Jesus speaks (data/words_of_jesus/), with
    the first words he says in it, at Balanced, in lang where translated."""
    out = []
    for book in SAYINGS_BOOKS:
        sections, seen = [], set()
        for b, chapter in chapters():
            if b != book:
                continue
            current = None
            for r in chapter_records(book, chapter):
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                heading = headings().get(r["id"], {}).get(lang) or headings().get(r["id"], {}).get("en")
                if heading or current is None:
                    title = (plain(markup.render(heading)) if heading else f"{chapter_book(book, lang)} {chapter}")
                    href = url(lang, chapter_url(book, chapter)) + (f"#{section_id(r, chapter)}" if heading else "")
                    current = [title, href, None, None, f"{chapter}:{refs.parse(r['refs'][0]).verse}"]
                    sections.append(current)
                tl = text_lang(r, lang)
                if current[2] is None and r.get("wj", {}).get(tl, {}).get("B"):
                    start, end = r["wj"][tl]["B"][0]
                    words = plain(r["renderings"][tl]["B"][start:end]).strip().strip(QUOTE_MARKS).rstrip(",;:").strip()
                    if words:
                        current[2], current[3] = shorten(words), tl
        out.append((book, [tuple(x) for x in sections if x[2]]))
    return out


def sayings_page(lang="en"):
    q = owb_languages.READING[lang]["quotes"]
    groups = "".join(
        f'<section aria-labelledby="say-{book.lower()}"><h2 id="say-{book.lower()}">{html.escape(chapter_book(book, lang))}</h2>'
        f'<ol class="q-list sayings">'
        + "".join(f'<li><p class="q-refs"><a href="{href}">{html.escape(title)}</a> '
                  f'<span class="say-ref">{html.escape(chapter_book(book, lang))} {where}</span></p>'
                  f'<p class="q-text"{lang_attr(tl, lang)}>{q.format(html.escape(words))}</p></li>'
                  for title, href, words, tl, where in items)
        + "</ol></section>"
        for book, items in sayings(lang) if items)
    body = f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "sayings.title")}</p>
<h1>{t(lang, "sayings.heading")}</h1>
<p class="dek">{t(lang, "sayings.dek")}</p>
</header>
{groups}
"""
    return page(lang, t(lang, "sayings.title"), body, path="/sayings/", current="/read/",
                description=shorten(t(lang, "sayings.dek")))


def quotations_page(lang="en"):
    """/quotations/: every explicit quotation of the Old Testament in the
    New, by New Testament book: the New Testament words as we translate
    them, linked to both passages, and whether the Greek follows the
    Hebrew, the Septuagint or neither closely."""
    ui = catalog(lang)["quotations.ui"]
    have = chapter_set()
    groups = {}
    for q in quotations():
        nt, ot = span_verses(q["nt"]), quotation_ot(q["ot"])
        first = refs.parse(nt[0])
        if (first.book, first.chapter) not in have:
            continue
        texts, tl = [], lang
        for vid in nt:
            ref = refs.parse(vid)
            rec = next((x for x in chapter_records(ref.book, ref.chapter) if vid in x["refs"]), None)
            if rec:
                texts.append(verse_text(rec, vid, lang))
                tl = text_lang(rec, lang) if tl == lang else tl
        nt_link = f'<a href="{url(lang, chapter_url(first.book, first.chapter))}#v{first.verse}">' \
                  f'{html.escape(span_label(nt, lang))}</a>'
        o = refs.parse(ot[0])
        ot_label = html.escape(span_label(ot, lang))
        ot_link = (f'<a href="{url(lang, chapter_url(o.book, o.chapter))}#v{o.verse}">{ot_label}</a>'
                   if (o.book, o.chapter) in have else ot_label)
        groups.setdefault(first.book, []).append(
            f'<li><p class="q-text"{lang_attr(tl, lang)}>{html.escape(" ".join(texts).strip(QUOTE_MARKS))}</p>'
            f'<p class="q-refs">{nt_link} · {ui["quotes"].format(ot=ot_link)}'
            f' <span class="q-kind q-{q["kind"]}">{html.escape(ui[q["kind"]])}</span></p></li>')
    sections = "\n".join(f'<section><h2>{html.escape(chapter_book(book, lang))}</h2>'
                         f'<ol class="q-list">{"".join(items)}</ol></section>' for book, items in groups.items())
    kinds = "".join(f'<li><span class="q-kind q-{k}">{html.escape(ui[k])}</span> {html.escape(ui[k + "_note"])}</li>'
                    for k in ("hebrew", "septuagint", "loose"))
    body = f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "quotations.title")}</p>
<h1>{t(lang, "quotations.heading")}</h1>
<p class="dek">{t(lang, "quotations.dek")}</p>
</header>
<ul class="q-kinds">{kinds}</ul>
{sections}
"""
    return page(lang, t(lang, "quotations.title"), body, path="/quotations/", current="/read/",
                description=shorten(t(lang, "quotations.dek")))


@functools.lru_cache(maxsize=None)
def basemap_file():
    """data/basemap.json for the reader's maps (web/map.js), and its URL
    with a content hash. The reader fetches it the first time it draws a
    map."""
    text = (ROOT / "data" / "basemap.json").read_text(encoding="utf-8")
    return text, f"/basemap.json?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"


@functools.lru_cache(maxsize=None)
def basemap():
    return json.loads(basemap_file()[0])


def place_map_path(path, e):
    """A place's map image (static_maps.place_svg), where it has a site to
    mark (a region, river or sea has none), or None."""
    if e["kind"] != "place" or not e["where"] or e["where"]["area"]:
        return None
    return f"/maps/places/{path.rstrip('/').rsplit('/', 1)[1]}.svg"


@functools.lru_cache(maxsize=None)
def located_sites():
    """Every place page's known site, for the faint marks around a place's
    own on its map."""
    return tuple({"title": e["name"], "at": e["where"]["at"], "sure": True}
                 for p, e in entities()[0].items() if place_map_path(p, e) and e["where"]["sure"])


def place_map_svg(e):
    place = {"title": e["name"], "at": e["where"]["at"], "sure": e["where"]["sure"]}
    return static_maps.place_svg(basemap(), place, located_sites(), e["name"],
                                 catalog("en")["reader.ui"]["map_credit"])


def map_figure(src, alt, lang):
    """A map as an image in the page: indexed as an image, shown before any
    script, with its size reserved."""
    return (f'<figure class="static-map"><img src="{src}" alt="{html.escape(alt)}" width="{static_maps.W}" '
            f'height="{static_maps.H}" loading="lazy" decoding="async">'
            f'<figcaption class="fine">{html.escape(catalog(lang)["reader.ui"]["map_credit"])}</figcaption></figure>')


def place_map_html(path, e, lang):
    src = place_map_path(path, e)
    if not src:
        return ""
    name = e["name"] if lang == "en" else entity_local(path, lang)["name"]
    return map_figure(src, f'{catalog(lang)["entities.ui"]["where"]}: {name}', lang)


def word_strong(word):
    """A word's Strong's number as names.json keys it: G or H and digits."""
    prefix = "H" if word["id"].startswith("o") else "G"
    return prefix + (word.get("strong") or "").lstrip("0")


def term_english(term):
    """A key term's settled English words, every level's, without repeats:
    what the reader's card says it is always rendered by."""
    allowed = term["english"]
    words = [w for level in validate.LEVELS for w in allowed.get(level, [])] if isinstance(allowed, dict) else allowed
    return list(dict.fromkeys(words))


def term_card_rule(term, lang):
    """What a reader's card says of a key term whose English differs by
    level (gospel): each level's words, levels with the same words together."""
    ui, levels = catalog(lang)["reader.ui"], catalog(lang)["levels"]
    groups = {}
    for level in validate.LEVELS:
        groups.setdefault(tuple(term["english"].get(level, [])), []).append(levels[level])
    parts = "; ".join(ui["card_term_level"].format(levels=", ".join(names), words=", ".join(words))
                      for words, names in groups.items() if words)
    return ui["card_term_levels"].format(words=parts)


@functools.lru_cache(maxsize=None)
def card_translation(lang, kind, key):
    """A glossary, name or key-term card translated into lang and still
    current (data/cards/<lang>/<kind>.json, owb/notes.py), or None: the
    English shows instead."""
    return None if lang == "en" else owb_notes.current_card(lang, kind, key)


def term_translation(term, lang):
    """A key term's sense and note in lang ({"sense", "note"}), or {}."""
    tr = card_translation(lang, "key_terms", owb_notes.card_key("key_terms", term))
    return {k: smart_quotes(v) for k, v in tr.items() if k != "source"} if tr else {}


def sense_translation(strong, lemma, index, lang):
    """One sense of a glossary or name card in lang ({"name", "note"}), or
    {}. The glossary is read first, as name_cards lets it win."""
    key = f"{strong}|{lemma}"
    kind = "glossary" if key in owb_notes.english_cards("glossary") else "names"
    tr = card_translation(lang, kind, key)
    if not tr or index >= len(tr["senses"]):
        return {}
    return {k: smart_quotes(v) for k, v in tr["senses"][index].items()}


def word_cards(records, words, lang="en"):
    """The key terms and the people, places and peoples among this page's
    words: {"list": [card, ...], "tokens": {token id: index into list}}.
    A key term is found by its Strong's number and source language, as
    owb.validate checks it, and its card links to the term's page. A name
    used of more than one person resolves to the sense for its verse."""
    names = name_cards()
    mine = {t for r in records for t in r["source"]["tokens"]}
    cards, index, tokens = [], {}, {}
    for vid, ws in words.items():
        for w in ws:
            if w["id"] not in mine:
                continue
            card = None
            term = validate.key_term(w["id"], w.get("strong") or "")
            if term:
                key = ("term", term_key(term))
                tr = term_translation(term, lang)
                card = {"type": "term", "lemma": term["lemma"], "title": tr.get("sense", term["sense"]),
                        "english": term_english(term), "note": tr.get("note", term.get("note", "")),
                        "lang": lang if tr else "en", "href": url(lang, term_path(term))}
                if isinstance(term["english"], dict):
                    card["rule"] = term_card_rule(term, lang)
            senses = names.get((word_strong(w), w["lemma"]))
            if senses and not card:
                sense = card_sense(senses, vid)
                if sense:
                    key = ("name", w["lemma"], sense["name"])
                    tr = sense_translation(word_strong(w), w["lemma"], senses.index(sense), lang)
                    card = {"type": "name", "lemma": w["lemma"], "title": tr.get("name", sense["name"]),
                            "kind": sense["kind"], "note": tr.get("note", sense["note"]),
                            "lang": lang if tr else "en"}
                    page_path = entities()[1].get((word_strong(w), w["lemma"], senses.index(sense)))
                    if page_path and lang in entity_languages(page_path):
                        card["href"] = url(lang, page_path)
                    # A place OpenBible.info locates: where it is, for the panel's map.
                    where = places().get(f"{word_strong(w)}|{w['lemma']}|{sense['name']}")
                    if sense["kind"] == "place" and where:
                        card.update({k: where[k] for k in ("at", "sure", "area")})
            more = places_more().get((word_strong(w), w["lemma"]))
            if not card and more and vid in more[2]:
                # A place OpenBible.info locates that has no card of its own yet.
                key = ("more", w["lemma"], more[0])
                card = {"type": "name", "lemma": w["lemma"], "title": more[0], "kind": "place",
                        "note": catalog(lang)["reader.ui"]["card_place_located"], **more[1]}
            if card:
                if key not in index:
                    index[key] = len(cards)
                    cards.append(card)
                tokens[w["id"]] = index[key]
    return {"list": cards, "tokens": tokens}


@functools.lru_cache(maxsize=None)
def book_refs(lang="en"):
    """What the reader needs to link "Mark 14:54" in a note: every book's
    names (English, which the notes are written in, and this language's)
    and the chapters translated so far, which link into the reader; others
    go to search, which says they are not translated yet."""
    names = {}
    for code, name in refs.BOOK_NAMES.items():
        names[name] = code
        local = BOOK_NAMES.get(code, {}).get(lang)
        if local:
            names[local] = code
        # The name before a chapter number too: "Psalm 2:7".
        # In a fixed order: the reader's data is a file named by its hash.
        for form in dict.fromkeys((chapter_book(code), chapter_book(code, lang))):
            names[form] = code
    chapters = {b: sorted(p.chapter for p in ps) for b, ps in books()}
    # For the quotation tags in the text: each book's short name and the
    # name it says in full ("Deut", "Deuteronomy").
    abbr = {code: [forms.get(lang) or chapter_book(code, lang), chapter_book(code, lang)]
            for code, forms in BOOK_ABBREVIATIONS.items()}
    return {"names": names, "chapters": chapters, "search": url(lang, "/search/"), "abbr": abbr}


# A note's reference to a chapter not translated yet shows that verse from a
# public-domain Bible for comparison (data/comparison/, written by
# scripts/extract_comparison.py): the Reina-Valera 1909 on Spanish pages,
# the World English Bible elsewhere. Never Open Word Bible wording.
COMPARISON = {"es": ("rv1909", "Reina-Valera 1909", "es")}
COMPARISON_DEFAULT = ("web", "World English Bible", "en")
# A range in a note ("9:9-15") brings at most this many verses.
COMPARE_MAX_VERSES = 4


@functools.lru_cache(maxsize=None)
def comparison_text(code):
    path = ROOT / "data" / "comparison" / f"{code}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


@functools.lru_cache(maxsize=None)
def ref_pattern(lang):
    """The reader's pattern for "Mark 14:54" or "2 Corinthians 7:9-10" in a
    note (refPattern in reader.js), over the same book names."""
    names = sorted(book_refs(lang)["names"], key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r") (\d+):(\d+)(?:[-–](\d+))?")


def note_texts(record):
    """Every note text the reader links references in: each decision's
    choice, alternatives and reason."""
    for d in record["decisions"]:
        yield d["choice"]
        yield from d["alternatives"]
        yield d["reason"]


def comparison_verses(records, lang="en"):
    """The comparison text for the verses this page's notes name in chapters
    not translated yet, and the edition's name: {"name", "verses":
    {"DEU.25.4": text}, "lang"}. Only the verses the notes need, so the
    page stays small; None when there are none."""
    have = book_refs(lang)["chapters"]
    names = book_refs(lang)["names"]
    code, name, compare_lang = COMPARISON.get(lang, COMPARISON_DEFAULT)
    text = comparison_text(code)
    if not text:
        code, name, compare_lang = COMPARISON_DEFAULT
        text = comparison_text(code)
    verses = {}
    for r in records:
        for note in note_texts(r):
            for m in ref_pattern(lang).finditer(note):
                book, chapter, first = names[m[1]], int(m[2]), int(m[3])
                if chapter in have.get(book, []):
                    continue
                last = int(m[4]) if m[4] and int(m[4]) > first else first
                for v in range(first, min(last, first + COMPARE_MAX_VERSES - 1) + 1):
                    vid = f"{book}.{chapter}.{v}"
                    if vid in text:
                        verses[vid] = text[vid]
    return {"name": name, "lang": compare_lang, "verses": verses} if verses else None


def disputed_block(records, lang="en"):
    """The reader's view of a disputed passage on this page: its records, its
    reference, and the manuscript-reading decision that explains it (shown
    from the note above the passage). None when the page has none."""
    ids = [r["id"] for r in records if disputed_record(r)]
    if not ids:
        return None
    first = next(r for r in records if r["id"] == ids[0])
    note = next((d["id"] for d in first["decisions"] if d["category"] == "text_variant"), None)
    entry = disputed_record(first)
    a, b = refs.parse(first["refs"][0]), refs.parse(entry[1])
    span = f"{a.chapter}:{a.verse}\u2013" + (f"{b.verse}" if a.chapter == b.chapter else f"{b.chapter}:{b.verse}")
    return {"records": ids, "ref": f"{BOOK_NAMES[a.book][lang]} {span}", "note": note,
            "message": entry[2], "article": article_link(entry[3], lang)}


# The article a manuscript-reading footnote links to (web/reader.js openNote).
VARIANTS_ARTICLE = "when-manuscripts-disagree"


@functools.lru_cache(maxsize=None)
def article_link(slug, lang="en"):
    """{"url", "title", "lang"} of an article, in lang where it is translated
    and in English otherwise; None for one not written."""
    for code in dict.fromkeys((lang, "en")):
        found = next((a for a in load_articles(code) if a["slug"] == slug), None)
        if found:
            return {"url": url(lang if code == lang else "en", article_url(found)), "title": found["title"], "lang": code}
    return None


def psalm_title(vid):
    """True for a verse that is only a psalm's title ("A psalm of David ..."),
    which the Hebrew text counts as a verse and English Bibles do not number.
    A chapter's cards quote the psalm itself."""
    return refs.parse(vid).verse == 0


def opening(records, chapter):
    """(record, verse id) for the verse a chapter's cards quote: its first
    verse outside a disputed passage and not a psalm's title, or its first
    verse if every one is skipped."""
    first = None
    for r in records:
        for vid in r["refs"]:
            if refs.parse(vid).chapter == chapter:
                if not disputed(vid) and not psalm_title(vid):
                    return r, vid
                first = first or (r, vid)
    return first


def opening_verse(records, chapter, lang="en"):
    """A passage's opening verse (see opening), Balanced, at the default
    settings: what its Read-page card and its share card quote. In English
    when that sentence is not yet in lang."""
    return verse_text(*opening(records, chapter), lang)


# Previews of other verses (web/reader.js, cross-references): one small file
# per chapter, /verses/<BOOK>/<chapter>.json, fetched only when a reader
# points at a reference into it. Our text at every level, in every language
# it has, with its reader-setting spans and poetry lines kept so the preview
# follows the reader's settings; a verse we have not translated yet has the
# comparison text instead (data/comparison/), in our verse numbering and
# labelled as not ours by the reader.
#   {"v": {"16": {"en": {"L": ..., "B": ..., "R": ...}, ...}},
#    "c": {"web": {"17": "..."}, "rv1909": {"17": "..."}}}
VERSES_DIR = "verses"
COMPARISON_EDITIONS = ("web", "rv1909")


@functools.cache
def comparison_ours(code):
    """A comparison edition's verses by verse Ref in reader numbering. The
    editions number verses as English Bibles do, and so does the site
    (owb/versification.py reader_ids), so each verse keeps its number; only
    3 John 15, which the KJV-numbered editions hold in verse 14, has none."""
    return {refs.parse(eid): text for eid, text in comparison_text(code).items()}


@functools.lru_cache(maxsize=None)
def paragraph_verses():
    """{(book, chapter): frozenset of verse ids that open a paragraph}, our
    numbering (paragraph_starts). A paragraph that opens with a verse's
    second sentence (Philippians 4:5) cannot be marked by verse, so it is
    not."""
    out = {}
    for book, chapter in chapters():
        records, words = load_chapter(book, chapter)
        first = {}
        for r in records:
            for vid in r["refs"]:
                first.setdefault(vid, r["id"])
        starts = set(paragraph_starts(records, words))
        out[book, chapter] = frozenset(
            vid for r in records if r["id"] in starts for vid in r["refs"][:1]
            if refs.parse(vid).chapter == chapter and first[vid] == r["id"])
    return out


def verse_files():
    """{path: text} for every chapter of the Bible (see VERSES_DIR)."""
    ours, seen, lined = {}, set(), {}
    for book, chapter in chapters():
        for r in chapter_records(book, chapter):
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            # A record set in lines in a language sets every verse of it in
            # lines there (web/reader.js poetic), so the edition can set a
            # song inside a prose chapter as poetry and the rest as prose.
            for lang, levels in r["renderings"].items():
                if any(markup.is_poetry(text) for text in levels.values()):
                    for vid in r["refs"]:
                        lined.setdefault(vid, set()).add(lang)
            for vid, langs in record_verses(r).items():
                into = ours.setdefault(vid, {})
                for lang, levels in langs.items():
                    # Two sentences in one verse (Philippians 4:5): one text.
                    have = into.setdefault(lang, {})
                    for level, text in levels.items():
                        have[level] = f"{have[level]} {text}" if level in have else text
    by_chapter = {}
    for vid, langs in ours.items():
        ref = refs.parse(vid)
        by_chapter.setdefault((ref.book, ref.chapter), {"v": {}})["v"][str(ref.verse)] = langs
    # "p": the verses that open a paragraph, for the reader's edition
    # (web/edition.js).
    starts = paragraph_verses()
    for (book, chapter), entry in by_chapter.items():
        entry["p"] = sorted(refs.parse(vid).verse for vid in starts.get((book, chapter), ()))
    # "q": the verses set as poetry, by language, for the edition.
    for vid, langs in lined.items():
        ref = refs.parse(vid)
        if (ref.book, ref.chapter) not in by_chapter:
            continue
        q = by_chapter[ref.book, ref.chapter].setdefault("q", {})
        for lang in langs:
            q.setdefault(lang, []).append(ref.verse)
    for entry in by_chapter.values():
        for lang in entry.get("q", {}):
            entry["q"][lang] = sorted(set(entry["q"][lang]))
    for code in COMPARISON_EDITIONS:
        for ref, text in comparison_ours(code).items():
            if str(ref) in ours:
                continue
            entry = by_chapter.setdefault((ref.book, ref.chapter), {"v": {}})
            entry.setdefault("c", {}).setdefault(code, {})[str(ref.verse)] = text
    return {f"{VERSES_DIR}/{book}/{chapter}.json": json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
            for (book, chapter), entry in by_chapter.items()}


# What the Worker (cloudflare/worker.js, WORKER_PAGES) draws its pages
# from, besides the chapter data, verse files and chapter pages it reads
# like the reader does: each language's page shell (a page with slots for
# the title, description, address and body, so its header, footer and menus
# are the build's own), each language's words and names, and what is the
# same in every language.
WORKER_DIR = "_worker"
WORKER_SLOTS = {"title": "OWBSLOTTITLE", "description": "OWBSLOTDESC", "body": "OWBSLOTBODY", "path": "OWBPATH"}


def worker_shell(lang):
    s = WORKER_SLOTS
    return page(lang, s["title"], s["body"], path=f"/{s['path']}/", current="/read/", description=s["description"])


def worker_language(lang):
    """A language's words for the Worker's pages."""
    c = catalog(lang)
    return {"ui": c["verse_page"], "cui": c["compare.ui"], "levels": c["levels"], "levelPage": c["level_page"],
            "forward": forward(lang), "notTranslated": t(lang, "footer.not_translated"),
            "quotes": owb_languages.READING[lang]["quotes"],
            "books": {b: chapter_book(b, lang) for b, _ in books()},
            "crumbs": {b: book_crumbs(b, lang) for b, _ in books()},
            "chapters": {f"{b}.{ch}": chapter_name(load_chapter(b, ch)[0], b, ch, lang) for b, ch in chapters()},
            # The topics listed in this language, with the verses of their
            # passages, for a verse page's topic links (verse_topics_html).
            "topicsTitle": c["topics"]["title"],
            # A verse page's cross-references (verse_crossrefs_html).
            "crossrefs": {"title": c["reader.crossrefs"], "credit": c["reader.ui"]["crossrefs_credit"]},
            # A verse page's link to Logia's commentary (logia_verse_html).
            "logia": {"title": c["reader.logia"], "verse": c["reader.logia_verse"], "note": c["reader.logia_note"]},
            # A verse page's Updated line (updated_line): the message, and
            # each date the chapters were last changed on, written out.
            "updated": t(lang, "meta.updated", date="{date}"),
            "dates": {m: _date(m, lang) for m in sorted(set(chapter_dates().values()))},
            "topics": [{"href": url(lang, topic_url(x)), "name": topic_name(x, lang),
                        "verses": [v for ref in x["passages"] for v in topic_passage(ref)[2]]}
                       for x in topics_in(lang)]}


def hebrew_numbering():
    """{verse id: its number in Hebrew Bibles} where that differs (Malachi
    4:1 is their 3:19), as verse_page finds it."""
    out = {}
    for book, chapter in chapters():
        if source_language(book) != "hbo":
            continue
        for r in chapter_records(book, chapter):
            for vid in r["refs"]:
                if vid in out:
                    continue
                other = [v for v in r.get("source_refs", []) if vid in versification.reader_ids(v) and v != vid]
                if other:
                    out[vid] = other[0]
    return out


def wide_ranges():
    """[[first, last], ...] code points East Asian Wide or Fullwidth, which
    text_width counts as two: for the Worker's shorten."""
    out = []
    for cp in range(0x110000):
        if unicodedata.east_asian_width(chr(cp)) in "WF":
            if out and out[-1][1] == cp - 1:
                out[-1][1] = cp
            else:
                out.append([cp, cp])
    return out


@functools.cache
def chapter_dates():
    """{"BOOK.chapter": when its files last changed}, where git knows."""
    out = {}
    for b, ch in chapters():
        modified = last_modified(chapter_sources(b, ch))
        if modified:
            out[f"{b}.{ch}"] = modified
    return out


def worker_meta():
    """What is the same in every language."""
    return {"siteUrl": SITE_URL, "siteName": SITE_NAME, "cc0": CC0_URL, "sources": SOURCE_TEXTS,
            # Which build this is: the Worker keeps the pages it draws in
            # Cloudflare's cache under it, so a deploy starts afresh.
            "build": BUILD_STAMP,
            # The API, for searches the Worker passes on (worker.js search).
            "api": API_URL,
            "languages": list(LANGUAGES), "rtl": sorted(owb_languages.RTL), "rtlReading": bool(owb_languages.RTL_READING),
            "digits": owb_languages.DIGITS, "ot": list(refs.OT_CODES), "hebrewNumbers": hebrew_numbering(),
            "levelPaths": LEVEL_PATHS, "slots": WORKER_SLOTS,
            # Readable book addresses (/john/3/ -> /jhn/3/); render.yaml has
            # the main ones (scripts/book_redirects.py).
            "slugs": book_redirects.sources(),
            # The comparison Bibles, whose verses are in editions/ (EDITIONS_DIR).
            "editions": [list(e) for e in EDITIONS],
            # {verse id: how many Logia commentators say something on it} (logia_verse_html).
            "logiaUrl": LOGIA_URL,
            "logia": {f"{key}.{v}": n for key, ch in logia_coverage().items() for v, n in ch["verses"].items()},
            # The languages each chapter is wholly in: those it has level pages in.
            "chapterLanguages": {f"{b}.{ch}": [c for c in LANGUAGES if chapter_indexed(b, ch, c)] for b, ch in chapters()},
            # Characters a search result shows twice as wide (text_width).
            "wide": wide_ranges(),
            "cards": sorted(og_card_chapter(b, ch) for b, ch in chapters()
                            if (OG / f"{og_card_chapter(b, ch)}.jpg").is_file()),
            # {"BOOK.chapter": the last change to its files}, for a verse
            # page's dateModified and Updated line (updated_line).
            "modified": chapter_dates()}


def worker_files():
    """{path: text} of the Worker's own data (see WORKER_DIR)."""
    files = {f"{WORKER_DIR}/meta.json": json.dumps(worker_meta(), ensure_ascii=False, separators=(",", ":"))}
    for lang in LANGUAGES:
        files[f"{WORKER_DIR}/shell-{lang}.html"] = worker_shell(lang)
        files[f"{WORKER_DIR}/{lang}.json"] = json.dumps(worker_language(lang), ensure_ascii=False,
                                                        separators=(",", ":"))
    return files


_WORKER_PAGE = re.compile(r"/(?:([a-z]{2,3})/)?([0-9a-z]{3})/(\d+)/(?:(\d+)|(literal|readable))/")


def worker_draws(href):
    """Whether the Worker draws the page at href (a site path with its
    language), as cloudflare/worker.js routes it."""
    m = _WORKER_PAGE.fullmatch(href)
    if not WORKER_PAGES or not m or m[1] == "en" or m[2].upper() not in refs.BOOK_CODES:
        return False
    lang, book, chapter = m[1] or "en", m[2].upper(), int(m[3])
    if lang not in LANGUAGES or (book, chapter) not in chapter_set():
        return False
    if m[5]:
        return chapter_indexed(book, chapter, lang)
    return lang in chapter_verse_languages(book, chapter).get(f"{book}.{chapter}.{int(m[4])}", ())


def worker_sitemap_entries(built):
    """The sitemap's rows for the pages the Worker draws: every verse in
    each language it is in, and every chapter wholly in a language at its
    Literal and Readable levels. built is the (lang, path) pages already
    listed."""
    out = []
    for book, chapter in chapters():
        sources = chapter_sources(book, chapter)
        for vid, langs in chapter_verse_languages(book, chapter).items():
            for lang in langs:
                if (lang, verse_page_url(vid)) not in built:
                    out.append(SitemapEntry(lang, verse_page_url(vid), sources))
        for lang in LANGUAGES:
            if chapter_indexed(book, chapter, lang):
                out += [SitemapEntry(lang, level_page_url(book, chapter, code), sources) for code in LEVEL_PATHS]
    return out


# Dictionary-word pages (/word/?w=<lemma>, web/word.js): each dictionary
# form in the translation so far, with its glosses, how often and where it
# occurs, and the translation decisions that name it. One page per language
# reads the word from its address; the words are in WORD_SHARDS files,
# /words/<n>.json, a word's n being word_shard() of its lemma, which
# web/word.js computes the same way (tests/word_shard_vectors.json holds
# the two to the same answers). Glosses are MACULA's Berean and Cherith
# glosses; its word-sense fields are never used.
WORDS_DIR = "words"
WORD_SHARDS = 256
WORD_VERSES = 40      # verses listed on a word's page; the rest are counted
WORD_DECISIONS = 30   # decisions listed
WORD_GLOSSES = 6


def word_shard(lemma):
    """FNV-1a (32-bit) of the lemma's UTF-16 code units, modulo WORD_SHARDS:
    what JavaScript's charCodeAt sees, so web/word.js agrees."""
    h = 0x811C9DC5
    data = lemma.encode("utf-16-le")
    for i in range(0, len(data), 2):
        h ^= data[i] | (data[i + 1] << 8)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h % WORD_SHARDS


# How our own text renders each word ("r" in word_entries), counted from
# the Balanced level's word links in the languages that have them. In a link
# that holds several words ("the earth", "his loyal love") only the content
# words are credited: the Greek article and Hebrew prefixes, the object
# marker and pronoun suffixes go with the word they belong to. Leading
# articles and possessives are dropped from English, so "the word" and
# "his word" count as "word".
RENDERING_LANGS = ("en", "ja")
RENDERINGS_SHOWN = 12
_FUNCTION_MORPH = re.compile(r"^(?:T-|T$|PREP$|CONJ$|[RCTS](?:[a-z0-9]|$))")
_LEADING_EN = re.compile(r"^(?:the|a|an|my|your|his|her|its|our|their|this|these|that|those|of)\s+", re.I)


def rendering_key(span, language):
    """A link's words as one rendering: setting spans at their default,
    line and verse marks dropped, and in English lowercased without a
    leading article or possessive."""
    text = markup.flat(markup.render(span))
    text = re.sub(r"\\v \d+\s*", "", text).strip(" ,.;:!?\u201c\u201d\u2018\u2019\"'")
    if language == "en":
        text = text.lower()
        while True:
            shorter = _LEADING_EN.sub("", text, count=1)
            if shorter == text:
                break
            text = shorter
    return text.strip()


def credited_tokens(tokens, by_id):
    """The tokens of one alignment that its words render (see above)."""
    known = [t for t in tokens if t in by_id]
    content = [t for t in known if not _FUNCTION_MORPH.match(by_id[t][1].get("morph", ""))]
    return content or known


def word_entries():
    """word_index()'s entries: {lemma: entry} (see word_index)."""
    return word_index()[0]


@functools.cache
def word_index():
    """({lemma: entry}, {English word: {lemma: count}}): the entries, and for
    each word of the Balanced English's word links the source words behind
    it (behind_files).

    An entry is {lemma: entry} for every dictionary form in the translated sentences:
    {"s": Strong's, "lang": "grc"/"hbo"/"arc", "tr": transliteration (Greek),
     "g": [[gloss, count], ...], "n": occurrences, "b": [[book, verses], ...],
     "v": [verse id, ...] (the first WORD_VERSES), "d": [decision, ...],
     "t": key-term slug, "r": {language: [[rendering, count, first verse id], ...]} (RENDERING_LANGS),
     "rn": {language: links counted}}. Callers must not change the result: it is cached. A decision is {"v": verse id, "layer", "c":
     category, "ch": choice, "lang": its language or null, "u": uncertain}."""
    entries, seen = {}, set()
    renderings, behind = {}, {}
    terms = {term_key(term): term_slug(term) for term in validate.KEY_TERMS.values()}
    for book, chapter in chapters():
        records, words = load_chapter(book, chapter)
        by_id = {w["id"]: (vid, w) for vid, ws in words.items() for w in ws}
        for r in records:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            for token in r["source"]["tokens"]:
                if token not in by_id:
                    continue
                vid, w = by_id[token]
                language = "grc" if book in refs.CODE_TO_SBLGNT else ("arc" if w.get("lang") == "A" else "hbo")
                e = entries.setdefault(w["lemma"], {"s": w.get("strong", ""), "lang": language, "glosses": {},
                                                    "n": 0, "verses": [], "d": []})
                e["n"] += 1
                if not e["verses"] or e["verses"][-1] != vid:
                    e["verses"].append(vid)
                gloss = (w.get("english") or w.get("gloss") or "").replace(".", " ").strip()
                if gloss:
                    e["glosses"][gloss] = e["glosses"].get(gloss, 0) + 1
            for a in r.get("alignments", ()):
                if a.get("level") != "B" or a.get("language") not in RENDERING_LANGS:
                    continue
                key = rendering_key(a.get("target_span", ""), a["language"])
                if not key:
                    continue
                credited = credited_tokens(a["tokens"], by_id)
                if a["language"] == "en":
                    for word in set(re.findall(r"[a-z]+(?:'[a-z]+)?", key)):
                        for token in credited:
                            lemma = by_id[token][1]["lemma"]
                            under = behind.setdefault(word, {})
                            under[lemma] = under.get(lemma, 0) + 1
                for token in credited:
                    vid, w = by_id[token]
                    counts = renderings.setdefault(w["lemma"], {}).setdefault(a["language"], {})
                    if key in counts:
                        counts[key][0] += 1
                    else:
                        counts[key] = [1, vid]
            for d in r["decisions"]:
                lemmas = []
                for token in d["tokens"]:
                    if token in by_id and by_id[token][1]["lemma"] not in lemmas:
                        lemmas.append(by_id[token][1]["lemma"])
                for lemma in lemmas:
                    if lemma in entries and len(entries[lemma]["d"]) < WORD_DECISIONS:
                        vid = by_id[next(t for t in d["tokens"] if t in by_id)][0]
                        entries[lemma]["d"].append({"v": vid, "layer": d["layer"], "c": d["category"],
                                                    "ch": plain(d["choice"]), "lang": d.get("language"),
                                                    "u": bool(d.get("uncertain"))})
    out = {}
    for lemma, e in entries.items():
        verses = sorted(set(e["verses"]), key=lambda vid: refs.parse(vid).sort_key())
        books_ = {}
        for vid in verses:
            books_[vid.split(".")[0]] = books_.get(vid.split(".")[0], 0) + 1
        entry = {"s": e["s"], "lang": e["lang"], "n": e["n"],
                 "g": sorted(e["glosses"].items(), key=lambda g: (-g[1], g[0]))[:WORD_GLOSSES],
                 "b": list(books_.items()), "v": verses[:WORD_VERSES], "d": e["d"]}
        if e["lang"] == "grc":
            entry["tr"] = translit.greek(lemma)
        slug = terms.get(("hbo" if e["lang"] == "arc" else e["lang"], e["s"]))
        if slug:
            entry["t"] = slug
        if lemma in renderings:
            entry["r"], entry["rn"] = {}, {}
            for language, counts in renderings[lemma].items():
                ranked = sorted(counts.items(), key=lambda kv: (-kv[1][0], refs.parse(kv[1][1]).sort_key(), kv[0]))
                entry["r"][language] = [[k, n, vid] for k, (n, vid) in ranked[:RENDERINGS_SHOWN]]
                entry["rn"][language] = sum(n for n, _ in counts.values())
        out[lemma] = entry
    return out, behind


BEHIND_DIR = "behind"
BEHIND_SHOWN = 10


def behind_files():
    """{path: text}: for each English word of the Balanced text's word links,
    the Hebrew, Aramaic and Greek words it renders, most often first, as
    [[lemma, times, commonest gloss, "grc"/"hbo"/"arc"], ...], in
    WORD_SHARDS shards by word_shard of the English word. Search shows them
    above the results for a one-word English query ("love": חֶסֶד, ἀγάπη,
    אָהֵב...)."""
    entries, behind = word_index()
    shards = {}
    for word, lemmas in behind.items():
        ranked = sorted(lemmas.items(), key=lambda kv: (-kv[1], kv[0]))[:BEHIND_SHOWN]
        shards.setdefault(word_shard(word), {})[word] = [
            [lm, n, entries[lm]["g"][0][0] if entries[lm]["g"] else "", entries[lm]["lang"]] for lm, n in ranked]
    return {f"{BEHIND_DIR}/{n}.json": json.dumps(shards.get(n, {}), ensure_ascii=False, separators=(",", ":"))
            for n in range(WORD_SHARDS)}


def word_files():
    """{path: text} for the WORD_SHARDS shards of word_entries()."""
    shards = {}
    for lemma, entry in word_entries().items():
        # "p": the word's own page, which the English ?w= page leads to.
        own = {"p": word_path(lemma)} if word_has_page(entry) else {}
        shards.setdefault(word_shard(lemma), {})[lemma] = {**entry, **own}
    return {f"{WORDS_DIR}/{n}.json": json.dumps(shards.get(n, {}), ensure_ascii=False, separators=(",", ":"))
            for n in range(WORD_SHARDS)}


def word_url(lang, lemma=None):
    return url(lang, "/word/") + (f"?w={urllib.parse.quote(lemma)}" if lemma else "")


# Static word pages: one page per dictionary word at
# /word/<slug>/ (word_slugs), with what web/word.js shows for /word/?w=, so
# search engines can find a word by its form, its transliteration or its
# Strong's number ("agape meaning", "G26"). The page carries the same data
# as the ?w= page with its lemma, so web/word.js adds the word list to it;
# the ?w= page sends the reader on to it. Index pages list every word of a
# language, most frequent first, WORD_INDEX_PAGE to a page. The glosses and
# decisions are in English, so the pages are in English and in the
# word-linked languages, which say how they render the word
# (word_page_languages). A word found
# fewer than WORD_PAGE_MIN times has no page of its own (the site is over
# 3 GB already): the lists link it to its ?w= page.
WORD_LANGUAGES = ("grc", "hbo", "arc")
WORD_INDEX_PAGE = 500
WORD_PAGE_MIN = 5


def word_has_page(entry):
    return entry["n"] >= WORD_PAGE_MIN


# A word's page is in English and in each other language whose text is
# word-linked (RENDERING_LANGS) and renders the word, so that the page says
# how that language's translation renders it; elsewhere it would be the
# English page in other clothes. The glosses and the decisions' choices
# stay in English (MACULA's glosses, the notes until translated).
def word_page_languages(entry):
    return tuple(lang for lang in RENDERING_LANGS if lang == "en" or entry.get("r", {}).get(lang))


def entry_strong(entry):
    """A word's Strong's number as people write it: "G26", "H871a"."""
    return ("G" if entry["lang"] == "grc" else "H") + entry["s"].lstrip("0")


def word_translit(lemma, entry):
    """A word's transliteration: Greek's from the entry, Hebrew's and
    Aramaic's from owb.translit."""
    return entry.get("tr") or translit.hebrew(lemma)


@functools.cache
def word_slugs():
    """{lemma: slug} for every word: its Strong's number and its
    transliteration ("g26-agape", "h430-elohim"), with -2, -3 for a word
    that would share another's (lemmas in their sort order)."""
    out, taken = {}, set()
    entries = word_entries()
    for lemma in sorted(entries):
        e = entries[lemma]
        slug = f"{entry_strong(e).lower()}-{slugify(word_translit(lemma, e))}"
        n, base = 2, slug
        while slug in taken:
            slug, n = f"{base}-{n}", n + 1
        taken.add(slug)
        out[lemma] = slug
    return out


def word_path(lemma):
    return f"/word/{word_slugs()[lemma]}/"


def word_index_path(language, page_no=1):
    return f"/word/{WORD_INDEX_NAMES[language]}/" + (f"{page_no}/" if page_no > 1 else "")


WORD_INDEX_NAMES = {"grc": "greek", "hbo": "hebrew", "arc": "aramaic"}


def word_data(lang, lemma=None):
    """What web/word.js reads from a word page: its labels and addresses,
    and on a static page the page's lemma."""
    ui = catalog(lang)["word.ui"]
    reader = catalog(lang)["reader.ui"]
    data = {"lang": lang, "ui": ui, "category": reader["category"], "notesLanguage": reader.get("notes_language", ""),
            "wordsUrl": f"/{WORDS_DIR}/", "shards": WORD_SHARDS, "chapterUrl": url(lang, "/"),
            "termUrl": url(lang, "/terms/"), "searchUrl": url(lang, "/search/"), "savedUrl": url(lang, "/saved/"),
            "books": {code: chapter_book(code, lang) for code in refs.BOOK_CODES},
            "bookNames": {code: BOOK_NAMES[code][lang] for code in refs.BOOK_CODES if code in BOOK_NAMES},
            # The languages besides English with word pages (word_page_languages).
            "pageLangs": [code for code in RENDERING_LANGS if code != "en"]}
    if lemma:
        data["lemma"] = lemma
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def word_static_html(lemma, e, lang="en"):
    """A word's sections as web/word.js draws them (show), for the page as
    served: glosses, where it occurs, its key term, and the decisions that
    name it."""
    esc = html.escape
    ui = catalog(lang)["word.ui"]
    category = catalog(lang)["reader.ui"]["category"]

    def verse(vid):
        b, c, v = vid.split(".")
        return (f'<a href="{url(lang, chapter_url(b, int(c)))}#v{v}">'
                f'{esc(chapter_book(b, lang))} {c}:{v}</a>')
    out = []
    if e["g"]:
        tags = "".join(f'<li class="tag">{esc(g)}<span class="word-count"> {n}</span></li>' for g, n in e["g"])
        out.append(f'<section class="word-section"><h2 class="label">{ui["glosses"]}</h2>'
                   f'<ul class="tags">{tags}</ul><p class="word-note">{ui["glosses_note"]}</p></section>')
    out.append(renderings_html(e, lang))
    verses = sum(n for _, n in e["b"])
    total = ui["count_one"] if e["n"] == 1 else ui["count"].replace("{n}", str(e["n"])).replace("{v}", str(verses))
    books_ = " · ".join(f"<span>{esc(BOOK_NAMES.get(b, {}).get(lang, b))} {n}</span>" for b, n in e["b"])
    uses = "".join(verse(vid).replace("<a ", '<a class="use" ', 1) for vid in e["v"])
    more = (f'<p class="word-note">{ui["more"].replace("{n}", str(verses - len(e["v"])))}</p>'
            if verses > len(e["v"]) else "")
    out.append(f'<section class="word-section"><h2 class="label">{ui["where"]}</h2>'
               f'<p class="word-total">{total}</p><p class="word-books">{books_}</p>'
               f'<p class="uses-list">{uses}</p>{more}</section>')
    if e.get("t"):
        out.append(f'<p class="word-term"><a class="button ghost" href="{url(lang, "/terms/")}{e["t"]}/">'
                   f'{ui["term"]} \u2192</a></p>')
    if lang == "en":
        language = "grc" if e["lang"] == "grc" else "hbo"
        out.append(f'<p class="fine"><a href="/grammar/find/?language={language}&amp;lemma={urllib.parse.quote(lemma)}">'
                   f'Every form of this word, by grammar</a></p>')
    decisions = [d for d in e["d"] if d["layer"] == "meaning" or d["lang"] == lang]
    cards = []
    for d in decisions:
        kind = ui["meaning"] if d["layer"] == "meaning" else ui["wording"]
        if category.get(d["c"]):
            kind += f" · {category[d['c']]}"
        unsure = f'<span class="badge unc">{ui["uncertain"]}</span>' if d["u"] else ""
        cards.append(f'<article class="cmp-card"><p class="cmp-cat">{verse(d["v"])}<span>· {kind}</span>{unsure}</p>'
                     f'<p class="cmp-choice">{esc(d["ch"])}</p></article>')
    out.append(f'<section class="word-section"><h2 class="label">{ui["decisions"]}</h2>'
               + ("".join(cards) or f'<p class="word-note">{ui["none"]}</p>') + "</section>")
    return "".join(out)


def renderings_html(e, lang):
    """How our text renders the word in lang (word_entries "r"), each
    rendering linked to its first verse, or "" where lang has no links."""
    rows = e.get("r", {}).get(lang)
    if not rows:
        return ""
    esc = html.escape
    ui = catalog(lang)["word.ui"]
    top = rows[0][1]
    items = []
    for text, n, vid in rows:
        b, c, v = vid.split(".")
        href = f'{url(lang, chapter_url(b, int(c)))}#v{v}'
        items.append(f'<li><a href="{href}" title="{esc(verse_label(vid, lang))}">{esc(text)}</a>'
                     f'<span class="bar" aria-hidden="true"><i style="width:{max(2, round(100 * n / top))}%"></i></span>'
                     f'<span class="word-count">{n}</span></li>')
    return (f'<section class="word-section"><h2 class="label">{ui["renderings"]}</h2>'
            f'<ol class="renderings">{"".join(items)}</ol>'
            f'<p class="word-note">{ui["renderings_note"].replace("{n}", str(e["rn"][lang]))}</p></section>')


def verse_label(vid, lang):
    b, c, v = vid.split(".")
    return f"{chapter_book(b, lang)} {c}:{v}"


def word_static_page(lemma, e, lang="en"):
    """A word's own page (see word_slugs)."""
    esc = html.escape
    ui = catalog(lang)["word.ui"]
    script = "grc" if e["lang"] == "grc" else "he"
    tr = word_translit(lemma, e)
    strong = entry_strong(e)
    language = ui["lang_" + e["lang"]]
    dek = " · ".join(x for x in (tr, language, f'{ui["strong"]} {strong}') if x)
    # The description gives how the page's language renders the word, or in
    # English its commonest glosses.
    glosses = ", ".join(g for g, _ in e["g"][:3]) if lang == "en" else \
        ("\u3001" if lang in ("ja", "zh") else ", ").join(r for r, _, _ in e.get("r", {}).get(lang, [])[:3])
    title = t(lang, "word.page_title", tr=tr, lemma=lemma, language=language, strong=strong)
    description = t(lang, "word.page_description", tr=tr, lemma=lemma, language=language, strong=strong,
                    glosses=glosses or "\u2013", n=e["n"])
    path = word_path(lemma)
    ld = ld_script({"@context": "https://schema.org", "@type": "DefinedTerm", "name": lemma,
                    "alternateName": [tr, strong], "termCode": strong, "inLanguage": e["lang"],
                    "description": glosses, "url": SITE_URL + url(lang, path),
                    "inDefinedTermSet": {"@type": "DefinedTermSet", "name": t(lang, "word.index_title", language=language),
                                         "url": SITE_URL + url(lang, word_index_path(e["lang"]))}})
    crumbs = breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, "word.title"), "/word/"),
                                  (t(lang, "word.index_title", language=language), word_index_path(e["lang"])),
                                  (f"{lemma} ({tr})", path)])
    body = f"""
<header class="page-head word-head">
<p class="eyebrow"><a href="{url(lang, word_index_path(e["lang"]))}">{t(lang, "word.index_title", language=language)}</a></p>
<h1 id="word-title" lang="{script}"{' dir="rtl"' if script == "he" else ""}>{esc(lemma)}</h1>
<p class="dek" id="word-dek">{esc(dek)}</p>
</header>
<p class="sr-only" id="word-status" aria-live="polite"></p>
<div class="word" id="word">{word_static_html(lemma, e, lang)}</div>
<script type="application/json" id="word-data">{word_data(lang, lemma)}</script>
<script src="{asset("word.js")}" defer></script>
{ld}
{crumbs}
"""
    return page(lang, title, body, path=path, current="/read/", description=shorten(description),
                translated=word_page_languages(e), og=[("og:type", "article")], indexed=word_indexed(e))


def word_index_pages(lang="en"):
    """{path: page}: each language's words, most frequent first, a page
    of WORD_INDEX_PAGE at a time, each with its transliteration, Strong's
    number and commonest gloss."""
    esc = html.escape
    ui = catalog(lang)["word.ui"]
    entries = word_entries()
    out = {}
    for language in WORD_LANGUAGES:
        words = sorted((lm for lm, e in entries.items() if e["lang"] == language),
                       key=lambda lm: (-entries[lm]["n"], word_slugs()[lm]))
        name = ui["lang_" + language]
        pages = [words[i:i + WORD_INDEX_PAGE] for i in range(0, len(words), WORD_INDEX_PAGE)] or [[]]
        script = "grc" if language == "grc" else "he"
        for n, chunk in enumerate(pages, 1):
            rows = "".join(
                f'<li><a href="{word_link(lang, lm)}"><span lang="{script}">{esc(lm)}</span> '
                f'<span class="ent-hint">{esc(word_translit(lm, entries[lm]))} · {entry_strong(entries[lm])}'
                + (f" · {esc(entries[lm]['g'][0][0])}" if entries[lm]["g"] else "")
                + f' · {entries[lm]["n"]}\u00d7</span></a></li>' for lm in chunk)
            nav = " ".join(f'<a href="{url(lang, word_index_path(language, k))}"'
                           + (' aria-current="page"' if k == n else "") + f">{k}</a>" for k in range(1, len(pages) + 1))
            others = " · ".join(f'<a href="{url(lang, word_index_path(o))}">{t(lang, "word.index_title", language=ui["lang_" + o])}</a>'
                                for o in WORD_LANGUAGES if o != language)
            title = t(lang, "word.index_title", language=name)
            body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{url(lang, "/word/")}">{t(lang, "word.title")}</a></p>
<h1>{title}</h1>
<p class="dek">{t(lang, "word.index_dek", language=name, n=len(words))}</p>
<p class="fine">{others}</p>
</header>
{f'<nav class="ent-letters" aria-label="{t(lang, "word.index_pages")}">{nav}</nav>' if len(pages) > 1 else ""}
<ol class="ent-list word-index" start="{(n - 1) * WORD_INDEX_PAGE + 1}">{rows}</ol>
"""
            path = word_index_path(language, n)
            out[path] = page(lang, title if n == 1 else f"{title} ({n})", body, path=path, current="/read/",
                             description=shorten(t(lang, "word.index_dek", language=name, n=len(words))),
                             translated=RENDERING_LANGS)
    return out


def word_link(lang, lemma):
    """Where a word links in lang: its own page there, or its ?w= page."""
    e = word_entries()[lemma]
    return url(lang, word_path(lemma)) if word_has_page(e) and lang in word_page_languages(e) else word_url(lang, lemma)


def word_page(lang="en"):
    blob = word_data(lang)
    # The word lists (in English and the word-linked languages, as the word
    # pages are) for readers and crawlers that come without a word.
    ui = catalog(lang)["word.ui"]
    home = lang if lang in RENDERING_LANGS else "en"
    hreflang = "" if home == lang else ' hreflang="en"'
    browse = " · ".join(f'<a href="{url(home, word_index_path(o))}"{hreflang}>'
                        f'{t(lang, "word.index_title", language=ui["lang_" + o])}</a>' for o in WORD_LANGUAGES)
    body = f"""
<header class="page-head word-head">
<p class="eyebrow">{t(lang, "word.title")}</p>
<h1 id="word-title">{t(lang, "word.heading")}</h1>
<p class="dek" id="word-dek">{t(lang, "word.dek")}</p>
<p class="fine word-browse">{t(lang, "word.browse")} {browse}</p>
</header>
<noscript><p class="notice">{t(lang, "word.noscript")}</p></noscript>
<p class="sr-only" id="word-status" aria-live="polite"></p>
<div class="word" id="word"></div>
<script type="application/json" id="word-data">{blob}</script>
<script src="{asset("word.js")}" defer></script>
"""
    return page(lang, t(lang, "word.title"), body, path="/word/", current="/read/", description=t(lang, "word.dek"))


# The comparison page (/compare/, web/compare.js): one verse of ours at its
# three levels beside public-domain Bibles, with the decisions that say why
# ours reads as it does. One page per language takes the verse from its
# address (?v=JHN.3.16), so there is no page per verse. Our text and the
# decisions come from the verse's chapter page (its owb-data); the other
# Bibles from /editions/<BOOK>/<chapter>.json, in our verse numbering.
# They are for comparison only, never the basis of our wording.
EDITIONS_DIR = "editions"
EDITIONS = (("bsb", "Berean Standard Bible", "en"), ("web", "World English Bible", "en"),
            ("kjv", "King James Version", "en"), ("asv", "American Standard Version", "en"),
            ("ylt", "Young's Literal Translation (NT)", "en"), ("rv1909", "Reina-Valera 1909", "es"))


def editions_files():
    """{path: text} for every chapter: each edition's verses there."""
    by_chapter = {}
    for code, _, _ in EDITIONS:
        for ref, text in comparison_ours(code).items():
            by_chapter.setdefault((ref.book, ref.chapter), {}).setdefault(code, {})[str(ref.verse)] = text
    return {f"{EDITIONS_DIR}/{book}/{chapter}.json": json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
            for (book, chapter), entry in by_chapter.items()}


def compare_url(lang, vid=None):
    return url(lang, "/compare/") + (f"?v={vid}" if vid else "")


def compare_page(lang="en"):
    ui = catalog(lang)["compare.ui"]
    reader = catalog(lang)["reader.ui"]
    # The Spanish page sets its own Bible first.
    editions = sorted(EDITIONS, key=lambda e: e[2] != lang)
    data = {"lang": lang, "ui": ui, "levels": catalog(lang)["levels"],
            "category": reader["category"], "notesLanguage": reader.get("notes_language", ""),
            "editions": [list(e) for e in editions], "editionsUrl": f"/{EDITIONS_DIR}/",
            "chapterUrl": url(lang, "/"), "books": {code: chapter_book(code, lang) for code in refs.BOOK_CODES},
            "names": book_refs(lang)["names"], "chapters": book_refs(lang)["chapters"],
            "counts": BOOK_CHAPTERS,
            "start": "JHN.3.16"}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    body = f"""
<header class="page-head compare-head">
<p class="eyebrow">{t(lang, "compare.title")}</p>
<h1 id="cmp-title">{t(lang, "compare.heading")}</h1>
<p class="dek">{t(lang, "compare.dek")}</p>
</header>
<form class="search-box cmp-form" id="cmp-form" action="{url(lang, "/compare/")}" method="get">
{icon(ICONS["search"], 20)}
<input type="search" name="ref" id="cmp-ref" autocomplete="off" spellcheck="false" placeholder="{html.escape(ui["pick"])}" aria-label="{html.escape(ui["pick"])}">
</form>
<noscript><p class="notice">{t(lang, "compare.noscript")}</p></noscript>
<p class="sr-only" id="cmp-status" aria-live="polite"></p>
<div class="cmp" id="cmp"></div>
<p class="fine">{t(lang, "compare.licences")}</p>
<script type="application/json" id="cmp-data">{blob}</script>
<script src="{asset("markup.js")}" defer></script>
<script src="{asset("compare.js")}" defer></script>
"""
    return page(lang, t(lang, "compare.title"), body, path="/compare/", current="/read/",
                description=t(lang, "compare.dek"))


def verse_text(r, vid, lang="en"):
    """One verse of a record, Balanced, at the default settings, in lang or
    in English when the sentence is not yet in lang."""
    # split keeps each marker's verse number: [text, "13", text, "14", text].
    parts = markup.VERSE.split(r["renderings"][text_lang(r, lang)]["B"])
    numbers = [str(refs.parse(r["refs"][0]).verse)] + parts[1::2]
    return plain(parts[2 * numbers.index(str(refs.parse(vid).verse))].strip())


# A quoted verse in each language's quotation marks (English curly quotes
# otherwise). French sets its guillemets off with no-break spaces.
def inner_quotes(text):
    """A verse to be shown inside double quotes: its own speech takes single
    quotes, and speech inside that speech (Exodus 4:1) double ones. Speech
    that runs on into the next verse (Genesis 9:1) is closed, so the marks
    stay balanced. A closing single quote with no quotation open, or between
    letters, is an apostrophe (Moses’ father-in-law, Aaron’s sons) and stays."""
    out, open_ = [], []
    for i, ch in enumerate(text):
        if ch in "\u201c\u2018":
            open_.append(ch)
            out.append("\u2018" if ch == "\u201c" else "\u201c")
        elif ch == "\u201d":
            if open_ and open_[-1] == "\u201c":
                open_.pop()
            out.append("\u2019")
        elif ch == "\u2019" and open_ and open_[-1] == "\u2018" and not (
                text[i - 1:i].isalpha() and text[i + 1:i + 2].isalpha()):
            open_.pop()
            out.append("\u201d")
        else:
            out.append(ch)
    out += ["\u2019" if ch == "\u201c" else "\u201d" for ch in reversed(open_)]
    return "".join(out)


def quoted_inner(q):
    """What a verse's own quotation marks become inside the quotes q
    (data/languages.json): single ones inside English-style and German
    double quotes; inside guillemets they stay."""
    if q.startswith("&ldquo;"):
        return inner_quotes
    if q.startswith("&bdquo;"):
        return german_inner
    return lambda text: text


def german_inner(text):
    """inner_quotes for German: a verse shown inside \u201e...\u201c takes
    \u201a...\u2018 for its own speech."""
    return text.translate({0x201E: 0x201A, 0x201C: 0x2018})


def passage_card(book, chapter, lang="en"):
    """A passage as a card in the article-card style: its opening verse at
    the default settings, and how much of it is translated into lang and
    recorded (its meaning decisions and its rendering decisions for lang)."""
    every = chapter_records(book, chapter)
    records = [r for r in every if lang in r["renderings"]] or every
    verses = own_verses(records, chapter)
    shown = [d for r in records for d in r["decisions"] if d["language"] in (None, lang)]
    r0 = opening(records, chapter)[0]
    quote = opening_verse(records, chapter, lang)
    meta = t(lang, "card.meta", verses=len(verses), sentences=len(records),
             decisions=len(shown), uncertain=sum(d["uncertain"] for d in shown))
    if len(records) < len(every):
        meta += " &middot; " + t(lang, "card.coverage", n=len(records), total=len(every))
    # Each language's marks around a quoted verse (data/languages.json);
    # inside English-style double quotes, a quote's own marks become single.
    q = owb_languages.READING[lang]["quotes"]
    quote = quoted_inner(q)(quote)
    return (f'<li{part_attr(book)}><a class="a-card p-card" href="{url(lang, chapter_url(book, chapter))}">'
            f'<span class="a-section">{BOOK_NAMES[book][lang]} &middot; {languages_label(every)}</span>'
            f'<span class="a-title">{display(chapter_name(records, book, chapter, lang))}</span>'
            f'<span class="p-opening"{lang_attr(text_lang(r0, lang), lang)}>{q.format(display(quote))}</span>'
            f'<span class="a-meta">{meta}</span></a></li>')


def resume_link(lang, cls="button"):
    """A link back to the verse the reader was last at, hidden until
    web/site.js finds one saved by web/reader.js (owb.place). It names the
    passage in the page's language from the book names nav-<lang>.js
    carries (footer_data), once for every page in the language."""
    return (f'<a class="{cls}" data-resume hidden data-label="{html.escape(t(lang, "resume.link"))}" '
            f'data-prefix="{url(lang, "")}" href="{url(lang, "/read/")}">'
            f'{icon(ICONS["book"])}<span>{t(lang, "nav.read")}</span></a>')


def offline_book_path(lang):
    """Where a language's book files list is (offline_book_files), with a
    version so a changed list is fetched afresh."""
    digest = hashlib.sha256(offline_book_files(lang).encode()).hexdigest()[:10]
    return f"/offline-books/{lang}.json?v={digest}"


@functools.lru_cache(maxsize=None)
def offline_book_files(lang):
    """For each book in lang, the chapters' shared reader data that its pages
    load (chapter_shared, and chapter_language_data for the languages each
    page shows), as JSON: web/site.js fetches it when a book is saved. In
    the Read page's buttons it was 170 KB of every visit."""
    return json.dumps({book: [u for p in chaps for u in [chapter_shared(p.book, p.chapter)[1]]
                              + [chapter_language_data(p.book, p.chapter, code)[1]
                                 for code in page_texts(load_chapter(p.book, p.chapter)[0], lang)]]
                       for book, chaps in books(lang)}, separators=(",", ":"))


def save_button(book, chaps, lang):
    """A book's "Save for offline" button on the Read page: web/site.js
    stores the pages it names in the owb-books cache, which web/sw.js reads
    when there is no connection, and the chapters' shared reader data
    (offline_book_files). Hidden where the browser cannot."""
    pages = json.dumps([url(lang, chapter_url(p.book, p.chapter)) for p in chaps])
    labels = "".join(f' data-{k}="{html.escape(t(lang, "offline." + k))}"'
                     for k in ("save", "saving", "saved", "failed"))
    return (f'<button type="button" class="save-book" hidden data-book="{book}" '
            f'data-name="{html.escape(BOOK_NAMES[book][lang])}" data-pages="{html.escape(pages)}" '
            f'data-files-src="{offline_book_path(lang)}"{labels}>'
            f'{icon(ICONS["download"], 16)}<span>{t(lang, "offline.save")}</span></button>')


def offline_files(lang):
    """What a saved book needs besides its pages and what web/sw.js keeps
    anyway: the reader, its data for the language, the word index and the
    fonts."""
    fonts = sorted(f"/fonts/{f.name}" for f in (ROOT / "web" / "fonts").glob("*.woff2"))
    return [url(lang, "/read/"), asset("markup.js"), asset("reader.js"), reader_shared(lang)[1],
            word_uses()[1]] + fonts


def read_page(lang="en"):
    """Every book translated so far, a tile each under its testament. A tile
    opens in place (/read/#jhn opens it too, web/site.js): a pill per
    chapter, the book's page and saving it for offline reading. (A card per
    chapter made the page 1.2 MB; the book pages outline the chapters.)"""
    tiles = {"old_testament": [], "new_testament": []}
    for book, chaps in books(lang):
        done, total, progress = book_progress(book, chaps, lang)
        name = BOOK_NAMES[book][lang]
        # The book's page, where it has one.
        page_link = (f'<a class="book-page-link" href="{url(lang, book_url(book))}">'
                     f'{catalog(lang)["book_page"]["title"].replace("{book}", name)}&nbsp;{forward(lang)}</a>'
                     if lang in book_languages(book) else "")
        testament = "old_testament" if book in refs.OT_CODES else "new_testament"
        tiles[testament].append(
            f'<li class="book-item"{part_attr(book)}><details id="{book.lower()}">'
            f'<summary class="book-tile"><span class="book-tile-name">{name}</span>'
            f'<span class="book-progress{" done" if done == total else ""}">{progress}</span>'
            f'{meter(done, total)}</summary>'
            f'<div class="book-open"><div class="chap-pills"{read_label(lang)}>{chapter_pills(chaps, lang, total=total)}</div>'
            f'<p class="book-open-links">{page_link}{save_button(book, chaps, lang)}</p>'
            f'</div></details></li>')
    index = "".join(
        f'<section class="book-index-group" aria-labelledby="ix-{key}"><h2 class="label" id="ix-{key}">'
        f'<a href="{url(lang, book_group_url(key.replace("_", "-")))}">{t(lang, "footer." + key)}</a></h2>'
        f'<ul class="book-tiles">{"".join(items)}</ul></section>'
        for key, items in tiles.items() if items)
    cards = f'<nav class="book-index" aria-label="{t(lang, "read.books")}">{index}</nav>\n'
    body = f"""
<header class="page-head" data-offline-files="{html.escape(json.dumps(offline_files(lang)))}">
<p class="eyebrow">{t(lang, "read.title")}</p>
<h1>{t(lang, "read.heading")}</h1>
<p class="dek">{t(lang, "read.dek", n=len(complete_languages()))}</p>
<p class="actions">{resume_link(lang)}<a class="button ghost" href="{url(lang, "/saved/")}">{icon(ICONS["bookmark"])}{t(lang, "saved.title")}</a>
<a class="button ghost" href="{url(lang, "/plans/")}">{icon(ICONS["calendar"])}{t(lang, "nav.plans")}</a></p>
</header>
{cards}
<section class="how" aria-labelledby="how-h">
<h2 id="how-h">{t(lang, "read.how")}</h2>
<ol class="steps">
<li>{t(lang, "read.step1")}</li>
<li>{t(lang, "read.step2")}</li>
<li>{t(lang, "read.step3")}</li>
</ol>
</section>
"""
    return page(lang, t(lang, "read.title"), body, path="/read/", current="/read/",
                description=t(lang, "meta.read_description"))


# Reading plans (data/plans.json, web/plans.js): a book or a few, a day's
# chapters at a time. A plan is offered in a language only when every chapter
# in it is translated in that language. A reader's progress is kept in this
# browser only (owb.plans), by web/plans.js.
PLAN_DATA = ROOT / "data" / "plans.json"


class Plan(NamedTuple):
    id: str
    name: dict
    days: tuple  # of tuples of (book, chapter)


@functools.lru_cache(maxsize=None)
def load_plans():
    """Every plan in data/plans.json, in its order. Days list chapters as
    readers see them (NIV numbering: Malachi has 4, Joel 3)."""
    out = []
    for p in json.loads(PLAN_DATA.read_text(encoding="utf-8"))["plans"]:
        days = tuple(tuple((ref.split(".")[0], int(ref.split(".")[1])) for ref in day) for day in p["days"])
        out.append(Plan(p["id"], p["name"], days))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def source_chapter_verses(book, chapter):
    """A chapter's verse ids as content/ numbers them (its word extract)."""
    path = words_path(book, chapter)
    return tuple(json.loads(path.read_text(encoding="utf-8"))["verses"]) if path.exists() else ()


def drafted_chapters(lang):
    """The (book, chapter) pairs a reader can read whole in lang: every verse
    translated, every sentence in lang."""
    return {(p.book, p.chapter) for p in passages_in(lang) if p.complete}


def plan_readable(plan, drafted):
    """Whether every chapter of plan is among drafted (drafted_chapters)."""
    return all(bc in drafted for day in plan.days for bc in day)


def available_plans(lang):
    """The plans offered in lang: those it can read whole."""
    drafted = drafted_chapters(lang)
    return [p for p in load_plans() if plan_readable(p, drafted)]


def plan_url(plan):
    return f"/plans/{plan.id}/"


def plan_ref(book, chapter, lang="en"):
    """A whole chapter's name in a plan: "Mark 7", "Psalm 23"."""
    return f"{chapter_book(book, lang)} {chapter}"


def plan_length(plan, lang="en"):
    """"16 days · a chapter a day"."""
    daily = all(len(day) == 1 for day in plan.days)
    return t(lang, "plans.length", n=len(plan.days)) + (f" &middot; {t(lang, 'plans.daily')}" if daily else "")


# A plan that reads more books than this names only its first and last.
PLAN_BOOKS_LISTED = 4


def plan_books(plan, lang="en"):
    """The books a plan reads, in its order: "Galatians · Ephesians"; for
    many books, the first and the last: "Genesis – Revelation"."""
    codes = list(dict.fromkeys(b for day in plan.days for b, _ in day))
    if len(codes) > PLAN_BOOKS_LISTED:
        codes = [codes[0], codes[-1]]
        return " &ndash; ".join(BOOK_NAMES[b][lang] for b in codes)
    return " &middot; ".join(BOOK_NAMES[b][lang] for b in codes)


def plan_dek(plan, lang="en"):
    """Under a plan's name: its books, unless it reads one book (its name
    says which), then its length."""
    books_ = {b for day in plan.days for b, _ in day}
    lead = f"{plan_books(plan, lang)} &middot; " if len(books_) > 1 else ""
    return lead + plan_length(plan, lang)


def chapter_study(book, chapter, lang):
    """A chapter's study notes in lang (owb/study.py, docs/study-notes.md), in
    verse order, or []: {"start", "end", "title", "text"}, and "lang": "en" on
    a note whose translation is out of date, shown in English meanwhile. AI
    drafts until a named reviewer approves them."""
    return [{**n, "title": curl(n["title"], n.get("lang", lang)), "text": curl(n["text"], n.get("lang", lang))}
            for n in owb_study.notes(book, chapter, lang)]


def chapter_study_html(book, chapter, lang):
    """The chapter's study notes as a block under the text, for readers
    without JavaScript and for search engines. reader.js hides it and draws
    each note under its paragraph instead."""
    notes = chapter_study(book, chapter, lang)
    if not notes:
        return ""
    ui = catalog(lang)["reader.ui"]
    rows = []
    for n in notes:
        span = str(n["start"]) if n["start"] == n["end"] else f'{n["start"]}\u2013{n["end"]}'
        own = f' lang="{n["lang"]}" dir="ltr"' if "lang" in n else ""
        rows.append(f'<div class="study-note" id="study-{chapter}-{n["start"]}-{n["end"]}"{own}><p class="study-head">'
                    f'<a class="study-ref" href="#v{n["start"]}">{chapter}:{span}</a> '
                    f'<strong>{html.escape(n["title"])}</strong></p><p>{html.escape(n["text"])}</p></div>')
    return (f'<section class="study-static" id="study-static" aria-labelledby="study-static-h">'
            f'<h2 id="study-static-h">{html.escape(ui["study_title"])}</h2>{"".join(rows)}'
            f'<p class="fine">{html.escape(ui["study_draft"])}</p></section>')


def book_study_outline(book, lang):
    """On a book page: the outline of the book from its study notes
    (data/study/), where lang has it, each part linked to where it starts."""
    parts = owb_study.outline(book, lang)
    if not parts:
        return ""
    ui = catalog(lang)["book_page"]
    name = BOOK_NAMES[book][lang]

    def item(part):
        c1, v1 = part["start"].split(".")
        c2, v2 = part["end"].split(".")
        span = f"{c1}:{v1}\u2013{v2}" if c1 == c2 else f"{c1}:{v1}\u2013{c2}:{v2}"
        href = f'{url(lang, chapter_url(book, int(c1)))}#v{v1}'
        inner = "".join(item(p) for p in part.get("parts", []))
        return (f'<li><a href="{href}">{html.escape(curl(part["title"], lang))}</a> <span class="outline-span">{name} {span}</span>'
                f'{f"<ol>{inner}</ol>" if inner else ""}</li>')
    return (f'<section aria-labelledby="book-structure-h"><h2 id="book-structure-h">{ui["outline"]}</h2>'
            f'<ol class="study-outline">{"".join(item(p) for p in parts)}</ol>'
            f'<p class="fine">{ui["outline_note"]}</p></section>')


def chapter_questions(book, chapter):
    """Three questions for groups on a chapter (data/questions/<BOOK>.json),
    or []. English only."""
    path = ROOT / "data" / "questions" / f"{book}.json"
    if not path.is_file():
        return []
    return _questions(path).get(str(chapter), [])


@functools.cache
def _questions(path):
    return json.loads(path.read_text(encoding="utf-8"))["chapters"]


@functools.lru_cache(maxsize=None)
def plans_json(lang):
    """What web/plans.js needs for the plans offered in lang: its labels,
    and each plan's name, page and days, each chapter with its name and
    address in lang."""
    plans = {p.id: {"name": p.name[lang], "url": url(lang, plan_url(p)),
                    "days": [[{"b": b, "c": c, "n": plan_ref(b, c, lang), "u": url(lang, chapter_url(b, c)),
                               # Questions for groups (English, data/questions/), for a group's day.
                               **({"q": chapter_questions(b, c)} if lang == "en" and chapter_questions(b, c) else {})}
                              for b, c in day] for day in p.days]}
             for p in available_plans(lang)}
    # For the reader's own plans (my_plans_page): every chapter readable
    # whole in lang, by book in canonical order, and where chapters are.
    drafted = drafted_chapters(lang)
    readable = [[b, chapter_book(b, lang), sorted(c for bb, c in drafted if bb == b)]
                for b in refs.BOOK_CODES if any(bb == b for bb, _ in drafted)]
    return json.dumps({"ui": catalog(lang)["plans.ui"], "plans": plans, "books": readable,
                       "names": {b: chapter_book(b, lang) for b in refs.BOOK_CODES},
                       "chapter": url(lang, "/{b}/{c}/"), "chapter_en": url("en", "/{b}/{c}/"),
                       "mine": url(lang, MY_PLANS_PATH)},
                      ensure_ascii=False, separators=(",", ":"))


@functools.lru_cache(maxsize=None)
def plans_json_url(lang):
    digest = hashlib.sha256(plans_json(lang).encode("utf-8")).hexdigest()[:10]
    return f"/plans-{lang}.json?v={digest}"


def plans_attrs(lang):
    """Where web/plans.js finds the plans: in lang, and in English for a plan
    started in English that lang cannot offer yet."""
    return f'data-plans="{plans_json_url(lang)}" data-plans-en="{plans_json_url("en")}"'


def plans_script():
    return f'<script src="{asset("plans.js")}" defer></script>'


def plan_today(lang):
    """The reader's current plan, filled in by web/plans.js: its name, the
    day reached, a tick per day and a button to read that day's chapters.
    Hidden without one."""
    return (f'<section class="plan-today" data-plan-today {plans_attrs(lang)} '
            f'data-plans-page="{url(lang, "/plans/")}" hidden aria-labelledby="plan-today-h"></section>')


def plan_bar(book, chapter, lang="en"):
    """At the end of a chapter that is the day's reading in the reader's
    plan: the day, a button to mark it done, then the next day's chapter
    (web/plans.js). Hidden otherwise. data-src names plans.js, which
    web/reader.js loads only for a reader who has a plan going: most
    readers have none, and it is 25 KB."""
    return (f'<div class="plan-bar" data-plan-bar data-book="{book}" data-chapter="{chapter}" '
            f'data-src="{asset("plans.js")}" {plans_attrs(lang)} aria-live="polite" hidden></div>')


def plan_card(plan, lang="en"):
    return (f'<li{part_attr(plan.days[0][0][0])}><a class="a-card plan-card" href="{url(lang, plan_url(plan))}" data-plan-card="{plan.id}">'
            f'<span class="a-section">{plan_books(plan, lang)}</span>'
            f'<span class="a-title">{html.escape(plan.name[lang])}</span>'
            f'<span class="a-meta">{icon(ICONS["calendar"], 15)}{plan_length(plan, lang)}'
            f'<span class="plan-mine" hidden> &middot; {t(lang, "plans.yours")}</span></span></a></li>')


# The plans the home page suggests first, where they are offered in its
# language: a short one on a topic, a gospel and psalms; then any others.
HOME_PLANS = ("anxiety-5-days", "john", "psalms-1-50", "genesis-1-11", "romans", "hebrews")


def home_plans(lang="en"):
    """Three reading plans to start from, with a link to them all; nothing
    where no plan is offered in lang yet."""
    plans = available_plans(lang)
    if not plans:
        return ""
    order = {pid: i for i, pid in enumerate(HOME_PLANS)}
    shown = sorted(plans, key=lambda p: order.get(p.id, len(order)))[:3]
    return f"""<section class="home-plans" aria-labelledby="plans-h">
{sec_head("plans-h", "calendar", t(lang, "plans.heading"), url(lang, "/plans/"), t(lang, "nav.section_all", n=len(plans)))}
<ul class="a-grid plan-list">{"".join(plan_card(p, lang) for p in shown)}</ul>
</section>
"""


def plans_mine_link(lang):
    return (f'<p class="plans-mine-link actions"><a class="button ghost" href="{url(lang, MY_PLANS_PATH)}">'
            f'{icon(ICONS["calendar"], 16)}{t(lang, "plans.make")}</a> '
            f'<a class="button ghost" href="{url(lang, "/groups/")}">{t(lang, "plans.together")}</a></p>')


def plan_extras(lang):
    """Under a plan's controls: its days in the reader's calendar (web/plans.js
    makes the file), and where to have each day's reading emailed."""
    return (f'<p class="plan-extras"><button type="button" class="plan-undo" data-plan-ics hidden>'
            f'{t(lang, "plans.ics")}</button> <a class="plan-remind" href="{url(lang, "/account/")}#email">'
            f'{t(lang, "plans.remind")}</a></p>')


def plans_page(lang="en", plans=None):
    """The plans offered in lang (available_plans), or, with none, a plain
    word that none is ready yet and a link to the English ones."""
    plans = available_plans(lang) if plans is None else plans
    if plans:
        listing = f'<ul class="a-grid plan-list">{"".join(plan_card(p, lang) for p in plans)}</ul>'
    else:
        listing = (f'<p class="plans-none">{t(lang, "plans.none", language=owb_languages.native(lang))} '
                   f'<a href="{url("en", "/plans/")}" hreflang="en">{t(lang, "plans.none_link")}</a></p>')
    body = f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "plans.title")}</p>
<h1>{t(lang, "plans.heading")}</h1>
<p class="dek">{t(lang, "plans.dek")}</p>
</header>
{plan_today(lang)}
<section class="plans" aria-labelledby="plans-h">
<h2 id="plans-h" class="sr-only">{t(lang, "plans.title")}</h2>
{listing}
{plans_mine_link(lang) if any(drafted_chapters(lang)) else ""}
</section>
{plans_script()}
"""
    body += collection_ld(lang, t(lang, "plans.title"), "/plans/", body)
    return page(lang, t(lang, "plans.title"), body, path="/plans/", current="/read/",
                description=t(lang, "meta.plans_description"))


def plan_page(plan, lang="en", translated=LANGUAGES):
    """One plan: its days, each with its chapters; buttons to start or stop
    it and to mark days done (web/plans.js). translated is the languages
    that offer it."""
    n = len(plan.days)
    days = []
    for i, day in enumerate(plan.days, 1):
        links = ", ".join(f'<a href="{url(lang, chapter_url(b, c))}">{plan_ref(b, c, lang)}</a>' for b, c in day)
        days.append(f'<li class="plan-day" data-day="{i}"><span class="plan-day-n">{t(lang, "plans.day", n=i)}</span>'
                    f'<span class="plan-day-chs">{links}</span>'
                    f'<button type="button" class="plan-tick" data-plan-toggle aria-pressed="false" hidden '
                    f'aria-label="{html.escape(t(lang, "plans.day_done", n=i))}">{icon(ICONS["check"], 16)}</button></li>')
    name = html.escape(plan.name[lang])
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{url(lang, "/plans/")}">{t(lang, "plans.title")}</a></p>
<h1>{name}</h1>
<p class="dek">{plan_dek(plan, lang)}</p>
<div class="plan-controls" data-plan-page="{plan.id}" data-total="{n}" {plans_attrs(lang)}>
<p class="actions">
<button type="button" class="button" data-plan-start data-continue="{html.escape(t(lang, "plans.continue"))}">{t(lang, "plans.start")}</button>
<a class="button" data-plan-read hidden href="#"></a>
<button type="button" class="button ghost" data-plan-stop hidden>{t(lang, "plans.stop")}</button>
<button type="button" class="button ghost" data-plan-restart hidden>{t(lang, "plans.restart")}</button>
</p>
<p class="plan-status" data-plan-status aria-live="polite"></p>
<p class="plan-kept">{t(lang, "plans.kept")}</p>
{plan_extras(lang)}
</div>
</header>
<section class="plan-days-wrap" aria-labelledby="plan-days-h">
<h2 id="plan-days-h">{t(lang, "plans.days")}</h2>
<ol class="plan-days">
{"".join(days)}
</ol>
</section>
{plans_script()}
"""
    return page(lang, plan.name[lang], body, path=plan_url(plan), current="/read/", translated=translated,
                description=t(lang, "meta.plan_description", name=plan.name[lang], days=n))


MY_PLANS_PATH = "/plans/mine/"


def my_plans_page(lang="en"):
    """The reader's own plans (web/plans.js, owb.myplans): a list of them, one
    opened (#id=my-...) to read like a plan's page, a plan shared by link
    (#n=<name>&d=JHN.1,JHN.2;JHN.3) to save, and a form to make one from
    chapters readable in lang. Not indexed: what it shows is the reader's."""
    def p(key):
        return t(lang, "plans." + key)

    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{url(lang, "/plans/")}">{t(lang, "plans.title")}</a></p>
<h1>{p("mine_heading")}</h1>
<p class="dek">{p("mine_dek")}</p>
</header>
<div class="myplans" id="myplans" {plans_attrs(lang)} data-account="{url(lang, "/account/")}">
<section class="myplan-shared" hidden aria-live="polite"></section>
<section class="myplan-view" hidden></section>
<section class="myplan-list" aria-labelledby="myplans-h">
<h2 id="myplans-h">{p("mine_list")}</h2>
<p class="myplan-empty">{p("mine_empty")}</p>
<ul class="a-grid plan-list"></ul>
</section>
<section class="myplan-builder" aria-labelledby="builder-h">
<h2 id="builder-h">{p("make")}</h2>
<form class="account-form myplan-form" id="myplan-form" novalidate>
<label for="myplan-name">{p("name")}</label>
<input id="myplan-name" name="name" maxlength="80" required>
<fieldset class="myplan-add">
<legend>{p("add_chapters")}</legend>
<label>{p("book")} <select name="book"></select></label>
<label>{p("from")} <select name="from"></select></label>
<label>{p("to")} <select name="to"></select></label>
<label>{p("per_day")} <input name="per" type="number" min="1" max="10" value="1" inputmode="numeric"></label>
<button class="button ghost" type="button" data-add>{p("add")}</button>
</fieldset>
<ol class="myplan-days"></ol>
<p class="form-note" id="myplan-note" role="status"></p>
<p class="actions"><button class="button" type="submit">{p("save")}</button>
<button class="button ghost" type="button" data-clear>{p("clear")}</button></p>
</form>
</section>
</div>
{plans_script()}
"""
    return page(lang, p("mine_heading"), body, current="/read/", unlisted=MY_PLANS_PATH)


def groups_page(lang="en"):
    """Reading groups (web/groups.js; backend groups/): the reader's groups,
    one group's progress and talk, and invites. Not indexed: everything on
    it is the reader's, and needs their account."""
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{url(lang, "/plans/")}">{t(lang, "plans.title")}</a></p>
<h1>{t(lang, "groups.heading")}</h1>
<p class="dek">{t(lang, "groups.dek")}</p>
</header>
<div class="groups" id="groups" data-plans="{plans_json_url(lang)}" data-plans-page="{url(lang, "/plans/")}"
 data-login="{url(lang, "/login/")}">
<noscript><p class="notice">{t(lang, "groups.noscript")}</p></noscript>
<div class="groups-view" aria-live="polite"></div>
</div>
<script type="application/json" id="groups-text">{_ui_json(lang, "groups.ui")}</script>
{plans_script()}
<script src="{asset("groups.js")}" defer></script>
"""
    return page(lang, t(lang, "groups.title"), body, current="/read/", unlisted="/groups/")


def all_records():
    """Every record in content/, in canonical order, once each (a sentence
    across a chapter break is on both chapters' pages)."""
    return list(_all_records())


@functools.lru_cache(maxsize=None)
def _all_records():
    seen = {}
    for b, c in chapters():
        for r in chapter_records(b, c):
            seen.setdefault(r["id"], r)
    return tuple(seen.values())


def plain(text):
    """Rendering text as a reader sees it with the default settings, on one
    line: verse markers dropped, poetic line breaks (\\q) read as spaces."""
    return markup.flat(markup.VERSE.sub("", markup.render(text))).strip()


# The worked examples on the home page, one Greek, one Hebrew and one call
# marked uncertain: a record and one of its decisions each.
EXAMPLES = (("JHN", 1, "JHN.1.1.s1", "m4"), ("PSA", 23, "PSA.23.1.s1", "m2"), ("JHN", 1, "JHN.1.16.s1", "m1"))
EXAMPLE = EXAMPLES[0]
# The examples' gloss and decision in other languages (content/ keeps
# decisions in English), from data/home_examples.json.
HOME_EXAMPLES = json.loads((ROOT / "data" / "home_examples.json").read_text(encoding="utf-8"))["examples"]


def example_translation(example, lang, words):
    """An example's word-for-word gloss, word glosses and decision in lang,
    with {w:id} and {l:id} filled from the source words; None where it has
    none (English, or a language not yet given one)."""
    _, _, record_id, decision_id = example
    tr = HOME_EXAMPLES.get(record_id, {}).get(decision_id, {}).get(lang)
    if not tr:
        return None
    by_id = {w["id"]: w for ws in words.values() for w in ws}

    def fill(text):
        return re.sub(r"\{([wl]):(\w+)\}",
                      lambda m: by_id[m[2]]["text" if m[1] == "w" else "lemma"], text)
    return {**tr, "reason": fill(tr["reason"]), "choice": fill(tr["choice"]),
            "alternatives": [fill(a) for a in tr["alternatives"]]}


def examples(lang="en"):
    """The worked examples a page in lang shows: those whose sentence is
    translated into lang, so none is shown in another language; all of
    them while lang has none."""
    return [e for e in EXAMPLES if any(r["id"] == e[2] and lang in r["renderings"]
                                       for r in chapter_records(e[0], e[1]))] or list(EXAMPLES)
# The reader settings an example can switch, with the reader's labels for
# the setting and its options.
# The reader's built-in presets, in the order the settings bar shows them;
# web/reader.js PRESETS holds what each one sets.
PRESETS = ("standard", "classic", "plain")

EXAMPLE_SETTINGS = {"divine_name": ("reader.name", ("reader.lord", "reader.yahweh")),
                    "christos": ("reader.title", ("reader.christ", "reader.messiah"))}


# The chapters and topics most people come to the Bible for: the home page
# links them first, so its standing flows to the pages most often searched.
POPULAR_CHAPTERS = (("GEN", 1), ("PSA", 23), ("PSA", 91), ("ISA", 53), ("MAT", 5), ("JHN", 1), ("JHN", 3),
                    ("ROM", 8), ("1CO", 13), ("PHP", 4), ("HEB", 11), ("REV", 21))
POPULAR_TOPICS = ("love", "anxiety", "forgiveness", "fear", "hope", "strength", "faith", "prayer", "grief",
                  "marriage", "money", "heaven")


def home_popular(lang):
    """The home page's links to the best-known passages, chapters, topics
    and (in English) people: plain links crawlers follow from the page with
    the most standing."""
    have = chapter_set()
    rows = []
    passages_ = [f'<a href="{url(lang, passage_url(p))}">{html.escape(p["names"][lang])}</a>'
                 for p in NAMED_PASSAGES if p["names"].get(lang) and lang in passage_page_languages(p["id"])]
    if passages_:
        more = f'<a href="{url(lang, PASSAGES_PATH)}">{t(lang, "passages.all")}&nbsp;{forward(lang)}</a>'
        rows.append((t(lang, "home.popular_passages"), passages_[:10] + [more]))
    chapters_ = [f'<a href="{url(lang, chapter_url(b, c))}">{html.escape(chapter_book(b, lang))} {c}</a>'
                 for b, c in POPULAR_CHAPTERS if (b, c) in have]
    rows.append((t(lang, "home.popular_chapters"), chapters_))
    by_id = {x["id"]: x for x in topics_in(lang)}
    topics_ = [f'<a href="{url(lang, topic_url(by_id[i]))}">{html.escape(topic_name(by_id[i], lang))}</a>'
               for i in POPULAR_TOPICS if i in by_id]
    if topics_:
        rows.append((catalog(lang)["topics"]["title"], topics_))
    people = sorted(((len(e["verses"]), path, entity_local(path, lang)["name"]) for path, e in entities()[0].items()
                     if path in entries() and e["kind"] == "person" and entity_local(path, lang)), reverse=True)[:12]
    if people:
        rows.append((t(lang, "entities.names_title"),
                     [f'<a href="{url(lang, path)}">{html.escape(name)}</a>' for _, path, name in people]))
    items = "".join(f'<div class="popular-row"><h3>{head}</h3><p>{" · ".join(links)}</p></div>' for head, links in rows if links)
    return (f'<section class="popular" aria-labelledby="popular-h">{sec_head("popular-h", "book", t(lang, "home.popular"))}'
            f'{items}</section>')


def sec_head(hid, ico, title, href=None, more=None):
    """A home-page section heading: icon and title, with an "all" link on
    the right (the Ochorus shelf heading)."""
    link = f'<a class="sec-more" href="{href}">{more} {icon(ICONS["arrow"], 16)}</a>' if href else ""
    return (f'<div class="sec-head"><h2 id="{hid}"><span class="sec-ico">{icon(ICONS[ico])}</span>'
            f'{title}</h2>{link}</div>')


def example_piece(raw):
    """Part of a rendering as the example shows it: verse markers dropped,
    line breaks read as spaces, and each reader setting a span holding its
    default, with its options for web/site.js to switch (only the settings
    an example has a switch for; others show their default)."""
    raw = markup.LINE.sub(" ", markup.VERSE.sub("", raw))
    out, at = [], 0
    for m in markup.SPAN.finditer(raw):
        options = m[2].split("|")
        out.append(html.escape(raw[at:m.start()]))
        if m[1] not in EXAMPLE_SETTINGS:
            out.append(html.escape(markup.default(m[1], options)))
            at = m.end()
            continue
        out.append(f'<span class="set" data-set="{m[1]}" data-o="{html.escape(json.dumps(options, ensure_ascii=False))}">'
                   f'{html.escape(markup.default(m[1], options))}</span>')
        at = m.end()
    out.append(html.escape(raw[at:]))
    return "".join(out)


def example_rendering(text, alignments=()):
    """A rendering for the example, with each aligned span marked with the
    source words it renders, so tapping a word lights up its English."""
    ranges = markup.alignment_ranges(text, [a["target_span"] for a in alignments])
    out, at = [], 0
    for (start, end), a in zip(ranges, alignments):
        out.append(example_piece(text[at:start]))
        out.append(f'<span class="al" data-t="{" ".join(a["tokens"])}">{example_piece(text[start:end])}</span>')
        at = end
    out.append(example_piece(text[at:]))
    return "".join(out).strip()


def example_panel(example, lang, n):
    """One worked example: the source sentence, its words to tap, the
    word-for-word gloss, the three levels and one decision. Everything comes
    from content/ and data/, so it stays in step with the translation.
    Decision notes are in English, except where data/home_examples.json
    gives the example in the page's language."""
    book, chapter, record_id, decision_id = example
    records, words = load_chapter(book, chapter)
    record = next(r for r in records if r["id"] == record_id)
    decision = next(d for d in record["decisions"] if d["id"] == decision_id)
    tr = example_translation(example, lang, words)
    source = record["source"]["language"]
    marked = set(decision["tokens"])

    def word(w):
        gloss = tr["words"].get(w["id"]) if tr else None
        attrs = (f'data-t="{w["id"]}" data-g="{html.escape(gloss or w.get("english") or w.get("gloss") or "")}" '
                 f'data-l="{html.escape(w["lemma"])}"')
        text = html.escape(w["text"])
        if w["id"] in marked:
            text = f"<mark>{text}</mark>"
        return f'<button type="button" class="w" {attrs}>{text}</button>'

    hebrew = source in ("hbo", "arc")
    tokens = [w for vid in record["refs"] for w in words[vid] if w["id"] in record["source"]["tokens"]]
    original = ""
    for i, w in enumerate(tokens):
        after = w["after"].rstrip()
        if i + 1 < len(tokens):
            # The morphemes of one Hebrew word ("and" + "he called") share
            # its position and are not spaced; a maqaf joins two words.
            if not (hebrew and (tokens[i + 1]["position"] == w["position"] or after.endswith("\u05be"))):
                after += " "
        original += word(w) + html.escape(after)
    shown = text_lang(record, lang)
    aligned = record.get("alignments", [])
    levels = "".join(
        f'<div class="lvl"><span class="lvl-tag">{name}</span>'
        f'<p{lang_attr(shown, lang)}>'
        f'{example_rendering(record["renderings"][shown][code], [a for a in aligned if a["language"] == shown and a["level"] == code])}'
        f'</p></div>'
        for code, name in catalog(lang)["levels"].items())
    present = [k for k in EXAMPLE_SETTINGS if any(f"{{{{{k}:" in v for v in record["renderings"][shown].values())]
    switches = ""
    for key in present:
        label, options = EXAMPLE_SETTINGS[key]
        buttons = "".join(f'<button type="button" data-v="{i}" aria-pressed="{"true" if i == 0 else "false"}">{t(lang, o)}</button>'
                          for i, o in enumerate(options))
        switches += (f'<div class="ex-switch" data-switch="{key}"><span>{t(lang, label)}</span>'
                     f'<span class="seg" role="group" aria-label="{t(lang, label)}">{buttons}</span></div>')
    # What the decision says: in the page's language where the example has
    # a translation, otherwise content/'s English, marked as such.
    said = tr or decision
    also = "; ".join(html.escape(a) for a in said["alternatives"])
    # An uncertain call names its other reading as "Or:", as the reader's
    # footnotes do, and says what the mark means.
    unsure = decision["uncertain"]
    ui = catalog(lang)["reader.ui"]
    open_url = url(lang, chapter_url(book, chapter))
    passage = f"{chapter_book(book, lang)} {chapter}"
    en = "" if tr else lang_attr("en", lang)
    note = f'<p class="alts">{t(lang, "notes_in_english")}</p>' if lang != "en" and not tr else ""
    return f"""<div class="ex-panel" id="ex-{n}" role="tabpanel" aria-labelledby="ex-tab-{n}">
<div class="example-grid">
<div>
<p class="label">{t(lang, "home.example_hebrew" if hebrew else "home.example_greek")}</p>
<p class="{"hebrew" if hebrew else "greek"}" lang="{source}"{' dir="rtl"' if hebrew else ""}>{original}</p>
<p class="w-info" aria-live="polite"><span class="w-hint">{t(lang, "home.example_tap")}</span></p>
<p class="label">{t(lang, "home.example_gloss")}</p>
<p class="gloss"{en}>{html.escape(tr["gloss"] if tr else plain(record["literal_gloss"]))}</p>
<p class="label">{t(lang, "home.example_levels")}</p>
{levels}
{switches}
</div>
<div class="card decision{" uncertain" if unsure else ""}">
<p class="label">{t(lang, "home.example_decision")}{f' <span class="unsure-tag">{ui["uncertain"]}</span>' if unsure else ""}</p>
<p class="choice"{en}>&ldquo;{html.escape(plain(said["choice"]))}&rdquo;</p>
{f'<p class="alts">{html.escape(ui["fn_or"])}<span{en}>{also}</span></p>' if unsure and also else
 f'<p class="alts">{t(lang, "home.example_also", alts=f"<span{en}>{also}</span>")}</p>' if also else ""}
{f'<p class="unsure-note">{t(lang, "home.example_uncertain")}</p>' if unsure else ""}
<p class="why"{en}>{html.escape(said["reason"])}</p>
{note}
</div>
</div>
<p class="example-foot">{t(lang, "home.example_foot")} <a href="{open_url}#v{refs.parse(record["refs"][0]).verse}">{t(lang, "home.example_foot_link", passage=passage)}</a></p>
</div>"""


def hero_demo(lang="en"):
    """The home page's first worked example in small, beside the headline:
    the source sentence, its three levels (a switch, web/site.js; all three
    without JavaScript) and the decision it turns on, linking down to the
    full example."""
    book, chapter, record_id, decision_id = example = examples(lang)[0]
    records, words = load_chapter(book, chapter)
    record = next(r for r in records if r["id"] == record_id)
    decision = next(d for d in record["decisions"] if d["id"] == decision_id)
    said = example_translation(example, lang, words) or decision
    en = "" if said is not decision else lang_attr("en", lang)
    source = record["source"]["language"]
    hebrew = source in ("hbo", "arc")
    rtl = ' dir="rtl"' if hebrew else ""
    tokens = [w for vid in record["refs"] for w in words[vid] if w["id"] in record["source"]["tokens"]]
    original = ""
    for i, w in enumerate(tokens):
        after = w["after"].rstrip()
        # As example_panel spaces it: a Hebrew word's morphemes, and words
        # joined by a maqaf, run on.
        if i + 1 < len(tokens) and not (hebrew and (tokens[i + 1]["position"] == w["position"]
                                                     or after.endswith("\u05be"))):
            after += " "
        original += w["text"] + after
    ref = refs.parse(record_id.rsplit(".", 1)[0])
    shown = text_lang(record, lang)
    names = catalog(lang)["levels"]
    switch = "".join(f'<button type="button" data-lvl="{code}" aria-pressed="{"true" if code == "B" else "false"}">{name}</button>'
                     for code, name in names.items())
    levels = "".join(f'<p class="hd-lvl" data-lvl="{code}"><span class="lvl-tag">{name}</span>'
                     f'<span{lang_attr(shown, lang)}>{example_rendering(record["renderings"][shown][code])}</span></p>'
                     for code, name in names.items())
    # Drawn at Balanced with its switch, as web/site.js shows it, so the
    # first screen does not shrink when the script starts (a layout shift
    # in the speed budget); without JavaScript, style.css shows all three.
    return (f'<aside class="hero-demo" data-lvl="B" aria-label="{t(lang, "home.example_heading")}">'
            f'<p class="hd-ref">{chapter_book(book, lang)} {ref.chapter}:{ref.verse}</p>'
            f'<p class="{"hebrew" if hebrew else "greek"}" lang="{source}"{rtl}>{html.escape(original)}</p>'
            f'<span class="seg hd-switch" role="group" aria-label="{t(lang, "home.example_levels")}">{switch}</span>'
            f'{levels}'
            f'<p class="hd-why"><span class="label">{t(lang, "home.example_decision")}</span> '
            f'<span{en}>&ldquo;{html.escape(plain(said["choice"]))}&rdquo;</span></p>'
            f'<p class="hd-more"><a href="#example-h">{t(lang, "home.demo_how")}&nbsp;{forward(lang)}</a></p></aside>')


def example_html(lang="en"):
    """The worked examples, a tab each: John 1:1 from the Greek, Psalm 23:1
    from the Hebrew, and John 1:16, a call marked uncertain. Without
    JavaScript all are shown, one after another (web/site.js makes the
    tabs)."""
    tabs, panels = [], []
    for n, example in enumerate(examples(lang)):
        book, chapter, record_id, _ = example
        ref = refs.parse(record_id.rsplit(".", 1)[0])
        decision = next(d for r in chapter_records(book, chapter) if r["id"] == record_id
                        for d in r["decisions"] if d["id"] == example[3])
        script = ("home.tab_uncertain" if decision["uncertain"] else
                  "home.tab_hebrew" if book in refs.OT_CODES else "home.tab_greek")
        tabs.append(f'<button type="button" role="tab" id="ex-tab-{n}" aria-controls="ex-{n}" '
                    f'aria-selected="{"true" if n == 0 else "false"}"{"" if n == 0 else " tabindex=-1"}>'
                    f'<b>{chapter_book(book, lang)} {ref.chapter}:{ref.verse}</b><span>{t(lang, script)}</span></button>')
        panels.append(example_panel(example, lang, n))
    return f"""
<section class="example" aria-labelledby="example-h" data-example>
{sec_head("example-h", "book", t(lang, "home.example_heading"))}
<div class="ex-tabs" role="tablist" aria-labelledby="example-h" hidden>{"".join(tabs)}</div>
{"".join(panels)}
</section>
"""


@functools.lru_cache(maxsize=None)
@functools.lru_cache(maxsize=None)
def language_coverage():
    """Each reading language's share of the Bible's sentence records, as
    {code: (drafted, total)}, so the home, Read and About pages say where
    the work stands without naming languages in their messages."""
    records = all_records()
    return {code: (sum(code in r["renderings"] for r in records), len(records)) for code in LANGUAGES}


def complete_languages():
    """The languages with every sentence of the Bible drafted."""
    return [code for code, (drafted, total) in language_coverage().items() if drafted == total]


def progress_text(lang):
    """The home page's progress paragraph: how many languages have the whole
    Bible, each language still under way and how far it has got, and that
    all of it is an unreviewed AI-assisted draft."""
    names = catalog(lang)["language_names"]
    parts = [t(lang, "home.progress_full", n=len(complete_languages()))]
    for code, (drafted, total) in language_coverage().items():
        if 0 < drafted < total:
            parts.append(t(lang, "home.progress_partial", language=html.escape(names[code]),
                           pct=min(99, round(100 * drafted / total))))
    parts.append(t(lang, "home.progress_review"))
    # Japanese sentences, ending in 。, run on without a space.
    return "".join(part + ("" if part.endswith("。") else " ") for part in parts).rstrip()


def progress_html(lang="en"):
    """The home page's progress: sentences and decisions, in the page's
    language only (the footer maps the books). A sentence's decisions in
    lang are its meaning decisions and its rendering decisions for lang."""
    records = [r for r in all_records() if lang in r["renderings"]]
    decisions = sum(d["language"] in (None, lang) for r in records for d in r["decisions"])
    return f"""
<section class="progress" aria-labelledby="progress-h">
{sec_head("progress-h", "check", t(lang, "home.progress"), url(lang, "/read/"), t(lang, "home.all_books"))}
<div class="stats">
<div><b>{number(len(records), lang)}</b><span>{t(lang, "home.stat_sentences")}</span></div>
<div><b>{number(decisions, lang)}</b><span>{t(lang, "home.stat_decisions")}</span></div>
<div><b>{number(len(LANGUAGES), lang)}</b><span>{t(lang, "home.stat_languages")}</span></div>
</div>
<p>{progress_text(lang)}</p>
</section>
"""


# The verse of the day (data/verse_of_the_day.json).
# The file numbers verses as content/ does; the site shows them in reader numbering.
VERSES_OF_THE_DAY = [versification.reader_ids(v)[0] for v in
                     json.loads((ROOT / "data" / "verse_of_the_day.json").read_text(encoding="utf-8"))["refs"]]


def votd_record(vid):
    ref = refs.parse(vid)
    return next(r for r in chapter_records(ref.book, ref.chapter) if vid in r["refs"])


@functools.lru_cache(maxsize=None)
def votd_refs(lang="en"):
    """The verses of the day in lang: those already translated into it, in
    the list's order, so a page never shows a verse in another language;
    the whole list while lang has none of them yet."""
    return tuple(v for v in VERSES_OF_THE_DAY if lang in votd_record(v)["renderings"]) or tuple(VERSES_OF_THE_DAY)


def verses_of_the_day(lang="en"):
    """Each verse of the day as the home page shows it: its reference, its
    Balanced text in lang (or English, marked, while lang has none of the
    verses), and links to its notes and its chapter."""
    out = []
    for vid in votd_refs(lang):
        ref = refs.parse(vid)
        r = votd_record(vid)
        item = {"r": f"{chapter_book(ref.book, lang)} {ref.chapter}:{ref.verse}", "t": verse_text(r, vid, lang),
                "u": url(lang, chapter_url(ref.book, ref.chapter)) + f"#v{ref.verse}"}
        if text_lang(r, lang) != lang:
            item["l"] = text_lang(r, lang)
        out.append(item)
    return out


def verse_of_the_day(lang="en"):
    """The verse of the day: the build day's verse, which web/site.js swaps
    for the reader's own day from the list in the page."""
    verses = verses_of_the_day(lang)
    v = verses[(datetime.date.today() - datetime.date(1970, 1, 1)).days % len(verses)]
    data = json.dumps(verses, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    la = f' lang="{v["l"]}"' if "l" in v else ""
    return f"""<section class="votd" aria-labelledby="votd-h" data-votd>
<p class="eyebrow" id="votd-h">{icon(ICONS["calendar"], 16)}{t(lang, "home.votd")}</p>
<blockquote><p class="votd-text"{la}>{html.escape(v["t"])}</p>
<footer><a class="votd-ref" href="{v["u"]}">{html.escape(v["r"])}</a>
<a class="votd-why" href="{v["u"]}">{t(lang, "home.votd_why")} {icon(ICONS["arrow"], 15)}</a></footer></blockquote>
<p class="votd-feed"><a href="{votd_feed_url(lang)}">{icon(ICONS["feed"], 15)}{t(lang, "home.votd_feed")}</a></p>
<script type="application/json" class="votd-data">{data}</script>
</section>"""


# The verse of the day as an Atom feed, one per language: the last
# VOTD_FEED_DAYS days up to the day the site was built, the same verse each
# day as the home page shows. Each entry has the verse, the notes that say
# why it reads as it does, and a link to the verse in the reader, which
# opens its reasoning. The site is rebuilt on every deploy, so the feed is
# as fresh as the last one.
VOTD_FEED_DAYS = 14


def votd_feed_url(lang):
    return url(lang, "/verse-of-the-day.xml")


def votd_for_day(day, lang="en"):
    """The verse id of the day (a datetime.date) in lang: the home page's rule."""
    verses = votd_refs(lang)
    return verses[(day - datetime.date(1970, 1, 1)).days % len(verses)]


def votd_notes(r, lang):
    """The decisions a verse of the day's entry explains it with: those the
    reader footnotes (every meaning decision with a footnote, and this
    language's Balanced wording decisions with one), or else its meaning
    decisions; at most three."""
    noted = [d for d in r["decisions"] if d.get("footnote") and (
        d["layer"] == "meaning" or (d.get("language") == text_lang(r, lang) and "B" in d.get("levels", [])))]
    return (noted or [d for d in r["decisions"] if d["layer"] == "meaning"])[:3]


def votd_feed(lang="en", today=None):
    """The Atom feed of the verse of the day in lang."""
    def esc(text):
        return html.escape(text, quote=False)
    today = today or datetime.date.today()
    ui = catalog(lang)["reader.ui"]
    entries = []
    for back in range(VOTD_FEED_DAYS):
        day = today - datetime.timedelta(days=back)
        vid = votd_for_day(day, lang)
        ref = refs.parse(vid)
        r = votd_record(vid)
        name = f"{chapter_book(ref.book, lang)} {ref.chapter}:{ref.verse}"
        link = SITE_URL + url(lang, chapter_url(ref.book, ref.chapter)) + f"#v{ref.verse}"
        tl = text_lang(r, lang)
        body = [f"<blockquote{lang_attr(tl, lang)}><p>{html.escape(verse_text(r, vid, lang))}</p></blockquote>"]
        notes = votd_notes(r, lang)
        if notes:
            body.append(f"<p><strong>{html.escape(t(lang, 'home.votd_why'))}</strong></p>")
            if ui.get("notes_language"):
                body.append(f"<p><em>{html.escape(ui['notes_language'])}</em></p>")
            items = "".join(
                f"<li><strong>{html.escape(plain(d['choice']))}</strong>"
                + (f" ({html.escape(ui['category'][d['category']])})" if d["category"] in ui.get("category", {}) else "")
                + f": {html.escape(plain(d['reason']))}</li>" for d in notes)
            body.append(f'<ul lang="en">{items}</ul>')
        body.append(f'<p><a href="{html.escape(link)}">{html.escape(t(lang, "votd.read"))}</a></p>')
        entries.append(
            f"<entry><title>{esc(name)}</title>"
            f'<link href="{html.escape(link)}"/>'
            f"<id>{esc(SITE_URL + votd_feed_url(lang))}#{day.isoformat()}</id>"
            f"<updated>{day.isoformat()}T00:00:00Z</updated>"
            f'<content type="html">{esc("".join(body))}</content></entry>\n')
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f'<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="{lang}">\n'
            f"<title>{esc(SITE_NAME + ' · ' + t(lang, 'home.votd'))}</title>\n"
            f'<link href="{html.escape(SITE_URL + url(lang, "/"))}"/>\n'
            f'<link rel="self" href="{html.escape(SITE_URL + votd_feed_url(lang))}"/>\n'
            f"<id>{esc(SITE_URL + votd_feed_url(lang))}</id>\n"
            f"<updated>{today.isoformat()}T00:00:00Z</updated>\n"
            f"<author><name>{SITE_NAME}</name></author>\n"
            f"{''.join(entries)}</feed>\n")


# What's new (/whats-new/ and its Atom feed, English): the pull requests
# merged into main over the last WHATS_NEW_DAYS days, newest first, from
# git's first-parent history ("Add Hausa Ruth (#1290)"). A shallow clone has
# no history, and the page then points to GitHub.
WHATS_NEW_DAYS = 45
WHATS_NEW_SKIP = re.compile(r"^(Merge |Bump |Revert \")")


@functools.cache
def whats_new():
    """[(date, subject, pull request number)], newest first."""
    ensure_history()
    try:
        shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.strip()
        if shallow != "false":
            return []
        log = subprocess.run(["git", "log", "--first-parent", f"--since={WHATS_NEW_DAYS} days ago",
                              "--format=%cs%x01%s", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    out = []
    for line in log.splitlines():
        day, _, subject = line.partition("\x01")
        m = re.search(r"\s*\(#(\d+)\)$", subject)
        if not m or WHATS_NEW_SKIP.match(subject):
            continue
        out.append((day, subject[:m.start()], int(m[1])))
    return out


WHATS_NEW_FEED = "/whats-new.xml"


def whats_new_page(lang="en"):
    days = {}
    for day, subject, n in whats_new():
        days.setdefault(day, []).append(
            f'<li><a href="{GITHUB_URL}/pull/{n}">{html.escape(subject)}</a> <span class="wn-n">#{n}</span></li>')
    listing = "".join(f'<section class="wn-day"><h2><time datetime="{day}">'
                      f'{datetime.date.fromisoformat(day).strftime("%-d %B %Y")}</time></h2><ul>{"".join(items)}</ul></section>'
                      for day, items in days.items())
    if not listing:
        listing = f'<p>The list is built from the project\'s history, which this build did not have. See <a href="{GITHUB_URL}/pulls?q=is%3Apr+is%3Amerged">merged pull requests on GitHub</a>.</p>'
    body = f"""
<header class="page-head">
<p class="eyebrow">About</p>
<h1>What's new</h1>
<p class="dek">Every change merged into the site in the last {WHATS_NEW_DAYS} days, newest first: new books and languages,
fixes to the text, and new features. Each links to its pull request, where the change and its checks can be read in full.</p>
<p class="actions"><a class="button ghost" href="{WHATS_NEW_FEED}">{icon(ICONS["feed"])}Follow in a feed reader (Atom)</a></p>
</header>
<div class="whats-new">{listing}</div>
"""
    return page(lang, "What's new", body, path="/whats-new/", current="/about/", translated=("en",),
                head=f'\n<link rel="alternate" type="application/atom+xml" title="{SITE_NAME} · What\'s new" href="{WHATS_NEW_FEED}">',
                description="Every change merged into Open Word Bible in the last few weeks: new books, languages, fixes and features.")


def whats_new_feed():
    """The Atom feed of whats_new(), one entry a pull request."""
    def esc(text):
        return html.escape(text, quote=False)
    items = whats_new()
    updated = items[0][0] if items else datetime.date.today().isoformat()
    entries = "".join(f'<entry><title>{esc(subject)}</title><link href="{GITHUB_URL}/pull/{n}"/>'
                      f"<id>{GITHUB_URL}/pull/{n}</id><updated>{day}T00:00:00Z</updated></entry>\n"
                      for day, subject, n in items)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="en">\n'
            f"<title>{esc(SITE_NAME)} · What's new</title>\n"
            f'<link href="{SITE_URL}/whats-new/"/>\n<link rel="self" href="{SITE_URL}{WHATS_NEW_FEED}"/>\n'
            f"<id>{SITE_URL}{WHATS_NEW_FEED}</id>\n<updated>{updated}T00:00:00Z</updated>\n"
            f"<author><name>{SITE_NAME}</name></author>\n{entries}</feed>\n")


def data_html(lang="en"):
    """The download page's offer to builders: the whole translation and
    its reasoning records, and the data model, all CC0. The API is not
    offered: it is for the site's own use (backend/config/access.py)."""
    cards = (
        ("download", f"{GITHUB_URL}/archive/refs/heads/main.zip", "home.data_zip", t(lang, "home.data_zip_text")),
        ("info", f"{GITHUB_URL}/blob/main/schema/sentence-record.schema.json", "home.data_schema",
         t(lang, "home.data_schema_text")))
    items = "".join(f'<li><a class="data-card" href="{href}"><span class="tile sm">{icon(ICONS[ico])}</span>'
                    f'<span><strong>{t(lang, key)}</strong><span>{text}</span></span></a></li>'
                    for ico, href, key, text in cards)
    return f"""<section class="data" aria-labelledby="data-h">
{sec_head("data-h", "scale", t(lang, "home.data"))}
<p class="data-text">{t(lang, "home.data_text")}</p>
<ul class="data-cards">{items}</ul>
</section>
"""


class Audience(NamedTuple):
    id: str
    icon: str
    steps: tuple  # of (icon, site path): where to start, in order
    articles: tuple  # the slugs to read first


# Who the translation is for (the Ochorus "For" band): each gets a page at
# /for/<id>/ that starts them where it helps them most. The steps' words are
# the catalog's audiences.<id>.steps, in the same order.
AUDIENCES = (
    Audience("preachers", "book",
             (("book", "/jhn/1/?level=L"), ("scale", "/compare/?v=JHN.1.1"), ("key", "/terms/")),
             ("showing-the-work", "three-levels-one-meaning", "when-manuscripts-disagree")),
    Audience("translators", "languages",
             (("book", "/jhn/1/?level=L"), ("key", "/terms/"), ("download", "/download/")),
             ("translating-for-every-language", "never-typed-by-hand",
              "ai-assisted-translation-and-human-review")),
    Audience("seekers", "search",
             (("book", "/jhn/1/?level=R"), ("info", "/#example-h")),
             ("why-open-word-bible", "how-reliable-is-the-text", "what-the-dead-sea-scrolls-show")),
)


def audience_url(audience):
    return f"/for/{audience.id}/"


def audience_cards(audiences, lang="en"):
    """A card for each audience, leading to its page."""
    words = catalog(lang)["audiences"]
    return "".join(f'<li><a class="data-card" href="{url(lang, audience_url(a))}">'
                   f'<span class="tile sm">{icon(ICONS[a.icon])}</span>'
                   f'<span><strong>{words[a.id]["name"]}</strong><span>{words[a.id]["card"]}</span></span></a></li>'
                   for a in audiences)


def home_audiences(lang="en"):
    """The home page's way in for each audience (audience_page)."""
    words = catalog(lang)["audiences"]
    return f"""<section class="audiences" aria-labelledby="audiences-h">
<p class="eyebrow">{words["eyebrow"]}</p>
<h2 id="audiences-h">{words["heading"]}</h2>
<p class="data-text">{words["text"]}</p>
<ul class="data-cards">{audience_cards(AUDIENCES, lang)}</ul>
</section>
"""


def audience_page(audience, lang="en"):
    """Where one audience starts: the steps to take first, the articles to
    read (those written in lang) and the other audiences."""
    words = catalog(lang)["audiences"]
    own = words[audience.id]
    steps = "".join(f'<li><a class="data-card" href="{url(lang, path)}"><span class="tile sm">{icon(ICONS[ico])}</span>'
                    f'<span><strong>{step["title"]}</strong><span>{step["text"]}</span></span></a></li>'
                    for (ico, path), step in zip(audience.steps, own["steps"], strict=True))
    written = {a["slug"]: a for a in load_articles(lang)}
    reading = [written[slug] for slug in audience.articles if slug in written]
    articles = f"""<section class="latest" aria-labelledby="audience-read-h">
{sec_head("audience-read-h", "articles", words["read"], url(lang, "/articles/"), t(lang, "nav.all_articles"))}
<ul class="a-grid">{article_list(reading, lang)}</ul>
</section>
""" if reading else ""
    others = tuple(a for a in AUDIENCES if a != audience)
    body = f"""
<header class="page-head">
<p class="eyebrow">{words["eyebrow"]} &middot; {own["name"]}</p>
<h1>{own["heading"]}</h1>
<p class="dek">{own["dek"]}</p>
</header>
<section class="data" aria-labelledby="audience-steps-h">
{sec_head("audience-steps-h", audience.icon, words["steps"])}
<ul class="data-cards">{steps}</ul>
</section>
{articles}<section class="data" aria-labelledby="audience-others-h">
{sec_head("audience-others-h", "users", words["others"])}
<ul class="data-cards">{audience_cards(others, lang)}</ul>
</section>
"""
    return page(lang, own["name"], body, path=audience_url(audience), current="/",
                description=own["dek"])


def hero_search(lang="en"):
    """The home page's search box: a verse to go to or words to find, as
    the /search/ page takes them, with the search page's examples to try."""
    ui = catalog(lang)["search.ui"]
    tries = "".join(f'<li><a href="{url(lang, "/search/")}?q={html.escape(q.replace(" ", "+"))}">{html.escape(q)}</a></li>'
                    for q in catalog(lang)["search.examples"])
    return (f'<form class="hero-search" action="{url(lang, "/search/")}" method="get" role="search">'
            f'<label class="sr-only" for="hero-q">{t(lang, "footer.find")}</label>'
            f'<span class="hero-search-ico" aria-hidden="true">{icon(ICONS["search"])}</span>'
            f'<input type="search" name="q" id="hero-q" autocomplete="off" spellcheck="false" enterkeyhint="go" '
            f'placeholder="{html.escape(ui["palette_placeholder"])}">'
            f'<button class="button" type="submit">{t(lang, "footer.go")}</button></form>'
            f'<div class="hero-try"><span>{t(lang, "home.try")}</span><ul>{tries}</ul></div>')


# The study pages the home page shows, by address (more_pages.tool_groups
# has their names): what families, groups and churches come for.
HOME_TOOLS = (("/stories/", "book"), ("/family-trees/", "users"), ("/timeline/", "calendar"), ("/lectionary/", "articles"))


def home_tools(lang="en"):
    """The home page's way to the study pages (/tools/), which are only in
    English so far, so only the English home page has it."""
    if lang != "en":
        return ""
    known = {path: (name, what) for _, rows in more_pages.tool_groups(sys.modules[__name__]) for path, name, what in rows}
    cards = "".join(f'<li><a class="data-card" href="{path}"><span class="tile sm">{icon(ICONS[ico])}</span>'
                    f'<span><strong>{html.escape(known[path][0])}</strong><span>{html.escape(known[path][1])}</span></span></a></li>'
                    for path, ico in HOME_TOOLS)
    return f"""<section class="data home-tools" aria-labelledby="tools-h">
{sec_head("tools-h", "users", "For families, groups and churches", "/tools/", "All tools")}
<ul class="data-cards">{cards}</ul>
</section>
"""


def home_page(lang="en"):
    def helper(ico, n):
        return (f'<li><span class="tile sm">{icon(ICONS[ico])}</span>'
                f'<p><strong>{t(lang, f"home.helper{n}")}</strong> {t(lang, f"home.helper{n}_text")}</p></li>')

    # One article from each kind, in the catalog's order of kinds: how it
    # is made, reading the text, how we got the Bible (the footer already
    # lists the first few on method).
    ordered = sorted(load_articles(lang), key=lambda a: a["order"])
    first = [a for a in (next((a for a in ordered if a["section"] == kind), None)
                         for kind in catalog(lang)["sections"]) if a][:3]
    latest = f"""<section class="latest" aria-labelledby="latest-h">
{sec_head("latest-h", "articles", t(lang, "home.latest"), url(lang, "/articles/"), t(lang, "nav.all_articles"))}
<ul class="a-grid">{article_list(first, lang)}</ul>
</section>
""" if first else ""
    body = f"""
<section class="hero">
<p class="eyebrow">{t(lang, "home.eyebrow")}</p>
<h1>{t(lang, "home.heading")}</h1>
<p class="hero-sub">{t(lang, "home.sub")}</p>
{plan_today(lang)}
<p class="actions">{resume_link(lang)}<a class="button" href="{url(lang, "/read/")}">{icon(ICONS["book"])}{t(lang, "home.start")}</a>
<a class="button ghost hero-how" href="#example-h">{t(lang, "home.how")}</a></p>
{hero_search(lang)}
{hero_demo(lang)}
<ul class="trust">
<li>{icon(ICONS["gift"], 16)}{t(lang, "home.trust_free")}</li>
<li>{icon(ICONS["scale"], 16)}{t(lang, "home.trust_cc0")}</li>
<li>{icon(ICONS["languages"], 16)}{t(lang, "home.trust_languages", n=len(complete_languages()))}</li>
</ul>
</section>
{example_html(lang)}
{verse_of_the_day(lang)}
{home_popular(lang)}
{home_plans(lang)}
{home_tools(lang)}{latest}{home_audiences(lang)}
{progress_html(lang)}
<section class="involve" id="help" aria-labelledby="involve-h">
<div class="involve-text">
<h2 id="involve-h">{t(lang, "home.involve")}</h2>
<p>{t(lang, "home.involve_text")}</p>
<p><a class="button" href="{GITHUB_URL}">{icon(ICONS["github"])}{t(lang, "home.involve_github")}</a></p>
</div>
<ul class="helpers">
{helper("languages", 1)}
{helper("users", 2)}
{helper("code", 3)}
{helper("sliders", 4)}
</ul>
</section>
{plans_script()}
"""
    feed = (f'\n<link rel="alternate" type="application/atom+xml" '
            f'title="{html.escape(SITE_NAME + " · " + t(lang, "home.votd"))}" href="{votd_feed_url(lang)}">')
    if lang == "en":
        feed += "".join(f'\n<meta name="{name}" content="{html.escape(value)}">'
                        for name, value in SITE_VERIFICATION if value)
    # Named for what people search ("free Bible in Spanish"), not only the
    # site's name, which page() adds after it.
    return page(lang, t(lang, "home.title"), body + website_ld(lang), path="/", current="/", head=feed)


def website_ld(lang):
    """schema.org data for the site, on its home page: its name, language,
    publisher and search, so search engines can name it and offer a
    search box for it."""
    return ld_script({
        "@context": "https://schema.org", "@type": "WebSite", "@id": SITE_URL + url(lang, "/") + "#website",
        "name": SITE_NAME, "url": SITE_URL + url(lang, "/"), "inLanguage": lang,
        # The translation the site publishes: the node every book and
        # chapter page's data is part of (bible_id).
        "mainEntity": {"@type": "Book", "@id": bible_id(lang), "name": SITE_NAME, "license": CC0_URL},
        "description": t(lang, "meta.description"), "license": CC0_URL,
        # How the text is made and checked, and where to report a mistake.
        "publisher": {**ORGANIZATION, "sameAs": [GITHUB_URL],
                      "publishingPrinciples": SITE_URL + ai_article_href(lang),
                      "contactPoint": {"@type": "ContactPoint", "contactType": "corrections",
                                       "url": f"{GITHUB_URL}/issues"}},
        "potentialAction": {"@type": "SearchAction",
                            "target": {"@type": "EntryPoint",
                                       "urlTemplate": SITE_URL + url(lang, "/search/") + "?q={search_term_string}"},
                            "query-input": "required name=search_term_string"}})


# The brand kit (/about/brand/, English only): the mark and wordmark as
# files, the colours, the faces and the credit line, for churches, app
# makers and press. The files are drawn from MARK_DRAWING, so they match
# the site's own mark.
BRAND_LINK = ('<p>Using Open Word Bible in an app, a church handout or an article? '
              'The <a href="/about/brand/">brand kit</a> has the logo, colours and credit line.</p>')
BRAND_COLOURS = (("Indigo", "#3f3d9a", "Leads: buttons, links, the mark's tile"),
                 ("Gold", "#8a6114", "Supports: eyebrows, highlights"),
                 ("Paper", "#faf6ef", "Page background"),
                 ("Ink", "#221c15", "Text"),
                 ("Lamplight indigo", "#9c9af2", "Indigo on dark backgrounds"),
                 ("Lamplight gold", "#e0b45c", "Gold on dark backgrounds"),
                 ("Lamplight", "#16130f", "Dark background"))
BRAND_CREDIT = "Scripture from the Open Word Bible (openwordbible.org), dedicated to the public domain (CC0)."


def brand_files():
    """The brand kit's files, {path: SVG text}: the mark on its tile, the
    mark in one colour, and the wordmark beside it in light and dark."""
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" width="{w}" height="{h}">{inner}</svg>'
    mono = f'<path d="{BOOK_PATH}" fill="{{c}}"/>'

    def wordmark(ink, tile, paper):
        drawing = (f'<rect width="64" height="64" rx="14" fill="{tile}"/><path d="{BOOK_PATH}" fill="{paper}"/>'
                   f'{QUOTES.format(fill=tile)}')
        return svg.format(box="0 0 340 64", w=340, h=64, inner=(
            f'{drawing}<text x="80" y="43" font-family="Fraunces, Georgia, serif" font-size="30" '
            f'font-weight="600" fill="{ink}">Open Word Bible</text>'))
    return {"brand/mark.svg": svg.format(box="0 0 64 64", w=512, h=512, inner=MARK_DRAWING),
            "brand/mark-black.svg": svg.format(box="8 12 48 40", w=480, h=400, inner=mono.format(c="#000000")),
            "brand/mark-white.svg": svg.format(box="8 12 48 40", w=480, h=400, inner=mono.format(c="#ffffff")),
            "brand/wordmark.svg": wordmark("#221c15", "#3f3d9a", "#faf6ef"),
            "brand/wordmark-dark.svg": wordmark("#ece3d4", "#9c9af2", "#16130f")}


def brand_page(lang="en"):
    files = [("brand/mark.svg", "The mark", "On its indigo tile; the app icon and favicon."),
             ("brand/wordmark.svg", "Wordmark", "For light backgrounds."),
             ("brand/wordmark-dark.svg", "Wordmark, dark", "For dark backgrounds."),
             ("brand/mark-black.svg", "Mark in black", "One colour, for print and engraving."),
             ("brand/mark-white.svg", "Mark in white", "One colour, on photos and dark colour."),
             ("icons/icon-512.png", "App icon (PNG, 512 px)", "Where SVG is not accepted."),
             ("og/site.jpg", "Link preview (1200 × 630)", "The card social apps show for the site.")]
    tiles = "".join(f'<li class="brand-file{" dark" if "dark" in path or "white" in path else ""}">'
                    f'<a href="/{path}" download><img src="/{path}" alt="" loading="lazy" width="160" height="80"></a>'
                    f'<p><strong>{name}</strong><br>{note}<br><a href="/{path}" download>{path.rsplit("/", 1)[1]}</a></p></li>'
                    for path, name, note in files)
    colours = "".join(f'<li><span class="swatch" style="--c: {hex_}"></span><strong>{name}</strong> '
                      f'<code>{hex_}</code><br><span class="fine">{use}</span></li>' for name, hex_, use in BRAND_COLOURS)
    body = f"""
<div class="prose brand-kit">
<p class="kicker">About</p>
<h1>Brand kit</h1>
<p class="dek">The logo, colours, faces and credit line, for churches, app makers, publishers and press.</p>
<h2>Using the name and the text</h2>
<p>The translation is dedicated to the public domain (CC0): you may copy, print, adapt and sell it without asking.
A credit is not required, but it helps readers find the reasoning behind each sentence. Please use this line:</p>
<blockquote class="brand-credit"><p>{BRAND_CREDIT}</p></blockquote>
<p>Please don't present an edited text as the Open Word Bible itself, or suggest that we endorse your product.
Every sentence is still an AI-assisted draft until a named reviewer approves it; say so where it matters.</p>
<h2>Logo files</h2>
<ul class="brand-files">{tiles}</ul>
<p class="fine">Keep space around the mark at least a quarter of its width, and don't recolour the tile except to the
one-colour versions. The wordmark is set in Fraunces; where it isn't installed, the SVG falls back to Georgia.</p>
<h2>Colours</h2>
<ul class="brand-colours">{colours}</ul>
<h2>Faces</h2>
<p><strong>Fraunces</strong> for headings, <strong>Hanken Grotesk</strong> for the interface and
<strong>Gentium Book Plus</strong> for Bible text and Greek. All three are free under the SIL Open Font License.</p>
<h2>Screenshots</h2>
<p>Any page of the site may be screenshotted and published. For a clean capture, open a chapter, choose
<em>Reading</em> view in the settings, and use the light or Lamplight colour mode.</p>
</div>
"""
    return page(lang, "Brand kit", body, path="/about/brand/", current="/about/", translated=("en",),
                description="The Open Word Bible logo, colours, faces and credit line, for churches, app makers and press.")


def about_page(lang="en"):
    credits = markdown((ROOT / "CREDITS.md").read_text(encoding="utf-8"))
    # Demote the file's headings one level to sit under the page's h1.
    for n in (2, 1):
        credits = credits.replace(f"<h{n}>", f"<h{n + 1}>").replace(f"</h{n}>", f"</h{n + 1}>")
    # The credits are written in English, as their sources publish them; on
    # a page in another language a note says so, and is the #credits target.
    if lang == "en":
        credits = credits.replace("<h2>Credits</h2>", '<h2 id="credits">Credits</h2>', 1)
    else:
        credits = (f'<p id="credits" class="fine">{t(lang, "about.credits_language")}</p>\n'
                   f'<div lang="en">{credits}</div>')
    body = f"""
<div class="prose">
<h1>{t(lang, "about.title")}</h1>
<p>{t(lang, "about.intro", n=len(complete_languages()))}</p>
<h2>{t(lang, "about.licences")}</h2>
<p>{t(lang, "about.licences_text")}</p>
<p>{t(lang, "about.source")} <a href="{GITHUB_URL}">github.com/jdegreef/open-word-bible</a>.</p>
<p>{t(lang, "about.variants", href=url(lang, "/variants/"))}</p>
{BRAND_LINK if lang == "en" else ""}
{credits}
</div>
{dataset_ld() if lang == "en" else ""}
"""
    return page(lang, t(lang, "about.title"), body, path="/about/", current="/about/",
                description=t(lang, "meta.about_description"))


def dataset_ld():
    """schema.org data describing the translation's records as a dataset,
    for dataset search. It is given once, on the English about page. The
    translation is CC0, but each record also holds the original-language
    words of its source, which keep their own licences, so the description
    says so."""
    langs = [code for code in LANGUAGES if any(code in r["renderings"] for r in _all_records())]
    return ld_script({
        "@context": "https://schema.org", "@type": "Dataset",
        "name": "Open Word Bible reasoning records",
        "description": ("A Bible translation from Hebrew and Greek with the reasoning behind every sentence. "
                        "Each record holds one source sentence: its original-language words, a literal gloss, "
                        "the translation at three levels (Literal, Balanced, Readable) in each language, and each "
                        "translation decision with its alternatives and reason. Every record is an AI-assisted "
                        "draft until a named human reviewer approves it. The translation, notes, records and "
                        "alignments are CC0; the original-language words come from the SBL Greek New Testament, "
                        "the Open Scriptures Hebrew Bible and the MACULA datasets, which keep their own licences "
                        "(credited on this page)."),
        "url": SITE_URL + "/about/", "sameAs": GITHUB_URL,
        "license": CC0_URL, "isAccessibleForFree": True,
        "creator": ORGANIZATION, "publisher": ORGANIZATION,
        "inLanguage": langs, "creativeWorkStatus": "Draft",
        "isBasedOn": list(SOURCE_TEXTS.values()),
        "keywords": ["Bible", "Bible translation", "Greek New Testament", "Hebrew Bible", "translation notes"],
        "distribution": [{"@type": "DataDownload", "encodingFormat": "application/zip",
                          "contentUrl": GITHUB_URL + "/archive/refs/heads/main.zip"}],
    })


# Review statuses in the schema's order; the last two mean a named reviewer
# has approved the sentence's wording.
REVIEW_STATUSES = tuple(validate._PROPS["status"]["enum"])
APPROVED = REVIEW_STATUSES[2:]


@functools.lru_cache(maxsize=None)
def status_counts():
    """The records counted for llms.txt and the downloads: in all, how many
    a named reviewer has approved, and how many each language renders."""
    records = _all_records()
    by_lang = dict.fromkeys(LANGUAGES, 0)
    for r in records:
        for code in r["renderings"]:
            by_lang[code] += 1
    return {"all": len(records), "approved": sum(r["status"] in APPROVED for r in records),
            "languages": {code: n for code, n in by_lang.items() if n}}


def number(n, lang):
    """A count with the language's thousands separator."""
    return f"{n:,}".replace(",", catalog(lang)["download"]["thousands"])


# Ready-made downloads of the text (owb/export.py, which the admin's Export
# uses for one file at a time): every reading language at every level, as
# USFM books and as JSON, at the default settings, for Bible software and
# apps. Each is a zip holding the text, its manifest, a README and the
# licence. Zipping the JSON as well keeps the set near 25 MB (the JSON alone
# would be 54 MB). The files are named for what they hold, not the deploy,
# so a link to one keeps working; the service worker leaves them alone.
DOWNLOADS_DIR = "downloads"
# OSIS is the format CrossWire's osis2mod makes SWORD modules from (the
# modules many free Bible apps read); EPUB is for e-readers and phones, a
# file to open as it is rather than a zip.
DOWNLOAD_FORMATS = ("usfm", "json", "osis", "epub")
# Where the downloads are published instead, when set: the GitHub release
# .github/workflows/downloads.yml uploads them to, with downloads.json
# (scripts/build_downloads.py) listing them. Making the 96 zips (131 MB)
# took about 5 minutes of every site build, and every deploy carried them,
# though the text changes them only now and then. The site build then
# reads downloads.json for the download page and links each file there; if
# it can't be read (no release yet, no network), the files are made here
# as before.
DOWNLOADS_RELEASE = os.environ.get("OWB_DOWNLOADS_RELEASE", "").rstrip("/")
DOWNLOADS_INDEX = "downloads.json"


def build_commit():
    """(commit, ISO date) of the build's source, or ("", "") outside git."""
    commit = os.environ.get("RENDER_GIT_COMMIT", "")
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%H %cI", *([commit] if commit else [])], cwd=ROOT,
                             capture_output=True, text=True, timeout=10, check=True).stdout.split()
        return out[0], out[1]
    except (OSError, subprocess.SubprocessError, IndexError):
        return commit, ""


def download_readme(m, fmt):
    missing = m["missing"]["count"]
    what = {"usfm": "one USFM file per book, numbered in canonical order",
            "json": f"{m['edition']}.json: the books, chapters and verses as JSON",
            "osis": f"{m['edition']}.osis.xml: the whole text as one OSIS 2.1 document, from which\n"
                    "CrossWire's osis2mod makes a SWORD module (versification KJV)"}[fmt]
    return f"""{m["title"]}, {m["language_name"]}, {m["level_name"]}
{"=" * 40}

{m["verses"]:,} verses; {missing:,} not yet translated (listed in manifest.json).
This zip holds {what}, and manifest.json, which describes the edition: its
numbering, the reader settings it uses, review status counts and the
source commit.

{m["note"]}

Licence: {m["licence"]} ({m["licence_url"]}). See LICENSE.
Please credit "{m["credit"]}" where you can; you don't have to.

The latest files and the reasoning behind every sentence: {m["url"]}
Built {m["generated_at"] or "from a working copy"}{f" from commit {m['commit']}" if m["commit"] else ""}.
"""


def _download_records():
    """Every record as content/ has it (our numbering), its texts curled as
    the site shows them, for the downloads (downloads())."""
    seen = {}
    for book in sorted({b for b, _ in chapters()}, key=refs.BOOK_CODES.index):
        for path in sorted((ROOT / "content" / book).glob("*.json")):
            for r in json.loads(path.read_text(encoding="utf-8"))["records"]:
                seen.setdefault(r["id"], r)
    return tuple(curl_record(built_languages_only(r)) for r in seen.values())


@functools.lru_cache(maxsize=None)
def downloads():
    """{(lang, level, fmt): (filename, zip bytes, manifest)} for every reading
    language with text, at every level, in every format."""
    # export.build() takes our numbering and moves each verse to its English
    # number itself, so the records go in as content/ numbers them: the
    # site's records (_all_records) are already in reader numbering, and
    # renumbering those again put Exodus 8:25-28 at 8:29-32 twice.
    records = _download_records()
    expected = [v for book, chapter in chapters() for v in source_chapter_verses(book, chapter)]
    reader_paragraphs = frozenset().union(*paragraph_verses().values())
    paragraphs = frozenset(r["source_refs"][0] for r in _all_records()
                           if r["refs"] and r["refs"][0] in reader_paragraphs)
    commit, date = build_commit()
    licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
    have = status_counts()["languages"]
    out = {}
    for lang in owb_languages.READING:
        if lang not in have:
            continue
        for level in export.LEVELS:
            for fmt in DOWNLOAD_FORMATS:
                name, _, data, m = export.build(records, lang, level, fmt, expected=expected, paragraphs=paragraphs,
                                                words_of_jesus=words_of_jesus.marked(),
                                                generated_at=date, commit=commit)
                if fmt == "epub":
                    out[lang, level, fmt] = (name, data, m)   # an e-book is opened as it is; its first page has the licence
                    continue
                buf = io.BytesIO()
                if fmt == "usfm":
                    buf.write(data)   # manifest.json and the books, to which the README and licence are added
                    mode = "a"
                else:
                    mode, name = "w", (name.replace(".json", "-json.zip") if fmt == "json"
                                       else name.replace(".osis.xml", "-osis.zip"))
                with zipfile.ZipFile(buf, mode, zipfile.ZIP_DEFLATED) as z:
                    def put(path, text):
                        info = zipfile.ZipInfo(path, export.ZIP_DATE)
                        info.compress_type = zipfile.ZIP_DEFLATED
                        z.writestr(info, text.encode())
                    if fmt in ("json", "osis"):
                        put(f"{m['edition']}.{'json' if fmt == 'json' else 'osis.xml'}", data.decode())
                        put("manifest.json", json.dumps(m, ensure_ascii=False, indent=1) + "\n")
                    put("README.txt", download_readme(m, fmt))
                    put("LICENSE", licence)
                out[lang, level, fmt] = (name, buf.getvalue(), m)
        # Modules for Bible software (owb/modules.py), Balanced only.
        for fmt in modules.MODULE_FORMATS:
            made = modules.build(records, lang, "B", fmt, licence, expected=expected, paragraphs=paragraphs,
                                 words_of_jesus=words_of_jesus.marked(), generated_at=date, commit=commit)
            if made:
                out[lang, "B", fmt] = made
    return out


def downloads_index(files):
    """downloads.json for files (downloads()): each file's name and size and
    what the download page says of its edition, without the zips."""
    commit, date = build_commit()
    return {"commit": commit, "generated_at": date, "files": [
        {"lang": lang, "level": level, "fmt": fmt, "name": name, "size": len(data),
         "manifest": {"verses": m["verses"], "missing": {"count": m["missing"]["count"]},
                      "generated_at": m["generated_at"]}}
        for (lang, level, fmt), (name, data, m) in files.items()]}


def _released_downloads():
    """downloads.json from DOWNLOADS_RELEASE, or None if it can't be read."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"{DOWNLOADS_RELEASE}/{DOWNLOADS_INDEX}", timeout=60) as answer:
            return json.loads(answer.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        print(f"downloads: {DOWNLOADS_RELEASE}/{DOWNLOADS_INDEX} could not be read ({e}); "
              "making the files here", file=sys.stderr)
        return None


@functools.cache
def download_listing():
    """{(lang, level, fmt): (filename, size, url, manifest)} for the download
    page, and whether the files are published elsewhere (DOWNLOADS_RELEASE):
    then the site build doesn't make them."""
    index = _released_downloads() if DOWNLOADS_RELEASE else None
    if index:
        return {(f["lang"], f["level"], f["fmt"]): (f["name"], f["size"], f"{DOWNLOADS_RELEASE}/{f['name']}",
                                                     f["manifest"]) for f in index["files"]}, True
    return {key: (name, len(data), download_url(name), m) for key, (name, data, m) in downloads().items()}, False


def download_url(name):
    return f"/{DOWNLOADS_DIR}/{name}"


def file_size(size, lang):
    """A file's size in MB (or KB under one MB), in lang's way of writing numbers."""
    d = catalog(lang)["download"]
    if size < 1024 * 1024:
        return d["kb"].format(n=number(max(1, round(size / 1024)), lang))
    return d["mb"].format(n=f"{size / 1024 / 1024:.1f}".replace(".", d["decimal"]))


def download_page(lang="en"):
    """/download/: the ready-made files, the page's language first."""
    d = catalog(lang)["download"]
    levels = catalog(lang)["levels"]
    files, _ = download_listing()
    # The page's language first, then the site's order (a set alone would
    # order them by the hash seed, so each build could list them differently).
    order = {code: i for i, code in enumerate(LANGUAGES)}
    langs = sorted({code for code, _, _ in files}, key=lambda code: (code != lang, order.get(code, len(order)), code))
    # The formats the listing has: a release made before a format was added lacks it.
    formats = [fmt for fmt in DOWNLOAD_FORMATS + modules.MODULE_FORMATS if any(f == fmt for _, _, f in files)]
    heads = "".join(f'<th scope="col">{d[fmt]}</th>' for fmt in formats)
    sections = []
    for code in langs:
        rows = []
        for level in export.LEVELS:
            cells = []
            for fmt in formats:
                if (code, level, fmt) not in files:
                    cells.append("<td></td>")
                    continue
                name, size, href, _ = files[code, level, fmt]
                cells.append(f'<td><a href="{href}" download>{d[fmt]}</a> '
                             f'<span class="fine">{file_size(size, lang)}</span></td>')
            rows.append(f'<tr><th scope="row">{html.escape(levels[level])}</th>{"".join(cells)}</tr>')
        m = files[code, "B", "usfm"][3]
        counts = d["counts"].format(verses=number(m["verses"], lang), missing=number(m["missing"]["count"], lang))
        sections.append(f'<h2 id="dl-{code}"><span lang="{code}">{owb_languages.native(code)}</span></h2>\n'
                        f'<p>{counts}</p>\n'
                        # Six formats are wider than a phone: the table scrolls, not the page.
                        f'<div class="table-scroll"><table class="status-table" aria-labelledby="dl-{code}"><thead><tr>'
                        f'<th scope="col">{d["level"]}</th>{heads}'
                        f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    m = next(iter(files.values()))[3]
    built = d["built"].format(date=m["generated_at"][:10]) if m["generated_at"] else ""
    body = f"""
<div class="prose status">
<p class="eyebrow">{d["title"]}</p>
<h1>{d["heading"]}</h1>
<p class="dek">{d["dek"]}</p>
<p class="notice">{d["draft"]}</p>
<ul>
<li>{d["usfm_note"]}</li>
<li>{d["json_note"]}</li>
{"".join(f"<li>{d[fmt + '_note']}</li>" for fmt in formats if fmt in ("osis", "epub"))}
{f"<li>{d['modules_note']}</li>" if set(formats) & set(modules.MODULE_FORMATS) else ""}
<li>{d["settings_note"]}</li>
</ul>
<p>{d["licence"]}</p>
{"".join(sections)}
<p class="fine">{built}</p>
</div>
{data_html(lang)}"""
    return page(lang, d["title"], body, path="/download/", current="/about/", description=d["description"])


def llms_txt():
    """/llms.txt: a short Markdown guide to the site for AI tools
    (https://llmstxt.org): what it is, how its pages are laid out, where the
    method and the data are, and how far review has got."""
    c = status_counts()
    other = ", ".join(f"/{code}/" for code in LANGUAGES if code != "en")
    method = sorted((a for a in load_articles("en") if a["section"] == "method"), key=lambda a: a["order"])
    articles = "".join(f"- [{a['title']}]({SITE_URL}{article_url(a)}): {a['summary']}\n" for a in method)
    names = ", ".join(owb_languages.READING[code]["name"] for code in c["languages"])
    intros = "".join(f"- [{BOOK_NAMES[b]['en']}]({SITE_URL}{book_url(b)}): {load_intro(b)['summary']}\n"
                     for b, _ in books("en") if "en" in book_languages(b))
    return f"""# {SITE_NAME}

> A free Bible translation from Hebrew and Greek with the reasoning behind every sentence. The translation, its notes and its reasoning records are in the public domain (CC0 1.0). Every sentence is drafted with AI help and stays marked as a draft until a named human reviewer who reads the original language approves it.

At this build, {c["all"]:,} sentences are drafted and {c["approved"]:,} are reviewed by a person. Languages so far: {names}. Quote a sentence as a draft unless its page says it is reviewed.

## Reading the site

- A chapter is at {SITE_URL}/<book>/<chapter>/, with the book's three-letter code in lower case: {SITE_URL}/jhn/3/ is John 3, and {SITE_URL}/jhn/3/#v16 is its verse 16. Other languages have a prefix ({other}).
- A chapter page has the Balanced text and its footnotes as HTML. The full reasoning record of each sentence (the original words, a literal gloss, three levels of translation and every decision with its alternatives and reason) is in the page's data and opens beside the verse in the reader.
- Old Testament verses are numbered as in the Hebrew text, so a psalm's title is verse 1.
- {"Every verse has" if WORKER_PAGES else f"{len(verse_page_ids()):,} verses have"} a page of their own at {SITE_URL}/<book>/<chapter>/<verse>/ ({SITE_URL}/jhn/3/16/){", in each language it is translated into" if WORKER_PAGES else ""}: the verse at all three levels, the original words, a literal gloss and every decision behind it, with its alternatives and reason, as HTML. They are the best-known verses and every verse with a footnoted question of meaning.
- {"Each English chapter page and the English page of each best-known verse have" if WORKER_PAGES else "Each English chapter and verse page has"} a plain Markdown copy beside it, named by its <link rel="alternate" type="text/markdown">: {SITE_URL}/jhn/3/index.md, {SITE_URL}/jhn/3/16/index.md.
- Each English topic page ({SITE_URL}/topics/anxiety/) and article ({SITE_URL}/articles/jerome-and-the-vulgate/) has a Markdown copy too, at index.md beside it.
- The whole English translation so far, chapter by chapter in the Balanced text, is one Markdown file: {SITE_URL}/llms-full.txt.
- When you quote a verse, link its verse page where it has one ({SITE_URL}/jhn/3/16/), else its chapter with the verse's anchor ({SITE_URL}/jhn/3/#v16), and say it is the Open Word Bible, a draft unless the page says it is reviewed.
- A Greek, Hebrew or Aramaic word found {WORD_PAGE_MIN} times or more has a page at {SITE_URL}/word/<Strong's number>-<transliteration>/ ({SITE_URL}/word/g26-agape/): its glosses, where it occurs and the decisions that name it. Every word is listed at {SITE_URL}/word/greek/, {SITE_URL}/word/hebrew/ and {SITE_URL}/word/aramaic/.

## Key pages

- [Read]({SITE_URL}/read/): every book and chapter translated so far.
{intros}- [Key terms]({SITE_URL}/terms/): the key Greek and Hebrew words and the English each keeps.
- [Articles]({SITE_URL}/articles/): the method, close readings and the history of the Bible's text.
- [About]({SITE_URL}/about/): licences and source credits.
- [What we believe]({SITE_URL}/about/beliefs/)

## Method

{articles}
## Data

- Every chapter's text in every language, as JSON: {SITE_URL}/{VERSES_DIR}/<BOOK>/<chapter>.json, with the book's code in capitals ({SITE_URL}/{VERSES_DIR}/JHN/3.json). "v" maps each verse number to its languages, and each language to its levels: "L" Literal, "B" Balanced, "R" Readable. The text carries the reader's markup: a reader setting is written {{{{name:option|option}}}}, and the site shows the first option unless it is deity_pronoun, which shows the second ("{{{{deity_pronoun:him|Him}}}}" reads "Him"); "\\v 13" marks where verse 13 begins inside a sentence, and "\\q" a poetic line. The verse pages and Markdown copies show the text as read. Fetch the JSON to quote a verse's exact wording in any language.
- [Downloads]({SITE_URL}/download/): each language and level as USFM, plain text and more, in zip files.
- [Source code and data]({GITHUB_URL}): one JSON file of reasoning records per passage in content/.
- The original-language words come from the SBL Greek New Testament, the Open Scriptures Hebrew Bible and the MACULA datasets, which keep their own licences: {SITE_URL}/about/#credits
"""


def beliefs_page(lang="en"):
    """What we believe: the Apostles' Creed first, then the vision, mission
    and values that grow out of it. All of it comes from the catalog's
    "beliefs" entry, so each language has its own wording."""
    b = catalog(lang)["beliefs"]
    creed = "".join(f"<p>{p}</p>" for p in b["creed"][:-1])
    creed += f'<p>{b["creed"][-1]} <span class="amen">{b["amen"]}</span></p>'
    # Where the creed's word for the church reads as "Catholic" (English,
    # Portuguese, Tagalog), an asterisk on it points to a footnote saying it
    # means the universal church; languages that already say "universal"
    # leave the footnote empty.
    footnote = f'<p class="creed-footnote">{b["creed_footnote"]}</p>' if b["creed_footnote"] else ""
    values = "".join(f"<li><strong>{name}:</strong> {text}</li>" for name, text in b["values"])
    body = f"""
<div class="prose beliefs">
<p class="kicker">{b["kicker"]}</p>
<h1>{b["heading"]}</h1>
<div class="creed">{creed}</div>
{footnote}
<p class="creed-note">{b["scripture"]}</p>
<hr class="ornament">
<div class="aims">
<section><h2>{b["vision_title"]}</h2><p>{b["vision"]}</p></section>
<section><h2>{b["mission_title"]}</h2><p>{b["mission"]}</p></section>
</div>
<hr class="ornament">
<h2>{b["values_title"]}</h2>
<ul class="guides">{values}</ul>
</div>
"""
    return page(lang, b["title"], body, path="/about/beliefs/", current="/about/",
                description=b["description"])


def legal_page(lang, key, path):
    """The privacy notice (key "privacy") or the terms of use
    ("terms_of_use"), from the catalog entry of that name: a heading, the
    date it last changed, then titled sections of paragraphs. A paragraph
    may be a list; {account}, {credits}, {issues}, {source} and {privacy}
    become links in lang."""
    c = catalog(lang)[key]
    links = {"account": url(lang, "/account/"), "credits": url(lang, "/about/#credits"),
             "issues": GITHUB_URL + "/issues", "source": GITHUB_URL, "privacy": url(lang, "/about/privacy/")}

    def block(text):
        text = text.format(**links)
        return text if text.startswith("<ul>") else f"<p>{text}</p>"

    sections = "".join(f"<h2>{heading}</h2>{''.join(map(block, paragraphs))}" for heading, paragraphs in c["sections"])
    body = f"""
<div class="prose legal">
<h1>{c["heading"]}</h1>
<p class="fine">{c["updated"]}</p>
<p class="dek">{c["dek"]}</p>
{sections}
</div>
"""
    return page(lang, c["title"], body, path=path, current="/about/", description=c["description"])


# The review board (/review/, English): which books still need a named
# reviewer in each layer, the meaning (checked against the Greek or Hebrew)
# and each language's wording, so a reader who can review offers to adopt
# one. The books and chapters come from content/; site.js fills in from
# /api/review-board (backend/feedback/board.py) how much is approved and
# whether a reviewer is on it, and sends an offer as a reader message of
# kind "offer" for an editor to assign. It never names a reviewer.
REVIEW_PATH = "/review/"
REVIEW_LAYERS = (("grc", "Greek meaning", "Checked against the Greek New Testament by someone who reads it."),
                 ("hbo", "Hebrew meaning", "Checked against the Hebrew and Aramaic Old Testament by someone who reads it."))


def review_layers():
    """(layer, name, note, [(book, chapters)]) for every review layer with
    drafted books: the two meaning layers, then each reading language."""
    out = []
    for code, name, note in REVIEW_LAYERS:
        found = [(b, len(ps)) for b, ps in books() if source_language(b) == code]
        if found:
            out.append((code, name, note, found))
    for code in LANGUAGES:
        found = [(b, len(ps)) for b, ps in books(code)]
        if found:
            name = owb_languages.READING[code]["name"]
            native = owb_languages.native(code)
            out.append((code, f"{name} wording" + (f" ({native})" if native != name else ""),
                        f"Read by a native speaker of {name}, for whether it is natural, clear and faithful.", found))
    return out


def review_page(lang="en"):
    layers = review_layers()
    options = "".join(f'<option value="{code}">{html.escape(name)}</option>' for code, name, _, _ in layers)
    sections = []
    for i, (code, name, note, found) in enumerate(layers):
        items = "".join(f'<li data-b="{b}"><span class="rb-name">{html.escape(BOOK_NAMES[b]["en"])}</span>'
                        f' <span class="rb-ch">{n} ch.</span><span class="rb-state"></span></li>' for b, n in found)
        sections.append(f'<section class="rb-layer" data-layer="{code}"{"" if i == 0 else " hidden"}>'
                        f'<h2>{html.escape(name)}</h2><p class="fine">{html.escape(note)}</p><ul class="rb-books">{items}</ul></section>')
    body = f"""
<div class="prose review-board" id="review-board">
<h1>Adopt a book</h1>
<p class="dek">Every sentence of Open Word Bible is drafted with AI and stays marked as a draft until a named person reviews it. Pick a book you could review and offer to take it on. An editor will write to you about how review works.</p>
<p>There are two kinds of review. A <strong>meaning</strong> reviewer reads Greek or Hebrew and checks what each sentence says against the original, with the reasons given for it. A <strong>wording</strong> reviewer is a native speaker of one of the reading languages and checks that the sentence is natural, clear and says that meaning.</p>
<p>Offering doesn't commit you to anything, and your name is never shown on the site unless you agree to it.</p>
<p class="rb-pick"><label for="rb-layer">Review layer</label> <select id="rb-layer">{options}</select></p>
{"".join(sections)}
<div class="rb-offer" hidden>
<h2 class="rb-offer-title"></h2>
<label for="rb-note">Anything an editor should know (optional): how you read the original or the language, and how much time you have.</label>
<textarea id="rb-note" rows="4" maxlength="1500"></textarea>
<p class="rb-actions"><button type="button" class="copy-link rb-send">Send my offer</button> <button type="button" class="copy-link rb-cancel">Cancel</button></p>
<p class="rb-status" role="status"></p>
</div>
<p class="fine">Readers can also check a single sentence from the reader: open a verse, then <em>Send a note</em> and <em>Sentence check</em>.</p>
</div>
"""
    return page(lang, "Adopt a book", body, path=REVIEW_PATH, current="/about/",
                description="Help review Open Word Bible: pick a book that still needs a Greek or Hebrew reviewer or a native speaker, and offer to adopt it.",
                translated=("en",))


# The key-terms glossary: /terms/ lists every key term (data/key_terms.json)
# and /terms/<slug>/ shows one with every place it is used in the drafted
# text, so a reader can check that the translation keeps its word.

def term_key(term):
    """A key term's identity: its source language and Strong's number
    (Greek and Hebrew numbers overlap), as owb.validate keys it."""
    return (term.get("language", "grc"), term["strong"])


def term_strong(term):
    """A key term's Strong's number as it is usually cited: G1391, H3068."""
    return ("H" if term_key(term)[0] == "hbo" else "G") + term["strong"].lstrip("0")


def term_slug(term):
    """A key term's page slug: the "slug" set in data/key_terms.json, which
    never changes, so links to the page keep working."""
    return term["slug"]


def term_path(term, book=None):
    """A key term's page, or the page of its uses in one book."""
    return f"/terms/{term_slug(term)}/" + (f"{book.lower()}/" if book else "")


class TermUse(NamedTuple):
    """One sentence that uses a key term: the record, the term's words in
    it (token ids) and the verses they are in, the English levels that do
    not use a settled word, and the decisions that explain why
    (owb.validate.explaining_decisions)."""
    record: dict
    tokens: list
    verses: list
    departs: list
    decisions: list


@functools.lru_cache(maxsize=None)
def term_uses():
    """Every use of every key term in the drafted text, by term_key, in
    canonical order: one TermUse per sentence (a sentence across a chapter
    break counts once). Words are matched by Strong's number and language,
    as owb.validate matches them."""
    uses, seen, by_id, loaded = {key: [] for key in validate.KEY_TERMS}, set(), {}, set()
    # The records are passages()' (built once); only the word extracts are
    # read here, each once.
    for p in passages():
        for r in p.records:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            for ref in {(refs.parse(v).book, refs.parse(v).chapter) for v in r["refs"]} - loaded:
                loaded.add(ref)
                for vid, ws in reader_chapter_words(*ref).items():
                    by_id.update((w["id"], (vid, w.get("strong") or "")) for w in ws)
            found = {}
            for tid in r["source"]["tokens"]:
                if tid not in by_id:
                    continue
                vid, strong = by_id[tid]
                term = validate.key_term(tid, strong)
                if term:
                    found.setdefault(term_key(term), []).append((tid, vid))
            if not found:
                continue
            explained = validate.explaining_decisions(r)
            english = r["renderings"].get("en", {})
            for key, hits in found.items():
                term = validate.KEY_TERMS[key]
                departs = [level for level in validate.LEVELS if level in english and not
                           validate.key_term_pattern(validate.key_term_words(term, level)).search(english[level])]
                decisions = list({d["id"]: d for tid, _ in hits for d in explained.get(tid, [])}.values())
                verses = sorted({vid for _, vid in hits}, key=lambda v: refs.parse(v).sort_key())
                uses[key].append(TermUse(r, [tid for tid, _ in hits], verses,
                                         departs if decisions else [], decisions if departs else []))
    return uses


def term_count(term):
    """How many times a key term's word is in the drafted text."""
    return sum(len(u.tokens) for u in term_uses()[term_key(term)])


def emphasise(text, words):
    """Escaped text with the key term's English words marked. Words in the
    term's own case ("LORD") win over the same letters in another case
    ("Lord"); with none, any case will do ("Grace" opening a sentence)."""
    text = html.escape(text, quote=False)
    if not words:
        return text
    exact = validate.key_term_pattern(words, 0)
    pattern = exact if exact.search(text) else validate.key_term_pattern(words)
    return pattern.sub(r'<mark class="term-hit">\g<0></mark>', text)


def term_english_html(term, lang):
    """The settled English words, one line for every level or one per level."""
    allowed = term["english"]
    levels = catalog(lang)["levels"]
    if not isinstance(allowed, dict):
        return (f'<p class="term-words"><span class="term-level">{t(lang, "terms.every_level")}</span> '
                f'<span lang="en">{", ".join(html.escape(w) for w in allowed)}</span></p>')
    return "".join(f'<p class="term-words"><span class="term-level">{levels[level]}</span> '
                   f'<span lang="en">{", ".join(html.escape(w) for w in allowed.get(level, []))}</span></p>'
                   for level in validate.LEVELS)


def term_lemma(term, cls="term-lemma"):
    return f'<span class="{cls}" lang="{term_key(term)[0]}">{html.escape(term["lemma"])}</span>'


def term_sense(term, lang):
    """A key term's sense, in lang where it is translated (data/cards/), and
    the language it is in."""
    tr = term_translation(term, lang)
    return (tr["sense"], lang) if tr else (term["sense"], "en")


def term_row(term, lang="en"):
    """A key term in a list: its lemma, sense, settled English and uses."""
    english = ", ".join(term_english(term))
    sense, sense_lang = term_sense(term, lang)
    return (f'<li><a class="term-row" href="{url(lang, term_path(term))}">'
            f'{term_lemma(term)}'
            f'<span class="term-sense"{lang_attr(sense_lang, lang)}>{html.escape(sense)}</span>'
            f'<span class="term-english"{lang_attr("en", lang)}>{html.escape(english)}</span>'
            f'<span class="term-count">{tn(lang, "terms.count", term_count(term))}</span></a></li>')


def terms_page(lang="en"):
    """Every key term, Greek and then Hebrew, with its settled English and
    how often the drafted text uses it."""
    def row(term):
        return term_row(term, lang)

    groups = []
    for code in ("grc", "hbo"):
        terms = sorted((term for term in validate.KEY_TERMS.values() if term_key(term)[0] == code),
                       key=lambda term: term["sense"].lower())
        if terms:
            groups.append(f'<section class="term-group" id="{code}" aria-labelledby="{code}-h">'
                          f'<h2 id="{code}-h">{t(lang, "terms.group_" + code)}</h2>'
                          f'<ul class="term-list">{"".join(row(term) for term in terms)}</ul></section>')
    note = f'<p class="fine">{t(lang, "notes_in_english")}</p>' if lang != "en" else ""
    body = f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "terms.title")}</p>
<h1>{t(lang, "terms.heading")}</h1>
<p class="dek">{t(lang, "terms.dek")}</p>
</header>
<nav class="a-jump" aria-label="{t(lang, "terms.title")}"><ul>{"".join(
        f'<li><a href="#{code}">{t(lang, "terms.group_" + code)}</a></li>' for code in ("grc", "hbo"))}</ul></nav>
{note}
{"".join(groups)}
"""
    return page(lang, t(lang, "terms.title"), body, path="/terms/", current="/about/",
                description=t(lang, "meta.terms_description"))


def footnoted_variants():
    """Every text_variant decision with a footnote, as [(book, [(record,
    decision), ...]), ...] in canonical order, each sentence once
    (docs/text-variants.md says which variants get a footnote)."""
    by_book, seen = {}, set()
    for p in passages():
        for r in p.records:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            for d in r.get("decisions") or []:
                if d.get("category") == "text_variant" and d.get("footnote"):
                    by_book.setdefault(p.book, []).append((r, d))
    return list(by_book.items())


VARIANTS_PATH = "/variants/"


def variants_book_url(book):
    return f"{VARIANTS_PATH}{book.lower()}/"


def variants_page(lang="en"):
    """The footnoted text variants: a book a line with its count, each
    linking to the book's page of them (variants_book_page). One page of
    every note was over 400 KB."""
    jump = []
    for book, found in footnoted_variants():
        count = t(lang, "variants.count_one") if len(found) == 1 else t(lang, "variants.count", n=len(found))
        jump.append(f'<li><a href="{url(lang, variants_book_url(book))}">{html.escape(book_name(book, lang))}</a> '
                    f'<span class="fine">{html.escape(count)}</span></li>')
    title = t(lang, "variants.title")
    body = f"""
<header class="page-head">
<p class="eyebrow">{title}</p>
<h1>{t(lang, "variants.heading")}</h1>
<p class="dek">{t(lang, "variants.dek")}</p>
</header>
<ul class="variant-books">{"".join(jump)}</ul>
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (title, VARIANTS_PATH)])}
"""
    body += collection_ld(lang, title, VARIANTS_PATH, body, within="/")
    return page(lang, title, body, path=VARIANTS_PATH, current="/about/",
                description=t(lang, "meta.variants_description"))


def variants_book_page(book, found, lang="en"):
    """One book's footnoted variants: each verse's reference (linked to the
    reader), the reading followed and the others."""
    ui = catalog(lang)
    name = html.escape(book_name(book, lang))
    items = []
    english = False  # a note shown in English because it has no current translation
    notes = book_notes(book, lang)
    for r, d in found:
        ref = refs.parse(r["refs"][0])
        label = html.escape(verse_name(book, ref.chapter, ref.verse, lang))
        href = verse_link(book, ref.chapter, ref.verse, lang)
        where = f'<a href="{href}">{label}</a>' if href else label
        tr = notes.get(r["id"], {}).get(d["id"])
        english = english or (lang != "en" and not tr)
        items.append(f'<li class="variant"><span class="variant-ref">{where}</span> '
                     f'<span class="variant-note">{note_html(d, lang, tr)}</span></li>')
    count = t(lang, "variants.count_one") if len(found) == 1 else t(lang, "variants.count", n=len(found))
    note = f'<p class="fine">{ui["notes_in_english"]}</p>' if english else ""
    title = t(lang, "variants.book_title", book=book_name(book, lang))
    path = variants_book_url(book)
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{url(lang, VARIANTS_PATH)}">{t(lang, "variants.title")}</a></p>
<h1>{html.escape(title)}</h1>
<p class="dek">{html.escape(count)}</p>
</header>
{note}
<section class="variant-book" id="{book.lower()}"><ul class="variant-list">{"".join(items)}</ul></section>
<p class="verse-pages"><a href="{url(lang, VARIANTS_PATH)}">{t(lang, "variants.heading")}</a> ·
<a href="{book_href(book, lang)}">{name}</a></p>
{breadcrumb_ld(lang, [(SITE_NAME, "/"), (t(lang, "variants.title"), VARIANTS_PATH), (title, path)])}
"""
    return page(lang, title, body, path=path, current="/about/", description=t(lang, "variants.dek"))


# A term with more uses than this has each book's list folded away.
TERM_OPEN_USES = 40


def term_use_html(term, use, lang):
    """One sentence: its verse links, its Balanced English with the term's
    word marked, and the decision that explains a different word."""
    links = []
    for vid in use.verses:
        ref = refs.parse(vid)
        links.append(f'<a href="{url(lang, chapter_url(ref.book, ref.chapter))}#v{ref.verse}">'
                     f'{verse_name(ref.book, ref.chapter, ref.verse, lang)}</a>')
    english = use.record["renderings"].get("en", {})
    level = "B" if "B" in english else next(iter(english), "B")
    sentence = emphasise(plain(english.get(level, "")), validate.key_term_words(term, level))
    why = ""
    if use.decisions:
        levels = catalog(lang)["levels"]
        why = "".join(
            f'<div class="term-why"><p class="term-why-head">{t(lang, "terms.otherwise", levels=", ".join(levels[lv] for lv in use.departs))}</p>'
            f'<p class="term-why-text"{lang_attr("en", lang)}><strong>{html.escape(plain(d["choice"]))}</strong> '
            f'{html.escape(plain(d["reason"]))}</p></div>'
            for d in use.decisions)
    return (f'<li class="term-use{" departs" if use.decisions else ""}">'
            f'<p class="term-ref">{" ".join(links)}</p>'
            f'<p class="term-text"{lang_attr("en", lang)}>{sentence}</p>{why}</li>')


# A term with more uses than this gives each book's sentences a page of
# their own (/terms/<slug>/<book>/), so no page grows with the whole Bible.
TERM_SPLIT_USES = 300


def term_books(term):
    """A key term's uses by book, in canonical order."""
    by_book = {}
    for u in term_uses()[term_key(term)]:
        by_book.setdefault(refs.parse(u.verses[0]).book, []).append(u)
    return by_book


def term_split(term):
    """Whether a key term's sentences are on one page per book."""
    return term_count(term) > TERM_SPLIT_USES


def term_head(term, lang, heading, eyebrow):
    code = term_key(term)[0]
    return f"""
<header class="page-head term-head">
<p class="eyebrow">{eyebrow}</p>
<h1{heading[1]}>{heading[0]}</h1>
<p class="term-id">{term_lemma(term, "term-lemma big")}
<span class="term-strong">{t(lang, "terms.language_" + code)} &middot; Strong&rsquo;s {term_strong(term)}</span></p>
{save_word_button(term["lemma"], term["sense"], code, lang)}
</header>"""


def save_word_button(lemma, gloss, language, lang):
    """A button that puts a dictionary form in the reader's word list
    (web/site.js OWBStudy), shown once the script is running."""
    return (f'<p class="word-save-row"><button class="mark-bookmark save-word" type="button" hidden '
            f'data-save-word="{html.escape(lemma)}" data-gloss="{html.escape(gloss)}" data-l="{language}" '
            f'data-label-save="{html.escape(t(lang, "word.ui")["save"])}" '
            f'data-label-saved="{html.escape(t(lang, "word.ui")["saved"])}"></button> '
            f'<a class="mark-all" href="{url(lang, "/saved/")}#words">{t(lang, "word.ui")["list"]}</a></p>')


def term_book_chips(term, lang, current=None):
    """Each book's count of uses, linking to its list: further down the
    page, or to the book's own page when the term is split."""
    def href(book):
        return url(lang, term_path(term, book)) if term_split(term) else f"#{book.lower()}"
    return (f'<nav class="a-jump term-books" aria-label="{t(lang, "terms.by_book")}"><ul>'
            + "".join(f'<li><a href="{href(book)}"{" aria-current=page" if book == current else ""}>'
                      f'{book_name(book, lang)} <span>{sum(len(u.tokens) for u in us)}</span></a></li>'
                      for book, us in term_books(term).items())
            + "</ul></nav>")


def term_page(term, lang="en"):
    """One key term: its lemma, Strong's number and sense, its settled
    English at each level and the note on it, then its uses: counts by
    book, the exceptions, and every sentence by book (or, for a term with
    many uses, a link to each book's page)."""
    uses = term_uses()[term_key(term)]
    total = term_count(term)
    by_book = term_books(term)
    note = f'<p class="fine">{t(lang, "notes_in_english")}</p>' if lang != "en" else ""
    if uses:
        departs = [u for u in uses if u.decisions]
        exceptions = (f'<section class="term-section" aria-labelledby="otherwise-h">'
                      f'<h2 id="otherwise-h">{t(lang, "terms.exceptions")} <span class="term-count">{len(departs)}</span></h2>'
                      f'<p class="fine">{t(lang, "terms.exceptions_dek")}</p>'
                      f'<ol class="term-uses">{"".join(term_use_html(term, u, lang) for u in departs)}</ol></section>'
                      if departs else "")
        if term_split(term):
            sentences = f'<p class="fine">{t(lang, "terms.books_dek")}</p>'
        else:
            openly = " open" if total <= TERM_OPEN_USES else ""
            books_html = "".join(
                f'<details class="term-book" id="{book.lower()}"{openly}><summary>{book_name(book, lang)} '
                f'<span class="term-count">{tn(lang, "terms.count", sum(len(u.tokens) for u in us))}</span></summary>'
                f'<ol class="term-uses">{"".join(term_use_html(term, u, lang) for u in us)}</ol></details>'
                for book, us in by_book.items())
            sentences = (f'<section class="term-section" aria-labelledby="uses-h"><h2 id="uses-h">{t(lang, "terms.uses")}</h2>'
                         f'<p class="fine">{t(lang, "terms.uses_dek")}</p>{books_html}</section>')
        listing = (f'<p>{t(lang, "terms.summary", times=tn(lang, "terms.times", total), books=tn(lang, "terms.books", len(by_book)))}</p>'
                   f'{term_book_chips(term, lang)}'
                   + (f'{sentences}{exceptions}' if term_split(term) else f'{exceptions}{sentences}'))
    else:
        listing = f'<p class="notice">{t(lang, "terms.none")}</p>'
    sense, sense_lang = term_sense(term, lang)
    tr = term_translation(term, lang)
    head = term_head(term, lang, (html.escape(sense), lang_attr(sense_lang, lang)),
                     f'<a href="{url(lang, "/terms/")}">{t(lang, "terms.title")}</a>')
    definition = term_definition(term, lang, sense)
    body = f"""{head}
<p class="dek term-def">{html.escape(definition)}</p>
<section class="term-section" aria-labelledby="settled-h">
<h2 id="settled-h">{t(lang, "terms.settled")}</h2>
{term_english_html(term, lang)}
<p class="term-note"{lang_attr(sense_lang if "note" in tr else "en", lang)}>{html.escape(tr.get("note", term.get("note", "")))}</p>
{note}
</section>
<section class="term-section" aria-labelledby="where-h">
<h2 id="where-h">{t(lang, "terms.where")}</h2>
{listing}
</section>
"""
    description = shorten(definition)
    body += term_ld(term, lang, sense, definition)
    return page(lang, term_title(lang, sense, term["lemma"]), body, path=term_path(term),
                current="/about/", description=description)


def term_title(lang, sense, lemma):
    """A key term's <title>, led by the word people search: a sense that
    names its transliteration ("loyal love (hesed)") puts that first
    ("Hesed meaning: loyal love in the Bible (חֶסֶד)")."""
    m = re.fullmatch(r"(.+?) \(([^()]+)\)", sense)
    if m:
        named = m[2][:1].upper() + m[2][1:]
        return t(lang, "terms.seo_title_named", name=named, sense=m[1], lemma=lemma)
    return t(lang, "terms.seo_title", sense=sense, lemma=lemma)


def term_definition(term, lang, sense):
    """A key term's page opens with what it is: its word, language and
    Strong's number, its sense, and the English kept for it."""
    return t(lang, "terms.definition", lemma=term["lemma"], language=t(lang, "terms.language_" + term_key(term)[0]),
             strong=term_strong(term), sense=sense, english=", ".join(term_english(term)))


def term_ld(term, lang, sense, description):
    """schema.org data for a key term: a defined term in the translation's
    set of key terms, named by its sense, with the original word and its
    Strong's number as its other names. (A term's note is for translators,
    not a definition, so the description is term_definition's sentence.)"""
    data = {"@context": "https://schema.org", "@type": "DefinedTerm", "name": sense,
            "alternateName": term["lemma"], "termCode": term_strong(term),
            "url": SITE_URL + url(lang, term_path(term)), "inLanguage": lang,
            "inDefinedTermSet": {"@type": "DefinedTermSet", "name": t(lang, "terms.title"),
                                 "url": SITE_URL + url(lang, "/terms/")}}
    data["description"] = description
    return ld_script(data)


def term_book_page(term, book, lang="en"):
    """Every sentence in one book that uses a key term with many uses."""
    us = term_books(term)[book]
    name = book_name(book, lang)
    sense, sense_lang = term_sense(term, lang)
    eyebrow = (f'<a href="{url(lang, "/terms/")}">{t(lang, "terms.title")}</a> &middot; '
               f'<a href="{url(lang, term_path(term))}"{lang_attr(sense_lang, lang)}>{html.escape(sense)}</a>')
    note = f'<p class="fine">{t(lang, "notes_in_english")}</p>' if lang != "en" else ""
    body = f"""{term_head(term, lang, (name, ""), eyebrow)}
<section class="term-section" aria-labelledby="uses-h">
{term_book_chips(term, lang, book)}
<h2 id="uses-h">{t(lang, "terms.uses")} <span class="term-count">{tn(lang, "terms.count", sum(len(u.tokens) for u in us))}</span></h2>
<p class="fine">{t(lang, "terms.uses_dek")}</p>
{note}
<ol class="term-uses">{"".join(term_use_html(term, u, lang) for u in us)}</ol>
</section>
"""
    return page(lang, f'{sense} · {name} · {t(lang, "terms.title")}', body,
                path=term_path(term, book), current="/about/",
                description=t(lang, "meta.term_book_description", sense=sense,
                              lemma=term["lemma"], book=name))


ARTICLES = ROOT / "articles"
_ORIGINAL = re.compile(r"\{\{(GREEK|HEBREW):([A-Z0-9]+)\.(\d+)\.(\d+):(\d+)(?:-(\d+))?\}\}")
_LEMMA = re.compile(r"\{\{LEMMA:([A-Z0-9]+)\.(\d+)\.(\d+):(\d+)(?:\.(\d+))?\}\}")
_OWB = re.compile(r"\{\{OWB:([A-Z0-9.]+\.s\d+):([LBR])\}\}")

# How articles show each source language: the placeholder that quotes it,
# the class and attributes of its spans, and how the data's words join.
# Greek "after" holds punctuation that may lack its space; Hebrew "after"
# is the exact join between parts of a word and between words (maqaf).
ORIGINAL = {
    "grc": {"tag": "GREEK", "name": "greek", "attrs": 'lang="grc"',
            "join": lambda ws: " ".join([w["text"] + w["after"].rstrip() for w in ws[:-1]] + [ws[-1]["text"]])},
    "hbo": {"tag": "HEBREW", "name": "hebrew", "attrs": 'lang="hbo" dir="rtl"',
            "join": lambda ws: "".join(w["text"] + w["after"] for w in ws[:-1]) + ws[-1]["text"]},
}


def _verse_words(book, chapter, verse):
    """The MACULA words of one verse, from the committed extract: data/grc/
    for the New Testament, data/hbo/ for the Old. A Hebrew word can be
    several entries (prefixes, the word, suffixes) sharing one position."""
    verses = _chapter_words(book, chapter)
    vid = f"{book}.{chapter}.{verse}"
    if vid not in verses:
        raise SystemExit(f"{vid} is not in {words_path(book, chapter).name}; add it with scripts/extract_tokens.py")
    return verses[vid]


def _original_span(book, text):
    spec = ORIGINAL[source_language(book)]
    return f'<span class="{spec["name"]}" {spec["attrs"]}>{html.escape(text)}</span>'


def _original(m):
    """{{GREEK:JHN.1.1:14-17}}: words 14 to 17 of John 1:1 as the data has
    them; {{HEBREW:GEN.1.1:1-3}} the same for the Old Testament. The last
    word's punctuation (a Hebrew verse's sof pasuq) is left off."""
    tag, book, chapter, verse, a = m[1], m[2], int(m[3]), int(m[4]), int(m[5])
    b = int(m[6] or a)
    want = ORIGINAL[source_language(book)]["tag"]
    if tag != want:
        raise SystemExit(f"{m[0]}: {book} is quoted with {{{{{want}:..}}}}")
    words = [w for w in _verse_words(book, chapter, verse) if a <= w["position"] <= b]
    if not words:
        raise SystemExit(f"{m[0]}: no such words")
    return _original_span(book, ORIGINAL[source_language(book)]["join"](words))


def _lemma(m):
    """{{LEMMA:JHN.1.14:17}}: the dictionary form of word 17 of John 1:14.
    A Hebrew word made of several parts names the part:
    {{LEMMA:GEN.1.1:1.2}} is the second part of word 1 of Genesis 1:1."""
    book = m[1]
    parts = [w for w in _verse_words(book, int(m[2]), int(m[3])) if w["position"] == int(m[4])]
    chosen = parts[int(m[5]) - 1:int(m[5])] if m[5] else parts
    if len(chosen) != 1:
        found = ", ".join(f"{m[4]}.{i}" for i in range(1, len(parts) + 1))
        raise SystemExit(f"{m[0]}: word {m[4]} has {len(parts)} parts; name one ({found})")
    return _original_span(book, chosen[0]["lemma"])


def reader_ref(verse_id):
    """The Ref the site shows for one of our verse ids (the first, where it
    is two NIV verses): owb/versification.py reader_ids."""
    return refs.parse(versification.reader_ids(verse_id)[0])


def record_by_id(record_id):
    """The record with this id (as content/ numbers it), as the site loads it, or None."""
    ref = reader_ref(record_id.rsplit(".s", 1)[0])
    return next((r for r in chapter_records(ref.book, ref.chapter) if r["id"] == record_id), None)


def _owb(m, lang="en"):
    """{{OWB:JHN.1.1.s1:B}}: our translation of a sentence in lang (English
    if it is not in lang yet), with default settings."""
    record_id, level = m[1], m[2]
    record = record_by_id(record_id)
    if record is None:
        raise SystemExit(f"no record {record_id} in content/")
    return html.escape(plain(record["renderings"][text_lang(record, lang)][level]))


def smart_quotes(s):
    """Curly quotes and apostrophes for straight ones in plain text."""
    s = re.sub(r'(^|[\s(\[\u2014-])"', "\\1\u201c", s)
    s = s.replace('"', "\u201d")
    s = re.sub(r"(^|[\s(\[\u2014-])'", "\\1\u2018", s)
    return s.replace("'", "\u2019")


def curl(s, lang):
    """smart_quotes, in the marks lang prints: German texts are stored with
    straight quotes like the others and shown with low-high ones. Dutch
    starts words with an apostrophe (\u2019s avonds, \u2019t), which
    smart_quotes would take for an opening single quote."""
    s = smart_quotes(s)
    if lang == "nl":
        return _DUTCH_ELISION.sub("\u2019", s)
    return german_quotes(s) if lang == "de" else s


# The Dutch words that start with an apostrophe: 's (des), 't (het), 'k (ik),
# 'n (een), 'r (er), 'm (hem).
_DUTCH_ELISION = re.compile("\u2018(?=[stknrm]\\b)")


def german_quotes(text):
    """English curly quotes as German ones, one character for one, so ranges
    into the text (links, red letters) still hold: \u201c...\u201d is
    \u201e...\u201c and \u2018...\u2019 is \u201a...\u2018. A \u2019 that closes
    no single quote, or stands between letters, is an apostrophe and stays
    (geht\u2019s, Jesus\u2019 Wort), as in inner_quotes."""
    out, open_ = [], []
    for i, ch in enumerate(text):
        if ch == "\u201c":
            open_.append(ch)
            out.append("\u201e")
        elif ch == "\u201d":
            if open_ and open_[-1] == "\u201c":
                open_.pop()
            out.append("\u201c")
        elif ch == "\u2018":
            open_.append(ch)
            out.append("\u201a")
        elif ch == "\u2019" and open_ and open_[-1] == "\u2018" and not (
                text[i - 1:i].isalpha() and text[i + 1:i + 2].isalpha()):
            open_.pop()
            out.append("\u2018")
        else:
            out.append(ch)
    return "".join(out)


@functools.lru_cache(maxsize=None)
def translated_verses():
    """Every verse id with a record, so article links only go to verses the
    reader has."""
    return frozenset(v for r in all_records() for v in r["refs"])


def verse_link(book, chapter, verse, lang="en"):
    """The reader URL for a verse, or None when it is not translated yet."""
    if f"{book}.{chapter}.{verse}" not in translated_verses():
        return None
    return f"{url(lang, chapter_url(book, chapter))}#v{verse}"


def verse_name(book, chapter, verse, lang="en"):
    return f"{chapter_book(book, lang)} {chapter}:{verse}"


def _quote_figure(body, inner, lang, text_language):
    """A blockquote that is just one {{GREEK:..}}, {{HEBREW:..}} or {{OWB:..}} placeholder
    becomes a figure captioned with its source, linked to the reader. The
    caption is in the article's language; the link goes to the reader in
    the page's."""
    m = _ORIGINAL.fullmatch(body)
    if m:
        book, chapter, verse = reader_ref(f"{m[2]}.{m[3]}.{m[4]}")
        spec = ORIGINAL[source_language(book)]
        kind, attrs = f'{spec["name"]}-quote', f' {spec["attrs"]}'
        source = t(text_language, f'article.{spec["name"]}_source')
    else:
        m = _OWB.fullmatch(body)
        if not m:
            return f"<blockquote><p>{inner}</p></blockquote>"
        ref = reader_ref(m[1].rsplit(".s", 1)[0])
        book, chapter, verse = ref.book, ref.chapter, ref.verse
        source = t(text_language, "article.owb_source", level=catalog(text_language)["levels"][m[2]])
        kind, attrs = "owb-quote", ""
    link = verse_link(book, chapter, verse, lang)
    more = f' <a href="{link}">{t(text_language, "article.read_with_reasoning")}</a>' if link else ""
    return (f'<figure class="quote {kind}"><blockquote{attrs}><p>{inner}</p></blockquote>'
            f"<figcaption>{verse_name(book, chapter, verse, text_language)} &middot; {source}{more}</figcaption></figure>")


def _slug(text, taken):
    base = re.sub(r"[^a-z0-9]+", "-", re.sub(r"<[^>]+>", "", text).lower()).strip("-") or "section"
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    taken.add(slug)
    return slug


# A reference in an article's prose ("John 3:16", "Romans 8:38-39") links to
# the verse in its chapter, and the page carries the text of what it cites
# (article_verses), which site.js shows in a popover at the reader's level.
# Articles number verses as English Bibles do, as the reader does; one with
# a numbering word near it ("Malachi 3:19 in the Hebrew") is left alone.
ARTICLE_REF_MAX_VERSES = 4


def link_article_refs(s, lang, text_language, cited):
    """s (an article's inline HTML) with each reference to a verse linked:
    class "vref", data-v its first verse and data-n how many it shows.
    cited gathers {verse id: None} for the page's verse data. Text inside
    links and tags is left alone."""
    pattern, names = _note_ref_pattern(text_language)
    have = chapter_set()

    def link(m):
        if not m[1] or numbering_word(m.string, m.start(), m.end()):
            return m[0]
        book, chapter, first = names[m[1]], int(m[2]), int(m[3])
        if (book, chapter) not in have:
            return m[0]
        last = int(m[5]) if m[5] and int(m[5]) > first else first
        n = min(last - first + 1, ARTICLE_REF_MAX_VERSES)
        for v in range(first, first + n):
            cited[f"{book}.{chapter}.{v}"] = None
        href = url(lang, chapter_url(book, chapter)) + f"#v{first}"
        return f'<a class="vref" href="{href}" data-v="{book}.{chapter}.{first}" data-n="{n}">{m[0]}</a>'

    parts = re.split(r"(<a\b.*?</a>|<[^>]+>)", s, flags=re.S)
    return "".join(p if i % 2 else pattern.sub(link, p) for i, p in enumerate(parts))


def article_verses(cited, lang):
    """{verse id: {level: text}} in lang for the verses an article cites
    (link_article_refs), for its popovers; those not translated yet left out."""
    return {vid: levels for vid in cited if (levels := verse_levels(vid, lang))}


# Word characters other than CJK ideographs, kana and hangul, for use inside a
# character class: emphasis does not open or close beside one of these.
_EM_WORD = r"A-Za-z0-9_\u00aa-\u2fff\ua000-\uabff\ud7b0-\uffff"


def _article_table(lines, inline):
    """A Markdown table (a | header row |, a |---| row, then body rows; no
    escaped pipes). The first cell of a row is its heading. It scrolls
    sideways on a narrow screen, so the wrapper takes keyboard focus."""
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 3 or any(not re.fullmatch(r":?-+:?", c) for c in rows[1]) or len({len(r) for r in rows}) != 1:
        raise SystemExit(f"article table is malformed: {lines[0]}")
    head = "".join(f'<th scope="col">{inline(c)}</th>' for c in rows[0])
    body = "".join(f'<tr><th scope="row">{inline(r[0])}</th>' + "".join(f"<td>{inline(c)}</td>" for c in r[1:]) + "</tr>"
                   for r in rows[2:])
    label = html.escape(", ".join(rows[0]))
    return (f'<div class="table-scroll article-table" role="group" aria-label="{label}" tabindex="0"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def article_html(text, toc=None, lang="en", text_language="en", cited=None):
    """Markdown for articles: ## and ### headings, paragraphs, - lists,
    | tables |, > quotes, **bold**, *italic*, [links](url), and placeholders that pull
    Greek and Hebrew words ({{GREEK:..}}, {{HEBREW:..}}, {{LEMMA:..}}) and our own translation
    ({{OWB:..}}) from the data, so none of it is typed by hand. The text is
    in text_language, on a page in lang: links to the site go to its pages
    in lang. Given cited (a dict), references to verses in the prose are
    linked (link_article_refs) and gathered in it."""
    fills = []

    def hold(html_text):
        fills.append(html_text)
        return f"\x00{len(fills) - 1}\x00"

    def href(target):
        # An article not written in lang yet is linked in English.
        m = re.fullmatch(r"/articles/([\w-]+)/", target)
        if m and lang != "en" and not (ARTICLES / lang / f"{m[1]}.md").is_file():
            return target
        return url(lang, target) if target.startswith("/") else target

    def inline(s, refs_too=True):
        s = _ORIGINAL.sub(lambda m: hold(_original(m)), s)
        s = _LEMMA.sub(lambda m: hold(_lemma(m)), s)
        s = _OWB.sub(lambda m: hold(_owb(m, text_language)), s)
        s = re.sub(r"\]\(([^)\s]+)\)", lambda m: "](" + hold(html.escape(href(m[1]))) + ")", s)
        s = html.escape(smart_quotes(s), quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        # Emphasis may touch a Chinese, Japanese or Korean character, which has
        # no space beside it; beside any other letter or digit an asterisk is
        # left alone (2*3*4).
        s = re.sub(rf"(?<![*{_EM_WORD}])\*(?!\s)(.+?)(?<!\s)\*(?![*{_EM_WORD}])", r"<em>\1</em>", s)
        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
                   lambda m: f'<a href="{m[2]}">{m[1]}</a>', s)
        if cited is not None and refs_too:
            s = link_article_refs(s, lang, text_language, cited)
        return re.sub("\x00(\\d+)\x00", lambda m: fills[int(m[1])], s)

    taken = set()
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.rstrip() for line in block.splitlines()]
        if lines[0].startswith("#"):
            level = len(lines[0]) - len(lines[0].lstrip("#"))
            heading = inline(lines[0].lstrip("#").strip(), refs_too=False)
            if level == 2:
                slug = _slug(heading, taken)
                if toc is not None:
                    toc.append((slug, heading))
                out.append(f'<h2 id="{slug}">{heading}</h2>')
            else:
                out.append(f"<h{level}>{heading}</h{level}>")
        elif lines[0].startswith("- "):
            items, cur = [], []
            for line in lines:
                if line.startswith("- ") and cur:
                    items.append(" ".join(cur))
                    cur = []
                cur.append(line[2:] if line.startswith("- ") else line.strip())
            items.append(" ".join(cur))
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
        elif lines[0].startswith("|"):
            out.append(_article_table(lines, inline))
        elif lines[0].startswith(">"):
            body = " ".join(line.lstrip(">").strip() for line in lines)
            out.append(_quote_figure(body, inline(body), lang, text_language))
        else:
            out.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(out)


# Article sections, in the order the articles page shows them. Their names
# in each language are in i18n/ (sections).
SECTIONS = {"method": "How it is made", "passage": "Reading the text", "history": "How we got the Bible",
            "translation": "The Bible in translation", "compare": "Comparing translations"}


def article_passages(body):
    """The verses an article quotes, from its placeholders, as
    [(book, chapter, [verses])] in canonical order."""
    found = set()
    # The tags name verses as content/ numbers them; the site's are reader numbering.
    for m in _ORIGINAL.finditer(body):
        found.add(tuple(reader_ref(f"{m[2]}.{m[3]}.{m[4]}")))
    for m in _LEMMA.finditer(body):
        found.add(tuple(reader_ref(f"{m[1]}.{m[2]}.{m[3]}")))
    for m in _OWB.finditer(body):
        found.add(tuple(reader_ref(m[1].rsplit(".s", 1)[0])))
    chapters_ = {}
    for book, chapter, verse in sorted(found, key=lambda f: refs.Ref(*f).sort_key()):
        chapters_.setdefault((book, chapter), []).append(verse)
    return [(b, c, vs) for (b, c), vs in chapters_.items()]


def passage_label(book, chapter, verses, lang="en"):
    """"John 1:1, 14, 16–18": consecutive verses become ranges."""
    runs = []
    for v in verses:
        if runs and v == runs[-1][1] + 1:
            runs[-1][1] = v
        else:
            runs.append([v, v])
    return f"{chapter_book(book, lang)} {chapter}:" + ", ".join(
        str(a) if a == b else f"{a}–{b}" for a, b in runs)


def _read_article(path):
    """One article file. It starts with a front matter block: title,
    summary, date, order, section (a key of SECTIONS), and optionally
    nav_title, a shorter title for the header menu, and part (a key of
    PARTS), the part of a series it belongs to."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise SystemExit(f"{path.name}: missing the --- front matter block")
    meta = {}
    for line in m[1].splitlines():
        if line.strip():
            key, value = line.split(": ", 1)
            # A value may be JSON-quoted when it contains quotation marks.
            meta[key] = json.loads(value) if value.startswith('"') else value
    for key in ("title", "summary", "date", "order", "section"):
        if key not in meta:
            raise SystemExit(f"{path.name}: front matter needs {key!r}")
    if meta["section"] not in SECTIONS:
        raise SystemExit(f"{path.name}: section must be one of {', '.join(SECTIONS)}")
    if "part" in meta and meta["part"] not in PARTS:
        raise SystemExit(f"{path.name}: part must be one of {', '.join(PARTS)}")
    meta["title"], meta["summary"] = smart_quotes(meta["title"]), smart_quotes(meta["summary"])
    if "nav_title" in meta:
        meta["nav_title"] = smart_quotes(meta["nav_title"])
    words = len(re.findall(r"\w+", re.sub(r"\{\{[^}]*\}\}", "", m[2])))
    return {**meta, "slug": path.stem, "body": m[2], "order": int(meta["order"]),
            "minutes": max(1, round(words / 220)), "passages": article_passages(m[2])}


def load_articles(lang="en"):
    """The articles written in lang, newest first, then by their order
    number. An English article is articles/<slug>.md and its translation
    articles/<lang>/<slug>.md; a language shows only its own articles, never
    the English of one not translated yet. A new list each call, of the
    same article dicts (read once a build): every page's footer asks for
    them, and reading the 100 or more files again took about 0.05 s a page."""
    return list(_articles_in(lang))


@functools.lru_cache(maxsize=None)
def _articles_in(lang):
    folder = ARTICLES if lang == "en" else ARTICLES / lang
    articles = [{**_read_article(path), "lang": lang}
                for path in sorted(folder.glob("*.md")) if (ARTICLES / path.name).is_file()]
    return tuple(sorted(articles, key=lambda a: (a["date"], -a["order"]), reverse=True))


def article_languages(article):
    """The languages an article is written in, English first."""
    return tuple(code for code in LANGUAGES
                 if (ARTICLES if code == "en" else ARTICLES / code).joinpath(f"{article['slug']}.md").is_file())


def article_url(article):
    return f"/articles/{article['slug']}/"


def article_source(article, lang):
    """An article's file in lang, relative to the repository."""
    path = (ARTICLES if lang == "en" else ARTICLES / lang) / f"{article['slug']}.md"
    return path.relative_to(ROOT).as_posix()


def _date(iso, lang="en"):
    import datetime
    day = datetime.date.fromisoformat(iso)
    return t(lang, "date", d=day.day, month=catalog(lang)["months"][day.month - 1], y=day.year)


def display(text):
    """Escaped text for the page, with a verse range's dash ("4:6–7") kept
    on one line. Only the visible HTML gets the word joiners; titles and
    link previews keep the plain text."""
    return re.sub(r"(\d)\u2013(\d)", "\\1\u2060\u2013\u2060\\2", html.escape(text))


# Sections that are series, read in order: their articles are numbered parts.
SERIES = ("history", "translation")


@functools.lru_cache(maxsize=None)
def series_numbers():
    """Each series article's part number and its series' length, from the
    English articles, so a part keeps its number in every language:
    {slug: (n, total)}."""
    numbers = {}
    english = sorted(load_articles("en"), key=lambda a: a["order"])
    for key in SERIES:
        parts = [a["slug"] for a in english if a["section"] == key]
        numbers.update({slug: (n, len(parts)) for n, slug in enumerate(parts, 1)})
    return numbers


def article_meta(a, lang="en"):
    """"6 min read · John 1:1, 14": what a card or byline says about length
    and which verses an article reads; for a part of a series, "7 min read ·
    Part 4 of 20"."""
    parts = [html.escape(t(lang, "article.min_read", n=a["minutes"]))]
    if a["slug"] in series_numbers():
        n, total = series_numbers()[a["slug"]]
        parts.append(html.escape(t(lang, "article.part", n=n, total=total)))
    parts += [html.escape(passage_label(*p, lang)) for p in a["passages"]]
    return " &middot; ".join(parts)


def article_card(a, lang="en"):
    """An article's card on the home page and under "Keep reading"."""
    return (f'<li><a class="a-card" href="{url(lang, article_url(a))}">'
            f'<span class="a-section">{catalog(lang)["sections"][a["section"]]}</span>'
            f'<span class="a-title">{display(a["title"])}</span>'
            f'<span class="a-summary">{display(a["summary"])}</span>'
            f'<span class="a-meta">{article_meta(a, lang)}</span></a></li>')


def article_list(articles, lang="en"):
    return "".join(article_card(a, lang) for a in articles)


def feed_url(lang):
    return url(lang, "/articles/feed.xml")


def articles_feed(articles, lang="en"):
    """An Atom feed of the articles in lang, newest first."""
    def esc(text):
        return html.escape(text, quote=False)
    newest = max(a["date"] for a in articles)
    entries = "".join(
        f"<entry><title>{esc(a['title'])}</title>"
        f'<link href="{html.escape(SITE_URL + url(lang, article_url(a)))}"/>'
        f"<id>{esc(SITE_URL + url(lang, article_url(a)))}</id>"
        f"<updated>{a['date']}T00:00:00Z</updated>"
        f"<summary>{esc(a['summary'])}</summary></entry>\n"
        for a in articles)
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f'<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="{lang}">\n'
            f"<title>{esc(SITE_NAME + ' · ' + t(lang, 'articles.title'))}</title>\n"
            f'<link href="{html.escape(SITE_URL + url(lang, "/articles/"))}"/>\n'
            f'<link rel="self" href="{html.escape(SITE_URL + feed_url(lang))}"/>\n'
            f"<id>{esc(SITE_URL + url(lang, '/articles/'))}</id>\n"
            f"<updated>{newest}T00:00:00Z</updated>\n"
            f"<author><name>{SITE_NAME}</name></author>\n"
            f"{entries}</feed>\n")

# Parts a series can be split into (an article's "part" front matter).
PARTS = ("ot", "nt", "today")


def _duration(minutes, lang="en"):
    """"45 min" or "2 h 20 min"."""
    h, m = divmod(minutes, 60)
    return t(lang, "articles.hours", h=h, m=m) if h else t(lang, "articles.minutes", m=m)


# How many articles of each section the articles page shows before "Show all".
ARTICLES_SHOWN = 4


def index_row(a, lang="en", number=None, minutes=True, cls=""):
    """An article's row on the articles page. The title is the link and
    covers the row; the verses it reads are links of their own."""
    refs = []
    for b, c, vs in a["passages"]:
        label = html.escape(passage_label(b, c, vs, lang))
        href = next(filter(None, (verse_link(b, c, v, lang) for v in vs)), None)
        refs.append(f'<a class="a-ref" href="{href}">{label}</a>' if href else f'<span class="a-ref">{label}</span>')
    meta = html.escape(t(lang, "article.min_read", n=a["minutes"])) if minutes else ""
    num = f'<span class="a-num" aria-hidden="true">{number}</span>' if number else ""
    return (f'<li class="a-item{" numbered" if number else ""}{cls}">{num}<div class="a-body">'
            + (f'<p class="a-refs">{"".join(refs)}</p>' if refs else "")
            + f'<a class="a-title" href="{url(lang, article_url(a))}">{display(a["title"])}</a>'
            f'<span class="a-summary">{display(a["summary"])}</span>'
            + (f'<span class="a-meta">{meta}</span>' if meta else "") + '</div></li>')


def _section(key, items, lang="en"):
    """A section of the articles page: its heading with how many articles
    and how long they take, then a row for each. When most of a section's
    articles take the same time, a row says its time only if it differs."""
    names = catalog(lang)["section_questions"]
    times = [a["minutes"] for a in items]
    common = max(set(times), key=times.count)
    usual = times.count(common) >= .75 * len(times) and len(times) > 2
    sub = t(lang, "articles.count_time", n=len(items), time=_duration(sum(times), lang))
    numbers = {id(a): i for i, a in enumerate(items, 1)}
    folded = len(items) > ARTICLES_SHOWN + 1

    def rows(part_items):
        return "".join(index_row(a, lang, number=numbers[id(a)] if key in SERIES else None,
                                 minutes=not usual or a["minutes"] != common,
                                 cls=" a-later" if folded and numbers[id(a)] > ARTICLES_SHOWN else "")
                       for a in part_items)
    # web/site.js opens the rest (the section's link does too).
    more = (f'<button type="button" class="more-btn a-unfold" aria-controls="{key}">'
            f'{html.escape(catalog(lang)["reader.ui"]["uses_all"].replace("{n}", str(len(items))))}</button>' if folded else "")
    fold = " folded" if folded else ""
    head = f'<div class="a-group-head"><h2 id="{key}-h">{names[key]}</h2><span>{sub}</span></div>'
    cls = f'a-rows{" series" if key in SERIES else ""}'
    if any("part" in a for a in items):
        # A series in parts: a heading for each, numbers running on.
        parts = catalog(lang)["parts"]
        body = ""
        for part in PARTS:
            group = [a for a in items if a.get("part") == part]
            if group:
                first, last = numbers[id(group[0])], numbers[id(group[-1])]
                span = f"{first}\u2013{last}" if last > first else f"{first}"
                later = " a-later" if folded and first > ARTICLES_SHOWN else ""
                body += (f'<div class="a-part{later}"><h3>{parts[part]} <span>{span}</span></h3>'
                         f'<ol class="{cls}" start="{first}">{rows(group)}</ol></div>')
        return f'<section class="a-group{fold}" id="{key}" data-section="{key}" aria-labelledby="{key}-h">{head}{body}{more}</section>'
    return (f'<section class="a-group{fold}" id="{key}" data-section="{key}" aria-labelledby="{key}-h">{head}'
            f'<ol class="{cls}">{rows(items)}</ol>{more}</section>')


def articles_page(articles, lang="en"):
    """The articles in lang, or a note that none is translated yet: the
    first article with the next few to read, then every other article under
    its section. web/site.js turns the section links into filters and shows
    a search box."""
    by_order = sorted(articles, key=lambda a: a["order"])
    head_extra = ""
    if by_order:
        featured, rest = by_order[0], by_order[1:]
        names = catalog(lang)["sections"]
        # The featured article opens the page, so its section starts after it.
        groups = [(key, [a for a in rest if a["section"] == key]) for key in SECTIONS]
        groups = [(key, items) for key, items in groups if items]
        # Links to each section, with how many articles it has; with
        # JavaScript they filter the list, and a search box narrows it.
        chips = [f'<li><a href="#" data-filter="all">{t(lang, "articles.all")} <span>{len(rest)}</span></a></li>']
        chips += [f'<li><a href="#{key}" data-filter="{key}">{names[key]} <span>{len(items)}</span></a></li>'
                  for key, items in groups]
        tools = (f'<div class="a-tools">'
                 f'<nav class="a-jump" aria-label="{t(lang, "articles.sections")}"><ul>{"".join(chips)}</ul></nav>'
                 f'<label class="a-search" hidden><span class="sr-only">{t(lang, "articles.search")}</span>'
                 f'{icon(ICONS["search"], 16)}'
                 f'<input type="search" id="a-search" placeholder="{html.escape(t(lang, "articles.search_placeholder"))}" autocomplete="off"></label>'
                 f'</div>')
        # The first article, with the next few of its section to read after it.
        after = [a for a in rest if a["section"] == featured["section"]][:3]
        path = "".join(f'<li><a href="{url(lang, article_url(a))}">{display(a.get("nav_title", a["title"]))}</a></li>'
                       for a in after)
        start = (f'<div class="a-start" id="a-start"><a class="a-card featured" href="{url(lang, article_url(featured))}">'
                 f'<span class="a-section">{t(lang, "articles.start_here")}</span>'
                 f'<span class="a-title">{display(featured["title"])}</span>'
                 f'<span class="a-summary">{display(featured["summary"])}</span>'
                 f'<span class="a-meta">{article_meta(featured, lang)}</span></a>'
                 + (f'<nav class="a-path" aria-labelledby="a-path-h"><h2 id="a-path-h">{t(lang, "articles.then_read")}</h2>'
                    f'<ol>{path}</ol></nav>' if after else "")
                 + '</div>')
        sections = "".join(_section(key, items, lang) for key, items in groups)
        feed = (f'<p class="a-feed"><a href="{feed_url(lang)}">{icon(ICONS["feed"], 16)}'
                f'{t(lang, "articles.feed")}</a></p>')
        listing = (f'{start}\n<div class="a-index" id="a-index">{tools}\n'
                   f'<p class="notice" id="a-none" role="status" hidden>{t(lang, "articles.no_match")}</p>\n'
                   f'{sections}</div>\n{feed}')
        head_extra = (f'\n<link rel="alternate" type="application/atom+xml" '
                      f'title="{html.escape(SITE_NAME + " · " + t(lang, "articles.title"))}" href="{feed_url(lang)}">')
    else:
        listing = f'<p class="notice">{t(lang, "articles.none")}</p>'
    body = f"""
<header class="page-head compact">
<p class="eyebrow">{t(lang, "articles.title")}</p>
<h1>{t(lang, "articles.heading")}</h1>
<p class="dek">{t(lang, "articles.dek")}</p>
</header>
{listing}
"""
    return page(lang, t(lang, "articles.title"), body, path="/articles/", current="/articles/",
                description=t(lang, "meta.articles_description"), head=head_extra)


def series_nav(article, articles, lang="en"):
    """For a part of a series: its number, and the parts before and after it
    that are written in lang."""
    if article["slug"] not in series_numbers():
        return ""
    n, total = series_numbers()[article["slug"]]
    parts = sorted((a for a in articles if a["slug"] in series_numbers() and a["section"] == article["section"]),
                   key=lambda a: a["order"])
    i = parts.index(article)

    def turn(a, cls, key):
        if a is None:
            return ""
        m = series_numbers()[a["slug"]][0]
        return (f'<a class="s-turn {cls}" href="{url(lang, article_url(a))}">'
                f'<span class="s-dir">{t(lang, "article." + key)} &middot; {t(lang, "article.part_short", n=m)}</span>'
                f'<span class="s-title">{display(a["title"])}</span></a>')
    before = parts[i - 1] if i > 0 else None
    after = parts[i + 1] if i + 1 < len(parts) else None
    section = catalog(lang)["sections"][article["section"]]
    return (f'<nav class="series" aria-labelledby="series-h">'
            f'<div class="series-head"><h2 id="series-h">{section} &middot; {t(lang, "article.part", n=n, total=total)}</h2>'
            f'<a href="{url(lang, "/articles/")}#{article["section"]}">{t(lang, "article.series_all", n=total)}</a></div>'
            f'{meter(n, total)}'
            f'<div class="s-turns">{turn(before, "prev", "previous")}{turn(after, "next", "next")}</div></nav>')


def article_page(article, articles, lang="en"):
    """An article on a page in its own language, lang."""
    toc, cited = [], {}
    content = link_entities(article_html(article["body"], toc, lang, lang, cited), lang)
    verses = article_verses(cited, lang)
    verse_data = (f'<script type="application/json" id="owb-verses">'
                  f'{json.dumps({"verses": verses, "read": t(lang, "article.read_verse")}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")}'
                  f'</script>' if verses else "")
    same = [a for a in articles if a is not article and a["section"] == article["section"]]
    other = [a for a in articles if a is not article and a["section"] != article["section"]]
    more = sorted(same, key=lambda a: a["order"])[:2] + sorted(other, key=lambda a: a["order"])[:1]
    contents = "".join(f'<li><a href="#{slug}">{label}</a></li>' for slug, label in toc)
    links = [(passage_label(b, c, vs, lang), next(filter(None, (verse_link(b, c, v, lang) for v in vs)), None))
             for b, c, vs in article["passages"]]
    read = "".join(f'<a class="chip" href="{href}">{html.escape(label)}&nbsp;{forward(lang)}</a>'
                   for label, href in links if href)
    passage = (f'<aside class="read-card"><h2>{t(lang, "article.read_passage")}</h2>'
               f'<p>{t(lang, "article.read_passage_text")}</p><p>{read}</p></aside>'
               if read else "")
    section = catalog(lang)["sections"][article["section"]]
    part = ""
    if article["slug"] in series_numbers():
        n, total = series_numbers()[article["slug"]]
        part = " &middot; " + t(lang, "article.part", n=n, total=total)
    body = f"""
<div class="article-layout">
<article class="article">
<header class="article-head">
<p class="eyebrow"><a href="{url(lang, "/articles/")}#{article["section"]}">{section}</a>{part}</p>
<h1>{display(article["title"])}</h1>
<p class="dek">{display(article["summary"])}</p>
<p class="byline">{mark_use()}<span>Open Word Bible &middot; {_date(article["date"], lang)} &middot; {t(lang, "article.min_read", n=article["minutes"])}</span></p>
</header>
<div class="article-body">
{content}
</div>
{passage}
{series_nav(article, articles, lang)}
</article>
{f'<nav class="toc" aria-labelledby="toc-h"><h2 id="toc-h">{t(lang, "article.on_this_page")}</h2><ol>{contents}</ol></nav>' if len(toc) > 1 else ""}
</div>
<section class="more" aria-labelledby="more-h"><h2 id="more-h">{t(lang, "article.keep_reading")}</h2>
{f'<ul class="a-grid">{article_list(more, lang)}</ul>' if more else ""}
<p><a href="{url(lang, "/articles/")}">{t(lang, "article.all")}</a></p></section>
{article_ld(article, lang)}
{verse_data}
"""
    return page(lang, article["title"], body, path=article_url(article), current="/articles/",
                head=markdown_alternate(article_url(article), lang), card=og_card_article(article),
                card_alt=t(lang, "meta.article_card_alt", section=section,
                           title=article["title"], summary=article["summary"]),
                description=article["summary"],
                translated=article_languages(article), og=article_og(article, lang))


def article_og(article, lang):
    """An article's own link-preview tags: that it is an article, and when it
    was published and last changed."""
    tags = [("og:type", "article"), ("article:published_time", article["date"])]
    modified = last_modified((article_source(article, lang),))
    if modified:
        tags.append(("article:modified_time", modified))
    return tags


def article_ld(article, lang):
    """schema.org data for an article. Its author is the project: every
    article is drafted with AI help, as the articles page says, so it names
    no person."""
    data = {"@context": "https://schema.org", "@type": "Article",
            "headline": article["title"], "description": article["summary"],
            "url": SITE_URL + url(lang, article_url(article)), "inLanguage": lang,
            "abstract": article["summary"],
            "datePublished": article["date"], "author": ORGANIZATION, "publisher": ORGANIZATION,
            # Drafted with AI help, as every article is, and not yet
            # reviewed by a named person.
            "creativeWorkStatus": "Draft",
            "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE_URL + url(lang, "/")}}
    modified = last_modified((article_source(article, lang),))
    if modified:
        data["dateModified"] = modified
    if lang != "en":
        data["translationOfWork"] = {"@type": "Article", "url": SITE_URL + article_url(article), "inLanguage": "en"}
    card = og_card_article(article)
    if (OG / f"{card}.jpg").is_file():
        data["image"] = f"{SITE_URL}/og/{card}.jpg"
    return ld_script(data)


@functools.lru_cache(maxsize=None)
def chapter_articles(lang):
    """The articles in lang that read each chapter: {(book, chapter): [article]},
    in the articles' order."""
    found = {}
    for a in sorted(load_articles(lang), key=lambda a: a["order"]):
        # article_passages gives each chapter once.
        for b, c, _ in a["passages"]:
            found.setdefault((b, c), []).append(a)
    return found


LOGIA_COVERAGE = ROOT / "data" / "logia_coverage.json"
LOGIA_URL = "https://logia.faith"


@functools.lru_cache(maxsize=1)
def logia_coverage():
    """Logia's commentary by chapter ({"JHN.3": {"voices": 12, "verses":
    {"16": 12}}}: how many works comment on the chapter and on each verse
    with a page there), a snapshot of logia.faith/coverage.json (scripts/fetch_logia.py)."""
    if not LOGIA_COVERAGE.exists():
        return {}
    return json.loads(LOGIA_COVERAGE.read_text(encoding="utf-8"))["chapters"]


def logia_chapter_html(book, chapter, lang="en"):
    """Under a chapter: what the church has said about it on Logia, the
    commentary site built on this translation, with its most-discussed verses."""
    here = logia_coverage().get(f"{book}.{chapter}")
    if not here:
        return ""
    esc = html.escape
    name = f"{chapter_book(book, lang)} {chapter}"
    top = sorted(here["verses"].items(), key=lambda kv: (-kv[1], int(kv[0])))[:5]
    most = " ".join(f'<a href="{LOGIA_URL}{chapter_url(book, chapter)}{v}/">{esc(verse_ref_name(f"{book}.{chapter}.{v}", lang))}</a>'
                    for v, _n in sorted(top, key=lambda kv: int(kv[0])))
    english = ' hreflang="en"' if lang != "en" else ""
    return (f'<aside class="chapter-logia" aria-labelledby="ch-logia-h"><h2 id="ch-logia-h">{t(lang, "reader.logia")}</h2>'
            f'<p><a href="{LOGIA_URL}{chapter_url(book, chapter)}"{english}>{esc(t(lang, "reader.logia_chapter", n=here["voices"], title=name))}</a>. '
            f'{t(lang, "reader.logia_note")}</p>'
            + (f'<p>{t(lang, "reader.logia_most")} {most}</p>' if len(top) > 1 else "") + "</aside>")


def logia_reader(book, chapter, lang="en"):
    """For the reader's verse panel: where Logia's chapter is, the line to
    show ({n} commentators, {ref}) and {verse: commentators} for the verses
    it has a page on; None for a chapter it has nothing on."""
    here = logia_coverage().get(f"{book}.{chapter}")
    if not here:
        return None
    return {"url": LOGIA_URL + chapter_url(book, chapter), "text": t(lang, "reader.logia_verse"),
            "note": t(lang, "reader.logia_note"), "verses": here["verses"]}


def logia_verse_html(vid, lang="en"):
    """On a verse page: the link to what Logia's commentators say on it."""
    book, chapter, verse = vid.split(".")
    voices = logia_coverage().get(f"{book}.{chapter}", {}).get("verses", {}).get(verse)
    if not voices:
        return ""
    english = ' hreflang="en"' if lang != "en" else ""
    return (f'<section class="verse-section"><h2>{t(lang, "reader.logia")}</h2>'
            f'<p><a href="{LOGIA_URL}{chapter_url(book, int(chapter))}{verse}/"{english}>'
            f'{html.escape(t(lang, "reader.logia_verse", n=voices, ref=verse_ref_name(vid, lang)))}</a>. '
            f'{t(lang, "reader.logia_note")}</p></section>')


def chapter_articles_html(book, chapter, lang="en"):
    """Under a chapter: the articles that read it closely."""
    items = chapter_articles(lang).get((book, chapter))
    if not items:
        return ""
    return (f'<aside class="chapter-articles" aria-labelledby="ch-articles-h">'
            f'<h2 id="ch-articles-h">{t(lang, "reader.articles")}</h2>'
            f'<ul class="a-grid">{article_list(items, lang)}</ul></aside>')


GOOGLE_G = ('<svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">'
            '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 '
            '14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>'
            '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 '
            '5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>'
            '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19'
            'C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
            '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 '
            '2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>')


def _ui_json(lang, key):
    return json.dumps(catalog(lang)[key], ensure_ascii=False).replace("</", "<\\/")


def _password_field(lang, field_id, label, autocomplete):
    """A password input with a Show/Hide button and the rule under it."""
    return f"""<label for="{field_id}">{label}</label>
<div class="pw-field">
<input id="{field_id}" name="password" type="password" minlength="8" autocomplete="{autocomplete}" required aria-describedby="{field_id}-hint">
<button type="button" class="pw-toggle" aria-controls="{field_id}" aria-pressed="false">{t(lang, "login.show")}</button>
</div>
<p class="fine" id="{field_id}-hint">{t(lang, "login.password_hint")}</p>"""


def login_page(lang="en"):
    """Signing in, creating an account and asking for a reset link, one page
    in three modes (?mode=signup, ?mode=reset), as on Ochorus; and where the
    links in sign-in and confirmation emails, and Google, land (#token=,
    #google=). web/account.js runs it. Not in the sitemap, and not indexed."""
    def l(key):
        return t(lang, "login." + key)

    def modes(**text):
        return "".join(f'<span data-for="{m}"{"" if m == "sign-in" else " hidden"}>{v}</span>'
                       for m, v in text.items())

    body = f"""
<section class="auth" id="login" data-mode="sign-in">
<div data-view="form">
<header class="auth-head">
{MARK}
<h1>{modes(**{"sign-in": l("title_sign_in"), "sign-up": l("title_sign_up"), "reset": l("title_reset")})}</h1>
<p class="auth-dek">{l("dek")}</p>
</header>
<form class="auth-card" id="login-form" novalidate>
<div class="google" data-for="sign-in sign-up" hidden>
<button class="button ghost wide google-btn" type="button" id="google">{GOOGLE_G}<span>{l("google")}</span></button>
<p class="or"><span>{l("or")}</span></p>
</div>
<label for="email">{l("email")}</label>
<input id="email" name="email" type="email" autocomplete="email" inputmode="email" placeholder="you@example.com" required aria-describedby="login-error">
<div class="pw" data-for="sign-in">
{_password_field(lang, "password", l("password"), "current-password")}
</div>
<p class="form-error" id="login-error" role="alert"></p>
<button class="button wide" type="submit">{modes(**{"sign-in": l("submit_sign_in"), "sign-up": l("submit_sign_up"), "reset": l("submit_reset")})}</button>
<div class="auth-alt" data-for="sign-in sign-up">
<button class="button ghost wide" type="button" id="magic">{l("magic")}</button>
</div>
<div class="auth-alt" data-for="sign-in">
<button class="button ghost wide" type="button" id="passkey" hidden>{l("passkey")}</button>
</div>
<p class="forgot" data-for="sign-in"><a href="?mode=reset" data-mode-link="reset">{l("forgot")}</a></p>
</form>
<p class="auth-switch" data-for="sign-in">{l("new")} <a href="./" data-mode-link="sign-up">{l("create")}</a></p>
<p class="auth-switch" data-for="sign-up" hidden>{l("have")} <a href="./" data-mode-link="sign-in">{l("sign_in")}</a></p>
<p class="auth-switch" data-for="reset" hidden><a href="./" data-mode-link="sign-in">{l("back")}</a></p>
<p class="fine auth-privacy">{l("privacy")} <a href="{url(lang, "/about/privacy/")}">{t(lang, "nav.privacy")}</a> &middot; <a href="{url(lang, "/about/terms-of-use/")}">{t(lang, "nav.terms_of_use")}</a></p>
</div>

<div class="auth-card auth-message" data-view="sent" hidden>
<p class="badge" aria-hidden="true">&#9993;</p>
<h2 tabindex="-1">{l("check_title")}</h2>
<p id="sent-text"></p>
<p class="fine">{l("resend_prompt")}</p>
<p><button class="button ghost" type="button" id="resend">{l("resend")}</button></p>
<p class="form-note" id="resend-note" role="status"></p>
<p><a href="./" data-mode-link="sign-in">{l("back")}</a></p>
</div>

<div class="auth-card auth-message" data-view="confirm" hidden>
<p class="badge" aria-hidden="true">&#9993;</p>
<h2>{l("confirm_title")}</h2>
<p>{l("confirm_text")}</p>
<p><button class="button wide" type="button" id="finish">{l("finish")}</button></p>
</div>
</section>
<script type="application/json" id="login-text">{_ui_json(lang, "login.ui")}</script>
<script src="{asset("account.js")}" defer></script>
"""
    return page(lang, t(lang, "tools.sign_in"), body, unlisted="/login/")


# Sites that share Open Word Bible accounts (backend/logia/; PARTNER_SITES in
# backend/config/settings.py): code and name. The first is the one the page
# names before web/account.js reads ?site=.
PARTNERS = {"logia": "Logia", "evangelia": "Evangelia"}


def handoff_page(lang="en"):
    """Handing a signed-in reader to a site that shares these accounts
    (/handoff/?site=logia&to=/jhn/1/). A reader not signed in is sent to sign
    in first and comes back here; a signed-in one sees who they are signed in
    as and goes on only when they press Continue. web/account.js runs it,
    naming the site ?site= asks for from `handoff-sites`, and the API makes
    the link back (backend/logia/views.py). Not indexed."""
    def h(key, name):
        return t(lang, "handoff." + key).replace("{site}", name)

    sites = {code: {key: h(key, name) for key in ("title", "dek", "continue", "shares")}
             for code, name in PARTNERS.items()}
    first = next(iter(PARTNERS.values()))
    sites_json = json.dumps(sites, ensure_ascii=False).replace("</", "<\\/")
    body = f"""
<section class="auth" id="handoff">
<div class="auth-card auth-message">
{MARK}
<h1 id="handoff-title">{h("title", first)}</h1>
<p class="auth-dek" id="handoff-dek">{h("dek", first)}</p>
<p id="handoff-who" role="status"></p>
<p class="form-error" id="handoff-error" role="alert"></p>
<p><button class="button wide" type="button" id="handoff-go" disabled>{h("continue", first)}</button></p>
<p class="fine" id="handoff-shares">{h("shares", first)}</p>
<p><button class="button ghost wide" type="button" id="handoff-other">{h("other", first)}</button></p>
<p><a href="{url(lang, "/")}">{h("cancel", first)}</a></p>
</div>
</section>
<script type="application/json" id="handoff-text">{_ui_json(lang, "handoff.ui")}</script>
<script type="application/json" id="handoff-sites">{sites_json}</script>
<script src="{asset("account.js")}" defer></script>
"""
    return page(lang, h("title", first), body, unlisted="/handoff/")


def reset_page(lang="en"):
    """Choosing a password, from the link in a reset email (#token=) or in
    the one that confirms a new account (#new=); web/account.js runs it. Not
    indexed."""
    def r(key):
        return t(lang, "reset." + key)

    def modes(reset, sign_up):
        return f'<span data-for="reset">{reset}</span><span data-for="sign-up" hidden>{sign_up}</span>'

    body = f"""
<section class="auth" id="reset">
<div data-view="form" hidden>
<header class="auth-head">
{MARK}
<h1>{modes(r("title"), t(lang, "login.title_sign_up"))}</h1>
<p class="auth-dek" data-for="reset">{r("dek")}</p>
</header>
<form class="auth-card" id="reset-form" novalidate>
{_password_field(lang, "new-password", r("new_password"), "new-password")}
<p class="form-error" id="reset-error" role="alert"></p>
<button class="button wide" type="submit">{modes(r("submit"), t(lang, "login.submit_sign_up"))}</button>
</form>
</div>
<div class="auth-card auth-message" data-view="done" hidden>
<p class="badge" aria-hidden="true">&#10003;</p>
<h2>{r("done_title")}</h2>
<p>{r("done_text")}</p>
<p><a class="button wide" href="{url(lang, "/")}">{r("continue")}</a></p>
</div>
<div class="auth-card auth-message" data-view="missing" hidden>
<h2>{r("missing_title")}</h2>
<p>{r("missing_text")}</p>
<p><a class="button wide" href="{url(lang, "/login/")}?mode=reset">{r("request")}</a></p>
</div>
</section>
<script type="application/json" id="login-text">{_ui_json(lang, "login.ui")}</script>
<script src="{asset("account.js")}" defer></script>
"""
    return page(lang, r("title"), body, unlisted="/reset-password/")


def account_page(lang="en"):
    """The signed-in account, laid out like Ochorus's settings: who you are,
    your data, and a danger zone (web/account.js). Signed out, it sends you
    to /login/. Not in the sitemap, and not indexed."""
    def a(key):
        return t(lang, "account." + key)

    body = f"""
<section class="account" id="account" aria-live="polite" hidden>
<header class="page-head">
<p class="eyebrow">{a("title")}</p>
<h1>{t(lang, "tools.your_account")}</h1>
<p class="dek">{a("dek")}</p>
</header>

<section class="set-block">
<h2>{a("title")}</h2>
<p class="signed-as">{a("signed_in_as")} <strong id="me-name"></strong></p>
<dl class="account-facts">
<div><dt>{a("fact_email")}</dt><dd id="me-email"></dd></div>
<div><dt>{a("fact_roles")}</dt><dd id="me-roles"></dd></div>
<div><dt>{a("fact_joined")}</dt><dd id="me-joined"></dd></div>
<div><dt>{a("fact_password")}</dt><dd><span id="me-password"></span> <a id="set-password" href="{url(lang, "/login/")}?mode=reset" hidden>{a("set_password")}</a></dd></div>
</dl>
<form class="account-form" id="name-form">
<label for="display-name">{a("display_name")} <span class="fine">{a("display_name_note")}</span></label>
<div class="field-row">
<input id="display-name" name="display_name" maxlength="80" autocomplete="name">
<button class="button ghost" type="submit">{a("save")}</button>
</div>
<p class="form-note" id="name-note" role="status"></p>
</form>
<p class="synced">{a("synced")} <a href="{url(lang, "/saved/")}">{a("synced_link")}</a></p>
<p class="account-links"><a href="{url(lang, "/saved/")}#words">{a("link_words")}</a> &middot;
<a href="{url(lang, MY_PLANS_PATH)}">{a("link_plans")}</a> &middot; <a href="{url(lang, "/groups/")}">{a("link_groups")}</a></p>
<p><button class="button ghost" type="button" id="sign-out">{a("sign_out")}</button></p>
</section>

<section class="set-block" id="email-address">
<h2>{a("address")}</h2>
<p>{a("address_text")}</p>
<form class="account-form" id="email-form">
<label for="new-email">{a("address_new")}</label>
<div class="field-row">
<input id="new-email" name="email" type="email" autocomplete="email" inputmode="email" required>
<button class="button ghost" type="submit">{a("address_send")}</button>
</div>
<p class="form-note" id="email-note" role="status"></p>
</form>
</section>

<section class="set-block" id="email">
<h2>{a("emails")}</h2>
<p>{a("emails_text")}</p>
<form class="account-form email-prefs" id="prefs-form">
<label class="handout-check"><input type="checkbox" name="replies"> {a("emails_replies")}</label>
<label class="handout-check"><input type="checkbox" name="plan_reminders"> {a("emails_plans")}</label>
<label class="prefs-hour">{a("emails_hour")} <select name="reminder_hour"></select></label>
<p class="fine" id="prefs-zone"></p>
<p class="form-note" id="prefs-note" role="status"></p>
</form>
</section>

<section class="set-block" id="credit">
<h2>{a("credit")}</h2>
<p>{a("credit_text")}</p>
<form class="account-form" id="credit-form">
<label class="handout-check"><input type="checkbox" name="credit"> {a("credit_label")}</label>
<p class="form-note" id="credit-note" role="status"></p>
</form>
</section>

<section class="set-block" id="devices">
<h2>{a("devices")}</h2>
<p>{a("devices_text")}</p>
<ul class="account-list" id="device-list"></ul>
<p><button class="button ghost" type="button" id="sign-out-others">{a("devices_others")}</button></p>
<p class="form-note" id="devices-note" role="status"></p>
</section>

<section class="set-block" id="passkeys">
<h2>{a("passkeys")}</h2>
<p>{a("passkeys_text")}</p>
<ul class="account-list" id="passkey-list"></ul>
<p><button class="button ghost" type="button" id="add-passkey" hidden>{a("passkeys_add")}</button></p>
<p class="form-note" id="passkeys-note" role="status"></p>
</section>
<section class="set-block" id="my-messages" hidden data-books="{html.escape(json.dumps({b: chapter_book(b, lang) for b in BOOK_CHAPTERS}, ensure_ascii=False))}">
<h2>{a("messages")}</h2>
<p>{a("messages_text")}</p>
<ul class="my-messages" id="messages-list"></ul>
</section>

<section class="set-block">
<h2>{a("data")}</h2>
<p>{a("data_text")}</p>
<p><button class="button ghost" type="button" id="download">{a("download")}</button></p>
</section>

<section class="set-block danger">
<h2>{a("danger")}</h2>
<div class="danger-row">
<div><h3>{a("clear_title")}</h3><p>{a("clear_text")}</p></div>
<button class="button ghost" type="button" id="clear-device">{a("clear")}</button>
</div>
<div class="danger-row">
<div><h3>{a("delete_title")}</h3><p>{a("delete_text")}</p></div>
<button class="button ghost" type="button" id="delete-account">{a("delete")}</button>
</div>
<p class="form-note" id="danger-note" role="status"></p>
</section>
</section>
<script type="application/json" id="account-text">{_ui_json(lang, "account.ui")}</script>
<script src="{asset("account.js")}" defer></script>
"""
    return page(lang, a("title"), body, unlisted="/account/")


def admin_page():
    """The admin, after Ochorus's: one page whose sections (#coverage,
    #team, ...) the scripts draw from the API (backend/staff/), showing only
    the parts the signed-in account's roles open. web/admin-core.js and
    web/admin.js load with the page; admin.js loads the other sections'
    admin-<module>.js when first opened, from the URLs in data-modules. In
    English only, as Ochorus's admin is. Not in the sitemap, and not
    indexed."""
    lang = "en"
    # Language and book names, so the admin can name what the API gives as
    # codes ("fr", "JHN.3.16") wherever it draws them.
    names = json.dumps({"languages": {c: owb_languages.READING[c]["name"] for c in owb_languages.READING},
                        "books": {c: BOOK_NAMES[c]["en"] for c in refs.BOOK_CODES}},
                       ensure_ascii=False, separators=(",", ":"))
    modules = json.dumps({m: asset(f"admin-{m}.js") for m in ADMIN_MODULES}, separators=(",", ":"))
    body = f"""
<div class="admin" id="admin" data-site="{html.escape(SITE_URL)}" data-github="{html.escape(GITHUB_URL)}" data-names="{html.escape(names)}"
 data-modules="{html.escape(modules)}">
<nav class="admin-rail" id="admin-rail" aria-label="Admin sections" hidden></nav>
<section class="admin-main" id="admin-main">
<header class="page-head compact">
<p class="eyebrow">Admin</p>
<h1>Open Word Bible admin</h1>
<p class="dek" id="admin-status">Loading&hellip;</p>
</header>
<noscript><p class="notice">The admin needs JavaScript.</p></noscript>
</section>
</div>
<script src="{asset("admin-core.js")}" defer></script>
<script src="{asset("admin.js")}" defer></script>
"""
    head = f'\n<link rel="stylesheet" href="{asset("admin.css")}">'
    return page(lang, "Admin", body, unlisted="/admin/", translated=(lang,), head=head)


def address_books():
    """Every way an address may name a book, folded as search folds it and
    without spaces, hyphens or dots, to the book's code in the site's
    addresses: its codes, and its name and abbreviation in each language
    (book_aliases). The first book to claim an alias keeps it. The 404 page
    uses it (web/site.js) to send /john/3/16/, /john-3-16 and /jhn/3/16/ to
    /jhn/3/#v16."""
    out = {}
    for code, names in BOOK_NAMES.items():
        given = [names.get(lang) for lang in LANGUAGES] + [BOOK_ABBREVIATIONS.get(code, {}).get(lang) for lang in LANGUAGES]
        for alias in book_aliases(code, [n for n in given if n]):
            out.setdefault(re.sub(r"[.\-_]+", "", alias), code.lower())
    return out


def favicon_ico():
    """/favicon.ico: crawlers and old browsers ask for it whatever the page
    names, and each miss cost a 66 KB 404 page. An ICO file may hold a PNG,
    so this wraps the 192 px app icon (a multiple of 48 px, as Google's
    search results want) in the six-byte header and one directory entry."""
    png = (ROOT / "web" / "icons" / "icon-192.png").read_bytes()
    width, height = struct.unpack(">II", png[16:24])
    return (struct.pack("<HHH", 0, 1, 1)
            + struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32, len(png), 6 + 16) + png)


def not_found_page():
    """One 404 page serves every address, so it speaks each language. Its
    data names the books and languages, so web/site.js can send an address
    that names a verse, or a book by name, to its chapter page."""
    lang = "en"
    # The book names (some 44 KB) are a file of their own, fetched only when
    # an address looks like a reference: every miss, crawlers' included, used
    # to download them (lost_books).
    data = json.dumps({"books": LOST_BOOKS_PATH + "?v=" + hashlib.sha256(lost_books().encode()).hexdigest()[:10],
                       "langs": [c for c in LANGUAGES if c != "en"]},
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    have = chapter_set()
    popular = " · ".join(f'<a href="{chapter_url(b, c)}">{html.escape(chapter_book(b, lang))} {c}</a>'
                         for b, c in POPULAR_CHAPTERS if (b, c) in have)
    books_ = " · ".join(f'<a href="{book_url(b)}">{html.escape(BOOK_NAMES[b][lang])}</a>'
                        for b, _ in books(lang) if lang in book_languages(b))
    others = "".join(
        f'<p class="hero-sub" lang="{code}">{t(code, "404.heading")} '
        f'<a href="{url(code, "/")}">{t(code, "404.home")}</a></p>'
        for code in LANGUAGES if code != lang)
    return page(lang, t(lang, "404.title"), f"""
<section class="hero lost">
<p class="eyebrow">404</p>
<h1>{t(lang, "404.heading")}</h1>
<p class="hero-sub">{t(lang, "404.sub")}</p>
<p class="actions"><a class="button" href="/read/">{icon(ICONS["book"])}{t(lang, "404.passages")}</a>
<a class="button ghost" href="/">{t(lang, "404.home")}</a></p>
<p class="lost-links">{popular}</p>
<p class="lost-links">{books_}</p>
{others}
</section>
<script type="application/json" id="owb-lost">{data}</script>""", head='\n<meta name="robots" content="noindex">',
                slim_footer=True)


LOST_BOOKS_PATH = "/lost-books.json"


@functools.cache
def lost_books():
    """/lost-books.json: every way an address may name a book
    (address_books), for the 404 page's script."""
    return json.dumps(address_books(), ensure_ascii=False, separators=(",", ":"))


# Memorizing is not on this site: Open Word Bible is for reading and study,
# and Take Root (TAKE_ROOT_URL) is the app for learning verses by heart.
# /memorize/ stays, so old links and bookmarks still land somewhere useful:
# it introduces Take Root, and hands over the verses a reader saved here
# before (owb.memory; web/memorize.js lists them, each with its link).
MEMORIZE_PATH = "/memorize/"


def memorize_page(lang="en"):
    """Take Root, for learning verses by heart, and the verses the reader
    saved to memorize here before, each to open there."""
    order = [b for b, _ in books()]
    data = {"names": {b: chapter_book(b, lang) for b in order},
            "chapters": {b: url(lang, chapter_url(b, 0)).replace("/0/", "/{c}/") for b in order},
            "levels": {code: catalog(lang)["levels"][code] for code in "LBR"}}
    go = (f'<p class="actions"><a class="button" href="{html.escape(TAKE_ROOT_URL)}" rel="noopener">'
          f'{t(lang, "memory.go")} ↗</a></p>' if TAKE_ROOT_URL else "")
    return page(lang, t(lang, "memory.title"), f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "memory.title")}</p>
<h1>{t(lang, "memory.heading")}</h1>
<p class="dek">{t(lang, "memory.dek")}</p>
{go}
</header>
<section class="memorize" id="memorize" data-memorize="{html.escape(json.dumps(data, ensure_ascii=False))}" aria-labelledby="memo-saved-h" hidden>
<h2 id="memo-saved-h">{t(lang, "memory.saved_heading")}</h2>
<p class="hint">{t(lang, "memory.saved_dek")}</p>
<ul class="memo-items"></ul>
</section>
<script type="application/json" id="memory-ui">{_ui_json(lang, "memory.ui")}</script>
<script src="{asset("memorize.js")}" defer></script>""", path=MEMORIZE_PATH, current="/read/",
                description=t(lang, "memory.dek"))


def saved_page(lang="en"):
    """The reader's bookmarks, highlights, notes, collections and word list,
    from this browser (web/site.js OWBStudy keeps them; web/saved.js lists
    them here, and downloads or prints them). The page carries the book
    names and canonical order in lang, and its labels."""
    order = [b for b, _ in books()]
    names = {b: chapter_book(b, lang) for b in order}
    data = {"order": order, "names": names,
            "chapters": {b: url(lang, chapter_url(b, 0)).replace("/0/", "/{c}/") for b in order},
            "word_url": word_url(lang),
            "remove": t(lang, "saved.remove"), "bookmark": t(lang, "saved.bookmark"),
            "note": t(lang, "saved.note"), "confirm": t(lang, "saved.confirm")}
    filters = "".join(f'<button type="button" data-filter="{k}" aria-pressed="{"true" if k == "all" else "false"}">'
                      f'{t(lang, "saved." + k)}</button>' for k in ("all", "bookmarks", "highlights", "notes"))
    views = "".join(f'<button type="button" data-view="{k}" aria-pressed="{"true" if k == "verses" else "false"}">'
                    f'{t(lang, "saved.view_" + k)}</button>' for k in ("verses", "words"))
    return page(lang, t(lang, "saved.title"), f"""
<header class="page-head">
<p class="eyebrow">{t(lang, "saved.title")}</p>
<h1>{t(lang, "saved.heading")}</h1>
<p class="dek">{t(lang, "saved.dek")}</p>
</header>
<div class="saved-print-head" id="saved-print-head"><h1></h1><p></p></div>
<section class="saved" id="saved" data-saved="{html.escape(json.dumps(data, ensure_ascii=False))}">
<div class="saved-bar">
<div class="seg saved-view" role="group" aria-label="{t(lang, "saved.show")}">{views}</div>
<div class="saved-export" role="group" aria-label="{t(lang, "saved.export")}">
<button class="button ghost" type="button" data-export="markdown">{t(lang, "saved.markdown")}</button>
<button class="button ghost" type="button" data-export="print">{t(lang, "saved.print")}</button>
</div>
</div>
<div class="saved-verses">
<div class="saved-filters">
<div class="seg saved-filter" role="group" aria-label="{t(lang, "saved.show")}">{filters}</div>
<label class="saved-book-label">{t(lang, "saved.book")} <select class="saved-book-pick"></select></label>
</div>
<div class="saved-tags" hidden></div>
<p class="saved-empty" hidden>{t(lang, "saved.empty")}</p>
<div class="saved-list"></div>
</div>
<div class="saved-words" hidden></div>
</section>
<script type="application/json" id="saved-text">{_ui_json(lang, "saved.ui")}</script>
<script src="{asset("saved.js")}" defer></script>""", unlisted="/saved/")


def offline_page(lang="en"):
    """What web/sw.js shows for a page not saved on the device, with the
    books that are (filled in by web/site.js)."""
    return page(lang, t(lang, "offline.title"), f"""
<section class="hero lost">
<p class="eyebrow">{t(lang, "offline.title")}</p>
<h1>{t(lang, "offline.heading")}</h1>
<p class="hero-sub">{t(lang, "offline.sub")}</p>
<p class="actions">{resume_link(lang)}<a class="button" href="{url(lang, "/")}" data-if-saved hidden>{t(lang, "404.home")}</a></p>
</section>
<section class="saved-books" id="saved-books" hidden aria-labelledby="saved-h">
<h2 id="saved-h">{t(lang, "offline.saved_books")}</h2>
<ul class="book-rows"></ul>
</section>""", unlisted="/offline/")


def manifest():
    return json.dumps({
        "name": SITE_NAME, "short_name": SITE_NAME, "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": "#faf6ef", "theme_color": "#3f3d9a",
        # PNGs too (web/icons/, scripts/build_icons.py): phones install from those.
        "icons": [{"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"},
                  {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png",
                   "purpose": "maskable"}],
    }, indent=2) + "\n"


def service_worker():
    """web/sw.js with the files to keep from the start (the styles, the
    scripts and each language's offline page). Its version is a hash of the
    whole, so a deploy that changes any of them installs a new worker."""
    shell = [asset(n) for n in ("style.css", "site.js", "search.js", "markup.js", "reader.js", "plans.js")]
    shell += ["/favicon.svg", sprite()[1], "/manifest.webmanifest"] + [url(lang, "/offline/") for lang in LANGUAGES]
    offline = {("" if lang == "en" else lang): url(lang, "/offline/") for lang in LANGUAGES}
    current = [asset(n) for n in ("style.css", "site.js", "search.js", "markup.js", "reader.js", "account.js", "plans.js",
                                  "compare.js", "word.js", "saved.js", "groups.js", "edition.js")]
    current += [word_uses()[1]] + [search_ui_url(lang) for lang in LANGUAGES]
    current += [plans_json_url(lang) for lang in LANGUAGES]
    current += [reader_shared(lang)[1] for lang in LANGUAGES]
    current += [nav_script(lang)[1] for lang in LANGUAGES]
    current += [menus_file(lang)[1] for lang in LANGUAGES]
    # The static search indexes the site no longer builds: copies kept
    # before are dropped.
    dropped = [f"/search-{lang}.json" for lang in LANGUAGES]
    text = ((ROOT / "web" / "sw.js").read_text(encoding="utf-8")
            .replace("__PRECACHE__", json.dumps(shell)).replace("__OFFLINE__", json.dumps(offline))
            .replace("__CURRENT__", json.dumps(current)).replace("__DROPPED__", json.dumps(dropped)))
    return text.replace("__VERSION__", hashlib.sha256(text.encode()).hexdigest()[:10])


FAVICON = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="14" fill="#3f3d9a"/>
<path d="{BOOK_PATH}" fill="#faf6ef"/>
{QUOTES.format(fill="#3f3d9a")}
</svg>
"""


# Search (web/search.js): the /search/ page, and the palette that Ctrl K or
# Cmd K opens on any page, as on Ochorus. The API answers each search
# (GET /api/search/, backend/translation/search.py) from the documents
# search_documents lists. An index holds what that language's pages show:
# each sentence in the language the reader shows it in, its notes, the
# articles and the passages. search.js gets the interface text and page
# shortcuts it needs from a small file per language (search_ui).
#
# Until the API had search, the build wrote each language's whole index
# (search-<lang>.json, 22 MB) and the browser searched it. It is no longer
# built; the service worker drops copies it kept.

# Book abbreviations a reader may type besides each book's names, its USFM
# code and its OSIS id ("Phil"); and prefixes of the names, from three
# letters, in canonical order (so "phil" is Philippians, not Philemon).
BOOK_ALIASES = {"JHN": ["jn"], "PHP": ["flp", "fil"], "1JN": ["1jn"], "2JN": ["2jn"], "3JN": ["3jn"]}
# The palette's page shortcuts, by catalog key.
SEARCH_PAGES = (("nav.home", "/"), ("nav.read", "/read/"), ("nav.plans", "/plans/"), ("nav.articles", "/articles/"),
                ("nav.about_project", "/about/"), ("nav.terms", "/terms/"), ("nav.credits", "/about/#credits"),
                ("nav.help", "/#help"), ("tools.sign_in", "/login/"))


# Full-width ASCII and the ideographic space, as Japanese input types them.
_WIDE = {**{c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}, 0x3000: 0x20}


# Arabic-script letters written more than one way, as the backend's
# search.ARABIC folds them (the marks go with the other combining marks).
_ARABIC = {0x0640: None, 0x0622: 0x0627, 0x0623: 0x0627, 0x0625: 0x0627, 0x0671: 0x0627,
           0x0624: 0x0648, 0x0626: 0x064A, 0x0649: 0x064A, 0x06CC: 0x064A, 0x06D2: 0x064A,
           0x06A9: 0x0643, 0x06C1: 0x0647, 0x06BE: 0x0647, 0x06C3: 0x0629,
           **{0x0660 + i: 0x30 + i for i in range(10)},
           **{0x06F0 + i: 0x30 + i for i in range(10)},
           **{0x09E6 + i: 0x30 + i for i in range(10)}}   # and Bengali digits


def fold(text):
    """Text as search compares it: lower case, without accents, full-width
    letters and digits as ASCII, Vietnamese "đ" as "d". The rest is composed
    again, so a Korean syllable stays one character (NFD splits it into its
    letters), and the kana voicing marks are kept (ガ is not カ), as in the
    backend's search.fold."""
    import unicodedata
    return unicodedata.normalize("NFC", "".join(
        c for c in unicodedata.normalize("NFD", text.translate(_WIDE).lower())
        if not unicodedata.combining(c) or c in "\u3099\u309a")).replace("\u0111", "d").translate(_ARABIC)


def book_aliases(code, names):
    out = {fold(n).replace(" ", "") for n in names}
    out |= {code.lower(), next(o for c, o, _ in refs.BOOKS if c == code).lower()}
    out |= set(BOOK_ALIASES.get(code, []))
    return sorted(out)


def article_text(body, lang="en"):
    """An article's words without markup, for the index: quoted sentences
    in full, other {{...}} tokens (Greek words) left out."""
    text = _OWB.sub(lambda m: html.unescape(_owb(m, lang)), body)
    text = re.sub(r"\{\{[^}]*\}\}", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#*_`>|]", "", text)
    return smart_quotes(re.sub(r"\s+", " ", text).strip())


def shared_note(d):
    """Whether a decision's note is the same on every language's pages:
    every note but a rendering note (which is about one language's
    wording) is shown whatever the page's language."""
    return d["layer"] != "rendering"


def note_document(p, verse, d, page_url):
    """A note's search document (search_documents)."""
    return {"k": "n", "bk": p.book, "c": p.chapter,
            "v": verse, "u": page_url, "y": d["layer"], "g": d["category"],
            "t": d["choice"], "al": d["alternatives"], "s": d["reason"],
            # Notes are written in English for now, whatever
            # language a wording note is about.
            "l": "en"}


def shared_search_documents():
    """The notes that search_documents(lang) gives every language alike
    (shared_note), once, in the same order, each with its English page's
    address: the API's search keeps these once rather than once for each
    site language (75,000 notes, 94% of all the entries it held, in
    November 2026), and gives each the address in the reader's language."""
    docs = []
    for p in passages():
        for r in p.records:
            if refs.parse(r["refs"][0]).chapter != p.chapter:
                continue
            verse = refs.parse(r["refs"][0]).verse
            docs += [note_document(p, verse, d, p.url) for d in r["decisions"] if shared_note(d)]
    return {"docs": docs}


@functools.lru_cache(maxsize=None)
def search_documents(lang, shared_notes=True):
    """Everything search can find on pages in lang: interface text, the
    books, page shortcuts, and the documents. Kinds: "c" a passage, "v" a
    sentence (its text at each level, with the settings spans left in for
    the browser to render), "n" a note (a decision), "a" an article. The
    API (backend/translation/search.py) indexes these same documents, so
    the site and the API find the same things. Callers must not change
    the result: it is cached.

    With shared_notes=False, the notes that are the same on every
    language's pages (shared_note, all but rendering notes) are left out:
    the API keeps those once (shared_search_documents), not once for each
    language."""
    ui = dict(catalog(lang)["search.ui"])
    ui["levels"] = catalog(lang)["levels"]
    ui["category"] = catalog(lang)["reader.ui"]["category"]
    ui["read_url"] = url(lang, "/read/")
    ui["word_url"] = url(lang, "/word/")
    content = {b for b, _ in books()}
    names = {code: BOOK_NAMES.get(code, {}).get(lang, name) for code, name in refs.BOOK_NAMES.items()}
    book_list = []
    for code in refs.BOOK_CODES:
        known = BOOK_NAMES.get(code, {})
        entry = {"code": code, "name": names[code],
                 "aliases": book_aliases(code, [refs.BOOK_NAMES[code], *known.values(),
                                                       *CHAPTER_NAMES.get(code, {}).values()])}
        if code in content:
            entry["chapters"] = {str(p.chapter): {"url": url(lang, p.url), "verses": sorted(
                {refs.parse(v).verse for r in p.records for v in r["refs"]})}
                for p in dict(books())[code]}
        book_list.append(entry)
    docs = []
    for p in passages():
        title = chapter_name(p.records, p.book, p.chapter, lang)
        docs.append({"k": "c", "bk": p.book, "c": p.chapter, "t": title, "u": url(lang, p.url), "s": html.unescape(languages_label(p.records)),
                     "h": " ".join([title, refs.BOOK_NAMES[p.book], *BOOK_NAMES[p.book].values()])})
        for r in p.records:
            # A sentence that runs into the next chapter (John 7:53-8:1) is
            # found once, in the chapter it starts in.
            if refs.parse(r["refs"][0]).chapter != p.chapter:
                continue
            shown = text_lang(r, lang)
            verse = refs.parse(r["refs"][0]).verse
            doc = {"k": "v", "bk": p.book, "c": p.chapter, "v": verse,
                   "vv": [refs.parse(v).verse for v in r["refs"]], "u": url(lang, p.url),
                   # Search shows and matches text on one line: no line markers.
                   "x": {level: markup.flat(text) for level, text in r["renderings"][shown].items()}}
            if shown != lang:
                doc["l"] = shown
            docs.append(doc)
            for d in r["decisions"]:
                if d["layer"] == "rendering" and d["language"] != shown:
                    continue
                if shared_note(d) and not shared_notes:
                    continue
                docs.append(note_document(p, verse, d, url(lang, p.url)))
    for a in sorted(load_articles(lang), key=lambda a: (a["section"] != "method", a["order"])):
        docs.append({"k": "a", "t": a["title"], "s": a["summary"], "x": article_text(a["body"], a["lang"]),
                     "u": url(lang, article_url(a)), "sec": catalog(lang)["sections"][a["section"]],
                     "l": a["lang"]})
    for d in docs:
        if d.get("l") == lang:
            del d["l"]
    return {"lang": lang, "ui": ui, "books": book_list, "docs": docs,
            "pages": [[html.unescape(t(lang, key)), url(lang, path)] for key, path in SEARCH_PAGES]}


@functools.lru_cache(maxsize=None)
def search_places(lang):
    """The passages known by a name and the topics that have a page in lang,
    as [name, address, reference or ""]: web/search.js matches a search with
    them itself, so "prodigal son" finds Luke 15 and "anxiety" its topic
    page, whose names no verse has in it."""
    places = [[p["names"][lang], url(lang, passage_url(p)), passage_ref_name(p, lang)]
              for p in NAMED_PASSAGES if p["names"].get(lang) and lang in passage_page_languages(p["id"])]
    return places + [[topic_name(x, lang), url(lang, topic_url(x)), ""] for x in topics_in(lang)]


@functools.lru_cache(maxsize=None)
def search_ui(lang):
    """What search.js needs besides the API's answers, as JSON text: the
    interface text, the palette's page shortcuts, the named passages and
    topics (search_places) and the book names (a few kilobytes)."""
    data = search_documents(lang)
    return json.dumps({"lang": lang, "ui": data["ui"], "pages": data["pages"],
                       "places": search_places(lang), "topics": catalog(lang)["topics"]["title"],
                       "names": {b["code"]: b["name"] for b in data["books"]}},
                      ensure_ascii=False, separators=(",", ":"))


@functools.lru_cache(maxsize=None)
def search_ui_url(lang):
    digest = hashlib.sha256(search_ui(lang).encode("utf-8")).hexdigest()[:10]
    return f"/search-ui-{lang}.json?v={digest}"


def search_source(lang):
    """Where search.js searches (<meta name="owb-search">): the API, or,
    where the Worker serves the site, the Worker, which keeps repeat
    searches in Cloudflare's cache (cloudflare/worker.js search)."""
    return "/api/search/" if WORKER_PAGES else f"{API_URL}/api/search/"


def palette(lang):
    """The search palette (web/search.js), on every page: a dialog with a
    box that searches as the reader types. Without the script the header's
    search button is a link to /search/."""
    ui = catalog(lang)["search.ui"]
    return f"""<div class="palette" id="palette" hidden>
<div class="palette-box" role="dialog" aria-modal="true" aria-label="{t(lang, "nav.search")}">
<form class="palette-form" action="{url(lang, "/search/")}" method="get" role="search">
{icon(ICONS["search"], 20)}
<input type="search" name="q" id="palette-q" autocomplete="off" spellcheck="false" placeholder="{html.escape(ui["palette_placeholder"])}" aria-label="{t(lang, "search.label")}" role="combobox" aria-expanded="true" aria-controls="palette-list" aria-autocomplete="list">
<kbd class="palette-esc">esc</kbd>
</form>
<ul class="palette-list" id="palette-list" role="listbox" aria-label="{t(lang, "nav.search")}" data-error="{html.escape(ui["error"])}" data-offline="{html.escape(ui["offline"])}"></ul>
<p class="palette-foot" aria-hidden="true"><span><kbd>&uarr;</kbd><kbd>&darr;</kbd> {html.escape(ui["navigate"])}</span><span><kbd>&crarr;</kbd> {html.escape(ui["open"])}</span><span><kbd>esc</kbd> {html.escape(ui["close"])}</span></p>
</div>
</div>"""


def search_page(lang="en"):
    """/search/: the box, then results as the reader types (web/search.js).
    The query lives in the address (?q=), so a search can be shared. Before
    a search the page offers recent searches, examples, and the passages."""
    examples = "".join(f'<li><a class="tag" href="{url(lang, "/search/")}?q={html.escape(q.replace(" ", "+"))}">'
                       f'{html.escape(q)}</a></li>' for q in catalog(lang)["search.examples"])
    browse = "".join(
        f'<div class="browse-book"><a class="browse-name" href="{url(lang, f"/read/#{book.lower()}")}">'
        f'{icon(ICONS["book"], 16)}{BOOK_NAMES[book][lang]}</a>'
        f'<span class="chap-pills"{read_label(lang)}>{chapter_pills(chaps, lang)}</span></div>'
        for book, chaps in books())
    ui = catalog(lang)["search.ui"]
    body = f"""
<header class="page-head search-head">
<p class="eyebrow">{t(lang, "search.title")}</p>
<h1>{t(lang, "search.heading")}</h1>
<p class="dek">{t(lang, "search.dek")}</p>
</header>
<div class="search-bar">
<form class="search-box" id="search-form" action="{url(lang, "/search/")}" method="get" role="search">
{icon(ICONS["search"], 20)}
<input type="search" name="q" id="search-q" autocomplete="off" spellcheck="false" placeholder="{t(lang, "search.placeholder")}" aria-label="{t(lang, "search.label")}" aria-describedby="search-status">
</form>
</div>
<p class="sr-only" id="search-status" aria-live="polite"></p>
<noscript><p class="notice">{t(lang, "search.noscript")}</p></noscript>
<div class="search-layout" id="search-results" hidden data-error="{html.escape(ui["error"])}" data-offline="{html.escape(ui["offline"])}" data-loading="{html.escape(ui["loading"])}" data-retry="{html.escape(ui["retry"])}" data-remove="{html.escape(ui["remove"])}"></div>
<div class="ways-in" id="search-start">
<section class="ways" id="search-recent" hidden aria-labelledby="recent-h">
<div class="ways-head"><h2 class="label" id="recent-h">{t(lang, "search.recent")}</h2><button type="button" class="link-btn" id="recent-clear">{t(lang, "search.clear")}</button></div>
<ul class="tags" id="recent-list"></ul>
</section>
<section class="ways" aria-labelledby="try-h">
<h2 class="label" id="try-h">{t(lang, "search.try")}</h2>
<ul class="tags">{examples}</ul>
</section>
<section class="ways" aria-labelledby="browse-h">
<h2 class="label" id="browse-h">{t(lang, "search.browse")}</h2>
{browse}
</section>
</div>
"""
    # Search results are not worth listing in a search engine; the page
    # keeps its links, so crawlers still follow them.
    return page(lang, t(lang, "search.title"), body, path="/search/", current="/search/",
                description=t(lang, "meta.search_description"), indexed=False)


# Search engines and AI tools named in robots.txt, so it says plainly that a
# CC0 translation is there to be read, quoted and indexed by each of them.
CRAWLERS = ("Googlebot", "Bingbot", "Applebot", "DuckDuckBot", "Google-Extended", "Applebot-Extended",
            "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User",
            "PerplexityBot", "Perplexity-User", "CCBot", "Meta-ExternalAgent", "Amazonbot", "MistralAI-User")


# Crawlers that index the web for SEO tools (backlink and keyword
# databases), not for a search engine or an AI answer: they send no readers
# and fetch every page of every language. All of them say they obey
# robots.txt. Bots that ignore it need the host's bot rules instead
# (docs/bots.md).
SEO_TOOL_CRAWLERS = ("AhrefsBot", "SemrushBot", "MJ12bot", "DotBot", "BLEXBot", "DataForSeoBot",
                     "serpstatbot", "Barkrowler")


# The Worker's own data (worker_files) is not for search results.
WORKER_DISALLOW = f"Disallow: /{WORKER_DIR}/\n" if WORKER_PAGES else ""


# Cloudflare's Content Signals line: says in a form crawlers read that the
# CC0 text may be indexed for search, quoted in AI answers and trained on.
CONTENT_SIGNAL = "Content-Signal: search=yes, ai-input=yes, ai-train=yes\n"


def robots_txt():
    """/robots.txt: every crawler may read every page; the pages that are
    not worth listing say so with a robots meta tag. AI crawlers are named
    too, as welcome. SEO tools' crawlers are asked to stay away."""
    named = "".join(f"User-agent: {bot}\n" for bot in CRAWLERS)
    seo = "".join(f"User-agent: {bot}\n" for bot in SEO_TOOL_CRAWLERS)
    return (f"# {SITE_NAME} is in the public domain (CC0 1.0): read, quote, index and reuse it.\n"
            f"# A guide for AI tools: {SITE_URL}/llms.txt\n"
            f"# Content signals (https://contentsignals.org): search, AI answers and AI training are all welcome.\n\n"
            f"{named}{CONTENT_SIGNAL}Allow: /\n\n"
            f"# SEO tools' crawlers bring no readers.\n{seo}Disallow: /\n\n"
            f"User-agent: *\n{CONTENT_SIGNAL}Allow: /\n{WORKER_DISALLOW}\nSitemap: {SITE_URL}/sitemap.xml\n")


class SitemapEntry(NamedTuple):
    """An indexed page: its language, its path without the language, and the
    files (relative to the repository) whose last change is its lastmod."""
    lang: str
    path: str
    sources: tuple = ()


def page_fingerprint(text):
    """A short hash of what a page says: its <main>, without the versions
    in asset addresses, so a new stylesheet or a longer menu is not a
    change to every page. scripts/indexnow.py tells search engines about
    the pages whose fingerprint changed in a deploy."""
    start, end = text.find("<main"), text.rfind("</main>")
    body = text[start:end] if start >= 0 and end > start else text
    return hashlib.sha256(re.sub(r"\?v=[0-9a-f]+", "", body).encode("utf-8")).hexdigest()[:12]


def sitemap_url(lang, kind):
    return f"/sitemap-{lang}-{kind}.xml"


# The kinds of page each language's sitemaps are split into, so search
# consoles report how many of each kind are indexed (a verse page and an
# article are not the same question).
SITEMAP_KINDS = ("chapters", "verses", "books", "words", "articles", "pages")
_CHAPTER_PATH = re.compile(r"/([0-9a-z]{3})/(\d+)/(?:(\d+)/|(?:literal|readable)/)?")


def sitemap_kind(path):
    """Which of SITEMAP_KINDS a page's path (without the language) is."""
    m = _CHAPTER_PATH.fullmatch(path)
    if m and m[1].upper() in refs.BOOK_CODES:
        return "verses" if m[3] else "chapters"
    if re.fullmatch(r"/([0-9a-z]{3})/", path) and path.strip("/").upper() in refs.BOOK_CODES:
        return "books"
    if path.startswith("/word/"):
        return "words"
    if path.startswith("/articles/"):
        return "articles"
    return "pages"


# The pages Google is asked to index, while the
# translation is an unreviewed AI draft and the site is young. Every other
# page is still built, linked and readable, but says noindex, names no
# hreflang alternates and stays out of the sitemaps, so the site is judged
# by its strongest pages rather than by tens of thousands of look-alike ones
# (Google's scaled-content policy). English has the deepest core (about
# 870 pages, with the named passages); every other language its home, Read, its book pages and the
# best-known chapters (about 120 pages each): some 3,500 pages in all.
CORE_HUBS = frozenset({"/", "/read/", "/about/", "/articles/", "/topics/", "/names/", "/glossary/",
                       "/terms/", "/stories/", "/debated/", "/journeys/", "/verse-of-the-day/", "/plans/",
                       "/passages/"})
CORE_HUBS_OTHER = frozenset({"/", "/read/"})
CORE_CHAPTERS_OTHER = 52


@functools.cache
def best_known_chapters():
    """Chapters in the order readers know them best: by how many verses of
    the day they hold, then by how many their book holds, then in Bible
    order."""
    per_chapter, per_book = {}, {}
    for vid in verse_of_the_day_ids():
        ref = refs.parse(vid)
        per_chapter[ref.book, ref.chapter] = per_chapter.get((ref.book, ref.chapter), 0) + 1
        per_book[ref.book] = per_book.get(ref.book, 0) + 1
    order = {key: i for i, key in enumerate(chapters())}
    return tuple(sorted(per_chapter, key=lambda key: (-per_chapter[key], -per_book[key[0]], order[key])))


@functools.cache
def _named_passage_paths():
    return frozenset(passage_url(p) for p in NAMED_PASSAGES)


@functools.cache
def _core_chapters(english):
    known = best_known_chapters() if english else best_known_chapters()[:CORE_CHAPTERS_OTHER]
    return frozenset(chapter_url(book, chapter) for book, chapter in known)


def in_core(lang, path):
    """Whether the page at path in lang is one Google is asked to index (see
    above). Never a chapter's Literal, Readable or interlinear page (the
    chapter is the one to find), a verse's or a word's page. English also
    has its named passages (the Lord's Prayer)."""
    if path.endswith(tuple(f"/{name}/" for name in (*LEVEL_PATHS.values(), "interlinear"))):
        return False
    english = lang == "en"
    kind = sitemap_kind(path)
    if kind == "chapters":
        return path in _core_chapters(english)
    if kind == "books":
        return True
    if not english:
        return path in CORE_HUBS_OTHER
    if kind == "articles":
        return True
    if kind in ("verses", "words"):
        return False
    if path in CORE_HUBS or path in _named_passage_paths():
        return True
    if path.startswith(("/names/", "/glossary/")):
        return path in entries()
    return path.startswith("/topics/")


def sitemaps(entries):
    """{file: text}: sitemap.xml, an index of a sitemap for each language
    and kind of page (sitemap_kind), and those sitemaps. Each page lists the same page in the other languages it
    is indexed in (hreflang alternates), and its last change where git
    knows it, so a crawler can tell which of some 20,000 pages to fetch
    again after a deploy."""
    esc = html.escape
    by_path = {}
    for e in entries:
        by_path.setdefault(e.path, []).append(e.lang)
    buckets = {}
    for e in entries:
        buckets.setdefault((e.lang, sitemap_kind(e.path)), []).append(e)
    files, index = {}, []
    for lang, kind in ((lang, kind) for lang in LANGUAGES for kind in SITEMAP_KINDS):
        rows = []
        for e in buckets.get((lang, kind), ()):
            langs = by_path[e.path]
            alts = ""
            # Every verse in every language (WORKER_PAGES) is some 430,000
            # rows: their alternates would pass a sitemap's 50 MB, and each
            # page names them in its own hreflang links.
            if len(langs) > 1 and not (WORKER_PAGES and kind == "verses"):
                alts = "".join(f'<xhtml:link rel="alternate" hreflang="{code}" href="{esc(SITE_URL + url(code, e.path))}"/>'
                               for code in langs)
                default = "en" if "en" in langs else langs[0]
                alts += f'<xhtml:link rel="alternate" hreflang="x-default" href="{esc(SITE_URL + url(default, e.path))}"/>'
            mod = last_modified(e.sources)
            rows.append(f"<url><loc>{esc(SITE_URL + url(lang, e.path))}</loc>"
                        f"{f'<lastmod>{mod}</lastmod>' if mod else ''}{alts}</url>\n")
        if not rows:
            continue
        files[sitemap_url(lang, kind).lstrip("/")] = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            f"{''.join(rows)}</urlset>\n")
        index.append(f"<sitemap><loc>{esc(SITE_URL + sitemap_url(lang, kind))}</loc></sitemap>\n")
    files["sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                            f"{''.join(index)}</sitemapindex>\n")
    return files


# Render's build machine: the build is cancelled past these (2026-11).
RENDER_BUILD_MINUTES = 120
RENDER_BUILD_MEMORY_MB = 8 * 1024
# A stage line or the summary warns when the build gets this close to them.
BUILD_WARN_SHARE = 0.75


def peak_memory_mb():
    """The most memory the build has used so far (Linux reports KB)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


class Stages:
    """How long each part of build() took and the peak memory by its end,
    written to stderr as each part ends (the "built" lines on stdout only
    come once everything is done), with a summary and a warning when the
    build nears Render's time or memory limit. Nobody could tell where the
    29 minutes went, or how close a new language took the build to 8 GB
    (it passed it on 2026-11-15)."""

    def __init__(self, out=sys.stderr):
        self.out, self.began, self.times, self.current = out, time.time(), [], None

    def start(self, name):
        self.current = (name, time.time())

    def end(self):
        name, start = self.current
        took = time.time() - start
        self.times.append((name, took))
        print(f"stage {name}: {took:.1f} s, peak memory {peak_memory_mb():.0f} MB", file=self.out, flush=True)

    @contextlib.contextmanager
    def __call__(self, name):
        self.start(name)
        yield
        self.end()

    def summary(self):
        total, peak = time.time() - self.began, peak_memory_mb()
        print(f"build: {total / 60:.1f} min, peak memory {peak:.0f} MB; slowest stages: "
              + ", ".join(f"{n} {t:.0f} s" for n, t in sorted(self.times, key=lambda x: -x[1])[:5]),
              file=self.out, flush=True)
        warnings = []
        if total / 60 > BUILD_WARN_SHARE * RENDER_BUILD_MINUTES:
            warnings.append(f"the build took {total / 60:.0f} min of Render's {RENDER_BUILD_MINUTES}")
        if peak > BUILD_WARN_SHARE * RENDER_BUILD_MEMORY_MB:
            warnings.append(f"the build peaked at {peak:.0f} MB of Render's {RENDER_BUILD_MEMORY_MB}")
        for w in warnings:
            print(f"WARNING: {w}", file=self.out, flush=True)
        return warnings


# Caches keyed by language. Each language's pages are written in one pass, so
# what these hold for a finished language is never read again; kept, they grew
# the build by about 95 MB a language and took main to 7.6 GB of Render's 8 GB.
def release_language_caches():
    for cached in (book_notes, offline_book_files, card_translation, chapter_indexed, reader_shared, article_link,
                   entity_link_table, topics_by_chapter,
                   search_documents, passages_in, owb_notes.load_notes, owb_notes.load_cards):
        cached.cache_clear()
    gc.collect()


def build(out):
    for cached in (_chapters, chapter_has, load_intro, book_languages, status_counts, _book_records, reader_verse_starts, _chapter_words, _reader_book_words, chapter_verses, versification_chapter_verses, book_reader_verses, _all_records, nav_menus, footer_links, passages, asset, served_web_file, translated_verses, catalog, book_refs, name_cards, term_uses,
                   search_documents, word_uses, series_numbers, chapter_articles, load_plans, plans_json, plans_json_url,
                   downloads, download_listing, chapter_shared, reader_shared, article_link, places, places_more, journeys, basemap_file, entries, entry_relations,
                   book_notes, article_links, _articles_in, passages_in, card_translation, owb_notes.load_notes, owb_notes.load_cards,
                   owb_notes.book_records, owb_notes.book_decisions, owb_notes.english_cards, word_index, word_slugs):
        cached.cache_clear()
    stage = Stages()
    if out.exists():
        shutil.rmtree(out)
    # Each file is written as soon as it is made, not gathered first: the
    # whole site (over 3 GB) held in memory took the build past 8 GB, more
    # than Render's build machine has, and deploys failed (2026-11-15).
    written = []

    def write(rel, text):
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(rel)

    def page_file(page_url):
        return (page_url.strip("/") + "/index.html").lstrip("/")

    # Our verse ids whose number changed, for moving a reader's verses saved
    # before the site used NIV numbers (web/site.js, owb/renumber.py).
    write("renumber.json", json.dumps({"switched": renumber.SWITCHED_MS, "verses": renumber.table()},
                                      separators=(",", ":")))

    indexed, fingerprints = [], {}
    for lang in LANGUAGES:
        stage.start(f"pages {lang}")

        def add(path, text, index=True, sources=()):
            write(page_file(url(lang, path)), text)
            if index and in_core(lang, path):
                indexed.append(SitemapEntry(lang, path, sources))
                fingerprints[url(lang, path)] = page_fingerprint(text)

        add("/", home_page(lang))
        add("/read/", read_page(lang))
        write(f"offline-books/{lang}.json", offline_book_files(lang))
        add("/about/", about_page(lang))
        add("/about/beliefs/", beliefs_page(lang))
        if lang == "en":
            add("/whats-new/", whats_new_page(lang))
            add("/about/brand/", brand_page(lang))
        add("/download/", download_page(lang))
        add("/about/privacy/", legal_page(lang, "privacy", "/about/privacy/"))
        add("/about/terms-of-use/", legal_page(lang, "terms_of_use", "/about/terms-of-use/"))
        if lang == "en":
            add(REVIEW_PATH, review_page(lang))
        add("/search/", search_page(lang), index=False)
        add("/compare/", compare_page(lang))
        add("/word/", word_page(lang))
        if lang in RENDERING_LANGS:
            for path, text in word_index_pages(lang).items():
                add(path, text)
            for lemma, e in word_entries().items():
                if word_has_page(e) and lang in word_page_languages(e):
                    add(word_path(lemma), word_static_page(lemma, e, lang), index=word_indexed(e))
        add("/journeys/", journeys_page(lang))
        for j in journeys():
            add(journey_path(j["id"]), journey_page(j, lang))
        add("/quotations/", quotations_page(lang))
        add("/verse-of-the-day/", votd_archive_page(lang))
        add("/sayings/", sayings_page(lang))
        if lang == "en":
            for path, text in more_pages.english_pages(sys.modules[__name__]).items():
                # The grammar search, like /search/, is a form, not a page to list.
                add(path, text, index=path != more_pages.FIND_PATH)
        if lang == "en":
            add(TIMELINE_PATH, timeline_page())
            add(TOLD_TWICE, told_twice_index())
            for pair in told_twice():
                add(f'{TOLD_TWICE}{pair["slug"]}/', told_twice_page(pair))
        for section in ENTITY_SECTIONS:
            if lang in entity_index_languages(section):
                add(ENTITY_SECTIONS[section], entity_index_page(section, lang))
        for path, e in entities()[0].items():
            if lang in entity_languages(path):
                add(path, entity_page(path, e, lang), index=entity_indexed(path, lang),
                    sources=entry_sources(path) if lang == "en" else ())
        for old, new in MOVED_ENTITY_PAGES.items():
            if lang in entity_languages(new):
                add(old, moved_page(lang, new, entity_local(new, lang)["name"]), index=False)
        if lang == "en" and not WORKER_PAGES:
            # /john/3/ and /1-corinthians/13/ as files, so they work whether
            # or not the host's routes (scripts/book_redirects.py) are synced.
            for path, to, name in readable_book_paths():
                add(path, moved_page(lang, to, name), index=False)
        if lang == "en":
            for path, entry in disambiguations().items():
                add(path, disambiguation_page(path, entry), sources=entry_sources(path))
        for audience in AUDIENCES:
            add(audience_url(audience), audience_page(audience, lang))
        plans = available_plans(lang)
        add("/plans/", plans_page(lang, plans), index=bool(plans))
        add("/terms/", terms_page(lang))
        add(VARIANTS_PATH, variants_page(lang))
        for book, found in footnoted_variants():
            add(variants_book_url(book), variants_book_page(book, found, lang))
        for term in validate.KEY_TERMS.values():
            add(term_path(term), term_page(term, lang))
            if term_split(term):
                for book in term_books(term):
                    add(term_path(term, book), term_book_page(term, book, lang))
        for book, chapter in chapters():
            if not chapter_has(book, chapter, lang):
                add(chapter_url(book, chapter), chapter_stub(book, chapter, lang), index=False)
                continue
            add(chapter_url(book, chapter), chapter_page(book, chapter, lang),
                index=chapter_indexed(book, chapter, lang), sources=chapter_sources(book, chapter))
            if lang == "en" and chapter_indexed(book, chapter, lang):
                add(interlinear_url(book, chapter), interlinear_page(book, chapter, lang),
                    sources=chapter_sources(book, chapter))
            if lang in MARKDOWN_LANGS and chapter_indexed(book, chapter, lang):
                write(page_file(url(lang, chapter_url(book, chapter))).replace(".html", ".md"),
                      chapter_markdown(book, chapter, lang))
        for book, _ in books(lang):
            if lang in book_languages(book):
                add(book_url(book), book_page(book, lang), sources=intro_sources(book, lang))
        for vid in verse_page_ids():
            if lang in verse_page_languages(vid):
                ref = refs.parse(vid)
                add(verse_page_url(vid), verse_page(vid, lang), sources=chapter_sources(ref.book, ref.chapter))
                if lang in MARKDOWN_LANGS:
                    write(page_file(url(lang, verse_page_url(vid))).replace(".html", ".md"), verse_markdown(vid, lang))
        if not WORKER_PAGES and lang == "en":
            for book, chapter in sorted(static_level_chapters()):
                for level in LEVEL_PATHS:
                    add(level_page_url(book, chapter, level), static_level_page(book, chapter, level, lang),
                        sources=chapter_sources(book, chapter))
        for p in NAMED_PASSAGES:
            if lang in passage_page_languages(p["id"]):
                add(passage_url(p), passage_page(p, lang), sources=chapter_sources(p["book"], p["chapter"]))
                if lang == "en":
                    # Its address by name (/good-shepherd/), as a file, which
                    # works whether or not the host's routes are synced.
                    add(f"/{p['id']}/", moved_page(lang, passage_url(p), passage_ref_name(p, lang)), index=False)
        if lang in passages_index_languages():
            add(PASSAGES_PATH, passages_index_page(lang))
        for slug, _, _ in BOOK_GROUPS:
            if lang in book_group_languages(slug):
                add(book_group_url(slug), book_group_page(slug, lang))
        # Like Articles, Topics is in every language, and indexed once it
        # lists a topic there; a topic's own page waits for its translation.
        add(topic_url(), topics_page(lang), index=bool(topics_in(lang)))
        for topic in topics_in(lang):
            add(topic_url(topic), topic_page(topic, lang))
            if lang in MARKDOWN_LANGS:
                write(page_file(url(lang, topic_url(topic))).replace(".html", ".md"), topic_markdown(topic, lang))
        for book, _ in books():
            add(edition_url(book), edition_page(book, lang), index=False)
        articles = load_articles(lang)
        add("/articles/", articles_page(articles, lang), index=bool(articles))
        if articles:
            write(feed_url(lang).lstrip("/"), articles_feed(articles, lang))
        write(votd_feed_url(lang).lstrip("/"), votd_feed(lang))
        for article in articles:
            add(article_url(article), article_page(article, articles, lang), sources=(article_source(article, lang),))
            if lang in MARKDOWN_LANGS:
                write(page_file(url(lang, article_url(article))).replace(".html", ".md"), article_markdown(article, lang))
        add("/account/", account_page(lang), index=False)
        add("/login/", login_page(lang), index=False)
        add("/reset-password/", reset_page(lang), index=False)
        add("/handoff/", handoff_page(lang), index=False)
        add("/offline/", offline_page(lang), index=False)
        add("/saved/", saved_page(lang), index=False)
        add(MEMORIZE_PATH, memorize_page(lang))
        add(MY_PLANS_PATH, my_plans_page(lang), index=False)
        add("/groups/", groups_page(lang), index=False)
        release_language_caches()
        stage.end()
    # The admin is in English only (admin_page).
    write(page_file("/admin/"), admin_page())
    # A plan's page is in the languages that offer it.
    offered = {code: {p.id for p in available_plans(code)} for code in LANGUAGES}
    stage.start("plan pages")
    for plan in load_plans():
        langs = tuple(code for code in LANGUAGES if plan.id in offered[code])
        for code in langs:
            path = plan_url(plan)
            text = plan_page(plan, code, langs)
            write(page_file(url(code, path)), text)
            if in_core(code, path):
                indexed.append(SitemapEntry(code, path))
                fingerprints[url(code, path)] = page_fingerprint(text)
    stage.end()
    if WORKER_PAGES:
        indexed += [e for e in worker_sitemap_entries({(e.lang, e.path) for e in indexed})
                    if in_core(e.lang, e.path)]
    files = {}
    files["404.html"] = not_found_page()
    files[LOST_BOOKS_PATH.lstrip("/")] = lost_books()
    files.update(sitemaps(indexed))
    files["robots.txt"] = robots_txt()
    # Maps as images, one per place with a site and per journey, shared by
    # every language's page.
    for path, e in entities()[0].items():
        if place_map_path(path, e):
            files[place_map_path(path, e).lstrip("/")] = place_map_svg(e)
    for j in journeys():
        files[journey_map_path(j["id"]).lstrip("/")] = journey_map_svg(j)
    files["speculation-rules.json"] = json.dumps(SPECULATION_RULES)
    files["build.json"] = json.dumps({"commit": BUILD_COMMIT,
                                      "built": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")})
    files[f"{indexnow.KEY}.txt"] = indexnow.KEY
    files[indexnow.MANIFEST] = json.dumps(fingerprints, separators=(",", ":"), sort_keys=True)
    files["llms.txt"] = llms_txt()
    files["llms-full.txt"] = llms_full_txt()
    files["favicon.svg"] = FAVICON
    files[WHATS_NEW_FEED.lstrip("/")] = whats_new_feed()
    files.update(brand_files())
    files["sprite.svg"] = sprite()[0]
    files["manifest.webmanifest"] = manifest()
    files["sw.js"] = service_worker()
    files["word-uses.json"] = word_uses()[0]
    files["basemap.json"] = basemap_file()[0]
    files.update(more_pages.site_files(sys.modules[__name__]))
    with stage("site files"):
        for rel, text in files.items():
            write(rel, text)
    for made in (verse_files, editions_files, word_files, behind_files, chapter_data_files) + ((worker_files,) if WORKER_PAGES else ()):
        with stage(made.__name__.replace("_", " ")):
            for rel, text in made().items():
                write(rel, text)
    with stage("search and plan data"):
        for lang in LANGUAGES:
            write(f"search-ui-{lang}.json", search_ui(lang))
            write(f"plans-{lang}.json", plans_json(lang))
    with stage("downloads"):
        # Unless they are published as a release (download_listing).
        blobs = {} if download_listing()[1] else {
            f"{DOWNLOADS_DIR}/{name}": data for name, data, _ in downloads().values()}
        for rel, data in blobs.items():
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    with stage("web files"):
        for name in WEB_FILES:
            (out / name).write_text(served_web_file(name), encoding="utf-8")
        shutil.copytree(ROOT / "web" / "fonts", out / "fonts")
        shutil.copytree(ROOT / "web" / "icons", out / "icons")
        (out / "favicon.ico").write_bytes(favicon_ico())
        shutil.copytree(OG, out / "og", ignore=shutil.ignore_patterns("*.digest"))
    stage.summary()
    return sorted(set(written)) + sorted(blobs) + ["favicon.ico", "admin.css", "admin.js", "compare.js", "word.js", "markup.js", "memorize.js", "plans.js", "reader.js",
                            "saved.js", "groups.js", "search.js", "site.js", "style.css", "more.js"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--output", default=str(ROOT / "site"))
    args = ap.parse_args()
    # One line, not one per file: the 72,000 lines a full build listed filled
    # CI's log until GitHub cut it off, failing tests' output with it.
    print(f"built {len(build(Path(args.output))):,} files in {args.output}")


if __name__ == "__main__":
    main()
