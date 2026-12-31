"""One build of the site for the whole test run. A build takes minutes,
and the test classes that read built pages only read them, so they share
this one instead of building their own. With OWB_BUILT_SITE set (CI, which
builds the site in the step before), they read that build instead."""
import atexit
import functools
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


def every_language(test):
    """For a test that reads pages or data of languages a pull request's
    build may leave out (build_site.ONLY_LANGS: English and the languages a
    content pull request changed): it runs on main, which builds them all."""
    return unittest.skipIf(build_site.ONLY_LANGS, "needs every language built (OWB_ONLY_LANGS)")(test)


@functools.cache
def built_site():
    """The built site's directory, built on first use. Read it; don't change it."""
    if os.environ.get("OWB_BUILT_SITE"):
        return Path(os.environ["OWB_BUILT_SITE"]).resolve()
    out = Path(tempfile.mkdtemp(prefix="owb-site-"))
    atexit.register(shutil.rmtree, out, True)
    build_site.build(out)
    return out


def stub_chapter(other="es"):
    """(language, book, chapter) of the first chapter that has sentences in
    other but none in some language yet: that language's page there is a stub
    (build_site.chapter_stub). None once every language has every chapter.
    Found in the content, so drafting a book, or finishing a language, never
    breaks the tests that need a stub."""
    return next(((lang, p.book, p.chapter) for lang in build_site.LANGUAGES for p in build_site.passages()
                 if build_site.chapter_has(p.book, p.chapter, other)
                 and not build_site.chapter_has(p.book, p.chapter, lang)), None)


def reader_chapter(lang, book="JHN", chapter=1):
    """The address of a chapter that lang's reader shows: book chapter, or,
    where lang has no sentence of it yet (a stub page, build_site.chapter_stub),
    the first chapter it has."""
    if not build_site.chapter_has(book, chapter, lang):
        book, chapter = next((p.book, p.chapter) for p in build_site.passages()
                             if build_site.chapter_has(p.book, p.chapter, lang))
    return build_site.url(lang, f"/{book.lower()}/{chapter}/"), book


def sitemap_text(out):
    """Every page the sitemaps list: the language sitemaps that sitemap.xml
    indexes (build_site.sitemaps), read together."""
    index = (out / "sitemap.xml").read_text(encoding="utf-8")
    return "".join((out / loc.split("/")[-1]).read_text(encoding="utf-8")
                   for loc in re.findall(r"<loc>([^<]+)</loc>", index))


SHARED = re.compile(r'<script src="(/(?:chapter-data/[^"?]+|reader-[a-z]+)\.js\?v=[0-9a-f]+)"></script>')


TEXT = re.compile(r'window\.OWB_TEXTS\["([a-z]+)"\]=')


def page_data(page):
    """A chapter page's reader data as reader.js sees it: the page's own
    (owb-data) with the shared data of its chapter and language added
    (build_site.chapter_shared, reader_shared), and the text of each
    language the page loads (chapter_language_data) joined to the records."""
    data = json.loads(re.search(r'<script type="application/json" id="owb-data">(.*?)</script>', page, re.S)[1])
    loaded = {src.split("?")[0]: src for src in SHARED.findall(page)}

    def shared(text, src):
        path = src.split("?")[0]
        assert path in loaded, (src, loaded)
        # A page of the built site loads that build's copy, which may differ
        # from one made now (a test may have changed what is translated).
        if loaded[path] != src:
            text = (built_site() / path.lstrip("/")).read_text(encoding="utf-8")
        # A language's text sets window.OWB_TEXTS["es"]; the rest one name.
        m = TEXT.search(text)
        start = m.end() if m else text.index("=") + 1
        return (m[1] if m else None), json.loads(text[start:].rstrip().rstrip(";"))

    for text, src in (build_site.chapter_shared(data["book"], data["chapter"]),
                      build_site.reader_shared(data["lang"])):
        data.update(shared(text, src)[1])
    for r in data["records"]:
        r["renderings"], r["links"] = {}, {}
    # As reader.js does: each loaded language's renderings and word links,
    # and the page language's rendering decisions after the meaning ones.
    for code, src in data["texts"].items():
        if src.split("?")[0] not in loaded:
            continue
        code, text = shared(build_site.chapter_language_data(data["book"], data["chapter"], code)[0], src)
        for r in data["records"]:
            if r["id"] in text["renderings"]:
                r["renderings"][code] = text["renderings"][r["id"]]
            if r["id"] in text["links"]:
                r["links"][code] = text["links"][r["id"]]
            if code == data["lang"]:
                r["decisions"] = r["decisions"] + text["decisions"].get(r["id"], [])
    return data


def nav_menus_in(out, lang, whole=True):
    """The header's dropdown panels in lang, from the built menus-<lang>.json
    (build_site.menus_file): {key: html}, or with whole all of them as one."""
    menus = json.loads((out / f"menus-{lang}.json").read_text(encoding="utf-8"))
    return "".join(menus.values()) if whole else menus


def foot_data_in(out, lang):
    """What the built nav-<lang>.js gives the footer (build_site.footer_data):
    {"books": {code: name}, "chips": {testament: html}}."""
    script = (out / f"nav-{lang}.js").read_text(encoding="utf-8")
    return json.loads(script.split("window.OWB_FOOT=", 1)[1].split(";\n", 1)[0])
