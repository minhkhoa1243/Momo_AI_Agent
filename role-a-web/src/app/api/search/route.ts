/**
 * POST /api/search — trang "Xem tất cả" (A7) + bấm chip đổi thứ tự (A5). Chuyển tiếp tới POST /v1/search của B.
 */
import { z } from "zod";
import { getAgent } from "@/lib/agent";
import { clientIp, getViewer } from "@/lib/auth/viewer";
import { CHIPS, IntentSchema, SORTS, SOURCES } from "@/lib/contracts/product";
import { apiError, readBody } from "@/lib/http";
import { checkQuota } from "@/lib/quota";
import { Tracer, requestIdFrom } from "@/lib/trace";

const Body = z.object({
  query: z.string().trim().min(1).max(2000),
  intent: IntentSchema.nullish(),
  chips: z.array(z.enum(CHIPS)).max(4).default([]),
  filters: z
    .object({
      price_min: z.number().nonnegative(),
      price_max: z.number().positive(),
      sources: z.array(z.enum(SOURCES)),
      min_rating: z.number().min(0).max(5),
      min_sold: z.number().nonnegative(),
    })
    .partial()
    .default({}),
  sort: z.enum(SORTS).default("relevance"),
  cursor: z.string().max(200).nullish(),
  limit: z.number().int().min(1).max(48).default(24),
  fast_mode: z.boolean().optional(),
});

export async function POST(request: Request) {
  const requestId = requestIdFrom(request.headers);
  const tr = new Tracer("search", requestId);
  const body = await readBody(request, Body);
  if (!body.ok) return body.response;

  const ctx = await tr.step("auth", () => getViewer());
  const quota = await tr.step("quota", () => checkQuota(ctx.viewer, clientIp(request.headers), "browse"));
  if (!quota.ok) return apiError(429, ctx.viewer.kind === "guest" ? "GUEST_QUOTA" : "RATE_LIMIT", "Quá nhiều yêu cầu, thử lại sau", { requestId });

  try {
    const res = await tr.step(
      "agent_search",
      () => getAgent().search({ ...body.data, requestId, userId: ctx.agentUserId }, request.signal),
      { sort: body.data.sort, cursor: body.data.cursor ?? "0" },
    );
    return Response.json(res, { headers: { "X-Request-Id": requestId } });
  } catch (e) {
    return apiError(502, "AGENT_SEARCH_FAILED", e instanceof Error ? e.message : "Agent lỗi", { requestId });
  }
}
