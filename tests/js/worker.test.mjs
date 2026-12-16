// cloudflare/render.js, the Worker's copy of the build's rules, against the
// answers owb/markup.py gives (tests/markup_vectors.json). Whole pages are
// held to the build's by tests/test_worker.py.
// Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import * as R from "../../cloudflare/render.js";

const ROOT = new URL("../../", import.meta.url).pathname;
const VECTORS = JSON.parse(readFileSync(join(ROOT, "tests/markup_vectors.json"), "utf-8"));

test("the settings and defaults match owb/markup.py's", () => {
  assert.deepEqual(R.SETTINGS, VECTORS.settings);
  assert.deepEqual(R.DEFAULTS, VECTORS.defaults);
});

for (const c of VECTORS.cases) {
  // The Worker draws every setting at its default.
  if (Object.keys(c.settings).length) continue;
  test(c.name, () => {
    assert.equal(R.render(c.text), c.rendered);
    if (c.verses) assert.deepEqual(R.splitVerses(c.rendered), c.verses);
  });
}

for (const c of VECTORS.differences) {
  // Where the reader's copy differs from Python's, the Worker's is Python's.
  if (c.kind !== "split") continue;
  test(`as Python splits: ${c.name}`, () => {
    assert.deepEqual(R.splitVerses(c.text), c.python);
  });
}

test("plain text runs a verse's lines together", () => {
  assert.equal(R.plain("The {{divine_name:LORD|Yahweh}} is my shepherd; \\q I shall not want."),
               "The LORD is my shepherd; I shall not want.");
  // Spaces inside are kept, as build_site.plain keeps them.
  assert.equal(R.plain(" mon berger\u202f; jamais "), "mon berger\u202f; jamais");
});

test("escapes as html.escape does", () => {
  assert.equal(R.esc(`a & <b> "c" 'd'`), "a &amp; &lt;b&gt; &quot;c&quot; &#x27;d&#x27;");
  assert.equal(R.esc(`"c" & <d>`, false), `"c" &amp; &lt;d&gt;`);
});

const META = { wide: [[0x4e00, 0x9fff]], rtl: ["ar", "fa", "hbo", "he"], digits: { fa: "۰۱۲۳۴۵۶۷۸۹" } };

test("shorten keeps text that fits and cuts the rest at a sentence or a word", () => {
  assert.equal(R.shorten(META, "John 3:16: For God so loved the world."), "John 3:16: For God so loved the world.");
  const long = "One two three. " + "word ".repeat(40);
  // build_site.shorten gives the same three answers.
  assert.equal(R.shorten(META, long, 40), "One two three. word word word word…");
  assert.equal(R.shorten(META, "First sentence here. Second sentence that runs on and on and on.", 40),
               "First sentence here.");
  // A Chinese character is two wide.
  assert.equal(R.shorten(META, "神".repeat(30), 21), "神".repeat(10) + "…");
});

test("an element in a language written the other way gets its own dir", () => {
  assert.equal(R.isolateDirections(META, '<p lang="hbo">x</p><p lang="en">y</p>', "ltr"),
               '<p lang="hbo" dir="rtl">x</p><p lang="en">y</p>');
  assert.equal(R.isolateDirections(META, '<p lang="en">y</p>', "rtl"), '<p lang="en" dir="ltr">y</p>');
  assert.equal(R.isolateDirections(META, '<p lang="hbo" dir="rtl">x</p>', "ltr"), '<p lang="hbo" dir="rtl">x</p>');
});

test("numbers are in the digits of the language they are in", () => {
  assert.equal(R.localizeDigits(META, '<p>3:16 <span lang="en">3:16</span> G2316 &#8212;</p>', "fa"),
               '<p>۳:۱۶ <span lang="en">3:16</span> G2316 &#8212;</p>');
  assert.equal(R.localizeDigits(META, "<script>var a = 1;</script>12", "fa"), "<script>var a = 1;</script>۱۲");
});

test("the data scripts and a chapter page's notes read as JSON", () => {
  assert.deepEqual(R.scriptData('window.OWB_CHAPTER={"a":"<\\/b>"};\n'), { a: "</b>" });
  assert.deepEqual(R.scriptData('window.OWB_TEXTS=window.OWB_TEXTS||{};window.OWB_TEXTS["es"]={"x":1};\n'), { x: 1 });
  assert.deepEqual(R.pageNotes('<script type="application/json" id="owb-data">{"notes":{"r":{"d":{"reason":"y"}}}}</script>'),
                   { r: { d: { reason: "y" } } });
});

test("oEmbed answers a verse page's link with a blockquote embed.js fills", async () => {
  const { oembed } = await import("../../cloudflare/worker.js");
  const files = {
    "/verses/JHN/3.json": { v: { 16: { en: { B: "For God so loved {{divine_name:the LORD|Yahweh}}'s world." } } } },
    "/_worker/en.json": { books: { JHN: "John" } },
  };
  const env = { ASSETS: { fetch: async (req) => {
    const path = new URL(req.url).pathname;
    return path in files ? new Response(JSON.stringify(files[path])) : new Response("", { status: 404 });
  } } };
  const ask = (target) => oembed(env, new Request(`https://openwordbible.org/oembed?url=${encodeURIComponent(target)}`));
  const r = await ask("https://openwordbible.org/jhn/3/16/");
  assert.equal(r.status, 200);
  const body = await r.json();
  assert.equal(body.type, "rich");
  assert.equal(body.title, "John 3:16");
  assert.match(body.html, /data-ref="JHN\.3\.16"/);
  assert.match(body.html, /the LORD&#x27;s world/);
  assert.match(body.html, /src="https:\/\/openwordbible\.org\/embed\.js"/);
  assert.equal((await ask("https://openwordbible.org/jhn/3/")).status, 404);
  assert.equal((await ask("https://example.com/jhn/3/16/")).status, 404);
});

test("a search is asked of the API once, then answered from the edge cache", async () => {
  const { search } = await import("../../cloudflare/worker.js");
  const store = new Map();
  globalThis.caches = { default: {
    match: async (key) => (store.has(key) ? store.get(key).clone() : undefined),
    put: async (key, response) => { store.set(key, response); },
  } };
  const asked = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    asked.push([url, init.headers]);
    return new Response(JSON.stringify({ results: [1] }), { headers: { "Content-Type": "application/json" } });
  };
  try {
    const env = { OWB_API_KEY: "k", ASSETS: { fetch: async () =>
      new Response(JSON.stringify({ build: "b1", api: "https://api.example" })) } };
    const ask = (qs) => search(new Request(`https://openwordbible.org/api/search/?${qs}`,
                                           { headers: { "CF-Connecting-IP": "203.0.113.9" } }), env);
    assert.deepEqual(await (await ask("q=love&lang=en")).json(), { results: [1] });
    // The same search in another order, with other spacing.
    const again = await ask("lang=en&q=%20love%20");
    assert.equal(again.status, 200);
    assert.equal(asked.length, 1);
    assert.equal(asked[0][0], "https://api.example/api/search/?lang=en&q=love");
    assert.equal(asked[0][1]["X-OWB-Key"], "k");
    assert.equal(asked[0][1]["X-OWB-Client"], "203.0.113.9");
    await ask("q=light&lang=en");
    assert.equal(asked.length, 2);
    // Without the key the browser goes to the API itself.
    const sent = await search(new Request("https://openwordbible.org/api/search/?q=x"),
                              { ...env, OWB_API_KEY: "" });
    assert.equal(sent.status, 307);
    assert.equal(sent.headers.get("Location"), "https://api.example/api/search/?q=x");
  } finally {
    globalThis.fetch = realFetch;
    delete globalThis.caches;
  }
});

// ---- Pages sent with their first data (cloudflare/inline.js) ----------------

function assets(files) {
  return { fetch: async (req) => {
    const path = new URL(req.url).pathname;
    if (!(path in files)) return new Response("", { status: 404 });
    const [body, type] = files[path];
    return new Response(body, { headers: { "Content-Type": type, ETag: '"x"' } });
  } };
}

const CMP_PAGE = '<html><script type="application/json" id="cmp-data">' +
  JSON.stringify({ lang: "en", start: "JHN.3.16", chapters: { JHN: [3] } }) +
  '</script>\n<div class="cmp" id="cmp"></div></html>';
const TEXT = 'window.OWB_TEXTS=window.OWB_TEXTS||{};window.OWB_TEXTS["en"]=' + JSON.stringify({
  renderings: { a: { B: "For God </script> loved" }, b: { B: "next" }, c: { B: "far" } },
  refs: { a: ["JHN.3.16"], b: ["JHN.3.17"], c: ["JHN.3.20"] },
  decisions: { a: [{ id: "d1" }] } }) + ";\n";

function inlined(html, id) {
  const m = html.match(new RegExp(`<script type="application/json" id="${id}">([\\s\\S]*?)</script>`));
  return m && JSON.parse(m[1]);
}

test("a comparison page comes with its verse's text and Bibles", async () => {
  const { comparePage } = await import("../../cloudflare/inline.js");
  const env = { ASSETS: assets({
    "/compare/": [CMP_PAGE, "text/html; charset=utf-8"],
    "/chapter-data/jhn/3.en.js": [TEXT, "text/javascript"],
    "/editions/JHN/3.json": [JSON.stringify({ kjv: { 15: "x", 16: "For God so", 17: "For God sent" } }), "application/json"],
  }) };
  const asset = async (e, path, as) => {
    const r = await e.ASSETS.fetch(new Request(`https://assets.local${path}`));
    return r.ok ? (as === "json" ? r.json() : r.text()) : null;
  };
  const r = await comparePage(new Request("https://openwordbible.org/compare/?v=JHN.3.16"), env, asset);
  const html = await r.text();
  assert.equal(r.headers.get("ETag"), null);
  assert.ok(!html.includes("</script> loved"), "the text cannot close the script element");
  const data = inlined(html, "cmp-inline");
  assert.equal(data.vid, "JHN.3.16");
  // This verse's sentences and the next's, nothing else.
  assert.deepEqual(Object.keys(data.texts.en.renderings), ["a", "b"]);
  assert.equal(data.texts.en.renderings.a.B, "For God </script> loved");
  assert.deepEqual(data.texts.en.decisions, { a: [{ id: "d1" }] });
  assert.deepEqual(data.editions, { kjv: { 16: "For God so", 17: "For God sent" } });
  assert.ok(html.indexOf('id="cmp-inline"') < html.indexOf('id="cmp"'));
  // No verse in the address: the page's own first verse.
  assert.equal(inlined(await (await comparePage(new Request("https://openwordbible.org/compare/"), env, asset)).text(),
                       "cmp-inline").vid, "JHN.3.16");
  // A reference in words is left to compare.js.
  const words = await (await comparePage(new Request("https://openwordbible.org/compare/?ref=John%203:16"), env, asset)).text();
  assert.equal(inlined(words, "cmp-inline"), null);
  assert.ok(words.includes('id="cmp-data"'));
});

test("a search page comes with its answer when the API is quick, and without it when not", async () => {
  const { searchPage } = await import("../../cloudflare/inline.js");
  const page = '<html><div class="search-layout" id="search-results" hidden></div></html>';
  const env = { OWB_API_KEY: "k", ASSETS: assets({ "/search/": [page, "text/html"], "/es/search/": [page, "text/html"] }) };
  const asked = [];
  const quick = async (req) => {
    asked.push(new URL(req.url).search);
    return new Response(JSON.stringify({ query: "love", results: ["<b>"] }), { headers: { "Content-Type": "application/json" } });
  };
  const html = await (await searchPage(new Request("https://openwordbible.org/search/?q=%20love%20"), env, null, quick)).text();
  assert.deepEqual(inlined(html, "search-answer"), { query: "love", results: ["<b>"] });
  assert.equal(asked[0], "?q=love&lang=en&per=8");
  await searchPage(new Request("https://openwordbible.org/es/search/?q=amor"), env, null, quick);
  assert.equal(asked[1], "?q=amor&lang=es&per=8");
  // Another kind, or no search, is the page as built.
  const kind = await (await searchPage(new Request("https://openwordbible.org/search/?q=love&type=n"), env, null, quick)).text();
  assert.equal(kind, page);
  assert.equal(asked.length, 2);
  // An API slower than the wait: the page goes without, the answer is still kept.
  const kept = [];
  const slow = () => new Promise((resolve) => setTimeout(() => resolve(new Response("{}")), 50));
  const ctx = { waitUntil: (p) => kept.push(p) };
  const late = await (await searchPage(new Request("https://openwordbible.org/search/?q=love"), env, ctx, slow, 5)).text();
  assert.equal(inlined(late, "search-answer"), null);
  assert.equal(kept.length, 1);
  await Promise.all(kept);
});
