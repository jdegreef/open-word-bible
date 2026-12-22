// Memorizing is not on this site: Open Word Bible is for reading and study,
// and Take Root is the app for learning verses by heart (OWBTakeRoot in
// web/site.js builds its links). What is left here:
//
// OWBMemoryCore, the spaced review schedule, which word review uses
// (/words/review/, web/more.js), and verse ids
// (tests/js/memorize.test.mjs).
//
// The memorize page (memorize_page in scripts/build_site.py): the verses a
// reader saved to memorize here before memorizing moved to Take Root
// (owb.memory, in this browser and with their account), each to open in
// Take Root in the wording they chose, or to take out of the list.
//
//   {"GAL.6.14": {"t": "But far be it from me ...",  the words as learned
//                 "lang": "en", "lv": "B",           language and level
//                 "r": "Galatians 6:14",               its name, as added
//                 "w": "Inclusive · Christ",          the wording, as named
//                 "st": "ai_draft",                   its review status
//                 "add": 1791760739987, ...,           when it was added
//                 "at": 1791760739987}}                the last change
//
// A verse taken out is kept as {at}, as it always was.
var OWBMemoryCore = (function () {
  "use strict";
  var DAY = 86400000;

  // The review schedule. A grade is 0 (missed it), 1 (nearly) or 2 (got
  // it). Missed: tomorrow; nearly: a little longer than last time; got it:
  // two days the first time, then more than twice as long each time.
  function startOfDay(ms) {
    var d = new Date(ms);
    d.setHours(4, 0, 0, 0);   // due from four in the morning, the reader's time
    return d.getTime();
  }
  function review(entry, grade, now) {
    var e = {}, k;
    for (k in entry) e[k] = entry[k];
    var iv = e.iv || 0;
    if (grade <= 0) iv = 1;
    else if (grade === 1) iv = Math.max(1, Math.round(iv * 1.2));
    else iv = iv ? Math.max(iv + 1, Math.round(iv * 2.2)) : 2;
    e.iv = iv;
    e.n = (e.n || 0) + 1;
    e.due = startOfDay(now + iv * DAY);
    e.at = now;
    return e;
  }

  // "GAL.6.14" or "GAL.6.14-16": {book, chapter, from, to}.
  var ID = /^([1-4A-Z]{3})\.(\d{1,3})\.(\d{1,3})(?:-(\d{1,3}))?$/;
  function parse(id) {
    var m = ID.exec(id || "");
    if (!m) return null;
    var from = +m[3], to = m[4] ? +m[4] : from;
    return to >= from ? { book: m[1], chapter: +m[2], from: from, to: to } : null;
  }

  return { DAY: DAY, startOfDay: startOfDay, review: review, parse: parse };
})();

// The memorize page: the verses saved here before, handed over to Take Root.
(function () {
  "use strict";
  if (typeof document === "undefined") return;
  var box = document.getElementById("memorize");
  if (!box) return;
  var C = OWBMemoryCore, KEY = "owb.memory";
  var data = JSON.parse(box.getAttribute("data-memorize"));
  var ui = JSON.parse(document.getElementById("memory-ui").textContent);
  var LANG = document.documentElement.lang;
  var list = box.querySelector(".memo-items");

  function all() {
    try {
      var v = JSON.parse(localStorage.getItem(KEY) || "null");
      return v && typeof v === "object" && !Array.isArray(v) ? v : {};
    } catch (e) { return {}; }
  }
  function remove(id) {
    var mine = all();
    mine[id] = { at: Date.now() };
    try { localStorage.setItem(KEY, JSON.stringify(mine)); } catch (e) { /* full or blocked */ }
    draw();
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function name(id) {
    var p = C.parse(id);
    return (data.names[p.book] || p.book) + " " + p.chapter + ":" + p.from + (p.to !== p.from ? "–" + p.to : "");
  }
  function href(id, e) {
    var p = C.parse(id);
    var base = (data.chapters[p.book] || "").replace("{c}", p.chapter);
    return base + "?level=" + (e.lv || "B") + (e.q ? "&" + e.q : "") + "#v" + p.from;
  }

  function draw() {
    var mine = all();
    var ids = Object.keys(mine).filter(function (id) { return mine[id] && mine[id].add && mine[id].t && C.parse(id); })
      .sort(function (a, b) { return mine[a].add - mine[b].add; });
    box.hidden = !ids.length;
    list.textContent = "";
    ids.forEach(function (id) {
      var e = mine[id], li = el("li", "memo-item");
      var ref = el("a", "memo-ref", name(id));
      ref.href = href(id, e);
      li.appendChild(ref);
      var text = el("p", "memo-item-text", e.t);
      text.lang = e.lang || LANG;
      li.appendChild(text);
      var facts = [];
      if (e.lv) facts.push(data.levels[e.lv] || e.lv);
      if (e.w) facts.push(e.w);
      if (facts.length) li.appendChild(el("p", "hint", facts.join(" · ")));
      var row = el("div", "memo-actions");
      var link = window.OWBTakeRoot && OWBTakeRoot.url(id, { text: e.t, name: name(id), lang: e.lang, level: e.lv,
                                                             wording: e.w, status: e.st }, location.origin + href(id, e));
      if (link) {
        var a = el("a", "copy-link memo-takeroot", ui.take_root + " ↗");
        a.href = link;
        a.target = "_blank";
        a.rel = "noopener";
        row.appendChild(a);
      }
      var del = el("button", "copy-link memo-remove", ui.remove);
      del.type = "button";
      del.addEventListener("click", function () {
        if (del.classList.contains("armed")) { remove(id); return; }
        del.classList.add("armed");
        del.textContent = ui.remove_confirm;
        setTimeout(function () { del.classList.remove("armed"); del.textContent = ui.remove; }, 4000);
      });
      row.appendChild(del);
      li.appendChild(row);
      list.appendChild(li);
    });
  }
  // The account's copy comes back on syncing (web/site.js).
  document.addEventListener("owb:synced", draw);
  draw();
})();
