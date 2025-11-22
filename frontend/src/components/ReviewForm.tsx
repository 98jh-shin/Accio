import { useState } from "react";
import { Star } from "lucide-react";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Textarea } from "./ui/textarea";
import type { ReviewCreateRequest } from "../types";

interface ReviewFormProps {
  productId: string;
  onSubmit: (data: ReviewCreateRequest) => Promise<void>;
  onCancel?: () => void;
}

export function ReviewForm({ productId, onSubmit, onCancel }: ReviewFormProps) {
  const [rating, setRating] = useState(0);
  const [hoverRating, setHoverRating] = useState(0);
  const [content, setContent] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    // 유효성 검사
    if (rating === 0) {
      setError("평점을 선택해주세요.");
      return;
    }

    if (content.trim().length < 10) {
      setError("리뷰 내용은 최소 10자 이상 작성해주세요.");
      return;
    }

    if (content.trim().length > 1000) {
      setError("리뷰 내용은 최대 1000자까지 작성 가능합니다.");
      return;
    }

    try {
      setIsSubmitting(true);
      await onSubmit({
        rating,
        content: content.trim(),
        images: [], // TODO: 이미지 업로드 기능 추가
      });

      // 성공 시 폼 초기화
      setRating(0);
      setContent("");
    } catch (err: any) {
      setError(err.response?.data?.detail || "리뷰 작성에 실패했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Card className="border-gray-200 p-6">
      <form onSubmit={handleSubmit} className="space-y-4">
        <h3 className="text-lg font-semibold text-gray-900">리뷰 작성</h3>

        {/* 평점 선택 */}
        <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            평점 <span className="text-red-500">*</span>
          </label>
          <div className="flex items-center gap-1">
            {[1, 2, 3, 4, 5].map((star) => (
              <button
                key={star}
                type="button"
                onClick={() => setRating(star)}
                onMouseEnter={() => setHoverRating(star)}
                onMouseLeave={() => setHoverRating(0)}
                className="transition-transform hover:scale-110"
              >
                <Star
                  className={`h-8 w-8 ${
                    star <= (hoverRating || rating)
                      ? "fill-yellow-400 text-yellow-400"
                      : "text-gray-300"
                  }`}
                />
              </button>
            ))}
            {rating > 0 && (
              <span className="ml-2 text-sm text-gray-600">
                {rating}점
              </span>
            )}
          </div>
        </div>

        {/* 리뷰 내용 */}
        <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            리뷰 내용 <span className="text-red-500">*</span>
          </label>
          <Textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="상품에 대한 솔직한 리뷰를 작성해주세요. (최소 10자, 최대 1000자)"
            className="min-h-[120px] resize-none"
            maxLength={1000}
          />
          <div className="flex justify-between text-xs text-gray-500">
            <span>최소 10자 이상 작성해주세요</span>
            <span>{content.length} / 1000</span>
          </div>
        </div>

        {/* TODO: 이미지 업로드 */}
        {/* <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            사진 첨부 (선택)
          </label>
          <div className="text-xs text-gray-500">
            최대 5장까지 업로드 가능합니다.
          </div>
        </div> */}

        {/* 에러 메시지 */}
        {error && (
          <div className="rounded-lg bg-red-50 p-3 text-sm text-red-600">
            {error}
          </div>
        )}

        {/* 버튼 */}
        <div className="flex gap-2">
          <Button
            type="submit"
            disabled={isSubmitting}
            className="flex-1 bg-gray-900 text-white hover:bg-gray-800"
          >
            {isSubmitting ? "작성 중..." : "리뷰 작성"}
          </Button>
          {onCancel && (
            <Button
              type="button"
              variant="outline"
              onClick={onCancel}
              disabled={isSubmitting}
            >
              취소
            </Button>
          )}
        </div>
      </form>
    </Card>
  );
}
