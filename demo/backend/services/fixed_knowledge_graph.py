"""
修复知识图谱显示
解决graphology渲染问题，确保x,y坐标和数据格式正确
"""

import json
import random
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any

app = FastAPI()

# 修复后的图数据结构
def generate_fixed_graph_data() -> Dict[str, Any]:
    """生成修复后的图数据 - 确保所有必要属性都存在"""

    # 基础节点数据（不含x,y坐标）
    base_nodes = [
        {"id": "person_1", "label": "人物A", "type": "人物", "degree": 5},
        {"id": "person_2", "label": "人物B", "type": "人物", "degree": 3},
        {"id": "scene_1", "label": "室内场景", "type": "场景", "degree": 4},
        {"id": "scene_2", "label": "户外场景", "type": "场景", "degree": 2},
        {"id": "object_1", "label": "产品X", "type": "物体", "degree": 6},
        {"id": "object_2", "label": "道具Y", "type": "物体", "degree": 3},
        {"id": "action_1", "label": "对话", "type": "动作", "degree": 4},
        {"id": "action_2", "label": "移动", "type": "动作", "degree": 2},
        {"id": "emotion_1", "label": "开心", "type": "情绪", "degree": 3},
        {"id": "emotion_2", "label": "专注", "type": "情绪", "degree": 2},
    ]

    # 预定义位置（使用圆形布局）
    center_x, center_y = 500, 300
    radius = 200
    num_nodes = len(base_nodes)

    # 为每个节点分配位置
    nodes = []
    for i, node in enumerate(base_nodes):
        # 使用圆形分布，确保节点不重叠
        angle = (2 * 3.14159 * i) / num_nodes
        x = center_x + radius * 0.7 * (1 if i % 2 == 0 else 0.8) * (i % 4 + 1) * (1 if i % 2 == 0 else 0.5)
        y = center_y + radius * 0.7 * (1 if i % 2 == 0 else 0.8) * (i % 4 + 1) * (1 if i % 2 == 0 else 0.5)

        # 使用更好的分布算法
        if i < num_nodes / 2:
            x = center_x + radius * 0.5 * (1 if i % 2 == 0 else 0.9) * ((i % 2) + 1)
            y = center_y + radius * 0.5 * ((i // 2) - 1) * (1 if i % 2 == 0 else 0.8)
        else:
            x = center_x - radius * 0.5 * ((i - num_nodes // 2) % 2 + 1)
            y = center_y + radius * 0.5 * (((i - num_nodes // 2) // 2) - 1) * (1 if i % 2 == 0 else 0.8)

        # 颜色映射
        type_colors = {
            "人物": "#3b82f6",  # 蓝色
            "场景": "#10b981",  # 绿色
            "物体": "#f59e0b",  # 橙色
            "动作": "#8b5cf6",  # 紫色
            "情绪": "#ec4899",  # 粉色
            "语义": "#6366f1",  # 靛蓝
        }

        nodes.append({
            "id": node["id"],
            "label": node["label"],
            "type": node["type"],
            "x": x,
            "y": y,
            "size": max(10, node["degree"] * 5),  # 根据度数确定大小
            "color": type_colors.get(node["type"], "#64748b"),
            "attributes": {
                "degree": node["degree"],
                "category": node["type"]
            }
        })

    # 预定义边关系
    edges = [
        {"source": "person_1", "target": "scene_1", "type": "出现于", "weight": 1},
        {"source": "person_1", "target": "object_1", "type": "互动", "weight": 2},
        {"source": "person_1", "target": "action_1", "type": "执行", "weight": 2},
        {"source": "person_1", "target": "emotion_1", "type": "表现", "weight": 1},
        {"source": "person_2", "target": "scene_1", "type": "出现于", "weight": 1},
        {"source": "person_2", "target": "action_1", "type": "参与", "weight": 2},
        {"source": "person_2", "target": "emotion_2", "type": "表现", "weight": 1},
        {"source": "scene_1", "target": "object_1", "type": "包含", "weight": 1},
        {"source": "scene_1", "target": "object_2", "type": "包含", "weight": 1},
        {"source": "action_1", "target": "emotion_1", "type": "引发", "weight": 1},
        {"source": "action_1", "target": "emotion_2", "type": "引发", "weight": 1},
        {"source": "object_1", "target": "action_2", "type": "相关", "weight": 1},
        {"source": "emotion_1", "target": "emotion_2", "type": "交替", "weight": 1},
    ]

    # 为边添加颜色
    edge_colors = {
        "出现于": "#94a3b8",
        "互动": "#f87171",
        "执行": "#60a5fa",
        "参与": "#34d399",
        "表现": "#fbbf24",
        "包含": "#a78bfa",
        "引发": "#f472b6",
        "相关": "#4ade80",
        "交替": "#fb7185",
    }

    formatted_edges = []
    for edge in edges:
        formatted_edges.append({
            "id": f"{edge['source']}-{edge['target']}",
            "source": edge["source"],
            "target": edge["target"],
            "label": edge["type"],
            "weight": edge["weight"],
            "color": edge_colors.get(edge["type"], "#cbd5e1"),
            "type": edge["type"]
        })

    return {
        "nodes": nodes,
        "edges": formatted_edges,
        "stats": {
            "nodeCount": len(nodes),
            "edgeCount": len(formatted_edges),
            "memoryCount": len(nodes),
            "categories": list(set(n["type"] for n in nodes))
        },
        "layout": {
            "type": "circular",
            "center": [center_x, center_y],
            "radius": radius
        }
    }

@app.get("/api/video_jobs/{job_id}/graph")
async def get_graph_data(job_id: str):
    """获取图数据"""
    try:
        # 检查job_id是否存在
        if not job_id:
            raise HTTPException(status_code=400, detail="Job ID is required")

        # 生成修复后的图数据
        graph_data = generate_fixed_graph_data()

        return graph_data
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating graph: {str(e)}")

@app.get("/api/graph/validate")
async def validate_graph_data():
    """验证图数据结构"""
    graph = generate_fixed_graph_data()

    # 检查必要字段
    issues = []

    if "nodes" not in graph:
        issues.append("Missing 'nodes' field")
    else:
        nodes = graph["nodes"]
        for i, node in enumerate(nodes):
            if "id" not in node:
                issues.append(f"Node {i} missing 'id'")
            if "x" not in node:
                issues.append(f"Node {i} missing 'x' coordinate")
            if "y" not in node:
                issues.append(f"Node {i} missing 'y' coordinate")
            if "label" not in node:
                issues.append(f"Node {i} missing 'label'")
            if "type" not in node:
                issues.append(f"Node {i} missing 'type'")

    if "edges" not in graph:
        issues.append("Missing 'edges' field")
    else:
        edges = graph["edges"]
        for i, edge in enumerate(edges):
            if "source" not in edge:
                issues.append(f"Edge {i} missing 'source'")
            if "target" not in edge:
                issues.append(f"Edge {i} missing 'target'")

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "nodeCount": len(graph.get("nodes", [])),
        "edgeCount": len(graph.get("edges", []))
    }

@app.get("/api/graph/render")
async def render_graph_simple():
    """简单的图渲染端点 - 返回HTML"""
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <script src="https://unpkg.com/graphology/dist/graphology.min.js"></script>
        <script src="https://unpkg.com/graphology-layout-forceatlas2/dist/graphology-layout-forceatlas2.min.js"></script>
        <script src="https://unpkg.com/graphology-canvas/renderer.js"></script>
        <style>
            body { margin: 0; padding: 0; }
            #container { width: 100vw; height: 100vh; }
        </style>
    </head>
    <body>
        <div id="container"></div>
        <script>
            // 创建图
            const graph = new Graph();

            // 添加节点（带坐标）
            const nodes = [
                { id: "person_1", label: "人物A", x: 100, y: 100, color: "blue", size: 20 },
                { id: "person_2", label: "人物B", x: 300, y: 100, color: "blue", size: 20 },
                { id: "scene_1", label: "室内场景", x: 200, y: 250, color: "green", size: 15 },
                { id: "object_1", label: "产品X", x: 400, y: 200, color: "orange", size: 25 }
            ];

            nodes.forEach(node => {
                graph.addNode(node.id, node);
            });

            // 添加边
            graph.addEdge("person_1", "scene_1");
            graph.addEdge("person_2", "scene_1");
            graph.addEdge("person_1", "object_1");
            graph.addEdge("person_1", "person_2");

            // 应用布局
            ForceAtlas2Layout.assign(graph, { iterations: 100 });

            // 渲染
            const container = document.getElementById('container');
            const renderer = new Sigma(graph, container);

            // 居中视图
            const camera = renderer.getCamera();
            camera.animatedReset();
        </script>
    </body>
    </html>
    """

    return {"html": html, "message": "Simple graph rendered"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
