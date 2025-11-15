# 📋 MongoDB products 데이터 LLM 가공 완전 가이드

## 📝 목차
1. [요약 답변](#요약-답변)
2. [최종 데이터 구조](#최종-데이터-구조)
3. [전체 프로세스](#전체-프로세스)
4. [자원 사용량 및 최적화](#자원-사용량-및-최적화)
5. [진행상황 모니터링](#진행상황-모니터링)
6. [권장 작업 계획](#권장-작업-계획)

---

## 🎯 요약 답변

### Q1. 임베딩 차원은 어떻게 설정하나요?
**A:** 1536차원 권장
- Bedrock Titan V2 기본값
- 나중에 LLAMA로 변경 시에도 호환성 좋음

### Q2. LLAMA로 변경하면 재임베딩 필요한가요?
**A:** ✅ 예, 필요합니다
- 임베딩 모델이 다르면 벡터 공간이 완전히 다름
- 현재는 Titan V2 1536차원으로 진행
- 나중에 LLAMA 추가 시 별도 필드로 저장 가능

### Q3. MongoDB와 Elasticsearch는 어떻게 채우나요?
**A:** 단계별 스크립트 실행
```
1. LLM 가공 → products_v3 테이블 생성
2. 임베딩 생성 → products_v3 업데이트
3. Elasticsearch 동기화 → products_v3_vector 인덱스 생성
```

### Q4. 웹 Claude Code가 Bedrock을 호출할 수 있나요?
**A:** ❌ 아니오
- 웹 Claude: LLM 가공만 (description, searchKeywords 등)
- Bedrock 호출: 로컬 Python 스크립트 필요 (AWS 자격 증명 필요)

### Q5. 어느 컴퓨터의 자원을 많이 사용하나요?
**A:**
- **LLM 가공**: Claude 서버 (로컬 부담 거의 없음)
- **임베딩 생성**: 로컬 메모리 ~500MB-1GB
- **ES 동기화**: 서버 메모리 ~2-4GB (가장 많이 사용!)

### Q6. 속도를 빠르게 하려면?
**A:**
- 임베딩: 병렬 처리 10개 → 1.5시간 (vs 단일: 13.7시간)
- ES 동기화: 배치 크기 2000 → 40분 (vs 500: 80분)
- **중요**: 서버 메모리 1.2GB → Elasticsearch 일시 중지 필수!

---

## ✅ 최종 데이터 구조

### 원본 (products 테이블)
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
  "mallName": "G마켓",
  "rank": 218
}
```

### 최종 (products_v3 테이블)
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

  "category": {
    "path": ["가구/인테리어", "커튼/블라인드", "콤비블라인드", "콤비블라인드"],
    "original": {
      "category1": "가구/인테리어",
      "category2": "커튼/블라인드",
      "category3": "콤비블라인드",
      "category4": null
    }
  },

  "description": {
    "summary": "암막 및 채광 조절이 가능한 다용도 콤비블라인드"
  },

  "searchKeywords": {
    "tags": ["아라크네", "블라인드", "콤비블라인드", "암막", "롤스크린", "거실", "사무실"],
    "targetAudience": ["전연령", "가정", "사무실"],
    "useCase": ["거실", "베란다", "사무실", "인테리어"],
    "seasonality": ["사계절"],
    "features": ["암막기능", "채광조절", "다용도", "설치간편"]
  },

  "reviews": {
    "rating": 3.9,
    "count": 77,
    "isGenerated": true
  },

  "embedding_text": "상품명: 아라크네 콤비블라인드... | 브랜드: 아라크네 | 카테고리: 가구/인테리어 > 커튼/블라인드... | 설명: 암막 및 채광 조절이 가능한... | 키워드: 아라크네, 블라인드... | 특징: 암막기능, 채광조절...",

  "embedding_vector": [-0.069, 0.002, -0.022, ... (1536개)],
  "embedding_dimension": 1536,
  "embedding_model": "amazon.titan-embed-text-v2:0",
  "embedding_status": "completed"
}
```

---

## 🔧 전체 프로세스

### 1단계: Export (로컬 스크립트)
```bash
python -m backend.scripts.export_for_processing \
    --batch-size 1000 \
    --output-dir ./data_batches

# 결과: batch_0000.json ~ batch_0492.json (493개 파일)
# 소요 시간: ~5분
# 메모리 사용: ~100MB
```

### 2단계: LLM 가공 (웹 Claude 또는 Claude API)

#### 방법 A: 웹 Claude (수동)
```
1. https://claude.ai/new 접속
2. batch_0000.json 업로드
3. 프롬프트 입력 (LLM_가공_요청서.md 참조)
4. 결과 다운로드 → processed_0000.json
5. 493개 반복...
```

#### 방법 B: Claude API (자동화 권장)
```python
# 스크립트로 자동화
python -m backend.scripts.process_with_claude_api \
    --input-dir ./data_batches \
    --output-dir ./data_batches/processed

# 소요 시간: API 속도에 따라
# 비용: ~$5-10
```

### 3단계: Import (로컬 스크립트)
```bash
python -m backend.scripts.import_processed_data \
    --input-dir ./data_batches/processed

# 결과: products_v3 테이블에 493,478개 문서 생성 (임베딩 없음)
# 소요 시간: ~30분
# 메모리 사용: ~200MB
```

### 4단계: 임베딩 생성 (로컬 스크립트 + Bedrock)

**⚠️ 중요: 서버 메모리 부족 시 Elasticsearch 중지!**
```bash
# Elasticsearch 중지
docker stop ecommerce-elasticsearch

# 임베딩 생성
python -m backend.scripts.create_embeddings \
    --batch-size 100 \
    --parallel 10 \
    --mongodb-url "mongodb://54.116.25.146:27017"

# 소요 시간: ~1.5시간 (병렬 10개)
# 로컬 메모리: ~500MB-1GB
# 서버 메모리: ~500MB (MongoDB만)
# 비용: ~$2 (Bedrock)
```

### 5단계: Elasticsearch 동기화 (로컬 스크립트)
```bash
# Elasticsearch 재시작
docker start ecommerce-elasticsearch

# 동기화
python -m backend.scripts.sync_to_elasticsearch \
    --batch-size 1000

# 소요 시간: ~40-80분
# 로컬 메모리: ~1GB
# 서버 메모리: ~2-4GB (ES)
```

---

## 📊 자원 사용량 및 최적화

### 서버 메모리 (현재 1.2GB 여유)

| 서비스 | 메모리 사용량 | 비고 |
|--------|--------------|------|
| MongoDB | ~500MB | 쓰기 작업만, 부담 적음 |
| Redis | ~100MB | 캐시 |
| Elasticsearch | ~2-4GB | **벡터 인덱싱 시 많이 사용!** |

**⚠️ 해결책:**
```bash
# 임베딩 작업 전 Elasticsearch 중지
docker stop ecommerce-elasticsearch

# 임베딩 완료 후 재시작
docker start ecommerce-elasticsearch
```

### 속도 최적화

#### 임베딩 생성
```python
# 느림 (단일 스레드)
PARALLEL = 1   # 13.7시간

# 빠름 (병렬 처리)
PARALLEL = 10  # 1.5시간
```

#### Elasticsearch 동기화
```python
# 느림 (메모리 절약)
BATCH_SIZE = 500    # 80분, 메모리 ~500MB

# 빠름 (메모리 사용)
BATCH_SIZE = 2000   # 40분, 메모리 ~2GB
```

---

## 🔍 진행상황 모니터링

### 실시간 모니터링 (tmux 사용)
```bash
# tmux 세션 시작
tmux new -s data_processing

# 창 1: 스크립트 실행
python -m backend.scripts.create_embeddings

# 창 2: MongoDB 모니터링
watch -n 5 'mongosh --eval "db.products_v3.countDocuments({embedding_vector: {\$exists: true}})"'

# 창 3: 시스템 리소스
htop

# 창 분할: Ctrl+B "  (수평) 또는 Ctrl+B %  (수직)
```

### 로그 파일
```bash
# 스크립트가 자동으로 로그 생성
embedding_20251115_083000.log

# 실시간 확인
tail -f embedding_20251115_083000.log
```

---

## 🚀 권장 작업 계획

### 시나리오 A: 기존 서버 사용 (메모리 1.2GB)

```bash
# 1. Export
python -m backend.scripts.export_for_processing

# 2. LLM 가공 (Claude API 권장)
python -m backend.scripts.process_with_claude_api

# 3. Import
python -m backend.scripts.import_processed_data

# 4. Elasticsearch 중지
docker stop ecommerce-elasticsearch

# 5. 임베딩 생성 (병렬 5개로 제한)
python -m backend.scripts.create_embeddings --parallel 5

# 6. Elasticsearch 재시작 및 동기화
docker start ecommerce-elasticsearch
python -m backend.scripts.sync_to_elasticsearch --batch-size 500
```

**예상 시간:** 4-6시간 (LLM 가공 제외)

### 시나리오 B: 새 DB 서버 사용 (권장!)

```bash
# 1. 기존 products 데이터 마이그레이션
mongodump --uri="mongodb://54.116.25.146:27017" --db=ecommerce_ai --collection=products
mongorestore --uri="mongodb://새서버:27017" --db=ecommerce_ai

# 2-5. 위와 동일 (새 서버 URL 사용)

# 6. 완료 후 기존 서버로 이동 (선택사항)
```

**예상 시간:** 3-4시간 (LLM 가공 제외)

---

## 💰 예상 비용

| 항목 | 비용 |
|------|------|
| Bedrock Titan V2 임베딩 | ~$2 |
| Claude API (LLM 가공) | ~$5-10 |
| **총 비용** | **~$7-12** |

---

## 📝 체크리스트

### 시작 전
- [ ] 새 DB 서버 준비 완료 또는 기존 서버 메모리 확인
- [ ] AWS 자격 증명 설정 (Bedrock 접근용)
- [ ] MongoDB, Elasticsearch, Redis 상태 확인
- [ ] Claude API 키 또는 웹 Claude 계정 준비

### Export
- [ ] export 스크립트 실행
- [ ] 493개 batch 파일 생성 확인

### LLM 가공
- [ ] 가공 방법 선택 (웹 Claude 또는 API)
- [ ] 493개 batch 가공 완료
- [ ] processed 파일 확인

### Import
- [ ] products_v3 테이블 생성 확인
- [ ] 493,478개 문서 임포트 확인

### 임베딩
- [ ] Elasticsearch 중지 (메모리 부족 시)
- [ ] 임베딩 생성 스크립트 실행
- [ ] MongoDB에서 임베딩 완료 확인

### Elasticsearch
- [ ] Elasticsearch 재시작
- [ ] 동기화 스크립트 실행
- [ ] products_v3_vector 인덱스 확인

---

## 🆘 문제 해결

### Bedrock API 오류
```
해결: AWS 자격 증명 확인
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=ap-northeast-2
```

### 메모리 부족
```
해결: Elasticsearch 중지 또는 배치 크기 줄이기
docker stop ecommerce-elasticsearch
```

### 진행 속도 느림
```
해결: 병렬 처리 수 늘리기
--parallel 10  (기본 5)
```
