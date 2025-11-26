import { useState, useEffect } from "react";
import { ArrowLeft, Loader2, Star } from "lucide-react";
import { Button } from "../ui/button";
import { Card } from "../ui/card";
import { getProductReviews } from "../../api/reviews";
import type { Review } from "../../types";
import { toast } from "sonner";
import { ReviewDetailModal } from "./ReviewDetailModal";

interface SellerProduct {
  id: number;
  title: string;
  category1: string;
  numericPrice: number;
  stock: number;
}

interface ProductReviewsPageProps {
  product: SellerProduct;
  onBack: () => void;
}

export function ProductReviewsPage({
  product,
  onBack,
}: ProductReviewsPageProps) {
  const [reviews, setReviews] = useState<Review[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedReview, setSelectedReview] = useState<Review | null>(null);
  const [totalReviews, setTotalReviews] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);

  const pageSize = 10;

  // 리뷰 조회
  useEffect(() => {
    const fetchReviews = async () => {
      setIsLoading(true);
      try {
        const response = await getProductReviews(String(product.id), {
          limit: pageSize,
          offset: (currentPage - 1) * pageSize,
          sort: "recent",
        });
        setReviews(response.reviews);
        setTotalReviews(response.total);
      } catch (error) {
        console.error("리뷰 조회 오류:", error);
        toast.error("리뷰를 불러오지 못했습니다.");
        setReviews([]);
      } finally {
        setIsLoading(false);
      }
    };

    fetchReviews();
  }, [product.id, currentPage]);

  return (
    <div className="p-8">
      {/* 헤더 */}
      <div className="mb-6 flex items-center justify-between">
        <div>
          <div className="flex items-center gap-3 mb-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={onBack}
              className="hover:bg-orange-100">
              <ArrowLeft className="h-4 w-4 mr-2" />
              돌아가기
            </Button>
          </div>
          <h1 className="text-2xl font-bold text-gray-900">{product.title}</h1>
          <p className="text-sm text-gray-600 mt-1">
            {product.category1} • ₩{product.numericPrice.toLocaleString()}
          </p>
        </div>
        <div className="text-right">
          <p className="text-3xl font-bold text-brand-orange">
            {totalReviews}
          </p>
          <p className="text-sm text-gray-600">개의 리뷰</p>
        </div>
      </div>

      {/* 리뷰 목록 */}
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-gray-400" />
          </div>
        ) : reviews.length === 0 ? (
          <div className="flex h-64 items-center justify-center text-gray-500">
            아직 리뷰가 없습니다.
          </div>
        ) : (
          <div className="overflow-x-auto custom-scrollbar">
            <table className="w-full">
              <thead className="border-b border-gray-200 bg-gray-50">
                <tr>
                  <th className="px-6 py-3 text-left text-sm font-semibold text-gray-900 w-20">
                    별점
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-semibold text-gray-900 flex-1">
                    내용
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-semibold text-gray-900 w-24">
                    작성자
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-semibold text-gray-900 w-36">
                    작성일
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {reviews.map((review) => (
                  <tr
                    key={review.reviewId}
                    className="hover:bg-gray-50 cursor-pointer transition-colors"
                    onClick={() => setSelectedReview(review)}>
                    <td className="px-6 py-4 w-20">
                      <div className="flex items-center gap-1">
                        {Array.from({ length: 5 }).map((_, i) => (
                          <Star
                            key={i}
                            className={`h-4 w-4 ${
                              i < Math.floor(review.rating)
                                ? "fill-yellow-400 text-yellow-400"
                                : "text-gray-300"
                            }`}
                          />
                        ))}
                        <span className="ml-2 text-sm font-medium text-gray-900">
                          {review.rating}
                        </span>
                      </div>
                    </td>
                    <td className="px-6 py-4 flex-1 min-w-0">
                      <p className="line-clamp-2 text-sm text-gray-700 break-words">
                        {review.content}
                      </p>
                    </td>
                    <td className="px-6 py-4 w-24">
                      <span className="text-sm text-gray-600 truncate block">
                        {review.userName}
                      </span>
                    </td>
                    <td className="px-6 py-4 w-36">
                      <span className="text-sm text-gray-600">
                        {new Date(review.createdAt).toLocaleDateString("ko-KR")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* 페이지네이션 */}
        {!isLoading && reviews.length > 0 && (
          <div className="flex items-center justify-between border-t border-gray-200 px-6 py-4">
            <p className="text-sm text-gray-600">총 {totalReviews}개 리뷰</p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCurrentPage((prev) => Math.max(1, prev - 1))}
                disabled={currentPage === 1}>
                이전
              </Button>
              <span className="flex items-center text-sm font-medium text-gray-700">
                {currentPage} / {Math.ceil(totalReviews / pageSize)}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCurrentPage((prev) => prev + 1)}
                disabled={currentPage * pageSize >= totalReviews}>
                다음
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* 리뷰 상세 모달 */}
      {selectedReview && (
        <ReviewDetailModal
          review={selectedReview}
          onClose={() => setSelectedReview(null)}
        />
      )}
    </div>
  );
}
