#!/usr/bin/env python3
"""
快速Gemini性能测试 - 最小化版本

直接测试当前配置下的实际表现，不修改任何代码
"""

import time
from pathlib import Path

def test_current_config():
    """测试当前llm_provider配置的实际性能"""
    print("🔍 测试当前配置...")
    
    # 加载测试帧
    frames_dir = Path(".artifacts/frames/face")
    if not frames_dir.exists():
        frames_dir = Path(".artifacts/frames/clip")
    
    frames = list(frames_dir.glob("*.jpg"))[:12]
    if not frames:
        print("❌ 未找到测试帧")
        return
    
    print(f"✅ 加载{len(frames)}张测试帧")
    
    # 构造最小上下文
    ctx = {
        "slice": {
            "frames": [str(f) for f in frames],
            "sample_fps": 5.0,
            "segments": [{"index": 0, "start": 0.0, "end": 2.4, "frame_start": 0, "frame_end": 11}]
        },
        "routing_ctx": {
            "enable_llm_semantic": True,
            "llm_provider_name": "m3_style",
            "llm_semantic": {
                "prompt_profile": "rich_context",
                "attach_frames": 12,
                "batch": {
                    "mode": "multi",
                    "batches": 1,  # 只测试1个批次
                    "images_per_batch": 12
                }
            }
        }
    }
    
    # 测试Provider
    try:
        from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
        provider = M3StyleLLMProvider()
        
        print(f"\n⏱️ 开始计时...")
        t0 = time.time()
        
        result = provider.generate_structured(ctx)
        
        t1 = time.time()
        elapsed = t1 - t0
        
        print(f"\n✅ 完成！")
        print(f"   总耗时: {elapsed:.2f}s")
        print(f"   事件数: {len(result.get('semantic_timeline', []))}")
        
        # 分析
        if elapsed > 40:
            print(f"\n⚠️ 延迟过高 ({elapsed:.1f}s > 40s)")
            print(f"   可能原因:")
            print(f"   1. Base64编码+上传占用大量时间")
            print(f"   2. 网络带宽限制")
            print(f"   3. Gemini API限流")
            print(f"\n💡 建议:")
            print(f"   运行完整诊断: python modules/memorization_agent/scripts/diagnose_gemini_latency.py")
        elif elapsed > 15:
            print(f"\n⚡ 性能中等 ({elapsed:.1f}s)")
            print(f"   仍有优化空间（目标: <12s）")
        else:
            print(f"\n🚀 性能优秀 ({elapsed:.1f}s < 15s)")
        
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_current_config()