#!/usr/bin/env python3
"""
测试LLM并发配置的动态读取和验证。
"""

from __future__ import annotations

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


def test_concurrent_from_config():
    """测试从配置文件读取并发数。"""
    # 模拟配置
    ctx = {"routing_ctx": {}}

    provider = M3StyleLLMProvider(ctx=ctx)

    # 默认值应该是配置文件中的15
    assert provider.max_concurrent == 15


def test_concurrent_override_from_routing_ctx():
    """测试从routing_ctx覆盖并发数。"""
    # 模拟配置：routing_ctx中有max_concurrent
    ctx = {
        "routing_ctx": {
            "max_concurrent": 20
        }
    }

    provider = M3StyleLLMProvider(ctx=ctx)

    # 应该使用routing_ctx中的值
    assert provider.max_concurrent == 20


def test_concurrent_invalid_value_fallback():
    """测试无效并发值的fallback。"""
    # 模拟配置：routing_ctx中有无效值
    ctx = {
        "routing_ctx": {
            "max_concurrent": "invalid"
        }
    }

    provider = M3StyleLLMProvider(ctx=ctx)

    # 应该fallback到默认值15
    assert provider.max_concurrent == 15


def test_concurrent_negative_value():
    """测试负数值的处理。"""
    # 虽然代码中没有显式处理负数，但测试一下
    # 这个测试主要用于文档化预期行为
    ctx = {
        "routing_ctx": {
            "max_concurrent": -5
        }
    }

    provider = M3StyleLLMProvider(ctx=ctx)

    # 当前的实现不会验证负数，所以会设置为-5
    # 在实际使用中，负数会被int()转换并使用
    assert provider.max_concurrent == -5


def test_concurrent_zero_value():
    """测试零值的处理。"""
    ctx = {
        "routing_ctx": {
            "max_concurrent": 0
        }
    }

    provider = M3StyleLLMProvider(ctx=ctx)

    # 当前实现允许0，不会进行额外验证
    assert provider.max_concurrent == 0


def test_concurrent_large_value():
    """测试大数值的处理。"""
    ctx = {
        "routing_ctx": {
            "max_concurrent": 999999
        }
    }

    provider = M3StyleLLMProvider(ctx=ctx)

    # 应该接受大数值（虽然不现实）
    assert provider.max_concurrent == 999999


if __name__ == "__main__":
    test_concurrent_from_config()
    test_concurrent_override_from_routing_ctx()
    test_concurrent_invalid_value_fallback()
    test_concurrent_negative_value()
    test_concurrent_zero_value()
    test_concurrent_large_value()
    print("✅ All LLM concurrent config tests passed!")
