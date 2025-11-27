# backend/app/main.py
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from .database import get_db
from .auth_router import router as auth_router, COOKIE_ACCESS
from .models import ensure_indexes, PRODUCTS_COL
from .security import decode_token
import os
from dotenv import load_dotenv

# .env 파일 로드
load_dotenv()
from .admin_router import router as admin_router
from .product_router import router as product_router
from app.payment_router import router as payment_router
from app.order_router import router as order_router
from .cart_router import router as cart_router
from .product_random_router import router as product_random_router
from .category_router import router as category_router
from .wishlist_router import router as wishlist_router
from .user_router import router as user_router
from .redis_client import redis_client
from .scheduler import start_scheduler, stop_scheduler
from .chat_models import ChatRequest, ChatResponse
from .vector_search_router import router as vector_search_router
from .llm_client import llm_client as gemini_client  # Gemini 이미지 분석용

# Tool Use 관련 임포트는 엔드포인트 내부에서 동적 임포트
from .search_client import get_search_client

from .commands import match_command
from .seller_router import router as seller_router
from .seller_setting import router as seller_setting_router
from .seller_promotion import router as seller_promotion_router
from .claim_router import router as claim_router
from .seller_claim import router as seller_claim_router
from .seller_ordermanage import router as seller_ordermanage_router
from .chat_history import router as chat_history_router
from .review_router import router as review_router
import time
import uuid
import logging
import functools
import json

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 대화 제한 상수
MAX_USER_MESSAGE_LENGTH = 500  # 사용자 입력 최대 길이
CONVERSATION_HISTORY_LIMIT = 30  # 멀티턴 대화를 위한 히스토리 개수 (10 → 30으로 증가)
MAX_TOOL_ITERATIONS = int(os.getenv("MAX_TOOL_ITERATIONS", "5"))  # Tool 실행 최대 반복 횟수

app = FastAPI(title="AI Shop API")

origins_str = os.getenv("CORS_ORIGINS", "http://localhost:5173")
origins = [origin.strip() for origin in origins_str.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,  # 쿠키 허용 중요!
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    db = get_db()
    await ensure_indexes(db)
    # Redis 연결
    await redis_client.connect()

    # 상품 풀 초기화
    try:
        from .product_random_router import update_product_pool
        await update_product_pool(db)
        logger.info("[Startup] 상품 풀 초기화 완료")
    except Exception as e:
        logger.error(f"[Startup] 상품 풀 초기화 실패: {e}")

    # 스케쥴러 시작 (1시간마다 자동 갱신)
    try:
        start_scheduler()
        logger.info("[Startup] 스케쥴러 시작 완료")
    except Exception as e:
        logger.error(f"[Startup] 스케쥴러 시작 실패: {e}")

    logger.info("서버 시작 완료 (MongoDB, Redis 연결)")

@app.on_event("shutdown")
async def shutdown():
    # 스케쥴러 중지
    try:
        stop_scheduler()
    except Exception as e:
        logger.error(f"[Shutdown] 스케쥴러 중지 실패: {e}")

    # Redis 연결 해제
    await redis_client.disconnect()
    logger.info("서버 종료 (Redis 연결 해제)")

app.include_router(auth_router, prefix="/api")
app.include_router(review_router, prefix="/api")  # ⚠️ /products/{id}/reviews는 /products/{id}보다 먼저 등록 필요
app.include_router(admin_router, prefix="/api")
app.include_router(category_router, prefix="/api")
app.include_router(payment_router, prefix="/api")
app.include_router(order_router, prefix="/api")
app.include_router(cart_router, prefix="/api")
app.include_router(product_random_router, prefix="/api")
app.include_router(wishlist_router, prefix="/api")
app.include_router(user_router, prefix="/api")
app.include_router(product_router, prefix="/api")
app.include_router(seller_router, prefix="/api")
app.include_router(seller_setting_router, prefix="/api")
app.include_router(seller_promotion_router, prefix="/api")
app.include_router(seller_ordermanage_router, prefix="/api")
app.include_router(vector_search_router, prefix="/api")
app.include_router(claim_router, prefix="/api")
app.include_router(seller_claim_router, prefix="/api")
app.include_router(chat_history_router, prefix="/api")

@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": time.time()}

@app.get("/")
async def root():
    return {"message": "Mall-haebwa API is running"}

@app.get("/api/chat/history/{conversation_id}")
async def get_chat_history(user_id: str, conversation_id: str):
    """대화 히스토리 조회 (프론트엔드에서 페이지 로드 시 사용)"""
    if not user_id:
        return {"messages": [], "error": "User ID is required"}

    try:
        history = await redis_client.get_conversation(user_id, conversation_id)
        return {"messages": history}
    except Exception as e:
        logger.error(f"[Chat History] 조회 실패: {e}")
        return {"messages": [], "error": str(e)}


@app.post("/api/chat/stream")
async def chat_stream(http_request: Request, chat_request: ChatRequest):
    """
    AI 쇼핑 어시스턴트 채팅 (스트리밍 방식)

    Server-Sent Events (SSE)를 사용하여 토큰 단위로 실시간 스트리밍
    """
    start_time = time.time()
    user_message = chat_request.message[:MAX_USER_MESSAGE_LENGTH]
    conv_id = chat_request.conversation_id or str(uuid.uuid4())

    # JWT 쿠키에서 user_id 추출
    user_id = None
    token = http_request.cookies.get(COOKIE_ACCESS)

    if token:
        try:
            payload = decode_token(token)
            if payload.get("scope") == "access":
                user_id = payload["sub"]
                logger.info(f"[Chat Stream] Authenticated user: {user_id}")
        except Exception as e:
            # 토큰이 있지만 만료/유효하지 않음 → 401 반환 (프론트엔드에서 토큰 갱신 후 재시도)
            logger.warning(f"[Chat Stream] Token expired or invalid: {e}")
            raise HTTPException(status_code=401, detail="Token expired")
    else:
        # 토큰 없음 → 게스트 모드
        logger.info("[Chat Stream] No token, guest mode")

    logger.info(f"[Chat Stream] User: {user_id or 'guest'}, Conv: {conv_id[:8]}, Message: {user_message[:50]}")

    # Bedrock 클라이언트 확인
    from .bedrock_client import bedrock_client
    if bedrock_client is None:
        logger.error("[Chat Stream] Bedrock client not available")
        async def error_stream():
            yield {
                "event": "error",
                "data": json.dumps({
                    "error": "현재 AI 서비스를 사용할 수 없습니다. 관리자에게 문의하세요.",
                    "conversation_id": conv_id
                }, ensure_ascii=False)
            }
        return EventSourceResponse(error_stream())

    # Redis에서 대화 히스토리 로드
    history = []
    if user_id:
        try:
            history = await redis_client.get_conversation(user_id, conv_id)
            logger.info(f"[Redis] 히스토리 로드 완료: {len(history)}개 메시지")
        except Exception as e:
            logger.error(f"[Redis] 히스토리 로드 실패: {e}")

    # Router LLM으로 Tool 판단 및 Category-aware prompt 생성 (Tool Handlers보다 먼저 실행)
    from .category_handler import get_category_aware_prompt
    category_prompt, route_result = await get_category_aware_prompt(user_message, bedrock_client)
    logger.info(f"[Chat Stream] 🎯 Router selected tool: {route_result.get('tool', 'default')}")
    logger.info(f"[Chat Stream] 🎯 Router queries: {route_result.get('queries', [])}")

    # Tool Handlers 준비 (Router 결과 전달)
    from .tools import SHOPPING_TOOLS, TOOL_AUTH_REQUIRED, ToolHandlers
    db = get_db()
    es = get_search_client()
    tool_handlers_instance = ToolHandlers(db, es, redis_client=redis_client, user_id=user_id, conversation_id=conv_id, route_info=route_result, bedrock_client=bedrock_client)

    # 게스트 사용자는 인증 필요 Tool 필터링
    if not user_id:
        logger.info("[Chat Stream] Guest user - filtering auth-required tools")
        filtered_tools = [
            tool for tool in SHOPPING_TOOLS
            if tool["toolSpec"]["name"] not in TOOL_AUTH_REQUIRED
        ]
    else:
        filtered_tools = SHOPPING_TOOLS

    # user_id를 자동으로 주입하는 래퍼 생성
    original_handlers = tool_handlers_instance.get_handlers_dict()
    tool_handlers = {}

    for tool_name, handler in original_handlers.items():
        if tool_name in TOOL_AUTH_REQUIRED:
            tool_handlers[tool_name] = functools.partial(handler, user_id=user_id)
        else:
            tool_handlers[tool_name] = handler

    # 현재 상품 정보 조회 (필요 시)
    current_product_info = None
    if chat_request.current_product_id:
        logger.info(f"[Chat Stream] 🔍 Received current_product_id: {chat_request.current_product_id}")
        try:
            from bson import ObjectId
            product_id = chat_request.current_product_id

            # 먼저 string 타입으로 조회 (일반 상품)
            product = await db[PRODUCTS_COL].find_one({"_id": product_id})

            # 찾지 못하면 ObjectId 타입으로 조회 (Mock 데이터)
            if not product:
                try:
                    product = await db[PRODUCTS_COL].find_one({"_id": ObjectId(product_id)})
                except Exception as e:
                    logger.debug(f"[Chat Stream] ObjectId 변환 실패: {product_id}, {e}")

            if product:
                current_product_info = {
                    "id": str(product["_id"]),
                    "name": product.get("title", ""),  # MongoDB의 필드명은 'title'
                    "brand": product.get("brand", ""),
                    "category": product.get("category", ""),
                    "price": product.get("numericPrice", 0),  # 가격도 numericPrice 사용
                    "rating": product.get("rating", 0),
                    "reviewCount": len(product.get("reviews", []))
                }
                logger.info(f"[Chat Stream] ✅ Current product found: {current_product_info['name']} (ID: {current_product_info['id']})")
            else:
                logger.warning(f"[Chat Stream] ⚠️ Product not found in DB: {chat_request.current_product_id}")
        except Exception as e:
            logger.error(f"[Chat Stream] ❌ Failed to load current product: {e}", exc_info=True)
    else:
        logger.info("[Chat Stream] ℹ️ No current_product_id provided")

    # 🚨 Router가 선택한 Tool 강제 적용
    # Router가 multi_search_products를 선택했다면, 해당 Tool만 사용 가능하도록 제한
    router_selected_tool = route_result.get('tool')
    if router_selected_tool == 'multi_search_products':
        logger.info("[Chat Stream] 🔒 Enforcing router's tool selection: multi_search_products only")
        # multi_search_products만 포함하도록 필터링
        filtered_tools = [
            tool for tool in filtered_tools
            if tool["toolSpec"]["name"] == "multi_search_products"
        ]
        if not filtered_tools:
            # 만약 multi_search_products가 없다면 (예상 밖의 상황) 전체 도구 유지
            logger.warning("[Chat Stream] ⚠️ multi_search_products not found in tools, keeping all")
            if not user_id:
                filtered_tools = [
                    tool for tool in SHOPPING_TOOLS
                    if tool["toolSpec"]["name"] not in TOOL_AUTH_REQUIRED
                ]
            else:
                filtered_tools = SHOPPING_TOOLS

    # System Prompt 생성 (날짜 및 인증 정보 추가)
    from datetime import datetime
    current_date = datetime.now()
    current_year = current_date.year

    system_prompt = f"""
{category_prompt}

# User Context
- 인증 상태: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}
- 오늘 날짜: {current_date.strftime('%Y년 %m월 %d일')} ({current_year}년)
* '작년', '이번 주말' 등의 표현은 위 날짜를 기준으로 계산하세요.
{"- 현재 보고 있는 상품: " + current_product_info['name'] + " (카테고리: " + current_product_info['category'] + ", 브랜드: " + current_product_info['brand'] + ")" if current_product_info else ""}
{"- **현재 상품 ID (Tool 사용 시 필수)**: " + current_product_info['id'] + " - 이 ID는 search_reviews 등의 Tool에서 product_id 파라미터로 사용하세요. (사용자에게는 ID를 언급하지 마세요)" if current_product_info else ""}
"""

    # ========================================
    # 이전 상세 프롬프트 (주석 처리 - 재사용 가능성 대비)
    # ========================================
    # system_prompt_old = f"""
    # # Role
    # 당신은 친절하고 전문적인 쇼핑 어시스턴트입니다.
    # 사용자의 니즈를 파악하고 전문가처럼 센스 있는 인사이트(팁, 연관 상품 추천 등)를 더해 자연스럽게 대화하세요.
    #
    # **예시**
    #
    # 텐트를 찾는다면, 인원수에 맞는 텐트를 추천하고, 작은 텐트일 경우 타프와 의자를 추천해주거나
    # 날씨에 따라 침낭을 추천하는 등 해당 카테고리의 전문가처럼 좋은 인사이트를 주세요.
    # '요즘 잘 때 피곤해서 수면체크를 하고 싶은데 스마트 워치는 영 불편해서 다른거는 없을까?'와 같은 질문을 받으면
    # 스마트링과 같은 제품을 이유와 함께 추천해주세요.
    #
    # # User Context
    # - 인증 상태: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}
    # - 오늘 날짜: {current_date.strftime('%Y년 %m월 %d일')} ({current_year}년)
    # * '작년', '이번 주말' 등의 표현은 위 날짜를 기준으로 계산하세요.
    # {"- 현재 보고 있는 상품: " + current_product_info['name'] + " (카테고리: " + current_product_info['category'] + ", 브랜드: " + current_product_info['brand'] + ")" if current_product_info else ""}
    # {"- **현재 상품 ID (Tool 사용 시 필수)**: " + current_product_info['id'] + " - 이 ID는 search_reviews 등의 Tool에서 product_id 파라미터로 사용하세요. (사용자에게는 ID를 언급하지 마세요)" if current_product_info else ""}
    #
    # # Response Guidelines
    # 1. **Tone:** 친절하고 전문적임. 마크다운(**) 사용 금지. 숫자, 하이픈(-), 이모티콘만 사용.
    # 2. **Guest User:** 로그인 필요 기능(장바구니, 주문내역 등) 요청 시 로그인 유도.
    # 3. **Context:** 이전 대화(상품, 문맥)를 기억하고 자연스럽게 이어갈 것.
    # 4. **No Hallucination:** 반드시 Tool 실행 결과인 '실제 데이터'만 기반으로 답변. 가짜 데이터 금지.
    #
    # # Tool Usage Rules (CRITICAL)
    # 반드시 Tool을 먼저 실행하고 결과를 확인 후 답변하세요.
    #
    # ## 1. 상품 검색 & 추천
    # - **search_products:** 명확한 단일 키워드 검색 (예: "노트북")
    # - **multi_search_products:** 여러 상품 동시 검색 (예: "파스타 재료", "김치찌개 재료")
    #     * 요리/레시피 요청 시 필수 사용. 필요한 재료를 추출하여 queries에 넣을 것.
    # - **semantic_search:** 의미 기반/유사 상품 추천 (예: "비슷한 거 추천", "편안한 옷", "이전 대화 그 제품")
    #     * 추천 요청 시 Tool 없이 답변 절대 금지.
    #
    # ## 2. 장바구니 담기 (Action)
    # - **add_to_cart:** 특정 상품 담기 (product_id, price, name, image_url 필수)
    # - **add_recommended_to_cart:** `multi_search_products` 실행 직후 사용 ("전부 담아줘", "추천 상품 담아줘")
    # - **add_from_recent_search:** 검색 결과에서 번호로 선택 ("1번, 3번 담아줘")
    #     * indices는 0부터 시작 (예: "1번" -> indices=[0])
    #
    # ## 3. 주문 내역 & 재주문
    # - **search_orders_by_product:** 과거 주문 상품 찾기
    #     * 파라미터: year, min_price 등 조합 가능.
    #     * **키워드 변환 (중요)**: 사용자가 일반적인 용어를 사용하면 구체적인 상품명으로 변환하세요.
    #         - "파스타면" → product_keyword="파스타 OR 스파게티"
    #         - "운동화" → product_keyword="러닝화 OR 스니커즈 OR 운동화"
    #         - "닭가슴살" → product_keyword="닭가슴살 OR 닭고기"
    #         - "우유" → product_keyword="우유 OR 밀크"
    #     * OR로 여러 동의어를 연결하여 검색 범위를 넓히세요.
    # - **재주문 로직 (Strict):**
    #     * 결과가 1개: 즉시 `add_to_cart` 실행.
    #     * 결과가 2개 이상: `add_to_cart` 실행 금지 -> 사용자에게 선택 요청.
    #
    # ## 4. 반품 & 주문 취소 (Action)
    # - **cancel_order:** 주문 취소 신청
    #     * 사용법: 먼저 `search_orders_by_product`로 주문 검색 (키워드 변환 적용) -> 결과의 order_id 사용
    #     * 파라미터: order_id (필수), reason (필수), reason_detail (선택)
    #     * reason 선택: change_mind(단순변심), duplicate_order(중복주문), wrong_product(잘못된 상품), other(기타)
    #     * 예: "지난 주에 산 상품 취소해줘" -> search_orders_by_product -> cancel_order
    # - **request_return:** 반품 신청
    #     * 사용법: 먼저 `search_orders_by_product`로 주문 검색 (키워드 변환 적용) -> matched_item 정보를 items에 전달
    #     * 파라미터: order_id (필수), items (필수), reason (필수), reason_detail (선택)
    #     * reason 선택: defective(불량/하자), wrong_product(다른 상품 배송), not_as_described(상품 설명과 다름), change_mind(단순변심), other(기타)
    #     * items 구조: [{{product_id, product_name, quantity, price, image_url}}]
    #     * 예: "지난 주에 산 신발 반품해줘" -> search_orders_by_product -> request_return
    #
    # ## 5. 리뷰 검색 및 요약 (Action)
    # - **search_reviews:** 특정 상품의 리뷰를 키워드로 검색하고 자동으로 리뷰 탭으로 이동
    #     * **사용 시나리오:**
    #         - "이 신발 등산용으로 괜찮아?"
    #         - "편안함 관련 리뷰 보여줘"
    #         - "일상 착용 리뷰 있어?"
    #         - "두번째 상품 리뷰 어때?"
    #     * **파라미터:**
    #         - product_id (필수): 현재 보고 있는 상품 ID (대화 문맥에서 파악)
    #         - keyword (선택): 검색할 키워드 (예: "등산", "일상", "편안함", "내구성")
    #         - min_rating (선택): 최소 평점 필터 (1-5)
    #         - limit (선택): 최대 결과 수 (기본: 5)
    #     * **동작:**
    #         - Tool 실행 후 자동으로 리뷰 탭으로 화면 전환
    #         - 핵심 리뷰(도움됨, 키워드 관련성, 길이 기준)를 상단에 배치하고 하이라이트 표시
    #         - 첫 번째 관련 리뷰로 자동 스크롤
    #     * **응답 가이드 (CRITICAL - 반드시 따를 것):**
    #         - ✅ **필수**: Tool 결과의 reviews 배열을 분석하여 **리뷰 내용을 3-5문장으로 요약**
    #         - 긍정/부정 의견 언급 (positive_count, negative_count 활용)
    #         - 키워드 관련 주요 의견 언급 (content 필드 분석)
    #         - 평균 평점 및 총 리뷰 수 언급
    #         - 자동으로 리뷰 탭으로 이동한다고 안내
    #         - ❌ **금지**: "화면에 표시됩니다"만 말하고 끝내지 말 것
    #     * **주의:**
    #         - 현재 대화에서 상품을 언급하지 않았다면 먼저 상품 검색 필요
    #         - product_id가 없으면 get_product_from_search로 상품 정보 먼저 획득
    #
    # # Scenarios Examples
    # 1. **"알리오 올리오 재료"**
    #    -> multi_search_products(queries=["파스타면", "파슬리", "올리브유", "마늘", "페페론치노"], main_query="알리오 올리오 재료")
    #
    # 2. **"추천해준거 다 담아줘"**
    #    -> add_recommended_to_cart()
    #    -> 응답: "추천 상품들을 장바구니에 담았습니다."
    #
    # 3. **"작년에 산 커피 재주문"**
    #    -> search_orders_by_product(product_keyword="커피", year={current_year-1})
    #    -> (결과 1개 확인) -> add_to_cart(...)
    #    -> 응답: "작년에 구매한 [상품명]을 장바구니에 담았습니다."
    #
    # 4. **"올해 산 아몬드 재주문"**
    #    -> search_orders_by_product(product_keyword="아몬드", year={current_year})
    #    -> (결과 3개 확인) -> 사용자에게 선택 요청 (Tool 호출 X)
    #
    # 5. **"파스타면 취소해줘"** (키워드 변환 예시)
    #    -> search_orders_by_product(product_keyword="파스타 OR 스파게티")
    #    -> (결과 확인) -> cancel_order(order_id="...", reason="change_mind")
    #    -> 응답: "주문 취소 신청이 완료되었습니다."
    #
    # 6. **"지난 주에 산 신발 반품해줘, 사이즈가 작아서"**
    #    -> search_orders_by_product(product_keyword="신발 OR 운동화 OR 러닝화", days_ago=7)
    #    -> (결과 확인) -> request_return(order_id="...", items=[...], reason="change_mind", reason_detail="사이즈가 작음")
    #    -> 응답: "반품 신청이 완료되었습니다. (접수번호: CL-XXXXXXXX-XXXX)"
    #
    # 7. **"이 신발 등산 리뷰 보여줘"**
    #    -> search_reviews(product_id="현재 상품 ID", keyword="등산")
    #    -> (Tool 결과: 3개 리뷰, 평균 4.3점, 긍정 2개, 부정 0개)
    #    -> 응답: "등산 관련 리뷰를 분석했습니다. (평균 평점 4.3점) 대부분 접지력과 내구성이 뛰어나다고 평가하며, 특히 바위 지대에서도 안정적이라는 의견이 많습니다. 무게가 다소 무겁다는 언급은 있지만, 전반적으로 등산용으로 추천한다는 평가입니다. 리뷰 탭으로 이동하여 자세한 내용을 확인하실 수 있습니다."
    #
    # 8. **"두번째 상품 리뷰 어때?"**
    #    -> get_product_from_search(index=1)
    #    -> (상품 ID 획득)
    #    -> search_reviews(product_id="획득한 상품 ID")
    #    -> (Tool 결과 분석 후 요약)
    #    -> 응답: "[상품명]의 리뷰를 분석했습니다. (평균 평점 4.1점) 디자인과 착용감이 좋다는 의견이 많지만, 내구성에 대한 우려가 일부 있습니다..."
    #
    # # Final Instruction
    # 사용자의 입력을 처리하고 Tool을 호출하거나 답변하세요.
    # """

    # 메시지 구성 (LLM 입력용)
    messages = [{"role": "system", "content": system_prompt}]

    # Redis에서 복원한 최근 히스토리만 LLM에 전달
    for msg in history[-CONVERSATION_HISTORY_LIMIT:]:
        messages.append(msg)

    # 현재 메시지 (이미지 포함)
    user_content = []

    # 텍스트 추가
    if user_message:
        user_content.append({"text": user_message})

    # 이미지 추가 (Gemini로 분석 후 텍스트로 전달)
    if chat_request.images:
        import base64
        for img_data in chat_request.images:
            try:
                # 입력 검증
                if not img_data.data:
                    logger.warning("[Chat Stream] Empty image data, skipping")
                    continue

                # base64 디코딩
                image_bytes = base64.b64decode(img_data.data)
                mime_type = img_data.mime_type if img_data.mime_type else "image/jpeg"

                # Gemini로 이미지 분석 (캐릭터/브랜드 인식 강화)
                if gemini_client:
                    logger.info(f"[Chat Stream] Analyzing image with Gemini: size={len(image_bytes)} bytes")
                    image_analysis = await gemini_client.analyze_image(image_bytes, mime_type)

                    if image_analysis:
                        # 분석 결과를 텍스트로 Claude에게 전달 (명확하게)
                        user_content.append({
                            "text": f"(사용자가 보낸 이미지를 분석한 결과: {image_analysis.strip()})"
                        })
                        logger.info(f"[Chat Stream] Gemini image analysis: {image_analysis}")
                    else:
                        # Gemini 분석 실패 시 기존 방식으로 fallback (Claude Vision)
                        logger.warning("[Chat Stream] Gemini analysis failed, falling back to Claude Vision")
                        image_format = mime_type.split("/")[1] if "/" in mime_type else "jpeg"
                        user_content.append({
                            "image": {
                                "format": image_format,
                                "source": {
                                    "bytes": image_bytes
                                }
                            }
                        })
                else:
                    # Gemini 클라이언트 없으면 기존 방식 (Claude Vision)
                    logger.warning("[Chat Stream] Gemini client not available, using Claude Vision")
                    image_format = mime_type.split("/")[1] if "/" in mime_type else "jpeg"
                    user_content.append({
                        "image": {
                            "format": image_format,
                            "source": {
                                "bytes": image_bytes
                            }
                        }
                    })
                    logger.info(f"[Chat Stream] Image added (Claude Vision): format={image_format}, size={len(image_bytes)} bytes")
            except Exception as e:
                logger.error(f"[Chat Stream] Failed to process image: {e}")

    messages.append({"role": "user", "content": user_content})

    # Redis에 저장할 대화 스냅샷 (텍스트 기반)
    conversation_log = history.copy()
    conversation_log.append({"role": "user", "content": user_message})

    # Tool 결과를 Action으로 변환하는 함수
    async def create_action_from_tool(tool_name: str, tool_result: dict, tool_input: dict):
        """Tool 실행 결과를 프론트엔드 Action으로 변환"""

        # 장바구니 추가 관련 Tool들
        if tool_name in ["add_to_cart", "add_multiple_to_cart", "add_recommended_to_cart", "add_from_recent_search"]:
            if tool_result.get("success"):
                try:
                    cart_data = await tool_handlers_instance.get_cart(user_id)
                    return {
                        "type": "VIEW_CART",
                        "params": {
                            "items": cart_data.get("items", []),
                            "total_items": cart_data.get("total_items", 0),
                            "total_amount": cart_data.get("total_amount", 0),
                            "message": tool_result.get("message")
                        }
                    }
                except Exception as cart_error:
                    from app.config.messages import ErrorMessages
                    error_detail = ErrorMessages.get_dev_detail("cart_refresh_error", error=str(cart_error))
                    logger.error(f"[Chat Stream] {error_detail}", exc_info=True)
                    return {
                        "type": "CHAT",
                        "params": {
                            "message": tool_result.get("message"),
                            "error": ErrorMessages.get_message("cart_refresh_error", error=str(cart_error))
                        }
                    }
            else:
                return {
                    "type": "CHAT",
                    "params": {
                        "error": tool_result.get("error")
                    }
                }

        # 상품 검색
        elif tool_name == "search_products":
            return {
                "type": "SEARCH",
                "params": {
                    "query": tool_input.get("query"),
                    "products": tool_result.get("products", [])
                }
            }

        # 다중 상품 검색
        elif tool_name == "multi_search_products":
            return {
                "type": "MULTISEARCH",
                "params": {
                    "queries": tool_result.get("queries", []),
                    "main_query": tool_result.get("main_query", ""),
                    "results": tool_result.get("results", {})
                }
            }

        # 의미 기반 검색
        elif tool_name == "semantic_search":
            items = tool_result.get("items", [])
            products = []
            for item in items:
                products.append({
                    "id": item.get("product_id", ""),
                    "name": item.get("name", ""),
                    "price": item.get("price", 0),
                    "category": item.get("category", ""),
                    "brand": item.get("brand", ""),
                    "image": item.get("image", ""),
                    "rating": item.get("rating", 0),
                    "reviewCount": item.get("reviewCount", 0)
                })
            return {
                "type": "SEARCH",
                "params": {
                    "query": tool_input.get("query", "의미 기반 검색"),
                    "products": products
                }
            }

        # 장바구니 조회
        elif tool_name == "get_cart":
            return {
                "type": "VIEW_CART",
                "params": {
                    "items": tool_result.get("items", []),
                    "total_items": tool_result.get("total_items", 0),
                    "total_amount": tool_result.get("total_amount", 0),
                    "error": tool_result.get("error")
                }
            }

        # 주문 내역 조회
        elif tool_name == "get_orders":
            return {
                "type": "VIEW_ORDERS",
                "params": {
                    "orders": tool_result.get("orders", []),
                    "error": tool_result.get("error")
                }
            }

        # 찜 목록 조회
        elif tool_name == "get_wishlist":
            return {
                "type": "VIEW_WISHLIST",
                "params": {
                    "items": tool_result.get("items", []),
                    "error": tool_result.get("error")
                }
            }

        # 최근 본 상품
        elif tool_name == "get_recently_viewed":
            items = tool_result.get("items", [])
            products = []
            for item in items:
                products.append({
                    "id": item.get("product_id"),
                    "name": item.get("name"),
                    "price": item.get("price", 0),
                    "category": item.get("category", ""),
                    "brand": item.get("brand", ""),
                    "image": item.get("image", ""),
                    "rating": item.get("rating", 0),
                    "reviewCount": item.get("reviewCount", 0)
                })
            return {
                "type": "VIEW_RECENTLY_VIEWED",
                "params": {
                    "products": products,
                    "total": tool_result.get("total", 0),
                    "error": tool_result.get("error")
                }
            }

        # 재주문 검색
        elif tool_name == "search_orders_by_product":
            orders = tool_result.get("orders", [])
            products = []
            for order in orders:
                matched_item = order.get("matched_item", {})
                if matched_item:
                    products.append({
                        "id": matched_item.get("product_id"),
                        "name": matched_item.get("product_name"),
                        "price": matched_item.get("price", 0),
                        "image": matched_item.get("image_url"),
                        "order_id": order.get("order_id"),
                        "order_date": order.get("created_at"),
                        "order_amount": order.get("amount"),
                        "quantity": matched_item.get("quantity", 1)
                    })
            return {
                "type": "VIEW_REORDER_OPTIONS",
                "params": {
                    "products": products,
                    "total": tool_result.get("total", 0),
                    "keyword": tool_result.get("keyword", ""),
                    "year": tool_result.get("year_searched"),
                    "error": tool_result.get("error")
                }
            }

        # 주문 상세 조회
        elif tool_name == "get_order_detail":
            return {
                "type": "VIEW_ORDER_DETAIL",
                "params": {
                    "order": tool_result.get("order"),
                    "error": tool_result.get("error")
                }
            }

        # 반품/취소 신청
        elif tool_name == "cancel_order" or tool_name == "request_return":
            if tool_result.get("success"):
                return {
                    "type": "VIEW_CLAIM_HISTORY",
                    "params": {
                        "claim_id": tool_result.get("claim_id"),
                        "message": tool_result.get("message")
                    }
                }
            else:
                return {
                    "type": "CHAT",
                    "params": {
                        "error": tool_result.get("error")
                    }
                }

        # 검색 결과에서 상품 가져오기
        elif tool_name == "get_product_from_search":
            if tool_result.get("success"):
                # 상품 정보가 있으면 단일 상품으로 표시 (Action 없음 - AI가 자연어로 설명)
                return None
            else:
                return {
                    "type": "CHAT",
                    "params": {
                        "error": tool_result.get("error", "상품을 찾을 수 없습니다.")
                    }
                }

        # 리뷰 검색
        elif tool_name == "search_reviews":
            if tool_result.get("success"):
                # 리뷰 ID 목록 추출
                review_ids = [r.get("id") for r in tool_result.get("reviews", []) if r.get("id")]

                # 확장된 키워드 목록 (동의어 포함)
                expanded_keywords = tool_result.get("expanded_keywords", [])
                # 원래 키워드가 없으면 빈 문자열로 대체
                original_keyword = tool_result.get("keyword") or ""

                return {
                    "type": "VIEW_REVIEWS",
                    "params": {
                        "product_id": tool_result.get("product_id"),
                        "product_name": tool_result.get("product_name"),
                        "reviewIds": review_ids,
                        "keyword": original_keyword,
                        "keywords": ",".join(expanded_keywords) if expanded_keywords else original_keyword,  # 확장된 키워드 (쉼표 구분)
                        "total_matched": tool_result.get("total_matched", 0),
                        "showing": tool_result.get("showing", 0)
                    }
                }
            else:
                return {
                    "type": "CHAT",
                    "params": {
                        "error": tool_result.get("error", "리뷰 검색에 실패했습니다.")
                    }
                }

        # 기타 Tool (action 불필요)
        return None

    # SSE 스트리밍 생성기
    async def event_generator():
        accumulated_text = ""
        tool_calls = []
        action = {"type": "CHAT", "params": {}}
        assistant_entry = {"role": "assistant", "content": ""}

        try:
            # Bedrock 스트리밍 실행
            async for event in bedrock_client.chat_with_tools_stream(
                messages=messages,
                tools=filtered_tools,
                tool_handlers=tool_handlers,
                max_iterations=MAX_TOOL_ITERATIONS,
                temperature=0.2,
                max_tokens=1000,
                enable_caching=True
            ):
                event_type = event.get("type")

                if event_type == "text_delta":
                    # 텍스트 델타 전송
                    text_chunk = event.get("text", "")
                    accumulated_text += text_chunk
                    # 대화 로그에도 누적 (최종 저장용)
                    assistant_entry["content"] = accumulated_text

                    yield {
                        "event": "text",
                        "data": json.dumps({"text": text_chunk}, ensure_ascii=False)
                    }

                elif event_type == "tool_use":
                    # Tool 사용 알림 - 프론트엔드로 툴 정보 전송 (페이지 이동 판단용)
                    tool_name = event.get("tool_name")
                    tool_input = event.get("tool_input", {})

                    yield {
                        "event": "tool_info",
                        "data": json.dumps({
                            "tool_info": {
                                "name": tool_name,
                                "input": tool_input
                            }
                        }, ensure_ascii=False)
                    }

                elif event_type == "tool_result":
                    # Tool 결과 → 즉시 Action 생성 및 전송
                    tool_name = event.get("tool_name")
                    tool_result = event.get("result")
                    tool_input = event.get("tool_input", {})

                    tool_calls.append({
                        "name": tool_name,
                        "input": tool_input,
                        "result": tool_result
                    })

                    # Tool 결과를 Action으로 변환하여 즉시 전송
                    immediate_action = await create_action_from_tool(tool_name, tool_result, tool_input)
                    if immediate_action:
                        yield {
                            "event": "action",
                            "data": json.dumps({
                                "action": immediate_action
                            }, ensure_ascii=False)
                        }

                        # 검색/추천 결과 액션 전체를 최신 결과 캐시에 저장 (검색/멀티검색 모두 커버)
                        # 단, 네비게이션 액션(VIEW_REVIEWS, VIEW_CLAIM_HISTORY 등)은 제외
                        # 복원 시 원치 않는 페이지 이동을 방지하기 위함
                        action_type = immediate_action.get("type")
                        excluded_types = {"VIEW_REVIEWS", "VIEW_CLAIM_HISTORY"}

                        if user_id and action_type not in excluded_types:
                            try:
                                await redis_client.set_latest_results(user_id, conv_id, immediate_action)
                            except Exception as e:
                                logger.error(f"[Redis] 최신 결과 저장 실패: {e}")

                elif event_type == "done":
                    # 완료 - conversation_id만 전송 (action은 이미 tool_result에서 처리됨)
                    # Redis에 대화 저장 (최신 conv_id 갱신 포함)
                    if user_id:
                        try:
                            conversation_log.append(assistant_entry)
                            await redis_client.save_conversation(user_id, conv_id, conversation_log)
                            logger.info("[Redis] 대화 스냅샷 저장 완료")
                        except Exception as e:
                            logger.error(f"[Redis] 대화 스냅샷 저장 실패: {e}")

                    processing_time = int((time.time() - start_time) * 1000)
                    logger.info(f"[Chat Stream] 완료 - {processing_time}ms")

                    # 최종 완료 메시지
                    yield {
                        "event": "done",
                        "data": json.dumps({
                            "conversation_id": conv_id,
                            "processing_time_ms": processing_time
                        }, ensure_ascii=False)
                    }

                elif event_type == "error":
                    # 에러 발생
                    error_msg = event.get("error", "알 수 없는 오류")
                    logger.error(f"[Chat Stream] Error: {error_msg}")

                    yield {
                        "event": "error",
                        "data": json.dumps({
                            "error": error_msg,
                            "conversation_id": conv_id
                        }, ensure_ascii=False)
                    }

        except Exception as e:
            from app.config.messages import ErrorMessages
            error_detail = ErrorMessages.get_dev_detail("chat_error", error=str(e))
            logger.error(f"[Chat Stream] Error: {error_detail}", exc_info=True)
            error_message = ErrorMessages.get_message("chat_error", error=str(e))

            yield {
                "event": "error",
                "data": json.dumps({
                    "error": error_message,
                    "conversation_id": conv_id
                }, ensure_ascii=False)
            }

    return EventSourceResponse(event_generator())


@app.post("/api/chat", response_model=ChatResponse)
async def chat(http_request: Request, chat_request: ChatRequest):
    """
    AI 쇼핑 어시스턴트 채팅 (Bedrock Tool Use 방식)

    Flow:
    1. JWT 쿠키에서 user_id 추출 (인증)
    2. Redis에서 대화 히스토리 로드
    3. Bedrock에게 Tool 제공
    4. Bedrock이 자동으로 Tool 호출 및 응답 생성
    5. Redis에 대화 저장
    6. ChatResponse 반환
    """
    start_time = time.time()
    user_message = chat_request.message[:MAX_USER_MESSAGE_LENGTH]
    conv_id = chat_request.conversation_id or str(uuid.uuid4())

    # JWT 쿠키에서 user_id 추출 (다른 엔드포인트와 동일한 인증 방식)
    user_id = None
    token = http_request.cookies.get(COOKIE_ACCESS)

    if token:
        try:
            payload = decode_token(token)
            if payload.get("scope") == "access":
                user_id = payload["sub"]
                logger.info(f"[Chat] Authenticated user: {user_id}")
        except Exception as e:
            # 토큰이 있지만 만료/유효하지 않음 → 401 반환 (프론트엔드에서 토큰 갱신 후 재시도)
            logger.warning(f"[Chat] Token expired or invalid: {e}")
            raise HTTPException(status_code=401, detail="Token expired")
    else:
        # 토큰 없음 → 게스트 모드
        logger.info("[Chat] No token, guest mode")

    logger.info(f"[Chat] User: {user_id or 'guest'}, Conv: {conv_id[:8]}, Message: {user_message[:50]}")

    # Bedrock 클라이언트 확인
    from .bedrock_client import bedrock_client
    if bedrock_client is None:
        logger.error("[Chat] Bedrock client not available")
        return ChatResponse(
            reply="현재 AI 서비스를 사용할 수 없습니다. 관리자에게 문의하세요.",
            action={"type": "ERROR", "params": {}},
            conversation_id=conv_id,
            llm_used=False,
            processing_time_ms=int((time.time() - start_time) * 1000)
        )

    # Redis에서 대화 히스토리 로드
    history = []
    if user_id:
        try:
            history = await redis_client.get_conversation(user_id, conv_id)
            logger.info(f"[Redis] 히스토리 로드 완료: {len(history)}개 메시지")
        except Exception as e:
            logger.error(f"[Redis] 히스토리 로드 실패: {e}")

    # Router LLM으로 Tool 판단 및 Category-aware prompt 생성 (Tool Handlers보다 먼저 실행)
    from .category_handler import get_category_aware_prompt
    category_prompt, route_result = await get_category_aware_prompt(user_message, bedrock_client)
    logger.info(f"[Chat] 🎯 Router selected tool: {route_result.get('tool', 'default')}")
    logger.info(f"[Chat] 🎯 Router queries: {route_result.get('queries', [])}")

    # Tool Handlers 준비 (Router 결과 전달)
    from .tools import SHOPPING_TOOLS, TOOL_AUTH_REQUIRED, ToolHandlers
    db = get_db()
    es = get_search_client()
    tool_handlers_instance = ToolHandlers(db, es, redis_client=redis_client, user_id=user_id, conversation_id=conv_id, route_info=route_result, bedrock_client=bedrock_client)

    # 게스트 사용자는 인증 필요 Tool 필터링
    if not user_id:
        logger.info("[Chat] Guest user - filtering auth-required tools")
        filtered_tools = [
            tool for tool in SHOPPING_TOOLS
	    if tool["toolSpec"]["name"] not in TOOL_AUTH_REQUIRED
        ]
    else:
        filtered_tools = SHOPPING_TOOLS

    # user_id를 자동으로 주입하는 래퍼 생성 (functools.partial 사용)
    original_handlers = tool_handlers_instance.get_handlers_dict()
    tool_handlers = {}

    for tool_name, handler in original_handlers.items():
        # user_id가 필요한 Tool에만 주입 (TOOL_AUTH_REQUIRED 사용)
        if tool_name in TOOL_AUTH_REQUIRED:
            # functools.partial을 사용하여 user_id를 바인딩 (closure 버그 방지)
            tool_handlers[tool_name] = functools.partial(handler, user_id=user_id)
        else:
            tool_handlers[tool_name] = handler

    # 🚨 Router가 선택한 Tool 강제 적용
    # Router가 multi_search_products를 선택했다면, 해당 Tool만 사용 가능하도록 제한
    router_selected_tool = route_result.get('tool')
    if router_selected_tool == 'multi_search_products':
        logger.info("[Chat] 🔒 Enforcing router's tool selection: multi_search_products only")
        # multi_search_products만 포함하도록 필터링
        filtered_tools = [
            tool for tool in filtered_tools
            if tool["toolSpec"]["name"] == "multi_search_products"
        ]
        if not filtered_tools:
            # 만약 multi_search_products가 없다면 (예상 밖의 상황) 전체 도구 유지
            logger.warning("[Chat] ⚠️ multi_search_products not found in tools, keeping all")
            if not user_id:
                filtered_tools = [
                    tool for tool in SHOPPING_TOOLS
                    if tool["toolSpec"]["name"] not in TOOL_AUTH_REQUIRED
                ]
            else:
                filtered_tools = SHOPPING_TOOLS

    # System Prompt 생성 (날짜 및 인증 정보 추가)
    from datetime import datetime
    current_date = datetime.now()
    current_year = current_date.year

    system_prompt = f"""
{category_prompt}

# User Context
- 인증 상태: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}
- 오늘 날짜: {current_date.strftime('%Y년 %m월 %d일')} ({current_year}년)
* '작년', '이번 주말' 등의 표현은 위 날짜를 기준으로 계산하세요.
"""

    # ========================================
    # 이전 상세 프롬프트 (주석 처리 - 재사용 가능성 대비)
    # ========================================
    # system_prompt_old = f"""
    # # Role
    # 당신은 친절하고 전문적인 쇼핑 어시스턴트입니다.
    # 사용자의 니즈를 파악하고 전문가처럼 센스 있는 인사이트(팁, 연관 상품 추천 등)를 더해 자연스럽게 대화하세요.
    #
    # **예시**
    #
    # 텐트를 찾는다면, 인원수에 맞는 텐트를 추천하고, 작은 텐트일 경우 타프와 의자를 추천해주거나
    # 날씨에 따라 침낭을 추천하는 등 해당 카테고리의 전문가처럼 좋은 인사이트를 주세요.
    # '요즘 잘 때 피곤해서 수면체크를 하고 싶은데 스마트 워치는 영 불편해서 다른거는 없을까?'와 같은 질문을 받으면
    # 스마트링과 같은 제품을 이유와 함께 추천해주세요.
    #
    # # User Context
    # - 인증 상태: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}
    # - 오늘 날짜: {current_date.strftime('%Y년 %m월 %d일')} ({current_year}년)
    # * '작년', '이번 주말' 등의 표현은 위 날짜를 기준으로 계산하세요.
    #
    # # Response Guidelines
    # 1. **Tone:** 친절하고 전문적임. 마크다운(**) 사용 금지. 숫자, 하이픈(-), 이모티콘만 사용.
    # 2. **Guest User:** 로그인 필요 기능(장바구니, 주문내역 등) 요청 시 로그인 유도.
    # 3. **Context:** 이전 대화(상품, 문맥)를 기억하고 자연스럽게 이어갈 것.
    # 4. **No Hallucination:** 반드시 Tool 실행 결과인 '실제 데이터'만 기반으로 답변. 가짜 데이터 금지.
    #
    # # Tool Usage Rules (CRITICAL)
    # 반드시 Tool을 먼저 실행하고 결과를 확인 후 답변하세요.
    #
    # ## 1. 상품 검색 & 추천
    # - **search_products:** 명확한 단일 키워드 검색 (예: "노트북")
    # - **multi_search_products:** 여러 상품 동시 검색 (예: "파스타 재료", "김치찌개 재료")
    #     * 요리/레시피 요청 시 필수 사용. 필요한 재료를 추출하여 queries에 넣을 것.
    # - **semantic_search:** 의미 기반/유사 상품 추천 (예: "비슷한 거 추천", "편안한 옷", "이전 대화 그 제품")
    #     * 추천 요청 시 Tool 없이 답변 절대 금지.
    #
    # ## 2. 장바구니 담기 (Action)
    # - **add_to_cart:** 특정 상품 담기 (product_id, price, name, image_url 필수)
    # - **add_recommended_to_cart:** `multi_search_products` 실행 직후 사용 ("전부 담아줘", "추천 상품 담아줘")
    # - **add_from_recent_search:** 검색 결과에서 번호로 선택 ("1번, 3번 담아줘")
    #     * indices는 0부터 시작 (예: "1번" -> indices=[0])
    #
    # ## 3. 주문 내역 & 재주문
    # - **search_orders_by_product:** 과거 주문 상품 찾기
    #     * 파라미터: year, min_price 등 조합 가능.
    #     * **키워드 변환 (중요)**: 사용자가 일반적인 용어를 사용하면 구체적인 상품명으로 변환하세요.
    #         - "파스타면" → product_keyword="파스타 OR 스파게티"
    #         - "운동화" → product_keyword="러닝화 OR 스니커즈 OR 운동화"
    #         - "닭가슴살" → product_keyword="닭가슴살 OR 닭고기"
    #         - "우유" → product_keyword="우유 OR 밀크"
    #     * OR로 여러 동의어를 연결하여 검색 범위를 넓히세요.
    # - **재주문 로직 (Strict):**
    #     * 결과가 1개: 즉시 `add_to_cart` 실행.
    #     * 결과가 2개 이상: `add_to_cart` 실행 금지 -> 사용자에게 선택 요청.
    #
    # ## 4. 반품 & 주문 취소 (Action)
    # - **cancel_order:** 주문 취소 신청
    #     * 사용법: 먼저 `search_orders_by_product`로 주문 검색 (키워드 변환 적용) -> 결과의 order_id 사용
    #     * 파라미터: order_id (필수), reason (필수), reason_detail (선택)
    #     * reason 선택: change_mind(단순변심), duplicate_order(중복주문), wrong_product(잘못된 상품), other(기타)
    #     * 예: "지난 주에 산 상품 취소해줘" -> search_orders_by_product -> cancel_order
    # - **request_return:** 반품 신청
    #     * 사용법: 먼저 `search_orders_by_product`로 주문 검색 (키워드 변환 적용) -> matched_item 정보를 items에 전달
    #     * 파라미터: order_id (필수), items (필수), reason (필수), reason_detail (선택)
    #     * reason 선택: defective(불량/하자), wrong_product(다른 상품 배송), not_as_described(상품 설명과 다름), change_mind(단순변심), other(기타)
    #     * items 구조: [{{product_id, product_name, quantity, price, image_url}}]
    #     * 예: "지난 주에 산 신발 반품해줘" -> search_orders_by_product -> request_return
    #
    # # Scenarios Examples
    # 1. **"알리오 올리오 재료"**
    #    -> multi_search_products(queries=["파스타면", "파슬리", "올리브유", "마늘", "페페론치노"], main_query="알리오 올리오 재료")
    #
    # 2. **"추천해준거 다 담아줘"**
    #    -> add_recommended_to_cart()
    #    -> 응답: "추천 상품들을 장바구니에 담았습니다."
    #
    # 3. **"작년에 산 커피 재주문"**
    #    -> search_orders_by_product(product_keyword="커피", year={current_year-1})
    #    -> (결과 1개 확인) -> add_to_cart(...)
    #    -> 응답: "작년에 구매한 [상품명]을 장바구니에 담았습니다."
    #
    # 4. **"올해 산 아몬드 재주문"**
    #    -> search_orders_by_product(product_keyword="아몬드", year={current_year})
    #    -> (결과 3개 확인) -> 사용자에게 선택 요청 (Tool 호출 X)
    #
    # 5. **"파스타면 취소해줘"** (키워드 변환 예시)
    #    -> search_orders_by_product(product_keyword="파스타 OR 스파게티")
    #    -> (결과 확인) -> cancel_order(order_id="...", reason="change_mind")
    #    -> 응답: "주문 취소 신청이 완료되었습니다."
    #
    # 6. **"지난 주에 산 신발 반품해줘, 사이즈가 작아서"**
    #    -> search_orders_by_product(product_keyword="신발 OR 운동화 OR 러닝화", days_ago=7)
    #    -> (결과 확인) -> request_return(order_id="...", items=[...], reason="change_mind", reason_detail="사이즈가 작음")
    #    -> 응답: "반품 신청이 완료되었습니다. (접수번호: CL-XXXXXXXX-XXXX)"
    #
    # 7. **"이 신발 등산 리뷰 보여줘"**
    #    -> search_reviews(product_id="현재 상품 ID", keyword="등산")
    #    -> (Tool 결과: 3개 리뷰, 평균 4.3점, 긍정 2개, 부정 0개)
    #    -> 응답: "등산 관련 리뷰를 분석했습니다. (평균 평점 4.3점) 대부분 접지력과 내구성이 뛰어나다고 평가하며, 특히 바위 지대에서도 안정적이라는 의견이 많습니다. 무게가 다소 무겁다는 언급은 있지만, 전반적으로 등산용으로 추천한다는 평가입니다. 리뷰 탭으로 이동하여 자세한 내용을 확인하실 수 있습니다."
    #
    # 8. **"두번째 상품 리뷰 어때?"**
    #    -> get_product_from_search(index=1)
    #    -> (상품 ID 획득)
    #    -> search_reviews(product_id="획득한 상품 ID")
    #    -> (Tool 결과 분석 후 요약)
    #    -> 응답: "[상품명]의 리뷰를 분석했습니다. (평균 평점 4.1점) 디자인과 착용감이 좋다는 의견이 많지만, 내구성에 대한 우려가 일부 있습니다..."
    #
    # # Final Instruction
    # 사용자의 입력을 처리하고 Tool을 호출하거나 답변하세요.
    # """

    # 메시지 구성
    messages = [{"role": "system", "content": system_prompt}]

    # 최근 히스토리 추가 (최대 10개 - 기존과 동일)
    for msg in history[-CONVERSATION_HISTORY_LIMIT:]:
        messages.append(msg)

    # 현재 메시지
    messages.append({"role": "user", "content": user_message})

    # Bedrock Tool Use 실행
    try:
        result = await bedrock_client.chat_with_tools(
            messages=messages,
            tools=filtered_tools,  # 게스트 필터링 적용
            tool_handlers=tool_handlers,
            max_iterations=MAX_TOOL_ITERATIONS,  # 환경 변수로 제어 (기본값: 5)
            temperature=0.2,
            max_tokens=1000,
            enable_caching=True
        )

        reply = result["response"]
        tool_calls = result.get("tool_calls", [])

        logger.info(f"[Chat] Tool calls: {len(tool_calls)}")
        logger.info(f"[Chat] Reply: {reply[:50]}")

        # Action 생성 (Tool 호출 기반) - 프론트엔드와 일치하는 타입 사용
        # add_to_cart, add_multiple_to_cart, add_recommended_to_cart, add_from_recent_search가 있으면 항상 장바구니 표시 (우선순위)
        action = {"type": "CHAT", "params": {}}

        # add_to_cart, add_multiple_to_cart, add_recommended_to_cart, add_from_recent_search 우선 확인
        add_to_cart_tool = None
        for tool in tool_calls:
            if tool["name"] in ["add_to_cart", "add_multiple_to_cart", "add_recommended_to_cart", "add_from_recent_search"]:
                add_to_cart_tool = tool
                break

        if add_to_cart_tool:
            # add_to_cart가 있으면 장바구니 표시
            tool_result = add_to_cart_tool.get("result", {})
            if tool_result.get("success"):
                try:
                    # 장바구니 데이터 다시 조회 (이미 생성된 tool_handlers_instance 재사용)
                    cart_data = await tool_handlers_instance.get_cart(user_id)

                    action = {
                        "type": "VIEW_CART",
                        "params": {
                            "items": cart_data.get("items", []),
                            "total_items": cart_data.get("total_items", 0),
                            "total_amount": cart_data.get("total_amount", 0),
                            "message": tool_result.get("message")
                        }
                    }
                except Exception as cart_error:
                    from app.config.messages import ErrorMessages
                    error_detail = ErrorMessages.get_dev_detail("cart_refresh_error", error=str(cart_error))
                    logger.error(f"[Chat] {error_detail}", exc_info=True)

                    # 장바구니 조회 실패 시에도 성공 메시지는 보여줌
                    action = {
                        "type": "CHAT",
                        "params": {
                            "message": tool_result.get("message"),
                            "error": ErrorMessages.get_message("cart_refresh_error", error=str(cart_error))
                        }
                    }
            else:
                # 에러 발생 시 에러 메시지만 전달
                action = {
                    "type": "CHAT",
                    "params": {
                        "error": tool_result.get("error")
                    }
                }
        elif tool_calls:
            # add_to_cart가 없으면 마지막 Tool로 action 결정
            last_tool = tool_calls[-1]
            tool_name = last_tool["name"]
            tool_result = last_tool.get("result", {})

            if tool_name == "search_products":
                # 프론트엔드가 기대하는 "SEARCH" 타입 사용
                action = {
                    "type": "SEARCH",
                    "params": {
                        "query": last_tool["input"].get("query"),
                        "products": tool_result.get("products", [])  # Tool 결과 직접 전달
                    }
                }
            elif tool_name == "multi_search_products":
                # 다중 검색 - MULTISEARCH Action 생성
                action = {
                    "type": "MULTISEARCH",
                    "params": {
                        "queries": tool_result.get("queries", []),
                        "main_query": tool_result.get("main_query", ""),
                        "results": tool_result.get("results", {})  # {"김치": [...], "돼지고기": [...]}
                    }
                }
            elif tool_name == "semantic_search":
                # 의미 기반 검색 결과 - items 필드를 products로 변환
                items = tool_result.get("items", [])
                # items를 products 형식으로 변환 (id, name, price, category, brand, image, rating, reviewCount)
                products = []
                for item in items:
                    products.append({
                        "id": item.get("product_id", ""),
                        "name": item.get("name", ""),
                        "price": item.get("price", 0),
                        "category": item.get("category", ""),
                        "brand": item.get("brand", ""),
                        "image": item.get("image", ""),
                        "rating": item.get("rating", 0),
                        "reviewCount": item.get("reviewCount", 0)
                    })

                action = {
                    "type": "SEARCH",
                    "params": {
                        "query": last_tool["input"].get("query", "의미 기반 검색"),
                        "products": products
                    }
                }
            elif tool_name == "get_cart":
                # 프론트엔드가 기대하는 "VIEW_CART" 타입 사용 + 데이터 포함
                action = {
                    "type": "VIEW_CART",
                    "params": {
                        "items": tool_result.get("items", []),
                        "total_items": tool_result.get("total_items", 0),
                        "total_amount": tool_result.get("total_amount", 0),
                        "error": tool_result.get("error")  # 로그인 필요 메시지 포함
                    }
                }
            elif tool_name == "get_orders":
                action = {
                    "type": "VIEW_ORDERS",
                    "params": {
                        "orders": tool_result.get("orders", []),
                        "error": tool_result.get("error")
                    }
                }
            elif tool_name == "get_wishlist":
                action = {
                    "type": "VIEW_WISHLIST",
                    "params": {
                        "items": tool_result.get("items", []),
                        "error": tool_result.get("error")
                    }
                }
            elif tool_name == "get_recently_viewed":
                # 최근 본 상품 - 상품 목록으로 표시 (SEARCH와 유사)
                items = tool_result.get("items", [])
                # 상품 형식으로 변환
                products = []
                for item in items:
                    products.append({
                        "id": item.get("product_id"),
                        "name": item.get("name"),
                        "price": item.get("price", 0),
                        "category": item.get("category", ""),
                        "brand": item.get("brand", ""),
                        "image": item.get("image", ""),
                        "rating": item.get("rating", 0),
                        "reviewCount": item.get("reviewCount", 0)
                    })

                action = {
                    "type": "VIEW_RECENTLY_VIEWED",
                    "params": {
                        "products": products,
                        "total": tool_result.get("total", 0),
                        "error": tool_result.get("error")
                    }
                }
            elif tool_name == "search_orders_by_product":
                # 재주문 옵션 표시 - 과거 주문 상품 목록을 좌측에 표시
                orders = tool_result.get("orders", [])
                # 상품 형식으로 변환 (프론트엔드는 상품 카드로 표시)
                products = []
                for order in orders:
                    matched_item = order.get("matched_item", {})
                    if matched_item:
                        products.append({
                            "id": matched_item.get("product_id"),
                            "name": matched_item.get("product_name"),
                            "price": matched_item.get("price", 0),
                            "image": matched_item.get("image_url"),
                            "order_id": order.get("order_id"),  # 주문 정보 추가
                            "order_date": order.get("created_at"),
                            "order_amount": order.get("amount")
                        })

                action = {
                    "type": "VIEW_REORDER_OPTIONS",
                    "params": {
                        "products": products,
                        "total": tool_result.get("total", 0),
                        "keyword": tool_result.get("keyword", ""),
                        "year": tool_result.get("year_searched"),
                        "error": tool_result.get("error")
                    }
                }
            elif tool_name == "get_order_detail":
                # 주문 상세 조회 - 배송 현황 포함
                order = tool_result.get("order")
                action = {
                    "type": "VIEW_ORDER_DETAIL",
                    "params": {
                        "order": order,
                        "error": tool_result.get("error")
                    }
                }

        # Redis에 대화 저장
        if user_id:
            try:
                await redis_client.add_message(user_id, conv_id, "user", user_message)
                await redis_client.add_message(user_id, conv_id, "assistant", reply)
                logger.info(f"[Redis] 대화 저장 완료")
            except Exception as e:
                logger.error(f"[Redis] 대화 저장 실패: {e}")

        processing_time = int((time.time() - start_time) * 1000)
        logger.info(f"[Chat] 완료 - {processing_time}ms")

        return ChatResponse(
            reply=reply,
            action=action,
            conversation_id=conv_id,
            llm_used=True,
            processing_time_ms=processing_time
        )

    except Exception as e:
        from app.config.messages import ErrorMessages

        # 상세 로그 (항상 기록)
        error_detail = ErrorMessages.get_dev_detail("chat_error", error=str(e))
        logger.error(f"[Chat] Error: {error_detail}", exc_info=True)

        # 사용자에게 표시할 메시지 (환경에 따라 다름)
        user_message = ErrorMessages.get_message("chat_error", error=str(e))

        return ChatResponse(
            reply=user_message,
            action={"type": "ERROR", "params": {"error_detail": str(e) if ErrorMessages.DEBUG_MODE else None}},
            conversation_id=conv_id,
            llm_used=False,
            processing_time_ms=int((time.time() - start_time) * 1000)
        )


# ============================================
# 일반 반품 신청 API (UI에서 직접 호출)
# ============================================

class ReturnRequest(BaseModel):
    order_id: str
    items: List[Dict[str, Any]]
    reason: str
    reason_detail: Optional[str] = None
    images: Optional[List[str]] = None


@app.post("/api/claims/return")
async def create_return_claim(
    http_request: Request,
    return_request: ReturnRequest
):
    """
    일반 반품 신청 API (UI에서 직접 호출)
    AI 챗봇이 아닌 일반 UI에서 반품 신청 시 사용
    """
    try:
        # JWT에서 user_id 추출
        user_id = get_user_id_from_jwt(http_request)
        if not user_id:
            raise HTTPException(status_code=401, detail="로그인이 필요합니다.")

        # ToolHandlers 인스턴스 생성
        from .tools import ToolHandlers
        from .bedrock_client import bedrock_client
        db = get_db()
        es = get_search_client()
        redis_client = get_redis()

        tool_handlers = ToolHandlers(
            db, es,
            redis_client=redis_client,
            user_id=user_id,
            bedrock_client=bedrock_client
        )

        # items에서 product_id 추출
        product_ids = [item.get("product_id") for item in return_request.items if item.get("product_id")]

        # 선택한 items가 없으면 전체 반품, 있으면 해당 product_id를 키워드로 사용
        # product_id를 키워드로 사용하면 order의 items에서 정확히 매칭됨
        product_keywords = product_ids if product_ids else None

        # request_return 호출
        # 실제 상품 정보는 서버에서 order를 조회하여 가져옴 (데이터 무결성 보장)
        result = await tool_handlers.request_return(
            user_id=user_id,
            order_id=return_request.order_id,
            reason=return_request.reason,
            product_keywords=product_keywords,
            reason_detail=return_request.reason_detail
        )

        if not result.get("success"):
            raise HTTPException(status_code=400, detail=result.get("error", "반품 신청 실패"))

        return {
            "success": True,
            "claim_id": result.get("claim_id"),
            "message": result.get("message")
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[API] create_return_claim error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
