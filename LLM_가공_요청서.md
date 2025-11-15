# 📋 MongoDB products 데이터 LLM 가공 요청서

## 🎯 목표
MongoDB의 `products` 테이블 데이터(493,478개)를 LLM으로 가공하여 새로운 `products_v3` 테이블에 저장하고, 이후 임베딩 생성까지 진행합니다.

---

## 📦 1. 원본 데이터 (products 테이블)

```json
{
  "_id": ObjectId("6911ecfa7b999c71f32a3b6d"),
  "title": "아라크네 콤비블라인드 롤스크린 암막 커튼 거실창문 베란다 사무실 버티컬",
  "brand": "아라크네",
  "category1": "가구/인테리어",
  "category2": "커튼/블라인드",
  "category3": "콤비블라인드",
  "category4": null,
  "lprice": 10,
  "hprice": null,
  "mallName": "G마켓",
  "rank": 218,
  "search_keyword": "블라인드",
  "image": "https://shopping-phinf.pstatic.net/main_3367792/33677925301.14.jpg",
  "link": "https://link.gmarket.co.kr/gate/pcs?item-no=171569553&sub-id=1003&service-code=10000003&lcd=100000039",
  "productId": ""
}
```

---

## ✅ 2. 최종 가공 데이터 (products_v3 테이블)

### 🎯 이것이 사용자가 원하는 최종 형태입니다!

```json
{
  "_id": ObjectId("6911ecfa7b999c71f32a3b6d"),

  "name": "아라크네 콤비블라인드 롤스크린 암막 커튼 거실창문 베란다 사무실 버티컬",

  "price": {
    "current": 10,
    "currency": "KRW"
  },

  "seller": {
    "name": "G마켓",
    "type": "general"
  },

  "brand": "아라크네",

  "images": {
    "thumbnail": "https://shopping-phinf.pstatic.net/main_3367792/33677925301.14.jpg",
    "detail": []
  },

  "options": [],

  "category": {
    "path": [
      "가구/인테리어",
      "커튼/블라인드",
      "콤비블라인드",
      "콤비블라인드"
    ],
    "original": {
      "category1": "가구/인테리어",
      "category2": "커튼/블라인드",
      "category3": "콤비블라인드",
      "category4": null
    }
  },

  "description": {
    "summary": "암막 및 채광 조절이 가능한 다용도 콤비블라인드",
    "detail": ""
  },

  "searchKeywords": {
    "tags": [
      "아라크네",
      "블라인드",
      "콤비블라인드",
      "암막",
      "롤스크린",
      "거실",
      "사무실"
    ],
    "targetAudience": [
      "전연령",
      "가정",
      "사무실"
    ],
    "useCase": [
      "거실",
      "베란다",
      "사무실",
      "인테리어"
    ],
    "seasonality": [
      "사계절"
    ],
    "features": [
      "암막기능",
      "채광조절",
      "다용도",
      "설치간편"
    ]
  },

  "stock": {
    "available": true
  },

  "reviews": {
    "rating": 3.9,
    "count": 77,
    "isGenerated": true
  },

  "source": {
    "provider": "naver",
    "productId": "",
    "rank": 218,
    "searchKeyword": "블라인드",
    "originalTitle": "아라크네 콤비블라인드 롤스크린 암막 커튼 거실창문 베란다 사무실 버티컬",
    "link": "https://link.gmarket.co.kr/gate/pcs?item-no=171569553&sub-id=1003&service-code=10000003&lcd=100000039"
  },

  "status": {
    "processed": true,
    "published": true
  },

  "createdAt": ISODate("2025-11-15T08:30:00.000Z"),
  "updatedAt": ISODate("2025-11-15T08:30:00.000Z"),

  "embedding_text": "상품명: 아라크네 콤비블라인드 롤스크린 암막 커튼 거실창문 베란다 사무실 버티컬 | 브랜드: 아라크네 | 카테고리: 가구/인테리어 > 커튼/블라인드 > 콤비블라인드 | 설명: 암막 및 채광 조절이 가능한 다용도 콤비블라인드 | 키워드: 아라크네, 블라인드, 콤비블라인드, 암막, 롤스크린, 거실, 사무실 | 특징: 암막기능, 채광조절, 다용도, 설치간편 | 대상: 전연령, 가정, 사무실 | 용도: 거실, 베란다, 사무실, 인테리어 | 계절: 사계절 | 판매자: G마켓",

  "embedding_vector": [
    -0.06971526890993118,
    -0.0027193899732083082,
    0.0022558574564754963,
    -0.022991206496953964,
    0.03535206988453865,
    0.013720558024942875,
    "... (1536개의 float 값)"
  ],

  "embedding_dimension": 1536,
  "embedding_model": "amazon.titan-embed-text-v2:0",
  "embedding_status": "completed",
  "embedding_created_at": ISODate("2025-11-15T08:35:00.000Z"),
  "embedding_session": "20251115_083500"
}
```

---

## 🎯 3. LLM 가공 핵심 포인트

### ✅ 반드시 지켜야 할 사항:

1. **description.summary** (20-60자)
   - ❌ 나쁜 예: "아라크네 콤비블라인드" (상품명 단순 복사)
   - ✅ 좋은 예: "암막 및 채광 조절이 가능한 다용도 콤비블라인드"

2. **searchKeywords.features** (3-5개)
   - ❌ 절대 금지: `["기본형"]`
   - ✅ 좋은 예: `["암막기능", "채광조절", "다용도", "설치간편"]`

3. **searchKeywords.tags** (5-8개)
   - 브랜드, 카테고리, 상품 특징, 용도 키워드 포함
   - 실제 검색에 사용될 키워드

4. **searchKeywords.targetAudience** (2-3개)
   - 예: `["전연령", "가정", "사무실"]`, `["20대", "30대", "남성"]`

5. **searchKeywords.useCase** (2-4개)
   - 예: `["거실", "베란다", "사무실", "인테리어"]`

6. **searchKeywords.seasonality** (1-2개)
   - 예: `["사계절"]`, `["여름"]`, `["겨울"]`

7. **brand 표준화**
   - 대소문자 통일, 오타 수정
   - 예: "nike" → "NIKE", "나이키" → "NIKE"

8. **category.path** (정확히 4단계)
   - category4가 없으면 category3을 복제

9. **reviews** (rank 기반 자동 생성)
   ```
   rank 1-10:   rating 4.6-5.0, count 800-2500
   rank 11-30:  rating 4.3-4.7, count 400-800
   rank 31-100: rating 4.0-4.5, count 150-400
   rank 101-300: rating 3.8-4.3, count 50-150
   rank 301+:   rating 3.5-4.0, count 10-50
   ```

---

## 📊 4. 작업 계획

### 옵션 A: DB 서버 이전 후 작업 (권장)
```
1. 새 DB 서버로 이전 완료
2. 새 DB에 products_v3 테이블 생성
3. LLM 가공 작업 진행 (493,478개)
4. 임베딩 생성 (1536차원)
5. Elasticsearch 동기화
```

### 옵션 B: 현재 DB에서 작업
```
1. products_v3 테이블 새로 생성 (products_v2는 그대로 유지)
2. LLM 가공 작업 진행
3. 임베딩 생성
4. Elasticsearch 동기화
```

**💡 권장: 옵션 A - DB 이전 후 깨끗한 환경에서 작업**

---

## 🔧 5. 필요한 스크립트

### 5-1. export_for_llm.py
- products → batch JSON 파일 생성 (1000개씩)
- 493개 batch 파일 생성

### 5-2. LLM 프롬프트
- 위 가공 예시를 참고하여 batch 파일을 LLM에 입력
- Claude API 또는 웹 Claude 사용

### 5-3. import_processed.py
- LLM 가공 결과 → products_v3에 저장

### 5-4. create_embeddings.py
- products_v3의 데이터 → embedding_text 생성
- Bedrock Titan V2 → 1536차원 벡터 생성
- products_v3 업데이트

### 5-5. sync_to_elasticsearch.py
- products_v3 → Elasticsearch products_v3_vector 인덱스

---

## ❓ 6. 질문사항

1. **새 테이블 생성**: products_v3 생성 vs products_v2 초기화?
   → **답변: products_v3 새로 생성 권장**

2. **DB 서버 이전**: 이전 후 작업 vs 현재 서버에서 작업?
   → **답변: 이전 후 작업 권장**

3. **배치 크기**: 1000개 vs 다른 크기?
   → **답변: 1000개 적정**

4. **LLM 선택**: Claude API vs 웹 Claude vs ChatGPT?
   → **답변: 사용자 선택**

---

## 📝 7. 다음 단계

1. ✅ DB 서버 이전 완료 대기
2. ✅ products_v3 테이블 생성
3. ✅ export 스크립트 실행
4. ✅ LLM 가공 (493,478개 → 493개 batch)
5. ✅ import 스크립트 실행
6. ✅ 임베딩 생성 (1536차원)
7. ✅ Elasticsearch 동기화
8. ✅ 검증 및 테스트
