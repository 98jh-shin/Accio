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
            "description": "단일 상품을 검색합니다. 사용자가 특정 상품 하나를 찾고 싶을 때 사용하세요.",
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
            "description": "상품을 장바구니에 추가합니다. **로그인 필요**. 재주문 시에는 search_orders_by_product 결과의 matched_item 정보를 사용하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "product_id": {
                            "type": "string",
                            "description": "추가할 상품 ID"
                        },
                        "quantity": {
                            "type": "number",
                            "description": "수량 (기본: 1)"
                        },
                        "price": {
                            "type": "number",
                            "description": "상품 가격 (선택). 재주문 시 matched_item.price 사용"
                        },
                        "product_name": {
                            "type": "string",
                            "description": "상품명 (선택). 재주문 시 matched_item.product_name 사용"
                        },
                        "image_url": {
                            "type": "string",
                            "description": "상품 이미지 URL (선택). 재주문 시 matched_item.image_url 사용"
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
            "description": "의미 기반 검색으로 상품을 찾습니다. **다음과 같은 경우에 반드시 사용하세요**: (1) '비슷한 제품', '유사한 상품', '추천' 같은 요청, (2) '편안한 집에서 입는 옷', '여름에 시원한 음료' 같은 의미적 표현, (3) 이전 대화에서 언급된 상품과 비슷한 제품 찾기. 키워드 검색(search_products)보다 의미적 유사성 기반으로 더 정확한 추천이 가능합니다.",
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
            "description": "반품을 신청합니다. **로그인 필요**. 사용자가 '반품해줘', '지난 주에 산 신발 반품해줘' 같은 요청을 하면, 먼저 search_orders_by_product로 주문을 검색한 후 matched_item 정보를 사용하여 이 tool을 호출하세요.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "order_id": {
                            "type": "string",
                            "description": "반품할 주문 ID (search_orders_by_product 결과의 order_id 사용)"
                        },
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "product_id": {
                                        "type": "string",
                                        "description": "상품 ID (matched_item.product_id)"
                                    },
                                    "product_name": {
                                        "type": "string",
                                        "description": "상품명 (matched_item.product_name)"
                                    },
                                    "quantity": {
                                        "type": "number",
                                        "description": "반품 수량 (matched_item.quantity)"
                                    },
                                    "price": {
                                        "type": "number",
                                        "description": "상품 가격 (matched_item.price)"
                                    },
                                    "image_url": {
                                        "type": "string",
                                        "description": "상품 이미지 URL (matched_item.image_url, 선택)"
                                    }
                                },
                                "required": ["product_id", "product_name", "quantity", "price"]
                            },
                            "description": "반품할 상품 목록 (search_orders_by_product의 matched_item 정보 사용)"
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
                    "required": ["order_id", "items", "reason"]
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
        try:
            # 텍스트 길이 제한
            if len(text) > self.max_text_length:
                text = text[:self.max_text_length]

            # Bedrock API 호출 (dimensions 파라미터 제거 - 기본 1024 사용)
            body = json.dumps({
                "inputText": text
            })

            response = self.bedrock.invoke_model(
                body=body,
                modelId=self.model_id,
                accept='application/json',
                contentType='application/json'
            )

            response_body = json.loads(response['body'].read())
            embedding = response_body.get('embedding')

            if embedding and len(embedding) == self.embedding_dimension:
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

    def __init__(self, db: AsyncIOMotorDatabase, es: AsyncElasticsearch, redis_client=None, user_id: str = None, conversation_id: str = None):
        self.db = db
        self.es = es
        self.redis_client = redis_client
        self.user_id = user_id
        self.conversation_id = conversation_id

    async def search_products(
        self,
        query: str,
        category: Optional[str] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        limit: int = 40,
    ) -> Dict[str, Any]:
        """상품 검색 Tool (일반 검색과 동일한 로직)"""
        try:
            logger.info(
                f"[Tool] search_products: query={query}, category={category}")

            # 필터 구성
            filter_clauses = []

            # 가격 필터
            price_min = min_price if min_price is not None else 0
            price_max = max_price if max_price is not None else 1_000_000_000
            filter_clauses.append(
                {"range": {"numericPrice": {"gte": price_min, "lte": price_max}}})

            # 카테고리 필터
            if category:
                filter_clauses.append({"term": {"category1": category}})

            # must 쿼리 구성 (product_router.py와 동일)
            must_queries = []

            if query:
                # 검색어의 모든 단어가 반드시 포함되어야 함 (필수 조건)
                must_queries.append({
                    "bool": {
                        "should": [
                            # 1) 정확한 매칭 (cross_fields)
                            {
                                "multi_match": {
                                    "query": query,
                                    "fields": [
                                        "category1^6",
                                        "category2^6",
                                        "category3^6",
                                        "category4^6",
                                        "tags^3",
                                        "title.nori^2",
                                        "title.ngram^1",
                                        "summary^1",
                                        "brand^1"
                                    ],
                                    "operator": "and",
                                    "type": "cross_fields",
                                }
                            },
                            # 2) 오타 허용 매칭 (best_fields + fuzziness)
                            {
                                "multi_match": {
                                    "query": query,
                                    "fields": [
                                        "category1^6",
                                        "category2^6",
                                        "category3^6",
                                        "category4^6",
                                        "tags^3",
                                        "title.nori^2",
                                        "summary^1",
                                        "brand^1"
                                    ],
                                    "operator": "and",
                                    "type": "best_fields",
                                    "fuzziness": "AUTO",
                                    "prefix_length": 1,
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
                "sort": [{"_score": "desc"}, {"rank": "asc"}]
            }

            # Elasticsearch 실행
            response = await self.es.search(index="products", body=query_body)
            hits = response["hits"]["hits"]

            products = []
            for hit in hits:
                source = hit["_source"]
                products.append({
                    "id": str(source.get("mongoId", hit["_id"])),
                    "name": source.get("title", ""),
                    "price": source.get("numericPrice", 0),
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
        """다중 상품 검색 Tool (MULTISEARCH용)"""
        try:
            logger.info(
                f"[Tool] multi_search_products: queries={queries}, main_query={main_query}")

            results = {}
            recommended_products = []  # 각 카테고리의 첫 번째 상품

            # 병렬 검색 실행 (asyncio.gather 사용)
            search_tasks = [
                self.search_products(query=query, limit=50)
                for query in queries[:10]    # 최대 5개까지만
            ]
            search_results = await asyncio.gather(*search_tasks)

            for query, search_result in zip(queries[:10], search_results):
                # 에러 체크
                if "error" in search_result:
                    logger.warning(
                        f"[Tool] multi_search_products: {query} → ERROR: {search_result['error']}")
                    results[query] = []
                    continue

                products = search_result.get("products", [])
                results[query] = products

                # 첫 번째 상품을 추천 상품으로 저장
                if products:
                    first_product = products[0]
                    product_info = {
                        "product_id": first_product.get("id"),
                        "name": first_product.get("name"),
                        "price": first_product.get("price"),
                        "image": first_product.get("image"),
                        "category": query
                    }
                    recommended_products.append(product_info)
                    logger.info(
                        f"[Tool] multi_search_products: Saved product '{product_info['name']}' with price {product_info['price']}")

                logger.info(
                    f"[Tool] multi_search_products: {query} → {len(products)} products")

            # Redis에 추천 상품 저장 (user_id와 conversation_id가 있을 때만)
            if self.redis_client and self.user_id and self.conversation_id and recommended_products:
                try:
                    await self.redis_client.set_recommended_products(
                        self.user_id,
                        self.conversation_id,
                        recommended_products
                    )
                    logger.info(
                        f"[Tool] multi_search_products: Saved {len(recommended_products)} recommended products to Redis")
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] multi_search_products: Failed to save to Redis: {redis_error}")

            # Redis에 전체 검색 결과 저장 (번호 선택 담기용)
            if self.redis_client and self.user_id and self.conversation_id:
                try:
                    # 모든 카테고리의 상품을 하나의 리스트로 합치기
                    all_products = []
                    for query_products in results.values():
                        all_products.extend(query_products)

                    if all_products:
                        await self.redis_client.set_recent_search_results(
                            self.user_id,
                            self.conversation_id,
                            all_products
                        )
                        logger.info(
                            f"[Tool] multi_search_products: Saved {len(all_products)} total products to Redis")
                except Exception as redis_error:
                    logger.error(
                        f"[Tool] multi_search_products: 전체 결과 Redis 저장 실패: {redis_error}")

            return {
                "results": results,  # {"김치": [...], "돼지고기": [...]}
                "queries": queries,
                "main_query": main_query,
                "recommended_count": len(recommended_products)
            }

        except Exception as e:
            logger.error(
                f"[Tool] multi_search_products error: {e}", exc_info=True)
            return {"error": str(e), "results": {}, "queries": queries}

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
                            break  # 주문당 1개만 매칭

                if len(matching_orders) >= limit:
                    break

            logger.info(
                f"[Tool] search_orders_by_product: found {len(matching_orders)} matching orders")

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

            # 상품 정보 조회 (MongoDB에서) - 파라미터로 제공되지 않은 정보만 조회
            product = None
            if not price or not product_name or not image_url:
                try:
                    product_obj_id = ObjectId(product_id)
                except:
                    return {"error": "잘못된 상품 ID입니다.", "success": False}

                product = await self.db.products.find_one({"_id": product_obj_id})
                if not product:
                    return {"error": "상품을 찾을 수 없습니다.", "success": False}

            # 가격, 이름, 이미지 결정 (파라미터 우선, 없으면 DB에서)
            final_price = price if price is not None else (
                product.get("numericPrice", 0) if product else 0)
            final_name = product_name or (
                product.get("title", "") if product else "")
            final_image = image_url or (
                product.get("image", "") if product else "")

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
                    "product_id": p["product_id"],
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
        limit: int = 10
    ) -> Dict[str, Any]:
        """의미 기반 검색 Tool (벡터 검색)"""
        try:
            logger.info(
                f"[Tool] semantic_search: query={query}, category={category}")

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

            # 3. KNN 벡터 검색 쿼리 구성
            knn_query = {
                "field": "embedding",
                "query_vector": query_embedding,
                "k": min(limit * 2, 100),  # 후보는 더 많이
                "num_candidates": min(limit * 4, 200)
            }

            if filters:
                knn_query["filter"] = {"bool": {"filter": filters}}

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
        items: List[Dict[str, Any]],
        reason: str,
        reason_detail: Optional[str] = None
    ) -> Dict[str, Any]:
        """반품 신청 Tool"""
        try:
            logger.info(
                f"[Tool] request_return: user_id={user_id}, order_id={order_id}, reason={reason}")
            logger.info(f"[Tool] request_return: items={items}")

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

            # 반품 금액 계산
            refund_amount = sum(item.get("price", 0) *
                                item.get("quantity", 1) for item in items)

            # items를 DB 스키마에 맞게 변환
            formatted_items = []
            for item in items:
                formatted_items.append({
                    "product_id": item.get("product_id", ""),
                    "product_name": item.get("product_name", ""),
                    "quantity": item.get("quantity", 1),
                    "price": item.get("price", 0),
                    "image_url": item.get("image_url"),
                    "selected_color": item.get("selected_color"),
                    "selected_size": item.get("selected_size"),
                })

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

            product = await find_document_by_id(self.db, "products_v3", product_id)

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
            "get_product_from_search": self.get_product_from_search
        }
