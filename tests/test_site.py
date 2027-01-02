import hashlib
import html
import io
import json
import re
import shutil
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
from owb import crossrefs  # noqa: E402
from tests.site_build import (  # noqa: E402
    every_language,
    built_site, foot_data_in, nav_menus_in, page_data, reader_chapter, sitemap_text, stub_chapter)



class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def chapter_data(self, path="jhn/1"):
        return page_data((self.out / path / "index.html").read_text(encoding="utf-8"))

    def test_pages_exist(self):
        for rel in ("index.html", "read/index.html", "jhn/1/index.html", "php/4/index.html",
                    "about/index.html", "404.html", "style.css", "reader.js",
                    "sitemap.xml", "robots.txt", "favicon.svg"):
            self.assertTrue((self.out / rel).is_file(), rel)

    def test_poetry_keeps_its_lines_for_the_reader_only(self):
        # The reader gets the line markers to set Psalm 23 as poetry; every
        # text the build writes on one line reads them as spaces.
        data = self.chapter_data("psa/23")
        self.assertTrue(any("\\q " in r["renderings"]["en"]["B"] for r in data["records"]))
        self.assertEqual(build_site.plain("my shepherd; \\q I will never be in need."),
                         "my shepherd; I will never be in need.")
        records = build_site.load_chapter("PSA", 23)[0]
        self.assertNotIn("\\q", build_site.opening_verse(records, 23))
        page = (self.out / "psa" / "23" / "index.html").read_text(encoding="utf-8")
        head = page.split("<body", 1)[0]
        self.assertNotIn("\\q", head)

    @every_language
    def test_pronoun_control_only_where_the_language_marks_it(self):
        # Hindi has no capitals, so its text has no deity_pronoun spans and
        # the switch would change nothing; Russian and English mark them.
        def has_control(*parts):
            page = self.out.joinpath(*parts, "index.html").read_text(encoding="utf-8")
            return 'data-setting="deity_pronoun"' in page
        self.assertTrue(has_control("jhn", "3"))
        self.assertTrue(has_control("ru", "jhn", "3"))
        self.assertFalse(has_control("hi", "jhn", "3"))

    def test_account_pages_are_built_but_not_indexed(self):
        sitemap = sitemap_text(self.out)
        for name, marker in (("account", 'id="name-form"'), ("login", 'id="login-form"'),
                             ("reset-password", 'id="reset-form"'), ("handoff", 'id="handoff"')):
            page = (self.out / name / "index.html").read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex">', page)
            self.assertIn(marker, page)
            self.assertNotIn(f"/{name}/", sitemap)
        self.assertTrue((self.out / "account.js").is_file())
        login = (self.out / "login" / "index.html").read_text(encoding="utf-8")
        # Sign in, create an account, reset: one page, sign in showing first.
        self.assertIn('<span data-for="sign-in">Welcome back</span>', login)
        self.assertIn('<span data-for="sign-up" hidden>Create your account</span>', login)
        self.assertIn('id="google"', login)
        # Every page knows the API and has the header's account menu.
        for path in self.out.rglob("index.html"):
            text = path.read_text(encoding="utf-8")
            if build_site.is_moved_page(text):
                continue   # a moved page's stub only sends the reader on
            self.assertIn(f'<meta name="owb-api" content="{build_site.API_URL}">', text, path)
            lang = re.search(r'<html lang="([a-z]+)"[ >]', text)[1]
            self.assertIn(f'<a class="sign-in-btn" href="{build_site.url(lang, "/login/")}" data-login>', text, path)
            self.assertIn(f'<a class="pop-item" href="{build_site.url(lang, "/account/")}">', text, path)

    def test_handoff_page_hands_readers_to_partner_sites_in_each_language(self):
        # Logia and Evangelia share these accounts: /handoff/?site=<code> signs
        # the reader in here and sends them back (backend/logia/).
        for lang in build_site.LANGUAGES:
            page = (self.out / build_site.url(lang, "/handoff/").strip("/") / "index.html").read_text(encoding="utf-8")
            self.assertIn('<section class="auth" id="handoff">', page)
            self.assertIn(build_site.t(lang, "handoff.continue").replace("{site}", "Logia"), page)
            self.assertIn('id="handoff-text"', page)
            sites = json.loads(re.search(r'<script type="application/json" id="handoff-sites">(.*?)</script>', page)[1])
            self.assertEqual(list(sites), ["logia", "evangelia"])
            self.assertEqual(sites["evangelia"]["continue"],
                             build_site.t(lang, "handoff.continue").replace("{site}", "Evangelia"))

    @every_language
    def test_account_page_lists_the_readers_messages(self):
        page = (self.out / "es" / "account" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<section class="set-block" id="my-messages" hidden', page)
        self.assertIn(build_site.t("es", "account.messages"), page)
        # Book names in the page's language, for the verse links.
        self.assertIn("&quot;JHN&quot;: &quot;Juan&quot;", page)

    @every_language
    def test_admin_page_is_built_in_english_only_and_not_indexed(self):
        page = (self.out / "admin" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn('id="admin"', page)
        self.assertIn(build_site.asset("admin.js"), page)
        self.assertIn(build_site.asset("admin.css"), page)
        # admin-core.js before admin.js, which needs it; the sections loaded
        # when first opened by their versioned URLs, and built.
        self.assertLess(page.index(build_site.asset("admin-core.js")), page.index(build_site.asset("admin.js")))
        for module in build_site.ADMIN_MODULES:
            self.assertIn(html.escape(build_site.asset(f"admin-{module}.js")), page)
            self.assertTrue((self.out / f"admin-{module}.js").is_file())
        self.assertTrue((self.out / "admin.js").is_file())
        self.assertFalse((self.out / "es" / "admin").exists())
        self.assertNotIn(f"<loc>{build_site.SITE_URL}/admin/", sitemap_text(self.out))
        # The account menu's Admin link opens it, for anyone on the team.
        self.assertIn('<a class="pop-item admin-link" href="/admin/" hidden>',
                      (self.out / "es" / "index.html").read_text(encoding="utf-8"))

    @every_language
    def test_chapter_has_every_verse_in_order(self):
        data = self.chapter_data()
        verses = list(dict.fromkeys(v for r in data["records"] for v in r["refs"]))
        self.assertEqual(verses, [f"JHN.1.{v}" for v in range(1, 52)])
        # English for every sentence; Spanish for 1:1-18 so far, French,
        # Swahili, Vietnamese, Korean, Portuguese and Amharic (and any
        # language drafted since) for the whole chapter. The page lists the
        # languages it has, in the site's order.
        records = build_site.load_chapter("JHN", 1)[0]
        present = [lang for lang in build_site.LANGUAGES if any(lang in r["renderings"] for r in records)]
        self.assertEqual(data["languages"], present)
        self.assertEqual(list(data["texts"]), present)
        self.assertEqual(present[:8], ["en", "es", "fr", "sw", "vi", "ko", "pt", "am"])
        for lang in ("fr", "sw", "vi", "ko", "pt", "am"):
            self.assertTrue(all(lang in r["renderings"] for r in records), lang)
        # The English page has English for every sentence, which it loads.
        self.assertTrue(all("en" in r["renderings"] for r in data["records"]))

    def test_each_verse_words_are_covered_once(self):
        # A verse may hold several sentences (1:21 has five) and a sentence
        # may cross verses; together the records cover every word once.
        data = self.chapter_data()
        seen = {}
        for r in data["records"]:
            for tid in r["source"]["tokens"]:
                self.assertNotIn(tid, seen, f"{tid} in {seen.get(tid)} and {r['id']}")
                seen[tid] = r["id"]
        for vid in dict.fromkeys(v for r in data["records"] for v in r["refs"]):
            words = {t["id"] for t in data["words"][vid]}
            self.assertEqual({t for t in seen if t in words}, words, vid)

    def chapter_text(self, path):
        page = (self.out / path / "index.html").read_text(encoding="utf-8")
        text = re.search(r'<div class="text" id="text">(.*?)</div>\s*<p class="fine draft-notice">', page, re.S)
        return page, text[1]

    def test_chapter_text_is_in_the_page(self):
        # Without JavaScript the page still has the Balanced text at the
        # default settings, a span per verse as the reader draws it.
        for path in ("1ti/5", "jhn/1", "gen/1"):
            page, text = self.chapter_text(path)
            data = self.chapter_data(path)
            verses = [str(build_site.refs.parse(v).verse) for v in
                      dict.fromkeys(v for r in data["records"] for v in r["refs"])]
            self.assertEqual(list(dict.fromkeys(re.findall(r'data-v="([^"]+)"', text))), verses, path)
            # A verse with a page of its own has its number as a link to it.
            self.assertEqual(re.findall(r"<sup>(?:<a [^>]*>)?([^<]+)(?:</a>)?</sup>", text), verses, path)
            self.assertNotIn("{{", text)
            self.assertNotIn("\\v ", text)
            for r in data["records"]:
                default = build_site.markup.render(r["renderings"]["en"]["B"])
                first = build_site.markup.VERSE.split(default)[0].strip()
                self.assertIn(html.escape(first, quote=False), text, r["id"])
                self.assertIn(f'data-record="{r["id"]}"', text)
            for heading in data["headings"].values():
                shown = html.escape(build_site.markup.render(heading["en"]), quote=False)
                # Each heading carries its section's address (#s16).
                self.assertRegex(text, rf'<h2 class="section-head" id="s[\d-]+">{re.escape(shown)}</h2>')
            self.assertIn("<noscript>", page)
            self.assertIn(build_site.t("en", "reader.noscript", level="Balanced"), page)
        self.assertIn('<sup class="fn" aria-hidden="true"><span class="fn-mark">a</span></sup>',
                      self.chapter_text("1ti/5")[1])

    def test_chapter_text_falls_back_to_english(self):
        # A sentence not yet in the page's language is shown in English, in
        # grey, under the notice that says so.
        for lang in build_site.LANGUAGES:
            for p in build_site.passages():
                missing = [r for r in p.records if lang not in r["renderings"]]
                # A chapter with no sentence in lang is a stub page instead.
                if not missing or len(missing) == len(p.records):
                    continue
                page, text = self.chapter_text(build_site.url(lang, p.url).strip("/"))
                self.assertRegex(text, r'class="verse fallback" id="v\d+" lang="en" data-v=')
                self.assertIn(f'data-record="{missing[0]["id"]}"', text)
                self.assertNotIn('id="partial" hidden', page)
                return
        self.skipTest("every chapter is in every language")

    def test_disputed_passage_is_set_apart_in_the_text(self):
        _, text = self.chapter_text("jhn/8")
        block = re.search(r'<div class="disputed-block"><div class="disputed-note">.*?</div>(.*?)</div>', text, re.S)
        self.assertIsNotNone(block)
        self.assertIn('data-v="7:53"', block[1])
        self.assertIn('data-v="11"', block[1])
        self.assertNotIn('data-v="12"', block[1])
        # The note links the article that tells the passage's story.
        self.assertIn('class="disputed-article" href="/articles/the-woman-caught-in-adultery/"', text)

    def test_marks_later_endings_are_set_apart(self):
        # Mark's short ending follows 16:8 in the same verse, so the passage
        # starts at a sentence: 16:8 itself stays in the text.
        _, text = self.chapter_text("mrk/16")
        block = re.search(r'<div class="disputed-block"><div class="disputed-note">(.*?)</div>(.*?)</div>', text, re.S)
        self.assertIsNotNone(block)
        self.assertIn("end at 16:8", block[1])
        self.assertIn('href="/articles/the-ending-of-mark/"', block[1])
        self.assertIn('data-record="MRK.16.8.s2"', block[2])
        self.assertIn('data-record="MRK.16.20.s1"', block[2])
        self.assertNotIn('data-record="MRK.16.8.s1"', block[2])
        self.assertFalse(build_site.disputed("MRK.16.8"))
        self.assertTrue(build_site.disputed("MRK.16.9"))
        # A manuscript-reading footnote links the article on how manuscripts differ.
        data = self.chapter_data("mrk/16")
        self.assertEqual(data["variants"]["url"], "/articles/when-manuscripts-disagree/")

    @every_language
    def test_chapter_pages_carry_linked_data(self):
        for path, source in (("1ti/5", "SBLGNT"), ("gen/1", "Open Scriptures Hebrew Bible"),
                             ("es/jhn/1", "SBLGNT")):
            page = (self.out / path / "index.html").read_text(encoding="utf-8")
            raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)[1]
            data = json.loads(raw)
            self.assertEqual(data["@type"], "Chapter")
            self.assertEqual(data["url"], build_site.SITE_URL + "/" + path + "/")
            self.assertEqual(data["inLanguage"], "es" if path.startswith("es/") else "en")
            # Part of its book, which is part of the Bible.
            self.assertEqual(data["isPartOf"]["@type"], "Book")
            self.assertEqual(data["isPartOf"]["isPartOf"]["name"], "Open Word Bible")
            self.assertEqual(data["license"], "https://creativecommons.org/publicdomain/zero/1.0/")
            # Nothing is reviewed yet.
            self.assertEqual(data["creativeWorkStatus"], "Draft")
            self.assertIn(source, data["isBasedOn"]["name"])
            self.assertEqual(data["translationOfWork"], data["isBasedOn"])
        # Nothing in it can close its script element.
        records = build_site.load_chapter("1TI", 5)[0]
        title = "</script><script>alert(1)</script>"
        script = build_site.chapter_ld(records, "1TI", 5, title)
        self.assertEqual(script.count("</"), 1)
        self.assertEqual(json.loads(script[script.index(">") + 1:-len("</script>")])["name"], title)

    @every_language
    def test_links_to_a_chapter_stub_are_not_followed(self):
        # John 3 as if Urdu did not have it yet: its page there would be a stub
        # (chapter_stub). Set here, so that the test holds when every language
        # is complete.
        has = build_site.chapter_has
        with mock.patch.object(build_site, "chapter_has",
                               lambda book, chapter, lang: lang != "ur" and has(book, chapter, lang)):
            page = build_site.page("en", "John 3", "<p>Body</p>", path="/jhn/3/")
        self.assertIn('<a href="/ur/jhn/3/" hreflang="ur" data-lang="ur" rel="nofollow">', page)
        self.assertRegex(page, r'<a href="/es/jhn/3/" hreflang="es" data-lang="es"[^>]*>')
        self.assertNotRegex(page, r'<a href="/es/jhn/3/"[^>]*rel="nofollow"')

    @every_language
    def test_a_built_page_does_not_follow_its_links_to_stubs(self):
        # The same in the built site, for a chapter some language still lacks.
        if stub := stub_chapter():  # None once every language is complete
            lang, book, chapter = stub
            at = f"{book.lower()}/{chapter}"
            page = (self.out / book.lower() / str(chapter) / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<a href="/{lang}/{at}/" hreflang="{lang}" data-lang="{lang}" rel="nofollow">', page)
            self.assertNotRegex(page, rf'<a href="/es/{at}/"[^>]*rel="nofollow"')

    def test_footer_counts_the_books_not_started(self):
        # The chips come from nav-en.js (footer_data); the page has a list for each
        # testament. Chapter pages have the slim footer without the list.
        page = (self.out / "about" / "index.html").read_text(encoding="utf-8")
        chapter = (self.out / "1ti" / "5" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-foot-chips=', chapter)
        # Without scripts the list has each book as a plain link.
        self.assertIn('<ul class="book-chips" data-foot-chips="old_testament">'
                      '<li><a class="book-chip" href="/gen/">Genesis</a></li>', page)
        index = foot_data_in(self.out, "en")["chips"]["old_testament"]
        ot = build_site.refs.OT_CODES
        have = {b for b, _ in build_site.books("en")}
        missing = [code for code in ot if code not in have]
        for code in ot:
            self.assertEqual(f'>{build_site.BOOK_NAMES[code]["en"]}<' in index,
                             code in have or len(missing) == 1, code)
        if len(missing) > 1:
            self.assertIn(f'href="/read/">{build_site.t("en", "footer.not_started", n=len(missing))}</a>', index)

    def notes_section(self, path):
        page = (self.out / path / "index.html").read_text(encoding="utf-8")
        return re.search(r'<section class="notes" id="notes"[^>]*>(.*?)</section>', page, re.S)[1]

    @every_language
    def test_footnotes_are_in_the_page(self):
        # Without JavaScript (and for crawlers) the footnotes the text's
        # letters point to are listed under it, as the reader first lists them.
        for path, book, chapter, lang in (("jhn/3", "JHN", 3, "en"), ("jhn/8", "JHN", 8, "en"),
                                          ("fr/jhn/3", "JHN", 3, "fr")):
            text = self.chapter_text(path)[1]
            notes = self.notes_section(path)
            marks = re.findall(r'<span class="fn-mark">([a-z]+)</span>', text)
            self.assertTrue(marks, path)
            self.assertEqual(re.findall(r'<span class="note-mark">([a-z]+)</span>', notes), marks, path)
            records = build_site.load_chapter(book, chapter)[0]
            r, d = next((r, d) for r in records for d in build_site.footnote_decisions(r, lang))
            translated = build_site.page_notes(records, lang).get(r["id"], {}).get(d["id"])
            self.assertIn(f'<span class="note-text">{build_site.note_html(d, lang, translated)}</span>', notes)
            self.assertIn(html.escape(build_site.markup.render((translated or d)["choice"]), quote=False), notes)
            self.assertNotIn("{{", notes)
        # A note spans chapters as the reader's verse ranges do.
        self.assertIn('<span class="note-ref">7:53–8:1</span>', self.notes_section("jhn/8"))
        # English notes are English: nothing on an English page says so.
        self.assertNotIn('lang="en"', self.notes_section("jhn/3"))

    def test_untranslated_note_falls_back_to_english(self):
        # Meaning notes are written in English; another language's page shows
        # the English where a note is not translated, and says it is English.
        # Built from John 3 with French notes patched to cover only one of
        # its notes, so it doesn't depend on which languages lack notes.
        records = build_site.load_chapter("JHN", 3)[0]
        meaning = [(r, d) for r in records for d in build_site.footnote_decisions(r, "fr")
                   if d["layer"] == "meaning"]
        self.assertGreaterEqual(len(meaning), 2)
        (r1, d1), (r2, d2) = meaning[:2]
        fake = {r1["id"]: {d1["id"]: {"choice": "TRADUIT", "alternatives": [], "reason": "raison"}}}
        with mock.patch.object(build_site, "book_notes", return_value=fake):
            section = build_site.chapter_notes(records, 3, "fr")
        notes = [(r["id"], d["id"]) for r in records for d in build_site.footnote_decisions(r, "fr")]
        listed = re.findall(r"<li>.*?</li>", section, re.S)
        self.assertEqual(len(listed), len(notes))
        items = dict(zip(notes, listed))
        english = html.escape(build_site.markup.render(d2["choice"]), quote=False)
        self.assertIn(f'<span class="note-text"><span lang="en">{english}</span>',
                      items[r2["id"], d2["id"]])
        # The translated one is in French, and not marked English.
        self.assertIn('<span class="note-text">TRADUIT', items[r1["id"], d1["id"]])
        self.assertNotIn('lang="en"', items[r1["id"], d1["id"]].split('class="note-article"')[0])

    def test_built_page_marks_an_untranslated_note_english(self):
        # The same on a real page of the built site, if one has a meaning
        # note not yet translated into its language.
        for lang in build_site.LANGUAGES:
            if lang == "en":
                continue
            for book, chapters in build_site.books(lang):
                for p in chapters:
                    records = build_site.load_chapter(book, p.chapter)[0]
                    translated = build_site.page_notes(records, lang)
                    for r in records:
                        for d in build_site.footnote_decisions(r, lang):
                            if d["layer"] != "meaning" or translated.get(r["id"], {}).get(d["id"]):
                                continue
                            path = build_site.url(lang, p.url).strip("/")
                            english = html.escape(build_site.markup.render(d["choice"]), quote=False)
                            ltr = ' dir="ltr"' if lang in build_site.owb_languages.RTL else ""
                            self.assertIn(f'<span class="note-text"><span lang="en"{ltr}>{english}</span>',
                                          self.notes_section(path), path)
                            return
        self.skipTest("every meaning note is translated on every page; "
                      "test_untranslated_note_falls_back_to_english covers the fallback")

    def test_footnote_text_follows_the_reader(self):
        # build_site.note_html() writes what reader.js's noteText() writes.
        d = {"layer": "meaning", "category": "lexical", "choice": "from above",
             "alternatives": ["again", "anew"], "uncertain": True}
        self.assertEqual(build_site.note_html(d, "en"), "from above. Or: again; anew (Uncertain).")
        self.assertEqual(build_site.note_html({**d, "uncertain": False}, "en"),
                         "from above. Also considered: again; anew.")
        self.assertEqual(build_site.note_html({**d, "category": "text_variant", "uncertain": False}, "en"),
                         "from above. Other manuscripts: again; anew.")
        self.assertEqual(build_site.note_html({**d, "alternatives": []}, "fr"),
                         '<span lang="en">from above</span> (Incertain).')
        reader = (self.out / "reader.js").read_text(encoding="utf-8")
        self.assertIn('text += ". " + t(label) + alts.join("; ");', reader)
        self.assertIn('if (d.uncertain) text += " (" + t("uncertain") + ")";', reader)

    def test_status_counts_count_the_records(self):
        counts = build_site.status_counts()
        records = build_site._all_records()
        self.assertEqual(counts["all"], len(records))
        approved = sum(r["status"] in build_site.APPROVED for r in records)
        self.assertEqual(counts["approved"], approved)
        for code, n in counts["languages"].items():
            self.assertEqual(n, sum(code in r["renderings"] for r in records), code)

    def test_there_is_no_status_page(self):
        # The translation status page was removed: nothing builds or links to it.
        sitemap = sitemap_text(self.out)
        self.assertNotIn("/about/status/", sitemap)
        for lang in build_site.LANGUAGES:
            path = build_site.url(lang, "/about/status/")
            self.assertFalse((self.out / path.strip("/")).exists(), path)
            for page in ("/", "/download/", "/for/seekers/"):
                text = (self.out / build_site.url(lang, page).strip("/") / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("/about/status/", text, (lang, page))

    @every_language
    def test_downloads_are_built_for_every_language_and_level(self):
        records = build_site._all_records()
        languages = build_site.status_counts()["languages"]
        built = build_site.downloads()
        # And Bible software modules at Balanced (SWORD only where osis2mod is).
        module_formats = [fmt for fmt in build_site.modules.MODULE_FORMATS
                          if fmt != "sword" or shutil.which("osis2mod")]
        self.assertEqual(set(built), {(lang, level, fmt) for lang in languages for level in "LBR"
                                      for fmt in build_site.DOWNLOAD_FORMATS}
                         | {(lang, "B", fmt) for lang in languages for fmt in module_formats})
        # Each zip holds its text, the manifest, a README and the licence.
        name, data, manifest = built["en", "B", "usfm"]
        self.assertEqual(name, "owb-en-b-usfm.zip")
        listing, released = build_site.download_listing()
        if not released:
            self.assertEqual((self.out / "downloads" / name).read_bytes(), data)
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn("43-JHN.usfm", z.namelist())
        # English numbering, applied once: no verse number twice in a
        # chapter (renumbering the site's reader-numbered records again put
        # Exodus 8:25-28 at 8:29-32 twice, and import_usfm refused the file).
        for book in [n for n in z.namelist() if n.endswith(".usfm")]:
            seen, chapter = set(), 0
            for line in z.read(book).decode().splitlines():
                if line.startswith("\\c "):
                    chapter = int(line.split()[1])
                for number in re.findall(r"\\v (\d+)", line):
                    self.assertNotIn((chapter, number), seen, (book, chapter, number))
                    seen.add((chapter, number))
        self.assertIn("CC0", z.read("LICENSE").decode())
        self.assertIn("AI-assisted", z.read("README.txt").decode())
        self.assertEqual(json.loads(z.read("manifest.json")), manifest)
        name, data, manifest = built["fr", "R", "json"]
        self.assertEqual(name, "owb-fr-r-json.zip")
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(sorted(z.namelist()), ["LICENSE", "README.txt", "manifest.json", "owb-fr-r.json"])
        self.assertEqual(json.loads(z.read("owb-fr-r.json"))["manifest"], manifest)
        # The manifest counts statuses and lists what isn't translated yet.
        self.assertEqual(manifest["licence"], "CC0 1.0 Universal (public domain dedication)")
        self.assertEqual(sum(manifest["status"].values()),
                         sum(1 for r in records if "R" in r["renderings"].get("fr", {})))
        self.assertEqual(manifest["missing"]["count"], len(manifest["missing"]["verses"]))
        # Editions with gaps list them by book too. Since 2026-11-12 every
        # language has every verse, so there may be no gaps left anywhere.
        for _, _, m in built.values():
            self.assertEqual(sum(m["missing"]["by_book"].values()), m["missing"]["count"])
            self.assertEqual(m["missing"]["count"], len(m["missing"]["verses"]))
        self.assertEqual(built["en", "L", "json"][2]["missing"]["count"], 0)
        # The page lists every file, in every site language, and the footer
        # links it. Published as a release (build_site.DOWNLOADS_RELEASE),
        # the files are linked there and not built into the site.
        if released:
            self.assertFalse((self.out / "downloads").exists())
        for lang in build_site.LANGUAGES:
            path = build_site.url(lang, "/download/")
            page = (self.out / path.strip("/") / "index.html").read_text(encoding="utf-8")
            for name, _, href, _ in listing.values():
                self.assertEqual(href, f"{build_site.DOWNLOADS_RELEASE}/{name}" if released else f"/downloads/{name}")
                self.assertIn(f'href="{href}" download', page)
            self.assertIn(f'href="{path}"', (self.out / build_site.url(lang, "/").strip("/") / "index.html")
                          .read_text(encoding="utf-8"))
        # The service worker never keeps them.
        self.assertIn('"/downloads/"', (self.out / "sw.js").read_text(encoding="utf-8"))

    def ld(self, path, kind):
        page = (self.out / path / "index.html").read_text(encoding="utf-8")
        found = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page)]
        return next((d for d in found if d["@type"] == kind), None)

    @every_language
    def test_articles_and_the_dataset_have_linked_data(self):
        article = self.ld("articles/showing-the-work", "Article")
        self.assertEqual(article["url"], build_site.SITE_URL + "/articles/showing-the-work/")
        self.assertEqual(article["author"]["@type"], "Organization")
        self.assertRegex(article["datePublished"], r"^\d{4}-\d\d-\d\d$")
        self.assertEqual(self.ld("fr/articles/showing-the-work", "Article")["inLanguage"], "fr")
        dataset = self.ld("about", "Dataset")
        self.assertEqual(dataset["license"], build_site.CC0_URL)
        self.assertIn("own licences", dataset["description"])
        self.assertTrue(dataset["distribution"][0]["contentUrl"].startswith(build_site.GITHUB_URL))
        self.assertIsNone(self.ld("fr/about", "Dataset"))
        self.assertEqual(self.ld("jhn/3", "Chapter")["license"], build_site.CC0_URL)

    def test_book_pages_introduce_the_books_that_have_one(self):
        sitemap = sitemap_text(self.out)
        intros = sorted(p.stem for p in build_site.INTROS.glob("*.md"))
        self.assertTrue(intros)
        for book in intros:
            path = self.out / book.lower() / "index.html"
            page = path.read_text(encoding="utf-8")
            self.assertIn(f"<h1>{build_site.BOOK_NAMES[book]['en']}</h1>", page)
            self.assertIn(build_site.catalog("en")["book_page"]["draft"], page)
            self.assertNotIn("{{", page)
            self.assertIn(f"<loc>{build_site.SITE_URL}/{book.lower()}/</loc>", sitemap)
            # Every chapter in the outline, each with its section headings.
            chaps = dict(build_site.books("en"))[book]
            self.assertEqual(re.findall(r'<li><a href="/[a-z0-9]+/(\d+)/">', page), [str(p.chapter) for p in chaps])
            for href in re.findall(r'href="(/[^"#?]*)', page):
                target = self.out / href.lstrip("/")
                self.assertTrue(target.is_file() or (target / "index.html").is_file(), (book, href))
            # Only in the languages the introduction is written in.
            for lang in build_site.LANGUAGES:
                if lang != "en" and not build_site.load_intro(book, lang):
                    self.assertFalse((self.out / lang / book.lower() / "index.html").exists(), (lang, book))
            # Its chapters and the Read page lead to it.
            first = (self.out / book.lower() / str(chaps[0].chapter) / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'class="chap-book" href="/{book.lower()}/"', first)
            read = (self.out / "read" / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<a class="book-page-link" href="/{book.lower()}/">', read)
            llms = (self.out / "llms.txt").read_text(encoding="utf-8")
            self.assertIn(f"({build_site.SITE_URL}/{book.lower()}/)", llms)

    def test_intros_type_no_greek_or_hebrew(self):
        for path in sorted(build_site.INTROS.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for script, (pattern, _) in build_site.validate._SCRIPTS.items():
                self.assertEqual(pattern.findall(text), [], f"{path.name}: {script} typed by hand")

    @every_language
    def test_chapters_have_a_breadcrumb_trail(self):
        def trail(path):
            return [(i["name"], i["item"]) for i in self.ld(path, "BreadcrumbList")["itemListElement"]]

        site = build_site.SITE_URL
        self.assertEqual(trail("php/2"), [("Open Word Bible", site + "/"), ("Read", site + "/read/"),
                                          ("The letters of the New Testament", site + "/books/letters/"),
                                          ("Philippians", site + "/php/"), ("Philippians 2", site + "/php/2/")])
        self.assertEqual(trail("fr/php/2")[-1][1], site + "/fr/php/2/")
        # A book without a page in a language goes straight from Read to the
        # chapter. Every English book has an introduction, so look for one
        # in any language.
        missing = [(lang, b, c) for lang in build_site.LANGUAGES for b, c in build_site.books(lang)
                   if lang not in build_site.book_languages(b)]
        if missing:
            lang, book, chaps = missing[0]
            code, first = book.lower(), chaps[0].chapter
            path = f"{code}/{first}" if lang == "en" else f"{lang}/{code}/{first}"
            title = build_site.chapter_name(chaps[0].records, book, first, lang)
            self.assertEqual(len(trail(path)), 4)
            self.assertEqual(trail(path)[-1], (title, f"{site}/{path}/"))
            page = (self.out / path / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'class="chap-book" href="{build_site.url(lang, "/read/#" + code)}"', page)

    def test_testaments_and_parts_have_hubs(self):
        def page(rel):
            return (self.out / rel / "index.html").read_text(encoding="utf-8")

        gospels = page("books/gospels")
        self.assertIn("<title>The four Gospels · Open Word Bible</title>", gospels)
        for book in ("mat", "mrk", "luk", "jhn"):
            self.assertIn(f'href="/{book}/"', gospels)
        self.assertIn('"@type":"CollectionPage"', gospels)
        self.assertIn('href="/books/new-testament/"', gospels)
        self.assertIn('class="part-tag" href="/books/gospels/"', page("jhn"))
        self.assertIn('<a href="/books/old-testament/">', page("read"))

    def test_readable_book_addresses_are_files(self):
        def page(rel):
            return (self.out / rel / "index.html").read_text(encoding="utf-8")

        if build_site.WORKER_PAGES:
            self.skipTest("the Worker answers these")
        for rel, to in (("john/3", "/jhn/3/"), ("1-corinthians/13", "/1co/13/"), ("psalm/23", "/psa/23/"),
                        ("john", "/jhn/")):
            self.assertIn(f'<meta http-equiv="refresh" content="0; url={to}">', page(rel), rel)
        self.assertIn("<title>John 3 · Open Word Bible</title>", page("john/3"))
        self.assertFalse((self.out / "1corinthians").exists())
        self.assertNotIn("/john/3/", sitemap_text(self.out))

    def test_llms_txt_describes_the_site(self):
        text = (self.out / "llms.txt").read_text(encoding="utf-8")
        counts = build_site.status_counts()
        self.assertTrue(text.startswith("# Open Word Bible\n\n> "))
        self.assertIn(f"{counts['all']:,} sentences are drafted and {counts['approved']:,} are reviewed", text)
        self.assertNotIn("/about/status/", text)
        self.assertIn(f"({build_site.SITE_URL}/articles/showing-the-work/)", text)

    def test_chapter_has_a_notes_section(self):
        page = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="notes"', page)
        self.assertIn("Tap a small letter to read its footnote", page)
        reader = (self.out / "reader.js").read_text(encoding="utf-8")
        # Alternatives a decision set aside are never offered as possible.
        self.assertIn('d.uncertain ? "fn_or" : "also"', reader)

    def test_read_page_lists_every_passage(self):
        read = (self.out / "read" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/jhn/1/"', read)
        self.assertIn('href="/php/4/"', read)
        # Every chapter has its pill; the chapters' cards and first verses
        # are on the book pages, which kept /read/ from weighing 1.2 MB.
        for _book, chaps in build_site.books():
            for p in chaps:
                self.assertIn(f'href="{p.url}"', read)
        self.assertNotIn('class="a-card p-card"', read)
        self.assertLess(len(read.encode()), 400_000)

    def test_a_sentence_across_a_chapter_break_is_on_both_pages(self):
        # John 7:53-8:1 is one sentence. It opens the bracketed, disputed
        # passage 7:53-8:11 with "[" and the note on the manuscripts, so John
        # 8 needs it as much as John 7 does.
        seven, eight = self.chapter_data("jhn/7"), self.chapter_data("jhn/8")
        self.assertEqual(seven["records"][-1]["id"], "JHN.7.53.s1")
        first = eight["records"][0]
        self.assertEqual(first["id"], "JHN.7.53.s1")
        self.assertTrue(first["renderings"]["en"]["B"].startswith("["))
        self.assertTrue(any(d["category"] == "text_variant" and d["footnote"] for d in first["decisions"]))
        self.assertEqual(eight["title"], "John 8")
        names = {p.chapter: (p.name, p.complete) for p in build_site.passages() if p.book == "JHN"}
        self.assertEqual(names[7], ("John 7", True))
        self.assertEqual(names[8], ("John 8", True))
        # Counted once on the home page.
        ids = [r["id"] for r in build_site.all_records()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_cards_quote_the_first_verse_outside_a_disputed_passage(self):
        records = build_site.load_chapter("JHN", 8)[0]
        self.assertEqual(build_site.opening(records, 8)[1], "JHN.8.12")
        self.assertIn("I am the light of the world", build_site.opening_verse(records, 8))
        records = build_site.load_chapter("JHN", 7)[0]
        self.assertEqual(build_site.opening(records, 7)[1], "JHN.7.1")

    def test_sentence_records_split_a_verse(self):
        data = self.chapter_data("php/4")
        five = [r for r in data["records"] if r["refs"] == ["PHP.4.5"]]
        self.assertEqual([r["id"] for r in five], ["PHP.4.5.s1", "PHP.4.5.s2"])
        self.assertFalse(set(five[0]["source"]["tokens"]) & set(five[1]["source"]["tokens"]))

    def test_pages_have_canonical_urls_and_a_sitemap(self):
        sitemap = sitemap_text(self.out)
        for path in ("", "read/", "about/", "jhn/1/", "php/4/"):
            url = f"{build_site.SITE_URL}/{path}"
            self.assertIn(f"<loc>{url}</loc>", sitemap)
            page = (self.out / path / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<link rel="canonical" href="{url}">', page)
        self.assertNotIn("canonical", (self.out / "404.html").read_text(encoding="utf-8"))
        robots = (self.out / "robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {build_site.SITE_URL}/sitemap.xml", robots)
        self.assertTrue((self.out / "favicon.svg").is_file())

    def test_search_engines_and_ai_tools_may_read_everything(self):
        robots = (self.out / "robots.txt").read_text(encoding="utf-8")
        # Only the Worker's own data is kept out (build_site.WORKER_PAGES).
        # SEO tools' crawlers are the one group kept out (SEO_TOOL_CRAWLERS).
        kept_out = ["Disallow: /", "Disallow: /_worker/"] if build_site.WORKER_PAGES else ["Disallow: /"]
        self.assertEqual(re.findall(r"Disallow: \S*", robots), kept_out)
        seo = robots.split("# SEO tools' crawlers")[1].split("\n\n")[0]
        self.assertIn("User-agent: AhrefsBot\n", seo)
        for bot in build_site.CRAWLERS:
            self.assertNotIn(f"User-agent: {bot}\n", seo)
        for bot in ("GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Google-Extended"):
            self.assertIn(f"User-agent: {bot}\n", robots)
        self.assertIn("User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=yes\nAllow: /\n", robots)

    def test_search_pages_are_not_listed(self):
        page = (self.out / "search" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r'<meta name="robots" content="noindex[^"]*">')
        self.assertNotIn("/search/</loc>", sitemap_text(self.out))

    def test_home_page_names_the_site_and_its_search(self):
        home = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta property="og:type" content="website">', home)
        site = json.loads(re.search(r'<script type="application/ld\+json">(\{"@context":"https://schema.org",'
                                    r'"@type":"WebSite".*?)</script>', home)[1])
        self.assertEqual(site["potentialAction"]["target"]["urlTemplate"],
                         f"{build_site.SITE_URL}/search/?q={{search_term_string}}")

    def test_each_verse_has_an_anchor(self):
        chapter = (self.out / "jhn" / "3" / "index.html").read_text(encoding="utf-8")
        text = chapter[chapter.index('id="text"'):]
        ids = re.findall(r'<span class="verse[^"]*" id="(v[^"]+)"', text)
        self.assertIn("v16", ids)
        self.assertEqual(len(ids), len(set(ids)))

    @every_language
    def test_words_have_pages_of_their_own_in_english(self):
        entries = build_site.word_entries()
        lemma = next(lm for lm, e in entries.items() if e["lang"] == "grc" and e["s"].lstrip("0") == "26")
        path = build_site.word_path(lemma)
        self.assertEqual(path, "/word/g26-agape/")
        page = (self.out / path.strip("/") / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'<h1 id="word-title" lang="grc">{lemma}</h1>', page)
        self.assertIn("G26", page)
        self.assertIn('<a class="use" href="/', page)
        self.assertIn('<meta name="robots" content="noindex, follow">', page)
        self.assertIn('"@type":"DefinedTerm"', page)
        # web/word.js adds the word list to it, and the ?w= page leads to it.
        data = json.loads(re.search(r'id="word-data">(.*?)</script>', page)[1])
        self.assertEqual(data["lemma"], lemma)
        shard = json.loads((self.out / "words" / f"{build_site.word_shard(lemma)}.json").read_text(encoding="utf-8"))
        self.assertEqual(shard[lemma]["p"], path)
        # Built and linked, but not indexed (build_site.in_core).
        sitemap = sitemap_text(self.out)
        self.assertNotIn(f"<loc>{build_site.SITE_URL}{path}</loc>", sitemap)
        # In a word-linked language (Japanese) it has a page saying how that
        # text renders it; elsewhere, none (build_site.word_page_languages).
        self.assertFalse((self.out / "es" / path.strip("/") / "index.html").exists())
        ja = (self.out / "ja" / path.strip("/") / "index.html").read_text(encoding="utf-8")
        top = entries[lemma]["r"]["ja"][0][0]
        self.assertIn(f'>{html.escape(top)}</a>', ja)
        self.assertNotIn(f"<loc>{build_site.SITE_URL}/ja{path}</loc>", sitemap)
        greek = (self.out / "ja" / "word" / "greek" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'href="/ja{path}"', greek)
        # A word found fewer than WORD_INDEX_MIN times has a page, but not one
        # Google is asked to index.
        uncommon = next(lm for lm, e in entries.items()
                        if build_site.word_has_page(e) and not build_site.word_indexed(e))
        page = (self.out / build_site.word_path(uncommon).strip("/") / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex, follow">', page)
        self.assertNotIn(f"<loc>{build_site.SITE_URL}{build_site.word_path(uncommon)}</loc>", sitemap)
        # A rare word has no page; its list links its ?w= page.
        rare = next(lm for lm, e in entries.items() if not build_site.word_has_page(e))
        self.assertNotIn("p", json.loads((self.out / "words" / f"{build_site.word_shard(rare)}.json")
                                         .read_text(encoding="utf-8"))[rare])

    def test_every_word_is_in_its_languages_list(self):
        entries = build_site.word_entries()
        for language, name in build_site.WORD_INDEX_NAMES.items():
            listed, n = "", 1
            while (index := self.out / "word" / name / ("" if n == 1 else str(n)) / "index.html").exists():
                listed += index.read_text(encoding="utf-8")
                n += 1
            words = [lm for lm, e in entries.items() if e["lang"] == language]
            self.assertTrue(words)
            for lm in words:
                self.assertIn(f">{html.escape(lm)}</span>", listed, lm)
        word = (self.out / "word" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/word/greek/"', word)

    def test_verses_with_a_footnoted_question_have_a_page_in_english(self):
        votd = build_site.verse_of_the_day_ids()
        vid = next(v for v in build_site.verse_page_ids() if v not in votd)
        path = build_site.verse_page_url(vid).strip("/")
        self.assertTrue((self.out / path / "index.html").is_file(), vid)
        self.assertFalse((self.out / "fr" / path / "index.html").exists(), vid)
        page = (self.out / path / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="verse-decisions"', page)

    def test_google_is_asked_to_index_a_small_core(self):
        # About 730 English pages and about 120 in each other language
        # (build_site.in_core); every other page is built, noindex and
        # names no hreflang links.
        listed = re.findall(r"<loc>https://openwordbible\.org([^<]*)</loc>", sitemap_text(self.out))
        english = [p for p in listed if not re.match(r"/[a-z]{2}/", p)]
        self.assertLess(len(english), 950)
        self.assertGreater(len(english), 650)
        self.assertNotIn("/word/g26-agape/", listed)
        self.assertNotIn("/jhn/3/literal/", listed)
        self.assertIn("/psa/23/", listed)
        self.assertNotIn("/oba/1/", listed)
        page = (self.out / "oba" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex, follow">', page)
        self.assertNotIn('<link rel="alternate" hreflang=', page)
        page = (self.out / "psa" / "23" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="canonical" href="https://openwordbible.org/psa/23/">', page)
        if "es" in build_site.LANGUAGES:
            self.assertIn("/es/psa/23/", listed)
            self.assertIn('<link rel="alternate" hreflang="es" href="https://openwordbible.org/es/psa/23/">', page)
            spanish = [p for p in listed if p.startswith("/es/")]
            self.assertLess(len(spanish), 130)

    def test_indexnow_key_and_page_fingerprints(self):
        from indexnow import KEY, MANIFEST
        self.assertEqual((self.out / f"{KEY}.txt").read_text(encoding="utf-8"), KEY)
        marks = json.loads((self.out / MANIFEST).read_text(encoding="utf-8"))
        self.assertIn("/jhn/3/", marks)
        # A word's page is built but not indexed (build_site.in_core).
        self.assertNotIn("/word/g26-agape/", marks)
        self.assertNotIn("/search/", marks)
        # Every page the sitemaps list, and nothing else: but the pages the
        # Worker draws, which are not files (build_site.WORKER_PAGES).
        listed = {p for p in re.findall(r"<loc>https://openwordbible\.org([^<]*)</loc>", sitemap_text(self.out))
                  if p in marks or not build_site.worker_draws(p)}
        self.assertEqual(set(marks), listed)

    @every_language
    def test_named_passages_have_pages_and_addresses_by_name(self):
        prayer = next(p for p in build_site.NAMED_PASSAGES if p["id"] == "lords-prayer")
        page = (self.out / "mat/6/9-13/index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>The Lord&#x27;s Prayer</h1>", page)
        self.assertIn('<link rel="canonical" href="https://openwordbible.org/mat/6/9-13/">', page)
        self.assertIn("<title>주기도문", (self.out / "ko/mat/6/9-13/index.html").read_text(encoding="utf-8"))
        chapter = (self.out / "mat/6/index.html").read_text(encoding="utf-8")
        self.assertIn(f'href="{build_site.passage_url(prayer)}"', chapter)
        for p in build_site.NAMED_PASSAGES:
            # Its address by name is a page that sends the reader on.
            stub = (self.out / p["id"] / "index.html").read_text(encoding="utf-8")
            self.assertTrue(build_site.is_moved_page(stub), p["id"])
            self.assertIn(f'content="0; url={build_site.passage_url(p)}"', stub)
            # Every verse of the range is in the passage's chapter.
            self.assertTrue(all(build_site.verse_records(v) for v in build_site.passage_vids(p)), p["id"])

    def test_an_english_chapter_has_an_interlinear_page(self):
        page = (self.out / "jhn/1/interlinear/index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>John 1 Greek interlinear</h1>", page)
        _, words = build_site.load_chapter("JHN", 1)
        self.assertIn(f'<span class="iw-g" lang="grc">{words["JHN.1.1"][0]["text"]}</span>', page)
        self.assertIn('href="/jhn/1/interlinear/"', (self.out / "jhn/1/index.html").read_text(encoding="utf-8"))
        self.assertIn("Hebrew interlinear", (self.out / "gen/1/interlinear/index.html").read_text(encoding="utf-8"))
        self.assertFalse((self.out / "es/jhn/1/interlinear").exists())

    @every_language
    def test_topics_have_pages_in_the_languages_that_name_them(self):
        page = (self.out / "topics/anxiety/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>Bible verses about anxiety: what the Bible says · Open Word Bible</title>", page)
        self.assertIn('<link rel="canonical" href="https://openwordbible.org/topics/anxiety/">', page)
        self.assertIn(html.escape(build_site.verse_levels("PHP.4.6", "en")["B"], quote=False), page)
        self.assertIn(build_site.catalog("en")["topics"]["draft"], page)
        self.assertTrue((self.out / "es/topics/anxiety/index.html").exists())
        for code in set(build_site.LANGUAGES) - {"en", *build_site.topic_languages("anxiety")}:
            self.assertFalse((self.out / code / "topics/anxiety/index.html").exists(), code)
        self.assertGreaterEqual(len(build_site.TOPICS), 150)
        self.assertEqual(build_site.topic_text("ru", "page_title", "одиночестве"), "Что Библия говорит об одиночестве")
        self.assertIn('href="/topics/anxiety/"', (self.out / "topics/index.html").read_text(encoding="utf-8"))
        # A passage with a named page of its own links there.
        self.assertIn('href="/mat/6/25-34/"', page)
        # Some topics open with a plain answer, or are titled as the question asked.
        self.assertIn('<p class="dek">The Bible speaks to anxiety', page)
        for name, title in (("the-gospel", "What is the gospel?"), ("lust", "What does the Bible say about lust?")):
            self.assertIn(f"<title>{title}", (self.out / f"topics/{name}/index.html").read_text(encoding="utf-8"))
        for vid in build_site.SEARCHED_VERSES:
            self.assertIn(vid, build_site.verse_page_ids())
        for topic in build_site.TOPICS:
            self.assertEqual(topic["status"], "ai_draft")
            for lang, answer in topic.get("answer", {}).items():
                self.assertIn(lang, topic["names"])
                self.assertNotIn("{", build_site.entry_text(answer, lang), topic["id"])
            for ref in topic["passages"]:
                vids = build_site.topic_passage(ref)[2]
                self.assertTrue(all(build_site.verse_records(v) for v in vids), ref)

    def test_a_page_fingerprint_ignores_asset_versions(self):
        a = "<head>x</head><main><p>Text</p><script src=\"/r.js?v=0123456789\"></script></main>"
        b = a.replace("0123456789", "abcdef0123").replace("<head>x", "<head>y")
        self.assertEqual(build_site.page_fingerprint(a), build_site.page_fingerprint(b))
        self.assertNotEqual(build_site.page_fingerprint(a), build_site.page_fingerprint(a.replace("Text", "Other")))

    @every_language
    def test_404_page_knows_the_books_for_verse_addresses(self):
        lost = (self.out / "404.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script type="application/json" id="owb-lost">(.*?)</script>', lost)[1])
        self.assertTrue(data["books"].startswith("/lost-books.json?v="))
        books = json.loads((self.out / "lost-books.json").read_text(encoding="utf-8"))
        self.assertEqual(books["john"], "jhn")
        self.assertEqual(books["1john"], "1jn")
        self.assertEqual(books["juan"], "jhn")
        self.assertLess(len(lost.encode()), 40_000)
        self.assertIn('href="/jhn/3/"', lost)
        self.assertIn("es", data["langs"])
        self.assertNotIn("en", data["langs"])

    def test_home_page_example_comes_from_the_content(self):
        home = (self.out / "index.html").read_text(encoding="utf-8")
        example = home[home.index('class="example"'):home.index('class="data home-tools"')]
        # The text as read, without the tags that mark aligned words and settings.
        text = re.sub(r"<[^>]+>", "", example)
        self.assertEqual(len(build_site.EXAMPLES), 3)
        for book, chapter, record_id, decision_id in build_site.EXAMPLES:
            records, words = build_site.load_chapter(book, chapter)
            record = next(r for r in records if r["id"] == record_id)
            decision = next(d for d in record["decisions"] if d["id"] == decision_id)
            for level in "LBR":
                self.assertIn(html.escape(build_site.plain(record["renderings"]["en"][level]), quote=False), text)
            marked = [w["text"] for v in record["refs"] for w in words[v] if w["id"] in decision["tokens"]]
            self.assertTrue(marked)
            for word in marked:
                self.assertIn(f"<mark>{word}</mark>", example)
            for tid in record["source"]["tokens"]:
                if any(w["id"] == tid for v in record["refs"] for w in words[v]):
                    self.assertIn(f'data-t="{tid}"', example)
            self.assertIn(f'href="/{book.lower()}/{chapter}/"', example)
        # Aligned words light up their English; the divine name can switch.
        self.assertIn('class="al" data-t="n43001001002"', example)
        self.assertIn('data-switch="divine_name"', example)
        # One example is a call marked uncertain, with its other reading as "Or:".
        self.assertEqual(example.count('class="card decision uncertain"'), 1)
        self.assertIn(build_site.t("en", "home.tab_uncertain"), example)
        self.assertIn(build_site.t("en", "home.example_uncertain"), example)
        self.assertIn(f'<p class="alts">{build_site.catalog("en")["reader.ui"]["fn_or"]}', example)
        self.assertIn(f"<b>{build_site.number(len(build_site.all_records()), 'en')}</b>", home)

    def test_fonts_are_self_hosted_with_their_licences(self):
        css = (self.out / "style.css").read_text(encoding="utf-8")
        files = re.findall(r"url\(/fonts/([^)]+)\)", css)
        self.assertTrue(files)
        for name in files:
            self.assertTrue((self.out / "fonts" / name).is_file(), name)
        for script in ("greek", "greek-ext"):
            self.assertIn(f"gentium-book-plus-{script}-400-normal.woff2", files)
        self.assertIn("noto-serif-hebrew-hebrew-400-normal.woff2", files)
        self.assertIn("noto-serif-ethiopic-ethiopic-400-normal.woff2", files)
        self.assertIn("noto-serif-devanagari-devanagari-400-normal.woff2", files)
        self.assertIn("noto-serif-gurmukhi-gurmukhi-400-normal.woff2", files)
        self.assertIn("noto-sans-gurmukhi-gurmukhi-400-normal.woff2", files)
        self.assertIn("noto-serif-bengali-bengali-400-normal.woff2", files)
        self.assertIn("noto-sans-bengali-bengali-400-normal.woff2", files)
        self.assertIn("noto-serif-thai-thai-400-normal.woff2", files)
        self.assertIn("noto-sans-thai-thai-400-normal.woff2", files)
        self.assertIn("gentium-book-plus-cyrillic-400-normal.woff2", files)
        self.assertIn("noto-sans-cyrillic-wght-normal.woff2", files)
        self.assertIn("noto-naskh-arabic-arabic-400-normal.woff2", files)
        self.assertIn("noto-sans-arabic-arabic-400-normal.woff2", files)
        self.assertIn("noto-serif-hausa-wght-normal.woff2", files)
        self.assertIn("noto-sans-hausa-wght-normal.woff2", files)
        self.assertIn("noto-nastaliq-urdu-arabic-400-normal.woff2", files)
        for licence in ("OFL-Gentium.txt", "OFL-NotoSerifHebrew.txt", "OFL-NotoEthiopic.txt",
                        "OFL-NotoDevanagari.txt", "OFL-NotoGurmukhi.txt", "OFL-NotoBengali.txt",
                        "OFL-NotoThai.txt", "OFL-NotoSans.txt",
                        "OFL-NotoArabic.txt", "OFL-NotoNastaliqUrdu.txt", "OFL-NotoSerif.txt"):
            self.assertIn("SIL Open Font License", (ROOT / "web" / "fonts" / licence).read_text(encoding="utf-8"))
        home = (self.out / "index.html").read_text(encoding="utf-8")
        preload = re.search(r'<link rel="preload" href="/fonts/([^"]+)"', home)[1]
        self.assertIn(preload, files)

    def test_about_page_credits_sources(self):
        about = (self.out / "about" / "index.html").read_text(encoding="utf-8")
        for name in ("SBL Greek New Testament", "MACULA Greek", "Open Scriptures Hebrew Bible", "OpenBible.info"):
            self.assertIn(name, about)

    def test_beliefs_page_sets_out_the_creed_vision_and_values(self):
        page = (self.out / "about" / "beliefs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("I believe in God, the Father almighty", page)
        self.assertIn("Apostles' Creed", page)
        for heading in ("Our vision", "Our mission", "What guides the work"):
            self.assertIn(f"<h2>{heading}</h2>", page)
        self.assertEqual(page.count("<li><strong>"), 5)
        # The About menu (nav-en.js) and the footer both link to it.
        self.assertIn('href="/about/beliefs/"', nav_menus_in(self.out, "en"))
        self.assertIn('href="/about/beliefs/"', re.search(r"<footer.*?</footer>", page, re.S)[0])

    @every_language
    def test_privacy_and_terms_of_use_pages(self):
        privacy = (self.out / "about" / "privacy" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Privacy</h1>", privacy)
        self.assertIn('<a href="/account/">account page</a>', privacy)
        terms = (self.out / "about" / "terms-of-use" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Terms of use</h1>", terms)
        self.assertIn('<a href="/about/#credits">Sources and credits</a>', terms)
        self.assertIn('<a href="/about/privacy/">privacy notice</a>', terms)
        # Every placeholder became a link.
        self.assertNotIn("{", re.search(r'<div class="prose legal">.*?</div>', terms, re.S)[0])
        # The footer links to both, in each language.
        self.assertIn('href="/about/terms-of-use/"', privacy)
        es = (self.out / "es" / "about" / "privacy" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="/es/about/terms-of-use/">Condiciones de uso</a>', es)

    def test_about_page_renders_markdown_links(self):
        about = (self.out / "about" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="https://github.com/seven1m/open-bibles">seven1m/open-bibles</a>', about)
        self.assertNotIn("](", about)

    def test_home_page_example_has_curly_quotes(self):
        home = (self.out / "index.html").read_text(encoding="utf-8")
        why = re.search(r'<p class="why">(.*?)</p>', home, re.S)[1]
        self.assertNotIn('"', why)
        self.assertNotIn("&quot;", why)

    def test_home_page_searches_in_its_language(self):
        for lang in build_site.LANGUAGES:
            home = (self.out / build_site.url(lang, "/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            form = re.search(r'<form class="hero-search" action="([^"]+)"', home)
            self.assertEqual(form[1], build_site.url(lang, "/search/"))
            for q in build_site.catalog(lang)["search.examples"]:
                self.assertIn(f'?q={html.escape(q.replace(" ", "+"))}"', home)

    def test_download_page_offers_the_data(self):
        page = (self.out / "download" / "index.html").read_text(encoding="utf-8")
        data = page[page.index('class="data"'):]
        self.assertIn(f'href="{build_site.GITHUB_URL}/archive/refs/heads/main.zip"', data)
        # The API is for the site's own use, so it is not offered.
        self.assertNotIn(f"{build_site.API_URL}/api/", data)
        self.assertIn("schema/sentence-record.schema.json", data)

    def test_home_page_shows_the_study_pages(self):
        home = (self.out / "index.html").read_text(encoding="utf-8")
        tools = home[home.index('class="data home-tools"'):]
        tools = tools[:tools.index("</section>")]
        self.assertIn('href="/tools/"', tools)
        for path, _ in build_site.HOME_TOOLS:
            self.assertIn(f'href="{path}"', tools)
            self.assertTrue((self.out / path.strip("/") / "index.html").is_file(), path)

    def test_a_chapter_is_built_in_the_reading_view_with_a_switch_to_study(self):
        for lang in build_site.LANGUAGES:
            page = (self.out / build_site.url(lang, "/jhn/3/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            self.assertIn('<body class="plain numbered">', page, lang)
            above = page[page.index('<h1 id="title">'):page.index('id="text"')]
            switch = re.search(r'<div class="view-switch">.*?</div>', above, re.S)[0]
            self.assertIn('data-value="1" aria-pressed="true"', switch, lang)
            self.assertIn('data-value="0" aria-pressed="false"', switch, lang)
            self.assertIn(html.escape(build_site.catalog(lang)["reader.ui"]["review_status"]["ai_draft"]), switch, lang)

    def test_home_page_suggests_plans_offered_in_its_language(self):
        for lang in build_site.LANGUAGES:
            home = (self.out / build_site.url(lang, "/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            offered = build_site.available_plans(lang)
            cards = re.findall(r'data-plan-card="([^"]+)"', home)
            self.assertEqual(len(cards), min(3, len(offered)), lang)
            self.assertLessEqual(set(cards), {p.id for p in offered})

    def test_header_switches_language_and_offers_each_in_its_own_words(self):
        for lang in build_site.LANGUAGES:
            page = (self.out / build_site.url(lang, "/jhn/1/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            header = re.search(r'<header class="site">(.*?)</header>', page, re.S)[1]
            menu = re.search(r'<div id="lang-pop".*?</div>', header, re.S)[0]
            self.assertIn(f'<span class="lang-code">{lang.upper()}</span>', header)
            for code in build_site.LANGUAGES:
                if code == lang:
                    self.assertNotIn(f'data-lang="{code}"', menu)
                    continue
                self.assertIn(f'href="{build_site.url(code, "/jhn/1/")}"', menu)
                self.assertIn(f'data-lang="{code}" data-offer="{html.escape(build_site.t(code, "lang.offer"))}"', menu)

    def test_verses_of_the_day_are_drafted_whole_sentences(self):
        self.assertEqual(len(build_site.VERSES_OF_THE_DAY), len(set(build_site.VERSES_OF_THE_DAY)))
        for lang in build_site.LANGUAGES:
            verses = build_site.verses_of_the_day(lang)
            # A language shows only the verses translated into it: never
            # one in English (Vietnamese and Korean have John so far).
            self.assertEqual(len(verses), len(build_site.votd_refs(lang)))
            translated = any(lang in build_site.votd_record(v)["renderings"]
                             for v in build_site.VERSES_OF_THE_DAY)
            # A language with none of them yet shows them in English, marked.
            self.assertTrue(all(("l" in v) != translated for v in verses), lang)
            for vid, v in zip(build_site.votd_refs(lang), verses):
                # The verse ends a sentence, so it reads on its own (Hindi ends one
                # with the danda ।, Amharic with ።, Japanese and Chinese with 。？！, Arabic and
                # Persian may with the Arabic question mark ؟, Urdu with its full
                # stop ۔;
                # a closing quotation mark may follow: ” ’, German “ ‘, Amharic », French »
                # after a no-break space, or Japanese 」 』; and two where a
                # quotation inside a quotation ends both, as Chinese writes ’”).
                # Thai marks a sentence's end with a space, not a stop, so a
                # Thai verse may end in a Thai letter or vowel.
                self.assertRegex(v["t"], r"(?:[.?!።।。？！؟۔]|[\u0e01-\u0e4e])(?:[”’»」』“‘]{1,2}| »)?$", vid)
        home = (self.out / "index.html").read_text(encoding="utf-8")
        data = re.search(r'<script type="application/json" class="votd-data">(.*?)</script>', home, re.S)[1]
        self.assertEqual(json.loads(data), build_site.verses_of_the_day("en"))

    def test_chapter_data_has_curly_quotes(self):
        for r in self.chapter_data()["records"]:
            texts = [t for levels in r["renderings"].values() for t in levels.values()]
            texts += [r["literal_gloss"]] + [d["reason"] for d in r["decisions"]]
            for text in texts:
                self.assertNotRegex(text, "[\"']", r["id"])

    def test_measures_control_only_where_a_passage_has_units(self):
        gen6 = (self.out / "gen" / "6" / "index.html").read_text(encoding="utf-8")
        gen1 = (self.out / "gen" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-setting="units"', gen6)
        self.assertNotIn('data-setting="units"', gen1)
        self.assertIn("{{units:450 feet|300 cubits}}", json.dumps(self.chapter_data("gen/6")["records"]))

    @every_language
    def test_every_book_has_a_readers_edition(self):
        # /<book>/read/ in every language: a section for each chapter, which
        # web/edition.js fills from the verse files; not indexed, since its
        # text comes from script.
        for lang in build_site.LANGUAGES:
            for book, _ in build_site.books():
                path = self.out / build_site.url(lang, build_site.edition_url(book)).lstrip("/") / "index.html"
                self.assertTrue(path.is_file(), path)
        page = (self.out / "jhn" / "read" / "index.html").read_text(encoding="utf-8")
        chapters = [p.chapter for p in dict(build_site.books())["JHN"]]
        self.assertEqual([int(c) for c in re.findall(r'class="ed-chapter" id="c(\d+)"', page)], chapters)
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertNotIn("/jhn/read/", sitemap_text(self.out))
        data = json.loads(re.search(r'<script type="application/json" id="edition-data">(.*?)</script>', page, re.S)[1])
        self.assertEqual((data["book"], data["lang"], data["chapters"]), ("JHN", "en", chapters))
        # The book page and the chapter pages lead to it.
        self.assertIn('href="/jhn/read/"', (self.out / "jhn" / "index.html").read_text(encoding="utf-8"))
        self.assertIn('class="chap-goto chap-edition" href="/jhn/read/"',
                      (self.out / "jhn" / "3" / "index.html").read_text(encoding="utf-8"))
        self.assertIn('class="chap-goto chap-edition" href="/es/jhn/read/"',
                      (self.out / "es" / "jhn" / "3" / "index.html").read_text(encoding="utf-8"))

    def test_verse_files_mark_paragraph_starts(self):
        # Each chapter's verse file says which verses open a paragraph, for
        # the reader's edition: the first always does.
        jhn3 = json.loads((self.out / "verses" / "JHN" / "3.json").read_text(encoding="utf-8"))
        self.assertEqual(jhn3["p"][0], 1)
        self.assertEqual(jhn3["p"], sorted(jhn3["p"]))
        self.assertTrue(set(map(str, jhn3["p"])) <= set(jhn3["v"]))

    def test_verse_files_mark_poetry_by_verse(self):
        # The edition sets in lines only the verses whose sentence is lined
        # in that language: the Magnificat inside Luke 1's narrative, every
        # verse of Psalm 23, nothing in a prose chapter.
        luk1 = json.loads((self.out / "verses" / "LUK" / "1.json").read_text(encoding="utf-8"))
        self.assertIn(46, luk1["q"]["en"])
        self.assertIn(55, luk1["q"]["en"])
        self.assertNotIn(1, luk1["q"]["en"])
        self.assertNotIn(45, luk1["q"]["en"])
        self.assertEqual(luk1["q"]["en"], sorted(luk1["q"]["en"]))
        psa23 = json.loads((self.out / "verses" / "PSA" / "23.json").read_text(encoding="utf-8"))
        self.assertEqual(psa23["q"]["en"], sorted(map(int, psa23["v"])))
        jhn3 = json.loads((self.out / "verses" / "JHN" / "3.json").read_text(encoding="utf-8"))
        self.assertNotIn("q", jhn3)
        edition = (ROOT / "web" / "edition.js").read_text(encoding="utf-8")
        self.assertIn("entry.q", edition)

    def test_new_testament_poetry_reaches_the_reader(self):
        # A New Testament song keeps its line markers for the reader, and the
        # one-line texts the build writes read them as spaces.
        data = self.chapter_data("luk/1")
        magnificat = next(r for r in data["records"] if "LUK.1.46" in r["refs"])
        self.assertIn("\\q ", magnificat["renderings"]["en"]["L"])
        page = (self.out / "luk" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("\\q", page.split("<body", 1)[0])

    def test_chapter_pages_offer_the_presets(self):
        # The built-in presets, in order, at the top of the wording settings,
        # with the box reader.js draws the reader's own presets in.
        page = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        wording = page[page.index('id="wording"'):]
        found = re.findall(r'data-preset="([a-z]+)"', wording)
        self.assertEqual(tuple(found), build_site.PRESETS)
        self.assertLess(wording.index("presets-control"), wording.index('data-setting="gender"'))
        self.assertIn('id="my-presets"', wording)
        self.assertIn('id="hint-presets"', page)

    def test_old_testament_pages_offer_the_divine_name(self):
        # The divine name (the LORD or Yahweh) on Old Testament pages, the
        # title Christ (Christ or Messiah) on New Testament ones.
        gen = (self.out / "gen" / "2" / "index.html").read_text(encoding="utf-8")
        jhn = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-setting="divine_name"', gen)
        self.assertIn('id="hint-divine_name"', gen)
        self.assertNotIn('data-setting="christos"', gen)
        self.assertIn('data-setting="christos"', jhn)
        self.assertNotIn('data-setting="divine_name"', jhn)
        text = json.dumps(self.chapter_data("gen/2")["records"])
        self.assertIn("{{divine_name:the LORD|Yahweh}}", text)

    def test_chapter_settings_fold_behind_a_toggle(self):
        page = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertIn('aria-controls="settings"', page)
        self.assertIn('<div class="settings" id="settings">', page)

    def test_assets_are_versioned_by_content(self):
        # A deploy must never pair new pages with a stylesheet the browser
        # kept from the last one: each asset URL carries its content hash.
        home = (self.out / "index.html").read_text(encoding="utf-8")
        chapter = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        for name, page in (("style.css", home), ("site.js", home), ("markup.js", chapter),
                           ("reader.js", chapter)):
            m = re.search(r'"/%s\?v=([0-9a-f]{10})"' % re.escape(name), page)
            self.assertTrue(m, name)
            digest = hashlib.sha256((self.out / name).read_bytes()).hexdigest()[:10]
            self.assertEqual(m[1], digest, name)

    def test_header_dropdowns_list_passages_and_articles(self):
        home = (self.out / "index.html").read_text(encoding="utf-8")
        header = re.search(r'<header class="site">(.*?)</header>', home, re.S)[1]
        for key in ("read", "articles", "about"):
            self.assertIn(f'aria-controls="dd-{key}"', header)
            # The panels are empty in the page: web/site.js fetches them
            # from menus-<lang>.json when they are first wanted, and a
            # trigger leads to its section's page if it can't.
            self.assertIn(f'id="dd-{key}" hidden></div>', header)
        self.assertIn('data-href="/read/"', header)
        self.assertIn(f'data-menus="{build_site.menus_file("en")[1]}"', header)
        self.assertNotIn('class="dd-item', home)
        script_url = build_site.nav_script("en")[1]
        self.assertIn(f'<script src="{script_url}" defer></script>\n<script src="{build_site.asset("site.js")}"', home)
        self.assertNotIn("dd-item", (self.out / "nav-en.js").read_text(encoding="utf-8"))
        site_js = (ROOT / "web" / "site.js").read_text(encoding="utf-8")
        menus = nav_menus_in(self.out, "en", whole=False)
        self.assertEqual(list(menus), ["read", "articles", "about"])
        # A line per book, linking to its chapters on the Read page.
        read, about = menus["read"], menus["about"]
        self.assertIn('href="/read/#jhn"', read)
        self.assertIn('href="/read/#php"', read)
        self.assertNotIn('class="chap', read)
        # Continue reading heads the Read menu, hidden until web/site.js
        # finds a place; GitHub is under About, not a header button.
        self.assertIn('<a class="dd-resume" data-resume hidden', read)
        self.assertNotIn(f'class="tool-btn" href="{build_site.GITHUB_URL}"', header)
        self.assertIn(f'href="{build_site.GITHUB_URL}"', about)
        # ...grouped by testament, Old before New.
        self.assertLess(read.index(">Old Testament<"), read.index('href="/read/#gen"'))
        self.assertLess(read.index('href="/read/#gen"'), read.index(">New Testament<"))
        self.assertLess(read.index(">New Testament<"), read.index('href="/read/#jhn"'))
        # The first few articles of each section, and a link to the rest.
        arts = menus["articles"]
        articles_ = sorted(build_site.load_articles(), key=lambda a: a["order"])
        for key in build_site.SECTIONS:
            section = [a for a in articles_ if a["section"] == key]
            for i, a in enumerate(section):
                linked = f'href="{build_site.article_url(a)}"' in arts
                self.assertEqual(linked, i < build_site.MENU_ARTICLES, a["slug"])
            if len(section) > build_site.MENU_ARTICLES:
                self.assertIn(f'href="/articles/#{key}"', arts)
        self.assertNotIn("min read", arts)
        # The current section's trigger is marked on its pages.
        articles = (self.out / "articles" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(articles, r'class="nav-link nav-trigger active"[^>]*aria-controls="dd-articles"')
        # ...and the script marks the dropdown link to the page itself, and
        # a chapter's book, for a screen reader (data-book).
        self.assertIn('data-book="jhn"', read)
        self.assertIn('aria-current", "true"', site_js)
        self.assertIn('aria-current", "page"', site_js)
        # Every language has its own, kept for offline reading.
        sw = (self.out / "sw.js").read_text(encoding="utf-8")
        for lang in build_site.LANGUAGES:
            self.assertTrue((self.out / f"nav-{lang}.js").is_file(), lang)
            self.assertIn(build_site.nav_script(lang)[1], sw)
            self.assertTrue((self.out / f"menus-{lang}.json").is_file(), lang)
            self.assertIn(build_site.menus_file(lang)[1], sw)

    def test_interface_fonts_are_self_hosted_with_their_licences(self):
        css = (self.out / "style.css").read_text(encoding="utf-8")
        files = re.findall(r"url\(/fonts/([^)]+)\)", css)
        self.assertTrue(files)
        for name in files:
            self.assertTrue((self.out / "fonts" / name).is_file(), name)
        self.assertIn("atkinson-hyperlegible-latin-400-normal.woff2", files)
        for licence in ("OFL-Fraunces.txt", "OFL-HankenGrotesk.txt", "OFL-AtkinsonHyperlegible.txt"):
            self.assertIn("SIL Open Font License", (ROOT / "web" / "fonts" / licence).read_text(encoding="utf-8"))
        home = (self.out / "index.html").read_text(encoding="utf-8")
        preload = re.search(r'<link rel="preload" href="/fonts/([^"]+)"', home)[1]
        self.assertIn(preload, files)

    def test_whole_chapters_are_named_without_a_verse_range(self):
        names = {(p.book, p.chapter): (p.name, p.complete) for p in build_site.passages()}
        self.assertEqual(names[("PHP", 2)], ("Philippians 2", True))
        page = (self.out / "php" / "2" / "index.html").read_text(encoding="utf-8")
        # The title names the chapter, then the stories its headings name.
        self.assertRegex(page, r"<title>Philippians 2(: [^<]+)? · Open Word Bible</title>")
        self.assertNotIn("Sample passage", page)

    def test_reader_links_every_chapter_and_its_neighbours(self):
        ps = build_site.passages()
        for i, p in enumerate(ps):
            page = (self.out / p.url.strip("/") / "index.html").read_text(encoding="utf-8")
            strip = re.search(r'<nav class="chapstrip"(.*?)</nav>', page, re.S)[1]
            for q in ps:
                if q.book == p.book:
                    self.assertIn(f'href="{q.url}"', strip)
            self.assertIn(f'href="{p.url}" aria-current=page', strip)
            turns = re.search(r'<nav class="turns"(.*?)</nav>', page, re.S)[1]
            if i > 0:
                self.assertIn(f'href="{ps[i - 1].url}" rel="prev"', turns)
            if i + 1 < len(ps):
                self.assertIn(f'href="{ps[i + 1].url}" rel="next"', turns)

    def test_home_page_progress_is_for_its_language(self):
        every, passages = build_site.all_records(), build_site.passages()
        for lang in build_site.LANGUAGES:
            home = (self.out / build_site.url(lang, "/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            progress = home[home.index('class="progress"'):home.index('class="involve"')]
            records = [r for r in every if lang in r["renderings"]]
            decisions = sum(d["language"] in (None, lang) for r in records for d in r["decisions"])
            # Counts show in the page language's own digits (Persian ۰-۹).
            # With the language's thousands separator (30,637).
            self.assertIn(build_site.localize_digits(f"<b>{build_site.number(len(records), lang)}</b>", lang), progress)
            self.assertIn(build_site.localize_digits(f"<b>{build_site.number(decisions, lang)}</b>", lang), progress)
            for p in passages:
                self.assertNotIn(f'href="{build_site.url(lang, p.url)}"', progress, (lang, p.url))

    def test_header_footer_and_read_page_list_only_the_page_language(self):
        for lang in build_site.LANGUAGES:
            shown = {(p.book, p.chapter) for p in build_site.passages_in(lang)}
            books = {b for b, _ in shown}
            read = (self.out / build_site.url(lang, "/read/").lstrip("/") / "index.html").read_text(encoding="utf-8")
            header = nav_menus_in(self.out, lang)  # the header's dropdowns
            footer = "".join(foot_data_in(self.out, lang)["chips"].values())  # the footer's book chips
            for p in build_site.passages():
                self.assertEqual(f'id="{p.book.lower()}"' in read, p.book in books, (lang, p.book))
                book_link = f'href="{build_site.url(lang, f"/read/#{p.book.lower()}")}"'
                self.assertEqual(book_link in header, p.book in books, (lang, p.book))
                # A chip leads to the book's own page where it has one in lang.
                chip = f'href="{build_site.book_href(p.book, lang)}"'
                self.assertEqual(chip in footer, p.book in books, (lang, p.book))

    def test_reader_navigation_lists_only_the_page_language(self):
        for lang in build_site.LANGUAGES:
            shown = {(p.book, p.chapter) for p in build_site.passages_in(lang)}
            for p in build_site.passages():
                if not build_site.chapter_has(p.book, p.chapter, lang):
                    continue  # a stub page (chapter_stub): no reader
                page = (self.out / build_site.url(lang, p.url).lstrip("/") / "index.html").read_text(encoding="utf-8")
                strip = re.search(r'<nav class="chapstrip".*?</nav>', page, re.S)[0]
                turns = re.search(r'<nav class="turns".*?</nav>', page, re.S)[0]
                linked = {(q.book, q.chapter) for q in build_site.passages()
                          if f'href="{build_site.url(lang, q.url)}"' in strip + turns}
                if (p.book, p.chapter) in shown:
                    self.assertLessEqual(linked, shown, (lang, p.url))
                else:  # a page not yet in lang is in English, and links like one
                    self.assertIn((p.book, p.chapter), linked, (lang, p.url))

    def test_read_page_cards_count_the_page_language(self):
        for lang in build_site.LANGUAGES:
            for p in build_site.passages_in(lang):
                card = build_site.passage_card(p.book, p.chapter, lang)
                shown = [d for r in p.records for d in r["decisions"] if d["language"] in (None, lang)]
                self.assertIn(build_site.t(lang, "card.meta", verses=p.verses, sentences=len(p.records),
                                           decisions=len(shown),
                                           uncertain=sum(d["uncertain"] for d in shown)), card)

    def test_paragraphs_follow_the_greek(self):
        # SBLGNT capitalises a paragraph's first word; John 2 has four.
        self.assertEqual(self.chapter_data("jhn/2")["paragraphs"],
                         ["JHN.2.1.s1", "JHN.2.12.s1", "JHN.2.13.s1", "JHN.2.23.s1"])
        # A capitalised quotation after a raised dot does not open one.
        self.assertNotIn("JHN.4.29.s1", self.chapter_data("jhn/4")["paragraphs"])
        # The Hebrew codex marks paragraphs with pe or samekh: Genesis 1's days.
        self.assertEqual(self.chapter_data("gen/1")["paragraphs"],
                         ["GEN.1.1.s1", "GEN.1.6.s1", "GEN.1.9.s1", "GEN.1.14.s1", "GEN.1.20.s1", "GEN.1.24.s1"])

    def test_headings_stand_above_paragraphs(self):
        # A record is on the page of its NIV chapter: Hebrew 1 Chr 5:27 is 6:1.
        pages = {r["id"]: (b, c) for b, c in build_site.chapters() for r in build_site.load_chapter(b, c)[0]}
        for rid, heading in build_site.headings().items():
            self.assertIn(rid, pages, rid)
            self.assertIn("en", heading, rid)
            book, chapter = pages[rid]
            data = self.chapter_data(f"{book.lower()}/{chapter}")
            self.assertIn(rid, data["paragraphs"], rid)
            self.assertEqual(data["headings"][rid], heading)

    @every_language
    def test_chapter_pages_carry_their_cross_references(self):
        # Every verse on the page with references has them, and only those,
        # in reader numbering: Psalm 3's title is verse 0 and has none.
        for path, book in (("jhn/3", "JHN"), ("psa/3", "PSA"), ("es/jhn/3", "JHN")):
            data = self.chapter_data(path)
            vids = {vid for r in data["records"] for vid in r["refs"]}
            table = crossrefs.load_reader(book)
            self.assertEqual(data["crossrefs"], {v: table[v] for v in vids if v in table}, path)
        self.assertEqual(self.chapter_data("jhn/3")["crossrefs"]["JHN.3.16"][0], "ROM.5.8")
        self.assertNotIn("PSA.3.0", self.chapter_data("psa/3")["crossrefs"])
        self.assertEqual(self.chapter_data("psa/3")["crossrefs"]["PSA.3.1"],
                         [crossrefs.reader_target(t) for t in crossrefs.load("PSA")["PSA.3.2"]])
        page = (self.out / "jhn" / "3" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-setting="crossrefs"', page)
        self.assertIn('id="xr-margin"', page)

    def test_chapter_pages_mark_the_words_of_jesus(self):
        # John 3: Jesus's words, and only his, from his own quotation marks.
        data = self.chapter_data("jhn/3")
        by_id = {r["id"]: r for r in data["records"]}
        self.assertNotIn("wj", by_id["JHN.3.2.s1"])   # Nicodemus speaks
        text = by_id["JHN.3.3.s1"]["renderings"]["en"]["B"]
        (s, e), = by_id["JHN.3.3.s1"]["wj"]["en"]["B"]
        self.assertTrue(text[s:e].startswith("Truly, truly"), text[s:e])
        self.assertTrue(text[:s].startswith("Jesus answered him"))
        # A sentence inside the speech is his from its start (3:16-21).
        text = by_id["JHN.3.16.s1"]["renderings"]["en"]["B"]
        self.assertEqual(by_id["JHN.3.16.s1"]["wj"]["en"]["B"], [[0, len(text)]])
        page = (self.out / "jhn" / "3" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-setting="red_letter"', page)
        # No control where no one marked has spoken.
        page = (self.out / "rom" / "1" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-setting="red_letter"', page)

    def test_verse_of_the_day_feed(self):
        # One Atom feed per language: the home page's verse for each of the
        # last days, linking to that verse in the reader, which is built.
        import datetime
        import xml.etree.ElementTree as ET
        atom = "{http://www.w3.org/2005/Atom}"
        for lang in build_site.LANGUAGES:
            rel = build_site.votd_feed_url(lang).lstrip("/")
            feed = ET.parse(self.out / rel).getroot()
            entries = feed.findall(atom + "entry")
            self.assertEqual(len(entries), build_site.VOTD_FEED_DAYS, lang)
            for entry in entries:
                day = datetime.date.fromisoformat(entry.find(atom + "updated").text[:10])
                vid = build_site.votd_for_day(day, lang)
                ref = build_site.refs.parse(vid)
                link = entry.find(atom + "link").get("href")
                self.assertTrue(link.endswith(f"/{ref.book.lower()}/{ref.chapter}/#v{ref.verse}"), link)
                page = link.removeprefix(build_site.SITE_URL).split("#")[0].strip("/")
                self.assertTrue((self.out / page / "index.html").is_file(), link)
            home = (self.out / build_site.url(lang, "/").strip("/") / "index.html").read_text(encoding="utf-8")
            self.assertIn('type="application/atom+xml"', home)
            self.assertIn(f'href="{build_site.votd_feed_url(lang)}"', home)

    @every_language
    def test_compare_page_and_its_editions(self):
        # One page per language takes the verse from its address; the other
        # Bibles come from a file per chapter, in our verse numbering.
        for lang in build_site.LANGUAGES:
            page = (self.out / build_site.url(lang, "/compare/").strip("/") / "index.html").read_text(encoding="utf-8")
            self.assertIn('id="cmp-data"', page)
            self.assertIn("compare.js?v=", page)
        files = sorted((self.out / build_site.EDITIONS_DIR).glob("*/*.json"))
        self.assertEqual(len(files), sum(build_site.BOOK_CHAPTERS.values()))
        john = json.loads((self.out / "editions" / "JHN" / "3.json").read_text(encoding="utf-8"))
        self.assertEqual(set(john), {code for code, _, _ in build_site.EDITIONS})
        self.assertIn("loved the world", john["bsb"]["16"])
        # Numbered as the NIV: the title is verse 0, which they lack.
        psalm = json.loads((self.out / "editions" / "PSA" / "3.json").read_text(encoding="utf-8"))
        self.assertNotIn("0", psalm["bsb"])
        self.assertTrue(psalm["bsb"]["1"].startswith("O LORD"))
        # The reader's panel links each verse here.
        self.assertEqual(self.chapter_data("jhn/3")["compare_url"], "/compare/")
        self.assertEqual(self.chapter_data("es/jhn/3")["compare_url"], "/es/compare/")

    def test_word_pages_and_their_shards(self):
        # Each dictionary form is in the shard its hash names; the hash must
        # agree with web/word.js (tests/js/word.test.mjs, same vectors).
        vectors = json.loads((ROOT / "tests" / "word_shard_vectors.json").read_text(encoding="utf-8"))
        self.assertEqual(vectors["shards"], build_site.WORD_SHARDS)
        for lemma, shard in vectors["cases"]:
            self.assertEqual(build_site.word_shard(lemma), shard, lemma)
        shards = {int(p.stem): json.loads(p.read_text(encoding="utf-8"))
                  for p in (self.out / build_site.WORDS_DIR).glob("*.json")}
        self.assertEqual(set(shards), set(range(build_site.WORD_SHARDS)))
        uses = json.loads((self.out / "word-uses.json").read_text(encoding="utf-8"))
        for lemma, verses in uses.items():
            entry = shards[build_site.word_shard(lemma)].get(lemma)
            self.assertIsNotNone(entry, lemma)
            self.assertEqual(sum(n for _, n in entry["b"]), len(verses), lemma)
            self.assertEqual(entry["v"], verses[:build_site.WORD_VERSES], lemma)
        for lang in build_site.LANGUAGES:
            page = (self.out / build_site.url(lang, "/word/").strip("/") / "index.html").read_text(encoding="utf-8")
            self.assertIn('id="word-data"', page)
        self.assertEqual(self.chapter_data("jhn/3")["word_url"], "/word/")

    @every_language
    def test_every_chapter_has_a_preview_file(self):
        # Cross-reference previews fetch /verses/<BOOK>/<chapter>.json: one
        # for every chapter of the Bible, ours where translated, otherwise
        # the comparison text in our verse numbering.
        files = sorted((self.out / build_site.VERSES_DIR).glob("*/*.json"))
        self.assertEqual(len(files), sum(build_site.BOOK_CHAPTERS.values()))
        john = json.loads((self.out / "verses" / "JHN" / "3.json").read_text(encoding="utf-8"))
        record = next(r for r in build_site.load_chapter("JHN", 3)[0] if "JHN.3.16" in r["refs"])
        self.assertEqual(set(john["v"]["16"]["en"]), {"L", "B", "R"})
        self.assertIn("{{", john["v"]["16"]["en"]["B"])   # settings kept for the reader
        self.assertEqual(john["v"]["16"]["en"]["B"], build_site.record_verses(record)["JHN.3.16"]["en"]["B"])
        self.assertNotIn("c", john)
        data = self.chapter_data("es/jhn/3")
        self.assertEqual(data["verses"]["url"], "/verses/")
        self.assertEqual(data["verses"]["compare"][0][0], "rv1909")

    def test_preview_files_number_untranslated_verses_as_we_do(self):
        # A chapter with comparison text has it under the site's verse
        # numbers, which are the English Bibles' (reader numbering).
        for path in sorted((self.out / build_site.VERSES_DIR).glob("*/*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for code, verses in data.get("c", {}).items():
                self.assertIn(code, build_site.COMPARISON_EDITIONS)
                self.assertFalse(set(verses) & set(data.get("v", {})), path)
        web = build_site.comparison_ours("web")
        self.assertEqual(web[build_site.refs.parse("PSA.3.1")], build_site.comparison_text("web")["PSA.3.1"])

    def test_pages_number_verses_as_the_niv(self):
        # Malachi has four chapters and Joel three, as in the NIV.
        self.assertTrue((self.out / "mal" / "4" / "index.html").exists())
        self.assertFalse((self.out / "jol" / "4" / "index.html").exists())
        mal4 = self.chapter_data("mal/4")
        self.assertEqual([r["refs"] for r in mal4["records"]][0], ["MAL.4.1"])
        self.assertEqual(mal4["records"][0]["id"], "MAL.3.19.s1")
        self.assertEqual(mal4["records"][0]["source_refs"], ["MAL.3.19"])
        joel2 = {v for r in self.chapter_data("jol/2")["records"] for v in r["refs"]}
        self.assertIn("JOL.2.32", joel2)
        # A psalm's title is verse 0, drawn without a number.
        psa3 = self.chapter_data("psa/3")
        self.assertEqual(psa3["records"][0]["refs"], ["PSA.3.0"])
        self.assertEqual(psa3["records"][1]["refs"], ["PSA.3.1"])
        page = (self.out / "psa" / "3" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r'<span class="verse psalm-title" id="v0"[^>]*data-record="PSA\.3\.1\.s1">[^<]')
        self.assertRegex(page, r'<sup>(<a [^>]*>)?1(</a>)?</sup>')
        self.assertNotRegex(page, r'<sup>(<a [^>]*>)?0(</a>)?</sup>')
        # Two of our verses that are one NIV verse, and a sentence the NIV
        # numbers as a verse of its own.
        num26 = self.chapter_data("num/26")["records"]
        self.assertEqual([r["refs"] for r in num26[:2]], [["NUM.26.1"], ["NUM.26.1"]])
        # One of our verses that is two NIV verses (data/reader_verses.json).
        page = (self.out / "psa" / "13" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r"<sup>(<a [^>]*>)?6(</a>)?</sup>I will sing")
        self.assertIn("ISA.64.1", {v for r in self.chapter_data("isa/64")["records"] for v in r["refs"]})
        acts = {r["id"]: r["refs"] for r in self.chapter_data("act/19")["records"]}
        self.assertEqual(acts["ACT.19.40.s2"], ["ACT.19.41"])

    def test_chapter_says_it_is_an_unreviewed_draft(self):
        # Readers, and search engines judging AI-assisted pages, are told on
        # the page itself, with a link to how the text is made.
        page = (self.out / "jhn" / "3" / "index.html").read_text(encoding="utf-8")
        notice = re.search(r'<p class="fine draft-notice">(.*?)</p>', page)[1]
        self.assertIn(build_site.t("en", "footer.review"), notice)
        self.assertIn(f'href="{build_site.ai_article_href("en")}"', notice)
        home = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('"publishingPrinciples":"https://openwordbible.org/articles/', home)

    def test_summary_stands_under_the_title(self):
        page = (self.out / "1ti" / "5" / "index.html").read_text(encoding="utf-8")
        page = re.sub(r'<a class="ent-link"[^>]*>([^<]*)</a>', r"\1", page)
        summary = html.escape(build_site.summaries()[("1TI", 5)]["en"])
        self.assertRegex(page, r'<h1 id="title"><span id="title-name">[^<]*</span>'
                               r'(<span class="title-story">[^<]*</span>)?</h1>\s*<p class="chapter-summary">'
                               + re.escape(summary))
        # A page in another language shows the English summary only where the
        # chapter itself reads in English, and marks it so.
        records = build_site.load_chapter("1TI", 5)[0]
        if not any("es" in r["renderings"] for r in records) and "es" not in build_site.summaries()[("1TI", 5)]:
            page = (self.out / "es" / "1ti" / "5" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<p class="chapter-summary" lang="en">', page)
        # A chapter whose text has a language its summary lacks shows none.
        with_xx = [{"renderings": {"en": {}, "xx": {}}}]
        self.assertEqual(build_site.chapter_summary("1TI", 5, with_xx, "xx"), "")
        self.assertEqual(build_site.chapter_summary("JHN", 999, records, "en"), "")

    def test_chapter_strip_shows_the_whole_book(self):
        page = (self.out / "jhn" / "1" / "index.html").read_text(encoding="utf-8")
        strip = re.search(r'<nav class="chapstrip"(.*?)</nav>', page, re.S)[1]
        done = {p.chapter for p in build_site.passages() if p.book == "JHN"}
        pills = re.findall(r'class="chap[^"]*"[^>]*>(\d+)<', strip)
        self.assertEqual([int(n) for n in pills], list(range(1, build_site.BOOK_CHAPTERS["JHN"] + 1)))
        self.assertEqual(len(re.findall(r'class="chap none"', strip)), 21 - len(done))

    def test_aligned_records_carry_their_ranges(self):
        # Greek (John, Mark) and Hebrew (Genesis, where a word's prefixes are
        # tokens of their own) alike.
        for chapter in ("jhn/2", "mrk/1", "gen/1"):
            data = self.chapter_data(chapter)
            words = {w["id"] for ws in data["words"].values() for w in ws}
            linked = [r for r in data["records"] if r["links"]]
            self.assertTrue(linked, chapter)
            for r in linked:
                text = r["renderings"]["en"]["B"]
                english = [al for al in r["alignments"] if al["language"] == "en" and al["level"] == "B"]
                self.assertEqual(len(english), len(r["links"]["en"]["B"]))
                for (start, end, tokens), al in zip(r["links"]["en"]["B"], english):
                    self.assertEqual(al["tokens"], tokens)
                    # Curly quotes on the page keep every range in place.
                    self.assertEqual(build_site.smart_quotes(al["target_span"]), text[start:end])
                    # The interlinear view finds every linked word on the page.
                    self.assertLessEqual(set(tokens), words)

    def test_word_uses_index(self):
        text = (self.out / "word-uses.json").read_text(encoding="utf-8")
        index = json.loads(text)
        data = self.chapter_data("jhn/2")
        # Each page points at this build's copy of the index.
        self.assertEqual(data["uses"], build_site.word_uses()[1])
        self.assertIn(hashlib.sha256(text.encode()).hexdigest()[:10], data["uses"])
        # Every word of a translated sentence is listed at its verse, once.
        record = data["records"][0]
        for word in data["words"]["JHN.2.1"]:
            if word["id"] in record["source"]["tokens"]:
                self.assertIn("JHN.2.1", index[word["lemma"]])
        for places in index.values():
            self.assertEqual(len(places), len(set(places)))

    def test_reader_has_a_reading_view(self):
        page = (self.out / "jhn" / "2" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<span class="seg" data-setting="view">', page)
        self.assertIn('id="hint-view"', page)
        reader = (self.out / "reader.js").read_text(encoding="utf-8")
        # Copying from the passage adds its reference and level.
        self.assertIn('addEventListener("copy"', reader)
        self.assertIn('" (Open Word Bible, "', reader)

    def test_reader_can_go_to_a_reference(self):
        page = (self.out / "jhn" / "2" / "index.html").read_text(encoding="utf-8")
        strip = re.search(r'<nav class="chapstrip"(.*?)</nav>', page, re.S)[1]
        self.assertIn('class="chap-goto" data-open-search', strip)
        search = (self.out / "search.js").read_text(encoding="utf-8")
        # A reference is the palette's first row, so Enter goes straight to it.
        self.assertLess(search.index('fill(ui("go_to")'), search.index('fill(ui("show_all")'))

    def test_name_cards_match_the_word_data(self):
        import glob
        words = {}
        for path in glob.glob(str(build_site.ROOT / "data" / "*" / "*.json")):
            if "/grc/" in path or "/hbo/" in path:
                for vid, ws in json.loads(Path(path).read_text(encoding="utf-8"))["verses"].items():
                    for w in ws:
                        words.setdefault((build_site.word_strong(w), w["lemma"]), set()).add(vid)
        for (strong, lemma), senses in build_site.name_cards().items():
            # Every lemma is copied from the source data, never typed.
            self.assertIn((strong, lemma), words, (strong, lemma))
            listed = [v for s in senses for v in s.get("verses", [])]
            self.assertEqual(len(listed), len(set(listed)), strong)
            self.assertLessEqual(sum("verses" not in s for s in senses), 1, strong)
            self.assertTrue(set(listed) <= words[(strong, lemma)], strong)
        # A page's cards resolve a shared name by verse: two Lamechs.
        gen4 = self.chapter_data("gen/4")["cards"]["list"]
        gen5 = self.chapter_data("gen/5")["cards"]["list"]
        self.assertIn("Lamech, descendant of Cain", [c["title"] for c in gen4])
        self.assertIn("Lamech, father of Noah", [c["title"] for c in gen5])

    def test_every_script_and_style_a_page_loads_is_built(self):
        # A page that names /x.js?v=... must find x.js in the build (the
        # reader's edition once shipped without web/edition.js).
        missing = set()
        for path in self.out.rglob("index.html"):
            page = path.read_text(encoding="utf-8")
            for src in re.findall(r'(?:src|href)="(/[\w.-]+\.(?:js|css))\?v=', page):
                if not (self.out / src.lstrip("/")).is_file():
                    missing.add(src)
        self.assertEqual(missing, set())
    def test_places_have_a_point_and_the_panel_a_map(self):
        # data/places.json (scripts/extract_places.py) locates the places in
        # data/names.json, keyed by their Strong's number, lemma and name.
        places = json.loads((build_site.ROOT / "data" / "places.json").read_text(encoding="utf-8"))
        names = json.loads((build_site.ROOT / "data" / "names.json").read_text(encoding="utf-8"))["names"]
        senses = {f"{n['strong']}|{n['lemma']}|{s['name']}" for n in names for s in n["senses"] if s["kind"] == "place"}
        self.assertIn("CC BY 4.0", places["source"])
        self.assertTrue(set(places["places"]) <= senses)
        self.assertGreater(len(places["places"]), len(senses) * 0.9)
        # Every place is on the land the maps draw.
        west, south, east, north = json.loads(
            (build_site.ROOT / "data" / "basemap.json").read_text(encoding="utf-8"))["box"]
        for key, p in places["places"].items():
            lon, lat = p["at"]
            self.assertTrue(west <= lon <= east and south <= lat <= north, key)
        # John 4: Sychar's site is uncertain, Jerusalem's known; the cards carry it.
        cards = {c["title"]: c for c in self.chapter_data("jhn/4")["cards"]["list"]}
        self.assertFalse(cards["Sychar"]["sure"])
        self.assertTrue(cards["Jerusalem"]["sure"])
        self.assertTrue(cards["Samaria"]["area"])
        # The page names the map's script and land, and the build has both.
        data = self.chapter_data("jhn/4")["map"]
        for url in (data["script"], data["base"]):
            self.assertTrue((self.out / url.split("?")[0].lstrip("/")).is_file(), url)
        base = json.loads((self.out / "basemap.json").read_text(encoding="utf-8"))
        self.assertTrue(base["land"] and base["lakes"] and base["rivers"])

    def test_more_places_are_located_where_openbible_names_them(self):
        # "more": proper nouns with no card in data/names.json yet, located
        # only in the verses OpenBible.info names them in; each place carries
        # OpenBible's confidence.
        data = json.loads((build_site.ROOT / "data" / "places.json").read_text(encoding="utf-8"))
        names = json.loads((build_site.ROOT / "data" / "names.json").read_text(encoding="utf-8"))["names"]
        named = {(n["strong"], n["lemma"]) for n in names}
        self.assertGreater(len(data["more"]), 300)
        for key, p in list(data["places"].items()) + list(data["more"].items()):
            self.assertTrue(0 <= p["confidence"] <= 1000, key)
            self.assertEqual(p["sure"], p["confidence"] >= 800, key)
        for key, p in data["more"].items():
            strong, lemma, name = key.split("|")
            self.assertNotIn((strong, lemma), named)
            self.assertTrue(p["verses"] and name, key)
        # Gilgal (Joshua 4:19) has no name card but is on the map.
        cards = self.chapter_data("jos/4")["cards"]["list"]
        gilgal = next(c for c in cards if c["title"] == "Gilgal")
        self.assertEqual(gilgal["kind"], "place")
        self.assertTrue(gilgal["at"] and gilgal["note"])

    def test_journeys(self):
        # data/journeys.json: ordered stops at located places, each reached
        # in a verse that names it; a name and description in every language.
        data = json.loads((build_site.ROOT / "data" / "journeys.json").read_text(encoding="utf-8"))
        places = json.loads((build_site.ROOT / "data" / "places.json").read_text(encoding="utf-8"))
        located = set(places["places"]) | set(places["more"])
        self.assertEqual(data["status"], "ai_draft")
        ids = [j["id"] for j in data["journeys"]]
        self.assertEqual(len(ids), len(set(ids)))
        for want in ("abraham", "jacob", "exodus", "conquest", "david", "exile", "paul-1", "paul-2", "paul-3",
                     "paul-rome", "philip"):
            self.assertIn(want, ids)
        for j in data["journeys"]:
            for field in ("name", "description"):
                self.assertEqual(set(j[field]), set(build_site.owb_languages.CODES), (j["id"], field))
                for text in j[field].values():
                    self.assertTrue(text.strip())
                    self.assertNotIn("{{", text)
            self.assertGreaterEqual(len(j["stops"]), 3, j["id"])
            for s in j["stops"]:
                self.assertIn(s["place"], located, (j["id"], s))
                strong, lemma, _ = s["place"].split("|")
                ref = build_site.refs.parse(s["ref"])
                folder = "hbo" if ref.book in build_site.refs.OT_CODES else "grc"
                verses = json.loads((build_site.ROOT / "data" / folder / f"{ref.book}.{ref.chapter}.json")
                                    .read_text(encoding="utf-8"))["verses"]
                self.assertIn((strong, lemma), {(build_site.word_strong(w), w["lemma"]) for w in verses[s["ref"]]},
                              (j["id"], s))
        # Each language has the page, with every journey's stops placed.
        for lang in build_site.LANGUAGES:
            rel = build_site.url(lang, "/journeys/").lstrip("/")
            page = (self.out / rel / "index.html").read_text(encoding="utf-8")
            built = json.loads(re.search(r'id="jr-data">(.*?)</script>', page, re.S)[1])
            self.assertEqual([j["id"] for j in built["journeys"]], ids)
            for key in ("choose", "stops", "map_label", "map_credit", "map_sure", "map_unsure"):
                self.assertTrue(built["ui"].get(key), (lang, key))
            for j in built["journeys"]:
                self.assertTrue(all(len(s["at"]) == 2 and s["href"] and s["ref"] for s in j["stops"]))
        # The reader's map links a journey from a chapter it stops in.
        trips = self.chapter_data("act/13")["journeys"]
        paul = next(j for j in trips if j["href"].endswith("/journeys/paul-1/"))
        self.assertIn("ACT.13.4", paul["verses"])
        self.assertTrue((self.out / "journeys.js").is_file())

    @every_language
    def test_speaker_labels_where_the_voice_changes(self):
        # data/speakers/ (a pilot): Job 4 opens with the narrator, then Eliphaz.
        for lang, name in (("en", "Eliphaz"), ("es", "Elifaz"), ("ja", "エリファズ")):
            data = self.chapter_data(build_site.url(lang, "/job/4").lstrip("/"))
            self.assertEqual(data["speakers"].get("JOB.4.2.s1"), name, lang)
            self.assertNotIn("JOB.4.3.s1", data["speakers"])
            self.assertTrue(data["ui"]["speaker_label"], lang)
        self.assertEqual(self.chapter_data("jhn/1")["speakers"], {})
        self.assertIn("speaker-label", (self.out / "reader.js").read_text(encoding="utf-8"))

    def test_glossary_is_well_formed(self):
        # Words to know: AI drafts, kind "concept", no word that is also a
        # name; their lemmas are checked against the source data above.
        glossary = json.loads((build_site.ROOT / "data" / "glossary.json").read_text(encoding="utf-8"))
        names = json.loads((build_site.ROOT / "data" / "names.json").read_text(encoding="utf-8"))["names"]
        self.assertEqual(glossary["status"], "ai_draft")
        named = {(n["strong"], n["lemma"]) for n in names}
        for entry in glossary["glossary"]:
            self.assertNotIn((entry["strong"], entry["lemma"]), named)
            for sense in entry["senses"]:
                self.assertEqual(sense["kind"], "concept")
                self.assertTrue(sense["name"] and sense["note"])
                self.assertNotIn("{{", sense["note"])
        cards = self.chapter_data("jhn/5")["cards"]["list"]
        self.assertIn(("Sabbath", "concept"), [(c["title"], c.get("kind")) for c in cards])

    def test_site_can_be_installed_and_read_offline(self):
        manifest = json.loads((self.out / "manifest.webmanifest").read_text(encoding="utf-8"))
        for icon in manifest["icons"]:
            self.assertTrue((self.out / icon["src"].lstrip("/")).is_file(), icon["src"])
        sw = (self.out / "sw.js").read_text(encoding="utf-8")
        self.assertNotIn("__PRECACHE__", sw)
        self.assertNotIn("__VERSION__", sw)
        precache = json.loads(re.search(r"var PRECACHE = (\[.*?\]);", sw)[1])
        for u in precache:
            path = u.split("?")[0].lstrip("/")
            self.assertTrue((self.out / path).is_file() or (self.out / path / "index.html").is_file(), u)
        for lang in build_site.LANGUAGES:
            self.assertIn(build_site.url(lang, "/offline/"), precache)
        page = (self.out / "jhn" / "2" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">', page)
        self.assertNotIn("/offline/", sitemap_text(self.out))

    def test_reader_has_no_listen_button(self):
        # Listen (browser text-to-speech) was taken out until there is a
        # good long-term audio solution; see the pull request that removed it.
        for code in filter(build_site.passages_in, build_site.LANGUAGES):
            rel = reader_chapter(code, "JHN", 2)[0].strip("/")
            page = (self.out / rel / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("listen-start", page)
            ui = self.chapter_data(rel)["ui"]
            self.assertFalse([k for k in ui if k.startswith("listen_")], code)

    def test_saved_verses_page(self):
        sitemap = sitemap_text(self.out)
        self.assertNotIn("/saved/", sitemap)
        for code in build_site.LANGUAGES:
            rel = build_site.url(code, "/saved/").lstrip("/")
            page = (self.out / rel / "index.html").read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex">', page)
            data = json.loads(html.unescape(re.search(r'data-saved="([^"]*)"', page)[1]))
            self.assertEqual(data["order"], [b for b, _ in build_site.books()])
            # Each book's chapter address is the reader's, in the page language.
            self.assertEqual(data["chapters"]["JHN"].replace("{c}", "3"), build_site.url(code, "/jhn/3/"))
            self.assertTrue((self.out / build_site.url(code, "/jhn/3/").lstrip("/") / "index.html").is_file())
            if not build_site.passages_in(code):
                continue  # only stub chapter pages yet
            chapter = self.chapter_data(reader_chapter(code, "JHN", 2)[0].strip("/"))
            self.assertEqual(chapter["saved"], build_site.url(code, "/saved/"))
            for key in ("bookmark", "bookmarked", "highlight", "hl_yellow", "hl_green", "hl_blue",
                        "hl_pink", "saved_all"):
                self.assertTrue(chapter["ui"].get(key), (code, key))

    def test_read_page_groups_chapters_by_book(self):
        read = (self.out / "read" / "index.html").read_text(encoding="utf-8")
        for book, chaps in build_site.books():
            section = re.search(rf'<details id="{book.lower()}">(.*?)</details></li>', read, re.S)[1]
            for p in chaps:
                self.assertIn(f'href="{p.url}"', section)
        self.assertIn("All 4 chapters translated", read)
        self.assertIn("1 chapter, translated", read)
        self.assertNotIn("1 of 1 chapters", read)
        # Each book is a tile in the index, opening in place (/read/#jhn).
        index = re.search(r'<nav class="book-index".*?</nav>', read, re.S)[0]
        for book, _ in build_site.books():
            self.assertIn(f'<details id="{book.lower()}">', index)

    def test_card_quotes_alternate_and_keep_apostrophes(self):
        # Speech inside the verse's speech turns to double quotes.
        self.assertEqual(build_site.inner_quotes("He said, \u201cThey will say, \u2018No.\u2019\u201d"),
                         "He said, \u2018They will say, \u201cNo.\u201d\u2019")
        # An apostrophe is not a closing quote.
        self.assertEqual(build_site.inner_quotes("Moses\u2019 father-in-law and Aaron\u2019s sons"),
                         "Moses\u2019 father-in-law and Aaron\u2019s sons")
        # Speech that runs on into the next verse is closed, inner first.
        self.assertEqual(build_site.inner_quotes("He said, \u201cTell him, \u2018Go"),
                         "He said, \u2018Tell him, \u201cGo\u201d\u2019")

    def test_german_and_dutch_quotes(self):
        # German is stored with straight quotes and shown with low-high
        # ones, one character for one so ranges into the text hold; an
        # apostrophe stays one.
        text = 'Er sagte: "Sie werden sagen: \'Nein.\'" Jesus\' Wort, geht\'s.'
        shown = build_site.curl(text, "de")
        self.assertEqual(shown, "Er sagte: \u201eSie werden sagen: \u201aNein.\u2018\u201c"
                                " Jesus\u2019 Wort, geht\u2019s.")
        self.assertEqual(len(shown), len(text))
        # Inside a card's \u201e...\u201c the verse's own speech is single.
        self.assertEqual(build_site.quoted_inner("&bdquo;{}&ldquo;")("Er sagte: \u201eGeh.\u201c"),
                         "Er sagte: \u201aGeh.\u2018")
        # Dutch keeps \u2019s and \u2019t as apostrophes, even typed straight.
        self.assertEqual(build_site.curl("Hij kwam 's avonds: \"'t Is goed.\"", "nl"),
                         "Hij kwam \u2019s avonds: \u201c\u2019t Is goed.\u201d")

    def built(self, path):
        """The built file a site path names ("/es/offline/", "/style.css?v=...")."""
        rel = path.split("?")[0].lstrip("/")
        return self.out / (rel + "index.html" if rel.endswith("/") or not rel else rel)

    def test_offline_worker_keeps_files_that_exist(self):
        sw = (self.out / "sw.js").read_text(encoding="utf-8")
        self.assertNotIn("__", sw.split('"use strict";')[1])
        precache = json.loads(re.search(r"var PRECACHE = (.*);", sw)[1])
        offline = json.loads(re.search(r"var OFFLINE = (.*);", sw)[1])
        for path in precache + list(offline.values()):
            self.assertTrue(self.built(path).is_file(), path)
        self.assertIn(build_site.asset("reader.js"), precache)
        self.assertIn(build_site.asset("markup.js"), precache)
        self.assertEqual(set(offline), {"" if code == "en" else code for code in build_site.LANGUAGES})
        manifest = json.loads((self.out / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(manifest["start_url"], "/")
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">',
                      (self.out / "index.html").read_text(encoding="utf-8"))

    def test_offline_pages_are_built_but_not_indexed(self):
        sitemap = sitemap_text(self.out)
        self.assertNotIn("/offline/", sitemap)
        for code in build_site.LANGUAGES:
            page = self.built(build_site.url(code, "/offline/")).read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex">', page)
            self.assertIn('id="saved-books"', page)

    def test_read_page_can_save_each_book(self):
        for code in build_site.LANGUAGES:
            read = self.built(build_site.url(code, "/read/")).read_text(encoding="utf-8")
            files = json.loads(html.unescape(re.search(r'data-offline-files="([^"]*)"', read)[1]))
            for path in files:
                self.assertTrue(self.built(path).is_file(), path)
            self.assertIn(build_site.reader_shared(code)[1].split("?")[0], [f.split("?")[0] for f in files])
            buttons = re.findall(r'class="save-book" hidden data-book="([A-Z0-9]+)"[^>]*data-pages="([^"]*)" '
                                 r'data-files-src="([^"]*)"', read)
            self.assertEqual([b for b, _, _ in buttons], [b for b, _ in build_site.books(code)])
            for book, pages, src in buttons:
                listed = json.loads(self.built(src.split("?")[0]).read_text(encoding="utf-8"))
                pages, data = json.loads(html.unescape(pages)), listed[book]
                for path in pages:
                    self.assertTrue(path.startswith(build_site.url(code, "/")), path)
                    self.assertTrue(self.built(path).is_file(), path)
                # The chapter data each page loads: its records and its
                # language's text.
                loaded = set()
                for page in pages:
                    loaded |= set(re.findall(r'<script src="(/chapter-data/[^"]+)"></script>',
                                             self.built(page).read_text(encoding="utf-8")))
                self.assertEqual(set(data), loaded)
                for path in data:
                    self.assertTrue(self.built(path).is_file(), path)

    @every_language
    def test_a_page_loads_the_languages_it_shows(self):
        # Its own, and for a sentence not yet in it the language shown
        # instead: the first, in the site's order, that has it.
        records = [{"renderings": {"en": {}, "es": {}}}, {"renderings": {"en": {}, "fr": {}}},
                   {"renderings": {"fr": {}}}]
        self.assertEqual(build_site.page_texts(records, "es"), ["en", "es", "fr"])
        self.assertEqual(build_site.page_texts(records, "fr"), ["en", "fr"])
        self.assertEqual(build_site.page_texts(records[:1], "es"), ["es"])

    @every_language
    def test_chapter_pages_share_what_is_the_same(self):
        # The records and source words are the same on every language's page
        # of a chapter, each language's text on every page that shows it,
        # and the interface text on every chapter page of a language: each
        # is built once, not into every page.
        en, es = self.chapter_data("jhn/1"), self.chapter_data("es/jhn/1")
        self.assertEqual(en["words"], es["words"])
        self.assertEqual([r["source"] for r in en["records"]], [r["source"] for r in es["records"]])
        page = (self.out / "es/jhn/1/index.html").read_text(encoding="utf-8")
        # A page loads its own language's text, not every language's: John
        # 1 is in Spanish throughout, so the Spanish page needs no other.
        self.assertIn(f'<script src="{es["texts"]["es"]}"></script>', page)
        self.assertNotIn(f'<script src="{es["texts"]["en"]}"></script>', page)
        self.assertEqual({lang for r in es["records"] for lang in r["renderings"]}, {"es"})
        self.assertEqual([r["renderings"]["es"] for r in es["records"]],
                         [r["renderings"]["es"] for r in build_site.load_chapter("JHN", 1)[0]])
        own = json.loads(re.search(r'id="owb-data">(.*?)</script>', page, re.S)[1])
        for key in ("records", "words", "ui", "bookRefs", "books", "crossrefs"):
            self.assertNotIn(key, own)
        self.assertEqual(es["ui"], build_site.catalog("es")["reader.ui"])
        # Each page's reader keeps the meaning decisions and its own language's.
        for data in (en, es):
            langs = {d["language"] for r in data["records"] for d in r["decisions"]}
            self.assertLessEqual(langs, {None, data["lang"]})


def note(reason, alternatives=()):
    return {"decisions": [{"choice": "x", "alternatives": list(alternatives), "reason": reason}]}


class ComparisonTest(unittest.TestCase):
    """A note's reference to a chapter not translated yet carries that
    verse from a public-domain Bible, for comparison: only the verses the
    page's notes name, so the page stays small. Every book now has English,
    so these tests take Ecclesiastes out of the translated chapters."""

    def setUp(self):
        real = build_site.book_refs

        def without_ecclesiastes(lang="en"):
            out = dict(real(lang))
            out["chapters"] = {b: c for b, c in out["chapters"].items() if b != "ECC"}
            return out

        patcher = mock.patch.object(build_site, "book_refs", without_ecclesiastes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_notes_bring_only_untranslated_verses(self):
        records, _ = build_site.load_chapter("PRO", 21)
        compare = build_site.comparison_verses(records, "en")
        self.assertEqual((compare["name"], compare["lang"]), ("World English Bible", "en"))
        # Proverbs 21:6's note points to Ecclesiastes 1:2.
        self.assertEqual(compare["verses"]["ECC.1.2"], build_site.comparison_text("web")["ECC.1.2"])
        have = build_site.book_refs("en")["chapters"]
        for vid in compare["verses"]:
            book, chapter, _ = vid.split(".")
            self.assertNotIn(int(chapter), have.get(book, []), vid)

    def test_spanish_pages_compare_with_the_reina_valera(self):
        records, _ = build_site.load_chapter("PRO", 21)
        compare = build_site.comparison_verses(records, "es")
        self.assertEqual((compare["name"], compare["lang"]), ("Reina-Valera 1909", "es"))
        self.assertEqual(compare["verses"]["ECC.1.2"], build_site.comparison_text("rv1909")["ECC.1.2"])

    def test_ranges_are_capped_and_translated_chapters_skipped(self):
        have = build_site.book_refs("en")["chapters"]
        self.assertIn(10, have["LUK"])
        self.assertNotIn(9, have.get("ECC", []))
        self.assertNotIn(3, have.get("ECC", []))
        compare = build_site.comparison_verses(
            [note("As in Ecclesiastes 9:9-18, and Luke 10:7.", alternatives=["Ecclesiastes 3:4"])], "en")
        self.assertEqual(set(compare["verses"]),
                         {"ECC.3.4"} | {f"ECC.9.{v}" for v in range(9, 9 + build_site.COMPARE_MAX_VERSES)})
        self.assertIsNone(build_site.comparison_verses([note("Luke 10:7 only.")], "en"))
        self.assertIsNone(build_site.comparison_verses([note("No references here.")], "en"))

    def test_chapter_pages_embed_the_comparison(self):
        page = build_site.chapter_page("PRO", 21)
        data = page_data(page)
        self.assertIn("ECC.1.2", data["compare"]["verses"])
        # A page's comparison verses are a few kilobytes at most.
        self.assertLess(len(json.dumps(data["compare"], ensure_ascii=False)), 25000)


class SharedDataTest(unittest.TestCase):
    """Book data that pull requests adding chapters would otherwise all edit."""

    def test_every_book_is_named_in_every_language(self):
        from owb import refs
        self.assertEqual(list(build_site.BOOK_NAMES), refs.BOOK_CODES)
        for code, names in build_site.BOOK_NAMES.items():
            self.assertEqual(set(names), set(build_site.owb_languages.CODES), code)
            self.assertEqual(names["en"], refs.BOOK_NAMES[code])
            self.assertGreater(build_site.BOOK_CHAPTERS[code], 0, code)

    def test_headings_are_filed_by_book(self):
        for path in (ROOT / "data" / "headings").glob("*.json"):
            for rid in json.loads(path.read_text(encoding="utf-8"))["headings"]:
                self.assertEqual(rid.split(".")[0], path.stem, path.name)

    def test_summaries_are_well_formed(self):
        done = set(build_site.chapters())
        for path in (ROOT / "data" / "summaries").glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "ai_draft", path.name)
            self.assertTrue(data["description"], path.name)
            for chapter, summary in data["summaries"].items():
                where = f"{path.name} {chapter}"
                self.assertRegex(chapter, r"^[1-9][0-9]*$", where)
                self.assertIn((path.stem, int(chapter)), done, where)
                self.assertIn("en", summary, where)
                for lang, text in summary.items():
                    self.assertIn(lang, build_site.owb_languages.CODES, where)
                    self.assertTrue(text.strip(), where)
                    # Shown as plain text under the title: no reader settings.
                    self.assertNotIn("{{", text, where)

class SearchMetadataTest(unittest.TestCase):
    """What search engines and AI answer engines read on a page: titles,
    descriptions, addresses for verses and sections, linked data and the
    sitemaps."""

    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def page(self, rel):
        return (self.out / rel / "index.html").read_text(encoding="utf-8")

    def ld(self, page, kind):
        found = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]
        return next(d for d in found if d["@type"] == kind)

    def test_chapter_title_names_its_stories(self):
        page = self.page("jhn/3")
        self.assertIn("<title>John 3: Jesus and Nicodemus", page)
        title = re.search(r"<title>(.*?) · Open Word Bible</title>", page)[1]
        self.assertLessEqual(build_site.text_width(html.unescape(title)), build_site.TITLE_LIMIT)

    def test_chapter_heading_names_its_first_story(self):
        page = self.page("jhn/3")
        self.assertIn('<h1 id="title"><span id="title-name">John 3</span>'
                      '<span class="title-story">: Jesus and Nicodemus</span></h1>', page)
        if build_site.git_dates():
            self.assertIn('class="fine page-updated"', page)

    def test_index_pages_are_titled_as_searched(self):
        for path in build_site.catalog("en")["seo_titles"]:
            title = build_site.seo_title("en", path)
            index = self.out / path.strip("/") / "index.html"
            if index.is_file():
                self.assertIn(f"<title>{html.escape(title)} · Open Word Bible</title>",
                              index.read_text(encoding="utf-8"))
        self.assertIn('"@type":"CollectionPage"', (self.out / "articles" / "index.html").read_text(encoding="utf-8"))

    def test_search_words_lead_titles(self):
        self.assertIn("<title>Song of Songs (Song of Solomon): summary", self.page("sng"))
        self.assertIn("<title>Hesed meaning: loyal love in the Bible", self.page("terms/hesed"))
        self.assertIn("<title>Who was Nicodemus in the Bible?", self.page("names/nicodemus"))

    def test_text_links_the_people_it_names(self):
        page = self.page("jhn/3")
        self.assertRegex(page, r'<p class="chapter-summary">[^<]*'
                               r'<a class="ent-link" href="/names/nicodemus/">Nicodemus</a>')
        self.assertIn('class="verse-pages chapter-topics"', page)
        # The book of Matthew is not Matthew the apostle.
        self.assertNotIn('class="ent-link" href="/names/matthew/"', self.page("rut"))
        home = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<section class="popular"', home)
        self.assertIn('href="/jhn/3/"', home)

    def test_one_person_has_one_page(self):
        for old, new in build_site.MOVED_ENTITY_PAGES.items():
            moved = self.page(old.strip("/"))
            self.assertIn(f'<meta http-equiv="refresh" content="0; url={new}">', moved)
            self.assertNotIn("og:title", moved)
            self.assertTrue((self.out / new.strip("/") / "index.html").is_file())
        # King Saul's page is the king's; Saul of Tarsus is on his own page.
        self.assertNotIn("/act/9/", self.page("names/saul"))

    def test_famous_verses_and_chapters_have_pages(self):
        for rel in ("mat/5/3", "mat/6/9", "luk/15/11"):
            self.assertIn("<title>", self.page(rel))
        if not build_site.WORKER_PAGES:
            book, chapter = sorted(build_site.static_level_chapters())[0]
            readable = self.page(f"{book.lower()}/{chapter}/readable")
            self.assertIn('<article class="edition level-page"', readable)
            self.assertIn(f'href="/{book.lower()}/{chapter}/literal/"', self.page(f"{book.lower()}/{chapter}"))

    def test_famous_passages_have_a_hub(self):
        hub = self.page("passages")
        self.assertIn('href="/jhn/10/1-18/"', hub)
        self.assertIn('"@type":"CollectionPage"', hub)
        self.assertIn('url=/jhn/10/1-18/"', self.page("good-shepherd"))

    def test_chapter_description_is_its_summary(self):
        summary = build_site.summaries()[("JHN", 3)]["en"]
        description = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', self.page("jhn/3"))[1])
        self.assertEqual(description, build_site.shorten(summary))
        self.assertTrue(summary.startswith(description.rstrip("…")))

    def test_shorten(self):
        self.assertEqual(build_site.shorten("Short."), "Short.")
        long = "One sentence that runs on for a while. " * 8
        cut = build_site.shorten(long)
        self.assertLessEqual(build_site.text_width(cut), 160)
        self.assertTrue(cut.endswith("."))
        words = build_site.shorten("word " * 60)
        self.assertTrue(words.endswith("…"))
        self.assertLessEqual(build_site.text_width(words), 160)
        # A Japanese character is about two letters wide in results.
        self.assertLessEqual(build_site.text_width(build_site.shorten("あ" * 200)), 160)

    def test_every_verse_and_section_has_an_address(self):
        for rel in ("jhn/3", "jhn/8", "psa/23"):
            page = self.page(rel)
            text = re.search(r'<div class="text" id="text">(.*?)</div>\n', page, re.S)[1]
            ids = re.findall(r'id="(v[^"]+)"', text)
            self.assertEqual(len(ids), len(set(ids)), rel)
            verses = list(dict.fromkeys(re.findall(r'data-v="([^"]+)"', text)))
            self.assertEqual(ids, [f"v{v}" for v in verses], rel)
            heads = re.findall(r'<h2 class="section-head[^"]*" id="(s[0-9-]+)"', text)
            self.assertEqual(len(heads), text.count('class="section-head'), rel)
        self.assertIn('id="s7-53"', self.page("jhn/8"))
        # The book's outline links each heading to its section.
        self.assertIn('href="/jhn/3/#s1"', self.page("jhn"))

    def test_book_outline_has_each_chapter_summary(self):
        page = self.page("jhn")
        summary = build_site.summaries()[("JHN", 3)]["en"]
        self.assertIn(f'<span class="outline-summary">{html.escape(summary)}</span>', page)
        book = self.ld(page, "Book")
        self.assertEqual(book["name"], "John")
        self.assertEqual(book["abstract"], build_site.load_intro("JHN")["summary"])
        self.assertEqual(book["hasPart"][2]["url"], f"{build_site.SITE_URL}/jhn/3/")

    def test_chapter_links_to_its_book_introduction(self):
        self.assertIn('<p class="chapter-book"><a href="/jhn/">Introduction to John', self.page("jhn/3"))

    def test_chapter_linked_data(self):
        chapter = self.ld(self.page("jhn/3"), "Chapter")
        self.assertEqual(chapter["position"], 3)
        self.assertEqual(chapter["isPartOf"]["name"], "John")
        self.assertEqual(chapter["isPartOf"]["url"], f"{build_site.SITE_URL}/jhn/")
        self.assertEqual(chapter["description"], build_site.summaries()[("JHN", 3)]["en"])
        self.assertEqual(chapter["hasPart"][0], {"@type": "CreativeWork", "name": "Jesus and Nicodemus",
                                                 "url": f"{build_site.SITE_URL}/jhn/3/#s1"})

    def test_a_chapter_not_wholly_translated_is_not_indexed(self):
        partial = next(((b, c, lang) for lang in build_site.LANGUAGES for b, c in build_site.chapters()
                        if not build_site.chapter_indexed(b, c, lang)), None)
        if partial is None:
            self.skipTest("every chapter is in every language")
        book, chapter, lang = partial
        rel = build_site.url(lang, build_site.chapter_url(book, chapter)).strip("/")
        page = self.page(rel)
        self.assertIn('<meta name="robots" content="noindex, follow">', page)
        self.assertNotIn('rel="canonical"', page)
        self.assertNotIn(f'hreflang="{lang}" href', page)
        self.assertNotIn(f"<loc>{build_site.SITE_URL}/{rel}/</loc>", sitemap_text(self.out))
        english = self.page(build_site.chapter_url(book, chapter).strip("/"))
        self.assertNotIn(f'hreflang="{lang}" href', english)

    @every_language
    def test_sitemaps_list_each_language_and_its_alternates(self):
        index = (self.out / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("<sitemapindex", index)
        self.assertIn(f"<loc>{build_site.SITE_URL}/sitemap-en-chapters.xml</loc>", index)
        # No verse page is among the pages Google is asked to index
        # (build_site.in_core), so there is no verse sitemap.
        self.assertNotIn(f"<loc>{build_site.SITE_URL}/sitemap-en-verses.xml</loc>", index)
        en = (self.out / "sitemap-en-chapters.xml").read_text(encoding="utf-8")
        row = re.search(rf"<url><loc>{build_site.SITE_URL}/jhn/3/</loc>.*?</url>", en)[0]
        self.assertIn(f'hreflang="es" href="{build_site.SITE_URL}/es/jhn/3/"', row)
        self.assertIn(f'hreflang="x-default" href="{build_site.SITE_URL}/jhn/3/"', row)

    def test_sitemap_lastmod_comes_from_git(self):
        dates = {"content/JHN/JHN.3.1-21.json": "2026-11-01", "data/headings/JHN.json": "2026-11-03"}
        with mock.patch.object(build_site, "git_dates", return_value=dates):
            files = build_site.sitemaps([build_site.SitemapEntry("en", "/jhn/3/", tuple(dates)),
                                         build_site.SitemapEntry("en", "/about/")])
        self.assertIn("<loc>https://openwordbible.org/jhn/3/</loc><lastmod>2026-11-03</lastmod>",
                      files["sitemap-en-chapters.xml"])
        self.assertIn("<loc>https://openwordbible.org/about/</loc></url>", files["sitemap-en-pages.xml"])

    def test_sitemaps_are_split_by_kind_of_page(self):
        kinds = {"/jhn/3/": "chapters", "/jhn/3/16/": "verses", "/jhn/": "books", "/1co/13/": "chapters",
                 "/word/g26-agape/": "words", "/word/greek/2/": "words", "/articles/the-niv/": "articles",
                 "/for/preachers/": "pages", "/": "pages", "/plans/john-in-21-days/": "pages"}
        for path, kind in kinds.items():
            self.assertEqual(build_site.sitemap_kind(path), kind, path)

    @every_language
    def test_article_is_marked_as_an_article(self):
        article = next(a for a in build_site.load_articles("en") if a["slug"] == "how-reliable-is-the-text")
        page = self.page("articles/how-reliable-is-the-text")
        self.assertIn('<meta property="og:type" content="article">', page)
        self.assertIn(f'<meta property="article:published_time" content="{article["date"]}">', page)
        data = self.ld(page, "Article")
        self.assertEqual(data["abstract"], article["summary"])
        self.assertEqual(data["creativeWorkStatus"], "Draft")
        es = self.ld(self.page("es/articles/how-reliable-is-the-text"), "Article")
        self.assertEqual(es["translationOfWork"]["url"], f"{build_site.SITE_URL}/articles/how-reliable-is-the-text/")

    @every_language
    def test_book_intro_answers_its_questions(self):
        # Each introduction's sections open with the answer, so its page
        # names the questions and gives those opening paragraphs.
        faq = self.ld(self.page("heb"), "FAQPage")["mainEntity"]
        who = next(q for q in faq if q["name"] == "Who wrote Hebrews, and when?")
        self.assertTrue(who["acceptedAnswer"]["text"].startswith("No one knows who wrote Hebrews."))
        self.assertNotIn("](", " ".join(q["acceptedAnswer"]["text"] for q in faq))
        es = self.ld(self.page("es/heb"), "FAQPage")["mainEntity"]
        self.assertEqual(len(es), 2)

    def test_key_term_is_a_defined_term(self):
        term = next(iter(build_site.validate.KEY_TERMS.values()))
        page = self.page(build_site.term_path(term).strip("/"))
        data = self.ld(page, "DefinedTerm")
        self.assertEqual(data["alternateName"], term["lemma"])
        self.assertEqual(data["inDefinedTermSet"]["url"], f"{build_site.SITE_URL}/terms/")
        self.assertEqual(data["termCode"], build_site.term_strong(term))
        # The page opens with a definition, which is also its description.
        lead = html.unescape(re.search(r'<p class="dek term-def">(.*?)</p>', page)[1])
        self.assertTrue(lead.startswith(f"{term['lemma']} (Greek, Strong’s {build_site.term_strong(term)})"), lead)
        self.assertEqual(data["description"], lead)

    @every_language
    def test_link_previews_name_a_locale(self):
        self.assertIn('<meta property="og:locale" content="en_US">', self.page("jhn/3"))
        self.assertIn('<meta property="og:locale" content="pt_BR">', self.page("pt/jhn/3"))

    def test_english_chapter_and_verse_pages_have_markdown_copies(self):
        for path in ("jhn/3", "jhn/3/16"):
            page = (self.out / path / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<link rel="alternate" type="text/markdown" href="/{path}/index.md">', page)
            text = (self.out / path / "index.md").read_text(encoding="utf-8")
            self.assertIn(f"Source: {build_site.SITE_URL}/{path}/", text)
        self.assertIn("**16** For God", (self.out / "jhn/3/index.md").read_text(encoding="utf-8"))
        self.assertFalse((self.out / "es/jhn/3/index.md").exists())

    def test_topics_and_articles_have_markdown_copies(self):
        for path in ("topics/anxiety", "articles/jerome-and-the-vulgate"):
            page = (self.out / path / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<link rel="alternate" type="text/markdown" href="/{path}/index.md">', page)
            text = (self.out / path / "index.md").read_text(encoding="utf-8")
            self.assertIn(f"Source: {build_site.SITE_URL}/{path}/", text)
        self.assertIn("## Philippians 4:6\u20137", (self.out / "topics/anxiety/index.md").read_text(encoding="utf-8"))

    def test_llms_full_txt_holds_the_english_text(self):
        text = (self.out / "llms-full.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(f"# {build_site.SITE_NAME}"))
        self.assertIn("## John 3", text)
        self.assertIn("**16** For God", text)
        self.assertIn("/llms-full.txt", (self.out / "llms.txt").read_text(encoding="utf-8"))


class VersePageTest(unittest.TestCase):
    def test_every_verse_of_the_day_with_records_has_a_page(self):
        ids = build_site.verse_page_ids()
        votd = {v for v in build_site.VERSES_OF_THE_DAY if build_site.verse_records(v)}
        self.assertEqual(set(build_site.verse_of_the_day_ids()), votd)
        self.assertLessEqual(votd, set(ids))
        self.assertIn("JHN.3.16", ids)
        self.assertEqual(build_site.verse_page_url("JHN.3.16"), "/jhn/3/16/")

    def test_verse_numbers_link_to_their_verse_pages(self):
        page = build_site.chapter_page("JHN", 3, "en")
        self.assertIn('<sup><a class="vn-link" href="/jhn/3/16/">16</a></sup>', page)
        verse = build_site.verse_page("JHN.3.16", "en")
        self.assertIn("<h2>What does John 3:16 mean?</h2>", verse)
        self.assertRegex(verse, r'<a class="button ghost" href="/jhn/3/\d+/" rel="prev">')

    @every_language
    def test_a_verse_page_shows_public_domain_bibles_for_comparison(self):
        page = build_site.verse_page("JHN.3.16", "en")
        self.assertIn("<h2>John 3:16 in other translations</h2>", page)
        self.assertIn("<dt>World English Bible</dt>", page)
        self.assertIn(html.escape(build_site.comparison_text("web")["JHN.3.16"], quote=False), page)
        self.assertIn("<dt>Reina-Valera 1909</dt>", build_site.verse_page("JHN.3.16", "es"))

    def test_a_verse_page_shows_three_levels_the_original_and_the_reasoning(self):
        page = build_site.verse_page("JHN.3.16", "en")
        levels = build_site.verse_levels("JHN.3.16", "en")
        for code in "LBR":
            self.assertIn(html.escape(levels[code], quote=False), page)
        self.assertIn("<title>John 3:16: meaning, Greek and translation · Open Word Bible</title>", page)
        # The Greek comes from the source data, word by word.
        _, words = build_site.load_chapter("JHN", 3)
        self.assertIn(words["JHN.3.16"][0]["text"], page)
        self.assertIn(", ἵνα", page)
        record = build_site.verse_records("JHN.3.16")[0]
        reason = next(d["reason"] for d in record["decisions"] if d["layer"] == "meaning")
        self.assertIn(html.escape(build_site.markup.render(reason), quote=False), page)
        self.assertIn('href="/jhn/3/#v16"', page)
        data = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]
        work = next(d for d in data if d["@type"] == "CreativeWork")
        self.assertEqual(work["text"], levels["B"])
        self.assertEqual(work["creativeWorkStatus"], "Draft")

    def test_a_verse_page_is_only_in_languages_it_is_translated_into(self):
        for vid in build_site.verse_page_ids():
            for lang in build_site.verse_page_languages(vid):
                self.assertTrue(all(lang in r["renderings"] for r in build_site.verse_records(vid)), (vid, lang))

    def test_chapter_links_its_verse_pages(self):
        if build_site.WORKER_PAGES:
            # Every verse number links its page; under the text, the chapter's other levels.
            self.assertIn('<a href="/jhn/3/literal/">Literal</a>', build_site.verse_page_links("JHN", 3, "en"))
            return
        self.assertIn('<a href="/jhn/3/16/">John 3:16</a>', build_site.verse_page_links("JHN", 3, "en"))
        none = next((b, c) for b, c in build_site.chapters() if not build_site.verse_pages_in_chapter(b, c))
        self.assertEqual(build_site.verse_page_links(*none, "en"), "")


class SpriteTest(unittest.TestCase):
    def test_icons_come_from_the_sprite(self):
        text, href = build_site.sprite()
        for name in build_site.ICONS:
            self.assertIn(f'<symbol id="{name}"', text)
        self.assertIn('<symbol id="mark"', text)
        self.assertEqual(build_site.icon(build_site.ICONS["home"]),
                         f'<svg class="icon" width="18" height="18" aria-hidden="true"><use href="{href}#home"/></svg>')
        # An icon not in ICONS is still drawn whole.
        self.assertIn('<path d="M1 1"/>', build_site.icon('<path d="M1 1"/>'))
        # The offline worker keeps it, so icons show with no connection.
        self.assertIn(json.dumps(href), build_site.service_worker())

    def test_footer_book_names_parse(self):
        # nav-<lang>.js carries the book names that "Continue reading" and
        # the recently read links show, not every page.
        self.assertNotIn("data-books", build_site.resume_link("fr"))
        names = json.loads(build_site.nav_script("fr")[0].split("window.OWB_FOOT=", 1)[1].split(";\n", 1)[0])["books"]
        self.assertEqual(names["JHN"], build_site.BOOK_NAMES["JHN"]["fr"])

    def test_language_names_never_nest_brackets(self):
        self.assertEqual(build_site.unbracket("Chinese (Simplified)"), "Chinese, Simplified")
        self.assertEqual(build_site.unbracket("中国語（簡体字）", "ja"), "中国語、簡体字")
        self.assertEqual(build_site.unbracket("چینی (ساده‌شده)", "fa"), "چینی، ساده‌شده")
        self.assertEqual(build_site.unbracket("Spanish"), "Spanish")


class NoteReasonsTest(unittest.TestCase):
    def test_footnotes_carry_their_reasons_in_the_page(self):
        # The reasoning is what the site shows that no other Bible does:
        # it is in the page as served, under each footnote, not only in
        # the reader's data.
        records, words = build_site.load_chapter("JHN", 3)
        notes = [d for r in records for d in build_site.footnote_decisions(r, "en")]
        page = build_site.chapter_notes(records, 3, "en", words)
        self.assertEqual(page.count('<details class="note-why">'), sum(1 for d in notes if d.get("reason")))
        first = next(d for d in notes if d.get("reason"))
        self.assertIn(html.escape(build_site.markup.render(first["reason"]), quote=False), page)

    def test_a_reason_not_translated_is_marked_english(self):
        records, words = build_site.load_chapter("JHN", 3)
        translated = build_site.page_notes(records, "es")
        page = build_site.chapter_notes(records, 3, "es", words)
        for r in records:
            for d in build_site.footnote_decisions(r, "es"):
                own = translated.get(r["id"], {}).get(d["id"], {}).get("reason")
                if own:
                    self.assertIn(html.escape(build_site.markup.render(own), quote=False), page)
                elif d.get("reason"):
                    reason = html.escape(build_site.markup.render(d["reason"]), quote=False)
                    self.assertIn(f'<p lang="en">{reason}</p>', page)



class LinkedPagesTest(unittest.TestCase):
    """Pages that tie passages together in the HTML as served: each verse's
    strongest cross-references, a page per journey, and the Old Testament
    quotations in the New."""

    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def page(self, rel):
        return (self.out / rel / "index.html").read_text(encoding="utf-8")

    def test_chapter_links_its_cross_references(self):
        page = self.page("jhn/3")
        block = re.search(r'<details class="xr-static">(.*?)</details>', page, re.S)[1]
        self.assertIn('<a href="#v16">16</a>', block)
        rows = re.findall(r"<li>(.*?)</li>", block)
        self.assertTrue(rows)
        for row in rows:
            links = re.findall(r'<a href="(/[a-z0-9]+/\d+/#v\d+)">', row)
            self.assertTrue(1 <= len(links) <= build_site.STATIC_CROSSREFS, row)

    @every_language
    def test_each_journey_has_a_page(self):
        ids = [j["id"] for j in build_site.journeys()]
        for lang in ("en", "ja"):
            index = self.page(build_site.url(lang, "/journeys/").strip("/"))
            for jid in ids:
                self.assertIn(f'href="{build_site.journeys_url(lang, jid)}" data-journey="{jid}"', index)
        page = self.page("journeys/paul-1")
        self.assertIn("<h1>Paul&#x27;s first journey</h1>", page)
        stops = re.search(r'<ol class="jr-stops">(.*?)</ol>', page, re.S)[1]
        self.assertIn('href="/act/13/#v4"', stops)
        # The route is a map image (static_maps.journey_svg), not a script.
        self.assertIn('<img src="/maps/journeys/paul-1.svg"', page)
        self.assertTrue((self.out / "maps" / "journeys" / "paul-1.svg").is_file())
        self.assertNotIn('id="jr-data"', page)
        # The journeys page is indexed, each journey's own page not
        # (build_site.in_core).
        self.assertIn("/journeys/</loc>", sitemap_text(self.out))
        self.assertNotIn("journeys/paul-1/", sitemap_text(self.out))

    def test_quotations_page(self):
        page = self.page("quotations")
        self.assertIn("<h1>The Old Testament in the New</h1>", page)
        # Matthew 2:6 quotes Micah 5:2 (5:1 in Hebrew Bibles), linked as the NIV.
        row = re.search(r'<li><p class="q-text">[^<]*</p><p class="q-refs"><a href="/mat/2/#v6">.*?</li>', page)[0]
        self.assertIn('href="/mic/5/#v2"', row)
        self.assertIn("Bethlehem", row)
        self.assertEqual(page.count('<p class="q-text"'), len(build_site.quotations()))
        for lang in build_site.LANGUAGES:
            self.assertTrue((self.out / build_site.url(lang, "/quotations/").strip("/") / "index.html").is_file())


class EntityPagesTest(unittest.TestCase):
    """A page for each person, place, people and glossary word the reader's
    cards explain, in English and wherever another language names it."""

    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def page(self, rel):
        return (self.out / rel / "index.html").read_text(encoding="utf-8")

    def ld(self, page):
        return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]

    def test_places_and_journeys_have_map_images(self):
        page = self.page("names/capernaum")
        self.assertIn('<img src="/maps/places/capernaum.svg" alt="Where it is: Capernaum" width="400"', page)
        svg = (self.out / "maps" / "places" / "capernaum.svg").read_text(encoding="utf-8")
        self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"'))
        self.assertIn("<title>Capernaum</title>", svg)
        place = next(d for d in self.ld(page) if d.get("@type") == "Place")
        self.assertEqual(place["hasMap"], build_site.SITE_URL + "/maps/places/capernaum.svg")
        for j in build_site.journeys():
            self.assertTrue((self.out / "maps" / "journeys" / f"{j['id']}.svg").is_file(), j["id"])
        # Every language built: a pull request may build only some of them.
        for lang in build_site.LANGUAGES:
            rel = build_site.url(lang, "/journeys/paul-2/").strip("/")
            self.assertIn('<img src="/maps/journeys/paul-2.svg"', self.page(rel), lang)

    def test_person(self):
        page = self.page("names/david")
        self.assertIn("<h1>David</h1>", page)
        person = next(d for d in self.ld(page) if d["@type"] == "Person")
        # David has a full entry (data/entries/david.json): its answer describes him.
        self.assertTrue(person["description"].startswith("David was Israel"))
        self.assertIn('<a href="/1sa/16/#v13">16</a>', page)
        self.assertIn('<meta name="description" content="David was Israel', page)

    def test_person_without_an_entry(self):
        # Described by the note on the reader's card.
        path = "/names/solomon/"
        self.assertNotIn(path, build_site.entries())
        page = self.page("names/solomon")
        person = next(d for d in self.ld(page) if d["@type"] == "Person")
        self.assertTrue(person["description"].startswith("Son of David"))
        self.assertIn('<a href="/2sa/12/#v24">12</a>', page)
        self.assertIn('<meta name="description" content="Son of David', page)

    def test_place_and_its_names(self):
        # Jerusalem's Hebrew and Greek words share one page, with its point.
        page = self.page("names/jerusalem")
        place = next(d for d in self.ld(page) if d["@type"] == "Place")
        self.assertEqual(len(place["alternateName"]), len(set(place["alternateName"])))
        self.assertGreater(len(place["alternateName"]), 1)
        self.assertAlmostEqual(place["geo"]["latitude"], 31.8, places=0)

    def test_glossary_word(self):
        page = self.page("glossary/sabbath")
        term = next(d for d in self.ld(page) if d["@type"] == "DefinedTerm")
        self.assertEqual(term["inDefinedTermSet"]["url"], build_site.SITE_URL + "/glossary/")
        self.assertIn('href="/glossary/sabbath/"', self.page("glossary"))
        self.assertIn('href="/names/david/"', self.page("names"))

    def test_in_the_sitemap_and_linked_from_the_cards(self):
        # Only people and places with a full entry are in the sitemap
        # (build_site.in_core); every name page is still linked.
        sitemap = sitemap_text(self.out)
        self.assertIn("/names/simon-peter/", sitemap)
        self.assertEqual("/names/david/" in sitemap, "/names/david/" in build_site.entries())
        cards = page_data(self.page("1sa/16"))["cards"]["list"]
        self.assertIn("/names/david/", {c.get("href") for c in cards})

    @every_language
    def test_in_other_languages_where_we_know_the_name(self):
        """A page in each language that names the entity: Japanese from how
        its word-linked text renders the name, with the English note marked
        as English; the glossary also from its translated cards. No name,
        no page (build_site.entity_local). The most-named people and places
        have translated name cards (data/cards/es/names.json), so David has a
        Spanish page and Boaz, whose card is not translated, has none."""
        self.assertFalse((self.out / "es" / "names" / "boaz").exists())
        self.assertIn("<h1>David</h1>", self.page("es/names/david"))
        name = build_site.entity_local("/names/david/", "ja")["name"]
        self.assertFalse(name.isascii())
        page = self.page("ja/names/david")
        self.assertIn(f"<h1>{html.escape(name)}</h1>", page)
        self.assertIn('<p class="dek" lang="en">Israel', page)
        self.assertIn('<a href="/ja/1sa/16/#v13">16</a>', page)
        # Its note is still English, so the Japanese page is not offered to
        # Google (build_site.entity_indexed), and nor are names in other
        # languages at all (build_site.in_core).
        self.assertIn('<meta name="robots" content="noindex, follow">', page)
        self.assertNotIn('<link rel="alternate" hreflang="ja"', self.page("names/david"))
        self.assertNotIn('hreflang="es" href="https://openwordbible.org/es/names/david/"', self.page("names/david"))
        self.assertNotIn("/ja/names/david/", sitemap_text(self.out))
        # A name found in only a verse or two, with no full entry, has its
        # page but is left out of the index.
        self.assertIn('<meta name="robots" content="noindex, follow">', self.page("names/boaz"))
        self.assertNotIn("/names/boaz/", sitemap_text(self.out))
        self.assertIn('href="/ja/names/david/"', self.page("ja/names"))
        cards = page_data(self.page("ja/1sa/16"))["cards"]["list"]
        self.assertIn("/ja/names/david/", {c.get("href") for c in cards})
        glossary = next(p for p in build_site.entities()[0] if p.startswith("/glossary/")
                        and "es" in build_site.entity_languages(p))
        local = build_site.entity_local(glossary, "es")
        self.assertEqual(local["note_lang"], "es")
        page = self.page("es" + glossary.rstrip("/"))
        self.assertIn(f'<p class="dek">{html.escape(local["note"])}</p>', page)
        self.assertIn(f'href="/es{glossary}"', self.page("es/glossary"))

    def test_a_japanese_name_leaves_its_particle(self):
        self.assertEqual(build_site._JA_NAME_PARTICLE.sub(r"\1", "キルへ"), "キル")
        self.assertEqual(build_site._JA_NAME_PARTICLE.sub(r"\1", "エルサレムから"), "エルサレム")
        self.assertEqual(build_site._JA_NAME_PARTICLE.sub(r"\1", "警吏たち"), "警吏たち")

    def test_full_entry(self):
        """A name with a full entry (data/entries/) opens with its answer,
        which is also its description, and carries its questions as FAQPage
        data; the relation it states shows, inverted, on the other page."""
        page = self.page("names/barnabas")
        entry = build_site.entries()["/names/barnabas/"]
        answer = build_site.entry_plain(entry["en"]["answer"])
        self.assertIn('<p class="dek ent-answer">Barnabas was a Levite', page)
        self.assertIn(f'<meta name="description" content="{html.escape(answer[:60])}', page)
        types = {d["@type"] for d in self.ld(page)}
        self.assertLessEqual({"Person", "WebPage", "FAQPage", "BreadcrumbList"}, types)
        faq = next(d for d in self.ld(page) if d["@type"] == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), len(entry["en"]["faq"]))
        # Key passages are quoted from the translation.
        self.assertIn(build_site.verse_levels("ACT.9.27", "en")["B"][:40], page)
        self.assertIn('href="/names/paul/"', page)
        self.assertIn('href="/names/barnabas/"', self.page("names/paul"))
        self.assertIn("Birthplace of", self.page("names/tarsus"))
        self.assertIn("/names/barnabas/", sitemap_text(self.out))

    def test_entry_links_lead_to_pages(self):
        """Every page an entry links to or relates is built."""
        for path, e in build_site.entries().items():
            text = json.dumps(e["en"], ensure_ascii=False)
            targets = [r["to"] for r in e.get("relations", [])]
            targets += [it["to"] for it in e["en"].get("items", []) if "to" in it]
            targets += [m[1] for m in build_site.ENTRY_MARKUP.findall(text) if m[0] == "link"]
            for target in [path] + targets:
                with self.subTest(path=path, target=target):
                    self.assertTrue((self.out / target.strip("/") / "index.html").is_file())

    def test_disambiguation(self):
        page = self.page("names/mary")
        self.assertIn("<h1>Mary</h1>", page)
        self.assertIn('href="/names/mary-magdalene/"', page)
        self.assertIn("ItemList", {d["@type"] for d in self.ld(page)})
        self.assertIn('href="/names/mary/"', self.page("names"))
        self.assertIn("/names/mary/", sitemap_text(self.out))

if __name__ == "__main__":
    unittest.main()
