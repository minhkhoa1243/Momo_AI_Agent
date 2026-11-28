/**
 * GET /auth/callback — Supabase chuyển về đây sau đăng nhập Google / xác minh email / đặt lại mật khẩu.
 * Đổi `code` lấy phiên (cookie), rồi chuyển về trang cũ. `next` chỉ nhận đường dẫn nội bộ (chống open redirect).
 * Nhớ khai báo URL này trong Supabase → Authentication → URL Configuration → Redirect URLs.
 */
import { NextResponse } from "next/server";
import { createSupabaseServer } from "@/lib/auth/supabase-server";

export async function GET(request: Request) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  const nextParam = url.searchParams.get("next") ?? "/";
  const next = nextParam.startsWith("/") && !nextParam.startsWith("//") ? nextParam : "/";
  const sb = await createSupabaseServer();
  if (sb && code) {
    const { error } = await sb.auth.exchangeCodeForSession(code);
    if (!error) return NextResponse.redirect(new URL(`${next}${next.includes("?") ? "&" : "?"}login=1`, url.origin));
  }
  return NextResponse.redirect(new URL("/login?error=callback", url.origin));
}
