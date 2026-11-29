/**
 * POST /api/upload — cấp URL để trình duyệt tải ảnh outfit mẫu THẲNG lên Supabase Storage (bucket private
 * user-uploads), không đi qua BFF/agent (Vercel giới hạn body ~4.5 MB).
 *
 * Trả: { path, token, readUrl }. Trình duyệt gọi supabase.storage.from('user-uploads').uploadToSignedUrl(path, token, file),
 * rồi gửi readUrl (signed, 1 giờ) cho /api/outfit/decompose — module của C tải ảnh bằng URL đó.
 * Chưa cấu hình Supabase → 501, trình duyệt tự chuyển sang gửi data URL (chỉ dùng được khi chạy local).
 *
 * Ảnh có người là dữ liệu cá nhân (NĐ 356/2025) → bucket private + job dọn sau 24 giờ (backlog của C).
 */
import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { createSupabaseAdmin } from "@/lib/auth/supabase-server";
import { apiError, readBody } from "@/lib/http";

const TYPES = { "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp" } as const;
const Body = z.object({
  contentType: z.enum(Object.keys(TYPES) as [keyof typeof TYPES, ...(keyof typeof TYPES)[]]),
  size: z.number().int().positive().max(10 * 1024 * 1024),
});

export async function POST(request: Request) {
  const body = await readBody(request, Body);
  if (!body.ok) return body.response;
  const admin = createSupabaseAdmin();
  if (!admin) return apiError(501, "UPLOAD_NOT_CONFIGURED", "Chưa cấu hình Supabase Storage", { fallback: "data_url" });

  const { viewer } = await getViewer();
  const path = `${viewer.kind}/${viewer.id}/${crypto.randomUUID()}.${TYPES[body.data.contentType]}`;
  const bucket = admin.storage.from("user-uploads");
  const up = await bucket.createSignedUploadUrl(path);
  if (up.error) return apiError(502, "UPLOAD_SIGN_FAILED", up.error.message);
  const read = await bucket.createSignedUrl(path, 3600);
  if (read.error) return apiError(502, "UPLOAD_SIGN_FAILED", read.error.message);
  return Response.json({ path, token: up.data.token, readUrl: read.data.signedUrl });
}
