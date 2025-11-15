#!/usr/bin/env python3
"""
Llama 3.1 8B로 10개 제품 테스트
"""
import os
import json
import boto3
from pathlib import Path

# ===== 설정 =====
BATCH_FILE = "batch_0000.json"
TEST_COUNT = 10
# Llama 3.1 8B 모델 ID (여러 형식 시도)
MODEL_IDS_TO_TRY = [
    "meta.llama3-1-8b-instruct-v1:0",
    "us.meta.llama3-1-8b-instruct-v1:0",
    "eu.meta.llama3-1-8b-instruct-v1:0",
    "apac.meta.llama3-1-8b-instruct-v1:0",
    "ap.meta.llama3-1-8b-instruct-v1:0",
    "global.meta.llama3-1-8b-instruct-v1:0",
]
MODEL_ID = MODEL_IDS_TO_TRY[0]  # 기본값

# ===== Bedrock 클라이언트 =====
bedrock = boto3.client(
    'bedrock-runtime',
    region_name=os.getenv('AWS_REGION', 'ap-northeast-2'),  # 서울 리전
)

def load_prompt_template():
    """프롬프트 템플릿 로드"""
    with open('PROMPT_TEMPLATE_V2.md', 'r', encoding='utf-8') as f:
        return f.read()

def load_test_products():
    """테스트용 10개 제품 로드"""
    with open(BATCH_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 첫 10개만
    test_products = data['products'][:TEST_COUNT]

    return {
        "batch_number": 0,
        "count": len(test_products),
        "products": test_products
    }

def create_full_prompt(template, products_data):
    """전체 프롬프트 생성"""
    prompt = f"""{template}

---

입력 데이터:

```json
{json.dumps(products_data, ensure_ascii=False, indent=2)}
```

위 {products_data['count']}개 상품을 가공해주세요. 반드시 JSON 형식으로 출력해주세요."""

    return prompt

def call_bedrock_llama(prompt, model_id):
    """Bedrock Llama 3.1 8B 호출"""

    # Llama 3.1 요청 형식
    request_body = {
        "prompt": prompt,
        "max_gen_len": 8192,  # 충분한 출력 길이
        "temperature": 0.3,    # 낮은 temperature로 일관성 유지
        "top_p": 0.9,
    }

    print("🚀 Bedrock Llama 3.1 8B 호출 중...")
    print(f"모델: {model_id}")
    print(f"입력 길이: {len(prompt)} 문자")

    try:
        response = bedrock.invoke_model(
            modelId=model_id,
            body=json.dumps(request_body),
            contentType='application/json',
            accept='application/json'
        )

        response_body = json.loads(response['body'].read())
        generated_text = response_body.get('generation', '')

        print(f"✅ 응답 받음 (길이: {len(generated_text)} 문자)")

        return generated_text, model_id

    except Exception as e:
        print(f"❌ 오류 발생: {e}")
        return None, None

def extract_json_from_response(text):
    """응답에서 JSON 추출"""
    # JSON 코드 블록 찾기
    if '```json' in text:
        start = text.find('```json') + 7
        end = text.find('```', start)
        json_text = text[start:end].strip()
    elif '```' in text:
        start = text.find('```') + 3
        end = text.find('```', start)
        json_text = text[start:end].strip()
    else:
        # JSON 객체 직접 찾기
        start = text.find('{')
        end = text.rfind('}') + 1
        json_text = text[start:end]

    try:
        return json.loads(json_text)
    except json.JSONDecodeError as e:
        print(f"⚠️  JSON 파싱 실패: {e}")
        print(f"추출된 텍스트:\n{json_text[:500]}...")
        return None

def main():
    print("=" * 60)
    print("🧪 Llama 3.1 8B 테스트 (10개 제품)")
    print("=" * 60)

    # 1. 프롬프트 템플릿 로드
    print("\n📄 프롬프트 템플릿 로드 중...")
    template = load_prompt_template()
    print(f"✅ 템플릿 로드 완료 (길이: {len(template)} 문자)")

    # 2. 테스트 제품 로드
    print("\n📦 테스트 제품 로드 중...")
    products_data = load_test_products()
    print(f"✅ {products_data['count']}개 제품 로드 완료")

    # 샘플 제품 출력
    print("\n샘플 제품:")
    for i, p in enumerate(products_data['products'][:3], 1):
        print(f"  {i}. {p['title']} ({p['brand']})")

    # 3. 프롬프트 생성
    print("\n📝 프롬프트 생성 중...")
    full_prompt = create_full_prompt(template, products_data)
    print(f"✅ 프롬프트 생성 완료 (총 길이: {len(full_prompt)} 문자)")

    # 4. Bedrock 호출 (여러 모델 ID 시도)
    print("\n" + "=" * 60)
    result = None
    used_model_id = None

    for model_id in MODEL_IDS_TO_TRY:
        print(f"\n시도 중: {model_id}")
        result, used_model_id = call_bedrock_llama(full_prompt, model_id)
        if result:
            print(f"✅ 성공한 모델: {used_model_id}")
            break
        print(f"⚠️  다음 모델 ID 시도...")

    if not result:
        print("\n❌ 모든 모델 ID 시도 실패")
        print("시도한 모델 ID:")
        for mid in MODEL_IDS_TO_TRY:
            print(f"  - {mid}")
        return

    # 5. JSON 추출
    print("\n📊 결과 파싱 중...")
    parsed_result = extract_json_from_response(result)

    if parsed_result:
        # 6. 결과 저장
        output_file = "test_result_llama_8b.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(parsed_result, f, ensure_ascii=False, indent=2)

        print(f"\n✅ 결과 저장 완료: {output_file}")

        # 7. 결과 분석
        if 'products' in parsed_result:
            processed_count = len(parsed_result['products'])
            print(f"\n처리된 제품 수: {processed_count}/{products_data['count']}")

            # 첫 번째 제품 샘플 출력
            if processed_count > 0:
                sample = parsed_result['products'][0]
                print("\n📦 첫 번째 제품 결과 샘플:")
                print(f"ID: {sample.get('id', 'N/A')}")

                if 'processed' in sample:
                    proc = sample['processed']
                    print(f"\n브랜드: {proc.get('brand', 'N/A')}")
                    print(f"판매자 타입: {proc.get('sellerType', 'N/A')}")
                    print(f"카테고리: {proc.get('categoryPath', 'N/A')}")
                    print(f"\n설명 (summary):")
                    print(f"  {proc.get('summary', 'N/A')}")
                    print(f"  (길이: {len(proc.get('summary', ''))} 문자)")

                    if 'searchKeywords' in proc:
                        kw = proc['searchKeywords']
                        print(f"\n검색 키워드:")
                        print(f"  tags: {kw.get('tags', [])}")
                        print(f"  features: {kw.get('features', [])}")
                        print(f"  targetAudience: {kw.get('targetAudience', [])}")
                        print(f"  useCase: {kw.get('useCase', [])}")
                        print(f"  seasonality: {kw.get('seasonality', [])}")

        print("\n" + "=" * 60)
        print("✅ 테스트 완료!")
        print("=" * 60)
        print(f"\n결과 파일을 확인하세요: {output_file}")

    else:
        # 원본 응답 저장
        with open("test_result_raw.txt", 'w', encoding='utf-8') as f:
            f.write(result)
        print("\n⚠️  JSON 파싱 실패 - 원본 응답을 test_result_raw.txt에 저장했습니다.")

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  사용자가 중단했습니다.")
    except Exception as e:
        print(f"\n\n❌ 오류 발생: {e}")
        import traceback
        traceback.print_exc()
