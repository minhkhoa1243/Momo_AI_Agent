/**
 * GET /auth/callback — Supabase chuyển về đây sau đăng nhập Google / xác minh email / đặt lại mật khẩu.
 * Đổi `code` lấy phiên (cookie), rồi chuyển về trang cũ. `next` chỉ nhận đường dẫn nội bộ (chống open redirect).
 * Nhớ khai báo URL này trong Supabase → Authentication → URL Configuration → Redirect URLs.
 */
import { NextResponse } from "next/server";
import { createSupabaseServer } from "@/lib/auth/supabase-server";
import { publicOrigin, safeNextPath } from "@/lib/http";

export async function GET(request: Request) {
  const url = new URL(request.url);
  const origin = publicOrigin(request); // KHÔNG dùng url.origin: sau proxy của Render nó là https://0.0.0.0:10000
  const code = url.searchParams.get("code");
  const next = safeNextPath(url.searchParams.get("next"));
  const sb = await createSupabaseServer();
  if (sb && code) {
    const { error } = await sb.auth.exchangeCodeForSession(code);
    if (!error) return NextResponse.redirect(new URL(`${next}${next.includes("?") ? "&" : "?"}login=1`, origin));
  }
  return NextResponse.redirect(new URL("/login?error=callback", origin));
}
