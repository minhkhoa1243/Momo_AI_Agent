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
