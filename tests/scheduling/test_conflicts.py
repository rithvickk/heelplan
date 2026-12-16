from heelplan.catalog.models import Section
from heelplan.scheduling.conflicts import find_conflicts, fits_schedule


def test_find_conflicts_returns_overlapping_pairs(sections: list[Section]) -> None:
    pairs = find_conflicts(sections)
    ids = {(a.section_id, b.section_id) for a, b in pairs}
    assert ids == {("2027SP-COMP210-002", "2027SP-COMP211-001")}


def test_fits_schedule(sections: list[Section]) -> None:
    comp210_001, comp210_002, comp211, math232 = sections
    assert fits_schedule(math232, [comp210_001])  # 11:00 start right after 11:00 end
    assert not fits_schedule(comp211, [comp210_002])
    assert fits_schedule(comp211, [])
