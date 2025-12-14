from __future__ import annotations

import pytest

from modules.memorization_agent.application.services.speaker_tracks import (
    UNKNOWN_SPEAKER_TRACK_ID,
    infer_speaker_track_id,
)


@pytest.mark.unit
def test_infer_speaker_track_id_prefers_speaker_id():
    assert infer_speaker_track_id({"speaker_id": "spk_0", "voice_id": 3}) == "spk_0"


@pytest.mark.unit
def test_infer_speaker_track_id_uses_voice_id_as_fallback():
    assert infer_speaker_track_id({"voice_id": 3}) == "voice_3"
    assert infer_speaker_track_id({"voice_id": "7"}) == "voice_7"
    assert infer_speaker_track_id({"voice_id": "voice_9"}) == "voice_9"


@pytest.mark.unit
def test_infer_speaker_track_id_defaults_to_unknown():
    assert infer_speaker_track_id({}) == UNKNOWN_SPEAKER_TRACK_ID
    assert infer_speaker_track_id({"speaker_id": "   "}) == UNKNOWN_SPEAKER_TRACK_ID

