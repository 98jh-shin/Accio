import { useNavigate } from "react-router-dom";
import { Button } from "../components/ui/button";

/**
 * AI 응답 메시지에서 리뷰 탭 링크를 감지하여 버튼으로 변환
 *
 * 사용법:
 * ```tsx
 * import { renderMessageWithReviewLinks } from "../utils/renderReviewLink";
 *
 * function MessageComponent({ message }: { message: string }) {
 *   const navigate = useNavigate();
 *   return <div>{renderMessageWithReviewLinks(message, navigate)}</div>;
 * }
 * ```
 *
 * AI 응답 형식:
 * "등산 관련 리뷰를 찾았습니다. [리뷰 보기](/product/123?tab=reviews&reviewIds=r1,r2&keywords=등산)"
 */
export function renderMessageWithReviewLinks(
  message: string,
  navigate: ReturnType<typeof useNavigate>
) {
  // 리뷰 탭 링크 패턴: [텍스트](/product/...?tab=reviews...)
  const reviewLinkPattern = /\[([^\]]+)\]\((\/product\/[^)]*tab=reviews[^)]*)\)/g;

  const parts: (string | JSX.Element)[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = reviewLinkPattern.exec(message)) !== null) {
    // 링크 이전의 텍스트
    if (match.index > lastIndex) {
      parts.push(message.substring(lastIndex, match.index));
    }

    // 링크를 버튼으로 변환
    const buttonText = match[1];
    const url = match[2];

    parts.push(
      <Button
        key={match.index}
        onClick={() => navigate(url)}
        className="mx-2 my-1"
        size="sm"
      >
        {buttonText}
      </Button>
    );

    lastIndex = reviewLinkPattern.lastIndex;
  }

  // 마지막 남은 텍스트
  if (lastIndex < message.length) {
    parts.push(message.substring(lastIndex));
  }

  return parts.length > 0 ? parts : message;
}

/**
 * 간단한 버전: 리뷰 링크가 있는지만 확인
 */
export function hasReviewLink(message: string): boolean {
  const reviewLinkPattern = /\[([^\]]+)\]\((\/product\/[^)]*tab=reviews[^)]*)\)/;
  return reviewLinkPattern.test(message);
}

/**
 * 리뷰 링크 URL만 추출
 */
export function extractReviewLink(message: string): string | null {
  const reviewLinkPattern = /\[([^\]]+)\]\((\/product\/[^)]*tab=reviews[^)]*)\)/;
  const match = message.match(reviewLinkPattern);
  return match ? match[2] : null;
}
