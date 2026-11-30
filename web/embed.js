// Open Word Bible on other sites (/embed/), one script for both:
//
//   <blockquote class="owb-verse" data-ref="JHN.3.16-17">...</blockquote>
//   <script src="https://openwordbible.org/embed.js" async></script>
//
// fills each such blockquote with the verses (data-level L, B or R; data-lang
// one of our languages, English when a verse is not in it yet), and
//
//   <script src="https://openwordbible.org/embed.js" data-tag async></script>
//
// also turns references in the page's text ("John 3:16", "Rom 8:28-30") into
// links to the verses, previewed when pointed at or focused. Text comes from
// /verses/<BOOK>/<chapter>.json (CORS open, see /developers/). The build
// fills in BOOKS: [code, url slug, English name, other names]. Served at a
// fixed URL, so it is kept briefly, not a year.
(function () {
  "use strict";
  var BOOKS = /*BOOKS*/[];
  var me = document.currentScript || document.querySelector('script[src*="/embed.js"]');
  if (!me || window.OWBEmbed) return;
  var ORIGIN = new URL(me.src, location.href).origin;
  var byCode = {}, byName = {};
  BOOKS.forEach(function (b) {
    byCode[b[0]] = b;
    [b[2]].concat(b[3]).forEach(function (n) { byName[n.toLowerCase().replace(/\.$/, "")] = b[0]; });
  });

  var chapters = {};
  function chapter(book, c) {
    var key = book + "." + c;
    if (!chapters[key]) {
      chapters[key] = fetch(ORIGIN + "/verses/" + book + "/" + c + ".json").then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      });
      chapters[key].catch(function () { delete chapters[key]; });
    }
    return chapters[key];
  }
  // Rendering text as the reader shows it at the default settings, on one
  // line (web/markup.js render, with poetry lines read as spaces).
  var DEFAULT_SECOND = { deity_pronoun: 1 };
  function plain(text) {
    return text.replace(/\{\{([a-z_]+):([^{}]*)\}\}/g, function (_, name, opts) {
      var o = opts.split("|");
      return o[DEFAULT_SECOND[name] || 0] || o[0];
    }).replace(/\\v \d+ ?/g, "").replace(/ ?\\q ?/g, " ").replace(/\s+/g, " ").trim();
  }
  function parse(ref) {
    // "JHN.3.16", "JHN.3.16-18"
    var m = /^([0-9A-Z]{3})\.(\d+)\.(\d+)(?:-(\d+))?$/.exec(ref || "");
    if (!m || !byCode[m[1]]) return null;
    return { book: m[1], chapter: +m[2], from: +m[3], to: +(m[4] || m[3]) };
  }
  function label(r) {
    return byCode[r.book][2] + " " + r.chapter + ":" + r.from + (r.to > r.from ? "-" + r.to : "");
  }
  function href(r) {
    return ORIGIN + "/" + byCode[r.book][1] + "/" + r.chapter + "/#v" + r.from;
  }
  // [[verse, text]] for a reference, or null when none of it is ours yet.
  function verses(r, level, lang) {
    return chapter(r.book, r.chapter).then(function (data) {
      var out = [];
      for (var v = r.from; v <= r.to; v++) {
        var langs = data.v && data.v[v];
        if (!langs) continue;
        var t = langs[lang] || langs.en;
        if (t) out.push([v, plain(t[level] || t.B)]);
      }
      return out.length ? out : null;
    });
  }

  var styled = false;
  function style() {
    // data-no-style: the page styles .owb-verse and .owb-pop itself (ours
    // does, in style.css, as its policy allows no <style> elements).
    if (styled || me.hasAttribute("data-no-style")) return;
    styled = true;
    var s = document.createElement("style");
    s.textContent =
      ".owb-verse{margin:1em 0;padding:.8em 1em;border-left:4px solid #3f3d9a;background:rgba(63,61,154,.06);" +
      "font:inherit;line-height:1.55}.owb-verse sup{font-size:.7em;opacity:.7;margin-right:.15em}" +
      ".owb-verse footer{margin-top:.5em;font-size:.85em}.owb-verse footer a{color:inherit}" +
      ".owb-pop{position:absolute;z-index:2147483000;max-width:min(360px,90vw);padding:10px 12px;border-radius:8px;" +
      "background:#fff;color:#221c15;box-shadow:0 6px 24px rgba(0,0,0,.18);font:14px/1.5 system-ui,sans-serif}" +
      ".owb-pop b{display:block;margin-bottom:2px}.owb-pop small{display:block;margin-top:6px;opacity:.7}";
    document.head.appendChild(s);
  }
  function text(tag, t) {
    var e = document.createElement(tag);
    if (t != null) e.textContent = t;
    return e;
  }

  // ---- Verse embeds -----------------------------------------------------------
  function fill(box) {
    var r = parse(box.getAttribute("data-ref"));
    if (!r || box.getAttribute("data-owb-done")) return;
    box.setAttribute("data-owb-done", "1");
    var level = box.getAttribute("data-level") || "B", lang = box.getAttribute("data-lang") || "en";
    verses(r, level, lang).then(function (vs) {
      if (!vs) return;
      style();
      box.textContent = "";
      var p = text("p");
      p.style.margin = "0";
      vs.forEach(function (x, i) {
        if (vs.length > 1) p.appendChild(text("sup", String(x[0])));
        p.appendChild(document.createTextNode(x[1] + (i < vs.length - 1 ? " " : "")));
      });
      box.appendChild(p);
      var foot = text("footer"), a = text("a", label(r));
      a.href = href(r);
      foot.appendChild(a);
      foot.appendChild(document.createTextNode(" · Open Word Bible"));
      box.appendChild(foot);
    }).catch(function () { /* the fallback text stays */ });
  }

  // ---- Reference tagger -------------------------------------------------------
  var SKIP = /^(A|SCRIPT|STYLE|TEXTAREA|INPUT|SELECT|BUTTON|CODE|PRE|NOSCRIPT|SVG)$/;
  var names = Object.keys(byName).sort(function (a, b) { return b.length - a.length; })
    .map(function (n) { return n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s+"); });
  var REF = names.length && new RegExp("\\b(" + names.join("|") + ")\\.?\\s+(\\d{1,3}):(\\d{1,3})(?:\\s*[-\u2013]\\s*(\\d{1,3}))?\\b", "gi");
  var HAS_REF = REF && new RegExp(REF.source, "i");

  function tag(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        for (var p = n.parentNode; p && p !== root.parentNode; p = p.parentNode) {
          if (p.nodeType === 1 && (SKIP.test(p.nodeName.toUpperCase()) || p.isContentEditable ||
              (p.classList && (p.classList.contains("owb-verse") || p.classList.contains("owb-pop") ||
                               p.classList.contains("owb-no-tag"))))) return NodeFilter.FILTER_REJECT;
        }
        return HAS_REF.test(n.data) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      },
    });
    var nodes = [];
    for (var n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n);
    nodes.forEach(function (node) {
      var frag = document.createDocumentFragment(), last = 0, m, s = node.data;
      REF.lastIndex = 0;
      while ((m = REF.exec(s))) {
        var code = byName[m[1].toLowerCase().replace(/\s+/g, " ")];
        var r = code && { book: code, chapter: +m[2], from: +m[3], to: Math.max(+m[3], +(m[4] || m[3])) };
        if (!r) continue;
        frag.appendChild(document.createTextNode(s.slice(last, m.index)));
        var a = text("a", m[0]);
        a.href = href(r);
        a.className = "owb-ref";
        a.setAttribute("data-ref", r.book + "." + r.chapter + "." + r.from + (r.to > r.from ? "-" + r.to : ""));
        frag.appendChild(a);
        last = m.index + m[0].length;
      }
      if (!last) return;
      frag.appendChild(document.createTextNode(s.slice(last)));
      node.parentNode.replaceChild(frag, node);
    });
  }

  var pop = null, hideTimer = 0;
  function hide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(function () { if (pop) { pop.remove(); pop = null; } }, 200);
  }
  function show(a) {
    clearTimeout(hideTimer);
    var r = parse(a.getAttribute("data-ref"));
    if (!r) return;
    style();
    if (pop) pop.remove();
    pop = text("div");
    pop.className = "owb-pop";
    pop.setAttribute("role", "tooltip");
    pop.appendChild(text("b", label(r)));
    var body = text("span", "\u2026");
    pop.appendChild(body);
    pop.appendChild(text("small", "Open Word Bible"));
    pop.addEventListener("mouseenter", function () { clearTimeout(hideTimer); });
    pop.addEventListener("mouseleave", hide);
    document.body.appendChild(pop);
    var box = a.getBoundingClientRect();
    pop.style.left = Math.max(8, Math.min(box.left + scrollX, scrollX + document.documentElement.clientWidth - 370)) + "px";
    pop.style.top = (box.bottom + scrollY + 6) + "px";
    var mine = pop;
    verses(r, "B", "en").then(function (vs) {
      body.textContent = vs ? vs.map(function (x) { return x[1]; }).join(" ") : "Not translated yet.";
    }).catch(function () { if (mine === pop) body.textContent = "Could not load the verse."; });
  }

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll("blockquote.owb-verse[data-ref]"), fill);
    if (me.hasAttribute("data-tag") && REF) {
      tag(document.body);
      document.addEventListener("mouseover", function (e) {
        var a = e.target.closest && e.target.closest("a.owb-ref");
        if (a) show(a);
      });
      document.addEventListener("mouseout", function (e) {
        if (e.target.closest && e.target.closest("a.owb-ref")) hide();
      });
      document.addEventListener("focusin", function (e) {
        if (e.target.matches && e.target.matches("a.owb-ref")) show(e.target);
      });
      document.addEventListener("focusout", function (e) {
        if (e.target.matches && e.target.matches("a.owb-ref")) hide();
      });
    }
  }
  window.OWBEmbed = { fill: fill, tag: tag, parse: parse };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
