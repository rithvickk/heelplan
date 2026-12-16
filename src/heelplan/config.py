"""Configuration from environment variables.

The rule: anything that differs between your laptop, CI, and production (paths,
secrets, URLs) comes from the environment, never from code. See ``.env.example``.
Secrets (database passwords, API keys) will be added here in later phases. They
are read from the environment and never committed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    environment: str = "development"
    data_dir: Path = _PROJECT_ROOT / "data"
    log_level: str = "INFO"
    enrollment_source: str = "simulated"
    simulation_seed: int = 42
    simulation_history_hours: int = 72
    default_gen_ed_program: str = "UNC-GENED-IDEAS-2025"

    @classmethod
    def from_env(cls) -> Settings:
        defaults = cls()
        return cls(
            environment=os.getenv("HEELPLAN_ENV", defaults.environment),
            data_dir=Path(os.getenv("HEELPLAN_DATA_DIR", str(defaults.data_dir))),
            log_level=os.getenv("HEELPLAN_LOG_LEVEL", defaults.log_level).upper(),
            enrollment_source=os.getenv("HEELPLAN_ENROLLMENT_SOURCE", defaults.enrollment_source),
            simulation_seed=int(
                os.getenv("HEELPLAN_SIMULATION_SEED", str(defaults.simulation_seed))
            ),
            simulation_history_hours=int(
                os.getenv(
                    "HEELPLAN_SIMULATION_HISTORY_HOURS", str(defaults.simulation_history_hours)
                )
            ),
            default_gen_ed_program=os.getenv(
                "HEELPLAN_DEFAULT_GEN_ED", defaults.default_gen_ed_program
            ),
        )
