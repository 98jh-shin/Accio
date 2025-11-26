# backend/app/claim_schemas.py
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Literal


class AIAnalysis(BaseModel):
    """AI 분석 결과"""
    category: str | None = None
    seller_fault: bool | None = None
    sentiment: Literal["angry", "disappointed", "neutral"] | None = None
    priority: Literal["high", "medium", "low"] | None = None
    keywords: list[str] = Field(default_factory=list)
    severity: Literal["high", "medium", "low"] | None = None
    suggested_action: str | None = None
    estimated_shipping_fee: int = 0


class ClaimItemBase(BaseModel):
    """클레임할 상품 정보"""
    product_id: str
    product_name: str
    quantity: int
    price: int
    image_url: str | None = None
    selected_color: str | None = None
    selected_size: str | None = None


class CancelOrderRequest(BaseModel):
    """주문 취소 요청"""
    order_id: str
    reason: Literal["change_mind", "duplicate_order", "wrong_product", "other"]
    reason_detail: str | None = None


class ReturnRequest(BaseModel):
    """반품 신청 요청"""
    order_id: str
    items: list[ClaimItemBase]  # 반품할 상품 목록
    reason: Literal["defective", "wrong_product", "not_as_described", "change_mind", "other"]
    reason_detail: str | None = None
    images: list[str] = Field(default_factory=list)  # 증빙 사진 URL


class ClaimOut(BaseModel):
    """클레임 응답"""
    id: str
    claim_id: str  # "CL-20250120-XXXX"
    type: Literal["cancel", "return"]
    order_id: str
    user_id: str
    seller_id: str | None = None
    items: list[ClaimItemBase]
    reason: str
    reason_detail: str | None = None
    images: list[str] = Field(default_factory=list)
    status: Literal["pending", "approved", "rejected", "completed"]
    refund_amount: int
    refund_method: str | None = None  # "card", "bank", "point"
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    ai_analysis: AIAnalysis | None = None


class ClaimListResponse(BaseModel):
    """클레임 목록 응답"""
    items: list[ClaimOut]
    total: int
    page: int
    limit: int


class ClaimApproveRequest(BaseModel):
    """클레임 승인 요청"""
    refund_method: str = "card"  # "card", "bank", "point"


class ClaimRejectRequest(BaseModel):
    """클레임 거부 요청"""
    rejection_reason: str
