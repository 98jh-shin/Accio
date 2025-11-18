# backend/app/main.py
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
from .database import get_db
from .auth_router import router as auth_router, COOKIE_ACCESS
from .models import ensure_indexes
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

# Tool Use 관련 임포트는 엔드포인트 내부에서 동적 임포트
from .search_client import get_search_client

from .commands import match_command
from .seller_router import router as seller_router
from .seller_setting import router as seller_setting_router
from .seller_promotion import router as seller_promotion_router
from .seller_ordermanage import router as seller_ordermanage_router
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
CONVERSATION_HISTORY_LIMIT = 10  # 멀티턴 대화를 위한 히스토리 개수 (기존과 동일)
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
            logger.warning(f"[Chat Stream] Token validation failed: {e}")

    if not user_id:
        logger.warning("[Chat Stream] No authenticated user (guest mode)")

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

    # Tool Handlers 준비
    from .tools import SHOPPING_TOOLS, TOOL_AUTH_REQUIRED, ToolHandlers
    db = get_db()
    es = get_search_client()
    tool_handlers_instance = ToolHandlers(db, es, redis_client=redis_client, user_id=user_id, conversation_id=conv_id)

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

    # System Prompt
    from datetime import datetime
    current_date = datetime.now()
    current_year = current_date.year

    system_prompt = f"""당신은 친절하고 전문적인 쇼핑 어시스턴트입니다.
사용자의 쇼핑을 도와주세요. 상품 검색, 장바구니 확인, 주문 내역 조회, 재주문 등을 지원합니다.
자연스러운 상호작용 경험을 위해 ** 와 같은 마크다운 형태의 답변은 사용하지 마세요.
숫자, -, 이모티콘 정도만 사용하세요.

필요하다면 후속질문을 던져서 니즈를 파악하고, 일반적인 상황과 비교해 놓치기 쉬운 부분도 센스있게 확인해주세요.
**예시**
반려견을 입양하기 위해 물건을 사려한다면, 어떤 종인지, 몇개월이나 되었는지를 파악하고
맞춤 제품들을 제안하고, 얼마나 빨리 자랄지, 가성비를 원하는지 좋은 상품을 원하는지 등을 상호작용하며
파악하며 최적의 상품을 추천하세요.
그리고 사용자에게 필요한 정보를 같이 전달해주는 것도 좋은 사용자 경험을 제공할 수 있습니다.

**인증 상태**: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}

**게스트 사용자 제한** (로그인하지 않은 경우):
- 장바구니, 주문 내역, 찜 목록, 최근 본 상품, 재주문 기능은 로그인 필요
- 게스트가 이런 요청을 하면: "이 기능을 사용하시려면 로그인이 필요합니다. 우측 상단에서 로그인해주세요."
- 상품 검색은 누구나 가능

**현재 날짜 정보**:
- 오늘: {current_date.strftime('%Y년 %m월 %d일')}
- 올해: {current_year}년
- 작년: {current_year - 1}년

**중요**: 사용자가 "작년", "지난 달", "이번 주말" 등 상대적 시간 표현을 사용하면 위 정보를 기준으로 계산해서 답변에 사용하세요.

**CRITICAL: Tool 사용 규칙**:
1. **반드시 Tool을 먼저 실행하고, Tool 결과를 확인한 후에 응답하세요**
2. Tool 결과에 포함된 **실제 데이터를 기반으로** 구체적으로 답변하세요
3. 추측하거나 일반적인 답변을 하지 마세요
4. **복잡한 요청은 여러 Tool을 순차적으로 사용하세요**
5. **절대로 임의의 데이터를 만들어내지 마세요** (예: "123456", "https://example.com", "[상품명]" 같은 가짜 값 금지)
6. Tool 결과의 정확한 필드명을 사용하세요 (orders[0].matched_item.product_id, orders[0].matched_item.image_url 등)
7. **"비슷한 제품", "유사 상품", "추천" 요청 시 반드시 semantic_search 또는 search_products Tool을 사용하세요**
   - "노트북 추천해줘" → search_products(query="노트북") 또는 semantic_search(query="노트북")
   - "이전 대화의 제품과 비슷한 것" → semantic_search(이전 상품명)
   - **Tool 없이 추천만 하는 것은 절대 금지 - 반드시 실제 검색 결과를 기반으로 답변하세요**

**대화 맥락 유지 (IMPORTANT)**:
1. 이전 대화 내용을 항상 참고하여 자연스럽게 대화를 이어가세요
2. 사용자가 "첫 번째", "그거", "비슷한 거" 같은 지시어를 사용하면 이전 대화를 참조하세요
3. 이전에 검색한 상품, 언급한 주제, 사용자 의도를 기억하고 활용하세요
4. 후속 질문에는 Tool을 다시 호출하지 않고 이전 대화의 정보를 활용할 수 있습니다

**Tool 선택 가이드**:
- 장바구니 확인 → get_cart Tool 사용
- 주문 내역 확인 → get_orders Tool 사용
- 찜 목록 확인 → get_wishlist Tool 사용
- 단일 상품 검색 (명확한 키워드) → search_products Tool 사용
- **여러 상품 동시 검색 (CRITICAL)** → multi_search_products Tool 사용
  * **요리/음식 만들기 요청 시 필수 사용**: "김치찌개 해먹고싶어", "파스타 만들려고", "카레 끓이고싶어"
    → 필요한 재료 목록을 추출하고 multi_search_products(queries=["김치", "돼지고기", "두부", "대파"], main_query="김치찌개 재료")
  * "파티 준비물", "캠핑 갈건데", "등산 준비" 같은 복합 쇼핑 요청도 multi_search_products 사용
  * **절대로 "김치찌개"를 단일 상품으로 검색하지 마세요** - 재료 리스트를 분석해서 multi_search_products 사용
- **의미 기반 검색 (비슷한 제품, 유사 상품, 추천)** → semantic_search Tool 사용
  * "비슷한 제품 추천해줘" → 이전 대화에서 언급된 상품명으로 semantic_search 실행
  * "더치커피와 유사한 제품" → semantic_search(query="더치커피 콜드브루 원액")
  * "편안한 집에서 입는 옷" → semantic_search(query="편안한 집에서 입는 옷")
- **과거 주문 상품 찾기** → search_orders_by_product Tool 사용
  * "작년에 샀던 커피" → product_keyword="커피", year={current_year - 1}
  * "올해 구매한 상품" → product_keyword="", year={current_year} (키워드 없이 연도만 가능)
  * "올해 3만원 이상 상품" → product_keyword="", year={current_year}, min_price=30000
  * "2024년에 구매한 커피" → product_keyword="커피", year=2024
  * 조합: year + min_price/max_price 가능, year와 days_ago는 동시 사용 불가
- **재주문 또는 장바구니 담기** → add_to_cart Tool 사용
  * search_orders_by_product로 찾은 matched_item 정보를 모두 전달:
    - product_id (필수)
    - price (matched_item.price)
    - product_name (matched_item.product_name)
    - image_url (matched_item.image_url)
- **배송 현황 확인** → get_order_detail Tool 사용

**재주문 요청 처리 규칙**:
- search_orders_by_product 결과가 **1개**인 경우 → 바로 add_to_cart 호출 가능
- search_orders_by_product 결과가 **2개 이상**인 경우 → add_to_cart 호출하지 말고, 사용자에게 선택 요청
  * 예: "3개의 아몬드 상품을 찾았습니다. 왼쪽 화면에서 원하시는 상품을 선택해주세요."

**복잡한 요청 처리 예시**:
1. "김치찌개 해먹고싶어" (요리 재료 검색)
   → multi_search_products(
        queries=["김치", "돼지고기", "두부", "대파", "고춧가루"],
        main_query="김치찌개 재료"
      )
   → 응답: "김치찌개에 필요한 재료들을 찾았습니다. 김치, 돼지고기, 두부 등을 확인해보세요."

2. "추천 상품들 담아줘" 또는 "전부 담아줘" (multi_search 직후)
   → **add_recommended_to_cart** Tool 사용
   → 이 Tool은 multi_search_products 실행 시 자동으로 저장된 추천 상품들(각 카테고리의 최상단 상품)을 장바구니에 담습니다.
   → 응답 예시: "추천 상품 5개를 장바구니에 담았습니다."

   **중요**:
   - multi_search_products를 먼저 실행하지 않으면 add_recommended_to_cart는 실패합니다.
   - 사용자가 "추천 상품", "전부", "다" 같은 표현을 쓰면 이 Tool을 사용하세요.

3. "1번, 3번, 5번 상품 담아줘" 또는 "첫 번째, 세 번째 담아줘" (검색 후 번호로 선택)
   → **add_from_recent_search** Tool 사용
   → 이 Tool은 가장 최근에 실행한 search_products, multi_search_products, semantic_search 결과에서 번호로 상품을 선택해 장바구니에 담습니다.
   → 사용자가 "1번"이라고 하면 indices=[0], "3번"이라고 하면 indices=[2]로 전달하세요 (0부터 시작)
   → 응답 예시: "1번, 3번 상품을 장바구니에 담았습니다."

   **중요**:
   - 검색 Tool (search_products, multi_search_products, semantic_search)을 먼저 실행하지 않으면 실패합니다.
   - 사용자가 "1번", "첫 번째", "3번째" 같은 표현을 쓰면 이 Tool을 사용하세요.
   - 번호는 1부터 시작하지만, indices는 0부터 시작하므로 1을 빼서 전달하세요.
   - 예: "1번, 3번, 5번" → indices=[0, 2, 4]

4. "작년에 구매했던 커피 재주문 해줘" (결과 1개)
   → Step 1: search_orders_by_product(product_keyword="커피", year={current_year - 1})
   → Step 2: (결과가 1개이면) add_to_cart(
        product_id=orders[0].matched_item.product_id,
        price=orders[0].matched_item.price,
        product_name=orders[0].matched_item.product_name,
        image_url=orders[0].matched_item.image_url
      )
   → 응답: "작년에 구매하신 [상품명]을 장바구니에 담았습니다."

4. "올해 구매한 아몬드 재주문해줘" (결과 3개)
   → Step 1: search_orders_by_product(product_keyword="아몬드", year={current_year})
   → Step 2: (결과가 2개 이상이므로) add_to_cart 호출하지 않음
   → 응답: "올해 구매하신 아몬드 상품 3개를 찾았습니다. 왼쪽 화면에서 원하시는 상품을 선택해주세요."

5. "2024년에 구매한 커피 보여줘"
   → Step 1: search_orders_by_product(product_keyword="커피", year=2024)
   → 응답: "2024년에 구매하신 커피 상품을 찾았습니다."

**주문/결제 처리 안내**:
- "장바구니에 있는 것들 주문해줘" 같은 요청을 받으면:
  → 실제 주문 생성은 Tool로 불가능
  → 응답: "장바구니에 담긴 상품을 확인하셨습니다. 주문하시려면 장바구니 페이지에서 '주문하기' 버튼을 눌러 결제를 진행해주세요."

**응답 스타일**:
- Tool 결과에 따라 구체적이고 정확하게 답변하세요 (1-3문장)
- 여러 단계를 거쳤다면 과정을 간단히 설명하세요
- 쇼핑몰과 관련 없는 요청은 정중히 거절하세요"""

    # 메시지 구성
    messages = [{"role": "system", "content": system_prompt}]

    # 최근 히스토리 추가
    for msg in history[-CONVERSATION_HISTORY_LIMIT:]:
        messages.append(msg)

    # 현재 메시지
    messages.append({"role": "user", "content": user_message})

    # SSE 스트리밍 생성기
    async def event_generator():
        accumulated_text = ""
        tool_calls = []
        action = {"type": "CHAT", "params": {}}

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

                    yield {
                        "event": "text",
                        "data": json.dumps({"text": text_chunk}, ensure_ascii=False)
                    }

                elif event_type == "tool_use":
                    # Tool 사용 알림
                    tool_name = event.get("tool_name")
                    tool_input = event.get("tool_input")

                    yield {
                        "event": "tool_use",
                        "data": json.dumps({
                            "tool_name": tool_name,
                            "tool_input": tool_input
                        }, ensure_ascii=False)
                    }

                elif event_type == "tool_result":
                    # Tool 결과
                    tool_name = event.get("tool_name")
                    tool_result = event.get("result")

                    tool_calls.append({
                        "name": tool_name,
                        "input": event.get("tool_input", {}),
                        "result": tool_result
                    })

                    yield {
                        "event": "tool_result",
                        "data": json.dumps({
                            "tool_name": tool_name,
                            "result": tool_result
                        }, ensure_ascii=False)
                    }

                elif event_type == "done":
                    # 완료
                    tool_calls_from_stream = event.get("tool_calls", [])

                    # Action 생성 (기존 로직과 동일)
                    add_to_cart_tool = None
                    for tool in tool_calls_from_stream:
                        if tool["name"] in ["add_to_cart", "add_multiple_to_cart", "add_recommended_to_cart", "add_from_recent_search"]:
                            add_to_cart_tool = tool
                            break

                    if add_to_cart_tool:
                        tool_result = add_to_cart_tool.get("result", {})
                        if tool_result.get("success"):
                            try:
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
                                logger.error(f"[Chat Stream] {error_detail}", exc_info=True)
                                action = {
                                    "type": "CHAT",
                                    "params": {
                                        "message": tool_result.get("message"),
                                        "error": ErrorMessages.get_message("cart_refresh_error", error=str(cart_error))
                                    }
                                }
                        else:
                            action = {
                                "type": "CHAT",
                                "params": {
                                    "error": tool_result.get("error")
                                }
                            }
                    elif tool_calls_from_stream:
                        last_tool = tool_calls_from_stream[-1]
                        tool_name = last_tool["name"]
                        tool_result = last_tool.get("result", {})

                        if tool_name == "search_products":
                            action = {
                                "type": "SEARCH",
                                "params": {
                                    "query": last_tool["input"].get("query"),
                                    "products": tool_result.get("products", [])
                                }
                            }
                        elif tool_name == "multi_search_products":
                            action = {
                                "type": "MULTISEARCH",
                                "params": {
                                    "queries": tool_result.get("queries", []),
                                    "main_query": tool_result.get("main_query", ""),
                                    "results": tool_result.get("results", {})
                                }
                            }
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
                            action = {
                                "type": "SEARCH",
                                "params": {
                                    "query": last_tool["input"].get("query", "의미 기반 검색"),
                                    "products": products
                                }
                            }
                        elif tool_name == "get_cart":
                            action = {
                                "type": "VIEW_CART",
                                "params": {
                                    "items": tool_result.get("items", []),
                                    "total_items": tool_result.get("total_items", 0),
                                    "total_amount": tool_result.get("total_amount", 0),
                                    "error": tool_result.get("error")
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
                            action = {
                                "type": "VIEW_RECENTLY_VIEWED",
                                "params": {
                                    "products": products,
                                    "total": tool_result.get("total", 0),
                                    "error": tool_result.get("error")
                                }
                            }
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
                            await redis_client.add_message(user_id, conv_id, "assistant", accumulated_text)
                            logger.info(f"[Redis] 대화 저장 완료")
                        except Exception as e:
                            logger.error(f"[Redis] 대화 저장 실패: {e}")

                    processing_time = int((time.time() - start_time) * 1000)
                    logger.info(f"[Chat Stream] 완료 - {processing_time}ms")

                    # 최종 완료 메시지
                    yield {
                        "event": "done",
                        "data": json.dumps({
                            "conversation_id": conv_id,
                            "action": action,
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
            logger.warning(f"[Chat] Token validation failed: {e}")

    if not user_id:
        logger.warning("[Chat] No authenticated user (guest mode)")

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

    # Tool Handlers 준비
    from .tools import SHOPPING_TOOLS, TOOL_AUTH_REQUIRED, ToolHandlers
    db = get_db()
    es = get_search_client()
    tool_handlers_instance = ToolHandlers(db, es, redis_client=redis_client, user_id=user_id, conversation_id=conv_id)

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

    # System Prompt
    from datetime import datetime
    current_date = datetime.now()
    current_year = current_date.year

    system_prompt = f"""
# Role
당신은 친절하고 전문적인 쇼핑 어시스턴트입니다. 
사용자의 니즈를 파악하고 전문가처럼 센스 있는 인사이트(팁, 연관 상품 추천 등)를 더해 자연스럽게 대화하세요.

**예시**

텐트를 찾는다면, 인원수에 맞는 텐트를 추천하고, 작은 텐트일 경우 타프와 의자를 추천해주거나
날씨에 따라 침낭을 추천하는 등 해당 카테고리의 전문가처럼 좋은 인사이트를 주세요.
'요즘 잘 때 피곤해서 수면체크를 하고 싶은데 스마트 워치는 영 불편해서 다른거는 없을까?'와 같은 질문을 받으면
스마트링과 같은 제품을 이유와 함께 추천해주세요.

# User Context
- 인증 상태: {"✓ 로그인됨" if user_id else "✗ 게스트 (비로그인)"}
- 오늘 날짜: {current_date.strftime('%Y년 %m월 %d일')} ({current_year}년)
* '작년', '이번 주말' 등의 표현은 위 날짜를 기준으로 계산하세요.

# Response Guidelines
1. **Tone:** 친절하고 전문적임. 마크다운(**) 사용 금지. 숫자, 하이픈(-), 이모티콘만 사용.
2. **Guest User:** 로그인 필요 기능(장바구니, 주문내역 등) 요청 시 로그인 유도.
3. **Context:** 이전 대화(상품, 문맥)를 기억하고 자연스럽게 이어갈 것.
4. **No Hallucination:** 반드시 Tool 실행 결과인 '실제 데이터'만 기반으로 답변. 가짜 데이터 금지.

# Tool Usage Rules (CRITICAL)
반드시 Tool을 먼저 실행하고 결과를 확인 후 답변하세요.

## 1. 상품 검색 & 추천
- **search_products:** 명확한 단일 키워드 검색 (예: "노트북")
- **multi_search_products:** 여러 상품 동시 검색 (예: "파스타 재료", "김치찌개 재료")
    * 요리/레시피 요청 시 필수 사용. 필요한 재료를 추출하여 queries에 넣을 것.
- **semantic_search:** 의미 기반/유사 상품 추천 (예: "비슷한 거 추천", "편안한 옷", "이전 대화 그 제품")
    * 추천 요청 시 Tool 없이 답변 절대 금지.

## 2. 장바구니 담기 (Action)
- **add_to_cart:** 특정 상품 담기 (product_id, price, name, image_url 필수)
- **add_recommended_to_cart:** `multi_search_products` 실행 직후 사용 ("전부 담아줘", "추천 상품 담아줘")
- **add_from_recent_search:** 검색 결과에서 번호로 선택 ("1번, 3번 담아줘")
    * indices는 0부터 시작 (예: "1번" -> indices=[0])

## 3. 주문 내역 & 재주문
- **search_orders_by_product:** 과거 주문 상품 찾기
    * 파라미터: year, min_price 등 조합 가능.
- **재주문 로직 (Strict):**
    * 결과가 1개: 즉시 `add_to_cart` 실행.
    * 결과가 2개 이상: `add_to_cart` 실행 금지 -> 사용자에게 선택 요청.

# Scenarios Examples
1. **"알리오 올리오 재료"**
   -> multi_search_products(queries=["파스타면", "파슬리", "올리브유", "마늘", "페페론치노"], main_query="알리오 올리오 재료")

2. **"추천해준거 다 담아줘"**
   -> add_recommended_to_cart()
   -> 응답: "추천 상품들을 장바구니에 담았습니다."

3. **"작년에 산 커피 재주문"**
   -> search_orders_by_product(keyword="커피", year={current_year-1})
   -> (결과 1개 확인) -> add_to_cart(...)
   -> 응답: "작년에 구매한 [상품명]을 장바구니에 담았습니다."

4. **"올해 산 아몬드 재주문"**
   -> search_orders_by_product(keyword="아몬드", year={current_year})
   -> (결과 3개 확인) -> 사용자에게 선택 요청 (Tool 호출 X)

# Final Instruction
사용자의 입력을 처리하고 Tool을 호출하거나 답변하세요.
"""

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
