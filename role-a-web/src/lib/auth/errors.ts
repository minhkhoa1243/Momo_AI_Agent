/**
 * Lỗi đăng nhập Supabase → khóa thông báo dễ hiểu (messages/*.json → login.errors.<key>).
 * Dùng chung cho trình duyệt (login-view) và /auth/callback (lỗi trên URL khi link email/Google hỏng).
 * Mã lỗi: node_modules/@supabase/auth-js/dist/module/lib/error-codes.d.ts
 */

/** Trang đặt mật khẩu mới — link "Quên mật khẩu" trong email dẫn về đây (qua /auth/callback). */
export const RESET_PATH = "/login?mode=reset";

export const AUTH_ERROR_KEYS = [
  "invalidCredentials",
  "emailNotConfirmed",
  "emailExists",
  "weakPassword",
  "passwordMismatch",
  "samePassword",
  "invalidEmail",
  "emailNotAuthorized",
  "rateLimited",
  "signupDisabled",
  "providerDisabled",
  "linkExpired",
  "linkInvalid",
  "denied",
  "sessionMissing",
  "network",
  "unknown",
] as const;
export type AuthErrorKey = (typeof AUTH_ERROR_KEYS)[number];

const BY_CODE: Record<string, AuthErrorKey> = {
  invalid_credentials: "invalidCredentials",
  email_not_confirmed: "emailNotConfirmed",
  provider_email_needs_verification: "emailNotConfirmed",
  user_already_exists: "emailExists",
  email_exists: "emailExists",
  identity_already_exists: "emailExists",
  weak_password: "weakPassword",
  same_password: "samePassword",
  email_address_invalid: "invalidEmail",
  // SMTP mặc định của Supabase chỉ gửi thư cho thành viên của project → email khác bị từ chối
  email_address_not_authorized: "emailNotAuthorized",
  over_request_rate_limit: "rateLimited",
  over_email_send_rate_limit: "rateLimited",
  signup_disabled: "signupDisabled",
  email_provider_disabled: "signupDisabled",
  provider_disabled: "providerDisabled",
  oauth_provider_not_supported: "providerDisabled",
  otp_expired: "linkExpired",
  flow_state_expired: "linkExpired",
  // PKCE: link mở ở trình duyệt khác với lúc bấm gửi → không có code_verifier
  flow_state_not_found: "linkInvalid",
  bad_code_verifier: "linkInvalid",
  bad_oauth_state: "linkInvalid",
  bad_oauth_callback: "linkInvalid",
  access_denied: "denied",
  session_not_found: "sessionMissing",
  session_expired: "sessionMissing",
  refresh_token_not_found: "sessionMissing",
  reauthentication_needed: "sessionMissing",
};

export function isAuthErrorKey(v: unknown): v is AuthErrorKey {
  return typeof v === "string" && (AUTH_ERROR_KEYS as readonly string[]).includes(v);
}

/** Lỗi ném ra từ supabase-js (AuthError có `code`, `name`) hoặc fetch → khóa thông báo. */
export function authErrorKey(e: unknown): AuthErrorKey {
  const err = (e ?? {}) as { code?: unknown; name?: unknown; message?: unknown; status?: unknown };
  if (typeof err.code === "string" && BY_CODE[err.code]) return BY_CODE[err.code];
  if (err.name === "AuthRetryableFetchError" || (err.name === "TypeError" && /fetch/i.test(String(err.message)))) return "network";
  if (err.name === "AuthSessionMissingError") return "sessionMissing";
  if (err.status === 429) return "rateLimited";
  return "unknown";
}

/**
 * Lỗi Supabase gửi kèm URL khi chuyển về /auth/callback, ví dụ
 * `?error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired`.
 * null nếu URL không báo lỗi.
 */
export function callbackErrorKey(params: URLSearchParams): AuthErrorKey | null {
  const code = params.get("error_code");
  const error = params.get("error");
  if (!code && !error) return null;
  if (code && BY_CODE[code]) return BY_CODE[code];
  if (/expired/i.test(params.get("error_description") ?? "")) return "linkExpired";
  if (error && BY_CODE[error]) return BY_CODE[error];
  return "unknown";
}
