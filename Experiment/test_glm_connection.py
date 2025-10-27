#!/usr/bin/env python3
"""
GLM API连接测试脚本
用于验证GLM-4.6 API连接是否正常
"""
import os
import sys
import requests
import json
import asyncio
from datetime import datetime

def test_glm_connection(api_key: str = None, model: str = "glm-4.6"):
    """测试GLM API连接"""

    print("🔍 GLM API连接测试")
    print("="*50)

    # API配置
    url = "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"

    if not api_key:
        api_key = os.environ.get('GLM_API_KEY')

    if not api_key:
        print("❌ 错误: 未设置API密钥")
        print("请设置环境变量 GLM_API_KEY 或直接传入api_key参数")
        return False

    # 请求配置
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "请用一句话回答: 系统连通性验证"}],
        "max_tokens": 64,
        "temperature": 0.0,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    print(f"📋 测试配置:")
    print(f"   API地址: {url}")
    print(f"   模型: {model}")
    print(f"   超时: 12秒")
    print()

    try:
        print("🚀 发送测试请求...")
        response = requests.post(url, json=payload, headers=headers, timeout=12)

        print(f"📊 响应状态: HTTP {response.status_code}")

        if response.ok:
            try:
                body = response.json()
                print("✅ API连接成功!")
                print()
                print("📋 响应详情:")
                print(f"   模型: {body.get('model', 'N/A')}")
                print(f"   用量: {body.get('usage', {})}")

                if 'choices' in body and len(body['choices']) > 0:
                    content = body['choices'][0]['message']['content']
                    print(f"   回答: {content}")
                    print()
                    print("🎉 GLM API工作正常，可以在notebook中使用!")
                    return True
                else:
                    print("⚠️  响应格式异常，但没有错误")
                    return False

            except json.JSONDecodeError:
                print("❌ 响应不是有效的JSON格式")
                print(f"原始响应: {response.text[:200]}...")
                return False
        else:
            print(f"❌ API请求失败: HTTP {response.status_code}")
            print(f"错误信息: {response.text[:200]}...")
            return False

    except requests.exceptions.Timeout:
        print("❌ 连接超时")
        print("可能的原因:")
        print("   - 网络连接问题")
        print("   - API服务器响应慢")
        print("   - 防火墙阻止了连接")
        return False

    except requests.exceptions.ConnectionError as e:
        print(f"❌ 连接错误: {e}")
        print("可能的原因:")
        print("   - API地址不正确")
        print("   - 网络连接问题")
        print("   - DNS解析失败")
        return False

    except Exception as e:
        print(f"❌ 未知错误: {e}")
        return False

def main():
    """主函数"""
    print(f"🕐 测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    # 从命令行参数或环境变量获取API密钥
    api_key = None
    if len(sys.argv) > 1:
        api_key = sys.argv[1]

    success = test_glm_connection(api_key)

    if success:
        print()
        print("💡 下一步:")
        print("1. 在notebook的GLM_API_KEY变量中设置您的API密钥")
        print("2. 重新运行notebook中的LLM初始化单元格")
        print("3. 享受真正的LLM驱动Agent体验!")
        sys.exit(0)
    else:
        print()
        print("💡 建议:")
        print("1. 检查API密钥是否正确")
        print("2. 确认网络连接正常")
        print("3. 检查API地址是否正确")
        print("4. 如果仍有问题，可以使用模拟模式继续测试")
        sys.exit(1)

if __name__ == "__main__":
    main()