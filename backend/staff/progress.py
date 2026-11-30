"""The admin's progress pages: numbers about the translation, from the
database (which import_content keeps in step with content/ on main).

GET /api/admin/overview/        the dashboard: totals, what needs attention,
                                recent activity, and when the totals were
                                counted (?fresh=1 counts again)
GET /api/admin/coverage/        every book: chapters and sentences drafted,
                                and sentences in each language
GET /api/admin/languages/       each reading language's progress and team
GET /api/admin/books/<BOOK>/    one book, chapter by chapter
GET /api/admin/health/          the last imports, the loaded texts, CI on main and
                                what the super admins are alerted to (staff/alerts.py)
GET /api/admin/engagement/      what signed-in readers keep: totals only

A sentence counts as drafted in a language when it has any rendering in it;
statuses are a sentence's, shared by its languages. Nothing here names a
reader.
"""
import json
import logging
import threading
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connections
from django.db.models import CharField, Count, F, Func, Max, Q, Value
from django.db.models.functions import TruncWeek
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from accounts.models import ApiToken, Mark, ReadingPlace, Role
from feedback.models import ReaderMessage
from owb import languages, refs
from texts.models import Edition
from translation import counts
from translation.models import (ContentFile, Decision, ImportRun, Rendering, ReviewEvent, ReviewState,
                                Sentence)

from . import assignments, inbox, kept
from .models import AdminAction
from .permissions import admin_view
from .review import open_flag_count

log = logging.getLogger(__name__)

_BOOKS = json.loads((settings.REPO_ROOT / "data" / "books.json").read_text(encoding="utf-8"))["books"]
CHAPTERS = {code: _BOOKS[code]["chapters"] for code in refs.BOOK_CODES}
LANGS = languages.CODES
OT = set(refs.OT_CODES)
# The review layers for the meaning, shared by every language.
MEANING_LAYERS = ("grc", "hbo")
SUMMARY_SHAPE = 3


def book_name(code):
    return _BOOKS[code]["en"]


def _languages():
    return [{"code": code, "name": lang["name"], "native": lang["native"]}
            for code, lang in languages.READING.items()]


def _stamps():
    """(content, review): strings that change when a sentence is added or
    saved again (import_content saves a sentence, bumping its updated_at,
    whenever its renderings change), when the drafted counts change
    (import_content, `manage.py recount_drafted`), and when a review is
    made. Cache keys for what is counted from them."""
    content = counts.content_stamp()
    return content, f"{content}.{ReviewEvent.objects.aggregate(i=Max('id'))['i'] or 0}"


def counted(name, count):
    """count()'s answer, kept under the content stamp in one key per name
    (a new one overwrites the old, so the cache doesn't fill with stamps).
    For counts over the decisions or renderings that change only with an
    import."""
    stamp = _stamps()[0]
    key = f"staff.counted.{name}"
    kept = cache.get(key)
    if kept and kept.get("stamp") == stamp:
        return kept["value"]
    value = count()
    cache.set(key, {"stamp": stamp, "value": value}, 7 * 86400)
    return value


def uncertain_by_language():
    """{language ("" for meaning): uncertain decisions}."""
    return counted("uncertain", lambda: dict(Decision.objects.filter(uncertain=True).values("language")
                                              .annotate(n=Count("id")).values_list("language", "n")))


def _by_book():
    """{book: {"sentences", "chapters", "statuses": {status: n}, "langs": {lang: n}}}
    for every book with a sentence. Drafted counts come from DraftedCount,
    which import_content keeps, so nothing here reads the renderings; the
    rest is two small queries over the sentences."""
    out = {}
    for row in Sentence.objects.values("book").annotate(n=Count("id"), chapters=Count("chapter", distinct=True)):
        out[row["book"]] = {"sentences": row["n"], "chapters": row["chapters"], "statuses": {}, "langs": {}}
    for row in Sentence.objects.values("book", "status").annotate(n=Count("id")):
        out[row["book"]]["statuses"][row["status"]] = row["n"]
    for book, langs in counts.by_book().items():
        if book in out:
            out[book]["langs"] = langs
    return out


def _state(book, rendered, sentences, chapters_drafted):
    """A book in one language: "none", "partial" (some of it) or "drafted"
    (every chapter, every sentence)."""
    if not rendered:
        return "none"
    if rendered >= sentences and chapters_drafted >= CHAPTERS[book]:
        return "drafted"
    return "partial"


def _coverage():
    data = _by_book()
    books = []
    for code in refs.BOOK_CODES:
        row = data.get(code, {"sentences": 0, "chapters": 0, "statuses": {}, "langs": {}})
        books.append({
            "code": code, "name": book_name(code), "testament": "ot" if code in OT else "nt",
            "chapters": CHAPTERS[code], "chapters_drafted": row["chapters"],
            "sentences": row["sentences"], "statuses": row["statuses"],
            "languages": {lang: {"sentences": row["langs"].get(lang, 0),
                                 "state": _state(code, row["langs"].get(lang, 0), row["sentences"],
                                                 row["chapters"])}
                          for lang in LANGS},
        })
    return books


@admin_view("overview")
def coverage(request):
    return Response({"languages": _languages(), "statuses": dict(Sentence._meta.get_field("status").choices),
                     "books": _coverage()})


def _language_rows(books):
    reviewers = dict(Role.objects.filter(kind=Role.Kind.LANGUAGE_REVIEWER).values("language")
                     .annotate(n=Count("id")).values_list("language", "n"))
    uncertain = uncertain_by_language()
    waiting = dict(ReaderMessage.objects.filter(status=ReaderMessage.Status.NEW).values("language")
                   .annotate(n=Count("id")).values_list("language", "n"))
    total = sum(b["sentences"] for b in books)
    rows = []
    for lang in _languages():
        code = lang["code"]
        states = [b["languages"][code]["state"] for b in books]
        brief = settings.REPO_ROOT / "docs" / f"{lang['name'].lower()}-style.md"
        rows.append({
            **lang,
            "sentences": sum(b["languages"][code]["sentences"] for b in books),
            "of": total,
            "books_drafted": states.count("drafted"), "books_partial": states.count("partial"),
            "nt_drafted": sum(1 for b in books
                              if b["testament"] == "nt" and b["languages"][code]["state"] == "drafted"),
            "uncertain": uncertain.get(code, 0),
            "reviewers": reviewers.get(code, 0),
            "messages": waiting.get(code, 0),
            "style_brief": f"docs/{brief.name}" if brief.is_file() else "",
        })
    return rows


@admin_view("overview")
def language_list(request):
    return Response({"languages": _language_rows(_coverage()),
                     "meaning_uncertain": uncertain_by_language().get("", 0)})


@admin_view("overview")
def book(request, code):
    code = code.upper()
    if code not in CHAPTERS:
        raise NotFound(f"Unknown book {code!r}")
    chapters, files, uncertain = counted(f"book.{code}", lambda: _book_counts(code))
    messages = (ReaderMessage.objects.filter(verse__startswith=f"{code}.")
                .exclude(status__in=[ReaderMessage.Status.DONE, ReaderMessage.Status.DECLINED]).count())
    return Response({
        "code": code, "name": book_name(code), "testament": "ot" if code in OT else "nt",
        "languages": _languages(), "chapters": list(chapters.values()), "files": files,
        "uncertain": uncertain,
        "open_messages": messages,
        "updated": Sentence.objects.filter(book=code).aggregate(t=Max("updated_at"))["t"],
    })


def _book_counts(code):
    """(chapters, files, uncertain by layer) for one book, kept by counted()."""
    chapters = {n: {"chapter": n, "sentences": 0, "languages": {lang: 0 for lang in LANGS}, "statuses": {}}
                for n in range(1, CHAPTERS[code] + 1)}
    for row in Sentence.objects.filter(book=code).values("chapter").annotate(n=Count("id")):
        chapters[row["chapter"]]["sentences"] = row["n"]
    for row in Sentence.objects.filter(book=code).values("chapter", "status").annotate(n=Count("id")):
        chapters[row["chapter"]]["statuses"][row["status"]] = row["n"]
    for row in (Rendering.objects.filter(sentence__book=code).values("sentence__chapter", "language")
                .annotate(n=Count("sentence", distinct=True))):
        chapters[row["sentence__chapter"]]["languages"][row["language"]] = row["n"]
    files = sorted(ContentFile.objects.filter(path__startswith=f"content/{code}/").values_list("path", flat=True))
    uncertain = {row["language"] or "meaning": row["n"] for row in (
        Decision.objects.filter(sentence__book=code, uncertain=True).values("language").annotate(n=Count("id")))}
    return chapters, files, uncertain


def _ci_status():
    """CI's checks on main's latest commit, from GitHub, or None when
    GitHub can't be reached. Kept five minutes, then read again in the
    background while the kept copy is shown (staff/kept.py)."""
    if cache.get("staff.kept.ci.failed"):
        return None   # GitHub failed a minute ago: don't make the page wait on it again
    # None kept (evicted, or the first visit after a deploy): read it in the
    # background and say "unknown" now, rather than hold the page for up to
    # 10 s of GitHub (warm_admin reads it after each import).
    if cache.get("staff.kept.ci") is None:
        if cache.add("staff.kept.ci.refreshing", 1, 300):
            threading.Thread(target=_read_ci_quietly, daemon=True).start()
        return None
    try:
        return kept.kept("staff.kept.ci", _read_ci, 300)
    except CIUnreachable:
        cache.set("staff.kept.ci.failed", 1, 60)
        return None


def _read_ci_quietly():
    try:
        kept._read("staff.kept.ci", _read_ci)
    except Exception:   # noqa: BLE001 -- unknown until the next try
        cache.set("staff.kept.ci.failed", 1, 60)
    finally:
        cache.delete("staff.kept.ci.refreshing")
        connections.close_all()


class CIUnreachable(Exception):
    pass


def _read_ci():
    repo = settings.OWB_GITHUB_REPO
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "open-word-bible-admin"}
    if settings.OWB_GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {settings.OWB_GITHUB_TOKEN}"

    def get(path):
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    try:
        commit = get("commits/main")
        runs = get(f"commits/{commit['sha']}/check-runs?per_page=50")["check_runs"]
    except Exception:
        log.warning("GitHub status for main could not be fetched", exc_info=True)
        raise CIUnreachable
    status = {
        "sha": commit["sha"][:7], "url": commit["html_url"],
        "message": commit["commit"]["message"].splitlines()[0][:200],
        "date": commit["commit"]["committer"]["date"],
        "checks": [{"name": r["name"], "status": r["status"], "conclusion": r["conclusion"],
                    "url": r["html_url"]} for r in runs],
    }
    return status


def run_json(run):
    """An import run as the admin shows it (Health, the dashboard, Changes)."""
    return {"id": run.id, "started_at": run.started_at, "finished_at": run.finished_at,
            "everything": run.everything, "files": run.files, "records": run.records,
            "unchanged": run.unchanged, "skipped": run.skipped, "error": run.error,
            "ok": bool(run.finished_at) and not run.error}


@admin_view("overview")
def health(request):
    from . import alerts, speed   # alerts reads jobs, which reads this module
    return Response({
        "imports": [run_json(r) for r in ImportRun.objects.all()[:15]],
        "content_files": ContentFile.objects.count(),
        "sentences": Sentence.objects.count(),
        "last_sentence_update": Sentence.objects.aggregate(t=Max("updated_at"))["t"],
        "editions": [{"code": e.code, "name": e.name, "kind": e.kind, "language": e.language,
                      "verses": e.verse_count, "imported_at": e.imported_at,
                      "source_commit": e.source_commit[:7]}
                     for e in Edition.objects.order_by("kind", "code")],
        "ci": _ci_status(),
        "alerts": alerts.current(),
        "speed": speed.slowest(), "speed_hours": speed.HOURS, "speed_slow": speed.SLOW,
    })


@admin_view("overview")
def engagement(request):
    """Totals over what accounts already keep (bookmarks, highlights,
    reading places, devices). The site itself records nothing about reading
    (see the privacy page), so readers without an account are not counted,
    and nor are system accounts (accounts/system.py)."""
    from accounts.system import people
    readers = people()
    now = timezone.now()
    since = now - timedelta(weeks=12)
    signups = (readers.filter(date_joined__gte=since).annotate(week=TruncWeek("date_joined"))
               .values("week").annotate(n=Count("id")).order_by("week"))
    marks = Mark.objects.aggregate(bookmarks=Count("id", filter=Q(bookmark=True)),
                                   highlights=Count("id", filter=~Q(highlight="")),
                                   readers=Count("user", distinct=True))
    # Grouped by book in the database, not by verse here (that grew with
    # every verse readers mark).
    by_book = dict(Mark.objects.annotate(book=Func(F("verse"), Value("."), Value(1), function="split_part",
                                                   output_field=CharField()))
                   .order_by().values("book").annotate(n=Count("id")).values_list("book", "n"))
    places = ReadingPlace.objects.values("book").annotate(n=Count("id")).order_by("-n")[:12]
    return Response({
        "accounts": readers.count(),
        "active_30": readers.filter(last_login__gte=now - timedelta(days=30)).count(),
        "active_7": readers.filter(last_login__gte=now - timedelta(days=7)).count(),
        "devices_30": ApiToken.objects.filter(last_used_at__gte=now - timedelta(days=30)).count(),
        "signups": [{"week": row["week"].date().isoformat(), "accounts": row["n"]} for row in signups],
        "marks": marks,
        "marks_by_language": list(Mark.objects.exclude(lang="").values("lang").annotate(n=Count("id")).order_by("-n")),
        "marks_by_book": [{"code": c, "name": book_name(c), "marks": n}
                          for c, n in sorted(by_book.items(), key=lambda kv: -kv[1])[:12] if c in CHAPTERS],
        "reading_places": [{"code": p["book"], "name": book_name(p["book"]), "readers": p["n"]}
                           for p in places if p["book"] in CHAPTERS],
        "messages": ReaderMessage.objects.count(),
    })


def _summary(fresh=False):
    """The dashboard's numbers that are the same for every account, cached
    until the content changes or a review is made: the totals, each
    language's sentences, books not started or partly drafted, and the
    open flags."""
    stamps = _stamps()
    # SUMMARY_SHAPE: raise when what is kept here changes, so an entry kept
    # by the code before a deploy isn't read as the new shape.
    # One key, its stamp inside: a new review overwrites it rather than
    # adding a key per approval.
    key, stamp = f"staff.overview.{SUMMARY_SHAPE}", stamps[1]
    kept = None if fresh else cache.get(key)
    if kept and kept.get("stamp") == stamp:
        return kept["value"]
    books = _coverage()
    statuses = {}
    for b in books:
        for status, n in b["statuses"].items():
            statuses[status] = statuses.get(status, 0) + n
    out = {
        "totals": {
            "sentences": sum(b["sentences"] for b in books),
            "books_started": sum(1 for b in books if b["sentences"]),
            "books_drafted": sum(1 for b in books if b["languages"]["en"]["state"] == "drafted"),
            "books": len(books),
            "chapters_drafted": sum(b["chapters_drafted"] for b in books),
            "chapters": sum(CHAPTERS.values()),
            "statuses": statuses,
        },
        "languages": [{**lang, "sentences": sum(b["languages"][lang["code"]]["sentences"] for b in books)}
                      for lang in _languages()],
        "not_started": sum(1 for b in books if not b["sentences"]),
        "partial": sum(1 for b in books if b["sentences"] and b["chapters_drafted"] < b["chapters"]),
        "flags": open_flag_count(),
        "reviewed": _reviewed(),
        "counted_at": timezone.now(),
    }
    cache.set(key, {"stamp": stamp, "value": out}, 7 * 86400)
    return out


def _reviewed():
    """How many sentences people have approved, as they stand now (an
    approval the sentence has changed since doesn't count): the meaning
    (the grc and hbo layers), and the wording in at least one reading
    language. Approving wording changes no Sentence.status, so the statuses
    can't tell this."""
    approved = ReviewState.objects.filter(state=ReviewState.State.APPROVED)
    return {
        "meaning": approved.filter(layer__in=MEANING_LAYERS).values("sentence").distinct().count(),
        "wording": approved.filter(layer__in=languages.CODES).values("sentence").distinct().count(),
    }


@admin_view("overview")
def overview(request):
    """The dashboard. What needs attention comes first, each item linking to
    the admin page that deals with it; areas the account can't open are
    left out. The numbers about the translation come from _summary; the
    inbox, the team and the last import are read as they are (each a
    query on an index)."""
    mine = request.admin_areas
    summary = _summary(fresh=request.query_params.get("fresh") == "1")
    attention = []
    if "inbox" in mine:
        waiting = ReaderMessage.objects.filter(status=ReaderMessage.Status.NEW).aggregate(
            new=Count("id"),
            late=Count("id", filter=Q(created_at__lt=timezone.now() - timedelta(days=inbox.WAITING_DAYS))),
            mine=Count("id", filter=Q(assigned_to=request.user)))
        if waiting["new"]:
            # One chip: the late ones are among those waiting, not more.
            late = (f", {waiting['late']} for more than {inbox.WAITING_DAYS} days" if waiting["late"] else "")
            attention.append({"key": "inbox", "count": waiting["new"], "late": waiting["late"], "tone": "hot",
                              "label": f"reader messages waiting for an answer{late}", "href": "#inbox"})
        if waiting["mine"]:
            attention.append({"key": "inbox_mine", "count": waiting["mine"], "tone": "warn",
                              "label": "reader messages assigned to you", "href": "#inbox/mine"})
        if summary["flags"]:
            attention.append({"key": "flags", "count": summary["flags"], "tone": "hot",
                              "label": "sentences flagged by reviewers", "href": "#flags"})
    if "review" in mine:
        assigned, overdue = assignments.attention(request.user)
        if overdue:
            attention.append({"key": "assigned_overdue", "count": overdue, "tone": "hot",
                              "label": "review assignments past their date", "href": "#workspace"})
        if assigned:
            attention.append({"key": "assigned", "count": assigned, "tone": "warn",
                              "label": "review assignments assigned to you", "href": "#workspace"})
    if "team" in mine:
        pending = (get_user_model().objects.filter(last_login__isnull=True, roles__isnull=False)
                   .distinct().count())
        if pending:
            attention.append({"key": "invites", "count": pending, "tone": "warn",
                              "label": "invited team members who haven't signed in", "href": "#team"})
    last = ImportRun.objects.first()
    if last and last.error:
        attention.append({"key": "import", "count": 1, "tone": "hot",
                          "label": "the last content import failed", "href": "#health"})
    elif last and last.skipped:
        attention.append({"key": "import", "count": len(last.skipped), "tone": "warn",
                          "label": "content files skipped for a missing source text", "href": "#health"})
    if summary["not_started"]:
        attention.append({"key": "books", "count": summary["not_started"], "tone": "info",
                          "label": "books not started in English", "href": "#coverage"})
    if summary["partial"]:
        attention.append({"key": "partial", "count": summary["partial"], "tone": "info",
                          "label": "books partly drafted", "href": "#coverage"})
    activity = []
    if "team" in mine:
        activity = [_action_json(a) for a in AdminAction.objects.all()[:8]]
    return Response({
        "totals": summary["totals"],
        "reviewed": summary["reviewed"],
        "counted_at": summary["counted_at"],
        "languages": summary["languages"],
        "attention": attention,
        "activity": activity,
        "last_import": run_json(last) if last else None,
    })


def _action_json(a):
    return {"id": a.id, "actor": a.actor_email, "action": a.action, "target": a.target,
            "detail": a.detail, "at": a.created_at}
