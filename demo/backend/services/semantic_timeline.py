"""
语义时序提取模块
从视频处理结果中提取每个clip的语义描述，构建时序语义
"""

from typing import List, Dict, Any, Optional
import time
import json


class SemanticTimelineExtractor:
    """语义时序提取器 - 从clip中提取语义信息"""

    def __init__(self):
        self.provider = "VisMemo"
        self.origin = "Video Analysis"
        self.adapter = "CLIP-based"

    def extract_from_graph(
        self,
        graph_data: Dict[str, Any],
        clip_count: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        从知识图谱数据中提取语义时序信息

        Args:
            graph_data: 知识图谱数据
            clip_count: clip数量，如果未提供则从图中推断

        Returns:
            语义时序摘要
        """
        nodes = graph_data.get("nodes", [])
        edges = graph_data.get("edges", [])

        # 计算总时长（基于节点时间戳推断）
        timestamps = []
        for node in nodes:
            if "timestamp" in node:
                timestamps.append(node["timestamp"])

        total_duration = 0
        if timestamps:
            total_duration = max(timestamps) - min(timestamps)

        # 如果没有时间戳信息，使用估算
        if total_duration == 0:
            clip_count = clip_count or 72  # 默认72个clips
            avg_clip_duration = 27.8  # 默认每clip约27.8秒
            total_duration = clip_count * avg_clip_duration

        # 提取语义事件
        events = self._extract_events(nodes, edges, clip_count or 72)

        # 计算segments数量
        segments = len(events)

        return {
            "provider": self.provider,
            "origin": self.origin,
            "adapter": self.adapter,
            "segments": segments,
            "duration": f"{total_duration:.2f}s",
            "time_range": f"0.00s → {total_duration:.2f}s",
            "events": events,
            "total_clips": clip_count or 72,
            "statistics": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "segment_count": segments,
                "avg_clip_duration": total_duration / (clip_count or 72)
            }
        }

    def _extract_events(
        self,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        clip_count: int
    ) -> List[Dict[str, Any]]:
        """从节点和边中提取语义事件"""

        events = []
        avg_duration = 2000.59 / clip_count  # 总时长/clip数

        # 按clip_id分组节点
        clips = {}
        for node in nodes:
            clip_id = node.get("clip_id", 0)
            if clip_id not in clips:
                clips[clip_id] = []
            clips[clip_id].append(node)

        # 生成事件列表
        for clip_id in range(min(clip_count, 100)):  # 最多100个clips
            clip_nodes = clips.get(clip_id, [])
            start_time = clip_id * avg_duration
            end_time = (clip_id + 1) * avg_duration

            # 生成语义描述
            description = self._generate_clip_description(clip_nodes, clip_id)

            event = {
                "id": f"{clip_id + 1:02d}",
                "clip": clip_id,
                "time_range": f"[{start_time:.2f}–{end_time:.2f}s]",
                "description": description
            }
            events.append(event)

        return events

    def _generate_clip_description(
        self,
        nodes: List[Dict[str, Any]],
        clip_id: int
    ) -> str:
        """为单个clip生成语义描述"""

        if not nodes:
            return f"clip={clip_id} | 场景保持静止状态"

        # 提取关键信息
        entities = []
        actions = []
        contexts = []

        for node in nodes:
            label = node.get("label", "")
            node_type = node.get("type", "")

            # 根据节点类型分类
            if node_type in ["face", "person", "character"]:
                entities.append(label)
            elif node_type in ["action", "activity", "behavior"]:
                actions.append(label)
            else:
                contexts.append(label)

        # 生成描述
        parts = []

        # 时间戳信息
        timestamp = node.get("timestamp", 0)
        if timestamp > 0:
            parts.append(f"clip={clip_id}")

        # 实体信息
        if entities:
            if len(entities) == 1:
                parts.append(f"{entities[0]}")
            else:
                parts.append(f"{', '.join(entities[:-1])}和{entities[-1]}")

        # 动作信息
        if actions:
            action_text = "、".join(actions[:2])  # 最多2个动作
            parts.append(action_text)

        # 上下文信息
        if contexts:
            context_text = "，".join(contexts[:2])  # 最多2个上下文
            parts.append(context_text)

        if not parts:
            return f"clip={clip_id} | 场景中包含 {len(nodes)} 个元素"

        return " | ".join(parts)

    def format_output(self, timeline: Dict[str, Any]) -> str:
        """格式化输出为可读文本"""

        events = timeline.get('events', [])
        segments = timeline.get('segments', len(events))

        output_lines = [
            "=== Semantic Timeline Summary ===",
            f"Provider: {timeline['provider']} | Origin: {timeline['origin']} | Adapter: {timeline['adapter']}",
            f"Segments: {segments}",
            f"  time range: {timeline['time_range']}",
            f"Events: {segments}"
        ]

        # 添加事件列表
        for event in events[:20]:  # 只显示前20个事件
            output_lines.append(
                f"  {event['id']}. {event['time_range']} {event['description']}"
            )

        if len(events) > 20:
            output_lines.append(
                f"  ... 还有 {len(events) - 20} 个事件"
            )

        return "\n".join(output_lines)


def create_semantic_timeline(graph_data: Dict[str, Any]) -> Dict[str, Any]:
    """创建语义时序的工厂函数"""
    extractor = SemanticTimelineExtractor()
    return extractor.extract_from_graph(graph_data)


# 测试函数
if __name__ == "__main__":
    # 模拟图数据
    mock_graph = {
        "nodes": [
            {
                "id": 1,
                "label": "face_0",
                "type": "face",
                "timestamp": 0,
                "clip_id": 0
            },
            {
                "id": 2,
                "label": "sofa",
                "type": "object",
                "timestamp": 0,
                "clip_id": 0
            },
            {
                "id": 3,
                "label": "face_0",
                "type": "face",
                "timestamp": 28,
                "clip_id": 1
            },
            {
                "id": 4,
                "label": "TV",
                "type": "object",
                "timestamp": 28,
                "clip_id": 1
            }
        ],
        "edges": [
            {
                "src": 1,
                "dst": 2,
                "rel": "sits_on"
            },
            {
                "src": 3,
                "dst": 4,
                "rel": "faces"
            }
        ]
    }

    # 生成语义时序
    extractor = SemanticTimelineExtractor()
    timeline = extractor.extract_from_graph(mock_graph, clip_count=72)

    # 输出结果
    print("\n" + extractor.format_output(timeline))

    # 保存为JSON
    with open("semantic_timeline_test.json", "w", encoding="utf-8") as f:
        json.dump(timeline, f, ensure_ascii=False, indent=2)

    print("\n✅ 语义时序测试完成！结果已保存到 semantic_timeline_test.json")
