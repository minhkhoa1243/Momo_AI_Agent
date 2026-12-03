/**
 * Gọi agent thật của B (FastAPI trên Railway) và module outfit của C.
 *
 * Header gửi kèm mọi request (ARCHITECTURE.md §3.1):
 *   Authorization: Bearer AGENT_API_KEY   — agent từ chối nếu sai, nên trình duyệt không gọi thẳng được
 *   X-User-Id, X-Request-Id, Accept-Language, X-Contract-Version
 * Không bao giờ chuyển tiếp Cookie/Authorization của người dùng sang agent.
 */
import { normalizeAgentEvent, type UiEvent } from "@/lib/contracts/events";
import { SOURCES, SearchResponseSchema, compareFromCard, type SearchRequest, type SearchResponse } from "@/lib/contracts/product";
import { parseJson, readSse } from "@/lib/sse";
import type { AgentClient, AgentEvent, ChatRequest, HealthResult, OutfitCall, OutfitClient, OutfitResult, ViewerProfile } from "./types";

const CONTRACT_VERSION = "1";

function headers(apiKey: string, requestId: string, userId: string, locale = "vi", accept = "application/json") {
  return {
    Authorization: `Bearer ${apiKey}`,
    "Content-Type": "application/json",
    Accept: accept,
    "Accept-Language": locale,
    "X-Request-Id": requestId,
    "X-User-Id": userId,
    "X-Contract-Version": CONTRACT_VERSION,
  };
}

async function ping(url: string, timeoutMs = 3000): Promise<HealthResult> {
  const t0 = performance.now();
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(timeoutMs), cache: "no-store" });
    return { ok: r.ok, latencyMs: Math.round(performance.now() - t0), detail: r.ok ? undefined : `HTTP ${r.status}` };
  } catch (e) {
    return { ok: false, latencyMs: Math.round(performance.now() - t0), detail: e instanceof Error ? e.message : String(e) };
  }
}

export class HttpAgentClient implements AgentClient {
  readonly name = "http";
  constructor(
    private readonly baseUrl: string,
    private readonly apiKey: string,
    private readonly timeoutMs: number,
  ) {}

  async *chat(req: ChatRequest, signal: AbortSignal): AsyncIterable<UiEvent> {
    // Body đúng ChatStreamRequest trong contracts/openapi.yaml của B
    const last = req.messages.at(-1);
    const body = {
      conversation_id: req.conversationId,
      user_id: req.userId,
      message: last?.content ?? "",
      image_data: req.imageData,
      history: req.messages.slice(0, -1),
      previous_intent: req.previousIntent ?? null,
      previous_products: (req.previousProducts ?? []).slice(0, 8).map((p) => ({
        id: p.id,
        source: p.source,
        title: p.title,
        brand: p.brand ?? null,
        category: p.category ?? "tops",
        price: p.price,
        original_price: p.original_price ?? null,
        currency: p.currency ?? "VND",
        rating: p.rating ?? null,
        rating_count: p.rating_count ?? 0,
        sold_count: p.sold_count ?? 0,
        shop_name: p.shop_name ?? p.brand ?? p.source,
        shop_badge: p.shop_badge ?? null,
        url: p.url,
        affiliate_url: p.affiliate_url ?? null,
        images: p.images ?? [],
        attributes: p.attributes ?? {},
      })),
      chips: req.chips,
      price_min: req.filters?.price_min ?? null,
      price_max: req.filters?.price_max ?? null,
      sources: req.filters?.sources ?? [],
      locale: req.locale,
      profile: toAgentProfile(req.profile),
      limit: 12,
    };
    // Render free: agent đang khởi động/ngủ dậy → proxy của Render trả 502/503/504 ngay, request CHƯA tới uvicorn
    // → gửi lại POST là an toàn. Thử lại có giãn cách tới khi hết AGENT_TIMEOUT_MS.
    const timeoutMs = req.imageData ? Math.max(this.timeoutMs, 60_000) : this.timeoutMs;
    const overall = AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]);
    let res: Response;
    for (let attempt = 0; ; attempt++) {
      try {
        res = await fetch(`${this.baseUrl}/v1/chat/stream`, {
          method: "POST",
          headers: headers(this.apiKey, req.requestId, req.userId, req.locale, "text/event-stream"),
          body: JSON.stringify(body),
          signal: overall,
          redirect: "error",
          cache: "no-store",
        });
      } catch (e) {
        yield errorEvent(e, "AGENT_UNREACHABLE");
        return;
      }
      if (!WAKING_STATUSES.has(res.status) || overall.aborted) break;
      await res.body?.cancel().catch(() => undefined);
      if (attempt === 0) yield { type: "status", step: "waking_agent", message: req.locale === "en" ? "Waking up the assistant, one moment..." : "Đang đánh thức trợ lý, chờ chút nhé..." };
      console.warn(`bff.agent retry status=${res.status} attempt=${attempt + 1} rid=${req.requestId}`);
      if (!(await sleep(Math.min(1000 * 2 ** attempt, 8000), overall))) break;
    }
    if (!res.ok || !res.body) {
      yield { type: "error", code: `AGENT_HTTP_${res.status}`, message: `Agent trả HTTP ${res.status}`, retryable: res.status >= 500 };
      return;
    }
    try {
      for await (const msg of readSse(res.body)) {
        const ev = normalizeAgentEvent(msg.event, parseJson(msg.data) ?? msg.data);
        if (ev) yield ev;
        else console.warn(`bff.agent unknown_event event=${msg.event} rid=${req.requestId}`);
      }
    } catch (e) {
      yield errorEvent(e, "AGENT_STREAM_BROKEN");
    }
  }

  /**
   * B phân trang bằng page/page_size; UI dùng cursor → cursor = số trang kế tiếp.
   * B chưa lọc theo sao/lượt bán tối thiểu → BFF lọc trên trang trả về (gần đúng; đã ghi trong tài liệu 06 §Rà soát).
   */
  async search(req: SearchRequest & { requestId: string; userId: string }, signal: AbortSignal): Promise<SearchResponse> {
    const page = Math.max(1, Number.parseInt(req.cursor ?? "1", 10) || 1);
    const pageSize = Math.min(50, req.limit ?? 24);
    const intent = req.intent;
    const keyword = intent?.keywords_vi?.[0] || intent?.keywords_en?.[0];
    const query = intent?.is_refinement && keyword ? [keyword, intent.brand].filter(Boolean).join(" ") : req.query;
    const lower = [req.filters?.price_min, intent?.price_min].filter((price): price is number => price != null);
    const upper = [req.filters?.price_max, intent?.price_max].filter((price): price is number => price != null);
    const priceMin = lower.length ? Math.max(...lower) : null;
    const priceMax = upper.length ? Math.min(...upper) : null;
    const allowed = intent?.include_sources;
    const excluded = intent?.exclude_sources ?? intent?.excluded_sources;
    const sources = SOURCES.filter((source) => (!allowed?.length || allowed.includes(source))
      && !excluded?.includes(source) && (!req.filters?.sources?.length || req.filters.sources.includes(source)));
    if (!sources.length || (priceMin !== null && priceMax !== null && priceMin > priceMax)) {
      return { items: [], total: 0 };
    }
    const body = {
      query,
      chips: req.chips,
      price_min: priceMin,
      price_max: priceMax,
      sources: sources.length === SOURCES.length ? [] : sources,
      category: req.intent?.category ?? null,
      gender: req.intent?.gender ?? null,
      sort_by: req.sort ?? "relevance",
      page,
      page_size: pageSize,
      fast_mode: Boolean(req.fast_mode),
    };
    const res = await fetch(`${this.baseUrl}/v1/search`, {
      method: "POST",
      headers: headers(this.apiKey, req.requestId, req.userId),
      body: JSON.stringify(body),
      signal: AbortSignal.any([signal, AbortSignal.timeout(this.timeoutMs)]),
      redirect: "error",
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`Agent /v1/search HTTP ${res.status}`);
    const raw = (await res.json()) as { items?: unknown[]; total?: number; relaxed_constraints?: string[]; failed_sources?: string[] };
    const parsed = SearchResponseSchema.parse({ ...raw, items: raw.items ?? [] });
    const f = req.filters ?? {};
    const items = parsed.items.filter((p) => (!f.min_rating || (p.rating ?? 0) >= f.min_rating) && (!f.min_sold || (p.sold_count ?? 0) >= f.min_sold));
    return {
      ...parsed,
      items,
      next_cursor: page * pageSize < (raw.total ?? 0) ? String(page + 1) : null,
      price_compare: items.map(compareFromCard).filter((g): g is NonNullable<typeof g> => g !== null),
      sources_missing: raw.failed_sources ?? [],
    };
  }

  /** Ghi sự kiện cho unit economics (B13): click_out, share. Lỗi thì bỏ qua — không ảnh hưởng người dùng. */
  async recordEvent(ev: AgentEvent): Promise<void> {
    await fetch(`${this.baseUrl}/v1/events`, {
      method: "POST",
      headers: headers(this.apiKey, ev.requestId, ev.userId),
      body: JSON.stringify({ type: ev.type, user_id: ev.userId, session_id: ev.sessionId, payload: ev.payload }),
      signal: AbortSignal.timeout(3000),
      redirect: "error",
    }).catch(() => undefined);
  }

  health() {
    return ping(`${this.baseUrl}/health`);
  }
}

export class HttpOutfitClient implements OutfitClient {
  readonly name = "http";
  constructor(
    private readonly baseUrl: string,
    private readonly apiKey: string,
    private readonly timeoutMs: number,
  ) {}

  async call(call: OutfitCall, signal: AbortSignal): Promise<OutfitResult> {
    const url = new URL(call.endpoint.path, this.baseUrl + "/");
    if (call.query) url.search = call.query.toString();
    const overall = AbortSignal.any([signal, AbortSignal.timeout(this.timeoutMs)]);
    const body = call.endpoint.method === "POST" ? JSON.stringify(call.body ?? {}) : undefined;
    for (let attempt = 0; ; attempt++) {
      const res = await fetch(url, {
        method: call.endpoint.method,
        headers: headers(this.apiKey, call.requestId, "bff"),
        body,
        signal: overall,
        redirect: "error",
        cache: "no-store",
      });
      if (call.endpoint.name !== "compose" || !WAKING_STATUSES.has(res.status) || overall.aborted) {
        const text = await res.text();
        return { status: res.status, body: parseJson(text) ?? { detail: text.slice(0, 500) } };
      }
      await res.body?.cancel().catch(() => undefined);
      if (!(await sleep(Math.min(1000 * 2 ** attempt, 8000), overall))) throw overall.reason;
    }
  }

  health() {
    return ping(`${this.baseUrl}/health`);
  }
}

/** Mã Render trả khi service đang khởi động / deploy lại — request chưa tới agent. */
const WAKING_STATUSES = new Set([502, 503, 504]);

/** Chờ ms; trả false nếu bị huỷ giữa chừng. */
function sleep(ms: number, signal: AbortSignal): Promise<boolean> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve(false);
    const t = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve(true);
    }, ms);
    const onAbort = () => {
      clearTimeout(t);
      resolve(false);
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

function errorEvent(e: unknown, code: string): UiEvent {
  const timeout = e instanceof DOMException && (e.name === "TimeoutError" || e.name === "AbortError");
  return {
    type: "error",
    code: timeout ? "AGENT_TIMEOUT" : code,
    message: e instanceof Error ? e.message : String(e),
    retryable: true,
  };
}

/** UserProfileContext của B: số nguyên cho chiều cao/cân nặng, bỏ field rỗng. */
export function toAgentProfile(p: ViewerProfile | null | undefined) {
  if (!p) return null;
  const out = {
    gender: p.gender ?? null,
    size: p.size ?? null,
    height_cm: p.height_cm ? Math.round(p.height_cm) : null,
    weight_kg: p.weight_kg ? Math.round(p.weight_kg) : null,
    top_size: p.top_size ?? null,
    bottom_size: p.bottom_size ?? null,
    liked_colors: p.liked_colors ?? [],
    avoided_colors: p.avoided_colors ?? [],
    styles: p.styles ?? [],
    default_budget: p.default_budget ?? null,
    preferred_sources: p.preferred_sources ?? [],
  };
  return Object.values(out).some((v) => (Array.isArray(v) ? v.length : v != null)) ? out : null;
}
