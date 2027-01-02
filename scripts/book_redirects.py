"""The readable book addresses in render.yaml: /john/3/16/, /JHN/3/ and
/1-corinthians/13/ go (301) to /jhn/3/16/ and /1co/13/, as on logia.faith.

People and answer engines build an address from a reference ("John 3:16")
and fetch it. A file that exists is served before any rule, so these only
catch addresses that would otherwise be 404s. The names are the books'
English names in owb/refs.py, never typed here. The rules sit between two
marker lines in the static site's routes.

On Cloudflare the Worker answers these instead (cloudflare/worker.js reads
the same table from /_worker/meta.json "slugs"), since a _redirects file
allows only 100 rules with a wildcard; scripts/cloudflare_config.py leaves
this block out.

Render has room for only the main names (render_sources): it caps a static
site at 200 rules (render.yaml, "KEEP THIS LIST SHORT").

    python3 scripts/book_redirects.py           rewrite them
    python3 scripts/book_redirects.py --check   fail if render.yaml is stale
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from owb import refs  # noqa: E402

BEGIN = "      # BEGIN book redirects (scripts/book_redirects.py writes these; don't edit by hand)\n"
END = "      # END book redirects\n"
# Top-level paths of the site that a book's name must never take over.
RESERVED = {"about", "account", "admin", "api", "archive", "articles", "books", "church", "classroom", "compare",
            "cross-references", "debated", "developers", "download", "embed", "family-trees", "fonts", "for",
            "glossary", "grammar", "groups", "handoff", "icons", "interlinear", "journeys", "languages", "lectionary",
            "login", "memorize", "names", "offline", "passages", "people", "plans", "quotations", "random-verse",
            "read", "readability", "reset-password", "review", "saved", "say-it", "sayings", "search", "stories",
            "study-notes", "terms", "timeline", "told-twice", "tools", "topics", "uncertain", "variants",
            "verse-of-the-day", "verses", "whats-new", "word", "words", "your-bible", "your-year"}

# Other English names for a book, which an address is often built from.
ALSO = {"PSA": ("Psalm",), "SNG": ("Song of Solomon", "Song of Songs"), "REV": ("Apocalypse",),
        "ECC": ("Qoheleth",), "ACT": ("Acts of the Apostles",)}


def slugs(name):
    """'1 Corinthians' -> ['1-corinthians', '1corinthians']; 'John' -> ['john']."""
    low = re.sub(r"[^a-z0-9 ]", "", name.lower()).split()
    return sorted({"-".join(low), "".join(low)})


def sources():
    """{source path segment: book code}, in the books' order: each book's
    English name, a few other names people use for it (ALSO), and its code
    in capitals."""
    out = {}
    for code, name in refs.BOOK_NAMES.items():
        names = {name, *ALSO.get(code, ())}
        segs = {code} | {s for nm in names for s in slugs(nm)}
        for s in sorted(segs):
            if s != code.lower() and s not in RESERVED and s not in out:
                out[s] = code
    return out


def render_sources():
    """The sources() Render gets a rule for: /john/3/16/ and
    /1-corinthians/13/4/, not the capital codes (/JHN/) or the joined forms
    (/1corinthians/), which would pass its 200 rules."""
    found = sources()
    joined = {s.replace("-", "") for s in found if "-" in s}
    return {s: c for s, c in found.items() if s == s.lower() and s not in joined}


def block():
    rows = "".join(f"      - type: redirect\n        source: /{s}/*\n        destination: /{c.lower()}/*\n"
                   for s, c in render_sources().items())
    return BEGIN + rows + END


def main():
    path = ROOT / "render.yaml"
    text = path.read_text(encoding="utf-8")
    if BEGIN in text:
        head, rest = text.split(BEGIN, 1)
        new = head + block() + rest.split(END, 1)[1]
    else:
        at = text.index("    routes:\n") + len("    routes:\n")
        new = text[:at] + block() + text[at:]
    if "--check" in sys.argv[1:]:
        if new != text:
            sys.exit("render.yaml: the book redirects are stale; run python3 scripts/book_redirects.py")
        print(f"render.yaml: {len(render_sources())} book redirects are current")
        return
    path.write_text(new, encoding="utf-8")
    print(f"render.yaml: {len(render_sources())} book redirects")


if __name__ == "__main__":
    main()
