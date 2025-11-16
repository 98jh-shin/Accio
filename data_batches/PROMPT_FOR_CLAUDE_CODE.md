# Claude Code용 프롬프트 (복사해서 사용)

---

## 🎯 프롬프트 (각 배치 폴더마다 새 세션에서 실행)

```
다음 작업을 정확히 수행해주세요:

## 작업 목표
`split_batches/batch_0000/` 폴더 내의 모든 청크 파일을 처리하여 제품 데이터를 가공합니다.

## 필수 조건
1. **프롬프트 템플릿**: `PROMPT_TEMPLATE_V2.md` 파일을 반드시 사용
2. **모델**: Claude 3 Haiku (apac.anthropic.claude-3-haiku-20240307-v1:0)
3. **리전**: ap-northeast-2
4. **출력 위치**: `split_batches/batch_0000/processed/`

## 처리 절차
1. `split_batches/batch_0000/` 폴더에서 모든 `chunk_*.json` 파일 찾기
2. 각 청크 파일에 대해:
   - `PROMPT_TEMPLATE_V2.md`의 지침에 따라 프롬프트 생성
   - Claude 3 Haiku API 호출 (Bedrock)
   - 응답에서 JSON 추출
   - `processed/chunk_XXXX_processed.json`으로 저장
3. 진행 상황 표시 (처리된 청크 수 / 전체)
4. 총 비용 및 시간 계산

## 절대 준수 사항
- ✅ 모든 제품의 `id`를 원본 그대로 보존
- ✅ 모든 청크를 빠짐없이 처리
- ✅ summary는 100-200자로 구체적으로 작성
- ✅ features는 ["기본형"] 금지, 구체적인 특징만
- ✅ 에러 발생 시 재시도 (최대 3번)
- ✅ 실패한 청크는 기록하고 계속 진행

## API 설정
```python
bedrock = boto3.client(
    'bedrock-runtime',
    region_name='ap-northeast-2'
)

MODEL_ID = "apac.anthropic.claude-3-haiku-20240307-v1:0"

# Haiku 가격
INPUT_PRICE = 0.25  # per 1M tokens
OUTPUT_PRICE = 1.25  # per 1M tokens
```

## 출력 형식
각 처리된 청크는 다음 형식으로 저장:
```json
{
  "products": [
    {
      "id": "원본 ID (절대 변경 금지)",
      "processed": {
        "brand": "APPLE",
        "sellerType": "general",
        "categoryPath": ["디지털/가전", "휴대폰", "스마트폰", "아이폰"],
        "summary": "A17 Pro 칩을 탑재한 프리미엄 스마트폰으로...",
        "searchKeywords": {
          "tags": ["아이폰15프로", "애플", "스마트폰", ...],
          "targetAudience": ["20대", "30대", ...],
          "useCase": ["일상", "업무", ...],
          "seasonality": ["사계절"],
          "features": ["A17Pro칩", "티타늄소재", ...]
        }
      }
    }
  ]
}
```

## 완료 후 보고
처리 완료 후 다음 정보를 제공해주세요:
- 총 처리된 청크 수
- 총 제품 수
- 총 비용 (USD 및 원화)
- 총 소요 시간
- 실패한 청크 목록 (있다면)

스크립트를 작성하고 실행해주세요. 진행 상황을 실시간으로 보여주세요.
```

---

## 📝 사용 방법

### 각 배치 폴더마다:

1. **새 Claude Code 세션 시작**

2. **프롬프트 수정**:
   ```
   batch_0000 → batch_0001 (다음 배치로)
   ```

3. **프롬프트 붙여넣기 후 실행**

4. **완료 후 다음 배치로 이동**

---

## 🔢 배치 목록 (총 57개)

처리해야 할 배치들:
```
batch_0000 (200개 청크) ← 여기서 시작
batch_0001 (200개 청크)
batch_0002 (200개 청크)
...
batch_0055 (200개 청크)
batch_0056 (56개 청크)
```

---

## 💰 예상 비용

**Claude 3 Haiku 기준**:
- 청크당: ~$0.002
- 폴더당 (200개): ~$0.40
- **전체 57개 폴더: ~$22.80 (약 3.2만원)**

---

## ⚡ 빠른 시작 템플릿

```python
# 1. 환경 설정
import os
import json
import boto3
import time
from pathlib import Path

# 2. 배치 폴더 설정
BATCH_FOLDER = "split_batches/batch_0000"  # ← 여기만 변경

# 3. 실행
# (나머지 코드는 Claude Code가 INSTRUCTIONS_FOR_CLAUDE.md를 참고하여 작성)
```

---

## ✅ 체크리스트

각 배치 시작 전:
- [ ] AWS 자격증명 확인
- [ ] PROMPT_TEMPLATE_V2.md 확인
- [ ] 배치 폴더 번호 확인

각 배치 완료 후:
- [ ] processed/ 폴더에 모든 파일 생성 확인
- [ ] 비용 기록
- [ ] 다음 배치 준비
