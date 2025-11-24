import { useState, useEffect, useMemo, useRef } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  Heart,
  Minus,
  Plus,
  RotateCcw,
  Share2,
  Shield,
  Star,
  Truck,
  Loader2,
} from "lucide-react";
import { toast } from "sonner";
import { useAppState } from "../context/app-state";
import type { Product, Review } from "../types";
import { ImageWithFallback } from "./figma/ImageWithFallback";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Separator } from "./ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./ui/tabs";
import { ReviewForm } from "./ReviewForm";
import { ReviewEditForm } from "./ReviewEditForm";
import {
  createReview,
  getProductReviews,
  toggleHelpful,
  updateReview,
  deleteReview,
} from "../api/reviews";

const API_URL = (import.meta.env.VITE_API_URL as string) || "";

const DEFAULT_COLOR = "기본";
const DEFAULT_SIZE = "기본";

const parseAmount = (value: unknown, fallback = 0) => {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string") {
    const numeric = Number(value.replace(/[^\d.-]/g, ""));
    return Number.isNaN(numeric) ? fallback : numeric;
  }
  return fallback;
};
// 숫자는 숫자로 문자도 숫자로 변경 시켜주는데 변경 불가능할 경우 기본값 0으로 반환

const MIN_CATEGORY_CONFIDENCE = 0.6;

type ReviewTagDefinition = {
  id: string;
  label: string;
  englishLabel: string;
  topicKeywords: string[];
  keywords: string[];
};

const REVIEW_TAGS: ReviewTagDefinition[] = [
  {
    id: "comfort",
    label: "편안함",
    englishLabel: "Comfort",
    topicKeywords: ["편안함", "착용감"],
    keywords: [
      "편하다",
      "발이 편해요",
      "쿠션감",
      "가볍다",
      "무게감 좋음",
      "부드럽다",
    ],
  },
  {
    id: "sizing",
    label: "사이즈/핏",
    englishLabel: "Sizing & Fit",
    topicKeywords: ["사이즈", "핏"],
    keywords: [
      "크다",
      "작다",
      "정사이즈",
      "타이트하다",
      "여유있다",
      "사이즈 딱 맞아요",
    ],
  },
  {
    id: "value",
    label: "가성비",
    englishLabel: "Value",
    topicKeywords: ["가성비", "가격"],
    keywords: ["가격 대비", "저렴하다", "비싸다", "가격이 아깝지 않음"],
  },
  {
    id: "quality",
    label: "품질/내구성",
    englishLabel: "Quality/Durability",
    topicKeywords: ["품질", "내구성"],
    keywords: ["튼튼하다", "마감 좋음", "내구성 좋음", "금방 망가짐", "불량"],
  },
  {
    id: "delivery",
    label: "배송/포장",
    englishLabel: "Delivery",
    topicKeywords: ["배송", "포장"],
    keywords: [
      "빠르게 배송",
      "배송 느림",
      "포장 꼼꼼함",
      "포장 상태 안 좋음",
      "파손",
    ],
  },
  {
    id: "service",
    label: "판매자 서비스",
    englishLabel: "Seller service",
    topicKeywords: ["서비스", "판매자"],
    keywords: ["응대", "친절", "불친절", "교환", "환불", "고객센터"],
  },
  {
    id: "description",
    label: "설명과 일치 여부",
    englishLabel: "Description accuracy",
    topicKeywords: ["설명", "정보"],
    keywords: ["설명과 같음", "사진과 다름", "상품 설명이 부족함", "기대 이하"],
  },
  {
    id: "functionality",
    label: "기능/성능",
    englishLabel: "Functionality",
    topicKeywords: ["기능", "성능"],
    keywords: [
      "밝기",
      "충전",
      "배터리",
      "설치",
      "모드",
      "전반적으로 잘 작동함",
    ],
  },
  {
    id: "design",
    label: "디자인",
    englishLabel: "Design",
    topicKeywords: ["디자인"],
    keywords: ["예쁘다", "색상", "스타일", "심플", "모양", "컬러 조합"],
  },
  {
    id: "material",
    label: "재질",
    englishLabel: "Material",
    topicKeywords: ["재질", "소재"],
    keywords: ["부드러운 재질", "두꺼움", "얇음", "촉감", "재질이 싸구려 느낌"],
  },
];

const normalizeText = (value?: string) => {
  if (typeof value !== "string") {
    return "";
  }
  return value.trim().toLowerCase();
};

const doesReviewMatchTag = (review: Review, tag: ReviewTagDefinition) => {
  if (!review.categories) {
    return false;
  }

  const confidenceRaw =
    typeof review.categories.confidence === "number"
      ? review.categories.confidence
      : Number(review.categories.confidence ?? 1);
  const confidence = Number.isFinite(confidenceRaw) ? confidenceRaw : 1;

  if (confidence < MIN_CATEGORY_CONFIDENCE) {
    return false;
  }

  const topics = review.categories.topics ?? [];
  const aspects = review.categories.aspects ?? {};
  const aspectKeys = Object.keys(aspects);
  const aspectKeywords = Object.values(aspects).flatMap(
    (aspect) => aspect?.keywords ?? []
  );

  const normalizedTopicSources = [...topics, ...aspectKeys]
    .map(normalizeText)
    .filter(Boolean);
  const normalizedAspectKeywords = aspectKeywords
    .map(normalizeText)
    .filter(Boolean);
  const normalizedContent = normalizeText(review.content);
  const normalizedTagTopics = tag.topicKeywords
    .map(normalizeText)
    .filter(Boolean);
  const normalizedTagKeywords = tag.keywords.map(normalizeText).filter(Boolean);

  const topicMatched = normalizedTagTopics.some((keyword) =>
    normalizedTopicSources.some((source) => source.includes(keyword))
  );
  const keywordMatched = normalizedTagKeywords.some((keyword) => {
    const aspectMatch = normalizedAspectKeywords.some((value) =>
      value.includes(keyword)
    );
    const contentMatch =
      normalizedContent.length > 0 && normalizedContent.includes(keyword);
    return aspectMatch || contentMatch;
  });

  return topicMatched || keywordMatched;
};

const normalizerProdectDtail = (raw: unknown): Product => {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const candidate = (raw as any)?.product ?? raw ?? {};
  // 원본 데이터 추출

  const images: string[] =
    Array.isArray(candidate.images) && candidate.images.length > 0
      ? candidate.images.map((item: unknown) => String(item))
      : candidate.image
      ? [String(candidate.image)]
      : [];
  // 이미지 배열 처리

  const colors: string[] = Array.isArray(candidate.colors)
    ? candidate.colors.map((item: unknown) => String(item))
    : [];
  // 색상 처리

  const sizes: string[] = Array.isArray(candidate.sizes)
    ? candidate.sizes.map((item: unknown) => String(item))
    : [];
  // 사이즈 처리

  const detailImages: string[] = Array.isArray(candidate.detailImages)
    ? candidate.detailImages.map((item: unknown) => String(item))
    : Array.isArray(candidate.detail_img)
    ? candidate.detail_img.map((item: unknown) => String(item))
    : [];
  // 상세 이미지 배열 처리

  const price = parseAmount(
    candidate.price ?? candidate.numericPrice ?? candidate.lprice,
    0
  );
  // 가격 처리

  const originalPrice = parseAmount(
    candidate.originalPrice ?? candidate.hprice,
    0
  );
  // 가격 처리

  const ratingRaw = candidate.rating ?? candidate.score ?? 0;
  const rating =
    typeof ratingRaw === "number"
      ? ratingRaw
      : parseFloat(String(ratingRaw)) || 0;
  // 평점 처리

  const reviewCountRaw = candidate.reviewCount ?? candidate.commentCount ?? 0;
  const reviewCount =
    typeof reviewCountRaw === "number"
      ? reviewCountRaw
      : parseInt(String(reviewCountRaw).replace(/[^\d]/g, ""), 10) || 0;
  // 리뷰 수 처리

  const stock = parseAmount(candidate.stock, 0);

  return {
    id: String(candidate.id ?? candidate._id ?? ""),
    name: candidate.name ?? candidate.title ?? "",
    price,
    originalPrice: originalPrice > 0 ? originalPrice : undefined,
    image: images[0] ?? "",
    category: candidate.category ?? candidate.category1 ?? "기타",
    brand: candidate.brand ?? candidate.maker ?? "",
    rating,
    reviewCount,
    description: candidate.description ?? candidate.summary ?? "",
    images,
    colors,
    sizes,
    stock,
    createdAt:
      candidate.createdAt ??
      candidate.updated_at ??
      candidate.created_at ??
      undefined,
    detailImages,
  };
};
// 데이터를 일관된 형태로 통일(의류의 사이즈는 다른 물품에 해당x)

export function ProductDetailPage() {
  const navigate = useNavigate();
  const { productId } = useParams<{ productId: string }>();
  const [searchParams] = useSearchParams();
  const {
    addToCart,
    currentUser,
    setSelectedCategory,
    setSearchQuery,
    wishlistMap,
    addToWishlist,
    removeFromWishlist,
  } = useAppState();

  const [product, setProduct] = useState<Product | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [selectedColor, setSelectedColor] = useState(DEFAULT_COLOR);
  const [selectedSize, setSelectedSize] = useState(DEFAULT_SIZE);
  const [activeImage, setActiveImage] = useState(0);
  const [wishlistLoading, setWishlistLoading] = useState(false);

  // 리뷰 관련 state
  const [showReviewForm, setShowReviewForm] = useState(false);
  const [reviewsData, setReviewsData] = useState<Review[]>([]);
  const [editingReviewId, setEditingReviewId] = useState<string | null>(null);
  const [selectedReviewTag, setSelectedReviewTag] = useState<string | null>(
    null
  );

  // 리뷰 카테고리 스크롤 ref
  const categoryScrollRef = useRef<HTMLDivElement>(null);

  const scrollCategory = (direction: "left" | "right") => {
    if (!categoryScrollRef.current) return;
    const scrollAmount = 200;
    categoryScrollRef.current.scrollBy({
      left: direction === "left" ? -scrollAmount : scrollAmount,
      behavior: "smooth",
    });
  };

  // URL 파라미터에서 탭 및 리뷰 하이라이트 정보 읽기
  const defaultTab = searchParams.get("tab") || "description";
  const highlightReviewIds =
    searchParams.get("reviewIds")?.split(",").filter(Boolean) || [];
  const highlightKeywords =
    searchParams.get("keywords")?.split(",").filter(Boolean) || [];

  // 디버깅 로그
  console.log("[ProductDetail] 🔍 URL 파라미터:", {
    tab: defaultTab,
    reviewIds: highlightReviewIds,
    keywords: highlightKeywords,
  });

  // 하이라이트할 리뷰 ID 세트
  const [highlightedReviews, setHighlightedReviews] = useState<Set<string>>(
    new Set()
  );

  // 리뷰 정렬 옵션 (AI 질문이 있으면 AI 관련순, 없으면 평점 높은순)
  const [reviewSortOption, setReviewSortOption] = useState<string>(
    highlightReviewIds.length > 0 ? "ai" : "rating_high"
  );

  // ✅ Context의 wishlistMap에서 직접 읽기
  const isWishlisted = productId ? wishlistMap[productId] ?? false : false;

  const { tagCounts, reviewTagMap } = useMemo(() => {
    const counts: Record<string, number> = {};
    const map: Record<string, string[]> = {};

    // AI가 실제로 분석한 topics만 수집
    reviewsData.forEach((review: Review) => {
      // categories가 없거나 신뢰도가 낮으면 제외
      if (!review.categories) {
        return;
      }

      const confidenceRaw =
        typeof review.categories.confidence === "number"
          ? review.categories.confidence
          : Number(review.categories.confidence ?? 1);
      const confidence = Number.isFinite(confidenceRaw) ? confidenceRaw : 1;

      if (confidence < MIN_CATEGORY_CONFIDENCE) {
        return;
      }

      const topics = review.categories.topics ?? [];

      if (topics.length === 0) {
        return;
      }

      // 리뷰 ID -> topics 배열 매핑
      map[review.reviewId] = topics;

      // 각 topic별 카운트 증가
      topics.forEach((topic: string) => {
        counts[topic] = (counts[topic] ?? 0) + 1;
      });
    });

    // count > 0인 topic만 반환 (리뷰 개수 내림차순 정렬)
    const sortedTopics = Object.keys(counts).sort((a: string, b: string) => {
      const countDiff = counts[b] - counts[a]; // 개수 많은 순
      if (countDiff !== 0) return countDiff;
      return a.localeCompare(b, 'ko'); // 개수 같으면 가나다순
    });

    return {
      tagCounts: sortedTopics.map((topic: string) => ({
        id: topic,
        label: topic,
        count: counts[topic],
      })),
      reviewTagMap: map,
    };
  }, [reviewsData]);

  const selectedTagLabel = useMemo(() => {
    if (!selectedReviewTag) {
      return null;
    }
    const found = tagCounts.find((tag) => tag.id === selectedReviewTag);
    return found ? found.label : null;
  }, [tagCounts, selectedReviewTag]);

  // 리뷰 정렬 (하이라이트 우선 + 사용자 선택 옵션)
  const sortedReviews = useMemo(() => {
    if (!reviewsData || reviewsData.length === 0) return [];

    const filteredByTag = selectedReviewTag
      ? reviewsData.filter((review) =>
          reviewTagMap[review.reviewId]?.includes(selectedReviewTag)
        )
      : reviewsData;

    if (filteredByTag.length === 0) {
      return [];
    }

    // 하이라이트된 리뷰 ID Set (URL 파라미터 + state 기반)
    const highlightSet = new Set([
      ...highlightReviewIds,
      ...Array.from(highlightedReviews),
    ]);

    const highlighted = filteredByTag.filter((r) =>
      highlightSet.has(r.reviewId)
    );
    const normal = filteredByTag.filter((r) => !highlightSet.has(r.reviewId));

    const sortFunction = (a: any, b: any) => {
      switch (reviewSortOption) {
        case "rating_high":
          return (b.rating || 0) - (a.rating || 0);
        case "rating_low":
          return (a.rating || 0) - (b.rating || 0);
        case "newest":
          return (b.date || "").localeCompare(a.date || "");
        case "helpful":
          return (b.helpful || 0) - (a.helpful || 0);
        case "ai":
          // AI 관련 정렬(reviewIds 배열 순서) 처리
          const indexA = highlightReviewIds.indexOf(a.reviewId);
          const indexB = highlightReviewIds.indexOf(b.reviewId);
          // 둘 다 하이라이트된 경우 순서대로 정렬
          if (indexA !== -1 && indexB !== -1) {
            return indexA - indexB;
          }
          return 0;
        default:
          return 0;
      }
    };

    // 하이라이트된 리뷰를 먼저 정렬
    const sortedHighlighted = [...highlighted].sort(sortFunction);
    const sortedNormal = [...normal].sort(sortFunction);

    // 하이라이트된 리뷰를 앞에 붙여서 반환
    return [...sortedHighlighted, ...sortedNormal];
  }, [
    reviewsData,
    highlightedReviews,
    highlightReviewIds,
    reviewSortOption,
    selectedReviewTag,
    reviewTagMap,
  ]);

  const ratingSummary = useMemo(() => {
    const ratingLabels: Record<string, string> = {
      "5": "최고",
      "4": "좋음",
      "3": "보통",
      "2": "별로",
      "1": "나쁨",
    };
    const counts: Record<string, number> = {
      "5": 0,
      "4": 0,
      "3": 0,
      "2": 0,
      "1": 0,
    };

    reviewsData.forEach((review) => {
      const clamped = Math.max(1, Math.min(5, Math.round(review.rating)));
      const key = String(clamped);
      counts[key] = (counts[key] ?? 0) + 1;
    });

    const total = reviewsData.length;
    const distribution = [5, 4, 3, 2, 1].map((score) => {
      const key = String(score);
      const count = counts[key] ?? 0;
      const percentage = total > 0 ? Math.round((count / total) * 100) : 0;
      return {
        score,
        label: ratingLabels[key],
        count,
        percentage,
      };
    });

    return { total, distribution };
  }, [reviewsData]);

  // URL 파라미터에서 리뷰 하이라이트 정보 초기화
  useEffect(() => {
    if (highlightReviewIds.length > 0) {
      setHighlightedReviews(new Set(highlightReviewIds));

      // AI 질문으로 하이라이트된 경우 자동으로 AI 관련순으로 변경
      setReviewSortOption("ai");

      // 첫 번째 하이라이트 리뷰로 스크롤 (리뷰 탭이 열린 후)
      setTimeout(() => {
        const firstReview = document.getElementById(
          `review-${highlightReviewIds[0]}`
        );
        firstReview?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 500);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [highlightReviewIds.join(",")]); // 리뷰 ID 목록이 변경될 때만 실행

  useEffect(() => {
    const controller = new AbortController();

    if (!productId) {
      setProduct(null);
      setError("잘못된 상품 주소입니다.");
      setLoading(false);
      return () => controller.abort();
    }

    setLoading(true);
    setError(null);
    setProduct(null);

    const loadProduct = async () => {
      try {
        const response = await fetch(`${API_URL}/api/products/${productId}`, {
          signal: controller.signal,
          credentials: "include",
        });
        if (!response.ok) {
          throw new Error(
            `상품을 불러오지 못했습니다. (HTTP ${response.status})`
          );
        }

        const data = await response.json();
        const normalized = normalizerProdectDtail(data);

        if (!normalized.id) {
          throw new Error("상품 ID가 없는 응답입니다.");
        }

        setProduct(normalized);
        // ✅ wishlist는 Context의 wishlistMap에서 자동으로 관리됨
      } catch (err) {
        if (controller.signal.aborted) {
          return;
        }
        const message =
          err instanceof Error
            ? err.message
            : "알 수 없는 오류가 발생했습니다.";
        setError(message);
        setProduct(null);
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    };

    void loadProduct();

    return () => controller.abort();
  }, [productId]);

  useEffect(() => {
    if (!product) {
      return;
    }
    setQuantity(1);
    setActiveImage(0);
    setSelectedColor(product.colors?.[0] ?? DEFAULT_COLOR);
    setSelectedSize(product.sizes?.[0] ?? DEFAULT_SIZE);
  }, [product]);

  // 리뷰 데이터 로드
  useEffect(() => {
    if (!productId) {
      return;
    }

    const loadReviews = async () => {
      try {
        const response = await getProductReviews(productId);
        setReviewsData(response.reviews);
      } catch (err) {
        console.error("[ProductDetail] 리뷰 로드 실패:", err);
        setReviewsData([]);
      }
    };

    void loadReviews();
  }, [productId]);

  useEffect(() => {
    setSelectedReviewTag(null);
  }, [productId]);

  useEffect(() => {
    if (!product?.id || !currentUser) {
      return;
    }

    const controller = new AbortController();

    const updateRecentlyViewed = async () => {
      try {
        // Redis에 상품 ID 저장 (최대 10개는 백엔드에서 관리)
        await fetch(`${API_URL}/api/users/recently-viewed`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          credentials: "include",
          body: JSON.stringify({ productId: product.id }),
          signal: controller.signal,
        });
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        console.error("[ProductDetail] 최근 본 상품 저장 실패:", error);
      }
    };

    void updateRecentlyViewed();

    return () => {
      controller.abort();
    };
  }, [product?.id, currentUser, product]);

  const handleCategoryClick = () => {
    if (product?.category) {
      setSelectedCategory(product.category);
      setSearchQuery("");
      navigate("/products");
    }
  };

  const handleReviewTagClick = (tagId: string) => {
    setSelectedReviewTag((prev) => (prev === tagId ? null : tagId));
  };

  const handleAddToCart = () => {
    if (!product) {
      toast.error("상품 정보를 불러오지 못했어요.");
      return;
    }

    addToCart({
      productId: product.id,
      product,
      quantity,
      selectedColor: product.colors?.length ? selectedColor : undefined,
      selectedSize: product.sizes?.length ? selectedSize : undefined,
      priceSnapshot: product.price,
      nameSnapshot: product.name,
      imageSnapshot: product.image ?? product.images?.[0],
    });

    toast.success("장바구니에 상품이 추가되었습니다.", {
      action: {
        label: "장바구니 보기",
        onClick: () => navigate("/cart"),
      },
    });
  };

  const handleBuyNow = () => {
    if (!product) {
      toast.error("상품 정보를 불러오지 못했어요.");
      return;
    }

    if (!currentUser) {
      toast.error("로그인 후 구매하실 수 있어요.");
      navigate("/login");
      return;
    }

    handleAddToCart();
    navigate("/cart");
  };

  // 리뷰 작성 핸들러
  const handleReviewSubmit = async (data: any) => {
    if (!productId) return;

    try {
      const newReview = await createReview(productId, data);
      toast.success("리뷰가 작성되었습니다!");
      setShowReviewForm(false);

      // Optimistic update: 새 리뷰를 목록 맨 앞에 추가
      const updatedReviews = [newReview, ...reviewsData];
      setReviewsData(updatedReviews);

      // 상품 평점 재계산
      if (product) {
        const newAvgRating =
          updatedReviews.length > 0
            ? updatedReviews.reduce((sum, r) => sum + r.rating, 0) /
              updatedReviews.length
            : 0;
        setProduct({
          ...product,
          rating: newAvgRating,
          reviewCount: updatedReviews.length,
        });
      }
    } catch (err: any) {
      // 에러는 ReviewForm에서 처리
      throw err;
    }
  };

  // 도움됨 토글 핸들러
  const handleHelpfulToggle = async (reviewId: string) => {
    if (!currentUser) {
      toast.error("로그인 후 이용하실 수 있습니다.");
      return;
    }

    try {
      const result = await toggleHelpful(reviewId);

      // 리뷰 목록 업데이트
      const updatedReviews = reviewsData.map((r) =>
        r.reviewId === reviewId
          ? { ...r, helpful: result.helpful, isHelpful: result.isHelpful }
          : r
      );
      setReviewsData(updatedReviews);

      toast.success(
        result.isHelpful
          ? "도움이 되었다고 표시했습니다!"
          : "도움 표시를 취소했습니다."
      );
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "오류가 발생했습니다.");
    }
  };

  // 리뷰 수정 핸들러
  const handleReviewUpdate = async (reviewId: string, data: any) => {
    try {
      await updateReview(reviewId, data);
      toast.success("리뷰가 수정되었습니다!");
      setEditingReviewId(null);

      // Optimistic update: 수정된 리뷰만 업데이트
      const updatedReviews = reviewsData.map((r) =>
        r.reviewId === reviewId
          ? { ...r, ...data, updatedAt: new Date().toISOString() }
          : r
      );
      setReviewsData(updatedReviews);

      // 상품 평점 재계산
      if (product) {
        const newAvgRating =
          updatedReviews.length > 0
            ? updatedReviews.reduce((sum, r) => sum + r.rating, 0) /
              updatedReviews.length
            : 0;
        setProduct({
          ...product,
          rating: newAvgRating,
        });
      }
    } catch (err: any) {
      throw err;
    }
  };

  // 리뷰 삭제 핸들러
  const handleReviewDelete = async (reviewId: string) => {
    if (!confirm("정말로 이 리뷰를 삭제하시겠습니까?")) {
      return;
    }

    try {
      await deleteReview(reviewId);
      toast.success("리뷰가 삭제되었습니다.");

      // 리뷰 목록 새로고침
      if (productId) {
        const updatedReviews = await getProductReviews(productId);
        setReviewsData(updatedReviews.reviews);

        // 상품 평점 업데이트
        if (product) {
          setProduct({
            ...product,
            rating:
              updatedReviews.reviews.length > 0
                ? updatedReviews.reviews.reduce((sum, r) => sum + r.rating, 0) /
                  updatedReviews.reviews.length
                : 0,
          });
        }
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "리뷰 삭제에 실패했습니다.");
    }
  };

  let content: JSX.Element;

  if (!productId) {
    content = (
      <Card className="border-gray-200 p-8 text-center text-sm text-gray-600">
        잘못된 상품 주소입니다. 목록으로 돌아가 주세요.
      </Card>
    );
  } else if (loading) {
    content = (
      <div className="flex h-[420px] flex-col items-center justify-center gap-3 text-sm text-gray-500">
        <Loader2 className="h-6 w-6 animate-spin" />
        <span>상품 정보를 불러오는 중입니다…</span>
      </div>
    );
  } else if (error) {
    content = (
      <Card className="border-gray-200 p-8 text-center text-sm text-red-500">
        상품 정보를 불러오지 못했어요.
        <br />
        {error}
      </Card>
    );
  } else if (!product) {
    content = (
      <Card className="border-gray-200 p-8 text-center text-sm text-gray-600">
        상품 정보를 찾을 수 없습니다.
      </Card>
    );
  } else {
    content = (
      <>
        <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-gray-500">
          <button type="button" onClick={() => navigate("/")}>
            홈
          </button>
          <span>/</span>
          <button type="button" onClick={handleCategoryClick}>
            {product.category}
          </button>
          <span>/</span>
          <span className="text-gray-900">{product.name}</span>
        </div>

        <div className="grid gap-8 md:grid-cols-2">
          <div>
            <div className="overflow-hidden border border-gray-200">
              <ImageWithFallback
                src={product.images?.[activeImage] ?? ""}
                alt={product.name}
                className="h-[420px] w-full object-cover"
              />
            </div>
            <div className="mt-3 grid grid-cols-4 gap-2">
              {product.images?.map((image, index) => (
                <button
                  key={`${image}-${index}`}
                  type="button"
                  onClick={() => setActiveImage(index)}
                  className={`border ${
                    activeImage === index
                      ? "border-gray-900"
                      : "border-gray-200"
                  }`}>
                  <ImageWithFallback
                    src={image}
                    alt={`${product.name} ${index + 1}`}
                    className="h-20 w-full object-cover"
                  />
                </button>
              ))}
            </div>
          </div>

          <Card className="space-y-6 border-gray-200 p-6">
            <div className="space-y-3">
              <Badge className="bg-gray-100 text-gray-700">
                {product.brand}
              </Badge>
              <h1 className="text-2xl font-semibold text-gray-900">
                {product.name}
              </h1>
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <Star className="h-4 w-4 fill-gray-900 text-gray-900" />
                <span>{product.rating.toFixed(1)}</span>
                <span className="text-gray-400">
                  ({product.reviewCount.toLocaleString()} reviews)
                </span>
              </div>
            </div>

            <div className="space-y-2">
              <div className="text-3xl font-semibold text-gray-900">
                ₩{product.price.toLocaleString()}
              </div>
              {product.originalPrice && (
                <div className="text-sm text-gray-400 line-through">
                  ₩{product.originalPrice.toLocaleString()}
                </div>
              )}
            </div>

            <p className="text-sm text-gray-600">{product.description}</p>

            {product.colors && product.colors.length > 0 && (
              <div className="space-y-2">
                <div className="text-sm font-medium text-gray-700">색상</div>
                <div className="flex flex-wrap gap-2">
                  {product.colors.map((color) => (
                    <Button
                      key={color}
                      type="button"
                      variant={selectedColor === color ? "default" : "outline"}
                      onClick={() => setSelectedColor(color)}
                      className="h-9">
                      {color}
                    </Button>
                  ))}
                </div>
              </div>
            )}

            {product.sizes && product.sizes.length > 0 && (
              <div className="space-y-2">
                <div className="text-sm font-medium text-gray-700">사이즈</div>
                <div className="flex flex-wrap gap-2">
                  {product.sizes.map((size) => (
                    <Button
                      key={size}
                      type="button"
                      variant={selectedSize === size ? "default" : "outline"}
                      onClick={() => setSelectedSize(size)}
                      className="h-9">
                      {size}
                    </Button>
                  ))}
                </div>
              </div>
            )}

            <div className="flex items-center gap-4">
              <div className="flex items-center rounded border border-gray-200 bg-brand-button_white">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => setQuantity((prev) => Math.max(1, prev - 1))}>
                  <Minus className="h-4 w-4" />
                </Button>
                <span className="w-10 text-center">{quantity}</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => setQuantity((prev) => prev + 1)}>
                  <Plus className="h-4 w-4" />
                </Button>
              </div>

              <Button
                type="button"
                variant="outline"
                onClick={async () => {
                  if (!currentUser) {
                    toast.error("로그인 후 이용하실 수 있어요.");
                    navigate("/login");
                    return;
                  }

                  if (!product) return;

                  setWishlistLoading(true);
                  try {
                    // ✅ Context 함수 사용 (wishlistMap 자동 업데이트)
                    if (isWishlisted) {
                      await removeFromWishlist(product.id);
                      toast.success("찜 목록에서 제거되었습니다.");
                    } else {
                      await addToWishlist(product.id);
                      toast.success("찜 목록에 추가되었습니다.");
                    }
                  } catch (error) {
                    const message =
                      error instanceof Error
                        ? error.message
                        : "오류가 발생했습니다.";
                    toast.error(message);
                  } finally {
                    setWishlistLoading(false);
                  }
                }}
                disabled={wishlistLoading}
                className="gap-2 bg-brand-button_white !border-gray-200">
                <Heart
                  className={`h-4 w-4 ${
                    isWishlisted ? "fill-gray-900 text-gray-900" : ""
                  }`}
                />
                {isWishlisted ? "찜 완료" : "찜하기"}
              </Button>

              <Button
                type="button"
                variant="outline"
                onClick={() => toast.info("공유 기능을 준비 중입니다.")}
                className="gap-2 bg-brand-button_white !border-gray-200">
                <Share2 className="h-4 w-4" />
                공유
              </Button>
            </div>

            <div className="space-y-3">
              <Button
                type="button"
                className="h-11 w-full bg-gray-900 text-white hover:bg-black"
                onClick={handleAddToCart}>
                장바구니에 담기
              </Button>
              <Button
                type="button"
                variant="outline"
                className="h-11 w-full bg-brand-button_white !border-gray-200"
                onClick={handleBuyNow}>
                바로 구매하기
              </Button>
            </div>

            <div className="grid gap-3 rounded border !border-gray-200 bg-gray-50 p-4 text-sm text-gray-600">
              <div className="flex items-center gap-2">
                <Truck className="h-4 w-4 text-gray-400" />
                <span>무료 배송 (₩50,000 이상 구매 시)</span>
              </div>
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-gray-400" />
                <span>보증 서비스를 통해 안심하고 구매하세요.</span>
              </div>
              <div className="flex items-center gap-2">
                <RotateCcw className="h-4 w-4 text-gray-400" />
                <span>수령 후 7일 이내 무료 반품 가능합니다.</span>
              </div>
            </div>
          </Card>
        </div>

        <Tabs defaultValue={defaultTab} className="mt-10">
          <TabsList>
            <TabsTrigger
              value="description"
              className="data-[state=active]:bg-brand-button_white">
              상세 정보
            </TabsTrigger>
            <TabsTrigger
              value="reviews"
              className="data-[state=active]:bg-brand-button_white">
              리뷰
            </TabsTrigger>
            <TabsTrigger
              value="shipping"
              className="data-[state=active]:bg-brand-button_white">
              배송/반품 안내
            </TabsTrigger>
          </TabsList>
          <TabsContent
            value="description"
            className="mt-6 space-y-4 text-sm text-gray-600">
            {product.detailImages && product.detailImages.length > 0 && (
              <div className="mb-6 space-y-4">
                {product.detailImages.map((detailImg, index) => (
                  <ImageWithFallback
                    key={`detail-${index}`}
                    src={detailImg}
                    alt={`${product.name} 상세 이미지 ${index + 1}`}
                    className="w-full"
                  />
                ))}
              </div>
            )}
            <p>{product.description}</p>
            {(!product.detailImages || product.detailImages.length === 0) && (
              <p>
                린넨과 코튼 혼방 소재로 제작되어 통기성이 좋고 가볍습니다.
                손세탁 또는 드라이클리닝을 권장합니다.
              </p>
            )}
          </TabsContent>
          <TabsContent value="reviews" className="mt-6">
            <div className="flex flex-col gap-6 lg:flex-row">
              <aside className="w-full space-y-4 lg:w-[280px] lg:flex-shrink-0 lg:sticky lg:top-24 lg:self-start">
                <Card className="border-gray-200 p-6 bg-[#f7f9fa] space-y-5">
                  <div>
                    <div className="text-sm font-medium text-gray-500">
                      전체 평점
                    </div>
                    <div className="mt-3 flex items-center justify-between gap-3">
                      <div>
                        <div className="text-4xl font-bold text-gray-900">
                          {product.rating.toFixed(1)}
                        </div>
                        <div className="mt-1 text-sm text-gray-500">
                          총 {ratingSummary.total}개 리뷰
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        {[...Array(5)].map((_, i) => (
                          <Star
                            key={i}
                            className={`h-5 w-5 ${
                              i < Math.round(product.rating)
                                ? "fill-brand-orange text-brand-orange"
                                : "text-gray-300"
                            }`}
                          />
                        ))}
                      </div>
                    </div>
                  </div>
                  <Separator />
                  <div className="space-y-3">
                    {ratingSummary.distribution.map((item) => (
                      <div
                        key={item.score}
                        className="flex items-center gap-3 text-sm text-gray-700">
                        <span className="w-10">{item.label}</span>
                        <div className="flex-1 h-2 rounded-full bg-gray-100 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-brand-orange"
                            style={{ width: `${item.percentage}%` }}
                          />
                        </div>
                        <span className="w-12 text-right">
                          {item.percentage}%
                        </span>
                      </div>
                    ))}
                  </div>
                  <p className="text-xs text-gray-500">
                    동일한 상품에 대해 작성된 리뷰로, 판매자는 다를 수 있습니다.
                  </p>
                </Card>
              </aside>

              <div className="flex-1 min-w-0 space-y-6">
                {/* 리뷰 작성 폼 */}
                {showReviewForm && productId && (
                  <ReviewForm
                    productId={productId}
                    onSubmit={handleReviewSubmit}
                    onCancel={() => setShowReviewForm(false)}
                  />
                )}

                {reviewsData && reviewsData.length > 0 ? (
                  <>
                    {/* 리뷰 카테고리 바 */}
                    <div className="space-y-2 rounded-xl border border-gray-100 bg-white/60 px-4 py-3 overflow-hidden">
                      <div className="flex items-center justify-between text-sm text-gray-700">
                        <span className="font-semibold">리뷰 카테고리</span>
                        {selectedReviewTag && (
                          <button
                            type="button"
                            onClick={() => setSelectedReviewTag(null)}
                            className="text-xs text-gray-500 underline-offset-2 hover:text-gray-800">
                            전체 보기
                          </button>
                        )}
                      </div>
                      <div className="relative flex items-center overflow-hidden">
                        <button
                          type="button"
                          onClick={() => scrollCategory("left")}
                          className="flex-shrink-0 z-10 flex h-8 w-8 items-center justify-center rounded-full border border-gray-200 bg-white shadow-sm hover:bg-gray-50">
                          <ChevronLeft className="h-4 w-4 text-gray-600" />
                        </button>
                        <div
                          ref={categoryScrollRef}
                          className="mx-2 flex-1 min-w-0 flex gap-2 overflow-x-auto pb-1 scrollbar-hide"
                          style={{
                            scrollbarWidth: "none",
                            msOverflowStyle: "none",
                          }}>
                          {tagCounts.map((tag) => {
                            const isActive = selectedReviewTag === tag.id;
                            const isDisabled = tag.count === 0;
                            return (
                              <button
                                key={tag.id}
                                type="button"
                                onClick={() => handleReviewTagClick(tag.id)}
                                disabled={isDisabled}
                                className={`whitespace-nowrap rounded-full border px-4 py-2 text-sm transition-colors ${
                                  isActive
                                    ? "border-gray-900 bg-gray-900 text-white"
                                    : "border-gray-200 bg-white text-gray-700 hover:border-gray-400"
                                } ${
                                  isDisabled
                                    ? "cursor-not-allowed opacity-50"
                                    : "hover:bg-gray-100"
                                }`}>
                                {tag.label} ({tag.count})
                              </button>
                            );
                          })}
                        </div>
                        <button
                          type="button"
                          onClick={() => scrollCategory("right")}
                          className="flex-shrink-0 z-10 flex h-8 w-8 items-center justify-center rounded-full border border-gray-200 bg-white shadow-sm hover:bg-gray-50">
                          <ChevronRight className="h-4 w-4 text-gray-600" />
                        </button>
                      </div>
                    </div>

                    {/* 리뷰 정렬 옵션 */}
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gray-100 bg-gray-50 px-4 py-3">
                      <div className="text-sm text-gray-700">
                        총{" "}
                        <span className="font-semibold">
                          {sortedReviews.length}
                        </span>
                        개의 리뷰
                        {highlightReviewIds.length > 0 && (
                          <span className="ml-2 text-blue-600">
                            (AI 추천 {highlightReviewIds.length}개)
                          </span>
                        )}
                        {selectedTagLabel && (
                          <span className="ml-2 text-gray-500">
                            ({selectedTagLabel} 태그 필터 적용 중)
                          </span>
                        )}
                      </div>
                      <select
                        value={reviewSortOption}
                        onChange={(e) => setReviewSortOption(e.target.value)}
                        className="rounded-lg border border-gray-200 px-3 py-2 text-sm">
                        {/* AI 질문이 있을 때만 AI 관련순 옵션 표시 */}
                        {highlightReviewIds.length > 0 && (
                          <option value="ai">AI 관련순</option>
                        )}
                        <option value="rating_high">평점 높은순</option>
                        <option value="rating_low">평점 낮은순</option>
                        <option value="newest">최신순</option>
                        <option value="helpful">도움됨순</option>
                      </select>
                    </div>

                    {/* 리뷰 목록 */}
                    {sortedReviews.length === 0 ? (
                      <Card className="border-gray-200 p-6 text-sm text-gray-600">
                        선택한 카테고리에 해당하는 리뷰가 없습니다.
                      </Card>
                    ) : (
                      <div className="space-y-4">
                        {sortedReviews.map((review, idx) => {
                          const isHighlighted =
                            highlightedReviews.has(review.reviewId) ||
                            highlightReviewIds.includes(review.reviewId);
                          const isEditing = editingReviewId === review.reviewId;
                          const isMyReview =
                            currentUser && review.userId === currentUser.id;

                          // 수정 모드일 때는 ReviewEditForm 표시
                          if (isEditing) {
                            return (
                              <ReviewEditForm
                                key={review.reviewId}
                                review={review}
                                onSubmit={(data) =>
                                  handleReviewUpdate(review.reviewId, data)
                                }
                                onCancel={() => setEditingReviewId(null)}
                              />
                            );
                          }

                          return (
                            <Card
                              key={review.reviewId}
                              id={`review-${review.reviewId}`}
                              className={`bg-[#f7f9fa] p-6 transition-all duration-300 ${
                                isHighlighted
                                  ? "border-2 border-blue-500 shadow-lg bg-blue-50"
                                  : ""
                              }`}>
                              <div className="space-y-3">
                                {/* AI 추천 뱃지 */}
                                {isHighlighted && (
                                  <Badge className="bg-blue-500 text-white mb-2">
                                    AI 추천 리뷰
                                  </Badge>
                                )}

                                {/* 리뷰 헤더 */}
                                <div className="flex items-center justify-between">
                                  <div className="flex items-center gap-3">
                                    <div className="flex h-10 w-10 items-center justify-center rounded-full bg-gray-100 text-sm font-medium text-gray-700">
                                      {review.userName.charAt(0).toUpperCase()}
                                    </div>
                                    <div>
                                      <div className="font-medium text-gray-900">
                                        {review.userName}
                                      </div>
                                      <div className="flex items-center gap-2">
                                        <div className="flex gap-0.5">
                                          {[...Array(5)].map((_, i) => (
                                            <Star
                                              key={i}
                                              className={`h-3 w-3 ${
                                                i < review.rating
                                                  ? "fill-brand-orange text-brand-orange"
                                                  : "text-gray-300"
                                              }`}
                                            />
                                          ))}
                                        </div>
                                        <span className="text-xs text-gray-500">
                                          {new Date(
                                            review.createdAt
                                          ).toLocaleDateString("ko-KR")}
                                        </span>
                                      </div>
                                    </div>
                                  </div>

                                  {/* 수정/삭제 버튼 (본인 리뷰만) */}
                                  {isMyReview && (
                                    <div className="flex gap-2">
                                      <Button
                                        variant="outline"
                                        size="sm"
                                        onClick={() =>
                                          setEditingReviewId(review.reviewId)
                                        }
                                        className="text-xs hover:text-brand-orange">
                                        수정
                                      </Button>
                                      <Button
                                        variant="outline"
                                        size="sm"
                                        onClick={() =>
                                          handleReviewDelete(review.reviewId)
                                        }
                                        className="text-xs hover:text-brand-orange">
                                        삭제
                                      </Button>
                                    </div>
                                  )}
                                </div>

                                {/* 리뷰 내용 - 키워드 하이라이트 */}
                                <p className="text-sm text-gray-700">
                                  {highlightKeywords.length > 0 ? (
                                    <>
                                      {review.content
                                        .split(
                                          new RegExp(
                                            `(${highlightKeywords
                                              .map((k: string) =>
                                                k.replace(
                                                  /[.*+?^${}()|[\]\\]/g,
                                                  "\\$&"
                                                )
                                              )
                                              .join("|")})`,
                                            "gi"
                                          )
                                        )
                                        .map((part: string, i: number) => {
                                          const isHighlighted =
                                            highlightKeywords.some(
                                              (k: string) =>
                                                k.toLowerCase() ===
                                                part.toLowerCase()
                                            );
                                          return isHighlighted ? (
                                            <mark
                                              key={i}
                                              className="bg-yellow-200 px-1 rounded">
                                              {part}
                                            </mark>
                                          ) : (
                                            <span key={i}>{part}</span>
                                          );
                                        })}
                                    </>
                                  ) : (
                                    review.content
                                  )}
                                </p>

                                {/* 리뷰 이미지 */}
                                {review.images && review.images.length > 0 && (
                                  <div className="flex gap-2">
                                    {review.images.map((img, idx) => (
                                      <ImageWithFallback
                                        key={idx}
                                        src={img}
                                        alt={`리뷰 이미지 ${idx + 1}`}
                                        className="h-20 w-20 rounded border border-gray-200 object-cover"
                                      />
                                    ))}
                                  </div>
                                )}

                                {/* 도움이 됨 버튼 */}
                                <div className="flex items-center gap-2">
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() =>
                                      handleHelpfulToggle(review.reviewId)
                                    }
                                    className={`text-xs font-semibold flex items-center gap-1.5 ${
                                      review.isHelpful
                                        ? "!bg-brand-sub/10 !border-brand-sub !text-brand-sub hover:!bg-brand-sub/5"
                                        : "!text-brand-sub !border-brand-sub hover:!text-brand-sub hover:!bg-brand-sub/30"
                                    }  
                                  }`}>
                                    <Heart
                                      className={`w-3.5 h-3.5 transition-all ${
                                        review.isHelpful
                                          ? "fill-brand-sub text-brand-sub"
                                          : ""
                                      }`}
                                    />
                                    도움돼요
                                    {review.helpful > 0 && (
                                      <span className="font-medium">
                                        {review.helpful}
                                      </span>
                                    )}
                                  </Button>
                                </div>
                              </div>
                            </Card>
                          );
                        })}
                      </div>
                    )}
                  </>
                ) : (
                  <Card className="border-gray-200 p-6 text-sm text-gray-600">
                    아직 작성된 리뷰가 없습니다. 첫 번째 리뷰를 작성해 주세요!
                  </Card>
                )}
              </div>
            </div>
          </TabsContent>
          <TabsContent value="shipping" className="mt-6 text-sm text-gray-600">
            <Card className="space-y-3 border-gray-200 p-6">
              <p>오후 2시 이전 결제 건은 당일 출고됩니다.</p>
              <Separator />
              <p>도서 산간 지역은 추가 배송비가 발생할 수 있습니다.</p>
            </Card>
          </TabsContent>
        </Tabs>
      </>
    );
  }

  return (
    <div className="bg-brand-main">
      <div className="mx-auto max-w-[1100px] px-6 py-8 md:px-8 ">{content}</div>
    </div>
  );
}
