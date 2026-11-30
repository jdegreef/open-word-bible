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
import html
import json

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


def english_pages(bs):
    """{path: html}: the English-only pages this module adds."""
    return {GRAMMAR_PATH: grammar_page(bs), FIND_PATH: find_page(bs)}


def site_files(bs):
    """{path: text}: the data files this module adds."""
    return {}
