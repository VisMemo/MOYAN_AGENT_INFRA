from __future__ import annotations

import tempfile
import os
import textwrap
from pathlib import Path

from modules.memorization_agent.application.config_validation import validate_config_file, validate_config_dict


def test_profiles_are_valid(config_dir):
    ok_dev, errs_dev = validate_config_file(str(config_dir / "profile.dev.yaml"))
    ok_prod, errs_prod = validate_config_file(str(config_dir / "profile.prod.yaml"))
    assert ok_dev, f"dev profile invalid: {errs_dev}"
    assert ok_prod, f"prod profile invalid: {errs_prod}"


def test_invalid_unknown_key_detected():
    y = textwrap.dedent(
        """
        pipeline:
          llm_semantic:
            enable: true
            bogus: 1
        memory:
          mode: local
        """
    )
    with tempfile.NamedTemporaryFile("w+", suffix=".yaml", delete=False) as f:
        f.write(y)
        f.flush()
        path = f.name
    try:
        ok, errs = validate_config_file(path)
        assert not ok
        assert any("unknown_key: pipeline.llm_semantic.bogus" in e for e in errs)
    finally:
        os.unlink(path)


def test_http_mode_requires_base_url():
    cfg = {
        "memory": {"mode": "http"},
        "pipeline": {},
    }
    ok, errs = validate_config_dict(cfg)
    assert not ok
    assert any("missing_required: memory.base_url" in e for e in errs)


def test_type_mismatch_detected():
    y = textwrap.dedent(
        """
        pipeline:
          concurrency: "two"
        memory:
          mode: local
        """
    )
    with tempfile.NamedTemporaryFile("w+", suffix=".yaml", delete=False) as f:
        f.write(y)
        f.flush()
        path = f.name
    try:
        ok, errs = validate_config_file(path)
        assert not ok
        assert any("type_mismatch: pipeline.concurrency" in e for e in errs)
    finally:
        os.unlink(path)

