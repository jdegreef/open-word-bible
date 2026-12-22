# Full entries: people, places and subjects

Most pages under `/names/` and `/glossary/` are built from a card's
one- or two-sentence note (`data/names.json`, `data/glossary.json`). The
names people search for most get a **full entry** on the same page, from
one file in `data/entries/`. The page keeps its address; the entry adds to
it. A **disambiguation** entry (Mary, James) makes a page of its own that
lists the people of a name.

The plan and the first 194 entries are in the people-and-places brief
(28 November 2026). The first ten, the pilot, are Paul, Peter, Barnabas,
Mary Magdalene, Jerusalem, Capernaum, the Pharisees, Pentecost, Mary and
James.

## A page, top to bottom

1. **Answer**: 40 to 60 words that answer "Who was X?" or "What is X?",
   name first, with a verse. It is also the page's meta description, and
   what search snippets and AI answers lift, so write it with the most care.
2. **Status**: "AI draft, not yet reviewed by a named reviewer" and the
   date it was last updated.
3. **At a glance**: facts, each with the verses behind it.
4. **Key passages**: 3 to 6 references, printed from the translation.
5. **Body**: 400 to 700 words in short sections under question-shaped
   headings ("Why did Paul and Barnabas split?"), in the site's neutral
   voice. Where traditions differ (Peter in Rome, Mary Magdalene's later
   reputation), give the views; don't take a side.
6. **Read the story**: passages in reading order, and journeys on the map.
7. **Connected entries**: typed relations (below).
8. **Questions and answers**: 3 to 5, also emitted as FAQPage data.
9. **On Ochorus** (when there are links), **sources**, then the card's
   original words and every chapter it is named in.

## The file

```json
{
  "path": "/names/barnabas/",          // the page; must be an existing entity page
  "kind": "person",                     // person, place, people, concept or disambiguation
  "schema_type": "Organization",        // optional: overrides the schema.org type
  "testament": "nt",                    // nt, ot or both
  "status": "ai_draft",                 // only a named human reviewer changes this
  "reviewer": "",                       // their name, once reviewed
  "updated": "2026-11-29",
  "same_as": ["https://en.wikipedia.org/wiki/Barnabas"],
  "key_passages": ["ACT.4.36-37", "ACT.9.27"],
  "journeys": ["paul-1"],               // ids in data/journeys.json
  "relations": [{"type": "companion", "to": "/names/paul/", "refs": ["ACT.13.2"]}],
  "ochorus": [{"title": "...", "url": "https://ochorus.com/..."}],
  "en": {
    "seo_title": "Who was Barnabas in the Bible?",
    "aliases": ["Joseph", "son of encouragement"],
    "answer": "...",
    "facts": [{"label": "Born", "text": "...", "refs": ["ACT.4.36"]}],
    "sections": [{"heading": "Why was he called Barnabas?", "text": ["paragraph", "paragraph"]}],
    "story": [{"ref": "ACT.4.36-37", "label": "Gives the price of his field"}],
    "faq": [{"q": "...", "a": "..."}],
    "sources": [{"title": "...", "url": "..."}]
  }
}
```

Language-free facts (references, relations, journeys, `same_as`) are
entered once. Only the words under `"en"` are translated, into a block
keyed by the language code. Translated entries are not built yet.

References use the site's (English) verse numbering: `ACT.9.15`, a range
`ACT.9.1-19`, or a chapter `ACT.9`.

### Markup in text

- `{quote:ACT.9.15}` quotes the verse from the translation (Balanced
  level) with its reference linked. Never type a verse's wording yourself;
  quote it, so the entry always matches the translation.
- `{ref:ACT.15.36-41}` links the reference; `{ref:ACT.9|Acts 9}` with
  a label.
- `{link:/names/silas/|Silas}` links another page of the site.

### Relations

Store a relation once, on one side: `{"type": "born_in", "to":
"/names/tarsus/"}` on Paul shows "Born in: Tarsus" on Paul's page and
"Birthplace of: Paul" on Tarsus's, even though Tarsus has no entry. The
type says what the target is to this page: `"mentor"` to Gamaliel means
Gamaliel was Paul's mentor. Types and their inverses are
`RELATION_INVERSE` in `scripts/build_site.py`; their labels are
`entities.ui.relations` in every catalog. `same_person` links two pages
for one referent (Peter and Cephas) until they are merged.

## What to write next

Write entries in order of how often people search for the name, not in
Bible order: a full entry on a name people look up starts earning visits
sooner. Wave 1 (the New Testament, 154 entries) is done. From batch 13 on,
take the next twelve from this list, skipping any that already have a file
in `data/entries/`. The order is a judgement of search interest; once
Search Console has a few weeks of data, re-rank by its impressions.

1. Moses, David, Abraham, Noah, Adam, Eve, Elijah, Solomon, Jacob,
   Joseph (`/names/joseph/`), Isaac, Sarah.
2. Esther, Job, Jonah, Cain, Abel, Isaiah, Saul (the king), Samuel, Aaron, Joshua, Rebekah, Rachel.
3. Leah, Bathsheba, Absalom, Miriam, Hagar, Ishmael, Esau, Laban,
   Mordecai, Haman, Nebuchadnezzar, Cyrus.
4. Places: Babylon, Zion, Sinai, the Jordan (`/names/jordan/`), Sodom,
   Gomorrah, Canaan, Eden, Nineveh, Bethel, Hebron, Beersheba.
5. Methuselah, Enoch, Rahab, Deborah, Hezekiah, Josiah, Nehemiah, Ezra,
   Balaam, Benjamin, Judah, Levi.
6. Darius I, Herod (a disambiguation page), Lazarus (both), Carmel,
   Shiloh, the Nile, Moab, Edom, Assyria, Lebanon, Gilead, Bashan.

These famous names have no page yet: Ruth, Naomi, Daniel the prophet,
Samson, Delilah, Goliath, Gideon, Elisha, Jezebel, Ahab, Hannah, Jonathan
son of Saul, Caleb, Ezekiel, Hosea, Micah and the Red Sea. Several have
only a Greek card in `data/names.json` (for their New Testament mentions)
and no Hebrew one. Giving them pages is worth doing before batch 13.

## Checks

`tests/test_entries.py` checks the shape, the lengths, that every
reference has verses and that each relation is stored once, in seconds.
`EntityPagesTest` in `tests/test_site.py` checks the built pages, and that
every page an entry links to exists.
