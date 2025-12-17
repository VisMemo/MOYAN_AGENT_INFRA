from __future__ import annotations

from modules.memorization_agent.domain.stable_ids import (
    stable_hash_id,
    stable_voice_evidence_id,
)


def test_stable_hash_id_distinguishes_none_and_empty_string():
    a = stable_hash_id("x", "a", None)
    b = stable_hash_id("x", "a", "")
    assert a != b


def test_stable_voice_evidence_id_distinguishes_text_none_and_empty():
    base = dict(
        source_id="s",
        segment_id=None,
        speaker_id="spk",
        t_start=1.0,
        t_end=2.0,
    )
    a = stable_voice_evidence_id(**base, text=None)
    b = stable_voice_evidence_id(**base, text="")
    assert a != b

