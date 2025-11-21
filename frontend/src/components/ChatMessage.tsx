import React from 'react';
import { Sparkles } from 'lucide-react';

// Props 타입 정의
interface ChatMessageProps {
  message: {
    role: 'user' | 'assistant';
    content: string;
    images?: string[];
  };
  isLastMessage: boolean;
  isStreaming: boolean;
}

const ChatMessage = React.memo<ChatMessageProps>(
  ({ message, isLastMessage, isStreaming }) => {
    return (
      <div
        className={`flex ${
          message.role === 'user' ? 'justify-end' : 'justify-start'
        }`}
      >
        <div
          className={`max-w-[85%] rounded-lg p-3 ${
            message.role === 'user'
              ? 'bg-brand-orange text-white'
              : 'bg-gray-100 text-gray-900'
          }`}
        >
          {message.role === 'assistant' && (
            <div className="mb-2 flex items-center gap-2">
              <div
                className="flex h-5 w-5 items-center justify-center rounded-full"
                style={{
                  background: 'linear-gradient(to right, #f2641d, #fff)',
                }}
              >
                <Sparkles className="h-3 w-3 text-white" />
              </div>
              <span className="text-xs text-gray-500">AI 어시스턴트</span>
            </div>
          )}

          {message.images && message.images.length > 0 && (
            <div className="mb-2 flex flex-wrap gap-2">
              {message.images.map((imgUrl, imgIdx) => (
                <img
                  key={imgIdx}
                  src={imgUrl}
                  alt={`Message image ${imgIdx + 1}`}
                  className="h-20 w-20 rounded object-cover"
                />
              ))}
            </div>
          )}

          <p className="whitespace-pre-wrap text-sm">
            {message.content}
            {message.role === 'assistant' &&
              isStreaming &&
              isLastMessage && (
                <span className="typing-indicator">
                  <span className="dot"></span>
                  <span className="dot"></span>
                  <span className="dot"></span>
                </span>
              )}
          </p>
        </div>
      </div>
    );
  },
  (prevProps, nextProps) => {
    // React.memo 비교 함수
    // true 반환 = 리렌더링 스킵
    // false 반환 = 리렌더링 실행
    return (
      prevProps.message.content === nextProps.message.content &&
      prevProps.isStreaming === nextProps.isStreaming &&
      prevProps.isLastMessage === nextProps.isLastMessage
    );
  }
);

ChatMessage.displayName = 'ChatMessage';

export default ChatMessage;
