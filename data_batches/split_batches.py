#!/usr/bin/env python3
"""
배치 파일들을 50개씩 분할하여 폴더에 저장
"""
import os
import json
from pathlib import Path

# 설정
CHUNK_SIZE = 50  # 각 청크당 제품 수
OUTPUT_BASE = "split_batches"  # 출력 기본 폴더

def split_batch_file(batch_file):
    """배치 파일을 50개씩 분할"""
    print(f"\n처리 중: {batch_file}")

    # 배치 파일 읽기
    with open(batch_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    batch_number = data.get('batch_number', 0)
    products = data.get('products', [])
    total_products = len(products)

    print(f"  총 제품 수: {total_products:,}개")

    # 출력 폴더 생성
    batch_folder = Path(OUTPUT_BASE) / f"batch_{batch_number:04d}"
    batch_folder.mkdir(parents=True, exist_ok=True)

    # 50개씩 분할
    chunk_count = 0
    for i in range(0, total_products, CHUNK_SIZE):
        chunk_products = products[i:i + CHUNK_SIZE]

        chunk_data = {
            "batch_number": batch_number,
            "chunk_number": chunk_count,
            "count": len(chunk_products),
            "products": chunk_products
        }

        # 청크 파일 저장
        chunk_file = batch_folder / f"chunk_{chunk_count:04d}.json"
        with open(chunk_file, 'w', encoding='utf-8') as f:
            json.dump(chunk_data, f, ensure_ascii=False, indent=2)

        chunk_count += 1

    print(f"  ✅ {chunk_count}개 청크로 분할 완료")
    print(f"  📁 저장 위치: {batch_folder}")

    return chunk_count

def main():
    print("=" * 80)
    print("📦 배치 파일 분할 도구 (50개씩)")
    print("=" * 80)

    # 모든 batch_*.json 파일 찾기
    batch_files = sorted(Path('.').glob('batch_*.json'))

    if not batch_files:
        print("\n❌ batch_*.json 파일을 찾을 수 없습니다.")
        return

    print(f"\n발견된 배치 파일: {len(batch_files)}개")

    # 출력 폴더 생성
    Path(OUTPUT_BASE).mkdir(exist_ok=True)

    # 통계
    total_chunks = 0
    total_products = 0

    # 각 배치 파일 처리
    for batch_file in batch_files:
        chunks = split_batch_file(batch_file)
        total_chunks += chunks

        # 제품 수 계산
        with open(batch_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
            total_products += len(data.get('products', []))

    # 최종 요약
    print("\n" + "=" * 80)
    print("✅ 분할 완료!")
    print("=" * 80)
    print(f"\n📊 요약:")
    print(f"  배치 파일 수: {len(batch_files)}개")
    print(f"  총 제품 수: {total_products:,}개")
    print(f"  총 청크 수: {total_chunks:,}개")
    print(f"  청크당 제품: {CHUNK_SIZE}개")
    print(f"\n📁 출력 폴더: {OUTPUT_BASE}/")
    print(f"\n구조:")
    print(f"  {OUTPUT_BASE}/")
    print(f"    batch_0000/")
    print(f"      chunk_0000.json (50개 제품)")
    print(f"      chunk_0001.json (50개 제품)")
    print(f"      ...")
    print(f"    batch_0001/")
    print(f"      ...")

    print("\n" + "=" * 80)
    print("💡 사용 방법:")
    print(f"  각 chunk_*.json 파일을 개별적으로 처리하면 됩니다.")
    print(f"  예: split_batches/batch_0000/chunk_0000.json")
    print("=" * 80)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  중단됨")
    except Exception as e:
        print(f"\n\n❌ 오류: {e}")
        import traceback
        traceback.print_exc()
