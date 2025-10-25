from __future__ import annotations


def test_build_mode_policy_from_config_overrides_tail() -> None:
    from control_agent.config.loader import load_config, build_mode_policy_from_config

    cfg = load_config({
        "tail": {"tool_tail_history_n": 5},
        "mode_policy_overrides": {"tool": {"enable_concurrency": False}},
    })
    policy = build_mode_policy_from_config("tool", cfg)
    assert policy.tail_history_n == 5
    assert policy.enable_concurrency is False


def test_select_llm_profile_from_config() -> None:
    from control_agent.config.loader import load_config, select_llm_profile_from_config

    cfg = load_config({
        "llm_profiles": {
            "simple": {
                "model": "foo-mini",
                "temperature": 0.1,
                "max_output_tokens": 256,
                "response_format": "json",
                "tool_choice": "none"
            }
        }
    })
    prof = select_llm_profile_from_config("simple", cfg)
    assert prof.model == "foo-mini"
    assert prof.max_output_tokens == 256

