from __future__ import annotations

def test_memory_public_api_imports():
    from modules import memory as mem

    # Contracts
    assert hasattr(mem, "MemoryEntry")
    assert hasattr(mem, "Edge")
    assert hasattr(mem, "SearchFilters")
    # Service & factory
    assert hasattr(mem, "MemoryService")
    assert hasattr(mem, "create_service")

def test_memorization_agent_public_api_imports():
    from modules import memorization_agent as mema

    assert hasattr(mema, "Orchestrator")
    assert hasattr(mema, "OrchestratorConfig")
    # Steps
    assert hasattr(mema, "step_probe")
    assert hasattr(mema, "step_write_memory")

