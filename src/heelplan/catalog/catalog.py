"""In-memory catalog repository.

This class is the single doorway the rest of the app uses to look up courses and
sections. Today it is backed by dictionaries loaded from JSON. In Phase 2 you will
write a PostgreSQL-backed version with the same methods, and nothing that *uses*
the catalog will need to change. That property is the whole point of a repository.
"""

from __future__ import annotations

from collections.abc import Iterable

from heelplan.catalog.models import Course, Section
from heelplan.common import Term, normalize_course_id


class UnknownCourseError(KeyError):
    pass


class Catalog:
    def __init__(self, courses: Iterable[Course], sections: Iterable[Section] = ()) -> None:
        self._courses: dict[str, Course] = {}
        for course in courses:
            if course.course_id in self._courses:
                raise ValueError(f"Duplicate course {course.course_id}")
            self._courses[course.course_id] = course

        self._sections: dict[str, Section] = {}
        for section in sections:
            if section.course_id not in self._courses:
                raise ValueError(f"Section {section.section_id} references unknown course")
            if section.section_id in self._sections:
                raise ValueError(f"Duplicate section {section.section_id}")
            self._sections[section.section_id] = section
        # Thousands of real sections: index them by course so lookups don't scan them all.
        self._by_course: dict[str, list[Section]] = {}
        for section in sorted(
            self._sections.values(), key=lambda s: (s.term, s.course_id, s.section_number)
        ):
            self._by_course.setdefault(section.course_id, []).append(section)

    def __len__(self) -> int:
        return len(self._courses)

    def __contains__(self, course_id: object) -> bool:
        return isinstance(course_id, str) and course_id in self._courses

    def get(self, course_id: str) -> Course | None:
        try:
            return self._courses.get(normalize_course_id(course_id))
        except ValueError:
            return None

    def require(self, course_id: str) -> Course:
        course = self.get(course_id)
        if course is None:
            raise UnknownCourseError(course_id)
        return course

    def courses(self) -> list[Course]:
        return list(self._courses.values())

    def section_terms(self) -> list[Term]:
        """Terms that have section data, earliest first."""
        return sorted({s.term for s in self._sections.values()})

    def offered_in(self, term: Term) -> set[str]:
        """IDs of courses with at least one section in ``term``."""
        return {s.course_id for s in self._sections.values() if s.term == term}

    def sections(self, course_id: str | None = None, term: Term | None = None) -> list[Section]:
        if course_id is not None:
            result = list(self._by_course.get(normalize_course_id(course_id), ()))
        else:
            result = list(self._sections.values())
        if term is not None:
            result = [s for s in result if s.term == term]
        return sorted(result, key=lambda s: (s.term, s.course_id, s.section_number))

    def section(self, section_id: str) -> Section | None:
        return self._sections.get(section_id)
