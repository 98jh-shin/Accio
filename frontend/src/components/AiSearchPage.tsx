import {
  useEffect,
  useRef,
  useState,
  useCallback,
  startTransition,
} from "react";
import {
  Sparkles,
  Loader2,
  Package,
  ChevronLeft,
  ChevronRight,
  Star,
  Send,
  X,
  ImagePlus,
  RotateCcw,
  Truck,
} from "lucide-react";
import { useNavigate, useLocation } from "react-router-dom";
import { Header } from "./Header";
import { Input } from "./ui/input";
import { Button } from "./ui/button";
import { useAppState } from "../context/app-state";
import type { Product } from "../types";
import { ProductPreviewCard } from "./ProductPreviewCard";
import { Card } from "./ui/card";
import { ImageWithFallback } from "./figma/ImageWithFallback";
import { Badge } from "./ui/badge";
import { Separator } from "./ui/separator";
import { CartPage } from "./CartPage";
import { WishlistPage } from "./WishlistPage";
import { ClaimHistoryPage } from "./ClaimHistoryPage";
import ChatMessageComponent from "./ChatMessage";
import Lottie from "lottie-react";
import main2Animation from "../assets/main2.json";
import ai_main1Animation from "../assets/ai_main1.json";
import lastAnimation from "../assets/last.json";
import axios from "axios";
import { toast } from "sonner";
import { refreshAccessToken, handleAuthFailure } from "../utils/auth";
import "./AiSearchPage.css";

const API_URL = (import.meta.env.VITE_API_URL as string) || "";

const PRODUCT_CARD_GRID_CLASS =
  "grid gap-6 grid-cols-[repeat(auto-fill,minmax(220px,1fr))]";
const PRODUCT_CARD_CLASSNAME =
  "rounded-sm border border-gray-200 bg-white shadow-[0_4px_10px_rgba(0,0,0,0.1)] transition hover:border-gray-300 hover:shadow-[0_8px_30px_rgba(0,0,0,0.15)]";
const RECOMMENDATION_IMAGE_CLASS =
  "relative h-24 w-24 overflow-hidden rounded-lg bg-gray-100";

type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  images?: string[];
};

type ContentType =
  | "idle"
  | "products"
  | "orders"
  | "comparison"
  | "cart"
  | "wishlist"
  | "multisearch"
  | "reorder";

interface OrderItem {
  product_id: string;
  product_name: string;
  quantity: number;
  price: number;
  image_url?: string;
  selected_color?: string;
  selected_size?: string;
}

interface Claim {
  type: "cancel" | "return";
  status: "pending" | "approved" | "rejected" | "completed";
  order_id: string;
}

interface Order {
  order_id: string;
  amount: number;
  order_name: string;
  customer_name: string;
  items?: OrderItem[];
  status: string;
  payment_method: string;
  approved_at: string;
  created_at: string;
  claim?: Claim;
  calculated_status?: "pending" | "shipping" | "completed" | "canceled";
}

interface CartItem {
  _id: string;
  id: string;
  productId: string;
  quantity: number;
  selectedColor?: string;
  selectedSize?: string;
  priceSnapshot?: number;
  nameSnapshot?: string;
  imageSnapshot?: string;
  product?: Product;
}

interface WishlistItem {
  wishlist_id: string;
  product: Product;
  added_at?: string;
}

interface AISearchPageProps {
  variant?: "page" | "widget";
  onCloseWidget?: () => void;
}

// 주문 상태를 계산하는 함수 (판매자쪽과 동기화)
function getOrderStatusDisplay(order: Order): { label: string; color: string } {
  // 클레임 상태가 있으면 우선 표시
  if (order.claim) {
    const { type, status: claimStatus } = order.claim;
    const typeLabel = type === "cancel" ? "취소" : "반품";

    if (claimStatus === "pending") {
      return {
        label: `${typeLabel} 대기중`,
        color: "bg-yellow-100 text-yellow-600",
      };
    }
    if (claimStatus === "approved") {
      return {
        label: `${typeLabel} 승인됨`,
        color: "bg-green-100 text-green-600",
      };
    }
    if (claimStatus === "rejected") {
      return { label: `${typeLabel} 거부됨`, color: "bg-red-100 text-red-600" };
    }
    if (claimStatus === "completed") {
      return { label: `${typeLabel} 완료`, color: "bg-blue-100 text-blue-600" };
    }
  }

  // 백엔드에서 계산된 상태 사용 (판매자쪽과 동일한 로직)
  let calculatedStatus = order.calculated_status;

  // calculated_status가 없으면 프론트엔드에서 계산 (fallback)
  if (!calculatedStatus) {
    try {
      const createdAt = new Date(order.created_at);
      const now = new Date();
      const daysPassed = Math.floor(
        (now.getTime() - createdAt.getTime()) / (1000 * 60 * 60 * 24)
      );

      if (daysPassed < 1) {
        calculatedStatus = "pending";
      } else if (daysPassed < 4) {
        calculatedStatus = "shipping";
      } else {
        calculatedStatus = "completed";
      }
    } catch {
      calculatedStatus = "pending";
    }
  }

  // 계산된 상태를 라벨로 변환
  const statusMap: Record<string, { label: string; color: string }> = {
    pending: { label: "배송 준비중", color: "bg-yellow-100 text-yellow-600" },
    shipping: { label: "배송 중", color: "bg-purple-100 text-purple-600" },
    completed: { label: "배송 완료", color: "bg-blue-100 text-blue-600" },
    canceled: { label: "주문 취소", color: "bg-red-100 text-red-600" },
  };

  return (
    statusMap[calculatedStatus] || {
      label: "알 수 없음",
      color: "bg-gray-100 text-gray-600",
    }
  );
}

export function AISearchPage({
  variant = "page",
  onCloseWidget,
}: AISearchPageProps = {}) {
  const navigate = useNavigate();
  const location = useLocation();
  const incomingQuery = (location.state as { query?: string } | null)?.query;
  const { currentUser, authLoading, setSearchQuery, refreshCart, logout } = useAppState();
  const [searchInput, setSearchInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false); // 타이핑 효과용
  const [contentType, setContentType] = useState<ContentType>("idle");
  const [conversationId, setConversationId] = useState<string>("");
  const chatContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const resultsContainerRef = useRef<HTMLDivElement>(null);
  const [uploadedImages, setUploadedImages] = useState<
    Array<{
      file: File;
      preview: string;
      base64?: string;
    }>
  >([]);
  const [isProcessingImages, setIsProcessingImages] = useState(false);
  const [isRestoringState, setIsRestoringState] = useState(false);
  const [animationStep, setAnimationStep] = useState<0 | 1 | 2>(0); // 0: main2, 1: ai_main1, 2: last
  const animationIndexRef = useRef(0); // 애니메이션 인덱스 추적 (클로저 문제 해결)
  const skipAutoScrollRef = useRef(false);
  const isFetchingPrevRef = useRef(false);
  const saveToSessionStorageRef = useRef<() => void>(() => {});
  const isFirstMountRef = useRef(true); // 첫 마운트 추적
  const isStreamingRef = useRef(false); // 스트리밍 상태 추적 (클로저 문제 해결)

  // 데이터 관련 상태
  const [currentSearchQuery, setCurrentSearchQuery] = useState("");
  const [products, setProducts] = useState<Product[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [cartItems, setCartItems] = useState<CartItem[]>([]);
  const [wishlistItems, setWishlistItems] = useState<WishlistItem[]>([]);
  const [isLoadingData, setIsLoadingData] = useState(false);
  const [dataError, setDataError] = useState<string | null>(null);
  const [activeRecommendationIndex, setActiveRecommendationIndex] = useState(0);
  const [isRecommendationHovered, setIsRecommendationHovered] = useState(false);
  const isRestoringLatestRef = useRef(false);
  const [conversationList, setConversationList] = useState<string[]>([]);
  const [prevConversationIndex, setPrevConversationIndex] = useState(1); // 0은 최신(현재)이라 1부터 이전 대화
  const [sortBy, setSortBy] = useState("popular"); // 정렬 기준 (리뷰 많은순)

  // 다중 검색 관련 상태
  const [multiSearchResults, setMultiSearchResults] = useState<
    Record<string, Product[]>
  >({});
  const [multiSearchQueries, setMultiSearchQueries] = useState<string[]>([]);
  const [selectedMultiCategory, setSelectedMultiCategory] =
    useState<string>("");
  const [activeMultiRecommendationIndex, setActiveMultiRecommendationIndex] =
    useState(0);
  const recommendedProducts = products.slice(0, 12); // 상위 6개 상품 추천
  const recommendationSlides: Product[][] = (() => {
    const groupSize = 6;
    const slides: Product[][] = [];
    for (let i = 0; i < recommendedProducts.length; i += groupSize) {
      slides.push(recommendedProducts.slice(i, i + groupSize));
    }
    return slides;
  })();

  const multiRepresentativeProducts = multiSearchQueries
    .map((query) => {
      const product = multiSearchResults[query]?.[0];
      if (!product) return null;
      return { query, product };
    })
    .filter(
      (
        item
      ): item is {
        query: string;
        product: Product;
      } => item !== null
    );

  const multiRecommendationSlides: Array<
    { query: string; product: Product }[]
  > = (() => {
    const groupSize = 6;
    const slides: Array<{ query: string; product: Product }[]> = [];
    for (let i = 0; i < multiRepresentativeProducts.length; i += groupSize) {
      slides.push(multiRepresentativeProducts.slice(i, i + groupSize));
    }
    return slides;
  })();

  useEffect(() => {
    if (recommendationSlides.length === 0) return;
    if (activeRecommendationIndex >= recommendationSlides.length) {
      setActiveRecommendationIndex(0);
    }
  }, [activeRecommendationIndex, recommendationSlides.length]);

  useEffect(() => {
    if (
      multiRecommendationSlides.length === 0 &&
      activeMultiRecommendationIndex !== 0
    ) {
      setActiveMultiRecommendationIndex(0);
      return;
    }

    if (
      multiRecommendationSlides.length > 0 &&
      activeMultiRecommendationIndex >= multiRecommendationSlides.length
    ) {
      setActiveMultiRecommendationIndex(0);
    }
  }, [activeMultiRecommendationIndex, multiRecommendationSlides.length]);

  useEffect(() => {
    if (
      contentType !== "products" ||
      recommendationSlides.length <= 1 ||
      isRecommendationHovered
    ) {
      return;
    }

    const timer = setInterval(() => {
      setActiveRecommendationIndex((prev) =>
        recommendationSlides.length === 0
          ? 0
          : (prev + 1) % recommendationSlides.length
      );
    }, 4800);

    return () => clearInterval(timer);
  }, [contentType, isRecommendationHovered, recommendationSlides.length]);

  // 이미지 처리 유틸리티 함수
  const fileToBase64 = (file: File): Promise<string> => {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.readAsDataURL(file);
      reader.onload = () => {
        const base64 = reader.result as string;
        const base64Data = base64.split(",")[1];
        resolve(base64Data);
      };
      reader.onerror = (error) => reject(error);
    });
  };

  const getMimeType = (file: File): string => {
    return file.type || "image/jpeg";
  };

  const getProductImage = (product: Product) => {
    if (product.image) return product.image;
    if (Array.isArray(product.images) && product.images[0])
      return product.images[0];
    return "https://via.placeholder.com/400x400?text=AI+%EC%B6%94%EC%B2%9C";
  };

  const goToPrevRecommendation = () => {
    if (recommendationSlides.length === 0) return;
    setActiveRecommendationIndex((prev) =>
      prev === 0 ? recommendationSlides.length - 1 : prev - 1
    );
  };

  const goToNextRecommendation = () => {
    if (recommendationSlides.length === 0) return;
    setActiveRecommendationIndex(
      (prev) => (prev + 1) % recommendationSlides.length
    );
  };

  const goToPrevMultiRecommendation = () => {
    if (multiRecommendationSlides.length === 0) return;
    setActiveMultiRecommendationIndex((prev) =>
      prev === 0 ? multiRecommendationSlides.length - 1 : prev - 1
    );
  };

  const goToNextMultiRecommendation = () => {
    if (multiRecommendationSlides.length === 0) return;
    setActiveMultiRecommendationIndex(
      (prev) => (prev + 1) % multiRecommendationSlides.length
    );
  };

  const handleImageAdd = async (file: File) => {
    const validTypes = ["image/jpeg", "image/jpg", "image/png", "image/webp"];
    if (!validTypes.includes(file.type)) {
      alert("지원하지 않는 이미지 형식입니다. (JPG, PNG, WebP만 가능)");
      return;
    }

    if (file.size > 3 * 1024 * 1024) {
      alert("이미지 크기는 3MB 이하여야 합니다.");
      return;
    }

    setIsProcessingImages(true);

    try {
      const preview = URL.createObjectURL(file);
      const base64 = await fileToBase64(file);

      setUploadedImages((prev) => [...prev, { file, preview, base64 }]);
    } catch (error) {
      console.error("Image processing error:", error);
      alert("이미지 처리 중 오류가 발생했습니다.");
    } finally {
      setIsProcessingImages(false);
    }
  };

  const handleImageRemove = (index: number) => {
    setUploadedImages((prev) => {
      const newImages = [...prev];
      URL.revokeObjectURL(newImages[index].preview);
      newImages.splice(index, 1);
      return newImages;
    });
  };

  // 상품 클릭 핸들러
  const handleProductClick = (productId: string) => {
    navigate(`/product/${productId}`);
  };

  // 상품 검색 API 호출
  const fetchProducts = useCallback(
    async (query: string) => {
      if (!query.trim()) return;

      setIsLoadingData(true);
      setDataError(null);

      try {
        const params = new URLSearchParams({
          q: query,
          page: "1",
          limit: "20",
          sort: sortBy, // 정렬 기준 추가
        });

        const response = await fetch(
          `${API_URL}/api/products/search?${params}`,
          {
            credentials: "include",
          }
        );

        if (!response.ok) {
          throw new Error("상품 검색에 실패했습니다.");
        }

        const data = await response.json();

        // reviewCount 기준 내림차순 정렬 (이중 보장)
        const sortedItems = (data.items || []).sort(
          (a, b) => (b.reviewCount || 0) - (a.reviewCount || 0)
        );

        setProducts(sortedItems);
      } catch (error) {
        console.error("상품 검색 오류:", error);
        setDataError("상품을 불러오는데 실패했습니다.");
        setProducts([]);
      } finally {
        setIsLoadingData(false);
      }
    },
    [sortBy]
  );

  // 주문 내역 API 호출
  const fetchOrders = async () => {
    if (!currentUser) {
      setDataError("로그인이 필요합니다.");
      return;
    }

    setIsLoadingData(true);
    setDataError(null);

    try {
      const response = await fetch(`${API_URL}/api/orders`, {
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("주문 내역 조회에 실패했습니다.");
      }

      const data = await response.json();
      setOrders(data || []);
    } catch (error) {
      console.error("주문 내역 조회 오류:", error);
      setDataError("주문 내역을 불러오는데 실패했습니다.");
      setOrders([]);
    } finally {
      setIsLoadingData(false);
    }
  };

  // 장바구니 API 호출
  const fetchCart = async () => {
    if (!currentUser) {
      setDataError("로그인이 필요합니다.");
      return;
    }

    setIsLoadingData(true);
    setDataError(null);

    try {
      const response = await fetch(`${API_URL}/api/cart/`, {
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("장바구니 조회에 실패했습니다.");
      }

      const data = await response.json();
      setCartItems(data.items || []);
    } catch (error) {
      console.error("장바구니 조회 오류:", error);
      setDataError("장바구니를 불러오는데 실패했습니다.");
      setCartItems([]);
    } finally {
      setIsLoadingData(false);
    }
  };

  // 찜 목록 API 호출
  const fetchWishlist = async () => {
    if (!currentUser) {
      setDataError("로그인이 필요합니다.");
      return;
    }

    setIsLoadingData(true);
    setDataError(null);

    try {
      const response = await fetch(`${API_URL}/api/wishlist/list`, {
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("찜 목록 조회에 실패했습니다.");
      }

      const data = await response.json();
      setWishlistItems(data.items || []);
    } catch (error) {
      console.error("찜 목록 조회 오류:", error);
      setDataError("찜 목록을 불러오는데 실패했습니다.");
      setWishlistItems([]);
    } finally {
      setIsLoadingData(false);
    }
  };

  // Action 처리 함수
  const handleAction = (action: any, isRestoringMode: boolean = false) => {
    if (!action || !action.type) return;

    console.log("Action received:", action, "복원 모드:", isRestoringMode);

    // 위젯 모드에서 결과가 필요한 액션은 자동으로 전체 화면으로 전환
    const AUTO_EXPAND_ACTIONS = [
      "SEARCH",
      "MULTISEARCH",
      "VIEW_ORDERS",
      "VIEW_CART",
      "VIEW_WISHLIST",
      "VIEW_REORDER_OPTIONS",
    ];

    if (
      variant === "widget" &&
      AUTO_EXPAND_ACTIONS.includes(action.type) &&
      !isRestoringMode
    ) {
      // Toast 메시지 표시
      toast.info("결과를 전체 화면에서 확인합니다");

      // 스트리밍 완료를 기다린 후 navigate
      const maxWaitTime = 10000; // 최대 10초 대기 (긴 응답 처리)
      const startTime = Date.now();

      const checkAndNavigate = () => {
        const elapsed = Date.now() - startTime;

        // 스트리밍 중이고 최대 대기 시간을 초과하지 않았으면 계속 대기
        if (isStreamingRef.current && elapsed < maxWaitTime) {
          console.log(`[handleAction] 스트리밍 완료 대기 중... (${elapsed}ms)`);
          setTimeout(checkAndNavigate, 100);
          return;
        }

        // 스트리밍 완료 또는 타임아웃 → navigate
        console.log(
          `[handleAction] navigate 실행 (스트리밍 완료: ${!isStreamingRef.current}, 경과 시간: ${elapsed}ms)`
        );

        // navigate 직전에 현재 상태를 명시적으로 sessionStorage에 저장
        saveToSessionStorageRef.current();

        navigate("/aisearch");
        // onCloseWidget 호출 제거: App.tsx에서 /aisearch일 때 자동으로 닫힘
      };

      // 최소 500ms 후부터 확인 시작 (Toast 메시지를 볼 시간 확보)
      setTimeout(checkAndNavigate, 500);

      // Action은 계속 처리되도록 (sessionStorage에 저장됨)
    }

    switch (action.type) {
      case "SEARCH":
        // 상품 검색 - Tool 결과를 직접 활용 (API 재호출 불필요)
        if (action.params?.query) {
          console.log(
            "Processing SEARCH action with query:",
            action.params.query
          );

          // startTransition으로 낮은 우선순위 (스트리밍 방해 방지)
          startTransition(() => {
            setCurrentSearchQuery(action.params.query);
            setContentType("products");
            setSearchQuery(action.params.query);

            // Tool 결과에 products 데이터가 포함되어 있으면 바로 사용
            if (
              action.params.products &&
              Array.isArray(action.params.products)
            ) {
              console.log(
                "Using products from Tool result:",
                action.params.products.length
              );

              // reviewCount 기준 내림차순 정렬 (리뷰 많은 순)
              const sortedProducts = [...action.params.products].sort(
                (a, b) => (b.reviewCount || 0) - (a.reviewCount || 0)
              );

              setProducts(sortedProducts);
              setIsLoadingData(false);
            } else {
              // 데이터가 없으면 API 호출
              fetchProducts(action.params.query);
            }
          });
        }
        break;
      case "MULTISEARCH":
        // 다중 상품 검색 - 카테고리별 UI
        if (action.params?.queries && Array.isArray(action.params.queries)) {
          console.log(
            "Processing MULTISEARCH action with queries:",
            action.params.queries
          );
          const queries = action.params.queries as string[];
          setCurrentSearchQuery(queries.join(", "));
          setContentType("multisearch");
          setIsLoadingData(true);
          setDataError(null);
          setMultiSearchQueries(queries);
          setMultiSearchResults({});
          setSelectedMultiCategory("");

          // Tool 결과에 이미 데이터가 있으면 바로 사용 (API 재호출 불필요)
          if (
            action.params.results &&
            typeof action.params.results === "object"
          ) {
            // 백엔드 응답 구조 변환: {query: {ranked_top5, all_products}} → {query: all_products}
            const transformedResults: Record<string, Product[]> = {};
            Object.entries(action.params.results).forEach(
              ([query, data]: [string, any]) => {
                // 새 구조에서 all_products 추출
                if (
                  data &&
                  typeof data === "object" &&
                  "all_products" in data
                ) {
                  transformedResults[query] = data.all_products;
                } else if (Array.isArray(data)) {
                  // 이전 구조 (배열)도 지원
                  transformedResults[query] = data;
                }
              }
            );
            setMultiSearchResults(transformedResults);
            if (queries.length > 0) {
              setSelectedMultiCategory(queries[0]);
            }
            setIsLoadingData(false);
            break;
          }

          // 데이터가 없으면 API 호출 (기존 방식)
          Promise.all(
            queries.map(async (q) => {
              try {
                const params = new URLSearchParams({
                  q: q,
                  page: "1",
                  limit: "20",
                  sort: sortBy,
                });
                const response = await fetch(
                  `${API_URL}/api/products/search?${params}`,
                  {
                    credentials: "include",
                  }
                );
                if (!response.ok) return { query: q, products: [] };
                const data = await response.json();
                return { query: q, products: data.items || [] };
              } catch (error) {
                console.error(`"${q}" 검색 오류:`, error);
                return { query: q, products: [] };
              }
            })
          )
            .then((results) => {
              const resultsByCategory: Record<string, Product[]> = {};
              results.forEach(({ query, products }) => {
                resultsByCategory[query] = products;
              });
              setMultiSearchResults(resultsByCategory);
              // 첫 번째 카테고리를 기본 선택
              if (queries.length > 0) {
                setSelectedMultiCategory(queries[0]);
              }
              setIsLoadingData(false);
            })
            .catch((error) => {
              console.error("다중 상품 검색 중 오류 발생:", error);
              setDataError("다중 상품 검색 중 오류가 발생했습니다.");
              setIsLoadingData(false);
            });
        }
        break;
      case "VIEW_ORDERS":
        setContentType("orders");
        // Tool 결과에 데이터가 있으면 사용, 없으면 API 호출
        if (action.params?.orders) {
          setOrders(action.params.orders);
          setIsLoadingData(false);
        } else {
          fetchOrders();
        }
        // 에러 처리 (로그인 필요 등)
        if (action.params?.error) {
          setDataError(action.params.error);
          setIsLoadingData(false);
        }
        break;
      case "VIEW_CART":
        setContentType("cart");
        // Tool 결과에 데이터가 있으면 사용, 없으면 API 호출
        if (action.params?.items) {
          setCartItems(action.params.items);
          setIsLoadingData(false);
        } else {
          fetchCart();
        }
        // 에러 처리 (로그인 필요 등)
        if (action.params?.error) {
          setDataError(action.params.error);
          setIsLoadingData(false);
        }
        // 장바구니 카운트 업데이트 (헤더의 장바구니 뱃지)
        refreshCart();
        break;
      case "TRACK_DELIVERY":
        setContentType("orders");
        // 직접 fetchOrders 호출
        fetchOrders();
        break;
      case "VIEW_WISHLIST":
        setContentType("wishlist");
        // Tool 결과에 데이터가 있으면 사용, 없으면 API 호출
        if (action.params?.items) {
          setWishlistItems(action.params.items);
          setIsLoadingData(false);
        } else {
          fetchWishlist();
        }
        // 에러 처리 (로그인 필요 등)
        if (action.params?.error) {
          setDataError(action.params.error);
          setIsLoadingData(false);
        }
        break;
      case "VIEW_REORDER_OPTIONS":
        // 재주문 옵션 표시 - 과거 주문 상품을 상품 카드로 표시
        setContentType("reorder");
        if (action.params?.products && Array.isArray(action.params.products)) {
          console.log(
            "Processing VIEW_REORDER_OPTIONS with products:",
            action.params.products
          );
          setProducts(action.params.products);
          setCurrentSearchQuery(
            action.params.keyword
              ? `재주문: ${action.params.keyword}`
              : "재주문 옵션"
          );
          setIsLoadingData(false);
        }
        // 에러 처리
        if (action.params?.error) {
          setDataError(action.params.error);
          setIsLoadingData(false);
        }
        break;
      case "VIEW_CLAIM_HISTORY":
        // 반품/취소 내역 페이지 표시
        setContentType("claimHistory");
        setIsLoadingData(false);
        break;
      case "VIEW_REVIEWS":
        // 리뷰 검색 결과 - 자동으로 ProductDetailPage로 이동
        {
          const { product_id, reviewIds, keywords } = action.params;

          console.log("[VIEW_REVIEWS] 액션 실행:", {
            product_id,
            reviewIds,
            keywords,
          });

          if (!product_id) {
            console.error("[VIEW_REVIEWS] product_id 누락");
            setIsLoadingData(false);
            break;
          }

          // URL 파라미터 구성
          const params = new URLSearchParams({ tab: "reviews" });

          if (reviewIds && Array.isArray(reviewIds) && reviewIds.length > 0) {
            params.set("reviewIds", reviewIds.join(","));
            console.log(
              "[VIEW_REVIEWS] 리뷰 하이라이트:",
              reviewIds.length,
              "개"
            );
          }

          if (keywords) {
            params.set("keywords", keywords);
            console.log("[VIEW_REVIEWS] 키워드 필터:", keywords);
          }

          const finalUrl = `/product/${product_id}?${params.toString()}`;
          console.log("[VIEW_REVIEWS] 이동:", finalUrl);

          // 복원 모드일 때는 navigate 스킵 (원치 않는 페이지 이동 방지)
          if (isRestoringMode) {
            console.log("[VIEW_REVIEWS] ⏸️ 복원 모드 - 페이지 이동 스킵");
            setIsLoadingData(false);
            break;
          }

          // 자동으로 ProductDetailPage로 이동
          navigate(finalUrl);
          setIsLoadingData(false);
        }
        break;
      case "CHAT":
      case "ERROR":
      default:
        // 로딩 상태 해제 (채팅 완료)
        // contentType은 건드리지 않아 이전 화면(검색 결과 등) 유지
        setIsLoadingData(false);
        break;
    }
  };

  // 스트리밍 방식 검색
  const handleSearchStream = async (query: string) => {
    const trimmed = query.trim();
    if ((!trimmed && uploadedImages.length === 0) || isLoading) {
      return;
    }

    const userMessage: ChatMessage = {
      role: "user",
      content: trimmed || "[이미지 검색]",
      images:
        uploadedImages.length > 0
          ? uploadedImages.map((img) => img.preview)
          : undefined,
    };
    setMessages((prev) => [...prev, userMessage]);
    setSearchInput("");
    setIsLoading(true);
    setIsStreaming(true); // 스트리밍 시작
    // contentType과 isLoadingData는 Action에서 결정하도록 초기화하지 않음

    // Assistant 메시지를 위한 임시 상태
    let accumulatedText = "";
    let lastUpdateTime = 0;
    const THROTTLE_MS = 16; // 16ms = 60fps, 부드러운 스트리밍

    // 이미지 참조 저장 (에러 시에도 정리 보장)
    const imagesToCleanup = [...uploadedImages];

    // 현재 상품 정보 추출 (위젯에서 상품 페이지에 있을 때)
    let currentProductId: string | undefined;
    const productMatch = location.pathname.match(/^\/product\/([^/]+)/);
    if (productMatch) {
      currentProductId = productMatch[1];
    }

    try {
      // 이미지 데이터 준비
      const imageData = await Promise.all(
        uploadedImages.map(async (img) => ({
          mime_type: getMimeType(img.file),
          data: img.base64 || (await fileToBase64(img.file)),
        }))
      );

      const requestBody: any = {
        message: trimmed || "이 이미지와 비슷한 상품을 찾아줘",
        conversation_id: conversationId || undefined,
      };

      if (imageData.length > 0) {
        requestBody.images = imageData;
      }

      // 현재 보고 있는 상품 ID 전달
      if (currentProductId) {
        requestBody.current_product_id = currentProductId;
      }

      // Fetch를 사용한 SSE 스트리밍 (401 시 토큰 갱신 후 재시도)
      const fetchStream = async () => {
        return fetch(`${API_URL}/api/chat/stream`, {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(requestBody),
        });
      };

      let response = await fetchStream();

      // 401이면 토큰 갱신 후 재시도 (공통 함수 사용)
      if (response.status === 401) {
        try {
          await refreshAccessToken();
          response = await fetchStream();

          // 재시도 후에도 401이면 에러 throw (catch에서 로그아웃 처리)
          if (response.status === 401) {
            throw new Error("인증이 만료되었습니다. 다시 로그인해주세요.");
          }
        } catch (refreshErr) {
          // refreshAccessToken 실패 또는 재시도 후 401 - 한 곳에서만 로그아웃 처리
          handleAuthFailure(logout);
          throw refreshErr;
        }
      }

      if (!response.ok) {
        throw new Error(`AI 응답 실패 (상태: ${response.status})`);
      }

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();

      if (!reader) {
        throw new Error("스트림을 읽을 수 없습니다");
      }

      // Assistant 메시지 placeholder 추가
      setMessages((prev) => [...prev, { role: "assistant", content: "" }]);

      let buffer = "";

      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || ""; // 마지막 불완전한 줄은 다음 반복으로

          for (const line of lines) {
            if (!line.trim()) continue;

            if (line.startsWith("event:")) {
              continue;
            }

            if (line.startsWith("data:")) {
              const dataStr = line.substring(5).trim();
              if (!dataStr) continue;

              try {
                const data = JSON.parse(dataStr);

                // 툴 정보 수신 - 위젯 모드에서 페이지 이동 판단
                if (data.tool_info) {
                  const toolName = data.tool_info.name;
                  console.log("[Stream] 사용할 툴:", toolName);

                  // 위젯 모드이고 리뷰 툴이 아니면 페이지로 이동
                  if (variant === "widget" && toolName !== "search_reviews") {
                    console.log("[Widget] 상품 검색 툴 감지 → 페이지로 이동");

                    // 스트림 중단
                    try {
                      await reader.cancel();
                    } catch (e) {
                      console.error("Reader cancel error:", e);
                    }

                    // 페이지 이동
                    navigate("/aisearch", { state: { query: trimmed } });
                    return; // 함수 종료
                  }

                  // 리뷰 툴이면 계속 진행
                  console.log("[Widget] 리뷰 툴 감지 → 위젯에서 계속 진행");
                }

                if (data.text) {
                  // 텍스트 델타 수신 - 단순 쓰로틀링 (30ms)
                  accumulatedText += data.text;

                  const now = performance.now();
                  if (now - lastUpdateTime >= THROTTLE_MS) {
                    lastUpdateTime = now;

                    setMessages((prev) => {
                      const newMessages = [...prev];
                      newMessages[prev.length - 1] = {
                        role: "assistant",
                        content: accumulatedText,
                      };
                      return newMessages;
                    });
                  }
                } else if (data.action) {
                  // Action 수신 - 즉시 화면에 표시 (백엔드에서 변환 완료)
                  handleAction(data.action);
                } else if (data.conversation_id) {
                  // 완료 메시지 - conversation_id 반영
                  setConversationId(data.conversation_id);
                } else if (data.error) {
                  // 에러 메시지 - 안전한 체크 포함
                  console.error("Stream error:", data.error);
                  setMessages((prev) => {
                    if (prev.length === 0) return prev;

                    const newMessages = [...prev];
                    const lastIndex = newMessages.length - 1;

                    if (newMessages[lastIndex].role === "assistant") {
                      newMessages[lastIndex] = {
                        ...newMessages[lastIndex],
                        content: data.error,
                      };
                    }

                    return newMessages;
                  });
                }
              } catch (parseError) {
                console.error("JSON parse error:", parseError);
              }
            }
          }
        }
      } finally {
        // 스트림 리더 정리 (메모리 누수 방지)
        try {
          try {
            await reader.cancel();
          } finally {
            // cancel 실패해도 lock은 반드시 해제
            reader.releaseLock();
          }
        } catch (error) {
          console.error("Reader cleanup error:", error);
        }

        // 마지막 텍스트 업데이트 보장 (안전한 체크 포함)
        setMessages((prev) => {
          if (prev.length === 0) return prev;

          const newMessages = [...prev];
          const lastIndex = newMessages.length - 1;

          if (newMessages[lastIndex].role === "assistant") {
            newMessages[lastIndex] = {
              ...newMessages[lastIndex],
              content: accumulatedText,
            };
          }

          return newMessages;
        });
      }

      // 스트림 완료 - action은 이미 즉시 처리됨
      // 추가 처리 불필요
    } catch (error) {
      console.error("AI 검색 오류:", error);

      let errorContent =
        "죄송합니다. AI 응답을 가져오는 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요.";

      // Fetch API 에러 처리
      if (error instanceof Error) {
        errorContent = error.message || errorContent;
      }

      // 에러 메시지 추가 (이미 assistant placeholder가 있으면 업데이트, 없으면 추가)
      setMessages((prev) => {
        const lastMessage = prev[prev.length - 1];
        if (lastMessage && lastMessage.role === "assistant") {
          // 이미 있는 메시지 업데이트
          const newMessages = [...prev];
          newMessages[newMessages.length - 1] = {
            role: "assistant",
            content: errorContent,
          };
          return newMessages;
        } else {
          // 새 메시지 추가
          return [...prev, { role: "assistant", content: errorContent }];
        }
      });
    } finally {
      // 이미지 메모리 정리 (항상 실행)
      imagesToCleanup.forEach((img) => URL.revokeObjectURL(img.preview));
      setUploadedImages([]);

      // 상태 정리
      setIsLoading(false);
      setIsLoadingData(false);
      setIsStreaming(false);
    }
  };

  // 기존 방식 검색 (백업용 - 필요시 사용)
  const handleSearch = async (query: string) => {
    const trimmed = query.trim();
    if ((!trimmed && uploadedImages.length === 0) || isLoading) {
      return;
    }
    console.log("AI search query:", trimmed);
    console.log("Images:", uploadedImages.length);

    const userMessage: ChatMessage = {
      role: "user",
      content: trimmed || "[이미지 검색]",
      images:
        uploadedImages.length > 0
          ? uploadedImages.map((img) => img.preview)
          : undefined,
    };
    setMessages((prev) => [...prev, userMessage]);
    setSearchInput("");
    setIsLoading(true);
    setIsLoadingData(true);
    setContentType("idle");

    try {
      // 이미지 데이터 준비
      const imageData = await Promise.all(
        uploadedImages.map(async (img) => ({
          mime_type: getMimeType(img.file),
          data: img.base64 || (await fileToBase64(img.file)),
        }))
      );

      const requestBody: any = {
        message: trimmed || "이 이미지와 비슷한 상품을 찾아줘",
        // user_id는 백엔드가 JWT 쿠키에서 자동 추출
        conversation_id: conversationId || undefined,
      };

      if (imageData.length > 0) {
        requestBody.images = imageData;
      }

      // 백엔드 API 호출 (axios 인터셉터로 자동 토큰 갱신)
      const response = await axios.post(`${API_URL}/api/chat`, requestBody, {
        withCredentials: true,
      });

      const data = response.data;

      // conversation_id 저장
      if (data.conversation_id) {
        setConversationId(data.conversation_id);
      }

      const assistantReply: ChatMessage = {
        role: "assistant",
        content: data.reply || "응답을 받지 못했습니다.",
      };
      setMessages((prev) => [...prev, assistantReply]);

      // Action 처리
      if (data.action) {
        handleAction(data.action);
      }

      // 이미지 정리
      uploadedImages.forEach((img) => URL.revokeObjectURL(img.preview));
      setUploadedImages([]);
    } catch (error) {
      console.error("AI 검색 오류:", error);

      // 백엔드에서 전달한 에러 메시지 또는 기본 메시지
      let errorContent =
        "죄송합니다. AI 응답을 가져오는 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요.";

      if (error instanceof Error) {
        // axios 에러의 경우 response에서 메시지 추출
        const axiosError = error as any;
        if (axiosError.response?.data?.reply) {
          errorContent = axiosError.response.data.reply;
        } else if (axiosError.response?.data?.error_detail) {
          // DEBUG_MODE일 때 상세 에러
          errorContent += `\n\n상세 오류: ${axiosError.response.data.error_detail}`;
        }
      }

      const errorMessage: ChatMessage = {
        role: "assistant",
        content: errorContent,
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleExampleClick = (example: string) => {
    setSearchInput(example);
    handleSearchStream(example); // 스트리밍 버전 사용
  };

  // 채팅 메시지 자동 스크롤
  useEffect(() => {
    if (skipAutoScrollRef.current) {
      skipAutoScrollRef.current = false;
      return;
    }
    if (messagesEndRef.current) {
      // 스트리밍 중에는 instant로 더 빠르게
      messagesEndRef.current.scrollIntoView({
        behavior: isStreaming ? "instant" : "smooth",
      });
    }
  }, [messages, isStreaming]);

  // 최신 대화/결과 복원 함수 (명시적 호출 또는 자동 복원에 사용)
  const restoreLatest = useCallback(
    async (withResults: boolean = true) => {
      if (!currentUser?.id) {
        setIsRestoringState(false);
        return;
      }

      // 중복 실행 방지 (ref 사용으로 의존성 제거)
      if (isRestoringLatestRef.current) {
        console.log("[restoreLatest] 이미 복원 중, 스킵");
        return;
      }

      // 이미 메시지가 있으면 복원하지 않음
      if (messages.length > 0) {
        console.log("[restoreLatest] 이미 메시지 있음, 스킵");
        setIsRestoringState(false);
        return;
      }

      isRestoringLatestRef.current = true;
      setIsRestoringState(true);
      try {
        const [historyRes, resultsRes] = await Promise.all([
          axios.get(`${API_URL}/api/chat/history/latest`, {
            withCredentials: true,
          }),
          axios.get(`${API_URL}/api/chat/latest_results`, {
            withCredentials: true,
          }),
        ]);

        // axios는 자동으로 2xx 외의 상태 코드는 에러를 던지고
        // 401 에러는 App.tsx의 인터셉터가 자동으로 처리합니다
        const historyData = historyRes.data;
        if (historyData.messages?.length) {
          setMessages(historyData.messages);
          if (historyData.conversation_id)
            setConversationId(historyData.conversation_id);
        }

        if (withResults) {
          const resultsData = resultsRes.data;
          if (resultsData.payload) {
            // 복원 모드로 handleAction 호출 (원치 않는 페이지 이동 방지)
            handleAction(resultsData.payload, true);
          } else if (resultsData.products?.length) {
            setProducts(resultsData.products);
            if (contentType === "idle") {
              setContentType("products");
            }
          }
        }
      } catch (e) {
        console.error("[AI Search] restore failed", e);
      } finally {
        setIsRestoringState(false);
        isRestoringLatestRef.current = false;
      }
    },
    [contentType, currentUser?.id, messages.length]
  );

  const fetchConversationList = useCallback(async () => {
    if (!currentUser?.id) return [];
    try {
      const res = await axios.get(`${API_URL}/api/chat/conversations`, {
        withCredentials: true,
      });
      const convs = Array.isArray(res.data.conversations)
        ? (res.data.conversations as string[])
        : [];
      setConversationList(convs);
      return convs;
    } catch (e) {
      console.error("[AI Search] failed to fetch conversation list", e);
    }
    return [];
  }, [currentUser?.id]);

  const loadPreviousConversation = useCallback(
    async (scrollTriggered: boolean = false) => {
      if (
        !currentUser ||
        isRestoringLatestRef.current ||
        isRestoringState ||
        isFetchingPrevRef.current
      )
        return;
      isFetchingPrevRef.current = true;

      let prevScrollTop = 0;
      let prevScrollHeight = 0;
      if (scrollTriggered && chatContainerRef.current) {
        prevScrollTop = chatContainerRef.current.scrollTop;
        prevScrollHeight = chatContainerRef.current.scrollHeight;
      }

      let list = conversationList;
      if (list.length === 0) {
        list = await fetchConversationList();
        setPrevConversationIndex(1); // 초기화: index 1부터 이전 대화
      }
      if (list.length < 2 || prevConversationIndex >= list.length) {
        isFetchingPrevRef.current = false;
        return;
      }
      const targetConvId = list[prevConversationIndex];
      setPrevConversationIndex(prevConversationIndex + 1);
      isRestoringLatestRef.current = true;
      try {
        const res = await axios.get(
          `${API_URL}/api/chat/history/${targetConvId}`,
          { withCredentials: true }
        );
        if (res.data.messages) {
          // 자동 스크롤 막기 (버튼/스크롤 공통)
          skipAutoScrollRef.current = true;
          setMessages((prev) => [...res.data.messages, ...prev]);
          if (scrollTriggered) {
            // 앞에 prepend한 만큼 스크롤 위치 보정
            requestAnimationFrame(() => {
              const container = chatContainerRef.current;
              if (!container) return;
              const newHeight = container.scrollHeight;
              const diff = newHeight - prevScrollHeight;
              container.scrollTop = prevScrollTop + diff;
            });
          }
        }
      } catch (e) {
        console.error("[AI Search] 이전 대화 불러오기 실패", e);
      } finally {
        isRestoringLatestRef.current = false;
        isFetchingPrevRef.current = false;
      }
    },
    [
      conversationList,
      currentUser?.id,
      fetchConversationList,
      isRestoringState,
      prevConversationIndex,
    ]
  );

  // 새 검색 경로로 진입했는지 표시 (헤더에서 query 전달 시 true)
  const ignoreAutoRestoreRef = useRef(false);
  // sessionStorage 복원 완료 여부 (불필요한 effect 재실행 방지)
  const hasRestoredFromSessionRef = useRef(false);

  // currentUser가 변경될 때 (로그인/로그아웃) state 초기화
  const prevUserIdRef = useRef<string | null | undefined>(undefined);
  const authInitializedRef = useRef<boolean>(false);
  useEffect(() => {
    // 인증 로딩 중이면 대기 (인증 상태 확정 후에만 처리)
    if (authLoading) {
      return;
    }

    const currentUserId = currentUser?.id ?? null;

    // 인증 체크 완료 후 첫 실행: 초기값 설정만 하고 리턴
    if (!authInitializedRef.current) {
      authInitializedRef.current = true;
      prevUserIdRef.current = currentUserId;
      console.log("[AI Search] Auth initialized, user:", currentUserId ? "logged in" : "guest");
      return;
    }

    const prevUserId = prevUserIdRef.current;

    // user_id가 변경된 경우 (로그아웃/계정 변경)
    if (prevUserId !== currentUserId) {
      console.log("[AI Search] User changed, resetting state:", prevUserId, "→", currentUserId);
      // 대화 관련 state 초기화
      setMessages([]);
      setProducts([]);
      setOrders([]);
      setCartItems([]);
      setWishlistItems([]);
      setConversationId("");
      setContentType("idle");
      setMultiSearchResults({});
      setMultiSearchQueries([]);
      setSelectedMultiCategory("");
      setConversationList([]);
      setPrevConversationIndex(1);
      setIsLoading(false);
      setIsStreaming(false);
      setDataError(null);
      setSearchInput("");
      setUploadedImages([]);

      // 새 유저의 sessionStorage 복원을 위해 ref 초기화
      hasRestoredFromSessionRef.current = false;

      prevUserIdRef.current = currentUserId;
    }
  }, [authLoading, currentUser?.id]);

  // sessionStorage에 상태 저장 함수 (명시적 호출용)
  const saveToSessionStorage = useCallback(() => {
    const stateKey = `ai-chat-state-${currentUser?.id || "guest"}`;
    const stateToSave = {
      messages,
      conversationId,
      products,
      orders,
      cartItems,
      wishlistItems,
      contentType,
      multiSearchResults,
      multiSearchQueries,
      selectedMultiCategory,
      currentSearchQuery,
      // isLoading, isLoadingData는 UI 상태이므로 저장하지 않음 (복원 시 항상 false로 시작)
    };

    try {
      sessionStorage.setItem(stateKey, JSON.stringify(stateToSave));
      console.log("[sessionStorage] 상태 저장:", {
        messageCount: messages.length,
        productCount: products.length,
        lastMessage: messages[messages.length - 1]?.content?.substring(0, 50),
      });
    } catch (error) {
      console.error("[sessionStorage] 상태 저장 실패:", error);
    }
  }, [
    messages,
    conversationId,
    products,
    orders,
    cartItems,
    wishlistItems,
    contentType,
    multiSearchResults,
    multiSearchQueries,
    selectedMultiCategory,
    currentSearchQuery,
    currentUser?.id,
  ]);

  // saveToSessionStorage 함수를 ref에 저장 (클로저 문제 해결)
  useEffect(() => {
    saveToSessionStorageRef.current = saveToSessionStorage;
  }, [saveToSessionStorage]);

  // isStreaming 상태를 ref에 동기화 (클로저 문제 해결)
  useEffect(() => {
    isStreamingRef.current = isStreaming;
  }, [isStreaming]);

  // sessionStorage에 상태 저장 (위젯 ↔ 페이지 간 대화 연속성 보장)
  useEffect(() => {
    // 첫 마운트 시에는 저장하지 않음 (빈 초기 상태로 덮어쓰는 것을 방지)
    if (isFirstMountRef.current) {
      isFirstMountRef.current = false;
      return;
    }

    // 복원 중일 때는 저장하지 않음
    if (!isRestoringState) {
      saveToSessionStorage();
    }
  }, [saveToSessionStorage, isRestoringState]);

  // sessionStorage에서 상태 복원 (최우선 시도, Redis보다 빠름)
  useEffect(() => {
    // 인증 로딩 중이면 대기 (올바른 user id로 복원하기 위해)
    if (authLoading) {
      return;
    }

    // 이미 복원 완료된 경우 스킵 (불필요한 effect 재실행 방지)
    if (hasRestoredFromSessionRef.current) {
      return;
    }

    const stateKey = `ai-chat-state-${currentUser?.id || "guest"}`;

    try {
      const saved = sessionStorage.getItem(stateKey);

      // incomingQuery가 있으면 복원 스킵 (새 검색)
      if (saved && !incomingQuery) {
        const state = JSON.parse(saved);

        // 복원할 대화가 있을 때만 복원
        if (state.messages && state.messages.length > 0) {
          console.log(
            "[sessionStorage] 상태 복원:",
            state.messages.length,
            "개 메시지"
          );

          // startTransition으로 감싸서 렌더링 우선순위 조정
          startTransition(() => {
            setMessages(state.messages || []);
            setConversationId(state.conversationId || "");
            setProducts(state.products || []);
            setOrders(state.orders || []);
            setCartItems(state.cartItems || []);
            setWishlistItems(state.wishlistItems || []);
            setContentType(state.contentType || "idle");
            setMultiSearchResults(state.multiSearchResults || {});
            setMultiSearchQueries(state.multiSearchQueries || []);
            setSelectedMultiCategory(state.selectedMultiCategory || "");
            setCurrentSearchQuery(state.currentSearchQuery || "");
            // isLoading, isLoadingData는 복원하지 않음 (항상 기본값 false 사용)
          });

          // sessionStorage 복원 성공 시 Redis 복원 스킵
          ignoreAutoRestoreRef.current = true;
        }
      }

      // 복원 시도 완료 표시 (성공/실패 상관없이)
      hasRestoredFromSessionRef.current = true;
    } catch (error) {
      console.error("[sessionStorage] 상태 복원 실패:", error);
      hasRestoredFromSessionRef.current = true;
    }
  }, [authLoading, currentUser?.id, incomingQuery]);

  // 상태 복원 (새로고침/뒤로가기 재진입 시 자동, 새 검색 진입 시 스킵)
  useEffect(() => {
    // 인증 로딩 중이면 대기 (인증 상태 확정 후에만 처리)
    if (authLoading) {
      return;
    }

    if (incomingQuery) {
      // 다른 페이지에서 AI 검색 요청을 갖고 진입한 경우: 자동 복원 스킵
      setIsRestoringState(false);
      ignoreAutoRestoreRef.current = true;
      return;
    }
    if (ignoreAutoRestoreRef.current) {
      setIsRestoringState(false);
      return;
    }
    // 중복 방지: 이미 메시지가 있으면 복원하지 않음
    if (messages.length > 0) {
      setIsRestoringState(false);
      return;
    }
    // 새로고침/뒤로가기 등 state가 없을 때만 자동 복원
    // currentUser가 null이면 guest, 객체면 로그인 사용자
    restoreLatest(true);
  }, [authLoading, incomingQuery, currentUser, messages.length, restoreLatest]);

  // 채팅 영역 상단 스크롤 시 이전 대화 자동 로드
  useEffect(() => {
    const container = chatContainerRef.current;
    if (!container) return;

    const onScroll = () => {
      if (container.scrollTop === 0) {
        loadPreviousConversation(true);
      }
    };

    // Wheel 이벤트로 오버스크롤 감지 (스크롤이 없을 때도 작동)
    const onWheel = (e: WheelEvent) => {
      // 위로 스크롤 시도 && 이미 맨 위에 있을 때
      if (e.deltaY < 0 && container.scrollTop === 0) {
        loadPreviousConversation(true);
      }
    };

    container.addEventListener("scroll", onScroll);
    container.addEventListener("wheel", onWheel, { passive: true });

    return () => {
      container.removeEventListener("scroll", onScroll);
      container.removeEventListener("wheel", onWheel);
    };
  }, [loadPreviousConversation]);

  // 컴포넌트 언마운트 시 모든 Object URL 정리 (메모리 누수 방지)
  useEffect(() => {
    return () => {
      // 컴포넌트 언마운트 시 모든 업로드된 이미지의 Object URL 정리
      uploadedImages.forEach((img) => URL.revokeObjectURL(img.preview));
    };
  }, [uploadedImages]);

  // 이미지 붙여넣기 이벤트 리스너
  useEffect(() => {
    const handlePaste = async (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;

      for (let i = 0; i < items.length; i++) {
        if (items[i].type.indexOf("image") !== -1) {
          e.preventDefault();
          const file = items[i].getAsFile();
          if (file) {
            await handleImageAdd(file);
          }
        }
      }
    };

    document.addEventListener("paste", handlePaste);
    return () => document.removeEventListener("paste", handlePaste);
  }, []);

  // 로딩 중 애니메이션 단계 관리 (5초마다 순회: ai_main1 -> last -> main2 -> last)
  useEffect(() => {
    if (!isLoading) {
      setAnimationStep(0); // 로딩 종료 시 초기화
      animationIndexRef.current = 0; // ref도 초기화
      return;
    }

    // 순환 순서: ai_main1(1) -> last(2) -> main2(0) -> last(2) -> ...
    const animationSequence: (0 | 1 | 2)[] = [1, 2, 0, 2];
    animationIndexRef.current = 0;

    // 초기 애니메이션 설정
    setAnimationStep(animationSequence[0]);
    animationIndexRef.current = 1;

    // 5초마다 다음 애니메이션으로 변경 (useRef로 클로저 문제 해결)
    const interval = setInterval(() => {
      setAnimationStep(animationSequence[animationIndexRef.current]);
      animationIndexRef.current =
        (animationIndexRef.current + 1) % animationSequence.length;
    }, 5000);

    return () => {
      clearInterval(interval);
    };
  }, [isLoading]);

  // contentType 변경 시 데이터 로드 (상태 복원 중이 아닐 때만)
  // sortBy 변경 시 products 초기화 및 재검색
  useEffect(() => {
    if (contentType === "products" && currentSearchQuery && !isRestoringState) {
      setProducts([]);
      fetchProducts(currentSearchQuery);
    }
  }, [
    sortBy,
    contentType,
    currentSearchQuery,
    isRestoringState,
    fetchProducts,
  ]);

  useEffect(() => {
    if (isRestoringState) return; // 복원 중이면 API 호출 안 함

    if (contentType === "orders") {
      fetchOrders();
    } else if (contentType === "cart") {
      fetchCart();
    } else if (contentType === "wishlist") {
      fetchWishlist();
    }
  }, [contentType, isRestoringState]);

  // Header에서 전달된 검색어 자동 실행
  useEffect(() => {
    const state = location.state as { query?: string } | null;
    if (state?.query) {
      // query 추출 (state 초기화 전에)
      const queryToSearch = state.query;

      // state 초기화를 먼저 실행 (재실행 방지)
      navigate(location.pathname, { replace: true, state: {} });

      // 새 검색 요청이 들어오면 화면을 초기화하고 새 검색만 실행 (이전 대화는 버튼으로 수동 복원)
      setMessages([]);
      setConversationId("");
      setProducts([]);
      setMultiSearchResults({});
      setSelectedMultiCategory("");
      setContentType("idle");
      setDataError(null);
      setCurrentSearchQuery(queryToSearch);
      ignoreAutoRestoreRef.current = true; // 이후 자동 복원 금지

      // 다음 틱에 검색 실행 (state 초기화 후)
      setTimeout(() => {
        handleSearchStream(queryToSearch);
      }, 0);
    }
  }, [location.pathname, location.state]);

  const isWidget = variant === "widget";

  return (
    <div
      className={`flex flex-col bg-brand-main ${
        isWidget
          ? "h-full w-full rounded-[32px] shadow-[0_6px_10px_rgba(0,0,0,0.3)]"
          : "h-screen"
      }`}
    >
      {!isWidget && (
        <>
          {/* Header (fixed position) */}
          <Header isFixed={true} hideHeader={false} />
        </>
      )}

      {/* 메인 콘텐츠 영역 */}
      <div
        className={`flex flex-1 min-h-0 overflow-hidden ${
          isWidget
            ? "rounded-[32px] border border-white/10"
            : "mt-[145px] transition-all duration-300"
        }`}
      >
        {/* 좌측 결과 영역 */}
        <div
          ref={resultsContainerRef}
          className={`flex-1 overflow-y-auto custom-scrollbar custom-scrollbar bg-gradient-to-b from-gray-200 via-gray-100 to-gray-50 ${
            isWidget ? "hidden" : ""
          }`}
        >
          {contentType === "idle" && (
            <div className="flex h-full flex-col items-center justify-center px-6 py-12 md:px-8">
              {isLoading ? (
                <div className="flex flex-col items-center justify-center">
                  <div
                    key={animationStep}
                    style={{
                      width: "300px",
                      height: "300px",
                      marginBottom: "24px",
                      animation: "slideInRight 4.5s ease-in-out forwards",
                    }}
                  >
                    <Lottie
                      animationData={
                        animationStep === 0
                          ? main2Animation
                          : animationStep === 1
                          ? ai_main1Animation
                          : lastAnimation
                      }
                      loop={true}
                      autoplay={true}
                      style={{ width: "100%", height: "100%" }}
                    />
                  </div>
                  <span className="text-gray-600">
                    AI가 답변을 준비 중입니다...
                  </span>
                </div>
              ) : (
                <></>
              )}
            </div>
          )}

          {/* 단일 상품 검색 결과 */}
          {contentType === "products" && (
            <div className="p-6 bg-brand-main">
              {isLoadingData ? (
                <div className="flex items-center justify-center py-20">
                  <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
                  <span className="ml-3 text-gray-600">
                    상품을 검색하고 잇습니다...
                  </span>
                </div>
              ) : dataError ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">{dataError}</p>
                </div>
              ) : products.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">검색 결과가 없습니다.</p>
                </div>
              ) : (
                <div className="space-y-10">
                  {recommendationSlides.length > 0 && (
                    <div className="relative overflow-hidden rounded-2xl border border-gray-200 bg-gradient-to-br from-[#f7f7f7] via-[#f3f1ef] to-[#e9e3dc] text-gray-900 shadow-[0_6px_18px_rgba(0,0,0,0.12)]">
                      <div className="absolute inset-0 bg-[radial-gradient(circle_at_20%_20%,rgba(255,150,80,0.07),transparent_32%),radial-gradient(circle_at_80%_0%,rgba(255,190,140,0.09),transparent_30%),radial-gradient(circle_at_60%_90%,rgba(255,170,90,0.09),transparent_35%)]" />
                      <div className="relative flex flex-col gap-4 px-6 py-6 md:px-8">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div>
                            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.1em] text-brand-orange">
                              Accio 추천
                            </div>
                            <h3 className="mt-2  text-xl font-semibold leading-tight text-gray-900">
                              최신 검색을 반영한 추천 상품
                            </h3>
                            {currentSearchQuery && (
                              <p className="mt-1 text-sm text-gray-600">
                                &quot;{currentSearchQuery}&quot; 베이스로
                                골랐어요.
                              </p>
                            )}
                          </div>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={goToPrevRecommendation}
                              className="flex h-10 w-10 items-center justify-center rounded-full border border-gray-300 bg-gray-100 text-gray-700 shadow-sm hover:bg-gray-200"
                            >
                              <ChevronLeft className="h-4 w-4" />
                            </button>
                            <div className="rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-700 shadow-sm">
                              {activeRecommendationIndex + 1} /{" "}
                              {recommendationSlides.length}
                            </div>
                            <button
                              type="button"
                              onClick={goToNextRecommendation}
                              className="flex h-10 w-10 items-center justify-center rounded-full border border-gray-300 bg-gray-100 text-gray-700 shadow-sm hover:bg-gray-200"
                            >
                              <ChevronRight className="h-4 w-4" />
                            </button>
                          </div>
                        </div>

                        <div
                          className="relative"
                          onMouseEnter={() => setIsRecommendationHovered(true)}
                          onMouseLeave={() => setIsRecommendationHovered(false)}
                        >
                          <div className="overflow-hidden">
                            <div
                              className="flex transition-transform duration-500 ease-[cubic-bezier(0.33,1,0.68,1)]"
                              style={{
                                transform: `translateX(-${
                                  activeRecommendationIndex * 100
                                }%)`,
                              }}
                            >
                              {recommendationSlides.map((slide, slideIndex) => (
                                <div
                                  key={`slide-${slideIndex}`}
                                  className="grid min-w-full grid-cols-1 gap-4 md:grid-cols-3 grid-rows-2"
                                >
                                  {slide.map((product) => {
                                    return (
                                      <button
                                        key={product.id}
                                        type="button"
                                        onClick={() =>
                                          handleProductClick(product.id)
                                        }
                                        className="group relative flex flex-col items-start overflow-hidden rounded-sm border border-gray-200 bg-gray-50 p-4 text-left text-gray-900 transition duration-300 hover:border-gray-300 hover:bg-gray-100"
                                      >
                                        <div className="flex w-full items-center gap-4">
                                          <div
                                            className={
                                              RECOMMENDATION_IMAGE_CLASS
                                            }
                                          >
                                            <ImageWithFallback
                                              src={getProductImage(product)}
                                              alt={product.name}
                                              className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                                            />
                                          </div>
                                          <div className="min-w-0 flex-1 space-y-2">
                                            <p className="line-clamp-2 text-sm font-semibold text-gray-900">
                                              {product.name}
                                            </p>
                                            <div className="flex flex-wrap items-center gap-2 text-xs text-gray-900">
                                              <span className="font-bold text-gray-900">
                                                {(
                                                  product.price ?? 0
                                                ).toLocaleString()}
                                                원
                                              </span>
                                              {(product.rating ?? 0) > 0 && (
                                                <span className="flex items-center gap-1 rounded-full bg-gray-100 px-2 py-0.5">
                                                  <Star className="h-3 w-3 fill-brand-orange text-brand-orange" />
                                                  {(
                                                    product.rating ?? 0
                                                  ).toFixed(1)}
                                                  {product.reviewCount !==
                                                    undefined && (
                                                    <span className="text-[10px] text-gray-500">
                                                      (
                                                      {product.reviewCount > 999
                                                        ? "999+"
                                                        : product.reviewCount}
                                                      )
                                                    </span>
                                                  )}
                                                </span>
                                              )}
                                            </div>
                                            {product.brand && (
                                              <span className="text-[11px] uppercase tracking-wide text-gray-500">
                                                {product.brand}
                                              </span>
                                            )}
                                          </div>
                                        </div>
                                      </button>
                                    );
                                  })}
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="rounded-[32px] border border-gray-200 bg-gradient-to-br from-[#f7f7f9] via-[#f2f3f7] to-[#e2e6ee] px-6 py-8 shadow-[0_8px_24px_rgba(0,0,0,0.1)] md:px-10">
                    <div className="mb-1 flex items-center gap-2">
                      <h2 className="text-xl font-semibold text-gray-900">
                        검색 결과
                      </h2>
                    </div>
                    {currentSearchQuery && (
                      <p className="mb-6 text-sm text-gray-600">
                        &quot;{currentSearchQuery}&quot;에 대한 검색 결과
                      </p>
                    )}

                    <div className={PRODUCT_CARD_GRID_CLASS}>
                      {products.map((product) => (
                        <ProductPreviewCard
                          key={product.id}
                          product={product}
                          onOpen={handleProductClick}
                          rating={product.rating}
                          reviewCount={product.reviewCount}
                          originalPrice={product.originalPrice}
                          className={PRODUCT_CARD_CLASSNAME}
                        />
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 주문내역 */}
          {contentType === "reorder" && (
            <div className="p-6">
              <h2 className="mb-2 text-2xl font-semibold text-gray-900">
                주문 내역
              </h2>

              {isLoadingData ? (
                <div className="flex items-center justify-center py-20">
                  <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
                  <span className="ml-3 text-gray-600">
                    과거 주문을 검색하고 있습니다...
                  </span>
                </div>
              ) : dataError ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">{dataError}</p>
                </div>
              ) : products.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">과거 주문 내역이 없습니다.</p>
                </div>
              ) : (
                (() => {
                  // Group products by order_id
                  const groupedByOrder = products.reduce((acc, product) => {
                    const orderId = product.order_id;
                    if (!acc[orderId]) {
                      acc[orderId] = [];
                    }
                    acc[orderId].push(product);
                    return acc;
                  }, {} as Record<string, Product[]>);

                  return (
                    <div className="space-y-4">
                      {Object.entries(groupedByOrder).map(
                        ([orderId, orderProducts]) => (
                          <Card
                            key={orderId}
                            className="space-y-0 border border-gray-200 p-5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <p className="text-xs text-gray-500">
                                  주문번호
                                </p>
                                <p className="font-mono text-sm text-gray-800">
                                  {orderId}
                                </p>
                              </div>
                              <div className="flex items-center gap-2 text-sm text-gray-500">
                                <RotateCcw className="h-4 w-4" />
                                {orderProducts[0]?.order_date &&
                                  new Date(
                                    orderProducts[0].order_date
                                  ).toLocaleDateString("ko-KR")}
                              </div>
                            </div>

                            <Separator />

                            {/* 주문의 모든 상품 표시 */}
                            <div className="space-y-3">
                              {orderProducts.map((product) => (
                                <div
                                  key={product.id}
                                  className="flex gap-4 border border-gray-200 p-3 rounded hover:bg-gray-50 transition-colors"
                                >
                                  <div
                                    className="h-20 w-20 shrink-0 overflow-hidden rounded border border-gray-200 bg-gray-50 cursor-pointer"
                                    onClick={() =>
                                      handleProductClick(product as any)
                                    }
                                  >
                                    <ImageWithFallback
                                      src={product.image || ""}
                                      alt={product.name}
                                      className="h-full w-full object-cover"
                                    />
                                  </div>
                                  <div className="flex flex-1 flex-col justify-between">
                                    <div>
                                      <p
                                        className="text-sm font-medium text-gray-900 hover:underline cursor-pointer"
                                        onClick={() =>
                                          handleProductClick(product as any)
                                        }
                                      >
                                        {product.name}
                                      </p>
                                    </div>
                                    <div className="flex items-center justify-between mt-2">
                                      <p className="text-sm font-semibold text-gray-900">
                                        {(
                                          (product.price ?? 0) *
                                          (product.quantity ?? 1)
                                        ).toLocaleString()}
                                        원
                                      </p>
                                      {product.quantity &&
                                        product.quantity > 1 && (
                                          <p className="text-xs text-gray-500">
                                            {product.price?.toLocaleString()}원
                                            × {product.quantity}
                                          </p>
                                        )}
                                    </div>
                                  </div>
                                </div>
                              ))}
                            </div>

                            <div className="text-right border-t border-gray-100 pt-3">
                              <p className="text-sm text-gray-600">
                                상품 금액:{" "}
                                <span className="font-semibold text-gray-900">
                                  {orderProducts
                                    .reduce((sum, product) => {
                                      return (
                                        sum +
                                        (product.price ?? 0) *
                                          (product.quantity ?? 1)
                                      );
                                    }, 0)
                                    .toLocaleString()}
                                  원
                                </span>
                              </p>
                            </div>
                          </Card>
                        )
                      )}
                    </div>
                  );
                })()
              )}
            </div>
          )}
          {/* 주문 내역 */}
          {contentType === "orders" && (
            <div className="p-6">
              <h2 className="mb-6 text-2xl font-semibold text-gray-900">
                주문 내역
              </h2>

              {isLoadingData ? (
                <div className="flex items-center justify-center py-20">
                  <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
                  <span className="ml-3 text-gray-600">
                    주문 내역을 불러오고 있습니다...
                  </span>
                </div>
              ) : dataError ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">{dataError}</p>
                  {!currentUser && (
                    <Button
                      className="mt-4 bg-gray-900 text-white hover:bg-black"
                      onClick={() => navigate("/login")}
                    >
                      로그인하기
                    </Button>
                  )}
                </div>
              ) : orders.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">주문 내역이 없습니다.</p>
                </div>
              ) : (
                <div className="space-y-4">
                  {orders.map((order) => (
                    <Card
                      key={order.order_id}
                      className="space-y-4 border-gray-200 p-5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="text-xs text-gray-500">주문번호</p>
                          <p className="font-mono text-sm text-gray-800">
                            {order.order_id}
                          </p>
                        </div>
                        <div className="flex items-center gap-2 text-sm text-gray-500">
                          <RotateCcw className="h-4 w-4" />
                          {new Date(order.approved_at).toLocaleDateString(
                            "ko-KR"
                          )}
                        </div>
                        {(() => {
                          const statusDisplay = getOrderStatusDisplay(order);
                          return (
                            <Badge className={statusDisplay.color}>
                              {statusDisplay.label}
                            </Badge>
                          );
                        })()}
                      </div>

                      <Separator />

                      <div className="space-y-4">
                        {order.items && order.items.length > 0 ? (
                          order.items.map((item, idx) => (
                            <div
                              key={`${order.order_id}-${item.product_id}-${idx}`}
                              className="flex gap-4 border border-gray-100 p-4 hover:bg-gray-50 transition-colors"
                            >
                              <div
                                className="h-20 w-20 shrink-0 overflow-hidden rounded border border-gray-200 bg-gray-50 cursor-pointer"
                                onClick={() =>
                                  navigate(`/product/${item.product_id}`)
                                }
                              >
                                <ImageWithFallback
                                  src={item.image_url || ""}
                                  alt={item.product_name}
                                  className="h-full w-full object-cover"
                                />
                              </div>
                              <div className="flex flex-1 flex-col justify-between">
                                <div>
                                  <p
                                    className="text-sm font-medium text-gray-900 hover:underline cursor-pointer"
                                    onClick={() =>
                                      navigate(`/product/${item.product_id}`)
                                    }
                                  >
                                    {item.product_name}
                                  </p>
                                  <p className="text-xs text-gray-500 mt-1">
                                    {item.selected_color &&
                                      `색상: ${item.selected_color}`}
                                    {item.selected_size &&
                                      ` · 사이즈: ${item.selected_size}`}
                                  </p>
                                  <p className="text-xs text-gray-500">
                                    수량: {item.quantity}개
                                  </p>
                                </div>
                                <div className="flex items-center justify-between mt-2">
                                  <p className="text-sm font-semibold text-gray-900">
                                    {(
                                      item.price * item.quantity
                                    ).toLocaleString()}
                                    원
                                  </p>
                                </div>
                              </div>
                            </div>
                          ))
                        ) : (
                          <div className="flex gap-4 border border-gray-100 p-4">
                            <div className="flex flex-1 flex-col justify-between">
                              <div>
                                <p className="text-sm font-medium text-gray-900">
                                  {order.order_name}
                                </p>
                                <p className="text-xs text-gray-500 mt-1">
                                  결제방법: {order.payment_method}
                                </p>
                                <p className="text-xs text-gray-500">
                                  주문자: {order.customer_name}
                                </p>
                              </div>
                            </div>
                          </div>
                        )}
                      </div>

                      <Separator />

                      <div className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                          <div className="text-gray-500">
                            총 결제 금액{" "}
                            <span className="font-semibold text-gray-900">
                              {order.amount.toLocaleString()}원
                            </span>
                          </div>
                        </div>

                        <div className="flex flex-wrap gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              alert(
                                "배송 조회 기능은 마이페이지에서 이용 가능합니다."
                              );
                            }}
                            className="flex items-center gap-1"
                          >
                            <Truck className="h-3 w-3" />
                            배송 현황
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              alert(
                                "반품 신청 기능은 마이페이지에서 이용 가능합니다."
                              );
                            }}
                          >
                            반품 신청
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => navigate("/customer-service")}
                          >
                            문의하기
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            className="text-red-600 hover:text-red-700 hover:bg-red-50"
                            onClick={() => {
                              alert(
                                "주문 취소 기능은 마이페이지에서 이용 가능합니다."
                              );
                            }}
                          >
                            주문 취소
                          </Button>
                        </div>
                      </div>
                    </Card>
                  ))}
                </div>
              )}
            </div>
          )}

          {contentType === "comparison" && (
            <div className="p-6">
              <h2 className="mb-4 text-2xl font-semibold text-gray-900">
                상품 비교
              </h2>
              <div className="flex flex-col items-center justify-center py-20">
                <Package className="mb-4 h-16 w-16 text-gray-300" />
                <p className="text-gray-600">상품 비교 기능은 준비 중입니다.</p>
              </div>
            </div>
          )}

          {/* 장바구니 */}
          {contentType === "cart" && <CartPage />}

          {/* 다중 검색 결과 */}
          {contentType === "multisearch" && (
            <div className="p-6 bg-brand-main">
              {isLoadingData ? (
                <div className="flex items-center justify-center py-20">
                  <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
                  <span className="ml-3 text-gray-600">
                    상품을 검색하고 있습니다...
                  </span>
                </div>
              ) : dataError ? (
                <div className="flex flex-col items-center justify-center py-20">
                  <Package className="mb-4 h-16 w-16 text-gray-300" />
                  <p className="text-gray-600">{dataError}</p>
                </div>
              ) : (
                <div className="space-y-6 bg-brand-main">
                  {/* 대표 상품 - 각 카테고리당 1개씩 */}
                  <div className="relative overflow-hidden rounded-2xl border border-gray-200 bg-gradient-to-br from-[#f7f7f7] via-[#f3f1ef] to-[#e9e3dc] text-gray-900 shadow-[0_6px_18px_rgba(0,0,0,0.12)]">
                    <div className="absolute inset-0 bg-[radial-gradient(circle_at_20%_20%,rgba(255,150,80,0.07),transparent_32%),radial-gradient(circle_at_80%_0%,rgba(255,190,140,0.09),transparent_30%),radial-gradient(circle_at_60%_90%,rgba(255,170,90,0.09),transparent_35%)]" />
                    <div className="relative flex flex-col gap-4 px-6 py-6 md:px-8">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.1em] text-brand-orange">
                            Accio 추천
                          </div>
                          <h3 className="mt-2 text-xl font-semibold leading-tight text-gray-900">
                            카테고리별 대표 추천
                          </h3>
                          {multiSearchQueries.length > 0 && (
                            <p className="mt-1 text-sm text-gray-600">
                              검색 키워드를 바탕으로 카테고리마다 한 개씩
                              골랐어요.
                            </p>
                          )}
                        </div>
                        {multiRecommendationSlides.length > 1 && (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={goToPrevMultiRecommendation}
                              className="flex h-10 w-10 items-center justify-center rounded-full border border-gray-300 bg-gray-100 text-gray-700 shadow-sm hover:bg-gray-200"
                            >
                              <ChevronLeft className="h-4 w-4" />
                            </button>
                            <div className="rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-700 shadow-sm">
                              {activeMultiRecommendationIndex + 1} /{" "}
                              {multiRecommendationSlides.length}
                            </div>
                            <button
                              type="button"
                              onClick={goToNextMultiRecommendation}
                              className="flex h-10 w-10 items-center justify-center rounded-full border border-gray-300 bg-gray-100 text-gray-700 shadow-sm hover:bg-gray-200"
                            >
                              <ChevronRight className="h-4 w-4" />
                            </button>
                          </div>
                        )}
                      </div>

                      {multiRecommendationSlides.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-12 text-center text-gray-600">
                          <Package className="mb-4 h-16 w-16 text-gray-300" />
                          <p>추천 가능한 상품이 없습니다.</p>
                        </div>
                      ) : (
                        <div className="overflow-hidden">
                          <div
                            className="flex transition-transform duration-500 ease-[cubic-bezier(0.33,1,0.68,1)]"
                            style={{
                              transform: `translateX(-${
                                activeMultiRecommendationIndex * 100
                              }%)`,
                            }}
                          >
                            {multiRecommendationSlides.map(
                              (slide, slideIndex) => (
                                <div
                                  key={`multi-slide-${slideIndex}`}
                                  className="grid min-w-full grid-cols-1 gap-4 md:grid-cols-3 grid-rows-2"
                                >
                                  {slide.map(({ query, product }) => (
                                    <button
                                      key={`${query}-${product.id}`}
                                      type="button"
                                      onClick={() =>
                                        handleProductClick(product.id)
                                      }
                                      className="group relative flex flex-col items-start overflow-hidden rounded-sm border border-gray-200 bg-gray-50 p-4 text-left text-gray-900 transition duration-300 hover:border-gray-300 hover:bg-gray-100"
                                    >
                                      <div className="flex w-full items-center gap-4">
                                        <div
                                          className={RECOMMENDATION_IMAGE_CLASS}
                                        >
                                          <ImageWithFallback
                                            src={getProductImage(product)}
                                            alt={product.name}
                                            className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                                          />
                                        </div>
                                        <div className="min-w-0 flex-1 space-y-2">
                                          <p className="line-clamp-2 text-sm font-semibold text-gray-900">
                                            {product.name}
                                          </p>
                                          <div className="flex flex-wrap items-center gap-2 text-xs text-gray-900">
                                            <span className="font-bold text-gray-900">
                                              {(
                                                product.price ?? 0
                                              ).toLocaleString()}
                                              원
                                            </span>
                                            {(product.rating ?? 0) > 0 && (
                                              <span className="flex items-center gap-1 rounded-full bg-gray-100 px-2 py-0.5">
                                                <Star className="h-3 w-3 fill-brand-orange text-brand-orange" />
                                                {(product.rating ?? 0).toFixed(
                                                  1
                                                )}
                                                {product.reviewCount !==
                                                  undefined && (
                                                  <span className="text-[10px] text-gray-500">
                                                    (
                                                    {product.reviewCount > 999
                                                      ? "999+"
                                                      : product.reviewCount}
                                                    )
                                                  </span>
                                                )}
                                              </span>
                                            )}
                                          </div>
                                          <div className="flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-wide text-gray-500">
                                            {product.brand && (
                                              <span>{product.brand}</span>
                                            )}
                                            <span className="rounded-full bg-brand-orange/10 px-2 py-0.5 text-[10px] font-semibold text-brand-orange">
                                              {query}
                                            </span>
                                          </div>
                                        </div>
                                      </div>
                                    </button>
                                  ))}
                                </div>
                              )
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="rounded-[32px] border border-gray-200 bg-gradient-to-br from-[#f7f7f9] via-[#f2f3f7] to-[#e2e6ee] px-6 py-8 shadow-[0_8px_24px_rgba(0,0,0,0.1)] md:px-10">
                    {/* 카테고리 버튼 */}
                    <div className="flex flex-wrap gap-2">
                      {multiSearchQueries.map((query) => {
                        const count = multiSearchResults[query]?.length || 0;
                        return (
                          <button
                            key={query}
                            onClick={() => setSelectedMultiCategory(query)}
                            className={`rounded-full px-5 py-1 font-medium transition-all ${
                              selectedMultiCategory === query
                                ? "bg-brand-orange text-white shadow-md"
                                : "bg-gray-100 text-gray-700 hover:bg-gray-200"
                            }`}
                          >
                            {query} ({count})
                          </button>
                        );
                      })}
                    </div>

                    {/* 선택된 카테고리의 상품 목록 */}
                    {selectedMultiCategory && (
                      <div className="mt-6">
                        <h3 className="mb-4 text-xl font-semibold text-gray-900">
                          {selectedMultiCategory} 상품 (
                          {multiSearchResults[selectedMultiCategory]?.length ||
                            0}
                          개)
                        </h3>
                        <div className={PRODUCT_CARD_GRID_CLASS}>
                          {(
                            multiSearchResults[selectedMultiCategory] || []
                          ).map((product) => (
                            <ProductPreviewCard
                              key={product.id}
                              product={product}
                              onOpen={handleProductClick}
                              rating={product.rating}
                              reviewCount={product.reviewCount}
                              originalPrice={product.originalPrice}
                              className={PRODUCT_CARD_CLASSNAME}
                            />
                          ))}
                        </div>
                      </div>
                    )}

                    {/* 결과가 없을 때 */}
                    {multiSearchQueries.length === 0 && (
                      <div className="mt-8 flex flex-col items-center justify-center py-20">
                        <Package className="mb-4 h-16 w-16 text-gray-300" />
                        <p className="text-gray-600">검색 결과가 없습니다.</p>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 찜 목록 */}
          {contentType === "wishlist" && <WishlistPage />}

          {/* 취소/반품 내역 */}
          {contentType === "claimHistory" && <ClaimHistoryPage />}
        </div>

        {/* 구분선 */}
        {!isWidget && (
          <div className="w-[1px] bg-gradient-to-b from-transparent via-gray-100 to-transparent" />
        )}

        {/* 우측 채팅 영역 */}
        <div
          className={`relative flex min-h-0 flex-col overflow-hidden bg-brand-main backdrop-blur-2xl rounded-[32px] ${
            isWidget
              ? "w-full border border-white/15"
              : "w-[400px] shadow-[-8px_0_20px_rgba(0,0,0,0.08)]"
          }`}
        >
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_20%_10%,rgba(220,220,225,0.15),transparent_55%),radial-gradient(circle_at_80%_90%,rgba(220,220,225,0.1),transparent_65%)]" />
          <div className="relative flex min-h-0 flex-1 flex-col">
            {isWidget && (
              <div className="flex items-center justify-between border-b border-gray-200/30 bg-gray-100/30 px-4 py-3 text-white backdrop-blur-sm">
                <div>
                  <p className="text-sm font-semibold text-brand-orange">
                    Accio AI
                  </p>
                  <p className="text-xs text-brand-orange">
                    무엇이든 물어보세요
                  </p>
                </div>
                {onCloseWidget && (
                  <button
                    type="button"
                    onClick={onCloseWidget}
                    className="rounded-full p-2 text-white/80 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
                    aria-label="AI 채팅 닫기"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>
            )}
            {/* 채팅 메시지 영역 */}
            <div
              className={`relative mx-4 my-1 flex-1 min-h-0 overflow-y-auto rounded-[28px] border border-gray-200/30 bg-gray-100/30 px-4 py-4 backdrop-blur-sm custom-scrollbar scrollbar-hide`}
              ref={chatContainerRef}
            >
              <div className="space-y-4">
                {messages.map((msg, idx) => (
                  <ChatMessageComponent
                    key={idx}
                    message={msg}
                    isLastMessage={idx === messages.length - 1}
                    isStreaming={isStreaming}
                  />
                ))}
                <div ref={messagesEndRef} />
              </div>
            </div>

            {/* 입력창 영역 */}
            <div className="relative mx-4 mb-0 rounded-[28px] border border-gray-200/30 bg-gray-100/30 p-4 backdrop-blur-sm">
              {uploadedImages.length > 0 && (
                <div className="mb-3 flex flex-wrap gap-2">
                  {uploadedImages.map((img, index) => (
                    <div
                      key={index}
                      className="relative h-16 w-16 overflow-hidden rounded-lg border border-white/30 bg-white/10"
                    >
                      <img
                        src={img.preview}
                        alt={`Upload ${index + 1}`}
                        className="h-full w-full object-cover"
                      />
                      <button
                        onClick={() => handleImageRemove(index)}
                        className="absolute -right-1 -top-1 flex h-5 w-5 items-center justify-center rounded-full bg-red-500 text-white hover:bg-red-600"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (searchInput.trim() || uploadedImages.length > 0) {
                    handleSearchStream(searchInput.trim()); // 스트리밍 버전 사용
                  }
                }}
                className="flex flex-col gap-2"
              >
                <div className="flex gap-2">
                  <label className="cursor-pointer">
                    <input
                      type="file"
                      accept="image/jpeg,image/jpg,image/png,image/webp"
                      multiple
                      onChange={(e) => {
                        const files = Array.from(e.target.files || []);
                        files.forEach((file) => handleImageAdd(file));
                        e.target.value = "";
                      }}
                      className="hidden"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      className="h-8 w-8 p-0 bg-[#f2ad8d]"
                      disabled={isLoading || isProcessingImages}
                      asChild
                    >
                      <span>
                        <ImagePlus className="h-4 w-4" />
                      </span>
                    </Button>
                  </label>

                  <Input
                    type="text"
                    placeholder={
                      uploadedImages.length > 0
                        ? "이미지에 대해 설명해주세요..."
                        : "메시지를 입력하세요..."
                    }
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    className="h-8 flex-1"
                  />
                </div>

                <Button
                  type="submit"
                  disabled={
                    (!searchInput.trim() && uploadedImages.length === 0) ||
                    isLoading
                  }
                  className="h-8 w-full bg-brand-orange text-gray-900"
                >
                  <Send className="mr-2 h-4 w-4" />
                  전송
                </Button>
              </form>

              <p className="mt-2 text-center text-xs text-gray-400">
                Ctrl+V로 이미지 붙여넣기
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
