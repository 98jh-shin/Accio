import os
import time
from pymongo import MongoClient
from elasticsearch import Elasticsearch, helpers

INDEX_NAME = os.getenv("ELASTICSEARCH_INDEX", "products")
mongo_client = MongoClient(os.getenv("MONGODB_URL"))
collection = mongo_client[os.getenv("MONGODB_DB_NAME", "ecommerce_ai")]["products_v3"]
es = Elasticsearch(os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200"))


def wait_for_elasticsearch(max_retries=30, delay=2):
    """Elasticsearch가 준비될 때까지 대기"""
    print(f"Elasticsearch 연결 시도 시작: {os.getenv('ELASTICSEARCH_URL', 'http://elasticsearch:9200')}", flush=True)
    for i in range(max_retries):
        try:
            print(f"ping 시도 {i+1}/{max_retries}", flush=True)
            if es.ping():
                print("Elasticsearch 연결 성공", flush=True)
                return True
            else:
                print(f"ping 실패 (False 반환)", flush=True)
        except Exception as e:
            print(f"Elasticsearch 연결 대기 중... ({i+1}/{max_retries}): {str(e)}", flush=True)
        time.sleep(delay)
    raise Exception("Elasticsearch 연결 실패")


def to_es_doc(doc):
    # processed.summary를 우선 사용, 없으면 description 사용
    processed = doc.get("processed", {})
    summary = processed.get("summary", "") or doc.get("description", "")

    es_doc = {
        "mongoId": str(doc.get("_id")),
        "title": doc.get("title", ""),
        "summary": summary,
        "detail_img_exp": doc.get("detail_img_exp", ""),
        "image": doc.get("image", ""),
        "brand": doc.get("brand", ""),
        "category1": doc.get("category1", "misc"),
        "category2": doc.get("category2"),
        "category3": doc.get("category3"),
        "category4": doc.get("category4"),
        "tags": doc.get("tags", []),
        "search_keyword": doc.get("search_keyword", ""),
        "rank": int(doc.get("rank") or 999),
        "price": int(doc.get("price") or doc.get("lprice") or doc.get("numericPrice") or 0),
        "numericPrice": int(doc.get("numericPrice") or doc.get("lprice") or 0),
        "reviewCount": int(doc.get("reviewCount") or 0),
        "rating": float(doc.get("rating") or 0),
        "stock": int(doc.get("stock") or 0),
        "updated_at": doc.get("updated_at"),
        "created_at": doc.get("created_at"),
    }

    # 임베딩 필드 추가 (있는 경우만)
    if "embedding" in doc and doc["embedding"]:
        es_doc["embedding"] = doc["embedding"]

    return es_doc

def bulk_index():
    print("📊 MongoDB → Elasticsearch 동기화 시작", flush=True)

    total_docs = collection.count_documents({})
    print(f"총 {total_docs:,}개 문서 동기화 예정", flush=True)

    # 임베딩 있는 문서 수 확인
    with_embedding = collection.count_documents({"embedding": {"$exists": True}})
    print(f"임베딩 포함 문서: {with_embedding:,}개 ({with_embedding/total_docs*100:.1f}%)", flush=True)

    actions = ({
        "_index": INDEX_NAME,
        "_id": str(doc["_id"]),
        "_source": to_es_doc(doc),
    } for doc in collection.find())

    success, failed = helpers.bulk(es, actions, stats_only=True)
    print(f"✅ 초기 색인 완료: {success:,}개 성공, {failed:,}개 실패", flush=True)

def watch_changes():
    with collection.watch(full_document="updateLookup") as stream:
        for change in stream:
            doc_id = str(change["documentKey"]["_id"])
            op = change["operationType"]
            if op in {"insert", "update", "replace"}:
                doc = change["fullDocument"]
                es.index(index=INDEX_NAME, id=doc_id, document=to_es_doc(doc))
            elif op == "delete":
                es.delete(index=INDEX_NAME, id=doc_id, ignore=[404])

def run():
    wait_for_elasticsearch()
    bulk_index()
    watch_changes()

if __name__ == "__main__":
    run()
