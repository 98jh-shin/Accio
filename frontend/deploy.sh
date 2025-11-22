#!/bin/bash

# .env.docker 파일에서 환경 변수 로드 (프로젝트 루트 디렉토리)
ENV_FILE="../.env.docker"
if [ -f "$ENV_FILE" ]; then
  echo "📋 환경 변수 로드 중..."
  export $(grep -v '^#' "$ENV_FILE" | grep -E '^AWS_S3_BUCKET=|^AWS_CLOUDFRONT_DISTRIBUTION_ID=' | xargs)
else
  echo "⚠️  경고: .env.docker 파일을 찾을 수 없습니다."
fi

# 필수 환경 변수 확인
if [ -z "$AWS_S3_BUCKET" ] || [ -z "$AWS_CLOUDFRONT_DISTRIBUTION_ID" ]; then
  echo "❌ 오류: .env.docker에 다음 환경 변수를 설정해주세요:"
  echo "  - AWS_S3_BUCKET"
  echo "  - AWS_CLOUDFRONT_DISTRIBUTION_ID"
  exit 1
fi

echo "🚀 프론트엔드 배포 시작..."
echo "  📦 S3 Bucket: $AWS_S3_BUCKET"
echo "  🔄 CloudFront Distribution: $AWS_CLOUDFRONT_DISTRIBUTION_ID"

# Build
echo "📦 빌드 중..."
npm run build

# S3 Upload
echo "☁️  S3 업로드 중..."
aws s3 sync build/ s3://$AWS_S3_BUCKET/ \
  --exclude "*.html" \
  --cache-control "public, max-age=31536000, immutable" \
  --delete

aws s3 sync build/ s3://$AWS_S3_BUCKET/ \
  --exclude "*" \
  --include "*.html" \
  --cache-control "no-cache, no-store, must-revalidate" \
  --delete

# CloudFront Invalidation
echo "🔄 CloudFront 캐시 무효화 중..."
INVALIDATION_OUTPUT=$(aws cloudfront create-invalidation \
  --distribution-id $AWS_CLOUDFRONT_DISTRIBUTION_ID \
  --paths "/*" \
  --output json)

INVALIDATION_ID=$(echo $INVALIDATION_OUTPUT | jq -r '.Invalidation.Id')
echo "무효화 ID: $INVALIDATION_ID"

# 무효화 완료 대기
echo "⏳ 무효화 완료 대기 중..."
aws cloudfront wait invalidation-completed \
  --distribution-id $AWS_CLOUDFRONT_DISTRIBUTION_ID \
  --id $INVALIDATION_ID

echo "✅ 배포 완료!"
