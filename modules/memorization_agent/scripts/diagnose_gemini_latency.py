#!/usr/bin/env python3
"""
Gemini API性能诊断工具

目标：精确测量各阶段耗时，定位46秒延迟的根因
- 图片读取/编码
- 网络上传
- API处理
- 响应解析

用法：
    python modules/memorization_agent/scripts/diagnose_gemini_latency.py
"""

import os
import time
import base64
from typing import List, Dict, Any
from pathlib import Path

# 模拟批处理配置
BATCH_SIZE = 12  # 每批12张图
TEST_FRAMES_DIR = ".artifacts/frames/face"  # 测试帧目录


def measure_time(func):
    """装饰器：测量函数执行时间"""
    def wrapper(*args, **kwargs):
        start = time.time()
        result = func(*args, **kwargs)
        elapsed = time.time() - start
        return result, elapsed
    return wrapper


@measure_time
def load_test_frames(count: int = BATCH_SIZE) -> List[str]:
    """加载测试帧路径"""
    frames_dir = Path(TEST_FRAMES_DIR)
    if not frames_dir.exists():
        # Fallback: 使用clip帧
        frames_dir = Path(".artifacts/frames/clip")
    
    frames = list(frames_dir.glob("*.jpg"))[:count]
    if not frames:
        raise FileNotFoundError(f"No test frames found in {frames_dir}")
    
    return [str(f) for f in frames]


@measure_time
def encode_images_base64(frame_paths: List[str]) -> List[str]:
    """方法1: Base64编码（当前方案）"""
    encoded = []
    for path in frame_paths:
        with open(path, "rb") as f:
            raw = f.read()
        b64 = base64.b64encode(raw).decode("ascii")
        data_url = f"data:image/jpeg;base64,{b64}"
        encoded.append(data_url)
    return encoded


@measure_time
def upload_to_gemini_files(frame_paths: List[str]) -> List[Any]:
    """方法2: Gemini Files API上传"""
    try:
        from google import genai
        client = genai.Client()
        
        uploaded = []
        for path in frame_paths:
            file_ref = client.files.upload(file=path)
            uploaded.append(file_ref)
        return uploaded
    except Exception as e:
        print(f"⚠️ Gemini Files API上传失败: {e}")
        return []


@measure_time
def prepare_bytes_parts(frame_paths: List[str]) -> List[Any]:
    """方法3: types.Part.from_bytes"""
    try:
        from google.genai import types
        
        parts = []
        for path in frame_paths:
            with open(path, "rb") as f:
                raw = f.read()
            part = types.Part.from_bytes(data=raw, mime_type='image/jpeg')
            parts.append(part)
        return parts
    except Exception as e:
        print(f"⚠️ from_bytes准备失败: {e}")
        return []


@measure_time
def call_gemini_with_base64(encoded_images: List[str]) -> str:
    """调用Gemini API（Base64方式）"""
    try:
        from google import genai
        client = genai.Client()
        
        # 构造消息
        contents = ["Describe these images briefly."]
        for i, img in enumerate(encoded_images, 1):
            contents.append({"type": "image_url", "image_url": {"url": img}})
        
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=contents
        )
        return response.text
    except Exception as e:
        return f"Error: {e}"


@measure_time
def call_gemini_with_files(uploaded_files: List[Any]) -> str:
    """调用Gemini API（Files方式）"""
    try:
        from google import genai
        client = genai.Client()
        
        contents = ["Describe these images briefly."] + uploaded_files
        
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=contents
        )
        return response.text
    except Exception as e:
        return f"Error: {e}"


@measure_time
def call_gemini_with_bytes(parts: List[Any]) -> str:
    """调用Gemini API（Bytes方式）"""
    try:
        from google import genai
        client = genai.Client()
        
        contents = ["Describe these images briefly."] + parts
        
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=contents
        )
        return response.text
    except Exception as e:
        return f"Error: {e}"


def format_size(bytes_count: int) -> str:
    """格式化字节数"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_count < 1024.0:
            return f"{bytes_count:.2f} {unit}"
        bytes_count /= 1024.0
    return f"{bytes_count:.2f} TB"


def diagnose():
    """主诊断流程"""
    print("=" * 70)
    print("🔍 Gemini API 性能诊断")
    print("=" * 70)
    
    # ===== 阶段0: 加载测试帧 =====
    print(f"\n📂 加载测试帧 (count={BATCH_SIZE})...")
    frames, t_load = load_test_frames(BATCH_SIZE)
    total_size = sum(os.path.getsize(f) for f in frames)
    print(f"   ✅ 加载完成: {len(frames)}张, 总大小={format_size(total_size)}, 耗时={t_load:.3f}s")
    
    # ===== 阶段1: Base64编码 =====
    print(f"\n🔐 方法1: Base64编码...")
    encoded, t_encode = encode_images_base64(frames)
    encoded_size = sum(len(e) for e in encoded)
    print(f"   编码完成: {format_size(encoded_size)}, 耗时={t_encode:.3f}s")
    print(f"   膨胀率: {encoded_size/total_size:.2f}x")
    
    # ===== 阶段2: Gemini Files上传 =====
    print(f"\n☁️ 方法2: Gemini Files API上传...")
    try:
        uploaded, t_upload = upload_to_gemini_files(frames)
        if uploaded:
            print(f"   ✅ 上传完成: {len(uploaded)}个file引用, 耗时={t_upload:.3f}s")
            print(f"   平均: {t_upload/len(uploaded):.3f}s/file")
        else:
            print(f"   ❌ 上传失败")
            uploaded = None
    except Exception as e:
        print(f"   ❌ 上传异常: {e}")
        uploaded = None
    
    # ===== 阶段3: from_bytes准备 =====
    print(f"\n📦 方法3: types.Part.from_bytes...")
    try:
        parts, t_parts = prepare_bytes_parts(frames)
        if parts:
            print(f"   ✅ 准备完成: {len(parts)}个Part, 耗时={t_parts:.3f}s")
        else:
            print(f"   ❌ 准备失败")
            parts = None
    except Exception as e:
        print(f"   ❌ 准备异常: {e}")
        parts = None
    
    # ===== API调用对比 =====
    print(f"\n" + "=" * 70)
    print("🚀 API调用性能对比")
    print("=" * 70)
    
    results = {}
    
    # 测试1: Base64方式
    print(f"\n[测试1] Base64 data URL方式")
    print(f"   上传量: {format_size(encoded_size)}")
    try:
        response1, t_api1 = call_gemini_with_base64(encoded)
        results['base64'] = {
            'total_time': t_encode + t_api1,
            'encode_time': t_encode,
            'api_time': t_api1,
            'upload_size': encoded_size,
            'success': 'Error' not in response1
        }
        print(f"   编码耗时: {t_encode:.3f}s")
        print(f"   API耗时: {t_api1:.3f}s")
        print(f"   总耗时: {t_encode + t_api1:.3f}s")
        print(f"   响应: {response1[:100]}...")
    except Exception as e:
        print(f"   ❌ 失败: {e}")
        results['base64'] = {'success': False, 'error': str(e)}
    
    # 测试2: Files API方式
    if uploaded:
        print(f"\n[测试2] Gemini Files API方式")
        print(f"   上传量: ~500B (file引用)")
        try:
            response2, t_api2 = call_gemini_with_files(uploaded)
            results['files'] = {
                'total_time': t_upload + t_api2,
                'upload_time': t_upload,
                'api_time': t_api2,
                'upload_size': 500,
                'success': 'Error' not in response2
            }
            print(f"   上传耗时: {t_upload:.3f}s")
            print(f"   API耗时: {t_api2:.3f}s")
            print(f"   总耗时: {t_upload + t_api2:.3f}s")
            print(f"   响应: {response2[:100]}...")
        except Exception as e:
            print(f"   ❌ 失败: {e}")
            results['files'] = {'success': False, 'error': str(e)}
    else:
        print(f"\n[测试2] 跳过（Files上传失败）")
    
    # 测试3: from_bytes方式
    if parts:
        print(f"\n[测试3] types.Part.from_bytes方式")
        print(f"   上传量: {format_size(total_size)} (原始字节)")
        try:
            response3, t_api3 = call_gemini_with_bytes(parts)
            results['bytes'] = {
                'total_time': t_parts + t_api3,
                'prepare_time': t_parts,
                'api_time': t_api3,
                'upload_size': total_size,
                'success': 'Error' not in response3
            }
            print(f"   准备耗时: {t_parts:.3f}s")
            print(f"   API耗时: {t_api3:.3f}s")
            print(f"   总耗时: {t_parts + t_api3:.3f}s")
            print(f"   响应: {response3[:100]}...")
        except Exception as e:
            print(f"   ❌ 失败: {e}")
            results['bytes'] = {'success': False, 'error': str(e)}
    else:
        print(f"\n[测试3] 跳过（from_bytes准备失败）")
    
    # ===== 性能总结 =====
    print(f"\n" + "=" * 70)
    print("📊 性能总结")
    print("=" * 70)
    
    successful = {k: v for k, v in results.items() if v.get('success')}
    if successful:
        best_method = min(successful.items(), key=lambda x: x[1]['total_time'])
        worst_method = max(successful.items(), key=lambda x: x[1]['total_time'])
        
        print(f"\n✅ 最快方法: {best_method[0].upper()}")
        print(f"   总耗时: {best_method[1]['total_time']:.3f}s")
        print(f"   上传量: {format_size(best_method[1]['upload_size'])}")
        
        print(f"\n🐌 最慢方法: {worst_method[0].upper()}")
        print(f"   总耗时: {worst_method[1]['total_time']:.3f}s")
        print(f"   上传量: {format_size(worst_method[1]['upload_size'])}")
        
        speedup = worst_method[1]['total_time'] / best_method[1]['total_time']
        print(f"\n⚡ 加速比: {speedup:.2f}x")
        
        # 详细对比表
        print(f"\n{'方法':<15} {'总耗时':<12} {'上传量':<15} {'API耗时':<12}")
        print("-" * 60)
        for method, data in successful.items():
            total_t = data['total_time']
            api_t = data.get('api_time', 0)
            size = format_size(data['upload_size'])
            print(f"{method:<15} {total_t:>10.3f}s  {size:<15} {api_t:>10.3f}s")
    else:
        print("\n❌ 所有方法均失败")
    
    # ===== 瓶颈分析 =====
    print(f"\n" + "=" * 70)
    print("🔬 瓶颈分析")
    print("=" * 70)
    
    if 'base64' in results and results['base64'].get('success'):
        data = results['base64']
        encode_ratio = data['encode_time'] / data['total_time']
        api_ratio = data['api_time'] / data['total_time']
        
        print(f"\nBase64方式时间分布:")
        print(f"  编码: {data['encode_time']:.3f}s ({encode_ratio*100:.1f}%)")
        print(f"  API: {data['api_time']:.3f}s ({api_ratio*100:.1f}%)")
        
        if api_ratio > 0.85:
            print(f"\n⚠️ 主要瓶颈: API调用/网络传输 ({api_ratio*100:.1f}%)")
            print(f"   建议: 使用Gemini Files API预上传（减少70-80%耗时）")
        elif encode_ratio > 0.3:
            print(f"\n⚠️ 编码开销显著 ({encode_ratio*100:.1f}%)")
            print(f"   建议: 使用from_bytes避免Base64膨胀")
    
    print(f"\n" + "=" * 70)
    print("✅ 诊断完成")
    print("=" * 70)


if __name__ == "__main__":
    try:
        diagnose()
    except Exception as e:
        print(f"\n❌ 诊断失败: {e}")
        import traceback
        traceback.print_exc()