import { useEffect, useState, useRef } from "react";
import {
  Loader2,
  Package,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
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
  category?: string;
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
  const itemsPerPage = 7;
  const scrollContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetchAllClaims();
  }, []);

  useEffect(() => {
    filterClaims();
  }, [activeCategory, allClaims]);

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
    if (!activeCategory) {
      setClaims(allClaims);
    } else {
      setClaims(allClaims.filter((claim) => claim.category === activeCategory));
    }
    setCurrentPage(1);
  };

  const getCategoryCount = (category: string | null): number => {
    if (category === null) {
      return allClaims.length;
    }
    return allClaims.filter((c) => c.category === category).length;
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

  const pendingCount = claims.filter((c) => c.status === "pending").length;

  return (
    <div className="space-y-6">
      {/* 카테고리 탭 - 가로 스크롤 가능 */}
      <div className="flex items-center gap-2 max-w-[1000px] mx-auto">
        {showLeftArrow && (
          <button
            onClick={() => scroll("left")}
            className="flex-shrink-0 bg-white/80 hover:bg-white rounded-full p-1 sm:p-1.5 shadow-md transition-all"
            aria-label="Scroll left">
            <ChevronLeft className="h-4 w-4 sm:h-5 sm:w-5 text-gray-600" />
          </button>
        )}
        <div
          ref={scrollContainerRef}
          className="overflow-x-auto flex-1"
          style={{
            scrollbarWidth: "none",
            msOverflowStyle: "none",
          }}>
          <style>{`.scrollbar-hide::-webkit-scrollbar { display: none; }`}</style>
          <div className="flex gap-2 pb-2">
            <button
              onClick={() => setActiveCategory(null)}
              className={`px-4 py-2 rounded-md font-medium transition-colors whitespace-nowrap ${
                activeCategory === null
                  ? "bg-brand-orange text-white"
                  : "bg-gray-100 text-gray-700 hover:bg-gray-200"
              }`}>
              전체
              <span
                className={`ml-2 ${
                  activeCategory === null ? "text-white" : "text-gray-600"
                }`}>
                ({getCategoryCount(null)})
              </span>
            </button>
            {CATEGORY_KEYS.map((category) => (
              <button
                key={category}
                onClick={() => setActiveCategory(category)}
                className={`px-4 py-2 rounded-md font-medium transition-colors whitespace-nowrap ${
                  activeCategory === category
                    ? "bg-brand-orange text-white"
                    : "bg-gray-100 text-gray-700 hover:bg-gray-200"
                }`}>
                {CATEGORY_LABELS[category]}
                <span
                  className={`ml-2 ${
                    activeCategory === category ? "text-white" : "text-gray-600"
                  }`}>
                  ({getCategoryCount(category)})
                </span>
              </button>
            ))}
          </div>
        </div>
        {showRightArrow && (
          <button
            onClick={() => scroll("right")}
            className="flex-shrink-0 bg-white/80 hover:bg-white rounded-full p-1 sm:p-1.5 shadow-md transition-all"
            aria-label="Scroll right">
            <ChevronRight className="h-4 w-4 sm:h-5 sm:w-5 text-gray-600" />
          </button>
        )}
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
                <div className="grid grid-cols-8 gap-4 px-6 py-3 text-sm font-semibold text-gray-700">
                  <div>클레임번호</div>
                  <div>주문번호</div>
                  <div>상품명</div>
                  <div>타입</div>
                  <div>환불액</div>
                  <div>상태</div>
                  <div>신청일</div>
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
                        onClick={() =>
                          setExpandedClaimId(
                            expandedClaimId === claim.id ? null : claim.id
                          )
                        }
                        className="w-full hover:bg-gray-50 transition-colors text-left">
                        <div className="grid grid-cols-8 gap-4 px-6 py-4 text-sm">
                          <div className="truncate font-medium text-gray-900">
                            {claim.claim_id}
                          </div>
                          <div className="truncate text-gray-600">
                            {claim.order_id}
                          </div>
                          <div className="truncate text-gray-600">
                            {claim.items[0]?.product_name || "-"}
                          </div>
                          <div>
                            <Badge className="bg-brand-orange text-white">
                              {TYPE_LABELS[claim.type]}
                            </Badge>
                          </div>
                          <div className="font-semibold text-gray-900">
                            {claim.refund_amount.toLocaleString()}원
                          </div>
                          <div>
                            <Badge
                              className={getStatusBadgeColor(claim.status)}>
                              {STATUS_LABELS[claim.status]}
                            </Badge>
                          </div>
                          <div className="text-gray-600">
                            {new Date(claim.created_at).toLocaleDateString()}
                          </div>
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
                              <h4 className="mb-3 text-sm font-semibold text-gray-900">
                                상품 목록
                              </h4>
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

                            {/* 사유 */}
                            <div>
                              <h4 className="mb-2 text-sm font-semibold text-gray-900">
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

                            {/* 환불 금액 및 버튼 */}
                            <div className="flex items-center justify-between bg-white p-4 rounded border-t">
                              <div>
                                <span className="text-sm text-gray-600">
                                  환불 금액
                                </span>
                                <p className="text-lg font-semibold text-gray-900">
                                  {claim.refund_amount.toLocaleString()}원
                                </p>
                              </div>

                              {claim.status === "pending" && (
                                <div className="flex gap-2">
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
