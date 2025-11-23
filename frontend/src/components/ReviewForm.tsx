import { useState } from "react";
import { Star, Upload, X, Image as ImageIcon } from "lucide-react";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Textarea } from "./ui/textarea";
import { uploadReviewImage } from "../api/reviews";
import { toast } from "sonner";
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
  const [images, setImages] = useState<string[]>([]);
  const [uploadingImages, setUploadingImages] = useState<boolean>(false);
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
        images: images,
      });

      // 성공 시 폼 초기화
      setRating(0);
      setContent("");
      setImages([]);
    } catch (err: any) {
      // Pydantic validation error는 detail이 배열일 수 있음
      const errorDetail = err.response?.data?.detail;
      if (Array.isArray(errorDetail)) {
        // 배열인 경우 각 에러의 msg를 추출해서 문자열로 변환
        const errorMessages = errorDetail
          .map((e: any) => e.msg || String(e))
          .join(", ");
        setError(errorMessages || "리뷰 작성에 실패했습니다.");
      } else if (typeof errorDetail === "string") {
        setError(errorDetail);
      } else {
        setError("리뷰 작성에 실패했습니다.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    // 최대 5개 제한
    if (images.length + files.length > 5) {
      toast.error("이미지는 최대 5개까지 업로드할 수 있습니다.");
      return;
    }

    setUploadingImages(true);

    try {
      const allowedTypes = [
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/gif",
        "image/webp",
      ];
      const allowedExtensions = [".jpg", ".jpeg", ".png", ".gif", ".webp"];

      const uploadPromises = (Array.from(files) as File[]).map(async (file) => {
        // 파일 크기 확인 (5MB)
        if (file.size > 5 * 1024 * 1024) {
          throw new Error(`${file.name}의 크기가 너무 큽니다. (최대 5MB)`);
        }

        // 파일 형식 확인 (MIME 타입)
        if (!allowedTypes.includes(file.type.toLowerCase())) {
          throw new Error(
            `${file.name}은(는) 지원하지 않는 이미지 형식입니다. (jpg, png, gif, webp만 가능)`
          );
        }

        // 파일 확장자 확인
        const fileExt = file.name
          .toLowerCase()
          .substring(file.name.lastIndexOf("."));
        if (!allowedExtensions.includes(fileExt)) {
          throw new Error(`${file.name}의 확장자가 올바르지 않습니다.`);
        }

        const result = await uploadReviewImage(file);
        return result.url;
      });

      const uploadedUrls = await Promise.all(uploadPromises);
      setImages((prev) => [...prev, ...uploadedUrls]);
      toast.success(`${uploadedUrls.length}개의 이미지가 업로드되었습니다.`);
    } catch (err: any) {
      console.error("Failed to upload images:", err);
      toast.error(err.message || "이미지 업로드에 실패했습니다.");
    } finally {
      setUploadingImages(false);
      // input 초기화 (같은 파일 재선택 가능)
      e.target.value = "";
    }
  };

  const removeImage = (indexToRemove: number) => {
    setImages((prev) => prev.filter((_, index) => index !== indexToRemove));
  };

  return (
    <Card className="border-gray-200 p-6">
      <form onSubmit={handleSubmit} className="space-y-4">
        <h3 className="text-lg font-semibold text-gray-900">리뷰 작성</h3>

        {/* 평점 선택 (0.5 단위) */}
        <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            평점 <span className="text-brand-orange_light">*</span>
          </label>
          <div className="flex items-center gap-1">
            {[1, 2, 3, 4, 5].map((star) => {
              const isFullStar = star <= Math.floor(hoverRating || rating);
              const isHalfStar =
                star === Math.ceil(hoverRating || rating) &&
                (hoverRating || rating) % 1 !== 0;

              return (
                <div key={star} className="relative inline-block">
                  {/* 왼쪽 절반 (0.5점) */}
                  <button
                    type="button"
                    onClick={() => setRating(star - 0.5)}
                    onMouseEnter={() => setHoverRating(star - 0.5)}
                    onMouseLeave={() => setHoverRating(0)}
                    className="absolute left-0 top-0 h-full w-1/2 z-10 cursor-pointer"
                    aria-label={`${star - 0.5}점`}
                  />
                  {/* 오른쪽 절반 (1점) */}
                  <button
                    type="button"
                    onClick={() => setRating(star)}
                    onMouseEnter={() => setHoverRating(star)}
                    onMouseLeave={() => setHoverRating(0)}
                    className="absolute right-0 top-0 h-full w-1/2 z-10 cursor-pointer"
                    aria-label={`${star}점`}
                  />
                  {/* 별 아이콘 */}
                  <div className="relative pointer-events-none">
                    {isHalfStar ? (
                      // 반별 표시
                      <>
                        <Star className="h-8 w-8 text-gray-300" />
                        <div className="absolute top-0 left-0 w-1/2 overflow-hidden">
                          <Star className="h-8 w-8 fill-brand-orange text-brand-orange" />
                        </div>
                      </>
                    ) : (
                      // 전체별 또는 빈별
                      <Star
                        className={`h-8 w-8 ${
                          isFullStar
                            ? "fill-brand-orange text-brand-orange"
                            : "text-gray-300"
                        }`}
                      />
                    )}
                  </div>
                </div>
              );
            })}
            {rating > 0 && (
              <span className="ml-2 text-sm text-gray-600">{rating}점</span>
            )}
          </div>
        </div>

        {/* 리뷰 내용 */}
        <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            리뷰 내용 <span className="text-brand-orange_light">*</span>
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

        {/* 이미지 업로드 */}
        <div className="space-y-2">
          <label className="block text-sm font-medium text-gray-700">
            사진 첨부 (선택)
          </label>

          {/* 업로드된 이미지 미리보기 */}
          {images.length > 0 && (
            <div className="flex gap-2 flex-wrap">
              {images.map((imageUrl, index) => (
                <div
                  key={index}
                  className="relative w-20 h-20 rounded-lg border border-gray-200 overflow-hidden bg-gray-50 group">
                  <img
                    src={imageUrl}
                    alt={`리뷰 이미지 ${index + 1}`}
                    className="w-full h-full object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => removeImage(index)}
                    className="absolute top-1 right-1 bg-red-500 text-white rounded-full p-1 opacity-0 group-hover:opacity-100 transition-opacity">
                    <X className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* 업로드 버튼 */}
          {images.length < 5 && (
            <div>
              <input
                type="file"
                id="image-upload"
                accept="image/jpeg,image/jpg,image/png,image/webp"
                multiple
                onChange={handleImageUpload}
                disabled={uploadingImages || isSubmitting}
                className="hidden"
              />
              <label
                htmlFor="image-upload"
                className={`flex items-center justify-center gap-2 w-full p-4 border-2 border-dashed rounded-lg cursor-pointer transition ${
                  uploadingImages || isSubmitting
                    ? "border-gray-200 bg-gray-50 cursor-not-allowed"
                    : "border-gray-300 hover:border-gray-400 bg-white"
                }`}>
                {uploadingImages ? (
                  <>
                    <div className="h-5 w-5 border-2 border-gray-300 border-t-gray-600 rounded-full animate-spin"></div>
                    <span className="text-sm text-gray-500">업로드 중...</span>
                  </>
                ) : (
                  <>
                    <Upload className="h-5 w-5 text-gray-400" />
                    <span className="text-sm text-gray-600">
                      이미지 선택 ({images.length}/5)
                    </span>
                  </>
                )}
              </label>
              <p className="mt-1 text-xs text-gray-500">
                JPG, PNG, WEBP 형식, 최대 5MB, 최대 5장
              </p>
            </div>
          )}
        </div>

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
            className="flex-1 bg-gray-900 text-white hover:bg-gray-800">
            {isSubmitting ? "작성 중..." : "리뷰 작성"}
          </Button>
          {onCancel && (
            <Button
              type="button"
              variant="outline"
              onClick={onCancel}
              disabled={isSubmitting}>
              취소
            </Button>
          )}
        </div>
      </form>
    </Card>
  );
}
