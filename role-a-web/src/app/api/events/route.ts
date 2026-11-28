/**
 * POST /api/events — trình duyệt báo sự kiện (bấm "Mua trên…" = click_out, chia sẻ) → POST /v1/events của B.
 * B dùng để tính tỉ lệ bấm ra sàn + chi phí mỗi lượt (B13, B15 — số liệu cho slide kinh doanh).
 * Gọi bằng navigator.sendBeacon nên luôn trả 204 nhanh; lỗi phía agent chỉ log.
 */
import { after } from "next/server";
import { z } from "zod";
import { getAgent } from "@/lib/agent";
import { clientIp, getViewer } from "@/lib/auth/viewer";
import { readBody } from "@/lib/http";
import { checkQuota } from "@/lib/quota";
import { requestIdFrom } from "@/lib/trace";

const Body = z.object({
  type: z.enum(["click_out", "share"]),
  payload: z.object({ product_id: z.string().max(200), source: z.string().max(40), price: z.number().nonnegative().optional(), position: z.number().int().min(0).max(100).optional() }).loose(),
});

export async function POST(request: Request) {
  const body = await readBody(request, Body, 4 * 1024);
  if (!body.ok) return body.response;
  const { viewer, agentUserId } = await getViewer();
  const q = await checkQuota(viewer, clientIp(request.headers), "browse");
  if (!q.ok) return new Response(null, { status: 204 });
  const requestId = requestIdFrom(request.headers);
  // Ghi sau khi đã trả response — không làm chậm điều hướng ra sàn
  after(() => getAgent().recordEvent({ type: body.data.type, userId: agentUserId, requestId, payload: body.data.payload }));
  return new Response(null, { status: 204 });
}
