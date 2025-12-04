"""Adapters to external services (Memory SDK, HTTP, media probing)."""

from modules.memorization_agent.adapters.audio_extractor import AudioExtractor, AudioExtractionResult
from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter
from modules.memorization_agent.adapters.media_probe import (
    BackboneEdge,
    MediaBackbone,
    MediaProbeAdapter,
    MediaSegmentRecord,
)
from modules.memorization_agent.adapters.vision_extractor import (
    VisionExtractor,
    VisionExtractionResult,
)

__all__ = [
    "AudioExtractor",
    "AudioExtractionResult",
    "BackboneEdge",
    "MediaBackbone",
    "MediaProbeAdapter",
    "MediaSegmentRecord",
    "MemoryAdapter",
    "VisionExtractor",
    "VisionExtractionResult",
]

