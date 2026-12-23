import json, collections, re
c = json.load(open("crawl.json"))
P = c["pages"]
print("=== SITEMAPS", len(c["sitemaps"]))
for m, (s, n, lm) in c["sitemaps"].items():
    if s != 200 or n == 0 or lm < n: print("  ", m, s, n, "lastmod", lm)
print("=== ISSUES")
cnt = collections.Counter(i[0] for i in c["issues"])
print(cnt)
for k in cnt:
    for i in [x for x in c["issues"] if x[0] == k][:12]: print("  ", i)
print("=== PAGE STATUS != 200")
for u, r in sorted(P.items()):
    if r["status"] != 200: print("  ", r["status"], u, r.get("loc"))
print("=== TEMPLATE/PLACEHOLDER TEXT")
tc = collections.Counter()
for u, r in P.items():
    for t in r.get("templ") or []: tc[t] += 1
print(tc.most_common(40))
for t, _ in tc.most_common(15):
    print("  ", t, [u for u, r in P.items() if t in (r.get("templ") or [])][:3])
print("=== DOUBLE BRACKETS")
for u, r in P.items():
    if r.get("dblbr"): print("  ", u, r["dblbr"][:3])
print("=== MISSING META")
for key in ("title", "desc", "canonical"):
    miss = [u for u, r in P.items() if r["status"] == 200 and "title" in r and not r.get(key)]
    print(key, len(miss), miss[:8])
print("h1 != 1:", [(u, r["h1"]) for u, r in P.items() if "h1" in r and r["h1"] != 1][:25])
print("emptyhref:", [(u, r["emptyhref"]) for u, r in P.items() if r.get("emptyhref")][:10])
print("=== DUP TITLES")
tt = collections.defaultdict(list)
for u, r in P.items():
    if r.get("title"): tt[r["title"]].append(u)
for t, us in tt.items():
    if len(us) > 1: print("  ", repr(t), us[:4])
print("=== TITLE LENGTH >65 / DESC len")
long = [(len(r["title"]), u) for u, r in P.items() if r.get("title") and len(r["title"]) > 70]
print(len(long), sorted(long)[-10:])
nod = [(u, len(r["desc"])) for u, r in P.items() if r.get("desc") is not None and (len(r["desc"]) < 50 or len(r["desc"]) > 170)]
print("desc odd", len(nod), nod[:15])
print("=== CANONICAL MISMATCH (non-sitemap)")
for u, r in P.items():
    if r.get("canonical") and r["canonical"] != u and not r.get("noindex"): print("  ", u, "->", r["canonical"])
print("=== LANG attr vs path")
for u, r in P.items():
    if r.get("lang"):
        m = re.match(r"https://openwordbible.org/([a-z]{2,3})/", u)
        exp = m.group(1) if m and len(m.group(1)) <= 3 and m.group(1) not in ("jhn","gen","psa","rev","oba","est","mal","jol","he","3jn") else None
        if exp and not r["lang"].startswith(exp): print("  ", u, r["lang"])
print("=== HREFLANG targets")
hl = set()
for u, r in P.items():
    for code, href in r.get("hreflang", []): hl.add(href)
L = c["links"]
print("hreflang checked", sum(h in L or h in P for h in hl), "bad", [(h, (L.get(h) or [P.get(h, {}).get('status')])[0]) for h in hl if (L.get(h) or [P.get(h, {}).get('status')])[0] not in (200, None)][:15])
print("=== LINKS")
st = collections.Counter(v[0] for v in L.values())
print(st)
for u, v in sorted(L.items(), key=lambda x: -x[1][2]):
    if v[0] not in (200, 304):
        print("  ", v[0], u, "->", v[1], "x", v[2], "from", c["badlink_sources"].get(u, [])[:2])
