# backend/app/seller_claim.py
from fastapi import APIRouter, Depends, HTTPException, status, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId
from datetime import datetime, timezone
import logging
from typing import Literal

from .database import get_db
from .user_router import get_current_user
from .models import CLAIMS_COL
from .claim_schemas import (
    ClaimOut,
    ClaimListResponse,
    ClaimApproveRequest,
    ClaimRejectRequest,
)

router = APIRouter(prefix="/seller/claims", tags=["seller_claims"])
logger = logging.getLogger(__name__)


@router.get("", response_model=ClaimListResponse)
async def get_seller_claims(
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
    type: Literal["cancel", "return"] | None = Query(None, description="클레임 타입"),
    status: Literal["pending", "approved", "rejected", "completed"] | None = Query(None, description="클레임 상태"),
    category: str | None = Query(None, description="클레임 카테고리"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
):
    """판매자 클레임 목록 조회"""

    # 판매자 권한 확인
    if not current_user.get("isSeller"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="판매자만 접근할 수 있습니다."
        )

    seller_id = str(current_user["_id"])

    # 필터 구성
    filter_query = {"seller_id": seller_id}
    if type:
        filter_query["type"] = type
    if status:
        filter_query["status"] = status
    if category:
        filter_query["ai_analysis.category"] = category

    # 총 개수
    total = await db[CLAIMS_COL].count_documents(filter_query)

    # 목록 조회
    cursor = db[CLAIMS_COL].find(filter_query).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
    claims = await cursor.to_list(length=limit)

    return ClaimListResponse(
        items=[
            ClaimOut(
                id=str(claim["_id"]),
                category=claim.get("ai_analysis", {}).get("category"),  # ai_analysis.category 추출
                **{k: v for k, v in claim.items() if k != "_id" and k != "ai_analysis"}  # ai_analysis 제외
            )
            for claim in claims
        ],
        total=total,
        page=page,
        limit=limit,
    )


@router.patch("/{claim_id}/approve", response_model=ClaimOut)
async def approve_claim(
    claim_id: str,
    request: ClaimApproveRequest,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """클레임 승인"""

    # 판매자 권한 확인
    if not current_user.get("isSeller"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="판매자만 접근할 수 있습니다."
        )

    seller_id = str(current_user["_id"])

    try:
        claim = await db[CLAIMS_COL].find_one({
            "_id": ObjectId(claim_id),
            "seller_id": seller_id
        })
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="유효하지 않은 클레임 ID입니다."
        )

    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="클레임을 찾을 수 없습니다."
        )

    if claim.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="대기 중인 클레임만 승인할 수 있습니다."
        )

    # 클레임 승인
    update_data = {
        "status": "approved",
        "refund_method": request.refund_method,
        "approved_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    result = await db[CLAIMS_COL].update_one(
        {"_id": ObjectId(claim_id)},
        {"$set": update_data}
    )

    if result.modified_count == 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="클레임 승인에 실패했습니다."
        )

    # TODO: 환불 처리 로직 추가
    # - 결제 시스템과 연동하여 실제 환불 처리
    # - 주문 상태 업데이트 (status = "canceled" or "returned")

    updated_claim = await db[CLAIMS_COL].find_one({"_id": ObjectId(claim_id)})

    logger.info(f"클레임 승인 완료 - Claim ID: {claim.get('claim_id')}, Type: {claim.get('type')}")

    return ClaimOut(
        id=str(updated_claim["_id"]),
        category=updated_claim.get("ai_analysis", {}).get("category"),
        **{k: v for k, v in updated_claim.items() if k != "_id" and k != "ai_analysis"}
    )


@router.patch("/{claim_id}/reject", response_model=ClaimOut)
async def reject_claim(
    claim_id: str,
    request: ClaimRejectRequest,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """클레임 거부"""

    # 판매자 권한 확인
    if not current_user.get("isSeller"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="판매자만 접근할 수 있습니다."
        )

    seller_id = str(current_user["_id"])

    try:
        claim = await db[CLAIMS_COL].find_one({
            "_id": ObjectId(claim_id),
            "seller_id": seller_id
        })
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="유효하지 않은 클레임 ID입니다."
        )

    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="클레임을 찾을 수 없습니다."
        )

    if claim.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="대기 중인 클레임만 거부할 수 있습니다."
        )

    # 클레임 거부
    update_data = {
        "status": "rejected",
        "rejected_at": datetime.now(timezone.utc),
        "rejection_reason": request.rejection_reason,
        "updated_at": datetime.now(timezone.utc),
    }

    result = await db[CLAIMS_COL].update_one(
        {"_id": ObjectId(claim_id)},
        {"$set": update_data}
    )

    if result.modified_count == 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="클레임 거부에 실패했습니다."
        )

    updated_claim = await db[CLAIMS_COL].find_one({"_id": ObjectId(claim_id)})

    logger.info(f"클레임 거부 완료 - Claim ID: {claim.get('claim_id')}, Reason: {request.rejection_reason}")

    return ClaimOut(
        id=str(updated_claim["_id"]),
        category=updated_claim.get("ai_analysis", {}).get("category"),
        **{k: v for k, v in updated_claim.items() if k != "_id" and k != "ai_analysis"}
    )


@router.get("/dashboard")
async def get_claims_dashboard(
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """판매자 클레임 대시보드 통계"""

    # 판매자 권한 확인
    if not current_user.get("isSeller"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="판매자만 접근할 수 있습니다."
        )

    seller_id = str(current_user["_id"])

    # 통계 집계
    pipeline = [
        {"$match": {"seller_id": seller_id}},
        {"$group": {
            "_id": {
                "type": "$type",
                "status": "$status"
            },
            "count": {"$sum": 1},
            "total_refund": {"$sum": "$refund_amount"}
        }}
    ]

    results = await db[CLAIMS_COL].aggregate(pipeline).to_list(length=None)

    # 결과 포맷팅
    stats = {
        "cancel": {"pending": 0, "approved": 0, "rejected": 0, "total_refund": 0},
        "return": {"pending": 0, "approved": 0, "rejected": 0, "total_refund": 0},
        "total": {"pending": 0, "approved": 0, "rejected": 0, "completed": 0}
    }

    for result in results:
        claim_type = result["_id"]["type"]
        claim_status = result["_id"]["status"]
        count = result["count"]
        total_refund = result["total_refund"]

        if claim_type in stats:
            stats[claim_type][claim_status] = count
            stats[claim_type]["total_refund"] += total_refund

        stats["total"][claim_status] = stats["total"].get(claim_status, 0) + count

    return stats
