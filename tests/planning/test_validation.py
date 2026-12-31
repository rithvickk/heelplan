from heelplan.catalog.catalog import Catalog
from heelplan.common import Grade, Season, Term
from heelplan.planning.validation import validate_plan

F27, S28 = Term(Season.FALL, 2027), Term(Season.SPRING, 2028)


def _messages(issues):  # type: ignore[no-untyped-def]
    return [i.message for i in issues]


def test_valid_sequence_has_no_errors(catalog: Catalog) -> None:
    issues = validate_plan([(F27, ["COMP 110"]), (S28, ["COMP 210"])], {}, catalog)
    assert [i for i in issues if i.severity == "error"] == []


def test_same_semester_prerequisite_is_an_error(catalog: Catalog) -> None:
    issues = validate_plan([(F27, ["COMP 110", "COMP 210"])], {}, catalog)
    assert any("COMP 210 needs COMP 110" in m for m in _messages(issues))


def test_order_of_input_does_not_matter(catalog: Catalog) -> None:
    issues = validate_plan([(S28, ["COMP 210"]), (F27, ["COMP 110"])], {}, catalog)
    assert [i for i in issues if i.severity == "error"] == []


def test_low_grade_needs_retake_before_next_course(catalog: Catalog) -> None:
    issues = validate_plan([(F27, ["COMP 210"])], {"COMP 110": Grade.D}, catalog)
    assert any("C or better" in m for m in _messages(issues))
    retake = validate_plan(
        [(F27, ["COMP 110"]), (S28, ["COMP 210"])], {"COMP 110": Grade.D}, catalog
    )
    assert [i for i in retake if i.severity == "error"] == []


def test_season_credit_coreq_and_unknown_checks(catalog: Catalog) -> None:
    issues = validate_plan(
        [(Term(Season.SPRING, 2030), ["COMP 426", "PHYS 118", "FAKE 999"])],
        {"COMP 301": Grade.A, "MATH 231": Grade.A},
        catalog,
        max_credits_per_semester=6,
    )
    text = " | ".join(_messages(issues))
    assert "not usually offered in spring" in text
    assert "must be taken with or after PHYS 118L" in text
    assert "FAKE 999 is not in the catalog" in text
    assert "exceeds your limit" in text


def test_pre_or_corequisite_may_share_the_semester() -> None:
    from heelplan.prerequisites.expressions import CourseReq
    from tests.conftest import make_course

    catalog = Catalog(
        [make_course("CHEM 101"), make_course("CHEM 101L", 1, concurrent=CourseReq("CHEM 101"))],
        [],
    )
    together = validate_plan([(F27, ["CHEM 101", "CHEM 101L"])], {}, catalog)
    assert [i for i in together if i.severity == "error"] == []
    lab_first = validate_plan([(F27, ["CHEM 101L"]), (S28, ["CHEM 101"])], {}, catalog)
    assert any("CHEM 101L needs CHEM 101 before or in" in m for m in _messages(lab_first))
