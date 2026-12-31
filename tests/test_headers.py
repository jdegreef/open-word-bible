"""The reader site's security headers (render.yaml) and the built pages agree:
the Content-Security-Policy allows the boot script and the <noscript> style
by their hashes, and the pages
load nothing the policy would block. A browser check of the same headers is
described in the pull request that added them."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
from tests.site_build import built_site  # noqa: E402


def static_site_headers(path="/*"):
    """The headers render.yaml gives the static site for path ("/*", "/sw.js"),
    as {name: value}. A small reader for the one shape used there, so the
    tests need no YAML library."""
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    site = text[text.index("runtime: static"):text.index("    routes:")]
    headers = {}
    for m in re.finditer(r"- path: (\S+)\n\s+name: (\S+)\n\s+value: (.+)", site):
        value = m[3].strip()
        # YAML quotes: '"x"' is the value "x", quotes and all.
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if m[1] == path:
            headers[m[2]] = value
    return headers


def csp_directives(policy):
    out = {}
    for part in policy.split(";"):
        words = part.split()
        if words:
            out[words[0]] = words[1:]
    return out


class HeadersTest(unittest.TestCase):
    def test_static_site_headers(self):
        headers = static_site_headers()
        self.assertEqual(headers["Strict-Transport-Security"], "max-age=31536000; includeSubDomains")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertIn("camera=()", headers["Permissions-Policy"])
        csp = csp_directives(headers["Content-Security-Policy"])
        self.assertEqual(csp["frame-ancestors"], ["'none'"])
        self.assertEqual(csp["object-src"], ["'none'"])
        self.assertIn(f"'{build_site.BOOT_SCRIPT_HASH}'", csp["script-src"],
                      "The boot script changed: put its new hash, "
                      f"'{build_site.BOOT_SCRIPT_HASH}', in render.yaml's "
                      "Content-Security-Policy (script-src)")
        self.assertNotIn("'unsafe-inline'", csp["script-src"])
        self.assertIn(f"'{build_site.NOSCRIPT_STYLE_HASH}'", csp["style-src-elem"],
                      "The <noscript> style changed: put its new hash, "
                      f"'{build_site.NOSCRIPT_STYLE_HASH}', in render.yaml's "
                      "Content-Security-Policy (style-src-elem)")
        self.assertNotIn("'unsafe-inline'", csp["style-src-elem"])
        self.assertIn("https://api.openwordbible.org", csp["connect-src"])

    def test_routes_fit_on_render(self):
        # Render caps a static site at 200 rules and a sync never deletes one;
        # 106 from before 2026-12-03 are on the service. Past the cap every
        # sync fails, headers and build command included (render.yaml).
        text = (ROOT / "render.yaml").read_text(encoding="utf-8")
        site = text[text.index("runtime: static"):]
        site = site[site.index("    routes:"):site.index("\n  - type:")]
        sources = re.findall(r"^        source: (\S+)$", site, re.M)
        self.assertLessEqual(len(sources), 200 - 106)
        self.assertEqual(len(sources), len(set(sources)))
        self.assertFalse([s for s in sources if s.endswith("/")], "Render ignores a trailing slash: one rule a path")

    def test_versioned_files_are_kept_a_year(self):
        # Each script and style sheet copied from web/, and each reader data
        # script, is named with its content hash, so browsers may keep it;
        # the offline worker is checked on every visit instead.
        keep = "public, max-age=31536000, immutable"
        shared = ["/reader-*.js", "/chapter-data/*", "/menus-*.json"]
        for path in [f"/{name}" for name in build_site.WEB_FILES] + shared:
            self.assertEqual(static_site_headers(path).get("Cache-Control"), keep, path)
        self.assertNotIn("sw.js", build_site.WEB_FILES)
        self.assertEqual(static_site_headers("/sw.js")["Cache-Control"], "no-cache")


class PagesFitPolicyTest(unittest.TestCase):
    """What the browser would block, found in the built pages."""

    @classmethod
    def setUpClass(cls):
        cls.out = built_site()

    def test_pages_need_nothing_the_policy_blocks(self):
        inline = re.compile(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.S)
        external = re.compile(r'<(?:script|link|img|iframe|source|video|audio|embed|object)\b[^>]*'
                              r'\b(?:src|href)="(https?:)?//', re.I)
        for path in self.out.rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            for attrs, body in inline.findall(text):
                if re.search(r'type="application/(?:ld\+)?json"', attrs):
                    continue   # data (JSON, JSON-LD), not run
                self.assertEqual(body, build_site.BOOT_SCRIPT, f"{path}: an inline script")
            self.assertNotRegex(text, r"<[a-z][^>]*\son[a-z]+=", f"{path}: an inline event handler")
            for body in re.findall(r"<style\b[^>]*>(.*?)</style>", text, re.S):
                self.assertEqual(body, build_site.NOSCRIPT_STYLE, f"{path}: a <style> element")
            self.assertNotRegex(text, r"<base\b", f"{path}: a <base> element")
            self.assertNotRegex(text, r'\b(?:href|src|action)="(?:javascript|data):', path)
            for m in re.finditer(r'<form\b[^>]*\baction="([^"]*)"', text):
                self.assertTrue(m[1].startswith("/"), f"{path}: a form sent to {m[1]}")
            # Links to other sites are fine; loading from them is not.
            for m in external.finditer(text):
                tag = text[m.start():text.index(">", m.start()) + 1]
                if build_site.CF_BEACON_SRC in tag:
                    continue   # Cloudflare Web Analytics, allowed by the policy (tests/test_analytics.py)
                self.assertRegex(tag, r'^<link\b[^>]*\brel="(?:canonical|alternate)"', f"{path}: {tag}")

    def test_files_kept_a_year_are_named_with_their_version(self):
        # render.yaml lets browsers keep these a year, so a page or script
        # that named one without its ?v= would be served an old copy after a
        # deploy. ("web/site.js" in a comment is not a URL.)
        names = "|".join(re.escape(name) for name in build_site.WEB_FILES)
        url = re.compile(r"(?<![\w.-])/(?:chapter-data/[\w/]+\.js|reader-[a-z]+\.js|menus-[a-z]+\.json"
                         r"|(?:" + names + r"))"
                         r"(?![\w.-])(\?v=[0-9a-f]+)?")
        for path in self.out.rglob("*"):
            if path.suffix not in (".html", ".js", ".json", ".xml", ".txt") or "chapter-data" in path.parts:
                continue
            for m in url.finditer(path.read_text(encoding="utf-8")):
                self.assertTrue(m[1], f"{path.relative_to(self.out)}: {m[0]} without its version")

    def test_styles_load_nothing_from_elsewhere(self):
        for path in self.out.glob("*.css"):
            for target in re.findall(r"url\(\s*['\"]?([^'\")]+)", path.read_text(encoding="utf-8")):
                self.assertTrue(target.startswith("/"), f"{path.name}: url({target})")


if __name__ == "__main__":
    unittest.main()
