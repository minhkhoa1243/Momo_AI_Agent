/**
 * GET /auth/callback — Supabase chuyển về đây sau đăng nhập Google / xác minh email / đặt lại mật khẩu.
 * Nhớ khai báo URL này trong Supabase → Authentication → URL Configuration → Redirect URLs.
 *
 * Hai dạng link:
 *   ?code=…                      PKCE (mặc định): đổi code lấy phiên. Chỉ chạy ở ĐÚNG trình duyệt đã bấm gửi.
 *   ?token_hash=…&type=…         link email theo mẫu khuyến nghị của Supabase SSR → chạy cả khi mở ở máy khác
 *                                (Supabase → Auth → Email Templates: {{ .SiteURL }}/auth/callback?token_hash={{ .TokenHash }}&type=email).
 * Thành công → về `next` (chỉ nhận đường dẫn nội bộ — chống open redirect). Đặt lại mật khẩu → /login?mode=reset.
 * Lỗi → /login?error=<khóa> để trang đăng nhập nói rõ chuyện gì xảy ra (link hết hạn, đã hủy, mở sai trình duyệt…).
 */
import type { EmailOtpType } from "@supabase/supabase-js";
import { NextResponse } from "next/server";
import { RESET_PATH, authErrorKey, callbackErrorKey, type AuthErrorKey } from "@/lib/auth/errors";
import { createSupabaseServer } from "@/lib/auth/supabase-server";
import { publicOrigin, safeNextPath } from "@/lib/http";

const OTP_TYPES = new Set<EmailOtpType>(["signup", "email", "recovery", "invite", "magiclink", "email_change"]);

export async function GET(request: Request) {
  const url = new URL(request.url);
  const origin = publicOrigin(request); // KHÔNG dùng url.origin: sau proxy của Render nó là https://0.0.0.0:10000
  const params = url.searchParams;
  const fail = (key: AuthErrorKey) => NextResponse.redirect(new URL(`/login?error=${key}`, origin));

  const fromUrl = callbackErrorKey(params);
  if (fromUrl) return fail(fromUrl);

  const sb = await createSupabaseServer();
  if (!sb) return fail("unknown");

  const code = params.get("code");
  const tokenHash = params.get("token_hash");
  const type = params.get("type") as EmailOtpType | null;
  let next = safeNextPath(params.get("next"));

  if (tokenHash && type && OTP_TYPES.has(type)) {
    const { error } = await sb.auth.verifyOtp({ type, token_hash: tokenHash });
    if (error) return fail(authErrorKey(error));
    if (type === "recovery") next = RESET_PATH;
  } else if (code) {
    const { error } = await sb.auth.exchangeCodeForSession(code);
    if (error) return fail(authErrorKey(error));
  } else {
    return fail("linkInvalid");
  }
  return NextResponse.redirect(new URL(`${next}${next.includes("?") ? "&" : "?"}login=1`, origin));
}
