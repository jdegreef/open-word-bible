"""The translation as modules for Bible software, from the same verses as the
other downloads (owb/export.py numbered(): English numbering, psalm titles as
chapter titles):

- e-Sword (.bblx) and MySword (.bbl.mybible): SQLite databases with one row
  per verse, made here;
- SWORD (Xiphos, BibleTime, AndBible, Eloquent...): a zText module that
  CrossWire's osis2mod makes from our OSIS file (versification KJV), with
  the .conf that describes it. Without osis2mod (it is in Debian and
  Ubuntu's libsword-utils) there is no SWORD module.

Each is a zip: the module, README.txt and LICENSE.
"""
import io
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile

from owb import export, refs

MODULE_FORMATS = ("sword", "esword", "mysword")
RTL = {"ar", "fa", "hbo", "he"}


def book_number(code):
    """1 to 66, in the order of the English Bible, as e-Sword and MySword number books."""
    return refs.BOOK_CODES.index(code) + 1


def rows(entries, titles, title_open="", title_close=" "):
    """[(book number, chapter, verse, text)]: each entry at its verse (a
    bridge at its first), and a chapter's title before its first verse."""
    out, titled = [], set()
    for e in entries:
        key = (e["book"], e["chapter"])
        text = e["text"]
        if key in titles and key not in titled:
            titled.add(key)
            text = f"{title_open}{titles[key]}{title_close}{text}"
        out.append((book_number(e["book"]), e["chapter"], e["verse"], text))
    return out


def _sqlite(build):
    """The bytes of a new SQLite database that build(connection) fills."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "module.db")
        db = sqlite3.connect(path)
        try:
            build(db)
            db.commit()
        finally:
            db.close()
        with open(path, "rb") as f:
            return f.read()


def _testaments(entries):
    books = {e["book"] for e in entries}
    nt = any(refs.BOOK_CODES.index(b) >= refs.BOOK_CODES.index("MAT") for b in books)
    ot = any(refs.BOOK_CODES.index(b) < refs.BOOK_CODES.index("MAT") for b in books)
    return ot, nt


def _draft(m):
    """The manifest's draft note without its words about the manifest."""
    return m["note"].split(";")[0] + "."


def _about(m):
    return (f"{m['title']}, {m['language_name']}, {m['level_name']}. {_draft(m)} "
            f"Licence: {m['licence']}. {m['url']}")


def esword(entries, titles, m):
    ot, nt = _testaments(entries)

    def build(db):
        db.execute("CREATE TABLE Details (Description NVARCHAR(255), Abbreviation NVARCHAR(50), Comments TEXT, "
                   "Version TEXT, Font TEXT, RightToLeft BOOL, OT BOOL, NT BOOL, Apocrypha BOOL, Strong BOOL)")
        db.execute("INSERT INTO Details VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (f"{m['title']} ({m['language_name']}, {m['level_name']})", m["edition"].upper(), _about(m),
                    m["commit"][:12] or "1", "", m["language"] in RTL, ot, nt, False, False))
        db.execute("CREATE TABLE Bible (Book INT, Chapter INT, Verse INT, Scripture TEXT)")
        db.executemany("INSERT INTO Bible VALUES (?,?,?,?)", rows(entries, titles))
        db.execute("CREATE INDEX BookChapterVerseIndex ON Bible (Book, Chapter, Verse)")
    return _sqlite(build)


def mysword(entries, titles, m):
    ot, nt = _testaments(entries)

    def build(db):
        db.execute("CREATE TABLE Details (Title NVARCHAR(255), Abbreviation NVARCHAR(50), Description TEXT, "
                   "Comments TEXT, Version TEXT, VersionDate DATETIME, PublishDate DATETIME, Publisher TEXT, "
                   "Author TEXT, Creator TEXT, Source TEXT, EditorialComments TEXT, Language NVARCHAR(3), "
                   "RightToLeft BOOL, OT BOOL, NT BOOL, Strong BOOL, CustomCSS TEXT)")
        date = (m["generated_at"] or "")[:10] or None
        db.execute("INSERT INTO Details VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (f"{m['title']} ({m['language_name']}, {m['level_name']})", m["edition"].upper(), _about(m),
                    _draft(m), m["commit"][:12] or "1", date, date, "Open Word Bible", "Open Word Bible", "",
                    m["url"], "", m["language"], m["language"] in RTL, ot, nt, False, ""))
        db.execute("CREATE TABLE Bible (Book INTEGER, Chapter INTEGER, Verse INTEGER, Scripture TEXT)")
        # MySword shows <TS>...<Ts> as a title.
        db.executemany("INSERT INTO Bible VALUES (?,?,?,?)", rows(entries, titles, "<TS>", "<Ts>"))
        db.execute("CREATE UNIQUE INDEX bible_key ON Bible (Book ASC, Chapter ASC, Verse ASC)")
    return _sqlite(build)


def sword_name(lang, level):
    """The module's name: OWBen for English Balanced, OWBenL for Literal."""
    return f"OWB{lang}" + ("" if level == "B" else level)


def sword_conf(name, m):
    data = f"./modules/texts/ztext/{name.lower()}/"
    lines = [f"[{name}]", f"DataPath={data}", "ModDrv=zText", "SourceType=OSIS", "Encoding=UTF-8",
             "CompressType=ZIP", "BlockType=BOOK", "Versification=KJV", f"Lang={m['language']}",
             f"Description={m['title']} ({m['language_name']}, {m['level_name']})",
             f"About={_about(m)}", f"Version=1.0.{(m['generated_at'] or '')[:10].replace('-', '')}",
             "DistributionLicense=Public Domain", f"TextSource={m['url']}",
             "GlobalOptionFilter=OSISRedLetterWords", "Feature=NoParagraphs"]
    if m["language"] in RTL:
        lines.append("Direction=RtoL")
    return "\n".join(lines) + "\n"


def sword(osis_text, m, level):
    """{path in the zip: bytes} of a SWORD module made by osis2mod from an
    OSIS document, or None without osis2mod."""
    tool = shutil.which("osis2mod")
    if not tool:
        return None
    name = sword_name(m["language"], level)
    with tempfile.TemporaryDirectory() as tmp:
        data = os.path.join(tmp, "modules", "texts", "ztext", name.lower())
        os.makedirs(data)
        source = os.path.join(tmp, "in.osis.xml")
        with open(source, "wb") as f:
            f.write(osis_text)
        done = subprocess.run([tool, data, source, "-z", "z", "-v", "KJV"], capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"osis2mod failed for {name}: {done.stdout[-2000:]}{done.stderr[-2000:]}")
        files = {f"mods.d/{name.lower()}.conf": sword_conf(name, m).encode()}
        for leaf in sorted(os.listdir(data)):
            with open(os.path.join(data, leaf), "rb") as f:
                files[f"modules/texts/ztext/{name.lower()}/{leaf}"] = f.read()
        return files


def readme(m, fmt):
    what = {"esword": f"{m['edition']}.bblx, for e-Sword: copy it into e-Sword's program folder\n"
                      "(on Windows usually Documents\\e-Sword) and restart e-Sword.",
            "mysword": f"{m['edition']}.bbl.mybible, for MySword on Android: copy it into the\n"
                       "MySword folder on the device and restart MySword.",
            "sword": "a SWORD module (mods.d and modules folders), for Xiphos, BibleTime,\n"
                     "AndBible, Eloquent and other SWORD programs: unzip it into your SWORD\n"
                     "folder (~/.sword on Linux and macOS, %APPDATA%\\Sword on Windows), or use\n"
                     "the program's \"install from a zip\" option."}[fmt]
    return f"""{m["title"]}, {m["language_name"]}, {m["level_name"]}
{"=" * 40}

This zip holds {what}

{m["verses"]:,} verses, numbered as English Bibles number them. {_draft(m)}

Licence: {m["licence"]} ({m["licence_url"]}). See LICENSE.
Please credit "{m["credit"]}" where you can; you don't have to.

The latest files and the reasoning behind every sentence: {m["url"]}
"""


def build(records, lang, level, fmt, licence, **kw):
    """(filename, zip bytes, manifest) of one module, or None when it can't
    be made here (SWORD without osis2mod)."""
    if fmt not in MODULE_FORMATS:
        raise ValueError(f"unknown module format {fmt!r}")
    name, _, osis_text, m = export.build(records, lang, level, "osis", **kw)
    if fmt == "sword":
        files = sword(osis_text, m, level)
        if files is None:
            return None
    else:
        verses = export.verse_texts(records, lang, level)
        entries, titles = export.numbered(verses, "english", kw.get("paragraphs", frozenset()))
        files = ({f"{m['edition']}.bblx": esword(entries, titles, m)} if fmt == "esword"
                 else {f"{m['edition']}.bbl.mybible": mysword(entries, titles, m)})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in {**files, "README.txt": readme(m, fmt).encode(), "LICENSE": licence.encode()}.items():
            info = zipfile.ZipInfo(path, export.ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return f"{m['edition']}-{fmt}.zip", buf.getvalue(), {**m, "format": fmt}
