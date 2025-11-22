export interface RecentlyViewedEntry {
  productId: string;
  viewedAt: string;
}

export interface User {
  id: string;
  email: string;
  name: string;
  phone: string;
  address: string;
  points?: number; // 적립금
  recentlyViewed?: RecentlyViewedEntry[];
  isSeller?: boolean; // 판매자 여부
  sellerInfo?: {
    businessName?: string; // 사업자명
    businessNumber?: string; // 사업자 등록번호
    registeredAt?: string; // 판매자 등록일
    contactEmail?: string;
    contactPhone?: string;
    settlementAccount?: {
      bankName?: string;
      accountNumber?: string;
      accountHolder?: string;
    };
    deliverySettings?: {
      baseDeliveryFee?: number;
      freeDeliveryMinAmount?: number;
      returnExchangeDeliveryFee?: number;
    };
    notificationSettings?: {
      newOrderAlert?: boolean;
      lowStockAlert?: boolean;
      settlementAlert?: boolean;
    };
    aiAutomationSettings?: {
      priceOptimization?: boolean;
      stockAlert?: boolean;
      promotionRecommendation?: boolean;
      fraudDetection?: boolean;
    };
  };
}

export interface Product {
  id: string;
  name: string;
  price: number;
  originalPrice?: number;
  image: string;
  category: string;
  brand: string;
  rating: number;
  reviewCount: number;
  description: string;
  images: string[];
  colors?: string[];
  sizes?: string[];
  stock: number;
  createdAt?: string;
  detailImages?: string[];
  reviews?: Review[];
}

export interface CartItem {
  id?: string;
  productId: string;
  product?: Product;
  quantity: number;
  selectedColor?: string;
  selectedSize?: string;
  priceSnapshot?: number;
  nameSnapshot?: string;
  imageSnapshot?: string;
}

export interface Order {
  id: string;
  date: string;
  items: CartItem[];
  total: number;
  status: "배송 준비중" | "배송 중" | "배송 완료";
  address: string;
}

export interface Review {
  id: string;              // 기존 호환성 유지 (reviewId와 동일)
  reviewId: string;        // 새 필드 (백엔드와 일치)
  productId: string;
  userId: string;
  userName: string;
  rating: number;
  content: string;
  images: string[];
  date?: string;           // 기존 호환성 유지 (deprecated)
  createdAt: string;       // 새 필드
  updatedAt: string;       // 새 필드
  helpful: number;
  isHelpful?: boolean;     // 현재 사용자가 도움됨 눌렀는지 (클라이언트 상태)
  status: "active" | "deleted";
  // 상품 정보 (JOIN 결과 - Optional)
  productName?: string;
  productImage?: string;
  productPrice?: number;
}

export interface ReviewCreateRequest {
  rating: number;
  content: string;
  images?: string[];
}

export interface ReviewUpdateRequest {
  rating?: number;
  content?: string;
  images?: string[];
}

export interface ReviewListResponse {
  total: number;
  reviews: Review[];
}

export interface HelpfulResponse {
  success: boolean;
  helpful: number;
  isHelpful: boolean;
}

export interface WishlistItem {
  wishlist_id: string;
  product: Product;
  added_at: string | null;
}

export interface PaymentResult {
  orderId: string;
  totalAmount: number;
  method: string;
  approvedAt: string;
  status?: string;
}
