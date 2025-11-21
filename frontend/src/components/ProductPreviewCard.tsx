// import { useState, useEffect } from "react";
// import { Star, Heart, Loader2, ShoppingCart } from "lucide-react";
// import { toast } from "sonner";
// import { Button } from "./ui/button";
// import { Badge } from "./ui/badge";
// import { ImageWithFallback } from "./figma/ImageWithFallback";
// import type { Product } from "../types";
// import { cn } from "./ui/utils";
// import { useAppState } from "../context/app-state";

// interface ProductPreviewCardProps {
//   product: Product;
//   onOpen: (productId: string) => void;
//   primaryLabel?: string;
//   onPrimaryAction?: (product: Product) => void;
//   meta?: string;
//   className?: string;
//   rating?: number;
//   reviewCount?: number;
//   originalPrice?: number;
//   isHomeLarge?: boolean;
// }

// export function ProductPreviewCard({
//   product,
//   onOpen,
//   primaryLabel,
//   onPrimaryAction,
//   meta,
//   className,
//   rating,
//   reviewCount,
//   originalPrice,
//   isHomeLarge,
// }: ProductPreviewCardProps) {
//   const {
//     addToCart,
//     currentUser,
//     addToWishlist,
//     removeFromWishlist,
//     wishlistMap,
//   } = useAppState();
//   const [wishlistLoading, setWishlistLoading] = useState(false);
//   const [addingToCart, setAddingToCart] = useState(false);

//   // ✅ Context의 wishlistMap에서 직접 읽기 (API 호출 없음!)
//   const isWishlisted = wishlistMap[product.id] ?? false;

//   const imageSrc =
//     product.image ||
//     (Array.isArray(product.images) && product.images[0]) ||
//     "https://via.placeholder.com/400x400?text=No+Image";

//   const handleOpen = () => {
//     onOpen(product.id);
//   };

//   const handleAddToCart = async (e: React.MouseEvent) => {
//     e.stopPropagation();

//     try {
//       setAddingToCart(true);
//       addToCart({
//         productId: product.id,
//         product,
//         quantity: 1,
//         priceSnapshot: product.price,
//         nameSnapshot: product.name,
//         imageSnapshot: product.image ?? product.images?.[0],
//       });
//       toast.success("장바구니에 상품이 추가되었습니다.");
//     } catch (error) {
//       console.error("Failed to add to cart:", error);
//       toast.error("장바구니에 추가하지 못했습니다.");
//     } finally {
//       setAddingToCart(false);
//     }
//   };

//   const handleToggleWishlist = async (e: React.MouseEvent) => {
//     e.stopPropagation();

//     if (!currentUser) {
//       toast.error("로그인 후 찜할 수 있습니다.");
//       return;
//     }

//     setWishlistLoading(true);
//     try {
//       // ✅ Context의 wishlistMap이 자동으로 업데이트되므로 setState 불필요
//       if (isWishlisted) {
//         await removeFromWishlist(product.id);
//         toast.success("찜 목록에서 제거되었습니다.");
//       } else {
//         await addToWishlist(product.id);
//         toast.success("찜 목록에 추가되었습니다.");
//       }
//     } catch (error: any) {
//       console.error("Failed to toggle wishlist:", error);
//       toast.error(error.message || "오류가 발생했습니다.");
//     } finally {
//       setWishlistLoading(false);
//     }
//   };

//   return (
//     <div
//       className={cn(
//         "flex flex-col h-full cursor-pointer overflow-hidden rounded text-left transition hover:shadow-lg group bg-white/5 backdrop-blur-sm border border-white/10",
//         className
//       )}>
//       <div
//         onClick={handleOpen}
//         className="relative aspect-square overflow-hidden bg-gray-50 flex-shrink-0 cursor-pointer focus:outline-none">
//         <div className="w-full h-full">
//           <ImageWithFallback
//             src={imageSrc}
//             alt={product.name}
//             className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
//             loading="lazy"
//           />
//         </div>
//         {originalPrice && originalPrice > (product.price ?? 0) && (
//           <Badge className="absolute left-2 top-2 border-0 bg-red-500 text-xs text-white z-10">
//             {Math.round((1 - (product.price ?? 0) / originalPrice) * 100)}%
//           </Badge>
//         )}
//         <div className="absolute inset-0 bg-black/0 group-hover:bg-black/10 transition-colors duration-300" />
//         <div
//           className={cn(
//             "absolute flex gap-2 opacity-0 group-hover:opacity-100 transition-opacity duration-300",
//             isHomeLarge ? "bottom-3 right-3" : "bottom-2 right-2"
//           )}>
//           <button
//             type="button"
//             disabled={addingToCart}
//             className={cn(
//               "rounded-full bg-white backdrop-blur-sm text-black font-bold border border-white/40 hover:bg-white/70 transition disabled:opacity-50 flex items-center justify-center",
//               isHomeLarge ? "w-11 h-11 text-xs" : "w-10 h-10 text-xs"
//             )}
//             onClick={handleAddToCart}>
//             {addingToCart ? (
//               <Loader2
//                 className={
//                   isHomeLarge ? "h-5 w-5 animate-spin" : "h-4 w-4 animate-spin"
//                 }
//               />
//             ) : (
//               <ShoppingCart className={isHomeLarge ? "h-5 w-5" : "h-4 w-4"} />
//             )}
//           </button>
//           <button
//             type="button"
//             disabled={wishlistLoading}
//             className={cn(
//               "rounded-full font-semibold transition disabled:opacity-50 flex items-center justify-center backdrop-blur-sm border ",
//               isHomeLarge ? "w-11 h-11 text-xs" : "w-10 h-10 text-xs",
//               isWishlisted
//                 ? "bg-red-500/60 text-white hover:bg-red-500/80 border-red-400/50"
//                 : "bg-white text-black hover:bg-white/70 border-white/40"
//             )}
//             onClick={handleToggleWishlist}>
//             {wishlistLoading ? (
//               <Loader2
//                 className={
//                   isHomeLarge ? "h-4 w-4 animate-spin" : "h-3 w-3 animate-spin"
//                 }
//               />
//             ) : (
//               <Heart
//                 className={cn(
//                   isHomeLarge ? "h-5 w-5" : "h-4 w-4",
//                   isWishlisted ? "fill-white" : ""
//                 )}
//               />
//             )}
//           </button>
//         </div>
//       </div>

//       <div className="p-4 flex-1 flex flex-col justify-between min-h-[120px] bg-white/5 backdrop-blur-sm border-t border-white/10">
//         <div className="space-y-1">
//           {product.brand && (
//             <p className="text-xs uppercase tracking-wide text-gray-500">
//               {product.brand}
//             </p>
//           )}
//           <button
//             type="button"
//             onClick={handleOpen}
//             className="line-clamp-1 w-full text-left text-sm font-medium text-gray-900 hover:underline">
//             {product.name}
//           </button>
//           {meta && <p className="text-xs text-gray-500">{meta}</p>}
//         </div>
//         <div className="space-y-2">
//           <div className="flex items-baseline gap-1">
//             <span className="text-lg font-semibold text-gray-900">
//               {(product.price ?? 0).toLocaleString()}원
//             </span>
//           </div>
//           {originalPrice && originalPrice > (product.price ?? 0) && (
//             <p className="text-xs text-gray-400 line-through">
//               {originalPrice.toLocaleString()}원
//             </p>
//           )}
//           {(rating ?? 0) > 0 && (
//             <div className="flex items-center gap-1 text-xs text-gray-600">
//               <Star className="h-3 w-3 fill-gray-900 text-gray-900" />
//               <span>{(rating ?? 0).toFixed(1)}</span>
//               {reviewCount !== undefined && (
//                 <span className="text-gray-400">
//                   ({reviewCount.toLocaleString()})
//                 </span>
//               )}
//             </div>
//           )}
//         </div>
//       </div>
//       {primaryLabel && onPrimaryAction && (
//         <Button
//           variant="outline"
//           size="sm"
//           className="mx-4 mb-4 bg-brand-sub text-white"
//           onClick={() => onPrimaryAction(product)}>
//           {primaryLabel}
//         </Button>
//       )}
//     </div>
//   );
// }

// export function ProductPreviewSkeleton() {
//   return (
//     <div className="flex flex-col h-full">
//       <div className="aspect-square w-full rounded bg-gray-100 animate-pulse" />
//       <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
//         <div className="space-y-2">
//           <div className="h-3 w-16 rounded bg-gray-100 animate-pulse" />
//           <div className="h-4 w-3/4 rounded bg-gray-100 animate-pulse" />
//         </div>
//         <div className="h-4 w-1/2 rounded bg-gray-100 animate-pulse" />
//       </div>
//     </div>
//   );
// }
// 개선된 코드 시작
import { useState } from "react";
import { Star, Heart, Loader2, ShoppingCart, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";
import { ImageWithFallback } from "./figma/ImageWithFallback";
import type { Product } from "../types";
import { cn } from "./ui/utils";
import { useAppState } from "../context/app-state";

interface ProductPreviewCardProps {
  product: Product;
  onOpen: (productId: string) => void;
  primaryLabel?: string;
  onPrimaryAction?: (product: Product) => void;
  meta?: string;
  className?: string;
  rating?: number;
  reviewCount?: number;
  originalPrice?: number;
  isHomeLarge?: boolean;
}

export function ProductPreviewCard({
  product,
  onOpen,
  primaryLabel,
  onPrimaryAction,
  meta,
  className,
  rating,
  reviewCount,
  originalPrice,
  isHomeLarge,
}: ProductPreviewCardProps) {
  const {
    addToCart,
    currentUser,
    addToWishlist,
    removeFromWishlist,
    wishlistMap,
  } = useAppState();
  const [wishlistLoading, setWishlistLoading] = useState(false);
  const [addingToCart, setAddingToCart] = useState(false);

  const isWishlisted = wishlistMap[product.id] ?? false;

  const imageSrc =
    product.image ||
    (Array.isArray(product.images) && product.images[0]) ||
    "https://via.placeholder.com/400x400?text=No+Image";

  const handleOpen = () => {
    onOpen(product.id);
  };

  const handleAddToCart = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      setAddingToCart(true);
      addToCart({
        productId: product.id,
        product,
        quantity: 1,
        priceSnapshot: product.price,
        nameSnapshot: product.name,
        imageSnapshot: product.image ?? product.images?.[0],
      });
      toast.success("장바구니에 담았습니다.");
    } catch (error) {
      console.error("Failed to add to cart:", error);
      toast.error("오류가 발생했습니다.");
    } finally {
      setAddingToCart(false);
    }
  };

  const handleToggleWishlist = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!currentUser) {
      toast.error("로그인이 필요합니다.");
      return;
    }
    setWishlistLoading(true);
    try {
      if (isWishlisted) {
        await removeFromWishlist(product.id);
        toast.success("찜 목록에서 삭제했습니다.");
      } else {
        await addToWishlist(product.id);
        toast.success("찜 목록에 추가했습니다.");
      }
    } catch (error: any) {
      console.error("Failed to toggle wishlist:", error);
      toast.error(error.message || "오류가 발생했습니다.");
    } finally {
      setWishlistLoading(false);
    }
  };

  // 할인율 계산
  const discountRate =
    originalPrice && originalPrice > (product.price ?? 0)
      ? Math.round((1 - (product.price ?? 0) / originalPrice) * 100)
      : 0;

  return (
    <div
      onClick={handleOpen}
      className={cn(
        // 카드 전체 컨테이너: 화이트 배경 + 부드러운 그림자 + 둥근 모서리
        "group relative flex flex-col h-full w-full cursor-pointer overflow-hidden rounded-2xl border border-gray-100 bg-white transition-all duration-300",
        "hover:shadow-[0_8px_30px_rgb(0,0,0,0.06)] hover:-translate-y-1 hover:border-gray-200",
        className
      )}>
      {/* --- Image Section --- */}
      <div className="relative aspect-[1/1] w-full overflow-hidden bg-gray-50">
        <ImageWithFallback
          src={imageSrc}
          alt={product.name}
          className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
          loading="lazy"
        />

        {/* 할인 뱃지: 더 심플하고 모던하게 */}
        {discountRate > 0 && (
          <div className="absolute left-3 top-3 z-10">
            <Badge className="rounded-md bg-black/90 px-2 py-1 text-xs font-bold text-white backdrop-blur-sm">
              {discountRate}% OFF
            </Badge>
          </div>
        )}

        {/* 오버레이 그라데이션 (텍스트 가독성보다는 분위기 연출용) */}
        <div className="absolute inset-0 bg-gradient-to-t from-black/5 to-transparent opacity-0 transition-opacity duration-300 group-hover:opacity-100" />

        {/* --- Floating Action Buttons (Glassmorphism) --- */}
        <div className="absolute bottom-3 right-3 flex gap-2 translate-y-4 opacity-0 transition-all duration-300 group-hover:translate-y-0 group-hover:opacity-100">
          {/* 장바구니 버튼 */}
          <button
            type="button"
            disabled={addingToCart}
            onClick={handleAddToCart}
            className={cn(
              "flex items-center justify-center rounded-full border border-white/20 bg-white/80 text-gray-900 backdrop-blur-md transition-all hover:bg-black hover:text-white disabled:opacity-50 shadow-sm",
              isHomeLarge ? "h-10 w-10" : "h-9 w-9"
            )}>
            {addingToCart ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              // 모던함을 위해 Plus 아이콘 혹은 심플한 ShoppingCart 사용
              <Plus className="h-5 w-5" strokeWidth={2.5} />
            )}
          </button>

          {/* 위시리스트 버튼 */}
          <button
            type="button"
            disabled={wishlistLoading}
            onClick={handleToggleWishlist}
            className={cn(
              "flex items-center justify-center rounded-full border border-white/20 backdrop-blur-md transition-all shadow-sm",
              isHomeLarge ? "h-10 w-10" : "h-9 w-9",
              isWishlisted
                ? "bg-red-50 text-red-500 hover:bg-red-100"
                : "bg-white/80 text-gray-900 hover:bg-black hover:text-white"
            )}>
            {wishlistLoading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Heart
                className={cn(
                  "h-4 w-4 transition-colors",
                  isWishlisted && "fill-current"
                )}
                strokeWidth={2.5}
              />
            )}
          </button>
        </div>
      </div>

      {/* --- Content Section --- */}
      <div className="flex flex-1 flex-col justify-between p-4">
        <div className="space-y-1.5">
          <div className="flex items-start justify-between gap-2">
            <div className="space-y-1 w-full">
              {product.brand && (
                <p className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
                  {product.brand}
                </p>
              )}
              <h3 className="line-clamp-2 text-sm font-medium text-gray-800 group-hover:text-black transition-colors">
                {product.name}
              </h3>
            </div>
          </div>

          {meta && <p className="text-xs text-gray-500">{meta}</p>}
        </div>

        <div className="mt-3 flex items-end justify-between">
          <div className="flex flex-col">
            {originalPrice && originalPrice > (product.price ?? 0) && (
              <span className="text-xs text-gray-400 line-through decoration-gray-300">
                {originalPrice.toLocaleString()}
              </span>
            )}
            <span className="text-lg font-bold tracking-tight text-gray-900">
              {(product.price ?? 0).toLocaleString()}
              <span className="text-sm font-normal text-gray-500 ml-0.5">
                원
              </span>
            </span>
          </div>

          {/* 별점 (있을 때만 표시) */}
          {(rating ?? 0) > 0 && (
            <div className="flex items-center gap-1 mb-1">
              <Star className="h-3 w-3 fill-yellow-400 text-yellow-400" />
              <span className="text-xs font-medium text-gray-700">
                {(rating ?? 0).toFixed(1)}
              </span>
              {reviewCount !== undefined && (
                <span className="text-[10px] text-gray-400">
                  ({reviewCount > 999 ? "999+" : reviewCount})
                </span>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Primary Action Button (Optional) */}
      {primaryLabel && onPrimaryAction && (
        <div className="px-4 pb-4 pt-0">
          <Button
            variant="default"
            className="w-full rounded-lg bg-brand-sub text-white hover:bg-brand-sub/90"
            onClick={(e) => {
              e.stopPropagation();
              onPrimaryAction(product);
            }}>
            {primaryLabel}
          </Button>
        </div>
      )}
    </div>
  );
}

export function ProductPreviewSkeleton() {
  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-gray-100 bg-white">
      <div className="aspect-square w-full bg-gray-100 animate-pulse" />
      <div className="flex flex-1 flex-col justify-between p-4 space-y-3">
        <div className="space-y-2">
          <div className="h-3 w-16 rounded bg-gray-100 animate-pulse" />
          <div className="h-4 w-3/4 rounded bg-gray-100 animate-pulse" />
        </div>
        <div className="flex justify-between items-end">
          <div className="h-5 w-1/3 rounded bg-gray-100 animate-pulse" />
          <div className="h-3 w-8 rounded bg-gray-100 animate-pulse" />
        </div>
      </div>
    </div>
  );
}
