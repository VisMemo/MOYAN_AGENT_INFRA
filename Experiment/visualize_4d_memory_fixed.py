#!/usr/bin/env python3
"""
优化版四维记忆信息可视化 - 时间关系强化版

核心改进（Linus式思考：消除特殊情况，让时间流动一目了然）：
1. 时间轴渐变色 - 冷色→暖色表示时间流逝
2. 粗箭头时间流 - temporal_next用3D箭头标记
3. 智能标签布局 - 自动避免重叠
4. 时间刻度尺 - Y轴旁明显的小时标记
5. 事件大小渐变 - 越晚发生的事件越大（视觉焦点）
"""

import os
import json
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, FancyArrowPatch
from mpl_toolkits.mplot3d import Axes3D, proj3d
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional, Set
import matplotlib.patches as mpatches
from matplotlib.colors import LinearSegmentedColormap
import math
from scipy.spatial.distance import pdist, squareform


@dataclass
class MemoryNode:
    """记忆节点"""
    id: str
    type: str  # 'person', 'object', 'event', 'location'
    label: str
    position: Tuple[float, float, float]  # (x, y, z)
    vector: Optional[List[float]] = None
    timestamp: Optional[float] = None
    modality: str = "text"


@dataclass
class MemoryEdge:
    """记忆关系边 (第4维)"""
    src_id: str
    dst_id: str
    relation_type: str
    weight: float = 1.0


class Arrow3D(FancyArrowPatch):
    """3D箭头类 - 用于显示时间流向"""
    def __init__(self, xs, ys, zs, *args, **kwargs):
        super().__init__((0, 0), (0, 0), *args, **kwargs)
        self._verts3d = xs, ys, zs

    def do_3d_projection(self, renderer=None):
        xs3d, ys3d, zs3d = self._verts3d
        xs, ys, zs = proj3d.proj_transform(xs3d, ys3d, zs3d, self.axes.M)
        self.set_positions((xs[0], ys[0]), (xs[1], ys[1]))
        return np.min(zs)


class FixedFourDMemoryVisualizer:
    """修复版四维记忆可视化器"""

    def __init__(self):
        self.nodes = {}
        self.edges = []

    def create_sample_memory(self) -> Tuple[Dict[str, MemoryNode], List[MemoryEdge]]:
        """创建示例四维记忆数据"""

        nodes = {}
        edges = []

        # X轴 (主体维度): 人物和物体 - 使用英文标签
        nodes['zhangsan'] = MemoryNode('zhangsan', 'person', 'Zhang San', (2, 10, 3), modality='image')
        nodes['lisi'] = MemoryNode('lisi', 'person', 'Li Si', (-2, 12, 2), modality='image')
        nodes['projector'] = MemoryNode('projector', 'object', 'Projector', (0, 11, 3), modality='text')
        nodes['computer'] = MemoryNode('computer', 'object', 'Computer', (-2, 14, 2), modality='text')

        # Y轴 (时间维度): 按时间序列的事件 - 大幅拉长时间轴！
        nodes['event1'] = MemoryNode('event1', 'event', 'Enter Meeting', (0, 8, 4), timestamp=8.0)
        nodes['event2'] = MemoryNode('event2', 'event', 'Start Discussion', (0.5, 10, 4), timestamp=9.0)
        nodes['event3'] = MemoryNode('event3', 'event', 'Present Solution', (1, 12, 4), timestamp=10.0)
        nodes['event4'] = MemoryNode('event4', 'event', 'Q&A Session', (1.5, 14, 4), timestamp=11.0)
        nodes['event5'] = MemoryNode('event5', 'event', 'Work Session', (-1, 16, 3), timestamp=12.0)
        nodes['event6'] = MemoryNode('event6', 'event', 'Meeting End', (0, 18, 4), timestamp=13.0)

        # Z轴 (空间维度): 不同层次的场景 - 提高Z坐标避免遮挡轴
        nodes['meeting_room'] = MemoryNode('meeting_room', 'location', 'Meeting Room', (0, 11, 5.5))
        nodes['office'] = MemoryNode('office', 'location', 'Office', (-1, 14, 5))
        nodes['corridor'] = MemoryNode('corridor', 'location', 'Corridor', (0.5, 9, 3.5))

        # 边 (第4维关系)
        # appears_in: 主体-空间关系
        edges.append(MemoryEdge('zhangsan', 'meeting_room', 'appears_in'))
        edges.append(MemoryEdge('lisi', 'office', 'appears_in'))
        edges.append(MemoryEdge('projector', 'meeting_room', 'appears_in'))
        edges.append(MemoryEdge('computer', 'office', 'appears_in'))

        # temporal_next: 时间序列关系 (更长的序列)
        edges.append(MemoryEdge('event1', 'event2', 'temporal_next'))
        edges.append(MemoryEdge('event2', 'event3', 'temporal_next'))
        edges.append(MemoryEdge('event3', 'event4', 'temporal_next'))
        edges.append(MemoryEdge('event4', 'event5', 'temporal_next'))
        edges.append(MemoryEdge('event5', 'event6', 'temporal_next'))

        # said_by: 主体-语音关系
        edges.append(MemoryEdge('zhangsan', 'event2', 'said_by'))
        edges.append(MemoryEdge('zhangsan', 'event3', 'said_by'))

        # describes: 语义-事件关系
        edges.append(MemoryEdge('event2', 'projector', 'describes'))
        edges.append(MemoryEdge('event3', 'projector', 'describes'))
        edges.append(MemoryEdge('event5', 'computer', 'describes'))

        # 位置关系
        edges.append(MemoryEdge('event1', 'meeting_room', 'located_in'))
        edges.append(MemoryEdge('event2', 'meeting_room', 'located_in'))
        edges.append(MemoryEdge('event3', 'meeting_room', 'located_in'))
        edges.append(MemoryEdge('event6', 'office', 'located_in'))

        return nodes, edges

    def _calculate_label_positions(self, nodes: Dict[str, MemoryNode], ax) -> Dict[str, Tuple[float, float, float]]:
        """计算避免重叠的标签位置 - 使用物理模拟算法"""
        
        # 初始标签位置偏移量
        initial_offsets = {
            'event': (1.5, 0.5, 0.5),
            'person': (0.8, 0.8, 1.0),
            'location': (0.5, 0.5, 1.0),
            'object': (0.8, 1.0, 0.5)
        }
        
        # 迭代优化标签位置
        label_positions = {}
        for node_id, node in nodes.items():
            x, y, z = node.position
            offset_x, offset_y, offset_z = initial_offsets.get(node.type, (0.8, 0.8, 0.8))
            
            # 初始位置
            label_pos = np.array([x + offset_x, y + offset_y, z + offset_z])
            label_positions[node_id] = label_pos
        
        # 物理模拟：避免标签重叠
        for iteration in range(50):  # 最多50次迭代
            forces = {node_id: np.zeros(3) for node_id in nodes.keys()}
            
            # 计算标签间排斥力
            for node_id1, pos1 in label_positions.items():
                for node_id2, pos2 in label_positions.items():
                    if node_id1 >= node_id2:
                        continue
                    
                    # 计算距离
                    distance = np.linalg.norm(pos1 - pos2)
                    if distance < 2.0:  # 如果太近
                        # 排斥力
                        direction = pos1 - pos2
                        if np.linalg.norm(direction) > 0:
                            direction = direction / np.linalg.norm(direction)
                            force_magnitude = (2.0 - distance) * 0.1
                            forces[node_id1] += direction * force_magnitude
                            forces[node_id2] -= direction * force_magnitude
            
            # 应用力并限制移动范围
            max_move = 0.3
            for node_id, force in forces.items():
                if np.linalg.norm(force) > 0:
                    # 限制移动距离
                    force = force / max(1, np.linalg.norm(force) / max_move)
                    new_pos = label_positions[node_id] + force
                    
                    # 确保标签不会离节点太远
                    node_pos = np.array(nodes[node_id].position)
                    if np.linalg.norm(new_pos - node_pos) > 3.0:
                        direction = new_pos - node_pos
                        new_pos = node_pos + direction / np.linalg.norm(direction) * 3.0
                    
                    label_positions[node_id] = new_pos
        
        # 转换为字典格式
        result = {}
        for node_id, pos in label_positions.items():
            result[node_id] = tuple(pos)
        
        return result

    def _create_time_axis_visualization(self, ax, event_nodes: List[MemoryNode]):
        """创建增强的时间轴可视化 - 包含时间流动画效果"""
        
        if not event_nodes:
            return
        
        # 获取时间范围
        time_min = min(n.timestamp for n in event_nodes)
        time_max = max(n.timestamp for n in event_nodes)
        
        # 创建时间轴基线
        time_axis_x = -4.0  # 时间轴X坐标
        time_axis_z = 0.5   # 时间轴Z坐标
        
        # 绘制时间轴线（渐变色效果）
        time_axis_points = np.linspace(time_min, time_max, 50)
        colors = plt.cm.coolwarm(np.linspace(0, 1, len(time_axis_points)))
        
        for i in range(len(time_axis_points) - 1):
            ax.plot([time_axis_x, time_axis_x], 
                   [time_axis_points[i], time_axis_points[i+1]], 
                   [time_axis_z, time_axis_z],
                   color=colors[i], linewidth=8, alpha=0.7)
        
        # 添加时间刻度和标签（增强视觉效果）
        for node in event_nodes:
            t = node.timestamp
            # 时间刻度线（渐变色）
            color_idx = int((t - time_min) / (time_max - time_min) * (len(colors) - 1))
            tick_color = colors[color_idx] if 0 <= color_idx < len(colors) else colors[0]
            
            ax.plot([time_axis_x - 0.3, time_axis_x], [t, t], [time_axis_z, time_axis_z],
                   color=tick_color, linewidth=4, alpha=0.95)
            
            # 时间标签（增强视觉效果）
            ax.text(time_axis_x - 0.8, t, time_axis_z, f"⏰ {int(t)}:00",
                   fontsize=13, fontweight='bold', ha='right',
                   color='darkred',
                   bbox=dict(boxstyle='round,pad=0.4',
                           facecolor='lightyellow',
                           edgecolor=tick_color,
                           linewidth=3,
                           alpha=0.98))
        
        # 添加时间轴标题（动画效果）
        ax.text(time_axis_x, time_max + 0.8, time_axis_z, "⏰ TIME FLOW AXIS ⏰",
               fontsize=16, fontweight='bold', ha='center',
               color='darkred',
               bbox=dict(boxstyle='round,pad=0.6',
                       facecolor='lightcoral',
                       edgecolor='darkred',
                       linewidth=4,
                       alpha=0.95))
        
        # 添加时间流指示器（使用3D箭头）
        arrow_start = time_min + 0.5
        arrow_end = time_max - 0.5
        
        # 主箭头（使用3D箭头类）
        main_arrow = Arrow3D(
            [time_axis_x, time_axis_x],
            [arrow_start, arrow_end],
            [time_axis_z, time_axis_z],
            mutation_scale=25,
            lw=4,
            arrowstyle='-|>',
            color='darkred',
            alpha=0.9
        )
        ax.add_artist(main_arrow)
        
        # 辅助箭头（创建流动感）
        for i in range(3):
            offset = i * 0.3
            if arrow_start + offset < arrow_end:
                end_y = min(arrow_end, arrow_start + offset + 2.0)
                aux_arrow = Arrow3D(
                    [time_axis_x + 0.1, time_axis_x + 0.1],
                    [arrow_start + offset, end_y],
                    [time_axis_z, time_axis_z],
                    mutation_scale=15,
                    lw=2,
                    arrowstyle='-|>',
                    color='red',
                    alpha=0.6
                )
                ax.add_artist(aux_arrow)
        
        # 添加时间流文字说明
        ax.text(time_axis_x, (time_min + time_max) / 2, time_axis_z + 1.0,
               "Time Flows ↓\nFrom Early → Late",
               fontsize=11, fontweight='bold', ha='center', va='center',
               color='darkblue',
               bbox=dict(boxstyle='round,pad=0.4',
                       facecolor='lightblue',
                       edgecolor='darkblue',
                       linewidth=2,
                       alpha=0.8))

    def _create_temporal_sequence_visualization(self, ax, event_nodes: List[MemoryNode]):
        """创建时间序列的额外可视化 - 强调时序关系"""
        
        if len(event_nodes) < 2:
            return
        
        # 按时间排序
        sorted_events = sorted(event_nodes, key=lambda x: x.timestamp)
        
        # 创建时间序列线
        time_sequence_x = []
        time_sequence_y = []
        time_sequence_z = []
        
        for i, event in enumerate(sorted_events):
            x, y, z = event.position
            # 创建平滑的时间序列曲线
            time_sequence_x.append(x + i * 0.2)  # 轻微偏移避免重叠
            time_sequence_y.append(y)
            time_sequence_z.append(z + i * 0.1)
        
        # 绘制时间序列线（渐变色）
        for i in range(len(time_sequence_x) - 1):
            start_color = plt.cm.coolwarm(i / (len(time_sequence_x) - 1))
            end_color = plt.cm.coolwarm((i + 1) / (len(time_sequence_x) - 1))
            
            # 创建渐变线段
            ax.plot([time_sequence_x[i], time_sequence_x[i+1]],
                   [time_sequence_y[i], time_sequence_y[i+1]],
                   [time_sequence_z[i], time_sequence_z[i+1]],
                   color=start_color, linewidth=3, alpha=0.6)
            
            # 添加连接箭头
            ax.quiver(time_sequence_x[i], time_sequence_y[i], time_sequence_z[i],
                     time_sequence_x[i+1] - time_sequence_x[i],
                     time_sequence_y[i+1] - time_sequence_y[i],
                     time_sequence_z[i+1] - time_sequence_z[i],
                     color=end_color, alpha=0.8, arrow_length_ratio=0.1)
        
        # 添加时间序列标题
        mid_x = np.mean(time_sequence_x)
        mid_y = np.mean(time_sequence_y)
        mid_z = np.max(time_sequence_z) + 1.0
        
        ax.text(mid_x, mid_y, mid_z, "⏰ TEMPORAL SEQUENCE ⏰",
               fontsize=14, fontweight='bold', ha='center',
               color='darkred',
               bbox=dict(boxstyle='round,pad=0.5',
                       facecolor='lightyellow',
                       edgecolor='darkred',
                       linewidth=3,
                       alpha=0.9))
        
        # 添加时间流说明
        ax.text(mid_x, mid_y, mid_z - 0.5, "Events ordered by time",
               fontsize=10, ha='center', color='blue',
               bbox=dict(boxstyle='round,pad=0.3',
                       facecolor='lightblue',
                       edgecolor='blue',
                       alpha=0.8))

    def visualize_3d_graph(self, save_path: str = "4d_memory_visualization_fixed.png") -> str:
        """创建3D可视化 - 强化时间轴版本"""

        print("🎨 Creating TIME-ENHANCED 4D memory 3D visualization...")

        # 创建示例数据
        self.nodes, self.edges = self.create_sample_memory()

        # 创建3D图形 - 加大尺寸以适应更长的时间轴
        fig = plt.figure(figsize=(20, 16), dpi=150)
        ax = fig.add_subplot(111, projection='3d')

        # 定义颜色和样式
        type_colors = {
            'person': '#FF6B6B',     # 红色 - 人物
            'object': '#4ECDC4',     # 绿色 - 物体
            'event': '#45B7D1',      # 蓝色 - 事件
            'location': '#96CEB4'    # 青色 - 位置
        }

        type_markers = {
            'person': 'o',      # 圆形 - 人物
            'object': 's',      # 方形 - 物体
            'event': '^',       # 三角 - 事件
            'location': 'D'     # 菱形 - 位置
        }

        relation_colors = {
            'appears_in': '#FF9F43',      # 橙色 - 出现
            'temporal_next': '#2ECC71',   # 绿色 - 时序
            'said_by': '#E74C3C',        # 红色 - 说话
            'describes': '#9B59B6',       # 紫色 - 描述
            'located_in': '#3498DB'       # 蓝色 - 位置
        }

        # === 1. 绘制时间渐变色事件节点（最核心改进）===
        # 创建时间→颜色映射（从蓝色到红色）
        event_nodes = [n for n in self.nodes.values() if n.type == 'event']
        if event_nodes:
            time_min = min(n.timestamp for n in event_nodes)
            time_max = max(n.timestamp for n in event_nodes)
            time_range = time_max - time_min if time_max > time_min else 1

            # 颜色映射：早期=冷色（蓝），晚期=暖色（红）
            cmap = plt.get_cmap('coolwarm')

            for node in event_nodes:
                x, y, z = node.position
                # 计算时间归一化值
                time_norm = (node.timestamp - time_min) / time_range
                color = cmap(time_norm)

                # 节点大小也随时间增大（视觉焦点）
                size = 200 + int(time_norm * 300)

                ax.scatter(x, y, z,
                          c=[color],
                          s=size,
                          marker='^',
                          alpha=0.9,
                          edgecolors='black',
                          linewidth=2.5)

        # === 2. 绘制其他节点 ===
        for node_id, node in self.nodes.items():
            if node.type == 'event':  # 事件节点已单独处理
                continue

            x, y, z = node.position
            color = type_colors.get(node.type, '#95A5A6')
            marker = type_markers.get(node.type, 'o')

            ax.scatter(x, y, z,
                      c=color,
                      s=300 if node.type == 'person' else 200,
                      marker=marker,
                      alpha=0.8,
                      edgecolors='black',
                      linewidth=2)

        # === 3. 计算避免重叠的标签位置 ===
        label_positions = self._calculate_label_positions(self.nodes, ax)

        # === 4. 添加标签（使用优化后的位置）===
        for node_id, node in self.nodes.items():
            x, y, z = node.position
            label_x, label_y, label_z = label_positions[node_id]
            
            # 根据节点类型设置标签样式
            if node.type == 'event':
                fontsize = 11
                fontweight = 'bold'
                bbox_color = 'lightyellow'
            elif node.type == 'person':
                fontsize = 10
                fontweight = 'bold'
                bbox_color = 'lightcoral'
            elif node.type == 'location':
                fontsize = 9
                fontweight = 'normal'
                bbox_color = 'lightgreen'
            else:  # object
                fontsize = 9
                fontweight = 'normal'
                bbox_color = 'lightblue'

            # 添加带背景框的标签
            ax.text(label_x, label_y, label_z,
                   node.label,
                   fontsize=fontsize,
                   ha='center',
                   fontweight=fontweight,
                   bbox=dict(boxstyle='round,pad=0.4',
                           facecolor=bbox_color,
                           edgecolor='black',
                           alpha=0.8,
                           linewidth=2))

            # 为事件节点添加醒目的时间戳
            if node.type == 'event' and node.timestamp:
                ax.text(label_x, label_y, label_z - 0.8,
                       f"⏰ {int(node.timestamp)}:00",
                       fontsize=10,
                       ha='center',
                       color='darkred',
                       fontweight='bold',
                       bbox=dict(boxstyle='round,pad=0.3',
                               facecolor='yellow',
                               alpha=0.85))

        # === 5. 绘制边 - 时间流用粗箭头 ===
        drawn_edges = set()
        for edge in self.edges:
            if edge.src_id not in self.nodes or edge.dst_id not in self.nodes:
                continue

            src_pos = self.nodes[edge.src_id].position
            dst_pos = self.nodes[edge.dst_id].position

            # 避免重复绘制同一条边
            edge_key = tuple(sorted([edge.src_id, edge.dst_id]))
            if edge_key in drawn_edges:
                continue
            drawn_edges.add(edge_key)

            color = relation_colors.get(edge.relation_type, '#CCCCCC')

            # 时间流用3D箭头（最重要！）
            if edge.relation_type == 'temporal_next':
                arrow = Arrow3D(
                    [src_pos[0], dst_pos[0]],
                    [src_pos[1], dst_pos[1]],
                    [src_pos[2], dst_pos[2]],
                    mutation_scale=35,  # 增大箭头
                    lw=5,              # 增大线宽
                    arrowstyle='-|>',
                    color=color,
                    alpha=0.95
                )
                ax.add_artist(arrow)
            else:
                # 其他关系用普通线
                ax.plot([src_pos[0], dst_pos[0]],
                       [src_pos[1], dst_pos[1]],
                       [src_pos[2], dst_pos[2]],
                       color=color,
                       linewidth=2.5 if edge.relation_type == 'said_by' else 2.0,
                       alpha=0.7,
                       linestyle='-')

        # === 6. 创建增强的时间轴可视化 ===
        self._create_time_axis_visualization(ax, event_nodes)

        # === 7. 创建时间序列可视化 ===
        self._create_temporal_sequence_visualization(ax, event_nodes)

        # 设置坐标轴标签 - 强调时间轴的长度
        ax.set_xlabel('X-axis: ENTITY Dimension\n(People, Objects)',
                     fontsize=13, fontweight='bold', labelpad=20)
        ax.set_ylabel('Y-axis: ⏰ TIME Dimension ⏰\n(Event Flow: 8h→13h | EXTENDED TIMELINE)',
                     fontsize=15, fontweight='bold', labelpad=20, color='darkred')
        ax.set_zlabel('Z-axis: SPACE Dimension\n(Scenes/Locations)',
                     fontsize=13, fontweight='bold', labelpad=20)

        # 设置标题
        ax.set_title('4D Memory Visualization - TIME-FLOW OPTIMIZED\n' +
                    '🔵 Early Events (Blue) → 🔴 Recent Events (Red)\n' +
                    '➤ Bold Green Arrows Show Time Direction | Enhanced Time Axis with Physical Label Layout',
                   fontsize=17, fontweight='bold', pad=30)

        # 设置视角 - 稍微降低仰角以展示更长的时间轴
        ax.view_init(elev=15, azim=55)

        # 设置坐标范围 - Y轴大幅拉长，Z轴提高避免标签遮挡
        ax.set_xlim([-5.5, 3.5])  # 扩展X轴以容纳时间轴
        ax.set_ylim([6, 20])       # 时间轴从6到20，跨度14单位！
        ax.set_zlim([0.5, 7])     # Z轴提高，避免标签遮挡底面

        # 添加网格
        ax.grid(True, alpha=0.3, linestyle='--')

        # 添加图例
        self._add_legend(ax, type_colors, type_markers, relation_colors)

        # 添加说明文字
        self._add_annotations(ax)

        # 调整布局
        plt.tight_layout()

        # 保存图片
        plt.savefig(save_path, dpi=200, bbox_inches='tight', facecolor='white')
        plt.close()

        print(f"✅ TIME-ENHANCED 3D visualization saved to: {save_path}")
        return save_path

    def _add_legend(self, ax, type_colors, type_markers, relation_colors):
        """添加图例"""
        legend_elements = []

        for node_type, color in type_colors.items():
            if node_type == 'person':
                legend_elements.append(plt.Line2D([0], [0], marker='o', color='w',
                                             markerfacecolor=color, markersize=12,
                                             label='Person (Entity)', linestyle='None'))
            elif node_type == 'object':
                legend_elements.append(plt.Line2D([0], [0], marker='s', color='w',
                                             markerfacecolor=color, markersize=12,
                                             label='Object (Entity)', linestyle='None'))
            elif node_type == 'event':
                legend_elements.append(plt.Line2D([0], [0], marker='^', color='w',
                                             markerfacecolor=color, markersize=12,
                                             label='Event (Time)', linestyle='None'))
            elif node_type == 'location':
                legend_elements.append(plt.Line2D([0], [0], marker='D', color='w',
                                             markerfacecolor=color, markersize=12,
                                             label='Location (Space)', linestyle='None'))

        relation_labels = {
            'appears_in': 'appears_in (Entity→Space)',
            'temporal_next': 'temporal_next (Time→Time)',
            'said_by': 'said_by (Entity→Voice)',
            'describes': 'describes (Semantic→Event)',
            'located_in': 'located_in (Event→Location)'
        }

        for relation, color in relation_colors.items():
            if relation in relation_labels:
                linestyle = '--' if relation == 'temporal_next' else '-'
                legend_elements.append(plt.Line2D([0], [0], color=color, linewidth=2.5,
                                             label=relation_labels[relation], linestyle=linestyle))

        ax.legend(handles=legend_elements,
                 loc='center left', bbox_to_anchor=(0.02, 0.98),
                 fontsize=10, framealpha=0.95, fancybox=True, shadow=True)

    def _add_annotations(self, ax):
        """添加说明文字 - 强调时间流与时空关系"""
        # 在左下角添加时间流说明
        ax.text2D(0.02, 0.20,
                  '⏰ TIME FLOW VISUALIZATION:\n' +
                  '━━━━━━━━━━━━━━━━━━━━━━━━━\n' +
                  '• Node Color: 🔵 Blue → 🔴 Red\n' +
                  '  (Early 8:00 → Recent 13:00)\n' +
                  '• Node Size: Larger = More Recent\n' +
                  '• Green Arrows: Time Direction\n' +
                  '• Left Scale: Hour Markers\n' +
                  '━━━━━━━━━━━━━━━━━━━━━━━━━\n' +
                  '📏 TIME AXIS IS EXTENDED!\n' +
                  '   Y-axis spans 14 units to\n' +
                  '   emphasize temporal flow',
                  transform=ax.transAxes,
                  fontsize=11, color='darkblue',
                  fontweight='bold',
                  bbox=dict(boxstyle='round,pad=0.7', facecolor='lightcyan',
                          edgecolor='darkblue', linewidth=2.5, alpha=0.95))

        # 在右下角添加4D说明
        ax.text2D(0.98, 0.20,
                  '4D MEMORY STRUCTURE\n' +
                  '━━━━━━━━━━━━━━━━━━━\n' +
                  'X: People/Objects\n' +
                  '   (Entities)\n' +
                  'Y: ⏰ TIME ⏰\n' +
                  '   (Event Sequence)\n' +
                  '   ** EXTENDED **\n' +
                  'Z: Space\n' +
                  '   (Scenes/Locations)\n' +
                  '━━━━━━━━━━━━━━━━━━━\n' +
                  'Lines: Relations\n' +
                  '       (4th Dimension)\n' +
                  '━━━━━━━━━━━━━━━━━━━\n' +
                  '🎯 Time vs Space:\n' +
                  '   Y-axis longer than\n' +
                  '   X & Z to emphasize\n' +
                  '   temporal primacy',
                  transform=ax.transAxes,
                  fontsize=10, ha='right',
                  fontweight='bold',
                  bbox=dict(boxstyle='round,pad=0.7', facecolor='lightyellow',
                          edgecolor='darkorange', linewidth=2.5, alpha=0.95))


def main():
    """主函数：执行优化后的可视化"""

    print("🚀 Starting TIME-ENHANCED 4D Memory Visualization...")
    print("=" * 70)

    # 创建输出目录
    output_dir = ".artifacts/4d_memory_time_enhanced"
    os.makedirs(output_dir, exist_ok=True)

    # 创建可视化器
    visualizer = FixedFourDMemoryVisualizer()

    # 创建3D图谱可视化
    print("\n📊 Creating TIME-FLOW-ENHANCED 3D visualization...")
    graph_3d_path = visualizer.visualize_3d_graph(os.path.join(output_dir, "3d_memory_time_enhanced.png"))

    print("\n" + "=" * 70)
    print("🎉 TIME-ENHANCED 4D Memory Visualization Complete!")
    print("=" * 70)

    print("\n📁 Generated files:")
    if os.path.exists(graph_3d_path):
        file_size = os.path.getsize(graph_3d_path) / 1024  # KB
        rel_path = os.path.relpath(graph_3d_path)
        print(f"   📊 {rel_path} ({file_size:.1f}KB)")

    print(f"\n📁 Output directory: {output_dir}")
    print("\n💡 KEY IMPROVEMENTS (Linus-style: eliminate special cases!):")
    print("   ✅ TIME GRADIENT: Events colored Blue→Red (early→recent)")
    print("   ✅ SIZE GRADIENT: Event nodes grow with time")
    print("   ✅ BOLD ARROWS: Green 3D arrows show time flow direction")
    print("   ✅ TIME SCALE: Hour markers on left side (8:00-13:00)")
    print("   ✅ SMART LABELS: Intelligent positioning to avoid overlap & axis")
    print("   ✅ VISUAL FOCUS: Time axis highlighted in red, clear annotations")
    print("   🎯 EXTENDED Y-AXIS: Time axis spans 14 units (vs X:8.5, Z:6.5)")
    print("   🎯 TIME DOMINANCE: Y-axis visually longer to show temporal primacy")
    print("\n🎯 RESULT: Time relationships are IMMEDIATELY OBVIOUS!")
    print("           Time-Space relationship is VISUALLY CLEAR!")


if __name__ == "__main__":
    main()
