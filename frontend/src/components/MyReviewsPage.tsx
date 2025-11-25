import { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { Star, ChevronLeft, Edit2, Trash2, Image as ImageIcon } from "lucide-react";
import { toast } from "sonner";
import { useAppState } from "../context/app-state";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Separator } from "./ui/separator";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "./ui/alert-dialog";
import { getMyReviews, deleteReview, updateReview } from "../api/reviews";
import type { Review } from "../types";

const ITEMS_PER_PAGE = 10;

export function MyReviewsPage() {
  const navigate = useNavigate();
  const { currentUser } = useAppState();

  const [reviews, setReviews] = useState<Review[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [currentPage, setCurrentPage] = useState(1);
  const [deletingReviewId, setDeletingReviewId] = useState<string | null>(null);
  const [editingReviewId, setEditingReviewId] = useState<string | null>(null);
  const [failedImages, setFailedImages] = useState<Set<string>>(new Set());

  const fetchReviews = useCallback(async () => {
    if (!currentUser) return;

    setLoading(true);
    try {
      const offset = (currentPage - 1) * ITEMS_PER_PAGE;
      const response = await getMyReviews({
        limit: ITEMS_PER_PAGE,
        offset,
      });

      setReviews(response.reviews);
      setTotal(response.total);
    } catch (error) {
      console.error("Failed to fetch reviews:", error);
      toast.error("리뷰 목록을 불러오지 못했습니다.");
    } finally {
      setLoading(false);
    }
  }, [currentUser, currentPage]);

  useEffect(() => {
    fetchReviews();
  }, [fetchReviews]);

  const handleDelete = useCallback(async (reviewId: string) => {
    try {
      await deleteReview(reviewId);
      toast.success("리뷰가 삭제되었습니다.");
      setDeletingReviewId(null);

      // 리뷰 목록 새로고침
      fetchReviews();
    } catch (error: any) {
      console.error("Failed to delete review:", error);
      toast.error(error.response?.data?.detail || "리뷰 삭제에 실패했습니다.");
    }
  }, [fetchReviews]);

  const handleEdit = useCallback((reviewId: string) => {
    // 인라인 수정 모드 활성화
    setEditingReviewId(reviewId);
  }, []);

  const handleCancelEdit = useCallback(() => {
    setEditingReviewId(null);
  }, []);

  const handleSaveEdit = useCallback(async (reviewId: string, data: any) => {
    try {
      await updateReview(reviewId, data);
      toast.success("리뷰가 수정되었습니다.");
      setEditingReviewId(null);

      // 리뷰 목록 새로고침
      fetchReviews();
    } catch (error: any) {
      console.error("Failed to update review:", error);
      toast.error(error.response?.data?.detail || "리뷰 수정에 실패했습니다.");
    }
  }, [fetchReviews]);

  const handleViewProduct = useCallback((productId: string) => {
    navigate(`/product/${productId}`);
  }, [navigate]);

  if (!currentUser) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 px-6 text-center">
        <h2 className="text-xl font-semibold text-gray-900">
          로그인이 필요합니다
        </h2>
        <p className="mt-1 text-sm text-gray-500">
          로그인하고 작성한 리뷰를 확인하세요.
        </p>
        <Button
          className="h-11 px-8 bg-gray-900 text-white hover:bg-black"
          onClick={() => navigate("/login")}
        >
          로그인하기
        </Button>
      </div>
    );
  }

  const totalPages = Math.ceil(total / ITEMS_PER_PAGE);

  return (
    <div className="min-h-screen bg-brand-main">
      <div className="mx-auto max-w-[1280px] px-6 py-10 md:px-8">
        {/* 헤더 */}
        <div className="mb-6 flex items-center gap-4">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate("/mypage")}
            className="gap-2"
          >
            <ChevronLeft className="h-4 w-4" />
            마이페이지로
          </Button>
        </div>

        <div className="mb-6">
          <h1 className="text-2xl font-semibold text-gray-900">내 리뷰</h1>
          <p className="mt-1 text-sm text-gray-600">
            작성한 리뷰를 확인하고 수정하거나 삭제할 수 있습니다.
          </p>
        </div>

        {/* 통계 카드 */}
        <Card className="border-gray-200 bg-brand-main p-6 mb-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500">총 작성 리뷰</p>
              <p className="mt-1 text-3xl font-bold text-gray-900">{total}개</p>
            </div>
            <div className="flex items-center gap-2 text-yellow-400">
              <Star className="h-8 w-8 fill-current" />
            </div>
          </div>
        </Card>

        {/* 리뷰 목록 */}
        {loading ? (
          <div className="space-y-4">
            {Array.from({ length: 3 }).map((_, i) => (
              <Card key={i} className="border-gray-200 p-6 animate-pulse">
                <div className="h-20 bg-gray-200 rounded"></div>
              </Card>
            ))}
          </div>
        ) : reviews.length === 0 ? (
          <Card className="border-gray-200 p-12 text-center">
            <Star className="mx-auto h-12 w-12 text-gray-300 mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 mb-2">
              작성한 리뷰가 없습니다
            </h3>
            <p className="text-sm text-gray-500 mb-6">
              구매하신 상품의 리뷰를 작성해보세요.
            </p>
            <Button
              onClick={() => navigate("/orders")}
              className="bg-gray-900 text-white hover:bg-black"
            >
              주문 내역 보기
            </Button>
          </Card>
        ) : (
          <>
            <div className="space-y-4">
              {reviews.map((review) => (
                <ReviewCard
                  key={review.reviewId}
                  review={review}
                  isEditing={editingReviewId === review.reviewId}
                  onEdit={handleEdit}
                  onCancelEdit={handleCancelEdit}
                  onSaveEdit={handleSaveEdit}
                  onDelete={(reviewId) => setDeletingReviewId(reviewId)}
                  onViewProduct={handleViewProduct}
                  failedImages={failedImages}
                  setFailedImages={setFailedImages}
                />
              ))}
            </div>

            {/* 페이지네이션 */}
            {totalPages > 1 && (
              <div className="mt-8 flex justify-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={currentPage === 1}
                  onClick={() => setCurrentPage(currentPage - 1)}
                >
                  이전
                </Button>

                <div className="flex items-center gap-2">
                  {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                    let pageNum: number;
                    if (totalPages <= 5) {
                      pageNum = i + 1;
                    } else if (currentPage <= 3) {
                      pageNum = i + 1;
                    } else if (currentPage >= totalPages - 2) {
                      pageNum = totalPages - 4 + i;
                    } else {
                      pageNum = currentPage - 2 + i;
                    }

                    return (
                      <Button
                        key={pageNum}
                        variant={currentPage === pageNum ? "default" : "outline"}
                        size="sm"
                        onClick={() => setCurrentPage(pageNum)}
                        className={
                          currentPage === pageNum
                            ? "bg-gray-900 text-white"
                            : ""
                        }
                      >
                        {pageNum}
                      </Button>
                    );
                  })}
                </div>

                <Button
                  variant="outline"
                  size="sm"
                  disabled={currentPage === totalPages}
                  onClick={() => setCurrentPage(currentPage + 1)}
                >
                  다음
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      {/* 삭제 확인 다이얼로그 */}
      <AlertDialog
        open={!!deletingReviewId}
        onOpenChange={(open) => !open && setDeletingReviewId(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>리뷰를 삭제하시겠습니까?</AlertDialogTitle>
            <AlertDialogDescription>
              이 작업은 되돌릴 수 없습니다. 삭제된 리뷰는 복구할 수 없습니다.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>취소</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => deletingReviewId && handleDelete(deletingReviewId)}
              className="bg-red-600 hover:bg-red-700"
            >
              삭제
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

interface ReviewCardProps {
  review: Review;
  isEditing: boolean;
  onEdit: (reviewId: string) => void;
  onCancelEdit: () => void;
  onSaveEdit: (reviewId: string, data: any) => void;
  onDelete: (reviewId: string) => void;
  onViewProduct: (productId: string) => void;
  failedImages: Set<string>;
  setFailedImages: React.Dispatch<React.SetStateAction<Set<string>>>;
}

function ReviewCard({
  review,
  isEditing,
  onEdit,
  onCancelEdit,
  onSaveEdit,
  onDelete,
  onViewProduct,
  failedImages,
  setFailedImages
}: ReviewCardProps) {
  const [rating, setRating] = useState(review.rating);
  const [hoverRating, setHoverRating] = useState(0);
  const [content, setContent] = useState(review.content ?? "");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // review가 변경되면 state 업데이트
  useEffect(() => {
    setRating(review.rating);
    setContent(review.content ?? "");
    setError(null);
  }, [review.reviewId, review.rating, review.content]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    // 유효성 검사
    if (rating === 0) {
      setError("평점을 선택해주세요.");
      return;
    }

    // 내용은 선택사항 (ReviewForm과 일관성 유지)
    if (content.trim().length > 1000) {
      setError("리뷰 내용은 최대 1000자까지 작성 가능합니다.");
      return;
    }

    try {
      setIsSubmitting(true);
      await onSaveEdit(review.reviewId, {
        rating,
        content: content.trim() || undefined,  // 빈 문자열은 undefined로 (ReviewForm과 일관성)
      });
    } catch (err: any) {
      setError(err.response?.data?.detail || "리뷰 수정에 실패했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };
  const formatDate = (dateString: string) => {
    const date = new Date(dateString);
    return date.toLocaleDateString("ko-KR", {
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  };

  // 수정 모드
  if (isEditing) {
    return (
      <Card className="border-blue-300 bg-blue-50 p-6">
        <form onSubmit={handleSubmit} className="space-y-4">
          {/* 헤더 */}
          <div className="flex items-start justify-between">
            <h3 className="text-lg font-semibold text-gray-900">리뷰 수정</h3>
          </div>

          {/* 상품 정보 */}
          <button
            type="button"
            onClick={() => onViewProduct(review.productId)}
            className="flex items-center gap-3 w-full p-3 rounded-lg bg-white border border-gray-200 hover:border-gray-300 transition text-left"
          >
            {review.productImage ? (
              <div className="w-12 h-12 rounded-lg border border-gray-200 overflow-hidden bg-gray-50 flex-shrink-0">
                <img
                  src={review.productImage}
                  alt={review.productName || "상품 이미지"}
                  className="w-full h-full object-cover"
                  onError={(e) => {
                    const target = e.target as HTMLImageElement;
                    target.style.display = "none";
                  }}
                />
              </div>
            ) : (
              <div className="w-12 h-12 rounded-lg border border-gray-200 bg-gray-100 flex items-center justify-center flex-shrink-0">
                <ImageIcon className="h-6 w-6 text-gray-400" />
              </div>
            )}
            <div className="flex-1 min-w-0">
              <p className="font-medium text-gray-900 line-clamp-1 text-sm">
                {review.productName || "알 수 없는 상품"}
              </p>
              {review.productPrice !== undefined && review.productPrice > 0 && (
                <p className="text-xs text-gray-600">
                  {review.productPrice.toLocaleString()}원
                </p>
              )}
            </div>
          </button>

          <Separator />

          {/* 평점 선택 (0.5 단위) */}
          <div className="space-y-2">
            <label className="block text-sm font-medium text-gray-700">
              평점 <span className="text-red-500">*</span>
            </label>
            <div className="flex items-center gap-1">
              {[1, 2, 3, 4, 5].map((star) => {
                const isFullStar = star <= Math.floor(hoverRating || rating);
                const isHalfStar = star === Math.ceil(hoverRating || rating) && (hoverRating || rating) % 1 !== 0;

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
                            <Star className="h-8 w-8 fill-yellow-400 text-yellow-400" />
                          </div>
                        </>
                      ) : (
                        // 전체별 또는 빈별
                        <Star
                          className={`h-8 w-8 ${
                            isFullStar
                              ? "fill-yellow-400 text-yellow-400"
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
              리뷰 내용 <span className="text-red-500">*</span>
            </label>
            <textarea
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="상품에 대한 솔직한 리뷰를 작성해주세요. (최소 10자, 최대 1000자)"
              className="min-h-[120px] w-full resize-none rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-gray-900 focus:outline-none focus:ring-1 focus:ring-gray-900"
              maxLength={1000}
            />
            <div className="flex justify-between text-xs text-gray-500">
              <span>최소 10자 이상 작성해주세요</span>
              <span>{content.length} / 1000</span>
            </div>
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
              className="flex-1 bg-gray-900 text-white hover:bg-gray-800"
            >
              {isSubmitting ? "수정 중..." : "수정 완료"}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={onCancelEdit}
              disabled={isSubmitting}
            >
              취소
            </Button>
          </div>
        </form>
      </Card>
    );
  }

  // 일반 보기 모드
  return (
    <Card className="border-gray-200 bg-brand-main p-6 hover:shadow-md transition">
      <div className="space-y-4">
        {/* 상품 정보 영역 */}
        <div className="flex items-start justify-between gap-4">
          <button
            onClick={() => onViewProduct(review.productId)}
            className="flex items-start gap-3 flex-1 hover:opacity-80 transition text-left"
          >
            {/* 상품 이미지 */}
            {review.productImage ? (
              <div className="w-16 h-16 rounded-lg border border-gray-200 overflow-hidden bg-gray-50 flex-shrink-0">
                <img
                  src={review.productImage}
                  alt={review.productName || "상품 이미지"}
                  className="w-full h-full object-cover"
                  onError={(e) => {
                    const target = e.target as HTMLImageElement;
                    target.style.display = "none";
                  }}
                />
              </div>
            ) : (
              <div className="w-16 h-16 rounded-lg border border-gray-200 bg-gray-100 flex items-center justify-center flex-shrink-0">
                <ImageIcon className="h-8 w-8 text-gray-400" />
              </div>
            )}

            {/* 상품 정보 */}
            <div className="flex-1 min-w-0">
              <h4 className="font-medium text-gray-900 line-clamp-2">
                {review.productName || "알 수 없는 상품"}
              </h4>
              {review.productPrice !== undefined && review.productPrice > 0 && (
                <p className="mt-1 text-sm text-gray-600">
                  {review.productPrice.toLocaleString()}원
                </p>
              )}
            </div>
          </button>

          {/* 액션 버튼 */}
          <div className="flex gap-2 flex-shrink-0">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onEdit(review.reviewId)}
              className="gap-1 text-gray-600 hover:text-gray-900"
            >
              <Edit2 className="h-4 w-4" />
              수정
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onDelete(review.reviewId)}
              className="gap-1 text-red-600 hover:text-red-700"
            >
              <Trash2 className="h-4 w-4" />
              삭제
            </Button>
          </div>
        </div>

        <Separator />

        {/* 별점 */}
        <div className="flex items-center gap-1">
          {Array.from({ length: 5 }).map((_, i) => (
            <Star
              key={i}
              className={`h-5 w-5 ${
                i < review.rating
                  ? "fill-yellow-400 text-yellow-400"
                  : "text-gray-300"
              }`}
            />
          ))}
          <span className="ml-2 text-sm text-gray-600">{review.rating}점</span>
        </div>

        {/* 리뷰 내용 */}
        {review.content && (
          <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-wrap">
            {review.content}
          </p>
        )}

        {/* 이미지 */}
        {review.images && review.images.length > 0 && (
          <div className="flex gap-2 flex-wrap">
            {review.images.map((image, index) => (
              <div
                key={index}
                className="relative w-20 h-20 rounded-lg border border-gray-200 overflow-hidden bg-gray-50"
              >
                {!failedImages.has(image) ? (
                  <img
                    src={image}
                    alt={`리뷰 이미지 ${index + 1}`}
                    className="w-full h-full object-cover"
                    onError={() => {
                      setFailedImages((prev) => new Set(prev).add(image));
                    }}
                  />
                ) : (
                  <div className="absolute inset-0 flex items-center justify-center">
                    <ImageIcon className="h-8 w-8 text-gray-400" />
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* 하단 정보 */}
        <div className="flex items-center justify-between text-xs text-gray-500">
          <div className="flex items-center gap-4">
            <span>작성일: {formatDate(review.createdAt)}</span>
            {review.updatedAt !== review.createdAt && (
              <span>수정일: {formatDate(review.updatedAt)}</span>
            )}
          </div>
          <span>도움됨 {review.helpful}명</span>
        </div>
      </div>
    </Card>
  );
}
