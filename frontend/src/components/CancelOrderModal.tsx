import { useState } from "react";
import { X } from "lucide-react";
import { Button } from "./ui/button";
import { toast } from "sonner";

const API_URL = (import.meta.env.VITE_API_URL as string) || "";

interface Order {
  order_id: string;
  order_name: string;
  amount: number;
  status: string;
}

interface CancelOrderModalProps {
  order: Order;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

const CANCEL_REASONS = [
  { value: "change_mind", label: "단순 변심" },
  { value: "duplicate_order", label: "중복 주문" },
  { value: "wrong_product", label: "잘못된 상품 주문" },
  { value: "other", label: "기타" },
];

export function CancelOrderModal({
  order,
  isOpen,
  onClose,
  onSuccess,
}: CancelOrderModalProps) {
  const [reason, setReason] = useState("change_mind");
  const [reasonDetail, setReasonDetail] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (reason === "other" && !reasonDetail.trim()) {
      toast.error("기타 사유를 입력해주세요.");
      return;
    }

    setIsLoading(true);

    try {
      const response = await fetch(`${API_URL}/api/claims/cancel`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({
          order_id: order.order_id,
          reason,
          reason_detail: reasonDetail || null,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "주문 취소 신청에 실패했습니다.");
      }

      toast.success("주문 취소 신청이 완료되었습니다.");
      onSuccess();
      onClose();
    } catch (error) {
      console.error("주문 취소 오류:", error);
      toast.error(
        error instanceof Error ? error.message : "주문 취소 신청에 실패했습니다."
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="relative w-full max-w-md rounded-lg bg-white p-6 shadow-xl">
        <button
          onClick={onClose}
          className="absolute right-4 top-4 text-gray-400 hover:text-gray-600"
        >
          <X className="h-5 w-5" />
        </button>

        <h2 className="mb-4 text-xl font-bold text-gray-900">주문 취소 신청</h2>

        <div className="mb-4 rounded-lg bg-gray-50 p-4">
          <p className="text-sm text-gray-600">주문번호</p>
          <p className="font-medium text-gray-900">{order.order_id}</p>
          <p className="mt-2 text-sm text-gray-600">주문명</p>
          <p className="font-medium text-gray-900">{order.order_name}</p>
          <p className="mt-2 text-sm text-gray-600">결제금액</p>
          <p className="font-medium text-gray-900">
            {order.amount.toLocaleString()}원
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-2 block text-sm font-medium text-gray-700">
              취소 사유 <span className="text-red-500">*</span>
            </label>
            <select
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 focus:border-brand-orange focus:outline-none focus:ring-1 focus:ring-brand-orange"
              required
            >
              {CANCEL_REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>

          {reason === "other" && (
            <div>
              <label className="mb-2 block text-sm font-medium text-gray-700">
                상세 사유 <span className="text-red-500">*</span>
              </label>
              <textarea
                value={reasonDetail}
                onChange={(e) => setReasonDetail(e.target.value)}
                className="w-full rounded-md border border-gray-300 px-3 py-2 focus:border-brand-orange focus:outline-none focus:ring-1 focus:ring-brand-orange"
                rows={3}
                placeholder="취소 사유를 입력해주세요"
                required
              />
            </div>
          )}

          <div className="flex gap-3">
            <Button
              type="button"
              variant="outline"
              onClick={onClose}
              disabled={isLoading}
              className="flex-1"
            >
              취소
            </Button>
            <Button
              type="submit"
              disabled={isLoading}
              className="flex-1 bg-brand-orange hover:bg-orange-600"
            >
              {isLoading ? "처리 중..." : "취소 신청"}
            </Button>
          </div>
        </form>

        <p className="mt-4 text-xs text-gray-500">
          * 취소 신청 후 판매자 승인 시 환불이 진행됩니다.
        </p>
      </div>
    </div>
  );
}
