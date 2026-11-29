/** DELETE /api/outfits/[id] — xóa 1 outfit đã lưu. RLS (Supabase) / tách theo user (memory) chặn xóa của người khác. */
import { getViewer } from "@/lib/auth/viewer";
import { apiError } from "@/lib/http";

export async function DELETE(_req: Request, ctx: RouteContext<"/api/outfits/[id]">) {
  const { id } = await ctx.params;
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const ok = await store.deleteOutfit(viewer.id, id);
  return ok ? new Response(null, { status: 204 }) : apiError(404, "OUTFIT_NOT_FOUND", "Không tìm thấy outfit");
}
