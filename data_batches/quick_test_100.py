#!/usr/bin/env python3
"""
Nova Lite로 100개 제품 빠른 테스트
실시간 출력 및 정확한 비용/시간 측정
"""
import os
import sys
import json
import boto3
import time
from datetime import datetime

# Unbuffered 출력
sys.stdout = os.fdopen(sys.stdout.fileno(), 'w', buffering=1)

# ===== 설정 =====
BATCH_FILE = "batch_0000.json"
OUTPUT_FILE = "quick_test_100_result.json"
MODEL_ID = "apac.amazon.nova-lite-v1:0"
TEST_COUNT = 100  # 테스트할 제품 수

# 가격 정보
INPUT_PRICE = 0.06  # per 1M tokens
OUTPUT_PRICE = 0.24  # per 1M tokens

# 배치 설정
MINI_BATCH_SIZE = 50  # 한 번에 처리할 제품 수

# ===== Bedrock 클라이언트 =====
bedrock = boto3.client(
    'bedrock-runtime',
    region_name='ap-northeast-2',
)

def load_prompt_template():
    """프롬프트 템플릿 로드"""
    with open('PROMPT_TEMPLATE_V2.md', 'r', encoding='utf-8') as f:
        return f.read()

def load_test_products():
    """테스트용 제품 로드"""
    with open(BATCH_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return data['products'][:TEST_COUNT]

def create_prompt(template, products):
    """프롬프트 생성"""
    data = {
        "batch_number": 0,
        "count": len(products),
        "products": products
    }

    prompt = f"""{template}

---

입력 데이터:

```json
{json.dumps(data, ensure_ascii=False, indent=2)}
```

위 {len(products)}개 상품을 가공해주세요. 반드시 JSON 형식으로 출력해주세요."""

    return prompt

def call_nova_lite(prompt):
    """Nova Lite API 호출"""
    try:
        response = bedrock.converse(
            modelId=MODEL_ID,
            messages=[
                {
                    "role": "user",
                    "content": [{"text": prompt}]
                }
            ],
            inferenceConfig={
                "maxTokens": 10000,
                "temperature": 0.3,
                "topP": 0.9,
            }
        )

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

    except Exception as e:
        print(f"❌ API 오류: {e}")
        return None

def extract_json(text):
    """JSON 추출"""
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

    try:
        return json.loads(json_text)
    except Exception as e:
        print(f"⚠️  JSON 파싱 실패: {e}")
        return None

def main():
    print("=" * 80)
    print(f"🚀 Nova Lite 빠른 테스트 (100개 제품)")
    print("=" * 80)

    # 1. 데이터 로드
    print("\n[1/4] 데이터 로드 중...")
    template = load_prompt_template()
    all_products = load_test_products()
    print(f"✅ {len(all_products)}개 제품 로드 완료")

    # 2. 50개씩 나누기
    batch1 = all_products[:50]
    batch2 = all_products[50:100]

    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0
    all_processed = []

    start_time = time.time()

    # 3. 첫 번째 배치 (50개)
    print(f"\n[2/4] 첫 번째 배치 처리 중 (1-50번째 제품)...")
    prompt1 = create_prompt(template, batch1)

    batch1_start = time.time()
    result1 = call_nova_lite(prompt1)
    batch1_elapsed = time.time() - batch1_start

    if result1:
        parsed1 = extract_json(result1['text'])
        if parsed1 and 'products' in parsed1:
            all_processed.extend(parsed1['products'])

            total_input_tokens += result1['input_tokens']
            total_output_tokens += result1['output_tokens']

            cost1 = (result1['input_tokens'] / 1_000_000 * INPUT_PRICE +
                    result1['output_tokens'] / 1_000_000 * OUTPUT_PRICE)
            total_cost += cost1

            print(f"✅ 배치 1 완료")
            print(f"   입력 토큰: {result1['input_tokens']:,}")
            print(f"   출력 토큰: {result1['output_tokens']:,}")
            print(f"   비용: ${cost1:.6f}")
            print(f"   시간: {batch1_elapsed:.1f}초")
            print(f"   처리: {len(parsed1['products'])}개")

    # 4. 두 번째 배치 (50개)
    print(f"\n[3/4] 두 번째 배치 처리 중 (51-100번째 제품)...")
    prompt2 = create_prompt(template, batch2)

    batch2_start = time.time()
    result2 = call_nova_lite(prompt2)
    batch2_elapsed = time.time() - batch2_start

    if result2:
        parsed2 = extract_json(result2['text'])
        if parsed2 and 'products' in parsed2:
            all_processed.extend(parsed2['products'])

            total_input_tokens += result2['input_tokens']
            total_output_tokens += result2['output_tokens']

            cost2 = (result2['input_tokens'] / 1_000_000 * INPUT_PRICE +
                    result2['output_tokens'] / 1_000_000 * OUTPUT_PRICE)
            total_cost += cost2

            print(f"✅ 배치 2 완료")
            print(f"   입력 토큰: {result2['input_tokens']:,}")
            print(f"   출력 토큰: {result2['output_tokens']:,}")
            print(f"   비용: ${cost2:.6f}")
            print(f"   시간: {batch2_elapsed:.1f}초")
            print(f"   처리: {len(parsed2['products'])}개")

    total_elapsed = time.time() - start_time

    # 5. 결과 저장
    print(f"\n[4/4] 결과 저장 중...")
    output_data = {
        "test_count": TEST_COUNT,
        "processed_count": len(all_processed),
        "products": all_processed,
        "metadata": {
            "model": MODEL_ID,
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "total_cost_usd": total_cost,
            "elapsed_seconds": total_elapsed,
        }
    }

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    print(f"✅ 저장 완료: {OUTPUT_FILE}")

    # 6. 최종 결과
    print("\n" + "=" * 80)
    print("📊 테스트 결과 요약")
    print("=" * 80)

    print(f"\n✅ 처리 완료:")
    print(f"   테스트 제품: {TEST_COUNT}개")
    print(f"   성공: {len(all_processed)}개 ({len(all_processed)/TEST_COUNT*100:.1f}%)")

    print(f"\n💰 비용:")
    print(f"   입력 토큰: {total_input_tokens:,}")
    print(f"   출력 토큰: {total_output_tokens:,}")
    print(f"   총 비용: ${total_cost:.6f} (약 {total_cost * 1420:.0f}원)")
    print(f"   제품당 비용: ${total_cost/len(all_processed):.8f}")

    print(f"\n⏱️  시간:")
    print(f"   총 소요: {total_elapsed:.1f}초 ({total_elapsed/60:.2f}분)")
    print(f"   제품당 시간: {total_elapsed/len(all_processed):.3f}초")

    # 7. 전체 데이터 예상
    if len(all_processed) > 0:
        cost_per_product = total_cost / len(all_processed)
        time_per_product = total_elapsed / len(all_processed)

        # 전체 562,796개 기준
        total_products = 562796
        estimated_cost = cost_per_product * total_products
        estimated_time = time_per_product * total_products

        print("\n" + "=" * 80)
        print("📈 전체 데이터(562,796개) 예상치")
        print("=" * 80)
        print(f"\n💰 예상 총 비용: ${estimated_cost:.2f} (약 {estimated_cost * 1420:,.0f}원)")
        print(f"⏱️  예상 소요 시간: {estimated_time/3600:.1f}시간 ({estimated_time/60:.0f}분)")
        print(f"📦 배치 수(50개씩): {total_products // 50}개")
        print(f"🔥 처리 속도: {3600/time_per_product:.0f}개/시간")

    print("\n" + "=" * 80)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  중단됨")
    except Exception as e:
        print(f"\n\n❌ 오류: {e}")
        import traceback
        traceback.print_exc()
