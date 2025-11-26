import axios from "axios";
import type {
  Review,
  ReviewCreateRequest,
  ReviewUpdateRequest,
  ReviewListResponse,
  HelpfulResponse,
} from "../types";

const API_BASE_URL = (import.meta.env.VITE_API_URL as string) || "";

/**
 * 리뷰 작성
 */
export async function createReview(
  productId: string,
  data: ReviewCreateRequest
): Promise<Review> {
  const response = await axios.post<Review>(
    `${API_BASE_URL}/api/products/${productId}/reviews`,
    data,
    { withCredentials: true }
  );
  return response.data;
}

/**
 * 상품별 리뷰 조회
 */
export async function getProductReviews(
  productId: string,
  params?: {
    limit?: number;
    offset?: number;
    sort?: "recent" | "rating_high" | "rating_low" | "helpful";
    topic?: string;
    include_ids?: string;  // 우선 포함할 리뷰 ID 목록 (쉼표 구분)
  }
): Promise<ReviewListResponse> {
  const response = await axios.get<ReviewListResponse>(
    `${API_BASE_URL}/api/products/${productId}/reviews`,
    {
      params,
      withCredentials: true,
    }
  );
  return response.data;
}

/**
 * 리뷰 수정
 */
export async function updateReview(
  reviewId: string,
  data: ReviewUpdateRequest
): Promise<Review> {
  const response = await axios.put<Review>(
    `${API_BASE_URL}/api/reviews/${reviewId}`,
    data,
    { withCredentials: true }
  );
  return response.data;
}

/**
 * 리뷰 삭제
 */
export async function deleteReview(reviewId: string): Promise<{ success: boolean; message: string }> {
  const response = await axios.delete(
    `${API_BASE_URL}/api/reviews/${reviewId}`,
    { withCredentials: true }
  );
  return response.data;
}

/**
 * 도움됨 토글
 */
export async function toggleHelpful(reviewId: string): Promise<HelpfulResponse> {
  const response = await axios.post<HelpfulResponse>(
    `${API_BASE_URL}/api/reviews/${reviewId}/helpful`,
    {},
    { withCredentials: true }
  );
  return response.data;
}

/**
 * 내가 쓴 리뷰 목록 조회
 */
export async function getMyReviews(params?: {
  limit?: number;
  offset?: number;
}): Promise<ReviewListResponse> {
  const response = await axios.get<ReviewListResponse>(
    `${API_BASE_URL}/api/users/me/reviews`,
    {
      params,
      withCredentials: true,
    }
  );
  return response.data;
}

/**
 * 리뷰 이미지 업로드
 */
export async function uploadReviewImage(file: File): Promise<{ success: boolean; url: string; filename: string }> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await axios.post<{ success: boolean; url: string; filename: string }>(
    `${API_BASE_URL}/api/upload/review-image`,
    formData,
    {
      headers: {
        "Content-Type": "multipart/form-data",
      },
      withCredentials: true,
    }
  );
  return response.data;
}

/**
 * 리뷰 요약 조회 (AI 요약, 캐싱됨)
 */
export interface ReviewSummaryResponse {
  productId: string;
  summary: string;
  averageRating: number;
  totalReviews: number;
  generatedAt: string;
}

export async function getReviewSummary(productId: string): Promise<ReviewSummaryResponse> {
  const response = await axios.get<ReviewSummaryResponse>(
    `${API_BASE_URL}/api/products/${productId}/review-summary`,
    { withCredentials: true }
  );
  return response.data;
}
