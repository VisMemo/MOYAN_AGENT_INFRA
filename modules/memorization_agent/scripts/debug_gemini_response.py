#!/usr/bin/env python3
"""
Gemini响应诊断脚本：捕获并分析Gemini API的原始响应结构
"""

import os
import sys
import json
from pathlib import Path

# 添加项目根路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

def test_gemini_response():
    """测试Gemini API的响应格式"""
    print("=" * 80)
    print("Gemini API响应诊断")
    print("=" * 80)
    
    # 1. 检查环境变量
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("❌ 错误：未设置GOOGLE_API_KEY或GEMINI_API_KEY")
        return
    
    print(f"✓ API Key已设置: {api_key[:8]}...")
    
    # 2. 测试Gemini SDK
    try:
        from google import genai
        from google.genai import types
        print("✓ Google GenAI SDK已导入")
    except ImportError as e:
        print(f"❌ 错误：无法导入Google GenAI SDK: {e}")
        print("   请安装: pip install google-generativeai")
        return
    
    # 3. 创建客户端
    try:
        client = genai.Client(api_key=api_key)
        print("✓ Gemini客户端已创建")
    except Exception as e:
        print(f"❌ 错误：无法创建Gemini客户端: {e}")
        return
    
    # 4. 测试简单文本请求
    print("\n" + "-" * 80)
    print("测试1：简单文本请求（无response_format）")
    print("-" * 80)
    
    test_prompt = "请用JSON格式返回一个简单的事实列表，键为'facts'，值为包含1-3个中文短句的数组。"
    
    try:
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")
        print(f"使用模型: {model}")
        print(f"提示词: {test_prompt}")
        
        # 调用API
        resp = client.models.generate_content(
            model=model,
            contents=[test_prompt]
        )
        
        # 打印原始响应的类型和属性
        print(f"\n响应类型: {type(resp)}")
        print(f"响应属性: {dir(resp)}")
        
        # 尝试获取text属性
        text_attr = getattr(resp, "text", None)
        print(f"\nresp.text 类型: {type(text_attr)}")
        print(f"resp.text 内容:\n{text_attr}")
        
        # 尝试其他可能的属性
        for attr in ["candidates", "parts", "content", "result"]:
            val = getattr(resp, attr, None)
            if val is not None:
                print(f"\nresp.{attr} 存在:")
                print(f"  类型: {type(val)}")
                if hasattr(val, "__len__") and len(val) <= 5:
                    print(f"  内容: {val}")
                else:
                    print(f"  内容: {str(val)[:200]}...")
        
        # 尝试JSON解析
        if text_attr and isinstance(text_attr, str):
            print(f"\n尝试JSON解析:")
            try:
                parsed = json.loads(text_attr)
                print(f"✓ JSON解析成功:")
                print(json.dumps(parsed, indent=2, ensure_ascii=False))
            except json.JSONDecodeError as e:
                print(f"✗ JSON解析失败: {e}")
                # 尝试提取JSON
                import re
                match = re.search(r'\{[\s\S]*\}', text_attr)
                if match:
                    try:
                        parsed = json.loads(match.group(0))
                        print(f"✓ 提取后JSON解析成功:")
                        print(json.dumps(parsed, indent=2, ensure_ascii=False))
                    except:
                        print("✗ 提取后仍无法解析")
        
    except Exception as e:
        print(f"❌ 请求失败: {e}")
        import traceback
        traceback.print_exc()
    
    # 5. 测试带图片的请求
    print("\n" + "-" * 80)
    print("测试2：带图片的多模态请求")
    print("-" * 80)
    
    # 创建一个1x1像素的测试图片(base64)
    test_image_b64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    
    try:
        # 转换为Gemini的Part格式
        import base64
        head, b64_data = test_image_b64.split(",", 1)
        mime = "image/png"
        raw = base64.b64decode(b64_data)
        img_part = types.Part.from_bytes(data=raw, mime_type=mime)
        
        contents = [
            "请描述这张图片并以JSON格式返回：{\"description\": \"...\", \"semantic_timeline\": [{\"text\": \"...\", \"images\": [\"img1\"]}]}",
            img_part
        ]
        
        resp = client.models.generate_content(
            model=model,
            contents=contents
        )
        
        text_attr = getattr(resp, "text", None)
        print(f"响应文本:\n{text_attr}")
        
        # 尝试JSON解析
        if text_attr and isinstance(text_attr, str):
            try:
                import re
                # 先尝试提取JSON
                json_match = re.search(r'\{[\s\S]*\}', text_attr)
                if json_match:
                    parsed = json.loads(json_match.group(0))
                    print(f"\n✓ JSON解析成功:")
                    print(json.dumps(parsed, indent=2, ensure_ascii=False))
                    
                    # 检查semantic_timeline
                    timeline = parsed.get("semantic_timeline") or parsed.get("events")
                    if timeline:
                        print(f"\n✓ 找到semantic_timeline: {len(timeline)}条")
                    else:
                        print(f"\n✗ 未找到semantic_timeline或events字段")
                else:
                    print(f"\n✗ 无法从响应中提取JSON对象")
            except Exception as e:
                print(f"\n✗ JSON处理失败: {e}")
        
    except Exception as e:
        print(f"❌ 多模态请求失败: {e}")
        import traceback
        traceback.print_exc()
    
    print("\n" + "=" * 80)
    print("诊断完成")
    print("=" * 80)

if __name__ == "__main__":
    test_gemini_response()