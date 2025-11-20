import { useEffect, useState } from "react";
import { Package, Loader2, X } from "lucide-react";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";
import { Card } from "./ui/card";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";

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
  items: ClaimItem[];
  reason: string;
  reason_detail?: string;
  status: "pending" | "approved" | "rejected" | "completed";
  refund_amount: number;
  created_at: string;
  updated_at: string;
  rejection_reason?: string;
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

export function ClaimHistoryPage() {
  const [claims, setClaims] = useState<Claim[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [filter, setFilter] = useState<"all" | "cancel" | "return">("all");
  const [statusFilter, setStatusFilter] = useState<
    "all" | "pending" | "approved" | "rejected"
  >("all");
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [isCanceling, setIsCanceling] = useState(false);

  useEffect(() => {
    fetchClaims();
  }, [filter, statusFilter]);

  const fetchClaims = async () => {
    setIsLoading(true);
    try {
      const params = new URLSearchParams();
      if (filter !== "all") params.append("type", filter);
      if (statusFilter !== "all") params.append("status", statusFilter);

      const response = await fetch(
        `${API_URL}/api/claims?${params.toString()}`,
        {
          credentials: "include",
        }
      );

      if (!response.ok) {
        throw new Error("클레임 내역 조회에 실패했습니다.");
      }

      const data = await response.json();
      setClaims(data.items || []);
    } catch (error) {
      console.error("클레임 조회 오류:", error);
      toast.error("클레임 내역을 불러오는데 실패했습니다.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleOpenCancelDialog = (claimId: string) => {
    setSelectedClaimId(claimId);
    setCancelDialogOpen(true);
  };

  const handleConfirmCancel = async () => {
    if (!selectedClaimId) return;

    setIsCanceling(true);
    try {
      const response = await fetch(`${API_URL}/api/claims/${selectedClaimId}`, {
        method: "DELETE",
        credentials: "include",
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "클레임 취소에 실패했습니다.");
      }

      toast.success("클레임 신청이 취소되었습니다.");
      setCancelDialogOpen(false);
      setSelectedClaimId(null);
      fetchClaims();
    } catch (error) {
      console.error("클레임 취소 오류:", error);
      toast.error(
        error instanceof Error ? error.message : "클레임 취소에 실패했습니다."
      );
    } finally {
      setIsCanceling(false);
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

  return (
    <div className="min-h-screen bg-brand-main">
      <div className="mx-auto max-w-[1100px] px-6 py-10 md:px-8">
        <div className="mb-8 flex flex-col gap-2">
          <h1 className="text-2xl font-semibold text-gray-900">
            취소/반품 내역
          </h1>
          <p className="text-sm text-gray-600">
            취소 및 반품 신청 내역을 확인하세요.
          </p>
        </div>

        {/* 필터 */}
        <div className="mb-6 flex flex-wrap gap-4">
          <div className="flex gap-2">
            <Button
              variant={filter === "all" ? "default" : "outline"}
              onClick={() => setFilter("all")}
              className={
                filter === "all" ? "bg-brand-orange hover:bg-orange-600" : ""
              }
            >
              전체
            </Button>
            <Button
              variant={filter === "cancel" ? "default" : "outline"}
              onClick={() => setFilter("cancel")}
              className={
                filter === "cancel" ? "bg-brand-orange hover:bg-orange-600" : ""
              }
            >
              주문 취소
            </Button>
            <Button
              variant={filter === "return" ? "default" : "outline"}
              onClick={() => setFilter("return")}
              className={
                filter === "return" ? "bg-brand-orange hover:bg-orange-600" : ""
              }
            >
              반품
            </Button>
          </div>

          <div className="flex gap-2">
            <Button
              variant={statusFilter === "all" ? "default" : "outline"}
              onClick={() => setStatusFilter("all")}
              size="sm"
            >
              전체 상태
            </Button>
            <Button
              variant={statusFilter === "pending" ? "default" : "outline"}
              onClick={() => setStatusFilter("pending")}
              size="sm"
            >
              대기중
            </Button>
            <Button
              variant={statusFilter === "approved" ? "default" : "outline"}
              onClick={() => setStatusFilter("approved")}
              size="sm"
            >
              승인됨
            </Button>
            <Button
              variant={statusFilter === "rejected" ? "default" : "outline"}
              onClick={() => setStatusFilter("rejected")}
              size="sm"
            >
              거부됨
            </Button>
          </div>
        </div>

        {/* 클레임 목록 */}
        {isLoading ? (
          <div className="flex items-center justify-center py-20">
            <Loader2 className="h-8 w-8 animate-spin text-brand-orange" />
            <span className="ml-3 text-gray-600">불러오는 중...</span>
          </div>
        ) : claims.length === 0 ? (
          <Card className="border-gray-200 p-12 text-center">
            <Package className="h-16 w-16 text-gray-300 mx-auto mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 mb-2">
              클레임 내역이 없습니다
            </h3>
            <p className="text-sm text-gray-600">
              취소 또는 반품 신청 내역이 없습니다.
            </p>
          </Card>
        ) : (
          <div className="space-y-4">
            {claims.map((claim) => (
              <Card key={claim.id} className="space-y-4 border-gray-200 p-5">
                <div className="mb-4 flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <Badge className="bg-brand-orange text-white">
                        {TYPE_LABELS[claim.type]}
                      </Badge>
                      <Badge className={getStatusBadgeColor(claim.status)}>
                        {STATUS_LABELS[claim.status]}
                      </Badge>
                    </div>
                    <p className="mt-2 text-sm text-gray-500">
                      클레임 번호: {claim.claim_id}
                    </p>
                    <p className="text-sm text-gray-500">
                      주문 번호: {claim.order_id}
                    </p>
                    <p className="text-sm text-gray-500">
                      신청일: {new Date(claim.created_at).toLocaleDateString()}
                    </p>
                  </div>

                  {claim.status === "pending" && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleOpenCancelDialog(claim.id)}
                      className="text-red-600 hover:bg-red-50"
                    >
                      <X className="mr-1 h-4 w-4" />
                      신청 취소
                    </Button>
                  )}
                </div>

                {/* 상품 목록 */}
                <div className="mb-4 space-y-3 border-t pt-4">
                  {claim.items.map((item, idx) => (
                    <div key={idx} className="flex gap-3">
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
                          {item.quantity}개 · {item.price.toLocaleString()}원
                        </p>
                        {(item.selected_color || item.selected_size) && (
                          <p className="text-xs text-gray-500">
                            {item.selected_color &&
                              `색상: ${item.selected_color}`}
                            {item.selected_color && item.selected_size && " · "}
                            {item.selected_size &&
                              `사이즈: ${item.selected_size}`}
                          </p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                {/* 사유 */}
                <div className="border-t pt-4">
                  <p className="text-sm font-medium text-gray-700">
                    {claim.type === "cancel" ? "취소" : "반품"} 사유
                  </p>
                  <p className="mt-1 text-sm text-gray-600">
                    {REASON_LABELS[claim.reason] || claim.reason}
                  </p>
                  {claim.reason_detail && (
                    <p className="mt-1 text-sm text-gray-500">
                      {claim.reason_detail}
                    </p>
                  )}
                </div>

                {/* 거부 사유 */}
                {claim.status === "rejected" && claim.rejection_reason && (
                  <div className="mt-4 rounded-lg bg-red-50 p-4">
                    <p className="text-sm font-medium text-red-900">
                      거부 사유
                    </p>
                    <p className="mt-1 text-sm text-red-700">
                      {claim.rejection_reason}
                    </p>
                  </div>
                )}

                {/* 환불 금액 */}
                <div className="mt-4 flex items-center justify-between border-t pt-4">
                  <span className="text-sm text-gray-600">환불 예정 금액</span>
                  <span className="text-lg font-semibold text-gray-900">
                    {claim.refund_amount.toLocaleString()}원
                  </span>
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* 취소 확인 모달 */}
      <Dialog open={cancelDialogOpen} onOpenChange={setCancelDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>신청 취소</DialogTitle>
            <DialogDescription>신청을 취소하시겠습니까?</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setCancelDialogOpen(false)}
              disabled={isCanceling}
            >
              아니오
            </Button>
            <Button
              className="bg-brand-orange hover:bg-orange-600 text-white"
              onClick={handleConfirmCancel}
              disabled={isCanceling}
            >
              {isCanceling ? "취소 중..." : "예, 취소합니다"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
