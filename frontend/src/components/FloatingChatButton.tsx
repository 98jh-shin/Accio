import { memo, useCallback } from "react";
import { Sparkles } from "lucide-react";
import { useNavigate } from "react-router-dom";

type FloatingChatButtonProps = {
  onClick?: () => void;
};

export const FloatingChatButton = memo(function FloatingChatButton({
  onClick,
}: FloatingChatButtonProps) {
  const navigate = useNavigate();

  const handleClick = useCallback(() => {
    if (onClick) {
      onClick();
      return;
    }
    navigate("/aisearch");
  }, [navigate, onClick]);

  return (
    <button
      type="button"
      onClick={handleClick}
      className="fixed bottom-6 right-6 z-40 flex h-11 w-11 items-center justify-center rounded-full bg-brand-orange text-white transition hover:scale-105 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-brand-orange"
      aria-label="AI 채팅 열기">
      <Sparkles className="h-6 w-6" />
    </button>
  );
});
