import axios from "axios";

const API_URL =
  ((import.meta as any).env?.VITE_API_URL as string | undefined) || "";

// 전역 Promise로 중복 호출 방지
let refreshPromise: Promise<void> | null = null;

/**
 * Access Token 갱신 (전역에서 공유하여 중복 호출 방지)
 * - 이미 갱신 중이면 기존 Promise 재사용
 * - axios 인터셉터와 fetch 스트리밍 모두 이 함수 사용
 */
export async function refreshAccessToken(): Promise<void> {
  if (!refreshPromise) {
    refreshPromise = axios
      .post(
        `${API_URL}/api/auth/refresh`,
        {},
        { withCredentials: true, skipAuthRefresh: true } // 인터셉터 무한 루프 방지
      )
      .then(() => {})
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

/**
 * 인증 실패 시 로그아웃 처리
 * - logout 함수는 React Context에서 전달받음
 */
export function handleAuthFailure(logout: () => void): void {
  console.error("토큰 갱신 실패: 로그아웃 처리");
  logout();
  if (window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}
