"""Degree program endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from heelplan.api.container import AppContainer, get_container
from heelplan.api.schemas import ProgramOut

router = APIRouter(prefix="/programs", tags=["programs"])
Container = Annotated[AppContainer, Depends(get_container)]


@router.get("", response_model=list[ProgramOut])
def list_programs(container: Container) -> list[ProgramOut]:
    return [ProgramOut.from_domain(p) for p in container.programs.values()]


@router.get("/{program_id}", response_model=ProgramOut)
def get_program(program_id: str, container: Container) -> ProgramOut:
    program = container.programs.get(program_id)
    if program is None:
        raise HTTPException(status_code=404, detail=f"Program {program_id} not found")
    return ProgramOut.from_domain(program)
