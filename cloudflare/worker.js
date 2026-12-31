// openwordbible.org on Cloudflare: the built site (site/) is served as it
// is, and this Worker answers only what no file does (wrangler.jsonc): the
// pages the static site has no room for, drawn from the files it already
// has (cloudflare/render.js, build_site.py WORKER_PAGES):
//
//   /<book>/<chapter>/<verse>/            a verse's page, in every language
//   /<lang>/<book>/<chapter>/<verse>/     it is in
//   /<book>/<chapter>/literal/ and        a chapter at the Literal or
//   /<book>/<chapter>/readable/           Readable level, in each language
//                                         it is wholly in
//
// and /oembed?url=<a verse page>, the oEmbed answer that lets sites which
// read oEmbed (WordPress, Ghost, Discourse...) embed a verse from its link:
// a blockquote that web/embed.js fills, as on /embed/.
//
// /api/search/ is the API's search (OWB_API_URL) through Cloudflare's cache:
// the same search asked again within SEARCH_TTL, anywhere near the same
// edge, is answered there, and the site's pages ask here rather than the
// API (build_site.search_source). A deploy starts afresh.
//
// /compare/ and /search/ (run_worker_first) are their built pages with the
// data their scripts fetch first already in them (inline.js).
//
// Everything else, and a page that does not exist, goes on to the site's
// 404 page as before. The verses with a page of their own built (the verses
// of the day, and in English every verse with a footnoted question of
// meaning) are files, so they never reach here.
import { comparePage, searchPage } from "./inline.js";
import { esc, levelPage, pageNotes, plain, render, scriptData, versePage } from "./render.js";

const COMPARE = /^(\/(?:[a-z]{2,3}\/)?)compare\/([0-9a-z]{3})\/(\d+)\/(\d+)\/?$/;
const BOOK_NAME = /^(\/(?:[a-z]{2,3}\/)?)?\/?([0-9A-Za-z-]+)\/(.*)$/;
const COMPARE_PAGE = /^\/(?:[a-z]{2,3}\/)?compare\/$/;
const SEARCH_PAGE = /^\/(?:[a-z]{2,3}\/)?search\/$/;
const PAGE = /^\/(?:([a-z]{2,3})\/)?([0-9a-z]{3})\/(\d+)\/(?:(\d+)|(literal|readable))\/$/;

// What is the same for every request of a deploy, kept while this copy of
// the Worker runs (a deploy starts new ones).
const kept = new Map();

async function asset(env, path, as) {
  const response = await env.ASSETS.fetch(new Request(`https://assets.local${path}`));
  if (!response.ok) return null;
  return as === "json" ? response.json() : response.text();
}

function keep(env, path, as) {
  if (!kept.has(path)) {
    kept.set(path, asset(env, path, as).then((value) => {
      if (value === null) kept.delete(path);
      return value;
    }));
  }
  return kept.get(path);
}

async function headers(env) {
  const own = (await keep(env, "/_worker/headers.json", "json")) || [];
  const out = new Headers(own);
  out.set("Content-Type", "text/html; charset=utf-8");
  out.set("Cache-Control", "public, max-age=0, must-revalidate");
  return out;
}

async function draw(env, m) {
  const [, prefix, slug, chapterText, verseText, levelName] = m;
  const meta = await keep(env, "/_worker/meta.json", "json");
  if (!meta) return null;
  const lang = prefix || "en";
  if (prefix === "en" || !meta.languages.includes(lang)) return null;
  const book = slug.toUpperCase();
  const chapter = Number(chapterText);
  const [words, shell] = await Promise.all([keep(env, `/_worker/${lang}.json`, "json"),
                                            keep(env, `/_worker/shell-${lang}.html`, "text")]);
  if (!words || !shell || !(book in words.books) || !words.chapters[`${book}.${chapter}`]) return null;
  const base = `/${slug}/${chapter}`;
  if (levelName) {
    const level = Object.keys(meta.levelPaths).find((code) => meta.levelPaths[code] === levelName);
    const verses = await asset(env, `/verses/${book}/${chapter}.json`, "json");
    return verses && levelPage({ meta, words, shell, verses, lang, book, chapter, level });
  }
  const editionLangs = meta.editions.map(([, , elang]) => elang);
  const [shared, texts, page, editions] = await Promise.all([
    asset(env, `/chapter-data${base}.js`, "text"),
    asset(env, `/chapter-data${base}.${lang}.js`, "text"),
    asset(env, `${lang === "en" ? "" : `/${lang}`}${base}/`, "text"),
    editionLangs.includes(lang) ? asset(env, `/editions/${book}/${chapter}.json`, "json") : null]);
  if (!shared || !texts || !page) return null;
  return versePage({ meta, words, shell, shared: scriptData(shared), texts: scriptData(texts),
                     notes: pageNotes(page), editions, lang, vid: `${book}.${chapter}.${Number(verseText)}` });
}

// Cloudflare's cache at the edge, where there is one (not in the tests'
// harness). A drawn page is kept there under its URL and the build that drew
// it (meta.json "build"), so each page is drawn once a deploy, not once a
// visitor, and a new deploy starts afresh. Browsers still revalidate.
const EDGE_TTL = 7 * 24 * 3600;

async function cached(request, env, m) {
  const cache = globalThis.caches && globalThis.caches.default;
  const meta = await keep(env, "/_worker/meta.json", "json");
  if (!cache || !meta || !meta.build) return draw(env, m);
  const key = new URL(request.url);
  key.search = "";
  key.searchParams.set("build", meta.build);
  const hit = await cache.match(key.toString());
  if (hit) return hit.text();
  const html = await draw(env, m);
  if (html) {
    const stored = new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8",
                                                   "Cache-Control": `public, max-age=${EDGE_TTL}` } });
    await cache.put(key.toString(), stored);
  }
  return html;
}

// ---- oEmbed (/oembed?url=https://openwordbible.org/jhn/3/16/) ----------------
const OEMBED_WIDTH = 550;

export async function oembed(env, request) {
  const params = new URL(request.url).searchParams;
  const json = (body, status = 200) => new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Access-Control-Allow-Origin": "*",
                       "Cache-Control": "public, max-age=86400" } });
  if ((params.get("format") || "json") !== "json") return new Response("Only JSON", { status: 501 });
  let target;
  try { target = new URL(params.get("url") || ""); } catch { return json({ error: "no url" }, 404); }
  const self = new URL(request.url);
  const m = PAGE.exec(target.pathname);
  if (target.host.replace(/^www\./, "") !== self.host.replace(/^www\./, "") || !m || !m[4]) {
    return json({ error: "not a verse page" }, 404);
  }
  const [, prefix, slug, chapterText, verseText] = m;
  const lang = prefix || "en", book = slug.toUpperCase(), verse = Number(verseText);
  const [verses, words] = await Promise.all([asset(env, `/verses/${book}/${Number(chapterText)}.json`, "json"),
                                             keep(env, `/_worker/${lang}.json`, "json")]);
  const levels = verses && verses.v && verses.v[verse] && (verses.v[verse][lang] || verses.v[verse].en);
  if (!levels) return json({ error: "not translated yet" }, 404);
  const name = `${(words && words.books[book]) || book} ${Number(chapterText)}:${verse}`;
  const text = plain(render(levels.B || levels.L || levels.R));
  const width = Math.min(Number(params.get("maxwidth")) || OEMBED_WIDTH, OEMBED_WIDTH);
  const origin = `${self.protocol}//${self.host}`;
  const html = `<blockquote class="owb-verse" data-ref="${book}.${Number(chapterText)}.${verse}"` +
    (lang === "en" ? "" : ` data-lang="${lang}"`) + `><p>${esc(text)}</p>` +
    `<footer><a href="${esc(target.href)}">${esc(name)}</a> · Open Word Bible</footer></blockquote>` +
    `<script src="${origin}/embed.js" async></script>`;
  return json({ type: "rich", version: "1.0", title: name, provider_name: "Open Word Bible",
                provider_url: `${origin}/`, html, width, height: null, cache_age: 86400 });
}

// ---- Search through the edge cache (/api/search/?q=...) ------------------------
const SEARCH_TTL = 3600;

export async function search(request, env) {
  const meta = await keep(env, "/_worker/meta.json", "json");
  if (!meta || !meta.api) return new Response("No API", { status: 503 });
  const asked = new URL(request.url);
  // One key for one search: parameters in order, the query trimmed.
  const params = [...asked.searchParams.entries()].map(([k, v]) => [k, k === "q" ? v.trim().replace(/\s+/g, " ") : v])
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const query = new URLSearchParams(params).toString();
  const cache = globalThis.caches && globalThis.caches.default;
  const key = `${asked.origin}/api/search/?${query}&build=${meta.build || ""}`;
  if (cache) {
    const hit = await cache.match(key);
    if (hit) return hit;
  }
  const upstream = `${meta.api}/api/search/?${query}`;
  // The Worker asks with one of our own keys (OWB_API_KEY, a secret; the
  // API's OWB_API_KEYS), and says which visitor is asking, so the API
  // counts searches by visitor (backend api.views.SearchThrottle). Without
  // the key the browser is sent to the API itself, as before.
  if (!env.OWB_API_KEY) return Response.redirect(upstream, 307);
  const headers = { Accept: "application/json", "X-OWB-Key": env.OWB_API_KEY,
                    "X-OWB-Client": request.headers.get("CF-Connecting-IP") || "" };
  const answer = await fetch(upstream, { headers });
  const body = await answer.text();
  const response = new Response(body, { status: answer.status, headers: {
    "Content-Type": answer.headers.get("Content-Type") || "application/json",
    "Cache-Control": answer.ok ? `public, max-age=${SEARCH_TTL}` : "no-store" } });
  if (cache && answer.ok) await cache.put(key, response.clone());
  return response;
}

export default {
  async fetch(request, env, ctx) {
    const path = new URL(request.url).pathname;
    if (path === "/oembed" || path === "/oembed/") return oembed(env, request);
    if (path === "/api/search/" && request.method === "GET") return search(request, env);
    if (request.method === "GET" && COMPARE_PAGE.test(path)) return comparePage(request, env, asset);
    if (request.method === "GET" && SEARCH_PAGE.test(path)) return searchPage(request, env, ctx, search);
    // /jhn/3/16 is /jhn/3/16/, as html_handling has it for files.
    if (!path.endsWith("/") && PAGE.test(`${path}/`)) {
      const to = new URL(request.url);
      to.pathname = `${path}/`;
      return Response.redirect(to.toString(), 301);
    }
    // /compare/jhn/3/16/ is the comparison of John 3:16 (/compare/?ref=JHN.3.16).
    const cmp = COMPARE.exec(path);
    if (cmp) {
      const to = new URL(request.url);
      to.pathname = `${cmp[1] || "/"}compare/`;
      to.search = `?ref=${cmp[2].toUpperCase()}.${Number(cmp[3])}.${Number(cmp[4])}`;
      return Response.redirect(to.toString(), 301);
    }
    // A readable book address, /john/3/16/ or /es/JHN/3/, goes to the book's
    // code (meta.json "slugs", scripts/book_redirects.py). Render has rules for the main names.
    const named = BOOK_NAME.exec(path);
    if (named) {
      const meta = await keep(env, "/_worker/meta.json", "json");
      const code = meta && meta.slugs && Object.prototype.hasOwnProperty.call(meta.slugs, named[2]) && meta.slugs[named[2]];
      if (code) {
        const to = new URL(request.url);
        to.pathname = `${named[1] || "/"}${code.toLowerCase()}/${named[3]}`;
        return Response.redirect(to.toString(), 301);
      }
    }
    const m = PAGE.exec(path);
    if (m && (request.method === "GET" || request.method === "HEAD")) {
      const html = await cached(request, env, m);
      if (html) return new Response(request.method === "HEAD" ? null : html, { headers: await headers(env) });
    }
    return env.ASSETS.fetch(request);
  },
};
