from heelplan.catalog.catalog import Catalog
from heelplan.requirements.evaluator import evaluate_program
from heelplan.requirements.models import Program


def _by_id(progress):  # type: ignore[no-untyped-def]
    return {rp.requirement.id: rp for rp in progress.requirements}


def test_nothing_completed_means_nothing_satisfied(catalog: Catalog, mini_major: Program) -> None:
    progress = evaluate_program(mini_major, [], catalog)
    assert not progress.satisfied
    reqs = _by_id(progress)
    assert reqs["core"].missing_courses == ("COMP 110", "COMP 210", "COMP 211")
    assert reqs["electives"].remaining_count == 2


def test_all_requirement_tracks_missing_courses(catalog: Catalog, mini_major: Program) -> None:
    reqs = _by_id(evaluate_program(mini_major, ["COMP 110", "COMP 211"], catalog))
    assert reqs["core"].applied == ("COMP 110", "COMP 211")
    assert reqs["core"].missing_courses == ("COMP 210",)


def test_course_counts_once_within_a_program(catalog: Catalog, mini_major: Program) -> None:
    # COMP 455 and 421 are electives; core courses must not also count as electives.
    passed = ["COMP 110", "COMP 210", "COMP 211", "COMP 283", "COMP 421", "COMP 455"]
    progress = evaluate_program(mini_major, passed, catalog)
    reqs = _by_id(progress)
    assert set(reqs["electives"].applied) == {"COMP 421", "COMP 455"}
    assert progress.satisfied
    all_applied = [c for rp in progress.requirements for c in rp.applied]
    assert len(all_applied) == len(set(all_applied))


def test_attribute_requirement(catalog: Catalog, mini_gen_ed: Program) -> None:
    reqs = _by_id(evaluate_program(mini_gen_ed, ["MATH 231"], catalog))
    assert reqs["quant"].satisfied
    assert not reqs["aesth"].satisfied
