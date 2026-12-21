"""Read a Tar Heel Tracker (UNC's degree audit) and turn it into a HeelPlan profile.

Two steps, kept apart so each is easy to test:

1. :func:`parse_tracker` reads the *text* of the PDF summary into a
   :class:`TrackerReport`: programs, every course row, which requirement headings say
   "Satisfied", and the credit-hour totals. It knows nothing about HeelPlan's catalog.
2. :func:`to_import` maps that report onto HeelPlan: program names to program IDs,
   course rows to catalog courses and grades, satisfied gen-ed headings to
   requirement keys, and guesses the next term and class year.

The PDF itself never reaches this module. The browser pulls the text out with pdf.js
and sends only the text, so on the static demo nothing leaves the student's device.
The text is expected one visual line per line, with the PDF's two body columns read
one after the other (left, then right); see ``trackerText`` in ``web/index.html``.

Everything here is best-effort: the PDF is a human-readable report, not a data format,
and UNC can change its layout. Anything that can't be matched is reported back in
``notes`` so the student can fix it by hand on the next screens.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from heelplan.catalog.catalog import Catalog
from heelplan.common import Grade, Season, Term
from heelplan.requirements.evaluator import requirement_key
from heelplan.requirements.models import Program, ProgramKind

# --------------------------------------------------------------------------- parsing

_SEASONS = {"FALL": Season.FALL, "SPR": Season.SPRING, "SPRING": Season.SPRING}
_COURSE_ROW = re.compile(
    r"^(?P<subject>[A-Z]{2,5})\s+(?P<number>\d{1,3}[A-Z]{0,2}|-{2,})\s+(?P<title>.*?)\s*"
    r"(?P<credits>\d{1,2}\.\d{2})\s+(?P<year>\d{4})\s+(?P<season>Fall|Spring|Spr|Sum\w*|SS\d)"
    r"(?:\s+(?P<grade>[A-Z]{1,2}[+-]?))?\s*$"
)
_HEADING = re.compile(r"^(?:∆\s*)?(?:Overall Requirement\s+)?(Not Satisfied|Satisfied)\s*:\s*(.+)$")
_PROGRAM = re.compile(
    r"(?P<name>[A-Z][A-Za-z&,'() .-]*?\b(?:Major|Minor))\s+\d{4}\s+(?:Fall|Spring|Spr|Sum\w*)"
)
_HOURS = re.compile(
    r"Minimum Degree Hours\s+(?P<required>\d+(?:\.\d+)?)\s+(?P<completed>\d+(?:\.\d+)?)"
    r"(?:\s+(?P<remaining>\d+(?:\.\d+)?))?(?:\s+(?P<progress>\d+(?:\.\d+)?))?"
)
_CATALOG_YEAR = re.compile(r"Catalog Year (\d{4}-\d{4})")
# Grades that mean "no credit": withdrawn, incomplete, absent from exam, not reported
_NO_CREDIT = {"W", "WD", "IN", "AB", "FA", "NR", "AU"}


@dataclass(frozen=True)
class TrackerCourse:
    subject: str
    number: str  # "----" for a general elective (credit with no specific course)
    title: str
    credits: float
    term: Term
    grade: str | None  # None while the course is in progress

    @property
    def course_id(self) -> str | None:
        return None if self.number.startswith("-") else f"{self.subject} {self.number}"


@dataclass(frozen=True)
class TrackerReport:
    programs: tuple[str, ...] = ()
    courses: tuple[TrackerCourse, ...] = ()
    satisfied: frozenset[str] = frozenset()  # requirement headings marked "Satisfied"
    hours_completed: float | None = None
    hours_in_progress: float | None = None
    catalog_year: str | None = None


def parse_tracker(text: str) -> TrackerReport:
    programs: list[str] = []
    courses: dict[tuple[str, str, Term], TrackerCourse] = {}
    satisfied: set[str] = set()
    hours_completed = hours_in_progress = None
    catalog_year = None

    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if (row := _COURSE_ROW.match(line)) is not None:
            course = _course(row)
            # The tracker lists a course once per requirement it counts for: keep one copy.
            courses.setdefault((course.subject, course.number + course.title, course.term), course)
            continue
        if (heading := _HEADING.match(line)) is not None:
            if heading.group(1) == "Satisfied":
                satisfied.add(heading.group(2).strip())
            continue
        for match in _PROGRAM.finditer(line):
            name = match.group("name").strip()
            if name not in programs:
                programs.append(name)
        if hours_completed is None and (hours := _HOURS.search(line)) is not None:
            hours_completed = float(hours.group("completed"))
            if hours.group("progress") is not None:
                hours_in_progress = float(hours.group("progress"))
        if catalog_year is None and (year := _CATALOG_YEAR.search(line)) is not None:
            catalog_year = year.group(1)

    return TrackerReport(
        programs=tuple(programs),
        courses=tuple(courses.values()),
        satisfied=frozenset(satisfied),
        hours_completed=hours_completed,
        hours_in_progress=hours_in_progress,
        catalog_year=catalog_year,
    )


def _course(row: re.Match[str]) -> TrackerCourse:
    season_text = row.group("season").upper()
    season = _SEASONS.get(season_text, Season.SUMMER)
    return TrackerCourse(
        subject=row.group("subject"),
        number=row.group("number"),
        title=row.group("title").strip(),
        credits=float(row.group("credits")),
        term=Term(season, int(row.group("year"))),
        grade=row.group("grade"),
    )


# --------------------------------------------------------------------------- mapping

# Tracker heading (lower case, a distinctive phrase) -> IDEAs requirement ID
GEN_ED_HEADINGS: tuple[tuple[str, str], ...] = (
    ("engl 105", "writing"),
    ("first year seminar", "fy-seminar"),
    ("first-year seminar", "fy-seminar"),
    ("college thriving", "thriving"),
    ("data lab", "data-lab"),
    ("global language", "language"),
    ("aesthetic and interpretive", "fc-aesth"),
    ("creative expression", "fc-create"),
    ("human past", "fc-past"),
    ("ethical and civic", "fc-values"),
    ("global understanding", "fc-global"),
    ("natural scientific", "fc-natsci"),
    ("power and society", "fc-power"),
    ("power, difference", "fc-power"),
    ("quantitative reasoning", "fc-quant"),
    ("ways of knowing", "fc-knowing"),
    ("empirical investigative lab", "fc-lab"),
    ("research and discovery", "research"),
    ("high-impact experience", "high-impact"),
    ("communication beyond carolina", "comm-beyond"),
    ("interdisciplinary course", "interdisciplinary"),
    ("lifetime fitness", "lifetime-fitness"),
    ("foundations of american democracy", "fad"),
)


@dataclass(frozen=True)
class ImportedCourse:
    course_id: str
    grade: str  # a HeelPlan grade code: "A-", "TR", "IP", ...
    credits: float
    title: str


@dataclass(frozen=True)
class TrackerImport:
    program_ids: tuple[str, ...]
    completed: tuple[ImportedCourse, ...]
    satisfied_requirements: tuple[str, ...]
    credits_earned: float | None
    next_term: Term | None
    class_year: int | None
    in_progress: tuple[str, ...] = ()
    other_credit: tuple[str, ...] = ()  # rows that count for hours but not a known course
    notes: tuple[str, ...] = field(default_factory=tuple)


def to_import(
    report: TrackerReport,
    catalog: Catalog,
    programs: Mapping[str, Program],
    gen_ed_id: str | None,
) -> TrackerImport:
    notes: list[str] = []

    program_ids: list[str] = []
    for name in report.programs:
        program_id = match_program(name, programs.values())
        if program_id is None:
            notes.append(f"Couldn't find a HeelPlan program for “{name}”: add it by hand.")
        elif program_id not in program_ids:
            program_ids.append(program_id)

    best: dict[str, Grade] = {}  # a retaken course keeps its best grade
    in_progress: list[str] = []
    other: list[str] = []
    for row in report.courses:
        grade = _grade(row.grade)
        if grade is None:
            continue  # withdrawn, incomplete, ...
        course_id = row.course_id
        if course_id is None or course_id not in catalog:
            # Counts toward total hours (credits_earned) but not specific requirements
            label = course_id or f"{row.subject} elective"
            other.append(f"{label} ({row.credits:g} cr)")
            continue
        if grade is Grade.IN_PROGRESS:
            in_progress.append(course_id)
        if course_id not in best or grade.rank() > best[course_id].rank():
            best[course_id] = grade

    completed = tuple(
        ImportedCourse(course_id, grade.value, course.credits, course.title)
        for course_id, grade in sorted(best.items())
        if (course := catalog.get(course_id)) is not None
    )

    satisfied: list[str] = []
    if gen_ed_id is not None and gen_ed_id in programs:
        headings = [h.lower() for h in report.satisfied]
        for requirement in programs[gen_ed_id].requirements:  # in curriculum order
            phrases = [p for p, rid in GEN_ED_HEADINGS if rid == requirement.id]
            if any(p in h for p in phrases for h in headings):
                satisfied.append(requirement_key(gen_ed_id, requirement.id))

    credits = None
    if report.hours_completed is not None:
        credits = int(report.hours_completed + (report.hours_in_progress or 0))

    terms = [c.term for c in report.courses]
    next_term = _term_after(max(terms)) if terms else None
    class_year = _class_year(report.courses, next_term, credits)
    if not report.courses:
        notes.append("No course rows were found. Is this a Tar Heel Tracker PDF?")

    return TrackerImport(
        program_ids=tuple(program_ids),
        completed=completed,
        satisfied_requirements=tuple(satisfied),
        credits_earned=credits,
        next_term=next_term,
        class_year=class_year,
        in_progress=tuple(sorted(set(in_progress))),
        other_credit=tuple(other),
        notes=tuple(notes),
    )


def match_program(tracker_name: str, programs: Iterable[Program]) -> str | None:
    """``"Computer Science (BA) Second Major"`` -> ``"COMPUTER-SCIENCE-MAJOR-BA"``."""
    kind = ProgramKind.MINOR if re.search(r"\bMinor\b", tracker_name) else ProgramKind.MAJOR
    degree_match = re.search(r"\(([A-Z]{2,5})\)", tracker_name)
    degree = degree_match.group(1) if degree_match else None
    base = re.sub(r"\([^)]*\)|\b(?:Second|Major|Minor)\b", " ", tracker_name)
    base = " ".join(base.split()).lower()

    candidates = [
        p
        for p in programs
        if p.kind is kind
        and _base_name(p.name) == base
        and (degree is None or (p.degree or "").upper() == degree)
    ]
    if not candidates:
        return None
    # Prefer the plain program over its tracks and concentrations ("B.S.—Quantitative...").
    return min(candidates, key=lambda p: (len(p.name), p.id)).id


def _base_name(name: str) -> str:
    before_degree = name.split(",")[0]
    return " ".join(re.sub(r"\b(?:Major|Minor)\b", " ", before_degree).split()).lower()


def _grade(raw: str | None) -> Grade | None:
    if raw is None:
        return Grade.IN_PROGRESS
    if raw in _NO_CREDIT:
        return None
    try:
        return Grade.parse(raw)
    except ValueError:
        return None


def _term_after(term: Term) -> Term:
    """The next fall or spring term (plans don't schedule summers)."""
    if term.season is Season.FALL:
        return Term(Season.SPRING, term.year + 1)
    return Term(Season.FALL, term.year)  # after spring or summer comes fall


def _academic_year(term: Term) -> int:
    return term.year if term.season is Season.FALL else term.year - 1


def _class_year(
    courses: Iterable[TrackerCourse], next_term: Term | None, credits: float | None
) -> int | None:
    """Year in school during ``next_term``, counted from the first term with UNC grades.

    AP and transfer rows (TR, BE) are dated the first term too, but a term with only
    those isn't evidence the student was enrolled, so it's skipped.
    """
    if next_term is None:
        return None
    enrolled = [c.term for c in courses if c.grade not in ("TR", "BE")]
    if enrolled:
        year = _academic_year(next_term) - _academic_year(min(enrolled)) + 1
        return max(1, min(5, year))
    if credits is not None:  # fall back on class standing by credit hours
        return 1 + min(3, int(credits // 30))
    return None
