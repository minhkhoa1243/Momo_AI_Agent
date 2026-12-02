/**
 * Agent GIẢ chạy ngay trong Next.js (AGENT_MODE=mock). Phát đúng chuỗi event như B mô tả ở tài liệu 01:
 *   status(parsing_intent) → intent → [clarify → done] | status(searching_sources) → products → token… → done
 * Có độ trễ nhỏ giữa các event để UI thấy được trạng thái đang tải / stream từng chữ.
 * Muốn giả lập lỗi để test UI: gõ "#loi" (event error) hoặc "#cham" (agent chậm 6 giây).
 */
import type { UiEvent } from "@/lib/contracts/events";
import type { SearchRequest, SearchResponse } from "@/lib/contracts/product";
import { CATEGORIES } from "@/lib/contracts/product";
import type { AgentClient, ChatRequest, HealthResult } from "../types";
import { parseIntent } from "./intent";
import { dedupeWithCompare, rank } from "./rank";

const CAT_VI: Record<string, string> = {
  tops: "áo", bottoms: "quần/váy", outerwear: "áo khoác", dresses: "đầm", shoes: "giày", bags: "túi", accessories: "phụ kiện",
};
const CAT_EN: Record<string, string> = {
  tops: "tops", bottoms: "bottoms", outerwear: "jackets", dresses: "dresses", shoes: "shoes", bags: "bags", accessories: "accessories",
};

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason); // đã hủy từ trước → sự kiện abort sẽ không bắn lại
    const t = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(t), reject(signal.reason)), { once: true });
  });

export class MockAgentClient implements AgentClient {
  readonly name = "mock";
  constructor(private readonly delayMs = 60) {}

  async *chat(req: ChatRequest, signal: AbortSignal): AsyncIterable<UiEvent> {
    const t0 = Date.now();
    const last = req.messages.at(-1)?.content ?? "";
    const en = req.locale === "en";
    if (req.imageData) {
      yield { type: "error", code: "IMAGE_SEARCH_UNAVAILABLE", message: en ? "Photo search needs the live assistant." : "Tìm bằng ảnh cần kết nối trợ lý thật.", retryable: false };
      return;
    }
    if (last.includes("#loi")) {
      yield { type: "error", code: "MOCK_ERROR", message: "Lỗi giả lập để kiểm thử giao diện", retryable: true };
      return;
    }
    yield { type: "status", step: "parsing_intent" };
    await sleep(last.includes("#cham") ? 6000 : this.delayMs * 3, signal);

    const { intent, clarify } = parseIntent(last, req.previousIntent, { profileGender: req.profile?.gender, locale: req.locale });
    intent.chips = [...new Set([...(intent.chips ?? []), ...req.chips])];
    yield { type: "intent", intent };
    if (clarify) {
      yield { type: "clarify", question: clarify.question, quickReplies: clarify.quickReplies };
      yield { type: "done", latencyMs: Date.now() - t0, costVnd: 0, traceId: req.requestId };
      return;
    }

    yield { type: "status", step: "searching_sources" };
    await sleep(this.delayMs * 4, signal);
    const chips = (intent.chips ?? []).filter((c): c is (typeof req.chips)[number] => ["cheapest", "premium", "top_rated", "best_selling"].includes(c));
    const { ranked, relaxed } = rank(intent, chips, req.filters, "relevance", req.locale);
    const { cards, compare } = dedupeWithCompare(ranked);
    const top = cards.slice(0, 8);
    yield {
      type: "products",
      items: top,
      priceCompare: compare.filter((g) => top.some((c) => c.id.endsWith(g.group_id))),
      total: cards.length,
      relaxed,
      sourcesMissing: [],
    };

    const cat = (en ? CAT_EN : CAT_VI)[intent.category ?? ""] ?? "";
    const text = !cards.length
      ? en
        ? "No matching products were found within your filters."
        : "Chưa tìm thấy sản phẩm phù hợp trong các tiêu chí bạn chọn."
      : en
        ? `I found ${cards.length} matching ${cat}${relaxed.length ? ` (after I ${relaxed.join(", ")})` : ""}. Here are the best picks across marketplaces.`
        : `Mình tìm được ${cards.length} mẫu ${cat} phù hợp${relaxed.length ? ` (đã ${relaxed.join(", ")})` : ""}. Đây là các gợi ý tốt nhất trên nhiều sàn.`;
    for (const word of text.split(/(?<= )/)) {
      await sleep(this.delayMs / 3, signal);
      yield { type: "text", delta: word };
    }
    yield { type: "done", latencyMs: Date.now() - t0, costVnd: 0, traceId: req.requestId };
  }

  async search(req: SearchRequest & { requestId: string; userId: string }): Promise<SearchResponse> {
    const intent = req.intent ?? parseIntent(req.query, null, { locale: "vi" }).intent;
    if (!intent.category || !CATEGORIES.includes(intent.category as never)) {
      return { items: [], total: 0, next_cursor: null, price_compare: [], relaxed_constraints: [], sources_missing: [] };
    }
    const { ranked, relaxed } = rank(intent, req.chips, req.filters, req.sort ?? "relevance");
    const { cards, compare } = dedupeWithCompare(ranked);
    const offset = Number.parseInt(req.cursor ?? "0", 10) || 0;
    const limit = Math.min(48, req.limit ?? 24);
    const page = cards.slice(offset, offset + limit);
    return {
      items: page,
      total: cards.length,
      next_cursor: offset + limit < cards.length ? String(offset + limit) : null,
      price_compare: compare,
      relaxed_constraints: relaxed,
      sources_missing: [],
    };
  }

  async recordEvent(): Promise<void> {
    // mock: không lưu
  }

  async health(): Promise<HealthResult> {
    return { ok: true, latencyMs: 0, detail: "mock" };
  }
}
