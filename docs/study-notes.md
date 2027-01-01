# Study notes

Open Word Bible's study Bible is not a separate edition. It is a layer of
the reader: short notes for ordinary readers, shown under each paragraph in
the Study view, and an outline of each book on its book page. Everything
else a print study Bible has is already on the site: book introductions,
chapter summaries, cross-references, people and places, maps and journeys,
the timeline, the glossary and topics. The notes link the reader to those
and to the full reasoning behind the translation.

The English covers the whole New Testament (`data/study/<BOOK>.json`; John
was the pilot, 22 December 2026). Translations are in
`data/study/<lang>/<BOOK>.json`; `python3 scripts/study_notes.py report`
lists which books each language has.

## What a note is

- **About one note per paragraph**, usually one per section heading and a
  second where a section needs it. John has 173 notes for 879 verses.
- **12 to 120 words**, most 40 to 90; a short passage can have a short
  note. A title of a few words, then plain prose.
- **Written for readers, not translators.** It says what a passage means
  in its setting: customs, places, people, festivals, the Old Testament
  passages it echoes, and how it fits the book. It never quotes Greek or
  Hebrew script (the `guard_edits` hook refuses it), and it names a word's
  sense in English.
- **Drawn from the translation's own meaning decisions.** The meaning
  layer's culture, allusion, theology and text-variant decisions hold the
  research; a note restates what a reader needs and agrees with them. Where
  a note disagrees with a decision, the decision is right or the note is
  wrong: fix one of them. Tapping a note's reference opens that verse in
  the panel, where the full reasoning is.
- **Agrees with the wording on the page.** Quote Open Word Bible's
  Standard (B) wording when quoting the verse ("Advocate", "the Jewish
  leaders", "one and only", "dwelling places"), never another Bible's.
- **Even-handed.** Where Christians read a passage differently (John 6:53,
  13:1 and the Passover date, 20:23), give the main readings and take no
  side, as the site's people-and-places entries do. Name the difficulty
  where there is one (the Gospels' timings, a disputed passage) rather than
  smoothing it over.
- **Careful with hard words.** Where a passage has been used against
  Jewish people (John 8:44), say what it does and does not mean in its
  setting.
- **No reader settings.** Notes are editorial, like headings and
  summaries: no `{{setting:...}}` spans. Use "Jesus", "the Messiah", "God".

## The file

```json
{
  "status": "ai_draft",             // only a named human reviewer changes this
  "reviewer": "",
  "updated": "2026-12-22",
  "outline": [                      // the book page's outline; parts nest once
    {"start": "1.1", "end": "1.18", "title": "Prologue: the Word became flesh"},
    {"start": "1.19", "end": "12.50", "title": "...", "parts": [ ... ]}
  ],
  "notes": {                        // by chapter, in verse order
    "3": [{"start": 16, "end": 18, "title": "For God so loved the world", "text": "..."}]
  }
}
```

`start` and `end` are verses of that chapter in Open Word Bible numbering;
a note never crosses a chapter. The reader puts a note under the paragraph
that holds its `end` verse. The outline's parts must follow one another
with no gap or overlap and cover the whole book.

`tests/test_study.py` checks all of this.

## How it shows

- **Chapter pages:** reader.js `drawStudy` draws each note under
  its paragraph in the Study view. The Wording panel has a "Study notes:
  Show / Hide" switch. The Reading, Parallel, Interlinear and Recall views
  never show them. The build also writes every note in a block under the
  text (`build_site.chapter_study_html`) for readers without JavaScript and
  for search engines; reader.js hides that block.
- **Book pages:** "Outline", from `outline`, above the list of
  chapters (`build_site.book_study_outline`).

Both show in English, and in each language that has a translation of the
book. A chapter with no translated notes shows none, not the English.

## Translating the notes

One language and book at a time, Gospels first:

    python3 scripts/study_notes.py export es JHN -o work.txt
    # replace the titles and texts in work.txt with the translation
    python3 scripts/study_notes.py import es JHN work.txt

The worklist is plain text: the outline's parts, then each note as a line
with its reference and title and a line with its text. Leave the references
as they are. The export has only what is missing or out of date (`--all` for
everything), and import keeps the notes it doesn't mention.

Each translated note, and the outline as a whole, carries `source`, a digest
of the English it was written from (`owb/study.py`). When the English
changes, the note is stale: the site shows the English for it, marked as
English, and the next export lists it again. A stale outline is left out.

- **Say what the English says**, at the register of the language's Balanced
  level: the same views, the same caution, nothing added or dropped.
- **Quote the language's own Balanced wording**, not a translation of the
  English quotation. Where the English quotes a verse, look the verse up.
  German notes are stored with straight quotes (`"`), like its verses: the
  site prints them as low-high ones.
- **Keep every reference**, with the book named as `data/books.json` names
  it. Import refuses a note that lost or gained one.
- **Adapt what only an English reader needs.** "Older English Bibles have
  'only begotten'" becomes what older Bibles in that language have. Use the
  measures that language's text uses.
- **Names and terms** follow the language's style guide and terms documents.
- **Pronouns for God and Jesus are lower case**, whatever the reader's
  setting for the text: notes have no settings.

## Next

The Old Testament in English, and the New Testament in the other languages.
