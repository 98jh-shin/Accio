from __future__ import annotations

import math
import json
import logging
import re
import os
import boto3
from typing import Any, Optional, List
from botocore.exceptions import ClientError

from fastapi import APIRouter, Depends, Query, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from .database import get_db
from .models import PRODUCTS_COL

from bson import ObjectId

from elasticsearch import Elasticsearch
from .search_client import get_search_client, get_index_name
from fastapi.concurrency import run_in_threadpool
from .redis_client import redis_client
from .bedrock_client import BedrockClient

logger = logging.getLogger(__name__)

# /products 네임스페이스 아래 상품 관련 엔드포인트를 제공하는 FastAPI 라우터.
router = APIRouter(prefix="/products", tags=["products"])

# Bedrock 클라이언트 싱글톤
_bedrock_client = None
_titan_client = None

def get_bedrock_client() -> BedrockClient:
    """Bedrock 클라이언트 싱글톤"""
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = BedrockClient()
    return _bedrock_client


def get_titan_embedding_client():
    """Bedrock Titan 임베딩 클라이언트 싱글톤"""
    global _titan_client
    if _titan_client is None:
        bearer_token = os.getenv("AWS_BEARER_TOKEN_BEDROCK")
        region_name = os.getenv("AWS_REGION", "us-east-1")

        _titan_client = boto3.client(
            service_name="bedrock-runtime",
            region_name=region_name,
            aws_access_key_id=None,
            aws_secret_access_key=None,
            aws_session_token=bearer_token
        )
    return _titan_client


async def create_query_embedding(query: str) -> Optional[List[float]]:
    """
    쿼리를 Titan 임베딩으로 변환

    Returns:
        1024차원 임베딩 벡터 또는 None (실패 시)
    """
    try:
        client = get_titan_embedding_client()

        # Bedrock Titan V2 임베딩 생성
        body = json.dumps({
            "inputText": query[:8000]  # 최대 길이 제한
        })

        response = await run_in_threadpool(
            lambda: client.invoke_model(
                body=body,
                modelId="amazon.titan-embed-text-v2:0",
                accept="application/json",
                contentType="application/json"
            )
        )

        response_body = json.loads(response["body"].read())
        embedding = response_body.get("embedding")

        if embedding and len(embedding) == 1024:
            logger.debug(f"[Embedding] 쿼리 임베딩 생성 완료: '{query[:50]}...'")
            return embedding
        else:
            logger.error(f"[Embedding] 잘못된 임베딩 차원: {len(embedding) if embedding else 0}")
            return None

    except ClientError as e:
        logger.error(f"[Embedding] Bedrock API 오류: {e}")
        return None
    except Exception as e:
        logger.error(f"[Embedding] 임베딩 생성 실패: {e}")
        return None


async def enhance_search_query(query: str, bedrock: BedrockClient) -> str:
    """
    Bedrock Claude를 사용해서 검색 쿼리 개선

    - 띄어쓰기 정규화
    - 영어 → 한글 번역
    - 오타 수정

    Returns:
        개선된 쿼리 (실패 시 원본 반환)
    """
    # 1. Redis 캐시 확인
    cache_key = f"query_enhance:{query}"
    cached = await redis_client.redis.get(cache_key)
    if cached:
        logger.debug(f"[QueryEnhance] 캐시 히트: '{query}' → '{cached}'")
        return cached.decode('utf-8') if isinstance(cached, bytes) else cached

    # 2. 간단한 규칙 기반 정규화 (빠른 경로)
    normalized = _simple_normalize(query)
    if normalized != query:
        ttl = _get_cache_ttl(query)
        logger.info(f"[QueryEnhance] 규칙 기반 정규화: '{query}' → '{normalized}' (TTL: {ttl}s)")
        await redis_client.redis.setex(cache_key, ttl, normalized)
        return normalized

    # 3. Bedrock으로 고급 개선 (영어, 복잡한 케이스)
    try:
        system_prompt = """검색 쿼리를 정규화하세요.

규칙:
1. 띄어쓰기 정규화 (예: "27인치모니터" → "27인치 모니터")
2. 영어를 한글로 번역 (예: "coffee" → "커피")
3. 단위 띄어쓰기 (예: "27인치" → "27 인치")

정규화된 쿼리만 출력하세요. 설명 없이."""

        response = await run_in_threadpool(
            bedrock.client.converse,
            modelId=bedrock.model_id,
            messages=[{
                "role": "user",
                "content": [{"text": f'검색 쿼리: "{query}"'}]
            }],
            system=[{"text": system_prompt}],
            inferenceConfig={
                "maxTokens": 100,
                "temperature": 0,
            }
        )

        enhanced = response['output']['message']['content'][0]['text'].strip()
        # 따옴표 제거
        enhanced = enhanced.strip('"').strip("'").strip()

        ttl = _get_cache_ttl(query)
        logger.info(f"[QueryEnhance] Bedrock 개선: '{query}' → '{enhanced}' (TTL: {ttl}s)")

        # 캐시 저장 (차등 TTL)
        await redis_client.redis.setex(cache_key, ttl, enhanced)
        return enhanced

    except Exception as e:
        logger.warning(f"[QueryEnhance] Bedrock 실패: {e}, 원본 반환")
        return query


async def expand_query_with_catalog(query: str, bedrock: BedrockClient) -> str:
    """
    상품 카탈로그 정보를 활용한 쿼리 확장 (2차 검색용)

    검색 결과가 적을 때만 호출하여 카테고리 매핑 및 동의어 확장 수행

    Returns:
        확장된 쿼리 (실패 시 원본 반환)
    """
    # 1. Redis 캐시 확인
    cache_key = f"query_expand:{query}"
    cached = await redis_client.redis.get(cache_key)
    if cached:
        logger.debug(f"[QueryExpand] 캐시 히트: '{query}' → '{cached}'")
        return cached.decode('utf-8') if isinstance(cached, bytes) else cached

    # 2. Bedrock으로 카탈로그 기반 확장
    try:
        system_prompt = """당신은 한국 쇼핑몰의 검색 전문가입니다.
사용자 검색어를 우리 상품 카탈로그에 맞게 확장하세요.

## 우리 쇼핑몰 카테고리 구조 (562,796개 상품)
- **식품** (237,991개): 음료, 농산물, 과자/베이커리, 유가공품
- **패션의류** (119,685개): 여성의류, 남성의류, 언더웨어/잠옷
- **패션잡화** (47,432개): 신발, 가방, 지갑, 모자, 장갑, 양말
- **디지털/가전** (43,842개): 주방가전, PC부품, 스마트폰
- **생활/건강** (117,847개): 주방용품, 반려동물, 생활용품
- **화장품/미용** (27,803개): 스킨케어, 메이크업, 헤어케어
- **가구/인테리어** (16,254개): 가구, 침구, 커튼/블라인드
- **스포츠/레저** (12,543개): 등산, 캠핑, 운동용품
- **출산/육아** (8,234개): 기저귀, 유아용품, 완구
- **여가/생활편의** (5,876개): 도서, 문구, 반려동물

## 주요 브랜드
오뚜기, 삼성, 나이키, 청정원, 풀무원, 맥심, 하림 등

## 확장 규칙
1. **띄어쓰기 정규화**: "겨울따뜻한옷" → "겨울 따뜻한"
2. **카테고리 매핑** (핵심!):
   - "겨울옷" → "겨울 패딩 코트 아우터 점퍼 의류"
   - "집에서입는옷" → "홈웨어 라운지웨어 실내복 잠옷"
   - "봄나들이옷" → "봄 캐주얼 원피스 블라우스 의류"
   - "운동할때입는옷" → "운동복 트레이닝복 스포츠웨어 레깅스"
3. **동의어 확장**:
   - "노트북" → "노트북 랩탑 laptop"
   - "휴대폰" → "휴대폰 스마트폰 phone"
   - "커피" → "커피 원두 캡슐 인스턴트"
4. **관련 상품명 패턴**:
   - 실제 상품명에 자주 등장하는 키워드 조합 사용

## 출력 형식
확장된 검색 키워드만 출력하세요. 여러 동의어는 공백으로 구분.
원본 쿼리의 의도를 최대한 포괄하되, 너무 일반적이지 않게.

예시:
- 입력: "겨울따뜻한옷"
  출력: "겨울 따뜻한 패딩 코트 아우터 점퍼"

- 입력: "집에서입는옷"
  출력: "홈웨어 라운지웨어 실내복 잠옷"

- 입력: "운동할때신는신발"
  출력: "운동화 러닝화 스니커즈 트레이닝화"
"""

        response = await run_in_threadpool(
            bedrock.client.converse,
            modelId=bedrock.model_id,
            messages=[{
                "role": "user",
                "content": [{"text": f'검색 쿼리: "{query}"'}]
            }],
            system=[{"text": system_prompt}],
            inferenceConfig={
                "maxTokens": 150,
                "temperature": 0,
            }
        )

        expanded = response['output']['message']['content'][0]['text'].strip()
        expanded = expanded.strip('"').strip("'").strip()

        ttl = _get_cache_ttl(query)
        logger.info(f"[QueryExpand] 카탈로그 기반 확장: '{query}' → '{expanded}' (TTL: {ttl}s)")

        # 캐시 저장 (차등 TTL)
        await redis_client.redis.setex(cache_key, ttl, expanded)
        return expanded

    except Exception as e:
        logger.warning(f"[QueryExpand] Bedrock 실패: {e}, 원본 반환")
        return query


def _get_cache_ttl(query: str) -> int:
    """
    쿼리 특성에 따른 캐시 TTL 반환

    전략:
    - 영어 쿼리 (자주 재사용): 6시간
    - 짧은 쿼리 (일반적): 1시간
    - 긴 쿼리 (롱테일): 10분
    - 기본: 1시간
    """
    query = query.strip()

    # 영어 쿼리 (자주 검색, 재사용률 높음)
    if re.search(r'[a-zA-Z]', query):
        return 21600  # 6시간

    # 짧은 쿼리 (인기 검색어 가능성 높음)
    if len(query) <= 5:
        return 7200  # 2시간

    # 긴 쿼리 (롱테일, 재사용률 낮음)
    if len(query) > 15:
        return 600  # 10분

    # 기본
    return 3600  # 1시간


def _simple_normalize(query: str) -> str:
    """
    간단한 규칙 기반 쿼리 정규화 (Bedrock 호출 없이)

    자주 사용되는 영어 단어 번역 및 띄어쓰기 정규화
    """
    query = query.strip()

    # 영어 → 한글 번역 (자주 쓰이는 것만)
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
        "tv": "티비",
        "speaker": "스피커",
        "headphone": "헤드폰",
        "earphone": "이어폰",
        "camera": "카메라",
        "watch": "시계",
    }

    query_lower = query.lower()
    if query_lower in translations:
        return translations[query_lower]

    # 단위 띄어쓰기 정규화
    # "27인치모니터" → "27 인치 모니터"
    query = re.sub(r'(\d+)(인치|센치|cm|mm|kg|g|리터|L)', r'\1 \2 ', query)

    # 연속 공백 제거
    query = re.sub(r'\s+', ' ', query).strip()

    return query


def _build_es_filters(category, category2, brand_list, min_price, max_price):
    # 검색어로 찾은 상품 중에서 카테고리, 브랜드, 가격 범위 등을 기준으로 걸러내기 위한 조건 생성기
    filters = [{"range": {"numericPrice": {"gte": min_price, "lte": max_price}}}]
    if category and category != "all":
        # category1.keyword 사용 (정확한 매칭)
        filters.append({"term": {"category1.keyword": category}})
    if category2:
        filters.append({"term": {"category2.keyword": category2}})
    if brand_list:
        filters.append({"terms": {"brand": brand_list}})
    return filters


ES_SORT_MAP = {
    # 검색 결과를 어떤 순서로 정렬할지 결정하는 정렬 테이블
    "relevance": [{"_score": "desc"}, {"rank": "asc"}],
    "price-low": [{"numericPrice": "asc"}, {"_score": "desc"}, {"rank": "asc"}],
    "price-high": [{"numericPrice": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
    "rating": [{"rating": "desc"}, {"reviewCount": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
    "latest": [{"updated_at": "desc"}, {"created_at": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
    "popular": [{"reviewCount": "desc"}, {"_score": "desc"}, {"rank": "asc"}],
}
# 앞에 았을수록 우선 적용
# _score desc: 엘라스틱서치의 BM25 + analyzer 검색 점수 기반 정렬
# rank asc: 네이버 쇼핑 순위 정렬


def _safe_int(value: Any, default: int = 0) -> int:
    """안전하게 정수로 변환하고 실패 시 기본값을 반환한다."""
    # 혹시라도 숫자가 문자열로 들어올 것을 대비하는 함수
    try:
        if value is None:
            # None 또는 유사 값은 즉시 기본값을 돌려준다.
            return default
        if isinstance(value, (int, float)):
            # 이미 숫자형이면 바로 정수로 변환한다.
            return int(value)
        value_str = str(value).replace(",", "").strip()
        if not value_str:
            # 공백 문자열은 기본값을 사용한다.
            return default
        return int(value_str)
    except (TypeError, ValueError):
        # 변환 중 예외가 생기면 기본값을 반환한다.
        return default


def _normalise_list(raw: str | None) -> list[str]:
    """콤마로 구분된 문자열을 깔끔한 토큰 리스트로 변환한다."""
    if not raw:
        return []
    # 콤마 기준으로 나누고 항목마다 공백을 제거한다.
    return [item.strip() for item in raw.split(",") if item.strip()]
# 혹시라도 " 애플, 삼성 " 이렇게 들어올 경우 ["애플", "삼성"] 으로 분리

def _generate_search_cache_key(
    q: str | None,
    category: str | None,
    category2: str | None,
    brands: str | None,
    minPrice: int,
    maxPrice: int,
    sort: str,
    page: int,
    limit: int
) -> str:
    """
    검색 캐시 키 생성

    브랜드는 정렬하여 "삼성,애플"과 "애플,삼성"을 동일하게 처리
    """
    brands_normalized = _normalise_list(brands)
    brands_sorted = ",".join(sorted(brands_normalized)) if brands_normalized else ""

    key_parts = [
        q or "",
        category or "",
        category2 or "",
        brands_sorted,
        str(minPrice),
        str(maxPrice),
        sort,
        str(page),
        str(limit)
    ]

    return f"search:{':'.join(key_parts)}"

def _reshape_product(doc: dict[str, Any]) -> dict[str, Any]:
    """Mongo 문서를 UI에서 쓰기 좋은 딕셔너리 형태로 변환한다."""
    # 가격 정보는 항상 숫자로 변환한다.
    price = _safe_int(doc.get("numericPrice", doc.get("lprice")), 0)
    original_price = _safe_int(doc.get("hprice"), 0)
    if original_price <= 0:
        original_price = None

    # 리뷰 관련 값들을 기본값과 함께 정리한다.
    review_count = _safe_int(
        doc.get("reviewCount", doc.get("review_count", doc.get("comment_count"))), 0)
    rating_value = doc.get("rating", doc.get("score"))
    rating = float(rating_value) if isinstance(
        rating_value, (int, float)) else _safe_int(rating_value, 0)
    try:
        rating = float(rating)
    except (TypeError, ValueError):
        rating = 0.0

    # 설명 및 목록형 메타데이터를 리스트 형태로 맞춘다.
    description = doc.get("description") or doc.get("summary") or ""
    images = doc.get("images")
    if not isinstance(images, list):
        images = []
    colors = doc.get("colors")
    if not isinstance(colors, list):
        colors = []
    sizes = doc.get("sizes")
    if not isinstance(sizes, list):
        sizes = []
    detail_imgs = doc.get("detail_img")
    if not isinstance(detail_imgs, list):
        detail_imgs = []

    stock = _safe_int(doc.get("stock"), 0)

    created_at = doc.get("updated_at") or doc.get("created_at")
    if created_at is None and "_id" in doc:
        # ObjectId에서 생성 시간 추출 (ObjectId는 generation_time 속성을 가짐)
        try:
            from bson import ObjectId
            if isinstance(doc["_id"], ObjectId):
                created_at = doc["_id"].generation_time
            else:
                # string인 경우 ObjectId로 변환 후 시간 추출 시도
                created_at = ObjectId(doc["_id"]).generation_time
        except:
            # 변환 실패 시 None으로 설정
            created_at = None

    # 프론트에서 사용하는 최종 형태의 데이터로 조립한다.
    raw_id = doc.get("_id") or doc.get(
        "mongoId") or doc.get("mongo_id") or doc.get("id")

    return {
        "id": str(raw_id) if raw_id is not None else "",
        "name": doc.get("title") or doc.get("name") or "",
        "price": price,
        "originalPrice": original_price,
        "image": doc.get("image") or "",
        "category": doc.get("category1") or doc.get("category") or "Misc",
        "brand": doc.get("brand") or doc.get("maker") or "",
        "rating": rating,
        "reviewCount": review_count,
        "description": description,
        "images": images,
        "colors": colors,
        "sizes": sizes,
        "stock": stock,
        "createdAt": created_at,
        "detailImages": detail_imgs,
    }


@router.get("/search")
async def search_products(
    # 헤더 입력에서 전달되는 검색어.
    q: str | None = Query(None, description="Search keyword"), # 검색어
    # 선택적으로 전달되는 필터들.
    category: str | None = Query(None, description="Category"), # 카테고리 필터
    category2: str | None = Query(None, description="Category 2"), # 카테고리 필터
    brands: str | None = Query(None, description="Comma separated brand list"),
    minPrice: int = Query(0, ge=0, alias="minPrice"),
    maxPrice: int = Query(1_000_000_000, ge=0, alias="maxPrice"),
    sort: str = Query("relevance"), # 정렬 방식 선택
    page: int = Query(1, ge=1), # 페이지네이션
    limit: int = Query(20, ge=1, le=60), # 페이지네이션
    es: Elasticsearch = Depends(get_search_client),
    bedrock: BedrockClient = Depends(get_bedrock_client)
):
    # Redis 캐시 조회
    cache_key = _generate_search_cache_key(
        q, category, category2, brands, minPrice, maxPrice, sort, page, limit
    )

    cached_result = await redis_client.get_search_cache(cache_key)
    if cached_result:
        logger.info(f"[Search] 캐시 히트: query='{q}', page={page}")
        return cached_result

    logger.debug(f"[Search] 캐시 미스: query='{q}', page={page}, Elasticsearch 조회")

    # 🆕 쿼리 개선 (Bedrock)
    original_q = q
    query_embedding = None
    if q and len(q.strip()) > 0:
        enhanced_q = await enhance_search_query(q, bedrock)
        if enhanced_q != q:
            logger.info(f"[Search] 쿼리 개선: '{q}' → '{enhanced_q}'")
            q = enhanced_q

        # 🆕 쿼리 임베딩 생성 (Vector 검색용)
        query_embedding = await create_query_embedding(q)
        if query_embedding:
            logger.info(f"[Search] Vector 검색 활성화: '{q}'")

    # 이건 필터링 조건
    brand_list = _normalise_list(brands)
    filters = _build_es_filters(category, category2, brand_list, minPrice, maxPrice)
    must_queries: list[dict[str, Any]] = []

    if q:
        # 검색어의 모든 단어가 반드시 포함되어야 함 (필수 조건)
        # 정확한 매칭 또는 오타 허용 매칭 중 하나만 만족하면 됨
        must_queries.append({
            "bool": {
                "should": [
                    # 1) 정확한 매칭 (cross_fields)
                    {
                        "multi_match": {
                            "query": q,
                            "fields": [
                                "category1^6",      # 카테고리 (최우선)
                                "category2^6",
                                "category3^6",
                                "category4^6",
                                "tags^3",           # 태그
                                "title.nori^2",     # 타이틀 (낮춤)
                                "title.ngram^1",
                                "summary^1",
                                "detail_img_exp^1",  # 상세설명
                                "brand^1"
                            ],
                            "operator": "and",
                            "type": "cross_fields",
                        }
                    },
                    # 2) 오타 허용 매칭 (best_fields + fuzziness)
                    {
                        "multi_match": {
                            "query": q,
                            "fields": [
                                "category1^6",
                                "category2^6",
                                "category3^6",
                                "category4^6",
                                "tags^3",
                                "title.nori^2",
                                "summary^1",
                                "detail_img_exp^1",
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
                    # 1. search_keyword 정확 매칭 (최우선)
                    # "한우 국거리" 검색어와 정확히 일치
                    {"term": {"search_keyword": {"value": q, "boost": 25}}},

                    # 2. 카테고리 정확 매칭
                    {"term": {"category1": {"value": q, "boost": 20}}},
                    {"term": {"category2": {"value": q, "boost": 20}}},
                    {"term": {"category3": {"value": q, "boost": 20}}},
                    {"term": {"category4": {"value": q, "boost": 20}}},

                    # 3. 제목 정확한 phrase 매칭 (띄어쓰기 포함하여 정확히 일치)
                    # "한우 국거리" 로 완벽하게 맞도록
                    {"match_phrase": {
                        "title.nori": {
                            "query": q,
                            "boost": 15,
                            "slop": 0,
                        }
                    }},

                    # 4. 제목에서 모든 검색어 단어 포함 (순서 무관)
                    # "국거리 한우"도 가능
                    {"match": {
                        "title.nori": {
                            "query": q,
                            "operator": "and",
                            "boost": 8,
                        }
                    }},

                    # 5. 일반 텍스트 검색
                    {"multi_match": {
                        "query": q,
                        "fields": ["tags^3", "title^2", "summary^1", "detail_img_exp^1"],
                        "type": "best_fields",
                    }},
                ],
                "minimum_should_match": 1
            }
        })

    bool_query: dict[str, Any] = {"filter": filters}
    # filter = 검색 범위 제한 (점수 변화 x)
    # must = 검색 정확도 계산 (점수 변화 o)
    if must_queries:
        bool_query["must"] = must_queries
    else:
        bool_query["must"] = [{"match_all": {}}]

    # 정렬 방식
    es_sort = ES_SORT_MAP.get(sort, ES_SORT_MAP["relevance"])

    # 🆕 하이브리드 검색: Vector (KNN) + Keyword (기존 로직)
    body: dict[str, Any] = {
        "from": (page - 1) * limit,
        "size": limit,
        "sort": es_sort,
        "aggs": {
            "brands": {"terms": {"field": "brand.keyword", "size": 20}},
            "price_ranges": {
                "range": {
                    "field": "numericPrice",
                    "ranges": [
                        {"to": 10000},
                        {"from": 10000, "to": 50000},
                        {"from": 50000, "to": 100000},
                        {"from": 100000},
                    ],
                }
            },
        },
    }

    # Vector 검색 추가 (임베딩이 있는 경우)
    if query_embedding:
        body["knn"] = {
            "field": "embedding",
            "query_vector": query_embedding,
            "k": 50,
            "num_candidates": 150,
            "filter": filters  # 필터 조건 적용
        }
        logger.debug(f"[Search] KNN 검색 활성화: k=50, candidates=150")

    # Keyword 검색 (기존 로직 유지 - function_score로 인기도 반영)
    body["query"] = {
        "function_score": {
            "query": {"bool": bool_query},
            "functions": [
                # 리뷰 개수 반영
                {"field_value_factor": {"field": "reviewCount",
                                        "missing": 0, "factor": 0.001, "modifier": "log1p"}},
                # 평점 반영
                {"field_value_factor": {"field": "rating",
                                        "missing": 0, "factor": 0.1}},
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
    }

    # 1차 검색 수행
    res = await es.search(index=get_index_name(), body=body)
    total = res["hits"]["total"]["value"]
    items = [_reshape_product(hit["_source"]) for hit in res["hits"]["hits"]]

    # 🆕 2차 검색: 결과가 적으면 카탈로그 기반 확장 재검색
    if q and total < 10 and page == 1:  # 첫 페이지에서만 확장 시도
        logger.info(f"[Search] 1차 검색 결과 부족 ({total}개), 쿼리 확장 시도: '{q}'")

        # 카탈로그 기반 쿼리 확장
        expanded_q = await expand_query_with_catalog(original_q or q, bedrock)

        if expanded_q != q:
            logger.info(f"[Search] 2차 검색 시도: '{expanded_q}'")

            # 확장된 쿼리로 새로운 must_queries 재구성
            must_queries_expanded: list[dict[str, Any]] = []
            must_queries_expanded.append({
                "bool": {
                    "should": [
                        # 1) 정확한 매칭 (cross_fields)
                        {
                            "multi_match": {
                                "query": expanded_q,
                                "fields": [
                                    "category1^6", "category2^6", "category3^6", "category4^6",
                                    "tags^3", "title.nori^2", "title.ngram^1", "summary^1", "detail_img_exp^1", "brand^1"
                                ],
                                "operator": "and",
                                "type": "cross_fields",
                            }
                        },
                        # 2) 오타 허용 매칭
                        {
                            "multi_match": {
                                "query": expanded_q,
                                "fields": [
                                    "category1^6", "category2^6", "category3^6", "category4^6",
                                    "tags^3", "title.nori^2", "summary^1", "detail_img_exp^1", "brand^1"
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

            must_queries_expanded.append({
                "bool": {
                    "should": [
                        {"term": {"search_keyword": {"value": expanded_q, "boost": 25}}},
                        {"term": {"category1": {"value": expanded_q, "boost": 20}}},
                        {"term": {"category2": {"value": expanded_q, "boost": 20}}},
                        {"match_phrase": {"title.nori": {"query": expanded_q, "boost": 15, "slop": 0}}},
                        {"match": {"title.nori": {"query": expanded_q, "operator": "and", "boost": 8}}},
                        {"multi_match": {"query": expanded_q, "fields": ["tags^3", "title^2", "summary^1", "detail_img_exp^1"], "type": "best_fields"}},
                    ],
                    "minimum_should_match": 1
                }
            })

            # 새로운 body 구성
            bool_query_expanded: dict[str, Any] = {"filter": filters, "must": must_queries_expanded}
            body_expanded = {
                "query": {"function_score": {
                    "query": {"bool": bool_query_expanded},
                    "functions": [
                        {"field_value_factor": {"field": "reviewCount", "missing": 0, "factor": 0.001, "modifier": "log1p"}},
                        {"field_value_factor": {"field": "rating", "missing": 0, "factor": 0.1}},
                        {"script_score": {"script": {"source": "10.0 / (doc['rank'].value + 1)"}}},
                    ],
                    "score_mode": "sum",
                    "boost_mode": "sum",
                }},
                "from": 0,
                "size": limit,
                "sort": es_sort,
                "aggs": {
                    "brands": {"terms": {"field": "brand.keyword", "size": 20}},
                    "price_ranges": {
                        "range": {
                            "field": "numericPrice",
                            "ranges": [
                                {"to": 10000}, {"from": 10000, "to": 50000},
                                {"from": 50000, "to": 100000}, {"from": 100000},
                            ],
                        }
                    },
                },
            }

            # 2차 검색 수행
            res = await es.search(index=get_index_name(), body=body_expanded)
            total_expanded = res["hits"]["total"]["value"]

            if total_expanded > total:
                logger.info(f"[Search] 2차 검색 성공! {total}개 → {total_expanded}개")
                total = total_expanded
                items = [_reshape_product(hit["_source"]) for hit in res["hits"]["hits"]]
            else:
                logger.info(f"[Search] 2차 검색 결과 미개선, 1차 결과 유지")

    result = {
        "items": items,
        "page": page,
        "limit": limit,
        "total": total,
        "totalPages": math.ceil(total / limit),
        "aggregations": res.get("aggregations", {}),
    }

    # ===== Redis 캐시 저장 (간결해짐) =====
    await redis_client.set_search_cache(cache_key, result)

    return result


@router.get("/{product_id}")
async def get_product_detail(
    product_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    # 먼저 string 타입으로 조회 (일반 상품)
    doc = await db["products_v3"].find_one({"_id": product_id})

    # 찾지 못하면 ObjectId 타입으로 조회 (Mock 데이터)
    if not doc:
        try:
            obj_id = ObjectId(product_id)
            doc = await db["products_v3"].find_one({"_id": obj_id})
        except Exception:
            pass

    if not doc:
        logger.warning(f"[Product Detail] Product NOT FOUND in products_v3: {product_id}")

        # Fallback: products 컬렉션에서도 찾아보기
        doc_fallback = await db["products"].find_one({"_id": obj_id})
        if doc_fallback:
            logger.info(f"[Product Detail] Found in products collection (fallback): {product_id}")
            result = _reshape_product(doc_fallback)
            result["detail_img"] = doc_fallback.get("detail_img", "")
            return result

        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다.")

    # 기본 상품 정보
    result = _reshape_product(doc)

    # Mock 데이터 전용 필드 추가 (상세 페이지용)
    result["detail_img"] = doc.get("detail_img", "")
    result["detail_img_exp"] = doc.get("detail_img_exp", "")
    result["reviews"] = doc.get("reviews", [])
    result["tags"] = doc.get("tags", [])
    result["search_keyword"] = doc.get("search_keyword", "")

    return result
