from __future__ import annotations

import logging
import os

# Make sandbox-friendly
os.environ.setdefault("MPLCONFIGDIR", ".cache/mpl")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import pytest


class _Boom:
    def generate(self, messages, response_format=None) -> str:
        raise RuntimeError("boom")


def test_llm_provider_logs_error_and_degrades(caplog):
    from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider

    prov = M3StyleLLMProvider(adapter=_Boom())
    ctx = {"slice": {"frames": []}, "audio": {}}

    caplog.set_level(logging.ERROR)
    out = prov.generate_semantic_memories(ctx)
    assert out == []
    # check a structured error log exists
    logs = [rec for rec in caplog.records if rec.msg == "llm.semantic.error"]
    assert logs, "expected llm.semantic.error log record"
