# Serving openwordbible.org from Cloudflare

The reader site is static: `scripts/build_site.py` writes `site/`. CI builds
it on every push to main anyway (`.github/workflows/ci.yml`, about 26
minutes, free for a public repository). Render built it a second time for
each deploy (about 29 minutes, billed as pipeline minutes, inside an 8 GB
build limit) and billed the bandwidth. Deploying CI's build to Cloudflare
Workers static assets ends both bills: assets are served without request or
bandwidth charges.

What is in the repository:

- `cloudflare/wrangler.jsonc`: an assets-only Worker named
  `open-word-bible` serving `site/`.
- `scripts/cloudflare_config.py`: writes `site/_headers` and
  `site/_redirects` from render.yaml's static-site headers and routes, so
  both hosts send the same security and cache headers and redirects.
  `tests/test_cloudflare.py` keeps them in step and within Cloudflare's
  limits (100 header rules, 2,000 redirects).
- The "Deploy to Cloudflare" step at the end of CI's content job, on main
  only, after every check passed. Wrangler uploads only changed files.

## The Worker: pages no file holds

`cloudflare/worker.js` answers only requests no file matches. It draws
two kinds of page the static site has no room for (some 430,000 of them,
past the 100,000 files a version may have):

- every verse's page, `/<book>/<chapter>/<verse>/`, in each language all
  its sentences are in (the build writes only the verses of the day, in
  every language, and in English the verses with a footnoted question of
  meaning);
- each chapter at its Literal and Readable levels,
  `/<book>/<chapter>/literal/` and `/readable/`, in each language the
  chapter is wholly in.

It draws them from files the site already has (`chapter-data/`, `verses/`,
the chapter pages) and from `_worker/`, which the build writes when
`OWB_WORKER_PAGES=1` (CI's build, the one deployed here): a page shell per
language, each language's interface text and names, and what is the same in
all of them. `cloudflare/render.js` holds the drawing, and
`tests/test_worker.py` checks that its verse pages are, byte for byte, the
ones `build_site.py verse_page` writes. With the same flag the chapters
link every verse number and their level pages, and the sitemaps list every
page the Worker draws.

Render's build leaves the flag off, so the site Render serves has none of
these links and nothing changes there. The pages appear for readers once the
domain moves (below).

Requests the Worker answers are billed as Worker requests (the paid plan
includes 10 million a month); files are still served free without it.
The `assets_navigation_has_no_effect` flag in `wrangler.jsonc` is what
lets a browser's visit to a missing file reach the Worker at all.


## Comparison and search pages with their first data

`/compare/` and `/search/` (in every language) go to the Worker before their
files (`run_worker_first` in `cloudflare/wrangler.jsonc`). `cloudflare/inline.js`
sends the built page with what its script would fetch first already in a
`<script type="application/json">`: for a comparison, the verse's sentences in
the page language and English and each Bible's verse (`cmp-inline`); for a
search with `?q=`, the API's first answer through the edge cache
(`search-answer`), if it comes within 1.5 s. `web/compare.js` and
`web/search.js` draw from it at once and fetch as before when it is missing,
so the Render copy of the site, which has no Worker, works unchanged. It
saves the reader one round trip on each page, after the script, before
anything is drawn.

## Setting it up

1. A Cloudflare account on the **Workers Paid** plan ($5 a month). The site
   has over 50,000 files; the free plan allows 20,000 per version, paid
   100,000 (limits as of November 2026:
   https://developers.cloudflare.com/workers/platform/limits/).
2. An API token with the "Edit Cloudflare Workers" template, and the account
   ID (dashboard, Workers & Pages, right-hand side).
3. Repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
   The next green push to main deploys to
   `open-word-bible.<account>.workers.dev`. Check pages, headers and
   redirects there.
4. Optional, for searches answered at the edge: add one more key to the
   API's `OWB_API_KEYS` (Render dashboard, owb-api) and give the same key
   to the Worker as a secret, `npx wrangler secret put OWB_API_KEY` in
   `cloudflare/`. The site's search then asks `/api/search/` on its own
   domain; the Worker answers a search it has seen in the last hour from
   Cloudflare's cache and passes the rest to the API with the key and the
   visitor's address, so the API's per-visitor limit still holds. Without
   the secret the Worker sends each search on to the API, as before.

## Moving the domain

1. Add openwordbible.org to Cloudflare (DNS moves to Cloudflare's
   nameservers; copy the existing records first, including
   `api.openwordbible.org`, which stays on Render).
2. On the Worker, Settings, Domains & Routes, add `openwordbible.org` and
   `www.openwordbible.org` as custom domains.
3. Once the site answers from Cloudflare, remove the domains from the
   Render static site, then suspend or delete it (and its entry in
   render.yaml and `deploy.yml`'s site hook).

Until step 3 both hosts are deployed, and nothing changes for readers.

The file count grows by about 2,000 HTML pages and 1,200 chapter data files
for each language; at 100,000 Cloudflare needs fewer files (fewer
placeholder pages, or chapter data combined per book).
