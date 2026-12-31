"""Search: Postgres full-text search over what the site shows (GET /api/search/).

The site's static build already decides what search can find in each site
language: search_documents in scripts/build_site.py lists every passage,
sentence, note and article, with what the page needs to show each one.
rebuild() stores those same documents here, so the site and the API never
disagree about what exists. import_content calls it after every import; it
rewrites only the entries whose documents changed (plan).

Matching follows the language of each document's own text, not the
site's: notes are written in English, and a sentence not yet translated is
shown, and found, in English. Each language has a text search
configuration that removes accents and then stems (migrations 0003 and
0009, 0010, 0012, 0016): owb_english, owb_spanish, owb_french,
owb_portuguese, owb_russian, owb_indonesian, owb_arabic, and owb_simple for
languages Postgres has no stemmer for. Every entry is also
indexed word for word (owb_simple, the lowest weight), so words a stemmer
drops ("I am") or shortens ("runn" while typing "running") still match. A
query word matches an entry in its stemmed forms, in the entry's own
language only, or word for word as the start of a word (tsquery explains
why). A "quoted phrase" matches word for word, in order.

Japanese, Chinese and Thai are written without spaces, and Postgres's parser
takes a run of kanji and kana (or Chinese or Thai characters) as one word, so a
word could only be found at the start of a clause. Japanese, Chinese and Thai
entries (owb_cjk, migration 0011) are indexed by character bigrams instead
(ngrams): each run becomes its overlapping pairs and its last character,
and a query term in those scripts becomes the phrase of its pairs, so it
matches anywhere inside a run. The entries keep their text as it is; only
the vector is built from the pairs, and a sentence's vector from each of
its readings (readings), so that a setting's word joins the words beside
it: {{god_term:神|上帝}}的国 is found as 神的国 and as 上帝的国.
"""
import functools
import hashlib
import itertools
import json
import re
import subprocess
import sys
import time
import unicodedata
import zlib
from collections import Counter
from typing import NamedTuple

from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone

from owb import refs

from translation.models import SearchEntry, SearchLanguage, SearchWord

# The document kinds, by the names the API uses and the site's one-letter codes.
KINDS = {"passage": "c", "verse": "v", "note": "n", "article": "a"}
NAMES = {code: name for name, code in KINDS.items()}
CONFIGS = {"en": "owb_english", "es": "owb_spanish", "fr": "owb_french", "pt": "owb_portuguese",
           "ru": "owb_russian", "ja": "owb_cjk", "id": "owb_indonesian", "zh": "owb_cjk",
           "ar": "owb_arabic", "th": "owb_cjk", "de": "owb_german", "nl": "owb_dutch"}
SIMPLE = "owb_simple"
# Entries in languages written without spaces between words: indexed and
# queried by character bigrams (ngrams).
CJK = "owb_cjk"
# A run of kanji, hiragana or katakana (with the long-vowel mark and the
# iteration marks), the characters Japanese writes words in. The middle dot
# (・) between the parts of a name is punctuation, so it ends a run. Thai,
# also written without spaces between words, is indexed the same way: its
# letters, vowels and tone marks (not its digits) make a run.
CJK_RUN = re.compile("[\u0e01-\u0e4e\u3005-\u3007\u3041-\u3096\u309d\u309e\u30a1-\u30fa\u30fc-\u30ff\u31f0-\u31ff"
                     "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003134f]+")
# The shortest query searched: two characters, or one kanji or kana (a word
# in Japanese, where one Latin letter is not).
MIN_QUERY = 2
# The entries every site language shares (build_site.shared_search_documents:
# the notes that read the same on every language's pages), kept once under
# this code rather than once for each language. A search in lang matches
# lang's entries and these; their addresses are given in lang (_result).
SHARED = "*"
SPAN = re.compile(r"\{\{([a-z_]+):([^{}]*)\}\}")
VERSE_MARK = re.compile(r"\\v \d+ ?")
# Between fields and alternatives, so a phrase never runs from one into the next.
GAP = " ‖ "


def config(lang):
    return CONFIGS.get(lang, SIMPLE)


def bigrams(run):
    """A run's overlapping pairs of characters ("神の愛": 神の, の愛); a single
    character stands alone."""
    return [run[i:i + 2] for i in range(len(run) - 1)] or [run]


def ngrams(text):
    """text as owb_cjk indexes it: each run of kanji and kana as its pairs and
    then its last character on its own, so a one-character query (a single
    kanji) can match at any place in a run, the end included, as a prefix.
    "神の愛を" becomes "神の の愛 愛を を"; other text is left as it is."""
    def pieces(m):
        run = m[0]
        return " " + " ".join(bigrams(run) + ([run[-1]] if len(run) > 1 else [])) + " "
    return CJK_RUN.sub(pieces, text)


def cjk_terms(text):
    """A term's pieces for an owb_cjk query: each run of kanji and kana, and
    the words between them ("ペトロ2": ペトロ, 2)."""
    return [p for p in re.split(f"({CJK_RUN.pattern})", text) if p and not p.isspace()]


# The kana voicing marks (゛ ゜) are combining marks but not accents: without
# them ガ would be カ. They are kept, and compose again with their kana.
KANA_MARKS = {0x3099, 0x309A}
# Full-width ASCII (Ｈ, ３, ：) and the ideographic space, as Japanese input
# often types them: "ヨハネによる福音書３：１６" is "ヨハネによる福音書3:16".
WIDE = {**{c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}, 0x3000: 0x20}


# Arabic script, as Arabic and Persian are typed: the short vowels and other
# marks (harakat, which fold removes with every combining mark) and the
# tatweel stretching a word dropped; alef with hamza or madda and alef wasla
# as alef, the hamza seats waw and yeh as their letters, alef maqsura and the
# Persian yeh (ی) and the Urdu bari yeh (ے) as yeh (ي), the Persian keheh (ک)
# as kaf (ك), the Urdu gol heh (ہ) and do-chashmi heh (ھ) as heh (ه) and the
# Urdu teh marbuta goal (ۃ) as ة; Arabic-Indic and Persian digits as ASCII
# (fold also makes Bengali digits ASCII). A word written either way then
# finds the other. Teh marbuta (ة) stays: the Arabic stemmer takes it off a word
# (كلمة, الكلمة: كلم) but leaves a heh after the article (الكلمه: كلمه).
# The site's search.js and build_site.fold do the same.
ARABIC = {0x0640: None, 0x0670: None, **dict.fromkeys(range(0x064B, 0x0660)),
          0x0622: 0x0627, 0x0623: 0x0627, 0x0625: 0x0627, 0x0671: 0x0627, 0x0624: 0x0648,
          0x0626: 0x064A, 0x0649: 0x064A, 0x06CC: 0x064A, 0x06D2: 0x064A, 0x06A9: 0x0643,
          0x06C1: 0x0647, 0x06BE: 0x0647, 0x06C3: 0x0629,
          **{0x0660 + i: 0x30 + i for i in range(10)},
          **{0x06F0 + i: 0x30 + i for i in range(10)},
          **{0x09E6 + i: 0x30 + i for i in range(10)}}   # Bengali digits too, for fold
ARABIC_LETTER = re.compile("[\u0600-\u06ff\u0750-\u077f\u0870-\u08ff]")


@functools.cache
def _marks():
    """Every combining mark but the kana voicing marks, for str.translate to remove."""
    return dict.fromkeys(c for c in range(sys.maxunicode + 1)
                         if unicodedata.combining(chr(c)) and c not in KANA_MARKS)


def fold(text):
    """Lower case, accents removed, full-width letters, digits and signs made
    ASCII, curly quotes straightened (as the site's search.js folds text)."""
    # Composed again after the marks go, so a Korean syllable stays one
    # character, as Postgres indexes it (NFD splits it into its letters).
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text.translate(WIDE).lower())
                                 .translate(_marks()))
    text = text.replace("\u0111", "d").translate(ARABIC)   # Vietnamese đ, as unaccent does
    return re.sub("[‘’ʼ]", "'", re.sub("[“”«»]", '"', text))


# ---- Building the tables ----------------------------------------------------

def documents(site, lang):
    """The documents lang's entries are made from: lang's own, without the
    shared notes; or for SHARED, those notes."""
    return site.shared_search_documents() if lang == SHARED else site.search_documents(lang, shared_notes=False)


def build_language(lang):
    """The language site_build keeps the renderings of, for lang's entries:
    the shared notes need none, so English, the smallest set."""
    return "en" if lang == SHARED else lang


def site_build(lang=None):
    """scripts/build_site.py, with its caches cleared, so it reads content/ afresh,
    keeping only what search needs of each record (SEARCH_ONLY), in lang,
    or English where a sentence is not in lang yet (SEARCH_LANG). Every
    language's renderings at once came to outgrow the API's 512 MB."""
    scripts = str(settings.REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import build_site
    build_site.SEARCH_ONLY = True
    build_site.SEARCH_LANG = lang
    for value in vars(build_site).values():
        if hasattr(value, "cache_clear"):
            value.cache_clear()
    return build_site


def everything(levels):
    """Every word a sentence can show: all levels, every option of each
    setting span, without verse markers. "Messiah" finds a verse even
    while the reader has "Christ" chosen."""
    return GAP.join(VERSE_MARK.sub(" ", SPAN.sub(lambda m: " ".join(m[2].split("|")), text))
                    for text in levels.values())


def fields(doc):
    """A document's (title, extra, body): weighted A, B and C."""
    kind = doc["k"]
    if kind == "c":
        return doc["h"], "", ""
    if kind == "v":
        return "", "", everything(doc["x"])
    if kind == "n":
        return doc["t"], GAP.join(doc["al"]), doc["s"]
    return doc["t"], doc["s"], doc["x"]


ENTRY_COLUMNS = ("language", "kind", "position", "sub", "config", "title", "extra", "body", "doc")
# What the vector is built from, where it differs from the entry's text: the
# bigrams of an owb_cjk entry's fields (NULL for the others).
INDEXED_COLUMNS = ("title_v", "extra_v", "body_v")


def readings(levels):
    """Each level as a reader can see it, for a sentence's owb_cjk vector:
    every span at its first option; each setting at each of its other
    options, the others at their first; and every span at its second,
    third, ... option. everything() puts a span's options side by side
    ("神 上帝的国"), which breaks a bigram across the span's edge; these
    keep each option beside its neighbours ("神的国", "上帝的国")."""
    out = []
    for text in levels.values():
        spans = [(m[1], m[2].split("|")) for m in SPAN.finditer(text)]
        choices = [{}]
        for name in dict.fromkeys(n for n, _ in spans):
            most = max(len(o) for n, o in spans if n == name)
            choices += [{name: i} for i in range(1, most)]
        most = max((len(o) for _, o in spans), default=1)
        choices += [{n: i for n, _ in spans} for i in range(1, most)]
        for choice in choices:
            def pick(m, choice=choice):
                options = m[2].split("|")
                i = choice.get(m[1], 0)
                return options[i] if i < len(options) else options[0]
            reading = VERSE_MARK.sub(" ", SPAN.sub(pick, text))
            if reading not in out:
                out.append(reading)
    return GAP.join(out)


def indexed(config_name, doc_fields, doc=None):
    """The text each field is indexed as: its bigrams for owb_cjk; a field in
    Arabic script folded as fold folds a query (Postgres's unaccent leaves
    its marks and letters as they are); else None (the field itself). A
    sentence's body is indexed from its readings for owb_cjk."""
    if config_name != CJK:
        return tuple(f.translate(ARABIC) if f and ARABIC_LETTER.search(f) else None
                     for f in doc_fields)
    if doc is not None and doc["k"] == "v":
        doc_fields = (*doc_fields[:2], readings(doc["x"]))
    return tuple(ngrams(f) for f in doc_fields)


def _copy(cursor, table, columns, rows):
    """Load rows into table with COPY: many times faster than INSERTs for
    the tens of thousands of entries a rebuild writes."""
    with cursor.cursor.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def _jsonb_order(value):
    """value with every object's keys in jsonb's order: shortest first, then
    in byte order."""
    if isinstance(value, dict):
        return {k: _jsonb_order(value[k]) for k in sorted(value, key=lambda k: (len(k.encode()), k.encode()))}
    if isinstance(value, list):
        return [_jsonb_order(v) for v in value]
    return value


def jsonb_text(value):
    """value as Postgres prints it as jsonb (doc::text): keys in jsonb's
    order, ", " and ": " between items. key() hashes this, so a document
    built here can be matched with the one already stored without sending it
    to the database. One json.dumps for the whole value: a rebuild keys every
    document in every language, and a call for each string took most of a
    no-op rebuild."""
    return json.dumps(_jsonb_order(value), ensure_ascii=False)


# The same key, worked out by the database for the entries it holds. An
# entry's title, extra, body and vector follow from its config and doc.
KEY_SQL = "md5(config || doc::text)"


def key(config_name, doc):
    return hashlib.md5((config_name + jsonb_text(doc)).encode()).hexdigest()


class Change(NamedTuple):
    entries: int
    added: int
    removed: int
    # Documents not written yet: the deadline came first (_rebuild_language).
    left: int = 0


def plan(old, new):
    """Which entries to keep, and where the new ones go.

    old: the stored entries as (id, position, sub, key), in order; new: the
    documents' keys, in order. Returns (ids to delete, [(position, sub)] for
    and [(index in new, position, sub)] for each document that is not kept),
    or None when the new ones cannot be fitted between those kept.

    An entry whose document is unchanged keeps its row, vector and place, so
    a rebuild writes only what changed: computing the vectors is most of the
    work, and on a small database a full rebuild takes longer than a deploy
    may. The order is (position, sub): documents added after a kept entry at
    (p, s) take (p, s + 1), (p, s + 2), ..., so nothing else moves."""
    stored = {}
    for row in old:
        stored.setdefault(row[3], []).append(row)
    kept, last = [], (-1, -1)
    for i, k in enumerate(new):
        # A key can repeat (two identical notes): match them in order. A
        # stored entry that has moved behind one kept already is replaced.
        rows = stored.get(k)
        if rows and (rows[0][1], rows[0][2]) > last:
            row = rows.pop(0)
            kept.append((i, row))
            last = (row[1], row[2])
    keep_ids = {row[0] for _, row in kept}
    delete = [row[0] for row in old if row[0] not in keep_ids]
    places = []
    bounds = [(-1, None)] + [(i, (row[1], row[2])) for i, row in kept] + [(len(new), None)]
    for (i, before), (j, after) in itertools.pairwise(bounds):
        count = j - i - 1
        if not count:
            continue
        if before is None:
            # Before the first entry kept: the position below it.
            if after is not None and after[0] == 0:
                return None
            p = after[0] - 1 if after is not None else 0
            places += [(i + 1 + n, p, n) for n in range(count)]
        else:
            p, s = before
            if after is not None and after[0] == p and after[1] - s <= count:
                return None
            places += [(i + n, p, s + n) for n in range(1, count + 1)]
    return delete, places


# New entries are written this many at a time, each batch committed, so a
# language whose update outlasts a deploy keeps what it wrote.
CHUNK = 2000


def order(languages):
    """languages in the order rebuild() takes them: any never brought fully
    up to date first, newest language first among those (a language just
    added has the most to write), then the one that has waited longest. In
    the fixed order the last language (Indonesian, the newest) was the one a
    deploy always reached late, with its first fifty books to write: deploys
    ran into Render's limit and saved none of it."""
    checked = dict(SearchLanguage.objects.values_list("code", "checked"))
    rank = {lang: i for i, lang in enumerate(languages)}
    never = sorted((lang for lang in languages if checked.get(lang) is None), key=lambda lang: -rank[lang])
    return never + sorted((lang for lang in languages if checked.get(lang) is not None),
                          key=lambda lang: (checked[lang], rank[lang]))


def rebuild(full=False, until=None, separate=False, stop=None):
    """Bring the search tables up to date with the site's documents in every
    site language, rewriting only the entries whose documents changed (all
    of them with full=True). Each language is updated in batches that are
    committed as they go, so a deploy stopped part way keeps what it wrote,
    and the next picks up from there. With until (a time.time() value), no
    language is started after that time: those left out wait for the next
    rebuild. With stop (also a time.time() value), a language started before
    until writes no new batch once stop is near (_rebuild_language), so the
    whole update ends by then whatever a merge changed.
    With separate=True, each language is updated in a process of its own
    (manage.py update_search), so memory doesn't build up from one to the
    next. Returns {language: Change} for the languages it worked on; a
    Change with left > 0 was stopped part way."""
    site = site_build()
    codes = (*site.LANGUAGES, SHARED)
    with transaction.atomic():
        SearchLanguage.objects.exclude(code__in=codes).delete()
        SearchEntry.objects.exclude(language__in=codes).delete()
        SearchWord.objects.exclude(language__in=codes).delete()
    if stop is not None:
        until = stop if until is None else min(until, stop)
    changes = {}
    try:
        for lang in order(codes):
            if until is not None and time.time() > until:
                break
            before, change = _reference_data(lang), None
            try:
                change = (_rebuild_separately(lang, full, stop) if separate
                          else _rebuild_language(site_build(build_language(lang)), lang, full, stop))
            finally:
                # The import runs every hour and mostly changes nothing: only
                # a language whose entries or books did change (or whose
                # update failed part way) loses its kept answers.
                if change is None or change.added or change.removed or _reference_data(lang) != before:
                    forget_answers([lang])
            changes[lang] = change
        return changes
    finally:
        # Records that hold one language's renderings must not outlive the
        # rebuild: anything else reading build_site would find the others empty.
        site_build()


def _reference_data(lang):
    """What a language's answers use besides its entries: its books and pages."""
    return SearchLanguage.objects.filter(code=lang).values_list("books", "pages").first()


def _rebuild_separately(lang, full, stop=None):
    command = [sys.executable, str(settings.BASE_DIR / "manage.py"), "update_search", lang]
    if full:
        command.append("--all")
    if stop is not None:
        command += ["--stop", str(stop)]
    out = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout
    return Change(**json.loads(out.splitlines()[-1]))


def _rebuild_language(site, lang, full, stop=None, out=None):
    """Bring lang's entries up to date. The entries of changed documents are
    deleted, and the new ones written CHUNK at a time, each batch in a
    transaction of its own: a stopped update leaves some documents out of
    search for a while, never a half-written entry, and the next update
    finds the batches written as entries to keep (plan). With stop (a
    time.time() value), no batch is started that, at the pace of the last
    one, would end after it; the documents left are counted in Change.left.
    Only an update that wrote everything marks the language checked. With
    out (a function taking a line), says how long each step took: the
    deploy log once showed nothing for 25 minutes before Render stopped it."""
    began = time.time()
    data = documents(site, lang)
    # The documents are all that's needed now: the records go (every cache
    # cleared), so the memory they held serves the work below.
    site_build(site.SEARCH_LANG)
    docs = [(doc, config(doc.get("l", lang))) for doc in data["docs"]]
    entries, words = _table(), SearchWord._meta.db_table
    with transaction.atomic(), connection.cursor() as cursor:
        SearchLanguage.objects.update_or_create(code=lang, defaults=dict(books=data.get("books", []),
                                                                        pages=data.get("pages", [])))
        # A full rebuild, or the first, matches nothing, so needs no keys.
        cursor.execute(f"SELECT id, position, sub, {'NULL' if full else KEY_SQL} FROM {entries} "
                       "WHERE language = %s ORDER BY position, sub", [lang])
        old = cursor.fetchall()
        # When the new documents don't fit between the ones kept (rare:
        # one added before the first), every entry is replaced.
        delete, places = (None if full or not old else plan(old, [key(c, doc) for doc, c in docs])) or (
            [row[0] for row in old], [(i, i, 0) for i in range(len(docs))])
        del old
        if out:
            out(f"search {lang}: {len(docs)} documents, {len(delete)} to remove, {len(places)} to write "
                f"(planned in {time.time() - began:.0f} s)")
        if not delete and not places and SearchWord.objects.filter(language=lang).exists():
            SearchLanguage.objects.filter(code=lang).update(checked=timezone.now())
            return Change(len(docs), 0, 0)
        if stop is not None and time.time() > stop:
            # Out of time already: change nothing, so search stays as it was,
            # but mark the language behind, so it goes first next time.
            SearchLanguage.objects.filter(code=lang).update(checked=None)
            return Change(len(docs), 0, 0, len(places))
        if delete:
            cursor.execute(f"DELETE FROM {entries} WHERE id = ANY(%s)", [delete])
    written, pace, writing = 0, 0.0, time.time()
    for at in range(0, len(places), CHUNK):
        if stop is not None and time.time() + pace > stop:
            break
        batch = time.time()
        with transaction.atomic(), connection.cursor() as cursor:
            _write(cursor, lang, docs, places[at:at + CHUNK])
        written += len(places[at:at + CHUNK])
        pace = time.time() - batch
    left = len(places) - written
    if out:
        out(f"search {lang}: wrote {written} in {time.time() - writing:.0f} s"
            + (f", {left} left for the next run" if left else ""))
    with transaction.atomic(), connection.cursor() as cursor:
        found = Counter()
        for doc, _ in docs:
            # Words for "did you mean": a run of kanji and kana is a clause,
            # not a word, so it is left out.
            found.update(w for w in re.findall(r"[^\W\d_][\w']{2,62}", fold(" ".join(fields(doc))))
                         if not CJK_RUN.search(w))
        SearchWord.objects.filter(language=lang).delete()
        _copy(cursor, words, ("language", "word", "count"), ((lang, w, n) for w, n in found.items()))
        # Behind (None) goes first next time (order).
        SearchLanguage.objects.filter(code=lang).update(checked=None if left else timezone.now())
        # Fresh statistics for the planner. Without them it can take the
        # tables for empty (after a full rebuild's delete, or a vacuum that
        # ran while they were) and plan a search that ranks every match
        # once for every entry: hours instead of milliseconds.
        for model in (SearchEntry, SearchWord, SearchLanguage):
            cursor.execute(f"ANALYZE {model._meta.db_table}")
    if out:
        out(f"search {lang}: done in {time.time() - began:.0f} s")
    return Change(len(docs), written, len(delete), left)


def _write(cursor, lang, docs, places):
    """Write the entries for places, [(index in docs, position, sub)]."""
    # New entries go through a scratch table, so each row is written
    # once, with its vector, rather than inserted and then updated.
    cursor.execute("""CREATE TEMPORARY TABLE search_load (language text, kind text,
        position integer, sub integer, config text, title text, extra text, body text, doc jsonb,
        title_v text, extra_v text, body_v text)
        ON COMMIT DROP""")
    # A generator: a full rebuild's rows, held at once, are as big again
    # as the documents.
    rows = ((lang, docs[i][0]["k"], position, sub, docs[i][1], *f,
             json.dumps(docs[i][0], ensure_ascii=False), *indexed(docs[i][1], f, docs[i][0]))
            for i, position, sub in places for f in [fields(docs[i][0])])
    _copy(cursor, "search_load", ENTRY_COLUMNS + INDEXED_COLUMNS, rows)
    cursor.execute(f"""INSERT INTO {_table()} ({', '.join(ENTRY_COLUMNS)}, vector)
        SELECT {', '.join(ENTRY_COLUMNS)},
          setweight(to_tsvector(config::regconfig, coalesce(title_v, title)), 'A')
          || setweight(to_tsvector(config::regconfig, coalesce(extra_v, extra)), 'B')
          || setweight(to_tsvector(config::regconfig, coalesce(body_v, body)), 'C')
          || setweight(to_tsvector('{SIMPLE}', concat_ws(' ', coalesce(title_v, title),
                                                          coalesce(extra_v, extra),
                                                          coalesce(body_v, body))), 'D')
        FROM search_load ORDER BY position, sub""")
    # Dropped now as well as at commit: inside a test the transaction
    # never commits, and the next rebuild would find it still there.
    cursor.execute("DROP TABLE search_load")


# ---- Queries ------------------------------------------------------------

def terms(q):
    """The query's terms as (text, is_phrase): "quoted phrases" whole,
    other words one by one."""
    out = []
    for m in re.finditer(r'"([^"]+)"|(\S+)', fold(q)):
        if m[1]:
            phrase = m[1].strip()
            if phrase:
                out.append((phrase, True))
        else:
            out += [(w, False) for w in re.split(r"[\W_]+", m[2]) if w]
    return out


class Query(NamedTuple):
    """A query as SQL for a CTE named q: one tsquery column per text search
    configuration used on a site language's pages (sql, with params), and
    the expressions that match and rank an entry e with its own column."""
    sql: str
    params: list
    configs: list

    @property
    def match(self):
        return "(" + " OR ".join(f"(e.config = '{c}' AND e.vector @@ q.{c})" for c in self.configs) + ")"

    def own(self, e="e"):
        """The tsquery for entry e's own configuration."""
        return f"CASE {e}.config " + " ".join(f"WHEN '{c}' THEN q.{c}" for c in self.configs) + " END"


def tsquery(lang, query_terms):
    """The query for lang's pages. Each entry is matched in its own text's
    language: lang's, or English for notes and sentences not yet translated.
    A word matches there in its stemmed forms ("loving" finds "love"), or
    word for word as the start of a word, so results appear as the reader
    types; a single letter, or a stop word before the last word, matches
    only itself. Stemmed forms never match
    as prefixes, nor across languages: Spanish "verbo" stems to "verb",
    which would otherwise find English notes about verbs. A quoted phrase
    matches word for word only, in order: a stemmer drops common words
    ("from", "above"), and "born from above" would shrink to "born".

    In owb_cjk entries, indexed by bigrams (ngrams), a run of kanji and kana
    matches as the phrase of its pairs, so anywhere inside a clause, and a
    single kanji or kana as the start of a pair; the words between runs
    match as elsewhere. Within a term or a quoted phrase, the runs and words
    must all be there but need not touch."""
    configs = sorted({config(lang), config("en")})
    columns, params = [], []
    for cfg in configs:
        parts = []
        for i, (text, phrase) in enumerate(query_terms):
            prefix = text if len(text) == 1 else f"{text}:*"
            # Only letters and digits reach to_tsquery, so a query can't
            # inject tsquery operators.
            if cfg == CJK:
                sql, more = _cjk_query(text, phrase)
                parts.append(sql)
                params += more
            elif phrase:
                parts.append("phraseto_tsquery(%s::regconfig, %s)")
                params += [SIMPLE, text]
            elif cfg == SIMPLE:
                parts.append("to_tsquery(%s::regconfig, %s)")
                params += [SIMPLE, prefix]
            elif i < len(query_terms) - 1:
                # A stop word (one the stemmer drops) before the last word is
                # finished, not the start of another: "in the beginning" need
                # not gather every word that starts with "in" or "the".
                parts.append("(to_tsquery(%s::regconfig, %s) || to_tsquery(%s::regconfig, "
                             "CASE WHEN numnode(to_tsquery(%s::regconfig, %s)) = 0 THEN %s ELSE %s END))")
                params += [cfg, text, SIMPLE, cfg, text, text, prefix]
            else:
                parts.append("(to_tsquery(%s::regconfig, %s) || to_tsquery(%s::regconfig, %s))")
                params += [cfg, text, SIMPLE, prefix]
        columns.append(" && ".join(parts) + f" AS {cfg}")
    return Query("SELECT " + ", ".join(columns), params, configs)


def _cjk_query(text, phrase):
    """One term (or quoted phrase) as an owb_cjk tsquery: (sql, params)."""
    parts, params = [], []
    for piece in cjk_terms(text):
        if CJK_RUN.fullmatch(piece):
            if len(piece) == 1:
                parts.append("to_tsquery(%s::regconfig, %s)")
                params += [CJK, f"{piece}:*"]
            else:
                parts.append("phraseto_tsquery(%s::regconfig, %s)")
                params += [CJK, " ".join(bigrams(piece))]
        elif phrase or not re.fullmatch(r"\w+", piece):
            parts.append("phraseto_tsquery(%s::regconfig, %s)")
            params += [CJK, piece]
        else:
            parts.append("to_tsquery(%s::regconfig, %s)")
            params += [CJK, piece if len(piece) == 1 else f"{piece}:*"]
    return "(" + " && ".join(parts) + ")", params


def _table():
    return SearchEntry._meta.db_table


def _rows(sql, params):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def _headline(query, e="e"):
    """A short passage of a note's reason or an article's text around the
    match, with the matches marked ⟦ ⟧ (e is the entry's table alias)."""
    return (f"CASE WHEN {e}.kind IN ('n', 'a') THEN ts_headline({e}.config::regconfig, {e}.body, {query.own(e)}, "
            "'StartSel=⟦, StopSel=⟧, MinWords=18, MaxWords=40, ShortWord=2, "
            "MaxFragments=1, FragmentDelimiter=\" … \"') END")


def _result(doc, headline, lang, entry_lang):
    # Django has psycopg return jsonb as text, for JSONField to parse; raw
    # queries parse it themselves.
    if isinstance(doc, str):
        doc = json.loads(doc)
    if entry_lang == SHARED:
        # A shared note holds its English page's address; the reader is
        # sent to the page in their own language, which says it in English
        # as search_documents(lang) did ("l" only when it isn't lang).
        doc = {**doc, "u": doc["u"] if lang == "en" else f"/{lang}{doc['u']}"}
        if doc.get("l") == lang:
            del doc["l"]
    # An article's whole text ("x", kilobytes each) stays out of answers:
    # the headline shows the part that matched.
    if doc["k"] == "a":
        doc = {k: v for k, v in doc.items() if k != "x"}
    if headline and "\u27e6" in headline:
        return {**doc, "hl": headline}
    return doc


# Which entries a search in lang reads: its own and the shared ones.
LANGUAGE_MATCH = "e.language IN (%s, '" + SHARED + "')"


def counts(lang, query):
    rows = _rows(f"""WITH q AS ({query.sql})
        SELECT e.kind, count(*) FROM {_table()} e, q
        WHERE {LANGUAGE_MATCH} AND {query.match} GROUP BY e.kind""", [*query.params, lang])
    return {NAMES[kind]: n for kind, n in rows}


# Ranking. ts_rank_cd (how close together the words are) costs several times
# what ts_rank does, and a common word ("god") matches tens of thousands of
# entries, on a database with a tenth of a CPU. So every match is scored once
# with ts_rank, and only the best SHORTLIST of each kind with ts_rank_cd,
# which orders them. A kind with fewer matches is ordered by ts_rank_cd alone.
SHORTLIST = 500


def _matches(query):
    """CTEs q (the query) and m (every match's id, kind and score, one pass
    over the entries). Only m's narrow rows are sorted and counted; the few
    entries shown are then read by id. Takes query.params, then lang."""
    return f"""q AS ({query.sql}), m AS MATERIALIZED (
          SELECT e.id, e.kind, e.position, e.sub, ts_rank(e.vector, {query.own()}) AS score
          FROM {_table()} e, q WHERE {LANGUAGE_MATCH} AND {query.match}),
        t AS MATERIALIZED (SELECT kind, count(*) AS total FROM m GROUP BY kind)"""


def best_of_each(lang, query, per):
    """(each kind's count, the best `per` documents of each kind)."""
    rows = _rows(f"""WITH {_matches(query)},
        s AS MATERIALIZED (
          SELECT t.kind, t.total, x.id FROM t CROSS JOIN LATERAL (
            SELECT m.id FROM m WHERE m.kind = t.kind
            ORDER BY m.score DESC, m.position, m.sub LIMIT {SHORTLIST}) x),
        h AS MATERIALIZED (
          SELECT r.*, row_number() OVER (PARTITION BY r.kind
                                         ORDER BY r.rank DESC, r.position, r.sub) AS n
          FROM (SELECT s.kind, s.total, s.id, e.position, e.sub, ts_rank_cd(e.vector, {query.own()}) AS rank
                FROM s CROSS JOIN q CROSS JOIN LATERAL (
                  SELECT * FROM {_table()} WHERE id = s.id OFFSET 0) e) r)
        SELECT e.doc, {_headline(query)}, e.language, h.kind, h.total
        FROM h CROSS JOIN q CROSS JOIN LATERAL (SELECT * FROM {_table()} WHERE id = h.id OFFSET 0) e
        WHERE h.n <= %s ORDER BY h.kind = 'c' DESC, h.kind = 'v' DESC, h.kind = 'n' DESC, h.n""",
                 [*query.params, lang, per])
    # Every kind with a match has a row here, so the counts come with them.
    totals = {NAMES[kind]: total for _, _, _, kind, total in rows}
    return totals, [_result(doc, hl, lang, entry_lang) for doc, hl, entry_lang, _, _ in rows]


# Notes in Bible order, where a language's own and the shared ones are
# mixed and their positions count separately: by book, chapter and verse,
# then each list's own order. Other kinds are all a language's own, in
# position order.
NOTE_ORDER = ("array_position(ARRAY[" + ", ".join(f"'{b}'" for b in refs.BOOK_CODES) + "], e.doc->>'bk'), "
              "(e.doc->>'c')::int, (e.doc->>'v')::int, e.language = '" + SHARED + "', e.position, e.sub")


def page(lang, query, kind, offset, limit, sort):
    """(each kind's count, one page of a kind's documents)."""
    if sort == "order":
        totals = counts(lang, query)
        if totals.get(kind, 0) <= offset:
            return totals, []
        bible = NOTE_ORDER if kind == "note" else "e.position, e.sub"
        rows = _rows(f"""WITH q AS ({query.sql})
            SELECT e.doc, {_headline(query)}, e.language FROM {_table()} e, q
            WHERE {LANGUAGE_MATCH} AND e.kind = %s AND {query.match}
            ORDER BY {bible} LIMIT %s OFFSET %s""", [*query.params, lang, KINDS[kind], limit, offset])
        return totals, [_result(doc, hl, lang, entry_lang) for doc, hl, entry_lang in rows]
    # The shortlist by ts_rank_cd, then the rest by ts_rank, so pages never
    # repeat or miss an entry.
    rows = _rows(f"""WITH {_matches(query)},
        s AS MATERIALIZED (
          SELECT id, position, sub, row_number() OVER (ORDER BY score DESC, position, sub) AS i
          FROM m WHERE kind = %s ORDER BY i LIMIT %s),
        h AS MATERIALIZED (
          SELECT s.id, row_number() OVER (ORDER BY s.i > {SHORTLIST}, r.rank DESC NULLS LAST,
            CASE WHEN s.i > {SHORTLIST} THEN s.i END, s.position, s.sub) AS n
          FROM s CROSS JOIN q LEFT JOIN LATERAL (
            SELECT ts_rank_cd(e.vector, {query.own()}) AS rank FROM {_table()} e
            WHERE e.id = s.id AND s.i <= {SHORTLIST} OFFSET 0) r ON true)
        SELECT (SELECT jsonb_object_agg(kind, total)::text FROM t), p.* FROM (SELECT 1) one LEFT JOIN (
          SELECT e.doc, {_headline(query)}, e.language, h.n
          FROM h CROSS JOIN q CROSS JOIN LATERAL (SELECT * FROM {_table()} WHERE id = h.id OFFSET 0) e
          WHERE h.n > %s AND h.n <= %s) p ON true ORDER BY p.n""",
                 [*query.params, lang, KINDS[kind], max(SHORTLIST, offset + limit), offset, offset + limit])
    totals = {NAMES[k]: n for k, n in json.loads(rows[0][0] or "{}").items()}
    return totals, [_result(doc, hl, lang, entry_lang) for _, doc, hl, entry_lang, n in rows if n is not None]


# ---- References ("John 3:16") -------------------------------------------

REFERENCE = re.compile(r"^\s*(.+?)\.?\s*(\d+)(?:\s*[:.,\s]\s*(\d+)(?:\s*[-–]\s*(\d+))?)?\s*$")


def reference(q, books, lang, sentences=True):
    """The passage a query names, if it is a reference: "John 3:16",
    "jn 3 16", "Filipenses 4:6-7", "1 John 2". The same rules as the site's
    search.js: a book's names, codes and abbreviations; or the start of a
    name, but only for a book with passages or when a verse is given, so
    "son 3" stays a search for words."""
    m = REFERENCE.match(fold(q))
    if not m:
        return None
    key = re.sub(r"[\s.]+", "", m[1])
    if not key or key.isdigit():
        return None
    chapter, verse = int(m[2]), int(m[3]) if m[3] else None
    book = next((b for b in books if key in b["aliases"]), None)
    if not book and len(re.sub(r"^\d", "", key)) >= 3:
        book = next((b for b in books if (b.get("chapters") or verse)
                     and any(a.startswith(key) for a in b["aliases"])), None)
    if not book:
        return None
    end = max(int(m[4]), verse) if m[4] else verse
    label = f"{book['name']} {chapter}"
    ref = {"book": book["code"], "chapter": chapter, "verse": verse, "end": end,
           "chapter_label": label,
           "label": label + (f":{verse}" + (f"–{end}" if end != verse else "") if verse else "")}
    found = (book.get("chapters") or {}).get(str(chapter))
    if found:
        ref["shown"] = [v for v in found["verses"] if verse and verse <= v <= end]
        ref["url"] = found["url"] + (f"#v{ref['shown'][0]}" if ref["shown"] else "")
        # sentences=False: only the reference is wanted (the admin's verse
        # finder), not a search of the language's entries for its sentences.
        ref["sentences"] = sentences_for(ref, lang) if ref["shown"] and sentences else []
    return ref


def sentences_for(ref, lang):
    """The sentences that hold a reference's verses (the site shows them in
    the reference card, at the reader's own settings)."""
    shown = set(ref["shown"])
    docs = SearchEntry.objects.filter(language=lang, kind="v", doc__bk=ref["book"],
                                      doc__c=ref["chapter"]).order_by("position", "sub").values_list("doc", flat=True)
    return [d for d in docs if shown & set(d["vv"])]


# ---- Did you mean ----------------------------------------------------------

def suggest(lang, query_terms):
    """The query with each word that finds nothing swapped for the closest
    common word in lang's documents, if that query finds something."""
    changed, words = False, []
    for text, phrase in query_terms:
        # Japanese has no word list to suggest from (a run of kana and kanji
        # is a clause, not a word).
        if phrase or len(text) < 3 or CJK_RUN.search(text):
            words.append(text)
            continue
        if counts(lang, tsquery(lang, [(text, False)])):
            words.append(text)
            continue
        found = _rows(f"""SELECT word FROM {SearchWord._meta.db_table}
            WHERE language IN (%s, '{SHARED}') AND word %% %s AND word <> %s
            ORDER BY similarity(word, %s) DESC, count DESC LIMIT 1""", [lang, text, text, text])
        if found:
            words.append(found[0][0])
            changed = True
        else:
            words.append(text)
    if not changed:
        return None
    suggestion = " ".join(words)
    return suggestion if counts(lang, tsquery(lang, terms(suggestion))) else None


# ---- The search ------------------------------------------------------------

# Answers are kept in the cache (settings.CACHES: Redis on Render) until the
# entries change: a search someone made before, "love" or "John 3:16", is
# then one cache read instead of the full-text queries. Every key carries
# the versions of the entries it was made from, the language's own and the
# shared notes', which rebuild() replaces when it changed them, so no answer
# outlives its entries; the old keys expire or are evicted (the Key Value
# instance evicts the least recently used). A cache that fails to answer or
# to keep one only costs the search. Answers are kept compressed (to about a
# quarter): the free Key Value instance holds 25 MB. warm_search fills in the
# common ones.
ANSWER_KEEP = 30 * 86400
ANSWERS_VERSION = "search.answers."
# Raise when search() answers the same question differently, so a deploy
# doesn't go on giving the old answers.
ANSWERS_FORMAT = 2


def forget_answers(langs=None):
    """Retire the kept answers of langs (default: every language), whose
    entries changed. The shared notes are in every language's answers."""
    if langs is None:
        langs = SearchLanguage.objects.values_list("code", flat=True)
    try:
        cache.set_many({ANSWERS_VERSION + lang: time.time_ns() for lang in langs}, None)
    except Exception:   # a cache outage must not stop an import
        pass


def _answers_version(lang):
    names = [ANSWERS_VERSION + lang, ANSWERS_VERSION + SHARED]
    versions = cache.get_many(names)
    for name in names:
        if name not in versions:
            cache.add(name, time.time_ns(), None)
            versions[name] = cache.get(name)
    return ".".join(str(versions[name]) for name in names)


def kept_search(lang, q, kind=None, offset=0, limit=20, sort="relevance", per=8):
    """search(), answered from the cache when the same question was asked
    since the entries last changed. "God " and "god" are the same question."""
    q = q.replace("\x00", "").strip()[:200]
    args = [lang, q, kind, offset, limit, sort, per]
    try:
        question = json.dumps([ANSWERS_FORMAT, lang, " ".join(fold(q).split()), *args[2:]])
        key = f"search.a.{_answers_version(lang)}." + hashlib.sha256(question.encode()).hexdigest()[:32]
        kept = cache.get(key)
        if kept is not None:
            return {**json.loads(zlib.decompress(kept)), "query": q}
    except Exception:
        return search(*args)
    answer = search(*args)
    try:
        cache.set(key, zlib.compress(json.dumps(answer, ensure_ascii=False).encode()), ANSWER_KEEP)
    except Exception:
        pass
    return answer


def search(lang, q, kind=None, offset=0, limit=20, sort="relevance", per=8):
    """The API's answer to q on lang's pages. With no kind: the reference
    if q is one, or else counts for each kind, the best `per` of each, and
    a suggestion when nothing matched. With a kind: one page of that kind,
    by relevance or in Bible order ("order"), with the counts of every kind."""
    q = q.replace("\x00", "").strip()[:200]
    answer = {"query": q, "lang": lang}
    query_terms = terms(q)
    if (len(q) < MIN_QUERY and not CJK_RUN.fullmatch(q)) or not query_terms:
        return {**answer, "reference": None, "totals": {}, "results": [], "suggestion": None}
    query = tsquery(lang, query_terms)
    if kind:
        # Every kind's count comes with the page, for the site's filters.
        totals, results = page(lang, query, kind, offset, limit, sort)
        return {**answer, "type": kind, "sort": sort, "offset": offset,
                "total": totals.get(kind, 0), "totals": totals, "results": results}
    books = SearchLanguage.objects.get(code=lang).books
    ref = reference(q, books, lang)
    if ref:
        # A reference is answered by its verses alone: its words and numbers
        # would otherwise match every note that mentions them.
        return {**answer, "reference": ref, "totals": {}, "results": [], "suggestion": None}
    totals, results = best_of_each(lang, query, per)
    return {**answer, "reference": None, "totals": totals, "results": results,
            "suggestion": None if totals else suggest(lang, query_terms)}
