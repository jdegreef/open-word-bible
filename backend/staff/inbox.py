"""Reader suggestions and questions, for editors.

GET   /api/admin/inbox/?status=new&kind=&lang=&book=&assigned=&q=&offset=
                                    messages with counts by status, the
                                    editors they can be assigned to and the
                                    saved replies; new messages oldest
                                    waiting first, the rest newest first.
                                    assigned is me, none or a user id; q
                                    finds words across every message
                                    (search_messages), and the counts are
                                    then of the messages it finds;
                                    languages and books list those with
                                    messages in the tab
PATCH /api/admin/inbox/      {ids, status, assigned_to}
                                    the same status or assignee for several
                                    messages at once (at most BULK), all or
                                    none; a reply is never sent in bulk
PATCH /api/admin/inbox/<id>/  {status, reply, note, assigned_to}
                                    answer (the reply is emailed to the reader),
                                    mark done or declined, keep a note, or
                                    assign it ("me", an editor's id or email,
                                    or null for nobody)

A reply is sent once: a message that has been answered keeps its reply.
"""
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Substr
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts import controls
from accounts.auth import site_url
from feedback.models import ReaderMessage
from owb import languages, refs

from .models import record
from . import people
from .permissions import AREAS, admin_view

log = logging.getLogger(__name__)
S = ReaderMessage.Status
PAGE = 50
WAITING_DAYS = 3   # a new message older than this needs attention

REPLY = ("Re: your {kind} about {verse}",
         "You wrote to Open Word Bible about {verse}:\n\n{quoted}\n\n"
         "{name} replied:\n\n{reply}\n\n"
         "Read the passage: {url}\n\n"
         "This is a reply to the message you sent from the site; we won't email you otherwise.")


def verse_label(verse):
    try:
        ref = refs.parse(verse)
    except Exception:
        return verse
    return f"{refs.BOOK_NAMES.get(ref.book, ref.book)} {ref.chapter}:{ref.verse}"


def verse_url(verse, lang):
    try:
        ref = refs.parse(verse)
    except Exception:
        return site_url("/", lang)
    return site_url(f"/{ref.book.lower()}/{ref.chapter}/", lang, fragment=f"v{ref.verse}")


# Saved replies an editor can start from: {name} is the reader's name,
# {verse} the verse and {url} its page.
SAVED_REPLIES = [
    ("thanks", "Thanks", "Hello {name},\n\nThank you for writing about {verse}. We read every message, "
     "and yours goes to the editors working on this passage."),
    ("considering", "Under consideration", "Hello {name},\n\nThank you for your suggestion. We're "
     "looking at {verse} again with it in mind, and if it leads to a change we'll let you know."),
    ("fixed", "Fixed", "Hello {name},\n\nThank you for writing. Your message led us to change the "
     "wording of {verse}, and the change is now on the site: {url}"),
    ("declined", "Declined, with reason", "Hello {name},\n\nThank you for writing about {verse}. "
     "We've kept the wording as it is, because "),
    ("answered", "Question answered", "Hello {name},\n\nThank you for your question about {verse}. "),
]


def saved_replies(m):
    values = {"name": m.user.first_name or "there", "verse": verse_label(m.verse),
              "url": verse_url(m.verse, m.language)}
    return [{"key": key, "label": label, "text": text.format(**values)} for key, label, text in SAVED_REPLIES]


def inbox_team():
    """The accounts that may be assigned a message: those with the inbox
    area."""
    return (get_user_model().objects.filter(roles__kind__in=AREAS["inbox"]).distinct()
            .order_by("username"))


def person(user):
    return people.person(user)


def fix_state(number, kept=None):
    """Where a fix request stands, from the work list kept (never asking
    GitHub): {number, state: "open" | "in_review" | "merged" | "declined",
    url, pr}, or {number} when the list doesn't have it."""
    from .work import kept_items   # work imports this module
    item = next((w for w in (kept if kept is not None else kept_items()) if w["number"] == number), None)
    if item is None:
        return {"number": number}
    merged = [p for p in item["prs"] if p["state"] == "merged"]
    open_prs = [p for p in item["prs"] if p["state"] == "open"]
    state = ("merged" if merged else "declined" if item["state"] == "closed"
             else "in_review" if open_prs else "open")
    pr = (merged or open_prs or [None])[0]
    return {"number": number, "state": state, "url": item["url"], "pr": pr["url"] if pr else None}


def message_json(m, kept=None):
    age = timezone.now() - (m.returned_at or m.created_at)   # back after a declined fix: waiting since then
    return {"id": m.id, "kind": m.kind, "verse": m.verse, "verse_label": verse_label(m.verse),
            "language": m.language, "level": m.level, "text": m.text, "status": m.status,
            "reply": m.reply, "replied_by": people.name(m.replied_by) if m.replied_by else "",
            "replied_at": m.replied_at, "note": m.note, "created_at": m.created_at,
            "fixed_at": m.fixed_at, "fix_url": m.fix_url,
            "fix": fix_state(m.fix_issue, kept) if m.fix_issue else None, "follow_up": m.follow_up,
            "from": {"id": m.user_id, "name": m.user.first_name, "email": m.user.username},
            "url": verse_url(m.verse, m.language),
            "assigned_to": person(m.assigned_to), "assigned_at": m.assigned_at,
            "age_days": age.days,
            "waiting": m.status == S.NEW and age > timedelta(days=WAITING_DAYS),
            "replies": [] if m.reply else saved_replies(m)}


def search_messages(messages, q):
    """The messages q finds, in every status: each word of q in the text,
    the verse id, the sender's address or name, the reply or the editors'
    note, any case; or, if q is a reference ("John 3:16", "JHN.3.16"), the
    messages on that verse as well."""
    found = Q()
    for word in q.split()[:10]:
        found &= (Q(text__icontains=word) | Q(verse__icontains=word) | Q(user__username__icontains=word)
                  | Q(user__first_name__icontains=word) | Q(reply__icontains=word) | Q(note__icontains=word))
    if re.search(r"\d", q):
        from .verses import verse_id   # verses imports this module
        try:
            vid = verse_id(q)
        except Exception:
            vid = None
        if vid:
            found |= Q(verse=vid)
    return messages.filter(found)


# How many messages one bulk change may touch.
BULK = 100


@admin_view("inbox", methods=("GET", "PATCH"))
def inbox(request):
    if request.method == "PATCH":
        return _bulk(request)
    params = request.query_params
    messages = ReaderMessage.objects.select_related("user", "replied_by", "assigned_to")
    q = " ".join(params.get("q", "").split())[:200]
    if q:
        messages = search_messages(messages, q)
    counts = dict(messages.order_by().values("status").annotate(n=Count("id")).values_list("status", "n"))
    state = params.get("status", "new")
    if state in S.values:
        messages = messages.filter(status=state)
    # What the filters can offer, from the messages in this tab.
    in_tab = messages.order_by()
    by_lang = dict(in_tab.values("language").annotate(n=Count("id")).values_list("language", "n"))
    by_book = dict(in_tab.annotate(book=Substr("verse", 1, 3)).values("book").annotate(n=Count("id"))
                   .values_list("book", "n"))
    if params.get("kind") in ReaderMessage.Kind.values:
        messages = messages.filter(kind=params["kind"])
    if params.get("lang"):
        messages = messages.filter(language=params["lang"])
    if params.get("book"):
        messages = messages.filter(verse__startswith=params["book"].upper() + ".")
    assigned = params.get("assigned", "")
    if assigned == "me":
        messages = messages.filter(assigned_to=request.user)
    elif assigned == "none":
        messages = messages.filter(assigned_to__isnull=True)
    elif assigned.isdigit():
        messages = messages.filter(assigned_to_id=int(assigned))
    if state == S.NEW:
        messages = messages.order_by("created_at")
    try:
        offset = max(int(params.get("offset", 0)), 0)
    except ValueError:
        offset = 0
    total = messages.count()
    from .work import kept_items
    kept = kept_items()
    return Response({"messages": [message_json(m, kept) for m in messages[offset:offset + PAGE]],
                     "total": total, "offset": offset, "page": PAGE,
                     "counts": {s: counts.get(s, 0) for s in S.values},
                     "languages": [{"code": c, "name": lang["name"], "count": by_lang[c]}
                                   for c, lang in languages.READING.items() if by_lang.get(c)],
                     "books": [{"code": c, "name": refs.BOOK_NAMES.get(c, c), "count": by_book[c]}
                               for c in refs.BOOK_CODES if by_book.get(c)],
                     "team": [person(u) for u in inbox_team()]})


@admin_view("inbox", methods=("PATCH",))
def message(request, message_id):
    data = request.data if isinstance(request.data, dict) else {}
    reply = str(data.get("reply", "") or "").strip()
    new_status = data.get("status")
    # Everything is checked before anything is done: a reply is emailed only
    # when the whole change will be saved.
    if len(reply) > 4000:
        raise ValidationError({"reply": "Keep the reply under 4,000 characters."})
    # Awaiting a fix is set by filing one (staff/fixes.py), never by hand.
    if new_status == S.FIXING:
        raise ValidationError({"status": "A message awaits a fix once one is filed from it.", "code": "invalid"})
    if new_status and new_status not in S.values:
        raise ValidationError({"status": "Choose new, done or declined (answering takes a reply)."})
    assign = "assigned_to" in data
    assignee = _assignee(data["assigned_to"], request.user) if assign else None
    with transaction.atomic():
        # Locked until saved, so two editors replying at once can't both
        # email the reader: the second waits, then finds it answered.
        m = (ReaderMessage.objects.select_for_update(of=("self",))
             .select_related("user", "replied_by", "assigned_to").filter(id=message_id).first())
        if m is None:
            return Response({"detail": "No such message.", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)
        if reply and m.reply:
            raise ValidationError({"reply": "This message has already been answered.", "code": "answered"})
        if new_status == S.ANSWERED and not (m.reply or reply):
            raise ValidationError({"status": "Choose new, done or declined (answering takes a reply)."})
        if "note" in data:
            m.note = str(data["note"] or "")[:4000]
        if assign:
            _assign(m, assignee, request.user)
        if reply:
            if not _send_reply(m, reply, request.user):
                transaction.set_rollback(True)
                return Response({"detail": "The reply could not be emailed; nothing was saved.",
                                 "code": "email_unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            m.reply, m.replied_by, m.replied_at, m.status = reply, request.user, timezone.now(), S.ANSWERED
            record(request.user, "message.reply", f"{m.get_kind_display()} on {m.verse}", message=m.id)
        if new_status:
            if new_status != m.status:
                record(request.user, f"message.{new_status}", f"{m.get_kind_display()} on {m.verse}",
                       message=m.id)
            m.status = new_status
        m.save()
    return Response(message_json(m))


def _bulk(request):
    """Mark several messages done, declined or new, or assign them, in one
    transaction: every message must exist and the change must be valid,
    or nothing is changed. Each change is logged as one message's is."""
    data = request.data if isinstance(request.data, dict) else {}
    ids = data.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        raise ValidationError({"ids": "Send the messages' ids, as a list of numbers.", "code": "invalid"})
    if len(ids) > BULK:
        raise ValidationError({"ids": f"Change at most {BULK} messages at once.", "code": "too_many"})
    if "reply" in data:
        raise ValidationError({"reply": "A reply is written to one reader at a time.", "code": "invalid"})
    new_status = data.get("status")
    if new_status is not None and new_status not in (S.NEW, S.DONE, S.DECLINED):
        raise ValidationError({"status": "Choose new, done or declined.", "code": "invalid"})
    assign = "assigned_to" in data
    if new_status is None and not assign:
        raise ValidationError({"detail": "Say what to change: a status or who it is assigned to.", "code": "invalid"})
    assignee = _assignee(data["assigned_to"], request.user) if assign else None
    with transaction.atomic():
        found = {m.id: m for m in ReaderMessage.objects.select_for_update(of=("self",))
                 .select_related("user", "assigned_to").filter(id__in=ids)}
        missing = sorted(set(ids) - set(found))
        if missing:
            raise ValidationError({"ids": f"No message {missing[0]}.", "code": "not_found"})
        for m in found.values():
            if assign:
                _assign(m, assignee, request.user)
            if new_status and new_status != m.status:
                record(request.user, f"message.{new_status}", f"{m.get_kind_display()} on {m.verse}", message=m.id)
                m.status = new_status
            m.save()
    return Response({"messages": [message_json(found[i]) for i in dict.fromkeys(ids)]})


def _assignee(who, editor):
    """The account who names: "me", an editor's id or email, or nobody (None
    for null or ""). Only accounts with the inbox area may be assigned."""
    if who in (None, ""):
        return None
    team = inbox_team()
    if who == "me":
        user = team.filter(id=editor.id).first()
    elif isinstance(who, int) or str(who).isdigit():
        user = team.filter(id=int(who)).first()
    else:
        user = team.filter(username__iexact=str(who).strip()).first()
    if user is None:
        raise ValidationError({"assigned_to": "Assign it to someone who can open the reader inbox."})
    return user


def _assign(m, user, editor):
    """Assign m to user (None for nobody), noted in the activity log."""
    if user == m.assigned_to:
        return
    m.assigned_to, m.assigned_at = user, timezone.now() if user else None
    record(editor, "message.assign" if user else "message.unassign", f"{m.get_kind_display()} on {m.verse}",
           message=m.id, to=user.username if user else "")


def _send_reply(m, reply, editor):
    """Email the reply; True if it went, or if the reader turned these
    emails off (they read it on their account page)."""
    if not controls.wants(m.user, "replies"):
        return True
    subject, body = REPLY
    label = verse_label(m.verse)
    quoted = "\n".join("> " + line for line in m.text.splitlines())
    try:
        send_mail(subject=subject.format(kind=m.get_kind_display().lower(), verse=label),
                  message=body.format(verse=label, quoted=quoted, reply=reply,
                                      name=editor.first_name or "An Open Word Bible editor",
                                      url=verse_url(m.verse, m.language)),
                  from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[m.user.username])
    except Exception:
        log.exception("reply email failed")
        return False
    return True
