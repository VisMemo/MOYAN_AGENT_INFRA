"""
测试Context持久化功能
"""
import pytest
import os
import tempfile
import shutil
from modules.memorization_agent.application.context_persistence import (
    ContextPersistence,
    save_context,
    load_context,
)


@pytest.fixture
def temp_dir():
    """创建临时目录用于测试"""
    temp = tempfile.mkdtemp()
    yield temp
    shutil.rmtree(temp, ignore_errors=True)


@pytest.fixture
def sample_ctx():
    """创建示例上下文"""
    return {
        "video_path": "/test/video.mp4",
        "trace_id": "test-trace-123",
        "routing_ctx": {
            "user_id": "test_user",
            "enable_llm_semantic": True,
        },
        "semantic_memories": [
            "场景中有一个人在说话",
            "背景是办公室环境",
        ],
        "stats": {
            "step_probe": {"latency_ms": 100},
            "step_slice": {"latency_ms": 2000},
        },
        "vg": {
            "nodes": {1: {"type": "episodic", "metadata": {}}},
            "edges": {(1, 2): 1.0},
        },
    }


def test_save_and_load_pickle(temp_dir, sample_ctx):
    """测试Pickle格式的保存和加载"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 保存
    save_path = persister.save(sample_ctx, name="test_ctx", format="pickle")
    assert os.path.exists(os.path.join(temp_dir, "test_ctx", "context.pkl"))
    assert os.path.exists(os.path.join(temp_dir, "test_ctx", "metadata.json"))
    
    # 加载
    loaded_ctx = persister.load("test_ctx", format="pickle", restore_vg=False)
    assert loaded_ctx["video_path"] == sample_ctx["video_path"]
    assert loaded_ctx["trace_id"] == sample_ctx["trace_id"]
    assert len(loaded_ctx["semantic_memories"]) == 2


def test_save_and_load_json(temp_dir, sample_ctx):
    """测试JSON格式的保存和加载"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 保存
    persister.save(sample_ctx, name="test_json", format="json")
    assert os.path.exists(os.path.join(temp_dir, "test_json", "context.json"))
    
    # 加载
    loaded_ctx = persister.load("test_json", format="json", restore_vg=False)
    assert loaded_ctx["video_path"] == sample_ctx["video_path"]


def test_auto_naming(temp_dir, sample_ctx):
    """测试自动命名（基于video_path的hash）"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 不指定name，自动生成
    save_path = persister.save(sample_ctx)
    
    # 验证目录已创建
    expected_hash = persister._hash_path("/test/video.mp4")
    assert os.path.exists(os.path.join(temp_dir, expected_hash))


def test_list_contexts(temp_dir, sample_ctx):
    """测试列出所有上下文"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 保存多个上下文
    persister.save(sample_ctx, name="ctx1")
    persister.save({**sample_ctx, "video_path": "/test/video2.mp4"}, name="ctx2")
    
    # 列出
    contexts = persister.list_contexts()
    assert len(contexts) == 2
    assert any(c["name"] == "ctx1" for c in contexts)
    assert any(c["name"] == "ctx2" for c in contexts)


def test_delete_context(temp_dir, sample_ctx):
    """测试删除上下文"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 保存
    persister.save(sample_ctx, name="to_delete")
    assert os.path.exists(os.path.join(temp_dir, "to_delete"))
    
    # 删除
    result = persister.delete("to_delete")
    assert result is True
    assert not os.path.exists(os.path.join(temp_dir, "to_delete"))
    
    # 删除不存在的上下文
    result = persister.delete("nonexistent")
    assert result is False


def test_exclude_keys(temp_dir, sample_ctx):
    """测试排除特定键"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 排除stats键
    persister.save(sample_ctx, name="excluded", exclude_keys=["stats"])
    
    # 加载并验证stats不存在
    loaded_ctx = persister.load("excluded", restore_vg=False)
    assert "stats" not in loaded_ctx
    assert "semantic_memories" in loaded_ctx


def test_include_keys(temp_dir, sample_ctx):
    """测试仅包含特定键"""
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 仅保存video_path和semantic_memories
    persister.save(
        sample_ctx,
        name="included",
        include_keys=["video_path", "semantic_memories"]
    )
    
    # 加载并验证
    loaded_ctx = persister.load("included", restore_vg=False)
    assert "video_path" in loaded_ctx
    assert "semantic_memories" in loaded_ctx
    assert "stats" not in loaded_ctx
    assert "routing_ctx" not in loaded_ctx


def test_convenience_functions(temp_dir, sample_ctx):
    """测试便捷函数"""
    # 保存
    save_path = save_context(sample_ctx, name="convenience", base_dir=temp_dir)
    assert os.path.exists(save_path)
    
    # 加载
    loaded_ctx = load_context("convenience", base_dir=temp_dir)
    assert loaded_ctx["video_path"] == sample_ctx["video_path"]


def test_videograph_serialization(temp_dir):
    """测试VideoGraph对象的序列化和反序列化"""
    from modules.memorization_agent.ops import videograph as vg_mod
    
    # 创建真实的VideoGraph对象
    vg = vg_mod.VideoGraph()
    vg.add_episodic_node({"contents": ["test episode"]})
    vg.add_semantic_node({"contents": ["test semantic"]})
    
    ctx = {
        "video_path": "/test/vg_test.mp4",
        "vg": vg,
    }
    
    persister = ContextPersistence(base_dir=temp_dir)
    
    # 保存
    persister.save(ctx, name="vg_test")
    
    # 加载（带VideoGraph恢复）
    loaded_ctx = persister.load("vg_test", restore_vg=True)
    
    # 验证VideoGraph对象
    loaded_vg = loaded_ctx["vg"]
    assert hasattr(loaded_vg, "nodes")
    assert hasattr(loaded_vg, "edges")
    assert len(loaded_vg.nodes) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])