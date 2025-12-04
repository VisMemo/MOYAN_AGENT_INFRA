import json
import pathlib

import pytest

try:
    from jsonschema import validate
except Exception:  # pragma: no cover - optional dependency
    validate = None


@pytest.mark.skipif(validate is None, reason="jsonschema not available")
def test_pending_equiv_schema_round_trip():
    schema_path = pathlib.Path(__file__).resolve().parents[2] / "schemas" / "pending_equiv.schema.json"
    with open(schema_path, "r") as f:
        schema = json.load(f)

    instance = {
        "id": "pending_entity_0_to_entity_1",
        "entity_id": "entity_0",
        "candidate_id": "entity_1",
        "evidence_id": "voice-1",
        "confidence": 0.6,
    }

    validate(instance=instance, schema=schema)

    # extra property should fail validation
    bad_instance = {**instance, "unexpected": True}
    with pytest.raises(Exception):
        validate(instance=bad_instance, schema=schema)
