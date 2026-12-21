"""Integrity checks on the real data files in data/.

These catch the mistakes humans make when editing JSON by hand: a typo'd course ID
in a prerequisite, a program requiring a course that doesn't exist, or a cycle.
"""

from pathlib import Path

import pytest

from heelplan.catalog.catalog import Catalog
from heelplan.config import Settings
from heelplan.ingest.json_loader import load_catalog, load_programs
from heelplan.prerequisites.expressions import referenced_courses
from heelplan.prerequisites.graph import DependencyGraph
from heelplan.requirements.models import Program

DATA_DIR: Path = Settings().data_dir


@pytest.fixture(scope="module")
def real_catalog() -> Catalog:
    return load_catalog(DATA_DIR)[0]


@pytest.fixture(scope="module")
def real_programs() -> dict[str, Program]:
    return load_programs(DATA_DIR)


def test_every_prerequisite_references_a_known_course(real_catalog: Catalog) -> None:
    for course in real_catalog.courses():
        for ref in referenced_courses(course.prerequisites) if course.prerequisites else ():
            assert ref in real_catalog, f"{course.course_id} references unknown {ref}"
        for ref in course.corequisites:
            assert ref in real_catalog, f"{course.course_id} coreq unknown {ref}"


def test_prerequisite_graph_has_no_cycles(real_catalog: Catalog) -> None:
    DependencyGraph.from_courses(real_catalog.courses()).topological_order()


def test_program_courses_exist(real_catalog: Catalog, real_programs: dict[str, Program]) -> None:
    for program in real_programs.values():
        for req in program.requirements:
            for course_id in req.matcher.courses:
                assert course_id in real_catalog, f"{program.id}/{req.id}: unknown {course_id}"


def test_programs_disclose_draft_status(real_programs: dict[str, Program]) -> None:
    for program in real_programs.values():
        assert program.status in {"draft", "verified"}
        if program.status == "draft":
            assert program.notes, f"{program.id} is a draft but has no notes explaining why"


def test_concentrations_are_consistent(
    real_catalog: Catalog, real_programs: dict[str, Program]
) -> None:
    for program in real_programs.values():
        base = {r.id for r in program.requirements}
        for group in program.concentration_groups:
            assert group.options, f"{program.id}/{group.id} has no options"
            for option in group.options:
                where = f"{program.id}/{group.id}/{option.id}"
                assert option.replaces <= base, f"{where} replaces unknown requirements"
                assert option.requirements or option.focus, f"{where} changes nothing"
                for course_id in option.focus:
                    assert course_id in real_catalog, f"{where}: unknown {course_id}"
                for req in option.requirements:
                    for course_id in req.matcher.courses:
                        assert course_id in real_catalog, f"{where}/{req.id}: unknown {course_id}"
                # Every choice must load: requirement ids can't collide with the base.
                program.with_concentrations({group.id: option.id})


def test_majors_with_concentrations_are_listed() -> None:
    """The hand-reviewed majors (src/heelplan/ingest/unc_concentrations.py) all exist."""
    from heelplan.ingest.unc_concentrations import SPECS

    data = Settings().data_dir / "programs"
    missing = [slug for slug in SPECS if not (data / f"{slug}.json").exists()]
    assert not missing
