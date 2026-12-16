import pytest

from heelplan.catalog.models import Course
from heelplan.catalog.search import (
    filter_by_credits,
    filter_by_gen_ed,
    filter_by_subject,
    search_by_text,
    search_courses,
)


@pytest.mark.parametrize("query", ["comp 210", "COMP210", "  comp   210 ", "data struct"])
def test_text_search_matches_id_or_title(courses: list[Course], query: str) -> None:
    assert [c.course_id for c in search_by_text(courses, query)] == ["COMP 210"]


def test_empty_query_returns_everything(courses: list[Course]) -> None:
    assert len(search_by_text(courses, "   ")) == len(courses)


def test_no_matches_returns_empty_list(courses: list[Course]) -> None:
    assert search_by_text(courses, "underwater basket weaving") == []


def test_filters_do_not_mutate_input(courses: list[Course]) -> None:
    before = list(courses)
    filter_by_subject(courses, "MATH")
    assert courses == before


def test_filter_by_subject_and_gen_ed(courses: list[Course]) -> None:
    assert {c.subject for c in filter_by_subject(courses, "math")} == {"MATH"}
    assert {c.course_id for c in filter_by_gen_ed(courses, "fc-quant")} == {"COMP 110", "MATH 231"}


def test_filter_by_credits_inclusive_bounds(courses: list[Course]) -> None:
    assert {c.credits for c in filter_by_credits(courses, 4, 4)} == {4}
    with pytest.raises(ValueError):
        filter_by_credits(courses, 5, 3)


def test_search_courses_combines_filters_and_sorts(courses: list[Course]) -> None:
    result = search_courses(courses, subject="COMP", min_level=300)
    assert [c.course_id for c in result] == ["COMP 301", "COMP 421", "COMP 426", "COMP 455"]
