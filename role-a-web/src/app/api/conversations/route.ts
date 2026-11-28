/** GET /api/conversations — danh sách hội thoại của user (A6). Khách nhận [] (lịch sử khách nằm trên trình duyệt). */
import { getViewer } from "@/lib/auth/viewer";

export async function GET() {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return Response.json({ items: [], guest: true });
  const items = await store.listConversations(viewer.id);
  return Response.json({ items, guest: false });
}
