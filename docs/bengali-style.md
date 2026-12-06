# Bengali style guide

How Open Word Bible drafts Bengali (বাংলা, code `bn`). It builds on
`docs/english-style.md`, which still covers everything that is not about
wording: sources, one record per sentence, the three levels, decisions and
status. It also builds on each book's terms notes (`docs/john-terms.md` and
the others), whose book-wide choices hold in Bengali unless this file says
otherwise. `docs/bengali-terms.md` is the glossary of recurring terms and
names, Genesis to Revelation. Where this file and the founder's Translation
Charter disagree, the Charter wins; fix this file.

**Status: drafting brief, awaiting native Bengali reviewers.** Every choice
below is **the rule drafters follow**, book by book, without re-deciding it.
A drafter who thinks a rule is wrong for a passage follows it anyway and
says so in a rendering decision marked uncertain. Section 15 lists the
choices that decide the most verses, for the founder and a native reviewer
to confirm or change once; a change is made here and then carried through
every book drafted under the old rule. The Gospels (Matthew, Mark, Luke,
John) are drafted first, one book per pull request.

**Script and register.** `bn` is Bengali in the **Bengali script** (বাংলা
লিপি, U+0980–U+09FF), in the **standard colloquial** written language
(চলিত ভাষা, প্রমিত বাংলা) that is read in both Bangladesh and West Bengal:
the register of newspapers, schoolbooks and a careful public reading. It is
never the older literary register (সাধু ভাষা: করিলেন, তাহাকে, যাইতেছে) in
which Carey's Bible and the Bible Society of India's Bengali Bible are
written, and never a regional dialect (Sylheti, Chittagonian, Barishali).
Where Bangladesh and West Bengal use different everyday words, section 9
says which one the drafts use.

## Settled

- **How close the drafts may come to the Bengali Bibles** (the rule the
  founder set for Arabic, 2026-11-20, applied to Bengali). Literal rewrites
  any run of **10 or more words** shared with the Bengali Contemporary
  Version, the Indian Revised Version or the Carey/BSI Bible, and any run in
  a well-known verse; shorter runs are allowed where the Hebrew or Greek
  word order leaves no other natural wording. Balanced and Readable have
  **no run of 7 or more**. Section 14, step 4, has the command that
  measures it.

## 1. Sources and independence

- Translate from the Hebrew (and the Greek), never from the English. The
  English renderings and the literal gloss show how a sentence was read; the
  meaning decisions say what it means. Bengali says that meaning in its own
  way.
- **The Bengali Bibles.** Three are used for comparison only, never as a
  source of wording:
  - the **Carey/BSI Bengali Bible** (*পবিত্র বাইবেল*), William Carey's
    translation as revised by the Bible Society of India, in the public
    domain. It is in সাধু ভাষা, with older name forms (দায়ূদ, যিরূশালেম,
    মনুষ্যপুত্র) and older church words (ধর্মধাম, দেশাধ্যক্ষ); its wording
    is what older readers in West Bengal and Bangladesh remember;
  - Biblica's **Bengali Contemporary Version** (BCV, eBible `benobcv`),
    licensed CC BY-SA 4.0;
  - the **Indian Revised Version, Bengali** (IRV, eBible `benirv`),
    a revision in modern চলিত Bengali, licensed CC BY-SA 4.0.
  ShareAlike is not compatible with Open Word Bible's CC0, so the wording of
  the BCV and the IRV must not be copied at all. Open Word Bible does not
  copy the public-domain Carey/BSI Bible either: reference Bibles in any
  language are for comparison and review only. Under copyright as well, and
  not used: the newer Bible Society editions of India and Bangladesh, the
  Bengali Catholic Bible, and the Muslim-background translations (ঈসা,
  আল্লাহ্, পানি) published in Bangladesh.
- Draft from the Hebrew or Greek and the gloss, then **compare with the BCV,
  the IRV and the Carey/BSI Bible and rewrite what is too close** (Settled,
  above). The two চলিত Bibles (BCV, IRV) are where most overlap will come
  from; a চলিত draft rarely shares long runs with the সাধু Carey/BSI text,
  but its famous verses are still checked. A short common phrase that any
  Bengali Christian would use (ঈশ্বরের রাজ্য, মানবপুত্র, পবিত্র আত্মা,
  অনন্ত জীবন) is a term, not copied wording.
- The conventional forms of names, the names of the books and the church's
  shared vocabulary (sections 6 and 7) are not wording and may be used.
- **Hindi and Punjabi are neighbours, not sources.** Open Word Bible's Hindi
  and Punjabi share many choices with this brief (honorifics, the divine
  name as a setting, many key terms), and reading them shows how a sentence
  was handled. A Bengali sentence is not a transliteration of the Hindi one:
  Bengali has its own case endings (-কে, -র/-এর, -তে/-এ), its own verb
  forms (বললেন, গেল, করেছে) and no grammatical gender.
- Never type Greek or Hebrew. A Greek or Hebrew word quoted in a decision is
  copied from the record's source text or from MACULA. **(checked)**

## 2. The record

- Add `"bn": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required. **(checked)**
- Keep the `\v N ` verse markers exactly where the English has them, and the
  `\q ` line breaks of poetry (section 12), in every Bengali level. Bengali
  is verb-final, as Hindi is, so a clause often wants to move across a verse
  boundary. Keep each verse's own content after its marker, restructuring
  the sentence if needed (two Bengali sentences for one Hebrew or Greek one
  is fine). Where that is impossible, say so in a `word_order` decision.
- The meaning decisions are shared: do not change them. Bengali needs only
  its own rendering decisions, with ids `r-bn-1`, `r-bn-2`, ... counted from
  1 in each record, `"layer": "rendering"`, `"language": "bn"`, the `levels`
  they apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative). **(checked)**
- Decision text (`choice`, `alternatives`, `reason`) is in **English**, like
  the other languages' decisions; the Bengali words under discussion are
  quoted in it ("\"মন পরিবর্তন করা\" rather than \"মন ফিরানো\""). The site
  tells Bengali readers that notes are in English for now.
- Write a Bengali rendering decision where Bengali had to choose and a
  reader might ask why: a word chosen against the familiar Carey/BSI word, a
  form of address or an honorific, a structure Bengali cannot copy, a
  setting span that differs from the English one, a word chosen between the
  Bangladesh and West Bengal forms (section 9), or a term settled here for
  the whole book (once, where it first appears in a passage). Do not repeat
  the English rendering decisions. Typical density: zero to two per
  sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language, so each Bengali level opens and closes the same
  quotations, in the same order, as the English one: no quotation added,
  dropped, merged or split.

## 3. The three levels in Bengali

The level names on the site are **আক্ষরিক** (Literal), **সুষম**
(Balanced) and **সহজ** (Readable).

The language at every level is standard চলিত Bengali (see the opening of
this file). No সাধু verb or pronoun forms (করিলেন, তাহারা, ইহা) at any
level, not even at Literal, and no dialect forms.

**Literal (OWB-L).** Keeps the Hebrew's or Greek's words, their grammar
(participles, genitives, the sequence of clauses where Bengali allows) and
its repetitions. Bengali is verb-final with case endings and postpositions,
so the original word order cannot be followed; Literal keeps the original's
units and the sequence of its clauses instead. Words Bengali needs but the
original lacks go in [square brackets]. Case endings (-কে, -র/-এর, -তে/-এ,
-রা/-দের), classifiers (-টি, -জন), postpositions (জন্য, কাছে, থেকে,
দিয়ে, সঙ্গে) and verb endings are grammar, not added words, and are not
bracketed. Keep the historic present (বলেন, আসেন) where the Greek has it,
and the Hebrew narrative chain as আর / তখন + past (section 12).

**Balanced (OWB-B).** Careful standard modern Bengali; tracks the original
closely; no brackets. Use the established Bengali church words where they
are the living word for the thing (বাপ্তিস্ম, সুসমাচার, অনুগ্রহ, মণ্ডলী).
Avoid heavily Sanskritised words where a common Bengali word says the same
(কাজ beside কর্ম, শুরু beside আরম্ভ): Balanced sounds like an educated
speaker, not a commentary.

**Readable (OWB-R).** Plain everyday Bengali for new and young readers:
short sentences and common words. Where both are current, prefer the
everyday word to the learned one (সত্যি beside সত্য, পথ beside মার্গ, ভেড়া
beside মেষ). Explains idioms and may make explicit what the context
implies, as the English Readable does, with a decision where the English
has one.

## 4. God, the Lord and the divine name

### God: *ঈশ্বর*

*theos* and *Elohim* are **ঈশ্বর** at every level, with no setting: the
word of every Bengali church Bible, in Bangladesh and in West Bengal. "Our
God" is আমাদের ঈশ্বর; a false god or the gods of the nations are দেবতা,
দেবতারা, a goddess দেবী, an idol প্রতিমা (L, B) or মূর্তি (R).

*আল্লাহ্*, the word of Bengali Muslims and of the Muslim-background Bibles
of Bangladesh, is not drafted. Whether a Muslim-background readership should
be offered it (as a language-only setting like Chinese `god_term`, or as a
separate edition) is a founder decision (section 15). Not used for the God
of Israel either: *খোদা* (Muslim), *ভগবান*, *পরমেশ্বর* and *ঠাকুর* (Hindu
devotion), *দেব* (a deity).

### Lord: *প্রভু*

*kyrios* of God or of Jesus, and *Adonai*, are **প্রভু**; "Lord!" in
address is হে প্রভু (প্রভু alone at R). A human master is মনিব (প্রভু at L
where the master stands for God in a parable). "Sir" to a stranger or a
superior is মহাশয় (L, B) and the address the scene needs at R (শুনুন,
ভাই); প্রভু stays for God and Jesus.

### The divine name: *সদাপ্রভু* by default, *ইয়াহ্‌ওয়ে* as the setting

YHWH is `{{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}` at every level. *সদাপ্রভু*
("the ever-Lord") is the word Bengali Bibles have used for YHWH since
Carey, so the default is what Bengali readers know, and it keeps YHWH apart
from *Adonai* (প্রভু) without a decision in each book. The alternative
gives the name as most scholars think it was said. It is spelled with a
hasanta and a zero-width non-joiner (U+200C) after হ, so the two letters do
not join into a conjunct: copy it from this file.

Bengali case endings are written onto the noun, so **the case ending goes
inside the span**, in both options:

- genitive `{{divine_name:সদাপ্রভুর|ইয়াহ্‌ওয়ের}}`;
- object `{{divine_name:সদাপ্রভুকে|ইয়াহ্‌ওয়েকে}}`;
- locative `{{divine_name:সদাপ্রভুতে|ইয়াহ্‌ওয়েতে}}`.

Separate postpositions stay outside: `{{divine_name:সদাপ্রভুর|ইয়াহ্‌ওয়ের}}
কাছে`, `{{divine_name:সদাপ্রভুর|ইয়াহ্‌ওয়ের}} জন্য`. In address:
`হে {{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}`.

*যিহোবা* (Jehovah) is not used: it is a seventeenth-century European hybrid,
and few Bengali Christians use it.

- *YHWH Elohim*: `{{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}} ঈশ্বর`.
- *Adonai YHWH* ("the Lord GOD"): `প্রভু {{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}`.
- *YHWH tsevaot*: `বাহিনীগণের {{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}` (L, B),
  `স্বর্গের বাহিনীর অধিপতি {{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}` (R).
- *Yah*: `{{divine_name:সদাপ্রভু|ইয়াহ্}}`.
- In the New Testament, *kyrios* is প্রভু with no span, also where it
  quotes a verse that has YHWH, as the English does.
- God takes honorific forms in both options
  (`{{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}} বললেন`, তিনি, তাঁর), section 5.

### Pronouns for God: no `deity_pronoun` spans

The Bengali script has no capital letters, so the `deity_pronoun` setting has
nothing to change, and the Bengali text has **no** `deity_pronoun` spans.
Respect for God is carried by the honorific pronoun **তিনি / তাঁর / তাঁকে**
(with chandrabindu) and honorific verb endings (বললেন, করেন) for God
everywhere, at every level, as for Jesus and the Holy Spirit (section 5).
`scripts/settings_parity.py` lists (bn, deity_pronoun) as by design.

## 5. Address and honorifics

Bengali has three words for *you*: **তুই** (intimate, or contempt; তোকে,
তোর), **তুমি** (familiar; তোমাকে, তোমার; plural তোমরা, তোমাদের) and
**আপনি** (respect; আপনাকে, আপনার; plural আপনারা). Each takes its own verb
form (তুই কর, তুমি করো, আপনি করুন). Third persons are plain (**সে**, তার,
তাকে; সে বলল) or honorific (**তিনি**, তাঁর, তাঁকে; তিনি বললেন). Bengali
pronouns do not mark gender: সে and তিনি are "he" and "she" alike. The
choices below hold through the Bible, so a scene does not change
relationship between verses.

- **God, Jesus and the Holy Spirit** take honorific forms at every level,
  in the narrative and in anyone's speech about them that is not hostile:
  "যীশু গালীলে এলেন", "তিনি তাঁদের বললেন". So do the Son of Man and the
  Messiah when spoken of in the third person (মানবপুত্র আসবেন).
- **Respected persons** take honorific forms in the narrative: prophets
  (John the Baptist included), patriarchs, Moses, kings and rulers, priests
  in their office, angels sent by God, and the respected elders of the
  infancy stories (Zechariah, Elizabeth, Simeon, Anna, Joseph and Mary).
  The apostles take honorific forms from Acts on. **Plain forms** for
  everyone else: the disciples in the Gospels, crowds, ordinary people,
  servants, soldiers, demons, and figures in a parable unless the figure
  stands for God. Write `তাঁর` (honorific) and `তার` (plain) with care: the
  chandrabindu is the whole difference.
- **People speaking to God**, and Jesus praying to the Father, say **তুমি**
  (তোমার, তোমাকে). This is the intimate address of Bengali prayer, as in
  the church Bibles. It is not disrespect.
- **People speaking to Jesus** say **আপনি**: disciples, petitioners,
  Pharisees and teachers in public, strangers. **Hostile speakers** (the
  devil, the high priest at the trial, Pilate, the soldiers) say **তুমি**.
  **তুই** only where the Greek itself insults: the mockers and the guards
  who strike him (Matthew 26:68, 27:40-44; Mark 14:65, 15:29-32; Luke 22:64,
  23:35-39), each with a decision marked uncertain.
- **Jesus speaking** says **তুমি** to one person and **তোমরা** to many, so
  the Greek's singular and plural *you* stay apart.
- **God speaking** says তুমি to one person and তোমরা to many, as Jesus does.
- **Ordinary people** use the address the scene calls for: তুমি between
  equals, within the family, and from parents to children; আপনি to elders,
  parents-in-law, rulers (Pharaoh, Herod, Pilate) and from slaves to their
  master. Ruth and Naomi: Naomi says তুমি / তোমরা to her daughters-in-law,
  they say আপনি to her; Boaz says তুমি to Ruth, she says আপনি to him.
- **Kings**: মহারাজ in address (হে মহারাজ) at B and R, হে রাজা at L;
  "your servant" as self-reference (আপনার দাস, আপনার দাসী) at L and B, আমি
  at R where the English Readable says "I".
- **"Woman" in address** (*gynai*): হে নারী (L); মা (B, R), the ordinary
  respectful Bengali address to a woman, and what Jesus' mother is called
  at Cana (John 2:4) and at the cross (John 19:26). Marked uncertain the
  first time in each book.

### Brothers and sisters

*adelphoi* meaning believers is `{{gender:ভাই ও বোনেরা|ভাইয়েরা}}` in the
vocative and the nominative, `{{gender:ভাই ও বোনদের|ভাইদের}}` in the
oblique, and `{{gender:ভাই বা বোন|ভাই}}` in the singular (section 8).

### Verbs of speaking

বলা for *legō* / *amar* (বললেন, বলল); "answered and said" উত্তর দিয়ে
বললেন (L), উত্তর দিলেন (B), বললেন (R).

## 6. Names

### Principles

- Use the **established Bengali church form** of a name: the form Bengali
  Christians in both countries say and the modern Bibles print (যীশু,
  মোশি, দাউদ, যোহন, পিতর, যেরুশালেম). Names are not wording, and readers
  know them.
- **Church spellings for names**, even where the Bangla Academy's rule for
  foreign words would spell them otherwise (section 10): যীশু, not যিশু;
  খ্রীষ্ট, not খ্রিস্ট; যিহূদী, ফরীশী, গালীল with their long vowels.
- Where the Carey/BSI form is older (দায়ূদ, যিরূশালেম, বৈৎলেহম), take the
  modern church form (দাউদ, যেরুশালেম, বেথলেহেম) and note the older one in
  the glossary; where a form misleads, follow the Hebrew or Greek and note
  it.
- A name not in the glossary is formed from the Hebrew or Greek on the
  pattern of the established names, and added to the glossary in the same
  pull request.

### The common forms

People: যীশু, মরিয়ম, যোষেফ, যোহন, বাপ্তিস্মদাতা যোহন, শিমোন পিতর,
আন্দ্রিয়, যাকোব, সিবদিয়, ফিলিপ, থোমা, মথি, যিহূদা ইষ্কারিয়োৎ, হেরোদ,
পীলাত, কায়াফা, লাসার, মার্থা, পৌল, আদম, হবা, নোহ, অব্রাহাম, ইসহাক,
যাকোব, মোশি, হারোণ, দাউদ, শলোমন, এলিয়, ইলীশায়, কৈসর.
Places: যেরুশালেম, গালীল, যিহূদিয়া, শমরিয়া, নাসরৎ, বেথলেহেম, কফরনাহূম,
যর্দন, মিসর, মোয়াব, রোম. Peoples: ইস্রায়েলী, যিহূদী, শমরীয়, গ্রীক,
রোমীয়. `docs/bengali-terms.md` has the rest, with the Gospels in full.

## 7. Words for the whole Bible

| Source (English) | Bengali | Notes |
|---|---|---|
| God | ঈশ্বর | Section 4. |
| Lord | প্রভু | Section 4. |
| Jesus; Christ | যীশু; `{{christos:খ্রীষ্ট\|মশীহ}}` | যীশু {{christos:খ্রীষ্ট\|মশীহ}}; case endings inside the span (section 8). |
| Holy Spirit; the Spirit | পবিত্র আত্মা; আত্মা | Honorific forms where the Spirit acts (পবিত্র আত্মা নেমে এলেন). |
| Word (*logos*, John 1) | বাক্য | Honorific forms where the Word is the subject (John 1:1-14). |
| word of God, word of the LORD | বাক্য; বাণী for the prophetic "declares" formula | ঈশ্বরের বাক্য. |
| kingdom of God; kingdom of heaven | ঈশ্বরের রাজ্য; স্বর্গরাজ্য | |
| Son of Man | মানবপুত্র | A title; never under the gender setting. Not the Carey/BSI মনুষ্যপুত্র. |
| Son of God; Son of David | ঈশ্বরের পুত্র; দাউদের সন্তান | |
| disciple(s) | শিষ্য; শিষ্যেরা | Every level. |
| apostle | প্রেরিত | Also the book name (প্রেরিত). |
| prophet | ভাববাদী | Every level; নবী and পয়গম্বর are not used (section 9). |
| the Law | ব্যবস্থা (L, B); মোশির বিধান (R) | "the Law and the Prophets" ব্যবস্থা ও ভাববাদীদের লেখা. |
| scribes | শাস্ত্রবিদ | Every level; R may add মোশির বিধানের শিক্ষক once in a passage where the English Readable explains. |
| Pharisees; Sadducees | ফরীশী; সদ্দূকী | |
| priest; high priest; chief priests | যাজক; মহাযাজক; প্রধান যাজকেরা | পুরোহিত only for the priests of other gods. |
| elders | প্রাচীনেরা (L, B), সমাজের প্রবীণ নেতারা (R) | Church elders: প্রাচীন (L, B), মণ্ডলীর নেতা (R). |
| tax collectors; sinners | কর-আদায়কারী; পাপী | |
| Gentiles, nations | পরজাতি (L, B), অযিহূদী (R); জাতি | জাত (caste) is never used. |
| synagogue; temple | সমাজগৃহ; মন্দির | The Jerusalem temple is মন্দির at every level (*naos* and *hieron*); the temple courts মন্দির-প্রাঙ্গণ at B and R. A pagan temple দেবমন্দির. |
| Sabbath; Passover | বিশ্রামবার; নিস্তারপর্ব | |
| church, assembly | মণ্ডলী | |
| repent; repentance | মন পরিবর্তন করা; মন পরিবর্তন | অনুতাপ করে মন ফেরানো at L and B where the sorrow matters, with a decision. |
| sin | পাপ | |
| believe; faith | বিশ্বাস করা; বিশ্বাস | |
| grace | অনুগ্রহ | Key term, every level. Mercy দয়া; compassion করুণা. |
| truth | সত্য (L, B); সত্যি (R, in speech) | Key term. |
| glory; glorify | মহিমা; মহিমান্বিত করা | Key term; গৌরব for human honour. |
| peace | শান্তি | Key term; *shalom* as a greeting তোমাদের শান্তি হোক. |
| righteousness; righteous | ধার্মিকতা; ধার্মিক | Justify: ধার্মিক বলে গণ্য করা. ধর্ম alone means religion and is not used for righteousness. |
| holy; saints | পবিত্র; পবিত্র লোকেরা (L ঈশ্বরের পবিত্র জন) | সাধু is not used: it is a Hindu holy man. |
| gospel, good news | সুসমাচার | Every level. |
| baptize; John the Baptist | বাপ্তিস্ম দেওয়া; বাপ্তিস্মদাতা যোহন | |
| covenant | নিয়ম (L, B); চুক্তি (R) | নিয়ম is the church word (নতুন নিয়ম), but in ordinary Bengali it means a rule; R says চুক্তি. Section 15. |
| love (*agapē*, *ahavah*) | প্রেম (noun); ভালোবাসা (noun, R; and the verb ভালোবাসা at every level) | |
| steadfast love (*hesed*) | অটল প্রেম | Kept apart from mercy (দয়া). |
| salvation; save | পরিত্রাণ (L, B), উদ্ধার (R); উদ্ধার করা | মুক্তি for freedom and release. |
| redeem; redeemer (*goʾel*) | মুক্ত করা; মুক্তিদাতা | In Ruth, the kinsman-redeemer is মুক্তিদাতা আত্মীয় (B, R), মুক্তিদাতা (L). |
| eternal life | অনন্ত জীবন | Every level. |
| world (*kosmos*) | জগৎ | R may say পৃথিবীর মানুষ where the English Readable says "people". |
| angel; demon; devil, Satan | স্বর্গদূত (দূত where a messenger could be human); ভূত, মন্দ আত্মা (R); দিয়াবল, শয়তান | Unclean spirit অশুচি আত্মা. |
| heaven; Hades; Gehenna | স্বর্গ; পাতাল (L, B), মৃতদের জগৎ (R); নরক | *Sheol* as Hades. |
| cross; crucify | ক্রুশ; ক্রুশে দেওয়া | |
| altar; sacrifice; offering | বেদি; বলি; উৎসর্গ | |
| Truly I tell you (*amēn*) | আমি তোমাদের সত্যি বলছি (তোমাকে to one person) | Every level. |
| Amen; Hosanna; Hallelujah | আমেন; হোশান্না; হাল্লিলুয়া | |
| Rabbi; Teacher | রব্বি; গুরু | Alternative শিক্ষক (section 15). |
| slave (*doulos*, *ʿeved*) | দাস; দাসী | সেবক for *diakonos* and where service alone is the point. |
| pray; prayer | প্রার্থনা করা; প্রার্থনা | |
| worship | উপাসনা করা | Bow down: প্রণাম করা (L মাটিতে মাথা নুইয়ে প্রণাম করা). পূজা only for idols. |
| verse | পদ | Interface word. |

## 8. Reader settings in Bengali

Settings change wording, never meaning, exactly as in English.

- `divine_name`: `{{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}`, with the case ending
  inside the span and separate postpositions outside (section 4).
- `christos`: **unlike Punjabi and Hindi, Bengali has christos spans.**
  Bengali has two living words: **খ্রীষ্ট** (the name in যীশু খ্রীষ্ট, and
  the Christ of the church) and **মশীহ** (the Messiah the Jews awaited). So
  every *Christos* is `{{christos:খ্রীষ্ট|মশীহ}}`, at every level, with the
  case ending inside the span: `{{christos:খ্রীষ্টের|মশীহের}}`,
  `{{christos:খ্রীষ্টকে|মশীহকে}}`, `{{christos:খ্রীষ্টে|মশীহে}}`. Jesus
  Christ is `যীশু {{christos:খ্রীষ্ট|মশীহ}}`; Christ Jesus
  `{{christos:খ্রীষ্ট|মশীহ}} যীশু`. Bengali has no article, so "the Christ"
  and "Christ" are written alike. Where the Greek glosses the word itself
  (John 1:41, 4:25 "Messiah, which is called Christ"), both words are
  written plainly with no span, with a decision. The Hebrew *mashiach* of
  the Old Testament (the LORD's anointed) is অভিষিক্ত, with no span.
- `deity_pronoun`: **none, and it has no effect in Bengali.** The Bengali
  script has no capitals; God is honorific তিনি / তাঁর / তাঁকে everywhere
  (section 4). `scripts/settings_parity.py` lists (bn, deity_pronoun) as by
  design.
- `gender`: an inclusive default where the original means men and women,
  with the traditional form as the alternative. Bengali has no grammatical
  gender and its pronouns (সে, তিনি, তারা) and its ordinary words for people
  (মানুষ, লোক, কেউ, সবাই, সন্তান) are already inclusive, so it needs
  **fewer gender spans than the English**: only where Bengali really has two
  wordings. Those are `{{gender:ভাই ও বোনেরা|ভাইয়েরা}}` and its oblique and
  singular forms (section 5); `{{gender:সন্তান|পুত্র}}` for "sons" meaning
  children of God or of Israel (`{{gender:ঈশ্বরের সন্তান|ঈশ্বরের পুত্র}}`);
  and `{{gender:মানুষ|পুরুষ}}` where *anēr* means people in general. Never
  for God, Christ, the Son of Man or named men. A setting_alternative
  decision records a difference from the English the first time in a
  passage; `scripts/settings_parity.py` should list (bn, gender) as
  documented here.
- `units`: metric by default, the original unit as the alternative, as in
  every language but English: `{{units:প্রায় 3 কিলোমিটার|পনেরো স্টাডিয়া}}`.
  Literal keeps the original unit with no span. Coins: the value in wages by
  default and the coin as the alternative (`{{units:এক দিনের মজুরি|এক
  দিনার}}`). This differs from the English (US units) and needs a rendering
  decision the first time in a passage. The conversions are the English
  ones (`docs/bengali-terms.md` section 6).
- `plural_you` is Spanish only; `god_term` is Chinese only.
- A setting span holds no quotation marks (`owb/markup.py` checks).

## 9. Muslim and Hindu vocabulary

Bengali is the language of a Muslim-majority country (Bangladesh) and of a
Hindu-majority Indian state (West Bengal), and much everyday vocabulary
differs between the two: Bangladeshi Bengali uses Perso-Arabic words where
West Bengal uses Sanskrit-derived ones (পানি / জল, গোসল / স্নান, দাওয়াত /
নিমন্ত্রণ, আব্বা / বাবা). Bengali Christians live on both sides of the
border, and the church Bibles of both countries use the same core words
(ঈশ্বর, যীশু, জল).

- **Use the word shared by both where one exists.** Many are: মানুষ, পাপ,
  পবিত্র, প্রার্থনা, ক্ষমা, দয়া, মাংস, লবণ, বাবা, মা, ভাই, বোন, দরজা,
  বাজার. Where no shared word exists, the drafts take the word of the church
  Bibles.
- **জল or পানি is a founder decision** (section 15), with **জল** as the
  default, as in the church Bibles of both countries. The other pairs where
  the Bangladeshi word is the Perso-Arabic one follow it: স্নান (not গোসল),
  নিমন্ত্রণ (not দাওয়াত), পায়রা (not কবুতর). If the founder chooses পানি,
  the whole group changes together.
- **Not used** (Islamic religious vocabulary, which would make the Bible
  read as an Islamic text): আল্লাহ্ (a founder decision, section 4), খোদা,
  ঈসা for Jesus, নবী and পয়গম্বর for prophet, ফেরেশতা (angel), বেহেশত and
  জান্নাত (paradise, heaven), দোজখ and জাহান্নাম (hell), নামাজ (prayer),
  রোজা (fasting; উপবাস), ইবাদত (worship), গুনাহ (sin), তওবা (repentance),
  দোয়া (blessing, prayer), রহমত (mercy), ইমান (faith), and the Quranic
  names of the Scriptures (তৌরাত, জবুর, ইঞ্জিল, কিতাব).
- **Not used** (Hindu religious vocabulary): ভগবান, পরমেশ্বর, ঠাকুর, দেব for
  God; অবতার, মোক্ষ, কর্ম for "works" (কাজ), ধর্ম for righteousness (ধার্মিকতা),
  পূজা for the worship of God (উপাসনা; পূজা only for idols), মন্ত্র, প্রসাদ,
  সাধু for saints, পুরোহিত for Israel's priests (যাজক).
- **Kept although they are also Hindu words**, because the church Bibles
  have used them for two centuries: ঈশ্বর (God), মন্দির (the temple),
  প্রভু, পবিত্র, বেদি, বলি, প্রণাম (bowing down), গুরু (Teacher; section 15).
- **Persian and Arabic loanwords that are ordinary Bengali** on both sides
  of the border stay (হুকুম, আইন, জমি, হাজার, খবর, দরজা, বাজার, শয়তান).

## 10. Spelling, punctuation and typography

- **Script.** Bengali script only, with no Latin letters and no Greek or
  Hebrew. The content checks treat Bengali as its own script
  (`owb/content_checks.py`).
- **Unicode.** Text is in NFC. That stores ড়, ঢ়, য় as the letter plus
  nukta (U+09BC), not as the precomposed letters, which NFC does not keep;
  the editor or a normalising script takes care of it. Khanda ta is ৎ
  (U+09CE), never ত + hasanta + joiner. A zero-width non-joiner (U+200C)
  only where a hasanta must stay visible inside a word (ইয়াহ্‌ওয়ে).
- **Ordinary words in Bangla Academy modern standard spelling**
  (প্রমিত বাংলা বানান), as schoolbooks in both countries write them:
  - ই and উ (ি, ু) in words that are not Sanskrit tatsama, and in foreign
    words: বাড়ি, গাড়ি, রানি, জমি, সরকারি; ঈ and ঊ kept in tatsama words
    (ঈশ্বর, নদী, পৃথিবী, শ্রী);
  - no doubled consonant after reph: কার্য, পর্বত, ধর্ম, সূর্য (not
    কার্য্য, পর্ব্বত);
  - ও-কার where the Academy writes it (ভালো, কোনো, মতো, the imperative
    করো), not on past and future verbs (করল, হল, করব);
  - no hasanta at the end of a word except where the Academy keeps it
    (ধিক্) and in names that need it (ইয়াহ্‌ওয়ে).
- **Names in church spelling** (section 6), which the Academy's rules would
  change: যীশু, খ্রীষ্ট, যিহূদী, ফরীশী, গালীল, মশীহ. The glossary's form is
  the form.
- **Punctuation.** The full stop is the দাঁড়ি **।** (U+0964); the double
  dari ॥ is not used. The comma, `?`, `!`, `:` and `;` are as in English,
  with no space before them. Quotation marks are typed straight in the
  records, `"` outside and `'` for a quotation inside a quotation, as in the
  English and the other records; the site shows them as “ ” and ‘ ’. A
  sentence still ends with its own mark inside the closing quotation mark
  ("...আমার পিছনে এসো।").
- **Numbers.** The records keep ASCII digits (12, 5000), in the text and in
  the verse markers; the site shows **Bengali digits** (০১২৩৪৫৬৭৮৯) in their
  place (`data/languages.json` `digits`). Never type Bengali digits into a
  record. Indian digit grouping for large numbers (1,44,000). Spell out short
  numbers in running text (দুজন লোক, বারোজন শিষ্য). In interface strings,
  numbers that are placeholders stay placeholders; a literal numeral in
  catalog text is written in Bengali digits.
- **Clock time.** Literal keeps the original count ("ষষ্ঠ ঘণ্টা"); Balanced
  and Readable give the time as a modern reader counts it ("দুপুর
  বারোটা", "বিকেল তিনটা"), with a decision.

## 11. Grammar at each level

- **Case endings** are written onto the word (যীশুকে, ঈশ্বরের, ঘরে, শহরে,
  শিষ্যদের); postpositions after the genitive are separate words (তাঁর
  কাছে, আমার জন্য, ঘর থেকে, নৌকায় করে).
- **Plurals**: -রা / -এরা for people (শিষ্যেরা, লোকেরা), -দের in the
  oblique; -গুলো / -গুলি for things (R and B), সব / সকল where the English
  has "all". -গণ only in fixed titles (বাহিনীগণের).
- **Classifiers**: -টি / -জন where Bengali needs them (একটি নৌকা, দুজন
  শিষ্য); -টা at R in speech.
- **Honorific verb endings** for honorific subjects (section 5): তিনি
  বললেন, এলেন, করেন, করবেন; plain: সে বলল, এল, করে, করবে. Never mix the
  two for one subject within a sentence.
- **Copula**: the present "is" is usually not written (সে ভালো); আছে for
  existence and location, হয় / হন where Bengali needs it; past ছিল /
  ছিলেন.
- **Commands**: তুমি করো, তোমরা করো, আপনি করুন, তুই কর; prohibitions
  কোরো না / করবেন না; polite requests with দয়া করে at R where the English
  Readable softens. Laws (Exodus to Deuteronomy) use the future as a
  command at every level: তুমি ... করবে না, তোমরা ... করবে; R in shorter
  sentences.
- **Participles** at Literal: the conjunctive -এ (করে, গিয়ে, উঠে), -তে -তে
  (বলতে বলতে) and the relative clause যে ... সে for the Greek participle used
  as a noun ("the one who believes" যে বিশ্বাস করে); Balanced and Readable
  may make them clauses.

## 12. Poetry, headings and the Old Testament

- **Lines.** Poetry is set in lines, as `docs/english-style.md` section 10
  describes: mark each break inside a verse with `\q `, following the Hebrew
  accents' division (`python3 scripts/poetry_lines.py` prints it), at every
  level. Do not rhyme.
- **Psalm titles** are verse 1, as in the Hebrew: দাউদের গীত (L, B), দাউদের
  লেখা গীত (R). *Selah* is সেলা.
- **The psalmist** speaks to God as তুমি and হে
  {{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}.
- **Old Testament narrative**: the *wayyiqtol* chain is আর / তখন + past at
  Literal (আর তিনি বললেন ... আর সে গেল); Balanced and Readable use the
  conjunctive participle (গিয়ে, উঠে) and new sentences where the chain
  would be monotonous.
- **The Gospel songs** (Luke 1:46-55, 1:68-79, 2:14, 2:29-32) are set in
  lines as the English is.
- **Section headings and summaries.** Where a book's
  `data/headings/<BOOK>.json` or `data/summaries/<BOOK>.json` has the
  languages beside English, add `"bn"` beside them as each book is drafted,
  written from Open Word Bible's own Bengali wording. They are AI drafts
  until reviewed, and never the headings of the Carey/BSI Bible, the BCV or
  the IRV.

## 12a. Recurring formulas

One form each, at every book; the first record of a passage that uses one
notes it once. The divine name span carries the case ending the formula
needs (section 4).

| Source (English) | Literal | Balanced | Readable |
|---|---|---|---|
| Thus says the LORD | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} এই কথা বলেন* | as L | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} বলছেন* |
| declares the LORD | *{{divine_name:সদাপ্রভুর\|ইয়াহ্‌ওয়ের}} বাণী* | as L | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} বলেন* |
| The word of the LORD came to ... | *{{divine_name:সদাপ্রভুর\|ইয়াহ্‌ওয়ের}} বাক্য ...-র কাছে এল* | as L | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} ...-কে বললেন* |
| I am the LORD | *আমি {{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}}* | as L | as L |
| behold (*hinneh*, *idou*) | *দেখো* | left out where it only marks attention | left out |
| and it came to pass (*wayehi*) | *আর এমন হল* | left out, or a time clause | as B |
| son of man (Ezekiel's address) | *হে মানুষের সন্তান* | as L | *হে মানুষ* |
| lifted up his eyes and saw | *নিজের চোখ তুলে দেখল* | *চোখ তুলে চাইল* | *দেখল* |
| to this day | *আজকের দিন পর্যন্ত* | *আজ পর্যন্ত* | as B |
| Fear not | *ভয় কোরো না* | as L | as L |
| Woe to you | *ধিক্ তোমাদের* | as L | *তোমাদের কী দুর্দশাই না হবে* |
| grace and peace to you | *তোমাদের প্রতি অনুগ্রহ ও শান্তি* | *তোমরা অনুগ্রহ ও শান্তি লাভ করো* | as B |
| As the LORD lives | *জীবন্ত {{divine_name:সদাপ্রভুর\|ইয়াহ্‌ওয়ের}} দিব্যি* | as L | *জীবন্ত {{divine_name:সদাপ্রভুর\|ইয়াহ্‌ওয়ের}} নামে শপথ করে বলছি* |
| May the LORD do so to me and more | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} আমার প্রতি তেমনই করুন, আর তার চেয়েও বেশি করুন* | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} আমাকে কঠোরতম শাস্তি দিন* | *{{divine_name:সদাপ্রভু\|ইয়াহ্‌ওয়ে}} আমাকে কঠিন শাস্তি দিন* |
| Truly I tell you (Gospels) | *আমি তোমাদের সত্যি বলছি* | as L | as L |
| answered and said | *উত্তর দিয়ে বললেন* | *উত্তর দিলেন* | *বললেন* |
| immediately (*euthys*, Mark) | *তখনই* every time | varied (তখনই, সঙ্গে সঙ্গে) | as B, or left out |

## 13. Search

Bengali is written with spaces, so site search indexes it word by word
(`owb_simple`: Postgres has no Bengali stemmer). Case endings are part of
the word (যীশু, যীশুকে, যীশুর are three words to search), and a word
written two ways (যীশু / যিশু, খ্রীষ্ট / খ্রিস্ট) is two words, so keep the
glossary's spelling throughout. Folding long and short vowels (ী / ি, ূ / ু)
and stripping common case endings for search is a later improvement.

## 14. Drafting book by book

Each book is drafted the same way, so the books agree with each other
without a later harmonising pass. The Gospels come first: Matthew, Mark,
Luke, John, one book per pull request.

1. **Check the book is free** (`check-book-before-translating` skill) and
   that the English is drafted: Bengali is drafted from records that already
   have their meaning decisions.
2. **Read this file, the book's section of `docs/bengali-terms.md` (for the
   Gospels, section 12 there), and the book's English terms notes.** The
   glossary's form is the form.
3. **Draft each record at L, then B, then R**, from the Hebrew or Greek,
   the gloss and the meaning decisions. Keep the English record's verse
   markers, line breaks and quotations (section 2).
4. **Compare with the BCV, the IRV and the Carey/BSI Bible** and rewrite
   what is too close (Settled, above). Measure with
   `python3 scripts/ngram_overlap.py --language bn --usfm
   bcv=<benobcv>/ --usfm irv=<benirv>/ --min 7 content/BOOK/*.json`, from
   eBible's USFM downloads of `benobcv` and `benirv` (both CC BY-SA 4.0,
   neither vendored), adding the Carey/BSI Bible with `--usfm` or `--extra`
   where a copy is at hand: no Balanced or Readable run of 7 or more, no
   Literal run of 10 or more, and none in a well-known verse. The tool
   reads Bengali words whole and folds spelling differences that are not
   wording (hasanta, nukta, chandrabindu, ী / ি, ূ / ু, khanda ta) before
   comparing, so the Carey/BSI spelling and a modern one meet.
5. **Write the decisions** (section 2): the first use in the book of a
   glossary choice, a name not in the glossary, every setting span that
   differs from the English, every তুই.
6. **Add new names** to the book's section of `docs/bengali-terms.md` in
   the same pull request, by the rules of section 6.
7. **Before the pull request, search the book's Bengali** for what this
   file excludes, at every level: সাধু forms (করিলেন, তাহার, তাহাকে, ইহা,
   যাইতে), মনুষ্যপুত্র, যিহোবা, আল্লাহ্ and খোদা (outside a decision), ঈসা,
   নবী, ফেরেশতা, বেহেশত, দোজখ, নামাজ, ভগবান, পানি and গোসল (while জল is the
   default), যিশু and খ্রিস্ট, ॥, Bengali digits, a Latin full stop at the
   end of a sentence, precomposed ড় ঢ় য় (not NFC), and a `deity_pronoun`
   span. Every *Christos* has a christos span.
8. **Headings and summaries** for the book in Bengali, from our own text
   (section 12).
9. One pull request per book; `scripts/check.sh` must pass.

## 15. Defaults for the founder to confirm

Each of these decides the wording of thousands of verses. Drafting follows
them as written; the founder confirms or changes each once, and the outcome
is recorded under "Settled" at the top of this file. Changing one later
means revising every book drafted under it, so the earlier they are
confirmed the cheaper.

1. **God is ঈশ্বর** at every level. The alternative, for a Muslim-background
   readership in Bangladesh, is আল্লাহ্, as a language-only setting (like
   Chinese `god_term`) or a separate edition; it is not drafted.
2. **YHWH**: `{{divine_name:সদাপ্রভু|ইয়াহ্‌ওয়ে}}`, case endings inside the
   span. The alternatives are প্রভু as the default (as Hindi and Punjabi),
   or যিহোবা (not recommended).
3. **Jesus is যীশু and Christ `{{christos:খ্রীষ্ট|মশীহ}}`**, in church
   spelling. The alternatives are the Bangla Academy spellings যিশু and
   খ্রিস্ট (what Bengali schoolbooks print), or the Muslim-background ঈসা
   and মসীহ (not recommended for this edition).
4. **তুমি to God** in prayer and psalms, আপনি to Jesus, honorific তিনি for
   God, Jesus and the Spirit; Jesus and God say তুমি to one person and
   তোমরা to many; তুই only for insults in the Greek (section 5). The
   alternative is আপনি to God, as some modern Bengali prayer does.
5. **জল or পানি.** The default is **জল**, the word of the church Bibles of
   both countries; পানি is what most Bengali speakers, in Bangladesh, say.
   স্নান / গোসল, নিমন্ত্রণ / দাওয়াত and পায়রা / কবুতর follow the same choice
   (section 9).
6. **Digits**: Bengali digits (০–৯) shown by the site, ASCII digits in the
   records. The alternative is international digits on the page too.
7. **Comparison Bibles and the overlap rule**: the BCV (`benobcv`) and the
   IRV (`benirv`), both CC BY-SA 4.0, and the public-domain Carey/BSI Bible,
   for comparison only; no run of 10 or more words at L, 7 or more at B
   and R (Settled).
8. **Register**: standard চলিত Bengali for both countries, never সাধু
   ভাষা; Bangla Academy spelling for ordinary words, church spelling for
   names (section 10).
9. **Level names**: আক্ষরিক, সুষম, সহজ.
10. **Brothers**: `{{gender:ভাই ও বোনেরা|ভাইয়েরা}}`, inclusive by default.
11. **গুরু for "Teacher"** (Rabbi stays রব্বি), as the church Bibles. The
    alternative is শিক্ষক.
12. **Covenant নিয়ম (L, B), চুক্তি (R)**, and **the temple মন্দির**, not the
    Carey/BSI ধর্মধাম.

## 16. Status

A Bengali rendering added to a record does not change its status. Nothing
is marked reviewed by an AI.
