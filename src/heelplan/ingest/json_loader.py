"""Load catalog, program, section, and seed-enrollment data from JSON files.

Parsing lives here, not in the domain models, so the domain doesn't care whether
data came from JSON, PostgreSQL, or an API. Errors name the file and record, because
"KeyError: 'credits'" with no context is a miserable thing to debug.
"""

from __future__ import annotations

import json
from datetime import time
from pathlib import Path
from typing import Any

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course, MeetingTime, Section, SectionComponent, Weekday
from heelplan.common import Season, Term
from heelplan.enrollment.sources import SectionSeed
from heelplan.prerequisites.expressions import parse_prereq
from heelplan.requirements.models import (
    Concentration,
    ConcentrationGroup,
    CourseMatcher,
    Program,
    ProgramKind,
    Requirement,
    RequirementKind,
)


class DataLoadError(ValueError):
    pass


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataLoadError(f"{path}: {exc}") from exc


def parse_course(raw: dict[str, Any]) -> Course:
    return Course(
        subject=raw["subject"],
        number=str(raw["number"]),
        title=raw["title"],
        credits=raw["credits"],
        description=raw.get("description", ""),
        gen_eds=frozenset(raw.get("gen_eds", [])),
        prerequisites=parse_prereq(raw.get("prerequisites")),
        corequisites=frozenset(raw.get("corequisites", [])),
        concurrent=parse_prereq(raw.get("concurrent")),
        offered=frozenset(Season(s) for s in raw.get("offered", ["fall", "spring"])),
    )


def parse_section(raw: dict[str, Any], term: Term, as_of: str = "") -> Section:
    meetings = tuple(
        MeetingTime(
            days=Weekday.parse_days(m["days"]),
            start=time.fromisoformat(m["start"]),
            end=time.fromisoformat(m["end"]),
            location=m.get("location", ""),
        )
        for m in raw.get("meetings", [])
    )
    return Section(
        course_id=raw["course"],
        section_number=raw["section"],
        term=term,
        instructor=raw.get("instructor", "Not published"),
        meetings=meetings,
        component=SectionComponent(raw.get("component", "LEC")),
        available_seats=raw.get("available_seats"),
        seats_as_of=as_of if raw.get("available_seats") is not None else "",
        mode=raw.get("mode", ""),
    )


def parse_requirement(r: dict[str, Any]) -> Requirement:
    m = r.get("match", {})
    matcher = CourseMatcher(
        courses=frozenset(r.get("courses", [])),
        subject=m.get("subject"),
        min_level=m.get("min_level"),
        max_level=m.get("max_level"),
        attribute=m.get("attribute"),
        exclude=frozenset(m.get("exclude", [])),
        not_subjects=frozenset(m.get("not_subjects", [])),
        text=m.get("text", ""),
    )
    return Requirement(
        id=r["id"],
        name=r["name"],
        kind=RequirementKind(r["kind"]),
        matcher=matcher,
        count=r.get("count", 0),
        credits=r.get("credits", 0),
        notes=r.get("notes", ""),
        overlaps=bool(r.get("overlaps", False)),
    )


def parse_concentration_group(raw: dict[str, Any]) -> ConcentrationGroup:
    return ConcentrationGroup(
        id=raw["id"],
        label=raw["label"],
        required=bool(raw.get("required", False)),
        options=tuple(
            Concentration(
                id=o["id"],
                name=o["name"],
                requirements=tuple(parse_requirement(r) for r in o.get("requirements", [])),
                replaces=frozenset(o.get("replaces", [])),
                focus=frozenset(o.get("focus", [])),
                description=o.get("description", ""),
            )
            for o in raw["options"]
        ),
    )


def parse_program(raw: dict[str, Any]) -> Program:
    return Program(
        id=raw["id"],
        name=raw["name"],
        kind=ProgramKind(raw["kind"]),
        catalog_year=raw["catalog_year"],
        requirements=tuple(parse_requirement(r) for r in raw["requirements"]),
        degree=raw.get("degree"),
        status=raw.get("status", "draft"),
        source_url=raw.get("source_url", ""),
        notes=tuple(raw.get("notes", [])),
        concentration_groups=tuple(
            parse_concentration_group(g) for g in raw.get("concentrations", [])
        ),
    )


def _with_context(label: str, fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except (KeyError, ValueError, TypeError) as exc:
        raise DataLoadError(f"{label}: {exc!r}") from exc


def load_sections(data_dir: Path) -> tuple[list[Section], list[SectionSeed]]:
    sections: list[Section] = []
    seeds: list[SectionSeed] = []
    for path in sorted((data_dir / "sections").glob("*.json")):
        raw = _read_json(path)
        term = _with_context(f"{path.name} term", Term.parse, raw["term"])
        for entry in raw["sections"]:
            label = f"{path.name} {entry.get('course')}-{entry.get('section')}"
            section = _with_context(label, parse_section, entry, term, raw.get("as_of", ""))
            sections.append(section)
            if "enrollment" in entry:
                e = entry["enrollment"]
                seeds.append(
                    SectionSeed(
                        section_id=section.section_id,
                        capacity=e["capacity"],
                        enrolled=e["enrolled"],
                        waitlist_capacity=e.get("waitlist_capacity", 0),
                        waitlist_count=e.get("waitlist_count", 0),
                        reserved_open_seats=e.get("reserved_open_seats", 0),
                    )
                )
    return sections, seeds


def load_catalog(data_dir: Path) -> tuple[Catalog, list[SectionSeed]]:
    path = data_dir / "courses.json"
    raw = _read_json(path)
    courses = [
        _with_context(f"{path.name} {c.get('subject')} {c.get('number')}", parse_course, c)
        for c in raw["courses"]
    ]
    sections, seeds = load_sections(data_dir)
    seeds += load_enrollment_demo(data_dir, {s.section_id for s in sections})
    return Catalog(courses, sections), seeds


def load_enrollment_demo(data_dir: Path, section_ids: set[str]) -> list[SectionSeed]:
    """SIMULATED seat numbers for the waitlist-insight demo (data/enrollment_demo.json).

    Each entry names a real section; ones that aren't in the section data are skipped.
    """
    path = data_dir / "enrollment_demo.json"
    if not path.exists():
        return []
    raw = _read_json(path)
    term = _with_context(f"{path.name} term", Term.parse, raw["term"])
    seeds = []
    for e in raw["sections"]:
        section_id = Section(e["course"], e["section"], term, "").section_id
        if section_id in section_ids:
            seeds.append(
                SectionSeed(
                    section_id=section_id,
                    capacity=e["capacity"],
                    enrolled=e["enrolled"],
                    waitlist_capacity=e.get("waitlist_capacity", 0),
                    waitlist_count=e.get("waitlist_count", 0),
                    reserved_open_seats=e.get("reserved_open_seats", 0),
                )
            )
    return seeds


def load_programs(data_dir: Path) -> dict[str, Program]:
    programs: dict[str, Program] = {}
    for path in sorted((data_dir / "programs").glob("*.json")):
        program = _with_context(path.name, parse_program, _read_json(path))
        if program.id in programs:
            raise DataLoadError(f"{path.name}: duplicate program id {program.id}")
        programs[program.id] = program
    return programs
