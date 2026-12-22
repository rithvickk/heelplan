"""Degree requirement models.

A ``Program`` (CS B.S., the gen-ed curriculum, a minor) is an ordered list of
``Requirement``s, versioned by catalog year. Each requirement says *how many* of
*which* courses are needed:

- ALL      every listed course             ("COMP 110, 210, 211, 301")
- CHOOSE   ``count`` matching courses       ("five COMP courses numbered 420+")
- CREDITS  ``credits`` of matching courses  ("9 credits of BUSI 500+")

"Which courses" is a ``CourseMatcher``: an explicit list, a subject plus level
range, a gen-ed attribute, or a combination of these. A matcher with only ``text``
is a rule copied from the catalog that HeelPlan can't check automatically
("an approved capstone experience"): it matches no course, so the planner shows it
as a placeholder for the student to confirm with an advisor. Adding a new major means
writing a new JSON file, not new code. That is the extensibility requirement.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import Enum

from heelplan.catalog.models import Course
from heelplan.common import normalize_course_id


class RequirementKind(Enum):
    ALL = "all"
    CHOOSE = "choose"
    CREDITS = "credits"


class ProgramKind(Enum):
    MAJOR = "major"
    MINOR = "minor"
    GEN_ED = "gen_ed"


@dataclass(frozen=True)
class CourseMatcher:
    courses: frozenset[str] = frozenset()
    subject: str | None = None
    min_level: int | None = None
    max_level: int | None = None
    # A gen-ed code such as "FC-QUANT". Alternatives are separated by "|"
    # ("FY-SEMINAR|FY-LAUNCH") and a trailing "*" matches a family ("HI-*").
    attribute: str | None = None
    exclude: frozenset[str] = frozenset()
    # Any course *outside* these subjects, e.g. {"BUSI"} for "15 hours outside the business school"
    not_subjects: frozenset[str] = frozenset()
    text: str = ""  # catalog wording, for rules HeelPlan can't check automatically

    def __post_init__(self) -> None:
        object.__setattr__(self, "courses", frozenset(normalize_course_id(c) for c in self.courses))
        object.__setattr__(self, "exclude", frozenset(normalize_course_id(c) for c in self.exclude))
        if self.subject is not None:
            object.__setattr__(self, "subject", self.subject.strip().upper())
        if self.attribute is not None:
            object.__setattr__(self, "attribute", self.attribute.strip().upper())
        object.__setattr__(
            self, "not_subjects", frozenset(s.strip().upper() for s in self.not_subjects)
        )
        if not (self.courses or self.subject or self.attribute or self.not_subjects or self.text):
            raise ValueError(
                "A CourseMatcher needs courses, a subject, an attribute, not_subjects, or text"
            )

    @property
    def is_rule_based(self) -> bool:
        """True if any course could match (not just an explicit list)."""
        return self.subject is not None or self.attribute is not None or bool(self.not_subjects)

    def matches(self, course: Course) -> bool:
        if course.course_id in self.exclude:
            return False
        if course.course_id in self.courses:
            return True
        if not self.is_rule_based:
            return False
        if self.subject is not None and course.subject != self.subject:
            return False
        if course.subject in self.not_subjects:
            return False
        if self.min_level is not None and course.level < self.min_level:
            return False
        if self.max_level is not None and course.level > self.max_level:
            return False
        return self.attribute is None or _has_attribute(self.attribute, course.gen_eds)

    def describe(self) -> str:
        parts: list[str] = []
        if self.courses:
            parts.append(", ".join(sorted(self.courses)))
        if self.subject is not None:
            rule = f"{self.subject} courses"
            if self.min_level is not None and self.max_level is not None:
                rule += f" numbered {self.min_level}-{self.max_level}"
            elif self.min_level is not None:
                rule += f" numbered {self.min_level}+"
            parts.append(rule)
        if self.not_subjects:
            parts.append(f"any course outside {', '.join(sorted(self.not_subjects))}")
        if self.attribute is not None:
            codes = " or ".join(a.replace("*", "...") for a in self.attribute.split("|"))
            parts.append(f"any {codes} course")
        if not parts and self.text:
            return self.text
        return " or ".join(parts)


def _has_attribute(pattern: str, gen_eds: frozenset[str]) -> bool:
    for wanted in pattern.split("|"):
        if wanted.endswith("*"):
            if any(code.startswith(wanted[:-1]) for code in gen_eds):
                return True
        elif wanted in gen_eds:
            return True
    return False


@dataclass(frozen=True)
class Requirement:
    id: str
    name: str
    kind: RequirementKind
    matcher: CourseMatcher
    count: int = 0
    credits: float = 0
    notes: str = ""
    # True if this requirement may reuse a course that already counted toward another
    # requirement in the same program (e.g. a research course that is also a focus capacity).
    overlaps: bool = False

    def __post_init__(self) -> None:
        if self.kind is RequirementKind.ALL and (
            not self.matcher.courses or self.matcher.is_rule_based
        ):
            raise ValueError(f"{self.id}: an ALL requirement must list explicit courses only")
        if self.kind is RequirementKind.CHOOSE and self.count <= 0:
            raise ValueError(f"{self.id}: a CHOOSE requirement needs count > 0")
        if self.kind is RequirementKind.CREDITS and self.credits <= 0:
            raise ValueError(f"{self.id}: a CREDITS requirement needs credits > 0")


@dataclass(frozen=True)
class Concentration:
    """One answer to a program's question such as "Which concentration?".

    Choosing it changes the program's requirements: ``replaces`` names base requirements
    it takes the place of (a placeholder like "Four courses from a concentration area",
    or every base requirement for a whole separate option), and ``requirements`` are
    added. ``focus`` holds the courses it's about; the planner suggests them first for
    the program's open slots. A "suggested pathway" changes no requirement at all, only
    ``focus``.
    """

    id: str
    name: str
    requirements: tuple[Requirement, ...] = ()
    replaces: frozenset[str] = frozenset()
    focus: frozenset[str] = frozenset()
    description: str = ""


@dataclass(frozen=True)
class ConcentrationGroup:
    """A question with one answer: "Which concentration?", "Which option?", ...

    ``required`` = the catalog says every student picks one (otherwise it's optional,
    like an area of emphasis).
    """

    id: str
    label: str  # "Concentration", "Track", "Option", "Pathway", ...
    required: bool
    options: tuple[Concentration, ...]

    def option(self, option_id: str) -> Concentration | None:
        return next((o for o in self.options if o.id == option_id), None)


@dataclass(frozen=True)
class Program:
    id: str
    name: str
    kind: ProgramKind
    catalog_year: str
    requirements: tuple[Requirement, ...]
    degree: str | None = None
    status: str = "draft"
    source_url: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)
    concentration_groups: tuple[ConcentrationGroup, ...] = ()
    # Courses the chosen concentration(s) are about (see ``with_concentrations``)
    focus: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        ids = [r.id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.id}: requirement IDs must be unique")
        groups = [g.id for g in self.concentration_groups]
        if len(groups) != len(set(groups)):
            raise ValueError(f"{self.id}: concentration group IDs must be unique")

    def group(self, group_id: str) -> ConcentrationGroup | None:
        return next((g for g in self.concentration_groups if g.id == group_id), None)

    def with_concentrations(self, chosen: Mapping[str, str]) -> Program:
        """This program as planned for a student who picked ``chosen`` (group id -> option
        id). Unknown groups or options raise ``ValueError``; unanswered groups keep the
        base requirements."""
        replaced: set[str] = set()
        added: list[Requirement] = []
        focus: set[str] = set()
        names: list[str] = []
        for group_id, option_id in chosen.items():
            group = self.group(group_id)
            option = group.option(option_id) if group else None
            if group is None or option is None:
                raise ValueError(f"{self.name} has no {group_id} option {option_id!r}")
            replaced |= option.replaces
            added.extend(option.requirements)
            focus |= option.focus
            names.append(option.name)
        if not names:
            return self
        return replace(
            self,
            name=f"{self.name} ({', '.join(names)})",
            requirements=(*(r for r in self.requirements if r.id not in replaced), *added),
            focus=frozenset(focus),
        )
