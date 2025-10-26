"""
Memory Graph Dynamic Visualization

按照Linus的设计理念实现：
- 明确的时间序列：模拟真实的记忆形成过程
- 空间稳定性：固定布局算法避免节点跳动
- 渐进式渲染：高效的动画生成
- 清晰的视觉反馈：突出显示新增内容
"""

from __future__ import annotations

import os
import json
import time
from typing import Any, Dict, List, Tuple, Optional, NamedTuple
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AnimationConfig:
    """动图生成配置"""
    output_dir: str = ".artifacts/animation"
    fps: int = 2  # 帧率，不要太快让人看清
    dpi: int = 150  # 分辨率，平衡质量和性能
    max_frames: int = 100  # 最大帧数，避免过大
    frame_delay: float = 0.5  # 每帧之间的延迟（秒）
    highlight_duration: int = 3  # 新节点高亮显示的帧数
    layout_algorithm: str = "fixed_force"  # 布局算法：fixed_force, temporal_layer, circular_growth


@dataclass
class GraphState:
    """图状态快照"""
    frame_id: int
    timestamp: float
    nodes: Dict[int, Dict[str, Any]]  # nid -> node_info
    edges: List[Tuple[int, int, str]]  # (src, dst, relation)
    new_nodes: set[int]  # 这一帧新增的节点
    new_edges: List[Tuple[int, int, str]]  # 这一帧新增的边


class MemoryGraphAnimator:
    """
    Memory Graph 动态可视化生成器

    核心思想：
    1. 按时间顺序模拟记忆形成过程
    2. 使用固定布局确保空间稳定性
    3. 渐进式渲染，突出显示新内容
    4. 生成GIF动图展示图谱生长
    """

    def __init__(self, config: AnimationConfig = None):
        self.config = config or AnimationConfig()
        self.frame_states: List[GraphState] = []
        self.node_positions: Dict[int, Tuple[float, float]] = {}
        self._ensure_output_dir()

    def _ensure_output_dir(self):
        Path(self.config.output_dir).mkdir(parents=True, exist_ok=True)

    def analyze_memory_growth_sequence(self, ctx: Dict[str, Any]) -> List[GraphState]:
        """
        分析记忆图谱的生长序列

        这是最关键的函数：确定合理的节点添加顺序
        """
        from visualize_memory_graph import _collect_memory

        entries, edges = _collect_memory(ctx)

        if not entries:
            return []

        # 策略1：按时间戳排序（模拟真实记忆形成）
        time_ordered_nodes = self._order_nodes_by_time(entries)

        # 策略2：如果时间戳不足，按语义重要性排序
        if len(time_ordered_nodes) < len(entries):
            time_ordered_nodes = self._order_nodes_by_importance(entries, edges)

        # 生成渐进式状态
        return self._generate_progressive_states(time_ordered_nodes, edges)

    def _order_nodes_by_time(self, entries: List[Any]) -> List[Tuple[Any, float]]:
        """按时间戳排序节点，模拟记忆的自然形成"""
        time_nodes = []

        for entry in entries:
            timestamp = self._extract_timestamp(entry)
            if timestamp is not None:
                time_nodes.append((entry, timestamp))

        # 按时间排序
        time_nodes.sort(key=lambda x: x[1])
        return time_nodes

    def _extract_timestamp(self, entry: Any) -> Optional[float]:
        """提取条目的时间戳"""
        try:
            # 优先从metadata中提取timestamp
            metadata = getattr(entry, 'metadata', {}) or {}
            if metadata and 'timestamp' in metadata:
                return float(metadata['timestamp'])

            # 其次从entry本身的timestamp属性
            if hasattr(entry, 'timestamp') and entry.timestamp is not None:
                return float(entry.timestamp)

            # 最后尝试从ID中解析（如果ID包含时间信息）
            entry_id = getattr(entry, 'id', None)
            if entry_id and isinstance(entry_id, str):
                try:
                    # 简单的时间戳提取模式
                    if '_' in entry_id:
                        time_part = entry_id.split('_')[-1]
                        return float(time_part)
                except (ValueError, TypeError):
                    pass

        except (ValueError, TypeError, AttributeError):
            pass

        return None

    def _order_nodes_by_importance(self, entries: List[Any], edges: List[Any]) -> List[Tuple[Any, float]]:
        """按重要性排序，用于时间戳不足的情况"""

        # 计算每个节点的重要性分数
        node_scores = {}

        # 1. 连接度评分：连接越多的节点越重要
        connection_count = {}
        for edge in edges:
            src_id = getattr(edge, 'src_id', None)
            dst_id = getattr(edge, 'dst_id', None)

            if src_id:
                connection_count[src_id] = connection_count.get(src_id, 0) + 1
            if dst_id:
                connection_count[dst_id] = connection_count.get(dst_id, 0) + 1

        # 2. 类型权重：不同类型的重要性不同
        type_weights = {
            'semantic': 1.0,    # 语义记忆很重要
            'episodic': 0.8,    # 情节记忆较重要
            'img': 0.6,         # 人脸中等重要
            'voice': 0.4        # 语音较不重要
        }

        for entry in entries:
            entry_id = getattr(entry, 'id', None)
            if not entry_id:
                continue

            # 基础分数：类型权重
            entry_type = getattr(entry, 'kind', '') or getattr(entry, 'modality', '')
            type_score = type_weights.get(entry_type, 0.5)

            # 连接度分数
            connections = connection_count.get(entry_id, 0)
            connection_score = min(connections / 5.0, 1.0)  # 最多1分

            # 内容长度分数（语义内容更长更重要）
            content_score = 0.0
            contents = getattr(entry, 'contents', [])
            if contents:
                total_length = sum(len(str(c)) for c in contents)
                content_score = min(total_length / 200.0, 1.0)  # 最多1分

            # 综合分数
            total_score = (type_score * 0.4 + connection_score * 0.4 + content_score * 0.2)
            node_scores[entry_id] = total_score

        # 按分数排序
        scored_entries = []
        for entry in entries:
            entry_id = getattr(entry, 'id', None)
            score = node_scores.get(entry_id, 0.0)
            scored_entries.append((entry, score))

        scored_entries.sort(key=lambda x: x[1], reverse=True)
        return scored_entries

    def _generate_progressive_states(self, ordered_nodes: List[Tuple[Any, Any]],
                                   edges: List[Any]) -> List[GraphState]:
        """生成渐进式的图状态序列"""

        if not ordered_nodes:
            return []

        states = []
        current_nodes = {}
        current_edges = []
        added_node_ids = set()

        # 按帧生成状态（每帧添加几个节点）
        nodes_per_frame = max(1, len(ordered_nodes) // self.config.max_frames)

        frame_id = 0
        for i in range(0, len(ordered_nodes), nodes_per_frame):
            frame_nodes = ordered_nodes[i:i + nodes_per_frame]
            frame_new_nodes = set()

            # 添加这一帧的节点
            for entry, _ in frame_nodes:
                entry_id = getattr(entry, 'id', None)
                if not entry_id:
                    # 如果没有ID，生成一个
                    entry_id = f"node_{frame_id}_{len(current_nodes)}"
                    setattr(entry, 'id', entry_id)

                entry_id_int = hash(entry_id) % (10**9)  # 转换为整数ID
                added_node_ids.add(entry_id_int)
                frame_new_nodes.add(entry_id_int)

                # 转换为统一的节点信息格式
                node_info = self._convert_entry_to_node_info(entry)
                current_nodes[entry_id_int] = node_info

            # 添加相关的边（只有当两个节点都存在时才添加）
            frame_new_edges = []
            for edge in edges:
                src_id = getattr(edge, 'src_id', None)
                dst_id = getattr(edge, 'dst_id', None)
                rel_type = getattr(edge, 'rel_type', '') or ''

                if src_id and dst_id:
                    src_int = hash(src_id) % (10**9)
                    dst_int = hash(dst_id) % (10**9)

                    # 检查边的两端节点是否都已添加
                    if src_int in added_node_ids and dst_int in added_node_ids:
                        # 检查这条边是否已经添加过
                        edge_exists = any(
                            (a, b) == (src_int, dst_int) or (a, b) == (dst_int, src_int)
                            for (a, b, _) in current_edges
                        )

                        if not edge_exists:
                            edge_tuple = (src_int, dst_int, rel_type)
                            frame_new_edges.append(edge_tuple)
                            current_edges.append(edge_tuple)

            # 创建状态快照
            state = GraphState(
                frame_id=frame_id,
                timestamp=i * self.config.frame_delay,
                nodes=current_nodes.copy(),
                edges=current_edges.copy(),
                new_nodes=frame_new_nodes,
                new_edges=frame_new_edges
            )

            states.append(state)
            frame_id += 1

            # 限制最大帧数
            if frame_id >= self.config.max_frames:
                break

        return states

    def _convert_entry_to_node_info(self, entry: Any) -> Dict[str, Any]:
        """将memory entry转换为统一的节点信息格式"""

        # 确定节点类型
        kind = getattr(entry, 'kind', '')
        modality = getattr(entry, 'modality', '')

        if kind == 'semantic':
            node_type = 'semantic'
        elif kind == 'episodic':
            node_type = 'episodic'
        elif modality == 'image':
            node_type = 'img'
        elif modality == 'audio':
            node_type = 'voice'
        else:
            node_type = 'other'

        return {
            'type': node_type,
            'contents': getattr(entry, 'contents', []),
            'metadata': getattr(entry, 'metadata', {}),
            'kind': kind,
            'modality': modality,
            'original_id': getattr(entry, 'id', None)
        }

    def generate_fixed_layout(self, states: List[GraphState]) -> Dict[int, Tuple[float, float]]:
        """
        生成固定布局，确保动画稳定性

        这是关键技术：所有帧使用相同的布局算法
        """
        if not states:
            return {}

        # 收集所有节点
        all_nodes = {}
        for state in states:
            all_nodes.update(state.nodes)

        # 根据配置选择布局算法
        if self.config.layout_algorithm == "fixed_force":
            return self._fixed_force_directed_layout(all_nodes, states[-1].edges)
        elif self.config.layout_algorithm == "temporal_layer":
            return self._temporal_layer_layout(all_nodes, states)
        elif self.config.layout_algorithm == "circular_growth":
            return self._circular_growth_layout(all_nodes, states)
        else:
            # 默认使用力导向布局
            return self._fixed_force_directed_layout(all_nodes, states[-1].edges)

    def _fixed_force_directed_layout(self, nodes: Dict[int, Dict[str, Any]],
                                   edges: List[Tuple[int, int, str]]) -> Dict[int, Tuple[float, float]]:
        """固定的力导向布局"""
        try:
            import networkx as nx
            import numpy as np
        except ImportError:
            # Fallback to simple circular layout
            return self._simple_circular_layout(nodes)

        # 创建NetworkX图
        G = nx.Graph()

        # 添加节点
        for nid in nodes.keys():
            G.add_node(nid)

        # 添加边
        for src, dst, _ in edges:
            G.add_edge(src, dst)

        # 使用spring layout，固定随机种子确保一致性
        pos = nx.spring_layout(G, k=2, iterations=50, seed=42)

        # 转换为元组格式并缩放
        positions = {}
        for nid, (x, y) in pos.items():
            # 缩放到合理的范围
            positions[nid] = (float(x) * 10, float(y) * 10)

        return positions

    def _temporal_layer_layout(self, nodes: Dict[int, Dict[str, Any]],
                              states: List[GraphState]) -> Dict[int, Tuple[float, float]]:
        """时间分层布局：按添加时间分层"""
        positions = {}

        # 按类型分组
        type_groups = {'episodic': [], 'semantic': [], 'img': [], 'voice': [], 'other': []}

        # 为每个节点计算添加时间
        for state in states:
            for nid, node_info in state.nodes.items():
                if nid not in positions:
                    ntype = node_info.get('type', 'other')
                    if ntype in type_groups:
                        type_groups[ntype].append(nid)
                    else:
                        type_groups['other'].append(nid)

        # 分层布局
        y_offset = 0
        for ntype, node_list in type_groups.items():
            for i, nid in enumerate(node_list):
                x = i * 2.0  # 水平间距
                y = y_offset  # 垂直分层
                positions[nid] = (x, y)

            y_offset += 3.0  # 层间间距

        return positions

    def _circular_growth_layout(self, nodes: Dict[int, Dict[str, Any]],
                               states: List[GraphState]) -> Dict[int, Tuple[float, float]]:
        """圆形增长布局：新节点在外围"""
        positions = {}

        # 计算每个节点的添加顺序
        addition_order = {}
        for state in states:
            for nid in state.new_nodes:
                if nid not in addition_order:
                    addition_order[nid] = len(addition_order)

        total_nodes = len(nodes)

        for nid, node_info in nodes.items():
            order = addition_order.get(nid, total_nodes)

            # 根据添加顺序计算半径（越新的节点越靠外）
            radius = 2 + (order / total_nodes) * 8
            angle = (order / total_nodes) * 2 * 3.14159

            try:
                import numpy as np
                x = radius * np.cos(angle)
                y = radius * np.sin(angle)
            except ImportError:
                import math
                x = radius * math.cos(angle)
                y = radius * math.sin(angle)
            positions[nid] = (x, y)

        return positions

    def _simple_circular_layout(self, nodes: Dict[int, Dict[str, Any]]) -> Dict[int, Tuple[float, float]]:
        """简单的圆形布局（fallback）"""
        positions = {}
        node_list = list(nodes.keys())
        total = len(node_list)

        for i, nid in enumerate(node_list):
            angle = (i / total) * 2 * 3.14159
            try:
                import numpy as np
                x = 5 * np.cos(angle)
                y = 5 * np.sin(angle)
            except ImportError:
                import math
                x = 5 * math.cos(angle)
                y = 5 * math.sin(angle)
            positions[nid] = (x, y)

        return positions

    def render_animation_frames(self, states: List[GraphState]) -> List[str]:
        """渲染动画的每一帧"""
        if not states:
            return []

        # 生成固定布局
        self.node_positions = self.generate_fixed_layout(states)

        frame_paths = []

        print(f"🎬 开始渲染 {len(states)} 帧动画...")

        for i, state in enumerate(states):
            frame_path = os.path.join(self.config.output_dir, f"frame_{i:04d}.png")

            if self.render_single_frame(state, frame_path, i):
                frame_paths.append(frame_path)
                if (i + 1) % 10 == 0:
                    print(f"✅ 已渲染 {i + 1}/{len(states)} 帧")

        return frame_paths

    def render_single_frame(self, state: GraphState, output_path: str, frame_index: int) -> bool:
        """渲染单帧图像"""
        try:
            import matplotlib.pyplot as plt
            import matplotlib.patches as patches
            from matplotlib.patches import FancyBboxPatch
        except ImportError:
            return False

        fig, ax = plt.subplots(figsize=(12, 10), dpi=self.config.dpi)

        # 设置背景
        ax.set_facecolor('#f8f9fa')
        fig.patch.set_facecolor('white')

        # 定义颜色
        colors = {
            'episodic': '#2E86AB',
            'semantic': '#A23B72',
            'img': '#F18F01',
            'voice': '#C73E1D',
            'other': '#6C757D'
        }

        # 绘制边
        for src, dst, rel_type in state.edges:
            if src in self.node_positions and dst in self.node_positions:
                x1, y1 = self.node_positions[src]
                x2, y2 = self.node_positions[dst]

                # 检查是否是新边
                is_new_edge = (src, dst, rel_type) in state.new_edges

                # 绘制连线
                ax.plot([x1, x2], [y1, y2],
                       color='#cccccc' if not is_new_edge else '#ff6b6b',
                       linewidth=1 if not is_new_edge else 2,
                       alpha=0.6 if not is_new_edge else 0.9,
                       zorder=1)

        # 绘制节点
        for nid, node_info in state.nodes.items():
            if nid not in self.node_positions:
                continue

            x, y = self.node_positions[nid]
            ntype = node_info.get('type', 'other')

            # 检查是否是新节点
            is_new_node = nid in state.new_nodes

            # 节点大小和颜色
            node_size = 800 if is_new_node else 600
            base_color = colors.get(ntype, '#6C757D')

            # 新节点高亮效果
            if is_new_node:
                # 绘制光晕效果
                circle = plt.Circle((x, y), 0.8,
                                 color=base_color, alpha=0.3, zorder=2)
                ax.add_patch(circle)

            # 绘制主节点
            node_circle = plt.Circle((x, y), 0.5,
                                   color=base_color,
                                   alpha=0.9 if is_new_node else 0.7,
                                   edgecolor='white',
                                   linewidth=2 if is_new_node else 1,
                                   zorder=3)
            ax.add_patch(node_circle)

            # 添加标签
            label = self._generate_node_label(node_info, nid)
            ax.text(x, y - 0.8, label,
                   ha='center', va='top',
                   fontsize=9 if is_new_node else 8,
                   fontweight='bold' if is_new_node else 'normal',
                   color=base_color,
                   bbox=dict(boxstyle='round,pad=0.3',
                           facecolor='white',
                           alpha=0.9 if is_new_node else 0.7,
                           edgecolor=base_color))

        # 设置坐标轴
        all_positions = list(self.node_positions.values())
        if all_positions:
            xs, ys = zip(*all_positions)
            margin = 2
            ax.set_xlim(min(xs) - margin, max(xs) + margin)
            ax.set_ylim(min(ys) - margin, max(ys) + margin)

        ax.set_aspect('equal')
        ax.axis('off')

        # 添加标题
        ax.set_title(f'Memory Graph Growth - Frame {frame_index + 1}/{len(self.frame_states)}',
                    fontsize=16, fontweight='bold', pad=20)

        # 添加图例
        try:
            from matplotlib.lines import Line2D
            legend_elements = [
                Line2D([0], [0], marker='o', color='w',
                       markerfacecolor=colors[ntype], markersize=10,
                       label=ntype.capitalize(), linestyle='None')
                for ntype in ['episodic', 'semantic', 'img', 'voice']
                if any(node_info.get('type') == ntype for node_info in state.nodes.values())
            ]
        except ImportError:
            legend_elements = []

        if legend_elements:
            ax.legend(handles=legend_elements, loc='upper right',
                     framealpha=0.9, fontsize=10)

        plt.tight_layout()
        plt.savefig(output_path, dpi=self.config.dpi,
                   bbox_inches='tight', facecolor='white')
        plt.close()

        return True

    def _generate_node_label(self, node_info: Dict[str, Any], nid: int) -> str:
        """生成节点标签"""
        ntype = node_info.get('type', 'other')
        contents = node_info.get('contents', [])

        if ntype == 'semantic' and contents:
            # 语义节点显示关键词
            text = str(contents[0])[:15]
            return text.upper()
        elif ntype == 'episodic':
            # 情节节点显示时间
            metadata = node_info.get('metadata', {})
            timestamp = metadata.get('timestamp')
            if timestamp:
                try:
                    minutes = int(float(timestamp) // 60)
                    seconds = int(float(timestamp) % 60)
                    return f"{minutes:02d}:{seconds:02d}"
                except (ValueError, TypeError):
                    pass
            return f"Event{nid}"
        elif ntype == 'img':
            return f"👤{nid}"
        elif ntype == 'voice':
            return f"🎵{nid}"
        else:
            return f"{ntype[:3]}{nid}"

    def create_gif_animation(self, frame_paths: List[str], output_gif: str = None) -> Optional[str]:
        """从帧创建GIF动画"""
        if not frame_paths:
            return None

        if output_gif is None:
            output_gif = os.path.join(self.config.output_dir, "memory_growth.gif")

        try:
            from PIL import Image

            print(f"🎬 开始生成GIF动画...")

            # 加载所有帧
            frames = []
            for frame_path in frame_paths:
                try:
                    img = Image.open(frame_path)
                    frames.append(img)
                except Exception as e:
                    print(f"⚠️ 无法加载帧 {frame_path}: {e}")
                    continue

            if not frames:
                print("❌ 没有有效的帧可以生成GIF")
                return None

            # 保存为GIF
            frames[0].save(
                output_gif,
                format='GIF',
                append_images=frames[1:],
                save_all=True,
                duration=int(1000 / self.config.fps),  # 毫秒
                loop=0,  # 无限循环
                optimize=True
            )

            file_size = os.path.getsize(output_gif) / (1024 * 1024)  # MB
            print(f"✅ GIF生成完成: {output_gif} ({file_size:.1f}MB)")

            return output_gif

        except ImportError:
            print("❌ 需要安装Pillow库来生成GIF: pip install Pillow")
            return None
        except Exception as e:
            print(f"❌ GIF生成失败: {e}")
            return None

    def animate_memory_growth(self, ctx: Dict[str, Any]) -> Optional[str]:
        """
        完整的记忆图谱动画生成流程

        Args:
            ctx: 包含memory信息的上下文

        Returns:
            生成的GIF文件路径，失败时返回None
        """
        print("🚀 开始记忆图谱动画生成...")

        # 1. 分析记忆生长序列
        print("📊 分析记忆生长序列...")
        self.frame_states = self.analyze_memory_growth_sequence(ctx)

        if not self.frame_states:
            print("❌ 没有找到记忆数据，无法生成动画")
            return None

        print(f"✅ 生成了 {len(self.frame_states)} 个状态帧")

        # 2. 渲染动画帧
        print("🎨 渲染动画帧...")
        frame_paths = self.render_animation_frames(self.frame_states)

        if not frame_paths:
            print("❌ 渲染动画帧失败")
            return None

        # 3. 生成GIF动画
        gif_path = self.create_gif_animation(frame_paths)

        # 4. 清理临时帧文件（可选）
        # self._cleanup_temp_frames(frame_paths)

        return gif_path

    def _cleanup_temp_frames(self, frame_paths: List[str]):
        """清理临时帧文件以节省空间"""
        import os
        for frame_path in frame_paths:
            try:
                os.remove(frame_path)
            except Exception:
                pass
        print("🧹 清理临时帧文件完成")


# 便捷函数
def create_memory_growth_animation(ctx: Dict[str, Any],
                                 output_dir: str = ".artifacts/animation",
                                 fps: int = 2,
                                 max_frames: int = 50) -> Optional[str]:
    """
    便捷函数：创建记忆图谱增长动画

    Args:
        ctx: 包含memory信息的上下文
        output_dir: 输出目录
        fps: 动画帧率
        max_frames: 最大帧数

    Returns:
        生成的GIF文件路径
    """
    config = AnimationConfig(
        output_dir=output_dir,
        fps=fps,
        max_frames=max_frames
    )

    animator = MemoryGraphAnimator(config)
    return animator.animate_memory_growth(ctx)