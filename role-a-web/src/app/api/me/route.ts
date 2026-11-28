/** GET /api/me — ai đang dùng app + chế độ đăng nhập (UI dựa vào đây để hiện nút Google/email hay đăng nhập dev). */
import { devLoginAllowed, getViewer } from "@/lib/auth/viewer";
import { getConfig } from "@/lib/config";

export async function GET() {
  const { viewer } = await getViewer();
  const c = getConfig();
  return Response.json({
    viewer: viewer.kind === "user" ? { kind: "user", email: viewer.email, name: viewer.name, provider: viewer.provider } : { kind: "guest" },
    auth: c.supabase ? "supabase" : devLoginAllowed() ? "dev" : "none",
    limits: { guestDailySearches: c.guestDailySearches, guestDailyOutfits: c.guestDailyOutfits },
  });
}
