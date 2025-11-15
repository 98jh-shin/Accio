#!/usr/bin/env python3
"""
Nova Lite로 첫 번째 배치 파일(10,000개 제품) 전체 처리
"""
import os
import json
import boto3
import time
from datetime import datetime

# ===== 설정 =====
BATCH_FILE = "batch_0000.json"
OUTPUT_FILE = "batch_0000_processed.json"
MODEL_ID = "apac.amazon.nova-lite-v1:0"
MODEL_NAME = "Nova Lite"

# 가격 정보
INPUT_PRICE = 0.06  # per 1M tokens
OUTPUT_PRICE = 0.24  # per 1M tokens

# 배치 설정 (Nova maxTokens 10K 제한 고려)
MINI_BATCH_SIZE = 50  # 한 번에 처리할 제품 수
RETRY_DELAY = 1  # API 호출 간 대기 시간(초)

# ===== Bedrock 클라이언트 =====
bedrock = boto3.client(
    'bedrock-runtime',
    region_name='ap-northeast-2',
)

def load_prompt_template():
    """프롬프트 템플릿 로드"""
    with open('PROMPT_TEMPLATE_V2.md', 'r', encoding='utf-8') as f:
        return f.read()

def load_batch_file():
    """배치 파일 로드"""
    with open(BATCH_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def create_prompt_for_mini_batch(template, products, batch_num, total_batches):
    """미니 배치용 프롬프트 생성"""
    mini_batch_data = {
        "batch_number": batch_num,
        "count": len(products),
        "products": products
    }

    prompt = f"""{template}

---

진행 상황: {batch_num + 1}/{total_batches} 배치

입력 데이터:

```json
{json.dumps(mini_batch_data, ensure_ascii=False, indent=2)}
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

        # 응답 추출
        output = response.get('output', {})
        message = output.get('message', {})
        content = message.get('content', [])

        if content and len(content) > 0:
            generated_text = content[0].get('text', '')

            # 사용량 정보
            usage = response.get('usage', {})
            input_tokens = usage.get('inputTokens', 0)
            output_tokens = usage.get('outputTokens', 0)

            return {
                'text': generated_text,
                'input_tokens': input_tokens,
                'output_tokens': output_tokens,
            }
        else:
            return None

    except Exception as e:
        print(f"      ❌ API 오류: {e}")
        return None

def extract_json_from_response(text):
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

    try:
        return json.loads(json_text)
    except json.JSONDecodeError as e:
        print(f"      ⚠️  JSON 파싱 실패: {e}")
        return None

def main():
    print("=" * 80)
    print(f"🚀 Nova Lite로 배치 파일 전체 처리")
    print("=" * 80)
    print(f"파일: {BATCH_FILE}")
    print(f"모델: {MODEL_ID}")
    print(f"미니 배치 크기: {MINI_BATCH_SIZE}개")
    print("=" * 80)

    # 1. 데이터 로드
    print("\n📄 데이터 로드 중...")
    template = load_prompt_template()
    batch_data = load_batch_file()
    all_products = batch_data['products']
    total_count = len(all_products)

    print(f"✅ 로드 완료")
    print(f"   총 제품 수: {total_count:,}개")
    print(f"   미니 배치 수: {(total_count + MINI_BATCH_SIZE - 1) // MINI_BATCH_SIZE}개")

    # 2. 미니 배치로 나누기
    mini_batches = []
    for i in range(0, total_count, MINI_BATCH_SIZE):
        mini_batches.append(all_products[i:i + MINI_BATCH_SIZE])

    total_batches = len(mini_batches)

    # 3. 통계 변수
    start_time = time.time()
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost = 0
    processed_products = []
    failed_batches = []

    print(f"\n🔄 처리 시작... ({total_batches}개 미니 배치)")
    print("=" * 80)

    # 4. 각 미니 배치 처리
    for batch_idx, mini_batch in enumerate(mini_batches):
        print(f"\n[{batch_idx + 1}/{total_batches}] {len(mini_batch)}개 제품 처리 중...")

        # 프롬프트 생성
        prompt = create_prompt_for_mini_batch(template, mini_batch, batch_idx, total_batches)

        # API 호출
        batch_start = time.time()
        result = call_nova_lite(prompt)
        batch_elapsed = time.time() - batch_start

        if result:
            # 통계 업데이트
            total_input_tokens += result['input_tokens']
            total_output_tokens += result['output_tokens']

            batch_cost = (result['input_tokens'] / 1_000_000 * INPUT_PRICE +
                         result['output_tokens'] / 1_000_000 * OUTPUT_PRICE)
            total_cost += batch_cost

            # JSON 파싱
            parsed = extract_json_from_response(result['text'])

            if parsed and 'products' in parsed:
                processed_products.extend(parsed['products'])

                print(f"   ✅ 성공")
                print(f"      입력 토큰: {result['input_tokens']:,}")
                print(f"      출력 토큰: {result['output_tokens']:,}")
                print(f"      비용: ${batch_cost:.6f}")
                print(f"      소요 시간: {batch_elapsed:.1f}초")
                print(f"      처리된 제품: {len(parsed['products'])}개")
            else:
                print(f"   ⚠️  JSON 파싱 실패")
                failed_batches.append(batch_idx)
        else:
            print(f"   ❌ API 호출 실패")
            failed_batches.append(batch_idx)

        # 진행률 표시
        progress = (batch_idx + 1) / total_batches * 100
        elapsed = time.time() - start_time
        rate = (batch_idx + 1) / elapsed if elapsed > 0 else 0
        eta = (total_batches - batch_idx - 1) / rate if rate > 0 else 0

        print(f"   📊 진행률: {progress:.1f}% | "
              f"속도: {rate:.2f} 배치/분 | "
              f"예상 남은 시간: {eta/60:.1f}분")

        # API 제한 방지
        if batch_idx < total_batches - 1:
            time.sleep(RETRY_DELAY)

    # 5. 결과 저장
    total_elapsed = time.time() - start_time

    output_data = {
        "batch_number": 0,
        "original_count": total_count,
        "processed_count": len(processed_products),
        "products": processed_products,
        "metadata": {
            "model": MODEL_ID,
            "processed_at": datetime.utcnow().isoformat(),
            "total_cost_usd": total_cost,
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "elapsed_time_seconds": int(total_elapsed),
            "failed_batches": failed_batches,
        }
    }

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    # 6. 최종 보고서
    print("\n" + "=" * 80)
    print("✅ 처리 완료!")
    print("=" * 80)
    print(f"\n📊 처리 통계:")
    print(f"   원본 제품 수: {total_count:,}개")
    print(f"   처리된 제품 수: {len(processed_products):,}개")
    print(f"   성공률: {len(processed_products)/total_count*100:.1f}%")
    print(f"   실패한 배치: {len(failed_batches)}개")

    print(f"\n💰 비용 정보:")
    print(f"   입력 토큰: {total_input_tokens:,}")
    print(f"   출력 토큰: {total_output_tokens:,}")
    print(f"   총 비용: ${total_cost:.4f} (약 {total_cost * 1420:.0f}원)")

    print(f"\n⏱️  시간 정보:")
    print(f"   총 소요 시간: {total_elapsed/60:.1f}분 ({total_elapsed/3600:.2f}시간)")
    print(f"   평균 배치 처리 시간: {total_elapsed/total_batches:.1f}초")
    print(f"   평균 제품당 처리 시간: {total_elapsed/total_count:.3f}초")

    print(f"\n💾 결과 파일:")
    print(f"   {OUTPUT_FILE}")

    # 7. 전체 데이터 예상 비용
    if len(processed_products) > 0:
        cost_per_product = total_cost / len(processed_products)
        total_products = 562796
        estimated_total_cost = cost_per_product * total_products

        print(f"\n📈 전체 데이터(562,796개) 예상:")
        print(f"   예상 총 비용: ${estimated_total_cost:.2f} (약 {estimated_total_cost * 1420:.0f}원)")
        print(f"   예상 소요 시간: {total_elapsed/len(processed_products)*total_products/3600:.1f}시간")

    print("\n" + "=" * 80)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  사용자가 중단했습니다.")
    except Exception as e:
        print(f"\n\n❌ 오류: {e}")
        import traceback
        traceback.print_exc()
