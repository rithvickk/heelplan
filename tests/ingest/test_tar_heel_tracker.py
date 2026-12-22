"""Tar Heel Tracker import: parse the PDF's text, then map it onto HeelPlan's data.

SAMPLE is a made-up student, laid out the way pdf.js reads a real tracker (see
``trackerText`` in web/index.html): header lines full width, then each page's left
column, then its right column. Wrapped course titles continue on the next line.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from heelplan.api.container import AppContainer, build_container
from heelplan.common import Season, Term
from heelplan.config import Settings
from heelplan.ingest.tar_heel_tracker import match_program, parse_tracker, to_import

SAMPLE = """\
Tar Heel Tracker
Test Student 000000000
01-DEC-26 10:00 AM Degree Requirement Stats
Requirement Required Completed Remaining In Progress
Program Requirement 2.000 3.500
Term Minimum Degree Hours 120 40 80 13
Undergraduate Career 2026 Fall
Minimum 45 Hours at UNC 45 14 31 13
AS Bachelor Program 2026 Fall
Psychology Major 2026 Fall
Computer Science (BS) Second Major 2026 Fall
Underwater Basket Weaving Minor 2026 Fall
Catalog Year 2026-2027 (Expand for Important Advisement Report
Satisfied: Global Limits
∆ Not Satisfied : In-Progress Courses
COMP 210 ANALYSIS OF DATA 3.00 2027 Spr
STRUCTURE
IDST 101 COLLEGE THRIVING 1.00 2027 Spr
Satisfied: First-Year Foundations
∆ Satisfied: ENGL 105 or ENGL 105i
· Courses: 1 required, 1 taken, 0 needed
ENGL 105 ENG COMP & RHETORIC 3.00 2026 Fall TR
∆ Satisfied: First Year Seminar or Launch
COMP 89 FYS: SPECIAL TOPICS 3.00 2026 Fall A
∆ Satisfied: Aesthetic and Interpretive Analysis
MUSC 141 WEST MUSC SURVEY 3.00 2026 Fall BE
∆ Satisfied: Natural Scientific Investigation
GENR 116 IDEAS GE FC-NATSCI 3.00 2026 Fall TR
∆ Not Satisfied : Research and Discovery
· Courses: 1 required, 0 taken, 1 needed
Overall Requirement Not Satisfied: Reflection and Integration: R&D; Hi-
∆ Satisfied: Quantitative Reasoning
MATH 231 CALC FUNC ONE VAR I 4.00 2026 Fall BE
Page 1 of 2
Tar Heel Tracker
∆ Satisfied: Ways of Knowing
COMP 110 INTRO PROGRAMMING 3.00 2026 Fall C
COMP 110 INTRO PROGRAMMING 3.00 2026 Fall C
COMP 110 INTRO PROGRAMMING 3.00 2025 Sum1 B+
HIST ---- HIST GENERAL ELECTIVE 3.00 2026 Fall BE
PSYC 101 GENERAL PSYCHOLOGY 3.00 2026 Fall W
"""


@pytest.fixture(scope="module")
def container() -> AppContainer:
    return build_container(Settings(simulation_history_hours=1, log_level="WARNING"))


def test_parse_reads_header_rows_and_headings() -> None:
    report = parse_tracker(SAMPLE)
    assert report.programs == (
        "Psychology Major",
        "Computer Science (BS) Second Major",
        "Underwater Basket Weaving Minor",
    )
    assert (report.hours_completed, report.hours_in_progress) == (40, 13)
    assert report.catalog_year == "2026-2027"
    rows = {(c.subject, c.number, str(c.term)): c for c in report.courses}
    assert rows[("COMP", "210", "Spring 2027")].grade is None  # in progress
    assert rows[("MATH", "231", "Fall 2026")].grade == "BE"
    assert rows[("COMP", "110", "Summer 2025")].grade == "B+"
    assert rows[("HIST", "----", "Fall 2026")].course_id is None
    # Repeated rows (the tracker lists a course under every requirement it meets) collapse.
    assert sum(1 for c in report.courses if c.number == "110") == 2
    assert "Research and Discovery" not in report.satisfied  # "Not Satisfied"
    assert "Quantitative Reasoning" in report.satisfied


def test_import_maps_onto_heelplan(container: AppContainer) -> None:
    result = to_import(
        parse_tracker(SAMPLE), container.catalog, container.programs, "UNC-GENED-IDEAS-2025"
    )
    assert result.program_ids == ("PSYCHOLOGY-MAJOR-BA", "COMPUTER-SCIENCE-MAJOR-BS")
    assert any("Underwater Basket Weaving" in note for note in result.notes)

    grades = {c.course_id: c.grade for c in result.completed}
    assert grades["COMP 110"] == "B+"  # retaken: the best attempt counts
    assert grades["MATH 231"] == "TR"  # BE (credit by exam) is placement credit
    assert grades["COMP 210"] == "IP"
    assert "PSYC 101" not in grades  # withdrawn
    assert result.in_progress == ("COMP 210", "IDST 101")
    assert "GENR 116 (3 cr)" in result.other_credit  # not a catalog course
    assert "HIST elective (3 cr)" in result.other_credit

    done = {key.split(":")[1] for key in result.satisfied_requirements}
    assert {"writing", "fy-seminar", "fc-aesth", "fc-natsci", "fc-quant", "fc-knowing"} <= done
    assert "research" not in done

    assert result.credits_earned == 53  # completed + in-progress hours
    assert result.next_term == Term(Season.FALL, 2027)
    # First UNC-graded term is Summer 2025 (academic year 2024-25), so Fall 2027 is year 4.
    assert result.class_year == 4


def test_class_year_ignores_terms_with_only_placement_credit(container: AppContainer) -> None:
    text = (
        "MATH 231 CALC 4.00 2026 Fall BE\n"
        "COMP 110 INTRO 3.00 2026 Fall A\n"
        "COMP 210 DS 3.00 2027 Spr\n"
    )
    result = to_import(parse_tracker(text), container.catalog, container.programs, None)
    assert result.next_term == Term(Season.FALL, 2027)
    assert result.class_year == 2


def test_not_a_tracker_says_so(container: AppContainer) -> None:
    result = to_import(parse_tracker("hello"), container.catalog, container.programs, None)
    assert result.completed == () and result.next_term is None
    assert result.notes


@pytest.mark.parametrize(
    ("tracker_name", "expected"),
    [
        ("Computer Science (BA) Second Major", "COMPUTER-SCIENCE-MAJOR-BA"),
        ("Computer Science (BS) Major", "COMPUTER-SCIENCE-MAJOR-BS"),
        ("Business Administration Major", "BUSINESS-ADMINISTRATION-MAJOR-BSBA"),
        ("Computer Science Minor", "COMPUTER-SCIENCE-MINOR"),
        ("Biology (BS) Major", "BIOLOGY-MAJOR-BS"),  # not the Quantitative Biology track
        ("Underwater Basket Weaving Major", None),
    ],
)
def test_match_program(container: AppContainer, tracker_name: str, expected: str | None) -> None:
    assert match_program(tracker_name, container.programs.values()) == expected


def test_the_web_pages_sample_student_imports_cleanly(container: AppContainer) -> None:
    """The start page's "Try it with a sample student" must keep working as data changes."""
    html = (Path(__file__).parents[2] / "src/heelplan/web/index.html").read_text(encoding="utf-8")
    match = re.search(r'<script type="text/plain" id="sample-tracker">(.*?)</script>', html, re.S)
    assert match
    result = to_import(
        parse_tracker(match.group(1).strip()),
        container.catalog,
        container.programs,
        "UNC-GENED-IDEAS-2025",
    )
    assert result.program_ids == ("DATA-SCIENCE-MAJOR-BA",)
    assert result.next_term == Term(Season.SPRING, 2027)  # the term with real sections
    assert result.class_year == 2
    assert not result.notes and not result.other_credit
    assert container.programs["DATA-SCIENCE-MAJOR-BA"].concentration_groups  # shows Focus
