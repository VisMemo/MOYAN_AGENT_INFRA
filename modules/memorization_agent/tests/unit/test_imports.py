from __future__ import annotations

def test_imports_smoke():
    # package
    import modules.memorization_agent as pkg  # noqa: F401

    # application layer
    from modules.memorization_agent.application import watcher, orchestrator, videograph_to_memory, config  # noqa: F401

    # domain layer
    from modules.memorization_agent.domain import models, routing  # noqa: F401

    # adapters
    from modules.memorization_agent.adapters import memory_adapter  # noqa: F401

    # ops package should exist for later copy-in
    import modules.memorization_agent.ops as ops  # noqa: F401

