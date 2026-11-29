/**
 * POST /api/conversations/import — gộp lịch sử khách (localStorage) vào tài khoản ngay sau khi đăng nhập (A6).
 * Trình duyệt gọi 1 lần rồi xóa bản local. Giới hạn 50 hội thoại × 200 tin nhắn, body ≤ 2 MB.
 */
import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { apiError, readBody } from "@/lib/http";
import { Tracer, requestIdFrom } from "@/lib/trace";

const Message = z.object({
  id: z.string().max(64),
  role: z.enum(["user", "assistant"]),
  content: z.string().max(8000),
  parts: z.array(z.looseObject({ type: z.enum(["text", "products", "clarify", "error"]) })).max(20),
  createdAt: z.string().max(40),
});

const Body = z.object({
  conversations: z
    .array(
      z.object({
        title: z.string().trim().min(1).max(120),
        pinned: z.boolean().default(false),
        createdAt: z.string().max(40),
        updatedAt: z.string().max(40),
        lastIntent: z.looseObject({}).nullish(),
        messages: z.array(Message).max(200),
      }),
    )
    .max(50),
});

export async function POST(request: Request) {
  const tr = new Tracer("import", requestIdFrom(request.headers));
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập để lưu lịch sử");
  const body = await readBody(request, Body, 2 * 1024 * 1024);
  if (!body.ok) return body.response;
  const imported = await tr.step(
    "import",
    () =>
      store.importConversations(
        viewer.id,
        body.data.conversations.map((c) => ({
          conversation: { title: c.title, pinned: c.pinned, theme: null, createdAt: c.createdAt, updatedAt: c.updatedAt, lastIntent: c.lastIntent ?? null },
          messages: c.messages as never,
        })),
      ),
    { n: body.data.conversations.length },
  );
  return Response.json({ imported });
}
