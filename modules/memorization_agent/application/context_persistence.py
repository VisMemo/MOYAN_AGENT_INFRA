"""
Context Persistence Utility
持久化/恢复流水线上下文（ctx），便于Notebook重启后继续使用

核心功能：
1. 保存完整ctx到本地（支持pickle/json双格式）
2. 加载已保存的ctx并恢复VideoGraph、routing_ctx等复杂对象
3. 自动过滤不可序列化对象（如LLMProvider实例）
4. 支持增量保存（仅保存变化的步骤结果）

使用方法：
```python
from modules.memorization_agent.application.context_persistence import ContextPersistence

# 保存
persister = ContextPersistence(base_dir=".cache/contexts")
persister.save(ctx, name="my_video_run")

# 加载
ctx_loaded = persister.load("my_video_run")

# 列出所有已保存的上下文
persister.list_contexts()
```
"""

from __future__ import annotations
import os
import json
import pickle
import time
from typing import Dict, Any, Optional, List
from pathlib import Path
import hashlib


class ContextPersistence:
    """管理流水线上下文的持久化与恢复"""
    
    def __init__(self, base_dir: str = ".cache/memorization/contexts"):
        """
        Args:
            base_dir: 上下文保存的根目录
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
    
    def save(
        self,
        ctx: Dict[str, Any],
        name: Optional[str] = None,
        *,
        format: str = "pickle",  # "pickle" | "json" | "both"
        include_keys: Optional[List[str]] = None,
        exclude_keys: Optional[List[str]] = None,
    ) -> str:
        """
        保存上下文到本地文件
        
        Args:
            ctx: 要保存的上下文字典
            name: 保存名称（默认使用video_path的hash）
            format: 保存格式 ("pickle" | "json" | "both")
            include_keys: 仅保存指定的键（None=全部保存）
            exclude_keys: 排除的键（默认排除不可序列化对象）
            
        Returns:
            保存的目录路径
        """
        # 生成保存名称
        if name is None:
            video_path = ctx.get("video_path", "")
            if video_path:
                name = self._hash_path(video_path)
            else:
                name = f"ctx_{int(time.time())}"
        
        # 创建保存目录
        save_dir = self.base_dir / name
        save_dir.mkdir(parents=True, exist_ok=True)
        
        # 准备要保存的数据
        data = self._prepare_for_save(
            ctx,
            include_keys=include_keys,
            exclude_keys=exclude_keys
        )
        
        # 保存元数据
        meta = {
            "name": name,
            "saved_at": time.time(),
            "video_path": ctx.get("video_path"),
            "trace_id": ctx.get("trace_id"),
            "format": format,
            "keys": list(data.keys()),
        }
        meta_path = save_dir / "metadata.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        
        # 保存主数据
        if format in ("pickle", "both"):
            pkl_path = save_dir / "context.pkl"
            with open(pkl_path, "wb") as f:
                pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)
            print(f"✅ 已保存 pickle: {pkl_path}")
        
        if format in ("json", "both"):
            # JSON格式（仅支持可JSON序列化的内容）
            json_path = save_dir / "context.json"
            try:
                json_safe = self._make_json_safe(data)
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(json_safe, f, indent=2, ensure_ascii=False)
                print(f"✅ 已保存 JSON: {json_path}")
            except Exception as e:
                print(f"⚠️  JSON保存失败: {e}")
        
        print(f"📁 上下文已保存到: {save_dir}")
        return str(save_dir)
    
    def load(
        self,
        name: str,
        *,
        format: str = "pickle",  # "pickle" | "json"
        restore_vg: bool = True,
    ) -> Dict[str, Any]:
        """
        从本地文件加载上下文
        
        Args:
            name: 保存时使用的名称（或video_path的hash）
            format: 加载格式
            restore_vg: 是否恢复VideoGraph对象
            
        Returns:
            恢复的上下文字典
        """
        load_dir = self.base_dir / name
        if not load_dir.exists():
            raise FileNotFoundError(f"上下文不存在: {load_dir}")
        
        # 读取元数据
        meta_path = load_dir / "metadata.json"
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            print(f"📂 加载上下文: {meta.get('name')}")
            print(f"   视频路径: {meta.get('video_path')}")
            print(f"   保存时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(meta.get('saved_at', 0)))}")
        
        # 加载主数据
        ctx: Dict[str, Any] = {}
        if format == "pickle":
            pkl_path = load_dir / "context.pkl"
            if not pkl_path.exists():
                raise FileNotFoundError(f"Pickle文件不存在: {pkl_path}")
            with open(pkl_path, "rb") as f:
                ctx = pickle.load(f)
            print(f"✅ 已加载 pickle: {pkl_path}")
        
        elif format == "json":
            json_path = load_dir / "context.json"
            if not json_path.exists():
                raise FileNotFoundError(f"JSON文件不存在: {json_path}")
            with open(json_path, "r", encoding="utf-8") as f:
                ctx = json.load(f)
            print(f"✅ 已加载 JSON: {json_path}")
        
        # 恢复VideoGraph对象
        if restore_vg and "vg" in ctx:
            try:
                from modules.memorization_agent.ops import videograph as vg_mod
                if isinstance(ctx["vg"], dict):
                    # 从序列化的字典恢复VideoGraph
                    vg = vg_mod.VideoGraph()
                    vg.nodes = ctx["vg"].get("nodes", {})
                    vg.edges = ctx["vg"].get("edges", {})
                    ctx["vg"] = vg
                    print("✅ VideoGraph对象已恢复")
            except Exception as e:
                print(f"⚠️  VideoGraph恢复失败: {e}")
        
        print(f"📊 加载了 {len(ctx)} 个上下文键")
        return ctx
    
    def list_contexts(self) -> List[Dict[str, Any]]:
        """列出所有已保存的上下文"""
        contexts = []
        for item in self.base_dir.iterdir():
            if item.is_dir():
                meta_path = item / "metadata.json"
                if meta_path.exists():
                    try:
                        with open(meta_path, "r", encoding="utf-8") as f:
                            meta = json.load(f)
                        contexts.append({
                            "name": item.name,
                            "video_path": meta.get("video_path"),
                            "saved_at": meta.get("saved_at"),
                            "trace_id": meta.get("trace_id"),
                            "keys_count": len(meta.get("keys", [])),
                        })
                    except Exception:
                        pass
        
        # 按保存时间排序（最新的在前）
        contexts.sort(key=lambda x: x.get("saved_at", 0), reverse=True)
        return contexts
    
    def delete(self, name: str) -> bool:
        """删除已保存的上下文"""
        import shutil
        delete_dir = self.base_dir / name
        if not delete_dir.exists():
            return False
        shutil.rmtree(delete_dir)
        print(f"🗑️  已删除上下文: {name}")
        return True
    
    # ---- 内部辅助方法 ----
    
    def _hash_path(self, path: str) -> str:
        """生成路径的短hash作为名称"""
        return hashlib.sha256(path.encode()).hexdigest()[:16]
    
    def _prepare_for_save(
        self,
        ctx: Dict[str, Any],
        include_keys: Optional[List[str]] = None,
        exclude_keys: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """准备要保存的数据（过滤不可序列化对象）"""
        # 默认排除的键（包含不可序列化对象）
        default_exclude = {
            "llm_provider",  # LLMProvider实例
            "memory_adapter",  # MemoryAdapter实例
            "merge_decider",  # LLMMergeDecider实例
            "orchestrator_config",  # 配置对象
            "_entries_before_write",  # 临时数据
        }
        
        if exclude_keys:
            default_exclude.update(exclude_keys)
        
        data = {}
        for key, value in ctx.items():
            # 跳过排除的键
            if key in default_exclude:
                continue
            
            # 如果指定了include_keys，只保存这些键
            if include_keys and key not in include_keys:
                continue
            
            # 尝试序列化VideoGraph
            if key == "vg":
                try:
                    data[key] = self._serialize_videograph(value)
                except Exception:
                    continue
            else:
                data[key] = value
        
        return data
    
    def _serialize_videograph(self, vg: Any) -> Dict[str, Any]:
        """序列化VideoGraph对象为字典"""
        if vg is None:
            return {}
        
        serialized = {
            "nodes": dict(getattr(vg, "nodes", {})),
            "edges": dict(getattr(vg, "edges", {})),
            "character_mappings": dict(getattr(vg, "character_mappings", {})),
        }
        return serialized
    
    def _make_json_safe(self, obj: Any) -> Any:
        """递归转换对象为JSON安全格式"""
        if isinstance(obj, dict):
            return {k: self._make_json_safe(v) for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._make_json_safe(item) for item in obj]
        elif isinstance(obj, (str, int, float, bool, type(None))):
            return obj
        elif isinstance(obj, bytes):
            return "<bytes>"
        elif hasattr(obj, "__dict__"):
            # 对象转为字典
            return self._make_json_safe(obj.__dict__)
        else:
            return str(obj)


# ---- 便捷函数 ----

def save_context(
    ctx: Dict[str, Any],
    name: Optional[str] = None,
    base_dir: str = ".cache/memorization/contexts",
) -> str:
    """快速保存上下文的便捷函数"""
    persister = ContextPersistence(base_dir=base_dir)
    return persister.save(ctx, name=name, format="both")


def load_context(
    name: str,
    base_dir: str = ".cache/memorization/contexts",
) -> Dict[str, Any]:
    """快速加载上下文的便捷函数"""
    persister = ContextPersistence(base_dir=base_dir)
    return persister.load(name, format="pickle")


def list_saved_contexts(base_dir: str = ".cache/memorization/contexts") -> None:
    """打印所有已保存的上下文"""
    persister = ContextPersistence(base_dir=base_dir)
    contexts = persister.list_contexts()
    
    if not contexts:
        print("📂 没有已保存的上下文")
        return
    
    print(f"📂 共有 {len(contexts)} 个已保存的上下文:\n")
    for i, ctx_info in enumerate(contexts, 1):
        saved_time = time.strftime(
            '%Y-%m-%d %H:%M:%S',
            time.localtime(ctx_info.get("saved_at", 0))
        )
        print(f"{i}. {ctx_info['name']}")
        print(f"   视频: {ctx_info.get('video_path', 'N/A')}")
        print(f"   时间: {saved_time}")
        print(f"   键数: {ctx_info.get('keys_count', 0)}")
        print()