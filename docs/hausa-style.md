# Hausa style guide

How Open Word Bible drafts Hausa (*Hausa*, code `ha`). It builds on
`docs/english-style.md`, which still covers everything that is not about
wording: sources, one record per sentence, the three levels, decisions and
status. It also builds on each book's terms notes (`docs/john-terms.md` and
the others), whose book-wide choices hold in Hausa unless this file says
otherwise. `docs/hausa-terms.md` is the glossary of recurring terms and
names, growing book by book from the Gospels. Where this file and the
founder's Translation Charter disagree, the Charter wins; fix this file.

**Status: drafting brief, awaiting a native Hausa reviewer.** Every choice
below is **the rule drafters follow**, book by book, without re-deciding it.
A drafter who thinks a rule is wrong for a passage follows it anyway and
says so in a rendering decision marked uncertain. Section 15 lists the
choices that decide the most verses, for the founder and a native reviewer
to confirm or change once; a change is made here and then carried through
every book drafted under the old rule.

**Which Hausa.** `ha` is standard Hausa as it is written in Nigeria, in the
Latin script (*boko*): the Kano-based standard of the press, the radio
services, schoolbooks and the churches of northern Nigeria, read across
Niger, Ghana, Cameroon and Chad as well. Hausa in Arabic script (*ajami*)
would be a separate edition; it is not drafted. Niger's spelling (ƴ for
ʼy) is not used (section 10).

Hausa becomes a reading language (`ha` in `data/languages.json`, with the
other files `docs/adding-a-language.md` lists) in its own pull request;
from then on the validator accepts a `ha` rendering. The Gospels come
first (Matthew, Mark, Luke, John), one book per pull request. Every Hausa
record is `ai_draft`.

## Settled

- **How close the drafts may come to the Hausa Bibles** (the rule the
  founder set for Arabic, 2026-11-20, applied to Hausa). Literal rewrites
  any run of **10 or more words** shared with a comparison Bible, and any
  run in a well-known verse; shorter runs are allowed where the Greek or
  Hebrew word order leaves no other natural wording. Balanced and Readable
  have **no run of 7 or more**. Section 14, step 4, has the command that
  measures it.

## 1. Sources and independence

- Translate from the Greek (and the Hebrew), never from the English. The
  English renderings and the literal gloss show how a sentence was read;
  the meaning decisions say what it means. Hausa says that meaning in its
  own way.
- **The Hausa Bibles.** Three are read in the churches, and all are close
  kin in their key terms:
  - *Littafi Mai Tsarki* (Bible Society of Nigeria; New Testament 1880s
    onward, whole Bible 1932, revised since). Under copyright. Its wording
    is what most Hausa-speaking Christians know by heart (*Gama Allah ya
    yi ƙaunar duniya ...*).
  - *Sabon Rai Don Kowa* / the *Hausa Contemporary Bible* (Biblica), in
    modern Hausa. Biblica publishes an open edition (*Buɗaɗɗen Littafi Mai
    Tsarki, Sabon Rai Don Kowa*) on eBible.org under CC BY-SA 4.0. It is
    Open Word Bible's comparison Bible for Hausa, read through the shared
    eBible importer. ShareAlike cannot go into CC0, so **none of its
    wording may be copied**.
  - The *Littafi Mai-tsarki Unlocked Literal Bible* (eBible id `hauulb`),
    CC BY-SA 4.0: the same rule.
  Open Word Bible does not copy public-domain Bibles either: reference
  Bibles in any language are for comparison and review only, never the
  basis for its wording.
- Draft from the Greek or Hebrew and the gloss, then **compare with the
  comparison Bible and rewrite what is too close** (Settled, above). A
  short common phrase that any Hausa Christian would use (*mulkin Allah*,
  *Ɗan Mutum*, *Ruhu Mai Tsarki*, *ranar Asabar*, *rai madawwami*) is a
  term, not copied wording.
- The conventional forms of names, the names of the books and the church's
  shared vocabulary (sections 6 and 7) are not wording and may be used.
- **Islamic vocabulary is shared vocabulary.** Hausa took much of its
  religious vocabulary from Arabic through Islam, and the Hausa Bibles use
  it too: *Allah*, *annabi*, *manzo*, *malaʼiku*, *addu'a* (written
  *adduʼa*), *Attaura*, *Zabura*, *Linjila*, *Shaiɗan*, *Iblis*, *aljanu*,
  *hadaya*, *salla*, *azumi*, *zakka*. Use the Bible's words where they are
  the living Hausa words for the thing (section 9).
- Never type Greek or Hebrew. A Greek or Hebrew word quoted in a decision
  is copied from the record's source text or from MACULA. **(checked)**

## 2. The record

- Add `"ha": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required. **(checked)**
- Keep the `\v N ` verse markers exactly where the English has them, and
  the `\q ` line breaks of poetry (section 12), in every Hausa level.
  Hausa is subject–verb–object, like English and the Greek narrative, so a
  verse's content seldom has to cross a marker. Where it must, say so in a
  `word_order` decision.
- The meaning decisions are shared: do not change them. Hausa needs only
  its own rendering decisions, with ids `r-ha-1`, `r-ha-2`, ... counted from
  1 in each record, `"layer": "rendering"`, `"language": "ha"`, the `levels`
  they apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative).
- Decision text (`choice`, `alternatives`, `reason`) is in **English**,
  like the other languages' decisions; the Hausa words under discussion are
  quoted in it ("\"bangaskiya\" rather than \"imani\""). The site tells
  Hausa readers that notes are in English for now.
- Write a Hausa rendering decision where Hausa had to choose and a reader
  might ask why: a word chosen against a familiar church alternative, the
  gender of a "you" the Greek leaves open (section 5), a setting span that
  differs from the English one, or a term settled here for the whole book
  (once, where it first appears in a passage). Do not repeat the English
  rendering decisions. Typical density: zero to two per sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language, so each Hausa level opens and closes the same
  quotations, in the same order, as the English one, with the same marks:
  straight `"` outside and `'` inside (section 10).

## 3. The three levels in Hausa

The level names on the site are **Kalma da kalma** (Literal),
**Daidaitacce** (Balanced) and **Mai sauƙin karatu** (Readable).

The language is **standard modern Hausa** as written in Nigeria: the
spelling of the Kano standard (as in Newman's and Bargery's dictionaries
and the Hausa press), with the hooked letters and the apostrophe letter
(section 10). Tone and vowel length are not marked. Two registers are
avoided at every level:

- **Old Bible Hausa**: wording that only the 1932 Bible uses, its long
  chains of *sai ... sai ...*, and archaic forms readers meet nowhere else.
  A familiar church word is not archaic (section 7).
- **Street and mixed Hausa**: English words where Hausa has its own (*amma*
  is Hausa; *but*, *so*, *actually* are not), and spoken contractions.
  Readable is plain, not spoken.

**Literal (Kalma da kalma, OWB-L).** Follows the Greek or Hebrew order and
wording where Hausa allows; keeps participles as clauses (*da ya ...*,
*bayan ya ...*), genitives as the linked noun (*ɗan Dawuda*, *maganar
Allah*), the source's repetitions (*kuma ... kuma ...*), and the source's
connectives. Words Hausa needs but the source lacks go in [square
brackets]. What Hausa grammar requires is not bracketed: the person–aspect
pronouns (*ya*, *suka*, *yana*, *zai*), the linker *-n* / *-r* and *na* /
*ta*, the plural of a noun, and the object or possessive pronoun a Hausa
verb needs. Literal may read stiffly; it must not be wrong Hausa.

**Balanced (Daidaitacce, OWB-B).** Careful written Hausa, the register of
a good public reading in church or of the BBC's Hausa service. Tracks the
source closely; no brackets. Uses the relative completive (*da ya zo*,
*sa'ad da suka ji*, written *saʼad da*) for a narrative's background and
the general completive for its events, as Hausa narrative does.

**Readable (Mai sauƙin karatu, OWB-R).** Plain Hausa for new and young
readers and for those whose first language is another language of northern
Nigeria or Niger (Fulfulde, Kanuri, Tiv, Nupe, Zarma ...): short
sentences, common words, explained idioms, and what the context implies
made explicit where the English Readable does so, with a decision.

## 4. God, the Lord and the divine name

### God: *Allah*

*Allah* at every level, as in every Hausa Bible and in Hausa speech. It
needs no article; "the God of Israel" is *Allahn Israʼila* (linker *-n*).
A god or the gods of the nations: *allah*, plural *alloli*; an idol:
*gunki*, plural *gumaka*.

### Lord: *Ubangiji*

*Ubangiji* for κύριος used of God or of Jesus. A human master or owner is
*ubangiji* in lower case where the sense is "owner" (Luke 19:33) and
*maigida* or *shugaba* where the sense is a household's or a servant's
master (Matthew 24:45-50). In address to Jesus: *Ubangiji* at every level
(the English "Lord" or "Sir" decides; "Sir" is *Ranka ya daɗe* at Readable
only where the English Readable has "Sir").

### The divine name: *UBANGIJI* by default, *Yahweh* as the setting

In the Old Testament, the divine name is
`{{divine_name:UBANGIJI|Yahweh}}`, in capitals like the English, as the
Hausa Bibles print it. Hausa words are not inflected for case, so the span
holds the name alone; a linker that joins it goes outside the span only
where the word stays the same (*Mala'ikan*, written *Malaʼikan*,
`{{divine_name:UBANGIJI|Yahweh}}`). Where the English has no span (the New
Testament's κύριος, including its quotations of the Old Testament), Hausa
has none: *Ubangiji*.

### Pronouns for God: no `deity_pronoun` spans

Hausa does not capitalise pronouns, and most of its pronouns are fused
with the verb's aspect (*ya zo*, *yana zuwa*, *zai zo*) or suffixed to a
noun (*sunansa*). The Hausa Bibles write them in lower case. Hausa
renderings have no `deity_pronoun` spans; the setting leaves Hausa as it
is (`scripts/settings_parity.py` records it).

## 5. Address and speech

- **"You" singular is gendered**: *kai* / *ka*, *kana*, *ka* (to a man);
  *ke* / *kin*, *kina*, *ki* (to a woman). Use the addressee's gender,
  which the Greek always shows by context. A "you" addressed to any
  reader, or to a person unnamed ("if anyone ... you"), is masculine, as
  Hausa uses it generically.
- **"You" plural**: *ku*, *kuna*, *kun*, *za ku*, whether the group is men,
  women or both.
- **God** is addressed in the singular (*Kai*, *ka*, *-nka*), as in the
  Lord's Prayer in every Hausa Bible: *a tsarkake sunanka*.
- **Jesus** is addressed in the singular by everyone, as people address him
  in the Greek; respect is carried by the words (*Ubangiji*, *Malam*), not
  by a plural.
- **Respect forms** (*Ranka ya daɗe*, *ranka shi daɗe*) are used where the
  English Readable has "Sir" or "Your Majesty", not as a default.
- **Brothers and sisters**: *ʼyanʼuwa* already means brothers and sisters
  (siblings, kin, fellow believers). Where the Greek ἀδελφοί addresses a
  mixed group, *ʼyanʼuwa* alone; *ʼyanʼuwa maza* only where the Greek means
  male siblings.
- **Verbs of speaking**: *ya ce*, *ya ce musu*, *ya amsa ya ce*. Hausa
  introduces direct speech after *ya ce,* with a comma, never with *cewa*
  before direct speech (*cewa* introduces reported speech: *ya ce musu
  cewa za ta zo*). Literal keeps the Greek's double verbs (*ya amsa ya
  ce*); Readable keeps one where the English Readable does.

## 6. Names

### Principles

- Use the forms of the Hausa Bibles, which most Hausa Christians know, and
  where Islam has the same person with an Arabic-derived Hausa name, the
  Bible form is usually the same name (*Ibrahim*, *Musa*, *Dawuda*,
  *Sulemanu*, *Yahaya* is the Muslim form of John, but the Bibles say
  *Yohanna*: use *Yohanna*).
- The glottal stop is written with ʼ (section 10): *Israʼila*,
  *Samaʼila*, *Kanʼana*.
- A person's name takes no article. A group is a plural of nationality in
  *-awa* / *-iyawa*: *Yahudawa*, *Farisiyawa*, *Sadukiyawa*, *Samariyawa*,
  *Romawa*.

### The common forms (Gospels)

| English | Hausa |
|---|---|
| Jesus | Yesu |
| Christ, Messiah | Almasihu |
| John (the Baptist; the apostle) | Yohanna (Yohanna Mai Baftisma) |
| Peter; Simon | Bitrus; Siman |
| Andrew | Andarawus |
| James | Yakubu |
| Philip | Filibus |
| Bartholomew | Bartalamawus |
| Thomas | Toma |
| Matthew | Matiyu |
| Thaddaeus | Taddawus |
| Judas Iscariot | Yahuza Iskariyoti |
| Mary; Joseph | Maryamu; Yusufu |
| Zechariah; Elizabeth | Zakariya; Alisabatu |
| Herod; Pilate | Hirudus; Bilatus |
| Caiaphas; Annas | Kayafa; Hanana |
| Lazarus; Martha | Liʼazaru; Marta |
| Nicodemus | Nikodimu |
| Abraham, Isaac, Jacob | Ibrahim, Ishaku, Yakubu |
| Moses, David, Solomon | Musa, Dawuda, Sulemanu |
| Elijah, Elisha, Isaiah, Jonah | Iliya, Elisha, Ishaya, Yona |
| Jerusalem; Bethlehem; Nazareth | Urushalima; Baitalami; Nazarat |
| Galilee; Judea; Samaria | Galili; Yahudiya; Samariya |
| Capernaum; Bethsaida; Bethany | Kafarnahum; Betsaida; Betanya |
| the Jordan; Egypt; Syria | Kogin Urdun; Masar; Suriya |
| the Jews; the Pharisees; the Sadducees | Yahudawa; Farisiyawa; Sadukiyawa |
| the Gentiles, the nations | alʼummai |

`docs/hausa-terms.md` keeps the full list as books are drafted.

## 7. Words for the whole Bible

These hold at every level unless a level says otherwise. Each is the word
of the Hausa churches, not a coinage.

| Greek / English | Hausa |
|---|---|
| βασιλεία τοῦ θεοῦ, kingdom of God | mulkin Allah |
| kingdom of heaven (Matthew) | Mulkin Sama |
| υἱὸς τοῦ ἀνθρώπου, Son of Man | Ɗan Mutum |
| Son of God | Ɗan Allah |
| Holy Spirit | Ruhu Mai Tsarki |
| εὐαγγέλιον, gospel, good news | bishara (L, B); labari mai daɗi (R, where the English R has "good news") |
| πίστις, faith; πιστεύω, believe | bangaskiya; ba da gaskiya (ga), gaskata |
| ἁμαρτία, sin | zunubi, plural zunubai |
| μετανοέω, repent | tuba |
| ἄφεσις, forgiveness | gafara; gafarta |
| σωτηρία, salvation; save | ceto; ceci |
| ζωὴ αἰώνιος, eternal life | rai madawwami |
| χάρις, grace | alheri |
| δόξα, glory | ɗaukaka |
| δικαιοσύνη, righteousness | adalci; righteous: mai adalci |
| ἀλήθεια, truth | gaskiya |
| ἀγάπη, love | ƙauna |
| εἰρήνη, peace | salama |
| σημεῖον, sign (John) | alama, plural alamu |
| βαπτίζω, baptise | yi baftisma |
| σταυρός, cross; crucify | gicciye; gicciye (verb) |
| ἀνάστασις, resurrection | tashin matattu |
| νόμος, the Law | Attaura (the Law of Moses); shariʼa (a law, a ruling) |
| the Prophets | Annabawa |
| γραμματεύς, scribe | malamin Attaura, plural malaman Attaura |
| ἀρχιερεύς, high priest; chief priests | babban firist; manyan firistoci |
| συναγωγή, synagogue | majamiʼa |
| ἱερόν, temple | Haikali |
| σάββατον, Sabbath | ranar Asabar |
| πάσχα, Passover | Idin Ƙetarewa |
| μαθητής, disciple | almajiri, plural almajirai |
| ἀπόστολος, apostle | manzo, plural manzanni |
| ἄγγελος, angel | malaʼika, plural malaʼiku |
| δαιμόνιον, demon; unclean spirit | aljani, plural aljanu; ruhu mai ƙazanta |
| Σατανᾶς; διάβολος | Shaiɗan; Iblis |
| ἀμήν (Truly I tell you) | Hakika ina gaya muku |
| ῥαββί, teacher (address) | Malam |
| τελώνης, tax collector | mai karɓar haraji |
| λεπρός, leper | kuturu |
| ἄρτος, bread | gurasa |
| οἶνος, wine | ruwan inabi |

## 8. Reader settings in Hausa

- **`divine_name`**: section 4; Old Testament only.
- **`christos`**: none. *Almasihu* is both the name "Christ" and the word
  "Messiah" in Hausa, as المسيح is in Arabic and ਮਸੀਹ in Punjabi, and the
  Hausa Bibles write *Yesu Almasihu*. Where the English has a `christos`
  span, Hausa writes *Almasihu* plainly; where the Greek uses the title
  (ὁ χριστός, "the Messiah"), Readable may say *Almasihu, Sarkin da Allah
  ya zaɓa* the first time in a passage, with a decision.
- **`deity_pronoun`**: none (section 4).
- **`gender`**: where the English has a gender span and Hausa wording
  differs, Hausa has one too: `{{gender:ʼyanʼuwa|ʼyanʼuwa maza}}` where the
  English offers "brothers and sisters | brothers", and
  `{{gender:ɗanʼuwansa ko ʼyarʼuwarsa|ɗanʼuwansa}}` for the singular. Where
  the Hausa word is already inclusive in both readings (*mutum*, *mutane*
  for ἄνθρωποι, *kowa*, *wanda*, *ɗa*, *ʼyaʼya*, and the generic masculine
  pronoun), Hausa has no span; a decision says so once in each passage.
- **`units`**: as the English, with Hausa figures: `{{units:kimanin mita
  90|kamu 200}}`, `{{units:kimanin kilomita 3|stadiya 25}}`; the figures of
  `docs/adding-a-language.md` section 10 for dry and liquid measures. The
  decimal mark is the point (2.2 lita).

## 9. Christian and Muslim vocabulary

Hausa-speaking Christians and Muslims share most religious words (section
1). A few are kept apart by the churches, and the drafts follow them:

- *Yesu*, not *Isa* (the Qurʼanic form).
- *Linjila* for the Gospel as a book; the message is *bishara*.
- *yi adduʼa* for "pray" (*salla* is the Muslim ritual prayer; use it only
  where a Jewish set prayer is meant and the English says "the hour of
  prayer" at Readable, with a decision).
- *Ruhu Mai Tsarki*, never *Ruhul Ƙudus*.
- *ikilisiya* for ἐκκλησία (not in the Gospels but Matthew 16:18 and
  18:17).

## 10. Spelling, punctuation and typography

- **The hooked letters** ɓ (U+0253), ɗ (U+0257), ƙ (U+0199) and their
  capitals Ɓ Ɗ Ƙ are written everywhere the word has them: *ɗa*, *ɓata*,
  *ƙasa*, *Ɗan Mutum*. Never *d*, *b*, *k* for them, and never look-alikes
  (đ, ƃ, ķ). **(checked: `owb/validate.py` FOREIGN_CHARACTERS)**
- **The apostrophe** (the glottal stop, and the glottalised *ʼy*) is
  **ʼ (U+02BC, MODIFIER LETTER APOSTROPHE)**, a letter: *Israʼila*,
  *maʼana*, *ʼyaʼya*, *ʼyanʼuwa*, *alʼumma*, *majamiʼa*, *malaʼiku*. Never
  `'` or `’` inside or at the start of a word: those are quotation marks to
  the red letters and the quotation checks (`owb/markup.py`), and a word
  starting with `'y` would open a quotation. Niger's ƴ is written *ʼy*.
  **(checked)**
- **Quotation marks**: straight `"` outside and `'` inside, then `"` again,
  as the English records; the site curls them.
- Punctuation as in English: full stop, comma, question mark, colon,
  semicolon; no space before `?` or `!`.
- **Capitals**: names, the first word of a sentence, *Allah*, *Ubangiji*,
  *Ruhu Mai Tsarki*, *Ɗan Mutum*, *Mulkin Sama*, *Haikali* (the temple in
  Jerusalem), *Attaura*. Pronouns are lower case (section 4).
- **Word division** follows the standard: the linker is joined (*ɗan
  Dawuda*, *maganar Allah*); possessive pronouns are joined (*sunansa*,
  *gidanta*, *Ubanmu*); the person–aspect pronouns are separate (*ya zo*,
  *suna zuwa*, *za mu tafi*); *da* and *na* are separate.
- **Numbers**: international digits; words for one to ten in running text
  (*mutum biyu*, *kwana uku*), digits for larger numbers, as Hausa
  newspapers do.

## 11. Grammar at each level

- **Narrative tense.** Events in the completive (*ya zo*, *suka tafi*);
  background and "when" clauses in the relative completive (*da ya zo*,
  *saʼad da suka ji*). The Greek historic present is completive at every
  level.
- **Participles.** Literal: *da ya ...* or *yana ...* clauses in the
  Greek order. Balanced: a finite clause where Hausa reads better. Readable:
  separate sentences.
- **Passive.** Hausa's impersonal *an* (*an haife shi*, *aka gicciye
  shi*) for the Greek passive where the agent is unnamed (including the
  divine passive), at every level; the agent is named only where the
  English Readable names it, with the meaning decision.
- **Genitive chains** are kept at Literal; Readable breaks a chain of more
  than two linked nouns.

## 12. Poetry, headings and the Old Testament

- Keep the `\q ` breaks where the English has them; a Hausa line may
  break at a different word, never across a verse marker.
- Headings and summaries (`data/headings/`, `data/summaries/`) get a Hausa
  entry in the pull request of their book.

## 12a. Recurring formulas

| English | Hausa |
|---|---|
| Truly, truly, I tell you | Hakika, hakika ina gaya muku |
| I am (John) | Ni ne |
| Whoever has ears, let him hear | Duk mai kunnen ji, ya ji |
| It is written | A rubuce yake cewa |
| that it might be fulfilled | domin abin da ... ya faɗa ya cika |
| Do not be afraid | Kada ku ji tsoro (ka, ki) |
| Peace be with you | Salama a gare ku |
| Woe to you | Kaiton ku |

## 13. Search

Search folds ʼ, ’ and ' together (`web/search.js`), so *Israʼila* is
found by *Isra'ila*. The hooked letters are their own letters: *ɗa* and
*da* are different words, and search keeps them apart. Postgres has no
Hausa stemmer: Hausa uses `owb_simple`.

## 14. Drafting book by book

1. Run the `check-book-before-translating` skill for the book and `ha`.
2. Draft each chapter: all three levels, the rendering decisions, and the
   book's headings and summary.
3. Validate (`python3 -m owb.validate content/<BOOK>/*.json`); run
   `scripts/check.sh --fast`.
4. **Measure the overlap** with the comparison Bible once it is imported
   (`scripts/ngram_overlap.py`), and rewrite every run over the limits in
   Settled.
5. Add the book's new names and terms to `docs/hausa-terms.md`.
6. One pull request per book.

## 15. Defaults for the founder to confirm

1. **Christ**: *Almasihu* at every level, with no `christos` span. The
   alternative is a span `{{christos:Kiristi|Almasihu}}`, *Kiristi* being
   the Catholic and some modern Protestant usage.
2. **The divine name**: *UBANGIJI* by default, *Yahweh* as the setting.
3. **God's pronouns**: lower case, no `deity_pronoun` spans.
4. **The apostrophe**: ʼ (U+02BC) for the glottal stop and *ʼy*, not `'`
   and not Niger's ƴ.
5. **John**: *Yohanna*, the Bibles' form, not the Muslim *Yahaya*.
6. **Faith**: *bangaskiya*; "believe" *ba da gaskiya*, not *imani* (the
   Muslim term).
7. **Kingdom of heaven** in Matthew: *Mulkin Sama*, kept apart from
   *mulkin Allah* as the Greek keeps them.

## 16. Status

Registered 2026-12-03 with the interface catalog, book names, grammar words and
this brief. Matthew drafted 2026-12-03 (all 1,083 records, with headings and
chapter summaries); Mark drafted 2026-12-03 (all 16 chapters, with headings and
summaries); Luke drafted 2026-12-03 (all 24 chapters, with headings and
summaries); John drafted 2026-12-03 (all 21 chapters, with headings and
summaries); Acts drafted 2026-12-16 (all 28 chapters, with headings and
summaries); Romans drafted 2026-12-16 (all 16 chapters, with headings and
summaries); 1 Corinthians drafted 2026-12-16 (all 16 chapters, with headings
and summaries); 2 Corinthians drafted 2026-12-16 (all 13 chapters, with
headings and summaries); Galatians drafted 2026-12-16 (all 6 chapters, with
headings and summaries); Ephesians drafted 2026-12-16 (all 6 chapters, with
headings and summaries); Philippians drafted 2026-12-22 (all 4 chapters, with
headings and summaries); Colossians drafted 2026-12-22 (all 4 chapters, with
headings and summaries); 1 Thessalonians drafted 2026-12-22 (all 5 chapters,
with headings and summaries); 2 Thessalonians drafted 2026-12-22 (all 3
chapters, with headings and summaries); 1 Timothy drafted 2026-12-22 (all 6
chapters, with headings and summaries); 2 Timothy drafted 2026-12-22 (all 4
chapters, with headings and summaries); Titus drafted 2026-12-22 (all 3
chapters, with headings and summaries); Philemon drafted 2026-12-22 (all 1
chapter, with headings and summaries); Hebrews drafted 2026-12-22 (all 13
chapters, with headings and summaries); James drafted 2026-12-22 (all 5
chapters, with headings and summaries); 1 Peter drafted 2026-12-22 (all 5
chapters, with headings and summaries); 2 Peter drafted 2026-12-22 (all 3
chapters, with headings and summaries); 1 John drafted 2026-12-22 (all 5
chapters, with headings and summaries); 2 John drafted 2026-12-22 (all 1
chapter, with headings and summaries); 3 John drafted 2026-12-22 (all 1
chapter, with headings and summaries); Jude drafted 2026-12-22 (all 1 chapter,
with headings and summaries); Revelation drafted 2026-12-22 (all 22 chapters,
with headings and summaries). The New Testament is complete in draft. One book
per pull request.

The Old Testament began 2026-12-27 with Ruth, whose pull request also settles
the Old Testament's shared terms and names (`docs/hausa-terms.md` §33). Which
books are drafted is in the records themselves
(`.claude/skills/check-book-before-translating/coverage.py`), so that books
drafted in parallel do not all edit this section.
