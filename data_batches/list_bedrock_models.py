#!/usr/bin/env python3
"""
AWS Bedrock에서 사용 가능한 모델 목록 확인
"""
import boto3
import json

# ap-northeast-2 리전
bedrock = boto3.client('bedrock', region_name='ap-northeast-2')

print("=" * 80)
print("AWS Bedrock 사용 가능한 모델 (ap-northeast-2)")
print("=" * 80)

try:
    # 기본 모델 목록
    response = bedrock.list_foundation_models()

    models = response.get('modelSummaries', [])

    # Llama 모델만 필터링
    llama_models = [m for m in models if 'llama' in m.get('modelId', '').lower()]

    print(f"\n전체 모델 수: {len(models)}")
    print(f"Llama 모델 수: {len(llama_models)}")

    if llama_models:
        print("\n🦙 Llama 모델:")
        for model in llama_models:
            print(f"\n  모델 ID: {model.get('modelId')}")
            print(f"  이름: {model.get('modelName')}")
            print(f"  제공자: {model.get('providerName')}")
            print(f"  입력 모달리티: {model.get('inputModalities')}")
            print(f"  출력 모달리티: {model.get('outputModalities')}")

    # Meta 모델 전체
    meta_models = [m for m in models if m.get('providerName') == 'Meta']
    print(f"\n\n🔵 Meta 모델 전체 ({len(meta_models)}개):")
    for model in meta_models:
        print(f"  - {model.get('modelId')}")

    # 저렴한 다른 모델들
    print("\n\n💰 저렴한 다른 모델들:")
    cheap_providers = ['Mistral AI', 'Amazon']
    for provider in cheap_providers:
        provider_models = [m for m in models if m.get('providerName') == provider]
        print(f"\n  {provider} ({len(provider_models)}개):")
        for model in provider_models[:5]:  # 처음 5개만
            print(f"    - {model.get('modelId')}")

except Exception as e:
    print(f"\n❌ 오류: {e}")
    print("\n모델 액세스 권한을 확인하세요.")
    print("AWS 콘솔 > Bedrock > Model access 에서 모델 활성화 필요")
