/**
 * /api/conversations/[id]
 *   GET    → { conversation, messages }  (mở lại hội thoại không phải tìm lại — tool results lưu trong parts)
 *   PATCH  → đổi tên / ghim / theme
 *   DELETE → xóa
 */
import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { apiError, readBody } from "@/lib/http";
import { PRESETS } from "@/lib/theme";

const Patch = z
  .object({
    title: z.string().trim().min(1).max(120),
    pinned: z.boolean(),
    theme: z
      .object({
        preset: z.union([z.enum(PRESETS.map((p) => p.id) as [string, ...string[]]), z.literal("custom")]),
        bubble: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
        emoji: z.string().max(8).optional(),
        agentNickname: z.string().trim().max(40).optional(),
      })
      .nullable(),
  })
  .partial();

async function userOr401() {
  const ctx = await getViewer();
  return ctx.viewer.kind === "user" ? { ...ctx, uid: ctx.viewer.id } : null;
}

export async function GET(_req: Request, ctx: RouteContext<"/api/conversations/[id]">) {
  const { id } = await ctx.params;
  const u = await userOr401();
  if (!u) return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const conversation = await u.store.getConversation(u.uid, id);
  if (!conversation) return apiError(404, "CONVERSATION_NOT_FOUND", "Không tìm thấy cuộc trò chuyện");
  const messages = await u.store.listMessages(u.uid, id);
  return Response.json({ conversation, messages });
}

export async function PATCH(request: Request, ctx: RouteContext<"/api/conversations/[id]">) {
  const { id } = await ctx.params;
  const u = await userOr401();
  if (!u) return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const body = await readBody(request, Patch);
  if (!body.ok) return body.response;
  const updated = await u.store.updateConversation(u.uid, id, body.data);
  return updated ? Response.json(updated) : apiError(404, "CONVERSATION_NOT_FOUND", "Không tìm thấy cuộc trò chuyện");
}

export async function DELETE(_req: Request, ctx: RouteContext<"/api/conversations/[id]">) {
  const { id } = await ctx.params;
  const u = await userOr401();
  if (!u) return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const ok = await u.store.deleteConversation(u.uid, id);
  return ok ? new Response(null, { status: 204 }) : apiError(404, "CONVERSATION_NOT_FOUND", "Không tìm thấy cuộc trò chuyện");
}
