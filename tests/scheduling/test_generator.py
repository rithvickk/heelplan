from datetime import time

import pytest

from heelplan.catalog.models import Section, SectionComponent, Weekday
from heelplan.scheduling.generator import Preferences, generate_schedules, score
from tests.conftest import make_section


def _ids(schedule) -> list[str]:  # type: ignore[no-untyped-def]
    return [s.section_id for s in schedule.sections]


def test_only_conflict_free_combinations(sections: list[Section]) -> None:
    # COMP 211 (TR 14:30) overlaps COMP 210-002 (TR 14:00), so 210 must be 001.
    result = generate_schedules(["COMP 210", "COMP 211"], sections, limit=10)
    assert result.combinations_found == 1
    assert _ids(result.schedules[0]) == ["2027SP-COMP210-001", "2027SP-COMP211-001"]
    assert not result.truncated


def test_impossible_request_returns_no_schedules() -> None:
    clash = [
        make_section("COMP 110", "001", "MWF", "09:00", "10:00"),
        make_section("MATH 231", "001", "MWF", "09:30", "10:30"),
    ]
    result = generate_schedules(["COMP 110", "MATH 231"], clash)
    assert result.schedules == ()
    assert result.combinations_found == 0


def test_courses_without_sections_are_reported(sections: list[Section]) -> None:
    result = generate_schedules(["COMP 210", "comp 999"], sections)
    assert result.missing == ("COMP 999",)
    assert result.schedules  # still schedules the courses that do have sections


def test_free_day_preference_ranks_schedules() -> None:
    options = [
        make_section("COMP 110", "001", "MWF", "10:00", "10:50"),
        make_section("COMP 110", "002", "TR", "10:00", "11:15"),
    ]
    prefs = Preferences(free_days=frozenset({Weekday.FRI}))
    result = generate_schedules(["COMP 110"], options, prefs)
    assert [s.sections[0].section_number for s in result.schedules] == ["002", "001"]
    assert any("free" in note for note in result.schedules[1].notes)


def test_early_classes_and_full_sections_are_penalized() -> None:
    options = [
        make_section("COMP 110", "001", "TR", "08:00", "09:15"),
        make_section("COMP 110", "002", "TR", "11:00", "12:15"),
        make_section("COMP 110", "003", "TR", "13:00", "14:15"),
    ]
    prefs = Preferences(earliest_start=time(10, 0))
    result = generate_schedules(
        ["COMP 110"], options, prefs, full_section_ids={"2027SP-COMP110-002"}
    )
    assert [s.sections[0].section_number for s in result.schedules] == ["003", "002", "001"]


def test_gaps_between_classes_are_penalized() -> None:
    tight = [
        make_section("COMP 110", "001", "MW", "09:00", "10:00"),
        make_section("MATH 231", "001", "MW", "10:00", "11:00"),
    ]
    spread = [tight[0], make_section("MATH 231", "001", "MW", "14:00", "15:00")]
    prefs = Preferences()
    assert score(tight, prefs)[0] == 0
    penalty, notes = score(spread, prefs)
    assert penalty == 8  # 4 idle hours on each of two days
    assert notes


def test_preferred_instructor_is_a_bonus() -> None:
    base = make_section("COMP 110", "001", "MW", "09:00", "10:00")
    liked = Section(base.course_id, "002", base.term, "Dr. Liked", base.meetings)
    prefs = Preferences(preferred_instructors=frozenset({"Dr. Liked"}))
    result = generate_schedules(["COMP 110"], [base, liked], prefs)
    assert result.schedules[0].sections[0].instructor == "Dr. Liked"
    assert result.schedules[0].penalty < 0


def test_lecture_and_lab_are_separate_slots() -> None:
    lecture = make_section("PHYS 118", "001", "MWF", "09:00", "09:50")
    lab_ok = make_section("PHYS 118", "401", "T", "13:00", "15:50")
    lab_clash = make_section("PHYS 118", "402", "M", "09:00", "11:50")
    labs = [
        Section(
            s.course_id, s.section_number, s.term, s.instructor, s.meetings, SectionComponent.LAB
        )
        for s in (lab_ok, lab_clash)
    ]
    result = generate_schedules(["PHYS 118"], [lecture, *labs])
    assert result.combinations_found == 1
    assert {s.component for s in result.schedules[0].sections} == {
        SectionComponent.LECTURE,
        SectionComponent.LAB,
    }


def test_limit_and_node_budget() -> None:
    many = [
        make_section(f"COMP {100 + c}", f"{n:03d}", "MWF", f"{8 + n:02d}:00", f"{8 + n:02d}:50")
        for c in range(4)
        for n in range(1, 6)
    ]
    courses = [f"COMP {100 + c}" for c in range(4)]
    result = generate_schedules(courses, many, limit=3)
    assert len(result.schedules) == 3
    assert result.combinations_found == 5 * 4 * 3 * 2  # distinct hours, no two the same
    assert generate_schedules(courses, many, max_nodes=10).truncated
    with pytest.raises(ValueError):
        generate_schedules(courses, many, limit=0)
