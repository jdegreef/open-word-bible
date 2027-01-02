// Scripts for the pages scripts/more_pages.py adds. Each part runs only on
// the page that has its element, so one small file serves them all.
(function () {
  "use strict";

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  function json(id) {
    var node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  }
  // The book, chapter and verse fields of the classroom and church kits
  // (#ws-book, #ws-chapter, #ws-from, #ws-to), for books [[code, name,
  // source, {chapter: last verse}]]. Returns {book, chapter, from, to}, or
  // null after saying why on the chapter field.
  function passagePicker(list) {
    var books = {};
    var pick = document.getElementById("ws-book"), chapter = document.getElementById("ws-chapter"),
      from = document.getElementById("ws-from"), to = document.getElementById("ws-to");
    list.forEach(function (b) {
      books[b[0]] = { name: b[1], chapters: b[3] };
      var o = el("option", null, b[1]);
      o.value = b[0];
      pick.appendChild(o);
    });
    function limits() {
      var chs = books[pick.value].chapters, nums = Object.keys(chs).map(Number);
      chapter.min = Math.min.apply(null, nums);
      chapter.max = Math.max.apply(null, nums);
      var last = chs[chapter.value];
      if (last) { from.max = last; to.max = last; }
    }
    var q = new URLSearchParams(location.search);
    if (q.get("b") && books[q.get("b")]) pick.value = q.get("b");
    if (q.get("c")) chapter.value = q.get("c");
    limits();
    pick.addEventListener("change", function () { chapter.value = chapter.min; limits(); });
    chapter.addEventListener("change", limits);
    return {
      books: books,
      value: function () {
        var chs = books[pick.value].chapters;
        if (!chs[chapter.value]) {
          chapter.setCustomValidity("Not translated yet");
          chapter.reportValidity();
          chapter.setCustomValidity("");
          return null;
        }
        var a = Math.max(1, +from.value || 1);
        return { book: pick.value, name: books[pick.value].name, chapter: +chapter.value, from: a,
                 to: Math.min(chs[chapter.value], Math.max(a, +to.value || a)) };
      },
    };
  }

  // ---- Search by original word and grammar (/grammar/find/) -------------
  (function () {
    var form = document.getElementById("find-form");
    var DATA = json("find-data");
    if (!form || !DATA) return;
    var results = document.getElementById("find-results");
    var status = document.getElementById("find-status");
    var asking = null, offset = 0;

    function language() { return form.querySelector('input[name="language"]:checked').value; }
    function showFields() {
      var lang = language();
      form.querySelectorAll("[data-lang]").forEach(function (box) { box.hidden = box.getAttribute("data-lang") !== lang; });
    }
    function params() {
      var lang = language(), p = new URLSearchParams();
      p.set("language", lang);
      var lemma = form.elements.lemma.value.trim().normalize("NFC");
      if (lemma) p.set("lemma", lemma);
      if (form.elements.book.value) p.set("book", form.elements.book.value);
      form.querySelectorAll('[data-lang="' + lang + '"] select').forEach(function (s) {
        if (s.value) p.set(s.name, s.value);
      });
      return p;
    }
    function verseLink(vid) {
      var b = vid.split(".");
      var a = el("a", "find-ref", (DATA.books[b[0]] || b[0]) + " " + b[1] + ":" + b[2]);
      a.href = "/" + b[0].toLowerCase() + "/" + b[1] + "/#v" + b[2];
      return a;
    }
    function draw(answer, more) {
      if (!more) results.textContent = "";
      var list = results.querySelector("ol");
      if (!list) {
        results.appendChild(el("p", "find-count", answer.count === 1 ? "1 word" : answer.count.toLocaleString("en") + " words"));
        list = results.appendChild(el("ol", "find-list"));
      }
      var hebrew = language() === "hbo";
      answer.verses.forEach(function (v) {
        var li = el("li");
        li.appendChild(verseLink(v.v));
        v.words.forEach(function (w) {
          var a = el("a", "find-word");
          a.href = DATA.word + "?w=" + encodeURIComponent(w.lemma);
          var t = el("span", "find-text", w.text);
          t.lang = hebrew ? "he" : "grc";
          if (hebrew) t.dir = "rtl";
          a.appendChild(t);
          a.appendChild(el("span", "find-gloss", w.gloss.replace(/\./g, " ")));
          li.appendChild(a);
        });
        list.appendChild(li);
      });
      var old = results.querySelector(".find-more");
      if (old) old.remove();
      if (answer.more) {
        var b = el("button", "more-btn find-more", "Show more");
        b.type = "button";
        b.addEventListener("click", function () { offset += answer.verses.length; run(true); });
        results.appendChild(b);
      }
      status.textContent = answer.count + " words found";
    }
    function run(more) {
      if (asking) asking.abort();
      asking = typeof AbortController === "function" ? new AbortController() : null;
      var p = params();
      if (!more) offset = 0;
      p.set("offset", offset);
      if (!p.get("lemma") && Array.from(p.keys()).filter(function (k) { return ["language", "book", "offset"].indexOf(k) < 0; }).length === 0) {
        results.textContent = "";
        results.appendChild(el("p", "notice", "Choose a dictionary form or some grammar first."));
        return;
      }
      status.textContent = "Searching…";
      results.setAttribute("aria-busy", "true");
      fetch(DATA.api + "?" + p.toString(), { credentials: "omit", signal: asking && asking.signal })
        .then(function (r) {
          if (!r.ok) return r.json().then(function (e) { throw new Error(JSON.stringify(e)); });
          return r.json();
        })
        .then(function (answer) {
          results.removeAttribute("aria-busy");
          if (!answer.count) {
            results.textContent = "";
            results.appendChild(el("p", "notice", "No words of that form."));
            status.textContent = "No words of that form.";
            return;
          }
          draw(answer, more);
          if (!more) {
            var q = new URLSearchParams(p); q.delete("offset");
            try { history.replaceState(null, "", location.pathname + "?" + q.toString()); } catch (e) { /* ignore */ }
          }
        })
        .catch(function (e) {
          if (e.name === "AbortError") return;
          results.removeAttribute("aria-busy");
          results.textContent = "";
          results.appendChild(el("p", "notice", "The search could not run. Check your connection and try again."));
        });
    }
    form.addEventListener("change", function (e) { if (e.target.name === "language") showFields(); });
    form.addEventListener("submit", function (e) { e.preventDefault(); run(false); });
    // A search in the address (?language=grc&tense=A) is filled in and run.
    var given = new URLSearchParams(location.search);
    if (given.toString()) {
      var lang = given.get("language") === "hbo" ? "hbo" : "grc";
      form.querySelector('input[name="language"][value="' + lang + '"]').checked = true;
      showFields();
      given.forEach(function (value, key) {
        var f = key === "lemma" ? form.elements.lemma : key === "book" ? form.elements.book
          : form.querySelector('[data-lang="' + lang + '"] select[name="' + key + '"]');
        if (f) f.value = value;
      });
      run(false);
    }
  })();
  // ---- The people behind the text (/people/) -----------------------------
  (function () {
    var DATA = json("people-data");
    if (!DATA) return;
    var box = document.getElementById("people");
    var reviewers = document.getElementById("people-reviewers");
    var checkers = document.getElementById("people-checkers");
    function failed() {
      box.removeAttribute("aria-busy");
      reviewers.textContent = "";
      reviewers.appendChild(el("p", "notice", "The list could not load. Check your connection and try again."));
    }
    fetch(DATA.api, { credentials: "omit" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (answer) {
        box.removeAttribute("aria-busy");
        reviewers.textContent = "";
        if (!answer.reviewers.length) {
          reviewers.appendChild(el("p", "empty", "No reviewer has been listed yet. Every sentence is still a draft."));
        }
        var list = el("ul", "people-list");
        answer.reviewers.forEach(function (p) {
          var li = el("li", "people-card");
          li.id = "r-" + p.slug;
          li.appendChild(el("h3", null, p.name));
          if (p.bio) li.appendChild(el("p", null, p.bio));
          var approved = Object.keys(p.approved).map(function (layer) {
            var n = p.approved[layer];
            return (DATA.layers[layer] || layer) + ": " + n.toLocaleString("en") + (n === 1 ? " sentence" : " sentences");
          });
          if (approved.length) li.appendChild(el("p", "people-approved", "Approved " + approved.join(", ")));
          if (p.books.length) {
            li.appendChild(el("p", "fine", p.books.map(function (b) { return DATA.books[b] || b; }).join(", ")));
          }
          list.appendChild(li);
        });
        reviewers.appendChild(list);
        if (!answer.checkers.length) {
          checkers.appendChild(el("p", "empty", "No one has asked to be listed yet."));
          return;
        }
        var names = el("ul", "people-checkers");
        answer.checkers.forEach(function (c) {
          names.appendChild(el("li", null, c.name + " (" + c.checks + (c.checks === 1 ? " check)" : " checks)")));
        });
        checkers.appendChild(names);
      })
      .catch(failed);
  })();
  // ---- Family trees (/family-trees/) -------------------------------------
  // A tap on a name (not its link) lights up the same person in every line.
  (function () {
    var box = document.getElementById("family-trees");
    if (!box) return;
    function light(key) {
      box.querySelectorAll(".ft-person").forEach(function (li) {
        li.classList.toggle("lit", li.getAttribute("data-person") === key);
      });
    }
    box.addEventListener("click", function (e) {
      var li = e.target.closest(".ft-person");
      if (!li || e.target.closest("a")) return;
      var key = li.getAttribute("data-person");
      light(li.classList.contains("lit") ? null : key);
    });
    box.addEventListener("mouseover", function (e) {
      var li = e.target.closest(".ft-person");
      if (li) box.querySelectorAll('.ft-person[data-person="' + li.getAttribute("data-person").replace(/"/g, "") + '"]')
        .forEach(function (x) { x.classList.add("hover"); });
    });
    box.addEventListener("mouseout", function () {
      box.querySelectorAll(".ft-person.hover").forEach(function (x) { x.classList.remove("hover"); });
    });
  })();
  // ---- How to say it (/say-it/) --------------------------------------------
  (function () {
    var box = document.getElementById("say-it");
    if (!box || !window.speechSynthesis || !window.SpeechSynthesisUtterance) return;
    box.querySelectorAll("[data-say]").forEach(function (b) {
      b.hidden = false;
      b.addEventListener("click", function () {
        var u = new SpeechSynthesisUtterance(b.getAttribute("data-say"));
        u.lang = "en-US";
        u.rate = 0.8;
        speechSynthesis.cancel();
        speechSynthesis.speak(u);
      });
    });
  })();
  // ---- Word review (/words/review/) ---------------------------------------
  // A deck is the reader's saved words (owb.words, web/site.js) or a starter
  // deck; each word's progress ({iv, n, due, at}) is kept as owb.wordreview
  // and scheduled by OWBMemoryCore.review (web/memorize.js).
  (function () {
    var DATA = json("wr-data");
    if (!DATA || !window.OWBMemoryCore) return;
    var C = window.OWBMemoryCore, KEY = "owb.wordreview", NEW_A_DAY = 10;
    var decksBox = document.getElementById("wr-decks");
    var card = document.getElementById("wr-card");
    var status = document.getElementById("wr-status");
    function load() { try { return JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { return {}; } }
    function save(all) { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch (e) { /* this visit only */ } }
    function saved() {
      var words = window.OWBStudy ? window.OWBStudy.read("owb.words") : {};
      return Object.keys(words).filter(function (k) { return words[k].s; })
        .map(function (k) { return [k, words[k].g || "", "", 0, words[k].l || ""]; });
    }
    var DECKS = [
      { id: "mine", name: "Your saved words", words: function () { return saved(); } },
      { id: "grc", name: "The 100 most common New Testament words", words: function () { return DATA.decks.grc.map(function (w) { return w.concat("grc"); }); } },
      { id: "hbo", name: "The 100 most common Hebrew words", words: function () { return DATA.decks.hbo.map(function (w) { return w.concat("hbo"); }); } }
    ];
    var deck = null, queue = [];
    function hebrew(w) { return w[4] === "hbo" || w[4] === "arc" || /[֐-׿]/.test(w[0]); }
    // Due words first (soonest first), then up to NEW_A_DAY new ones today.
    function build(d) {
      var all = load(), now = Date.now(), due = [], fresh = [];
      d.words().forEach(function (w) {
        var e = all[w[0]];
        if (e && e.n) { if ((e.due || 0) <= now) due.push(w); }
        else fresh.push(w);
      });
      due.sort(function (a, b) { return (all[a[0]].due || 0) - (all[b[0]].due || 0); });
      var newToday = Object.keys(all).filter(function (k) { return all[k].first && now - all[k].first < C.DAY; }).length;
      return due.concat(fresh.slice(0, Math.max(0, NEW_A_DAY - newToday)));
    }
    function drawDecks() {
      decksBox.textContent = "";
      var all = load();
      DECKS.forEach(function (d) {
        var words = d.words(), known = words.filter(function (w) { return all[w[0]] && (all[w[0]].iv || 0) >= 21; }).length;
        var b = el("button", "wr-deck" + (deck === d ? " on" : ""));
        b.type = "button";
        b.setAttribute("aria-pressed", deck === d ? "true" : "false");
        b.appendChild(el("strong", null, d.name));
        b.appendChild(el("span", null, words.length ? (build(d).length + " to review now · " + known + " of " + words.length + " known")
          : "Save words from the reader or a word page to review them here."));
        b.disabled = !words.length;
        b.addEventListener("click", function () { deck = d; queue = build(d); drawDecks(); next(); });
        decksBox.appendChild(b);
      });
    }
    function next() {
      card.textContent = "";
      if (!queue.length) {
        card.hidden = false;
        card.appendChild(el("p", "wr-done", "That's all for today in this deck. Come back tomorrow."));
        status.textContent = "Nothing more to review today.";
        drawDecks();
        return;
      }
      var w = queue[0];
      card.hidden = false;
      var word = el("p", "wr-word", w[0]);
      word.lang = hebrew(w) ? "he" : "grc";
      if (hebrew(w)) word.dir = "rtl";
      card.appendChild(word);
      var back = el("div", "wr-back");
      back.hidden = true;
      if (w[2]) back.appendChild(el("p", "wr-tr", w[2]));
      back.appendChild(el("p", "wr-gloss", w[1] || "(no gloss yet)"));
      var more = el("a", "wr-more", "Everything about this word");
      more.href = DATA.word + "?w=" + encodeURIComponent(w[0]);
      back.appendChild(more);
      card.appendChild(back);
      var row = el("div", "wr-actions");
      var show = el("button", "button", "Show the meaning");
      show.type = "button";
      show.addEventListener("click", function () {
        back.hidden = false;
        row.textContent = "";
        [["Again", 0], ["Hard", 1], ["Knew it", 2]].forEach(function (g) {
          var b = el("button", "button" + (g[1] === 2 ? "" : " ghost"), g[0]);
          b.type = "button";
          b.addEventListener("click", function () { grade(w, g[1]); });
          row.appendChild(b);
        });
        row.querySelector("button").focus();
      });
      row.appendChild(show);
      card.appendChild(row);
      status.textContent = queue.length + " to go";
      show.focus();
    }
    function grade(w, g) {
      var all = load(), now = Date.now(), e = all[w[0]] || { first: now };
      all[w[0]] = C.review(e, g, now);
      save(all);
      queue.shift();
      if (g === 0) queue.push(w);   // missed: once more before the end
      next();
    }
    drawDecks();
  })();
  // ---- Classroom kit (/classroom/) -------------------------------------------
  // The worksheet form opens a chapter's interlinear page in worksheet mode;
  // the lessons list becomes a plan of the teacher's own, shared as a link
  // to the my-plans page (#n=&d=, web/plans.js), which offers to save it.
  (function () {
    var DATA = json("cls-data");
    if (!DATA) return;
    var picker = passagePicker(DATA.books), books = picker.books, byName = {};
    DATA.books.forEach(function (b) {
      // "Psalm" or "Psalms", "John" or "JHN".
      [b[1].toLowerCase(), b[1].toLowerCase() + "s", b[0].toLowerCase()].forEach(function (k) {
        if (!byName[k]) byName[k] = b[0];
      });
    });
    document.getElementById("ws-form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var r = picker.value();
      if (!r) return;
      location.href = DATA.interlinear.replace("{b}", r.book.toLowerCase()).replace("{c}", r.chapter) +
        "?worksheet=1&from=" + r.from + "&to=" + r.to + (document.getElementById("ws-key").checked ? "&key=1" : "");
    });

    // Lessons: each a day of the plan, of one or more chapters.
    var lessons = [], list = document.getElementById("cls-lessons"), status = document.getElementById("cls-status");
    var save = document.getElementById("cls-save"), name = document.getElementById("cls-name");
    function parse(text) {
      var out = [], bad = [];
      text.split(/[,;]/).forEach(function (part) {
        var m = part.trim().match(/^(.+?)\s+(\d+)(?:\s*-\s*(\d+))?$/);
        var code = m && byName[m[1].toLowerCase()];
        if (!code) { if (part.trim()) bad.push(part.trim()); return; }
        for (var c = +m[2]; c <= +(m[3] || m[2]); c++) {
          if (books[code].chapters[c]) out.push([code + "." + c, books[code].name + " " + c]);
          else bad.push(books[code].name + " " + c);
        }
      });
      return { chapters: out, bad: bad };
    }
    function draw() {
      list.textContent = "";
      lessons.forEach(function (l, i) {
        var li = el("li", null, l.map(function (c) { return c[1]; }).join(", ") + " ");
        var x = el("button", "chip", "Remove");
        x.type = "button";
        x.addEventListener("click", function () { lessons.splice(i, 1); draw(); });
        li.appendChild(x);
        list.appendChild(li);
      });
      save.hidden = !lessons.length;
      save.href = DATA.mine + "#n=" + encodeURIComponent(name.value.trim() || "Our class") + "&d=" +
        lessons.map(function (l) { return l.map(function (c) { return c[0]; }).join(","); }).join(";");
    }
    name.addEventListener("input", draw);
    document.getElementById("cls-add").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var input = document.getElementById("cls-chapters"), r = parse(input.value);
      status.textContent = r.bad.length ? "Not found or not translated yet: " + r.bad.join(", ") : "";
      if (!r.chapters.length) return;
      lessons.push(r.chapters);
      input.value = "";
      draw();
    });
  })();
  // ---- Worksheet mode on an interlinear page (?worksheet=1&from=&to=&key=1) -------
  (function () {
    var box = document.getElementById("worksheet"), q = new URLSearchParams(location.search);
    if (!box || !q.get("worksheet")) return;
    var article = box.closest("article"), a = +q.get("from") || 1, b = +q.get("to") || 999;
    var sections = Array.prototype.filter.call(document.querySelectorAll(".verse-section"), function (s) {
      var v = +s.id.slice(1);
      if (v < a || v > b) { s.remove(); return false; }
      return true;
    });
    if (q.get("key")) {
      var key = el("section", "ws-key");
      key.appendChild(el("h2", null, "Answer key"));
      sections.forEach(function (s) {
        var c = s.cloneNode(true);
        c.removeAttribute("id");
        key.appendChild(c);
      });
      article.insertBefore(key, article.querySelector(".actions"));
    }
    sections.forEach(function (s) {
      var lines = el("div", "ws-lines");
      lines.appendChild(el("span", null, "In your own words:"));
      s.appendChild(lines);
    });
    article.classList.add("worksheet");
    box.hidden = false;
    box.appendChild(el("p", "ws-names", "Name ____________________   Date ____________"));
    box.appendChild(el("p", "ws-how", "Under each " + box.getAttribute("data-language") +
      " word, write what it means in English. Then write each verse in your own words."));
    var print = el("button", "button", "Print");
    print.type = "button";
    print.addEventListener("click", function () { window.print(); });
    var tools = el("p", "ws-tools");
    tools.appendChild(print);
    box.insertBefore(tools, box.firstChild);
  })();
  // ---- Embed code (/embed/) ------------------------------------------------------
  (function () {
    var ref = document.getElementById("embed-ref"), level = document.getElementById("embed-level"),
      out = document.getElementById("embed-code");
    if (!ref || !out) return;
    function draw() {
      var r = ref.value.trim().toUpperCase().replace(/\s+/g, "");
      out.textContent = '<blockquote class="owb-verse" data-ref="' + r + '" data-level="' + level.value + '">\n' +
        "  " + r + "\n</blockquote>\n" +
        '<script src="' + location.origin + '/embed.js" async></' + "script>";
    }
    ref.addEventListener("input", draw);
    level.addEventListener("change", draw);
    draw();
  })();
  // ---- Church kit (/church/) ------------------------------------------------------
  (function () {
    var DATA = json("ck-data");
    if (!DATA || !window.OWBMarkup) return;
    var M = window.OWBMarkup, picker = passagePicker(DATA.books), slides = [], ref = "", status = document.getElementById("ck-status");
    var MAX = 240;   // characters on a slide
    // A verse's text as slides: whole sentences, at most MAX characters each.
    function pieces(text) {
      if (text.length <= MAX) return [text];
      var out = [], cur = "";
      (text.match(/[^.!?;:]+[.!?;:]+[\u201d\u2019"')]*\s*|[^.!?;:]+$/g) || [text]).forEach(function (s) {
        if (cur && (cur + s).length > MAX) { out.push(cur.trim()); cur = ""; }
        cur += s;
      });
      if (cur.trim()) out.push(cur.trim());
      return out;
    }
    function draw() {
      var box = document.getElementById("ck-slides");
      box.textContent = "";
      slides.forEach(function (t, i) {
        var s = el("div", "ck-slide");
        s.appendChild(el("p", null, t));
        s.appendChild(el("span", "ck-ref", ref + (slides.length > 1 ? " · " + (i + 1) + "/" + slides.length : "")));
        box.appendChild(s);
      });
    }
    function save(name, text) {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
    }
    function fileName(suffix) {
      return ref.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + suffix;
    }
    document.getElementById("ck-form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var r = picker.value();
      if (!r) return;
      var level = document.getElementById("ck-level").value, numbers = document.getElementById("ck-numbers").checked;
      var settings = { divine_name: +document.getElementById("ck-name").value };
      status.textContent = "Loading\u2026";
      fetch(DATA.verses + r.book + "/" + r.chapter + ".json").then(function (res) {
        if (!res.ok) throw new Error(res.status);
        return res.json();
      }).then(function (data) {
        var verses = [];
        for (var v = r.from; v <= r.to; v++) {
          var t = data.v && data.v[v] && data.v[v].en;
          if (!t) continue;
          var text = M.render(t[level] || t.B, settings).replace(/\\v \d+ ?/g, "").replace(/ ?\\q ?/g, " ")
            .replace(/\s+/g, " ").trim();
          verses.push([v, text]);
        }
        if (!verses.length) { status.textContent = "Those verses are not translated yet."; return; }
        status.textContent = "";
        ref = r.name + " " + r.chapter + ":" + r.from + (r.to > r.from ? "\u2013" + r.to : "");
        slides = [];
        verses.forEach(function (x) {
          pieces(x[1]).forEach(function (piece, i) { slides.push((numbers && !i ? x[0] + " " : "") + piece); });
        });
        draw();
        document.getElementById("ck-bulletin").value = verses.map(function (x) {
          return (numbers ? x[0] + " " : "") + x[1];
        }).join(" ") + "\n\u2014 " + ref + "\n\n" + DATA.credit;
        document.getElementById("ck-out").hidden = false;
      }).catch(function () { status.textContent = "Couldn\u2019t load the verses. Try again."; });
    });
    document.getElementById("ck-worship").addEventListener("click", function () {
      save(fileName("-slides.txt"), ref + "\n\n" + slides.join("\n\n") + "\n\n" + DATA.credit + "\n");
    });
    document.getElementById("ck-outline").addEventListener("click", function () {
      save(fileName("-outline.txt"), [ref].concat(slides).join("\r\n") + "\r\n");
    });
    document.getElementById("ck-copy").addEventListener("click", function (ev) {
      var area = document.getElementById("ck-bulletin");
      navigator.clipboard.writeText(area.value).then(function () { ev.target.textContent = "Copied"; },
        function () { area.select(); });
    });
    // Full screen: one slide at a time.
    document.getElementById("ck-present").addEventListener("click", function () {
      var stage = el("div", "ck-stage"), at = 0, p = el("p"), foot = el("span", "ck-ref");
      stage.tabIndex = 0;
      stage.appendChild(p);
      stage.appendChild(foot);
      function show() {
        p.textContent = slides[at];
        foot.textContent = ref;
      }
      function close() {
        document.removeEventListener("keydown", key);
        if (document.fullscreenElement) document.exitFullscreen();
        stage.remove();
      }
      function key(e) {
        if (e.key === "Escape") close();
        else if (/^(ArrowRight|ArrowDown|PageDown| )$/.test(e.key)) { at = Math.min(slides.length - 1, at + 1); show(); }
        else if (/^(ArrowLeft|ArrowUp|PageUp)$/.test(e.key)) { at = Math.max(0, at - 1); show(); }
        else return;
        e.preventDefault();
      }
      stage.addEventListener("click", function (e) {
        at = e.clientX < innerWidth / 3 ? Math.max(0, at - 1) : Math.min(slides.length - 1, at + 1);
        show();
      });
      document.addEventListener("keydown", key);
      document.addEventListener("fullscreenchange", function gone() {
        if (!document.fullscreenElement) { document.removeEventListener("fullscreenchange", gone); close(); }
      });
      document.body.appendChild(stage);
      show();
      stage.focus();
      if (stage.requestFullscreen) stage.requestFullscreen().catch(function () { /* stays as an overlay */ });
    });
  })();
  // ---- Lectionary (/lectionary/): the coming Sunday -----------------------------
  (function () {
    var days = document.querySelectorAll(".lx-day[data-date]"), next = document.getElementById("lx-next");
    if (!days.length || !next) return;
    var d = new Date(), today = d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
    for (var i = 0; i < days.length; i++) {
      if (days[i].getAttribute("data-date") >= today) {
        days[i].classList.add("lx-next");
        next.href = "#" + days[i].id;
        next.hidden = false;
        return;
      }
    }
  })();
  // ---- Your Bible map (/your-bible/) ---------------------------------------------
  function readDone() {
    try { return JSON.parse(localStorage.getItem("owb.done") || "{}") || {}; } catch (e) { return {}; }
  }
  (function () {
    var DATA = json("bm-data"), box = document.getElementById("bible-map");
    if (!DATA || !box) return;
    var done = readDone(), read = 0, all = 0;
    DATA.books.forEach(function (b, i) {
      if (b[0] === "MAT") box.appendChild(el("h2", "bm-part", "New Testament"));
      if (i === 0) box.appendChild(el("h2", "bm-part", "Old Testament"));
      var have = Array.isArray(done[b[0]]) ? done[b[0]] : [];
      var row = el("div", "bm-book"), name = el("a", "bm-name", b[1]);
      name.href = b[3].replace("{c}", 1);
      row.appendChild(name);
      var grid = el("div", "bm-grid");
      for (var c = 1; c <= b[2]; c++) {
        var a = el("a", "bm-ch" + (have.indexOf(c) >= 0 ? " read" : ""));
        a.href = b[3].replace("{c}", c);
        a.title = b[1] + " " + c;
        a.setAttribute("aria-label", b[1] + " " + c + (have.indexOf(c) >= 0 ? ", read" : ""));
        grid.appendChild(a);
      }
      read += have.filter(function (c) { return c >= 1 && c <= b[2]; }).length;
      all += b[2];
      row.appendChild(grid);
      row.appendChild(el("span", "bm-count", have.length + "/" + b[2]));
      box.appendChild(row);
    });
    document.getElementById("bm-total").textContent = read
      ? read.toLocaleString() + " of " + all.toLocaleString() + " chapters read (" + Math.floor(read * 100 / all) + "%)."
      : "Nothing read to the end yet in this browser. Pick any chapter to begin.";
  })();
  // ---- Your year in the Bible (/your-year/) ---------------------------------------
  (function () {
    var DATA = json("yr-data"), box = document.getElementById("your-year");
    if (!DATA || !box) return;
    var names = {}, order = {};
    DATA.books.forEach(function (b, i) { names[b[0]] = b[1]; order[b[0]] = i; });
    function read(key) {
      try { return JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { return {}; }
    }
    var log = read("owb.readlog"), marks = read("owb.marks"), notes = read("owb.notes"), words = read("owb.words");
    var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var years = {};
    Object.keys(log).forEach(function (d) { years[d.slice(0, 4)] = true; });
    var now = new Date().getFullYear();
    years[now] = true;
    var list = Object.keys(years).sort().reverse(), pick = document.getElementById("yr-pick");
    function inYear(at, y) { return at && new Date(at).getFullYear() === +y; }
    function stat(n, label) {
      var d = el("div", "yr-stat");
      d.appendChild(el("b", null, n.toLocaleString()));
      d.appendChild(el("span", null, label));
      return d;
    }
    function draw(y) {
      document.getElementById("yr-title").textContent = "Your " + y + " in the Bible";
      Array.prototype.forEach.call(pick.children, function (b) { b.setAttribute("aria-pressed", b.textContent === y ? "true" : "false"); });
      box.textContent = "";
      var chapters = {}, months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], days = 0, books = {};
      Object.keys(log).forEach(function (d) {
        if (d.slice(0, 4) !== y) return;
        days++;
        log[d].forEach(function (k) {
          chapters[k] = true;
          months[+d.slice(5, 7) - 1]++;
          var b = k.split(".")[0];
          books[b] = (books[b] || 0) + 1;
        });
      });
      var kept = function (all, test) {
        return Object.keys(all).filter(function (k) { return inYear(all[k].at, y) && test(all[k]); }).length;
      };
      var stats = el("div", "yr-stats");
      stats.appendChild(stat(Object.keys(chapters).length, "chapters read"));
      stats.appendChild(stat(Object.keys(books).length, "books opened"));
      stats.appendChild(stat(days, "days with reading"));
      stats.appendChild(stat(kept(marks, function (m) { return m.h; }), "verses highlighted"));
      stats.appendChild(stat(kept(marks, function (m) { return m.n; }) + kept(notes, function (m) { return m.n; }), "notes written"));
      stats.appendChild(stat(kept(words, function (w) { return w.s; }), "Greek and Hebrew words saved"));
      box.appendChild(stats);
      if (!days) {
        box.appendChild(el("p", "notice", "No dated reading for " + y + " in this browser yet. Read a chapter to the end and it will count here."));
        return;
      }
      box.appendChild(el("h2", null, "Month by month"));
      var chart = el("div", "yr-months"), top = Math.max.apply(null, months) || 1;
      months.forEach(function (n, i) {
        var col = el("div", "yr-month");
        var bar = el("span", "yr-bar");
        bar.style.height = Math.round(n * 100 / top) + "%";
        col.title = MONTHS[i] + ": " + n + " chapters";
        col.appendChild(el("span", "yr-n", n ? String(n) : ""));
        col.appendChild(bar);
        col.appendChild(el("span", "yr-m", MONTHS[i]));
        chart.appendChild(col);
      });
      box.appendChild(chart);
      box.appendChild(el("h2", null, "Where you read most"));
      var ol = el("ol", "yr-books");
      Object.keys(books).sort(function (a, b) { return books[b] - books[a] || order[a] - order[b]; }).slice(0, 5)
        .forEach(function (b) { ol.appendChild(el("li", null, names[b] + ": " + books[b] + " chapter" + (books[b] === 1 ? "" : "s"))); });
      box.appendChild(ol);
      var last = Object.keys(marks).filter(function (k) { return inYear(marks[k].at, y) && marks[k].h && marks[k].text; })
        .sort(function (a, b) { return marks[b].at - marks[a].at; })[0];
      if (last) {
        box.appendChild(el("h2", null, "A verse you highlighted"));
        var q = el("blockquote", "yr-verse", marks[last].text);
        box.appendChild(q);
        var p = last.split(".");
        box.appendChild(el("p", "fine", (names[p[0]] || p[0]) + " " + p[1] + ":" + p[2]));
      }
    }
    list.forEach(function (y) {
      var b = el("button", "tag-chip", y);
      b.type = "button";
      b.addEventListener("click", function () { draw(y); });
      pick.appendChild(b);
    });
    pick.hidden = list.length < 2;
    draw(String(now));
  })();
  // ---- Vote for the next language (/languages/vote/) ----------------------------
  (function () {
    var DATA = json("lv-data"), form = document.getElementById("lv-form");
    if (!DATA || !form) return;
    var pick = document.getElementById("lv-language"), review = document.getElementById("lv-review");
    var status = document.getElementById("lv-status"), listBox = document.getElementById("lv-list");
    var names = {};
    DATA.languages.slice().sort(function (a, b) { return a.name.localeCompare(b.name); }).forEach(function (l) {
      names[l.code] = l.name;
      var o = el("option", null, l.name);
      o.value = l.code;
      pick.appendChild(o);
    });
    var voter;
    try {
      voter = localStorage.getItem("owb.voter");
      if (!voter) {
        voter = Array.prototype.map.call(crypto.getRandomValues(new Uint8Array(16)), function (x) {
          return ("0" + x.toString(16)).slice(-2);
        }).join("");
        localStorage.setItem("owb.voter", voter);
      }
    } catch (e) { voter = null; }
    var account = null;
    try { account = JSON.parse(localStorage.getItem("owb.account") || "null"); } catch (e) { /* none */ }
    var token = account && account.token;
    if (!token) {
      review.disabled = true;
      document.getElementById("lv-signin").hidden = false;
    }
    function load() {
      fetch(DATA.api + "/api/languages/votes" + (voter ? "?voter=" + voter : "")).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      }).then(function (d) {
        listBox.textContent = "";
        var codes = Object.keys(d.votes).sort(function (a, b) { return d.votes[b] - d.votes[a] || (names[a] || "").localeCompare(names[b] || ""); });
        var top = d.votes[codes[0]] || 1;
        if (!codes.length) listBox.appendChild(el("li", "fine", "No votes yet. Be the first."));
        codes.forEach(function (c) {
          if (!names[c]) return;
          var li = el("li", "lv-row");
          li.appendChild(el("span", "lv-name", names[c]));
          var bar = el("span", "lv-bar");
          bar.style.width = Math.max(2, Math.round(d.votes[c] * 100 / top)) + "%";
          li.appendChild(bar);
          var r = d.reviewers[c] || 0;
          li.appendChild(el("span", "lv-n", d.votes[c] + (d.votes[c] === 1 ? " vote" : " votes") +
            (r ? ", " + r + (r === 1 ? " reviewer" : " reviewers") : "")));
          listBox.appendChild(li);
        });
        if (d.mine) {
          pick.value = d.mine.language;
          review.checked = d.mine.review;
          status.textContent = "Your vote: " + (names[d.mine.language] || d.mine.language) + ". Vote again to change it.";
        }
      }).catch(function () { listBox.textContent = ""; listBox.appendChild(el("li", "fine", "The votes couldn\u2019t be loaded just now.")); });
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (!voter) { status.textContent = "Voting needs this browser to keep a small note (local storage)."; return; }
      var headers = { "Content-Type": "application/json" };
      if (token) headers.Authorization = "Bearer " + token;
      fetch(DATA.api + "/api/languages/vote", { method: "POST", headers: headers,
        body: JSON.stringify({ language: pick.value, voter: voter, review: review.checked && !!token }) })
        .then(function (r) {
          if (!r.ok) throw new Error(r.status);
          status.textContent = "Thank you. Your vote for " + names[pick.value] + " is counted." +
            (review.checked ? " We will write to you when work on it begins." : "");
          load();
        }).catch(function () { status.textContent = "The vote couldn\u2019t be sent. Please try again."; });
    });
    load();
  })();
  // ---- Random verse (/random-verse/) -----------------------------------------
  (function () {
    var verses = json("rv-data"), button = document.getElementById("rv-next");
    if (!verses || !button) return;
    var text = document.getElementById("rv-text"), ref = document.getElementById("rv-ref"), at = -1;
    function next() {
      var n = Math.floor(Math.random() * (verses.length - 1));
      at = at >= 0 && n >= at ? n + 1 : n; // never the same verse twice running
      ref.textContent = verses[at][0];
      ref.href = verses[at][1];
      text.textContent = verses[at][2];
    }
    button.hidden = false;
    button.addEventListener("click", next);
    next();
  })();
  // ---- Bible stories (/stories/N/): larger text, remembered ------------------
  (function () {
    var story = document.getElementById("story"), button = document.getElementById("story-size");
    if (!story || !button) return;
    function set(on) {
      story.classList.toggle("story-large", on);
      button.setAttribute("aria-pressed", on ? "true" : "false");
    }
    try { set(localStorage.getItem("owb.storysize") === "large"); } catch (e) { /* private window */ }
    button.addEventListener("click", function () {
      var on = !story.classList.contains("story-large");
      set(on);
      try { localStorage.setItem("owb.storysize", on ? "large" : ""); } catch (e) { /* private window */ }
    });
  })();
})();
