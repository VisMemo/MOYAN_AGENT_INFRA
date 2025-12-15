from __future__ import annotations

import logging
from unittest.mock import patch

import pytest

from modules.memorization_agent.application.services.semantic_linker import build_executed_edges
from modules.memorization_agent.application.services.routing import _parse_fps


class BadMetadataNode:
    """Node with problematic metadata that raises exceptions."""

    def __init__(self, exc_type: type[Exception]):
        self._exc_type = exc_type

    @property
    def metadata(self):
        raise self._exc_type("Simulated metadata access error")


class TypeErrorMetadataNode:
    """Node that raises TypeError when converting metadata to dict."""

    @property
    def metadata(self):
        # Simulate a metadata that can't be converted to dict
        return object()  # Can't be converted to dict, will raise TypeError


def test_build_executed_edges_handles_type_error_gracefully():
    """Verify that TypeError in metadata conversion is logged and skipped."""
    nodes = [(1, TypeErrorMetadataNode())]
    device_to_entry_id = {}
    node_id_to_entry_id = {}

    with patch("modules.memorization_agent.application.services.semantic_linker._logger") as mock_logger:
        edges = build_executed_edges(
            nodes=nodes, device_to_entry_id=device_to_entry_id, node_id_to_entry_id=node_id_to_entry_id
        )
        assert edges == []
        # Verify debug log was called for expected exceptions
        mock_logger.debug.assert_called()


def test_build_executed_edges_returns_empty_for_no_matching_devices():
    """Verify that function returns empty list when no devices match."""
    class NormalNode:
        @property
        def metadata(self):
            return {"device": "unknown_device"}

    nodes = [(1, NormalNode())]
    device_to_entry_id = {}  # No matching device
    node_id_to_entry_id = {1: "entry_1"}

    edges = build_executed_edges(
        nodes=nodes, device_to_entry_id=device_to_entry_id, node_id_to_entry_id=node_id_to_entry_id
    )
    assert edges == []


def test_parse_fps_handles_invalid_input_with_warning():
    """Verify that invalid FPS input triggers warning and returns default."""
    with patch("modules.memorization_agent.application.services.routing._logger") as mock_logger:
        result = _parse_fps("not_a_number")
        assert result == 5.0
        mock_logger.warning.assert_called_once()
        call_args = mock_logger.warning.call_args
        assert "conversion_failed" in str(call_args)


def test_parse_fps_handles_negative_value_with_warning():
    """Verify that negative FPS triggers warning and returns default."""
    with patch("modules.memorization_agent.application.services.routing._logger") as mock_logger:
        result = _parse_fps(-1.0)
        assert result == 5.0
        mock_logger.warning.assert_called_once()
        call_args = mock_logger.warning.call_args
        assert "invalid_positive_value" in str(call_args)


def test_parse_fps_accepts_valid_input():
    """Verify that valid FPS input is parsed correctly."""
    assert _parse_fps(30.0) == 30.0
    assert _parse_fps("24") == 24.0
    assert _parse_fps(15.5) == 15.5

