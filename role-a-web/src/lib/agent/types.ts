/**
 * Cổng (interface) giữa BFF và phía Python. Hai cài đặt:
 *   - http.ts : gọi agent thật của B (+ module outfit của C)
 *   - mock/   : chạy ngay trong Next.js, dữ liệu giả — để A làm song song từ ngày đầu (G1)
 * Chọn bằng AGENT_MODE / OUTFIT_MODE trong .env (xem lib/config.ts). Route handler chỉ biết interface này.
 */
import type { UiEvent } from "@/lib/contracts/events";
import type { OutfitEndpoint } from "@/lib/contracts/outfit";
import type { Chip, Filters, Intent, ProductCard, SearchRequest, SearchResponse } from "@/lib/contracts/product";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ViewerProfile {
  top_size?: string | null;
  bottom_size?: string | null;
  liked_colors?: string[];
  avoided_colors?: string[];
  gender?: "male" | "female" | null;
  size?: string | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  styles?: string[];
  default_budget?: number | null;
  preferred_sources?: string[];
}

export interface ChatRequest {
  conversationId: string | null;
  messages: ChatTurn[]; // lượt mới nhất ở cuối
  imageData?: string;
  previousIntent?: Intent | null;
  previousProducts?: ProductCard[];
  chips: Chip[];
  filters?: Filters;
  locale: "vi" | "en";
  userId: string; // "guest:<id>" cho khách
  requestId: string;
  /** Hồ sơ người dùng — gửi kèm trong body (UserProfileContext của B) để agent dùng giới tính/size/ngân sách mặc định. */
  profile?: ViewerProfile | null;
}

export interface HealthResult {
  ok: boolean;
  latencyMs: number;
  detail?: string;
}

export interface AgentEvent {
  type: "click_out" | "share" | "render";
  userId: string;
  sessionId?: string | null;
  requestId: string;
  payload: Record<string, unknown>;
}

export interface AgentClient {
  readonly name: string;
  /** Stream các UiEvent đã chuẩn hóa. Không bao giờ throw giữa chừng: lỗi được phát thành event `error`. */
  chat(req: ChatRequest, signal: AbortSignal): AsyncIterable<UiEvent>;
  search(req: SearchRequest & { requestId: string; userId: string }, signal: AbortSignal): Promise<SearchResponse>;
  recordEvent(ev: AgentEvent): Promise<void>;
  health(): Promise<HealthResult>;
}

export interface OutfitCall {
  endpoint: OutfitEndpoint;
  body?: unknown;
  query?: URLSearchParams;
  requestId: string;
}

export interface OutfitResult {
  status: number;
  body: unknown;
}

export interface OutfitClient {
  readonly name: string;
  call(call: OutfitCall, signal: AbortSignal): Promise<OutfitResult>;
  health(): Promise<HealthResult>;
}
