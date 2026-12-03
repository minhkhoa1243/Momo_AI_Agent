/**
 * Cấu hình phía server, đọc từ biến môi trường. Đây là NƠI DUY NHẤT quyết định chế độ chạy.
 *
 * Không điền gì → chạy 100% local: agent giả (mock), outfit giả, lưu trong bộ nhớ, đăng nhập dev.
 * Mỗi phần bật thật độc lập: có AGENT_URL + AGENT_MODE=http thì gọi agent của B, có Supabase thì
 * dùng Supabase Auth + DB, có Upstash thì quota dùng Redis.
 */

export type AgentMode = "mock" | "http";

export interface AppConfig {
  agentMode: AgentMode;
  agentUrl: string;
  agentApiKey: string;
  outfitMode: AgentMode;
  outfitUrl: string;
  agentTimeoutMs: number;
  supabase: { url: string; publishableKey: string; serviceRoleKey: string } | null;
  upstash: { url: string; token: string } | null;
  guestDailySearches: number;
  guestDailyOutfits: number;
  userHourlyRequests: number;
  /** QUOTA_DISABLED=true → bỏ mọi giới hạn lượt (chỉ dùng khi test). */
  quotaDisabled: boolean;
  debugTrace: boolean;
}

function int(v: string | undefined, fallback: number): number {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isFinite(n) && n >= 0 ? n : fallback;
}

export function readConfig(env: Record<string, string | undefined> = process.env): AppConfig {
  const sbUrl = env.NEXT_PUBLIC_SUPABASE_URL ?? "";
  const sbKey = env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";
  const agentUrl = (env.AGENT_URL ?? "http://localhost:8000").replace(/\/+$/, "");
  return {
    agentMode: env.AGENT_MODE === "http" ? "http" : "mock",
    agentUrl,
    agentApiKey: env.AGENT_API_KEY ?? "",
    outfitMode: env.OUTFIT_MODE === "http" ? "http" : "mock",
    // Khi module C đã ghép vào service của B, OUTFIT_URL = AGENT_URL
    outfitUrl: (env.OUTFIT_URL ?? agentUrl).replace(/\/+$/, ""),
    agentTimeoutMs: int(env.AGENT_TIMEOUT_MS, 30_000),
    supabase:
      sbUrl && sbKey
        ? { url: sbUrl, publishableKey: sbKey, serviceRoleKey: env.SUPABASE_SERVICE_ROLE_KEY ?? "" }
        : null,
    upstash:
      env.UPSTASH_REDIS_REST_URL && env.UPSTASH_REDIS_REST_TOKEN
        ? { url: env.UPSTASH_REDIS_REST_URL, token: env.UPSTASH_REDIS_REST_TOKEN }
        : null,
    guestDailySearches: int(env.GUEST_DAILY_SEARCHES, 10),
    guestDailyOutfits: int(env.GUEST_DAILY_OUTFITS, 1),
    userHourlyRequests: int(env.USER_HOURLY_REQUESTS, 60),
    quotaDisabled: env.QUOTA_DISABLED !== "false",
    debugTrace: env.DEBUG_TRACE !== "false",
  };
}

let cached: AppConfig | null = null;
export function getConfig(): AppConfig {
  cached ??= readConfig();
  return cached;
}

/** Mô tả chế độ đang chạy — KHÔNG chứa bí mật. Trả ở GET /api/config để debug trên cloud. */
export function describeConfig(c: AppConfig = getConfig()) {
  return {
    agent: c.agentMode === "http" ? `http ${c.agentUrl}${c.agentApiKey ? " (có key)" : " (không key — chỉ dùng được với agent chạy local)"}` : "mock",
    outfit: c.outfitMode === "http" ? `http ${c.outfitUrl}` : "mock",
    auth_and_data: c.supabase ? "supabase" : "memory (dev login)",
    quota: c.upstash ? "upstash" : "memory",
    guest_limits: c.quotaDisabled ? "KHÔNG GIỚI HẠN (QUOTA_DISABLED)" : `${c.guestDailySearches} tìm/ngày, ${c.guestDailyOutfits} outfit/ngày`,
    user_limit: c.quotaDisabled ? "KHÔNG GIỚI HẠN (QUOTA_DISABLED)" : `${c.userHourlyRequests} lượt/giờ`,
    agent_timeout_ms: c.agentTimeoutMs,
  };
}
