from datetime import datetime, timezone
from typing import Literal, Optional, Dict, Any, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId

from .database import get_db
from .models import ORDERS_COL
from .user_router import get_current_user

router = APIRouter(prefix="/seller/orders", tags=["seller-orders"])

# 주문 상태는 프런트와 동일한 문자열을 사용한다.
OrderStatus = Literal["pending", "shipping", "completed", "canceled"]

STATUS_FILTER_MAP: Dict[OrderStatus, List[str]] = {
    "pending": ["PENDING", "PAID", "READY", "AWAITING_PAYMENT", "pending", "PREPARING", "READY_TO_SHIP", "배송준비중", "처리대기", "결제완료"],
    "shipping": ["SHIPPING", "DELIVERING", "IN_TRANSIT", "shipping", "배송중"],
    "completed": ["COMPLETED", "DONE", "DELIVERED", "SUCCESS", "completed", "배송완료", "완료", "구매확정"],
    "canceled": ["CANCELED", "CANCELLED", "REFUNDED", "FAILED", "canceled", "취소", "환불"],
}

def calculate_delivery_status(created_at: Optional[datetime]) -> OrderStatus:
    """
    주문 생성일을 기준으로 배송 상태를 자동 계산
    (generateDeliveryStatus.ts와 동일한 로직)
    """
    if not created_at:
        return "pending"

    now = datetime.now(timezone.utc)
    # created_at이 timezone-aware가 아니면 UTC로 가정
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    days_passed = (now - created_at).days

    if days_passed < 1:
        return "pending"
    elif days_passed < 4:
        return "shipping"
    else:
        return "completed"

def normalise_status(raw_status: Optional[str]) -> OrderStatus:
    if not raw_status:
        return "pending"
    upper = raw_status.upper()
    for ui_status, raw_values in STATUS_FILTER_MAP.items():
        if upper in raw_values:
            return ui_status
    return "pending"

def ensure_seller(current_user: dict):
    """판매자 계정이 아니라면 즉시 차단."""
    if not current_user.get("isSeller"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "판매자만 접근할 수 있습니다.")
    
@router.get("")
async def list_orders(
    status_filter: Optional[OrderStatus] = Query(None),
    q: Optional[str] = Query(None),
    page: int = Query(1, ge =1),
    limit: int = Query(20, ge=1, le=100),
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db)
):
    """
    판매자의 주문 목록을 상태·페이지네이션 조건으로 조회.
    """
    ensure_seller(current_user)

    seller_id = str(current_user["_id"])
    skip = (page - 1) * limit

    # 기본 match 조건 (판매자 ID만 적용, 상태 필터는 나중에 적용)
    match_stage: Dict[str, Any] = {"items.sellerId": seller_id}

    # 검색 조건 추가
    if q:
        search_conditions = []
        # 주문번호로 검색
        search_conditions.append({"order_id": {"$regex": q, "$options": "i"}})
        # 고객명으로 검색
        search_conditions.append({"customer_name": {"$regex": q, "$options": "i"}})
        # 상품명으로 검색 (items 배열 내 product_name)
        search_conditions.append({"items.product_name": {"$regex": q, "$options": "i"}})

        match_stage["$or"] = search_conditions

    base_stages = [
        {"$match": match_stage},
        {
            "$addFields": {
                "sellerItems": {
                    "$filter": {
                        "input": "$items",
                        "as": "item",
                        "cond": {"$eq": ["$$item.sellerId", seller_id]},
                    }
                }
            }
        },
        {"$match": {"sellerItems": {"$ne": []}}},
        {
            "$addFields": {
                "sellerAmount": {
                    "$sum": {
                        "$map": {
                            "input": "$sellerItems",
                            "as": "item",
                            "in": {
                                "$multiply": ["$$item.quantity", "$$item.price"]
                            },
                        }
                    }
                },
                "primaryProduct": {
                    "$arrayElemAt": ["$sellerItems.product_name", 0]
                },
                "itemCount": {"$size": "$sellerItems"},
            }
        },
    ]

    data_pipeline = base_stages + [
        {"$sort": {"created_at": -1}},
        {"$skip": skip},
        {"$limit": limit},
        {
            "$project": {
                "_id": 1,
                "order_id": 1,
                "customer_name": 1,
                "status": 1,
                "created_at": 1,
                "sellerAmount": 1,
                "primaryProduct": 1,
                "itemCount": 1,
                "sellerItems": 1,
            }
        },
    ]

    total_pipeline = base_stages + [{"$count": "count"}]

    facet_pipeline = [
        {
            "$facet": {
                "data": data_pipeline,
                "total": total_pipeline,
            }
        }
    ]

    # 모든 주문 가져오기 (페이지네이션 전)
    all_orders_pipeline = base_stages + [{"$sort": {"created_at": -1}}]
    all_raw_orders = await db[ORDERS_COL].aggregate(all_orders_pipeline).to_list(length=None)

    # 상태 계산 및 필터링
    all_orders = []
    for order in all_raw_orders:
        products = [
            {
                "productName": item.get("product_name"),
                "quantity": item.get("quantity"),
                "price": item.get("price"),
                "imageUrl": item.get("image_url"),
            }
            for item in order.get("sellerItems", [])
        ]

        # 배송 현황 로직과 동기화: 주문 날짜 기준으로 상태 자동 계산
        calculated_status = calculate_delivery_status(order.get("created_at"))

        order_data = {
            "_id": str(order["_id"]),
            "order_id": order.get("order_id"),
            "customerName": order.get("customer_name"),
            "status": calculated_status,
            "created_at": order.get("created_at"),
            "amount": order.get("sellerAmount", 0),
            "productName": order.get("primaryProduct"),
            "itemCount": order.get("itemCount", 0),
            "products": products,
        }

        # 상태 필터 적용 (계산된 상태 기준)
        if status_filter is None or calculated_status == status_filter:
            all_orders.append(order_data)

    # 필터링된 전체 개수
    total = len(all_orders)

    # Python에서 페이지네이션 적용
    start_idx = skip
    end_idx = skip + limit
    orders = all_orders[start_idx:end_idx]

    return {"items": orders, "total": total, "page": page, "limit": limit}

@router.patch("/{order_id}/status")
async def update_order_status(
    order_id: str,
    new_status: OrderStatus,
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    단일 주문의 상태를 업데이트. 판매자 본인 주문만 변경 가능.
    """
    ensure_seller(current_user)

    try:
        order_obj_id = ObjectId(order_id)
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "유효하지 않은 주문 ID입니다.")

    order = await db[ORDERS_COL].find_one({"_id": order_obj_id})
    if not order:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "주문을 찾을 수 없습니다.")

    seller_id = str(current_user["_id"])
    has_seller_items = any(
        item.get("sellerId") == seller_id for item in order.get("items", [])
    )
    if not has_seller_items:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "해당 주문에 대한 권한이 없습니다."
        )

    result = await db[ORDERS_COL].update_one(
        {"_id": order_obj_id},
        {"$set": {"status": new_status, "updated_at": datetime.utcnow()}},
    )

    if result.matched_count == 0:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "주문 상태 변경에 실패했습니다.")
    
    updated = await db[ORDERS_COL].find_one({"_id": order_obj_id})
    updated["_id"] = str(updated["_id"])
    return updated

@router.get("/dashboard")
async def order_dashboard(
    current_user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    주문 상태별 건수와 AI 사기 탐지 목록을 한 번에 반환.
    """
    ensure_seller(current_user)

    seller_id = str(current_user["_id"])

    # 모든 주문을 가져와서 계산된 상태로 카운트
    all_orders_pipeline = [
        {"$match": {"items.sellerId": seller_id}},
    ]
    all_orders = await db[ORDERS_COL].aggregate(all_orders_pipeline).to_list(length=None)

    status_counts: Dict[str, int] = {
        "pending": 0,
        "shipping": 0,
        "completed": 0,
        "canceled": 0,
    }

    for order in all_orders:
        # 배송 현황 로직으로 상태 계산
        calculated_status = calculate_delivery_status(order.get("created_at"))
        if calculated_status in status_counts:
            status_counts[calculated_status] += 1

    status_counts["total"] = sum(status_counts.values())

    suspicious_cursor = db[ORDERS_COL].find(
        {"items.sellerId": seller_id, "isSuspicious": True},
        {"order_id": 1, "fraudReasons": 1, "created_at": 1},
    ).sort("created_at", -1).limit(5)
    suspicious = await suspicious_cursor.to_list(length=5)
    for row in suspicious:
        row["_id"] = str(row["_id"])

    return {"statusCounts": status_counts, "suspiciousOrders": suspicious}
