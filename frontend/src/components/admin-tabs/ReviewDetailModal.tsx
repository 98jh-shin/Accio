import { X, Star } from "lucide-react";
import { Button } from "../ui/button";
import { Card } from "../ui/card";
import type { Review } from "../../types";
import { useState } from "react";

interface ReviewDetailModalProps {
  review: Review;
  onClose: () => void;
}

export function ReviewDetailModal({ review, onClose }: ReviewDetailModalProps) {
  const [selectedImageIndex, setSelectedImageIndex] = useState<number | null>(
    null
  );

  const hasImages = review.images && review.images.length > 0;

  return (
    <>
      {/* 배경 */}
      <div
        className="fixed inset-0 z-40 bg-black/60"
        onClick={onClose}
      />

      {/* 모달 */}
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
        <Card className="w-full max-w-2xl max-h-[90vh] overflow-y-auto custom-scrollbar">
          {/* 헤더 */}
          <div className="border-b border-gray-200 p-6 flex items-start justify-between">
            <div className="flex-1">
              <div className="flex items-center gap-2 mb-3">
                {Array.from({ length: 5 }).map((_, i) => (
                  <Star
                    key={i}
                    className={`h-5 w-5 ${
                      i < Math.floor(review.rating)
                        ? "fill-yellow-400 text-yellow-400"
                        : "text-gray-300"
                    }`}
                  />
                ))}
                <span className="ml-2 font-semibold text-gray-900">
                  {review.rating}점
                </span>
              </div>
              <p className="text-sm text-gray-600">
                {review.userName} • {new Date(review.createdAt).toLocaleDateString("ko-KR")}
              </p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              onClick={onClose}
              className="hover:bg-gray-100">
              <X className="h-5 w-5" />
            </Button>
          </div>

          {/* 본문 */}
          <div className="p-6">
            <p className="whitespace-pre-wrap text-gray-700 leading-relaxed">
              {review.content}
            </p>
          </div>

          {/* 이미지 갤러리 */}
          {hasImages && (
            <div className="border-t border-gray-200 p-6">
              <h3 className="mb-4 font-semibold text-gray-900">
                리뷰 사진 ({review.images.length})
              </h3>
              <div className="grid grid-cols-3 gap-3">
                {review.images.map((image, index) => (
                  <div
                    key={index}
                    className="relative overflow-hidden rounded-lg border border-gray-200 cursor-pointer hover:border-brand-orange transition-colors"
                    onClick={() => setSelectedImageIndex(index)}>
                    <img
                      src={image}
                      alt={`리뷰 사진 ${index + 1}`}
                      className="h-32 w-full object-cover hover:scale-110 transition-transform"
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 메타 정보 */}
          <div className="border-t border-gray-200 bg-gray-50 p-6">
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-gray-600">도움됨</p>
                <p className="font-semibold text-gray-900">{review.helpful}명</p>
              </div>
              <div>
                <p className="text-gray-600">상태</p>
                <p className="font-semibold text-gray-900">
                  {review.status === "active" ? "활성" : "삭제됨"}
                </p>
              </div>
            </div>
          </div>

          {/* 닫기 버튼 */}
          <div className="border-t border-gray-200 p-6 flex justify-end gap-3">
            <Button variant="outline" onClick={onClose}>
              닫기
            </Button>
          </div>
        </Card>
      </div>

      {/* 이미지 확대 보기 */}
      {selectedImageIndex !== null && (
        <>
          <div
            className="fixed inset-0 z-50 bg-black/90"
            onClick={() => setSelectedImageIndex(null)}
          />
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
            <div className="relative max-w-4xl max-h-[90vh]">
              <img
                src={review.images[selectedImageIndex]}
                alt={`리뷰 사진 ${selectedImageIndex + 1}`}
                className="max-h-[90vh] max-w-4xl object-contain"
              />
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setSelectedImageIndex(null)}
                className="absolute top-4 right-4 bg-white/90 hover:bg-white">
                <X className="h-6 w-6" />
              </Button>

              {/* 네비게이션 */}
              <div className="absolute bottom-4 left-1/2 -translate-x-1/2 flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setSelectedImageIndex((prev) =>
                      prev === 0 ? review.images.length - 1 : prev! - 1
                    )
                  }
                  className="bg-white/90 hover:bg-white">
                  이전
                </Button>
                <span className="flex items-center px-3 text-white text-sm font-medium">
                  {selectedImageIndex + 1} / {review.images.length}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setSelectedImageIndex((prev) =>
                      prev === review.images.length - 1 ? 0 : prev! + 1
                    )
                  }
                  className="bg-white/90 hover:bg-white">
                  다음
                </Button>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
