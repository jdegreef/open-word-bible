"""Review: people approving what the AI drafted, one sentence at a time.

GET  /api/admin/review/?layer=&book=&chapter=&state=&order=&offset=
        the reviewer's queue for one layer, in Bible order (or, with
        order=reads, the chapters readers open most first: staff/reads.py),
        with each sentence's state and the counts by state
GET  /api/admin/review/<record_id>/?layer=
        one sentence for review: the record, its source words, its review
        trail, its state in the layer and the next sentence to review
POST /api/admin/review/<record_id>/  {layer, action, note}
        approve, flag (a note saying what is wrong) or comment
POST /api/admin/review/<record_id>/  {layer, action: "undo", event}
        take back your own step (event's id) within UNDO_MINUTES, while
        it is still the latest in the sentence's trail: a slip of the
        a key, say. The step goes from the trail and the activity log
        says it was taken back
GET  /api/admin/review/flags/
        open flags in every layer, for editors to act on (staff/flags.py)

A layer is the meaning of the sentences translated from one original
language ("grc", the New Testament; "hbo", the Old), which scholar reviewers
of that language approve, or the wording in one reading language ("en",
"fr", ...), which its language reviewers approve. Super admins may review
any layer. Every action is a ReviewEvent by the person who made it; Claude
never approves anything.

An approval keeps a digest of what was approved (the literal gloss and the
meaning decisions, or the language's renderings and rendering decisions). A
sentence whose digest has changed since, because an import changed it, is
"changed since approval" and goes back in the queue. A flag stays open until
the layer is approved again.

Each sentence's state in a layer is kept in ReviewState (one row per
sentence approved or flagged in the layer, kept up to date as events are
saved), so queues are filtered, counted and paged in the database. refresh()
compares the approvals of sentences saved since they were last checked with
what the sentences say now, so "changed since approval" needs no full
rebuild after an import or a review.

Approving the meaning moves a sentence from ai_draft to meaning_reviewed.
Wording approvals are kept per language and don't change the sentence's
status: when a sentence counts as "reviewed" is the charter's to decide.
"""
import hashlib
import json
from datetime import timedelta

from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Count, F, FilteredRelation, Max, OuterRef, Prefetch, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.models import Role
from api.views import record_json
from owb import languages, refs
from texts.models import Word
from translation import counts
from translation.models import Decision, Rendering, ReviewEvent, ReviewState, Sentence, Status

from . import hints
from .inbox import verse_label
from .models import ChapterReads, record
from . import people
from .permissions import REFRESHED, admin_view, is_super_admin
from .snapshot import snapshot

A = ReviewEvent.Action
RS = ReviewState.State
PAGE = 50
BIBLE_ORDER = ("book_order", "chapter", "verse", "number", "id")
# Longer than an import takes to commit one file's sentences (refresh).
SLACK = timedelta(minutes=15)
ORDER = {code: i for i, code in enumerate(refs.BOOK_CODES)}
STATES = ("not_reviewed", "approved", "changed", "flagged")


def _meaning(layer):
    return layer in languages.ORIGINAL


ORIGINAL_LAYERS = tuple(languages.ORIGINAL)


def layer_json(code):
    if _meaning(code):
        name = languages.ORIGINAL[code]["name"]
        return {"code": code, "kind": "meaning", "name": f"Meaning ({name})",
                "books": "New Testament" if code == "grc" else "Old Testament"}
    return {"code": code, "kind": "wording", "name": f"{languages.READING[code]['name']} wording"}


def layers(user):
    """The layers user may open in review (queues, sentences, trails):
    every layer for a super admin, otherwise those user reviews.
    Originals first, then reading languages."""
    if is_super_admin(user):
        return [*languages.ORIGINAL, *languages.READING]
    return reviewing(user)


def reviewing(user):
    """The layers user may approve and flag in: those of user's scholar
    and language reviewer roles, for a super admin too (the charter: the
    reviewed badge always means someone qualified checked it; a super
    admin who reviews grants themselves the role)."""
    mine = set(user.roles.filter(kind__in=[Role.Kind.SCHOLAR_REVIEWER, Role.Kind.LANGUAGE_REVIEWER])
               .values_list("language", flat=True))
    return [code for code in [*languages.ORIGINAL, *languages.READING] if code in mine]


NOT_A_REVIEWER = ("Approving and flagging take a reviewer role for this layer, for a super admin too, so the "
                  "reviewed badge always means a qualified person checked it. A super admin can grant one in "
                  "Team & access.")


def _scope(layer):
    """The sentences in a layer: translated from that original language, or
    drafted in that reading language."""
    if _meaning(layer):
        return Sentence.objects.filter(source_edition__language=layer)
    return Sentence.objects.filter(id__in=Rendering.objects.filter(language=layer).values("sentence_id"))


def _approve(layer):
    return A.MEANING_REVIEWED if _meaning(layer) else A.REVIEWED


def _decision(d):
    return [d.key, d.category, d.levels, d.tokens, d.choice, d.alternatives, d.reason, d.uncertain, d.footnote]


def _hash(parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _meaning_hash(sentence):
    return _hash([sentence.literal_gloss, [_decision(d) for d in sentence.decisions.all() if d.layer == "meaning"]])


def _wording_hash(sentence, layer):
    return _hash([sorted((r.level, r.text) for r in sentence.renderings.all() if r.language == layer),
                  [_decision(d) for d in sentence.decisions.all() if d.layer == "rendering" and d.language == layer]])


def digest(sentence, layer):
    """What a reviewer of layer approves in sentence (renderings and
    decisions prefetched, the meaning's too: _with_texts), as a hash.

    Wording is approved over the meaning it says: "w:<wording>:<meaning>",
    so a change to the meaning alone (a merged meaning-change request)
    sends a wording approval back for another look, and says that it was
    the meaning that moved (meaning_moved). Approvals made before kept
    the wording's hash alone, and are compared the old way (matches)."""
    if _meaning(layer):
        return _meaning_hash(sentence)
    return f"w:{_wording_hash(sentence, layer)[:30]}:{_meaning_hash(sentence)[:30]}"


def matches(approved, sentence, layer):
    """Whether an approval's digest still holds for sentence as it is."""
    if not _meaning(layer) and not approved.startswith("w:"):
        return approved == _wording_hash(sentence, layer)
    return approved == digest(sentence, layer)


def text_unchanged(approved, sentence, layer):
    """Whether what the layer's reviewer reads (the gloss, or the wording)
    is as approved, whatever the meaning beneath it has done."""
    if _meaning(layer):
        return approved == digest(sentence, layer)
    if approved.startswith("w:"):
        return approved.split(":")[1] == _wording_hash(sentence, layer)[:30]
    return approved == _wording_hash(sentence, layer)


def meaning_moved(approved, sentence, layer):
    """A wording approval whose wording stands but whose meaning has changed."""
    return (not _meaning(layer) and approved.startswith("w:") and text_unchanged(approved, sentence, layer)
            and approved.split(":")[2] != _meaning_hash(sentence)[:30])


def _with_texts(queryset, layer):
    if _meaning(layer):
        return queryset.prefetch_related(Prefetch("decisions", Decision.objects.filter(layer="meaning")))
    return queryset.prefetch_related(Prefetch("renderings", Rendering.objects.filter(language=layer)),
                                     Prefetch("decisions", Decision.objects.filter(Q(language=layer) |
                                                                                   Q(layer="meaning"))))


def _in_layer(sentences, layer):
    """sentences with their state in layer (st) and the id of their latest
    approval or flag there (last_id), from ReviewState."""
    return (sentences.annotate(rs=FilteredRelation("review_states", condition=Q(review_states__layer=layer)))
            .annotate(st=Coalesce("rs__state", Value("not_reviewed")), last_id=F("rs__event_id")))


def _write_states(rows):
    """Set (review state id, event id, state, checked_at) for many rows in one
    UPDATE, only where the row is still on that event (an approval made
    meanwhile has reset its row, to be compared next time)."""
    if not rows:
        return
    table = connection.ops.quote_name(ReviewState._meta.db_table)
    values = ", ".join(["(%s, %s, %s, %s::timestamptz)"] * len(rows))
    with connection.cursor() as c:
        c.execute(f"UPDATE {table} AS rs SET state = v.state, checked_at = v.checked "
                  f"FROM (VALUES {values}) AS v(id, event_id, state, checked) "
                  "WHERE rs.id = v.id AND rs.event_id = v.event_id",
                  [x for row in rows for x in row])


def refresh(layer):
    """Compare each approval in layer whose sentence has been saved since it
    was last compared (an import saves the sentences it changes) with what
    the sentence says now: "approved" if it still matches, "changed" if not.
    Only approvals never compared, and sentences saved after the last
    refresh of the layer began, are looked at; or SLACK before, for an
    import that had not committed yet then (updated_at is when a sentence
    was saved, not when the import committed it)."""
    done_here = REFRESHED.get()
    if done_here is not None:
        if layer in done_here:
            return
        done_here.add(layer)
    began = timezone.now()
    newest = Sentence.objects.aggregate(t=Max("updated_at"))["t"]
    key = f"staff.review.refreshed.{layer}"
    since = cache.get(key)
    approvals = (ReviewState.objects.filter(layer=layer, state__in=[RS.APPROVED, RS.CHANGED])
                 .values_list("id", "sentence_id", "event_id", "event__digest"))
    saved = approvals.filter(checked_at__lt=F("sentence__updated_at"))
    if since is not None:
        saved = saved.filter(sentence__updated_at__gt=since)
    stale = list({*approvals.filter(checked_at__isnull=True), *saved})
    for start in range(0, len(stale), 500):
        chunk = stale[start:start + 500]
        sentences = _with_texts(Sentence.objects.filter(id__in=[row[1] for row in chunk]), layer).in_bulk()
        # One UPDATE a chunk: an import gives each sentence its own
        # updated_at, so grouping by it made one UPDATE per approval.
        _write_states([(pk, event_id, RS.APPROVED if matches(approved, sentences[sid], layer) else RS.CHANGED,
                        sentences[sid].updated_at) for pk, sid, event_id, approved in chunk])
    if stale:
        settle_status(layer, [row[1] for row in stale])
    # Every sentence saved by then has been compared.
    done = min(newest, began - SLACK) if newest else None
    if done is not None and (since is None or done > since + timedelta(minutes=1)):
        cache.set(key, done, 30 * 86400)


def states(layer):
    """{sentence id: "approved", "changed" or "flagged"} for every sentence
    in the layer that has been approved or flagged."""
    refresh(layer)
    return dict(ReviewState.objects.filter(layer=layer).values_list("sentence_id", "state"))


def state_of(layer, sentence_id):
    refresh(layer)
    return (ReviewState.objects.filter(layer=layer, sentence_id=sentence_id).values_list("state", flat=True).first()
            or "not_reviewed")


def open_flag_count():
    return ReviewState.objects.filter(state=RS.FLAGGED).count()


def _next(layer, s):
    """The record id of the next sentence after s in the layer's queue that
    isn't approved, or None: one query, read along the Bible order index
    from s's book."""
    o, c, v, n = s.book_order, s.chapter, s.verse, s.number
    after = (Q(book_order__gt=o) | Q(book_order=o, chapter__gt=c) | Q(book_order=o, chapter=c, verse__gt=v)
             | Q(book_order=o, chapter=c, verse=v, number__gt=n)
             | Q(book_order=o, chapter=c, verse=v, number=n, id__gt=s.id))
    return (_in_layer(_scope(layer), layer).filter(after, ~Q(st=RS.APPROVED), book_order__gte=o)
            .order_by(*BIBLE_ORDER).values_list("record_id", flat=True).first())


def _books(layer):
    """The layer's books in Bible order, cached until a sentence is added or
    saved again."""
    key = f"staff.review.books.{layer}.{counts.content_stamp()}"
    books = cache.get(key)
    if books is None:
        books = [b for _, b in _scope(layer).order_by("book_order").values_list("book_order", "book").distinct()]
        cache.set(key, books, 7 * 86400)
    return books


def _layer(layer, allowed):
    layer = layer or (allowed[0] if allowed else "")
    if not allowed:
        raise _Forbidden("Your roles don't review any part of the translation.")
    if layer not in allowed:
        raise _Forbidden("Your roles don't review this layer.")
    return layer


class _Forbidden(Exception):
    pass


def _forbidden(e):
    return Response({"detail": str(e), "code": "forbidden"}, status=status.HTTP_403_FORBIDDEN)


def _event_json(e, sentence=None):
    """A review event; with its sentence (texts prefetched), for an
    approval, whether it still holds ("changed") and, for wording, whether
    only the meaning beneath it moved ("meaning_changed")."""
    out = {"id": e.id, "action": e.action, "label": e.get_action_display(), "language": e.language,
           "by": people.name(e.user), "note": e.note, "at": e.created_at}
    if sentence is not None and e.action in (A.MEANING_REVIEWED, A.REVIEWED):
        code = e.language or sentence.source_edition.language
        out["changed"] = not matches(e.digest, sentence, code)
        if not _meaning(code):
            out["meaning_changed"] = meaning_moved(e.digest, sentence, code)
    return out


def meaning_state(sentence):
    """The meaning's state for a sentence (its original language's layer)."""
    code = sentence.source_edition.language
    refresh(code)
    return {"layer": layer_json(code), "state": state_of(code, sentence.id)}


@admin_view("review")
def queue(request):
    allowed = layers(request.user)
    try:
        layer = _layer(request.query_params.get("layer"), allowed)
    except _Forbidden as e:
        return _forbidden(e)
    book = (request.query_params.get("book") or "").upper()
    if book and book not in ORDER:
        raise ValidationError({"book": "Choose a book.", "code": "invalid_book"})
    try:
        chapter = int(request.query_params.get("chapter") or 0)
        offset = max(int(request.query_params.get("offset") or 0), 0)
    except ValueError:
        raise ValidationError({"detail": "Chapter and offset are numbers."})
    order = request.query_params.get("order") or ""
    if order not in ("", "reads"):
        raise ValidationError({"order": "Choose Bible order or reads.", "code": "invalid_order"})
    state = request.query_params.get("state") or ""
    if state and state not in (*STATES, "todo"):
        raise ValidationError({"state": "Choose a state.", "code": "invalid_state"})
    refresh(layer)
    rows = _scope(layer)
    if book:
        rows = rows.filter(book=book)
        if chapter:
            rows = rows.filter(chapter=chapter)
    rows = _in_layer(rows, layer)
    counts = {s: 0 for s in STATES}
    for row in rows.order_by().values("st").annotate(n=Count("id")):
        counts[row["st"]] = row["n"]
    total = sum(counts.values())
    if state == "todo":
        rows, matching = rows.filter(~Q(st=RS.APPROVED)), total - counts["approved"]
    elif state:
        rows, matching = rows.filter(st=state), counts[state]
    else:
        matching = total
    if order == "reads":
        # The chapters readers open most first (staff/reads.py), then Bible order.
        views = ChapterReads.objects.filter(book=OuterRef("book"), chapter=OuterRef("chapter")).values("views")[:1]
        rows = rows.annotate(reads=Coalesce(Subquery(views), Value(0))).order_by("-reads", *BIBLE_ORDER)
    else:
        rows = rows.order_by(*BIBLE_ORDER)
    page = list(rows.values_list("id", "record_id", "book", "chapter", "verse", "st", "last_id")[offset:offset + PAGE])
    ids = [r[0] for r in page]
    # For wording, where each sentence's meaning stands (its original
    # language's layer), so a flagged or unreviewed meaning shows in the list.
    meaning = {}
    if not _meaning(layer):
        for code in ORIGINAL_LAYERS:
            refresh(code)
        meaning = dict(ReviewState.objects.filter(sentence_id__in=ids, layer__in=ORIGINAL_LAYERS)
                       .values_list("sentence_id", "state"))
    if _meaning(layer):
        preview = dict(Sentence.objects.filter(id__in=ids).values_list("id", "literal_gloss"))
    else:
        preview = {}
        for sid, level, text in (Rendering.objects.filter(sentence_id__in=ids, language=layer)
                                 .values_list("sentence_id", "level", "text")):
            if level == "B" or sid not in preview:
                preview[sid] = text
    latest = ReviewEvent.objects.select_related("user").in_bulk([r[6] for r in page if r[6]])
    books = _books(layer)
    return Response({
        "layer": layer_json(layer), "layers": [layer_json(code) for code in allowed],
        "may_review": layer in reviewing(request.user),
        "books": [{"code": b, "name": refs.BOOK_NAMES.get(b, b)} for b in books],
        "counts": {**counts, "total": total},
        "offset": offset, "more": offset + PAGE < matching, "matching": matching,
        "sentences": [{
            "record": r[1], "verse": f"{r[2]}.{r[3]}.{r[4]}", "label": verse_label(f"{r[2]}.{r[3]}.{r[4]}"),
            "state": r[5], "preview": preview.get(r[0], ""),
            **({"meaning": meaning.get(r[0], "not_reviewed")} if not _meaning(layer) else {}),
            "last": _event_json(latest[r[6]]) if r[6] in latest else None,
        } for r in page],
    })


def _fits(sentence, layer):
    if _meaning(layer):
        return sentence.source_edition.language == layer
    return any(r.language == layer for r in sentence.renderings.all())


@admin_view("review", methods=("GET", "POST"))
def sentence(request, record_id):
    s = (Sentence.objects.filter(record_id=record_id).select_related("source_edition")
         .prefetch_related("renderings", "decisions").first())
    if s is None:
        raise NotFound(f"No sentence {record_id!r}")
    allowed = layers(request.user)
    data = request.data if request.method == "POST" and isinstance(request.data, dict) else {}
    asked = str(data.get("layer") or "") if request.method == "POST" else request.query_params.get("layer")
    fitting = [code for code in allowed if _fits(s, code)]
    try:
        layer = _layer(asked or (fitting[0] if fitting else ""), allowed)
    except _Forbidden as e:
        return _forbidden(e)
    if not _fits(s, layer):
        raise ValidationError({"layer": f"{record_id} isn't in {layer_json(layer)['name']}.", "code": "not_in_layer"})
    if request.method == "POST":
        return _act(request, s, layer, data)
    trail = list(s.review_events.select_related("user"))
    words = {w.id: {"text": w.text, "lemma": w.lemma, "gloss": w.gloss, "morph": w.morph}
             for w in Word.objects.filter(id__in=s.tokens)}
    return Response({
        "layer": layer_json(layer), "layers": [layer_json(code) for code in fitting],
        "record": record_json(s), "verse": s.refs[0], "label": verse_label(s.refs[0]), "words": words,
        "languages": [{"code": c, "name": lang["name"]} for c, lang in languages.READING.items()],
        "state": state_of(layer, s.id),
        "may_review": layer in reviewing(request.user),
        # What an approval from this page approves: sent back as "seen", so
        # a sentence changed while it was being read isn't approved unread.
        "digest": digest(s, layer),
        "trail": [_event_json(e, s) for e in trail],
        # Wording is read against the meaning: where its review stands, and
        # whether this layer's approval stands only on a meaning since changed.
        **({"meaning": meaning_state(s)} if not _meaning(layer) else {}),
        "hints": hints.sentence_hints(s, layer),
        "next": _next(layer, s),
    })


def _act(request, s, layer, data):
    action = data.get("action")
    if action == "undo":
        return _undo(request, s, layer, data.get("event"))
    if action not in ("approve", "flag", "comment"):
        raise ValidationError({"action": "Choose approve, flag or comment.", "code": "invalid_action"})
    if action != "comment" and layer not in reviewing(request.user):
        return _forbidden(NOT_A_REVIEWER)
    note = str(data.get("note") or "").strip()
    if action != "approve" and not note:
        raise ValidationError({"note": "Say what you noticed.", "code": "empty"})
    if len(note) > 4000:
        raise ValidationError({"note": "Keep it under 4,000 characters.", "code": "too_long"})
    seen = data.get("seen") if action == "approve" else None
    if seen is not None and not isinstance(seen, str):
        raise ValidationError({"seen": "Send the digest the sentence was shown with.", "code": "invalid"})
    try:
        event = apply(request.user, s, layer, action, note, seen=seen)
    except Changed:
        return Response({"detail": "This sentence changed while you were reading it, so it wasn't approved. "
                                   "Read the new wording, then approve.", "code": "changed"},
                        status=status.HTTP_409_CONFLICT)
    return Response({"event": _event_json(event), "state": state_of(layer, s.id),
                     "next": _next(layer, s)}, status=status.HTTP_201_CREATED)


class Changed(Exception):
    """The sentence isn't what the reviewer was shown (apply's seen)."""


def apply(user, s, layer, action, note, seen=None, settle=True):
    """Record user's action ("approve", "flag" or "comment", already
    checked) on s in layer, which user may review and s is in: one
    ReviewEvent, with the digest and snapshot of what an approval approves.
    seen, for an approval, is the digest of what the reviewer was shown:
    Changed is raised if the sentence no longer matches it. staff/bulk.py
    applies it a sentence at a time, with settle=False, and settles the
    statuses once at the end (settle_status reads every approval in the
    layer, so once per sentence was most of a chapter's time)."""
    kind = {"approve": _approve(layer), "flag": A.FLAGGED, "comment": A.COMMENT}[action]
    with transaction.atomic():
        # One step at a time on a sentence (two reviewers at once, an
        # undo, an import saving it): the row is locked until this commits.
        Sentence.objects.select_for_update().filter(pk=s.pk).first()
        if action == "approve":
            # What is approved is the sentence as it is now, read under the lock.
            s = _with_texts(Sentence.objects.filter(pk=s.pk), layer).select_related("source_edition").get()
            now = digest(s, layer)
            if seen is not None and seen != now:
                raise Changed
        # Saving the event brings the sentence's ReviewState up to date.
        event = ReviewEvent.objects.create(sentence=s, user=user, action=kind, note=note,
                                           language="" if _meaning(layer) else layer,
                                           digest=now if action == "approve" else "",
                                           snapshot=snapshot(s, layer) if action == "approve" else {})
        if action == "approve":
            # The digest was just taken from s as it is: no need to compare again.
            ReviewState.objects.filter(sentence=s, layer=layer, event=event).update(checked_at=s.updated_at)
        if settle:
            settle_status(layer, [s.pk])
    return event


def settle_status(layer, ids=None):
    """A sentence's status says "meaning reviewed" while, and only while,
    its meaning layer is approved now: not flagged since, not changed since
    the approval, not taken back. (ids: just these sentences.) Only the
    meaning layer moves the status; "reviewed" and "revised" come from the
    content and are left alone."""
    if not _meaning(layer):
        return
    sentences = Sentence.objects.filter(source_edition__language=layer)
    if ids is not None:
        sentences = sentences.filter(pk__in=ids)
    approved = ReviewState.objects.filter(layer=layer, state=RS.APPROVED).values("sentence_id")
    # update(), not save(): updated_at says when the text last changed.
    sentences.filter(status=Status.AI_DRAFT, pk__in=approved).update(status=Status.MEANING_REVIEWED)
    sentences.filter(status=Status.MEANING_REVIEWED).exclude(pk__in=approved).update(status=Status.AI_DRAFT)


UNDO_MINUTES = 10


def take_back(user, s, layer, event_id):
    """Delete user's own latest step in s's trail, made in the last
    UNDO_MINUTES, inside the caller's transaction. Deleting the event brings
    the sentence's ReviewState back to what the trail now says; the caller
    settles the status (settle_status). Returns the step's label; raises
    ValidationError, or _Forbidden for someone else's step."""
    Sentence.objects.select_for_update().filter(pk=s.pk).first()   # as apply() does
    latest = (ReviewEvent.objects.filter(sentence=s)
              .order_by("-created_at", "-id").first())
    if latest is None or str(latest.id) != str(event_id):
        raise ValidationError({"event": "Only the latest step on a sentence can be taken back; someone has "
                                        "acted on it since.", "code": "not_latest"})
    if latest.user_id != user.id:
        raise _Forbidden("You can take back only your own steps.")
    if latest.created_at < timezone.now() - timedelta(minutes=UNDO_MINUTES):
        raise ValidationError({"event": f"A step can be taken back for {UNDO_MINUTES} minutes; this one is "
                                        "older. Add a new one instead.", "code": "too_late"})
    if (latest.language or s.source_edition.language) != layer:
        raise ValidationError({"event": "That step is in another review layer.", "code": "not_in_layer"})
    # A flag someone has answered or acted on is a conversation now (a
    # reply, a fix filed from it, a decline): taking it back would delete it.
    if latest.action == A.FLAGGED and (latest.closed_at or latest.replies.exists()):
        raise ValidationError({"event": "Someone has replied to this flag or acted on it, so it can't be taken "
                                        "back. Add a comment, or reply on the flag.", "code": "answered"})
    label = latest.get_action_display()
    latest.delete()
    return label


def _undo(request, s, layer, event_id):
    """Take back request.user's own latest step in s's trail (take_back),
    and the sentence's status with it (settle_status)."""
    try:
        with transaction.atomic():
            label = take_back(request.user, s, layer, event_id)
            settle_status(layer, [s.pk])
            record(request.user, "review.undo", f"{label} on {s.record_id}", layer=layer)
    except _Forbidden as e:
        return _forbidden(e)
    return Response({"state": state_of(layer, s.id), "next": _next(layer, s)})
