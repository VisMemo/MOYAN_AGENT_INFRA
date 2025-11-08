"""
Demo backend default configuration (hardcoded as requested).
Environment variables may override these defaults, but no setup is required.
"""

# Agent online by default
DEFAULT_DEMO_AGENT_OFFLINE: bool = False

# LLM provider defaults (GLM / ZhipuAI)
DEFAULT_LLM_PROVIDER: str = "glm"
DEFAULT_GLM_MODEL: str = "glm-4.6"

# API keys (provided by user request to hardcode)
# Note: In production, never hardcode secrets. This is for demo only.
DEFAULT_GLM_API_KEY: str = "b6c6eeefb26c4f4bb253cf43a6945fc9.mLi8qkjhLrl5DGoQ"
DEFAULT_ZHIPUAI_API_KEY: str = DEFAULT_GLM_API_KEY

# ReAct finalization / streaming timeout (seconds)
DEFAULT_DEMO_AGENT_LLM_TIMEOUT: float = 25.0

