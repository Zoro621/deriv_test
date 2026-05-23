"""Stage: Deterministic ticket normalization (no LLM)."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any


def _clean_text(text: str) -> str:
    """Normalize unicode, collapse whitespace, strip."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _build_text_for_model(subject: str, message: str) -> str:
    """Deterministically combine subject and message into LLM input text."""
    return f"[Subject]: {subject}\n[Message]: {message}"


def normalize_tickets(tickets_path: Path, output_path: Path) -> list[dict[str, Any]]:
    """Read raw tickets, produce normalized_tickets.json, return normalized list."""
    raw_tickets: list[dict[str, Any]] = json.loads(
        tickets_path.read_text(encoding="utf-8")
    )

    normalized: list[dict[str, Any]] = []
    for idx, ticket in enumerate(raw_tickets):
        if "ticket_id" not in ticket:
            raise ValueError(
                f"Ticket at index {idx} is missing required field 'ticket_id'. "
                f"Raw data: {json.dumps(ticket)[:200]}"
            )

        subject = _clean_text(ticket.get("subject", ""))
        message = _clean_text(ticket.get("message", ""))
        text_for_model = _build_text_for_model(subject, message)

        normalized.append(
            {
                "ticket_id": ticket["ticket_id"],
                "subject": subject,
                "message": message,
                "channel": ticket.get("channel", "unknown"),
                "created_at": ticket.get("created_at", ""),
                "text_for_model": text_for_model,
                "char_count": len(text_for_model),
            }
        )

    output_path.write_text(
        json.dumps(normalized, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return normalized
