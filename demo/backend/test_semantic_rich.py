"""测试语义时序 - 丰富的数据"""
from services.semantic_timeline import SemanticTimelineExtractor
import json

# 创建更丰富的测试数据
rich_graph = {
    "nodes": [
        # Clip 0 - 开始场景
        {"id": 1, "label": "face_0", "type": "face", "timestamp": 0, "clip_id": 0},
        {"id": 2, "label": "face_1", "type": "face", "timestamp": 0, "clip_id": 0},
        {"id": 3, "label": "sofa", "type": "object", "timestamp": 0, "clip_id": 0},
        {"id": 4, "label": "phone", "type": "object", "timestamp": 0, "clip_id": 0},

        # Clip 1 - face_0 起身
        {"id": 5, "label": "face_0", "type": "face", "timestamp": 28, "clip_id": 1},
        {"id": 6, "label": "standing", "type": "action", "timestamp": 28, "clip_id": 1},
        {"id": 7, "label": "TV cabinet", "type": "object", "timestamp": 28, "clip_id": 1},

        # Clip 2 - face_0 回到沙发
        {"id": 8, "label": "face_0", "type": "face", "timestamp": 56, "clip_id": 2},
        {"id": 9, "label": "sitting", "type": "action", "timestamp": 56, "clip_id": 2},
        {"id": 10, "label": "sofa", "type": "object", "timestamp": 56, "clip_id": 2},

        # Clip 5 - 电视内容变化
        {"id": 11, "label": "TCL logo", "type": "object", "timestamp": 140, "clip_id": 5},
        {"id": 12, "label": "Olympic rings", "type": "object", "timestamp": 140, "clip_id": 5},

        # Clip 6 - 会员购买界面
        {"id": 13, "label": "VIP interface", "type": "object", "timestamp": 168, "clip_id": 6},
        {"id": 14, "label": "price", "type": "object", "timestamp": 168, "clip_id": 6},

        # Clip 7 - 节目分类
        {"id": 15, "label": "movie category", "type": "object", "timestamp": 196, "clip_id": 7},
        {"id": 16, "label": "TV series category", "type": "object", "timestamp": 196, "clip_id": 7},

        # Clip 8 - 电影列表
        {"id": 17, "label": "movie poster", "type": "object", "timestamp": 224, "clip_id": 8},
        {"id": 18, "label": "movie list", "type": "object", "timestamp": 224, "clip_id": 8},
    ],
    "edges": []
}

extractor = SemanticTimelineExtractor()
timeline = extractor.extract_from_graph(rich_graph, clip_count=72)

print("\n" + "="*80)
print("丰富数据测试 - 语义时序结果：")
print("="*80)
print(extractor.format_output(timeline))
