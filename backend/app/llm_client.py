from google import genai
from typing import List, Dict, Optional
import os
import traceback
import logging
import base64

logger = logging.getLogger(__name__)

# 이미지 분석 프롬프트 (캐릭터/브랜드 식별 전용 - 간결)
IMAGE_ANALYSIS_PROMPT = """이미지에서 캐릭터, IP, 브랜드를 식별해주세요.

## 응답 규칙
- 캐릭터/IP가 있으면: 캐릭터명 (작품/시리즈명)
- 브랜드 상품이면: 브랜드명 상품종류
- 일반 상품이면: 상품종류 + 주요 특징

## 한국 캐릭터 참고
뽀로로, 타요, 핑크퐁, 하츄핑, 캐치티니핑, 또봇, 헬로카봇, 콩순이, 시크릿쥬쥬, 로보카폴리

## 일본/글로벌 캐릭터 참고
포켓몬, 짱구, 도라에몽, 원피스, 귀멸의 칼날, 산리오, 디즈니, 마블, 레고

## 응답 형식 (한 줄로 간결하게)
예시: "하츄핑 (캐치티니핑)"
예시: "피카츄 (포켓몬)"
예시: "나이키 운동화"
예시: "분홍색 봉제인형"
"""

# LLM Temperature 설정
INTENT_TEMPERATURE = 0.3  # Intent 파악은 일관성이 중요
REPLY_TEMPERATURE = 0.7   # Reply 생성은 자연스러움이 중요

# 입력 제한
MAX_USER_MESSAGE_LENGTH = 500

class GeminiClient:
    def __init__(self, api_key: str, model_name: str = "gemini-2.5-flash"):
        """제미나이 클라이언트 초기화 (새 SDK)"""
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name

    async def analyze_image(
        self,
        image_bytes: bytes,
        mime_type: str = "image/jpeg"
    ) -> Optional[str]:
        """
        이미지 분석 (캐릭터/브랜드 인식 강화)

        Args:
            image_bytes: 이미지 바이너리 데이터
            mime_type: 이미지 MIME 타입 (image/jpeg, image/png 등)

        Returns:
            분석 결과 텍스트 또는 None (실패 시)
        """
        try:
            # 입력 검증
            if not image_bytes:
                logger.warning("[Gemini Image] Empty image_bytes received")
                return None

            logger.info(f"[Gemini Image] Starting image analysis, size={len(image_bytes)} bytes, type={mime_type}")

            # Base64 인코딩
            image_b64 = base64.b64encode(image_bytes).decode('utf-8')

            # 멀티모달 컨텐츠 구성
            parts = [
                {"text": IMAGE_ANALYSIS_PROMPT},
                {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": image_b64
                    }
                }
            ]

            # API 호출 (503 에러 시 재시도)
            import asyncio
            max_retries = 3
            response = None

            for attempt in range(max_retries):
                try:
                    response = self.client.models.generate_content(
                        model=self.model_name,
                        contents={"role": "user", "parts": parts},
                        config={
                            "temperature": 0.3,
                            "max_output_tokens": 4000,  # thinking 토큰 포함 여유있게
                        }
                    )
                    break  # 성공하면 루프 종료
                except Exception as api_err:
                    if "503" in str(api_err) or "overloaded" in str(api_err).lower():
                        if attempt < max_retries - 1:
                            wait_time = (attempt + 1) * 2  # 2초, 4초
                            logger.warning(f"[Gemini Image] Server overloaded, retry {attempt + 1}/{max_retries} after {wait_time}s...")
                            await asyncio.sleep(wait_time)
                        else:
                            raise  # 마지막 시도면 예외 발생
                    else:
                        raise  # 503이 아닌 에러는 바로 발생

            if response is None:
                return None

            # 응답 디버깅
            logger.info(f"[Gemini Image] Response object: {response}")
            logger.info(f"[Gemini Image] Response candidates: {response.candidates if hasattr(response, 'candidates') else 'N/A'}")

            # 텍스트 추출 시도
            result = None
            try:
                result = response.text
            except Exception as text_err:
                logger.warning(f"[Gemini Image] response.text error: {text_err}")
                # candidates에서 직접 추출 시도
                if response.candidates and len(response.candidates) > 0:
                    candidate = response.candidates[0]
                    if hasattr(candidate, 'content') and candidate.content and candidate.content.parts and len(candidate.content.parts) > 0:
                        result = candidate.content.parts[0].text
                        logger.info(f"[Gemini Image] Extracted from candidates: {result[:100] if result else 'None'}...")

            if result:
                logger.info(f"[Gemini Image] Analysis complete: {result[:100]}...")
            else:
                logger.warning("[Gemini Image] Empty response from Gemini")
                # 안전성 필터 체크
                if response.candidates:
                    for i, cand in enumerate(response.candidates):
                        logger.warning(f"[Gemini Image] Candidate {i} finish_reason: {cand.finish_reason if hasattr(cand, 'finish_reason') else 'N/A'}")

            return result

        except Exception as e:
            logger.error(f"[Gemini Image] Analysis failed: {type(e).__name__}: {str(e)}")
            logger.error(traceback.format_exc())
            return None

    async def chat(
        self,
        messages: List[Dict[str, str]],
        images: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.7,
        max_tokens: int = 1000
    ):
        """제미나이 API 호출 (async, 새 SDK)"""
        try:
            logger.debug(f"[LLM] Starting chat with {len(messages)} messages")
            logger.debug(f"[LLM] Model: {self.model_name}")
            logger.debug(f"[LLM] Temperature: {temperature}, Max tokens: {max_tokens}")

            # 새 SDK는 OpenAI 스타일의 메시지 형식을 그대로 사용
            # System 프롬프트 포함 전체 메시지를 하나의 contents로 변환

            # System 메시지를 컨텍스트로 처리
            system_instruction = None
            chat_messages = messages.copy()

            if messages and messages[0]["role"] == "system":
                system_instruction = messages[0]["content"]
                chat_messages = messages[1:]
                logger.debug(f"[LLM] System instruction detected (length: {len(system_instruction)})")

        # 메시지를 단일 프롬프트로 결합
            # 새 SDK는 대화 히스토리를 자동으로 처리하지 않으므로 직접 구성
            prompt_parts = []

            if system_instruction:
                prompt_parts.append(f"시스템 지침:\n{system_instruction}\n")

            # 이전 대화 히스토리 추가 (있다면)
            for msg in chat_messages[:-1]:
                role = msg["role"]
                content = msg["content"]
                if role == "user":
                    prompt_parts.append(f"사용자: {content}")
                elif role == "assistant":
                    prompt_parts.append(f"어시스턴트: {content}")

            # 현재 사용자 메시지
            current_message = chat_messages[-1]["content"]
            prompt_parts.append(f"사용자: {current_message}")
            # prompt_parts.append("어시스턴트:")

            full_prompt = "\n\n".join(prompt_parts)
            logger.debug(f"[LLM] Sending request to Gemini API...")
            logger.debug(f"[LLM] Current user message: {current_message}")

            # 멀티모달 컨텐츠 구성
            parts = []

            # 텍스트 추가
            parts.append({"text": full_prompt})

            # 이미지가 있을 경우 추가
            if images:
                for img in images:
                    parts.append({
                        "inline_data": {
                            "mime_type": img["mime_type"],
                            "data": img["data"]
                        }
                    })

            # 새 SDK로 API 호출
            response = self.client.models.generate_content(
                model=self.model_name,
                contents={"role": "user", "parts": parts},
                config={
                    "temperature": temperature,
                    "max_output_tokens": max_tokens,
                    "response_mime_type": "text/plain",
                }
            )

            response_text = response.text if response.text else ""
            if not response_text:   # response_text가 None인 경우 처리
                # 빈 응답 시 즉시 fallback으로 전환
                logger.warning(f"[LLM] Empty response - using fallback")
                return None  # reply_generator에서 _get_fallback_reply 호출하도록

            logger.debug(f"[LLM] Response received (length: {len(response_text)})")
            logger.debug(f"[LLM] Response text: {response_text[:200]}...")

            return response_text

        except Exception as e:
            logger.error(f"\n{'='*60}")
            logger.error(f"[LLM ERROR] Exception Type: {type(e).__name__}")
            logger.error(f"[LLM ERROR] Exception Message: {str(e)}")
            logger.error(f"[LLM ERROR] Full Traceback:")
            logger.error(traceback.format_exc())
            logger.error(f"{'='*60}\n")
            return "죄송합니다. 일시적인 오류가 발생했어요. 다시 시도해주세요."


# llm_client 인스턴스 생성
GEMINI_API_KEY = os.getenv(
    "GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

logger.info(f"\n{'='*60}")
logger.info("[LLM Init] Initializing Gemini Client (New SDK)...")
logger.info(f"[LLM Init] API Key present: {bool(GEMINI_API_KEY)}")
if GEMINI_API_KEY:
    logger.info(f"[LLM Init] API Key (first 10 chars): {GEMINI_API_KEY[:10]}...")
logger.info(f"[LLM Init] Model: {GEMINI_MODEL}")
logger.info(f"{'='*60}\n")

if not GEMINI_API_KEY:
    logger.warning("WARNING: GEMINI_API_KEY not found in environment variables")
    llm_client = None
else:
    try:
        llm_client = GeminiClient(
            api_key=GEMINI_API_KEY, model_name=GEMINI_MODEL)
        logger.info("[LLM Init] ✓ Gemini Client initialized successfully with new SDK")
    except Exception as e:
        logger.error(f"[LLM Init] ✗ Failed to initialize Gemini Client: {e}")
        logger.error(traceback.format_exc())
        llm_client = None
