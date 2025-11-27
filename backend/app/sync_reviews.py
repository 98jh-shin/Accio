"""
reviewCount와 rating 필드만 MongoDB → Elasticsearch 부분 동기화

전체 문서를 재색인하지 않고 reviewCount와 rating 필드만 업데이트하여
실행 시간을 크게 단축합니다 (약 90% 감소).

실행 방법:
    docker exec -it mall-haebwa-backend-1 python -m app.sync_reviews
"""
import os
import sys
import logging
from pymongo import MongoClient
from elasticsearch import Elasticsearch, helpers
from dotenv import load_dotenv

# 환경 변수 로드
load_dotenv()

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# MongoDB 설정
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "ecommerce_ai")
PRODUCTS_COL = "products_v3"

# Elasticsearch 설정
ELASTICSEARCH_URL = os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200")
ELASTICSEARCH_INDEX = os.getenv("ELASTICSEARCH_INDEX", "products")


def sync_review_fields_only(batch_size: int = 1000, dry_run: bool = False):
    """
    reviewCount와 rating 필드만 MongoDB → Elasticsearch 동기화
    
    Args:
        batch_size: Bulk 업데이트 배치 크기 (기본: 1000)
        dry_run: True면 실제 업데이트 없이 시뮬레이션만 수행
    """
    try:
        logger.info("=" * 80)
        logger.info("📊 reviewCount/rating 필드 부분 동기화 시작")
        logger.info("=" * 80)
        
        # MongoDB 연결
        logger.info(f"🔗 MongoDB 연결 중... ({MONGODB_URL})")
        mongo_client = MongoClient(MONGODB_URL)
        db = mongo_client[MONGODB_DB_NAME]
        collection = db[PRODUCTS_COL]
        
        # Elasticsearch 연결
        logger.info(f"🔗 Elasticsearch 연결 중... ({ELASTICSEARCH_URL})")
        es = Elasticsearch(ELASTICSEARCH_URL)
        
        # 연결 확인
        if not es.ping():
            raise ConnectionError("Elasticsearch 연결 실패")
        
        logger.info(f"✅ 연결 성공: MongoDB ({MONGODB_DB_NAME}.{PRODUCTS_COL}), ES ({ELASTICSEARCH_INDEX})")
        
        # MongoDB에서 _id, reviewCount, rating만 조회 (프로젝션 사용)
        logger.info("📥 MongoDB에서 데이터 조회 중...")
        total_docs = collection.count_documents({})
        logger.info(f"📊 전체 상품 수: {total_docs:,}개")
        
        cursor = collection.find(
            {},
            {"_id": 1, "reviewCount": 1, "rating": 1}
        ).batch_size(batch_size)
        
        # Bulk 업데이트 액션 생성
        actions = []
        processed = 0
        updated = 0
        errors = 0
        
        for doc in cursor:
            mongo_id = str(doc["_id"])
            review_count = int(doc.get("reviewCount") or 0)
            rating = float(doc.get("rating") or 0)
            
            actions.append({
                "_op_type": "update",
                "_index": ELASTICSEARCH_INDEX,
                "_id": mongo_id,
                "doc": {
                    "reviewCount": review_count,
                    "rating": rating
                }
            })
            
            processed += 1
            
            # 배치 크기에 도달하면 Bulk 실행
            if len(actions) >= batch_size:
                if not dry_run:
                    success, failed = helpers.bulk(
                        es, 
                        actions, 
                        stats_only=True, 
                        raise_on_error=False
                    )
                    updated += success
                    errors += failed
                    logger.info(f"⏳ 진행: {processed:,}/{total_docs:,} ({processed/total_docs*100:.1f}%) | "
                              f"업데이트 성공: {updated:,} | 실패: {errors:,}")
                else:
                    logger.info(f"🔍 [DRY RUN] {processed:,}/{total_docs:,} 문서 처리됨 (실제 업데이트 안 함)")
                
                actions = []
        
        # 남은 액션 처리
        if actions:
            if not dry_run:
                success, failed = helpers.bulk(
                    es, 
                    actions, 
                    stats_only=True, 
                    raise_on_error=False
                )
                updated += success
                errors += failed
            else:
                logger.info(f"🔍 [DRY RUN] 마지막 {len(actions):,}개 문서 처리됨")
        
        # 결과 출력
        logger.info("=" * 80)
        if dry_run:
            logger.info(f"🔍 [DRY RUN] 시뮬레이션 완료: {processed:,}개 문서 확인됨")
        else:
            logger.info(f"✅ 동기화 완료!")
            logger.info(f"   - 처리된 문서: {processed:,}개")
            logger.info(f"   - 업데이트 성공: {updated:,}개")
            logger.info(f"   - 업데이트 실패: {errors:,}개")
            
            if errors > 0:
                logger.warning(f"⚠️ {errors}개 문서 업데이트 실패 - Elasticsearch 로그 확인 필요")
        
        logger.info("=" * 80)
        
        # 연결 종료
        mongo_client.close()
        es.close()
        
        return {
            "processed": processed,
            "updated": updated,
            "errors": errors
        }
        
    except Exception as e:
        logger.error(f"❌ 동기화 실패: {e}", exc_info=True)
        raise


def sync_single_product(product_id: str):
    """
    특정 상품 하나만 reviewCount/rating 동기화
    
    Args:
        product_id: MongoDB _id (문자열)
    """
    try:
        logger.info(f"🔄 상품 {product_id} 동기화 시작")
        
        # MongoDB 연결
        mongo_client = MongoClient(MONGODB_URL)
        db = mongo_client[MONGODB_DB_NAME]
        collection = db[PRODUCTS_COL]
        
        # Elasticsearch 연결
        es = Elasticsearch(ELASTICSEARCH_URL)
        
        # MongoDB에서 데이터 조회
        from bson import ObjectId
        doc = collection.find_one(
            {"_id": ObjectId(product_id)},
            {"_id": 1, "reviewCount": 1, "rating": 1}
        )
        
        if not doc:
            logger.error(f"❌ 상품 {product_id}를 MongoDB에서 찾을 수 없습니다")
            return False
        
        review_count = int(doc.get("reviewCount") or 0)
        rating = float(doc.get("rating") or 0)
        
        # Elasticsearch 업데이트
        es.update(
            index=ELASTICSEARCH_INDEX,
            id=product_id,
            body={
                "doc": {
                    "reviewCount": review_count,
                    "rating": rating
                }
            }
        )
        
        logger.info(f"✅ 상품 {product_id} 동기화 완료 (reviewCount: {review_count}, rating: {rating})")
        
        # 연결 종료
        mongo_client.close()
        es.close()
        
        return True
        
    except Exception as e:
        logger.error(f"❌ 상품 {product_id} 동기화 실패: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="reviewCount/rating 필드 부분 동기화")
    parser.add_argument(
        "--dry-run", 
        action="store_true", 
        help="실제 업데이트 없이 시뮬레이션만 수행"
    )
    parser.add_argument(
        "--batch-size", 
        type=int, 
        default=1000, 
        help="Bulk 업데이트 배치 크기 (기본: 1000)"
    )
    parser.add_argument(
        "--product-id",
        type=str,
        help="특정 상품 하나만 동기화 (MongoDB _id)"
    )
    
    args = parser.parse_args()
    
    try:
        if args.product_id:
            # 단일 상품 동기화
            sync_single_product(args.product_id)
        else:
            # 전체 동기화
            sync_review_fields_only(
                batch_size=args.batch_size,
                dry_run=args.dry_run
            )
    except KeyboardInterrupt:
        logger.info("\n⏸️ 사용자에 의해 중단됨")
        sys.exit(1)
    except Exception as e:
        logger.error(f"❌ 실행 실패: {e}")
        sys.exit(1)
