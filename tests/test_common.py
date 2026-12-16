import pytest

from heelplan.common import Grade, Season, Term, normalize_course_id


@pytest.mark.parametrize("raw", ["COMP 210", "comp210", " Comp-210 ", "COMP  210"])
def test_normalize_course_id_accepts_common_spellings(raw: str) -> None:
    assert normalize_course_id(raw) == "COMP 210"


def test_normalize_course_id_keeps_honors_suffix() -> None:
    assert normalize_course_id("econ 101h") == "ECON 101H"


@pytest.mark.parametrize("raw", ["", "210", "COMPUTER 210", "COMP 2100"])
def test_normalize_course_id_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_course_id(raw)


@pytest.mark.parametrize(
    ("earned", "minimum", "expected"),
    [
        (Grade.A, Grade.C, True),
        (Grade.C, Grade.C, True),
        (Grade.C_MINUS, Grade.C, False),
        (Grade.D, Grade.D, True),
        (Grade.F, Grade.D, False),
        (Grade.TRANSFER, Grade.C, True),  # documented assumption
        (Grade.PASS, Grade.B, True),
    ],
)
def test_grade_meets_minimum(earned: Grade, minimum: Grade, expected: bool) -> None:
    assert earned.meets(minimum) is expected


@pytest.mark.parametrize(
    ("raw", "grade"), [("b+", Grade.B_PLUS), ("AP", Grade.TRANSFER), ("pass", Grade.PASS)]
)
def test_grade_parse(raw: str, grade: Grade) -> None:
    assert Grade.parse(raw) is grade


def test_grade_parse_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Unknown grade"):
        Grade.parse("E")


def test_terms_sort_chronologically() -> None:
    terms = [Term(Season.FALL, 2027), Term(Season.SPRING, 2027), Term(Season.SUMMER, 2027)]
    assert sorted(terms) == [
        Term(Season.SPRING, 2027),
        Term(Season.SUMMER, 2027),
        Term(Season.FALL, 2027),
    ]


def test_next_regular_term_skips_summer() -> None:
    assert Term(Season.FALL, 2027).next_regular() == Term(Season.SPRING, 2028)
    assert Term(Season.SPRING, 2028).next_regular() == Term(Season.FALL, 2028)


@pytest.mark.parametrize("raw", ["Fall 2027", "fall 2027", "2027FA"])
def test_term_parse(raw: str) -> None:
    assert Term.parse(raw) == Term(Season.FALL, 2027)


def test_term_parse_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        Term.parse("Autumn 2027")
