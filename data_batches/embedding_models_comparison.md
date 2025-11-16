# Bedrock 임베딩 모델 비교

## 1. Amazon Titan Embed Text v2 (추천)
- **모델 ID**: `amazon.titan-embed-text-v2:0`
- **차원**: 256 / 512 / 1,024 (선택 가능)
- **가격**: $0.00002 / 1K tokens (매우 저렴!)
- **최대 토큰**: 8,192
- **특징**:
  - 최신 모델, 성능 우수
  - 한국어 지원
  - 다양한 차원 선택 가능
  - **가장 추천!**

## 2. Amazon Titan Embed Text v1
- **모델 ID**: `amazon.titan-embed-text-v1`
- **차원**: 1,536 (고정)
- **가격**: $0.0001 / 1K tokens
- **최대 토큰**: 8,192
- **특징**:
  - 안정적인 구버전
  - v2보다 5배 비쌈

## 3. Cohere Embed Multilingual v3
- **모델 ID**: `cohere.embed-multilingual-v3`
- **차원**: 1,024
- **가격**: $0.0001 / 1K tokens
- **최대 토큰**: 512
- **특징**:
  - 다국어 특화
  - 토큰 제한이 작음

---

## 💰 비용 예상 (562,796개 제품)

### 제품당 평균 토큰: ~200 tokens
- 제목: ~50 tokens
- 카테고리 + 요약 + 키워드: ~150 tokens

### Titan v2 (1024 차원) - 추천
```
총 토큰: 562,796 × 200 = 112,559,200 tokens
비용: 112,559,200 / 1,000 × $0.00002 = $2.25 (약 3,200원)
```

### Titan v1 (1536 차원)
```
비용: 112,559,200 / 1,000 × $0.0001 = $11.26 (약 16,000원)
```

---

## 🎯 추천: Titan Embed v2 (1024 차원)

**이유**:
1. **가격**: 가장 저렴 ($2.25)
2. **성능**: 최신 모델로 우수한 품질
3. **차원**: 1024로 충분 (검색 용도)
4. **한국어**: 잘 지원됨

---

## 📊 MongoDB Atlas Vector Search 설정

### 인덱스 생성 예시:
```json
{
  "fields": [
    {
      "type": "vector",
      "path": "embedding",
      "numDimensions": 1024,
      "similarity": "cosine"
    },
    {
      "type": "filter",
      "path": "processed.brand"
    },
    {
      "type": "filter",
      "path": "processed.categoryPath"
    }
  ]
}
```

---

## 🚀 다음 단계

1. Titan v2로 임베딩 생성
2. MongoDB에 업로드 (벡터 + 원본 데이터)
3. Vector Search 인덱스 생성
4. 검색 API 구현
