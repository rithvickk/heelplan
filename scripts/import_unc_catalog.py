"""Build data/courses.json and data/programs/*.json from the cached UNC catalog pages.

    python scripts/fetch_unc_catalog.py    # download (cached, polite)
    python scripts/import_unc_catalog.py   # parse + write data/

Cleanup after parsing (catalog text is messy):
- prerequisites and program requirements that name courses missing from the catalog
  are dropped (they're usually discontinued or graduate courses);
- prerequisite cycles (caused by misread "pre- or corequisite" sentences) are broken
  by dropping the edge that closes the cycle;
- tables after the main one (concentrations, tracks, "see list below" lists) are
  read as described by hand in src/heelplan/ingest/unc_concentrations.py;
- every record is validated with the app's own loader before anything is written.
The hand-written gen-ed program (gened_ideas_*.json) is kept.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from heelplan.ingest.json_loader import parse_course, parse_program  # noqa: E402
from heelplan.ingest.unc_catalog import (  # noqa: E402
    page_sections,
    parse_course_page,
    parse_program_page,
    refine_text_requirement,
)
from heelplan.ingest.unc_concentrations import SPECS, apply_spec  # noqa: E402
from heelplan.prerequisites.expressions import parse_prereq, referenced_courses  # noqa: E402
from heelplan.prerequisites.graph import DependencyGraph  # noqa: E402

CACHE = ROOT / ".cache" / "unc-catalog"
DATA = ROOT / "data"
NOTICE = (
    "Imported automatically from the public UNC undergraduate catalog "
    "(https://catalog.unc.edu) by scripts/import_unc_catalog.py. Prerequisites are parsed "
    "from text and may be incomplete or wrong; non-course requirements (permission, "
    "class standing) are not modeled. Verify with the official catalog."
)


def course_id(c: dict[str, Any]) -> str:
    return f"{c['subject']} {c['number']}"


def prune(node: Any, known: set[str]) -> Any:
    """Remove unknown courses from a prerequisite tree; None if nothing is left."""
    if isinstance(node, str):
        return node if node in known else None
    if "course" in node:
        return node if node["course"] in known else None
    ((key, children),) = node.items()
    kept = [k for k in (prune(c, known) for c in children) if k is not None]
    if not kept:
        return None
    return kept[0] if len(kept) == 1 else {key: kept}


def remove_ref(node: Any, target: str) -> Any:
    if isinstance(node, str):
        return None if node == target else node
    if "course" in node:
        return None if node["course"] == target else node
    ((key, children),) = node.items()
    kept = [k for k in (remove_ref(c, target) for c in children) if k is not None]
    if not kept:
        return None
    return kept[0] if len(kept) == 1 else {key: kept}


def load_courses() -> list[dict[str, Any]]:
    courses: dict[str, dict[str, Any]] = {}
    for page in sorted(CACHE.glob("courses__*.html")):
        for raw in parse_course_page(page.read_text(encoding="utf-8")):
            try:
                parse_course(raw)  # validate with the app's own rules
            except (ValueError, KeyError) as exc:
                print(f"  skip course {course_id(raw)}: {exc}")
                continue
            courses.setdefault(course_id(raw), raw)
    known = set(courses)

    for raw in courses.values():
        for key in ("prerequisites", "concurrent"):
            if key in raw:
                pruned = prune(raw[key], known - {course_id(raw)})
                if pruned is None:
                    del raw[key]
                else:
                    raw[key] = pruned
        if "corequisites" in raw:
            raw["corequisites"] = [c for c in raw["corequisites"] if c in known]
            if not raw["corequisites"]:
                del raw["corequisites"]

    broken = 0
    while True:
        graph = DependencyGraph.from_courses(parse_course(c) for c in courses.values())
        cycle = graph.find_cycle()
        if cycle is None:
            break
        before, after = cycle[-2], cycle[-1]
        raw = courses[after]
        raw["prerequisites"] = remove_ref(raw["prerequisites"], before)
        if raw["prerequisites"] is None:
            del raw["prerequisites"]
        broken += 1
    # "Take A before or with B" can't hold if B must come strictly before A.
    contradictions = 0
    for raw in courses.values():
        if "concurrent" not in raw:
            continue
        later = graph.descendants(course_id(raw))
        for ref in sorted(referenced_courses(parse_prereq(raw["concurrent"]))):
            if ref in later:
                raw["concurrent"] = remove_ref(raw["concurrent"], ref)
                contradictions += 1
                if raw["concurrent"] is None:
                    del raw["concurrent"]
                    break
    print(
        f"Courses: {len(courses)} ({broken} prerequisite cycle edges, "
        f"{contradictions} contradictory pre- or corequisites removed)"
    )
    return sorted(courses.values(), key=lambda c: (c["subject"], _number_key(c["number"])))


def _number_key(number: str) -> tuple[int, str]:
    match = re.match(r"\d+", number)
    return (int(match.group()) if match else 0, number)


def finish_requirements(
    raw_requirements: list[dict[str, Any]], home: str | None, known: set[str]
) -> list[dict[str, Any]]:
    """Refine text rules, drop unknown courses, and drop what's left with nothing to check."""
    subjects = {c.split()[0] for c in known}
    requirements = []
    for original in raw_requirements:
        subject = original.get("match", {}).get("subject")
        if subject and subject not in subjects:
            # "Three Tier II studio courses" read as a subject "II": keep the wording only
            n = original.get("count") or 1
            original = {
                "id": original["id"],
                "name": original["name"],
                "kind": "credits",
                "credits": 3 * n,
                "match": {"text": original["name"].split(": ", 1)[-1]},
            }
        req = refine_text_requirement(original, home, subjects)
        if req is None:
            continue
        if "courses" in req:
            req["courses"] = [c for c in req["courses"] if c in known]
            # A list with a subject rule ("COMP 311 or COMP 420+") can't run out of options.
            open_rule = bool(req.get("match", {}).get("subject"))
            if not req["courses"] and not open_rule:
                continue
            if req["kind"] == "choose" and not open_rule:
                req["count"] = min(req["count"], len(req["courses"]))
        if "match" in req and "exclude" in req["match"]:
            req["match"]["exclude"] = [c for c in req["match"]["exclude"] if c in known]
        requirements.append(req)
    return requirements


def load_programs(known: set[str]) -> list[dict[str, Any]]:
    programs = []
    for page in sorted(CACHE.glob("undergraduate__programs-study__*.html")):
        slug = page.stem.removeprefix("undergraduate__programs-study__")
        if not slug:
            continue
        html = page.read_text(encoding="utf-8")
        raw = parse_program_page(html, slug)
        if raw is None:
            print(f"  skip program {slug}: no requirements table")
            continue
        if slug in SPECS:
            for problem in apply_spec(raw, page_sections(html), SPECS[slug], known):
                print(f"  {slug}: {problem}")
        home = Counter(
            c.split()[0]
            for r in raw["requirements"]
            if r.get("kind") == "all"
            for c in r.get("courses", [])
        ).most_common(1)
        home_subject = home[0][0] if home else None
        raw["requirements"] = finish_requirements(raw["requirements"], home_subject, known)
        for group in raw.get("concentrations", []):
            for option in group["options"]:
                option["requirements"] = finish_requirements(
                    option["requirements"], home_subject, known
                )
                option["focus"] = [c for c in option["focus"] if c in known]
                base_ids = {r["id"] for r in raw["requirements"]}
                option["replaces"] = [r for r in option["replaces"] if r in base_ids]
        if not raw["requirements"] and not raw.get("concentrations"):
            print(f"  skip program {slug}: no usable requirements")
            continue
        try:
            parse_program(raw)
        except (ValueError, KeyError) as exc:
            print(f"  skip program {slug}: {exc}")
            continue
        programs.append(raw)
    print(f"Programs: {len(programs)}")
    return programs


def keep_undergraduate(
    courses: list[dict[str, Any]], programs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Drop graduate-only courses (700+) unless a program lists them, to keep data small."""
    referenced = {
        c
        for p in programs
        for reqs in [
            p["requirements"],
            *(o["requirements"] for g in p.get("concentrations", []) for o in g["options"]),
        ]
        for r in reqs
        for c in r.get("courses", [])
    }
    kept = [c for c in courses if _number_key(c["number"])[0] < 700 or course_id(c) in referenced]
    known = {course_id(c) for c in kept}
    for raw in kept:
        if "prerequisites" in raw:
            pruned = prune(raw["prerequisites"], known)
            if pruned is None:
                del raw["prerequisites"]
            else:
                raw["prerequisites"] = pruned
        if "corequisites" in raw:
            raw["corequisites"] = [c for c in raw["corequisites"] if c in known] or None
            if raw["corequisites"] is None:
                del raw["corequisites"]
    print(f"Kept {len(kept)} undergraduate (or program-listed) courses")
    return kept


def main() -> None:
    if not CACHE.exists():
        raise SystemExit("No cached pages. Run scripts/fetch_unc_catalog.py first.")
    courses = load_courses()
    programs = load_programs({course_id(c) for c in courses})
    courses = keep_undergraduate(courses, programs)

    lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in courses)
    (DATA / "courses.json").write_text(
        f'{{"_notice": {json.dumps(NOTICE)},\n"courses": [\n{lines}\n]}}\n', encoding="utf-8"
    )
    program_dir = DATA / "programs"
    for old in program_dir.glob("*.json"):
        if not old.name.startswith("gened_"):
            old.unlink()
    for program in programs:
        path = program_dir / f"{program['id'].lower()}.json"
        path.write_text(json.dumps(program, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {DATA / 'courses.json'} and {len(programs)} program files")


if __name__ == "__main__":
    main()
