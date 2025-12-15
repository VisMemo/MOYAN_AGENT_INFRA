"""Replay helper to validate graph-builder artifacts offline."""

import argparse
import json
from pathlib import Path

from modules.memory.contracts.graph_models import GraphUpsertRequest


def load_graph_payload(path: str | Path) -> GraphUpsertRequest:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return GraphUpsertRequest.model_validate(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay graph-builder artifacts")
    parser.add_argument("artifact", help="Path to graph_upsert_request.json artifact")
    args = parser.parse_args(argv)
    req = load_graph_payload(args.artifact)
    print(json.dumps(req.model_dump(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
