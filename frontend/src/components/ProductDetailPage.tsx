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
  getReviewSummary,
  type ReviewSummaryResponse,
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
  const [reviewsTotal, setReviewsTotal] = useState(0); // API에서 반환하는 전체 리뷰 개수
  const [reviewPage, setReviewPage] = useState(1); // 현재 페이지
  const [editingReviewId, setEditingReviewId] = useState<string | null>(null);
  const [selectedReviewTag, setSelectedReviewTag] = useState<string | null>(
    null
  );
  const [topicDistribution, setTopicDistribution] = useState<
    { topic: string; count: number }[]
  >([]); // 토픽(태그) 분포 (API에서 가져옴)

  // AI 요약 관련 state
  const [reviewSummary, setReviewSummary] = useState<ReviewSummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [showSummary, setShowSummary] = useState(false);

  const REVIEWS_PER_PAGE = 10;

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

  // 태그 카운트 (API에서 가져온 전체 분포 사용)
  const tagCounts = useMemo(() => {
    return topicDistribution.map((t) => ({
      id: t.topic,
      label: t.topic,
      count: t.count,
    }));
  }, [topicDistribution]);


  const selectedTagLabel = useMemo(() => {
    if (!selectedReviewTag) {
      return null;
    }
    const found = tagCounts.find((tag) => tag.id === selectedReviewTag);
    return found ? found.label : null;
  }, [tagCounts, selectedReviewTag]);

  // 리뷰 정렬 (하이라이트만 상단, 나머지는 백엔드 순서 유지)
  // 태그 필터링은 서버에서 처리됨
  const sortedReviews = useMemo(() => {
    if (!reviewsData || reviewsData.length === 0) return [];

    // 하이라이트된 리뷰 ID Set (URL 파라미터 + state 기반)
    const highlightSet = new Set([
      ...highlightReviewIds,
      ...Array.from(highlightedReviews),
    ]);

    // 하이라이트 리뷰가 없으면 백엔드 순서 그대로 반환
    if (highlightSet.size === 0) {
      return reviewsData;
    }

    // 하이라이트 리뷰만 상단에 분리, 나머지는 백엔드 순서 유지
    const highlighted = reviewsData.filter((r) =>
      highlightSet.has(r.reviewId)
    );
    const normal = reviewsData.filter((r) => !highlightSet.has(r.reviewId));

    return [...highlighted, ...normal];
  }, [reviewsData, highlightedReviews, highlightReviewIds]);

  // 평점 분포 (API에서 가져옴)
  const [ratingDistribution, setRatingDistribution] = useState<
    { score: number; count: number; percentage: number }[]
  >([]);

  const ratingLabels: Record<number, string> = {
    5: "최고",
    4: "좋음",
    3: "보통",
    2: "별로",
    1: "나쁨",
  };

  const ratingSummary = useMemo(() => {
    const distribution = ratingDistribution.map((item) => ({
      ...item,
      label: ratingLabels[item.score] || "",
    }));
    return { total: reviewsTotal, distribution };
  }, [ratingDistribution, reviewsTotal]);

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

  // 리뷰 데이터 로드 (정렬 옵션 변경 시 재호출)
  useEffect(() => {
    if (!productId) {
      return;
    }

    const loadReviews = async () => {
      try {
        // 프론트 정렬 옵션 → 백엔드 API 정렬 옵션 매핑
        const sortMap: Record<string, "recent" | "rating_high" | "rating_low" | "helpful"> = {
          "ai": "rating_high",      // AI 모드는 평점 높은순 기본
          "newest": "recent",
          "rating_high": "rating_high",
          "rating_low": "rating_low",
          "helpful": "helpful",
        };
        const apiSort = sortMap[reviewSortOption] || "rating_high";
        const offset = (reviewPage - 1) * REVIEWS_PER_PAGE;

        const response = await getProductReviews(productId, {
          sort: apiSort,
          limit: REVIEWS_PER_PAGE,
          offset,
          topic: selectedReviewTag || undefined,
          include_ids: highlightReviewIds.length > 0 ? highlightReviewIds.join(",") : undefined,
        });
        setReviewsData(response.reviews);
        setReviewsTotal(response.total);
        setRatingDistribution(response.ratingDistribution || []);
        setTopicDistribution(response.topicDistribution || []);
      } catch (err) {
        console.error("[ProductDetail] 리뷰 로드 실패:", err);
        setReviewsData([]);
        setReviewsTotal(0);
        setRatingDistribution([]);
        setTopicDistribution([]);
      }
    };

    void loadReviews();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [productId, reviewSortOption, reviewPage, selectedReviewTag, highlightReviewIds.join(",")]);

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
    setReviewPage(1); // 태그 변경 시 첫 페이지로
  };

  // AI 요약 로드
  const handleLoadReviewSummary = async () => {
    if (!productId || summaryLoading) return;

    setSummaryLoading(true);
    try {
      const summary = await getReviewSummary(productId);
      setReviewSummary(summary);
      setShowSummary(true);
    } catch (error) {
      console.error("[ProductDetail] 요약 로드 실패:", error);
      toast.error("요약을 불러오지 못했습니다. 다시 시도해주세요.");
    } finally {
      setSummaryLoading(false);
    }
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
      setReviewsData([newReview, ...reviewsData]);

      // reviewsTotal +1 (평점은 서버값 신뢰, 새로고침 시 반영)
      setReviewsTotal((prev) => prev + 1);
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
      setReviewsData(
        reviewsData.map((r) =>
          r.reviewId === reviewId
            ? { ...r, ...data, updatedAt: new Date().toISOString() }
            : r
        )
      );
      // 평점은 서버값 신뢰 (새로고침 시 반영)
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

      // Optimistic update: 삭제된 리뷰 제거
      setReviewsData(reviewsData.filter((r) => r.reviewId !== reviewId));

      // reviewsTotal -1 (평점은 서버값 신뢰, 새로고침 시 반영)
      setReviewsTotal((prev) => Math.max(0, prev - 1));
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
                  ({reviewsTotal.toLocaleString()} reviews)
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
            {/* Customers say 섹션 */}
            {showSummary && reviewSummary ? (
              <div className="mb-8 rounded-xl border border-brand-orange/20 bg-gradient-to-r from-brand-orange/5 to-transparent p-6">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1">
                    <div className="mb-2 text-sm font-medium text-gray-600">
                      Customers say
                    </div>
                    <p className="whitespace-pre-wrap text-sm leading-relaxed text-gray-800">
                      {reviewSummary.summary}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowSummary(false)}
                    className="flex-shrink-0 text-gray-400 hover:text-gray-600"
                  >
                    ✕
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                onClick={handleLoadReviewSummary}
                disabled={summaryLoading}
                className="mb-6 w-full rounded-lg border border-gray-200 bg-white px-4 py-3 text-sm text-gray-700 transition-colors hover:bg-gray-50 disabled:opacity-50"
              >
                {summaryLoading ? (
                  <span className="flex items-center justify-center gap-2">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    AI 요약 생성 중...
                  </span>
                ) : (
                  "AI로 리뷰 요약 받기"
                )}
              </button>
            )}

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
                          총 {reviewsTotal}개 리뷰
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
                          {reviewsTotal}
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
                        onChange={(e) => {
                          setReviewSortOption(e.target.value);
                          setReviewPage(1); // 정렬 변경 시 첫 페이지로
                        }}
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
                        {sortedReviews.map((review) => {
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
                                {review.content && (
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
                                )}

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

                    {/* 페이지네이션 */}
                    {reviewsTotal > REVIEWS_PER_PAGE && (
                      <div className="flex items-center justify-center gap-1 pt-4">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setReviewPage((p) => Math.max(1, p - 1))}
                          disabled={reviewPage === 1}
                          className="h-8 w-8 p-0">
                          <ChevronLeft className="h-4 w-4" />
                        </Button>
                        {(() => {
                          const totalPages = Math.ceil(reviewsTotal / REVIEWS_PER_PAGE);
                          const pages: (number | "...")[] = [];

                          if (totalPages <= 7) {
                            // 7페이지 이하면 모두 표시
                            for (let i = 1; i <= totalPages; i++) pages.push(i);
                          } else {
                            // 7페이지 초과면 ...으로 축약
                            if (reviewPage <= 4) {
                              pages.push(1, 2, 3, 4, 5, "...", totalPages);
                            } else if (reviewPage >= totalPages - 3) {
                              pages.push(1, "...", totalPages - 4, totalPages - 3, totalPages - 2, totalPages - 1, totalPages);
                            } else {
                              pages.push(1, "...", reviewPage - 1, reviewPage, reviewPage + 1, "...", totalPages);
                            }
                          }

                          return pages.map((page, idx) =>
                            page === "..." ? (
                              <span key={`ellipsis-${idx}`} className="px-2 text-gray-400">...</span>
                            ) : (
                              <Button
                                key={page}
                                variant={reviewPage === page ? "default" : "outline"}
                                size="sm"
                                onClick={() => setReviewPage(page)}
                                className={`h-8 w-8 p-0 ${
                                  reviewPage === page ? "bg-gray-900 text-white" : ""
                                }`}>
                                {page}
                              </Button>
                            )
                          );
                        })()}
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            setReviewPage((p) =>
                              Math.min(Math.ceil(reviewsTotal / REVIEWS_PER_PAGE), p + 1)
                            )
                          }
                          disabled={reviewPage >= Math.ceil(reviewsTotal / REVIEWS_PER_PAGE)}
                          className="h-8 w-8 p-0">
                          <ChevronRight className="h-4 w-4" />
                        </Button>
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
