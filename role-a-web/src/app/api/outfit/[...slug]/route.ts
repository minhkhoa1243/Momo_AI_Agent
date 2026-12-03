/**
 * /api/outfit/* — BFF cho Studio outfit (A9) → module outfit của C (C9).
 *
 *   POST /api/outfit/decompose          → POST /v1/outfit/decompose
 *   POST /api/outfit/product-cutout     → POST /v1/outfit/product-cutout
 *   POST /api/outfit/compose            → POST /v1/outfit/compose
 *   POST /api/outfit/render             → POST /v1/outfit/render (202)   ← tính quota outfit
 *   GET  /api/outfit/render/{id}        → GET  /v1/outfit/render/{id}    (web hỏi lại mỗi 2 giây)
 *   GET  /api/outfit/mannequins/match   → GET  /v1/mannequins/match
 *
 * Danh sách endpoint CỐ ĐỊNH (resolveOutfitEndpoint) — không ghép URL từ input, nên không ai dùng BFF
 * để gọi tới chỗ khác bằng token của server (mẫu "Proxying to a backend" trong docs Next.js).
 */
import { getOutfit } from "@/lib/agent";
import { toAgentProfile } from "@/lib/agent/http";
import { UserPreferencesSchema } from "@/lib/contracts/profile";
import { clientIp, getViewer } from "@/lib/auth/viewer";
import { getConfig } from "@/lib/config";
import { MANNEQUIN_QUERY_KEYS, resolveOutfitEndpoint, STUDIO_JOB_ID, type StudioJob } from "@/lib/contracts/outfit";
import { apiError } from "@/lib/http";
import { checkQuota } from "@/lib/quota";
import { Tracer, requestIdFrom } from "@/lib/trace";

export const maxDuration = 120;

// Ảnh gửi dạng data URL chỉ dùng ở local; trên Vercel body tối đa ~4.5 MB → dùng /api/upload (Supabase).
const MAX_BODY = 8 * 1024 * 1024;

async function studioAsset(jobId: string, asset: "photo" | "photo-back" | "model", request: Request) {
  const endpoint = resolveOutfitEndpoint(["studio-ai", jobId], "GET")!;
  const requestId = requestIdFrom(request.headers);
  try {
    const status = await getOutfit().call({ endpoint, requestId }, request.signal);
    const job = status.body as StudioJob;
    const rawUrl = { photo: job.photo_url, "photo-back": job.back_photo_url, model: job.model_url }[asset];
    if (status.status !== 200 || !rawUrl) return apiError(404, "NOT_FOUND", "Chưa có ảnh hoặc mô hình outfit");
    const config = getConfig();
    const url = new URL(rawUrl);
    const expectedName = { photo: /\/photo\.jpg$/, "photo-back": /\/photo-back\.jpg$/, model: /\/[a-z0-9.-]+\.glb$/ }[asset];
    const path = url.pathname;
    const allowedStorage =
      (url.origin === new URL(config.outfitUrl).origin && path.startsWith("/static/studio-ai/")) ||
      (config.supabase && url.origin === new URL(config.supabase.url).origin &&
        /^\/storage\/v1\/object\/public\/[^/]+\/studio-ai\//.test(path));
    if (!allowedStorage || !/\/studio-ai\/[a-f0-9]{64}\/[a-z0-9.-]+$/.test(path) || !expectedName.test(path))
      return apiError(502, "OUTFIT_ASSET_INVALID", "Địa chỉ ảnh hoặc mô hình không hợp lệ");
    const upstream = await fetch(url, { signal: request.signal, redirect: "error", cache: "no-store" });
    if (!upstream.ok || !upstream.body) return apiError(502, "OUTFIT_ASSET_FAILED", "Không tải được ảnh hoặc mô hình");
    return new Response(upstream.body, { headers: {
      "Content-Type": asset === "model" ? "model/gltf-binary" : "image/jpeg",
      "Cache-Control": "private, max-age=300",
      "X-Content-Type-Options": "nosniff",
    } });
  } catch {
    return apiError(502, "OUTFIT_ASSET_FAILED", "Không tải được ảnh hoặc mô hình");
  }
}

async function handle(request: Request, ctx: RouteContext<"/api/outfit/[...slug]">) {
  const { slug } = await ctx.params;
  if (request.method === "GET" && slug.length === 3 && slug[0] === "studio-ai" &&
      STUDIO_JOB_ID.test(slug[1]) && (slug[2] === "photo" || slug[2] === "photo-back" || slug[2] === "model"))
    return studioAsset(slug[1], slug[2], request);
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

  if (
    endpoint.name === "render" ||
    endpoint.name === "studio_ai" ||
    endpoint.name === "product_cutout" ||
    endpoint.name === "product_cutout_batch"
  ) {
    const v = await tr.step("auth", () => getViewer());
    const isRender = endpoint.name !== "product_cutout" && endpoint.name !== "product_cutout_batch";
    const q = await tr.step("quota", () => checkQuota(v.viewer, clientIp(request.headers), isRender ? "outfit" : "browse"));
    if (!q.ok) {
      return apiError(
        429,
        v.viewer.kind === "guest" ? "GUEST_QUOTA" : "RATE_LIMIT",
        v.viewer.kind === "guest" && isRender ? "Khách được 1 lượt phối đồ mỗi ngày. Đăng nhập để dùng tiếp." : "Thử lại sau ít phút.",
        { requestId },
      );
    }
  }

  if (endpoint.name === "compose" && body && typeof body === "object" && !Array.isArray(body)) {
    const { viewer, store } = await tr.step("auth", getViewer);
    const provided = UserPreferencesSchema.nullish().safeParse("user_preferences" in body ? body.user_preferences : undefined);
    if (viewer.kind === "guest" && !provided.success)
      return apiError(400, "INVALID_PROFILE", "Thông tin cá nhân hóa không hợp lệ", { requestId });
    const profile = viewer.kind === "user" ? await store.getProfile(viewer.id) : provided.data;
    body = { ...body, user_preferences: toAgentProfile(profile) };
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
