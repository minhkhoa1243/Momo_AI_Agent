/**
 * POST /api/chat — BFF cho khung chat (A4). Trả text/event-stream gồm các UiEvent (lib/contracts/events.ts).
 * Pipeline chi tiết: lib/chat-pipeline.ts.
 */
import { z } from "zod";
import { getAgent } from "@/lib/agent";
import { clientIp, getViewer } from "@/lib/auth/viewer";
import { chatStream, loadContext } from "@/lib/chat-pipeline";
import { CHAT_IMAGE_MAX_LENGTH, CHAT_IMAGE_PREFIX } from "@/lib/contracts/chat-image";
import { CHIPS, IntentSchema, ProductCardSchema, SOURCES } from "@/lib/contracts/product";
import { apiError, readBody } from "@/lib/http";
import { checkQuota } from "@/lib/quota";
import { Tracer, requestIdFrom } from "@/lib/trace";

export const maxDuration = 120;

const Body = z.object({
  conversationId: z.uuid().nullish(),
  message: z.string().trim().min(1).max(2000),
  imageData: z.string().max(CHAT_IMAGE_MAX_LENGTH).startsWith(CHAT_IMAGE_PREFIX).optional(),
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
    .optional(),
  locale: z.enum(["vi", "en"]).default("vi"),
  // 4 field dưới chỉ được dùng cho KHÁCH (lịch sử nằm trên trình duyệt). User: server tự nạp từ DB.
  previousIntent: IntentSchema.nullish(),
  previousProducts: z.array(ProductCardSchema).max(12).optional(),
  history: z.array(z.object({ role: z.enum(["user", "assistant"]), content: z.string().max(4000) })).max(20).default([]),
  profile: z
    .object({
      gender: z.enum(["male", "female"]).nullish(),
      size: z.string().max(4).nullish(),
      height_cm: z.number().nullish(),
      weight_kg: z.number().nullish(),
    })
    .nullish(),
});

export async function POST(request: Request) {
  const requestId = requestIdFrom(request.headers);
  const tr = new Tracer("chat", requestId);
  const body = await readBody(request, Body, CHAT_IMAGE_MAX_LENGTH + 64 * 1024);
  if (!body.ok) return body.response;
  const input = body.data;

  const ctx = await tr.step("auth", () => getViewer());
  const quota = await tr.step("quota", () => checkQuota(ctx.viewer, clientIp(request.headers), "search"), { kind: ctx.viewer.kind });
  if (!quota.ok) {
    return apiError(
      429,
      ctx.viewer.kind === "guest" ? "GUEST_QUOTA" : "RATE_LIMIT",
      ctx.viewer.kind === "guest" ? "Bạn đã dùng hết lượt tìm miễn phí hôm nay. Đăng nhập để tiếp tục." : "Bạn gửi quá nhanh, thử lại sau ít phút.",
      { resetAt: quota.resetAt, requestId },
      { "X-Request-Id": requestId },
    );
  }

  const loaded = await tr.step("load_context", () => loadContext({ ...input, conversationId: input.conversationId ?? null }, ctx));
  if (loaded.notFound) return apiError(404, "CONVERSATION_NOT_FOUND", "Không tìm thấy cuộc trò chuyện", { requestId });

  const agent = getAgent();
  const stream = chatStream({
    agent,
    ctx,
    tracer: tr,
    userText: input.message,
    clientSignal: request.signal,
    request: {
      conversationId: loaded.conversationId,
      messages: [...loaded.history, { role: "user", content: input.message }],
      imageData: input.imageData,
      previousIntent: loaded.previousIntent,
      previousProducts: loaded.previousProducts,
      chips: input.chips,
      filters: input.filters,
      locale: input.locale,
      userId: ctx.agentUserId,
      requestId,
      profile: loaded.profile,
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
      "X-Request-Id": requestId,
      ...(quota.remaining >= 0 ? { "X-Quota-Remaining": String(quota.remaining) } : {}),
    },
  });
}
