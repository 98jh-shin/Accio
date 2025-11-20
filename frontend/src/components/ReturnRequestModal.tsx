import { useState } from "react";
import { X, Upload } from "lucide-react";
import { Button } from "./ui/button";
import { toast } from "sonner";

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

interface Order {
  order_id: string;
  order_name: string;
  amount: number;
  status: string;
  items: OrderItem[];
}

interface ReturnRequestModalProps {
  order: Order;
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

const RETURN_REASONS = [
  { value: "defective", label: "상품 불량/파손" },
  { value: "wrong_product", label: "오배송" },
  { value: "not_as_described", label: "상품 정보 상이" },
  { value: "change_mind", label: "단순 변심" },
  { value: "other", label: "기타" },
];

export function ReturnRequestModal({
  order,
  isOpen,
  onClose,
  onSuccess,
}: ReturnRequestModalProps) {
  const [selectedItems, setSelectedItems] = useState<OrderItem[]>(order.items || []);
  const [reason, setReason] = useState("defective");
  const [reasonDetail, setReasonDetail] = useState("");
  const [images, setImages] = useState<string[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  if (!isOpen) return null;

  const handleItemToggle = (item: OrderItem) => {
    setSelectedItems((prev) => {
      const exists = prev.find((i) => i.product_id === item.product_id);
      if (exists) {
        return prev.filter((i) => i.product_id !== item.product_id);
      } else {
        return [...prev, item];
      }
    });
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    if (images.length + files.length > 3) {
      toast.error("최대 3장까지 업로드 가능합니다.");
      return;
    }

    // TODO: 실제 이미지 업로드 API 연동
    // 지금은 임시로 로컬 URL 사용
    const newImages: string[] = [];
    for (let i = 0; i < files.length; i++) {
      const url = URL.createObjectURL(files[i]);
      newImages.push(url);
    }

    setImages((prev) => [...prev, ...newImages]);
    toast.success("이미지가 추가되었습니다.");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (selectedItems.length === 0) {
      toast.error("반품할 상품을 선택해주세요.");
      return;
    }

    if (reason === "other" && !reasonDetail.trim()) {
      toast.error("기타 사유를 입력해주세요.");
      return;
    }

    setIsLoading(true);

    try {
      const response = await fetch(`${API_URL}/api/claims/return`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({
          order_id: order.order_id,
          items: selectedItems.map((item) => ({
            product_id: item.product_id,
            product_name: item.product_name,
            quantity: item.quantity,
            price: item.price,
            image_url: item.image_url || null,
            selected_color: item.selected_color || null,
            selected_size: item.selected_size || null,
          })),
          reason,
          reason_detail: reasonDetail || null,
          images,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "반품 신청에 실패했습니다.");
      }

      toast.success("반품 신청이 완료되었습니다.");
      onSuccess();
      onClose();
    } catch (error) {
      console.error("반품 신청 오류:", error);
      toast.error(
        error instanceof Error ? error.message : "반품 신청에 실패했습니다."
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="relative max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg bg-white p-6 shadow-xl">
        <button
          onClick={onClose}
          className="absolute right-4 top-4 text-gray-400 hover:text-gray-600"
        >
          <X className="h-5 w-5" />
        </button>

        <h2 className="mb-4 text-xl font-bold text-gray-900">반품 신청</h2>

        <div className="mb-4 rounded-lg bg-gray-50 p-4">
          <p className="text-sm text-gray-600">주문번호</p>
          <p className="font-medium text-gray-900">{order.order_id}</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {/* 반품 상품 선택 */}
          <div>
            <label className="mb-2 block text-sm font-medium text-gray-700">
              반품 상품 선택 <span className="text-red-500">*</span>
            </label>
            <div className="space-y-2">
              {order.items.map((item) => (
                <div
                  key={item.product_id}
                  className="flex items-center gap-3 rounded-lg border border-gray-200 p-3"
                >
                  <input
                    type="checkbox"
                    checked={selectedItems.some(
                      (i) => i.product_id === item.product_id
                    )}
                    onChange={() => handleItemToggle(item)}
                    className="h-4 w-4"
                  />
                  {item.image_url && (
                    <img
                      src={item.image_url}
                      alt={item.product_name}
                      className="h-16 w-16 rounded object-cover"
                    />
                  )}
                  <div className="flex-1">
                    <p className="font-medium text-gray-900">
                      {item.product_name}
                    </p>
                    <p className="text-sm text-gray-600">
                      {item.quantity}개 · {item.price.toLocaleString()}원
                    </p>
                    {(item.selected_color || item.selected_size) && (
                      <p className="text-xs text-gray-500">
                        {item.selected_color && `색상: ${item.selected_color}`}
                        {item.selected_color && item.selected_size && " · "}
                        {item.selected_size && `사이즈: ${item.selected_size}`}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* 반품 사유 */}
          <div>
            <label className="mb-2 block text-sm font-medium text-gray-700">
              반품 사유 <span className="text-red-500">*</span>
            </label>
            <select
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 focus:border-brand-orange focus:outline-none focus:ring-1 focus:ring-brand-orange"
              required
            >
              {RETURN_REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>

          {/* 상세 사유 */}
          <div>
            <label className="mb-2 block text-sm font-medium text-gray-700">
              상세 사유 {reason === "other" && <span className="text-red-500">*</span>}
            </label>
            <textarea
              value={reasonDetail}
              onChange={(e) => setReasonDetail(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 focus:border-brand-orange focus:outline-none focus:ring-1 focus:ring-brand-orange"
              rows={3}
              placeholder="반품 사유를 자세히 입력해주세요"
              required={reason === "other"}
            />
          </div>

          {/* 증빙 사진 업로드 */}
          <div>
            <label className="mb-2 block text-sm font-medium text-gray-700">
              증빙 사진 (선택, 최대 3장)
            </label>
            <div className="flex flex-wrap gap-2">
              {images.map((url, index) => (
                <div key={index} className="relative h-20 w-20">
                  <img
                    src={url}
                    alt={`증빙 ${index + 1}`}
                    className="h-full w-full rounded object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => setImages((prev) => prev.filter((_, i) => i !== index))}
                    className="absolute -right-2 -top-2 flex h-6 w-6 items-center justify-center rounded-full bg-red-500 text-white"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
              {images.length < 3 && (
                <label className="flex h-20 w-20 cursor-pointer flex-col items-center justify-center rounded border-2 border-dashed border-gray-300 hover:border-brand-orange">
                  <Upload className="h-6 w-6 text-gray-400" />
                  <span className="mt-1 text-xs text-gray-500">업로드</span>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    onChange={handleImageUpload}
                    className="hidden"
                  />
                </label>
              )}
            </div>
          </div>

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
              disabled={isLoading || selectedItems.length === 0}
              className="flex-1 bg-brand-orange hover:bg-orange-600"
            >
              {isLoading ? "처리 중..." : "반품 신청"}
            </Button>
          </div>
        </form>

        <p className="mt-4 text-xs text-gray-500">
          * 반품 신청 후 판매자 승인 시 환불이 진행됩니다.
          <br />* 상품 불량/오배송의 경우 반품 배송비는 판매자가 부담합니다.
        </p>
      </div>
    </div>
  );
}
