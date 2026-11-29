/**
 * Đăng nhập DEV (chỉ khi CHƯA cấu hình Supabase và ALLOW_DEV_LOGIN cho phép).
 * Để A dựng luồng "đăng nhập → lịch sử vẫn còn → gộp lịch sử khách" ngay trên máy mà chưa cần Supabase.
 *   POST { email } → đặt cookie        DELETE → đăng xuất
 */
import { z } from "zod";
import { cookies } from "next/headers";
import { DEV_USER_COOKIE, devLoginAllowed, encodeDevUser } from "@/lib/auth/viewer";
import { apiError, readBody } from "@/lib/http";

const Body = z.object({ email: z.email().max(200) });

export async function POST(request: Request) {
  if (!devLoginAllowed()) return apiError(404, "NOT_FOUND", "Không có đăng nhập dev ở môi trường này");
  const body = await readBody(request, Body);
  if (!body.ok) return body.response;
  (await cookies()).set(DEV_USER_COOKIE, encodeDevUser(body.data.email), { httpOnly: true, sameSite: "lax", path: "/", maxAge: 60 * 60 * 24 * 30 });
  return Response.json({ ok: true });
}

export async function DELETE() {
  (await cookies()).delete(DEV_USER_COOKIE);
  return Response.json({ ok: true });
}
