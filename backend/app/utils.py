"""공통 유틸리티 함수"""
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId
from typing import Optional, Dict, Any
import logging

logger = logging.getLogger(__name__)


async def find_document_by_id(
    db: AsyncIOMotorDatabase,
    collection: str,
    doc_id: str
) -> Optional[Dict[str, Any]]:
    """
    문서 조회 (string ID와 ObjectId 모두 지원)

    Args:
        db: MongoDB 데이터베이스
        collection: 컬렉션 이름
        doc_id: 문서 ID (string 또는 ObjectId 형식)

    Returns:
        문서 딕셔너리 또는 None
    """
    # 먼저 string ID로 조회
    document = await db[collection].find_one({"_id": doc_id})

    # 찾지 못하면 ObjectId로 재시도
    if not document:
        try:
            obj_id = ObjectId(doc_id)
            document = await db[collection].find_one({"_id": obj_id})
            if document:
                logger.debug(f"[Utils] ObjectId로 문서 조회 성공: {collection}/{doc_id}")
        except Exception as e:
            logger.debug(f"[Utils] ObjectId 변환 실패: {doc_id}, {e}")

    return document


async def update_document_by_id(
    db: AsyncIOMotorDatabase,
    collection: str,
    doc_id: str,
    update_data: Dict[str, Any]
) -> bool:
    """
    문서 업데이트 (string ID와 ObjectId 모두 지원)

    Args:
        db: MongoDB 데이터베이스
        collection: 컬렉션 이름
        doc_id: 문서 ID
        update_data: 업데이트할 데이터 ($set, $push 등 포함)

    Returns:
        업데이트 성공 여부
    """
    # 먼저 string ID로 업데이트 시도
    result = await db[collection].update_one({"_id": doc_id}, update_data)

    # 실패하면 ObjectId로 재시도
    if result.matched_count == 0:
        try:
            obj_id = ObjectId(doc_id)
            result = await db[collection].update_one({"_id": obj_id}, update_data)
            if result.matched_count > 0:
                logger.debug(f"[Utils] ObjectId로 문서 업데이트 성공: {collection}/{doc_id}")
        except Exception as e:
            logger.debug(f"[Utils] ObjectId 변환 실패: {doc_id}, {e}")

    return result.matched_count > 0
