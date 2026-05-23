#!/usr/bin/env python3
"""
Support-Triage Pipeline — Main Entrypoint

Stages:
  INIT → INPUTS_LOADED → TICKETS_NORMALIZED → TRIAGE_PREDICTED →
  HUMAN_REVIEW_COMPLETE → FINAL_QUEUE_GENERATED → VALIDATION_COMPLETE →
  RESULTS_FINALISED

Usage:
  python run_pipeline.py [--root DIR] [--model MODEL]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from pipeline.config import Paths, TriageConfig
from pipeline.finalize import generate_final_queue
from pipeline.llm_client import LLMClient
from pipeline.normalize import normalize_tickets
from pipeline.review import run_human_review
from pipeline.state import PipelineState, Stage
from pipeline.triage import predict_triage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pipeline")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run support-triage pipeline.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Project root directory containing input files.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gpt-4o-mini",
        help="OpenAI model to use for triage prediction.",
    )
    args = parser.parse_args()

    root: Path = args.root.resolve()
    load_dotenv(root / ".env")

    paths = Paths(root=root)
    state = PipelineState(paths.pipeline_state)

    # --- Stage 1: Load inputs ---
    logger.info("Loading inputs...")
    if not paths.tickets.exists():
        sys.exit(f"ERROR: {paths.tickets} not found.")
    if not paths.triage_config.exists():
        sys.exit(f"ERROR: {paths.triage_config} not found.")

    config = TriageConfig.from_file(paths.triage_config)
    state.advance(Stage.INPUTS_LOADED)
    logger.info("Inputs loaded. Categories: %s", config.allowed_categories)

    # --- Stage 2: Normalize tickets (deterministic, no LLM) ---
    logger.info("Normalizing tickets...")
    normalized = normalize_tickets(paths.tickets, paths.normalized_tickets)
    state.advance(Stage.TICKETS_NORMALIZED)
    logger.info("Normalized %d tickets → %s", len(normalized), paths.normalized_tickets.name)

    # --- Stage 3: LLM triage prediction ---
    logger.info("Running LLM triage prediction (model=%s)...", args.model)
    llm = LLMClient(log_path=paths.llm_calls, model=args.model)
    predictions = predict_triage(
        normalized_tickets=normalized,
        config=config,
        llm=llm,
        output_path=paths.triage_predictions,
        normalized_path=paths.normalized_tickets,
    )
    state.advance(Stage.TRIAGE_PREDICTED)
    logger.info("Predictions saved → %s", paths.triage_predictions.name)

    # --- Stage 4: Human review checkpoint ---
    logger.info("Entering human review...")
    predictions, overrides = run_human_review(
        predictions=predictions,
        config=config,
        output_path=paths.review_overrides,
    )
    state.advance(Stage.HUMAN_REVIEW_COMPLETE)
    logger.info("Review complete. %d override(s) recorded.", len(overrides))

    # --- Stage 5: Generate final queue ---
    logger.info("Generating final queue and summary...")
    generate_final_queue(
        predictions=predictions,
        overrides=overrides,
        config=config,
        queue_path=paths.final_queue,
        summary_path=paths.queue_summary,
        escalations_path=paths.escalations,
    )
    state.advance(Stage.FINAL_QUEUE_GENERATED)
    logger.info("Final queue → %s", paths.final_queue.name)
    logger.info("Summary → %s", paths.queue_summary.name)
    logger.info("Escalations → %s", paths.escalations.name)

    # --- Stage 6: Validation ---
    logger.info("Running inline validation...")
    from validate import run_validation

    validation_ok = run_validation(root, quiet=False)
    state.advance(Stage.VALIDATION_COMPLETE)

    # --- Stage 7: Finalise ---
    state.advance(Stage.RESULTS_FINALISED)
    if validation_ok:
        logger.info("Pipeline complete — all validations passed.")
    else:
        logger.warning("Pipeline complete — some validation checks failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
