# backend/app/models.py
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import OperationFailure


USERS_COL = "users"
ORDERS_COL = "orders"
CARTS_COL = "carts"
PRODUCTS_COL = "products_v3"
CLAIMS_COL = "claims"
REVIEWS_COL = "reviews"
REVIEW_SUMMARIES_COL = "review_summaries"



async def ensure_indexes(db: AsyncIOMotorDatabase):
    await db[USERS_COL].create_index("email", unique=True)
    await db[ORDERS_COL].create_index("order_id", unique=True)
    await db[ORDERS_COL].create_index("user_id")  # 사용자별 주문 조회용
    await db[CARTS_COL].create_index("userId", unique=True)

    # 클레임 인덱스
    await db[CLAIMS_COL].create_index("claim_id", unique=True)
    await db[CLAIMS_COL].create_index("user_id")  # 사용자별 클레임 조회용
    await db[CLAIMS_COL].create_index("seller_id")  # 판매자별 클레임 조회용
    await db[CLAIMS_COL].create_index("order_id")  # 주문별 클레임 조회용
    await db[CLAIMS_COL].create_index([("type", 1), ("status", 1)])  # 타입/상태별 필터링용

    # 리뷰 인덱스
    await db[REVIEWS_COL].create_index("reviewId", unique=True)
    await db[REVIEWS_COL].create_index("productId")  # 상품별 리뷰 조회용
    await db[REVIEWS_COL].create_index("userId")  # 사용자별 리뷰 조회용
    await db[REVIEWS_COL].create_index("status")  # 활성 리뷰 필터링용
    await db[REVIEWS_COL].create_index([("productId", 1), ("status", 1)])  # 복합 인덱스

    # 리뷰 요약 캐시 인덱스
    await db[REVIEW_SUMMARIES_COL].create_index("productId", unique=True)
    await db[REVIEW_SUMMARIES_COL].create_index("createdAt", expireAfterSeconds=7*24*60*60)  # 7일 자동 삭제

    # 판매자 상품 관리 인덱스 (성능 최적화)
    await db[PRODUCTS_COL].create_index("sellerId")  # 판매자별 상품 조회용
    await db[PRODUCTS_COL].create_index([("sellerId", 1), ("created_at", -1)])  # 판매자별 최신순 정렬
    await db[PRODUCTS_COL].create_index([("sellerId", 1), ("stock", 1)])  # 판매자별 재고 필터링
    await db[PRODUCTS_COL].create_index([("sellerId", 1), ("category1", 1)])  # 판매자별 카테고리 필터링

    try:
        await db[CARTS_COL].drop_index("user_item_options")
    except OperationFailure:
        pass # 인덱스가 없거나 다른 문제면 그냥 넘어간다
    
    await db[CARTS_COL].create_index(
        [
            ("userId", 1), 
            ("items.productId", 1), 
            ("items.selectedColor", 1),
            ("items.selectedSize", 1),
        ],
        name = "user_item_options", 
        unique = True, 
        sparse = True,
        )
