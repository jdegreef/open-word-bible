// Open Word Bible chapter reader. Data comes from the JSON block the build
// embeds in the page, with what every language's page of the chapter
// shares (window.OWB_CHAPTER: the sentence records with their meaning
// decisions, the source words, the cross-references), each language's
// text of the chapter (window.OWB_TEXTS: renderings, word links and
// rendering decisions) and what every chapter page of the language shares
// (window.OWB_LANG: the interface text, the book names), from the scripts
// the page loads first (scripts/build_site.py chapter_shared,
// chapter_language_data, reader_shared). All text is inserted with
// textContent.
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("owb-data").textContent);
  // A page in a language written right to left (<html dir="rtl">): left
  // and right keys and swipes turn the other way, and arrows point left.
  var RTL = document.documentElement.dir === "rtl", FORWARD = RTL ? "\u2190" : "\u2192";
  [window.OWB_LANG, window.OWB_CHAPTER].forEach(function (shared) {
    for (var k in shared) DATA[k] = shared[k];
  });
  // Decisions are written in English. Where a note is translated into the
  // page's language (DATA.notes, from data/notes/ while it is current with
  // its English), its words replace the English everywhere the reader shows
  // them; d.english marks a note still in English on another language's page.
  var NOTES = DATA.notes || {};
  function noteLanguage(r, ds) {
    var mine = NOTES[r.id] || {};
    ds.forEach(function (d) {
      var tr = mine[d.id];
      if (tr) {
        d.choice = tr.choice;
        d.alternatives = tr.alternatives;
        d.reason = tr.reason;
      }
      d.english = !tr && DATA.lang !== "en";
    });
    return ds;
  }
  DATA.records.forEach(function (r) { noteLanguage(r, r.decisions); });
  // "Notes are in English for now", where some of these are.
  function someEnglish(ds) { return ds.some(function (d) { return d.english; }); }
  // Each language's text joins the records as it arrives: the page's
  // language and any it falls back on come with the page, the one Parallel
  // sets beside it when chosen (loadText). Only the page language's rendering
  // decisions are shown, after the meaning decisions, as they always were.
  DATA.records.forEach(function (r) { r.renderings = {}; r.links = {}; r.ruby = {}; r.otherDecisions = {}; });
  var texts = {}, loadingText = {};
  function addText(code) {
    var text = window.OWB_TEXTS && window.OWB_TEXTS[code];
    if (!text || texts[code]) return;
    texts[code] = true;
    DATA.records.forEach(function (r) {
      if (text.renderings[r.id]) r.renderings[code] = text.renderings[r.id];
      if (text.links[r.id]) r.links[code] = text.links[r.id];
      if (text.ruby && text.ruby[r.id]) r.ruby[code] = text.ruby[r.id];
      if (code === DATA.lang && text.decisions[r.id]) r.decisions = r.decisions.concat(noteLanguage(r, text.decisions[r.id]));
      // Another language's rendering decisions, for the word card in
      // Parallel: why that language says it as it does.
      else if (text.decisions[r.id]) r.otherDecisions[code] = text.decisions[r.id];
    });
  }
  Object.keys(window.OWB_TEXTS || {}).forEach(addText);
  // Starts loading a language's text, if it is not here; true while it loads.
  function loadText(code) {
    if (texts[code] || !DATA.texts[code]) return false;
    if (!loadingText[code]) {
      loadingText[code] = true;
      var script = document.createElement("script");
      script.src = DATA.texts[code];
      // Offline, the other language may not load: Parallel then shows
      // what it has.
      script.onload = script.onerror = function () {
        addText(code);
        texts[code] = true;
        drawText();
      };
      document.body.appendChild(script);
    }
    return true;
  }
  var STORE = "owb.settings";

  // Interface text in the page's language (i18n/<lang>.json, reader.ui).
  // Decision notes are written in English for now; readers of other
  // languages are told so in the panel.
  var UI = DATA.ui;
  // Memorizing (web/memorize.js, loaded before this where the page offers
  // it): its interface text, i18n/<lang>.json memory.ui.
  var MEM = window.OWBMemory || null;
  var MUI = DATA.memory || {};

  // Old Testament pages read from the Hebrew: a string with an _hbo
  // variant uses it there ("Tap a Hebrew word...").
  var HEBREW = DATA.source === "hbo";
  function t(key) { return HEBREW && (key + "_hbo") in UI ? UI[key + "_hbo"] : UI[key]; }

  // The reading language is the page's (/es/... is Spanish); the footer
  // switches it. The other settings are kept across pages and languages,
  // with "at", when the reader last changed one, so that a signed-in
  // reader's settings follow them to their other devices (site.js syncs
  // owb.settings with the account; the latest device's copy wins whole).
  var settings = { level: "B", gender: 0, christos: 0, divine_name: 0, deity_pronoun: 1, units: 0, plural_you: 0, god_term: 0, view: 0,
                   headings: 0, crossrefs: 0, red_letter: 0, uncertain: 0, partner: "", script: 0, verse_numbers: 0,
                   study_notes: 0, presets: [],
                   // Parallel: the other side's level ("" = the same as
                   // the page's), its side hidden until tapped, words with
                   // no partner marked, the pairs last read; and furigana
                   // over Japanese kanji where readings are written.
                   partner_level: "", partner_hide: 0, gaps: 0, pairs: [], furigana: 0 };
  var settingsAt = 0;
  function loadSettings() {
    try {
      var saved = OWBMarkup.fromSaved(JSON.parse(localStorage.getItem(STORE) || "{}"));
      for (var k in settings) if (k in saved && k !== "lang") settings[k] = saved[k];
      if (!Array.isArray(settings.presets)) settings.presets = [];
      settingsAt = saved.at || 0;
    } catch (e) { /* storage unavailable: use defaults */ }
  }
  loadSettings();
  settings.lang = DATA.lang;

  // A shared link may carry the sender's settings (?level=L&title=1): they
  // apply to this visit and are not saved unless the reader changes one.
  var DEFAULTS = { level: "B", gender: 0, christos: 0, divine_name: 0, deity_pronoun: 1, plural_you: 0, god_term: 0 };
  var PARAMS = { level: "level", gender: "gender", christos: "title", divine_name: "name",
                 deity_pronoun: "pronoun", plural_you: "plural", god_term: "god" };
  (function () {
    var q = new URLSearchParams(location.search);
    Object.keys(PARAMS).forEach(function (name) {
      var v = q.get(PARAMS[name]);
      if (v === null) return;
      if (name === "level") { if (/^[LBR]$/.test(v)) settings.level = v; }
      else if (v === "0" || v === "1") settings[name] = Number(v);
    });
  })();

  // The query for a link that keeps this reader's settings: only those
  // that differ from the defaults.
  function settingsQuery() {
    var q = new URLSearchParams();
    Object.keys(PARAMS).forEach(function (name) {
      if (settings[name] !== DEFAULTS[name]) q.set(PARAMS[name], settings[name]);
    });
    var s = q.toString();
    return s ? "?" + s : "";
  }

  // Once the reader changes a setting the link's settings no longer apply;
  // take them out of the address (a search's ?q= stays).
  function dropSettingsParams() {
    var q = new URLSearchParams(location.search), changed = false;
    Object.keys(PARAMS).forEach(function (name) {
      if (q.has(PARAMS[name])) { q.delete(PARAMS[name]); changed = true; }
    });
    if (!changed) return;
    var s = q.toString();
    try { history.replaceState(null, "", location.pathname + (s ? "?" + s : "") + location.hash); } catch (e) { /* ignore */ }
  }

  // Presets: several choices at once. A built-in one sets the level and
  // the wording settings it names; what it leaves out (plural "you", which
  // is regional, the Chinese word for God, a reader's own tradition, and
  // the view) stays as the reader has it.
  // scripts/build_site.py PRESETS lists the same names, in this order.
  var PRESETS = {
    standard: { level: "B", gender: 0, christos: 0, divine_name: 0, deity_pronoun: 1, units: 0 },
    classic: { level: "L", gender: 1, christos: 0, divine_name: 0, deity_pronoun: 1, units: 1 },
    plain: { level: "R", gender: 0, christos: 1, divine_name: 0, deity_pronoun: 0, units: 0 }
  };
  var PRESET_ORDER = ["standard", "classic", "plain"];
  // A reader's own preset keeps how the text reads, not how it is laid out.
  // They are kept with the other settings (owb.settings), so they follow a
  // signed-in reader to their other devices.
  var PRESET_KEYS = ["level", "gender", "christos", "divine_name", "deity_pronoun", "units", "plural_you", "god_term",
                     "headings", "crossrefs", "red_letter"];
  var MAX_PRESETS = 6;

  function presetMatches(values) {
    return Object.keys(values).every(function (k) { return settings[k] === values[k]; });
  }

  function currentPreset() {
    var values = {};
    PRESET_KEYS.forEach(function (k) { values[k] = settings[k]; });
    return values;
  }

  var current = null;   // selected record
  var currentVerse = null;   // the verse within it that was chosen
  var panelEl = document.getElementById("panel");
  var VERSE = OWBMarkup.VERSE;   // web/markup.js, loaded before this
  // Poetry: "\q " starts a new line within a verse (owb/markup.py LINE).
  // A verse start is always a line start; text with no marker is prose.
  var LINE = / ?\\q ?/;
  var LINES = / ?\\q ?/g;
  // Text on one line (panel, verse images, copy): a line break reads as a space.
  function flat(text) { return text.replace(LINES, " "); }
  // A record is set as poetry in a language when any of its levels there
  // has line markers, so every verse of it starts its own line even at a
  // level (often Readable) that joins a verse's lines into one.
  function poetic(r, lang) {
    var levels = r.renderings[lang] || {};
    return Object.keys(levels).some(function (l) { return LINE.test(levels[l]); });
  }

  // A verse as this page names it: "12", or "7:53" for a verse of another
  // chapter that a sentence runs into (John 7:53-8:1 is on both pages).
  function verseOf(id) {
    var p = id.split(".");
    return Number(p[1]) === DATA.chapter ? p[2] : p[1] + ":" + p[2];
  }

  // A psalm's title is verse 0 here (the NIV prints it unnumbered above
  // verse 1; owb/versification.py reader_ids): it shows no number, and is
  // named "title" where a verse would be.
  function shownVerse(v) { return v === "0" ? t("title_short") : v; }

  function crossesChapter(r) {
    return r.refs[0].split(".")[1] !== r.refs[r.refs.length - 1].split(".")[1];
  }

  // A record's verses as "12", "12\u201313" or "7:53\u20138:1".
  function verseRange(r) {
    var ends = [r.refs[0], r.refs[r.refs.length - 1]].map(function (id) {
      return crossesChapter(r) ? id.split(".").slice(1).join(":") : verseOf(id);
    });
    return ends[0] === ends[1] ? shownVerse(ends[0]) : shownVerse(ends[0]) + "\u2013" + ends[1];
  }

  // The verse a marker starts. A marker gives only the verse number, so
  // name it from the record's refs.
  function markerVerse(r, n) {
    var id = r.refs.find(function (v) { return v.split(".")[2] === n; });
    return id ? verseOf(id) : n;
  }

  // Split rendered text at verse markers: [[verse, text], ...].
  function splitVerses(r, text) {
    return OWBMarkup.splitVerses(flat(text)).map(function (part, i) {
      return [i ? markerVerse(r, part[0]) : verseOf(r.refs[0]), part[1]];
    });
  }

  // A rendering split at its verse markers, each verse a list of pieces
  // [text, token ids or null, words of Jesus, furigana or null]: the pieces with ids are the
  // English that aligned Greek words became (r.links, built from the
  // record's alignments); the third is true where Jesus speaks (r.wj, from
  // data/words_of_jesus/). A poetic line break is the piece [null, null].
  function versePieces(r, lang, level) {
    var raw = r.renderings[lang][level];
    var ranges = (r.links && r.links[lang] && r.links[lang][level]) || [];
    var red = (r.wj && r.wj[lang] && r.wj[lang][level]) || [];
    // Furigana (data/furigana/): the reading of each run of kanji, where
    // written, as ranges like the links'.
    var ruby = (r.ruby && r.ruby[lang] && r.ruby[lang][level]) || [];
    // Every place a piece starts or ends: the links' ends, the red's and the readings'.
    var cuts = [0, raw.length];
    ranges.concat(red, ruby).forEach(function (g) { cuts.push(g[0], g[1]); });
    cuts = cuts.filter(function (c, i) { return cuts.indexOf(c) === i; }).sort(function (a, b) { return a - b; });
    var chunks = [];
    for (var n = 0; n + 1 < cuts.length; n++) {
      var a = cuts[n], b = cuts[n + 1];
      var link = ranges.filter(function (g) { return g[0] <= a && b <= g[1]; })[0];
      var wj = red.some(function (g) { return g[0] <= a && b <= g[1]; });
      var reading = ruby.filter(function (g) { return g[0] === a && b === g[1]; })[0];
      // A link split by the red's edge keeps its ids on both sides.
      chunks.push([raw.slice(a, b), link ? link[2] : null, wj, reading ? reading[2] : null]);
    }
    var out = [[verseOf(r.refs[0]), []]];
    chunks.forEach(function (c) {
      c[0].split(VERSE).forEach(function (part, i) {
        if (i % 2) { out.push([markerVerse(r, part), []]); return; }
        // A line break is a piece of its own: [null, null]. Alignment spans
        // never hold one, so it only ever falls in unlinked text.
        part.split(LINE).forEach(function (bit, j) {
          if (j) out[out.length - 1][1].push([null, null]);
          if (bit) out[out.length - 1][1].push([bit, c[1], c[2], c[3]]);
        });
      });
    });
    var first = out[0][1][0];
    if (first && first[0] && !first[1]) first[0] = first[0].replace(/^\s+/, "");
    return out;
  }

  function hasLinks(r) {
    var lang = textLang(r);
    return !!(r.links && r.links[lang] && r.links[lang][settings.level]);
  }

  // Light up a Greek word and the English it became, both ways.
  function light(ids) {
    var set = new Set(ids);
    document.querySelectorAll(".aw").forEach(function (a) {
      a.classList.toggle("lit", a.dataset.tokens.split(" ").some(function (id) { return set.has(id); }));
    });
    document.querySelectorAll(".iw").forEach(function (w) { w.classList.toggle("lit", set.has(w.dataset.id)); });
  }

  function render(text) { return OWBMarkup.render(text, settings); }

  // Text as a node: a span the red letters colour where Jesus speaks
  // (body.red-letter, the reader's setting), plain text elsewhere.
  function wordsNode(text, wj, reading) {
    var node = wj ? el("span", "wj") : document.createDocumentFragment();
    withReading(node, text, reading);
    return node;
  }
  // Text into a node, under its furigana when the reader shows them.
  function withReading(node, text, reading) {
    if (reading && settings.furigana) {
      var ruby = el("ruby", "furi", text);
      ruby.appendChild(el("rt", null, reading));
      node.appendChild(ruby);
    } else {
      node.appendChild(document.createTextNode(text));
    }
    return node;
  }

  // Where /grammar/ (scripts/more_pages.py) explains the most telling part
  // of a word's grammar: a Greek verb's tense or a noun's case, a Hebrew
  // verb's stem or a noun's state; the page's top otherwise.
  function grammarAnchor(morph, hebrew) {
    var m;
    if (hebrew) {
      if (/^V../.test(morph)) return "hbo-stem-" + morph.charAt(1);
      if (/^[NA].{2,}[ac]$/.test(morph)) return "hbo-state-" + morph.slice(-1);
      return "hbo-stem";
    }
    if ((m = /^V-2?([PIFARL])/.exec(morph))) return "grc-tense-" + m[1];
    if ((m = /^[A-Z]+-([NGDAV])/.exec(morph))) return "grc-case-" + m[1];
    return "grc-tense";
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  // A short note at the foot of the screen that an action worked ("Link
  // copied", "Bookmarked"), for when the button that did it is out of view
  // or in a sheet. One polite live region, so screen readers hear it too.
  var toastEl = null, toastTimer = null;
  function toast(text) {
    if (!toastEl) {
      toastEl = el("div", "toast");
      toastEl.setAttribute("role", "status");
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = text;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 2200);
  }

  function save() {
    var kept = {};
    for (var k in settings) if (k !== "lang") kept[k] = settings[k];
    kept.v = OWBMarkup.SETTINGS_VERSION;
    kept.at = settingsAt = Date.now();
    try { localStorage.setItem(STORE, JSON.stringify(kept)); } catch (e) { /* ignore */ }
    document.dispatchEvent(new Event("owb:settings"));
  }

  function decisionsFor(record) {
    var meaning = [], rendering = [];
    record.decisions.forEach(function (d) {
      if (d.layer === "meaning") meaning.push(d);
      else if (d.language === settings.lang && d.levels.includes(settings.level)) rendering.push(d);
    });
    return { meaning: meaning, rendering: rendering };
  }

  // The reader's own presets, under the built-in ones: each applies with
  // one tap and can be removed; "Save these settings" names the current
  // choices as a new one (or replaces the one of that name).
  var presetsBox = document.getElementById("my-presets");
  var naming = false;
  // want names the control to focus after drawing; without it, focus
  // stays on the control it was on.
  function drawMyPresets(want) {
    if (!presetsBox) return;
    var focused = want || (document.activeElement && presetsBox.contains(document.activeElement)
      ? document.activeElement.getAttribute("data-focus") : null);
    presetsBox.hidden = false;
    presetsBox.textContent = "";
    var mine = settings.presets;
    if (mine.length) {
      var list = el("div", "my-preset-list");
      list.setAttribute("role", "group");
      list.setAttribute("aria-label", t("my_presets"));
      mine.forEach(function (p, i) {
        var chip = el("span", "my-preset");
        var use = el("button", "my-preset-use", p.name);
        use.type = "button";
        use.setAttribute("aria-pressed", presetMatches(p.values) ? "true" : "false");
        use.setAttribute("data-focus", "use" + i);
        use.addEventListener("click", function () { setSettings(p.values); });
        var drop = el("button", "my-preset-drop", "\u00d7");
        drop.type = "button";
        drop.setAttribute("aria-label", t("preset_remove").replace("{name}", p.name));
        drop.title = drop.getAttribute("aria-label");
        drop.setAttribute("data-focus", "save");
        drop.addEventListener("click", function () {
          settings.presets = mine.filter(function (_, j) { return j !== i; });
          save();
          drawControls();
        });
        chip.appendChild(use);
        chip.appendChild(drop);
        list.appendChild(chip);
      });
      presetsBox.appendChild(list);
    }
    if (naming) {
      var form = el("form", "my-preset-form");
      var input = document.createElement("input");
      input.type = "text";
      input.maxLength = 40;
      input.required = true;
      input.placeholder = t("preset_name");
      input.setAttribute("aria-label", t("preset_name"));
      input.setAttribute("data-focus", "name");
      var keep = el("button", "my-preset-keep", t("preset_keep"));
      keep.type = "submit";
      var cancel = el("button", "my-preset-cancel", t("preset_cancel"));
      cancel.type = "button";
      cancel.setAttribute("data-focus", "save");
      var full = el("p", "my-preset-full");
      full.hidden = true;
      full.setAttribute("role", "status");
      form.appendChild(input);
      form.appendChild(keep);
      form.appendChild(cancel);
      form.appendChild(full);
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var name = input.value.replace(/\s+/g, " ").trim();
        if (!name) return;
        var others = mine.filter(function (p) { return p.name !== name; });
        if (others.length >= MAX_PRESETS) {
          full.textContent = t("preset_full").replace("{n}", MAX_PRESETS);
          full.hidden = false;
          return;
        }
        settings.presets = others.concat([{ name: name, values: currentPreset() }]);
        naming = false;
        save();
        drawControls();
        var made = presetsBox.querySelector('[data-focus="use' + (settings.presets.length - 1) + '"]');
        if (made) made.focus();
      });
      cancel.addEventListener("click", function () { naming = false; drawMyPresets("save"); });
      form.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { e.stopPropagation(); naming = false; drawMyPresets("save"); }
      });
      presetsBox.appendChild(form);
    } else {
      var add = el("button", "my-preset-add", t("preset_save"));
      add.type = "button";
      add.setAttribute("data-focus", "save");
      add.addEventListener("click", function () { naming = true; drawMyPresets("name"); });
      presetsBox.appendChild(add);
    }
    var back = focused && presetsBox.querySelector('[data-focus="' + focused + '"]');
    if (back) back.focus();
  }

  function drawControls() {
    document.querySelectorAll("[data-setting]").forEach(function (seg) {
      var name = seg.getAttribute("data-setting");
      seg.querySelectorAll("button").forEach(function (b) {
        var v = b.getAttribute("data-value");
        var on = String(settings[name]) === v;
        b.setAttribute("aria-pressed", on ? "true" : "false");
        // On wide screens the explanations are tooltips, so the bar stays one row.
        var hint = t("hint_" + name) && t("hint_" + name)[v];
        if (hint) b.title = hint;
      });
    });
    document.getElementById("hint-level").textContent = t("hint_level")[settings.level];
    var active = null;
    document.querySelectorAll("[data-preset]").forEach(function (b) {
      var name = b.getAttribute("data-preset"), on = presetMatches(PRESETS[name]);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      var hint = t("hint_presets")[PRESET_ORDER.indexOf(name)];
      if (hint) b.title = hint;
      if (on && !active) active = hint;
    });
    var presetHint = document.getElementById("hint-presets");
    if (presetHint) presetHint.textContent = active || "";
    drawMyPresets();
    // A page shows either the divine name (Old Testament) or the title
    // Christ (New Testament), and measures only where it has them, so
    // some hints are missing.
    ["gender", "christos", "divine_name", "deity_pronoun", "units", "plural_you", "god_term", "view", "headings", "crossrefs", "red_letter",
     "verse_numbers"].forEach(function (name) {
      var hint = document.getElementById("hint-" + name);
      if (hint) hint.textContent = t("hint_" + name)[settings[name]];
    });
    // The summary on the phone settings button: each shown choice's label.
    var summary = [];
    // "Show", "Hide" or "Red" means nothing without its label, so headings,
    // cross-references, the words of Jesus and verse numbers are left out.
    // Presets are left out too: their choices are named one by one.
    var shown = ".control:not([hidden]):not(.presets-control) .seg:not([data-setting=headings]):not([data-setting=crossrefs])" +
      ":not([data-setting=red_letter]):not([data-setting=verse_numbers]):not([data-setting=study_notes])";
    document.querySelectorAll(shown).forEach(function (seg) {
      var on = seg.querySelector('[aria-pressed="true"]');
      if (on && seg.children.length > 1) summary.push(on.textContent);
    });
    // On the phone button, the level and the view: the wording choices
    // (named one by one they ran off the button) are under Wording.
    var brief = [];
    document.querySelectorAll('.control:not([hidden]) .seg[data-setting="level"], .control:not([hidden]) .seg[data-setting="view"]')
      .forEach(function (seg) {
        var on = seg.querySelector('[aria-pressed="true"]');
        if (on) brief.push(on.textContent);
      });
    document.getElementById("settings-summary").textContent = (brief.length ? brief : summary).join(" \u00b7 ");
    // The Wording button names the wording choices it holds.
    var wording = [];
    document.querySelectorAll("#wording " + shown).forEach(function (seg) {
      var on = seg.querySelector('[aria-pressed="true"]');
      if (on) wording.push(on.textContent);
    });
    var ws = document.getElementById("wording-summary");
    if (ws) ws.textContent = wording.join(" \u00b7 ");
    // On paper: the reference, the settings it was printed with, and where.
    var head = document.getElementById("print-head");
    if (head) head.textContent = DATA.title + " \u00b7 Open Word Bible \u00b7 " + summary.join(" \u00b7 ") +
      " \u00b7 " + location.host + location.pathname;
    document.body.classList.toggle("plain", plain());
    // The views for reading hide verse numbers unless the reader shows
    // them; Study always has them, so the choice is offered only there.
    document.body.classList.toggle("numbered", plain() && settings.verse_numbers === 1);
    var numbers = document.querySelector('[data-setting="verse_numbers"]');
    if (numbers) numbers.parentNode.hidden = !plain();
    document.body.classList.toggle("red-letter", settings.red_letter === 1);
    document.body.classList.toggle("furigana", !!settings.furigana && hasRuby());
    document.body.classList.toggle("view-parallel", parallel());
    document.body.classList.toggle("view-interlinear", interlinear());
    document.body.classList.toggle("view-recall", recall());
    // Offer Parallel only with another language, Interlinear only with links.
    var views = document.querySelector('[data-setting="view"]');
    if (views) {
      views.querySelector('[data-value="2"]').hidden = !partners().length;
      views.querySelector('[data-value="3"]').hidden = !anyLinks();
      var recallBtn = views.querySelector('[data-value="4"]');
      if (recallBtn) recallBtn.hidden = !MEM;
    }
  }

  // The headings control only where the chapter has headings (or speaker labels, which it also hides).
  var headingsSeg = document.querySelector('[data-setting="headings"]');
  if (headingsSeg && !Object.keys(DATA.headings).length && !Object.keys(DATA.speakers || {}).length) headingsSeg.parentNode.hidden = true;
  // And the cross-references control only where the chapter has some.
  var crossrefsSeg = document.querySelector('[data-setting="crossrefs"]');
  if (crossrefsSeg && !Object.keys(DATA.crossrefs).length) crossrefsSeg.parentNode.hidden = true;

  // Reading view: the text alone, without footnote letters or the reasoning
  // panel, and without verse numbers unless the reader shows them; verses
  // are not buttons.
  // Every view but Study is for reading: no reasoning panel, verses are not
  // buttons. Parallel sets another language beside each sentence;
  // Interlinear sets the original words over the English they became.
  function plain() { return settings.view !== 0; }
  function parallel() { return settings.view === 2 && partners().length > 0; }
  function interlinear() { return settings.view === 3; }
  // Recall: the text with words hidden, for learning a passage by heart in
  // its place (web/memorize.js picks which).
  function recall() { return settings.view === 4 && !!MEM; }

  // Languages to set beside the page's: those any sentence here has.
  function partners() {
    return DATA.languages.filter(function (l) { return l !== settings.lang; });
  }
  function partner() {
    var all = partners();
    return all.indexOf(settings.partner) >= 0 ? settings.partner : all[0];
  }

  // Interlinear needs alignments for this language and level.
  function anyLinks(level) {
    return DATA.records.some(function (r) {
      return r.links && r.links[settings.lang] && (level ? r.links[settings.lang][level] : true);
    });
  }

  var WORD = {};
  Object.keys(DATA.words).forEach(function (vid) {
    DATA.words[vid].forEach(function (w) { WORD[w.id] = w; });
  });

  // The language a record is shown in: the reading language if the record
  // has it yet, otherwise the first language it does have (English runs
  // ahead of the others).
  function textLang(r) {
    if (r.renderings[settings.lang]) return settings.lang;
    return DATA.languages.filter(function (l) { return r.renderings[l]; })[0];
  }

  // Footnote letters: a..z, then aa, ab, ...; in Arabic the abjad
  // letters Arabic books number notes with (\u0623, \u0628, \u062c, ...).
  var ABJAD = ["\u0623", "\u0628", "\u062c", "\u062f", "\u0647\u0640", "\u0648", "\u0632", "\u062d", "\u0637", "\u064a",
               "\u0643", "\u0644", "\u0645", "\u0646", "\u0633", "\u0639", "\u0641", "\u0635", "\u0642", "\u0631",
               "\u0634", "\u062a", "\u062b", "\u062e", "\u0630", "\u0636", "\u0638", "\u063a"];
  function letter(n) {
    var out = "";
    if (DATA.lang === "ar") {
      for (n += 1; n > 0; n = Math.floor((n - 1) / ABJAD.length)) out = ABJAD[(n - 1) % ABJAD.length] + out;
      return out;
    }
    for (n += 1; n > 0; n = Math.floor((n - 1) / 26)) out = String.fromCharCode(97 + (n - 1) % 26) + out;
    return out;
  }

  // A footnote as a printed Bible would give it: the choice, then the
  // alternatives, labelled for what they are. An uncertain decision's
  // alternative is a real possibility ("Or:"); a variant is another
  // manuscript reading; otherwise the alternatives were considered and set
  // aside, and are never presented as equally possible. The full reasoning is
  // one tap away.
  function noteText(d) {
    var alts = d.alternatives.map(render);
    var text = render(d.choice);
    if (alts.length) {
      var label = d.category === "text_variant" ? "fn_other" : d.uncertain ? "fn_or" : "also";
      text += ". " + t(label) + alts.join("; ");
    }
    if (d.uncertain) text += " (" + t("uncertain") + ")";
    return text + ".";
  }

  // A footnote opens in place, under its letter, so reading never jumps to
  // the foot of the page. "See the reasoning" opens the decision in the panel.
  var popover = null;

  function closeNote(refocus) {
    if (!popover) return;
    if (popover.classList.contains("wc-pop")) light([]);
    var opener = popover.opener;
    popover.remove();
    popover = null;
    if (opener) {
      opener.setAttribute("aria-expanded", "false");
      if (refocus && document.contains(opener)) opener.focus();
    }
  }

  function openNote(button, n) {
    var same = popover && popover.opener === button;
    closeNote(false);
    if (same) return;
    var box = el("div", "fn-pop");
    box.id = "fn-pop";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", t("fn_open").replace("{m}", n.mark));
    var head = el("p", "fn-pop-head");
    head.appendChild(el("span", "note-mark", n.mark));
    head.appendChild(el("span", "note-ref", verseRange(n.record)));
    var cat = t("category")[n.decision.category];
    if (cat) head.appendChild(el("span", "fn-pop-cat", cat));
    box.appendChild(head);
    var text = linked("p", "fn-pop-text", noteText(n.decision));
    if (n.decision.english) text.lang = "en";
    box.appendChild(text);
    var more = el("button", "fn-pop-more", t("fn_reasoning") + " \u2192");
    more.type = "button";
    more.addEventListener("click", function () {
      closeNote(false);
      select(n.record, null, n.decision.id);
    });
    box.appendChild(more);
    // A manuscript reading: how and why manuscripts differ, in an article.
    var article = noteArticle(n.record, n.decision);
    if (n.decision.category === "text_variant" && DATA.variants &&
        !(article && article.url === DATA.variants.url)) box.appendChild(articleLink(DATA.variants, "fn-pop-article"));
    // The article the note's words are explained in (data/article_links.json).
    if (article) box.appendChild(readArticle(article, "note-article"));
    var mss = manuscriptLinks(n.decision);
    if (mss) box.appendChild(mss);
    box.appendChild(noteVote(n.record, n.decision));
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    document.body.appendChild(box);
    popover = box;
    box.opener = button;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", "fn-pop");
    placeNote();
    more.focus({ preventScroll: true });
  }

  // The site's API (the owb-api meta tag), or "" where a page has none.
  function apiBase() {
    var meta = document.querySelector('meta[name="owb-api"]');
    return meta ? meta.content : "";
  }

  // "Was this note helpful?" under a footnote (POST /api/notes/vote; see
  // backend/public/). A browser votes once per note, under a random id
  // kept in this browser (owb.voter) that the server stores only hashed;
  // owb.votes remembers the answer so the buttons show it next time.
  function voterId() {
    try {
      var id = localStorage.getItem("owb.voter");
      if (!id) {
        var bytes = new Uint8Array(16);
        (window.crypto || window.msCrypto).getRandomValues(bytes);
        id = Array.prototype.map.call(bytes, function (b) { return (b + 256).toString(16).slice(1); }).join("");
        localStorage.setItem("owb.voter", id);
      }
      return id;
    } catch (e) { return null; }
  }
  function votes() {
    try { return JSON.parse(localStorage.getItem("owb.votes") || "{}"); } catch (e) { return {}; }
  }
  function noteVote(r, d) {
    var row = el("p", "note-vote");
    var api = apiBase(), key = r.id + "/" + d.id;
    if (!api || !/^[a-z0-9-]{1,16}$/.test(d.id)) return row;
    row.appendChild(el("span", "note-vote-q", t("note_helpful")));
    var said = votes()[key];
    var status = el("span", "note-vote-status");
    status.setAttribute("role", "status");
    [["yes", true], ["no", false]].forEach(function (pair) {
      var b = el("button", "note-vote-btn", t("note_" + pair[0]));
      b.type = "button";
      b.setAttribute("aria-pressed", said === pair[1] ? "true" : "false");
      b.addEventListener("click", function () {
        var voter = voterId();
        if (!voter) return;
        row.querySelectorAll(".note-vote-btn").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        fetch(api + "/api/notes/vote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "omit",
          body: JSON.stringify({ record: r.id, key: d.id, language: settings.lang, helpful: pair[1], voter: voter })
        }).then(function (res) {
          if (!res.ok) throw new Error(res.status);
          var all = votes();
          all[key] = pair[1];
          try { localStorage.setItem("owb.votes", JSON.stringify(all)); } catch (e) { /* this time only */ }
          status.textContent = t("note_thanks");
        }).catch(function () { status.textContent = t("note_vote_failed"); });
      });
      row.appendChild(b);
    });
    row.appendChild(status);
    return row;
  }

  // "History of this sentence", at the foot of the panel: when it was
  // drafted, each change to its wording in this language, and each review,
  // with the reviewer named where they agreed to be (GET /api/history/).
  // Asked for only when opened, so reading costs nothing.
  function historySection(r) {
    var api = apiBase();
    var box = el("details", "history");
    if (!api) return null;
    var sum = el("summary", null, t("history"));
    box.appendChild(sum);
    var body = el("div", "history-body");
    box.appendChild(body);
    function day(iso) {
      return new Date(iso).toLocaleDateString(settings.lang, { year: "numeric", month: "short", day: "numeric" });
    }
    box.addEventListener("toggle", function () {
      if (!box.open || box.dataset.loaded) return;
      box.dataset.loaded = "1";
      body.appendChild(el("p", "hint", t("history_loading")));
      fetch(api + "/api/history/" + encodeURIComponent(r.id) + "?lang=" + encodeURIComponent(settings.lang),
            { credentials: "omit" })
        .then(function (res) { if (!res.ok) throw new Error(res.status); return res.json(); })
        .then(function (h) {
          body.textContent = "";
          body.appendChild(el("p", "history-status", t("history_status_" + (h.status === "ai_draft" ? "draft" : "reviewed"))));
          var rows = [];
          h.reviews.forEach(function (x) {
            var text = t("history_" + x.action);
            if (x.reviewer) text += " " + t("history_by").replace("{name}", x.reviewer.name);
            rows.push([x.at, text]);
          });
          h.changes.forEach(function (x) {
            rows.push([x.at, t("history_changed").replace("{level}", t(x.level)), x.before, x.after]);
          });
          h.decisions.forEach(function (x) {
            rows.push([x.at, t(x.language ? "history_wording_decision" : "history_meaning_decision"), null, x.choice]);
          });
          if (h.drafted) rows.push([h.drafted, t("history_drafted")]);
          rows.sort(function (a, b) { return a[0] < b[0] ? 1 : a[0] > b[0] ? -1 : 0; });
          if (!rows.length) { body.appendChild(el("p", "empty", t("history_none"))); return; }
          var list = el("ol", "history-list");
          rows.forEach(function (row) {
            var li = el("li");
            li.appendChild(el("time", "history-at", day(row[0])));
            li.lastChild.dateTime = row[0];
            li.appendChild(el("span", "history-what", row[1]));
            if (row[2]) li.appendChild(el("del", "history-before", render(row[2])));
            if (row[3]) li.appendChild(el("ins", "history-after", render(row[3])));
            list.appendChild(li);
          });
          body.appendChild(list);
        })
        .catch(function () {
          body.textContent = "";
          body.appendChild(el("p", "empty", t("history_failed")));
          delete box.dataset.loaded;
        });
    });
    return box;
  }

  // "Why?" at the end of each sentence (Study view): the few decisions that
  // most shape how it reads, as the sense chosen and the main reading set
  // aside, in the same pop-up as a footnote. Each opens its card in the
  // panel; "See the reasoning" opens them all. What comes first: an
  // uncertain call, then one with a footnote, then the meaning of words,
  // grammar and manuscript readings, then any with an alternative.
  var WHY_CATEGORIES = { word_sense: 1, grammar: 1, text_variant: 1, idiom: 1, theology: 1 };

  function whyDecisions(r) {
    var ds = decisionsFor(r), all = ds.meaning.concat(ds.rendering);
    function score(d) {
      return (d.uncertain ? 8 : 0) + (d.footnote ? 4 : 0) + (WHY_CATEGORIES[d.category] ? 2 : 0) +
        (d.alternatives.length ? 1 : 0);
    }
    return all.map(function (d, i) { return { d: d, s: score(d), i: i }; })
      .filter(function (x) { return x.d.category !== "setting_alternative"; })
      .sort(function (a, b) { return b.s - a.s || a.i - b.i; })
      .slice(0, 3).map(function (x) { return x.d; });
  }

  // only: the decisions to show (an uncertain phrase's own); without it,
  // the sentence's whyDecisions.
  function openWhy(button, r, only) {
    var same = popover && popover.opener === button;
    closeNote(false);
    if (same) return;
    var box = el("div", "fn-pop why-pop");
    box.id = "fn-pop";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", t("why_title"));
    var head = el("p", "fn-pop-head");
    head.appendChild(el("span", "note-ref", verseRange(r)));
    head.appendChild(el("span", "fn-pop-cat", t("why_title")));
    box.appendChild(head);
    var list = el("ul", "why-list");
    var shown = only || whyDecisions(r);
    shown.forEach(function (d) {
      var item = el("li");
      var b = el("button", "why-item");
      b.type = "button";
      var strong = el("strong", null, render(d.choice));
      if (d.english) strong.lang = "en";
      b.appendChild(strong);
      if (d.alternatives.length) {
        b.appendChild(el("span", "why-not", t(d.uncertain ? "fn_or" : "why_not") + render(d.alternatives[0])));
      }
      if (d.uncertain) b.appendChild(el("span", "why-unsure", t("uncertain")));
      b.addEventListener("click", function () { closeNote(false); select(r, null, d.id); });
      item.appendChild(b);
      list.appendChild(item);
    });
    box.appendChild(list);
    if (t("notes_language") && someEnglish(shown)) box.appendChild(el("p", "fine", t("notes_language")));
    var more = el("button", "fn-pop-more", t("fn_reasoning") + " \u2192");
    more.type = "button";
    more.addEventListener("click", function () { closeNote(false); select(r); });
    box.appendChild(more);
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    document.body.appendChild(box);
    popover = box;
    box.opener = button;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", "fn-pop");
    placeNote();
    var first = box.querySelector(".why-item") || more;
    first.focus({ preventScroll: true });
  }

  // The glossary card (kind "concept") of any of these source words.
  function glossaryCard(ids) {
    for (var i = 0; i < ids.length; i++) {
      var n = DATA.cards.tokens[ids[i]], c = n === undefined ? null : DATA.cards.list[n];
      if (c && c.kind === "concept") return c;
    }
    return null;
  }

  function openGloss(button, c) {
    var same = popover && popover.opener === button;
    closeNote(false);
    if (same) return;
    var box = el("div", "fn-pop gl-pop");
    box.id = "fn-pop";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", c.title);
    var head = el("p", "fn-pop-head");
    head.appendChild(el("span", "note-ref", c.title));
    var lemma = el("span", "wcard-lemma", c.lemma);
    lemma.lang = DATA.source;
    head.appendChild(lemma);
    head.appendChild(el("span", "fn-pop-cat", t("card_kind").concept));
    box.appendChild(head);
    var note = el("p", "fn-pop-text", c.note);
    if ((c.lang || "en") !== settings.lang) note.lang = c.lang || "en";
    box.appendChild(note);
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    document.body.appendChild(box);
    popover = box;
    box.opener = button;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", "fn-pop");
    placeNote();
    box.tabIndex = -1;
    box.focus({ preventScroll: true });
  }

  // A link to an article ({url, title, lang}), in English where it is not
  // translated yet.
  function articleLink(a, cls) {
    var link = el("a", cls, a.title);
    link.href = a.url;
    if (a.lang !== settings.lang) link.lang = a.lang;
    return link;
  }

  // The article a decision's note links to (DATA.noteArticles, by record
  // and decision id), or undefined.
  function noteArticle(r, d) {
    return ((DATA.noteArticles || {})[r.id] || {})[d.id];
  }

  // "Read the article: <title> →".
  function readArticle(a, cls) {
    var link = el("a", cls, t("note_article") + " ");
    link.href = a.url;
    var title = el("span", null, a.title);
    if (a.lang !== settings.lang) title.lang = a.lang;
    link.appendChild(title);
    link.appendChild(document.createTextNode(" " + FORWARD));
    return link;
  }

  // Under the letter, kept inside the window.
  function placeNote() {
    if (!popover) return;
    var r = popover.opener.getBoundingClientRect();
    var w = popover.offsetWidth, gap = 16;
    var left = Math.min(Math.max(gap, r.left + r.width / 2 - w / 2), document.documentElement.clientWidth - w - gap);
    var top = r.bottom + 8;
    // Above the opener only where it clears the header.
    var header = document.querySelector("header.site");
    var ceiling = header ? Math.max(gap, header.getBoundingClientRect().bottom + 8) : gap;
    if (top + popover.offsetHeight > window.innerHeight - gap && r.top - popover.offsetHeight - 8 > ceiling)
      top = r.top - popover.offsetHeight - 8;
    popover.style.left = left + window.scrollX + "px";
    popover.style.top = top + window.scrollY + "px";
  }

  document.addEventListener("click", function () { closeNote(false); });
  window.addEventListener("resize", placeNote);

  // The verses as one tab stop: the chosen verse, or else the first, takes
  // Tab; the arrows move along (roveBy).
  function rove() {
    var all = document.querySelectorAll('#text .verse[role="button"]');
    if (!all.length) return;
    var on = document.querySelector('#text .verse[role="button"][aria-current="true"]') || all[0];
    all.forEach(function (v) { v.tabIndex = v === on ? 0 : -1; });
    var hint = document.getElementById("verse-hint");
    if (!hint) {
      hint = el("span", "sr-only", t("verse_label").replace(/^[^:\uff1a\u1366]*[:\uff1a\u1366]\s*/, ""));
      hint.id = "verse-hint";
      document.getElementById("text").parentNode.appendChild(hint);
    }
  }
  function roveBy(from, by) {
    var all = Array.prototype.slice.call(document.querySelectorAll('#text .verse[role="button"]'));
    var to = all[all.indexOf(from) + by];
    if (!to) return;
    from.tabIndex = -1;
    to.tabIndex = 0;
    to.focus();
  }
  document.getElementById("text").addEventListener("focusin", function (e) {
    var v = e.target.closest && e.target.closest('.verse[role="button"]');
    if (!v || v.tabIndex === 0) return;
    document.querySelectorAll('#text .verse[tabindex="0"]').forEach(function (o) { o.tabIndex = -1; });
    v.tabIndex = 0;
  });

  function drawText() {
    drawTextOnly();
    markEchoes();
    rove();
  }

  // Echoes in poetry: within a verse, a word whose dictionary form comes
  // back in another of its lines (Psalm 1:6 "way" ... "way"; Proverbs'
  // repeated pairs) is underlined in one colour per word, and each line is
  // lettered A, B, C, so the parallel lines can be read against each
  // other. Only nouns, verbs and adjectives count. Kept as owb.echoes.
  var echoMemo = null;
  function echoesOn() {
    if (echoMemo === null) {
      try { echoMemo = localStorage.getItem("owb.echoes") === "1"; } catch (e) { echoMemo = false; }
    }
    return echoMemo;
  }
  var CONTENT = /^(?:[NVA]-|[NVA][a-z]|V[A-Za-z])/;
  function markEchoes() {
    var box = document.getElementById("text");
    box.classList.toggle("echoes", echoesOn());
    if (!echoesOn()) return;
    var hue = 0;
    box.querySelectorAll(".verse").forEach(function (verse) {
      var lines = verse.querySelectorAll(".line");
      if (lines.length < 2) return;
      var where = {};
      lines.forEach(function (line, i) {
        line.setAttribute("data-ab", String.fromCharCode(65 + i % 26));
        line.querySelectorAll(".aw").forEach(function (w) {
          w.dataset.tokens.split(" ").forEach(function (id) {
            var word = WORD[id];
            // Names (Np, N-PRI) repeat for other reasons: "the LORD".
            if (!word || !CONTENT.test(word.morph || "") || /^Np|PRI/.test(word.morph)) return;
            (where[word.lemma] = where[word.lemma] || { lines: {}, spans: [] }).lines[i] = true;
            where[word.lemma].spans.push(w);
          });
        });
      });
      Object.keys(where).forEach(function (lemma) {
        if (Object.keys(where[lemma].lines).length < 2) return;
        var cls = "echo echo-" + (hue++ % 5);
        where[lemma].spans.forEach(function (w) { w.className += " " + cls; w.title = lemma; });
      });
    });
  }
  function drawTextOnly() {
    closeNote(false);
    var box = document.getElementById("text");
    box.textContent = "";
    var partial = DATA.records.some(function (r) { return !r.renderings[settings.lang]; });
    var note = document.getElementById("partial");
    note.hidden = !partial;
    // How many sentences are still in English, so the reader knows how much.
    var missing = DATA.records.filter(function (r) { return !r.renderings[settings.lang]; }).length;
    note.textContent = partial ? t("partial") + " (" + missing + "/" + DATA.records.length + ")" : "";
    document.getElementById("title").textContent = DATA.title;
    if (parallel()) { drawParallel(box); drawUnsureToggle(0); drawViewTools(); drawNotes([]); drawMargin(); drawStudy(null); return; }
    drawViewTools();
    drawWhenWhere();
    drawQuestions();
    var voices = [];
    box.classList.toggle("script-view", scriptView() && settings.headings === 0);
    var shown = null;   // last verse number printed
    var anchored = new Set();   // verses whose first span has its #v anchor
    var marked = marks();
    var notes = [];
    var unsureCount = 0;
    var starts = new Set(DATA.paragraphs);
    var para = null;    // the paragraph being filled
    // A passage whose place in the text is disputed (John 7:53-8:11) is set
    // apart in a block of its own, under a note that says why.
    var disputed = DATA.disputed ? new Set(DATA.disputed.records) : new Set();
    var page = box, inDisputed = false;
    DATA.records.forEach(function (r) {
      if (disputed.has(r.id) !== inDisputed) {
        inDisputed = !inDisputed;
        para = null;
        if (inDisputed) {
          box = el("div", "disputed-block");
          page.appendChild(box);
          box.appendChild(disputedNote());
        } else {
          box = page;
        }
      }
      // A section heading, then a new paragraph where the Greek starts one.
      // The heading is shown in the language its sentence is shown in, and
      // left out until it has that language. Headings are editorial, not
      // translation, so the reader can hide them; a hidden heading still
      // starts its paragraph, so the text does not reflow.
      var heading = DATA.headings[r.id];
      var hlang = heading && settings.headings === 0 &&
        [settings.lang, textLang(r)].filter(function (l) { return heading[l]; })[0];
      if (hlang) {
        var h = el("h2", "section-head" + (hlang === settings.lang ? "" : " fallback"), render(heading[hlang]));
        if (hlang !== settings.lang) h.lang = hlang;
        box.appendChild(h);
      }
      // Who speaks (data/speakers/, a pilot): where the voice changes, a new
      // paragraph and the speaker's name. An editorial aid like the
      // headings, so hidden with them.
      var speaker = DATA.speakers && DATA.speakers[r.id];
      if (!para || heading || starts.has(r.id) || speaker) {
        para = el("p", "para");
        box.appendChild(para);
      }
      if (speaker && settings.headings === 0) {
        // Each voice of the chapter keeps one colour in script view.
        if (voices.indexOf(speaker) < 0) voices.push(speaker);
        para.className = "para voice voice-" + (voices.indexOf(speaker) % 6);
        var who = el("span", "speaker-label", speaker);
        who.setAttribute("aria-label", t("speaker_label").replace("{name}", speaker));
        para.appendChild(who);
      }
      var ds = decisionsFor(r);
      var marks = ds.meaning.concat(ds.rendering).filter(function (d) { return d.footnote; })
        .map(function (d) {
          var mark = letter(notes.length);
          notes.push({ mark: mark, record: r, decision: d });
          return mark;
        });
      var lang = textLang(r);
      var parts = versePieces(r, lang, settings.level);
      // Where a decision is marked uncertain, the meaning is open to question.
      var uncertain = ds.meaning.concat(ds.rendering).filter(function (d) { return d.uncertain; });
      var unsure = uncertain.length > 0;
      if (unsure) unsureCount++;
      // With uncertainty marked, an uncertain call about a few words marks
      // just the English they became; one about most of the sentence (where
      // a speech ends), or a sentence not yet linked word by word, marks the
      // whole sentence. Each source word goes to the narrowest call on it.
      var total = r.source.tokens.length, unsureTok = {}, broad = false;
      if (settings.uncertain) {
        uncertain.slice().sort(function (a, b) { return b.tokens.length - a.tokens.length; }).forEach(function (d) {
          if (!hasLinks(r) || d.tokens.length * 2 >= total) { broad = true; return; }
          d.tokens.forEach(function (id) { unsureTok[id] = d; });
        });
      }
      var chosen = current && current.id === r.id;
      var poem = poetic(r, lang);
      parts.forEach(function (part, i) {
        var span = el("span", (lang === settings.lang ? "verse" : "verse fallback") +
                           (poem ? " poem" : "") + (broad ? " unsure" : ""));
        if (lang !== settings.lang) span.lang = lang;
        if (!plain()) {
          // One tab stop for the text (rove): Tab reaches the chapter once,
          // the up and down arrows (or j and k) move between verses. The
          // verse's own words are its name, so a screen reader reads the
          // text; the hint says what pressing it does.
          span.tabIndex = -1;
          span.setAttribute("role", "button");
          span.setAttribute("aria-describedby", "verse-hint");
        }
        span.dataset.v = part[0];
        if (part[0] === "0") span.classList.add("psalm-title");
        span.dataset.record = r.id;
        // As on the built page: a verse's first span is its #v anchor.
        if (!anchored.has(part[0])) { anchored.add(part[0]); span.id = "v" + part[0]; }
        var m = marked[verseId(part[0])];
        if (m && m.h) span.classList.add("hl-" + m.h);
        if (m && m.b) span.classList.add("bookmarked");
        if (m && m.n) span.classList.add("noted");
        if (inPassageNote(part[0])) span.classList.add("passage-noted");
        if (DATA.familiar && DATA.familiar[verseId(part[0])] && !plain()) span.classList.add("familiar");
        if (current && current.id === r.id) span.setAttribute("aria-current", "true");
        // Poetry: the verse is a block of lines, each a block with a
        // hanging indent; a space between lines keeps copied text apart.
        var into = span;
        function newLine() {
          if (into !== span) span.appendChild(document.createTextNode(" "));
          into = el("span", "line");
          span.appendChild(into);
        }
        if (poem) newLine();
        if (part[0] !== shown) into.appendChild(verseNumber(part[0]));
        shown = part[0];
        part[1].forEach(function (piece) {
          if (piece[0] === null) {
            if (poem) newLine(); else into.appendChild(document.createTextNode(" "));
            return;
          }
          var text = render(piece[0]);
          if (!piece[1]) { into.appendChild(wordsNode(text, piece[2], piece[3])); return; }
          if (interlinear()) {
            // The original words over the English they became.
            var ruby = el("ruby", "il" + (piece[2] ? " wj" : ""));
            ruby.appendChild(document.createTextNode(text));
            var rt = el("rt", null, OWBMarkup.joinWords(piece[1].map(function (id) { return WORD[id]; }).filter(Boolean)));
            rt.lang = DATA.source;
            ruby.appendChild(rt);
            into.appendChild(ruby);
            return;
          }
          var w = withReading(el("span", "aw" + (piece[2] ? " wj" : "")), text, piece[3]);
          w.dataset.tokens = piece[1].join(" ");
          var doubt = [];
          piece[1].forEach(function (id) {
            var d = unsureTok[id];
            if (d && doubt.indexOf(d) < 0) doubt.push(d);
          });
          // A word to know (data/glossary.json): what it means, one tap away.
          var gloss = !doubt.length && !plain() && glossaryCard(piece[1]);
          if (gloss) {
            w.classList.add("gl-w");
            w.tabIndex = 0;
            w.setAttribute("role", "button");
            w.setAttribute("aria-label", t("glossary_label").replace("{word}", text));
            w.setAttribute("aria-expanded", "false");
            w.addEventListener("click", function (e) { e.stopPropagation(); openGloss(w, gloss); });
            w.addEventListener("keydown", function (e) {
              e.stopPropagation();
              if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openGloss(w, gloss); }
            });
          }
          if (doubt.length) {
            // The other reading is one tap away.
            w.classList.add("unsure-w");
            w.tabIndex = 0;
            w.setAttribute("role", "button");
            w.setAttribute("aria-label", text + ": " + t("uncertain"));
            w.setAttribute("aria-expanded", "false");
            w.addEventListener("click", function (e) { e.stopPropagation(); openWhy(w, r, doubt); });
            w.addEventListener("keydown", function (e) {
              e.stopPropagation();
              if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openWhy(w, r, doubt); }
            });
          }
          // In the chosen sentence, pointing at an English word lights the
          // Greek it came from in the panel.
          if (chosen) {
            w.addEventListener("mouseenter", function () { light(piece[1]); });
            w.addEventListener("mouseleave", function () { light([]); });
            w.addEventListener("click", function (e) { e.stopPropagation(); light(piece[1]); });
          }
          into.appendChild(w);
        });
        if (marks.length && i === parts.length - 1) {
          var sup = el("sup", "fn");
          marks.forEach(function (mark) {
            var n = notes.filter(function (x) { return x.mark === mark; })[0];
            var b = el("button", "fn-mark", mark);
            b.type = "button";
            b.setAttribute("aria-label", t("fn_open").replace("{m}", mark));
            b.setAttribute("aria-expanded", "false");
            b.addEventListener("click", function (e) { e.stopPropagation(); openNote(b, n); });
            b.addEventListener("keydown", function (e) { e.stopPropagation(); });
            sup.appendChild(b);
          });
          into.appendChild(sup);
        }
        if (i === parts.length - 1 && !plain()) {
          var echoes = echoTags(r);
          if (echoes) into.appendChild(echoes);
          if (whyDecisions(r).length) {
            var why = el("button", "why-mark", t("why_mark"));
            why.type = "button";
            why.setAttribute("aria-label", t("why_label").replace("{ref}", verseRange(r)));
            why.setAttribute("aria-expanded", "false");
            why.addEventListener("click", function (e) { e.stopPropagation(); openWhy(why, r); });
            why.addEventListener("keydown", function (e) { e.stopPropagation(); });
            into.appendChild(why);
          }
        }
        span.addEventListener("click", function () {
          // Selecting text is not choosing the verse.
          if (!window.getSelection().isCollapsed) return;
          select(r, part[0]);
        });
        span.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(r, part[0]); }
          if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !e.altKey && !e.ctrlKey && !e.metaKey) {
            e.preventDefault();
            roveBy(span, e.key === "ArrowDown" ? 1 : -1);
          }
        });
        para.appendChild(span);
        para.appendChild(document.createTextNode(" "));
      });
    });
    box = page;
    drawUnsureToggle(unsureCount);
    drawNotes(notes);
    drawMargin();
    drawStudy(page);
    markMemo();
    if (recall()) hideWords(page);
  }

  // Study notes (data/study/, English pages): in the Study view, each note
  // under the paragraph that holds the last verse it is about. The build
  // writes the same notes in a block under the text for readers without
  // JavaScript and for search engines; drawn here, that block is hidden.
  function studyShown() {
    return !plain() && settings.study_notes === 0 && !!(DATA.study && DATA.study.length);
  }
  function drawStudy(page) {
    var block = document.getElementById("study-static");
    if (block) block.hidden = true;
    if (!page || !studyShown()) return;
    var after = new Map();   // paragraph -> the last note put under it
    DATA.study.forEach(function (n) {
      var verse = page.querySelector('[data-v="' + n.end + '"]') || page.querySelector('[data-v="' + n.start + '"]');
      var para = verse && verse.closest(".para");
      if (!para) return;
      var box = el("aside", "study-note");
      box.lang = "en";
      var head = el("p", "study-head");
      var range = n.start === n.end ? String(n.start) : n.start + "\u2013" + n.end;
      var go = el("button", "study-ref", DATA.chapter + ":" + range);
      go.type = "button";
      go.setAttribute("aria-label", t("study_ref").replace("{ref}", DATA.chapter + ":" + range));
      go.addEventListener("click", function () {
        var vid = DATA.book + "." + DATA.chapter + "." + n.start;
        var rec = DATA.records.filter(function (r) { return r.refs.indexOf(vid) >= 0; })[0];
        if (rec) select(rec, String(n.start));
      });
      head.appendChild(go);
      head.appendChild(el("strong", null, n.title));
      box.appendChild(head);
      box.appendChild(el("p", null, n.text));
      var prev = after.get(para) || para;
      prev.parentNode.insertBefore(box, prev.nextSibling);
      after.set(para, box);
    });
  }

  function disputedNote() {
    var d = DATA.disputed;
    var note = el("div", "disputed-note");
    note.appendChild(el("p", null, t(d.message || "disputed_note").replace("{ref}", d.ref)));
    var rec = DATA.records.filter(function (r) { return r.id === d.records[0]; })[0];
    if (d.note && rec && !plain()) {
      var why = el("button", "fn-pop-more", t("fn_reasoning") + " \u2192");
      why.type = "button";
      why.addEventListener("click", function () { select(rec, null, d.note); });
      note.appendChild(why);
    }
    // The article that tells the passage's story.
    if (d.article) note.appendChild(articleLink(d.article, "disputed-article"));
    return note;
  }

  // Parallel: each sentence in a row, the page's language beside another,
  // that one at its own level if the reader chose one. Where both sides are
  // linked word by word to the source (alignments), a word lights its
  // partner on the other side: both point at the same Greek or Hebrew
  // words, so no language is ever aligned to another directly.
  function partnerLevel() { return /^[LBR]$/.test(settings.partner_level) ? settings.partner_level : settings.level; }
  function linksAt(r, lang, level) { return !!(r.links && r.links[lang] && r.links[lang][level]); }
  function linkedBoth(other) {
    return DATA.records.some(function (r) { return linksAt(r, textLang(r), settings.level) && linksAt(r, other, partnerLevel()); });
  }
  function hasRuby() {
    return DATA.records.some(function (r) { return r.ruby && Object.keys(r.ruby).length; });
  }

  // The pairs read last, newest first, for the chips above the text.
  function rememberPair(a, b) {
    var pairs = (settings.pairs || []).filter(function (p) { return Array.isArray(p) && !(p[0] === a && p[1] === b); });
    if (settings.pairs && settings.pairs[0] && settings.pairs[0][0] === a && settings.pairs[0][1] === b) return;
    settings.pairs = [[a, b]].concat(pairs).slice(0, 4);
    save();
  }

  // This chapter in another language: the footer's link to it.
  function langHref(code) {
    var a = document.querySelector('a[data-lang="' + code + '"]');
    return a ? a.getAttribute("href") : null;
  }
  function readPair(a, b) {
    settings.partner = b;
    if (a === settings.lang) { setSetting("partner", b); return; }
    var href = langHref(a);
    if (!href) return;
    save();
    location.href = href + location.hash;
  }

  function drawParallel(box) {
    var other = partner();
    if (loadText(other)) return;
    var left = DATA.languages.indexOf(settings.lang) >= 0 ? settings.lang : "en";
    rememberPair(left, other);
    var starts = new Set(DATA.paragraphs);
    var both = linkedBoth(other);
    box.appendChild(parallelRow(left, other));
    DATA.records.forEach(function (r) {
      var heading = DATA.headings[r.id];
      if (heading && settings.headings === 0 && (heading[settings.lang] || heading.en)) {
        box.appendChild(el("h2", "section-head", render(heading[settings.lang] || heading.en)));
      }
      var row = el("div", "prow" + (starts.has(r.id) ? " pstart" : ""));
      row.dataset.record = r.id;
      [textLang(r), other].forEach(function (lang, i) {
        var level = i ? partnerLevel() : settings.level;
        var cell = el("div", "pcell " + (i ? "pother" : "pfirst"));
        var has = r.renderings[lang] && r.renderings[lang][level];
        if (!has) {
          cell.appendChild(el("span", "pmissing", t("not_in_language")));
          row.appendChild(cell);
          return;
        }
        cell.lang = lang;
        var words = el("div", "ptext");
        // Words with no partner are marked only where this side has links.
        var gaps = settings.gaps && both && linksAt(r, lang, level);
        // Each verse its number and words; poetry a block of lines, as in
        // the reading view.
        var poem = poetic(r, lang);
        versePieces(r, lang, level).forEach(function (part) {
          var verse = poem ? el("span", "poem") : words;
          var line = poem ? el("span", "line") : words;
          if (poem) verse.appendChild(line);
          line.appendChild(el("sup", "pv", part[0]));
          part[1].forEach(function (piece) {
            if (piece[0] !== null) { line.appendChild(parallelPiece(r, lang, piece, gaps)); return; }
            if (!poem) { line.appendChild(document.createTextNode(" ")); return; }
            verse.appendChild(document.createTextNode(" "));
            line = el("span", "line");
            verse.appendChild(line);
          });
          if (poem) words.appendChild(verse);
          words.appendChild(document.createTextNode(" "));
        });
        cell.appendChild(words);
        if (i === 0 && lang !== settings.lang) cell.classList.add("fallback");
        // The other side hidden until tapped, to recall it; on a phone,
        // where the two stack, the tap flips the row to the other language.
        if (i === 1 && settings.partner_hide) {
          row.classList.add("covered");
          var show = el("button", "pshow", t("parallel_show").replace("{lang}", t("lang_names")[lang] || lang));
          show.type = "button";
          show.addEventListener("click", function (e) { e.stopPropagation(); flip(row); });
          cell.appendChild(show);
        }
        row.appendChild(cell);
      });
      if (settings.partner_hide) {
        row.addEventListener("click", function (e) {
          if (e.target.closest(".aw")) return;
          flip(row);
        });
      }
      box.appendChild(row);
    });
  }

  function flip(row) {
    row.classList.toggle("flipped");
    var other = row.querySelector(".pother .ptext");
    if (other) other.setAttribute("aria-hidden", row.classList.contains("flipped") ? "false" : "true");
  }

  // A piece of a Parallel cell: a word linked to the source is a button
  // that lights its partners and opens its card; unlinked words are marked
  // when the reader asks to see them.
  var LETTERS = /([\p{L}\p{N}][\p{L}\p{M}\p{N}'’-]*)/u;
  function parallelPiece(r, lang, piece, gaps) {
    var text = render(piece[0]);
    if (!piece[1]) {
      if (!gaps) return wordsNode(text, piece[2], piece[3]);
      var node = piece[2] ? el("span", "wj") : document.createDocumentFragment();
      text.split(LETTERS).forEach(function (bit, k) {
        if (!bit) return;
        if (k % 2) node.appendChild(withReading(el("span", "nolink"), bit, piece[3]));
        else node.appendChild(document.createTextNode(bit));
      });
      return node;
    }
    var w = withReading(el("span", "aw" + (piece[2] ? " wj" : "")), text, piece[3]);
    w.dataset.tokens = piece[1].join(" ");
    w.dataset.lang = lang;
    w.tabIndex = 0;
    w.setAttribute("role", "button");
    w.setAttribute("aria-label", t("wcard_label").replace("{word}", text));
    w.setAttribute("aria-expanded", "false");
    w.addEventListener("click", function (e) { e.stopPropagation(); openWordCard(w, r, piece[1]); });
    w.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); openWordCard(w, r, piece[1]); }
    });
    if (!TOUCH) {
      w.addEventListener("mouseenter", function () { if (!popover) light(piece[1]); });
      w.addEventListener("mouseleave", function () { if (!popover) light([]); });
    }
    return w;
  }

  function parallelRow(a, b) {
    var row = el("div", "prow phead");
    [a, b].forEach(function (l, i) {
      var level = i ? partnerLevel() : settings.level;
      var name = el("div", "pcell", t("lang_names")[l] || l);
      if (i && settings.partner_level && settings.partner_level !== settings.level) name.appendChild(el("span", "plevel", " \u00b7 " + DATA.levelNames[level]));
      row.appendChild(name);
    });
    return row;
  }

  // The card for a linked word in Parallel: the source word under both
  // sides, what each side made of it, and the decisions that chose the
  // wording, with a way to keep the pair.
  // An element's text without its furigana.
  function bare(node) {
    var out = "";
    node.childNodes.forEach(function (c) {
      if (c.nodeType === 3) out += c.data;
      else if (c.nodeName !== "RT") out += bare(c);
    });
    return out;
  }
  function openWordCard(w, r, ids) {
    var same = popover && popover.opener === w;
    closeNote(false);
    if (same) return;
    var set = new Set(ids);
    // Everything aligned to any of these words lights up: its partners
    // and, through them, the rest of a phrase the languages split differently.
    light(ids);
    var row = w.closest(".prow");
    function said(cls) {
      // Pieces side by side are one phrase; a gap between them is shown.
      var bits = [], last = null;
      if (!row) return "";
      row.querySelectorAll("." + cls + " .aw.lit").forEach(function (a) {
        if (last && a.previousSibling === last) bits[bits.length - 1] += bare(a);
        else bits.push(bare(a));
        last = a;
      });
      return bits.join(" \u2026 ");
    }
    var source = ids.map(function (id) { return WORD[id]; }).filter(Boolean);
    var box = el("div", "fn-pop wc-pop");
    box.id = "fn-pop";
    box.setAttribute("role", "dialog");
    var head = el("p", "fn-pop-head");
    var orig = el("span", "wc-source", OWBMarkup.joinWords(source));
    orig.lang = DATA.source;
    head.appendChild(orig);
    var lemmas = source.map(function (x) { return x.lemma; }).filter(function (x, i, a) { return x && a.indexOf(x) === i; });
    // The word to look up and keep: not the article, and of the rest the
    // longest (the noun of "in him", not the preposition).
    var main = source.filter(function (x) { return x.lemma && !/^T-|^T[a-z]/.test(x.morph || ""); })
      .sort(function (a, b) { return b.lemma.length - a.lemma.length; })[0] || source[0];
    if (lemmas.length) {
      var lm = el("span", "wcard-lemma", lemmas.join(" \u00b7 "));
      lm.lang = DATA.source;
      head.appendChild(lm);
    }
    box.setAttribute("aria-label", t("wcard_label").replace("{word}", bare(w)));
    box.appendChild(head);
    var gloss = source.map(function (x) { return HEBREW ? x.gloss.replace(/\./g, " ") : x.gloss; }).filter(Boolean).join(" ");
    if (gloss) box.appendChild(el("p", "wi-gloss", "\u201c" + gloss + "\u201d"));
    var langs = [textLang(r), partner()];
    var texts = [said("pfirst"), said("pother")];
    var dl = el("dl", "wc-sides");
    langs.forEach(function (l, i) {
      dl.appendChild(el("dt", null, t("lang_names")[l] || l));
      var dd = el("dd", null, texts[i] || "\u2014");
      dd.lang = l;
      dl.appendChild(dd);
    });
    box.appendChild(dl);
    // The meaning decided once for every language, then each side's
    // wording: where the two differ, this says why.
    var levels = [settings.level, partnerLevel()];
    var ds = r.decisions.filter(function (d) {
      if (!d.tokens.some(function (id) { return set.has(id); })) return false;
      return d.layer === "meaning" || (d.language === langs[0] && d.levels.includes(levels[0]));
    });
    (r.otherDecisions[langs[1]] || []).forEach(function (d) {
      if (d.levels.includes(levels[1]) && d.tokens.some(function (id) { return set.has(id); })) ds.push(d);
    });
    if (ds.length) {
      box.appendChild(el("p", "wc-why", t("wcard_why")));
      ds.slice(0, 4).forEach(function (d) {
        var p = el("p", "fn-pop-text");
        var tag = d.layer === "meaning" ? t("category")[d.category] || "" : t("lang_names")[d.language] || d.language;
        if (tag) p.appendChild(el("span", "fn-pop-cat", tag));
        p.appendChild(document.createTextNode(" " + render(d.choice) + ": "));
        var why = el("span", null, d.reason);
        if (d.layer !== "meaning" || d.english) why.lang = "en";
        p.appendChild(why);
        box.appendChild(p);
      });
    }
    var links = el("p", "wi-links");
    if (lemmas.length && DATA.word_url) {
      var more = el("a", "fn-pop-more", t("word_page") + " " + FORWARD);
      more.href = DATA.word_url + "?w=" + encodeURIComponent(main.lemma);
      links.appendChild(more);
    }
    if (lemmas.length && window.OWBStudy && window.OWBStudy.setPair) {
      var pair = { w: main.lemma, g: gloss, l: HEBREW ? (main.lang === "A" ? "arc" : "hbo") : "grc",
                   s: OWBMarkup.joinWords(source), a: [langs[0], texts[0]], b: [langs[1], texts[1]],
                   v: r.refs[0], u: location.pathname + "#v" + verseOf(r.refs[0]) };
      var keep = el("button", "mark-bookmark save-word");
      keep.type = "button";
      var showKeep = function () {
        var on = window.OWBStudy.hasPair(pair);
        keep.textContent = t(on ? "pair_saved" : "pair_save");
        keep.setAttribute("aria-pressed", on ? "true" : "false");
      };
      keep.addEventListener("click", function () { window.OWBStudy.setPair(pair, !window.OWBStudy.hasPair(pair)); showKeep(); });
      showKeep();
      links.appendChild(keep);
    }
    if (links.childNodes.length) box.appendChild(links);
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    document.body.appendChild(box);
    popover = box;
    box.opener = w;
    w.setAttribute("aria-expanded", "true");
    w.setAttribute("aria-controls", "fn-pop");
    placeNote();
    box.tabIndex = -1;
    box.focus({ preventScroll: true });
  }

  // Above the text, in Parallel and Interlinear: the language to set beside
  // the page's, or a word on where interlinear links exist so far.
  function drawViewTools() {
    var tools = document.getElementById("view-tools");
    if (!tools) {
      tools = el("div", "view-tools");
      tools.id = "view-tools";
      var box = document.getElementById("text");
      box.parentNode.insertBefore(tools, box);
    }
    tools.textContent = "";
    // Furigana: offered wherever Japanese with written readings is shown.
    var furi = hasRuby() && (settings.lang === "ja" || (parallel() && partner() === "ja"));
    tools.hidden = !(parallel() || interlinear() || recall() || furi);
    if (recall()) {
      tools.appendChild(el("span", "vt-label", MUI.recall_hint));
      [["hide_fewer", -0.3], ["hide_more", 0.3]].forEach(function (x) {
        var b = el("button", "text-tool", MUI[x[0]]);
        b.type = "button";
        b.disabled = x[1] < 0 ? recallShare <= 0.05 : recallShare >= 0.95;
        b.addEventListener("click", function () {
          recallShare = Math.max(0.05, Math.min(1, recallShare + x[1]));
          drawText();
        });
        tools.appendChild(b);
      });
      var all = el("button", "text-tool", MUI.show_all);
      all.type = "button";
      all.addEventListener("click", function () {
        document.querySelectorAll("#text .memo-blank").forEach(function (b) { b.click(); });
      });
      tools.appendChild(all);
      if (DATA.memorize_url) {
        var mine = el("a", "text-tool", MUI.my_verses);
        mine.href = DATA.memorize_url;
        tools.appendChild(mine);
      }
    } else if (parallel()) {
      drawPairTools(tools);
    } else if (interlinear() && !anyLinks(settings.level)) {
      tools.appendChild(el("span", "vt-label", t("interlinear_none")));
    }
    if (furi && !parallel()) tools.appendChild(toggleTool("furigana", t("furigana")));
  }

  // A button that turns a 0/1 setting on and off.
  function toggleTool(name, label) {
    var b = el("button", "text-tool", label);
    b.type = "button";
    b.setAttribute("aria-pressed", settings[name] ? "true" : "false");
    b.addEventListener("click", function () { setSetting(name, settings[name] ? 0 : 1); });
    return b;
  }

  function langSelect(id, codes, value, change) {
    var sel = el("select", "text-tool pair-select");
    sel.id = id;
    codes.forEach(function (c) {
      var o = el("option", null, t("lang_names")[c] || c);
      o.value = c;
      o.lang = settings.lang;
      if (c === value) o.selected = true;
      sel.appendChild(o);
    });
    sel.addEventListener("change", function () { change(sel.value); });
    return sel;
  }

  // Parallel's tools: the two languages (the page's and the one beside
  // it) with a swap, the level of the one beside, the pairs read last,
  // hiding the other side to recall it, and marking unlinked words.
  function drawPairTools(tools) {
    var left = settings.lang, right = partner();
    var names = t("lang_names");
    var pick = el("div", "pair-pick");
    var leftLabel = el("label", "vt-label", t("parallel_reading"));
    leftLabel.htmlFor = "pair-left";
    pick.appendChild(leftLabel);
    // Only languages this chapter is translated into, with a page to go to.
    var lefts = DATA.languages.filter(function (c) { return c === left || langHref(c); });
    pick.appendChild(langSelect("pair-left", lefts, left, function (c) {
      readPair(c, c === right ? left : right);
    }));
    var swap = el("button", "text-tool pair-swap", "\u21c4");
    swap.type = "button";
    swap.setAttribute("aria-label", t("parallel_swap"));
    swap.title = t("parallel_swap");
    swap.hidden = !langHref(right);
    swap.addEventListener("click", function () { readPair(right, left); });
    pick.appendChild(swap);
    var rightLabel = el("label", "vt-label", t("parallel_with"));
    rightLabel.htmlFor = "pair-right";
    pick.appendChild(rightLabel);
    pick.appendChild(langSelect("pair-right", partners(), right, function (c) { setSetting("partner", c); }));
    tools.appendChild(pick);

    var opts = el("div", "pair-opts");
    var lv = el("div", "seg pair-level");
    lv.setAttribute("role", "group");
    lv.setAttribute("aria-label", t("parallel_level").replace("{lang}", names[right] || right));
    opts.appendChild(el("span", "vt-label", t("parallel_level").replace("{lang}", names[right] || right)));
    [["", t("parallel_same")], ["L", DATA.levelNames.L], ["B", DATA.levelNames.B], ["R", DATA.levelNames.R]].forEach(function (x) {
      var b = el("button", "text-tool", x[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", (settings.partner_level || "") === x[0] ? "true" : "false");
      b.addEventListener("click", function () { setSetting("partner_level", x[0]); });
      lv.appendChild(b);
    });
    opts.appendChild(lv);
    opts.appendChild(toggleTool("partner_hide", t("parallel_hide")));
    var both = linkedBoth(right);
    if (both) opts.appendChild(toggleTool("gaps", t("parallel_gaps")));
    if (hasRuby() && (left === "ja" || right === "ja")) opts.appendChild(toggleTool("furigana", t("furigana")));
    tools.appendChild(opts);

    tools.appendChild(el("p", "vt-label pair-note", both ? t("parallel_links").replace("{lang}", names[right] || right)
      : t("parallel_links_none")));

    var recent = (settings.pairs || []).filter(function (p) {
      return Array.isArray(p) && !(p[0] === left && p[1] === right) && DATA.languages.indexOf(p[0]) >= 0 &&
        DATA.languages.indexOf(p[1]) >= 0 && p[0] !== p[1] && (p[0] === left || langHref(p[0]));
    }).slice(0, 3);
    if (recent.length) {
      var chips = el("div", "pair-recent");
      chips.appendChild(el("span", "vt-label", t("parallel_recent")));
      recent.forEach(function (p) {
        var b = el("button", "text-tool", (names[p[0]] || p[0]) + " \u00b7 " + (names[p[1]] || p[1]));
        b.type = "button";
        b.addEventListener("click", function () { readPair(p[0], p[1]); });
        chips.appendChild(b);
      });
      tools.appendChild(chips);
    }
  }

  // Above the text: mark the sentences where a decision is uncertain and,
  // while they are marked, list their verses ("5:9, 5:11"); each opens
  // that verse's reasoning.
  // Above the text: roughly when the chapter is set (DATA.when, from the
  // timeline; English pages) and a map of every place it names (the word
  // cards with a location), drawn when first opened.
  function drawWhenWhere() {
    // The build draws the row (build_site.reader_bars) so the text does
    // not move down when it appears; the first draw takes its place.
    var drawn = document.getElementById("when-where");
    if (drawn && !drawn.hasAttribute("data-ssr")) return;
    var seen = {}, placed = [];
    DATA.records.forEach(function (r) {
      r.source.tokens.forEach(function (id) {
        var i = DATA.cards.tokens[id], c = i === undefined ? null : DATA.cards.list[i];
        if (c && c.at && !seen[i]) { seen[i] = true; placed.push(c); }
      });
    });
    if (!DATA.map) placed = [];
    if (!DATA.when && !placed.length) {
      if (drawn) drawn.parentNode.removeChild(drawn);
      return;
    }
    var box = el("details", "when-where");
    box.id = "when-where";
    var sum = el("summary");
    sum.appendChild(el("span", "ww-title", t("when_where")));
    if (DATA.when) {
      var when = el("span", "ww-when", DATA.when.name + " \u00b7 " + DATA.when.years);
      when.lang = "en";
      sum.appendChild(when);
    }
    if (placed.length) {
      sum.appendChild(el("span", "ww-places", placed.length === 1 ? t("when_place")
        : t("when_places").replace("{n}", placed.length)));
    }
    box.appendChild(sum);
    var body = el("div", "ww-body");
    box.appendChild(body);
    if (DATA.when) {
      var era = el("p", "ww-era");
      var a = el("a", null, DATA.when.era);
      a.href = DATA.when.href;
      a.lang = "en";
      era.appendChild(a);
      era.appendChild(el("span", "fine", " " + t("when_rough")));
      body.appendChild(era);
    }
    box.addEventListener("toggle", function () {
      if (!box.open || box.dataset.drawn || !placed.length) return;
      box.dataset.drawn = "1";
      var fig = el("figure", "pmap ww-map");
      body.appendChild(fig);
      var go = function () {
        OWBMap.draw(fig, placed, DATA.cards.list.filter(function (c) { return c.at; }), { base: DATA.map.base, t: t });
      };
      if (window.OWBMap) return go();
      var js = document.createElement("script");
      js.src = DATA.map.script;
      js.onload = go;
      document.head.appendChild(js);
    });
    if (drawn) {
      drawn.parentNode.replaceChild(box, drawn);
      return;
    }
    var text = document.getElementById("text");
    text.parentNode.insertBefore(box, text);
  }

  // "Say it": the browser reads a word aloud with a modern Greek or Hebrew
  // voice, where it has one. Modern pronunciation, which the title says.
  var SPEECH = { grc: "el-GR", hbo: "he-IL", arc: "he-IL" };
  function sayButton(text, language) {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance || !SPEECH[language]) return null;
    var b = el("button", "say-btn", "\u25B6 " + t("say_it"));
    b.type = "button";
    b.title = t("say_modern");
    b.addEventListener("click", function () {
      var u = new SpeechSynthesisUtterance(text);
      u.lang = SPEECH[language];
      u.rate = 0.8;
      var voice = speechSynthesis.getVoices().filter(function (v) { return v.lang.replace("_", "-").indexOf(u.lang.slice(0, 2)) === 0; })[0];
      if (voice) u.voice = voice;
      speechSynthesis.cancel();
      speechSynthesis.speak(u);
    });
    return b;
  }

  // "See the manuscript": under a manuscript-reading note, links to images
  // of the manuscripts its reasoning names (data/manuscripts.json).
  function manuscriptLinks(d) {
    if (d.category !== "text_variant" || !DATA.manuscripts || !DATA.manuscripts.length) return null;
    var found = DATA.manuscripts.filter(function (m) { return new RegExp(m.match).test(d.reason || ""); });
    if (!found.length) return null;
    var p = el("p", "mss-links");
    p.appendChild(el("span", "mss-label", t("see_manuscripts")));
    found.forEach(function (m, i) {
      if (i) p.appendChild(document.createTextNode(" \u00b7 "));
      var name = el("span", "mss-name", m.name + ": ");
      name.lang = "en";
      p.appendChild(name);
      m.links.forEach(function (l, j) {
        if (j) p.appendChild(document.createTextNode(", "));
        var a = el("a", null, l[0]);
        a.href = l[1];
        a.rel = "noopener";
        a.target = "_blank";
        p.appendChild(a);
      });
    });
    return p;
  }

  // Under the text: three questions for a group to talk about
  // (data/questions/; English pages).
  function drawQuestions() {
    if (!DATA.questions || !DATA.questions.length || document.getElementById("chapter-questions")) return;
    var box = el("details", "chapter-questions");
    box.id = "chapter-questions";
    box.appendChild(el("summary", null, t("questions_title")));
    var list = el("ol");
    DATA.questions.forEach(function (q) { list.appendChild(el("li", null, q)); });
    box.appendChild(list);
    box.appendChild(el("p", "fine", t("questions_note")));
    var text = document.getElementById("text");
    text.parentNode.insertBefore(box, text.nextSibling);
  }

  var scriptMemo = null;
  function scriptView() {
    if (scriptMemo === null) {
      try { scriptMemo = localStorage.getItem("owb.script") === "1"; } catch (e) { scriptMemo = false; }
    }
    return scriptMemo;
  }

  function drawUnsureToggle(n) {
    var bar = document.getElementById("unsure-bar");
    var b = document.getElementById("unsure-toggle");
    // The build's copy of the bar (build_site.reader_bars) holds its room
    // until this one replaces it.
    var drawn = bar && bar.hasAttribute("data-ssr") ? bar : null;
    if (drawn) bar = null;
    if (!bar) {
      bar = el("div", "unsure-bar");
      bar.id = "unsure-bar";
      b = el("button", "text-tool");
      b.id = "unsure-toggle";
      b.type = "button";
      b.addEventListener("click", function () { setSetting("uncertain", settings.uncertain ? 0 : 1); });
      bar.appendChild(b);
      var box = document.getElementById("text");
      if (drawn) drawn.parentNode.replaceChild(bar, drawn);
      else box.parentNode.insertBefore(bar, box);
    }
    // Script view: where the chapter marks who speaks (data/speakers/),
    // each voice's name in the margin, as in a play, for reading aloud.
    var voiced = Object.keys(DATA.speakers || {}).length > 0 && settings.headings === 0 && !parallel();
    var play = document.getElementById("script-toggle");
    if (!play) {
      play = el("button", "text-tool");
      play.id = "script-toggle";
      play.type = "button";
      play.textContent = t("script_view");
      play.addEventListener("click", function () {
        try { localStorage.setItem("owb.script", scriptView() ? "0" : "1"); } catch (e) { /* this page only */ }
        scriptMemo = !scriptView();
        drawText();
      });
      bar.insertBefore(play, b);
    }
    play.hidden = !voiced;
    var poems = !parallel() && !interlinear() && DATA.records.some(function (r) { return poetic(r, textLang(r)); });
    var echo = document.getElementById("echo-toggle");
    if (!echo) {
      echo = el("button", "text-tool");
      echo.id = "echo-toggle";
      echo.type = "button";
      echo.textContent = t("echoes");
      echo.addEventListener("click", function () {
        echoMemo = !echoesOn();
        try { localStorage.setItem("owb.echoes", echoMemo ? "1" : "0"); } catch (e) { /* this page only */ }
        drawText();
      });
      bar.insertBefore(echo, b);
    }
    echo.hidden = !poems;
    echo.setAttribute("aria-pressed", echoesOn() ? "true" : "false");
    play.setAttribute("aria-pressed", scriptView() ? "true" : "false");
    bar.hidden = !n && !voiced && !poems;
    b.hidden = !n;
    b.setAttribute("aria-pressed", settings.uncertain ? "true" : "false");
    b.textContent = t("unsure_toggle").replace("{n}", n);
    var old = bar.querySelector(".unsure-list");
    if (old) old.remove();
    if (!n || !settings.uncertain) return;
    var list = el("span", "unsure-list");
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", t("unsure_list"));
    DATA.records.forEach(function (r) {
      var ds = decisionsFor(r);
      var d = ds.meaning.concat(ds.rendering).filter(function (x) { return x.uncertain; })[0];
      if (!d) return;
      var verse = verseOf(r.refs[0]);
      if (list.childNodes.length) list.appendChild(document.createTextNode(", "));
      var a = el("a", "unsure-ref", /:/.test(verse) ? verse : DATA.chapter + ":" + verse);
      a.href = "#v" + verse;
      if (current === r) a.setAttribute("aria-current", "true");
      a.addEventListener("click", function (e) {
        e.preventDefault();
        e.stopPropagation();
        select(r, verse, d.id);
        reveal(verse);
      });
      list.appendChild(a);
    });
    bar.appendChild(list);
  }

  // After a sentence that echoes other scripture: a quiet tag naming the
  // passage ("Deut 25:4"), from its "Echo of other scripture" decisions that
  // name a chapter and verse. At most two; the tag opens the reasoning.
  function echoTags(r) {
    var seen = {}, out = [];
    r.decisions.forEach(function (d) {
      if (d.layer !== "meaning" || d.category !== "allusion") return;
      var re = refPattern(), text = render(d.choice), m;
      re.lastIndex = 0;
      while ((m = re.exec(text))) {
        var code = DATA.bookRefs.names[m[1]];
        var key = code + " " + m[2] + ":" + m[3] + (m[4] ? "\u2013" + m[4] : "");
        if (seen[key] || (code === DATA.book && Number(m[2]) === DATA.chapter)) continue;
        seen[key] = true;
        out.push({ decision: d, code: code, ref: m[2] + ":" + m[3] + (m[4] ? "\u2013" + m[4] : "") });
      }
    });
    if (!out.length) return null;
    var box = el("span", "echo-tags");
    out.slice(0, 2).forEach(function (x) {
      var names = (DATA.bookRefs.abbr && DATA.bookRefs.abbr[x.code]) || [x.code, x.code];
      var b = el("button", "echo-tag", names[0] + "\u00a0" + x.ref);
      b.type = "button";
      var full = names[1] + " " + x.ref;
      b.title = full;
      b.setAttribute("aria-label", t("echo_tag").replace("{ref}", full));
      b.addEventListener("click", function (e) {
        e.stopPropagation();
        select(r, splitVerses(r, r.renderings[textLang(r)][settings.level]).pop()[0], x.decision.id);
      });
      b.addEventListener("keydown", function (e) { e.stopPropagation(); });
      box.appendChild(b);
    });
    return box;
  }

  // Cross-references (DATA.crossrefs, by verse id, from data/crossrefs/):
  // other passages on the same subject, chosen by the readers of
  // OpenBible.info, most voted first. They are not translation, so they are
  // credited to their source, and the reader can hide them. On wide screens
  // the best few stand in the margin beside their verse; the panel lists a
  // chosen sentence's all. "ISA.40.11", "EZK.34.11-12", "GEN.1.31-2.3".
  var XREF = /^([1-3]?[A-Z]{2,3})\.(\d+)\.(\d+)(?:-(?:(\d+)\.)?(\d+))?$/;
  var XREF_MARGIN = 3;
  var BOOK_ORDER = {};
  Object.keys(DATA.bookRefs.abbr || {}).forEach(function (code, i) { BOOK_ORDER[code] = i; });
  // In Study and Interlinear: Reading and Parallel are for the text alone.
  function xrefsShown() {
    return settings.crossrefs === 0 && (!plain() || interlinear()) && Object.keys(DATA.crossrefs).length > 0;
  }
  function parseXref(text) {
    var m = XREF.exec(text);
    if (!m) return null;
    var cv = m[2] + ":" + m[3] + (m[5] ? "\u2013" + (m[4] ? m[4] + ":" : "") + m[5] : "");
    var names = (DATA.bookRefs.abbr && DATA.bookRefs.abbr[m[1]]) || [m[1], m[1]];
    return { id: text, code: m[1], chapter: Number(m[2]), verse: Number(m[3]),
             short: names[0] + "\u00a0" + cv, full: names[1] + " " + cv };
  }
  // A verse's references, the best max of them, in the Bible's order.
  function xrefs(vid, max) {
    return (DATA.crossrefs[vid] || []).slice(0, max).map(parseXref).filter(Boolean).sort(function (a, b) {
      return (BOOK_ORDER[a.code] - BOOK_ORDER[b.code]) || (a.chapter - b.chapter) || (a.verse - b.verse);
    });
  }
  // Into the reader where that chapter is translated, otherwise to search.
  // Pointing at it shows the passage in a preview; on a touch screen the
  // first tap shows the preview, which has the link on.
  function xrefLink(x, label) {
    var away = !translated(x.code, x.chapter);
    var a = el("a", "xr-link" + (away ? " xr-away" : ""), label);
    a.href = refUrl(x.code, x.chapter, x.verse, x.full);
    a.setAttribute("aria-haspopup", "dialog");
    a.addEventListener("click", function (e) {
      e.stopPropagation();
      if (TOUCH && !(popover && popover.opener === a)) { e.preventDefault(); openXrefs(a, [x], true); }
    });
    a.addEventListener("mouseenter", function () { if (!TOUCH) hoverXrefs(a, [x]); });
    a.addEventListener("mouseleave", leaveXrefs);
    return a;
  }

  // Previews: the passage's words, fetched a chapter at a time from
  // DATA.verses.url (build_site.verse_files) and kept for the visit. Our
  // text at the reader's level and settings, in the reading language or
  // else English; a verse not translated yet in the comparison edition,
  // labelled as not ours. A range shows its first XREF_VERSES verses.
  var TOUCH = window.matchMedia && window.matchMedia("(hover: none)").matches;
  var XREF_VERSES = 4;
  var chapterFiles = {};
  function chapterFile(code, chapter) {
    var key = code + "/" + chapter;
    if (!chapterFiles[key]) {
      chapterFiles[key] = fetch(DATA.verses.url + key + ".json").then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      });
      chapterFiles[key].catch(function () { delete chapterFiles[key]; });
    }
    return chapterFiles[key];
  }
  // The verses of x, at most XREF_VERSES of them, as [chapter, verse, got]:
  // its first chapter from its first verse, then the next chapter's from
  // verse 1 where the range runs on. more: the range is longer than that.
  function xrefVerses(x) {
    var m = XREF.exec(x.id);
    var lastCh = m[5] ? Number(m[4] || m[2]) : x.chapter, lastV = m[5] ? Number(m[5]) : x.verse;
    var out = [];
    function walk(c, v) {
      return chapterFile(x.code, c).then(function (file) {
        for (; out.length < XREF_VERSES && (c < lastCh || v <= lastV); v++) {
          var got = verseFrom(file, String(v));
          if (!got) break;
          out.push([c, v, got]);
        }
        if (out.length < XREF_VERSES && c < lastCh) return walk(c + 1, 1);
        var end = out[out.length - 1];
        return { list: out, more: !end || end[0] !== lastCh || end[1] !== lastV };
      });
    }
    return walk(x.chapter, x.verse);
  }
  // One verse from a chapter file: {text, lang} or {text, compare: name}.
  function verseFrom(file, v) {
    var own = file.v && file.v[v];
    var lang = own && (own[settings.lang] ? settings.lang : own.en ? "en" : null);
    if (lang) {
      var levels = own[lang];
      return { text: flat(render(levels[settings.level] || levels.B)), lang: lang };
    }
    var editions = DATA.verses.compare;
    for (var i = 0; i < editions.length; i++) {
      var c = file.c && file.c[editions[i][0]];
      if (c && c[v]) return { text: c[v], compare: editions[i][1], lang: editions[i][2] };
    }
    return null;
  }
  function fillXref(body, x) {
    xrefVerses(x).then(function (span) {
      if (!span.list.length) throw new Error("no verse");
      body.textContent = "";
      var p = el("p", "xr-pop-text"), source = null;
      span.list.forEach(function (item, i) {
        var got = item[2];
        if (span.list.length > 1) p.appendChild(el("sup", null, (item[0] !== x.chapter ? item[0] + ":" : "") + item[1]));
        var words = el("span", null, got.text + (i < span.list.length - 1 ? " " : ""));
        if (got.lang !== settings.lang) words.lang = got.lang;
        p.appendChild(words);
        if (got.compare) source = got.compare;
      });
      if (span.more) p.appendChild(document.createTextNode(" \u2026"));
      body.appendChild(p);
      if (source) body.appendChild(el("p", "xref-src", t("xref_nt") + ". " + t("xref_source").replace("{name}", source)));
      placeNote();
    }).catch(function () {
      body.textContent = "";
      body.appendChild(el("p", "empty", t("xr_failed")));
      placeNote();
    });
  }
  // A preview of each of list, under opener. focus: move focus into it (a
  // tap or a key), not on a hover.
  function openXrefs(opener, list, focus, label) {
    var same = popover && popover.opener === opener;
    closeNote(false);
    if (same) return;
    var box = el("div", "fn-pop xr-pop");
    box.id = "fn-pop";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", label || list[0].full);
    var first = null;
    list.forEach(function (x) {
      var item = el("div", "xr-pop-item");
      var head = el("p", "fn-pop-head");
      head.appendChild(el("span", "note-ref", x.full));
      item.appendChild(head);
      var body = el("div", "xr-pop-body");
      body.appendChild(el("p", "empty", t("xr_loading")));
      item.appendChild(body);
      var go = el("a", "fn-pop-more", t("xr_read") + " \u2192");
      go.href = refUrl(x.code, x.chapter, x.verse, x.full);
      item.appendChild(go);
      if (!first) first = go;
      box.appendChild(item);
      fillXref(body, x);
    });
    // On a phone the preview is a sheet at the foot of the screen, with a
    // way to close it.
    if (narrow()) {
      var shut = el("button", "sheet-close xr-close", "\u00d7");
      shut.type = "button";
      shut.setAttribute("aria-label", t("close"));
      shut.addEventListener("click", function (e) { e.stopPropagation(); closeNote(true); });
      box.insertBefore(shut, box.firstChild);
    }
    box.addEventListener("click", function (e) { e.stopPropagation(); });
    box.addEventListener("mouseenter", function () { clearTimeout(xrefTimer); });
    box.addEventListener("mouseleave", leaveXrefs);
    document.body.appendChild(box);
    popover = box;
    box.opener = opener;
    opener.setAttribute("aria-expanded", "true");
    opener.setAttribute("aria-controls", "fn-pop");
    placeNote();
    if (focus) first.focus({ preventScroll: true });
  }
  // On a hover: open after a moment, close a moment after the pointer leaves
  // both the link and the preview.
  var xrefTimer = null;
  function hoverXrefs(a, list) {
    clearTimeout(xrefTimer);
    if (popover && popover.opener === a) return;
    xrefTimer = setTimeout(function () { openXrefs(a, list, false); }, 300);
  }
  function leaveXrefs() {
    clearTimeout(xrefTimer);
    xrefTimer = setTimeout(function () {
      if (popover && popover.classList.contains("xr-pop") && !popover.matches(":hover")) closeNote(false);
    }, 250);
  }
  function xrefLine(node, list, long) {
    list.forEach(function (x, i) {
      if (i) node.appendChild(document.createTextNode("; "));
      node.appendChild(xrefLink(x, long ? x.full : x.short));
    });
    return node;
  }

  // The margin beside the text (#xr-margin, before #text, so copying the
  // text never takes it along): each verse's number and its best
  // references. The style sheet shows it only where there is room.
  function drawMargin() {
    var box = document.getElementById("xr-margin");
    if (!box) return;
    box.textContent = "";
    document.body.classList.toggle("xr-on", xrefsShown());
    if (!xrefsShown()) { layoutMargin(); return; }
    var seen = {};
    document.querySelectorAll("#text .verse").forEach(function (span) {
      var v = span.dataset.v, vid = verseId(v);
      if (seen[vid] || !DATA.crossrefs[vid]) return;
      seen[vid] = true;
      var note = el("p", "xr-note" + (currentVerse === v ? " on" : ""));
      note.setAttribute("role", "group");
      note.setAttribute("aria-label", t("crossrefs_label").replace("{v}", v));
      note.appendChild(el("span", "xr-v", v));
      xrefLine(note, xrefs(vid, XREF_MARGIN), false);
      note.verse = span;
      box.appendChild(note);
    });
    layoutMargin();
  }

  // Each note level with its verse, or just below the note before it.
  // Notes that run past the end of the text lengthen it, so they never
  // reach the notes below.
  function layoutMargin() {
    var box = document.getElementById("xr-margin"), text = document.getElementById("text");
    if (!box) return;
    var room = getComputedStyle(box).display !== "none" && box.children.length > 0;
    var need = "";
    if (room) {
      box.style.top = text.offsetTop + "px";
      box.style.left = (RTL ? text.offsetLeft - box.offsetWidth : text.offsetLeft + text.offsetWidth) + "px";
      var top = box.getBoundingClientRect().top, below = 0;
      Array.prototype.forEach.call(box.children, function (note) {
        var y = Math.max(Math.round(note.verse.getBoundingClientRect().top - top), below);
        note.style.top = y + "px";
        below = y + note.offsetHeight + 6;
      });
      var last = text.lastElementChild;
      var height = last ? last.getBoundingClientRect().bottom - text.getBoundingClientRect().top : 0;
      if (below > height) need = Math.ceil(below) + "px";
    }
    if (text.style.minHeight !== need) text.style.minHeight = need;
  }
  if (window.ResizeObserver) new ResizeObserver(layoutMargin).observe(document.getElementById("text"));

  // A verse number in the text. Where the margin has no room (phones), a
  // verse with cross-references carries a small mark by its number that
  // opens their previews; the style sheet shows it only there.
  function verseNumber(v) {
    if (v === "0") return document.createDocumentFragment();
    var sup = el("sup", null);
    var page = DATA.versePages && DATA.versePages[v];
    if (page) {
      // The verse's own page (build_site.chapter_text). A plain click does
      // what a click on the verse does; a click to open it elsewhere (a
      // new tab, a modifier key) goes to the page.
      var a = el("a", "vn-link", v);
      a.href = page;
      a.addEventListener("click", function (e) {
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && e.button === 0) e.preventDefault();
      });
      sup.appendChild(a);
    } else sup.textContent = v;
    var vid = verseId(v);
    if (!xrefsShown() || !DATA.crossrefs[vid]) return sup;
    var b = el("button", "xr-mark");
    b.type = "button";
    var label = t("crossrefs_label").replace("{v}", v);
    b.setAttribute("aria-label", label);
    b.setAttribute("aria-haspopup", "dialog");
    b.setAttribute("aria-expanded", "false");
    b.addEventListener("click", function (e) { e.stopPropagation(); openXrefs(b, xrefs(vid), true, label); });
    b.addEventListener("keydown", function (e) { e.stopPropagation(); });
    sup.appendChild(b);
    return sup;
  }

  // In the panel: the chosen sentence's references, each verse's in full.
  function xrefSection(r) {
    if (settings.crossrefs !== 0) return null;
    var vids = r.refs.filter(function (vid) { return DATA.crossrefs[vid]; });
    if (!vids.length) return null;
    var box = el("div", "xr-panel");
    box.appendChild(el("h3", null, t("crossrefs")));
    var list = el("ul", "xr-list");
    vids.forEach(function (vid) {
      var li = el("li");
      if (r.refs.length > 1) li.appendChild(el("span", "xr-v", verseOf(vid)));
      list.appendChild(xrefLine(li, xrefs(vid), true));
    });
    box.appendChild(list);
    box.appendChild(el("p", "hint xr-credit", t("crossrefs_credit")));
    return box;
  }

  // Below the passage: its footnotes, or every note in the chapter grouped
  // by topic (meaning notes, and the wording notes for this language and
  // level), with the uncertain ones as a topic of their own.
  var notesTab = "foot", topic = null;

  // Printing shows the footnotes at the end, whatever the notes tab shows.
  var screenTab = null;
  window.addEventListener("beforeprint", function () {
    screenTab = notesTab;
    notesTab = "foot";
    drawText();
  });
  window.addEventListener("afterprint", function () {
    if (screenTab) { notesTab = screenTab; screenTab = null; drawText(); }
  });

  var notesOpen = false, NOTES_FOLDED = 3;
  function drawNotes(notes) {
    var section = document.getElementById("notes");
    if (!section) return;
    section.textContent = "";
    var all = [];
    DATA.records.forEach(function (r) {
      var ds = decisionsFor(r);
      ds.meaning.concat(ds.rendering).forEach(function (d) { all.push({ record: r, decision: d }); });
    });
    section.hidden = !all.length;
    if (!all.length) return;
    if (!notes.length) notesTab = "topic";
    var head = el("div", "notes-head");
    head.appendChild(el("h2", null, t("notes")));
    var tabs = el("div", "notes-tabs");
    tabs.setAttribute("role", "group");
    [["foot", t("notes_foot") + " (" + notes.length + ")"], ["topic", t("notes_topic") + " (" + all.length + ")"]]
      .forEach(function (tab) {
        if (tab[0] === "foot" && !notes.length) return;
        var b = el("button", "notes-tab", tab[1]);
        b.type = "button";
        b.setAttribute("aria-pressed", notesTab === tab[0] ? "true" : "false");
        b.addEventListener("click", function () { notesTab = tab[0]; drawNotes(notes); });
        tabs.appendChild(b);
      });
    head.appendChild(tabs);
    section.appendChild(head);

    if (notesTab === "foot") {
      var list = el("ol");
      // On phones a long list of notes is a wall after the text: the first
      // few, then "Show all". Each letter in the text opens its own note.
      var folded = narrow() && !notesOpen && notes.length > NOTES_FOLDED + 1;
      notes.forEach(function (n, i) {
        if (folded && i >= NOTES_FOLDED) return;
        var item = el("li");
        var button = el("button", "note");
        button.type = "button";
        button.appendChild(el("span", "note-mark", n.mark));
        button.appendChild(el("span", "note-ref", verseRange(n.record)));
        var text = el("span", "note-text", noteText(n.decision));
        if (n.decision.english) text.lang = "en";
        button.appendChild(text);
        button.addEventListener("click", function () { select(n.record, null, n.decision.id); });
        item.appendChild(button);
        list.appendChild(item);
      });
      section.appendChild(list);
      if (folded) {
        var all_ = el("button", "notes-more", t("uses_all").replace("{n}", notes.length));
        all_.type = "button";
        all_.addEventListener("click", function () {
          notesOpen = true;
          drawNotes(notes);
          var items = section.querySelectorAll("li .note");
          if (items[NOTES_FOLDED]) items[NOTES_FOLDED].focus({ preventScroll: true });
        });
        section.appendChild(all_);
      }
      return;
    }

    // Topics: each category with its count, then "Uncertain".
    var counts = {}, order = [];
    all.forEach(function (n) {
      var c = n.decision.category;
      if (!(c in counts)) { counts[c] = 0; order.push(c); }
      counts[c]++;
    });
    var unsure = all.filter(function (n) { return n.decision.uncertain; }).length;
    var chips = el("div", "topic-chips");
    function chip(value, label, n) {
      var b = el("button", "topic-chip" + (value === "uncertain" ? " unc" : ""), label + " " + n);
      b.type = "button";
      b.setAttribute("aria-pressed", topic === value ? "true" : "false");
      b.addEventListener("click", function () { topic = value; drawNotes(notes); });
      chips.appendChild(b);
    }
    if (topic && topic !== "uncertain" && !(topic in counts)) topic = null;
    chip(null, t("notes_all"), all.length);
    order.sort(function (a, b) { return counts[b] - counts[a]; }).forEach(function (c) {
      chip(c, t("category")[c] || c, counts[c]);
    });
    if (unsure) chip("uncertain", t("uncertain"), unsure);
    section.appendChild(chips);

    var shown = all.filter(function (n) {
      return !topic || (topic === "uncertain" ? n.decision.uncertain : n.decision.category === topic);
    });
    var list2 = el("ul", "topic-list");
    shown.forEach(function (n) {
      var d = n.decision;
      var item = el("li");
      var button = el("button", "note");
      button.type = "button";
      button.appendChild(el("span", "note-ref", verseRange(n.record)));
      var body = el("span", "note-text");
      body.appendChild(el("span", "topic-cat", t("category")[d.category] || d.category));
      if (d.uncertain) body.appendChild(el("span", "badge unc", t("uncertain")));
      body.appendChild(el("span", "topic-choice", render(d.choice)));
      button.appendChild(body);
      button.addEventListener("click", function () { select(n.record, null, d.id); });
      item.appendChild(button);
      list2.appendChild(item);
    });
    section.appendChild(list2);
  }

  function highlight(ids, card) {
    var set = new Set(ids);
    document.querySelectorAll(".word").forEach(function (w) {
      w.classList.toggle("on", set.has(w.dataset.id));
    });
    document.querySelectorAll(".card").forEach(function (c) { c.classList.toggle("on", c === card); });
    document.querySelectorAll(".aw").forEach(function (a) {
      a.classList.toggle("on", a.dataset.tokens.split(" ").some(function (id) { return set.has(id); }));
    });
  }

  // "Mark 14:54" or "2 Corinthians 7:9-10" in a note becomes a link: into
  // the reader where that chapter is translated, otherwise to search (which
  // says it is not translated yet). Book names come from DATA.bookRefs.
  var REF = null;
  function refPattern() {
    if (REF) return REF;
    var names = Object.keys(DATA.bookRefs.names).sort(function (a, b) { return b.length - a.length; })
      .map(function (n) { return n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    var tail = "(" + names.join("|") + ") (\\d+):(\\d+)(?:[-\u2013](\\d+))?";
    // \b is ASCII-only; Han and kana run on without spaces.
    try { REF = new RegExp("(?<!(?![\\p{sc=Han}\\p{sc=Hiragana}\\p{sc=Katakana}])[\\p{L}\\p{M}\\p{N}])" + tail, "gu"); }
    catch (e) { REF = new RegExp("\\b" + tail, "g"); }
    return REF;
  }

  function refUrl(code, chapter, verse, label) {
    var have = DATA.bookRefs.chapters[code] || [];
    if (have.indexOf(chapter) < 0) return DATA.bookRefs.search + "?q=" + encodeURIComponent(label);
    if (code === DATA.book && chapter === DATA.chapter) return "#v" + verse;
    return (DATA.lang === "en" ? "" : "/" + DATA.lang) + "/" + code.toLowerCase() + "/" + chapter + "/#v" + verse;
  }

  function translated(code, chapter) {
    return (DATA.bookRefs.chapters[code] || []).indexOf(chapter) >= 0;
  }

  // away, when given, collects the references to chapters not translated
  // yet; they stay plain text, and the caller shows them as cards
  // (refCards) instead of sending the reader to a search that finds nothing.
  function linked(tag, cls, text, away) {
    var node = el(tag, cls);
    var re = refPattern(), at = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(text))) {
      node.appendChild(document.createTextNode(text.slice(at, m.index)));
      var code = DATA.bookRefs.names[m[1]], chapter = Number(m[2]);
      if (away && !translated(code, chapter)) {
        node.appendChild(el("span", "sref sref-away", m[0]));
        if (!away.some(function (x) { return x.label === m[0]; }))
          away.push({ label: m[0], code: code, chapter: chapter, first: Number(m[3]), last: Number(m[4] || m[3]) });
      } else {
        var a = el("a", "sref", m[0]);
        a.href = refUrl(code, chapter, Number(m[3]), m[0]);
        a.addEventListener("click", function (e) { e.stopPropagation(); });
        node.appendChild(a);
      }
      at = m.index + m[0].length;
    }
    node.appendChild(document.createTextNode(text.slice(at)));
    return node;
  }

  // A reference to a chapter not translated yet: the reference, "Not
  // translated yet", and the verse from a public-domain Bible for comparison
  // (DATA.compare, chosen at build time), labelled as not ours. Search stays
  // as a second way on.
  function refCards(away) {
    var box = el("div", "xrefs");
    away.forEach(function (x) {
      var card = el("div", "xref");
      var head = el("p", "xref-head");
      head.appendChild(el("span", "xref-ref", x.label));
      head.appendChild(el("span", "xref-nt", t("xref_nt")));
      var search = el("a", "xref-search", t("xref_search"));
      search.href = DATA.bookRefs.search + "?q=" + encodeURIComponent(x.label);
      search.addEventListener("click", function (e) { e.stopPropagation(); });
      head.appendChild(search);
      card.appendChild(head);
      var verses = (DATA.compare && DATA.compare.verses) || {};
      var text = el("p", "xref-text");
      text.lang = DATA.compare ? DATA.compare.lang : "en";
      var many = x.last > x.first;
      for (var v = x.first; v <= Math.max(x.first, x.last); v++) {
        var words = verses[x.code + "." + x.chapter + "." + v];
        if (!words) continue;
        if (many) text.appendChild(el("sup", null, v + " "));
        text.appendChild(document.createTextNode(words + " "));
      }
      // The build brings the first few verses of a long range.
      if (text.childNodes.length && x.last - x.first >= 4) text.appendChild(document.createTextNode("…"));
      if (text.childNodes.length) {
        card.appendChild(text);
        card.appendChild(el("p", "xref-src", t("xref_source").replace("{name}", DATA.compare.name)));
      }
      box.appendChild(card);
    });
    return box;
  }

  // Key terms and the people, places and peoples in the chosen sentence
  // (DATA.cards, from data/key_terms.json and data/names.json). Tapping one
  // lights its words in the Greek or Hebrew above.
  // Where it happens: a map of the chosen sentence's places (web/map.js,
  // loaded the first time), with the rest of the page's faintly around them.
  function drawMap(panel) {
    var seen = {}, placed = [];
    current.source.tokens.forEach(function (id) {
      var i = DATA.cards.tokens[id], c = i === undefined ? null : DATA.cards.list[i];
      if (c && c.at && !seen[i]) { seen[i] = true; placed.push(c); }
    });
    if (!placed.length || !DATA.map) return;
    var fig = el("figure", "pmap");
    panel.appendChild(fig);
    var go = function () {
      OWBMap.draw(fig, placed, DATA.cards.list.filter(function (c) { return c.at; }), { base: DATA.map.base, t: t });
      // A journey with a stop in this sentence (data/journeys.json): follow it on the journeys page.
      var trips = (DATA.journeys || []).filter(function (j) {
        return j.verses.some(function (v) { return current.refs.indexOf(v) >= 0; });
      });
      if (!trips.length) return;
      var p = el("p", "pmap-journeys");
      trips.forEach(function (j) {
        var a = el("a", null, t("map_journey").replace("{name}", j.name));
        a.href = j.href;
        p.appendChild(a);
      });
      fig.appendChild(p);
    };
    if (window.OWBMap) return go();
    var js = document.createElement("script");
    js.src = DATA.map.script;
    js.onload = go;
    document.head.appendChild(js);
  }

  function drawWordCards(panel) {
    var byCard = {};
    current.source.tokens.forEach(function (id) {
      var i = DATA.cards.tokens[id];
      if (i !== undefined) (byCard[i] = byCard[i] || []).push(id);
    });
    var found = Object.keys(byCard).map(Number);
    if (!found.length) return;
    panel.appendChild(el("h3", null, t("cards_title")));
    var list = el("div", "wcards");
    found.sort(function (a, b) { return DATA.cards.list[a].type === "term" ? -1 : DATA.cards.list[b].type === "term" ? 1 : a - b; })
      .forEach(function (i) {
        var c = DATA.cards.list[i];
        var card = el("button", "wcard " + c.type);
        card.type = "button";
        var head = el("span", "wcard-head");
        head.appendChild(el("span", "wcard-title", c.title));
        var lemma = el("span", "wcard-lemma", c.lemma);
        lemma.lang = DATA.source;
        head.appendChild(lemma);
        head.appendChild(el("span", "wcard-kind", t("card_kind")[c.type === "term" ? "term" : c.kind] || ""));
        card.appendChild(head);
        // A key term's note is for translators; readers get the rule it keeps.
        // A term whose English differs by level (gospel) names each level's.
        if (c.type === "term") card.appendChild(el("span", "wcard-note", c.rule || t("card_term").replace("{words}", c.english.join(", "))));
        else card.appendChild(el("span", "wcard-note", c.note));
        card.addEventListener("click", function () { highlight(byCard[i], null); light(byCard[i]); });
        list.appendChild(card);
        // A key term links to its page: every place the translation uses it.
        if (c.href) {
          var more = el("a", "wcard-link", t("card_term_link"));
          more.href = c.href;
          list.appendChild(more);
        }
      });
    panel.appendChild(list);
  }

  function drawCard(d, record) {
    var card = el("div", "card");
    card.tabIndex = 0;
    card.dataset.decision = d.id;
    var cat = el("div", "cat", t("category")[d.category] || d.category);
    if (d.uncertain) cat.appendChild(el("span", "badge unc", t("uncertain")));
    if (d.footnote) cat.appendChild(el("span", "badge", t("footnote")));
    card.appendChild(cat);
    var choice = el("div", "choice", render(d.choice));
    if (d.english) choice.lang = "en";
    card.appendChild(choice);
    if (d.alternatives.length) {
      var alts = el("div", "alts", t("also"));
      var altText = el("span", null, d.alternatives.map(render).join("; "));
      if (d.english) altText.lang = "en";
      alts.appendChild(altText);
      card.appendChild(alts);
    }
    var away = [];
    var why = linked("p", "why", d.reason, away);
    if (d.english) why.lang = "en";
    card.appendChild(why);
    var mss = manuscriptLinks(d);
    if (mss) card.appendChild(mss);
    if (away.length) card.appendChild(refCards(away));
    var article = noteArticle(record, d);
    if (article) card.appendChild(readArticle(article, "note-article"));
    var ask = askLink(d);
    ask.classList.add("card-ask");
    card.appendChild(ask);
    function on() { highlight(d.tokens, card); }
    card.addEventListener("click", on);
    card.addEventListener("focus", on);
    return card;
  }

  // Elsewhere in the translation: every other verse with this dictionary
  // form, from the site-wide index (fetched once, on the first tap).
  var usesIndex = null;
  function loadUses() {
    if (!usesIndex) {
      usesIndex = fetch(DATA.uses).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      });
      usesIndex.catch(function () { usesIndex = null; });
    }
    return usesIndex;
  }

  function verseUrl(vid) {
    var p = vid.split(".");
    if (p[0] === DATA.book && Number(p[1]) === DATA.chapter) return "#v" + p[2];
    return (DATA.lang === "en" ? "" : "/" + DATA.lang) + "/" + p[0].toLowerCase() + "/" + p[1] + "/#v" + p[2];
  }

  function drawUses(word) {
    var box = el("div", "uses");
    box.appendChild(el("p", "uses-title", t("uses_loading")));
    var here = Object.keys(DATA.words).filter(function (vid) {
      return DATA.words[vid].some(function (w) { return w.id === word.id; });
    })[0];
    loadUses().then(function (index) {
      var places = (index[word.lemma] || []).filter(function (vid) { return vid !== here; });
      box.textContent = "";
      var n = places.length;
      box.appendChild(el("p", "uses-title",
        n ? t(n === 1 ? "uses_one" : "uses_many").replace("{n}", n) : t("uses_none")));
      if (!n) return;
      var list = el("p", "uses-list");
      var SHOW = 12;
      function add(from, to) {
        places.slice(from, to).forEach(function (vid) {
          var p = vid.split(".");
          var a = el("a", "use", (DATA.books[p[0]] || p[0]) + " " + p[1] + ":" + p[2]);
          a.href = verseUrl(vid);
          list.insertBefore(a, more);
        });
      }
      var more = null;
      if (n > SHOW) {
        more = el("button", "use use-more", t("uses_all").replace("{n}", n));
        more.type = "button";
        more.addEventListener("click", function () { add(SHOW, n); more.remove(); });
        list.appendChild(more);
      }
      add(0, SHOW);
      box.appendChild(list);
    }, function () {
      box.textContent = "";
      box.appendChild(el("p", "uses-title", t("uses_failed")));
    });
    return box;
  }

  // Before a verse is chosen, the wide panel shows the chapter's sections
  // as links, and where its notes are: a map of the chapter while reading.
  function chapterOutline() {
    var heads = Array.prototype.slice.call(document.querySelectorAll("#text .section-head"));
    var notes = document.getElementById("notes");
    if (!heads.length && (!notes || notes.hidden)) return null;
    var box = el("nav", "outline");
    box.setAttribute("aria-labelledby", "outline-title");
    var h = el("h3", null, t("outline"));
    h.id = "outline-title";
    box.appendChild(h);
    var list = el("ol");
    heads.forEach(function (head, i) {
      if (!head.id) head.id = "s" + (i + 1);
      var next = head.nextElementSibling && head.nextElementSibling.querySelector(".verse[data-v]");
      var li = el("li");
      var a = el("a", null, head.textContent);
      a.href = "#" + head.id;
      if (next) li.appendChild(el("span", "outline-v", next.getAttribute("data-v")));
      li.insertBefore(a, li.firstChild);
      list.appendChild(li);
    });
    if (heads.length) box.appendChild(list);
    if (notes && !notes.hidden) {
      var n = el("a", "outline-notes", t("notes"));
      n.href = "#notes";
      box.appendChild(n);
    }
    return box;
  }

  // Which words change between the levels (the panel's "Mark what
  // changes"): a word of one level is marked when the longest run of words
  // it shares with each other level leaves it out. Words compare without
  // case or punctuation.
  var levelDiffMemo = null;
  function levelDiffOn() {
    if (levelDiffMemo === null) {
      try { levelDiffMemo = localStorage.getItem("owb.lvldiff") === "1"; } catch (e) { levelDiffMemo = false; }
    }
    return levelDiffMemo;
  }
  function levelWords(r, lang, code) {
    var words = [];
    splitVerses(r, render(r.renderings[lang][code])).forEach(function (part) {
      part[1].split(/\s+/).forEach(function (w) { if (w) words.push(w); });
    });
    return words;
  }
  function levelKept(a, b) {
    // a's words in a longest common subsequence with b.
    var key = function (w) { return w.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ""); };
    var A = a.map(key), B = b.map(key), n = A.length, m = B.length;
    var dp = [];
    for (var i = 0; i <= n; i++) { dp.push(new Array(m + 1).fill(0)); }
    for (i = n - 1; i >= 0; i--) {
      for (var j = m - 1; j >= 0; j--) {
        dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    var out = new Array(n).fill(false);
    i = 0; j = 0;
    while (i < n && j < m) {
      if (A[i] === B[j]) { out[i] = true; i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
      else j++;
    }
    return out;
  }
  function levelChanges(r, lang) {
    var w = { L: levelWords(r, lang, "L"), B: levelWords(r, lang, "B"), R: levelWords(r, lang, "R") };
    var out = {};
    Object.keys(w).forEach(function (code) {
      var others = Object.keys(w).filter(function (c) { return c !== code; });
      var keeps = others.map(function (c) { return levelKept(w[code], w[c]); });
      out[code] = w[code].map(function (_, i) { return keeps.some(function (k) { return !k[i]; }); });
    });
    return out;
  }

  // A famous older English wording the text does not use (DATA.familiar,
  // English pages only): a note in the panel leading to the decision that
  // says why.
  function familiarFor(r) {
    var known = DATA.familiar || {};
    var vid = r.refs.filter(function (v) { return known[v]; })[0];
    return vid ? known[vid] : null;
  }
  function familiarNote(known) {
    var box = el("div", "familiar-note");
    var q = el("p");
    var parts = t("familiar").split("{phrase}");
    q.appendChild(document.createTextNode(parts[0]));
    q.appendChild(el("q", null, known[0]));
    q.appendChild(document.createTextNode(parts[1] || ""));
    box.appendChild(q);
    var why = el("button", "link-button", t("familiar_why"));
    why.type = "button";
    why.addEventListener("click", function () {
      var card = panelEl.querySelector('.card[data-decision="' + known[2] + '"]');
      if (card) { card.focus({ preventScroll: true }); card.scrollIntoView({ block: "start", behavior: scrollMotion() }); }
    });
    box.appendChild(why);
    return box;
  }

  function drawPanel() {
    var panel = panelEl;
    panel.textContent = "";
    if (!current) {
      panel.appendChild(el("h2", null, t("empty_title")));
      panel.appendChild(el("p", "empty", t("empty_text")));
      var outline = chapterOutline();
      if (outline) panel.appendChild(outline);
      panel.appendChild(el("p", "keys", t("keys_hint")));
      return;
    }
    var close = el("button", "sheet-close", "\u00d7");
    close.type = "button";
    close.setAttribute("aria-label", t("close"));
    close.addEventListener("click", deselect);
    panel.appendChild(close);
    var handle = el("button", "sheet-handle");
    handle.type = "button";
    handle.setAttribute("aria-expanded", panelEl.classList.contains("full") ? "true" : "false");
    handle.setAttribute("aria-label", t("sheet_expand"));
    handle.addEventListener("click", function () { expand(!panelEl.classList.contains("full")); });
    panel.appendChild(handle);
    var ref = DATA.title.replace(/[\d:\u2013\s]+$/, "") + " " + (crossesChapter(current) ? "" : DATA.chapter + ":") +
      verseRange(current);
    var title = el("h2", "panel-title");
    var at = verseIndex(), count = verses().length;
    title.appendChild(stepButton(-1, at <= 0));
    title.appendChild(el("span", "panel-ref", ref));
    title.appendChild(stepButton(1, at < 0 || at >= count - 1));
    panel.appendChild(title);
    panel.appendChild(toolRow());
    // One row of actions, the rest folded under "More", so the reasoning
    // starts near the top; the sticky title holds only the reference.
    var actions = el("div", "panel-actions");
    actions.appendChild(bookmarkButton(currentVerse));
    actions.appendChild(linkButton(currentVerse));
    actions.appendChild(citeButton());
    if (MEM) actions.appendChild(memoButton());
    actions.appendChild(moreButton());
    panel.appendChild(actions);
    panel.appendChild(citeBox(currentVerse));
    if (MEM) panel.appendChild(memoBox());
    panel.appendChild(moreBox(currentVerse));
    var known = familiarFor(current);
    if (known) panel.appendChild(familiarNote(known));
    var mine = myNoteBox(currentVerse);
    if (mine) panel.appendChild(mine);
    var passages = passageNotesBox(currentVerse);
    if (passages) panel.appendChild(passages);
    // On phones the sheet opens at 60% height: its footnotes and uncertain
    // decisions come first, ahead of the word list (hidden on wide screens,
    // where the full notes are a scroll away).
    var key = keyNotes();
    if (key) panel.appendChild(key);

    drawMap(panel);
    var wordsHead = el("div", "words-head");
    wordsHead.appendChild(el("h3", null, t("greek")));
    wordsHead.appendChild(scriptControl());
    panel.appendChild(wordsHead);
    // Interlinear: each Greek word (or Hebrew morpheme) over its gloss. Tapping one shows its
    // dictionary form, Strong's number and grammar, and lights up every
    // decision that names it. The Script setting shows the original
    // letters (0), a transliteration (1) or both (2); transliterated
    // Hebrew reads left to right.
    var greek = el("div", "interlinear");
    if (HEBREW && settings.script !== 1) greek.dir = "rtl";
    else if (RTL) greek.dir = "ltr";
    var info = el("div", "wordinfo");
    info.setAttribute("aria-live", "polite");
    info.hidden = true;
    function drawWord(word) {
      var w = el("button", "word iw");
      w.type = "button";
      w.dataset.id = word.id;
      if (settings.script !== 1) {
        var g = el("span", "iw-g", word.text + word.after.trim());
        g.lang = DATA.source;
        w.appendChild(g);
      }
      if (settings.script !== 0) w.appendChild(el("span", "iw-t", (word.translit + latinAfter(word)) || "\u00a0"));
      // MACULA Hebrew glosses join words with dots: "he.created".
      w.appendChild(el("span", "iw-e", HEBREW ? word.gloss.replace(/\./g, " ") : word.gloss));
      w.addEventListener("mouseenter", function () { light([word.id]); });
      w.addEventListener("mouseleave", function () { light([]); });
      w.addEventListener("focus", function () { light([word.id]); });
      w.addEventListener("blur", function () { light([]); });
      w.addEventListener("click", function () {
        info.textContent = "";
        var head = el("p", "wi-head");
        var lemma = el("span", "wi-lemma", word.lemma);
        lemma.lang = DATA.source;
        head.appendChild(lemma);
        var strong = word.strong ? (HEBREW ? " H" + word.strong.replace(/^0+/, "") : " G" + word.strong) : "";
        head.appendChild(el("span", "wi-label", t("lemma") + (strong ? " \u00b7 " + t("strong") + strong : "")));
        if (word.translit) head.appendChild(el("span", "wi-label", word.translit));
        var say = sayButton(word.lemma, HEBREW ? (word.lang === "A" ? "arc" : "hbo") : "grc");
        if (say) head.appendChild(say);
        info.appendChild(head);
        var key = (word.lang === "A" ? "A:" : "") + word.morph;
        var grammar = el("p", "wi-grammar");
        var explain = el("a", null, DATA.grammar[key][settings.lang]);
        explain.href = "/grammar/#" + grammarAnchor(word.morph, HEBREW && word.lang !== "A");
        grammar.appendChild(explain);
        info.appendChild(grammar);
        info.appendChild(el("p", "wi-gloss", "\u201c" + (HEBREW ? word.gloss.replace(/\./g, " ") : word.gloss) + "\u201d"));
        info.appendChild(drawUses(word));
        // Everything about this dictionary form (/word/), and the reader's
        // word list (web/site.js OWBStudy), which keeps it as looked up.
        var wordInfo = { g: HEBREW ? word.gloss.replace(/\./g, " ") : word.gloss,
                         l: HEBREW ? (word.lang === "A" ? "arc" : "hbo") : "grc" };
        var links = el("p", "wi-links");
        var more = el("a", "fn-pop-more", t("word_page") + " \u2192");
        more.href = DATA.word_url + "?w=" + encodeURIComponent(word.lemma);
        links.appendChild(more);
        if (window.OWBStudy) {
          window.OWBStudy.lookedUp(word.lemma, wordInfo);
          links.appendChild(saveWordButton(word.lemma, wordInfo));
        }
        info.appendChild(links);
        info.hidden = false;
        var ids = [];
        current.decisions.forEach(function (d) { if (d.tokens.includes(word.id)) ids = ids.concat(d.tokens); });
        highlight(ids.length ? ids : [word.id], null);
      });
      greek.appendChild(w);
    }
    var mine = new Set(current.source.tokens);
    current.refs.forEach(function (vid, i) {
      if (i > 0) greek.appendChild(el("sup", "iw-verse", verseOf(vid)));
      (DATA.words[vid] || []).filter(function (w) { return mine.has(w.id); }).forEach(drawWord);
    });
    panel.appendChild(el("p", "hint", t("word_hint") + (hasLinks(current) ? " " + t("align_hint") : "")));
    panel.appendChild(greek);
    panel.appendChild(info);

    panel.appendChild(el("h3", null, t("gloss")));
    var gloss = el("p", "gloss");
    splitVerses(current, current.literal_gloss).forEach(function (part, i) {
      if (i > 0) gloss.appendChild(el("sup", null, " " + part[0]));
      gloss.appendChild(document.createTextNode((i > 0 ? " " : "") + part[1]));
    });
    panel.appendChild(gloss);

    // The same sentence at each level, side by side; choosing one reads the
    // chapter at it.
    panel.appendChild(el("h3", null, t("levels")));
    var lang = textLang(current);
    var levels = el("div", "levels");
    if (lang !== settings.lang) levels.lang = lang;
    var diffOn = levelDiffOn();
    var changed = diffOn ? levelChanges(current, lang) : null;
    ["L", "B", "R"].forEach(function (code) {
      var on = code === settings.level;
      var b = el("button", "lvl-row" + (on ? " on" : ""));
      b.type = "button";
      b.setAttribute("aria-pressed", on ? "true" : "false");
      var name = el("span", "lvl-name", t(code));
      if (on) name.appendChild(el("span", "badge", t("reading")));
      b.appendChild(name);
      var text = el("span", "lvl-text");
      var at = 0;
      splitVerses(current, render(current.renderings[lang][code])).forEach(function (part, i) {
        if (i > 0) text.appendChild(el("sup", null, " " + part[0] + " "));
        if (!changed) { text.appendChild(document.createTextNode(part[1])); return; }
        // Each word that the other levels say differently, marked.
        part[1].split(/(\s+)/).forEach(function (bit) {
          if (!bit) return;
          if (/^\s+$/.test(bit)) { text.appendChild(document.createTextNode(bit)); return; }
          if (changed[code][at++]) text.appendChild(el("mark", "lvl-diff", bit));
          else text.appendChild(document.createTextNode(bit));
        });
      });
      b.appendChild(text);
      b.addEventListener("click", function () { if (!on) setSetting("level", code); });
      levels.appendChild(b);
    });
    var hintRow = el("p", "hint lvl-hint", t("levels_hint") + " ");
    var diff = el("button", "lvl-diff-toggle", t("lvl_diff"));
    diff.type = "button";
    diff.setAttribute("aria-pressed", diffOn ? "true" : "false");
    diff.addEventListener("click", function () {
      try { localStorage.setItem("owb.lvldiff", diffOn ? "0" : "1"); } catch (e) { /* this view only */ }
      levelDiffMemo = !diffOn;
      drawPanelKeep();
    });
    hintRow.appendChild(diff);
    panel.appendChild(hintRow);
    panel.appendChild(levels);
    drawWordCards(panel);

    var ds = decisionsFor(current);
    panel.appendChild(el("h3", null, t("meaning")));
    if (t("notes_language") && someEnglish(ds.meaning.concat(ds.rendering))) panel.appendChild(el("p", "empty", t("notes_language")));
    if (!ds.meaning.length) panel.appendChild(el("p", "empty", t("no_meaning")));
    ds.meaning.forEach(function (d) { panel.appendChild(drawCard(d, current)); });
    panel.appendChild(el("h3", null, t("rendering").replace("{level}", t(settings.level))));
    if (!ds.rendering.length) panel.appendChild(el("p", "empty", t("no_rendering")));
    ds.rendering.forEach(function (d) { panel.appendChild(drawCard(d, current)); });
    var xr = xrefSection(current);
    if (xr) panel.appendChild(xr);
    var hist = historySection(current);
    if (hist) panel.appendChild(hist);
    panel.appendChild(feedback(currentVerse || verseOf(current.refs[0])));
  }

  // Bookmarks, highlights, the reader's own notes and collections, kept in
  // this browser as owb.marks by verse ("JHN.3.16"), so they hold whatever
  // the settings or language. Each keeps the verse's words as shown when it
  // was marked, for the saved page (web/saved.js). {b: true, h: "yellow",
  // n: "note", t: ["Prayer"], text, lang, at}; a mark cleared is kept as
  // {at} so a signed-in reader's other devices clear it too (site.js syncs
  // owb.marks with the account). A note is private: only its reader sees it.
  var MARKS = "owb.marks";
  var HUES = ["yellow", "green", "blue", "pink"];
  function marks() {
    try { return JSON.parse(localStorage.getItem(MARKS) || "{}"); } catch (e) { return {}; }
  }
  // "16" -> "JHN.3.16"; "7:53" (another chapter's verse) -> "JHN.7.53".
  function verseId(v) {
    var p = String(v).split(":");
    return DATA.book + "." + (p.length > 1 ? p[0] + "." + p[1] : DATA.chapter + "." + v);
  }
  // A verse's words as shown, without its number or footnote letters
  // or echo tags.
  function verseWords(v) {
    var spans = document.querySelectorAll('#text .verse[data-v="' + v + '"]');
    return Array.prototype.map.call(spans, function (s) {
      var copy = s.cloneNode(true);
      copy.querySelectorAll("sup, .echo-tags").forEach(function (x) { x.remove(); });
      return copy.textContent.trim();
    }).join(" ");
  }
  function setMark(v, change) { setMarks([v], change); }
  // The same change to several verses (a highlight over a selection).
  function setMarks(vs, change) {
    var all = marks();
    vs.forEach(function (v) {
      var id = verseId(v), m = all[id] || {};
      for (var k in change) { if (change[k]) m[k] = change[k]; else delete m[k]; }
      if (m.b || m.h || m.n || (m.t && m.t.length)) {
        var span = verseEl(v);
        m.text = verseWords(v);
        m.lang = (span && span.lang) || settings.lang;
        m.at = Date.now();
        all[id] = m;
      } else {
        all[id] = { at: Date.now() };
      }
    });
    try { localStorage.setItem(MARKS, JSON.stringify(all)); } catch (e) { /* storage full or blocked */ }
    document.dispatchEvent(new Event("owb:marks"));
    var top = panelEl.scrollTop;
    drawText();
    drawPanel();
    panelEl.scrollTop = top;
  }

  // In the panel's actions: bookmark the verse.
  function bookmarkButton(v) {
    var m = marks()[verseId(v)] || {};
    var b = el("button", "mark-bookmark", t(m.b ? "bookmarked" : "bookmark"));
    b.type = "button";
    b.setAttribute("aria-pressed", m.b ? "true" : "false");
    b.addEventListener("click", function () {
      setMark(v, { b: !m.b });
      if (!m.b) toast(t("bookmarked"));
    });
    return b;
  }

  // Under "More": highlight the verse in a colour, add a note.
  function markRow(v) {
    var m = marks()[verseId(v)] || {};
    var row = el("div", "mark-row");
    var hues = el("div", "mark-hues");
    hues.setAttribute("role", "group");
    hues.setAttribute("aria-label", t("highlight"));
    HUES.forEach(function (hue) {
      var h = el("button", "mark-hue hl-" + hue);
      h.type = "button";
      h.setAttribute("aria-label", t("hl_" + hue));
      h.title = t("hl_" + hue);
      h.setAttribute("aria-pressed", m.h === hue ? "true" : "false");
      h.addEventListener("click", function () { setMark(v, { h: m.h === hue ? null : hue }); });
      hues.appendChild(h);
    });
    row.appendChild(hues);
    if (!m.n && myNoteEditing !== verseId(v)) {
      var add = el("button", "mark-note", t("my_note_add"));
      add.type = "button";
      add.addEventListener("click", function () { editMyNote(v, ""); });
      row.appendChild(add);
    }
    var all = el("a", "mark-all", t("saved_all"));
    all.href = DATA.saved;
    row.appendChild(all);
    var box = el("div");
    box.appendChild(row);
    box.appendChild(collectionsRow(v));
    return box;
  }

  // Under the mark row: the reader's collections ("Prayer", "Sunday's
  // sermon") the verse is in, the others to add it to, and a new one.
  function collectionsRow(v) {
    var S = window.OWBStudy;
    var m = marks()[verseId(v)] || {}, mine = m.t || [];
    var box = el("div", "collections");
    // site.js (deferred) defines OWBStudy after this script first draws a
    // verse opened from the address; the row comes with the next drawing.
    if (!S) return box;
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", t("collections"));
    box.appendChild(el("span", "my-note-label", t("collections")));
    var chips = el("p", "tag-chips");
    function put(name, on) {
      var list = S.withTag(mine, name, on);
      setMark(v, { t: list.length ? list : null });
      var field = document.getElementById("collection-new");
      if (field) field.focus();
    }
    mine.forEach(function (name) {
      var b = el("button", "tag-chip", name);
      b.type = "button";
      b.setAttribute("aria-pressed", "true");
      b.setAttribute("aria-label", t("collection_remove").replace("{name}", name));
      b.addEventListener("click", function () { put(name, false); });
      chips.appendChild(b);
    });
    S.collections().filter(function (name) { return !S.hasTag(m, name); }).forEach(function (name) {
      var b = el("button", "tag-chip", name);
      b.type = "button";
      b.setAttribute("aria-pressed", "false");
      b.setAttribute("aria-label", t("collection_put").replace("{name}", name));
      b.addEventListener("click", function () { put(name, true); });
      chips.appendChild(b);
    });
    box.appendChild(chips);
    var form = el("form", "collection-form");
    var field = el("input", "collection-new");
    field.id = "collection-new";
    field.maxLength = 40;
    field.placeholder = t("collection_new");
    field.setAttribute("aria-label", t("collection_new"));
    var add = el("button", "plan-undo", t("collection_add"));
    add.type = "submit";
    form.appendChild(field);
    form.appendChild(add);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var name = S.cleanTag(field.value);
      if (name) put(S.collections().filter(function (n) { return n.toLowerCase() === name.toLowerCase(); })[0] || name, true);
    });
    box.appendChild(form);
    return box;
  }

  // Notes on a passage of several verses (owb.notes, by "JHN.3.16-21"),
  // written from a selection's bar and shown in the panel of any verse of
  // the passage. Private, and synced, like a verse's note.
  var NOTES = "owb.notes";
  function passageNotes() {
    return window.OWBStudy ? window.OWBStudy.read(NOTES) : {};
  }
  // This chapter's passage notes that take in verse v ("16"), as [id, from, to].
  function passagesWith(v) {
    if (!/^\d+$/.test(String(v))) return [];
    var all = passageNotes(), prefix = DATA.book + "." + DATA.chapter + ".", out = [];
    Object.keys(all).forEach(function (id) {
      if (id.indexOf(prefix) !== 0 || !all[id].n) return;
      var r = id.slice(prefix.length).split("-");
      if (+v >= +r[0] && +v <= +r[1]) out.push([id, +r[0], +r[1]]);
    });
    return out.sort(function (a, b) { return a[1] - b[1] || a[2] - b[2]; });
  }
  var passageCache = null;
  function inPassageNote(v) {
    if (!passageCache) {
      passageCache = {};
      var all = passageNotes(), prefix = DATA.book + "." + DATA.chapter + ".";
      Object.keys(all).forEach(function (id) {
        if (id.indexOf(prefix) !== 0 || !all[id].n) return;
        var r = id.slice(prefix.length).split("-");
        for (var n = +r[0]; n <= +r[1]; n++) passageCache[n] = true;
      });
    }
    return !!passageCache[v];
  }
  document.addEventListener("owb:notes", function () { passageCache = null; });
  document.addEventListener("owb:synced", function () { passageCache = null; });
  function passageId(from, to) { return DATA.book + "." + DATA.chapter + "." + from + "-" + to; }
  function passageName(from, to) {
    var name = (DATA.books && DATA.books[DATA.book]) || DATA.title.replace(/[\d:\u2013\s]+$/, "");
    return name + " " + DATA.chapter + ":" + from + "\u2013" + to;
  }
  function setPassageNote(id, from, to, note) {
    var all = passageNotes(), was = all[id] || {};
    if (note) {
      var words = [];
      for (var n = from; n <= to; n++) words.push(verseWords(String(n)));
      all[id] = { n: note, text: words.join(" ").trim(), lang: settings.lang, at: Date.now() };
      if (was.t && was.t.length) all[id].t = was.t;
    } else {
      all[id] = { at: Date.now() };
    }
    window.OWBStudy.write(NOTES, all, "owb:notes");
    passageCache = null;
    var top = panelEl.scrollTop;
    drawText();
    drawPanel();
    panelEl.scrollTop = top;
  }
  var passageEditing = null, passageDraft = "";
  function passageNotesBox(v) {
    var list = passagesWith(v);
    // A new note, being written: shown whichever of its verses is open.
    if (passageEditing && list.every(function (x) { return x[0] !== passageEditing[0]; })) list.push(passageEditing);
    if (!list.length) return null;
    var all = passageNotes();
    var box = el("div", "passage-notes");
    list.forEach(function (x) {
      var id = x[0], from = x[1], to = x[2], note = (all[id] || {}).n || "";
      var item = el("div", "my-note passage-note");
      var editing = passageEditing && passageEditing[0] === id;
      if (!editing) {
        item.appendChild(el("p", "my-note-label", t("passage_note").replace("{ref}", passageName(from, to))));
        item.appendChild(el("p", "my-note-text", note));
        var edit = el("button", "plan-undo", t("my_note_edit"));
        edit.type = "button";
        edit.addEventListener("click", function () {
          passageEditing = x;
          passageDraft = note;
          var top = panelEl.scrollTop;
          drawPanel();
          panelEl.scrollTop = top;
          var f = document.getElementById("passage-note-text");
          if (f) f.focus();
        });
        item.appendChild(edit);
        box.appendChild(item);
        return;
      }
      var label = el("label", "my-note-label", t("passage_note").replace("{ref}", passageName(from, to)));
      label.htmlFor = "passage-note-text";
      item.appendChild(label);
      var field = el("textarea", "cite-text my-note-field");
      field.id = "passage-note-text";
      field.rows = 4;
      field.maxLength = 5000;
      field.value = passageDraft;
      field.addEventListener("input", function () { passageDraft = field.value; });
      item.appendChild(field);
      item.appendChild(el("p", "fine my-note-private", t("my_note_private")));
      var buttons = el("p", "my-note-buttons");
      function done(save, text) {
        passageEditing = null;
        passageDraft = "";
        if (save) setPassageNote(id, from, to, text);
        else { var top = panelEl.scrollTop; drawPanel(); panelEl.scrollTop = top; }
      }
      var saveBtn = el("button", "button", t("my_note_save"));
      saveBtn.type = "button";
      saveBtn.addEventListener("click", function () { done(true, field.value.trim()); });
      buttons.appendChild(saveBtn);
      var cancel = el("button", "plan-undo", t("my_note_cancel"));
      cancel.type = "button";
      cancel.addEventListener("click", function () { done(false); });
      buttons.appendChild(cancel);
      if (note) {
        var del = el("button", "plan-undo", t("my_note_delete"));
        del.type = "button";
        del.addEventListener("click", function () { done(true, ""); });
        buttons.appendChild(del);
      }
      item.appendChild(buttons);
      box.appendChild(item);
    });
    return box;
  }

  // The reader's own note on the verse, under the mark row: the note with
  // an edit button, or the box to write it in. The draft outlives a redraw
  // (a sync from another device), so nothing typed is lost.
  var myNoteEditing = null, myNoteDraft = "";
  function editMyNote(v, text) {
    myNoteEditing = verseId(v);
    myNoteDraft = text;
    var top = panelEl.scrollTop;
    drawPanel();
    panelEl.scrollTop = top;
    var field = document.getElementById("my-note-text");
    if (field) field.focus();
  }
  function myNoteBox(v) {
    var m = marks()[verseId(v)] || {};
    var box = el("div", "my-note");
    if (myNoteEditing !== verseId(v)) {
      if (!m.n) return null;
      box.appendChild(el("p", "my-note-label", t("my_note")));
      box.appendChild(el("p", "my-note-text", m.n));
      var edit = el("button", "plan-undo", t("my_note_edit"));
      edit.type = "button";
      edit.addEventListener("click", function () { editMyNote(v, m.n); });
      box.appendChild(edit);
      return box;
    }
    var label = el("label", "my-note-label", t("my_note"));
    label.htmlFor = "my-note-text";
    box.appendChild(label);
    var field = el("textarea", "cite-text my-note-field");
    field.id = "my-note-text";
    field.rows = 4;
    field.maxLength = 5000;
    field.value = myNoteDraft;
    field.addEventListener("input", function () { myNoteDraft = field.value; });
    box.appendChild(field);
    box.appendChild(el("p", "fine my-note-private", t("my_note_private")));
    var buttons = el("p", "my-note-buttons");
    function done(change) {
      myNoteEditing = null;
      myNoteDraft = "";
      if (change) setMark(v, change);
      else { var top = panelEl.scrollTop; drawPanel(); panelEl.scrollTop = top; }
    }
    var save = el("button", "button", t("my_note_save"));
    save.type = "button";
    save.addEventListener("click", function () { done({ n: field.value.trim() || null }); });
    buttons.appendChild(save);
    var cancel = el("button", "plan-undo", t("my_note_cancel"));
    cancel.type = "button";
    cancel.addEventListener("click", function () { done(null); });
    buttons.appendChild(cancel);
    if (m.n) {
      var del = el("button", "plan-undo", t("my_note_delete"));
      del.type = "button";
      del.addEventListener("click", function () { done({ n: null }); });
      buttons.appendChild(del);
    }
    box.appendChild(buttons);
    return box;
  }

  // Add a dictionary form to the reader's word list, or take it off.
  function saveWordButton(lemma, info) {
    var b = el("button", "mark-bookmark save-word");
    b.type = "button";
    function show() {
      var on = !!(window.OWBStudy.word(lemma) || {}).s;
      b.textContent = t(on ? "word_saved" : "word_save");
      b.setAttribute("aria-pressed", on ? "true" : "false");
    }
    b.addEventListener("click", function () {
      var on = !!(window.OWBStudy.word(lemma) || {}).s;
      window.OWBStudy.setWord(lemma, { s: !on }, info);
      show();
    });
    show();
    return b;
  }

  // By the panel's title: the previous and next verse (as k and j do).
  function stepButton(by, off) {
    var label = t(by < 0 ? "step_prev" : "step_next");
    var b = el("button", "panel-step", by < 0 ? "\u2039" : "\u203a");
    b.type = "button";
    b.dataset.step = by;
    b.setAttribute("aria-label", label);
    b.title = label + " (" + (by < 0 ? "k" : "j") + ")";
    b.disabled = off;
    b.addEventListener("click", function () { step(by, '[data-step="' + by + '"]'); });
    return b;
  }

  // A sentence worth stopping at: one with a footnote, an uncertain
  // decision or an echo of other scripture, in this language and level.
  function noted(r) {
    var ds = decisionsFor(r);
    return ds.meaning.concat(ds.rendering).some(function (d) {
      return d.footnote || d.uncertain || d.category === "allusion";
    });
  }
  function nextNoted() {
    for (var i = DATA.records.indexOf(current) + 1; i < DATA.records.length; i++)
      if (noted(DATA.records[i])) return DATA.records[i];
    return null;
  }

  // Under the title: how far the sentence has been reviewed, and the next
  // sentence with notes.
  function toolRow() {
    var row = el("div", "panel-tools");
    var statuses = t("review_status");
    var status = el("span", "review-status review-" + current.status, statuses[current.status] || statuses.ai_draft);
    status.title = t("review_hint");
    row.appendChild(status);
    var next = nextNoted();
    var b = el("button", "panel-next-notes", t("step_notes") + " \u203a");
    b.type = "button";
    b.disabled = !next;
    b.title = next ? t("step_notes_hint") : t("step_notes_none");
    b.addEventListener("click", function () {
      var r = nextNoted();
      if (r) goTo(r, null, ".panel-next-notes");
    });
    row.appendChild(b);
    return row;
  }

  // "1 Timothy 5:18" ("John 7:53" for another chapter's verse on this page).
  function verseName(verse) {
    var name = (DATA.books && DATA.books[DATA.book]) || DATA.title.replace(/[\d:\u2013\s]+$/, "");
    if (String(verse) === "0") return t("title_ref").replace("{ref}", name + " " + DATA.chapter);
    return name + " " + (/:/.test(verse) ? verse : DATA.chapter + ":" + verse);
  }
  function pageLink(verse) {
    return location.origin + location.pathname + settingsQuery() + (verse ? "#v" + verse : "");
  }

  // "Question this": a new GitHub issue, filled in with what a reviewer
  // needs to find the sentence and see it as the reader saw it.
  var ISSUES = "https://github.com/jdegreef/open-word-bible/issues/new";
  function settingsLine() {
    var parts = [t(settings.level) + " (" + settings.level + ")", settings.lang];
    Object.keys(PARAMS).forEach(function (name) {
      if (name !== "level" && settings[name] !== DEFAULTS[name]) parts.push(PARAMS[name] + "=" + settings[name]);
    });
    if (settings.units) parts.push("units=" + settings.units);
    return parts.join(" \u00b7 ");
  }
  function clip(s, n) { return s.length > n ? s.slice(0, n - 1) + "\u2026" : s; }
  function issueUrl(d) {
    var ref = verseName(currentVerse);
    var title = t("ask_title").replace("{ref}", ref) + (d ? " \u00b7 " + (t("category")[d.category] || d.category) : "");
    function make(n) {
      var lines = ["**Verse:** " + ref, "**Record:** `" + current.id + "` (" + current.status + ")"];
      if (d) lines.push("**Decision:** `" + d.id + "`: " + clip(render(d.choice), n));
      lines.push("**Reading:** " + settingsLine(), "**Page:** " + pageLink(currentVerse), "",
                 "### " + t("ask_what"), "", "", "### " + t("ask_why"), "", "");
      return ISSUES + "?labels=question&title=" + encodeURIComponent(title) + "&body=" + encodeURIComponent(lines.join("\n"));
    }
    var link = make(300);
    return link.length > 6000 ? make(60) : link;
  }
  function askLink(d) {
    var a = el("a", "ask-link", t("ask"));
    a.href = issueUrl(d);
    a.target = "_blank";
    a.rel = "noopener";
    a.setAttribute("aria-label", t(d ? "ask_decision_label" : "ask_label"));
    // Settings may have changed since the panel was drawn.
    a.addEventListener("click", function (e) { e.stopPropagation(); a.href = issueUrl(d); });
    return a;
  }

  // "Suggest or ask": a suggestion or question about the verse, sent to the
  // editors (POST /api/messages; backend/feedback/), who answer by email.
  // It needs an account, so the reply has somewhere to go; signed out, the
  // box offers sign-in and comes back to the verse.
  // It sits at the end of the reasoning, with "Question this" (a public
  // GitHub issue) under it as the other way to ask.
  var noteKind = "suggestion", noteDraft = "";
  function feedback(verse) {
    var box = el("section", "feedback");
    box.appendChild(el("h3", null, t("note")));
    box.appendChild(noteBox(verse));
    var p = el("p", "feedback-public");
    var ask = askLink(null);
    ask.textContent = t("ask_public");
    p.appendChild(ask);
    box.appendChild(p);
    return box;
  }
  function account() {
    try { return JSON.parse(localStorage.getItem("owb.account") || "null"); } catch (e) { return null; }
  }
  function noteBox(verse) {
    var box = el("div", "note-box");
    box.id = "note-box";
    var me = account();
    if (!me || !me.token) {
      var p = el("p", "note-sign-in", t("note_sign_in") + " ");
      var a = el("a", null, t("note_sign_in_link"));
      a.href = DATA.login + "?redirect=" + encodeURIComponent(location.pathname + "#v" + verse);
      p.appendChild(a);
      box.appendChild(p);
      return box;
    }
    var kinds = el("div", "seg seg-small");
    kinds.setAttribute("role", "group");
    kinds.setAttribute("aria-label", t("note_kind"));
    var field = el("textarea", "cite-text note-text");
    field.id = "note-text";
    field.rows = 3;
    field.maxLength = 2000;
    field.value = noteDraft;
    function setKind(k) {
      noteKind = k;
      kinds.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.kind === k ? "true" : "false"); });
      field.placeholder = t("note_placeholder_" + k);
      checks.hidden = k !== "check";
    }
    // "Check this sentence": for a reader who reads the original, three
    // questions to answer against it, sent with the note as one message
    // for editors (kind "check"). It never approves anything.
    var checks = el("div", "check-questions");
    checks.appendChild(el("p", "hint", t("check_intro")));
    var answers = {};
    var ANSWERS = ["yes", "no", "unsure"];
    var QUESTIONS = [["q1", t("check_q1").replace("{L}", t("L")), "Literal follows the original"],
                     ["q2", t("check_q2"), "Meaning decisions right"],
                     ["q3", t("check_q3").replace("{B}", t("B")), "Balanced reads naturally"]];
    QUESTIONS.forEach(function (q) {
      var row = el("div", "check-q");
      var id = "check-" + q[0];
      var label = el("span", "check-label", q[1]);
      label.id = id;
      row.appendChild(label);
      var seg = el("span", "seg seg-small");
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-labelledby", id);
      ANSWERS.forEach(function (a) {
        var b = el("button", null, t("check_" + a));
        b.type = "button";
        b.setAttribute("aria-pressed", "false");
        b.addEventListener("click", function () {
          answers[q[0]] = answers[q[0]] === a ? null : a;
          seg.querySelectorAll("button").forEach(function (x, i) {
            x.setAttribute("aria-pressed", answers[q[0]] === ANSWERS[i] ? "true" : "false");
          });
        });
        seg.appendChild(b);
      });
      row.appendChild(seg);
      checks.appendChild(row);
    });
    // What editors read: the answers in English, then the note.
    function messageText() {
      if (noteKind !== "check") return field.value;
      var lines = QUESTIONS.filter(function (q) { return answers[q[0]]; }).map(function (q) {
        return q[2] + ": " + { yes: "yes", no: "no", unsure: "not sure" }[answers[q[0]]];
      });
      return lines.concat(field.value.trim() ? ["", field.value.trim()] : []).join("\n");
    }
    ["suggestion", "question", "check"].forEach(function (k) {
      var b = el("button", null, t("note_" + k));
      b.type = "button";
      b.dataset.kind = k;
      b.addEventListener("click", function () { setKind(k); });
      kinds.appendChild(b);
    });
    var label = el("label", "cite-label", t("note_label").replace("{ref}", verseName(verse)));
    label.htmlFor = "note-text";
    field.addEventListener("input", function () { noteDraft = field.value; });
    var send = el("button", "copy-link note-send", t("note_send"));
    send.type = "button";
    var status = el("p", "note-status");
    status.setAttribute("role", "status");
    send.addEventListener("click", function () {
      if (!messageText().trim()) {
        status.textContent = t(noteKind === "check" ? "check_empty" : "note_empty");
        field.focus();
        return;
      }
      send.disabled = true;
      var api = document.querySelector('meta[name="owb-api"]').content;
      fetch(api + "/api/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + me.token },
        body: JSON.stringify({ kind: noteKind, verse: verseId(verse), lang: settings.lang, level: settings.level,
                               text: messageText() })
      }).then(function (r) {
        if (r.status === 401) {
          try { localStorage.removeItem("owb.account"); } catch (e) { /* none */ }
          status.textContent = t("note_sign_in");
        } else if (r.status === 429) {
          status.textContent = t("note_limited");
        } else if (!r.ok) {
          status.textContent = t("note_error");
        } else {
          noteDraft = field.value = "";
          answers = {};
          checks.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
          status.textContent = t("note_sent");
        }
      }, function () { status.textContent = t("note_error"); }).then(function () { send.disabled = false; });
    });
    box.appendChild(label);
    box.appendChild(kinds);
    box.appendChild(checks);
    box.appendChild(field);
    var row = el("div", "note-row");
    row.appendChild(send);
    row.appendChild(status);
    box.appendChild(row);
    setKind(noteKind);
    return box;
  }

  // Cite: the verse as a citation, as plain text and as Markdown, each
  // ready to copy; and the whole chapter as plain text.
  var citeOpen = false;
  function citeButton() {
    var b = el("button", "copy-link cite-toggle", t("cite"));
    b.type = "button";
    b.setAttribute("aria-expanded", citeOpen ? "true" : "false");
    b.setAttribute("aria-controls", "cite-box");
    b.addEventListener("click", function () {
      citeOpen = !citeOpen;
      b.setAttribute("aria-expanded", citeOpen ? "true" : "false");
      var box = document.getElementById("cite-box");
      if (box) box.hidden = !citeOpen;
    });
    return b;
  }

  // "More": the verse as an image, beside other Bibles (/compare/),
  // highlights and the reader's own note. Open or shut, it stays so from
  // verse to verse.
  var moreOpen = false;
  function moreButton() {
    var b = el("button", "copy-link more-toggle", t("more"));
    b.type = "button";
    b.setAttribute("aria-expanded", moreOpen ? "true" : "false");
    b.setAttribute("aria-controls", "more-box");
    b.addEventListener("click", function () {
      moreOpen = !moreOpen;
      b.setAttribute("aria-expanded", moreOpen ? "true" : "false");
      var box = document.getElementById("more-box");
      if (box) box.hidden = !moreOpen;
    });
    return b;
  }
  function moreBox(v) {
    var box = el("div", "more-box");
    box.id = "more-box";
    box.hidden = !moreOpen;
    var row = el("div", "more-links");
    row.appendChild(imageButton(v));
    var handout = el("button", "copy-link", t("handout"));
    handout.type = "button";
    handout.addEventListener("click", function () { openHandout(v); });
    row.appendChild(handout);
    var compare = el("a", "copy-link", t("compare"));
    compare.href = DATA.compare_url + "?v=" + verseId(v || verseOf(current.refs[0]));
    row.appendChild(compare);
    box.appendChild(row);
    box.appendChild(markRow(v));
    return box;
  }

  // ---- Memorize ----
  // The panel's Memorize box (web/memorize.js): the verse, or a range of
  // this chapter's verses, at a level the reader picks, with the wording
  // settings resolved, so what they learn does not change under them. In
  // it: practice (first letters, blanks, typing), the verse in phrases with
  // the original word each rests on, and a QR code for the phone. Adding it
  // keeps it in the reader's verses (owb.memory) to review; Take Root opens
  // it there, where the site names the app.
  var memoOpen = false, memoRange = null, memoLevel = null, memoTab = "practise";
  function memoVerses() {
    var v = currentVerse || verseOf(current.refs[0]);
    if (!/^\d+$/.test(v)) return [v, v];
    if (memoRange && memoRange[0] === v) return memoRange;
    return [v, v];
  }
  function memoId(range) {
    if (range[0] === range[1]) return verseId(range[0]);
    return DATA.book + "." + DATA.chapter + "." + range[0] + "-" + range[1];
  }
  function memoName(range) {
    return verseName(range[0]) + (range[0] === range[1] ? "" : "–" + range[1]);
  }
  // The verses' words at a level, built from the text's pieces so the
  // English (or other language) each original word became is known:
  // {text, lang, spans: [[start, end, ids, words]], status}.
  function memoText(range, level) {
    var text = "", spans = [], lang = null, status = null;
    function add(s, ids) {
      s = s.replace(/\s+/g, " ");
      if (!text || / $/.test(text)) s = s.replace(/^ /, "");
      var a = text.length;
      text += s;
      if (ids && s.trim()) spans.push([a, text.length, ids, s.trim()]);
    }
    var inRange = function (v) {
      if (range[0] === range[1]) return v === range[0];
      return /^\d+$/.test(v) && +v >= +range[0] && +v <= +range[1];
    };
    DATA.records.forEach(function (r) {
      if (!r.refs.some(function (vid) { return inRange(verseOf(vid)); })) return;
      var l = textLang(r);
      lang = lang || l;
      if (r.status === "ai_draft" || !status) status = r.status;
      if (!r.renderings[l] || !r.renderings[l][level]) return;
      versePieces(r, l, level).forEach(function (part) {
        if (!inRange(part[0])) return;
        add(" ");
        part[1].forEach(function (piece) {
          if (piece[0] === null) add(" ");
          else add(render(piece[0]), piece[1]);
        });
      });
    });
    return { text: text.trim(), lang: lang || settings.lang, spans: spans, status: status || "ai_draft" };
  }
  // Each phrase's anchor: the longest aligned word in it, and the original
  // words it came from, as [phrase, original, its words here].
  function memoAnchors(m) {
    var out = [], at = 0;
    MEM.core.phrases(m.text, m.lang).forEach(function (phrase, i) {
      var start = m.text.indexOf(phrase, at);
      if (start < 0) return;
      var end = start + phrase.length;
      at = end;
      var best = null;
      m.spans.forEach(function (sp) {
        if (sp[0] < start || sp[1] > end) return;
        var len = sp[3].replace(/[^\p{L}]/gu, "").length;
        if (len >= 3 && (!best || len > best[0])) best = [len, sp];
      });
      if (!best) return;
      var source = best[1][2].map(function (id) { return WORD[id] ? WORD[id].text : ""; }).join(" ").trim();
      if (source) out.push([i, source, best[1][3].replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "")]);
    });
    return out;
  }
  function memoWording() {
    var ws = document.getElementById("wording-summary");
    return ws ? ws.textContent : "";
  }
  function memoButton() {
    var range = memoVerses(), have = MEM.get(memoId(range));
    var b = el("button", "copy-link memo-toggle" + (have ? " on" : ""), have ? MUI.memorizing : MUI.memorize);
    b.type = "button";
    b.setAttribute("aria-expanded", memoOpen ? "true" : "false");
    b.setAttribute("aria-controls", "memo-box");
    b.addEventListener("click", function () {
      memoOpen = !memoOpen;
      b.setAttribute("aria-expanded", memoOpen ? "true" : "false");
      var box = document.getElementById("memo-box");
      if (box) box.hidden = !memoOpen;
    });
    return b;
  }
  function memoBox() {
    var box = el("div", "memo-box");
    box.id = "memo-box";
    box.hidden = !memoOpen;
    fillMemo(box);
    return box;
  }
  function fillMemo(box) {
    box.textContent = "";
    var range = memoVerses(), id = memoId(range), ref = memoName(range);
    var level = memoLevel || settings.level;
    var m = memoText(range, level), have = MEM.get(id);
    var head = el("div", "memo-head");
    head.appendChild(el("h3", null, MEM.fill(MUI.box_title, { ref: ref })));
    if (have) head.appendChild(el("span", "memo-pill memo-" + MEM.core.status(have), MEM.statusLine(have, MUI)));
    box.appendChild(head);

    // Which verses: from this one through a later one in the chapter.
    var row = el("div", "memo-row");
    if (/^\d+$/.test(range[0])) {
      var label = el("label", "memo-label", MUI.through);
      var pick = el("select", "memo-through");
      pick.id = "memo-through";
      label.htmlFor = pick.id;
      var later = verses().map(function (x) { return x.verse; }).filter(function (v, i, all) {
        return /^\d+$/.test(v) && all.indexOf(v) === i && +v >= +range[0] && +v <= +range[0] + 15;
      });
      later.forEach(function (v) {
        var o = el("option", null, v);
        o.value = v;
        if (v === range[1]) o.selected = true;
        pick.appendChild(o);
      });
      pick.addEventListener("change", function () {
        memoRange = [range[0], pick.value];
        fillMemo(box);
        var again = document.getElementById("memo-through");
        if (again) again.focus();
      });
      row.appendChild(label);
      row.appendChild(pick);
    }
    // The level to learn; the wording settings come from the reader's.
    var seg = el("div", "seg memo-level");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", MUI.level);
    ["L", "B", "R"].forEach(function (code) {
      var b = el("button", null, t(code));
      b.type = "button";
      b.setAttribute("aria-pressed", code === level ? "true" : "false");
      b.addEventListener("click", function () { memoLevel = code; fillMemo(box); });
      seg.appendChild(b);
    });
    row.appendChild(el("span", "memo-label", MUI.level));
    row.appendChild(seg);
    box.appendChild(row);

    var preview = el("p", "memo-preview", m.text);
    if (m.lang !== settings.lang) preview.lang = m.lang;
    box.appendChild(preview);
    var count = MEM.core.words(m.text, m.lang).filter(function (p) { return p.w; }).length;
    var facts = [MEM.fill(MUI.words_count, { n: count })];
    var wording = memoWording();
    if (wording) facts.push(wording);
    box.appendChild(el("p", "hint", facts.join(" · ")));
    if (m.status === "ai_draft") box.appendChild(el("p", "hint memo-draft", MUI.draft_note));

    var entry = { t: m.text, lang: m.lang, lv: level, w: wording, r: ref, q: MEM.settingsQuery(settings),
                  a: memoAnchors(m), st: m.status };
    var actions = el("div", "memo-actions");
    if (!have) {
      actions.appendChild(MEM.button("copy-link memo-add", MUI.add, function () { MEM.put(id, entry); drawPanelKeep(); }));
    } else {
      if (have.t !== m.text) {
        actions.appendChild(MEM.button("copy-link", MUI.update, function () { MEM.put(id, entry); drawPanelKeep(); }));
      }
      actions.appendChild(MEM.button("copy-link memo-remove", MUI.remove, function () { MEM.remove(id); drawPanelKeep(); }));
    }
    var root = MEM.takeRootUrl(id, have && have.t === m.text ? have : entry, ref, pageLink(range[0]));
    if (root) {
      var a = el("a", "copy-link memo-takeroot", MUI.take_root + " ↗");
      a.href = root;
      a.target = "_blank";
      a.rel = "noopener";
      actions.appendChild(a);
    }
    if (DATA.memorize_url) {
      var mine = el("a", "copy-link", MUI.my_verses);
      mine.href = DATA.memorize_url;
      actions.appendChild(mine);
    }
    box.appendChild(actions);

    var tabs = el("div", "seg memo-tabs");
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", MEM.fill(MUI.box_title, { ref: ref }));
    var body = el("div", "memo-body");
    function show(tab) {
      memoTab = tab;
      tabs.querySelectorAll("button").forEach(function (b) {
        b.setAttribute("aria-pressed", b.dataset.tab === tab ? "true" : "false");
      });
      body.textContent = "";
      if (tab === "practise") body.appendChild(MEM.practice(m.text, { ui: MUI, lang: m.lang }));
      else if (tab === "phrases") body.appendChild(MEM.phraseList(m.text, entry.a, { ui: MUI, lang: m.lang, source: DATA.source }));
      else body.appendChild(MEM.phone(MEM.addUrl(DATA.memorize_url, id, entry), { ui: MUI }));
    }
    [["practise", MUI.tab_practise], ["phrases", MUI.tab_phrases], ["phone", MUI.tab_phone]].forEach(function (x) {
      if (x[0] === "phone" && !DATA.memorize_url) return;
      var b = el("button", null, x[1]);
      b.type = "button";
      b.dataset.tab = x[0];
      b.addEventListener("click", function () { show(x[0]); });
      tabs.appendChild(b);
    });
    box.appendChild(tabs);
    box.appendChild(body);
    show(memoTab);
  }
  // Redraw the panel where it was, after the reader's verses change.
  function drawPanelKeep() {
    var top = panelEl.scrollTop;
    drawPanel();
    panelEl.scrollTop = top;
    markMemo();
  }
  // Verses in the reader's list get a mark by their number: a leaf once
  // known, a dot while learning.
  function markMemo() {
    if (!MEM) return;
    var list = MEM.all();
    document.querySelectorAll("#text .verse").forEach(function (span) {
      var v = span.dataset.v, e = null;
      Object.keys(list).some(function (id) {
        var p = MEM.core.parse(id), mine = list[id];
        if (!p || !mine.add || p.book !== DATA.book) return false;
        var c = /:/.test(v) ? +v.split(":")[0] : DATA.chapter, n = +(/:/.test(v) ? v.split(":")[1] : v);
        if (p.chapter === c && n >= p.from && n <= p.to) { e = mine; return true; }
        return false;
      });
      span.classList.remove("memo-new", "memo-learning", "memo-known");
      if (e) span.classList.add("memo-" + MEM.core.status(e));
    });
  }
  if (MEM) {
    document.addEventListener("owb:memory", markMemo);
  }

  // Recall view: hide a share of each verse's words, longest first; a
  // blank shows its word when tapped.
  var recallShare = 0.25;
  function hideWords(root) {
    root.querySelectorAll(".verse").forEach(function (span) {
      var walker = document.createTreeWalker(span, NodeFilter.SHOW_TEXT, {
        acceptNode: function (n) {
          return n.parentNode.closest("sup, button, .fn, rt") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        }
      });
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      var lang = span.lang || settings.lang, all = [], owner = [];
      nodes.forEach(function (n, k) {
        MEM.core.words(n.nodeValue, lang).forEach(function (p) { all.push(p); owner.push(k); });
      });
      var hide = MEM.core.hidden(all, recallShare);
      nodes.forEach(function (n, k) {
        var frag = document.createDocumentFragment();
        all.forEach(function (p, i) {
          if (owner[i] !== k) return;
          if (!p.w || !hide.has(i)) { frag.appendChild(document.createTextNode(p.s)); return; }
          var b = el("button", "memo-w memo-blank", " ");
          b.type = "button";
          b.style.minWidth = Math.min(8, Array.from(p.s).length) * 0.55 + "em";
          b.setAttribute("aria-label", MUI.show_word);
          b.addEventListener("click", function (e) {
            e.stopPropagation();
            b.replaceWith(el("span", "memo-shown", p.s));
          });
          frag.appendChild(b);
        });
        n.parentNode.replaceChild(frag, n);
      });
    });
  }

  function citation(ref, status, link) {
    var cites = t("review_cite");
    return t("cite_format").replace("{ref}", ref).replace("{level}", t(settings.level))
      .replace("{status}", cites[status] || cites.ai_draft).replace("{url}", link);
  }

  function citeBox(verse) {
    var box = el("div", "cite-box");
    box.id = "cite-box";
    box.hidden = !citeOpen;
    var ref = verseName(verse), link = pageLink(verse), words = verseText(verse);
    var source = ref + " (Open Word Bible, " + t(settings.level) + ")";
    [["cite_citation", citation(ref, current.status, link)],
     ["cite_plain", words + "\n\u2014 " + source],
     ["cite_markdown", "> " + words + "\n>\n> \u2014 [" + source + "](" + link + ")"]].forEach(function (item) {
      var head = el("div", "cite-head");
      var label = el("label", "cite-label", t(item[0]));
      label.htmlFor = "cite-" + item[0];
      head.appendChild(label);
      var copy = el("button", "copy-link", t("cite_copy"));
      copy.type = "button";
      copy.setAttribute("aria-label", t("cite_copy") + ": " + t(item[0]));
      head.appendChild(copy);
      var field = el("textarea", "cite-text");
      field.id = "cite-" + item[0];
      field.readOnly = true;
      field.value = item[1];
      field.rows = Math.min(6, Math.max(2, Math.ceil(item[1].length / 46) + item[1].split("\n").length - 1));
      field.addEventListener("focus", function () { field.select(); });
      copy.addEventListener("click", function () { copyText(item[1], copy, field, t("cite_copy")); });
      box.appendChild(head);
      box.appendChild(field);
    });
    var chapter = el("button", "copy-link cite-chapter", t("cite_chapter"));
    chapter.type = "button";
    chapter.addEventListener("click", function () { copyText(chapterText(), chapter, null, t("cite_chapter")); });
    box.appendChild(chapter);
    return box;
  }

  // The chapter as plain text at the reader's settings: headings if shown,
  // paragraphs, verse numbers; then the citation.
  function chapterText() {
    var starts = new Set(DATA.paragraphs), blocks = [], para = null, shown = null;
    DATA.records.forEach(function (r) {
      var heading = DATA.headings[r.id];
      var hlang = heading && settings.headings === 0 &&
        [settings.lang, textLang(r)].filter(function (l) { return heading[l]; })[0];
      if (hlang) { blocks.push(render(heading[hlang])); para = null; }
      if (!para || starts.has(r.id)) { para = []; blocks.push(para); }
      splitVerses(r, render(r.renderings[textLang(r)][settings.level])).forEach(function (part) {
        var words = part[1].trim();
        if (!words) return;
        para.push((part[0] !== shown ? part[0] + " " : "") + words);
        shown = part[0];
      });
    });
    var draft = DATA.records.some(function (r) { return r.status === "ai_draft"; });
    return blocks.map(function (b) { return typeof b === "string" ? b : b.join(" "); }).filter(Boolean).join("\n\n") +
      "\n\n" + citation(DATA.title, draft ? "ai_draft" : DATA.records[0].status, pageLink(null));
  }

  // Copy with the clipboard API, or else by selecting the text and the
  // browser's copy command; the button says how it went.
  function copyText(text, button, field, label) {
    function done(ok) {
      button.textContent = t(ok ? "cite_copied" : "copy_failed");
      button.classList.toggle("done", ok);
      toast(t(ok ? "cite_copied" : "copy_failed"));
      setTimeout(function () { button.textContent = label; button.classList.remove("done"); }, 1600);
    }
    function fallback() {
      var area = field;
      if (!area) {
        area = el("textarea", "cite-scratch");
        area.value = text;
        area.setAttribute("readonly", "");
        document.body.appendChild(area);
      }
      area.focus({ preventScroll: true });
      area.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      if (area !== field) { area.remove(); button.focus({ preventScroll: true }); }
      done(ok);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
    } else {
      fallback();
    }
  }

  // Footnotes, then uncertain decisions with their alternative: shown first
  // in the phone sheet (style.css hides them on wide screens).
  function keyNotes() {
    var ds = decisionsFor(current);
    var all = ds.meaning.concat(ds.rendering);
    var shown = all.filter(function (d) { return d.footnote; })
      .concat(all.filter(function (d) { return d.uncertain && !d.footnote; }));
    if (!shown.length) return null;
    var box = el("div", "key-notes");
    box.appendChild(el("h3", null, t("key_notes")));
    shown.forEach(function (d) {
      var item = el("div", "key-note" + (d.uncertain ? " unc" : ""));
      var head = el("p", "key-note-head");
      if (d.footnote) head.appendChild(el("span", "badge", t("footnote")));
      if (d.uncertain) head.appendChild(el("span", "badge unc", t("uncertain")));
      head.appendChild(el("span", "key-note-cat", t("category")[d.category] || d.category));
      item.appendChild(head);
      item.appendChild(linked("p", "key-note-text", noteText(d)));
      var more = el("button", "fn-pop-more", t("fn_reasoning") + " \u2193");
      more.type = "button";
      more.addEventListener("click", function () {
        var card = panelEl.querySelector('.card[data-decision="' + d.id + '"]');
        if (!card) return;
        card.focus({ preventScroll: true });
        card.scrollIntoView({ block: "start", behavior: scrollMotion() });
      });
      item.appendChild(more);
      box.appendChild(item);
    });
    return box;
  }

  // A link to this chapter opened at a verse (#v4). Phones offer the
  // system share sheet; elsewhere the link is copied.
  function linkButton(verse) {
    var b = el("button", "copy-link");
    b.type = "button";
    var share = narrow() && !!navigator.share;
    var label = el("span", null, t(share ? "share" : "copy_link"));
    b.appendChild(label);
    b.addEventListener("click", function () {
      var link = location.origin + location.pathname + settingsQuery() + "#v" + verse;
      var name = DATA.title.replace(/[\d:\u2013\s]+$/, "") + " " + DATA.chapter + ":" + verse;
      function done(ok) {
        label.textContent = t(ok ? "copied" : "copy_failed");
        b.classList.toggle("done", ok);
        toast(t(ok ? "copied" : "copy_failed"));
        setTimeout(function () { label.textContent = t("copy_link"); b.classList.remove("done"); }, 2000);
      }
      if (share) {
        navigator.share({ title: name + " \u00b7 Open Word Bible", url: link }).catch(function () { /* dismissed */ });
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(link).then(function () { done(true); }, function () { done(false); });
      } else {
        done(false);
      }
    });
    return b;
  }

  // An image of the verse to share: its text at the reader's settings, the
  // reference and level, in the site's fonts and the reader's colours; with
  // the reader's own note under it, if they ask (a note is private, so it
  // goes only when they choose it).
  var imageNote = false;
  function imageButton(verse) {
    var wrap = el("span", "image-share");
    var b = el("button", "copy-link", t("image"));
    b.type = "button";
    wrap.appendChild(b);
    var note = (marks()[verseId(verse)] || {}).n;
    if (note) {
      var label = el("label", "image-note");
      var box = el("input");
      box.type = "checkbox";
      box.checked = imageNote;
      box.addEventListener("change", function () { imageNote = box.checked; });
      label.appendChild(box);
      label.appendChild(document.createTextNode(" " + t("image_note")));
      wrap.appendChild(label);
    }
    b.addEventListener("click", function () {
      b.disabled = true;
      verseImage(verse, note && imageNote ? note : "").then(function (file) {
        b.disabled = false;
        if (narrow() && navigator.canShare && navigator.canShare({ files: [file] })) {
          navigator.share({ files: [file] }).catch(function () { /* dismissed */ });
          return;
        }
        var a = document.createElement("a");
        a.href = URL.createObjectURL(file);
        a.download = file.name;
        document.body.appendChild(a);
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
      }, function () { b.disabled = false; });
    });
    return wrap;
  }

  function verseText(verse) {
    var out = [];
    DATA.records.forEach(function (r) {
      splitVerses(r, render(r.renderings[textLang(r)][settings.level])).forEach(function (part) {
        if (part[0] === verse) out.push(part[1].trim());
      });
    });
    return out.join(" ");
  }

  function wrapLines(ctx, text, width) {
    var lines = [], line = "";
    text.split(/\s+/).forEach(function (word) {
      var test = line ? line + " " + word : word;
      if (ctx.measureText(test).width > width && line) { lines.push(line); line = word; }
      else line = test;
    });
    if (line) lines.push(line);
    return lines;
  }

  function verseImage(verse, note) {
    var size = 1200, pad = 100;
    var css = getComputedStyle(document.documentElement);
    function v(name, fallback) { return (css.getPropertyValue(name) || fallback).trim(); }
    var bg = v("--surface", "#fff"), text = v("--text", "#221c15"), accent = v("--accent", "#3f3d9a"), muted = v("--muted", "#6e6358");
    var serif = '"Gentium Book Plus", Georgia, serif', display = '"Fraunces", Georgia, serif', sans = '"Hanken Grotesk", system-ui, sans-serif';
    var name = (DATA.books && DATA.books[DATA.book]) || DATA.title.replace(/[\d:\u2013\s]+$/, "");
    var ref = name + " " + DATA.chapter + ":" + verse;
    var words = verseText(verse);
    return Promise.all([document.fonts.load("56px " + serif), document.fonts.load("600 48px " + display),
                        document.fonts.load("600 28px " + sans)]).then(function () {
      var canvas = document.createElement("canvas");
      canvas.width = canvas.height = size;
      var ctx = canvas.getContext("2d");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, size, size);
      ctx.fillStyle = accent;
      ctx.fillRect(pad, pad, 72, 8);
      // The reader's note, in italic under the verse: up to five lines.
      var noteLines = [], noteSize = 30;
      if (note) {
        ctx.font = "italic " + noteSize + "px " + sans;
        noteLines = wrapLines(ctx, note.replace(/\s+/g, " "), size - pad * 2 - 24);
        if (noteLines.length > 5) { noteLines = noteLines.slice(0, 5); noteLines[4] = noteLines[4].replace(/\s*\S*$/, "") + "\u2026"; }
      }
      var noteRoom = noteLines.length ? noteLines.length * noteSize * 1.4 + 40 : 0;
      // The largest text size that fits the space above the reference.
      var fontSize = 64, lines, room = size - pad * 2 - 230 - noteRoom;
      do {
        ctx.font = fontSize + "px " + serif;
        lines = wrapLines(ctx, "\u201c" + words + "\u201d", size - pad * 2);
        fontSize -= 2;
      } while (lines.length * fontSize * 1.45 > room && fontSize > 26);
      fontSize += 2;
      ctx.fillStyle = text;
      ctx.textBaseline = "top";
      var y = pad + 60 + (room - lines.length * fontSize * 1.45) / 2;
      lines.forEach(function (line) { ctx.fillText(line, pad, y); y += fontSize * 1.45; });
      if (noteLines.length) {
        y = size - pad - 150 - noteRoom + 30;
        ctx.fillStyle = accent;
        ctx.fillRect(pad, y, 4, noteLines.length * noteSize * 1.4);
        ctx.fillStyle = muted;
        ctx.font = "italic " + noteSize + "px " + sans;
        noteLines.forEach(function (line) { ctx.fillText(line, pad + 24, y); y += noteSize * 1.4; });
      }
      ctx.fillStyle = accent;
      ctx.font = "600 48px " + display;
      ctx.fillText(ref, pad, size - pad - 110);
      ctx.fillStyle = muted;
      ctx.font = "600 28px " + sans;
      ctx.fillText("Open Word Bible \u00b7 " + t(settings.level) + " \u00b7 openwordbible.org", pad, size - pad - 40);
      return new Promise(function (resolve, reject) {
        canvas.toBlob(function (blob) {
          if (!blob) return reject(new Error("no image"));
          var file = ref.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + ".png";
          resolve(new File([blob], file, { type: "image/png" }));
        }, "image/png");
      });
    });
  }

  // A handout for teaching: some verses of the chapter at the reader's
  // settings, with their footnotes and, if asked, the reasoning behind each
  // sentence (the decisions in this language and level) and room for notes,
  // laid out for paper (style.css .handout). Printing is the browser's, so
  // "Save as PDF" makes a file of it.
  function numbered() {
    return verses().map(function (x) { return x.verse; }).filter(function (v, i, all) {
      return /^\d+$/.test(v) && all.indexOf(v) === i;
    });
  }
  function openHandout(from) {
    var nums = numbered();
    if (!nums.length) return;
    var dialog = document.getElementById("handout-dialog");
    if (dialog) dialog.remove();
    dialog = el("dialog", "handout-dialog");
    dialog.id = "handout-dialog";
    dialog.setAttribute("aria-labelledby", "handout-h");
    var form = el("form", "account-form");
    form.method = "dialog";
    var h = el("h2", null, t("handout_title"));
    h.id = "handout-h";
    form.appendChild(h);
    form.appendChild(el("p", "fine", t("handout_dek")));
    function picker(name, value) {
      var label = el("label", "handout-pick", t("handout_" + name) + " ");
      var sel = el("select");
      sel.name = name;
      nums.forEach(function (n) {
        var o = el("option", null, n);
        o.value = n;
        o.selected = n === value;
        sel.appendChild(o);
      });
      label.appendChild(sel);
      form.appendChild(label);
      return sel;
    }
    var start = /^\d+$/.test(String(from)) ? String(from) : nums[0];
    var fromSel = picker("from", start), toSel = picker("to", nums[nums.length - 1]);
    var titleLabel = el("label", null, t("handout_heading"));
    var title = el("input");
    title.name = "title";
    title.maxLength = 120;
    title.placeholder = DATA.title;
    titleLabel.appendChild(title);
    form.appendChild(titleLabel);
    function check(name, on) {
      var label = el("label", "handout-check");
      var box = el("input");
      box.type = "checkbox";
      box.name = name;
      box.checked = on;
      label.appendChild(box);
      label.appendChild(document.createTextNode(" " + t("handout_" + name)));
      form.appendChild(label);
      return box;
    }
    var withNotes = check("footnotes", true), withWhy = check("reasoning", true), withLines = check("lines", false);
    var buttons = el("p", "actions");
    var go = el("button", "button", t("handout_print"));
    go.type = "submit";
    go.value = "print";
    var cancel = el("button", "button ghost", t("my_note_cancel"));
    cancel.type = "submit";
    cancel.value = "cancel";
    buttons.appendChild(go);
    buttons.appendChild(cancel);
    form.appendChild(buttons);
    dialog.appendChild(form);
    document.body.appendChild(dialog);
    dialog.addEventListener("close", function () {
      if (dialog.returnValue !== "print") return;
      var a = +fromSel.value, b = +toSel.value;
      if (b < a) { var x = a; a = b; b = x; }
      printHandout(a, b, title.value.trim(), withNotes.checked, withWhy.checked, withLines.checked);
    });
    dialog.showModal();
  }

  function printHandout(from, to, heading, withNotes, withWhy, withLines) {
    var old = document.getElementById("handout");
    if (old) old.remove();
    var box = el("section", "handout print-only");
    box.id = "handout";
    var name = (DATA.books && DATA.books[DATA.book]) || DATA.title.replace(/[\d:\u2013\s]+$/, "");
    var ref = name + " " + DATA.chapter + ":" + from + (to !== from ? "\u2013" + to : "");
    box.appendChild(el("h1", null, heading || ref));
    var head = document.getElementById("print-head");
    box.appendChild(el("p", "handout-meta", (heading ? ref + " \u00b7 " : "") + (head ? head.textContent : "") ));
    var inRange = function (v) { return /^\d+$/.test(v) && +v >= from && +v <= to; };
    var records = DATA.records.filter(function (r) {
      return splitVerses(r, r.renderings[textLang(r)][settings.level]).some(function (part) { return inRange(part[0]); });
    });
    var text = el("div", "handout-text");
    var foot = [], why = [];
    records.forEach(function (r) {
      var lang = textLang(r);
      var p = el("p");
      if (lang !== settings.lang) p.lang = lang;
      splitVerses(r, render(r.renderings[lang][settings.level])).forEach(function (part) {
        if (!inRange(part[0]) || !part[1].trim()) return;
        p.appendChild(el("sup", null, part[0]));
        p.appendChild(document.createTextNode(" " + part[1].trim() + " "));
      });
      var ds = decisionsFor(r), all = ds.meaning.concat(ds.rendering);
      all.filter(function (d) { return d.footnote; }).forEach(function (d) {
        var mark = letter(foot.length);
        p.appendChild(el("sup", "handout-fn", mark));
        foot.push([mark, verseRange(r), noteText(d)]);
      });
      if (all.length) why.push([verseRange(r), all]);
      text.appendChild(p);
    });
    box.appendChild(text);
    if (withNotes && foot.length) {
      var notes = el("section", "handout-notes");
      notes.appendChild(el("h2", null, t("notes_foot")));
      var ol = el("ol");
      foot.forEach(function (f) {
        var li = el("li");
        li.appendChild(el("b", null, f[0] + " "));
        li.appendChild(document.createTextNode(f[1] + ": " + f[2]));
        ol.appendChild(li);
      });
      notes.appendChild(ol);
      box.appendChild(notes);
    }
    if (withWhy && why.length) {
      var reasons = el("section", "handout-why");
      reasons.appendChild(el("h2", null, t("handout_why")));
      if (t("notes_language") && why.some(function (w) { return someEnglish(w[1]); })) reasons.appendChild(el("p", "fine", t("notes_language")));
      why.forEach(function (w) {
        reasons.appendChild(el("h3", null, name + " " + DATA.chapter + ":" + w[0]));
        w[1].forEach(function (d) {
          var item = el("div", "handout-decision");
          item.appendChild(el("p", "handout-choice", (t("category")[d.category] || d.category) + ": " + render(d.choice) +
            (d.uncertain ? " (" + t("uncertain") + ")" : "")));
          item.appendChild(el("p", null, linked("p", null, d.reason, null).textContent));
          reasons.appendChild(item);
        });
      });
      box.appendChild(reasons);
    }
    if (withLines) {
      var lines = el("section", "handout-lines");
      lines.appendChild(el("h2", null, t("handout_notes_space")));
      for (var i = 0; i < 12; i++) lines.appendChild(el("div", "handout-line"));
      box.appendChild(lines);
    }
    box.appendChild(el("p", "handout-meta", t("handout_licence")));
    document.body.appendChild(box);
    document.body.classList.add("printing-handout");
    function done() {
      document.body.classList.remove("printing-handout");
      box.remove();
      window.removeEventListener("afterprint", done);
    }
    window.addEventListener("afterprint", done);
    window.print();
  }

  // A word's punctuation on the Latin line: maqaf joins Hebrew words with
  // a hyphen; the codex's other marks are left out.
  function latinAfter(word) {
    if (!HEBREW) return word.after.trim();
    return word.after.indexOf("\u05be") >= 0 ? "-" : "";
  }

  // The word panel's switch between original letters, transliteration
  // and both (settings.script), kept with the other reader settings.
  function scriptControl() {
    var seg = el("span", "seg seg-small");
    seg.setAttribute("data-setting", "script");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", t("script_label"));
    t("script_options").forEach(function (label, v) {
      var b = el("button", null, label);
      b.type = "button";
      b.setAttribute("data-value", String(v));
      b.setAttribute("aria-pressed", settings.script === v ? "true" : "false");
      b.addEventListener("click", function () { setSetting("script", v); });
      seg.appendChild(b);
    });
    return seg;
  }

  // On narrow screens the panel is a bottom sheet over the text (see .panel
  // in style.css), so opening it never moves the reader's place. The CSS
  // owns the breakpoint: the sheet is the panel when it is position: fixed.
  function narrow() { return getComputedStyle(panelEl).position === "fixed"; }
  // Smooth scrolling, unless the reader asked for less motion (the device
  // setting, or Motion in the gear menu: data-motion on <html>).
  function scrollMotion() {
    var reduce = document.documentElement.getAttribute("data-motion") === "reduce" ||
      (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
    return reduce ? "auto" : "smooth";
  }
  function verseEl(v) { return document.querySelector('.verse[data-v="' + v + '"]'); }
  // A verse in the address: #v4, or plainly #4 (#v7:53 for a verse
  // of another chapter that a sentence runs into). #at-4 (from "Continue
  // reading") only scrolls to it; see resumeAt below.
  var VERSE_ID = "(\\d+(?::\\d+)?)";
  function hashVerse() { var m = new RegExp("^#v?" + VERSE_ID + "$").exec(location.hash); return m && m[1]; }
  function recordFor(verse) {
    return DATA.records.find(function (r) {
      return r.refs.some(function (vid) { return verseOf(vid) === verse; });
    });
  }

  function sheet(open) {
    panelEl.classList.toggle("open", open);
    document.body.classList.toggle("sheet-open", open);
    if (!open) expand(false);
  }

  function expand(full) {
    panelEl.classList.toggle("full", full);
    var handle = panelEl.querySelector(".sheet-handle");
    if (handle) handle.setAttribute("aria-expanded", full ? "true" : "false");
  }

  function select(record, verse, decision) {
    if (plain()) return;
    current = record;
    verse = verse || verseOf(record.refs[0]);
    currentVerse = verse;
    try { history.replaceState(null, "", "#v" + verse); } catch (e) { /* ignore */ }
    drawText();
    drawPanel();
    panelEl.scrollTop = 0;
    sheet(true);
    var card = decision && panelEl.querySelector('.card[data-decision="' + decision + '"]');
    if (card) {
      card.focus({ preventScroll: true });
      card.scrollIntoView({ block: "nearest" });
      if (!narrow()) return;
    }
    if (narrow()) {
      var v = verseEl(verse);
      if (v) v.scrollIntoView({ behavior: scrollMotion(), block: "start" });
      // The sheet covers the text below the verse, so take focus into it.
      if (!card) panelEl.focus({ preventScroll: true });
    }
  }

  function deselect() {
    if (!current) return;
    var verse = currentVerse;
    current = currentVerse = null;
    try {
      history.replaceState(null, "", location.pathname + location.search);
      history.scrollRestoration = "auto";
    } catch (e) { /* ignore */ }
    sheet(false);
    drawText();
    drawPanel();
    var v = verse && verseEl(verse);
    if (v) v.focus({ preventScroll: true });
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && popover) { closeNote(true); return; }
    // Left and right arrows turn to the previous and next passage (right
    // and left on a right-to-left page), unless the reader is typing or a
    // control wants the arrows.
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      if (!typing(e.target)) {
        var back = e.key === (RTL ? "ArrowRight" : "ArrowLeft");
        var turn = document.querySelector('[data-turn="' + (back ? "prev" : "next") + '"]');
        if (turn) { e.preventDefault(); location.href = turn.href; return; }
      }
    }
    // An Escape that closes a header menu (site.js: the colour menu, a
    // dropdown or the narrow-screen menu) leaves the panel open.
    var menuOpen = !!document.querySelector('header.site [aria-expanded="true"]');
    if (e.key === "Escape" && !menuOpen) { deselect(); return; }
    // j and k step to the next and previous verse.
    if ((e.key === "j" || e.key === "k") && !e.altKey && !e.ctrlKey && !e.metaKey && !typing(e.target)) {
      e.preventDefault();
      step(e.key === "j" ? 1 : -1);
    }
  });

  // "?" lists the keyboard shortcuts in a small dialog; Esc or the close
  // button shuts it and focus goes back where it was.
  var keysDialog = null, keysReturn = null;
  function showKeys() {
    if (!keysDialog) {
      keysDialog = el("dialog", "keys-dialog");
      keysDialog.id = "keys-dialog";
      keysDialog.setAttribute("aria-labelledby", "keys-title");
      var head = el("div", "keys-head");
      var h = el("h2", null, t("keys_title"));
      h.id = "keys-title";
      head.appendChild(h);
      var x = el("button", "keys-close", "\u00d7");
      x.type = "button";
      x.setAttribute("aria-label", t("close"));
      x.addEventListener("click", hideKeys);
      head.appendChild(x);
      keysDialog.appendChild(head);
      var dl = el("dl", "keys-list");
      t("keys_list").forEach(function (k) {
        var dt = el("dt");
        k[0].split(" ").forEach(function (key) { dt.appendChild(el("kbd", null, key)); });
        dl.appendChild(dt);
        dl.appendChild(el("dd", null, k[1]));
      });
      keysDialog.appendChild(dl);
      keysDialog.addEventListener("click", function (e) { if (e.target === keysDialog) hideKeys(); });
      keysDialog.addEventListener("cancel", function (e) { e.preventDefault(); hideKeys(); });
      document.body.appendChild(keysDialog);
    }
    if (keysDialog.open) return;
    keysReturn = document.activeElement;
    if (keysDialog.showModal) keysDialog.showModal(); else keysDialog.setAttribute("open", "");
    keysDialog.querySelector(".keys-close").focus();
  }
  function hideKeys() {
    if (!keysDialog || !keysDialog.open) return;
    if (keysDialog.close) keysDialog.close(); else keysDialog.removeAttribute("open");
    if (keysReturn && keysReturn.focus && document.contains(keysReturn)) keysReturn.focus({ preventScroll: true });
    keysReturn = null;
  }
  // Ahead of the reader's other keys: while the list is open, Esc closes
  // only it and the other shortcuts wait.
  window.addEventListener("keydown", function (e) {
    if (keysDialog && keysDialog.open) {
      if (e.key === "Escape") { e.preventDefault(); hideKeys(); }
      if (e.key !== "Tab") e.stopPropagation();
      return;
    }
    if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(e.target)) {
      e.preventDefault();
      e.stopPropagation();
      showKeys();
    }
  }, true);

  function typing(target) {
    var tag = (target.tagName || "").toLowerCase();
    return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
  }

  // Every verse on the page in order, with the record it is in. A verse
  // shared by two sentences appears once for each, so j visits both.
  function verses() {
    var out = [];
    DATA.records.forEach(function (r) {
      splitVerses(r, r.renderings[textLang(r)][settings.level]).forEach(function (part) {
        out.push({ record: r, verse: part[0] });
      });
    });
    return out;
  }

  // Where the chosen verse is in verses(), or -1.
  function verseIndex() {
    var i = -1;
    verses().forEach(function (v, n) { if (current && v.record === current && v.verse === currentVerse) i = n; });
    return i;
  }

  // refocus: a selector for the panel control that moved the reader (the
  // panel is drawn again, so focus returns to its new copy).
  function step(by, refocus) {
    var all = verses();
    var i = verseIndex();
    var next = all[i < 0 ? (by > 0 ? 0 : all.length - 1) : Math.min(all.length - 1, Math.max(0, i + by))];
    if (!next || (next.record === current && next.verse === currentVerse)) return;
    goTo(next.record, next.verse, refocus);
  }

  function goTo(record, verse, refocus) {
    select(record, verse);
    var v = verseEl(currentVerse);
    if (v && !narrow()) {
      if (!refocus) v.focus({ preventScroll: true });
      v.scrollIntoView({ block: "nearest", behavior: scrollMotion() });
    }
    if (refocus) {
      var b = panelEl.querySelector(refocus);
      (b && !b.disabled ? b : panelEl).focus({ preventScroll: true });
    }
  }

  // A link on the page that changes the verse in the address opens it.
  window.addEventListener("hashchange", function () {
    var verse = hashVerse();
    var r = verse && recordFor(verse);
    if (r && verse !== currentVerse) { select(r, verse); reveal(verse); }
  });

  // Bring a verse opened from the address into view. (On phones select
  // already puts it at the top, above the sheet.)
  function reveal(verse, instant) {
    var v = !narrow() && verseEl(verse);
    if (v) v.scrollIntoView({ block: "center", behavior: instant ? "auto" : scrollMotion() });
  }

  // Swipe the sheet down to close it, when it is scrolled to its top. The
  // slide transition is off while dragging so the sheet follows the finger.
  var startY = null;
  panelEl.addEventListener("touchstart", function (e) {
    startY = narrow() && panelEl.scrollTop <= 0 ? e.touches[0].clientY : null;
    if (startY !== null) panelEl.style.transition = "none";
  }, { passive: true });
  panelEl.addEventListener("touchmove", function (e) {
    if (startY === null) return;
    var dy = e.touches[0].clientY - startY;
    panelEl.style.transform = dy > 0 ? "translateY(" + dy + "px)" : "";
  }, { passive: true });
  function endDrag(e) {
    if (startY === null) return;
    var dy = e.type === "touchend" ? e.changedTouches[0].clientY - startY : 0;
    panelEl.style.transform = panelEl.style.transition = "";
    startY = null;
    var full = panelEl.classList.contains("full");
    if (dy < -60 && !full) expand(true);
    else if (dy > 80) { if (full) expand(false); else deselect(); }
  }
  panelEl.addEventListener("touchend", endDrag);
  panelEl.addEventListener("touchcancel", endDrag);

  // Swipe the sheet sideways for the next (left) or previous (right) verse;
  // on a right-to-left page, the other way round.
  // The direction is settled by the first few pixels: a mostly vertical
  // drag is left to scrolling and to the handle drag above. The sheet
  // follows the finger a little, unless the reader asked for less motion.
  var swipe = null;
  panelEl.addEventListener("touchstart", function (e) {
    var on = e.target.closest && e.target.closest("textarea, input, select, .cite-box");
    swipe = narrow() && current && e.touches.length === 1 && !on
      ? { x: e.touches[0].clientX, y: e.touches[0].clientY, axis: null } : null;
  }, { passive: true });
  panelEl.addEventListener("touchmove", function (e) {
    if (!swipe) return;
    var dx = e.touches[0].clientX - swipe.x, dy = e.touches[0].clientY - swipe.y;
    if (!swipe.axis && (Math.abs(dx) > 10 || Math.abs(dy) > 10)) {
      swipe.axis = Math.abs(dx) > Math.abs(dy) * 1.5 ? "x" : "y";
      if (swipe.axis === "x") {
        startY = null;
        panelEl.style.transform = "";
        panelEl.style.transition = "none";
      }
    }
    if (swipe.axis === "x" && scrollMotion() === "smooth") panelEl.style.transform = "translateX(" + dx / 4 + "px)";
  }, { passive: true });
  function endSwipe(e) {
    var s = swipe;
    swipe = null;
    if (!s || s.axis !== "x") return;
    panelEl.style.transform = panelEl.style.transition = "";
    var dx = e.type === "touchend" ? e.changedTouches[0].clientX - s.x : 0;
    if (Math.abs(dx) > 60) step((dx < 0 ? 1 : -1) * (RTL ? -1 : 1));
  }
  panelEl.addEventListener("touchend", endSwipe);
  panelEl.addEventListener("touchcancel", endSwipe);

  function setSetting(name, value) {
    var values = {};
    values[name] = value;
    setSettings(values);
  }

  function setSettings(values) {
    var top = panelEl.scrollTop;
    for (var k in values) settings[k] = values[k];
    dropSettingsParams();
    save();
    drawControls();
    if (plain() && current) { deselect(); return; }
    drawText();
    drawPanel();
    panelEl.scrollTop = top;
  }

  // Copying from the passage adds where it comes from: "John 2:4 (Open
  // Word Bible, Balanced)". Verse numbers and footnote letters are left out,
  // paragraphs and headings keep their own lines.
  var textBox = document.getElementById("text");

  function selectedRange() {
    var sel = window.getSelection();
    if (!sel.rangeCount || sel.isCollapsed) return null;
    var range = sel.getRangeAt(0);
    return textBox.contains(range.commonAncestorContainer) ? range : null;
  }

  function quote(range) {
    var div = document.createElement("div");
    div.appendChild(range.cloneContents());
    div.querySelectorAll("sup, button").forEach(function (n) { n.remove(); });
    var blocks = div.querySelectorAll("p, h2");
    var parts = blocks.length ? Array.prototype.map.call(blocks, function (b) { return b.textContent; }) : [div.textContent];
    var text = parts.map(function (x) { return x.replace(/\s+/g, " ").trim(); }).filter(Boolean).join("\n\n");
    var verses = Array.prototype.filter.call(textBox.querySelectorAll(".verse"), function (v) {
      return range.intersectsNode(v);
    }).map(function (v) { return Number(v.dataset.v); });
    if (!text || !verses.length) return null;
    var a = Math.min.apply(null, verses), b = Math.max.apply(null, verses);
    var name = (DATA.books && DATA.books[DATA.book]) || DATA.title.replace(/[\d:\u2013\s]+$/, "");
    return text + "\n\u2014 " + name + " " + DATA.chapter + ":" + (a === b ? a : a + "\u2013" + b) +
      " (Open Word Bible, " + t(settings.level) + ")";
  }

  document.addEventListener("copy", function (e) {
    var range = selectedRange();
    var text = range && quote(range);
    if (!text || !e.clipboardData) return;
    e.clipboardData.setData("text/plain", text);
    e.preventDefault();
  });

  // Selected text gets a bar of what can be done with it, after Ochorus's:
  // copy it with its reference, highlight its verses, see why it reads as it
  // does, or suggest a change to it. The last two open the panel, so they
  // are offered in Study view only. On touch screens the bar sits below the
  // selection, clear of the system menu.
  var selBar = el("div", "sel-bar");
  selBar.setAttribute("role", "toolbar");
  selBar.setAttribute("aria-label", t("sel_actions"));
  selBar.hidden = true;
  document.body.appendChild(selBar);
  // Pressing a button must not clear the selection it acts on.
  selBar.addEventListener("mousedown", function (e) { e.preventDefault(); });

  // The verses the selection touches, in page order: [{v, record}, ...].
  function selectedVerses(range) {
    var seen = {};
    return Array.prototype.filter.call(textBox.querySelectorAll(".verse"), function (s) {
      if (!range.intersectsNode(s) || seen[s.dataset.v]) return false;
      return (seen[s.dataset.v] = true);
    }).map(function (s) {
      return { v: s.dataset.v, record: DATA.records.filter(function (r) { return r.id === s.dataset.record; })[0] };
    });
  }
  // The original words behind the selected words, where they are aligned.
  function selectedTokens(range) {
    var ids = [];
    textBox.querySelectorAll(".aw").forEach(function (a) {
      if (range.intersectsNode(a)) ids = ids.concat(a.dataset.tokens.split(" "));
    });
    return ids;
  }
  function hideBar() { selBar.hidden = true; }

  function barButton(cls, label, onClick) {
    var b = el("button", "sel-btn " + cls, label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }
  var copyBtn = barButton("sel-copy", t("copy_quote"), function () {
    var range = selectedRange();
    var text = range && quote(range);
    if (!text || !navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(function () {
      copyBtn.textContent = t("copied_quote");
      setTimeout(function () { hideBar(); copyBtn.textContent = t("copy_quote"); }, 1200);
    }, function () { copyBtn.textContent = t("copy_failed"); });
  });
  var hueBox = el("span", "sel-hues");
  hueBox.setAttribute("role", "group");
  hueBox.setAttribute("aria-label", t("highlight"));
  HUES.forEach(function (hue) {
    var h = barButton("mark-hue hl-" + hue, null, function () {
      var range = selectedRange();
      if (!range) return;
      var vs = selectedVerses(range).map(function (x) { return x.v; });
      // A colour every selected verse already has comes off again.
      var all = marks();
      var off = vs.every(function (v) { return (all[verseId(v)] || {}).h === hue; });
      setMarks(vs, { h: off ? null : hue });
      window.getSelection().removeAllRanges();
      hideBar();
    });
    h.setAttribute("aria-label", t("hl_" + hue));
    h.title = t("hl_" + hue);
    hueBox.appendChild(h);
  });
  // Open the first selected verse's sentence in the panel; with "suggest",
  // with the suggestion box open and the selected words quoted in it.
  function openSelected(suggest) {
    var range = selectedRange();
    var first = range && selectedVerses(range)[0];
    if (!first || !first.record) return;
    var ids = selectedTokens(range);
    if (suggest) {
      noteKind = "suggestion";
      if (!noteDraft.trim()) noteDraft = "“" + clip(quote(range).split("\n— ")[0], 300) + "” — ";
    }
    window.getSelection().removeAllRanges();
    hideBar();
    select(first.record, first.v);
    if (ids.length) light(ids);
    var field = suggest && document.getElementById("note-text");
    if (field) { field.focus(); field.setSelectionRange(field.value.length, field.value.length); }
  }
  var whyBtn = barButton("sel-why", t("sel_why"), function () { openSelected(false); });
  var suggestBtn = barButton("sel-suggest", t("note"), function () { openSelected(true); });
  // The reader's own note on the selected verses: a verse's note for one,
  // a passage note for several.
  var myNoteBtn = barButton("sel-mynote", t("my_note_add"), function () {
    var range = selectedRange();
    var vs = range ? selectedVerses(range).filter(function (x) { return /^\d+$/.test(x.v) && x.record; }) : [];
    if (!vs.length) return;
    var first = vs[0], last = vs[vs.length - 1];
    window.getSelection().removeAllRanges();
    hideBar();
    if (first.v === last.v) {
      myNoteEditing = verseId(first.v);
      myNoteDraft = (marks()[myNoteEditing] || {}).n || "";
    } else {
      var id = passageId(+first.v, +last.v);
      passageEditing = [id, +first.v, +last.v];
      passageDraft = (passageNotes()[id] || {}).n || "";
    }
    select(first.record, first.v);
    var field = document.getElementById(first.v === last.v ? "my-note-text" : "passage-note-text");
    if (field) field.focus();
  });
  // Memorize the selected verses (web/memorize.js): the panel's Memorize
  // box, for the range.
  var memoBtn = barButton("sel-memo", MUI.memorize || "", function () {
    var range = selectedRange();
    var vs = range ? selectedVerses(range).filter(function (x) { return /^\d+$/.test(x.v) && x.record; }) : [];
    if (!vs.length) return;
    var first = vs[0], last = vs[vs.length - 1];
    window.getSelection().removeAllRanges();
    hideBar();
    memoOpen = true;
    memoRange = [first.v, last.v];
    select(first.record, first.v);
    var box = document.getElementById("memo-box");
    if (box) box.scrollIntoView({ block: "nearest", behavior: scrollMotion() });
  });
  [copyBtn, hueBox, whyBtn, suggestBtn, myNoteBtn, memoBtn].forEach(function (b) { selBar.appendChild(b); });

  var placing = null;
  document.addEventListener("selectionchange", function () {
    clearTimeout(placing);
    placing = setTimeout(function () {
      var range = selectedRange();
      if (!range || !quote(range)) { hideBar(); return; }
      copyBtn.hidden = !navigator.clipboard;
      whyBtn.hidden = suggestBtn.hidden = myNoteBtn.hidden = plain();
      memoBtn.hidden = plain() || !MEM;
      var r = range.getBoundingClientRect();
      selBar.hidden = false;
      var below = window.matchMedia("(pointer: coarse)").matches || r.top < 120;
      var top = below ? r.bottom + 10 : r.top - selBar.offsetHeight - 10;
      var left = Math.min(Math.max(16, r.left + r.width / 2 - selBar.offsetWidth / 2),
                          document.documentElement.clientWidth - selBar.offsetWidth - 16);
      selBar.style.top = top + window.scrollY + "px";
      selBar.style.left = Math.max(16, left) + window.scrollX + "px";
    }, 150);
  });

  // The settings bar sticks under the header; the panel sticks under both,
  // so it needs the bar's height (it changes as the bar wraps).
  var settingsEl = document.getElementById("settings");
  function measure() {
    document.documentElement.style.setProperty("--settings-h", settingsEl.offsetHeight + "px");
  }
  if (window.ResizeObserver) new ResizeObserver(measure).observe(settingsEl);
  measure();

  // On wide screens the wording settings open from one button, so the bar
  // keeps to one row; Escape or a click elsewhere closes them.
  var wordingBtn = document.getElementById("wording-toggle");
  var wordingBox = document.getElementById("wording");
  function openWording(open) {
    if (wordingBtn) wordingBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }
  if (wordingBtn) {
    wordingBtn.addEventListener("click", function () {
      openWording(wordingBtn.getAttribute("aria-expanded") !== "true");
    });
    document.addEventListener("click", function (e) {
      // A click that redrew what it landed on (a preset) is not outside.
      if (!e.target.isConnected) return;
      if (!wordingBtn.contains(e.target) && !wordingBox.contains(e.target)) openWording(false);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && wordingBtn.getAttribute("aria-expanded") === "true") {
        openWording(false);
        wordingBtn.focus();
      }
    });
  }

  var toggle = document.getElementById("settings-toggle");
  toggle.addEventListener("click", function () {
    var open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  });

  document.querySelectorAll("[data-preset]").forEach(function (b) {
    b.addEventListener("click", function () { setSettings(PRESETS[b.getAttribute("data-preset")]); });
  });

  document.querySelectorAll("[data-setting]").forEach(function (seg) {
    var name = seg.getAttribute("data-setting");
    seg.querySelectorAll("button").forEach(function (b) {
      b.addEventListener("click", function () {
        var v = b.getAttribute("data-value");
        setSetting(name, /^\d+$/.test(v) ? Number(v) : v);
      });
    });
  });

  // The chapter picker: the pills (a long book had rows of them above the
  // text: Psalms eight) fold behind a button beside the title, and open as
  // a grid under it. Without JavaScript they stay in the strip.
  var strip = document.querySelector(".chapstrip");
  var pills = strip && strip.querySelector(".chap-pills");
  var titleEl = document.getElementById("title");
  var picker = null;
  if (pills && titleEl) {
    var titleRow = el("div", "title-row");
    titleEl.parentNode.insertBefore(titleRow, titleEl);
    titleRow.appendChild(titleEl);
    picker = el("button", "chap-pick");
    picker.type = "button";
    picker.id = "chap-pick";
    picker.setAttribute("aria-expanded", "false");
    pills.id = "chap-pills";
    picker.setAttribute("aria-controls", "chap-pills");
    picker.setAttribute("aria-label", strip.getAttribute("aria-label") || "");
    picker.title = picker.getAttribute("aria-label");
    picker.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 9l6 6 6-6" ' +
      'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    titleRow.appendChild(picker);
    pills.classList.add("picker");
    pills.hidden = true;
    titleRow.appendChild(pills);
    picker.addEventListener("click", function () { openPicker(pills.hidden); });
    // It floats over the text, so a click elsewhere or Escape closes it.
    document.addEventListener("click", function (e) {
      if (!pills.hidden && !titleRow.contains(e.target) && !e.target.closest(".read-here")) openPicker(false);
    });
    titleRow.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !pills.hidden) { e.stopPropagation(); openPicker(false); picker.focus(); }
    });
  }
  function openPicker(show) {
    if (!picker) return;
    pills.hidden = !show;
    picker.setAttribute("aria-expanded", show ? "true" : "false");
    if (show) {
      var here = pills.querySelector("[aria-current]") || pills.querySelector("a");
      if (here) here.focus({ preventScroll: true });
    }
  }

  // On phones: the chapter's own details (its summary, the source line)
  // stay short so the text starts on the first screen; a tap on the
  // summary shows it whole.
  var summaryEl = document.querySelector(".passage .chapter-summary");
  if (summaryEl) {
    summaryEl.tabIndex = 0;
    summaryEl.setAttribute("role", "button");
    summaryEl.setAttribute("aria-expanded", "false");
    function toggleSummary() {
      var open = summaryEl.getAttribute("aria-expanded") !== "true";
      summaryEl.setAttribute("aria-expanded", open ? "true" : "false");
    }
    summaryEl.addEventListener("click", toggleSummary);
    summaryEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleSummary(); }
    });
  }

  // On phones, a bar at the foot of the screen with the previous chapter,
  // this one (which opens the picker) and the next, and a line for how far
  // through the chapter the reader is. Scrolling down to read hides it and
  // the header; scrolling back up, or reaching the end, brings them back.
  (function readingBar() {
    var prev = document.querySelector('.edge-turn[data-turn="prev"]');
    var next = document.querySelector('.edge-turn[data-turn="next"]');
    var bar = el("nav", "read-bar");
    bar.setAttribute("aria-label", strip ? strip.getAttribute("aria-label") || "" : "");
    var line = el("span", "read-progress");
    line.setAttribute("aria-hidden", "true");
    var fill = el("i");
    line.appendChild(fill);
    bar.appendChild(line);
    function turn(a, cls, glyph) {
      if (!a) { bar.appendChild(el("span", "read-turn " + cls + " gap")); return; }
      var link = el("a", "read-turn " + cls, glyph);
      link.href = a.href;
      link.setAttribute("aria-label", a.getAttribute("aria-label") || "");
      bar.appendChild(link);
    }
    turn(prev, "prev", RTL ? "\u203a" : "\u2039");
    var name = el("button", "read-here");
    name.type = "button";
    name.appendChild(el("span", null, DATA.title));
    if (picker) name.setAttribute("aria-controls", "chap-pills");
    name.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: scrollMotion() });
      openPicker(true);
    });
    bar.appendChild(name);
    turn(next, "next", RTL ? "\u2039" : "\u203a");
    document.body.appendChild(bar);
    document.body.classList.add("has-read-bar");

    var text = document.getElementById("text");
    var lastY = window.scrollY, ticking = false;
    function update() {
      ticking = false;
      var y = window.scrollY;
      var top = text.getBoundingClientRect().top + y, height = text.offsetHeight || 1;
      var done = Math.min(1, Math.max(0, (y + window.innerHeight * 0.5 - top) / height));
      fill.style.width = (done * 100).toFixed(1) + "%";
      var atEnd = y + window.innerHeight >= document.documentElement.scrollHeight - 80;
      var down = y > lastY + 4, up = y < lastY - 4;
      // Hidden while reading down, past the first screen, with no sheet open.
      if (down && y > 160 && !document.body.classList.contains("sheet-open") && !atEnd) {
        document.body.classList.add("reading-down");
      } else if (up || atEnd || y <= 160) {
        document.body.classList.remove("reading-down");
      }
      if (down || up) lastY = y;
    }
    window.addEventListener("scroll", function () {
      if (!ticking) { ticking = true; requestAnimationFrame(update); }
    }, { passive: true });
    update();
  })();

  // The reader's place, kept as owb.place for "Continue reading" on the
  // home and Read pages (site.js): the verse at the reading line, a quarter
  // of the way down or just below the sticky header and settings bar if
  // that is lower (where scrollIntoView puts a verse: the page's scroll
  // padding plus the verse's scroll margin). Saving and resuming both use
  // the line, so a place does not drift.
  function readingLine() {
    var first = document.querySelector("#text .verse");
    var pad = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    var margin = first ? parseFloat(getComputedStyle(first).scrollMarginTop) || 0 : 0;
    return Math.max(pad + margin, window.innerHeight * 0.25);
  }
  function topVerse() {
    var line = readingLine() + 1;
    var all = document.querySelectorAll("#text .verse");
    for (var i = 0; i < all.length; i++) {
      if (all[i].getBoundingClientRect().bottom > line) return all[i].dataset.v;
    }
    return all.length ? all[all.length - 1].dataset.v : null;
  }
  var keptVerse = null;
  function keepPlace() {
    if (document.prerendering) return;
    var verse = topVerse();
    if (!verse || verse === keptVerse) return;
    keptVerse = verse;
    // at: when, so the latest place wins between a reader's devices.
    var place = { book: DATA.book, chapter: DATA.chapter, verse: verse, at: Date.now() };
    try { localStorage.setItem("owb.place", JSON.stringify(place)); } catch (e) { /* this visit only */ }
  }
  var placeTimer = null;
  window.addEventListener("scroll", function () {
    clearTimeout(placeTimer);
    placeTimer = setTimeout(keepPlace, 400);
  }, { passive: true });
  window.addEventListener("pagehide", keepPlace);

  var resumeAt = new RegExp("^#at-" + VERSE_ID + "$").exec(location.hash);
  if (resumeAt) {
    try {
      history.replaceState(null, "", location.pathname + location.search);
      history.scrollRestoration = "manual";
    } catch (e) { /* ignore */ }
    window.addEventListener("load", function () {
      var v = verseEl(resumeAt[1]);
      if (v) window.scrollBy(0, v.getBoundingClientRect().top - readingLine());
    });
  }

  // Three levels side by side: the whole chapter, sentence by sentence,
  // Literal, Balanced and Readable in columns (one under another on a
  // phone), in a dialog over the reader.
  var levelsBtn = document.getElementById("levels-open");
  if (levelsBtn) {
    levelsBtn.hidden = false;
    levelsBtn.addEventListener("click", function () {
      var old = document.getElementById("levels-table");
      if (old) old.remove();
      var dialog = el("dialog", "levels-table");
      dialog.id = "levels-table";
      dialog.setAttribute("aria-labelledby", "levels-table-h");
      var head = el("div", "levels-table-head");
      var h = el("h2", null, t("levels_table_title").replace("{title}", DATA.title));
      h.id = "levels-table-h";
      head.appendChild(h);
      var close = el("button", "lt-close", "\u00d7");
      close.type = "button";
      close.setAttribute("aria-label", t("close"));
      close.addEventListener("click", function () { dialog.close(); });
      head.appendChild(close);
      dialog.appendChild(head);
      var table = el("table");
      var thead = el("thead");
      var row = el("tr");
      row.appendChild(el("th", "lt-v", ""));
      ["L", "B", "R"].forEach(function (code) { row.appendChild(el("th", null, t(code))); });
      thead.appendChild(row);
      table.appendChild(thead);
      var body = el("tbody");
      DATA.records.forEach(function (r) {
        var lang = textLang(r);
        var tr = el("tr");
        if (lang !== settings.lang) tr.lang = lang;
        tr.appendChild(el("th", "lt-v", verseRange(r)));
        ["L", "B", "R"].forEach(function (code) {
          var td = el("td");
          td.setAttribute("data-level", t(code));
          splitVerses(r, render(r.renderings[lang][code])).forEach(function (part, i) {
            if (i > 0) td.appendChild(el("sup", null, " " + part[0] + " "));
            td.appendChild(document.createTextNode(part[1]));
          });
          tr.appendChild(td);
        });
        body.appendChild(tr);
      });
      table.appendChild(body);
      dialog.appendChild(table);
      document.body.appendChild(dialog);
      dialog.addEventListener("close", function () { dialog.remove(); levelsBtn.focus(); });
      dialog.showModal();
    });
  }

  // Projector mode: the chapter a verse at a time in large type, full
  // screen, for a church's screen. Arrow keys, space or a tap step
  // through it; O shows the original under the verse; Esc closes.
  var projectBtn = document.getElementById("project-start");
  if (projectBtn) {
    projectBtn.hidden = false;
    projectBtn.addEventListener("click", function () {
      var slides = [];
      DATA.records.forEach(function (r) {
        var lang = textLang(r);
        splitVerses(r, render(r.renderings[lang][settings.level])).forEach(function (part) {
          var last = slides[slides.length - 1];
          if (last && last.v === part[0]) { last.text += " " + part[1]; return; }
          slides.push({ v: part[0], text: part[1], lang: lang });
        });
      });
      if (!slides.length) return;
      var at = Math.max(0, slides.findIndex(function (x) { return x.v === String(currentVerse || ""); }));
      var original = false;
      var box = el("div", "projector");
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      box.setAttribute("aria-label", DATA.title);
      box.tabIndex = -1;
      var ref = el("p", "pj-ref");
      var text = el("p", "pj-text");
      text.setAttribute("aria-live", "polite");
      var orig = el("p", "pj-orig");
      orig.lang = DATA.source;
      if (HEBREW) orig.dir = "rtl";
      var hint = el("p", "pj-hint", t("project_hint"));
      [ref, text, orig, hint].forEach(function (n) { box.appendChild(n); });
      function show() {
        var s = slides[at];
        ref.textContent = DATA.title.replace(/[\d:\u2013\s]+$/, "") + " " + DATA.chapter + ":" + shownVerse(s.v);
        text.textContent = s.text.trim();
        if (s.lang !== settings.lang) text.lang = s.lang; else text.removeAttribute("lang");
        var words = DATA.words[verseId(s.v)] || [];
        orig.textContent = original ? OWBMarkup.joinWords(words) : "";
        orig.hidden = !original;
        // Long verses get smaller type, so each fits the screen.
        box.style.setProperty("--pj-size", Math.max(2.2, Math.min(5.2, 520 / Math.sqrt(s.text.length + 40))) + "vmin");
      }
      function step(d) { at = Math.min(slides.length - 1, Math.max(0, at + d)); show(); }
      function close() {
        document.removeEventListener("keydown", keys, true);
        if (document.fullscreenElement) document.exitFullscreen().catch(function () { /* already out */ });
        box.remove();
        projectBtn.focus();
      }
      function keys(e) {
        if (e.key === "ArrowRight" || e.key === "ArrowDown" || e.key === " " || e.key === "PageDown") step(1);
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp" || e.key === "PageUp") step(-1);
        else if (e.key === "Home") { at = 0; show(); }
        else if (e.key === "End") { at = slides.length - 1; show(); }
        else if (e.key === "o" || e.key === "O") { original = !original; show(); }
        else if (e.key === "Escape") close();
        else return;
        e.preventDefault();
        e.stopPropagation();
      }
      box.addEventListener("click", function (e) {
        var r = box.getBoundingClientRect();
        step(e.clientX - r.left < r.width / 3 ? -1 : 1);
      });
      document.addEventListener("keydown", keys, true);
      document.addEventListener("fullscreenchange", function gone() {
        if (!document.fullscreenElement && box.isConnected && box.dataset.full) { document.removeEventListener("fullscreenchange", gone); close(); }
      });
      document.body.appendChild(box);
      show();
      box.focus();
      if (box.requestFullscreen) box.requestFullscreen().then(function () { box.dataset.full = "1"; }).catch(function () { /* stays a full-window overlay */ });
    });
  }

  // Marks and settings from the reader's other devices (site.js, after a
  // sync). Settings a shared link carried give way only to newer ones.
  document.addEventListener("owb:synced", function () {
    var top = panelEl.scrollTop, stored = {};
    try { stored = JSON.parse(localStorage.getItem(STORE) || "{}") || {}; } catch (e) { /* none */ }
    if ((stored.at || 0) > settingsAt) { loadSettings(); drawControls(); }
    drawText();
    if (current) { drawPanel(); panelEl.scrollTop = top; }
  });

  // ---- Finding the way ----
  // A first visit's tip: the reasoning is behind a tap on a verse, which
  // the page otherwise only says in the side panel (hidden on phones). It
  // shows once, over the text, and goes when the reader taps a verse or
  // closes it; it is never shown again in this browser.
  var TIP = "owb.tip";
  (function firstTip() {
    var seen = null;
    try { seen = localStorage.getItem(TIP); } catch (e) { return; }
    var text = document.getElementById("text");
    if (seen || !text || plain() || current || document.prerendering) return;
    var first = text.querySelector(".verse[data-v]");
    if (!first) return;
    var tip = el("div", "verse-tip");
    tip.setAttribute("role", "note");
    tip.appendChild(el("p", null, t("tip_verse")));
    var ok = el("button", "verse-tip-ok", t("tip_close"));
    ok.type = "button";
    tip.appendChild(ok);
    function done() {
      if (!tip.parentNode) return;
      tip.parentNode.removeChild(tip);
      try { localStorage.setItem(TIP, "1"); } catch (e) { /* shown again next time */ }
    }
    ok.addEventListener("click", function (e) { e.stopPropagation(); done(); });
    text.addEventListener("click", done, true);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") done(); });
    text.parentNode.insertBefore(tip, text);
  })();

  // In the settings, one sentence as the chosen settings make it read, so
  // a choice shows what it does before the settings are closed (on a phone
  // they cover the text). The first verse with words of its own.
  var sampleEl = (function () {
    var box = document.getElementById("settings");
    if (!box) return null;
    var p = el("p", "settings-sample");
    p.appendChild(el("span", "settings-sample-label", t("sample")));
    var quote = el("q");
    p.appendChild(quote);
    box.appendChild(p);
    return quote;
  })();
  // What a verse shows that is not its words: the verse number, footnote
  // letters and cross-reference marks (all in <sup>) and echo tags.
  var SKIP = "sup, .echo-tags";
  function drawSample() {
    if (!sampleEl) return;
    var verse = document.querySelector("#text .verse[data-v]");
    if (!verse) { sampleEl.parentNode.hidden = true; return; }
    var copy = verse.cloneNode(true);
    copy.querySelectorAll(SKIP).forEach(function (n) { n.parentNode.removeChild(n); });
    var words = copy.textContent.replace(/\s+/g, " ").trim();
    sampleEl.parentNode.hidden = !words;
    sampleEl.textContent = words.length > 220 ? words.slice(0, 210).replace(/\s+\S*$/, "") + "…" : words;
    sampleEl.lang = verse.getAttribute("lang") || document.documentElement.lang;
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest("#settings button")) setTimeout(drawSample, 0);
  });
  drawSample();

  // On a phone the chapter's sections (the outline the wide panel shows)
  // are a sheet from a button beside the title.
  (function phoneOutline() {
    var row = document.querySelector(".title-row");
    if (!row || !document.querySelector("#text .section-head")) return;
    var b = el("button", "outline-pick", t("outline"));
    b.type = "button";
    b.setAttribute("aria-expanded", "false");
    var sheet = el("div", "outline-sheet");
    sheet.hidden = true;
    sheet.id = "outline-sheet";
    b.setAttribute("aria-controls", sheet.id);
    function open(show) {
      sheet.hidden = !show;
      b.setAttribute("aria-expanded", show ? "true" : "false");
      if (show) {
        sheet.textContent = "";
        var outline = chapterOutline();
        if (outline) sheet.appendChild(outline);
        var a = sheet.querySelector("a");
        if (a) a.focus({ preventScroll: true });
      }
    }
    b.addEventListener("click", function (e) { e.stopPropagation(); open(sheet.hidden); });
    sheet.addEventListener("click", function (e) { if (e.target.closest("a")) open(false); });
    document.addEventListener("click", function (e) { if (!sheet.hidden && !sheet.contains(e.target)) open(false); });
    row.addEventListener("keydown", function (e) { if (e.key === "Escape" && !sheet.hidden) { open(false); b.focus(); } });
    row.appendChild(b);
    row.appendChild(sheet);
  })();

  // After following a reference to another chapter (a cross-reference, a
  // quotation, a note's link), a pill leads back to the verse the reader
  // left. It is kept for the page the link opened, in this tab only.
  var BACK = "owb.back";
  var CHAPTER_PATH = /^(\/[a-z]{2,3})?\/([0-9a-z]{3})\/(\d+)\/(?:\d+\/)?$/;
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || a.target === "_blank") return;
    if (!a.closest("main, #panel") || a.closest("nav, .turns, .chapstrip, .chap-pills, .read-bar, .edge-turn, .title-row")) return;
    var to = new URL(a.href, location.href);
    if (to.origin !== location.origin || !CHAPTER_PATH.test(to.pathname) || to.pathname === location.pathname) return;
    var verse = a.closest(".verse[data-v]");
    var v = verse ? verse.getAttribute("data-v") : current && currentVerse ? String(currentVerse) : null;
    var back = { to: to.pathname, href: location.pathname + (v ? "#v" + v : ""),
                 label: DATA.title + (v ? ":" + v.split(".").pop() : "") };
    try { sessionStorage.setItem(BACK, JSON.stringify(back)); } catch (err) { /* no pill */ }
  }, true);
  (function backPill() {
    var back = null;
    try { back = JSON.parse(sessionStorage.getItem(BACK) || "null"); } catch (e) { return; }
    if (!back || back.to !== location.pathname) {
      try { sessionStorage.removeItem(BACK); } catch (e) { /* ignore */ }
      return;
    }
    var pill = el("a", "back-pill", t("back_to").replace("{ref}", back.label));
    pill.href = back.href;
    pill.addEventListener("click", function () {
      try { sessionStorage.removeItem(BACK); } catch (e) { /* ignore */ }
    });
    var x = el("button", "back-pill-x", "×");
    x.type = "button";
    x.setAttribute("aria-label", t("close"));
    var wrap = el("div", "back-pill-wrap");
    x.addEventListener("click", function () {
      wrap.parentNode.removeChild(wrap);
      try { sessionStorage.removeItem(BACK); } catch (e) { /* ignore */ }
    });
    wrap.appendChild(pill);
    wrap.appendChild(x);
    document.body.appendChild(wrap);
  })();

  // When: owb.readlog, {"2026-11-30": ["JHN.3", ...]}, the chapters read to
  // the end each day, for the reader's year in review (/your-year/). In this
  // browser only; days over three years old are dropped.
  function logRead() {
    var d = new Date(), day = d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" +
      ("0" + d.getDate()).slice(-2), key = DATA.book + "." + DATA.chapter, log = {};
    try { log = JSON.parse(localStorage.getItem("owb.readlog") || "{}") || {}; } catch (e) { /* none */ }
    var list = Array.isArray(log[day]) ? log[day] : [];
    if (list.indexOf(key) >= 0) return;
    list.push(key);
    log[day] = list;
    var oldest = (d.getFullYear() - 3) + day.slice(4);
    Object.keys(log).forEach(function (k) { if (k < oldest) delete log[k]; });
    try { localStorage.setItem("owb.readlog", JSON.stringify(log)); } catch (e) { /* full or blocked */ }
  }

  // Chapters read to the end are kept as owb.done, {"JHN": [1, 3]}, in
  // this browser only (web/site.js ticks them in the chapter lists). A
  // chapter counts once its last verse has been on screen.
  (function markRead() {
    var verses = document.querySelectorAll("#text .verse[data-v]");
    var last = verses[verses.length - 1];
    if (!last || !("IntersectionObserver" in window)) return;
    var seen = new IntersectionObserver(function (entries) {
      if (!entries.some(function (x) { return x.isIntersecting; }) || document.prerendering) return;
      seen.disconnect();
      logRead();
      var all = {};
      try { all = JSON.parse(localStorage.getItem("owb.done") || "{}") || {}; } catch (e) { /* none */ }
      var list = Array.isArray(all[DATA.book]) ? all[DATA.book] : [];
      if (list.indexOf(DATA.chapter) >= 0) return;
      list.push(DATA.chapter);
      list.sort(function (a, b) { return a - b; });
      all[DATA.book] = list;
      try { localStorage.setItem("owb.done", JSON.stringify(all)); } catch (e) { /* this visit only */ }
      try { document.dispatchEvent(new CustomEvent("owb:done")); } catch (e) { /* old browser */ }
    });
    seen.observe(last);
  })();

  var start = hashVerse();
  var record = start && recordFor(start);
  drawControls();
  if (record) {
    // Opened at a verse: the verse decides where the page sits,
    // not the browser's scroll restoring (deselect turns it back on), and
    // the jump waits for layout to settle.
    try { history.scrollRestoration = "manual"; } catch (e) { /* ignore */ }
    select(record, start);
    window.addEventListener("load", function () {
      if (!current) return;
      if (narrow()) { var v = verseEl(start); if (v) v.scrollIntoView({ block: "start" }); }
      else reveal(start, true);
    });
  } else { drawText(); drawPanel(); }

  // The plan bar's script (web/plans.js), only for a reader with a plan
  // going, now or once a sync brings one: most readers have none.
  function loadPlans() {
    var bar = document.querySelector("[data-plan-bar][data-src]"), s = null;
    if (!bar || window.OWBPlans) return;
    try { s = JSON.parse(localStorage.getItem("owb.plans") || "null"); } catch (e) { /* none */ }
    if (!s || !s.active) return;
    var script = document.createElement("script");
    script.src = bar.getAttribute("data-src");
    bar.removeAttribute("data-src");
    document.head.appendChild(script);
  }
  loadPlans();
  document.addEventListener("owb:synced", loadPlans);
})();
