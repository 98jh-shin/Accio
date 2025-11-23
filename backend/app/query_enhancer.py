"""
Query Enhancement Service
Bedrock Claude를 사용한 검색 쿼리 정규화 및 개선
"""
import json
import os
from typing import Dict, List
from functools import lru_cache
import hashlib


class QueryEnhancer:
    """검색 쿼리를 Bedrock Claude로 개선"""

    def __init__(self, bedrock_client):
        self.bedrock = bedrock_client
        self.model_id = os.getenv("AWS_BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")

    @lru_cache(maxsize=1000)
    def _cached_enhance(self, query_hash: str, query: str) -> str:
        """캐싱된 쿼리 개선 (동일 쿼리 재사용)"""
        return self._enhance_query_impl(query)

    def _enhance_query_impl(self, query: str) -> Dict:
        """실제 Bedrock 호출"""

        system_prompt = """당신은 한국 쇼핑몰의 검색 쿼리 전문가입니다.
사용자의 검색 쿼리를 분석하고 개선하세요.

규칙:
1. 띄어쓰기 정규화 (예: "27인치모니터" → "27 인치 모니터")
2. 영어를 한글로 변환 (예: "coffee" → "커피", "notebook" → "노트북")
3. 오타 수정 (예: "커ㅍ" → "커피")
4. 동의어 확장 (예: "집옷" → ["홈웨어", "라운지웨어", "실내복"])
5. 카테고리 추론 (예: "노트북" → "디지털/가전")
6. **일반 명사 → 상품명 변환** (예: "USB 여러개 꼽는거" → "USB 허브")
7. **제외 조건 파악** (예: "손목밴드는 불편해서", "~말고" → exclude_keywords 추출)
8. **대안 탐색 의도** (예: "다른 제품", "대신" → intent 파악)

JSON 형식으로 출력:
{
    "normalized": "정규화된 쿼리",
    "keywords": ["주요", "키워드"],
    "exclude_keywords": ["제외할", "키워드"],
    "synonyms": ["동의어1", "동의어2"],
    "category": "추론된 카테고리 (없으면 null)",
    "use_vector": true/false (의미 검색이 유리한 경우 true),
    "intent": "사용자 의도 (normal/alternative_product/specific_feature 등)",
    "reasoning": "판단 근거 1-2문장"
}

# 예시

입력: "USB 여러개 꼽는거 뭐더라?"
출력:
{
    "normalized": "USB 허브",
    "keywords": ["USB 허브", "멀티포트", "USB 확장"],
    "exclude_keywords": [],
    "synonyms": ["USB 멀티탭", "USB 분배기"],
    "category": "디지털/가전",
    "use_vector": false,
    "intent": "product_name_search",
    "reasoning": "일반 명사를 상품명으로 변환. USB 여러개 → USB 허브"
}

입력: "잠잘때 수면질이 좋지가 않아서 수면 체크를 하고 싶은데 손목밴드는 불편해서 다른 수면체크할 수 있는 제품이 있을까?"
출력:
{
    "normalized": "수면 측정 기기 (손목밴드 제외)",
    "keywords": ["수면 측정기", "침대 수면 센서", "무접촉 수면 추적기", "스마트 베개"],
    "exclude_keywords": ["스마트워치", "밴드", "손목밴드", "웨어러블", "손목형"],
    "synonyms": ["수면 트래커", "슬립 센서"],
    "category": "디지털/가전",
    "use_vector": true,
    "intent": "alternative_product",
    "reasoning": "손목밴드가 아닌 다른 형태의 수면 측정 기기를 원함. 의미 기반 검색 필요."
}

입력: "편안한 집에서 입는 옷"
출력:
{
    "normalized": "홈웨어",
    "keywords": ["홈웨어", "라운지웨어", "편안한 옷"],
    "exclude_keywords": [],
    "synonyms": ["실내복", "집옷", "편한 옷"],
    "category": "패션의류",
    "use_vector": true,
    "intent": "semantic_search",
    "reasoning": "추상적 표현으로 의미 기반 검색이 적합"
}"""

        user_message = f"""검색 쿼리: "{query}"

위 쿼리를 분석하고 개선하세요."""

        import time
        try:
            # ⏱️ Bedrock 쿼리 개선 시간 측정
            enhance_start = time.time()
            response = self.bedrock.client.converse(
                modelId=self.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": user_message}]
                    }
                ],
                system=[{"text": system_prompt}],
                inferenceConfig={
                    "maxTokens": 500,
                    "temperature": 0,  # 일관성 위해 0
                }
            )
            enhance_elapsed = (time.time() - enhance_start) * 1000  # ms

            result_text = response['output']['message']['content'][0]['text']

            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"[QueryEnhancer] ⏱️ Bedrock 쿼리 개선 시간: {enhance_elapsed:.0f}ms ('{query}')")

            # JSON 파싱
            # Claude가 ```json ... ``` 로 감쌀 수 있으므로 처리
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            return json.loads(result_text)

        except Exception as e:
            print(f"Query enhancement failed: {e}")
            # Fallback: 원본 쿼리 반환
            return {
                "normalized": query,
                "keywords": [query],
                "exclude_keywords": [],
                "synonyms": [],
                "category": None,
                "use_vector": False,
                "intent": "normal",
                "reasoning": "Query enhancement 실패로 원본 쿼리 사용"
            }

    async def enhance(self, query: str) -> Dict:
        """쿼리 개선 (비동기)"""
        import asyncio
        # 캐싱을 위한 해시
        query_hash = hashlib.md5(query.encode()).hexdigest()
        # 동기 함수를 비동기로 실행
        return await asyncio.to_thread(self._cached_enhance, query_hash, query)


# 간단한 버전 (시스템 프롬프트만 사용)
class SimpleQueryNormalizer:
    """간단한 쿼리 정규화 (Bedrock 없이)"""

    @staticmethod
    def normalize(query: str) -> str:
        """규칙 기반 정규화"""
        # 1. 영어 → 한글 변환 (자주 쓰이는 것만)
        translations = {
            "coffee": "커피",
            "notebook": "노트북",
            "laptop": "노트북",
            "monitor": "모니터",
            "mouse": "마우스",
            "keyboard": "키보드",
            "phone": "휴대폰",
            "smartphone": "스마트폰",
            "tablet": "태블릿",
            "pad": "패드",
            "tv": "티비",
            "speaker": "스피커",
            "headphone": "헤드폰",
            "earphone": "이어폰",
            "camera": "카메라",
            "watch": "시계",
        }

        # 소문자로 변환
        query_lower = query.lower().strip()

        # 번역
        for eng, kor in translations.items():
            if query_lower == eng:
                return kor

        # 2. 단위 띄어쓰기 정규화
        import re
        # "27인치모니터" → "27 인치 모니터"
        query = re.sub(r'(\d+)(인치|센치|cm|mm|kg|g)', r'\1 \2 ', query)

        # 3. 연속 공백 제거
        query = re.sub(r'\s+', ' ', query).strip()

        return query


# 사용 예시
if __name__ == "__main__":
    import boto3

    # Bedrock 클라이언트 초기화
    bedrock = boto3.client(
        service_name='bedrock-runtime',
        region_name=os.getenv('AWS_REGION', 'us-east-1')
    )

    enhancer = QueryEnhancer(bedrock)

    # 테스트 쿼리들
    test_queries = [
        "27인치모니터",
        "coffee",
        "겨울따뜻한옷",
        "노트북 추천",
        "집에서입는옷",
    ]

    print("=" * 60)
    print("Query Enhancement Test")
    print("=" * 60)

    for query in test_queries:
        print(f"\n입력: {query}")

        # 간단한 정규화
        simple = SimpleQueryNormalizer.normalize(query)
        print(f"간단 정규화: {simple}")

        # Bedrock 개선
        # enhanced = enhancer.enhance(query)  # 비동기 버전
        # print(f"Bedrock 개선: {json.dumps(enhanced, ensure_ascii=False, indent=2)}")
