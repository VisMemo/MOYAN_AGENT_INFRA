from __future__ import annotations

from control_agent.application.context.sliding_window import SlidingWindow, WindowConfig


def test_sliding_window_token_budget_caps_older_messages() -> None:
    # Assume ~4 chars per token; 20 tokens ~ 80 chars available for older messages
    cfg = WindowConfig(
        budget_mode="tokens",
        max_tokens_budget=20,
        token_chars_per_token=4,
        preserve_last_k_full=1,
        min_compress_chars=40,
    )
    sw = SlidingWindow(config=cfg)

    long = "y" * 120
    msgs = [
        {"role": "user", "content": long},
        {"role": "assistant", "content": long},
        {"role": "user", "content": long},  # preserved
    ]

    import asyncio
    out = asyncio.get_event_loop().run_until_complete(sw.apply(msgs))

    # preserved last
    assert out[-1]["content"] == long
    # older (non-preserved) total content should be <= ~80 chars budget
    non_system = [m for m in out if m.get("role") != "system"]
    older = non_system[:-1]
    total_chars = sum(len(m.get("content", "")) for m in older)
    assert total_chars <= cfg.max_tokens_budget * cfg.token_chars_per_token

