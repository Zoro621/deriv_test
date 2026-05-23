"""Configuration loading and path management."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ReplyStyle:
    tone: str
    max_words: int


@dataclass
class TriageConfig:
    allowed_categories: list[str]
    allowed_priorities: list[str]
    reply_style: ReplyStyle
    routing_rules: dict[str, str]

    def route_for(self, category: str) -> str:
        """Get routing queue for a category. Defaults to manual_review_queue."""
        return self.routing_rules.get(category, "manual_review_queue")

    @classmethod
    def from_file(cls, path: Path) -> "TriageConfig":
        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            allowed_categories=raw["allowed_categories"],
            allowed_priorities=raw["allowed_priorities"],
            reply_style=ReplyStyle(**raw["reply_style"]),
            routing_rules=raw["routing_rules"],
        )


@dataclass
class Paths:
    root: Path
    tickets: Path = field(init=False)
    triage_config: Path = field(init=False)
    normalized_tickets: Path = field(init=False)
    triage_predictions: Path = field(init=False)
    review_overrides: Path = field(init=False)
    final_queue: Path = field(init=False)
    queue_summary: Path = field(init=False)
    escalations: Path = field(init=False)
    llm_calls: Path = field(init=False)
    pipeline_state: Path = field(init=False)

    def __post_init__(self) -> None:
        self.tickets = self.root / "tickets.json"
        self.triage_config = self.root / "triage_config.json"
        self.normalized_tickets = self.root / "normalized_tickets.json"
        self.triage_predictions = self.root / "triage_predictions.json"
        self.review_overrides = self.root / "review_overrides.json"
        self.final_queue = self.root / "final_queue.json"
        self.queue_summary = self.root / "queue_summary.md"
        self.escalations = self.root / "escalations.json"
        self.llm_calls = self.root / "llm_calls.jsonl"
        self.pipeline_state = self.root / "pipeline_state.json"
