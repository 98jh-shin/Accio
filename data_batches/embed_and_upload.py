#!/usr/bin/env python3
"""
Bedrock Titan v1으로 임베딩 생성 후 MongoDB 업로드
1536 차원 벡터 생성
"""
import os
import sys
import json
import boto3
import time
from pathlib import Path
from pymongo import MongoClient
from datetime import datetime

# Unbuffered 출력
sys.stdout = os.fdopen(sys.stdout.fileno(), 'w', buffering=1)

# ===== 설정 =====
PROCESSED_DIR = "processed_batches"
MODEL_ID = "amazon.titan-embed-text-v1"
EMBEDDING_DIM = 1536

# MongoDB 설정
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://54.116.26.141:27017/?directConnection=true")
DB_NAME = "mall_haebwa"
COLLECTION_NAME = "products"

# 배치 설정
EMBEDDING_BATCH_SIZE = 25  # Bedrock 한 번에 처리할 제품 수
MONGO_BATCH_SIZE = 100     # MongoDB 한 번에 업로드할 제품 수

# 비용 계산
INPUT_PRICE = 0.0001  # per 1K tokens

# ===== Bedrock 클라이언트 =====
bedrock = boto3.client(
    'bedrock-runtime',
    region_name='ap-northeast-2',
)

def create_search_text(product, processed):
    """검색용 텍스트 생성"""
    parts = []

    # 제목
    if product.get("title"):
        parts.append(product["title"])

    # 브랜드
    if processed.get("brand"):
        parts.append(f"브랜드: {processed['brand']}")

    # 카테고리
    if processed.get("categoryPath"):
        category = " > ".join(processed["categoryPath"])
        parts.append(f"카테고리: {category}")

    # 요약
    if processed.get("summary"):
        parts.append(processed["summary"])

    # 키워드
    keywords = processed.get("searchKeywords", {})
    if keywords.get("tags"):
        parts.append("태그: " + ", ".join(keywords["tags"][:10]))
    if keywords.get("features"):
        parts.append("특징: " + ", ".join(keywords["features"][:5]))

    return " | ".join(parts)

def embed_text(text):
    """Bedrock Titan v1으로 임베딩 생성"""
    try:
        response = bedrock.invoke_model(
            modelId=MODEL_ID,
            body=json.dumps({
                "inputText": text
            })
        )

        result = json.loads(response['body'].read())
        embedding = result.get('embedding')
        input_tokens = result.get('inputTextTokenCount', 0)

        return embedding, input_tokens

    except Exception as e:
        print(f"  ⚠️  임베딩 실패: {e}")
        return None, 0

def load_batch_file(batch_file):
    """배치 파일 로드"""
    with open(batch_file, 'r', encoding='utf-8') as f:
        return json.load(f)

def prepare_mongo_document(product_original, processed_data, embedding):
    """MongoDB 문서 준비"""
    # 원본 데이터에서 필요한 필드
    doc = {
        "_id": processed_data["id"],  # 원본 ID를 _id로 사용
        "title": product_original.get("title"),
        "brand": product_original.get("brand"),
        "category1": product_original.get("category1"),
        "category2": product_original.get("category2"),
        "category3": product_original.get("category3"),
        "category4": product_original.get("category4"),
        "lprice": product_original.get("lprice"),
        "mallName": product_original.get("mallName"),
        "image": product_original.get("image"),
        "link": product_original.get("link"),

        # 처리된 데이터
        "processed": processed_data["processed"],

        # 임베딩
        "embedding": embedding,

        # 메타데이터
        "embedded_at": datetime.utcnow(),
        "embedding_model": MODEL_ID,
        "embedding_dim": EMBEDDING_DIM,
    }

    return doc

def process_and_upload_batch(batch_file, original_data, mongo_collection):
    """배치 파일 처리 및 업로드"""
    print(f"\n처리 중: {batch_file.name}")

    # 처리된 데이터 로드
    processed_data = load_batch_file(batch_file)
    processed_products = processed_data.get("products", [])

    # 원본 데이터 매핑 (ID로)
    original_map = {p["id"]: p for p in original_data.get("products", [])}

    total_tokens = 0
    embedded_count = 0
    failed_count = 0
    mongo_buffer = []

    # 제품 처리
    for i, processed in enumerate(processed_products):
        product_id = processed.get("id")
        original_product = original_map.get(product_id)

        if not original_product:
            print(f"  ⚠️  원본 데이터 없음: {product_id}")
            failed_count += 1
            continue

        # 검색 텍스트 생성
        search_text = create_search_text(original_product, processed["processed"])

        # 임베딩 생성
        embedding, tokens = embed_text(search_text)

        if embedding:
            # MongoDB 문서 준비
            doc = prepare_mongo_document(original_product, processed, embedding)
            mongo_buffer.append(doc)

            total_tokens += tokens
            embedded_count += 1

            # 진행률 표시 (100개마다)
            if (i + 1) % 100 == 0:
                print(f"  진행: {i + 1}/{len(processed_products)} ({i+1}//{len(processed_products)}*100:.1f}%)", end='\r')
        else:
            failed_count += 1

        # MongoDB 버퍼 업로드 (100개마다)
        if len(mongo_buffer) >= MONGO_BATCH_SIZE:
            try:
                mongo_collection.insert_many(mongo_buffer, ordered=False)
                mongo_buffer = []
            except Exception as e:
                print(f"\n  ⚠️  MongoDB 업로드 실패: {e}")

    # 남은 버퍼 업로드
    if mongo_buffer:
        try:
            mongo_collection.insert_many(mongo_buffer, ordered=False)
        except Exception as e:
            print(f"\n  ⚠️  MongoDB 업로드 실패: {e}")

    # 비용 계산
    cost = total_tokens / 1000 * INPUT_PRICE

    print(f"\n  ✅ 완료: {embedded_count}개 임베딩 생성, {failed_count}개 실패")
    print(f"  💰 토큰: {total_tokens:,}, 비용: ${cost:.6f}")

    return {
        "embedded": embedded_count,
        "failed": failed_count,
        "tokens": total_tokens,
        "cost": cost
    }

def main():
    print("=" * 80)
    print("🚀 Bedrock 임베딩 생성 + MongoDB 업로드")
    print(f"   모델: {MODEL_ID} (1536 차원)")
    print("=" * 80)

    # MongoDB 연결
    print(f"\n[1/4] MongoDB 연결 중...")
    print(f"  URL: {MONGODB_URL}")

    try:
        mongo_client = MongoClient(MONGODB_URL)
        db = mongo_client[DB_NAME]
        collection = db[COLLECTION_NAME]

        # 기존 데이터 확인
        existing_count = collection.count_documents({})
        print(f"  ✅ 연결 성공! 기존 문서: {existing_count:,}개")

        # 기존 데이터가 있으면 확인
        if existing_count > 0:
            response = input("\n  ⚠️  기존 데이터가 있습니다. 삭제하고 새로 시작할까요? (y/N): ")
            if response.lower() == 'y':
                print("  🗑️  기존 데이터 삭제 중...")
                collection.delete_many({})
                print(f"  ✅ {existing_count:,}개 삭제 완료")

    except Exception as e:
        print(f"  ❌ MongoDB 연결 실패: {e}")
        return

    # 처리된 배치 파일 찾기
    print(f"\n[2/4] 배치 파일 로드 중...")
    processed_dir = Path(PROCESSED_DIR)
    batch_files = sorted(processed_dir.glob("batch_*_processed.json"))

    if not batch_files:
        print(f"  ❌ {PROCESSED_DIR}에서 파일을 찾을 수 없습니다.")
        return

    print(f"  ✅ {len(batch_files)}개 배치 파일 발견")

    # 원본 배치 파일도 로드 필요
    print(f"\n[3/4] 원본 배치 파일 로드 중...")
    original_files = sorted(Path('.').glob("batch_*.json"))

    if len(original_files) != len(batch_files):
        print(f"  ⚠️  원본 파일({len(original_files)})과 처리 파일({len(batch_files)}) 수가 다릅니다!")

    # 통계
    total_embedded = 0
    total_failed = 0
    total_tokens = 0
    total_cost = 0

    start_time = time.time()

    # 각 배치 처리
    print(f"\n[4/4] 임베딩 생성 및 업로드 중...")
    print(f"  모델: {MODEL_ID}")
    print(f"  차원: {EMBEDDING_DIM}")
    print()

    for i, batch_file in enumerate(batch_files):
        # 배치 번호 추출
        batch_num = int(batch_file.stem.split('_')[1])
        original_file = Path(f"batch_{batch_num:04d}.json")

        if not original_file.exists():
            print(f"⚠️  원본 파일 없음: {original_file}")
            continue

        # 원본 데이터 로드
        original_data = load_batch_file(original_file)

        # 처리
        stats = process_and_upload_batch(batch_file, original_data, collection)

        total_embedded += stats["embedded"]
        total_failed += stats["failed"]
        total_tokens += stats["tokens"]
        total_cost += stats["cost"]

        # 진행률
        print(f"  📊 전체 진행: {i+1}/{len(batch_files)} 배치 ({(i+1)/len(batch_files)*100:.1f}%)")

    elapsed = time.time() - start_time

    # 최종 요약
    print("\n" + "=" * 80)
    print("✅ 완료!")
    print("=" * 80)

    print(f"\n📊 처리 결과:")
    print(f"  배치 파일: {len(batch_files)}개")
    print(f"  성공: {total_embedded:,}개")
    print(f"  실패: {total_failed}개")

    print(f"\n💰 비용:")
    print(f"  총 토큰: {total_tokens:,}")
    print(f"  총 비용: ${total_cost:.4f} (약 {total_cost * 1420:,.0f}원)")

    print(f"\n⏱️  시간:")
    print(f"  소요 시간: {elapsed:.1f}초 ({elapsed/60:.2f}분)")
    print(f"  속도: {total_embedded/elapsed:.1f}개/초")

    print(f"\n📁 MongoDB:")
    print(f"  데이터베이스: {DB_NAME}")
    print(f"  컬렉션: {COLLECTION_NAME}")
    print(f"  문서 수: {collection.count_documents({}):,}개")

    print("\n" + "=" * 80)
    print("💡 다음 단계:")
    print("  1. MongoDB Atlas에서 Vector Search 인덱스 생성")
    print(f"     - 필드: 'embedding'")
    print(f"     - 차원: {EMBEDDING_DIM}")
    print("     - 유사도: cosine")
    print("  2. 검색 API 구현")
    print("=" * 80)

    # MongoDB 연결 종료
    mongo_client.close()

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  중단됨")
    except Exception as e:
        print(f"\n\n❌ 오류: {e}")
        import traceback
        traceback.print_exc()
