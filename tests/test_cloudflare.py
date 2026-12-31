"""scripts/cloudflare_config.py: the _headers and _redirects Cloudflare
serves the site with say what render.yaml says, within Cloudflare's limits."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cloudflare_config  # noqa: E402
from tests.test_headers import static_site_headers  # noqa: E402


class CloudflareConfigTest(unittest.TestCase):
    def setUp(self):
        site = cloudflare_config.static_site((ROOT / "render.yaml").read_text(encoding="utf-8"))
        self.rules = cloudflare_config.headers(site)
        self.routes = cloudflare_config.redirects(site)

    def test_same_headers_as_render(self):
        rules = dict(self.rules)
        for path in ("/*", "/sw.js", "/reader.js", "/chapter-data/*"):
            self.assertEqual(dict(rules[path]), static_site_headers(path), path)

    def test_every_redirect(self):
        text = (ROOT / "render.yaml").read_text(encoding="utf-8")
        import book_redirects
        passages = json.loads((ROOT / "data" / "named_passages.json").read_text(encoding="utf-8"))["passages"]
        # Every redirect but the book names, which the Worker answers there,
        # and the named passages; each with and without a trailing slash.
        self.assertEqual(len(self.routes), 2 * (text.count("- type: redirect") - len(book_redirects.render_sources())
                                                + len(passages)))
        self.assertIn(("/lords-prayer", "/mat/6/9-13/"), self.routes)
        self.assertIn(("/lords-prayer/", "/mat/6/9-13/"), self.routes)
        self.assertIn(("/about/status/", "/about/"), self.routes)
        self.assertFalse([s for s, _d in self.routes if s.endswith("/*")])

    def test_joel_4_redirects_in_every_language(self):
        # The Hebrew numbering's Joel 4 is the NIV's Joel 3, in every language
        # the site has, including ones added later (one :lang rule for all).
        for prefix in ("", "/:lang"):
            for suffix in ("", "/"):
                self.assertIn((f"{prefix}/jol/4{suffix}", f"{prefix}/jol/3/"), self.routes)

    def test_book_redirects_are_current(self):
        import book_redirects
        text = (ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn(book_redirects.block(), text)
        self.assertEqual(book_redirects.sources()["john"], "JHN")
        self.assertEqual(book_redirects.sources()["1-corinthians"], "1CO")
        self.assertEqual(book_redirects.sources()["psalm"], "PSA")
        self.assertNotIn("jhn", book_redirects.sources())
        # Render's share: the names, not the capital codes or joined forms.
        self.assertEqual(book_redirects.render_sources()["1-corinthians"], "1CO")
        self.assertNotIn("JHN", book_redirects.render_sources())
        self.assertNotIn("1corinthians", book_redirects.render_sources())

    def test_within_cloudflare_limits(self):
        self.assertEqual(cloudflare_config.check(self.rules, self.routes), [])

    def test_files(self):
        with tempfile.TemporaryDirectory() as out:
            sys.argv = ["cloudflare_config.py", out]
            cloudflare_config.main()
            headers = (Path(out) / "_headers").read_text(encoding="utf-8")
            redirects = (Path(out) / "_redirects").read_text(encoding="utf-8")
            worker = json.loads((Path(out) / "_worker" / "headers.json").read_text(encoding="utf-8"))
        self.assertTrue(headers.startswith("/*\n  X-Content-Type-Options: nosniff\n"))
        self.assertIn("/sw.js\n  Cache-Control: no-cache\n", headers)
        self.assertIn("/about/status /about/ 301\n", redirects)
        # The Worker's pages get every page's headers (cloudflare/worker.js).
        self.assertEqual(dict(worker), static_site_headers("/*"))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(__import__("shutil").which("node"), "needs Node")
class WorkerAddressTest(unittest.TestCase):
    """cloudflare/worker.js sends readable addresses where render.yaml does."""

    def test_book_names_and_compare(self):
        import subprocess

        import book_redirects
        with tempfile.TemporaryDirectory() as site:
            (Path(site) / "_worker").mkdir()
            meta = json.dumps({"slugs": book_redirects.sources()})
            (Path(site) / "_worker" / "meta.json").write_text(meta, encoding="utf-8")
            (Path(site) / "404.html").write_text("not found", encoding="utf-8")
            paths = ["/john/3/16/", "/es/1-corinthians/13/", "/JHN/3/", "/psalm/23/", "/compare/jhn/3/16/", "/about/"]
            out = subprocess.run(["node", str(ROOT / "tests" / "worker_harness.mjs"), site, *paths],
                                 capture_output=True, text=True, check=True, cwd=ROOT)
        got = {p: (r["status"], r["location"]) for p, r in json.loads(out.stdout).items()}
        self.assertEqual(got["/john/3/16/"], (301, "https://openwordbible.org/jhn/3/16/"))
        self.assertEqual(got["/es/1-corinthians/13/"], (301, "https://openwordbible.org/es/1co/13/"))
        self.assertEqual(got["/JHN/3/"], (301, "https://openwordbible.org/jhn/3/"))
        self.assertEqual(got["/psalm/23/"], (301, "https://openwordbible.org/psa/23/"))
        self.assertEqual(got["/compare/jhn/3/16/"], (301, "https://openwordbible.org/compare/?ref=JHN.3.16"))
        self.assertEqual(got["/about/"][0], 404)
