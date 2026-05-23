"""Pipeline state machine — enforces strict stage ordering."""

from __future__ import annotations

import json
from enum import IntEnum
from pathlib import Path
from typing import Optional


class Stage(IntEnum):
    INIT = 0
    INPUTS_LOADED = 1
    TICKETS_NORMALIZED = 2
    TRIAGE_PREDICTED = 3
    HUMAN_REVIEW_COMPLETE = 4
    FINAL_QUEUE_GENERATED = 5
    VALIDATION_COMPLETE = 6
    RESULTS_FINALISED = 7


STAGE_ORDER = list(Stage)


class PipelineState:
    """Tracks the current pipeline stage and prevents out-of-order execution."""

    def __init__(self, state_file: Path):
        self._state_file = state_file
        self._current: Stage = Stage.INIT
        self._history: list[dict] = []
        self._record("INIT")

    @property
    def current(self) -> Stage:
        return self._current

    def advance(self, target: Stage) -> None:
        """Advance the pipeline to target stage. Must be exactly the next stage."""
        expected_next = Stage(self._current.value + 1)
        if target != expected_next:
            raise RuntimeError(
                f"Cannot advance to {target.name}. "
                f"Current stage is {self._current.name}; expected next is {expected_next.name}."
            )
        self._current = target
        self._record(target.name)
        self._persist()

    def require(self, minimum: Stage) -> None:
        """Assert the pipeline has reached at least this stage."""
        if self._current < minimum:
            raise RuntimeError(
                f"Stage {minimum.name} required but pipeline is at {self._current.name}."
            )

    def _record(self, event: str) -> None:
        from datetime import datetime, timezone

        self._history.append(
            {"stage": event, "timestamp": datetime.now(timezone.utc).isoformat()}
        )

    def _persist(self) -> None:
        payload = {
            "current_stage": self._current.name,
            "history": self._history,
        }
        self._state_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
