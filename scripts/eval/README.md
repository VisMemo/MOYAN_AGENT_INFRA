Evaluation quickstart

Dataset
- JSONL format, one object per line with keys:
  - query: user text
  - gold_ids: list of ground-truth memory entry IDs

Example
  scripts/eval/datasets/sample.jsonl

Run
- Single evaluation:
  scripts/eval/evaluate_search.py scripts/eval/datasets/sample.jsonl --topk 5

- Scan common weight grids and write report:
  scripts/eval/evaluate_search.py scripts/eval/datasets/sample.jsonl --scan --grid default --out .artifacts/eval_report.json

Hot-update modality weights (at runtime)
- GET  /config/search/modality_weights
- POST /config/search/modality_weights {"weights": {"text":1.0, "clip_image":0.85}}

Notes
- Ensure Memory API is running on http://127.0.0.1:8000 or provide --base-url accordingly.

