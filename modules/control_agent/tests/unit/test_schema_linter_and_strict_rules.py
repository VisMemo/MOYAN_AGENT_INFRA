from __future__ import annotations

import sys
import pytest


def test_schema_linter_passes_current_tree() -> None:
    from control_agent.contracts.linter import lint_all_schemas
    from pathlib import Path

    root = Path(__file__).resolve().parents[4] / "MOYAN_Agent_Infra" / "modules" / "control_agent"
    issues = lint_all_schemas(root)
    assert issues == [], "Schema linter issues: " + ", ".join(f"{i.path}: {i.message}" for i in issues)


@pytest.mark.skipif('jsonschema' not in sys.modules and __import__('importlib').util.find_spec('jsonschema') is None, reason='jsonschema not installed')
def test_strict_rules_v1_2_with_jsonschema() -> None:
    import json
    from control_agent.contracts.registry import SchemaRegistry

    reg = SchemaRegistry.default()
    schema = reg.get_schema("device_execute", "latest")
    # should be v1.2 now
    assert schema.get("title") == "device_execute"

    good = {"action_id": "a1", "name": "turn_on", "target": "light.living_room", "params": {}, "timeout_ms": 2000}
    # invalid target pattern
    bad_target = {"action_id": "a1", "name": "turn_on", "target": "light-1", "params": {}, "timeout_ms": 2000}
    # invalid name enum
    bad_name = {"action_id": "a1", "name": "start", "target": "light.living_room", "params": {}, "timeout_ms": 2000}

    # should pass
    reg.validate_device_action(__obj_from_dict(good))
    # should fail
    with pytest.raises(ValueError):
        reg.validate_device_action(__obj_from_dict(bad_target))
    with pytest.raises(ValueError):
        reg.validate_device_action(__obj_from_dict(bad_name))


def __obj_from_dict(d):
    # Create a lightweight object with attributes like Action for validator mapping
    class Obj:
        pass
    o = Obj()
    for k, v in d.items():
        setattr(o, k, v)
    return o

