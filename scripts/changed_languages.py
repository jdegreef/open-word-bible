#!/usr/bin/env python3
"""The reading languages a change touches, for OWB_ONLY_LANGS.

    python3 scripts/changed_languages.py BASE [HEAD]

prints the languages, comma-separated (English is always built and is left
out), when every changed file only changes text in some languages: a book
drafted in Bengali changes the "bn" renderings and decisions of content/
and the "bn" entries of data/headings/ and data/summaries/. It prints
nothing when anything else changed (code, the interface's layout, a
record's source or English, ...), which means: build every language.

CI's pull request runs build the site with OWB_ONLY_LANGS set to this
(.github/workflows/ci.yml); main and the deploys always build everything.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from owb import languages as owb_languages  # noqa: E402

CODES = set(owb_languages.CODES) - {"en"}

# Files the site build never reads (render.yaml's buildFilter, deploy.yml's
# SITE_IGNORED), so changing them changes no language's pages.
IGNORED = re.compile(r"^(backend/|docs/|\.claude/)")
# Files that belong to one language by their path.
BY_PATH = [re.compile(p) for p in (
    r"^i18n/(?P<lang>[a-z]+)\.json$",
    r"^articles/(?P<lang>[a-z]+)/",
    r"^data/(?:intros|notes|cards|furigana|study)/(?P<lang>[a-z]+)/",
)]


class Everything(Exception):
    """A change no single language owns."""


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def load(ref, path):
    try:
        return json.loads(git("show", f"{ref}:{path}"))
    except subprocess.CalledProcessError:
        return None


def language_of(value):
    return value.get("language") if isinstance(value, dict) and value.get("language") in CODES else None


def diff(a, b, found):
    """Add to found the languages whose data differ between a and b; raise
    Everything at a difference no language owns."""
    if a == b:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for key in a.keys() | b.keys():
            if a.get(key) == b.get(key):
                continue
            if key in CODES:
                found.add(key)
            elif key in a and key in b:
                diff(a[key], b[key], found)
            else:
                raise Everything
        return
    if isinstance(a, list) and isinstance(b, list):
        if len(a) == len(b):
            for x, y in zip(a, b):
                diff(x, y, found)
            return
        # Items added or taken away: each must belong to a language (a
        # rendering decision's "language"), or be one with an "id" that is
        # in both lists, compared item by item.
        ids_a = {x["id"]: x for x in a if isinstance(x, dict) and "id" in x}
        ids_b = {x["id"]: x for x in b if isinstance(x, dict) and "id" in x}
        rest_a = [x for x in a if x not in b]
        rest_b = [x for x in b if x not in a]
        for x in rest_a + rest_b:
            lang = language_of(x)
            if lang:
                found.add(lang)
            elif isinstance(x, dict) and x.get("id") in ids_a and x.get("id") in ids_b:
                diff(ids_a[x["id"]], ids_b[x["id"]], found)
            else:
                raise Everything
        return
    raise Everything


def changed_languages(base, head="HEAD"):
    """The languages (not English) the change from base to head touches, or
    None for every language."""
    found = set()
    for path in git("diff", "--name-only", f"{base}...{head}").split():
        if IGNORED.match(path):
            continue
        m = next((m for p in BY_PATH if (m := p.match(path))), None)
        if m:
            if m["lang"] == "en" or m["lang"] in CODES:
                found.add(m["lang"])
                continue
            return None
        if not re.match(r"^(content|data)/.*\.json$", path):
            return None
        a, b = load(base, path), load(head, path)
        if a is None or b is None:
            return None
        try:
            diff(a, b, found)
        except Everything:
            return None
    return found - {"en"}


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    langs = changed_languages(*sys.argv[1:])
    # An empty set (only English, or nothing the site reads) builds English alone.
    print("" if langs is None else ",".join(sorted(langs)) or "en")


if __name__ == "__main__":
    main()
