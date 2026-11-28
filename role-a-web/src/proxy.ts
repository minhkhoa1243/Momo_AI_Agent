/**
 * Proxy (Next.js 16 — trước đây gọi là middleware). Chạy trước mọi request khớp `matcher`:
 *   1. Gắn X-Request-Id (nếu chưa có) để ghép log trình duyệt ↔ BFF ↔ agent.
 *   2. Làm mới phiên Supabase (refresh token) 1 lần mỗi lượt điều hướng — theo khuyến nghị của @supabase/ssr.
 * Không kiểm tra quyền ở đây (docs Next: proxy không phải nơi phân quyền) — route handler tự kiểm tra.
 */
import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

export async function proxy(request: NextRequest) {
  const requestId = request.headers.get("x-request-id") ?? crypto.randomUUID();
  const forward = new Headers(request.headers);
  forward.set("x-request-id", requestId);

  let response = NextResponse.next({ request: { headers: forward } });

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (url && key) {
    const supabase = createServerClient(url, key, {
      cookies: {
        getAll: () => request.cookies.getAll(),
        setAll: (list, headers) => {
          for (const { name, value } of list) request.cookies.set(name, value);
          response = NextResponse.next({ request: { headers: forward } });
          for (const { name, value, options } of list) response.cookies.set(name, value, options);
          for (const [k, v] of Object.entries(headers ?? {})) response.headers.set(k, v);
        },
      },
    });
    await supabase.auth.getClaims();
  }
  response.headers.set("x-request-id", requestId);
  return response;
}

export const config = {
  // Bỏ qua file tĩnh và ảnh
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)"],
};
