#!/usr/bin/env python3
"""
交互日志分析器
详细展示和分析测试过程中生成的交互日志
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Dict


def collect_recent_logs(hours: int = 1) -> List[Dict]:
    """收集最近的交互日志"""
    log_files = []
    temp_dir = Path("/tmp")
    
    patterns = [
        "openrouter_e2e_*.json",
        "glm_e2e_*.json"
    ]
    
    print(f"\n🔍 正在搜索最近 {hours} 小时内的交互日志...\n")
    
    import time
    current_time = time.time()
    cutoff_time = current_time - (hours * 3600)
    
    for pattern in patterns:
        found_files = list(temp_dir.glob(pattern))
        for log_file in found_files:
            try:
                mtime = log_file.stat().st_mtime
                if mtime >= cutoff_time:
                    with open(log_file, 'r', encoding='utf-8') as f:
                        log_data = json.load(f)
                        log_files.append({
                            "file_name": log_file.name,
                            "file_path": str(log_file),
                            "data": log_data,
                            "modified_time": datetime.fromtimestamp(mtime)
                        })
            except Exception as e:
                print(f"   ⚠️  无法读取 {log_file.name}: {e}")
    
    # 按修改时间排序（最新的在前）
    log_files.sort(key=lambda x: x["modified_time"], reverse=True)
    
    print(f"✅ 找到 {len(log_files)} 个日志文件\n")
    return log_files


def display_log_summary(log_files: List[Dict]):
    """显示日志摘要列表"""
    print(f"{'='*80}")
    print(f"📋 交互日志摘要列表")
    print(f"{'='*80}\n")
    
    for idx, log_file in enumerate(log_files, 1):
        data = log_file["data"]
        mtime = log_file["modified_time"]
        
        print(f"{idx}. 📄 {log_file['file_name']}")
        print(f"   ⏰ 时间: {mtime.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"   🆔 Session: {data.get('session_id', 'N/A')}")
        print(f"   📝 步骤数: {data.get('total_steps', 0)}")
        print(f"   ⏱️  耗时: {data.get('total_duration_ms', 0):.2f}ms")
        print()


def display_detailed_log(log_file: Dict):
    """详细展示单个日志文件"""
    data = log_file["data"]
    
    print(f"\n{'▼'*80}")
    print(f"📄 日志详情: {log_file['file_name']}")
    print(f"{'─'*80}\n")
    
    # 显示元数据
    print(f"   🔑 Session ID: {data.get('session_id', 'N/A')}")
    print(f"   ⏱️  总耗时: {data.get('total_duration_ms', 0):.2f}ms")
    print(f"   📝 总步骤数: {data.get('total_steps', 0)}")
    print(f"   📅 修改时间: {log_file['modified_time'].strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 显示步骤详情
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
                    print(f"         ├─ 📝 用户意图: {step_data['intent_text']}")
                
                # 场景描述
                if 'scenario' in step_data:
                    print(f"         ├─ 🎬 场景: {step_data['scenario']}")
                if 'description' in step_data:
                    print(f"         ├─ 📖 描述: {step_data['description']}")
                
                # 查询和结果
                if 'query' in step_data:
                    query = step_data['query']
                    if len(query) > 100:
                        query = query[:100] + "..."
                    print(f"         ├─ 🔍 查询: {query}")
                
                if 'result_count' in step_data:
                    print(f"         ├─ 📊 结果数: {step_data['result_count']}")
                
                if 'hints' in step_data:
                    print(f"         ├─ 💡 提示: {step_data['hints']}")
                
                # 动作信息
                if 'action' in step_data:
                    action = step_data['action']
                    if isinstance(action, dict):
                        print(f"         ├─ 🔧 动作ID: {action.get('action_id', 'N/A')}")
                        print(f"         ├─ 🔧 动作名: {action.get('name', 'N/A')}")
                        print(f"         ├─ 🎯 目标: {action.get('target', 'N/A')}")
                        if 'description' in action:
                            print(f"         ├─ 📝 动作描述: {action['description']}")
                    else:
                        print(f"         ├─ 🔧 动作: {action}")
                
                # 目标
                if 'target' in step_data and 'action' not in step_data:
                    print(f"         ├─ 🎯 目标: {step_data['target']}")
                
                # 状态信息
                if 'status' in step_data:
                    status_emoji = "✅" if step_data['status'] == 'success' else "❌"
                    print(f"         ├─ 📊 状态: {step_data['status']} {status_emoji}")
                
                # 消息
                if 'message' in step_data:
                    msg = step_data['message']
                    if isinstance(msg, str) and len(msg) > 150:
                        msg = msg[:150] + "..."
                    print(f"         ├─ 💬 消息: {msg}")
                
                # 设备执行信息
                if 'device_executions' in step_data:
                    print(f"         ├─ 🔧 设备执行次数: {step_data['device_executions']}")
                
                if 'execution_latency_ms' in step_data:
                    print(f"         ├─ ⏱️  执行延迟: {step_data['execution_latency_ms']:.2f}ms")
                
                # 计划信息
                if 'has_plan' in step_data:
                    print(f"         ├─ 📋 包含计划: {'是' if step_data['has_plan'] else '否'}")
                
                # Trace ID
                if 'trace_id' in step_data and step_data['trace_id']:
                    print(f"         ├─ 🔍 Trace: {step_data['trace_id'][:16]}...")
            
            # 步骤级别的 trace_id
            if 'trace_id' in step and step['trace_id']:
                print(f"         └─ 🔍 步骤Trace: {step['trace_id'][:16]}...")
            else:
                print(f"         └─ (结束)")
            
            print()
    
    print(f"{'▲'*80}\n")


def calculate_statistics(log_files: List[Dict]) -> Dict:
    """计算统计数据"""
    stats = {
        "total_logs": len(log_files),
        "total_steps": 0,
        "total_duration_ms": 0,
        "avg_step_latency_ms": 0,
        "max_step_latency_ms": 0,
        "min_step_latency_ms": float('inf'),
        "request_steps": 0,
        "response_steps": 0,
        "internal_steps": 0,
        "scenarios": set()
    }
    
    all_latencies = []
    
    for log_file in log_files:
        data = log_file["data"]
        
        stats["total_steps"] += data.get("total_steps", 0)
        stats["total_duration_ms"] += data.get("total_duration_ms", 0)
        
        if "steps" in data:
            for step in data["steps"]:
                step_type = step.get("step_type", "")
                if step_type == "request":
                    stats["request_steps"] += 1
                elif step_type == "response":
                    stats["response_steps"] += 1
                elif step_type == "internal":
                    stats["internal_steps"] += 1
                
                if "latency_ms" in step:
                    latency = step["latency_ms"]
                    all_latencies.append(latency)
                    stats["max_step_latency_ms"] = max(stats["max_step_latency_ms"], latency)
                    stats["min_step_latency_ms"] = min(stats["min_step_latency_ms"], latency)
                
                # 收集场景
                if "data" in step and "scenario" in step["data"]:
                    stats["scenarios"].add(step["data"]["scenario"])
    
    if all_latencies:
        stats["avg_step_latency_ms"] = sum(all_latencies) / len(all_latencies)
    
    if stats["min_step_latency_ms"] == float('inf'):
        stats["min_step_latency_ms"] = 0
    
    return stats


def display_statistics(stats: Dict):
    """显示统计信息"""
    print(f"\n{'='*80}")
    print(f"📊 统计分析")
    print(f"{'='*80}\n")
    
    print(f"📁 日志文件数: {stats['total_logs']}")
    print(f"📝 总步骤数: {stats['total_steps']}")
    print(f"⏱️  总耗时: {stats['total_duration_ms']:.2f}ms ({stats['total_duration_ms']/1000:.2f}s)")
    print()
    
    print(f"📤 请求步骤: {stats['request_steps']}")
    print(f"📥 响应步骤: {stats['response_steps']}")
    print(f"⚙️  内部步骤: {stats['internal_steps']}")
    print()
    
    print(f"⏱️  平均延迟: {stats['avg_step_latency_ms']:.2f}ms")
    print(f"⏱️  最大延迟: {stats['max_step_latency_ms']:.2f}ms")
    print(f"⏱️  最小延迟: {stats['min_step_latency_ms']:.2f}ms")
    print()
    
    if stats['scenarios']:
        print(f"🎬 测试场景: {', '.join(stats['scenarios'])}")
    
    print(f"\n{'='*80}\n")


def main():
    """主函数"""
    print("🔍 交互日志分析器")
    print("=" * 80)
    
    # 收集日志
    log_files = collect_recent_logs(hours=1)
    
    if not log_files:
        print("⚠️  未找到最近的交互日志文件")
        return 1
    
    # 显示摘要
    display_log_summary(log_files)
    
    # 显示详细信息
    print(f"{'='*80}")
    print(f"📊 详细交互数据")
    print(f"{'='*80}")
    
    for log_file in log_files:
        display_detailed_log(log_file)
    
    # 显示统计
    stats = calculate_statistics(log_files)
    display_statistics(stats)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
