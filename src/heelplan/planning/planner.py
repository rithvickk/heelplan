"""Generate a semester-by-semester plan to graduation.

The algorithm, in five passes (each one is a method below):

1. **Evaluate.** Which requirements do the student's completed courses already satisfy?
2. **Select.** For each unmet requirement, pick courses. Reuse courses already in the
   plan when they double-count across programs; otherwise suggest the cheapest
   catalog course; otherwise add a placeholder ("any FC-AESTH course").
3. **Close over prerequisites.** Repeatedly add whatever the selected courses need,
   choosing the cheapest branch of each OR, until nothing new is added (a fixed point).
4. **Schedule.** Walk forward one semester at a time. A course is eligible once its
   prerequisites were met in an *earlier* semester and it's offered that season.
   Eligible courses are taken in order of "chain height", longest dependency chain
   first, so long sequences (COMP 110 -> 210 -> 211 -> 301 -> ...) start early.
   This is greedy *list scheduling*, a classic heuristic. It's fast and usually good,
   but not guaranteed optimal; Phase 5 compares it with a constraint solver.
5. **Fill.** Place placeholders and free electives into the lightest semesters until
   the plan reaches 120 credits.

**Front-loading gen eds.** Advisors want general education done early, but steps 4-5
on their own push gen-ed placeholders to whatever room is left at the end. So steps 4-5
run several times: first reserving up to two gen-ed slots per semester *before* courses
are scheduled, then one, then none (the plain greedy plan). The most front-loaded
attempt wins, as long as it's no worse than the plain plan: no extra unscheduled
courses, no later graduation, and no later finish for required courses.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course
from heelplan.common import Grade, Season, Term
from heelplan.planning.models import (
    CompletedCourse,
    ItemKind,
    Plan,
    PlannedItem,
    PlannedSemester,
    StudentProfile,
    format_credits,
)
from heelplan.prerequisites.expressions import courses_to_satisfy, describe, is_satisfied, unmet
from heelplan.prerequisites.graph import CycleError, DependencyGraph
from heelplan.requirements.evaluator import ProgramProgress, evaluate_program
from heelplan.requirements.models import Program, ProgramKind, Requirement, RequirementKind

GRADUATION_CREDITS = 120
PLACEHOLDER_CREDITS = 3
MAX_COURSES_PER_SUBJECT_PER_SEMESTER = 3
# When planning ahead we assume future courses are passed with a grade that meets any
# minimum. The plan is "what's possible", not a prediction.
_ASSUMED_GRADE = Grade.A
_PROGRAM_ORDER = {ProgramKind.MAJOR: 0, ProgramKind.MINOR: 1, ProgramKind.GEN_ED: 2}
# Gen-ed slots reserved per semester, most aggressive first. 0 = the plain greedy plan.
FRONT_LOAD_LEVELS = (2, 1, 0)
# Highest per-semester load HeelPlan will suggest when a plan runs late (UNC's usual cap)
MAX_SUGGESTED_CREDITS = 18


class UnknownProgramError(KeyError):
    pass


def semesters_between(first: Term, last: Term) -> int:
    """Fall/spring semesters from ``first`` to ``last``, both included."""
    count, term = 1, first
    while term < last:
        term = term.next_regular()
        count += 1
    return count


def semesters_until_graduation(class_year: int, next_term: Term) -> int:
    """Fall/spring semesters left in a standard four-year timeline, counting ``next_term``.

    A first-year starting in the fall has 8; a senior in the spring has 1.
    """
    this_year = 2 if next_term.season is Season.FALL else 1
    return max(1, (4 - class_year) * 2 + this_year)


@dataclass
class _Attempt:
    """One run of steps 4-5 with a given number of reserved gen-ed slots per semester."""

    semesters: list[PlannedSemester]
    unscheduled: set[str]
    warnings: list[str]

    def quality(self) -> tuple[int, Term | None, Term | None]:
        """Lower is better: (unscheduled courses, last term, last required course's term)."""
        required = [
            s.term
            for s in self.semesters
            for i in s.items
            if i.kind is ItemKind.COURSE and not i.flexible
        ]
        last = self.semesters[-1].term if self.semesters else None
        return len(self.unscheduled), last, max(required, default=None)


def _no_worse(candidate: _Attempt, baseline: _Attempt) -> bool:
    mine, base = candidate.quality(), baseline.quality()
    if mine[0] > base[0]:
        return False
    return all(m is None or b is None or m <= b for m, b in zip(mine[1:], base[1:], strict=True))


@dataclass
class _Selection:
    """Courses chosen for the plan, why each was chosen, plus unfillable slots."""

    reasons: dict[str, list[str]] = field(default_factory=dict)
    flexible: set[str] = field(default_factory=set)
    placeholders: list[PlannedItem] = field(default_factory=list)
    gen_ed_placeholders: list[PlannedItem] = field(default_factory=list)  # front-loaded

    def add(self, course_id: str, reason: str, *, flexible: bool = False) -> None:
        is_new = course_id not in self.reasons
        reasons = self.reasons.setdefault(course_id, [])
        if reason not in reasons:
            reasons.append(reason)
        if flexible and is_new:
            self.flexible.add(course_id)
        elif not flexible:
            self.flexible.discard(course_id)  # required somewhere -> no longer optional


class DegreePlanner:
    def __init__(
        self,
        catalog: Catalog,
        programs: Mapping[str, Program],
        default_gen_ed_id: str | None = None,
    ) -> None:
        self._catalog = catalog
        self._programs = dict(programs)
        self._default_gen_ed_id = default_gen_ed_id
        self._graph = DependencyGraph.from_courses(catalog.courses())
        self._slot_credits: dict[Requirement, float] = {}

    # ------------------------------------------------------------------ public API

    def generate(self, profile: StudentProfile) -> Plan:
        plan = self._generate(profile)
        late = plan.projected_graduation is not None and (
            plan.projected_graduation > plan.expected_graduation
        )
        if not late:
            return plan
        # Would a heavier load finish on time? Suggest the lightest one that does.
        for credits in range(profile.max_credits_per_semester + 1, MAX_SUGGESTED_CREDITS + 1):
            heavier = self._generate(replace(profile, max_credits_per_semester=credits))
            if heavier.on_track:
                tip = (
                    f"Taking up to {credits} credits per semester would let you graduate "
                    f"by {plan.expected_graduation}."
                )
                return replace(plan, warnings=(*plan.warnings, tip), suggested_max_credits=credits)
        tip = (
            f"Even {max(MAX_SUGGESTED_CREDITS, profile.max_credits_per_semester)} credits "
            f"per semester can't finish by "
            f"{plan.expected_graduation}. Pick a later graduation term, or plan summer courses "
            "with your advisor."
        )
        return replace(plan, warnings=(*plan.warnings, tip))

    def _generate(self, profile: StudentProfile) -> Plan:
        warnings: list[str] = []
        programs = self._resolve_programs(profile.program_ids)
        grades = best_grades(profile.completed)
        passed = {course_id for course_id, grade in grades.items() if grade.is_passing}
        for course_id in sorted(passed - {c.course_id for c in self._catalog.courses()}):
            warnings.append(
                f"{course_id} isn't in HeelPlan's catalog yet, so it only counts toward "
                "your total credits, not specific requirements."
            )

        # 1. Evaluate
        progress = tuple(
            evaluate_program(p, passed, self._catalog, profile.satisfied_requirements)
            for p in programs
        )

        # 2. Select
        selection = _Selection()
        for program_progress in progress:
            self._select_for_program(program_progress, passed, selection, warnings)

        # 3. Close over prerequisites
        self._add_prerequisites(selection, grades, passed, warnings)

        # 4 + 5. Schedule and fill, trying to front-load gen eds (see module docstring)
        if profile.target_graduation is not None:
            expected = semesters_between(profile.next_term, profile.target_graduation)
        else:
            expected = semesters_until_graduation(profile.class_year, profile.next_term)
        limit = expected + profile.extra_semesters_allowed
        earned = self._credits_earned(profile, passed, warnings)
        attempts = [
            self._schedule_and_fill(profile, selection, grades, earned, expected, limit, level)
            for level in FRONT_LOAD_LEVELS
        ]
        baseline = attempts[-1]
        chosen = next(a for a in attempts if _no_worse(a, baseline))
        semesters, unscheduled = chosen.semesters, chosen.unscheduled
        warnings.extend(chosen.warnings)
        for semester in semesters:
            semester.items.sort(key=lambda i: (i.kind is ItemKind.PLACEHOLDER, i.label))

        expected_graduation = _advance(profile.next_term, expected - 1)
        projected_graduation = semesters[-1].term if semesters else None
        planned_credits = sum(s.credits for s in semesters)
        on_track = (
            not unscheduled
            and earned + planned_credits >= GRADUATION_CREDITS
            and (projected_graduation is None or projected_graduation <= expected_graduation)
        )
        if projected_graduation is not None and projected_graduation > expected_graduation:
            warnings.append(
                f"This plan finishes in {projected_graduation}, after your graduation "
                f"goal of {expected_graduation}."
            )

        return Plan(
            semesters=tuple(semesters),
            progress=progress,
            warnings=tuple(warnings),
            credits_earned=earned,
            projected_total_credits=earned + planned_credits,
            expected_graduation=expected_graduation,
            projected_graduation=projected_graduation,
            on_track=on_track,
        )

    # ------------------------------------------------------------------ helpers

    def _schedule_and_fill(
        self,
        profile: StudentProfile,
        selection: _Selection,
        grades: Mapping[str, Grade],
        earned: float,
        expected: int,
        limit: int,
        gen_eds_per_semester: int,
    ) -> _Attempt:
        warnings: list[str] = []
        per_semester = min(
            gen_eds_per_semester, profile.max_credits_per_semester // PLACEHOLDER_CREDITS
        )
        reserved: dict[int, list[PlannedItem]] = {}
        leftover = list(selection.gen_ed_placeholders)
        if per_semester > 0:
            index = 0
            while leftover and index < expected:
                reserved[index] = leftover[:per_semester]
                leftover = leftover[per_semester:]
                index += 1

        semesters, unscheduled = self._schedule_courses(
            profile, selection, grades, expected, limit, warnings, reserved
        )
        for placeholder in leftover + selection.placeholders:
            self._place(placeholder, semesters, profile, limit, warnings)
        self._add_free_electives(semesters, earned, profile, limit, warnings)
        while semesters and not semesters[-1].items:
            semesters.pop()
        return _Attempt(semesters, unscheduled, warnings)

    def _resolve_programs(self, program_ids: Iterable[str]) -> list[Program]:
        ids = list(dict.fromkeys(program_ids))  # de-duplicate, keep order
        unknown = [pid for pid in ids if pid not in self._programs]
        if unknown:
            raise UnknownProgramError(f"Unknown program(s): {', '.join(unknown)}")
        programs = [self._programs[pid] for pid in ids]
        has_gen_ed = any(p.kind is ProgramKind.GEN_ED for p in programs)
        if not has_gen_ed and self._default_gen_ed_id in self._programs:
            programs.append(self._programs[self._default_gen_ed_id])
        return sorted(programs, key=lambda p: _PROGRAM_ORDER[p.kind])

    def _cost(self, course_id: str, passed: set[str]) -> int:
        """Rough price of adding a course: itself plus its not-yet-passed ancestors."""
        if course_id not in self._graph.nodes:
            return 1
        return 1 + len(self._graph.ancestors(course_id) - passed)

    def _select_for_program(
        self,
        program_progress: ProgramProgress,
        passed: set[str],
        selection: _Selection,
        warnings: list[str],
    ) -> None:
        program = program_progress.program
        used = {c for rp in program_progress.requirements for c in rp.applied}
        home = _home_subject(program)
        placeholders = (
            selection.gen_ed_placeholders
            if program.kind is ProgramKind.GEN_ED
            else selection.placeholders
        )

        for rp in program_progress.requirements:
            if rp.satisfied:
                continue
            req = rp.requirement
            reason = f"{program.name}: {req.name}"

            if req.kind is RequirementKind.ALL:
                for course_id in rp.missing_courses:
                    if course_id in self._catalog:
                        selection.add(course_id, reason)
                        used.add(course_id)
                    else:
                        warnings.append(f"{reason} lists {course_id}, which isn't in the catalog.")
                        placeholders.append(
                            PlannedItem(
                                course_id,
                                PLACEHOLDER_CREDITS,
                                ItemKind.PLACEHOLDER,
                                reasons=(reason,),
                            )
                        )
                continue

            need_count, need_credits = rp.remaining_count, rp.remaining_credits
            # Prefer courses already in the plan (double-counting across programs) ...
            already_planned = [
                course
                for course_id in selection.reasons
                if (req.overlaps or course_id not in used)
                and (course := self._catalog.get(course_id)) is not None
                and req.matcher.matches(course)
            ]
            # ... then suggest catalog courses, cheapest first. For attribute rules
            # (gen eds) we don't presume to pick a course for the student.
            suggestions = []
            # Prerequisites already in the plan cost nothing extra.
            have = passed | set(selection.reasons)
            if req.matcher.attribute is None and not req.matcher.not_subjects:
                suggestions = sorted(
                    (
                        c
                        for c in self._catalog.courses()
                        if req.matcher.matches(c)
                        and c.credits > 0
                        and c.course_id not in passed
                        and c.course_id not in used
                        and c.course_id not in selection.reasons
                    ),
                    key=lambda c: (
                        _unlikely_suggestion(c),
                        c.subject != home,
                        # "19.5 credit hours of electives": full-size courses, not a pile
                        # of 1-credit workshops.
                        -c.credits if req.kind is RequirementKind.CREDITS else 0,
                        # From an explicit list, prefer the introductory option; for open
                        # rules ("any COMP 420+"), prefer the fewest extra prerequisites.
                        0 if req.matcher.is_rule_based else c.level,
                        self._cost(c.course_id, have),
                        c.level,
                        c.course_id,
                    ),
                )

            for course in already_planned + suggestions:
                if not _still_needed(req.kind, need_count, need_credits):
                    break
                selection.add(course.course_id, reason, flexible=course in suggestions)
                used.add(course.course_id)
                need_count -= 1
                need_credits -= course.credits

            if _still_needed(req.kind, need_count, need_credits):
                slots = (
                    need_count
                    if req.kind is RequirementKind.CHOOSE
                    else math.ceil(need_credits / PLACEHOLDER_CREDITS)
                )
                description = req.matcher.describe()
                label = req.name if description in req.name else f"{req.name}: {description}"
                if req.overlaps:
                    # Meant to be met by a course you take anyway (a research-intensive
                    # major course, say), so it's a reminder, not an extra course.
                    label += " (choose a course that also counts toward something else)"
                for _ in range(slots):
                    placeholders.append(
                        PlannedItem(
                            label=label,
                            credits=self._placeholder_credits(req),
                            kind=ItemKind.PLACEHOLDER,
                            reasons=(reason,),
                            flexible=True,
                        )
                    )

    def _placeholder_credits(self, req: Requirement) -> float:
        """Credits to hold for an unnamed course: 0 for a requirement that double-counts,
        otherwise what matching courses usually carry (1 for Lifetime Fitness), at most 3."""
        if req.overlaps:
            return 0
        if req not in self._slot_credits:
            sizes = Counter(c.credits for c in self._catalog.courses() if req.matcher.matches(c))
            typical = sizes.most_common(1)[0][0] if sizes else PLACEHOLDER_CREDITS
            self._slot_credits[req] = min(PLACEHOLDER_CREDITS, typical) or PLACEHOLDER_CREDITS
        return self._slot_credits[req]

    def _add_prerequisites(
        self,
        selection: _Selection,
        grades: Mapping[str, Grade],
        passed: set[str],
        warnings: list[str],
    ) -> None:
        queue = list(selection.reasons)
        while queue:
            course_id = queue.pop(0)
            course = self._catalog.get(course_id)
            if course is None:
                continue
            if course.prerequisites is not None:
                assumed = {**grades, **dict.fromkeys(selection.reasons, _ASSUMED_GRADE)}
                needed = courses_to_satisfy(
                    course.prerequisites, assumed, cost=lambda c: self._cost(c, passed)
                )
                for prereq_id in sorted(needed):
                    if prereq_id not in self._catalog:
                        warnings.append(
                            f"{course_id} requires {prereq_id}, which isn't in the catalog yet."
                        )
                        continue
                    if prereq_id in grades:
                        warnings.append(
                            f"Your grade in {prereq_id} ({grades[prereq_id].value}) doesn't meet "
                            f"the minimum required for {course_id}, so the plan includes a retake."
                        )
                    selection.add(prereq_id, f"Prerequisite for {course_id}")
                    queue.append(prereq_id)
            for coreq_id in sorted(course.corequisites):
                if coreq_id in self._catalog and coreq_id not in passed | set(selection.reasons):
                    selection.add(coreq_id, f"Corequisite of {course_id}")
                    queue.append(coreq_id)

    def _can_take(self, course_id: str, grades: Mapping[str, Grade], term: Term) -> bool:
        course = self._catalog.require(course_id)
        if not course.is_offered_in(term.season):
            return False
        return course.prerequisites is None or is_satisfied(course.prerequisites, grades)

    def _schedule_courses(
        self,
        profile: StudentProfile,
        selection: _Selection,
        grades: Mapping[str, Grade],
        expected: int,
        limit: int,
        warnings: list[str],
        reserved: Mapping[int, list[PlannedItem]],
    ) -> tuple[list[PlannedSemester], set[str]]:
        """Step 4. ``reserved`` holds items placed in a semester before any course is."""
        pending = {c for c in selection.reasons if c in self._catalog}
        heights: dict[str, int] = {}
        try:
            heights = DependencyGraph.from_courses(
                self._catalog.courses(), restrict_to=pending
            ).chain_heights()
        except CycleError as exc:
            warnings.append(f"Course data contains a prerequisite cycle ({exc}).")

        planned_grades = dict(grades)
        semesters: list[PlannedSemester] = []
        term = profile.next_term
        for index in range(limit):
            if not pending and index >= expected:
                break
            semester = PlannedSemester(term, list(reserved.get(index, [])))
            self._fill_semester(
                semester,
                pending,
                planned_grades,
                heights,
                selection,
                profile.max_credits_per_semester,
            )
            semesters.append(semester)
            # Courses count as "done" only for *later* semesters.
            for item in semester.items:
                if item.course_id is not None:
                    planned_grades[item.course_id] = _ASSUMED_GRADE
            term = term.next_regular()

        for course_id in sorted(pending):
            course = self._catalog.require(course_id)
            missing = unmet(course.prerequisites, planned_grades) if course.prerequisites else None
            why = (
                f"prerequisites not met: {describe(missing)}"
                if missing
                else "not enough room under your credit limit"
            )
            warnings.append(f"Couldn't fit {course_id} within {limit} semesters ({why}).")
        return semesters, pending

    def _fill_semester(
        self,
        semester: PlannedSemester,
        pending: set[str],
        grades: Mapping[str, Grade],
        heights: Mapping[str, int],
        selection: _Selection,
        max_credits: int,
    ) -> None:
        eligible = [c for c in pending if self._can_take(c, grades, semester.term)]
        eligible_set = set(eligible)
        eligible.sort(
            key=lambda c: (
                -heights.get(c, 0),  # longest chain first
                c in selection.flexible,  # required before optional
                self._catalog.require(c).level,
                c,
            )
        )
        per_subject: Counter[str] = Counter()
        for course_id in eligible:
            if course_id not in pending:  # already added as someone's corequisite
                continue
            course = self._catalog.require(course_id)
            bundle = [course] + [
                self._catalog.require(co) for co in sorted(course.corequisites) if co in pending
            ]
            if any(c.course_id not in eligible_set for c in bundle[1:]):
                continue
            if semester.credits + sum(c.credits for c in bundle) > max_credits:
                continue
            if per_subject[course.subject] >= MAX_COURSES_PER_SUBJECT_PER_SEMESTER:
                continue
            for c in bundle:
                semester.items.append(
                    PlannedItem(
                        label=f"{c.course_id}: {c.title}",
                        credits=c.credits,
                        kind=ItemKind.COURSE,
                        course_id=c.course_id,
                        reasons=tuple(selection.reasons[c.course_id]),
                        flexible=c.course_id in selection.flexible,
                    )
                )
                pending.discard(c.course_id)
                per_subject[c.subject] += 1

    def _credits_earned(
        self, profile: StudentProfile, passed: set[str], warnings: list[str]
    ) -> float:
        from_courses = sum(
            course.credits for cid in passed if (course := self._catalog.get(cid)) is not None
        )
        if profile.credits_earned is None:
            return from_courses
        if profile.credits_earned < from_courses:
            warnings.append(
                f"You reported {format_credits(profile.credits_earned)} credits, but your "
                f"listed courses add up to {format_credits(from_courses)}; using that."
            )
            return from_courses
        return profile.credits_earned

    def _place(
        self,
        item: PlannedItem,
        semesters: list[PlannedSemester],
        profile: StudentProfile,
        limit: int,
        warnings: list[str],
    ) -> bool:
        """Put ``item`` in the lightest semester with room, adding one if allowed."""
        cap = profile.max_credits_per_semester
        candidates = [s for s in semesters if s.credits + item.credits <= cap]
        if not candidates and len(semesters) < limit:
            last = semesters[-1].term.next_regular() if semesters else profile.next_term
            semesters.append(PlannedSemester(last))
            candidates = [semesters[-1]]
        if not candidates:
            warnings.append(
                f"No room for '{item.label}' within {limit} semesters at "
                f"{cap} credits per semester."
            )
            return False
        target = min(candidates, key=lambda s: (s.credits, s.term))
        target.items.append(item)
        return True

    def _add_free_electives(
        self,
        semesters: list[PlannedSemester],
        earned: float,
        profile: StudentProfile,
        limit: int,
        warnings: list[str],
    ) -> None:
        total = earned + sum(s.credits for s in semesters)
        cap = profile.max_credits_per_semester
        while total < GRADUATION_CREDITS:
            deficit = GRADUATION_CREDITS - total
            # Use leftover gaps (e.g. 1 credit in a 14-credit semester) before adding a
            # whole new semester: a 1-credit elective is better than graduating late.
            best_room = max((cap - s.credits for s in semesters), default=0)
            credits = min(PLACEHOLDER_CREDITS, deficit)
            if 0 < best_room < credits:
                credits = best_room
            item = PlannedItem(
                label="Free elective"
                if credits == PLACEHOLDER_CREDITS
                else f"Free elective ({format_credits(credits)} cr)",
                credits=credits,
                kind=ItemKind.PLACEHOLDER,
                reasons=(f"Reach {GRADUATION_CREDITS} total credits to graduate",),
                flexible=True,
            )
            if not self._place(item, semesters, profile, limit, warnings):
                break
            total += credits


_UNLIKELY_TITLE = re.compile(
    r"independent study|research|thesis|internship|practicum|directed (?:reading|study)|"
    r"special topics|tutorial|study abroad|first-year seminar",
    re.I,
)


def _home_subject(program: Program) -> str | None:
    """The program's home department (COMP for CS), from the courses it requires outright.

    Elective lists often mix in approved courses from other departments (the CS B.A.
    list has more INLS than COMP courses), so suggestions prefer the home department.
    """
    required = [r for r in program.requirements if r.kind is RequirementKind.ALL] or list(
        program.requirements
    )
    subjects = Counter(c.split()[0] for r in required for c in r.matcher.courses)
    return subjects.most_common(1)[0][0] if subjects else None


def _unlikely_suggestion(course: Course) -> bool:
    """Courses an advisor wouldn't pick for a student by default: they need arranging
    (research, internships) or only make sense paired with another course (labs)."""
    lab_only = course.number.endswith("L") and course.credits <= 2
    return lab_only or _UNLIKELY_TITLE.search(course.title) is not None


def best_grades(completed: Iterable[CompletedCourse]) -> dict[str, Grade]:
    """Course ID -> best grade across attempts (students retake courses)."""
    best: dict[str, Grade] = {}
    for record in completed:
        current = best.get(record.course_id)
        if current is None or record.earned.rank() > current.rank():
            best[record.course_id] = record.earned
    return best


def _still_needed(kind: RequirementKind, need_count: int, need_credits: float) -> bool:
    return need_count > 0 if kind is RequirementKind.CHOOSE else need_credits > 0


def _advance(term: Term, steps: int) -> Term:
    for _ in range(steps):
        term = term.next_regular()
    return term
