from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field
from typing import Optional, List, Dict
from datetime import datetime
from pathlib import Path
import uuid
import logging
from PIL import Image
import io

from .database import get_db
from .models import PRODUCTS_COL, REVIEWS_COL, REVIEW_SUMMARIES_COL
from .user_router import get_current_user
from .s3_client import s3_client
from .utils import find_document_by_id, update_document_by_id
from .bedrock_client import bedrock_client
from .prompts import REVIEW_SUMMARY_PROMPT
from .search_client import get_search_client, get_index_name

logger = logging.getLogger(__name__)

# 업로드 설정
MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5MB
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_DIMENSION = 2000  # 최대 가로/세로 픽셀

# 리뷰 카테고리 설정
MIN_CATEGORY_CONFIDENCE = 0.6  # 토픽 필터링 최소 신뢰도

router = APIRouter(tags=["reviews"])


# ==================== Pydantic Models ====================

class ReviewCreate(BaseModel):
    """리뷰 작성 요청"""
    rating: float = Field(..., ge=1, le=5, description="평점 (1-5)")
    content: Optional[str] = Field(
        default=None, max_length=1000, description="리뷰 내용 (선택)")
    images: Optional[List[str]] = Field(
        default=[], max_items=5, description="리뷰 이미지 URL (최대 5개)")


class ReviewUpdate(BaseModel):
    """리뷰 수정 요청"""
    rating: Optional[float] = Field(None, ge=1, le=5, description="평점 (1-5)")
    content: Optional[str] = Field(
        None, max_length=1000, description="리뷰 내용 (선택)")
    images: Optional[List[str]] = Field(
        None, max_items=5, description="리뷰 이미지 URL (최대 5개)")


class ReviewResponse(BaseModel):
    """리뷰 응답"""
    reviewId: str
    productId: str
    userId: str
    userName: str
    rating: float
    content: Optional[str] = None
    images: List[str]
    createdAt: str
    updatedAt: str
    helpful: int
    status: str
    isHelpful: bool = False
    # 상품 정보 (JOIN 결과 - Optional)
    productName: Optional[str] = None
    productImage: Optional[str] = None
    productPrice: Optional[float] = None
    categories: Optional["ReviewCategories"] = None


class RatingDistribution(BaseModel):
    """평점 분포"""
    score: int
    count: int
    percentage: float


class TopicDistribution(BaseModel):
    """토픽(태그) 분포"""
    topic: str
    count: int


class ReviewListResponse(BaseModel):
    """리뷰 목록 응답"""
    total: int
    reviews: List[ReviewResponse]
    ratingDistribution: List[RatingDistribution] = []  # 평점별 분포 (5,4,3,2,1)
    topicDistribution: List[TopicDistribution] = []  # 토픽별 분포


class ReviewSummaryResponse(BaseModel):
    """리뷰 요약 응답"""
    productId: str
    summary: str  # AI 요약 내용
    averageRating: float
    totalReviews: int
    generatedAt: str


class HelpfulResponse(BaseModel):
    """도움됨 응답"""
    success: bool
    helpful: int
    isHelpful: bool


class ReviewCategoryAspect(BaseModel):
    sentiment: Optional[str] = None
    score: Optional[float] = None
    keywords: Optional[List[str]] = None


class ReviewCategories(BaseModel):
    sentiment: Optional[str] = None
    confidence: Optional[float] = None
    topics: Optional[List[str]] = None
    aspects: Optional[Dict[str, ReviewCategoryAspect]] = None


ReviewResponse.model_rebuild()


# ==================== Helper Functions ====================


async def get_product(db: AsyncIOMotorDatabase, product_id: str):
    """상품 조회 (string 및 ObjectId fallback 지원)"""
    return await find_document_by_id(db, PRODUCTS_COL, product_id)


async def update_product_rating(db: AsyncIOMotorDatabase, product_id: str):
    """상품의 평균 평점 및 리뷰 개수 업데이트 (MongoDB + Elasticsearch 동시 업데이트)"""
    try:
        # MongoDB aggregation을 사용해 평균 평점과 개수를 한 번에 계산
        pipeline = [
            {"$match": {"productId": product_id, "status": "active"}},
            {"$group": {
                "_id": None,
                "avgRating": {"$avg": "$rating"},
                "count": {"$sum": 1}
            }}
        ]

        result = await db[REVIEWS_COL].aggregate(pipeline).to_list(length=1)

        if result and result[0].get("count", 0) > 0:
            review_count = result[0].get("count", 0)
            rating_value = round(result[0].get("avgRating", 0), 1)
        else:
            review_count = 0
            rating_value = None  # 리뷰 없으면 null

        # 1. MongoDB 업데이트 (공통 유틸리티 함수로 ObjectId fallback 자동 처리)
        success = await update_document_by_id(
            db,
            PRODUCTS_COL,
            product_id,
            {"$set": {
                "rating": rating_value,
                "reviewCount": review_count
            }}
        )

        if success:
            if rating_value is not None:
                logger.info(
                    f"[Review] 상품 {product_id} MongoDB 평점 업데이트: {rating_value} ({review_count}개)")
            else:
                logger.info(f"[Review] 상품 {product_id} MongoDB 평점 초기화: 리뷰 없음")
        else:
            logger.warning(f"[Review] 상품 {product_id} MongoDB 업데이트 실패 (상품 없음?)")

        # 2. Elasticsearch 부분 업데이트 (reviewCount, rating만 갱신)
        try:
            es = get_search_client()
            await es.update(
                index=get_index_name(),
                id=product_id,
                body={
                    "doc": {
                        "reviewCount": review_count,
                        "rating": rating_value if rating_value is not None else 0
                    }
                }
            )
            logger.info(f"[Review] 상품 {product_id} Elasticsearch 평점 업데이트 완료")
        except Exception as es_error:
            # Elasticsearch 업데이트 실패해도 MongoDB는 이미 성공했으므로 경고만 출력
            logger.error(f"[Review] 상품 {product_id} Elasticsearch 업데이트 실패: {es_error}")

    except Exception as e:
        logger.error(f"[Review] 평점 업데이트 실패: {e}", exc_info=True)


async def get_optional_current_user(
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    로그인 여부가 필수가 아닌 API에서 사용자를 선택적으로 가져오는 helper
    (401/404 에러 대신 None 반환)
    """
    try:
        return await get_current_user(request, db)
    except HTTPException:
        return None


# ==================== API Endpoints ====================

@router.post("/upload/review-image")
async def upload_review_image(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user)
):
    """
    리뷰 이미지 업로드

    - 로그인 필수
    - 최대 5MB
    - 지원 포맷: JPG, PNG, WEBP
    - 자동 리사이징 (최대 2000x2000)
    """
    # 1. 파일 확장자 확인
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"지원하지 않는 파일 형식입니다. 허용: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # 2. 파일 읽기
    contents = await file.read()

    # 3. 파일 크기 확인
    if len(contents) > MAX_IMAGE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"파일 크기가 너무 큽니다. 최대 {MAX_IMAGE_SIZE // (1024*1024)}MB까지 업로드 가능합니다."
        )

    input_buffer = None
    output_buffer = None
    image = None

    try:
        # 4. 이미지 검증 및 리사이징
        input_buffer = io.BytesIO(contents)
        image = Image.open(input_buffer)

        # RGB 변환 (PNG 투명도 제거)
        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            if image.mode == "P":
                image = image.convert("RGBA")
            background.paste(image, mask=image.split()
                             [-1] if image.mode in ("RGBA", "LA") else None)
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")

        # 리사이징 (비율 유지)
        width, height = image.size
        if width > MAX_DIMENSION or height > MAX_DIMENSION:
            ratio = min(MAX_DIMENSION / width, MAX_DIMENSION / height)
            new_size = (int(width * ratio), int(height * ratio))
            image = image.resize(new_size, Image.Resampling.LANCZOS)
            logger.info(
                f"[Upload] 이미지 리사이징: {width}x{height} -> {new_size[0]}x{new_size[1]}")

        # 5. 이미지를 BytesIO로 변환 (JPEG 최적화)
        output_buffer = io.BytesIO()
        image.save(output_buffer, format="JPEG", quality=85, optimize=True)
        output_buffer.seek(0)

        # 6. S3에 업로드
        user_id = current_user.get("_id", "anonymous")
        unique_filename = f"{uuid.uuid4()}.jpg"  # 항상 .jpg로 저장
        s3_key = f"reviews/{user_id}/{unique_filename}"

        image_url = s3_client.upload_file(
            output_buffer, s3_key, content_type="image/jpeg")

        logger.info(
            f"[Upload] 리뷰 이미지 S3 업로드 완료: {image_url}, size={len(contents)}")

        return {
            "success": True,
            "url": image_url,
            "filename": unique_filename
        }

    except Exception as e:
        logger.error(f"[Upload] 이미지 처리 실패: {e}", exc_info=True)
        raise HTTPException(
            status_code=400, detail="이미지 파일이 손상되었거나 처리할 수 없습니다.")
    finally:
        # 리소스 정리
        if image:
            image.close()
        if input_buffer:
            input_buffer.close()
        if output_buffer:
            output_buffer.close()


@router.post("/products/{product_id}/reviews", response_model=ReviewResponse, status_code=201)
async def create_review(
    product_id: str,
    review_data: ReviewCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    리뷰 작성

    - 로그인 필수
    - 한 사용자당 상품당 하나의 리뷰만 작성 가능
    """
    # 1. 사용자 정보 추출
    user_id = current_user.get("_id")
    user_name = current_user.get("name", "익명")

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

    # 7. 리뷰 요약 캐시 무효화
    await invalidate_review_summary_cache(db, product_id)

    logger.info(
        f"[Review] 리뷰 작성 완료: product_id={product_id}, user_id={user_id}, review_id={review_id}")

    return ReviewResponse(**new_review)


@router.get("/products/{product_id}/reviews", response_model=ReviewListResponse)
async def get_product_reviews(
    product_id: str,
    limit: int = Query(50, ge=1, le=100, description="페이지당 개수"),
    offset: int = Query(0, ge=0, description="시작 위치"),
    sort: str = Query(
        "recent", description="정렬 기준: recent | rating_high | rating_low | helpful"),
    topic: Optional[str] = Query(None, description="토픽(태그) 필터"),
    include_ids: Optional[str] = Query(None, description="우선 포함할 리뷰 ID 목록 (쉼표 구분)"),
    db: AsyncIOMotorDatabase = Depends(get_db),
    current_user: Optional[dict] = Depends(get_optional_current_user)
):
    """
    상품별 리뷰 조회

    - 로그인 불필요
    - 활성 리뷰만 조회
    - topic 파라미터로 특정 태그 필터링 가능
    """
    # 1. 상품 존재 여부 확인
    product = await get_product(db, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다")

    # 2. 정렬 기준 설정 (1차: 선택한 기준, 2차: 내용 유무, 3차: 최신순)
    sort_config = {
        "recent": [("createdAt", -1), ("hasContent", -1)],
        "rating_high": [("rating", -1), ("hasContent", -1), ("createdAt", -1)],
        "rating_low": [("rating", 1), ("hasContent", -1), ("createdAt", -1)],
        "helpful": [("helpful", -1), ("hasContent", -1), ("createdAt", -1)]
    }.get(sort, [("createdAt", -1), ("hasContent", -1)])

    user_id = current_user["_id"] if current_user else None

    # 기본 필터 조건
    base_match = {"productId": product_id, "status": "active"}
    # 토픽 필터 조건 (선택적) - 신뢰도 기준 이상만 필터링 (topicDistribution과 일치)
    topic_match = {
        **base_match,
        "categories.topics": topic,
        "categories.confidence": {"$gte": MIN_CATEGORY_CONFIDENCE}
    } if topic else base_match

    # 3. 활성 리뷰 개수 및 평점 분포 조회 (전체 기준, 토픽 필터 무관)
    stats_pipeline = [
        {"$match": base_match},
        {"$group": {
            "_id": {"$round": ["$rating", 0]},  # 평점별 그룹
            "count": {"$sum": 1}
        }}
    ]
    stats_result = await db[REVIEWS_COL].aggregate(stats_pipeline).to_list(length=5)

    # 분포 계산
    rating_counts = {int(s["_id"]): s["count"] for s in stats_result if s["_id"]}
    total = sum(rating_counts.values())

    rating_distribution = []
    for score in [5, 4, 3, 2, 1]:
        count = rating_counts.get(score, 0)
        percentage = round((count / total * 100), 1) if total > 0 else 0
        rating_distribution.append({"score": score, "count": count, "percentage": percentage})

    # 4. 토픽(태그) 분포 조회
    topic_pipeline = [
        {"$match": {"productId": product_id, "status": "active", "categories.topics": {"$exists": True, "$ne": []}}},
        {"$match": {"categories.confidence": {"$gte": MIN_CATEGORY_CONFIDENCE}}},
        {"$unwind": "$categories.topics"},
        {"$group": {"_id": "$categories.topics", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 20}  # 상위 20개 토픽
    ]
    topic_result = await db[REVIEWS_COL].aggregate(topic_pipeline).to_list(length=20)
    topic_distribution = [{"topic": t["_id"], "count": t["count"]} for t in topic_result if t["_id"]]

    # 5. 토픽 필터 적용 시 필터된 개수 조회
    filtered_total = total
    if topic:
        filtered_total = await db[REVIEWS_COL].count_documents(topic_match)

    # 6. include_ids 파싱 (우선 포함할 리뷰 ID 목록)
    priority_review_ids = []
    if include_ids:
        priority_review_ids = [rid.strip() for rid in include_ids.split(",") if rid.strip()]

    # 7. aggregation으로 hasContent 계산 후 정렬
    sort_dict = dict(sort_config)  # 순서 유지된 dict

    # 우선 포함 리뷰가 있으면 먼저 조회
    priority_reviews = []
    if priority_review_ids and offset == 0:  # 첫 페이지에서만 우선 포함
        priority_pipeline = [
            {"$match": {**base_match, "reviewId": {"$in": priority_review_ids}}},
            {"$addFields": {
                "hasContent": {
                    "$cond": [
                        {"$gt": [
                            {"$strLenCP": {"$trim": {"input": {"$ifNull": ["$content", ""]}}}},
                            0
                        ]},
                        1,
                        0
                    ]
                }
            }}
        ]
        priority_reviews = await db[REVIEWS_COL].aggregate(priority_pipeline).to_list(length=len(priority_review_ids))

    # 일반 리뷰 조회 (우선 포함 리뷰 제외)
    normal_match = topic_match.copy()
    if priority_review_ids:
        normal_match["reviewId"] = {"$nin": priority_review_ids}

    # 우선 포함 리뷰 수만큼 limit 조정
    adjusted_limit = limit - len(priority_reviews) if priority_reviews else limit
    adjusted_limit = max(adjusted_limit, 0)

    pipeline = [
        {"$match": normal_match},
        {"$addFields": {
            "hasContent": {
                "$cond": [
                    {"$gt": [
                        {"$strLenCP": {"$trim": {"input": {"$ifNull": ["$content", ""]}}}},
                        0
                    ]},
                    1,
                    0
                ]
            }
        }},
        {"$sort": sort_dict},
        {"$skip": offset},
        {"$limit": adjusted_limit}
    ]

    normal_reviews = await db[REVIEWS_COL].aggregate(pipeline).to_list(length=adjusted_limit)

    # 우선 포함 리뷰 + 일반 리뷰 합치기
    reviews = priority_reviews + normal_reviews

    # 7. 응답 변환 (None 값 처리)
    review_responses = []
    for r in reviews:
        # userId가 None이면 "unknown"으로 처리
        review_data = dict(r)
        if review_data.get("userId") is None:
            review_data["userId"] = "unknown"

        helpful_users = review_data.get("helpfulUsers", [])
        review_data["isHelpful"] = bool(user_id and user_id in helpful_users)
        review_data.pop("helpfulUsers", None)

        review_responses.append(ReviewResponse(**review_data))

    return ReviewListResponse(
        total=filtered_total,  # 필터 적용된 개수
        reviews=review_responses,
        ratingDistribution=rating_distribution,
        topicDistribution=topic_distribution
    )


@router.put("/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(
    review_id: str,
    review_data: ReviewUpdate,
    current_user: dict = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 수정

    - 로그인 필수
    - 본인이 작성한 리뷰만 수정 가능
    """
    # 1. 사용자 정보 추출
    user_id = current_user.get("_id")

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

    # 7. 리뷰 요약 캐시 무효화
    await invalidate_review_summary_cache(db, review["productId"])

    # 8. 수정된 리뷰 조회
    updated_review = await db[REVIEWS_COL].find_one({"reviewId": review_id})

    logger.info(f"[Review] 리뷰 수정 완료: review_id={review_id}")

    return ReviewResponse(**updated_review)


@router.delete("/reviews/{review_id}")
async def delete_review(
    review_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 삭제 (Soft Delete)

    - 로그인 필수
    - 본인이 작성한 리뷰만 삭제 가능
    """
    # 1. 사용자 정보 추출
    user_id = current_user.get("_id")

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

    # 6. 리뷰 요약 캐시 무효화
    await invalidate_review_summary_cache(db, review["productId"])

    logger.info(f"[Review] 리뷰 삭제 완료: review_id={review_id}")

    return {"success": True, "message": "리뷰가 삭제되었습니다"}


@router.post("/reviews/{review_id}/helpful", response_model=HelpfulResponse)
async def toggle_helpful(
    review_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    리뷰 '도움됨' 토글

    - 로그인 필수
    - 토글 방식: 클릭 → +1, 재클릭 → -1
    - helpfulUsers 배열로 중복 방지
    """
    # 1. 사용자 정보 추출
    user_id = current_user.get("_id")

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

    logger.info(
        f"[Review] 도움됨 토글: review_id={review_id}, user_id={user_id}, is_helpful={new_is_helpful}, helpful={new_helpful}")

    return HelpfulResponse(
        success=True,
        helpful=new_helpful,
        isHelpful=new_is_helpful
    )


@router.get("/users/me/reviews", response_model=ReviewListResponse)
async def get_my_reviews(
    limit: int = Query(20, ge=1, le=100, description="페이지당 개수"),
    offset: int = Query(0, ge=0, description="시작 위치"),
    current_user: dict = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    내가 쓴 리뷰 목록 조회

    - 로그인 필수
    - 최신순 정렬
    - 상품 정보 포함 (JOIN with aggregation)
    """
    # 1. 사용자 정보 추출
    user_id = current_user.get("_id")

    # 2. 개수 조회
    total = await db[REVIEWS_COL].count_documents({
        "userId": user_id,
        "status": "active"
    })

    # 3. 리뷰 조회 (페이지네이션)
    reviews = await db[REVIEWS_COL].find({
        "userId": user_id,
        "status": "active"
    }).sort("createdAt", -1).skip(offset).limit(limit).to_list(length=limit)

    # 4. 상품 정보 JOIN (ObjectId fallback 지원)
    enriched_reviews = []
    for review in reviews:
        product_id = review.get("productId")

        # 공통 유틸리티 함수로 상품 조회 (ObjectId fallback 자동 처리)
        product = await find_document_by_id(db, PRODUCTS_COL, product_id)

        # 리뷰 데이터에 상품 정보 추가
        review_data = dict(review)
        if product:
            review_data["productName"] = product.get("title", "알 수 없는 상품")
            review_data["productImage"] = product.get("image", "")
            review_data["productPrice"] = product.get("price", 0)
        else:
            review_data["productName"] = "삭제된 상품"
            review_data["productImage"] = ""
            review_data["productPrice"] = 0

        # userId None 처리
        if review_data.get("userId") is None:
            review_data["userId"] = "unknown"

        helpful_users = review_data.get("helpfulUsers", [])
        review_data["isHelpful"] = user_id in helpful_users
        review_data.pop("helpfulUsers", None)

        enriched_reviews.append(review_data)

    # 5. 응답 변환
    review_responses = [ReviewResponse(**r) for r in enriched_reviews]

    logger.info(
        f"[Review] 내 리뷰 조회: user_id={user_id}, total={total}, returned={len(review_responses)}")

    return ReviewListResponse(total=total, reviews=review_responses)


async def invalidate_review_summary_cache(db: AsyncIOMotorDatabase, product_id: str):
    """리뷰 요약 캐시 무효화"""
    try:
        await db[REVIEW_SUMMARIES_COL].delete_one({"productId": product_id})
        logger.info(f"[Cache] 리뷰 요약 캐시 무효화: product_id={product_id}")
    except Exception as e:
        logger.error(f"[Cache] 캐시 무효화 실패: {e}")


@router.get("/products/{product_id}/review-summary", response_model=ReviewSummaryResponse)
async def get_review_summary(
    product_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    상품의 모든 리뷰를 분석하여 AI 요약 생성 (캐싱)

    - 로그인 불필요
    - 캐시가 있으면 즉시 반환
    - 캐시 없으면 AI로 생성 후 7일 저장
    - 버튼 클릭 시 온디맨드 호출
    """
    # 1. 상품 존재 여부 확인
    product = await get_product(db, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다")

    # 2. 캐시 확인
    cached = await db[REVIEW_SUMMARIES_COL].find_one({"productId": product_id})
    if cached:
        logger.info(f"[Cache] 요약 캐시 히트: product_id={product_id}")
        return ReviewSummaryResponse(**cached)

    # 3. 모든 활성 리뷰 조회
    reviews = await db[REVIEWS_COL].find({
        "productId": product_id,
        "status": "active"
    }).to_list(length=None)

    if not reviews:
        # 리뷰가 없으면 간단한 메시지 반환
        result = ReviewSummaryResponse(
            productId=product_id,
            summary="아직 이 상품에 대한 리뷰가 없습니다.",
            averageRating=0,
            totalReviews=0,
            generatedAt=datetime.utcnow().isoformat() + "Z"
        )

        # 결과 캐싱 (리뷰 없는 경우도 캐싱)
        await db[REVIEW_SUMMARIES_COL].update_one(
            {"productId": product_id},
            {"$set": result.dict()},
            upsert=True
        )
        return result

    # 4. 리뷰 데이터 준비
    reviews_text = []
    total_rating = 0

    for review in reviews:
        rating = review.get("rating", 0)
        content = review.get("content", "")
        total_rating += rating

        review_line = f"평점: {rating}점"
        if content:
            review_line += f" / 내용: {content}"

        reviews_text.append(review_line)

    average_rating = round(total_rating / len(reviews), 1) if reviews else 0
    reviews_data = "\n".join(reviews_text)

    # 5. AI 요약 생성
    try:
        messages = [
            {"role": "user", "content": REVIEW_SUMMARY_PROMPT + "\n\n" + reviews_data}
        ]

        response = await bedrock_client.chat_with_tools(
            messages=messages,
            tools=[],
            tool_handlers={},
            max_iterations=1,
            temperature=0.3,
            max_tokens=1000
        )

        summary = response.get("response", "요약을 생성할 수 없습니다.")

        logger.info(
            f"[Review] 요약 생성 완료: product_id={product_id}, reviews={len(reviews)}, rating={average_rating}")

    except Exception as e:
        logger.error(f"[Review] AI 요약 생성 실패: {e}", exc_info=True)
        summary = f"'{product.get('title', '상품')}'에 대해 고객들은 평균 {average_rating}점을 주었습니다. 총 {len(reviews)}개의 리뷰가 있습니다."

    # 6. 결과 캐싱
    now = datetime.utcnow().isoformat() + "Z"
    cache_data = {
        "productId": product_id,
        "summary": summary,
        "averageRating": average_rating,
        "totalReviews": len(reviews),
        "generatedAt": now,
        "createdAt": datetime.utcnow()  # TTL 인덱스용
    }

    await db[REVIEW_SUMMARIES_COL].update_one(
        {"productId": product_id},
        {"$set": cache_data},
        upsert=True
    )

    logger.info(f"[Cache] 요약 캐시 저장: product_id={product_id}")

    # 7. 응답 반환
    return ReviewSummaryResponse(
        productId=product_id,
        summary=summary,
        averageRating=average_rating,
        totalReviews=len(reviews),
        generatedAt=now
    )
