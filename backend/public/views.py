"""Public API about the people and the history behind the text.

GET   /api/history/<record_id>   a sentence's history: when it was drafted,
                                  each change to its renderings and decisions,
                                  and each review step, with the reviewer named
                                  only where they agreed (PublicProfile)
GET   /api/people                 reviewers who agreed to be named, with what
                                  they approved, and readers thanked for checks
POST  /api/notes/vote             {record, key, language, helpful, voter}:
                                  "Was this note helpful?"
GET/PATCH /api/me/credit          {credit}: thank me by name for my checks
GET   /api/languages/votes        {"votes": {code: n}, "reviewers": {code: n},
                                  "mine": code or null (with ?voter=)}
POST  /api/languages/vote         {language, voter, review}: the next
                                  language, one per browser; review (signed
                                  in) offers to help review it
"""
import functools
import hashlib
import json
import re
from pathlib import Path

from django.db.models import Count
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from feedback.models import ReaderMessage
from owb import languages
from translation.models import RecordChange, ReviewEvent, Sentence, SentenceChange

from .models import LanguageVote, NoteVote, PublicProfile

RECORD_ID = re.compile(r"^[1-3A-Z]{3}\.\d{1,3}\.\d{1,3}\.s\d{1,2}$")
KEY = re.compile(r"^[a-z0-9-]{1,16}$")
PUBLIC_ACTIONS = (ReviewEvent.Action.MEANING_REVIEWED, ReviewEvent.Action.REVIEWED, ReviewEvent.Action.REVISED)
HISTORY_CHANGES = 40


def _reviewer(user, profiles):
    p = profiles.get(user.pk)
    if p and p.show_reviews and p.slug:
        return {"name": user.first_name or p.slug, "slug": p.slug}
    return None


@api_view(["GET"])
def history(request, record_id):
    """{"record", "status", "changes": [{"at", "language", "level", "kind",
    "before", "after"}], "decisions": [{"at", "language", "kind", "key",
    "choice"}], "reviews": [{"at", "action", "layer", "reviewer"}]}, newest
    first. A wording change is listed for the asked language (lang, default
    en) only; a meaning decision's change for every language."""
    if not RECORD_ID.match(record_id):
        raise NotFound("Not a sentence id")
    sentence = Sentence.objects.filter(record_id=record_id).first()
    if not sentence:
        raise NotFound("No such sentence")
    lang = request.query_params.get("lang", "en")
    if lang not in languages.CODES:
        raise ValidationError({"lang": "Not one of the site's languages."})
    changes = [{"at": c.created_at.isoformat(), "language": c.language, "level": c.level, "kind": c.kind,
                "before": c.before, "after": c.after}
               for c in SentenceChange.objects.filter(record_id=record_id, language=lang)
               .order_by("-created_at", "-id")[:HISTORY_CHANGES]]
    decisions = [{"at": c.created_at.isoformat(), "language": c.language or None, "kind": c.kind, "key": c.key,
                  "choice": (c.after or c.before or {}).get("choice", "")}
                 for c in RecordChange.objects.filter(record_id=record_id, language__in=("", lang))
                 .exclude(kind=RecordChange.Kind.DRAFTED).order_by("-created_at", "-id")[:HISTORY_CHANGES]]
    drafted = RecordChange.objects.filter(record_id=record_id, kind=RecordChange.Kind.DRAFTED, language=lang) \
        .order_by("created_at").values_list("created_at", flat=True).first()
    events = list(ReviewEvent.objects.filter(sentence=sentence, action__in=PUBLIC_ACTIONS)
                  .select_related("user").order_by("-created_at"))
    profiles = {p.user_id: p for p in PublicProfile.objects.filter(user__in={e.user_id for e in events})}
    reviews = [{"at": e.created_at.isoformat(), "action": e.action,
                "layer": e.language or sentence.source_edition.language,
                "reviewer": _reviewer(e.user, profiles)} for e in events]
    response = Response({"record": record_id, "status": sentence.status,
                         "drafted": drafted.isoformat() if drafted else None,
                         "changes": changes, "decisions": decisions, "reviews": reviews})
    response["Cache-Control"] = "public, max-age=300"
    return response


@api_view(["GET"])
def people(request):
    """{"reviewers": [{"name", "slug", "bio", "approved": {layer: n},
    "books": [book, ...]}], "checkers": [{"name", "checks"}]}."""
    reviewers = []
    for p in PublicProfile.objects.filter(show_reviews=True, slug__isnull=False).select_related("user"):
        events = ReviewEvent.objects.filter(user=p.user, action__in=PUBLIC_ACTIONS)
        approved = {}
        for row in events.values("language", "sentence__source_edition__language").annotate(n=Count("id")):
            layer = row["language"] or row["sentence__source_edition__language"]
            approved[layer] = approved.get(layer, 0) + row["n"]
        books = sorted(set(events.values_list("sentence__book", flat=True)))
        reviewers.append({"name": p.user.first_name or p.slug, "slug": p.slug, "bio": p.bio,
                          "approved": approved, "books": books})
    checks = ReaderMessage.objects.filter(kind=ReaderMessage.Kind.CHECK, user__public_profile__credit=True) \
        .exclude(user__first_name="").values("user_id", "user__first_name").annotate(n=Count("id"))
    checkers = [{"name": row["user__first_name"], "checks": row["n"]} for row in checks.order_by("-n", "user_id")[:500]]
    response = Response({"reviewers": sorted(reviewers, key=lambda r: -sum(r["approved"].values())),
                         "checkers": checkers})
    response["Cache-Control"] = "public, max-age=600"
    return response


class VoteThrottle(AnonRateThrottle):
    scope = "note_vote"
    rate = "60/hour"


@api_view(["POST"])
@parser_classes([JSONParser])
@throttle_classes([VoteThrottle])
def vote(request):
    data = request.data if isinstance(request.data, dict) else {}
    record, key = str(data.get("record", "")), str(data.get("key", ""))
    voter, language = str(data.get("voter", "")), str(data.get("language", ""))
    if not RECORD_ID.match(record) or not KEY.match(key):
        raise ValidationError({"detail": "Name a sentence and a note."})
    if language not in languages.CODES:
        raise ValidationError({"language": "Not one of the site's languages."})
    if not isinstance(data.get("helpful"), bool) or not 16 <= len(voter) <= 64:
        raise ValidationError({"detail": "Send helpful (true or false) and voter."})
    if not Sentence.objects.filter(record_id=record).exists():
        raise NotFound("No such sentence")
    hashed = hashlib.sha256(voter.encode("utf-8")).hexdigest()
    NoteVote.objects.update_or_create(record_id=record, key=key, voter=hashed,
                                      defaults={"helpful": data["helpful"], "language": language})
    return Response({"ok": True})


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser])
def credit(request):
    profile = PublicProfile.objects.filter(user=request.user).first()
    if request.method == "PATCH":
        value = request.data.get("credit") if isinstance(request.data, dict) else None
        if not isinstance(value, bool):
            raise ValidationError({"credit": "Send true or false."})
        profile = profile or PublicProfile(user=request.user)
        profile.credit = value
        profile.save()
    return Response({"credit": bool(profile and profile.credit)})


@functools.cache
def language_candidates():
    path = Path(__file__).resolve().parents[2] / "data" / "language_candidates.json"
    return {x["code"] for x in json.loads(path.read_text(encoding="utf-8"))["languages"]}


def _voter(data):
    voter = str(data.get("voter", ""))
    if not 16 <= len(voter) <= 64:
        raise ValidationError({"voter": "Send the browser's voter id."})
    return hashlib.sha256(voter.encode("utf-8")).hexdigest()


@api_view(["GET"])
def language_votes(request):
    votes = dict(LanguageVote.objects.values_list("language").annotate(n=Count("id")))
    reviewers = dict(LanguageVote.objects.filter(reviewer__isnull=False).values_list("language")
                     .annotate(n=Count("id")))
    mine = None
    if request.query_params.get("voter"):
        hashed = _voter(request.query_params)
        vote = LanguageVote.objects.filter(voter=hashed).first()
        mine = vote and {"language": vote.language, "review": bool(vote.reviewer_id)}
    return Response({"votes": votes, "reviewers": reviewers, "mine": mine})


class LanguageVoteThrottle(AnonRateThrottle):
    scope = "language_vote"
    rate = "20/hour"


@api_view(["POST"])
@parser_classes([JSONParser])
@throttle_classes([LanguageVoteThrottle])
def language_vote(request):
    data = request.data if isinstance(request.data, dict) else {}
    language = str(data.get("language", ""))
    if language not in language_candidates():
        raise ValidationError({"language": "Not one of the languages on the list."})
    hashed = _voter(data)
    review = data.get("review", False)
    if not isinstance(review, bool):
        raise ValidationError({"review": "Send true or false."})
    if review and not request.user.is_authenticated:
        raise ValidationError({"review": "Sign in to offer to review."})
    LanguageVote.objects.update_or_create(voter=hashed, defaults={
        "language": language, "reviewer": request.user if review else None})
    return Response({"ok": True})
