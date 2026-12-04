# Dutch style guide

How Open Word Bible drafts Dutch (Nederlands, code `nl`). It builds on
`docs/english-style.md`, which still covers everything that is not about
wording: sources, one record per sentence, the three levels, decisions and
status. It also builds on each book's terms notes (`docs/john-terms.md` and
the others), whose book-wide choices hold in Dutch unless this file says
otherwise. `docs/dutch-terms.md` is the glossary of recurring terms and
names. Where this file and the founder's Translation Charter disagree, the
Charter wins; fix this file.

**Status: drafting brief, awaiting a native Dutch reviewer.** The whole
Bible is to be drafted in Dutch from this file, the Gospels first, then
Acts to Revelation, then the Old Testament. Every choice below is **the rule
drafters follow**, book by book, without re-deciding it; a drafter who
thinks a rule is wrong for a passage follows it anyway and says so in a
rendering decision marked uncertain. Section 13 lists the choices that
decide the most verses, for the founder and a native reviewer (one from the
Netherlands and one from Flanders, ideally) to confirm or change once.

Dutch is a reading language (`nl` in `data/languages.json`, with the other
files `docs/adding-a-language.md` lists), so the validator accepts an `nl`
rendering. Every Dutch record is `ai_draft`.

## 1. Sources and independence

- Translate from the Greek (and the Hebrew), never from the English. The
  English renderings and the literal gloss show how a sentence was read; the
  meaning decisions say what it means. Dutch says that meaning in its own
  way.
- **Never reproduce the wording of a copyrighted Dutch Bible.** Under
  copyright, and the versions readers know best: the *Nieuwe Bijbelvertaling*
  (NBV, 2004, and NBV21, 2021, Nederlands-Vlaams Bijbelgenootschap), the
  *Herziene Statenvertaling* (HSV, 2010), the NBG-vertaling of 1951, the
  *Willibrordvertaling* (1975, 1995, 2012), *Groot Nieuws Bijbel*, *Bijbel
  in Gewone Taal* (BGT, 2014), *Het Boek*, the *Basisbijbel*, the *Naardense
  Bijbel* and the *Telos* and *Leidse* vertalingen. In the public domain:
  the *Statenvertaling* (1637, in its 1888 spelling and the later
  editions without new wording) and the Leidse vertaling of 1912–1914. They
  are older Dutch than this file asks for (section 3).
- The Statenvertaling's wording is in the language itself: *Want alzo
  lief heeft God de wereld gehad*, *De HEERE is mijn Herder*, *Weest niet
  bevreesd*. Familiar verses pull drafts toward the NBV21 and the HSV.
  Draft from the Greek and the gloss, then **compare every well-known verse
  with them and rewrite any sentence that matches either for more than a
  short common phrase.** A short common phrase is a term or a fixed
  collocation that any Dutch Christian would use (*het koninkrijk van God*,
  *de Mensenzoon*, *vergeving van zonden*, *de heilige Geest*, *vrede zij
  met jullie*), not a clause.
- **Overlap check.** Each book's pull request runs `scripts/ngram_overlap.py`
  against the public-domain Statenvertaling, as the Arabic drafts are
  checked against Van Dyck, and reports the longest shared runs; a run of
  more than five or six words outside a fixed phrase is rewritten. The
  copyrighted versions are compared by hand for the famous passages in the
  reviewer checklist.
- The conventional forms of names, the names of the books and the church's
  shared vocabulary (sections 6–8) are not wording and may be used.
- Reference Bibles in any language are for comparison and review only,
  never the basis for Open Word Bible wording.
- Never type Greek or Hebrew. A Greek or Hebrew word quoted in a decision is
  copied from the record's source text or from MACULA. **(checked)**

## 2. The record

- Add `"nl": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required. **(checked)**
- Keep the `\v N ` verse markers exactly where the English has them, and the
  `\q ` line breaks of poetry (section 11), in every Dutch level. Dutch puts
  the finite verb second in a main clause and last in a subordinate one, so
  a verse's content sometimes wants to cross a marker; keep it inside its
  verse where Dutch allows, and where it must cross, say so in a
  `word_order` decision.
- The meaning decisions are shared: do not change them. Dutch needs only its
  own rendering decisions, with ids `r-nl-1`, `r-nl-2`, ... counted from 1
  in each record, `"layer": "rendering"`, `"language": "nl"`, the `levels`
  they apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative).
- Decision text (`choice`, `alternatives`, `reason`) is in **English**, like
  the other languages' decisions; the Dutch words under discussion are
  quoted in it ("\"tot inkeer komen\" rather than \"zich bekeren\""). The
  site tells Dutch readers that notes are in English for now.
- Write a Dutch rendering decision where Dutch had to choose and a reader
  might ask why: a word chosen against the familiar church word, a form of
  address, a setting span that differs from the English one, a Netherlands
  or Flemish preference, or a term settled here for the whole book (once,
  where it first appears in a passage). Do not repeat the English rendering
  decisions. Typical density: zero to two per sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language, so each Dutch level opens and closes the same quotations,
  in the same order, as the English one.

## 3. The three levels in Dutch

The level names on the site are **Letterlijk** (Literal), **Evenwichtig**
(Balanced) and **Begrijpelijk** (Readable).

The language is **standard Dutch** (*Standaardnederlands*), in the spelling
of the *Woordenlijst Nederlandse Taal* (the Groene Boekje, 2015 and its
online updates), readable in the Netherlands, Flanders and Suriname. Where
the Netherlands and Flanders differ, choose the word both understand
(*nu*, not *nu eenmaal* or *amai*; *veel*, not *heel wat* or *een boel*).
Two registers are avoided at every level:

- **Statenvertaling Dutch and Bible archaisms**: *gij*, *u* as the
  pronoun between people, *alzo*, *voorwaar*, *ziet*, *hetwelk*, *dewijl*,
  *opdat* outside Literal, case endings (*des Heeren*, *den mensch*,
  *ter aarde*) outside fixed phrases (*ter wille van*, *ten slotte*),
  *het geschiedde*, *en hij zeide*, *vrouwe*, and the inverted *en*
  clause.
- **Colloquial Dutch**: *ff*, *gewoon* as a filler, *zeg maar*, *heel erg*
  piled up, *gaaf*, *ze* as a stressed pronoun for "they" when a subject
  must be clear, *hun* as a subject (*hun hebben*), English loanwords
  where a Dutch word exists. Readable is plain, not spoken.

**Literal (Letterlijk, OWB-L).** Follows the Greek order and wording where
Dutch allows; keeps participles as clauses, the Greek's repetitions (*en
... en ...*), *zie* for *idou*, and the historic present (*Jezus zegt*)
where the English Literal keeps it. Words Dutch needs but the Greek lacks
go in [square brackets]. What Dutch grammar requires is not bracketed:
articles, *zijn* in a nominal sentence, *er* and *het* as dummy subjects,
and the auxiliaries of compound tenses. Literal may read stiffly; it must
not be wrong Dutch.

**Balanced (Evenwichtig, OWB-B).** Careful written Dutch, the register of a
good public reading in church or of a serious newspaper. Tracks the Greek
closely; no brackets; *zie* becomes *kijk*, *toen* or nothing, as the
sentence needs. Narrative is in the simple past (*hij ging*, *ze zeiden*).
Church words stay where they are the living word for the thing (*genade*,
*koninkrijk van God*, *hogepriester*, *sabbat*).

**Readable (Begrijpelijk, OWB-R).** Plain Dutch for new and young readers
and for readers whose first language is not Dutch: short sentences, main
clauses before subordinate ones, common words, explained idioms, and what
the context implies made explicit where the English Readable does so, with
a decision. Avoid nominal style (*vergeving van zonden ontvangen* becomes
*God vergeeft wat ze verkeerd gedaan hebben*).

## 4. God, the Lord and the divine name

### God: *God*

- *theos* and *Elohim* (of the God of Israel) are **God** at every level,
  without an article where Dutch writes none. A false god: *god*, *goden*,
  *godin*; *afgod* only where the Hebrew word is a contemptuous one and the
  English says "idols".
- *El* compounds: *God, de Allerhoogste* (*El Elyon*), *God, de Almachtige*
  (*El Shaddai*), *de Almachtige* (*Shaddai* alone), *de eeuwige God* (*El
  Olam*).

### Lord: *Heer*

- *kyrios* for God or for Jesus, and *Adonai*, are **de Heer** at every
  level. "The Lord Jesus" is *de Heer Jezus*. "Lord!" in address is *Heer!*.
- *kyrios* or *adon* for a human master is **heer** in lowercase (*zijn
  heer*, *de eigenaar van de wijngaard* where the English says "owner"); a
  stranger addressed as *kyrie* is *heer* (*Heer* only at the start of the
  sentence). Where it is unclear whether a speaker means "Lord" or "sir"
  (John 4; 9:36), follow the English choice and its decision.
- "my lord" from a subject to a king is *mijn heer en koning* (L, B) or
  *majesteit* (R), by context.

### The divine name: *HEER* by default, *Jahwe* as the setting

- YHWH is `{{divine_name:de HEER|Jahwe}}` at every level, in capitals like
  the English "the LORD", as Dutch Protestant Bibles print it. **The article
  goes inside the span**, because *Jahwe* is a name and takes no article,
  as the French `{{divine_name:le SEIGNEUR|Yahvé}}` does. At the start of a
  sentence `{{divine_name:De HEER|Jahwe}}`; in address, with no article,
  `{{divine_name:HEER|Jahwe}}`. Prepositions stay outside (*van
  {{divine_name:de HEER|Jahwe}}*, *tot {{divine_name:de HEER|Jahwe}}*); the
  possessive *'s* is not used with the name.
- *HEER* is the modern spelling; the Statenvertaling's *HEERE* is not used.
- *Adonai YHWH* ("Lord GOD") is `{{divine_name:God, de HEER|Heer Jahwe}}`,
  with the whole phrase in the span.
- *YHWH Elohim* (Genesis 2–3) is `{{divine_name:God, de HEER|God Jahwe}}`.
  "The LORD my God" is `{{divine_name:de HEER|Jahwe}}, mijn God`; "the
  LORD your God" is `{{divine_name:de HEER|Jahwe}}, jouw God` (singular) or
  `jullie God` (plural).
- *YHWH tsevaot* is `{{divine_name:de HEER|Jahwe}} van de hemelse machten`
  (L, B, the hosts as the powers of heaven) and
  `{{divine_name:de HEER|Jahwe}}, de machtige` (R), with a decision; the
  older *HEER der heerscharen* is a reviewer's alternative (section 13).
- The short form *Yah* is `{{divine_name:de HEER|Jah}}`; in *Hallelu Yah*
  it is *halleluja*, with no span.
- *Jahwe* is the spelling Dutch scholarship and the Willibrordvertaling
  used; *Jehova* is not used.
- In a New Testament quotation of the Old Testament the Greek has *kyrios*,
  so write *de Heer* and note the Hebrew original in a decision, as the
  English does (John 1:23).

### Pronouns for God: the `deity_pronoun` setting

The Statenvertaling and the HSV capitalise pronouns for God (*Hij*, *Hem*,
*Zijn*, *U*, *Uw*); the NBV does not. The setting carries the difference,
lowercase first in the span, with the capital as the site's default as in
English:

- third person: `{{deity_pronoun:hij|Hij}}`, `{{deity_pronoun:hem|Hem}}`,
  `{{deity_pronoun:zijn|Zijn}}`;
- God or Jesus spoken to: `{{deity_pronoun:u|U}}`, `{{deity_pronoun:uw|Uw}}`
  (people speak to God with *u*, section 5);
- God or Jesus speaking: `{{deity_pronoun:mijn|Mijn}}`, `{{deity_pronoun:mij|Mij}}`
  wherever the English has a span on "my" or "me"; *ik* takes **no span**,
  as English "I" takes none;
- the child Jesus as *het kind* takes `{{deity_pronoun:het|Het}}` where the
  English spans "him" (Matthew 2:8);
- the unstressed forms *ie*, *'m* and *z'n* are never used for God.
- A pronoun at the start of a sentence is written plainly with its capital
  and no span, as in English.
- Put a span wherever the English has one for the same person. The English
  spans on "he/him/his" for figures in a parable stay out.

## 5. Address and speech

Dutch marks the relation between speaker and hearer in *jij* and *u*. The
Greek does not; these are wording choices, rendering decisions, never
meaning decisions. They hold through a book so a scene does not change
relationship from verse to verse.

- **People to God and to Jesus**: *u* and *uw*, with the span (section 4),
  at every level, from disciples, petitioners and opponents alike. This is
  how Dutch Christians pray, in every church.
- **God and Jesus to people**: *jij*, *je*, *jou*, *jouw* (singular),
  *jullie* (plural), at every level.
- **People to each other**: *jij* and *jullie* between equals, in families
  and to those below; *u* to a king, a governor, a high priest and from a
  slave to a master, at Balanced and Readable; Literal uses *u* in the same
  places (Dutch has no neutral way to speak to a king). Choose once per
  speaker in a scene and keep it.
- **"Woman"** (*gynai*) as an address: *vrouw* at Literal, with a decision;
  at Balanced and Readable the address is dropped or rephrased (*moeder*
  to Mary in John 19:26 is not used, since the Greek is not "mother"), as
  the English Readable does.
- **"You" plural** is *jullie*. Dutch distinguishes singular and plural as
  Greek does, so there is no `plural_you` setting. *Gij* is not used.
- **Brothers and sisters**: *adelphoi* meaning believers is
  `{{gender:broeders en zusters|broeders}}` at every level. In address:
  `{{gender:broeders en zusters|broeders}}` alone, *lieve* or *beste* only
  where the Greek has *agapētoi*.
- **Speech verbs**: *zeggen* by default, *spreken*, *antwoorden*, *vragen*,
  *roepen*, *bevelen* as the Greek has them. Literal keeps *antwoordde en
  zei*; Balanced and Readable say *antwoordde*.
- **Amen sayings**: *Amen, ik zeg jullie* (L, B); *Ik zeg jullie echt*
  (R).

## 6. Names

- **Names follow the NBV21 spelling**, which is the shared spelling of the
  Dutch churches (Protestant and Catholic) and of Dutch schools: *Jezus*,
  *Mozes*, *Elia*, *Elisa*, *Jesaja*, *Hizkia*, *Noach*, *Batseba*,
  *Nazaret*, *Kafarnaüm*, *Betlehem*, *Golgota*, *Getsemane*, *Betanië*,
  *Matteüs*, *Tomas*, *Filippus*. Name forms are conventions, not wording,
  and may be used.
- **Book names** are those in `data/books.json`: *Rechters*, *Prediker*,
  *Matteüs*, *Marcus*, *Lucas*, *Handelingen*, *Openbaring*.
- The trema is kept where the spelling has it (*Israël*, *Kaïn*,
  *Kafarnaüm*, *farizeeën*).
- One form per person, from `docs/dutch-terms.md`. A drafter who needs a
  name not listed forms it by the NBV21 rules, records it in a decision
  where it first appears and adds it to the glossary.

## 7. Words for the whole Bible

| Concept | Dutch | Notes |
|---|---|---|
| *charis* grace | *genade* | R: *goedheid*, *liefde* by context. |
| *pistis*, *pisteuō* | *geloof*, *geloven* | *vertrouwen* at R where the sense is trust. |
| *dikaiosynē* | *gerechtigheid* | R: *wat goed is in Gods ogen* where the English Readable explains it. |
| *metanoeō* | *tot inkeer komen* | L: *zich bekeren*, with a decision. Noun *inkeer*, *bekering* (L). |
| *euangelion* | *evangelie* (L, B), *goed nieuws* (R) | |
| *basileia tou theou* | *het koninkrijk van God* | Matthew's "kingdom of heaven": *het koninkrijk van de hemel* (L, B), *het koninkrijk van God* (R, with a decision, as the English Readable). |
| *huios tou anthrōpou* | *de Mensenzoon* | L: *de Zoon van de mens*. |
| *hamartia* | *zonde* | |
| *pneuma hagion* | *de heilige Geest* | |
| *ekklēsia* | *gemeente* | *kerk* only where the English says "church" of the whole people. |
| *mathētēs* | *leerling* | Not *discipel*. |
| *grammateus* | *schriftgeleerde* | |
| *Pharisaios* / *Saddoukaios* | *farizeeër* / *sadduceeër* | Lowercase, as the Woordenlijst writes them. |
| *telōnēs* | *tollenaar* | |
| *archiereus* | *hogepriester* | |
| *sabbaton* | *sabbat* | |
| *pascha* | *Pesach*, *pesachmaal* | |
| *hieron* / *naos* | *tempel* / *heiligdom* (L, where the English distinguishes) | |
| *synagōgē* | *synagoge* | |
| *daimonion* | *demon*, *boze geest* | *onreine geest* for *pneuma akatharton*. |
| *sōtēria* | *redding* | *heil* in a fixed phrase. |
| *zōē aiōnios* | *eeuwig leven* | |
| *doxa* | *luister*, *majesteit*, *glorie* by context | R: *grootheid*. |
| *agapē* | *liefde* | |
| *eirēnē* | *vrede* | |

The glossary has the full list.

## 8. Reader settings in Dutch

- **christos**: `{{christos:Christus|Messias}}`; with an article
  `{{christos:Christus|de Messias}}`, *Jezus Christus* as a name and
  `Jezus {{christos:Christus|de Messias}}`. Where the English writes the
  span, so does Dutch.
- **gender**: as the English, with Dutch options:
  `{{gender:broeders en zusters|broeders}}`, `{{gender:kinderen|zonen}}`,
  `{{gender:Israëlieten|zonen van Israël}}`, `{{gender:mensen|mannen}}`,
  `{{gender:kinderen van God|zonen van God}}`.
  Where the English spans *anthrōpos* (`{{gender:people|men}}`), Dutch *mens*,
  *mensen* already means men and women alike and takes no span (*vissers van
  mensen*); say so in a decision the first time in a book.
- **divine_name** and **deity_pronoun**: section 4.
- **units**: metric by default with the original as the alternative,
  following `docs/adding-a-language.md` and the shared figures
  (`{{units:zo'n 45 meter|honderd el}}`). Dutch writes a decimal comma
  (*2,2 liter*). Coins as wages (`{{units:een dagloon|een denarie}}`).
- No `plural_you` or `god_term` setting.

## 9. Spelling, punctuation and typography

- **Quotation marks in content are straight** (`"` for speech, `'` for
  speech inside speech). The site curls them (“…” and ‘…’).
- **Elision apostrophes are typed as ’ (U+2019)**: *’s morgens*, *’t*,
  *zo’n*, *z’n*, *m’n*. A straight `'` after a space is read as an opening
  single quotation mark by the markup, so *'s morgens* typed straight would
  break the quotation count. Better still, avoid them: *’s morgens* is
  *in de ochtend* at Readable, and *z’n*, *m’n* are not written in the
  text at all (*zijn*, *mijn*).
- The plural and possessive apostrophe after a letter (*Jezus’ woorden*,
  *auto's*) are typed straight; they are after a letter and stay
  apostrophes.
- Speech is introduced with a colon: *Jezus zei: "..."*. A speech
  interrupted by its verb of saying keeps two pairs of marks, as the English
  counts two quotations: *"Heer," zei hij, "..."*.
- References inside notes and decisions use the site's colon style
  (*Johannes 3:16*).

## 10. Grammar points that recur

- **Er** constructions: Literal keeps the Greek's subject first where
  Dutch allows; Balanced and Readable use *er* where Dutch needs it (*Er
  was een man*).
- **Diminutives** (*kindje*, *huisje*) only where the Greek has a
  diminutive with that sense and the English renders it.
- **Gender-fair wording**: only through the `gender` setting where the
  English has one.

## 11. Poetry, headings and the Old Testament

- A psalm is set in lines with `\q `, following the Hebrew accents' division
  (`python3 scripts/poetry_lines.py` prints it), at every level.
- Headings and summaries follow the English record's, in Dutch.
- Psalm superscriptions: *Een psalm van David* at every level.

## 12. Drafting book by book

Before a book: run the `check-book-before-translating` skill. Then, per
chapter: draft L, B and R together from the Greek or Hebrew and the gloss;
check the quotation count against the English; add the rendering decisions;
run `python3 -m owb.validate content/<BOOK>/*.json`; at the end of a book,
run the overlap check (section 1) and list in the pull request the wording a
native reader should check first. One draft pull request per book or half
book. German and Dutch are drafted together, chapter by chapter, but each
from the source, not one from the other.

In the Synoptic parallels, keep the wording of the Matthew passage where the
Greek is the same, and differ where the Greek differs.

## 13. Defaults for the founder to confirm

1. **YHWH**: `{{divine_name:de HEER|Jahwe}}`, with the article inside the
   span; *God, de HEER* for *Adonai YHWH*.
2. ***YHWH tsevaot***: *de HEER van de hemelse machten*, or the older *HEER
   der heerscharen*, or NBV-like phrasing the reviewer chooses.
3. **Pronouns for God**: spans with the capital as the default (*Hij*,
   *U*), like English and the HSV.
4. **Address**: *u* to God and Jesus from everyone; *jij*/*jullie* from God
   and Jesus; *u* to kings and masters.
5. **Brothers**: `{{gender:broeders en zusters|broeders}}`.
6. **Repent**: *tot inkeer komen* (B, R), *zich bekeren* (L).
7. **Disciple**: *leerling*.
8. **Christ**: `{{christos:Christus|Messias}}`.
9. **Names**: NBV21 spelling.
10. **Level names**: *Letterlijk*, *Evenwichtig*, *Begrijpelijk*.

## 14. Status

A Dutch rendering added to a record does not change its status. Nothing is
marked reviewed by an AI.

## 15. Search

Dutch is indexed with the Postgres Dutch Snowball stemmer and `unaccent`
(`owb_dutch`, translation migration 0023), so *Israël* finds *Israel*.
Compounds are one word to search (*Mensenzoon* does not find *zoon*), so
keep the glossary's spelling of a compound throughout.
