"""Build data/sections/<term>.json from UNC's public Class Search.

    python scripts/import_unc_class_search.py               # Spring 2027
    python scripts/import_unc_class_search.py --offline     # re-parse the cache only

One page per subject HeelPlan knows (from data/courses.json), fetched from
https://reports.unc.edu/class-search/?subject=COMP&term=2027+Spring.

Politeness and privacy (see docs/data-sources.md and ADR 0010):
- public pages only (no login), one request per second, an honest User-Agent;
- pages are cached in .cache/unc-class-search/ (git-ignored) **with HTML comments
  removed**: UNC hid instructor and room names in comments on purpose, so HeelPlan never
  stores or uses them;
- seat counts are a dated snapshot, not live data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from heelplan.common import Term  # noqa: E402
from heelplan.ingest.unc_class_search import parse_class_search, strip_comments  # noqa: E402

BASE = "https://reports.unc.edu/class-search/"
CACHE = ROOT / ".cache" / "unc-class-search"
USER_AGENT = "HeelPlan-class-search-importer/1.0 (student project; github.com/rithvickk/heelplan)"
DELAY_SECONDS = 1.0


def fetch(subject: str, term: str, offline: bool) -> str | None:
    target = CACHE / term.replace(" ", "_").lower() / f"{subject}.html"
    if target.exists():
        return target.read_text(encoding="utf-8")
    if offline:
        return None
    query = urllib.parse.urlencode({"subject": subject, "term": term})
    request = urllib.request.Request(f"{BASE}?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        page = strip_comments(response.read().decode("utf-8"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8")
    time.sleep(DELAY_SECONDS)
    return page


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--term", default="2027 Spring", help='UNC spelling, e.g. "2027 Spring"')
    parser.add_argument("--offline", action="store_true", help="use cached pages only")
    args = parser.parse_args()

    courses = json.loads((ROOT / "data" / "courses.json").read_text(encoding="utf-8"))["courses"]
    known = {f"{c['subject']} {c['number']}" for c in courses}
    subjects = sorted({c["subject"] for c in courses})

    sections: list[dict[str, object]] = []
    for n, subject in enumerate(subjects, 1):
        try:
            page = fetch(subject, args.term, args.offline)
        except OSError as exc:
            print(f"  failed {subject}: {exc}", file=sys.stderr)
            continue
        if page:
            sections.extend(s for s in parse_class_search(page) if s["course"] in known)
        if n % 25 == 0:
            print(f"{n}/{len(subjects)} subjects, {len(sections)} sections", flush=True)

    # One record per course + section (cross-listed courses repeat under each subject).
    unique = {(s["course"], s["section"]): s for s in sections}
    year, season = args.term.split()
    term = Term.parse(f"{season} {year}")
    out = ROOT / "data" / "sections" / f"{term.year}_{term.season.value}.json"
    payload = {
        "_notice": (
            "Imported from UNC's public Class Search (https://reports.unc.edu/class-search/) "
            "by scripts/import_unc_class_search.py. Instructors and rooms are not published "
            "there and are not included. available_seats is a snapshot from as_of; check "
            "ConnectCarolina for live numbers."
        ),
        "term": str(term),
        "as_of": dt.date.today().isoformat(),
        "sections": [
            {k: v for k, v in s.items() if k not in ("title", "credits")}
            for _, s in sorted(unique.items())
        ],
    }
    out.write_text(
        "{\n"
        + ",\n".join(f'"{k}": {json.dumps(v)}' for k, v in payload.items() if k != "sections")
        + ',\n"sections": [\n'
        + ",\n".join(json.dumps(s, ensure_ascii=False) for s in payload["sections"])
        + "\n]}\n",
        encoding="utf-8",
    )
    print(f"Wrote {out} with {len(unique)} sections from {len(subjects)} subjects")


if __name__ == "__main__":
    main()
