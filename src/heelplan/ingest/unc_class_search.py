"""Parse UNC's public Class Search (reports.unc.edu/class-search) into section records.

Each results page lists one subject's sections for a term: section number, class number,
title, credit hours, meeting dates, schedule ("MWF 09:05 AM-09:55 AM"), instruction mode
and available seats. These are pure functions over HTML text, tested on snippets in
tests/ingest/; the fetching lives in scripts/import_unc_class_search.py.

**Instructors and rooms are deliberately not read.** UNC removed them from the public
page (they survive only inside HTML comments), so :func:`strip_comments` runs before
anything else and the fetch script caches pages with comments already removed.
"""

from __future__ import annotations

import html
import re
from typing import Any

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_MEETING = re.compile(
    r"\b([MTWHFSAU]+)\s+(\d{1,2}:\d{2}\s*[AP]M)\s*-\s*(\d{1,2}:\d{2}\s*[AP]M)", re.I
)
# The last ten cells of every row, in order; rows that start a subject or a course have
# one or two extra cells (subject, catalog number) in front.
_FIXED = (
    "same_as",
    "section",
    "class_number",
    "title",
    "term",
    "hours",
    "dates",
    "schedule",
    "mode",
    "seats",
)


def strip_comments(page: str) -> str:
    """Remove HTML comments, which hold data UNC chose not to publish."""
    return _COMMENT.sub("", page)


def _text(cell: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", cell)).split())


def _clock(value: str) -> str:
    """``"09:05 AM"`` -> ``"09:05"``; ``"01:30 PM"`` -> ``"13:30"``; ``"12:15 PM"`` stays."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})\s*([AP]M)", value.strip().upper())
    if match is None:
        raise ValueError(f"Not a clock time: {value!r}")
    hour, minute, half = int(match[1]), int(match[2]), match[3]
    if half == "PM" and hour != 12:
        hour += 12
    if half == "AM" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


def parse_schedule(text: str) -> list[dict[str, str]]:
    """``"MWF 09:05 AM-09:55 AM"`` -> ``[{"days": "MWF", "start": "09:05", "end": "09:55"}]``.

    UNC writes Thursday as ``TH`` (``"TTH"``); HeelPlan uses ``R``. Weekend meetings and
    "Schedule unknown" are skipped: the schedule builder only knows Monday to Friday.
    """
    meetings = []
    for days, start, end in _MEETING.findall(text):
        days = days.upper().replace("TH", "R")
        if set(days) <= set("MTWRF"):
            meetings.append({"days": days, "start": _clock(start), "end": _clock(end)})
    return meetings


def _number(text: str) -> float | int | None:
    match = re.search(r"\d+(?:\.\d+)?", text)
    if match is None:
        return None
    value = float(match.group())
    return int(value) if value.is_integer() else value


def parse_class_search(page: str) -> list[dict[str, Any]]:
    """Every section on one Class Search results page, as plain dicts."""
    sections = []
    subject = number = ""
    for row in _ROW.findall(strip_comments(page)):
        cells = [_text(c) for c in _CELL.findall(row)]
        if len(cells) < len(_FIXED):
            continue  # header or an empty-results row
        lead, fixed = cells[: -len(_FIXED)], dict(zip(_FIXED, cells[-len(_FIXED) :], strict=True))
        if len(lead) == 2:
            subject, number = lead
        elif len(lead) == 1:
            number = lead[0]
        if not subject or not number or not fixed["section"]:
            continue
        seats = _number(fixed["seats"])
        sections.append(
            {
                "course": f"{subject} {number}",
                "section": fixed["section"],
                "class_number": fixed["class_number"],
                "title": fixed["title"],
                "credits": _number(fixed["hours"]),
                "meetings": parse_schedule(fixed["schedule"]),
                "mode": fixed["mode"],
                "available_seats": int(seats) if seats is not None else None,
            }
        )
    return sections
