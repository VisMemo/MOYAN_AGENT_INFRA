"""
LLM-as-a-Judge 评估模块：使用大模型作为裁判对记忆系统输出进行多维度打分。

基于 MOYAN_测评标准与方案.md 定义的 J-Score 体系：
- J-Factuality（事实性）：答案是否忠实于检索到的 Context，无幻觉
- J-Completeness（完整性）：是否覆盖了用户问题的所有约束条件
- J-Temporality（时序性）：是否正确处理了时间关系
- J-Reasoning（推理深度）：对于 L3-L5 问题，是否展示了正确的推导过程
"""

from __future__ import annotations

import json
import os
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# 支持的 LLM 后端
SUPPORTED_BACKENDS = ["openai", "openrouter", "anthropic", "gemini", "dashscope"]


@dataclass
class JudgeScore:
    """LLM 裁判的评分结果（多维 J-Score + 二元标签）。"""

    j_factuality: float      # 0-10
    j_completeness: float    # 0-10
    j_temporality: float     # 0-10
    j_reasoning: float       # 0-10
    j_overall: float         # 加权平均
    explanation: str         # 裁判的解释
    binary_label: Optional[str] = None  # "CORRECT" / "WRONG" / None
    binary_correct: Optional[float] = None  # 1.0 / 0.0 / None

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "j_factuality": self.j_factuality,
            "j_completeness": self.j_completeness,
            "j_temporality": self.j_temporality,
            "j_reasoning": self.j_reasoning,
            "j_overall": self.j_overall,
            "explanation": self.explanation,
        }
        if self.binary_label is not None:
            data["binary_label"] = self.binary_label
        if self.binary_correct is not None:
            data["binary_correct"] = self.binary_correct
        return data


@dataclass
class JudgeConfig:
    """LLM 裁判配置。"""
    backend: str = "openai"          # openai, openrouter, anthropic, gemini, dashscope
    model: str = "gpt-4o"            # 模型名称
    api_key: Optional[str] = None    # API Key（可从环境变量读取）
    base_url: Optional[str] = None   # 自定义 base URL
    temperature: float = 0.0         # 使用 0 以确保稳定性
    max_tokens: int = 1024
    
    def get_api_key(self) -> str:
        if self.api_key:
            return self.api_key
        env_keys = {
            "openai": "OPENAI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "dashscope": "DASHSCOPE_API_KEY",
        }
        env_key = env_keys.get(self.backend, "OPENAI_API_KEY")
        return os.environ.get(env_key, "")


# ============================================================
# 评分 Prompt 模板
# ============================================================

JUDGE_SYSTEM_PROMPT = """你是一个专业的 AI 记忆系统评估专家。你的任务是评估记忆检索与问答系统的输出质量。

**全局硬规则**：
- 如果系统回答“信息不足”“无法回答”“没有相关信息”等，且问题有明确的标准答案，则所有维度一律评 0 分。
- 只有当系统真正尝试基于证据回答问题时，才根据以下标准打分。

**统一打分刻度（离散分档，所有维度通用）**：
- 10 分：完全满足该维度要求；没有实质性问题。
- 8 分：基本满足；只有极少、轻微的细节问题，不影响核心结论。
- 6 分：大部分满足；存在明显但次要的问题（如小范围遗漏 / 轻微表达不清）。
- 4 分：部分满足；只有一部分内容是对的，缺失或错误较多。
- 2 分：极少满足；仅有少量零散的相关信息，大体上是错的或跑题。
- 0 分：完全不满足；答非所问、严重幻觉，或在有标准答案时回答“信息不足”。

请根据以下四个维度分别打分（只能使用上述 0 / 2 / 4 / 6 / 8 / 10 六个档位）：

1. **J-Factuality（事实性）**：答案是否忠实于提供的证据/Context，是否存在幻觉或编造。
   - 10：所有关键事实均与证据一致且无额外编造。
   - 8：核心事实正确，只有非常轻微的表述或细节偏差。
   - 6：主要事实正确，但有若干细节错误或模糊推断。
   - 4：只有部分事实与证据一致，其余明显错误或臆测。
   - 2：大部分内容与证据不符，仅有极少数片段相关。
   - 0：几乎全部为幻觉 / 编造，或在有证据时声称“信息不足”。

2. **J-Completeness（完整性）**：答案是否完整覆盖了问题的所有约束条件（时间、地点、人物、数量等）。
   - 10：覆盖问题中的所有约束和子问题，无明显遗漏。
   - 8：覆盖了绝大部分约束，仅遗漏非常次要的点。
   - 6：覆盖了主要约束，但遗漏了一个或多个次重要点。
   - 4：只回答了问题的一部分，遗漏多个关键约束。
   - 2：只涉及问题的边缘内容，与核心约束基本不匹配。
   - 0：几乎完全没有回答到问题本身，或直接“信息不足”。

3. **J-Temporality（时序性）**：答案是否正确处理了时间关系（之前/之后、先/后、过去/现在、具体日期）。
   - 如问题不涉及时序，请直接给该维度 10 分（视为“无时序问题”）。
   - 10：所有时间点和先后关系均正确，无歧义。
   - 8：整体时序正确，仅有轻微、局部表述问题，不影响总体判断。
   - 6：主要时序关系正确，但有一处或少量时间点/顺序错误。
   - 4：多处时间点或先后顺序错误，时序理解不可靠。
   - 2：时序几乎完全混乱，仅能看出非常粗糙的时间方向。
   - 0：时序理解完全错误，或在有标准答案时以“时间不清楚”为由拒绝作答。

4. **J-Reasoning（推理深度）**：对于需要推理的问题，是否展示了正确且清晰的推导过程。
   - 如问题不需要推理（只需直接查事实），可以给 10 分。
   - 10：推理链条完整、条理清晰，每一步都与证据对应且逻辑严谨。
   - 8：推理基本正确，只有轻微跳步或略微省略中间过程。
   - 6：大致推理路径正确，但有明显跳跃或部分环节解释不足。
   - 4：推理中对证据的使用较弱，结论勉强相关或缺少关键环节。
   - 2：推理过程基本错误，仅在个别点上碰巧对了一点。
   - 0：没有任何合理推理，或直接给出与证据无关的结论。

请严格按照上述档位打分，并以 JSON 格式输出评分结果。"""

JUDGE_USER_TEMPLATE = """请评估以下记忆系统的输出：

## 用户问题
{query}

## 任务类型
{task}

## 检索到的证据/Context
{evidence}

## 系统生成的答案
{answer}

## 标准答案（如有）
{ground_truth}

---

请输出 JSON 格式的评分：
```json
{{
  "j_factuality": <0|2|4|6|8|10>,
  "j_completeness": <0|2|4|6|8|10>,
  "j_temporality": <0|2|4|6|8|10>,
  "j_reasoning": <0|2|4|6|8|10>,
  "explanation": "<简要解释你的评分理由>"
}}
```"""


# ============================================================
# 二元 CORRECT/WRONG 判定（LoCoMo Backboard 风格）
# ============================================================

BINARY_JUDGE_SYSTEM_PROMPT = """Your task is to label an answer to a question as 'CORRECT' or 'WRONG'. You will be given the following data:
    (1) a question (posed by one user to another user), 
    (2) a 'gold' (ground truth) answer, 
    (3) a generated answer
which you will score as CORRECT/WRONG.

The point of the question is to ask about something one user should know about the other user based on their prior conversations.
The gold answer will usually be a concise and short answer that includes the referenced topic, for example:
Question: Do you remember what I got the last time I went to Hawaii?
Gold answer: A shell necklace
The generated answer might be much longer, but you should be generous with your grading - as long as it touches on the same topic as the gold answer, it should be counted as CORRECT. 

For time related questions, the gold answer will be a specific date, month, year, etc. The generated answer might be much longer or use relative time references (like "last Tuesday" or "next month"), but you should be generous with your grading - as long as it refers to the same date or time period as the gold answer, it should be counted as CORRECT. Even if the format differs (e.g., "May 7th" vs "7 May"), consider it CORRECT if it's the same date.

First, provide a short (one sentence) explanation of your reasoning, then finish with CORRECT or WRONG. 
Do NOT include both CORRECT and WRONG in your response, or it will break the evaluation script.

Return your response in JSON format with two keys: "reasoning" for your explanation and "label" for CORRECT or WRONG."""

BINARY_JUDGE_USER_TEMPLATE = """Now it's time for the real question:
Question: {question}
Gold answer: {expected_answer}
Generated answer: {ai_response}"""


@dataclass
class BinaryJudgeResult:
    """二元判定结果：CORRECT / WRONG。"""

    reasoning: str
    label: str  # "CORRECT" or "WRONG"

    @property
    def score(self) -> float:
        """将标签映射为 1/0，便于统计准确率。"""
        return 1.0 if self.label.upper() == "CORRECT" else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {"reasoning": self.reasoning, "label": self.label}


def _call_openai(config: JudgeConfig, system: str, user: str) -> str:
    """调用 OpenAI/OpenRouter 兼容 API。"""
    try:
        import openai
    except ImportError:
        raise ImportError("Please install openai: pip install openai")
    
    base_url = config.base_url
    if config.backend == "openrouter" and not base_url:
        base_url = "https://openrouter.ai/api/v1"
    
    client = openai.OpenAI(
        api_key=config.get_api_key(),
        base_url=base_url,
    )
    
    response = client.chat.completions.create(
        model=config.model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        # 强制 JSON 输出，避免解析失败（OpenAI / OpenRouter 均支持）
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content or ""


def _call_anthropic(config: JudgeConfig, system: str, user: str) -> str:
    """调用 Anthropic API。"""
    try:
        import anthropic
    except ImportError:
        raise ImportError("Please install anthropic: pip install anthropic")
    
    client = anthropic.Anthropic(api_key=config.get_api_key())
    
    response = client.messages.create(
        model=config.model,
        max_tokens=config.max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text if response.content else ""


def _call_gemini(config: JudgeConfig, system: str, user: str) -> str:
    """调用 Google Gemini API。"""
    try:
        import google.generativeai as genai
    except ImportError:
        raise ImportError("Please install google-generativeai: pip install google-generativeai")

    genai.configure(api_key=config.get_api_key())
    model = genai.GenerativeModel(config.model)
    
    # Gemini 不直接支持 system prompt (在某些版本)，但我们可以将其拼接到开头
    # 或者使用 system_instruction (如果库版本支持)
    # 这里简单拼接
    full_prompt = f"{system}\n\n{user}"
    
    response = model.generate_content(
        full_prompt,
        generation_config=genai.types.GenerationConfig(
            temperature=config.temperature,
            max_output_tokens=config.max_tokens,
            response_mime_type="application/json" # 强制 JSON 输出
        )
    )
    return response.text


def _call_dashscope(config: JudgeConfig, system: str, user: str) -> str:
    """调用 DashScope (通义千问) API。使用 OpenAI 兼容接口。"""
    import requests
    
    url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.get_api_key()}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
    }
    resp = requests.post(
        url,
        headers=headers,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _parse_judge_response(response: str) -> JudgeScore:
    """解析 LLM 裁判的 JSON 响应。"""
    # 提取 JSON 块
    json_start = response.find("{")
    json_end = response.rfind("}") + 1
    if json_start == -1 or json_end == 0:
        # 无法解析，返回默认分数
        return JudgeScore(
            j_factuality=5.0,
            j_completeness=5.0,
            j_temporality=5.0,
            j_reasoning=5.0,
            j_overall=5.0,
            explanation="Failed to parse judge response",
        )
    
    try:
        data = json.loads(response[json_start:json_end])
        j_factuality = float(data.get("j_factuality", 5.0))
        j_completeness = float(data.get("j_completeness", 5.0))
        j_temporality = float(data.get("j_temporality", 5.0))
        j_reasoning = float(data.get("j_reasoning", 5.0))
        
        # 加权平均（可调整权重）
        j_overall = (j_factuality * 0.3 + j_completeness * 0.25 + 
                     j_temporality * 0.25 + j_reasoning * 0.2)
        
        return JudgeScore(
            j_factuality=j_factuality,
            j_completeness=j_completeness,
            j_temporality=j_temporality,
            j_reasoning=j_reasoning,
            j_overall=round(j_overall, 2),
            explanation=data.get("explanation", ""),
            binary_label=None,
            binary_correct=None,
        )
    except (json.JSONDecodeError, ValueError, KeyError) as e:
        return JudgeScore(
            j_factuality=5.0,
            j_completeness=5.0,
            j_temporality=5.0,
            j_reasoning=5.0,
            j_overall=5.0,
            explanation=f"Parse error: {e}",
            binary_label=None,
            binary_correct=None,
        )


def _parse_binary_judge_response(response: str) -> BinaryJudgeResult:
    """解析二元 CORRECT/WRONG 裁判响应。"""
    json_start = response.find("{")
    json_end = response.rfind("}") + 1
    if json_start == -1 or json_end == 0:
        return BinaryJudgeResult(
            reasoning="Failed to parse judge response; defaulting to WRONG.",
            label="WRONG",
        )

    try:
        data = json.loads(response[json_start:json_end])
        reasoning = str(data.get("reasoning") or "").strip()
        label = str(data.get("label") or "").strip().upper()
        if label not in ("CORRECT", "WRONG"):
            label = "WRONG"
        return BinaryJudgeResult(reasoning=reasoning or "No reasoning provided.", label=label)
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        return BinaryJudgeResult(
            reasoning=f"Parse error: {e}; defaulting to WRONG.",
            label="WRONG",
        )


class LLMJudge:
    """LLM 裁判评估器。"""
    
    def __init__(self, config: Optional[JudgeConfig] = None):
        self.config = config or JudgeConfig()
        self._validate_config()
    
    def _validate_config(self) -> None:
        if self.config.backend not in SUPPORTED_BACKENDS:
            raise ValueError(f"Unsupported backend: {self.config.backend}")
        # Key validation relaxed for SaaS/External env scenarios. 
        # We assume the environment is properly configured even if we can't see the key here.
        if not self.config.get_api_key():
            logging.getLogger(__name__).warning(
                "Judge backend '%s' API key not found in env; judge may fail at runtime.",
                str(self.config.backend),
            )
    
    def evaluate(
        self,
        query: str,
        answer: str,
        evidence: List[str],
        task: str = "L1",
        ground_truth: Optional[str] = None,
    ) -> JudgeScore:
        """评估单个问答对。"""
        evidence_text = "\n".join([f"- {e}" for e in evidence]) if evidence else "(无检索证据)"
        ground_truth_text = ground_truth if ground_truth else "(未提供)"
        
        user_prompt = JUDGE_USER_TEMPLATE.format(
            query=query,
            task=task,
            evidence=evidence_text,
            answer=answer,
            ground_truth=ground_truth_text,
        )
        
        if self.config.backend in ("openai", "openrouter"):
            response = _call_openai(self.config, JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "anthropic":
            response = _call_anthropic(self.config, JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "gemini":
            response = _call_gemini(self.config, JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "dashscope":
            response = _call_dashscope(self.config, JUDGE_SYSTEM_PROMPT, user_prompt)
        else:
            raise ValueError(f"Unsupported backend: {self.config.backend}")
        
        score = _parse_judge_response(response)

        # 收紧空答/无证据场景的得分上限，避免“信息不足”给满分
        answer_lower = (answer or "").lower()
        no_evidence = not evidence
        insufficient_answer = any(
            phrase in answer_lower
            for phrase in [
                "cannot determine",
                "cannot decide",
                "no relevant",
                "insufficient",
                "无法确定",
                "无法判断",
                "信息不足",
            ]
        ) or not answer_lower.strip()

        if no_evidence or insufficient_answer:
            # 限制单项与总体不超过 6 分
            score.j_factuality = min(score.j_factuality, 6.0)
            score.j_completeness = min(score.j_completeness, 6.0)
            score.j_temporality = min(score.j_temporality, 6.0)
            score.j_reasoning = min(score.j_reasoning, 6.0)
            score.j_overall = min(
                6.0,
                round(
                    (
                        score.j_factuality * 0.3
                        + score.j_completeness * 0.25
                        + score.j_temporality * 0.25
                        + score.j_reasoning * 0.2
                    ),
                    2,
                ),
        )

        return score
    
    def evaluate_batch(
        self,
        items: List[Dict[str, Any]],
    ) -> List[JudgeScore]:
        """批量评估。
        
        items: List of dicts with keys: query, answer, evidence, task, ground_truth
        """
        results = []
        for item in items:
            score = self.evaluate(
                query=item.get("query", ""),
                answer=item.get("answer", ""),
                evidence=item.get("evidence", []),
                task=item.get("task", "L1"),
                ground_truth=item.get("ground_truth"),
            )
            results.append(score)
        return results

    # ------------------------------------------------------------
    # 二元 CORRECT/WRONG 评估接口（LoCoMo Backboard 风格）
    # ------------------------------------------------------------

    def evaluate_binary(
        self,
        question: str,
        generated_answer: str,
        gold_answer: str,
    ) -> BinaryJudgeResult:
        """按 LoCoMo Backboard 口径，输出 CORRECT/WRONG 判定（独立二元 Judge 调用）。

        - 不依赖检索 evidence，只看问题 / 标准答案 / 生成答案三者关系。
        - 仍然使用当前 JudgeConfig 中配置的同一模型与后端。
        """
        user_prompt = BINARY_JUDGE_USER_TEMPLATE.format(
            question=question,
            expected_answer=gold_answer or "",
            ai_response=generated_answer or "",
        )

        if self.config.backend in ("openai", "openrouter"):
            response = _call_openai(self.config, BINARY_JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "anthropic":
            response = _call_anthropic(self.config, BINARY_JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "gemini":
            response = _call_gemini(self.config, BINARY_JUDGE_SYSTEM_PROMPT, user_prompt)
        elif self.config.backend == "dashscope":
            response = _call_dashscope(self.config, BINARY_JUDGE_SYSTEM_PROMPT, user_prompt)
        else:
            raise ValueError(f"Unsupported backend: {self.config.backend}")

        return _parse_binary_judge_response(response)


def create_judge_from_env() -> Optional[LLMJudge]:
    """从环境变量创建 LLM 裁判。
    
    优先级：OPENROUTER_API_KEY > OPENAI_API_KEY > ANTHROPIC_API_KEY
    """
    if os.environ.get("OPENROUTER_API_KEY"):
        config = JudgeConfig(
            backend="openrouter",
            model=os.environ.get("JUDGE_MODEL", "openai/gpt-4o"),
        )
        return LLMJudge(config)
    
    if os.environ.get("OPENAI_API_KEY"):
        config = JudgeConfig(
            backend="openai",
            model=os.environ.get("JUDGE_MODEL", "gpt-4o"),
        )
        return LLMJudge(config)
    
    if os.environ.get("ANTHROPIC_API_KEY"):
        config = JudgeConfig(
            backend="anthropic",
            model=os.environ.get("JUDGE_MODEL", "claude-3-5-sonnet-20241022"),
        )
        return LLMJudge(config)
    
    return None
