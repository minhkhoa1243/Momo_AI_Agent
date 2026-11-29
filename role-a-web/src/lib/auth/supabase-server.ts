import "server-only";
import { createServerClient } from "@supabase/ssr";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { cookies } from "next/headers";
import { getConfig } from "@/lib/config";

/** Client Supabase theo phiên người dùng (đọc/ghi cookie). null nếu chưa cấu hình Supabase. */
export async function createSupabaseServer(): Promise<SupabaseClient | null> {
  const c = getConfig().supabase;
  if (!c) return null;
  const store = await cookies();
  return createServerClient(c.url, c.publishableKey, {
    cookies: {
      getAll: () => store.getAll(),
      setAll: (list) => {
        try {
          for (const { name, value, options } of list) store.set(name, value, options);
        } catch {
          // Gọi từ Server Component thì không ghi được cookie — proxy.ts đã làm mới phiên rồi, bỏ qua.
        }
      },
    },
  });
}

/** Client quyền service role — CHỈ dùng phía server cho việc cần vượt RLS (cấp signed upload URL). */
export function createSupabaseAdmin(): SupabaseClient | null {
  const c = getConfig().supabase;
  if (!c?.serviceRoleKey) return null;
  return createClient(c.url, c.serviceRoleKey, { auth: { persistSession: false, autoRefreshToken: false } });
}
