/**
 * /api/outfit/* — BFF cho Studio outfit (A9) → module outfit của C (C9).
 *
 *   POST /api/outfit/decompose          → POST /v1/outfit/decompose
 *   POST /api/outfit/compose            → POST /v1/outfit/compose
 *   POST /api/outfit/render             → POST /v1/outfit/render (202)   ← tính quota outfit
 *   GET  /api/outfit/render/{id}        → GET  /v1/outfit/render/{id}    (web hỏi lại mỗi 2 giây)
 *   GET  /api/outfit/mannequins/match   → GET  /v1/mannequins/match
 *
 * Danh sách endpoint CỐ ĐỊNH (resolveOutfitEndpoint) — không ghép URL từ input, nên không ai dùng BFF
 * để gọi tới chỗ khác bằng token của server (mẫu "Proxying to a backend" trong docs Next.js).
 */
import { getOutfit } from "@/lib/agent";
import { clientIp, getViewer } from "@/lib/auth/viewer";
import { MANNEQUIN_QUERY_KEYS, resolveOutfitEndpoint } from "@/lib/contracts/outfit";
import { apiError } from "@/lib/http";
import { checkQuota } from "@/lib/quota";
import { Tracer, requestIdFrom } from "@/lib/trace";

export const maxDuration = 60;

// Ảnh gửi dạng data URL chỉ dùng ở local; trên Vercel body tối đa ~4.5 MB → dùng /api/upload (Supabase).
const MAX_BODY = 8 * 1024 * 1024;

async function handle(request: Request, ctx: RouteContext<"/api/outfit/[...slug]">) {
  const { slug } = await ctx.params;
  const endpoint = resolveOutfitEndpoint(slug, request.method);
  if (!endpoint) return apiError(404, "NOT_FOUND", "Endpoint outfit không tồn tại");
  const requestId = requestIdFrom(request.headers);
  const tr = new Tracer(`outfit.${endpoint.name}`, requestId);

  let body: unknown;
  if (request.method === "POST") {
    const text = await request.text();
    if (text.length > MAX_BODY) return apiError(413, "BODY_TOO_LARGE", "Ảnh quá lớn — tối đa khoảng 5 MB");
    try {
      body = text ? JSON.parse(text) : {};
    } catch {
      return apiError(400, "BAD_JSON", "Body không phải JSON hợp lệ");
    }
  }

  if (endpoint.name === "render") {
    const v = await tr.step("auth", () => getViewer());
    const q = await tr.step("quota", () => checkQuota(v.viewer, clientIp(request.headers), "outfit"));
    if (!q.ok) {
      return apiError(
        429,
        v.viewer.kind === "guest" ? "GUEST_QUOTA" : "RATE_LIMIT",
        v.viewer.kind === "guest" ? "Khách được 1 lượt phối đồ mỗi ngày. Đăng nhập để dùng tiếp." : "Thử lại sau ít phút.",
        { requestId },
      );
    }
  }

  let query: URLSearchParams | undefined;
  if (endpoint.name === "mannequin_match") {
    const src = new URL(request.url).searchParams;
    query = new URLSearchParams();
    for (const k of MANNEQUIN_QUERY_KEYS) {
      const v = src.get(k);
      if (v) query.set(k, v.slice(0, 10));
    }
  }

  try {
    const res = await tr.step("upstream", () => getOutfit().call({ endpoint, body, query, requestId }, request.signal));
    return Response.json(res.body, { status: res.status, headers: { "X-Request-Id": requestId } });
  } catch (e) {
    return apiError(502, "OUTFIT_UPSTREAM_FAILED", e instanceof Error ? e.message : "Module outfit lỗi", { requestId });
  }
}

export { handle as GET, handle as POST };
