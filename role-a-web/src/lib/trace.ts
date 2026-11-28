/**
 * Đo thời gian + log từng bước ở BFF — cùng kiểu với trace.py của C để đọc log đồng nhất.
 *
 *   const tr = new Tracer("chat", requestId);
 *   const user = await tr.step("auth", () => getViewer());
 *   tr.mark("first_event");                 // mốc thời gian không gắn với hàm
 *
 * Log mỗi bước 1 dòng:  bff.chat step=auth ms=12.3 ok=true rid=…
 * requestId được gửi sang agent (header X-Request-Id) để ghép log BFF ↔ agent ↔ Langfuse.
 */

export interface TraceStep {
  name: string;
  ms: number;
  ok: boolean;
  detail?: Record<string, unknown>;
}

export class Tracer {
  readonly steps: TraceStep[] = [];
  private readonly t0 = performance.now();

  constructor(
    readonly pipeline: string,
    readonly requestId: string,
    private readonly log: (line: string) => void = (l) => console.info(l),
  ) {}

  private record(name: string, start: number, ok: boolean, detail?: Record<string, unknown>) {
    const ms = Math.round((performance.now() - start) * 10) / 10;
    this.steps.push({ name, ms, ok, detail });
    const extra = detail
      ? " " + Object.entries(detail).map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`).join(" ")
      : "";
    this.log(`bff.${this.pipeline} step=${name} ms=${ms} ok=${ok} rid=${this.requestId}${extra}`);
  }

  async step<T>(name: string, fn: () => Promise<T> | T, detail?: Record<string, unknown>): Promise<T> {
    const start = performance.now();
    try {
      const out = await fn();
      this.record(name, start, true, detail);
      return out;
    } catch (e) {
      this.record(name, start, false, { ...detail, error: e instanceof Error ? e.message : String(e) });
      throw e;
    }
  }

  /** Mốc thời gian tính từ đầu request (vd first_event, done). */
  mark(name: string, detail?: Record<string, unknown>, ok = true) {
    this.record(name, this.t0, ok, detail);
  }

  get elapsedMs(): number {
    return Math.round(performance.now() - this.t0);
  }
}

export function requestIdFrom(headers: Headers): string {
  const given = headers.get("x-request-id");
  return given && /^[\w-]{8,64}$/.test(given) ? given : crypto.randomUUID();
}
