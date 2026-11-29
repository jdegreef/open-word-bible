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

  // ---- Search by original word and grammar (/grammar/search/) -------------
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
})();
