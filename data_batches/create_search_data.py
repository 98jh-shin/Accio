#!/usr/bin/env python3
"""
제목과 카테고리 기반으로 검색 데이터 조합 생성
AI 생성 없이 규칙 기반으로 처리
"""
import os
import json
import re
from pathlib import Path
from collections import defaultdict

# 브랜드 표준화 맵핑
BRAND_MAPPING = {
    "Apple": "APPLE",
    "apple": "APPLE",
    "삼성": "SAMSUNG",
    "Samsung": "SAMSUNG",
    "갤럭시": "SAMSUNG",
    "LG": "LG",
    "샤오미": "XIAOMI",
    "Xiaomi": "XIAOMI",
    "나이키": "NIKE",
    "Nike": "NIKE",
    "아디다스": "ADIDAS",
    "Adidas": "ADIDAS",
}

# 통신사 키워드
CARRIERS = ["SKT", "KT", "LG U+", "LGU+", "알뜰폰"]

# 용량 패턴
CAPACITY_PATTERN = re.compile(r'(\d+)(GB|TB|ML|L|인치|cm)', re.IGNORECASE)

# 모델명 패턴
MODEL_PATTERN = re.compile(r'(iPhone|아이폰|갤럭시|Galaxy)\s*(\d+\s*(?:Pro|Max|Plus|Ultra|Mini)?)', re.IGNORECASE)

def standardize_brand(brand):
    """브랜드 표준화"""
    if not brand:
        return "GENERAL"
    return BRAND_MAPPING.get(brand, brand.upper())

def extract_keywords(title):
    """제목에서 키워드 추출"""
    keywords = []

    # 특수문자 제거 및 단어 분리
    words = re.split(r'[\s/\-\[\]()]+', title)

    for word in words:
        word = word.strip()
        if not word or len(word) < 2:
            continue

        # 숫자만 있는 단어는 제외
        if word.isdigit():
            continue

        keywords.append(word)

    return keywords[:15]  # 최대 15개

def extract_capacity(title):
    """용량 정보 추출"""
    matches = CAPACITY_PATTERN.findall(title)
    capacities = []
    for match in matches:
        capacities.append(f"{match[0]}{match[1]}")
    return capacities

def extract_model(title):
    """모델명 추출"""
    match = MODEL_PATTERN.search(title)
    if match:
        return f"{match.group(1)} {match.group(2)}".strip()
    return None

def determine_seller_type(mall_name, brand):
    """판매자 타입 결정"""
    official_keywords = ["공식", "official", "네이버", "쿠팡"]
    verified_keywords = ["인증", "verified", "파트너"]

    mall_lower = mall_name.lower() if mall_name else ""

    for keyword in official_keywords:
        if keyword in mall_lower:
            return "official"

    for keyword in verified_keywords:
        if keyword in mall_lower:
            return "verified"

    return "general"

def build_category_path(cat1, cat2, cat3, cat4):
    """카테고리 경로 생성"""
    path = []
    for cat in [cat1, cat2, cat3, cat4]:
        if cat:
            path.append(cat)
    return path if path else ["기타"]

def extract_target_audience(title, category_path):
    """타겟 고객층 추론"""
    audiences = []

    title_lower = title.lower()

    # 연령대
    if any(k in title_lower for k in ["키즈", "아동", "어린이", "유아"]):
        audiences.append("아동")
    if any(k in title_lower for k in ["청소년", "학생"]):
        audiences.append("청소년")
    if any(k in title_lower for k in ["20대", "대학생"]):
        audiences.append("20대")
    if any(k in title_lower for k in ["30대", "직장인"]):
        audiences.append("30대")

    # 성별
    if any(k in title_lower for k in ["남성", "men", "남자"]):
        audiences.append("남성")
    if any(k in title_lower for k in ["여성", "women", "여자", "레이디"]):
        audiences.append("여성")

    # 카테고리 기반
    if "휴대폰" in category_path or "스마트폰" in category_path:
        if not audiences:
            audiences = ["전연령"]

    return audiences if audiences else ["일반"]

def extract_use_case(title, category_path):
    """사용 용도 추론"""
    use_cases = []

    title_lower = title.lower()

    # 명시적 용도
    if any(k in title_lower for k in ["업무", "비즈니스", "오피스"]):
        use_cases.append("업무용")
    if any(k in title_lower for k in ["게임", "gaming", "게이밍"]):
        use_cases.append("게임")
    if any(k in title_lower for k in ["운동", "스포츠", "러닝", "헬스"]):
        use_cases.append("운동")
    if any(k in title_lower for k in ["여행", "캠핑", "아웃도어"]):
        use_cases.append("여행")
    if any(k in title_lower for k in ["학습", "공부", "교육"]):
        use_cases.append("학습")

    # 카테고리 기반 기본값
    if not use_cases:
        if "휴대폰" in category_path:
            use_cases = ["일상", "업무"]
        elif any(k in category_path for k in ["의류", "패션"]):
            use_cases = ["일상", "외출"]
        elif "가전" in category_path:
            use_cases = ["가정용"]
        else:
            use_cases = ["일반"]

    return use_cases

def extract_seasonality(title, category_path):
    """계절성 추론"""
    title_lower = title.lower()

    if any(k in title_lower for k in ["겨울", "패딩", "코트", "목도리"]):
        return ["겨울"]
    if any(k in title_lower for k in ["여름", "반팔", "반바지", "샌들"]):
        return ["여름"]
    if any(k in title_lower for k in ["봄", "가을", "자켓"]):
        return ["봄/가을"]

    # 전자제품, 가전 등은 사계절
    if any(k in category_path for k in ["디지털", "가전", "휴대폰"]):
        return ["사계절"]

    return ["사계절"]

def extract_features(title, brand, category_path):
    """특징 추출"""
    features = []

    # 용량
    capacities = extract_capacity(title)
    features.extend(capacities)

    # 모델명
    model = extract_model(title)
    if model:
        features.append(model)

    # 색상
    colors = ["블랙", "화이트", "실버", "골드", "그레이", "블루", "레드", "핑크", "그린"]
    for color in colors:
        if color in title:
            features.append(color)

    # 통신사
    for carrier in CARRIERS:
        if carrier in title:
            features.append(carrier)

    # 특수 기능/특징
    special_features = {
        "Pro": "프로모델",
        "Max": "대화면",
        "Mini": "소형",
        "Ultra": "울트라",
        "Plus": "플러스",
        "무선": "무선",
        "방수": "방수",
        "충전": "고속충전",
    }

    title_lower = title.lower()
    for key, feature in special_features.items():
        if key.lower() in title_lower:
            features.append(feature)

    # 최소 3개는 있어야 함
    if len(features) < 3:
        # 브랜드 추가
        if brand and brand != "GENERAL":
            features.insert(0, brand)
        # 카테고리에서 추가
        if len(category_path) > 0:
            features.append(category_path[-1])

    return features[:10]  # 최대 10개

def create_summary(title, category_path, features):
    """요약 생성 (제목 + 카테고리 + 주요 특징 조합)"""
    # 기본은 제목
    summary = title

    # 카테고리 정보 추가
    if len(category_path) > 1:
        category_info = " > ".join(category_path)
        summary += f" | 카테고리: {category_info}"

    # 주요 특징 추가 (최대 3개)
    if features:
        feature_text = ", ".join(features[:3])
        summary += f" | 주요특징: {feature_text}"

    return summary

def process_product(product):
    """단일 제품 처리"""
    title = product.get("title", "")
    brand = product.get("brand", "")
    cat1 = product.get("category1")
    cat2 = product.get("category2")
    cat3 = product.get("category3")
    cat4 = product.get("category4")
    mall_name = product.get("mallName", "")

    # 처리
    standardized_brand = standardize_brand(brand)
    seller_type = determine_seller_type(mall_name, brand)
    category_path = build_category_path(cat1, cat2, cat3, cat4)

    # 검색 키워드
    keywords = extract_keywords(title)
    target_audience = extract_target_audience(title, category_path)
    use_case = extract_use_case(title, category_path)
    seasonality = extract_seasonality(title, category_path)
    features = extract_features(title, brand, category_path)

    # 요약
    summary = create_summary(title, category_path, features)

    return {
        "id": product.get("id"),
        "processed": {
            "brand": standardized_brand,
            "sellerType": seller_type,
            "categoryPath": category_path,
            "summary": summary,
            "searchKeywords": {
                "tags": keywords,
                "targetAudience": target_audience,
                "useCase": use_case,
                "seasonality": seasonality,
                "features": features
            }
        }
    }

def process_batch_file(batch_file, output_dir):
    """배치 파일 처리"""
    print(f"\n처리 중: {batch_file.name}")

    with open(batch_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    products = data.get('products', [])
    batch_number = data.get('batch_number', 0)

    processed_products = []
    for product in products:
        try:
            processed = process_product(product)
            processed_products.append(processed)
        except Exception as e:
            print(f"  ⚠️  제품 처리 실패 (ID: {product.get('id')}): {e}")
            continue

    # 저장
    output_file = output_dir / f"batch_{batch_number:04d}_processed.json"
    output_data = {
        "batch_number": batch_number,
        "count": len(processed_products),
        "products": processed_products
    }

    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    print(f"  ✅ 완료: {len(processed_products)}개 제품 처리")
    print(f"  📁 저장: {output_file.name}")

    return len(processed_products)

def main():
    print("=" * 80)
    print("🔧 검색 데이터 조합 생성 (규칙 기반)")
    print("=" * 80)

    # 출력 폴더 생성
    output_dir = Path("processed_batches")
    output_dir.mkdir(exist_ok=True)

    # 배치 파일 찾기
    batch_files = sorted(Path('.').glob('batch_*.json'))

    if not batch_files:
        print("\n❌ batch_*.json 파일을 찾을 수 없습니다.")
        return

    print(f"\n발견된 배치 파일: {len(batch_files)}개")

    total_processed = 0

    for batch_file in batch_files:
        count = process_batch_file(batch_file, output_dir)
        total_processed += count

    # 최종 요약
    print("\n" + "=" * 80)
    print("✅ 처리 완료!")
    print("=" * 80)
    print(f"\n📊 요약:")
    print(f"  배치 파일: {len(batch_files)}개")
    print(f"  처리된 제품: {total_processed:,}개")
    print(f"  출력 폴더: {output_dir}/")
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
