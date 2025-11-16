# Claude Code 처리 지침

**중요**: 이 지침을 정확히 따라주세요. 각 배치 폴더당 하나의 Claude Code 세션에서 실행합니다.

---

## 📋 작업 개요

`split_batches/batch_XXXX/` 폴더 내의 모든 청크 파일을 처리하여 제품 데이터를 가공합니다.

---

## ✅ 절대 준수 사항

### 1. 처리 대상
- 폴더: `split_batches/batch_XXXX/` (XXXX는 배치 번호)
- 파일: `chunk_0000.json` ~ `chunk_NNNN.json` (모든 청크)
- 프롬프트: `PROMPT_TEMPLATE_V2.md` **반드시 사용**

### 2. API 설정
- **모델**: Claude 3 Haiku (가장 저렴하고 빠름)
- **리전**: ap-northeast-2 (서울)
- **모델 ID**: `apac.anthropic.claude-3-haiku-20240307-v1:0`

### 3. 출력 요구사항
- **ID 보존**: 입력 제품의 `id`를 **절대 변경하지 말 것**
- **모든 제품 처리**: 누락 없이 전부 처리
- **JSON 형식**: 정확한 JSON 형식 유지
- **저장 위치**: `split_batches/batch_XXXX/processed/chunk_NNNN_processed.json`

### 4. 품질 기준
- **summary**: 100-200자, 구체적인 설명
- **features**: 5개 이상, ["기본형"] 금지
- **tags**: 7개 이상
- **브랜드 표준화**: 영문 대문자 통일

---

## 🔧 처리 절차

### 단계 1: 환경 확인
```python
import os
import json
import boto3
from pathlib import Path

# 현재 배치 폴더 확인
BATCH_FOLDER = "split_batches/batch_0000"  # 각 세션마다 변경
```

### 단계 2: Bedrock 클라이언트 설정
```python
bedrock = boto3.client(
    'bedrock-runtime',
    region_name='ap-northeast-2'
)

MODEL_ID = "apac.anthropic.claude-3-haiku-20240307-v1:0"
```

### 단계 3: 프롬프트 템플릿 로드
```python
# 반드시 PROMPT_TEMPLATE_V2.md 사용
with open('PROMPT_TEMPLATE_V2.md', 'r', encoding='utf-8') as f:
    PROMPT_TEMPLATE = f.read()
```

### 단계 4: 청크 처리 함수
```python
def process_chunk(chunk_file):
    """단일 청크 처리"""
    # 1. 청크 로드
    with open(chunk_file, 'r', encoding='utf-8') as f:
        chunk_data = json.load(f)

    # 2. 프롬프트 생성
    full_prompt = f"""{PROMPT_TEMPLATE}

---

입력 데이터:

```json
{json.dumps(chunk_data, ensure_ascii=False, indent=2)}
```

위 {chunk_data['count']}개 상품을 가공해주세요. 반드시 JSON 형식으로 출력해주세요."""

    # 3. API 호출
    response = bedrock.converse(
        modelId=MODEL_ID,
        messages=[
            {
                "role": "user",
                "content": [{"text": full_prompt}]
            }
        ],
        inferenceConfig={
            "maxTokens": 8192,
            "temperature": 0.3,
            "topP": 0.9,
        }
    )

    # 4. 응답 추출
    output = response.get('output', {})
    message = output.get('message', {})
    content = message.get('content', [])

    if content and len(content) > 0:
        generated_text = content[0].get('text', '')
        usage = response.get('usage', {})

        return {
            'text': generated_text,
            'input_tokens': usage.get('inputTokens', 0),
            'output_tokens': usage.get('outputTokens', 0),
        }

    return None
```

### 단계 5: JSON 추출
```python
def extract_json(text):
    """응답에서 JSON 추출"""
    if '```json' in text:
        start = text.find('```json') + 7
        end = text.find('```', start)
        json_text = text[start:end].strip()
    elif '```' in text:
        start = text.find('```') + 3
        end = text.find('```', start)
        json_text = text[start:end].strip()
    else:
        start = text.find('{')
        end = text.rfind('}') + 1
        json_text = text[start:end]

    return json.loads(json_text)
```

### 단계 6: 전체 폴더 처리
```python
def process_all_chunks(batch_folder):
    """폴더 내 모든 청크 처리"""
    batch_path = Path(batch_folder)
    output_path = batch_path / "processed"
    output_path.mkdir(exist_ok=True)

    # 모든 청크 파일 찾기
    chunk_files = sorted(batch_path.glob("chunk_*.json"))

    total_cost = 0
    total_input_tokens = 0
    total_output_tokens = 0

    for i, chunk_file in enumerate(chunk_files):
        print(f"[{i+1}/{len(chunk_files)}] 처리 중: {chunk_file.name}")

        # 처리
        result = process_chunk(chunk_file)

        if result:
            # JSON 파싱
            parsed = extract_json(result['text'])

            # 저장
            output_file = output_path / f"{chunk_file.stem}_processed.json"
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(parsed, f, ensure_ascii=False, indent=2)

            # 통계
            total_input_tokens += result['input_tokens']
            total_output_tokens += result['output_tokens']

            # Haiku 가격: 입력 $0.25/M, 출력 $1.25/M
            cost = (result['input_tokens'] / 1_000_000 * 0.25 +
                   result['output_tokens'] / 1_000_000 * 1.25)
            total_cost += cost

            print(f"  ✅ 완료 | 비용: ${cost:.6f}")

    print(f"\n총 비용: ${total_cost:.4f}")
    print(f"총 입력 토큰: {total_input_tokens:,}")
    print(f"총 출력 토큰: {total_output_tokens:,}")
```

### 단계 7: 실행
```python
# 배치 폴더 설정 (세션마다 변경)
BATCH_FOLDER = "split_batches/batch_0000"

# 실행
process_all_chunks(BATCH_FOLDER)
```

---

## 📊 예상 비용 (Claude 3 Haiku)

### 청크당 (50개 제품):
- 입력 토큰: ~3,800
- 출력 토큰: ~1,500
- **비용**: ~$0.002

### 폴더당 (200개 청크):
- **총 비용**: ~$0.40 (약 570원)

### 전체 57개 폴더:
- **총 비용**: ~$22.80 (약 3.2만원)

---

## ⚠️ 에러 처리

### 에러 발생 시:
1. 에러 메시지 확인
2. 해당 청크 재시도
3. 3번 실패하면 스킵하고 계속
4. 실패한 청크 목록 기록

```python
# 에러 처리 예시
failed_chunks = []

try:
    result = process_chunk(chunk_file)
except Exception as e:
    print(f"  ❌ 실패: {e}")
    failed_chunks.append(chunk_file.name)
    continue

# 마지막에 실패 목록 출력
if failed_chunks:
    print(f"\n실패한 청크: {failed_chunks}")
```

---

## 📝 체크리스트

처리 전 확인:
- [ ] AWS 자격증명 설정됨
- [ ] `PROMPT_TEMPLATE_V2.md` 파일 존재
- [ ] `split_batches/batch_XXXX/` 폴더 존재
- [ ] 청크 파일들 존재 확인

처리 후 확인:
- [ ] `processed/` 폴더에 모든 결과 파일 생성됨
- [ ] 원본 청크 수 = 처리된 파일 수
- [ ] 총 비용 기록됨
- [ ] 실패한 청크 없음 (또는 기록됨)

---

## 💡 최적화 팁

1. **병렬 처리**: 5-10개 청크를 동시에 처리하면 속도 향상
2. **재시도 로직**: 실패한 청크 자동 재시도
3. **진행 상황 저장**: 중단 시 이어서 처리 가능

---

## 🎯 최종 확인 사항

**반드시 지켜야 할 것**:
1. ✅ 모든 제품의 `id` 보존
2. ✅ PROMPT_TEMPLATE_V2.md 사용
3. ✅ 100-200자 summary 생성
4. ✅ 구체적인 features (["기본형"] 금지)
5. ✅ 모든 결과를 `processed/` 폴더에 저장

이 지침을 정확히 따르면 각 배치 폴더를 성공적으로 처리할 수 있습니다!
