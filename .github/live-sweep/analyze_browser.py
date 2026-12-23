import json, collections
b = json.load(open("browser.json"))
ax = collections.Counter()
for k, r in b.items():
    if k.startswith("interact"): continue
    bad = {x: r.get(x) for x in ("errors", "failed", "exc") if r.get(x)}
    if r.get("status") != 200: bad["status"] = r.get("status")
    if (r.get("wide") or 0) > 1: bad["wide"] = r["wide"]
    if r.get("imgs_broken"): bad["imgs"] = r["imgs_broken"][:3]
    cons = [x for x in r.get("console", []) if "error" in x][:4]
    if cons: bad["console"] = cons
    if bad: print(k, json.dumps(bad, ensure_ascii=False)[:900])
    if r.get("search_text"): print(k, "SEARCH:", r["search_text"][:400].replace("\n", " | "))
    for imp, rid, n, tgt in r.get("axe", []): ax[(imp, rid)] += 1
print("=== AXE (pages affected)")
for (imp, rid), n in sorted(ax.items(), key=lambda x: (x[0][0] != "critical", x[0][0] != "serious", -x[1])): print("  ", imp, rid, n)
for k, r in b.items():
    for imp, rid, n, tgt in r.get("axe", []):
        if imp in ("critical", "serious"): print("   ", k, rid, n, tgt)
print("=== INTERACT", json.dumps(b.get("interact_jhn3"), ensure_ascii=False)[:3000])
