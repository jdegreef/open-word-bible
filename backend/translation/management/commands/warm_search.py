"""Ask search's common questions ahead of the readers, so theirs are answered
from the cache (translation/search.py kept_search).

    python manage.py warm_search [--budget SECONDS] [--deadline EPOCH]

A first search is worked out by a small database, and the words most people
look for are the slowest: they match the most entries. The owb-import job
(backend/import_job.sh) runs this after each import. For every site language
it asks the examples on its search page, its topics (data/topics.json) and
the words its entries use most; a question already kept costs one cache
read, so a run after nothing changed takes seconds. Each language's first
question comes before any language's second, so a run cut short has served
them all.
"""
import itertools
import json
import re
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection

from translation import search
from translation.models import SearchLanguage, SearchWord

# How many topics and frequent words are asked in English, and in each other language.
ENGLISH = (200, 150)
OTHERS = (40, 40)
# An article before a topic's name ("la paz"), which people searching leave out.
ARTICLE = re.compile(r"^(?:(?:the|el|la|los|las|le|les|o|a|os|as|die|der|das|de|het)\s+|l['’])", re.IGNORECASE)


def frequent_words(lang, limit):
    """The words lang's own entries use most, without the stop words."""
    if not limit:
        return []
    with connection.cursor() as cursor:
        cursor.execute(f"""SELECT word FROM (
              SELECT word, count FROM {SearchWord._meta.db_table}
              WHERE language = %s ORDER BY count DESC, word LIMIT %s) w
            WHERE numnode(plainto_tsquery(%s::regconfig, word)) > 0
            ORDER BY count DESC, word LIMIT %s""", [lang, limit * 5, search.config(lang), limit])
        return [word for word, in cursor.fetchall()]


def questions(lang):
    """What to ask in lang, most likely first."""
    topics, words = ENGLISH if lang == "en" else OTHERS
    catalog = settings.REPO_ROOT / "i18n" / f"{lang}.json"
    examples = json.loads(catalog.read_text("utf-8")).get("search.examples", []) if catalog.exists() else []
    names = [t["names"][lang] for t in json.loads(
        (settings.REPO_ROOT / "data" / "topics.json").read_text("utf-8"))["topics"] if lang in t["names"]]
    names = [ARTICLE.sub("", name) for name in names[:topics]]
    mixed = [q for pair in itertools.zip_longest(names, frequent_words(lang, words)) for q in pair if q]
    return list(dict.fromkeys([*examples, *mixed]))


class Command(BaseCommand):
    help = "Work out the answers to common searches before readers ask them."

    def add_arguments(self, parser):
        parser.add_argument("--budget", type=float, default=0, help="Ask nothing after this many seconds")
        parser.add_argument("--deadline", type=float, default=0,
                            help="Ask nothing after this time (seconds since the epoch)")

    def handle(self, *args, budget, deadline, **options):
        started = time.time()
        until = min([t for t in (budget and started + budget, deadline) if t], default=float("inf"))
        codes = [c for c in SearchLanguage.objects.values_list("code", flat=True) if c != search.SHARED]
        codes.sort(key=lambda c: (c != "en", c))
        lists = [[(lang, q) for q in questions(lang)] for lang in codes]
        asked, failed, total = 0, 0, sum(map(len, lists))
        for lang, q in (pair for turn in itertools.zip_longest(*lists) for pair in turn if pair):
            if time.time() > until:
                break
            try:
                search.kept_search(lang, q)   # as the search page asks it (views.search's defaults)
            except Exception as e:   # noqa: BLE001 -- one question must not stop the rest
                failed += 1
                self.stderr.write(f"warm_search {lang} {q!r}: {type(e).__name__}: {e}")
            asked += 1
        self.stdout.write(f"Common searches: {asked} of {total} ready in {time.time() - started:.0f} s"
                          + (f"; {failed} failed" if failed else "") + ".")
