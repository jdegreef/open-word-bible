# German style guide

How Open Word Bible drafts German (Deutsch, code `de`). It builds on
`docs/english-style.md`, which still covers everything that is not about
wording: sources, one record per sentence, the three levels, decisions and
status. It also builds on each book's terms notes (`docs/john-terms.md` and
the others), whose book-wide choices hold in German unless this file says
otherwise. `docs/german-terms.md` is the glossary of recurring terms and
names. Where this file and the founder's Translation Charter disagree, the
Charter wins; fix this file.

**Status: drafting brief, awaiting a native German reviewer.** The whole
Bible is to be drafted in German from this file, the Gospels first, then
Acts to Revelation, then the Old Testament. Every choice below is **the rule
drafters follow**, book by book, without re-deciding it; a drafter who
thinks a rule is wrong for a passage follows it anyway and says so in a
rendering decision marked uncertain. Section 13 lists the choices that
decide the most verses, for the founder and a native reviewer to confirm or
change once; a change is made here and then carried through every book
drafted under the old rule.

German is a reading language (`de` in `data/languages.json`, with the other
files `docs/adding-a-language.md` lists), so the validator accepts a `de`
rendering. Every German record is `ai_draft`.

## 1. Sources and independence

- Translate from the Greek (and the Hebrew), never from the English. The
  English renderings and the literal gloss show how a sentence was read; the
  meaning decisions say what it means. German says that meaning in its own
  way.
- **Never reproduce the wording of a copyrighted German Bible.** Under
  copyright, and the versions readers know best: the *Lutherbibel 2017* and
  its revisions of 1984 and 1975 (Deutsche Bibelgesellschaft), the
  *Einheitsübersetzung* (1980 and 2016, Katholische Bibelanstalt), the
  *Zürcher Bibel* (2007 and 1931), the *Elberfelder Bibel* revisions
  (1985, 2006), *Schlachter 2000*, the *Gute Nachricht Bibel*, *Hoffnung
  für alle*, *Neues Leben*, the *Neue Genfer Übersetzung*, the *BasisBibel*,
  the *Bibel in gerechter Sprache*, the *Menge-Bibel* revisions, the *Neue
  evangelistische Übersetzung* and *Volxbibel*. In the public domain:
  Luther 1545 and its revision of 1912, the unrevised *Elberfelder* (1905),
  Schlachter 1905 and the first Menge (1926/1939). They are older German
  than this file asks for (section 3), so a draft that drifts toward them
  drifts out of register.
- Luther's wording is in the language itself: *Ein feste Burg*, *Der Herr
  ist mein Hirte*, *Fürchtet euch nicht*, *Es begab sich aber zu der Zeit*.
  Familiar verses pull drafts toward Luther 2017 and the
  Einheitsübersetzung. Draft from the Greek and the gloss, then **compare
  every well-known verse with them and rewrite any sentence that matches
  either for more than a short common phrase.** A short common phrase is a
  term or a fixed collocation that any German Christian would use (*das
  Reich Gottes*, *der Menschensohn*, *Vergebung der Sünden*, *der Heilige
  Geist*, *Friede sei mit euch*), not a clause.
- **Overlap check.** Each book's pull request runs `scripts/ngram_overlap.py`
  against the public-domain Elberfelder 1905 and Luther 1545 (in modern
  spelling), as the Arabic
  drafts are checked against Van Dyck, and reports the longest shared runs;
  a run of more than five or six words outside a fixed phrase is rewritten.
  The copyrighted versions cannot be loaded for a check, so they are
  compared by hand for the famous passages in the reviewer checklist.
- The conventional forms of names, the names of the books and the church's
  shared vocabulary (sections 6–8) are not wording and may be used.
- Reference Bibles in any language are for comparison and review only,
  never the basis for Open Word Bible wording.
- Never type Greek or Hebrew. A Greek or Hebrew word quoted in a decision is
  copied from the record's source text or from MACULA. **(checked)**

## 2. The record

- Add `"de": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required. **(checked)**
- Keep the `\v N ` verse markers exactly where the English has them, and the
  `\q ` line breaks of poetry (section 11), in every German level. German
  puts the finite verb second and the rest of the verb at the end, so a
  verse's content sometimes wants to cross a marker; keep it inside its
  verse where German allows, and where it must cross, say so in a
  `word_order` decision.
- The meaning decisions are shared: do not change them. German needs only
  its own rendering decisions, with ids `r-de-1`, `r-de-2`, ... counted from
  1 in each record, `"layer": "rendering"`, `"language": "de"`, the `levels`
  they apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative).
- Decision text (`choice`, `alternatives`, `reason`) is in **English**, like
  the other languages' decisions; the German words under discussion are
  quoted in it ("\"umkehren\" rather than \"Buße tun\""). The site tells
  German readers that notes are in English for now.
- Write a German rendering decision where German had to choose and a reader
  might ask why: a word chosen against the familiar Luther word, a case or
  word-order choice that changes the emphasis, a setting span that differs
  from the English one, or a term settled here for the whole book (once,
  where it first appears in a passage). Do not repeat the English rendering
  decisions. Typical density: zero to two per sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language, so each German level opens and closes the same
  quotations, in the same order, as the English one.

## 3. The three levels in German

The level names on the site are **Wörtlich** (Literal), **Ausgewogen**
(Balanced) and **Verständlich** (Readable).

The language is **standard written German** (*Standarddeutsch*), in the
current official spelling (*amtliche Regelung*, 2024): *dass*, *muss*,
*ß* after a long vowel or diphthong (*groß*, *Fuß*, *heißen*), never the
Swiss *ss* for *ß*. Two registers are avoided at every level:

- **Luther German and Bible archaisms**: *siehe* as a sentence opener
  (Literal may keep *siehe* for *idou*, see below), *es begab sich*,
  *wahrlich*, *alsbald*, *sintemal*, *dieweil*, *gen* for "to", *ward*,
  *sprach* as the only verb of speaking, the dative *-e* (*dem Manne*, *im
  Hause*) outside fixed phrases, *Weib* for "woman", *Odem*, *Wohlgefallen*
  as a general word, and the inverted *und* clause (*und sprach er*).
- **Colloquial German**: *nee*, *ne?*, *halt* and *eben* as fillers, *ist
  doch egal*, *kriegen*, *gucken*, *Typ*, *krass*, contractions beyond the
  standard ones (*geht's*, *gibt's* are standard and allowed at Readable;
  *hab*, *is*, *nich* are not), and English loanwords where a German word
  exists. Readable is plain, not spoken.

**Literal (Wörtlich, OWB-L).** Follows the Greek order and wording where
German allows; keeps participles as clauses or participial phrases, the
Greek's repetitions (*und ... und ...*), *siehe* for *idou*, and the
historic present (*Jesus sagt*) where the English Literal keeps it. Words
German needs but the Greek lacks go in [square brackets]. What German
grammar requires is not bracketed: articles, the verb *sein* in a nominal
sentence, *es* as a dummy subject, and the auxiliaries of compound tenses.
Literal may read stiffly; it must not be wrong German.

**Balanced (Ausgewogen, OWB-B).** Careful written German, the register of a
good public reading in church or of a serious newspaper. Tracks the Greek
closely; no brackets; *siehe* becomes *da*, *seht* or nothing, as the
sentence needs. Narrative is in the simple past (*Präteritum*: *er ging*,
*sie sagten*), speech in the tense a speaker would use. Church words stay
where they are the living word for the thing (*Gnade*, *Reich Gottes*,
*Hohepriester*, *Sabbat*).

**Readable (Verständlich, OWB-R).** Plain German for new and young readers
and for readers whose first language is not German: short sentences,
main clauses before subordinate ones, common words, few long compounds,
explained idioms, and what the context implies made explicit where the
English Readable does so, with a decision. Narrative stays in the simple
past for the common verbs (*war*, *hatte*, *ging*, *kam*, *sagte*) and may
use the perfect in speech. Avoid nominal style (*die Vergebung der Sünden
erlangen* becomes *Gott vergibt ihnen ihre Schuld*).

## 4. God, the Lord and the divine name

### God: *Gott*

- *theos* and *Elohim* (of the God of Israel) are **Gott** at every level,
  declined (*Gottes*, *Gott*, *Gott*). Without an article where German
  writes none (*Gott sagte*), *der Gott Israels*, *der lebendige Gott*.
- False gods: *Gott*, *Götter*, *Göttin*, *Götze* only where the Hebrew word
  is a contemptuous one (*elilim*) and the English says "idols".
- *El* compounds: *Gott, der Höchste* (*El Elyon*), *Gott, der Allmächtige*
  (*El Shaddai*), *der Allmächtige* (*Shaddai* alone), *der ewige Gott*
  (*El Olam*).

### Lord: *Herr*

- *kyrios* for God or for Jesus, and *Adonai*, are **der Herr** (*des Herrn,
  dem Herrn, den Herrn*) at every level. "The Lord Jesus" is *der Herr
  Jesus*. "Lord!" in address is *Herr!*.
- German capitalises every noun, so the English distinction between "Lord"
  and "lord" cannot be made by a capital. *kyrios* or *adon* for a human
  master is also *Herr* (*sein Herr*, *der Herr des Weinbergs*); a stranger
  addressed as *kyrie* is *Herr* too. Where a reader could take a human
  master for God, Balanced and Readable may say *Gutsherr*, *Besitzer*,
  *Hausherr* by context, with a decision.
- "my lord" from a subject to a king is *mein Herr und König* (L, B) or
  *Majestät* (R), by context (section 5).

### The divine name: *HERR* by default, *Jahwe* as the setting

- YHWH is `{{divine_name:der HERR|Jahwe}}` at every level, in capitals
  like the English "the LORD", the convention of every German Protestant
  Bible since Luther. **The article and the case ending go inside the
  span**, because *Jahwe* is a name and takes no article, as the French
  `{{divine_name:le SEIGNEUR|Yahvé}}` does:
  - nominative `{{divine_name:der HERR|Jahwe}}`, at the start of a sentence
    `{{divine_name:Der HERR|Jahwe}}`;
  - genitive `{{divine_name:des HERRN|Jahwes}}` (*das Wort des HERRN* /
    *das Wort Jahwes*);
  - dative `{{divine_name:dem HERRN|Jahwe}}`, accusative
    `{{divine_name:den HERRN|Jahwe}}`;
  - a preposition contracted with the article goes inside too:
    `{{divine_name:vom HERRN|von Jahwe}}`, `{{divine_name:zum HERRN|zu Jahwe}}`,
    `{{divine_name:beim HERRN|bei Jahwe}}`; an uncontracted preposition
    stays outside (`vor {{divine_name:dem HERRN|Jahwe}}`).
  - in address, with no article: `{{divine_name:HERR|Jahwe}}`.
- *Adonai YHWH* ("Lord GOD") is `{{divine_name:Gott, der HERR|Herr Jahwe}}`
  (genitive `{{divine_name:Gottes, des HERRN|des Herrn Jahwe}}`), the form
  German readers know for it, with the whole phrase in the span.
- *YHWH Elohim* (Genesis 2–3) is `{{divine_name:Gott, der HERR|Gott Jahwe}}`.
  "The LORD my God" is `{{divine_name:der HERR|Jahwe}}, mein Gott`; "the
  LORD your God" is `{{divine_name:der HERR|Jahwe}}, dein Gott` (singular)
  or `euer Gott` (plural).
- *YHWH tsevaot* is `{{divine_name:der HERR|Jahwe}} Zebaot` (L, B), the
  title German readers know; Readable says
  `{{divine_name:der HERR|Jahwe}}, der Herrscher über alle Mächte`, with a
  decision, where the English Readable explains the title. The spelling
  *Zebaot* is the Loccum one; *Zebaoth* is the older Luther spelling.
- The short form *Yah* is `{{divine_name:der HERR|Jah}}`; in *Hallelu Yah*
  it is *Halleluja*, with no span.
- *Jahwe* is the spelling German scholarship uses; *Jahweh* and *Jehova*
  are not used.
- In a New Testament quotation of the Old Testament the Greek has *kyrios*,
  so write *der Herr* and note the Hebrew original in a decision, as the
  English does (John 1:23).

### Pronouns for God: the `deity_pronoun` setting

German Bibles mostly write pronouns for God in lowercase, and a capital
*Sie*, *Ihr* and *Ihnen* already means the polite "you" in German. The
setting is still offered, because some German readers (and the pietist
tradition) write *Er*, *Ihm*, *Du*, *Dein* for God. The spans are written
lowercase first, as the validator requires, and the capital is the site's
default as in English (section 13 asks whether German should default to
lowercase instead).

- third person: `{{deity_pronoun:er|Er}}`, `{{deity_pronoun:ihn|Ihn}}`,
  `{{deity_pronoun:ihm|Ihm}}`, `{{deity_pronoun:sein|Sein}}` with its
  endings (`{{deity_pronoun:seine|Seine}}`, `{{deity_pronoun:seinen|Seinen}}`,
  `{{deity_pronoun:seinem|Seinem}}`, `{{deity_pronoun:seiner|Seiner}}`,
  `{{deity_pronoun:seines|Seines}}`);
- God or Jesus spoken to: `{{deity_pronoun:du|Du}}`, `{{deity_pronoun:dich|Dich}}`,
  `{{deity_pronoun:dir|Dir}}`, `{{deity_pronoun:dein|Dein}}` and its endings;
- God or Jesus speaking: `{{deity_pronoun:mein|Mein}}` and its endings,
  `{{deity_pronoun:mich|Mich}}`, `{{deity_pronoun:mir|Mir}}`, wherever the
  English has a span on "my" or "me"; *ich* takes **no span**, as English
  "I" takes none.
- Pronouns for the child Jesus follow German grammar: *das Kind* is
  neuter, so `{{deity_pronoun:es|Es}}` where the English spans "him"
  (Matthew 2:8); *ihm* in the dative.
- A pronoun at the start of a sentence is written plainly with its capital
  and no span, as in English.
- Never a span on *sie*, *ihr*, *ihnen* (they are not used for God), nor on
  reflexive *sich*.
- Put a span wherever the English has one for the same person. The English
  spans on "he/him/his" for figures in a parable stay out, as in English.

## 5. Address and speech

German marks the relation between speaker and hearer in *du* and *Sie*.
The Greek does not; these are wording choices, rendering decisions, never
meaning decisions.

- **No *Sie* in the Bible text.** Every German Bible has people say *du* to
  one person and *ihr* to several, kings and governors included, and the
  polite *Sie* would date the text to modern Germany. Respect is carried by
  titles (*Herr*, *mein Herr und König*, *Majestät*, *Exzellenz* for
  Festus and Felix at Readable, *Statthalter*) and by the verb, not by the
  pronoun. This holds at every level.
- **To God and to Jesus**: *du*, with the span (section 4).
- **"Woman"** (*gynai*) as an address: *Frau* at every level, which is
  respectful in German (John 2:4; 19:26). Not *Weib*.
- **"You" plural** is *ihr*, *euch*, *euer*. German distinguishes singular
  and plural as Greek does, so there is no `plural_you` setting.
- **Speech verbs**: *sagen* by default, *sprechen* where the sense is
  "speak, address", *antworten*, *fragen*, *rufen*, *befehlen* as the Greek
  has them. Literal keeps the Greek's *antwortete und sagte* (*er antwortete
  und sprach* is Luther and is avoided); Balanced and Readable say
  *antwortete*. *Reden* for an ongoing speech.
- **Brothers and sisters**: *adelphoi* meaning believers is
  `{{gender:Brüder und Schwestern|Brüder}}` at every level, as the English
  writes it. In address: `{{gender:liebe Brüder und Schwestern|liebe Brüder}}`.
  *Geschwister* is a reviewer's alternative for the inclusive option (shorter,
  common in free churches), and section 13 asks which to use.
- **Amen sayings**: *Amen, ich sage euch* (L, B); *Ich versichere euch* (R).

## 6. Names

- **Names follow the *Ökumenisches Verzeichnis der biblischen Eigennamen*
  (Loccumer Richtlinien, 1981)**, the shared spelling of the
  Einheitsübersetzung, Luther 2017, the Gute Nachricht and the BasisBibel,
  where it is established: *Jesus*, *Mose*, *Elija*, *Elischa*, *Jesaja*,
  *Hiskija*, *Noach*, *Batseba*, *Nazaret*, *Kafarnaum*, *Betlehem*,
  *Golgota*, *Getsemani*, *Betanien*. Where a form older than Loccum is
  still what readers say, keep it and record it in the glossary
  (*Johannes*, *Petrus*, *Jakobus*, *Matthäus*, *Thomas*, *Philippus*).
- **Book names** are those in `data/books.json` (Loccum): *Ijob*, *Kohelet*,
  *Ezechiel*, *Joël*, *Sacharja*, *Apostelgeschichte*, *Offenbarung*.
- Greek case endings are not reproduced: *Jesus*, genitive *Jesu* only at
  Literal in a fixed phrase (*im Namen Jesu*), otherwise *von Jesus*, *des
  Jesus* is not used.
- One form per person, from `docs/german-terms.md`. A drafter who needs a
  name not listed forms it by the Loccum rules, records it in a decision
  where it first appears and adds it to the glossary.

## 7. Words for the whole Bible

| Concept | German | Notes |
|---|---|---|
| *charis* grace | *Gnade* | R: *Gnade*, *Güte* by context. |
| *pistis*, *pisteuō* | *Glaube*, *glauben* | *Vertrauen* at R where the sense is trust. |
| *dikaiosynē* | *Gerechtigkeit* | R: *was vor Gott recht ist* where the English Readable explains it. |
| *metanoeō* | *umkehren* | Noun *Umkehr*. *Buße tun* only at L where the English Literal says "repent" in a fixed phrase, with a decision. |
| *euangelion* | *Evangelium* (L, B), *die gute Nachricht* (R) | |
| *basileia tou theou* | *das Reich Gottes* | *das Himmelreich* for Matthew's "kingdom of heaven" (B, R); *das Reich der Himmel* (L). |
| *huios tou anthrōpou* | *der Menschensohn* | L: *der Sohn des Menschen*. |
| *hamartia* | *Sünde* | |
| *pneuma hagion* | *der Heilige Geist* | |
| *ekklēsia* | *Gemeinde* | *Kirche* only where the English says "church" of the whole people. |
| *apostolos* | *Apostel* | |
| *mathētēs* | *Jünger*, *Jüngerin* | |
| *grammateus* | *Schriftgelehrter* | |
| *Pharisaios* / *Saddoukaios* | *Pharisäer* / *Sadduzäer* | |
| *telōnēs* | *Zolleinnehmer* | Luther's *Zöllner* is a reviewer's alternative. |
| *archiereus* | *Hohepriester*, plural *die Hohepriester* | Declined: *des Hohepriesters*, *dem Hohepriester*. |
| *sabbaton* | *Sabbat* | |
| *pascha* | *Passafest*, *Passa* | Lamb: *Passalamm*. |
| *hieron* / *naos* | *Tempel* / *Tempelhaus* (L, where the English distinguishes) | |
| *synagōgē* | *Synagoge* | |
| *daimonion* | *Dämon*, *böser Geist* | *unreiner Geist* for *pneuma akatharton*. |
| *sōtēria* | *Rettung* | *Heil* where the English says "salvation" in a fixed phrase. |
| *zōē aiōnios* | *ewiges Leben* | |
| *doxa* | *Herrlichkeit* | R: *Größe*, *Glanz* by context. |
| *agapē* | *Liebe* | |
| *eirēnē* | *Friede*, *Frieden* | Greeting: *Friede sei mit euch*. |

The glossary has the full list.

## 8. Reader settings in German

- **christos**: `{{christos:Christus|Messias}}` with the case inside the
  span: `{{christos:Christi|des Messias}}` (genitive),
  `Jesus {{christos:Christus|der Messias}}`, *Jesus Christus* as a name.
  Where the English writes the span, so does German.
- **gender**: as the English, with German options:
  `{{gender:Brüder und Schwestern|Brüder}}`, `{{gender:Kinder|Söhne}}`,
  `{{gender:Israeliten|Söhne Israels}}` (L keeps *Söhne Israels* as the
  default where the English Literal does), `{{gender:Menschen|Männer}}`,
  `{{gender:Kinder Gottes|Söhne Gottes}}`. When the word's gender changes the
  article or an adjective, the whole phrase goes in the span.
  Where the English spans *anthrōpos* (`{{gender:people|men}}`, "a person|man"),
  German *Mensch*, *Menschen* already means men and women alike and takes no
  span (*Menschenfischer*, *der Mensch lebt nicht nur von Brot*); say so in a
  decision the first time in a book.
- **divine_name** and **deity_pronoun**: section 4.
- **units**: metric by default with the original as the alternative,
  following `docs/adding-a-language.md` and the shared figures
  (`{{units:etwa 45 Meter|hundert Ellen}}`). German writes a decimal comma
  (*2,2 Liter*) and a space before the unit. Coins as wages, as the English
  does (`{{units:ein Tageslohn|ein Denar}}`).
- No `plural_you` or `god_term` setting.

## 9. Spelling, punctuation and typography

- **Quotation marks in content are straight** (`"` and `'`), like every
  language's content. The site shows German text with „…“ and ‚…‘
  (`scripts/build_site.py`, `german_quotes`), replacing one character with
  one so the red-letter and link ranges hold. Do not type „ “ ‚ ‘ into
  content.
- An apostrophe after a letter (*geht's*, *Jesus' Worte*) stays an
  apostrophe in display. Avoid an apostrophe at the start of a word.
- Speech is introduced with a colon: *Jesus sagte: "..."*. A speech
  interrupted by its verb of saying keeps two pairs of marks, as the English
  counts two quotations: *"Herr", sagte er, "..."*.
- Numbers: words for one to twelve and for round numbers in narrative,
  figures for large numbers; a thin space or a dot is not used in
  thousands below 10 000 (*5000*), a space above (*20 000*).
- References inside notes and decisions use the site's colon style
  (*Johannes 3:16*).

## 10. Grammar points that recur

- **Case after prepositions** with a span: the span holds the article, so
  the preposition's case must be right in both options
  (`mit {{divine_name:dem HERRN|Jahwe}}`).
- **Genitive**: Balanced and Readable prefer *von* over a chain of
  genitives (*das Haus von Davids Vater*, not *das Haus des Vaters
  Davids*), Literal keeps the genitive.
- **Participles**: Literal may keep an extended participle (*der vom Himmel
  herabgekommene*); Balanced uses a relative clause; Readable two
  sentences.
- **Gender-fair wording**: only through the `gender` setting where the
  English has one. No *Jünger\*innen* or *Jünger:innen* forms; *Jüngerinnen
  und Jünger* only where the Greek means both and the English says
  "disciples" of a mixed group with a span.

## 11. Poetry, headings and the Old Testament

- A psalm is set in lines with `\q `, following the Hebrew accents' division
  (`python3 scripts/poetry_lines.py` prints it), at every level.
- Headings and summaries follow the English record's, in German.
- Psalm superscriptions: *Ein Psalm Davids* (L, B), *Ein Lied von David*
  (R).

## 12. Drafting book by book

Before a book: run the `check-book-before-translating` skill. Then, per
chapter: draft L, B and R together from the Greek or Hebrew and the gloss;
check the quotation count against the English; add the rendering decisions;
run `python3 -m owb.validate content/<BOOK>/*.json`; at the end of a book,
run the overlap check (section 1) and list in the pull request the wording a
native reader should check first. One draft pull request per book or half
book.

In the Synoptic parallels, keep the wording of the Matthew passage where the
Greek is the same, and differ where the Greek differs.

## 13. Defaults for the founder to confirm

1. **YHWH**: `{{divine_name:der HERR|Jahwe}}`, with article and case inside
   the span; *Gott, der HERR* for *Adonai YHWH*; *der HERR Zebaot*.
2. **Pronouns for God**: spans on *er/du* and their forms with the capital
   as the default, like English. German Bibles mostly print lowercase; the
   founder may prefer lowercase as the German default, which needs the
   setting's default to differ by language.
3. **No *Sie*** in the text; *du* and *ihr* throughout, respect by title.
4. **Brothers**: `{{gender:Brüder und Schwestern|Brüder}}`, or
   *Geschwister* as the inclusive option.
5. **Repent**: *umkehren* at every level, *Buße tun* only at Literal in a
   fixed phrase.
6. **Tax collector**: *Zolleinnehmer* rather than Luther's *Zöllner*.
7. **Christ**: `{{christos:Christus|Messias}}`.
8. **Names**: Loccum, with the older forms kept where readers use them.
9. **Level names**: *Wörtlich*, *Ausgewogen*, *Verständlich*.

## 14. Status

A German rendering added to a record does not change its status. Nothing is
marked reviewed by an AI.

## 15. Search

German is indexed with the Postgres German Snowball stemmer and `unaccent`
(`owb_german`, translation migration 0023), so *Gnade* finds *gnädig* only
where the stems agree, and *Jünger* finds *Junger*. Long compounds are one
word to search (*Menschensohn* does not find *Sohn*), so keep the glossary's
spelling of a compound throughout.
