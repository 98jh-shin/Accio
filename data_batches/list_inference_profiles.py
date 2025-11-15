#!/usr/bin/env python3
"""
AWS Bedrock Inference Profiles 목록 확인
"""
import boto3
import json

bedrock = boto3.client('bedrock', region_name='ap-northeast-2')

print("=" * 80)
print("AWS Bedrock Inference Profiles (ap-northeast-2)")
print("=" * 80)

try:
    # Inference profiles 목록
    response = bedrock.list_inference_profiles()

    profiles = response.get('inferenceProfileSummaries', [])

    print(f"\n사용 가능한 Inference Profiles: {len(profiles)}개\n")

    for profile in profiles:
        print(f"프로필 ID: {profile.get('inferenceProfileId')}")
        print(f"  이름: {profile.get('inferenceProfileName')}")
        print(f"  타입: {profile.get('type')}")
        print(f"  상태: {profile.get('status')}")
        print(f"  모델: {profile.get('models', [])}")
        print()

except Exception as e:
    print(f"\n❌ 오류: {e}")
