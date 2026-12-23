"""One-off live site sweep for openwordbible.org (temporary branch only)."""
import concurrent.futures as cf, json, random, re, sys, urllib.request, urllib.error, urllib.parse, html, collections
SITE = "https://openwordbible.org"
UA = "OpenWordBible-LiveCheck/1.0 (+https://openwordbible.org)"
random.seed(7)
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
opener = urllib.request.build_opener(NoRedir)
def get(url, body=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="GET" if body else "HEAD")
    try:
        with opener.open(req, timeout=60) as r:
            return r.status, dict(r.headers), (r.read().decode("utf-8", "replace") if body else "")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), ""
    except Exception as e:
        return -1, {}, str(e)
out = {"sitemaps": {}, "pages": {}, "links": {}, "issues": []}
def issue(kind, url, detail=""): out["issues"].append([kind, url, detail])
# 1 sitemaps
st, _, idx = get(SITE + "/sitemap.xml")
maps = re.findall(r"<loc>([^<]+)</loc>", idx)
sm_urls = {}
def load_map(m):
    s, _, t = get(m)
    return m, s, re.findall(r"<loc>([^<]+)</loc>", t), len(re.findall(r"<lastmod>", t))
with cf.ThreadPoolExecutor(8) as ex:
    for m, s, locs, lm in ex.map(load_map, maps):
        out["sitemaps"][m] = [s, len(locs), lm]
        if s != 200: issue("sitemap-status", m, s)
        sm_urls[m] = locs
allurls = [u for v in sm_urls.values() for u in v]
dups = [u for u, c in collections.Counter(allurls).items() if c > 1]
if dups: issue("sitemap-duplicates", str(len(dups)), dups[:20])
# sample: up to 40 per sitemap, plus fixed list
sample = set()
for m, locs in sm_urls.items():
    sample.update(random.sample(locs, min(40, len(locs))))
FIXED = ["/", "/read/", "/about/", "/about/status/", "/download/", "/review/", "/tools/", "/timeline/", "/plans/",
 "/articles/", "/terms/", "/topics/", "/names/", "/passages/", "/search/", "/variants/", "/glossary/", "/login/",
 "/quotations/", "/lectionary/", "/sayings/", "/told-twice/", "/stories/", "/about/privacy/", "/404.html",
 "/jhn/3/", "/jhn/3/16/", "/psa/23/", "/gen/1/", "/rev/22/", "/oba/1/", "/3jn/1/", "/psa/119/", "/est/10/",
 "/mal/4/", "/mal/3/", "/jol/3/", "/jol/4/", "/ar/jol/4/", "/he/", "/lords-prayer/", "/john/3/", "/john/3/16/",
 "/psalm/23/", "/es/juan/3/", "/llms.txt", "/llms-full.txt", "/robots.txt", "/manifest.webmanifest", "/sw.js",
 "/build.json", "/feed.xml", "/rss.xml", "/atom.xml", "/favicon.ico", "/apple-touch-icon.png"]
for code in ["es","fr","pt","sw","vi","ko","ja","hi","ru","uk","am","zh","id","ar","fa","pa","tl","th","de","nl","ha","ur"]:
    FIXED += [f"/{code}/", f"/{code}/read/", f"/{code}/jhn/3/", f"/{code}/gen/1/", f"/{code}/about/", f"/{code}/search/"]
sample.update(SITE + p for p in FIXED)
sample = sorted(sample)
print("sample", len(sample), file=sys.stderr)
TEMPL = re.compile(r"\{\{|\}\}|\bundefined\b|\bNaN\b|\[object Object\]|\bNone\b(?![a-z])|\b(?:home|read|about|nav|footer|search|common)\.[a-z_]{3,}\b|%\([a-z_]+\)s|\{[a-z_]+\}")
def check(url):
    s, h, t = get(url)
    r = {"status": s, "len": len(t), "loc": h.get("Location") or h.get("location")}
    if s == 200 and (url.endswith("/") or url.endswith(".html")):
        m = re.search(r"<title>(.*?)</title>", t, re.S); r["title"] = html.unescape(m.group(1).strip()) if m else None
        m = re.search(r'<meta name="description" content="([^"]*)"', t); r["desc"] = html.unescape(m.group(1)) if m else None
        m = re.search(r'<link rel="canonical" href="([^"]+)"', t); r["canonical"] = m.group(1) if m else None
        r["noindex"] = bool(re.search(r'<meta name="robots" content="[^"]*noindex', t))
        m = re.search(r"<html[^>]*lang=\"([^\"]+)\"", t); r["lang"] = m.group(1) if m else None
        r["h1"] = len(re.findall(r"<h1[\s>]", t))
        r["hreflang"] = re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"', t)
        body = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", body)
        r["templ"] = sorted(set(m.group(0) for m in TEMPL.finditer(text)))[:10]
        r["dblbr"] = re.findall(r"\(\([^)]*\)\)|\([^()]*\([^()]*\)\)", html.unescape(text))[:5]
        r["links"] = sorted(set(urllib.parse.urljoin(url, x) for x in re.findall(r'(?:href|src)="([^"#]+)', t)
                         if not x.startswith(("mailto:", "javascript:", "data:", "tel:"))))
        r["ids"] = None
        r["emptyhref"] = len(re.findall(r'href=""', t))
    return url, r
with cf.ThreadPoolExecutor(8) as ex:
    for url, r in ex.map(check, sample):
        out["pages"][url] = r
# 2 internal links from sampled pages
links = collections.Counter()
for r in out["pages"].values():
    for l in r.get("links", []):
        if l.startswith(SITE): links[l.split("?")[0]] += 1
for u in list(out["pages"]): links.pop(u, None)
tocheck = list(links)
random.shuffle(tocheck); tocheck = tocheck[:4000]
def head(u):
    s, h, _ = get(u, body=False)
    if s in (405, 403, -1): s, h, _ = get(u)
    return u, s, h.get("Location") or h.get("location")
with cf.ThreadPoolExecutor(12) as ex:
    for u, s, loc in ex.map(head, tocheck):
        out["links"][u] = [s, loc, links[u]]
# where were bad links found
bad = {u for u, v in out["links"].items() if v[0] not in (200, 301, 308, 304)}
src = collections.defaultdict(list)
for p, r in out["pages"].items():
    for l in r.get("links", []):
        if l.split("?")[0] in bad: src[l.split("?")[0]].append(p)
out["badlink_sources"] = {k: v[:5] for k, v in src.items()}
# sitemap consistency
for p, r in out["pages"].items():
    if p in set(allurls):
        if r["status"] != 200: issue("sitemap-url-not-200", p, r["status"])
        elif r.get("noindex"): issue("sitemap-url-noindex", p)
        elif r.get("canonical") and r["canonical"] != p: issue("sitemap-url-canonical-differs", p, r["canonical"])
json.dump(out, open("crawl.json", "w"), ensure_ascii=False, indent=1)
print("done", len(out["pages"]), len(out["links"]), file=sys.stderr)
