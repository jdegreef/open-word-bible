"""Check the live site after a deploy: pages answer, the build is not stale,
and (with --browser) pages run without errors and pass axe.

    python3 scripts/live_check.py [--site URL] [--browser] [--max-behind-hours N]

.github/workflows/live-check.yml runs it a little after each scheduled
deploy. It fails when a page is missing or broken, or when the live build
(/build.json, written by build_site.py) is older than the newest green main
by more than --max-behind-hours: the deploys that stopped silently in
November 2026 would have shown up here the same day. Accessibility findings
(axe-core, injected from the copy npm installed in the workflow) are
reported in the job summary but do not fail the run.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

SITE = "https://openwordbible.org"
USER_AGENT = "OpenWordBible-LiveCheck/1.0 (+https://openwordbible.org)"
REPO = "jdegreef/open-word-bible"

# Each page and a piece of its HTML that shows it is the page it should be.
PAGES = (
    ("/", "<h1"),
    ("/read/", 'class="'),
    ("/jhn/3/", 'id="v16"'),
    ("/jhn/3/16/", "John 3:16"),
    ("/psa/23/", "Psalm 23"),
    ("/es/jhn/3/", 'lang="es"'),
    ("/fa/", 'dir="rtl"'),
    ("/articles/", "<h1"),
    ("/topics/", "<h1"),
    ("/search/", "<h1"),
    ("/build.json", '"commit"'),
    ("/sitemap.xml", "<sitemapindex"),
    ("/robots.txt", "Sitemap:"),
)
# Addresses people and answer engines build from a reference, and where
# each must lead (render.yaml routes; on Cloudflare, cloudflare/worker.js).
# On 2026-12-10 every one of these was a 404 on Render although render.yaml
# had the rules: the routes added on 2026-12-03 (#1429) were never synced
# from the Blueprint, while older ones (/lords-prayer/) worked.
REDIRECTS = (
    ("/john/3/16/", "/jhn/3/16/"),
    ("/1-corinthians/13/4/", "/1co/13/4/"),
    ("/genesis/1/", "/gen/1/"),
    ("/privacy/", "/about/privacy/"),
)
# Each sitemap kind must say when its pages last changed; on 2026-12-10
# none of 58,961 rows did (Render's shallow clone; build_site.ensure_history).
LASTMOD_SITEMAPS = ("/sitemap-en-chapters.xml", "/sitemap-en-articles.xml")

# The pages a browser opens: their scripts must run without an error.
BROWSER_PAGES = ("/", "/jhn/3/", "/jhn/3/16/", "/es/jhn/3/", "/fa/jhn/1/", "/articles/")


def fetch(site, path):
    request = urllib.request.Request(site + path, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def newest_green_main():
    """(sha, time) of the newest push to main whose CI passed, from the
    GitHub API via gh, or None where gh is not available."""
    try:
        out = subprocess.run(
            ["gh", "api",
             f"repos/{REPO}/actions/workflows/ci.yml/runs?branch=main&event=push&status=success&per_page=1",
             "--jq", ".workflow_runs[0] | [.head_sha, .updated_at] | @tsv"],
            capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    if not out:
        return None
    sha, when = out.split("\t")
    return sha, datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))


def commit_time(sha):
    try:
        out = subprocess.run(["gh", "api", f"repos/{REPO}/commits/{sha}", "--jq", ".commit.committer.date"],
                             capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return datetime.datetime.fromisoformat(out.replace("Z", "+00:00")) if out else None


def check_pages(site):
    problems = []
    for path, marker in PAGES:
        status, text = fetch(site, path)
        if status != 200:
            problems.append(f"{path}: HTTP {status}")
        elif marker not in text:
            problems.append(f"{path}: does not contain {marker!r}")
    return problems


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check_seo(site):
    """Redirects from readable addresses, sitemap dates, and a sitemap
    index that lists every language the home page offers."""
    problems = []
    opener = urllib.request.build_opener(NoRedirect)
    for path, target in REDIRECTS:
        request = urllib.request.Request(site + path, headers={"User-Agent": USER_AGENT})
        try:
            with opener.open(request, timeout=60) as response:
                problems.append(f"{path}: HTTP {response.status}, not a redirect to {target}")
        except urllib.error.HTTPError as e:
            where = e.headers.get("Location", "")
            if e.code not in (301, 308) or not where.endswith(target):
                problems.append(f"{path}: HTTP {e.code} to {where or 'nowhere'}, not a redirect to {target}")
    for path in LASTMOD_SITEMAPS:
        status, text = fetch(site, path)
        if status == 200 and "<lastmod>" not in text:
            problems.append(f"{path}: no <lastmod> (was the build's git history shallow?)")
    status, home = fetch(site, "/")
    _, index = fetch(site, "/sitemap.xml")
    if status == 200:
        for code in sorted(set(re.findall(r'hreflang="([a-z]{2,3})"', home)) - {"en"}):
            if f"/sitemap-{code}-" not in index:
                problems.append(f"/sitemap.xml: lists no sitemap for {code} (a stale cached copy?)")
    return problems


def check_freshness(site, max_hours):
    status, text = fetch(site, "/build.json")
    if status != 200:
        return ["/build.json is missing, so the live build's commit is unknown"], None
    live = json.loads(text).get("commit", "")
    green = newest_green_main()
    if not green:
        return [], live
    sha, _ = green
    if live == sha:
        return [], live
    live_time, main_time = commit_time(live), commit_time(sha)
    if live_time and main_time and (main_time - live_time).total_seconds() > max_hours * 3600:
        hours = (main_time - live_time).total_seconds() / 3600
        return [f"live is {live[:7]}, {hours:.0f} hours older than the newest green main {sha[:7]}: "
                "check the Deploy workflow's log for 'no deploy hook secret set'"], live
    return [], live


def check_browser(site, axe_path):
    """Open BROWSER_PAGES in Chromium: page errors fail; axe findings are
    returned as (page, impact, rule, count) for the summary."""
    from playwright.sync_api import sync_playwright
    problems, findings = [], []
    axe = open(axe_path, encoding="utf-8").read() if axe_path else None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for path in BROWSER_PAGES:
            for width in (390, 1280):
                # The site's Content-Security-Policy refuses inline scripts,
                # so axe can only be injected with the policy bypassed; page
                # scripts still run under it as they would for a reader.
                context = browser.new_context(viewport={"width": width, "height": 900}, bypass_csp=bool(axe))
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                response = page.goto(site + path, wait_until="networkidle")
                if not response or response.status != 200:
                    problems.append(f"{path} at {width}px: HTTP {response.status if response else 'no response'}")
                problems += [f"{path} at {width}px: script error: {e}" for e in errors]
                wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if wide > 1:
                    problems.append(f"{path} at {width}px: the page scrolls sideways by {wide}px")
                if axe and width == 1280:
                    page.add_script_tag(content=axe)
                    result = page.evaluate("axe.run({resultTypes: ['violations']})")
                    for v in result["violations"]:
                        findings.append((path, v["impact"] or "", v["id"], len(v["nodes"])))
                context.close()
        browser.close()
    return problems, findings


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--site", default=SITE)
    ap.add_argument("--browser", action="store_true", help="also open pages in Chromium (needs playwright)")
    ap.add_argument("--axe", help="path to axe.min.js, to report accessibility findings")
    ap.add_argument("--max-behind-hours", type=float, default=36)
    args = ap.parse_args()
    problems = check_pages(args.site) + check_seo(args.site)
    stale, live = check_freshness(args.site, args.max_behind_hours)
    problems += stale
    findings = []
    if args.browser:
        more, findings = check_browser(args.site, args.axe)
        problems += more
    lines = [f"## Live site check: {args.site}", "", f"Live build: `{live[:7] if live else 'unknown'}`", ""]
    lines += [f"- ❌ {p}" for p in problems] or ["- ✅ every page answered as it should"]
    if findings:
        lines += ["", "### Accessibility (axe)", "", "| Page | Impact | Rule | Elements |", "|---|---|---|---|"]
        ordered = sorted(findings, key=lambda f: (f[1] != "critical", f))
        lines += [f"| {p} | {i} | {r} | {n} |" for p, i, r, n in ordered]
    report = "\n".join(lines)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
