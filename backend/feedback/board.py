"""The public review board (the site's /review/ page): in each review
layer, how much of each book a named reviewer has approved and whether a
reviewer is already on it, so a reader who knows Greek, Hebrew or a reading
language can offer to adopt a book.

GET /api/review-board   {"layers": {layer: {BOOK: {"sentences": n,
                         "approved": n, "taken": bool}}}, "counted_at"}

A layer is grc or hbo (the meaning, checked against the original) or a
reading language (the wording). "taken" is whether an open review
assignment covers some of the book in the layer (staff/assignments.py); it
never says who. Offers come in as reader messages of kind "offer"
(feedback/views.py), for an editor to assign. Counted at most every ten
minutes.
"""
from django.core.cache import cache
from django.db.models import Count
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from owb import languages
from staff.models import ReviewAssignment
from staff.review import _in_layer, _scope

CACHE_KEY = "feedback.board"
CACHE_SECONDS = 600


def counts():
    taken = set(ReviewAssignment.objects.filter(closed_at__isnull=True).values_list("layer", "book"))
    layers = {}
    for layer in (*languages.ORIGINAL, *languages.READING):
        books = {}
        rows = _in_layer(_scope(layer), layer).order_by().values("book", "st").annotate(n=Count("id"))
        for row in rows:
            b = books.setdefault(row["book"], {"sentences": 0, "approved": 0, "taken": (layer, row["book"]) in taken})
            b["sentences"] += row["n"]
            if row["st"] == "approved":
                b["approved"] += row["n"]
        if books:
            layers[layer] = books
    return {"layers": layers, "counted_at": timezone.now().isoformat()}


@api_view(["GET"])
def board(request):
    out = cache.get(CACHE_KEY)
    if out is None:
        out = counts()
        cache.set(CACHE_KEY, out, CACHE_SECONDS)
    return Response(out)
