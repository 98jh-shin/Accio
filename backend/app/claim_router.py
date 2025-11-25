# backend/app/claim_router.py
from fastapi import APIRouter, Depends, HTTPException, status, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId
from datetime import datetime, timezone
import logging
from typing import Literal

from .database import get_db
from .user_router import get_current_user
from .models import CLAIMS_COL, ORDERS_COL
from .claim_schemas import (
    CancelOrderRequest,
    ReturnRequest,
    ClaimOut,
    ClaimListResponse,
)

router = APIRouter(prefix="/claims", tags=["claims"])
logger = logging.getLogger(__name__)


def generate_claim_id() -> str:
    """클레임 ID 생성 (CL-YYYYMMDD-XXXX)"""
    from datetime import datetime
    import random
    now = datetime.now()
    date_str = now.strftime("%Y%m%d")
    random_str = str(random.randint(1000, 9999))
    return f"CL-{date_str}-{random_str}"


@router.post("/cancel", response_model=ClaimOut, status_code=status.HTTP_201_CREATED)
async def cancel_order(
    request: CancelOrderRequest,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """주문 취소 신청"""

    user_id = str(current_user["_id"])

    # 주문 조회
    order = await db[ORDERS_COL].find_one({
        "order_id": request.order_id,
        "user_id": user_id
    })

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="주문을 찾을 수 없습니다."
        )

    # 주문 상태 확인 및 날짜 기반 검증
    order_status = order.get("status", "").upper()

    # 취소 불가 상태
    if order_status in ["COMPLETED", "CANCELED"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="이미 배송이 완료되었거나 취소된 주문입니다."
        )

    # 날짜 기반 취소 제한
    approved_at = order.get("approved_at")
    if approved_at:
        if isinstance(approved_at, str):
            try:
                approved_at = datetime.fromisoformat(approved_at.replace('Z', '+00:00'))
            except:
                approved_at = datetime.now(timezone.utc)

        hours_passed = (datetime.now(timezone.utc) - approved_at).total_seconds() / 3600

        # SHIPPING 상태는 24시간 이내만 취소 가능
        if order_status == "SHIPPING" and hours_passed > 24:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="배송이 시작되어 취소할 수 없습니다. 반품을 이용해주세요."
            )

        # PAID 상태는 48시간 이내만 취소 가능
        if order_status == "PAID" and hours_passed > 48:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="주문 후 48시간이 지나 취소할 수 없습니다. 반품을 이용해주세요."
            )

    # 이미 클레임이 있는지 확인
    existing_claim = await db[CLAIMS_COL].find_one({
        "order_id": request.order_id,
        "type": "cancel",
        "status": {"$in": ["pending", "approved"]}
    })

    if existing_claim:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="이미 취소 신청된 주문입니다."
        )

    # 판매자 ID 추출 (첫 번째 아이템의 sellerId 사용)
    items = order.get("items", [])
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="주문 상품 정보가 없습니다."
        )

    seller_id = items[0].get("sellerId") or items[0].get("seller_id")

    # 클레임 데이터 생성
    claim_data = {
        "claim_id": generate_claim_id(),
        "type": "cancel",
        "order_id": request.order_id,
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
        "reason": request.reason,
        "reason_detail": request.reason_detail,
        "images": [],
        "status": "pending",
        "refund_amount": order.get("amount", 0),
        "category": request.category,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    # DB 저장
    result = await db[CLAIMS_COL].insert_one(claim_data)
    created_claim = await db[CLAIMS_COL].find_one({"_id": result.inserted_id})

    logger.info(f"주문 취소 신청 완료 - Claim ID: {claim_data['claim_id']}, Order ID: {request.order_id}")

    return ClaimOut(
        id=str(created_claim["_id"]),
        category=created_claim.get("ai_analysis", {}).get("category"),
        **{k: v for k, v in created_claim.items() if k != "_id" and k != "ai_analysis"}
    )


@router.post("/return", response_model=ClaimOut, status_code=status.HTTP_201_CREATED)
async def request_return(
    request: ReturnRequest,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """반품 신청"""

    user_id = str(current_user["_id"])

    # 주문 조회
    order = await db[ORDERS_COL].find_one({
        "order_id": request.order_id,
        "user_id": user_id
    })

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="주문을 찾을 수 없습니다."
        )

    # 주문 상태 확인 및 날짜 기반 검증
    order_status = order.get("status", "").upper()

    # 반품 불가 상태
    if order_status in ["PENDING", "READY", "CANCELED"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="배송이 시작되지 않았거나 취소된 주문은 반품할 수 없습니다."
        )

    # 날짜 기반 반품 가능 여부 확인
    approved_at = order.get("approved_at")
    if approved_at:
        if isinstance(approved_at, str):
            try:
                approved_at = datetime.fromisoformat(approved_at.replace('Z', '+00:00'))
            except:
                approved_at = datetime.now(timezone.utc)

        days_passed = (datetime.now(timezone.utc) - approved_at).days

        # 최소 배송 기간 체크 (2일 이상 경과해야 반품 가능)
        if days_passed < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="배송 중인 주문입니다. 배송 완료까지 기다려주세요."
            )

        # 반품 기간 체크 (배송 완료 후 7일, 총 11일 이내)
        if days_passed > 11:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="반품 가능 기간(배송 완료 후 7일)이 지났습니다."
            )

    # 이미 클레임이 있는지 확인
    existing_claim = await db[CLAIMS_COL].find_one({
        "order_id": request.order_id,
        "type": "return",
        "status": {"$in": ["pending", "approved"]}
    })

    if existing_claim:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="이미 반품 신청된 주문입니다."
        )

    # 판매자 ID 추출
    items = order.get("items", [])
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="주문 상품 정보가 없습니다."
        )

    seller_id = items[0].get("sellerId") or items[0].get("seller_id")

    # 반품 금액 계산
    refund_amount = sum(
        item.price * item.quantity
        for item in request.items
    )

    # 클레임 데이터 생성
    claim_data = {
        "claim_id": generate_claim_id(),
        "type": "return",
        "order_id": request.order_id,
        "user_id": user_id,
        "seller_id": seller_id,
        "items": [item.dict() for item in request.items],
        "reason": request.reason,
        "reason_detail": request.reason_detail,
        "images": request.images,
        "status": "pending",
        "refund_amount": refund_amount,
        "category": request.category,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }

    # DB 저장
    result = await db[CLAIMS_COL].insert_one(claim_data)
    created_claim = await db[CLAIMS_COL].find_one({"_id": result.inserted_id})

    logger.info(f"반품 신청 완료 - Claim ID: {claim_data['claim_id']}, Order ID: {request.order_id}")

    return ClaimOut(
        id=str(created_claim["_id"]),
        category=created_claim.get("ai_analysis", {}).get("category"),
        **{k: v for k, v in created_claim.items() if k != "_id" and k != "ai_analysis"}
    )


@router.get("", response_model=ClaimListResponse)
async def get_my_claims(
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
    type: Literal["cancel", "return"] | None = Query(None, description="클레임 타입"),
    status: Literal["pending", "approved", "rejected", "completed"] | None = Query(None, description="클레임 상태"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
):
    """내 클레임 목록 조회"""

    user_id = str(current_user["_id"])

    # 필터 구성
    filter_query = {"user_id": user_id}
    if type:
        filter_query["type"] = type
    if status:
        filter_query["status"] = status

    # 총 개수
    total = await db[CLAIMS_COL].count_documents(filter_query)

    # 목록 조회
    cursor = db[CLAIMS_COL].find(filter_query).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
    claims = await cursor.to_list(length=limit)

    return ClaimListResponse(
        items=[
            ClaimOut(
                id=str(claim["_id"]),
                **{k: v for k, v in claim.items() if k != "_id"}
            )
            for claim in claims
        ],
        total=total,
        page=page,
        limit=limit,
    )


@router.delete("/{claim_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_claim(
    claim_id: str,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """클레임 취소 (pending 상태만 가능)"""

    user_id = str(current_user["_id"])

    try:
        claim = await db[CLAIMS_COL].find_one({
            "_id": ObjectId(claim_id),
            "user_id": user_id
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
            detail="대기 중인 클레임만 취소할 수 있습니다."
        )

    # 삭제
    result = await db[CLAIMS_COL].delete_one({"_id": ObjectId(claim_id)})

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="클레임 삭제에 실패했습니다."
        )

    logger.info(f"클레임 취소 완료 - Claim ID: {claim.get('claim_id')}")
    return None
