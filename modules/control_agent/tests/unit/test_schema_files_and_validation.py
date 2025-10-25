from __future__ import annotations


def test_file_based_schemas_are_loaded() -> None:
    from control_agent.contracts.registry import SchemaRegistry

    reg = SchemaRegistry.default()
    dev_schema = reg.get_schema("device_execute", "latest")
    mem_schema = reg.get_schema("memory_search", "latest")
    assert isinstance(dev_schema, dict) and dev_schema.get("title") == "device_execute"
    assert isinstance(mem_schema, dict) and mem_schema.get("title") == "memory_search"


def test_memory_search_validation_catches_type_and_additional() -> None:
    from control_agent.contracts.registry import SchemaRegistry

    reg = SchemaRegistry.default()
    bad = {"query": "hello", "topk": "ten", "foo": "bar"}
    try:
        reg.validate_memory_search(bad)
        assert False, "should raise"
    except ValueError as e:
        msg = str(e)
        assert "type mismatch" in msg or "additionalProperties" in msg

