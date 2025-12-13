"""
Rerank Service 抽象层。

遵循原则：
- 定义清晰的 Protocol 接口
- NoopRerankService 作为默认行为和回退
- LLMRerankService 负责调用 LLM 做重排
- 统一的分数融合逻辑，消除 if/else 分支
"""
from abc import ABC, abstractmethod
from typing import List, Protocol
import json
import logging

from .rerank_types import (
    RetrievalCandidate,
    RerankResult,
    RerankConfig,
    EvidenceType,
)

logger = logging.getLogger(__name__)


class RerankService(Protocol):
    """Rerank 服务接口。"""
    
    def rerank(
        self,
        query: str,
        candidates: List[RetrievalCandidate],
    ) -> List[RerankResult]:
        """对候选进行重排。
        
        Args:
            query: 查询文本
            candidates: 检索候选列表
            
        Returns:
            重排后的结果列表，按 final_score 降序排列
        """
        ...


def _normalize_score(score: float, min_val: float = 0.0, max_val: float = 1.0) -> float:
    """归一化分数到 [0, 1] 范围。"""
    if max_val <= min_val:
        return 0.5
    return max(0.0, min(1.0, (score - min_val) / (max_val - min_val)))


def _compute_final_score(
    base_score: float,
    rerank_score: float,
    evidence_type: EvidenceType,
    config: RerankConfig,
) -> float:
    """统一的分数融合逻辑。
    
    final_score = w_base * base_score_norm
                + w_rerank * rerank_score_norm
                + w_type * type_bias[evidence_type]
    
    这样"类型权重调整"、"是否使用 rerank score"、"仅使用 base_score 回退"
    全在一个统一函数里实现，不需要到处写 if/else。
    """
    type_bias = config.type_bias.get(evidence_type.value, 0.0)
    
    return (
        config.weight_base * base_score
        + config.weight_rerank * rerank_score
        + config.weight_type * type_bias
    )


class NoopRerankService:
    """无操作的 Rerank 服务。
    
    直接按 base_score 排序返回，用作默认行为和回退。
    """
    
    def __init__(self, config: RerankConfig = None):
        self.config = config or RerankConfig.default()
    
    def rerank(
        self,
        query: str,
        candidates: List[RetrievalCandidate],
    ) -> List[RerankResult]:
        """直接按 base_score 排序，rerank_score = base_score。"""
        if not candidates:
            return []
        base_scores = [c.base_score for c in candidates]
        min_base = min(base_scores)
        max_base = max(base_scores)
        results = []
        for candidate in candidates:
            norm_base = _normalize_score(candidate.base_score, min_base, max_base)
            final_score = _compute_final_score(
                base_score=norm_base,
                rerank_score=norm_base,  # noop: rerank_score = base_score_norm
                evidence_type=candidate.evidence_type,
                config=self.config,
            )
            results.append(RerankResult(
                candidate=candidate,
                rerank_score=norm_base,
                final_score=final_score,
                rank=0,  # 稍后填充
            ))
        
        # 按 final_score 降序排列
        results.sort(key=lambda x: x.final_score, reverse=True)
        
        # 填充 rank
        for i, r in enumerate(results):
            r.rank = i + 1
        
        return results


class LLMRerankService:
    """基于 LLM 的 Rerank 服务。
    
    使用 LLM 对 (query, evidence) 打分，重新排序候选。
    """
    
    RERANK_PROMPT = """You are a relevance scorer. Given a question and evidence passages, 
score each passage's relevance to answering the question.

Question: {query}

Evidence passages:
{passages}

For each passage, output a relevance score from 0.0 to 1.0:
- 1.0 = directly answers the question
- 0.7-0.9 = highly relevant, contains key information
- 0.4-0.6 = somewhat relevant, related context
- 0.1-0.3 = marginally relevant
- 0.0 = not relevant at all

Output ONLY a JSON object with passage indices as keys and scores as values.
Example: {{"1": 0.9, "2": 0.3, "3": 0.7}}"""

    def __init__(self, llm_client, config: RerankConfig = None):
        """
        Args:
            llm_client: LLM 客户端，需要实现 generate(system_prompt, user_prompt) 方法
            config: Rerank 配置
        """
        self.llm = llm_client
        self.config = config or RerankConfig.llm_rerank()
    
    def rerank(
        self,
        query: str,
        candidates: List[RetrievalCandidate],
    ) -> List[RerankResult]:
        """使用 LLM 对候选重排。"""
        if not candidates:
            return []

        base_scores_all = [c.base_score for c in candidates]
        min_base = min(base_scores_all)
        max_base = max(base_scores_all)
        
        # 只对 top_n 个候选做 rerank
        to_rerank = candidates[:self.config.top_n]
        rest = candidates[self.config.top_n:]
        
        # 构建 passages 文本
        passages_text = "\n".join([
            f"[{i+1}] {c.to_display_text()[:300]}"
            for i, c in enumerate(to_rerank)
        ])
        
        # 调用 LLM 获取分数
        prompt = self.RERANK_PROMPT.format(query=query, passages=passages_text)
        llm_failed = False
        try:
            raw = self.llm.generate("", prompt)
            scores = self._parse_scores(raw, len(to_rerank))
            if not scores:
                # LLM 返回不可解析内容时视为失败，回退到 base_score 行为
                llm_failed = True
                scores = {i: c.base_score for i, c in enumerate(to_rerank)}
        except Exception as e:
            logger.warning(f"LLM rerank failed: {e}, falling back to base scores")
            llm_failed = True
            scores = {i: c.base_score for i, c in enumerate(to_rerank)}
        
        # 计算 final_score
        results = []
        for i, candidate in enumerate(to_rerank):
            rerank_score = scores.get(i, candidate.base_score)
            norm_base = _normalize_score(candidate.base_score, min_base, max_base)
            if llm_failed:
                norm_rerank = norm_base
            else:
                norm_rerank = _normalize_score(float(rerank_score), 0.0, 1.0)
            final_score = _compute_final_score(
                base_score=norm_base,
                rerank_score=norm_rerank,
                evidence_type=candidate.evidence_type,
                config=self.config,
            )
            results.append(RerankResult(
                candidate=candidate,
                rerank_score=norm_rerank,
                final_score=final_score,
                rank=0,
            ))
        
        # 对未 rerank 的候选，直接用 base_score
        for candidate in rest:
            norm_base = _normalize_score(candidate.base_score, min_base, max_base)
            final_score = _compute_final_score(
                base_score=norm_base,
                rerank_score=0.0,  # 未 rerank，给低分
                evidence_type=candidate.evidence_type,
                config=self.config,
            )
            results.append(RerankResult(
                candidate=candidate,
                rerank_score=0.0,
                final_score=final_score,
                rank=0,
            ))
        
        # 按 final_score 降序排列
        results.sort(key=lambda x: x.final_score, reverse=True)
        
        # 填充 rank
        for i, r in enumerate(results):
            r.rank = i + 1
        
        return results
    
    def _parse_scores(self, raw: str, n: int) -> dict:
        """解析 LLM 输出的分数。"""
        # 尝试提取 JSON
        try:
            start = raw.find("{")
            end = raw.rfind("}") + 1
            if start >= 0 and end > start:
                data = json.loads(raw[start:end])
                # 转换 key 为 int（0-indexed）
                return {int(k) - 1: float(v) for k, v in data.items()}
        except (json.JSONDecodeError, ValueError):
            pass
        
        # 解析失败，返回空
        logger.warning(f"Failed to parse rerank scores: {raw[:100]}")
        return {}


def create_rerank_service(config: RerankConfig, llm_client=None) -> RerankService:
    """工厂函数：根据配置创建对应的 RerankService。
    
    Args:
        config: Rerank 配置
        llm_client: LLM 客户端（仅 model="llm" 时需要）
        
    Returns:
        RerankService 实例
    """
    if not config.enabled or config.model == "noop":
        return NoopRerankService(config)
    
    if config.model == "llm":
        if llm_client is None:
            logger.warning("LLM rerank requested but no client provided, falling back to noop")
            return NoopRerankService(config)
        return LLMRerankService(llm_client, config)
    
    # 未知模型类型，回退到 noop
    logger.warning(f"Unknown rerank model: {config.model}, falling back to noop")
    return NoopRerankService(config)
