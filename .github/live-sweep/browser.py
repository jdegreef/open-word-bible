import json, sys
from playwright.sync_api import sync_playwright
SITE = "https://openwordbible.org"
PAGES = ["/", "/read/", "/jhn/3/", "/jhn/3/16/", "/psa/23/", "/psa/119/", "/gen/1/", "/rev/22/", "/search/?q=love",
 "/search/?q=John%203%3A16", "/articles/", "/topics/", "/names/", "/names/simon-peter/", "/passages/", "/lords-prayer/",
 "/plans/", "/timeline/", "/about/", "/download/", "/review/", "/tools/", "/variants/", "/terms/", "/login/",
 "/es/", "/es/jhn/3/", "/fr/jhn/3/", "/ja/jhn/3/", "/zh/jhn/3/", "/ko/jhn/3/", "/hi/jhn/3/", "/am/jhn/3/", "/th/jhn/3/",
 "/ar/", "/ar/jhn/3/", "/fa/jhn/1/", "/ur/", "/ur/jhn/3/", "/ha/", "/pa/jhn/3/", "/ru/jhn/3/", "/does-not-exist/"]
axe = open(sys.argv[1]).read()
res = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for path in PAGES:
        for w in (390, 1280):
            ctx = b.new_context(viewport={"width": w, "height": 900}, bypass_csp=True)
            pg = ctx.new_page()
            r = {"errors": [], "console": [], "failed": []}
            pg.on("pageerror", lambda e, r=r: r["errors"].append(str(e)[:300]))
            pg.on("console", lambda m, r=r: m.type in ("error", "warning") and r["console"].append(f"{m.type}: {m.text[:300]}"))
            pg.on("requestfailed", lambda q, r=r: r["failed"].append(f"{q.url} {q.failure}"))
            pg.on("response", lambda q, r=r: q.status >= 400 and r["failed"].append(f"{q.status} {q.url}"))
            try:
                resp = pg.goto(SITE + path, wait_until="networkidle", timeout=60000)
                r["status"] = resp.status if resp else None
                pg.wait_for_timeout(1500)
                r["wide"] = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                r["title"] = pg.title()
                if path.startswith("/search/"):
                    r["search_text"] = pg.evaluate("document.querySelector('main')?.innerText.slice(0,600)")
                if w == 1280:
                    pg.add_script_tag(content=axe)
                    v = pg.evaluate("axe.run({resultTypes:['violations']})")["violations"]
                    r["axe"] = [[x["impact"], x["id"], len(x["nodes"]), x["nodes"][0]["target"] if x["nodes"] else None] for x in v]
                    r["imgs_broken"] = pg.evaluate("[...document.images].filter(i=>i.complete&&i.naturalWidth===0).map(i=>i.src)")
            except Exception as e:
                r["exc"] = str(e)[:300]
            res[f"{path}@{w}"] = r
            ctx.close()
    # interaction: reader level switch on John 3
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, bypass_csp=True); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:300]))
    pg.goto(SITE + "/jhn/3/", wait_until="networkidle")
    btns = pg.evaluate("[...document.querySelectorAll('button')].map(b=>(b.innerText||b.getAttribute('aria-label')||'').trim()).filter(Boolean).slice(0,60)")
    clicked = []
    for i in range(min(25, pg.locator("button:visible").count())):
        try:
            el = pg.locator("button:visible").nth(i); label = (el.inner_text() or el.get_attribute("aria-label") or "")[:40]
            el.click(timeout=3000); pg.wait_for_timeout(400); clicked.append(label)
            pg.keyboard.press("Escape")
        except Exception as e:
            clicked.append(f"FAIL {e}"[:120])
    res["interact_jhn3"] = {"buttons": btns, "clicked": clicked, "errors": errs}
    b.close()
json.dump(res, open("browser.json", "w"), ensure_ascii=False, indent=1)
