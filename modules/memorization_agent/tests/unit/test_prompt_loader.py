#!/usr/bin/env python3
"""
测试提示词模板加载器。
"""

from __future__ import annotations

import os
import tempfile
from modules.memorization_agent.application.prompt_loader import PromptLoader


def test_load_existing_prompt():
    """测试加载已存在的提示词模板。"""
    # 创建临时目录和提示词文件
    with tempfile.TemporaryDirectory() as tmpdir:
        prompt_file = os.path.join(tmpdir, "test_prompt.txt")
        with open(prompt_file, "w", encoding="utf-8") as f:
            f.write("This is a test prompt for {profile}")

        loader = PromptLoader(prompts_dir=tmpdir)
        prompt = loader.load_prompt("test_prompt")

        assert prompt == "This is a test prompt for {profile}"


def test_fallback_prompt():
    """测试fallback提示词。"""
    loader = PromptLoader(prompts_dir="/nonexistent")

    # 测试内置的profile
    equivalence_prompt = loader.load_prompt("equivalence_focus")
    assert "equivalence_focus" in equivalence_prompt
    assert "high-precision equivalence mapping" in equivalence_prompt

    rich_context_prompt = loader.load_prompt("rich_context")
    assert "rich_context" in rich_context_prompt
    assert "episodic" in rich_context_prompt

    strict_json_prompt = loader.load_prompt("strict_json")
    assert "strict_json" in strict_json_prompt
    assert "JSON" in strict_json_prompt


def test_unknown_profile_fallback():
    """测试未知profile回退到rich_context。"""
    loader = PromptLoader(prompts_dir="/nonexistent")
    prompt = loader.load_prompt("unknown_profile")

    # 应该回退到rich_context
    assert "rich_context" in prompt


def test_list_available_profiles():
    """测试列出可用的profile。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建一些提示词文件
        for profile in ["custom1", "custom2", "custom3"]:
            with open(os.path.join(tmpdir, f"{profile}.txt"), "w", encoding="utf-8") as f:
                f.write(f"Custom prompt for {profile}")

        loader = PromptLoader(prompts_dir=tmpdir)
        profiles = loader.list_available_profiles()

        assert "custom1" in profiles
        assert "custom2" in profiles
        assert "custom3" in profiles


def test_empty_prompt_file():
    """测试空提示词文件（应该回退到内置）。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建空文件
        prompt_file = os.path.join(tmpdir, "empty_prompt.txt")
        with open(prompt_file, "w", encoding="utf-8") as f:
            pass  # 空文件

        loader = PromptLoader(prompts_dir=tmpdir)
        prompt = loader.load_prompt("empty_prompt")

        # 应该回退到rich_context
        assert "rich_context" in prompt


def test_backwards_compatibility():
    """测试向后兼容性：直接调用load_prompt返回非空字符串。"""
    loader = PromptLoader()
    # 核心profile应该都有内容
    for profile in ["equivalence_focus", "rich_context", "strict_json"]:
        prompt = loader.load_prompt(profile)
        assert isinstance(prompt, str)
        assert len(prompt) > 0
        assert profile in prompt or prompt  # 至少不是空的


if __name__ == "__main__":
    test_load_existing_prompt()
    test_fallback_prompt()
    test_unknown_profile_fallback()
    test_list_available_profiles()
    test_empty_prompt_file()
    test_backwards_compatibility()
    print("✅ All prompt loader tests passed!")
