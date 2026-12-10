#!/usr/bin/env python3
"""Put the site GitHub built into a folder, for Render's build.

    python3 scripts/fetch_built_site.py site

Render's static-site build has 2 CPUs, 8 GB of memory and 120 minutes, and
by December 2026 scripts/build_site.py needed more than that. So
.github/workflows/deploy.yml builds the site on GitHub (4 CPUs, 16 GB,
free for a public repository) and attaches it to the "site-build" release
as site-<commit>.tar.gz.partNN files, then starts Render's deploy. This
script is Render's build command: it streams those parts into the folder
in a few minutes, with no build of its own.

It takes the parts of the commit Render is deploying (RENDER_GIT_COMMIT).
If that commit has none (a Manual Deploy of a commit newer than the last
GitHub build), it takes the newest build and says which commit it is of.
It exits with status 1 when there is nothing to fetch, or on a pull
request preview (IS_PULL_REQUEST), whose site must be its own; render.yaml
then runs scripts/build_site.py as before.
"""
import json
import os
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO = "jdegreef/open-word-bible"
RELEASE = "site-build"
PART = re.compile(r"^site-([0-9a-f]{40})\.tar\.gz\.part(\d+)$")
# The count of parts, written after the parts, so a half-uploaded build is
# never taken.
DONE = re.compile(r"^site-([0-9a-f]{40})\.done$")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "owb-render-build",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=120)


def builds():
    """{commit: (time uploaded, [part URLs in order])} of every complete
    build on the release."""
    with get(f"https://api.github.com/repos/{REPO}/releases/tags/{RELEASE}") as r:
        assets = json.load(r)["assets"]
    parts, done = {}, {}
    for a in assets:
        if m := PART.match(a["name"]):
            parts.setdefault(m[1], []).append((int(m[2]), a["browser_download_url"]))
        elif m := DONE.match(a["name"]):
            done[m[1]] = (a["updated_at"], a["browser_download_url"])
    out = {}
    for sha, (when, url) in done.items():
        with get(url) as r:
            count = int(r.read().decode().strip())
        found = sorted(parts.get(sha, []))
        if [n for n, _ in found] == list(range(count)):
            out[sha] = (when, [u for _, u in found])
    return out


class Parts:
    """The parts, read one after another as one stream."""

    def __init__(self, urls):
        self.urls, self.current = list(urls), None

    def read(self, n=-1):
        while True:
            if self.current is None:
                if not self.urls:
                    return b""
                self.current = get(self.urls.pop(0))
            data = self.current.read(n)
            if data:
                return data
            self.current.close()
            self.current = None


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1])
    if os.environ.get("IS_PULL_REQUEST") == "true":
        print("A pull request preview builds its own site.")
        sys.exit(1)
    try:
        found = builds()
    except OSError as e:
        print(f"Couldn't read the {RELEASE} release: {e}")
        sys.exit(1)
    if not found:
        print(f"No complete build on the {RELEASE} release.")
        sys.exit(1)
    want = os.environ.get("RENDER_GIT_COMMIT", "")
    sha = want if want in found else max(found, key=lambda s: found[s][0])
    if sha != want:
        print(f"::warning:: no GitHub build of {want or 'this commit'}; deploying the newest, of {sha}")
    print(f"Fetching the site built from {sha} ({len(found[sha][1])} parts)")
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=Parts(found[sha][1]), mode="r|gz") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(out, filter="data")
        else:
            tar.extractall(out)
    files = sum(1 for p in out.rglob("*") if p.is_file())
    print(f"Fetched {files:,} files into {out}")


if __name__ == "__main__":
    main()
