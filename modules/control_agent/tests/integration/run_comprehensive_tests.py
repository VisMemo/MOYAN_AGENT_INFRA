#!/usr/bin/env python3
"""
OpenRouter 综合性 E2E 测试运行器
使用 OpenRouter API (Kimi K2 Free) 运行所有测试场景并生成详细交互数据报告
"""

import os
import sys
import subprocess
import json
import time
from datetime import datetime
from pathlib import Path


def setup_openrouter_environment():
    """设置 OpenRouter 环境变量"""
    os.environ["E2E_OPENROUTER"] = "1"
    os.environ["E2E_GLM"] = "1"  # 保持GLM兼容
    os.environ["OPENROUTER_API_KEY"] = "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"
    os.environ["OPENROUTER_MODEL"] = "x-ai/grok-4-fast"  # 使用Grok模型
    
    print("✅ OpenRouter 环境变量配置完成:")
    print(f"   - E2E_OPENROUTER: {os.environ['E2E_OPENROUTER']}")
    print(f"   - E2E_GLM: {os.environ['E2E_GLM']}")
    print(f"   - OPENROUTER_MODEL: {os.environ['OPENROUTER_MODEL']}")
    print(f"   - API Key: {'*' * 50}...{os.environ['OPENROUTER_API_KEY'][-10:]}")
    print()


class TestRunner:
    """综合测试运行器 - OpenRouter 增强版"""

    def __init__(self):
        self.test_results = {}
        self.start_time = time.time()
        self.session_id = f"openrouter_comprehensive_test_{int(time.time())}"

    def run_test_suite(self, test_name: str, test_file: str, env_vars: dict = None) -> dict:
        """运行单个测试套件 - 实时显示输出"""
        print(f"\n{'='*80}")
        print(f"🧪 运行测试套件: {test_name}")
        print(f"   测试文件: {test_file}")
        print(f"{'='*80}\n")

        # 准备环境变量
        env = os.environ.copy()
        if env_vars:
            env.update(env_vars)

        test_start_time = time.time()

        try:
            # 运行测试 - 实时显示输出
            cmd = [sys.executable, "-m", "pytest", test_file, "-v", "-s", "--tb=short", "--capture=no"]
            
            print(f"📋 执行命令: {' '.join(cmd)}\n")
            
            result = subprocess.run(
                cmd,
                env=env,
                capture_output=False,  # 实时显示到终端
                text=True,
                timeout=300  # 5分钟超时
            )

            test_duration = time.time() - test_start_time

            # 解析结果 - 由于没有捕获输出，我们简化统计
            test_result = {
                "test_name": test_name,
                "test_file": test_file,
                "return_code": result.returncode,
                "success": result.returncode == 0,
                "duration_seconds": test_duration,
                "errors": [] if result.returncode == 0 else [f"测试失败，返回码: {result.returncode}"],
                "timestamp": datetime.now().isoformat()
            }

            if result.returncode == 0:
                print(f"\n✅ 测试套件完成: {test_name} (耗时: {test_duration:.2f}s)")
            else:
                print(f"\n❌ 测试套件失败: {test_name} (返回码: {result.returncode})")

            return test_result

        except subprocess.TimeoutExpired:
            error_msg = f"测试超时 (5分钟): {test_name}"
            print(f"\n⏱️  {error_msg}")
            return {
                "test_name": test_name,
                "test_file": test_file,
                "return_code": -1,
                "success": False,
                "duration_seconds": 300,
                "errors": [error_msg],
                "timestamp": datetime.now().isoformat()
            }

        except Exception as e:
            error_msg = f"测试执行异常: {str(e)}"
            print(f"\n❌ {error_msg}")
            return {
                "test_name": test_name,
                "test_file": test_file,
                "return_code": -2,
                "success": False,
                "duration_seconds": 0,
                "errors": [error_msg],
                "timestamp": datetime.now().isoformat()
            }

    def collect_interaction_logs(self) -> list:
        """收集交互日志文件"""
        log_files = []
        temp_dir = Path("/tmp")

        # 查找所有相关的日志文件 - 更新模式以匹配实际文件名
        patterns = [
            "openrouter_e2e_*.json",
            "glm_e2e_*.json",
            "*_e2e_interaction_*.json"
        ]

        print(f"\n🔍 正在搜索交互日志文件...")
        for pattern in patterns:
            found_files = list(temp_dir.glob(pattern))
            print(f"   模式 '{pattern}': 找到 {len(found_files)} 个文件")
            for log_file in found_files:
                try:
                    # 只收集最近的文件（最近1小时内）
                    mtime = log_file.stat().st_mtime
                    if time.time() - mtime < 3600:  # 1小时内
                        with open(log_file, 'r', encoding='utf-8') as f:
                            log_data = json.load(f)
                            log_files.append({
                                "file_name": log_file.name,
                                "file_path": str(log_file),
                                "data": log_data,
                                "modified_time": datetime.fromtimestamp(mtime).isoformat()
                            })
                except Exception as e:
                    print(f"   ⚠️  无法读取日志文件 {log_file}: {e}")

        # 按修改时间排序（最新的在前）
        log_files.sort(key=lambda x: x.get("modified_time", ""), reverse=True)
        print(f"✅ 共收集到 {len(log_files)} 个交互日志文件\n")
        return log_files

    def display_detailed_interaction_logs(self, log_files: list):
        """详细展示交互日志 - 微观数据分析"""
        print(f"\n{'='*80}")
        print(f"📊 详细交互数据分析")
        print(f"{'='*80}\n")

        if not log_files:
            print("⚠️  未找到交互日志文件")
            return

        for idx, log_file in enumerate(log_files, 1):
            print(f"\n{'▼'*80}")
            print(f"📄 日志文件 #{idx}: {log_file['file_name']}")
            print(f"   路径: {log_file['file_path']}")
            print(f"{'─'*80}\n")

            data = log_file['data']

            # 显示基本元数据
            metadata_items = [
                ('🔑 Session ID', 'session_id'),
                ('🎬 测试场景', 'test_scenario'),
                ('⏱️  总耗时', 'total_duration_ms', lambda x: f"{x:.2f}ms"),
                ('📝 总步骤数', 'total_steps'),
                ('🤖 模型', 'model'),
                ('🏷️  Provider', 'provider')
            ]

            for emoji_label, key, *formatter in metadata_items:
                if key in data:
                    value = data[key]
                    if formatter:
                        value = formatter[0](value)
                    print(f"   {emoji_label}: {value}")

            # 显示交互步骤详情
            if 'steps' in data and data['steps']:
                print(f"\n   {'─'*76}")
                print(f"   📋 交互步骤详情 (共 {len(data['steps'])} 步):\n")
                
                for step_idx, step in enumerate(data['steps'], 1):
                    step_type = step.get('step_type', 'unknown')
                    step_type_emoji = {
                        'request': '📤',
                        'response': '📥',
                        'internal': '⚙️',
                        'llm_call': '🤖',
                        'memory_search': '🧠',
                        'device_execute': '🔧'
                    }.get(step_type, '📝')

                    print(f"      {step_type_emoji} 【步骤 {step_idx}】 {step.get('step_name', 'Unknown')}")
                    print(f"         ├─ 类型: {step_type}")
                    print(f"         ├─ 时间: {step.get('timestamp', 'N/A')}")
                    
                    latency = step.get('latency_ms', 0)
                    latency_indicator = "🟢" if latency < 1000 else "🟡" if latency < 3000 else "🔴"
                    print(f"         ├─ 延迟: {latency:.2f}ms {latency_indicator}")

                    # 显示关键数据
                    if 'data' in step:
                        step_data = step['data']
                        
                        # 用户意图
                        if 'intent_text' in step_data:
                            intent = step_data['intent_text']
                            print(f"         ├─ 📝 用户意图: {intent}")
                        
                        # 消息内容
                        if 'message' in step_data:
                            msg = step_data['message']
                            if isinstance(msg, str):
                                if len(msg) > 150:
                                    msg = msg[:150] + "..."
                                print(f"         ├─ 💬 消息: {msg}")
                            else:
                                print(f"         ├─ 💬 消息: {type(msg).__name__}")
                        
                        # 状态信息
                        if 'status' in step_data:
                            status_emoji = "✅" if step_data['status'] == 'success' else "❌"
                            print(f"         ├─ 📊 状态: {step_data['status']} {status_emoji}")
                        
                        # 设备操作
                        if 'device_action' in step_data:
                            print(f"         ├─ 🔧 设备操作: {step_data['device_action']}")
                        
                        # LLM 相关信息
                        if 'llm_model' in step_data:
                            print(f"         ├─ 🤖 LLM模型: {step_data['llm_model']}")
                        
                        if 'tokens' in step_data:
                            tokens = step_data['tokens']
                            if isinstance(tokens, dict):
                                print(f"         ├─ 🎫 Tokens: 输入={tokens.get('input', 0)}, 输出={tokens.get('output', 0)}, 总计={tokens.get('total', 0)}")
                            else:
                                print(f"         ├─ 🎫 Tokens: {tokens}")
                        
                        # 请求和响应
                        if 'request' in step_data:
                            req = str(step_data['request'])
                            if len(req) > 100:
                                req = req[:100] + "..."
                            print(f"         ├─ ➡️  请求: {req}")
                        
                        if 'response' in step_data:
                            resp = str(step_data['response'])
                            if len(resp) > 100:
                                resp = resp[:100] + "..."
                            print(f"         ├─ ⬅️  响应: {resp}")
                        
                        # 错误信息
                        if 'error' in step_data:
                            print(f"         ├─ ❌ 错误: {step_data['error']}")

                    # Trace ID
                    if 'trace_id' in step:
                        print(f"         └─ 🔍 Trace ID: {step['trace_id']}")
                    else:
                        print(f"         └─ (结束)")

                    print()

            # 显示性能指标
            if 'performance' in data:
                print(f"   {'─'*76}")
                print(f"   📈 性能指标:\n")
                perf = data['performance']
                for key, value in perf.items():
                    print(f"      • {key}: {value}")
                print()

            # 显示统计摘要
            if 'summary' in data:
                print(f"   {'─'*76}")
                print(f"   📊 统计摘要:\n")
                summary = data['summary']
                for key, value in summary.items():
                    print(f"      • {key}: {value}")
                print()

            print(f"{'▲'*80}\n")

    def generate_comprehensive_report(self) -> dict:
        """生成综合测试报告"""
        total_duration = time.time() - self.start_time

        # 汇总测试统计
        total_tests = len(self.test_results)
        total_passed = sum(1 for r in self.test_results.values() if r.get('success', False))
        total_failed = total_tests - total_passed

        overall_success_rate = total_passed / total_tests if total_tests > 0 else 0

        # 收集交互日志
        interaction_logs = self.collect_interaction_logs()

        # 生成报告
        report = {
            "report_metadata": {
                "session_id": self.session_id,
                "generated_at": datetime.now().isoformat(),
                "total_duration_seconds": total_duration,
                "test_environment": {
                    "python_version": sys.version,
                    "platform": sys.platform,
                    "openrouter_model": os.getenv("OPENROUTER_MODEL"),
                    "environment_variables": {
                        k: v for k, v in os.environ.items()
                        if k.startswith(("E2E_", "GLM_", "OPENAI_", "ANTHROPIC_", "OPENROUTER_"))
                    }
                }
            },
            "test_summary": {
                "total_test_suites": total_tests,
                "total_passed": total_passed,
                "total_failed": total_failed,
                "overall_success_rate": overall_success_rate,
                "all_tests_passed": total_failed == 0
            },
            "test_suite_results": self.test_results,
            "interaction_logs": {
                "total_log_files": len(interaction_logs),
                "log_files": interaction_logs
            },
            "performance_summary": self._extract_performance_metrics(interaction_logs),
            "recommendations": self._generate_recommendations()
        }

        return report

    def _extract_performance_metrics(self, interaction_logs: list) -> dict:
        """提取性能指标"""
        metrics = {
            "total_interaction_records": 0,
            "total_llm_calls": 0,
            "total_memory_searches": 0,
            "total_device_executions": 0,
            "average_latency_ms": 0,
            "max_latency_ms": 0,
            "min_latency_ms": float('inf'),
            "total_tokens_used": 0
        }

        all_latencies = []

        for log_file in interaction_logs:
            data = log_file["data"]

            if "total_steps" in data:
                metrics["total_interaction_records"] += data["total_steps"]

            if "steps" in data:
                for step in data["steps"]:
                    step_type = step.get("step_type", "")
                    step_name = step.get("step_name", "")
                    
                    # 统计不同类型的操作
                    if step_type == "internal" or "llm" in step_name.lower():
                        metrics["total_llm_calls"] += 1
                    if "memory" in step_name.lower():
                        metrics["total_memory_searches"] += 1
                    if "device" in step_name.lower() or "execute" in step_name.lower():
                        metrics["total_device_executions"] += 1
                    
                    # 收集延迟数据
                    if "latency_ms" in step:
                        latency = step["latency_ms"]
                        all_latencies.append(latency)
                        metrics["max_latency_ms"] = max(metrics["max_latency_ms"], latency)
                        metrics["min_latency_ms"] = min(metrics["min_latency_ms"], latency)
                    
                    # 统计 tokens
                    if "data" in step and "tokens" in step["data"]:
                        tokens = step["data"]["tokens"]
                        if isinstance(tokens, dict):
                            metrics["total_tokens_used"] += tokens.get("total", 0)
                        elif isinstance(tokens, (int, float)):
                            metrics["total_tokens_used"] += tokens

        # 计算平均延迟
        if all_latencies:
            metrics["average_latency_ms"] = sum(all_latencies) / len(all_latencies)
        
        if metrics["min_latency_ms"] == float('inf'):
            metrics["min_latency_ms"] = 0

        return metrics

    def _generate_recommendations(self) -> list:
        """生成优化建议"""
        recommendations = []

        total_tests = len(self.test_results)
        total_failed = sum(1 for r in self.test_results.values() if not r.get('success', False))

        if total_failed > 0:
            failure_rate = total_failed / total_tests if total_tests > 0 else 0
            recommendations.append({
                "type": "reliability",
                "priority": "high" if failure_rate > 0.1 else "medium",
                "message": f"测试失败率 {failure_rate*100:.1f}%，建议检查系统稳定性"
            })

        # 基于测试结果生成建议
        for test_name, result in self.test_results.items():
            if not result.get('success', False):
                recommendations.append({
                    "type": "test_specific",
                    "priority": "high",
                    "message": f"测试套件 '{test_name}' 失败，建议检查详细日志"
                })

        if not recommendations:
            recommendations.append({
                "type": "general",
                "priority": "info",
                "message": "✨ 所有测试运行正常，系统表现良好！"
            })

        return recommendations

    def save_report(self, report: dict, output_path: str = None):
        """保存测试报告"""
        if output_path is None:
            output_path = f"/tmp/openrouter_comprehensive_report_{self.session_id}.json"

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"\n📄 综合测试报告已保存到: {output_path}")
        return output_path

    def print_summary(self, report: dict):
        """打印测试摘要"""
        print("\n" + "=" * 80)
        print("🎯 OpenRouter 综合性 E2E 测试报告")
        print("=" * 80)

        summary = report["test_summary"]
        print(f"\n📊 测试统计:")
        print(f"   测试套件数: {summary['total_test_suites']}")
        print(f"   通过: {summary['total_passed']} ✅")
        print(f"   失败: {summary['total_failed']} {'❌' if summary['total_failed'] > 0 else '✅'}")
        print(f"   成功率: {summary['overall_success_rate']*100:.1f}%")
        print(f"   总耗时: {report['report_metadata']['total_duration_seconds']:.2f}s")

        print(f"\n🤖 测试环境:")
        print(f"   模型: {report['report_metadata']['test_environment']['openrouter_model']}")
        print(f"   平台: {report['report_metadata']['test_environment']['platform']}")

        print(f"\n🔍 性能指标:")
        perf = report["performance_summary"]
        print(f"   LLM调用次数: {perf['total_llm_calls']}")
        print(f"   内存搜索次数: {perf['total_memory_searches']}")
        print(f"   设备执行次数: {perf['total_device_executions']}")
        print(f"   交互记录总数: {perf['total_interaction_records']}")
        print(f"   平均延迟: {perf['average_latency_ms']:.2f}ms")
        print(f"   最大延迟: {perf['max_latency_ms']:.2f}ms")
        print(f"   最小延迟: {perf['min_latency_ms']:.2f}ms")
        print(f"   总Token使用: {perf['total_tokens_used']}")

        print(f"\n💡 优化建议:")
        for rec in report["recommendations"]:
            priority_emoji = {"high": "🔥", "medium": "⚠️", "low": "💡", "info": "✨"}
            print(f"   {priority_emoji.get(rec['priority'], '📝')} {rec['message']}")

        # 打印各测试套件详情
        print(f"\n📋 测试套件详情:")
        for test_name, result in report["test_suite_results"].items():
            status_emoji = "✅" if result.get('success', False) else "❌"
            duration = result.get('duration_seconds', 0)
            print(f"   {status_emoji} {test_name} (耗时: {duration:.2f}s)")

        print(f"\n📁 交互日志:")
        print(f"   日志文件数: {report['interaction_logs']['total_log_files']}")

        print("=" * 80)


def main():
    """主函数"""
    print("🚀 OpenRouter 综合性 E2E 测试运行器")
    print("=" * 80)

    # 设置 OpenRouter 环境变量
    setup_openrouter_environment()

    runner = TestRunner()

    # 定义测试套件 - 全量测试
    test_suites = [
        ("基础E2E测试", "test_glm_e2e.py", {}),
        ("综合性场景测试", "test_glm_comprehensive_e2e.py", {}),
        ("多领域协作测试", "test_e2e_multi_domain.py", {}),
        ("边界测试", "test_glm_stress_e2e.py::test_boundary_extreme_inputs", {}),
        ("内存泄漏检测", "test_glm_stress_e2e.py::test_memory_leak_detection", {}),
    ]

    # 如果设置了压力测试环境变量，添加完整压力测试
    if os.getenv("E2E_STRESS"):
        test_suites.append(("完整压力测试", "test_glm_stress_e2e.py", {"E2E_STRESS": "1"}))

    print(f"\n📋 计划运行 {len(test_suites)} 个测试套件")
    print("=" * 80)

    # 运行所有测试套件
    for test_name, test_file, env_vars in test_suites:
        result = runner.run_test_suite(test_name, test_file, env_vars)
        runner.test_results[test_name] = result

        # 如果基础测试失败，提示但继续运行
        if not result.get('success', False) and test_name == "基础E2E测试":
            print(f"\n⚠️  基础测试失败，但继续运行其他测试以获取完整结果...")

        # 测试间隔
        time.sleep(1)

    # 显示详细的交互日志
    print("\n" + "=" * 80)
    print("🔍 开始分析交互日志...")
    print("=" * 80)
    
    interaction_logs = runner.collect_interaction_logs()
    runner.display_detailed_interaction_logs(interaction_logs)

    # 生成和保存报告
    report = runner.generate_comprehensive_report()
    report_path = runner.save_report(report)

    # 打印摘要
    runner.print_summary(report)

    # 返回适当的退出码
    exit_code = 0 if report["test_summary"]["all_tests_passed"] else 1
    
    if exit_code == 0:
        print("\n✅ 所有测试通过！")
    else:
        print(f"\n❌ 有 {report['test_summary']['total_failed']} 个测试失败")
    
    print(f"\n📄 完整报告路径: {report_path}")
    
    return exit_code


if __name__ == "__main__":
    sys.exit(main())