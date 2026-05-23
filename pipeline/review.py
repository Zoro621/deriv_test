"""Stage: Interactive human review checkpoint."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import TriageConfig


def _display_predictions(predictions: list[dict[str, Any]]) -> None:
    """Print a summary table of current predictions to stdout."""
    print("\n" + "=" * 70)
    print("TRIAGE PREDICTIONS — REVIEW")
    print("=" * 70)
    print(f"{'Ticket':<10} {'Category':<18} {'Priority':<10} {'Route':<25}")
    print("-" * 70)
    for p in predictions:
        print(
            f"{p['ticket_id']:<10} {p['category']:<18} "
            f"{p['priority']:<10} {p['route_to']:<25}"
        )
    print("=" * 70)


def _parse_override_line(
    line: str, config: TriageConfig
) -> tuple[str, str, str] | None:
    """Parse 'ticket_id,category,priority'. Returns (ticket_id, category, priority) or None."""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 3:
        print(f"  [!] Invalid format (expected ticket_id,category,priority): {line}")
        return None
    ticket_id, category, priority = parts
    if category not in config.allowed_categories:
        print(
            f"  [!] Invalid category '{category}'. "
            f"Allowed: {config.allowed_categories}"
        )
        return None
    if priority not in config.allowed_priorities:
        print(
            f"  [!] Invalid priority '{priority}'. "
            f"Allowed: {config.allowed_priorities}"
        )
        return None
    return ticket_id, category, priority


def run_human_review(
    predictions: list[dict[str, Any]],
    config: TriageConfig,
    output_path: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Interactive human review. Returns (updated_predictions, overrides_log).
    Predictions are modified in-place with new values if overridden.
    """
    _display_predictions(predictions)

    pred_map: dict[str, dict[str, Any]] = {p["ticket_id"]: p for p in predictions}
    overrides: dict[str, dict[str, Any]] = {}  # keyed by ticket_id, last override wins

    print("\nEnter any overrides as: ticket_id,category,priority")
    print("Press Enter on an empty line when done.\n")

    while True:
        try:
            line = input("> ").strip()
        except EOFError:
            break
        if not line:
            break

        parsed = _parse_override_line(line, config)
        if parsed is None:
            continue

        ticket_id, new_category, new_priority = parsed
        if ticket_id not in pred_map:
            print(f"  [!] Unknown ticket_id: {ticket_id}")
            continue

        old = pred_map[ticket_id]

        # Skip no-op overrides where nothing actually changes
        if old["category"] == new_category and old["priority"] == new_priority:
            print(f"  [=] No change for {ticket_id} (already {new_category}/{new_priority}). Skipped.")
            continue

        override_record = {
            "ticket_id": ticket_id,
            "old_category": old["category"],
            "new_category": new_category,
            "old_priority": old["priority"],
            "new_priority": new_priority,
        }
        overrides[ticket_id] = override_record

        # Apply override
        old["category"] = new_category
        old["priority"] = new_priority
        old["route_to"] = config.route_for(new_category)
        print(f"  [OK] Override applied for {ticket_id}: {new_category}/{new_priority}.")

    # Write overrides log (as list)
    overrides_list = list(overrides.values())
    output_path.write_text(
        json.dumps(overrides_list, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    updated_predictions = [pred_map[p["ticket_id"]] for p in predictions]
    return updated_predictions, overrides_list
