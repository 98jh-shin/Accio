import { Package, RotateCcw, Truck, Search } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useAppState } from "../context/app-state";
import { ImageWithFallback } from "./figma/ImageWithFallback";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Separator } from "./ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./ui/tabs";
import { Input } from "./ui/input";
import { useEffect, useState } from "react";
import { DeliveryTrackingModal } from "./DeliveryTrackingModal";
import { CancelOrderModal } from "./CancelOrderModal";
import { ReturnRequestModal } from "./ReturnRequestModal";

const API_URL = (import.meta.env.VITE_API_URL as string) || "";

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
  id: string;
  claim_id: string;
  order_id: string;
  type: "cancel" | "return";
  status: "pending" | "approved" | "rejected" | "completed";
  refund_amount: number;
  rejection_reason?: string;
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

export function OrderHistoryPage() {
  const navigate = useNavigate();
  const { currentUser, refreshCart } = useAppState();
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [deliveryModalOpen, setDeliveryModalOpen] = useState(false);
  const [cancelModalOpen, setCancelModalOpen] = useState(false);
  const [returnModalOpen, setReturnModalOpen] = useState(false);
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null);

  // 필터 및 검색 state
  const [dateFilter, setDateFilter] = useState<
    "1month" | "3months" | "6months" | "all"
  >("all");
  const [activeTab, setActiveTab] = useState<
    "all" | "preparing" | "shipping" | "completed" | "canceled"
  >("all");
  const [searchQuery, setSearchQuery] = useState("");

  // 페이지 마운트 시 장바구니 새로고침
  useEffect(() => {
    if (currentUser) {
      console.log("🔄 주문 내역 페이지 마운트 - 장바구니 새로고침");
      refreshCart();
    }
  }, [currentUser, refreshCart]);

  useEffect(() => {
    async function fetchOrdersWithClaims() {
      try {
        // 주문 목록 조회
        const ordersResponse = await fetch(`${API_URL}/api/orders`, {
          credentials: "include",
        });

        if (!ordersResponse.ok) {
          toast.error("주문 내역을 불러오는데 실패했습니다.");
          return;
        }

        const ordersData = await ordersResponse.json();

        // 클레임 목록 조회
        const claimsResponse = await fetch(`${API_URL}/api/claims`, {
          credentials: "include",
        });

        let claimsData: Claim[] = [];
        if (claimsResponse.ok) {
          const claimsResult = await claimsResponse.json();
          claimsData = claimsResult.items || [];
        }

        // 주문과 클레임 매핑
        const ordersWithClaims = ordersData.map((order: Order) => {
          const claim = claimsData.find((c) => c.order_id === order.order_id);
          return {
            ...order,
            claim: claim || undefined,
          };
        });

        setOrders(ordersWithClaims);
      } catch (error) {
        console.error("주문 내역 조회 실패:", error);
        toast.error("주문 내역을 불러오는데 실패했습니다.");
      } finally {
        setLoading(false);
      }
    }

    if (currentUser) {
      fetchOrdersWithClaims();
    } else {
      setLoading(false);
    }
  }, [currentUser]);

  // 필터링 로직
  const filteredOrders = orders.filter((order) => {
    // 기간 필터
    const orderDate = new Date(order.approved_at);
    const now = new Date();
    let monthsAgo = 0;
    if (dateFilter === "1month") monthsAgo = 1;
    else if (dateFilter === "3months") monthsAgo = 3;
    else if (dateFilter === "6months") monthsAgo = 6;

    if (dateFilter !== "all") {
      const targetDate = new Date(now);
      targetDate.setMonth(targetDate.getMonth() - monthsAgo);
      if (orderDate < targetDate) return false;
    }

    // 상태 필터
    if (activeTab !== "all") {
      const statusDisplay = getOrderStatusDisplay(order);
      const label = statusDisplay.label;

      if (activeTab === "preparing" && label !== "배송 준비중") return false;
      if (activeTab === "shipping" && label !== "배송 중") return false;
      if (activeTab === "completed" && label !== "배송 완료") return false;
      if (
        activeTab === "canceled" &&
        !label.includes("취소") &&
        !label.includes("반품") &&
        !label.includes("거부")
      )
        return false;
    }

    // 검색 필터
    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      const matchOrderId = order.order_id.toLowerCase().includes(query);
      const matchOrderName = order.order_name.toLowerCase().includes(query);
      const matchProductName = order.items?.some((item) =>
        item.product_name.toLowerCase().includes(query)
      );
      if (!matchOrderId && !matchOrderName && !matchProductName) return false;
    }

    return true;
  });

  // 상태별 주문 개수 계산
  const orderCounts = {
    all: orders.length,
    preparing: orders.filter(
      (o) => getOrderStatusDisplay(o).label === "배송 준비중"
    ).length,
    shipping: orders.filter((o) => getOrderStatusDisplay(o).label === "배송 중")
      .length,
    completed: orders.filter(
      (o) => getOrderStatusDisplay(o).label === "배송 완료"
    ).length,
    canceled: orders.filter((o) => {
      const label = getOrderStatusDisplay(o).label;
      return (
        label.includes("취소") ||
        label.includes("반품") ||
        label.includes("거부")
      );
    }).length,
  };

  if (!currentUser) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 px-6 text-center">
        <Package className="h-16 w-16 text-gray-300" />
        <div>
          <h2 className="text-xl font-semibold text-gray-900">
            주문 내역을 확인하려면 로그인하세요
          </h2>
          <p className="mt-1 text-sm text-gray-500">
            주문 상태와 배송 정보를 한 번에 확인할 수 있습니다.
          </p>
        </div>
        <Button
          className="h-11 px-8 bg-gray-900 text-white hover:bg-black"
          onClick={() => navigate("/login")}
        >
          로그인하기
        </Button>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-gray-900 mx-auto"></div>
          <p className="mt-4 text-lg text-gray-600">주문 내역 불러오는 중...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-brand-main">
      <div className="mx-auto max-w-[1100px] px-6 py-10 md:px-8">
        <div className="mb-8 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">
              주문/배송 조회
            </h1>
            <p className="text-sm text-gray-600">
              최근 주문 내역과 배송 현황을 확인하세요.
            </p>
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              className="gap-2 text-sm"
              onClick={() => navigate("/claims")}
            >
              <RotateCcw className="h-4 w-4" />
              취소/반품 내역
            </Button>
            <Button
              variant="outline"
              className="gap-2 text-sm"
              onClick={() => toast.info("택배사 연동은 준비 중입니다.")}
            >
              <Truck className="h-4 w-4" />
              운송장 조회
            </Button>
          </div>
        </div>

        {/* 필터 및 검색 */}
        <div className="mb-6 flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          {/* 기간 필터 */}
          <div className="flex gap-2">
            <Button
              variant={dateFilter === "1month" ? "default" : "outline"}
              size="sm"
              onClick={() => setDateFilter("1month")}
              className={
                dateFilter === "1month"
                  ? "bg-brand-orange hover:bg-orange-600"
                  : ""
              }
            >
              1개월
            </Button>
            <Button
              variant={dateFilter === "3months" ? "default" : "outline"}
              size="sm"
              onClick={() => setDateFilter("3months")}
              className={
                dateFilter === "3months"
                  ? "bg-brand-orange hover:bg-orange-600"
                  : ""
              }
            >
              3개월
            </Button>
            <Button
              variant={dateFilter === "6months" ? "default" : "outline"}
              size="sm"
              onClick={() => setDateFilter("6months")}
              className={
                dateFilter === "6months"
                  ? "bg-brand-orange hover:bg-orange-600"
                  : ""
              }
            >
              6개월
            </Button>
            <Button
              variant={dateFilter === "all" ? "default" : "outline"}
              size="sm"
              onClick={() => setDateFilter("all")}
              className={
                dateFilter === "all"
                  ? "bg-brand-orange hover:bg-orange-600"
                  : ""
              }
            >
              전체
            </Button>
          </div>

          {/* 검색 */}
          <div className="relative w-full md:w-80">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
            <Input
              placeholder="주문번호 또는 상품명 검색"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-10"
            />
          </div>
        </div>

        {/* 주문 내역이 전혀 없는 경우 (첫 주문 전) */}
        {orders.length === 0 ? (
          <Card className="border-gray-200 p-12 text-center">
            <Package className="h-16 w-16 text-gray-300 mx-auto mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 mb-2">
              주문 내역이 없습니다
            </h3>
            <p className="text-sm text-gray-600 mb-6">
              첫 주문을 시작해보세요!
            </p>
            <Button
              className="bg-gray-900 text-white hover:bg-black"
              onClick={() => navigate("/products")}
            >
              쇼핑하러 가기
            </Button>
          </Card>
        ) : (
          <Tabs
            value={activeTab}
            onValueChange={(value) => setActiveTab(value as typeof activeTab)}
            className="space-y-6"
          >
            <TabsList>
              <TabsTrigger value="all">전체 ({orderCounts.all})</TabsTrigger>
              <TabsTrigger value="preparing">
                배송준비중 ({orderCounts.preparing})
              </TabsTrigger>
              <TabsTrigger value="shipping">
                배송중 ({orderCounts.shipping})
              </TabsTrigger>
              <TabsTrigger value="completed">
                배송완료 ({orderCounts.completed})
              </TabsTrigger>
              <TabsTrigger value="canceled">
                취소/반품 ({orderCounts.canceled})
              </TabsTrigger>
            </TabsList>

            <TabsContent value={activeTab} className="space-y-4">
              {filteredOrders.length === 0 ? (
                <Card className="border-gray-200 p-12 text-center">
                  <Package className="h-16 w-16 text-gray-300 mx-auto mb-4" />
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">
                    {searchQuery
                      ? "검색 결과가 없습니다"
                      : activeTab === "all"
                      ? "주문 내역이 없습니다"
                      : "해당하는 주문이 없습니다"}
                  </h3>
                  <p className="text-sm text-gray-600">
                    {searchQuery
                      ? "다른 검색어로 시도해보세요."
                      : activeTab === "all"
                      ? "첫 주문을 시작해보세요!"
                      : "다른 탭에서 주문 내역을 확인해보세요."}
                  </p>
                </Card>
              ) : (
                filteredOrders.map((order) => (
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
                            setSelectedOrder(order);
                            setDeliveryModalOpen(true);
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
                            setSelectedOrder(order);
                            setReturnModalOpen(true);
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
                            setSelectedOrder(order);
                            setCancelModalOpen(true);
                          }}
                        >
                          주문 취소
                        </Button>
                      </div>
                    </div>
                  </Card>
                ))
              )}
            </TabsContent>
          </Tabs>
        )}
      </div>

      {/* 배송 조회 모달 */}
      {selectedOrder && (
        <DeliveryTrackingModal
          isOpen={deliveryModalOpen}
          onClose={() => setDeliveryModalOpen(false)}
          orderId={selectedOrder.order_id}
          approvedAt={selectedOrder.approved_at}
          orderName={selectedOrder.order_name}
        />
      )}

      {/* 주문 취소 모달 */}
      {selectedOrder && (
        <CancelOrderModal
          order={selectedOrder as Order & { items: never }}
          isOpen={cancelModalOpen}
          onClose={() => setCancelModalOpen(false)}
          onSuccess={() => {
            setCancelModalOpen(false);
            // 주문 목록 새로고침
            window.location.reload();
          }}
        />
      )}

      {/* 반품 신청 모달 */}
      {selectedOrder && (
        <ReturnRequestModal
          order={selectedOrder as Order & { items: never }}
          isOpen={returnModalOpen}
          onClose={() => setReturnModalOpen(false)}
          onSuccess={() => {
            setReturnModalOpen(false);
            // 주문 목록 새로고침
            window.location.reload();
          }}
        />
      )}
    </div>
  );
}
