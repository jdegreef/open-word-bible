"""Find long runs of words that our renderings share with other Bibles.

For each sentence and level, the default rendering is compared with the same
verses in each comparison Bible, and every run of at least --min words that
appears in both is reported. Runs shared with the public-domain Bibles in
vendor/open-bibles are the common heritage of English (or Spanish) Bible
wording. A run shared only with a copyrighted translation is what a reviewer
should look at.

Copyrighted translations are never stored in this repository. A reviewer who
owns one can compare against it with --extra NAME=PATH, where PATH is a local
tab-separated file of "VERSE_ID<TAB>text" lines (e.g. "COL.1.1<TAB>Paul, ...").
Keep that file outside the repository. A Bible in USX (a file, or a folder of
one file per book) can be given with --usx NAME=PATH instead: the Arabic Van
Dyck, for one, is public domain but not in open-bibles
(github.com/BibleAquifer/ArabicVanDyckBible, arb/usx). A Bible in USFM
is given with --usfm NAME=PATH the same way: the Punjabi Bible of 1945
(public domain, github.com/tfbf/Bible-Punjabi-Pavitr-Bible-1945) and its
revision, the Punjabi IRV (CC BY-SA, github.com/FreeBiblesIndia/Punjabi_Bible),
are both USFM.

Arabic words are compared without their vowel marks or tatweel, and with the
alef, alef maqsura and teh marbuta forms folded, so that a voweled draft
matches an unvoweled or differently voweled Bible. Gurmukhi words keep
their vowel signs, and are compared without the addak (ੱ), the nukta and
the halant, with tippi read as bindi: the 1945 Punjabi Bible's ਪੁੱਤ੍ਰ and a
modern ਪੁੱਤਰ, or ਸ਼ and ਸ, are one word. Bengali words are compared without
the hasanta, nukta or chandrabindu, with ী ূ read as ি ু, so the Carey
Bible's spelling and a modern one (খ্রীষ্ট, খ্রিস্ট) come closer.

Thai is written without spaces between words. With PyThaiNLP installed
(pip install pythainlp) its text is cut into words by dictionary, so --min
counts words as for other languages. Without it, Thai is cut into
character clusters (a letter with the vowels and tone marks around it),
about three to a word, and --min is multiplied by three for --language th.
The Thai Bibles to compare with (the Thai Bible Society's 1971 and 2011
editions, the Thai KJV) are copyrighted: give them as --extra files kept
outside the repository.

Our Old Testament verses are numbered as the Hebrew text is (a psalm's title
is verse 1); the comparison Bibles, --extra files included, are taken to use
English numbering, and each sentence is compared with the English verses that
hold the same text (owb/versification.py).

Usage:
    OWB_VENDOR=<sources dir> python3 scripts/ngram_overlap.py content/COL/COL.1.json
    python3 scripts/ngram_overlap.py --no-open-bibles --extra niv=~/niv-col.tsv content/COL/*.json
    python3 scripts/ngram_overlap.py --language ar --usx vd=~/ArabicVanDyckBible/arb/usx content/RUT/*.json
    python3 scripts/ngram_overlap.py --language pa --usfm pb1945=~/pb1945/usfm \
        --usfm irv=~/punjabi_bible/usfm content/RUT/*.json
    python3 scripts/ngram_overlap.py --language th --no-open-bibles \
        --extra thsv=~/thsv.tsv content/MRK/*.json

Options: --language en, --levels L,B,R, --min 6, --distinctive (only runs
not shared with any public-domain Bible; needs --extra).
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from owb import markup, refs, versification  # noqa: E402

# Our language codes and the open-bibles language codes.
OPEN_BIBLE_LANGUAGE = {"en": "eng", "es": "spa"}

_WORD = re.compile(r"(?:[^\W_]|[\u0981-\u09fe\u0a01-\u0a75\u0e31-\u0e4e])+(?:'[^\W_]+)*")
_THAI = re.compile("[\u0e01-\u0e4e]")
# A Thai character cluster: leading vowels (เ แ โ ใ ไ), a letter, and the
# vowel signs and tone marks that follow it.
_THAI_CLUSTER = re.compile("[\u0e40-\u0e44]*[\u0e01-\u0e2f\u0e46][\u0e30-\u0e3a\u0e45\u0e47-\u0e4e]*")


def _thai_segmenter():
    """PyThaiNLP's word_tokenize, or None if it is not installed."""
    try:
        from pythainlp.tokenize import word_tokenize
    except ImportError:
        return None
    return lambda text: [w for w in word_tokenize(text, engine="newmm", keep_whitespace=False) if w.strip()]


THAI_WORDS = _thai_segmenter()
# Character clusters in a Thai word, when there is no dictionary to cut by.
THAI_CLUSTERS_PER_WORD = 3
_ARABIC_MARKS = re.compile("[\u0640\u064b-\u065f\u0670]")
_ARABIC_LETTERS = str.maketrans({"ٱ": "ا", "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})
# Gurmukhi: drop addak, nukta and halant, read tippi as bindi, and the
# letters with a dot as the plain ones.
_GURMUKHI = str.maketrans({"\u0a71": None, "\u0a3c": None, "\u0a4d": None, "\u0a70": "\u0a02",
                           "\u0a36": "\u0a38", "\u0a59": "\u0a16", "\u0a5a": "\u0a17",
                           "\u0a5b": "\u0a1c", "\u0a5e": "\u0a2b", "\u0a33": "\u0a32"})

# Bengali: drop the hasanta, nukta and chandrabindu, read the long vowels ী ূ
# as the short ones and khanda ta as ta, and ড় ঢ় য় as one letter whether
# typed precomposed or with a nukta, so the Carey Bible's older spelling and
# a modern one meet.
_BENGALI = str.maketrans({"\u09cd": None, "\u09bc": None, "\u0981": None, "\u09c0": "\u09bf",
                          "\u09c2": "\u09c1", "\u0988": "\u0987", "\u098a": "\u0989", "\u09ce": "\u09a4",
                          "\u09dc": "\u09a1", "\u09dd": "\u09a2", "\u09df": "\u09af"})


def words(text):
    """The words of text, apostrophes kept inside words (Hausa's letter ʼ
    read as one), Arabic, Gurmukhi and Bengali folded; Thai cut into words
    (or clusters, see above)."""
    text = text.replace("’", "'").replace("ʼ", "'")
    text = _ARABIC_MARKS.sub("", text).translate(_ARABIC_LETTERS).translate(_GURMUKHI)
    text = unicodedata.normalize("NFC", text).translate(_BENGALI)
    out = []
    for word in _WORD.findall(text):
        if _THAI.search(word):
            out.extend(THAI_WORDS(word) if THAI_WORDS else _THAI_CLUSTER.findall(word))
        else:
            out.append(word)
    return out


def plain(rendering):
    """A rendering with default settings, verse markers and [brackets] removed."""
    text = markup.flat(markup.VERSE.sub(" ", markup.render(rendering)))
    return text.replace("[", "").replace("]", "")


def runs(ours, theirs, n):
    """Maximal stretches of ours made of n-word sequences that also occur in
    theirs. Both are lists of lower-case words. Returns [(start, end), ...]
    as slice bounds into ours."""
    grams = {tuple(theirs[i:i + n]) for i in range(len(theirs) - n + 1)}
    out = []
    for i in range(len(ours) - n + 1):
        if tuple(ours[i:i + n]) in grams:
            if out and i <= out[-1][1]:
                out[-1] = (out[-1][0], i + n)
            else:
                out.append((i, i + n))
    return out


def read_tsv(path):
    """{verse id: text} from a "VERSE_ID<TAB>text" file; # starts a comment."""
    out = {}
    for line in Path(path).expanduser().read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        verse_id, text = line.split("\t", 1)
        refs.parse(verse_id.strip())
        out[verse_id.strip()] = text.strip()
    return out


_USX_SKIP = re.compile(r'<note\b.*?</note>|<para style="(?:s\d?|r|ms\d?|mr|d|h|toc\d|mt\d?)"[^>]*>.*?</para>', re.S)
_USX_VERSE = re.compile(r'<verse [^>]*sid="([A-Z0-9]{3}) (\d+):(\d+)"[^>]*/>(.*?)<verse eid=', re.S)


def read_usx(path):
    """{verse id: text} from a USX file, or from every .usx file in a folder."""
    path = Path(path).expanduser()
    out = {}
    for file in sorted(path.glob("*.usx")) if path.is_dir() else [path]:
        text = _USX_SKIP.sub(" ", file.read_text(encoding="utf-8"))
        for book, chapter, verse, body in _USX_VERSE.findall(text):
            out[f"{book}.{chapter}.{verse}"] = " ".join(re.sub(r"<[^>]+>", " ", body).split())
    return out


_USFM_SKIP = re.compile(r"\\f .*?\\f\*|\\x .*?\\x\*", re.S)
_USFM_VERSE_START = re.compile(r"[ \t]*\\v ")  # a verse may start mid-line, after \p
_USFM_MARKER = re.compile(r"\\\+?[a-z]+\d*\*?")


def read_usfm(path):
    """{verse id: text} from a USFM file, or from every .usfm and .sfm file
    in a folder. Footnotes, cross-references, headings and introductions
    are left out; character markers are dropped and their words kept."""
    path = Path(path).expanduser()
    out = {}
    files = sorted([*path.glob("*.usfm"), *path.glob("*.sfm")]) if path.is_dir() else [path]
    for file in files:
        book = chapter = verse = None
        text = _USFM_VERSE_START.sub("\n\\\\v ", _USFM_SKIP.sub(" ", file.read_text(encoding="utf-8")))
        for line in text.splitlines():
            marker, _, rest = line.strip().partition(" ")
            if marker == "\\id":
                book, verse = rest[:3].upper(), None
            elif marker == "\\c":
                chapter, verse = rest.split()[0], None
            elif marker == "\\v" and book and chapter:
                number, _, rest = rest.partition(" ")
                verse = f"{book}.{chapter}.{number.split('-')[0]}"
                out[verse] = rest
            elif verse and marker in {"\\p", "\\q", "\\q1", "\\q2", "\\q3", "\\m", "\\pi", "\\li", "\\li1", "\\nb", ""}:
                out[verse] += " " + rest if marker else " " + line
            elif marker.startswith(("\\s", "\\ms", "\\mr", "\\r", "\\d", "\\i", "\\h", "\\toc", "\\mt", "\\cl")):
                verse = None if not marker.startswith("\\d") else verse
    return {key: " ".join(_USFM_MARKER.sub(" ", text).split()) for key, text in out.items()}


def open_bible_editions(language):
    """{code: {verse id: text}} for the public-domain Bibles in one language."""
    from owb.sources import open_bibles
    wanted = OPEN_BIBLE_LANGUAGE.get(language)
    return {code: {str(refs.Ref(*key)): text for key, text in open_bibles.load(code).items()}
            for code, (_, _, lang, _, _) in open_bibles.EDITIONS.items() if lang == wanted}


def compare(records, language, levels, editions, n):
    """One result per sentence and level that has a rendering:
    {"id", "level", "words", "runs": {edition: [(start, end), ...]}}.
    The editions are keyed by English verse id."""
    results = []
    for record in records:
        english = versification.english_ids(record["refs"])
        renderings = record["renderings"].get(language, {})
        for level in levels:
            if level not in renderings:
                continue
            ours = words(plain(renderings[level]))
            lower = [w.lower() for w in ours]
            found = {}
            for name, verses in editions.items():
                theirs = words(" ".join(verses.get(r, "") for r in english))
                hits = runs(lower, [w.lower() for w in theirs], n)
                if hits:
                    found[name] = hits
            results.append({"id": record["id"], "level": level, "words": ours, "runs": found})
    return results


def distinctive(result, extra, public):
    """The runs found in extra editions that are not wholly covered by a run
    in any public-domain edition."""
    covered = {i for name in public for start, end in result["runs"].get(name, ())
               for i in range(start, end)}
    return {name: [(s, e) for s, e in result["runs"].get(name, ())
                   if not set(range(s, e)) <= covered]
            for name in extra}


def report(results, editions, extra, n, only_distinctive):
    public = [name for name in editions if name not in extra]
    total = sum(len(r["words"]) for r in results)
    covered = {name: 0 for name in editions}
    longest = {name: 0 for name in editions}
    lines = []
    for result in results:
        shown = distinctive(result, extra, public) if only_distinctive else result["runs"]
        rows = []
        for name in editions:
            spans = result["runs"].get(name, ())
            covered[name] += len({i for s, e in spans for i in range(s, e)})
            longest[name] = max([longest[name]] + [e - s for s, e in spans])
            for s, e in shown.get(name, ()):
                rows.append(f"  {name:<8}{e - s:>3} words  {' '.join(result['words'][s:e])}")
        if rows:
            lines.append(f"{result['id']} {result['level']} ({len(result['words'])} words)")
            lines.extend(rows)
    lines.append("")
    lines.append(f"Words in runs of {n}+ shared with each Bible ({total} words compared):")
    for name in editions:
        share = 100 * covered[name] / total if total else 0
        tag = "  (extra)" if name in extra else ""
        lines.append(f"  {name:<8}{share:5.1f}%   longest run {longest[name]} words{tag}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", help="content files, e.g. content/COL/COL.1.json")
    parser.add_argument("--language", default="en")
    parser.add_argument("--levels", default="L,B,R")
    parser.add_argument("--min", type=int, default=6, help="shortest run to report (words)")
    parser.add_argument("--extra", action="append", default=[], metavar="NAME=PATH",
                        help="a local VERSE_ID<TAB>text file to compare against")
    parser.add_argument("--usx", action="append", default=[], metavar="NAME=PATH",
                        help="a USX file, or a folder of them, to compare against")
    parser.add_argument("--usfm", action="append", default=[], metavar="NAME=PATH",
                        help="a USFM file, or a folder of them, to compare against")
    parser.add_argument("--no-open-bibles", action="store_true",
                        help="skip the public-domain Bibles in vendor/open-bibles")
    parser.add_argument("--distinctive", action="store_true",
                        help="show only runs from --extra Bibles not shared with a public-domain one")
    args = parser.parse_args(argv)
    if args.min < 2:
        parser.error("--min must be at least 2")
    if args.language == "th" and not THAI_WORDS:
        print(f"PyThaiNLP is not installed: Thai is compared by character clusters, runs of "
              f"{args.min * THAI_CLUSTERS_PER_WORD}+ clusters for --min {args.min}", file=sys.stderr)
        args.min *= THAI_CLUSTERS_PER_WORD

    editions = {} if args.no_open_bibles else open_bible_editions(args.language)
    extra = []
    for option, items, read in (("--extra", args.extra, read_tsv), ("--usx", args.usx, read_usx),
                                ("--usfm", args.usfm, read_usfm)):
        for item in items:
            name, sep, path = item.partition("=")
            if not sep or not name or not path:
                parser.error(f"{option} needs NAME=PATH, got {item!r}")
            editions[name] = read(path)
            extra.append(name)
    if not editions:
        parser.error(f"no Bibles to compare against for language {args.language!r}")
    if args.distinctive and not extra:
        parser.error("--distinctive needs at least one --extra Bible")

    records = [record for path in args.paths
               for record in json.loads(Path(path).read_text(encoding="utf-8"))["records"]]
    results = compare(records, args.language, args.levels.split(","), editions, args.min)
    print(report(results, editions, extra, args.min, args.distinctive))


if __name__ == "__main__":
    main()
