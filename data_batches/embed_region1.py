#!/usr/bin/env python3
"""
다중 리전 처리 - Region 1 (ap-northeast-2)
배치 0-18 처리
"""
import os
import sys
import json
import boto3
import time
from pathlib import Path
from pymongo import MongoClient
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

sys.stdout = os.fdopen(sys.stdout.fileno(), 'w', buffering=1)

# ===== 설정 =====
PROCESSED_DIR = "processed_batches"
MODEL_ID = "amazon.titan-embed-text-v2:0"
EMBEDDING_DIM = 1024
REGION = "ap-northeast-2"
BATCH_START = 0
BATCH_END = 56  # 0-18 (19개)

# MongoDB 설정
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://54.116.26.141:27017/?directConnection=true")
DB_NAME = "ecommerce_ai"
COLLECTION_NAME = "products_v3"

# 병렬 처리 설정
MAX_WORKERS = 5
MONGO_BATCH_SIZE = 1000

# 비용 계산
INPUT_PRICE = 0.00002

# Thread-safe 카운터
class Counter:
    def __init__(self):
        self.lock = threading.Lock()
        self.embedded = 0
        self.failed = 0
        self.tokens = 0
        self.cost = 0.0

    def add(self, embedded=0, failed=0, tokens=0, cost=0.0):
        with self.lock:
            self.embedded += embedded
            self.failed += failed
            self.tokens += tokens
            self.cost += cost

    def get(self):
        with self.lock:
            return {
                'embedded': self.embedded,
                'failed': self.failed,
                'tokens': self.tokens,
                'cost': self.cost
            }

thread_local = threading.local()

def get_bedrock_client():
    if not hasattr(thread_local, 'bedrock'):
        thread_local.bedrock = boto3.client(
            'bedrock-runtime',
            region_name=REGION,
        )
    return thread_local.bedrock

def create_search_text(product, processed):
    parts = []
    if product.get("title"):
        parts.append(product["title"])
    if processed.get("brand"):
        parts.append(f"브랜드: {processed['brand']}")
    if processed.get("categoryPath"):
        category = " > ".join(processed["categoryPath"])
        parts.append(f"카테고리: {category}")
    if processed.get("summary"):
        parts.append(processed["summary"])
    keywords = processed.get("searchKeywords", {})
    if keywords.get("tags"):
        parts.append("태그: " + ", ".join(keywords["tags"][:10]))
    if keywords.get("features"):
        parts.append("특징: " + ", ".join(keywords["features"][:5]))
    return " | ".join(parts)

def embed_text(text):
    bedrock = get_bedrock_client()
    try:
        response = bedrock.invoke_model(
            modelId=MODEL_ID,
            body=json.dumps({
                "inputText": text,
                "dimensions": EMBEDDING_DIM,
                "normalize": True
            })
        )
        result = json.loads(response['body'].read())
        embedding = result.get('embedding')
        input_tokens = result.get('inputTextTokenCount', 0)
        return embedding, input_tokens
    except Exception as e:
        return None, 0

def prepare_mongo_document(product_original, processed_data, embedding):
    doc = {
        "_id": processed_data["id"],
        "title": product_original.get("title"),
        "brand": product_original.get("brand"),
        "category1": product_original.get("category1"),
        "category2": product_original.get("category2"),
        "category3": product_original.get("category3"),
        "category4": product_original.get("category4"),
        "lprice": product_original.get("lprice"),
        "mallName": product_original.get("mallName"),
        "rank": product_original.get("rank"),
        "image": product_original.get("image"),
        "link": product_original.get("link"),
        "processed": processed_data["processed"],
        "embedding": embedding,
        "embedded_at": datetime.utcnow(),
        "embedding_model": MODEL_ID,
        "embedding_dim": EMBEDDING_DIM,
        "region": REGION,
    }
    return doc

def process_single_product(original_product, processed_data):
    try:
        search_text = create_search_text(original_product, processed_data["processed"])
        embedding, tokens = embed_text(search_text)
        if embedding:
            doc = prepare_mongo_document(original_product, processed_data, embedding)
            cost = tokens / 1000 * INPUT_PRICE
            return {
                'success': True,
                'doc': doc,
                'tokens': tokens,
                'cost': cost
            }
        else:
            return {'success': False, 'error': 'Embedding failed'}
    except Exception as e:
        return {'success': False, 'error': str(e)}

def process_batch_parallel(batch_file, original_data, mongo_collection, counter, total_products, existing_ids):
    batch_name = batch_file.name
    with open(batch_file, 'r', encoding='utf-8') as f:
        processed_data = json.load(f)
    processed_products = processed_data.get("products", [])
    original_map = {p["id"]: p for p in original_data.get("products", [])}

    tasks = []
    skipped = 0
    for processed in processed_products:
        product_id = processed.get("id")

        # 이미 처리된 제품은 임베딩 생성 스킵
        if product_id in existing_ids:
            skipped += 1
            continue

        original_product = original_map.get(product_id)
        if original_product:
            tasks.append((original_product, processed))

    # 스킵 로그
    if skipped > 0:
        print(f"\n  ⏭️  [{REGION}] {batch_name}: 이미 처리된 제품 {skipped:,}개 스킵")

    mongo_buffer = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(process_single_product, orig, proc): (orig, proc)
            for orig, proc in tasks
        }

        for future in as_completed(futures):
            result = future.result()
            if result['success']:
                mongo_buffer.append(result['doc'])
                counter.add(embedded=1, tokens=result['tokens'], cost=result['cost'])

                if len(mongo_buffer) >= MONGO_BATCH_SIZE:
                    try:
                        mongo_collection.insert_many(mongo_buffer, ordered=False)
                    except Exception as e:
                        if "duplicate key" not in str(e).lower():
                            print(f"\n  ⚠️  MongoDB 업로드 실패: {e}")
                    mongo_buffer = []

                stats = counter.get()
                progress = stats['embedded'] / total_products * 100
                print(f"\r  [{REGION}] 진행: {stats['embedded']:,}/{total_products:,} ({progress:.1f}%) | "
                      f"토큰: {stats['tokens']:,} | 비용: ${stats['cost']:.4f}", end='')
            else:
                counter.add(failed=1)

    if mongo_buffer:
        try:
            mongo_collection.insert_many(mongo_buffer, ordered=False)
        except Exception as e:
            if "duplicate key" not in str(e).lower():
                print(f"\n  ⚠️  MongoDB 업로드 실패: {e}")

def main():
    print("=" * 80)
    print(f"🚀 다중 리전 임베딩 - Region 1 ({REGION})")
    print(f"   배치: {BATCH_START}-{BATCH_END} (총 {BATCH_END-BATCH_START+1}개)")
    print(f"   모델: {MODEL_ID} (1024 차원)")
    print(f"   Workers: {MAX_WORKERS}개")
    print("=" * 80)

    print(f"\n[1/3] MongoDB 연결 중...")
    try:
        mongo_client = MongoClient(MONGODB_URL)
        db = mongo_client[DB_NAME]
        collection = db[COLLECTION_NAME]
        existing_count = collection.count_documents({})
        print(f"  ✅ 연결 성공! 기존 문서: {existing_count:,}개")

        # 기존 ID 로드
        print(f"  🔍 이미 처리된 제품 ID 로드 중...")
        existing_ids = set()
        cursor = collection.find({}, {"_id": 1})
        for doc in cursor:
            existing_ids.add(doc["_id"])
        print(f"  ✅ 로드 완료: {len(existing_ids):,}개 스킵 예정")
    except Exception as e:
        print(f"  ❌ MongoDB 연결 실패: {e}")
        return

    print(f"\n[2/3] 배치 파일 로드 중...")
    processed_dir = Path(PROCESSED_DIR)
    all_batch_files = sorted(processed_dir.glob("batch_*_processed.json"))
    batch_files = [f for f in all_batch_files
                   if BATCH_START <= int(f.stem.split('_')[1]) <= BATCH_END]
    print(f"  ✅ {len(batch_files)}개 배치 파일 발견 (batch_{BATCH_START:04d} ~ batch_{BATCH_END:04d})")

    # 총 제품 수 계산 (스킵할 제품 제외)
    total_products = 0
    for batch_file in batch_files:
        with open(batch_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
            batch_product_ids = [p["id"] for p in data.get("products", [])]
            new_products = sum(1 for pid in batch_product_ids if pid not in existing_ids)
            total_products += new_products
    print(f"  📊 처리할 제품 수: {total_products:,}개 (이미 처리된 제품 제외)")

    counter = Counter()
    start_time = time.time()

    print(f"\n[3/3] 임베딩 생성 중... (Region: {REGION})")
    print()

    for batch_file in batch_files:
        batch_num = int(batch_file.stem.split('_')[1])
        original_file = Path(f"batch_{batch_num:04d}.json")
        if not original_file.exists():
            print(f"⚠️  원본 파일 없음: {original_file}")
            continue

        with open(original_file, 'r', encoding='utf-8') as f:
            original_data = json.load(f)

        process_batch_parallel(batch_file, original_data, collection, counter, total_products, existing_ids)

    elapsed = time.time() - start_time
    stats = counter.get()

    print("\n\n" + "=" * 80)
    print("✅ Region 1 완료!")
    print("=" * 80)
    print(f"\n📊 처리 결과:")
    print(f"  배치: {BATCH_START}-{BATCH_END} ({len(batch_files)}개)")
    print(f"  성공: {stats['embedded']:,}개")
    print(f"  실패: {stats['failed']:,}개")
    print(f"\n💰 비용:")
    print(f"  총 토큰: {stats['tokens']:,}")
    print(f"  총 비용: ${stats['cost']:.4f}")
    print(f"\n⏱️  시간:")
    print(f"  소요 시간: {elapsed:.1f}초 ({elapsed/60:.2f}분)")
    print(f"  속도: {stats['embedded']/elapsed:.1f}개/초")
    print("=" * 80)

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