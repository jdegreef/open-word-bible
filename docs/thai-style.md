# Thai style guide

How Open Word Bible drafts Thai (ภาษาไทย, code `th`). It builds on
`docs/english-style.md`, which still covers everything that is not about
wording: sources, one record per sentence, the three levels, decisions and
status. It also builds on each book's terms notes (`docs/john-terms.md` and
the others), whose book-wide choices hold in Thai unless this file says
otherwise. `docs/thai-terms.md` is the glossary of recurring terms and
names. Where this file and the founder's Translation Charter disagree, the
Charter wins; fix this file.

**Status: drafting brief, awaiting native Thai reviewers.** Every choice
below is **the rule drafters follow**, book by book, without re-deciding it.
A drafter who thinks a rule is wrong for a passage follows it anyway and
says so in a rendering decision marked uncertain. Section 15 lists the
choices that decide the most verses, for the founder and a native reviewer
to confirm or change once; a change is made here and then carried through
every book drafted under the old rule. The Gospels (Matthew, Mark, Luke,
John) are drafted first, then the rest of the New Testament, one book per
pull request.

**Script and register.** `th` is Thai in the **Thai script** (U+0E00–U+0E7F),
in **standard written Thai** (ภาษาไทยมาตรฐาน) as it is read aloud in a
Bangkok church, on the news or in a schoolbook: never a regional language
(Isan, Northern Thai, Southern Thai) and never the archaic register of the
older Thai Bibles where a living word says the same. Thai is written
without spaces between words; a space ends a clause or a sentence
(section 10).

**Royal vocabulary.** Every Thai Bible speaks of God and of Jesus in the
royal register (ราชาศัพท์): พระองค์, ตรัส, เสด็จ, ทรง + verb, พระหัตถ์. Thai
readers hear its absence as disrespect, not as plainness, so Open Word
Bible keeps it at every level (section 5); Readable keeps it light.

## Settled

- **How close the drafts may come to the Thai Bibles** (the rule the
  founder set for Arabic, 2026-11-20, applied to every new language).
  Literal rewrites any run of **10 or more words** shared with a Thai Bible
  (section 1), and any run in a well-known verse; shorter runs are allowed
  where the Greek or Hebrew leaves no other natural Thai. Balanced and
  Readable have **no run of 7 or more**. Section 14, step 4, has the
  command that measures it.

## 1. Sources and independence

- Translate from the Greek (SBLGNT) and Hebrew (WLC), with the record's
  literal gloss and its meaning decisions, which every language shares. The
  English levels show how the meaning decisions were applied; they are a
  guide to the sense, never a text to translate from.
- **Comparison Bibles**, for checking only, never as a basis and never
  stored in the repository: the Thai Bible Society's Thai Standard Version
  (ฉบับมาตรฐาน 1971 and 2011), the Thai King James Version, the Thai New
  Contemporary Version (Biblica) and the Thai New Buddhist Translation of
  the New Testament (TNBT, CC BY-SA 4.0). All but the last are copyrighted;
  even the last is not ours to copy, since CC BY-SA would bind our CC0 text.
- The church vocabulary all Thai Bibles share (บัพติศมา, ข่าวประเสริฐ,
  ธรรมาจารย์, พระวิหาร) is the language's own, not any one Bible's: use it.
  What must not be shared is a Bible's sentence: its word order, its
  choice among synonyms, its way through a verse.

## 2. The record

- Add `"th": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required.
- Keep the `\v N ` verse markers exactly where the English has them, and the
  `\q ` line breaks of poetry, in every Thai level. Thai word order is close
  to English (subject, verb, object; modifiers after the noun), so this is
  rarely hard; where it is, restructure the sentence and say so in a
  `word_order` decision.
- The meaning decisions are shared: do not change them. Thai needs only its
  own rendering decisions, with ids `r-th-1`, `r-th-2`, ... counted from 1 in
  each record, `"layer": "rendering"`, `"language": "th"`, the `levels` they
  apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative).
- Decision text (`choice`, `alternatives`, `reason`) is in **English**, like
  the other languages' decisions; the Thai words under discussion are quoted
  in it ("\"กลับใจ\" rather than \"สำนึกผิด\""). The site tells Thai readers
  that notes are in English for now.
- Write a Thai rendering decision where Thai had to choose and a reader
  might ask why: a word chosen against the familiar Thai Bible word, the
  royal or plain register for a speaker, a form of address, a structure Thai
  cannot copy, a setting span that differs from the English one, or a term
  settled for the whole book (once, where it first appears in a passage).
  Do not repeat the English rendering decisions. Typical density: zero to
  two per sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language, so each Thai level opens and closes the same quotations,
  in the same order, as the English one: no quotation added, dropped,
  merged or split. Thai uses “ ” outside and ‘ ’ inside.

## 3. The three levels in Thai

The level names on the site are **ตามตัวอักษร** (Literal), **สมดุล**
(Balanced) and **อ่านง่าย** (Readable).

**Literal (OWB-L).** Keeps the Greek's or Hebrew's words, their grammar
(participles as เมื่อ ... แล้ว or ซึ่ง clauses, genitives as ของ, the
sequence of clauses) and its repetitions ("answering, he said" ตอบว่า ...
ตรัสว่า). Words Thai needs but the original lacks go in [square brackets].
Thai's grammar words are not added words and are not bracketed: classifiers
(คน, ตัว, องค์), aspect and tense words (ได้, แล้ว, จะ, กำลัง), the passive
ถูก / ได้รับ, ที่ and ซึ่ง, ของ, the plural markers ทั้งหลาย / พวก, and the
royal prefix ทรง.

**Balanced (OWB-B).** Careful standard modern Thai that tracks the original
closely, with no brackets. Use the established Thai church words where they
are the living word for the thing (บัพติศมา, ข่าวประเสริฐ, พระคุณ,
คริสตจักร). Prefer a common word to a Pali-Sanskrit learned one where both
say the same (เริ่ม beside ปฐม, ใจ beside หทัย).

**Readable (OWB-R).** Plain everyday Thai for new and young readers: short
sentences and common words (ลูกแกะ beside เมษโปดก, คนรับใช้ beside ผู้รับใช้
where the plainer word is clear). Explains idioms and may make explicit
what the context implies, as the English Readable does, with a decision
where the English has one. Keeps the royal register for God and Jesus, in
its common words (ตรัส, ทรง + verb, พระองค์), and leaves out the rarer ones
(section 5).

## 4. God, the Lord and the divine name

### God: *พระเจ้า*

*Theos* and *Elohim* meaning the true God are **พระเจ้า** at every level.
Other gods are **พระ** (a god) or **เทพเจ้า** (L, B) / **เทพเจ้า** (R) where
the English says "gods"; an idol is **รูปเคารพ**.

### Lord: *องค์พระผู้เป็นเจ้า*

*Kyrios* used of God or of the risen Jesus is **องค์พระผู้เป็นเจ้า** at every
level; "our Lord Jesus Christ" is **พระเยซูคริสต์องค์พระผู้เป็นเจ้าของเรา**
(with the christos span, section 8). Addressed to Jesus during his ministry
("Lord!"), it is **องค์พระผู้เป็นเจ้า** at L and B and **พระองค์เจ้าข้า** at R;
where the English reads "sir" (a stranger's courtesy, John 4:11), it is
**ท่านเจ้าข้า**. A human master or owner is **นาย** (เจ้านาย at R).

### The divine name: *องค์พระผู้เป็นเจ้า* by default, *พระยาห์เวห์* as the setting

Wherever the English has a `divine_name` span, Thai has
`{{divine_name:องค์พระผู้เป็นเจ้า|พระยาห์เวห์}}`. The default keeps the
ancient custom of saying "the Lord" for the name, as the English "the LORD"
does; the setting gives the name as most scholars think it was said, in the
form the Thai Standard Version 2011 also uses. Never พระเยโฮวาห์.

### Pronouns for God: no `deity_pronoun` spans

Thai has no capital letters. God, Jesus and the Holy Spirit are **พระองค์**
in the third person and in address, at every level. `scripts/settings_parity.py`
lists (th, deity_pronoun) as by design.

## 5. The royal register, address and speakers

### Who is spoken of in the royal register

- **God, Jesus and the Holy Spirit**, by the narrator and by every speaker
  who is not hostile, at every level.
- **Kings and queens** in office (Herod, Caesar, David), at L and B; at R,
  plain verbs with ทรง only where it reads naturally.
- Not: angels, priests, governors, the disciples, crowds. Pilate is plain.
- **Hostile speakers** (the accusers, the mockers, the demons) use plain
  words of Jesus: เขา, คนนี้, พูด. The narrator still uses the royal
  register in the same sentence.

### The royal words

| Plain | Royal (God, Jesus) | Levels |
|---|---|---|
| พูด, บอก (speak) | ตรัส | all |
| ไป, มา (go, come) | เสด็จ, เสด็จไป, เสด็จมา | all |
| นั่ง, อยู่ (sit, stay) | ประทับ | all |
| เห็น, มอง (see, look) | ทอดพระเนตร (L, B); ทรงเห็น (R) | |
| ได้ยิน (hear) | ทรงได้ยิน; สดับ only in poetry | all |
| กิน (eat) | เสวย (L, B); รับประทาน (R) | |
| นอน (sleep, lie down) | บรรทม (L, B); ทรงหลับ (R) | |
| ตาย (die) | สิ้นพระชนม์ | all |
| เกิด (be born) | ประสูติ | all |
| มือ, เท้า, ตา, เลือด, กาย | พระหัตถ์, พระบาท, พระเนตร, พระโลหิต, พระกาย | all |
| ชื่อ, คำ, ใจ, ประสงค์ | พระนาม, พระวจนะ, พระทัย, พระประสงค์ | all |
| other verbs | ทรง + verb (ทรงรักษา, ทรงสอน, ทรงอธิษฐาน) | all |

Speaking **to** God, Jesus or a king is **ทูล** (ทูลว่า, ทูลถาม) at every
level; asking him for something is **ทูลขอ**.

### Address

- **People to God** in prayer: **พระองค์** (you), **ข้าพระองค์** (I),
  **ข้าพระองค์ทั้งหลาย** (we) at every level, and a prayer opens with
  **ข้าแต่** before the name (ข้าแต่พระบิดา) at every level.
- **People to Jesus**: the disciples and petitioners say **พระองค์** and
  **ข้าพระองค์** at L and B; at R, พระองค์ and **ข้าพเจ้า**.
- **Jesus to people**: **เรา** (I) and **ท่าน** / **ท่านทั้งหลาย** (you) at L
  and B; **เรา** and **ท่าน** / **พวกท่าน** at R. To a child or a disciple in
  tenderness, **ลูกเอ๋ย** (Mark 5:34, 10:24) where the Greek has a vocative.
- **God speaking**: **เรา** (I), **เจ้า** / **เจ้าทั้งหลาย** (you) to people.
- **People to people**: **ท่าน** to equals and superiors; **เจ้า** from a
  superior to an inferior and in rebuke; **ข้าพเจ้า** (I) in formal speech at
  L and B. At R, a man says **ผม** and a woman **ฉัน** in ordinary speech,
  ข้าพเจ้า before a ruler. **แก** and **มัน** only for contempt in the Greek
  (the mockers, Matthew 27:40).
- **No polite particles** (ครับ, ค่ะ, คะ, จ้ะ, นะ) at any level: they belong
  to speech, not to scripture, and would mark speakers' sex in a way the
  original does not. **เถิด** and **เถอะ** (let us), **เทอญ** (amen-like close)
  only where the Greek has a jussive or a blessing.

### Brothers and sisters

Thai **พี่น้อง** already means brothers and sisters, so *adelphoi* addressed
to believers is **พี่น้อง** / **พี่น้องทั้งหลาย** with no gender span; only
male siblings by birth are **พี่น้องชาย** where the Greek means them.

### Verbs of speaking

"Answered and said" is ตอบว่า at L and B, and ตอบ (or nothing) at R.
"Said" introducing speech is ว่า after the verb: พระเยซูตรัสว่า, เขาทูลว่า.

## 6. Names

- Names take the **established Thai church form** (that of the Thai Standard
  Version, which most Thai Christians know), in Royal Institute spelling:
  พระเยซู, เปโตร, ยอห์น, มารีย์, เยรูซาเล็ม, กาลิลี. Names are not wording,
  so sharing them is not copying. `docs/thai-terms.md` lists them.
- Jesus is always **พระเยซู** (never เยซู alone, except in a hostile mouth:
  "เยซูชาวนาซาเร็ธ" said by a demon or an accuser).
- A name not in the glossary is written from the Greek or Hebrew in the
  Thai Standard Version's pattern and added to the glossary in the same
  pull request.

## 7. Words for the whole Bible

`docs/thai-terms.md` section 2 is the full list; the most frequent:

| Term | Thai |
|---|---|
| grace | พระคุณ |
| glory (of God) | พระสิริ; (of people) ศักดิ์ศรี, สง่าราศี |
| faith, believe | ความเชื่อ, เชื่อ |
| righteousness, righteous | ความชอบธรรม, ชอบธรรม |
| sin, sinner | บาป, คนบาป |
| repent | กลับใจ |
| forgive | ยกโทษ |
| salvation, save | ความรอด, ช่วยให้รอด |
| kingdom of God / of heaven | อาณาจักรของพระเจ้า / อาณาจักรสวรรค์ |
| gospel | ข่าวประเสริฐ |
| Son of Man | บุตรมนุษย์ |
| Holy Spirit | พระวิญญาณบริสุทธิ์ |
| eternal life | ชีวิตนิรันดร์ |
| disciple | สาวก |
| apostle | อัครทูต |
| baptize | ให้บัพติศมา |
| the Word (John 1) | พระวาทะ |
| love (agapē) | ความรัก |
| covenant | พันธสัญญา |
| church (ekklēsia) | คริสตจักร |

## 8. Reader settings in Thai

Settings change wording, never meaning, exactly as in English.

- `divine_name`: `{{divine_name:องค์พระผู้เป็นเจ้า|พระยาห์เวห์}}` (section 4).
- `christos`: every *Christos* is `{{christos:พระคริสต์|พระเมสสิยาห์}}`, at
  every level. In "Jesus Christ" the span follows พระเยซู with no space and
  without its own พระ: `พระเยซู{{christos:คริสต์|เมสสิยาห์}}`; "Christ Jesus"
  is `{{christos:พระคริสต์|พระเมสสิยาห์}}เยซู`. Where the Greek glosses the
  word itself (John 1:41, 4:25), both words are written plainly with no
  span, with a decision. A span may stand right beside Thai letters
  (`owb/markup.py` treats Thai as written without spaces).
- `deity_pronoun`: **none, and it has no effect in Thai** (section 4).
- `gender`: Thai's ordinary words for people (คน, มนุษย์, ผู้ที่, ใคร,
  ทุกคน, พี่น้อง, บุตร, ลูก) and its third-person pronoun เขา already include
  women, so Thai needs **very few gender spans**: only where Thai really has
  two wordings and the English has a span, as `{{gender:ทุกคน|ผู้ชายทุกคน}}`
  where *anēr* means people in general. Never for God, Christ, the Son of
  Man or named men. A setting_alternative decision records the difference
  from the English the first time in a passage; `scripts/settings_parity.py`
  lists (th, gender) as documented here.
- `units`: metric by default, the original unit as the alternative, as in
  every language but English: `{{units:ประมาณ 3 กิโลเมตร|15 สเตเดีย}}`.
  Literal keeps the original unit with no span. Coins: the value in wages by
  default and the coin as the alternative (`{{units:ค่าจ้างหนึ่งวัน|หนึ่ง
  เดนาริอัน}}`). This differs from the English (US units) and needs a
  rendering decision the first time in a passage. The conversions are the
  English ones (`docs/thai-terms.md` section 5).
- `plural_you` is Spanish only; `god_term` is Chinese only.
- A setting span holds no quotation marks (`owb/markup.py` checks).

## 9. Buddhist vocabulary

Thai's religious vocabulary grew up around Buddhism, and the Thai church has
long since given many of its words a Christian sense (บาป, สวรรค์, นรก,
วิญญาณ, พระคุณ, อธิษฐาน). Use the words the church has settled; do not
reach for a Buddhist term the church does not use, because it carries a
doctrine with it:

- **บุญ** (merit) never for grace or reward; reward is **บำเหน็จ** (L, B) /
  **รางวัล** (R).
- **กรรม** (karma) never for deeds or their consequences; deeds are
  **การกระทำ**.
- **นิพพาน**, **ศีล**, **บวช**, **ภิกษุ** never.
- **พระ** as a prefix only for God, Jesus, the Spirit and what is theirs
  (พระวิหาร, พระคัมภีร์, พระบัญญัติ), never for priests or prophets.
- **ธรรม** only in the settled compounds (ธรรมบัญญัติ, ธรรมศาลา, ธรรมาจารย์,
  ความชอบธรรม).

## 10. Spelling, punctuation and typography

- **Spelling** follows the Royal Institute dictionary (พจนานุกรมฉบับ
  ราชบัณฑิตยสถาน). Type ำ (U+0E33), never nikhahit + sara aa; tone marks
  after upper or lower vowels. Text is NFC.
- **Spaces.** No spaces between words. One space ends a clause or a sentence
  where a Thai writer would pause; one space before and after ๆ is not
  used: ๆ follows its word and a space follows it (ต่าง ๆ). A space also
  sets off a number or a Latin word from the Thai around it.
- **No full stop and no comma.** Thai ends a sentence with a space, and a
  verse that ends a sentence ends with its last word. The question mark
  **?** ends a question at every level, and **!** a strong exclamation where
  the Greek or Hebrew has one; neither is preceded by a space. The site's
  checks accept a Thai letter as the end of a verse for this reason
  (`scripts/check_verses_of_the_day.py`).
- **Quotation marks** “ ” outside, ‘ ’ inside, no space inside the marks.
- **Digits** are ASCII (0–9) in the records and on the page, as modern Thai
  Bibles print them. Numbers the English writes in words are Thai words
  (สิบสองคน); those it writes in digits are digits.
- **Square brackets** [ ] at Literal only (section 3).

## 11. Grammar at each level

- Thai verbs do not change for tense: time comes from context and from ได้
  (past, achieved), แล้ว (completed), จะ (future), กำลัง (in progress). Use
  them only where the sense needs them; a string of แล้ว is a sign of
  translationese.
- The **passive**: ถูก for what is suffered (ถูกตรึงที่กางเขน), ได้รับ for what
  is received (ได้รับการยกโทษ). At B and R prefer an active sentence where
  the agent is known.
- **Pronouns** may be dropped at B and R where Thai would drop them; L keeps
  the original's.
- **Classifiers** with numbers and demonstratives (สาวกสิบสองคน, ขนมปังห้า
  ก้อน) at every level.

## 12. Poetry, headings and the Old Testament

- Poetry keeps the record's `\q ` lines. Thai verse forms (กลอน) are not
  imitated: the lines are plain Thai with the original's parallelism.
- Headings and summaries for each book (`data/headings/`,
  `data/summaries/`) are written in Thai from our own text, as for every
  language.
- The Old Testament, when it comes, follows this file; `docs/thai-terms.md`
  will grow a section for it.

## 13. Search

Thai is written without spaces, so the site and the API search it by
character pairs, as Japanese and Chinese (`backend/translation/search.py`,
`web/search.js`): a word is found wherever it stands in a clause.

## 14. Drafting book by book

1. **Check the book is free** (`check-book-before-translating` skill) and
   that the English is drafted.
2. **Read this file, `docs/thai-terms.md` and the book's English terms
   notes.** The glossary's form is the form.
3. **Draft each record at L, then B, then R**, from the Greek or Hebrew,
   the gloss and the meaning decisions. Keep the English record's verse
   markers, line breaks and quotations (section 2).
4. **Compare with the Thai Bibles** (section 1) and rewrite what is too
   close (Settled). Make a tab-separated "VERSE_ID<TAB>text" file of each,
   kept outside the repository, and run
   `python3 scripts/ngram_overlap.py --language th --no-open-bibles --extra
   thsv=<file> --extra tkjv=<file> --min 7 content/BOOK/*.json` with
   PyThaiNLP installed (`pip install pythainlp`), so that Thai is cut into
   words: no Balanced or Readable run of 7 or more, no Literal run of 10 or
   more, and none in a well-known verse. Without PyThaiNLP the tool compares
   character clusters and says so.
5. **Write the decisions** (section 2): the first use in the book of a
   glossary choice, a name not in the glossary, every setting span that
   differs from the English, every speaker given the plain register for
   Jesus.
6. **Add new names and terms** to `docs/thai-terms.md` in the same pull
   request.
7. **Before the pull request, search the book's Thai** for what this file
   excludes, at every level: polite particles (ครับ, ค่ะ, คะ, จ้ะ, นะ), a Latin
   full stop or comma, Thai digits (๐–๙), พระเยโฮวาห์, บุญ and กรรม (outside a
   decision), a `deity_pronoun` span, nikhahit + sara aa, and a *Christos*
   with no christos span.
8. **Headings and summaries** for the book in Thai, from our own text.
9. One pull request per book; `scripts/check.sh` must pass.

## 15. Defaults for the founder to confirm

Each of these decides the wording of thousands of verses. Drafting follows
them as written; the founder confirms or changes each once, and the outcome
is recorded under "Settled" at the top of this file.

1. **God is พระเจ้า** at every level.
2. **YHWH**: `{{divine_name:องค์พระผู้เป็นเจ้า|พระยาห์เวห์}}`. The alternative
   is พระยาห์เวห์ as the default, as the Thai Standard Version 2011 prints.
3. **Jesus is พระเยซู and Christ `{{christos:พระคริสต์|พระเมสสิยาห์}}`.**
4. **The royal register for God, Jesus and the Spirit at every level**,
   lighter at Readable, and for kings at Literal and Balanced (section 5).
   The alternative is plain Thai at Readable, as some youth Bibles do.
5. **Address**: Jesus says เรา and ท่าน / ท่านทั้งหลาย; people say พระองค์ and
   ข้าพระองค์ to God and Jesus; no polite particles.
6. **Digits**: ASCII digits, as modern Thai Bibles print them. The
   alternative is Thai digits (๐–๙) on the page, which the site can show as
   it does Persian and Bengali digits.
7. **No full stop**: sentences end with a space; ? and ! where the original
   asks or exclaims.
8. **The Word (John 1) is พระวาทะ**; the alternative is พระวจนะ, which Thai
   also uses for "the word of God" in general.
9. **The kingdom is อาณาจักร** (of God, of heaven) at every level; the
   alternative is แผ่นดิน, as the 1971 Bible.
10. **Level names**: ตามตัวอักษร, สมดุล, อ่านง่าย.
11. **Comparison Bibles and the overlap rule** (Settled and section 1).

## 16. Status

A Thai rendering added to a record does not change its status. Nothing is
marked reviewed by an AI.
