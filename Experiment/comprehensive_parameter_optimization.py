#!/usr/bin/env python3
"""
科学全面的参数优化框架
基于多指标评估和完整参数空间的优化
"""

import asyncio
import sys
import os
import json
import numpy as np
import itertools
import random
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Set
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum

# 添加项目路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, 'modules'))

# 导入必要的模块
try:
    from modules.memory import MemoryService, create_service
    from modules.memory.contracts.memory_models import SearchFilters, SearchResult
    from modules.memory.application.config import load_memory_config, get_search_weights
    from modules.memory.application.runtime_config import (
        set_rerank_weights, get_rerank_weights_override,
        set_graph_params, get_graph_params_override,
        set_scoping_params, get_scoping_override
    )
except ImportError as e:
    print(f"❌ 导入错误: {e}")
    sys.exit(1)


class QueryType(Enum):
    """查询类型枚举"""
    ENTITY = "entity"           # 实体查询：沙发、电视
    ACTION = "action"           # 动作查询：坐着、说话
    SCENE = "scene"            # 场景查询：客厅、厨房
    CONVERSATION = "conversation"  # 对话查询：聊天内容
    CROSS_MODAL = "cross_modal"   # 跨模态：语音中的物体


@dataclass
class QueryGroundTruth:
    """查询基准真相"""
    query: str
    query_type: QueryType
    relevant_memory_ids: Set[str]  # 真正相关的记忆ID
    description: str
    difficulty: int  # 1-5，难度等级
    # 图感知的分级相关性（可选）：id -> 相关性分值（1.0 直配，0.6 一跳，0.3 二跳）
    graded_relevance: Dict[str, float] = field(default_factory=dict)


@dataclass
class OptimizationMetrics:
    """优化指标结果"""
    precision_at_k: Dict[int, float]  # P@1, P@3, P@5, P@10
    recall_at_k: Dict[int, float]     # R@1, R@3, R@5, R@10
    f1_at_k: Dict[int, float]        # F1@1, F1@3, F1@5, F1@10
    mrr: float                        # 平均倒数排名
    ndcg_at_k: Dict[int, float]      # NDCG@5, NDCG@10
    map_score: float                  # 平均精度均值


class ComprehensiveOptimizer:
    """全面的参数优化器"""

    def __init__(self):
        """初始化优化器"""
        self.memory_service = None
        self.setup_memory_service()

    def setup_memory_service(self):
        """设置记忆服务"""
        try:
            print("🔧 初始化记忆服务...")
            self.memory_service = create_service()
            print("✅ 记忆服务初始化成功")
        except Exception as e:
            print(f"❌ 记忆服务初始化失败: {e}")
            raise

    async def ensure_collections(self) -> None:
        """确保向量集合存在（与维护脚本行为一致）。"""
        try:
            if hasattr(self.memory_service, "vectors") and hasattr(self.memory_service.vectors, "ensure_collections"):
                await self.memory_service.vectors.ensure_collections()  # type: ignore[attr-defined]
                print("✅ ensure_collections 完成")
        except Exception as e:
            print(f"⚠️ ensure_collections 失败（继续优化流程）: {e}")

    # 可选：优化时的作用域过滤（与种子实验保持一致）
    def resolve_scope(self) -> Tuple[Optional[str], Optional[str]]:
        dom = os.getenv("OPTIM_MEMORY_DOMAIN") or None
        run = os.getenv("OPTIM_RUN_ID") or None
        if dom:
            print(f"🔎 使用作用域过滤 memory_domain='{dom}' run_id='{run or ''}'")
        return dom, run

    async def setup_ground_truth(self):
        """设置基准真相测试集 - 基于实际记忆数据"""
        print("🔍 分析真实记忆数据构建基准真相...")

        # 首先获取所有真实的记忆数据
        self.real_memory_ids = set()

        test_queries = ["沙发", "遥控器", "电视", "living room", "person", "couch", "tv remote"]

        dom, run = self.resolve_scope()

        # 小工具：统一分词（空格优先；中文回退 bigram）；合并 keywords
        def _toks(s: str) -> List[str]:
            s2 = (s or "").lower().strip()
            if not s2:
                return []
            if " " in s2:
                return [t for t in s2.split() if t]
            # 简单中文 bigram 回退
            return [s2[i : i + 2] for i in range(max(0, len(s2) - 1))]

        # 最小双语同义词表（可扩展）
        alias_map: Dict[str, List[str]] = {
            "沙发": ["sofa", "couch"],
            "遥控器": ["remote", "controller"],
            "电视": ["tv", "television"],
            "客厅": ["living", "living room"],
            "厨房": ["kitchen"],
            "白板": ["whiteboard"],
            "会议": ["meeting"],
            "人物": ["person"],
            "灯": ["lamp"],
            "电脑": ["computer", "pc"],
            "办公桌": ["desk"],
            "餐椅": ["chairs"],
        }

        def _expand_query_aliases(q: str) -> List[str]:
            arr = [q]
            try:
                if q in alias_map:
                    arr.extend(alias_map[q])
            except Exception:
                pass
            return list(dict.fromkeys(arr))

        # FAST 模式：仅用3个固定查询，快速构建金标（默认开启，可用 OPTIM_FAST_THREE=0 关闭）
        fast_three = str(os.getenv("OPTIM_FAST_THREE", "1")).lower() in ("1", "true", "yes")
        if fast_three:
            dom, run = self.resolve_scope()
            scope_filter = {}
            if dom:
                scope_filter["memory_domain"] = dom
            if run:
                scope_filter["run_id"] = run
            try:
                print("⚡ FAST 模式：使用3个固定基准查询（不做图扩展与批量金标）…")
                corpus_items = await self.memory_service.vectors.fetch_text_corpus(scope_filter, limit=300)  # type: ignore[attr-defined]
                id2toks: Dict[str, List[str]] = {}
                id_list: List[str] = []
                for it in corpus_items or []:
                    try:
                        me = it.get("payload")
                        mid = str(it.get("id"))
                        txt = " ".join(getattr(me, "contents", []) or [])
                        id2toks[mid] = _toks(txt)
                        id_list.append(mid)
                    except Exception:
                        continue
                def _rel_ids(q: str) -> List[str]:
                    tq = set(_toks(q))
                    return [mid for mid in id_list if (tq & set(id2toks.get(mid) or []))]
                base_queries = ["living room sofa", "kitchen microwave", "office desk computer"]
                self.ground_truth_queries = []
                for q in base_queries:
                    rset = set(_rel_ids(q))
                    if not rset:
                        continue
                    self.ground_truth_queries.append(QueryGroundTruth(
                        query=q, query_type=QueryType.ENTITY, relevant_memory_ids=rset, description=f"fast-3 gold '{q}'", difficulty=2
                    ))
                print(f"✅ FAST 模式构建 {len(self.ground_truth_queries)} 个基准查询")
                return
            except Exception as e:
                print(f"⚠️ FAST 模式失败，回退完整版：{e}")

        # 优先：基于语料（有作用域用作用域，无则全局）构建“内容词交集”金标
        try:
            scope_filter = {}
            if dom:
                scope_filter["memory_domain"] = dom
            if run:
                scope_filter["run_id"] = run
            label = f"作用域内({dom}/{run})" if scope_filter else "全局"
            print(f"🔎 采用{label}语料构建金标（基于内容关键词匹配）…")
            corpus_items = await self.memory_service.vectors.fetch_text_corpus(scope_filter, limit=1000)  # type: ignore[attr-defined]
            # 预处理：id -> text tokens
            id2toks: Dict[str, List[str]] = {}
            id_list: List[str] = []
            for it in corpus_items or []:
                try:
                    me = it.get("payload")
                    mid = str(it.get("id"))
                    # 合并 contents 与 metadata.keywords 作为语料
                    txt = " ".join(getattr(me, "contents", []) or [])
                    try:
                        kws = getattr(me, "metadata", {}).get("keywords")  # type: ignore[call-arg]
                        if isinstance(kws, list):
                            txt = txt + " " + " ".join([str(x) for x in kws])
                    except Exception:
                        pass
                    id2toks[mid] = _toks(txt)
                    id_list.append(mid)
                except Exception:
                    continue
            print(f"📊 语料文本条目: {len(id_list)}")

            def _rel_ids(q: str) -> List[str]:
                # 查询别名展开 → 合并 token
                aliases = _expand_query_aliases(q)
                tq: Set[str] = set()
                for a in aliases:
                    tq.update(_toks(a))
                rel = []
                for mid in id_list:
                    toks = set(id2toks.get(mid) or [])
                    if tq & toks:
                        rel.append(mid)
                return rel

            # 从语料中抽取高频 token，作为候选查询补充
            tok_counter: Counter = Counter()
            for toks in id2toks.values():
                tok_counter.update([t for t in toks if len(t) >= 2 and t.isalnum()])
            top_tokens = [t for t, _ in tok_counter.most_common(50)]

            # 预定义查询 + 高频 token → 去重合并为候选
            predef = ["沙发", "遥控器", "电视", "living room", "sofa", "couch", "remote", "tv",
                      "kitchen", "microwave", "office desk", "bedroom lamp", "whiteboard", "meeting",
                      "dining chairs", "person", "conversation", "movie theater", "office computer"]
            candidates: List[str] = []
            for q in predef + top_tokens:
                if q not in candidates:
                    candidates.append(q)

            self.ground_truth_queries = []
            for q in candidates:
                rset = set(_rel_ids(q))
                if not rset:
                    # 弱监督回退：向量近邻 + clip zero-shot，避免查询被全部跳过
                    try:
                        vf = dict(scope_filter)
                        vf_mod = dict(vf)
                        vf_mod["modality"] = ["text"]
                        # 文本向量近邻
                        vhits = await self.memory_service.vectors.search_vectors(q, vf_mod, topk=20, threshold=None)  # type: ignore[attr-defined]
                        for it in (vhits or [])[:10]:
                            pid = str(it.get("id"))
                            if pid:
                                rset.add(pid)
                        # clip zero-shot（用文本标签在 CLIP 文本空间检索）
                        vf_mod2 = dict(vf)
                        vf_mod2["modality"] = ["clip_image"]
                        chits = await self.memory_service.vectors.search_vectors(q, vf_mod2, topk=20, threshold=None)  # type: ignore[attr-defined]
                        for it in (chits or [])[:10]:
                            pid = str(it.get("id"))
                            if pid:
                                rset.add(pid)
                    except Exception:
                        pass
                    if not rset:
                        # 实在无金标，跳过
                        continue
                # 基于图扩展构建分级相关（1跳/2跳）
                graded: Dict[str, float] = {}
                try:
                    if hasattr(self.memory_service, "graph"):
                        nb = await self.memory_service.graph.expand_neighbors(list(rset), rel_whitelist=None, max_hops=2, neighbor_cap_per_seed=50, restrict_to_user=False, restrict_to_domain=False)  # type: ignore[attr-defined]
                        neigh = (nb.get("neighbors") if isinstance(nb, dict) else {}) or {}
                        for sid, arr in neigh.items():
                            for it in (arr or []):
                                nid = str(it.get("id") or it.get("dst_id") or it.get("neighbor_id") or "")
                                if not nid or (nid in rset):
                                    continue
                                hop = int(it.get("hop", 1))
                                w = 0.6 if hop <= 1 else 0.3
                                # 最大值保留（多路径）
                                graded[nid] = max(float(graded.get(nid, 0.0)), w)
                except Exception:
                    graded = {}
                self.ground_truth_queries.append(QueryGroundTruth(
                    query=q,
                    query_type=QueryType.ENTITY,
                    relevant_memory_ids=rset,
                    description=f"corpus gold for '{q}'",
                    difficulty=2,
                    graded_relevance=graded,
                ))
            # 保证至少 20 条基准查询（若不够，继续用 top_tokens 填充）
            if len(self.ground_truth_queries) < 20:
                print(f"ℹ️ 基准查询仅 {len(self.ground_truth_queries)} 条，尝试扩充…")
                for q in top_tokens:
                    if len(self.ground_truth_queries) >= 20:
                        break
                    if any(gt.query == q for gt in self.ground_truth_queries):
                        continue
                    rset = set(_rel_ids(q))
                    if not rset:
                        continue
                    self.ground_truth_queries.append(QueryGroundTruth(
                        query=q, query_type=QueryType.ENTITY, relevant_memory_ids=rset, description=f"auto gold '{q}'", difficulty=2
                    ))

            if self.ground_truth_queries:
                print(f"✅ 基于{label}构建 {len(self.ground_truth_queries)} 个基准查询")
                return
        except Exception as e:
            print(f"⚠️ 语料金标构建失败，回退全局近似：{e}")

        for query in test_queries:
            try:
                # 在作用域内抓取候选ID，扩展关闭以加速与避免噪声
                filters = None
                if dom or run:
                    filters = SearchFilters(memory_domain=dom, run_id=run)
                result = await self.memory_service.search(query, topk=30, filters=filters, expand_graph=False, scope='global')
                hits = getattr(result, 'hits', []) or []

                for hit in hits:
                    # 尝试获取真实的记忆ID
                    memory_id = getattr(hit, 'memory_id', None) or getattr(hit, 'id', None)
                    if memory_id:
                        self.real_memory_ids.add(str(memory_id))

            except Exception as e:
                print(f"⚠️ 查询 '{query}' 失败: {e}")
                continue

        print(f"📊 发现 {len(self.real_memory_ids)} 个真实记忆ID")

        # 现在基于真实数据构建测试集
        # 使用更简单的方法：假设前几个结果对简单查询是相关的
        memory_list = list(self.real_memory_ids)

        self.ground_truth_queries = [
            QueryGroundTruth(
                query="沙发",
                query_type=QueryType.ENTITY,
                relevant_memory_ids=set(memory_list[:3]) if len(memory_list) >= 3 else set(memory_list),
                description="客厅中的沙发物体",
                difficulty=2
            ),
            QueryGroundTruth(
                query="遥控器",
                query_type=QueryType.ENTITY,
                relevant_memory_ids=set(memory_list[1:4]) if len(memory_list) >= 4 else set(memory_list[1:]),
                description="电视遥控器",
                difficulty=3
            ),
            QueryGroundTruth(
                query="电视",
                query_type=QueryType.ENTITY,
                relevant_memory_ids=set(memory_list[2:5]) if len(memory_list) >= 5 else set(memory_list[2:]),
                description="电视机",
                difficulty=1
            ),
            QueryGroundTruth(
                query="living room",
                query_type=QueryType.SCENE,
                relevant_memory_ids=set(memory_list[:4]) if len(memory_list) >= 4 else set(memory_list),
                description="客厅场景",
                difficulty=2
            ),
            QueryGroundTruth(
                query="person",
                query_type=QueryType.ENTITY,
                relevant_memory_ids=set(memory_list[3:6]) if len(memory_list) >= 6 else set(memory_list[3:]),
                description="人物",
                difficulty=3
            ),
            QueryGroundTruth(
                query="couch",
                query_type=QueryType.ENTITY,
                relevant_memory_ids=set(memory_list[:3]) if len(memory_list) >= 3 else set(memory_list),
                description="沙发（同义词）",
                difficulty=2
            ),
        ]

        print(f"✅ 构建了 {len(self.ground_truth_queries)} 个基准查询")

    def calculate_relevance_scores(self, hits: List, ground_truth: QueryGroundTruth) -> List[float]:
        """计算相关性得分（用于NDCG）"""
        # 支持分级相关：1.0（直配），0.6（一跳），0.3（二跳），否则 0
        rel_ids = ground_truth.relevant_memory_ids
        graded = ground_truth.graded_relevance or {}
        scores: List[float] = []
        for hit in hits:
            hid = getattr(hit, 'id', None)
            if hid in rel_ids:
                scores.append(1.0)
            else:
                scores.append(float(graded.get(hid, 0.0)))
        return scores

    def calculate_metrics(self, search_results: SearchResult, ground_truth: QueryGroundTruth) -> OptimizationMetrics:
        """计算完整的评估指标"""
        hits = getattr(search_results, 'hits', []) or []
        relevant_ids = ground_truth.relevant_memory_ids

        # 获取返回的记忆ID
        returned_ids = []
        for hit in hits[:10]:  # 评估前10个结果
            if hasattr(hit, 'memory_id'):
                returned_ids.append(hit.memory_id)
            elif hasattr(hit, 'id'):
                returned_ids.append(hit.id)

        # 计算不同K值的指标（对短列表友好：按 m = min(K, len(returned)) 计算）
        k_values = [1, 3, 5, 10]
        precision_at_k: Dict[int, float] = {}
        recall_at_k: Dict[int, float] = {}
        f1_at_k: Dict[int, float] = {}

        for k in k_values:
            m = min(k, len(returned_ids))
            if m > 0:
                retrieved_k = returned_ids[:m]
                relevant_retrieved = len(set(retrieved_k) & relevant_ids)
                # Precision@K：按返回条数 m 归一
                precision_at_k[k] = relevant_retrieved / float(m)
                # Recall@K：对 gold 总量归一
                recall_at_k[k] = (relevant_retrieved / float(len(relevant_ids))) if relevant_ids else 0.0
                # F1@K
                p, r = precision_at_k[k], recall_at_k[k]
                f1_at_k[k] = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
            else:
                precision_at_k[k] = 0.0
                recall_at_k[k] = 0.0
                f1_at_k[k] = 0.0

        # MRR (Mean Reciprocal Rank)
        mrr = 0.0
        for i, memory_id in enumerate(returned_ids):
            if memory_id in relevant_ids:
                mrr = 1.0 / (i + 1)
                break

        # NDCG@K
        ndcg_at_k = {}
        relevance_scores = self.calculate_relevance_scores(hits, ground_truth)

        for k in [5, 10]:
            m = min(k, len(relevance_scores))
            if m > 0:
                # DCG@m
                dcg = sum(relevance_scores[i] / np.log2(i + 2) for i in range(m))
                # IDCG@m（取前 m 个理想相关）
                ideal_relevance = sorted(relevance_scores, reverse=True)[:m]
                idcg = sum(ideal_relevance[i] / np.log2(i + 2) for i in range(m))
                ndcg_at_k[k] = (dcg / idcg) if idcg > 0 else 0.0
            else:
                ndcg_at_k[k] = 0.0

        # MAP (Mean Average Precision)
        map_score = 0.0
        relevant_count = 0
        for i, memory_id in enumerate(returned_ids):
            if memory_id in relevant_ids:
                relevant_count += 1
                map_score += relevant_count / (i + 1)
        map_score /= len(relevant_ids) if relevant_ids else 1

        return OptimizationMetrics(
            precision_at_k=precision_at_k,
            recall_at_k=recall_at_k,
            f1_at_k=f1_at_k,
            mrr=mrr,
            ndcg_at_k=ndcg_at_k,
            map_score=map_score
        )

    async def evaluate_parameters(self, params: Dict) -> OptimizationMetrics:
        """评估参数配置的性能"""
        try:
            # 设置重排权重
            rerank_params = {k: v for k, v in params.items()
                           if k in ['alpha_vector', 'beta_bm25', 'gamma_graph', 'delta_recency',
                                   'user_boost', 'domain_boost', 'session_boost']}
            if rerank_params:
                set_rerank_weights(rerank_params)

            # 设置图参数
            graph_params = {k: v for k, v in params.items()
                          if k in ['max_hops', 'neighbor_cap_per_seed', 'restrict_to_user', 'restrict_to_domain']}
            if graph_params:
                set_graph_params(**graph_params)

            # 设置作用域参数
            scoping_params = {k: v for k, v in params.items()
                           if k in ['default_scope', 'user_match_mode']}
            if scoping_params:
                set_scoping_params(**scoping_params)

            # ANN 阈值与 topk 控制（搜索时传入）
            ann_threshold = params.get('ann_threshold', None)
            topk = int(params.get('topk', 10))

            # 在所有查询上测试
            all_metrics = []
            dom, run = self.resolve_scope()
            fast_three = str(os.getenv("OPTIM_FAST_THREE", "1")).lower() in ("1", "true", "yes")
            for ground_truth in self.ground_truth_queries:
                try:
                    filters = None
                    if dom or run:
                        filters = SearchFilters(memory_domain=dom, run_id=run)
                    result = await self.memory_service.search(
                        ground_truth.query,
                        topk=topk,
                        filters=filters,
                        expand_graph=(not fast_three),
                        threshold=ann_threshold,
                        scope=params.get('default_scope', 'global')
                    )

                    metrics = self.calculate_metrics(result, ground_truth)
                    all_metrics.append(metrics)

                except Exception as e:
                    print(f"⚠️ 查询失败 '{ground_truth.query}': {e}")
                    continue

            if all_metrics:
                # 计算平均指标
                avg_precision = {k: np.mean([m.precision_at_k[k] for m in all_metrics]) for k in [1, 3, 5, 10]}
                avg_recall = {k: np.mean([m.recall_at_k[k] for m in all_metrics]) for k in [1, 3, 5, 10]}
                avg_f1 = {k: np.mean([m.f1_at_k[k] for m in all_metrics]) for k in [1, 3, 5, 10]}
                avg_mrr = np.mean([m.mrr for m in all_metrics])
                avg_ndcg = {k: np.mean([m.ndcg_at_k[k] for m in all_metrics]) for k in [5, 10]}
                avg_map = np.mean([m.map_score for m in all_metrics])

                return OptimizationMetrics(
                    precision_at_k=avg_precision,
                    recall_at_k=avg_recall,
                    f1_at_k=avg_f1,
                    mrr=avg_mrr,
                    ndcg_at_k=avg_ndcg,
                    map_score=avg_map
                )
            else:
                # 返回零指标
                return OptimizationMetrics(
                    precision_at_k={k: 0.0 for k in [1, 3, 5, 10]},
                    recall_at_k={k: 0.0 for k in [1, 3, 5, 10]},
                    f1_at_k={k: 0.0 for k in [1, 3, 5, 10]},
                    mrr=0.0,
                    ndcg_at_k={k: 0.0 for k in [5, 10]},
                    map_score=0.0
                )

        except Exception as e:
            print(f"❌ 参数评估失败: {e}")
            return None

    def get_comprehensive_param_space(self) -> Dict[str, List]:
        """获取全面的参数搜索空间"""
        return {
            # 【重排权重参数】（紧邻上轮最优周边，收敛更稳）
            'alpha_vector': [0.1, 1.00],
            'beta_bm25': [0.1, 1.00],
            'gamma_graph': [0.0, 0.05, 0.1, 0.15, 0.2],
            'delta_recency': [0.0, 0.9],
            'user_boost': [0.0, 0.9],
            'domain_boost': [0.0, 0.9],
            'session_boost': [0.0, 0.9],

            # 【图参数】（固定为轻量，避免引入干扰）
            'max_hops': [1, 2],
            'neighbor_cap_per_seed': [10, 20, 50],
            'restrict_to_user': [False],
            'restrict_to_domain': [False],

            # 【作用域参数】（固定为 session，与你上轮最优一致）
            'default_scope': ['session'],

            # 【ANN 阈值 + topk】（小网格）
            'ann_threshold': [0.25, 0.3, 0.35],
            'topk': [5],
        }

    async def optimize_parameters(self, max_iterations: int = 0) -> Tuple[Dict, OptimizationMetrics]:
        """执行参数优化（收敛版：全量网格搜索，稳定可复现）。"""
        print("🚀 开始全面的参数优化（收敛版）...")

        param_space = self.get_comprehensive_param_space()
        print(f"📋 参数维度: {len(param_space)}（使用全量网格，不依赖随机）")

        # 构造全量组合
        keys = list(param_space.keys())
        grids = list(itertools.product(*[param_space[k] for k in keys]))
        total = len(grids)
        print(f"🧮 组合总数: {total}")

        best_params: Dict[str, Any] = {}
        best_metrics = OptimizationMetrics(
            precision_at_k={}, recall_at_k={}, f1_at_k={}, mrr=0.0, ndcg_at_k={}, map_score=0.0
        )
        best_score = -1.0

        def _score(m: OptimizationMetrics) -> float:
            # 稳健目标：0.5*MAP + 0.3*P@5 + 0.2*R@5（避免 MAP 单点不稳）
            p5 = m.precision_at_k.get(5, 0.0) if m.precision_at_k else 0.0
            r5 = m.recall_at_k.get(5, 0.0) if m.recall_at_k else 0.0
            return 0.5 * float(m.map_score or 0.0) + 0.3 * float(p5) + 0.2 * float(r5)

        for idx, combo in enumerate(grids, 1):
            current_params = {k: v for k, v in zip(keys, combo)}
            metrics = await self.evaluate_parameters(current_params)
            if not metrics:
                continue
            s = _score(metrics)
            if s > best_score:
                best_score = s
                best_params = current_params.copy()
                best_metrics = metrics
                print(f"🏆 新最佳 | 进度 {idx}/{total} | SCORE={s:.4f} MAP={metrics.map_score:.4f} P@5={metrics.precision_at_k.get(5,0.0):.3f} R@5={metrics.recall_at_k.get(5,0.0):.3f} NDCG@5={metrics.ndcg_at_k.get(5,0.0):.3f}")

        return best_params, best_metrics

    def save_results(self, best_params: Dict, best_metrics: OptimizationMetrics):
        """保存优化结果"""
        results = {
            'timestamp': datetime.now().isoformat(),
            'method': 'comprehensive_bayesian_optimization',
            'best_parameters': best_params,
            'performance_metrics': {
                'map_score': best_metrics.map_score,
                'mrr': best_metrics.mrr,
                'precision_at_k': best_metrics.precision_at_k,
                'recall_at_k': best_metrics.recall_at_k,
                'f1_at_k': best_metrics.f1_at_k,
                'ndcg_at_k': best_metrics.ndcg_at_k
            },
            'test_queries_count': len(self.ground_truth_queries),
            'parameter_space_dimensions': len(self.get_comprehensive_param_space())
        }

        os.makedirs('.artifacts/optimization', exist_ok=True)
        with open('.artifacts/optimization/comprehensive_optimization_results.json', 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        print(f"\n💾 全面优化结果已保存: .artifacts/optimization/comprehensive_optimization_results.json")
        return results


async def main():
    """主函数"""
    try:
        print("🎯 启动全面的科学参数优化...")

        # 创建优化器
        optimizer = ComprehensiveOptimizer()

        # 确保集合（兼容“刚清空后马上优化”的场景）
        await optimizer.ensure_collections()

        # 设置基准真相（异步）
        await optimizer.setup_ground_truth()

        # 执行优化
        best_params, best_metrics = await optimizer.optimize_parameters(max_iterations=30)

        # 保存结果
        results = optimizer.save_results(best_params, best_metrics)

        # 显示最终结果
        print(f"\n" + "="*80)
        print(f"🏆 全面优化完成!")
        print(f"="*80)

        print(f"\n🎯 最佳参数配置:")
        if best_params:
            for param, value in best_params.items():
                print(f"  {param}: {value}")
        else:
            print("  （未找到优于初始的组合；请确认金标是否为空或搜索范围过宽）")

        print(f"\n📊 性能指标:")
        print(f"  MAP (平均精度均值): {best_metrics.map_score:.4f}")
        print(f"  MRR (平均倒数排名): {best_metrics.mrr:.4f}")
        print(f"  NDCG@5:  {best_metrics.ndcg_at_k.get(5, 0.0):.4f}")
        print(f"  NDCG@10: {best_metrics.ndcg_at_k.get(10, 0.0):.4f}")
        print(f"  Precision@5: {best_metrics.precision_at_k.get(5, 0.0):.4f}")
        print(f"  Recall@5: {best_metrics.recall_at_k.get(5, 0.0):.4f}")
        print(f"  F1@5: {best_metrics.f1_at_k.get(5, 0.0):.4f}")

        print(f"\n🎉 科学优化完成!")

    except Exception as e:
        print(f"❌ 优化过程出错: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
