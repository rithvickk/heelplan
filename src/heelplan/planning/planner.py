"""Generate a semester-by-semester plan to graduation.

The algorithm, in six passes (each one is a method below):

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
6. **Suggest.** For every placeholder, pick a few real courses the student could take
   that semester, favouring ones that also satisfy another open requirement. Electives
   the planner picked itself ("swappable") get alternatives the same way. Each slot also
   gets the full list of courses that fit it, so the student can pick one.

**Concentrations and picks.** A program is planned with the student's chosen
concentration(s) (``Program.with_concentrations``), and its courses are suggested first.
Courses the student picked for a slot ("I'll take COMP 421 there") are selected before
anything HeelPlan would choose, and scheduled no earlier than the semester picked.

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
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course
from heelplan.common import Grade, Season, Term
from heelplan.planning.models import (
    FREE_ELECTIVE,
    CompletedCourse,
    CourseOption,
    CoursePick,
    ItemKind,
    Plan,
    PlannedItem,
    PlannedSemester,
    StudentProfile,
    format_credits,
)
from heelplan.prerequisites.expressions import courses_to_satisfy, describe, is_satisfied, unmet
from heelplan.prerequisites.graph import CycleError, DependencyGraph
from heelplan.requirements.evaluator import (
    ProgramProgress,
    evaluate_program,
    requirement_key,
)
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
# How many real courses to suggest for each placeholder ("any FC-AESTH course")
OPTIONS_PER_PLACEHOLDER = 5
# How many courses a slot's "pick a course" list offers
ALTERNATIVES_PER_SLOT = 40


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
    flexible: set[str] = field(default_factory=set)  # suggestions, scheduled after the rest
    # Courses filling an elective slot: the slot's requirement, so alternatives can be offered
    picked_for: dict[str, str] = field(default_factory=dict)
    placeholders: list[PlannedItem] = field(default_factory=list)
    gen_ed_placeholders: list[PlannedItem] = field(default_factory=list)  # front-loaded
    # Courses the student picked, and the semester they want each in (None = any)
    pinned: dict[str, Term | None] = field(default_factory=dict)
    required: set[str] = field(default_factory=set)  # listed outright or a prerequisite

    def add(
        self,
        course_id: str,
        reason: str,
        *,
        flexible: bool = False,
        requirement: str | None = None,
    ) -> None:
        """Select ``course_id``. ``requirement`` names the elective slot it fills, if any;
        without one (and not ``flexible``) the course is required outright: a listed
        course or a prerequisite, which no one can swap out."""
        is_new = course_id not in self.reasons
        reasons = self.reasons.setdefault(course_id, [])
        if reason not in reasons:
            reasons.append(reason)
        if requirement is None and not flexible:
            self.required.add(course_id)
        if course_id in self.required and course_id not in self.pinned:
            self.flexible.discard(course_id)
            self.picked_for.pop(course_id, None)
            return
        if requirement is not None:
            # The first slot it fills; it stays choosable even if it also counts elsewhere.
            self.picked_for.setdefault(course_id, requirement)
        if flexible and is_new:
            self.flexible.add(course_id)
        elif not flexible:
            self.flexible.discard(course_id)  # counts toward several things: keep it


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
        self._matching: dict[Requirement, tuple[Course, ...]] = {}

    # ------------------------------------------------------------------ public API

    def generate(self, profile: StudentProfile) -> Plan:
        plan = self._with_load_advice(profile, self._generate(profile))
        # 6. Suggest real courses for every placeholder (once, on the final plan)
        semesters = self._suggest(list(plan.semesters), plan.progress, profile)
        return replace(plan, semesters=tuple(semesters))

    def _with_load_advice(self, profile: StudentProfile, plan: Plan) -> Plan:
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
        programs = self._resolve_programs(profile, warnings)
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

        # 2. Select (the student's own picks first)
        selection = _Selection()
        picks: dict[str | None, list[CoursePick]] = {}
        for pick in profile.picks:
            picks.setdefault(pick.requirement, []).append(pick)
        for program_progress in progress:
            self._select_for_program(program_progress, passed, selection, warnings, picks)
        self._add_free_picks(picks.get(None, []), passed, selection, warnings)

        # 3. Close over prerequisites
        self._add_prerequisites(selection, grades, passed, warnings)
        # Courses the student moved to a semester of their choosing (on the plan page)
        for placement in profile.placements:
            if placement.course_id in selection.reasons:
                selection.pinned[placement.course_id] = placement.term
            else:
                warnings.append(
                    f"{placement.course_id} is no longer in your plan, so it wasn't moved."
                )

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
            for item in semester.items:
                wanted = selection.pinned.get(item.course_id or "")
                if wanted is not None and wanted != semester.term:
                    warnings.append(
                        f"You asked for {item.course_id} in {wanted}, but it fits only in "
                        f"{semester.term} (it isn't offered then, its prerequisites come "
                        "first, or that semester is full)."
                    )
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

    def _resolve_programs(self, profile: StudentProfile, warnings: list[str]) -> list[Program]:
        ids = list(dict.fromkeys(profile.program_ids))  # de-duplicate, keep order
        unknown = [pid for pid in ids if pid not in self._programs]
        if unknown:
            raise UnknownProgramError(f"Unknown program(s): {', '.join(unknown)}")
        programs = []
        for pid in ids:
            program = self._programs[pid]
            chosen = {
                c.group_id: c.option_id for c in profile.concentrations if c.program_id == pid
            }
            base_ids = {r.id for r in program.requirements}
            for group in program.concentration_groups:
                if group.required and group.id not in chosen:
                    # "Whole" options replace the entire program; the base is the first.
                    first = group.options[0]
                    until = (
                        f"follows {first.name}"
                        if first.replaces >= base_ids
                        else "leaves its courses as placeholders"
                    )
                    warnings.append(
                        f"{program.name}: choose your {group.label.lower()}. Until then "
                        f"the plan {until}."
                    )
            programs.append(program.with_concentrations(chosen))  # ValueError if unknown
        has_gen_ed = any(p.kind is ProgramKind.GEN_ED for p in programs)
        if not has_gen_ed and self._default_gen_ed_id in self._programs:
            programs.append(self._programs[self._default_gen_ed_id])
        return sorted(programs, key=lambda p: _PROGRAM_ORDER[p.kind])

    def _cost(self, course_id: str, passed: set[str]) -> int:
        """Price of adding a course: itself plus the courses you'd still need to qualify.

        Only the cheapest way through each "or" counts: COMP 455 needs "COMP 210 or
        COMP 410", so a student with COMP 210 needs nothing more. (Counting every
        ancestor, alternatives included, made easy courses look expensive.)
        """
        have = dict.fromkeys(passed, Grade.A)
        needed: set[str] = set()
        frontier = [course_id]
        while frontier:
            course = self._catalog.get(frontier.pop())
            if course is None or course.prerequisites is None:
                continue
            for missing in courses_to_satisfy(course.prerequisites, have):
                if missing not in needed:
                    needed.add(missing)
                    have[missing] = Grade.A  # assume it's taken, then look at its own needs
                    frontier.append(missing)
        return 1 + len(needed)

    def _select_for_program(
        self,
        program_progress: ProgramProgress,
        passed: set[str],
        selection: _Selection,
        warnings: list[str],
        picks: Mapping[str | None, list[CoursePick]],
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
            key = requirement_key(program.id, req.id)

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
            # The student's own picks for this slot come first ...
            chosen = self._valid_picks(picks.get(key, []), req, passed, used, warnings)
            for pick in chosen:
                selection.pinned[pick.course_id] = pick.term
            # ... then courses already in the plan (double-counting across programs) ...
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
                        for c in self._courses_matching(req)
                        if c.credits > 0
                        and c.course_id not in passed
                        and c.course_id not in used
                        and c.course_id not in selection.reasons
                    ),
                    key=lambda c: (
                        _unlikely_suggestion(c),
                        c.course_id not in program.focus,  # the chosen concentration's
                        c.subject != home,
                        # "19.5 credit hours of electives": full-size courses, not a pile
                        # of 1-credit workshops.
                        -c.credits if req.kind is RequirementKind.CREDITS else 0,
                        # From an explicit list, prefer the introductory level (100s before
                        # 400s); for open rules ("any COMP 420+"), the fewest extra
                        # prerequisites.
                        0 if req.matcher.is_rule_based else c.level // 100,
                        self._cost(c.course_id, have),
                        c.level,
                        c.course_id,
                    ),
                )

            # A chosen concentration or pathway narrows the choice to its own courses,
            # as long as they can complete the requirement on their own.
            if program.focus and suggestions:
                own = [c for c in suggestions if c.course_id in program.focus]
                picked_courses = [self._catalog.require(p.course_id) for p in chosen]
                ahead = picked_courses + [c for c in already_planned if c not in picked_courses]
                if not _still_needed(
                    req.kind,
                    need_count - len(ahead) - len(own),
                    need_credits - sum(c.credits for c in ahead + own),
                ):
                    suggestions = own

            picked = [self._catalog.require(p.course_id) for p in chosen]
            for course in _prerequisites_first(
                picked + [c for c in already_planned if c not in picked] + suggestions,
                suggestions,
                have,
            ):
                if not _still_needed(req.kind, need_count, need_credits):
                    break
                if course.course_id in used:
                    continue
                selection.add(
                    course.course_id,
                    reason,
                    flexible=course in suggestions or course in picked,
                    requirement=key,
                )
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
                            requirement=key,
                        )
                    )

    def _valid_picks(
        self,
        picks: Iterable[CoursePick],
        req: Requirement,
        passed: set[str],
        used: set[str],
        warnings: list[str],
    ) -> list[CoursePick]:
        """The picks that can fill ``req``; a warning for each one that can't."""
        valid: list[CoursePick] = []
        for pick in picks:
            course = self._catalog.get(pick.course_id)
            if course is None:
                warnings.append(f"You picked {pick.course_id}, which isn't in the catalog.")
            elif pick.course_id in passed:
                warnings.append(f"You picked {pick.course_id}, but you've already taken it.")
            elif not req.matcher.matches(course) or req.kind is RequirementKind.ALL:
                warnings.append(f"{pick.course_id} doesn't count toward '{req.name}'.")
            elif pick.course_id not in used and pick not in valid:
                valid.append(pick)
        return valid

    def _add_free_picks(
        self,
        picks: Iterable[CoursePick],
        passed: set[str],
        selection: _Selection,
        warnings: list[str],
    ) -> None:
        """Courses the student picked as free electives (no requirement of their own)."""
        for pick in picks:
            course = self._catalog.get(pick.course_id)
            if course is None or pick.course_id in passed:
                warnings.append(f"You picked {pick.course_id}, which can't be planned.")
                continue
            selection.add(
                pick.course_id,
                "Free elective (your pick)",
                flexible=True,
                requirement=FREE_ELECTIVE,
            )
            selection.pinned[pick.course_id] = pick.term

    def _suggest(
        self,
        semesters: list[PlannedSemester],
        progress: tuple[ProgramProgress, ...],
        profile: StudentProfile,
    ) -> list[PlannedSemester]:
        """Step 6. Pick up to ``OPTIONS_PER_PLACEHOLDER`` real courses for each placeholder.

        A good option can be taken that semester (offered, prerequisites done by then),
        isn't already taken or planned, and ideally knocks out another open requirement
        too ("double-dips"). Options are spread across departments, and two placeholders
        for the same requirement get different leading options.
        """
        open_reqs = {
            requirement_key(pp.program.id, rp.requirement.id): rp.requirement
            for pp in progress
            for rp in pp.requirements
            if not rp.satisfied
        }
        # Major/minor requirements: alternatives come from the program's own department.
        # Gen eds and free electives: spread across departments instead.
        homes = {
            requirement_key(pp.program.id, rp.requirement.id): _home_subject(pp.program)
            for pp in progress
            if pp.program.kind is not ProgramKind.GEN_ED
            for rp in pp.requirements
        }
        # The chosen concentration's courses go first in its program's slots, or are
        # the only choices when they can complete the requirement by themselves.
        focus = {
            requirement_key(pp.program.id, rp.requirement.id): pp.program.focus
            for pp in progress
            for rp in pp.requirements
        }
        done = dict(best_grades(profile.completed))
        # Step 2 narrowed a requirement to the concentration's courses when they could
        # complete it: then everything planned for it is one of them, with no open slot.
        planned_for: dict[str, list[str | None]] = {}
        for s in semesters:
            for i in s.items:
                if i.requirement:
                    planned_for.setdefault(i.requirement, []).append(i.course_id)
        focus_only = {
            k: focus[k]
            for k, ids in planned_for.items()
            if focus.get(k) and all(c in focus[k] for c in ids)
        }
        planned = {i.course_id for s in semesters for i in s.items if i.course_id}
        # Work out once which courses are worth suggesting at all, and which open
        # requirements each one would satisfy; ~7,000 courses x placeholders adds up.
        pool = [
            c
            for c in self._catalog.courses()
            if c.credits > 0 and c.course_id not in done and c.course_id not in planned
        ]
        in_pool = {c.course_id for c in pool}
        found: dict[str, list[tuple[str, str]]] = {c.course_id: [] for c in pool}
        for k, r in open_reqs.items():
            if r.matcher.is_rule_based:
                for c in self._courses_matching(r):
                    if c.course_id in in_pool:
                        found[c.course_id].append((k, r.name))
        hits = {cid: tuple(pairs) for cid, pairs in found.items()}
        near = {  # the student's own departments, for free electives
            c.split()[0]
            for pp in progress
            if pp.program.kind is not ProgramKind.GEN_ED
            for r in pp.program.requirements
            for c in r.matcher.courses
        }
        # Candidates per placeholder: courses matching its requirement (from ``hits``), or
        # for a free elective, approachable courses that double-dip or are near the major.
        candidates: dict[str | None, list[Course]] = {
            None: [
                c
                for c in pool
                if 100 <= c.level < 400  # no first-year seminars (50-89) as fillers
                and not _unlikely_suggestion(c)
                and (hits[c.course_id] or c.subject in near)
            ]
        }
        for c in pool:
            for k, _ in hits[c.course_id]:
                candidates.setdefault(k, []).append(c)
        for k, r in open_reqs.items():
            if not r.matcher.is_rule_based:  # explicit lists aren't in ``hits``
                candidates[k] = [c for c in self._courses_matching(r) if c.course_id in in_pool]
        for k, own in focus_only.items():
            candidates[k] = [c for c in candidates.get(k, []) if c.course_id in own]
        # For terms with real section data, only suggest courses actually offered.
        offered = {t: self._catalog.offered_in(t) for t in self._catalog.section_terms()}
        shown: Counter[str] = Counter()
        result: list[PlannedSemester] = []
        for semester in semesters:
            items = []
            for item in semester.items:
                swappable = item.kind is ItemKind.COURSE and item.requirement is not None
                # Free electives: placeholders with no requirement, or courses picked as one
                key = None if item.requirement == FREE_ELECTIVE else item.requirement
                if swappable or (item.kind is ItemKind.PLACEHOLDER and not item.course_id):
                    req = open_reqs.get(key or "")
                    if key is None or req is not None:
                        pick = candidates.get(key, [])
                        if key is None and not swappable:  # a 2-credit hole: 1-2 cr courses
                            pick = [c for c in pick if c.credits <= item.credits]
                        if swappable and (req is None or req.kind is not RequirementKind.CHOOSE):
                            # Credit-counted slots: alternatives of the same size, so the
                            # requirement stays met. "Choose N courses" takes any of them.
                            pick = [c for c in pick if c.credits == item.credits]
                        if semester.term in offered:
                            pick = [c for c in pick if c.course_id in offered[semester.term]]
                        ranked = _rank(
                            pick,
                            key,
                            semester.term,
                            done,
                            hits,
                            shown,
                            homes.get(key or ""),
                            focus.get(key or "", frozenset()),
                        )
                        # Ideas only name courses you could take that term; the drop-down
                        # also offers ones that need prerequisites first (the planner adds
                        # them, or moves the course later and says so).
                        ready = [(o, subj) for o, subj, now in ranked if now]
                        options = _top_options(ready, varied=key not in homes)
                        shown.update(o.course_id for o in options)
                        item = replace(
                            item,
                            options=options,
                            alternatives=tuple(
                                o.course_id
                                for o, _, _ in ranked[:ALTERNATIVES_PER_SLOT]
                                if o.course_id != item.course_id
                            ),
                        )
                items.append(item)
            result.append(PlannedSemester(semester.term, items))
            # Courses in this semester count as done for the next one's prerequisites.
            for item in semester.items:
                if item.course_id:
                    done.setdefault(item.course_id, Grade.A)
        return result

    def _courses_matching(self, req: Requirement) -> tuple[Course, ...]:
        """Every catalog course ``req`` accepts. Cached: the catalog doesn't change."""
        if req not in self._matching:
            self._matching[req] = tuple(
                c for c in self._catalog.courses() if req.matcher.matches(c)
            )
        return self._matching[req]

    def _placeholder_credits(self, req: Requirement) -> float:
        """Credits to hold for an unnamed course: 0 for a requirement that double-counts,
        otherwise what matching courses usually carry (1 for Lifetime Fitness), at most 3."""
        if req.overlaps:
            return 0
        if req not in self._slot_credits:
            sizes = Counter(c.credits for c in self._courses_matching(req))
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
        pinned = selection.pinned
        eligible = [
            c
            for c in pending
            if self._can_take(c, grades, semester.term)
            # A course picked for a later semester waits for it.
            and ((wanted := pinned.get(c)) is None or wanted <= semester.term)
        ]
        eligible_set = set(eligible)
        eligible.sort(
            key=lambda c: (
                c not in pinned,  # the student's picks first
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
                        requirement=selection.picked_for.get(c.course_id),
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


def _rank(
    candidates: Iterable[Course],
    key: str | None,
    term: Term,
    done: Mapping[str, Grade],
    hits: Mapping[str, tuple[tuple[str, str], ...]],
    shown: Counter[str],
    home: str | None = None,
    focus: frozenset[str] = frozenset(),
) -> list[tuple[CourseOption, str, bool]]:
    """Every candidate offered in ``term``'s season, best first, with its subject and
    whether its prerequisites are done by then.

    Order: courses you could take that term, ordinary courses before research or labs,
    the chosen concentration's courses, the program's ``home`` department, double-dippers,
    courses not suggested elsewhere yet, then lower levels.
    """
    scored = []
    for c in candidates:
        if not c.is_offered_in(term.season):
            continue
        ready = c.prerequisites is None or is_satisfied(c.prerequisites, done)
        also = tuple(dict.fromkeys(name for k, name in hits[c.course_id] if k != key))
        scored.append(
            (
                not ready,
                _unlikely_suggestion(c),  # research, internships, labs: last resort
                c.course_id not in focus,
                home is not None and c.subject != home,
                -len(also),
                shown[c.course_id],
                c.level // 100,
                zlib.crc32(c.course_id.encode()),  # stable variety, not A-Z order
                CourseOption(c.course_id, also),
                c.subject,
                ready,
            )
        )
    scored.sort(key=lambda t: t[:8])
    return [(option, subject, ready) for *_, option, subject, ready in scored]


def _top_options(
    ranked: list[tuple[CourseOption, str]], *, varied: bool = True
) -> tuple[CourseOption, ...]:
    """The best ``OPTIONS_PER_PLACEHOLDER`` of ``ranked``. ``varied`` spreads them across
    departments (for gen eds and free electives)."""
    options: list[CourseOption] = []
    subjects: set[str] = set()
    # One per department first, for variety; then top up (Lifetime Fitness is all LFIT).
    for option, subject in ranked if varied else ():
        if subject not in subjects and len(options) < OPTIONS_PER_PLACEHOLDER:
            options.append(option)
            subjects.add(subject)
    for option, _subject in ranked:
        if len(options) == OPTIONS_PER_PLACEHOLDER:
            break
        if option not in options:
            options.append(option)
    return tuple(options)


def _prerequisites_first(
    courses: list[Course], suggestions: list[Course], have: set[str]
) -> list[Course]:
    """``courses`` in order, except that a suggested course's prerequisites that are
    suggestions too come just before it, so they count toward the requirement instead
    of being added later as plain prerequisites (MATH 521 before MATH 522)."""
    suggested = {c.course_id: c for c in suggestions}
    grades = dict.fromkeys(have, Grade.A)
    out: list[Course] = []
    for course in courses:
        if course.course_id in suggested and course.prerequisites is not None:
            needed = courses_to_satisfy(course.prerequisites, grades)
            out.extend(suggested[c] for c in sorted(needed) if c in suggested)
        out.append(course)
    return list(dict.fromkeys(out))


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
