"""Concentrations, tracks, options and "see list below" lists on UNC major pages.

The main requirements table of a catalog page is parsed automatically. Everything
after it is a heading plus a table, and what that table *means* differs from page to
page: a concentration the student must pick, a suggested pathway, a separate degree
option, or just the course list a main-table line points at ("four allied science
electives chosen from the course list below"). The HTML doesn't say which, so each
major was read by hand (catalog year 2025-2026) and its later tables are described
here. Every major with more than one table is listed; the comment after a slug says
what was decided where nothing is modelled.

Patterns are regular expressions, matched (case-insensitively) against section
headings or base requirement names.

Kinds of option:

- ``requirements``: the option's table is parsed like the main one and added; it
  replaces the base placeholder named by ``replaces`` ("Four additional courses from a
  concentration area").
- ``list``: the option's table is a plain course list; it fills the ``replaces``
  placeholder ("Five courses chosen from one of the following concentrations").
- ``whole``: the option is a complete separate set of requirements (Physics B.A.
  Astronomy Option); it replaces every base requirement. The main table is the first
  such option, so a student who hasn't chosen yet is planned with it.
- ``focus``: a suggested pathway; no requirement changes, but its courses are
  suggested first for the program's open electives.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from heelplan.ingest.unc_catalog import PageSection, parse_table, table_courses

Kind = Literal["requirements", "list", "whole", "focus"]


@dataclass(frozen=True)
class Fill:
    """A base requirement whose courses are listed in later tables."""

    requirement: str  # pattern for the requirement's name
    heading: str = ""  # pattern for the headings of the tables holding the list
    tables: tuple[int, ...] = ()  # or: the tables' positions on the page
    area: str | None = None  # only courses under this area header in those tables
    count: int | None = None  # courses needed; default: the requirement's credits / 3
    also: tuple[tuple[str, int], ...] = ()  # plus every course in these (subject, min level)


@dataclass(frozen=True)
class Option:
    heading: str  # pattern for the option's section heading
    kind: Kind
    name: str | None = None  # default: the heading
    replaces: str = ""  # pattern for base requirement names (requirements, list)
    count: int | None = None  # list: courses needed (default: from the replaced requirement)
    tables: tuple[int, ...] = ()  # use these tables instead of matching ``heading``
    fills: tuple[Fill, ...] = ()  # base placeholders this option points at other lists
    outside: tuple[str, str] | None = None  # (requirement pattern, subject): "courses
    # outside the field of concentration" = that subject, minus the option's courses


@dataclass(frozen=True)
class Group:
    id: str
    label: str
    required: bool
    options: tuple[Option, ...]


@dataclass(frozen=True)
class Spec:
    fills: tuple[Fill, ...] = ()
    groups: tuple[Group, ...] = ()
    extra_tables: tuple[int, ...] = ()  # later tables that are part of the base program


def _req(heading: str, replaces: str = "") -> Option:
    return Option(heading, "requirements", replaces=replaces)


def _list(heading: str, replaces: str, count: int | None = None, **kw: Any) -> Option:
    return Option(heading, "list", replaces=replaces, count=count, **kw)


def _whole(heading: str, name: str | None = None, **kw: Any) -> Option:
    return Option(heading, "whole", name=name, **kw)


def _focus(heading: str, name: str | None = None, **kw: Any) -> Option:
    return Option(heading, "focus", name=name, **kw)


_ALLIED = Fill(r"allied scien", r"^Allied Science Electives$")
_CS_PATHWAYS = Group(
    "pathway",
    "Pathway",
    False,
    tuple(
        _focus(f"^{name}$")
        for name in (
            "Artificial Intelligence",
            "Graphics and Game Development",
            "Human-Computer Interaction",
            "Mobile and Embedded Systems Engineering",
            "Security and Privacy",
            "Software Engineering",
            "Systems and Architecture",
            "Theory",
        )
    ),
)
_AOES = tuple(
    _focus(f"^{name}$")
    for name in (
        "Business of Health",
        "Consulting",
        "Entrepreneurship",
        "Finance",
        "Managing People and Organizations",
        "Marketing",
        "Operations Management",
        "Real Estate",
        "Sustainability",
    )
)

SPECS: dict[str, Spec] = {
    # african-african-american-diaspora-studies-major-ba: "Recommended" African language
    #   courses only.
    "american-studies-major-baamerican-indian-indigenous-studies-concentration": Spec(
        fills=(Fill(r"Select eight additional courses", r"^Electives$", count=8),)
    ),
    "applied-sciences-major-bs": Spec(
        groups=(
            Group(
                "track",
                "Track",
                True,
                (_req("^Environmental Engineering Track$"), _req("^Materials Engineering Track$")),
            ),
        )
    ),
    # archaeology-major-ba: one table.
    # art-history-major-ba: distribution lists for "Nine ARTH courses above 200,
    #   apportioned..."; the ARTH rule already covers them.
    "asian-studies-major-ba-arab-cultures-concentration": Spec(
        fills=(Fill(r"Four Arabic literature and culture", r"Arabic Literature and Culture"),)
    ),
    "asian-studies-major-ba-chinese-concentration": Spec(
        fills=(Fill(r"two culture courses", r"^Culture Courses$", count=2),),
        groups=(
            Group(
                "track",
                "Track",
                True,
                (
                    _whole("^Track A$", "Track A (started Chinese at the beginning level)"),
                    _whole("^Track B$", "Track B (heritage or advanced placement)"),
                ),
            ),
        ),
    ),
    # asian-studies-major-ba-general-concentration: its rules ("two courses each from two
    #   of six regions", "courses from two other departments") can't be expressed as lists.
    "asian-studies-major-ba-japanese-concentration": Spec(
        fills=(
            Fill(r"three advanced Japanese courses", r"^Advanced Japanese Courses$", count=3),
            Fill(r"two culture courses", r"^Culture Courses$", count=2),
        )
    ),
    "asian-studies-major-ba-persian-concentration": Spec(
        fills=(Fill(r"One Regional course", r"^Regional Coursework$", count=1),)
    ),
    "asian-studies-major-ba-south-asian-studies-concentration": Spec(
        fills=(Fill(r"^Core Requirements: Five courses", r"^Courses$", count=5),)
    ),
    "biology-major-ba": Spec(fills=(_ALLIED,)),
    "biology-major-bs": Spec(fills=(_ALLIED,)),
    "biology-major-bs-quantitative-biology-track": Spec(fills=(_ALLIED,)),
    "biomedical-engineering-major-bs": Spec(
        fills=(Fill(r"STEM elective", tables=(1,), count=1),),
        groups=(
            Group(
                "area",
                "Specialty area",
                False,
                tuple(
                    _list(f"^{area}$", r"Four specialty electives", 4)
                    for area in (
                        "Pharmacoengineering",
                        "Regenerative Medicine",
                        "Rehabilitation Engineering",
                        "Biosignals and Imaging",
                        "Medical Microdevices",
                    )
                ),
            ),
        ),
    ),
    # Up to two areas of emphasis, each 9 credits of the business electives.
    "business-administration-major-bsba": Spec(
        groups=(
            Group("aoe1", "Area of emphasis", False, _AOES),
            Group("aoe2", "Second area of emphasis", False, _AOES),
        )
    ),
    # classics-major-ba-classical-archaeology: one table.
    "classics-major-ba-classical-civilization": Spec(
        fills=(
            Fill(
                r"Five additional courses chosen from the following list",
                r"^(Ancient History|Ancient Philosophy|Comparative Classics)$",
                count=5,
                also=(("CLAR", 200), ("CLAS", 200), ("GREK", 204), ("LATN", 204)),
            ),
        )
    ),
    "classics-major-ba-greek-latin": Spec(
        fills=(
            Fill(r"emphasis on ancient Greek", tables=(3,), count=2),
            Fill(r"emphasis on ancient Roman|emphasis on Roman", tables=(4,), count=2),
        ),
        groups=(
            Group(
                "option",
                "Language",
                True,
                (
                    _whole(r"B\.A\..Greek$", "Greek"),
                    _whole(r"B\.A\..Latin$", "Latin"),
                    _whole(r"Combined Greek and Latin$", "Combined Greek and Latin"),
                ),
            ),
        ),
    ),
    # clinical-laboratory-science-major-bs: the first table is only the prerequisites;
    #   the professional courses are in the second.
    "clinical-laboratory-science-major-bs": Spec(extra_tables=(1,)),
    # A pathway is required ("at least six courses from a single pathway"); its course
    # lists overlap, so it steers the COMM picks rather than adding requirements.
    "communication-studies-major-ba": Spec(
        groups=(
            Group(
                "pathway",
                "Pathway",
                True,
                (
                    _focus("^Communication and Everyday Life$"),
                    _focus(
                        r"^Media Art, Performance, and Critical Practice( Pathway Courses)?$",
                        "Media Art, Performance, and Critical Practice",
                    ),
                    _focus(
                        r"^Media, Technology, and Public Culture( Pathway Courses)?$",
                        "Media, Technology, and Public Culture",
                    ),
                    _focus("^Organization, Communication, and Work$"),
                    _focus("^Rhetoric, Activism, and Advocacy$"),
                ),
            ),
        )
    ),
    "community-global-public-health-major-bsph": Spec(
        fills=(Fill(r"Three additional elective courses", tables=(1,), count=3),)
    ),
    "contemporary-european-studies-major-ba": Spec(
        fills=(
            Fill(
                r"One additional course from Theme 1, Theme 2",
                r"^(Theme I\.|Theme II\.|Elective Courses on Contemporary Europe)",
                count=1,
            ),
        ),
        groups=(
            Group(
                "theme",
                "Theme",
                True,
                (
                    _list(
                        r"^Theme I\.",
                        r"Four courses from one of the two themes",
                        4,
                        name="Theme I: Integration and Enlargement",
                        fills=(
                            Fill(
                                r"One course chosen from the other theme", r"^Theme II\.", count=1
                            ),
                        ),
                    ),
                    _list(
                        r"^Theme II\.",
                        r"Four courses from one of the two themes",
                        4,
                        name="Theme II: Histories and Cultures",
                        fills=(
                            Fill(r"One course chosen from the other theme", r"^Theme I\.", count=1),
                        ),
                    ),
                ),
            ),
        ),
    ),
    "computer-science-major-ba": Spec(groups=(_CS_PATHWAYS,)),
    "computer-science-major-bs": Spec(groups=(_CS_PATHWAYS,)),
    "data-science-major-ba": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                tuple(
                    _req(f"^{name}$", r"Four additional courses from a concentration")
                    for name in (
                        "Data Journalism",
                        "Economic Analysis",
                        "Quantitative Language Science",
                        "Urban Data Analytics",
                        "Sociology",
                        "Data and Society",
                        "Geographic Information Science",
                    )
                ),
            ),
        )
    ),
    # "Choose four upper-division electives (see list below) OR a four-course concentration."
    "data-science-major-bs": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    _list(
                        "^Upper-Division Electives$",
                        r"four upper-division electives",
                        4,
                        name="No concentration (four upper-division electives)",
                    ),
                    *(
                        _req(f"^{name}$", r"four upper-division electives")
                        for name in (
                            "Economic Analysis Concentration",
                            "Data Science in Politics Concentration",
                            "Urban Analytics Concentration",
                            "Sports Analytics Concentration",
                            "Quantitative Language Science Concentration",
                            "Operations Research Concentration",
                            "Mathematical Foundations Concentration",
                            "Decision Analytics Concentration",
                            "Statistical Learning and Data Analysis Concentration",
                            "Advanced Artificial Intelligence and Machine Learning Concentration",
                            "Health Informatics Concentration",
                            "Computational Sociology and Data Science",
                        )
                    ),
                ),
            ),
        )
    ),
    # dental-hygiene-major-bs, doctor-of-dental-surgery-dds, pharmd: professional
    #   programs with fixed curricula.
    # dramatic-art-major-ba: one table.
    "earth-marine-sciences-major-bs": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    _whole("^Geoscience Concentration$"),
                    _whole("^Marine Biology and Ecology Concentration$"),
                ),
            ),
        )
    ),
    # Only the Special Education pathway is open ("English as a Second Language: this
    # pathway will be available in a future year").
    "elementary-education-major-baed": Spec(
        groups=(
            Group(
                "pathway",
                "Dual licensure pathway",
                True,
                (
                    _list(
                        r"^Special Education",
                        r"dual licensure pathways",
                        3,
                        name="Special Education - General Curriculum (K-12)",
                    ),
                ),
            ),
        )
    ),
    "english-comparative-major-ba": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    *(
                        _req(f"^Concentration in {name}$", r"Concentration \(seven courses\)")
                        for name in (
                            "British and American Literature",
                            "Science, Medicine, and Literature",
                            "Social Justice and Literature",
                            "Writing, Editing, and Digital Publishing",
                            "Creative Writing",
                            "Comparative and World Literatures",
                        )
                    ),
                    # Film Studies has its own core, so it replaces the whole major.
                    _whole("^Concentration in Film Studies$"),
                ),
            ),
        )
    ),
    "environmental-health-sciences-major-bsph": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                tuple(
                    _req(f"^{name} Concentration$")
                    for name in (
                        "General",
                        "Environmental Chemistry",
                        "Environmental Health Biology",
                        "Environmental Physics",
                    )
                ),
            ),
        )
    ),
    "environmental-science-bs": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    *(
                        _list(f"^{name} Concentration$", r"Five courses chosen from one of", 5)
                        for name in (
                            "Ecology and Natural Resources",
                            "Environment and Health",
                            "Water and Climate",
                        )
                    ),
                    _whole(
                        r"Quantitative Energy Systems Track$", "Quantitative Energy Systems Track"
                    ),
                ),
            ),
        )
    ),
    "environmental-studies-major-ba": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    *(
                        _list(f"^{name} Concentration$", r"Five courses chosen from one of", 5)
                        for name in (
                            "Agriculture and Health",
                            "Ecology and Society",
                            "Environmental Behavior and Decision Making",
                            "Population, Environment, and Development",
                        )
                    ),
                    _whole(r"Sustainability Track$", "Sustainability Track"),
                ),
            ),
        )
    ),
    "exercise-sport-science-major-bs": Spec(fills=(_ALLIED,)),
    # Suggested pathways. "International Development and Globalization" has no heading of
    # its own: it's the second table under "Climatology Pathway".
    "geography-major-ba": Spec(
        groups=(
            Group(
                "pathway",
                "Pathway",
                False,
                (
                    _focus(
                        "^Urban Development and Planning Pathway$", "Urban Development and Planning"
                    ),
                    _focus("^Diversity and Justice Pathway$", "Diversity and Justice"),
                    _focus("^$", "Climatology", tables=(3,)),
                    _focus("^$", "International Development and Globalization", tables=(4,)),
                    _focus("^GIScience$"),
                    _focus("^Geography of Health and Disease$"),
                    _focus("^Political Ecology$"),
                    _focus("^Culture, Society, and Space$"),
                ),
            ),
        )
    ),
    "geological-sciences-major-ba-earth-science-concentration": Spec(
        fills=(
            Fill(
                r"allied science electives not otherwise required",
                r"^Geology and/or Allied",
                count=3,
            ),
        )
    ),
    "geospatial-data-science-major-bs": Spec(
        fills=(Fill(r"Select three elective courses from the list below", r"^Electives$", count=3),)
    ),
    # germanic-slavic-...-central-european-studies-concentration: "Approved Electives"
    #   aren't referenced by a main-table line. ...-german-literature-culture-: rules in
    #   prose. ...-russian-language-culture-: the second table is honors courses.
    "global-studies-major-ba": Spec(
        groups=(
            Group(
                "theme",
                "Thematic area",
                True,
                tuple(
                    _list(f"^{name}$", r"Four courses from one of the following thematic areas", 4)
                    for name in (
                        "International Politics, Nation-States, Social Movements",
                        "Global Economics, Trade, Development",
                        "Global Health and Environment",
                        "Global Justice and Liberation",
                        "Transnational Cultures, Identities, Arts",
                    )
                ),
            ),
            Group(
                "region",
                "World area",
                True,
                tuple(
                    _list(f"^{name}$", r"Three courses from one of the following world areas", 3)
                    for name in (
                        "Africa",
                        "Asia",
                        "Latin America",
                        "Middle East",
                        "Western Europe and the European Union",
                        "Russia and Eastern Europe",
                    )
                ),
            ),
        )
    ),
    # "Each major shall concentrate in one area": four courses in it, four outside it.
    "history-major-ba": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                tuple(
                    _list(
                        f"^{name}$",
                        r"courses in a field of concentration",
                        4,
                        outside=(r"courses outside the field of concentration", "HIST"),
                    )
                    for name in (
                        "Africa, Asia, and Middle East",
                        "Latin America",
                        "Russia, Eurasia, and Eastern Europe",
                        "Europe",
                        "United States",
                        "Ancient and Medieval",
                        "Global History",
                        "Politics, Law, and Economy",
                        "Religion, Culture, and Intellectual Life",
                        "War, Revolution, and Society",
                        "Women.s and Gender History",
                    )
                ),
            ),
        )
    ),
    "human-development-family-studies-baed": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    _req(
                        "^Family Life Education Concentration$",
                        r"Select from the following 3 options",
                    ),
                    _req(
                        "^Child and Family Health Concentration$",
                        r"Select from the following 3 options",
                    ),
                    Option(
                        r"^Electives Course List",
                        "requirements",
                        name="No concentration (electives)",
                        replaces=r"Select from the following 3 options",
                    ),
                ),
            ),
        )
    ),
    "human-org-leadership-ba": Spec(
        fills=(
            Fill(
                r"five elective courses from the list below",
                r"^Approved Elective Courses$",
                count=5,
            ),
        )
    ),
    "information-science-major-bs": Spec(
        fills=(Fill(r"five or more electives", r"^Approved Electives$", count=5),)
    ),
    # interdisciplinary-studies-major-ba: designed with an advisor.
    "latin-american-studies-major-ba": Spec(
        fills=(
            Fill(r"courses numbered under 200", r"^Courses numbered under 200$", count=2),
            Fill(r"courses numbered 200-399", r"^Courses numbered 200-399$", count=3),
            Fill(r"courses numbered 400 and above", r"^Courses numbered 400 and above$", count=3),
        )
    ),
    # Suggestions only ("for students who have an interest in a particular direction").
    "mathematics-major-ba": Spec(
        groups=(
            Group(
                "focus",
                "Suggested focus",
                False,
                (
                    _focus("^Course Suggestions for Pure Mathematics$", "Pure Mathematics"),
                    _focus(
                        "^Course Suggestions for Mathematical Economics$", "Mathematical Economics"
                    ),
                    _focus(
                        "^Course Suggestions for Future High School Teachers$",
                        "Future High School Teachers",
                    ),
                ),
            ),
        )
    ),
    "mathematics-major-bs": Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                (
                    _whole(r"^Mathematics Major, B\.S\.$", "Standard"),
                    _whole(r"Applied Option$", "Applied Option"),
                ),
            ),
            Group(
                "focus",
                "Suggested focus",
                False,
                (
                    _focus("^Course Suggestions for Pure Mathematics$", "Pure Mathematics"),
                    _focus("^Course Suggestions for Mathematical Biology$", "Mathematical Biology"),
                ),
            ),
        )
    ),
    "media-journalism-major-ba": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                (
                    Option(r"B\.A\..Journalism$", "requirements", name="Journalism"),
                    Option(
                        r"Advertising/Public Relations",
                        "requirements",
                        name="Advertising/Public Relations",
                    ),
                ),
            ),
        )
    ),
    "medical-anthropology-major-ba": Spec(
        fills=(
            Fill(
                r"research methods and experience", r"^Research Methods and Experiences$", count=1
            ),
        )
    ),
    "neuroscience-major-bs": Spec(
        fills=(
            Fill(r"Knowledge Electives", r"^Knowledge Electives", count=2),
            Fill(
                r"Mathematics, Methods, Statistics Electives",
                r"^Mathematics, Methods, and Statistics",
                count=2,
            ),
        )
    ),
    # The B.S.N. and accelerated A.B.S.N. take the same courses on different calendars.
    "nursing-major-bsn": Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                (
                    Option(
                        r"^B\.S\.N\. Option Plan of Study",
                        "requirements",
                        name="B.S.N. (five semesters, starting in August)",
                    ),
                    Option(
                        r"^A\.B\.S\. ?N\. Option Plan of Study",
                        "requirements",
                        name="A.B.S.N. (accelerated, four semesters, starting in May)",
                    ),
                ),
            ),
        )
    ),
    "nutrition-major-bsph": Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                (
                    _whole(r"Nutrition, Health, and Society$", "Nutrition, Health, and Society"),
                    _whole(r"Nutrition Science and Research$", "Nutrition Science and Research"),
                ),
            ),
        )
    ),
    "peace-war-defense-major-ba": Spec(
        fills=(
            Fill(
                r"Two additional courses from any concentration",
                r"^(The Culture of Peace and War|International Security and Intelligence|"
                r"The Evolution of Warfare|Race, Gender, and Conflict Legacies|"
                r"PWAD Major Electives)$",
                count=2,
            ),
        ),
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                tuple(
                    _list(f"^{name}$", r"Four courses from one concentration", 4)
                    for name in (
                        "The Culture of Peace and War",
                        "International Security and Intelligence",
                        "The Evolution of Warfare",
                        "Race, Gender, and Conflict Legacies",
                    )
                ),
            ),
        ),
    ),
    "physics-major-ba": Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                tuple(
                    _whole(rf"B\.A\. . {name} Option$", name)
                    for name in (
                        "Standard",
                        "Astronomy",
                        "Computational Physics",
                        "Energy",
                        "Medical and Biological Physics",
                        "Quantitative Finance",
                        "Engineering Physics",
                    )
                ),
            ),
        )
    ),
    "physics-major-bs": Spec(
        groups=(
            Group(
                "option",
                "Option",
                True,
                (
                    _whole(r"Standard Option$", "Standard"),
                    _whole(r"Astrophysics Option$", "Astrophysics"),
                ),
            ),
        )
    ),
    # political-science-major-ba: the subfield lists back requirements already in the
    #   main table; "Data in Politics" is an optional track.
    "political-science-major-ba": Spec(
        groups=(Group("track", "Track", False, (_focus("^Data in Politics$"),)),)
    ),
    "psychology-major-ba": Spec(
        fills=(Fill(r"Allied Science list", r"^Allied Science Electives$", count=1),)
    ),
    "psychology-major-bs": Spec(
        fills=(
            Fill(r"Special Requirement Courses", r"^Special Requirements Courses$", count=1),
            # 13 credits: three 3-credit courses plus one 4-credit course (or a lab pair)
            Fill(r"allied scien", r"^Allied Science Electives$", count=4),
        )
    ),
    "public-policy-major-ba": Spec(
        fills=(
            Fill(
                r"approved public policy electives",
                r"^Public Policy Elective Course List$",
                count=2,
            ),
        )
    ),
    # radiologic-science-major-bs: the first table is only the prerequisites; the
    #   professional courses are in the second.
    "radiologic-science-major-bs": Spec(extra_tables=(1,)),
    # religious-studies-major-ba: area lists aren't required by the main table.
    "religious-studies-major-ba": Spec(
        groups=(
            Group(
                "area",
                "Area of interest",
                False,
                tuple(
                    _focus(f"^{name}$")
                    for name in (
                        "Ancient Mediterranean Religions",
                        "Asian Religions-Islamic Studies",
                        "Medieval and Early Modern/Historical Studies",
                        "Religion and Culture",
                        "Religion in the Americas",
                    )
                ),
            ),
        )
    ),
    "romance-languages-major-ba-french-francophone-studies": Spec(
        fills=(Fill(r"Seven additional courses above 204", r"^Courses That May Count", count=7),)
    ),
    "romance-languages-major-ba-hispanic-literatures-cultures": Spec(
        groups=(
            Group(
                "concentration",
                "Concentration",
                True,
                tuple(
                    _list(f"^{name}$", r"Three courses from one of the following concentrations", 3)
                    for name in (
                        "Hispanic Literatures and Cultures",
                        "Spanish for the Professions",
                        "Translation and Interpreting",
                        "Hispanic Linguistics",
                    )
                ),
            ),
        )
    ),
    # sociology-major-ba: "We recommend the following clusters of courses for students with
    #   specific career goals." (The second Requirements table is honors pairs.)
    "sociology-major-ba": Spec(
        groups=(
            Group(
                "career",
                "Career area",
                False,
                tuple(
                    _focus(f"^{name}$")
                    for name in (
                        "Business and Industry",
                        "International Affairs and Development",
                        "Education",
                        "Law",
                        "Public Policy",
                        "Community Service, Organizing, and Advocacy",
                        "Medicine and Public Health",
                    )
                ),
            ),
        )
    ),
    "statistics-analytics-majors-bs": Spec(
        fills=(
            Fill(
                r"Three additional courses from either Group A or Group B",
                r"^Group (A|B)$",
                count=3,
            ),
        ),
        groups=(
            Group(
                "pathway",
                "Pathway",
                False,
                (
                    _focus("^Actuarial Science$"),
                    _focus("^Decision Analytics$"),
                    _focus("^Machine Learning$"),
                ),
            ),
        ),
    ),
    "studio-art-major-ba": Spec(
        fills=(
            Fill(
                r"Three Tier I studio", r"^Listing of Studio Art", area=r"^Tier I Studio", count=3
            ),
            Fill(
                r"Three Tier II studio", r"^Listing of Studio Art", area=r"^Tier II Studio", count=3
            ),
            Fill(
                r"Two Tier III studio", r"^Listing of Studio Art", area=r"^Tier III Studio", count=2
            ),
        )
    ),
    "studio-art-major-bfa": Spec(
        fills=(
            Fill(r"Tier (I|1) studio", r"^Listing of Studio Art", area=r"^Tier I Studio", count=3),
            Fill(
                r"Four Tier II studio", r"^Listing of Studio Art", area=r"^Tier II Studio", count=4
            ),
            Fill(
                r"Five Tier III studio",
                r"^Listing of Studio Art",
                area=r"^Tier III Studio",
                count=5,
            ),
        )
    ),
    "womens-gender-studies-major-ba": Spec(
        fills=(
            Fill(r"minority/Third World", r"^Minority/Third World", count=1),
            Fill(
                r"Three interdisciplinary perspectives", r"^Interdisciplinary Perspectives", count=3
            ),
        )
    ),
}


# ------------------------------------------------------------------ applying a spec


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


_NOT_A_DESCRIPTION = re.compile(
    r"In addition to the (?:program|core)|Honors version available|FY-Launch|ConnectCarolina|"
    r"Enrollment and GPA restrictions|^Course plan for|Some programs may require|"
    r"For more information|An honors course",
    re.I,
)


def _description(intro: str) -> str:
    """The first sentence or two of the catalog's prose about an option, without the
    footnotes and boilerplate that sit between tables."""
    sentences = [
        s
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", intro)
        if s and not _NOT_A_DESCRIPTION.search(s) and len(s) > 25
    ]
    text = ""
    for sentence in sentences:
        if text and len(text) + len(sentence) > 280:
            break
        text = f"{text} {sentence}".strip()
    return text if len(text) <= 300 else text[:297] + "..."


def _own_intro(intro: str, name: str) -> str:
    """The prose after the option's own title, when the title is plain text rather than a
    heading (Geography's "International Development and Globalization Pathway")."""
    title = re.search(re.escape(name) + r"\s+(?:Pathway|Concentration|Track|Option)\b", intro)
    return intro[title.end() :] if title else intro


@dataclass
class _Page:
    sections: list[PageSection]
    known: set[str]  # course ids in the catalog
    by_subject: dict[str, list[tuple[int, str]]] = field(default_factory=dict)

    def tables(
        self, heading: str, indices: tuple[int, ...] = (), *, main: bool = False
    ) -> list[PageSection]:
        """Tables by position, or by heading; the main table only if ``main``."""
        if indices:
            return [s for s in self.sections if s.index in indices]
        return [
            s
            for s in self.sections
            if (main or s.index > 0) and re.search(heading, s.heading, re.I)
        ]

    def courses(self, fill: Fill) -> list[str]:
        codes: list[str] = []
        for section in self.tables(fill.heading, fill.tables):
            codes.extend(c for c in table_courses(section.table, fill.area) if c not in codes)
        for subject, level in fill.also:
            codes.extend(
                c for lvl, c in self.by_subject.get(subject, []) if lvl >= level and c not in codes
            )
        return [c for c in codes if c in self.known]


def _count(requirement: dict[str, Any], given: int | None, available: int) -> int:
    count = given or (
        requirement["count"]
        if requirement["kind"] == "choose"
        else max(1, round(float(requirement.get("credits", 3)) / 3))
    )
    return max(1, min(count, available))


def _fill(lists: list[list[dict[str, Any]]], fill: Fill, page: _Page, problems: list[str]) -> None:
    """Point every requirement ``fill`` names (in any of ``lists``) at its course list."""
    courses = page.courses(fill)
    targets = [r for reqs in lists for r in reqs if re.search(fill.requirement, r["name"], re.I)]
    if not targets or not courses:
        problems.append(
            f"fill {fill.requirement!r}: {len(targets)} requirements, {len(courses)} courses"
        )
        return
    for target in targets:
        count = _count(target, fill.count, len(courses))
        rid, name = target["id"], target["name"]
        target.clear()
        target.update(
            {"id": rid, "name": name, "kind": "choose", "count": count, "courses": courses}
        )


def apply_spec(
    raw: dict[str, Any],
    sections: list[PageSection],
    spec: Spec,
    known: set[str],
) -> list[str]:
    """Add ``spec``'s lists and concentration groups to a parsed program, in place.

    ``raw["requirements"]`` must be the main table's requirements. Returns problems
    (a pattern that matched nothing), so a catalog change shows up at import time.
    """
    problems: list[str] = []
    page = _Page(sections, known)
    for course_id in sorted(known):
        subject, number = course_id.split()
        digits = re.match(r"\d+", number)
        if digits:
            page.by_subject.setdefault(subject, []).append((int(digits.group()), course_id))

    base: list[dict[str, Any]] = raw["requirements"]
    for index in spec.extra_tables:
        extra = [s for s in sections if s.index == index]
        if extra:
            base.extend(
                parse_table(extra[0].table, extra[0].heading or "Requirements", f"t{index}-")
            )

    groups: list[dict[str, Any]] = []
    for group in spec.groups:
        options = []
        for option in group.options:
            built = _build_option(raw, group, option, page, problems)
            if built is not None:
                options.append(built)
        if options:
            groups.append(
                {
                    "id": group.id,
                    "label": group.label,
                    "required": group.required,
                    "options": options,
                }
            )
    # Page-wide lists apply to the base and to whole options alike ("two culture courses
    # (chosen from list below)" appears in both Chinese tracks).
    every = [base, *(o["requirements"] for g in groups for o in g["options"])]
    for fill in spec.fills:
        _fill(every, fill, page, problems)
    if groups:
        raw["concentrations"] = groups
    return problems


def _build_option(
    raw: dict[str, Any], group: Group, option: Option, page: _Page, problems: list[str]
) -> dict[str, Any] | None:
    base: list[dict[str, Any]] = raw["requirements"]
    found = page.tables(option.heading, option.tables, main=True)
    if not found:
        problems.append(f"{group.id}: no table for {option.heading!r}")
        return None
    name = option.name or found[0].heading
    option_id = _slug(name)
    prefix = f"{group.id}-{option_id}-"
    replaced = [r for r in base if option.replaces and re.search(option.replaces, r["name"], re.I)]
    if option.replaces and not replaced:
        problems.append(f"{group.id}/{option_id}: nothing matches {option.replaces!r}")
    focus: list[str] = []
    for section in found:
        focus.extend(c for c in table_courses(section.table) if c in page.known and c not in focus)

    requirements: list[dict[str, Any]] = []
    if option.kind in ("requirements", "whole"):
        for n, section in enumerate(found):
            requirements += parse_table(section.table, section.heading or name, f"{prefix}{n}")
        if option.kind == "whole":
            replaced = list(base)
    elif option.kind == "list":
        if not focus:
            problems.append(f"{group.id}/{option_id}: empty list")
            return None
        for n, target in enumerate(replaced or [{"name": name, "kind": "choose", "count": 1}]):
            requirements.append(
                {
                    "id": f"{prefix}r{n + 1}",
                    "name": f"{name}: {target['name'].split(': ', 1)[-1]}"[:160],
                    "kind": "choose",
                    "count": _count(target, option.count, len(focus)),
                    "courses": focus,
                }
            )
    if option.outside:
        pattern, subject = option.outside
        for target in [r for r in base if re.search(pattern, r["name"], re.I)]:
            replaced.append(target)
            requirements.append(
                {
                    "id": f"{prefix}outside",
                    "name": target["name"],
                    "kind": "choose",
                    "count": _count(target, None, 99),
                    "match": {"subject": subject, "exclude": focus},
                }
            )
    for fill in option.fills:
        targets = [r for r in base if re.search(fill.requirement, r["name"], re.I)]
        copies = [{**t, "id": f"{prefix}{t['id']}"} for t in targets]
        _fill([copies], fill, page, problems)
        replaced += targets
        requirements += copies
    return {
        "id": option_id,
        "name": name,
        "description": _description(_own_intro(found[0].intro, name)),
        "requirements": requirements,
        "replaces": sorted({r["id"] for r in replaced}),
        "focus": focus,
    }
