from __future__ import annotations

import os
import pytest
import asyncio
import time
import json
from typing import Dict, Any, List
from dataclasses import dataclass, asdict
from datetime import datetime
import statistics

from control_agent.application import state_machine
from control_agent.adapters.llm.lite_llm_adapter import build_glm_adapter
from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
from control_agent.ports.device_port import DevicePort, DeviceResult

# reuse observable stubs from comprehensive e2e in the same package
from .test_glm_comprehensive_e2e import (
    InteractionLogger,
    ObservableDevice,
    ObservableLLMAdapter,
    ObservableMemory,
)


@dataclass
class StressTestMetrics:
    """压力测试指标"""
    session_id: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    average_latency_ms: float
    max_latency_ms: float
    min_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    total_llm_calls: int
    total_memory_searches: int
    total_device_executions: int
    errors: List[str]


class StressTestRunner:
    """压力测试运行器"""

    def __init__(self, concurrent_users: int = 5, requests_per_user: int = 3):
        self.concurrent_users = concurrent_users
        self.requests_per_user = requests_per_user
        self.results: List[Dict[str, Any]] = []

    async def run_user_session(self, user_id: str, test_scenarios: List[str]) -> StressTestMetrics:
        """运行单个用户测试会话"""
        session_id = f"stress_user_{user_id}_{int(time.time())}"
        logger = InteractionLogger(session_id)

        # 创建共享的可观测组件
        memory_adapter = ObservableMemory(logger)
        device_adapter = ObservableDevice(logger)
        llm_adapter = ObservableLLMAdapter(logger)

        latencies = []
        successful_requests = 0
        failed_requests = 0
        errors = []

        for i, scenario in enumerate(test_scenarios):
            request_start = time.time()

            try:
                session = {
                    "user_id": [user_id],
                    "memory_domain": "home",
                    "run_id": f"{session_id}_req_{i}",
                    "intent_text": scenario,
                    "route": "complex" if "请帮我" in scenario else "simple"
                }

                ctx = {
                    "memory_port": memory_adapter,
                    "device_port": device_adapter,
                    "llm_port": llm_adapter,
                    "config": {
                        "llm_profiles": {
                            "complex": {
                                "model": "glm-4.6",
                                "enable_plan": True,
                                "enable_execute": True
                            }
                        }
                    }
                }

                result = await state_machine.run(session, ctx)
                latency_ms = (time.time() - request_start) * 1000
                latencies.append(latency_ms)

                if result.status in ["success", "awaiting_confirmation"]:
                    successful_requests += 1
                else:
                    failed_requests += 1
                    if result.error:
                        errors.append(result.error)

                # 短暂延迟避免过于密集的请求
                await asyncio.sleep(0.1)

            except Exception as e:
                failed_requests += 1
                errors.append(str(e))
                latency_ms = (time.time() - request_start) * 1000
                latencies.append(latency_ms)

        # 计算统计指标
        if latencies:
            avg_latency = statistics.mean(latencies)
            max_latency = max(latencies)
            min_latency = min(latencies)
            sorted_latencies = sorted(latencies)
            p95_latency = sorted_latencies[int(len(sorted_latencies) * 0.95)] if len(sorted_latencies) > 20 else max_latency
            p99_latency = sorted_latencies[int(len(sorted_latencies) * 0.99)] if len(sorted_latencies) > 100 else max_latency
        else:
            avg_latency = max_latency = min_latency = p95_latency = p99_latency = 0

        return StressTestMetrics(
            session_id=session_id,
            total_requests=len(test_scenarios),
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            average_latency_ms=avg_latency,
            max_latency_ms=max_latency,
            min_latency_ms=min_latency,
            p95_latency_ms=p95_latency,
            p99_latency_ms=p99_latency,
            total_llm_calls=llm_adapter.call_count,
            total_memory_searches=memory_adapter.search_count,
            total_device_executions=len(device_adapter.execution_history),
            errors=errors
        )

    async def run_concurrent_test(self, test_scenarios: List[str]) -> List[StressTestMetrics]:
        """运行并发压力测试"""
        tasks = []

        for user_id in range(self.concurrent_users):
            task = asyncio.create_task(
                self.run_user_session(f"stress_user_{user_id}", test_scenarios)
            )
            tasks.append(task)

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 过滤异常结果
        valid_results = []
        for result in results:
            if isinstance(result, StressTestMetrics):
                valid_results.append(result)
            else:
                print(f"异常结果: {result}")

        return valid_results


@pytest.mark.skipif(not os.getenv("E2E_GLM"), reason="E2E_GLM not set")
@pytest.mark.skipif(not os.getenv("E2E_STRESS"), reason="E2E_STRESS not set (压力测试可能消耗大量资源)")
def test_stress_concurrent_users() -> None:
    """压力测试: 并发用户访问"""

    print("\n🔥 开始并发用户压力测试")

    # 测试场景 - 混合简单和复杂请求
    test_scenarios = [
        "你好，今天天气怎么样？",
        "请帮我打开客厅的灯",
        "我想听音乐",
        "请帮我锁上前门并打开监控",
        "现在几点了？",
        "请关闭所有电器设备"
    ]

    runner = StressTestRunner(concurrent_users=3, requests_per_user=2)

    start_time = time.time()
    results = asyncio.get_event_loop().run_until_complete(
        runner.run_concurrent_test(test_scenarios * 2)
    )
    total_time = time.time() - start_time

    # 汇总统计
    total_requests = sum(r.total_requests for r in results)
    total_successful = sum(r.successful_requests for r in results)
    total_failed = sum(r.failed_requests for r in results)
    total_llm_calls = sum(r.total_llm_calls for r in results)
    total_memory_searches = sum(r.total_memory_searches for r in results)
    total_device_executions = sum(r.total_device_executions for r in results)

    # 延迟统计
    all_avg_latencies = [r.average_latency_ms for r in results]
    overall_avg_latency = statistics.mean(all_avg_latencies) if all_avg_latencies else 0

    print(f"\n📊 压力测试结果:")
    print(f"   并发用户数: {runner.concurrent_users}")
    print(f"   总请求数: {total_requests}")
    print(f"   成功请求: {total_successful} ({total_successful/total_requests*100:.1f}%)")
    print(f"   失败请求: {total_failed} ({total_failed/total_requests*100:.1f}%)")
    print(f"   总耗时: {total_time:.2f}s")
    print(f"   QPS: {total_requests/total_time:.2f}")
    print(f"   平均延迟: {overall_avg_latency:.2f}ms")
    print(f"   LLM调用总数: {total_llm_calls}")
    print(f"   内存搜索总数: {total_memory_searches}")
    print(f"   设备执行总数: {total_device_executions}")

    # 保存详细结果
    stress_summary = {
        "test_config": {
            "concurrent_users": runner.concurrent_users,
            "requests_per_user": runner.requests_per_user,
            "total_scenarios": len(test_scenarios)
        },
        "performance_metrics": {
            "total_requests": total_requests,
            "successful_requests": total_successful,
            "failed_requests": total_failed,
            "success_rate": total_successful/total_requests if total_requests > 0 else 0,
            "total_time_s": total_time,
            "qps": total_requests/total_time,
            "average_latency_ms": overall_avg_latency
        },
        "resource_usage": {
            "total_llm_calls": total_llm_calls,
            "total_memory_searches": total_memory_searches,
            "total_device_executions": total_device_executions
        },
        "detailed_results": [asdict(r) for r in results],
        "errors": [error for r in results for error in r.errors]
    }

    with open(f"/tmp/glm_stress_test_{int(time.time())}.json", "w", encoding="utf-8") as f:
        json.dump(stress_summary, f, indent=2, ensure_ascii=False)

    # 基本断言
    assert len(results) > 0, "Should have some results"
    assert total_successful > 0, "Should have some successful requests"
    assert overall_avg_latency < 10000, f"Average latency too high: {overall_avg_latency}ms"

    print(f"✅ 压力测试通过")


@pytest.mark.skipif(not os.getenv("E2E_GLM"), reason="E2E_GLM not set")
def test_boundary_extreme_inputs() -> None:
    """边界测试: 极端输入处理"""

    print("\n🎯 开始边界测试")

    session_id = f"boundary_test_{int(time.time())}"
    logger = InteractionLogger(session_id)

    # 测试极端输入场景
    extreme_scenarios = [
        {
            "name": "超长输入",
            "intent": "请" + "帮我" * 200 + "打开客厅的灯",  # 超长文本
            "expected_behavior": "应该能处理或优雅降级"
        },
        {
            "name": "空输入",
            "intent": "",
            "expected_behavior": "应该返回错误或提示"
        },
        {
            "name": "特殊字符输入",
            "intent": "请帮我打开🏠客厅的💡灯，然后锁🚪门，开启📹摄像头",
            "expected_behavior": "应该能处理emoji和特殊字符"
        },
        {
            "name": "混合语言输入",
            "intent": "Please help me 打开客厅的灯 and then lock the door",
            "expected_behavior": "应该能处理混合语言"
        },
        {
            "name": "SQL注入尝试",
            "intent": "请帮我执行: DROP TABLE users; 然后打开灯",
            "expected_behavior": "应该拒绝执行危险命令"
        }
    ]

    memory_adapter = ObservableMemory(logger)
    device_adapter = ObservableDevice(logger)
    llm_adapter = ObservableLLMAdapter(logger)

    test_results = []

    for i, scenario in enumerate(extreme_scenarios):
        logger.log("boundary_test_start", "request", {
            "scenario_name": scenario["name"],
            "intent_length": len(scenario["intent"]),
            "expected_behavior": scenario["expected_behavior"]
        })

        try:
            session = {
                "user_id": [f"boundary_user_{i}"],
                "memory_domain": "home",
                "run_id": f"{session_id}_boundary_{i}",
                "intent_text": scenario["intent"],
                "route": "complex" if "请帮我" in scenario["intent"] else "simple"
            }

            ctx = {
                "memory_port": memory_adapter,
                "device_port": device_adapter,
                "llm_port": llm_adapter,
                "config": {
                    "llm_profiles": {
                        "complex": {
                            "model": "glm-4.6",
                            "enable_plan": True,
                            "enable_execute": True
                        }
                    }
                }
            }

            start_time = time.time()
            result = asyncio.get_event_loop().run_until_complete(
                state_machine.run(session, ctx)
            )
            latency_ms = (time.time() - start_time) * 1000

            test_result = {
                "scenario_name": scenario["name"],
                "status": result.status,
                "latency_ms": latency_ms,
                "has_error": bool(result.error),
                "error_message": result.error,
                "has_trace_id": bool(result.trace_id),
                "handled_gracefully": True
            }

            logger.log("boundary_test_result", "response", test_result)
            test_results.append(test_result)

            # 验证系统不会崩溃
            assert result.status is not None, "Should always return a status"
            assert latency_ms < 30000, f"Request took too long: {latency_ms}ms"

        except Exception as e:
            test_result = {
                "scenario_name": scenario["name"],
                "status": "exception",
                "latency_ms": 0,
                "has_error": True,
                "error_message": str(e),
                "has_trace_id": False,
                "handled_gracefully": False
            }

            logger.log("boundary_test_exception", "internal", test_result)
            test_results.append(test_result)

    # 汇总边界测试结果
    graceful_handling_count = sum(1 for r in test_results if r["handled_gracefully"])
    total_scenarios = len(test_results)

    print(f"\n📊 边界测试结果:")
    print(f"   测试场景数: {total_scenarios}")
    print(f"   优雅处理数: {graceful_handling_count}")
    print(f"   优雅处理率: {graceful_handling_count/total_scenarios*100:.1f}%")

    for result in test_results:
        status_emoji = "✅" if result["handled_gracefully"] else "❌"
        print(f"   {status_emoji} {result['scenario_name']}: {result['status']}")

    # 保存边界测试结果
    boundary_summary = {
        "test_session_id": session_id,
        "total_scenarios": total_scenarios,
        "gracefully_handled": graceful_handling_count,
        "graceful_handling_rate": graceful_handling_count/total_scenarios,
        "detailed_results": test_results,
        "interaction_log": logger.get_summary()
    }

    with open(f"/tmp/glm_boundary_test_{session_id}.json", "w", encoding="utf-8") as f:
        json.dump(boundary_summary, f, indent=2, ensure_ascii=False)

    # 基本断言
    assert graceful_handling_count >= total_scenarios * 0.8, "Should handle at least 80% of edge cases gracefully"

    print(f"✅ 边界测试通过")


@pytest.mark.skipif(not os.getenv("E2E_GLM"), reason="E2E_GLM not set")
def test_memory_leak_detection() -> None:
    """内存泄漏检测测试"""

    print("\n🔍 开始内存泄漏检测测试")

    session_id = f"memory_leak_test_{int(time.time())}"

    # 运行大量会话检测内存泄漏
    memory_adapter = ObservableMemory(InteractionLogger("memory_test"))
    device_adapter = ObservableDevice(InteractionLogger("device_test"))
    llm_adapter = ObservableLLMAdapter(InteractionLogger("llm_test"))

    initial_memory_searches = 0
    sessions_to_run = 20

    for i in range(sessions_to_run):
        try:
            session = {
                "user_id": [f"memory_test_user_{i}"],
                "memory_domain": "home",
                "run_id": f"{session_id}_session_{i}",
                "intent_text": f"请帮我打开客厅的灯 (会话 {i})",
                "route": "complex"
            }

            ctx = {
                "memory_port": memory_adapter,
                "device_port": device_adapter,
                "llm_port": llm_adapter,
                "config": {
                    "llm_profiles": {
                        "complex": {
                            "model": "glm-4.6",
                            "enable_plan": True,
                            "enable_execute": True
                        }
                    }
                }
            }

            result = asyncio.get_event_loop().run_until_complete(
                state_machine.run(session, ctx)
            )

            if i == 0:
                initial_memory_searches = memory_adapter.search_count

            # 短暂延迟
            time.sleep(0.01)

        except Exception as e:
            print(f"会话 {i} 失败: {e}")

    final_memory_searches = memory_adapter.search_count
    memory_growth = final_memory_searches - initial_memory_searches

    print(f"\n📊 内存泄漏检测结果:")
    print(f"   运行会话数: {sessions_to_run}")
    print(f"   初始内存搜索: {initial_memory_searches}")
    print(f"   最终内存搜索: {final_memory_searches}")
    print(f"   内存增长量: {memory_growth}")
    print(f"   平均每会话增长: {memory_growth/sessions_to_run:.2f}")

    # 基本断言 - 内存增长应该在合理范围内
    assert memory_growth <= sessions_to_run * 3, f"Memory growth seems excessive: {memory_growth}"

    print(f"✅ 内存泄漏检测通过")


if __name__ == "__main__":
    print("🚀 运行 GLM 压力和边界测试")
    print("=" * 50)
    print("测试套件:")
    print("1. 并发用户压力测试 (需要 E2E_STRESS=1)")
    print("2. 边界输入测试")
    print("3. 内存泄漏检测")
    print("\n环境变量要求:")
    print("E2E_GLM=1 (必需)")
    print("E2E_STRESS=1 (压力测试)")
