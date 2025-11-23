"""
Category-Aware Shopping Assistant Handler
Router LLM + Category-Specific Prompts 통합
"""

import os
import json
import logging
from typing import Dict, Any, Optional
from .prompts import (
    BASE_SHOPPING_ASSISTANT,
    TOOL_PROMPTS,
    TOOL_ALIASES,
    ROUTER_SYSTEM_PROMPT,
    ROUTER_USER_TEMPLATE
)

logger = logging.getLogger(__name__)


class CategoryRouter:
    """1단계: Router LLM - 카테고리 및 Tool 선택"""

    def __init__(self, bedrock_client):
        self.bedrock = bedrock_client
        # Router 전용 모델 (환경변수, 없으면 메인 모델 사용)
        self.model_id = os.getenv(
            "AWS_BEDROCK_ROUTER_MODEL",
            os.getenv("AWS_BEDROCK_MODEL_ID", "anthropic.claude-3-5-haiku-20241022-v1:0")
        )
        logger.info(f"[Router] Using model: {self.model_id}")

    async def route(self, user_query: str) -> Dict[str, Any]:
        """
        사용자 요청을 분석하여 카테고리 및 Tool 선택

        Returns:
            {
                "category": "식품",
                "tool": "multi_search_products",
                "queries": ["배추김치", "돼지고기", ...],
                "reasoning": "..."
            }
        """
        try:
            logger.info(f"[Router] Analyzing query: {user_query[:50]}")

            # Router LLM 호출 (빠른 모델 사용 권장: Haiku)
            messages = [
                {
                    "role": "user",
                    "content": [{"text": ROUTER_USER_TEMPLATE.format(user_query=user_query)}]
                }
            ]

            # Bedrock Converse API 직접 호출 (Tool 불필요)
            import asyncio
            response = await asyncio.to_thread(
                self.bedrock.client.converse,
                modelId=self.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": ROUTER_USER_TEMPLATE.format(user_query=user_query)}]
                    }
                ],
                system=[{"text": ROUTER_SYSTEM_PROMPT}],
                inferenceConfig={
                    "maxTokens": 300,
                    "temperature": 0,  # 일관성 위해 0
                }
            )

            # JSON 파싱
            result_text = response['output']['message']['content'][0]['text']
            logger.info(f"[Router] Raw response: {result_text[:200]}")

            # JSON 추출 (```json ... ``` 형태일 수 있음)
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            route_result = json.loads(result_text)

            logger.info(
                f"[Router] category={route_result.get('category')}, "
                f"tool={route_result.get('tool')}, "
                f"queries={route_result.get('queries')}"
            )

            return route_result

        except json.JSONDecodeError as e:
            logger.error(f"[Router] JSON parsing failed: {e}\nResponse: {result_text}")
            # Fallback: 기본 카테고리
            return {
                "category": "일반",
                "tool": "search_products",
                "queries": [user_query],
                "reasoning": "Router 파싱 실패로 기본 검색 사용"
            }
        except Exception as e:
            logger.error(f"[Router] Error: {e}", exc_info=True)
            return {
                "category": "일반",
                "tool": "search_products",
                "queries": [user_query],
                "reasoning": f"Router 오류: {str(e)}"
            }


class ToolAwareAssistant:
    """2단계: Tool별 프롬프트 적용"""

    @staticmethod
    def get_system_prompt(tool_name: str) -> str:
        """
        Tool에 맞는 System Prompt 생성

        Args:
            tool_name: Tool 이름 (예: "multi_search_products", "search_products")

        Returns:
            Base + Tool-specific 프롬프트
        """
        # Alias 처리 (여러 Tool이 같은 가이드 사용)
        actual_tool = TOOL_ALIASES.get(tool_name, tool_name)

        # Tool 가이드 가져오기
        tool_guide = TOOL_PROMPTS.get(actual_tool, TOOL_PROMPTS.get("default", ""))

        if not tool_guide:
            logger.warning(f"[ToolPrompt] Unknown tool: {tool_name}, using default prompt")
            tool_guide = TOOL_PROMPTS["default"]

        # Base + Tool 결합
        system_prompt = BASE_SHOPPING_ASSISTANT.format(
            tool_guidelines=tool_guide
        )

        logger.info(f"[ToolPrompt] Applied tool prompt: {tool_name} (actual: {actual_tool})")
        return system_prompt

    @staticmethod
    def validate_queries(route_result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Router 결과 검증 및 보정

        Args:
            route_result: Router LLM 결과

        Returns:
            검증된 route_result
        """
        # 필수 필드 확인
        if "category" not in route_result:
            route_result["category"] = "일반"

        if "tool" not in route_result:
            route_result["tool"] = "search_products"

        if "queries" not in route_result or not route_result["queries"]:
            route_result["queries"] = ["상품"]

        # queries 개수 제한 (2-10개)
        if len(route_result["queries"]) > 10:
            logger.warning(f"[Router] Too many queries ({len(route_result['queries'])}), truncating to 10")
            route_result["queries"] = route_result["queries"][:10]

        return route_result


# 헬퍼 함수: Router + ToolPrompt 통합 사용
async def get_category_aware_prompt(user_query: str, bedrock_client) -> tuple[str, Dict[str, Any]]:
    """
    Router LLM으로 Tool 판단 → Tool-specific prompt 생성

    Args:
        user_query: 사용자 요청
        bedrock_client: Bedrock 클라이언트

    Returns:
        (system_prompt, route_result)
    """
    # 1단계: Router LLM
    router = CategoryRouter(bedrock_client)
    route_result = await router.route(user_query)

    # 2단계: Route 결과 검증
    route_result = ToolAwareAssistant.validate_queries(route_result)

    # 3단계: Tool-specific prompt 생성
    system_prompt = ToolAwareAssistant.get_system_prompt(route_result["tool"])

    return system_prompt, route_result
