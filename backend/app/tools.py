"""쇼핑몰 Tool 정의 및 Handler 구현"""
from typing import Dict, Any, List, Optional
from motor.motor_asyncio import AsyncIOMotorDatabase
from elasticsearch import AsyncElasticsearch
from bson import ObjectId
from datetime import datetime, timedelta, timezone
import logging
import functools
import asyncio
import boto3
import json
from fastapi.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


# ============================================
# 인증 데코레이터
# ============================================

def requires_authentication(func):
    """
    인증이 필요한 Tool에 적용하는 데코레이터
    user_id가 None이면 에러 응답 반환
    """
    @functools.wraps(func)
    async def wrapper(self, user_id: str, *args, **kwargs):
        if not user_id:
            logger.warning(f"[Tool] {func.__name__}: authentication required")
            return {
                "error": "로그인이 필요합니다. 우측 상단에서 로그인해주세요.",
            }
        return await func(self, user_id, *args, **kwargs)
    return wrapper

# 인증이 필요한 Tool 목록 (별도 관리)


TOOL_AUTH_REQUIRED = {
    "get_cart",
    "get_orders",
    "search_orders_by_product",
    "add_to_cart",
    "add_multiple_to_cart",
    "add_recommended_to_cart",
    "add_from_recent_search",
    "get_order_detail",
    "get_wishlist",
    "get_recently_viewed",
    "cancel_order",
    "request_return"
}


# ============================================
# Bedrock Tool 정의 (JSON Schema)
# ============================================

SHOPPING_TOOLS = [
    {
        "toolSpec": {
            "name": "search_products",
            "description": """단일 상품을 검색합니다. 사용자가 특정 상품 하나를 찾고 싶을 때 사용하세요.

**제외 조건**: 사용자가 "~말고", "~제외하고" 같은 표현을 사용하면 exclude_keywords 파라미터를 사용하세요.
- 예: "손목밴드 말고 수면 측정기" → exclude_keywords=["스마트워치", "밴드", "손목밴드", "웨어러블"]""",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "검색할 상품명 또는 키워드 (예: 노트북, 청바지)"
                        },
                        "category": {
                            "type": "string",
                            "description": "카테고리 필터 (선택)"
                        },
                        "min_price": {
                            "type": "number",
                            "description": "최소 가격 (선택)"
                        },
                        "max_price": {
                            "type": "number",
                            "description": "최대 가격 (선택)"
                        },
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 10)"
                        },
                        "exclude_keywords": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "제외할 키워드 목록. 사용자가 특정 상품 유형을 제외하길 원할 때 사용 (예: '손목밴드 제외')"
                        }
                    },
                    "required": ["query"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "multi_search_products",
            "description": "여러 상품을 동시에 검색합니다. '파스타 재료', '파티 준비물'처럼 여러 카테고리의 상품이 필요할 때 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "queries": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "검색할 상품 목록 (예: ['파스타면', '올리브유', '마늘'])"
                        },
                        "main_query": {
                            "type": "string",
                            "description": "원래 사용자 요청 (예: '알리오 올리오 재료')"
                        }
                    },
                    "required": ["queries", "main_query"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "get_cart",
            "description": "사용자의 장바구니를 조회합니다. **로그인 필요**",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "get_orders",
            "description": "사용자의 주문 내역을 조회합니다. **로그인 필요**",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 10)"
                        }
                    },
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "search_orders_by_product",
            "description": "과거 주문을 검색합니다. **로그인 필요**. 상품명, 연도, 가격 등으로 필터링 가능합니다. **중요**: 사용자가 일반적인 용어로 요청하면 구체적인 상품명으로 변환하세요 (예: '파스타면' → '스파게티', '운동화' → '러닝화', '노트북' → '랩탑').",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "product_keyword": {
                            "type": "string",
                            "description": "검색할 상품 키워드 (선택). 비어있으면 모든 상품 검색. 사용자 입력을 더 구체적이고 포괄적인 키워드로 변환하세요. 예: '파스타면' → '파스타 OR 스파게티', '운동화' → '러닝화 OR 스니커즈', '닭가슴살' → '닭가슴살 OR 닭고기'"
                        },
                        "days_ago": {
                            "type": "number",
                            "description": "며칠 전까지 검색할지 (예: 7=지난주, 30=지난달, 365=작년). year와 함께 사용 불가"
                        },
                        "year": {
                            "type": "number",
                            "description": "특정 연도의 주문만 검색 (예: 2024, 2025). days_ago와 함께 사용 불가"
                        },
                        "min_price": {
                            "type": "number",
                            "description": "최소 주문 금액 (선택). 예: 30000"
                        },
                        "max_price": {
                            "type": "number",
                            "description": "최대 주문 금액 (선택). 예: 50000"
                        },
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 5)"
                        }
                    },
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "add_to_cart",
            "description": "상품을 장바구니에 추가합니다. **로그인 필요**. product_id만 있으면 자동으로 최신 상품 정보(가격, 이름, 이미지)를 DB에서 조회합니다.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "product_id": {
                            "type": "string",
                            "description": "추가할 상품 ID (필수). 가격/이름/이미지는 자동으로 DB에서 조회됩니다."
                        },
                        "quantity": {
                            "type": "number",
                            "description": "수량 (기본: 1)"
                        }
                    },
                    "required": ["product_id"]
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "add_multiple_to_cart",
            "description": "여러 상품을 한번에 장바구니에 추가합니다. **로그인 필요**. product_id를 직접 알고 있을 때 사용합니다.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "products": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "product_id": {
                                        "type": "string",
                                        "description": "상품 ID"
                                    },
                                    "quantity": {
                                        "type": "number",
                                        "description": "수량 (기본: 1)"
                                    }
                                },
                                "required": ["product_id"]
                            },
                            "description": "추가할 상품 목록"
                        }
                    },
                    "required": ["products"]
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "add_recommended_to_cart",
            "description": "최근 multi_search로 찾은 추천 상품들을 장바구니에 담습니다. **로그인 필요**. '추천 상품들 담아줘', '전부 담아줘' 같은 요청에 반드시 이 tool을 사용하세요. multi_search_products 실행 후에만 사용 가능합니다.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "get_order_detail",
            "description": "특정 주문의 상세 정보와 배송 현황을 조회합니다. **로그인 필요**",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "order_id": {
                            "type": "string",
                            "description": "조회할 주문 ID"
                        }
                    },
                    "required": ["order_id"]
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "get_wishlist",
            "description": "사용자의 찜 목록을 조회합니다. **로그인 필요**. 상품명 외에는 다른 정보 나열하지 마세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "get_recently_viewed",
            "description": "사용자가 최근에 본 상품 목록을 조회합니다. **로그인 필요**. '지난번에 봤던 상품', '최근 본 상품' 등의 요청에 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 10)"
                        }
                    },
                    "required": []
                }
            }
        },
    },
    {
        "toolSpec": {
            "name": "semantic_search",
            "description": """의미 기반 검색으로 상품을 찾습니다. **다음과 같은 경우에 반드시 사용하세요**:
(1) '비슷한 제품', '유사한 상품', '추천' 같은 요청
(2) '편안한 집에서 입는 옷', '여름에 시원한 음료' 같은 의미적 표현
(3) **제외 조건이 있는 복잡한 요청** (예: '손목밴드 말고 수면 측정기', '자전거 말고 다른 운동기구')
(4) 이전 대화에서 언급된 상품과 비슷한 제품 찾기

키워드 검색(search_products)보다 의미적 유사성 기반으로 더 정확한 추천이 가능합니다.""",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "의미 기반 검색 쿼리 (예: '편안한 집에서 입는 옷', '여름에 시원한 음료', '더치커피와 비슷한 콜드브루')"
                        },
                        "category": {
                            "type": "string",
                            "description": "카테고리 필터 (선택)"
                        },
                        "min_price": {
                            "type": "number",
                            "description": "최소 가격 (선택)"
                        },
                        "max_price": {
                            "type": "number",
                            "description": "최대 가격 (선택)"
                        },
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 10)"
                        },
                        "exclude_keywords": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "제외할 키워드 목록. 사용자가 특정 상품 유형을 제외하길 원할 때 사용 (예: '손목밴드 제외')"
                        }
                    },
                    "required": ["query"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "add_from_recent_search",
            "description": "최근 검색 결과에서 특정 번호의 상품들을 장바구니에 담습니다. **로그인 필요**. 사용자가 '1번, 3번, 5번 담아줘' 또는 '첫 번째, 세 번째 상품 담아줘' 같이 번호로 지정할 때 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "indices": {
                            "type": "array",
                            "items": {"type": "number"},
                            "description": "담을 상품의 인덱스 (0부터 시작). 사용자가 '1번'이라고 하면 0, '3번'이라고 하면 2를 전달. 예: [0, 2, 4]는 1번, 3번, 5번 상품"
                        }
                    },
                    "required": ["indices"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "cancel_order",
            "description": "주문 취소를 신청합니다. **로그인 필요**. 사용자가 '주문 취소해줘', '지난 주에 산 상품 취소해줘' 같은 요청을 하면, 먼저 search_orders_by_product로 주문을 검색한 후 이 tool을 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "order_id": {
                            "type": "string",
                            "description": "취소할 주문 ID (search_orders_by_product 결과의 order_id 사용)"
                        },
                        "reason": {
                            "type": "string",
                            "description": "취소 사유. 다음 중 하나: change_mind(단순변심), duplicate_order(중복주문), wrong_product(잘못된 상품), other(기타)",
                            "enum": ["change_mind", "duplicate_order", "wrong_product", "other"]
                        },
                        "reason_detail": {
                            "type": "string",
                            "description": "상세 취소 사유 (선택)"
                        }
                    },
                    "required": ["order_id", "reason"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "request_return",
            "description": "반품을 신청합니다. **로그인 필요**. 사용자가 '반품해줘', '지난 주에 산 신발 반품해줘' 같은 요청을 하면, 먼저 search_orders_by_product로 주문을 검색한 후 이 tool을 호출하세요. product_keywords를 비워두면 주문의 모든 상품이 반품됩니다. 실제 상품 정보(product_name, price, quantity 등)는 서버에서 자동으로 가져옵니다.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "order_id": {
                            "type": "string",
                            "description": "반품할 주문 ID (search_orders_by_product 결과의 order_id 사용)"
                        },
                        "product_keywords": {
                            "type": "array",
                            "items": {
                                "type": "string"
                            },
                            "description": "반품할 상품명 키워드 목록 (선택). 예: [\"신발\", \"운동화\"]. 비워두면 주문의 모든 상품을 반품합니다. 사용자가 특정 상품을 언급하면 해당 키워드를 포함하세요."
                        },
                        "reason": {
                            "type": "string",
                            "description": "반품 사유. 다음 중 하나: defective(불량/하자), wrong_product(다른 상품 배송), not_as_described(상품 설명과 다름), change_mind(단순변심), other(기타)",
                            "enum": ["defective", "wrong_product", "not_as_described", "change_mind", "other"]
                        },
                        "reason_detail": {
                            "type": "string",
                            "description": "상세 반품 사유 (선택)"
                        }
                    },
                    "required": ["order_id", "reason"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "search_reviews",
            "description": "상품의 리뷰를 검색하고 필터링합니다. 특정 키워드나 사용 용도에 관련된 리뷰를 찾을 때 사용하세요. 예: '등산', '일상', '편안함' 등의 키워드로 리뷰 검색",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "product_id": {
                            "type": "string",
                            "description": "검색할 상품 ID"
                        },
                        "keyword": {
                            "type": "string",
                            "description": "리뷰 내용에서 찾을 키워드 (예: '등산', '일상', '편안함')"
                        },
                        "min_rating": {
                            "type": "number",
                            "description": "최소 평점 필터 (1-5, 선택)"
                        },
                        "limit": {
                            "type": "number",
                            "description": "반환할 최대 리뷰 개수 (기본: 5)"
                        }
                    },
                    "required": ["product_id"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "get_product_from_search",
            "description": "최근 검색 결과에서 특정 순서의 상품 정보를 가져옵니다. '첫번째 상품', '두번째 상품' 등으로 참조할 때 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "index": {
                            "type": "number",
                            "description": "가져올 상품의 순서 (0부터 시작, 예: 첫번째=0, 두번째=1)"
                        }
                    },
                    "required": ["index"]
                }
            }
        }
    },
    {
        "toolSpec": {
            "name": "search_policy",
            "description": """쇼핑몰 정책을 검색합니다. 반품, 환불, 교환, 배송, 결제, 취소 등 쇼핑몰 이용 규정에 관한 질문에 답변할 때 사용하세요.

**사용 예시**:
- "반품은 언제까지 가능한가요?" → query: "반품 기간"
- "배송비는 얼마인가요?" → query: "배송비"
- "환불은 어떻게 받나요?" → query: "환불 방법"
- "교환 가능한가요?" → query: "교환 조건"
- "불량품 받았어요" → query: "불량 상품 처리"

**중요**: 사용자가 정책/규정 관련 질문을 하면 반드시 이 도구를 먼저 사용하여 정확한 정보를 제공하세요.""",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "검색할 정책 내용 (예: '반품 기간', '배송비', '환불 방법')"
                        },
                        "category": {
                            "type": "string",
                            "description": "정책 카테고리 필터 (선택): '반품', '환불', '교환', '배송', '결제', '주문취소', '적립금', '쿠폰', '고객센터', '불량/오배송'"
                        },
                        "limit": {
                            "type": "number",
                            "description": "최대 결과 개수 (기본: 3)"
                        }
                    },
                    "required": ["query"]
                }
            }
        }
    }
]


# ============================================
# Bedrock 임베딩 서비스
# ============================================

class BedrockEmbeddingService:
    """Bedrock Titan 임베딩 서비스"""

    def __init__(self, region_name: str = "ap-northeast-2"):
        self.bedrock = boto3.client(
            service_name='bedrock-runtime',
            region_name=region_name
        )
        self.model_id = "amazon.titan-embed-text-v2:0"
        self.max_text_length = 8192
        self.embedding_dimension = 1024  # Bedrock Titan V2 기본 차원

    def create_embedding(self, text: str) -> Optional[List[float]]:
        """텍스트를 벡터로 변환"""
        import time
        try:
            # 텍스트 길이 제한
            if len(text) > self.max_text_length:
                text = text[:self.max_text_length]

            # Bedrock API 호출 (dimensions 파라미터 제거 - 기본 1024 사용)
            body = json.dumps({
                "inputText": text
            })

            # ⏱️ 임베딩 생성 시간 측정
            embedding_start = time.time()
            response = self.bedrock.invoke_model(
                body=body,
                modelId=self.model_id,
                accept='application/json',
                contentType='application/json'
            )
            embedding_elapsed = (time.time() - embedding_start) * 1000  # ms

            response_body = json.loads(response['body'].read())
            embedding = response_body.get('embedding')

            if embedding and len(embedding) == self.embedding_dimension:
                logger.info(f"[Tools] ⏱️ 임베딩 생성 시간: {embedding_elapsed:.0f}ms ('{text[:50]}...')")
                return embedding
            else:
                logger.error(
                    f"Invalid embedding dimension: expected {self.embedding_dimension}, got {len(embedding) if embedding else 0}")
                return None

        except Exception as e:
            logger.error(f"Embedding creation failed: {e}")
            return None


# 전역 임베딩 서비스 인스턴스
embedding_service = BedrockEmbeddingService()


# ============================================
# 리뷰 키워드 동의어 사전
# ============================================

REVIEW_KEYWORD_SYNONYMS = {
    # 품질 관련
    "품질": ["품질", "퀄리티", "마감", "완성도", "제작", "만듦새"],
    "마감": ["마감", "품질", "완성도", "퀄리티", "제작"],
    "완성도": ["완성도", "품질", "마감", "퀄리티"],

    # 편안함 관련
    "편안": ["편안", "편함", "편해", "쾌적", "안락", "편의"],
    "편함": ["편함", "편안", "편해", "쾌적"],
    "착용감": ["착용감", "편안", "핏", "맞음", "피팅"],

    # 내구성 관련
    "내구성": ["내구성", "튼튼", "오래", "수명", "견고", "단단"],
    "튼튼": ["튼튼", "내구성", "견고", "단단", "강도"],

    # 디자인 관련
    "디자인": ["디자인", "스타일", "외관", "모양", "생김새", "룩"],
    "스타일": ["스타일", "디자인", "외관", "룩"],
    "예쁨": ["예쁨", "예쁜", "이쁨", "이쁜", "디자인", "외관"],

    # 가성비 관련
    "가성비": ["가성비", "가격", "저렴", "합리적", "가치", "값"],
    "저렴": ["저렴", "싼", "가성비", "가격"],

    # 사이즈 관련
    "사이즈": ["사이즈", "크기", "치수", "핏", "맞음"],
    "크기": ["크기", "사이즈", "치수"],

    # 색상 관련
    "색상": ["색상", "색", "컬러", "칼라"],
    "색": ["색", "색상", "컬러"],

    # 무게 관련
    "무게": ["무게", "무겁", "가벼", "중량"],
    "가벼": ["가벼", "가벼움", "가벼운", "무게", "경량"],
    "무겁": ["무겁", "무거움", "무거운", "무게"],

    # 용도 관련
    "등산": ["등산", "산", "트레킹", "하이킹", "산행"],
    "운동": ["운동", "스포츠", "트레이닝", "피트니스"],
    "일상": ["일상", "평상시", "데일리", "평소"],
    "출퇴근": ["출퇴근", "통근", "출근", "퇴근"],
}


def expand_keyword_with_synonyms(keyword: str) -> List[str]:
    """키워드를 동의어로 확장"""
    if not keyword:
        return []

    keyword_lower = keyword.lower().strip()

    # 동의어 사전에서 찾기
    for base_word, synonyms in REVIEW_KEYWORD_SYNONYMS.items():
        if keyword_lower in base_word or base_word in keyword_lower:
            return synonyms
        for syn in synonyms:
            if keyword_lower in syn or syn in keyword_lower:
                return synonyms

    # 동의어가 없으면 원래 키워드만 반환
    return [keyword_lower]


# ============================================
# Tool Handler 클래스
# ============================================

class ToolHandlers:
    """쇼핑몰 Tool 실행 핸들러"""

    def __init__(self, db: AsyncIOMotorDatabase, es: AsyncElasticsearch, redis_client=None, user_id: str = None, conversation_id: str = None, route_info: Dict[str, Any] = None, bedrock_client=None):
        self.db = db
        self.es = es
        self.redis_client = redis_client
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.route_info = route_info or {}  # Router LLM 결과 (category, tool, queries)
        self.bedrock_client = bedrock_client  # LLM Reranking용

        # 브랜드명 한영 매핑 (검색 정확도 개선)
        self.brand_mapping = {
            "리복": "reebok",
            "나이키": "nike",
            "아디다스": "adidas",
            "퓨마": "puma",
            "뉴발란스": "newbalance new balance",
            "컨버스": "converse",
            "반스": "vans",
            "휠라": "fila",
            "언더아머": "underarmour under armour",
            "아식스": "asics",
            "샤넬": "chanel",
            "구찌": "gucci",
            "루이비통": "louis vuitton lv",
            "프라다": "prada",
            "에르메스": "hermes",
            "버버리": "burberry",
            "삼성": "samsung",
            "엘지": "lg",
            "애플": "apple",
            "소니": "sony",
        }

    def _expand_brand_query(self, query: str) -> str:
        """브랜드명 한영 변환하여 쿼리 확장"""
        query_lower = query.lower().strip()

        # 브랜드명이 포함되어 있으면 영문명 추가
        for kor, eng in self.brand_mapping.items():
            if kor in query_lower:
                # "리복 신발" → "리복 reebok 신발"
                query = query.replace(kor, f"{kor} {eng}")
                logger.info(f"[Search] 브랜드 확장: '{query_lower}' → '{query}'")
                break

        return query

    async def search_products(
        self,
        query: str,
        category: Optional[str] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        limit: int = 40,
        exclude_keywords: Optional[List[str]] = None,
        sort: str = "popular",
    ) -> Dict[str, Any]:
        """상품 검색 Tool (일반 검색과 동일한 로직)"""
        try:
            # 브랜드명 한영 변환 (검색 정확도 개선)
            original_query = query
            query = self._expand_brand_query(query)

            logger.info(
                f"[Tool] search_products: query={query}, category={category}, exclude={exclude_keywords}")

            # 필터 구성
            filter_clauses = []

            # 가격 필터
            price_min = min_price if min_price is not None else 0
            price_max = max_price if max_price is not None else 1_000_000_000
            filter_clauses.append(
                {"range": {"numericPrice": {"gte": price_min, "lte": price_max}}})

            # 카테고리 필터 (Router가 판단한 카테고리로 필터링)
            if category:
                # Router 카테고리 → Elasticsearch 카테고리 매핑
                category_mapping = {
                    "가구/인테리어": ["가구/인테리어"],
                    "디지털/가전": ["디지털/가전"],
                    "생활/건강": ["생활/건강"],
                    "스포츠/레저": ["스포츠/레저"],
                    "식품": ["식품"],
                    "여가/생활편의": ["여가/생활편의"],
                    "출산/육아": ["출산/육아"],
                    "패션의류": ["패션의류"],
                    "패션잡화": ["패션잡화"],
                    "화장품/미용": ["화장품/미용"]
                }

                allowed_cats = category_mapping.get(category, [category])  # 매핑이 없으면 그대로 사용
                if allowed_cats:
                    filter_clauses.append({
                        "terms": {"category1": allowed_cats}
                    })
                    logger.info(f"[Tool] search_products: Category filter applied: {allowed_cats}")

            # must 쿼리 구성 (product_router.py와 동일)
            must_queries = []

            if query:
                # 짧은 쿼리(브랜드명, 짧은 상품명)는 fuzziness 제한
                query_length = len(query.replace(' ', ''))  # 공백 제외 길이

                # Fuzziness 설정: 짧은 쿼리는 정확 매칭 우선
                if query_length <= 2:
                    fuzziness = "0"  # 2글자 이하: 정확 매칭만
                    prefix_length = 0
                elif query_length <= 4:
                    fuzziness = "0"  # 4글자 이하: 정확 매칭만 (리복, 나이키 등)
                    prefix_length = 2
                else:
                    fuzziness = "1"  # 5글자 이상: 1글자 오타 허용
                    prefix_length = 2

                # 검색어의 모든 단어가 반드시 포함되어야 함 (필수 조건)
                must_queries.append({
                    "bool": {
                        "should": [
                            # 1) 정확한 매칭 (cross_fields) - 가장 높은 점수
                            {
                                "multi_match": {
                                    "query": query,
                                    "fields": [
                                        "title^10",      # 제목 정확 매칭 최우선
                                        "brand^8",       # 브랜드 정확 매칭 중요
                                        "tags^6",
                                        "category1^5",
                                        "category2^5",
                                        "category3^5",
                                        "category4^5",
                                        "title.nori^3",
                                        "summary^1"
                                    ],
                                    "operator": "and",
                                    "type": "cross_fields",
                                }
                            },
                            # 2) 오타 허용 매칭 (best_fields + fuzziness) - 낮은 점수
                            {
                                "multi_match": {
                                    "query": query,
                                    "fields": [
                                        "title.nori^2",
                                        "summary^1"
                                    ],
                                    "operator": "and",
                                    "type": "best_fields",
                                    "fuzziness": fuzziness,
                                    "prefix_length": prefix_length,
                                }
                            }
                        ],
                        "minimum_should_match": 1
                    }
                })

                # 점수 향상을 위한 추가 매칭 (선택 조건)
                must_queries.append({
                    "bool": {
                        "should": [
                            # 1. search_keyword 정확 매칭
                            {"term": {"search_keyword": {"value": query, "boost": 25}}},

                            # 2. 카테고리 정확 매칭
                            {"term": {"category1": {"value": query, "boost": 20}}},
                            {"term": {"category2": {"value": query, "boost": 20}}},
                            {"term": {"category3": {"value": query, "boost": 20}}},
                            {"term": {"category4": {"value": query, "boost": 20}}},

                            # 3. 제목 정확한 phrase 매칭
                            {"match_phrase": {
                                "title.nori": {
                                    "query": query,
                                    "boost": 15,
                                    "slop": 0,
                                }
                            }},

                            # 4. 제목에서 모든 검색어 단어 포함
                            {"match": {
                                "title.nori": {
                                    "query": query,
                                    "operator": "and",
                                    "boost": 8,
                                }
                            }},

                            # 5. 일반 텍스트 검색
                            {"multi_match": {
                                "query": query,
                                "fields": ["tags^3", "title^2", "summary^1"],
                                "type": "best_fields",
                            }},
                        ],
                        "minimum_should_match": 1
                    }
                })

            # Bool 쿼리 구성
            bool_query = {"filter": filter_clauses}
            if must_queries:
                bool_query["must"] = must_queries
            else:
                bool_query["must"] = [{"match_all": {}}]

            # Exclude 조건 추가 (must_not)
            if exclude_keywords:
                must_not_queries = []
                for keyword in exclude_keywords:
                    must_not_queries.append({
                        "multi_match": {
                            "query": keyword,
                            "fields": ["title^3", "tags^2", "category3", "summary"],
                            "type": "best_fields"
                        }
                    })
                bool_query["must_not"] = must_not_queries
                logger.info(f"[Tool] search_products: Excluding {len(exclude_keywords)} keywords")

            # 정렬 옵션 매핑 (product_router.py의 ES_SORT_MAP과 동일)
            ES_SORT_MAP = {
                "relevance": [{"_score": "desc"}, {"rank": "asc"}],
                "price-low": [{"numericPrice": "asc"}, {"_score": "desc"}, {"rank": "asc"}],
                "price-high": [{"numericPrice": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
                "rating": [{"rating": "desc"}, {"reviewCount": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
                "latest": [{"updated_at": "desc"}, {"created_at": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
                "popular": [{"reviewCount": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
            }
            
            # 정렬 옵션 가져오기 (기본값: relevance)
            es_sort = ES_SORT_MAP.get(sort, ES_SORT_MAP["relevance"])

            # function_score로 인기도 반영
            query_body = {
                "query": {
                    "function_score": {
                        "query": {"bool": bool_query},
                        "functions": [
                            # 리뷰 개수 반영
                            {"field_value_factor": {
                                "field": "reviewCount",
                                "missing": 0,
                                "factor": 0.001,
                                "modifier": "log1p"
                            }},
                            # 평점 반영
                            {"field_value_factor": {
                                "field": "rating",
                                "missing": 0,
                                "factor": 0.1
                            }},
                            # 네이버 순위 반영
                            {"script_score": {
                                "script": {
                                    "source": "10.0 / (doc['rank'].value + 1)"
                                }
                            }},
                        ],
                        "score_mode": "sum",
                        "boost_mode": "sum",
                    }
                },
                "size": min(limit, 50),
                "sort": es_sort
            }

            # Elasticsearch 실행
            response = await self.es.search(index="products", body=query_body)
            hits = response["hits"]["hits"]

            products = []
            for hit in hits:
                source = hit["_source"]

                # 가격 필드 찾기: lprice (네이버 최저가), price, numericPrice 등 시도
                price = source.get("lprice") or source.get("price") or source.get("numericPrice") or source.get("hprice") or source.get("original_price", 0)

                # 가격이 문자열인 경우 처리 (예: "12,000원")
                if isinstance(price, str):
                    import re
                    price_str = re.sub(r'[^\d]', '', price)
                    price = int(price_str) if price_str else 0

                products.append({
                    "id": str(source.get("mongoId", hit["_id"])),
                    "name": source.get("title", ""),
                    "price": price,
                    "category": source.get("category1", ""),
                    "brand": source.get("brand", ""),
                    "description": source.get("summary", "")[:100],
                    "image": source.get("image", ""),
                    "rating": source.get("rating", 0),
                    "reviewCount": source.get("reviewCount", 0)
                })

            total = response["hits"]["total"]["value"]
            logger.info(f"[Tool] search_products: found {total} products")

            # Redis에 검색 결과 저장 (번호 선택 담기용)
            if self.redis_client and self.user_id and self.conversation_id and products:
                try:
                    await self.redis_client.set_recent_search_results(
                        self.user_id,
                        self.conversation_id,
                        products
                    )
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] search_products: Redis 저장 실패: {redis_error}")

            return {
                "total": total,
                "products": products,
                "query": query
            }

        except Exception as e:
            logger.error(f"[Tool] search_products error: {e}", exc_info=True)
            return {"error": str(e), "total": 0, "products": []}

    @requires_authentication
    async def get_cart(self, user_id: str) -> Dict[str, Any]:
        """장바구니 조회 Tool"""
        try:
            logger.info(f"[Tool] get_cart: user_id={user_id}")

            # IMPORTANT: MongoDB uses "userId" (camelCase), not "user_id"
            cart = await self.db.carts.find_one({"userId": user_id})
            if not cart:
                logger.info(f"[Tool] get_cart: empty cart")
                return {"total_items": 0, "total_amount": 0, "items": []}

            items = cart.get("items", [])
            # Cart items use "priceSnapshot" not "price"
            total_amount = sum(item.get("priceSnapshot", 0)
                               * item.get("quantity", 0) for item in items)

            logger.info(
                f"[Tool] get_cart: {len(items)} items, total {total_amount}")

            # Format items for LLM readability
            formatted_items = []
            for item in items[:10]:  # 최대 10개만
                formatted_items.append({
                    "name": item.get("nameSnapshot", ""),
                    "quantity": item.get("quantity", 0),
                    "price": item.get("priceSnapshot", 0),
                    "total": item.get("priceSnapshot", 0) * item.get("quantity", 0)
                })

            return {
                "total_items": len(items),
                "total_amount": total_amount,
                "items": formatted_items
            }

        except Exception as e:
            logger.error(f"[Tool] get_cart error: {e}", exc_info=True)
            return {"error": str(e), "total_items": 0, "total_amount": 0, "items": []}

    @requires_authentication
    async def get_orders(self, user_id: str, limit: int = 5) -> Dict[str, Any]:
        """주문 내역 조회 Tool"""
        try:
            logger.info(f"[Tool] get_orders: user_id={user_id}, limit={limit}")

            cursor = self.db.orders.find({"user_id": user_id}).sort(
                "created_at", -1).limit(limit)
            orders = await cursor.to_list(length=limit)

            order_list = []
            for order in orders:
                order_list.append({
                    "order_id": str(order["_id"]),
                    "order_name": order.get("order_name"),
                    "amount": order.get("amount"),
                    "status": order.get("status"),
                    "created_at": order.get("created_at").isoformat() if order.get("created_at") else None
                })

            logger.info(f"[Tool] get_orders: found {len(order_list)} orders")

            return {"orders": order_list, "total": len(order_list)}

        except Exception as e:
            logger.error(f"[Tool] get_orders error: {e}", exc_info=True)
            return {"error": str(e), "orders": [], "total": 0}

    @requires_authentication
    async def get_wishlist(self, user_id: str) -> Dict[str, Any]:
        """찜 목록 조회 Tool"""
        try:
            logger.info(f"[Tool] get_wishlist: user_id={user_id}")

            # IMPORTANT: Each wishlist item is a separate document (not an array in a single document)
            # Use aggregation to join with products collection (same as wishlist_router.py)
            pipeline = [
                {"$match": {"user_id": ObjectId(user_id)}},
                {
                    "$lookup": {
                        "from": "products",
                        "localField": "product_id",
                        "foreignField": "_id",
                        "as": "product_info"
                    }
                },
                {"$unwind": "$product_info"},
                {"$sort": {"created_at": -1}},
                {"$limit": 10}  # 최대 10개만
            ]

            cursor = self.db.wishlists.aggregate(pipeline)
            wishlist_items = await cursor.to_list(length=10)

            if not wishlist_items:
                logger.info(f"[Tool] get_wishlist: empty wishlist")
                return {"items": [], "total": 0}

            logger.info(
                f"[Tool] get_wishlist: found {len(wishlist_items)} items")

            # Format items for LLM readability (keep original field names)
            formatted_items = []
            for item in wishlist_items:
                product = item.get("product_info", {})
                formatted_items.append({
                    "product_id": str(product.get("_id", "")),
                    "name": product.get("title", ""),
                    "price": product.get("lprice", 0),
                    "image": product.get("image", "")
                })

            return {"items": formatted_items, "total": len(wishlist_items)}

        except Exception as e:
            logger.error(f"[Tool] get_wishlist error: {e}", exc_info=True)
            return {"error": str(e), "items": [], "total": 0}

    async def multi_search_products(self, queries: List[str], main_query: str) -> Dict[str, Any]:
        """다중 상품 검색 Tool + LLM 리랭킹 (MULTISEARCH용)"""
        try:
            # 🚨 CRITICAL: Router의 queries를 우선 사용 (LLM이 재생성하는 것 방지)
            router_queries = self.route_info.get("queries")
            if router_queries:
                logger.info(f"[Tool] multi_search_products: ✅ Using Router's queries: {router_queries}")
                logger.info(f"[Tool] multi_search_products: ❌ Ignoring LLM's queries: {queries}")
                queries = router_queries  # Router의 queries로 덮어쓰기
            else:
                logger.info(f"[Tool] multi_search_products: ⚠️ No Router queries found, using LLM's queries: {queries}")

            logger.info(
                f"[Tool] multi_search_products: Final queries={queries}, main_query={main_query}")

            # Router가 판단한 카테고리 가져오기
            category = self.route_info.get("category")
            logger.info(f"[Tool] multi_search_products: Using category filter: {category}")

            results = {}
            recommended_products = []  # 각 카테고리의 LLM 1등 상품

            # 1단계: 병렬 검색 실행 (100개씩, 카테고리 필터 적용, 리뷰순 정렬)
            search_tasks = [
                self.search_products(query=query, category=category, limit=100, sort="popular")
                for query in queries[:10]
            ]
            search_results = await asyncio.gather(*search_tasks)

            # 2단계: 각 쿼리별로 LLM 리랭킹 수행
            for idx, (query, search_result) in enumerate(zip(queries[:10], search_results)):
                # 에러 체크
                if "error" in search_result:
                    logger.warning(
                        f"[Tool] multi_search_products: {query} → ERROR: {search_result['error']}")
                    results[query] = {
                        "ranked_top5": [],
                        "all_products": [],
                        "total": 0
                    }
                    continue

                all_products = search_result.get("products", [])
                logger.info(f"[Tool] multi_search_products: {query} → {len(all_products)} products found")

                # QueryEnhancer에서 exclude_keywords 가져오기
                exclude_keywords = []
                enhanced_queries = self.route_info.get("enhanced_queries", [])
                if idx < len(enhanced_queries):
                    exclude_keywords = enhanced_queries[idx].get("exclude_keywords", [])

                # 3단계: LLM 리랭킹 (100개 → Top 5)
                ranked_top5 = await self._llm_rerank_single_query(
                    query=query,
                    products=all_products,
                    main_query=main_query,
                    category=category,
                    top_k=5,
                    exclude_keywords=exclude_keywords
                )

                # 4단계: 결과 구조 구성
                results[query] = {
                    "ranked_top5": ranked_top5,
                    "all_products": all_products,
                    "total": len(all_products)
                }

                # 5단계: LLM 1등을 추천 상품으로 저장
                if ranked_top5:
                    first_product = ranked_top5[0]

                    # 디버그: 가격 확인
                    logger.info(f"[Tool] multi_search_products: first_product price field = {first_product.get('price')}")
                    logger.info(f"[Tool] multi_search_products: first_product all fields = {list(first_product.keys())}")

                    recommended_products.append({
                        "category": query,
                        "product": {
                            "id": first_product.get("id"),
                            "name": first_product.get("name"),
                            "price": first_product.get("price"),
                            "image": first_product.get("image"),
                            "brand": first_product.get("brand", ""),
                            "rating": first_product.get("rating", 0),
                            "reviewCount": first_product.get("reviewCount", 0),
                            "llm_reason": first_product.get("llm_reason", "")
                        }
                    })
                    logger.info(
                        f"[Tool] multi_search_products: Top product for {query}: '{first_product.get('name')}' with price {first_product.get('price')}")

            # Redis에 추천 상품 저장 (각 재료별 1등)
            if self.redis_client and self.user_id and self.conversation_id and recommended_products:
                try:
                    # 추천 상품만 저장 (프론트 최상단 표시용)
                    products_for_redis = [item["product"] for item in recommended_products]
                    await self.redis_client.set_recommended_products(
                        self.user_id,
                        self.conversation_id,
                        products_for_redis
                    )
                    logger.info(
                        f"[Tool] multi_search_products: Saved {len(recommended_products)} recommended products to Redis")
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] multi_search_products: Failed to save to Redis: {redis_error}")

            # Redis에 전체 검색 결과 저장 (탭별 무한 스크롤용)
            if self.redis_client and self.user_id and self.conversation_id and results:
                try:
                    # 모든 카테고리의 Top 5 상품을 하나의 리스트로 합치기 (번호 선택 담기용)
                    all_ranked_products = []
                    for query_data in results.values():
                        all_ranked_products.extend(query_data.get("ranked_top5", []))

                    if all_ranked_products:
                        await self.redis_client.set_recent_search_results(
                            self.user_id,
                            self.conversation_id,
                            all_ranked_products
                        )
                        logger.info(
                            f"[Tool] multi_search_products: Saved {len(all_ranked_products)} ranked products to Redis")
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] multi_search_products: Redis 저장 실패: {redis_error}")

            return {
                "recommended_products": recommended_products,  # 각 재료별 LLM 1등
                "results": results,  # 탭별 데이터 {"김치": {ranked_top5, all_products, total}}
                "queries": queries,
                "main_query": main_query
            }

        except Exception as e:
            logger.error(
                f"[Tool] multi_search_products error: {e}", exc_info=True)
            return {"error": str(e), "results": {}, "queries": queries}

    async def _llm_rerank_single_query(
        self,
        query: str,
        products: List[Dict[str, Any]],
        main_query: str,
        category: str,
        top_k: int = 5,
        exclude_keywords: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        LLM을 사용하여 검색 결과를 리랭킹합니다.

        Args:
            query: 개별 검색 쿼리 (예: "배추김치")
            products: 검색된 상품 리스트 (100개)
            main_query: 사용자의 원래 요청 (예: "김치찌개 재료")
            category: 카테고리 (예: "식품")
            top_k: 상위 몇 개를 선택할지 (기본 5)

        Returns:
            LLM이 선택한 top_k 상품 리스트 (llm_reason 포함)
        """
        # 🔴 리랭킹 비활성화 - 검색 결과 상위 top_k개만 반환
        logger.info(f"[LLM Rerank] DISABLED - returning top {top_k} products without reranking")
        result = products[:top_k].copy()
        for product in result:
            product["llm_reason"] = "리랭킹 비활성화됨"
        return result

        try:
            if not products:
                return []

            # 상품 수가 top_k보다 적으면 전체 반환
            if len(products) <= top_k:
                logger.info(f"[LLM Rerank] Products count ({len(products)}) <= {top_k}, returning all")
                for product in products:
                    product["llm_reason"] = "검색 결과가 적어 모두 포함"
                return products

            # LLM 리랭킹을 위한 프롬프트 구성
            product_list = []
            for idx, product in enumerate(products[:50], 1):  # 최대 50개만 LLM에 전달
                product_info = f"{idx}. {product.get('name', 'Unknown')}"
                if product.get('brand'):
                    product_info += f" ({product['brand']})"
                if product.get('price'):
                    product_info += f" - {product['price']:,}원"
                if product.get('rating'):
                    product_info += f" - 평점 {product['rating']}"
                product_list.append(product_info)

            products_text = "\n".join(product_list)

            # 카테고리별 선택 기준 힌트
            category_hints = {
                "식품": "신선도, 원산지, 브랜드 신뢰도, 가격 대비 품질을 고려하세요. 특히 요리에 적합한 재료인지 판단하세요.",
                "가구/인테리어": "디자인, 내구성, 공간 활용성, 가격을 고려하세요.",
                "디지털/가전": "성능, 기능, 브랜드 신뢰도, A/S, 가격을 고려하세요.",
                "패션의류": "스타일, 소재, 브랜드, 가격을 고려하세요.",
                "출산/육아": "안전성, 인증 여부, 연령 적합성, 실용성을 고려하세요.",
            }

            hint = category_hints.get(category, "품질, 가격, 브랜드, 사용자 평가를 고려하세요.")

            # Exclude 조건 추가
            exclude_instruction = ""
            if exclude_keywords:
                exclude_str = ", ".join(exclude_keywords)
                exclude_instruction = f"""
**중요 - 제외 조건**:
다음 키워드와 관련된 상품은 절대 선택하지 마세요: {exclude_str}
예: "손목밴드"를 제외하라면 스마트워치, 웨어러블 밴드 등은 선택하지 않습니다.
"""

            rerank_prompt = f"""
사용자의 원래 요청: "{main_query}"
현재 검색 키워드: "{query}"
카테고리: {category}
{exclude_instruction}
다음 상품 목록에서 사용자의 원래 요청 "{main_query}"에 가장 적합한 상위 {top_k}개를 선택하세요.

선택 기준: {hint}

상품 목록:
{products_text}

다음 JSON 형식으로 응답하세요:
{{
    "selected": [
        {{
            "index": 1,
            "reason": "김치찌개에 가장 적합한 신김치로, 발효도가 적절함"
        }},
        {{
            "index": 3,
            "reason": "국산 돼지고기 목살로 김치찌개에 적합한 부위"
        }}
    ]
}}

**중요 규칙**:
- 반드시 {top_k}개를 선택하세요
- index는 위 목록의 번호를 사용하세요 (1부터 시작)
- reason은 한 줄로 작성하세요 (줄바꿈 금지)
- reason에 따옴표나 특수문자는 사용하지 마세요
- 반드시 유효한 JSON 형식으로 응답하세요
"""

            # LLM 호출
            import asyncio
            response = await asyncio.to_thread(
                self.bedrock_client.client.converse,
                modelId=self.bedrock_client.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": rerank_prompt}]
                    }
                ],
                inferenceConfig={
                    "maxTokens": 500,
                    "temperature": 0,
                }
            )

            # 응답 파싱
            result_text = response['output']['message']['content'][0]['text']

            # JSON 추출 (여러 방법 시도)
            import json
            import re

            # 1. 코드 블록 제거
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            # 2. JSON 객체 추출 (정규식)
            json_match = re.search(r'\{[\s\S]*\}', result_text)
            if json_match:
                result_text = json_match.group(0)

            # 3. JSON 파싱 (여러 방법 시도)
            rerank_result = None
            try:
                rerank_result = json.loads(result_text)
            except json.JSONDecodeError as je:
                # JSON 복구 시도: 일반적인 문제 수정
                logger.warning(f"[LLM Rerank] JSON parsing failed, attempting recovery: {je}")

                # 방법 1: 마지막 불완전한 항목 제거
                try:
                    # 마지막 { 이후 내용 제거
                    last_complete = result_text.rfind('}')
                    if last_complete > 0:
                        # 배열 닫기 추가
                        cleaned = result_text[:last_complete+1]
                        if '"selected"' in cleaned and not cleaned.strip().endswith('}'):
                            cleaned += ']}'
                        rerank_result = json.loads(cleaned)
                        logger.info(f"[LLM Rerank] JSON recovery successful")
                except:
                    pass

                # 방법 2: 실패 시 fallback
                if not rerank_result:
                    raise je  # 원래 에러 발생시켜 fallback 처리

            selected_items = rerank_result.get("selected", [])

            # 선택된 상품들 추출
            ranked_products = []
            for item in selected_items[:top_k]:
                idx = item["index"] - 1  # 0-indexed로 변환
                if 0 <= idx < len(products[:50]):
                    product = products[idx].copy()
                    product["llm_reason"] = item["reason"]
                    product["llm_rank"] = len(ranked_products) + 1
                    ranked_products.append(product)

            logger.info(f"[LLM Rerank] Selected {len(ranked_products)} products for '{query}'")
            return ranked_products

        except Exception as e:
            logger.error(f"[LLM Rerank] Error: {e}", exc_info=True)
            # 에러 시 원본의 상위 top_k개 반환
            logger.info(f"[LLM Rerank] Falling back to first {top_k} products")
            fallback = products[:top_k].copy()
            for product in fallback:
                product["llm_reason"] = "리랭킹 실패로 기본 순위 사용"
            return fallback

    @requires_authentication
    async def search_orders_by_product(
        self,
        user_id: str,
        product_keyword: Optional[str] = None,
        days_ago: Optional[int] = None,
        year: Optional[int] = None,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        limit: int = 5
    ) -> Dict[str, Any]:
        """주문 검색 Tool (상품명, 연도, 가격 필터 지원)"""
        try:
            logger.info(
                f"[Tool] search_orders_by_product: user_id={user_id}, keyword={product_keyword}, days_ago={days_ago}, year={year}, min_price={min_price}, max_price={max_price}")

            # 날짜 필터 구성
            query_filter = {"user_id": user_id}

            # year와 days_ago는 함께 사용할 수 없음 (year 우선)
            if year:
                # 특정 연도 필터링
                year_start = datetime(year, 1, 1)
                year_end = datetime(year + 1, 1, 1)
                query_filter["created_at"] = {
                    "$gte": year_start, "$lt": year_end}
            elif days_ago:
                # 여유를 두고 +10일 더 검색 (경계 케이스 대비)
                cutoff_date = datetime.now() - timedelta(days=days_ago + 10)
                query_filter["created_at"] = {"$gte": cutoff_date}

            # 가격 필터 구성
            if min_price is not None or max_price is not None:
                price_filter = {}
                if min_price is not None:
                    price_filter["$gte"] = min_price
                if max_price is not None:
                    price_filter["$lte"] = max_price
                if price_filter:
                    query_filter["amount"] = price_filter

            # 모든 주문 조회
            cursor = self.db.orders.find(query_filter).sort("created_at", -1)
            all_orders = await cursor.to_list(length=100)

            # 상품명으로 필터링 (product_keyword가 있는 경우에만)
            matching_orders = []

            for order in all_orders:
                # product_keyword가 없으면 모든 주문 매칭
                if not product_keyword:
                    # 첫 번째 item을 matched_item으로 사용
                    items = order.get("items", [])
                    if items:
                        matching_orders.append({
                            "order_id": order.get("order_id"),
                            "order_name": order.get("order_name"),
                            "amount": order.get("amount"),
                            "status": order.get("status"),
                            "created_at": order.get("created_at").isoformat() if order.get("created_at") else None,
                            "matched_item": {
                                "product_id": items[0].get("product_id"),
                                "product_name": items[0].get("product_name"),
                                "quantity": items[0].get("quantity"),
                                "price": items[0].get("price"),
                                "image_url": items[0].get("image_url")
                            }
                        })
                else:
                    # items 배열에서 상품명 검색 (OR 연산 지원)
                    # product_keyword가 "파스타 OR 스파게티" 형태일 수 있음
                    keywords = [kw.strip().lower()
                                for kw in product_keyword.split(" OR ")]

                    for item in order.get("items", []):
                        product_name = item.get("product_name", "").lower()

                        # 여러 키워드 중 하나라도 매칭되면 성공
                        if any(kw in product_name for kw in keywords):
                            matching_orders.append({
                                "order_id": order.get("order_id"),
                                "order_name": order.get("order_name"),
                                "amount": order.get("amount"),
                                "status": order.get("status"),
                                "created_at": order.get("created_at").isoformat() if order.get("created_at") else None,
                                "matched_item": {
                                    "product_id": item.get("product_id"),
                                    "product_name": item.get("product_name"),
                                    "quantity": item.get("quantity"),
                                    "price": item.get("price"),
                                    "image_url": item.get("image_url")
                                }
                            })

                if len(matching_orders) >= limit:
                    break

            logger.info(
                f"[Tool] search_orders_by_product: found {len(matching_orders)} matching orders")

            # 세션 컨텍스트에 최근 조회한 주문 저장
            if matching_orders and self.redis_client and self.conversation_id:
                try:
                    await self.redis_client.set_session_context(
                        user_id,
                        self.conversation_id,
                        "recent_orders",
                        {
                            "orders": matching_orders[:limit],
                            "keyword": product_keyword,
                            "searched_at": datetime.now().isoformat()
                        }
                    )
                    logger.info(f"[Tool] 최근 조회 주문 세션에 저장: {len(matching_orders[:limit])}개")
                except Exception as e:
                    logger.warning(f"[Tool] 세션 컨텍스트 저장 실패 (무시): {e}")

            return {
                "orders": matching_orders[:limit],
                "total": len(matching_orders),
                "keyword": product_keyword or "",
                "year_searched": year,
                "days_searched": days_ago,
                "price_range": {"min": min_price, "max": max_price} if min_price or max_price else None
            }

        except Exception as e:
            logger.error(
                f"[Tool] search_orders_by_product error: {e}", exc_info=True)
            return {"error": str(e), "orders": [], "total": 0}

    @requires_authentication
    async def add_to_cart(
        self,
        user_id: str,
        product_id: str,
        quantity: int = 1,
        price: Optional[int] = None,
        product_name: Optional[str] = None,
        image_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """장바구니에 상품 추가 Tool"""
        try:
            logger.info(
                f"[Tool] add_to_cart: user_id={user_id}, product_id={product_id}, quantity={quantity}, price={price}")

            # 상품 정보 조회 (MongoDB에서) - product_id로 항상 조회
            try:
                product_obj_id = ObjectId(product_id)
            except:
                return {"error": "잘못된 상품 ID입니다.", "success": False}

            product = await self.db.products.find_one({"_id": product_obj_id})
            if not product:
                return {"error": "상품을 찾을 수 없습니다.", "success": False}

            # 디버그: 상품의 모든 필드 확인
            logger.info(f"[Tool] add_to_cart: Product data for {product_id}:")
            logger.info(f"  Available fields: {list(product.keys())[:20]}")  # 처음 20개 필드명

            # 가격 관련 필드 모두 출력
            price_fields = {}
            for key in product.keys():
                if 'price' in key.lower() or 'Price' in key or key in ['lprice', 'hprice', 'cost', 'amount']:
                    price_fields[key] = product.get(key)
            logger.info(f"  Price-related fields: {price_fields}")

            # DB에서 조회한 정보 사용 (파라미터는 무시)
            # lprice (네이버 최저가), price, numericPrice 등 여러 필드 시도
            final_price = product.get("lprice") or product.get("price") or product.get("numericPrice") or product.get("hprice") or product.get("original_price", 0)

            # price가 문자열인 경우 (예: "12,000원") 숫자로 변환
            if isinstance(final_price, str):
                # "12,000원" -> 12000
                import re
                price_str = re.sub(r'[^\d]', '', final_price)
                final_price = int(price_str) if price_str else 0

            final_name = product.get("title", "")
            final_image = product.get("image", "")

            # 장바구니 조회 또는 생성
            cart = await self.db.carts.find_one({"userId": user_id})

            # 새로운 아이템
            import uuid
            new_item = {
                "_id": str(uuid.uuid4()),
                "productId": product_id,
                "quantity": quantity,
                "selectedColor": None,
                "selectedSize": None,
                "priceSnapshot": final_price,
                "nameSnapshot": final_name,
                "imageSnapshot": final_image
            }

            if not cart:
                # 장바구니 생성
                await self.db.carts.insert_one({
                    "userId": user_id,
                    "items": [new_item],
                    "updatedAt": datetime.now()
                })
            else:
                # 기존 장바구니에 추가
                items = cart.get("items", [])
                # 동일 상품이 있는지 확인
                found_item = None
                found_index = -1
                for i, item in enumerate(items):
                    if item.get("productId") == product_id:
                        found_item = item
                        found_index = i
                        break

                if found_item:
                    # 동일 상품이 있으면 수량 증가 후 맨 위로 이동
                    found_item["quantity"] += quantity
                    items.pop(found_index)
                    items.insert(0, found_item)
                else:
                    # 최근에 추가된 아이템이 위에 오도록 맨 앞에 추가
                    items.insert(0, new_item)

                await self.db.carts.update_one(
                    {"userId": user_id},
                    {
                        "$set": {
                            "items": items,
                            "updatedAt": datetime.now()
                        }
                    }
                )

            logger.info(
                f"[Tool] add_to_cart: successfully added {quantity}x {final_name[:30]}")

            return {
                "success": True,
                "product_name": final_name,
                "quantity": quantity,
                "price": final_price,
                "message": f"{final_name} {quantity}개를 장바구니에 담았습니다."
            }

        except Exception as e:
            logger.error(f"[Tool] add_to_cart error: {e}", exc_info=True)
            return {"error": str(e), "success": False}

    @requires_authentication
    async def add_multiple_to_cart(
        self,
        user_id: str,
        products: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """여러 상품을 한번에 장바구니에 추가 Tool"""
        try:
            logger.info(
                f"[Tool] add_multiple_to_cart: user_id={user_id}, count={len(products)}")

            success_count = 0
            failed_count = 0
            added_products = []

            for product_data in products:
                product_id = product_data.get("product_id")
                quantity = product_data.get("quantity", 1)
                price = product_data.get("price")
                product_name = product_data.get(
                    "product_name") or product_data.get("name")
                image_url = product_data.get(
                    "image_url") or product_data.get("image")

                logger.info(
                    f"[Tool] add_multiple_to_cart: Processing product {product_name} (ID: {product_id}, Price: {price})")

                if not product_id:
                    failed_count += 1
                    continue

                # add_to_cart 재사용 (가격, 이름, 이미지 정보 전달)
                result = await self.add_to_cart(
                    user_id=user_id,
                    product_id=product_id,
                    quantity=quantity,
                    price=price,
                    product_name=product_name,
                    image_url=image_url
                )

                if result.get("success"):
                    success_count += 1
                    added_products.append(result.get("product_name", "상품"))
                else:
                    failed_count += 1

            logger.info(
                f"[Tool] add_multiple_to_cart: success={success_count}, failed={failed_count}")

            if success_count == 0:
                return {
                    "success": False,
                    "error": "장바구니에 추가할 수 있는 상품이 없습니다.",
                    "success_count": 0,
                    "failed_count": failed_count
                }

            # 성공 메시지 생성
            if failed_count == 0:
                message = f"{success_count}개 상품을 장바구니에 담았습니다."
            else:
                message = f"{success_count}개 상품을 장바구니에 담았습니다. ({failed_count}개 실패)"

            return {
                "success": True,
                "message": message,
                "success_count": success_count,
                "failed_count": failed_count,
                "added_products": added_products[:5]  # 최대 5개만 표시
            }

        except Exception as e:
            logger.error(
                f"[Tool] add_multiple_to_cart error: {e}", exc_info=True)
            return {"error": str(e), "success": False, "success_count": 0, "failed_count": len(products)}

    @requires_authentication
    async def add_recommended_to_cart(self, user_id: str) -> Dict[str, Any]:
        """최근 multi_search로 찾은 추천 상품들을 장바구니에 담기 Tool"""
        try:
            logger.info(f"[Tool] add_recommended_to_cart: user_id={user_id}")

            # Redis에서 추천 상품 조회
            if not self.redis_client or not self.conversation_id:
                return {
                    "success": False,
                    "error": "추천 상품 정보를 찾을 수 없습니다. 먼저 상품 검색을 해주세요."
                }

            recommended_products = await self.redis_client.get_recommended_products(
                user_id,
                self.conversation_id
            )

            if not recommended_products:
                return {
                    "success": False,
                    "error": "저장된 추천 상품이 없습니다. 먼저 '김치찌개 재료 찾아줘' 같은 검색을 해주세요."
                }

            logger.info(
                f"[Tool] add_recommended_to_cart: Found {len(recommended_products)} recommended products")
            for p in recommended_products:
                logger.info(
                    f"[Tool] add_recommended_to_cart: Product {p.get('name')} - Price: {p.get('price')}")

            # add_multiple_to_cart 재사용 (가격, 이름, 이미지 정보 포함)
            products_to_add = [
                {
                    "product_id": p.get("id") or p.get("product_id"),  # Redis 저장 시 "id" 사용
                    "quantity": 1,
                    "price": p.get("price"),
                    "name": p.get("name"),
                    "image": p.get("image")
                }
                for p in recommended_products
            ]

            result = await self.add_multiple_to_cart(user_id=user_id, products=products_to_add)

            return result

        except Exception as e:
            logger.error(
                f"[Tool] add_recommended_to_cart error: {e}", exc_info=True)
            return {"error": str(e), "success": False}

    @requires_authentication
    async def get_order_detail(self, user_id: str, order_id: str) -> Dict[str, Any]:
        """주문 상세 조회 Tool (배송 현황 포함)"""
        try:
            logger.info(
                f"[Tool] get_order_detail: user_id={user_id}, order_id={order_id}")

            # 본인 주문만 조회
            order = await self.db.orders.find_one({
                "order_id": order_id,
                "user_id": user_id
            })

            if not order:
                logger.warning(f"[Tool] get_order_detail: order not found")
                return {
                    "error": "주문을 찾을 수 없습니다.",
                    "order": None
                }

            # 배송 상태 매핑 (한글)
            status_map = {
                "PAID": "결제 완료",
                "PREPARING": "상품 준비중",
                "SHIPPING": "배송중",
                "DELIVERED": "배송 완료",
                "CANCELED": "주문 취소"
            }

            order_detail = {
                "order_id": order.get("order_id"),
                "order_name": order.get("order_name"),
                "amount": order.get("amount"),
                "status": order.get("status"),
                "status_text": status_map.get(order.get("status"), order.get("status")),
                "payment_method": order.get("payment_method"),
                "approved_at": order.get("approved_at"),
                "created_at": order.get("created_at").isoformat() if order.get("created_at") else None,
                "items": order.get("items", [])
            }

            logger.info(
                f"[Tool] get_order_detail: order found, status={order.get('status')}")

            return {
                "order": order_detail,
                "success": True
            }

        except Exception as e:
            logger.error(f"[Tool] get_order_detail error: {e}", exc_info=True)
            return {"error": str(e), "order": None}

    @requires_authentication
    async def get_recently_viewed(self, user_id: str, limit: int = 10) -> Dict[str, Any]:
        """최근 본 상품 조회 Tool"""
        try:
            logger.info(
                f"[Tool] get_recently_viewed: user_id={user_id}, limit={limit}")

            # 사용자 정보 조회
            user = await self.db.users.find_one({"_id": ObjectId(user_id)})
            if not user:
                logger.warning(f"[Tool] get_recently_viewed: user not found")
                return {"items": [], "total": 0}

            recently_viewed = user.get("recentlyViewed", [])
            if not recently_viewed:
                logger.info(
                    f"[Tool] get_recently_viewed: no recently viewed products")
                return {"items": [], "total": 0}

            # viewedAt 기준 내림차순 정렬 (최신순)
            recently_viewed.sort(key=lambda x: x.get(
                "viewedAt", datetime.min), reverse=True)

            # limit 적용
            recently_viewed = recently_viewed[:limit]

            # 상품 ID 목록 추출
            product_ids = []
            for entry in recently_viewed:
                try:
                    product_ids.append(ObjectId(entry.get("productId")))
                except:
                    logger.warning(
                        f"[Tool] get_recently_viewed: invalid product ID {entry.get('productId')}")
                    continue

            # MongoDB에서 상품 정보 조회
            products = await self.db.products.find({"_id": {"$in": product_ids}}).to_list(length=limit)

            # product_id를 키로 하는 딕셔너리 생성 (빠른 조회)
            product_dict = {str(p["_id"]): p for p in products}

            # 결과 포맷팅 (viewedAt 순서 유지)
            formatted_items = []
            for entry in recently_viewed:
                product_id = entry.get("productId")
                product = product_dict.get(product_id)

                if product:
                    formatted_items.append({
                        "product_id": product_id,
                        "name": product.get("title", ""),
                        "price": product.get("numericPrice", 0),
                        "category": product.get("category1", ""),
                        "brand": product.get("brand", ""),
                        "image": product.get("image", ""),
                        "rating": product.get("rating", 0),
                        "reviewCount": product.get("reviewCount", 0),
                        "viewed_at": entry.get("viewedAt").isoformat() if entry.get("viewedAt") else None
                    })

            logger.info(
                f"[Tool] get_recently_viewed: found {len(formatted_items)} products")

            return {
                "items": formatted_items,
                "total": len(formatted_items)
            }

        except Exception as e:
            logger.error(
                f"[Tool] get_recently_viewed error: {e}", exc_info=True)
            return {"error": str(e), "items": [], "total": 0}

    async def semantic_search(
        self,
        query: str,
        category: Optional[str] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        limit: int = 10,
        exclude_keywords: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """의미 기반 검색 Tool (벡터 검색)"""
        try:
            logger.info(
                f"[Tool] semantic_search: query={query}, category={category}, exclude={exclude_keywords}")

            # 1. 쿼리 텍스트 임베딩 생성
            query_embedding = await run_in_threadpool(
                lambda: embedding_service.create_embedding(query)
            )

            if not query_embedding:
                logger.error(
                    "[Tool] semantic_search: embedding generation failed")
                return {
                    "error": "임베딩 생성에 실패했습니다.",
                    "items": [],
                    "total": 0
                }

            # 2. 필터 구성
            filters = []

            if category:
                filters.append({
                    "term": {"category_path": category}
                })

            if min_price is not None or max_price is not None:
                price_filter = {"range": {"price": {}}}
                if min_price is not None:
                    price_filter["range"]["price"]["gte"] = min_price
                if max_price is not None:
                    price_filter["range"]["price"]["lte"] = max_price
                filters.append(price_filter)

            # Exclude 조건 구성 (must_not)
            must_not_queries = []
            if exclude_keywords:
                for keyword in exclude_keywords:
                    must_not_queries.append({
                        "multi_match": {
                            "query": keyword,
                            "fields": ["title", "tags", "category3", "summary"]
                        }
                    })
                logger.info(f"[Tool] semantic_search: Excluding {len(exclude_keywords)} keywords")

            # 3. KNN 벡터 검색 쿼리 구성
            knn_query = {
                "field": "embedding",
                "query_vector": query_embedding,
                "k": min(limit * 2, 100),  # 후보는 더 많이
                "num_candidates": min(limit * 4, 200)
            }

            # Bool filter 구성 (filter + must_not)
            if filters or must_not_queries:
                bool_filter = {}
                if filters:
                    bool_filter["filter"] = filters
                if must_not_queries:
                    bool_filter["must_not"] = must_not_queries
                knn_query["filter"] = {"bool": bool_filter}

            # 4. Elasticsearch 검색 실행
            search_body = {
                "knn": knn_query,
                "_source": [
                    "product_id", "title", "brand", "numericPrice",
                    "rating", "reviewCount", "image",
                    "category1", "summary"
                ],
                "size": limit
            }

            # Elasticsearch 검색
            result = await self.es.search(
                index="products",
                body=search_body
            )

            # 5. 결과 포맷팅
            items = []
            for hit in result["hits"]["hits"]:
                source = hit["_source"]
                items.append({
                    "product_id": source.get("mongoId", hit.get("_id", "")),
                    "name": source.get("title", ""),
                    "price": source.get("numericPrice", 0),
                    "category": source.get("category1", ""),
                    "brand": source.get("brand", ""),
                    "image": source.get("image", ""),
                    "rating": source.get("rating", 0),
                    "reviewCount": source.get("reviewCount", 0),
                    "similarity": hit.get("_score", 0)  # 유사도 점수
                })

            logger.info(f"[Tool] semantic_search: found {len(items)} products")

            # Redis에 검색 결과 저장 (번호 선택 담기용)
            if self.redis_client and self.user_id and self.conversation_id and items:
                try:
                    # items의 필드명을 products 형식에 맞게 변환
                    products_for_redis = []
                    for item in items:
                        products_for_redis.append({
                            "id": item.get("product_id"),
                            "name": item.get("name"),
                            "price": item.get("price"),
                            "category": item.get("category"),
                            "brand": item.get("brand"),
                            "image": item.get("image"),
                            "rating": item.get("rating"),
                            "reviewCount": item.get("reviewCount")
                        })
                    await self.redis_client.set_recent_search_results(
                        self.user_id,
                        self.conversation_id,
                        products_for_redis
                    )
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] semantic_search: Redis 저장 실패: {redis_error}")

            return {
                "items": items,
                "total": len(items),
                "search_type": "semantic"
            }

        except Exception as e:
            logger.error(f"[Tool] semantic_search error: {e}", exc_info=True)
            return {"error": str(e), "items": [], "total": 0}

    @requires_authentication
    async def add_from_recent_search(
        self,
        user_id: str,
        indices: List[int]
    ) -> Dict[str, Any]:
        """최근 검색 결과에서 인덱스로 상품 선택해서 장바구니에 담기 Tool"""
        try:
            logger.info(
                f"[Tool] add_from_recent_search: user_id={user_id}, indices={indices}")

            # 1. Redis에서 최근 검색 결과 조회
            if not self.redis_client or not self.conversation_id:
                return {
                    "success": False,
                    "error": "검색 결과 정보를 찾을 수 없습니다. 먼저 상품 검색을 해주세요."
                }

            recent_products = await self.redis_client.get_recent_search_results(
                user_id,
                self.conversation_id
            )

            if not recent_products:
                return {
                    "success": False,
                    "error": "저장된 검색 결과가 없습니다. 먼저 상품을 검색해주세요."
                }

            logger.info(
                f"[Tool] add_from_recent_search: Found {len(recent_products)} products in Redis")

            # 2. 인덱스 유효성 검증 및 상품 추출
            products_to_add = []
            invalid_indices = []

            for idx in indices:
                if 0 <= idx < len(recent_products):
                    product = recent_products[idx]
                    products_to_add.append({
                        "product_id": product.get("id"),
                        "quantity": 1,
                        "price": product.get("price"),
                        "name": product.get("name"),
                        "image": product.get("image")
                    })
                    logger.info(
                        f"[Tool] add_from_recent_search: Selected [{idx}] {product.get('name')}")
                else:
                    invalid_indices.append(idx)
                    logger.warning(
                        f"[Tool] add_from_recent_search: Invalid index {idx} (max: {len(recent_products)-1})")

            if not products_to_add:
                if invalid_indices:
                    return {
                        "success": False,
                        "error": f"잘못된 번호입니다. 1번부터 {len(recent_products)}번까지 선택 가능합니다."
                    }
                return {
                    "success": False,
                    "error": "선택된 상품이 없습니다."
                }

            # 3. add_multiple_to_cart 호출
            result = await self.add_multiple_to_cart(user_id=user_id, products=products_to_add)

            # 4. 결과에 경고 추가 (일부 인덱스가 유효하지 않은 경우)
            if invalid_indices and result.get("success"):
                result["warning"] = f"일부 번호가 유효하지 않아 제외되었습니다: {invalid_indices}"

            return result

        except Exception as e:
            logger.error(
                f"[Tool] add_from_recent_search error: {e}", exc_info=True)
            return {"error": str(e), "success": False}

    @requires_authentication
    async def cancel_order(
        self,
        user_id: str,
        order_id: str,
        reason: str,
        reason_detail: Optional[str] = None
    ) -> Dict[str, Any]:
        """주문 취소 신청 Tool"""
        try:
            logger.info(
                f"[Tool] cancel_order: user_id={user_id}, order_id={order_id}, reason={reason}")

            # 주문 조회
            order = await self.db.orders.find_one({
                "order_id": order_id,
                "user_id": user_id
            })

            if not order:
                logger.warning(f"[Tool] cancel_order: order not found")
                return {
                    "success": False,
                    "error": "주문을 찾을 수 없습니다."
                }

            # 주문 상태 확인
            order_status = order.get("status", "").upper()

            # 취소 불가 상태
            if order_status in ["COMPLETED", "CANCELED"]:
                return {
                    "success": False,
                    "error": "이미 배송이 완료되었거나 취소된 주문입니다."
                }

            # 날짜 기반 취소 제한
            approved_at = order.get("approved_at")
            if approved_at:
                if isinstance(approved_at, str):
                    try:
                        approved_at = datetime.fromisoformat(
                            approved_at.replace('Z', '+00:00'))
                    except:
                        approved_at = datetime.now(timezone.utc)
                elif not approved_at.tzinfo:
                    approved_at = approved_at.replace(tzinfo=timezone.utc)

                hours_passed = (datetime.now(timezone.utc) -
                                approved_at).total_seconds() / 3600

                # SHIPPING 상태는 24시간 이내만 취소 가능
                if order_status == "SHIPPING" and hours_passed > 24:
                    return {
                        "success": False,
                        "error": "배송이 시작되어 취소할 수 없습니다. 반품을 이용해주세요."
                    }

                # PAID 상태는 48시간 이내만 취소 가능
                if order_status == "PAID" and hours_passed > 48:
                    return {
                        "success": False,
                        "error": "주문 후 48시간이 지나 취소할 수 없습니다. 반품을 이용해주세요."
                    }

            # 이미 클레임이 있는지 확인
            existing_claim = await self.db.claims.find_one({
                "order_id": order_id,
                "type": "cancel",
                "status": {"$in": ["pending", "approved"]}
            })

            if existing_claim:
                return {
                    "success": False,
                    "error": "이미 취소 신청된 주문입니다."
                }

            # 판매자 ID 추출
            items = order.get("items", [])
            if not items:
                return {
                    "success": False,
                    "error": "주문 상품 정보가 없습니다."
                }

            seller_id = items[0].get("sellerId") or items[0].get("seller_id")

            # claim_id 생성
            import random
            now = datetime.now()
            date_str = now.strftime("%Y%m%d")
            random_str = str(random.randint(1000, 9999))
            claim_id = f"CL-{date_str}-{random_str}"

            # 클레임 데이터 생성
            claim_data = {
                "claim_id": claim_id,
                "type": "cancel",
                "order_id": order_id,
                "user_id": user_id,
                "seller_id": seller_id,
                "items": [
                    {
                        "product_id": item.get("product_id", ""),
                        "product_name": item.get("product_name", ""),
                        "quantity": item.get("quantity", 1),
                        "price": item.get("price", 0),
                        "image_url": item.get("image_url"),
                        "selected_color": item.get("selected_color"),
                        "selected_size": item.get("selected_size"),
                    }
                    for item in items
                ],
                "reason": reason,
                "reason_detail": reason_detail,
                "images": [],
                "status": "pending",
                "refund_amount": order.get("amount", 0),
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }

            # DB 저장
            await self.db.claims.insert_one(claim_data)

            logger.info(
                f"[Tool] cancel_order: success - Claim ID: {claim_id}")

            # reason 한글 변환
            reason_map = {
                "change_mind": "단순변심",
                "duplicate_order": "중복주문",
                "wrong_product": "잘못된 상품 주문",
                "other": "기타"
            }

            return {
                "success": True,
                "claim_id": claim_id,
                "order_id": order_id,
                "order_name": order.get("order_name", ""),
                "reason": reason_map.get(reason, reason),
                "reason_detail": reason_detail,
                "refund_amount": order.get("amount", 0),
                "message": f"주문 취소 신청이 완료되었습니다. (접수번호: {claim_id})"
            }

        except Exception as e:
            logger.error(f"[Tool] cancel_order error: {e}", exc_info=True)
            return {"error": str(e), "success": False}

    @requires_authentication
    async def request_return(
        self,
        user_id: str,
        order_id: str,
        reason: str,
        product_keywords: Optional[List[str]] = None,
        reason_detail: Optional[str] = None
    ) -> Dict[str, Any]:
        """반품 신청 Tool"""
        try:
            logger.info(
                f"[Tool] request_return: user_id={user_id}, order_id={order_id}, reason={reason}")
            logger.info(f"[Tool] request_return: product_keywords={product_keywords}")

            # 주문 조회
            order = await self.db.orders.find_one({
                "order_id": order_id,
                "user_id": user_id
            })

            if not order:
                logger.warning(f"[Tool] request_return: order not found")
                return {
                    "success": False,
                    "error": "주문을 찾을 수 없습니다."
                }

            # 주문 상태 확인
            order_status = order.get("status", "").upper()

            # 반품 불가 상태
            if order_status in ["PENDING", "READY", "CANCELED"]:
                return {
                    "success": False,
                    "error": "배송이 시작되지 않았거나 취소된 주문은 반품할 수 없습니다."
                }

            # 날짜 기반 반품 가능 여부 확인
            approved_at = order.get("approved_at")
            if approved_at:
                if isinstance(approved_at, str):
                    try:
                        approved_at = datetime.fromisoformat(
                            approved_at.replace('Z', '+00:00'))
                    except:
                        approved_at = datetime.now(timezone.utc)
                elif not approved_at.tzinfo:
                    approved_at = approved_at.replace(tzinfo=timezone.utc)

                days_passed = (datetime.now(timezone.utc) - approved_at).days

                # 최소 배송 기간 체크 (2일 이상 경과해야 반품 가능)
                if days_passed < 2:
                    return {
                        "success": False,
                        "error": "배송 중인 주문입니다. 배송 완료까지 기다려주세요."
                    }

                # 반품 기간 체크 (배송 완료 후 7일, 총 11일 이내)
                if days_passed > 11:
                    return {
                        "success": False,
                        "error": "반품 가능 기간(배송 완료 후 7일)이 지났습니다."
                    }

            # 이미 클레임이 있는지 확인
            existing_claim = await self.db.claims.find_one({
                "order_id": order_id,
                "type": "return",
                "status": {"$in": ["pending", "approved"]}
            })

            if existing_claim:
                return {
                    "success": False,
                    "error": "이미 반품 신청된 주문입니다."
                }

            # 판매자 ID 추출
            order_items = order.get("items", [])
            if not order_items:
                return {
                    "success": False,
                    "error": "주문 상품 정보가 없습니다."
                }

            seller_id = order_items[0].get(
                "sellerId") or order_items[0].get("seller_id")

            # claim_id 생성
            import random
            now = datetime.now()
            date_str = now.strftime("%Y%m%d")
            random_str = str(random.randint(1000, 9999))
            claim_id = f"CL-{date_str}-{random_str}"

            # 실제 order에서 product_keywords로 items 찾기
            formatted_items = []

            if not product_keywords or len(product_keywords) == 0:
                # 키워드가 없으면 주문의 모든 상품 반품
                logger.info(f"[Tool] request_return: No keywords provided, returning all items")
                for item in order_items:
                    formatted_items.append({
                        "product_id": item.get("product_id", ""),
                        "product_name": item.get("product_name", ""),
                        "quantity": item.get("quantity", 1),
                        "price": item.get("price", 0),
                        "image_url": item.get("image_url"),
                        "selected_color": item.get("selected_color"),
                        "selected_size": item.get("selected_size"),
                    })
            else:
                # 키워드로 상품 필터링
                logger.info(f"[Tool] request_return: Filtering items by keywords: {product_keywords}")
                for item in order_items:
                    product_name = item.get("product_name", "").lower()
                    # 키워드 중 하나라도 상품명에 포함되면 매칭
                    if any(keyword.lower() in product_name for keyword in product_keywords):
                        formatted_items.append({
                            "product_id": item.get("product_id", ""),
                            "product_name": item.get("product_name", ""),
                            "quantity": item.get("quantity", 1),
                            "price": item.get("price", 0),
                            "image_url": item.get("image_url"),
                            "selected_color": item.get("selected_color"),
                            "selected_size": item.get("selected_size"),
                        })

            if not formatted_items:
                if product_keywords:
                    logger.warning(f"[Tool] request_return: No items matched keywords: {product_keywords}")
                    return {
                        "success": False,
                        "error": f"주문에서 '{', '.join(product_keywords)}' 키워드와 일치하는 상품을 찾을 수 없습니다."
                    }
                else:
                    return {
                        "success": False,
                        "error": "주문에 반품할 상품이 없습니다."
                    }

            logger.info(f"[Tool] request_return: Found {len(formatted_items)} items to return")

            # 반품 금액 계산 (실제 order의 데이터 사용)
            refund_amount = sum(item.get("price", 0) *
                                item.get("quantity", 1) for item in formatted_items)

            # 클레임 데이터 생성
            claim_data = {
                "claim_id": claim_id,
                "type": "return",
                "order_id": order_id,
                "user_id": user_id,
                "seller_id": seller_id,
                "items": formatted_items,
                "reason": reason,
                "reason_detail": reason_detail,
                "images": [],
                "status": "pending",
                "refund_amount": refund_amount,
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }

            # DB 저장
            await self.db.claims.insert_one(claim_data)

            logger.info(
                f"[Tool] request_return: success - Claim ID: {claim_id}")

            # 백그라운드에서 LLM 분석 시작 (비동기, 응답 대기 안함)
            asyncio.create_task(
                self.analyze_return_reason_with_llm(claim_id, reason, reason_detail)
            )
            logger.info(f"[Tool] request_return: LLM analysis task created for {claim_id}")

            # reason 한글 변환
            reason_map = {
                "defective": "불량/하자",
                "wrong_product": "다른 상품 배송",
                "not_as_described": "상품 설명과 다름",
                "change_mind": "단순변심",
                "other": "기타"
            }

            # 반품 상품 이름 목록
            product_names = [item.get("product_name", "")
                             for item in formatted_items]

            return {
                "success": True,
                "claim_id": claim_id,
                "order_id": order_id,
                "order_name": order.get("order_name", ""),
                "products": product_names,
                "reason": reason_map.get(reason, reason),
                "reason_detail": reason_detail,
                "refund_amount": refund_amount,
                "message": f"반품 신청이 완료되었습니다. (접수번호: {claim_id})"
            }

        except Exception as e:
            logger.error(f"[Tool] request_return error: {e}", exc_info=True)
            return {"error": str(e), "success": False}

    async def analyze_return_reason_with_llm(
        self,
        claim_id: str,
        reason: str,
        reason_detail: Optional[str] = None
    ):
        """
        백그라운드에서 LLM으로 반품 사유를 분석하고 DB 업데이트
        비동기로 실행되며 사용자 응답에는 영향을 주지 않음
        """
        try:
            logger.info(f"[LLM Analysis] Starting analysis for claim {claim_id}")

            # 한글 매핑
            reason_kr_map = {
                "defective": "불량/하자",
                "wrong_product": "다른 상품 배송",
                "not_as_described": "상품 설명과 다름",
                "change_mind": "단순변심",
                "other": "기타"
            }

            # reason_detail이 없으면 기본값 사용
            if not reason_detail or len(reason_detail.strip()) < 3:
                reason_detail = reason_kr_map.get(reason, reason)
                logger.info(f"[LLM Analysis] Using default reason_detail: {reason_detail}")

            # LLM 분석 프롬프트
            analysis_prompt = f"""다음 반품 사유를 분석하여 JSON 형식으로 응답해주세요.

**사용자가 선택한 카테고리**: {reason_kr_map.get(reason, reason)}
**상세 사유**: {reason_detail}

다음 정보를 추출하세요:

1. **category**: 세분화된 카테고리 (다음 중 하나만 선택)
   - defective_quality: 불량/품질 하자
   - defective_damage: 파손/배송 중 손상
   - wrong_product: 오배송 (다른 상품)
   - wrong_option: 옵션 오배송 (색상/사이즈 등)
   - not_as_described: 상품 설명과 다름
   - missing_parts: 구성품 누락
   - change_mind: 단순변심
   - wrong_size: 사이즈 불만족
   - wrong_color: 색상 불만족
   - duplicate_order: 중복 주문
   - delivery_delay: 배송 지연
   - other: 기타

2. **category_kr**: 카테고리 한글명

3. **seller_fault**: 판매자 책임 여부 (true/false)
   - 불량, 파손, 오배송, 누락 등은 true
   - 단순변심, 사이즈 불만 등은 false

4. **sentiment**: 고객 감정 (다음 중 하나)
   - angry: 화남, 불만 강함
   - disappointed: 실망, 불만 보통
   - neutral: 중립적

5. **priority**: 처리 우선순위 (다음 중 하나)
   - high: 즉시 처리 필요 (심각한 불량, 화난 고객)
   - medium: 일반 처리
   - low: 낮은 우선순위

6. **keywords**: 주요 키워드 배열 (최대 5개)

7. **severity**: 문제 심각도 (다음 중 하나)
   - high: 심각 (사용 불가, 안전 문제)
   - medium: 보통 (불편하지만 사용 가능)
   - low: 경미 (단순 불만)

8. **suggested_action**: 권장 조치사항 (한 줄)

9. **estimated_shipping_fee**: 예상 배송비 (판매자 책임이면 3000, 고객 책임이면 3000)

반드시 유효한 JSON 형식으로만 응답하세요. 설명이나 주석은 넣지 마세요.

응답 예시:
{{
  "category": "defective_damage",
  "category_kr": "파손/배송 중 손상",
  "seller_fault": true,
  "sentiment": "disappointed",
  "priority": "medium",
  "keywords": ["스크래치", "박스 찌그러짐", "배송 과정"],
  "severity": "medium",
  "suggested_action": "즉시 교환 또는 전액 환불 처리",
  "estimated_shipping_fee": 0
}}
"""

            # Bedrock LLM 호출
            if not self.bedrock_client:
                logger.warning(f"[LLM Analysis] Bedrock client not available for claim {claim_id}")
                return

            response = await asyncio.to_thread(
                self.bedrock_client.client.converse,
                modelId=self.bedrock_client.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": analysis_prompt}]
                    }
                ],
                inferenceConfig={
                    "maxTokens": 500,
                    "temperature": 0,
                }
            )

            # 응답 파싱
            result_text = response['output']['message']['content'][0]['text']

            # JSON 추출
            import re
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            json_match = re.search(r'\{[\s\S]*\}', result_text)
            if json_match:
                result_text = json_match.group(0)

            # JSON 파싱
            ai_analysis = json.loads(result_text)

            # DB 업데이트
            await self.db.claims.update_one(
                {"claim_id": claim_id},
                {
                    "$set": {
                        "ai_analysis": ai_analysis,
                        "ai_analyzed_at": datetime.now(timezone.utc)
                    }
                }
            )

            logger.info(f"[LLM Analysis] Completed for claim {claim_id}: category={ai_analysis.get('category')}, seller_fault={ai_analysis.get('seller_fault')}, priority={ai_analysis.get('priority')}")

        except json.JSONDecodeError as je:
            logger.error(f"[LLM Analysis] JSON parsing error for claim {claim_id}: {je}")
        except Exception as e:
            logger.error(f"[LLM Analysis] Error analyzing claim {claim_id}: {e}", exc_info=True)

    async def search_reviews(
        self,
        product_id: str,
        keyword: Optional[str] = None,
        min_rating: Optional[int] = None,
        limit: int = 5
    ) -> Dict[str, Any]:
        """리뷰 검색 및 필터링 Tool"""
        try:
            logger.info(f"[Tool] search_reviews: product_id={product_id}, keyword={keyword}, min_rating={min_rating}")

            # MongoDB에서 상품 조회 (string 및 ObjectId fallback)
            from .utils import find_document_by_id
            from .models import PRODUCTS_COL

            product = await find_document_by_id(self.db, PRODUCTS_COL, product_id)

            if not product:
                return {
                    "error": "상품을 찾을 수 없습니다.",
                    "reviews": [],
                    "total_matched": 0
                }

            # reviews 컬렉션에서 활성 리뷰 가져오기 (최대 1000개로 제한)
            reviews_cursor = self.db.reviews.find({
                "productId": product_id,
                "status": "active"
            }).limit(1000)
            reviews = await reviews_cursor.to_list(length=1000)

            if len(reviews) >= 1000:
                logger.warning(f"[Tool] search_reviews: 상품 {product_id}의 리뷰가 1000개 이상, 처음 1000개만 처리")

            if not reviews:
                return {
                    "product_id": product_id,
                    "product_name": product.get("title", product.get("name", "")),
                    "keyword": keyword,
                    "reviews": [],
                    "total_matched": 0,
                    "message": "이 상품에는 아직 리뷰가 없습니다."
                }

            # 키워드 필터링 및 관련성 점수 계산 (동의어 확장 지원)
            if keyword:
                # 동의어 확장
                expanded_keywords = expand_keyword_with_synonyms(keyword)
                logger.info(f"[Tool] search_reviews: 키워드 '{keyword}' 확장 -> {expanded_keywords}")

                filtered_reviews = []
                for r in reviews:
                    content = r.get("content", "").lower()
                    content_no_space = content.replace(" ", "")  # 공백 제거 버전

                    # 확장된 키워드 중 하나라도 포함되면 매칭
                    keyword_count = 0
                    matched_keywords = []
                    for kw in expanded_keywords:
                        kw_lower = kw.lower()
                        kw_no_space = kw_lower.replace(" ", "")

                        # 일반 매칭
                        if kw_lower in content:
                            count = content.count(kw_lower)
                            keyword_count += count
                            matched_keywords.append(kw)
                        # 공백 무시 매칭 (한글 띄어쓰기 유연성)
                        elif kw_no_space in content_no_space and len(kw_no_space) > 1:
                            count = content_no_space.count(kw_no_space)
                            keyword_count += count
                            matched_keywords.append(kw)

                    if keyword_count > 0:
                        r["_keyword_relevance"] = keyword_count
                        r["_matched_keywords"] = matched_keywords  # 디버깅용
                        filtered_reviews.append(r)

                reviews = filtered_reviews
                logger.info(f"[Tool] search_reviews: {len(filtered_reviews)}개 리뷰가 키워드와 매칭됨")
            else:
                # 키워드 없으면 관련성 점수 0
                for r in reviews:
                    r["_keyword_relevance"] = 0

            # 평점 필터링
            if min_rating is not None:
                reviews = [r for r in reviews if r.get("rating", 0) >= min_rating]

            # 리뷰 품질 점수 계산 (핵심 리뷰 선별)
            for r in reviews:
                content_length = len(r.get("content", ""))
                helpful_count = r.get("helpful", 0)
                keyword_relevance = r.get("_keyword_relevance", 0)

                # 길이 점수 (50~500자가 적당)
                if content_length < 50:
                    length_score = content_length / 50 * 0.5  # 너무 짧으면 감점
                elif content_length > 500:
                    length_score = 1.0 - (content_length - 500) / 1000  # 너무 길어도 감점
                else:
                    length_score = 1.0

                # 종합 품질 점수
                quality_score = (
                    helpful_count * 10 +  # 도움됨 점수가 가장 중요
                    keyword_relevance * 5 +  # 키워드 관련성
                    length_score * 2  # 적당한 길이
                )
                r["_quality_score"] = quality_score

            # 품질 점수순으로 정렬
            reviews.sort(key=lambda x: x.get("_quality_score", 0), reverse=True)

            # 제한
            limited_reviews = reviews[:limit]

            # 통계 계산 (reviews 컬렉션 기반)
            total_reviews_count = await self.db.reviews.count_documents({
                "productId": product_id,
                "status": "active"
            })
            avg_rating = sum(r.get("rating", 0) for r in limited_reviews) / len(limited_reviews) if limited_reviews else 0

            # 긍정/부정 분류 (간단한 휴리스틱)
            positive_reviews = [r for r in limited_reviews if r.get("rating", 0) >= 4]
            negative_reviews = [r for r in limited_reviews if r.get("rating", 0) <= 2]

            # 포맷팅 (내부 점수 필드 제거)
            formatted_reviews = []
            for r in limited_reviews:
                review_id = r.get("reviewId")
                formatted_reviews.append({
                    "id": review_id,  # ← main.py에서 사용하는 필드
                    "reviewId": review_id,  # ← 호환성 유지
                    "userName": r.get("userName", "익명"),
                    "rating": r.get("rating", 0),
                    "content": r.get("content", ""),
                    "createdAt": r.get("createdAt"),
                    "helpful": r.get("helpful", 0),
                    "images": r.get("images", [])
                })

            # 확장된 키워드 목록 (프론트엔드 하이라이트용)
            expanded_keywords = expand_keyword_with_synonyms(keyword) if keyword else []

            return {
                "success": True,
                "product_id": product_id,
                "product_name": product.get("title", product.get("name", "")),
                "keyword": keyword,
                "expanded_keywords": expanded_keywords,  # 동의어 포함
                "total_reviews": total_reviews_count,
                "total_matched": len(reviews),
                "showing": len(formatted_reviews),
                "avg_rating": round(avg_rating, 1),
                "positive_count": len(positive_reviews),
                "negative_count": len(negative_reviews),
                "reviews": formatted_reviews,
                "summary_guide": f"위 {len(formatted_reviews)}개의 리뷰는 품질 점수(도움됨, 키워드 관련성, 길이)를 기준으로 선별된 핵심 리뷰입니다. 리뷰 내용을 분석하여 3-5문장으로 요약해주세요."
            }

        except Exception as e:
            logger.error(f"[Tool] search_reviews error: {e}", exc_info=True)
            return {
                "error": str(e),
                "reviews": [],
                "total_matched": 0
            }

    async def get_product_from_search(
        self,
        index: int
    ) -> Dict[str, Any]:
        """최근 검색 결과에서 특정 순서의 상품 정보 가져오기"""
        try:
            logger.info(f"[Tool] get_product_from_search: index={index}")

            if not self.redis_client or not self.user_id or not self.conversation_id:
                return {
                    "error": "검색 결과를 가져올 수 없습니다. 먼저 상품을 검색해주세요.",
                    "success": False
                }

            # Redis에서 최근 검색 결과 조회
            products = await self.redis_client.get_recent_search_results(
                self.user_id,
                self.conversation_id
            )

            if not products or len(products) == 0:
                return {
                    "error": "최근 검색 결과가 없습니다. 먼저 상품을 검색해주세요.",
                    "success": False
                }

            # 인덱스 유효성 검사
            if index < 0 or index >= len(products):
                return {
                    "error": f"검색 결과에 {index + 1}번째 상품이 없습니다. (총 {len(products)}개)",
                    "success": False
                }

            # 상품 정보 반환
            product = products[index]

            return {
                "success": True,
                "product": {
                    "id": product.get("id"),
                    "name": product.get("name"),
                    "brand": product.get("brand"),
                    "price": product.get("price"),
                    "category": product.get("category"),
                    "rating": product.get("rating"),
                    "reviewCount": product.get("reviewCount", 0),
                    "image": product.get("image")
                },
                "index": index,
                "total_results": len(products)
            }

        except Exception as e:
            logger.error(f"[Tool] get_product_from_search error: {e}", exc_info=True)
            return {
                "error": str(e),
                "success": False
            }

    async def search_policy(
        self,
        query: str,
        category: Optional[str] = None,
        limit: int = 3
    ) -> Dict[str, Any]:
        """쇼핑몰 정책 검색 (RAG)"""
        try:
            logger.info(f"[Tool] search_policy: query='{query}', category={category}, limit={limit}")

            # 임베딩 서비스 초기화
            embedding_service = BedrockEmbeddingService()

            # 쿼리 임베딩 생성
            query_embedding = embedding_service.create_embedding(query)
            if not query_embedding:
                return {
                    "error": "쿼리 임베딩 생성에 실패했습니다.",
                    "success": False
                }

            # Elasticsearch 검색 쿼리 구성
            search_body = {
                "size": limit,
                "query": {
                    "script_score": {
                        "query": {"match_all": {}},
                        "script": {
                            "source": "cosineSimilarity(params.query_vector, 'embedding') + 1.0",
                            "params": {"query_vector": query_embedding}
                        }
                    }
                }
            }

            # 카테고리 필터 추가
            if category:
                search_body["query"]["script_score"]["query"] = {
                    "term": {"category": category}
                }

            # Elasticsearch 검색 실행
            response = await self.es.search(
                index="shopping_policies",
                body=search_body
            )

            hits = response['hits']['hits']

            if not hits:
                return {
                    "success": True,
                    "results": [],
                    "message": "관련 정책을 찾을 수 없습니다. 고객센터로 문의해주세요."
                }

            # 결과 포맷팅
            results = []
            for hit in hits:
                source = hit['_source']
                score = hit['_score']
                results.append({
                    "category": source['category'],
                    "title": source['title'],
                    "content": source['content'],
                    "keywords": source['keywords'],
                    "score": score
                })

            logger.info(f"[Tool] search_policy: {len(results)}개 결과 찾음")

            return {
                "success": True,
                "results": results,
                "total": len(results),
                "query": query
            }

        except Exception as e:
            logger.error(f"[Tool] search_policy error: {e}", exc_info=True)
            return {
                "error": f"정책 검색 중 오류가 발생했습니다: {str(e)}",
                "success": False
            }

    def get_handlers_dict(self) -> Dict[str, Any]:
        """Tool 이름 → Handler 함수 매핑 반환"""
        return {
            "search_products": self.search_products,
            "multi_search_products": self.multi_search_products,
            "get_cart": self.get_cart,
            "get_orders": self.get_orders,
            "get_wishlist": self.get_wishlist,
            "search_orders_by_product": self.search_orders_by_product,
            "add_to_cart": self.add_to_cart,
            "add_multiple_to_cart": self.add_multiple_to_cart,
            "add_recommended_to_cart": self.add_recommended_to_cart,
            "add_from_recent_search": self.add_from_recent_search,
            "get_order_detail": self.get_order_detail,
            "get_recently_viewed": self.get_recently_viewed,
            "semantic_search": self.semantic_search,
            "cancel_order": self.cancel_order,
            "request_return": self.request_return,
            "search_reviews": self.search_reviews,
            "get_product_from_search": self.get_product_from_search,
            "search_policy": self.search_policy
        }
