"""Prompt管理系统：统一加载、渲染和版本控制所有Prompt模板"""

from __future__ import annotations

from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from pathlib import Path
import yaml
from datetime import datetime


@dataclass
class PromptTemplate:
    """Prompt模板数据类"""

    version: str
    name: str
    template: str
    description: Optional[str] = None
    domain: Optional[str] = None
    variables: List[str] = field(default_factory=list)
    entities: Optional[Dict[str, Any]] = None
    risk_patterns: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None

    def render(self, **kwargs) -> str:
        """渲染模板（填充变量）

        Args:
            **kwargs: 模板变量的键值对

        Returns:
            渲染后的Prompt文本

        Raises:
            KeyError: 如果缺少必需的变量
        """
        # 检查必需变量
        missing = set(self.variables) - set(kwargs.keys())
        if missing:
            # 对于缺失变量，用空字符串填充（允许部分渲染）
            for var in missing:
                kwargs[var] = ""

        try:
            return self.template.format(**kwargs)
        except KeyError as e:
            raise KeyError(f"Missing required variable: {e}")


class PromptRegistry:
    """Prompt注册表：统一管理所有Prompt模板

    职责：
    1. 启动时扫描prompts/templates/目录
    2. 加载所有YAML格式的Prompt定义
    3. 提供快速查询接口（按key）
    4. 支持实体和风险模式提取
    5. 支持热重载（开发环境）

    使用示例：
        registry = get_registry()
        prompt = registry.get("home.intent")
        rendered = registry.render("base.system", domain_knowledge="...")
    """

    def __init__(self, prompts_dir: Optional[Path] = None):
        """初始化注册表

        Args:
            prompts_dir: Prompt模板目录，默认为本模块下的templates/
        """
        if prompts_dir is None:
            prompts_dir = Path(__file__).parent / "templates"

        self.prompts_dir = Path(prompts_dir)
        self._cache: Dict[str, PromptTemplate] = {}
        self._load_all()

    def _load_all(self):
        """扫描并加载所有Prompt模板"""
        # 加载基础Prompt（领域无关）
        base_dir = self.prompts_dir / "base"
        if base_dir.exists():
            for yaml_file in base_dir.glob("*.yaml"):
                self._load_prompt(yaml_file, domain=None)

        # 加载领域Prompt
        domains_dir = self.prompts_dir / "domains"
        if domains_dir.exists():
            for domain_dir in domains_dir.iterdir():
                if domain_dir.is_dir():
                    for yaml_file in domain_dir.glob("*.yaml"):
                        self._load_prompt(yaml_file, domain=domain_dir.name)

        # 加载人设Prompt（可选）
        personas_dir = self.prompts_dir / "personas"
        if personas_dir.exists():
            for yaml_file in personas_dir.glob("*.yaml"):
                self._load_prompt(yaml_file, domain="persona")

    def _load_prompt(self, yaml_file: Path, domain: Optional[str]):
        """加载单个Prompt YAML文件

        Args:
            yaml_file: YAML文件路径
            domain: 领域标识（None表示base）
        """
        try:
            with open(yaml_file, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            # 构建唯一key
            if domain is None:
                key = f"base.{yaml_file.stem}"
            else:
                key = f"{domain}.{yaml_file.stem}"

            # 创建PromptTemplate对象
            self._cache[key] = PromptTemplate(
                version=data.get("version", "1.0"),
                name=data.get("name", yaml_file.stem),
                description=data.get("description"),
                domain=domain,
                template=data.get("template", ""),
                variables=data.get("variables", []),
                entities=data.get("entities"),
                risk_patterns=data.get("risk_patterns"),
                metadata=data.get("metadata", {})
            )

        except Exception as e:
            # 加载失败时记录但不中断
            print(f"Warning: Failed to load prompt {yaml_file}: {e}")

    def get(self, key: str, version: Optional[str] = None) -> PromptTemplate:
        """获取Prompt模板

        Args:
            key: Prompt唯一标识，格式为 "domain.name" 或 "base.name"
            version: 版本号（当前版本暂不支持，预留）

        Returns:
            PromptTemplate对象

        Raises:
            KeyError: 如果Prompt不存在
        """
        prompt = self._cache.get(key)
        if not prompt:
            raise KeyError(f"Prompt not found: {key}. Available: {list(self._cache.keys())}")

        # TODO: 版本控制逻辑（未来实现）
        if version and version != prompt.version:
            print(f"Warning: Requested version {version}, but loaded version is {prompt.version}")

        return prompt

    def render(self, key: str, **kwargs) -> str:
        """获取并渲染Prompt模板

        Args:
            key: Prompt唯一标识
            **kwargs: 模板变量

        Returns:
            渲染后的Prompt文本
        """
        prompt = self.get(key)
        return prompt.render(**kwargs)

    def get_entities(self, domain: str, entity_type: str) -> List[Dict[str, Any]]:
        """获取领域实体列表

        Args:
            domain: 领域标识（如 "home", "office"）
            entity_type: 实体类型（如 "rooms", "devices", "actions"）

        Returns:
            实体列表，如果不存在返回空列表
        """
        key = f"{domain}.intent"
        try:
            prompt = self.get(key)
            if not prompt.entities:
                return []
            return prompt.entities.get(entity_type, [])
        except KeyError:
            return []

    def get_risk_patterns(self, domain: str) -> Dict[str, Any]:
        """获取领域的风险评估模式

        Args:
            domain: 领域标识

        Returns:
            风险模式字典，如果不存在返回空字典
        """
        key = f"{domain}.intent"
        try:
            prompt = self.get(key)
            return prompt.risk_patterns or {}
        except KeyError:
            return {}

    def list_prompts(self, domain: Optional[str] = None) -> List[str]:
        """列出所有已加载的Prompt

        Args:
            domain: 可选的领域过滤，None表示列出所有

        Returns:
            Prompt key列表
        """
        if domain is None:
            return list(self._cache.keys())

        return [
            key for key, prompt in self._cache.items()
            if prompt.domain == domain
        ]

    def reload(self):
        """重新加载所有Prompt（开发环境热重载）"""
        self._cache.clear()
        self._load_all()


# 全局单例
_registry: Optional[PromptRegistry] = None


def get_registry(prompts_dir: Optional[Path] = None) -> PromptRegistry:
    """获取全局Prompt注册表单例

    Args:
        prompts_dir: 可选的自定义Prompt目录

    Returns:
        PromptRegistry单例
    """
    global _registry
    if _registry is None:
        _registry = PromptRegistry(prompts_dir)
    return _registry


def reset_registry():
    """重置全局注册表（测试用）"""
    global _registry
    _registry = None
