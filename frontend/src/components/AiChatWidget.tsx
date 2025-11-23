import { memo } from "react";
import { AISearchPage } from "./AiSearchPage";

type AiChatWidgetProps = {
  isOpen: boolean;
  onClose: () => void;
};

export const AiChatWidget = memo(function AiChatWidget({
  isOpen,
  onClose,
}: AiChatWidgetProps) {
  if (!isOpen) {
    return null;
  }

  return (
    <div className="pointer-events-none fixed inset-0 z-50 flex items-end justify-end p-4 sm:p-6">
      <div
        className="pointer-events-auto max-w-xl"
        style={{
          marginBottom: "31px",
          marginRight: "31px",
          width: "clamp(300px, 20vw, 370px)",
        }}>
        <div className="rounded-[32px]" style={{ height: "min(60vh, 600px)" }}>
          <AISearchPage variant="widget" onCloseWidget={onClose} />
        </div>
      </div>
    </div>
  );
});
