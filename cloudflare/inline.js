// The comparison and search pages, sent with what their scripts would
// otherwise fetch first (worker.js runs before the files for them,
// wrangler.jsonc run_worker_first): the page as built, with the answer in a
// <script type="application/json"> that web/compare.js or web/search.js
// draws from at once. Without it a reader waits for the page, then its
// script, then the data the script asks for; with it, for the page alone.
// Anything amiss (a file missing, the API slow) sends the page as built,
// and the script fetches as before.
import { scriptData } from "./render.js";

const VERSE_ID = /^([1-3]?[A-Z]{2,3})\.(\d+)\.(\d+)$/;
// How long a search page waits for the API before it goes without the answer.
export const SEARCH_WAIT = 1500;

// JSON that can sit inside <script>: no "</script>" or "<!--" can form.
function blob(value) {
  return JSON.stringify(value).replace(/</g, "\\u003c");
}

function pick(object, keys) {
  const out = {};
  for (const k of keys) if (object && Object.prototype.hasOwnProperty.call(object, k)) out[k] = object[k];
  return out;
}

async function built(request, env) {
  const page = await env.ASSETS.fetch(request);
  const type = page.headers.get("Content-Type") || "";
  if (!page.ok || !type.startsWith("text/html")) return { page };
  return { page, html: await page.text() };
}

function send(page, html) {
  const headers = new Headers(page.headers);
  headers.delete("Content-Length");
  headers.delete("ETag");
  return new Response(html, { status: page.status, headers });
}

// The verse a comparison page shows: ?v=JHN.3.16, ?ref= in the same form,
// or with neither the page's own first verse. A ?ref= in words ("John
// 3:16") is left to compare.js.
function compareVerse(params, data) {
  const v = params.get("v"), ref = params.get("ref");
  if (v) return VERSE_ID.test(v) ? v : null;
  if (ref) return VERSE_ID.test(ref) ? ref : null;
  return data.start && VERSE_ID.test(data.start) ? data.start : null;
}

// What compare.js's show() fetches for one verse, cut to that verse (and
// the next, which its "Next" button looks for): each language's text of the
// sentences in them, and each Bible's two verses.
export async function compareData(env, data, vid, asset) {
  const [, code, chapterText, verseText] = VERSE_ID.exec(vid);
  const chapter = Number(chapterText), verse = Number(verseText);
  const after = `${code}.${chapter}.${verse + 1}`;
  const base = `/chapter-data/${code.toLowerCase()}/${chapter}`;
  const langs = data.lang === "en" ? ["en"] : [data.lang, "en"];
  const translated = ((data.chapters || {})[code] || []).indexOf(chapter) >= 0;
  const [scripts, editions] = await Promise.all([
    translated ? Promise.all(langs.map((lang) => asset(env, `${base}.${lang}.js`))) : [],
    asset(env, `/editions/${code}/${chapter}.json`, "json"),
  ]);
  const out = { vid, texts: {}, editions: {} };
  for (const script of scripts) {
    if (!script) continue;
    const lang = /OWB_TEXTS\["([a-z]+)"\]=/.exec(script);
    if (!lang) continue;
    const text = scriptData(script);
    const refs = text.refs || {};
    const ids = Object.keys(refs).filter((id) => refs[id].indexOf(vid) >= 0 || refs[id].indexOf(after) >= 0);
    out.texts[lang[1]] = { renderings: pick(text.renderings, ids), refs: pick(refs, ids),
                           decisions: pick(text.decisions, ids) };
  }
  // compare.js cannot tell a text that failed to come from no text.
  if (translated && !Object.keys(out.texts).length) return null;
  for (const [edition, verses] of Object.entries(editions || {})) {
    out.editions[edition] = pick(verses, [String(verse), String(verse + 1)]);
  }
  return out;
}

export async function comparePage(request, env, asset) {
  const { page, html } = await built(request, env);
  if (html === undefined) return page;
  const m = html.match(/<script type="application\/json" id="cmp-data">([\s\S]*?)<\/script>/);
  const at = html.indexOf('<div class="cmp" id="cmp">');
  if (!m || at < 0) return send(page, html);
  try {
    const data = JSON.parse(m[1]);
    const vid = compareVerse(new URL(request.url).searchParams, data);
    const answer = vid && (await compareData(env, data, vid, asset));
    if (!answer) return send(page, html);
    const tag = `<script type="application/json" id="cmp-inline">${blob(answer)}</script>\n`;
    return send(page, html.slice(0, at) + tag + html.slice(at));
  } catch {
    return send(page, html);
  }
}

// A search page with a search in its address (?q=): the answer search.js
// asks for first (all kinds, PER of each), from the API through the edge
// cache (worker.js search), if it comes within SEARCH_WAIT.
export async function searchPage(request, env, ctx, search, wait = SEARCH_WAIT) {
  const url = new URL(request.url);
  const q = (url.searchParams.get("q") || "").trim().slice(0, 200);
  const type = url.searchParams.get("type");
  if (!q || (type && type !== "all") || !env.OWB_API_KEY) return env.ASSETS.fetch(request);
  const lang = (/^\/([a-z]{2,3})\/search\/$/.exec(url.pathname) || [])[1] || "en";
  const ask = new Request(`${url.origin}/api/search/?${new URLSearchParams({ q, lang, per: "8" })}`,
                          { headers: request.headers });
  const pending = search(ask, env).catch(() => null);
  // Kept in the edge cache even when the page goes without it.
  if (ctx && ctx.waitUntil) ctx.waitUntil(pending);
  let timer;
  const late = new Promise((resolve) => { timer = setTimeout(() => resolve(null), wait); });
  const [{ page, html }, answer] = await Promise.all([built(request, env),
                                                       Promise.race([pending, late]).finally(() => clearTimeout(timer))]);
  if (html === undefined) return page;
  const at = html.indexOf('<div class="search-layout" id="search-results"');
  if (!answer || !answer.ok || at < 0) return send(page, html);
  try {
    const body = JSON.parse(await answer.clone().text());
    const tag = `<script type="application/json" id="search-answer">${blob(body)}</script>\n`;
    return send(page, html.slice(0, at) + tag + html.slice(at));
  } catch {
    return send(page, html);
  }
}
