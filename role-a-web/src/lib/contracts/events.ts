/**
 * Event stream chat — hợp đồng A ↔ B (B9) và BFF ↔ trình duyệt.
 *
 * B phát SSE (contracts/openapi.yaml §/v1/chat/stream): status, intent, clarify, products, token, error, done.
 * Test hợp đồng: tests/contract.test.ts chạy normalizer trên contracts/mock_responses.json của B.
 * BFF CHUẨN HÓA mỗi event của B thành một `UiEvent` rồi phát lại cho trình duyệt. Vì vậy:
 *   - UI chỉ biết UiEvent, không phụ thuộc tên field của B;
 *   - B đổi tên field → chỉ sửa `normalizeAgentEvent` ở file này;
 *   - event lạ bị bỏ qua (trả null) + log, không làm hỏng stream (tương thích về sau).
 */
import { z } from "zod";
import { IntentSchema, PriceCompareSchema, ProductCardSchema, compareFromCard, type Intent, type PriceCompare, type ProductCard } from "./product";

export type UiEvent =
  | { type: "meta"; requestId: string; conversationId: string | null; agent: string }
  | { type: "status"; step: string; message?: string }
  | { type: "intent"; intent: Intent }
  | { type: "clarify"; question: string; quickReplies: string[] }
  | {
      type: "products";
      items: ProductCard[];
      priceCompare: PriceCompare[];
      total: number;
      relaxed: string[];
      sourcesMissing: string[];
    }
  | { type: "action"; action: string; label?: string; payload: Record<string, unknown> }
  | { type: "text"; delta: string }
  | { type: "done"; latencyMs?: number; costVnd?: number; traceId?: string }
  | { type: "error"; code: string; message: string; retryable: boolean };

export type UiEventType = UiEvent["type"];

const str = (v: unknown): string | undefined => (typeof v === "string" ? v : undefined);
const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);

/**
 * Chuyển 1 event SSE của B → UiEvent. Trả null nếu không nhận ra (event lạ / dữ liệu hỏng).
 * Chấp nhận vài biến thể tên field vì contract của B chưa được chốt bằng openapi.yaml.
 */
export function normalizeAgentEvent(event: string, data: unknown): UiEvent | null {
  const d = (typeof data === "object" && data !== null ? data : {}) as Record<string, unknown>;
  switch (event) {
    case "status":
      return { type: "status", step: str(d.step) ?? str(d.stage) ?? str(d.status) ?? "working", message: str(d.message) };
    case "intent": {
      const parsed = IntentSchema.safeParse(d.intent ?? d);
      return parsed.success ? { type: "intent", intent: parsed.data } : null;
    }
    case "clarify": {
      const question = str(d.question) ?? str(d.text);
      if (!question) return null;
      const replies = d.quick_replies ?? d.chips ?? d.options;
      return {
        type: "clarify",
        question,
        quickReplies: Array.isArray(replies) ? replies.filter((x): x is string => typeof x === "string") : [],
      };
    }
    case "products": {
      const items = z.array(ProductCardSchema).safeParse(d.items ?? d.products ?? []);
      if (!items.success) return null;
      // B gửi so sánh giá trong từng thẻ (other_offers); vẫn nhận mảng price_compare riêng nếu có
      const pc = z.array(PriceCompareSchema).safeParse(d.price_compare ?? d.priceCompare ?? []);
      const fromCards = items.data.map(compareFromCard).filter((g): g is PriceCompare => g !== null);
      const arr = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
      return {
        type: "products",
        items: items.data,
        priceCompare: pc.success && pc.data.length ? pc.data : fromCards,
        total: num(d.total) ?? items.data.length,
        relaxed: arr(d.relaxed_constraints),
        sourcesMissing: arr(d.failed_sources ?? d.sources_missing),
      };
    }
    case "action": {
      const action = str(d.action);
      if (!action) return null;
      const payload = typeof d.payload === "object" && d.payload !== null && !Array.isArray(d.payload)
        ? (d.payload as Record<string, unknown>)
        : {};
      return { type: "action", action, label: str(d.label), payload };
    }
    case "token":
    case "text": {
      const delta = str(d.delta) ?? str(d.text) ?? str(d.token) ?? str(d.content) ?? (typeof data === "string" ? data : undefined);
      return delta ? { type: "text", delta } : null;
    }
    case "done":
      return { type: "done", latencyMs: num(d.latency_ms), costVnd: num(d.estimated_cost_vnd) ?? num(d.cost_vnd), traceId: str(d.trace_id) };
    case "error":
      return {
        type: "error",
        code: str(d.code) ?? "AGENT_ERROR",
        message: str(d.message) ?? "Agent gặp lỗi",
        retryable: d.retryable !== false,
      };
    default:
      return null;
  }
}

/** Kiểm tra UiEvent khi trình duyệt đọc stream của BFF (phòng BFF/UI lệch phiên bản khi deploy). */
export function isUiEvent(v: unknown): v is UiEvent {
  return typeof v === "object" && v !== null && typeof (v as { type?: unknown }).type === "string";
}
