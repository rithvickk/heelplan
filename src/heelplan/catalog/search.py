"""Course search and filtering.

Each filter is a small pure function: courses in, courses out, input untouched.
Composing them (``filter_by_credits(filter_by_subject(courses, "COMP"), 3, 4)``)
avoids writing one giant function with a branch for every combination.
"""

from __future__ import annotations

from collections.abc import Iterable

from heelplan.catalog.models import Course


def search_by_text(courses: Iterable[Course], query: str) -> list[Course]:
    """Case-insensitive match against course ID ("comp 210", "comp210") or title."""
    needle = " ".join(query.lower().split())
    if not needle:
        return list(courses)
    compact = needle.replace(" ", "")
    return [
        c
        for c in courses
        if needle in c.title.lower()
        or needle in c.course_id.lower()
        or compact in c.course_id.lower().replace(" ", "")
    ]


def filter_by_subject(courses: Iterable[Course], subject: str) -> list[Course]:
    wanted = subject.strip().upper()
    return [c for c in courses if c.subject == wanted]


def filter_by_gen_ed(courses: Iterable[Course], attribute: str) -> list[Course]:
    wanted = attribute.strip().upper()
    return [c for c in courses if wanted in c.gen_eds]


def filter_by_credits(
    courses: Iterable[Course], min_credits: float | None = None, max_credits: float | None = None
) -> list[Course]:
    if min_credits is not None and max_credits is not None and min_credits > max_credits:
        raise ValueError("min_credits cannot exceed max_credits")
    return [
        c
        for c in courses
        if (min_credits is None or c.credits >= min_credits)
        and (max_credits is None or c.credits <= max_credits)
    ]


def filter_by_level(
    courses: Iterable[Course], min_level: int | None = None, max_level: int | None = None
) -> list[Course]:
    return [
        c
        for c in courses
        if (min_level is None or c.level >= min_level)
        and (max_level is None or c.level <= max_level)
    ]


def search_courses(
    courses: Iterable[Course],
    *,
    query: str | None = None,
    subject: str | None = None,
    gen_ed: str | None = None,
    min_credits: float | None = None,
    max_credits: float | None = None,
    min_level: int | None = None,
    max_level: int | None = None,
) -> list[Course]:
    """Apply every provided filter, then sort by subject and number."""
    result = list(courses)
    if query:
        result = search_by_text(result, query)
    if subject:
        result = filter_by_subject(result, subject)
    if gen_ed:
        result = filter_by_gen_ed(result, gen_ed)
    if min_credits is not None or max_credits is not None:
        result = filter_by_credits(result, min_credits, max_credits)
    if min_level is not None or max_level is not None:
        result = filter_by_level(result, min_level, max_level)
    return sorted(result, key=lambda c: (c.subject, c.level, c.number))
