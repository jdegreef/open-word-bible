"""Content checks: footnotes whose verse words something else, and verses
and glossary rows at odds with a language's terms glossary
(owb/content_checks.py says what each flags; scripts/content_checks.py
prints the same lists).

GET /api/admin/checks/?lang=id
        {language, languages: [{code, name, glossary}],
         notes: {total, kinds, hits: [...]},
         glossary: {file, verses: {total, kinds, hits}, rows: [...]},
         dismissed}
POST /api/admin/checks/dismiss/  {lang, signature}
        "This is fine": a hit someone has looked at is left out of the
        lists until the verse text it flagged changes. Each hit carries its
        signature; dismissed counts those left out.

The sentences, renderings and decisions come from the database; the
translated notes (data/notes/<lang>/) and the glossary
(docs/<language>-terms.md) from the files the deploy carries, as the site
reads them. These are heuristics for a person to look at, not rules: nothing
here fails a build or changes a record.

Measuring a language takes 10-15 seconds on the whole Bible, so each answer
is kept, under a stamp of what it was measured from (the sentences, the
language's notes and its glossary): in the cache, and in a ChecksAnswer row,
which outlives the cache being emptied. The import job measures every
language after an import (precompute_checks), so the page opens on a kept
answer; only when the content has changed since (a review, say) does a
request measure again, as before, and keep what it found.
"""
import hashlib
import json
import time

from django.core.cache import cache
from django.db.models import Max, Sum
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from owb import content_checks as cc
from owb import languages, notes, refs
from translation.models import Decision, DraftedCount, RecordChange, Rendering, Sentence, SentenceChange

from .inbox import verse_label
from .models import CheckDismissal, ChecksAnswer, record
from .permissions import admin_view

LEVELS = ("L", "B", "R")


def _stamp(lang):
    """What lang's checks are measured from in the database, by what the
    imports recorded changing: its renderings and English's (which the
    checks compare against), any decision, and the sentences drafted. A
    change in another language leaves it as it is, so an import that
    touches one language re-measures that one, not all 18."""
    langs = {lang, "en"}
    changed = SentenceChange.objects.filter(language__in=langs).aggregate(m=Max("id"))["m"] or 0
    decided = RecordChange.objects.filter(language__in=langs | {""}).aggregate(m=Max("id"))["m"] or 0
    drafted = DraftedCount.objects.filter(language__in=langs).aggregate(n=Sum("sentences"))["n"] or 0
    return f"{changed}.{decided}.{drafted}"


# Each file's digest, by where it is and its size and modification time, so
# a request reads a file again only once it has changed.
_digests = {}


def _file_digest(path):
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    digest = _digests.get(key)
    if digest is None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _digests[key] = digest
    return digest


def _files_stamp(lang):
    """A digest of the language's note files and glossary by what they hold.

    By content, not modification time: the import job (warm_admin) and the
    API each have their own checkout, with their own file times, and the
    answer the job keeps must be the one the API looks for."""
    h = hashlib.sha256()
    folder = notes.NOTES / lang
    paths = sorted(folder.glob("*.json")) if folder.is_dir() else []
    glossary = cc.glossary_path(languages.READING[lang]["name"])
    if glossary.is_file():
        paths.append(glossary)
    for path in paths:
        h.update(f"{path.name}:{_file_digest(path)};".encode())
    return h.hexdigest()[:16]


def _notes(lang):
    return cc.load_notes(lang)


def _glossary(lang):
    return cc.load_glossary(languages.READING[lang]["name"])


def records(lang):
    """The database's sentences as owb.content_checks reads records: id,
    refs, renderings in lang and English, footnoted meaning decisions."""
    order = {code: i for i, code in enumerate(refs.BOOK_CODES)}
    rows = sorted(Sentence.objects.values_list("id", "record_id", "refs", "book", "chapter", "verse", "number"),
                  key=lambda r: (order.get(r[3], 99), r[4], r[5], r[6]))
    out, by_id = [], {}
    for sid, record_id, verse_ids, *_ in rows:
        r = {"id": record_id, "refs": verse_ids, "renderings": {}, "decisions": []}
        out.append(r)
        by_id[sid] = r
    for sid, language, level, text in (Rendering.objects.filter(language__in={lang, "en"})
                                       .values_list("sentence_id", "language", "level", "text")):
        if sid in by_id:
            by_id[sid]["renderings"].setdefault(language, {})[level] = text
    for sid, key, category, choice, alternatives, reason in (
            Decision.objects.filter(layer="meaning", footnote=True, category__in=cc.CATEGORIES)
            .order_by("sentence_id", "order")
            .values_list("sentence_id", "key", "category", "choice", "alternatives", "reason")):
        if sid in by_id:
            by_id[sid]["decisions"].append({"id": key, "layer": "meaning", "footnote": True, "category": category,
                                            "choice": choice, "alternatives": list(alternatives), "reason": reason})
    return out


def _labelled(hits):
    for h in hits:
        h["label"] = verse_label(h["verse"])
    return hits


def _kinds(hits):
    out = {}
    for h in hits:
        out[h["kind"]] = out.get(h["kind"], 0) + 1
    return out


def stamped(key, stamp):
    """What is kept under key for stamp, or None. Each answer has one key
    with its stamp inside, so a new one replaces the old: stamped keys
    piled up in the 25 MB cache and pushed out the answers still in use."""
    kept = cache.get(key)
    return kept["value"] if kept and kept.get("stamp") == stamp else None


def keep(key, stamp, value, seconds=86400):
    cache.set(key, {"stamp": stamp, "value": value}, seconds)


def _english_stop(recs):
    stamp = _stamp("en")
    stop = stamped("staff.checks.en-stop", stamp)
    if stop is None:
        stop = cc.language_function_words(recs, "en")
        keep("staff.checks.en-stop", stamp, stop)
    return stop


def measure(lang):
    recs = records(lang)
    en_stop = _english_stop(recs)
    translated = None if lang == "en" else _notes(lang)
    note_hits = cc.note_mismatches(recs, lang, translated, stop=en_stop if lang == "en" else None, en_stop=en_stop)
    # The strongest first: an alternative against the English, then against
    # another level, then a missing choice; Bible order within each.
    rank = {("alternative", "english"): 0, ("alternative", "level"): 1}
    note_hits.sort(key=lambda h: rank.get((h["kind"], h.get("contrast")), 2))
    rows = [] if lang == "en" else _glossary(lang)
    verse_hits = cc.glossary_hits(rows, recs, lang) if rows else []
    name = languages.READING[lang]["name"]
    cc.flatten.cache_clear()  # a worker lives on: don't keep every verse's text
    return {
        "notes": {"total": len(note_hits), "kinds": _kinds(note_hits), "hits": _labelled(note_hits)},
        "glossary": {
            "file": f"docs/{name.lower()}-terms.md" if rows else None,
            "verses": {"total": len(verse_hits), "kinds": _kinds(verse_hits), "hits": _labelled(verse_hits)},
            "rows": cc.glossary_conflicts(rows),
        },
    }


def content_stamp(lang):
    """What lang's answer is measured from: the sentences, and its note and
    glossary files by what they hold."""
    return f"{_stamp(lang)}.{_files_stamp(lang)}"


def store(lang, stamp, answer, seconds=0.0):
    ChecksAnswer.objects.update_or_create(language=lang,
                                          defaults={"stamp": stamp, "answer": answer, "seconds": seconds})
    keep(f"staff.checks.{lang}", stamp, answer)


def precompute(lang, force=False):
    """Measure lang and keep the answer, unless the one kept is for the
    content as it is (and not force). Returns the seconds measuring took,
    or None if the kept answer was current."""
    stamp = content_stamp(lang)
    if not force and ChecksAnswer.objects.filter(language=lang, stamp=stamp).exists():
        return None
    start = time.perf_counter()
    answer = measure(lang)
    took = time.perf_counter() - start
    store(lang, stamp, answer, took)
    return took


def cached(lang, stamp=None):
    """lang's answer in the cache for the content as it is, or None."""
    return stamped(f"staff.checks.{lang}", content_stamp(lang) if stamp is None else stamp)


def kept_answer(lang):
    """lang's answer for the content as it is: from the cache, else the
    ChecksAnswer row, else measured now (and kept in both)."""
    stamp = content_stamp(lang)
    answer = cached(lang, stamp)
    if answer is not None:
        return answer
    row = ChecksAnswer.objects.filter(language=lang, stamp=stamp).values_list("answer", flat=True).first()
    if row is not None:
        keep(f"staff.checks.{lang}", stamp, row)
        return row
    start = time.perf_counter()
    answer = measure(lang)
    store(lang, stamp, answer, time.perf_counter() - start)
    return answer


def signature(hit):
    """A hit by what it flags, the verse text included: a dismissal holds
    only while the text is as it was."""
    key = [hit.get("record"), hit.get("kind"), hit.get("decision") or hit.get("term") or "", hit.get("form", ""),
           sorted(hit.get("levels") or [hit.get("level")]), hit.get("text", "")]
    return hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


def _without_dismissed(lang, answer):
    gone = dismissed(lang)
    dropped = 0

    def keep(hits):
        nonlocal dropped
        out = []
        for h in hits:
            sig = signature(h)
            if sig in gone:
                dropped += 1
            else:
                out.append({**h, "signature": sig})
        return out
    notes_hits, verse_hits = keep(answer["notes"]["hits"]), keep(answer["glossary"]["verses"]["hits"])
    return {**answer,
            "notes": {**answer["notes"], "hits": notes_hits, "total": len(notes_hits), "kinds": _kinds(notes_hits)},
            "glossary": {**answer["glossary"], "verses": {**answer["glossary"]["verses"], "hits": verse_hits,
                                                          "total": len(verse_hits), "kinds": _kinds(verse_hits)}},
            "dismissed": dropped}


def dismissed(lang):
    """The signatures of lang's hits found fine."""
    return set(CheckDismissal.objects.filter(language=lang).values_list("signature", flat=True))


@admin_view("overview", methods=("POST", "DELETE"))
def dismiss(request):
    """POST {lang, signature}: found fine; DELETE ?lang=&signature=: take it
    back. For editors and the language's reviewers."""
    data = request.data if request.method == "POST" and isinstance(request.data, dict) else request.query_params
    lang, sig = data.get("lang"), str(data.get("signature") or "")
    if lang not in languages.READING:
        raise ValidationError({"lang": "Choose a reading language."})
    from .review import reviewing   # review imports what imports this module
    if "inbox" not in request.admin_areas and lang not in reviewing(request.user):
        return Response({"detail": "Editors and the language's reviewers decide a hit is fine.", "code": "forbidden"},
                        status=status.HTTP_403_FORBIDDEN)
    if request.method == "DELETE":
        gone, _ = CheckDismissal.objects.filter(language=lang, signature=sig).delete()
        if gone:
            record(request.user, "check.undismiss", f"{lang} hit", language=lang)
        return Response(status=status.HTTP_204_NO_CONTENT)
    answer = kept_answer(lang)
    hit = next((h for h in answer["notes"]["hits"] + answer["glossary"]["verses"]["hits"] if signature(h) == sig), None)
    if hit is None:
        raise ValidationError({"signature": "That hit isn't in the list now.", "code": "not_found"})
    CheckDismissal.objects.get_or_create(language=lang, signature=sig,
                                         defaults={"record_id": hit["record"], "user": request.user})
    record(request.user, "check.dismiss", f"{hit['record']} ({lang})", kind=hit["kind"])
    return Response({"dismissed": True}, status=status.HTTP_201_CREATED)


@admin_view("overview")
def checks(request):
    lang = request.query_params.get("lang", "en")
    if lang not in languages.READING:
        raise ValidationError({"lang": "Choose a reading language."})
    answer = _without_dismissed(lang, kept_answer(lang))
    return Response({**answer, "language": lang,
                     "languages": [{"code": c, "name": entry["name"],
                                    "glossary": cc.glossary_path(entry["name"]).is_file()}
                                   for c, entry in languages.READING.items()]})
