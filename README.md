# Support-Triage Pipeline

A replayable pipeline that reads customer support tickets, classifies them into controlled labels, detects urgency, drafts suggested replies, supports human review, and produces a final queue summary.

## Quick Start

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure API key
cp .env.example .env
# Edit .env and add your OpenAI API key

# 4. Run the pipeline
python run_pipeline.py

# 5. Validate artifacts (standalone)
python validate.py
```

## Pipeline Stages

```
INIT
 → INPUTS_LOADED
 → TICKETS_NORMALIZED
 → TRIAGE_PREDICTED
 → HUMAN_REVIEW_COMPLETE
 → FINAL_QUEUE_GENERATED
 → VALIDATION_COMPLETE
 → RESULTS_FINALISED
```

## Input Files

- **`tickets.json`** — Array of support tickets to process.
- **`triage_config.json`** — Controls allowed categories, priorities, routing rules, and reply style.

The evaluator may replace these with equivalent fixtures.

## Generated Artifacts

| File | Description |
|------|-------------|
| `normalized_tickets.json` | Deterministically normalized tickets (pre-LLM) |
| `triage_predictions.json` | LLM-generated category, priority, reply, confidence |
| `review_overrides.json` | Human overrides log |
| `final_queue.json` | Post-review final routing queue |
| `queue_summary.md` | Markdown summary with counts and breakdowns |
| `escalations.json` | Tickets flagged for manual escalation |
| `llm_calls.jsonl` | Full log of LLM API calls |
| `pipeline_state.json` | Pipeline stage execution trace |
| `validation_report.json` | Validation results |

## Human Review

During the pipeline run, you'll see a summary of predictions and a prompt:

```
Enter any overrides as: ticket_id,category,priority
Press Enter on an empty line when done.
```

Override examples:
```
T-1001,account_access,high
T-1003,other,low
```

Press Enter without input to accept all predictions.

## Options

```
python run_pipeline.py --model gpt-4o-mini  # default
python run_pipeline.py --root /path/to/project
```

## Validation

```bash
python validate.py
```

Checks: artifact existence, JSON validity, label constraints, route consistency, override application, reply word limits, and pipeline ordering.

## Architecture

```
pipeline/
├── __init__.py
├── state.py       # Stage state machine
├── config.py      # Config loader + path management
├── llm_client.py  # OpenAI wrapper + call logging
├── normalize.py   # Deterministic normalization
├── triage.py      # LLM prediction + batch resilience
├── review.py      # Interactive human review
└── finalize.py    # Final queue, summary, escalations
```

## Technical Constraints Met

- Inputs read from disk (not hardcoded)
- Normalization is pure deterministic code (no LLM)
- Labels constrained by config
- Routing derived from config rules (not model)
- Human review is interactive and affects downstream outputs
- Batch resilience: malformed LLM output falls back to `other` / `manual_review_queue`
- All artifacts reproducible from clean run
