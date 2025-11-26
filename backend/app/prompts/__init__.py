"""
Shopping Assistant Prompts Module
기능별(Tool) 특화 프롬프트 관리
"""

from .base_prompt import BASE_SHOPPING_ASSISTANT
from .category_prompts import CATEGORY_PROMPTS  # 하위 호환성 유지
from .tool_prompts import TOOL_PROMPTS, TOOL_ALIASES
from .router_prompt import ROUTER_SYSTEM_PROMPT, ROUTER_USER_TEMPLATE
from .reviews_summary_prompt import REVIEW_SUMMARY_PROMPT

__all__ = [
    "BASE_SHOPPING_ASSISTANT",
    "CATEGORY_PROMPTS",  # 하위 호환성 유지
    "TOOL_PROMPTS",
    "TOOL_ALIASES",
    "ROUTER_SYSTEM_PROMPT",
    "ROUTER_USER_TEMPLATE",
    "REVIEW_SUMMARY_PROMPT",
]
