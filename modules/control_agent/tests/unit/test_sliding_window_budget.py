from __future__ import annotations

from control_agent.application.context.sliding_window import SlidingWindow, WindowConfig


def test_sliding_window_budget_compresses_and_adds_notice() -> None:
    cfg = WindowConfig(
        max_text_chars=100,
        preserve_last_k_full=1,
        min_compress_chars=40,
        add_truncation_notice=True,
    )
    sw = SlidingWindow(config=cfg)

    long = "x" * 80
    # 4 older + 1 newest (preserved)
    msgs = [
        {"role": "user", "content": long},
        {"role": "assistant", "content": long},
        {"role": "user", "content": long},
        {"role": "assistant", "content": long},
        {"role": "user", "content": long},  # preserved
    ]

    import asyncio

    out = asyncio.get_event_loop().run_until_complete(sw.apply(msgs))

    # Last message preserved
    assert out[-1]["content"] == long
    # First element should be a truncation notice system message
    assert out[0]["role"] == "system"
    assert "history truncated" in out[0]["content"]
    # Budget respected for older (non-preserved) messages (approx by chars)
    non_system = [m for m in out if m.get("role") != "system"]
    older = non_system[:-1]
    total_chars = sum(len(m.get("content", "")) for m in older)
    assert total_chars <= cfg.max_text_chars

