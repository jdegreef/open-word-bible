"""Reviewer flags as a conversation that ends.

GET  /api/admin/review/flags/?closed=1&layer=fr&offset=0
        open flags in every layer (or one), newest first, each with its
        thread and where it stands (editors), a page of PAGE at a time;
        closed=1 adds the flags closed in the last CLOSED_DAYS days
POST /api/admin/review/flags/<event id>/  {action, text}
        reply: an editor, or the reviewer who flagged it
        decline {text}: an editor settles it with the text as it is, for
            the reason given; the flag closes
        resolve {text}: an editor settles it another way; the flag closes

A flag is "open" until it is settled; "fix" once a fix request has been
filed from it (staff/fixes.py, flag=) and it waits on that; "fixed" once
that fix merges (sync_fixes closes it and tells the reviewer to look
again); "declined" or "resolved" once an editor closes it; "approved" once the layer is
approved again (which settles it as before). A closed flag no longer makes
the sentence flagged, but it leaves it "not reviewed", not approved: an
approval the flag overruled doesn't come back by an editor's decision, only
by a reviewer's new approval (translation ReviewState.sync). The reviewer who
flagged it is emailed each reply and how it ended, and sees them in My
review. Nothing here approves anything.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from owb import languages
from translation.models import ReviewEvent, ReviewState

from . import notify, people
from .inbox import verse_label
from .models import FlagReply, record
from .permissions import admin_view
from .review import _event_json, layer_json, settle_status

A = ReviewEvent.Action
RS = ReviewState.State
CLOSED_DAYS = 30


def _approved_after():
    """Whether the flag's layer has been approved since it was raised."""
    return Exists(ReviewEvent.objects.filter(sentence_id=OuterRef("sentence_id"), language=OuterRef("language"),
                                             action__in=[A.MEANING_REVIEWED, A.REVIEWED],
                                             created_at__gt=OuterRef("created_at")))


def with_outcome(flags):
    return flags.annotate(approved_after=_approved_after())


def outcome(flag, replies):
    """Where a flag stands: "open", "fix", "declined", "resolved" or
    "approved" (its layer approved since: with_outcome). Each flag is its
    own: a second flag on the sentence doesn't settle the first."""
    if flag.closed_at:
        return flag.closed_as or "resolved"
    if flag.approved_after:
        return "approved"
    return "fix" if any(r.kind == FlagReply.Kind.FIX for r in replies) else "open"


def reply_json(r):
    return {"id": r.id, "kind": r.kind, "label": r.get_kind_display(), "by": people.name(r.user) if r.user else "",
            "text": r.text, "fix_issue": r.fix_issue, "at": r.created_at}


def layer_of(flag):
    return flag.language or flag.sentence.source_edition.language


def flag_json(flag):
    """A flag (annotated by with_outcome) with its thread."""
    replies = list(flag.replies.all())
    vid = flag.sentence.refs[0]
    return {**_event_json(flag), "layer": layer_json(layer_of(flag)), "record": flag.sentence.record_id,
            "verse": vid, "label": verse_label(vid), "outcome": outcome(flag, replies),
            "closed_at": flag.closed_at, "thread": [reply_json(r) for r in replies]}


def listed(flags):
    return [flag_json(f) for f in with_outcome(flags).select_related("user", "sentence__source_edition")
            .prefetch_related("replies__user")]


def in_layer(flags, layer):
    """flags cut to one layer: a reading language's, or the meaning of the
    sentences from one original language (meaning flags carry no language,
    so Greek and Hebrew are told apart by the sentence)."""
    if layer in languages.ORIGINAL:
        return flags.filter(language="", sentence__source_edition__language=layer)
    return flags.filter(language=layer)


def open_flags():
    """Every flag still open, newest first: not closed, and its layer not
    approved since. Two flags on one sentence are both open."""
    return (with_outcome(ReviewEvent.objects.filter(action=A.FLAGGED, closed_at__isnull=True))
            .filter(approved_after=False).order_by("-created_at", "-id"))


def closed_recently(user=None):
    since = timezone.now() - timedelta(days=CLOSED_DAYS)
    flags = ReviewEvent.objects.filter(action=A.FLAGGED, closed_at__gte=since)
    if user is not None:
        flags = flags.filter(user=user)
    return flags.order_by("-closed_at", "-id")


PAGE = 50


@admin_view("inbox")
def flags(request):
    """A page of PAGE flags, open ones first (newest first), then with
    closed=1 those settled lately; layer= narrows to one layer."""
    params = request.query_params
    layer = params.get("layer") or ""
    if layer and layer not in (*languages.ORIGINAL, *languages.READING):
        raise ValidationError({"layer": "Choose a layer.", "code": "invalid_layer"})
    try:
        offset = max(int(params.get("offset") or 0), 0)
    except ValueError:
        offset = 0
    parts = [open_flags()] + ([closed_recently()] if params.get("closed") else [])
    if layer:
        parts = [in_layer(p, layer) for p in parts]
    out, total, skip = [], 0, offset
    for part in parts:
        n = part.count()
        total += n
        if skip >= n:
            skip -= n
            continue
        want = PAGE - len(out)
        if want > 0:
            out += listed(part[skip:skip + want])
        skip = 0
    return Response({"flags": out, "total": total, "offset": offset, "page": PAGE,
                     "layers": [layer_json(c) for c in (*languages.ORIGINAL, *languages.READING)]})


@admin_view("overview", methods=("POST",))
def flag(request, event_id):
    f = (with_outcome(ReviewEvent.objects.filter(id=event_id, action=A.FLAGGED))
         .select_related("user", "sentence__source_edition").first())
    if f is None:
        raise NotFound("No such flag.")
    data = request.data if isinstance(request.data, dict) else {}
    action = data.get("action")
    text = str(data.get("text") or "").strip()
    if len(text) > 4000:
        raise ValidationError({"text": "Keep it under 4,000 characters.", "code": "too_long"})
    editor = "inbox" in request.admin_areas
    if action == "reply":
        if not (editor or f.user_id == request.user.id):
            return Response({"detail": "Editors, and the reviewer who flagged it, reply to a flag.",
                             "code": "forbidden"}, status=status.HTTP_403_FORBIDDEN)
        if f.closed_at or f.approved_after:
            raise ValidationError({"detail": "This flag is settled, so it takes no more replies. Flag the sentence "
                                             "again if something is still wrong.", "code": "closed"})
        if not text:
            raise ValidationError({"text": "Write the reply.", "code": "empty"})
        r = FlagReply.objects.create(flag=f, user=request.user, kind=FlagReply.Kind.REPLY, text=text)
    elif action in ("decline", "resolve"):
        if not editor:
            return Response({"detail": "Editors settle flags.", "code": "forbidden"},
                            status=status.HTTP_403_FORBIDDEN)
        if f.closed_at:
            raise ValidationError({"detail": "This flag is already settled.", "code": "closed"})
        if action == "decline" and not text:
            raise ValidationError({"text": "Say why the text stays as it is.", "code": "empty"})
        kind = FlagReply.Kind.DECLINED if action == "decline" else FlagReply.Kind.RESOLVED
        with transaction.atomic():
            r = FlagReply.objects.create(flag=f, user=request.user, kind=kind, text=text)
            ReviewEvent.objects.filter(pk=f.pk).update(closed_at=timezone.now(), closed_by=request.user,
                                                       closed_as=kind)
            f.refresh_from_db()
            ReviewState.sync(f.sentence_id, f.language, saved=f.pk)
            settle_status(layer_of(f), [f.sentence_id])
    else:
        raise ValidationError({"action": "Choose reply, decline or resolve.", "code": "invalid_action"})
    record(request.user, f"flag.{action}", f"{f.sentence.record_id} ({layer_json(layer_of(f))['name']})",
           flag=f.id)
    if f.user_id != request.user.id:
        tell(f, r)
    else:
        tell_editors(f, r)
    return Response({"flag": flag_json(f)}, status=status.HTTP_201_CREATED)


def tell_editors(f, r):
    """Email the editors in f's conversation (or, before any, every editor)
    a reply from the reviewer who flagged it."""
    from .inbox import inbox_team   # inbox imports what imports this module
    ids = set(f.replies.exclude(user=f.user).exclude(user__isnull=True).values_list("user_id", flat=True))
    team = [u for u in inbox_team() if u.is_active and (not ids or u.id in ids)]
    name = layer_json(layer_of(f))["name"]
    label = verse_label(f.sentence.refs[0])
    body = (f"{people.name(f.user)} replied on their flag on {label} ({name}):\n\n{r.text}\n\n"
            f"{notify.site_url('/admin/', fragment='flags')}\n")
    for u in team:
        notify._send(u.username, f"A reply on the flag on {label}", body)


def tell(f, r):
    """Email the reviewer who flagged f what was said or done (r)."""
    name = layer_json(layer_of(f))["name"]
    what = {"reply": "replied to", "fix": "filed a fix request from", "declined": "declined",
            "resolved": "resolved", "fixed": "closed"}[r.kind]
    by = people.name(r.user) if r.user else "The admin"
    body = f"{by} {what} your flag on {verse_label(f.sentence.refs[0])} ({name}).\n\n"
    if f.note:
        body += f"You wrote: {f.note}\n\n"
    if r.text:
        body += f"{by}: {r.text}\n\n"
    if r.fix_issue:
        body += f"The fix request is #{r.fix_issue}.\n\n"
    body += f"{notify.workspace_url(layer_of(f))}\n"
    notify._send(f.user.username, f"Your flag on {verse_label(f.sentence.refs[0])}: {r.get_kind_display().lower()}",
                 body)
