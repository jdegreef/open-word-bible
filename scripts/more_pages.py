"""Pages and files added to the site by scripts/build_site.py, kept apart from
it so each can be read on its own. Every function takes the build_site module
as `bs` (build_site imports this module, so this one does not import it) and
uses its page(), url(), records and words.

    english_pages(bs)   {path: html} of the English-only pages
    site_files(bs)      {path: text} of the data files

Each page here is in English only, like the timeline and the word pages:
its explanations are written for English readers first, and the build gives
it hreflang for English alone.
"""
import datetime
import html
import json
import re
import urllib.parse

import hub_pages
from owb import readability

# --- Grammar in plain words (/grammar/) -------------------------------------
#
# The reader's interlinear names a word's grammar ("Verb · aorist active
# indicative · 3rd person singular", owb/morph.py); /grammar/ says what each
# of those terms means, with an example from our own text. Each term's id is
# the one web/reader.js links to (grammarAnchor there): grc-<feature>-<code
# letter> for Greek, hbo-stem-<letter> and hbo-<feature>-<letter> for Hebrew.

GRAMMAR_PATH = "/grammar/"

GREEK_SECTIONS = (
    ("tense", "Greek verbs: tense", "In Greek the tense says less about when an action happened than about how "
     "the writer looks at it: as a whole, as going on, or as done with a result that lasts. Time comes mostly "
     "from the mood and the context.", (
        ("P", "Present", "The action seen as going on or repeated: “is saying”, “keeps on believing”. In the "
         "indicative it is usually present time."),
        ("I", "Imperfect", "The present's past: an action going on or repeated in the past: “was teaching”, "
         "“used to go”."),
        ("F", "Future", "An action still to come: “will see”."),
        ("A", "Aorist", "The action seen as a whole, without saying whether it went on: “he came”, “believe!”. "
         "In the indicative it is usually past; elsewhere it carries no time at all. It is the commonest tense in "
         "the New Testament."),
        ("R", "Perfect", "An action completed with a result that still stands: “it is written” (and still "
         "reads so), “I have loved”."),
        ("L", "Pluperfect", "The perfect's past: a result that stood at some past time: “had come”."),
    )),
    ("voice", "Greek verbs: voice", "Voice says how the subject is involved in the action.", (
        ("A", "Active", "The subject does the action: “God loved”."),
        ("M", "Middle", "The subject acts for itself or on itself, or is closely involved: “he washed (himself)”."),
        ("P", "Passive", "The subject receives the action: “was born”, “will be called”."),
        ("D", "Middle (deponent)", "A verb that has only middle forms but active meaning, such as ἔρχομαι, "
         "“come”. Many grammars now just call these middle verbs."),
    )),
    ("mood", "Greek verbs: mood", "Mood says how the action is put forward: as a fact, a possibility, a wish "
     "or a command, or as a noun or adjective.", (
        ("I", "Indicative", "A statement or question about what is: “Jesus wept”."),
        ("S", "Subjunctive", "What may or should happen, often after “that”, “so that”, “if” or “let us”: “so "
         "that everyone who believes may have life”."),
        ("O", "Optative", "A wish or a remote possibility: “may it never be!”. Rare in the New Testament."),
        ("M", "Imperative", "A command or request: “follow me”."),
        ("N", "Infinitive", "The verb as a noun: “to give”, “to be saved”."),
        ("P", "Participle", "The verb as an adjective, often turned into a clause in English: “the one "
         "believing” becomes “whoever believes”, “having said this” becomes “after he said this”."),
    )),
    ("case", "Greek nouns: case", "A Greek noun's ending shows its job in the sentence, so Greek can put words "
     "in almost any order. English mostly shows the same jobs by word order and small words such as “of” and "
     "“to”.", (
        ("N", "Nominative", "The subject: “the Word was God”."),
        ("G", "Genitive", "Usually “of”: whose it is, what it is part of or made of, or where it comes from: "
         "“the love of God”. Which “of” is meant (God's love for us, or our love for God) is one of the commonest "
         "meaning decisions in the notes."),
        ("D", "Dative", "Usually “to”, “for”, “with” or “by”: the one something is given to, or the means: “he "
         "gave them power”."),
        ("A", "Accusative", "The direct object: “God loved the world”, and the goal after some prepositions."),
        ("V", "Vocative", "Someone spoken to: “Lord!”, “brothers and sisters”."),
    )),
)

HEBREW_SECTIONS = (
    ("stem", "Hebrew verbs: stem", "A Hebrew verb root is made into several stems (binyanim). Each stem shifts "
     "the root's meaning in a regular way, so one root can give “break”, “be broken” and “smash to pieces”.", (
        ("q", "Qal", "The plain stem, with the root's basic meaning: “he wrote”, “they went”. Most verbs are Qal."),
        ("N", "Niphal", "Usually the passive or reflexive of the Qal: “was written”, “hid himself”."),
        ("p", "Piel", "Often an intensive or causative sense: “smash”, “teach” (make learn), or a verb made from "
         "a noun."),
        ("P", "Pual", "The passive of the Piel: “was taught”."),
        ("h", "Hiphil", "Usually causative: “make (someone) do”: “he brought out” (made go out), “saved”."),
        ("H", "Hophal", "The passive of the Hiphil: “was brought out”."),
        ("t", "Hithpael", "Reflexive or done back and forth: “consecrate yourselves”, “walk about”, “pray”."),
    )),
    ("conj", "Hebrew verbs: form", "Hebrew verb forms say less about past or future than English tenses do. "
     "The form, the word “and” in front of it, and the story's flow decide the time.", (
        ("p", "Perfect (qatal)", "A whole, often completed action: “he created”, “I have chosen”. In prophecy it "
         "can present a future as certain."),
        ("q", "Perfect with “and” (weqatal)", "Usually carries on a future, a command or a habit: “and you shall "
         "love”."),
        ("i", "Imperfect (yiqtol)", "An action not seen as complete: future, habit, or what may or should happen: "
         "“he will reign”, “they used to say”."),
        ("w", "Past narrative (wayyiqtol)", "The form that moves a story along: “and God said … and there was "
         "light”. English usually drops its “and”."),
        ("h", "Cohortative", "“Let me” or “let us”: “let us make”."),
        ("j", "Jussive", "“Let him”, “may it”: “let there be light”."),
        ("v", "Imperative", "A command: “go!”, “listen!”."),
        ("r", "Participle", "An ongoing action or a person who does it: “the one who forms”, “keeping”."),
        ("a", "Infinitive absolute", "Often doubles a verb for emphasis: “you will surely die” is “dying you "
         "will die”."),
        ("c", "Infinitive construct", "The verb as a noun, often after a preposition: “to keep”, “when he "
         "heard”."),
    )),
    ("state", "Hebrew nouns: state", "Hebrew has no word for “of” between nouns. Instead the first noun takes "
     "a shorter form, the construct state.", (
        ("a", "Absolute", "A noun's ordinary form: “king”."),
        ("c", "Construct", "A noun bound to the next: “king of” in “the king of Israel”. Notes often weigh what the "
         "link means, as with Greek's genitive."),
    )),
)


def _greek_feature(code):
    """{feature: letter} for a Greek code such as V-2AAI-3S or N-GSF."""
    out = {}
    parts = code.split("-")
    if parts[0] == "V" and len(parts) > 1:
        verb = parts[1].lstrip("2")
        if len(verb) >= 3:
            out.update(tense=verb[0], voice=verb[1], mood=verb[2])
    elif len(parts) > 1 and parts[1] and parts[1][0] in "NGDAV":
        out["case"] = parts[1][0]
    return out


def _hebrew_feature(code):
    out = {}
    if code.startswith("V") and len(code) >= 3:
        out.update(stem=code[1], conj=code[2])
    elif code[:1] in ("N", "A") and len(code) >= 2 and code[-1] in "ac" and len(code) >= 4:
        out["state"] = code[-1]
    return out


def grammar_examples(bs):
    """{(language, feature, letter): (verse id, original word, its English)}:
    for each term, the first word in canonical order that has it and whose
    Balanced English word link is a short one."""
    wanted = {("grc", f, letter) for f, _, _, rows in GREEK_SECTIONS for letter, _, _ in rows}
    wanted |= {("hbo", f, letter) for f, _, _, rows in HEBREW_SECTIONS for letter, _, _ in rows}
    found = {}
    # John and Genesis first: their examples are the most familiar.
    order = sorted(bs.chapters(), key=lambda bc: bc[0] not in ("JHN", "GEN"))
    for book, chapter in order:
        if len(found) == len(wanted):
            break
        language = "grc" if book in bs.refs.CODE_TO_SBLGNT else "hbo"
        if not any(k[0] == language and k not in found for k in wanted):
            continue
        records, words = bs.load_chapter(book, chapter)
        by_id = {w["id"]: (vid, w) for vid, ws in words.items() for w in ws}
        for r in records:
            for a in r.get("alignments", ()):
                if a.get("language") != "en" or a.get("level") != "B" or len(a["tokens"]) > 2:
                    continue
                english = bs.markup.flat(bs.markup.render(a.get("target_span", ""))).strip(" ,.;:!?\u201c\u201d")
                if not english or len(english.split()) > 3:
                    continue
                for token in a["tokens"]:
                    if token not in by_id:
                        continue
                    vid, w = by_id[token]
                    if language == "hbo" and w.get("lang") == "A":
                        continue
                    features = (_greek_feature if language == "grc" else _hebrew_feature)(w.get("morph", ""))
                    for feature, letter in features.items():
                        key = (language, feature, letter)
                        if key in wanted and key not in found:
                            found[key] = (vid, w["text"], english)
    return found


def grammar_page(bs):
    esc = html.escape
    examples = grammar_examples(bs)

    def verse(vid):
        b, c, v = vid.split(".")
        return f'<a href="{bs.chapter_url(b, int(c))}#v{v}">{esc(bs.chapter_book(b, "en"))} {c}:{v}</a>'

    def section(language, feature, title, intro, rows):
        items = []
        for letter, name, text in rows:
            ex = examples.get((language, feature, letter))
            example = ""
            if ex:
                vid, word, english = ex
                script = ' lang="grc"' if language == "grc" else ' lang="he" dir="rtl"'
                example = (f'<p class="gr-example"><span class="gr-word"{script}>{esc(word)}</span> '
                           f'“{esc(english)}” · {verse(vid)}</p>')
            ident = f"{language}-{feature}-{letter}"
            items.append(f'<li class="gr-term" id="{ident}"><h3>{esc(name)}</h3><p>{esc(text)}</p>{example}</li>')
        return (f'<section class="gr-section" id="{language}-{feature}"><h2>{esc(title)}</h2>'
                f'<p class="dek">{esc(intro)}</p><ul class="gr-terms">{"".join(items)}</ul></section>')

    toc = " · ".join(f'<a href="#{lang}-{f}">{esc(title)}</a>'
                     for lang, sections in (("grc", GREEK_SECTIONS), ("hbo", HEBREW_SECTIONS))
                     for f, title, _, _ in sections)
    body = f"""
<header class="page-head">
<p class="eyebrow">{bs.t("en", "word.title")}</p>
<h1>Grammar in plain words</h1>
<p class="dek">What the grammar under a Greek or Hebrew word means, with an example from our own translation. Tap the grammar line in the interlinear to come here, or <a href="{FIND_PATH}">search by grammar</a>.</p>
<p class="fine">{toc}</p>
</header>
{"".join(section("grc", *s) for s in GREEK_SECTIONS)}
{"".join(section("hbo", *s) for s in HEBREW_SECTIONS)}
<div class="prose"><p class="fine">These explanations are an AI draft until a reviewer has checked them. The examples are the first word with each form in our Balanced English, found by the build from the word links.</p></div>
"""
    return bs.page("en", "Grammar in plain words", body, path=GRAMMAR_PATH, current="/read/", translated=("en",),
                   description="What Greek tenses, voices, moods and cases, and Hebrew stems, verb forms and the "
                               "construct state mean, in plain English, each with an example from the text.")


# --- Search by original word and grammar (/grammar/find/) ----------------
#
# A form over the API's /api/words/find/ (backend/api/views.py find_words):
# a dictionary form, some grammar, or both, in Greek or Hebrew, and the
# verses where such words occur. web/more.js (find) asks and draws.

FIND_PATH = "/grammar/find/"

FIND_FIELDS = {
    "grc": (("pos", "Part of speech", (("verb", "Verb"), ("noun", "Noun"), ("adjective", "Adjective"))),
            ("tense", "Tense", tuple((r[0], r[1]) for r in GREEK_SECTIONS[0][3])),
            ("voice", "Voice", tuple((r[0], r[1]) for r in GREEK_SECTIONS[1][3])),
            ("mood", "Mood", tuple((r[0], r[1]) for r in GREEK_SECTIONS[2][3])),
            ("case", "Case", tuple((r[0], r[1]) for r in GREEK_SECTIONS[3][3])),
            ("person", "Person", (("1", "1st"), ("2", "2nd"), ("3", "3rd"))),
            ("number", "Number", (("S", "Singular"), ("P", "Plural"))),
            ("gender", "Gender", (("M", "Masculine"), ("F", "Feminine"), ("N", "Neuter")))),
    "hbo": (("pos", "Part of speech", (("verb", "Verb"), ("noun", "Noun"), ("adjective", "Adjective"))),
            ("stem", "Stem", tuple((r[0], r[1]) for r in HEBREW_SECTIONS[0][3])),
            ("form", "Verb form", tuple((r[0], r[1]) for r in HEBREW_SECTIONS[1][3])),
            ("state", "State", tuple((r[0], r[1]) for r in HEBREW_SECTIONS[2][3])),
            ("person", "Person", (("1", "1st"), ("2", "2nd"), ("3", "3rd"))),
            ("gender", "Gender", (("m", "Masculine"), ("f", "Feminine"), ("c", "Common"))),
            ("number", "Number", (("s", "Singular"), ("p", "Plural"), ("d", "Dual")))),
}


def find_page(bs):
    esc = html.escape

    def fields(language):
        out = []
        for name, label, options in FIND_FIELDS[language]:
            opts = '<option value="">Any</option>' + "".join(
                f'<option value="{esc(v)}">{esc(text)}</option>' for v, text in options)
            out.append(f'<label class="find-field"><span>{esc(label)}</span>'
                       f'<select name="{name}" id="find-{language}-{name}">{opts}</select></label>')
        return "".join(out)
    books = "".join(f'<option value="{code}">{esc(bs.chapter_book(code, "en"))}</option>' for code in bs.refs.BOOK_CODES)
    data = {"api": f"{bs.API_URL}/api/words/find/", "books": {c: bs.chapter_book(c, "en") for c in bs.refs.BOOK_CODES},
            "word": bs.url("en", "/word/")}
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{GRAMMAR_PATH}">Grammar in plain words</a></p>
<h1>Search by original word and grammar</h1>
<p class="dek">Find every verse with a Greek or Hebrew word, a form, or both: every aorist imperative in John, every Hiphil of a verb, every construct noun in Genesis 1.</p>
</header>
<form class="find-form" id="find-form">
<fieldset class="find-lang"><legend>Language</legend>
<label><input type="radio" name="language" value="grc" checked> Greek (New Testament)</label>
<label><input type="radio" name="language" value="hbo"> Hebrew (Old Testament)</label>
</fieldset>
<div class="find-grid">
<label class="find-field"><span>Dictionary form</span><input type="text" name="lemma" id="find-lemma" autocomplete="off" spellcheck="false" placeholder="Paste a word, e.g. from its word page"></label>
<label class="find-field"><span>Book</span><select name="book" id="find-book"><option value="">Any</option>{books}</select></label>
</div>
<div class="find-grid" data-lang="grc">{fields("grc")}</div>
<div class="find-grid" data-lang="hbo" hidden>{fields("hbo")}</div>
<p><button class="button" type="submit">Search</button> <a class="fine" href="{GRAMMAR_PATH}">What these terms mean</a></p>
</form>
<p class="sr-only" id="find-status" aria-live="polite"></p>
<div id="find-results" class="find-results"></div>
<noscript><p class="notice">Searching needs JavaScript.</p></noscript>
<script type="application/json" id="find-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Search by original word and grammar", body, path=FIND_PATH, current="/read/",
                   translated=("en",), indexed=False, description="Find every verse with a Greek or Hebrew word or grammatical "
                                                   "form: tense, voice, mood, case, Hebrew stem and more.")


# --- Where we weren't sure (/uncertain/) ------------------------------------
#
# Every decision marked uncertain in the records: the meaning decisions,
# shared by every language, and the English wording decisions. The index
# maps them by book (the share of each book's decisions that are uncertain)
# and by kind; each book's page lists them with the verse, the choice and
# the alternatives that were weighed.

UNCERTAIN_PATH = "/uncertain/"
UNCERTAIN_SHADES = (5.0, 7.5, 10.0, 13.0)   # % at which a book's square darkens a step


def uncertain_decisions(bs):
    """({book: [(verse id, decision), ...]}, {book: decisions counted}): the
    uncertain meaning and English wording decisions, by book in reading
    order, and how many such decisions each book has in all."""
    seen, out, totals = set(), {}, {}
    for book, chapter in bs.chapters():
        records, _ = bs.load_chapter(book, chapter)
        for r in records:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            for d in r["decisions"]:
                if d["layer"] != "meaning" and d.get("language") != "en":
                    continue
                totals[book] = totals.get(book, 0) + 1
                if d.get("uncertain"):
                    out.setdefault(book, []).append((r["refs"][0], d))
    return out, totals


def uncertain_path(book=None):
    return UNCERTAIN_PATH + (f"{book.lower()}/" if book else "")


def _shade(pct):
    return sum(pct >= edge for edge in UNCERTAIN_SHADES)


def uncertain_pages(bs):
    """{path: html}: the index and a page for each book with uncertain decisions."""
    esc = html.escape
    found, totals = uncertain_decisions(bs)
    category = bs.catalog("en")["reader.ui"]["category"]
    n_all = sum(len(v) for v in found.values())
    d_all = sum(totals.values())
    by_kind = {}
    for rows in found.values():
        for _, d in rows:
            by_kind[d["category"]] = by_kind.get(d["category"], 0) + 1
    squares = []
    for book in bs.refs.BOOK_CODES:
        if book not in totals:
            continue
        n = len(found.get(book, ()))
        pct = 100 * n / totals[book]
        name = esc(bs.chapter_book(book, "en"))
        inner = f'<span class="unc-code">{esc(book)}</span><span class="unc-pct">{pct:.1f}%</span>'
        title = f"{name}: {n} of {totals[book]} decisions ({pct:.1f}%)"
        squares.append(f'<a class="unc-sq unc-{_shade(pct)}" href="{uncertain_path(book)}" title="{title}" '
                       f'aria-label="{title}">{inner}</a>' if n else
                       f'<span class="unc-sq unc-0" title="{title}">{inner}</span>')
    kinds = "".join(f'<tr><th scope="row">{esc(category.get(k, k.replace("_", " ")))}</th><td>{v:,}</td></tr>'
                    for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1]))
    legend = "".join(f'<i class="unc-sq unc-{i}"></i>' for i in range(len(UNCERTAIN_SHADES) + 1))
    body = f"""
<header class="page-head">
<p class="eyebrow">Translation</p>
<h1>Where we weren't sure</h1>
<p class="dek">Every translation decision we marked uncertain: {n_all:,} of {d_all:,} meaning and English wording decisions ({100 * n_all / max(d_all, 1):.1f}%). Each square is a book. A darker square has a larger share of uncertain decisions.</p>
</header>
<div class="unc-map">{"".join(squares)}</div>
<p class="unc-legend fine">Fewer {legend} More</p>
<div class="prose">
<p>A decision is marked uncertain when the Hebrew or Greek can fairly be read more than one way, a manuscript reading is in doubt, or a rare word's meaning is not known for sure. Poetry, with its rare words and compressed lines, has the most. Each uncertain decision names the alternatives, and many have a footnote in the reader.</p>
</div>
<h2>By kind</h2>
<table class="status-table unc-kinds"><thead><tr><th scope="col">Kind of decision</th><th scope="col">Uncertain</th></tr></thead><tbody>{kinds}</tbody></table>
"""
    pages = {UNCERTAIN_PATH: bs.page("en", "Where we weren't sure", body, path=UNCERTAIN_PATH, current="/read/",
                                     translated=("en",),
                                     description=f"All {n_all:,} translation decisions marked uncertain in the "
                                                 "Open Word Bible, mapped by book and listed with the alternatives.")}
    for book, rows in found.items():
        name = bs.chapter_book(book, "en")
        items = []
        for vid, d in rows:
            b, c, v = vid.split(".")
            layer = "Meaning" if d["layer"] == "meaning" else "English wording"
            alts = d.get("alternatives") or []
            also = f'<p class="unc-alt">Also weighed: {esc("; ".join(bs.plain(a) for a in alts))}</p>' if alts else ""
            items.append(f'<li class="unc-item"><p class="unc-meta"><a href="{bs.chapter_url(b, int(c))}#v{v}">'
                         f'{esc(name)} {c}:{v}</a> · {layer} · {esc(category.get(d["category"], d["category"]))}</p>'
                         f'<p class="unc-choice">{esc(bs.plain(d["choice"]))}</p>{also}</li>')
        path = uncertain_path(book)
        body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{UNCERTAIN_PATH}">Where we weren't sure</a></p>
<h1>{esc(name)}: uncertain decisions</h1>
<p class="dek">{len(rows):,} of {totals[book]:,} meaning and English wording decisions in {esc(name)} are marked uncertain. Each links to its verse, where the reasoning panel gives the full reason.</p>
</header>
<ol class="unc-list">{"".join(items)}</ol>
"""
        pages[path] = bs.page("en", f"{name}: where we weren't sure", body, path=path, current="/read/",
                              translated=("en",),
                              description=f"The {len(rows):,} uncertain translation decisions in {name}, "
                                          "with the alternatives weighed.")
    return pages


# --- Readability by level (/readability/) -----------------------------------
#
# The Flesch-Kincaid grade of each book's English at each level
# (owb/readability.py): a check that Readable stays plain and Literal is the
# hardest, and a guide for readers choosing a level.

READABILITY_PATH = "/readability/"


def readability_by_book(bs):
    """{book: {level: (sentences, words, syllables)}} of the English text."""
    seen, out = set(), {}
    for book, chapter in bs.chapters():
        records, _ = bs.load_chapter(book, chapter)
        for r in records:
            if r["id"] in seen or "en" not in r["renderings"]:
                continue
            seen.add(r["id"])
            for level, text in r["renderings"]["en"].items():
                plain = bs.markup.flat(bs.markup.render(text)).replace("\\v ", " ")
                c = readability.counts(plain)
                acc = out.setdefault(book, {}).setdefault(level, [0, 0, 0])
                for i in range(3):
                    acc[i] += c[i]
    return out


def readability_page(bs):
    esc = html.escape
    data = readability_by_book(bs)
    levels = bs.catalog("en")["levels"]
    whole = {lv: [sum(data[b][lv][i] for b in data if lv in data[b]) for i in range(3)] for lv in "LBR"}
    rows = []
    for book in bs.refs.BOOK_CODES:
        if book not in data:
            continue
        cells = "".join(f"<td>{readability.grade(*data[book][lv]):.1f}</td>" if lv in data[book] else "<td></td>"
                        for lv in "LBR")
        rows.append(f'<tr><th scope="row"><a href="{bs.chapter_url(book, 1)}">{esc(bs.chapter_book(book, "en"))}</a></th>{cells}</tr>')
    summary = "".join(f'<li><b>{esc(levels[lv])}</b>: grade {readability.grade(*whole[lv]):.1f}</li>' for lv in "LBR")
    head = "".join(f'<th scope="col">{esc(levels[lv])}</th>' for lv in "LBR")
    body = f"""
<header class="page-head">
<p class="eyebrow">Translation</p>
<h1>How hard is each level to read?</h1>
<p class="dek">The reading grade of our English at each level, for the whole Bible and book by book: roughly the US school grade a reader needs to follow it easily.</p>
</header>
<ul class="read-levels">{summary}</ul>
<div class="prose"><p>Grades are Flesch-Kincaid, worked out from sentence length and syllables per word. They say nothing about how well a sentence follows the original, only how easy its English is. Letters and poetry score higher than stories because their sentences are longer. The build checks that the Readable level stays the plainest.</p></div>
<div class="table-scroll"><table class="status-table"><thead><tr><th scope="col">Book</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>
"""
    return bs.page("en", "How hard is each level to read?", body, path=READABILITY_PATH, current="/read/",
                   translated=("en",), description="The reading grade of the Open Word Bible's Literal, Balanced "
                                                   "and Readable English, for the whole Bible and each book.")


# --- The people behind the text (/people/) ----------------------------------
#
# Reviewers who agreed to be named, with what they approved, and readers who
# asked to be thanked for checking sentences (GET /api/people; backend/public/).
# Drawn in the browser, since reviews land after the site is built.

PEOPLE_PATH = "/people/"


def people_page(bs):
    data = {"api": f"{bs.API_URL}/api/people", "books": {c: bs.chapter_book(c, "en") for c in bs.refs.BOOK_CODES},
            "layers": {"grc": "Greek", "hbo": "Hebrew", **{code: bs.catalog("en")["language_names"].get(code, code)
                                                             for code in bs.LANGUAGES}}}
    body = f"""
<header class="page-head">
<p class="eyebrow">About</p>
<h1>The people behind the text</h1>
<p class="dek">Every sentence is drafted with AI and stays marked as a draft until a named person reviews it. These are the reviewers who have agreed to be listed, and the readers who check sentences for us.</p>
</header>
<section class="people" id="people" aria-busy="true">
<h2>Reviewers</h2>
<div id="people-reviewers"><p class="hint">Loading…</p></div>
<h2>Readers who check sentences</h2>
<p>Anyone with an account can tap <b>Check this sentence</b> in the reader and say whether it reads clearly. Readers who tick <a href="{bs.url("en", "/account/")}#credit">Thank me by name</a> on their account page are listed here.</p>
<div id="people-checkers"></div>
</section>
<noscript><p class="notice">This list needs JavaScript.</p></noscript>
<script type="application/json" id="people-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "The people behind the text", body, path=PEOPLE_PATH, current="/about/",
                   translated=("en",), description="The reviewers who approve the Open Word Bible's sentences, "
                                                   "and the readers who check them.")


# --- Family trees (/family-trees/) ------------------------------------------
#
# The Bible's main genealogies as lines of descent, each name as our English
# spells it in the verse given (tests/test_more_pages.py checks), so a tap on
# a name lights up the same person in every line: Matthew and Luke's lines
# meet at David, Shealtiel and Zerubbabel and part again, and Matthew leaves
# out kings 1 Chronicles 3 lists.

TREES_PATH = "/family-trees/"
# Two spellings of one person, the key every line lights up by.
TREE_SAME = {"Arphaxad": "Arpachshad", "Cainan": "Kenan", "Sala": "Salmon", "Jeconiah": "Jechoniah",
             "Azariah": "Uzziah", "Abram": "Abraham"}


def _line(book, chapter, rows):
    """[(name, verse, note)] from "verse:Name|note" strings."""
    out = []
    for row in rows.split(","):
        v, _, rest = row.strip().partition(":")
        name, _, note = rest.partition("|")
        out.append((name, f"{book}.{chapter}.{v}", note))
    return out


FAMILY_TREES = [
    {"id": "adam-noah", "title": "From Adam to Noah", "ref": ("GEN", 5),
     "intro": "Genesis 5 gives each father's age when his son was born and how long he lived. Enoch does not die: God takes him.",
     "lines": [("Genesis 5", _line("GEN", 5, "3:Adam|lived 930 years, 3:Seth|912 years, 6:Enosh|905 years, 9:Kenan|910 years, "
                                     "12:Mahalalel|895 years, 15:Jared|962 years, 18:Enoch|365 years; God took him, "
                                     "21:Methuselah|969 years, 25:Lamech|777 years, 29:Noah, 32:Shem|with Ham and Japheth"))]},
    {"id": "shem-abram", "title": "From Shem to Abram", "ref": ("GEN", 11),
     "intro": "Genesis 11 carries Noah's son Shem's line on to Abram, whom God calls in the next chapter.",
     "lines": [("Genesis 11", _line("GEN", 11, "10:Shem, 10:Arpachshad, 12:Shelah, 14:Eber, 16:Peleg, 18:Reu, 20:Serug, "
                                      "22:Nahor, 24:Terah, 26:Abram|with Nahor and Haran"))]},
    {"id": "jesus", "title": "The family line of Jesus: Matthew and Luke", "ref": ("MAT", 1),
     "intro": "Matthew goes forward from Abraham through the kings, in three sets of fourteen, and names four women before Mary. "
              "Luke goes back from Jesus to Adam through David's son Nathan, not Solomon. The two meet at David and again at Shealtiel and Zerubbabel. "
              "Why they differ is an old question: one view is that Luke gives Mary's line, another that one line is legal and the other natural.",
     "lines": [("Matthew 1, from Abraham", _line("MAT", 1, "2:Abraham, 2:Isaac, 2:Jacob, 2:Judah, 3:Perez|mother Tamar, 3:Hezron, 3:Ram, "
                                                    "4:Amminadab, 4:Nahshon, 4:Salmon, 5:Boaz|mother Rahab, 5:Obed|mother Ruth, 5:Jesse, "
                                                    "6:David, 6:Solomon|mother the wife of Uriah, 7:Rehoboam, 7:Abijah, 7:Asa, 8:Jehoshaphat, "
                                                    "8:Joram, 8:Uzziah, 9:Jotham, 9:Ahaz, 9:Hezekiah, 10:Manasseh, 10:Amon, 10:Josiah, "
                                                    "11:Jechoniah, 12:Shealtiel, 12:Zerubbabel, 13:Abiud, 13:Eliakim, 13:Azor, 14:Zadok, "
                                                    "14:Achim, 14:Eliud, 15:Eleazar, 15:Matthan, 15:Jacob, 16:Joseph|husband of Mary, 16:Jesus|born of Mary")),
               ("Luke 3, which counts back from Jesus", list(reversed(_line("LUK", 3, "23:Jesus, 23:Joseph, 23:Heli, 24:Matthat, 24:Levi, 24:Melchi, 24:Jannai, "
                                                                  "24:Joseph, 25:Mattathias, 25:Amos, 25:Nahum, 25:Esli, 25:Naggai, 26:Maath, "
                                                                  "26:Mattathias, 26:Semein, 26:Josech, 26:Joda, 27:Joanan, 27:Rhesa, 27:Zerubbabel, "
                                                                  "27:Shealtiel, 27:Neri, 28:Melchi, 28:Addi, 28:Cosam, 28:Elmadam, 28:Er, 29:Joshua, "
                                                                  "29:Eliezer, 29:Jorim, 29:Matthat, 29:Levi, 30:Simeon, 30:Judah, 30:Joseph, 30:Jonam, "
                                                                  "30:Eliakim, 31:Melea, 31:Menna, 31:Mattatha, 31:Nathan, 31:David, 32:Jesse, 32:Obed, "
                                                                  "32:Boaz, 32:Sala, 32:Nahshon, 33:Amminadab, 33:Admin, 33:Arni, 33:Hezron, 33:Perez, "
                                                                  "33:Judah, 34:Jacob, 34:Isaac, 34:Abraham, 34:Terah, 34:Nahor, 35:Serug, 35:Reu, "
                                                                  "35:Peleg, 35:Eber, 35:Shelah, 36:Cainan, 36:Arphaxad, 36:Shem, 36:Noah, 36:Lamech, "
                                                                  "37:Methuselah, 37:Enoch, 37:Jared, 37:Mahalalel, 37:Cainan, 38:Enosh, 38:Seth, 38:Adam"))))]},
    {"id": "kings", "title": "The kings of Judah: 1 Chronicles and Matthew", "ref": ("1CH", 3),
     "intro": "1 Chronicles 3 lists Solomon's descendants king by king. Matthew's list, set beside it, leaves out Ahaziah, Joash, Amaziah and Jehoiakim, "
              "which keeps his second set of fourteen. Leaving out generations was a usual way to write a family line.",
     "lines": [("1 Chronicles 3", _line("1CH", 3, "10:Solomon, 10:Rehoboam, 10:Abijah, 10:Asa, 10:Jehoshaphat, 11:Joram, 11:Ahaziah, "
                                         "11:Joash, 12:Amaziah, 12:Azariah, 12:Jotham, 13:Ahaz, 13:Hezekiah, 13:Manasseh, 14:Amon, "
                                         "14:Josiah, 15:Jehoiakim, 16:Jeconiah, 17:Shealtiel, 19:Zerubbabel|son of Pedaiah")),
               ("Matthew 1", _line("MAT", 1, "6:Solomon, 7:Rehoboam, 7:Abijah, 7:Asa, 8:Jehoshaphat, 8:Joram, 8:Uzziah, 9:Jotham, "
                                    "9:Ahaz, 9:Hezekiah, 10:Manasseh, 10:Amon, 10:Josiah, 11:Jechoniah, 12:Shealtiel, 12:Zerubbabel"))]},
]


def tree_key(name):
    return TREE_SAME.get(name, name)


def family_trees_page(bs):
    esc = html.escape
    sections, toc = [], []
    for tree in FAMILY_TREES:
        cols = []
        for label, line in tree["lines"]:
            items = []
            for name, vid, note in line:
                b, c, v = vid.split(".")
                href = bs.verse_link(b, int(c), int(v)) or bs.chapter_url(b, int(c))
                key = esc(tree_key(name))
                items.append(f'<li class="ft-person" data-person="{key}"><a href="{href}" title="{esc(bs.verse_label(vid, "en"))}">'
                             f'{esc(name)}</a>{f"<span>{esc(note)}</span>" if note else ""}</li>')
            cols.append(f'<div class="ft-line"><h3>{esc(label)}</h3><ol>{"".join(items)}</ol></div>')
        sections.append(f'<section class="ft-tree" id="{tree["id"]}"><h2>{esc(tree["title"])}</h2><p>{esc(tree["intro"])}</p>'
                        f'<div class="ft-lines">{"".join(cols)}</div></section>')
        toc.append(f'<li><a href="#{tree["id"]}">{esc(tree["title"])}</a></li>')
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{bs.url("en", "/timeline/")}">Timeline</a></p>
<h1>Family trees</h1>
<p class="dek">The Bible's main family lines, name by name. Tap a name to light up the same person in every line; each name links to the verse that gives it.</p>
</header>
<ul class="ft-toc">{"".join(toc)}</ul>
<div id="family-trees">{"".join(sections)}</div>
<p class="fine">Names are spelled as our English translation spells them in each verse, so one person can appear under two spellings (Kenan and Cainan, Salmon and Sala); those still light up together.</p>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Family trees", body, path=TREES_PATH, current="/read/", translated=("en",),
                   description="The family lines of Genesis 5 and 11, Matthew 1, Luke 3 and 1 Chronicles 3, "
                               "side by side, with each name linked to its verse.")


# --- Say it (/say-it/) -------------------------------------------------------
#
# Names readers stumble on, respelled (data/pronunciations.json), each with a
# button that has the browser read the respelling aloud.

SAY_PATH = "/say-it/"


def pronunciations(bs):
    return json.loads((bs.ROOT / "data" / "pronunciations.json").read_text(encoding="utf-8"))["names"]


def say_page(bs):
    esc = html.escape
    rows = sorted(pronunciations(bs), key=lambda n: n["name"])
    # A name links to its page in People and places where one entity has
    # it (that page shows the pronunciation too), else to a search for it.
    pages = {}
    for path, e in bs.entities()[0].items():
        pages.setdefault(e["name"], []).append(path)
    groups = {}
    for n in rows:
        groups.setdefault(n["name"][0], []).append(n)
    letters = "".join(f'<a href="#say-{k}">{k}</a>' for k in groups)
    sections = "".join(
        f'<section id="say-{k}"><h2>{k}</h2><dl class="say-list">' + "".join(
            f'<div class="say-row"><dt><a href="{esc(pages[n["name"]][0]) if len(pages.get(n["name"], ())) == 1 else bs.url("en", "/search/") + "?q=" + esc(n["name"])}">{esc(n["name"])}</a></dt>'
            f'<dd><span class="say-respell">{esc(n["say"])}</span> '
            f'<button class="say-btn" type="button" data-say="{esc(n["say"].replace("-", " ").lower())}" hidden>&#9654; Say it</button></dd></div>'
            for n in names) + "</dl></section>"
        for k, names in groups.items())
    body = f"""
<header class="page-head">
<p class="eyebrow">Reading aloud</p>
<h1>How to say it</h1>
<p class="dek">{len(rows)} names that readers stumble on, respelled the way most English-speaking Bible readers say them today. The capitals mark the stressed syllable.</p>
</header>
<p class="say-letters">{letters}</p>
<div id="say-it">{sections}</div>
<p class="fine">Pronunciations differ between churches and countries, and none is how the names were said in Hebrew or Greek. On a word's own page, and when you tap a word in the reader, the original word can be read aloud too.</p>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "How to say it", body, path=SAY_PATH, current="/read/", translated=("en",),
                   description="How to pronounce over 100 Bible names, respelled with the stressed syllable "
                               "marked, and read aloud.")


# --- Debated passages (/debated/) ---------------------------------------------
#
# The verses readers most often ask about (data/debated.json): the question,
# our Balanced wording, and the readings weighed, from the verse's own meaning
# decisions, with the reasoning a tap away.

DEBATED_PATH = "/debated/"
DEBATED_FIRST = ("text_variant", "theology", "punctuation")


def debated_decisions(records, entry):
    """The meaning decisions to show for an entry: those it names, or its
    uncertain, footnoted, manuscript, theology and punctuation decisions
    (at most 3), first those with alternatives."""
    ds = [(r, d) for r in records for d in r["decisions"] if d["language"] is None]
    if entry.get("decisions"):
        return [(r, d) for r, d in ds if d["id"] in entry["decisions"]]
    picked = [(r, d) for r, d in ds
              if d.get("uncertain") or d.get("footnote") or d["category"] in DEBATED_FIRST]
    return sorted(picked, key=lambda x: not x[1]["alternatives"])[:3]


def debated_entries(bs):
    """[(entry, slug, name, ours, decisions)] for each debated verse that has
    its sentences in content/."""
    data = json.loads((bs.ROOT / "data" / "debated.json").read_text(encoding="utf-8"))["passages"]
    out = []
    for entry in data:
        vid = entry["verse"]
        b, c, _ = vid.split(".")
        records = [r for r in bs.chapter_records(b, int(c)) if vid in r["refs"]]
        if not records:
            continue
        out.append((entry, vid.lower().replace(".", "-"), bs.verse_label(vid, "en"),
                    " ".join(bs.verse_text(r, vid) for r in records), debated_decisions(records, entry)))
    return out


def debated_url(slug):
    return f"{DEBATED_PATH}{slug}/"


def debated_rows(bs, decisions, open_reason=False):
    esc = html.escape
    cats = bs.catalog("en")["reader.ui"]["category"]
    rows = []
    for _r, d in decisions:
        alts = "".join(f"<li>{esc(bs.plain(a))}</li>" for a in d["alternatives"])
        reason = (f'<p><b>Why we read it this way:</b> {esc(bs.plain(d["reason"]))}</p>' if open_reason else
                  f'<details><summary>Why we read it this way</summary><p>{esc(bs.plain(d["reason"]))}</p></details>')
        rows.append(f'<div class="deb-decision"><p class="deb-cat">{esc(cats.get(d["category"], d["category"]))}'
                    f'{" · uncertain" if d.get("uncertain") else ""}</p>'
                    f'<p class="deb-choice"><b>We read:</b> {esc(bs.plain(d["choice"]))}</p>'
                    + (f'<div class="deb-alts"><b>Also read:</b><ul>{alts}</ul></div>' if alts else "")
                    + reason + "</div>")
    return "".join(rows)


def debated_page(bs):
    esc = html.escape
    toc, items = [], []
    for entry, slug, name, ours, decisions in debated_entries(bs):
        vid = entry["verse"]
        b, c, v = vid.split(".")
        link = bs.verse_link(b, int(c), int(v)) or bs.chapter_url(b, int(c))
        items.append(f'<section class="deb-item" id="{slug}"><h2><a href="{debated_url(slug)}">{esc(entry["title"])}</a></h2>'
                     f'<p class="deb-ref">{esc(name)} · <a href="{link}">Read it</a> · '
                     f'<a href="{bs.compare_url("en", vid)}">Compare Bibles</a></p>'
                     f'<p class="deb-q">{esc(entry["question"])}</p>'
                     f'<blockquote class="deb-ours">{esc(ours)}</blockquote>{debated_rows(bs, decisions)}</section>')
        toc.append(f'<li><a href="#{slug}">{esc(name)}</a> <span>{esc(entry["title"])}</span></li>')
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{UNCERTAIN_PATH}">Where we weren't sure</a></p>
<h1>Debated passages</h1>
<p class="dek">{len(items)} verses that readers and scholars read in more than one way: the question each raises, how ours reads, the other readings, and our reasons.</p>
</header>
<ol class="deb-toc">{"".join(toc)}</ol>
{"".join(items)}
<p class="fine">Our reasons come from each verse's translation decisions, which are drafts until a named reviewer approves them. Where a reading is marked uncertain, the other is a real possibility.</p>
"""
    return bs.page("en", "Debated passages", body, path=DEBATED_PATH, current="/read/", translated=("en",),
                   description="The most debated verses of the Bible, from Isaiah 7:14 to 1 John 5:7: the "
                               "readings, and why the Open Word Bible reads as it does.")


def debated_item_pages(bs):
    """{path: html}: a page for each debated verse, titled by its reference
    and the question it raises ("Isaiah 7:14: The young woman, or the
    virgin?"), as people ask it: the question, our wording, each reading
    weighed with its reason in full, and the question and our answer as
    FAQPage data for answer engines."""
    esc = html.escape
    out = {}
    for entry, slug, name, ours, decisions in debated_entries(bs):
        vid = entry["verse"]
        b, c, v = vid.split(".")
        link = bs.verse_link(b, int(c), int(v)) or bs.chapter_url(b, int(c))
        answer = " ".join(f"{bs.plain(d['choice']).rstrip('.')}. {bs.plain(d['reason'])}" for _r, d in decisions)
        answer = answer[:1].upper() + answer[1:]
        path = debated_url(slug)
        title = f"{name}: {entry['title']}"
        body = f"""
<article class="article deb-page">
<header class="article-head">
<p class="eyebrow"><a href="{DEBATED_PATH}">Debated passages</a></p>
<h1>{esc(title)}</h1>
<p class="dek">{esc(entry["question"])}</p>
<p class="notice">An AI-assisted draft, not yet checked by a named reviewer.</p>
</header>
<h2>How the Open Word Bible reads {esc(name)}</h2>
<blockquote class="deb-ours">{esc(ours)}</blockquote>
<h2>The readings weighed</h2>
{debated_rows(bs, decisions, open_reason=True)}
<p class="actions"><a class="button" href="{link}">Read {esc(name)}</a>
<a class="button ghost" href="{bs.compare_url("en", vid)}">Compare Bibles</a>
<a class="button ghost" href="{DEBATED_PATH}">All debated passages</a></p>
</article>
{bs.ld_script({"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": "en", "mainEntity": [
    {"@type": "Question", "name": entry["question"], "acceptedAnswer": {"@type": "Answer", "text": answer}}]})}
{bs.breadcrumb_ld("en", [(bs.SITE_NAME, "/"), ("Debated passages", DEBATED_PATH), (title, path)])}
"""
        out[path] = bs.page("en", title, body, path=path, current="/read/", translated=("en",),
                            description=bs.shorten(f"{entry['question']} {ours}"), og=[("og:type", "article")])
    return out


# --- Word review (/words/review/) ----------------------------------------------
#
# Spaced review of the reader's word list (owb.words, web/site.js) on the
# schedule in OWBMemoryCore.review (web/memorize.js),
# with starter decks: the most common content words of the New Testament
# and of the Hebrew Bible. Progress is kept in this browser (owb.wordreview).

REVIEW_WORDS_PATH = "/words/review/"
DECK_SIZE = 100
_NAME_MORPH = re.compile(r"^(?:Np|N-PRI)")
# Nouns, verbs, adjectives and adverbs (Greek's capitalised lemmas are names).
_CONTENT_MORPH = {"grc": re.compile(r"^(?:N-|V-|A-|ADV)"), "hbo": re.compile(r"^[NVA][a-z]")}


def word_decks(bs):
    """{"grc": [[lemma, gloss, translit, count]], "hbo": [...]}: the most
    common nouns, verbs, adjectives and adverbs, names left out."""
    counts = {"grc": {}, "hbo": {}}
    for book, chapter in bs.chapters():
        _, words = bs.load_chapter(book, chapter)
        for verse in words.values():
            for w in verse:
                morph = w.get("morph", "")
                language = "hbo" if w["id"].startswith("o") else "grc"
                if not _CONTENT_MORPH[language].match(morph) or _NAME_MORPH.match(morph) or w.get("lang") == "A" \
                        or w["lemma"][:1].isupper():
                    continue
                counts[language][w["lemma"]] = counts[language].get(w["lemma"], 0) + 1
    entries = bs.word_entries()
    out = {}
    for language, found in counts.items():
        top = sorted(found.items(), key=lambda x: -x[1])[:DECK_SIZE]
        out[language] = [[lemma, entries[lemma]["g"][0][0] if lemma in entries and entries[lemma]["g"] else "",
                          bs.word_translit(lemma, entries.get(lemma, {"lang": language})), n] for lemma, n in top]
    return out


def word_review_page(bs):
    data = {"decks": word_decks(bs), "word": bs.url("en", "/word/")}
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{bs.url("en", "/saved/")}#words">Your word list</a></p>
<h1>Word review</h1>
<p class="dek">Learn the Greek and Hebrew words you have saved, or start with the most common ones, a few minutes a day. Words come back on a spaced schedule: sooner when you miss one, later each time you know it.</p>
</header>
<div class="wr" id="word-review">
<div class="wr-decks" id="wr-decks" role="group" aria-label="Words to review"></div>
<p class="wr-status" id="wr-status" aria-live="polite"></p>
<div class="wr-card" id="wr-card" hidden></div>
</div>
<noscript><p class="notice">Word review needs JavaScript.</p></noscript>
<p class="fine">Your progress is kept in this browser. Glosses are the commonest English word for each, from the word-for-word gloss.</p>
<script type="application/json" id="wr-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("memorize.js")}" defer></script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Word review", body, path=REVIEW_WORDS_PATH, current="/read/", translated=("en",),
                   description="Spaced review of Greek and Hebrew words: your own word list, or the 100 most "
                               "common words of the New Testament and the Hebrew Bible.")


# --- Bible stories for families (/stories/) -------------------------------------
#
# Fifty-two stories, one a week for a year, read at the Readable level in
# larger type, with a question to talk about after each (data/stories.json,
# drafts like the rest of the editorial data).

STORIES_PATH = "/stories/"


def stories(bs):
    data = json.loads((bs.ROOT / "data" / "stories.json").read_text(encoding="utf-8"))
    return data["stories"]


def story_path(n):
    return f"{STORIES_PATH}{n}/"


def story_label(bs, entry):
    a, b = bs.refs.parse(entry["from"]), bs.refs.parse(entry["to"])
    book = bs.chapter_book(a.book, "en")
    if a.chapter == b.chapter:
        return f"{book} {a.chapter}:{a.verse}-{b.verse}"
    return f"{book} {a.chapter}:{a.verse}-{b.chapter}:{b.verse}"


def story_paragraphs(bs, entry):
    """The story at the Readable level: [[verse number, text], ...] per
    paragraph, paragraphs where the chapter has them."""
    a, b = bs.refs.parse(entry["from"]), bs.refs.parse(entry["to"])
    starts = bs.paragraph_verses()
    paras, seen = [], set()
    for chapter in range(a.chapter, b.chapter + 1):
        for r in bs.chapter_records(a.book, chapter):
            vids = [v for v in r["refs"] if bs.refs.in_range(bs.refs.parse(v), a, b)]
            if not vids or r["id"] in seen:
                continue
            seen.add(r["id"])
            first = bs.refs.parse(vids[0])
            if not paras or vids[0] in starts.get((a.book, chapter), ()) or (first.verse == 1 and chapter != a.chapter):
                paras.append([])
            paras[-1].append(bs.plain(r["renderings"]["en"]["R"]))
    return [" ".join(p) for p in paras if p]


def story_pages(bs):
    esc = html.escape
    entries = stories(bs)
    pages, cards = {}, []
    for n, entry in enumerate(entries, 1):
        a = bs.refs.parse(entry["from"])
        label = story_label(bs, entry)
        reader = f'{bs.url("en", bs.chapter_url(a.book, a.chapter))}?level=R#v{a.verse}'
        text = "".join(f"<p>{esc(p)}</p>" for p in story_paragraphs(bs, entry))
        prev = (f'<a href="{story_path(n - 1)}" rel="prev">Week {n - 1}: {esc(entries[n - 2]["title"])}</a>'
                if n > 1 else "<span></span>")
        nxt = (f'<a href="{story_path(n + 1)}" rel="next">Week {n + 1}: {esc(entries[n]["title"])}</a>'
               if n < len(entries) else "<span></span>")
        body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{STORIES_PATH}">Bible stories for families</a> · Week {n}</p>
<h1>{esc(entry["title"])}</h1>
<p class="dek">{esc(label)} · <a href="{reader}">Read it in the Bible</a></p>
</header>
<p class="story-tools"><button type="button" class="chip" id="story-size" aria-pressed="false">Larger text</button></p>
<article class="story" id="story">{text}</article>
<aside class="story-talk"><h2>Talk about it</h2><p>{esc(entry["question"])}</p></aside>
<nav class="story-nav">{prev}{nxt}</nav>
<p class="fine">The story is the Open Word Bible at its Readable level. The talk question is a draft until a named reviewer approves it.</p>
<script src="{bs.asset("more.js")}" defer></script>
"""
        pages[story_path(n)] = bs.page("en", entry["title"], body, path=story_path(n), current="/read/",
                                       translated=("en",),
                                       description=f"{entry['title']} ({label}): a Bible story for families, "
                                                   f"with a question to talk about.")
        cards.append(f'<li><a href="{story_path(n)}"><span class="story-week">Week {n}</span>'
                     f'<b>{esc(entry["title"])}</b><span class="story-ref">{esc(label)}</span></a></li>')
    pages[STORIES_PATH] = bs.page("en", "Bible stories for families", f"""
<header class="page-head">
<h1>Bible stories for families</h1>
<p class="dek">{len(entries)} stories, one a week for a year, from creation to the first churches. Each is the Bible itself in plain, easy English, in large type to read aloud, with a question to talk about afterwards.</p>
</header>
<ol class="story-list">{"".join(cards)}</ol>
<p class="fine">Begin any week. The stories are in the order they happen, and each stands on its own.</p>
""", path=STORIES_PATH, current="/read/", translated=("en",),
        description="52 Bible stories for families, one a week, in plain English with a question to talk about after each.")
    return pages


# --- Classroom kit (/classroom/) --------------------------------------------------
#
# Printable interlinear worksheets: a chapter's interlinear page with
# ?worksheet=1&from=&to= hides the glosses and the English for students to
# fill in (web/more.js), with an answer key after it if &key=1. Assignments
# are a plan of the teacher's own (web/plans.js #n=&d=), which a class
# follows as a reading group.

CLASSROOM_PATH = "/classroom/"


def classroom_books(bs):
    """[[book, name, source language, {chapter: last verse}]] for the
    chapters with an interlinear page."""
    out = {}
    for book, chapter in bs.chapters():
        if not bs.chapter_indexed(book, chapter, "en"):
            continue
        verses = [bs.refs.parse(v).verse for v in bs.chapter_verses(book, chapter)]
        if verses:
            out.setdefault(book, {})[chapter] = max(verses)
    return [[book, bs.chapter_book(book, "en"), bs.source_language(book), chs] for book, chs in out.items()]


def classroom_page(bs):
    data = {"books": classroom_books(bs), "interlinear": bs.interlinear_url("JHN", 1).replace("jhn", "{b}").replace("/1/", "/{c}/"),
            "mine": bs.url("en", bs.MY_PLANS_PATH), "groups": bs.url("en", "/groups/")}
    body = f"""
<header class="page-head">
<h1>Classroom kit</h1>
<p class="dek">Worksheets to print from any chapter's Greek or Hebrew, and readings to set a class through a reading group. Everything here is free to copy, change and hand out.</p>
</header>
<section class="cls-section" id="worksheets">
<h2>Interlinear worksheets</h2>
<p>Students see each original word with its transliteration and write the English under it, then put the verse into their own words. Add the answer key to print our glosses and translation after the worksheet.</p>
<form class="cls-form" id="ws-form">
<label>Book <select name="b" id="ws-book"></select></label>
<label>Chapter <input name="c" id="ws-chapter" type="number" min="1" value="1" inputmode="numeric"></label>
<label>Verses <input name="from" id="ws-from" type="number" min="1" value="1" inputmode="numeric"></label>
<label>to <input name="to" id="ws-to" type="number" min="1" value="5" inputmode="numeric"></label>
<label class="cls-check"><input type="checkbox" name="key" id="ws-key" checked> Answer key</label>
<button class="button" type="submit">Make the worksheet</button>
</form>
<p class="fine">Five verses make about one printed page. The worksheet opens as a page to print.</p>
</section>
<section class="cls-section" id="assignments">
<h2>Readings for a class</h2>
<p>List the chapters for each lesson. Save them as a plan, then start a reading group with it and share the group's link with the class: students see each lesson's reading, mark it read, and can leave a note for the group.</p>
<ol class="cls-lessons" id="cls-lessons"></ol>
<form class="cls-form" id="cls-add">
<label>Lesson name <input id="cls-name" placeholder="Our class"></label>
<label>Chapters for the next lesson <input id="cls-chapters" placeholder="John 1, John 2"></label>
<button class="button ghost" type="submit">Add the lesson</button>
</form>
<p class="cls-status" id="cls-status" aria-live="polite"></p>
<p class="actions"><a class="button" id="cls-save" href="{data["mine"]}" hidden>Save as a plan</a>
<a class="button ghost" href="{data["groups"]}">Start a group</a></p>
</section>
<section class="cls-section">
<h2>More for teaching</h2>
<ul>
<li><a href="{STORIES_PATH}">Bible stories for families</a>: 52 stories in plain English with a question for each.</li>
<li><a href="{GRAMMAR_PATH}">Grammar in plain English</a>, and <a href="{REVIEW_WORDS_PATH}">word review</a> for vocabulary.</li>
<li><a href="{DEBATED_PATH}">Debated passages</a>, for discussion.</li>
</ul>
</section>
<noscript><p class="notice">The worksheet and lesson tools need JavaScript.</p></noscript>
<script type="application/json" id="cls-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Classroom kit", body, path=CLASSROOM_PATH, current="/read/", translated=("en",),
                   description="Printable Greek and Hebrew interlinear worksheets with answer keys, and readings "
                               "to set a class, free to copy and hand out.")


# --- Sharing: verse embeds and the reference tagger (/embed/, /embed.js) ------------
#
# web/embed.js, served at a fixed URL with the English book names filled in:
# the names, SBL abbreviations (data/book_abbreviations.json), each with and
# without the space after a numeral ("1 Cor", "1Cor"), and a few others
# people write.

EMBED_PATH = "/embed/"
EXTRA_NAMES = {"PSA": ["Psalms", "Ps", "Pss", "Psa"], "SNG": ["Song of Solomon", "Song"],
               "PRO": ["Prov"], "JHN": ["Jn"], "MRK": ["Mk"], "MAT": ["Mt"], "LUK": ["Lk"],
               "REV": ["Rev"], "PHM": ["Philem"], "JUD": ["Jude"]}


def embed_books(bs):
    out = []
    for code in bs.refs._ORDER:
        name = bs.chapter_book(code, "en")
        short = bs.BOOK_ABBREVIATIONS.get(code, {}).get("en", name)
        names = [name, short, *EXTRA_NAMES.get(code, [])]
        for n in list(names):
            m = re.match(r"^([123]) ?(.+)$", n)
            if m:
                names += [f"{m[1]} {m[2]}", f"{m[1]}{m[2]}"]
        others = sorted({n for n in names if n != name}, key=names.index)
        out.append([code, bs.chapter_url(code, 1).split("/")[1], name, others])
    return out


def embed_js(bs):
    text = (bs.ROOT / "web" / "embed.js").read_text(encoding="utf-8")
    return text.replace("/*BOOKS*/[]", json.dumps(embed_books(bs), ensure_ascii=False, separators=(",", ":")), 1)


DATA_VERSION = 1
DEVELOPERS_PATH = "/developers/"
SITE = "https://openwordbible.org"


def _code(text):
    return f"<pre class=\"dev-code\"><code>{html.escape(text)}</code></pre>"


def embed_page(bs):
    verse = (f'<blockquote class="owb-verse" data-ref="JHN.3.16" data-level="B">\n'
             f'  For God so loved the world... (John 3:16)\n</blockquote>\n'
             f'<script src="{SITE}/embed.js" async></script>')
    tagger = f'<script src="{SITE}/embed.js" data-tag async></script>'
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{DEVELOPERS_PATH}">For developers</a></p>
<h1>Put the Bible on your site</h1>
<p class="dek">Show verses on a church site, a blog or a course page with one line of HTML, or let every reference on your pages show its verse when someone points at it. The text is public domain (CC0), so there is nothing to sign up for and no licence line you must keep.</p>
</header>
<section class="dev-section" id="verse">
<h2>A verse on your page</h2>
<p>Write the reference as <code>BOOK.chapter.verse</code>, or a range like <code>ROM.8.28-30</code>, with the book's three-letter code (<code>GEN</code>, <code>PSA</code>, <code>MAT</code>, <code>1CO</code>...). Whatever you put inside is shown until the verse loads, and stays if it can't.</p>
{_code(verse)}
<p><code>data-level</code> is <code>L</code> (Literal), <code>B</code> (Balanced, the default) or <code>R</code> (Readable). <code>data-lang</code> picks one of our languages (<code>es</code>, <code>fr</code>, <code>sw</code>...), falling back to English for a verse not yet translated.</p>
<form class="cls-form" id="embed-form">
<label>Reference <input id="embed-ref" value="PSA.23.1-3"></label>
<label>Level <select id="embed-level"><option value="L">Literal</option><option value="B" selected>Balanced</option><option value="R">Readable</option></select></label>
</form>
<p class="fine">Copy this:</p>
<pre class="dev-code"><code id="embed-code"></code></pre>
<p>Sites that read oEmbed (WordPress, Ghost, Discourse and others) can embed a verse from its link alone: paste a verse's address, like <code>{SITE}/jhn/3/16/</code>, on a line of its own.</p>
</section>
<section class="dev-section" id="tagger">
<h2>References that show their verse</h2>
<p class="owb-no-tag">Add this once, before <code>&lt;/body&gt;</code>. References in your text, such as "John 3:16", "Rom 8:28-30" or "1 Cor 13:4", become links to the verse here and show it when pointed at or focused. Links, headings you mark <code>class="owb-no-tag"</code>, code and form fields are left alone.</p>
{_code(tagger)}
</section>
<section class="dev-section">
<h2>Try it</h2>
<p class="embed-demo">This week we read John 3:16-17, Rom 8:28 and Psalm 23:1.</p>
<blockquote class="owb-verse" data-ref="PSA.23.1-3" data-level="R">The LORD is my shepherd (Psalm 23:1-3).</blockquote>
</section>
<p class="fine">Verses load from this site's public files (<a href="{DEVELOPERS_PATH}">documented here</a>). Nothing is tracked.</p>
<script src="{bs.asset("more.js")}" defer></script>
<script src="/embed.js" data-tag data-no-style defer></script>
"""
    return bs.page("en", "Put the Bible on your site", body, path=EMBED_PATH, current="/about/", translated=("en",),
                   description="Embed Bible verses on any website with one line of HTML, or turn references into "
                               "verse previews. Public domain text, free and without sign-up.")


def data_version(bs):
    return json.dumps({"version": DATA_VERSION, "commit": bs.BUILD_COMMIT,
                       "verses": f"/{bs.VERSES_DIR}/{{BOOK}}/{{chapter}}.json",
                       "editions": f"/{bs.EDITIONS_DIR}/{{BOOK}}/{{chapter}}.json",
                       "words": f"/{bs.WORDS_DIR}/{{shard}}.json", "word_shards": bs.WORD_SHARDS,
                       "licence": "CC0-1.0 (our text); editions keep their own licences"}, indent=1)


def developers_page(bs):
    verses = """{
  "v": {"16": {"en": {"L": "...", "B": "...", "R": "..."}, "es": {...}}},
  "p": [1, 16],               verses that open a paragraph
  "q": {"en": [21]},          verses set as poetry lines, by language
  "c": {"web": {"17": "..."}} other Bibles' text where ours is not ready yet
}"""
    words = """{
  "<lemma>": {
    "s": "G26", "lang": "grc", "tr": "agapē",
    "g": [["love", 106]],     glosses and how often
    "n": 116,                 occurrences
    "v": ["MAT.24.12", ...],  the first verses
    "r": {"en": [["love", 98, "MAT.24.12"]]}   how our text renders it
  }
}"""
    shard = """function shard(lemma) {          // FNV-1a over UTF-16 code units
  var h = 0x811c9dc5;
  for (var i = 0; i < lemma.length; i++) {
    h ^= lemma.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h % 256;
}"""
    body = f"""
<header class="page-head">
<h1>For developers</h1>
<p class="dek">The whole translation as plain JSON files you can fetch from any site or app: no key, no sign-up, no rate limit beyond good manners. The text is CC0, so you may copy, change and ship it however you like.</p>
</header>
<section class="dev-section">
<h2>Version</h2>
<p><a href="/data-version.json"><code>/data-version.json</code></a> names the layout of these files. Its <code>version</code> changes only when a shape changes in a way that could break you; <code>commit</code> changes with every deploy, so you can tell when to fetch again.</p>
{_code(data_version(bs))}
<p>All of these are served with <code>Access-Control-Allow-Origin: *</code>.</p>
</section>
<section class="dev-section">
<h2>Verses</h2>
<p><code>/verses/&lt;BOOK&gt;/&lt;chapter&gt;.json</code>, for example <a href="/verses/JHN/3.json"><code>/verses/JHN/3.json</code></a>: every verse of a chapter in every language it has, at the three levels: L (Literal), B (Balanced) and R (Readable). Book codes are the USFM three-letter codes.</p>
{_code(verses)}
<p>The text keeps two kinds of markup. <code>{{{{name:first|second}}}}</code> is a reader setting (how God's name is shown, inclusive language and so on): show the first option unless you offer the choice, except <code>deity_pronoun</code>, whose default is the second. <code>\\q</code> starts a poetry line; read it as a space or a line break. The rules are in <a href="https://github.com/jdegreef/open-word-bible/blob/main/owb/markup.py">owb/markup.py</a>.</p>
</section>
<section class="dev-section">
<h2>Other Bibles</h2>
<p><code>/editions/&lt;BOOK&gt;/&lt;chapter&gt;.json</code>: public-domain Bibles in our verse numbering, <code>{{"kjv": {{"16": "..."}}, "web": {{...}}}}</code>, for comparison. Each keeps its own licence (see <a href="/about/#credits">credits</a>).</p>
</section>
<section class="dev-section">
<h2>Words</h2>
<p><code>/words/&lt;n&gt;.json</code>, n from 0 to {bs.WORD_SHARDS - 1}: each Greek, Hebrew and Aramaic dictionary form, with its glosses, where it occurs and how our text translates it. A word is in shard n:</p>
{_code(shard)}
{_code(words)}
</section>
<section class="dev-section">
<h2>Whole books and more</h2>
<ul>
<li><a href="/download/">Downloads</a>: the whole translation as OSIS, USFM, plain text and more, and modules for Bible software.</li>
<li><a href="{EMBED_PATH}">Embeds and the reference tagger</a>: verses on any web page with one line of HTML.</li>
<li><a href="https://github.com/jdegreef/open-word-bible">The source</a>: every sentence's record, its decisions and its alignment to the original words, under <code>content/</code>.</li>
</ul>
</section>
<p class="fine">Glosses are MACULA's Berean and Cherith glosses. Please don't scrape the HTML pages: everything on them is in these files.</p>
"""
    return bs.page("en", "For developers", body, path=DEVELOPERS_PATH, current="/about/", translated=("en",),
                   description="Free Bible JSON files: every verse in every language and level, other public-domain "
                               "Bibles, and Greek and Hebrew words, CC0 with CORS.")


# --- Church kit (/church/) ----------------------------------------------------------
#
# A passage as slides (shown full screen here, or as text that worship
# software and PowerPoint's "Slides from Outline" read), and as bulletin text
# with a credit line. web/more.js reads the verses from /verses/.

CHURCH_PATH = "/church/"
CREDIT_LINE = "Scripture from the Open Word Bible (openwordbible.org), public domain."


def church_page(bs):
    data = {"books": classroom_books(bs), "verses": f"/{bs.VERSES_DIR}/", "credit": CREDIT_LINE}
    body = f"""
<header class="page-head">
<h1>Church kit</h1>
<p class="dek">Put a reading on the screen, in the bulletin or in a newsletter. The Open Word Bible is public domain: there are no fees, no reporting and no limits on how much you use.</p>
</header>
<form class="cls-form" id="ck-form">
<label>Book <select id="ws-book"></select></label>
<label>Chapter <input id="ws-chapter" type="number" min="1" value="1" inputmode="numeric"></label>
<label>Verses <input id="ws-from" type="number" min="1" value="1" inputmode="numeric"></label>
<label>to <input id="ws-to" type="number" min="1" value="6" inputmode="numeric"></label>
<label>Level <select id="ck-level"><option value="L">Literal</option><option value="B" selected>Balanced</option><option value="R">Readable</option></select></label>
<label>God's name <select id="ck-name"><option value="0" selected>the LORD</option><option value="1">Yahweh</option></select></label>
<label class="cls-check"><input type="checkbox" id="ck-numbers"> Verse numbers</label>
<button class="button" type="submit">Make slides</button>
</form>
<p class="cls-status" id="ck-status" aria-live="polite"></p>
<section class="ck-out" id="ck-out" hidden>
<h2>Slides</h2>
<p class="actions"><button class="button" type="button" id="ck-present">Show full screen</button>
<button class="button ghost" type="button" id="ck-worship">Download for worship software</button>
<button class="button ghost" type="button" id="ck-outline">Download for PowerPoint</button></p>
<p class="fine">Worship software (ProPresenter, EasyWorship, OpenLP and others) imports the first file as one slide for each paragraph. In PowerPoint, choose New Slide, then Slides from Outline, and pick the second. In full screen, use the arrow keys or tap; Escape leaves.</p>
<div class="ck-slides" id="ck-slides"></div>
<h2>Bulletin text</h2>
<textarea class="ck-bulletin" id="ck-bulletin" rows="8" readonly></textarea>
<p class="actions"><button class="button ghost" type="button" id="ck-copy">Copy</button></p>
</section>
<section class="cls-section">
<h2>Using it</h2>
<p>Credit is welcome but not required: <q>{html.escape(CREDIT_LINE)}</q> Every sentence is still a draft until a named reviewer approves it, so read a passage through before Sunday. The <a href="/download/">downloads</a> have the whole text for software that takes a full Bible.</p>
</section>
<noscript><p class="notice">The church kit needs JavaScript.</p></noscript>
<script type="application/json" id="ck-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("markup.js")}" defer></script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Church kit", body, path=CHURCH_PATH, current="/read/", translated=("en",),
                   description="Free Bible slides for worship software and PowerPoint, and bulletin text, from a "
                               "public-domain translation: no fees and no reporting.")


# --- Lectionary (/lectionary/) ------------------------------------------------------
#
# The Revised Common Lectionary's Sunday and feast readings
# (data/lectionary.json) on their dates, for this church year and the next:
# a page, a plan of one's own (web/plans.js #n=&d=) and a calendar feed.

LECTIONARY_PATH = "/lectionary/"
LECTIONARY_FEED = "lectionary.ics"
SEASON_LABELS = {"advent": "Sunday of Advent", "lent": "Sunday in Lent", "easter": "Sunday of Easter",
                 "epiphany": "Sunday after the Epiphany"}
ORDINALS = ["", "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]
DAY_LABELS = {"christmas1": "First Sunday after Christmas Day", "baptism": "Baptism of the Lord",
              "transfiguration": "Transfiguration Sunday", "palm": "Palm Sunday (Passion Sunday)",
              "easter": "Easter Day", "pentecost": "Day of Pentecost", "trinity": "Trinity Sunday",
              "proper29": "Christ the King (Reign of Christ)"}


def easter(year):
    """Western Easter Day (the anonymous Gregorian computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return datetime.date(year, month, day + 1)


def _sunday_from(day):
    return day + datetime.timedelta(days=(6 - day.weekday()) % 7)


def church_year(start):
    """(year letter, [(date, key)]) for the church year that begins at
    Advent in the calendar year start."""
    week = datetime.timedelta(days=7)
    letter = "ABC"[(start - 2025) % 3]
    advent = _sunday_from(datetime.date(start, 11, 27))
    days = [(advent + week * i, f"advent{i + 1}") for i in range(4)]
    days.append((datetime.date(start, 12, 25), "christmas"))
    first = _sunday_from(datetime.date(start, 12, 26))
    days.append((first, "christmas1"))
    if first + week <= datetime.date(start + 1, 1, 5):
        days.append((first + week, "christmas2"))
    days.append((datetime.date(start + 1, 1, 6), "epiphany"))
    pascha = easter(start + 1)
    baptism = _sunday_from(datetime.date(start + 1, 1, 7))
    days.append((baptism, "baptism"))
    transfiguration = pascha - week * 7
    n, day = 2, baptism + week
    while day < transfiguration and n <= 8:
        days.append((day, f"epiphany{n}"))
        n, day = n + 1, day + week
    days.append((transfiguration, "transfiguration"))
    days.append((pascha - datetime.timedelta(days=46), "ash"))
    days += [(pascha - week * (7 - i), f"lent{i}") for i in range(1, 6)]
    days += [(pascha - week, "palm"), (pascha - datetime.timedelta(days=2), "goodfriday"), (pascha, "easter")]
    days += [(pascha + week * (i - 1), f"easter{i}") for i in range(2, 8)]
    days += [(pascha + datetime.timedelta(days=39), "ascension"), (pascha + week * 7, "pentecost"),
             (pascha + week * 8, "trinity")]
    day, end = pascha + week * 9, _sunday_from(datetime.date(start + 1, 11, 27))
    while day < end:
        may29 = datetime.date(day.year, 5, 29)
        proper = 3 if day < may29 else 4 + (day - may29).days // 7
        days.append((day, f"proper{proper}"))
        day += week
    return letter, sorted(days)


def lectionary_label(key):
    if key in DAY_LABELS:
        return DAY_LABELS[key]
    m = re.match(r"^(advent|lent|easter|epiphany)(\d)$", key)
    if m:
        return f"{ORDINALS[int(m[2])]} {SEASON_LABELS[m[1]]}"
    m = re.match(r"^proper(\d+)$", key)
    if m:
        return f"Proper {m[1]} (Ordinary Time)"
    return key


def reading_parts(ref):
    """"GEN 2:15-17; 3:1-7" as [(book, chapter, first verse), ...] and its
    chapters [(book, chapter)]."""
    book, rest = ref.split(" ", 1)
    starts, chapters = [], []
    for part in rest.split(";"):
        part = part.strip()
        m = re.match(r"^(\d+)(?::(\d+))?", part)
        chapter = int(m[1])
        starts.append((book, chapter, int(m[2] or 1)))
        last = max([chapter] + [int(x) for x in re.findall(r"-(\d+):", part)])
        chapters += [(book, c) for c in range(chapter, last + 1)]
    return starts, list(dict.fromkeys(chapters))


def reading_link(bs, ref):
    esc = html.escape
    book, rest = ref.split(" ", 1)
    name = bs.chapter_book(book, "en")
    (b, c, v), *_ = reading_parts(ref)[0]
    href = bs.verse_link(b, c, v) or (bs.url("en", bs.chapter_url(b, c)) if (b, c) in set(bs.chapters()) else None)
    label = f"{name} {rest}"
    return f'<a href="{href}">{esc(label)}</a>' if href else esc(label)


def lectionary_days(bs, today=None):
    """[(letter, start, [(date, key, readings)])] for the church year we are
    in and the next."""
    data = json.loads((bs.ROOT / "data" / "lectionary.json").read_text(encoding="utf-8"))
    today = today or datetime.date.today()
    start = today.year if today >= _sunday_from(datetime.date(today.year, 11, 27)) else today.year - 1
    out = []
    for y in (start, start + 1):
        letter, days = church_year(y)
        year = data["years"][letter]
        rows = []
        for day, key in days:
            readings = data["feasts"].get(key) or year.get(key)
            if readings:
                rows.append((day, key, readings))
        out.append((letter, y, rows))
    return out


def lectionary_page(bs):
    esc = html.escape
    years = lectionary_days(bs)
    sections = []
    for letter, start, rows in years:
        items, plan = [], []
        for day, key, r in rows:
            label = r.get("label") or lectionary_label(key)
            kinds = (("first", "First reading"), ("psalm", "Psalm" if r.get("psalm", "").startswith("PSA") else "Canticle"),
                     ("second", "Second reading"), ("gospel", "Gospel"))
            parts = [f'<li><span class="lx-kind">{kind}</span> {reading_link(bs, r[name])}</li>'
                     for name, kind in kinds if r.get(name)]
            items.append(f'<li class="lx-day" data-date="{day.isoformat()}" id="d-{day.isoformat()}">'
                         f'<p class="lx-head"><time datetime="{day.isoformat()}">{day.strftime("%a %-d %B %Y")}</time>'
                         f' <b>{esc(label)}</b></p><ul class="lx-readings">{"".join(parts)}</ul></li>')
            chs = []
            for name in ("first", "psalm", "second", "gospel"):
                if r.get(name):
                    chs += [f"{b}.{c}" for b, c in reading_parts(r[name])[1]]
            plan.append(",".join(dict.fromkeys(chs)))
        plan_href = (bs.url("en", bs.MY_PLANS_PATH) + "#n=" + urllib.parse.quote(f"Lectionary Year {letter}, {start}-{start + 1 - 2000:02d}")
                     + "&d=" + ";".join(plan))
        sections.append(f'<section class="lx-year" id="year-{start}"><h2>Year {letter}: Advent {start} to '
                        f'November {start + 1}</h2><p class="actions"><a class="button ghost" href="{esc(plan_href)}">'
                        f'Follow as a reading plan</a></p><ol class="lx-days">{"".join(items)}</ol></section>')
    body = f"""
<header class="page-head">
<h1>Lectionary readings</h1>
<p class="dek">The Revised Common Lectionary's readings for each Sunday and the main holy days, for this church year and the next, linked to the text. Many churches read these each week.</p>
</header>
<p class="actions"><a class="button" href="#" id="lx-next" hidden>This Sunday</a>
<a class="button ghost" href="/{LECTIONARY_FEED}">Add to your calendar</a></p>
<p class="fine">The calendar link is an .ics feed: add it by its address in Google Calendar, Apple Calendar or Outlook (Add calendar, From URL) to keep it up to date, or open it to import once.</p>
{"".join(sections)}
<p class="fine">For the Sundays after Pentecost the lectionary offers two tracks for the first reading and psalm; we list the second reading and Gospel, which both share. Optional verses are included. References from the Revised Common Lectionary, &copy; 1992 Consultation on Common Texts. This list is a draft: check it against the published table before relying on it.</p>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Lectionary readings", body, path=LECTIONARY_PATH, current="/read/", translated=("en",),
                   description="This Sunday's Revised Common Lectionary readings and the whole church year's, linked "
                               "to a free Bible, with a calendar feed and a reading plan.")


def lectionary_ics(bs):
    def fold(line):
        out, line = [], line
        while len(line.encode("utf-8")) > 74:
            cut = 74
            while len(line[:cut].encode("utf-8")) > 74:
                cut -= 1
            out.append(line[:cut])
            line = " " + line[cut:]
        return "\r\n".join(out + [line])

    def text(value):
        return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Open Word Bible//Lectionary//EN", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Lectionary readings (Open Word Bible)", "REFRESH-INTERVAL;VALUE=DURATION:P1W"]
    for letter, _, rows in lectionary_days(bs):
        for day, key, r in rows:
            label = r.get("label") or lectionary_label(key)
            readings = [f"{bs.chapter_book(r[n].split(' ')[0], 'en')} {r[n].split(' ', 1)[1]}"
                        for n in ("first", "psalm", "second", "gospel") if r.get(n)]
            lines += ["BEGIN:VEVENT", f"UID:{day.isoformat()}-{key}@openwordbible.org",
                      f"DTSTAMP:{day.strftime('%Y%m%d')}T000000Z", f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
                      f"DTEND;VALUE=DATE:{(day + datetime.timedelta(days=1)).strftime('%Y%m%d')}",
                      fold(f"SUMMARY:{text(label)} (Year {letter})"),
                      fold(f"DESCRIPTION:{text(chr(10).join(readings))}"),
                      fold(f"URL:{SITE}{LECTIONARY_PATH}#d-{day.isoformat()}"), "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# --- Your Bible map (/your-bible/) and your year (/your-year/) ------------------------
#
# Every chapter as a square, filled in once read to the end in this browser
# (owb.done, web/reader.js); and a summary of a year's reading (owb.readlog,
# kept from December 2026), marks, notes and words. Private: nothing leaves
# the browser, and there are no streaks to keep.

BIBLE_MAP_PATH = "/your-bible/"
YEAR_PATH = "/your-year/"


def reading_books(bs):
    """[[code, name, chapters, chapter URL with {c}]] for every book."""
    counts = {}
    for book, chapter in bs.chapters():
        counts[book] = max(counts.get(book, 0), chapter)
    return [[b, bs.chapter_book(b, "en"), counts[b], bs.url("en", bs.chapter_url(b, 0)).replace("/0/", "/{c}/")]
            for b in bs.refs.BOOK_CODES if b in counts]


def bible_map_page(bs):
    data = {"books": reading_books(bs)}
    body = f"""
<header class="page-head">
<h1>Your Bible map</h1>
<p class="dek">Every chapter of the Bible is a square. Each one you read to the end in this browser fills in. Nothing is sent anywhere, and there are no streaks to keep: read at your own pace.</p>
</header>
<p class="bm-total" id="bm-total" aria-live="polite"></p>
<div class="bm" id="bible-map"></div>
<p class="actions"><a class="button ghost" href="{YEAR_PATH}">Your year in the Bible</a>
<a class="button ghost" href="{bs.url("en", "/plans/")}">Reading plans</a></p>
<noscript><p class="notice">The map needs JavaScript.</p></noscript>
<p class="fine">A chapter counts once its last verse has been on screen. It is kept in this browser only, so another device has its own map.</p>
<script type="application/json" id="bm-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Your Bible map", body, path=BIBLE_MAP_PATH, current="/read/", translated=("en",),
                   description="See every chapter of the Bible you have read, as a map that fills in. Private, "
                               "kept in your browser, with no streaks.")


def year_page(bs):
    data = {"books": reading_books(bs)}
    body = f"""
<header class="page-head">
<p class="eyebrow"><a href="{BIBLE_MAP_PATH}">Your Bible map</a></p>
<h1 id="yr-title">Your year in the Bible</h1>
<p class="dek">What you read, marked and learned this year, from what this browser keeps. It is yours alone: nothing here is sent anywhere.</p>
</header>
<div class="yr-pick" id="yr-pick" role="group" aria-label="Year"></div>
<div class="yr" id="your-year"></div>
<noscript><p class="notice">This page needs JavaScript.</p></noscript>
<p class="fine">Days of reading are kept from December 2026, when this page began; chapters read before then are on <a href="{BIBLE_MAP_PATH}">your map</a> without a date. Marks and notes count in the year they were last changed.</p>
<script type="application/json" id="yr-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Your year in the Bible", body, path=YEAR_PATH, current="/read/", translated=("en",),
                   description="A private summary of your year's Bible reading: chapters and books read, "
                               "highlights, notes and words learned.")


# --- Vote for the next language (/languages/vote/) ----------------------------------

LANGUAGE_VOTE_PATH = "/languages/vote/"


def language_vote_page(bs):
    candidates = json.loads((bs.ROOT / "data" / "language_candidates.json").read_text(encoding="utf-8"))["languages"]
    data = {"languages": candidates, "api": bs.API_URL, "login": bs.url("en", "/login/")}
    have = ", ".join(bs.owb_languages.READING[c]["name"] for c in bs.LANGUAGES)
    body = f"""
<header class="page-head">
<h1>Vote for the next language</h1>
<p class="dek">The Open Word Bible is in {len(bs.LANGUAGES)} languages so far: {html.escape(have)}. Which should come next? Every language needs people who read it well to review the drafts, so if you could help, say so: the most votes and the most willing reviewers decide.</p>
</header>
<form class="lv-form" id="lv-form">
<label>Your language <select id="lv-language" required><option value="">Choose a language</option></select></label>
<label class="cls-check" id="lv-review-label"><input type="checkbox" id="lv-review"> I read this language well and could help review its drafts</label>
<p class="fine" id="lv-signin" hidden>To offer to review, <a href="{data["login"]}?redirect={LANGUAGE_VOTE_PATH}">sign in</a> first, so we can write to you when work starts.</p>
<button class="button" type="submit">Vote</button>
<p class="cls-status" id="lv-status" aria-live="polite"></p>
</form>
<h2>The votes so far</h2>
<ol class="lv-list" id="lv-list"><li class="fine">Loading the votes&hellip;</li></ol>
<p class="fine">One vote a browser; vote again to change it. We keep a random number from your browser, never who you are, unless you offer to review: then your account is linked to the language so an editor can contact you. Your language isn't listed? <a href="{bs.GITHUB_URL}/issues/new">Tell us</a>.</p>
<script type="application/json" id="lv-data">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script src="{bs.asset("more.js")}" defer></script>
"""
    return bs.page("en", "Vote for the next language", body, path=LANGUAGE_VOTE_PATH, current="/about/",
                   translated=("en",),
                   description="Choose the next language for the Open Word Bible, a free translation from Hebrew "
                               "and Greek, and offer to help review it.")


# ---- Tools and study pages (/tools/) ------------------------------------------
TOOLS_PATH = "/tools/"


def tool_groups(bs):
    """[(heading, [(path, name, what it is for)])]: the pages here and a
    few of the reader's, linked from the footer."""
    return [
        ("Study the words", [
            (hub_pages.INTERLINEAR_PATH, "Interlinear Bible", "Every chapter in Hebrew or Greek, word by word."),
            (GRAMMAR_PATH, "Grammar explained", "What each Greek and Hebrew form means, in plain words."),
            (FIND_PATH, "Grammar search", "Every verse where a word occurs in a given form."),
            (REVIEW_WORDS_PATH, "Word review", "Spaced review of the words you saved, and starter decks."),
            (SAY_PATH, "How to say it", "Names respelled and read aloud."),
            (bs.MEMORIZE_PATH, "Memorize with Take Root", "Learning verses by heart happens in Take Root, an app made for it."),
        ]),
        ("How we translated", [
            (DEBATED_PATH, "Debated passages", "The verses where translations differ most, and why we chose as we did."),
            (hub_pages.NOTES_PATH, "Study notes", "Book introductions, and the notes behind the text."),
            (UNCERTAIN_PATH, "Where we weren't sure", "Every place we flagged a choice as uncertain, book by book."),
            (READABILITY_PATH, "Readability", "How hard each level is to read, measured."),
            (PEOPLE_PATH, "The people behind it", "Who drafted and who reviewed."),
        ]),
        ("Read and explore", [
            (STORIES_PATH, "Bible stories", "A story a week for families, at the Readable level."),
            (TREES_PATH, "Family trees", "The genealogies drawn out, with links to each verse."),
            (bs.TIMELINE_PATH, "Timeline", "When things happened, roughly."),
            (hub_pages.CROSSREFS_PATH, "Cross-references", "Passages to read together, and the verses most pointed to."),
            (hub_pages.RANDOM_PATH, "Random verse", "One verse at a time, each worth reading on its own."),
            (BIBLE_MAP_PATH, "Your Bible", "The chapters you have read, as a map of the whole Bible."),
            (YEAR_PATH, "Your year", "Your year in the Bible: days, chapters and books."),
        ]),
        ("For groups, classes and churches", [
            (CLASSROOM_PATH, "Classroom kit", "Printable interlinear worksheets and readings for a class."),
            (CHURCH_PATH, "Church kit", "A passage as slides for worship software, and bulletin text."),
            (LECTIONARY_PATH, "Lectionary", "The Sunday readings, with a calendar feed and a reading plan."),
        ]),
        ("For other sites and software", [
            (EMBED_PATH, "Embed a verse", "Put verses on your site, and link the references in your pages."),
            (DEVELOPERS_PATH, "For developers", "The open data files and how to use them."),
            ("/download/", "Downloads", "The whole text in many formats, and modules for Bible software."),
            (LANGUAGE_VOTE_PATH, "Vote for a language", "Tell us which language to translate into next."),
        ]),
    ]


def tools_page(bs):
    sections = []
    for heading, rows in tool_groups(bs):
        items = "".join(f'<li><a href="{path}">{html.escape(name)}</a> <span class="tool-what">{html.escape(what)}</span></li>'
                        for path, name, what in rows)
        sections.append(f'<section class="cls-section"><h2>{html.escape(heading)}</h2>\n<ul class="tool-list">{items}</ul></section>')
    body = f"""
<header class="page-head">
<h1>Tools and study pages</h1>
<p class="dek">Everything around the text: ways to study its words, see how it was translated, read it with others and use it elsewhere. These pages are in English for now.</p>
</header>
{chr(10).join(sections)}
"""
    return bs.page("en", "Tools and study pages", body, path=TOOLS_PATH, current="/read/", translated=("en",),
                   description="Study tools, classroom and church kits, embeds and downloads for the Open Word Bible, "
                               "a public-domain translation.")


def english_pages(bs):
    """{path: html}: the English-only pages this module adds."""
    return {GRAMMAR_PATH: grammar_page(bs), FIND_PATH: find_page(bs), **uncertain_pages(bs),
            READABILITY_PATH: readability_page(bs), PEOPLE_PATH: people_page(bs),
            TREES_PATH: family_trees_page(bs), SAY_PATH: say_page(bs),
            DEBATED_PATH: debated_page(bs), **debated_item_pages(bs), REVIEW_WORDS_PATH: word_review_page(bs),
            CLASSROOM_PATH: classroom_page(bs), **story_pages(bs),
            EMBED_PATH: embed_page(bs), DEVELOPERS_PATH: developers_page(bs), CHURCH_PATH: church_page(bs),
            LECTIONARY_PATH: lectionary_page(bs), BIBLE_MAP_PATH: bible_map_page(bs), YEAR_PATH: year_page(bs),
            LANGUAGE_VOTE_PATH: language_vote_page(bs), **hub_pages.pages(bs), TOOLS_PATH: tools_page(bs)}


def site_files(bs):
    """{path: text}: the data files this module adds."""
    return {"embed.js": embed_js(bs), "data-version.json": data_version(bs), LECTIONARY_FEED: lectionary_ics(bs)}
