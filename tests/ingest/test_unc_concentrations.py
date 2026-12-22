"""Concentrations, tracks and "see list below" lists on a hand-made program page."""

from heelplan.ingest.json_loader import parse_program
from heelplan.ingest.unc_catalog import page_sections, parse_program_page, table_courses
from heelplan.ingest.unc_concentrations import (
    SPECS,
    Fill,
    Group,
    Option,
    Spec,
    apply_spec,
)
from tests.ingest.test_unc_catalog import a, comment_row, course_row, header_row, row


def option_row(code: str) -> str:
    """A course in a list to choose from: no hours of its own."""
    return row("odd", f'<td class="codecol">{a(code)}</td><td>Title</td><td class="hourscol"></td>')


def table(*rows: str) -> str:
    return f'<table class="sc_courselist"><tbody>{"".join(rows)}</tbody></table>'


FOOTNOTE = '<dl class="sc_footnotes"><dt>H</dt><dd>Honors version available.</dd></dl>'

PAGE = (
    "<title>Data Science Major, B.A. &lt; UNC</title> 2026-2027 Undergraduate Catalog"
    '<div id="requirementstextcontainer"><h2>Requirements</h2>'
    + table(
        header_row("Core Requirements"),
        course_row("DATA 110"),
        comment_row("Four additional courses from a concentration area (see below)", 12),
        comment_row("Two electives from the list below", 6),
    )
    + "<h3>Electives</h3>"
    + table(option_row("STOR 120"), option_row("STOR 155"), option_row("COMP 110"))
    + FOOTNOTE
    + "<h3>Data Journalism</h3><p>This concentration tells stories with data.</p>"
    + table(
        course_row("MEJO 157"),
        comment_row("Select one of the following options:", 3),
        option_row("MEJO 358"),
        option_row("MEJO 560"),
    )
    + "<h3>Economic Analysis</h3>"
    + table(option_row("ECON 400"), option_row("ECON 410"), option_row("ECON 511"))
    + "<h3>Machine Learning</h3>"
    + table(option_row("COMP 562"), option_row("STOR 565"))
    + '</div><div id="overviewtextcontainer"></div>'
)
KNOWN = {
    "DATA 110", "STOR 120", "STOR 155", "COMP 110", "MEJO 157", "MEJO 358", "MEJO 560",
    "ECON 400", "ECON 410", "ECON 511", "COMP 562", "STOR 565", "HIST 101", "HIST 102",
}  # fmt: skip


def test_page_sections_have_headings_and_intro_without_footnotes() -> None:
    sections = page_sections(PAGE)
    assert [s.heading for s in sections] == [
        "Requirements",
        "Electives",
        "Data Journalism",
        "Economic Analysis",
        "Machine Learning",
    ]
    assert sections[2].intro == "This concentration tells stories with data."
    assert "Honors" not in sections[3].intro
    assert table_courses(sections[1].table) == ["STOR 120", "STOR 155", "COMP 110"]


def test_a_line_with_hours_followed_by_unpriced_courses_is_a_list() -> None:
    # "Pre-1800 course (select one)" used to make every listed course required.
    page = (
        "<title>English Major, B.A. &lt; UNC</title>"
        '<div id="requirementstextcontainer">'
        + table(
            comment_row("Pre-1800 course (select one)", 3),
            option_row("ENGL 120"),
            option_row("ENGL 121"),
            course_row("ENGL 300"),  # has its own hours: required, not an option
        )
        + "</div>"
    )
    program = parse_program_page(page, "english-major-ba")
    assert program is not None
    first, second = program["requirements"]
    assert (first["kind"], first["count"], first["courses"]) == (
        "choose",
        1,
        ["ENGL 120", "ENGL 121"],
    )
    assert (second["kind"], second["courses"]) == ("all", ["ENGL 300"])


SPEC = Spec(
    fills=(Fill(r"Two electives from the list below", r"^Electives$"),),
    groups=(
        Group(
            "concentration",
            "Concentration",
            True,
            (
                Option("^Data Journalism$", "requirements", replaces=r"concentration area"),
                Option("^Economic Analysis$", "list", replaces=r"concentration area"),
            ),
        ),
        Group("pathway", "Pathway", False, (Option("^Machine Learning$", "focus"),)),
    ),
)


def _apply(spec: Spec = SPEC) -> tuple[dict, list[str]]:
    raw = parse_program_page(PAGE, "data-science-major-ba")
    assert raw is not None
    problems = apply_spec(raw, page_sections(PAGE), spec, KNOWN)
    return raw, problems


def test_fill_points_a_placeholder_at_its_list() -> None:
    raw, problems = _apply()
    assert problems == []
    electives = raw["requirements"][2]
    assert electives["id"] == "r3"
    assert (electives["kind"], electives["count"]) == ("choose", 2)  # 6 credits / 3
    assert electives["courses"] == ["STOR 120", "STOR 155", "COMP 110"]


def test_concentration_options() -> None:
    raw, _ = _apply()
    concentration, pathway = raw["concentrations"]
    journalism, economics = concentration["options"]
    assert (concentration["required"], pathway["required"]) == (True, False)

    # "requirements": its own table, replacing the base placeholder
    assert journalism["id"] == "data-journalism"
    assert journalism["replaces"] == ["r2"]
    assert journalism["description"] == "This concentration tells stories with data."
    assert [r["kind"] for r in journalism["requirements"]] == ["all", "choose"]
    assert all(
        r["id"].startswith("concentration-data-journalism-") for r in journalism["requirements"]
    )

    # "list": a choose requirement sized like the placeholder it fills (12 credits = 4,
    # but the list has only 3 courses)
    (req,) = economics["requirements"]
    assert (req["kind"], req["count"]) == ("choose", 3)
    assert req["courses"] == ["ECON 400", "ECON 410", "ECON 511"]
    assert economics["replaces"] == ["r2"]

    # "focus": courses only
    (ml,) = pathway["options"]
    assert (ml["requirements"], ml["replaces"], ml["focus"]) == ([], [], ["COMP 562", "STOR 565"])

    program = parse_program(raw)  # the app can load it
    assert [g.id for g in program.concentration_groups] == ["concentration", "pathway"]


def test_whole_option_replaces_everything_and_outside_rule() -> None:
    spec = Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                (
                    Option("^Requirements$", "whole", name="Standard"),
                    Option(
                        "^Economic Analysis$",
                        "list",
                        replaces=r"concentration area",
                        outside=(r"Two electives", "HIST"),
                    ),
                ),
            ),
        )
    )
    raw, _ = _apply(spec)
    standard, economics = raw["concentrations"][0]["options"]
    assert standard["replaces"] == ["r1", "r2", "r3"]
    assert len(standard["requirements"]) == 3
    outside = economics["requirements"][-1]
    assert outside["match"] == {"subject": "HIST", "exclude": ["ECON 400", "ECON 410", "ECON 511"]}
    assert "r3" in economics["replaces"]


def test_patterns_that_match_nothing_are_reported() -> None:
    spec = Spec(
        fills=(Fill("no such requirement", "^Electives$"),),
        groups=(Group("g", "G", True, (Option("^No such heading$", "focus"),)),),
    )
    _, problems = _apply(spec)
    assert len(problems) == 2


def test_every_spec_names_real_kinds() -> None:
    for slug, spec in SPECS.items():
        for group in spec.groups:
            assert group.options, slug
            for option in group.options:
                assert option.kind in ("requirements", "list", "whole", "focus"), slug
                if option.kind == "list":
                    assert option.replaces, f"{slug}: a list option must fill a placeholder"
