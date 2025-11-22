from fastapi import APIRouter, Depends, HTTPException, Request, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from bson import ObjectId
import uuid
import logging

from .database import get_db
from .models import PRODUCTS_COL, REVIEWS_COL
from .security import decode_token

logger = logging.getLogger(__name__)

router = APIRouter(tags=["reviews"])


# ==================== Pydantic Models ====================

class ReviewCreate(BaseModel):
    """리뷰 작성 요청"""
    rating: int = Field(..., ge=1, le=5, description="평점 (1-5)")
    content: str = Field(..., min_length=10, max_length=1000, description="리뷰 내용")
    images: Optional[List[str]] = Field(default=[], max_items=5, description="리뷰 이미지 URL (최대 5개)")


class ReviewUpdate(BaseModel):
    """리뷰 수정 요청"""
    rating: Optional[int] = Field(None, ge=1, le=5, description="평점 (1-5)")
    content: Optional[str] = Field(None, min_length=10, max_length=1000, description="리뷰 내용")
    images: Optional[List[str]] = Field(None, max_items=5, description="리뷰 이미지 URL (최대 5개)")


class ReviewResponse(BaseModel):
    """리뷰 응답"""
    reviewId: str
    productId: str
    userId: str
    userName: str
    rating: int
    content: str
    images: List[str]
    createdAt: str
    updatedAt: str
    helpful: int
    status: str


class ReviewListResponse(BaseModel):
    """리뷰 목록 응답"""
    total: int
    reviews: List[ReviewResponse]


class HelpfulResponse(BaseModel):
    """도움됨 응답"""
    success: bool
    helpful: int
    isHelpful: bool


# ==================== Helper Functions ====================

async def get_current_user(request: Request):
    """쿠키에서 현재 사용자 정보 추출"""
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다")

    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="유효하지 않은 토큰입니다")

    return payload


async def get_product(db: AsyncIOMotorDatabase, product_id: str):
    """상품 조회 (string ID와 ObjectId 모두 지원)"""
    # 먼저 string으로 시도
    product = await db[PRODUCTS_COL].find_one({"_id": product_id})

    # 실패하면 ObjectId로 시도
    if not product:
        try:
            obj_id = ObjectId(product_id)
            product = await db[PRODUCTS_COL].find_one({"_id": obj_id})
        except Exception:
            pass

    return product


async def update_product_rating(db: AsyncIOMotorDatabase, product_id: str):
    """상품의 평균 평점 및 리뷰 개수 업데이트"""
    try:
        # 활성 리뷰만 조회
        reviews = await db[REVIEWS_COL].find({
            "productId": product_id,
            "status": "active"
        }).to_list(length=None)

        if reviews:
            avg_rating = sum(r.get("rating", 0) for r in reviews) / len(reviews)
            review_count = len(reviews)
        else:
            avg_rating = 0
            review_count = 0

        # 상품 업데이트 (string ID 시도)
        result = await db[PRODUCTS_COL].update_one(
            {"_id": product_id},
            {"$set": {
                "rating": round(avg_rating, 1),
                "reviewCount": review_count
            }}
        )

        # 실패하면 ObjectId로 시도
        if result.matched_count == 0:
            try:
                obj_id = ObjectId(product_id)
                await db[PRODUCTS_COL].update_one(
                    {"_id": obj_id},
                    {"$set": {
                        "rating": round(avg_rating, 1),
                        "reviewCount": review_count
                    }}
                )
            except Exception:
                pass

        logger.info(f"[Review] 상품 {product_id} 평점 업데이트: {avg_rating:.1f} ({review_count}개)")

    except Exception as e:
        logger.error(f"[Review] 평점 업데이트 실패: {e}")


# ==================== API Endpoints ====================

@router.post("/products/{product_id}/reviews", response_model=ReviewResponse, status_code=201)
async def create_review(
    product_id: str,
    review_data: ReviewCreate,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 작성

    - 로그인 필수
    - 한 사용자당 상품당 하나의 리뷰만 작성 가능
    """
    # 1. 사용자 인증
    user = await get_current_user(request)
    user_id = user.get("user_id")
    user_name = user.get("name", "익명")

    # 2. 상품 존재 여부 확인
    product = await get_product(db, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다")

    # 3. 중복 리뷰 확인
    existing_review = await db[REVIEWS_COL].find_one({
        "productId": product_id,
        "userId": user_id,
        "status": "active"
    })

    if existing_review:
        raise HTTPException(status_code=400, detail="이미 이 상품에 리뷰를 작성하셨습니다")

    # 4. 리뷰 생성
    review_id = str(uuid.uuid4())
    now = datetime.utcnow().isoformat() + "Z"

    new_review = {
        "reviewId": review_id,
        "productId": product_id,
        "userId": user_id,
        "userName": user_name,
        "rating": review_data.rating,
        "content": review_data.content,
        "images": review_data.images or [],
        "createdAt": now,
        "updatedAt": now,
        "helpful": 0,
        "helpfulUsers": [],
        "status": "active"
    }

    # 5. MongoDB에 삽입
    await db[REVIEWS_COL].insert_one(new_review)

    # 6. 평균 평점 업데이트
    await update_product_rating(db, product_id)

    logger.info(f"[Review] 리뷰 작성 완료: product_id={product_id}, user_id={user_id}, review_id={review_id}")

    return ReviewResponse(**new_review)


@router.get("/products/{product_id}/reviews", response_model=ReviewListResponse)
async def get_product_reviews(
    product_id: str,
    limit: int = Query(20, ge=1, le=100, description="페이지당 개수"),
    offset: int = Query(0, ge=0, description="시작 위치"),
    sort: str = Query("recent", description="정렬 기준: recent | rating_high | rating_low | helpful"),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    상품별 리뷰 조회

    - 로그인 불필요
    - 활성 리뷰만 조회
    """
    # 1. 상품 존재 여부 확인
    product = await get_product(db, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다")

    # 2. 정렬 기준 설정
    sort_field = {
        "recent": ("createdAt", -1),
        "rating_high": ("rating", -1),
        "rating_low": ("rating", 1),
        "helpful": ("helpful", -1)
    }.get(sort, ("createdAt", -1))

    # 3. 활성 리뷰만 조회
    total = await db[REVIEWS_COL].count_documents({
        "productId": product_id,
        "status": "active"
    })

    reviews = await db[REVIEWS_COL].find({
        "productId": product_id,
        "status": "active"
    }).sort(sort_field[0], sort_field[1]).skip(offset).limit(limit).to_list(length=limit)

    # 4. 응답 변환
    review_responses = [ReviewResponse(**r) for r in reviews]

    return ReviewListResponse(total=total, reviews=review_responses)


@router.put("/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(
    review_id: str,
    review_data: ReviewUpdate,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 수정

    - 로그인 필수
    - 본인이 작성한 리뷰만 수정 가능
    """
    # 1. 사용자 인증
    user = await get_current_user(request)
    user_id = user.get("user_id")

    # 2. 리뷰 존재 여부 확인
    review = await db[REVIEWS_COL].find_one({"reviewId": review_id})
    if not review:
        raise HTTPException(status_code=404, detail="리뷰를 찾을 수 없습니다")

    # 3. 권한 확인
    if review.get("userId") != user_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 리뷰만 수정할 수 있습니다")

    # 4. 업데이트할 필드 준비
    update_fields = {}
    if review_data.rating is not None:
        update_fields["rating"] = review_data.rating
    if review_data.content is not None:
        update_fields["content"] = review_data.content
    if review_data.images is not None:
        update_fields["images"] = review_data.images

    if not update_fields:
        raise HTTPException(status_code=400, detail="수정할 내용이 없습니다")

    # updatedAt 항상 갱신
    update_fields["updatedAt"] = datetime.utcnow().isoformat() + "Z"

    # 5. MongoDB 업데이트
    await db[REVIEWS_COL].update_one(
        {"reviewId": review_id},
        {"$set": update_fields}
    )

    # 6. 평균 평점 업데이트 (rating 변경 시)
    if review_data.rating is not None:
        await update_product_rating(db, review["productId"])

    # 7. 수정된 리뷰 조회
    updated_review = await db[REVIEWS_COL].find_one({"reviewId": review_id})

    logger.info(f"[Review] 리뷰 수정 완료: review_id={review_id}")

    return ReviewResponse(**updated_review)


@router.delete("/reviews/{review_id}")
async def delete_review(
    review_id: str,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 삭제 (Soft Delete)

    - 로그인 필수
    - 본인이 작성한 리뷰만 삭제 가능
    """
    # 1. 사용자 인증
    user = await get_current_user(request)
    user_id = user.get("user_id")

    # 2. 리뷰 존재 여부 확인
    review = await db[REVIEWS_COL].find_one({"reviewId": review_id})
    if not review:
        raise HTTPException(status_code=404, detail="리뷰를 찾을 수 없습니다")

    # 3. 권한 확인
    if review.get("userId") != user_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 리뷰만 삭제할 수 있습니다")

    # 4. Soft Delete (status를 deleted로 변경)
    await db[REVIEWS_COL].update_one(
        {"reviewId": review_id},
        {"$set": {
            "status": "deleted",
            "updatedAt": datetime.utcnow().isoformat() + "Z"
        }}
    )

    # 5. 평균 평점 업데이트
    await update_product_rating(db, review["productId"])

    logger.info(f"[Review] 리뷰 삭제 완료: review_id={review_id}")

    return {"success": True, "message": "리뷰가 삭제되었습니다"}


@router.post("/reviews/{review_id}/helpful", response_model=HelpfulResponse)
async def toggle_helpful(
    review_id: str,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 '도움됨' 토글

    - 로그인 필수
    - 토글 방식: 클릭 → +1, 재클릭 → -1
    - helpfulUsers 배열로 중복 방지
    """
    # 1. 사용자 인증
    user = await get_current_user(request)
    user_id = user.get("user_id")

    # 2. 리뷰 존재 여부 확인
    review = await db[REVIEWS_COL].find_one({"reviewId": review_id})
    if not review:
        raise HTTPException(status_code=404, detail="리뷰를 찾을 수 없습니다")

    # 3. 현재 사용자가 이미 도움됨을 눌렀는지 확인
    helpful_users = review.get("helpfulUsers", [])
    is_helpful = user_id in helpful_users

    # 4. 토글 처리
    if is_helpful:
        # 이미 눌렀으면 제거 (도움됨 -1)
        await db[REVIEWS_COL].update_one(
            {"reviewId": review_id},
            {
                "$pull": {"helpfulUsers": user_id},
                "$inc": {"helpful": -1}
            }
        )
        new_is_helpful = False
    else:
        # 안 눌렀으면 추가 (도움됨 +1)
        await db[REVIEWS_COL].update_one(
            {"reviewId": review_id},
            {
                "$addToSet": {"helpfulUsers": user_id},
                "$inc": {"helpful": 1}
            }
        )
        new_is_helpful = True

    # 5. 업데이트된 helpful 값 조회
    updated_review = await db[REVIEWS_COL].find_one({"reviewId": review_id})
    new_helpful = updated_review.get("helpful", 0)

    logger.info(f"[Review] 도움됨 토글: review_id={review_id}, user_id={user_id}, is_helpful={new_is_helpful}, helpful={new_helpful}")

    return HelpfulResponse(
        success=True,
        helpful=new_helpful,
        isHelpful=new_is_helpful
    )


@router.get("/users/me/reviews", response_model=ReviewListResponse)
async def get_my_reviews(
    limit: int = Query(20, ge=1, le=100, description="페이지당 개수"),
    offset: int = Query(0, ge=0, description="시작 위치"),
    request: Request = None,
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    내가 쓴 리뷰 목록 조회

    - 로그인 필수
    - 최신순 정렬
    """
    # 1. 사용자 인증
    user = await get_current_user(request)
    user_id = user.get("user_id")

    # 2. 사용자 리뷰 조회 (활성 리뷰만)
    total = await db[REVIEWS_COL].count_documents({
        "userId": user_id,
        "status": "active"
    })

    reviews = await db[REVIEWS_COL].find({
        "userId": user_id,
        "status": "active"
    }).sort("createdAt", -1).skip(offset).limit(limit).to_list(length=limit)

    # 3. 응답 변환
    review_responses = [ReviewResponse(**r) for r in reviews]

    logger.info(f"[Review] 내 리뷰 조회: user_id={user_id}, total={total}")

    return ReviewListResponse(total=total, reviews=review_responses)
