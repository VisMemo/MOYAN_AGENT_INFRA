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
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# 支持的 LLM 后端
SUPPORTED_BACKENDS = ["openai", "openrouter", "anthropic", "gemini", "dashscope"]


@dataclass
class JudgeScore:
    """LLM 裁判的评分结果。"""
    j_factuality: float      # 0-10
    j_completeness: float    # 0-10
    j_temporality: float     # 0-10
    j_reasoning: float       # 0-10
    j_overall: float         # 加权平均
    explanation: str         # 裁判的解释

    def to_dict(self) -> Dict[str, Any]:
        return {
            "j_factuality": self.j_factuality,
            "j_completeness": self.j_completeness,
            "j_temporality": self.j_temporality,
            "j_reasoning": self.j_reasoning,
            "j_overall": self.j_overall,
            "explanation": self.explanation,
        }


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

**重要规则**：
- 如果系统回答"信息不足"、"无法回答"、"没有相关信息"等，且问题有明确的标准答案，则所有维度评 0 分。
- 只有当系统真正尝试回答问题（基于检索到的证据）时，才根据以下标准评分。

请根据以下四个维度对系统输出进行 0-10 分的评分：

1. **J-Factuality（事实性）**：答案是否忠实于提供的证据/Context，是否存在幻觉或编造。
   - 10分：完全基于证据，无任何幻觉
   - 5分：大部分正确，但有少量推测
   - 0分：严重幻觉或编造事实
   - **0分**：系统回答"信息不足"但标准答案存在

2. **J-Completeness（完整性）**：答案是否完整覆盖了问题的所有约束条件（时间、地点、人物等）。
   - 10分：完整覆盖所有约束
   - 5分：覆盖了主要约束，遗漏次要部分
   - 0分：遗漏关键约束
   - **0分**：系统回答"信息不足"但标准答案存在

3. **J-Temporality（时序性）**：答案是否正确处理了时间关系（之前/之后、先/后、过去/现在）。
   - 10分：时序完全正确
   - 5分：大部分时序正确，有小错误
   - 0分：时序严重混乱
   - N/A：问题不涉及时序（给 10 分）
   - **0分**：系统回答"信息不足"但标准答案存在

4. **J-Reasoning（推理深度）**：对于需要推理的问题，是否展示了正确的推导过程。
   - 10分：推理链完整且正确
   - 5分：推理大致正确但有跳跃
   - 0分：推理错误或无推理
   - N/A：问题不需要推理（给 10 分）
   - **0分**：系统回答"信息不足"但标准答案存在

请以 JSON 格式输出评分结果。"""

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
  "j_factuality": <0-10>,
  "j_completeness": <0-10>,
  "j_temporality": <0-10>,
  "j_reasoning": <0-10>,
  "explanation": "<简要解释你的评分理由>"
}}
```"""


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
        )
    except (json.JSONDecodeError, ValueError, KeyError) as e:
        return JudgeScore(
            j_factuality=5.0,
            j_completeness=5.0,
            j_temporality=5.0,
            j_reasoning=5.0,
            j_overall=5.0,
            explanation=f"Parse error: {e}",
        )


class LLMJudge:
    """LLM 裁判评估器。"""
    
    def __init__(self, config: Optional[JudgeConfig] = None):
        self.config = config or JudgeConfig()
        self._validate_config()
    
    def _validate_config(self) -> None:
        if self.config.backend not in SUPPORTED_BACKENDS:
            raise ValueError(f"Unsupported backend: {self.config.backend}")
        if not self.config.get_api_key():
            raise ValueError(f"API key not found for backend: {self.config.backend}")
    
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
