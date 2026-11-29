"""Cloudflare Web Analytics: the beacon is written only when the site has a
token, and render.yaml's Content-Security-Policy lets it load and report.
The privacy page says so in every language."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402
from tests.test_headers import csp_directives, static_site_headers  # noqa: E402


class AnalyticsTest(unittest.TestCase):
    def test_no_token_no_beacon(self):
        with mock.patch.object(build_site, "CF_ANALYTICS_TOKEN", ""):
            self.assertEqual(build_site.analytics_tag(), "")

    def test_beacon_with_token(self):
        token = "0123456789abcdef0123456789abcdef"
        with mock.patch.object(build_site, "CF_ANALYTICS_TOKEN", token):
            tag = build_site.analytics_tag()
        self.assertIn(f'src="{build_site.CF_BEACON_SRC}"', tag)
        self.assertIn(" defer ", tag)
        beacon = tag.split("data-cf-beacon='", 1)[1].split("'", 1)[0]
        self.assertEqual(json.loads(beacon), {"token": token})

    def test_policy_allows_the_beacon(self):
        csp = csp_directives(static_site_headers()["Content-Security-Policy"])
        self.assertIn("https://static.cloudflareinsights.com", csp["script-src"])
        self.assertIn("https://cloudflareinsights.com", csp["connect-src"])

    def test_privacy_page_names_it_in_every_language(self):
        for path in sorted((ROOT / "i18n").glob("*.json")):
            privacy = json.loads(path.read_text(encoding="utf-8"))["privacy"]
            self.assertIn("Cloudflare Web Analytics", privacy["sections"][0][1][0], path.name)
            self.assertIn("29", privacy["updated"], path.name)


if __name__ == "__main__":
    unittest.main()
