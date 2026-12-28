import type { AuthResponse } from "@/types/api";

const REFRESH_TOKEN_KEY = "sajo_vts_refresh_token";

let accessToken: string | null = null;
let refreshToken: string | null = readStoredRefreshToken();
let sessionListener: ((auth: AuthResponse) => void) | null = null;
let unauthorizedListener: (() => void) | null = null;

function readStoredRefreshToken(): string | null {
  try {
    return window.sessionStorage.getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

function writeStoredRefreshToken(value: string | null): void {
  try {
    if (value) {
      window.sessionStorage.setItem(REFRESH_TOKEN_KEY, value);
    } else {
      window.sessionStorage.removeItem(REFRESH_TOKEN_KEY);
    }
  } catch {
    // Storage can be blocked in private mode; the in-memory token still works.
  }
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function getRefreshToken(): string | null {
  return refreshToken;
}

export function saveSession(auth: AuthResponse): void {
  accessToken = auth.access_token;
  refreshToken = auth.refresh_token;
  writeStoredRefreshToken(refreshToken);
  sessionListener?.(auth);
}

export function clearSession(): void {
  accessToken = null;
  refreshToken = null;
  writeStoredRefreshToken(null);
}

export function registerSessionHandlers(handlers: {
  onSession: (auth: AuthResponse) => void;
  onUnauthorized: () => void;
}): void {
  sessionListener = handlers.onSession;
  unauthorizedListener = handlers.onUnauthorized;
}

export function notifyUnauthorized(): void {
  unauthorizedListener?.();
}
