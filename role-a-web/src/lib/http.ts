/** Tiện ích chung cho route handler: lỗi JSON thống nhất, đọc body có kiểm tra schema. */
import type { z } from "zod";

export interface ApiError {
  error: { code: string; message: string; requestId?: string; [k: string]: unknown };
}

export function apiError(status: number, code: string, message: string, extra: Record<string, unknown> = {}, headers?: HeadersInit) {
  return Response.json({ error: { code, message, ...extra } } satisfies ApiError, { status, headers });
}

export async function readBody<T extends z.ZodType>(
  request: Request,
  schema: T,
  maxBytes = 64 * 1024,
): Promise<{ ok: true; data: z.infer<T> } | { ok: false; response: Response }> {
  const len = Number(request.headers.get("content-length") ?? 0);
  if (len > maxBytes) return { ok: false, response: apiError(413, "BODY_TOO_LARGE", `Body vượt ${Math.round(maxBytes / 1024)} KB`) };
  let raw: unknown;
  try {
    const text = await request.text();
    if (text.length > maxBytes) return { ok: false, response: apiError(413, "BODY_TOO_LARGE", `Body vượt ${Math.round(maxBytes / 1024)} KB`) };
    raw = text ? JSON.parse(text) : {};
  } catch {
    return { ok: false, response: apiError(400, "BAD_JSON", "Body không phải JSON hợp lệ") };
  }
  const parsed = schema.safeParse(raw);
  if (!parsed.success) {
    return { ok: false, response: apiError(400, "BAD_REQUEST", "Dữ liệu gửi lên không hợp lệ", { issues: parsed.error.issues.slice(0, 5) }) };
  }
  return { ok: true, data: parsed.data };
}

/**
 * Origin công khai của web (để redirect). Sau proxy (Render, Docker…) server standalone thấy `request.url`
 * là địa chỉ nội bộ, vd https://0.0.0.0:10000 → redirect hỏng. Thứ tự: PUBLIC_SITE_URL (đặt tay, vd tên miền
 * riêng) → X-Forwarded-Host/Proto do proxy gửi → Host → request.url.
 * Header giả mạo chỉ làm redirect về đúng host mà chính người gửi đã gọi tới → không thành open redirect.
 */
export function publicOrigin(request: Request, env: Record<string, string | undefined> = process.env): string {
  const fixed = env.PUBLIC_SITE_URL?.trim();
  if (fixed) return fixed.replace(/\/+$/, "");
  const url = new URL(request.url);
  const first = (v: string | null) => v?.split(",")[0]?.trim() || null;
  const host = first(request.headers.get("x-forwarded-host")) ?? first(request.headers.get("host"));
  const proto = first(request.headers.get("x-forwarded-proto")) ?? url.protocol.replace(":", "");
  if (!host || !/^[a-z0-9.-]+(:\d+)?$/i.test(host) || !/^https?$/.test(proto)) return url.origin;
  return `${proto}://${host}`;
}

/** Tham số `next` sau đăng nhập: chỉ nhận đường dẫn nội bộ. Chặn "//evil.com" và "/\evil.com" (URL coi "\" như "/"). */
export function safeNextPath(n: string | null | undefined): string {
  return n && /^\/(?![/\\])/.test(n) && !/[\r\n]/.test(n) ? n : "/";
}
