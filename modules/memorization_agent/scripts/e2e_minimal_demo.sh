#!/usr/bin/env bash
set -euo pipefail

CFG=${1:-MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml}
VIDEO=${2:-/path/to/video.mp4}

echo "Validating config: $CFG"
python -m modules.memorization_agent.scripts.mema_validate_config --config "$CFG"

echo "Running E2E demo for $VIDEO ..."
python -m modules.memorization_agent.scripts.e2e_minimal_demo "$VIDEO" --config "$CFG" --summary-out .artifacts/mema_summary.json

echo "Done. Summary at .artifacts/mema_summary.json"

