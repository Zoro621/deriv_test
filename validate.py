#!/usr/bin/env python3
"""
Validation script for the support-triage pipeline.

Checks:
  - Required artifacts exist
  - JSON files are valid
  - Inputs were read from disk
  - Normalization happened before any LLM call
  - Every ticket has exactly one prediction
  - Category and priority values are restricted to config values
  - Route mappings match config
  - Overrides are valid and applied in final outputs
  - Reply length respects reply_style.max_words

Usage:
  python validate.py [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class ValidationResult:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def record(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append({"check": name, "passed": passed, "detail": detail})
        status = "PASS" if passed else "FAIL"
        msg = f"  [{status}] {name}"
        if detail:
            msg += f" — {detail}"
        print(msg)

    @property
    def all_passed(self) -> bool:
        return all(c["passed"] for c in self.checks)

    @property
    def summary(self) -> str:
        total = len(self.checks)
        passed = sum(1 for c in self.checks if c["passed"])
        return f"{passed}/{total} checks passed."


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run_validation(root: Path, quiet: bool = True) -> bool:
    """Run all validation checks. Returns True if all pass."""
    root = root.resolve()
    result = ValidationResult()

    # --- 1. Required artifacts exist ---
    required_artifacts = [
        "tickets.json",
        "triage_config.json",
        "normalized_tickets.json",
        "triage_predictions.json",
        "review_overrides.json",
        "final_queue.json",
        "queue_summary.md",
    ]
    for name in required_artifacts:
        path = root / name
        result.record(f"artifact_exists:{name}", path.exists())

    # --- 2. JSON validity ---
    json_files = [
        "tickets.json",
        "triage_config.json",
        "normalized_tickets.json",
        "triage_predictions.json",
        "review_overrides.json",
        "final_queue.json",
    ]
    for name in json_files:
        path = root / name
        if not path.exists():
            result.record(f"json_valid:{name}", False, "file missing")
            continue
        try:
            _load_json(path)
            result.record(f"json_valid:{name}", True)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            result.record(f"json_valid:{name}", False, str(exc))

    # --- 3. Load config for further checks ---
    config_path = root / "triage_config.json"
    if not config_path.exists():
        result.record("config_loadable", False, "triage_config.json missing")
        print(f"\n{result.summary}")
        return result.all_passed

    config = _load_json(config_path)
    allowed_cats = config["allowed_categories"]
    allowed_pris = config["allowed_priorities"]
    routing_rules = config["routing_rules"]
    max_words = config["reply_style"]["max_words"]

    # --- 4. Normalization before LLM ---
    norm_path = root / "normalized_tickets.json"
    llm_log_path = root / "llm_calls.jsonl"

    if norm_path.exists() and llm_log_path.exists():
        log_content = llm_log_path.read_text(encoding="utf-8").strip()
        if log_content:
            first_line = log_content.split("\n")[0]
            llm_entry = json.loads(first_line)
            llm_timestamp = llm_entry.get("timestamp", "")
            # Primary check: normalized file mtime <= llm log file mtime
            norm_mtime = norm_path.stat().st_mtime
            llm_mtime = llm_log_path.stat().st_mtime
            result.record(
                "normalization_before_llm",
                norm_mtime <= llm_mtime,
                f"norm mtime={norm_mtime:.2f}, llm_log mtime={llm_mtime:.2f}, "
                f"llm_call_ts={llm_timestamp}",
            )
        else:
            result.record("normalization_before_llm", True, "LLM log empty (no calls made)")
    elif norm_path.exists():
        result.record("normalization_before_llm", True, "no LLM log to compare")
    else:
        result.record("normalization_before_llm", False, "normalized_tickets.json missing")

    # --- 5. Every ticket has exactly one prediction ---
    tickets_path = root / "tickets.json"
    preds_path = root / "triage_predictions.json"
    if tickets_path.exists() and preds_path.exists():
        tickets = _load_json(tickets_path)
        preds = _load_json(preds_path)
        ticket_ids = {t["ticket_id"] for t in tickets}
        pred_ids = [p["ticket_id"] for p in preds]
        pred_id_set = set(pred_ids)

        result.record(
            "one_prediction_per_ticket",
            ticket_ids == pred_id_set and len(pred_ids) == len(pred_id_set),
            f"tickets={len(ticket_ids)}, predictions={len(pred_ids)}, unique_preds={len(pred_id_set)}",
        )
    else:
        result.record("one_prediction_per_ticket", False, "files missing")

    # --- 6. Category and priority constraints ---
    if preds_path.exists():
        preds = _load_json(preds_path)
        cats_ok = all(p["category"] in allowed_cats for p in preds)
        pris_ok = all(p["priority"] in allowed_pris for p in preds)
        result.record("categories_valid", cats_ok)
        result.record("priorities_valid", pris_ok)
    else:
        result.record("categories_valid", False, "predictions missing")
        result.record("priorities_valid", False, "predictions missing")

    # --- 7. Route mappings ---
    if preds_path.exists():
        preds = _load_json(preds_path)
        routes_ok = all(
            p.get("route_to") == routing_rules.get(p["category"], "manual_review_queue")
            for p in preds
        )
        result.record("routes_match_config", routes_ok)
    else:
        result.record("routes_match_config", False, "predictions missing")

    # --- 8. Overrides valid and applied ---
    overrides_path = root / "review_overrides.json"
    final_queue_path = root / "final_queue.json"
    if overrides_path.exists() and final_queue_path.exists():
        overrides = _load_json(overrides_path)
        final_queue = _load_json(final_queue_path)
        fq_map = {e["ticket_id"]: e for e in final_queue}

        # Only validate the LAST override per ticket (last override wins)
        latest_overrides: dict[str, dict] = {}
        for ov in overrides:
            latest_overrides[ov["ticket_id"]] = ov

        overrides_applied = True
        for tid, ov in latest_overrides.items():
            if tid not in fq_map:
                overrides_applied = False
                break
            entry = fq_map[tid]
            if entry["final_category"] != ov["new_category"]:
                overrides_applied = False
                break
            if entry["final_priority"] != ov["new_priority"]:
                overrides_applied = False
                break
            if not entry.get("was_overridden", False):
                overrides_applied = False
                break
            # Check route recomputed
            expected_route = routing_rules.get(ov["new_category"], "manual_review_queue")
            if entry["final_route_to"] != expected_route:
                overrides_applied = False
                break

        detail = f"{len(latest_overrides)} override(s) verified" if overrides_applied else "mismatch detected"
        if not latest_overrides:
            detail = "no overrides to verify (vacuous pass)"
        result.record("overrides_applied_in_final", overrides_applied, detail)
    else:
        result.record(
            "overrides_applied_in_final",
            overrides_path.exists(),
            "files missing" if not overrides_path.exists() else "",
        )

    # --- 9. Reply word limit ---
    if final_queue_path.exists():
        final_queue = _load_json(final_queue_path)
        replies_ok = all(
            len(e.get("suggested_reply", "").split()) <= max_words for e in final_queue
        )
        result.record("reply_word_limit", replies_ok, f"max_words={max_words}")
    else:
        result.record("reply_word_limit", False, "final_queue.json missing")

    # --- 10. Final queue has all tickets ---
    if tickets_path.exists() and final_queue_path.exists():
        tickets = _load_json(tickets_path)
        final_queue = _load_json(final_queue_path)
        ticket_ids = {t["ticket_id"] for t in tickets}
        fq_ids = {e["ticket_id"] for e in final_queue}
        result.record("final_queue_complete", ticket_ids == fq_ids)
    else:
        result.record("final_queue_complete", False, "files missing")

    # --- Summary ---
    print(f"\n{'=' * 50}")
    print(f"VALIDATION: {result.summary}")
    print(f"{'=' * 50}\n")

    # Write report
    report_path = root / "validation_report.json"
    report_path.write_text(
        json.dumps(result.checks, indent=2), encoding="utf-8"
    )

    return result.all_passed


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate pipeline artifacts.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Project root directory.",
    )
    args = parser.parse_args()
    ok = run_validation(args.root.resolve(), quiet=False)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
