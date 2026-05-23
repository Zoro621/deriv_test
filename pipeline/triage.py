"""Stage: LLM-based triage prediction with batch resilience."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .config import TriageConfig
from .llm_client import LLMClient

logger = logging.getLogger(__name__)


def _build_system_prompt(config: TriageConfig) -> str:
    return (
        "You are a support-ticket triage assistant. "
        "Classify each ticket and draft a reply.\n\n"
        "Rules:\n"
        f"- category MUST be one of: {json.dumps(config.allowed_categories)}\n"
        f"- priority MUST be one of: {json.dumps(config.allowed_priorities)}\n"
        f"- suggested_reply tone: {config.reply_style.tone}\n"
        f"- suggested_reply max words: {config.reply_style.max_words}\n"
        "- confidence: a float between 0.0 and 1.0 indicating your confidence.\n\n"
        "Respond with valid JSON with a top-level key \"predictions\" containing an array.\n"
        "Each element must have exactly these keys:\n"
        "  ticket_id, category, priority, reason, suggested_reply, confidence\n"
        "Do not add extra keys. Do not wrap in markdown."
    )


def _build_user_prompt(normalized_tickets: list[dict[str, Any]]) -> str:
    entries: list[str] = []
    for t in normalized_tickets:
        entries.append(
            f"ticket_id: {t['ticket_id']}\n"
            f"channel: {t['channel']}\n"
            f"{t['text_for_model']}"
        )
    return "Classify these tickets:\n\n" + "\n---\n".join(entries)


def _validate_prediction(
    pred: dict[str, Any], config: TriageConfig
) -> dict[str, Any] | None:
    """Return a cleaned prediction dict or None if fatally malformed."""
    try:
        ticket_id = pred["ticket_id"]
        category = pred.get("category", "other")
        priority = pred.get("priority", "normal")
        reason = pred.get("reason", "")
        reply = pred.get("suggested_reply", "")
        confidence = float(pred.get("confidence", 0.5))

        if category not in config.allowed_categories:
            category = "other"
        if priority not in config.allowed_priorities:
            priority = "normal"
        confidence = max(0.0, min(1.0, confidence))

        # Enforce max word count on reply
        words = reply.split()
        if len(words) > config.reply_style.max_words:
            reply = " ".join(words[: config.reply_style.max_words])

        return {
            "ticket_id": ticket_id,
            "category": category,
            "priority": priority,
            "reason": reason,
            "suggested_reply": reply,
            "confidence": confidence,
            "route_to": config.route_for(category),
        }
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Malformed prediction entry: %s — %s", pred, exc)
        return None


def _fallback_prediction(ticket_id: str, config: TriageConfig) -> dict[str, Any]:
    """Produce a safe fallback for a ticket the model failed to classify."""
    # Use last category/priority from config as safest fallback
    fallback_category = (
        "other" if "other" in config.allowed_categories
        else config.allowed_categories[-1]
    )
    fallback_priority = (
        "normal" if "normal" in config.allowed_priorities
        else config.allowed_priorities[-1]
    )
    return {
        "ticket_id": ticket_id,
        "category": fallback_category,
        "priority": fallback_priority,
        "reason": "LLM output missing or malformed; routed to manual review.",
        "suggested_reply": "Our team will review your request and get back to you shortly.",
        "confidence": 0.0,
        "route_to": config.route_for(fallback_category),
    }


def predict_triage(
    normalized_tickets: list[dict[str, Any]],
    config: TriageConfig,
    llm: LLMClient,
    output_path: Path,
    normalized_path: Path,
) -> list[dict[str, Any]]:
    """Run LLM triage prediction. Returns list of prediction dicts."""
    system_prompt = _build_system_prompt(config)
    user_prompt = _build_user_prompt(normalized_tickets)

    try:
        raw_response = llm.chat_json(
            stage="triage_prediction",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            input_artifacts=[str(normalized_path)],
            output_artifact=str(output_path),
        )
        raw_predictions: list[dict[str, Any]] = raw_response.get("predictions", [])
    except RuntimeError as exc:
        logger.error("LLM call failed: %s — all tickets will use fallback.", exc)
        raw_predictions = []

    # Index by ticket_id for lookup
    pred_map: dict[str, dict[str, Any]] = {}
    for pred in raw_predictions:
        validated = _validate_prediction(pred, config)
        if validated:
            pred_map[validated["ticket_id"]] = validated

    # Ensure every input ticket has a prediction (batch resilience)
    final_predictions: list[dict[str, Any]] = []
    for ticket in normalized_tickets:
        tid = ticket["ticket_id"]
        if tid in pred_map:
            final_predictions.append(pred_map[tid])
        else:
            logger.warning("Missing prediction for %s — using fallback.", tid)
            final_predictions.append(_fallback_prediction(tid, config))

    output_path.write_text(
        json.dumps(final_predictions, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return final_predictions
