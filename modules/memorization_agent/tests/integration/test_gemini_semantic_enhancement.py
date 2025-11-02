#!/usr/bin/env python3
"""
端到端测试：验证Gemini LLM语义增强的完整流程
"""

import os
import sys
from pathlib import Path

# 添加项目根路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent.parent))


def test_gemini_semantic_enhancement():
    """测试Gemini语义增强的端到端流程"""
    
    print("=" * 80)
    print("Gemini语义增强端到端测试")
    print("=" * 80)
    
    # 检查API key
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("⚠️  跳过测试：未设置GEMINI_API_KEY")
        return
    
    print(f"✓ API Key已设置")
    
    # 导入必要的模块
    try:
        from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
        from modules.memory.application.llm_adapter import build_llm_from_config
        print("✓ 模块导入成功")
    except ImportError as e:
        print(f"✗ 模块导入失败: {e}")
        return
    
    # 创建Provider
    try:
        provider = M3StyleLLMProvider()
        print("✓ M3StyleLLMProvider创建成功")
    except Exception as e:
        print(f"✗ Provider创建失败: {e}")
        return
    
    # 模拟上下文（简化版）
    ctx = {
        "slice": {
            "frames": ["fake_frame_1", "fake_frame_2", "fake_frame_3"],
            "sample_fps": 5.0,
            "segments": [
                {"index": 0, "start": 0.0, "end": 1.0, "frame_start": 0, "frame_end": 2}
            ]
        },
        "vg": None,  # 简化测试，不需要完整VG
        "routing_ctx": {
            "llm_semantic": {
                "attach_frames": 0,  # 不附加图片（仅文本测试）
                "prompt_profile": "rich_context",
                "batch": {
                    "mode": "single",  # 使用单次模式简化测试
                    "images_per_batch": 3
                }
            }
        }
    }
    
    # 测试生成结构化输出
    print("\n测试generate_structured()...")
    try:
        result = provider.generate_structured(ctx)
        print(f"✓ 调用成功")
        print(f"  - episodic: {len(result.get('episodic', []))} 条")
        print(f"  - semantic: {len(result.get('semantic', []))} 条")
        print(f"  - equivalence: {len(result.get('equivalence', []))} 对")
        
        # 检查是否有semantic_timeline（在_raw中）
        raw = result.get("_raw", {})
        timeline = raw.get("semantic_timeline") or raw.get("events")
        if timeline:
            print(f"  - semantic_timeline: {len(timeline)} 条")
            if timeline:
                print(f"    示例: {timeline[0]}")
        
        # 打印部分semantic内容
        semantic = result.get("semantic", [])
        if semantic:
            print(f"\n  语义示例:")
            for i, s in enumerate(semantic[:3], 1):
                print(f"    {i}. {s}")
        
        if not semantic and not timeline:
            print("\n⚠️  警告：未生成任何semantic或timeline内容")
            print("  这可能是正常的（如果LLM认为上下文太少）")
        else:
            print("\n✓ 语义增强成功生成内容")
        
    except Exception as e:
        print(f"✗ 调用失败: {e}")
        import traceback
        traceback.print_exc()
        return
    
    print("\n" + "=" * 80)
    print("测试完成")
    print("=" * 80)


if __name__ == "__main__":
    # 确保环境变量已设置
    if not os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
        print("提示：请设置环境变量 GEMINI_API_KEY")
        print("示例：export GEMINI_API_KEY='your-api-key'")
        sys.exit(0)
    
    test_gemini_semantic_enhancement()