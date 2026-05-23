"""Stage: Final queue generation, summary, and escalation flagging."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .config import TriageConfig


def generate_final_queue(
    predictions: list[dict[str, Any]],
    overrides: list[dict[str, Any]],
    config: TriageConfig,
    queue_path: Path,
    summary_path: Path,
    escalations_path: Path,
) -> None:
    """Produce final_queue.json, queue_summary.md, and escalations.json."""
    overridden_ids: set[str] = {o["ticket_id"] for o in overrides}

    final_queue: list[dict[str, Any]] = []
    escalations: list[dict[str, Any]] = []

    for pred in predictions:
        entry = {
            "ticket_id": pred["ticket_id"],
            "final_category": pred["category"],
            "final_priority": pred["priority"],
            "final_route_to": pred["route_to"],
            "suggested_reply": pred["suggested_reply"],
            "was_overridden": pred["ticket_id"] in overridden_ids,
        }
        final_queue.append(entry)

        # Escalation logic (deterministic)
        confidence = pred.get("confidence", 1.0)
        if pred["category"] == "other" or confidence < 0.60:
            escalations.append(
                {
                    "ticket_id": pred["ticket_id"],
                    "reason": _escalation_reason(pred["category"], confidence),
                    "category": pred["category"],
                    "priority": pred["priority"],
                    "confidence": confidence,
                }
            )

    # Write final queue
    queue_path.write_text(
        json.dumps(final_queue, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Write escalations
    escalations_path.write_text(
        json.dumps(escalations, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Write summary markdown
    _write_summary(final_queue, overrides, summary_path)


def _escalation_reason(category: str, confidence: float) -> str:
    reasons: list[str] = []
    if category == "other":
        reasons.append("category is 'other'")
    if confidence < 0.60:
        reasons.append(f"low confidence ({confidence:.2f})")
    return "; ".join(reasons)


def _write_summary(
    queue: list[dict[str, Any]],
    overrides: list[dict[str, Any]],
    path: Path,
) -> None:
    total = len(queue)
    cat_counts = Counter(e["final_category"] for e in queue)
    pri_counts = Counter(e["final_priority"] for e in queue)
    route_counts = Counter(e["final_route_to"] for e in queue)
    overridden = [e for e in queue if e["was_overridden"]]

    lines: list[str] = [
        "# Queue Summary",
        "",
        f"**Total tickets:** {total}",
        "",
        "## By Category",
        "",
    ]
    for cat, count in sorted(cat_counts.items()):
        lines.append(f"- **{cat}**: {count}")

    lines += ["", "## By Priority", ""]
    for pri, count in sorted(pri_counts.items()):
        lines.append(f"- **{pri}**: {count}")

    lines += ["", "## Queue Breakdown (by destination)", ""]
    for route, count in sorted(route_counts.items()):
        lines.append(f"- **{route}**: {count}")

    lines += ["", "## Overridden Tickets", ""]
    if overridden:
        for entry in overridden:
            lines.append(f"- {entry['ticket_id']} -> {entry['final_category']} / {entry['final_priority']}")
    else:
        lines.append("_No overrides applied._")

    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
