/**
 * Quota & rate limit (A3; Overview §5 "khách ~10 lượt tìm, 1 lượt outfit mỗi ngày"; §12 chống spam chi phí).
 *
 *   Khách : 10 lượt tìm/ngày + 1 lượt render outfit/ngày — đếm theo cookie khách VÀ theo IP
 *           (IP được gấp 3 lần, vì nhiều người có thể dùng chung 1 IP: wifi trường, 4G).
 *   User  : 60 request/giờ (chặn vòng lặp / spam làm cháy tiền API).
 *
 * Hai cài đặt: memory (dev, 1 instance) và Upstash Redis (bắt buộc trên Vercel vì có nhiều instance).
 */
import { Ratelimit } from "@upstash/ratelimit";
import { Redis } from "@upstash/redis";
import { getConfig } from "@/lib/config";

export interface QuotaResult {
  ok: boolean;
  remaining: number;
  limit: number;
  resetAt: number; // epoch ms
}

export interface QuotaStore {
  readonly name: string;
  consume(key: string, limit: number, windowSec: number): Promise<QuotaResult>;
}

export class MemoryQuota implements QuotaStore {
  readonly name = "memory";
  private buckets = new Map<string, { count: number; resetAt: number }>();

  async consume(key: string, limit: number, windowSec: number, now = Date.now()): Promise<QuotaResult> {
    const k = `${key}:${windowSec}`;
    let b = this.buckets.get(k);
    if (!b || b.resetAt <= now) {
      b = { count: 0, resetAt: now + windowSec * 1000 };
      this.buckets.set(k, b);
    }
    if (b.count >= limit) return { ok: false, remaining: 0, limit, resetAt: b.resetAt };
    b.count++;
    return { ok: true, remaining: limit - b.count, limit, resetAt: b.resetAt };
  }
}

export class UpstashQuota implements QuotaStore {
  readonly name = "upstash";
  private limiters = new Map<string, Ratelimit>();
  constructor(private readonly redis: Redis) {}

  async consume(key: string, limit: number, windowSec: number): Promise<QuotaResult> {
    const id = `${limit}/${windowSec}`;
    let rl = this.limiters.get(id);
    if (!rl) {
      rl = new Ratelimit({ redis: this.redis, limiter: Ratelimit.fixedWindow(limit, `${windowSec} s`), prefix: "momo:quota" });
      this.limiters.set(id, rl);
    }
    const r = await rl.limit(key);
    return { ok: r.success, remaining: r.remaining, limit: r.limit, resetAt: r.reset };
  }
}

const g = globalThis as unknown as { __momoQuota?: QuotaStore };
export function getQuotaStore(): QuotaStore {
  if (!g.__momoQuota) {
    const up = getConfig().upstash;
    g.__momoQuota = up ? new UpstashQuota(new Redis({ url: up.url, token: up.token })) : new MemoryQuota();
  }
  return g.__momoQuota;
}

/**
 * search : 1 câu chat (tốn LLM) — tính vào 10 lượt/ngày của khách.
 * browse : lướt "Xem tất cả" / bấm chip đổi thứ tự (B trả từ cache, gần như 0 đồng) — trần riêng ×10.
 * outfit : 1 lượt render lên hình nhân (tốn model ảnh).
 */
export type QuotaKind = "search" | "browse" | "outfit";
const DAY = 86_400;
const HOUR = 3_600;

/**
 * Kiểm tra + trừ 1 lượt. Trả kết quả chặt nhất (ít lượt còn lại nhất).
 * Lỗi Redis → cho qua (fail-open) và log: thà mất vài lượt quota còn hơn sập demo.
 */
export async function checkQuota(
  viewer: { kind: "user" | "guest"; id: string },
  ip: string,
  kind: QuotaKind,
  store: QuotaStore = getQuotaStore(),
  options?: { enforce?: boolean },
): Promise<QuotaResult & { scope: "guest" | "user" }> {
  const c = getConfig();
  if (options?.enforce !== true && c.quotaDisabled) {
    return { ok: true, remaining: -1, limit: -1, resetAt: 0, scope: viewer.kind };
  }
  try {
    if (viewer.kind === "user") {
      const r = await store.consume(`user:${viewer.id}`, c.userHourlyRequests, HOUR);
      return { ...r, scope: "user" };
    }
    const limit = kind === "search" ? c.guestDailySearches : kind === "browse" ? c.guestDailySearches * 10 : c.guestDailyOutfits;
    const byGuest = await store.consume(`guest:${kind}:${viewer.id}`, limit, DAY);
    if (!byGuest.ok) return { ...byGuest, scope: "guest" };
    const byIp = await store.consume(`ip:${kind}:${ip}`, limit * 3, DAY);
    return { ...(byIp.ok ? byGuest : byIp), scope: "guest" };
  } catch (e) {
    console.warn(`bff.quota fail_open kind=${kind} error=${e instanceof Error ? e.message : e}`);
    return { ok: true, remaining: -1, limit: -1, resetAt: 0, scope: viewer.kind };
  }
}
