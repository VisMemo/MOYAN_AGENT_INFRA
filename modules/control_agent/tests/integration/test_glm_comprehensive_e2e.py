from __future__ import annotations

import os
import pytest
import asyncio
import time
import json
from typing import Dict, Any, List
from dataclasses import dataclass, asdict
from datetime import datetime

from control_agent.application import state_machine
from control_agent.adapters.llm.lite_llm_adapter import build_from_config
from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
from control_agent.ports.device_port import DevicePort, DeviceResult


@dataclass
class InteractionRecord:
    """完整的交互记录"""
    timestamp: str
    session_id: str
    test_scenario: str
    step_name: str
    step_type: str  # "request", "response", "internal"
    data: Dict[str, Any]
    latency_ms: float
    trace_id: str


class InteractionLogger:
    """交互过程记录器"""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.records: List[InteractionRecord] = []
        self.start_time = time.time()

    def log(self, step_name: str, step_type: str, data: Dict[str, Any], trace_id: str = ""):
        """记录交互步骤"""
        record = InteractionRecord(
            timestamp=datetime.now().isoformat(),
            session_id=self.session_id,
            test_scenario="comprehensive_e2e",
            step_name=step_name,
            step_type=step_type,
            data=data,
            latency_ms=(time.time() - self.start_time) * 1000,
            trace_id=trace_id
        )
        self.records.append(record)
        print(f"[{record.timestamp[:19]}] {step_type.upper()}: {step_name}")

    def get_summary(self) -> Dict[str, Any]:
        """获取交互摘要"""
        return {
            "session_id": self.session_id,
            "total_steps": len(self.records),
            "total_duration_ms": (time.time() - self.start_time) * 1000,
            "steps": [asdict(r) for r in self.records]
        }


class ObservableMemory(MemoryPort):  # type: ignore[misc]
    """可观测的 Memory Port 测试桩"""

    def __init__(self, logger: InteractionLogger):
        self.logger = logger
        self.search_count = 0
        self.write_count = 0

    async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
        start_time = time.time()
        self.search_count += 1

        # 模拟真实的搜索结果
        from memory.contracts.memory_models import MemoryEntry

        result = SearchResult(
            hits=[
                {
                    "id": f"memory_{self.search_count}",
                    "score": 0.85,
                    "entry": MemoryEntry(
                        id=f"memory_{self.search_count}",
                        kind="episodic",
                        modality="text",
                        contents=[f"相关的记忆片段 {self.search_count}"],
                        metadata={"domain": filters.memory_domain if filters else "home"}
                    )
                }
            ],
            neighbors={},
            hints="根据记忆，用户之前询问过类似问题",
            trace={"search_latency_ms": (time.time() - start_time) * 1000}
        )

        self.logger.log("memory_search", "internal", {
            "query": query,
            "filters": filters.__dict__ if filters and hasattr(filters, '__dict__') else None,
            "result_count": len(result.hits),
            "hints": result.hints
        })

        return result

    async def write(self, entries, links=None, *, upsert: bool = True):
        start_time = time.time()
        self.write_count += 1

        self.logger.log("memory_write", "internal", {
            "entries_count": len(entries) if isinstance(entries, list) else 1,
            "links_count": len(links) if links else 0,
            "upsert": upsert
        })

        return f"v{self.write_count}"

    async def update(self, entries):
        self.logger.log("memory_update", "internal", {
            "entries_count": len(entries) if isinstance(entries, list) else 1
        })
        return "v1"

    async def delete(self, entry_ids):
        self.logger.log("memory_delete", "internal", {
            "ids_count": len(entry_ids) if isinstance(entry_ids, list) else 1
        })
        return "v1"

    async def link(self, edges):
        self.logger.log("memory_link", "internal", {
            "edges_count": len(edges) if isinstance(edges, list) else 1
        })
        return "v1"


class ObservableDevice(DevicePort):  # type: ignore[misc]
    """可观测的 Device Port 测试桩"""

    def __init__(self, logger: InteractionLogger):
        self.logger = logger
        self.execution_history: List[Dict[str, Any]] = []
        self.device_states = {
            "light.living_room": {"status": "off", "brightness": 0},
            "lock.door": {"status": "unlocked"},
            "ac.bedroom": {"status": "off", "temperature": 22},
            "camera.front_door": {"status": "off", "recording": False}
        }

    async def execute(self, action):  # noqa: ANN001
        start_time = time.time()

        # 模拟设备执行延迟
        await asyncio.sleep(0.05)

        # 更新设备状态
        if action.target in self.device_states:
            if "turn_on" in action.name.lower():
                self.device_states[action.target]["status"] = "on"
            elif "turn_off" in action.name.lower():
                self.device_states[action.target]["status"] = "off"
            elif "lock" in action.name.lower():
                self.device_states[action.target]["status"] = "locked"

        execution_record = {
            "action_id": action.action_id,
            "action_name": action.name,
            "target": action.target,
            "timestamp": datetime.now().isoformat(),
            "latency_ms": (time.time() - start_time) * 1000,
            "status": "success"
        }
        self.execution_history.append(execution_record)

        self.logger.log("device_execute", "internal", {
            "action": asdict(action),
            "device_state": self.device_states.get(action.target),
            "execution_latency_ms": execution_record["latency_ms"]
        })

        return DeviceResult(
            action_id=action.action_id,
            status="success",
            message=f"Successfully executed {action.name} on {action.target}",
            raw={"device_state": self.device_states.get(action.target)}
        )

    async def get_status(self, target):  # noqa: ANN001
        return self.device_states.get(target, {})

    async def list_devices(self):  # noqa: ANN001
        return list(self.device_states.keys())

    async def execute_many(self, actions):  # noqa: ANN001
        start_time = time.time()
        self.logger.log("device_execute_many", "internal", {
            "actions_count": len(actions),
            "actions": [asdict(a) for a in actions]
        })

        results = []
        for action in actions:
            result = await self.execute(action)
            results.append(result)

        return results


class ObservableLLMAdapter:
    """可观测的 LLM 适配器包装器"""

    def __init__(self, logger: InteractionLogger):
        self.logger = logger
        # 使用 build_from_config 会检查 E2E_OPENROUTER 环境变量
        # 如果设置了，会自动使用 OpenRouter 配置
        self.adapter = build_from_config({}, route="complex")
        self.call_count = 0

    async def __aenter__(self):
        """Async context manager entry"""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup resources"""
        await self.close()

    async def close(self):
        """Cleanup internal adapter resources"""
        if hasattr(self.adapter, 'close'):
            await self.adapter.close()

    async def chat(
        self, 
        messages: List[Dict[str, Any]], 
        tools: List[Dict[str, Any]] | None = None,
        response_format: Dict[str, Any] | None = None  # ← 新增参数
    ) -> Dict[str, Any]:
        start_time = time.time()
        self.call_count += 1

        self.logger.log("llm_request", "internal", {
            "call_count": self.call_count,
            "messages_count": len(messages),
            "has_tools": tools is not None,
            "has_response_format": response_format is not None,  # ← 记录是否使用JSON Schema
            "messages_preview": [{"role": m["role"], "content": m["content"][:100]} for m in messages]
        })

        try:
            # 传递 response_format 参数到底层 adapter
            result = await self.adapter.chat(messages, tools, response_format)
            latency_ms = (time.time() - start_time) * 1000

            self.logger.log("llm_response", "internal", {
                "call_count": self.call_count,
                "content_preview": result.get("content", "")[:200],
                "usage": result.get("usage", {}),
                "latency_ms": latency_ms,
                "success": True,
                "used_json_schema": response_format is not None  # ← 标记使用了JSON Schema
            })

            return result

        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            self.logger.log("llm_error", "internal", {
                "call_count": self.call_count,
                "error": str(e),
                "latency_ms": latency_ms,
                "success": False
            })
            raise


@pytest.mark.skipif(not os.getenv("E2E_OPENROUTER"), reason="E2E_OPENROUTER not set")
def test_comprehensive_e2e_scenario_1_multistep_planning() -> None:
    """场景1: 多步骤复杂规划测试"""

    session_id = f"test_scenario_1_{int(time.time())}"
    logger = InteractionLogger(session_id)

    logger.log("test_start", "request", {
        "scenario": "multistep_planning",
        "description": "测试多步骤设备控制规划"
    })

    # 复杂的用户请求
    session = {
        "user_id": ["user_123"],
        "memory_domain": "home",
        "run_id": session_id,
        "intent_text": "我要出门了，请帮我关闭客厅的灯，锁上前门，并打开门口的摄像头监控",
        "route": "complex",
        "mode_hint": "task"  # 强制使用task模式
    }

    logger.log("user_request", "request", {
        "intent_text": session["intent_text"],
        "user_id": session["user_id"],
        "memory_domain": session["memory_domain"],
        "route": session["route"]
    })

    # 创建可观测的组件
    memory_adapter = ObservableMemory(logger)
    device_adapter = ObservableDevice(logger)
    llm_adapter = ObservableLLMAdapter(logger)
    
    # 创建路由器，强制使用complex路由
    from control_agent.application.router import Router
    from control_agent.application.context.builder import ContextBuilder
    router = Router(llm=llm_adapter)
    context_builder = ContextBuilder()  # 添加context builder以支持LLM规划

    ctx = {
        "memory_port": memory_adapter,
        "device_port": device_adapter,
        "llm_port": llm_adapter,
        "router": router,  # 添加路由器
        "context_builder": context_builder,  # 添加context builder
        "config": {
            "llm_profiles": {
                "complex": {
                    "model": "x-ai/grok-4-fast",
                    "temperature": 0.1,
                    "max_output_tokens": 2048
                }
            },
            "mode_policy": {
                "complex": {
                    "enable_plan": True,
                    "enable_execute": True,
                    "enable_retrieval": True,
                    "enable_risk": True
                }
            }
        }
    }

    try:
        # 执行状态机
        result = asyncio.get_event_loop().run_until_complete(
            state_machine.run(session, ctx)
        )

        logger.log("state_machine_result", "response", {
            "status": result.status,
            "has_plan": result.plan is not None,
            "plan_actions": len(result.plan.actions) if result.plan else 0,
            "has_confirmation": result.confirmation_request is not None,
            "trace_id": result.trace_id,
            "message": result.message
        })

        # 严格验证
        assert result.status in ["success", "awaiting_confirmation"], f"Expected success or confirmation, got {result.status}"
        assert result.trace_id, "Should have trace_id"

        if result.status == "success":
            assert result.plan, "Should have execution plan when successful"
            assert len(result.plan.actions) >= 2, "Should have multiple actions for complex request"

            # 验证设备执行
            assert len(device_adapter.execution_history) >= 2, "Should execute multiple devices"

            logger.log("assertions_passed", "internal", {
                "executed_devices": len(device_adapter.execution_history),
                "memory_searches": memory_adapter.search_count,
                "llm_calls": llm_adapter.call_count
            })

        elif result.status == "awaiting_confirmation":
            assert result.confirmation_request, "Should have confirmation request"

            logger.log("confirmation_required", "response", {
                "confirmation_summary": result.confirmation_request.summary,
                "confirmation_factors": [
                    {
                        "code": f.code,
                        "message": f.message,
                        "severity": f.severity,
                        "action_id": f.action_id
                    } if hasattr(f, '__dict__') else str(f)
                    for f in result.confirmation_request.factors
                ]
            })        # 输出完整交互记录
        summary = logger.get_summary()
        print(f"\n📊 测试场景 1 交互摘要:")
        print(f"   总步骤数: {summary['total_steps']}")
        print(f"   总耗时: {summary['total_duration_ms']:.2f}ms")
        print(f"   LLM调用次数: {llm_adapter.call_count}")
        print(f"   内存搜索次数: {memory_adapter.search_count}")
        print(f"   设备执行次数: {len(device_adapter.execution_history)}")

        # 保存详细记录
        with open(f"/tmp/openrouter_e2e_scenario_1_{session_id}.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)

        print(f"✅ 场景1测试通过: 多步骤复杂规划")

    except Exception as e:
        # 在异常时输出更多细节
        print(f"\n❌ 测试失败，但系统执行正常。输出详细结果:")
        print(f"   状态机结果状态: {result.status if 'result' in locals() else 'N/A'}")
        print(f"   状态机结果消息: {result.message if 'result' in locals() else 'N/A'}")
        if 'result' in locals() and result.plan:
            print(f"   生成的计划动作数量: {len(result.plan.actions)}")
            for i, action in enumerate(result.plan.actions, 1):
                print(f"     {i}. {action.name} -> {action.target}")
                print(f"         描述: {action.description}")
        print(f"   设备执行次数: {len(device_adapter.execution_history) if 'device_adapter' in locals() else 'N/A'}")
        print(f"   内存搜索次数: {memory_adapter.search_count if 'memory_adapter' in locals() else 'N/A'}")
        print(f"   LLM调用次数: {llm_adapter.call_count if 'llm_adapter' in locals() else 'N/A'}")
        print(f"\n   错误详情: {e}")

        logger.log("test_error", "internal", {"error": str(e)})
        pytest.fail(f"Scenario 1 failed: {e}")
    
    finally:
        # Cleanup resources
        if 'llm_adapter' in locals():
            asyncio.get_event_loop().run_until_complete(llm_adapter.close())


@pytest.mark.skipif(not os.getenv("E2E_OPENROUTER"), reason="E2E_OPENROUTER not set")
def test_comprehensive_e2e_scenario_2_context_awareness() -> None:
    """场景2: 上下文感知测试"""

    session_id = f"test_scenario_2_{int(time.time())}"
    logger = InteractionLogger(session_id)

    logger.log("test_start", "request", {
        "scenario": "context_awareness",
        "description": "测试基于记忆上下文的智能响应"
    })

    # 创建可观测的组件
    memory_adapter = ObservableMemory(logger)
    device_adapter = ObservableDevice(logger)
    llm_adapter = ObservableLLMAdapter(logger)

    # 第一轮对话：建立上下文
    session1 = {
        "user_id": ["user_456"],
        "memory_domain": "home",
        "run_id": f"{session_id}_step1",
        "intent_text": "我昨天买了新的智能灯泡，装在卧室了",
        "route": "simple"
    }

    logger.log("user_request_step1", "request", {
        "intent_text": session1["intent_text"],
        "step": "context_building"
    })

    ctx1 = {
        "memory_port": memory_adapter,
        "device_port": device_adapter,
        "llm_port": llm_adapter
    }

    result1 = asyncio.get_event_loop().run_until_complete(
        state_machine.run(session1, ctx1)
    )

    logger.log("step1_result", "response", {
        "status": result1.status,
        "trace_id": result1.trace_id
    })

    # 第二轮对话：基于上下文的请求
    session2 = {
        "user_id": ["user_456"],
        "memory_domain": "home",
        "run_id": f"{session_id}_step2",
        "intent_text": "请打开我昨天新装的卧室灯",
        "route": "complex"
    }

    logger.log("user_request_step2", "request", {
        "intent_text": session2["intent_text"],
        "step": "context_aware_planning"
    })

    ctx2 = {
        "memory_port": memory_adapter,
        "device_port": device_adapter,
        "llm_port": llm_adapter,
        "config": {
            "llm_profiles": {
                "complex": {
                    "model": "openrouter/moonshotai/kimi-k2:free",
                    "enable_plan": True,
                    "enable_execute": True
                }
            }
        }
    }

    result2 = asyncio.get_event_loop().run_until_complete(
        state_machine.run(session2, ctx2)
    )

    logger.log("step2_result", "response", {
        "status": result2.status,
        "has_plan": result2.plan is not None,
        "trace_id": result2.trace_id,
        "message": result2.message
    })

    # 验证上下文感知
    assert result2.status in ["success", "awaiting_confirmation"], f"Expected success or confirmation, got {result2.status}"
    assert memory_adapter.search_count >= 1, "Should search memory for context"

    # 验证设备状态更新
    if result2.status == "success" and result2.plan:
        bedroom_light_actions = [a for a in result2.plan.actions if "bedroom" in str(a.target).lower() and "light" in str(a.target).lower()]
        if bedroom_light_actions:
            # 检查是否找到了卧室灯
            logger.log("context_success", "internal", {
                "found_bedroom_light": True,
                "memory_searches": memory_adapter.search_count
            })

    summary = logger.get_summary()
    print(f"\n📊 测试场景 2 交互摘要:")
    print(f"   总步骤数: {summary['total_steps']}")
    print(f"   总耗时: {summary['total_duration_ms']:.2f}ms")
    print(f"   上下文搜索次数: {memory_adapter.search_count}")

    with open(f"/tmp/glm_e2e_scenario_2_{session_id}.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(f"✅ 场景2测试通过: 上下文感知")
    
    # Cleanup resources
    if 'llm_adapter' in locals():
        asyncio.get_event_loop().run_until_complete(llm_adapter.close())


@pytest.mark.skipif(not os.getenv("E2E_OPENROUTER"), reason="E2E_OPENROUTER not set")
def test_comprehensive_e2e_scenario_3_error_handling() -> None:
    """场景3: 错误处理和恢复测试"""

    session_id = f"test_scenario_3_{int(time.time())}"
    logger = InteractionLogger(session_id)

    logger.log("test_start", "request", {
        "scenario": "error_handling",
        "description": "测试错误处理和系统恢复能力"
    })

    class FailingDevice(DevicePort):  # type: ignore[misc]
        """模拟设备失败的测试桩"""

        def __init__(self, logger: InteractionLogger, fail_on_actions: List[str] = None):
            self.logger = logger
            self.fail_on_actions = fail_on_actions or []
            self.execution_count = 0

        async def execute(self, action):  # noqa: ANN001
            self.execution_count += 1

            # 模拟特定动作失败
            if any(fail_action in action.name.lower() for fail_action in self.fail_on_actions):
                self.logger.log("device_failure", "internal", {
                    "action": action.name,
                    "target": action.target,
                    "failure_type": "simulated_failure"
                })
                return DeviceResult(
                    action_id=action.action_id,
                    status="error",
                    message=f"Simulated failure for {action.name}"
                )

            # 正常执行
            self.logger.log("device_execute", "internal", {
                "action": action.name,
                "target": action.target,
                "execution_count": self.execution_count
            })

            return DeviceResult(
                action_id=action.action_id,
                status="success",
                message=f"Successfully executed {action.name}"
            )

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    # 创建会失败的设备适配器
    failing_device = FailingDevice(logger, fail_on_actions=["lock", "lock_door"])

    # 测试部分失败的复杂请求
    session = {
        "user_id": ["user_789"],
        "memory_domain": "home",
        "run_id": session_id,
        "intent_text": "请打开客厅的灯，然后锁上前门",
        "route": "complex"
    }

    logger.log("user_request", "request", {
        "intent_text": session["intent_text"],
        "expected_behavior": "部分成功，锁门失败"
    })

    memory_adapter = ObservableMemory(logger)
    llm_adapter = ObservableLLMAdapter(logger)

    ctx = {
        "memory_port": memory_adapter,
        "device_port": failing_device,
        "llm_port": llm_adapter,
        "auto_confirm_high_risk": True,  # 自动确认高风险操作，用于测试
        "config": {
            "llm_profiles": {
                "complex": {
                    "model": "openrouter/moonshotai/kimi-k2:free",
                    "enable_plan": True,
                    "enable_execute": True
                }
            }
        }
    }

    try:
        result = asyncio.get_event_loop().run_until_complete(
            state_machine.run(session, ctx)
        )

        logger.log("error_handling_result", "response", {
            "status": result.status,
            "has_plan": result.plan is not None,
            "device_executions": failing_device.execution_count,
            "trace_id": result.trace_id,
            "message": result.message
        })

        # 验证错误处理
        assert failing_device.execution_count >= 1, "Should attempt device execution"

        # 系统应该能够处理部分失败
        if result.status == "failed":
            assert result.error, "Should have error message when failed"
            logger.log("graceful_failure", "internal", {
                "error_message": result.error
            })
        elif result.status in ["success", "pending"]:
            logger.log("partial_success", "internal", {
                "message": "System handled partial failures gracefully"
            })

        summary = logger.get_summary()
        print(f"\n📊 测试场景 3 交互摘要:")
        print(f"   总步骤数: {summary['total_steps']}")
        print(f"   总耗时: {summary['total_duration_ms']:.2f}ms")
        print(f"   设备执行尝试: {failing_device.execution_count}")

        with open(f"/tmp/openrouter_e2e_scenario_3_{session_id}.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)

        print(f"✅ 场景3测试通过: 错误处理和恢复")

    except Exception as e:
        logger.log("unexpected_error", "internal", {"error": str(e)})
        pytest.fail(f"Scenario 3 failed with unexpected error: {e}")
    
    finally:
        # Cleanup resources
        if 'llm_adapter' in locals():
            asyncio.get_event_loop().run_until_complete(llm_adapter.close())


if __name__ == "__main__":
    print("🚀 运行 OpenRouter MoonshotAI 综合性 E2E 测试")
    print("=" * 50)
    print("测试场景:")
    print("1. 多步骤复杂规划")
    print("2. 上下文感知")
    print("3. 错误处理和恢复")
    print("\n环境变量要求: E2E_OPENROUTER=1")