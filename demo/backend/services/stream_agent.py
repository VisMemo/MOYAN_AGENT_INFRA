"""
流式思考记忆 Agent 实现 - 保留版本
基于 LLM 的智能搜索与问答系统，展示完整的思考过程

注意：此文件保留用于向后兼容性。
新的FastMemoryAgent实现请参考 fast_agent.py
"""

import json
import asyncio
import time
from typing import AsyncGenerator, Dict, Any, List
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

app = FastAPI()

class ChatRequest(BaseModel):
    message: str
    job_id: str = None

class ThinkingStep(BaseModel):
    stage: str
    content: str
    metadata: Dict[str, Any] = None

# 模拟记忆数据库
MOCK_MEMORY_DATA = {
    "视频分析": [
        {"id": 1, "content": "视频中出现了一个人物特写场景", "type": "场景", "timestamp": "2024-11-05T10:00:00"},
        {"id": 2, "content": "室内环境中有对话发生", "type": "场景", "timestamp": "2024-11-05T10:01:00"},
        {"id": 3, "content": "检测到人物动作和移动", "type": "动作", "timestamp": "2024-11-05T10:02:00"},
    ],
    "语义理解": [
        {"id": 4, "content": "人物表情显示为开心或满意", "type": "表情", "timestamp": "2024-11-05T10:00:30"},
        {"id": 5, "content": "对话内容涉及产品介绍", "type": "语义", "timestamp": "2024-11-05T10:01:30"},
    ],
    "时序关系": [
        {"id": 6, "content": "人物特写后出现室内场景", "type": "时序", "timestamp": "2024-11-05T10:00:00"},
        {"id": 7, "content": "对话与动作同步发生", "type": "时序", "timestamp": "2024-11-05T10:01:00"},
    ]
}

STAGE_CONFIG = {
    "understanding": {
        "label": "理解问题",
        "description": "正在分析您的问题和上下文",
        "duration": 0.3
    },
    "planning": {
        "label": "制定策略",
        "description": "制定记忆搜索和推理策略",
        "duration": 0.5
    },
    "searching": {
        "label": "搜索记忆",
        "description": "在记忆库中搜索相关内容",
        "duration": 1.0
    },
    "reflecting": {
        "label": "分析结果",
        "description": "分析搜索到的记忆片段",
        "duration": 0.8
    },
    "generating": {
        "label": "生成回答",
        "description": "整合信息并生成自然语言回答",
        "duration": 1.2
    }
}

async def search_memory(query: str) -> List[Dict[str, Any]]:
    """搜索记忆库"""
    results = []
    query_lower = query.lower()

    # 关键词匹配
    keywords = {
        "场景": ["场景", "环境", "背景", "位置"],
        "人物": ["人物", "人", "主角", "演员"],
        "动作": ["动作", "行为", "活动", "移动"],
        "对话": ["对话", "说话", "交流", "聊天"],
        "表情": ["表情", "情绪", "心情", "状态"],
        "产品": ["产品", "商品", "物品", "东西"],
        "分析": ["分析", "解释", "说明", "理解"]
    }

    for category, keyword_list in keywords.items():
        if any(keyword in query_lower for keyword in keyword_list):
            # 返回该类别的记忆
            if category in MOCK_MEMORY_DATA:
                results.extend(MOCK_MEMORY_DATA[category])

    # 如果没有匹配到特定类别，返回所有记忆
    if not results:
        for category_data in MOCK_MEMORY_DATA.values():
            results.extend(category_data)

    return results

async def generate_answer(results: List[Dict[str, Any]], query: str) -> AsyncGenerator[str, None]:
    """生成流式回答"""
    # 基础回答模板
    base_responses = {
        "场景": "根据记忆分析，视频中出现了以下场景：\n\n",
        "人物": "视频中的人物表现如下：\n\n",
        "动作": "观察到的人物动作包括：\n\n",
        "对话": "关于对话内容，记忆显示：\n\n",
        "表情": "人物的表情状态为：\n\n",
        "产品": "产品相关的信息：\n\n",
        "分析": "综合分析结果：\n\n"
    }

    # 按类型分组结果
    grouped = {}
    for result in results:
        result_type = result.get("type", "其他")
        if result_type not in grouped:
            grouped[result_type] = []
        grouped[result_type].append(result)

    # 生成流式回答
    for type_name, type_results in grouped.items():
        if type_name in base_responses:
            yield base_responses[type_name]
            await asyncio.sleep(0.1)

            for result in type_results:
                content = result.get("content", "")
                timestamp = result.get("timestamp", "")

                formatted = f"• {content}（时间：{timestamp}）\n"
                for char in formatted:
                    yield char
                    await asyncio.sleep(0.02)

                await asyncio.sleep(0.3)

    # 总结
    yield "\n\n总结："
    summary = f"\n我共找到了 {len(results)} 条相关记忆。\n基于这些信息，"

    if "场景" in grouped:
        summary += "视频主要展现了特定的场景环境；"
    if "人物" in grouped:
        summary += "人物表现活跃；"
    if "对话" in grouped:
        summary += "包含重要对话内容；"

    summary += "这些信息为理解视频内容提供了有价值的参考。"

    for char in summary:
        yield char
        await asyncio.sleep(0.02)

@app.post("/api/chat/stream")
async def stream_chat(request: ChatRequest):
    """流式聊天端点 - 展示完整的思考过程"""

    async def event_stream():
        """生成SSE事件流"""
        query = request.message

        try:
            # 阶段1: 理解问题
            stage = STAGE_CONFIG["understanding"]
            yield f"event: thinking\n"
            yield f"data: {json.dumps({\n                'type': 'thinking',\n                'stage': 'understanding',\n                'content': f'正在分析您的问题："{query}"',\n                'metadata': {\n                    'query': query,\n                    'timestamp': datetime.now().isoformat()\n                }\n            })}\n\n"
            await asyncio.sleep(stage["duration"])

            # 阶段2: 制定搜索策略
            stage = STAGE_CONFIG["planning"]
            yield f"event: thinking\n"
            yield f"data: {json.dumps({\n                'type': 'thinking',\n                'stage': 'planning',\n                'content': f'制定搜索策略：关键词匹配 + 语义检索',\n                'metadata': {\n                    'strategy': 'keyword_matching + semantic_search',\n                    'categories': ['场景', '人物', '动作', '对话', '表情', '产品', '分析']\n                }\n            })}\n\n"
            await asyncio.sleep(stage["duration"])

            # 阶段3: 搜索记忆
            stage = STAGE_CONFIG["searching"]
            search_results = await search_memory(query)
            yield f"event: thinking\n"
            yield f"data: {json.dumps({\n                'type': 'thinking',\n                'stage': 'searching',\n                'content': f'在 {len(search_results)} 个记忆片段中找到相关结果',\n                'metadata': {\n                    'result_count': len(search_results),\n                    'categories_found': list(set(r.get('type') for r in search_results))\n                }\n            })}\n\n"
            await asyncio.sleep(stage["duration"])

            # 阶段4: 分析结果
            stage = STAGE_CONFIG["reflecting"]
            yield f"event: thinking\n"
            yield f"data: {json.dumps({\n                'type': 'thinking',\n                'stage': 'reflecting',\n                'content': f'分析 {len(search_results)} 条记忆片段的相关性和重要性',\n                'metadata': {\n                    'analysis_type': 'relevance + importance',\n                    'filters': ['时序', '语义', '类型']\n                }\n            })}\n\n"
            await asyncio.sleep(stage["duration"])

            # 阶段5: 生成回答
            stage = STAGE_CONFIG["generating"]
            yield f"event: thinking\n"
            yield f"data: {json.dumps({\n                'type': 'thinking',\n                'stage': 'generating',\n                'content': '整合信息并生成自然语言回答...',\n                'metadata': {\n                    'format': 'structured_response',\n                    'include_timestamps': True\n                }\n            })}\n\n"
            await asyncio.sleep(0.2)  # 给思考过程一点时间

            # 生成流式回答
            async for chunk in generate_answer(search_results, query):
                yield f"event: content\n"
                yield f"data: {json.dumps({\n                    'type': 'content',\n                    'payload': chunk\n                })}\n\n"
                await asyncio.sleep(0.01)  # 控制流速

            # 完成
            yield f"event: complete\n"
            yield f"data: {json.dumps({\n                'type': 'complete',\n                'metadata': {\n                    'total_time': 3.8,\n                    'search_results': len(search_results)\n                }\n            })}\n\n"

        except Exception as e:
            yield f"event: error\n"
            yield f"data: {json.dumps({\n                'type': 'error',\n                'message': str(e)\n            })}\n\n"

    headers = {
        "Cache-Control": "no-cache",
        "Content-Type": "text/event-stream",
        "Connection": "keep-alive",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "*",
    }

    return StreamingResponse(event_stream(), headers=headers)

@app.get("/api/chat/stream")
async def get_stream_info():
    """获取流式API信息"""
    return {
        "endpoint": "/api/chat/stream",
        "method": "POST",
        "description": "流式记忆 Agent 聊天 API",
        "stages": STAGE_CONFIG,
        "features": [
            "完整思考过程展示",
            "流式回答生成",
            "多模态记忆检索",
            "结构化响应"
        ]
    }

if __name__ == "__main__":
    import uvicorn
    print("⚠️  注意：stream_agent.py 是保留版本")
    print("新的FastMemoryAgent实现请参考 fast_agent.py")
    uvicorn.run(app, host="0.0.0.0", port=8000)
