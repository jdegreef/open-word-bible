# Urdu style guide

How Open Word Bible drafts Urdu (اردو), in the standard written Urdu of
Pakistan and of Urdu readers in India and abroad, as the Urdu church reads
it. It builds on `docs/english-style.md`, which still covers everything that
is not about wording: sources, one record per sentence, the three levels,
decisions and status. It also builds on each book's terms notes
(`docs/john-terms.md` and the others): their book-wide choices hold in Urdu
unless this file says otherwise. `docs/urdu-terms.md` is the glossary,
growing book by book from the Gospels. Where this file and the founder's
Translation Charter disagree, the Charter wins; fix this file.

**Status: registration.** No Urdu text is drafted yet; Matthew, Mark, Luke
and John come first. Every Urdu record will be `ai_draft`. The level names,
the grammar words in `owb/morph.py`, the register and address rules, the
name forms and the key terms below were written before drafting so that
books drafted in parallel agree, and a native reviewer is expected to
change some of them. Section 15 lists the defaults for the founder to
confirm.

Reviewers: start with
[`docs/review-notes/ur-review-checklist.md`](review-notes/ur-review-checklist.md).

## 1. Sources and independence

- Translate from the Greek (and, later, the Hebrew and Aramaic), never from
  the English. The English renderings and the literal gloss show how a
  sentence was read; the meaning decisions say what it means. Urdu says that
  meaning in its own way.
- **Never reproduce the wording of a copyrighted Urdu Bible**: the Urdu
  Geo Version (اردو جیو ورژن, 2019), Biblica's Urdu Contemporary Version
  (اردو ہم عصر ترجمہ), the Pakistan Bible Society's revised editions, the
  Catholic Urdu Bible and the others. The Urdu Revised Version (کتابِ
  مقدس, the 1930s revision of the nineteenth-century Urdu Bible) is the
  church's familiar text; treat it as comparison only. Open Word Bible's
  text is its own.
- **The comparison Bible on the site** is Biblica's Open Urdu Contemporary
  Version (`urdoucv` on eBible.org, CC BY-SA 4.0), loaded for the staff
  overlap report (`backend/staff/overlap.py`) to measure how close a draft
  runs to it. It is a check, never a source: do not open it while drafting
  a verse.
- The familiar passages pull hardest toward the Revised Version: the
  Lord's Prayer (اے ہمارے باپ تو جو آسمان پر ہے), the Beatitudes, John 1 and
  3:16, Luke 2, Psalm 23, 1 Corinthians 13. Draft from the gloss and the
  English levels, then rewrite any sentence that matches a well-known
  version for more than a short common phrase.
- The vocabulary of this file and the glossary is the church's shared
  vocabulary (فضل, کاہن, روح القدس, بپتسمہ), and the names are the
  conventional forms; using them is not copying wording. A clause is
  wording.
- **Urdu, Hindi, Persian and Arabic.** Urdu shares its grammar with Hindi,
  its script and much vocabulary with Persian, and its religious vocabulary
  with Arabic; Urdu Muslims know many biblical people under their Qur'anic
  names (عیسیٰ, موسیٰ, ابراہیم, داؤد). Use the forms the Urdu church and its
  Bibles use (section 6). Do not copy wording from a Hindi, Persian or
  Arabic Bible, and do not carry over the Hindi drafts' word choices: the
  Hindi परमेश्वर and यीशु are not Urdu, and Sanskrit-derived words that
  spoken Hindustani shares (प्रभु, पवित्र आत्मा) have their own Urdu
  equivalents (خداوند, روح القدس).
- Never type Greek or Hebrew. A Greek or Hebrew word quoted in a decision is
  copied from the record's source text or from MACULA. **(checked)**

## 2. The record

- Add `"ur": {"L": ..., "B": ..., "R": ...}` to each record's `renderings`,
  after the other languages. Every level is required. **(checked)**
- The text is stored in logical (typed) order, as every language's is. The
  site sets direction; never add a direction mark (U+200E, U+200F, U+202A to
  U+202E, U+2066 to U+2069) to a rendering. **(checked)**
- Keep the `\v N ` verse markers in every Urdu level, in the order the
  English has them, with ASCII digits (`\v 3 `). **(checked)** The marker
  comes straight after the punctuation that ends the previous verse's
  words, with one space after the number: `...تمہارا ایمان۔ \v 3 کیونکہ`.
  Urdu puts the verb last, so a sentence running across verses often wants
  its parts in another order. Keep each verse's content after its own
  marker as far as Urdu allows (split at a comma, or make two sentences at
  Balanced and Readable); where content has to cross a verse boundary, say
  so in a `word_order` rendering decision.
- The meaning decisions are shared: do not change them. Urdu needs only its
  own rendering decisions, with ids `r-ur-1`, `r-ur-2`, ... counted from 1
  in each record, `"layer": "rendering"`, `"language": "ur"`, the `levels`
  they apply to, and a wording category (word_choice, word_order, register,
  supplied_words, setting_alternative). **(checked)**
- Decision text (`choice`, `alternatives`, `reason`) is in **English**, like
  the other languages' decisions. Quote the Urdu words under discussion
  ("\"فضل\" rather than \"مہربانی\""). The site tells Urdu readers that notes
  are in English for now.
- Write an Urdu rendering decision where Urdu had to choose and a reader
  might ask why: a word chosen over a familiar church alternative; an
  address form (تو, تم or آپ); a verse boundary moved; a setting span that
  differs from the English one; or a term settled here for the whole book
  (note it once, where it first appears in a passage). Do not repeat the
  English rendering decisions. Typical density: zero to two per sentence.
- **Quotations keep the English structure.** The red letters
  (`data/words_of_jesus/`) count a sentence's quotations from its marks, in
  every language. So each Urdu level opens and closes the same quotations,
  in the same order, as the English level: no quotation added, dropped,
  merged or split. A sentence that begins or ends inside a speech does so
  in Urdu too.

## 3. The three levels in Urdu

The level names on the site are **لفظی** (Literal), **متوازن** (Balanced)
and **آسان** (Readable).

**Literal (لفظی, OWB-L).** Keeps the source's words and grammar as far as
Urdu can: participles as clauses (… کر کے, … ہوئے), the chain of "and ...
and ..." as اور ... اور ..., the Semitic idioms word for word (منہ کے بل
گرا, اپنا منہ کھول کر کہا). Words Urdu needs but the source lacks go in
[square brackets] (ASCII `[` `]`, as in every language). Keep the historic
present (کہتا ہے, آتا ہے) where the source has it. Literal may read
stiffly; it must not be wrong Urdu.

**Balanced (متوازن, OWB-B).** Careful standard written Urdu, the register
of a good public reading in church. Tracks the source closely; no brackets.
Church words stay where they are the living word for the thing (فضل, توبہ,
خدا کی بادشاہی, سردار کاہن). The Revised Version's old forms are not used:
no singular تو for a plain "you" between people where today's Urdu says تم,
no archaic verb forms (کہیو, جائیو), no اے for every address.

**Readable (آسان, OWB-R).** Plain written Urdu for new and young readers,
and for readers whose Urdu is a second language (many Punjabi, Sindhi and
Pashto speakers read the Bible in Urdu): short sentences, common words,
everyday words over learned Arabic and Persian ones where both are current
(معافی over مغفرت). Explains idioms and may make explicit what the context
implies, as the English Readable does, with a decision where the English
has one. Still written Urdu: never the spoken contractions or Punjabi forms.

## 4. God, the Lord and the divine name

- **God** (*theos*; *Elohim*, *El*, *Eloah*) is خدا at every level, as every
  Urdu Bible has it. Other gods are دیوتا or معبود by context; idols بت.
  اللہ is not used for the God of Israel: it is the Muslim name and the word
  of Arabic Bibles, not of the Urdu church's (the Catholic Urdu Bible's use
  of it is a reviewer's question, section 15). پرمیشور is Hindi.
- **Lord** (*kyrios* of God or Jesus; *ʾAdonai*) is خداوند. To a man, or for
  a master in a parable: مالک (master), آقا (L, B) or مالک (R); "Sir" to a
  stranger: جناب (B, R), اے مالک (L).
- **The divine name** (YHWH) is `{{divine_name:خداوند|یاہوے}}` at every
  level: خداوند by default, the usual form in Urdu Bibles, with the name
  itself as the reader setting, as the English has LORD / Yahweh. A
  postposition goes outside the span (`{{divine_name:خداوند|یاہوے}} کا
  کلام`). یہوواہ (Jehovah) is not used.
- **YHWH and *ʾAdonai*.** Because خداوند is both, as प्रभु is in Hindi and
  主 in Japanese, the first record of each book says how a reader can tell
  them apart (the span). *ʾAdonai* never takes a span; YHWH never stands
  outside one.
- ***ʾAdonai* YHWH** ("the Lord GOD") is `خداوند {{divine_name:خدا|یاہوے}}`.
  YHWH *Elohim* ("the LORD God") is `{{divine_name:خداوند|یاہوے}} خدا`.
- ***Yah*** is `{{divine_name:خداوند|یاہ}}`; *Hallelu Yah*: `{{divine_name:خداوند|یاہ}} کی
  حمد کرو`; where the English keeps "Hallelujah" (Revelation 19): ہللویاہ,
  no span.
- **Pronouns for God.** Urdu has no capital letters, and its third-person
  pronouns (وہ, یہ) are the same for everyone, so the `deity_pronoun`
  setting has nothing to change: Urdu renderings have **no** deity_pronoun
  spans. Respect comes from address and verb forms (section 5). The first
  record of a passage file says so once where the English has a span.

## 5. Address, register and speech

The source has one "you" in the singular and one in the plural; Urdu has
three levels (تو intimate or to God, تم familiar, آپ respectful), and verbs
that agree with them. These choices are wording, the same meaning in other
clothes, so they are rendering decisions, never meaning decisions.

- **"You" to God** is تو at every level, as Urdu prayer and the Urdu Bible
  address God (اے ہمارے باپ، تو جو آسمان پر ہے). A reviewer may prefer آپ
  at R, as some modern Urdu prayer does (section 15).
- **"You" to Jesus** is آپ at Balanced and Readable, from his disciples,
  petitioners and strangers alike, as today's Urdu speaks to a teacher;
  تو at Literal, as the source has one singular form. His enemies and the
  mockers at the cross say تو at every level (تو جو ہیکل کو ڈھاتا ہے).
- **Jesus speaking** says تم to his disciples and to crowds, and to one
  person, at Balanced and Readable; تو at Literal for a singular. He
  says تو to demons and unclean spirits at every level.
- **Among people.** آپ to kings, governors, masters, elders and strangers
  from those below them, at Balanced and Readable; تم between equals and
  from above; تو to a servant only where the scene's harshness is the point.
  Literal keeps تو for every singular "you". Keep a speaker's form through a
  scene. **"You" plural** is تم at every level, آپ لوگ where a crowd or a
  council is addressed with respect at B and R.
- **Verbs for God's and Jesus' speech.** The narrator writes فرمایا (from
  فرمانا) for God speaking at Literal and Balanced, کہا at Readable. For
  Jesus, کہا at every level, as the Gospels' narration is plain, with
  فرمایا only in the set formula "Jesus answered and said" at L where the
  English Literal keeps it (section 11).
- **Agreement.** God and Jesus take **singular** verbs in narration (یسوع
  آیا, یسوع نے کہا), as every Urdu Bible writes them; the honorific plural
  (یسوع آئے) is common in Urdu sermons and is a question for the founder
  and reviewers (section 15). A reviewer changing it changes every Gospel,
  so it is settled before the second book.
- **Pronouns.** God and Jesus speak of themselves as میں. Urdu leaves the
  subject pronoun out where the verb shows it; do not add وہ for God or
  Jesus where the verb or a name will do. Never ہم for one person except
  where the English has "we".
- **Narrative** is in the simple past (کہا, گیا, آیا) at every level; the
  past continuous (کہتا تھا, کہہ رہا تھا) where the source has an
  imperfect of ongoing or repeated action. The ergative نے follows the
  grammar, not the level.
- **Commands**: the plain imperative in the form of the address (جاؤ, آؤ,
  پیار کرو to تم; جا, آ to تو) at L and B; R may soften (… کرنا چاہیے) where
  the English Readable does. The negative is مت (مت ڈرو) at every level;
  نہ (نہ ڈرو) where Urdu needs it in a clause.

### Brothers and sisters

*adelphoi* meaning the believers is `{{gender:بھائیو اور بہنو|بھائیو}}` as an
address and `{{gender:بھائی بہن|بھائی}}` elsewhere, at every level. A single
brother in the faith: `{{gender:بھائی یا بہن|بھائی}}`. Urdu words for people
are often already inclusive (لوگ, انسان, آدمی in its general sense, کوئی,
سب), so no span is needed where the English spans "people / men"; note it
once per passage (setting_alternative). "Sons" meaning members or heirs
(sons of the kingdom, of Gehenna, of the prophets' murderers) is فرزند,
which serves for a son or a daughter, with a span where the English has one
(`{{gender:فرزند|بیٹے}}`); اولاد for descendants. بچے reads as young
children, so it is kept for children in age.

## 6. Names

### Principles

- **The forms of the Urdu Bible and church**: یسوع (Jesus), مسیح, یوحنا
  بپتسمہ دینے والا, پطرس, پولس, موسیٰ, ابرہام, داؤد, مریم, یوسف. A name in
  the glossary is written as the glossary has it.
- **Jesus is یسوع**, the name the Urdu church prays in (یسوع مسیح). The
  Qur'anic عیسیٰ, which the Geo Version uses for Muslim readers, is a
  founder decision (section 15), not a drafter's.
- **Places that still exist** take their modern Urdu names where those are
  the Bible's own (مصر, دمشق, روم, شام for Syria).
- **A name not in the glossary**: transliterate the Greek or Hebrew form by
  the same patterns the Urdu Bible uses (Greek -os as -س: پطرس, فلپّس;
  ש as ش, צ as ص, ח as ح, ע as ع where the tradition writes it), and add it
  to "Added while drafting" in `docs/urdu-terms.md` in the same pull
  request, with a decision where it first appears.
- No vowel signs on names, except the standing alif (ٰ) in the forms that
  always carry it (عیسیٰ, موسیٰ, یحییٰ, اعلیٰ) and a name a reader would
  misread without one, where it first appears in a book, at Literal.

### Book names

The names of `data/books.json`, as the Urdu Bible lists them: پیدایش,
خروج, احبار, گنتی, استثنا … مکاشفہ; Gospels without انجیل in the book list
(متی, مرقس, لوقا, یوحنا), the letters by their addressees with the oblique
plural (رومیوں, کرنتھیوں, عبرانیوں), and numbered books as 1 سموئیل, 2 کرنتھیوں
(ASCII digits in `data/books.json`, which the site shows as Urdu digits).
A Psalm is زبور (زبور ۲۳), the book زبور.

## 7. Spelling and typography

- **Letters.** Urdu's own letters, never the Arabic look-alikes that an
  Arabic keyboard or an old converter types: ی (U+06CC) and ے (U+06D2),
  never ي (U+064A) or ى (U+0649); ک (U+06A9), never ك (U+0643); ہ (U+06C1,
  gol he) and ھ (U+06BE, do-chashmi he, only in aspirates: بھائی, پھر,
  ٹھیک), never ه (U+0647); ۃ (U+06C3), never ة (U+0629). **(checked)** The
  retroflex and nasal letters are ٹ ڈ ڑ ں.
- **Digits**, where a digit is written in the text, are the Urdu digits
  ۰۱۲۳۴۵۶۷۸۹ (U+06F0 to U+06F9, the code points Persian uses; Urdu fonts
  draw 4, 6 and 7 in Urdu's own shapes), never the Arabic-Indic ٠١٢٣
  (U+0660 to U+0669). **(checked)**
- **Spacing and joining.** Words are separated by a full space, compounds
  too (بپتسمہ دینے والا, روح القدس, ابن آدم), as Urdu print sets them. Do
  not use the zero-width non-joiner or a Latin hyphen inside a word.
- **Ezafe** is not written with a kasra in running text (خدا کا کلام is
  preferred where Urdu has a choice; ابن آدم, روح القدس), except in fixed
  Persian phrases where the church writes it (عیدِ فسح is written عید فسح).
  Vowel signs (zabar, zer, pesh, tashdid, jazm) are not written, except to
  prevent a misreading (section 6).
- **Punctuation.** The Urdu full stop ۔ (U+06D4) ends a sentence. The
  comma ، (U+060C), semicolon ؛ (U+061B) and question mark ؟ (U+061F) are
  the Arabic-script ones; the colon and exclamation mark are ASCII (: !).
  The ASCII full stop, comma, semicolon and question mark are not used in
  Urdu text. The dash is — (U+2014), the ellipsis … (U+2026).
- **Quotation marks** are typed straight in the records, `"` outside and
  `'` for a quotation inside a quotation, as the English, Hindi and Punjabi
  records are; the site shows them curly. A sentence ends with its own mark
  inside the closing quotation mark (یسوع نے کہا: "میرے پیچھے ہو لو۔"), so
  the verse reads as a sentence on its own. Words a speech is introduced by
  end with a colon. Never type curly “ ” or guillemets in an Urdu record:
  the red letters (`owb/markup.py`) read speech from the straight marks.
- **Numbers.** In running text, numbers in words, as Urdu Bibles write
  them (بارہ شاگرد, تیسرے دن, پانچ ہزار آدمی), modern measures too where
  the words read easily (`{{units:تقریباً اٹھارہ کلو|تین پیمانہ}}`). Where a
  digit is needed, the record keeps ASCII digits, like every record; the
  site shows them as Urdu digits (`build_site.localize_digits`).
  Chapter and verse references in decisions stay in English form (1:2), and
  verse markers are ASCII. The site shows verse and chapter numbers,
  references and counts in Urdu digits (`"digits"` in
  `data/languages.json`); the records keep ASCII.
- **No direction marks, no tatweel** (ـ U+0640), no presentation forms
  (U+FB50 to U+FEFF): the plain letters only.

## 8. Words for the whole Bible

The New Testament's words, and those both Testaments share.
`docs/urdu-terms.md` has the names and the rest. Below, *dn* is
`{{divine_name:خداوند|یاہوے}}`.

| Greek / Hebrew (English) | Urdu | Notes |
|---|---|---|
| God | خدا | Every level. |
| Lord (*kyrios* of God or Jesus) | خداوند | "Lord!" as an address: اے خداوند (L, B), خداوند (R). |
| Jesus | یسوع | یسوع مسیح; section 6. |
| Christ | مسیح | No christos span (section 9). |
| Messiah (*Messias*, John 1:41; 4:25) | مسیحا | |
| Holy Spirit; the Spirit | روح القدس; روح | خدا کا روح where the source has "Spirit of God"; R may say پاک روح with a decision. |
| kingdom of God; of heaven | خدا کی بادشاہی; آسمان کی بادشاہی | Every level. |
| Son of Man | ابن آدم | A title, every level; never under the gender setting. |
| Son of God; Son of David | خدا کا بیٹا; ابن داؤد | "Son of David" as an address: اے ابن داؤد. |
| Father (God) | باپ; اے باپ; ہمارا باپ | *Abba*: ابّا، اے باپ. |
| disciple(s) | شاگرد | |
| apostle | رسول | |
| prophet | نبی; نبیوں | |
| the Law; the Law and the Prophets | شریعت; توریت اور نبیوں کے صحیفے (B, R), شریعت اور انبیا (L) | توریت for the Torah as a book. |
| scribes | شریعت کے عالم (B, R); فقیہ (L) | |
| Pharisees; Sadducees | فریسی; صدوقی | |
| chief priests; high priest | اعلیٰ کاہن; سردار کاہن | Plural اعلیٰ کاہنوں; one high priest سردار کاہن. |
| priest; Levite | کاہن; لاوی | |
| elders | بزرگ; قوم کے بزرگ | |
| tax collectors; sinners | محصول لینے والے; گنہگار | |
| Gentiles, nations | غیر یہودی (B, R); غیر قومیں (L) | "all the nations": سب قومیں. |
| synagogue; temple | عبادت خانہ; ہیکل | |
| Sabbath; Passover | سبت; عید فسح | |
| feast of Unleavened Bread | بے خمیری روٹی کی عید | |
| church, assembly | کلیسیا | جماعت for the assembly of Israel. |
| repent; repentance | توبہ کرنا; توبہ | |
| sin; sinner | گناہ; گنہگار | |
| believe; faith | ایمان لانا (come to believe), ایمان رکھنا (believe); ایمان | |
| grace | فضل | Key term, every level. |
| truth | سچائی | Key term. حق in "the Spirit of truth" at L only, with a decision. |
| glory; glorify | جلال; جلال دینا | Key term. |
| peace | اطمینان (inner, with God); صلح (between people); سلامتی (in a greeting) | A greeting: تمہاری سلامتی ہو (L, B), السلام علیکم is not used. |
| righteousness; righteous | راستبازی; راستباز | Key term. |
| justify | راستباز ٹھہرانا | |
| mercy; love (*agapē*) | رحم; محبت | محبت for *agapē* at every level; عشق is not used for it. |
| gospel, good news | خوشخبری | انجیل for the Gospel as a book only. |
| baptize; John the Baptist | بپتسمہ دینا; یوحنا بپتسمہ دینے والا | |
| angel | فرشتہ | |
| demon; unclean spirit | بدروح; ناپاک روح | |
| devil; Satan | ابلیس; شیطان | |
| heaven; Gehenna; Hades | آسمان; جہنم; عالم ارواح | |
| Truly I tell you (*amēn*) | میں تم سے سچ کہتا ہوں (B); آمین، میں تم سے کہتا ہوں (L); میں تمہیں سچ بتاتا ہوں (R) | In John doubled: آمین، آمین (L); میں تم سے بالکل سچ کہتا ہوں (B, R). |
| crowd | بھیڑ | |
| hypocrites | ریاکار | |
| Woe to you | تم پر افسوس | |
| eternal life | ہمیشہ کی زندگی | |
| cross; crucify | صلیب; مصلوب کرنا (L, B), صلیب پر چڑھانا (R) | |
| Amen; Hosanna | آمین; ہوشعنا | |
| Rabbi; Teacher | ربّی; استاد | |
| slave (*doulos*) | غلام (L); خادم (B, R) | As the English: Literal says slave, Balanced and Readable servant, except where slavery itself is the point (slave and free), where غلام stays at every level. |
| covenant | عہد | |
| holy; saints | پاک, مقدس; مقدسین (L, B), خدا کے لوگ (R) | |
| flesh (Paul's moral sense) | جسم (L, B, with a decision); گناہ آلود فطرت (R) | |
| world (*kosmos*) | دنیا | |
| forgive | معاف کرنا | |
| parable | تمثیل | |
| miracle, sign | معجزہ; نشان | *sēmeion* in John: نشان at L, معجزانہ نشان at B, معجزہ at R. |
| hesed (steadfast love) | شفقت (L); اٹل محبت (B); کبھی نہ ختم ہونے والی محبت (R) | One form per level. |

## 9. Reader settings in Urdu

Settings change wording, never meaning, exactly as in English.

- `divine_name`: `{{divine_name:خداوند|یاہوے}}` (section 4).
- `deity_pronoun`: **no spans** (section 4).
- `christos`: **no spans**, as in Hindi, Persian and Punjabi. مسیح is both
  the title in یسوع مسیح and the word Messiah itself, so the choice the
  English setting offers is already made. The first record of a passage
  file where the English spans *Christos* says so once.
- `gender`: section 5, "Brothers and sisters".
- `units`: metric by default, the original unit as the alternative:
  `{{units:تقریباً تین کلومیٹر|پندرہ سٹادیئم}}`. Literal keeps the original
  unit. Coins have no metric form: a `units` span gives the value in wages
  by default and the coin as the alternative (`{{units:ایک دن کی
  مزدوری|ایک دینار}}`), as the English does. Literal keeps the coin.
  A verb or adjective outside the span must agree with both wordings:
  دینار and توڑا are masculine, so where the span is the subject the
  default is masculine too (`{{units:پورے دن کا معاوضہ|ایک دینار}} ملا`,
  `{{units:چاندی کا ایک تھیلا|ایک توڑا}}`), or the sentence is turned so
  nothing agrees with it.
- `plural_you` is Spanish only, `god_term` Chinese only.
- A setting span holds no quotation marks (`owb/markup.py` checks), and its
  options have no space at their edges.

## 10. Poetry, headings and the Old Testament

- **Lines.** Poetry is set in lines, as `docs/english-style.md` section 10
  describes: each break inside a verse is a `\q ` marker. Urdu follows the
  English level exactly: where an English level has `\q` breaks, that Urdu
  level has the same number of lines, broken at Urdu's own phrase
  boundaries. Urdu has a great tradition of metre and rhyme (the ghazal,
  the Punjabi zabur); do not impose it on Hebrew poetry.
- **Section headings and summaries.** Where a book's
  `data/headings/<BOOK>.json` or `data/summaries/<BOOK>.json` has languages
  beside English, add `"ur"` beside them as each book is drafted, written
  from Open Word Bible's own Urdu wording, never the headings of an Urdu
  Bible. They are AI drafts until reviewed.
- The Old Testament's terms (offerings, sanctuary, officials) are added to
  `docs/urdu-terms.md` before its first Old Testament book is drafted.

## 11. Recurring formulas

One form each, in every book; the first record of a passage that uses one
notes it once.

| Source (English) | Literal | Balanced | Readable |
|---|---|---|---|
| Thus says the LORD | *dn* یوں فرماتا ہے | as L | *dn* کہتا ہے |
| The word of the LORD came to ... | *dn* کا کلام ... پر نازل ہوا | as L | *dn* نے ... سے کہا |
| behold (*idou*, *hinneh*) | دیکھو | دیکھو, or left out where it only marks attention | left out |
| and it came to pass (*egeneto*) | اور ایسا ہوا کہ / a time clause (جب ...) | left out, or a time clause | as B |
| answered and said | جواب میں کہا | جواب دیا | as B |
| fell on his face | منہ کے بل گرا | سجدے میں گرا | زمین پر جھک گیا |
| In that day | اس دن | as L | اس وقت |
| Fear not | مت ڈرو | as L | ڈرو نہیں |
| grace and peace to you | تمہیں فضل اور اطمینان حاصل ہوتا رہے | as L | خدا تم پر فضل کرے اور تمہیں اطمینان دے |
| it is written | لکھا ہے | as L | صحیفوں میں لکھا ہے |
| that it might be fulfilled | تاکہ پورا ہو جو ... کہا گیا تھا | as L | یوں وہ بات پوری ہوئی جو ... |

## 12. Drafting book by book

1. **Check the book is free** (`check-book-before-translating` skill) and
   that the English is drafted: Urdu is drafted from records that already
   have their meaning decisions.
2. **Read this file, `docs/urdu-terms.md`, and the book's English terms
   notes.** The glossary's form is the form.
3. **Draft each record at L, then B, then R**, from the Greek, the gloss,
   the meaning decisions and the English levels. Keep the English record's
   verse markers, line breaks and quotations (section 2).
4. **Check the overlap** with the Urdu Contemporary Version once the book
   is drafted (`scripts/ngram_overlap.py --language ur`, or the staff
   overlap report), and rewrite any clause that runs long with it.
5. **Write the decisions** (section 2): the first use in the book of a
   glossary choice, a name not in the glossary, every setting span that
   differs from the English, the address forms of each scene.
6. **Add new names** to `docs/urdu-terms.md` in the same pull request.
7. **Before the pull request, search the book's Urdu** at every level for
   what this file excludes: ي ى ك ه ة, Arabic-Indic digits, an ASCII `.`
   `,` `;` `?` in the text, curly quotes or guillemets, a direction mark, a
   vowel sign outside a listed name, اللہ, پرمیشور; and errors: یاہوے
   outside a `divine_name` span, a `deity_pronoun` or `christos` span.
8. **Headings and summaries** for the book in Urdu (section 10).
9. One pull request per book; `scripts/check.sh` must pass.

## 13. What the registration pull request needs

Steps 1-6 of `docs/adding-a-language.md`, and section 11 there (right to
left), in one pull request before any Urdu is drafted. Beyond the usual
files:

- **`data/languages.json`**: `{"code": "ur", "name": "Urdu", "native":
  "اردو", "quotes": "&ldquo;{}&rdquo;", "dir": "rtl", "digits":
  "۰۱۲۳۴۵۶۷۸۹"}`.
- **Nastaliq**: Noto Nastaliq Urdu in `web/fonts/`, first in the `--serif`
  and `--display` stacks on Urdu pages (`:root:lang(ur)`), with a taller
  line height; the interface keeps Noto Sans Arabic, which reads better at
  small sizes. Latin pages, and Arabic and Persian pages, never download it.
- **Catalog arrows** (`i18n/ur.json`): "Previous" points right, "Next"
  left.
- **Validation** (`owb/validate.py`): in `ur` renderings, refuse ي ى ك ه ة
  and Arabic-Indic digits, with tests.
- **Sentence ends**: ۔ and ؟ end a sentence in the verse-of-the-day checks
  and the level checks.
- **Search**: Postgres has no Urdu stemmer, so `ur` uses `owb_simple`;
  Arabic-script folding already reads Urdu digits in a query as ASCII.
- **`backend/staff/overlap.py`** `EDITION_LANGUAGE`: `urd`.
- **`owb/morph.py`**: grammar words in Urdu (اسم, فعل, صفت, واحد, جمع,
  مذکر, مؤنث, معروف, مجہول, امر, ...), for a reviewer to check.

## 14. Status

An Urdu rendering added to a record does not change its status. Nothing is
marked reviewed by an AI.

## 15. Defaults for the founder to confirm

Each decides the wording of thousands of verses. Drafting starts on these
defaults; a change revises every book drafted under it.

1. **Jesus**: یسوع (the Urdu church and Bible). Alternative: عیسیٰ (the
   Qur'anic form the Geo Version uses, for Muslim readers).
2. **YHWH**: `{{divine_name:خداوند|یاہوے}}`. Alternative: یاہوے by default.
3. **Christ**: مسیح with no christos span.
4. **Address**: تو to God at every level; آپ to Jesus at B and R; تم from
   Jesus to people at B and R; تو for every singular "you" at L.
   Alternative: آپ to God at R.
5. **Agreement**: singular verbs for God and Jesus in narration (یسوع
   آیا). Alternative: the honorific plural (یسوع آئے) at B and R.
6. **Verbs**: فرمایا for God's speech at L and B; کہا for Jesus.
7. **Holy Spirit**: روح القدس at every level. Alternative: پاک روح at R.
8. **Level names**: لفظی, متوازن, آسان.
9. **Numerals on the site**: verse and chapter numbers in Urdu digits
   (registered now). Alternative: ASCII digits, as most Pakistani print
   media use.
10. **Audience**: the standard written Urdu of Pakistan, which Indian Urdu
    readers read too.
