from __future__ import annotations


class MemorizationError(Exception):
    """Base exception for Memorization Agent application layer."""


class SlicingError(MemorizationError):
    """Raised when video slicing/extraction fails with no viable fallback."""


class VisionProcessingError(MemorizationError):
    """Raised when vision operator fails without safe degradation path."""


class AudioProcessingError(MemorizationError):
    """Raised when audio/diarization processing fails without safe fallback."""


class LLMSemanticError(MemorizationError):
    """Raised when LLM semantic provider fails unexpectedly."""


class AdapterError(MemorizationError):
    """Raised when adapter layer operations fail (IO, network, external service)."""

