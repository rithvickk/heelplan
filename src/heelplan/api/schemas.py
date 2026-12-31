"""Pydantic schemas: the API's public contract.

Why separate schemas from domain models? The domain models change when the
*business rules* change; these change only when the *API contract* changes. Keeping
them apart means you can refactor internals without breaking the frontend, and
Pydantic validates everything that crosses the network boundary.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time
from typing import Any

from pydantic import BaseModel, Field

from heelplan.catalog.catalog import Catalog
from heelplan.catalog.models import Course, Section, Weekday
from heelplan.common import Grade, Term, normalize_course_id
from heelplan.enrollment.history import EnrollmentChange
from heelplan.enrollment.insights import WaitlistInsight
from heelplan.enrollment.models import EnrollmentSnapshot
from heelplan.ingest.tar_heel_tracker import TrackerImport
from heelplan.planning.impact import BlockedCourse, DelayResult
from heelplan.planning.models import (
    CompletedCourse,
    ConcentrationChoice,
    CourseOption,
    CoursePick,
    CoursePlacement,
    Plan,
    PlanIssue,
    StudentProfile,
)
from heelplan.prerequisites.expressions import describe, to_data
from heelplan.requirements.models import ConcentrationGroup, Program, Requirement
from heelplan.scheduling.generator import Preferences, ScheduleSearchResult

# ----------------------------------------------------------------------------- catalog


class CourseOut(BaseModel):
    course_id: str
    subject: str
    number: str
    title: str
    credits: float
    description: str
    gen_eds: list[str]
    prerequisites: str | None
    prerequisite_tree: dict[str, Any] | None
    corequisites: list[str]
    offered: list[str]

    @classmethod
    def from_domain(cls, c: Course) -> CourseOut:
        return cls(
            course_id=c.course_id,
            subject=c.subject,
            number=c.number,
            title=c.title,
            credits=c.credits,
            description=c.description,
            gen_eds=sorted(c.gen_eds),
            prerequisites=describe(c.prerequisites) if c.prerequisites else None,
            prerequisite_tree=to_data(c.prerequisites) if c.prerequisites else None,
            corequisites=sorted(c.corequisites),
            offered=sorted(s.value for s in c.offered),
        )


class MeetingOut(BaseModel):
    days: str
    start: str
    end: str
    location: str


class SectionOut(BaseModel):
    section_id: str
    course_id: str
    section_number: str
    term: str
    instructor: str
    component: str
    meetings: list[MeetingOut]
    available_seats: int | None = Field(None, description="Open seats on seats_as_of")
    seats_as_of: str | None = None
    mode: str = ""

    @classmethod
    def from_domain(cls, s: Section) -> SectionOut:
        return cls(
            section_id=s.section_id,
            course_id=s.course_id,
            section_number=s.section_number,
            term=str(s.term),
            instructor=s.instructor,
            component=s.component.value,
            available_seats=s.available_seats,
            seats_as_of=s.seats_as_of or None,
            mode=s.mode,
            meetings=[
                MeetingOut(
                    days=m.day_codes,
                    start=f"{m.start:%H:%M}",
                    end=f"{m.end:%H:%M}",
                    location=m.location,
                )
                for m in s.meetings
            ],
        )


# ----------------------------------------------------------------------------- programs


class CourseRefOut(BaseModel):
    course_id: str
    title: str
    credits: float


class SwapOptionOut(CourseRefOut):
    needs: list[str] = Field(
        default_factory=list,
        description="Prerequisites this course would add to the plan (none: nothing new)",
    )
    later: bool = Field(
        default=False,
        description="Its prerequisites are planned but finish after this semester",
    )


class RequirementOut(BaseModel):
    id: str
    name: str
    kind: str
    description: str
    count: int
    credits: float
    notes: str
    courses: list[CourseRefOut] = Field(description="Explicitly listed courses, for pickers")


class SubjectOut(BaseModel):
    subject: str
    course_count: int


def _requirement_out(r: Requirement, courses: Mapping[str, Course]) -> RequirementOut:
    return RequirementOut(
        id=r.id,
        name=r.name,
        kind=r.kind.value,
        description=r.matcher.describe(),
        count=r.count,
        credits=r.credits,
        notes=r.notes,
        courses=[
            CourseRefOut(course_id=c, title=course.title, credits=course.credits)
            for c in sorted(r.matcher.courses)
            if (course := courses.get(c)) is not None
        ],
    )


class ConcentrationOut(BaseModel):
    id: str
    name: str
    description: str
    changes_requirements: bool = Field(
        description="False for a suggested pathway, which only steers course suggestions"
    )
    requirements: list[RequirementOut] = Field(description="Requirements it adds")
    focus_courses: int = Field(description="How many courses it lists")


class ConcentrationGroupOut(BaseModel):
    id: str
    label: str = Field(examples=["Concentration"])
    required: bool = Field(description="The catalog requires every student to pick one")
    options: list[ConcentrationOut]

    @classmethod
    def from_domain(
        cls, g: ConcentrationGroup, courses: Mapping[str, Course]
    ) -> ConcentrationGroupOut:
        return cls(
            id=g.id,
            label=g.label,
            required=g.required,
            options=[
                ConcentrationOut(
                    id=o.id,
                    name=o.name,
                    description=o.description,
                    changes_requirements=bool(o.requirements or o.replaces),
                    requirements=[_requirement_out(r, courses) for r in o.requirements],
                    focus_courses=len(o.focus),
                )
                for o in g.options
            ],
        )


class ProgramOut(BaseModel):
    id: str
    name: str
    kind: str
    degree: str | None
    catalog_year: str
    status: str
    source_url: str
    notes: list[str]
    requirements: list[RequirementOut]
    concentrations: list[ConcentrationGroupOut] = Field(
        default_factory=list,
        description="Questions such as 'Which concentration?', with their answers",
    )
    family: str | None = Field(
        None,
        description="Majors the catalog lists as separate programs of one major "
        "('Asian Studies Major, B.A.') share a family; variant is this one's part",
    )
    variant: str | None = None

    @classmethod
    def from_domain(
        cls,
        p: Program,
        courses: Mapping[str, Course] | None = None,
        family: tuple[str, str] | None = None,
    ) -> ProgramOut:
        courses = courses or {}
        return cls(
            id=p.id,
            name=p.name,
            kind=p.kind.value,
            degree=p.degree,
            catalog_year=p.catalog_year,
            status=p.status,
            source_url=p.source_url,
            notes=list(p.notes),
            requirements=[_requirement_out(r, courses) for r in p.requirements],
            concentrations=[
                ConcentrationGroupOut.from_domain(g, courses) for g in p.concentration_groups
            ],
            family=family[0] if family else None,
            variant=family[1] if family else None,
        )


# ----------------------------------------------------------------------------- planning


class CompletedCourseIn(BaseModel):
    course_id: str = Field(examples=["COMP 110"])
    grade: str = Field(
        "P", examples=["A-"], description="Letter grade, P, TR (AP/transfer), or IP (in progress)"
    )

    def to_domain(self) -> CompletedCourse:
        return CompletedCourse(self.course_id, Grade.parse(self.grade))


class CoursePickIn(BaseModel):
    course_id: str = Field(examples=["COMP 421"])
    requirement: str | None = Field(
        None,
        examples=["COMPUTER-SCIENCE-MAJOR-BS:r5"],
        description="The slot's requirement, as in the plan; null for a free elective",
    )
    term: str | None = Field(None, examples=["Fall 2027"], description="Semester to take it")

    def to_domain(self) -> CoursePick:
        return CoursePick(
            self.course_id, self.requirement, Term.parse(self.term) if self.term else None
        )


class StudentProfileIn(BaseModel):
    programs: list[str] = Field(min_length=1, examples=[["COMPUTER-SCIENCE-MAJOR-BS"]])
    class_year: int = Field(ge=1, le=6, description="1 = first-year ... 4 = senior")
    next_term: str = Field(examples=["Fall 2027"], description="First semester to plan")
    completed_courses: list[CompletedCourseIn] = Field(default_factory=list, max_length=200)
    credits_earned: float | None = Field(
        None, ge=0, le=300, description="Total credits incl. AP/transfer"
    )
    max_credits_per_semester: int = Field(15, ge=3, le=24)
    satisfied_requirements: list[str] = Field(
        default_factory=list,
        max_length=200,
        examples=[["UNC-GENED-IDEAS-2025:fc-aesth"]],
        description="Requirements already met, as '<program id>:<requirement id>'",
    )
    target_graduation: str | None = Field(
        None,
        examples=["Spring 2030"],
        description="Desired graduation term; default is a standard four-year timeline",
    )
    concentrations: dict[str, dict[str, str]] = Field(
        default_factory=dict,
        examples=[{"DATA-SCIENCE-MAJOR-BA": {"concentration": "data-journalism"}}],
        description="Program id -> {question id: chosen option id}",
    )
    picks: list[CoursePickIn] = Field(
        default_factory=list,
        max_length=150,
        description="Courses the student chose for slots in the plan",
    )
    placements: dict[str, str] = Field(
        default_factory=dict,
        max_length=150,
        examples=[{"COMP 211": "Spring 2028"}],
        description="Course id -> the semester to put it in (courses already in the plan)",
    )
    placed_out: list[str] = Field(
        default_factory=list,
        max_length=20,
        examples=[["MATH 110", "MATH 130"]],
        description="Courses placed out of (no credit): they count only as prerequisites",
    )

    def to_domain(self) -> StudentProfile:
        return StudentProfile(
            program_ids=tuple(self.programs),
            class_year=self.class_year,
            next_term=Term.parse(self.next_term),
            completed=tuple(c.to_domain() for c in self.completed_courses),
            credits_earned=self.credits_earned,
            max_credits_per_semester=self.max_credits_per_semester,
            satisfied_requirements=frozenset(self.satisfied_requirements),
            target_graduation=Term.parse(self.target_graduation)
            if self.target_graduation
            else None,
            concentrations=tuple(
                ConcentrationChoice(program_id, group_id, option_id)
                for program_id, answers in self.concentrations.items()
                for group_id, option_id in answers.items()
            ),
            picks=tuple(p.to_domain() for p in self.picks),
            placements=tuple(
                CoursePlacement(course_id, Term.parse(term))
                for course_id, term in self.placements.items()
            ),
            placed_out=frozenset(normalize_course_id(c) for c in self.placed_out),
        )


class CourseOptionOut(BaseModel):
    course_id: str
    title: str
    credits: float
    gen_eds: list[str]
    also_counts: list[str] = Field(description="Other open requirements this course satisfies too")
    sections: int | None = Field(
        None, description="Sections that term, when HeelPlan has that term's schedule"
    )
    open_seats: int | None = Field(None, description="Open seats across them (a snapshot)")


class PlannedItemOut(BaseModel):
    label: str
    credits: float
    kind: str
    course_id: str | None
    reasons: list[str]
    flexible: bool
    requirement: str | None = Field(
        None,
        description="A choosable slot's '<program id>:<requirement id>', or "
        "'free-elective' for a course picked as one; null for a fixed course",
    )
    options: list[CourseOptionOut] = Field(
        default_factory=list, description="The best few courses for this slot, with reasons"
    )
    alternatives: list[SwapOptionOut] = Field(
        default_factory=list,
        description="Courses that fit this slot, best first: ready that semester, then "
        "ones that would land later, then ones that add prerequisites",
    )


class SemesterOut(BaseModel):
    term: str
    credits: float
    items: list[PlannedItemOut]


class RequirementProgressOut(BaseModel):
    id: str
    name: str
    description: str
    satisfied: bool
    applied: list[str]
    missing_courses: list[str]
    remaining_courses: int
    remaining_credits: float
    self_reported: bool = False


class ProgramProgressOut(BaseModel):
    program_id: str
    name: str
    status: str
    satisfied: bool
    satisfied_count: int
    total: int
    requirements: list[RequirementProgressOut]


class PlanOut(BaseModel):
    disclaimer: str
    on_track: bool
    credits_earned: float
    projected_total_credits: float
    expected_graduation: str
    projected_graduation: str | None
    semesters: list[SemesterOut]
    progress: list[ProgramProgressOut]
    warnings: list[str]
    suggested_max_credits: int | None = None

    @classmethod
    def from_domain(cls, plan: Plan, catalog: Catalog) -> PlanOut:
        known_terms = set(catalog.section_terms())

        def option(o: CourseOption, term: Term) -> CourseOptionOut:
            c = catalog.require(o.course_id)
            sections = catalog.sections(c.course_id, term) if term in known_terms else None
            seats = [s.available_seats for s in sections or () if s.available_seats is not None]
            return CourseOptionOut(
                course_id=c.course_id,
                title=c.title,
                credits=c.credits,
                gen_eds=sorted(c.gen_eds),
                also_counts=list(o.also_counts),
                sections=len(sections) if sections is not None else None,
                open_seats=sum(seats) if seats else None,
            )

        return cls(
            disclaimer=plan.disclaimer,
            on_track=plan.on_track,
            credits_earned=plan.credits_earned,
            projected_total_credits=plan.projected_total_credits,
            expected_graduation=str(plan.expected_graduation),
            projected_graduation=str(plan.projected_graduation)
            if plan.projected_graduation
            else None,
            semesters=[
                SemesterOut(
                    term=str(s.term),
                    credits=s.credits,
                    items=[
                        PlannedItemOut(
                            label=i.label,
                            credits=i.credits,
                            kind=i.kind.value,
                            course_id=i.course_id,
                            reasons=list(i.reasons),
                            flexible=i.flexible,
                            requirement=i.requirement,
                            options=[option(o, s.term) for o in i.options],
                            alternatives=[
                                SwapOptionOut(
                                    course_id=c.course_id,
                                    title=c.title,
                                    credits=c.credits,
                                    needs=list(i.alternative_needs.get(a, ())),
                                    later=a in i.alternative_later,
                                )
                                for a in i.alternatives
                                if (c := catalog.get(a)) is not None
                            ],
                        )
                        for i in s.items
                    ],
                )
                for s in plan.semesters
            ],
            progress=[
                ProgramProgressOut(
                    program_id=pp.program.id,
                    name=pp.program.name,
                    status=pp.program.status,
                    satisfied=pp.satisfied,
                    satisfied_count=pp.satisfied_count,
                    total=len(pp.requirements),
                    requirements=[
                        RequirementProgressOut(
                            id=rp.requirement.id,
                            name=rp.requirement.name,
                            description=rp.requirement.matcher.describe(),
                            satisfied=rp.satisfied,
                            applied=list(rp.applied),
                            missing_courses=list(rp.missing_courses),
                            remaining_courses=rp.remaining_count,
                            remaining_credits=rp.remaining_credits,
                            self_reported=rp.self_reported,
                        )
                        for rp in pp.requirements
                    ],
                )
                for pp in plan.progress
            ],
            warnings=list(plan.warnings),
            suggested_max_credits=plan.suggested_max_credits,
        )


class PlanSemesterIn(BaseModel):
    term: str = Field(examples=["Spring 2028"])
    courses: list[str] = Field(max_length=12)


class ValidatePlanIn(BaseModel):
    completed_courses: list[CompletedCourseIn] = Field(default_factory=list, max_length=200)
    semesters: list[PlanSemesterIn] = Field(max_length=16)
    max_credits_per_semester: int = Field(18, ge=3, le=24)


class PlanIssueOut(BaseModel):
    severity: str
    message: str
    term: str | None
    course_id: str | None

    @classmethod
    def from_domain(cls, issue: PlanIssue) -> PlanIssueOut:
        return cls(
            severity=issue.severity,
            message=issue.message,
            term=str(issue.term) if issue.term else None,
            course_id=issue.course_id,
        )


# ----------------------------------------------------------------------------- impact


class BlockedCourseOut(BaseModel):
    course_id: str
    title: str
    semesters_after: int = Field(
        description="Minimum number of terms after the delayed course this one can be taken"
    )
    direct: bool = Field(description="True if the delayed course is one of its prerequisites")


class CourseImpactOut(BaseModel):
    course_id: str
    blocked: list[BlockedCourseOut]

    @classmethod
    def from_domain(
        cls, course_id: str, blocked: list[BlockedCourse], titles: dict[str, str]
    ) -> CourseImpactOut:
        return cls(
            course_id=course_id,
            blocked=[
                BlockedCourseOut(
                    course_id=b.course_id,
                    title=titles.get(b.course_id, ""),
                    semesters_after=b.semesters_after,
                    direct=b.direct,
                )
                for b in blocked
            ],
        )


class DelayPlanIn(ValidatePlanIn):
    course_id: str = Field(examples=["COMP 210"], description="The course to push back one term")


class ShiftOut(BaseModel):
    course_id: str
    from_term: str
    to_term: str


class DelayPlanOut(BaseModel):
    shifts: list[ShiftOut]
    semesters: list[PlanSemesterIn]
    graduation_delayed: bool
    original_last_term: str
    new_last_term: str
    issues: list[PlanIssueOut] = Field(description="Validation of the plan after the delay")

    @classmethod
    def from_domain(cls, result: DelayResult, issues: list[PlanIssue]) -> DelayPlanOut:
        return cls(
            shifts=[
                ShiftOut(course_id=s.course_id, from_term=str(s.from_term), to_term=str(s.to_term))
                for s in result.shifts
            ],
            semesters=[
                PlanSemesterIn(term=str(term), courses=list(courses))
                for term, courses in result.semesters
            ],
            graduation_delayed=result.graduation_delayed,
            original_last_term=str(result.original_last_term),
            new_last_term=str(result.new_last_term),
            issues=[PlanIssueOut.from_domain(i) for i in issues],
        )


# ----------------------------------------------------------------------------- enrollment


class SnapshotOut(BaseModel):
    section_id: str
    captured_at: datetime
    status: str
    capacity: int
    enrolled: int
    open_seats: int
    unrestricted_open_seats: int
    reserved_open_seats: int
    waitlist_capacity: int
    waitlist_count: int
    source: str

    @classmethod
    def from_domain(cls, s: EnrollmentSnapshot) -> SnapshotOut:
        return cls(
            section_id=s.section_id,
            captured_at=s.captured_at,
            status=s.status.value,
            capacity=s.capacity,
            enrolled=s.enrolled,
            open_seats=s.open_seats,
            unrestricted_open_seats=s.unrestricted_open_seats,
            reserved_open_seats=s.reserved_open_seats,
            waitlist_capacity=s.waitlist_capacity,
            waitlist_count=s.waitlist_count,
            source=s.source,
        )


class SectionAvailabilityOut(BaseModel):
    section: SectionOut
    snapshot: SnapshotOut | None


class TrendOut(BaseModel):
    snapshots_analyzed: int
    span_hours: float
    seat_openings: int
    students_cleared: int
    cleared_per_day: float


class AlternativeOut(BaseModel):
    section: SectionOut
    snapshot: SnapshotOut | None
    fits_schedule: bool


class InsightOut(BaseModel):
    section: SectionOut
    snapshot: SnapshotOut | None
    trend: TrendOut | None
    trend_note: str
    alternatives: list[AlternativeOut]
    actions: list[str]
    data_notice: str = (
        "Enrollment data is SIMULATED for development. HeelPlan does not yet have "
        "authorized access to live UNC enrollment data."
    )

    @classmethod
    def from_domain(cls, i: WaitlistInsight) -> InsightOut:
        t = i.trend
        return cls(
            section=SectionOut.from_domain(i.section),
            snapshot=SnapshotOut.from_domain(i.snapshot) if i.snapshot else None,
            trend=TrendOut(
                snapshots_analyzed=t.snapshots_analyzed,
                span_hours=t.span_hours,
                seat_openings=t.seat_openings,
                students_cleared=t.students_cleared,
                cleared_per_day=t.cleared_per_day,
            )
            if t
            else None,
            trend_note=i.trend_note,
            alternatives=[
                AlternativeOut(
                    section=SectionOut.from_domain(a.section),
                    snapshot=SnapshotOut.from_domain(a.snapshot) if a.snapshot else None,
                    fits_schedule=a.fits_schedule,
                )
                for a in i.alternatives
            ],
            actions=list(i.actions),
        )


class WatchIn(BaseModel):
    # TEMPORARY: user_id comes from the request body until Phase 3 auth exists.
    # Never trust a client-supplied user id in production. See docs/tech-debt.md.
    user_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    section_id: str = Field(min_length=1, max_length=64)


class ChangeOut(BaseModel):
    section_id: str
    kind: str
    detected_at: datetime
    message: str

    @classmethod
    def from_domain(cls, c: EnrollmentChange) -> ChangeOut:
        return cls(
            section_id=c.section_id, kind=c.kind.value, detected_at=c.detected_at, message=c.message
        )


class PollOut(BaseModel):
    simulated_time: datetime | None
    snapshots_recorded: int
    changes: list[ChangeOut]
    notifications_sent: int
    error: str | None


# ----------------------------------------------------------------------------- schedules


class SchedulePreferencesIn(BaseModel):
    earliest_start: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", examples=["10:00"], description="Avoid classes before"
    )
    free_days: str = Field("", pattern=r"^[MTWRFmtwrf]*$", examples=["F"], description="MTWRF")
    preferred_instructors: list[str] = Field(default_factory=list, max_length=10)
    minimize_gaps: bool = True
    avoid_full_sections: bool = Field(
        True, description="Rank sections with no open seat lower (they're still allowed)"
    )

    def to_domain(self) -> Preferences:
        return Preferences(
            earliest_start=time.fromisoformat(self.earliest_start) if self.earliest_start else None,
            free_days=Weekday.parse_days(self.free_days),
            preferred_instructors=frozenset(self.preferred_instructors),
            minimize_gaps=self.minimize_gaps,
        )


class ScheduleRequestIn(BaseModel):
    term: str = Field(examples=["Spring 2027"])
    courses: list[str] = Field(min_length=1, max_length=8, examples=[["COMP 210", "MATH 232"]])
    preferences: SchedulePreferencesIn = Field(
        default_factory=lambda: SchedulePreferencesIn.model_validate({})
    )
    limit: int = Field(5, ge=1, le=20)


class RankedScheduleOut(BaseModel):
    penalty: int = Field(description="Lower is better")
    notes: list[str]
    sections: list[SectionOut]


class ScheduleSearchOut(BaseModel):
    schedules: list[RankedScheduleOut]
    missing_courses: list[str] = Field(description="Requested courses with no sections this term")
    combinations_found: int
    truncated: bool

    @classmethod
    def from_domain(cls, result: ScheduleSearchResult) -> ScheduleSearchOut:
        return cls(
            schedules=[
                RankedScheduleOut(
                    penalty=s.penalty,
                    notes=list(s.notes),
                    sections=[SectionOut.from_domain(x) for x in s.sections],
                )
                for s in result.schedules
            ],
            missing_courses=list(result.missing),
            combinations_found=result.combinations_found,
            truncated=result.truncated,
        )


# --------------------------------------------------------------------------- tracker


class TrackerTextIn(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=500_000,
        description="Text of a Tar Heel Tracker PDF, one visual line per line. The web UI "
        "extracts it in the browser, so the PDF itself is never uploaded.",
    )


class ImportedCourseOut(BaseModel):
    course_id: str
    grade: str
    credits: float
    title: str


class TrackerImportOut(BaseModel):
    programs: list[str]
    completed_courses: list[ImportedCourseOut]
    satisfied_requirements: list[str]
    credits_earned: float | None
    next_term: str | None
    class_year: int | None
    in_progress: list[str]
    other_credit: list[str]
    notes: list[str]

    @classmethod
    def from_domain(cls, result: TrackerImport) -> TrackerImportOut:
        return cls(
            programs=list(result.program_ids),
            completed_courses=[
                ImportedCourseOut(
                    course_id=c.course_id, grade=c.grade, credits=c.credits, title=c.title
                )
                for c in result.completed
            ],
            satisfied_requirements=list(result.satisfied_requirements),
            credits_earned=result.credits_earned,
            next_term=str(result.next_term) if result.next_term else None,
            class_year=result.class_year,
            in_progress=list(result.in_progress),
            other_credit=list(result.other_credit),
            notes=list(result.notes),
        )


class OfferedTermOut(BaseModel):
    term: str
    courses: list[str]
