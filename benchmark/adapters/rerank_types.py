"""
Rerank 模块的统一数据契约。

遵循原则：
- 不要直接塞原始 dict，统一化 DTO
- 类型标注清晰，方便测试和 property-based 测试
- 把 (Fact)/(Event)/(Reference) 标注规则写进类型注释
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class EvidenceType(Enum):
    """Evidence 类型枚举。
    
    - FACT: 从 Fact 搜索返回的摘要记忆（source="fact_search"）
    - EVENT: 从 Event 搜索返回的原始对话（source="event_search"）  
    - REFERENCE: 通过 Fact 的 turn_id 回溯的关联事件（source="reference_trace"）
    """
    FACT = "fact"
    EVENT = "event"
    REFERENCE = "reference"
    UNKNOWN = "unknown"
    
    @classmethod
    def from_source(cls, source: str) -> "EvidenceType":
        """从 source 字段转换为 EvidenceType。"""
        mapping = {
            "fact_search": cls.FACT,
            "event_search": cls.EVENT,
            "reference_trace": cls.REFERENCE,
        }
        return mapping.get(source, cls.UNKNOWN)


@dataclass
class RetrievalCandidate:
    """检索候选项的统一数据结构。
    
    Attributes:
        query_text: 原始查询文本
        evidence_text: 证据文本内容
        evidence_type: 证据类型（Fact/Event/Reference）
        event_id: 事件 ID（用于 evidence 命中统计）
        fact_id: Fact ID（如果是 Fact 类型）
        turn_id: 原始对话 turn ID
        base_score: 原始检索得分（embedding/BM25/图距离）
        timestamp: 时间戳
        importance: 重要性等级（low/medium/high）
        metadata: 其他元数据
    """
    query_text: str
    evidence_text: str
    evidence_type: EvidenceType
    event_id: str
    base_score: float
    fact_id: Optional[str] = None
    turn_id: Optional[str] = None
    timestamp: Optional[str] = None
    importance: str = "medium"
    metadata: dict = field(default_factory=dict)
    
    def to_display_text(self) -> str:
        """生成带类型标注的显示文本。"""
        type_label = {
            EvidenceType.FACT: "(Fact)",
            EvidenceType.EVENT: "(Event)",
            EvidenceType.REFERENCE: "(Reference)",
            EvidenceType.UNKNOWN: "(Unknown)",
        }
        return f"{type_label[self.evidence_type]} {self.evidence_text}"


@dataclass  
class RerankResult:
    """重排结果的统一数据结构。
    
    继承 RetrievalCandidate 的所有信息，增加重排相关字段。
    
    Attributes:
        candidate: 原始检索候选
        rerank_score: 重排模型给出的相关性分数（0-1）
        final_score: 最终融合分数
        rank: 重排后的排名（1-based）
    """
    candidate: RetrievalCandidate
    rerank_score: float
    final_score: float
    rank: int
    
    @property
    def event_id(self) -> str:
        return self.candidate.event_id
    
    @property
    def evidence_text(self) -> str:
        return self.candidate.evidence_text


@dataclass
class RerankConfig:
    """Rerank 配置。
    
    Attributes:
        enabled: 是否启用 rerank
        model: rerank 模型类型（"llm" | "cross_encoder" | "noop"）
        top_n: 对 top N 个候选做 rerank
        weight_base: base_score 权重
        weight_rerank: rerank_score 权重
        weight_type: 类型偏置权重
        type_bias: 各类型的偏置分数
    """
    enabled: bool = False
    model: str = "noop"  # "llm" | "cross_encoder" | "noop"
    top_n: int = 20
    weight_base: float = 0.4
    weight_rerank: float = 0.5
    weight_type: float = 0.1
    type_bias: dict = field(default_factory=lambda: {
        "fact": 0.15,
        "reference": 0.10,
        "event": 0.0,
        "unknown": 0.0,
    })
    
    @classmethod
    def default(cls) -> "RerankConfig":
        """默认配置：不启用 rerank，保持 v7 行为。"""
        return cls(enabled=False, model="noop")
    
    @classmethod
    def llm_rerank(cls, top_n: int = 20) -> "RerankConfig":
        """启用 LLM rerank 的配置。"""
        return cls(enabled=True, model="llm", top_n=top_n)
