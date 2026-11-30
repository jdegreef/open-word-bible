"""How often each chapter is read, from Cloudflare Web Analytics, for the
review queue's "most read first" order (staff/review.py queue, order=reads).

fetch() asks Cloudflare's GraphQL Analytics API for page loads by path over
the last DAYS days (rumPageloadEventsAdaptiveGroups, the site's Web Analytics
site tag), counts them by chapter, every language and verse page of a
chapter together, and replaces ChapterReads. It needs CF_API_TOKEN (a token
with Account Analytics: Read), CF_ACCOUNT_ID and CF_ANALYTICS_SITE_TAG;
without them it does nothing.
"""
import json
import os
import re
import urllib.request
from datetime import UTC, datetime, timedelta

from django.db import transaction

from owb import refs

from .models import ChapterReads

DAYS = 30
ENDPOINT = "https://api.cloudflare.com/client/v4/graphql"
# /jhn/3/, /es/jhn/3/, /jhn/3/16/, /jhn/3/readable/, /jhn/3/interlinear/
PATH = re.compile(r"^/(?:[a-z]{2,3}/)?([0-9a-z]{3})/(\d{1,3})/")
QUERY = """query ($account: String!, $site: String!, $since: Time!, $until: Time!) {
  viewer { accounts(filter: {accountTag: $account}) {
    rumPageloadEventsAdaptiveGroups(limit: 5000, orderBy: [count_DESC],
      filter: {siteTag: $site, datetime_geq: $since, datetime_lt: $until}) {
      count dimensions { requestPath }
    }
  } }
}"""


def chapter_counts(rows):
    """{(book, chapter): views} from [(path, count)]."""
    out = {}
    for path, count in rows:
        m = PATH.match(path or "")
        if not m or m[1].upper() not in refs.BOOK_CODES:
            continue
        key = (m[1].upper(), int(m[2]))
        out[key] = out.get(key, 0) + int(count)
    return out


def configured():
    return all(os.environ.get(k) for k in ("CF_API_TOKEN", "CF_ACCOUNT_ID", "CF_ANALYTICS_SITE_TAG"))


def query(now=None):
    """[(path, count)] for the last DAYS days, from Cloudflare."""
    now = now or datetime.now(UTC)
    body = json.dumps({"query": QUERY, "variables": {
        "account": os.environ["CF_ACCOUNT_ID"], "site": os.environ["CF_ANALYTICS_SITE_TAG"],
        "since": (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "until": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        "Authorization": f"Bearer {os.environ['CF_API_TOKEN']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as answer:
        data = json.loads(answer.read().decode("utf-8"))
    if data.get("errors"):
        raise RuntimeError(f"Cloudflare: {data['errors']}")
    accounts = data["data"]["viewer"]["accounts"]
    groups = accounts[0]["rumPageloadEventsAdaptiveGroups"] if accounts else []
    return [(g["dimensions"]["requestPath"], g["count"]) for g in groups]


@transaction.atomic
def save(counts):
    ChapterReads.objects.all().delete()
    ChapterReads.objects.bulk_create(ChapterReads(book=b, chapter=c, views=n) for (b, c), n in counts.items())


def fetch():
    """Replace the counts from Cloudflare; the number of chapters counted,
    or None when it is not configured."""
    if not configured():
        return None
    counts = chapter_counts(query())
    save(counts)
    return len(counts)
