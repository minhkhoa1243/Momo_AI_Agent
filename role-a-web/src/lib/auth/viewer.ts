import "server-only";
/**
 * "Ai đang gọi?" — dùng ở mọi route handler của BFF.
 *
 *   Supabase đã cấu hình → người dùng Supabase Auth (Google / email), hoặc khách.
 *   Chưa cấu hình        → người dùng "dev" (cookie momo_dev_user, đặt ở /api/dev-login), hoặc khách.
 *   Khách                → cookie momo_guest (uuid, httpOnly) — dùng cho quota và id hội thoại tạm.
 *
 * Đăng nhập dev KHÔNG an toàn (không mật khẩu) → mặc định tắt khi NODE_ENV=production (ALLOW_DEV_LOGIN).
 */
import { cookies } from "next/headers";
import { getConfig } from "@/lib/config";
import { getMemoryStore } from "@/lib/store/memory";
import { SupabaseStore } from "@/lib/store/supabase";
import type { Store } from "@/lib/store/types";
import { createSupabaseServer } from "./supabase-server";

export type Viewer =
  | { kind: "user"; id: string; email: string | null; name: string | null; provider: string }
  | { kind: "guest"; id: string };

export const GUEST_COOKIE = "momo_guest";
export const DEV_USER_COOKIE = "momo_dev_user";
const YEAR = 60 * 60 * 24 * 365;

export function devLoginAllowed(): boolean {
  if (getConfig().supabase) return false;
  const flag = process.env.ALLOW_DEV_LOGIN;
  return flag ? flag === "true" : process.env.NODE_ENV !== "production";
}

export interface ViewerContext {
  viewer: Viewer;
  /** Kho dữ liệu — chỉ có nghĩa với user; khách lưu trên trình duyệt. */
  store: Store;
  /** userId gửi sang agent (X-User-Id). */
  agentUserId: string;
}

export async function getViewer(): Promise<ViewerContext> {
  const jar = await cookies();
  const sb = await createSupabaseServer();
  if (sb) {
    const { data } = await sb.auth.getUser();
    if (data.user) {
      const u = data.user;
      return {
        viewer: {
          kind: "user", id: u.id, email: u.email ?? null,
          name: (u.user_metadata?.full_name as string | undefined) ?? (u.user_metadata?.name as string | undefined) ?? null,
          provider: u.app_metadata?.provider ?? "email",
        },
        store: new SupabaseStore(sb),
        agentUserId: u.id,
      };
    }
  } else if (devLoginAllowed()) {
    const raw = jar.get(DEV_USER_COOKIE)?.value;
    const dev = raw ? safeDecode(raw) : null;
    if (dev) {
      return {
        viewer: { kind: "user", id: dev.id, email: dev.email, name: dev.email.split("@")[0], provider: "dev" },
        store: getMemoryStore(),
        agentUserId: dev.id,
      };
    }
  }
  let guestId = jar.get(GUEST_COOKIE)?.value;
  if (!guestId || !/^[0-9a-f-]{36}$/.test(guestId)) {
    guestId = crypto.randomUUID();
    try {
      jar.set(GUEST_COOKIE, guestId, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", maxAge: YEAR, path: "/" });
    } catch {
      // ngoài route handler / server action thì không ghi được cookie — dùng id tạm cho request này
    }
  }
  return { viewer: { kind: "guest", id: guestId }, store: getMemoryStore(), agentUserId: `guest:${guestId}` };
}

export function encodeDevUser(email: string): string {
  const id = `dev-${Buffer.from(email.toLowerCase()).toString("hex").slice(0, 24)}`;
  return Buffer.from(JSON.stringify({ id, email })).toString("base64url");
}

function safeDecode(raw: string): { id: string; email: string } | null {
  try {
    const v = JSON.parse(Buffer.from(raw, "base64url").toString("utf8")) as { id?: unknown; email?: unknown };
    return typeof v.id === "string" && typeof v.email === "string" ? { id: v.id, email: v.email } : null;
  } catch {
    return null;
  }
}

/** IP người gọi (Vercel đặt x-forwarded-for). Dùng cho quota khách. */
export function clientIp(headers: Headers): string {
  return headers.get("x-forwarded-for")?.split(",")[0]?.trim() || headers.get("x-real-ip") || "unknown";
}
