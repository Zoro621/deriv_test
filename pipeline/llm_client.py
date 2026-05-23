"""OpenAI LLM client wrapper with call logging."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import OpenAI


class LLMClient:
    """Thin wrapper around OpenAI chat completions with JSONL logging."""

    def __init__(self, log_path: Path, model: str = "gpt-4o-mini"):
        self._client = OpenAI()
        self._model = model
        self._log_path = log_path
        # Truncate log for a clean run (idempotent re-runs)
        self._log_path.write_text("", encoding="utf-8")

    def chat_json(
        self,
        *,
        stage: str,
        system_prompt: str,
        user_prompt: str,
        input_artifacts: list[str],
        output_artifact: str,
    ) -> dict[str, Any]:
        """Send a chat request expecting JSON output, log the call, return parsed JSON."""
        prompt_hash = hashlib.sha256(
            (system_prompt + user_prompt).encode()
        ).hexdigest()[:16]

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
            )
        except Exception as exc:
            raise RuntimeError(
                f"OpenAI API call failed during stage '{stage}': {exc}"
            ) from exc

        content = response.choices[0].message.content or "{}"
        try:
            parsed: dict[str, Any] = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"LLM returned invalid JSON during stage '{stage}': {exc}\n"
                f"Raw content: {content[:500]}"
            ) from exc

        self._log_call(
            stage=stage,
            prompt_hash=prompt_hash,
            input_artifacts=input_artifacts,
            output_artifact=output_artifact,
        )

        return parsed

    def _log_call(
        self,
        *,
        stage: str,
        prompt_hash: str,
        input_artifacts: list[str],
        output_artifact: str,
    ) -> None:
        entry = {
            "stage": stage,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provider": "openai",
            "model": self._model,
            "prompt_hash": prompt_hash,
            "input_artifacts": input_artifacts,
            "output_artifact": output_artifact,
        }
        with open(self._log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
