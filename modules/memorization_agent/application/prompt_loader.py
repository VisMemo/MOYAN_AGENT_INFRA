#!/usr/bin/env python3
"""
提示词模板加载器。

职责：
- 从prompts/目录加载提示词模板文件
- 支持动态语言和自定义
- 提供fallback机制
"""

from __future__ import annotations

import os
from typing import Dict, Optional


DEFAULT_PROMPTS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", "prompts")
)


class PromptLoader:
    """提示词模板加载器。"""

    def __init__(self, prompts_dir: Optional[str] = None):
        """初始化提示词加载器。

        Args:
            prompts_dir: 自定义提示词目录，如果为None则使用默认目录
        """
        self._prompts_dir = prompts_dir or DEFAULT_PROMPTS_DIR

    def load_prompt(self, profile: str) -> str:
        """加载指定profile的提示词。

        Args:
            profile: 提示词profile名称（如'rich_context', 'equivalence_focus', 'strict_json'）

        Returns:
            提示词文本，如果加载失败则返回空字符串
        """
        prompt_file = os.path.join(self._prompts_dir, f"{profile}.txt")
        try:
            if os.path.exists(prompt_file):
                with open(prompt_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        return content
        except Exception:
            pass

        # Fallback到内置提示词
        return self._get_fallback_prompt(profile)

    def _get_fallback_prompt(self, profile: str) -> str:
        """获取内置的fallback提示词（保持向后兼容）。"""
        if profile == "equivalence_focus":
            return (
                "Profile: equivalence_focus. You are a video understanding assistant. Focus on high-precision equivalence mapping.\n"
                "Produce strict JSON with keys: episodic, semantic, equivalence. Keep episodic/semantic concise; prioritize precision for equivalence.\n"
                "- equivalence (<= 16): pairs linking 'face_<id>' or 'voice_<id>' to a character; skip if unsure.\n"
                "Use allowed_tags (if any) only; do not invent. Output MUST be a single JSON object."
            )
        elif profile == "rich_context":
            return (
                "Profile: rich_context. 你是专业的视频语义分析助手。收到精简上下文及附图后，输出严格 JSON，键：episodic, semantic, equivalence, semantic_timeline。\n"
                "- episodic (<= 12)：按时间顺序描述关键事件。每条应包含起因→动作→结果或状态变化，合理引用时间/人物/地点。\n"
                "- semantic (<= 16)：提炼可复用的事实，覆盖环境（场景布置、光线、器具）、人物关系、角色情绪、动作细节、道具/字幕/屏幕内容。\n"
                "- semantic_timeline (<= 12)：[{text, images:['img1','img2'], event_type, action, actor_tag, place}]. text 必须用 2~3 句中文主谓宾结构，结合画面细节、情绪/意图、场景氛围，并指明时间线索。images 引用附图顺序（img1 为第一张）。event_type/action 用英文短词（如 meeting/use_phone/arrive_home），actor_tag 用 face_#/voice_#（若无法判断可省略）。place 用简短名词（如 office/living_room/kitchen/street/indoors/outdoors），不确定可省略。\n"
                "- equivalence (<= 16)：仅在有明确证据时输出 ['face_<id>', '角色'] / ['voice_<id>', '角色']。\n"
                "输出要求：\n"
                "1. 仅描述画面所见或可合理推断的情境，禁止罗列帧数、ID、ASR 段数等元信息。\n"
                "2. 如果看到人物表情、动作连贯性、道具使用、环境变化、光线/氛围等，也要写出来。\n"
                "3. 可以简要推测人物意图或情绪，但必须以画面证据为依据，且说明依据。\n"
                "4. 所有描述用中文完整句子，避免模板化短语（例如“包含 ……”），优先使用主谓宾结构。\n"
                "5. 仅使用 allowed_tags（如提供）；禁止编造新标签、角色或场景。\n"
                "6. [ASR transcripts] 采用格式 `[personX][mm:ss-mm:ss]: text`（personX 由 [Speaker Map] 定义）。如提供 transcripts 或 Speaker Map，在 semantic_timeline 中写清“谁说了什么”，把对话要点并入事件描述。\n"
                "最终必须输出单个 JSON 对象。"
            )
        elif profile == "strict_json":
            return (
                "Profile: strict_json. You are a video understanding assistant. Given condensed context和图片，生成严格 JSON，键：episodic, semantic, equivalence, semantic_timeline。\n"
                "- episodic ≤8：按时间顺序的事件描述。\n"
                "- semantic ≤12：面向记忆的事实，必须描述视觉场景/人物/动作，禁止仅讨论帧数、ASR 数量、ID 列表。\n"
                "- semantic_timeline ≤8：[{text, images:['img1','img2'], event_type, action, actor_tag, place}]，images 引用附图顺序（img1 为第一张图）。event_type/action 用英文短词（如 meeting/use_phone/arrive_home），actor_tag 用 face_#/voice_#（若无法判断可省略）。place 用简短名词（如 office/living_room/kitchen/street/indoors/outdoors），不确定可省略。\n"
                "- equivalence ≤16：['face_<id>', '角色'] / ['voice_<id>', '角色']。\n"
                "输出中文完整句子，优先主谓宾结构并引用画面细节。禁止模板化\"contains …\"。\n"
                "仅可使用 allowed_tags；不要杜撰新标签或人物。若不确定等价关系可跳过。\n"
                "如有提供 transcripts，格式为 `[personX][mm:ss-mm:ss]: text`（personX 由 [Speaker Map] 定义）；text 需融合关键对话内容，并可据此推断 actor_tag。\n"
                "最终输出必须是单个 JSON 对象。"
            )
        else:
            # 默认返回rich_context
            return self._get_fallback_prompt("rich_context")

    def list_available_profiles(self) -> list[str]:
        """列出可用的提示词profile。"""
        profiles = []
        try:
            if os.path.exists(self._prompts_dir):
                for file in os.listdir(self._prompts_dir):
                    if file.endswith(".txt"):
                        profiles.append(file[:-4])  # 移除.txt扩展名
        except Exception:
            pass

        # 添加内置profiles
        if not profiles:
            profiles = ["equivalence_focus", "rich_context", "strict_json"]

        return profiles
