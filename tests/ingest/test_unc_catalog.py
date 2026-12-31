"""Parser tests on small HTML snippets copied from catalog.unc.edu's markup."""

import pytest

from heelplan.ingest.unc_catalog import (
    parse_concurrent,
    parse_course_page,
    parse_program_page,
    parse_requisites,
    parse_table,
    refine_text_requirement,
)


def a(code: str, text: str | None = None) -> str:
    """A catalog course link: the title attribute holds the full code."""
    return f'<a href="/search/?P={code}" title="{code}" class="bubblelink code">{text or code}</a>'


# ------------------------------------------------------------------- prerequisites


def test_semicolons_are_and_and_or_is_any() -> None:
    tree, coreqs = parse_requisites(
        f"Requisites: Prerequisite, {a('COMP 210')} ; {a('COMP 283')} or {a('MATH 381')} ."
    )
    assert tree == {"all": ["COMP 210", {"any": ["COMP 283", "MATH 381"]}]}
    assert coreqs == []


def test_bare_numbers_inherit_the_subject() -> None:
    tree, _ = parse_requisites(f"Prerequisites, {a('MATH 231')} or 241.")
    assert tree == {"any": ["MATH 231", "MATH 241"]}


def test_global_minimum_grade_applies_to_every_course() -> None:
    tree, _ = parse_requisites(
        f"Prerequisites, {a('COMP 110')} and {a('MATH 231')} ; a grade of C or better is required"
    )
    assert tree == {
        "all": [
            {"course": "COMP 110", "min_grade": "C"},
            {"course": "MATH 231", "min_grade": "C"},
        ]
    }


def test_c_or_better_is_not_an_or() -> None:
    tree, _ = parse_requisites(
        f"Prerequisite, A C or better in one of the following courses: {a('MATH 130')} , "
        f"{a('MATH 231')} , or {a('STOR 155')} ."
    )
    assert tree == {
        "any": [
            {"course": "MATH 130", "min_grade": "C"},
            {"course": "MATH 231", "min_grade": "C"},
            {"course": "STOR 155", "min_grade": "C"},
        ]
    }


def test_and_binds_looser_than_or() -> None:
    tree, _ = parse_requisites(
        f"Prerequisites, {a('COMP 210')} or {a('COMP 410')} and {a('COMP 283')} or {a('MATH 381')}"
    )
    assert tree == {"all": [{"any": ["COMP 210", "COMP 410"]}, {"any": ["COMP 283", "MATH 381"]}]}


def test_leading_or_clause_is_an_alternative() -> None:
    tree, _ = parse_requisites(
        f"Prerequisites, {a('COMP 211')} and {a('COMP 301')} ; or {a('COMP 401')} , "
        f"{a('COMP 410')} , and {a('COMP 411')}"
    )
    assert tree == {
        "any": [
            {"all": ["COMP 211", "COMP 301"]},
            {"all": ["COMP 401", "COMP 410", "COMP 411"]},
        ]
    }


def test_pre_or_corequisites_and_permission_are_skipped() -> None:
    tree, coreqs = parse_requisites(
        f"Prerequisites, {a('COMP 110')} ; Pre- or corequisites, {a('COMP 283')} ."
    )
    assert tree == "COMP 110"
    tree, _ = parse_requisites(f"Prerequisites, permission of the instructor; {a('COMP 110')}")
    assert tree == "COMP 110"
    tree, coreqs = parse_requisites(f"Corequisite, {a('PHYS 118L')} .")
    assert tree is None
    assert coreqs == ["PHYS 118L"]


# ------------------------------------------------------------------------- courses

COURSE_PAGE = f"""
<div class="courseblock"><div class="cols noindent">
<span class="text detail-code margin--tiny"><strong>COMP 210.</strong></span>
<span class="text detail-title margin--tiny"><strong>Data Structures and Analysis.</strong></span>
<span class="text detail-hours margin--tiny"><strong>3 Credits.</strong></span></div>
<div class="noindent"><p class="courseblockextra">Trees &amp; graphs.</p></div>
<div class="noindent"><span class="text detail-idea_action margin--default"><span class="label">
<strong>IDEAs in Action Gen Ed:</strong></span> FC-QUANT, HI-INTERN.</span> </div>
<div class="noindent"><span class="text detail-requisites margin--default"><span class="label">
<strong>Requisites: </strong></span>Prerequisite, {a("COMP 110")} .</span> </div>
</div>
<div class="courseblock"><div class="cols noindent">
<span class="text detail-code margin--tiny"><strong>COMP 691H.</strong></span>
<span class="text detail-title margin--tiny"><strong>Honors Thesis.</strong></span>
<span class="text detail-hours margin--tiny"><strong>1-3 Credits.</strong></span></div>
</div>
"""


def test_course_page() -> None:
    first, second = parse_course_page(COURSE_PAGE)
    assert first == {
        "subject": "COMP",
        "number": "210",
        "title": "Data Structures and Analysis",
        "credits": 3,
        "description": "Trees & graphs.",
        "gen_eds": ["FC-QUANT", "HI-INTERN"],
        "prerequisites": "COMP 110",
    }
    assert (second["number"], second["credits"]) == ("691H", 1)  # ranges use the minimum


# ------------------------------------------------------------------------ programs


def row(cls: str, body: str) -> str:
    return f'<tr class="{cls}">{body}</tr>'


def course_row(code: str, hours: int = 3) -> str:
    return row(
        "odd", f'<td class="codecol">{a(code)}</td><td>Title</td><td class="hourscol">{hours}</td>'
    )


def or_row(code: str) -> str:
    return row("orclass odd", f'<td class="codecol orclass">or {a(code)}</td><td>Title</td>')


def comment_row(text: str, hours: int | None = None) -> str:
    return row(
        "even",
        f'<td colspan="2"><span class="courselistcomment">{text}</span> <sup>1</sup></td>'
        f'<td class="hourscol">{hours or ""}</td>',
    )


def header_row(text: str) -> str:
    return row(
        "areaheader",
        f'<td colspan="2"><span class="courselistcomment areaheader">{text}</span></td>',
    )


PROGRAM_PAGE = (
    "<title>Computer Science Major, B.S. &lt; UNC</title> 2026-2027 Undergraduate Catalog"
    '<div id="requirementstextcontainer"><table class="sc_courselist">'
    '<thead><tr class="hidden noscript"><th>Code</th><th>Title</th></tr></thead><tbody>'
    + header_row("Core Requirements")
    + course_row("COMP 210")
    + course_row("COMP 211")
    + course_row("COMP 283")
    + or_row("MATH 381")
    + comment_row(
        f"Five additional COMP courses numbered 420 or higher (excluding {a('COMP 496')}).", 15
    )
    + header_row("Additional Requirements")
    + comment_row("Two science courses chosen from:", 8)
    + course_row("PHYS 118", 4)
    + course_row("CHEM 101", 4)
    + course_row("BIOL 101", 4)
    + comment_row("An approved capstone experience", 3)
    + comment_row("Majors must complete all IDEAs in Action requirements.")
    + row("listsum", '<td colspan="2">Total Hours</td><td class="hourscol">65</td>')
    + "</tbody></table></div>"
)


def test_program_page() -> None:
    program = parse_program_page(PROGRAM_PAGE, "computer-science-major-bs")
    assert program is not None
    assert program["id"] == "COMPUTER-SCIENCE-MAJOR-BS"
    assert (program["kind"], program["degree"], program["catalog_year"]) == (
        "major",
        "BS",
        "2026-2027",
    )
    reqs = program["requirements"]
    assert reqs[0] == {
        "id": "r1",
        "name": "Core Requirements",
        "kind": "all",
        "courses": ["COMP 210", "COMP 211"],
    }
    assert reqs[1]["kind"] == "choose" and reqs[1]["courses"] == ["COMP 283", "MATH 381"]
    assert reqs[2]["match"] == {"subject": "COMP", "min_level": 420, "exclude": ["COMP 496"]}
    assert reqs[2]["count"] == 5
    assert reqs[3]["count"] == 2
    assert reqs[3]["courses"] == ["PHYS 118", "CHEM 101", "BIOL 101"]
    assert reqs[3]["name"] == "Additional Requirements: Two science courses chosen from"
    assert reqs[4]["kind"] == "credits" and reqs[4]["match"] == {
        "text": "An approved capstone experience"
    }
    assert "Majors must complete all IDEAs in Action requirements." in program["notes"]


def test_minor_and_missing_table() -> None:
    minor = PROGRAM_PAGE.replace("Computer Science Major, B.S.", "Computer Science Minor")
    program = parse_program_page(minor, "computer-science-minor")
    assert program is not None and program["kind"] == "minor"
    assert parse_program_page("<title>Nothing &lt; UNC</title>", "nothing") is None


def indent_row(text: str) -> str:
    return row(
        "even",
        '<td colspan="2"><div style="margin-left:20px;" class="blockindent">'
        f'<span class="courselistcomment commentindent">{text}</span></div></td>'
        '<td class="hourscol"></td>',
    )


def test_list_with_a_level_rule_and_exclusions() -> None:
    # CS minor: "Two courses from: COMP 311, or COMP courses 420 or greater excluding ..."
    page = (
        "<title>Computer Science Minor &lt; UNC</title> 2026-2027 Undergraduate Catalog"
        '<div id="requirementstextcontainer"><table class="sc_courselist"><tbody>'
        + comment_row("Two courses from the following options:", 6)
        + course_row("COMP 311")
        + indent_row(f"COMP courses 420 or greater excluding {a('COMP 495')} and {a('COMP 692H')}")
        + "</tbody></table></div>"
    )
    program = parse_program_page(page, "computer-science-minor")
    assert program is not None
    (req,) = program["requirements"]
    assert req["courses"] == ["COMP 311"]  # the excluded courses are not options
    assert req["match"] == {
        "subject": "COMP",
        "min_level": 420,
        "exclude": ["COMP 495", "COMP 692H"],
    }
    assert req["count"] == 2  # not capped at the one listed course: the rule is open-ended


SUBJECTS = {"BUSI", "COMP", "MATH", "SPAN", "CMPL", "ARAB"}


def _text_rule(text: str, credits: float = 9) -> dict:
    return {"id": "r", "name": "R", "kind": "credits", "credits": credits, "match": {"text": text}}


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("19.5 credit hours of business electives", {"subject": "BUSI", "min_level": 300}),
        (
            "Students must complete at least 15 hours in coursework taken outside the "
            "Kenan-Flagler Business School.",
            {"not_subjects": ["BUSI"]},
        ),
        ("Three language courses beyond ARAB 203", {"subject": "ARAB", "min_level": 204}),
        (
            "Three additional courses numbered between CMPL 200 and CMPL 699",
            {"subject": "CMPL", "min_level": 200, "max_level": 699},
        ),
        (
            "At least three more MATH courses numbered above 520, excluding MATH 528L",
            {"subject": "MATH", "min_level": 521, "exclude": ["MATH 528L"]},
        ),
    ],
)
def test_text_requirements_become_rules(text: str, match: dict) -> None:
    assert refine_text_requirement(_text_rule(text), "COMP", SUBJECTS)["match"] == match


@pytest.mark.parametrize(
    "text",
    [
        "SPAN 300",  # a bare course code
        "Two elective courses chosen from the list below",
        "At least three EMES and/or allied science electives (see chart)",
        "Two courses in COMP or MATH",  # two subjects: can't tell which
    ],
)
def test_text_requirements_left_alone_when_unclear(text: str) -> None:
    requirement = _text_rule(text)
    assert refine_text_requirement(requirement, "COMP", SUBJECTS) == requirement


def test_fill_to_120_requirements_are_dropped() -> None:
    text = "Remaining General Education requirements and enough free electives to accumulate 120"
    assert refine_text_requirement(_text_rule(text, 61), "MATH", SUBJECTS) is None


def test_at_least_two_of_a_list_means_any_pair() -> None:
    tree, _ = parse_requisites(
        "Requisites: Prerequisites, COMP 301 and 311; as well as at least two chosen from "
        "COMP 421, 423, 426."
    )
    assert tree == {
        "all": [
            {"all": ["COMP 301", "COMP 311"]},
            {
                "any": [
                    {"all": ["COMP 421", "COMP 423"]},
                    {"all": ["COMP 421", "COMP 426"]},
                    {"all": ["COMP 423", "COMP 426"]},
                ]
            },
        ]
    }


def test_bare_numbers_after_comma_or_inherit_the_subject() -> None:
    tree, _ = parse_requisites("Requisites: Prerequisites, MATH 231, 232, or 241.")
    assert tree == {"any": ["MATH 231", "MATH 232", "MATH 241"]}
    tree, _ = parse_requisites(
        "Requisites: Prerequisites, ARTS 208 and any two of ARTS 238, 338, or 348."
    )
    assert tree["all"][0] == "ARTS 208"
    assert len(tree["all"][1]["any"]) == 3  # three possible pairs


def test_pre_or_corequisites_are_read_on_their_own() -> None:
    text = (
        f"Requisites: Prerequisite, {a('PHYS 114')} or {a('PHYS 118')} ; "
        f"Pre- or corequisite, {a('MATH 383')} ."
    )
    tree, coreqs = parse_requisites(text)
    assert tree == {"any": ["PHYS 114", "PHYS 118"]}
    assert coreqs == []
    assert parse_concurrent(text) == "MATH 383"
    assert parse_concurrent(f"Prerequisite, {a('COMP 110')} .") is None


def test_lowercase_corequisite_is_not_a_prerequisite() -> None:
    # NURS 484: reading NURS 410 as a prerequisite made it impossible to schedule
    tree, coreqs = parse_requisites(
        f"Requisites: Prerequisites, {a('NURS 311')} , {a('NURS 330')} , and {a('NURS 352')} ; "
        f"corequisite, {a('NURS 410')} ."
    )
    assert tree == {"all": ["NURS 311", "NURS 330", "NURS 352"]}
    assert coreqs == ["NURS 410"]


def option_row(code: str) -> str:
    """A course in a list to choose from: no hours of its own."""
    return row("odd", f'<td class="codecol">{a(code)}</td><td>Title</td><td class="hourscol"></td>')


def test_lists_under_area_headers_are_options_of_the_row_above() -> None:
    # Environmental Studies, Sustainability Track: each pillar listed under its own header
    table = (
        header_row("Core Requirements")
        + comment_row(
            "One course from each of the Pillars of Sustainability (4 courses total):", 12
        )
        + header_row("Equity")
        + "".join(option_row(c) for c in ("ANTH 306", "ENEC 309", "GEOG 437"))
        + header_row("Economics")
        + "".join(option_row(c) for c in ("ECON 455", "ENEC 380", "ENEC 473"))
        + header_row("Environment")
        + "".join(option_row(c) for c in ("ENEC 304", "ENEC 324", "BIOL 256"))
        + header_row("Additional Requirements")
        + course_row("ECON 101")
    )
    reqs = parse_table(table, "Requirements")
    assert reqs[0]["kind"] == "choose" and reqs[0]["count"] == 4
    assert len(reqs[0]["courses"]) == 9  # every pillar's courses
    assert reqs[0]["name"].startswith("Core Requirements: One course from each")
    assert reqs[1] == {
        "id": "r2",
        "name": "Additional Requirements",
        "kind": "all",
        "courses": ["ECON 101"],
    }


def test_distribution_rule_is_not_a_list_of_options() -> None:
    # Philosophy: the nine courses are any PHIL courses, one from each area below
    table = (
        comment_row("A major requires nine PHIL courses. The nine courses must include:", 27)
        + header_row("History of Philosophy")
        + "".join(option_row(c) for c in ("PHIL 210", "PHIL 215"))
        + header_row("Ethics")
        + "".join(option_row(c) for c in ("PHIL 160", "PHIL 163"))
    )
    assert all(r["kind"] != "choose" or r["count"] != 9 for r in parse_table(table, "Core"))


def test_bare_label_rows_also_separate_option_areas() -> None:
    # Environmental Science, Quantitative Energy Systems: "Informatics", "Statistics"...
    table = (
        comment_row("Two courses each from two of the following quantitative skills", 12)
        + comment_row("Informatics")
        + "".join(option_row(c) for c in ("BUSI 410", "INLS 161", "INLS 382", "STOR 305"))
        + comment_row("Statistics")
        + "".join(option_row(c) for c in ("ENEC 562", "STOR 455", "STOR 435", "STOR 556"))
        + comment_row(
            "Enough General Education courses and free electives to satisfy 120-credit hours.", 51
        )
    )
    reqs = parse_table(table, "Core Requirements")
    assert (reqs[0]["kind"], reqs[0]["count"], len(reqs[0]["courses"])) == ("choose", 4, 8)
    # "...to satisfy 120-credit hours" is dropped: the planner adds free electives itself
    assert refine_text_requirement(reqs[1], None, set()) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Only the last course is advice; the first two are required.
        (
            f"Prerequisites, {a('BIOL 103')} and {a('BIOL 104')} , {a('BIOL 260')} recommended.",
            {"all": ["BIOL 103", "BIOL 104"]},
        ),
        # A separate "recommended ..." clause
        (
            f"Prerequisite, {a('BMME 325')} or {a('CHEM 430')} ; "
            f"recommended {a('BMME 521')} or 511.",
            {"any": ["BMME 325", "CHEM 430"]},
        ),
        # A sentence of advice, and the examples after it
        (
            f"Prerequisite, A methods course is recommended, but not required; examples include: "
            f"{a('SOCI 251')} , {a('PSYC 210')} , {a('STOR 155')} .",
            None,
        ),
        (f"Prerequisite, {a('PLAN 363')} is recommended but not required.", None),
    ],
    ids=["trailing", "leading", "sentence", "not-required"],
)
def test_recommended_courses_are_not_prerequisites(text: str, expected: object) -> None:
    tree, _ = parse_requisites(text)
    assert tree == expected
