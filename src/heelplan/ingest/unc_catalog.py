"""Turn pages from the public UNC catalog (catalog.unc.edu) into HeelPlan's JSON data.

Pure functions from HTML text to plain dicts in the same shape as ``data/*.json``.
No network access here: ``scripts/fetch_unc_catalog.py`` downloads the pages and
``scripts/import_unc_catalog.py`` calls these functions and writes the files.

The catalog is written for people, not programs, so parsing is heuristic:

- **Courses** (``/courses/<subject>/``): code, title, credits, IDEAs gen-ed codes, and
  prerequisites. Prerequisite sentences such as "MATH 231 or 241; COMP 210 and 211; a
  grade of C or better is required in COMP 210" become AND/OR trees: ``;`` separates
  AND-clauses, and a clause containing "or" is an OR of its courses.
- **Programs** (``/undergraduate/programs-study/<slug>/``): the first requirements
  table. A course row is required; "or" rows under it make a choose-one; a comment
  ending in ":" starts a "choose N of the following" block; "N SUBJ courses numbered
  NNN or higher" becomes a level rule; anything else is kept as catalog text the
  student confirms with an advisor.

Everything imported is marked ``draft`` with a note saying so.
"""

from __future__ import annotations

import html
import itertools
import re
from dataclasses import dataclass, field
from typing import Any

CODE = r"[A-Z]{2,5} \d{1,3}[A-Z]?"
_CODE_RE = re.compile(rf"\b({CODE})\b")
_ANCHOR_RE = re.compile(r'<a [^>]*title="([^"]+)"[^>]*>.*?</a>', re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a": 1, "an": 1,
}  # fmt: skip
_GRADE_PHRASE = re.compile(r"(?:an?\s+)?(?:grade of\s+)?\b([A-D][+-]?) or better(?:\s+in)?", re.I)
_GRADES = ("A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D")


def clean(fragment: str) -> str:
    """HTML fragment -> plain text, with course links replaced by their full code."""
    text = _ANCHOR_RE.sub(lambda m: f" {m.group(1)} ", fragment)
    text = html.unescape(_TAG_RE.sub(" ", text)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _first_int(text: str) -> int | None:
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def _first_number(text: str) -> float | None:
    """First number in ``text``, keeping halves: "1.5 Credits." -> 1.5, "3 Credits." -> 3."""
    match = re.search(r"\d+(?:\.\d+)?", text)
    if match is None:
        return None
    value = float(match.group())
    return int(value) if value.is_integer() else value


# ------------------------------------------------------------------------------ courses


# IDEAs in Action codes: FC-* focus capacities, FY-* first-year foundations, HI-* high-impact
# experiences, plus a few one-word codes (research, communication, language, fitness, ...).
_GEN_ED_CODE = re.compile(
    r"\b(?:F[CY]-[A-Z]+|HI-[A-Z]+|RESEARCH|COMMBEYOND|GLBL-LANG|INTERDISCI|LIFE-FIT|FAD)\b"
)


def parse_course_page(page: str) -> list[dict[str, Any]]:
    """Every course on one subject page (e.g. /courses/comp/)."""
    courses = []
    for block in re.split(r'<div class="courseblock">', page)[1:]:
        course = _parse_course_block(block)
        if course is not None:
            courses.append(course)
    return courses


def _field(block: str, name: str) -> str:
    match = re.search(rf'<span class="text detail-{name}[^"]*">(.*?)</span>\s*</div>', block, re.S)
    return clean(match.group(1)) if match else ""


def _parse_course_block(block: str) -> dict[str, Any] | None:
    code = re.search(r"detail-code[^>]*><strong>(.*?)</strong>", block, re.S)
    title = re.search(r"detail-title[^>]*><strong>(.*?)</strong>", block, re.S)
    hours = re.search(r"detail-hours[^>]*><strong>(.*?)</strong>", block, re.S)
    if not (code and title and hours):
        return None
    match = re.fullmatch(rf"({CODE})\.?", clean(code.group(1)))
    credits = _first_number(clean(hours.group(1)))
    if match is None or credits is None or credits > 12:
        return None
    subject, number = match.group(1).split(" ")
    description = re.search(r'<p class="courseblockextra">(.*?)</p>', block, re.S)
    gen_ed_text = _field(block, "idea_action").removeprefix("IDEAs in Action Gen Ed:")
    # "FY-LAUNCH (only designated sections)": not every section counts, so don't tag the course.
    gen_ed_text = re.sub(r"\S+\s*\(only designated sections\)", "", gen_ed_text)
    gen_eds = sorted(set(_GEN_ED_CODE.findall(gen_ed_text)))
    course: dict[str, Any] = {
        "subject": subject,
        "number": number,
        "title": clean(title.group(1)).rstrip("."),
        "credits": credits,
        "description": clean(description.group(1)) if description else "",
        "gen_eds": gen_eds,
    }
    requisites = _field(block, "requisites")
    prereqs, coreqs = parse_requisites(requisites)
    if prereqs is not None:
        course["prerequisites"] = prereqs
    if coreqs:
        course["corequisites"] = coreqs
    if (concurrent := parse_concurrent(requisites)) is not None:
        course["concurrent"] = concurrent
    return course


def parse_requisites(text: str) -> tuple[dict[str, Any] | str | None, list[str]]:
    """'Prerequisites, MATH 231 or 241; COMP 210. Corequisite, PHYS 118L.' -> (tree, coreqs).

    Bare numbers ("or 241") inherit the subject of the course before them. Clauses
    about permission, class standing, or "pre- or corequisites" are skipped: they
    can't be checked from a transcript.
    """
    text = _normalize(text)
    pre = re.search(
        r"\bPrerequisites?,(.*?)(?=\b(?:[Cc]orequisites?|Pre- or corequisites?)\b|$)", text
    )
    # "...; corequisite, NURS 410" (lowercase) too, but not the end of "Pre- or corequisite"
    co = re.search(
        r"(?<!or )\b[Cc]orequisites?,(.*?)(?=\b(?:Prerequisites?|Pre- or corequisites?)\b|$)",
        text,
    )
    coreqs = sorted(set(_CODE_RE.findall(co.group(1)))) if co else []
    if pre is None:
        return None, coreqs
    return _requirement_tree(pre.group(1)), coreqs


def parse_concurrent(text: str) -> dict[str, Any] | str | None:
    """'Pre- or corequisite, CHEM 101.' -> the courses to finish before *or alongside*
    this one (same semester is fine), as a tree like ``parse_requisites`` builds."""
    found = re.search(
        r"\bPre- or corequisites?,(.*?)(?=\b(?:Prerequisites?|(?<!or )[Cc]orequisites?)\b|$)",
        _normalize(text),
    )
    return None if found is None else _requirement_tree(found.group(1))


def _normalize(text: str) -> str:
    text = clean(text).removeprefix("Requisites:").strip()
    # ", or 348" and ", and 348" (two separators) as well as ", 348" and "or 348"
    return re.sub(
        rf"({CODE})((?:\s*(?:,\s*(?:or|and)\b|,|or|and)\s*\d{{1,3}}[A-Z]?\b)+)", _expand_bare, text
    )


def _requirement_tree(section: str) -> dict[str, Any] | str | None:
    """The clauses of one section ("Prerequisites, A or B; C") as an all/any tree."""
    minimums: dict[str, str] = {}
    default_grade: str | None = None
    clauses: list[dict[str, Any] | str] = []
    advisory = False
    for whole_clause in section.split(";"):
        if advisory and _EXAMPLES.match(whole_clause):
            continue  # "...is recommended, but not required; examples include: SOCI 251"
        raw_clause = _without_advice(whole_clause)
        if not raw_clause.strip():
            advisory = whole_clause.strip() != ""
            continue
        advisory = False
        grade = _GRADE_PHRASE.search(raw_clause)
        clause = _GRADE_PHRASE.sub(" ", raw_clause)  # so "C or better" isn't read as an OR
        codes = list(dict.fromkeys(_CODE_RE.findall(clause)))
        if grade and grade.group(1) in _GRADES:
            if codes:
                minimums.update(dict.fromkeys(codes, grade.group(1)))
            else:
                default_grade = grade.group(1)  # "a grade of C or better is required"
        if not codes or re.search(
            r"permission|standing|admission|majors? only|consent", clause, re.I
        ):
            continue
        is_alternative = re.match(r"\s*or\b", clause) is not None
        clause = re.sub(r"^\s*or\b", " ", clause)
        if (several := _AT_LEAST.search(clause)) is not None:
            # "COMP 301 and 311; as well as at least two chosen from COMP 421, 423, ..."
            head, tail = clause[: several.start()], clause[several.end() :]
            listed = list(dict.fromkeys(_CODE_RE.findall(tail)))
            count = _NUMBERS[several.group(1).lower()]
            node = _n_of(listed, count)
            head_codes = list(dict.fromkeys(_CODE_RE.findall(head)))
            if head_codes:
                node = {"all": [_clause_tree(head, head_codes), node]}
        else:
            node = _clause_tree(clause, codes)
        if is_alternative and clauses:
            previous = clauses.pop()  # "A and B; or C": an alternative to the clause before
            node = {"any": [previous, node]}
        clauses.append(node)

    def with_grade(node: dict[str, Any] | str) -> dict[str, Any] | str:
        if isinstance(node, str):
            minimum = minimums.get(node, default_grade)
            return {"course": node, "min_grade": minimum} if minimum else node
        ((key, children),) = node.items()
        return {key: [with_grade(c) for c in children]}

    tree = [with_grade(c) for c in clauses]
    if not tree:
        return None
    return tree[0] if len(tree) == 1 else {"all": tree}


_ADVISORY = re.compile(r"\b(?:recommended|not required|suggested|encouraged)\b", re.I)
_EXAMPLES = re.compile(r"\s*(?:examples?|e\.g\.|such as|for example|including)\b", re.I)


def _without_advice(clause: str) -> str:
    """A requisite clause minus what the catalog only recommends:
    "BIOL 103 and BIOL 104, BIOL 260 recommended" -> "BIOL 103 and BIOL 104";
    "recommended BMME 521 or BIOL 220" -> ""; "...helpful, but not required" -> ""."""
    advice = _ADVISORY.search(clause)
    if advice is None:
        return clause
    before, after = clause[: advice.start()].rstrip(), clause[advice.end() :]
    if advice.group().lower() == "recommended" and re.search(r"\d{2,3}[A-Z]?$", before):
        head, comma, _ = before.rpartition(",")  # "..., BIOL 260 recommended"
        return head if comma else ""
    if re.match(r"\s*[A-Z]{2,5}\s+\d", after):  # "...; recommended BMME 521 or ..."
        return before
    return ""  # a whole sentence of advice


_AT_LEAST = re.compile(r"\b(?:at least|any)\s+(two|three|2|3)\b", re.I)
_NUMBERS = {"two": 2, "2": 2, "three": 3, "3": 3}
_MAX_COMBINATIONS = 200


def _n_of(codes: list[str], count: int) -> dict[str, Any] | str:
    """ "At least two of A, B, C" as "any one of the pairs": exact, and the planner's
    cheapest-branch choice then picks the easiest pair. A list too long for that
    becomes "any one of" (it asks for less than the catalog does)."""
    if len(codes) <= count:
        return codes[0] if len(codes) == 1 else {"all": codes}
    groups = list(itertools.combinations(codes, count))
    if len(groups) > _MAX_COMBINATIONS:
        return {"any": codes}
    return {"any": [{"all": list(g)} for g in groups]}


def _clause_tree(clause: str, codes: list[str]) -> dict[str, Any] | str:
    """One ';'-separated clause. "and" binds looser than "or": "A or B and C or D" = (A|B)&(C|D)."""
    has_or = re.search(r"\bor\b", clause) is not None
    has_and = re.search(r"\band\b", clause) is not None
    if has_or and has_and:
        parts = []
        for piece in re.split(r"\band\b", clause):
            piece_codes = list(dict.fromkeys(_CODE_RE.findall(piece)))
            if piece_codes:
                parts.append(_clause_tree(piece, piece_codes))
        return parts[0] if len(parts) == 1 else {"all": parts}
    if len(codes) == 1:
        return codes[0]
    return {"any" if has_or else "all": codes}


def _expand_bare(match: re.Match[str]) -> str:
    subject = match.group(1).split(" ")[0]
    rest = re.sub(r"\b(\d{1,3}[A-Z]?)\b", lambda m: f"{subject} {m.group(1)}", match.group(2))
    return match.group(1) + rest


# ----------------------------------------------------------------------------- programs


@dataclass
class _Row:
    kind: str  # course | or | header | comment | indent | sum
    codes: list[str]
    text: str
    hours: float | None


@dataclass
class _Builder:
    requirements: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    section: str = "Requirements"
    required: list[str] = field(default_factory=list)

    def add(self, req: dict[str, Any]) -> None:
        req["id"] = f"r{len(self.requirements) + 1}"
        self.requirements.append(req)

    def flush_required(self) -> None:
        if self.required:
            courses = list(dict.fromkeys(self.required))
            self.add({"name": self.section, "kind": "all", "courses": courses})
            self.required = []


def parse_program_page(page: str, slug: str) -> dict[str, Any] | None:
    """One program page -> a program dict, or None if it has no requirements table."""
    title = re.search(r"<title>(.*?)&lt;", page) or re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    container = page.find('id="requirementstextcontainer"')
    table = re.search(
        r'<table class="sc_courselist".*?</table>', page[container:] if container >= 0 else "", re.S
    )
    if title is None or table is None:
        return None
    name = clean(title.group(1))
    year = re.search(r"(20\d\d-20\d\d)", page)
    builder = _Builder()
    _build_requirements(_rows(table.group(0)), builder)
    if not builder.requirements:
        return None
    lowered = name.lower()
    kind = "minor" if "minor" in lowered and "major" not in lowered else "major"
    degree = re.search(r",\s*([A-Z][A-Za-z.]+)", name)
    return {
        "id": slug.upper(),
        "name": name,
        "kind": kind,
        "degree": degree.group(1).replace(".", "") if degree else None,
        "catalog_year": year.group(1) if year else "",
        "status": "draft",
        "source_url": f"https://catalog.unc.edu/undergraduate/programs-study/{slug}/",
        "notes": [
            "Imported automatically from the UNC catalog and not verified. Confirm every "
            "requirement with the catalog and your advisor.",
            *builder.notes,
        ],
        "requirements": builder.requirements,
    }


@dataclass(frozen=True)
class PageSection:
    """One course table in a program page's requirements tab."""

    index: int  # position on the page; 0 is the main requirements table
    heading: str  # the nearest heading above it ("Data Journalism", "Track A", ...)
    table: str  # the table's HTML
    intro: str  # the catalog's prose between that heading and the table


def page_sections(page: str) -> list[PageSection]:
    """Every course table in the requirements tab, with its heading and intro text.

    Pages put concentrations, tracks and "see list below" course lists in tables after
    the main one; ``parse_program_page`` reads only the main table.
    """
    container = page.find('id="requirementstextcontainer"')
    if container < 0:
        return []
    body = page[container:]
    end = re.search(r'<div id="[a-z]+textcontainer"', body[40:])
    body = body[: end.start() + 40] if end else body
    sections: list[PageSection] = []
    heading, intro_from = "", 0
    for m in re.finditer(
        r'<h([2-5])[^>]*>(.*?)</h\1>|<table class="sc_courselist".*?</table>', body, re.S
    ):
        if m.group(1):
            heading, intro_from = clean(m.group(2)), m.end()
            continue
        prose = re.sub(
            r'<dl class="sc_footnotes".*?</dl>', " ", body[intro_from : m.start()], flags=re.S
        )
        sections.append(PageSection(len(sections), heading, m.group(0), clean(prose)))
        intro_from = m.end()
    return sections


def parse_table(table: str, section: str, prefix: str = "") -> list[dict[str, Any]]:
    """The requirements in one course table, with ids ``<prefix>r1``, ``<prefix>r2``, ..."""
    builder = _Builder(section=section)
    _build_requirements(_rows(table), builder)
    for requirement in builder.requirements:
        requirement["id"] = prefix + requirement["id"]
    return builder.requirements


def table_courses(table: str, area: str | None = None) -> list[str]:
    """Every course code listed in a table, in order; with ``area`` (a regex), only those
    under a matching area header ("Tier II Studio Art Courses")."""
    codes: list[str] = []
    inside = area is None
    for row in _rows(table):
        if row.kind == "header" and area is not None:
            inside = re.search(area, row.text, re.I) is not None
        elif inside and row.kind in ("course", "or", "indent"):
            codes.extend(c for c in row.codes if c not in codes)
    return codes


def _rows(table: str) -> list[_Row]:
    rows = []
    for attrs, body in re.findall(r"<tr([^>]*)>(.*?)</tr>", table, re.S):
        cls = re.search(r'class="([^"]*)"', attrs)
        classes = cls.group(1).split() if cls else []
        if "hidden" in classes or "<th" in body:
            continue  # the screen-reader-only "Code Title Hours" header
        hours_cell = re.search(r'<td class="hourscol">(.*?)</td>', body, re.S)
        hours = _first_number(clean(hours_cell.group(1))) if hours_cell else None
        without_notes = re.sub(
            r"<sup>.*?</sup>|<td class=\"hourscol\">.*?</td>", " ", body, flags=re.S
        )
        text = clean(without_notes)
        codes = list(dict.fromkeys(_CODE_RE.findall(text)))
        if "listsum" in classes:
            kind = "sum"
        elif "areaheader" in classes:
            kind = "header"
        elif "orclass" in classes:
            kind = "or"
        elif 'class="codecol' in body:
            kind = "course"  # may hold a pair like "CHEM 101 & 101L" in an indented span
        elif "blockindent" in body or "commentindent" in body:
            kind = "indent"
        else:
            kind = "comment"
        rows.append(_Row(kind, codes, text, hours))
    return rows


_COUNT = r"(?i:(?P<n>one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2}))"
_RULE_HEAD = re.compile(
    rf"^{_COUNT}\b(?:\s*\(\d+\))?(?:\s+[\w/-]+){{0,4}}?\s+(?P<subj>[A-Z]{{2,5}})\b"
    r"(?:\s+(?:and/or|or)\s+[A-Z]{2,5})?(?:\s+[\w-]+){0,2}?\s+courses?\b"
)
_LEVEL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?:between|from)\s+(?:[A-Z]{2,5}\s+)?(\d{3})\s+(?:and|to)\s+(?:[A-Z]{2,5}\s+)?(\d{3})"
        ),
        "range",
    ),
    (re.compile(r"(\d{3})[- ]level or (?:above|higher)|at or above the (\d{3})[- ]level"), "min"),
    (
        re.compile(r"numbered (\d{3}) or (?:above|higher)|(\d{3}) or (?:above|higher)|(\d{3})\+"),
        "min",
    ),
    (re.compile(r"numbered above (\d{3})|above (\d{3})"), "above"),
    (re.compile(r"at the (\d)00[- ]level"), "hundreds"),
]


def parse_rule(text: str) -> dict[str, Any] | None:
    """'Four additional PORT courses numbered between 300 and 699' -> a subject/level rule.

    Returns ``{"count", "subject", "min_level"?, "max_level"?, "exclude"?}`` or None.
    Only fires when the sentence starts with a count and names an uppercase subject code.
    """
    head = _RULE_HEAD.search(text)
    if head is None:
        return None
    n = head.group("n").lower()
    count = _WORDS.get(n) or (int(n) if n.isdigit() else 0)
    if not 1 <= count <= 12:
        return None
    rule: dict[str, Any] = {"count": count, "subject": head.group("subj")}
    for pattern, kind in _LEVEL_PATTERNS:
        match = pattern.search(text)
        if match is None:
            continue
        if re.search(r"at least", text[: match.start()], re.I):
            break  # "at least two of which are 400+": the level doesn't apply to all of them
        numbers = [int(g) for g in match.groups() if g]
        if kind == "range":
            rule["min_level"], rule["max_level"] = numbers[0], numbers[1]
        elif kind == "min":
            rule["min_level"] = numbers[0]
        elif kind == "above":
            rule["min_level"] = numbers[0] + 1
        else:
            rule["min_level"], rule["max_level"] = numbers[0] * 100, numbers[0] * 100 + 99
        break
    excluding = re.search(r"exclud|not include|except", text, re.I)
    if excluding:
        rule["exclude"] = list(dict.fromkeys(_CODE_RE.findall(text[excluding.start() :])))
    return rule


def _build_requirements(rows: list[_Row], b: _Builder) -> None:
    i = 0
    while i < len(rows):
        row = rows[i]
        if row.kind == "header":
            b.flush_required()
            b.section = row.text or b.section
        elif row.kind == "course" and row.codes:
            group = list(row.codes)
            had_or = False
            while i + 1 < len(rows) and rows[i + 1].kind == "or":
                i += 1
                had_or = True
                group.extend(c for c in rows[i].codes if c not in group)
            if not had_or:  # e.g. "BIOL 101 & 101L": every course on the row is required
                b.required.extend(group)
            else:
                b.flush_required()
                b.add(
                    {
                        "name": f"{b.section}: one of {', '.join(group)}",
                        "kind": "choose",
                        "count": 1,
                        "courses": group,
                    }
                )
        elif row.kind in ("comment", "indent") and row.text:
            i = _comment(rows, i, b)
        i += 1
    b.flush_required()


_LIST_LEVEL_RULE = re.compile(
    r"\b([A-Z]{3,4}) courses (?:numbered )?(\d{3})"
    r"(?:\s*(?:-|–|to|through)\s*(\d{3})|\s+or (?:higher|greater|above))?"
)


def _count_from(text: str, hours: float | None) -> int:
    first = text.split()[0].lower() if text.split() else ""
    if first in _WORDS:
        return _WORDS[first]
    if first.isdigit() and int(first) <= 10:
        return int(first)
    words = re.search(r"\b(one|two|three|four|five|six|seven|eight)\b", text, re.I)
    if words:
        return _WORDS[words.group(1).lower()]
    return max(1, int((hours or 3) // 3))


def _is_area_label(row: _Row) -> bool:
    """An area header, or a bare label row ("Statistics") that works as one."""
    if row.kind == "header":
        return True
    return row.kind == "comment" and not row.codes and row.hours is None and len(row.text) <= 60


def _choose_from_areas(rows: list[_Row], i: int, b: _Builder) -> int | None:
    """ "One course from each of the Pillars of Sustainability (4 courses total):" followed
    by area headers ("Equity", "Economics", ...), each listing options: one requirement
    over every area's courses. (Read separately, each area looked like a list of required
    courses.) Stops at an area of required courses, which carry their own hours. Returns
    the last row consumed, or None if fewer than two option areas follow."""
    row = rows[i]
    options: list[str] = []
    areas = 0
    j = i + 1
    while j < len(rows) and _is_area_label(rows[j]):
        k = j + 1
        area: list[str] = []
        while k < len(rows) and rows[k].kind in ("course", "or", "indent"):
            if rows[k].kind == "course" and rows[k].hours is not None:
                break  # required courses: this area isn't a list of options
            area.extend(c for c in rows[k].codes if c not in area)
            k += 1
        if not area or (k < len(rows) and rows[k].kind == "course"):
            break
        options.extend(c for c in area if c not in options)
        areas += 1
        j = k
    count = int(row.hours // 3) if row.hours else _count_from(row.text, None)
    # A real choice offers plenty of courses. "Nine PHIL courses, which must include one
    # from each area below" (12 listed) isn't one: the nine are any PHIL courses.
    distribution = re.search(r"must include", row.text, re.I)  # "...one from each area"
    if areas < 2 or distribution or count * 2 > len(options):
        return None
    b.flush_required()
    b.add(
        {
            "name": f"{b.section}: {row.text.rstrip(':')}"[:160],
            "kind": "choose",
            "count": max(1, min(count, len(options))),
            "courses": options,
        }
    )
    return j - 1


def _comment(rows: list[_Row], i: int, b: _Builder) -> int:
    """Handle a comment row starting at ``rows[i]``; return the last row index consumed."""
    row = rows[i]
    text = row.text
    # "Pre-1800 course (select one)" with hours, then course rows without hours: a list
    # to choose from. (Required courses carry their own hours.)
    options_follow = (
        row.hours is not None
        and i + 1 < len(rows)
        and rows[i + 1].kind == "course"
        and rows[i + 1].hours is None
    )
    worded_as_list = text.rstrip().endswith(":") or re.search(
        r"chosen from|(?:from|of) the following|from:|from the list below|selected from"
        r"|listed below",
        text,
    )
    if worded_as_list and i + 1 < len(rows) and _is_area_label(rows[i + 1]):
        last = _choose_from_areas(rows, i, b)
        if last is not None:
            return last
    if options_follow or worded_as_list:
        options: list[str] = []
        excluded: list[str] = []
        level_rule: dict[str, Any] = {}
        j = i + 1
        while j < len(rows) and rows[j].kind in ("course", "or", "indent"):
            if not worded_as_list and rows[j].kind == "course" and rows[j].hours is not None:
                break  # a required course after the list, not one of its options
            # A rule row inside the list: "COMP courses numbered 420 - 599 (excluding COMP 496)".
            # Its courses after "exclud..." are exceptions, not options.
            cut = rows[j].text.lower().find("exclud")
            for code in rows[j].codes:
                target = excluded if cut >= 0 and code in rows[j].text[cut:] else options
                if code not in target:
                    target.append(code)
            if not level_rule and (m := _LIST_LEVEL_RULE.search(rows[j].text)):
                level_rule = {"subject": m.group(1), "min_level": int(m.group(2))}
                if m.group(3):
                    level_rule["max_level"] = int(m.group(3))
            j += 1
        options.extend(c for c in row.codes if c not in options and c not in excluded)
        if options or level_rule:
            b.flush_required()
            count = _count_from(text, row.hours)
            requirement: dict[str, Any] = {
                "name": f"{b.section}: {text.rstrip(':')}"[:160],
                "kind": "choose",
                "count": count if level_rule else min(count, len(options)),
                "courses": options,
            }
            if level_rule or excluded:
                requirement["match"] = {**level_rule, **({"exclude": excluded} if excluded else {})}
            b.add(requirement)
            return j - 1
    rule = parse_rule(text)
    if rule:
        count = rule.pop("count")
        b.flush_required()
        b.add(
            {"name": f"{b.section}: {text}"[:160], "kind": "choose", "count": count, "match": rule}
        )
        return i
    if row.hours:
        b.flush_required()
        b.add(
            {
                "name": f"{b.section}: {text}"[:160],
                "kind": "credits",
                "credits": row.hours,
                "match": {"text": text[:200]},
            }
        )
    elif row.kind == "comment":
        b.notes.append(text)
    return i


# ------------------------------------------------------------ free-text credit rules

_TO_REACH_TOTAL = re.compile(
    r"\b(?:accumulate|reach|bring (?:the )?total|satisfy)\b.*\b\d{3}\b", re.I
)
_OUTSIDE = re.compile(
    r"\boutside (?:of )?(?:the )?(?:Kenan|major|department)|\bfrom other fields of study", re.I
)
_SUBJECT_WORDS = {"business": "BUSI"}  # "19.5 credit hours of business electives"
_NUM = r"(?:[A-Z]{3,4} )?(\d{3})"
_LEVEL_RULES: tuple[tuple[re.Pattern[str], int], ...] = (
    # (pattern, how much to add to the first number to get the minimum level)
    (re.compile(rf"\bbetween {_NUM} and {_NUM}", re.I), 0),
    (re.compile(rf"\bfrom {_NUM} to {_NUM}", re.I), 0),
    (re.compile(rf"{_NUM}\s*(?:[-–]|through|to)\s*{_NUM}", re.I), 0),
    (re.compile(rf"\b(?:beyond|above|higher than) {_NUM}", re.I), 1),
    (re.compile(rf"{_NUM},? (?:and|or) (?:higher|above)", re.I), 0),
    (re.compile(r"\bat the (\d{3}) level or (?:higher|above)", re.I), 0),
)
# Wording that points at a list or chart on the page, or mixes in other subjects:
# the text alone can't say which courses count, so it stays a placeholder.
_NEEDS_LIST = re.compile(
    r"\b(?:below|above list|list|chart|and/or|allied|theme|concentration|categor\w*|"
    r"options|pathway|including two|with at least)\b",
    re.I,
)
_EXCEPT = re.compile(r"\b(?:except|exclud\w*|not including)\b(?P<rest>.*)", re.I | re.S)


def _levels(text: str) -> dict[str, int]:
    for pattern, bump in _LEVEL_RULES:
        if m := pattern.search(text):
            levels = {"min_level": int(m.group(1)) + bump}
            if m.lastindex and m.lastindex >= 2:
                levels["max_level"] = int(m.group(2))
            return levels
    return {}


def refine_text_requirement(
    requirement: dict[str, Any], home_subject: str | None, subjects: set[str]
) -> dict[str, Any] | None:
    """Turn a "credits" requirement kept as catalog wording into a rule HeelPlan can check.

    Returns the requirement (changed or not), or ``None`` to drop it:

    - "...enough free electives to accumulate 120 academic hours": dropped, because the
      planner already fills every plan to 120 credits (and gen eds are their own program).
    - "15 hours ... outside the Kenan-Flagler Business School": any course outside BUSI.
    - One subject named ("Three COMM electives", "POLI electives at the 100 level or
      above", "business electives"): courses in that subject, with any level and
      "except ..." courses the text gives.
    """
    text = requirement.get("match", {}).get("text", "")
    if requirement.get("kind") != "credits" or not text:
        return requirement
    if _TO_REACH_TOTAL.search(text):
        return None
    if _OUTSIDE.search(text):
        outside = "BUSI" if "kenan" in text.lower() else home_subject
        if outside is None:
            return requirement
        return {**requirement, "match": {"not_subjects": [outside]}}

    if re.fullmatch(r"\s*[A-Z]{3,4} \d{3}[A-Z]?\s*", text) or _NEEDS_LIST.search(text):
        return requirement  # a bare course code, or a list we can't see
    named = {code for code in re.findall(r"\b[A-Z]{3,4}\b", text) if code in subjects}
    named |= {
        code for word, code in _SUBJECT_WORDS.items() if re.search(rf"\b{word}\b", text, re.I)
    }
    if len(named) != 1:
        return requirement
    subject = named.pop()
    exception = _EXCEPT.search(text)
    main, rest = (text[: exception.start()], exception["rest"]) if exception else (text, "")
    match: dict[str, Any] = {"subject": subject, **_levels(main)}
    if subject == "BUSI" and "min_level" not in match:
        match["min_level"] = 300  # business electives are upper-level; BUSI 100/200 are core
    excluded = [f"{s} {n}" for s, n in re.findall(r"\b([A-Z]{3,4}) (\d{3}[A-Z]?)\b", rest)]
    if excluded:
        match["exclude"] = excluded
    return {**requirement, "match": match}
