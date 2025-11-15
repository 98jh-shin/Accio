#!/usr/bin/env python3
"""
Amazon Nova 모델들로 10개 제품 테스트 및 품질 비교
"""
import os
import json
import boto3
from pathlib import Path
import time

# ===== 설정 =====
BATCH_FILE = "batch_0000.json"
TEST_COUNT = 3  # 빠른 테스트를 위해 3개 제품만

# Nova 모델들 (APAC inference profile 사용) - 저렴한 모델만
NOVA_MODELS = [
    {
        "id": "apac.amazon.nova-micro-v1:0",
        "name": "Nova Micro",
        "input_price": 0.035,  # per 1M tokens
        "output_price": 0.14,
    },
    {
        "id": "apac.amazon.nova-lite-v1:0",
        "name": "Nova Lite",
        "input_price": 0.06,
        "output_price": 0.24,
    },
]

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
    """테스트용 10개 제품 로드"""
    with open(BATCH_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)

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

def call_bedrock_nova(prompt, model_info):
    """Bedrock Nova 모델 호출"""

    # Nova API 형식 (Converse API 사용)
    try:
        print(f"🚀 {model_info['name']} 호출 중...")
        print(f"   모델: {model_info['id']}")

        start_time = time.time()

        response = bedrock.converse(
            modelId=model_info['id'],
            messages=[
                {
                    "role": "user",
                    "content": [{"text": prompt}]
                }
            ],
            inferenceConfig={
                "maxTokens": 10000,  # Nova 모델 최대 토큰
                "temperature": 0.3,
                "topP": 0.9,
            }
        )

        elapsed_time = time.time() - start_time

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

            # 비용 계산
            cost = (input_tokens / 1_000_000 * model_info['input_price'] +
                   output_tokens / 1_000_000 * model_info['output_price'])

            print(f"   ✅ 응답 받음 (소요 시간: {elapsed_time:.1f}초)")
            print(f"   📊 입력 토큰: {input_tokens:,}")
            print(f"   📊 출력 토큰: {output_tokens:,}")
            print(f"   💰 비용: ${cost:.6f}")

            return {
                'text': generated_text,
                'input_tokens': input_tokens,
                'output_tokens': output_tokens,
                'cost': cost,
                'elapsed_time': elapsed_time,
            }
        else:
            print("   ❌ 응답이 비어있습니다")
            return None

    except Exception as e:
        print(f"   ❌ 오류: {e}")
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
        print(f"   ⚠️  JSON 파싱 실패: {e}")
        return None

def analyze_quality(parsed_result, model_name):
    """결과 품질 분석"""
    if not parsed_result or 'products' not in parsed_result:
        return {
            'success_rate': 0,
            'avg_summary_length': 0,
            'avg_tags_count': 0,
            'avg_features_count': 0,
        }

    products = parsed_result['products']
    success_count = 0
    summary_lengths = []
    tags_counts = []
    features_counts = []

    for p in products:
        if 'processed' in p:
            success_count += 1
            proc = p['processed']

            summary = proc.get('summary', '')
            summary_lengths.append(len(summary))

            keywords = proc.get('searchKeywords', {})
            tags_counts.append(len(keywords.get('tags', [])))
            features_counts.append(len(keywords.get('features', [])))

    return {
        'success_rate': success_count / len(products) * 100,
        'avg_summary_length': sum(summary_lengths) / len(summary_lengths) if summary_lengths else 0,
        'avg_tags_count': sum(tags_counts) / len(tags_counts) if tags_counts else 0,
        'avg_features_count': sum(features_counts) / len(features_counts) if features_counts else 0,
    }

def main():
    print("=" * 80)
    print("🧪 Amazon Nova 모델 비교 테스트 (10개 제품)")
    print("=" * 80)

    # 1. 프롬프트 준비
    print("\n📄 프롬프트 템플릿 로드 중...")
    template = load_prompt_template()
    products_data = load_test_products()
    full_prompt = create_full_prompt(template, products_data)

    print(f"✅ 준비 완료")
    print(f"   제품 수: {products_data['count']}개")
    print(f"   프롬프트 길이: {len(full_prompt):,} 문자")

    # 샘플 제품
    print(f"\n📦 테스트 제품 샘플:")
    for i, p in enumerate(products_data['products'][:3], 1):
        print(f"   {i}. {p['title']}")

    # 2. 각 모델 테스트
    results = {}

    for model_info in NOVA_MODELS:
        print(f"\n" + "=" * 80)
        print(f"테스트: {model_info['name']}")
        print("=" * 80)

        # API 호출
        result = call_bedrock_nova(full_prompt, model_info)

        if result:
            # JSON 파싱
            parsed = extract_json_from_response(result['text'])

            # 원본 응답 저장 (디버깅용)
            raw_output_file = f"test_result_{model_info['name'].lower().replace(' ', '_')}_raw.txt"
            with open(raw_output_file, 'w', encoding='utf-8') as f:
                f.write(result['text'])

            if parsed:
                # 품질 분석
                quality = analyze_quality(parsed, model_info['name'])

                # 결과 저장
                output_file = f"test_result_{model_info['name'].lower().replace(' ', '_')}.json"
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(parsed, f, ensure_ascii=False, indent=2)

                results[model_info['name']] = {
                    'model_id': model_info['id'],
                    'cost': result['cost'],
                    'input_tokens': result['input_tokens'],
                    'output_tokens': result['output_tokens'],
                    'elapsed_time': result['elapsed_time'],
                    'quality': quality,
                    'output_file': output_file,
                }

                print(f"\n   📊 품질 지표:")
                print(f"      성공률: {quality['success_rate']:.0f}%")
                print(f"      평균 설명 길이: {quality['avg_summary_length']:.0f}자")
                print(f"      평균 태그 수: {quality['avg_tags_count']:.1f}개")
                print(f"      평균 특징 수: {quality['avg_features_count']:.1f}개")
                print(f"   💾 저장: {output_file}")
            else:
                print(f"   ⚠️  원본 응답 저장: {raw_output_file}")
                results[model_info['name']] = {
                    'error': 'JSON 파싱 실패',
                    'raw_file': raw_output_file,
                    'cost': result['cost'],
                    'input_tokens': result['input_tokens'],
                    'output_tokens': result['output_tokens'],
                    'elapsed_time': result['elapsed_time'],
                }
        else:
            results[model_info['name']] = {'error': 'API 호출 실패'}

    # 3. 최종 비교
    print(f"\n" + "=" * 80)
    print("📊 모델 비교 결과")
    print("=" * 80)

    print(f"\n{'모델':<15} {'비용($)':<12} {'시간(초)':<10} {'성공률':<10} {'설명(자)':<12} {'태그':<8} {'특징':<8}")
    print("-" * 80)

    for model_info in NOVA_MODELS:
        model_name = model_info['name']
        if model_name in results and 'error' not in results[model_name]:
            r = results[model_name]
            q = r['quality']
            print(f"{model_name:<15} ${r['cost']:<11.6f} {r['elapsed_time']:<10.1f} "
                  f"{q['success_rate']:<9.0f}% {q['avg_summary_length']:<12.0f} "
                  f"{q['avg_tags_count']:<8.1f} {q['avg_features_count']:<8.1f}")
        else:
            print(f"{model_name:<15} 실패")

    # 전체 데이터 기준 예상 비용
    print(f"\n" + "=" * 80)
    print("💰 전체 데이터(562,796개 제품) 예상 비용")
    print("=" * 80)

    for model_info in NOVA_MODELS:
        model_name = model_info['name']
        if model_name in results and 'cost' in results[model_name]:
            cost_per_10 = results[model_name]['cost']
            total_cost = cost_per_10 * (562796 / 10)
            print(f"{model_name:<15} ${total_cost:>10.2f} (약 {total_cost * 1420:>8.0f}원)")

    print("\n" + "=" * 80)
    print("✅ 테스트 완료!")
    print("=" * 80)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  사용자가 중단했습니다.")
    except Exception as e:
        print(f"\n\n❌ 오류: {e}")
        import traceback
        traceback.print_exc()
