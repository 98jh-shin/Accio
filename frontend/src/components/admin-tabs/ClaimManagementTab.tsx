import { useEffect, useState, useRef } from "react";
import {
  Loader2,
  Package,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Settings,
  RotateCcw,
} from "lucide-react";
import { Button } from "../ui/button";
import { Badge } from "../ui/badge";
import { toast } from "sonner";

const API_URL = (import.meta.env.VITE_API_URL as string) || "";

interface ClaimItem {
  product_id: string;
  product_name: string;
  quantity: number;
  price: number;
  image_url?: string;
  selected_color?: string;
  selected_size?: string;
}

interface AIAnalysis {
  category?: string;
  seller_fault: boolean;
  sentiment: "angry" | "disappointed" | "neutral";
  priority: "high" | "medium" | "low";
  keywords: string[];
  severity: "high" | "medium" | "low";
  suggested_action: string;
  estimated_shipping_fee: number;
}

interface Claim {
  id: string;
  claim_id: string;
  type: "cancel" | "return";
  order_id: string;
  user_id: string;
  items: ClaimItem[];
  reason: string;
  reason_detail?: string;
  images?: string[];
  status: "pending" | "approved" | "rejected" | "completed";
  refund_amount: number;
  created_at: string;
  updated_at: string;
  ai_analysis?: AIAnalysis;
}

const TYPE_LABELS: Record<string, string> = {
  cancel: "주문 취소",
  return: "반품",
};

const STATUS_LABELS: Record<string, string> = {
  pending: "처리 대기",
  approved: "승인됨",
  rejected: "거부됨",
  completed: "완료",
};

const REASON_LABELS: Record<string, string> = {
  change_mind: "단순 변심",
  duplicate_order: "중복 주문",
  wrong_product: "잘못된 상품 주문",
  defective: "상품 불량/파손",
  not_as_described: "상품 정보 상이",
  other: "기타",
};

const CATEGORY_LABELS: Record<string, string> = {
  defective_quality: "불량/품질 하자",
  defective_damage: "파손/배송 중 손상",
  wrong_product: "오배송(다른 상품)",
  wrong_option: "옵션 오배송(색상/사이즈 등)",
  not_as_described: "상품 설명과 다름",
  missing_parts: "구성품 누락",
  change_mind: "단순변심",
  wrong_size: "사이즈 불만족",
  wrong_color: "색상 불만족",
  duplicate_order: "중복 주문",
  delivery_delay: "배송 지연",
  other: "기타",
};

const CATEGORY_KEYS = Object.keys(CATEGORY_LABELS) as Array<
  keyof typeof CATEGORY_LABELS
>;

interface FilterState {
  priorityLevels: Array<"urgent" | "high" | "medium" | "low">;
  sentiments: Array<"angry" | "disappointed" | "neutral">;
  sellerFault: "all" | "seller" | "customer";
  statuses: Array<"pending" | "approved" | "rejected" | "completed">;
}

interface ClaimManagementTabProps {
  onPendingCountChange?: (count: number) => void;
}

export function ClaimManagementTab({
  onPendingCountChange,
}: ClaimManagementTabProps) {
  const [allClaims, setAllClaims] = useState<Claim[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [activeCategory, setActiveCategory] = useState<string | null>(null);
  const [selectedClaim, setSelectedClaim] = useState<Claim | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [showLeftArrow, setShowLeftArrow] = useState(false);
  const [showRightArrow, setShowRightArrow] = useState(true);
  const [expandedClaimId, setExpandedClaimId] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [showFilterPopover, setShowFilterPopover] = useState(false);
  const [showCategoryPopover, setShowCategoryPopover] = useState(false);
  const [filters, setFilters] = useState<FilterState>({
    priorityLevels: [],
    sentiments: [],
    sellerFault: "all",
    statuses: [],
  });
  const itemsPerPage = 7;
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const filterRef = useRef<HTMLDivElement>(null);
  const categoryRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetchAllClaims();
  }, []);

  useEffect(() => {
    filterClaims();
  }, [activeCategory, allClaims, filters]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        filterRef.current &&
        !filterRef.current.contains(event.target as Node)
      ) {
        setShowFilterPopover(false);
      }
    };

    if (showFilterPopover) {
      document.addEventListener("mousedown", handleClickOutside);
      return () =>
        document.removeEventListener("mousedown", handleClickOutside);
    }
  }, [showFilterPopover]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        categoryRef.current &&
        !categoryRef.current.contains(event.target as Node)
      ) {
        setShowCategoryPopover(false);
      }
    };

    if (showCategoryPopover) {
      document.addEventListener("mousedown", handleClickOutside);
      return () =>
        document.removeEventListener("mousedown", handleClickOutside);
    }
  }, [showCategoryPopover]);

  useEffect(() => {
    if (onPendingCountChange) {
      const count = claims.filter((c) => c.status === "pending").length;
      onPendingCountChange(count);
    }
  }, [claims, onPendingCountChange]);

  useEffect(() => {
    checkScroll();
    const container = scrollContainerRef.current;
    if (container) {
      container.addEventListener("scroll", checkScroll);
      return () => container.removeEventListener("scroll", checkScroll);
    }
  }, []);

  const checkScroll = () => {
    if (scrollContainerRef.current) {
      const { scrollLeft, scrollWidth, clientWidth } =
        scrollContainerRef.current;
      setShowLeftArrow(scrollLeft > 0);
      setShowRightArrow(scrollLeft < scrollWidth - clientWidth - 10);
    }
  };

  const calculatePriorityLevel = (
    claim: Claim
  ): "urgent" | "high" | "medium" | "low" => {
    if (!claim.ai_analysis) return "low";

    const { priority, sentiment } = claim.ai_analysis;

    // priority: high + sentiment: angry = urgent
    if (priority === "high" && sentiment === "angry") return "urgent";
    // priority: high + sentiment: disappointed = high
    if (priority === "high") return "high";
    // priority: medium + sentiment: angry = high
    if (priority === "medium" && sentiment === "angry") return "high";
    // priority: medium = medium
    if (priority === "medium") return "medium";
    // priority: low = low
    return "low";
  };

  const getSentimentEmoji = (sentiment?: string) => {
    switch (sentiment) {
      case "angry":
        return "화남";
      case "disappointed":
        return "실망";
      case "neutral":
        return "중립";
      default:
        return "—";
    }
  };

  const getPriorityBadgeColor = (
    level: "urgent" | "high" | "medium" | "low"
  ) => {
    switch (level) {
      case "urgent":
        return "bg-red-100 text-red-800";
      case "high":
        return "bg-orange-100 text-orange-800";
      case "medium":
        return "bg-yellow-100 text-yellow-800";
      case "low":
        return "bg-green-100 text-green-800";
    }
  };

  const getPriorityLabel = (level: "urgent" | "high" | "medium" | "low") => {
    switch (level) {
      case "urgent":
        return "긴급";
      case "high":
        return "높음";
      case "medium":
        return "중간";
      case "low":
        return "낮음";
    }
  };

  const getRefundAmount = (claim: Claim): number => {
    let amount = claim.refund_amount;
    // 판매자 책임이면 배송비 추가, 구매자 책임이면 배송비 차감
    if (claim.ai_analysis?.estimated_shipping_fee) {
      if (claim.ai_analysis?.seller_fault) {
        amount += claim.ai_analysis.estimated_shipping_fee;
      } else {
        amount -= claim.ai_analysis.estimated_shipping_fee;
      }
    }
    console.log("환불금액 계산:", {
      refund_amount: claim.refund_amount,
      seller_fault: claim.ai_analysis?.seller_fault,
      estimated_shipping_fee: claim.ai_analysis?.estimated_shipping_fee,
      total: amount,
    });
    return amount;
  };

  const scroll = (direction: "left" | "right") => {
    if (scrollContainerRef.current) {
      const scrollAmount = 300;
      scrollContainerRef.current.scrollBy({
        left: direction === "left" ? -scrollAmount : scrollAmount,
        behavior: "smooth",
      });
    }
  };

  const fetchAllClaims = async () => {
    setIsLoading(true);
    try {
      const response = await fetch(`${API_URL}/api/seller/claims`, {
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error("클레임 목록 조회에 실패했습니다.");
      }

      const data = await response.json();
      console.log("받은 클레임 데이터:", data);
      console.log("클레임 아이템:", data.items);
      if (data.items && data.items.length > 0) {
        console.log("첫 번째 클레임:", data.items[0]);
      }
      setAllClaims(data.items || []);
    } catch (error) {
      console.error("클레임 조회 오류:", error);
      toast.error("클레임 목록을 불러오는데 실패했습니다.");
    } finally {
      setIsLoading(false);
    }
  };

  const filterClaims = () => {
    let filtered = allClaims;

    // 카테고리 필터
    if (activeCategory) {
      filtered = filtered.filter(
        (claim) => claim.ai_analysis?.category === activeCategory
      );
    }

    // 우선순위 필터 (우선순위 + 감정 필터 함께 처리)
    if (filters.priorityLevels.length > 0 || filters.sentiments.length > 0) {
      filtered = filtered.filter((claim) => {
        const priorityLevel = calculatePriorityLevel(claim);
        const sentiment = claim.ai_analysis?.sentiment || "neutral";

        // 우선순위 필터가 있으면 우선순위로 필터
        if (filters.priorityLevels.length > 0) {
          if (!filters.priorityLevels.includes(priorityLevel)) return false;
        }

        // 우선순위 필터가 없으면 감정 필터로 필터 (둘 다 활성화되면 우선순위만 사용)
        if (
          filters.priorityLevels.length === 0 &&
          filters.sentiments.length > 0
        ) {
          if (!filters.sentiments.includes(sentiment)) return false;
        }

        return true;
      });
    }

    // 책임자 필터
    if (filters.sellerFault !== "all") {
      filtered = filtered.filter((claim) => {
        const isSellerFault = claim.ai_analysis?.seller_fault ?? false;
        if (filters.sellerFault === "seller") return isSellerFault;
        if (filters.sellerFault === "customer") return !isSellerFault;
        return true;
      });
    }

    // 상태 필터
    if (filters.statuses.length > 0) {
      filtered = filtered.filter((claim) =>
        filters.statuses.includes(claim.status)
      );
    }

    // 신청 날짜 기반 정렬 (최신순)
    filtered.sort((a, b) => {
      return (
        new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
    });

    setClaims(filtered);
    setCurrentPage(1);
  };

  const getCategoryCount = (category: string | null): number => {
    if (category === null) {
      return allClaims.length;
    }
    return allClaims.filter((c) => c.ai_analysis?.category === category).length;
  };

  const fetchClaims = async () => {
    await fetchAllClaims();
  };

  const handleApprove = async (claimId: string) => {
    if (!window.confirm("고객 요청을 승인하시겠습니까?")) {
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/seller/claims/${claimId}/approve`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
          },
          credentials: "include",
          body: JSON.stringify({
            refund_method: "card",
          }),
        }
      );

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "클레임 승인에 실패했습니다.");
      }

      toast.success("요청이 승인되었습니다.");
      fetchClaims();
    } catch (error) {
      console.error("클레임 승인 오류:", error);
      toast.error(
        error instanceof Error ? error.message : "요청 승인에 실패했습니다."
      );
    }
  };

  const handleReject = async () => {
    if (!selectedClaim || !rejectReason.trim()) {
      toast.error("거부 사유를 입력해주세요.");
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/seller/claims/${selectedClaim.id}/reject`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
          },
          credentials: "include",
          body: JSON.stringify({
            rejection_reason: rejectReason,
          }),
        }
      );

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "클레임 거부에 실패했습니다.");
      }

      toast.success("클레임이 거부되었습니다.");
      setShowRejectModal(false);
      setRejectReason("");
      setSelectedClaim(null);
      fetchClaims();
    } catch (error) {
      console.error("클레임 거부 오류:", error);
      toast.error(
        error instanceof Error ? error.message : "클레임 거부에 실패했습니다."
      );
    }
  };

  const getStatusBadgeColor = (status: string) => {
    switch (status) {
      case "pending":
        return "bg-yellow-100 text-yellow-800";
      case "approved":
        return "bg-green-100 text-green-800";
      case "rejected":
        return "bg-red-100 text-red-800";
      case "completed":
        return "bg-blue-100 text-blue-800";
      default:
        return "bg-gray-100 text-gray-800";
    }
  };

  const filterOnlyCount =
    filters.priorityLevels.length +
    filters.sentiments.length +
    (filters.sellerFault !== "all" ? 1 : 0) +
    filters.statuses.length;

  return (
    <div className="space-y-6">
      {/* 헤더 - 필터 + 카테고리 */}
      <div className="flex items-center justify-end gap-4">
        <div className="flex items-center gap-2">
          {/* 카테고리 버튼 */}
          <div className="relative" ref={categoryRef}>
            <button
              onClick={() => setShowCategoryPopover(!showCategoryPopover)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg transition-colors ${
                activeCategory
                  ? "bg-brand-orange text-white hover:bg-orange-600"
                  : "bg-gray-100 text-gray-700 hover:bg-gray-200"
              }`}>
              <span className="text-sm font-medium">카테고리</span>
            </button>

            {/* 카테고리 팝오버 */}
            {showCategoryPopover && (
              <div className="absolute right-0 mt-2 w-80 bg-white rounded-lg shadow-xl border border-gray-200 z-50 p-5 space-y-3">
                <h3 className="text-sm font-semibold text-gray-900 mb-3">
                  카테고리
                </h3>
                <div className="space-y-2 max-h-96 overflow-y-auto">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name="category"
                      checked={activeCategory === null}
                      onChange={() => setActiveCategory(null)}
                      className="rounded-full"
                    />
                    <span className="text-sm text-gray-700">
                      전체 ({getCategoryCount(null)})
                    </span>
                  </label>
                  {CATEGORY_KEYS.map((category) => {
                    const count = getCategoryCount(category);
                    return (
                      <label
                        key={category}
                        className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="category"
                          checked={activeCategory === category}
                          onChange={() => setActiveCategory(category)}
                          className="rounded-full"
                        />
                        <span className="text-sm text-gray-700">
                          {CATEGORY_LABELS[category]}{" "}
                          {count > 0 && `(${count})`}
                        </span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* 필터 버튼 */}
          <div className="relative" ref={filterRef}>
            <button
              onClick={() => setShowFilterPopover(!showFilterPopover)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg transition-colors ${
                filterOnlyCount > 0
                  ? "bg-brand-orange text-white hover:bg-orange-600"
                  : "bg-gray-100 text-gray-700 hover:bg-gray-200"
              }`}>
              <Settings className="h-4 w-4" />
              <span className="text-sm font-medium">필터</span>
            </button>

            {/* 필터 팝오버 */}
            {showFilterPopover && (
              <div className="absolute right-0 mt-2 w-80 bg-white rounded-lg shadow-xl border border-gray-200 z-50 p-5 space-y-5">
                {/* 우선순위 + 감정 */}
                <div className="space-y-3">
                  <h3 className="text-sm font-semibold text-gray-900">
                    우선순위 + 감정
                  </h3>
                  <div className="space-y-2">
                    {[
                      {
                        level: "urgent" as const,
                        label: "긴급 (화남)",
                        sentiment: "angry",
                      },
                      {
                        level: "high" as const,
                        label: "높음 (화남)",
                        sentiment: "angry",
                      },
                      {
                        level: "medium" as const,
                        label: "중간 (실망)",
                        sentiment: "disappointed",
                      },
                      {
                        level: "low" as const,
                        label: "낮음 (중립)",
                        sentiment: "neutral",
                      },
                    ].map((item) => (
                      <label
                        key={item.label}
                        className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={filters.priorityLevels.includes(item.level)}
                          onChange={(e) => {
                            setFilters((prev) => ({
                              ...prev,
                              priorityLevels: e.target.checked
                                ? [...prev.priorityLevels, item.level]
                                : prev.priorityLevels.filter(
                                    (p) => p !== item.level
                                  ),
                            }));
                          }}
                          className="rounded"
                        />
                        <span className="text-sm text-gray-700">
                          {item.label}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>

                {/* 책임자 */}
                <div className="space-y-3 border-t pt-3">
                  <h3 className="text-sm font-semibold text-gray-900">
                    책임자
                  </h3>
                  <div className="space-y-2">
                    {[
                      { value: "all" as const, label: "전체" },
                      { value: "seller" as const, label: "판매자 책임" },
                      { value: "customer" as const, label: "고객 책임" },
                    ].map((item) => (
                      <label
                        key={item.value}
                        className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="seller_fault"
                          checked={filters.sellerFault === item.value}
                          onChange={() =>
                            setFilters((prev) => ({
                              ...prev,
                              sellerFault: item.value,
                            }))
                          }
                          className="rounded-full"
                        />
                        <span className="text-sm text-gray-700">
                          {item.label}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>

                {/* 상태 */}
                <div className="space-y-3 border-t pt-3">
                  <h3 className="text-sm font-semibold text-gray-900">상태</h3>
                  <div className="space-y-2">
                    {[
                      { value: "pending" as const, label: "처리 대기" },
                      { value: "approved" as const, label: "승인됨" },
                      { value: "rejected" as const, label: "거부됨" },
                      { value: "completed" as const, label: "완료" },
                    ].map((item) => (
                      <label
                        key={item.value}
                        className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={filters.statuses.includes(item.value)}
                          onChange={(e) => {
                            setFilters((prev) => ({
                              ...prev,
                              statuses: e.target.checked
                                ? [...prev.statuses, item.value]
                                : prev.statuses.filter((s) => s !== item.value),
                            }));
                          }}
                          className="rounded"
                        />
                        <span className="text-sm text-gray-700">
                          {item.label}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>

                {/* 초기화 */}
                {filterOnlyCount > 0 && (
                  <button
                    onClick={() => {
                      setFilters({
                        priorityLevels: [],
                        sentiments: [],
                        sellerFault: "all",
                        statuses: [],
                      });
                    }}
                    className="w-full flex items-center justify-center gap-2 py-2 text-sm text-gray-600 hover:bg-gray-50 rounded border border-gray-200 transition-colors">
                    <RotateCcw className="h-4 w-4" />
                    초기화
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="mt-6">
        {isLoading ? (
          <div className="flex items-center justify-center py-20">
            <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
            <span className="ml-3 text-gray-600">불러오는 중...</span>
          </div>
        ) : claims.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20">
            <Package className="mb-4 h-16 w-16 text-gray-300" />
            <p className="text-gray-600">클레임이 없습니다.</p>
          </div>
        ) : (
          <>
            <div className="border rounded-lg overflow-hidden">
              {/* 테이블 헤더 */}
              <div className="bg-gray-50 border-b">
                <div className="grid grid-cols-12 gap-3 px-6 py-3 text-xs font-semibold text-gray-700 uppercase tracking-wider">
                  <div className="col-span-2">상품명</div>
                  <div>타입</div>
                  <div>책임자</div>
                  <div>카테고리</div>
                  <div>심각도</div>
                  <div>환불액</div>
                  <div className="pl-1">상태</div>
                  <div>신청일</div>
                  <div>클레임번호</div>
                  <div>주문번호</div>
                  <div></div>
                </div>
              </div>

              {/* 테이블 행 */}
              <div className="divide-y">
                {claims
                  .slice(
                    (currentPage - 1) * itemsPerPage,
                    currentPage * itemsPerPage
                  )
                  .map((claim) => (
                    <div key={claim.id}>
                      {/* 행 */}
                      <button
                        onClick={() => {
                          if (expandedClaimId === claim.id) {
                            setExpandedClaimId(null);
                            setSelectedClaim(null);
                          } else {
                            setExpandedClaimId(claim.id);
                            setSelectedClaim(claim);
                          }
                        }}
                        className="w-full hover:bg-gray-50 transition-colors text-left">
                        <div className="grid grid-cols-12 gap-3 px-6 py-4 text-sm items-center">
                          {/* 상품명 */}
                          <div className="col-span-2 truncate">
                            <p className="font-medium text-gray-900 truncate">
                              {claim.items[0]?.product_name || "-"}
                            </p>
                            <p className="text-xs text-gray-500">
                              {claim.items.length > 1 &&
                                `외 ${claim.items.length - 1}개`}
                            </p>
                          </div>

                          {/* 타입 */}
                          <div>
                            <Badge className="bg-brand-orange text-white text-xs">
                              {TYPE_LABELS[claim.type]}
                            </Badge>
                          </div>

                          {/* 책임자 */}
                          <div className="flex justify-start">
                            <Badge
                              className={
                                claim.ai_analysis?.seller_fault
                                  ? "bg-red-100 text-red-800 border border-red-300 text-xs"
                                  : "bg-blue-100 text-blue-800 border border-blue-300 text-xs"
                              }>
                              {claim.ai_analysis?.seller_fault
                                ? "판매자"
                                : "고객"}
                            </Badge>
                          </div>

                          {/* 카테고리 */}
                          <div className="flex justify-start">
                            <p className="text-sm text-gray-700 truncate">
                              {claim.ai_analysis?.category
                                ? CATEGORY_LABELS[
                                    claim.ai_analysis
                                      .category as keyof typeof CATEGORY_LABELS
                                  ]
                                : "-"}
                            </p>
                          </div>

                          {/* 심각도 */}
                          <div className="flex justify-start">
                            <Badge
                              className={
                                claim.ai_analysis?.severity === "high"
                                  ? "bg-red-100 text-red-800 text-xs"
                                  : claim.ai_analysis?.severity === "medium"
                                  ? "bg-yellow-100 text-yellow-800 text-xs"
                                  : "bg-green-100 text-green-800 text-xs"
                              }>
                              {claim.ai_analysis?.severity === "high"
                                ? "높음"
                                : claim.ai_analysis?.severity === "medium"
                                ? "중간"
                                : "낮음"}
                            </Badge>
                          </div>

                          {/* 환불액 */}
                          <div className="font-semibold text-gray-900">
                            {getRefundAmount(claim).toLocaleString()}원
                          </div>

                          {/* 상태 */}
                          <div>
                            <Badge
                              className={`${getStatusBadgeColor(
                                claim.status
                              )} text-xs`}>
                              {STATUS_LABELS[claim.status]}
                            </Badge>
                          </div>

                          {/* 신청일 */}
                          <div className="text-xs text-gray-600">
                            {new Date(claim.created_at).toLocaleDateString()}
                          </div>

                          {/* 클레임번호 */}
                          <div className="text-xs font-medium text-gray-600 truncate">
                            {claim.claim_id}
                          </div>

                          {/* 주문번호 */}
                          <div className="text-xs text-gray-600 truncate">
                            {claim.order_id}
                          </div>

                          {/* 확장 버튼 */}
                          <div className="flex justify-end">
                            <ChevronDown
                              className={`h-5 w-5 text-gray-400 transition-transform ${
                                expandedClaimId === claim.id ? "rotate-180" : ""
                              }`}
                            />
                          </div>
                        </div>
                      </button>

                      {/* 확장된 상세 정보 */}
                      {expandedClaimId === claim.id && (
                        <div className="bg-gray-50 px-6 py-4 border-t">
                          <div className="space-y-6">
                            {/* 상품 목록 */}
                            <div>
                              <div className="flex items-center justify-between mb-3">
                                <h4 className="font-semibold text-gray-900">
                                  상품
                                </h4>
                                <p className="text-xs font-semibold text-gray-500">
                                  {new Date(
                                    claim.created_at
                                  ).toLocaleDateString()}
                                </p>
                              </div>
                              <div className="space-y-3">
                                {claim.items.map((item, idx) => (
                                  <div
                                    key={idx}
                                    className="flex gap-3 bg-white p-3 rounded">
                                    {item.image_url && (
                                      <img
                                        src={item.image_url}
                                        alt={item.product_name}
                                        className="h-16 w-16 rounded object-cover"
                                      />
                                    )}
                                    <div className="flex-1">
                                      <p className="text-sm font-medium text-gray-900">
                                        {item.product_name}
                                      </p>
                                      <p className="text-xs text-gray-500">
                                        {item.quantity}개 ·{" "}
                                        {item.price.toLocaleString()}원
                                      </p>
                                      {(item.selected_color ||
                                        item.selected_size) && (
                                        <p className="text-xs text-gray-500">
                                          {item.selected_color &&
                                            `색상: ${item.selected_color}`}
                                          {item.selected_color &&
                                            item.selected_size &&
                                            " · "}
                                          {item.selected_size &&
                                            `사이즈: ${item.selected_size}`}
                                        </p>
                                      )}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </div>

                            {/* AI 분석 정보 */}
                            {claim.ai_analysis && (
                              <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
                                <div className="flex-1 space-y-4">
                                  <h4 className="font-semibold text-gray-900">
                                    AI 분석 요약
                                  </h4>

                                  {/* 카테고리 / 키워드 (가로 배치) */}
                                  <div className="grid grid-cols-2 gap-3">
                                    {/* 카테고리 */}
                                    <div className="bg-white p-3 rounded border border-blue-100">
                                      <p className="text-xs text-gray-600 mb-2">
                                        카테고리
                                      </p>
                                      <p className="text-sm text-gray-800">
                                        {claim.ai_analysis.category
                                          ? CATEGORY_LABELS[
                                              claim.ai_analysis
                                                .category as keyof typeof CATEGORY_LABELS
                                            ]
                                          : "-"}
                                      </p>
                                    </div>

                                    {/* 주요 키워드 */}
                                    {claim.ai_analysis.keywords &&
                                      claim.ai_analysis.keywords.length > 0 && (
                                        <div className="bg-white p-3 rounded border border-blue-100">
                                          <p className="text-xs text-gray-600 mb-2">
                                            키워드
                                          </p>
                                          <div className="flex flex-wrap gap-2">
                                            {claim.ai_analysis.keywords.map(
                                              (keyword, idx) => (
                                                <Badge
                                                  key={idx}
                                                  className="bg-blue-100 text-blue-800 text-xs">
                                                  {keyword}
                                                </Badge>
                                              )
                                            )}
                                          </div>
                                        </div>
                                      )}
                                  </div>

                                  {/* 책임자 / 우선순위 / 고객 감정 */}
                                  <div className="grid grid-cols-3 gap-3">
                                    {/* 책임자 */}
                                    <div className="bg-white p-3 rounded border border-blue-100">
                                      <p className="text-xs text-gray-600 mb-2">
                                        책임자
                                      </p>
                                      <Badge
                                        className={
                                          claim.ai_analysis.seller_fault
                                            ? "bg-red-100 text-red-800 border border-red-300 text-xs"
                                            : "bg-blue-100 text-blue-800 border border-blue-300 text-xs"
                                        }>
                                        {claim.ai_analysis.seller_fault
                                          ? "판매자"
                                          : "고객"}
                                      </Badge>
                                    </div>

                                    {/* 우선순위 */}
                                    <div className="bg-white p-3 rounded border border-blue-100">
                                      <p className="text-xs text-gray-600 mb-2">
                                        우선순위
                                      </p>
                                      <Badge
                                        className={`${getPriorityBadgeColor(
                                          calculatePriorityLevel(claim)
                                        )} border text-xs`}>
                                        {getPriorityLabel(
                                          calculatePriorityLevel(claim)
                                        )}
                                      </Badge>
                                    </div>

                                    {/* 고객 감정 */}
                                    <div className="bg-white p-3 rounded border border-blue-100">
                                      <p className="text-xs text-gray-600 mb-2">
                                        고객 감정
                                      </p>
                                      <Badge
                                        className={
                                          claim.ai_analysis.sentiment ===
                                          "angry"
                                            ? "bg-red-100 text-red-800 border border-red-300 text-xs"
                                            : claim.ai_analysis.sentiment ===
                                              "disappointed"
                                            ? "bg-yellow-100 text-yellow-800 border border-yellow-300 text-xs"
                                            : "bg-gray-100 text-gray-800 border border-gray-300 text-xs"
                                        }>
                                        {getSentimentEmoji(
                                          claim.ai_analysis.sentiment
                                        )}
                                      </Badge>
                                    </div>
                                  </div>

                                  {/* 권장 조치사항 */}
                                  <div className="bg-white p-3 rounded border border-blue-100">
                                    <p className="text-xs text-gray-600 mb-2">
                                      권장 조치사항
                                    </p>
                                    <p className="text-sm text-gray-800">
                                      {claim.ai_analysis.suggested_action}
                                    </p>
                                  </div>
                                </div>
                              </div>
                            )}

                            {/* 사유 */}
                            <div>
                              <h4 className="mb-2 font-semibold text-gray-900">
                                {claim.type === "cancel" ? "취소" : "반품"} 사유
                              </h4>
                              <div className="bg-white p-3 rounded">
                                <p className="text-sm text-gray-600">
                                  {REASON_LABELS[claim.reason] || claim.reason}
                                </p>
                                {claim.reason_detail && (
                                  <p className="mt-2 text-sm text-gray-500">
                                    {claim.reason_detail}
                                  </p>
                                )}
                              </div>
                            </div>

                            {/* 증빙 사진 (반품) */}
                            {claim.type === "return" &&
                              claim.images &&
                              claim.images.length > 0 && (
                                <div>
                                  <h4 className="mb-2 text-sm font-semibold text-gray-900">
                                    증빙 사진
                                  </h4>
                                  <div className="flex gap-2">
                                    {claim.images.map((url, idx) => (
                                      <img
                                        key={idx}
                                        src={url}
                                        alt={`증빙 ${idx + 1}`}
                                        className="h-20 w-20 rounded object-cover"
                                      />
                                    ))}
                                  </div>
                                </div>
                              )}

                            {/* 환불 금액 상세 및 버튼 */}
                            <div className="bg-white p-4 rounded border">
                              <div className="space-y-3">
                                {/* 환불 금액 상세 정보 */}
                                <div className="space-y-2">
                                  <div className="flex justify-between text-sm">
                                    <span className="text-gray-600">
                                      상품금액
                                    </span>
                                    <span className="font-medium text-gray-900">
                                      {claim.refund_amount.toLocaleString()}원
                                    </span>
                                  </div>
                                  {typeof claim.ai_analysis
                                    ?.estimated_shipping_fee === "number" && (
                                    <div className="flex justify-between text-sm">
                                      <span className="text-gray-600">
                                        배송비
                                      </span>
                                      <span className="font-medium text-gray-900">
                                        {claim.ai_analysis?.seller_fault
                                          ? "+"
                                          : "-"}
                                        {claim.ai_analysis.estimated_shipping_fee.toLocaleString()}
                                        원
                                      </span>
                                    </div>
                                  )}
                                  <div className="border-t pt-2 flex justify-between">
                                    <span className="font-semibold text-gray-900">
                                      환불 금액
                                    </span>
                                    <span className="text-lg font-bold text-gray-900">
                                      {selectedClaim
                                        ? getRefundAmount(
                                            selectedClaim
                                          ).toLocaleString()
                                        : "0"}
                                      원
                                    </span>
                                  </div>
                                </div>
                              </div>

                              {claim.status === "pending" && (
                                <div className="flex justify-end pt-2 gap-2 ">
                                  <Button
                                    size="sm"
                                    onClick={() => handleApprove(claim.id)}
                                    className="bg-green-600 hover:bg-green-700">
                                    승인
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => {
                                      setSelectedClaim(claim);
                                      setShowRejectModal(true);
                                    }}
                                    className="text-red-600 hover:bg-red-50">
                                    거부
                                  </Button>
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
              </div>
            </div>

            {/* 페이지네이션 */}
            {claims.length > itemsPerPage && (
              <div className="mt-6 flex items-center justify-center gap-2">
                <Button
                  variant="outline"
                  onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                  disabled={currentPage === 1}>
                  이전
                </Button>

                <div className="flex items-center gap-1">
                  <span className="text-sm text-gray-700">{currentPage}</span>
                  <span className="text-sm text-gray-700">/</span>
                  <span className="text-sm text-gray-700">
                    {Math.ceil(claims.length / itemsPerPage)}
                  </span>
                </div>

                <Button
                  variant="outline"
                  onClick={() =>
                    setCurrentPage((p) =>
                      Math.min(Math.ceil(claims.length / itemsPerPage), p + 1)
                    )
                  }
                  disabled={
                    currentPage === Math.ceil(claims.length / itemsPerPage)
                  }>
                  다음
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      {/* 거부 사유 모달 */}
      {showRejectModal && selectedClaim && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
          <div className="w-full max-w-md rounded-lg bg-white p-6 shadow-xl">
            <h3 className="mb-4 text-lg font-bold text-gray-900">
              클레임 거부 사유
            </h3>
            <p className="mb-4 text-sm text-gray-600">
              클레임 번호: {selectedClaim.claim_id}
            </p>
            <textarea
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 focus:border-brand-orange focus:outline-none focus:ring-1 focus:ring-brand-orange"
              rows={4}
              placeholder="거부 사유를 입력해주세요"
            />
            <div className="mt-4 flex gap-3">
              <Button
                variant="outline"
                onClick={() => {
                  setShowRejectModal(false);
                  setRejectReason("");
                  setSelectedClaim(null);
                }}
                className="flex-1">
                취소
              </Button>
              <Button
                onClick={handleReject}
                disabled={!rejectReason.trim()}
                className="flex-1 bg-red-600 hover:bg-red-700">
                거부
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
