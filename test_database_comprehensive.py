#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MOYAN Agent Infrastructure - 综合数据库测试脚本
用于一键测试和展示两个数据库的完整信息，包括对比分析

使用方法:
    python test_database_comprehensive.py
如果需要清空两个数据库，请使用:
    curl -X DELETE http://localhost:6333/collections/memory_text && curl -X DELETE http://localhost:6333/collections/memory_clip_image && curl -X DELETE http://localhost:6333/collections/memory_audio && curl -X DELETE http://localhost:6333/collections/memory_image
    docker exec neo4j cypher-shell -u neo4j -p zhaoxiang973100 --format plain -d neo4j "MATCH (n) DETACH DELETE n"
    记住，这两个就是删除命令。
作者: Claude Code
创建时间: 2025-11-04
"""

import json
import requests
import subprocess
import random
import asyncio
from datetime import datetime
from typing import Dict, List, Any


class DatabaseTester:
    """综合数据库测试器"""

    def __init__(self):
        self.qdrant_base = "http://localhost:6333"
        self.memory_api_base = "http://127.0.0.1:8000"
        self.neo4j_uri = "bolt://127.0.0.1:7687"
        self.neo4j_user = "neo4j"
        self.neo4j_password = "zhaoxiang973100"
        self.results = {
            "timestamp": datetime.now().isoformat(),
            "qdrant": {},
            "neo4j": {},
            "sync_status": {},
            "tests": {}
        }

    def run_command(self, cmd: str) -> tuple:
        """执行shell命令"""
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True, timeout=30
            )
            return result.stdout.strip(), result.stderr.strip()
        except subprocess.TimeoutExpired:
            return "", "Command timeout"
        except Exception as e:
            return "", str(e)

    def test_qdrant_collections(self):
        """测试Qdrant集合"""
        print("\n=== 1. QDRANT数据库测试 ===")

        try:
            resp = requests.get(f"{self.qdrant_base}/collections", timeout=10)
            if resp.status_code == 200:
                collections = resp.json().get("result", {}).get("collections", [])
                self.results["qdrant"]["collections"] = collections
                print(f"✓ 找到 {len(collections)} 个集合")

                # 检查每个集合的详情
                for coll_info in collections:
                    coll_name = coll_info.get("name", "unknown")
                    print(f"\n--- 集合: {coll_name} ---")

                    # 获取集合统计信息
                    try:
                        scroll_resp = requests.post(
                            f"{self.qdrant_base}/collections/{coll_name}/points/scroll",
                            json={"limit": 1000, "with_vectors": False},
                            timeout=10
                        )

                        if scroll_resp.status_code == 200:
                            points_data = scroll_resp.json().get("result", {})
                            count = len(points_data.get("points", []))
                            has_more = points_data.get("next_page_offset") is not None

                            print(f"  数据量: {count}")
                            print(f"  分页: {'是' if has_more else '否'}")

                            # 检查样本数据
                            if points_data.get("points"):
                                sample = points_data["points"][0]
                                payload = sample.get("payload", {})
                                metadata = payload.get("metadata", {})

                                print(f"  样本ID: {sample.get('id', 'N/A')}")
                                print(f"  元数据字段数: {len(metadata)}")
                                print(f"  模态: {payload.get('modality', 'N/A')}")
                                print(f"  记忆域: {metadata.get('memory_domain', 'N/A')}")

                                self.results["qdrant"][coll_name] = {
                                    "exists": True,
                                    "data_count": count,
                                    "has_pagination": has_more,
                                    "sample_id": sample.get("id"),
                                    "modality": payload.get("modality"),
                                    "memory_domain": metadata.get("memory_domain"),
                                    "metadata_fields": len(metadata)
                                }
                    except Exception as e:
                        print(f"  ✗ 错误: {e}")
                        self.results["qdrant"][coll_name] = {"exists": True, "error": str(e)}

            else:
                print(f"✗ 无法连接Qdrant: {resp.status_code}")
                self.results["qdrant"]["error"] = f"HTTP {resp.status_code}"
        except Exception as e:
            print(f"✗ Qdrant连接失败: {e}")
            self.results["qdrant"]["error"] = str(e)

    def test_neo4j_nodes(self):
        """测试Neo4j节点"""
        print("\n=== 2. NEO4J数据库测试 ===")

        cmd = "docker exec neo4j cypher-shell -u neo4j -p zhaoxiang973100 --format plain -d neo4j"
        commands = [
            ("总节点数", "MATCH (n:Entity) RETURN count(*) as count"),
            ("模态分布", "MATCH (n:Entity) RETURN n.modality as modality, count(*) as count ORDER BY count DESC"),
            ("记忆域分布", "MATCH (n:Entity) RETURN n.memory_domain as domain, count(*) as count ORDER BY count DESC"),
            ("关系总数", "MATCH ()-[r]->() RETURN count(*) as count"),
            ("关系类型分布", "MATCH ()-[r]->() RETURN type(r) as rel_type, count(*) as count ORDER BY count DESC"),
            ("clip_id范围", "MATCH (n) WHERE n.clip_id IS NOT NULL RETURN min(n.clip_id) as min_clip, max(n.clip_id) as max_clip, count(*) as count"),
            ("时间戳字段", "MATCH (n) WHERE n.timestamp IS NOT NULL RETURN count(*) as count"),
            ("节点属性样本", "MATCH (n) RETURN keys(n) as keys LIMIT 1")
        ]

        self.results["neo4j"] = {}

        for name, query in commands:
            print(f"\n--- {name} ---")
            full_cmd = f'{cmd} "{query}"'
            stdout, stderr = self.run_command(full_cmd)

            if stderr:
                print(f"✗ 错误: {stderr}")
                self.results["neo4j"][name] = {"error": stderr}
            else:
                print(f"✓ {stdout}")
                self.results["neo4j"][name] = {"result": stdout}

    def test_graph_expansion(self):
        """测试图扩展功能"""
        print("\n=== 3. 图扩展功能测试 ===")

        test_cases = [
            {"query": "咖啡桌", "topk": 2},
            {"query": "客厅", "topk": 3},
            {"query": "沙发", "topk": 2}
        ]

        self.results["tests"]["graph_expansion"] = []

        for i, test in enumerate(test_cases, 1):
            print(f"\n--- 测试 {i}: 查询'{test['query']}' ---")

            try:
                resp = requests.post(
                    f"{self.memory_api_base}/search",
                    json={
                        "query": test["query"],
                        "topk": test["topk"],
                        "expand_graph": True,
                        "threshold": 0.0
                    },
                    timeout=30
                )

                if resp.status_code == 200:
                    data = resp.json()
                    hits = data.get("hits", [])
                    neighbors = data.get("neighbors", {})
                    trace = data.get("trace", {})

                    hits_count = len(hits)
                    neighbors_count = len(neighbors.get("neighbors", {}))

                    print(f"  ✓ 向量命中: {hits_count} 个")
                    print(f"  ✓ 图扩展: {neighbors_count} 个种子")
                    print(f"  ✓ 延迟: {trace.get('latency_ms', 'N/A')}ms")

                    if hits:
                        sample_hit = hits[0]
                        print(f"  ✓ 最佳匹配: {sample_hit.get('entry', {}).get('contents', [''])[0][:50]}...")

                    self.results["tests"]["graph_expansion"].append({
                        "query": test["query"],
                        "hits": hits_count,
                        "seeds": neighbors_count,
                        "latency_ms": trace.get("latency_ms"),
                        "status": "success"
                    })
                else:
                    print(f"  ✗ 错误: HTTP {resp.status_code}")
                    self.results["tests"]["graph_expansion"].append({
                        "query": test["query"],
                        "error": f"HTTP {resp.status_code}",
                        "status": "failed"
                    })

            except Exception as e:
                print(f"  ✗ 异常: {e}")
                self.results["tests"]["graph_expansion"].append({
                    "query": test["query"],
                    "error": str(e),
                    "status": "error"
                })

    def test_memory_api(self):
        """测试Memory API"""
        print("\n=== 4. MEMORY API测试 ===")

        try:
            resp = requests.get(f"{self.memory_api_base}/health", timeout=10)
            if resp.status_code == 200:
                health = resp.json()
                print(f"✓ API状态: {health}")

                self.results["tests"]["api_health"] = {
                    "status": "success",
                    "health": health
                }
            else:
                print(f"✗ API错误: {resp.status_code}")
                self.results["tests"]["api_health"] = {"status": "failed", "error": f"HTTP {resp.status_code}"}
        except Exception as e:
            print(f"✗ API连接失败: {e}")
            self.results["tests"]["api_health"] = {"status": "error", "error": str(e)}

    def compare_sync_status(self):
        """对比同步状态"""
        print("\n=== 5. 数据同步对比 ===")

        # 获取总节点数
        cmd = "docker exec neo4j cypher-shell -u neo4j -p zhaoxiang973100 --format plain -d neo4j 'MATCH (n:Entity) RETURN count(*) as count'"
        stdout, stderr = self.run_command(cmd)

        neo4j_count = 0
        if stdout and "count" in stdout:
            lines = stdout.split("\n")
            if len(lines) >= 2:
                try:
                    neo4j_count = int(lines[1].strip())
                except:
                    pass

        # 计算Qdrant总向量数
        qdrant_count = 0
        if "qdrant" in self.results:
            for key, value in self.results["qdrant"].items():
                if key != "error" and isinstance(value, dict) and value.get("exists"):
                    qdrant_count += value.get("data_count", 0)

        print(f"Neo4j节点数: {neo4j_count}")
        print(f"Qdrant向量数: {qdrant_count}")
        print(f"同步率: {(neo4j_count / max(1, qdrant_count) * 100):.1f}%" if qdrant_count > 0 else "Qdrant无数据")

        self.results["sync_status"] = {
            "neo4j_nodes": neo4j_count,
            "qdrant_vectors": qdrant_count,
            "sync_rate": neo4j_count / max(1, qdrant_count) if qdrant_count > 0 else 0
        }

    def test_temporal_features(self):
        """测试时序功能"""
        print("\n=== 6. 时序功能测试 ===")

        # 检查时序关系
        temporal_relations = ["TEMPORAL_NEXT", "TEMPORAL", "timestamp", "AFTER", "BEFORE"]
        self.results["tests"]["temporal"] = {}

        cmd = "docker exec neo4j cypher-shell -u neo4j -p zhaoxiang973100 --format plain -d neo4j"

        for rel in temporal_relations:
            print(f"\n--- 检查关系: {rel} ---")
            query = f"MATCH ()-[r:{rel}]->() RETURN count(*) as count"
            full_cmd = f'{cmd} "{query}"'
            stdout, stderr = self.run_command(full_cmd)

            count = 0
            if stdout and "count" in stdout:
                lines = stdout.split("\n")
                if len(lines) >= 2:
                    try:
                        count = int(lines[1].strip())
                    except:
                        pass

            print(f"  关系数: {count}")
            self.results["tests"]["temporal"][rel] = count

        # 检查clip_id时序
        print(f"\n--- clip_id时序数据 ---")
        query = "MATCH (n) WHERE n.clip_id IS NOT NULL RETURN min(n.clip_id) as min_clip, max(n.clip_id) as max_clip, count(*) as count"
        full_cmd = f'{cmd} "{query}"'
        stdout, stderr = self.run_command(full_cmd)

        if stdout:
            print(f"  {stdout}")
            self.results["tests"]["temporal"]["clip_id"] = stdout

    async def test_temporal_memory_chains(self):
        """测试时序记忆链构建"""
        print("\n=== 7. 时序记忆链构建测试 ===")

        try:
            from neo4j import GraphDatabase

            driver = GraphDatabase.driver(self.neo4j_uri, auth=(self.neo4j_user, self.neo4j_password))

            self.results["tests"]["temporal_chains"] = []

            with driver.session() as session:
                # 1. 获取所有有TEMPORAL_NEXT关系的节点（优先选择有文本内容的）
                temporal_nodes = await self.run_cypher(session, """
                    MATCH (n:Entity)-[:TEMPORAL_NEXT]->(:Entity)
                    WHERE n.text IS NOT NULL AND n.text <> ''
                    RETURN DISTINCT n.id as id, n.text as text, n.timestamp as timestamp, n.kind as kind, n.source as source
                    ORDER BY n.timestamp
                """)

                if not temporal_nodes:
                    print("❌ 未找到任何时间序列节点")
                    self.results["tests"]["temporal_chains"] = [{"status": "no_temporal_nodes", "message": "未找到时间序列节点"}]
                    return

                # 2. 随机选择3个不同的节点进行测试
                random.seed(42)
                test_samples = random.sample(temporal_nodes, min(3, len(temporal_nodes)))

                for i, sample in enumerate(test_samples, 1):
                    print(f"\n{'='*80}")
                    print(f"🧪 测试样本 {i}/{len(test_samples)}")

                    # 格式化时间戳
                    if sample.get('timestamp'):
                        minutes = int(sample['timestamp'] // 60)
                        seconds = int(sample['timestamp'] % 60)
                        time_str = f"{minutes:02d}:{seconds:02d}"
                    else:
                        time_str = "未知"

                    # 获取文本预览
                    text_preview = sample.get('text', '无文本内容')
                    if len(text_preview) > 60:
                        text_preview = text_preview[:57] + "..."

                    print(f"⏰ 时间点: {time_str}")
                    print(f"📝 事件内容: {text_preview}")
                    print(f"🏷️  记忆类型: {sample.get('kind', '未知')}")
                    print(f"{'='*80}")

                    # 3. 扩展时间序列链
                    chain = await self.traverse_temporal_chain(session, sample['id'], max_hops=10)

                    # 4. 生成语义描述
                    description = await self.build_semantic_description(chain)
                    print(description)

                    # 5. 记录测试结果
                    chain_stats = {
                        "sample_id": sample['id'],
                        "sample_text_preview": text_preview,
                        "chain_length": len(chain),
                        "status": "success" if len(chain) > 0 else "failed"
                    }

                    if chain:
                        # 计算时间跨度
                        timestamps = [node['timestamp'] for node in chain if node['timestamp'] is not None]
                        if timestamps:
                            chain_stats['time_span'] = max(timestamps) - min(timestamps)

                        # 多模态统计
                        modalities = set(node['modality'] for node in chain if node['modality'])
                        chain_stats['modalities'] = list(modalities)
                        chain_stats['is_multimodal'] = len(modalities) > 1

                    self.results["tests"]["temporal_chains"].append(chain_stats)
                    print(f"\n")

            driver.close()

        except Exception as e:
            print(f"❌ 时序记忆链测试失败: {e}")
            import traceback
            traceback.print_exc()
            self.results["tests"]["temporal_chains"] = [{"status": "error", "error": str(e)}]

    async def run_cypher(self, session, query: str, params: Dict = None) -> List[Dict]:
        """执行Cypher查询"""
        try:
            result = session.run(query, parameters=params or {})
            return [record.data() for record in result]
        except Exception as e:
            print(f"  ⚠️  查询失败: {e}")
            return []

    async def traverse_temporal_chain(self, session, start_node_id: str, max_hops: int = 10):
        """按时间序列扩展多跳，获取完整的事件链"""
        chain = []
        visited = set()
        current_id = start_node_id
        hop = 0

        while hop < max_hops and current_id not in visited:
            visited.add(current_id)

            # 获取当前节点完整信息（包括所有语义字段）
            node_info = await self.run_cypher(session, """
                MATCH (n:Entity {id: $node_id})
                OPTIONAL MATCH (n)-[:temporal_next]->(next:Entity)
                RETURN n.id as id,
                       n.text as text,
                       n.timestamp as timestamp,
                       n.kind as kind,
                       n.modality as modality,
                       n.clip_id as clip_id,
                       n.source as source,
                       n.metadata as metadata,
                       next.id as next_id
            """, {"node_id": current_id})

            if not node_info:
                break

            node = node_info[0]
            # 提取完整信息
            chain.append({
                "hop": hop,
                "node_id": node["id"],
                "text": node["text"] or "(无文本内容)",
                "timestamp": node["timestamp"],
                "kind": node["kind"],
                "modality": node["modality"],
                "clip_id": node["clip_id"],
                "source": node.get("source", "unknown"),
                "metadata": node.get("metadata", {}),
                "next_id": node["next_id"]
            })

            # 移动到下一个节点
            if node["next_id"]:
                current_id = node["next_id"]
                hop += 1
            else:
                break

        return chain

    async def build_semantic_description(self, chain: List[Dict]) -> str:
        """将时间序列节点链转换为语义描述"""
        if not chain:
            return "❌ 无法构建时间序列"

        # 统计信息
        total_hops = len(chain)
        node_types = {}
        time_span = None
        clip_transitions = []

        for i, node in enumerate(chain):
            # 统计节点类型
            node_type = f"{node['kind']}/{node['modality']}"
            node_types[node_type] = node_types.get(node_type, 0) + 1

            # 计算时间跨度
            if node['timestamp'] is not None:
                if time_span is None:
                    time_span = {"start": node['timestamp'], "end": node['timestamp']}
                else:
                    time_span["end"] = node['timestamp']

            # 检测clip转换
            if i > 0 and node['clip_id'] != chain[i-1]['clip_id']:
                clip_transitions.append((chain[i-1]['clip_id'], node['clip_id'], i))

        # 构建描述
        description = []

        # 标题
        description.append("="*80)
        description.append(f"🔗 时间序列记忆链分析")
        description.append(f"⏰ 分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        description.append("="*80)

        # 基本信息
        start_node = chain[0]
        end_node = chain[-1]
        description.append(f"\n📊 链统计:")
        description.append(f"  - 总跳数: {total_hops}")
        start_text = (start_node['text'][:40] + "...") if start_node['text'] and len(start_node['text']) > 40 else (start_node['text'] or "无文本内容")
        end_text = (end_node['text'][:40] + "...") if end_node['text'] and len(end_node['text']) > 40 else (end_node['text'] or "无文本内容")
        description.append(f"  - 起始事件: {start_text}")
        description.append(f"  - 结束事件: {end_text}")
        description.append(f"  - 节点类型分布: {dict(sorted(node_types.items(), key=lambda x: x[1], reverse=True))}")

        # 时间信息
        if time_span:
            duration = time_span["end"] - time_span["start"]
            description.append(f"\n⏱️  时间跨度:")
            description.append(f"  - 开始: {time_span['start']:.2f}s")
            description.append(f"  - 结束: {time_span['end']:.2f}s")
            description.append(f"  - 持续时间: {duration:.2f}s")

        # Clip转换信息
        if clip_transitions:
            description.append(f"\n🎬 Clip转换:")
            for prev_clip, next_clip, hop_idx in clip_transitions:
                description.append(f"  - 跳{hop_idx}: {prev_clip} → {next_clip}")

        # 时间序列内容
        description.append(f"\n📜 事件序列内容:")
        for node in chain:
            # 格式化时间戳为可读格式
            if node['timestamp'] is not None:
                minutes = int(node['timestamp'] // 60)
                seconds = int(node['timestamp'] % 60)
                ts = f"{minutes:02d}:{seconds:02d}"
            else:
                ts = "未知"

            # 获取文本内容并优化显示
            text_content = node['text'] or "（无文本）"
            if len(text_content) > 80:
                text_preview = text_content[:77] + "..."
            else:
                text_preview = text_content

            # 根据类型和模态选择emoji和标签
            source = node.get('source', 'unknown')
            if node['modality'] == 'image':
                type_label = "[图像]"
                emoji = "🖼️"
            elif node['modality'] == 'audio' or node['modality'] == 'voice':
                type_label = "[语音]"
                emoji = "🔊"
            elif source == 'asr':
                type_label = "[ASR]"
                emoji = "🎤"
            elif source == 'llm_semantic':
                type_label = "[场景]"
                emoji = "🎬"
            elif source == 'yolo_objects':
                type_label = "[物体]"
                emoji = "🔍"
            elif node['kind'] == 'episodic':
                type_label = "[事件]"
                emoji = "📝"
            elif node['kind'] == 'semantic':
                type_label = "[语义]"
                emoji = "💭"
            else:
                type_label = f"[{source}]"
                emoji = "📄"

            # 输出格式：[序号] 时间 类型emoji 标签 内容
            description.append(f"  [{node['hop']:2d}] {ts:>6} {emoji} {type_label:8s} {text_preview}")

        # 语义连贯性分析
        description.append(f"\n🔍 连贯性分析:")

        # 检查时间连续性
        time_gaps = []
        for i in range(len(chain) - 1):
            if chain[i]['timestamp'] is not None and chain[i+1]['timestamp'] is not None:
                gap = chain[i+1]['timestamp'] - chain[i]['timestamp']
                time_gaps.append(gap)

        if time_gaps:
            avg_gap = sum(time_gaps) / len(time_gaps)
            max_gap = max(time_gaps)
            description.append(f"  - 平均时间间隔: {avg_gap:.2f}s")
            description.append(f"  - 最大时间间隔: {max_gap:.2f}s")
            if max_gap > 30:
                description.append(f"  ⚠️  检测到长时间跳跃，可能存在记忆断层")
            else:
                description.append(f"  ✅ 时间连续性良好")

        # 检查clip内一致性
        if clip_transitions:
            description.append(f"  - 存在{len(clip_transitions)}次Clip转换，属于多片段记忆")
        else:
            description.append(f"  - 单一Clip内记忆，时序紧密")

        # 多模态融合分析
        modalities = set(node['modality'] for node in chain if node['modality'])
        if len(modalities) > 1:
            description.append(f"  - 多模态融合: {sorted(modalities)}")
        else:
            description.append(f"  - 单模态链: {modalities}")

        # 生成总结
        description.append(f"\n💡 总结:")

        if total_hops < 3:
            description.append(f"  ❌ 记忆链过短，可能为孤立节点或起始节点")
        elif total_hops < 5:
            description.append(f"  ⚠️  记忆链较短，事件序列有限")
        else:
            description.append(f"  ✅ 记忆链完整，成功构建了{total_hops}跳的连贯事件序列")

        if time_span and duration < 5:
            description.append(f"  - 短时间密集事件，记忆凝练")
        elif time_span and duration > 60:
            description.append(f"  - 长时间跨度记忆，跨多个场景")

        # 记忆层构建评估
        description.append(f"\n🎯 记忆层构建评估:")

        # 评估标准
        criteria = {
            "时序连贯性": "✅" if not time_gaps or max(time_gaps) < 30 else "⚠️",
            "语义完整性": "✅" if total_hops >= 5 else "⚠️",
            "多模态融合": "✅" if len(modalities) > 1 else "ℹ️",
            "事件链长度": "✅" if total_hops >= 5 else "⚠️"
        }

        for criterion, status in criteria.items():
            description.append(f"  {status} {criterion}")

        description.append("\n" + "="*80)

        return "\n".join(description)

    def generate_report(self):
        print("\n" + "="*80)
        print("              MOYAN数据库综合测试报告")
        print("="*80)

        report = f"""
测试时间: {self.results['timestamp']}

一、QDRANT数据库状态
==================
集合总数: {len(self.results.get('qdrant', {}).get('collections', []))}
"""

        for coll_name, info in self.results.get("qdrant", {}).items():
            if isinstance(info, dict) and info.get("exists"):
                report += f"""
{coll_name}:
  - 数据量: {info.get('data_count', 0)}
  - 模态: {info.get('modality', 'N/A')}
  - 记忆域: {info.get('memory_domain', 'N/A')}
"""

        report += f"""
二、NEO4J数据库状态
==================
"""

        for key, info in self.results.get("neo4j", {}).items():
            if isinstance(info, dict) and "result" in info:
                report += f"{key}: {info['result']}\n"

        report += f"""
三、数据同步状态
==================
Neo4j节点数: {self.results['sync_status'].get('neo4j_nodes', 0)}
Qdrant向量数: {self.results['sync_status'].get('qdrant_vectors', 0)}
同步率: {self.results['sync_status'].get('sync_rate', 0)*100:.1f}%

四、图扩展测试
=============
"""

        for test in self.results.get("tests", {}).get("graph_expansion", []):
            status_icon = "✓" if test.get("status") == "success" else "✗"
            report += f"{status_icon} 查询'{test.get('query')}': {test.get('hits', 0)}个命中, {test.get('seeds', 0)}个种子\n"

        report += f"""
五、时序功能状态
===============
"""

        for rel, count in self.results.get("tests", {}).get("temporal", {}).items():
            if isinstance(count, int):
                report += f"{rel}: {count}个关系\n"

        report += f"""
六、时序记忆链测试
===============
"""

        temporal_chains = self.results.get("tests", {}).get("temporal_chains", [])
        if temporal_chains and isinstance(temporal_chains, list):
            for chain in temporal_chains:
                if isinstance(chain, dict) and chain.get("status") == "success":
                    report += f"✅ 记忆链测试成功\n"
                    report += f"  - 链长度: {chain.get('chain_length', 0)} 跳\n"
                    report += f"  - 事件预览: {chain.get('sample_text_preview', 'N/A')}\n"
                    if 'time_span' in chain:
                        report += f"  - 时间跨度: {chain['time_span']:.2f}s\n"
                    if 'is_multimodal' in chain:
                        modal_type = "多模态" if chain['is_multimodal'] else "单模态"
                        report += f"  - 模态类型: {modal_type}\n"
                elif isinstance(chain, dict) and chain.get("status") == "no_temporal_nodes":
                    report += f"⚠️ 未找到时间序列节点\n"
                elif isinstance(chain, dict) and chain.get("status") == "error":
                    report += f"❌ 记忆链测试失败: {chain.get('error', '未知错误')}\n"

        report += f"""
七、总结
========
- 系统整体状态: {'正常' if self.results.get('tests', {}).get('api_health', {}).get('status') == 'success' else '异常'}
- 数据同步: {'完整' if self.results['sync_status'].get('sync_rate', 0) > 0.9 else '不完整'}
- 图扩展功能: {'正常' if any(t.get('status') == 'success' for t in self.results.get('tests', {}).get('graph_expansion', [])) else '异常'}
- 时序记忆链: {'正常' if any(isinstance(chain, dict) and chain.get('status') == 'success' for chain in self.results.get('tests', {}).get('temporal_chains', [])) else '异常'}
"""

        print(report)

        # 保存JSON报告
        with open("/Users/zhaoxiang/Library/CloudStorage/OneDrive-个人/MR.Z  所有资料/MOYAN/MOYAN_Agent_Infra/comprehensive_test_report.json", "w", encoding="utf-8") as f:
            json.dump(self.results, f, indent=2, ensure_ascii=False)

        print(f"\n详细JSON报告已保存至: comprehensive_test_report.json")

    async def run_all_tests(self):
        """运行所有测试"""
        print("="*80)
        print("    MOYAN Agent Infrastructure - 综合数据库测试")
        print("="*80)

        self.test_qdrant_collections()
        self.test_neo4j_nodes()
        self.test_memory_api()
        self.test_graph_expansion()
        self.test_temporal_features()
        await self.test_temporal_memory_chains()
        self.compare_sync_status()
        self.generate_report()


if __name__ == "__main__":
    tester = DatabaseTester()
    asyncio.run(tester.run_all_tests())
