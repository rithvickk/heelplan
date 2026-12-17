"""Download the public UNC undergraduate catalog pages HeelPlan imports.

    python scripts/fetch_unc_catalog.py

Pages are cached in .cache/unc-catalog/ (git-ignored) so the importer can be rerun
without touching catalog.unc.edu again. Delete the cache to refresh.

Politeness rules (see docs/data-sources.md): only paths robots.txt allows
(/undergraduate/programs-study/ and /courses/), one request per second, and a
User-Agent that says what this is.
"""

from __future__ import annotations

import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://catalog.unc.edu"
CACHE = Path(__file__).resolve().parents[1] / ".cache" / "unc-catalog"
USER_AGENT = "HeelPlan-catalog-importer/1.0 (student project; github.com/rithvickk/heelplan)"
DELAY_SECONDS = 1.0


def cache_path(url_path: str) -> Path:
    return CACHE / ((url_path.strip("/").replace("/", "__") or "index") + ".html")


def fetch(url_path: str) -> str:
    target = cache_path(url_path)
    if target.exists():
        return target.read_text(encoding="utf-8")
    request = urllib.request.Request(BASE + url_path, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        html: str = response.read().decode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    time.sleep(DELAY_SECONDS)
    return html


def main() -> None:
    index = fetch("/undergraduate/programs-study/")
    programs = sorted(set(re.findall(r'href="(/undergraduate/programs-study/[^"#]+/)"', index)))
    subjects = sorted(set(re.findall(r'href="(/courses/[a-z]+/)"', fetch("/courses/"))))
    pages = programs + subjects
    for n, path in enumerate(pages, 1):
        try:
            fetch(path)
        except OSError as exc:
            print(f"  failed {path}: {exc}", file=sys.stderr)
        if n % 25 == 0:
            print(f"{n}/{len(pages)} pages", flush=True)
    print(f"Done: {len(programs)} programs, {len(subjects)} subjects in {CACHE}")


if __name__ == "__main__":
    main()
