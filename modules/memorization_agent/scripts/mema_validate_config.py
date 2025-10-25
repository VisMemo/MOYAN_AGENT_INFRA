from __future__ import annotations

import argparse
from modules.memorization_agent.application.config_validation import validate_config_file


def main():
    ap = argparse.ArgumentParser(description="Validate memorization.config.yaml")
    ap.add_argument("--config", required=True, help="Path to YAML config")
    args = ap.parse_args()

    ok, errors = validate_config_file(args.config)
    if ok:
        print("OK: config valid")
        return 0
    print("ERROR: invalid config")
    for e in errors:
        print(" -", e)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

