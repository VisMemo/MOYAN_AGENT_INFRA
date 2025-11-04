#!/usr/bin/env python3
"""
测试统一配置管理器的配置优先级行为。
"""

from __future__ import annotations

import os
from modules.memorization_agent.application.config import ConfigManager


def test_config_priority_routing_ctx():
    """测试配置优先级：routing_ctx > yaml > json > env > default"""
    # 准备测试配置
    yaml_cfg = {
        "pipeline": {
            "streaming": {
                "fps": 1.0,
                "jpeg_quality_clip": 80
            },
            "fps": 0.5
        },
        "llm_semantic": {
            "max_concurrent": 15
        }
    }

    routing_ctx = {
        "fps": 30.0,  # 运行时覆盖
        "llm_semantic": {
            "max_concurrent": 20  # 嵌套配置覆盖
        }
    }

    cfg_manager = ConfigManager(cfg=yaml_cfg, routing_ctx=routing_ctx)

    # routing_ctx具有最高优先级
    assert cfg_manager.get_float("fps", 0.5) == 30.0

    # routing_ctx中的嵌套配置
    assert cfg_manager.get_int("llm_semantic.max_concurrent", 15) == 20

    # 回退到yaml配置
    assert cfg_manager.get_int("pipeline.streaming.jpeg_quality_clip", 90) == 80

    # 不存在的配置使用默认值
    assert cfg_manager.get_int("nonexistent.key", 99) == 99


def test_environment_variable_override():
    """测试环境变量覆盖配置"""
    yaml_cfg = {
        "pipeline": {
            "streaming": {
                "fps": 1.0
            }
        }
    }

    # 设置环境变量
    os.environ["MEMA_PIPELINE_STREAMING_FPS"] = "25.0"

    try:
        cfg_manager = ConfigManager(cfg=yaml_cfg)

        # 环境变量具有高优先级
        assert cfg_manager.get_float("pipeline.streaming.fps", 1.0) == 25.0
    finally:
        # 清理环境变量
        os.environ.pop("MEMA_PIPELINE_STREAMING_FPS", None)


def test_type_safe_getters():
    """测试类型安全的方法"""
    yaml_cfg = {
        "pipeline": {
            "streaming": {
                "fps": 0.5,
                "jpeg_quality_clip": "80"  # 字符串形式
            },
            "enable_diarization": "true"  # 字符串形式的布尔值
        }
    }

    cfg_manager = ConfigManager(cfg=yaml_cfg)

    # get_float: 自动类型转换
    assert cfg_manager.get_float("pipeline.streaming.fps", 1.0) == 0.5
    assert cfg_manager.get_float("pipeline.streaming.jpeg_quality_clip", 100) == 80.0

    # get_bool: 自动布尔转换
    assert cfg_manager.get_bool("pipeline.enable_diarization", False) is True

    # get_str: 字符串转换
    assert cfg_manager.get_str("pipeline.streaming.fps", "") == "0.5"

    # get_int: 整数转换
    assert cfg_manager.get_int("pipeline.streaming.jpeg_quality_clip", 100) == 80


def test_missing_config_returns_default():
    """测试缺失配置返回默认值"""
    yaml_cfg = {}
    cfg_manager = ConfigManager(cfg=yaml_cfg)

    assert cfg_manager.get_float("pipeline.fps", 5.0) == 5.0
    assert cfg_manager.get_int("pipeline.max_retries", 3) == 3
    assert cfg_manager.get_bool("pipeline.enable", False) is False
    assert cfg_manager.get_str("pipeline.name", "default") == "default"
    assert cfg_manager.get_list("pipeline.tags", []) == []


def test_list_config_parsing():
    """测试列表配置解析"""
    yaml_cfg = {
        "pipeline": {
            "tags": "tag1,tag2,tag3"
        }
    }

    os.environ["MEMA_PIPELINE_EXTRA_TAGS"] = "extra1,extra2"

    try:
        cfg_manager = ConfigManager(cfg=yaml_cfg)

        # 字符串自动分割为列表
        assert cfg_manager.get_list("pipeline.tags", []) == ["tag1", "tag2", "tag3"]

        # 环境变量也是列表
        assert cfg_manager.get_list("pipeline.extra_tags", []) == ["extra1", "extra2"]
    finally:
        os.environ.pop("MEMA_PIPELINE_EXTRA_TAGS", None)


if __name__ == "__main__":
    test_config_priority_routing_ctx()
    test_environment_variable_override()
    test_type_safe_getters()
    test_missing_config_returns_default()
    test_list_config_parsing()
    print("✅ All config manager tests passed!")
