"""Ask the reasoning: a reader's question about a chapter, answered only
from that chapter's decision records.

POST /api/ask  {book, chapter, question}   (signed in)
  -> {answer, cites: [{sentence, decision}], model}

The chapter's sentences (English, Balanced) and their decisions, meaning
and English rendering, go to Claude as the only source; the answer cites
the decisions it rests on, and the reader site links them. The answer is
labelled as AI-written where it is shown.

Off unless ANTHROPIC_API_KEY is set (503 not_enabled). A reader may ask
OWB_ASK_PER_DAY questions a day and the whole site OWB_ASK_SITE_PER_DAY,
counted in the cache.
"""
import re

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from owb import refs

from .models import Decision, Rendering, Sentence

MODEL = "claude-opus-5-5"
MAX_QUESTION = 500
MAX_ANSWER_TOKENS = 4000
DAY = 60 * 60 * 26  # a day's counts outlive the day, whatever the clock

SYSTEM = (
    "You answer readers' questions about one chapter of the Open Word Bible, a translation from Hebrew "
    "and Greek that records the reasoning behind every sentence.\n\n"
    "Your only source is the chapter record below: its sentences, each with an id, and the decisions made "
    "in translating them, each with a sentence id and a decision key. Answer from those records alone. Do "
    "not add facts, interpretations or scholarship that the records do not state, and do not quote other "
    "Bible translations.\n\n"
    "When the records answer the question, give the answer in a few plain sentences and cite each "
    "decision you rely on as [sentence-id key], for example [JHN.3.3.s1 m1]. When they do not, say that "
    "the records for this chapter don't address it, and name the closest decision if there is one. If the "
    "question is not about this chapter's translation, say briefly that you can only answer about how "
    "this chapter was translated.\n\n"
    "Write for a general reader. No headings or lists unless the question asks for steps. Keep it under "
    "200 words."
)

CITE = re.compile(r"\[([1-3]?[A-Z]{2,3}\.\d+\.\d+\.s\d+) ([a-z0-9-]+)\]")


def _chapter(book, chapter):
    """The chapter record as text, and the (sentence, key) pairs in it."""
    sentences = list(Sentence.objects.filter(book=book, chapter=chapter).order_by("verse", "number"))
    if not sentences:
        return "", set()
    ids = [s.id for s in sentences]
    text = {r.sentence_id: r.text for r in Rendering.objects.filter(
        sentence_id__in=ids, language="en", level=Rendering.Level.BALANCED)}
    decisions = {}
    for d in Decision.objects.filter(sentence_id__in=ids).filter(language__in=("", "en")):
        decisions.setdefault(d.sentence_id, []).append(d)
    lines, keys = [], set()
    for s in sentences:
        lines.append(f"Sentence {s.record_id}: {text.get(s.id, s.literal_gloss)}")
        for d in sorted(decisions.get(s.id, []), key=lambda d: d.order):
            keys.add((s.record_id, d.key))
            alts = f" Alternatives: {'; '.join(d.alternatives)}." if d.alternatives else ""
            unsure = " (uncertain)" if d.uncertain else ""
            lines.append(f"  Decision [{s.record_id} {d.key}] ({d.layer}{unsure}): chose {d.choice}.{alts} "
                         f"Reason: {d.reason}")
    return "\n".join(lines), keys


def _count(key, limit):
    """Adds one to a day's count; whether it was under limit."""
    cache.add(key, 0, DAY)
    try:
        return cache.incr(key) <= limit
    except ValueError:  # expired between add and incr
        cache.set(key, 1, DAY)
        return True


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=60.0, max_retries=1)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser])
def ask(request):
    if not settings.ANTHROPIC_API_KEY:
        return Response({"detail": "Asking is not switched on.", "code": "not_enabled"},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)
    data = request.data if isinstance(request.data, dict) else {}
    book = str(data.get("book", "")).upper()
    try:
        chapter = int(data.get("chapter"))
    except (TypeError, ValueError):
        chapter = 0
    if book not in refs.BOOK_NAMES or chapter < 1:
        raise ValidationError({"chapter": "Not a chapter.", "code": "invalid_chapter"})
    question = " ".join(str(data.get("question", "") or "").split())
    if not question:
        raise ValidationError({"question": "Write your question.", "code": "empty"})
    if len(question) > MAX_QUESTION:
        raise ValidationError({"question": f"Keep it under {MAX_QUESTION} characters.", "code": "too_long"})
    record, keys = _chapter(book, chapter)
    if not record:
        raise ValidationError({"chapter": "Not a chapter.", "code": "invalid_chapter"})
    day = timezone.now().date().isoformat()
    if not _count(f"ask.user.{request.user.id}.{day}", settings.OWB_ASK_PER_DAY):
        return Response({"detail": "You have asked all the questions you can today.", "code": "rate_limited"},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    if not _count(f"ask.site.{day}", settings.OWB_ASK_SITE_PER_DAY):
        return Response({"detail": "Asking is busy today. Try again tomorrow.", "code": "busy"},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    import anthropic
    try:
        response = _client().beta.messages.create(
            model=MODEL,
            max_tokens=MAX_ANSWER_TOKENS,
            output_config={"effort": "low"},
            # A declined request is run again on a fallback model chosen by
            # the kind of refusal, inside the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            # The chapter record is the same for every question on it.
            system=[{"type": "text", "text": SYSTEM},
                    {"type": "text", "text": f"Chapter record for {refs.BOOK_NAMES[book]} {chapter}:\n\n{record}",
                     "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": question}],
        )
    except anthropic.RateLimitError:
        return Response({"detail": "Asking is busy. Try again in a minute.", "code": "busy"},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    except (anthropic.APIStatusError, anthropic.APIConnectionError):
        return Response({"detail": "The answer could not be written. Try again later.", "code": "unavailable"},
                        status=status.HTTP_502_BAD_GATEWAY)
    if response.stop_reason == "refusal":
        return Response({"detail": "This question can't be answered here.", "code": "declined"},
                        status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    answer = "".join(b.text for b in response.content if b.type == "text").strip()
    cites, seen = [], set()
    for sentence, key in CITE.findall(answer):
        if (sentence, key) in keys and (sentence, key) not in seen:
            seen.add((sentence, key))
            cites.append({"sentence": sentence, "decision": key})
    return Response({"answer": answer, "cites": cites, "model": response.model})
