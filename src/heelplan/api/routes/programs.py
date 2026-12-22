"""Degree program endpoints."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import ProgramOut
from heelplan.requirements.models import Program, ProgramKind

router = APIRouter(prefix="/programs", tags=["programs"])
Container = Annotated[AppContainer, Depends(get_container)]


def families(programs: list[Program]) -> dict[str, tuple[str, str]]:
    """Program id -> (family, variant) for majors the catalog splits into several pages:
    "Asian Studies Major, B.A.–Chinese Concentration" is the "Chinese Concentration"
    variant of "Asian Studies Major, B.A.". A family's plain page ("Biology Major,
    B.S.") is its standard variant."""
    members: dict[str, list[tuple[Program, str | None]]] = {}
    for p in programs:
        if p.kind is ProgramKind.MAJOR:
            family, *rest = re.split(r"\s*[–—]\s*", p.name, maxsplit=1)
            variant = rest[0] if rest else None
            members.setdefault(family, []).append((p, variant))
    result: dict[str, tuple[str, str]] = {}
    for family, group in members.items():
        if len(group) < 2:
            continue
        concentrations = all("Concentration" in (v or "") for _, v in group if v)
        for p, variant in group:
            result[p.id] = (
                family,
                variant or ("No concentration" if concentrations else "Standard"),
            )
    return result


@router.get("", response_model=list[ProgramOut])
def list_programs(container: Container) -> list[ProgramOut]:
    courses = {c.course_id: c for c in container.catalog.courses()}
    programs = sorted(container.programs.values(), key=lambda p: p.name)
    family = families(programs)
    return [ProgramOut.from_domain(p, courses, family.get(p.id)) for p in programs]


@router.get("/{program_id}", response_model=ProgramOut)
def get_program(program_id: str, container: Container) -> ProgramOut:
    program = container.programs.get(program_id)
    if program is None:
        raise HTTPException(status_code=404, detail=f"Program {program_id} not found")
    courses = {c.course_id: c for c in container.catalog.courses()}
    return ProgramOut.from_domain(program, courses)
